#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""常驻 YOLO 3D 检测 worker (供 /space/tray/scene/yolo_vision 调用).

之前 space_server 每次请求都 spawn tray_yolo_3d_batch.py 新进程，重载 torch + 权重
约 4.2s；这里把模型常驻内存，按 HTTP 接收 frames 直接推理，实测请求降到 ~0.2-0.4s。

  GET  /health  → {ok, weights, device, uptime_s, calls, last_ms}
  POST /infer   {"frames":[...]} → 同 tray_yolo_3d_batch.py 输出:
                {ok, weights, ms, frames:[{side,n,boxes_3d}], worker_ms, device, calls}
"""
import argparse
import json
import math
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import cv2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from tray_yolo_3d_eval import L, W, H, cam_from_meta, lift_3d_box  # noqa: E402


def decode_img(s):
    if not s:
        return None
    if "," in s and s.startswith("data:"):
        s = s.split(",", 1)[1]
    raw = __import__("base64").b64decode(s)
    arr = np.frombuffer(raw, np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


STATE = {"t0": time.time(), "calls": 0, "last_ms": None, "model": None, "weights": None,
         "device": None, "loaded_at": None}
LOCK = threading.Lock()


def load_model(weights, device, imgsz, conf):
    from ultralytics import YOLO
    t0 = time.time()
    model = YOLO(weights)
    # 预热一次 CUDA kernel, 避免第一单额外慢
    warm = np.zeros((720, 960, 3), dtype=np.uint8)
    try:
        model.predict(warm, imgsz=imgsz, conf=conf, device=device, verbose=False)
    except Exception:                                              # noqa: BLE001
        pass
    STATE.update(model=model, weights=os.path.relpath(weights, ROOT), device=device,
                 loaded_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                 load_ms=round((time.time() - t0) * 1000, 1))


def infer(frames, imgsz, conf, device):
    model = STATE["model"]
    if model is None:
        raise RuntimeError("model not loaded")
    t0 = time.time()
    out_frames = []
    _names = getattr(model, "names", {}) or {}
    _single = len(_names) <= 1
    for fr in frames:
        im = decode_img(fr.get("img"))
        if im is None:
            out_frames.append({"side": fr.get("side"), "n": 0, "boxes_3d": [], "err": "bad image"})
            continue
        cam = fr.get("cam") or {}
        K, Rwc, twc = cam_from_meta({"cam": cam})
        res = model.predict(im, imgsz=imgsz, conf=conf, device=device, verbose=False)[0]
        boxes = []
        if res.keypoints is not None and len(res.boxes):
            bxy = res.boxes.xyxy.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
            clss = res.boxes.cls.cpu().numpy().astype(int)
            kxy = res.keypoints.xy.cpu().numpy()
            for i in range(len(bxy)):
                if _single:
                    # 单类光模块: 固定位姿已知, 按相机视野定平面 — ringB 看后灰桌方盘(z=36), ringF 看前 tray(z=10)
                    _ztop = 36.0 if str(fr.get("side")) == "ringB" else 10.0
                    d = lift_3d_box(kxy[i], 0, K, Rwc, twc, plane_override=_ztop)
                    _cname = _names.get(0, "module")
                else:
                    d = lift_3d_box(kxy[i], int(clss[i]), K, Rwc, twc)
                    _cname = _names.get(int(clss[i]), ("module_pan" if int(clss[i]) == 0 else "module_tray"))
                boxes.append({
                    "class_id": int(clss[i]),
                    "class_name": _cname,
                    "conf": round(float(confs[i]), 4),
                    "center_mm": [round(float(v), 2) for v in d["center"]],
                    "yaw_deg": round(math.degrees(float(d["yaw"])), 2),
                    "top_z_mm": d["top_z"],
                    "bbox_2d": [round(float(v), 2) for v in bxy[i]],
                    "keypoints_2d": [[round(float(x), 2), round(float(y), 2)] for x, y in kxy[i]],
                })
        out_frames.append({"side": fr.get("side"), "n": len(boxes), "boxes_3d": boxes})
    ms = round((time.time() - t0) * 1000, 1)
    STATE["calls"] += 1
    STATE["last_ms"] = ms
    return {"ok": True, "weights": STATE["weights"], "ms": ms, "frames": out_frames,
            "worker_ms": ms, "device": device, "calls": STATE["calls"]}


class H(BaseHTTPRequestHandler):
    server_version = "zmax-yolo3d-worker/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        try:
            self.wfile.write(b)
        except BrokenPipeError:
            pass

    def do_GET(self):
        if self.path.rstrip("/") in ("/health", ""):
            return self._send(200, {
                "ok": True, "service": "yolo_tray_3d_worker",
                "model": STATE["weights"], "device": STATE["device"],
                "uptime_s": round(time.time() - STATE["t0"], 1),
                "calls": STATE["calls"], "last_ms": STATE["last_ms"],
                "loaded_at": STATE["loaded_at"], "load_ms": STATE.get("load_ms"),
                "pid": os.getpid(),
            })
        return self._send(404, {"ok": False, "err": "unknown GET %s" % self.path})

    def do_POST(self):
        if self.path.rstrip("/") != "/infer":
            return self._send(404, {"ok": False, "err": "unknown POST %s" % self.path})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 8 * 1024 * 1024:
                return self._send(413, {"ok": False, "err": "body size %d" % n})
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            frames = body.get("frames") or []
            if not frames or len(frames) > 8:
                return self._send(400, {"ok": False, "err": "frames 1~8"})
            with LOCK:
                out = infer(frames, self.server.imgsz, self.server.conf, self.server.device)
            return self._send(200, out)
        except Exception as e:                                     # noqa: BLE001
            return self._send(500, {"ok": False, "err": "worker: %s: %s" % (type(e).__name__, e)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8899)
    ap.add_argument("--weights", default=os.path.join(ROOT, "models/yolo_tray_mod3d_pose.pt"))
    ap.add_argument("--imgsz", type=int, default=768)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--device", default=os.environ.get("YOLO_DEVICE", "cuda:0"))
    args = ap.parse_args()
    import torch
    device = args.device
    if str(device).startswith("cuda") and not torch.cuda.is_available():
        device = "cpu"
    load_model(args.weights, device, args.imgsz, args.conf)
    srv = ThreadingHTTPServer((args.host, args.port), H)
    srv.imgsz, srv.conf, srv.device = args.imgsz, args.conf, device
    print(json.dumps({"ok": True, "listen": "%s:%d" % (args.host, args.port),
                      "device": device, "load_ms": STATE.get("load_ms")}, ensure_ascii=False), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

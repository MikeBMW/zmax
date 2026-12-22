#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🎯 统一 YOLO 服务 — 场景 YOLO3D (唯一 YOLO, 2D peg 权重已退役)。

一个模型: models/yolo_tray_mod3d_pose.pt (YOLO11n-Pose)
  · 2 类: 0=module_pan, 1=module_tray
  · 2D box + 4 顶面角点 → PnP/水平面约束 (z=36 方盘 / z=10 料盘) → 3D center/yaw/top_z
  · 与 /space/tray/scene/yolo_vision、调试脚本共用 tray_yolo_3d_batch.run_frames 同一份推理代码。

进程口径:
  · 在 zmax-space-8888 中由 inproc_model_host 以线程加载 (同一进程、同一单例权重)
  · /space/model/api/yolo/* 反代到 unix socket; /space/tray/scene/yolo_vision 直接调用
    本模块的 scene_vision()，不再起子进程、不再有第二个 2D peg 模型。

接口 (unix socket zmax_data/run/yolo_model.sock):
  GET  /health /status /stage/graph /graph
  POST /warmup /selftest /sample /infer /reset
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import socketserver
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, "src"), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CKPT_DEFAULT = os.environ.get("ZMAX_YOLO_WEIGHTS") or os.path.join(
    ROOT, "models", "yolo_tray_mod3d_pose.pt")
SCENE_FRAMES_DEFAULT = os.path.join(ROOT, "zmax_data", "state_space", "scene_vision_frames.json")

BAG_DIR = os.environ.get("ZMAX_BAG_DIR") or "/dev/shm"
BAG_PREFIX = "yolo_scene_bag_"
BAG_KEEP = int(os.environ.get("ZMAX_BAG_KEEP", "40"))
BAG_TTL_S = int(os.environ.get("ZMAX_BAG_TTL", "1800"))

IMGSZ = int(os.environ.get("YOLO_IMGSZ", "768"))
CONF = float(os.environ.get("YOLO_CONF", "0.25"))
IOU = float(os.environ.get("YOLO_IOU", "0.45"))

_LOCK = threading.RLock()
_M: dict = {"model": None}
_ST: dict = {
    "t0": time.time(),
    "loaded": False,
    "loading": False,
    "load_s": None,
    "reason": None,
    "device": os.environ.get("YOLO_DEVICE", "cpu"),
    "ckpt": CKPT_DEFAULT,
    "ckpt_realpath": None,
    "ckpt_bytes": None,
    "ckpt_mtime": None,
    "params_m": None,
    "names": {},
    "dims": {},
    "calls": 0,
    "ok_calls": 0,
    "err_calls": 0,
    "last_ms": None,
    "last_ts": None,
    "last_dets": None,
    "last_frames": None,
    "last_counts": None,
    "last_err": None,
}

STAGE_GRAPH = {
    "graph": [
        {"stage": "decode",
         "module": "场景页离屏渲染 R/L 顶视帧 (JPEG dataURL + 相机 K/mat)",
         "in": {"frames": "[{side,img,cam:{K[9],mat[16],fov,w,h}}]"},
         "out": {"im": "BGR HxWx3 (OpenCV)"},
         "src": "tools/tray_yolo_3d_batch.py:18 decode_img()"},
        {"stage": "forward",
         "module": "YOLO11n-Pose 一次前向: 2D box + 4 顶面角点 keypoints",
         "in": {"im": "BGR HxWx3", "imgsz": 768, "conf": 0.25},
         "out": {"boxes": "[N,4] xyxy + conf + cls", "keypoints": "[N,4,2]"},
         "src": "tools/tray_yolo_3d_batch.py:28 run_frames() → model.predict()"},
        {"stage": "lift3d",
         "module": "4 顶面角点 + PnP/水平面约束 → 3D center/yaw/top_z",
         "in": {"keypoints": "[4,2]", "K": "[3,3]", "Rwc/twc": "相机外参"},
         "out": {"center_mm": "[3]", "yaw_deg": "scalar", "top_z_mm": "36(方盘)/10(料盘)"},
         "src": "tools/tray_yolo_3d_eval.py:38 lift_3d_box()"},
    ],
    "transport": "JSON over HTTP (请求含 dataURL 帧); 服务内单例权重只在 /warmup 加载",
    "honesty": "统一为场景 YOLO3D 一个模型; models/yolo_peg_live.pt 2D peg 不再加载。",
}


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _bags() -> dict:
    try:
        files = [f for f in os.listdir(BAG_DIR)
                 if f.startswith(BAG_PREFIX) and f.endswith(".json")]
        nbytes = sum(os.path.getsize(os.path.join(BAG_DIR, f)) for f in files)
        st = os.statvfs(BAG_DIR)
        free_mb = round(st.f_bavail * st.f_frsize / 1048576.0, 1)
        total_mb = round(st.f_blocks * st.f_frsize / 1048576.0, 1)
        return {"dir": BAG_DIR, "prefix": BAG_PREFIX, "files": len(files),
                "mb": round(nbytes / 1048576.0, 2), "free_mb": free_mb, "total_mb": total_mb}
    except OSError:
        return {"dir": BAG_DIR, "prefix": BAG_PREFIX, "files": 0, "mb": 0}


def _bag_prune() -> None:
    try:
        items = []
        for fn in os.listdir(BAG_DIR):
            if fn.startswith(BAG_PREFIX) and fn.endswith(".json"):
                fp = os.path.join(BAG_DIR, fn)
                items.append((os.path.getmtime(fp), fp))
        now = time.time()
        for mt, fp in items:
            if now - mt > BAG_TTL_S:
                try:
                    os.unlink(fp)
                except OSError:
                    pass
        items = [(mt, fp) for mt, fp in items if os.path.isfile(fp)]
        items.sort()
        for _mt, fp in items[:-BAG_KEEP] if len(items) > BAG_KEEP else []:
            try:
                os.unlink(fp)
            except OSError:
                pass
    except OSError:
        pass


def _ckpt_info() -> dict:
    ck = _ST["ckpt"]
    out = {"ckpt": ck}
    try:
        real = os.path.realpath(ck)
        if os.path.isfile(real):
            out.update({
                "ckpt_realpath": real,
                "ckpt_bytes": os.path.getsize(real),
                "ckpt_mtime": time.strftime("%Y-%m-%d %H:%M:%S",
                                            time.localtime(os.path.getmtime(real))),
            })
        else:
            out["ckpt_realpath"] = None
    except OSError:
        out["ckpt_realpath"] = None
    return out


def _basis() -> str:
    try:
        real = os.path.realpath(_ST["ckpt"])
        return "真实场景 YOLO3D 权重 %s" % (real if real != _ST["ckpt"] else _ST["ckpt"])
    except OSError:
        return "—"


def _warmup() -> dict:
    """加载场景 YOLO3D 权重 (幂等, RLock 可重入)。"""
    with _LOCK:
        if _ST["loaded"] and _M["model"] is not None:
            return {"ok": True, "already": True, "loaded": True, "load_s": _ST["load_s"],
                    "weights": os.path.relpath(_ST["ckpt"], ROOT), "names": _ST["names"],
                    "params_m": _ST["params_m"], "device": _ST["device"]}
        if not os.path.isfile(_ST["ckpt"]):
            _ST.update({"loaded": False, "reason": "权重不存在: %s" % _ST["ckpt"]})
            return {"ok": False, "reason": _ST["reason"]}
        _ST.update({"loading": True, "reason": None})
        t0 = time.time()
        try:
            from ultralytics import YOLO                         # noqa: PLC0415
            model = YOLO(_ST["ckpt"])
            try:
                names = {int(k): str(v) for k, v in (model.names or {}).items()}
            except Exception:                                   # noqa: BLE001
                names = {0: "module_pan", 1: "module_tray"}
            try:
                params_m = round(sum(p.numel() for p in model.model.parameters()) / 1e6, 3)
            except Exception:                                   # noqa: BLE001
                params_m = None
            _env_dev = (os.environ.get("YOLO_DEVICE") or "").strip()
            dev = _env_dev or str(getattr(model, "device", "cpu") or "cpu")
            _M["model"] = model
            _ST.update({
                "loaded": True, "loading": False,
                "load_s": round(time.time() - t0, 2),
                "names": names, "params_m": params_m, "device": dev,
                "dims": {
                    "classes": names, "nc": len(names),
                    "imgsz": IMGSZ, "conf": CONF, "iou": IOU,
                    "stride": [8, 16, 32], "pad_value": 114,
                    "letterbox": "YOLO11n-Pose ultralytics predict (imgsz=%d)" % IMGSZ,
                    "task": getattr(model, "task", "pose"),
                    "geometry_planes_z_mm": {"module_pan": 36.0, "module_tray": 10.0},
                },
                **(_ckpt_info()),
            })
            sys.stderr.write("[yolo-model] loaded %s params_m=%s names=%s device=%s %.2fs\n"
                             % (_ST["ckpt"], _ST["params_m"], _ST["names"], _ST["device"],
                                _ST["load_s"]))
            return {"ok": True, "loaded": True, "load_s": _ST["load_s"],
                    "weights": os.path.relpath(_ST["ckpt"], ROOT),
                    "names": _ST["names"], "params_m": _ST["params_m"],
                    "device": _ST["device"]}
        except Exception as e:                                  # noqa: BLE001
            _ST.update({"loaded": False, "loading": False,
                        "reason": "%s: %s" % (type(e).__name__, e)})
            sys.stderr.write("[yolo-model] warmup failed: %s\n%s\n"
                             % (_ST["reason"], traceback.format_exc()[-800:]))
            return {"ok": False, "reason": _ST["reason"]}


def _status() -> dict:
    with _LOCK:
        _ST.update(_ckpt_info())
        return {
            "ok": True,
            "service": "yolo-scene3d",
            "ts": _now(),
            "uptime_s": round(time.time() - _ST["t0"], 1),
            "loaded": _ST["loaded"],
            "loading": _ST["loading"],
            "load_s": _ST["load_s"],
            "reason": _ST["reason"],
            "device": _ST["device"],
            "params_m": _ST["params_m"],
            "ckpt": _ST["ckpt"],
            "ckpt_realpath": _ST["ckpt_realpath"],
            "ckpt_bytes": _ST["ckpt_bytes"],
            "ckpt_mtime": _ST["ckpt_mtime"],
            "basis": _basis(),
            "dims": _ST["dims"],
            "calls": _ST["calls"],
            "ok_calls": _ST["ok_calls"],
            "err_calls": _ST["err_calls"],
            "last_ms": _ST["last_ms"],
            "last_ts": _ST["last_ts"],
            "last_dets": _ST["last_dets"],
            "last_frames": _ST["last_frames"],
            "last_counts": _ST["last_counts"],
            "last_err": _ST["last_err"],
            "bags": _bags(),
            "scene_3d": {
                "unified": True,
                "weights": os.path.relpath(_ST["ckpt"], ROOT),
                "classes": _ST["names"],
                "retired_2d_peg": True,
                "shared_by": ["/space/model/yolo", "/space/tray/scene/yolo_vision"],
            },
            "honesty": "唯一 YOLO = 场景 YOLO3D; 2D peg 权重已退役",
        }


def _scene_vision(frames, imgsz=None, conf=None) -> dict:
    """在进程内对场景顶视帧做场景 YOLO3D 推理 (线程安全, 单例权重)。"""
    with _LOCK:
        if not _ST["loaded"] or _M["model"] is None:
            r = _warmup()
            if not r.get("ok"):
                return {"ok": False, "reason": r.get("reason") or "模型未加载"}
        if not frames:
            return {"ok": False, "reason": "缺少 frames"}
        t0 = time.time()
        try:
            import tray_yolo_3d_batch as _TYB                    # noqa: PLC0415
            out = _TYB.run_frames(frames, weights=_ST["ckpt"],
                                  imgsz=int(imgsz or IMGSZ),
                                  conf=float(conf if conf is not None else CONF),
                                  model=_M["model"], device=_ST.get("device"))
        except Exception as e:                                  # noqa: BLE001
            _ST.update({"calls": _ST["calls"] + 1,
                        "err_calls": _ST["err_calls"] + 1,
                        "last_err": ("%s: %s" % (type(e).__name__, e))[:300],
                        "last_ts": _now()})
            return {"ok": False, "reason": "YOLO3D 推理失败: %s: %s" % (type(e).__name__, e),
                    "trace": traceback.format_exc()[-900:]}
        ms = round((time.time() - t0) * 1000.0, 1)
        counts = []
        total = 0
        for fr in out.get("frames") or []:
            n = int(fr.get("n") or len(fr.get("boxes_3d") or []))
            counts.append({"side": fr.get("side"), "n": n})
            total += n
        out.update({"server_ms": ms, "engine": "inproc-yolo3d",
                    "weights": os.path.relpath(_ST["ckpt"], ROOT)})
        _ST.update({"calls": _ST["calls"] + 1, "ok_calls": _ST["ok_calls"] + 1,
                    "last_ms": ms, "last_dets": total,
                    "last_frames": len(frames), "last_counts": counts,
                    "last_ts": _now()})
        # 数据空间用: 落一份「最近一次真实感知的 bbox 列表」给统一数据空间展示 (只存位置, 不存图像)
        try:
            _compact = []
            for _fr in out.get("frames") or []:
                for _b in _fr.get("boxes_3d") or []:
                    _compact.append({
                        "side": _fr.get("side"),
                        "cls": _b.get("class_name") or str(_b.get("class_id")),
                        "conf": _b.get("conf"),
                        "center_mm": _b.get("center_mm"),
                        "bbox_2d": _b.get("bbox_2d"),
                        "yaw_deg": _b.get("yaw_deg"),
                        "top_z_mm": _b.get("top_z_mm"),
                    })
            _fp = os.path.join(ROOT, "zmax_data", "ss_live", "yolo_last_boxes.json")
            os.makedirs(os.path.dirname(_fp), exist_ok=True)
            _tmp = _fp + ".tmp"
            with open(_tmp, "w", encoding="utf-8") as _f:
                json.dump({"ok": True, "ts": time.time(), "ts_iso": _now(),
                           "weights": out.get("weights"), "frames": len(frames),
                           "n": len(_compact), "boxes": _compact}, _f, ensure_ascii=False)
            os.replace(_tmp, _fp)
        except Exception:                                      # noqa: BLE001
            pass
        return out


def _sample(req: dict) -> dict:
    """取一帧真实场景渲染数据: 读场景页保存的 R/L 顶视帧 → JSON 袋子。"""
    path = req.get("frames_json") or SCENE_FRAMES_DEFAULT
    if not os.path.isabs(str(path)):
        path = os.path.join(ROOT, str(path))
    if not os.path.isfile(path):
        return {"ok": False, "reason": "场景帧文件不存在: %s" % path}
    j = json.load(open(path, encoding="utf-8"))
    frames = j.get("frames") if isinstance(j, dict) else j
    if not isinstance(frames, list) or not frames:
        return {"ok": False, "reason": "场景帧文件没有 frames: %s" % path}
    os.makedirs(BAG_DIR, exist_ok=True)
    bp = os.path.join(BAG_DIR, "%s%s.json" % (
        BAG_PREFIX, time.strftime("%Y%m%d_%H%M%S_") + "%03d" % (int(time.time() * 1000) % 1000)))
    json.dump({"frames": frames, "source": path}, open(bp, "w", encoding="utf-8"),
              ensure_ascii=False)
    _bag_prune()
    return {"ok": True, "bag": bp, "source": os.path.relpath(path, ROOT),
            "n_frames": len(frames),
            "sides": [f.get("side") for f in frames],
            "note": "真实场景页顶视帧 (dataURL+相机外参); 与 /space/tray/scene/yolo_vision 同口径"}


def _infer(req: dict) -> dict:
    """检测一次: 接受 frames 列表或 /sample 生成的 JSON 袋子。"""
    frames = req.get("frames")
    src = "inline-frames"
    if not frames:
        bag = req.get("bag") or req.get("input_npz")
        if bag:
            if not os.path.isabs(str(bag)):
                cand = os.path.join(ROOT, str(bag))
                if not os.path.isfile(cand) and os.path.isfile(os.path.join(BAG_DIR, str(bag))):
                    cand = os.path.join(BAG_DIR, str(bag))
                bag = cand
            if not os.path.isfile(str(bag)):
                return _head({"ok": False, "reason": "bag 不存在: %s" % bag})
            try:
                j = json.load(open(str(bag), encoding="utf-8"))
                frames = j.get("frames") if isinstance(j, dict) else j
            except Exception as e:                              # noqa: BLE001
                return _head({"ok": False, "reason": "bag 读取失败: %s: %s" % (type(e).__name__, e)})
            src = "json:%s" % bag
    if not frames:
        return _head({"ok": False, "reason": "缺少输入: 传 frames=[{side,img,cam}] 或 bag=<JSON 路径>"})
    out = _scene_vision(frames, imgsz=req.get("imgsz"), conf=req.get("conf"))
    if not out.get("ok"):
        return _head(out)
    boxes = []
    counts = {}
    for fr in out.get("frames") or []:
        for b in fr.get("boxes_3d") or []:
            nm = b.get("class_name") or str(b.get("class_id"))
            counts[nm] = counts.get(nm, 0) + 1
            boxes.append({**b, "side": fr.get("side")})
    rows = [{
        "cls": b.get("class_name"), "class_id": b.get("class_id"),
        "conf": b.get("conf"), "side": b.get("side"),
        "center_mm": b.get("center_mm"), "yaw_deg": b.get("yaw_deg"),
        "top_z_mm": b.get("top_z_mm"),
    } for b in boxes]
    _ST.update({"last_dets": len(boxes)})
    return {**out, "in": src, "n": len(boxes), "counts": counts,
            "detections": rows[:60], "n_shown": min(len(rows), 60),
            "note": "统一场景 YOLO3D: 2D box+4角点+PnP → 3D box; 阈值 imgsz=%d conf=%s" % (IMGSZ, CONF)}


def _head(m: dict) -> dict:
    _ST.update({"calls": _ST["calls"] + 1})
    if not m.get("ok"):
        _ST.update({"err_calls": _ST["err_calls"] + 1,
                    "last_err": (m.get("reason") or "")[:300], "last_ts": _now()})
    return m


class _UnixHTTPServer(ThreadingHTTPServer):
    address_family = socket.AF_UNIX
    daemon_threads = True

    def server_bind(self):
        try:
            os.unlink(self.server_address)
        except OSError:
            pass
        socketserver.UnixStreamServer.server_bind(self)
        try:
            os.chmod(self.server_address, 0o660)
        except OSError:
            pass

    def server_activate(self):
        socketserver.UnixStreamServer.server_activate(self)


class H(BaseHTTPRequestHandler):
    server_version = "zmax-yolo-scene3d/2.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):                           # noqa: A003
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % a))

    def _json(self, code: int, obj: dict):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(min(n, 8 * 1024 * 1024)).decode("utf-8"))
        except Exception:                                     # noqa: BLE001
            return {}

    def do_GET(self):                                         # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        if p in ("/health", "/"):
            return self._json(200, {"ok": True, "ts": _now(), "service": "yolo-scene3d"})
        if p == "/status":
            return self._json(200, _status())
        if p in ("/stage/graph", "/graph"):
            return self._json(200, {"ok": True, "ts": _now(), **STAGE_GRAPH})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})

    def do_POST(self):                                        # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        if p == "/warmup":
            return self._json(200, _warmup())
        if p == "/selftest":
            with _LOCK:
                r = _warmup() if not _ST["loaded"] else {"ok": True}
                return self._json(200, {
                    "ok": bool(r.get("ok")) and _ST["loaded"],
                    "loaded": _ST["loaded"], "params_m": _ST["params_m"],
                    "dims": _ST["dims"], "reason": _ST["reason"],
                    "ckpt_realpath": _ST["ckpt_realpath"], "ckpt_mtime": _ST["ckpt_mtime"],
                    "ckpt_bytes": _ST["ckpt_bytes"], "basis": _basis(), "ts": _now(),
                    "unified_yolo": True,
                })
        if p == "/sample":
            with _LOCK:
                try:
                    return self._json(200, _sample(self._body()))
                except Exception as e:                        # noqa: BLE001
                    return self._json(200, _head({"ok": False, "reason": "%s: %s"
                                                  % (type(e).__name__, e),
                                                  "trace": traceback.format_exc()[-900:]}))
        if p == "/infer":
            with _LOCK:
                try:
                    return self._json(200, _infer(self._body()))
                except Exception as e:                        # noqa: BLE001
                    return self._json(200, _head({"ok": False, "reason": "%s: %s"
                                                  % (type(e).__name__, e),
                                                  "trace": traceback.format_exc()[-900:]}))
        if p == "/reset":
            with _LOCK:
                _M["model"] = None
                _ST.update({"loaded": False, "load_s": None, "params_m": None,
                            "names": {}, "dims": {}, "reason": None})
                return self._json(200, {"ok": True, "reset": True, "ts": _now()})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})


def scene_vision(frames, imgsz=None, conf=None) -> dict:
    """进程内直接调用入口 (space_server /space/tray/scene/yolo_vision 用)。"""
    return _scene_vision(frames, imgsz=imgsz, conf=conf)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unix", default=os.environ.get(
        "ZMAX_MODEL_SVC_SOCK", os.path.join(ROOT, "zmax_data", "run", "yolo_model.sock")))
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--warm", action="store_true")
    a = ap.parse_args()
    _ST.update(_ckpt_info())
    os.makedirs(os.path.dirname(a.unix), exist_ok=True)
    sys.stderr.write("[yolo-model] %s unix=%s ckpt=%s (%s)\n"
                     % (_now(), a.unix, _ST["ckpt"], _basis()))
    srv = _UnixHTTPServer(a.unix, H)
    if a.port:
        tcp = ThreadingHTTPServer((a.host, a.port), H)
        tcp.daemon_threads = True
        threading.Thread(target=tcp.serve_forever, daemon=True).start()
        sys.stderr.write("[yolo-model] 调试 TCP %s:%d 也在听\n" % (a.host, a.port))
    if a.warm:
        def _bg():
            sys.stderr.write("[yolo-model] warmup...\n")
            _warmup()
            sys.stderr.write("[yolo-model] warmup done\n")
        threading.Thread(target=_bg, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

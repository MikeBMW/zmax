#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量 光模块 3D 检测 (供 /space/tray/scene/yolo_vision 调用).

请求 JSON: {"frames":[{"side":"R","img":"data:image/jpeg;base64,...",
                      "cam":{"K":[9],"mat":[16],"fov":50,"w":960,"h":720}}, ...]}
响应 JSON: {"ok":true,"ms":..,"frames":[{"side":"R","n":..,"boxes_3d":[...]}, ...]}
"""
import argparse, base64, json, math, os, sys, time
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tray_yolo_3d_eval import ROOT, L, W, H, cam_from_meta, lift_3d_box

DEFAULT_WEIGHTS = os.path.join(ROOT, "models/yolo_tray_mod3d_pose.pt")


def decode_img(s):
    if not s:
        return None
    if "," in s and s.startswith("data:"):
        s = s.split(",", 1)[1]
    raw = base64.b64decode(s)
    arr = np.frombuffer(raw, np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


# 当前工位有效检测区 (只保留两张目标桌上的光模块; 红车在 x>=880, 不检测/不显示)
_ZONE_X = {"ringF": (230.0, 830.0), "ringB": (-670.0, -70.0)}
_ZONE_Y = (-550.0, 1050.0)
def _in_target_zone(side, center):
    xr = _ZONE_X.get(str(side or ""))
    if xr is None:
        return True
    x, y = float(center[0]), float(center[1])
    return xr[0] <= x <= xr[1] and _ZONE_Y[0] <= y <= _ZONE_Y[1]


def run_frames(frames, weights=None, imgsz=768, conf=0.25, model=None, device=None):
    """对场景顶视帧做真实 YOLO3D 推理 (YOLO11n-Pose + PnP/平面约束).

    可直接在 Python 进程内调用 (debug 单步也走这里), CLI 与 8888 服务共用同一口径。
    """
    weights = weights or DEFAULT_WEIGHTS
    t0 = time.time()
    if model is None:
        from ultralytics import YOLO
        model = YOLO(weights)
    out_frames = []
    _names = getattr(model, "names", {}) or {}
    _single = len(_names) <= 1
    for fr in (frames or []):
        im = decode_img(fr.get("img"))
        if im is None:
            out_frames.append({"side": fr.get("side"), "n": 0, "boxes_3d": [], "err": "bad image"})
            continue
        cam = fr.get("cam") or {}
        K, Rwc, twc = cam_from_meta({"cam": cam})
        _dev = device or os.environ.get("YOLO_DEVICE") or None
        res = model.predict(im, imgsz=imgsz, conf=conf, verbose=False,
                            **({"device": _dev} if _dev else {}))[0]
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
                if _single and not _in_target_zone(str(fr.get("side")), d["center"]):
                    continue  # 红车/非目标区域的光模块: 不输出, 不显示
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
    return {"ok": True, "weights": os.path.relpath(weights, ROOT),
            "ms": round((time.time() - t0) * 1000, 1), "frames": out_frames}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--req", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--weights", default=DEFAULT_WEIGHTS)
    ap.add_argument("--imgsz", type=int, default=768)
    ap.add_argument("--conf", type=float, default=0.25)
    args = ap.parse_args()
    req = json.load(open(args.req))
    frames = req.get("frames") or []
    out = run_frames(frames, weights=args.weights, imgsz=args.imgsz, conf=args.conf)
    json.dump(out, open(args.out, "w"), ensure_ascii=False)
    print(json.dumps({"ok": True, "n_frames": len(out["frames"]),
                      "counts": [f["n"] for f in out["frames"]], "ms": out["ms"]}))


if __name__ == "__main__":
    main()

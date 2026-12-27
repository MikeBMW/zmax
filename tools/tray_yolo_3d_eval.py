#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""评测 光模块 3D 检测: YOLO11n-Pose(2类+4顶面角点) → PnP/平面反投影 → 3D bounding box.

模型输出:
  - 2D box + 4 个顶面角点 (键点)
  - 类别 0=module_pan (方盘内, 模块中心 z=31, 顶面 z=36)
         1=module_tray(料盘内, 模块中心 z=5,  顶面 z=10)
后处理:
  - 4 个角点像素沿相机光线打到「顶面水平面 z=top_z」, 得 4 个世界角点
  - 中心 = 4 角点均值, z = top_z - H/2; yaw = 长边方向; 3D box 8 角点 = 中心 ± (L,W,H)/2 旋转 yaw
  - 相机 K/外参来自合成样本 meta (固定工位相机可一次标定)
"""
import argparse, glob, json, math, os, sys
import numpy as np, cv2
from scipy.optimize import linear_sum_assignment

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
L, W, H = 149.7, 22.58, 10.0
HX, HY, HZ = L / 2, W / 2, H / 2
S_FLIP = np.diag([1.0, -1.0, -1.0])   # Three camera coords -> OpenCV camera coords
TOP_Z = {0: 36.0, 1: 10.0}            # 顶面世界 z (方盘/料盘)


def cam_from_meta(meta):
    K = np.array(meta["cam"]["K"], float).reshape(3, 3)
    M = np.array(meta["cam"]["mat"], float).reshape(4, 4, order="F")
    return K, M[:3, :3], M[:3, 3]


def unproject_to_plane(u, v, z0, K, Rwc, twc):
    ray = np.linalg.inv(K) @ np.array([u, v, 1.0])
    d = Rwc @ (S_FLIP @ ray)
    t = (z0 - twc[2]) / d[2]
    return twc + t * d


def lift_3d_box(kps, cls, K, Rwc, twc, plane_override=None):
    """4 个顶面角点 → 3D bbox (center xyz, yaw, 8 corners world)."""
    ztop = float(plane_override) if plane_override is not None else TOP_Z.get(int(cls), 36.0)
    pts = np.array([unproject_to_plane(u, v, ztop, K, Rwc, twc) for u, v in np.asarray(kps).reshape(4, 2)])
    top_c = pts.mean(0)
    vlong = pts[0] - pts[3]           # k0(+hx,-hy) - k3(-hx,-hy) = +X (长轴 L)
    yaw = math.atan2(vlong[1], vlong[0])
    center = np.array([top_c[0], top_c[1], ztop - HZ])
    Rz = np.array([[math.cos(yaw), -math.sin(yaw), 0.0], [math.sin(yaw), math.cos(yaw), 0.0], [0.0, 0.0, 1.0]])
    corners = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                p = np.array([sx * HX, sy * HY, sz * HZ])
                corners.append((center + Rz @ p).tolist())
    return {"center": center, "yaw": yaw, "R": Rz, "top_z": ztop, "corners": corners,
            "top_corners": pts.tolist()}


def yaw_err_deg(a, b):
    return abs(math.degrees((a - b + math.pi) % (2 * math.pi) - math.pi))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", default=os.path.join(ROOT, "models/yolo_tray_mod3d_pose.pt"))
    ap.add_argument("--split", default="val")
    ap.add_argument("--data", default=os.path.join(ROOT, "zmax_data/tray_yolo_3d"))
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--imgsz", type=int, default=768)
    ap.add_argument("--match_mm", type=float, default=60.0)
    ap.add_argument("--vis", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    from ultralytics import YOLO
    model = YOLO(args.weights)
    _single_cls = len(getattr(model, "names", {}) or {}) <= 1
    metas = sorted(glob.glob(os.path.join(args.data, "meta", args.split, "*.json")))
    n_gt = n_det = n_tp = 0
    errs, xyerrs, zerrs, yawerrs, kperr, cls_ok, cls_n = [], [], [], [], [], 0, 0
    bycam = {}
    vis_saved = 0
    for mf in metas:
        meta = json.load(open(mf))
        im = cv2.imread(os.path.join(args.data, "images", args.split, meta["file"] + ".jpg"))
        K, Rwc, twc = cam_from_meta(meta)
        res = model.predict(im, imgsz=args.imgsz, conf=args.conf, verbose=False)[0]
        dets = []
        if res.keypoints is not None and len(res.boxes):
            bxy = res.boxes.xyxy.cpu().numpy()
            confs = res.boxes.conf.cpu().numpy()
            clss = res.boxes.cls.cpu().numpy().astype(int)
            kxy = res.keypoints.xy.cpu().numpy()
            _ztop_cam = 36.0 if str(meta.get("camera")) == "ringB" else 10.0
            for i in range(len(bxy)):
                out = lift_3d_box(kxy[i], clss[i], K, Rwc, twc,
                                  plane_override=(_ztop_cam if _single_cls else None))
                dets.append({"bbox": bxy[i].tolist(), "conf": float(confs[i]), "cls": int(clss[i]),
                             "kps": kxy[i].tolist(), **out})
        gts = meta["items"]
        n_gt += len(gts); n_det += len(dets)
        _cam = str(meta.get("camera") or "?")
        _bc = bycam.setdefault(_cam, {"gt": 0, "det": 0, "tp": 0, "errs": []})
        _bc["gt"] += len(gts); _bc["det"] += len(dets)
        vis = im.copy() if (args.vis and vis_saved < 3) else None
        if vis is not None:
            for d in dets:
                P = []
                for cw in d["corners"]:
                    th = Rwc.T @ (np.array(cw) - twc)
                    pcv = S_FLIP @ th
                    p2 = K @ (pcv / pcv[2]) if pcv[2] > 1e-6 else None
                    P.append(None if p2 is None else (int(round(p2[0])), int(round(p2[1]))))
                col = (0, 255, 0) if d["cls"] == 0 else (255, 170, 0)
                for (a, b) in [(0,1),(1,3),(3,2),(2,0),(4,5),(5,7),(7,6),(6,4),(0,4),(1,5),(2,6),(3,7)]:
                    if P[a] and P[b]:
                        cv2.line(vis, P[a], P[b], col, 2)
                cc = Rwc.T @ (d["center"] - twc); ccv = S_FLIP @ cc
                if ccv[2] > 0:
                    cp = K @ (ccv / ccv[2])
                    cv2.circle(vis, (int(cp[0]), int(cp[1])), 3, (0, 0, 255), -1)
            cv2.putText(vis, "YOLO11n-pose4 -> 3D box  n=%d" % len(dets), (10, 22),
                        cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 255, 255), 1)
        if gts and dets:
            C = np.zeros((len(gts), len(dets)))
            for i, g in enumerate(gts):
                for j, d in enumerate(dets):
                    C[i, j] = np.linalg.norm(np.array(g["center_world"]) - d["center"])
            ri, ci = linear_sum_assignment(C)
            for i, j in zip(ri, ci):
                if C[i, j] > args.match_mm:
                    continue
                g, d = gts[i], dets[j]
                n_tp += 1
                ce = d["center"] - np.array(g["center_world"])
                errs.append(float(np.linalg.norm(ce)))
                _bc["tp"] += 1; _bc["errs"].append(float(np.linalg.norm(ce)))
                xyerrs.append(float(np.hypot(ce[0], ce[1])))
                zerrs.append(float(abs(ce[2])))
                yawerrs.append(yaw_err_deg(d["yaw"], g["yaw"]))
                kperr.append(float(np.mean(np.linalg.norm(np.array(d["kps"]) - np.array(g["kps"]), axis=1))))
                cls_n += 1
                if _single_cls:
                    # 单类: 类别由相机视野几何决定 (ringB 后灰桌方盘 / ringF 前 tray), 不是模型输出
                    _dk = "pan" if _ztop_cam > 20 else "tray"
                    cls_ok += int(g["kind"] == _dk)
                else:
                    cls_ok += int((g["kind"] == "pan" and d["cls"] == 0) or (g["kind"] == "tray" and d["cls"] == 1))
        if vis is not None:
            cv2.imwrite(args.vis + "_%02d.jpg" % vis_saved, vis); vis_saved += 1
    P = n_tp / max(n_det, 1); R = n_tp / max(n_gt, 1)
    out = {
        "weights": os.path.relpath(args.weights, ROOT), "split": args.split, "images": len(metas),
        "classes": {str(k): v for k, v in (getattr(model, "names", {}) or {}).items()},
        "gt": n_gt, "det": n_det, "tp": n_tp,
        "precision": round(P, 4), "recall": round(R, 4),
        "f1": round(2 * P * R / max(P + R, 1e-9), 4),
        "class_acc": round(cls_ok / max(cls_n, 1), 4),
        "center_err_mm": {"mean": round(float(np.mean(errs)), 2), "median": round(float(np.median(errs)), 2),
                           "p90": round(float(np.percentile(errs, 90)), 2), "p99": round(float(np.percentile(errs, 99)), 2),
                           "max": round(float(np.max(errs)), 2)},
        "xy_err_mm": {"mean": round(float(np.mean(xyerrs)), 2), "p90": round(float(np.percentile(xyerrs, 90)), 2)},
        "z_err_mm": {"mean": round(float(np.mean(zerrs)), 2), "p90": round(float(np.percentile(zerrs, 90)), 2)},
        "yaw_err_deg": {"mean": round(float(np.mean(yawerrs)), 2), "p90": round(float(np.percentile(yawerrs, 90)), 2)},
        "kp_2d_err_px": {"mean": round(float(np.mean(kperr)), 2), "p90": round(float(np.percentile(kperr, 90)), 2)},
        "by_camera": {k: {"gt": v["gt"], "det": v["det"], "tp": v["tp"],
                          "recall": round(v["tp"] / max(v["gt"], 1), 4),
                          "precision": round(v["tp"] / max(v["det"], 1), 4),
                          "center_err_mm_mean": round(float(np.mean(v["errs"])), 2) if v["errs"] else None}
                      for k, v in sorted(bycam.items())},
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    outp = args.out or os.path.join(args.data, "eval_%s.json" % args.split)
    json.dump(out, open(outp, "w"), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

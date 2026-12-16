#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""光模块 3D bounding box 推理: YOLO11n-Pose(2 类 + 4 顶面角点) + 标定几何.

用法:
  gui-venv311/bin/python tools/tray_yolo_3d_infer.py \
      --image /tmp/real_front.jpg --cam-json /tmp/real_front.json \
      --weights models/yolo_tray_mod3d_pose.pt --out /tmp/real_front_3d.json \
      --vis /tmp/real_front_3d.jpg

输入 cam-json 需要 {cam:{K:[9], mat:[16 column-major], pos:[3]}};
输出每个光模块:
  cls/class_name, conf, center_mm [x,y,z], size_mm [L,W,H], yaw_deg,
  corners_mm (8x3), bbox_2d, keypoints_4x2
"""
import argparse, json, math, os, sys
import numpy as np, cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tray_yolo_3d_eval import (ROOT, L, W, H, HX, HY, HZ, S_FLIP, TOP_Z,
                               cam_from_meta, lift_3d_box)


def project_world(cw, K, Rwc, twc):
    th = Rwc.T @ (np.asarray(cw) - twc)
    pcv = S_FLIP @ th
    if pcv[2] <= 1e-6:
        return None
    p = K @ (pcv / pcv[2])
    return [int(round(p[0])), int(round(p[1]))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--cam-json", required=True)
    ap.add_argument("--weights", default=os.path.join(ROOT, "models/yolo_tray_mod3d_pose.pt"))
    ap.add_argument("--imgsz", type=int, default=768)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--out", default="")
    ap.add_argument("--vis", default="")
    args = ap.parse_args()
    meta = json.load(open(args.cam_json))
    im = cv2.imread(args.image)
    if im is None:
        raise SystemExit("图片读不到: " + args.image)
    K, Rwc, twc = cam_from_meta(meta)
    from ultralytics import YOLO
    model = YOLO(args.weights)
    res = model.predict(im, imgsz=args.imgsz, conf=args.conf, verbose=False)[0]
    out = []
    vis = im.copy() if args.vis else None
    if res.keypoints is not None and len(res.boxes):
        bxy = res.boxes.xyxy.cpu().numpy()
        confs = res.boxes.conf.cpu().numpy()
        clss = res.boxes.cls.cpu().numpy().astype(int)
        kxy = res.keypoints.xy.cpu().numpy()
        for i in range(len(bxy)):
            d = lift_3d_box(kxy[i], clss[i], K, Rwc, twc)
            item = {
                "class_id": int(clss[i]),
                "class_name": "module_pan" if int(clss[i]) == 0 else "module_tray",
                "conf": round(float(confs[i]), 4),
                "center_mm": [round(float(v), 2) for v in d["center"]],
                "size_mm": [L, W, H],
                "yaw_deg": round(math.degrees(float(d["yaw"])), 2),
                "top_z_mm": d["top_z"],
                "corners_mm": [[round(float(v), 2) for v in c] for c in d["corners"]],
                "bbox_2d": [round(float(v), 2) for v in bxy[i]],
                "keypoints_2d": [[round(float(x), 2), round(float(y), 2)] for x, y in kxy[i]],
            }
            out.append(item)
            if vis is not None:
                P = [project_world(c, K, Rwc, twc) for c in d["corners"]]
                col = (0, 255, 0) if item["class_id"] == 0 else (255, 170, 0)
                for a, b in [(0,1),(1,3),(3,2),(2,0),(4,5),(5,7),(7,6),(6,4),(0,4),(1,5),(2,6),(3,7)]:
                    if P[a] and P[b]:
                        cv2.line(vis, tuple(P[a]), tuple(P[b]), col, 2)
                cp = project_world(d["center"], K, Rwc, twc)
                if cp:
                    cv2.circle(vis, tuple(cp), 4, (0, 0, 255), -1)
    result = {"ok": True, "image": args.image, "weights": os.path.relpath(args.weights, ROOT),
              "n": len(out), "boxes_3d": out}
    if args.out:
        json.dump(result, open(args.out, "w"), ensure_ascii=False, indent=2)
    if vis is not None:
        cv2.imwrite(args.vis, vis)
    print(json.dumps({"ok": True, "n": len(out), "out": args.out or None,
                      "vis": args.vis or None,
                      "first": out[0] if out else None}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

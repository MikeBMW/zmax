#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yolo_backbone_snapshot.py — 抓主干网(backbone)每一层的真实特征图, 落盘给三视图页面。

做的是真事: 在 yolov8n 主干每个模块上挂 forward hook, 跑一次真实前向,
每层取 (B,C,H,W) 特征图 → 通道均值场(激活强度) → 自适应降采样到 ≤64 格 → 归一化 0~1。

产出: zmax_data/ss_live/yolo_backbone.json
用法: gui-venv311/bin/python tools/yolo_backbone_snapshot.py [--source 图] [--layers 0-9]
"""
from __future__ import annotations
import argparse, json, os, time
import numpy as np

REPO = "/home/ubuntu/zmax"
OUT = os.path.join(REPO, "zmax_data", "ss_live", "yolo_backbone.json")
DEF_IMG = os.path.join(REPO, "zmax_data", "full_train", "peg_insert", "images", "train", "dm_ep000_s000.png")
MAXG = 64          # 每层最大网格 (超过就平均池化)


def pool2d(a: np.ndarray, gy: int, gx: int) -> np.ndarray:
    """把 HxW 平均池化到 gyxgx (不整除时按边界切块平均)。"""
    h, w = a.shape
    ys = np.linspace(0, h, gy + 1).astype(int)
    xs = np.linspace(0, w, gx + 1).astype(int)
    out = np.zeros((gy, gx), np.float32)
    for i in range(gy):
        for j in range(gx):
            blk = a[ys[i]:max(ys[i] + 1, ys[i + 1]), xs[j]:max(xs[j] + 1, xs[j + 1])]
            out[i, j] = blk.mean() if blk.size else 0.0
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=DEF_IMG)
    ap.add_argument("--weights", default=os.path.join(REPO, "models", "yolo_peg_live.pt"))
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--device", default="0")
    ap.add_argument("--last", type=int, default=9, help="主干最后一个模块下标(含)")
    a = ap.parse_args()

    import cv2
    from ultralytics import YOLO
    img = cv2.imread(a.source)
    if img is None:
        raise SystemExit(f"读不了图: {a.source}")
    m = YOLO(a.weights)
    net = m.model.model

    recs: dict[int, dict] = {}          # 按层存: ultralytics 首次 predict 会先 warmup 跑一遍, 后一遍才是真图
    hooks = []

    def mk(i, mod):
        def h(mm, inp, out):
            o = out[0] if isinstance(out, (list, tuple)) else out
            if not hasattr(o, "shape") or o.dim() != 4:
                return
            t = o[0].float().cpu().numpy()            # (C,H,W)
            chan_mean = t.mean(axis=0)                # 通道均值场
            chan_max = t.max(axis=0)
            C, H, W = t.shape
            gy, gx = min(H, MAXG), min(W, MAXG)
            pm = pool2d(chan_mean, gy, gx)
            px = pool2d(chan_max, gy, gx)
            lo, hi = float(pm.min()), float(pm.max())
            rng = (hi - lo) or 1.0
            recs[i] = ({
                "idx": i, "cls": type(mm).__name__, "shape": [1, int(C), int(H), int(W)],
                "params": sum(p.numel() for p in mm.parameters()),
                "grid": [gx, gy], "native": [W, H], "channels": int(C),
                "stat": {"min": round(lo, 4), "max": round(hi, 4),
                         "mean": round(float(chan_mean.mean()), 4),
                         "std": round(float(chan_mean.std()), 4),
                         "active_ratio": round(float((chan_mean > 0).mean()), 4)},
                "map": np.round((pm - lo) / rng, 4).reshape(-1).tolist(),      # 通道均值 → 0~1
                "peak": np.round((px - px.min()) / ((px.max() - px.min()) or 1.0), 4).reshape(-1).tolist(),
            })
        return h

    for i in range(min(a.last + 1, len(net))):
        hooks.append(net[i].register_forward_hook(mk(i, net[i])))
    m.predict(img[:, :, ::-1], imgsz=a.imgsz, device=a.device, verbose=False)
    for x in hooks:
        x.remove()

    recs_list = [recs[k] for k in sorted(recs)]
    payload = {
        "_doc": "yolov8n 主干网各层真实输出特征图: 通道均值场(0~1) + 通道峰值场, 已降采样到 ≤64×64",
        "_generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": a.source, "weights": os.path.basename(a.weights), "imgsz": a.imgsz,
        "input_hw": [a.imgsz, a.imgsz], "img_hw": [img.shape[0], img.shape[1]],
        "n_modules": len(net), "layers": recs_list,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    print(f"{'层':>3} {'类型':<8} {'输出(B,C,H,W)':<22} {'网格':>9} {'均值':>7} {'std':>7} {'>0比例':>7} {'参数':>9}")
    for r in recs_list:
        s = r["stat"]
        print(f"{r['idx']:>3} {r['cls']:<8} {str(tuple(r['shape'])):<22} "
              f"{r['grid'][0]:>3}x{r['grid'][1]:<4} {s['mean']:>7.3f} {s['std']:>7.3f} "
              f"{s['active_ratio']*100:>6.1f}% {r['params']:>9,}")
    print(f"\n落盘 {OUT}  {os.path.getsize(OUT)//1024}KB  {len(recs_list)} 层")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

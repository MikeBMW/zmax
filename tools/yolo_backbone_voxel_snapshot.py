#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yolo_backbone_voxel_snapshot.py — 把主干网上每个卷积层的权重摊成"1 个数字 = 1 个小方块"。

真实数据: 直接读 yolov8n 主干里每个 nn.Conv2d 的 weight[O,I,kh,kw]。
绘制规则:
    x 轴 = 输入通道 I    y 轴 = 输出通道 O    z 轴 = 卷积核位置 kh*kw
    每个数字 1 块(边长 1mm); 体积太大时只画外壳(内部方块本来就看不见), 并如实记录
颜色: 权重值(正值暖色/负值冷色, 亮度按 |w| 归一)

产出: zmax_data/ss_live/yolo_backbone_voxel.json
"""
from __future__ import annotations
import argparse, json, os, time
import numpy as np

REPO = "/home/ubuntu/zmax"
OUT_DIR = os.path.join(REPO, "zmax_data", "ss_live")
INDEX = os.path.join(OUT_DIR, "yolo_struct_index.json")     # 小文件: 27 层摘要 (~15KB)
OUT = INDEX
CAP = 12000          # 单层最多画多少块 (超出抽稀, 如实写进 stride)
LAST = 9             # 主干 = 模块 0..9


def shell_cells(I: int, O: int, K: int):
    """盒体 I×O×K 的外壳坐标 (每个轴上贴边的格子)。"""
    xs = np.unique(np.array([0, I - 1])) if I > 1 else np.array([0])
    ys = np.unique(np.array([0, O - 1])) if O > 1 else np.array([0])
    zs = np.unique(np.array([0, K - 1])) if K > 1 else np.array([0])
    out = []
    # 六个面 (去重交给 set)
    for x in xs:
        g = np.mgrid[0:O, 0:K]
        out.append(np.stack([np.full(g[0].size, x), g[0].ravel(), g[1].ravel()], 1))
    for y in ys:
        g = np.mgrid[0:I, 0:K]
        out.append(np.stack([g[0].ravel(), np.full(g[0].size, y), g[1].ravel()], 1))
    for z in zs:
        g = np.mgrid[0:I, 0:O]
        out.append(np.stack([g[0].ravel(), g[1].ravel(), np.full(g[0].size, z)], 1))
    a = np.concatenate(out, 0)
    return np.unique(a, axis=0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", default=os.path.join(REPO, "models", "yolo_peg_live.pt"))
    ap.add_argument("--last", type=int, default=LAST)
    ap.add_argument("--cap", type=int, default=CAP)
    a = ap.parse_args()

    from ultralytics import YOLO
    import torch
    m = YOLO(a.weights)
    net = m.model.model
    convs = []
    for i in range(min(a.last + 1, len(net))):
        root = net[i]
        for name, mod in root.named_modules():
            if isinstance(mod, torch.nn.Conv2d):
                w = mod.weight.detach().float().cpu().numpy()
                convs.append({
                    "layer": i, "path": f"{i}.{name}" if name else str(i),
                    "mod": type(mod).__name__,
                    "wshape": list(w.shape), "w": w,
                    "bn": isinstance(getattr(root, name.split(".")[0], None), torch.nn.BatchNorm2d) if name else False,
                })

    layers, tot_all, tot_drawn = [], 0, 0
    wmax = max(float(np.abs(c["w"]).max()) for c in convs) or 1.0
    for c in convs:
        O, I, kh, kw = c["wshape"]
        K = kh * kw
        n_all = I * O * K
        tot_all += n_all
        cells = shell_cells(I, O, K)
        stride = 1
        while len(cells) // (stride ** 2) > a.cap:      # 太大就抽稀 (只影响可见块数, 不影响统计)
            stride += 1
        if stride > 1:
            keep = (cells[:, 0] % stride == 0) & (cells[:, 1] % stride == 0)
            cells = cells[keep]
        # 取对应权重值: weight[o, i, kh_, kw_]
        z = cells[:, 2]
        vals = c["w"][cells[:, 1], cells[:, 0], z // kw, z % kw]
        tot_drawn += len(cells)
        layers.append({
            "layer": c["layer"], "path": c["path"], "type": c["mod"],
            "wshape": [I, O, kh, kw], "kernel": [kh, kw], "cells_axis": [I, O, K],
            "n_weights": n_all, "n_drawn": int(len(cells)), "stride": stride,
            "w_abs_max": round(float(np.abs(vals).max()), 4) if len(vals) else 0.0,
            "w_abs_mean": round(float(np.abs(vals).mean()), 4) if len(vals) else 0.0,
            "w_mean": round(float(vals.mean()), 4) if len(vals) else 0.0,
            "sparsity": round(float((np.abs(vals) < 1e-4).mean()), 4) if len(vals) else 0.0,
            "vox": np.round(np.concatenate([cells, vals[:, None].astype(np.float32) / wmax], 1), 3).tolist(),
        })

    summary = []
    for i, l in enumerate(layers):                 # 每层单独一个小文件, 页面点哪层取哪层
        vox = l.pop("vox")
        fp = os.path.join(OUT_DIR, f"yolo_struct_L{i}.json")
        with open(fp, "w", encoding="utf-8") as f:
            json.dump({"vox": vox}, f, separators=(",", ":"))
        l["file"] = f"yolo_struct_L{i}.json"
        l["file_kb"] = round(os.path.getsize(fp) / 1024)
        summary.append(l)

    payload = {
        "_doc": "yolov8n 主干每个卷积层权重 = 1 个数字 1 个方块(1mm)。x=输入通道 y=输出通道 z=核位置; 值为 w/全局|w|max。每层体素单独存放, 页面按需加载",
        "_generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "weights": os.path.basename(a.weights), "backbone_modules": a.last + 1,
        "w_abs_max": round(wmax, 4),
        "n_conv": len(summary), "n_weights_total": tot_all, "n_voxels_drawn": tot_drawn,
        "layers": summary,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{'模块':>4} {'层名':<12} {'权重(O,I,kh,kw)':<20} {'数字':>8} {'画':>7} {'步长':>4} {'|w|max':>7}")
    for l in layers:
        print(f"{l['layer']:>4} {l['path']:<12} {str(tuple(l['wshape'])).replace(' ','').replace('(','('):<20} "
              f"{l['n_weights']:>8,} {l['n_drawn']:>7,} {l['stride']:>4} {l['w_abs_max']:>7.3f}")
    print(f"\n卷积层 {len(layers)} 个 · 权重数字 {tot_all:,} 个 · 实际绘制方块 {tot_drawn:,} 个")
    print(f"落盘 {OUT}  {os.path.getsize(OUT)/1024:.0f}KB (索引) + {len(summary)} 个层文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# -*- coding: utf-8 -*-
"""一次性把 reports/intact_frenet.pt 导出成纯 numpy 权重 (影子模式用, 不加载 torch).

输出 reports/intact_frenet_np.npz:
  · 各 Linear 层 W/b + 标准化统计 mu_o/sd_o/mu_s/sd_s/mu_g/sd_g (与 frenet_anim_export 同口径)
  · dt_train: 训练帧中位时间间隔 (s), 供影子模式把 ~4Hz 采样增量换算到模型 1 拍口径
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

ROOT = "/home/ubuntu/zmax"
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from intact_frenet_data import TRAJS, build_dataset  # noqa: E402


def main():
    D = build_dataset(TRAJS)
    obs = np.asarray(D["obs"], float)
    state = np.asarray(D["state"], float)
    prev = np.asarray(D["prev"], float)
    tgt = np.asarray(D["tgt"], float)
    T = len(obs)
    blk = np.arange(T) // 25
    tr = np.where((blk % 5) != 0)[0]
    mu_o = obs[tr].mean(0); sd_o = obs[tr].std(0) + 1e-6
    mu_s = state[tr].mean(0); sd_s = state[tr].std(0) + 1e-6
    mu_g = tgt[tr].mean(0); sd_g = tgt[tr].std(0) + 1e-6

    # 训练帧中位时间间隔
    dts = []
    for pa in TRAJS:
        fr = json.load(open(pa))["frames"]
        if "t" not in fr[0]:
            continue
        ts = np.array([f["t"] for f in fr], float)
        dd = np.diff(ts)
        dd = dd[(dd > 0.005) & (dd < 0.5)]
        dts += list(dd)
    dt_train = float(np.median(dts)) if dts else 0.067

    import torch  # 仅导出用一次, 随后进程退出
    ck = os.path.join(ROOT, "reports", "intact_frenet.pt")
    sd = torch.load(ck, map_location="cpu")
    out = {}
    for k, v in sd.items():
        out[k.replace(".", "__")] = v.detach().cpu().numpy().astype(np.float32)
    out["mu_o"] = mu_o.astype(np.float64); out["sd_o"] = sd_o.astype(np.float64)
    out["mu_s"] = mu_s.astype(np.float64); out["sd_s"] = sd_s.astype(np.float64)
    out["mu_g"] = mu_g.astype(np.float64); out["sd_g"] = sd_g.astype(np.float64)
    out["dt_train"] = np.array([dt_train], np.float64)
    p = os.path.join(ROOT, "reports", "intact_frenet_np.npz")
    np.savez(p, **out)
    print("[ok]", p, "layers", len(sd), "dt_train", round(dt_train, 4), "size", os.path.getsize(p))


if __name__ == "__main__":
    main()

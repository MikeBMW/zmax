# -*- coding: utf-8 -*-
"""快速对照实验: INTACT-Frenet 头「直接预测 Δ」vs「残差预测 (prev + f(obs))」, 5 折交叉验证."""
import math
import sys

import numpy as np
import torch
import torch.nn as nn

sys.path.insert(0, "/home/ubuntu/zmax/tools")
from intact_frenet_data import build_dataset, TRAJS

D = build_dataset(TRAJS)
obs = torch.tensor(D["obs"], dtype=torch.float32)
prev = torch.tensor(D["prev"], dtype=torch.float32)
tgt = torch.tensor(D["tgt"], dtype=torch.float32)
T = len(obs)
blk = np.arange(T) // 25
W = torch.tensor([1 / 36.0, 1 / 0.09, 1 / 0.09, 1.0, 1.0, 1.0])


def run(fold, mode, epochs=300):
    va = ((blk + fold) % 5 == 0)
    tr = ~va
    torch.manual_seed(0)
    net = nn.Sequential(nn.Linear(obs.shape[1], 96), nn.GELU(),
                        nn.Linear(96, 96), nn.GELU(), nn.Linear(96, 6))
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=5e-2)
    idx_tr = np.where(tr)[0]
    for _ in range(epochs):
        net.train()
        perm = idx_tr.copy(); np.random.shuffle(perm)
        for i in range(0, len(perm), 32):
            idx = torch.tensor(perm[i:i + 32])
            out = net(obs[idx])
            p = out + prev[idx] if mode == "resid" else out
            loss = (W * (p - tgt[idx]) ** 2).mean()
            opt.zero_grad(); loss.backward(); opt.step()
    net.eval()
    with torch.no_grad():
        vi = torch.tensor(np.where(va)[0])
        o = net(obs[vi])
        p = o + prev[vi] if mode == "resid" else o
        e = (p - tgt[vi]).abs()
        return float(e[:, 0].mean()), float(e[:, 1:3].mean()), math.degrees(float(e[:, 3:].mean()))


def baselines():
    """同 5 折的平凡基线: zero / 训练集均值 / 上一拍增量"""
    out = {k: [] for k in ("zero", "mean", "last")}
    for f in range(5):
        va = ((blk + f) % 5 == 0)
        tr = ~va
        gt = tgt[va]
        for name, p in (("zero", torch.zeros_like(gt)),
                        ("mean", tgt[tr].mean(0, keepdim=True).expand_as(gt)),
                        ("last", prev[va])):
            e = (p - gt).abs()
            out[name].append((float(e[:, 0].mean()), float(e[:, 1:3].mean()),
                              math.degrees(float(e[:, 3:].mean()))))
    for k, v in out.items():
        a = np.array(v)
        print("baseline %-5s axial %.2f radial %.2f rot %.2f"
              % (k, a[:, 0].mean(), a[:, 1].mean(), a[:, 2].mean()), flush=True)


if __name__ == "__main__":
    baselines()
    for mode in ("direct", "resid"):
        r = np.array([run(f, mode) for f in range(5)])
        print(mode, "axial %.2f radial %.2f rot %.2f"
              % (r[:, 0].mean(), r[:, 1].mean(), r[:, 2].mean()), flush=True)

# -*- coding: utf-8 -*-
"""影子模式离线同口径评估: 7盘实采轨迹 → 训练同口径 Bishop 标架 + 模型预测 vs 基线

为什么需要: 在线 shadow 用 corridor.json 的"安全通过道中心线"当参考线, 与训练时的
中心线(=平滑真机轨迹)口径不同, 径向偏差大 → 大量样本落在管道外。本脚本把 7 盘实采
轨迹(4Hz TCP, reports/frenet_shadow_traj_*.jsonl)按 train_intact_frenet 完全同口径
重建: 中心线=平滑轨迹, 单调 cursor 投影, |Δs|<=30 & |Δω|<=1.2 过滤, prev/tgt 按
dt_train 归一 → 对每件报 model / zero / last_prev 三基线误差, 并导出示例曲线。
"""
from __future__ import annotations

import glob
import json
import math
import os
import sys

import numpy as np

ROOT = "/home/ubuntu/zmax"
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from lerobot.manifold.corridor_frenet import CorridorFrame, rpy_to_R  # noqa: E402
from frenet_shadow_worker import Frn  # noqa: E402

REPORTS = os.path.join(ROOT, "reports")
OUT = os.path.join(REPORTS, "frenet_shadow_eval.json")


def _smooth(A, k=11):
    out = A.copy()
    h = k // 2
    for j in range(3):
        out[:, j] = np.convolve(A[:, j], np.ones(k) / k, mode="same")
        out[:h, j] = A[:h, j]
        out[-h:, j] = A[-h:, j]
    return out


def _err(pred, act):
    e = np.abs(np.asarray(pred, float) - np.asarray(act, float))
    return (float(e[0]), float(e[1:3].mean()), math.degrees(float(e[3:].mean())))


def load_segments(paths):
    rows = []
    for p in paths:
        for ln in open(p):
            try:
                r = json.loads(ln)
            except Exception:                                      # noqa: BLE001
                continue
            if "t" in r and "p" in r and "rpy" in r:
                rows.append(r)
    rows.sort(key=lambda r: r["t"])
    segs, cur = [], None
    import math as _m
    for r in rows:
        jump = 0.0
        if cur is not None:
            jump = _m.dist(r["p"], cur[-1]["p"])
        if (cur is None or r["side"] != cur[-1]["side"]
                or r["t"] - cur[-1]["t"] > 1.2 or r["t"] - cur[-1]["t"] < 0.03
                or jump > 1500.0 * max(r["t"] - cur[-1]["t"], 0.05) + 10.0):
            cur = [r]
            segs.append(cur)
        else:
            cur.append(r)
    return segs


def main():
    frn = Frn(os.path.join(REPORTS, "intact_frenet_np.npz"))
    paths = sorted(glob.glob(os.path.join(REPORTS, "frenet_shadow_traj_*.jsonl")))
    segs = load_segments(paths)
    res = {"model": [], "zero": [], "last_prev": []}
    by_side = {"R": [], "L": []}
    pieces = []
    example = None
    k_all = []
    for seg in segs:
        if len(seg) < 12:
            continue
        P = np.array([r["p"] for r in seg], float)
        R = np.array([rpy_to_R(*np.radians(r["rpy"])) for r in seg], float)
        if float(np.linalg.norm(P[-1] - P[0])) < 60.0:
            continue
        cf = CorridorFrame(_smooth(P, 7 if len(P) < 25 else 11), step=4.0)
        h = None
        S, DN, DB, OM = [], [], [], []
        for i in range(len(P)):
            q = cf.project(P[i], R[i], s_hint=h, window=30.0)
            h = q["s"]
            S.append(q["s"]); DN.append(q["d_N"]); DB.append(q["d_B"]); OM.append(q["omega"])
        S, DN, DB, OM = map(np.asarray, (S, DN, DB, OM))
        # 只保留单程(单调前进)段 — 训练数据是真机单程轨迹; 绿翻面来回多程的段不过
        smono = np.array([cf.project(P[i], R[i])["s"] for i in range(len(P))])
        dsm = np.diff(smono)
        if float((dsm < -3.0).mean()) > 0.15 or float(np.abs(DN).max()) > 120.0:
            continue
        ts = np.array([r["t"] for r in seg], float)
        dt = np.diff(ts)
        dt_med = float(np.median(dt[dt > 0])) if (dt > 0).any() else 0.25
        k = frn.dt_train / max(dt_med, 1e-3)             # 换算到训练拍口径
        ds = np.diff(S) * k; ddn = np.diff(DN) * k; ddb = np.diff(DB) * k
        dom = np.diff(OM, axis=0) * k
        ok = (np.abs(ds) <= 30.0) & (np.abs(dom).max(axis=1) <= 1.2)
        n = int(ok.sum())
        if n < 5:
            continue
        st = np.column_stack([S[:-1] / max(cf.L, 1e-6), DN[:-1], DB[:-1], OM[:-1]])
        dl = np.column_stack([ds, ddn, ddb, dom])
        pv = np.zeros_like(dl)
        pv[1:, :] = np.where((ok[:-1] & ok[1:])[:, None], dl[:-1], 0.0)
        pm, pz, pl = [], [], []
        curve = []
        for i in np.where(ok)[0]:
            pred = frn.predict(st[i], pv[i])
            gt = dl[i]
            pm.append(_err(pred, gt)); pz.append(_err(np.zeros(6), gt)); pl.append(_err(pv[i], gt))
            curve.append(dict(t=float(ts[i]), s=round(float(S[i]), 2),
                              pred=[round(float(v), 3) for v in pred],
                              gt=[round(float(v), 3) for v in gt],
                              dN=round(float(DN[i]), 2), dB=round(float(DB[i]), 2)))
        res["model"] += pm; res["zero"] += pz; res["last_prev"] += pl
        by_side[seg[0]["side"]] += pm
        pieces.append(dict(side=seg[0]["side"], ring=seg[0].get("ring"), n=n,
                           dt_med=round(dt_med, 3), L=round(float(cf.L), 1),
                           model=tuple(np.round(np.mean(pm, 0), 2)),
                           zero=tuple(np.round(np.mean(pz, 0), 2)),
                           last_prev=tuple(np.round(np.mean(pl, 0), 2))))
        if example is None or n > example["n"]:
            example = dict(side=seg[0]["side"], ring=seg[0].get("ring"), n=n,
                           dt_med=round(dt_med, 3), L=round(float(cf.L), 1),
                           path=[[round(float(v), 2) for v in p] for p in P],
                           s=[round(float(v), 2) for v in S],
                           curve=curve)

    def agg(lst):
        if not lst:
            return None
        a = np.array(lst, float)
        return dict(n=len(a), axial_mm=round(float(a[:, 0].mean()), 3),
                    radial_mm=round(float(a[:, 1].mean()), 3),
                    rot_deg=round(float(a[:, 2].mean()), 3))

    out = dict(ts=__import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
               source="7盘实采 arm_state 4Hz TCP → 同训练口径(平滑轨迹中心线, fold0 权重)",
               dt_train=round(frn.dt_train, 4),
               n_segments=len(pieces), n_samples=sum(p["n"] for p in pieces),
               metrics=dict(model=agg(res["model"]), zero=agg(res["zero"]),
                            last_prev=agg(res["last_prev"])),
               by_side={k2: agg(v) for k2, v in by_side.items()},
               pieces=pieces, example=example)
    with open(OUT + ".tmp", "w") as f:
        json.dump(out, f, ensure_ascii=False)
    os.replace(OUT + ".tmp", OUT)
    print(json.dumps(dict(n_segments=len(pieces), n_samples=out["n_samples"],
                          metrics=out["metrics"], by_side=out["by_side"]),
                     ensure_ascii=False, indent=1))
    for p in pieces[:12]:
        print(p)


if __name__ == "__main__":
    main()

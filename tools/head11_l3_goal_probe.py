#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🧪 ①-c "给目标"探针: (z_t, z_goal) → 到目标的位移 Δp  —— 这才是大脑真正的工作模式。

①-b 的 LeWM 列用了**真实未来动作**当输入, 它证明的是"rollout 潜在里能读出运动",
不等于"大脑能选方向"(等于给了半个答案)。真正该测的是: 只给视觉 —— 当前帧 + 目标帧,
能不能读出"往哪走、走多远"。这正是 INTACT get_action 的模式。

特征 (全部只来自视觉, 不喂动作):
  A  z_t                      当前帧
  B  z_t ⊕ z_goal             当前 + 目标
  C  z_t ⊕ (z_goal − z_t)     当前 + 潜空间目标差
目标: Δp = p_end − p_t (mm, 数据集 observation.state 真值), 折 = leave-one-episode-out
基线: zero (不动) / mean
判据: MAE 比 zero 低 ≥10% 才算"能给方向"。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from head11_l3_probe import DS, SHM, T_HIST, evaluate, rpc  # noqa: E402


def enc_window(cap, idxs, cv2):
    frames = []
    for j in idxs:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(j))
        okf, im = cap.read()
        if not okf:
            return None
        frames.append(cv2.resize(im, (256, 256), interpolation=cv2.INTER_AREA))
    px = np.stack([np.transpose(f[..., ::-1].astype(np.float32) / 255.0, (2, 0, 1))
                   for f in frames], 0)[None]
    p0 = os.path.join(SHM, "l3goal_%d_%d.npz" % (os.getpid(), int(time.time() * 1e6) % 10 ** 9))
    np.savez(p0, images=px)
    try:
        r = rpc("/stage/encode", {"bag": p0})
        if not r.get("ok"):
            raise RuntimeError(r.get("reason") or r)
        emb = np.asarray(np.load(r["out_npz"])["embeds"], np.float32)      # [1,N,D]
        return emb.mean(axis=1).ravel()
    finally:
        try:
            os.remove(p0)
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", default="0,1,2,3")
    ap.add_argument("--stride", type=int, default=4)
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    import cv2  # noqa: PLC0415
    import pyarrow.parquet as pq  # noqa: PLC0415

    eps = [int(x) for x in a.episodes.split(",") if x.strip()]
    meta = {int(r["episode_index"]): r for r in
            pq.read_table(os.path.join(DS, "meta/episodes/chunk-000/file-000.parquet")).to_pylist()}
    tbf = sorted(glob.glob(os.path.join(DS, "data/**/*.parquet"), recursive=True))[0]
    cols = pq.read_table(tbf, columns=["observation.state", "episode_index"]).to_pylist()

    Zt, Zg, Zd, Y, G = [], [], [], [], []
    t0 = time.time()
    for e in eps:
        m = meta.get(e)
        if not m:
            continue
        f0, ln = int(m["dataset_from_index"]), int(m["length"])
        vf = os.path.join(DS, "videos/observation.image/chunk-000/file-%03d.mp4"
                          % int(m["videos/observation.image/file_index"]))
        cap = cv2.VideoCapture(vf)
        nv = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if not cap.isOpened() or nv < 5:
            print("ep%d 视频打不开" % e); continue
        k = (ln - 1) / max(1, nv - 1)
        z_goal = enc_window(cap, [nv - 1, nv - 1, nv - 1], cv2)      # 目标帧 (ep 末帧)
        if z_goal is None:
            print("ep%d 目标帧编码失败" % e); continue
        p_end = np.asarray(cols[f0 + ln - 1]["observation.state"][0:3], float)
        idxs = list(range(T_HIST - 1, nv - 2, a.stride))
        n_ok = 0
        for i in idxs:
            zt = enc_window(cap, [i - 2, i - 1, i], cv2)
            if zt is None:
                continue
            p_t = np.asarray(cols[f0 + int(round(i * k))]["observation.state"][0:3], float)
            Zt.append(zt); Zg.append(z_goal); Zd.append(z_goal - zt)
            Y.append((p_end - p_t) * 1000.0); G.append(e); n_ok += 1
            if n_ok % 15 == 0:
                print("  ep%d %d/%d  %.0fs" % (e, n_ok, len(idxs), time.time() - t0))
        cap.release()
        print("ep%d 采样 %d 个 (视频 %d 帧)" % (e, n_ok, nv))

    if len(G) < 60:
        print("样本太少 (%d)" % len(G)); return 3
    Zt, Zg, Zd = (np.asarray(x, np.float32) for x in (Zt, Zg, Zd))
    Y, G = np.asarray(Y, float), np.asarray(G)
    print("\n样本=%d  episode=%s  Δp 标准差(mm)=%s" % (
        len(Y), sorted(set(G.tolist())), np.round(Y.std(0), 2)))

    feats = {
        "A_zt": (Zt, "z_t 当前帧"),
        "B_zt_zgoal": (np.concatenate([Zt, Zg], 1), "z_t ⊕ z_goal"),
        "C_zt_zdiff": (np.concatenate([Zt, Zd], 1), "z_t ⊕ (z_goal − z_t)"),
    }
    rep = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "episodes": eps, "stride": a.stride,
           "n": int(len(Y)), "y_std_mm": [round(float(v), 2) for v in Y.std(0)],
           "elapsed_s": round(time.time() - t0, 1), "results": {}}
    for key, (F, label) in feats.items():
        d = evaluate(F, Y, G, "→ Δp 到目标")
        rep["results"][key] = d
        print("\n%s  (n=%d)" % (label, d["n"]))
        for m in ("zero", "mean", "ridge", "mlp"):
            v = d.get(m)
            if not v:
                print("  %-6s 不可用" % m); continue
            print("  %-6s R² %+.3f  MAE %.2fmm [%s]" % (
                m, v["r2_mean"], v["mae_mm"], " ".join("%.2f" % x for x in v["mae_per_dim"])))
        print("  → vs 不动基线: %+.1f%%   判定: %s" % (
            d["verdict"]["gain_vs_zero_pct"], "可解" if d["verdict"]["pass"] else "不可解"))

    out = a.out or os.path.join(os.path.dirname(DS).rsplit("external", 1)[0], "reports",
                                "head11_l3_goal_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print("\n报告: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

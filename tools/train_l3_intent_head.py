#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🎯 训练 L3 粗意图头: (z_t ⊕ z_goal) → 到目标的位移 Δp(mm)。

口径 (不夸大的部分全写在 meta 里):
  · 数据: peg 数据集若干 episode; goal = **该 episode 的末帧** (已知目标图, 运行时同样有)
  · 特征: SmolVLA 服务 /stage/encode 的 token 均值 (当前帧 + 目标帧), 不含动作
  · 模型: ridge (闭式, 无随机性, 可复现) —— 目的是判"可解性"与给一个可交付的初版头
  · 折: leave-one-episode-out, 报 pooled R² 与 MAE(mm); 同时存"不动"基线
  · 头上线口径: **粗意图** (典型 39mm), 只驱动方向/先验; 毫米级由视觉几何 + QP 盒约束收口

产物: models/l3_intent_head.npz (mu/sd/W/b) + models/l3_intent_head.json (指标与溯源)
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from head11_l3_probe import DS, T_HIST, rpc  # noqa: E402
from head11_l3_goal_probe import enc_window  # noqa: E402

ROOT = "/home/ubuntu/zmax"
CKPT = os.path.join(ROOT, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")
OUT_NPZ = os.path.join(ROOT, "models/l3_intent_head.npz")
OUT_META = os.path.join(ROOT, "models/l3_intent_head.json")


def sha12(path_glob: str) -> str:
    fs = sorted(glob.glob(path_glob))
    if not fs:
        return "缺"
    h = hashlib.sha256()
    with open(fs[0], "rb") as f:
        for _ in range(64):
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()[:12]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", default="0,1,2,3,4,5")
    ap.add_argument("--stride", type=int, default=6)
    ap.add_argument("--alpha", type=float, default=1.0)
    a = ap.parse_args()

    import cv2  # noqa: PLC0415
    import pyarrow.parquet as pq  # noqa: PLC0415

    st = rpc("/status")
    if not st.get("loaded"):
        print("SmolVLA 未加载"); return 2
    eps = [int(x) for x in a.episodes.split(",") if x.strip()]
    meta_ep = {int(r["episode_index"]): r for r in
               pq.read_table(os.path.join(DS, "meta/episodes/chunk-000/file-000.parquet")).to_pylist()}
    tbf = sorted(glob.glob(os.path.join(DS, "data/**/*.parquet"), recursive=True))[0]
    cols = pq.read_table(tbf, columns=["observation.state"]).to_pylist()

    F, Y, G = [], [], []
    t0 = time.time()
    for e in eps:
        m = meta_ep.get(e)
        if not m:
            print("跳过 ep%d (无 meta)" % e); continue
        f0, ln = int(m["dataset_from_index"]), int(m["length"])
        vf = os.path.join(DS, "videos/observation.image/chunk-000/file-%03d.mp4"
                          % int(m["videos/observation.image/file_index"]))
        cap = cv2.VideoCapture(vf)
        nv = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if not cap.isOpened() or nv < 5:
            print("ep%d 视频打不开" % e); continue
        k = (ln - 1) / max(1, nv - 1)
        zg = enc_window(cap, [nv - 1] * 3, cv2)
        p_end = np.asarray(cols[f0 + ln - 1]["observation.state"][0:3], float)
        idxs = list(range(T_HIST - 1, nv - 2, a.stride))
        n_ok = 0
        for i in idxs:
            zt = enc_window(cap, [i - 2, i - 1, i], cv2)
            if zt is None:
                continue
            p_t = np.asarray(cols[f0 + int(round(i * k))]["observation.state"][0:3], float)
            F.append(np.concatenate([zt, zg])); Y.append((p_end - p_t) * 1000.0)
            G.append(e); n_ok += 1
        cap.release()
        print("ep%d 采 %d 个  %.0fs" % (e, n_ok, time.time() - t0))

    if len(G) < 80:
        print("样本太少 %d, 不训" % len(G)); return 3
    F, Y, G = np.asarray(F, np.float32), np.asarray(Y, float), np.asarray(G)

    # leave-one-episode-out: 只用来报数 (最终模型用全部数据)
    err = np.zeros_like(Y)
    for g in sorted(set(G.tolist())):
        te = G == g
        tr = ~te
        mu, sd = F[tr].mean(0), F[tr].std(0) + 1e-8
        Xs = (F[tr] - mu) / sd
        W = np.linalg.solve(Xs.T @ Xs + a.alpha * np.eye(Xs.shape[1]), Xs.T @ (Y[tr] - Y[tr].mean(0)))
        err[te] = ((F[te] - mu) / sd) @ W + Y[tr].mean(0) - Y[te]
    cv_mae = float(np.abs(err).mean())
    cv_mae_dim = np.abs(err).mean(0)
    ss_res = (err ** 2).sum(0)
    ss_tot = ((Y - Y.mean(0)) ** 2).sum(0) + 1e-12
    cv_r2 = float((1 - ss_res / ss_tot).mean())
    zero_mae = float(np.abs(Y).mean())
    zero_mae_dim = np.abs(Y).mean(0)

    # 最终模型: 全部数据
    mu, sd = F.mean(0), F.std(0) + 1e-8
    Xs = (F - mu) / sd
    W = np.linalg.solve(Xs.T @ Xs + a.alpha * np.eye(Xs.shape[1]), Xs.T @ (Y - Y.mean(0)))
    b = Y.mean(0)

    os.makedirs(os.path.dirname(OUT_NPZ), exist_ok=True)
    np.savez(OUT_NPZ, mu=mu, sd=sd, W=W, b=b, feat_dim=np.array([F.shape[1]]))
    meta = {
        "kind": "l3_coarse_intent_head", "model": "ridge", "alpha": a.alpha,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "features": "concat(mean_tokens(z_t), mean_tokens(z_goal)) from SmolVLA /stage/encode",
        "feat_dim": int(F.shape[1]), "target": "Δp = p_goal − p_now (mm, observation.state[0:3])",
        "goal_definition": "该 episode 的末帧 (运行时给目标图)",
        "episodes": sorted(set(G.tolist())), "n": int(len(Y)), "stride": a.stride,
        "cv": "leave-one-episode-out",
        "cv_r2": round(cv_r2, 4), "cv_mae_mm": round(cv_mae, 3),
        "cv_mae_per_dim_mm": [round(float(v), 2) for v in cv_mae_dim],
        "zero_mae_mm": round(zero_mae, 3),
        "zero_mae_per_dim_mm": [round(float(v), 2) for v in zero_mae_dim],
        "gain_vs_zero_pct": round(100 * (zero_mae - cv_mae) / zero_mae, 1),
        "y_std_mm": [round(float(v), 2) for v in Y.std(0)],
        "usage_caveat": "粗意图: 只驱动方向/先验; 毫米级定位与不撞碎由视觉几何 + QP 盒约束收口",
        "weights": os.path.basename(OUT_NPZ),
        "provenance": {
            "smolvla_ckpt": os.path.relpath(CKPT, ROOT),
            "ckpt_config_sha12": sha12(os.path.join(CKPT, "config.json")),
            "dataset": os.path.relpath(DS, ROOT),
            "video_fps": 25,
            "encoder": "smolvla_model_service /stage/encode (unix socket)",
        },
    }
    with open(OUT_META, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)

    print("\n样本 %d  feat %d" % (len(Y), F.shape[1]))
    print("CV(leave-one-episode-out): R² %+.3f   MAE %.2fmm  不动基线 %.2fmm  增益 %+.1f%%" % (
        cv_r2, cv_mae, zero_mae, meta["gain_vs_zero_pct"]))
    print("逐轴 MAE(mm) %s   （不动 %s）" % (
        np.round(cv_mae_dim, 2).tolist(), np.round(zero_mae_dim, 2).tolist()))
    print("已存: %s\n      %s" % (OUT_NPZ, OUT_META))
    return 0


if __name__ == "__main__":
    sys.exit(main())

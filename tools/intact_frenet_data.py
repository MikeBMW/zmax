# -*- coding: utf-8 -*-
"""真机轨迹 → INTACT-Frenet 增量数据集 (纯 numpy, 不依赖 torch)

样本口径 (杜绝泄漏: 目标增量绝不进观测):
  · state (6): s/L, d_N, d_B, ω(3)     —— 当前拍在管道里的位置/姿态 (Frenet 坐标)
  · prev  (6): 上一拍的 Frenet 增量 Δ   —— t=0 或被剔帧后置零
  · tgt   (6): 本拍要预测的 Δ = (Δs, Δd_N, Δd_B, Δω_N, Δω_B, Δω_T)
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from lerobot.manifold.corridor_frenet import CorridorFrame, rpy_to_R

TRAJ = os.path.join(ROOT, "zmax_data", "rokae_sdk", "real_traj_demo.json")
TRAJS = [
    TRAJ,
    os.path.join(ROOT, "zmax_data", "rokae_sdk", "real_traj_teach.json"),
    os.path.join(ROOT, "zmax_data", "traj_phase", "phase251_20261124", "geo_raw.json"),
]
# 550C 自主闭环自采集数据 (见 tools/frenet_self_loop.py): 冒号分隔的额外轨迹文件
_EXTRA = [p for p in (os.environ.get("FRENET_EXTRA_TRAJS") or "").split(":") if p]
if _EXTRA:
    TRAJS = TRAJS + _EXTRA


def _quat_to_R(q):
    """w,x,y,z → 3x3"""
    w, x, y, z = [float(v) for v in q]
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def load_frames(path):
    """统一读真机轨迹 → (P[N,3] mm, R[N,3,3])"""
    fr = json.load(open(path))["frames"]
    P = np.array([f["p"] for f in fr], float)
    if "rpy" in fr[0]:
        R = np.array([rpy_to_R(*f["rpy"]) for f in fr], float)
    elif "q" in fr[0]:
        R = np.array([_quat_to_R(f["q"]) for f in fr], float)
    else:
        R = None
    return P, R


def _smooth(A, k=11):
    """滑动平均 (端部原值保持)"""
    out = A.copy()
    h = k // 2
    for j in range(3):
        out[:, j] = np.convolve(A[:, j], np.ones(k) / k, mode="same")
        out[:h, j] = A[:h, j]
        out[-h:, j] = A[-h:, j]
    return out


def build_dataset(paths=None, structured_frac=0.85, max_step=30.0,
                  jump_mm=60.0, max_wrot=1.2):
    """paths: 单个路径 或 路径列表 (多段真机轨迹拼数据集)"""
    if paths is None:
        paths = TRAJ
    if isinstance(paths, str):
        paths = [paths]
    allP, allR = [], []
    for pa in paths:
        P, R = load_frames(pa)
        if R is None:                      # 无姿态的轨迹只用来给中心线不参与训练
            continue
        # 统一 TCP 到吸嘴端 (法兰沿工具 z 轴偏移 mouth)
        P = P + R[:, :, 2] * 81.6
        allP.append(P); allR.append(R)
    P = np.vstack(allP); R = np.vstack(allR)

    d = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cut = np.where(d > jump_mm)[0]
    segs, a = [], 0
    for c in list(cut) + [len(P) - 1]:
        segs.append((int(a), int(c) + 1))
        a = int(c) + 1

    states, prevs, tgts, structs = [], [], [], []
    cf0, L0 = None, 0.0
    n_drop = 0
    for ia, ib in segs:
        if ib - ia < 25:                        # 太短无连续增量
            continue
        Q, QR = P[ia:ib], R[ia:ib]
        cf = CorridorFrame(_smooth(Q, 11), step=4.0)   # 中心线 = 标称轨迹(平滑)
        if cf0 is None:
            cf0, L0 = cf, cf.L
        h, s, dn, db, om = None, [], [], [], []
        for i in range(len(Q)):                 # 单调 cursor 投影 (与服务 /correct 同口径)
            q = cf.project(Q[i], QR[i], s_hint=h, window=30.0)
            h = q["s"]
            s.append(q["s"]); dn.append(q["d_N"]); db.append(q["d_B"]); om.append(q["omega"])
        s, dn, db, om = map(np.asarray, (s, dn, db, om))

        ds = np.diff(s); ddn = np.diff(dn); ddb = np.diff(db); dom = np.diff(om, axis=0)
        ok = (np.abs(ds) <= max_step) & (np.abs(dom).max(axis=1) <= max_wrot)
        n_drop += int((~ok).sum())

        st = np.column_stack([s[:-1] / max(cf.L, 1e-6), dn[:-1], db[:-1], om[:-1]])
        dl = np.column_stack([ds, ddn, ddb, dom])
        pv = np.zeros_like(dl)
        pair = ok[:-1] & ok[1:]                 # 上一拍增量只在不跨剔帧时有效
        pv[1:, :] = np.where(pair[:, None], dl[:-1], 0.0)
        states.append(st[ok]); tgts.append(dl[ok]); prevs.append(pv[ok])
        structs.append((s[:-1][ok] > structured_frac * cf.L).astype(np.float32))
        L0 = max(L0, cf.L)

    state = np.vstack(states); prev = np.vstack(prevs)
    tgt = np.vstack(tgts); struct = np.concatenate(structs)
    # 上一拍真实位移(世界系 mm) 与 速度: 作为额外观测 (与 prev 同源但同尺度可比)
    # obs = state(6) + prev(6) + [prev_pos_norm(1), prev_rot_norm(1)]
    obs = np.column_stack([state, prev,
                           np.linalg.norm(prev[:, :3], axis=1),
                           np.linalg.norm(prev[:, 3:], axis=1)])
    return dict(state=state, prev=prev, tgt=tgt, struct=struct, obs=obs,
                corridor=cf0, L=L0, n_frames=len(P), n_samples=int(len(state)),
                dropped=n_drop, n_segs=len(states))

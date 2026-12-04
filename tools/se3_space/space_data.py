"""把真机位姿录制变成「空间→下一步动作」的监督样本.

来源: zmax_data/pose_records/rec_*/poses.jsonl (rokae SDK 真值, 5Hz)
一条样本: 最近 K 步的相对运动历史 → 下一步的相对运动 (se(3) 6 维)
全部特征都是**相对量**, 所以对全局刚体变换严格等变 —— 模型学的是空间的局部几何,
不是"第 3 个点应该在哪"这种位置记忆.
"""
import json
import os

import numpy as np

import se3_core as S

REC_DEFAULT = "/home/ubuntu/zmax/zmax_data/pose_records/rec_20261111_181020/poses.jsonl"


def load_series(path=REC_DEFAULT):
    """→ dict(p[N,3] m, q[N,4] wxyz, joint[N,7] rad, speed[N] mm/s, moving[N] bool, dt float, gaps[list])
    录制文件里混有 {"gap_s","at"} 元数据行(录制中断) —— 跳过它们, 但把中断位置记下来,
    跨中断的滑窗不许进训练集(那是两段轨迹硬拼的)。
    """
    rows, gaps = [], []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if "x" not in r:
                if "gap_s" in r:
                    gaps.append(len(rows))   # 中断发生在第 len(rows) 个有效样本之前
                continue
            rows.append(r)
    p = np.array([[r["x"], r["y"], r["z"]] for r in rows], float)
    q = np.array([[r["qw"], r["qx"], r["qy"], r["qz"]] for r in rows], float)
    q = S.qnorm(q)
    joint = np.zeros((len(rows), 7))
    for i, r in enumerate(rows):
        j = list(r.get("joint") or [])[:7]
        joint[i, :len(j)] = j
    speed = np.array([float(r.get("speed_mm_s", 0.0)) for r in rows], float)
    moving = np.array([bool(r.get("moving", True)) for r in rows], bool)
    ts = np.array([float(r.get("ts", 0.0)) for r in rows], float)
    dt = float(np.median(np.diff(ts))) if len(ts) > 1 else 0.2
    return {"p": p, "q": q, "joint": joint, "speed": speed, "moving": moving,
            "dt": dt, "gaps": gaps, "n_rows": len(rows)}


def derive_steps(ser):
    """逐步相对运动 ξ_t = log(T_t^{-1} T_{t+1}) ∈ R^6, 以及关节增量."""
    R = S.q_to_R(ser["q"])
    xi = S.relative_xi(R[:-1], ser["p"][:-1], R[1:], ser["p"][1:])
    dj = np.diff(ser["joint"], axis=0)
    return xi, dj  # [N-1, 6], [N-1, 7]


def feature_from_poses(P, Q, dt, use_speed=True):
    """最近 K+1 个位姿 (P:[K+1,3], Q:[K+1,4], P[0]=当前) → 特征.
    两组量都表达在**当前 body 系**里:
      · xi[k]  = log(T_k^{-1} T_{k+1})      每步相对运动 (动作本身)
      · rel[k] = R_0^T (p_k - p_0)          最近 K 个点在当前位姿下的精确坐标
    rel 就是「空间里的精确点」—— 直线段它共线, 转弯段它给出曲率, 模型据此推下一个点.
    两组都是相对量 ⇒ 对全局刚体变换严格不变 (等变), 且闭环 rollout 能自洽复算.
    """
    P = np.asarray(P, float)
    Q = np.asarray(Q, float)
    R = S.q_to_R(Q)
    rel = (P[1:] - P[0]) @ R[0]                       # [K,3]
    xi = S.relative_xi(R[:-1], P[:-1], R[1:], P[1:])   # [K,6] 最近在前
    f = [xi.reshape(-1), rel.reshape(-1)]
    if use_speed:
        v = np.linalg.norm(xi[0, :3]) / max(dt, 1e-6)          # m/s
        w = np.linalg.norm(xi[0, 3:]) / max(dt, 1e-6)          # rad/s
        # 段几何: 近段直线度 (rel 点对主轴的拟合残差) 越小越像直线插补
        X = rel - rel.mean(0)
        sv = np.linalg.svd(X, compute_uv=False) if len(X) > 1 else np.ones(3)
        straightness = float(sv[0] / (sv.sum() + 1e-12))
        f.append(np.array([v * 10.0, w, straightness]))
    return np.concatenate(f)


def build_samples(ser, K=8, use_speed=True, max_step_m=0.15):
    """滑窗样本. X[N,F], Y[N,6], idx(步号).
    样本 t 用 ξ[t-K..t-1] 预测 ξ[t] (0 基, 在 xi 序列上).
    特征只有 ξ 历史 (+由其导出的速度) —— 关节角不进特征, 否则闭环 rollout 无法自洽.
    排除: 跨录制中断(gap)的窗口、单步 > max_step_m 的瞬态跳变(复位冲击).
    """
    xi, dj = derive_steps(ser)
    n = len(xi)
    dt = ser["dt"]
    gap_steps = {g - 1 for g in ser.get("gaps", [])}
    big = set(np.where(np.linalg.norm(xi[:, :3], axis=1) > max_step_m)[0].tolist())
    bad = gap_steps | big
    feats, ys, idx = [], [], []
    for t in range(K, n):
        if any(s in bad for s in range(t - K, t + 1)):
            continue
        idxs = list(range(t, t - K - 1, -1))
        feats.append(feature_from_poses(ser["p"][idxs], ser["q"][idxs], dt, use_speed))
        ys.append(xi[t])
        idx.append(t)
    X = np.asarray(feats, float)
    Y = np.asarray(ys, float)
    return X, Y, np.asarray(idx)


def split_by_time(n_samples, K, n_total_steps, train=0.65, val=0.13):
    """按时间切块 (相邻滑窗高度相关, 绝不能随机打散跨块)."""
    i0 = K
    i1 = n_total_steps - 1
    span = i1 - i0
    tr_end = i0 + int(span * train)
    va_end = tr_end + int(span * val)
    return tr_end, va_end


def standardize(Xtr, Xva, Xte):
    mu = Xtr.mean(0)
    sd = Xtr.std(0)
    sd[sd < 1e-8] = 1.0
    return (Xtr - mu) / sd, (Xva - mu) / sd, (Xte - mu) / sd, mu, sd


def build_all(path=REC_DEFAULT, K=8, use_speed=True, y_scale=1.0):
    ser = load_series(path)
    X, Y, idx = build_samples(ser, K=K, use_speed=use_speed)
    n_steps = len(ser["p"]) - 1
    tr_end, va_end = split_by_time(len(X), K, n_steps)
    # 样本下标 j 对应 xi 步号 idx[j]; 用它对齐时间切分
    m_tr = idx < tr_end
    m_va = (idx >= tr_end) & (idx < va_end)
    m_te = idx >= va_end
    out = {
        "Xtr": X[m_tr], "Ytr": Y[m_tr] * y_scale,
        "Xva": X[m_va], "Yva": Y[m_va] * y_scale,
        "Xte": X[m_te], "Yte": Y[m_te] * y_scale,
        "idx_tr": idx[m_tr], "idx_va": idx[m_va], "idx_te": idx[m_te],
        "split": {"train_end_step": int(tr_end), "val_end_step": int(va_end), "n_steps": int(n_steps)},
        "ser": ser, "y_scale": y_scale, "K": K,
        "feat_desc": {"K": K, "use_speed": use_speed},
    }
    return out


def transform_series(ser, Rg, tg):
    """对整条轨迹施加同一个刚体变换 (T_g · T_t). 用于验证特征严格等变."""
    R = S.q_to_R(ser["q"])
    n = len(R)
    Rg = np.broadcast_to(np.asarray(Rg, float).reshape(3, 3), (n, 3, 3))
    tg = np.broadcast_to(np.asarray(tg, float).reshape(3), (n, 3))
    R2, t2 = S.pose_mul(Rg, tg, R, ser["p"])
    out = dict(ser)
    out["p"], out["q"] = t2, S.R_to_q(R2)
    return out


if __name__ == "__main__":
    d = build_all()
    print("split:", d["split"])
    for k in ("Xtr", "Xva", "Xte", "Ytr", "Yva", "Yte"):
        print(f"  {k}: {d[k].shape}")
    ser = d["ser"]
    print("dt=%.4fs  n=%d  dur=%.1fs  path=%.1fmm" % (
        ser["dt"], len(ser["p"]), len(ser["p"]) * ser["dt"],
        1000 * np.linalg.norm(np.diff(ser["p"], axis=0), axis=1).sum()))
    xi, _ = derive_steps(ser)
    print("step |rho| median=%.2fmm  |phi| median=%.2fdeg  max=%.2fdeg" % (
        1000 * np.median(np.linalg.norm(xi[:, :3], axis=1)),
        np.degrees(np.median(np.linalg.norm(xi[:, 3:], axis=1))),
        np.degrees(np.linalg.norm(xi[:, 3:], axis=1).max())))

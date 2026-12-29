# -*- coding: utf-8 -*-
"""🛩 管道 Frenet/Bishop 标架 — 把安全管道当"道路", 法兰位姿投影成 (s, d_N, d_B, Δω)

口径 (老倪 12-28):
  · 参考曲线 γ(s) = 安全管道中心线(或标称轨迹), 弧长参数 s; 末端法兰 = "车"
  · Bishop/平行输运标架 (不用纯 Frenet: κ=0 直线奇异, 挠率翻转), 列顺序 [T, N, B]
  · 投影: 世界位姿 (p, R) → (s, d_N, d_B, ω) ; ω = so3_log(R_ref(s)ᵀ·R·R_tool⁻¹)
  · 反投影: (s, d_N, d_B, ω) → (p, R) ; 经 SE(3) 指数映射 + 标定变换回法兰位姿
  · 度规分解: W = diag(1/σa², 1/σr², 1/σr²)  (σr=0.3mm 径向紧, σa=6mm 轴向松)
  · 单拍限幅 rate_cap=2.0mm; 力栅栏 ±18N (与服务端 space_manifold_service 同口径)
"""
from __future__ import annotations

import numpy as np

_EPS = 1e-9
SIGMA_R = 0.3          # 径向/横向容差 mm
SIGMA_A = 6.0          # 轴向(沿管道)容差 mm
RATE_CAP_MM = 2.0      # 每拍最大修正量
F_GATE_N = 18.0        # 力栅栏
FRAME_MODE = "bishop"  # 启用 Bishop 平行输运标架 (非纯 Frenet)


# ── 基础几何 ────────────────────────────────────────────────────────────────
def _unit(v):
    v = np.asarray(v, float).reshape(-1)
    n = float(np.linalg.norm(v))
    return v / n if n > _EPS else v


def so3_log(R):
    """SO(3) → R³ 旋转向量 (含 180° 边界保护)."""
    R = np.asarray(R, float)[:3, :3]
    tr = float(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))
    ang = float(np.arccos(tr))
    v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    if ang < 1e-8:
        return 0.5 * v
    if abs(ang - np.pi) < 1e-6:                     # 180°: 从 (R+I)/2 取轴
        A = (R + np.eye(3)) / 2.0
        d = np.clip(np.diag(A), 0.0, None)
        i = int(np.argmax(d))
        ax = _unit(A[:, i])
        return ang * ax
    return (ang / (2.0 * np.sin(ang))) * v


def so3_exp(w):
    """R³ → SO(3) (罗德里格斯)."""
    w = np.asarray(w, float).reshape(3)
    ang = float(np.linalg.norm(w))
    K = np.array([[0.0, -w[2], w[1]], [w[2], 0.0, -w[0]], [-w[1], w[0], 0.0]])
    if ang < 1e-8:
        return np.eye(3) + K
    k = w / ang
    Kk = np.array([[0.0, -k[2], k[1]], [k[2], 0.0, -k[0]], [-k[1], k[0], 0.0]])
    return np.eye(3) + np.sin(ang) * Kk + (1.0 - np.cos(ang)) * (Kk @ Kk)


def rpy_to_R(r, p, y):
    """控制器 rpy → R = Rz(y)·Ry(p)·Rx(r)."""
    cr, sr = np.cos(r), np.sin(r)
    cp, sp = np.cos(p), np.sin(p)
    cy, sy = np.cos(y), np.sin(y)
    Rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]], float)
    Ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]], float)
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]], float)
    return Rz @ Ry @ Rx


# ── 弧长重采样 + Bishop 标架 ────────────────────────────────────────────────
def resample_arclen(P, step=4.0):
    """折线按弧长等距重采样 → (Q [M,3], s [M])"""
    P = np.asarray(P, float).reshape(-1, 3)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-6])
    P = P[keep]
    if len(P) < 2:
        raise ValueError("参考曲线至少 2 个不同点")
    s0 = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    L = float(s0[-1])
    M = max(2, int(np.floor(L / float(step))) + 1)
    ss = np.linspace(0.0, L, M)
    Q = np.column_stack([np.interp(ss, s0, P[:, k]) for k in range(3)])
    return Q, ss


class CorridorFrame:
    """沿参考曲线 γ(s) 的 Bishop (旋转最小化) 标架序列.

    frames[i] 列 = [T(切向), N, B=T×N]; 使用平行输运避免直线/拐点处法向跳变.
    """

    def __init__(self, points, step=4.0, R_tool=None):
        Q, ss = resample_arclen(points, step=step)
        self.P, self.s = Q, ss
        self.L = float(ss[-1])
        d = np.gradient(Q, axis=0)
        T = np.array([_unit(v) for v in d])
        # 初始法向: 取与 T0 最不共线的世界轴, 再正交化
        ref = np.array([0.0, 0.0, 1.0])
        if abs(float(np.dot(T[0], ref))) > 0.9:
            ref = np.array([1.0, 0.0, 0.0])
        n = _unit(ref - np.dot(ref, T[0]) * T[0])
        N = [n]
        for i in range(1, len(T)):
            # 离散 Bishop 平行输运: 把上一拍法向按 T[i-1]→T[i] 的最小旋转转到新切平面,
            # 再做一次正交化——直线段/拐点连续且不产生绕切线自旋。
            t0_, t1_ = T[i - 1], T[i]
            axis = np.cross(t0_, t1_)
            sn = float(np.linalg.norm(axis))
            cs = float(np.clip(np.dot(t0_, t1_), -1.0, 1.0))
            if sn > 1e-10:
                k = axis / sn
                ang = float(np.arctan2(sn, cs))
                v = (N[-1] * np.cos(ang)
                     + np.cross(k, N[-1]) * np.sin(ang)
                     + k * float(np.dot(k, N[-1])) * (1.0 - np.cos(ang)))
            else:
                v = N[-1]
            v = v - float(np.dot(v, t1_)) * t1_
            if float(np.linalg.norm(v)) < 1e-8:
                v = N[-1] - float(np.dot(N[-1], t1_)) * t1_
            N.append(_unit(v))
        self.N = np.array(N)
        self.B = np.array([_unit(np.cross(T[i], self.N[i])) for i in range(len(T))])
        self.T = T
        self.R_tool = np.eye(3) if R_tool is None else np.asarray(R_tool, float).reshape(3, 3)

    # ── 标架查询 ──
    def frame_at(self, s):
        """弧长 s → (p_ref, R_ref=[T,N,B], 曲率近似)."""
        s = float(np.clip(s, 0.0, self.L))
        i = int(np.searchsorted(self.s, s) - 1)
        i = int(np.clip(i, 0, len(self.s) - 2))
        w = (s - self.s[i]) / max(self.s[i + 1] - self.s[i], _EPS)
        p = (1 - w) * self.P[i] + w * self.P[i + 1]
        T = _unit((1 - w) * self.T[i] + w * self.T[i + 1])
        N = _unit((1 - w) * self.N[i] + w * self.N[i + 1])
        N = _unit(N - np.dot(N, T) * T)
        B = _unit(np.cross(T, N))
        R = np.column_stack([T, N, B])
        return p, R

    # ── 投影 (位姿 → 管道坐标) ──
    def project(self, pos, R=None, s_hint=None, window=None):
        """世界位姿 → (s, d_T, d_N, d_B, ω).  ω 为相对标架的姿态偏差 (弧度向量).

        参考曲线自身会折返(下插→抬起)时全局最近点会跳支: 传 s_hint (上一拍弧长)
        只在 ±window (缺省 40mm) 窗口内找最近点, 保证 s 单调前进 — 与
        space_manifold_service /correct 的 cursor 单调口径一致。
        """
        pos = np.asarray(pos, float).reshape(3)
        d2 = np.linalg.norm(self.P - pos, axis=1)
        if s_hint is None:
            i = int(np.argmin(d2))
        else:
            w = 40.0 if window is None else float(window)
            sel = np.where(np.abs(self.s - float(s_hint)) <= w)[0]
            if len(sel) == 0:
                sel = np.arange(len(self.s))
            i = int(sel[np.argmin(d2[sel])])
        # 局部细化: 沿弧长梯度下降一步
        s = float(self.s[i])
        for _ in range(2):
            p, Rr = self.frame_at(s)
            s = float(np.clip(s + float(np.dot(pos - p, Rr[:, 0])), 0.0, self.L))
        p, Rr = self.frame_at(s)
        e = pos - p
        d_T, d_N, d_B = float(e @ Rr[:, 0]), float(e @ Rr[:, 1]), float(e @ Rr[:, 2])
        omega = np.zeros(3)
        if R is not None:
            R = np.asarray(R, float).reshape(3, 3)
            # 参考法兰姿态 = R_ref · R_tool; 偏差 = log(R_ref_flangeᵀ · R)
            R_ref = Rr @ self.R_tool
            omega = so3_log(R_ref.T @ R)
        return {"s": s, "d_T": d_T, "d_N": d_N, "d_B": d_B, "omega": omega,
                "p_ref": p, "R_ref": Rr}

    # ── 反投影 (管道坐标 → 位姿) ──
    def to_pose(self, s, d_T=0.0, d_N=0.0, d_B=0.0, omega=None):
        p, Rr = self.frame_at(s)
        pos = p + float(d_T) * Rr[:, 0] + float(d_N) * Rr[:, 1] + float(d_B) * Rr[:, 2]
        R = (Rr @ self.R_tool) if omega is None else ((Rr @ self.R_tool) @ so3_exp(omega))
        return pos, R

    # ── 度规 / 限幅 ──
    def metric_cost(self, ds, d_N, d_B, sigma_r=SIGMA_R, sigma_a=SIGMA_A):
        """度规加权代价 (轴向松 σa, 径向紧 σr) — 与 natural_gradient 律同口径."""
        return float((d_N / sigma_r) ** 2 + (d_B / sigma_r) ** 2 + (ds / sigma_a) ** 2)

    def clip_step(self, ds, d_N, d_B, rate_cap=RATE_CAP_MM):
        v = np.array([ds, d_N, d_B], float)
        n = float(np.linalg.norm(v))
        if n > rate_cap:
            v *= rate_cap / n
        return float(v[0]), float(v[1]), float(v[2])

    def delta_to_world(self, s, ds, d_N, d_B):
        """管道系增量 → 世界系位移向量 (与 Flight.to_world 同口径)."""
        _, Rr = self.frame_at(s)
        return Rr @ np.array([ds, d_N, d_B], float)


__all__ = ["CorridorFrame", "resample_arclen", "so3_log", "so3_exp", "rpy_to_R", "FRAME_MODE",
           "SIGMA_R", "SIGMA_A", "RATE_CAP_MM", "F_GATE_N"]

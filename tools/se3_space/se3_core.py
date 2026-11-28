"""SE(3) 数学内核 — 纯 numpy, 无外部依赖.

口径 (全工程统一, 与 se3-pose-prediction-head 技能一致):
  · 四元数内部存储 [w, x, y, z] (标量在前), 模长恒 1
  · se(3) 向量 xi = [rho(3); phi(3)]  ← 平移在前
  · 位姿 T = (R, t); 相对位姿 T_rel = T_a^{-1} · T_b
  · 旋转误差 = 2·atan2(||v||, |w|)  (从 q_err = q_pred^{-1} ⊗ q_true 取), 不用 acos
"""
import numpy as np

EPS = 1e-12


# ---------- 四元数 ----------
def qmul(a, b):
    aw, ax, ay, az = a[..., 0], a[..., 1], a[..., 2], a[..., 3]
    bw, bx, by, bz = b[..., 0], b[..., 1], b[..., 2], b[..., 3]
    return np.stack([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ], axis=-1)


def qconj(q):
    out = q.copy()
    out[..., 1:] *= -1.0
    return out


def qnorm(q):
    return q / (np.linalg.norm(q, axis=-1, keepdims=True) + EPS)


def q_to_R(q):
    q = qnorm(q)
    w, x, y, z = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.stack([
        np.stack([1 - 2 * (yy + zz), 2 * (xy - wz), 2 * (xz + wy)], -1),
        np.stack([2 * (xy + wz), 1 - 2 * (xx + zz), 2 * (yz - wx)], -1),
        np.stack([2 * (xz - wy), 2 * (yz + wx), 1 - 2 * (xx + yy)], -1),
    ], -2)


def R_to_q(R):
    """Shepperd 分支 (只在初始化/外部输入用; 预测链路不许从矩阵反解四元数)."""
    m = R
    tr = m[..., 0, 0] + m[..., 1, 1] + m[..., 2, 2]
    q = np.zeros(m.shape[:-2] + (4,))
    case = np.argmax(np.stack([
        tr,
        1 + 2 * m[..., 0, 0] - tr,
        1 + 2 * m[..., 1, 1] - tr,
        1 + 2 * m[..., 2, 2] - tr,
    ], -1), axis=-1)

    i0 = case == 0
    if np.any(i0):
        s = np.sqrt(np.maximum(1 + tr[i0], EPS)) * 2
        q[i0, 0] = 0.25 * s
        q[i0, 1] = (m[i0, 2, 1] - m[i0, 1, 2]) / s
        q[i0, 2] = (m[i0, 0, 2] - m[i0, 2, 0]) / s
        q[i0, 3] = (m[i0, 1, 0] - m[i0, 0, 1]) / s
    i1 = case == 1
    if np.any(i1):
        s = np.sqrt(np.maximum(1 + 2 * m[i1, 0, 0] - tr[i1], EPS)) * 2
        q[i1, 0] = (m[i1, 2, 1] - m[i1, 1, 2]) / s
        q[i1, 1] = 0.25 * s
        q[i1, 2] = (m[i1, 0, 1] + m[i1, 1, 0]) / s
        q[i1, 3] = (m[i1, 0, 2] + m[i1, 2, 0]) / s
    i2 = case == 2
    if np.any(i2):
        s = np.sqrt(np.maximum(1 + 2 * m[i2, 1, 1] - tr[i2], EPS)) * 2
        q[i2, 0] = (m[i2, 0, 2] - m[i2, 2, 0]) / s
        q[i2, 1] = (m[i2, 0, 1] + m[i2, 1, 0]) / s
        q[i2, 2] = 0.25 * s
        q[i2, 3] = (m[i2, 1, 2] + m[i2, 2, 1]) / s
    i3 = case == 3
    if np.any(i3):
        s = np.sqrt(np.maximum(1 + 2 * m[i3, 2, 2] - tr[i3], EPS)) * 2
        q[i3, 0] = (m[i3, 1, 0] - m[i3, 0, 1]) / s
        q[i3, 1] = (m[i3, 0, 2] + m[i3, 2, 0]) / s
        q[i3, 2] = (m[i3, 1, 2] + m[i3, 2, 1]) / s
        q[i3, 3] = 0.25 * s
    return qnorm(q)


# ---------- se(3) 指数 / 对数 ----------
def _skew(v):
    return np.stack([
        np.stack([np.zeros_like(v[..., 0]), -v[..., 2], v[..., 1]], -1),
        np.stack([v[..., 2], np.zeros_like(v[..., 0]), -v[..., 0]], -1),
        np.stack([-v[..., 1], v[..., 0], np.zeros_like(v[..., 0])], -1),
    ], -2)


def se3_exp(xi):
    """xi=[rho;phi] → (R, t), 严格群指数: t = J_l(phi)·rho."""
    rho = xi[..., :3]
    phi = xi[..., 3:6]
    th = np.linalg.norm(phi, axis=-1, keepdims=True)
    small = th < 1e-8
    th_s = np.where(small, 1.0, th)
    k = phi / th_s
    K = _skew(k)
    # 单位轴 k 的 Rodrigues: R = I + sinθ·K + (1−cosθ)·K²
    s = np.where(small, th - th ** 3 / 6.0, np.sin(th))
    c = np.where(small, th ** 2 / 2.0 - th ** 4 / 24.0, 1 - np.cos(th))
    R = np.eye(3) + s[..., None] * K + c[..., None] * (K @ K)
    # J_l(phi) = I + ((1−cosθ)/θ²)·skew(phi) + ((1−sinθ/θ)/θ²)·skew(phi)²
    c2 = np.where(small, 0.5 - th ** 2 / 24.0, (1 - np.cos(th)) / th_s ** 2)
    d = np.where(small, 1.0 / 6.0 - th ** 2 / 120.0, (1 - np.sin(th) / th_s) / th_s ** 2)
    Jl = np.eye(3) + c2[..., None] * _skew(phi) + d[..., None] * (_skew(phi) @ _skew(phi))
    t = (Jl @ rho[..., None])[..., 0]
    return R, t


def se3_log(R, t):
    """(R,t) → xi=[rho;phi], 主值分支 (||phi||<pi)."""
    q = R_to_q(R)
    w = np.clip(q[..., 0:1], -1.0, 1.0)
    v = q[..., 1:]
    nv = np.linalg.norm(v, axis=-1, keepdims=True)
    th = 2.0 * np.arctan2(nv, np.abs(w))
    sign = np.where(w < 0, -1.0, 1.0)
    small = th < 1e-8
    nv_s = np.where(small, 1.0, nv)
    phi = sign * (v / nv_s) * th
    # J_l^{-1} = I - 0.5·skew(phi) + (1/th^2 - (1+cos th)/(2 th sin th))·skew(phi)^2
    cth = np.cos(th)
    th_s = np.where(small, 1.0, th)
    coef = np.where(small, 1.0 / 12.0, 1.0 / th_s ** 2 - (1 + cth) / (2 * th_s * np.sin(np.where(small, 1.0, th))))
    P = _skew(phi)
    Jlinv = np.eye(3) - 0.5 * P + coef[..., None] * (P @ P)
    rho = (Jlinv @ t[..., None])[..., 0]
    return np.concatenate([rho, phi], axis=-1)


# ---------- 位姿组合 ----------
def pose_mul(Ra, ta, Rb, tb):
    return Ra @ Rb, (Ra @ tb[..., None])[..., 0] + ta


def pose_inv(R, t):
    Rt = np.swapaxes(R, -1, -2)
    return Rt, -(Rt @ t[..., None])[..., 0]


def relative_xi(Ra, ta, Rb, tb):
    """T_a^{-1}·T_b 的 se(3) 对数 — 这就是「空间里的相对运动」."""
    Ri, ti = pose_inv(Ra, ta)
    R, t = pose_mul(Ri, ti, Rb, tb)
    return se3_log(R, t)


def rot_angle_deg(q_a, q_b):
    """测地线角 (度), 从 q_a^{-1}⊗q_b 取. 用 atan2, 避开 acos 在 1 处的导数发散."""
    qe = qmul(qconj(q_a), q_b)
    w = np.clip(np.abs(qe[..., 0]), 0.0, 1.0)
    nv = np.linalg.norm(qe[..., 1:], axis=-1)
    return np.degrees(2.0 * np.arctan2(nv, w))


def pos_err_mm(pa, pb):
    return 1000.0 * np.linalg.norm(pa - pb, axis=-1)


# ---------- 自检 ----------
def selftest(verbose=True):
    rng = np.random.default_rng(0)
    out = {}
    # 1) exp/log 往返
    xi = np.concatenate([rng.normal(0, 0.3, (2000, 3)), rng.normal(0, 0.6, (2000, 3))], -1)
    R, t = se3_exp(xi)
    xi2 = se3_log(R, t)
    out["exp_log_roundtrip"] = float(np.abs(xi - xi2).max())
    # 2) 纯平移口径
    R1, t1 = se3_exp(np.array([[0.5, 0, 0, 0, 0, 0]], float))
    out["pure_trans_x"] = float(t1[0, 0])
    # 3) 纯绕 z 30°
    R2, t2 = se3_exp(np.array([[0, 0, 0, 0, 0, np.deg2rad(30)]], float))
    out["pure_rot_z_deg"] = float(np.degrees(np.arctan2(R2[0, 1, 0], R2[0, 0, 0])))
    # 4) 群闭合: T·T^{-1} = I
    Ra = np.stack([np.eye(3)] * 100); ta = rng.normal(size=(100, 3))
    R, t = pose_mul(Ra, ta, *pose_inv(Ra, ta))
    out["pose_inv_err"] = float(np.abs(R - np.eye(3)).max() + np.abs(t).max())
    # 5) 四元数往返
    q = qnorm(rng.normal(size=(1000, 4)))
    out["R_q_roundtrip_deg"] = float(rot_angle_deg(q, R_to_q(q_to_R(q))).max())
    # 6) 测地线对 q vs -q 不变
    out["q_neg_invariance"] = float(rot_angle_deg(q, -q).max())
    # 7) 相对位姿一致性: xi 从 a 到 b, 反着算应为同一个 xi 经 adjoint; 简单判 |xi_ab| 与 |xi_ba| 模长比
    R_a, t_a = se3_exp(rng.normal(0, 0.2, (500, 6)))
    R_b, t_b = se3_exp(rng.normal(0, 0.2, (500, 6)))
    x_ab = relative_xi(R_a, t_a, R_b, t_b)
    x_ba = relative_xi(R_b, t_b, R_a, t_a)
    c_ab = np.concatenate([x_ab[:, :3], x_ab[:, 3:]], -1)
    out["rel_asym_ratio"] = float(np.median(np.linalg.norm(x_ab, axis=-1) / (np.linalg.norm(x_ba, axis=-1) + 1e-9)))
    # 8) 刚体变换等变性: 对 a,b 同时施加全局 T_g, 相对位姿应不变
    Rg, tg = se3_exp(rng.normal(0, 0.5, (1, 6)))
    R_a2, t_a2 = pose_mul(np.repeat(Rg, 500, 0), np.repeat(tg, 500, 0), R_a, t_a)
    R_b2, t_b2 = pose_mul(np.repeat(Rg, 500, 0), np.repeat(tg, 500, 0), R_b, t_b)
    x_ab2 = relative_xi(R_a2, t_a2, R_b2, t_b2)
    out["global_invariance"] = float(np.abs(x_ab - x_ab2).max())
    if verbose:
        for k, v in out.items():
            print(f"  {k:24s} = {v:.3e}")
    return out


if __name__ == "__main__":
    print("[se3_core selftest]")
    r = selftest()
    tol = {
        "exp_log_roundtrip": 1e-9, "pose_inv_err": 1e-12,
        "R_q_roundtrip_deg": 1e-6, "q_neg_invariance": 1e-6,
        "global_invariance": 1e-9, "rel_asym_ratio": 3.0,
        "pure_trans_x": 1e-9, "pure_rot_z_deg": 1e-9,
    }
    bad = []
    for k, t in tol.items():
        v = r[k]
        if k == "pure_trans_x":
            ok = abs(v - 0.5) < 1e-9
        elif k == "pure_rot_z_deg":
            ok = abs(v - 30.0) < 1e-6
        else:
            ok = v < t
        print(("  PASS " if ok else "  FAIL ") + k)
        if not ok:
            bad.append(k)
    raise SystemExit(1 if bad else 0)

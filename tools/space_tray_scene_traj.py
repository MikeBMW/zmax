#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""服务端机械臂轨迹规划 (逐函数移植自页面 space_tray_scene_page.py 成功算法)。

对应关系:
  Kin.fk/points                 <-> urdfFK / tcpOf
  _flip_clear                   <-> _flipClear
  _flip_ik_weighted             <-> _flipIkWeighted
  _ik_solve                     <-> ikSolve (CCD 兜底)
  _eval_ik                      <-> _flipEvalIk
  _solve_at                     <-> _flipSolveAt
  _route_points / _dense_positions <-> _flipRoutePoints / _flipDensePositions
  _plan_path / _smooth_plan / _travel_ok <-> _flipPlanPath / _flipSmoothPlan / _flipTravelOk
  _target_candidates/_pose_cands/_joint_bridge/_vertical_path <-> 同名函数
  _plan_via_route/_plan_via_keys/_plan_from_q <-> 同名函数
  plan_arm                      <-> _flipArmTo 的规划链 (不含动画/夹爪)

入口: POST /space/plan/task_ik (mode='arm_traj') -> arm_traj(payload)
页面默认走自己原来的成功算法; 只有 window.__SERVER_TRAJ===true 才使用本服务, 失败自动回退本地.
"""
import math
import time

import space_tray_scene_ik as _IK

ARM_CH = ['XMS5-R800-W4G3B4C_base', 'XMS5-R800-W4G3B4C_link1', 'XMS5-R800-W4G3B4C_link2',
          'XMS5-R800-W4G3B4C_link3', 'XMS5-R800-W4G3B4C_link4', 'XMS5-R800-W4G3B4C_link5',
          'XMS5-R800-W4G3B4C_link6', 'tool0', 'tool1']
ARM_RAD = [58, 58, 52, 46, 40, 34, 26, 14]
PHYS_BR = [58, 58, 58, 58, 30, 30]
ROBOT_AVOID = (-85.0, 245.0, 45.0, 455.0)
AVOID_R = 300.0
ARC_R = 350.0
DS = 10.0
CLEAR_MIN = 3.0
MAX_DQ = 0.4
JW = [1.0, 1.0, 1.0, 3.0, 5.0, 3.0]
TRAVEL_MAX = [4.4, 2.6, 2.6, 2.0, 2.0, 1.5]
JSPEED_MAX = 3.1
Z_FLIP = 430.0

import threading as _threading
_DL = _threading.local()


def _expired():
    d = getattr(_DL, "deadline", None)
    return d is not None and time.time() > d


def _rpy(r, p, y):
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    return [[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
            [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
            [-sp, cp * sr, cp * cr]]


def _arot(ax, q):
    n = math.sqrt(ax[0] ** 2 + ax[1] ** 2 + ax[2] ** 2) or 1.0
    x, y, z = ax[0] / n, ax[1] / n, ax[2] / n
    c, s = math.cos(q), math.sin(q)
    C = 1.0 - c
    return [[x * x * C + c, x * y * C - z * s, x * z * C + y * s],
            [y * x * C + z * s, y * y * C + c, y * z * C - x * s],
            [z * x * C - y * s, z * y * C + x * s, z * z * C + c]]


def _mm(a, b):
    # 手写展开: 原 sum(generator)+range(3) 在 cProfile 里占 4.7s/6.4s (FK 每次调用都走)
    a0, a1, a2 = a
    b0, b1, b2 = b
    return [[a0[0] * b0[0] + a0[1] * b1[0] + a0[2] * b2[0],
             a0[0] * b0[1] + a0[1] * b1[1] + a0[2] * b2[1],
             a0[0] * b0[2] + a0[1] * b1[2] + a0[2] * b2[2]],
            [a1[0] * b0[0] + a1[1] * b1[0] + a1[2] * b2[0],
             a1[0] * b0[1] + a1[1] * b1[1] + a1[2] * b2[1],
             a1[0] * b0[2] + a1[1] * b1[2] + a1[2] * b2[2]],
            [a2[0] * b0[0] + a2[1] * b1[0] + a2[2] * b2[0],
             a2[0] * b0[1] + a2[1] * b1[1] + a2[2] * b2[1],
             a2[0] * b0[2] + a2[1] * b1[2] + a2[2] * b2[2]]]


def _mv(a, v):
    v0, v1, v2 = v
    return [a[0][0] * v0 + a[0][1] * v1 + a[0][2] * v2,
            a[1][0] * v0 + a[1][1] * v1 + a[1][2] * v2,
            a[2][0] * v0 + a[2][1] * v1 + a[2][2] * v2]


class Kin:
    def __init__(self, urdf):
        self.j = []
        self.rev = []
        prev = None
        serial = True
        for j in urdf["joints"]:
            ax = j["axis"]
            an = math.sqrt(ax[0] ** 2 + ax[1] ** 2 + ax[2] ** 2) or 1.0
            item = {"parent": j["parent"], "child": j["child"],
                    "xyz": tuple(j["xyz"]),
                    "R0": _rpy(j["rpy"][0], j["rpy"][1], j["rpy"][2]),
                    "axis": (ax[0] / an, ax[1] / an, ax[2] / an),
                    "rev": j["type"] in ("revolute", "continuous")}
            if prev is not None and j["parent"] != prev:
                serial = False
            prev = j["child"]
            self.j.append(item)
            if item["rev"]:
                self.rev.append(item)
        # 快速串行链 (本 URDF 全部 parent=上一 child): 免 dict/免重复建表, tcp/points 从
        # 0.53s/0.85s 降到 ~0.1s 级; 非串行时自动退回原 fk()
        self.serial = serial and bool(self.j)
        self._chain = []
        I = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        chmap = {nm: i for i, nm in enumerate(ARM_CH)}
        qi = 0
        for it in self.j:
            r0 = it["R0"]
            r0_id = all(abs(r0[r][c] - I[r][c]) < 1e-15 for r in range(3) for c in range(3))
            self._chain.append((it["xyz"], r0, r0_id, it["rev"], it["axis"], qi,
                                chmap.get(it["child"], -1)))
            if it["rev"]:
                qi += 1

    def _fk_serial_tip(self, q):
        R0m, R1m, R2m = 1.0, 0.0, 0.0
        R3m, R4m, R5m = 0.0, 1.0, 0.0
        R6m, R7m, R8m = 0.0, 0.0, 1.0
        tx = ty = tz = 0.0
        mm = _mm
        nq = len(q)
        for xyz, r0, r0_id, rev, ax, qi, _slot in self._chain:
            x, y, z = xyz
            tx += R0m * x + R1m * y + R2m * z
            ty += R3m * x + R4m * y + R5m * z
            tz += R6m * x + R7m * y + R8m * z
            if not r0_id:
                R = mm(((R0m, R1m, R2m), (R3m, R4m, R5m), (R6m, R7m, R8m)), r0)
                R0m, R1m, R2m = R[0]; R3m, R4m, R5m = R[1]; R6m, R7m, R8m = R[2]
            if rev:
                qq = q[qi] if qi < nq else 0.0
                axx, axy, axz = ax
                c, s = math.cos(qq), math.sin(qq)
                C = 1.0 - c
                q0 = axx * axx * C + c; q1 = axx * axy * C - axz * s; q2 = axx * axz * C + axy * s
                q3 = axy * axx * C + axz * s; q4 = axy * axy * C + c; q5 = axy * axz * C - axx * s
                q6 = axz * axx * C - axy * s; q7 = axz * axy * C + axx * s; q8 = axz * axz * C + c
                R = mm(((R0m, R1m, R2m), (R3m, R4m, R5m), (R6m, R7m, R8m)),
                       ((q0, q1, q2), (q3, q4, q5), (q6, q7, q8)))
                R0m, R1m, R2m = R[0]; R3m, R4m, R5m = R[1]; R6m, R7m, R8m = R[2]
        return (tx, ty, tz)

    def fk(self, q):
        I = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        M = {"world": (I, (0.0, 0.0, 0.0))}
        qi = 0
        mm = _mm; mv = _mv; arot = _arot
        for j in self.j:
            pR, pt = M[j["parent"]]
            R = mm(pR, j["R0"])
            xyz = j["xyz"]
            pr = mv(pR, xyz)
            tw = (pr[0] + pt[0], pr[1] + pt[1], pr[2] + pt[2])
            if j["rev"]:
                qq = q[qi] if qi < len(q) else 0.0
                ax = j["axis"]
                x, y, z = ax
                c, s = math.cos(qq), math.sin(qq)
                C = 1.0 - c
                # 直接算 pR * R0 * Rz, 少一次 3x3 矩阵乘法与函数调用
                Rq = ((x * x * C + c, x * y * C - z * s, x * z * C + y * s),
                      (y * x * C + z * s, y * y * C + c, y * z * C - x * s),
                      (z * x * C - y * s, z * y * C + x * s, z * z * C + c))
                R = mm(R, Rq)
                qi += 1
            M[j["child"]] = (R, tw)
        return M

    def points(self, q, base):
        if not self.serial:
            M = self.fk(q)
            bx, by, bz = base
            out = []
            for nm in ARM_CH:
                t = M.get(nm, (None, (0.0, 0.0, 0.0)))[1]
                out.append((t[0] * 1000.0 + bx, t[1] * 1000.0 + by, t[2] * 1000.0 + bz))
            return out
        bx, by, bz = base
        out = [None] * len(ARM_CH)
        R0m, R1m, R2m = 1.0, 0.0, 0.0
        R3m, R4m, R5m = 0.0, 1.0, 0.0
        R6m, R7m, R8m = 0.0, 0.0, 1.0
        tx = ty = tz = 0.0
        mm = _mm
        nq = len(q)
        for xyz, r0, r0_id, rev, ax, qi, slot in self._chain:
            x, y, z = xyz
            tx += R0m * x + R1m * y + R2m * z
            ty += R3m * x + R4m * y + R5m * z
            tz += R6m * x + R7m * y + R8m * z
            if not r0_id:
                R = mm(((R0m, R1m, R2m), (R3m, R4m, R5m), (R6m, R7m, R8m)), r0)
                R0m, R1m, R2m = R[0]; R3m, R4m, R5m = R[1]; R6m, R7m, R8m = R[2]
            if rev:
                qq = q[qi] if qi < nq else 0.0
                axx, axy, axz = ax
                c, s = math.cos(qq), math.sin(qq)
                C = 1.0 - c
                q0 = axx * axx * C + c; q1 = axx * axy * C - axz * s; q2 = axx * axz * C + axy * s
                q3 = axy * axx * C + axz * s; q4 = axy * axy * C + c; q5 = axy * axz * C - axx * s
                q6 = axz * axx * C - axy * s; q7 = axz * axy * C + axx * s; q8 = axz * axz * C + c
                R = mm(((R0m, R1m, R2m), (R3m, R4m, R5m), (R6m, R7m, R8m)),
                       ((q0, q1, q2), (q3, q4, q5), (q6, q7, q8)))
                R0m, R1m, R2m = R[0]; R3m, R4m, R5m = R[1]; R6m, R7m, R8m = R[2]
            if slot >= 0:
                out[slot] = (tx * 1000.0 + bx, ty * 1000.0 + by, tz * 1000.0 + bz)
        return out

    def tcp(self, q, base):
        if self.serial:
            t = self._fk_serial_tip(q)
            return (t[0] * 1000.0 + base[0], t[1] * 1000.0 + base[1], t[2] * 1000.0 + base[2])
        return self.points(q, base)[-1]


_KINS = {}


def _kin():
    """URDF + 双臂 home/base —— 只取轨迹规划真正需要的两项。

    不能每次 arm_traj 都调 scene_payload(): 它内部 place_cells() 30s 缓存过期时
    会去 8797 拉 /api/place_cells (实测 3.8s), 正好把 4s 规划预算吃光导致
    R/L over 等 4s 超时、页面回退本地同步规划 → 机械臂卡顿/跳变。
    """
    import space_tray_scene_page as _P
    k = _KINS.get("kin")
    if k is None:
        import space_arm_page as _AR
        urdf = _AR.get_urdf()
        k = Kin(urdf)
        _KINS["kin"] = k
        _KINS["urdf"] = urdf
    aj = _P.arm_joints()
    arms = (aj.get("arms") or {}) if isinstance(aj, dict) else {}
    return k, {"urdf": _KINS.get("urdf"), "arms": {"arms": arms}}


def _pt_col(px, py, pz, c):
    lx, ly, lz = px - c["cx"], py - c["cy"], pz - c["cz"]
    if c.get("kind") == "obb":
        th = c.get("th") or 0.0
        cs, sn = math.cos(th), math.sin(th)
        lx, ly = lx * cs + ly * sn, -lx * sn + ly * cs
    dx, dy, dz = abs(lx) - c["hx"], abs(ly) - c["hy"], abs(lz) - c["hz"]
    if dx > 0 or dy > 0 or dz > 0:
        return math.sqrt(max(dx, 0.0) ** 2 + max(dy, 0.0) ** 2 + max(dz, 0.0) ** 2)
    return -min(c["hx"] - abs(lx), c["hy"] - abs(ly), c["hz"] - abs(lz))


def _seg_col(A, B, c, ns=3):
    m = 1e9
    for i in range(ns + 1):
        t = i / float(ns)
        v = _pt_col(A[0] + (B[0] - A[0]) * t, A[1] + (B[1] - A[1]) * t,
                    A[2] + (B[2] - A[2]) * t, c)
        if v < m:
            m = v
    return m


def _flip_clear(kin, q, base, colliders, mouth, thin=False, ee4=False):
    """页面 _flipClear(arm,q) 的逐行 Python 移植."""
    pts = kin.points(q, base)
    m = 1e9
    hits = []
    for i in range(1, 7):
        if i < len(pts):
            c = pts[i][2] - PHYS_BR[i - 1]
            if c < m:
                m = c
    for i in range(2, 7):
        if i + 1 < len(pts):
            r = ARM_RAD[i]
            A, B = pts[i], pts[i + 1]
            for t in (0.0, 0.5, 1.0):
                z = A[2] + (B[2] - A[2]) * t
                c = z - r
                if c < m:
                    m = c
    if colliders:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        bx0, bx1, by0, by1, bz0, bz1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
        pad = 90.0
        cols = []
        for c in colliders:
            ext = c["hx"] + c["hy"]
            if (c["cx"] + ext < bx0 - pad or c["cx"] - ext > bx1 + pad or
                    c["cy"] + ext < by0 - pad or c["cy"] - ext > by1 + pad or
                    c["cz"] + c["hz"] < bz0 - pad or c["cz"] - c["hz"] > bz1 + pad):
                continue
            cols.append(c)
        for i in range(1, 8):
            if i + 1 >= len(pts):
                break
            r = ARM_RAD[i]
            A, B = pts[i], pts[i + 1]
            seg_len = math.dist(A, B)
            ns = max(2, min(6, int(math.ceil(seg_len / 55.0))))
            sx0, sx1 = min(A[0], B[0]) - r, max(A[0], B[0]) + r
            sy0, sy1 = min(A[1], B[1]) - r, max(A[1], B[1]) + r
            sz0, sz1 = min(A[2], B[2]) - r, max(A[2], B[2]) + r
            for c in cols:
                ce = c["hx"] + c["hy"]
                if (c["cx"] + ce < sx0 or c["cx"] - ce > sx1 or
                        c["cy"] + ce < sy0 or c["cy"] - ce > sy1 or
                        c["cz"] + c["hz"] < sz0 or c["cz"] - c["hz"] > sz1):
                    continue
                cc = _seg_col(A, B, c, ns) - r
                if cc < m:
                    m = cc
                if cc < -0.5 and len(hits) < 24:
                    hits.append({"label": c.get("label"), "tag": c.get("tag"),
                                 "part": "link%d" % (i + 1), "depth": round(-cc, 1)})
        tcp = pts[-1]
        tip = (tcp[0], tcp[1], tcp[2] - mouth)
        if tip[2] < -0.5:
            d = -tip[2]
            if -d < m:
                m = -d
            hits.append({"label": "台面·z=0 平面", "tag": "table", "part": "吸嘴端面",
                         "depth": round(d, 1)})
        if not thin:
            tx0, tx1 = tcp[0] - 2, tcp[0] + 2
            ty0, ty1 = tcp[1] - 2, tcp[1] + 2
            tz0, tz1 = min(tip[2], tcp[2]) - 2, max(tip[2], tcp[2]) + 2
            for c in cols:
                ce = c["hx"] + c["hy"]
                if (c["cx"] + ce < tx0 or c["cx"] - ce > tx1 or
                        c["cy"] + ce < ty0 or c["cy"] - ce > ty1 or
                        c["cz"] + c["hz"] < tz0 or c["cz"] - c["hz"] > tz1):
                    continue
                cc = _pt_col(tip[0], tip[1], tip[2], c)
                if cc < -0.5:
                    d = -cc
                    if -d < m:
                        m = -d
                    hits.append({"label": c.get("label"), "tag": c.get("tag"),
                                 "part": "吸嘴端面", "depth": round(d, 1)})
        bodyA = (tcp[0], tcp[1], (tcp[2] - 32) if thin else (tip[2] + 20))
        bodyB = tcp
        bodyR = 6.0 if thin else (20.0 if ee4 else 18.0)
        for c in cols:
            ce = c["hx"] + c["hy"]
            if (c["cx"] + ce < tcp[0] - bodyR or c["cx"] - ce > tcp[0] + bodyR or
                    c["cy"] + ce < tcp[1] - bodyR or c["cy"] - ce > tcp[1] + bodyR or
                    c["cz"] + c["hz"] < bodyA[2] - bodyR or c["cz"] - c["hz"] > bodyB[2] + bodyR):
                continue
            cc = _seg_col(bodyA, bodyB, c, 3) - bodyR
            if cc < -0.5:
                if cc < m:
                    m = cc
                if len(hits) < 32:
                    hits.append({"label": c.get("label"), "tag": c.get("tag"),
                                 "part": "吸盘本体", "depth": round(-cc, 1)})
    return m, hits


def _flip_ik_weighted(kin, q0, target_local, iters=50, tol=0.25):
    """页面 _flipIkWeighted(): 带权最小范数 IK, target_local 已扣 base."""
    q = list(q0)
    T = target_local
    eps, lam = 1e-3, 60.0
    best, bestE = list(q), 1e9
    for _ in range(iters or 50):
        t0 = kin.tcp(q, (0.0, 0.0, 0.0))
        e = (T[0] - t0[0], T[1] - t0[1], T[2] - t0[2])
        eN = math.sqrt(e[0] ** 2 + e[1] ** 2 + e[2] ** 2)
        if eN < bestE:
            bestE, best = eN, list(q)
        if eN < (0.25 if tol is None else tol):
            break
        J = []
        for j in range(6):
            qp = list(q); qp[j] += eps
            t1 = kin.tcp(qp, (0.0, 0.0, 0.0))
            J.append([(t1[0] - t0[0]) / eps, (t1[1] - t0[1]) / eps, (t1[2] - t0[2]) / eps])
        A = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
        for j in range(6):
            wi = 1.0 / JW[j]
            c = J[j]
            for r in range(3):
                for c0 in range(3):
                    A[r][c0] += wi * c[r] * c[c0]
        A[0][0] += lam; A[1][1] += lam; A[2][2] += lam
        a, b, c = A[0]
        d, e_, f = A[1]
        g, h, i = A[2]
        det = a * (e_ * i - f * h) - b * (d * i - f * g) + c * (d * h - e_ * g)
        if abs(det) < 1e-12:
            break
        inv = [[(e_ * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e_) / det],
               [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
               [(d * h - e_ * g) / det, (b * g - a * h) / det, (a * e_ - b * d) / det]]
        y = [inv[0][0] * e[0] + inv[0][1] * e[1] + inv[0][2] * e[2],
             inv[1][0] * e[0] + inv[1][1] * e[1] + inv[1][2] * e[2],
             inv[2][0] * e[0] + inv[2][1] * e[1] + inv[2][2] * e[2]]
        dq = []
        mx = 0.0
        for j in range(6):
            cj = J[j]
            wi = 1.0 / JW[j]
            dd = wi * (cj[0] * y[0] + cj[1] * y[1] + cj[2] * y[2])
            dq.append(dd); mx = max(mx, abs(dd))
        if mx < 1e-7:
            break
        sc = 0.06 / mx if mx > 0.06 else 1.0
        for j in range(6):
            q[j] = max(-3.25, min(3.25, q[j] + dq[j] * sc))
    tf = kin.tcp(q, (0.0, 0.0, 0.0))
    ef = math.sqrt((tf[0] - T[0]) ** 2 + (tf[1] - T[1]) ** 2 + (tf[2] - T[2]) ** 2)
    if ef < bestE:
        return q
    return best


def _ik_solve(kin, q0, target_local, iters=45, tol=2.5):
    """页面 ikSolve(): CCD 兜底 (仅 _flipEvalIk err>1.2 时调用)."""
    q = list(q0)
    T = target_local
    tol_mm = 2.5 if tol is None else tol
    rev = kin.rev
    for _ in range(iters or 45):
        M0 = kin.fk(q)
        tp = M0["tool1"][1]
        t0 = (tp[0] * 1000.0, tp[1] * 1000.0, tp[2] * 1000.0)
        if math.dist(t0, T) < tol_mm:
            break
        for j in range(len(rev) - 1, -1, -1):
            jj = rev[j]
            Mx = kin.fk(q)
            mj = Mx.get(jj["child"])
            if not mj:
                continue
            tp = Mx["tool1"][1]
            tcp = (tp[0] * 1000.0, tp[1] * 1000.0, tp[2] * 1000.0)
            o = (mj[1][0] * 1000.0, mj[1][1] * 1000.0, mj[1][2] * 1000.0)
            Rp = Mx.get(jj["parent"], (None, None))[0] or ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
            ax0 = _mv(jj["R0"], jj["axis"])
            ax = _mv(Rp, ax0)
            n = math.sqrt(ax[0] ** 2 + ax[1] ** 2 + ax[2] ** 2) or 1.0
            ax = (ax[0] / n, ax[1] / n, ax[2] / n)
            v1 = (tcp[0] - o[0], tcp[1] - o[1], tcp[2] - o[2])
            v2 = (T[0] - o[0], T[1] - o[1], T[2] - o[2])
            if math.sqrt(sum(x * x for x in v1)) < 1 or math.sqrt(sum(x * x for x in v2)) < 1:
                continue
            cross = (v1[1] * v2[2] - v1[2] * v2[1],
                     v1[2] * v2[0] - v1[0] * v2[2],
                     v1[0] * v2[1] - v1[1] * v2[0])
            ang = math.atan2(sum(cross[k] * ax[k] for k in range(3)),
                             sum(v1[k] * v2[k] for k in range(3)))
            q[j] = max(-3.25, min(3.25, q[j] + max(-0.35, min(0.35, ang))))
    return q


def _eval_ik(kin, arm, target, seed):
    base = arm["base"]
    loc = (target[0] - base[0], target[1] - base[1], target[2] - base[2])
    q = _flip_ik_weighted(kin, list(seed), loc, 50, 0.25)
    t = kin.tcp(q, base)
    e = math.dist(t, target)
    if e > 1.2:
        q = _ik_solve(kin, q, loc, 180, 0.08)
        t = kin.tcp(q, base)
        e = math.dist(t, target)
    clr, _ = _flip_clear(kin, q, base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
    return q, e, clr


def _solve_at(kin, arm, target, qprev, maxdq, keep, pref=60.0):
    def evalq(seed):
        q, e, clr = _eval_ik(kin, arm, target, seed)
        dq = max(abs(q[j] - qprev[j]) for j in range(6))
        return {"q": q, "err": e, "clr": clr, "dq": dq}

    r = evalq(qprev)
    if r["err"] < 1.2 and r["clr"] >= keep and r["dq"] <= maxdq and r["clr"] >= pref:
        return r
    base = arm["base"]
    yaw = math.atan2(target[1] - base[1], target[0] - base[0])
    yawC = max(-3.25, min(3.25, yaw))
    seeds = []
    s = list(qprev); s[0] = yawC; seeds.append(s)
    q0 = arm.get("q0") or qprev
    s = list(q0); s[0] = yawC; seeds.append(s)
    seeds.append(list(q0))
    for j in (1, 2, 3, 4, 5):
        for off in (0.5, -0.5):
            u = list(qprev); u[0] = yawC
            u[j] = max(-3.0, min(3.0, u[j] + off))
            seeds.append(u)
    best = None
    best_score = -1e9

    def consider(x):
        nonlocal best, best_score
        if x["err"] < 1.2 and x["clr"] >= keep and x["dq"] <= maxdq:
            sc = min(x["clr"], 200.0) - 250.0 * (x["dq"] / max(maxdq, 1e-6))
            if sc > best_score:
                best_score, best = sc, x

    consider(r)
    for sd in seeds:
        consider(evalq(sd))
    return best or r


def _route_points(arm, A, B, Z, dir_, Rreq):
    base = arm["base"]
    ax, ay = A[0] - base[0], A[1] - base[1]
    bx, by = B[0] - base[0], B[1] - base[1]
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy
    t = max(0.0, min(1.0, (-(ax * vx + ay * vy)) / L2)) if L2 > 1 else 0.0
    dmin = math.hypot(ax + vx * t, ay + vy * t)
    x0, x1, y0, y1 = ROBOT_AVOID
    dx, dy = B[0] - A[0], B[1] - A[1]
    tt0, tt1 = 0.0, 1.0
    hit_body = True
    for p, q in ((-dx, A[0] - x0), (dx, x1 - A[0]), (-dy, A[1] - y0), (dy, y1 - A[1])):
        if abs(p) < 1e-9:
            if q < 0:
                hit_body = False
                break
        else:
            tt = q / p
            if p < 0:
                if tt > tt1:
                    hit_body = False
                    break
                if tt > tt0:
                    tt0 = tt
            else:
                if tt < tt0:
                    hit_body = False
                    break
                if tt < tt1:
                    tt1 = tt
    if dmin >= AVOID_R and not hit_body:
        return [[B[0], B[1], Z]]
    a0, a1 = math.atan2(ay, ax), math.atan2(by, bx)
    d = a1 - a0
    if dir_ == "cw":
        while d > 0:
            d -= 2 * math.pi
    else:
        while d < 0:
            d += 2 * math.pi
    R = Rreq if Rreq is not None else ARC_R
    out = []
    r0 = math.hypot(ax, ay)
    if r0 < R - 1:
        out.append([base[0] + R * math.cos(a0), base[1] + R * math.sin(a0), Z])
    n = max(1, int(math.ceil(abs(d) / (math.pi / 18.0))))
    for i in range(1, n + 1):
        a = a0 + d * i / n
        out.append([base[0] + R * math.cos(a), base[1] + R * math.sin(a), Z])
    out.append([B[0], B[1], Z])
    return out


def _dense_positions(start, pts, ds):
    out = []
    cur = list(start)
    for pt in pts:
        d = math.dist(cur, pt)
        if d < 1e-3:
            cur = list(pt); continue
        N = max(1, int(math.ceil(d / ds)))
        for i in range(1, N + 1):
            t = i / float(N)
            out.append([cur[0] + (pt[0] - cur[0]) * t,
                        cur[1] + (pt[1] - cur[1]) * t,
                        cur[2] + (pt[2] - cur[2]) * t])
        cur = list(pt)
    return out


def _plan_path(kin, arm, pts, keep, maxdq):
    base = arm["base"]
    q = list(arm["q"])
    qs = [list(q)]
    t0 = kin.tcp(q, base)
    cur = list(t0)
    clr0, _ = _flip_clear(kin, q, base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
    minClr = clr0
    maxDq = 0.0
    maxErr = 0.0
    n = 0
    length = 0.0
    for pt in pts:
        if _expired():
            return {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0, "at": pt,
                    "n": n, "why": "timeout"}
        d = math.dist(cur, pt)
        if d < 1e-3:
            continue
        N = max(1, int(math.ceil(d / DS)))
        for i in range(1, N + 1):
            if _expired():
                return {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0, "at": pt,
                        "n": n, "why": "timeout"}
            t = i / float(N)
            p = [cur[0] + (pt[0] - cur[0]) * t,
                 cur[1] + (pt[1] - cur[1]) * t,
                 cur[2] + (pt[2] - cur[2]) * t]
            r = _solve_at(kin, arm, p, q, maxdq, keep)
            if r["err"] > 1.2 or r["clr"] < keep or r["dq"] > maxdq:
                return {"ok": False, "err": r["err"], "clr": r["clr"], "dq": r["dq"],
                        "at": p, "n": n, "why": "plan_path"}
            q = r["q"]
            qs.append(list(q))
            maxDq = max(maxDq, r["dq"])
            minClr = min(minClr, r["clr"])
            maxErr = max(maxErr, r["err"])
            length += d / N
            n += 1
        cur = list(pt)
    et = kin.tcp(q, base)
    end_err = math.dist(et, cur)
    maxErr = max(maxErr, end_err)
    if end_err > 1.2:
        return {"ok": False, "err": end_err, "clr": minClr, "dq": maxDq, "at": cur,
                "n": n, "why": "end_err"}
    return {"ok": True, "qs": qs, "len": length, "maxDq": maxDq, "minClr": minClr,
            "maxErr": maxErr, "n": n, "end": cur}


def _smooth_plan(kin, arm, plan, keep):
    STEP = 0.035
    qs = plan.get("qs")
    if not qs or len(qs) < 2:
        return {"ok": False, "reason": "empty"}
    base = arm["base"]
    out = [list(qs[0])]
    minClr, _ = _flip_clear(kin, qs[0], base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
    maxDq = 0.0
    maxErr = plan.get("maxErr") or 0.0
    for i in range(1, len(qs)):
        if _expired():
            return {"ok": False, "reason": "timeout"}
        a, b = qs[i - 1], qs[i]
        d = max(abs(b[j] - a[j]) for j in range(6))
        n = max(1, int(math.ceil(d / STEP)))
        c0, _ = _flip_clear(kin, b, base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
        if c0 < keep:
            return {"ok": False, "reason": "smooth-clr", "clr": c0, "at": i}
        for k in range(1, n + 1):
            t = k / float(n)
            q = [a[j] + (b[j] - a[j]) * t for j in range(6)]
            c, _ = _flip_clear(kin, q, base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
            if c < keep:
                return {"ok": False, "reason": "smooth-clr", "clr": c, "at": i}
            if c < minClr:
                minClr = c
            if k > 1:
                maxDq = max(maxDq, d / n)
            out.append(q)
        maxDq = max(maxDq, d / n)
    return {"ok": True, "qs": out, "len": plan.get("len"), "maxDq": maxDq,
            "minClr": minClr, "maxErr": maxErr, "n": len(out) - 1,
            "end": plan.get("end"), "_smooth": True, "_dqEnd": plan.get("_dqEnd")}


def _travel_ok(qs):
    tot = [0.0] * 6
    for i in range(1, len(qs)):
        for j in range(6):
            tot[j] += abs(qs[i][j] - qs[i - 1][j])
    for j in range(6):
        if tot[j] > TRAVEL_MAX[j] + 1e-6:
            return {"ok": False, "j": j,
                    "deg": round(tot[j] * 180 / math.pi, 1),
                    "maxDeg": round(TRAVEL_MAX[j] * 180 / math.pi, 1)}
    return {"ok": True, "tot": tot}


def _vertical_path(kin, arm, q_start, xy, za, zb, keep, maxdq, dz=2.0):
    base = arm["base"]
    q = list(q_start)
    qs = [list(q)]
    clr0, _ = _flip_clear(kin, q, base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
    minClr = clr0
    maxErr = 0.0
    maxDq = 0.0
    n = max(1, int(math.ceil(abs(zb - za) / dz)))
    for i in range(1, n + 1):
        if _expired():
            return {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0,
                    "at": [xy[0], xy[1], zb], "n": i - 1, "why": "timeout"}
        t = i / float(n)
        z = za + (zb - za) * t
        r = _solve_at(kin, arm, [xy[0], xy[1], z], q, maxdq, keep, pref=0.0)
        if r["err"] > 1.2 or r["clr"] < keep or r["dq"] > maxdq:
            return {"ok": False, "err": r["err"], "clr": r["clr"], "dq": r["dq"],
                    "at": [xy[0], xy[1], z], "n": i - 1}
        q = r["q"]
        qs.append(list(q))
        minClr = min(minClr, r["clr"])
        maxErr = max(maxErr, r["err"])
        maxDq = max(maxDq, r["dq"])
    return {"ok": True, "qs": qs, "minClr": minClr, "maxErr": maxErr, "maxDq": maxDq, "n": n}


def _target_candidates(kin, arm, target, keep):
    base = arm["base"]
    yaw = math.atan2(target[1] - base[1], target[0] - base[0])
    yawC = max(-3.25, min(3.25, yaw))
    qcur = arm["q"]
    qhome = arm["q0"]
    seeds = [list(qcur), list(qhome)]
    s = list(qcur); s[0] = yawC; seeds.append(s)
    s = list(qhome); s[0] = yawC; seeds.append(s)
    for off in (0.5, -0.5, 1.0, -1.0):
        for j in (1, 2, 3, 4, 5):
            u = list(qhome); u[0] = yawC
            u[j] = max(-3.0, min(3.0, u[j] + off))
            seeds.append(u)
    for o2 in (-1.5, -1.0, -0.5, 0.5, 1.0, 1.5):
        for o3 in (-1.5, -1.0, -0.5, 0.5, 1.0, 1.5):
            u = list(qhome); u[0] = yawC
            u[2] = max(-3.0, min(3.0, u[2] + o2))
            u[3] = max(-3.0, min(3.0, u[3] + o3))
            seeds.append(u)
    out = []
    seen = set()
    minErr, maxClr, nErr, nClr = 1e9, -1e9, 0, 0
    for sd in seeds:
        if _expired():
            break
        q, err, clr = _eval_ik(kin, arm, target, sd)
        if err < minErr:
            minErr = err
        if clr > maxClr:
            maxClr = clr
        if err > 1.2:
            nErr += 1
        if clr < keep:
            nClr += 1
        if err > 1.2 or clr < keep:
            continue
        dq = max(abs(q[j] - qcur[j]) for j in range(6))
        key = tuple(round(v * 100) for v in q)
        if key in seen:
            continue
        seen.add(key)
        out.append({"q": q, "err": err, "clr": clr, "dq": dq})
    out.sort(key=lambda a: (min(a["clr"], 220.0) - 200.0 * (a["dq"] / 3.0)), reverse=True)
    diag = {"target": list(target), "keep": keep, "nSeeds": len(seeds),
            "minErr": round(99.0 if minErr == 1e9 else minErr, 2),
            "maxClr": round(-99.0 if maxClr == -1e9 else maxClr, 2),
            "nErr": nErr, "nClr": nClr, "nOk": len(out)}
    return out, diag


def _pose_cands(kin, arm, pos, qRef, keep):
    base = arm["base"]
    yaw = math.atan2(pos[1] - base[1], pos[0] - base[0])
    yawC = max(-3.25, min(3.25, yaw))
    qcur = arm["q"]
    qhome = arm["q0"]
    seeds = [list(qRef), list(qcur), list(qhome)]
    s = list(qRef); s[0] = yawC; seeds.append(s)
    s = list(qhome); s[0] = yawC; seeds.append(s)
    for off in (0.5, -0.5, 1.0, -1.0):
        for j in (1, 2, 3, 4, 5):
            u = list(qRef); u[0] = yawC
            u[j] = max(-3.0, min(3.0, u[j] + off))
            seeds.append(u)
    for o2 in (-1.5, -1.0, -0.5, 0.5, 1.0, 1.5):
        for o3 in (-1.5, -1.0, -0.5, 0.5, 1.0, 1.5):
            u = list(qRef); u[0] = yawC
            u[2] = max(-3.0, min(3.0, u[2] + o2))
            u[3] = max(-3.0, min(3.0, u[3] + o3))
            seeds.append(u)
    out, seen = [], set()
    for sd in seeds:
        if _expired():
            break
        q, err, clr = _eval_ik(kin, arm, pos, sd)
        if err > 1.2 or clr < keep:
            continue
        dq = max(abs(q[j] - qRef[j]) for j in range(6))
        key = tuple(round(v * 100) for v in q)
        if key in seen:
            continue
        seen.add(key)
        out.append({"q": q, "err": err, "clr": clr, "dq": dq})
    out.sort(key=lambda a: (a["dq"], -a["clr"]))
    return out


def _joint_bridge(kin, arm, qa, qb, keep, Z, high):
    base = arm["base"]
    d = max(abs(qb[j] - qa[j]) for j in range(6))
    n = max(1, int(math.ceil(d / 0.035)))
    qs = []
    minClr, minZ, minBase = 1e9, 1e9, 1e9
    for k in range(1, n + 1):
        if _expired():
            return {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0, "at": [], "why": "timeout"}
        t = k / float(n)
        q = [qa[j] + (qb[j] - qa[j]) * t for j in range(6)]
        cl, hits = _flip_clear(kin, q, base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
        if cl < keep:
            return {"ok": False, "err": 0.0, "clr": cl, "dq": 0.0, "at": [], "why": "bridge-clr",
                    "q": q, "hits": hits[:3]}
        if cl < minClr:
            minClr = cl
        if high:
            p = kin.tcp(q, base)
            if p[2] < Z - 110:
                return {"ok": False, "err": 0.0, "clr": cl, "dq": 0.0, "at": [], "why": "bridge-low"}
            db = math.hypot(p[0] - base[0], p[1] - base[1])
            if db < minBase:
                minBase = db
            if p[2] < minZ:
                minZ = p[2]
        qs.append(q)
    return {"ok": True, "qs": qs, "minClr": minClr, "minZ": minZ, "minBase": minBase,
            "d": d, "n": n}


def _plan_via_route(kin, arm, pts, keep, Z, maxdq):
    base = arm["base"]
    tp = pts[-1]
    highPts = pts[:-1]
    q0 = list(arm["q"])
    t0 = kin.tcp(q0, base)
    if len(highPts) < 1:
        return _plan_via_keys(kin, arm, tp, keep, Z, maxdq)
    liftV = _vertical_path(kin, arm, q0, [highPts[0][0], highPts[0][1]], t0[2], Z,
                           keep, maxdq if maxdq is not None else 0.25, 2.0)
    if not liftV["ok"]:
        return {"ok": False, "err": liftV["err"], "clr": liftV["clr"], "dq": liftV["dq"],
                "at": liftV["at"], "why": "lift"}
    qs = list(liftV["qs"])
    qCur = qs[-1]
    minClr = liftV["minClr"]
    maxErr = liftV["maxErr"]
    length = abs(t0[2] - Z)
    lastF = {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0, "at": tp, "why": "no-route"}
    for pi in range(1, len(highPts)):
        if _expired():
            return {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0, "at": tp, "why": "timeout"}
        pos = highPts[pi]
        cands = _pose_cands(kin, arm, pos, qCur, keep)
        lim = min(len(cands), 16)
        chosen = None
        isLast = (pi == len(highPts) - 1)
        if isLast:
            for ci in range(lim):
                c = cands[ci]
                br = _joint_bridge(kin, arm, qCur, c["q"], keep, Z, True)
                if not br["ok"]:
                    lastF = {"ok": False, "err": 0.0, "clr": br["clr"], "dq": 0.0,
                             "at": pos, "why": br["why"]}
                    continue
                dv = _vertical_path(kin, arm, c["q"], [tp[0], tp[1]], tp[2], Z,
                                    keep, 1.2, 1.0)
                if not dv["ok"]:
                    lastF = {"ok": False, "err": dv["err"], "clr": dv["clr"], "dq": dv["dq"],
                             "at": dv["at"], "why": "desc"}
                    continue
                chosen = {"c": c, "br": br, "dv": dv}
                break
        else:
            for ci in range(lim):
                c = cands[ci]
                br = _joint_bridge(kin, arm, qCur, c["q"], keep, Z, True)
                if br["ok"]:
                    chosen = {"c": c, "br": br}
                    break
                lastF = {"ok": False, "err": 0.0, "clr": br["clr"], "dq": 0.0,
                         "at": pos, "why": br["why"]}
        if not chosen:
            return lastF
        qs.extend(chosen["br"]["qs"])
        qCur = qs[-1]
        minClr = min(minClr, chosen["br"]["minClr"], chosen["c"]["clr"])
        maxErr = max(maxErr, chosen["c"]["err"])
        length += math.hypot(pos[0] - highPts[pi - 1][0], pos[1] - highPts[pi - 1][1])
        if isLast:
            qs.extend(chosen["dv"]["qs"][1:])
            minClr = min(minClr, chosen["dv"]["minClr"])
            maxErr = max(maxErr, chosen["dv"]["maxErr"])
            length += abs(Z - tp[2])
    maxDq = 0.0
    for i in range(1, len(qs)):
        d = max(abs(qs[i][j] - qs[i - 1][j]) for j in range(6))
        if d > maxDq:
            maxDq = d
    return {"ok": True, "qs": qs, "len": length, "maxDq": maxDq, "minClr": minClr,
            "maxErr": maxErr, "n": len(qs) - 1, "end": tp, "_route": True}


def _plan_via_keys(kin, arm, tp, keep, Z, maxdq):
    base = arm["base"]
    q0 = list(arm["q"])
    t0 = kin.tcp(q0, base)
    liftV = _vertical_path(kin, arm, q0, [t0[0], t0[1]], t0[2], Z,
                           keep, maxdq if maxdq is not None else 0.25, 2.0)
    if not liftV["ok"]:
        return {"ok": False, "err": liftV["err"], "clr": liftV["clr"], "dq": liftV["dq"],
                "at": liftV["at"], "why": "lift"}
    cands, diag = _target_candidates(kin, arm, tp, keep)
    lastF = {"ok": False, "err": diag.get("minErr", 99.0), "clr": diag.get("maxClr", -99.0),
             "dq": 99.0, "at": tp, "why": "no-target"}
    if not cands and diag.get("nSeeds"):
        lastF["why"] = ("no-target(seed %s err>1.2:%s clr<%s:%s bestErr %s bestClr %s)" %
                        (diag["nSeeds"], diag["nErr"], keep, diag["nClr"],
                         diag["minErr"], diag["maxClr"]))
    lim = min(len(cands), 18)
    for ci in range(lim):
        if _expired():
            return {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0, "at": tp, "why": "timeout"}
        ct = cands[ci]
        descV = _vertical_path(kin, arm, ct["q"], [tp[0], tp[1]], tp[2], Z,
                               keep, max(0.25, maxdq if maxdq is not None else 0.25), 2.0)
        if not descV["ok"]:
            lastF = {"ok": False, "err": descV["err"], "clr": descV["clr"], "dq": descV["dq"],
                     "at": descV["at"], "why": "desc"}
            continue
        qOver = descV["qs"][-1]
        qLift = liftV["qs"][-1]
        dHigh = max(abs(qOver[j] - qLift[j]) for j in range(6))
        nB = max(1, int(math.ceil(dHigh / 0.035)))
        bMinClr, bMinZ, bMinBase = 1e9, 1e9, 1e9
        bridge = []
        ok_bridge = True
        for k in range(1, nB + 1):
            t = k / float(nB)
            q = [qLift[j] + (qOver[j] - qLift[j]) * t for j in range(6)]
            cl, hits = _flip_clear(kin, q, base, arm["colliders"], arm["mouth"],
                                   arm["thin"], arm["ee4"])
            if cl < keep:
                lastF = {"ok": False, "err": 0.0, "clr": cl, "dq": 0.0, "at": tp,
                         "why": "bridge-clr", "q": q, "hits": hits[:3]}
                bridge = []
                ok_bridge = False
                break
            p = kin.tcp(q, base)
            if p[2] < Z - 80:
                lastF = {"ok": False, "err": 0.0, "clr": cl, "dq": 0.0, "at": tp,
                         "why": "bridge-low"}
                bridge = []
                ok_bridge = False
                break
            if p[2] < bMinZ:
                bMinZ = p[2]
            db = math.hypot(p[0] - base[0], p[1] - base[1])
            if db < bMinBase:
                bMinBase = db
            bMinClr = min(bMinClr, cl)
            bridge.append(q)
        if not ok_bridge or not bridge:
            continue
        if bMinZ < 340 or bMinBase < 120:
            lastF = {"ok": False, "err": 0.0, "clr": bMinClr, "dq": 0.0, "at": tp,
                     "why": "bridge-geom"}
            continue
        qs = liftV["qs"] + bridge + list(reversed(descV["qs"][:-1]))
        minClr = min(liftV["minClr"], descV["minClr"], bMinClr)
        maxErr = max(liftV["maxErr"], descV["maxErr"])
        maxDq = 0.0
        for i in range(1, len(qs)):
            d = max(abs(qs[i][j] - qs[i - 1][j]) for j in range(6))
            if d > maxDq:
                maxDq = d
        length = abs(t0[2] - Z) + math.hypot(tp[0] - t0[0], tp[1] - t0[1]) + abs(tp[2] - Z)
        return {"ok": True, "qs": qs, "len": length, "maxDq": maxDq, "minClr": minClr,
                "maxErr": maxErr, "n": len(qs) - 1, "end": tp, "_key": True, "_dqEnd": dHigh}
    return lastF


def _plan_from_q(kin, arm, q_init, positions, keep, maxdq):
    base = arm["base"]
    q = list(q_init)
    qs = [list(q)]
    clr0, _ = _flip_clear(kin, q, base, arm["colliders"], arm["mouth"], arm["thin"], arm["ee4"])
    minClr = clr0
    maxDq = 0.0
    maxErr = 0.0
    n = 0
    length = 0.0
    prev = None
    for p in positions:
        if _expired():
            return {"ok": False, "err": 99.0, "clr": -99.0, "dq": 99.0, "at": p, "n": n,
                    "why": "timeout"}
        if prev is not None:
            length += math.dist(p, prev)
        prev = p
        r = _solve_at(kin, arm, p, q, maxdq, keep)
        if r["err"] > 1.2 or r["clr"] < keep or r["dq"] > maxdq:
            return {"ok": False, "err": r["err"], "clr": r["clr"], "dq": r["dq"], "at": p, "n": n}
        q = r["q"]
        qs.append(list(q))
        maxDq = max(maxDq, r["dq"])
        minClr = min(minClr, r["clr"])
        maxErr = max(maxErr, r["err"])
        n += 1
    return {"ok": True, "qs": qs, "len": length, "maxDq": maxDq, "minClr": minClr,
            "maxErr": maxErr, "n": n, "end": positions[-1] if positions else None}


def _make_pts(arm, t0, target, Z, horiz, dir_, Rreq):
    if horiz < 2.0:
        return [list(target)]
    A = [t0[0], t0[1], Z]
    B = [target[0], target[1], Z]
    route = _route_points(arm, A, B, Z, dir_ or "ccw", Rreq)
    return [A] + route + [list(target)]


def plan_arm(kin, arm, target, Z, side_dir, keep, maxdq, tag="", timeout_s=45.0):
    t0 = time.time()
    t_end = t0 + max(0.5, float(timeout_s))
    _prev_dl = getattr(_DL, "deadline", None)
    _DL.deadline = t_end

    def deadline_ok():
        return time.time() <= t_end

    base = arm["base"]
    q0 = list(arm["q"])
    tv = kin.tcp(q0, base)
    t0v = [tv[0], tv[1], tv[2]]
    tp = [target[0], target[1], target[2]]
    horiz = math.hypot(tp[0] - t0v[0], tp[1] - t0v[1])
    Z = float(Z if Z is not None else Z_FLIP)
    dirs = []
    if horiz < 2.0:
        dirs.append(None)
    elif side_dir:
        dirs.append(side_dir)
    else:
        a0 = math.atan2(t0v[1] - base[1], t0v[0] - base[0])
        a1 = math.atan2(tp[1] - base[1], tp[0] - base[0])
        da = a1 - a0
        while da > math.pi:
            da -= 2 * math.pi
        while da < -math.pi:
            da += 2 * math.pi
        dirs.append("ccw" if da >= 0 else "cw")
        dirs.append("cw" if da >= 0 else "ccw")

    def makePts(dir_, Rreq=None):
        return _make_pts(arm, t0v, tp, Z, horiz, dir_, Rreq)

    plan = None
    usedDir = None
    lastFail = None
    stats = {"cands": 0, "stage": None}

    def try_plan_path(pts, tag_dir):
        nonlocal plan, lastFail
        stats["cands"] += 1
        pl = _plan_path(kin, arm, pts, keep, maxdq)
        if pl.get("ok"):
            sm = _smooth_plan(kin, arm, pl, keep)
            trv = _travel_ok(sm["qs"]) if sm.get("ok") else None
            if sm.get("ok") and trv and trv.get("ok"):
                plan = sm
                plan["dir"] = tag_dir or "path"
                lastFail = None
                return True
            lastFail = {"ok": False, "err": pl.get("maxErr"),
                        "clr": sm.get("minClr", pl.get("minClr")),
                        "dq": 0.0, "at": tp, "n": pl.get("n"), "tag": tag,
                        "why": "jtravel" if sm.get("ok") else (sm.get("reason") or "smooth")}
            if trv and not trv.get("ok"):
                lastFail.update({"j": trv["j"], "deg": trv["deg"], "maxDeg": trv["maxDeg"]})
        else:
            lastFail = pl
        return False

    # 1) 页面原成功算法: 左臂 horiz>=2 先试 R580
    if arm.get("name") == "L" and horiz >= 2.0:
        for dir_ in dirs:
            if plan is not None or not deadline_ok():
                break
            if try_plan_path(makePts(dir_, 580.0), (dir_ or "") + "+R580"):
                usedDir = (dir_ or "") + "+R580"

    # 2) 主方向 + 反向回退 (页面逻辑: 前向成功立即 break; 仅前向失败时做反向回退)
    for dir_ in dirs:
        if plan is not None or not deadline_ok():
            break
        pts = makePts(dir_)
        if try_plan_path(pts, dir_ or ""):
            usedDir = dir_ or ""
            break
        if horiz >= 2.0 and deadline_ok():
            dense = _dense_positions(t0v, pts, DS)
            if dense:
                revPos = list(reversed(dense[:-1])) + [t0v]
                cands, _diag = _target_candidates(kin, arm, tp, keep)
                lim = min(len(cands), 24)
                bestRev = None
                for ci in range(lim):
                    if not deadline_ok():
                        break
                    c = cands[ci]
                    rp = _plan_from_q(kin, arm, c["q"], revPos, keep, maxdq)
                    if not rp.get("ok"):
                        continue
                    qNear = rp["qs"][-1]
                    dqEnd = max(abs(qNear[j] - q0[j]) for j in range(6))
                    if dqEnd > maxdq * 0.8:
                        continue
                    qf = list(reversed(rp["qs"]))
                    qf[0] = list(q0)
                    mD = 0.0
                    mC, _ = _flip_clear(kin, q0, base, arm["colliders"], arm["mouth"],
                                        arm["thin"], arm["ee4"])
                    for i in range(1, len(qf)):
                        d = max(abs(qf[i][j] - qf[i - 1][j]) for j in range(6))
                        mD = max(mD, d)
                        cc, _ = _flip_clear(kin, qf[i], base, arm["colliders"], arm["mouth"],
                                            arm["thin"], arm["ee4"])
                        if cc < mC:
                            mC = cc
                    candPlan = {"ok": True, "qs": qf, "len": rp["len"],
                                "maxDq": max(rp["maxDq"], mD),
                                "minClr": min(rp["minClr"], mC),
                                "maxErr": rp["maxErr"], "n": rp["n"], "end": tp,
                                "_dqEnd": dqEnd}
                    sm = _smooth_plan(kin, arm, candPlan, keep)
                    if not sm.get("ok"):
                        continue
                    trv = _travel_ok(sm["qs"])
                    if not trv.get("ok"):
                        continue
                    if (bestRev is None or sm["maxDq"] < bestRev["maxDq"] or
                            (sm["maxDq"] == bestRev["maxDq"] and sm["minClr"] > bestRev["minClr"])):
                        bestRev = sm
                if bestRev is not None:
                    plan = bestRev
                    plan["dir"] = (dir_ or "") + "+rev"
                    usedDir = plan["dir"]
                    lastFail = None

    # 3) 扩大半径 430/500/580
    if plan is None and horiz >= 2.0 and deadline_ok():
        for RR in (430.0, 500.0, 580.0):
            if plan is not None or not deadline_ok():
                break
            for dir_ in dirs:
                if plan is not None or not deadline_ok():
                    break
                if try_plan_path(makePts(dir_, RR), (dir_ or "") + "+R%d" % int(RR)):
                    usedDir = plan["dir"]

    # 4) 沿 VHV 路点逐步换姿态
    if plan is None and horiz >= 2.0 and deadline_ok():
        for dir_ in dirs:
            if plan is not None or not deadline_ok():
                break
            pts = makePts(dir_)
            rp = _plan_via_route(kin, arm, pts, keep, Z, maxdq)
            if rp.get("ok"):
                sm = _smooth_plan(kin, arm, rp, keep)
                trv = _travel_ok(sm["qs"]) if sm.get("ok") else None
                if sm.get("ok") and trv and trv.get("ok"):
                    plan = sm
                    plan["dir"] = "route"
                    usedDir = "route"
                    lastFail = None
                    break
                lastFail = {"ok": False, "err": rp.get("maxErr"),
                            "clr": sm.get("minClr", rp.get("minClr")),
                            "dq": 0.0, "at": tp, "n": rp.get("n"), "tag": tag,
                            "why": "jtravel" if sm.get("ok") else (sm.get("reason") or "smooth")}
            else:
                lastFail = rp

    # 5) 关键姿态回退 Z+0/80/160
    if plan is None and deadline_ok():
        for dZ in (0.0, 80.0, 160.0):
            if plan is not None or not deadline_ok():
                break
            kp = _plan_via_keys(kin, arm, tp, keep, Z + dZ, maxdq)
            if kp.get("ok"):
                sm = _smooth_plan(kin, arm, kp, keep)
                trv = _travel_ok(sm["qs"]) if sm.get("ok") else None
                if sm.get("ok") and trv and trv.get("ok"):
                    plan = sm
                    plan["dir"] = "key+%d" % int(dZ) if dZ else "key"
                    usedDir = plan["dir"]
                    lastFail = None
                    break
                lastFail = {"ok": False, "err": kp.get("maxErr"),
                            "clr": sm.get("minClr", kp.get("minClr")),
                            "dq": 0.0, "at": tp, "n": kp.get("n"), "tag": tag,
                            "why": "jtravel" if sm.get("ok") else (sm.get("reason") or "smooth")}
            else:
                lastFail = kp

    # 6) 软安全余量 1.8: key-margin Z+0/80/160/240
    if plan is None and keep > 1.8 and deadline_ok():
        for dZ in (0.0, 80.0, 160.0, 240.0):
            if plan is not None or not deadline_ok():
                break
            kp = _plan_via_keys(kin, arm, tp, 1.8, Z + dZ, maxdq)
            if kp.get("ok"):
                sm = _smooth_plan(kin, arm, kp, 1.8)
                trv = _travel_ok(sm["qs"]) if sm.get("ok") else None
                if sm.get("ok") and trv and trv.get("ok"):
                    plan = sm
                    plan["dir"] = "key-margin" + (("+%d" % int(dZ)) if dZ else "")
                    usedDir = plan["dir"]
                    lastFail = None
                    break
                lastFail = {"ok": False, "err": kp.get("maxErr"),
                            "clr": sm.get("minClr", kp.get("minClr")),
                            "dq": 0.0, "at": tp, "n": kp.get("n"), "tag": tag,
                            "why": "jtravel" if sm.get("ok") else (sm.get("reason") or "smooth")}
            else:
                lastFail = kp

    _DL.deadline = _prev_dl
    return {"ok": plan is not None, "plan": plan, "usedDir": usedDir,
            "lastFail": lastFail, "stats": stats, "ms": round((time.time() - t0) * 1000.0, 1)}


def arm_traj(payload):
    """入口: POST /space/plan/task_ik (mode=arm_traj)."""
    t0 = time.time()
    payload = payload if isinstance(payload, dict) else {}
    side = str(payload.get("side") or "R")
    q0 = [float(v) for v in (payload.get("q0") or [0.0] * 6)]
    target = [float(v) for v in (payload.get("target") or [0, 0, 0])]
    Z = float(payload.get("Z") if payload.get("Z") is not None else target[2])
    side_dir = payload.get("dir") or None
    tag = payload.get("tag") or ""
    keep = float(payload.get("keep_clear") if payload.get("keep_clear") is not None else CLEAR_MIN)
    maxdq = float(payload.get("maxdq") if payload.get("maxdq") is not None else MAX_DQ)
    mouth_raw = float(payload.get("mouth") or 0.0)
    thin = bool(payload.get("thin"))
    ee4 = bool(payload.get("ee4"))
    mouth = abs(mouth_raw if mouth_raw else (95.6 if ee4 else 81.6))
    cols = []
    for c in (payload.get("colliders") or []):
        try:
            cols.append({"kind": c.get("kind") or "box",
                         "cx": float(c["cx"]), "cy": float(c["cy"]), "cz": float(c["cz"]),
                         "hx": float(c["hx"]), "hy": float(c["hy"]), "hz": float(c["hz"]),
                         "th": float(c.get("th") or 0.0),
                         "label": c.get("label") or "", "tag": c.get("tag") or ""})
        except Exception:
            continue
    kin, d = _kin()
    arms = d["arms"]["arms"]
    home = [float(v) for v in arms[side]["q_rad"]]
    base = tuple(float(v) for v in arms[side]["base_mm"])
    arm = {"name": side, "q": list(q0), "q0": list(home), "base": base,
           "mouth": mouth, "thin": thin, "ee4": ee4, "colliders": cols}
    res = plan_arm(kin, arm, target, Z, side_dir, keep, maxdq, tag=tag,
                   timeout_s=float(payload.get("timeout_s") or 45.0))
    if not res.get("ok") or not res.get("plan"):
        lf = res.get("lastFail") or {}
        return {"ok": False, "mode": "arm_traj", "side": side, "tag": tag,
                "err": "server trajectory infeasible for %s tag=%s target=%s Z=%s (%s)" %
                       (side, tag, [round(v, 1) for v in target], Z, lf.get("why") or "unknown"),
                "stats": lf, "colliders": len(cols),
                "ms": round((time.time() - t0) * 1000.0, 1)}
    plan = res["plan"]
    qs = plan["qs"]
    dur = 0.0
    for i in range(1, len(qs)):
        dq = max(abs(qs[i][j] - qs[i - 1][j]) for j in range(6))
        dur += max(0.05, dq / JSPEED_MAX * 1000.0)
    return {"ok": True, "mode": "arm_traj", "side": side, "tag": tag,
            "service": "task_ik", "service_path": "/space/plan/task_ik",
            "qs": [[round(v, 5) for v in q] for q in qs],
            "n": plan.get("n", len(qs) - 1), "len": round(plan.get("len") or 0.0, 1),
            "maxDq": round(plan.get("maxDq") or 0.0, 4),
            "minClr": round(plan.get("minClr") or 0.0, 2),
            "maxErr": round(plan.get("maxErr") or 0.0, 2),
            "dir": plan.get("dir"), "dur_ms": round(dur, 1),
            "ms": round((time.time() - t0) * 1000.0, 1),
            "stats": res.get("stats")}


def arm_batch(payload):
    """一次请求规划「当前轮次」的整段动作位姿点 (服务端先算完 qs, 页面只回放).
    payload.steps: [{target, Z, dir, tag, carry}], 共用 side/q0/mouth/ee4/thin/keep_clear/maxdq;
    carry=true 的步骤用 colliders_carry (已把本轮要抓的模块从碰撞体里排除), 其余用 colliders.
    返回 plans 与 steps 一一对应; 每段 qs 首尾相接 (上一段末 q 作为下一段 q0).
    """
    t0 = time.time()
    payload = payload if isinstance(payload, dict) else {}
    side = str(payload.get("side") or "R")
    q_cur = [float(v) for v in (payload.get("q0") or [0.0] * 6)]
    steps = payload.get("steps") or []
    cols0 = payload.get("colliders") or []
    cols_c = payload.get("colliders_carry") or cols0
    step_t = float(payload.get("step_timeout_s") or payload.get("timeout_s") or 12.0)
    total_t = float(payload.get("total_timeout_s") or 180.0)
    plans = []
    all_ok = True
    err = None
    for st in steps:
        if time.time() - t0 > total_t:
            all_ok = False
            err = "batch total timeout"
            break
        p = dict(payload)
        p["mode"] = "arm_traj"
        p["side"] = side
        p["q0"] = list(q_cur)
        p["target"] = st.get("target") or [0, 0, 0]
        p["Z"] = st.get("Z", p["target"][2] if len(p["target"]) > 2 else 0.0)
        p["dir"] = st.get("dir") or None
        p["tag"] = st.get("tag") or ""
        p["timeout_s"] = float(st.get("timeout_s") or step_t)
        p["colliders"] = cols_c if st.get("carry") else cols0
        r = arm_traj(p)
        if not r.get("ok") or not r.get("qs"):
            all_ok = False
            err = r.get("err") or "step failed"
            plans.append({"ok": False, "tag": p["tag"], "err": err, "ms": r.get("ms")})
            break
        plans.append({"ok": True, "tag": p["tag"], "target": p["target"], "Z": p["Z"],
                      "qs": r["qs"], "n": r["n"],
                      "len": r["len"], "maxDq": r["maxDq"], "minClr": r["minClr"],
                      "maxErr": r["maxErr"], "dir": r.get("dir"),
                      "dur_ms": r.get("dur_ms"), "ms": r.get("ms")})
        q_cur = list(r["qs"][-1])
    return {"ok": bool(all_ok and len(plans) == len(steps)), "mode": "arm_batch",
            "side": side, "plans": plans, "n_steps": len(steps), "done_steps": len(plans),
            "err": err, "ms": round((time.time() - t0) * 1000.0, 1)}

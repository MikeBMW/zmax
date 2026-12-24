"""场景页规划的 IK 预解 (服务端算好, 页面直接播 — 浏览器解 5000+ 点太慢)。
   FK 与 tools/web/tcp-ar.html urdfFK 同源 (rpy 链 + 绕关节轴旋转), TCP = URDF 里 tool1 的平移。

   2026-12-12 修正 (老倪: 摆盘时右手陷入桌子底下, 都碰撞桌子了):
   位置-only CCD 从单一初值解, 会收敛到「工具轴朝上 / 翻腕」的解 —— 实测右侧步19 place 时
   link4 z=-154、link5 z=-178、工具轴 link6→tool1 反而朝上(+z), 前臂整条穿到台面以下。
   现在每个 waypoint 按三级策略解, 并输出判据 (tilt_deg = 工具轴偏离竖直的角度, clear = 关节链
   在桌面投影内的最低点相对台面余量, 负值 = 撞桌), 页面/交付直接引用:
     ① 位置 CCD (warm start, 老算法) → 若 tilt≤TILT_OK 且净空够, 直接用;
     ② 否则 6D DLS (法兰到「目标+竖直 L」+ 工具轴朝下), 多初值, 取 err≤1mm 且 tilt≤TILT_OK;
     ③ 还不行 ⇒ 多初值 CCD 里按 (tilt 小, 净空大) 挑 —— 保证不穿桌, 允许工具轴倾斜
        (实测这些点都是 x≈815 的近行程极限位, 竖直吸嘴在几何上够不着)。
"""
import math
import random

I3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

CHAIN = ['XMS5-R800-W4G3B4C_base', 'XMS5-R800-W4G3B4C_link1', 'XMS5-R800-W4G3B4C_link2',
         'XMS5-R800-W4G3B4C_link3', 'XMS5-R800-W4G3B4C_link4', 'XMS5-R800-W4G3B4C_link5',
         'XMS5-R800-W4G3B4C_link6', 'tool0', 'tool1']

TILT_OK = 70.0       # 工具轴相对竖直 ≤70° 即可: 260mm 那截是 URDF 幻影杆, 为了「竖直」把腕绕一整圈更难看
CLEAR_OK = 25.0      # 台面上方最低余量 (mm), 小于它就算贴桌
SEED_TRIES = 5       # 一级 (零空间对齐) 的初值个数
TRAVEL_OK = 90.0     # 相邻 waypoint 单轴转角上限(度): >90 度 就算换支/绕大回环, 不许直接收 (45 度会把正常的大幅移动也挡掉)
LIM = (3.05, 3.05, 3.05, 6.28, 6.28, 6.28)     # J1~J3 限位; 腕部 3 轴按 ±360° (URDF 无限位)
DOWN = (0.0, 0.0, -1.0)

_MEMO = {}           # (base, x, y, z) → (q, err, tilt, clear); 多份规划共用同一批目标点


def _rpy(r, p, y):
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return ((cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
            (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
            (-sp, cp * sr, cp * cr))


def _mm(a, b):
    return tuple(tuple(a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j] for j in range(3)) for i in range(3))


def _mv(a, v):
    return (a[0][0] * v[0] + a[0][1] * v[1] + a[0][2] * v[2],
            a[1][0] * v[0] + a[1][1] * v[1] + a[1][2] * v[2],
            a[2][0] * v[0] + a[2][1] * v[1] + a[2][2] * v[2])


def _arot(ax, q):
    n = math.sqrt(ax[0] ** 2 + ax[1] ** 2 + ax[2] ** 2) or 1.0
    x, y, z = ax[0] / n, ax[1] / n, ax[2] / n
    c, s, C = math.cos(q), math.sin(q), 1 - math.cos(q)
    return ((x * x * C + c, x * y * C - z * s, x * z * C + y * s),
            (y * x * C + z * s, y * y * C + c, y * z * C - x * s),
            (z * x * C - y * s, z * y * C + x * s, z * z * C + c))


def _fkmap(urdf, q):
    """返回 (关节世界原点, 关节世界轴, 关节序号, {link: 世界平移(米)})"""
    Mx = {"world": (I3, (0.0, 0.0, 0.0))}
    qi, ori, axes, idx = 0, [], [], []
    for j in urdf["joints"]:
        pR, pt = Mx.get(j["parent"], (I3, (0.0, 0.0, 0.0)))
        R = _rpy(j["rpy"][0], j["rpy"][1], j["rpy"][2])
        pr = _mv(pR, j["xyz"])
        tw = (pr[0] + pt[0], pr[1] + pt[1], pr[2] + pt[2])
        if j["type"] in ("revolute", "continuous"):
            qq = q[qi] if qi < len(q) else 0.0
            ori.append(tw)
            axes.append(_mv(pR, j["axis"]))
            idx.append(qi)
            qi += 1
            R = _mm(R, _arot(j["axis"], qq))
        Mx[j["child"]] = (_mm(pR, R), tw)
    return ori, axes, idx, {k: v[1] for k, v in Mx.items()}


def chain(urdf, q):
    """返回 (各关节世界原点, 各关节世界轴, 关节序号, TCP)"""
    ori, axes, idx, mp = _fkmap(urdf, q)
    return ori, axes, idx, mp["tool1"]


def fk_tcp(urdf, q, base=(0.0, 0.0, 0.0)):
    t = chain(urdf, q)[3]                       # URDF 是米, 场景是毫米
    return (t[0] * 1000.0 + base[0], t[1] * 1000.0 + base[1], t[2] * 1000.0 + base[2])


def _rot_from_rpy(r, p, y):
    return _rpy(r, p, y)


def _rot_to_rpy(R):
    """R = Rz(yaw) Ry(pitch) Rx(roll) (URDF rpy 约定) → [roll,pitch,yaw] deg"""
    sp = max(-1.0, min(1.0, -R[2][0]))
    p = math.asin(sp)
    cp = math.cos(p)
    if abs(cp) > 1e-8:
        r = math.atan2(R[2][1], R[2][2])
        y = math.atan2(R[1][0], R[0][0])
    else:
        r = 0.0
        y = math.atan2(-R[0][1], R[1][1])
    return [round(math.degrees(r), 3), round(math.degrees(p), 3), round(math.degrees(y), 3)]


def _rot_to_quat_wxyz(R):
    tr = R[0][0] + R[1][1] + R[2][2]
    if tr > 0:
        s = math.sqrt(tr + 1.0) * 2.0
        w = 0.25 * s
        x = (R[2][1] - R[1][2]) / s
        y = (R[0][2] - R[2][0]) / s
        z = (R[1][0] - R[0][1]) / s
    elif R[0][0] > R[1][1] and R[0][0] > R[2][2]:
        s = math.sqrt(max(0.0, 1.0 + R[0][0] - R[1][1] - R[2][2])) * 2.0
        w = (R[2][1] - R[1][2]) / s
        x = 0.25 * s
        y = (R[0][1] + R[1][0]) / s
        z = (R[0][2] + R[2][0]) / s
    elif R[1][1] > R[2][2]:
        s = math.sqrt(max(0.0, 1.0 + R[1][1] - R[0][0] - R[2][2])) * 2.0
        w = (R[0][2] - R[2][0]) / s
        x = (R[0][1] + R[1][0]) / s
        y = 0.25 * s
        z = (R[1][2] + R[2][1]) / s
    else:
        s = math.sqrt(max(0.0, 1.0 + R[2][2] - R[0][0] - R[1][1])) * 2.0
        w = (R[1][0] - R[0][1]) / s
        x = (R[0][2] + R[2][0]) / s
        y = (R[1][2] + R[2][1]) / s
        z = 0.25 * s
    return [round(w, 6), round(x, 6), round(y, 6), round(z, 6)]


def _fkmap_rot(urdf, q):
    """与 _fkmap 相同 FK, 额外保留每个 link 的旋转矩阵 R。"""
    M = {"world": (I3, (0.0, 0.0, 0.0))}
    qi = 0
    for j in urdf["joints"]:
        pR, pt = M.get(j["parent"], (I3, (0.0, 0.0, 0.0)))
        R = _rpy(j["rpy"][0], j["rpy"][1], j["rpy"][2])
        pr = _mv(pR, j["xyz"])
        tw = (pr[0] + pt[0], pr[1] + pt[1], pr[2] + pt[2])
        if j["type"] in ("revolute", "continuous"):
            qq = q[qi] if qi < len(q) else 0.0
            qi += 1
            R = _mm(R, _arot(j["axis"], qq))
        M[j["child"]] = (_mm(pR, R), tw)
    return M


def tcp_pose6d(urdf, q, base=(0.0, 0.0, 0.0)):
    """当前关节角的末端 6D 位姿 (与 task_plan wps 同一姿态约定):
       tool frame z = 吸嘴轴 (tool0→tool1) 指向末端; x = 基座 +X 在垂直于 z 平面的投影;
       rpy_deg 按 URDF R=Rz(y)Ry(p)Rx(r); quat_wxyz=[w,x,y,z]。
    """
    M = _fkmap_rot(urdf, q)
    p0, t0 = M.get("tool0", (I3, (0.0, 0.0, 0.0)))
    p1, t1 = M.get("tool1", (I3, (0.0, 0.0, 0.0)))
    z = (t1[0] - t0[0], t1[1] - t0[1], t1[2] - t0[2])
    zn = math.sqrt(z[0] ** 2 + z[1] ** 2 + z[2] ** 2) or 1.0
    z = (z[0] / zn, z[1] / zn, z[2] / zn)
    # x = z × base_y (竖直向下时 = +X); 退化时退回 z × base_x
    x = (z[1] * 0.0 - z[2] * 1.0, z[2] * 0.0 - z[0] * 0.0, z[0] * 1.0 - z[1] * 0.0)
    xn = math.sqrt(x[0] ** 2 + x[1] ** 2 + x[2] ** 2)
    if xn < 1e-8:
        x = (z[1] * 0.0 - z[2] * 0.0, z[2] * 1.0 - z[0] * 0.0, z[0] * 0.0 - z[1] * 1.0)
        xn = math.sqrt(x[0] ** 2 + x[1] ** 2 + x[2] ** 2) or 1.0
    x = (x[0] / xn, x[1] / xn, x[2] / xn)
    y = (z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0])
    R = ((x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2]))
    xyz = fk_tcp(urdf, q, base)
    return {"xyz_mm": [round(xyz[0], 3), round(xyz[1], 3), round(xyz[2], 3)],
            "rpy_deg": _rot_to_rpy(R), "quat_wxyz": _rot_to_quat_wxyz(R),
            "tool_axis": [round(z[0], 6), round(z[1], 6), round(z[2], 6)],
            "tilt_deg": round(tool_tilt(urdf, q), 2)}


def tool_len(urdf):
    """法兰(tool0) → TCP(tool1) 距离 mm (视觉上那根工具轴的长度)"""
    for j in urdf["joints"]:
        if j["child"] == "tool1":
            t = j["xyz"]
            return math.sqrt(t[0] ** 2 + t[1] ** 2 + t[2] ** 2) * 1000.0
    return 0.0


def tool_tilt(urdf, q):
    """工具轴 (法兰→TCP) 相对竖直向下的偏角 (度); 0 = 吸嘴正朝下, 180 = 朝上"""
    _, _, _, mp = _fkmap(urdf, q)
    a, b = mp["tool0"], mp["tool1"]
    d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    n = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) or 1.0
    return math.degrees(math.acos(max(-1.0, min(1.0, -d[2] / n))))


def _ang(v1, v2, ax):
    """绕轴 ax 把 v1 转到 v2 的角度 (带符号)"""
    cx = v1[1] * v2[2] - v1[2] * v2[1]
    cy = v1[2] * v2[0] - v1[0] * v2[2]
    cz = v1[0] * v2[1] - v1[1] * v2[0]
    ang = math.atan2(math.sqrt(cx * cx + cy * cy + cz * cz),
                     v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2])
    sgn = 1.0 if (cx * ax[0] + cy * ax[1] + cz * ax[2]) >= 0 else -1.0
    return ang * sgn


def ik(urdf, target, q0=None, base=(0.0, 0.0, 0.0), iters=60, tol=0.4, step=0.35, aim=None):
    """CCD 位置解 (aim 只为兼容旧签名)。返回 (q, 位置残差 mm)"""
    tgt = ((target[0] - base[0]) / 1000.0, (target[1] - base[1]) / 1000.0, (target[2] - base[2]) / 1000.0)
    q = list(q0) if q0 else [0.0] * 6
    tol_m = tol / 1000.0                    # tol 用毫米, 内部算的是米
    best, bestq = 1e18, list(q)
    for _ in range(iters):
        ori, axes, idx, tcp = chain(urdf, q)
        e = math.dist(tcp, tgt)
        if e < best:
            best, bestq = e, list(q)
        if e < tol_m:
            break
        for k in range(len(idx) - 1, -1, -1):
            o, ax = ori[k], axes[k]
            v1 = (tcp[0] - o[0], tcp[1] - o[1], tcp[2] - o[2])
            v2 = (tgt[0] - o[0], tgt[1] - o[1], tgt[2] - o[2])
            q[idx[k]] = max(-3.05, min(3.05, q[idx[k]] + max(-step, min(step, _ang(v1, v2, ax)))))
            ori, axes, idx, tcp = chain(urdf, q)       # 精确重算
            if math.dist(tcp, tgt) < tol_m:
                break
        if math.dist(tcp, tgt) < best:
            best, bestq = math.dist(tcp, tgt), list(q)
    e = math.dist(fk_tcp(urdf, bestq, base), target)
    return bestq, e


def _solve6(A, b):
    """6x6 线性方程组 (主元高斯消元)"""
    n = len(b)
    M = [list(A[i]) + [b[i]] for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            return None
        M[c], M[p] = M[p], M[c]
        pv = M[c][c]
        for r in range(n):
            if r == c:
                continue
            f = M[r][c] / pv
            if f:
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def dls(urdf, target, q0, base=(0.0, 0.0, 0.0), iters=110, tol=0.5, w_rot=200.0, aim=None):
    """6D 阻尼最小二乘: 法兰(tool0) → 目标+竖直 aim, 且工具轴竖直朝下。
    返回 (q, 位置残差 mm, 姿态残差 度)"""
    aim = aim or tool_len(urdf)
    tgt = tuple((target[i] - base[i]) / 1000.0 for i in range(3))
    F = (tgt[0], tgt[1], tgt[2] + aim / 1000.0)
    q = [max(-LIM[i], min(LIM[i], q0[i])) for i in range(6)]
    best = None
    for _ in range(iters):
        ori, axes, idx, mp = _fkmap(urdf, q)
        p, t1 = mp["tool0"], mp["tool1"]
        d = (t1[0] - p[0], t1[1] - p[1], t1[2] - p[2])
        n = math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) or 1.0
        ax = (d[0] / n, d[1] / n, d[2] / n)
        ep = [(F[0] - p[0]) * 1000.0, (F[1] - p[1]) * 1000.0, (F[2] - p[2]) * 1000.0]
        cx = (ax[1] * DOWN[2] - ax[2] * DOWN[1], ax[2] * DOWN[0] - ax[0] * DOWN[2], ax[0] * DOWN[1] - ax[1] * DOWN[0])
        s = math.sqrt(cx[0] ** 2 + cx[1] ** 2 + cx[2] ** 2)
        c = sum(ax[i] * DOWN[i] for i in range(3))
        ang = math.atan2(s, c)
        rv = (0.0, 0.0, 0.0) if s < 1e-9 else (cx[0] / s * ang, cx[1] / s * ang, cx[2] / s * ang)
        epn = math.sqrt(ep[0] ** 2 + ep[1] ** 2 + ep[2] ** 2)
        angd = math.degrees(ang)
        sc = epn + 40.0 * ang
        if best is None or sc < best[0]:
            best = (sc, list(q), epn, angd)
        if epn < tol and angd < 0.6:
            break
        e = ep + [rv[i] * w_rot for i in range(3)]
        J = [[0.0] * 6 for _ in range(6)]
        for col in range(6):
            o = ori[col]
            a = axes[col]
            r = (p[0] - o[0], p[1] - o[1], p[2] - o[2])
            jp = (a[1] * r[2] - a[2] * r[1], a[2] * r[0] - a[0] * r[2], a[0] * r[1] - a[1] * r[0])
            for i in range(3):
                J[i][col] = jp[i] * 1000.0
            jr = (a[1] * ax[2] - a[2] * ax[1], a[2] * ax[0] - a[0] * ax[2], a[0] * ax[1] - a[1] * ax[0])
            for i in range(3):
                J[3 + i][col] = jr[i] * w_rot
        A = [[sum(J[i][k] * J[j][k] for k in range(6)) for j in range(6)] for i in range(6)]
        tr = sum(A[i][i] for i in range(6)) / 6.0
        for i in range(6):
            A[i][i] += (1e-3 * tr if tr > 0 else 1.0)
        y = _solve6(A, e)
        if y is None:
            break
        dq = [sum(J[i][k] * y[i] for i in range(6)) for k in range(6)]
        m = max(abs(v) for v in dq)
        if m > 0.30:
            dq = [v * 0.30 / m for v in dq]
        q = [max(-LIM[i], min(LIM[i], q[i] + dq[i])) for i in range(6)]
    if best is None:                                # 迭代 0 次这种极端情况
        return list(q), 1e9, 180.0
    return best[1], best[2], best[3]


def clearance(urdf, q, base, box, nsamp=12):
    """关节链采样点落在桌面投影内时的最低余量 mm (相对台面); 全在投影外 → 1e9"""
    if not box:
        return 1e9
    x0, x1, y0, y1, zt = box
    _, _, _, mp = _fkmap(urdf, q)
    pts = [mp[n] for n in CHAIN if n in mp]
    lo = 1e9
    for i in range(len(pts) - 1):
        A, B = pts[i], pts[i + 1]
        for s in range(nsamp + 1):
            f = s / float(nsamp)
            x = (A[0] + (B[0] - A[0]) * f) * 1000.0 + base[0]
            y = (A[1] + (B[1] - A[1]) * f) * 1000.0 + base[1]
            z = (A[2] + (B[2] - A[2]) * f) * 1000.0 + base[2]
            if x0 - 10 <= x <= x1 + 10 and y0 - 10 <= y <= y1 + 10 and z < lo:
                lo = z - zt
    return lo


def _box_of():
    """桌面投影 (x0,x1,y0,y1,台面z) —— 真源 = 场景 payload (桌子 cell); 取不到就不做净空打分"""
    try:
        import space_tray_scene_page as _P
        t = _P.scene_payload()["table"]
        px, py = float(t["pos_mm"][0]), float(t["pos_mm"][1])
        sx, sy = float(t["size_mm"][0]), float(t["size_mm"][1])
        return (px - sx / 2.0, px + sx / 2.0, py - sy / 2.0, py + sy / 2.0, 0.0)
    except Exception:                                           # noqa: BLE001
        return None


def _eval(urdf, q, xyz, base, box):
    _, _, _, mp = _fkmap(urdf, q)
    e = math.dist(fk_tcp(urdf, q, base), xyz)
    return q, e, tool_tilt(urdf, q), clearance(urdf, q, base, box)


def ccd_link(urdf, link, target, q0, base=(0.0, 0.0, 0.0), iters=40, tol=0.4, step=0.35):
    """把指定 link 拉到 target 的 CCD (这里用来把「法兰 tool0」拉到目标上方)"""
    tgt = tuple((target[i] - base[i]) / 1000.0 for i in range(3))
    q = list(q0)
    tol_m = tol / 1000.0
    best, bestq = 1e18, list(q)
    for _ in range(iters):
        ori, axes, idx, mp = _fkmap(urdf, q)
        p = mp[link]
        e = math.dist(p, tgt)
        if e < best:
            best, bestq = e, list(q)
        if e < tol_m:
            break
        for k in range(len(idx) - 1, -1, -1):
            o, ax = ori[k], axes[k]
            a = _ang((p[0] - o[0], p[1] - o[1], p[2] - o[2]),
                     (tgt[0] - o[0], tgt[1] - o[1], tgt[2] - o[2]), ax)
            q[idx[k]] = max(-LIM[idx[k]], min(LIM[idx[k]], q[idx[k]] + max(-step, min(step, a))))
            ori, axes, idx, mp = _fkmap(urdf, q)
            p = mp[link]
            if math.dist(p, tgt) < tol_m:
                break
    _, _, _, mp = _fkmap(urdf, bestq)
    return bestq, math.dist(mp[link], tgt) * 1000.0


def null_align(urdf, xyz, q0, base=(0.0, 0.0, 0.0), aim=None, rounds=24):
    """先把法兰摆到「目标点 + 竖直 aim」, 再在自运动零空间里把工具轴拧到竖直朝下。
    返回 (q, 法兰残差 mm, tilt 度)。"""
    aim = aim or tool_len(urdf)
    F = (xyz[0], xyz[1], xyz[2] + aim)
    q, e = ccd_link(urdf, "tool0", F, q0, base, iters=120)
    if e > 1.0:
        q2, e2 = ccd_link(urdf, "tool0", F, [0.0] * 6, base, iters=200)
        if e2 < e:
            q, e = q2, e2
    tilt = tool_tilt(urdf, q)
    for _ in range(rounds):
        if tilt <= 2.0 or e > 1.0:
            break
        cand = None
        for k in (2, 3, 4, 5):                      # 肘 + 腕: 不改变法兰位置的旋转
            for s in (0.10, -0.10):
                qq = list(q)
                qq[k] += s
                qq, ee = ccd_link(urdf, "tool0", F, qq, base, iters=10, tol=0.3)
                if ee > 1.0:
                    continue
                t2 = tool_tilt(urdf, qq)
                if cand is None or t2 < cand[0] - 0.05:
                    cand = (t2, qq, ee)
        if cand is None:
            break
        tilt, q, e = cand
    return q, e, tilt


def _travel(q, q_prev):
    """相邻 waypoint 的关节总行程(度) —— 用来压「绕大回环/腕翻一整圈」"""
    if not q_prev:
        return 0.0
    return sum(abs(a - b) for a, b in zip(q, q_prev)) * 57.29578


def _solve(urdf, xyz, q_prev, base, box, rng):
    key = (base, round(xyz[0], 1), round(xyz[1], 1), round(xyz[2], 1))
    if key in _MEMO:
        c = _MEMO[key]
        # 同一目标但上一点不同: 直接返回缓存解会让腕/肘换成另一支 ⇒ 画面上绕大回环。
        # 行程超限就按当前 q_prev 重解一次 (快路只要 ~1ms)。
        if (not q_prev or _travel(c[0], q_prev) <= TRAVEL_OK) and c[1] <= 1.0 and c[3] >= CLEAR_OK:
            return list(c[0]), c[1], c[2], c[3]
    pool = []

    def add(q):
        # 腕部 3 轴限位 ±360° ⇒ 先按 2π 整数倍「就近绕」, 免得 J6 从上一点 −3.00 跳到 +2.87
        # 让画面插值绕整整 267° (老倪报的「绕大回环」). FK/倾角/净空对 ±2π 等价, 只影响插值路径.
        if q_prev:
            q = list(q)
            for j in range(6):
                pick = q[j]
                for k in (-2, -1, 1, 2):
                    cand = q[j] + k * 2.0 * math.pi
                    if abs(cand) <= LIM[j] + 1e-9 and abs(cand - q_prev[j]) < abs(pick - q_prev[j]) - 1e-9:
                        pick = cand
                q[j] = pick
        c = _eval(urdf, q, xyz, base, box)
        c = c + (_travel(q, q_prev),)      # c[4] = 相对上一点的关节行程
        pool.append(c)
        return c

    def done(c):
        return c[1] <= 1.0 and c[2] <= TILT_OK and c[3] >= CLEAR_OK

    def solid(c):                          # 到位 + 不穿桌 → 直接收
        # 注意: 这里不能加「行程小」的条件 —— 方盘↔料盘之间本来就是 150~215° 的换向,
        # 那是真行程; 加了它会把每个正常点都打进昂贵的多初值搜索 (实测 288 点 50s)。
        return c[1] <= 1.0 and c[2] <= TILT_OK and c[3] >= 0.0

    flip = list(q_prev)
    flip[3] += math.pi
    flip[5] += math.pi
    # ⓪ 快路: 用上一点的解 warm start, 姿态没跑偏就直接收 (绝大多数点走这里, ~1ms)
    q0, e0 = ik(urdf, xyz, q_prev, base)
    c0 = add(q0)
    if solid(c0):
        _MEMO[key] = c0
        return c0[:4]
    # ① 零空间对齐: 法兰抬到目标上方 → 工具轴拧竖直, 再 6D DLS 收残差
    for seed in (q_prev, [0.0] * 6, flip):
        qn, fe, _tl = null_align(urdf, xyz, seed, base, rounds=16)
        if fe > 3.0:                                     # 法兰都到不了 ⇒ 竖直姿态不可行
            add(qn)
            continue
        qp, _ep, _ang_ = dls(urdf, xyz, qn, base, iters=80)
        c = add(qp)
        if solid(c):
            _MEMO[key] = c
            return c[:4]
        c2 = add(qn)
        if solid(c2):
            _MEMO[key] = c2
            return c2[:4]
        if c2[1] <= 1.0 and c2[2] <= TILT_OK:            # 竖直且到位, 只是贴桌
            break
    # ② 兜底: 位置 CCD 多初值 —— 只要「不穿桌」就收, tilt 次优也认
    rnd = [rng.uniform(-2.8, 2.8) for _ in range(6)]
    for seed in (q_prev, [0.0] * 6, flip, rnd,
                 [rng.uniform(-2.8, 2.8) for _ in range(6)], [rng.uniform(-2.8, 2.8) for _ in range(6)]):
        qq, _e = ik(urdf, xyz, seed, base, iters=120)
        add(qq)
        if solid(pool[-1]):
            _MEMO[key] = pool[-1]
            return pool[-1][:4]
    # 打分: 先绝不允许穿桌(权重 1e4), 再压行程(绕大回环), 最后才看工具倾角
    def cost(x):
        if x[3] < CLEAR_OK:                     # 实在躲不开时: 先挑「陷得最浅」的那支, 不是行程最小的
            return 10000.0 + (CLEAR_OK - x[3])
        return x[4] + 0.3 * x[2]
    good = [x for x in pool if x[1] <= 1.0]
    best = min(good, key=cost) if good else min(pool, key=lambda x: (x[1], x[2]))
    # 走到这里的点, 缓存解要么与当前 q_prev 差太远, 要么被否决 —— 直接以新解覆盖
    _MEMO[key] = best
    return best[:4]


def build(plan, urdf, arms, box=None, log=None):
    """对每侧规划逐 waypoint 解 IK; 返回 {"ok":True,"sides":[...]}"""
    if box is None:
        box = _box_of()
    out = []
    for sd in plan["sides"]:
        side = sd["side"]
        base = (arms[side]["base_mm"][0], arms[side]["base_mm"][1], arms[side]["base_mm"][2])
        q = list(arms[side]["q_rad"])
        rng = random.Random(20261212 + (0 if side == "R" else 1))
        kf, emax, eat, clmin, clat, tlmax, tlat = [], 0.0, "", 1e9, "", 0.0, ""
        for st in sd["steps"]:
            for w in st["wps"]:
                q, e, tl, cl = _solve(urdf, w["xyz"], q, base, box, rng)
                if cl < clmin:
                    clmin, clat = cl, "步%d %s" % (st["i"], w["n"])
                if tl > tlmax:
                    tlmax, tlat = tl, "步%d %s" % (st["i"], w["n"])
                if e > emax:
                    emax, eat = e, "步%d %s" % (st["i"], w["n"])
                pose = None
                try:
                    pose = tcp_pose6d(urdf, q, base)
                except Exception:                                  # noqa: BLE001
                    pose = {}
                kf.append({"step": st["i"], "wp": w["n"], "grip": w["grip"], "xyz": w["xyz"],
                           "q": [round(v, 5) for v in q], "err": round(e, 1),
                           "tilt_deg": round(tl, 1), "clear": (round(cl, 1) if cl < 1e8 else None),
                           "rpy_deg": pose.get("rpy_deg"), "quat_wxyz": pose.get("quat_wxyz"),
                           "tool_axis": pose.get("tool_axis"),
                           "tcp_xyz_mm": pose.get("xyz_mm"),
                           "target_rpy_deg": w.get("rpy_deg"), "target_quat_wxyz": w.get("quat_wxyz")})
        out.append({"side": side, "kf": kf, "errMax": round(emax, 1), "errAt": eat,
                    "tiltMax": round(tlmax, 1), "tiltAt": tlat,
                    "clearMin": (round(clmin, 1) if clmin < 1e8 else None), "clearAt": clat,
                    "n": len(kf)})
        if log:
            log("IK %s: %d 点, 残差 max %.1fmm @%s, tilt max %.1f° @%s, 台面净空 min %s"
                % (side, len(kf), emax, eat, tlmax, tlat, clmin))
    return {"ok": True, "tool_len_urdf": round(tool_len(urdf), 1), "sides": out}

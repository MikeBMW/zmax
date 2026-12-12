"""场景页规划的 IK 预解 (服务端算好, 页面直接播 — 浏览器解 5000+ 点太慢)。
   FK 与 tools/web/tcp-ar.html urdfFK 同源 (rpy 链 + 绕关节轴旋转), TCP = URDF 里 tool1 的平移。
   CCD 位置解, 初值用上一点 (warm start)。"""
import json
import math

I3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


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


def chain(urdf, q):
    """返回 (各关节世界原点, 各关节世界轴, 关节序号, TCP)"""
    Mx = {"world": (I3, (0.0, 0.0, 0.0))}
    qi, ori, axes, idx = 0, [], [], []
    for j in urdf["joints"]:
        pR, pt = Mx.get(j["parent"], (I3, (0.0, 0.0, 0.0)))
        R = _rpy(j["rpy"][0], j["rpy"][1], j["rpy"][2])
        tl = j["xyz"]
        pr = _mv(pR, tl)
        tw = (pr[0] + pt[0], pr[1] + pt[1], pr[2] + pt[2])
        if j["type"] in ("revolute", "continuous"):
            qq = q[qi] if qi < len(q) else 0.0
            ori.append(tw)
            axes.append(_mv(pR, j["axis"]))
            idx.append(qi)
            qi += 1
            R = _mm(R, _arot(j["axis"], qq))
        Mx[j["child"]] = (_mm(pR, R), tw)
    return ori, axes, idx, Mx["tool1"][1]


def fk_tcp(urdf, q, base=(0.0, 0.0, 0.0)):
    t = chain(urdf, q)[3]                       # URDF 是米, 场景是毫米
    return (t[0] * 1000.0 + base[0], t[1] * 1000.0 + base[1], t[2] * 1000.0 + base[2])


def ik(urdf, target, q0=None, base=(0.0, 0.0, 0.0), iters=60, tol=0.4, step=0.35):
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
            cx = v1[1] * v2[2] - v1[2] * v2[1]
            cy = v1[2] * v2[0] - v1[0] * v2[2]
            cz = v1[0] * v2[1] - v1[1] * v2[0]
            ang = math.atan2(math.sqrt(cx * cx + cy * cy + cz * cz), v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2])
            sgn = 1.0 if (cx * ax[0] + cy * ax[1] + cz * ax[2]) >= 0 else -1.0
            q[idx[k]] = max(-3.05, min(3.05, q[idx[k]] + max(-step, min(step, ang * sgn))))
            ori, axes, idx, tcp = chain(urdf, q)       # 精确重算
            if math.dist(tcp, tgt) < tol_m:
                break
        if math.dist(tcp, tgt) < best:
            best, bestq = math.dist(tcp, tgt), list(q)
    e = math.dist(fk_tcp(urdf, bestq, base), target)
    return bestq, e


def build(plan, urdf, arms, log=None):
    """对每侧规划逐 waypoint 解 IK; 返回 {"ok":True,"sides":[...]}"""
    out = []
    for sd in plan["sides"]:
        side = sd["side"]
        base = (arms[side]["base_mm"][0], arms[side]["base_mm"][1], arms[side]["base_mm"][2])
        q = list(arms[side]["q_rad"])
        kf, emax, eat = [], 0.0, ""
        for st in sd["steps"]:
            for w in st["wps"]:
                q, e = ik(urdf, w["xyz"], q, base)
                if e > 1.5:                      # 卡在局部极小: 换初值再解一遍, 取好的
                    q2, e2 = ik(urdf, w["xyz"], [0.0] * 6, base, iters=90)
                    if e2 < e:
                        q, e = q2, e2
                if e > emax:
                    emax, eat = e, "步%d %s" % (st["i"], w["n"])
                kf.append({"step": st["i"], "wp": w["n"], "grip": w["grip"], "xyz": w["xyz"],
                           "q": [round(v, 5) for v in q], "err": round(e, 1)})
        out.append({"side": side, "kf": kf, "errMax": round(emax, 1), "errAt": eat, "n": len(kf)})
        if log:
            log("IK %s: %d 点, 残差 max %.1fmm @%s" % (side, len(kf), emax, eat))
    return {"ok": True, "sides": out}

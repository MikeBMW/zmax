# -*- coding: utf-8 -*-
"""11D 流形引擎 HTTP 微服务（挂载于 8888 /space/manifold）。

接口组成：
    POST /space/manifold/api/v1/manifold/constraints   配置公差、权重与限速，返回 config_id
    POST /space/manifold/api/v1/manifold/plan          输入起终点，生成安全管道与逐点半径
    POST /space/manifold/api/v1/manifold/correct       输入当前位姿与六维力，计算单拍修正量
    GET  /space/manifold/api/v1/manifold/status        返回引擎状态、能量、注入标志与计数

计算定义：
  · 管道几何由 solve_corridor() 统一实现，场景页 /space/tray/scene/corridor.json 与本服务 /plan 共用：
    六航点折线（approach/pick/lift/over/place/retreat）按 4mm 采样，对模块盒计算 Minkowski 盒面距离，
    对小于 env_mm 包络的采样点执行斥力松弛，直至满足包络约束。
  · radius 为采样点到最近障碍盒面的距离（mm），上限为 env_mm，表示该点可用半径。
  · correct 使用误差 e = target - current、度规 W = diag(1/σxy², 1/σxy², 1/σz²)，
    修正量 Δ = clip(-α·e + admittance(F), ±σ包络, |Δ|≤rate_cap)，
    能量 V = 0.5·eᵀWe + 0.5·(|F|/F_gate)²。
  · 运行时依赖 NumPy 与系统 Python 3，不导入 torch。
"""
from __future__ import annotations

import json
import math
import threading
import time
import uuid

import numpy as np

ENV_MM = 20.0            # 安全包络 (臂/夹具 与 障碍之间)
RATE_CAP_MM = 2.0        # 每拍最大修正量 (与 manifold11d 的 rate_cap 一致)
F_GATE_N = 18.0          # 力栅栏 ±18N
ALPHA = 0.5              # 位置误差增益
ADMITTANCE = 0.05        # 力柔顺: 每 1N 产生 0.05mm 退让
CORRIDOR_TTL_S = 1800.0
MAX_CORRIDORS = 64

_LOCK = threading.RLock()
_CFG: dict = {}
_COR: dict = {}
_LAST: dict = {"delta": None, "pose": None, "force": None, "t": None, "V": None, "warn": None}
_SEQ = {"cfg": 0, "cor": 0, "correct_calls": 0, "plan_calls": 0, "t0": time.time()}


# ----------------------------------------------------------------------------- 场景几何
def _scene():
    import space_tray_scene_page as TS
    return TS.scene_payload()


def _obstacles(exclude_xyz=None):
    """432 个模块 → (盒心 M,3), (盒半尺寸 M,3), ids; 可选排除离 exclude 最近的那一个"""
    d = _scene()
    md = d["module"]
    h = np.array([md["L"] / 2.0, md["W"] / 2.0, md["H"] / 2.0], float)
    mods = (d.get("pan") or {}).get("mods") or []
    C, ids = [], []
    skip = None
    if exclude_xyz is not None and mods:
        skip = min(range(len(mods)), key=lambda i: sum((mods[i]["xyz"][j] - exclude_xyz[j]) ** 2 for j in range(3)))
    for i, m in enumerate(mods):
        if i == skip:
            continue
        C.append(m["xyz"]); ids.append(m.get("id"))
    return (np.asarray(C, float), np.tile(h, (len(C), 1)), ids)


# ----------------------------------------------------------------------------- 管道解算
def solve_corridor(wps, C, Hh, ids, env_mm=ENV_MM, step_mm=RATE_CAP_MM,
                   sample_mm=4.0, dense=False):
    """安全通道统一求解 (场景页 / manifold /plan 共用这一份实现)。

    wps: 航点列表 [{xyz:[x,y,z]}, ...] 或 [[x,y,z], ...]
    C  : (M,3) 障碍盒心; Hh: (M,3) 障碍盒半尺寸; ids: 障碍 id 列表
    做法: 沿航点折线按 sample_mm 采样 → 对附近障碍盒算 Minkowski 盒面距离
          → 距离 < env_mm 的斥力 + 折线平滑松弛 (每拍每点位移 ≤ step_mm)
          → 回读路径/最小间隙/包络是否通过。
    dense=True 时额外返回稀疏前(每拍)轨迹 P / 累积弧长 arc / 逐点最近盒面距离 dmin_all / 筛选后的障碍。
    """
    seg, P = [], []
    for a, b in zip(wps, wps[1:]):
        A = np.asarray(a["xyz"] if isinstance(a, dict) else a, float)
        B = np.asarray(b["xyz"] if isinstance(b, dict) else b, float)
        L = float(np.linalg.norm(B - A))
        n = max(1, int(L / sample_mm))
        for k in range(n):
            P.append(A + (B - A) * (k / n))
    last = wps[-1]
    P.append(np.asarray(last["xyz"] if isinstance(last, dict) else last, float))
    P0 = np.asarray(P, float)

    if len(C):
        lo, hi = P0.min(0) - 200.0, P0.max(0) + 200.0
        keep = np.all((C > lo) & (C < hi), axis=1)
        C, Hh = C[keep], Hh[keep]
        ids = [i for i, k in zip(ids, keep) if k]

    def _d(PP, CC, HH):
        dd = np.abs(PP[:, None, :] - CC[None, :, :]) - HH[None, :, :]
        return np.linalg.norm(np.clip(dd, 0.0, None), axis=2)

    P = P0.copy()
    iters = 0
    if len(C):
        for iters in range(1, 161):
            D = _d(P, C, Hh)
            if not (D < env_mm).any():
                break
            Q = np.clip(P[:, None, :], C[None, :, :] - Hh, C[None, :, :] + Hh)
            V = P[:, None, :] - Q
            nv = np.linalg.norm(V, axis=2, keepdims=True)
            V = np.where(nv > 1e-6, V / np.maximum(nv, 1e-9), np.array([0.0, 0.0, 1.0]))
            w = np.where(D < env_mm, (env_mm - D) / env_mm, 0.0)
            F = (V * w[:, :, None]).sum(1)
            S = np.zeros_like(P)
            S[1:-1] = 0.5 * (P[:-2] + P[2:]) - P[1:-1]
            P = P + np.clip(F * 2.2 + S * 0.12, -step_mm, step_mm)
            P[0], P[-1] = P0[0], P0[-1]

    if len(C):
        D = _d(P, C, Hh)
        pi, oi = np.unravel_index(int(np.argmin(D)), D.shape)
        dmin, minsz = float(D[pi, oi]), oi
        Dn = D.min(0)
        near = [{"id": ids[j], "xyz": [round(float(v), 1) for v in C[j]],
                 "gap_mm": round(float(Dn[j]), 2)} for j in np.argsort(Dn)[:8] if Dn[j] < env_mm * 2.5]
        view = [{"id": ids[j], "xyz": [round(float(v), 1) for v in C[j]],
                 "size": [round(float(v), 1) for v in (Hh[j] * 2.0)],
                 "d_mm": round(float(Dn[j]), 2)} for j in range(len(C))][:400]
    else:
        dmin, minsz, near, view = 1e9, -1, [], []

    length = float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum())
    idx_pts = list(range(0, len(P), 2)) + ([len(P) - 1] if (len(P) - 1) % 2 else [])
    path = [[round(float(v), 1) for v in P[i]] for i in idx_pts]
    seg_l = np.linalg.norm(np.diff(P, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg_l)])
    pd_all = _d(P, C, Hh).min(1) if len(C) else np.full(len(P), 1e9)
    path_d = [None if len(C) == 0 else round(float(pd_all[i]), 2) for i in idx_pts]
    path_s = [round(float(arc[i]), 1) for i in idx_pts]
    path_k = [int(round(arc[i] / step_mm)) for i in idx_pts]
    out = {"path": path, "path_d": path_d, "path_s": path_s, "path_k": path_k,
           "path_n": len(P), "near": near, "view": view,
           "metrics": {"length_mm": round(length, 1),
                       "ticks_2mm": int(np.ceil(length / step_mm)),
                       "min_clearance_mm": round(dmin, 2) if dmin < 1e8 else None,
                       "min_at": [round(float(v), 1) for v in P[int(np.argmin(_d(P, C, Hh).min(1)))]] if len(C) else None,
                       "nearest": ids[minsz] if minsz >= 0 else None,
                       "env_mm": env_mm,
                       "pass": bool((len(C) == 0) or (dmin >= env_mm)),
                       "iters": iters,
                       "moved_mm": round(float(np.linalg.norm(P - P0, axis=1).max()), 2)}}
    if dense:
        out["P"] = P
        out["arc"] = arc
        out["dmin_all"] = pd_all
        out["C"] = C
        out["Hh"] = Hh
        out["ids"] = ids
    return out


def _corridor(p_start, p_goal, up_mm=50.0, env_mm=ENV_MM, sample_mm=4.0):
    """6 航点 + 斥力松弛 → (path(N,3), radius(N,), arc(N,), metrics, (C,H,ids))。"""
    s, g = np.asarray(p_start, float), np.asarray(p_goal, float)
    up = np.array([0.0, 0.0, float(up_mm)])
    wps = [s + up, s, s + up, g + up, g, g + up]
    C, H, ids = _obstacles(exclude_xyz=s)
    r = solve_corridor(wps, C, H, ids, env_mm=env_mm, step_mm=RATE_CAP_MM,
                       sample_mm=sample_mm, dense=True)
    P = r["P"]
    dmin = r["dmin_all"]
    radius = np.minimum(dmin, env_mm)
    arc = r["arc"]
    m = r["metrics"]
    metrics = {"length_mm": round(float(arc[-1]), 2), "n_points": int(len(P)),
               "min_clearance_mm": m["min_clearance_mm"], "min_at": m["min_at"],
               "nearest": m["nearest"], "env_mm": m["env_mm"], "pass": m["pass"],
               "iters": m["iters"], "moved_mm": m["moved_mm"]}
    return P, radius, arc, metrics, (r["C"], r["Hh"], r["ids"])

def _fixed_corridor(P_in, env_mm=ENV_MM):
    """实际规划轨迹固定中心线 → 安全通道 (不松弛/不改道, 只测包络余量)。

    P_in: N×3 实际即将执行的 TCP 轨迹点; 中心线保持原样, radius 取该点到最近
    模块盒面的真实距离 (封顶 env_mm)。用于动作前预览「即将发生的真实轨迹」。
    """
    P = np.asarray(P_in, float)
    if P.ndim != 2 or P.shape[1] != 3 or len(P) < 2:
        raise ValueError("waypoints 至少需要 2 个 [x,y,z] 点")
    if not np.all(np.isfinite(P)):
        raise ValueError("waypoints 含非有限值")
    keep = [0]
    for i in range(1, len(P)):
        if float(np.linalg.norm(P[i] - P[keep[-1]])) > 1e-3:
            keep.append(i)
    if keep[-1] != len(P) - 1:
        keep.append(len(P) - 1)
    P = P[keep]
    if len(P) > 4000:
        idx = np.linspace(0, len(P) - 1, 4000).round().astype(int)
        P = P[idx]
    C, H, ids = _obstacles(exclude_xyz=P[0])
    if len(C):
        lo, hi = P.min(0) - float(env_mm) - 200.0, P.max(0) + float(env_mm) + 200.0
        kc = np.all((C > lo) & (C < hi), axis=1)
        C, H = C[kc], H[kc]
        ids = [i for i, k in zip(ids, kc) if k]
    if len(C):
        dd = np.abs(P[:, None, :] - C[None, :, :]) - H[None, :, :]
        D = np.linalg.norm(np.clip(dd, 0.0, None), axis=2)
        dmin_all = D.min(1)
        pi, oi = np.unravel_index(int(np.argmin(D)), D.shape)
        dmin = float(D[pi, oi])
        nearest = ids[oi] if ids else None
        min_at = [round(float(v), 1) for v in P[pi]]
        radius = np.minimum(dmin_all, float(env_mm))
        Dn = D.min(0)
        near = [{"id": ids[j], "xyz": [round(float(v), 1) for v in C[j]],
                 "gap_mm": round(float(Dn[j]), 2)}
                for j in np.argsort(Dn)[:8] if Dn[j] < float(env_mm) * 2.5]
    else:
        dmin, nearest, min_at = 1e9, None, None
        radius = np.full(len(P), float(env_mm))
        near = []
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    metrics = {
        "length_mm": round(float(arc[-1]), 2),
        "n_points": int(len(P)),
        "min_clearance_mm": round(dmin, 2) if dmin < 1e8 else None,
        "min_at": min_at,
        "nearest": nearest,
        "env_mm": env_mm,
        "pass": bool((len(C) == 0) or (dmin >= env_mm)),
        "iters": 0,
        "moved_mm": 0.0,
        "fixed_centerline": True,
    }
    return P, radius, arc, metrics, (C, H, ids)


def _dense(P, arc, sample=4.0):
    """把折线按弧长重采样成等距点 (给 correct 找最近点用)"""
    L = float(arc[-1])
    n = max(2, int(L / sample))
    s = np.linspace(0.0, L, n)
    out = np.zeros((n, 3))
    j = 0
    for i, si in enumerate(s):
        while j < len(arc) - 2 and arc[j + 1] < si:
            j += 1
        span = max(1e-9, arc[j + 1] - arc[j])
        f = (si - arc[j]) / span
        out[i] = P[j] + (P[j + 1] - P[j]) * f
    return out, s


# ----------------------------------------------------------------------------- API
def _now() -> float:
    return time.time()


def _gc():
    now = _now()
    for k in [k for k, v in _COR.items() if now - v["t"] > CORRIDOR_TTL_S]:
        _COR.pop(k, None)
    while len(_COR) > MAX_CORRIDORS:
        _COR.pop(min(_COR, key=lambda k: _COR[k]["t"]), None)


def post_constraints(body: dict) -> tuple[int, dict]:
    sig_r = float(body.get("sigma_radial", 0.3) or 0.3)
    sig_a = float(body.get("sigma_axial", 6.0) or 6.0)
    cw = float(body.get("cost_weight", 1.0) or 1.0)
    vmax = float(body.get("max_velocity", 300.0) or 300.0)
    if not (0.01 <= sig_r <= 50 and 0.01 <= sig_a <= 50):
        return 400, {"status": "error", "detail": "sigma 必须在 0.01~50mm"}
    if not (1 <= vmax <= 2000):
        return 400, {"status": "error", "detail": "max_velocity 必须在 1~2000mm/s"}
    with _LOCK:
        _SEQ["cfg"] += 1
        cid = "cfg_%03d" % _SEQ["cfg"]
        _CFG[cid] = {"config_id": cid, "task_id": body.get("task_id") or "TASK-DEFAULT",
                     "sigma_radial": sig_r, "sigma_axial": sig_a, "cost_weight": cw,
                     "max_velocity": vmax, "created": _now()}
    return 200, {"status": "success", "config_id": cid,
                 "echo": {k: _CFG[cid][k] for k in ("task_id", "sigma_radial", "sigma_axial", "cost_weight", "max_velocity")}}


def _pose_xyz(p) -> list:
    if not isinstance(p, dict):
        raise ValueError("pose 必须是 {x,y,z,...}")
    return [float(p.get("x", 0.0)), float(p.get("y", 0.0)), float(p.get("z", 0.0))]


def post_plan(body: dict) -> tuple[int, dict]:
    cid = body.get("config_id")
    cfg = _CFG.get(cid)
    wp_in = body.get("waypoints") or body.get("trajectory")
    if not cfg:
        if wp_in:
            cfg = {"config_id": cid or "cfg_default", "task_id": body.get("task_id") or "TASK-DEFAULT",
                   "sigma_radial": 0.3, "sigma_axial": 6.0, "cost_weight": 1.0, "max_velocity": 300.0}
            cid = cfg["config_id"]
        else:
            return 400, {"status": "error", "detail": "Config not found: %s" % cid}
    P_in = None
    if wp_in:
        if not isinstance(wp_in, list) or len(wp_in) < 2:
            return 400, {"status": "error", "detail": "waypoints 必须是至少 2 个点的数组"}
        try:
            if all(isinstance(w, dict) for w in wp_in):
                P_in = np.asarray([_pose_xyz(w) for w in wp_in], float)
            else:
                P_in = np.asarray([[float(w[0]), float(w[1]), float(w[2])] for w in wp_in], float)
        except Exception as e:                                  # noqa: BLE001
            return 400, {"status": "error", "detail": "waypoints 解析失败: %s" % e}
    try:
        if P_in is not None:
            s = _pose_xyz(body.get("start_pose")) if body.get("start_pose") else P_in[0].tolist()
            g = _pose_xyz(body.get("goal_pose")) if body.get("goal_pose") else P_in[-1].tolist()
        else:
            s = _pose_xyz(body.get("start_pose"))
            g = _pose_xyz(body.get("goal_pose"))
    except ValueError as e:
        return 400, {"status": "error", "detail": str(e)}
    env = float(body.get("env_mm") or ENV_MM)
    up = float(body.get("up_mm") or 50.0)
    if not (0.5 <= env <= 200.0):
        return 400, {"status": "error", "detail": "env_mm 必须在 0.5~200mm"}
    if not (0.0 <= up <= 500.0):
        return 400, {"status": "error", "detail": "up_mm 必须在 0~500mm"}
    t0 = time.time()
    if P_in is not None:
        P, radius, arc, metrics, (C, H, ids) = _fixed_corridor(P_in, env_mm=env)
    else:
        P, radius, arc, metrics, (C, H, ids) = _corridor(s, g, up_mm=up, env_mm=env)
    dt_ms = (time.time() - t0) * 1000.0
    with _LOCK:
        _gc()
        _SEQ["cor"] += 1
        cor = "cor_%s" % uuid.uuid4().hex[:8]
        _COR[cor] = {"corridor_id": cor, "config_id": cid, "t": _now(),
                     "start": s, "goal": g, "P": P, "radius": radius, "arc": arc,
                     "metrics": metrics, "env_mm": env,
                     "current_index": 0, "calls": 0}
        dense, ds = _dense(P, arc, 4.0)
        _COR[cor]["dense"] = dense
        _COR[cor]["dense_s"] = ds
        _SEQ["plan_calls"] += 1
        traj = []
        for i in range(0, len(P), 1):
            traj.append({"x": round(float(P[i][0]), 2), "y": round(float(P[i][1]), 2),
                         "z": round(float(P[i][2]), 2), "s": round(float(arc[i]), 2),
                         "radius": round(float(radius[i]), 2)})
            if len(traj) >= 4000:
                break
    dur = metrics["length_mm"] / max(1e-6, cfg["max_velocity"])
    return 200, {"corridor_id": cor, "status": "valid" if metrics["pass"] else "tight",
                 "config_id": cid,
                 "trajectory": traj,
                 "metrics": metrics,
                 "duration_s": round(dur, 3),
                 "rate_cap_mm": RATE_CAP_MM,
                 "solve_ms": round(dt_ms, 1),
                 "how": {
                     "waypoints": ("实际规划轨迹固定中心线 (%d 点)" % len(P)) if P_in is not None
                                  else ["start+up", "start(pick)", "start+up(lift)", "goal+up(over)", "goal(place)", "goal+up(retreat)"],
                     "solver": ("实际轨迹固定中心线 → 432 模块盒 Minkowski 盒面距离 (不松弛/不改道), 包络 %.0fmm" % env)
                               if P_in is not None else
                               ("每 4mm 采样 → 432 模块盒 Minkowski 盒面距离 → 斥力+平滑松弛, 包络 %.0fmm" % env),
                     "radius": "该点到最近盒面的真实距离, 封顶 %.0fmm" % env,
                     "fixed_centerline": bool(P_in is not None),
                 }}


def post_correct(body: dict) -> tuple[int, dict]:
    cor_id = body.get("corridor_id")
    c = _COR.get(cor_id)
    if not c:
        return 404, {"status": "error", "detail": "Corridor not found: %s" % cor_id}
    if _now() - c["t"] > CORRIDOR_TTL_S:
        with _LOCK:
            _COR.pop(cor_id, None)
        return 404, {"status": "error", "detail": "Corridor expired (>%.0fs): %s" % (CORRIDOR_TTL_S, cor_id)}
    cfg = _CFG.get(c["config_id"]) or {"sigma_radial": 0.3, "sigma_axial": 6.0,
                                       "cost_weight": 1.0, "max_velocity": 300.0}
    try:
        p = np.asarray(_pose_xyz(body.get("current_pose")), float)
    except ValueError as e:
        return 400, {"status": "error", "detail": str(e)}
    ft = body.get("force_torque") or [0, 0, 0, 0, 0, 0]
    try:
        F = np.asarray([float(x) for x in ft] + [0.0] * (6 - len(ft)), float)[:6]
    except Exception:                                          # noqa: BLE001
        return 400, {"status": "error", "detail": "force_torque 必须是 6 个数字"}

    dense, ds = c["dense"], c["dense_s"]
    # 1) 参考点 = 沿弧长**单调**推进的最近点 (只在前方窗口里找)
    #    这条管道在"下插→抬起"处自相靠近(两段 z 都 ~70), 全局最近点会来回跳,
    #    实测会两拍之间在两个分支间翻烧饼 ⇒ 必须按轨迹进度单调前进。
    with _LOCK:
        if body.get("reset_cursor"):
            c["cursor"] = 0
        cur = int(c.get("cursor") or 0)
        # 执行链可选传 cursor_s_mm (上位规划器知道自己走到弧长哪了): 在 hint ±10 采样点窗口内
        # 选离当前位姿最近点, 避免"跳拍跨过折返"被局部极小卡在旧分支, 也避免大窗口跳到终点分支。
        hint_s = body.get("cursor_s_mm")
        i0 = None
        if hint_s is not None:
            try:
                hs = float(hint_s)
                hs = max(0.0, min(float(ds[-1]), hs))
                j0 = int(np.searchsorted(ds, hs))
                j0 = max(0, min(len(dense) - 1, j0))
                lo = max(0, j0 - 10); hi = min(len(dense), j0 + 11)
                if hi > lo:
                    dd = np.linalg.norm(dense[lo:hi] - p, axis=1)
                    i0 = lo + int(np.argmin(dd))
            except Exception:                                  # noqa: BLE001
                i0 = None
        if i0 is None:
            # 从当前游标只向前扫, 遇到第一个局部最近点就停:
            # 六航点路径在"下插→抬起"处同一 XY 折返, 两支上的点位置重合;
            # 用大窗口全局 argmin 会跳到折返另一支(实测读到终点/回到起点), 局部极小则跟着进度走。
            prev = float("inf")
            i0 = cur
            for k in range(cur, min(len(dense), cur + 61)):
                d = float(np.linalg.norm(dense[k] - p))
                if k > cur and d > prev:
                    break
                prev = d
                i0 = k
        c["cursor"] = i0
    # 预瞄距离默认 0：/correct 将当前位置收敛到管道参考点，沿管道推进由轨迹生成器执行。
    # 预瞄 12mm 时稳态误差保持 12mm。
    look = max(0.0, min(30.0, float(body.get("lookahead_mm") or 0.0)))
    s_t = min(ds[-1], ds[i0] + look)
    j = int(np.searchsorted(ds, s_t))
    j = max(0, min(len(dense) - 1, j))
    target = dense[j]

    # 2) 误差 + 度规
    e = target - p
    sr, sa = float(cfg["sigma_radial"]), float(cfg["sigma_axial"])
    W = np.array([1.0 / (sr * sr), 1.0 / (sr * sr), 1.0 / (sa * sa)], float)

    # 3) 修正律 (两条, body.law 选)
    #    law="natural_gradient"（默认）：V=½‖e‖²，度规 g=diag(1/σ²)，
    #       δ = −g⁻¹∇V ∝ g⁻¹e，按最大增益归一后最敏感轴满步，其余轴按 (σ_min/σ_i)² 衰减；
    #       σr=0.3mm、σa=6mm 时轴向步长占比为 0.25%。
    #    law="proportional"：δ = α·e，各向同性，适用于插装类动作。
    law = str(body.get("law") or "natural_gradient").lower()
    if law in ("natural_gradient", "natural", "metric"):
        law = "natural_gradient"
        d = e * (W / float(W.max()))
    elif law in ("proportional", "prop", "iso"):
        law = "proportional"
        d = ALPHA * e
    else:
        return 400, {"status": "error", "detail": "law 只支持 natural_gradient | proportional"}
    # 力柔顺: 接触力反推 (XY 退让, Z 不推以免往上跑)
    d_force = np.array([-ADMITTANCE * F[0], -ADMITTANCE * F[1], 0.0], float)
    d = d + d_force
    # 4) 步长只受 rate_cap 约束 (σ 是**容差**不是步长: 拿 σ 当步长会让 5mm 偏差要 17 拍才收,
    #    实测结果; 正确判定 = 位置落进 σ 盒, 每拍最多走 rate_cap)
    n = float(np.linalg.norm(d))
    if n > RATE_CAP_MM:
        d = d * (RATE_CAP_MM / n)

    # 5) 能量 V
    V_pos = 0.5 * float(np.sum(W * e * e))
    fmag = float(np.linalg.norm(F[:3]))
    V = V_pos + 0.5 * (fmag / F_GATE_N) ** 2

    # 6) 判定
    warn = []
    clearance = float(c["radius"][min(len(c["radius"]) - 1, int(np.searchsorted(c["arc"], ds[i0])))])
    if clearance < c["env_mm"]:
        warn.append("near_obstacle")
    if fmag > F_GATE_N:
        warn.append("force_over_gate")
    if abs(e[0]) > sr or abs(e[1]) > sr or abs(e[2]) > sa:
        warn.append("out_of_tolerance")
    if float(np.linalg.norm(e)) < 0.5:
        warn.append("converged")
    injected = (fmag <= F_GATE_N) and (float(np.linalg.norm(d)) > 0.01)

    with _LOCK:
        c["calls"] += 1
        c["current_index"] = j
        _SEQ["correct_calls"] += 1
        _LAST.update({"delta": d.tolist(), "pose": p.tolist(), "force": F.tolist(),
                      "t": _now(), "V": V, "warn": warn})

    return 200, {
        "delta_x": round(float(d[0]), 4), "delta_y": round(float(d[1]), 4), "delta_z": round(float(d[2]), 4),
        "is_injected": bool(injected),
        "warning": ",".join(warn) if warn else "ok",
        "index": j, "s_mm": round(float(ds[j]), 2),
        "target": [round(float(v), 2) for v in target],
        "error_mm": [round(float(v), 3) for v in e],
        "error_norm_mm": round(float(np.linalg.norm(e)), 3),
        "V": round(V, 5), "V_pos": round(V_pos, 5), "force_n": round(fmag, 2),
        "law": law,
        "gains_1_over_sigma2": [round(float(v), 3) for v in W],
        "gain_norm": [round(float(v), 5) for v in (W / float(W.max()))],
        "V_euclid": round(0.5 * float(np.dot(e, e)), 4),
        "clearance_mm": round(clearance, 2),
    }


def get_status() -> tuple[int, dict]:
    with _LOCK:
        _gc()
        cors = [{"corridor_id": k, "config_id": v["config_id"], "age_s": round(_now() - v["t"], 1),
                 "calls": v["calls"], "current_index": v["current_index"],
                 "length_mm": v["metrics"]["length_mm"], "min_clearance_mm": v["metrics"]["min_clearance_mm"],
                 "pass": v["metrics"]["pass"]} for k, v in sorted(_COR.items(), key=lambda kv: -kv[1]["t"])[:12]]
        cfgs = [{k: v[k] for k in ("config_id", "task_id", "sigma_radial", "sigma_axial", "cost_weight", "max_velocity")}
                for v in _CFG.values()][-8:]
        out = {
            "status": "success",
            "layer": "safety_corridor_only",
            "layer_note": "本服务 11D 轴向/径向(σr=0.3mm,σa=6mm)约束只用于安全通道/避障纠偏, 不用于落槽精度; 落槽走独立精准层 SE(3)+yaw",
            "precision_layer": {
                "endpoint": "/space/skill/precision",
                "page": "/space/skill",
                "model": "SE3_xyzyaw",
                "gate": {"xy_mm": 0.8, "z_mm": 0.4, "yaw_deg": 0.5},
                "rate_cap": {"xy_mm": 0.3, "z_mm": 0.3, "yaw_deg": 0.5},
                "soft_repulsion": False,
                "hard_veto_mm": 0.5,
                "ik_page": "/space/plan/ik",
            },
            "engine": {"name": "11D manifold engine (HTTP · safety corridor layer)", "unit": "mm/N",
                       "env_mm": ENV_MM, "rate_cap_mm": RATE_CAP_MM, "force_gate_n": F_GATE_N,
                       "alpha": ALPHA, "admittance_mm_per_n": ADMITTANCE,
                       "uptime_s": round(_now() - _SEQ["t0"], 1)},
            "counters": {k: _SEQ[k] for k in ("plan_calls", "correct_calls", "cfg", "cor")},
            "last_correct": None if _LAST["t"] is None else {
                "age_s": round(_now() - _LAST["t"], 3),
                "delta": [round(float(v), 4) for v in _LAST["delta"]],
                "V": round(float(_LAST["V"]), 5),
                "force":[round(float(v), 2) for v in _LAST["force"][:3]],
                "pose": [round(float(v), 2) for v in _LAST["pose"]],
                "warning": _LAST["warn"],
            },
            "corridors": cors, "configs": cfgs,
            "api": ["POST /space/manifold/api/v1/manifold/constraints",
                    "POST /space/manifold/api/v1/manifold/plan",
                    "POST /space/manifold/api/v1/manifold/correct",
                    "POST /space/manifold/api/v1/manifold/frenet/project",
                    "POST /space/manifold/api/v1/manifold/frenet/to_pose",
                    "GET  /space/manifold/api/v1/manifold/status"],
        }
    return 200, out



def _frenet_ref(body: dict):
    """Bishop 标架参考曲线: 优先 corridor_id, 否则 waypoints."""
    from lerobot.manifold.corridor_frenet import CorridorFrame
    cid = body.get("corridor_id")
    P = None
    if cid and cid in _COR:
        P = _COR[cid].get("P")
    if P is None:
        wp = body.get("waypoints") or body.get("trajectory")
        if isinstance(wp, list) and len(wp) >= 2:
            try:
                if all(isinstance(w, dict) for w in wp):
                    P = np.asarray([_pose_xyz(w) for w in wp], float)
                else:
                    P = np.asarray([[float(w[0]), float(w[1]), float(w[2])] for w in wp], float)
            except Exception as e:                              # noqa: BLE001
                raise ValueError("waypoints 解析失败: %s" % e)
    if P is None or len(P) < 2:
        raise ValueError("需要 corridor_id 或至少 2 个 waypoints 作为安全管道参考线")
    step = float(body.get("step_mm") or 4.0)
    return CorridorFrame(P, step=step)


def post_frenet_project(body: dict) -> tuple[int, dict]:
    """Bishop 标架: 世界位姿 → (s, d_T, d_N, d_B, ω)。"""
    try:
        from lerobot.manifold.corridor_frenet import rpy_to_R
        cf = _frenet_ref(body)
        pose = body.get("pose") if isinstance(body.get("pose"), dict) else {}
        pos_in = body.get("pos") or body.get("position") or body.get("current_pose") or pose
        if isinstance(pos_in, dict):
            pos = np.asarray(_pose_xyz(pos_in), float)
        elif isinstance(pos_in, (list, tuple)) and len(pos_in) >= 3:
            pos = np.asarray([float(pos_in[0]), float(pos_in[1]), float(pos_in[2])], float)
        else:
            raise ValueError("需要 pose/pos/current_pose")
        R_in = body.get("R") or body.get("rot") or body.get("orientation") or pose.get("R") or pose.get("rot")
        R = None
        if R_in is not None:
            R = np.asarray(R_in, float).reshape(3, 3)
        else:
            rpy = body.get("rpy") or pose.get("rpy")
            if rpy is not None and len(rpy) >= 3:
                R = rpy_to_R(float(rpy[0]), float(rpy[1]), float(rpy[2]))
        q = cf.project(pos, R, s_hint=body.get("s_hint"), window=body.get("window_mm"))
    except Exception as e:                                      # noqa: BLE001
        return 400, {"ok": False, "status": "error", "stage": "frenet/project", "detail": str(e)}
    return 200, {"ok": True, "status": "success", "stage": "frenet/project", "frame": "bishop",
                 "L": round(cf.L, 3), "s": round(q["s"], 3),
                 "d_T": round(q["d_T"], 4), "d_N": round(q["d_N"], 4), "d_B": round(q["d_B"], 4),
                 "omega": [round(float(x), 6) for x in q["omega"]],
                 "p_ref": [round(float(x), 3) for x in q["p_ref"]],
                 "R_ref": [[round(float(x), 6) for x in row] for row in q["R_ref"]]}


def post_frenet_to_pose(body: dict) -> tuple[int, dict]:
    """Bishop 标架: (s, d_T, d_N, d_B, ω) → 世界位姿。"""
    try:
        cf = _frenet_ref(body)
        if body.get("s") is None:
            raise ValueError("需要 s")
        omega = body.get("omega")
        if omega is not None:
            omega = np.asarray(omega, float).reshape(3)
        pos, R = cf.to_pose(float(body["s"]), float(body.get("d_T") or 0.0),
                            float(body.get("d_N") or 0.0), float(body.get("d_B") or 0.0), omega=omega)
    except Exception as e:                                      # noqa: BLE001
        return 400, {"ok": False, "status": "error", "stage": "frenet/to_pose", "detail": str(e)}
    return 200, {"ok": True, "status": "success", "stage": "frenet/to_pose", "frame": "bishop",
                 "L": round(cf.L, 3), "pos": [round(float(x), 3) for x in pos],
                 "R": [[round(float(x), 6) for x in row] for row in R]}

def dispatch(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    """space_server 转发入口: path 已去掉 /space/manifold 前缀"""
    p = path.rstrip("/") or "/"
    body = body or {}
    if p.endswith("/constraints") and method == "POST":
        return post_constraints(body)
    if p.endswith("/plan") and method == "POST":
        return post_plan(body)
    if p.endswith("/correct") and method == "POST":
        return post_correct(body)
    if p.endswith("/frenet/project") and method == "POST":
        return post_frenet_project(body)
    if p.endswith("/frenet/to_pose") and method == "POST":
        return post_frenet_to_pose(body)
    if p.endswith("/status") and method == "GET":
        return get_status()
    if "/debug/state" in p and method == "GET":
        q = {}
        if "?" in p:
            from urllib.parse import parse_qs
            q = parse_qs(p.split("?", 1)[1])
        return debug_state(int((q.get("i", ["1184"])[0]) or 1184), (q.get("side", ["R"])[0] or "R").upper())
    if p.endswith("/corridors") and method == "GET":
        with _LOCK:
            _gc()
            return 200, {"status": "success", "n": len(_COR), "corridors": [
                {"corridor_id": k, "length_mm": v["metrics"]["length_mm"],
                 "min_clearance_mm": v["metrics"]["min_clearance_mm"],
                 "pass": v["metrics"]["pass"], "age_s": round(_now() - v["t"], 1)} for k, v in _COR.items()]}
    return 404, {"status": "error", "detail": "no such endpoint: %s %s" % (method, p),
                 "api": ["POST .../constraints", "POST .../plan", "POST .../correct", "GET .../status"]}


# ----------------------------------------------------------------------------- 页面
PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>流形引擎 · 安全管道(安全层)与每拍纠偏</title>
<style>
body{margin:0;background:#0a0e13;color:#dbe4ee;font:13px/1.6 "Noto Sans CJK SC",system-ui,sans-serif}
#w{max-width:1180px;margin:0 auto;padding:18px}
h1{font-size:17px;margin:0 0 4px}h1 b{color:#22d3ee}
.sub{color:#7c8fa3;font-size:12px;margin-bottom:14px}
.card{background:#10161f;border:1px solid #1d2836;border-radius:9px;padding:12px 14px;margin-bottom:11px}
.card h2{font-size:12.5px;margin:0 0 8px;color:#b9c7d6;display:flex;align-items:center;gap:8px}
.m{font:11.5px ui-monospace,monospace;color:#8fa2b5}
button{background:#12303a;border:1px solid #1d6b7f;color:#a5f3fc;border-radius:6px;padding:3px 11px;cursor:pointer;font-size:12px}
button:hover{background:#16404e}
pre{background:#0b1118;border:1px solid #1a2432;border-radius:7px;padding:9px;overflow:auto;max-height:340px;
 font:11.5px/1.5 ui-monospace,monospace;color:#c7d4e2;margin:8px 0 0}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
input{background:#0b1118;border:1px solid #24344a;color:#dbe4ee;border-radius:5px;padding:2px 6px;
 font:11.5px ui-monospace,monospace;width:76px}
.lbl{color:#63748a;font-size:11px}
table{border-collapse:collapse;width:100%;font-size:11.5px}
td,th{border-bottom:1px solid #17212d;padding:3px 6px;text-align:left;color:#c7d4e2}
th{color:#6b7c8f;font-weight:500}
a{color:#22d3ee;text-decoration:none}
.mf-wrap{display:flex;gap:12px;flex-wrap:wrap}
.mf-left{flex:1 1 640px;min-width:320px}
.mf-right{flex:0 1 380px;min-width:300px}
#mf3d{width:100%;height:470px;display:block;background:#070d13;border:1px solid #1a2a3a;border-radius:8px}
#mEll{width:100%;height:196px;display:block;background:#070d13;border:1px solid #1a2a3a;border-radius:8px;margin-top:8px}
#mMetric{width:100%;height:138px;display:block;background:#070d13;border:1px solid #1a2a3a;border-radius:8px;margin-top:8px}
.mf-tools{display:flex;align-items:center;gap:8px;margin:6px 0}
.mf-tools input[type=range]{flex:1;width:auto}
#mfInfo{font:11px/1.65 ui-monospace,monospace;color:#8fa2b5;margin-top:6px}
#m11{font:11px/1.45 ui-monospace,monospace;width:100%;border-collapse:collapse}
#m11 td{padding:2px 3px;border-bottom:1px solid #152131;color:#c7d4e2}
#m11 .dim{color:#8fa2b5;width:23%}
#m11 .val{width:20%;text-align:right;color:#e2e8f0}
#m11 .bar{width:27%}
#m11 .bar i{display:block;height:6px;border-radius:3px;background:#22d3ee}
#m11 .pv{color:#64748b;font-size:10px}
.mf-legend{font:10.5px/1.6 ui-monospace,monospace;color:#6b7c8f;margin-top:6px}
.mf-legend b{color:#a5f3fc;font-weight:500}
.sl-wrap{display:flex;gap:12px;flex-wrap:wrap}
.sl-left{flex:1 1 520px;min-width:300px}
.sl-right{flex:1 1 460px;min-width:300px}
#cySlice{width:100%;height:360px;display:block;background:#070d13;border:1px solid #1a2a3a;border-radius:8px}
#pc11{width:100%;height:360px;display:block;background:#070d13;border:1px solid #1a2a3a;border-radius:8px}
.sl-tools{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0;font:11px ui-monospace,monospace;color:#8fa2b5}
.sl-tools select{background:#0b1118;border:1px solid #24344a;color:#a5f3fc;border-radius:5px;padding:2px 6px;font:11px ui-monospace,monospace}
#slInfo{font:11px/1.6 ui-monospace,monospace;color:#8fa2b5;margin-top:6px}
.ell-wrap{display:grid;grid-template-columns:minmax(320px,1fr) minmax(420px,1.15fr);gap:14px}
.ell-steps{font-size:12px;line-height:1.75;color:#c7d4e2}
.ell-step{border:1px solid #1a2a3a;border-radius:7px;padding:7px 9px;margin-bottom:7px;background:#0a1420}
.ell-step b{color:#7dd3fc}
.ell-figs{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.ell-figs canvas{width:100%;height:200px;background:#070d13;border:1px solid #1a2a3a;border-radius:8px;display:block}
#ellWhyLevel{grid-column:1 / -1;height:170px}
#navCard ol{margin:4px 0 4px 18px;padding:0;font-size:12px;line-height:1.9;color:#c7d4e2}
#navCard a{color:#7dd3fc}
</style></head><body><div id="w">
<h1>流形引擎 · <b>安全管道（安全层）+ 每拍纠偏</b></h1>
<div class="sub">功能：安全通道规划与 0.1 秒周期纠偏；输出 3 项毫米级修正量（Δx、Δy、Δz）。单位 mm / N · 包络 20mm · 单拍修正上限 2mm · 力栅栏 18N</div>
<div class="card" id="navCard" style="border-color:#334155"><h2>整体方案 · 阅读顺序 <span class="m">先看几何，再看切面，再看因果，最后看接口</span></h2>
<ol>
<li><a href="#layers">层级定位</a>：本服务只做安全通道与每拍纠偏；落槽精度归独立 skill 层。</li>
<li><a href="#mfCard">几何主体</a>：真实安全管道（solve_corridor，20mm 包络）+ 11 维状态 + 3 维物理容差椭球。</li>
<li><a href="#ellCard">椭球推导</a>：度规 g → 单位球 ||Δ||²_g≤1 → 轴对齐椭球；推导、二维/三维图与等势面。</li>
<li><a href="#sliceCard">高维整体</a>：任选二维切面 + 11 轴平行坐标；整条 11D 状态向量可逐点跟随。</li>
<li><a href="#causalBox">因果关系</a>：t/step → xyz → 距离/力/势/cost → 纠偏 δ；σ 只定度规与容差。</li>
<li><a href="#what">服务手册</a>：能力清单、调用步骤、每拍公式、参数与返回字段。</li>
</ol>
<div class="m">设计主线：11 维状态 → 对角度规 g → 单位球（椭球）→ 等势面/二维切面 → 平行坐标 → 因果关系 → 真实接口。所有图上数字均来自真实接口，不虚构高维曲面。</div></div>
<div class="card" id="layers" style="border-color:#2563eb55"><h2>层级分工（2026-12-16 更新）<span class="m">安全 vs 精准已解耦</span></h2>
<div style="font-size:12px;line-height:1.8;color:#c7d4e2">
<p style="margin:0 0 4px"><b>本服务（/space/manifold）仅执行安全通道层</b>：执行 approach / over / retreat 的避障规划（<code>solve_corridor</code>）与安全纠偏。这里的 <b>σr=0.3mm / σa=6mm 轴向、径向权重只服务于安全通道跟踪</b>，不能用它来判断或控制最终落槽精度。</p>
<p style="margin:0 0 4px"><b>落槽精准放置层已独立</b>：<code>SE(3)+yaw</code>，公差 xy ±0.8mm / z ±0.4mm / yaw ±0.5°，限速 0.3mm/拍、yaw 0.5°/拍，<b>目标附近禁用软斥力</b>，只留硬 veto（&lt;0.5mm 或 &gt;5N）。</p>
<p style="margin:0">入口：<a href="/space/plan/precision?simulate=1" target="_blank">/space/plan/precision</a> · <a href="/space/plan" target="_blank">/space/plan</a> · IK 服务页 <a href="/space/plan/ik" target="_blank">/space/plan/ik</a> · 场景页 <a href="/space/tray/scene" target="_blank">/space/tray/scene</a>。本服务算法与 <code>solve_corridor()</code> 的 11D 安全通道保持零改动。</p>
</div></div>

<div class="card" id="mfCard" style="border-color:#22d3ee55">
<h2>流形几何主体 · 安全管道 + 11D 结构 <span class="m">真数据：solve_corridor() + Unified Manifold Scene Contract + debug/state</span></h2>
<div class="mf-wrap">
  <div class="mf-left">
    <canvas id="mf3d"></canvas>
    <div class="mf-tools">
      <span class="m">沿管道选点</span>
      <input id="mfRange" type="range" min="0" max="0" value="0">
      <span class="m" id="mfPt">—</span>
    </div>
    <div class="mf-legend"><b>青色管体</b>=安全管道（solve_corridor，包络 20mm，按真实净空绘制） · <b>蓝色盒</b>=管道附近模块障碍盒 · <b>黄框</b>=终点方盘（tray，按 /scene 真实 rect） · <b>绿框</b>=起点料盘（pan） · <b>粉虚线</b>=落槽位（slot） · <b>白点</b>=当前选点 · 拖滑块：管道位置 + 右侧 11D 状态同步更新</div>
    <div id="mfInfo">加载真实场景契约与安全管道…</div>
  </div>
  <div class="mf-right">
    <div class="m" style="margin-bottom:4px">① 3 维物理子流形：各向异性容差椭球（不是 11 维同尺度球）</div>
    <canvas id="mEll"></canvas>
    <div class="m" style="margin:8px 0 4px">② 11 维对角度规 g = diag(1/σ²…)：只有 x/y/z 有物理权重</div>
    <canvas id="mMetric"></canvas>
    <div class="m" style="margin:8px 0 4px">③ 当前点 11 维状态（值 · 权重 · provenance）</div>
    <table id="m11"><tbody id="m11body"></tbody></table>
  </div>
</div>
</div>

<div class="card" id="ellCard" style="border-color:#34d39955">
<h2>度规单位球与椭球几何 <span class="m">从 11 维度规 g 推导容差椭球；图按真实 σr=0.3mm / σa=6mm 与真实度规绘制</span></h2>
<div class="ell-wrap">
  <div class="ell-steps">
    <div class="ell-step"><b>① 状态向量</b>　11 维状态 <code>s = [x, y, z, t, fx, fy, fz, σr, σa, confidence, cost]</code>；相对参考点取偏差 <code>Δ = s − s_ref</code>。</div>
    <div class="ell-step"><b>② 度规定义长度</b>　本页度规是对角阵<br><code>g = diag(1/σr², 1/σr², 1/σa², 1, …, 1)</code><br>长度平方定义为 <code>||Δ||²_g = Δᵀ g Δ = Σ g_i Δ_i²</code>。σr=0.3mm、σa=6mm，所以前三维权重是 11.111、11.111、0.0278，其余维权重 1.0。</div>
    <div class="ell-step"><b>③ “单位球”取 ||Δ||²_g ≤ 1</b>　展开：<br><code>(Δx/σr)² + (Δy/σr)² + (Δz/σa)² + Δt² + Δfx² + Δfy² + Δfz² + … ≤ 1</code></div>
    <div class="ell-step"><b>④ 代入真实 σ</b>　前三项就是<br><code>(Δx/0.3)² + (Δy/0.3)² + (Δz/6)² ≤ 1</code><br>这是轴对齐椭球方程：半轴 <code>a_i = 1/√g_i = σ_i</code>，即 X=0.3mm、Y=0.3mm、Z=6mm，沿 Z 拉长 20:1。左图不是示意夸张，x-z 面板按真实比例画。</div>
    <div class="ell-step"><b>⑤ 一般结论</b>　任何正定二次型 <code>ΔᵀgΔ≤1</code> 都是椭球；若 g 有非对角项，椭球主轴会旋转；本页 g 对角，所以没有旋转。等势面 <code>V=0.5·ΔᵀgΔ=const</code> 是一族同心、同比例的椭球；二维切面截它们就得到同心椭圆（这就是切面图里同心圈的来源）。</div>
    <div class="ell-step"><b>⑥ 边界声明</b>　椭球是“度规二次型的几何意义”，只对 x/y/z 的物理容差有实际空间含义；其余 8 维权重 1.0 是中性维（t、力、σ、confidence、cost 量纲不同），不能把 11 维当成真实物理空间的 11 个坐标轴，也不是卡拉比-丘那种弯曲复流形。</div>
  </div>
  <div class="ell-figs">
    <canvas id="ellWhy2d"></canvas>
    <canvas id="ellWhy3d"></canvas>
    <canvas id="ellWhyLevel"></canvas>
  </div>
</div>
<div class="m" style="margin-top:8px;padding:6px 9px;border:1px solid #1a2a3a;border-radius:6px;background:#0a1420"><b>与卡拉比-丘流形的模型差异</b>　因为两者不是同一类对象：本页 11D 是 <b>平坦状态空间 R¹¹ + 常值对角度规</b>，二维切面取二次型等值线，结果必是轴对齐椭圆；而卡拉比-丘是 <b>复 3 维（实 6 维）紧致 Ricci 平坦 Kähler 流形</b>，由非线性复代数/几何条件定义，具有非平凡曲率与拓扑循环（Hodge 数/Betti 数，俗称“孔洞”）。本页只借用 CY “高维整体取切面看”的方法，几何模型不冒充 CY：若要让度规弯曲或出现孔洞，需要随状态变化的非线性 g(s) 或额外的全局约束曲面，当前不是这种模型。</div>
</div>

<div class="card" id="sliceCard" style="border-color:#a78bfa55">
<h2>高维切面视角 · 11D 整体 <span class="m">参考 6D 卡拉比-丘：高维整体不可直画 → 取二维切面 + 11 轴平行坐标（真数据 debug/state + 契约轨迹）</span></h2>
<div class="sl-wrap">
  <div class="sl-left">
    <div class="sl-tools">
      <span>切面维度</span>
      <select id="slA"></select>
      <span>×</span>
      <select id="slB"></select>
      <span id="slNote"></span>
    </div>
    <canvas id="cySlice"></canvas>
    <div id="slInfo">加载切面数据…</div>
  </div>
  <div class="sl-right">
    <div class="m" style="margin-bottom:4px">11 维整体：平行坐标（每根轴 = 一个维度；青线=当前选点，灰线=契约轨迹采样；Δ 间距 = null 缺真值）</div>
    <canvas id="pc11"></canvas>
    <div class="m" style="margin-top:4px"><b>平行坐标读图说明</b>：每条灰线 = 契约轨迹在 1 个采样时刻的整条 11 维状态向量（约 70 条），不是维度之间的两两相关/因果连线；相邻两轴间的斜率只表示该时刻这两维的相对变化方向。范围：各维取契约轨迹 min~max（±5% 边距）；σr/σa 是配置常量；confidence 无真值 → null 断线，不编造。</div>
  </div>
</div>
<div class="m" style="margin-top:8px;padding:6px 8px;border:1px solid #1a2a3a;border-radius:6px;background:#0a1420"><b>11 维整体结构</b>：本工程的 11D = 状态向量 + 对角度规 g=diag(1/σr²,1/σr²,1/σa²,1,…,1)。这里长度平方定义为 ||Δ||²=ΔᵀgΔ=Σg_iΔ_i²，所以“单位球” {Δ: Σg_iΔ_i²≤1} 就是轴对齐椭球，半轴 = 1/√g_i = σ_i（x/y/z 为 0.3/0.3/6mm），即 (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²≤1 → 沿 Z 拉长 20:1 的针状椭球；这只是度规二次型的几何意义，不代表 11 维有同一套物理空间坐标。其余 8 维权重=1 为中性维，没有容差判据。二维切面是它在两个维度平面的截面（选不同维才有面积；选同一维会退化成直线）；平行坐标是 11 维整体的投影视图。参考卡拉比-丘：CY 是 6 维弯曲复流形靠二维切面展示；本 11D 是对角度规椭球，不是 CY 那种弯曲曲面，不虚构曲率。</div>
<div id="causalBox" style="margin-top:10px;border-top:1px solid #1a2a3a;padding-top:8px">
  <h2 style="font-size:14px;margin:0 0 6px">11 维因果关系（详细） <span class="m">连线只是把同一时刻的 11 个分量连起来；真正的因果关系是下面这些依赖，方向均由上游数值决定下游数值</span></h2>
  <table style="width:100%;border-collapse:collapse;font-size:11.5px;line-height:1.55">
    <thead><tr style="color:#7dd3fc;background:#0b1622"><th style="text-align:left;padding:4px 6px;width:24%">上游 → 下游</th><th style="text-align:left;padding:4px 6px">计算/机制（与本页数值一一对应）</th><th style="text-align:left;padding:4px 6px;width:17%">数据来源</th></tr></thead>
    <tbody>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>t → 工序段 step → 目标 attractor</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">选点索引 i 对应时刻 t；由动态甘特表 `gantt` 查得当前 step（mod/pan/phase）；该段的 goal 即 `attractor`（mod 步取第 5 个路径点，其余取末点），并决定本段是否排除被搬件或整盘障碍。</td><td style="padding:4px 6px;border-top:1px solid #14212e">/scene 契约<br>series_payload<br>gantt</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>t/step + 路径点 (x,y,z)</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">plan 轨迹按时间在相邻路径点间线性插值，得到每拍 x,y,z；x,y,z 不是被 11D 度规算出来的，而是规划轨迹/插值的实测输入（provenance=measured:plan）。</td><td style="padding:4px 6px;border-top:1px solid #14212e">/plan 轨迹<br>series_payload</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>(x,y,z) + step → d_min</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">把 xyz 到 432 个模块盒面求距离并取最小；mod 步剔除正在搬的那件，盘步剔除整盘（否则自己撞自己）。d_min 是距离几何量，不是传感器。</td><td style="padding:4px 6px;border-top:1px solid #14212e">契约模块盒<br>series_payload 92–108 行</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>(x,y,z) + 最近盒 → Fx,Fy,Fz</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">契约几何虚拟斥力：`d_min ≥ 5mm` 时 F=0；进入 5mm 接触包络后 `|F| = min(18, 18·(1−d_min/5))`（N），方向 = (xyz − 最近模块中心) 归一化。因此灰线上的 Fx/Fy/Fz 是几何派生量，不是力传感器读数；真机安全纠偏用实测 6 维 F/T（18N 力栅栏、0.05mm/N 柔顺）。</td><td style="padding:4px 6px;border-top:1px solid #14212e">series_payload 115–117 行<br>真机 /correct</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>(x,y,z) + attractor → Φ_attract</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">`Φ_attract = 0.5·||xyz − attractor||² / L²`，本页 L=50mm；是吸引项，与 σ 容差无关。</td><td style="padding:4px 6px;border-top:1px solid #14212e">debug_state 1639–1644 行</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>d_min → Φ_repel</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">`Φ_repel = Σ_boxes 0.5·(18·max(0, 1 − d_box/gate))²`，gate=5mm 接触包络；每条盒面在包络内贡献斥力势，距离越近势越高。</td><td style="padding:4px 6px;border-top:1px solid #14212e">debug_state 1643 行</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>d_min + |F| + step 旋转 → cost</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">`V_r3 = max(0, 1−d_min/20)²`（20mm 设计包络）；`V_f = |F|/18`；`V_s3 = min(1, (rot_deg%360)/180)·0.35`（翻转姿态代价）；`cost = 0.5·V_r3 + 0.3·V_f + 0.15·V_s3`。注意：此 cost 是整轮序列的综合代价，和 debug 面板的势场 Φ 是**两个不同量**，不能混算。</td><td style="padding:4px 6px;border-top:1px solid #14212e">series_payload 119–125 行<br>v.total</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>σr, σa（配置）→ 度规 W → 增益/容差</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">`σr=0.3mm`、`σa=6mm` 是 /constraints 配置常量，不随时间/轨迹变化。定义 `W=diag(1/σr², 1/σr², 1/σa², 1,…,1)`；`gain = W/max(W)` 得 XY=1、Z=0.0025；容差判据 `|e_x|≤σr, |e_y|≤σr, |e_z|≤σa`；`V_tube=0.5[(e_x/σr)²+(e_y/σr)²+(e_z/σa)²]`。σ 不反向产生 x,y,z，只决定判据与纠偏方向权重。</td><td style="padding:4px 6px;border-top:1px solid #14212e">constraints<br>debug_state 1656–1671 行</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>(x,y,z, Φ, σ) → 每拍纠偏 δ</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">自然梯度 `δ = −g⁻¹∇Φ`；只取位置 3 维子块；下发前 `|δ|≤rate_cap=2mm/拍` 截断。真机 /correct 再叠加 `(−0.05·Fx, −0.05·Fy, 0)` 力柔顺并受 18N 力栅栏否决。δ 是输出动作，不在 11 维状态向量内，也不是灰线上的轴。</td><td style="padding:4px 6px;border-top:1px solid #14212e">manifold /correct<br>debug_state 1677–1716 行</td></tr>
      <tr><td style="padding:4px 6px;border-top:1px solid #14212e"><b>confidence → 无</b></td><td style="padding:4px 6px;border-top:1px solid #14212e">采集只有 pose/joint，没有置信度真值，因此值为 `null`，平行坐标在该轴断线；度规给它中性权重 1.0，不参与判据与纠偏。</td><td style="padding:4px 6px;border-top:1px solid #14212e">debug_state 1669 行</td></tr>
    </tbody>
  </table>
  <div class="m" style="margin-top:6px">说明：一条灰线 = 同一时刻的一整行 11 维数据；上述箭头才是“谁算谁”——t/step 选段，x/y/z 定几何距离，距离生虚拟力与势，距离+力+姿态生成 cost，σ 只定度规与容差，δ 是最终动作输出，null 一律不参与。</div>
</div>
</div>

<div class="card" id="what"><h2>一、功能范围与设计背景</h2>
<div style="font-size:12px;line-height:1.85;color:#c7d4e2">
<p><b>设计背景</b>：摆盘工位在一张桌上摆着 432 个光模块（装在 36 只方盘里）、2 座 6 层料盘塔、2 台箱体小车、2 台顶视相机。仅下发起终点时存在三项限制：① 两点拉直线会撞到东西；② 机械臂执行总有毫米级偏差；③ 插装时顶住工件，硬顶会坏。所以需要“先规划一条不撞的路，走的时候再实时微调”。</p>
<p><b>这个服务做的三件事</b>：<br>
① <b>规划安全管道（低频，一次）</b>：给起点和终点，生成一条“先抬高 50mm → 走到目标上方 → 插下去 → 再抬起”的通道，途中用其余 431 个模块盒（排除起点处正在搬的那一件）做斥力，把通道推到离每个盒面至少 20mm，存成一条“管道”（corridor）。<br>
② <b>每拍纠偏（高频，每 0.1 秒）</b>：把机器人当前位姿和测到的接触力送进来，服务计算相对管道参考点的偏差，并按度规权重分配修正量，只回 <code>Δx, Δy, Δz</code> 三个数（mm），执行侧把这三个数加到当前位姿上就行。<br>
③ <b>安全判定</b>：力超过 18N 或离障碍太近会报警（warning）；力超门限时 <code>is_injected=false</code>，外围应停下 / 退让，不要硬走。</p>
<p><b>术语定义（流形、度规、自然梯度）</b><br>
· <b>11 维状态</b>：服务把此刻的状态写成 11 个数：位置 x,y,z；时间 t；三轴力 fx,fy,fz；XY 容差 σr；Z 容差 σa；置信度 confidence（暂无真值，填 null，不编数）；代价 cost。<br>
· <b>度规 = 每个方向有多严格</b>：σr=0.3mm 表示 XY 只许偏 0.3mm，σa=6mm 表示 Z 许偏 6mm。服务用 <code>W = diag(1/σr², 1/σr², 1/σa²)</code> 打分：同样偏 1mm，在 XY 算严重 11.1 分，在 Z 只算 0.028 分（差 400 倍）。<br>
· <b>自然梯度修正</b>：把误差按分数归一化后分配修正量，增益 = (1, 1, 0.0025)：XY 全力拉回，Z 只走 0.25% 慢慢修。说白了就是“在尺度不一样的空间里，沿最陡下降方向走”。<br>
· <b>势场 / 能量</b>：Φ（吸引 + 排斥）和 V（位置势 + 力势）都是“此刻离目标 / 障碍有多危险”的单个数字，越小越安全，用来监控和告警。</p>
<p><b>三个名词先分清</b>：<br>
· <b>场景契约 <code>/scene</code></b>：摆盘整个流程 74 步、2468 个轨迹点（5Hz）的真数据（432 个障碍盒），给可视化和单点体检用；里面的 <code>force_normal</code> 是按离盒面距离算的几何虚拟力，不是力传感器读数。<br>
· <b><code>/plan</code> 管道</b>：现算的一条六航点安全通道，<code>/correct</code> 的参考点来自这条管道。<br>
· <b>两套数据不要混</b>：<code>/debug/state</code> 看的是场景契约轨迹上的点；<code>/correct</code> 看的是 /plan 管道的游标点。同一位姿喂两边数字不同是正常的。</p>
</div></div>

<div class="card" id="func"><h2>二、功能清单</h2>
<table>
<tr><th style="width:96px">能力</th><th style="width:300px">接口（前缀 /space/manifold/api/v1/manifold）</th><th>功能</th></tr>
<tr><td>设精度要求</td><td>POST /constraints</td><td>设 XY 容差 σr / Z 容差 σa（0.01~50mm）、cost_weight、max_velocity（1~2000，仅用来估 duration），回 config_id。σ 只在接口里传一次，之后由管道绑定。</td></tr>
<tr><td>规划安全管道</td><td>POST /plan</td><td>起终点 → 六航点折线按 4mm 采样 → 用模块盒（432 个中排除起点那件）做斥力 + 平滑松弛推到净空 ≥20mm；回 corridor_id、逐点 trajectory、metrics（pass / 最小净空 / 迭代数）、solve_ms。服务端缓存 30 分钟、最多 64 条。</td></tr>
<tr><td>每拍纠偏</td><td>POST /correct</td><td>输 corridor_id + 当前位姿 + 6 维力/力矩；回 Δx/Δy/Δz、误差、能量、warning；两种修正律 natural_gradient（默认）/ proportional；支持 lookahead_mm、reset_cursor。</td></tr>
<tr><td colspan="3" style="color:#fbbf24">注意：/correct 的轴向/径向 σ（σa=6mm）是<b>安全管道跟踪规则</b>，不是落槽精度；最终落槽微调用 /space/plan/precision 的 SE(3)+yaw 精准层。</td></tr>
<tr><td>看引擎状态</td><td>GET /status</td><td>引擎默认参数、计数、最近一次 correct、最近 12 条管道、最近 8 条配置。</td></tr>
<tr><td>看管道列表</td><td>GET /corridors</td><td>当前缓存里还有哪些管道。</td></tr>
<tr><td>拿场景契约</td><td>GET /scene<br>GET /scene/summary<br>POST /scene/rebuild</td><td>摆盘场景真数据：74 步 / 2468 点 @5Hz / 432 障碍盒 / 总时长 496.35s / UPH 435.2；含 meta + 地形 + 任务 + 轨迹；按源文件变化自动重建。</td></tr>
<tr><td>单点体检</td><td>GET /debug/state?i=点序号&amp;side=R|L</td><td>第 i 点（i = t×5）的 11 维状态、度规/正定性、势场 Φ、梯度、自然梯度、限幅步长、容差带。</td></tr>
<tr><td>落槽精准层<br>(独立服务)</td><td>/space/plan/precision<br>GET/POST</td><td><b>不是本服务</b>：SE(3)+yaw 精准放置，xy±0.8/z±0.4mm/yaw±0.5°，0.3mm/拍，禁软斥力，硬 veto+公差门；task_plan 每步带 precision 块与 fine_wps。</td></tr>
<tr><td>可视化页面</td><td>/space/manifold（本页）<br>/space/tray/hmi/manifold（六窗 HMI）</td><td>看场景图、时间游标、点单步测试接口。</td></tr>
</table></div>

<div class="card" id="how"><h2>三、接口调用步骤</h2>
<pre style="max-height:none">BASE=http://127.0.0.1:8888/space/manifold/api/v1/manifold

# 第 1 步：配约束 → 拿 config_id（换任务/换容差时才调）
curl -s -X POST $BASE/constraints -H 'content-type: application/json' \
  -d '{"task_id":"TASK-07-AOI","sigma_radial":0.3,"sigma_axial":6,"cost_weight":1,"max_velocity":300}'

# 第 2 步：规划安全管道 → 拿 corridor_id + trajectory（换起点/终点时调一次）
curl -s -X POST $BASE/plan -H 'content-type: application/json' \
  -d '{"config_id":"cfg_001","start_pose":{"x":765,"y":-163,"z":31},"goal_pose":{"x":815,"y":-119,"z":15}}'
#  可选: env_mm(默认20) / up_mm(默认50)

# 第 3 步：运动循环里每拍调一次（约 5~10Hz）
curl -s -X POST $BASE/correct -H 'content-type: application/json' \
  -d '{"corridor_id":"cor_xxx","current_pose":{"x":765,"y":-162.5,"z":73},"force_torque":[0.1,-0.2,1.8,0,0,0]}'
#  执行侧: x += delta_x; y += delta_y; z += delta_z
#  warning 含 converged(‖e‖<0.5mm) → 本段到位; 含 force_over_gate(‖F‖>18N) → 停/退让

# 体检与状态
curl -s "$BASE/debug/state?i=1184"      # 第 i 点 11 维状态（i=t*5）
curl -s $BASE/status                    # 引擎参数 / 计数 / 最近结果</pre>
<div class="sub" style="margin-top:6px">本页下方 1 / 2 / 3 号卡片的输入框就是上面第 1/2/3 步，点「发一次」是真调；页面打开会自动按默认输入跑一遍（同一个 plan → 同一个参考点 → 数字与下面手算一致）。</div></div>

<div class="card" id="math"><h2>四、单拍计算流程（公式与含义）</h2>
<pre style="max-height:none">① 找参考点 : 沿管道弧长单调推进的游标（从当前游标只向前扫，遇到第一个局部最近点就停，不后退）
              target = 游标点 + lookahead_mm(默认 0)
              说明: 沿进度往前走; 防止路径“下插→抬起”在同一 XY 折返时参考点来回跳
② 误差     : e = target − current [mm]
③ 度规     : W = (1/σr², 1/σr², 1/σa²) = (11.111, 11.111, 0.0278)
              归一增益 = W/max(W) = (1, 1, 0.0025)
              说明: XY 容差 0.3mm、Z 容差 6mm ⇒ XY 的偏差严重 400 倍
④ 修正律   : natural_gradient(默认): d = e ⊙ 归一增益   ← XY 满步, Z 只走 0.25%
             proportional(插装用):  d = 0.5·e            ← 各向同性, Z 也修
⑤ 力柔顺   : d += (−0.05·Fx, −0.05·Fy, 0)                ← 每 1N 在 XY 退 0.05mm; Z 不推
⑥ 限幅     : ‖d‖ > 2mm/拍 ⇒ d 等比缩到 2mm               ← σ 是容差不是步长; 5mm 偏差要多拍收
⑦ 能量     : V = ½·Σ W·e² + ½·(‖F‖/18)²   (V_pos / 力项)
⑧ 判定     : is_injected = (‖F‖≤18N) 且 (‖δ‖>0.01mm)
             warning 可组合: near_obstacle(净空<20mm) / force_over_gate(‖F‖>18N)
                              / out_of_tolerance(|e_xy|>σr 或 |e_z|>σa) / converged(‖e‖<0.5mm)
⑨ 输出     : delta_x/y/z、error_mm、error_norm_mm、V、V_pos、target、index、s_mm、law、gain_norm、clearance_mm</pre>

<div style="margin-top:10px;font-size:12px;color:#b9c7d6"><b>手算示例（就是本页自动跑的那次真调用，可逐位对上下方卡片 3 的返回）</b></div>
<pre style="max-height:none">输入: current=(770,-160,68) mm  F=(0.1,-0.2,1.8) N  law=natural_gradient  σr=0.3 σa=6
① 游标 index=3, s=12.48mm → target=[765.0, -162.68, 68.53]
② e = (-5.0, -2.68, 0.525) mm, ‖e‖=5.697mm
③ W = (11.111, 11.111, 0.0278), 增益 = (1, 1, 0.0025)
④ d_law = e ⊙ 增益 = (-5.0, -2.68, 0.00131) mm
⑤ 力柔顺 = (-0.005, +0.01, 0) → d = (-5.005, -2.67, 0.00131), ‖d‖=5.6727
⑥ ‖d‖>2 ⇒ ×(2/5.6727) → δ = (-1.7647, -0.9412, 0.0005) mm   ✓ 与卡片 3 返回一致
⑦ V_pos = ½[11.111·25 + 11.111·7.18 + 0.0278·0.276] = 178.78026
   ‖F‖ = 1.81N → V = 178.78026 + ½(1.81/18)² = 178.78534
⑧ |e_x|=5 > 0.3 ⇒ out_of_tolerance; ‖F‖≤18 且 ‖δ‖>0.01 ⇒ is_injected=true
换 law=proportional: 0.5·e = (-2.5, -1.34, 0.2625) + 力柔顺 → 截断后 δ=(-1.7590, -0.9338, 0.1844) (Z 也往下修)</pre>

<div style="margin-top:10px;font-size:12px;color:#b9c7d6"><b>摆盘场景一步真实规划（/scene 的 tasks[2]）</b></div>
<pre style="max-height:none">tasks[2] = {"step_id":2,"kind":"mod","phase":"load","t_start":4.79,"t_end":12.45,
            "start":{"x":535.0,"y":-433.7,"z":81.0},"attractor":{"x":485.3,"y":-119.1,"z":15.0}}
/plan 用这两个点 → 路径长 525.27mm、130 个采样点、最小净空 32.92mm（≥20mm ⇒ pass=true）</pre>
</div>

<div class="card" id="ref"><h2>五、参数与返回字段速查</h2>
<div style="font-size:12px;color:#b9c7d6;margin-bottom:4px">参数（默认值 / 范围）</div>
<table>
<tr><th>参数</th><th>默认</th><th>范围</th><th>说明</th></tr>
<tr><td>sigma_radial</td><td>0.3 mm</td><td>0.01~50</td><td>XY 容差 σr（在 /constraints 传）</td></tr>
<tr><td>sigma_axial</td><td>6.0 mm</td><td>0.01~50</td><td>Z 容差 σa</td></tr>
<tr><td>cost_weight</td><td>1.0</td><td>—</td><td>预留给代价函数，目前只存不参与计算</td></tr>
<tr><td>max_velocity</td><td>300 mm/s</td><td>1~2000</td><td>只用来算 duration_s = 路径长 / vmax，服务不控速</td></tr>
<tr><td>env_mm</td><td>20 mm</td><td>/plan 可选</td><td>管道离障碍盒面的目标净空（0.5~200mm；也用于封顶 radius / clearance 显示）</td></tr>
<tr><td>up_mm</td><td>50 mm</td><td>/plan 可选</td><td>起点/终点上方抬升航点的高度（0~500mm）</td></tr>
<tr><td>rate_cap_mm</td><td>2.0</td><td>固定</td><td>每拍最大修正量 ‖δ‖</td></tr>
<tr><td>force_gate_n</td><td>18 N</td><td>固定</td><td>力栅栏；‖F‖&gt;18 ⇒ force_over_gate 且 is_injected=false</td></tr>
<tr><td>alpha</td><td>0.5</td><td>固定</td><td>proportional 修正律增益</td></tr>
<tr><td>admittance</td><td>0.05 mm/N</td><td>固定</td><td>XY 力柔顺退让，Z 不推</td></tr>
<tr><td>corridor 缓存</td><td>1800s / 最多 64 条</td><td>固定</td><td>纯内存；过期后 /correct 回 404，重启服务清空</td></tr>
<tr><td>lookahead_mm</td><td>0</td><td>0~30</td><td>预瞄距离（/correct 可选）</td></tr>
<tr><td>reset_cursor</td><td>false</td><td>bool</td><td>把弧长游标重置回管道起点</td></tr>
</table>
<div style="font-size:12px;color:#b9c7d6;margin:10px 0 4px">/correct 返回字段</div>
<table>
<tr><th>字段</th><th>含义</th></tr>
<tr><td>delta_x / delta_y / delta_z</td><td>这一拍给执行侧的修正量 (mm)，已限幅 ≤2mm，直接叠加到当前位姿</td></tr>
<tr><td>is_injected</td><td>注入条件：‖F‖≤18N 且 ‖δ‖&gt;0.01mm</td></tr>
<tr><td>warning</td><td>正常 ok；异常可组合：near_obstacle(净空&lt;20mm) / force_over_gate(‖F‖&gt;18N) / out_of_tolerance(超 σ 盒) / converged(‖e‖&lt;0.5mm)</td></tr>
<tr><td>index / s_mm</td><td>游标参考点在管道上的序号 / 累计弧长 mm</td></tr>
<tr><td>target</td><td>该拍参考点 xyz (mm)</td></tr>
<tr><td>error_mm / error_norm_mm</td><td>e = target − current 三分量 / 范数</td></tr>
<tr><td>V / V_pos / V_euclid / force_n</td><td>总能量 / 位置势能 / 纯欧氏势 / 合力大小 N</td></tr>
<tr><td>law</td><td>实际生效的修正律：natural_gradient | proportional</td></tr>
<tr><td>gains_1_over_sigma2 / gain_norm</td><td>度规权重 W = 1/σ² / 归一增益 W/max(W)</td></tr>
<tr><td>clearance_mm</td><td>参考点到最近障碍盒面的净空（封顶 env_mm）</td></tr>
</table></div>

<div class="card" id="limits"><h2>六、边界与已知限制（别误用）</h2>
<div style="font-size:12px;line-height:1.85;color:#c7d4e2">
<p>· <b>纯计算服务，不下发真机</b>：只回 3 个修正量；叠加、限速、急停都在执行侧。但 2mm/拍 限幅和 is_injected 是服务给的硬约束，执行侧必须遵守。<br>
· <b>状态全在内存</b>：重启 <code>zmax-space-8888</code> 服务后 config_id / corridor_id 全部失效（config_id 会从 cfg_001 重新计数）。<br>
· <b>force_torque 只用了前 3 个数</b>（Fx,Fy,Fz），后 3 个力矩暂不参与；Z 方向不做力柔顺。<br>
· <b>障碍只有 432 个光模块盒</b>（来自摆盘场景），桌面、料盘、机械臂本体不作为障碍。<br>
· <b>confidence 无真值</b>（null，provenance 标 absent）；cost_weight 仅记录。<br>
· <b>两套轨迹说明</b>：场景契约 /scene（74 步 5Hz，几何虚拟力）≠ /plan 管道（现算六航点）；/debug/state?i= 查的是前者，而且它的 dmin 会把正在搬的那件模块也当障碍（契约轨迹则排除了它）。<br>
· <b>游标只前进不后退</b>：/correct 需要沿轨迹持续喂连续位姿（单拍最多前探 60 个采样点 ≈240mm）；路径有“下插→抬起”折返，跳着喂未来点会停在折返另一支。<br>
· 同一场景的六窗 HMI 在 <code>/space/tray/hmi/manifold</code>。</p>
</div></div>

<div class="card"><h2>0 统一场景契约 <span class="m">GET /space/manifold/api/v1/manifold/scene</span>
 <button id="b0">拉取契约</button><button id="b0r">重建</button><button id="b0s">summary</button></h2>
 <div class="row" id="c0meta" style="color:#8fa2b5;font:11.5px ui-monospace,monospace">—</div>
 <div class="row" style="margin-top:8px"><span class="lbl">时间游标</span>
  <input id="ct" type="range" min="0" max="2467" value="0" style="width:100%;flex:1;width:auto">
  <span class="m" id="ctv">t=0.00s</span></div>
 <canvas id="cf" style="width:100%;height:330px;display:block;margin-top:6px;background:#0a1016;border:1px solid #1a2432;border-radius:7px"></canvas>
 <pre id="o0">—</pre></div>

<div class="card"><h2>1 配约束 <span class="m">POST /space/manifold/api/v1/manifold/constraints</span>
 <button id="b1">发一次</button></h2>
<div class="row"><span class="lbl">σ_radial</span><input id="sr" value="0.3">
<span class="lbl">σ_axial</span><input id="sa" value="6.0">
<span class="lbl">cost_weight</span><input id="cw" value="1.0">
<span class="lbl">v_max</span><input id="vm" value="300"></div><pre id="o1">—</pre></div>

<div class="card"><h2>2 规划管道 <span class="m">POST /space/manifold/api/v1/manifold/plan</span>
 <button id="b2">发一次</button></h2>
<div class="row"><span class="lbl">start xyz</span><input id="sx" value="765"><input id="sy" value="-163"><input id="sz" value="31">
<span class="lbl">goal xyz</span><input id="gx" value="815"><input id="gy" value="-119"><input id="gz" value="15"></div>
<pre id="o2">—</pre></div>

<div class="card"><h2>3 实时修正 <span class="m">POST /space/manifold/api/v1/manifold/correct</span>
 <select id="law3" style="background:#0b1118;border:1px solid #24344a;color:#a5f3fc;border-radius:5px;padding:2px 6px;font:11.5px ui-monospace,monospace">
  <option value="natural_gradient">law=natural_gradient</option><option value="proportional">law=proportional</option></select>
 <button id="b3">发一次</button></h2>
<div class="row"><span class="lbl">current xyz</span><input id="cx" value="770"><input id="cy" value="-160"><input id="cz" value="68">
<span class="lbl">F(N)</span><input id="fx" value="0.1"><input id="fy" value="-0.2"><input id="fz" value="1.8">
<button id="b3r">连发 20 次看收敛</button></div><pre id="o3">—</pre></div>

<div class="card"><h2>4 状态 <span class="m">GET /space/manifold/api/v1/manifold/status</span>
 <button id="b4">拉一次</button></h2><pre id="o4">—</pre></div>

<div class="card"><h2>5 11D 调试口 <span class="m">GET /space/manifold/api/v1/manifold/debug/state?i=</span>
 <button id="b5">拉一次</button></h2>
 <div class="row"><span class="lbl">点序号 i</span><input id="i5" value="1184" style="width:88px">
 <span class="m" id="m5">—</span></div>
 <div class="m" style="margin-top:4px;color:#8fa2b5">跟图片对上：图上「时间游标」t（5Hz）↔ 点序号 i = round(t × 5.0)。例：t=5.20s → i=26，白点 pos=[535.0,-433.7,53.0]，step_id=2 (mod/load)，dmin=156.07mm，F=0；把 26 填进上面 i 就能看该点的 11D 状态/势能/自然梯度。</div>
 <div id="t5" style="margin-top:8px"></div>
 <pre id="o5">—</pre></div>

<div class="card"><h2>命令行直接调</h2>
<pre>curl -s -X POST http://10.163.146.76:8888/space/manifold/api/v1/manifold/constraints \
  -H 'content-type: application/json' -d '{"task_id":"TASK-07-AOI","sigma_radial":0.3,"sigma_axial":6,"cost_weight":1,"max_velocity":300}'

curl -s -X POST http://10.163.146.76:8888/space/manifold/api/v1/manifold/plan \
  -H 'content-type: application/json' -d '{"config_id":"cfg_001","start_pose":{"x":765,"y":-163,"z":31},"goal_pose":{"x":815,"y":-119,"z":15}}'

curl -s -X POST http://10.163.146.76:8888/space/manifold/api/v1/manifold/correct \
  -H 'content-type: application/json' -d '{"corridor_id":"cor_xxx","current_pose":{"x":765,"y":-162.5,"z":73},"force_torque":[0.1,-0.2,1.8,0,0,0]}'

curl -s http://10.163.146.76:8888/space/manifold/api/v1/manifold/status</pre></div>
<script>
let CC=null, CVX=0;
function fmtKB(n){ return (n/1024).toFixed(0)+'KB'; }
async function loadContract(rebuild){
  const t0=performance.now();
  if(rebuild){ try{ await fetch('/space/manifold/api/v1/manifold/scene/rebuild',{method:'POST',headers:{'content-type':'application/json'},body:'{"side":"R"}'}); }catch(e){} }
  const r=await fetch('/space/manifold/api/v1/manifold/scene',{cache:'no-store'});
  const txt=await r.text(), ms=performance.now()-t0;
  CC=JSON.parse(txt); const m=CC.meta;
  document.getElementById('c0meta').textContent =
    'HTTP '+r.status+' · '+fmtKB(txt.length)+' · '+ms.toFixed(0)+'ms · geometry '+m.n_geometry+
    ' · obstacles '+m.n_obstacles+' · tasks '+m.n_tasks+' · points '+m.n_points+
    ' · UPH '+m.uph+' · d_min '+m.stats.dmin+'mm · F峰 '+m.stats.f_peak+'N';
  const ct=document.getElementById('ct'); ct.max=m.n_points-1; ct.value=0;
  document.getElementById('o0').textContent = txt.slice(0,1200)+'\n… 共 '+fmtKB(txt.length)+' (完整: curl -s .../scene)';
  drawContract();
}
function drawContract(){
  const cv=document.getElementById('cf'); if(!cv) return;
  const w=cv.clientWidth||900, h=cv.clientHeight||330;
  if(cv.width!==w||cv.height!==h){ cv.width=w; cv.height=h; }
  const g=cv.getContext('2d'); g.fillStyle='#0a1016'; g.fillRect(0,0,w,h);
  if(!CC) return;
  const m=CC.meta, V=m.view;
  const padL=44, padR=10, padT=22, padB=36;
  const spanY=V.y_max-V.y_min, spanX=V.x_max-V.x_min;
  const k=Math.min((w-padL-padR)/spanY,(h-padT-padB)/spanX);
  const ox=padL+((w-padL-padR)-spanY*k)/2, oy=padT+((h-padT-padB)-spanX*k)/2;
  const P=(x,y)=>[ox+(y-V.y_min)*k, oy+(x-V.x_min)*k];
  const R=(r)=>{const a=P(r[0]-r[2]/2,r[1]-r[3]/2),b=P(r[0]+r[2]/2,r[1]+r[3]/2);
    return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(b[0]-a[0]),Math.abs(b[1]-a[1])];};
  const X0=ox, X1=ox+spanY*k, Y0=oy, Y1=oy+spanX*k;   // 绘图区: 竖轴=X(桌深), 横轴=Y(桌长)
  // ── 坐标轴 + 刻度 + 淡网格 ──
  for(let yv=Math.ceil(V.y_min/200)*200; yv<=V.y_max; yv+=200){
    const px=P(V.x_min,yv)[0];
    g.strokeStyle='#141f2b'; g.lineWidth=1; g.beginPath(); g.moveTo(px,Y0); g.lineTo(px,Y1); g.stroke();
    g.strokeStyle='#3a4c62'; g.beginPath(); g.moveTo(px,Y1); g.lineTo(px,Y1+4); g.stroke();
    g.fillStyle='#6b7c8f'; g.font='9px ui-monospace,monospace'; g.textAlign='center';
    g.fillText(String(yv), px, Y1+14);
  }
  for(let xv=Math.ceil(V.x_min/100)*100; xv<=V.x_max; xv+=100){
    const py=P(xv,V.y_min)[1];
    g.strokeStyle='#141f2b'; g.lineWidth=1; g.beginPath(); g.moveTo(X0,py); g.lineTo(X1,py); g.stroke();
    g.strokeStyle='#3a4c62'; g.beginPath(); g.moveTo(X0-4,py); g.lineTo(X0,py); g.stroke();
    g.fillStyle='#6b7c8f'; g.font='9px ui-monospace,monospace'; g.textAlign='right';
    g.fillText(String(xv), X0-6, py+3);
  }
  g.strokeStyle='#3a4c62'; g.lineWidth=1.2; g.textAlign='left';
  g.beginPath(); g.moveTo(X0,Y1); g.lineTo(X1,Y1); g.moveTo(X0,Y0); g.lineTo(X0,Y1); g.stroke();
  g.fillStyle='#7c8fa3'; g.font='10px ui-monospace,monospace';
  g.fillText('→ Y (桌长, mm)', X1-92, Y0-8);
  g.fillText('↓ X (桌深, mm)', 4, Y0-8);
  // 静态地形
  const col={table:'#33475e',cart:'#283a4d',rack:'#283a4d',tray:'#3a5068',pan:'#33475e',slot:'#94a3b8'};
  CC.static_terrain.geometry.forEach(o=>{
    const q=R(o.rect); g.strokeStyle=col[o.kind]||'#2b3b4c';
    g.lineWidth=o.kind==='table'?1.6:(o.kind==='slot'?0.7:1);
    g.strokeRect(q[0],q[1],q[2],q[3]);
  });
  // 排斥山
  CC.static_terrain.obstacles.forEach(o=>{
    const a=P(o.center[0]-o.half_size[0],o.center[1]-o.half_size[1]);
    const b=P(o.center[0]+o.half_size[0],o.center[1]+o.half_size[1]);
    g.fillStyle='rgba(56,132,255,.13)';
    g.fillRect(Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(b[0]-a[0]),Math.abs(b[1]-a[1]));
  });
  // 全部引力坑 (淡)
  CC.dynamic_schedule.tasks.forEach(tk=>{
    const c=P(tk.attractor.x,tk.attractor.y);
    g.fillStyle='rgba(248,113,113,.18)'; g.beginPath(); g.arc(c[0],c[1],5,0,7); g.fill();
  });
  // 轨迹 (每点自带 color_hint)
  const pts=CC.trajectory_stream.points, cur=pts[Math.min(CVX,pts.length-1)]||{}, curStep=cur.step_id;
  for(let pass=0;pass<2;pass++){
    g.globalAlpha = pass? 1 : 0.10;
    for(let j=0;j<pts.length-1;j++){
      if(pts[j].step_id!==pts[j+1].step_id) continue;
      if((pts[j].step_id===curStep)!==!!pass) continue;
      const p0=pts[j].pos, p1=pts[j+1].pos;
      if(Math.hypot(p0[0]-p1[0],p0[1]-p1[1])>250) continue;
      const a=P(p0[0],p0[1]), b=P(p1[0],p1[1]);
      g.strokeStyle=pts[j].color_hint; g.lineWidth=pts[j].force_normal>0.05?2.4:1;
      g.beginPath(); g.moveTo(a[0],a[1]); g.lineTo(b[0],b[1]); g.stroke();
    }
  }
  g.globalAlpha=1;
  // 力峰
  let bp=0; pts.forEach((q,i)=>{ if(q.force_normal>pts[bp].force_normal) bp=i; });
  const fp=P(pts[bp].pos[0],pts[bp].pos[1]);
  g.strokeStyle='#ef4444'; g.lineWidth=1.4; g.beginPath(); g.arc(fp[0],fp[1],7,0,7); g.stroke();
  g.fillStyle='#fca5a5'; g.font='10px ui-monospace,monospace';
  g.fillText('F '+pts[bp].force_normal.toFixed(2)+'N · '+pts[bp].dmin.toFixed(2)+'mm · 第'+(pts[bp].step_id+1)+'步', fp[0]+9, fp[1]-7);
  // 当前步: 起点 + 目标(引力坑) + 连线
  const tk=CC.dynamic_schedule.tasks[curStep]||{};
  if(tk.start){
    const s0=P(tk.start.x,tk.start.y);
    if(tk.attractor){
      const c0=P(tk.attractor.x,tk.attractor.y);
      g.strokeStyle='rgba(110,231,183,.35)'; g.setLineDash([4,4]);
      g.beginPath(); g.moveTo(s0[0],s0[1]); g.lineTo(c0[0],c0[1]); g.stroke(); g.setLineDash([]);
    }
    g.fillStyle='#34d399'; g.beginPath();
    g.moveTo(s0[0],s0[1]-7); g.lineTo(s0[0]-6,s0[1]+4); g.lineTo(s0[0]+6,s0[1]+4); g.closePath(); g.fill();
    g.fillStyle='#6ee7b7'; g.font='10px ui-monospace,monospace';
    g.fillText('起点 ('+tk.start.x.toFixed(1)+', '+tk.start.y.toFixed(1)+', '+tk.start.z.toFixed(1)+')', s0[0]+9, s0[1]+4);
  }
  if(tk.attractor){
    const c=P(tk.attractor.x,tk.attractor.y);
    [3,2,1,0].forEach(q=>{ g.strokeStyle='rgba(248,113,113,'+(0.9-q*0.19).toFixed(2)+')'; g.lineWidth=q?1:2;
      g.beginPath(); g.arc(c[0],c[1],7.5*(1+q*0.9),0,7); g.stroke(); });
    g.fillStyle='#fca5a5'; g.font='10px ui-monospace,monospace';
    g.fillText('目标 引力坑 第'+(tk.step_id+1)+'步 ('+tk.attractor.x.toFixed(1)+', '+tk.attractor.y.toFixed(1)+', '+tk.attractor.z.toFixed(1)+')', c[0]+12, c[1]-24);
  }
  // 游标点
  if(cur.pos){
    const pc=P(cur.pos[0],cur.pos[1]);
    g.fillStyle='#eef2f7'; g.beginPath(); g.arc(pc[0],pc[1],4,0,7); g.fill();
    g.strokeStyle='#22d3ee'; g.lineWidth=1.5; g.beginPath(); g.arc(pc[0],pc[1],6.4,0,7); g.stroke();
  }
  // 图例 + 页脚
  g.fillStyle='#54677a'; g.font='9px ui-monospace,monospace'; g.textAlign='left';
  if(cur.pos) g.fillText('▲起点  ◎目标(引力坑)  ●当前点  · i='+cur.i+' · t='+cur.t.toFixed(2)+'s · pos=('+cur.pos[0].toFixed(1)+','+cur.pos[1].toFixed(1)+','+cur.pos[2].toFixed(1)+') · F='+cur.force_normal.toFixed(2)+'N · d_min='+cur.dmin.toFixed(2)+'mm', 8, h-4);
  g.fillStyle='#3884ff'; g.fillText('■ 排斥山 '+CC.static_terrain.obstacles.length, w-210, h-4);
  g.fillStyle='#f87171'; g.fillText('◎ 引力坑 '+CC.dynamic_schedule.tasks.length, w-130, h-4);
}
document.getElementById('b5').onclick=async()=>{
  const i=+document.getElementById('i5').value||0;
  const r=await fetch('/space/manifold/api/v1/manifold/debug/state?i='+i,{cache:'no-store'});
  const d=await r.json();
  if(d.status==='error'){ document.getElementById('o5').textContent=JSON.stringify(d); return; }
  const p=d.potential, m=d.metric, tb=d.tolerance_band;
  document.getElementById('m5').textContent='HTTP '+r.status+' · 第'+(d.step_id+1)+'步 '+(d.kind||'')+
    ' · t='+d.t_s+'s · Φ='+p.phi+' · d_min='+p.nearest_box.d_mm+'mm · PD='+m.positive_definite+' · cond='+m.cond;
  const rows=d.state_11d.labels.map((lab,k)=>{
    const v=d.state_11d.values[k], pv=d.state_11d.provenance[k];
    const col=pv.indexOf('absent')===0?'#ef4444':(pv.indexOf('configured')===0?'#fbbf24':'#7dd3fc');
    return '<tr><td>'+k+'</td><td>'+lab+'</td><td>'+(v===null?'<span style="color:#ef4444">null</span>':v)+
      '</td><td style="color:'+col+'">'+pv+'</td><td>'+m.raw_weights[k]+'</td><td>'+m.ginv_diag[k]+'</td></tr>';}).join('');
  document.getElementById('t5').innerHTML=
    '<table><tr><th>#</th><th>维</th><th>值</th><th>provenance</th><th>权重 w=1/σ²</th><th>g⁻¹ diag</th></tr>'+rows+'</table>'+
    '<div style="margin-top:8px;font:11.5px/1.7 ui-monospace,monospace;color:#8fa2b5">'+
    'Φ = '+p.phi+'  (吸引 '+p.phi_attract+' + 斥力 '+p.phi_repel+') · 最近 '+p.nearest_box.id+
    ' d='+p.nearest_box.d_mm+'mm F='+p.nearest_box.force_n+'N<br>'+
    '∇Φ = ['+p.gradient_xyz.join(', ')+'] → δ = −g⁻¹∇Φ = ['+p.descent_xyz.join(', ')+
    '] 方向 ('+p.descent_dir.join(',')+') · '+p.step_raw_mm+'mm → 截断 '+p.step_clipped_mm+'mm/拍<br>'+
    '容差带 V_tube='+tb.V_tube+' (未截断 '+tb.V_tube_unclamped+') · in_tolerance='+tb.in_tolerance+
    ' · 误差 ['+tb.err_mm.join(', ')+']mm</div>';
  document.getElementById('o5').textContent=JSON.stringify(d,null,1).slice(0,1800);
};
document.getElementById('b0').onclick=()=>loadContract(false);
document.getElementById('b0r').onclick=()=>loadContract(true);
document.getElementById('b0s').onclick=async()=>{
  const r=await fetch('/space/manifold/api/v1/manifold/scene/summary');
  document.getElementById('o0').textContent=await r.text();
};
document.getElementById('ct').oninput=e=>{ CVX=+e.target.value;
  if(CC){ const p=CC.trajectory_stream.points[CVX]; document.getElementById('ctv').textContent='t='+p.t.toFixed(2)+'s'; drawContract(); } };
window.addEventListener('resize',()=>{ if(CC) drawContract(); });
setTimeout(()=>loadContract(false),300);

const $=id=>document.getElementById(id), api='/space/manifold/api/v1/manifold';
const J=async(u,b)=>{const r=await fetch(api+u,{method:b?'POST':'GET',headers:{'content-type':'application/json'},body:b?JSON.stringify(b):undefined});
  const t=await r.text(); try{return {code:r.status,j:JSON.parse(t)}}catch(e){return {code:r.status,j:t}}};
const show=(id,o)=>$(id).textContent='HTTP '+o.code+'\n'+JSON.stringify(o.j,null,2);
let CFG=null,COR=null;
$('b1').onclick=async()=>{const o=await J('/constraints',{task_id:'TASK-07-AOI',sigma_radial:+$('sr').value,
  sigma_axial:+$('sa').value,cost_weight:+$('cw').value,max_velocity:+$('vm').value});
  show('o1',o); if(o.j&&o.j.config_id) CFG=o.j.config_id; $('o2').textContent='就用 '+CFG+' 去 plan';};
$('b2').onclick=async()=>{const body={config_id:CFG||'cfg_001',
  start_pose:{x:+$('sx').value,y:+$('sy').value,z:+$('sz').value,qw:1,qx:0,qy:0,qz:0},
  goal_pose:{x:+$('gx').value,y:+$('gy').value,z:+$('gz').value,qw:1,qx:0,qy:0,qz:0}};
  const o=await J('/plan',body); if(o.j&&o.j.corridor_id) COR=o.j.corridor_id;
  const n=(o.j.trajectory||[]).length; show('o2',{code:o.code,j:Object.assign({},o.j,{trajectory:'['+n+' 点, 略] 点开命令行可看全量'})});};
$('b3').onclick=async()=>{const o=await J('/correct',{corridor_id:COR||$('o3').dataset.cor||'cor_xxx',
  current_pose:{x:+$('cx').value,y:+$('cy').value,z:+$('cz').value,qw:1,qx:0,qy:0,qz:0},
  force_torque:[+$('fx').value,+$('fy').value,+$('fz').value,0,0,0],
  law:($('law3')||{}).value||'natural_gradient'}); show('o3',o);};
$('b3r').onclick=async()=>{if(!COR&&!$('o3').dataset.cor){show('o3',{code:0,j:'先做一次 plan'});return;}
  const id=COR||$('o3').dataset.cor, log=[]; let x=+$('cx').value,y=+$('cy').value,z=+$('cz').value;
  for(let i=0;i<20;i++){const o=await J('/correct',{corridor_id:id,current_pose:{x:x,y:y,z:z,qw:1,qx:0,qy:0,qz:0},
    force_torque:[0.1,-0.2,1.8,0,0,0],law:($('law3')||{}).value||'natural_gradient'}); const j=o.j;
    if(!j||j.delta_x===undefined){log.push([i,'ERR',JSON.stringify(j)]);break;}
    x+=j.delta_x; y+=j.delta_y; z+=j.delta_z;
    log.push([i,'Δ=('+j.delta_x.toFixed(2)+','+j.delta_y.toFixed(2)+','+j.delta_z.toFixed(2)+')',
      'e='+j.error_norm_mm.toFixed(1)+'mm','V='+j.V.toFixed(4),'inject='+j.is_injected]);}
  $('o3').textContent='连发 20 拍: 每拍误差/能量递减\n'+log.map(r=>r.join('  ')).join('\n');};
$('b4').onclick=async()=>show('o4',await J('/status'));
// 自动跑一遍, 让页面一打开就有真实数字
(async()=>{await $('b1').onclick(); if(CFG) await $('b2').onclick();
  if(COR){$('o3').dataset.cor=COR; await $('b3').onclick();}
  await $('b4').onclick();})();
</script>
<script>
(() => {
  const $ = id => document.getElementById(id), API = '/space/manifold/api/v1/manifold';
  const ST = {scene: null, plan: null, traj: [], hmi: [], sel: 0, hits: [], obsN: 0, ready: false, lastD: null, rng: null};
  let YAW = 0.58, ELEV = 0.47;

  async function jget(u) { const r = await fetch(u, {cache: 'no-store'}); return await r.json(); }
  async function jpost(u, b) {
    const r = await fetch(API + u, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(b)});
    return await r.json();
  }
  function rawProj(p) {
    const c = Math.cos(YAW), s = Math.sin(YAW), se = Math.sin(ELEV), ce = Math.cos(ELEV);
    const u = p[0] * c - p[1] * s;
    const v = p[0] * s + p[1] * c;
    return [u, -(v * se + p[2] * ce)];
  }
  function setupCanvas(cv) {
    const dpr = window.devicePixelRatio || 1, w = cv.clientWidth || 600, h = cv.clientHeight || 300;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    }
    const g = cv.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    return {g, w, h};
  }
  function projFactory(pts, pad) {
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const p of pts) {
      const q = rawProj(p);
      x0 = Math.min(x0, q[0]); x1 = Math.max(x1, q[0]);
      y0 = Math.min(y0, q[1]); y1 = Math.max(y1, q[1]);
    }
    if (!isFinite(x0)) { x0 = 0; x1 = 1; y0 = 0; y1 = 1; }
    const bw = Math.max(1, x1 - x0), bh = Math.max(1, y1 - y0);
    return {x0, y0, bw, bh, pad, W: 0, H: 0, scale: 1,
      fit(W, H) {
        this.W = W; this.H = H;
        this.scale = Math.min((W - 2 * this.pad) / this.bw, (H - 2 * this.pad) / this.bh);
        this.ox = (W - this.bw * this.scale) / 2 - this.x0 * this.scale;
        this.oy = (H - this.bh * this.scale) / 2 - this.y0 * this.scale;
      },
      p(p) { const q = rawProj(p); return [q[0] * this.scale + this.ox, q[1] * this.scale + this.oy]; }
    };
  }
  function boxEdges(cx, cy, hx, hy, z0, z1) {
    const c = [[cx - hx, cy - hy], [cx + hx, cy - hy], [cx + hx, cy + hy], [cx - hx, cy + hy]];
    const lo = c.map(p => [p[0], p[1], z0]), hi = c.map(p => [p[0], p[1], z1]);
    const E = [];
    for (let i = 0; i < 4; i++) {
      E.push([lo[i], lo[(i + 1) % 4]]); E.push([hi[i], hi[(i + 1) % 4]]); E.push([lo[i], hi[i]]);
    }
    return E;
  }
  function drawScene() {
    if (!ST.ready) return;
    const cv = $('mf3d'), {g, w, h} = setupCanvas(cv);
    g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
    const traj = ST.traj.map(q => [q.x, q.y, q.z]);
    // 附近障碍盒（按管道 bbox 外扩 170mm）
    let bx0 = 1e9, bx1 = -1e9, by0 = 1e9, by1 = -1e9;
    for (const p of traj) { bx0 = Math.min(bx0, p[0]); bx1 = Math.max(bx1, p[0]); by0 = Math.min(by0, p[1]); by1 = Math.max(by1, p[1]); }
    const near = [];
    const obs = (ST.scene.static_terrain && ST.scene.static_terrain.obstacles) || [];
    for (const o of obs) {
      const [cx, cy] = o.center, [hx, hy] = o.half_size;
      if (cx + hx < bx0 - 170 || cx - hx > bx1 + 170 || cy + hy < by0 - 170 || cy - hy > by1 + 170) continue;
      near.push(o);
    }
    ST.obsN = near.length;
    // 起点料盘 / 终点方盘：按 /scene geometry 的真实 rect 画（pan 高 40 贴桌面 z=0..40；tray 厚 10 z=0..10）
    const geo = (ST.scene.static_terrain && ST.scene.static_terrain.geometry) || [];
    const ends = []; let gslot = null;
    if (ST.task) {
      const s0 = ST.task.start, g0 = ST.task.attractor;
      for (const q of geo) {
        if (q.kind === 'slot') {
          const [cx, cy, sw, sh] = q.rect;
          if (Math.abs(g0.x - cx) <= sw / 2 && Math.abs(g0.y - cy) <= sh / 2) gslot = {q, cx, cy, sw, sh};
          continue;
        }
        if (q.kind !== 'tray' && q.kind !== 'pan') continue;
        const [cx, cy, gw, gh] = q.rect;
        const hitS = Math.abs(s0.x - cx) <= gw / 2 && Math.abs(s0.y - cy) <= gh / 2;
        const hitG = Math.abs(g0.x - cx) <= gw / 2 && Math.abs(g0.y - cy) <= gh / 2;
        if (!hitS && !hitG) continue;
        ends.push({q, cx, cy, gw, gh, z0: 0, z1: q.kind === 'tray' ? 10 : 40, hitS, hitG});
      }
    }
    const fitPts = traj.slice();
    for (const e of ends) fitPts.push([e.cx - e.gw / 2, e.cy - e.gh / 2, e.z0], [e.cx + e.gw / 2, e.cy + e.gh / 2, e.z1]);
    for (const o of near) {
      const [cx, cy] = o.center, [hx, hy] = o.half_size;
      fitPts.push([cx - hx, cy - hy, 20], [cx + hx, cy + hy, 38]);
    }
    const P = projFactory(fitPts, 24); P.fit(w, h);
    // 地面网格
    g.strokeStyle = 'rgba(90,120,150,.13)'; g.lineWidth = 1;
    const gy0 = Math.floor((by0 - 120) / 100) * 100, gy1 = Math.ceil((by1 + 120) / 100) * 100;
    const gx0 = Math.floor((bx0 - 120) / 100) * 100, gx1 = Math.ceil((bx1 + 120) / 100) * 100;
    for (let y = gy0; y <= gy1; y += 100) {
      const a = P.p([gx0, y, 20]), b = P.p([gx1, y, 20]);
      g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
    }
    for (let x = gx0; x <= gx1; x += 100) {
      const a = P.p([x, gy0, 20]), b = P.p([x, gy1, 20]);
      g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
    }
    // 障碍盒
    for (const o of near) {
      const [cx, cy] = o.center, [hx, hy] = o.half_size;
      const E = boxEdges(cx, cy, hx, hy, 20, 36);
      g.strokeStyle = 'rgba(56,132,255,.34)'; g.lineWidth = 0.8;
      for (const e of E) {
        const a = P.p(e[0]), b = P.p(e[1]);
        g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
      }
    }
    // 起点料盘 / 终点方盘：真实 rect + 真实厚度（pan 0..40，tray 0..10），让终点明确落在方盘槽内
    for (const e of ends) {
      const E = boxEdges(e.cx, e.cy, e.gw / 2, e.gh / 2, e.z0, e.z1);
      g.strokeStyle = e.q.kind === 'tray' ? 'rgba(251,191,36,.9)' : 'rgba(52,211,153,.6)';
      g.lineWidth = e.q.kind === 'tray' ? 1.5 : 1.0;
      for (const ed of E) {
        const a = P.p(ed[0]), b = P.p(ed[1]);
        g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
      }
      const lc = P.p([e.cx, e.cy, e.z1]);
      g.fillStyle = e.q.kind === 'tray' ? '#fcd34d' : '#6ee7b7';
      g.font = '10px ui-monospace,monospace';
      const tag = (e.q.kind === 'tray' ? '终点方盘 ' : '起点料盘 ') + e.q.id + ' (' + e.gw.toFixed(0) + '×' + e.gh.toFixed(0) + '×' + (e.z1 - e.z0) + ')';
      g.fillText(tag, lc[0] + 6, lc[1] - 4);
    }
    // 落槽位（/scene geometry 里包含终点的 slot 矩形，画在方盘顶面）
    if (gslot) {
      const c = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(k => P.p([gslot.cx + k[0] * gslot.sw / 2, gslot.cy + k[1] * gslot.sh / 2, 10]));
      g.save(); g.strokeStyle = '#f472b6'; g.lineWidth = 1.4; g.setLineDash([4, 3]);
      g.beginPath(); c.forEach((q, i) => i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1])); g.closePath(); g.stroke(); g.restore();
      g.fillStyle = '#f9a8d4'; g.font = '10px ui-monospace,monospace';
      g.fillText('落槽 ' + gslot.q.id, c[0][0], c[0][1] - 4);
    }
    // 安全管道（管体宽度 = 包络 20mm，真实比例）
    const env = 20.0, wpx = Math.max(5, Math.min(34, 2 * env * P.scale));
    const pts = traj.map(p => P.p(p));
    function strokePath(style, lw, dash) {
      g.save(); g.strokeStyle = style; g.lineWidth = lw; g.lineJoin = 'round'; g.lineCap = 'round';
      if (dash) g.setLineDash(dash);
      g.beginPath(); pts.forEach((q, i) => i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1])); g.stroke(); g.restore();
    }
    strokePath('rgba(34,211,238,.12)', wpx * 1.9);
    strokePath('rgba(34,211,238,.20)', wpx * 1.35);
    strokePath('rgba(34,211,238,.34)', wpx * 0.9);
    strokePath('rgba(165,243,252,.95)', 1.4, [5, 5]);
    // 管道包络环（每 8 个采样点画一个真实 20mm 环）
    for (let k = 0; k < traj.length; k += Math.max(1, Math.floor(traj.length / 7))) {
      const p = traj[k];
      g.strokeStyle = 'rgba(103,232,249,.45)'; g.lineWidth = 1;
      g.beginPath();
      for (let a = 0; a <= 24; a++) {
        const th = a * Math.PI * 2 / 24;
        const q = P.p([p[0] + env * Math.cos(th), p[1] + env * Math.sin(th), p[2]]);
        a ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1]);
      }
      g.stroke();
    }
    // 起点 / 终点
    const s0 = pts[0], s1 = pts[pts.length - 1];
    g.fillStyle = '#34d399'; g.beginPath(); g.arc(s0[0], s0[1], 4.5, 0, 7); g.fill();
    g.fillStyle = '#f472b6'; g.beginPath(); g.arc(s1[0], s1[1], 4.5, 0, 7); g.fill();
    g.font = '10px ui-monospace,monospace';
    g.fillStyle = '#6ee7b7'; g.fillText('起点', s0[0] + 7, s0[1] - 4);
    g.fillStyle = '#f9a8d4'; g.fillText('终点', s1[0] + 7, s1[1] - 4);
    // 当前选点
    const cur = ST.traj[ST.sel] || ST.traj[0];
    if (cur) {
      const q = P.p([cur.x, cur.y, cur.z]);
      g.strokeStyle = '#eef2f7'; g.lineWidth = 1.2;
      g.beginPath(); g.arc(q[0], q[1], 6, 0, 7); g.stroke();
      g.fillStyle = '#eef2f7'; g.beginPath(); g.arc(q[0], q[1], 2.6, 0, 7); g.fill();
      g.fillStyle = '#e2e8f0'; g.font = '10px ui-monospace,monospace';
      g.fillText('选点 s=' + cur.s.toFixed(1) + 'mm  (' + cur.x.toFixed(1) + ', ' + cur.y.toFixed(1) + ', ' + cur.z.toFixed(1) + ')', q[0] + 8, q[1] - 8);
    }
    // 坐标轴（X/Y/Z 箭头方向按当前投影真实方向画，随方位角对齐一起变）
    const ax = 42, ay = h - 34, o0 = rawProj([0, 0, 0]);
    [[[60, 0, 0], '#f87171', 'X'], [[0, 60, 0], '#34d399', 'Y'], [[0, 0, 60], '#60a5fa', 'Z']].forEach(a => {
      const q = rawProj(a[0]); let dx = q[0] - o0[0], dy = q[1] - o0[1];
      const L = Math.hypot(dx, dy) || 1; dx = dx / L * 42; dy = dy / L * 42;
      g.strokeStyle = a[1]; g.lineWidth = 1.4; g.beginPath(); g.moveTo(ax, ay); g.lineTo(ax + dx, ay + dy); g.stroke();
      g.fillStyle = a[1]; g.font = '9px ui-monospace,monospace'; g.fillText(a[2], ax + dx * 1.18 - 3, ay + dy * 1.18 + 3);
    });
    // 标题
    g.fillStyle = '#7dd3fc'; g.font = '11px ui-monospace,monospace';
    g.fillText('安全管道 solve_corridor() · ' + ST.traj.length + ' 个采样点 · 包络 20mm · 附近障碍盒 ' + near.length + ' / ' + obs.length +
      (ST.task ? ' · 任务 step ' + ST.task.step_id + ' 跨度 ' + Math.hypot(ST.task.attractor.x - ST.task.start.x, ST.task.attractor.y - ST.task.start.y).toFixed(0) + 'mm' : ''), 10, 16);
    g.fillStyle = '#64748b'; g.font = '10px ui-monospace,monospace';
    g.fillText('投影：等轴测 · 方位角按起终点方向对齐（通道横向展开） · 青色管体宽度按真实 mm 比例绘制（不是示意图）', 10, 30);
  }

  function drawEllipsoid(sr, sa, gains) {
    const cv = $('mEll'), {g, w, h} = setupCanvas(cv);
    g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
    const cx = w * 0.5, cy = h * 0.52, R = Math.min(w, h) * 0.31;
    const ratio = Math.min(3.2, Math.max(1.2, Math.log2(sa / sr) * 0.7));   // 6/0.3=20 ⇒ 视觉压缩显示
    g.strokeStyle = 'rgba(125,211,252,.18)'; g.lineWidth = 1;
    // 经纬线
    for (let lat = -2; lat <= 2; lat++) {
      const yy = lat / 3 * R * ratio;
      const rx = R * Math.sqrt(Math.max(0.05, 1 - (lat / 3) ** 2));
      g.beginPath(); g.ellipse(cx, cy - yy, rx, rx * 0.32, 0, 0, Math.PI * 2); g.stroke();
    }
    for (let lon = 0; lon < 6; lon++) {
      g.beginPath(); g.ellipse(cx + (lon - 2.5) * R * 0.28, cy, R * 0.28, R * ratio, 0, 0, Math.PI * 2); g.stroke();
    }
    // 主轴
    g.strokeStyle = '#38bdf8'; g.lineWidth = 1.4;
    g.beginPath(); g.moveTo(cx - R, cy); g.lineTo(cx + R, cy); g.stroke();
    g.strokeStyle = '#fbbf24';
    g.beginPath(); g.moveTo(cx, cy - R * ratio); g.lineTo(cx, cy + R * ratio); g.stroke();
    g.fillStyle = '#7dd3fc'; g.font = '10px ui-monospace,monospace';
    g.textAlign = 'left';
    g.fillText('XY σr=' + Number(sr).toFixed(2) + 'mm', 10, 22);
    g.fillStyle = '#fbbf24'; g.fillText('Z σa=' + Number(sa).toFixed(2) + 'mm', 10, 37);
    g.fillStyle = '#94a3b8'; g.font = '10px ui-monospace,monospace';
    g.fillText('11 维度量只有 3 个位置维有物理容差；椭球为视觉压缩示意（Z 轴压缩显示）', 10, h - 10);
    // 增益条
    const bx = w - 112, by = 24;
    g.fillStyle = '#64748b'; g.font = '9px ui-monospace,monospace';
    g.fillText('自然梯度增益', bx, by - 8);
    const labels = ['XY', 'Z'];
    [gains[0], gains[2]].forEach((v, i) => {
      const bw = 70, yy = by + i * 22;
      g.fillStyle = '#1e293b'; g.fillRect(bx, yy, bw, 8);
      g.fillStyle = i ? '#fbbf24' : '#22d3ee'; g.fillRect(bx, yy, Math.max(1.5, bw * Math.min(1, v)), 8);
      g.fillStyle = '#cbd5e1'; g.fillText(labels[i] + ' ' + (+v).toFixed(4), bx + bw + 5, yy + 7);
    });
  }

  function drawMetric(m) {
    const cv = $('mMetric'), {g, w, h} = setupCanvas(cv);
    g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
    const n = 11, padL = 34, padT = 16, cell = Math.min((w - padL - 12) / n, (h - padT - 18) / n);
    const ws = m.raw_weights || [], gd = m.ginv_diag || [];
    const maxW = Math.max.apply(null, ws.concat([1]));
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      const x = padL + j * cell, y = padT + i * cell;
      if (i === j) {
        const v = ws[i] || 0, a = 0.15 + 0.85 * (v / maxW);
        g.fillStyle = i < 3 ? 'rgba(34,211,238,' + a.toFixed(2) + ')' : 'rgba(100,116,139,' + (0.2 + a * 0.5).toFixed(2) + ')';
      } else g.fillStyle = 'rgba(30,41,59,.35)';
      g.fillRect(x, y, cell - 1, cell - 1);
    }
    g.font = '8px ui-monospace,monospace'; g.fillStyle = '#64748b';
    ['x','y','z','t','fx','fy','fz','σr','σa','cf','c'].forEach((s, i) => {
      g.fillText(s, padL + i * cell + cell / 2 - 5, padT + n * cell + 10);
    });
    g.fillStyle = '#7dd3fc'; g.font = '9px ui-monospace,monospace';
    g.fillText('对角 g：x/y/z 物理权重，其余中性 1.0 · cond=' + m.cond + ' · PD=' + m.positive_definite, padL, 11);
    g.fillStyle = '#64748b';
    g.fillText('max=' + maxW.toFixed(1), w - 60, h - 5);
  }

  function dimRange(k, d) {
    const w = d.metric.raw_weights || [], sr = d.metric.raw_weights[0] ? Math.sqrt(1 / d.metric.raw_weights[0]) : 0.3,
      sa = d.metric.raw_weights[2] ? Math.sqrt(1 / d.metric.raw_weights[2]) : 6.0;
    if (k < 3) return 3.5 / Math.sqrt(w[k] || 1);
    if (k < 7) return 3.5;
    if (k === 7) return 0.35;
    if (k === 8) return 3.5;
    if (k === 9) return 1;
    return 1;
  }
  function sliceValue(k, d) {
    const v = d.state_11d.values[k];
    if (v !== null) return v;
    if (k === 7) return d.metric.raw_weights[0] ? Math.sqrt(1 / d.metric.raw_weights[0]) : 0.3;
    if (k === 8) return d.metric.raw_weights[2] ? Math.sqrt(1 / d.metric.raw_weights[2]) : 6.0;
    return 0;
  }
  function trajSliceVal(p, k, d) {
    if (k <= 2) return p.pos[k];
    if (k === 3) return p.t;
    if (k >= 4 && k <= 6) return (p.force_xyz || [0, 0, 0])[k - 4];
    if (k === 7) return d.metric.raw_weights[0] ? Math.sqrt(1 / d.metric.raw_weights[0]) : 0.3;
    if (k === 8) return d.metric.raw_weights[2] ? Math.sqrt(1 / d.metric.raw_weights[2]) : 6.0;
    return null;
  }
  function drawEllWhy(d) {
    const ww = d.metric.raw_weights || [];
    const sr = ww[0] ? Math.sqrt(1 / ww[0]) : 0.3;
    const sa = ww[2] ? Math.sqrt(1 / ww[2]) : 6.0;
    // 图1: 2D 截面 XY 圆 + XZ 真比例针状椭圆
    {
      const cv = $('ellWhy2d'); if (!cv) return;
      const {g, w, h} = setupCanvas(cv);
      g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
      g.strokeStyle = '#1e2d3f'; g.lineWidth = 1;
      g.beginPath(); g.moveTo(w / 2, 10); g.lineTo(w / 2, h - 10); g.stroke();
      g.fillStyle = '#7dd3fc'; g.font = '10px ui-monospace,monospace'; g.textAlign = 'left';
      g.fillText('二维截面：单位球 ∩ 切面 = 椭圆', 10, 15);
      // XY 面板（圆）
      const cx1 = w * 0.25, cy = h * 0.52, R1 = Math.min(42, h * 0.23);
      g.strokeStyle = 'rgba(148,163,184,.35)';
      g.beginPath(); g.moveTo(cx1 - R1 - 14, cy); g.lineTo(cx1 + R1 + 14, cy); g.stroke();
      g.beginPath(); g.moveTo(cx1, cy - R1 - 14); g.lineTo(cx1, cy + R1 + 14); g.stroke();
      g.fillStyle = 'rgba(34,211,238,.14)'; g.beginPath(); g.arc(cx1, cy, R1, 0, 7); g.fill();
      g.strokeStyle = '#22d3ee'; g.lineWidth = 1.6; g.beginPath(); g.arc(cx1, cy, R1, 0, 7); g.stroke();
      g.fillStyle = '#cbd5e1'; g.font = '10px ui-monospace,monospace'; g.textAlign = 'center';
      g.fillText('X-Y 切面', cx1, 34);
      g.fillStyle = '#94a3b8'; g.font = '9px ui-monospace,monospace';
      g.fillText('σr × σr', cx1, cy + R1 + 24);
      g.fillText('= 0.3 × 0.3 mm', cx1, cy + R1 + 36);
      g.fillText('圆（XY 各向同性）', cx1, h - 7);
      // XZ 面板（真比例 1:20）
      const cx2 = w * 0.72, Rz = Math.min(66, h * 0.33), Rx = Math.max(2, Rz * sr / sa);
      g.strokeStyle = 'rgba(148,163,184,.35)';
      g.beginPath(); g.moveTo(cx2 - 42, cy); g.lineTo(cx2 + 42, cy); g.stroke();
      g.beginPath(); g.moveTo(cx2, cy - Rz - 10); g.lineTo(cx2, cy + Rz + 10); g.stroke();
      g.fillStyle = 'rgba(34,211,238,.18)'; g.beginPath(); g.ellipse(cx2, cy, Rx, Rz, 0, 0, 7); g.fill();
      g.strokeStyle = '#22d3ee'; g.lineWidth = 1.6; g.beginPath(); g.ellipse(cx2, cy, Rx, Rz, 0, 0, 7); g.stroke();
      // 放大 XY 截面指示
      g.strokeStyle = 'rgba(148,163,184,.5)'; g.setLineDash([2, 2]);
      g.beginPath(); g.arc(cx2, cy, 22, 0, 7); g.stroke(); g.setLineDash([]);
      g.strokeStyle = '#fbbf24'; g.beginPath(); g.moveTo(cx2 + 24, cy - 18); g.lineTo(cx2 + 42, cy - 30); g.stroke();
      g.fillStyle = '#fbbf24'; g.font = '8px ui-monospace,monospace'; g.textAlign = 'left';
      g.fillText('放大看 XY', cx2 + 27, cy - 32);
      g.fillStyle = '#cbd5e1'; g.font = '10px ui-monospace,monospace'; g.textAlign = 'center';
      g.fillText('X-Z 切面（真实比例 1:20）', cx2, 34);
      g.fillStyle = '#94a3b8'; g.font = '9px ui-monospace,monospace';
      g.fillText('σr × σa = 0.3 × 6 mm', cx2, h - 20);
      g.fillText('针状椭圆：Z 轴半轴是 XY 的 20 倍', cx2, h - 7);
    }
    // 图2: 3D 针状椭球
    {
      const cv = $('ellWhy3d'); if (!cv) return;
      const {g, w, h} = setupCanvas(cv);
      g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
      g.fillStyle = '#7dd3fc'; g.font = '10px ui-monospace,monospace'; g.textAlign = 'left';
      g.fillText('3D 物理子流形：单位椭球（真实 20:1）', 10, 15);
      const cx = w * 0.5, cy = h * 0.52, Rz = Math.min(68, h * 0.33), Rx = Math.max(2.5, Rz * sr / sa);
      // 轴
      g.strokeStyle = 'rgba(148,163,184,.45)'; g.lineWidth = 1;
      g.beginPath(); g.moveTo(cx, cy - Rz - 16); g.lineTo(cx, cy + Rz + 16); g.stroke();
      g.beginPath(); g.moveTo(cx - 58, cy); g.lineTo(cx + 58, cy); g.stroke();
      g.fillStyle = '#94a3b8'; g.font = '9px ui-monospace,monospace';
      g.fillText('Z (σa=6mm)', cx + 5, cy - Rz - 8);
      g.fillText('X/Y (σr=0.3mm)', cx + 30, cy + 12);
      // 椭球轮廓（纵向针状）
      g.strokeStyle = '#22d3ee'; g.lineWidth = 1.5;
      g.beginPath(); g.ellipse(cx, cy, Rx, Rz, 0, 0, 7); g.stroke();
      // 水平截面环
      for (const q of [-0.72, -0.35, 0, 0.35, 0.72]) {
        const z0 = q * Rz, rr = Rx * Math.sqrt(Math.max(0, 1 - q * q));
        const tilt = rr * 0.35;
        g.strokeStyle = 'rgba(125,211,252,.42)'; g.lineWidth = 0.9;
        g.beginPath(); g.ellipse(cx, cy - z0, Math.max(1, rr + 2), Math.max(0.8, rr * 0.35 + 1), 0, 0, 7); g.stroke();
      }
      // XY 截面放大圆
      const ox = w * 0.82, oy = h * 0.68, rr2 = Math.min(24, h * 0.13);
      g.fillStyle = 'rgba(34,211,238,.15)'; g.beginPath(); g.arc(ox, oy, rr2, 0, 7); g.fill();
      g.strokeStyle = '#22d3ee'; g.lineWidth = 1.3; g.beginPath(); g.arc(ox, oy, rr2, 0, 7); g.stroke();
      g.fillStyle = '#fbbf24'; g.font = '8px ui-monospace,monospace'; g.textAlign = 'center';
      g.fillText('XY 放大', ox, oy - rr2 - 6);
      g.textAlign = 'left';
      g.fillStyle = '#94a3b8'; g.font = '9px ui-monospace,monospace';
      g.fillText('半轴: X=0.3, Y=0.3, Z=6 mm', 10, h - 9);
      g.fillStyle = '#fbbf24';
      g.fillText('不是球 / 不是 CY 曲面', 10, h - 22);
    }
    // 图3: 等势面同心椭圆
    {
      const cv = $('ellWhyLevel'); if (!cv) return;
      const {g, w, h} = setupCanvas(cv);
      g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
      g.fillStyle = '#7dd3fc'; g.font = '10px ui-monospace,monospace'; g.textAlign = 'left';
      g.fillText('等势面 V = 0.5·ΔᵀgΔ = const → 切片上是一族同心椭圆（这就是切面里的同心圈）', 10, 15);
      const cx = w * 0.5, cy = h * 0.56, pw = w * 0.72, ph = h * 0.62;
      // 背景势场热力
      const cols = 46, rows = 22, cw = pw / cols, ch = ph / rows;
      for (let iy = 0; iy < rows; iy++) for (let ix = 0; ix < cols; ix++) {
        const dx = ((ix + 0.5) / cols - 0.5) * 2, dz = ((iy + 0.5) / rows - 0.5) * 2;
        const t = Math.min(1, 0.5 * (dx * dx * 11.111 + dz * dz * 0.0278) / 1.2);
        g.fillStyle = 'rgba(56,132,255,' + (0.05 + 0.28 * t * t).toFixed(3) + ')';
        g.fillRect(cx - pw / 2 + ix * cw, cy - ph / 2 + iy * ch, cw + 0.5, ch + 0.5);
      }
      // 等值椭圆（按 σr:σa 真实比例 1:20 就太细，这里按屏幕尺度显示同一族椭圆）
      const rx0 = pw * 0.24, rz0 = ph * 0.24;
      const lvls = [0.25, 0.5, 1, 2];
      lvls.forEach((lv, k) => {
        const s = Math.sqrt(lv);
        g.strokeStyle = lv === 1 ? 'rgba(226,232,240,.9)' : 'rgba(125,211,252,.45)';
        g.lineWidth = lv === 1 ? 1.5 : 1;
        g.setLineDash(lv === 1 ? [4, 3] : []);
        g.beginPath(); g.ellipse(cx, cy, Math.max(2, rx0 * s), Math.max(2, rz0 * s), 0, 0, 7); g.stroke();
      });
      g.setLineDash([]);
      g.fillStyle = '#94a3b8'; g.font = '9px ui-monospace,monospace';
      g.fillText('单位椭圆 V=0.5（虚线）· 半轴比 σr:σa = 0.3:6 = 1:20', 10, h - 8);
      g.fillStyle = '#eef2f7'; g.beginPath(); g.arc(cx, cy, 3.5, 0, 7); g.fill();
    }
  }

  function renderSlice(d) {
    const cv = $('cySlice'), {g, w, h} = setupCanvas(cv);
    g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
    const labels = d.state_11d.labels;
    const ia = +($('slA').value || 2), ib = +($('slB').value || 0);
    if (ia === ib) {
      g.fillStyle = '#f87171'; g.font = '12px ui-monospace,monospace'; g.textAlign = 'left';
      g.fillText('切面必须选两个不同维度（同一维切两次会退化成 Δx=Δx 的直线，画面上的同心环只是重复轴伪影）', 24, h / 2);
      $('slInfo').textContent = '切面必须选择两个不同维度；已阻止 (x, x) 这类退化切面。';
      return;
    }
    g.textAlign = 'left';
    const A = Math.min(ia, ib), B = Math.max(ia, ib);
    const wa = d.metric.raw_weights[A] || 1, wb = d.metric.raw_weights[B] || 1;
    const ra = dimRange(A, d), rb = dimRange(B, d);
    const ca = sliceValue(A, d), cb = sliceValue(B, d);
    const padL = 46, padR = 16, padT = 22, padB = 34;
    const pw = w - padL - padR, ph = h - padT - padB;
    const cx = padL + pw / 2, cy = padT + ph / 2;
    function S(a, b) {
      return [cx + (a - ca) / ra * (pw / 2), cy - (b - cb) / rb * (ph / 2)];
    }
    // 势场热力图（沿切面二维：V = 0.5*(wA*dA^2 + wB*dB^2)）
    const cols = 40, rows = 28;
    const cw = pw / cols, ch = ph / rows;
    let vmax = 0;
    const grid = [];
    for (let iy = 0; iy < rows; iy++) for (let ix = 0; ix < cols; ix++) {
      const a = ca + ((ix + 0.5) / cols - 0.5) * 2 * ra, b = cb - ((iy + 0.5) / rows - 0.5) * 2 * rb;
      const v = 0.5 * (wa * (a - ca) * (a - ca) + wb * (b - cb) * (b - cb));
      vmax = Math.max(vmax, v); grid.push(v);
    }
    let q = 0;
    for (let iy = 0; iy < rows; iy++) for (let ix = 0; ix < cols; ix++) {
      const t = Math.max(0, Math.min(1, grid[q++] / (vmax || 1)));
      const al = 0.06 + 0.38 * t * t;
      g.fillStyle = 'rgba(56,132,255,' + al.toFixed(3) + ')';
      g.fillRect(padL + ix * cw, padT + iy * ch, cw + 0.5, ch + 0.5);
    }
    // 度规同心椭圆（g 单位球切面）
    for (let lv = 1; lv <= 4; lv++) {
      const s = lv / 2;
      const rxa = Math.sqrt(s / wa) / ra * (pw / 2), ryb = Math.sqrt(s / wb) / rb * (ph / 2);
      g.strokeStyle = lv === 2 ? 'rgba(226,232,240,.85)' : 'rgba(125,211,252,.32)';
      g.lineWidth = lv === 2 ? 1.4 : 1;
      g.setLineDash(lv === 2 ? [4, 3] : []);
      g.beginPath(); g.ellipse(cx, cy, Math.max(1, rxa), Math.max(1, ryb), 0, 0, Math.PI * 2); g.stroke();
      g.setLineDash([]);
    }
    // 轨迹切面投影（契约轨迹窗口内）
    const hmi = ST.hmi || [];
    let inWin = 0, lastQ = null;
    for (let i = 0; i < hmi.length; i++) {
      const p = hmi[i];
      const va = trajSliceVal(p, A, d), vb = trajSliceVal(p, B, d);
      if (va === null || vb === null) continue;
      if (Math.abs(va - ca) > ra || Math.abs(vb - cb) > rb) { lastQ = null; continue; }
      const q2 = S(va, vb); inWin++;
      if (lastQ) {
        g.strokeStyle = 'rgba(148,163,184,.28)'; g.lineWidth = 0.8;
        g.beginPath(); g.moveTo(lastQ[0], lastQ[1]); g.lineTo(q2[0], q2[1]); g.stroke();
      }
      lastQ = q2;
    }
    // 轴 + 刻度
    g.strokeStyle = 'rgba(148,163,184,.45)'; g.lineWidth = 1;
    g.beginPath(); g.moveTo(padL, cy); g.lineTo(w - padR, cy); g.stroke();
    g.beginPath(); g.moveTo(cx, padT); g.lineTo(cx, h - padB); g.stroke();
    g.fillStyle = '#64748b'; g.font = '9px ui-monospace,monospace'; g.textAlign = 'left';
    g.fillText(labels[A] + '  ±' + ra.toFixed(3), 8, padT + 12);
    g.save(); g.translate(12, padT + 26); g.rotate(-Math.PI / 2); g.fillText(labels[B] + '  ±' + rb.toFixed(3), 0, 0); g.restore();
    g.fillStyle = '#7dd3fc'; g.font = '10px ui-monospace,monospace';
    g.fillText('切面 (' + labels[A] + ', ' + labels[B] + ') · 虚线=单位度规椭圆 g(Δ)=1 · 当前点 Δ=0 · 轨迹窗口内 ' + inWin + ' 点', padL + 6, 15);
    // 当前点
    const c0 = S(ca, cb);
    g.fillStyle = '#eef2f7'; g.beginPath(); g.arc(c0[0], c0[1], 4.5, 0, 7); g.fill();
    g.strokeStyle = '#22d3ee'; g.lineWidth = 1.6; g.beginPath(); g.arc(c0[0], c0[1], 7.5, 0, 7); g.stroke();
    g.fillStyle = '#94a3b8'; g.font = '9px ui-monospace,monospace';
    g.fillText('Δ=0 (当前 11D 状态)', c0[0] + 9, c0[1] - 8);
    // 说明
    const phys = [A, B].every(k => k < 3);
    const note = '切面 (' + labels[A] + ', ' + labels[B] + ') · g=diag(' + wa + ', ' + wb + ') · ' +
      (phys ? '物理容差维：单位椭圆半径 = σ 轴（' + (A < 2 ? 'XY σr' : 'Z σa') + ' 等）' : '非物理/中性维：切面只展示度规尺度；势场主要在 x/y/z') +
      ' · 窗口内轨迹点 ' + inWin + ' · 两轴各自按 ±3.5σ 铺满画布（屏幕长宽比不代表物理比例；σ 真实比见数值）';
    $('slInfo').textContent = note;
  }

  function drawParallel(d) {
    const cv = $('pc11'), {g, w, h} = setupCanvas(cv);
    g.fillStyle = '#070d13'; g.fillRect(0, 0, w, h);
    const labels = d.state_11d.labels, vals = d.state_11d.values, prov = d.state_11d.provenance;
    const padL = 36, padR = 20, padT = 28, padB = 42, n = 11;
    const xs = []; for (let k = 0; k < n; k++) xs.push(padL + (w - padL - padR) * k / (n - 1));
    const y0 = padT, y1 = h - padB;
    const hmi = ST.hmi || [];
    let mins = Array(11).fill(1e9), maxs = Array(11).fill(-1e9);
    if (hmi.length) {
      for (const p of hmi) {
        for (let k = 0; k < 7; k++) { const v = trajSliceVal(p, k, d); if (v !== null) { mins[k] = Math.min(mins[k], v); maxs[k] = Math.max(maxs[k], v); } }
        for (let k = 7; k < 9; k++) { const v = trajSliceVal(p, k, d); if (v !== null) { mins[k] = Math.min(mins[k], v); maxs[k] = Math.max(maxs[k], v); } }
      }
    }
    const fixR = {0: [0, 1000], 1: [-500, 800], 2: [0, 200], 3: [0, 520], 4: [-20, 20], 5: [-20, 20], 6: [-20, 20], 7: [0, 1], 8: [0, 10], 9: [0, 1], 10: [0, 5]};
    const R = [];
    for (let k = 0; k < n; k++) {
      if (k < 9 && hmi.length && isFinite(mins[k]) && maxs[k] > mins[k]) {
        const span = maxs[k] - mins[k]; R.push([mins[k] - span * 0.05, maxs[k] + span * 0.05]);
      } else R.push(fixR[k]);
    }
    // 轴
    g.font = '9px ui-monospace,monospace';
    for (let k = 0; k < n; k++) {
      g.strokeStyle = 'rgba(100,116,139,.45)'; g.lineWidth = 1;
      g.beginPath(); g.moveTo(xs[k], y0); g.lineTo(xs[k], y1); g.stroke();
      g.fillStyle = k < 3 ? '#7dd3fc' : (k === 9 ? '#f87171' : '#64748b');
      const shortL = ['x','y','z','t','Fx','Fy','Fz','σr','σa','conf','cost'];
      g.fillText(shortL[k], xs[k] - 6, y1 + 15);
      if (k === 9) g.fillText('null', xs[k] - 7, y1 + 27);
    }
    function Y(k, v) {
      if (v === null || v === undefined) return null;
      const [lo, hi] = R[k];
      const t = Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1)));
      return y1 - t * (y1 - y0);
    }
    // 轨迹采样（前 7 维 + σ）
    const step = Math.max(1, Math.floor(hmi.length / 70));
    const nLines = hmi.length ? Math.ceil(hmi.length / step) : 0;
    for (let i = 0; i < hmi.length; i += step) {
      const p = hmi[i]; g.strokeStyle = 'rgba(100,116,140,.14)'; g.lineWidth = 0.7;
      let started = false; g.beginPath();
      for (let k = 0; k < n; k++) {
        const v = trajSliceVal(p, k, d); if (v === null) { started = false; continue; }
        const yy = Y(k, v); if (yy === null) { started = false; continue; }
        started ? g.lineTo(xs[k], yy) : g.moveTo(xs[k], yy); started = true;
      }
      g.stroke();
    }
    // 当前 11D 线
    g.strokeStyle = '#22d3ee'; g.lineWidth = 2.0; g.beginPath();
    let have = false, lastX = 0, lastY = 0;
    for (let k = 0; k < n; k++) {
      const yy = Y(k, vals[k]);
      if (yy === null) { have = false; continue; }
      if (have) g.lineTo(xs[k], yy); else g.moveTo(xs[k], yy);
      have = true; lastX = xs[k]; lastY = yy;
      g.fillStyle = k < 3 ? '#67e8f9' : '#cbd5e1';
      g.beginPath(); g.arc(xs[k], yy, 2.8, 0, 7); g.fill();
      g.fillStyle = '#94a3b8'; g.font = '8.5px ui-monospace,monospace';
      g.fillText(vals[k] === null ? 'null' : (typeof vals[k] === 'number' ? (+vals[k]).toFixed(2) : vals[k]), xs[k] - 11, Math.max(y0 - 4, yy - 5));
    }
    g.stroke();
    g.fillStyle = '#7dd3fc'; g.font = '10px ui-monospace,monospace'; g.textAlign = 'left';
    g.fillText('11D 平行坐标 · 当前选点 i=' + d.point_index + ' · 灰线 = ' + nLines + ' 个采样时刻的 11D 状态（每条灰线是一个时刻，不是相关连线）', padL, 15);
  }

  function render11(d) {
    ST.lastD = d;
    const labels = d.state_11d.labels, vals = d.state_11d.values, prov = d.state_11d.provenance;
    const w = d.metric.raw_weights || [], maxW = Math.max.apply(null, w.concat([1]));
    let html = '';
    for (let k = 0; k < labels.length; k++) {
      const v = vals[k], pv = prov[k] || '';
      const col = pv.indexOf('absent') === 0 ? '#ef4444' : (pv.indexOf('configured') === 0 ? '#fbbf24' : (k < 3 ? '#22d3ee' : '#64748b'));
      const active = k < 3;
      const bw = Math.max(2, 100 * (w[k] || 0) / maxW);
      html += '<tr style="' + (active ? '' : 'opacity:.72') + '"><td class="dim">' + k + ' · ' + labels[k] + '</td>' +
        '<td class="val">' + (v === null ? '<span style="color:#ef4444">null</span>' : v) + '</td>' +
        '<td class="bar"><i style="width:' + bw.toFixed(1) + '%;background:' + col + '"></i></td>' +
        '<td class="pv">' + pv.replace('measured:', '实测·').replace('derived:', '派生·').replace('configured:', '配置·').replace('absent:', '缺省·') + '</td></tr>';
    }
    $('m11body').innerHTML = html;
    const p = d.potential, tb = d.tolerance_band;
    $('mfInfo').innerHTML = '选点 → 最近契约点 i=' + d.point_index + ' · t=' + d.t_s + 's · 第' + (d.step_id + 1) + '步 ' + (d.kind || '') + ' · ' +
      'Φ=' + p.phi.toFixed(3) + '（吸引 ' + p.phi_attract.toFixed(3) + ' + 斥力 ' + p.phi_repel.toFixed(3) + '） · 最近障碍 ' + p.nearest_box.id +
      ' d=' + p.nearest_box.d_mm + 'mm F=' + p.nearest_box.force_n + 'N · 误差 [' + tb.err_mm.join(', ') + ']mm · in_tolerance=' + tb.in_tolerance +
      '<br>自然梯度方向 δ=[' + p.descent_xyz.map(x => (+x).toFixed(3)).join(', ') + '] → 限幅后 ' + p.step_clipped_mm + ' mm/拍';
    drawEllipsoid(d.metric.raw_weights[0] ? Math.sqrt(1 / d.metric.raw_weights[0]) : 0.3,
                  d.metric.raw_weights[2] ? Math.sqrt(1 / d.metric.raw_weights[2]) : 6.0,
                  w.map(v => v / maxW));
    drawMetric(d.metric);
    const selA = $('slA'), selB = $('slB');
    if (!selA.options.length) {
      labels.forEach((lab, k) => {
        const o1 = document.createElement('option'); o1.value = k; o1.textContent = k + ' · ' + lab; selA.appendChild(o1);
        const o2 = document.createElement('option'); o2.value = k; o2.textContent = k + ' · ' + lab; selB.appendChild(o2);
      });
      selA.value = 2; selB.value = 0;
      selA.onchange = () => { if (selA.value === selB.value) selB.value = String((+selA.value + 1) % labels.length); ST.lastD && renderSlice(ST.lastD); };
      selB.onchange = () => { if (selA.value === selB.value) selA.value = String((+selB.value + 1) % labels.length); ST.lastD && renderSlice(ST.lastD); };
    }
    renderSlice(d);
    drawParallel(d);
    drawEllWhy(d);
  }

  async function findNearestHmi(xyz) {
    if (!ST.hmi.length) return 0;
    let bi = 0, bd = 1e18;
    for (let i = 0; i < ST.hmi.length; i += 2) {
      const p = ST.hmi[i].pos;
      const d = (p[0] - xyz[0]) ** 2 + (p[1] - xyz[1]) ** 2 + (p[2] - xyz[2]) ** 2;
      if (d < bd) { bd = d; bi = ST.hmi[i].i; }
    }
    return bi;
  }
  async function selectPoint() {
    const cur = ST.traj[ST.sel]; if (!cur) return;
    $('mfPt').textContent = '#' + ST.sel + ' s=' + cur.s.toFixed(1) + 'mm';
    drawScene();
    try {
      const idx = await findNearestHmi([cur.x, cur.y, cur.z]);
      const d = await jget(API + '/debug/state?i=' + idx + '&side=' + ((ST.scene.meta && ST.scene.meta.side) || 'R'));
      if (d && d.state_11d) render11(d);
    } catch (e) { $('mfInfo').textContent = 'debug/state 失败: ' + e.message; }
  }

  function pickWideTask(tasks) {
    // 用场景契约里真实搬运任务的起终点（起点=料盘槽位、终点=方盘槽位），跨度大，n 型安全通道才按真实比例展开
    let best = null, bestD = -1;
    for (const t of tasks || []) {
      if (t.kind !== 'mod' || !t.start || !t.attractor) continue;
      const d = Math.hypot(t.attractor.x - t.start.x, t.attractor.y - t.start.y);
      if (d > bestD) { bestD = d; best = t; }
    }
    return best;
  }
  async function initMf() {
    try {
      $('mfInfo').textContent = '加载 /scene 与 /plan…';
      ST.scene = await jget(API + '/scene');
      ST.hmi = (ST.scene.trajectory_stream && ST.scene.trajectory_stream.points) || [];
      ST.task = pickWideTask((ST.scene.dynamic_schedule && ST.scene.dynamic_schedule.tasks) || []);
      if (!ST.task) throw new Error('/scene 没有 mod 搬运任务');
      const s0 = ST.task.start, g0 = ST.task.attractor;
      // 方位角对齐起终点方向：等轴测默认视角会把 n 型通道压成竖直窄条，对齐后通道横向展开、跨度看得清
      const ddx = g0.x - s0.x, ddy = g0.y - s0.y;
      if (Math.hypot(ddx, ddy) > 1e-6) YAW = Math.atan2(-ddy, ddx);
      const cfg = await jpost('/constraints', {task_id: 'MANIFOLD-VIS', sigma_radial: 0.3, sigma_axial: 6.0, cost_weight: 1.0, max_velocity: 300});
      const pl = await jpost('/plan', {config_id: cfg.config_id,
        start_pose: {x: s0.x, y: s0.y, z: s0.z, qw: 1, qx: 0, qy: 0, qz: 0},
        goal_pose: {x: g0.x, y: g0.y, z: g0.z, qw: 1, qx: 0, qy: 0, qz: 0},
        up_mm: 50, env_mm: 20});
      ST.plan = pl; ST.traj = (pl.trajectory || []).filter(p => p.x !== undefined);
      if (!ST.traj.length) throw new Error('plan 没有 trajectory');
      ST.ready = true;
      const rg = $('mfRange'); rg.max = ST.traj.length - 1; rg.value = Math.floor(ST.traj.length * 0.35);
      ST.sel = +rg.value;
      rg.oninput = () => { ST.sel = +rg.value; selectPoint(); };
      drawScene(); await selectPoint();
      const span = Math.hypot(g0.x - s0.x, g0.y - s0.y);
      const geo0 = (ST.scene.static_terrain && ST.scene.static_terrain.geometry) || [];
      const gtray = geo0.find(q => q.kind === 'tray' && Math.abs(g0.x - q.rect[0]) <= q.rect[2] / 2 && Math.abs(g0.y - q.rect[1]) <= q.rect[3] / 2);
      const gslot0 = geo0.find(q => q.kind === 'slot' && Math.abs(g0.x - q.rect[0]) <= q.rect[2] / 2 && Math.abs(g0.y - q.rect[1]) <= q.rect[3] / 2);
      $('mfInfo').innerHTML = '场景任务 step ' + ST.task.step_id + ' (' + ST.task.kind + '/' + ST.task.phase + ') · 起点 (' +
        s0.x.toFixed(1) + ', ' + s0.y.toFixed(1) + ', ' + s0.z.toFixed(1) + ') → 终点 (' + g0.x.toFixed(1) + ', ' + g0.y.toFixed(1) + ', ' + g0.z.toFixed(1) +
        ') · 起点→终点 XY 跨度 ' + span.toFixed(1) + 'mm · 终点落在 ' + (gtray ? gtray.id + ' 方盘' : '未找到 tray') +
        (gslot0 ? ' / 落槽 ' + gslot0.id : '') + '<br>安全管道 <b>' + pl.corridor_id + '</b> · status=' + pl.status + ' · 长度 ' +
        (pl.metrics ? pl.metrics.length_mm : '—') + 'mm · 最小净空 ' + (pl.metrics ? pl.metrics.min_clearance_mm : '—') + 'mm · 包络 20mm<br>' + $('mfInfo').innerHTML;
    } catch (e) {
      $('mfInfo').innerHTML = '<span style="color:#f87171">流形几何可视化加载失败: ' + e.message + '</span>';
    }
  }
  window.addEventListener('resize', () => { if (ST.ready) { drawScene(); } });
  setTimeout(initMf, 450);
})();
</script></div></body></html>"""


# ════════════════════════════════════════════════════════════════════════
# 统一场景契约 (Unified Manifold Scene Contract)
#   meta / static_terrain{geometry,obstacles} / dynamic_schedule{tasks}
#   / trajectory_stream{points}
# 一次性预算 + 内存缓存 (源文件变动或 TTL 到期才重建), HTTP 只做序列化拷贝
# ════════════════════════════════════════════════════════════════════════
import gzip as _gzip
import time as _time

_CC = {"key": None, "js": None, "gz": None, "meta": None, "built_ms": None, "t": 0.0}


def _color_hint(f):
    if f <= 0.05:
        return "#22d3ee"
    if f < 6.0:
        return "#38bdf8"
    if f < 12.0:
        return "#fbbf24"
    return "#ef4444"


def _src_sig(side):
    """源指纹: plan/scene 文件 mtime+size (变了就重建)"""
    import os as _os
    sig = [side]
    for f in ("zmax_data/space_tray/plan.json", "zmax_data/space_tray/scene.json",
              "zmax_data/tray/plan.json", "tools/space_tray_scene_page.py"):
        try:
            st = _os.stat(f)
            sig.append((f, int(st.st_mtime), st.st_size))
        except OSError:
            sig.append((f, 0, 0))
    return tuple(sig)


def contract_payload(side="R", rebuild=False):
    """返回统一契约的 dict (带缓存元信息)"""
    import space_manifold_hmi_page as HMI
    key = _src_sig(side)
    if (not rebuild) and _CC["key"] == key and _CC["js"] is not None:
        return _CC
    if rebuild:
        HMI._CACHE.clear()
    t0 = _time.time()
    flat = HMI.series_payload(side=side)

    def r1(v):
        return round(float(v), 2)

    # ---- 几何 (带稳定 id + parent)
    geo, cnt = [], {}
    for r in flat["geo"]:
        k = r["kind"]
        cnt[k] = cnt.get(k, 0) + 1
        gid = {"table": "t1", "cart": "cart1"}.get(k) or "%s_%d" % (k, cnt[k])
        if k == "slot":
            gid = "slot_%s_%02d" % (r.get("tray", "?"), cnt[k])
        item = {"id": gid, "kind": k, "rect": [r1(r["x"]), r1(r["y"]), r1(r["w"]), r1(r["d"])]}
        if r.get("tray"):
            item["parent"] = r["tray"]
        geo.append(item)

    # ---- 障碍 (排斥山)
    obs = [{"id": "obs_%d" % (i + 1), "center": [r1(o[0]), r1(o[1])],
            "half_size": [r1(o[2]), r1(o[3])], "type": "module"}
           for i, o in enumerate(flat["obstacles"])]

    # ---- 时间表 (任务 + 引力坑)
    tasks = [{"step_id": g["k"], "kind": g["kind"], "phase": g["phase"], "what": g.get("what"),
              "t_start": round(g["t0"], 3), "t_end": round(g["t1"], 3), "rot_deg": g.get("rot_deg"),
              "start": {"x": g["start"][0], "y": g["start"][1], "z": g["start"][2]},
              "attractor": {"x": g["goal"][0], "y": g["goal"][1], "z": g["goal"][2]}}
             for g in flat["gantt"]]

    # ---- 轨迹流 (每点自带颜色标注)
    pts = []
    for i, t in enumerate(flat["t"]):
        f = flat["f_n"][i]
        pts.append({"i": i, "t": round(t, 3), "pos": [r1(v) for v in flat["xyz"][i]],
                    "step_id": flat["step"][i], "force_normal": round(f, 3),
                    "force_xyz": [round(x, 3) for x in flat["f_xyz"][i]],
                    "dmin": round(flat["dmin_mm"][i], 2), "color_hint": _color_hint(f)})

    c = {
        "meta": {
            "timestamp": round(_time.time(), 1),
            "iso": _time.strftime("%Y-%m-%d %H:%M:%S"),
            "side": side,
            "sampling_rate_hz": flat["fps"],
            "n_points": len(pts), "n_tasks": len(tasks),
            "n_geometry": len(geo), "n_obstacles": len(obs),
            "t_total_s": round(flat["t_total_s"], 2), "uph": flat["uph"],
            "env_mm": flat["env_mm"], "gate_mm": flat["gate_mm"],
            "view": {"x_min": flat["view"]["x0"], "x_max": flat["view"]["x1"],
                     "y_min": flat["view"]["y0"], "y_max": flat["view"]["y1"]},
            "world": {"x_min": flat["world"]["x0"], "x_max": flat["world"]["x1"],
                      "y_min": flat["world"]["y0"], "y_max": flat["world"]["y1"]},
            "stats": flat["stats"],
            "src": flat["src"],
            "contract": "meta / static_terrain{geometry,obstacles} / dynamic_schedule{tasks} / trajectory_stream{points}",
        },
        "static_terrain": {"geometry": geo, "obstacles": obs},
        "dynamic_schedule": {"tasks": tasks},
        "trajectory_stream": {"sampling_rate_hz": flat["fps"], "n_points": len(pts), "points": pts},
    }

    js = json.dumps(c, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    # 必须是 gzip 封装: zlib.compress 出来是 zlib 流 (x9c), 浏览器会 Failed to fetch
    _CC.update(key=key, js=js, gz=_gzip.compress(js, 6), meta=c["meta"],
               built_ms=round((_time.time() - t0) * 1000, 1), t=_time.time())
    return _CC


def contract_json(side="R", gzip_ok=False, rebuild=False):
    """返回 (bytes, meta, encoding) —— 已预算好的字节, 不重复序列化"""
    st = contract_payload(side=side, rebuild=rebuild)
    return (st["gz"] if gzip_ok else st["js"]), st["meta"], ("gzip" if gzip_ok else "identity")


def contract_summary(side="R"):
    st = contract_payload(side=side)
    m = dict(st["meta"])
    m["bytes"] = len(st["js"])
    m["gzip_bytes"] = len(st["gz"])
    m["built_ms"] = st["built_ms"]
    m["cache_age_s"] = round(_time.time() - st["t"], 1)
    return m



# ════════════════════════════════════════════════════════════════════════
# 11D 调试接口：输出状态向量、逐分量 provenance 与派生量。
#   GET /space/manifold/api/v1/manifold/debug/state?i=1184&side=R
# 定义：Φ = 0.5[(Δx/σr)²+(Δy/σr)²+(Δz/σa)²] + Σ_k 0.5·(18·max(0,1-d_k/gate))²，
#       ∇Φ 采用中心差分 h=0.5mm，自然梯度 δ = g⁻¹∇Φ（与 metric_field.py 同式）。
# ════════════════════════════════════════════════════════════════════════
def _metric_field(dim, weights):
    import os as _os, sys as _sys
    _root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    _src = _os.path.join(_root, "src")
    if _src not in _sys.path:
        _sys.path.insert(0, _src)
    from lerobot.manifold.core.metric_field import MetricField, MODE_DIAG
    return MetricField(dim=dim, scale=1.0, mode=MODE_DIAG, diag=weights)


def _box_dist(xyz, obs):
    """到 432 个模块盒面的距离 (盒半尺寸 Minkowski), 返回 (n,) 距离"""
    import numpy as _np
    c = _np.array([[o["center"][0], o["center"][1]] for o in obs], float)
    hs = _np.array([[o["half_size"][0], o["half_size"][1]] for o in obs], float)
    dxy = _np.abs(_np.array([xyz[0], xyz[1]], float)[None, :] - c) - hs
    dxy = _np.maximum(dxy, 0.0)
    dz = _np.maximum(abs(float(xyz[2]) - 31.0) - 5.0, 0.0)   # 模块 10mm 高 (z 26..36), 要扣半高
    return _np.sqrt((dxy ** 2).sum(1) + dz ** 2)


def debug_state(i=1184, side="R"):
    import numpy as _np
    import space_manifold_hmi_page as HMI
    flat = HMI.series_payload(side=side)
    n = len(flat["t"])
    i = max(0, min(int(i), n - 1))
    obs = [{"center": [o[0], o[1]], "half_size": [o[2], o[3]]} for o in flat["obstacles"]]
    gate = float(flat["gate_mm"])
    xyz = [float(v) for v in flat["xyz"][i]]
    tk = flat["gantt"][flat["step"][i]]
    att = [float(v) for v in tk["goal"]]
    conf = _CFG[list(_CFG.keys())[-1]] if _CFG else {}
    sr = float(conf.get("sigma_radial") or 0.3)
    sa = float(conf.get("sigma_axial") or 6.0)

    L = 50.0                                 # 路径吸引尺度 (mm): Δ 用 L 归一, 不与容差 σ 混

    def phi_at(p):
        dx, dy, dz2 = p[0] - att[0], p[1] - att[1], p[2] - att[2]
        att_term = 0.5 * (dx * dx + dy * dy + dz2 * dz2) / (L * L)
        d = _box_dist(p, obs)
        rep = 0.5 * (_np.maximum(0.0, 18.0 * (1.0 - d / gate)) ** 2)
        return float(att_term + rep.sum()), float(att_term), rep, d

    phi, att_term, rep, dall = phi_at(xyz)
    h = 0.5
    dphi = []
    for k in range(3):
        pp, pm = list(xyz), list(xyz)
        pp[k] += h
        pm[k] -= h
        dphi.append((phi_at(pp)[0] - phi_at(pm)[0]) / (2 * h))
    near = int(_np.argmin(dall))
    e = [xyz[0] - att[0], xyz[1] - att[1], xyz[2] - att[2]]
    v_tube_raw = 0.5 * ((e[0] / sr) ** 2 + (e[1] / sr) ** 2 + (e[2] / sa) ** 2)
    e_cap = [max(-10 * sr, min(10 * sr, e[0])), max(-10 * sr, min(10 * sr, e[1])),
             max(-10 * sa, min(10 * sa, e[2]))]
    v_tube = 0.5 * ((e_cap[0] / sr) ** 2 + (e_cap[1] / sr) ** 2 + (e_cap[2] / sa) ** 2)

    # 11 维状态: 前面 7 维是物理量, 后面 4 维是约束/判据
    labels = ["x", "y", "z", "t", "fx", "fy", "fz", "sigma_radial", "sigma_axial", "confidence", "cost"]
    values = [xyz[0], xyz[1], xyz[2], float(flat["t"][i]),
              float(flat["f_xyz"][i][0]), float(flat["f_xyz"][i][1]), float(flat["f_xyz"][i][2]),
              sr, sa, None, float(flat["v"]["total"][i])]
    prov = ["measured:plan", "measured:plan", "measured:plan", "measured:plan",
            "derived:geometry", "derived:geometry", "derived:geometry",
            "configured:constraints", "configured:constraints",
            "absent:无真值(采集只有 pose/joint)", "derived:cost"]
    # 权重只对"有物理容差"的维给真值, 其余取中性 1.0 (不参与判据)
    w = [1.0 / sr ** 2, 1.0 / sr ** 2, 1.0 / sa ** 2, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    mf = _metric_field(11, w)
    st = [0.0 if v is None else float(v) for v in values]
    g = mf.g(st)
    gin = _np.linalg.inv(g)
    ev = _np.linalg.eigvalsh(g)
    dphi11 = [0.0] * 11
    dphi11[0], dphi11[1], dphi11[2] = dphi
    nat = mf.grad(st, dphi11)
    # 位置 3 维子块 (量纲一致的那一块) 也单独给
    g3 = g[:3, :3]
    nat3 = list(_np.linalg.solve(g3, _np.array(dphi, float)))     # g⁻¹∇Φ (梯度)
    des3 = [-v for v in nat3]                                     # δ = −g⁻¹∇Φ (下降/躲避方向)
    return 200, {
        "point_index": i, "side": side, "t_s": round(float(flat["t"][i]), 3),
        "step_id": int(flat["step"][i]), "kind": tk.get("kind"), "phase": tk.get("phase"),
        "attractor": {"x": att[0], "y": att[1], "z": att[2]},
        "state_11d": {"labels": labels,
                      "values": [None if v is None else round(float(v), 4) for v in values],
                      "provenance": prov,
                      "note": "confidence 无真值 → null, 度规里当中性维(权重 1.0), 不参与判据"},
        "metric": {"dim": 11, "mode": "diag",
                   "raw_weights": [round(x, 4) for x in w],
                   "g_diag": [round(float(v), 4) for v in _np.diag(g)],
                   "ginv_diag": [round(float(v), 4) for v in _np.diag(gin)],
                   "det_g": float(round(float(_np.linalg.det(g)), 6)),
                   "cond": float(round(float(ev.max() / max(ev.min(), 1e-12)), 2)),
                   "positive_definite": bool(ev.min() > 1e-12),
                   "src": "src/lerobot/manifold/core/metric_field.py (g = M·G, det G = 1)",
                   "note": "只有 x/y/z 三维有物理容差 (σr=%.2fmm, σa=%.2fmm); 其余维取中性 1.0, 不是测量值" % (sr, sa)},
        "tolerance_band": {"V_tube": round(float(v_tube), 3), "V_tube_unclamped": round(float(v_tube_raw), 1),
                           "in_tolerance": bool(abs(e[0]) <= sr and abs(e[1]) <= sr and abs(e[2]) <= sa),
                           "err_mm": [round(v, 2) for v in e],
                           "note": "σ 只用于容差判据; 位置误差超 10σ 时 V_tube 截断显示 (否则 1e6 级, 没信息量)"},
        "potential": {"phi": round(phi, 3),
                      "phi_attract": round(att_term, 3),
                      "phi_repel": round(float(rep.sum()), 3),
                      "nearest_box": {"id": "obs_%d" % (near + 1), "d_mm": round(float(dall[near]), 3),
                                      "force_n": round(float(min(18.0, 18.0 * max(0.0, 1.0 - dall[near] / gate))), 3)},
                      "gradient_xyz": [round(v, 4) for v in dphi],
                      "natural_grad_xyz": [round(float(v), 4) for v in nat3],
                      "natural_grad_full11": [round(float(v), 5) for v in nat],
                      "note": "自然梯度是**方向**; ginv_z 大是因为轴向容差松(σa=6mm), 不代表真要走 1.6m; 下发前被 rate_cap 2mm/拍 截断",
                      "descent_xyz": [round(float(v), 4) for v in des3],
                      "step_raw_mm": round(float(_np.linalg.norm(des3)), 4),
                      "step_clipped_mm": round(float(min(_np.linalg.norm(des3), RATE_CAP_MM)), 4),
                      "descent_dir": [round(float(v), 4) for v in
                                      (_np.asarray(des3, float) / max(1e-9, float(_np.linalg.norm(des3))))],
                      "h_mm": h},
        "how": {"phi": "0.5·Δ²/L² (L=50mm 吸引尺度) + Σ_k 0.5(18·max(0,1−d_k/gate))²",
                "grad": "∇Φ 中心差分 h=0.5mm (只对 x/y/z 位置维)",
                "natural": "∇Φ → δ = −g⁻¹∇Φ (下降方向), g 来自 MetricField(dim=11, mode=diag)",
                "gate_mm": gate, "sigma": {"radial": sr, "axial": sa}},
    }


def page_html() -> bytes:
    return PAGE.encode("utf-8")

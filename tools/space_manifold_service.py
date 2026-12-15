# -*- coding: utf-8 -*-
"""11D 流形引擎 —— HTTP 微服务 (挂在 8888 /space/manifold 下)

设计口径 (与老倪给的 API 对齐):
    POST /space/manifold/api/v1/manifold/constraints   配公差/权重/限速  → config_id
    POST /space/manifold/api/v1/manifold/plan          起终点 → 安全管道   → corridor_id + trajectory(带 radius)
    POST /space/manifold/api/v1/manifold/correct       当前位姿+力 → Δξ    (高频闭环)
    GET  /space/manifold/api/v1/manifold/status        能量 V / 是否注入 / 计数

真实计算 (不是占位数值):
  · 管道几何 = 与摆盘页同一套: 6 航点 (approach/pick/lift/over/place/retreat) → 每 4mm 采样
    → 432 个光模块盒做斥力 (Minkowski 盒面距离) → 迭代松弛到 ≥ env_mm 包络
  · radius  = 该点到最近障碍盒面的真实距离 (mm), 封顶 env_mm —— 就是"这条管道的可用半径"
  · correct = 误差 e = target - current, 度规 W = diag(1/σxy², 1/σxy², 1/σz²)
              Δ = clip(-α·e + admittance(F), ±σ盒, |Δ|≤rate_cap)
              V = 0.5·eᵀWe + 0.5·(|F|/F_gate)²
  · 只依赖 numpy + 系统 python3 (space_server 不能 import torch)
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
def _corridor(p_start, p_goal, up_mm=50.0, env_mm=ENV_MM, sample_mm=4.0):
    """6 航点 + 斥力松弛 → (path(N,3), radius(N,), metrics)"""
    s, g = np.asarray(p_start, float), np.asarray(p_goal, float)
    wps = [s + [0, 0, up_mm], s, s + [0, 0, up_mm],
           g + [0, 0, up_mm], g, g + [0, 0, up_mm]]
    P = []
    for a, b in zip(wps, wps[1:]):
        L = float(np.linalg.norm(b - a))
        n = max(1, int(L / sample_mm))
        for k in range(n):
            P.append(a + (b - a) * (k / n))
    P.append(wps[-1])
    P0 = np.asarray(P, float)

    C, H, ids = _obstacles(exclude_xyz=s)
    if len(C):
        lo, hi = P0.min(0) - 200.0, P0.max(0) + 200.0
        keep = np.all((C > lo) & (C < hi), axis=1)
        C, H = C[keep], H[keep]
        ids = [i for i, k in enumerate(ids) if keep[k]] if False else [x for x, k in zip(ids, keep) if k]

    def dist(PP):
        if not len(C):
            return np.full((len(PP), 1), 1e9)
        dd = np.abs(PP[:, None, :] - C[None, :, :]) - H[None, :, :]
        return np.linalg.norm(np.clip(dd, 0.0, None), axis=2)

    P = P0.copy()
    iters = 0
    if len(C):
        for iters in range(1, 161):
            D = dist(P)
            if not (D < env_mm).any():
                break
            Q = np.clip(P[:, None, :], C[None, :, :] - H, C[None, :, :] + H)
            Vv = P[:, None, :] - Q
            nv = np.linalg.norm(Vv, axis=2, keepdims=True)
            Vv = np.where(nv > 1e-6, Vv / np.maximum(nv, 1e-9), np.array([0.0, 0.0, 1.0]))
            w = np.where(D < env_mm, (env_mm - D) / env_mm, 0.0)
            F = (Vv * w[:, :, None]).sum(1)
            S = np.zeros_like(P)
            S[1:-1] = 0.5 * (P[:-2] + P[2:]) - P[1:-1]
            step = np.clip(F * 2.2 + S * 0.12, -RATE_CAP_MM, RATE_CAP_MM)
            P = P + step
            P[0], P[-1] = P0[0], P0[-1]

    D = dist(P)
    dmin_pt = D.min(1) if len(C) else np.full(len(P), 1e9)
    radius = np.minimum(dmin_pt, env_mm)
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    arc = np.concatenate([[0.0], np.cumsum(seg)])
    j = int(np.argmin(dmin_pt)) if len(C) else 0
    oi = int(np.argmin(D[j])) if len(C) else -1
    metrics = {
        "length_mm": round(float(arc[-1]), 2),
        "n_points": int(len(P)),
        "min_clearance_mm": round(float(dmin_pt.min()), 2) if len(C) else None,
        "min_at": [round(float(v), 1) for v in P[j]],
        "nearest": ids[oi] if oi >= 0 else None,
        "env_mm": env_mm,
        "pass": bool((not len(C)) or dmin_pt.min() >= env_mm),
        "iters": iters,
        "moved_mm": round(float(np.linalg.norm(P - P0, axis=1).max()), 2),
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
    if not cfg:
        return 400, {"status": "error", "detail": "Config not found: %s" % cid}
    try:
        s = _pose_xyz(body.get("start_pose"))
        g = _pose_xyz(body.get("goal_pose"))
    except ValueError as e:
        return 400, {"status": "error", "detail": str(e)}
    env = float(body.get("env_mm") or ENV_MM)
    up = float(body.get("up_mm") or 50.0)
    t0 = time.time()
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
                     "waypoints": ["start+up", "start(pick)", "start+up(lift)", "goal+up(over)", "goal(place)", "goal+up(retreat)"],
                     "solver": "每 4mm 采样 → 432 模块盒 Minkowski 盒面距离 → 斥力+平滑松弛, 包络 %.0fmm" % env,
                     "radius": "该点到最近盒面的真实距离, 封顶 %.0fmm" % env,
                 }}


def post_correct(body: dict) -> tuple[int, dict]:
    cor_id = body.get("corridor_id")
    c = _COR.get(cor_id)
    if not c:
        return 404, {"status": "error", "detail": "Corridor not found: %s" % cor_id}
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
    if body.get("reset_cursor"):
        c["cursor"] = 0
    cur = int(c.get("cursor") or 0)
    lo = max(0, cur - 1)
    hi = min(len(dense), cur + 5)          # 窗口只放 5 个点(4mm/点): 一拍最多前探 20mm
    seg = np.linalg.norm(dense[lo:hi] - p[None, :], axis=1)
    i0 = lo + int(np.argmin(seg))
    c["cursor"] = i0
    # 预瞄默认 0: 修正量只负责把机器人压回管道, 沿轨迹推进是轨迹发生器的活。
    # (预瞄 12mm 会让稳态误差恒等于 12mm —— 那是"追着跑", 不是修正)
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
    #    law="natural_gradient" (默认): 欧氏误差 V=½‖e‖², 度规 g=diag(1/σ²)
    #       ⇒ δ = −g⁻¹∇V ∝ g⁻¹e; 再按最大增益归一 (最敏感轴满步, 其余按 (σ_min/σ_i)² 衰减)
    #       σr=0.3 / σa=6 ⇒ 轴向只走 0.25% —— 就是"径向极度敏感、轴向宽容"的代码形态
    #    law="proportional": δ = α·e (各向同性, Z 也照修; 插装类动作该用这条)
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
    #    实测就是这样; 正确口径 = 位置落进 σ 盒, 每拍最多走 rate_cap)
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
        cors = [{"corridor_id": k, "config_id": v["config_id"], "age_s": round(_now() - v["t"], 1),
                 "calls": v["calls"], "current_index": v["current_index"],
                 "length_mm": v["metrics"]["length_mm"], "min_clearance_mm": v["metrics"]["min_clearance_mm"],
                 "pass": v["metrics"]["pass"]} for k, v in sorted(_COR.items(), key=lambda kv: -kv[1]["t"])[:12]]
        cfgs = [{k: v[k] for k in ("config_id", "task_id", "sigma_radial", "sigma_axial", "cost_weight", "max_velocity")}
                for v in _CFG.values()][-8:]
        out = {
            "status": "success",
            "engine": {"name": "11D manifold engine (HTTP)", "unit": "mm/N",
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
                    "GET  /space/manifold/api/v1/manifold/status"],
        }
    return 200, out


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
            return 200, {"status": "success", "n": len(_COR), "corridors": [
                {"corridor_id": k, "length_mm": v["metrics"]["length_mm"],
                 "min_clearance_mm": v["metrics"]["min_clearance_mm"],
                 "pass": v["metrics"]["pass"], "age_s": round(_now() - v["t"], 1)} for k, v in _COR.items()]}
    return 404, {"status": "error", "detail": "no such endpoint: %s %s" % (method, p),
                 "api": ["POST .../constraints", "POST .../plan", "POST .../correct", "GET .../status"]}


# ----------------------------------------------------------------------------- 页面
PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>11D 流形引擎 · HTTP 服务</title>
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
</style></head><body><div id="w">
<h1>11D 流形引擎 · <b>HTTP 微服务</b></h1>
<div class="sub">低频规划（长轨迹缓存在服务端）+ 高频微调（每拍只回 3 个数）· 单位 mm / N · 包络 20mm · rate_cap 2mm/拍 · 力栅栏 ±18N · 修正律 natural_gradient(默认) / proportional</div>

<div class="card" id="scheme"><h2>方案描述 · 计算过程 <span class="m">当前算法: natural_gradient 自然梯度律 (2026-12-14 更新, 默认) · proportional 比例律</span></h2>
<div style="font-size:12px;line-height:1.9;color:#c7d4e2">
<b>一句话方案</b>：把一段 TCP 运动约束成「安全管道」—— 低频 <code>/plan</code> 只算一次管道；高频 <code>/correct</code> 每拍只回 3 个修正量 (Δx, Δy, Δz, mm)，把机器人压回管道，并把接触力矩揉进修正量；执行侧把这 3 个数叠加到当前位姿。<br>
<b>① 低频规划 <code>/plan</code></b>：start→goal 六航点折线（start+50mm↑ → start → start+50↑ → goal+50↑ → goal → goal+50↑），4mm 采样，安全包络 20mm；返回 corridor_id 服务端缓存 1800s。场景里静态障碍=排斥山，任务点=引力坑。
<div style="margin-top:8px"><b>② 高频修正 <code>/correct</code>（每拍计算链）</b>：</div>
<pre style="max-height:none">① 参考点 : 弧长游标单调前进（只在前向窗口 cur-1..cur+5 内找最近点，一拍最多前探 20mm）
           target = 游标点 + lookahead_mm（默认 0；允许 0–30mm）
② 误差   : e = target − current                       [mm]
③ 度规   : g = diag(1/σr², 1/σr², 1/σa²)             σr=0.3mm(径向 XY)  σa=6mm(轴向 Z)
           归一增益 W/max(W) = (1, 1, (σr/σa)²) = (1, 1, 0.0025)  ← 径向极敏感、轴向宽容
④ 修正律 : natural_gradient (默认): V=½‖e‖², δ = −g⁻¹∇V 归一化 = e ⊙ (W/max W)
           proportional        : δ = α·e  (α=0.5, 各向同性；插装类动作选这条)
⑤ 力柔顺 : δ ← δ + (−0.05·Fx, −0.05·Fy, 0)            [每 1N 退让 0.05mm，Z 不推]
⑥ 限幅   : 若 ‖δ‖ > rate_cap(2mm/拍) ⇒ δ ← δ·2/‖δ‖
⑦ 能量   : V = ½·Σ W_i·e_i²  +  ½·(‖F‖/F_gate)²       F_gate = 18N
⑧ 判定   : is_injected = (‖F‖ ≤ 18N) 且 (‖δ‖ > 0.01mm)
           warning 可组合: near_obstacle(净空<20mm) / force_over_gate(‖F‖>18N) /
                           out_of_tolerance(|e_xy|>σr 或 |e_z|>σa) / converged(‖e‖<0.5mm)
⑨ 输出   : delta_x/y/z · error_mm · error_norm_mm · V · V_pos · target · index · law ·
           gains_1_over_sigma2 · gain_norm · clearance_mm</pre>
<div style="margin-top:8px">数字示例：e=(1, 0, 10)mm，σr=0.3、σa=6 ⇒ 归一增益 (1, 1, 0.0025) ⇒ natural_gradient 下 δ=(1, 0, 0.025)mm（Z 只走 0.25%）；proportional 下 δ=(0.5, 0, 5)→ 被限幅到 2mm/拍。</div>
</div></div>

<div class="card" id="walk"><h2>摆盘场景 · 一步一步推导示例 <span class="m">用 0 号场景契约 step_id=2 (摆盘取放 · 真调数据) · 可以照着手算</span></h2>
<div style="font-size:12px;line-height:1.9;color:#c7d4e2">
<b>取哪一步</b>：GET /scene 拿到 74 步摆盘计划（`dynamic_schedule.tasks`）。示例用 step_id=2（上料位抓模块 → 插进料盘槽位）：
<pre style="max-height:none">{"step_id":2,"kind":"mod","phase":"load","t_start":4.79,"t_end":12.45,"rot_deg":0.0,
 "start":{"x":535.0,"y":-433.7,"z":81.0},"attractor":{"x":485.3,"y":-119.1,"z":15.0}}</pre>
<b>先把结果导出来</b>（照抄即可，文件留在本机）：
<pre style="max-height:none">BASE=http://10.163.146.76:8888/space/manifold/api/v1/manifold
curl -s $BASE/scene -o scene.json          # 场景契约 409KB: meta/terrain/tasks/trajectory_stream
python3 -c 'import json;d=json.load(open("scene.json"));print(d["dynamic_schedule"]["tasks"][2])'
curl -s -X POST $BASE/constraints -H 'content-type: application/json' \
  -d '{"task_id":"TASK-07-AOI","sigma_radial":0.3,"sigma_axial":6,"cost_weight":1,"max_velocity":300}' -o cfg.json
CFG=$(python3 -c 'import json;print(json.load(open("cfg.json"))["config_id"])')
curl -s -X POST $BASE/plan -H 'content-type: application/json' \
  -d '{"config_id":"'$CFG'","start_pose":{"x":535.0,"y":-433.7,"z":81.0,"qw":1,"qx":0,"qy":0,"qz":0},
       "goal_pose":{"x":485.3,"y":-119.1,"z":15.0,"qw":1,"qx":0,"qy":0,"qz":0}}' -o plan_step2.json
CID=$(python3 -c 'import json;print(json.load(open("plan_step2.json"))["corridor_id"])')
curl -s -X POST $BASE/correct -H 'content-type: application/json' \
  -d '{"corridor_id":"'$CID'","current_pose":{"x":484.8,"y":-118.9,"z":13.0,"qw":1,"qx":0,"qy":0,"qz":0},
       "force_torque":[0.3,-0.2,1.5,0,0,0],"law":"natural_gradient"}' -o tick1.json
curl -s "$BASE/debug/state?i=1184" -o state1184.json</pre>
<div style="margin-top:8px"><b>第 1 步 · 场景契约里引擎预算了什么（/scene）</b></div>
<pre style="max-height:none">· meta: side=R, 74 步, 2468 点 @5Hz, t_total 496.35s, UPH 435.2, env_mm 20, gate_mm 5
· static_terrain.obstacles: 432 个模块盒 (center+half_size, Minkowski 半尺寸) → 排斥山
· dynamic_schedule.tasks: 每步 start + attractor(引力坑) + rot_deg(→四元数取虚部当朝向)
· trajectory_stream.points: 每点 pos/step_id/force_normal/force_xyz/dmin/color_hint
    force_normal = 18·(1 − d/5mm) 上限 18N  ← 势场斥力(几何算出, 不是力传感器)
    dmin = 到 432 个盒面的最小距离
· 能量口径: V = 0.5·V_R3 + 0.3·V_F + 0.15·V_S3 (+V_T+V_C, 正常为 0)</pre>
<div style="margin-top:8px"><b>第 2 步 · 配约束（/constraints）</b></div>
<pre style="max-height:none">POST {"task_id":"TASK-07-AOI","sigma_radial":0.3,"sigma_axial":6,"cost_weight":1,"max_velocity":300}
→ cfg_xxx; 由 σ 得度规权重 W=(1/σr², 1/σr², 1/σa²) = (11.111, 11.111, 0.0278)
  归一增益 W/max(W) = (1, 1, 0.0025)   ← 径向 XY 满步, 轴向 Z 只走 0.25%</pre>
<div style="margin-top:8px"><b>第 3 步 · 规划管道（/plan）</b></div>
<pre style="max-height:none">POST start=(535.0,-433.7,81.0)  goal=(485.3,-119.1,15.0)
→ corridor_id=cor_xxx  status=valid  solve_ms≈12
  metrics: length_mm 525.27 · n_points 130 · min_clearance_mm 32.92 @ [485.3,-119.1,35.8]
           nearest r_R_tab0_11 · env_mm 20 · pass true · iters 1 · moved_mm 0
  how.waypoints: start+up(535,-433.7,131) → start(pick,81) → start+up(lift,131)
                 → goal+up(over,65) → goal(place,15) → goal+up(retreat,65)
  每 4mm 采样一条折线 (trajectory[i].s 是累计弧长) ; corridor 缓存 1800s
  ⚠ 游标: /correct 的参考点沿弧长单调推进; 上电先随轨迹喂 1mm/拍走过来(476 拍)
     → index=118, s_mm=476.78, 该拍 target=[485.3,-119.1,16.51]</pre>
<div style="margin-top:8px"><b>第 4 步 · 一拍 /correct 手算（可对答案）</b></div>
<pre style="max-height:none">输入: current=(484.8,-118.9,13.0)  F=(0.3,-0.2,1.5) N  law=natural_gradient  lookahead=0
① 参考点 target = [485.3,-119.1,16.51]  (游标 index=118)
② 误差   e = target − current = (0.5, −0.2, 3.514) mm ; ‖e‖=3.555
③ 度规   W = (11.111, 11.111, 0.0278) ; 归一 gain = (1, 1, 0.0025)
④ 修正律 natural_gradient: d_law = e ⊙ gain = (0.5, −0.2, 3.514×0.0025=0.008785)
⑤ 力柔顺 d_F = (−0.05·0.3, −0.05·(−0.2), 0) = (−0.015, +0.01, 0)
⑥ 合成   d = d_law + d_F = (0.485, −0.19, 0.008785) ; ‖d‖ = 0.5209 ≤ 2mm ⇒ 不限幅
⑦ 能量   V_pos = ½[11.111·0.5² + 11.111·(−0.2)² + 0.0278·3.514²]
                = ½(2.7778 + 0.4444 + 0.3431) = 1.7826
         ‖F‖ = √(0.3²+0.2²+1.5²) = 1.5427 ; V = 1.7826 + ½·(1.5427/18)² = 1.7863
⑧ 判定   |e_x|=0.5 > σr=0.3 ⇒ warning=out_of_tolerance
         ‖F‖≤18 且 ‖d‖>0.01 ⇒ is_injected=true
⑨ 输出   delta=(0.485, −0.19, 0.0088)  ← 与 §3 返回逐位一致:
  {"delta_x":0.485,"delta_y":-0.19,"delta_z":0.0088,"is_injected":true,"warning":"out_of_tolerance",
   "index":118,"s_mm":476.78,"target":[485.3,-119.1,16.51],"error_mm":[0.5,-0.2,3.514],
   "error_norm_mm":3.555,"V":1.78626,"V_pos":1.78259,"force_n":1.54,"law":"natural_gradient",
   "gains_1_over_sigma2":[11.111,11.111,0.028],"gain_norm":[1.0,1.0,0.0025],"clearance_mm":20.0}
同拍换 law=proportional: d_law=0.5·e=(0.25,−0.1,1.757) + d_F ⇒ d=(0.235,−0.09,1.757)
  ‖d‖=1.774≤2 ⇒ 返回 delta=(0.235,−0.09,1.7569)  (轴向这次真的往下了) </pre>
<div style="margin-top:8px"><b>第 5 步 · 流形引擎到底运算了什么（11D 状态, /debug/state?i=1184）</b></div>
<pre style="max-height:none">state_11d.labels: x,y,z,t,fx,fy,fz,sigma_radial,sigma_axial,confidence,cost
values: [535.0, -310.8, 37.8, 238.21, 0.0, 0.0, 11.56, 0.3, 6.0, null, 0.6072]
provenance: 每维带来源(measured:plan / derived:geometry / configured:constraints /
            absent:无真值 / derived:cost) —— null 就是真值缺失, 不编数
metric: dim=11, diag; raw_weights=[11.1111,11.1111,0.0278,1,1,1,1,1,1,1,1]
        g_diag=[9.9335,9.9335,0.0248,0.894,...], cond=400, positive_definite=true
        g = M·G (det G = 1)  [src/lerobot/manifold/core/metric_field.py]
        注: 只有 x/y/z 三维有物理容差(σr=0.30mm, σa=6.00mm), 其余维中性 1.0
potential: Φ=138.264 = 吸引 71.909 + 斥力 66.355
           nearest obs_390 d=1.8mm F=11.52N
           ∇Φ_xyz = [-0.1119, -0.212, -41.4629]
           自然梯度方向 -g⁻¹∇Φ = [+0.0113, +0.0213, +1669.62] → 截断 1669.62mm→2.0mm/拍
           descent_dir = [0,0,1], h=0.5mm
tolerance_band: V_tube=107.22 (未截断 1994596.7), in_tolerance=false,
                err_mm=[-279.7,-529.9,22.8]  ← σ 只算容差, 步长只受 rate_cap 管</pre>
<div style="margin-top:8px"><b>返回字段速查</b></div>
<table><tr><th>字段</th><th>含义</th></tr>
<tr><td>delta_x / delta_y / delta_z</td><td>这一拍给执行侧的修正量 (mm), 直接叠加到当前位姿</td></tr>
<tr><td>is_injected</td><td>是否可注入: ‖F‖≤18N 且 ‖δ‖>0.01mm</td></tr>
<tr><td>warning</td><td>ok / near_obstacle(净空&lt;20mm) / force_over_gate(‖F‖&gt;18N) / out_of_tolerance(超 σ 盒) / converged(‖e‖&lt;0.5mm)</td></tr>
<tr><td>index / s_mm</td><td>游标锁到的管道点序号 / 累计弧长 mm</td></tr>
<tr><td>target</td><td>该拍参考点 xyz (mm)</td></tr>
<tr><td>error_mm / error_norm_mm</td><td>e=target−current 三分量 / 范数</td></tr>
<tr><td>V / V_pos / force_n</td><td>总能量 / 位置势 / 合力大小 N</td></tr>
<tr><td>law</td><td>实际生效的修正律 (natural_gradient | proportional)</td></tr>
<tr><td>gains_1_over_sigma2 / gain_norm</td><td>度规权重 W=1/σ² / 归一增益 W/max(W)</td></tr>
<tr><td>clearance_mm</td><td>该点到最近障碍盒面的净空 (封顶 20mm)</td></tr></table>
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

    # ---- 轨迹流 (每点自带颜色建议)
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
# 11D 调试口: 把"藏在黑盒里的 11 维矩阵"摊开 —— 每一维都标 provenance
#   GET /space/manifold/api/v1/manifold/debug/state?i=1184&side=R
# 口径: Φ = 0.5[(Δx/σr)²+(Δy/σr)²+(Δz/σa)²] + Σ_k 0.5·(18·max(0,1-d_k/gate))²
#       ∇Φ 用中心差分 h=0.5mm;  自然梯度 δ = g⁻¹∇Φ (src/lerobot/manifold/core/metric_field.py 同式)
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

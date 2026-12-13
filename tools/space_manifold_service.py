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

    # 3) 自然梯度: V=0.5·eᵀWe ⇒ ∇_p V = -e ⇒ Δ = -α·∇V = +α·e  (往参考点走)
    d = ALPHA * e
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
<div class="sub">低频规划（长轨迹缓存在服务端）+ 高频微调（每拍只回 3 个数）· 单位 mm / N · 包络 20mm · rate_cap 2mm/拍 · 力栅栏 ±18N</div>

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
 <button id="b3">发一次</button></h2>
<div class="row"><span class="lbl">current xyz</span><input id="cx" value="770"><input id="cy" value="-160"><input id="cz" value="68">
<span class="lbl">F(N)</span><input id="fx" value="0.1"><input id="fy" value="-0.2"><input id="fz" value="1.8">
<button id="b3r">连发 20 次看收敛</button></div><pre id="o3">—</pre></div>

<div class="card"><h2>4 状态 <span class="m">GET /space/manifold/api/v1/manifold/status</span>
 <button id="b4">拉一次</button></h2><pre id="o4">—</pre></div>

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
  const m=CC.meta, V=m.view, pad=10, leg=15;
  const spanY=V.y_max-V.y_min, spanX=V.x_max-V.x_min;
  const k=Math.min((w-2*pad)/spanY,(h-2*pad-leg)/spanX);
  const ox=(w-spanY*k)/2, oy=(h-leg-spanX*k)/2+2;
  const P=(x,y)=>[ox+(y-V.y_min)*k, oy+(x-V.x_min)*k];
  const R=(r)=>{const a=P(r[0]-r[2]/2,r[1]-r[3]/2),b=P(r[0]+r[2]/2,r[1]+r[3]/2);
    return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(b[0]-a[0]),Math.abs(b[1]-a[1])];};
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
    g.fillStyle='rgba(248,113,113,.18)'; g.beginPath(); g.arc(c[0],c[1],6,0,7); g.fill();
  });
  // 轨迹 (每点自带 color_hint)
  const pts=CC.trajectory_stream.points, curStep=(pts[Math.min(CVX,pts.length-1)]||{}).step_id;
  for(let pass=0;pass<2;pass++){
    g.globalAlpha = pass? 1 : 0.10;          // 先铺全局(淡), 再叠当前步(实)
    for(let j=0;j<pts.length-1;j++){
      // 跨步不连线 (计划里 TCP 会瞬间跳到别的工位), 单段超 250mm 也当传送跳过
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
  // 游标点 + 当前引力坑
  const cur=pts[Math.min(CVX,pts.length-1)], tk=CC.dynamic_schedule.tasks[cur.step_id]||{};
  const pc=P(cur.pos[0],cur.pos[1]);
  g.fillStyle='#eef2f7'; g.beginPath(); g.arc(pc[0],pc[1],4,0,7); g.fill();
  g.strokeStyle='#22d3ee'; g.lineWidth=1.5; g.beginPath(); g.arc(pc[0],pc[1],6.4,0,7); g.stroke();
  if(tk.attractor){
    const c=P(tk.attractor.x,tk.attractor.y);
    [3,2,1,0].forEach(q=>{ g.strokeStyle='rgba(248,113,113,'+(0.9-q*0.19).toFixed(2)+')'; g.lineWidth=q?1:2;
      g.beginPath(); g.arc(c[0],c[1],7.5*(1+q*0.9),0,7); g.stroke(); });
    g.fillStyle='#fca5a5'; g.font='10px ui-monospace,monospace';
    g.fillText('引力坑 · 第'+(tk.step_id+1)+'步 '+(tk.kind||''), c[0]+12, c[1]-8);
  }
  g.fillStyle='#54677a'; g.font='9px ui-monospace,monospace';
  g.fillText('横=Y(桌长) 竖=X(桌深) · 白点=pos · 线色=color_hint · t='+cur.t.toFixed(2)+'s · F='+cur.force_normal.toFixed(2)+'N · d_min='+cur.dmin.toFixed(2)+'mm',8,h-3);
  g.fillStyle='#3884ff'; g.fillText('■ 排斥山 '+CC.static_terrain.obstacles.length, w-210, h-3);
  g.fillStyle='#f87171'; g.fillText('◎ 引力坑 '+CC.dynamic_schedule.tasks.length, w-130, h-3);
}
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
  force_torque:[+$('fx').value,+$('fy').value,+$('fz').value,0,0,0]}); show('o3',o);};
$('b3r').onclick=async()=>{if(!COR&&!$('o3').dataset.cor){show('o3',{code:0,j:'先做一次 plan'});return;}
  const id=COR||$('o3').dataset.cor, log=[]; let x=+$('cx').value,y=+$('cy').value,z=+$('cz').value;
  for(let i=0;i<20;i++){const o=await J('/correct',{corridor_id:id,current_pose:{x:x,y:y,z:z,qw:1,qx:0,qy:0,qz:0},
    force_torque:[0.1,-0.2,1.8,0,0,0]}); const j=o.j;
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


def page_html() -> bytes:
    return PAGE.encode("utf-8")

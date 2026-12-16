#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""摆盘精准放置层 (与 11D 安全通道解耦) — SE(3)+yaw 局部精度控制。

设计口径:
  · 安全层: 11D/盒面斥力包络 (solve_corridor) 管 approach / over / retreat 避障
  · 精准层: 只回答「落槽时 x/y/z/yaw 够不够准」; 目标附近 **不做软斥力**,
            只保留硬 veto (穿透/接触过力); 轴向/径向拆成 xy/z/yaw 各自公差和独立限速
  · 误差 e = [dx, dy, dz, dyaw] (yaw 取最短角 -π..π)
  · 加权能量 V = 0.5 * ((dx/σxy)^2 + (dy/σxy)^2 + (dz/σz)^2 + (dyaw/σyaw)^2)
  · 每拍修正 Δ = clip(-GAIN * e + admittance(F), ±rate_cap_axis)  (xy/z/yaw 各自上限)
  · 公差门 gate: |dx|,|dy| <= xy_mm; |dz| <= z_mm; |dyaw| <= yaw_deg
  · 硬 veto: clearance_mm < hard_veto_mm 或 |F| > force_cap_n → 停手不往下压
  · fine_wps: 最后 band_mm 段 (目标上方 band → 目标) 逐点下探, 供高精度执行/IK 扩展
"""
from __future__ import annotations

import math

CONFIG = {
    "layer": "precision_place",
    "model": "SE3_xyzyaw",
    "sigma_xy_mm": 0.4,
    "sigma_z_mm": 0.3,
    "sigma_yaw_deg": 0.5,
    "gate_xy_mm": 0.8,
    "gate_z_mm": 0.4,
    "gate_yaw_deg": 0.5,
    "rate_cap_xy_mm": 0.3,
    "rate_cap_z_mm": 0.3,
    "rate_cap_yaw_deg": 0.5,
    "gain": 0.9,
    "admittance_mm_per_n": 0.02,
    "force_cap_n": 5.0,
    "hard_veto_mm": 0.5,
    "soft_repulsion": False,
    "band_mm": 5.0,
    "fine_step_mm": 0.5,
    "max_ticks": 30,
}


def _wrap_pi(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def _yaw_rad(p):
    if p is None:
        return 0.0
    if "yaw_rad" in p:
        return float(p["yaw_rad"])
    if "yaw_deg" in p:
        return math.radians(float(p["yaw_deg"]))
    if "yaw" in p:
        return float(p["yaw"])           # 兼容旧字段时按弧度理解
    return 0.0


def pose_error(cur, tgt):
    """返回 dx,dy,dz (mm), dyaw (rad), 以及各轴绝对值."""
    cx, cy, cz = [float(v) for v in cur["xyz"]]
    tx, ty, tz = [float(v) for v in tgt["xyz"]]
    yaw_c, yaw_t = _yaw_rad(cur), _yaw_rad(tgt)
    eyaw = _wrap_pi(yaw_t - yaw_c)
    return {"dx": tx - cx, "dy": ty - cy, "dz": tz - cz, "dyaw_rad": eyaw,
            "dyaw_deg": math.degrees(eyaw)}


def energy(err, cfg=None):
    c = cfg or CONFIG
    v = 0.5 * ((err["dx"] / c["sigma_xy_mm"]) ** 2
               + (err["dy"] / c["sigma_xy_mm"]) ** 2
               + (err["dz"] / c["sigma_z_mm"]) ** 2
               + (math.degrees(err["dyaw_rad"]) / c["sigma_yaw_deg"]) ** 2)
    return round(v, 4)


def in_gate(err, cfg=None):
    c = cfg or CONFIG
    return (abs(err["dx"]) <= c["gate_xy_mm"]
            and abs(err["dy"]) <= c["gate_xy_mm"]
            and abs(err["dz"]) <= c["gate_z_mm"]
            and abs(err["dyaw_deg"]) <= c["gate_yaw_deg"])


def _clip(v, lim):
    return max(-lim, min(lim, v))


def correct(cur, tgt, force=None, clearance_mm=None, cfg=None):
    """单拍精准修正 (不叠软斥力; 只有硬 veto + 限速)."""
    c = cfg or CONFIG
    err = pose_error(cur, tgt)
    gate = in_gate(err, c)
    out = {"ok": True, "layer": c["layer"], "model": c["model"],
           "error": {"dx_mm": round(err["dx"], 4), "dy_mm": round(err["dy"], 4),
                     "dz_mm": round(err["dz"], 4), "dyaw_deg": round(err["dyaw_deg"], 4)},
           "energy_V": energy(err, c), "gate": gate, "converged": gate,
           "soft_repulsion": False, "veto": False, "reason": "",
           "delta_xyz_mm": [0.0, 0.0, 0.0], "delta_yaw_deg": 0.0,
           "rate_cap": {"xy_mm": c["rate_cap_xy_mm"], "z_mm": c["rate_cap_z_mm"],
                        "yaw_deg": c["rate_cap_yaw_deg"]}}
    if gate:
        out["reason"] = "in_tolerance"
        return out
    if clearance_mm is not None and float(clearance_mm) < c["hard_veto_mm"]:
        out["veto"] = True
        out["reason"] = "hard_clearance_veto clearance=%.3fmm < %.2fmm" % (
            float(clearance_mm), c["hard_veto_mm"])
        return out
    if force is not None:
        fx, fy, fz = (list(force) + [0.0, 0.0, 0.0])[:3]
        fn = math.sqrt(fx * fx + fy * fy + fz * fz)
        if fn > c["force_cap_n"]:
            out["veto"] = True
            out["reason"] = "force_cap %.2fN > %.2fN" % (fn, c["force_cap_n"])
            return out
    else:
        fx = fy = 0.0
    g = c["gain"]
    # err = target - current ⇒ 朝目标走是 +gain*err; 接触力按柔顺项反向退让
    dx = _clip(g * err["dx"] - c["admittance_mm_per_n"] * fx, c["rate_cap_xy_mm"])
    dy = _clip(g * err["dy"] - c["admittance_mm_per_n"] * fy, c["rate_cap_xy_mm"])
    dz = _clip(g * err["dz"], c["rate_cap_z_mm"])
    dyaw_deg = _clip(g * err["dyaw_deg"], c["rate_cap_yaw_deg"])
    out["delta_xyz_mm"] = [round(dx, 4), round(dy, 4), round(dz, 4)]
    out["delta_yaw_deg"] = round(dyaw_deg, 4)
    out["reason"] = "step"
    return out


def converge(cur0, tgt0, max_ticks=None, cfg=None, force_fn=None, clearance_fn=None):
    """闭环仿真: 每拍调用 correct(), 直到 gate 通过或达到 max_ticks."""
    c = cfg or CONFIG
    n = int(max_ticks or c["max_ticks"])
    cur = {"xyz": [float(v) for v in cur0["xyz"]], "yaw_rad": _yaw_rad(cur0)}
    tgt = {"xyz": [float(v) for v in tgt0["xyz"]], "yaw_rad": _yaw_rad(tgt0)}
    trace = []
    max_xy = max_z = max_yaw = 0.0
    veto = None
    for i in range(n):
        force = force_fn(i, cur) if callable(force_fn) else None
        clearance = clearance_fn(i, cur) if callable(clearance_fn) else None
        r = correct(cur, tgt, force=force, clearance_mm=clearance, cfg=c)
        trace.append({"tick": i + 1, "delta_xyz_mm": r["delta_xyz_mm"],
                      "delta_yaw_deg": r["delta_yaw_deg"], "gate": r["gate"],
                      "V": r["energy_V"], "reason": r["reason"]})
        if r["veto"]:
            veto = r["reason"]
            return {"ok": False, "converged": False, "ticks": i + 1, "veto": veto,
                    "final_error": r["error"], "trace": trace, "config": c}
        if r["gate"]:
            return {"ok": True, "converged": True, "ticks": i + 1, "veto": None,
                    "final_error": r["error"], "V": r["energy_V"],
                    "max_delta_xy_mm": round(max_xy, 3),
                    "max_delta_z_mm": round(max_z, 3),
                    "max_delta_yaw_deg": round(max_yaw, 3),
                    "trace": trace, "config": c}
        max_xy = max(max_xy, max(abs(r["delta_xyz_mm"][0]), abs(r["delta_xyz_mm"][1])))
        max_z = max(max_z, abs(r["delta_xyz_mm"][2]))
        max_yaw = max(max_yaw, abs(r["delta_yaw_deg"]))
        cur["xyz"] = [cur["xyz"][0] + r["delta_xyz_mm"][0],
                      cur["xyz"][1] + r["delta_xyz_mm"][1],
                      cur["xyz"][2] + r["delta_xyz_mm"][2]]
        cur["yaw_rad"] = _wrap_pi(cur["yaw_rad"] + math.radians(r["delta_yaw_deg"]))
    last = correct(cur, tgt, cfg=c)
    return {"ok": False, "converged": False, "ticks": n, "veto": None,
            "final_error": last["error"], "trace": trace, "config": c}


def fine_waypoints(target_xyz, target_yaw_deg=0.0, band_mm=None, step_mm=None, cfg=None):
    """精准层最后下探段: 目标上方 band_mm → 目标, 逐点 ≤ step_mm.
    yaw 固定为目标 yaw; 返回 [[x,y,z,yaw_deg], ...] (含终点)."""
    c = cfg or CONFIG
    band = float(band_mm if band_mm is not None else c["band_mm"])
    step = float(step_mm if step_mm is not None else c["fine_step_mm"])
    tx, ty, tz = [float(v) for v in target_xyz]
    n = max(1, int(math.ceil(band / max(1e-6, step))))
    out = []
    for i in range(n + 1):
        z = tz + band * (1.0 - i / float(n))
        if i == n:
            z = tz
        out.append([round(tx, 4), round(ty, 4), round(z, 4), round(float(target_yaw_deg), 4)])
    return out


def precision_block(target_xyz, target_yaw_deg=0.0, cfg=None):
    """给 task_plan 每一步挂的「精准层说明 + 细下探点」."""
    c = cfg or CONFIG
    return {
        "layer": c["layer"],
        "model": c["model"],
        "target_xyz": [round(float(v), 3) for v in target_xyz],
        "target_yaw_deg": round(float(target_yaw_deg), 3),
        "tolerance": {"xy_mm": c["gate_xy_mm"], "z_mm": c["gate_z_mm"],
                      "yaw_deg": c["gate_yaw_deg"]},
        "sigmas": {"xy_mm": c["sigma_xy_mm"], "z_mm": c["sigma_z_mm"],
                   "yaw_deg": c["sigma_yaw_deg"]},
        "rate_cap": {"xy_mm": c["rate_cap_xy_mm"], "z_mm": c["rate_cap_z_mm"],
                     "yaw_deg": c["rate_cap_yaw_deg"]},
        "soft_repulsion": False,
        "hard_veto_mm": c["hard_veto_mm"],
        "force_cap_n": c["force_cap_n"],
        "band_mm": c["band_mm"],
        "fine_wps": fine_waypoints(target_xyz, target_yaw_deg, cfg=c),
        "skill": "precision",
        "service_path": "/space/skill/precision",
    }


def config_public():
    return dict(CONFIG)

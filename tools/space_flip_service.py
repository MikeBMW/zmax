# -*- coding: utf-8 -*-
"""自动翻转技能服务 (/space/skill/flip) —— 状态空间 VEH.5.268 · SK13

给 /space/state-space 的「⑬ 自动翻转 · SK13」节点做真实 hook 目标:
- 从 /space/tray/scene 的真实场景几何 (space_tray_scene_page.scene_payload()) 取
  翻转电机叉轴/夹持点/绿色拉环方盘/tray 槽位/吸盘高度;
- 输出可直接被场景页 ⑦ 上料翻面执行的 SK13 契约:
  吸盘 0° 平行吸到翻转电机 (夹持中心在转轴 X 上) → 松开 → 绕 X 轴 500ms 翻 180°
  → 吸盘再次吸起 → 移到前 tray 落槽;
- 只出动作契约, 不下发真机 (real_send=False)。浏览器里的 ⑦ 动画仍按同一几何执行。

口径: 这里算的是 SK13「自动翻转」技能层; 路径/关节由 VEH.5.261/267, 放置由 VEH.5.270 负责。
"""
from __future__ import annotations

import math
import time

STATE = {"calls": 0, "t0": time.time(), "last": None}
SERVICE_PATH = "/space/skill/flip"
SKILL_CODE = "SK13"
NODE_ID = "VEH.5.268"
# 与 space_tray_scene_page.py 的吸盘一致: 吸嘴端面在 TCP 下方 81.6mm
SUCTION_MOUTH_MM = 81.6


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _scene_payload():
    """读场景真源 (同进程直调, 不走 HTTP)。"""
    import space_tray_scene_page as SP
    return SP.scene_payload()


def _unit(d, uid):
    for u in ((d.get("flip_motors") or {}).get("units") or []):
        if u.get("id") == uid:
            return u
    return None


def _clamp_center(u):
    axis = u.get("fork_axis") or u.get("axis") or [0, 0, 200]
    yaw = math.radians(float(u.get("yaw_deg") or 0.0))
    cx = float((u.get("clearance") or {}).get("clamp_x") or 120.0)
    return [round(float(axis[0]) + cx * math.cos(yaw), 3),
            round(float(axis[1]) + cx * math.sin(yaw), 3),
            round(float(axis[2]), 3)]


def _green_src(d, side):
    """后方灰桌绿色拉环方盘里的一件 (与场景页 _flipSrcSlots 同源): R=-297.5, L=797.5。"""
    y0 = -297.5 if side == "R" else 797.5
    mods = [m for m in ((d.get("pan") or {}).get("mods") or [])
            if m.get("ring") == "green" and m.get("pan_xyz")
            and abs(float(m["pan_xyz"][0]) + 660.0) < 1.5
            and abs(float(m["pan_xyz"][1]) - y0) < 1.5]
    mods.sort(key=lambda m: (int(m.get("k") or 0), str(m.get("id"))))
    if not mods:
        return None
    m = mods[0]
    return {"id": m.get("id"), "pan_xyz": m.get("pan_xyz"), "k": m.get("k"),
            "ring": m.get("ring"), "xyz": [float(v) for v in (m.get("xyz") or [0, 0, 0])]}


def _tray_target(d, side):
    """前黄桌 tray 的空槽名义位 (R_tray1 取低 y 侧, L_tray1 取高 y 侧, 与场景页排序一致)。"""
    tid = "R_tray1" if side == "R" else "L_tray1"
    stacks = (d.get("tray") or {}).get("stacks") or []
    st = next((s for s in stacks if tid in (s.get("ids") or [])), None)
    if st is None:
        return None
    sp = (d.get("tray") or {}).get("spec") or {}
    nX, nY = int(sp.get("nX") or 3), int(sp.get("nY") or 10)
    mX, mY = float(sp.get("mX") or 149.7), float(sp.get("mY") or 22.58)
    gap = float(sp.get("gap") or 15.0)
    T = float(sp.get("T") or 10.0)
    mH = float((d.get("module") or {}).get("H") or 10.0)
    wx, wy, wz = [float(v) for v in (st.get("pos") or st.get("xyz") or [650, 50, 5])]
    spanX = nX * mX + (nX - 1) * gap
    spanY = nY * mY + (nY - 1) * gap
    cand = []
    for r in range(nX):
        for c in range(nY):
            lx = -spanX / 2.0 + mX / 2.0 + r * (mX + gap)
            ly = -spanY / 2.0 + mY / 2.0 + c * (mY + gap)
            x = round(wx + lx, 3)
            if x > 700.0:                 # 与场景页 _flipSrcSlots 的 x<=700 过滤一致
                continue
            cand.append({"rc": [r, c], "xyz": [x, round(wy + ly, 3),
                                                round(wz + T / 2.0 - mH / 2.0, 3)]})
    if not cand:
        return None
    cand.sort(key=lambda s: ((s["xyz"][1], s["xyz"][0]) if side == "R"
                             else (-s["xyz"][1], -s["xyz"][0])))
    t = cand[0]
    return {"tid": tid, "rc": t["rc"], "xyz": t["xyz"]}


def skill_spec():
    return {
        "ok": True,
        "service": SERVICE_PATH,
        "node_id": NODE_ID,
        "skill": SKILL_CODE,
        "name": "自动翻转 · SK13 (绿色拉环上料翻面)",
        "layer": "L2",
        "stage": "翻转",
        "source": "tools/space_tray_scene_page.py (scene_payload 真源: 翻转电机/方盘/tray/吸盘)",
        "module": "tools/space_flip_service.py",
        "call": "GET/POST /space/skill/flip",
        "sequence": [
            "吸盘取后方灰桌绿色拉环方盘模块 (平行吸上表面)",
            "平移到翻转电机上方, θ=0° 时平行放入两叉之间 (模块中心在旋转轴 X 上)",
            "吸盘松开并抬起",
            "翻转电机绕 X 轴 180° (500 ms; 旋转轴=两叉中心线)",
            "吸盘再次下降到翻转后的模块上方并吸起",
            "移动到前黄桌 tray 空槽上方, 垂直放下",
        ],
        "params": {
            "axis": "X (与控制轴/两叉中心线重合)",
            "theta": [0.0, 180.0],
            "flip_ms": 500,
            "suction_mouth_mm": SUCTION_MOUTH_MM,
            "clamp_x_mm": 120.0,
            "parallel": True,
            "real_send": False,
        },
        "updated_at": _now_iso(),
    }


def flip_api(payload=None):
    """返回 SK13 自动翻转契约 (每侧一份真实场景几何 + 吸盘流程 + tray 目标)。"""
    payload = payload if isinstance(payload, dict) else {}
    t0 = time.time()
    try:
        d = _scene_payload()
        md = d.get("module") or {}
        H = float(md.get("H") or 10.0)
        L = float(md.get("L") or 149.7)
        W = float(md.get("W") or 22.58)
        cup = round(SUCTION_MOUTH_MM + H / 2.0, 3)
        want_side = str(payload.get("side") or "both").upper()
        sides = [s for s in ("R", "L") if want_side in ("BOTH", "ALL", s)]
        out_sides = []
        for side in sides:
            uid = "flipS" if side == "R" else "flipN"
            u = _unit(d, uid)
            if not u:
                raise RuntimeError("场景缺少翻转电机单元 %s" % uid)
            clamp = _clamp_center(u)
            src = _green_src(d, side)
            tgt = _tray_target(d, side)
            if payload.get("source_xyz"):
                src = {"id": "request", "ring": "green",
                       "xyz": [float(v) for v in payload["source_xyz"]]}
            if payload.get("target_xyz"):
                tgt = {"tid": "request", "rc": None,
                       "xyz": [float(v) for v in payload["target_xyz"]]}
            if src is None:
                raise RuntimeError("%s 侧后方灰桌没有绿色拉环方盘模块" % side)
            if tgt is None:
                raise RuntimeError("%s 侧没有可用的 tray 槽位" % side)
            p = src["xyz"]
            s = tgt["xyz"]
            tcp_pick = [p[0], p[1], round(p[2] + cup, 3)]
            tcp_clamp = [clamp[0], clamp[1], round(clamp[2] + cup, 3)]
            tcp_place = [s[0], s[1], round(s[2] + cup, 3)]
            steps = [
                {"i": 1, "stage": "pick", "kind": "suction_pick", "src": p,
                 "tcp": tcp_pick, "note": "吸嘴端面贴模块上表面"},
                {"i": 2, "stage": "to_flip", "kind": "move_to_flip_theta0",
                 "target": clamp, "tcp": tcp_clamp, "theta_deg": 0.0,
                 "parallel": True, "note": "模块长轴沿 X, 中心落在旋转轴"},
                {"i": 3, "stage": "release", "kind": "suction_release",
                 "target": clamp, "theta_deg": 0.0, "carry": False},
                {"i": 4, "stage": "flip", "kind": "rotate_axis",
                 "axis": "X", "from_deg": 0.0, "to_deg": 180.0,
                 "duration_ms": 500, "center": clamp,
                 "note": "旋转轴 X 与两叉中心线重合, 模块原位自转"},
                {"i": 5, "stage": "pick_flipped", "kind": "suction_pick",
                 "src": clamp, "tcp": tcp_clamp, "theta_deg": 180.0,
                 "note": "吸盘再次吸起翻转后的模块"},
                {"i": 6, "stage": "place", "kind": "suction_place",
                 "target": s, "tcp": tcp_place, "tid": tgt["tid"], "rc": tgt["rc"]},
            ]
            out_sides.append({
                "side": side,
                "unit_id": uid,
                "fork_axis": u.get("fork_axis") or u.get("axis"),
                "yaw_deg": float(u.get("yaw_deg") or 0.0),
                "clamp_center": clamp,
                "clamp_x_mm": float((u.get("clearance") or {}).get("clamp_x") or 120.0),
                "tcp_pick": tcp_pick,
                "tcp_clamp": tcp_clamp,
                "tcp_place": tcp_place,
                "source": src,
                "target": tgt,
                "steps": steps,
                "flip_ms": 500,
                "parallel": True,
                "suction": {"mouth_mm": SUCTION_MOUTH_MM, "cup_offset_mm": cup},
            })
        out = {
            "ok": True,
            "service_path": SERVICE_PATH,
            "node_id": NODE_ID,
            "skill": SKILL_CODE,
            "layer": "L2",
            "stage": "翻转",
            "real_send": False,
            "module": {"L": L, "W": W, "H": H},
            "suction": {"mouth_mm": SUCTION_MOUTH_MM, "cup_offset_mm": cup},
            "flip": {"axis": "X", "from_deg": 0.0, "to_deg": 180.0,
                     "duration_ms": 500, "parallel": True},
            "sides": out_sides,
            "target_xyz": (out_sides[0]["target"]["xyz"] if out_sides else None),
            "clamp_xyz": (out_sides[0]["clamp_center"] if out_sides else None),
            "source": "scene_payload()",
            "call": "GET/POST /space/skill/flip",
            "ms": round((time.time() - t0) * 1000, 1),
            "updated_at": _now_iso(),
        }
        STATE["calls"] += 1
        STATE["last"] = {"t": time.time(), "ms": out["ms"],
                         "sides": [x["side"] for x in out_sides]}
        return out
    except Exception as e:                                         # noqa: BLE001
        return {"ok": False, "service_path": SERVICE_PATH, "node_id": NODE_ID,
                "skill": SKILL_CODE, "err": "%s: %s" % (type(e).__name__, e),
                "real_send": False, "ms": round((time.time() - t0) * 1000, 1)}


def health():
    return {"ok": True, "service": "skill/flip", "node_id": NODE_ID,
            "skill": SKILL_CODE, "uptime_s": round(time.time() - STATE["t0"], 1),
            "calls": STATE["calls"], "last": STATE["last"],
            "endpoints": {"flip": "/space/skill/flip", "health": "/space/skill/flip/health"}}


if __name__ == "__main__":
    import json
    print(json.dumps(flip_api({}), ensure_ascii=False, indent=1)[:4000])

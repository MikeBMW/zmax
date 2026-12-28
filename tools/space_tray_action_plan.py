#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""动作序列规划服务 (声明式 actions, 位于 8888 /space/plan/task_plan mode=action_seq)。

只负责“动作序列/状态操作顺序”，不直接算关节 qs：
  move          -> 页面 _flipArmTo (随后由 task_ik arm_batch 算 qs)
  pitch         -> 页面 _ee4PitchTo (4 吸盘间距)
  flip_theta    -> 页面 _flipTheta (翻转电机)
  attach_carry  -> 页面模块挂到吸盘/携带集合
  to_unit_clamp -> 页面模块放上翻转电机叉位
  from_unit_pick-> 页面模块从翻转电机取回吸盘
  release_slot / release_batch_slots -> 页面模块落到 tray 槽
  progress / takt_step / status / piece / unit_prep -> 页面状态/埋点

页面只按 actions 顺序执行；旧页面本地序列保留为服务不可用时的兜底。
"""
import time

LIFT5 = 50.0
Z_RED = 380.0
Z_GREEN = 430.0
PCL4 = 40.0


def _xyz(v):
    return [float(v[0]), float(v[1]), float(v[2])]


def _norm_items(arr):
    out = []
    for i, it in enumerate(arr or []):
        try:
            out.append({"idx": i, "xyz": _xyz(it.get("xyz") or [0, 0, 0]),
                        "mid": it.get("mid"), "k": it.get("k")})
        except Exception:
            out.append({"idx": i, "xyz": [0.0, 0.0, 0.0], "mid": None, "k": None})
    return out


def _norm_slots(arr):
    out = []
    for i, s in enumerate(arr or []):
        try:
            out.append({"idx": i, "xyz": _xyz(s.get("xyz") or [0, 0, 0]),
                        "rc": s.get("rc") or [0, 0], "id": s.get("id")})
        except Exception:
            out.append({"idx": i, "xyz": [0.0, 0.0, 0.0], "rc": [0, 0], "id": None})
    return out


def _move(side, tag, target, Z, dir_=None, carry=False, **extra):
    a = {"op": "move", "tag": (side + " " + tag), "target": _xyz(target),
         "Z": float(Z), "dir": dir_, "carry": bool(carry)}
    for k, v in extra.items():
        if v is not None:
            a[k] = v
    return a


def _status(text):
    return {"op": "status", "text": str(text)}


def _red_single(p, side, items, slots):
    kind = str(p.get("kind") or "red")
    ring = str(p.get("piece_ring") or ("red" if kind == "yellow" else kind))
    cup = float(p.get("cup") or 0.0)
    thin = bool(p.get("thin"))
    dir_src = str(p.get("dir_src") or "cw")
    dir_tray = str(p.get("dir_tray") or "ccw")
    hop_l_thin = bool(thin and side == "L")
    hop_over_thin = thin
    slow = 2 if kind == "yellow" else 1
    acts = []
    for i, it in enumerate(items):
        if i >= len(slots):
            break
        pt = it["xyz"]
        st = slots[i]["xyz"]
        x, y, z = pt
        sx, sy, sz = st
        zP = z + cup
        zL = zP + LIFT5
        zS = sz + cup
        zO = zS + LIFT5
        acts.append({"op": "piece", "ring": ring, "src": [x, y, z], "dst": [sx, sy, sz],
                     "item_idx": i, "moving": True})
        if hop_l_thin and kind == "yellow":
            zh = max(zL, Z_RED)
            acts.append(_move(side, "approachHigh", [x, y, zh], zh, dir_src, False))
            acts.append(_move(side, "approachRed", [x, y, zL], zh, dir_src, False,
                              slow=(slow if slow > 1 else None)))
        else:
            acts.append(_move(side, "approachRed", [x, y, zL],
                              max(zL, Z_RED) if hop_l_thin else zL, dir_src, False,
                              slow=(slow if slow > 1 else None)))
        acts.append(_move(side, "pickRed", [x, y, zP], zL, dir_src, False))
        acts.append({"op": "attach_carry", "mode": "single", "item_idx": i})
        acts.append(_move(side, "liftRed", [x, y, zL], zL, dir_src, True))
        acts.append(_move(side, "overRed", [sx, sy, zO],
                          max(zO, Z_RED) if hop_over_thin else zO, dir_tray, True))
        acts.append(_move(side, "placeRed", [sx, sy, zS], zO, dir_tray, True))
        acts.append({"op": "release_slot", "mode": "single", "item_idx": i,
                     "slot_idx": i, "quat": "saved_source", "load": "REDLOAD"})
        acts.append({"op": "progress", "done": i + 1, "load": "REDLOAD"})
        acts.append(_move(side, "retreatRed", [sx, sy, zO],
                          max(zO, Z_RED) if hop_l_thin else zO, dir_tray, True))
    return acts


def _red_ee4(p, side, items, slots):
    ring = str(p.get("piece_ring") or "red")
    cup = float(p.get("cup") or 0.0)
    dir_src = str(p.get("dir_src") or "cw")
    dir_tray = str(p.get("dir_tray") or "ccw")
    wp = p.get("waypoints") or {}
    if len(items) < 4 or len(slots) < 4:
        return []
    cx = sum(it["xyz"][0] for it in items[:4]) / 4.0
    cy = sum(it["xyz"][1] for it in items[:4]) / 4.0
    cz = sum(it["xyz"][2] for it in items[:4]) / 4.0
    dx = sum(sl["xyz"][0] for sl in slots[:4]) / 4.0
    dy = sum(sl["xyz"][1] for sl in slots[:4]) / 4.0
    dz = sum(sl["xyz"][2] for sl in slots[:4]) / 4.0
    zP = float(wp["pick4"][2]) if wp.get("pick4") else cz + cup
    zL = float(wp["lift4"][2]) if wp.get("lift4") else zP + LIFT5
    zS = float(wp["place4"][2]) if wp.get("place4") else dz + cup
    zO = float(wp["over4"][2]) if wp.get("over4") else zS + LIFT5
    hop = float(wp.get("hop_z") or max(zL, float(p.get("hop4_z") or Z_RED)))
    p_src = float(p.get("pitch_src") if p.get("pitch_src") is not None else 35.0)
    p_dst = float(p.get("pitch_dst") if p.get("pitch_dst") is not None else 35.0)
    acts = [{"op": "piece", "ring": ring, "src": [cx, cy, cz], "dst": [dx, dy, dz],
             "item_idx": 0, "moving": False},
            {"op": "pitch", "value": p_src, "dur": 220},
            _move(side, "pick4", [cx, cy, zP], hop, dir_src, False),
            {"op": "attach_carry", "mode": "ee4", "items": [0, 1, 2, 3]},
            _move(side, "lift4", [cx, cy, zL], zL, dir_src, True),
            {"op": "pitch", "value": p_dst, "dur": 320},
            _move(side, "over4", [dx, dy, zO], hop, dir_tray, True),
            _move(side, "place4", [dx, dy, zS], zO, dir_tray, True),
            {"op": "release_batch_slots", "pairs": [[i, i] for i in range(4)],
             "quat": "saved_source", "load": "REDLOAD"},
            {"op": "progress", "done": int(p.get("done_base") or 0) + 4, "load": "REDLOAD"},
            _move(side, "retreat4", [dx, dy, zO], zO, dir_tray, True)]
    if p.get("park"):
        acts.append(_move(side, "park4", [dx, dy, zO], zO, dir_tray, True))
    return acts


def _green_single(p, side, items, slots):
    cup = float(p.get("cup") or 0.0)
    cup_k = float(p.get("cupK") or 0.0)
    use_ee4 = bool(p.get("use_ee4"))
    pitch = float(p.get("pitch") if p.get("pitch") is not None else 35.0)
    y_off = cup_k * pitch if use_ee4 else 0.0
    dir_ = str(p.get("dir") or ("cw" if side == "R" else "ccw"))
    clamp0 = _xyz(p.get("clamp0") or [0, 0, 0])
    clamp180 = _xyz(p.get("clamp180") or clamp0)
    unit_id = str(p.get("unit_id") or ("flipS" if side == "R" else "flipN"))
    unit_theta = float(p.get("unit_theta") if p.get("unit_theta") is not None else 0.0)
    default_theta = float(p.get("default_theta") if p.get("default_theta") is not None else 90.0)
    clamp_x = float(p.get("clamp_x") if p.get("clamp_x") is not None else 120.0)

    def tcp_at(q):
        return [q[0], q[1] - y_off, q[2] + cup]

    acts = []
    for i, it in enumerate(items):
        if i >= len(slots):
            break
        pt = it["xyz"]
        sz = slots[i]["xyz"]
        acts.append({"op": "piece", "ring": "green", "src": [pt[0], pt[1], pt[2]],
                     "dst": [sz[0], sz[1], sz[2]], "item_idx": i, "moving": True})
        theta = unit_theta
        if abs(theta) > 0.5:
            acts.append({"op": "flip_theta", "unit": unit_id, "from": theta, "to": 0.0,
                         "dur": 500})
            unit_theta = 0.0
            theta = 0.0
        tp = tcp_at(pt)
        zP = tp[2] + LIFT5
        t0 = tcp_at(clamp0)
        zC0h = t0[2] + LIFT5
        acts.append(_move(side, "pick", tp, zP, dir_, False))
        acts.append({"op": "attach_carry", "mode": "single", "item_idx": i})
        acts.append(_move(side, "toClamp", t0, zC0h, dir_, True,
                          quat="src_to_unit_yaw"))
        acts.append({"op": "to_unit_clamp", "mode": "green_single", "item_idx": i,
                     "unit": unit_id, "local_x": clamp_x, "remove_carry": False,
                     "clear_single_carry": True, "hide_clamp": True})
        acts.append(_move(side, "retract", [t0[0], t0[1], zC0h], zC0h, dir_, True))
        acts.append({"op": "takt_step", "value": "flip"})
        acts.append({"op": "flip_theta", "unit": unit_id, "from": 0.0, "to": 180.0,
                     "dur": 500})
        unit_theta = 180.0
        t1 = tcp_at(clamp180)
        zC1h = t1[2] + LIFT5
        acts.append(_move(side, "pickFlipped", t1, zC1h, dir_, True))
        acts.append({"op": "from_unit_pick", "mode": "single", "item_idx": i,
                     "unit": unit_id})
        acts.append(_move(side, "liftFlipped", [t1[0], t1[1], zC1h], zC1h, dir_, True))
        ts = tcp_at(sz)
        zS = ts[2]
        zO = zS + LIFT5
        acts.append(_move(side, "overTray", [ts[0], ts[1], zO], max(zC1h, zO), dir_, True))
        acts.append(_move(side, "place", ts, zO, dir_, True))
        acts.append({"op": "release_slot", "mode": "single", "item_idx": i,
                     "slot_idx": i, "quat": "current_at_take", "load": "FLIPLOAD"})
        acts.append({"op": "progress", "done": i + 1, "load": "FLIPLOAD"})
        # 空手停放点: 保持旧行为 (每次最后一件放完后的 park)
        if i == len(items) - 1 or i == len(slots) - 1:
            acts.append(_move(side, "park", [ts[0], ts[1], zO], zO, dir_, True))
    return acts


def _green_ee4(p, side, items, slots):
    cup = float(p.get("cup") or 0.0)
    p_src = float(p.get("pitch_src") or 35.0)
    p_dst = float(p.get("pitch_dst") or 35.0)
    clamp_f = _xyz(p.get("clamp_front") or [0, 0, 0])
    clamp_r = _xyz(p.get("clamp_rear") or [0, 0, 0])
    unit_id = str(p.get("unit_id") or "flipN")
    clamp_x = float(p.get("clamp_x") if p.get("clamp_x") is not None else 120.0)
    unit_theta = float(p.get("unit_theta") if p.get("unit_theta") is not None else 0.0)
    default_theta = float(p.get("default_theta") if p.get("default_theta") is not None else 90.0)
    if len(items) < 4 or len(slots) < 4:
        return []
    its = items[:4]
    sls = slots[:4]
    cx = sum(it["xyz"][0] for it in its) / 4.0
    cy = sum(it["xyz"][1] for it in its) / 4.0
    cz = sum(it["xyz"][2] for it in its) / 4.0
    dx = sum(sl["xyz"][0] for sl in sls) / 4.0
    dy = sum(sl["xyz"][1] for sl in sls) / 4.0
    dz = sum(sl["xyz"][2] for sl in sls) / 4.0
    zP = cz + cup
    zL = zP + LIFT5
    zS = dz + cup
    zO = zS + LIFT5

    def tp_of(center, k):
        return [center[0], center[1] - k * PCL4, center[2] + cup]

    tpA = tp_of(clamp_f, -1.5)
    tpD = tp_of(clamp_r, 1.5)
    tpB = tp_of(clamp_f, -0.5)
    tpC = tp_of(clamp_r, 0.5)
    acts = [{"op": "unit_prep", "unit": unit_id, "hide_clamp": True, "hide_clamp_rear": True}]
    if abs(unit_theta) > 0.5:
        acts.append({"op": "flip_theta", "unit": unit_id, "from": unit_theta, "to": 0.0,
                     "dur": 500})
        unit_theta = 0.0
    acts.append({"op": "piece", "ring": "green", "src": [cx, cy, cz],
                 "dst": [dx, dy, dz], "item_idx": 0, "moving": False})
    acts.append(_status("教师·绿色翻面 · 左 ee4 4吸盘 · 吸 4 件绿色拉环 (取件间距 %.2fmm) …" % p_src))
    acts.append({"op": "pitch", "value": p_src, "dur": 220})
    acts.append(_move(side, "green pick4 high", [cx, cy, zL], Z_GREEN, None, False))
    acts.append(_move(side, "green pick4", [cx, cy, zP], Z_GREEN, None, False))
    acts.append({"op": "attach_carry", "mode": "ee4", "items": [0, 1, 2, 3]})
    acts.append(_move(side, "green lift4", [cx, cy, zL], Z_GREEN, None, True))
    acts.append(_status("教师·绿色翻面 · 左 ee4 4吸盘 · 吸住 4 件 → 移到左手翻转电机 flipN 上方, 先翻 2 件 …"))
    acts.append({"op": "pitch", "value": PCL4, "dur": 260})

    def to_clamp(idx, k, center, local_x, tag):
        tp = tp_of(center, k)
        zh = tp[2] + LIFT5
        return [
            _move(side, tag + " toClamp", tp, Z_GREEN, None, True),
            {"op": "to_unit_clamp", "mode": "green_ee4", "item_idx": idx,
             "unit": unit_id, "local_x": local_x, "remove_carry": True,
             "clear_single_carry": False, "hide_clamp": True},
            _move(side, tag + " retract", [tp[0], tp[1], zh], Z_GREEN, None, True),
        ]

    def from_clamp(idx, k, center, tag):
        tp = tp_of(center, k)
        zh = tp[2] + LIFT5
        return [
            _move(side, tag + " pickClamp", tp, Z_GREEN, None, True),
            {"op": "from_unit_pick", "mode": "ee4", "item_idx": idx,
             "unit": unit_id, "k": k},
            _move(side, tag + " liftClamp", [tp[0], tp[1], zh], Z_GREEN, None, True),
        ]

    acts += to_clamp(0, -1.5, clamp_f, clamp_x, "g1 front a")
    acts += to_clamp(3, 1.5, clamp_r, -clamp_x, "g1 rear d")
    acts.append({"op": "takt_step", "value": "flip"})
    acts.append({"op": "flip_theta", "unit": unit_id, "from": 0.0, "to": 180.0, "dur": 500})
    unit_theta = 180.0
    acts.append(_status("教师·绿色翻面 · 左 ee4 4吸盘 · 翻好 2 件 → 空出的 2 杯依次吸起这 2 件 → 再翻另 2 件 …"))
    acts += from_clamp(0, -1.5, clamp_f, "g1 pick a")
    acts += from_clamp(3, 1.5, clamp_r, "g1 pick d")
    acts.append({"op": "progress", "done": 2, "load": "FLIPLOAD"})
    acts.append({"op": "flip_theta", "unit": unit_id, "from": 180.0, "to": 0.0, "dur": 500})
    unit_theta = 0.0
    acts += to_clamp(1, -0.5, clamp_f, clamp_x, "g2 front b")
    acts += to_clamp(2, 0.5, clamp_r, -clamp_x, "g2 rear c")
    acts.append({"op": "takt_step", "value": "flip"})
    acts.append({"op": "flip_theta", "unit": unit_id, "from": 0.0, "to": 180.0, "dur": 500})
    unit_theta = 180.0
    acts += from_clamp(1, -0.5, clamp_f, "g2 pick b")
    acts += from_clamp(2, 0.5, clamp_r, "g2 pick c")
    acts.append({"op": "progress", "done": 4, "load": "FLIPLOAD"})
    if abs(unit_theta - default_theta) > 0.5:
        acts.append({"op": "flip_theta", "unit": unit_id, "from": unit_theta,
                     "to": default_theta, "dur": 420})
    acts.append(_status("教师·绿色翻面 · 左 ee4 4吸盘 · 4 件都翻好 → 一起移到 tray 4 连槽 → 一起放入 …"))
    acts.append({"op": "pitch", "value": p_dst, "dur": 300})
    acts.append(_move(side, "green over4", [dx, dy, zO], Z_GREEN, None, True))
    acts.append(_move(side, "green place4", [dx, dy, zS], Z_GREEN, None, True))
    acts.append({"op": "release_batch_slots", "pairs": [[i, i] for i in range(4)],
                 "quat": "current_at_release", "load": "FLIPLOAD"})
    acts.append(_move(side, "green retreat4", [dx, dy, zO], Z_GREEN, None, True))
    acts.append(_status("教师·绿色翻面完成 · 左 ee4 4吸盘: 4 件 → 先上 flipN 前/后叉翻 2 件并吸回 → 再翻另 2 件 → 4 件一起放 tray 4 槽"))
    return acts


def action_sequence(payload):
    t0 = time.time()
    payload = payload if isinstance(payload, dict) else {}
    seq = str(payload.get("seq") or payload.get("action_seq") or "").lower()
    side = str(payload.get("side") or "R")
    items = _norm_items(payload.get("items") or [])
    slots = _norm_slots(payload.get("slots") or [])
    if seq in ("red_single", "single_straight"):
        acts = _red_single(payload, side, items, slots)
    elif seq in ("red_ee4", "ee4_straight"):
        acts = _red_ee4(payload, side, items, slots)
    elif seq in ("green_single",):
        acts = _green_single(payload, side, items, slots)
    elif seq in ("green_ee4",):
        acts = _green_ee4(payload, side, items, slots)
    else:
        return {"ok": False, "mode": "action_seq", "seq": seq, "side": side,
                "err": "unknown action seq: %s" % seq}
    return {"ok": True, "mode": "action_seq", "seq": seq, "side": side,
            "service": "task_plan", "service_path": "/space/plan/task_plan",
            "actions": acts, "n_actions": len(acts),
            "plan_ms": round((time.time() - t0) * 1000.0, 1)}

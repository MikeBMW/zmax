#!/usr/bin/env python3
"""scene_marvin_900 三服务边界（进程内版，合并进 8888 /space）。

不监听任何新端口；由 space_server / space_state_space_service 在同进程内调用：
  perception  -> /space/model/yolo/scene900/*         （VEH.5.252）
  plan        -> /space/plan/scene900/*               （VEH.5.261）
  control     -> /space/plan/ik/scene900/*            （VEH.5.267）
  dispatch    -> /space/skill/orchestrate/scene900/*  （VEH.5.522）
  统一别名    -> /space/state-space/scene900/*

边界与独立版一致：perception 只读；plan 只消费 perception 并只向 control 发意图；
control 是唯一执行边界，默认 simulation-only、real_motion=False。
"""
from __future__ import annotations

import collections
import json
import threading
import time

SCHEMA_VERSION = "scene900.merged.v1"
SERVICE_PORTS = {}
TRAY_SEQUENCE = ["red"] * 4 + ["green"] * 2 + ["yellow"]
TRAY_SLOTS = 30
BATCH_SIZE = {"red": 5, "green": 5, "yellow": 2}
PIECES_TOTAL = 210
UPH_TARGET = {"red": 1208, "green": 886, "yellow": 604, "line": 969}
UPH_FLOOR = {"red": 900, "green": 660, "yellow": 450}
UPH_TIME_S = {"red": 357.6, "green": 243.8, "yellow": 178.8, "line": 780.0}
MOTION_POLICY = {
    "lift_mm": 50.0,
    "hop4_z_mm": 380.0,
    "j1_travel_max_rad": 4.4,
    "j_max_rad_s": 3.1,
    "v_max_mm_s": 1700.0,
    "tray_color_lock": True,
    "green_flip": True,
    "yellow_thin_clamp": True,
}
SAFETY_CHAIN = {
    "estop": "independent_safety_chain",
    "saf": "SAF-01-A01-surround-bev",
    "real_motion_enabled": False,
}

_LOCK = threading.RLock()
_SCENE_CACHE = {"data": None, "t": 0.0, "frame": 0}
_SCENE_TTL_S = 2.0

_PLAN = {
    "batches_done": 0,
    "pieces_done": 0,
    "trays_done": 0,
    "pending": None,
    "last_control": None,
    "history": [],
    "seq": 0,
}
_CTRL = {
    "mode": "simulation",
    "real_motion": False,
    "authorized": False,
    "lease": None,
    "tray_index": 0,
    "tray_ring": None,
    "tray_occupied": 0,
    "sim_slots": [],
    "trays_done": 0,
    "total_placed": 0,
    "accepted": 0,
    "rejected": 0,
    "last": None,
    "last_error": None,
}


def _now_ms():
    return int(time.time() * 1000)


def _template():
    out = []
    for i, kind in enumerate(TRAY_SEQUENCE):
        bs = BATCH_SIZE[kind]
        nb = TRAY_SLOTS // bs
        out.append({"tray_index": i, "tray_no": i + 1, "kind": kind,
                    "slots": TRAY_SLOTS, "batch_size": bs, "batches": nb,
                    "pieces": TRAY_SLOTS})
    off = 0
    for t in out:
        t["batch_start"] = off
        t["batch_end"] = off + t["batches"]
        off += t["batches"]
    return out


_TEMPLATE = _template()
_TOTAL_BATCHES = sum(t["batches"] for t in _TEMPLATE)


def _env(service, ok=True, **kw):
    out = {"schema_version": SCHEMA_VERSION, "service": service, "ok": bool(ok),
           "ts_ms": _now_ms(), "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
           "merged_into": "http://127.0.0.1:8888/space"}
    out.update(kw)
    return out


def _scene():
    with _LOCK:
        t = time.time()
        if _SCENE_CACHE["data"] is None or (t - _SCENE_CACHE["t"]) > _SCENE_TTL_S:
            try:
                import space_tray_scene_page as _TS
                raw = _TS.scene_bytes(single_tray=True, marvin_robot=True)
                data = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
            except Exception:                                   # noqa: BLE001
                raw = open("/home/ubuntu/zmax/zmax_data/state_space/scene_marvin_scene.json", "rb").read()
                data = json.loads(raw.decode("utf-8"))
            _SCENE_CACHE["data"] = data
            _SCENE_CACHE["t"] = t
            _SCENE_CACHE["frame"] += 1
        return _SCENE_CACHE["data"], _SCENE_CACHE["frame"], int((t - _SCENE_CACHE["t"]) * 1000)


def _ctrl_snapshot_locked():
    return {
        "mode": _CTRL["mode"], "real_motion": _CTRL["real_motion"],
        "authorized": _CTRL["authorized"], "lease": _CTRL["lease"],
        "tray_index": _CTRL["tray_index"], "tray_no": _CTRL["tray_index"] + 1,
        "tray_ring": _CTRL["tray_ring"], "tray_occupied": _CTRL["tray_occupied"],
        "tray_free": max(0, TRAY_SLOTS - _CTRL["tray_occupied"]),
        "trays_done": _CTRL["trays_done"], "total_placed": _CTRL["total_placed"],
        "accepted": _CTRL["accepted"], "rejected": _CTRL["rejected"],
        "last": _CTRL["last"], "last_error": _CTRL["last_error"],
    }


def _runtime_locked():
    return {"ok": True, "source": "in-process control",
            "tray_index": _CTRL["tray_index"], "tray_ring": _CTRL["tray_ring"],
            "tray_occupied": _CTRL["tray_occupied"],
            "total_placed": _CTRL["total_placed"],
            "trays_done": _CTRL["trays_done"]}


# ───────────────────────── perception (VEH.5.252) ─────────────────────────
def perception_state():
    d, frame, age_ms = _scene()
    with _LOCK:
        rt = _runtime_locked()
    pan = d.get("pan") or {}
    mods = pan.get("mods") or []
    by_ring = collections.Counter(str(m.get("ring") or "unknown") for m in mods)
    stack_pos = pan.get("stack_pos") or []
    pans_by_zone = collections.Counter(str(p.get("on") or "unknown") for p in stack_pos)
    pans_by_ring = collections.Counter(str(p.get("ring") or "unknown") for p in stack_pos)
    tray = d.get("tray") or {}
    spec = tray.get("spec") or {}
    cameras = [{"name": c.get("name"), "pos": c.get("pos"),
                "lens_dir": c.get("lens_dir"), "tilt_deg": c.get("tilt_deg")}
               for c in ((d.get("cam_ring") or {}).get("cameras") or [])]
    flip = [{"id": u.get("id"), "fork_axis": u.get("fork_axis"),
             "dual_fork": bool(u.get("dual_fork")), "theta_default": u.get("theta_default")}
            for u in ((d.get("flip_motors") or {}).get("units") or [])]
    return _env(
        "perception", ok=True, frame_id="perception-%d" % frame, age_ms=age_ms,
        stale=age_ms > 3000, source="in-process scene_marvin_900 scene payload",
        endpoint="/space/model/yolo/scene900/state",
        scene={"unit": d.get("unit"), "frame": d.get("frame"),
               "robot_variant": d.get("robot_variant"), "robot_name": d.get("robot_name"),
               "generated": d.get("generated"),
               "table": {"pos_mm": (d.get("table") or {}).get("pos_mm")},
               "table_gray": {"pos_mm": (d.get("table_gray") or {}).get("pos_mm")}},
        objects={"modules_total": len(mods), "by_ring": dict(by_ring),
                 "pans_total": len(stack_pos), "pans_by_zone": dict(pans_by_zone),
                 "pans_by_ring": dict(pans_by_ring)},
        tray={"name": tray.get("name"), "pos_mm": tray.get("pos_mm"),
              "single": bool(tray.get("single")), "spec": spec,
              "slots_total": TRAY_SLOTS, "occupied": rt["tray_occupied"],
              "free": max(0, TRAY_SLOTS - rt["tray_occupied"]),
              "ring": rt["tray_ring"], "runtime": rt},
        cameras=cameras, flip_motors=flip, safety=SAFETY_CHAIN,
    )


# ───────────────────────── control (VEH.5.267) ─────────────────────────
def control_state():
    with _LOCK:
        return _env("control", ok=True, mode=_CTRL["mode"],
                    real_motion=_CTRL["real_motion"], authorized=_CTRL["authorized"],
                    safety=SAFETY_CHAIN, endpoint="/space/plan/ik/scene900/state",
                    state=_ctrl_snapshot_locked())


def _ctrl_reject(msg, code=409):
    with _LOCK:
        _CTRL["rejected"] += 1
        _CTRL["last_error"] = msg
        snap = _ctrl_snapshot_locked()
    return code, _env("control", ok=False, accepted=False, executed=False,
                      error=msg, real_motion=False, state=snap)


def control_command(body):
    if not isinstance(body, dict):
        body = {}
    intent = body.get("intent")
    if not isinstance(intent, dict):
        return _ctrl_reject("missing intent object", 400)
    if body.get("real_motion"):
        return _ctrl_reject("real_motion requested but control is simulation-only", 403)
    if _CTRL["mode"] != "simulation":
        return _ctrl_reject("unsupported mode %s" % _CTRL["mode"], 403)
    sg = intent.get("safety_gate") or {}
    if not sg.get("simulation_only"):
        return _ctrl_reject("intent missing simulation_only safety gate", 400)
    action, kind = intent.get("action"), intent.get("kind")
    pieces = int(intent.get("pieces") or 0)
    slots = intent.get("slots") or []
    tray_index = int(intent.get("tray_index") or 0)
    intent_id = str(intent.get("intent_id") or "")
    if action != "place_batch":
        return _ctrl_reject("unsupported action %r" % action, 400)
    if kind not in BATCH_SIZE:
        return _ctrl_reject("unsupported kind %r" % kind, 400)
    if pieces != BATCH_SIZE[kind]:
        return _ctrl_reject("pieces %s != batch size %s for %s" % (pieces, BATCH_SIZE[kind], kind), 400)
    if len(slots) != pieces or any((not isinstance(s, int)) or s < 0 or s >= TRAY_SLOTS for s in slots):
        return _ctrl_reject("slots invalid", 400)
    if tray_index < 0 or tray_index >= len(TRAY_SEQUENCE):
        return _ctrl_reject("tray_index out of range", 400)
    if TRAY_SEQUENCE[tray_index] != kind:
        return _ctrl_reject("tray %d expects %s got %s" %
                            (tray_index + 1, TRAY_SEQUENCE[tray_index], kind), 409)
    with _LOCK:
        if tray_index < _CTRL["tray_index"]:
            return _ctrl_reject("tray_index goes backwards", 409)
        if tray_index == _CTRL["tray_index"] and _CTRL["tray_occupied"] >= TRAY_SLOTS:
            return _ctrl_reject("tray already full", 409)
        if tray_index > _CTRL["tray_index"]:
            if _CTRL["tray_occupied"] < TRAY_SLOTS and _CTRL["tray_index"] != 0:
                return _ctrl_reject("previous tray not full (%d/%d)" %
                                    (_CTRL["tray_occupied"], TRAY_SLOTS), 409)
            _CTRL["tray_index"] = tray_index
            _CTRL["tray_ring"] = kind
            _CTRL["tray_occupied"] = 0
            _CTRL["sim_slots"] = []
        if _CTRL["tray_ring"] and _CTRL["tray_ring"] != kind:
            return _ctrl_reject("tray color lock: tray is %s, batch is %s" %
                                (_CTRL["tray_ring"], kind), 409)
        if set(_CTRL["sim_slots"]).intersection(slots):
            return _ctrl_reject("slot already occupied", 409)
        if _CTRL["tray_occupied"] + pieces > TRAY_SLOTS:
            return _ctrl_reject("tray overflow", 409)
        _CTRL["tray_ring"] = kind
        _CTRL["sim_slots"].extend(slots)
        _CTRL["tray_occupied"] += pieces
        _CTRL["total_placed"] += pieces
        if _CTRL["tray_occupied"] == TRAY_SLOTS:
            _CTRL["trays_done"] += 1
        _CTRL["accepted"] += 1
        _CTRL["lease"] = "sim-lease-%s" % intent_id
        _CTRL["last"] = {"intent_id": intent_id, "kind": kind,
                         "tray_no": tray_index + 1, "pieces": pieces, "slots": slots,
                         "ts_ms": _now_ms(), "executed": True, "real_motion": False}
        snap = _ctrl_snapshot_locked()
    return 200, _env("control", ok=True, accepted=True, executed=True,
                      mode="simulation", real_motion=False, intent_id=intent_id,
                      placed=pieces, intent=intent, state=snap,
                      endpoint="/space/plan/ik/scene900/command")


# ───────────────────────── plan (VEH.5.261) ─────────────────────────
def plan_state():
    with _LOCK:
        return _env(
            "plan", ok=True, endpoint="/space/plan/scene900",
            perception_endpoint="/space/model/yolo/scene900/state",
            control_endpoint="/space/plan/ik/scene900/command",
            config={"tray_sequence": TRAY_SEQUENCE, "tray_slots": TRAY_SLOTS,
                    "batch_size": BATCH_SIZE, "pieces_total": PIECES_TOTAL,
                    "uph_target": UPH_TARGET, "uph_floor": UPH_FLOOR,
                    "uph_time_s": UPH_TIME_S, "motion_policy": MOTION_POLICY},
            plan={"batches_total": _TOTAL_BATCHES, "trays_total": len(TRAY_SEQUENCE),
                  "template": _TEMPLATE},
            state={"batches_done": _PLAN["batches_done"],
                   "pieces_done": _PLAN["pieces_done"],
                   "trays_done": _PLAN["trays_done"],
                   "pending": _PLAN["pending"],
                   "last_control": _PLAN["last_control"],
                   "history_tail": list(_PLAN["history"][-8:])},
        )


def _batch_pos(bd):
    for t in _TEMPLATE:
        if t["batch_start"] <= bd < t["batch_end"]:
            return t, bd - t["batch_start"]
    return None, None


def plan_next():
    with _LOCK:
        bd = int(_PLAN["batches_done"])
        pending = _PLAN["pending"]
        pieces_now = int(_PLAN["pieces_done"])
    if bd >= _TOTAL_BATCHES:
        return {"ok": True, "service": "plan", "done": True, "pieces_done": pieces_now}
    if pending:
        return _env("plan", ok=True, intent=pending, done=False)
    per = perception_state()
    if not per.get("ok"):
        return _env("plan", ok=False, error="perception unavailable")
    if per.get("stale"):
        return _env("plan", ok=False, error="perception stale age_ms=%s" % per.get("age_ms"))
    t, bi = _batch_pos(bd)
    if not t:
        return _env("plan", ok=False, error="invalid batches_done=%s" % bd)
    bs = t["batch_size"]
    slot_start = bi * bs
    slots = list(range(slot_start, slot_start + bs))
    kind = t["kind"]
    by_ring = ((per.get("objects") or {}).get("by_ring") or {})
    need_remaining = PIECES_TOTAL - pieces_now
    if int(by_ring.get(kind, 0)) < need_remaining:
        return _env("plan", ok=False, error="source shortage kind=%s available=%s need=%s" %
                    (kind, by_ring.get(kind), need_remaining))
    with _LOCK:
        _PLAN["seq"] += 1
        intent = {
            "intent_id": "scene900-%06d" % _PLAN["seq"],
            "action": "place_batch", "kind": kind,
            "tray_index": t["tray_index"], "tray_no": t["tray_no"],
            "batch_in_tray": bi + 1, "batch_total_in_tray": t["batches"],
            "slots": slots, "slot_start": slot_start, "pieces": bs,
            "target_uph": UPH_TARGET[kind], "floor_uph": UPH_FLOOR[kind],
            "motion_policy": dict(MOTION_POLICY),
            "safety_gate": {"require_lease": True, "simulation_only": True,
                            "estop": "independent_safety_chain"},
            "perception": {"frame_id": per.get("frame_id"), "age_ms": per.get("age_ms"),
                           "stale": bool(per.get("stale")),
                           "tray_occupied": (per.get("tray") or {}).get("occupied"),
                           "runtime": (per.get("tray") or {}).get("runtime")},
        }
        _PLAN["pending"] = intent
    return _env("plan", ok=True, intent=intent, done=False)


def _plan_advance(intent_id):
    with _LOCK:
        p = _PLAN["pending"]
        if not p:
            return False, "no pending intent"
        if intent_id and p.get("intent_id") != intent_id:
            return False, "intent_id mismatch: pending=%s got=%s" % (p.get("intent_id"), intent_id)
        _PLAN["batches_done"] += 1
        _PLAN["pieces_done"] += int(p.get("pieces") or 0)
        t, bi = _batch_pos(_PLAN["batches_done"] - 1)
        if t and bi == t["batches"] - 1:
            _PLAN["trays_done"] += 1
        _PLAN["history"].append({"intent_id": p.get("intent_id"), "kind": p.get("kind"),
                                 "tray_no": p.get("tray_no"), "pieces": p.get("pieces"),
                                 "ts_ms": _now_ms()})
        _PLAN["history"] = _PLAN["history"][-200:]
        _PLAN["pending"] = None
        return True, None


def plan_advance(body):
    body = body if isinstance(body, dict) else {}
    ok, err = _plan_advance(str(body.get("intent_id") or ""))
    st = plan_state()
    if not ok:
        return 409, _env("plan", ok=False, error=err, state=st.get("state"))
    return _env("plan", ok=True, state=st.get("state"))


def plan_reset():
    with _LOCK:
        _PLAN.update({"batches_done": 0, "pieces_done": 0, "trays_done": 0,
                      "pending": None, "last_control": None, "history": [], "seq": 0})
    return plan_state()


def plan_step(body=None):
    r = plan_next()
    if not r.get("ok"):
        return r
    if r.get("done"):
        return {**r, "perception": None, "control": None}
    intent = r["intent"]
    code, ctrl = control_command({"intent": intent})
    with _LOCK:
        _PLAN["last_control"] = ctrl
    if ctrl.get("ok") and ctrl.get("accepted"):
        ok, err = _plan_advance(intent["intent_id"])
    else:
        ok, err = False, ctrl.get("error")
    st = plan_state()
    return _env("plan", ok=bool(ctrl.get("ok") and ctrl.get("accepted")),
                accepted=bool(ctrl.get("ok") and ctrl.get("accepted")),
                advanced=ok, error=err, intent=intent, control=ctrl,
                state=st.get("state"), endpoint="/space/plan/scene900/step")


def control_reset():
    with _LOCK:
        _CTRL.update({"authorized": False, "lease": None, "tray_index": 0,
                      "tray_ring": None, "tray_occupied": 0, "sim_slots": [],
                      "trays_done": 0, "total_placed": 0, "accepted": 0,
                      "rejected": 0, "last": None, "last_error": None})
    return control_state()


def orchestrate_state():
    with _LOCK:
        return _env("orchestrate", ok=True,
                    endpoint="/space/skill/orchestrate/scene900",
                    nodes={"perception": "VEH.5.252", "plan": "VEH.5.261",
                           "dispatch": "VEH.5.522", "control": "VEH.5.267"},
                    plan=plan_state().get("state"),
                    control=_ctrl_snapshot_locked())


def orchestrate_step(body=None):
    return plan_step(body)


def orchestrate_run(body=None):
    body = body if isinstance(body, dict) else {}
    limit = max(1, min(int(body.get("limit") or 51), _TOTAL_BATCHES + 1))
    steps = []
    while len(steps) < limit:
        r = plan_step(body)
        steps.append(r)
        if not r.get("ok") or r.get("done"):
            break
    with _LOCK:
        return _env("orchestrate", ok=all(bool(s.get("ok")) for s in steps),
                    steps=len(steps), last=steps[-1] if steps else None,
                    plan=plan_state().get("state"),
                    control=_ctrl_snapshot_locked())


def orchestrate_reset():
    plan_reset()
    control_reset()
    return orchestrate_state()


def health_payload():
    per = perception_state()
    return _env("scene900", ok=bool(per.get("ok")),
                boundaries={
                    "perception": {"node": "VEH.5.252", "path": "/space/model/yolo/scene900/state"},
                    "plan": {"node": "VEH.5.261", "path": "/space/plan/scene900/state"},
                    "dispatch": {"node": "VEH.5.522", "path": "/space/skill/orchestrate/scene900"},
                    "control": {"node": "VEH.5.267", "path": "/space/plan/ik/scene900/state"},
                },
                ports=SERVICE_PORTS, perception={"frame_id": per.get("frame_id"),
                                                 "age_ms": per.get("age_ms"),
                                                 "stale": per.get("stale")})


# ───────────────────────── subpath dispatch ─────────────────────────
def dispatch_get(sub):
    s = (sub or "").split("?")[0].rstrip("/").lower() or "/"
    if s in ("", "/", "/scene900", "/health", "/status"):
        return 200, health_payload()
    if s.startswith("/perception"):
        tail = s[len("/perception"):].rstrip("/")
        if tail in ("", "/state", "/perceive"):
            return 200, perception_state()
        return 404, _env("perception", ok=False, error="unknown GET %s" % sub)
    if s.startswith("/plan"):
        tail = s[len("/plan"):].rstrip("/")
        if tail in ("", "/state"):
            return 200, plan_state()
        if tail in ("/next",):
            return 200, plan_next()
        if tail == "/health":
            return 200, _env("plan", ok=True, endpoint="/space/plan/scene900")
        return 404, _env("plan", ok=False, error="unknown GET %s" % sub)
    if s.startswith("/control"):
        tail = s[len("/control"):].rstrip("/")
        if tail in ("", "/state"):
            return 200, control_state()
        if tail == "/health":
            return 200, _env("control", ok=True, mode="simulation", real_motion=False)
        return 404, _env("control", ok=False, error="unknown GET %s" % sub)
    if s.startswith("/orchestrate") or s.startswith("/dispatch"):
        tail = s.split("/", 2)[2] if s.count("/") >= 2 else ""
        tail = ("/" + tail).rstrip("/") if tail else ""
        if tail in ("", "/state", "/health"):
            return 200, orchestrate_state()
        return 404, _env("orchestrate", ok=False, error="unknown GET %s" % sub)
    return 404, _env("scene900", ok=False, error="unknown GET %s" % sub)


def dispatch_post(sub, body):
    s = (sub or "").split("?")[0].rstrip("/").lower() or "/"
    body = body if isinstance(body, dict) else {}
    if s.startswith("/plan"):
        tail = s[len("/plan"):].rstrip("/")
        if tail == "/next":
            return 200, plan_next()
        if tail == "/advance":
            return plan_advance(body)
        if tail in ("/step", "/run"):
            return 200, plan_step(body)
        if tail == "/reset":
            return 200, plan_reset()
        return 404, _env("plan", ok=False, error="unknown POST %s" % sub)
    if s.startswith("/control"):
        tail = s[len("/control"):].rstrip("/")
        if tail == "/command":
            return control_command(body)
        if tail == "/reset":
            return 200, control_reset()
        return 404, _env("control", ok=False, error="unknown POST %s" % sub)
    if s.startswith("/orchestrate") or s.startswith("/dispatch"):
        tail = s.split("/", 2)[2] if s.count("/") >= 2 else ""
        tail = ("/" + tail).rstrip("/") if tail else ""
        if tail in ("/step", "/run"):
            return 200, orchestrate_run(body) if tail == "/run" else orchestrate_step(body)
        if tail == "/reset":
            return 200, orchestrate_reset()
        return 404, _env("orchestrate", ok=False, error="unknown POST %s" % sub)
    return 404, _env("scene900", ok=False, error="unknown POST %s" % sub)

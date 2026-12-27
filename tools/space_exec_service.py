# -*- coding: utf-8 -*-
"""动作执行器服务 (/space/skill/exec) —— 状态空间 VEH.5.271

职责:
- hook 8888 的 /space/tray/scene Three.js 场景 (浏览器页轮询指令通道,
  收到指令后直接驱动左右臂关节 / 末端 / 场景动作; 不是预录关键帧回放)。
- 实时指令:
    POST /space/skill/exec {"op":"joint","side":"R","q":[6个弧度],"dur_ms":120}
    POST /space/skill/exec {"op":"joint","side":"R","q_deg":[6个度],"dur_ms":120}
    POST /space/skill/exec {"op":"tcp","side":"R","xyz":[x,y,z],"dur_ms":200}
    POST /space/skill/exec {"op":"action","action":"vision|load_red|load_green|stop|reset","limit":1}
- 只作用于浏览器 Three.js 场景, 不下发真机 (real_send=False)。
  真机执行必须走 8793 授权入口 → 珞石控制器 xCoreSDK/EtherCAT。
"""
from __future__ import annotations

import time

import space_scene_cmd as CMD

STATE = {"calls": 0, "t0": time.time(), "last": None}
SERVICE_PATH = "/space/skill/exec"
NODE_ID = "VEH.5.271"
HOOK_TARGET = "/space/tray/scene"


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def status_payload():
    snap = CMD.snapshot(include_history=8)
    return {
        "ok": True,
        "service": SERVICE_PATH,
        "node_id": NODE_ID,
        "name": "动作执行器 (Three.js 场景实时驱动)",
        "hooked_scene": "/space/tray/scene",
        "hook_target": HOOK_TARGET,
        "protocol": "GET /space/tray/scene/cmd.json?since=N + POST /space/tray/scene/cmd_ack",
        "real_send": False,
        "calls": STATE["calls"],
        "last": STATE["last"],
        "scene_connected": snap.get("page_connected"),
        "page_age_s": snap.get("page_age_s"),
        "page": snap.get("page") or {},
        "pending": snap.get("pending"),
        "running": snap.get("running"),
        "last_cmd": snap.get("last"),
        "history": snap.get("history"),
        "api": {
            "status": "GET /space/skill/exec",
            "joint": "POST /space/skill/exec {op:joint,side,q|q_deg,dur_ms}",
            "tcp": "POST /space/skill/exec {op:tcp,side,xyz,dur_ms}",
            "action": "POST /space/skill/exec {op:action,action:vision|load_red|load_green|flip|handover|toolchange|stop|reset,theta,sides,target_type,limit,wait}",
        },
    }


def _side(v):
    s = str(v or "R").upper()
    if s not in ("R", "L"):
        raise ValueError("side must be R or L")
    return s


def exec_api(body):
    body = body if isinstance(body, dict) else {}
    STATE["calls"] += 1
    t0 = time.time()
    try:
        op = str(body.get("op") or body.get("cmd") or body.get("kind") or "").lower()
        if op in ("joint", "q", "servo"):
            side = _side(body.get("side"))
            q = body.get("q")
            if q is None and body.get("q_deg") is not None:
                q = [float(v) * 3.141592653589793 / 180.0 for v in body["q_deg"]]
                deg = False
            else:
                deg = bool(body.get("deg"))
            if not isinstance(q, (list, tuple)) or len(q) != 6:
                raise ValueError("joint command needs q[6] or q_deg[6]")
            try:
                q = [float(v) for v in q]
            except Exception:                                    # noqa: BLE001
                raise ValueError("q values must be numeric")
            dur = max(0.0, float(body.get("dur_ms") if body.get("dur_ms") is not None else 120))
            c = CMD.submit("joint", replace=("joint", side), side=side, q=q,
                           deg=deg, dur_ms=dur, source="VEH.5.271")
        elif op in ("tcp", "pose", "endpose"):
            side = _side(body.get("side"))
            xyz = body.get("xyz")
            if not isinstance(xyz, (list, tuple)) or len(xyz) != 3:
                raise ValueError("tcp command needs xyz[x,y,z] (mm, world)")
            xyz = [float(v) for v in xyz]
            dur = max(0.0, float(body.get("dur_ms") if body.get("dur_ms") is not None else 200))
            c = CMD.submit("tcp", replace=("tcp", side), side=side, xyz=xyz,
                           dur_ms=dur, source="VEH.5.271")
        elif op in ("action", "task", "run"):
            action = str(body.get("action") or "").lower()
            if action in ("load", "red", "上料"):
                action = "load_red"
            elif action in ("green", "flip_load", "上料翻面"):
                action = "load_green"
            elif action in ("vis", "视觉引导"):
                action = "vision"
            elif action in ("model", "model_load", "model_place", "模型摆盘", "模型动作摆盘"):
                action = "load_model"
            elif action in ("flip", "flip_motor", "set_flip", "翻转电机"):
                action = "flip"
            elif action in ("handover", "swap_pan", "change_pan", "换盘"):
                action = "handover"
            elif action in ("toolchange", "change_tool", "tool_change", "换夹", "换吸盘"):
                action = "toolchange"
            elif action in ("tray_swap", "tray_swap_run", "swaptray", "换tray"):
                action = "tray_swap"
            elif action in ("prepare_yellow", "yellow_prep", "黄盘准备"):
                action = "prepare_yellow"
            elif action in ("alt_piece", "alt", "双拍"):
                action = "alt_piece"
            elif action in ("model_piece", "model_alt_piece", "模型单拍"):
                action = "model_piece"
            elif action in ("scene_state", "runtime_state", "状态"):
                action = "scene_state"
            elif action in ("record_start", "teacher_rec_start", "开启记录"):
                action = "record_start"
            elif action in ("record_stop", "teacher_rec_stop", "停止记录"):
                action = "record_stop"
            elif action in ("student_cycle", "学生闭环"):
                action = "student_cycle"
            if action not in ("vision", "load_red", "load_green", "load_model", "load_intact",
                              "flip", "handover", "toolchange", "tray_swap", "prepare_yellow",
                              "alt_piece", "model_piece", "scene_state", "record_start", "record_stop",
                              "student_cycle", "teacher_start", "teacher_stop",
                              "student_start", "student_stop", "stop", "reset"):
                raise ValueError("action must be vision|load_red|load_green|load_model|load_intact|flip|handover|toolchange|tray_swap|prepare_yellow|alt_piece|scene_state|record_start|record_stop|student_cycle|teacher_start|teacher_stop|student_start|student_stop|stop|reset")
            kw = {"action": action, "source": "VEH.5.271"}
            _lane = str(body.get("lane") or "").strip().lower()
            if _lane in ("teacher", "student"):
                kw["lane"] = _lane
            elif action == "student_cycle":
                kw["lane"] = "student"
            if body.get("limit") is not None:
                kw["limit"] = max(0, int(body.get("limit") or 0))
            for _k in ("theta", "deg", "side", "sides", "target_type", "target", "kind", "ring", "op", "no_plan"):
                if body.get(_k) is not None:
                    _kk = "piece_kind" if _k == "kind" else _k   # submit(kind=...) 保留参数名冲突
                    kw[_kk] = body.get(_k)
            c = CMD.submit("action", **kw)
        else:
            raise ValueError("unknown op: %r (use joint|tcp|action)" % op)
        result = None
        if body.get("wait"):
            timeout = float(body.get("timeout") or (180.0 if c.get("kind") == "action" else 5.0))
            w = CMD.wait_cmd(c["id"], timeout=timeout)
            result = w
            out_ok = bool(w.get("ok"))
            result_payload = w
        else:
            out_ok = True
            result_payload = None
        out = {"ok": out_ok, "service": SERVICE_PATH, "node_id": NODE_ID,
               "accepted": True, "cmd": c, "result": result_payload,
               "real_send": False, "elapsed_ms": round((time.time() - t0) * 1000, 1)}
        STATE["last"] = {"at": _now_iso(), "op": op, "cmd_id": c["id"],
                         "ok": out_ok, "elapsed_ms": out["elapsed_ms"]}
        return out
    except Exception as e:                                         # noqa: BLE001
        out = {"ok": False, "service": SERVICE_PATH, "node_id": NODE_ID,
               "err": "%s: %s" % (type(e).__name__, e),
               "elapsed_ms": round((time.time() - t0) * 1000, 1)}
        STATE["last"] = {"at": _now_iso(), "ok": False, "err": out["err"]}
        return out

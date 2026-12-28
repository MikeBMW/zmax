# -*- coding: utf-8 -*-
"""状态空间场景运行时 (/space/state-space/runtime) — 场景执行决策搬到 8888 后端。

角色划分:
  - 状态空间工程 (VEH.5.522 总调度 / VEH.5.271 执行器 / VEH.5.267 运动规划 ...) 持有
    流程状态机、任务序列、每步动作决策与证据;
  - scene_marvin_900 页面只做 Three.js 渲染/仿真执行器: 通过既有 80ms 指令通道
    /space/tray/scene/cmd.json + /space/tray/scene/cmd_ack 接收状态空间下发的动作,
    执行后回报结果; 场景页不再负责 7 盘自动流程编排.
  - 不新开端口: 全部在 8888 /space/state-space/runtime 下.

API:
  GET  /space/state-space/runtime           状态 + 最近动作 + 场景页连接情况
  POST /space/state-space/runtime/action    {action, ...} 单步动作 (经 VEH.5.271)
  POST /space/state-space/runtime/flow      {dry_run?, max_trays?, max_steps?} 7 盘自动循环
  POST /space/state-space/runtime/stop      停止 flow 并给场景页发 stop
  POST /space/state-space/runtime/trigger   {mode: teacher|student, op: toggle|start|stop}
                                           场景页「教师/学生」按钮自动触发状态空间接管训练
  POST /space/state-space/run {stage: vision|load|flip|nav|all|scene_state|tray_swap|
         handover|toolchange|prepare_yellow|alt_piece|dual_arm|teacher|student|
         action|flow_all|reset}
"""
from __future__ import annotations

import copy
import json
import os
import signal
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(ROOT, "zmax_data", "state_space")
STATE_PATH = os.path.join(STATE_DIR, "scene_runtime.json")
FUSION_LOG_PATH = os.path.join(ROOT, "zmax_data", "state_space_fusion.jsonl")
_FUSION_FILE_LOCK = threading.Lock()
FUSION_GATE_DEFAULT = {"left_mm": 15.0, "right_mm": 15.0, "min_placed": 2, "timeout_s": 900.0}
SERVICE_PATH = "/space/state-space/runtime"
EXEC_NODE = "VEH.5.271"
ORCH_NODE = "VEH.5.522"
TRAY_SEQUENCE = ["red"] * 4 + ["green"] * 2 + ["yellow"]
TRAY_COLOR_NAMES = {"red": "红色", "green": "绿色", "yellow": "黄色"}
ALLOWED_ACTIONS = (
    "vision", "load_red", "load_green", "load_model", "load_intact", "flip",
    "handover", "toolchange", "tray_swap", "prepare_yellow", "alt_piece", "model_piece",
    "scene_state", "record_start", "record_stop", "student_cycle",
    "teacher_start", "teacher_stop", "student_start", "student_stop",
    "stop", "reset",
)
DEFAULT_TIMEOUT = {
    "scene_state": 15, "flip": 15, "reset": 45, "stop": 15,
    "record_start": 20, "record_stop": 90, "student_cycle": 420,
    "teacher_start": 20, "teacher_stop": 20,
    "student_start": 20, "student_stop": 20,
    "handover": 150, "toolchange": 150, "tray_swap": 180, "prepare_yellow": 180,
    "vision": 120, "load_red": 420, "load_green": 420,
    "load_model": 420, "load_intact": 420, "alt_piece": 420, "model_piece": 600,
}
_LOCK = threading.RLock()
_JOB = {
    "running": False, "job_id": 0, "task": None, "phase": "idle",
    "started_at": None, "finished_at": None, "ok": None, "error": None,
    "trays_done": 0, "steps": 0, "kind": None, "last_action": None,
    "stop_requested": False, "payload": None, "log": [],
}
_STUDENT_JOB = {
    "running": False, "job_id": 0, "task": "student", "phase": "idle",
    "started_at": None, "finished_at": None, "ok": None, "error": None,
    "stage": "", "msg": "", "progress": None, "round": None,
    "rounds_done": 0, "pid": None, "learn_job_id": None, "last_cycle": None,
    "stop_requested": False, "payload": None, "log": [],
}
_LAST = {"action": None, "ok": None, "at": None, "cmd_id": None, "ms": None,
         "err": None, "result": None}
_DRY = {"sequence": TRAY_SEQUENCE, "trays": 7, "pieces_per_tray": 30, "pieces": 210}


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _persist_locked():
    try:
        _atomic_write(STATE_PATH, {
            "service": SERVICE_PATH,
            "saved_at": _now_iso(),
            "job": _job_snapshot_locked(),
            "student_job": _student_job_snapshot_locked(),
            "last": copy.deepcopy(_LAST),
        })
    except Exception:                                             # noqa: BLE001
        pass


def _job_snapshot_locked():
    out = copy.deepcopy(_JOB)
    out["log"] = (out.get("log") or [])[-80:]
    return out


def _student_job_snapshot_locked():
    out = copy.deepcopy(_STUDENT_JOB)
    out["log"] = (out.get("log") or [])[-80:]
    return out


def _scene_snapshot(role=None):
    try:
        import space_scene_cmd as CMD
        return CMD.snapshot(include_history=5, role=role) or {}
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "err": "%s: %s" % (type(e).__name__, e),
                "page_connected": False, "page": {}, "pages": {}, "pending": None}


def _page_conn(info):
    if not isinstance(info, dict):
        return False
    try:
        age = float(info.get("page_age_s"))
    except Exception:                                             # noqa: BLE001
        age = 1e9
    return bool(info.get("page_connected")) and age <= 10.0


def _role_connected(role):
    snap = _scene_snapshot()
    return _page_conn(((snap.get("pages") or {}).get(role) or {})), snap


def _lanes_separate():
    """教师页和学生页都在线 ⇒ 两条独立执行通道可并行; 单页仍走互斥."""
    snap = _scene_snapshot()
    pages = snap.get("pages") or {}
    return _page_conn(pages.get("teacher")) and _page_conn(pages.get("student"))


def _scene_connected(role="teacher"):
    role = str(role or "teacher").strip().lower()
    snap = _scene_snapshot()
    pages = snap.get("pages") or {}
    if role == "student":
        if _page_conn(pages.get("student")):
            return True, snap
        # 兼容单页面: 没有注册过学生页时, 学生通道指令回落到默认/教师页执行
        if not ((pages.get("student") or {}).get("client")) and _page_conn(pages.get("teacher")):
            return True, snap
        return False, snap
    return _page_conn(pages.get(role)), snap


def _unwrap(out):
    """把 space_exec_service 返回的 wait_cmd 结果拆成 (命令内结果, wait 整体)."""
    wait = (out or {}).get("result") if isinstance(out, dict) else None
    wait = wait if isinstance(wait, dict) else {}
    inner = wait.get("result") if isinstance(wait.get("result"), dict) else {}
    return inner, wait


def _normalize(action, payload=None):
    payload = payload if isinstance(payload, dict) else {}
    a = str(action or "").strip().lower()
    params = {}
    if a in ("tool_change", "tool-change", "换夹", "换吸盘"):
        a = "toolchange"
    elif a in ("prepare_yellow", "yellow_prep", "黄盘准备"):
        a = "prepare_yellow"
    elif a in ("dual_arm", "dualarm", "双臂协同"):
        a = "alt_piece"
        params["kind"] = payload.get("kind") or payload.get("ring") or "red"
    elif a in ("state", "runtime_state", "scene_state"):
        a = "scene_state"
    elif a in ("action",):
        a = str(payload.get("action") or "scene_state").strip().lower()
    if a == "action":
        a = "scene_state"
    elif a in ("teacher_loop", "teacher"):
        op = str(payload.get("op") or payload.get("action") or payload.get("state") or "start").lower()
        a = "teacher_stop" if op == "stop" else "teacher_start"
    elif a in ("student", "student_learn"):
        op = str(payload.get("op") or payload.get("action") or payload.get("state") or "start").lower()
        a = "student_stop" if op == "stop" else "student_start"
    for k in ("kind", "ring", "side", "sides", "theta", "deg", "target_type", "target",
              "limit", "dur_ms", "max_chunks", "op", "no_plan"):
        if payload.get(k) is not None:
            v = payload.get(k)
            if k in ("theta", "deg", "limit", "dur_ms", "max_chunks") and isinstance(v, str):
                try:
                    v = float(v) if k in ("theta", "deg") else int(v)
                except Exception:                                  # noqa: BLE001
                    pass
            params[k] = v
    return a, params


def run_action(action, payload=None, timeout=None, lane=None):
    """经 VEH.5.271 -> 场景指令通道执行一个场景动作, 等待 cmd_ack 并返回证据."""
    payload = payload if isinstance(payload, dict) else {}
    a, params = _normalize(action, payload)
    if a in ("teacher_start", "teacher_stop", "student_start", "student_stop"):
        mode = "teacher" if a.startswith("teacher") else "student"
        op = "stop" if a.endswith("_stop") else "start"
        return trigger({"mode": mode, "op": op, "source": payload.get("source") or "runtime-action"})
    if a not in ALLOWED_ACTIONS:
        return {"ok": False, "service": SERVICE_PATH, "node_id": EXEC_NODE,
                "action": a, "err": "unknown scene action: %r" % action,
                "allowed": list(ALLOWED_ACTIONS)}
    lane_name = str(lane or payload.get("lane") or
                    ("student" if a == "student_cycle" else "teacher")).strip().lower()
    if lane_name not in ("teacher", "student"):
        lane_name = "teacher"
    connected, snap = _scene_connected(lane_name)
    if not connected:
        return {"ok": False, "service": SERVICE_PATH, "node_id": EXEC_NODE,
                "action": a, "lane": lane_name,
                "err": "场景页未连接(%s页): 需打开对应 ?role=%s 场景页" % (lane_name, lane_name),
                "scene_connected": False, "page_age_s": snap.get("page_age_s")}
    to = float(timeout if timeout is not None else
               payload.get("timeout") or DEFAULT_TIMEOUT.get(a, 180))
    t0 = time.time()
    try:
        import space_exec_service as EX
        body = {"op": "action", "action": a, "wait": True, "timeout": to, "lane": lane_name}
        body.update(params)
        out = EX.exec_api(body) or {}
        inner, wait = _unwrap(out)
        ok = bool(out.get("ok")) and bool(inner.get("ok", True))
        err = None
        if not ok:
            err = (out.get("err") or wait.get("err") or inner.get("err")
                   or inner.get("stat") or wait.get("status") or "action failed")
        rec = {
            "ok": ok, "service": SERVICE_PATH, "node_id": EXEC_NODE,
            "action": a, "params": params,
            "cmd_id": (out.get("cmd") or {}).get("id"),
            "status": wait.get("status") if isinstance(wait, dict) else None,
            "elapsed_ms": round((time.time() - t0) * 1000, 1),
            "wait_ms": wait.get("wait_ms") if isinstance(wait, dict) else None,
            "result": inner, "err": None if ok else str(err or "action failed"),
            "real_send": False,
        }
    except Exception as e:                                        # noqa: BLE001
        rec = {"ok": False, "service": SERVICE_PATH, "node_id": EXEC_NODE,
               "action": a, "params": params,
               "elapsed_ms": round((time.time() - t0) * 1000, 1),
               "result": {}, "err": "%s: %s" % (type(e).__name__, e),
               "real_send": False}
    with _LOCK:
        _LAST.update({"action": a, "ok": rec.get("ok"), "at": _now_iso(),
                      "cmd_id": rec.get("cmd_id"), "ms": rec.get("elapsed_ms"),
                      "err": rec.get("err"),
                      "result": {k: rec.get("result", {}).get(k)
                                 for k in ("ok", "action", "kind", "tray_busy", "tray_full",
                                           "tray_ring", "empty_pans", "stat", "err")
                                 if k in (rec.get("result") or {})}})
        _persist_locked()
    return rec


def _flow_log(job_id, msg):
    with _LOCK:
        if _JOB.get("job_id") != job_id:
            return
        line = "%s %s" % (_now_iso(), msg)
        _JOB["log"] = ((_JOB.get("log") or []) + [line])[-120:]


def _flow_update(job_id, **kw):
    with _LOCK:
        if _JOB.get("job_id") != job_id:
            return
        _JOB.update(kw)
        _persist_locked()


def _flow_stop_requested(job_id):
    with _LOCK:
        return bool(_JOB.get("stop_requested")) or _JOB.get("job_id") != job_id


def _flow_action(job_id, action, payload=None, timeout=None):
    """流程专用: 页面动作执行/绘制时心跳可能短暂超过 10s 判离线, 造成误报「场景页未连接」.
    只对提交前的连接类错误重试, 已提交命令(cmd_id)的错误不重试, 避免重复摆件."""
    tries = 45
    last = None
    for _ in range(tries):
        if _flow_stop_requested(job_id):
            return {"ok": False, "err": "stop requested", "stopped": True}
        last = run_action(action, payload or {}, timeout=timeout)
        if last.get("ok"):
            return last
        err = str(last.get("err") or "")
        if (("场景页未连接" in err) or ("scene page" in err.lower())) and not last.get("cmd_id"):
            time.sleep(0.5)
            continue
        return last
    return last or {"ok": False, "err": "scene page not connected (retry exhausted)"}


def _fusion_gate_cfg(g):
    out = dict(FUSION_GATE_DEFAULT)
    if isinstance(g, dict):
        try:
            if g.get("left_mm") is not None:
                out["left_mm"] = float(g.get("left_mm"))
        except Exception:                                         # noqa: BLE001
            pass
        try:
            if g.get("right_mm") is not None:
                out["right_mm"] = float(g.get("right_mm"))
        except Exception:                                         # noqa: BLE001
            pass
        try:
            if g.get("min_placed") is not None:
                out["min_placed"] = max(1, int(float(g.get("min_placed"))))
        except Exception:                                         # noqa: BLE001
            pass
        try:
            if g.get("timeout_s") is not None:
                out["timeout_s"] = float(g.get("timeout_s"))
        except Exception:                                         # noqa: BLE001
            pass
    return out


def _fusion_side_summary(res):
    if not isinstance(res, dict):
        return {"ok": False, "placed": 0, "err_mm": None, "err": "no_result", "steps": None}
    if res.get("placed") is not None:
        try:
            placed = int(float(res.get("placed") or 0))
        except Exception:                                         # noqa: BLE001
            placed = 0
    else:
        placed = len(res.get("results") or [])
    errs = []

    def _add(v):
        try:
            f = float(v)
            if f == f and abs(f) != float("inf"):
                errs.append(f)
        except Exception:                                         # noqa: BLE001
            pass

    for r in (res.get("results") or []):
        if isinstance(r, dict):
            _add(r.get("place_dist_mm"))
            _add(r.get("pick_dist_mm"))
    _add(res.get("endpoint_err_mm"))
    for d in (res.get("details") or []):
        if isinstance(d, dict):
            _add(d.get("endpoint_err_mm"))
    return {"ok": bool(res.get("ok")), "placed": placed,
            "err_mm": max(errs) if errs else None,
            "err": res.get("err") or None, "steps": res.get("steps")}


def _fusion_policy_summary(mr, perr):
    if perr:
        return {"ok": False, "placed": 0, "err": str(perr)}
    if not isinstance(mr, dict) or not mr:
        return None
    side = mr.get("side") if isinstance(mr.get("side"), dict) else {}
    return {"ok": bool(mr.get("ok")), "placed": int(mr.get("placed") or 0),
            "elapsed_s": mr.get("elapsed_s"), "kind": mr.get("kind") or "model_piece",
            "models": mr.get("models"),
            "side": {"L": _fusion_side_summary(side.get("L")),
                     "R": _fusion_side_summary(side.get("R"))}}


def _fusion_gate_eval(kind, mr, perr, gate, tray_ring_after=None, rmr=None):
    mr = mr if isinstance(mr, dict) else {}
    L = _fusion_side_summary((mr.get("side") or {}).get("L"))
    R = _fusion_side_summary((mr.get("side") or {}).get("R"))
    try:
        placed = int(mr.get("placed") or 0)
    except Exception:                                             # noqa: BLE001
        placed = 0
    reasons = []
    if perr:
        reasons.append("exception:%s" % perr)
    if not mr:
        reasons.append("no_result")
    elif not mr.get("ok") and placed <= 0:
        reasons.append("policy_placed_0")
    min_p = max(1, int(gate.get("min_placed") or 1))
    if placed < min_p:
        reasons.append("placed %d<%d" % (placed, min_p))
    lm = gate.get("left_mm")
    rm = gate.get("right_mm")
    if lm is not None:
        if L["placed"] > 0 and (L["err_mm"] is None or L["err_mm"] > float(lm)):
            reasons.append("left_err %smm>%s" % (L["err_mm"] if L["err_mm"] is not None else "?", lm))
        elif L["placed"] <= 0:
            reasons.append("left_not_placed" + (("(%s)" % L["err"]) if L.get("err") else ""))
    if rm is not None:
        if R["placed"] > 0 and (R["err_mm"] is None or R["err_mm"] > float(rm)):
            reasons.append("right_err %smm>%s" % (R["err_mm"] if R["err_mm"] is not None else "?", rm))
        elif R["placed"] <= 0:
            reasons.append("right_not_placed" + (("(%s)" % R["err"]) if R.get("err") else ""))
    el = mr.get("elapsed_s")
    ts = gate.get("timeout_s")
    if ts is not None and el is not None:
        try:
            if float(el) > float(ts):
                reasons.append("policy_timeout %ss>%ss" % (el, ts))
        except Exception:                                         # noqa: BLE001
            pass
    ring = tray_ring_after
    if ring is None and isinstance(rmr, dict):
        ring = rmr.get("tray_ring")
    if ring == "mixed":
        reasons.append("tray_mixed")
    elif ring and str(ring) != kind:
        reasons.append("tray_ring_after=%s" % ring)
    return {"pass": not reasons, "reason": "; ".join(reasons), "reasons": reasons,
            "left": L, "right": R, "placed": placed, "min_placed": min_p,
            "elapsed_s": el, "tray_ring_after": ring}


def _fusion_record(job_id, rec):
    """写入状态空间融合日志 (jsonl) 并同步到 runtime job 状态, 供场景页/状态空间刷新。"""
    rec = dict(rec) if isinstance(rec, dict) else {"value": rec}
    rec.setdefault("ts", int(time.time() * 1000))
    rec.setdefault("iso", _now_iso())
    rec["source"] = "space-state-space-runtime"
    try:
        os.makedirs(os.path.dirname(FUSION_LOG_PATH), exist_ok=True)
        with _FUSION_FILE_LOCK:
            with open(FUSION_LOG_PATH, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:                                        # noqa: BLE001
        rec["log_write_err"] = str(e)
    with _LOCK:
        if _JOB.get("job_id") != job_id:
            return rec
        st = _JOB.setdefault("fusion_stats", {
            "steps": 0, "policy_pass": 0, "policy_fail": 0, "rule_fallback": 0,
            "rule_only": 0, "policy_only": 0, "policy_placed": 0, "rule_ran": 0, "total_ms": 0})
        decision = rec.get("decision")
        st["steps"] = int(st.get("steps") or 0) + 1
        try:
            st["total_ms"] = float(st.get("total_ms") or 0) + float(rec.get("elapsed_ms") or 0)
        except Exception:                                         # noqa: BLE001
            pass
        if decision == "policy+rule":
            st["policy_pass"] = int(st.get("policy_pass") or 0) + 1
            st["rule_ran"] = int(st.get("rule_ran") or 0) + 1
        elif decision == "rule_fallback":
            st["policy_fail"] = int(st.get("policy_fail") or 0) + 1
            st["rule_ran"] = int(st.get("rule_ran") or 0) + 1
        elif decision == "policy":
            st["policy_only"] = int(st.get("policy_only") or 0) + 1
            if (rec.get("gate") or {}).get("pass"):
                st["policy_pass"] = int(st.get("policy_pass") or 0) + 1
            else:
                st["policy_fail"] = int(st.get("policy_fail") or 0) + 1
        elif decision == "rule":
            st["rule_only"] = int(st.get("rule_only") or 0) + 1
            st["rule_ran"] = int(st.get("rule_ran") or 0) + 1
        if rec.get("policy") and rec["policy"].get("placed"):
            try:
                st["policy_placed"] = int(st.get("policy_placed") or 0) + int(rec["policy"].get("placed") or 0)
            except Exception:                                     # noqa: BLE001
                pass
        recs = _JOB.setdefault("fusion_records", [])
        recs.append(rec)
        if len(recs) > 40:
            del recs[:-40]
        _JOB["fusion_stats"] = st
        _JOB["fusion_last"] = rec
        _persist_locked()
    _flow_log(job_id, "融合[%s] 第%s盘%s mode=%s decision=%s gate=%s ok=%s %sms" % (
        rec.get("session", ""), rec.get("tray"), TRAY_COLOR_NAMES.get(rec.get("kind"), rec.get("kind")),
        rec.get("mode"), rec.get("decision"),
        ("PASS" if (rec.get("gate") or {}).get("pass") else ("FAIL[" + str((rec.get("gate") or {}).get("reason") or "") + "]"))
        if rec.get("gate") else "-",
        rec.get("ok"), rec.get("elapsed_ms")))
    return rec


def _flow_worker(job_id, payload):
    """后端总调度: 7 盘自动流程 (红4 -> 绿2 -> 黄1); 页面是执行器.
    payload.record=True / task='teacher' 时由状态空间开启/关闭教师轨迹记录."""
    payload = payload if isinstance(payload, dict) else {}
    task_name = str(payload.get("task") or "flow_all")
    use_record = bool(payload.get("record") or task_name == "teacher")
    sequence = payload.get("sequence") or TRAY_SEQUENCE
    try:
        sequence = [str(x).lower() for x in sequence if str(x).lower() in TRAY_COLOR_NAMES]
    except Exception:                                             # noqa: BLE001
        sequence = list(TRAY_SEQUENCE)
    if not sequence:
        sequence = list(TRAY_SEQUENCE)
    max_trays = max(1, min(len(sequence), int(payload.get("max_trays") or len(sequence))))
    _ms_def = 420 if (payload.get("fusion") or payload.get("fusion_mode")) else 160
    max_steps = max(1, int(payload.get("max_steps") or _ms_def))
    skip_vision = bool(payload.get("skip_vision"))
    done = 0
    yellow_ready = False
    yellow_refills = 0
    steps = 0
    modeled_tray = -1
    model_events = []
    record_on = False
    fusion_on = bool(payload.get("fusion")) or (str(payload.get("fusion_mode") or "").lower() in ("fusion", "policy", "rule"))
    fusion_mode = str(payload.get("fusion_mode") or "rule").lower()
    if fusion_mode not in ("fusion", "policy", "rule"):
        fusion_mode = "fusion"
    fusion_gate = _fusion_gate_cfg(payload.get("gate"))
    try:
        fusion_per_tray = max(0, int(float(payload.get("model_per_tray", 1 if fusion_on else 0) or 0)))
    except Exception:                                             # noqa: BLE001
        fusion_per_tray = 1 if fusion_on else 0
    fusion_tray_hits = {}
    fusion_session = str(payload.get("session") or ("ss_fusion_%s_%s" % (job_id, int(time.time()))))
    if fusion_on:
        _flow_update(job_id, fusion_mode=fusion_mode, fusion_gate=fusion_gate,
                     fusion_stats={"steps": 0, "policy_pass": 0, "policy_fail": 0,
                                   "rule_fallback": 0, "rule_only": 0, "policy_only": 0,
                                   "policy_placed": 0, "rule_ran": 0, "total_ms": 0},
                     fusion_records=[], fusion_last=None, fusion_session=fusion_session)
    try:
        if use_record:
            _flow_update(job_id, phase="record_start", task=task_name)
            _flow_log(job_id, "👩‍🏫 教师轨迹记录: 状态空间开启 (VEH.5.522)")
            rr = _flow_action(job_id, "record_start", {}, timeout=25)
            record_on = bool(rr.get("ok"))
            _flow_log(job_id, "👩‍🏫 record_start ok=%s %s" %
                      (rr.get("ok"), rr.get("err") or ""))
            if not record_on:
                raise RuntimeError("record_start failed: %s" % (rr.get("err") or "unknown"))
        if not skip_vision:
            _flow_update(job_id, phase="vision", kind=None)
            _flow_log(job_id, "① 视觉引导: 后端发起 / vision")
            r = _flow_action(job_id, "vision", {"no_plan": (fusion_mode == "rule")},
                             timeout=payload.get("vision_timeout") or 1800)
            _flow_log(job_id, "① 视觉引导: ok=%s cmd#%s %s" %
                      (r.get("ok"), r.get("cmd_id"), r.get("err") or ""))
            if not r.get("ok"):
                raise RuntimeError("vision failed: %s" % (r.get("err") or "unknown"))

        while steps < max_steps:
            if _flow_stop_requested(job_id):
                _flow_update(job_id, running=False, ok=False, phase="stopped",
                             error="stop requested", finished_at=_now_iso())
                return
            st = _flow_action(job_id, "scene_state", {}, timeout=20)
            if not st.get("ok"):
                raise RuntimeError("scene_state failed: %s" % (st.get("err") or "unknown"))
            snap = st.get("result") or {}
            if _flow_stop_requested(job_id):
                _flow_update(job_id, running=False, ok=False, phase="stopped",
                             error="stop requested", finished_at=_now_iso())
                return

            # 满盘 -> 换 tray (第 7 盘黄盘装满后不换, 留在桌上)
            if snap.get("tray_full"):
                if done >= max_trays - 1 or (done >= len(sequence) - 1):
                    _flow_log(job_id, "✓ 第 %d 盘%s已满 (%d/%d 件), 流程完成" %
                              (done + 1, TRAY_COLOR_NAMES.get(sequence[min(done, len(sequence)-1)], ""),
                               snap.get("tray_busy"), snap.get("tray_total")))
                    _flow_update(job_id, running=False, ok=True, phase="done",
                                 trays_done=done + 1, steps=steps,
                                 finished_at=_now_iso(), error=None)
                    return
                _flow_update(job_id, phase="tray_swap", kind=sequence[min(done, len(sequence)-1)])
                _flow_log(job_id, "④ 满 tray 换盘 (第 %d 盘满 %s/%s)" %
                          (done + 1, snap.get("tray_busy"), snap.get("tray_total")))
                rs = _flow_action(job_id, "tray_swap", {}, timeout=payload.get("tray_swap_timeout") or 180)
                steps += 1
                _flow_log(job_id, "④ tray_swap ok=%s cmd#%s %s" %
                          (rs.get("ok"), rs.get("cmd_id"), rs.get("err") or ""))
                if not rs.get("ok"):
                    raise RuntimeError("tray_swap failed: %s" % (rs.get("err") or "unknown"))
                done += 1
                yellow_ready = False
                _flow_update(job_id, trays_done=done, steps=steps, phase="pick")
                time.sleep(float(payload.get("step_pause_s") or 0.35))
                continue

            if done >= max_trays:
                _flow_update(job_id, running=False, ok=True, phase="done",
                             trays_done=done, steps=steps, finished_at=_now_iso())
                return

            kind = sequence[min(done, len(sequence) - 1)]
            ring = str(snap.get("tray_ring") or "").lower()
            if ring in TRAY_COLOR_NAMES and ring != kind:
                kind = ring  # 单 tray 颜色锁: 当前 tray 已有颜色优先

            if kind == "yellow" and not yellow_ready:
                _flow_update(job_id, phase="prepare_yellow", kind="yellow")
                _flow_log(job_id, "④ 黄色阶段准备: 灰桌换黄盘 + 薄片夹")
                rp = _flow_action(job_id, "prepare_yellow", {}, timeout=payload.get("prepare_timeout") or 180)
                steps += 1
                _flow_log(job_id, "prepare_yellow ok=%s cmd#%s %s" %
                          (rp.get("ok"), rp.get("cmd_id"), rp.get("err") or ""))
                if not rp.get("ok"):
                    raise RuntimeError("prepare_yellow failed: %s" % (rp.get("err") or "unknown"))
                yellow_ready = True
                _flow_update(job_id, steps=steps)
                time.sleep(float(payload.get("step_pause_s") or 0.35))

            # 黄色拉环首批 2 盘只够 24 件; 满 24 未满 30 时再补一次黄盘, 才能装满 30 槽
            if (kind == "yellow" and yellow_ready and yellow_refills == 0
                    and not snap.get("tray_full")
                    and int(snap.get("tray_busy") or 0) >= 24
                    and int(snap.get("tray_busy") or 0) < int(snap.get("tray_total") or 30)):
                _flow_update(job_id, phase="prepare_yellow", kind="yellow")
                _flow_log(job_id, "④ 黄色第 2 批黄盘补充: 首批已到 %s/%s, 灰桌再换入 2 只黄盘" %
                          (snap.get("tray_busy"), snap.get("tray_total")))
                rp2 = _flow_action(job_id, "prepare_yellow", {},
                                   timeout=payload.get("prepare_timeout") or 180)
                steps += 1
                _flow_log(job_id, "prepare_yellow(refill) ok=%s cmd#%s %s" %
                          (rp2.get("ok"), rp2.get("cmd_id"), rp2.get("err") or ""))
                if not rp2.get("ok"):
                    raise RuntimeError("prepare_yellow refill failed: %s" %
                                       (rp2.get("err") or "unknown"))
                yellow_refills += 1
                _flow_update(job_id, steps=steps)
                time.sleep(float(payload.get("step_pause_s") or 0.35))
                continue

            _flow_update(job_id, phase="pick", kind=kind)
            fus_pending = None
            fus_t0 = time.time()
            if fusion_on:
                can_model = (kind in ("red", "green") and fusion_mode in ("fusion", "policy"))
                if can_model and fusion_mode == "fusion":
                    if fusion_per_tray <= 0:
                        can_model = False
                    elif int(fusion_tray_hits.get(done, 0)) >= fusion_per_tray:
                        can_model = False
                if can_model:
                    fusion_tray_hits[done] = int(fusion_tray_hits.get(done, 0)) + 1
                    _flow_update(job_id, phase="model_piece", kind=kind)
                    _flow_log(job_id, "🤖 状态空间融合·策略模型: 第 %d 盘%s (左 SmolVLA + 右 INTACT) mode=%s" %
                              (done + 1, TRAY_COLOR_NAMES.get(kind, kind), fusion_mode))
                    rm = _flow_action(job_id, "model_piece", {"kind": kind},
                                      timeout=payload.get("model_timeout") or 600)
                    rmr = rm.get("result") or {}
                    mr = rmr.get("model_result") or {}
                    perr = None if rm.get("ok") else (rm.get("err") or rmr.get("err") or "model_piece failed")
                    ring_after = rmr.get("tray_ring")
                    if ring_after is None and not _flow_stop_requested(job_id):
                        stx = _flow_action(job_id, "scene_state", {}, timeout=20)
                        ring_after = (stx.get("result") or {}).get("tray_ring")
                    if _flow_stop_requested(job_id):
                        _flow_update(job_id, running=False, ok=False, phase="stopped",
                                     error="stop requested", finished_at=_now_iso())
                        return
                    gate_res = _fusion_gate_eval(kind, mr, perr, fusion_gate, ring_after, rmr)
                    pol = _fusion_policy_summary(mr, perr)
                    gtxt = "PASS" if gate_res.get("pass") else ("FAIL[" + str(gate_res.get("reason") or "") + "]")
                    _flow_log(job_id, "🤖 model_piece(%s) ok=%s placed=%s gate=%s cmd#%s %s" % (
                        kind, rm.get("ok"), (mr or {}).get("placed"), gtxt,
                        rm.get("cmd_id"), rm.get("err") or ""))
                    if fusion_mode == "policy":
                        okp = bool(rm.get("ok") and (mr or {}).get("ok") and gate_res.get("pass"))
                        rec = {"tray": done + 1, "kind": kind, "mode": fusion_mode,
                               "session": fusion_session, "decision": "policy",
                               "gate": gate_res, "policy": pol, "policy_err": perr,
                               "rule_ok": None, "ok": okp,
                               "reason": gate_res.get("reason") or "",
                               "elapsed_ms": round((time.time() - fus_t0) * 1000, 1),
                               "tray_after": ring_after}
                        if not okp:
                            rec["err"] = "融合·纯策略未通过门限: " + (gate_res.get("reason") or "gate_fail")
                        _fusion_record(job_id, rec)
                        if not okp:
                            raise RuntimeError("策略未通过门限: %s" % (gate_res.get("reason") or "gate_fail"))
                        steps += 1
                        _flow_update(job_id, steps=steps, trays_done=done, kind=kind)
                        time.sleep(float(payload.get("step_pause_s") or 0.35))
                        continue
                    fus_pending = {"decision": "policy+rule" if gate_res.get("pass") else "rule_fallback",
                                   "reason": gate_res.get("reason") or "", "gate": gate_res,
                                   "policy": pol, "policy_err": perr, "fus_t0": fus_t0,
                                   "tray_ring": ring_after}
                    if not gate_res.get("pass"):
                        _flow_log(job_id, "⚠ 策略门限未过 (%s) → 规则算法兜底整拍" %
                                  (gate_res.get("reason") or ""))
                else:
                    if kind == "yellow":
                        why = "yellow_rule_only"
                    elif fusion_mode == "policy":
                        why = "policy_unsupported_kind"
                    elif fusion_mode == "rule":
                        why = "mode_rule"
                    else:
                        why = "tray_quota"
                    fus_pending = {"decision": "rule", "reason": why, "gate": None,
                                   "policy": None, "policy_err": None, "fus_t0": fus_t0,
                                   "tray_ring": None}
            elif (bool(payload.get("model_pairs")) and kind in ("red", "green")
                    and modeled_tray != done
                    and len(model_events) < int(payload.get("model_tray_limit") or 99)):
                modeled_tray = done
                _flow_update(job_id, phase="model_piece", kind=kind)
                _flow_log(job_id, "🤖 模型单拍: 第 %d 盘 %s (左 SmolVLA + 右 INTACT)" %
                          (done + 1, TRAY_COLOR_NAMES.get(kind, kind)))
                rm = _flow_action(job_id, "model_piece", {"kind": kind},
                                timeout=payload.get("model_timeout") or 600)
                rmr = rm.get("result") or {}
                ev = {"tray": done + 1, "kind": kind, "ok": bool(rm.get("ok")),
                      "placed": rmr.get("placed"), "cmd_id": rm.get("cmd_id"),
                      "err": rm.get("err"),
                      "model_result": rmr.get("model_result")}
                model_events.append(ev)
                _flow_log(job_id, "🤖 model_piece(%s) ok=%s placed=%s cmd#%s %s" %
                          (kind, ev["ok"], ev["placed"], rm.get("cmd_id"), rm.get("err") or ""))
                _flow_update(job_id, model_pieces=model_events)
                time.sleep(float(payload.get("step_pause_s") or 0.35))
            _flow_log(job_id, "② 上料第 %d 盘 %s (第 %d 拍)" %
                      (done + 1, TRAY_COLOR_NAMES.get(kind, kind), steps + 1))
            r = _flow_action(job_id, "alt_piece", {"kind": kind},
                           timeout=payload.get("piece_timeout") or 420)
            steps += 1
            rres0 = r.get("result") or {}
            yv = rres0.get("vision") or {}
            ytxt = ((" · YOLO %s框 源%s/%s 盘%s/%s" % (
                yv.get("nBox"), yv.get("srcR"), yv.get("srcL"),
                yv.get("busyR"), yv.get("busyL"))) if yv else "")
            pv = rres0.get("plan_srv") or {}
            ptxt = ((" · 服务端规划 %s件 %sms" % (pv.get("n_mod"), pv.get("plan_ms")))
                    if pv.get("service_path") else "")
            _flow_log(job_id, "② alt_piece(%s) ok=%s cmd#%s busy=%s/%s%s%s %s" %
                      (kind, r.get("ok"), r.get("cmd_id"),
                       rres0.get("tray_busy"),
                       rres0.get("tray_total"), ytxt, ptxt,
                       r.get("err") or ""))
            if fus_pending is not None:
                rres = r.get("result") or {}
                rec = {"tray": done + 1, "kind": kind, "mode": fusion_mode,
                       "session": fusion_session,
                       "decision": fus_pending.get("decision"),
                       "reason": fus_pending.get("reason") or "",
                       "gate": fus_pending.get("gate"),
                       "policy": fus_pending.get("policy"),
                       "policy_err": fus_pending.get("policy_err"),
                       "yolo": yv,
                       "rule_ok": bool(r.get("ok")),
                       "rule_skipped_full": False,
                       "ok": bool(r.get("ok")),
                       "elapsed_ms": round((time.time() - float(fus_pending.get("fus_t0") or time.time())) * 1000, 1),
                       "tray_after": rres.get("tray_ring") or fus_pending.get("tray_ring"),
                       "tray_ring_counts": rres.get("tray_ring_counts") or {},
                       "mixed_eject": rres.get("mixed_eject")}
                if not rec["ok"]:
                    rec["err"] = r.get("err") or "rule failed"
                _fusion_record(job_id, rec)
                fus_pending = None
            if not r.get("ok") and ("cancel" in str(r.get("err") or "").lower()):
                # 场景页收到停止指令 (用户点停止 / VEH.5.271 stop cmd): 按正常停止收口, 不报 error
                _flow_log(job_id, "⏹ 场景页停止指令打断上料 (cancel=%s): 流程按停止结束" % (r.get("err") or ""))
                _flow_update(job_id, running=False, ok=False, phase="stopped",
                             error="stopped: scene page cancel", finished_at=_now_iso())
                return
            if not r.get("ok"):
                # 尝试先看是否有空盘可换 (方盘空但 runAltPiece 返回 false 的边缘)
                st2 = _flow_action(job_id, "scene_state", {}, timeout=20)
                snap2 = st2.get("result") or {}
                etxt = str(r.get("err") or "")
                if "混有不同拉环" in etxt:
                    _flow_log(job_id, "④ tray 混色拒料 ring=%s counts=%s off=%s" % (
                        snap2.get("tray_ring"), snap2.get("tray_ring_counts"),
                        snap2.get("tray_ring_off")))
                    raise RuntimeError("%s 上料失败: %s" % (TRAY_COLOR_NAMES.get(kind, kind), etxt))
                if (kind == "yellow" and yellow_refills < 4 and not snap2.get("tray_full")
                        and int(snap2.get("tray_busy") or 0) < int(snap2.get("tray_total") or 30)
                        and ("可取件" in etxt or not etxt)):
                    _flow_log(job_id, "④ 黄色无可取件但 tray 未满 (%s/%s): 再补黄盘重试" %
                              (snap2.get("tray_busy"), snap2.get("tray_total")))
                    rp3 = _flow_action(job_id, "prepare_yellow", {},
                                       timeout=payload.get("prepare_timeout") or 180)
                    steps += 1
                    _flow_log(job_id, "prepare_yellow(retry) ok=%s %s" %
                              (rp3.get("ok"), rp3.get("err") or ""))
                    if not rp3.get("ok"):
                        raise RuntimeError("prepare_yellow retry failed: %s" %
                                           (rp3.get("err") or "unknown"))
                    yellow_refills += 1
                    time.sleep(float(payload.get("step_pause_s") or 0.35))
                    continue
                if snap2.get("empty_pans", 0) > 0:
                    _flow_log(job_id, "③ 方盘已空 %s 只, 自动换盘" % snap2.get("empty_pans"))
                    rh = _flow_action(job_id, "handover", {"ring": kind}, timeout=payload.get("handover_timeout") or 150)
                    steps += 1
                    _flow_log(job_id, "③ handover ok=%s %s" % (rh.get("ok"), rh.get("err") or ""))
                    if not rh.get("ok"):
                        raise RuntimeError("handover failed: %s" % (rh.get("err") or "unknown"))
                    time.sleep(float(payload.get("step_pause_s") or 0.35))
                    continue
                raise RuntimeError("%s 上料失败: %s" % (TRAY_COLOR_NAMES.get(kind, kind),
                                                       r.get("err") or "无可取件/无空槽"))

            snap_after = r.get("result") or {}
            _flow_update(job_id, steps=steps, trays_done=done, kind=kind)
            # 单侧方盘空 -> 立即换盘
            if snap_after.get("empty_pans", 0) > 0:
                _flow_log(job_id, "③ 方盘已空 %s 只, 自动换盘" % snap_after.get("empty_pans"))
                _flow_update(job_id, phase="handover")
                rh = _flow_action(job_id, "handover", {"ring": kind}, timeout=payload.get("handover_timeout") or 150)
                steps += 1
                _flow_log(job_id, "③ handover ok=%s cmd#%s %s" %
                          (rh.get("ok"), rh.get("cmd_id"), rh.get("err") or ""))
                if not rh.get("ok"):
                    raise RuntimeError("handover failed: %s" % (rh.get("err") or "unknown"))
                if not skip_vision:
                    rv = _flow_action(job_id, "vision", {"no_plan": (fusion_mode == "rule")},
                                      timeout=payload.get("vision_timeout") or 1800)
                    _flow_log(job_id, "① 换盘后重新视觉: ok=%s %s" %
                              (rv.get("ok"), rv.get("err") or ""))
                    if not rv.get("ok"):
                        raise RuntimeError("vision after handover failed: %s" %
                                           (rv.get("err") or "unknown"))
            if _flow_stop_requested(job_id):
                _flow_update(job_id, running=False, ok=False, phase="stopped",
                             error="stop requested", finished_at=_now_iso())
                return
            time.sleep(float(payload.get("step_pause_s") or 0.35))

        _flow_update(job_id, running=False, ok=True, phase="done",
                     trays_done=done, steps=steps, finished_at=_now_iso(),
                     error="max_steps reached" if steps >= max_steps else None)
    except Exception as e:                                        # noqa: BLE001
        _flow_log(job_id, "✗ flow error: %s" % e)
        _flow_update(job_id, running=False, ok=False, phase="error",
                     error="%s: %s" % (type(e).__name__, e),
                     steps=steps, trays_done=done, finished_at=_now_iso())
    finally:
        if record_on:
            rs = _flow_action(job_id, "record_stop", {}, timeout=120)
            _flow_log(job_id, "👩‍🏫 教师轨迹记录: 状态空间关闭并写盘 ok=%s %s" %
                      (rs.get("ok"), rs.get("err") or ""))
            with _LOCK:
                if _JOB.get("job_id") == job_id:
                    _JOB["record"] = {"stopped": True, "ok": bool(rs.get("ok")),
                                      "cnt": (rs.get("result") or {}).get("rec")}
                    _persist_locked()


def start_flow(payload=None):
    payload = payload if isinstance(payload, dict) else {}
    task_name = str(payload.get("task") or "flow_all")
    if task_name == "teacher":
        payload = dict(payload)
        payload.setdefault("record", True)
    if payload.get("dry_run"):
        seq = payload.get("sequence") or TRAY_SEQUENCE
        seq = [str(x).lower() for x in seq if str(x).lower() in TRAY_COLOR_NAMES] or list(TRAY_SEQUENCE)
        return {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                "dry_run": True, "sequence": seq, "trays": len(seq),
                "max_trays": int(payload.get("max_trays") or len(seq)),
                "note": "dry_run: 只返回后端流程盘序，不发场景动作"}
    connected, snap = _scene_connected("teacher")
    if not connected:
        return {"ok": False, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                "err": "教师页未连接: 需打开 /space/tray/scene_marvin_900 (role=teacher)",
                "scene_connected": False, "page_age_s": snap.get("page_age_s")}
    separate = _lanes_separate()
    with _LOCK:
        if _STUDENT_JOB.get("running") and not separate:
            return {"ok": False, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                    "err": "学生训练运行中: 先点「停止学生」再开教师流程 (或开两个页面: 一个教师页一个学生页)",
                    "student_running": True}
        if _JOB.get("running"):
            return {"ok": False, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                    "err": "flow already running", "job": _job_snapshot_locked()}
        _JOB.update({
            "running": True, "job_id": int(_JOB.get("job_id") or 0) + 1,
            "task": task_name, "phase": "starting", "started_at": _now_iso(),
            "finished_at": None, "ok": None, "error": None,
            "trays_done": 0, "steps": 0, "kind": None, "last_action": None,
            "stop_requested": False, "payload": copy.deepcopy(payload), "log": [],
        })
        jid = _JOB["job_id"]
        _persist_locked()
    t = threading.Thread(target=_flow_worker, args=(jid, copy.deepcopy(payload)),
                         name="space-scene-flow-%d" % jid, daemon=True)
    t.start()
    return {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
            "job_id": jid, "running": True, "task": task_name,
            "note": "后端已启动 7 盘自动流程; 用 GET /space/state-space/runtime 轮询状态"}


def stop_flow(payload=None):
    payload = payload if isinstance(payload, dict) else {}
    with _LOCK:
        if _JOB.get("running"):
            _JOB["stop_requested"] = True
            _JOB["phase"] = "stopping"
            _persist_locked()
        job = _job_snapshot_locked()
    stopped_scene = None
    if payload.get("abort_scene", True):
        try:
            import space_scene_cmd as CMD
            CMD.submit("action", action="stop", source=ORCH_NODE)
            stopped_scene = "stop_submitted"
        except Exception as e:                                    # noqa: BLE001
            stopped_scene = "stop_error: %s" % e
    return {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
            "stop_requested": True, "scene_stop": stopped_scene, "job": job}


def _model_warmup(svc, timeout=360):
    """POST /space/model/api/<svc>/warmup (8888 进程内模型服务); 返回响应 dict."""
    import urllib.request
    req = urllib.request.Request(
        "http://127.0.0.1:8888/space/model/api/%s/warmup" % svc,
        data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            d = json.loads(resp.read().decode("utf-8", "replace"))
            if isinstance(d, dict):
                d.setdefault("elapsed_s", round(time.time() - t0, 1))
            return d
    except Exception as e:                                         # noqa: BLE001
        return {"ok": False, "err": "%s: %s" % (type(e).__name__, e),
                "elapsed_s": round(time.time() - t0, 1)}


def _student_log(job_id, msg):
    with _LOCK:
        if _STUDENT_JOB.get("job_id") != job_id:
            return
        line = "%s %s" % (_now_iso(), msg)
        _STUDENT_JOB["log"] = ((_STUDENT_JOB.get("log") or []) + [line])[-120:]
        _persist_locked()


def _student_update(job_id, **kw):
    with _LOCK:
        if _STUDENT_JOB.get("job_id") != job_id:
            return
        _STUDENT_JOB.update(kw)
        _persist_locked()


def _student_stop_requested(job_id):
    with _LOCK:
        return bool(_STUDENT_JOB.get("stop_requested")) or _STUDENT_JOB.get("job_id") != job_id


def _student_worker(job_id, payload):
    """状态空间学生训练循环: 调 space_scene_student 启动 student_learn_scene.py,
    轮询进度/日志, 学完一轮可按需经状态空间跑一次学生闭环演示, 再自动下一轮."""
    payload = payload if isinstance(payload, dict) else {}
    max_rounds = int(payload.get("max_rounds") or 0)
    do_cycle = bool(payload.get("cycle", True))
    rounds_done = 0
    warmed = False
    cur_id = None
    cur_job_id = None
    cur_round = None
    prev_stage = ""
    last_log_at = 0.0
    ls = {}
    try:
        import space_scene_student as SST
        # 教师和学生互斥: 学生接管时先停教师流程, 等教师轨迹写盘完再读样本
        wt0 = time.time()
        wt_limit = float(payload.get("wait_teacher_s") or 300)
        wait_announced = False
        while not _student_stop_requested(job_id):
            with _LOCK:
                t_busy = bool(_JOB.get("running"))
            if not t_busy or _lanes_separate():
                if t_busy:
                    _student_log(job_id, "教师页与学生页独立通道在线: 并行运行, 不停教师流程")
                break
            if not wait_announced:
                _student_log(job_id, "教师流程仍在运行: 先停止教师并写盘轨迹, 再开始学生训练")
                _student_update(job_id, phase="waiting_teacher", stage="waiting_teacher",
                                msg="等待教师流程停止并写盘教师轨迹")
                wait_announced = True
            if time.time() - wt0 > wt_limit:
                raise RuntimeError("教师流程超过 %ds 未停止, 学生训练未启动" % int(wt_limit))
            time.sleep(1.0)
        if _student_stop_requested(job_id):
            _student_update(job_id, running=False, ok=False, phase="stopped",
                            error="stop requested", msg="学生训练已停止",
                            stage="stopped", finished_at=_now_iso())
            return
        ls = SST.learn_status(fast=True) or {}
        if ls.get("state") == "running" and ls.get("job_id"):
            cur_id = ls.get("job_id")
            cur_job_id = ls.get("job_id")
            cur_round = ls.get("round")
            _student_log(job_id, "接管已运行的学生训练 job=%s round=%s pid=%s" %
                         (cur_id, cur_round, ls.get("pid")))
            _student_update(job_id, phase="learning", stage=ls.get("stage"),
                            msg=ls.get("msg"), round=cur_round, pid=ls.get("pid"),
                            learn_job_id=cur_id)
        while not _student_stop_requested(job_id):
            if not cur_id:
                if not warmed:
                    if payload.get("skip_warmup"):
                        warmed = True
                        _student_log(job_id, "跳过模型服务预热 (数据嵌入缓存已就绪, 训练不占 GPU 服务)")
                    else:
                        _student_update(job_id, phase="warming", stage="warmup",
                                        msg="预热模型服务 SmolVLA + INTACT")
                        _student_log(job_id, "预热模型服务: SmolVLA + INTACT (避免 /stage/encode 模型未加载)")
                        for svc in ("smolvla", "intact"):
                            wr = _model_warmup(svc, timeout=int(payload.get("warmup_timeout_s") or 360))
                            if _student_stop_requested(job_id):
                                break
                            ok_wr = bool(wr.get("ok") and not wr.get("reason") and not wr.get("err"))
                            if not ok_wr and svc == "smolvla":
                                raise RuntimeError("%s warmup failed: %s" %
                                                   (svc, wr.get("reason") or wr.get("err") or str(wr)[:200]))
                            if not ok_wr:
                                # INTACT 当前环境缺 transformers.AutoModel 兼容层: 只记录, 不拦左臂训练
                                _student_log(job_id, "! %s warmup 未就绪: %s (继续; 右臂阶段可能报错)" %
                                             (svc, str(wr.get("reason") or wr.get("err") or wr)[:160]))
                                continue
                            _student_log(job_id, "%s warmup ok load_s=%s elapsed=%ss" %
                                         (svc, wr.get("load_s"), wr.get("elapsed_s")))
                        if _student_stop_requested(job_id):
                            break
                        warmed = True
                _student_update(job_id, phase="starting", msg="启动学生学习子进程",
                                stage="starting")
                body = {
                    "left_epochs": int(payload.get("left_epochs") or 12),
                    "right_epochs": int(payload.get("right_epochs") or 8),
                    "max_samples": int(payload.get("max_samples") or 1500),
                }
                for _k in ("sample_mode", "sample_episodes"):
                    if payload.get(_k):
                        body[_k] = payload.get(_k)
                if payload.get("round"):
                    body["round"] = int(payload.get("round"))
                res = SST.start_learn(body) or {}
                if not res.get("ok"):
                    raise RuntimeError("start_learn failed: %s" % (res.get("err") or "unknown"))
                cur_id = res.get("job_id")
                cur_job_id = res.get("job_id")
                cur_round = res.get("round")
                _student_log(job_id, "启动学生学习 job=%s round=%s pid=%s" %
                             (cur_id, cur_round, res.get("pid")))
                _student_update(job_id, phase="learning", round=cur_round,
                                pid=res.get("pid"), learn_job_id=cur_id,
                                stage=res.get("stage"), msg=res.get("msg"))
            while not _student_stop_requested(job_id):
                ls = SST.learn_status(fast=True) or {}
                stt = ls.get("state") or "idle"
                stage = str(ls.get("stage") or "")
                msg = str(ls.get("msg") or "")
                _student_update(job_id, stage=stage, msg=msg,
                                progress=ls.get("progress"),
                                round=ls.get("round") or cur_round,
                                pid=ls.get("pid"),
                                learn_job_id=ls.get("job_id") or cur_id,
                                learn_state=stt)
                now = time.time()
                if stage != prev_stage or (now - last_log_at) >= 15.0:
                    _student_log(job_id, "学习中 round=%s stage=%s %s" %
                                 (ls.get("round") or cur_round or "?", stage, msg))
                    prev_stage = stage
                    last_log_at = now
                if stt == "running":
                    time.sleep(1.0)
                    continue
                if stt == "done":
                    break
                if stt == "error":
                    if cur_job_id and ls.get("job_id") and ls.get("job_id") != cur_job_id:
                        # status.json 还是上一轮的旧记录: 等新子进程写入自己的状态
                        time.sleep(0.8)
                        continue
                    raise RuntimeError("student_learn error: %s" % (msg or "error"))
                time.sleep(0.8)
            if _student_stop_requested(job_id):
                break
            rounds_done += 1
            L = ls.get("left") or {}
            R = ls.get("right") or {}
            _student_log(job_id, "✓ 第 %s 轮学习完成 · 左 saved=%s · 右 saved=%s" %
                         (ls.get("round") or cur_round, L.get("saved"), R.get("saved")))
            _student_update(job_id, phase="learned", rounds_done=rounds_done,
                            stage="learned", msg="第 %s 轮学习完成" %
                            (ls.get("round") or cur_round))
            if max_rounds and rounds_done >= max_rounds:
                _student_update(job_id, running=False, ok=True, phase="done",
                                finished_at=_now_iso(), error=None)
                return
            if do_cycle:
                with _LOCK:
                    teacher_busy = bool(_JOB.get("running"))
                separate = _lanes_separate()
                connected, _ = _scene_connected("student")
                if teacher_busy and not separate:
                    _student_log(job_id, "教师流程运行中, 跳过本轮学生闭环演示 (避免抢同一场景页执行器)")
                    _student_update(job_id, last_cycle={
                        "ok": False, "err": "teacher running", "skipped": True, "at": _now_iso()})
                elif connected:
                    _student_update(job_id, phase="cycle", msg="学生模型闭环演示",
                                    stage="cycle")
                    _student_log(job_id, "学生闭环演示: 状态空间发起 / student_cycle -> 学生页通道")
                    rc = run_action("student_cycle",
                                    {"limit": int(payload.get("cycle_limit") or 1)},
                                    timeout=payload.get("cycle_timeout") or 420,
                                    lane="student")
                    _student_log(job_id, "学生闭环演示 ok=%s %s" %
                                 (rc.get("ok"), rc.get("err") or ""))
                    _student_update(job_id, last_cycle={
                        "ok": rc.get("ok"), "err": rc.get("err"), "at": _now_iso()})
                else:
                    _student_log(job_id, "场景页未连接, 跳过学生闭环演示, 继续训练")
            cur_id = None
            cur_job_id = None
            cur_round = None
            time.sleep(float(payload.get("round_pause_s") or 1.0))
        if _student_stop_requested(job_id):
            _student_update(job_id, running=False, ok=False, phase="stopped",
                            error="stop requested", msg="学生训练已停止",
                            stage="stopped", finished_at=_now_iso())
    except Exception as e:                                        # noqa: BLE001
        if _student_stop_requested(job_id):
            _student_update(job_id, running=False, ok=False, phase="stopped",
                            error="stop requested", finished_at=_now_iso())
        else:
            _student_log(job_id, "✗ student error: %s" % e)
            _student_update(job_id, running=False, ok=False, phase="error",
                            error="%s: %s" % (type(e).__name__, e),
                            stage="error", finished_at=_now_iso())


def start_student(payload=None):
    payload = payload if isinstance(payload, dict) else {}
    if payload.get("dry_run"):
        return {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                "dry_run": True, "task": "student",
                "note": "dry_run: 不启动训练进程; 正常触发会自动接管/启动 学生训练循环"}
    with _LOCK:
        if _STUDENT_JOB.get("running"):
            return {"ok": False, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                    "err": "student training already running",
                    "job": _student_job_snapshot_locked()}
        teacher_running = bool(_JOB.get("running"))
    want_cycle = bool(payload.get("cycle", True))
    connected_s, snap_s = _scene_connected("student")
    if want_cycle and not connected_s:
        return {"ok": False, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                "err": "学生页未连接或在后台: 请点右下角「并排打开学生页」/ 打开单独可见窗口 ?role=student 后再点学生",
                "student_scene_connected": False,
                "pages": {r: {"client": (v or {}).get("client"),
                              "connected": _page_conn(v),
                              "visible": ((v or {}).get("page") or {}).get("visible")}
                          for r, v in ((snap_s.get("pages") or {}).items())}}
    separate = _lanes_separate()
    stopped_teacher = False
    if teacher_running and not separate:
        # 单页互斥: 点「学生」相当于先停教师; 双页并行时教师页照常跑
        stop_flow({"abort_scene": True})
        stopped_teacher = True
    with _LOCK:
        if _STUDENT_JOB.get("running"):
            return {"ok": False, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                    "err": "student training already running",
                    "job": _student_job_snapshot_locked()}
        _STUDENT_JOB.update({
            "running": True, "job_id": int(_STUDENT_JOB.get("job_id") or 0) + 1,
            "task": "student", "phase": "starting", "started_at": _now_iso(),
            "finished_at": None, "ok": None, "error": None,
            "stage": "", "msg": "", "progress": None, "round": None,
            "rounds_done": 0, "pid": None, "learn_job_id": None, "last_cycle": None,
            "stop_requested": False, "payload": copy.deepcopy(payload), "log": [],
        })
        jid = _STUDENT_JOB["job_id"]
        _persist_locked()
    t = threading.Thread(target=_student_worker, args=(jid, copy.deepcopy(payload)),
                         name="space-scene-student-%d" % jid, daemon=True)
    t.start()
    return {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
            "job_id": jid, "running": True, "task": "student",
            "stopped_teacher": stopped_teacher,
            "separate_lanes": bool(separate),
            "note": "状态空间已接管学生训练循环; GET /space/state-space/runtime 轮询 student_job"}


def stop_student(payload=None):
    payload = payload if isinstance(payload, dict) else {}
    with _LOCK:
        if _STUDENT_JOB.get("running"):
            _STUDENT_JOB["stop_requested"] = True
            _STUDENT_JOB["phase"] = "stopping"
            _STUDENT_JOB["msg"] = "停止学生训练..."
            _persist_locked()
        job = _student_job_snapshot_locked()
    killed = None
    if payload.get("kill", True):
        try:
            import space_scene_student as SST
            ls = SST.learn_status(fast=True) or {}
            pid = int(ls.get("pid") or 0)
            if ls.get("state") == "running" and pid > 1:
                try:
                    os.kill(pid, 0)
                    os.kill(pid, signal.SIGTERM)
                    killed = pid
                except OSError:
                    killed = None
        except Exception:                                         # noqa: BLE001
            killed = None
    return {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
            "stop_requested": True, "killed_pid": killed, "job": job}


def trigger(payload=None):
    """场景页「教师/学生」按钮的统一触发入口; 状态空间自动接管/停止对应训练通道."""
    payload = payload if isinstance(payload, dict) else {}
    client = str(payload.get("client") or "").strip()
    if client:
        snap = _scene_snapshot()
        active_clients = [str(c) for c in (snap.get("active_clients") or []) if c]
        if active_clients and client not in active_clients:
            return {"ok": False, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                    "err": "本页不是当前执行页（当前场景页 client=%s）: 请刷新本页或只保留一个同角色场景页" %
                           (",".join(c[:8] for c in active_clients)),
                    "client": client, "active_clients": active_clients,
                    "scene_connected": snap.get("page_connected")}
    mode = str(payload.get("mode") or payload.get("role") or "teacher").strip().lower()
    op = str(payload.get("op") or "toggle").strip().lower()
    if mode in ("teacher", "教师", "老师"):
        mode = "teacher"
        with _LOCK:
            running = bool(_JOB.get("running"))
        want_stop = (op in ("stop", "off", "false", "0")) or (op in ("toggle", "") and running)
        if want_stop:
            res = stop_flow(payload)
            res["action"] = "teacher_stop"
        elif running:
            with _LOCK:
                j = _job_snapshot_locked()
            res = {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                   "already": True, "running": True, "task": j.get("task"),
                   "job_id": j.get("job_id"), "job": j}
        else:
            p = dict(payload)
            p["task"] = "teacher"
            p.setdefault("record", True)
            res = start_flow(p)
            res["action"] = "teacher_start"
    elif mode in ("student", "学生", "学习"):
        mode = "student"
        with _LOCK:
            running = bool(_STUDENT_JOB.get("running"))
        want_stop = (op in ("stop", "off", "false", "0")) or (op in ("toggle", "") and running)
        if want_stop:
            res = stop_student(payload)
            res["action"] = "student_stop"
        elif running:
            with _LOCK:
                j = _student_job_snapshot_locked()
            res = {"ok": True, "service": SERVICE_PATH, "node_id": ORCH_NODE,
                   "already": True, "running": True, "task": "student",
                   "job_id": j.get("job_id"), "job": j}
        else:
            res = start_student(payload)
            res["action"] = "student_start"
    else:
        return {"ok": False, "service": SERVICE_PATH,
                "err": "mode 必须是 teacher 或 student"}
    with _LOCK:
        job = _job_snapshot_locked()
        sj = _student_job_snapshot_locked()
    out = {
        "ok": bool(res.get("ok", res.get("running", False))),
        "service": SERVICE_PATH, "node_id": ORCH_NODE,
        "mode": mode, "op": op, "action": res.get("action"),
        "result": res,
        "teacher_running": bool(job.get("running")),
        "student_running": bool(sj.get("running")),
        "teacher_job": job, "student_job": sj,
    }
    if not out["ok"] and res.get("err"):
        out["err"] = res.get("err")
    if mode == "student" and isinstance(res, dict) and res.get("stopped_teacher"):
        out["msg"] = "学生接管: 正在停止教师流程并写盘教师轨迹, 写盘后自动开始学生训练"
    return out


def status_payload():
    with _LOCK:
        job = _job_snapshot_locked()
        sj = _student_job_snapshot_locked()
        last = copy.deepcopy(_LAST)
    snap = _scene_snapshot()
    pages_sum = {}
    for _r, _info in (snap.get("pages") or {}).items():
        _pg = _info.get("page") or {}
        pages_sum[_r] = {
            "role": _r, "client": _info.get("client"),
            "connected": bool(_info.get("page_connected")) and _page_conn(_info),
            "page_age_s": _info.get("page_age_s"),
            "visible": _pg.get("visible"), "action": _pg.get("action"),
            "rt_version": _pg.get("rt_version"),
        }
    learn = None
    try:
        import space_scene_student as SST
        ls = SST.learn_status(fast=True) or {}
        learn = {k: ls.get(k) for k in ("ok", "state", "job_id", "pid", "stage", "msg",
                                        "round", "last_round", "progress", "left_rows",
                                        "right_rows", "counts", "updated_at") if k in ls}
    except Exception:                                             # noqa: BLE001
        pass
    return {
        "ok": True, "service": SERVICE_PATH,
        "name": "状态空间场景运行时 (后端流程状态机; 场景页只做渲染/执行器)",
        "running": bool(job.get("running")) or bool(sj.get("running")),
        "job": job, "teacher_job": job, "teacher_running": bool(job.get("running")),
        "student_job": sj, "student_running": bool(sj.get("running")),
        "learn": learn,
        "last": last,
        "scene_connected": snap.get("page_connected"),
        "teacher_scene_connected": bool((pages_sum.get("teacher") or {}).get("connected")),
        "student_scene_connected": bool((pages_sum.get("student") or {}).get("connected")),
        "lanes_separate": bool((pages_sum.get("teacher") or {}).get("connected")
                               and (pages_sum.get("student") or {}).get("connected")),
        "pages": pages_sum,
        "page_age_s": snap.get("page_age_s"),
        "page": snap.get("page") or {},
        "pending": snap.get("pending"),
        "running_cmd": snap.get("running"),
        "last_cmd": snap.get("last"),
        "real_send": False, "real_motion": False,
        "tray_sequence": TRAY_SEQUENCE,
        "api": {
            "status": "GET /space/state-space/runtime",
            "trigger": "POST /space/state-space/runtime/trigger {mode: teacher|student, op: toggle|start|stop} 场景页教师/学生按钮自动触发",
            "action": "POST /space/state-space/runtime/action {action: scene_state|alt_piece|tray_swap|handover|toolchange|prepare_yellow|flip|vision|record_start|record_stop|student_cycle|reset}",
            "flow": "POST /space/state-space/runtime/flow {dry_run?, max_trays?, max_steps?, skip_vision?, task?}",
            "stop": "POST /space/state-space/runtime/stop {}",
            "student": "POST /space/state-space/runtime/student/start|stop {left_epochs?, right_epochs?, max_samples?, max_rounds?, cycle?}",
            "run_alias": "POST /space/state-space/run {stage: scene_state|tray_swap|handover|toolchange|prepare_yellow|alt_piece|dual_arm|flow_all|teacher_loop|student_learn|teacher|student|action}",
        },
    }


if __name__ == "__main__":
    import sys
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()
    if cmd == "status":
        print(json.dumps(status_payload(), ensure_ascii=False, indent=1))
    elif cmd == "flow-dry":
        print(json.dumps(start_flow({"dry_run": True}), ensure_ascii=False, indent=1))
    else:
        print("usage: python3 tools/space_scene_runtime.py status|flow-dry")

# -*- coding: utf-8 -*-
"""总调度服务 (/space/skill/orchestrate) —— 状态空间 VEH.5.522

把「① 视觉引导 → ② 上料(红色拉环直入) → ⑦ 上料翻面(绿色拉环经翻转电机)」
编排成一次自动调度; 不需要人工在场景页点按钮。

调用链:
  VEH.5.522 总调度 (/space/skill/orchestrate)
    → VEH.5.271 动作执行器 (/space/skill/exec)
      → Three.js 场景页指令通道 (/space/tray/scene/cmd.json / cmd_ack)
        → 页面左右臂执行 (_redSideRun / _flipSideRun / runVision)
  感知节点 VEH.5.252 / 规划 VEH.5.261 / 运动规划 VEH.5.267 / 放置 VEH.5.270 /
  翻转 SK13 VEH.5.268 由场景页同一链路调用, 数据口径一致。

接口:
  GET  /space/skill/orchestrate           状态 (hook 安全, 无副作用)
  POST /space/skill/orchestrate {"task":"auto|cycle|vision|red|green",
                                 "limit":1, "wait":false}
       limit=1: 每侧只做 1 件 (调度冒烟); limit=0: 全量
  GET  /space/skill/orchestrate/last.json 最近一次调度记录
"""
from __future__ import annotations

import json
import os
import threading
import time

import space_exec_service as EX
import space_scene_cmd as CMD

SERVICE_PATH = "/space/skill/orchestrate"
NODE_ID = "VEH.5.522"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN_PATH = os.path.join(ROOT, "zmax_data", "state_space_orchestrator_last.json")
_LOCK = threading.RLock()
_RUN = {"running": False, "run_id": 0, "task": None, "stages": [],
        "ok": None, "err": None, "started_at": None, "finished_at": None,
        "ms": None, "limit": None, "source": "VEH.5.522"}


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _sequence(task):
    t = str(task or "auto").lower()
    if t in ("auto", "cycle", "all", "full", "全流程"):
        return [("vision", "vision"), ("red", "load_red"), ("green", "load_green")]
    if t in ("vision", "vis", "视觉引导"):
        return [("vision", "vision")]
    if t in ("red", "load_red", "load", "上料"):
        return [("red", "load_red")]
    if t in ("green", "load_green", "flip", "flip_load", "上料翻面"):
        return [("green", "load_green")]
    raise ValueError("unknown task: %r (use auto|cycle|vision|red|green)" % task)


def status_payload():
    with _LOCK:
        run = json.loads(json.dumps(_RUN, ensure_ascii=False))
    snap = CMD.snapshot(include_history=5)
    return {
        "ok": True,
        "service": SERVICE_PATH,
        "node_id": NODE_ID,
        "name": "总调度 (自动 视觉引导→上料→上料翻面)",
        "running": run.get("running"),
        "run": run,
        "scene_connected": snap.get("page_connected"),
        "page_age_s": snap.get("page_age_s"),
        "page": snap.get("page") or {},
        "pending": snap.get("pending"),
        "running_cmd": snap.get("running"),
        "last_cmd": snap.get("last"),
        "real_send": False,
        "api": {
            "status": "GET /space/skill/orchestrate",
            "start": "POST /space/skill/orchestrate {task:auto|vision|red|green,limit:1,wait:false}",
            "last": "GET /space/skill/orchestrate/last.json",
        },
    }


def _run_task(run_id, task, limit, timeout):
    seq = _sequence(task)
    t_all = time.time()
    stages = _RUN["stages"]
    ok_all = True
    err_all = None
    for name, action in seq:
        st = {"name": name, "action": action, "ok": None, "ms": None,
              "cmd_id": None, "started_at": _now_iso(), "err": None, "result": None}
        with _LOCK:
            stages.append(st)
        t0 = time.time()
        try:
            body = {"op": "action", "action": action, "wait": True, "timeout": timeout}
            if limit is not None and action in ("load_red", "load_green"):
                body["limit"] = limit
            r = EX.exec_api(body)
            cmd = r.get("cmd") or {}
            st["cmd_id"] = cmd.get("id")
            res = r.get("result") or {}
            inner = res.get("result") if isinstance(res.get("result"), dict) else {}
            st["ok"] = bool(r.get("ok"))
            st["err"] = r.get("err") or res.get("err")
            st["result"] = {k: inner.get(k) for k in
                            ("action", "frozen", "done", "total", "limit", "stat") if k in inner}
            if inner.get("done") is not None:
                st["done"] = inner.get("done")
            if inner.get("total") is not None:
                st["total"] = inner.get("total")
        except Exception as e:                                     # noqa: BLE001
            st["ok"] = False
            st["err"] = "%s: %s" % (type(e).__name__, e)
        st["ms"] = round((time.time() - t0) * 1000, 1)
        st["finished_at"] = _now_iso()
        if not st["ok"]:
            ok_all = False
            err_all = st.get("err") or ("stage %s failed" % name)
            break
    with _LOCK:
        _RUN.update({"running": False, "ok": ok_all, "err": err_all,
                     "finished_at": _now_iso(),
                     "ms": round((time.time() - t_all) * 1000, 1),
                     "run_id": run_id})
        snap = json.loads(json.dumps(_RUN, ensure_ascii=False))
    snap["scene"] = CMD.snapshot(include_history=1).get("page")
    try:
        _atomic_write(RUN_PATH, snap)
    except Exception:                                              # noqa: BLE001
        pass


def orchestrate_api(body):
    global _RUN
    body = body if isinstance(body, dict) else {}
    try:
        seq = _sequence(body.get("task") or body.get("action") or "auto")
    except Exception as e:                                         # noqa: BLE001
        return {"ok": False, "service": SERVICE_PATH, "node_id": NODE_ID, "err": str(e)}
    try:
        if not EX.status_payload().get("scene_connected"):
            return {"ok": False, "service": SERVICE_PATH, "node_id": NODE_ID,
                    "err": "场景页未连接: 请先打开并保持 http://127.0.0.1:8888/space/tray/scene 页面在线",
                    "scene_connected": False}
    except Exception:                                              # noqa: BLE001
        pass
    with _LOCK:
        if _RUN.get("running"):
            return {"ok": False, "service": SERVICE_PATH, "node_id": NODE_ID,
                    "err": "orchestrator busy", "running": True, "run": _RUN}
        if body.get("limit") is None:
            limit = 1 if any(a in ("load_red", "load_green") for _, a in seq) else None
        else:
            limit = max(0, int(body.get("limit") or 0))
        timeout = float(body.get("timeout") or 180.0)
        run_id = int(_RUN.get("run_id") or 0) + 1
        _RUN = {"running": True, "run_id": run_id,
                "task": str(body.get("task") or "auto"),
                "limit": limit, "stages": [], "ok": None, "err": None,
                "started_at": _now_iso(), "finished_at": None, "ms": None,
                "source": "VEH.5.522"}
    th = threading.Thread(target=_run_task, args=(run_id, body.get("task") or "auto", limit, timeout),
                          name="orchestrator-%d" % run_id, daemon=True)
    th.start()
    if body.get("wait"):
        th.join(timeout + 5.0)
        with _LOCK:
            run = json.loads(json.dumps(_RUN, ensure_ascii=False))
        out = {"ok": bool(run.get("ok")), "service": SERVICE_PATH, "node_id": NODE_ID,
               "run": run, "started": True}
        if run.get("running"):
            out.update({"ok": False, "err": "still running"})
        return out
    return {"ok": True, "service": SERVICE_PATH, "node_id": NODE_ID,
            "accepted": True, "run_id": run_id, "task": _RUN.get("task"),
            "limit": limit, "sequence": [a for _, a in seq],
            "started": True}

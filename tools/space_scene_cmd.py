# -*- coding: utf-8 -*-
"""8888 进程内 · Three.js 场景指令通道 (state-space → 场景页实时驱动)

用途: 状态空间动作执行器 (VEH.5.271) / 总调度服务 (VEH.5.522) 往
/space/tray/scene 页面下发实时指令，不依赖浏览器按钮。

协议:
  POST /space/tray/scene/cmd_ack   {"id":N,"status":"running|done|error","ok":true,"result":{...}}
  GET  /space/tray/scene/cmd.json?since=N  → 下一条 pending 指令 (没有则 cmd:null)
  POST /space/tray/scene/arm_state {"R":{q,tcp}, "L":{q,tcp}, "busy":bool, "action":str}
  GET  /space/tray/scene/arm_state.json    → 场景页最新上报 + 指令队列快照

指令 kind:
  joint  {side,q[6],deg?,dur_ms?}    绝对关节角直驱 (插值不瞬移)
  tcp    {side,xyz:[x,y,z],dur_ms?}  TCP 世界坐标 → 加权 IK → 直驱
  action {action:"vision|load_red|load_green|stop|reset", limit?}
"""
from __future__ import annotations

import os
import threading
import time

_LOCK = threading.RLock()
_SEQ = 0
_CMDS = {}                 # id -> cmd dict
_ORDER = []                # ids sorted
_STATE = {
    "page": {},            # 场景页最近一次 arm_state 上报 (仅接受带 client 的新版页面)
    "page_t": 0.0,
    "page_seq": 0,
    "client": "",
}
MAX_HISTORY = 80
# 活跃页面粘性窗口: 当前 active client 在 STICKY_S 秒内持续心跳时, 其它可见标签页/无头页的
# 心跳只忽略不抢占, 避免多页面(例如遗留的无头 CDP 场景页)每隔几百毫秒轮流改 active client,
# 导致 reset/load_red/load_green 被拆到不同页面执行(状态错位, load_green 报无件可取).
STICKY_S = float(os.environ.get("ZMAX_SCENE_STICKY_S", "3.0"))


def _now():
    return time.time()


def submit(kind, replace=None, **kw):
    """提交一条指令; replace=(kind,side) 时清掉同键尚未开始的旧指令 (实时关节流防积压)."""
    global _SEQ
    with _LOCK:
        if replace:
            rk = tuple(replace)
            for cid in list(_ORDER):
                c = _CMDS.get(cid)
                if (c and c.get("status") == "pending"
                        and (c.get("kind"), c.get("side")) == rk):
                    c["status"] = "cancelled"
                    c["ok"] = False
                    c["err"] = "superseded"
                    c["finished_at"] = _now()
        _SEQ += 1
        cid = _SEQ
        cmd = {"id": cid, "kind": str(kind), "status": "pending",
               "ok": None, "err": None, "result": None,
               "created_at": _now(), "created_iso": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "started_at": None, "finished_at": None}
        for k, v in kw.items():
            if v is not None:
                cmd[k] = v
        _CMDS[cid] = cmd
        _ORDER.append(cid)
        while len(_ORDER) > MAX_HISTORY:
            old = _ORDER.pop(0)
            _CMDS.pop(old, None)
        return dict(cmd)


def poll(since=0, client=None):
    """取 id>since 的最早 pending 指令.

    多标签页防抢指令: 只把指令发给「最近心跳上报且带 client 的页面」——
    旧版/僵尸标签页的轮询 (无 client 或非当前 client) 拿不到任何指令, 不会把
    新指令抢走回一个 unknown cmd kind。
    """
    try:
        since = int(since or 0)
    except Exception:                                              # noqa: BLE001
        since = 0
    with _LOCK:
        active = str(_STATE.get("client") or "")
        if not client or not active or str(client) != active:
            return None
        for cid in _ORDER:
            c = _CMDS.get(cid)
            if (c and c["id"] > since and c["status"] == "pending"):
                return dict(c)
    return None


def get(cid):
    with _LOCK:
        c = _CMDS.get(int(cid))
        return dict(c) if c else None


def ack(cid, status=None, ok=None, result=None, err=None):
    try:
        cid = int(cid)
    except Exception:                                              # noqa: BLE001
        return {"ok": False, "err": "bad id"}
    with _LOCK:
        c = _CMDS.get(cid)
        if not c:
            return {"ok": False, "err": "unknown id %s" % cid}
        st = str(status or "").lower()
        if st:
            if st == "running":
                c["status"] = "running"
                c["started_at"] = c.get("started_at") or _now()
            elif st in ("done", "error", "cancelled"):
                c["status"] = st
                c["ok"] = bool(ok) if ok is not None else (st == "done")
                c["result"] = result
                c["err"] = err
                c["finished_at"] = _now()
            else:
                c["status"] = st
        if ok is not None and st not in ("running",):
            c["ok"] = bool(ok)
        if result is not None:
            c["result"] = result
        if err:
            c["err"] = str(err)
        return {"ok": True, "id": cid, "status": c["status"],
                "elapsed_ms": round(((c.get("finished_at") or _now())
                                     - (c.get("created_at") or _now())) * 1000, 1)}


def wait_cmd(cid, timeout=120.0, poll_s=0.08):
    """阻塞等待指令终态 (done/error/cancelled); 返回最终 cmd dict + ok/err/timeout."""
    t0 = _now()
    while True:
        c = get(cid)
        if c is None:
            return {"ok": False, "err": "unknown command %s" % cid}
        if c.get("status") in ("done", "error", "cancelled"):
            out = dict(c)
            out["wait_ms"] = round((_now() - t0) * 1000, 1)
            out["ok"] = bool(c.get("ok")) and c.get("status") == "done"
            if not out["ok"] and not out.get("err"):
                out["err"] = c.get("status")
            return out
        if _now() - t0 > timeout:
            return {"ok": False, "id": cid, "status": c.get("status"),
                    "err": "timeout %.1fs waiting for scene page" % timeout,
                    "timeout": True, "wait_ms": round((_now() - t0) * 1000, 1)}
        time.sleep(poll_s)


def set_page_state(payload):
    if not isinstance(payload, dict):
        payload = {}
    client = str(payload.get("client") or "").strip()
    with _LOCK:
        # 旧版/僵尸标签页 (无 client) 或后台标签页 (visible!=true) 的心跳直接忽略:
        # 既不更新 active client, 也不覆盖当前可见页面状态, 防止旧标签把指令抢走。
        if not client:
            return {"ok": True, "ignored": "legacy page heartbeat (no client)",
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        if payload.get("visible") is not True:
            return {"ok": True, "ignored": "hidden/legacy tab heartbeat (visible!=true)",
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        cur = str(_STATE.get("client") or "")
        now = _now()
        if cur and cur != client and _STATE.get("page_t") and (now - _STATE["page_t"]) < STICKY_S:
            return {"ok": True, "ignored": "another active scene page is alive (sticky client)",
                    "active_client": cur,
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        if cur and cur != client:
            # 页面刷新/换标签页时，旧页面正在执行的指令不会再有 ack；
            # 标成 error 让 wait_cmd/orchestrate 立即失败，避免整条链卡死在 running。
            for cid in list(_ORDER):
                c = _CMDS.get(cid)
                if c and c.get("status") == "running":
                    c["status"] = "error"
                    c["ok"] = False
                    c["err"] = "stale: scene page client changed/reloaded"
                    c["finished_at"] = now
        _STATE["page"] = payload
        _STATE["client"] = client
        _STATE["page_t"] = _now()
        _STATE["page_seq"] += 1
    return {"ok": True, "page_seq": _STATE["page_seq"],
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def snapshot(include_history=10):
    with _LOCK:
        now = _now()
        page = _STATE["page"]
        out = {
            "ok": True,
            "service": "/space/scene_cmd",
            "seq": _SEQ,
            "page": page,
            "page_age_s": round(now - _STATE["page_t"], 2) if _STATE["page_t"] else None,
            "page_connected": bool(_STATE.get("client") and _STATE["page_t"] and (now - _STATE["page_t"]) < 3.0),
            "client": _STATE.get("client") or None,
            "page_seq": _STATE["page_seq"],
            "pending": sum(1 for c in _CMDS.values() if c.get("status") == "pending"),
            "running": sum(1 for c in _CMDS.values() if c.get("status") == "running"),
            "last": (dict(_CMDS[_ORDER[-1]]) if _ORDER and _ORDER[-1] in _CMDS else None),
            "history": [dict(_CMDS[i]) for i in _ORDER[-max(1, int(include_history)):] if i in _CMDS],
        }
        return out


def reset():
    global _SEQ
    with _LOCK:
        _CMDS.clear()
        _ORDER.clear()
        _SEQ = 0
        _STATE.update({"page": {}, "page_t": 0.0, "page_seq": 0, "client": ""})
    return {"ok": True}

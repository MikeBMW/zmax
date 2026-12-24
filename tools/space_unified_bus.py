# -*- coding: utf-8 -*-
"""🌐 统一数据空间 · 单表总线 (8888 进程内)

一句话: 8888 进程里**只有一张表** `_T`(id -> 消息记录), 记忆总线(topic 最新值)、
场景指令队列(cmd 状态机)、场景页上报(arm_state) 都是这张表里的行;
`_TOPIC` 只是 topic -> 最新 state 行 id 的索引指针, 不是第二份数据。

口径:
  · state 行: 每个 topic 只保留最新一条 (覆盖写; 旧行从 _T 里删掉)
  · cmd   行: 保留状态机 pending→running→done/error + 历史(MAX_CMD_HISTORY),
              同一时刻可多条 pending, 页面用 since=上一 id 续读不漏不重
  · 全表共用一把锁 + 一个单调 seq (记录 id), 所有行带 ts/ts_iso/age_s/source/status
  · 兼容: space_memory_bus / space_scene_cmd 作为薄壳转调本模块 (外部 API 不变)

本模块不做任何 I/O, 不碰真机; 纯进程内状态。
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time

_LOCK = threading.RLock()
_SEQ = [0]
_T = {}            # 唯一一张表: id -> record (state 行 + cmd 行)
_TOPIC = {}        # topic -> 最新 state 行 id (索引)
_CMD_ORDER = []    # cmd 行 id 索引 (按提交顺序)
_PAGE = {"page": {}, "page_t": 0.0, "page_seq": 0, "client": ""}
_STATS = {"state_pub": 0, "cmd_pub": 0, "errors": 0}
MAX_CMD_HISTORY = 80
STICKY_S = float(os.environ.get("ZMAX_SCENE_STICKY_S", "3.0"))
FRESH_S = 10.0


def _now():
    return time.time()


def _iso(ts=None):
    return time.strftime("%Y-%m-%dT%H:%M:%S%z",
                         time.localtime(ts if ts is not None else time.time()))


def _size_of(v):
    try:
        return len(json.dumps(v, ensure_ascii=False, default=str))
    except Exception:                                              # noqa: BLE001
        return -1


def _json_safe(v, max_chars=None):
    try:
        s = json.dumps(v, ensure_ascii=False, default=str)
    except Exception:                                              # noqa: BLE001
        s = json.dumps({"repr": repr(v)[:400]}, ensure_ascii=False)
    if max_chars and len(s) > max_chars:
        return {"_truncated": True, "_size": len(s), "_preview": s[:max_chars]}
    try:
        return json.loads(s)
    except Exception:                                              # noqa: BLE001
        return {"_repr": s[:max_chars or 400]}


# ───────────────────────── state 行 (topic 最新值) ─────────────────────────

def publish_state(topic, value, *, source="", ts=None, status="ok", meta=None):
    """写一条 state 行 (同 topic 旧行删除, 只留最新)。返回 record 视图。"""
    topic = str(topic)
    with _LOCK:
        _SEQ[0] += 1
        mid = _SEQ[0]
        ts = float(ts if ts is not None else _now())
        rec = {"id": mid, "topic": topic, "kind": "state",
               "ts": ts, "ts_iso": _iso(ts), "status": str(status or "ok"),
               "source": str(source or ""), "value": value, "meta": meta or {}}
        old = _TOPIC.get(topic)
        if old is not None:
            _T.pop(old, None)
        _T[mid] = rec
        _TOPIC[topic] = mid
        _STATS["state_pub"] += 1
        return _state_view(rec, with_value=False)


def _state_view(rec, with_value=True, max_chars=4000):
    if not isinstance(rec, dict):
        return None
    ts = rec.get("ts") or 0.0
    age = max(0.0, _now() - ts)
    out = {"topic": rec.get("topic"), "id": rec.get("id"), "kind": "state",
           "source": rec.get("source") or "", "status": rec.get("status") or "ok",
           "ts": ts, "ts_iso": rec.get("ts_iso"), "age_s": round(age, 2),
           "fresh": age <= FRESH_S, "value_bytes": _size_of(rec.get("value"))}
    if rec.get("meta"):
        out["meta"] = rec["meta"]
    if with_value:
        out["value"] = _json_safe(copy.deepcopy(rec.get("value")), max_chars=max_chars)
    else:
        out["value_preview"] = _json_safe(copy.deepcopy(rec.get("value")), max_chars=240)
    return out


def get_state(topic, raw=False, max_age_s=None, max_chars=4000):
    """按 topic 取最新 state 行。raw=True 返回记录副本(不截断)。"""
    with _LOCK:
        mid = _TOPIC.get(str(topic))
        rec = _T.get(mid) if mid is not None else None
        if rec is None:
            return None
        if max_age_s is not None and (_now() - float(rec.get("ts") or 0.0)) > float(max_age_s):
            return None
        if raw:
            return copy.deepcopy(rec)
        return _state_view(rec, with_value=True, max_chars=max_chars)


def state_records(source=None, prefix=None):
    """返回 [(topic, rec_copy), ...] (给兼容层读原始 value)。"""
    with _LOCK:
        out = []
        for topic, mid in list(_TOPIC.items()):
            rec = _T.get(mid)
            if rec is None:
                continue
            if source is not None and rec.get("source") != source:
                continue
            if prefix and not topic.startswith(prefix):
                continue
            out.append((topic, copy.deepcopy(rec)))
        return out


def drop_state(topic, source=None):
    with _LOCK:
        mid = _TOPIC.get(str(topic))
        if mid is None:
            return 0
        if source is not None and _T.get(mid, {}).get("source") != source:
            return 0
        _T.pop(mid, None)
        _TOPIC.pop(str(topic), None)
        return 1


# ───────────────────────── cmd 行 (场景指令队列) ─────────────────────────

def _cmd_view(c):
    if not isinstance(c, dict):
        return None
    return {k: copy.deepcopy(v) for k, v in c.items()
            if not str(k).startswith("_") and k not in ("topic",)}


def _publish_cmd_state_locked():
    """把「最近一条 cmd」作为 state topic 快照写进同一张表 (页面/上游可直接看)。"""
    last = _cmd_view(_T.get(_CMD_ORDER[-1])) if _CMD_ORDER and _CMD_ORDER[-1] in _T else None
    pub = {"seq": _SEQ[0],
           "pending": sum(1 for i in _CMD_ORDER if _T.get(i, {}).get("status") == "pending"),
           "running": sum(1 for i in _CMD_ORDER if _T.get(i, {}).get("status") == "running"),
           "last": last}
    publish_state("scene.cmd.last", pub, source="cmd_queue")


def submit_cmd(kind, replace=None, **kw):
    """提交一条指令 (与旧 space_scene_cmd.submit 同名同义)。"""
    with _LOCK:
        if replace:
            rk = tuple(replace)
            for cid in list(_CMD_ORDER):
                c = _T.get(cid)
                if (c and c.get("status") == "pending"
                        and (c.get("kind"), c.get("side")) == rk):
                    c["status"] = "cancelled"
                    c["ok"] = False
                    c["err"] = "superseded"
                    c["finished_at"] = _now()
        _SEQ[0] += 1
        cid = _SEQ[0]
        now = _now()
        cmd = {"id": cid, "kind": str(kind), "status": "pending",
               "ok": None, "err": None, "result": None,
               "created_at": now, "created_iso": _iso(now),
               "started_at": None, "finished_at": None,
               "_rec": "cmd", "topic": "scene.cmd"}
        for k, v in kw.items():
            if v is not None:
                cmd[k] = v
        _T[cid] = cmd
        _CMD_ORDER.append(cid)
        while len(_CMD_ORDER) > MAX_CMD_HISTORY:
            old = _CMD_ORDER.pop(0)
            _T.pop(old, None)
        _STATS["cmd_pub"] += 1
        _publish_cmd_state_locked()
        return _cmd_view(cmd)


def poll_cmd(since=0, client=None):
    try:
        since = int(since or 0)
    except Exception:                                              # noqa: BLE001
        since = 0
    with _LOCK:
        active = str(_PAGE.get("client") or "")
        if not client or not active or str(client) != active:
            return None
        for cid in _CMD_ORDER:
            c = _T.get(cid)
            if c and c.get("id", 0) > since and c.get("status") == "pending":
                return _cmd_view(c)
    return None


def get_cmd(cid):
    try:
        cid = int(cid)
    except Exception:                                              # noqa: BLE001
        return None
    with _LOCK:
        c = _T.get(cid)
        if not c or c.get("_rec") != "cmd":
            return None
        return _cmd_view(c)


def ack_cmd(cid, status=None, ok=None, result=None, err=None):
    try:
        cid = int(cid)
    except Exception:                                              # noqa: BLE001
        return {"ok": False, "err": "bad id"}
    with _LOCK:
        c = _T.get(cid)
        if not c or c.get("_rec") != "cmd":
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
        out = {"ok": True, "id": cid, "status": c["status"],
               "elapsed_ms": round(((c.get("finished_at") or _now())
                                    - (c.get("created_at") or _now())) * 1000, 1)}
        _publish_cmd_state_locked()
        return out


def wait_cmd(cid, timeout=120.0, poll_s=0.08):
    t0 = _now()
    while True:
        c = get_cmd(cid)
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
        if not client:
            return {"ok": True, "ignored": "legacy page heartbeat (no client)",
                    "ts": _iso()}
        if payload.get("visible") is not True:
            return {"ok": True, "ignored": "hidden/legacy tab heartbeat (visible!=true)",
                    "ts": _iso()}
        cur = str(_PAGE.get("client") or "")
        now = _now()
        if cur and cur != client and _PAGE.get("page_t") and (now - _PAGE["page_t"]) < STICKY_S:
            return {"ok": True, "ignored": "another active scene page is alive (sticky client)",
                    "active_client": cur, "ts": _iso()}
        if cur and cur != client:
            for cid in list(_CMD_ORDER):
                c = _T.get(cid)
                if c and c.get("status") == "running":
                    c["status"] = "error"
                    c["ok"] = False
                    c["err"] = "stale: scene page client changed/reloaded"
                    c["finished_at"] = now
        _PAGE["page"] = payload
        _PAGE["client"] = client
        _PAGE["page_t"] = now
        _PAGE["page_seq"] += 1
        publish_state("scene.arm_state", payload, source="scene_page",
                      ts=float(payload.get("ts") or 0.0) / 1000.0 if payload.get("ts") else now)
    return {"ok": True, "page_seq": _PAGE["page_seq"], "ts": _iso()}


def scene_snapshot(include_history=10):
    with _LOCK:
        now = _now()
        hist = [ _cmd_view(_T[i]) for i in _CMD_ORDER[-max(1, int(include_history)):] if i in _T ]
        return {
            "ok": True,
            "service": "/space/scene_cmd",
            "seq": max((c.get("id", 0) for c in hist), default=_SEQ[0]),
            "page": copy.deepcopy(_PAGE["page"]),
            "page_age_s": round(now - _PAGE["page_t"], 2) if _PAGE["page_t"] else None,
            "page_connected": bool(_PAGE.get("client") and _PAGE["page_t"]
                                   and (now - _PAGE["page_t"]) < 3.0),
            "client": _PAGE.get("client") or None,
            "page_seq": _PAGE["page_seq"],
            "pending": sum(1 for i in _CMD_ORDER if _T.get(i, {}).get("status") == "pending"),
            "running": sum(1 for i in _CMD_ORDER if _T.get(i, {}).get("status") == "running"),
            "last": (_cmd_view(_T.get(_CMD_ORDER[-1])) if _CMD_ORDER else None),
            "history": hist,
        }


def reset_cmds():
    with _LOCK:
        for cid in list(_CMD_ORDER):
            _T.pop(cid, None)
        _CMD_ORDER.clear()
        _PAGE.update({"page": {}, "page_t": 0.0, "page_seq": 0, "client": ""})
    return {"ok": True}


# ───────────────────────── 全表快照 (页面/接口) ─────────────────────────

def snapshot_all(with_value=True, max_chars=4000, history=10):
    with _LOCK:
        topics = {}
        for topic, mid in sorted(_TOPIC.items()):
            rec = _T.get(mid)
            if rec is not None:
                topics[topic] = _state_view(rec, with_value=with_value, max_chars=max_chars)
        hist = [_cmd_view(_T[i]) for i in _CMD_ORDER[-max(1, int(history)):] if i in _T]
        return {
            "ok": True,
            "service": "/space/dataspace",
            "single_table": True,
            "table": "_T (id -> record; state 行 + cmd 行)",
            "seq": _SEQ[0],
            "n_topics": len(topics),
            "n_cmds": len(_CMD_ORDER),
            "n_records": len(_T),
            "stats": dict(_STATS),
            "updated_at": _iso(),
            "topics": topics,
            "cmd": {
                "pending": sum(1 for i in _CMD_ORDER if _T.get(i, {}).get("status") == "pending"),
                "running": sum(1 for i in _CMD_ORDER if _T.get(i, {}).get("status") == "running"),
                "last": (_cmd_view(_T.get(_CMD_ORDER[-1])) if _CMD_ORDER else None),
                "history": hist,
            },
        }


def table_stats():
    with _LOCK:
        n_state = sum(1 for r in _T.values() if r.get("_rec") != "cmd")
        n_cmd = len(_CMD_ORDER)
        return {"ok": True, "seq": _SEQ[0], "records": len(_T), "state_rows": n_state,
                "cmd_rows": n_cmd, "topics": len(_TOPIC), "stats": dict(_STATS)}

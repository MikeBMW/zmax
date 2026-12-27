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
def _new_page():
    return {"page": {}, "page_t": 0.0, "page_seq": 0, "client": ""}


_PAGES = {"teacher": _new_page(), "student": _new_page()}
_PAGE = _PAGES["teacher"]      # 兼容旧调用: 主/教师页
_STATS = {"state_pub": 0, "cmd_pub": 0, "errors": 0}
MAX_CMD_HISTORY = 80
STICKY_S = float(os.environ.get("ZMAX_SCENE_STICKY_S", "30.0"))
FRESH_S = 10.0


def _norm_role(role):
    r = str(role or "").strip().lower()
    return r if r in ("teacher", "student") else "teacher"


def _role_live_locked(role, now=None, limit=3.0):
    pg = _PAGES.get(role) or {}
    t = float(pg.get("page_t") or 0.0)
    if not pg.get("client") or not t:
        return False
    if now is None:
        now = _now()
    if (now - t) >= limit:
        return False
    return (pg.get("page") or {}).get("visible", True) is True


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
        cmd["lane"] = _norm_role(cmd.get("lane") or "teacher")
        _T[cid] = cmd
        _CMD_ORDER.append(cid)
        while len(_CMD_ORDER) > MAX_CMD_HISTORY:
            old = _CMD_ORDER.pop(0)
            _T.pop(old, None)
        _STATS["cmd_pub"] += 1
        _publish_cmd_state_locked()
        return _cmd_view(cmd)


def poll_cmd(since=0, client=None, role=None):
    try:
        since = int(since or 0)
    except Exception:                                              # noqa: BLE001
        since = 0
    with _LOCK:
        if not client:
            return None
        r = str(role or "").strip().lower()
        if r not in ("teacher", "student"):
            r = ""
            for rr in ("teacher", "student"):
                if str(_PAGES[rr].get("client") or "") == str(client):
                    r = rr
                    break
            if not r:
                return None
        if str(client) != str(_PAGES[r].get("client") or ""):
            return None
        student_page_ok = _role_live_locked("student", limit=3.0)
        for cid in _CMD_ORDER:
            c = _T.get(cid)
            if not c or c.get("id", 0) <= since or c.get("status") != "pending":
                continue
            lane = _norm_role(c.get("lane") or "teacher")
            if lane == r:
                return _cmd_view(c)
            # 只有一个默认/教师页时, 学生通道指令回落到该页执行 (兼容单页面老用法)
            if r == "teacher" and lane == "student" and not student_page_ok:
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
        now = _now()
        role_in = str(payload.get("role") or "").strip().lower()
        if role_in in ("teacher", "student"):
            role = role_in
        else:
            # 同一 client 已经占了一个角色就固定住, 不能因为下一次心跳又补到另一角色
            existing_role = ""
            for rr in ("teacher", "student"):
                if str(_PAGES[rr].get("client") or "") == client:
                    existing_role = rr
                    break
            if existing_role:
                role = existing_role
            else:
                # 没带 role 的场景页自动补位: 先教师, 教师已占则学生, 两个都占则按教师(被动页)
                def _busy(rr):
                    pg0 = _PAGES[rr]
                    return bool(pg0.get("client") and pg0.get("page_t")
                                and (now - pg0["page_t"]) < STICKY_S
                                and (pg0.get("page") or {}).get("visible", True))
                if not _busy("teacher"):
                    role = "teacher"
                elif not _busy("student"):
                    role = "student"
                else:
                    role = "teacher"
        payload = dict(payload)
        payload["role"] = role
        pg = _PAGES[role]
        cur = str(pg.get("client") or "")
        if payload.get("visible") is not True:
            if cur and client == cur:
                # 当前角色执行页切到后台: 记录 visible=False 但不再算“连接中”; 可见副页可立即接手
                pg["page"] = payload
                pg["page_t"] = now
                pg["page_seq"] += 1
                publish_state("scene.arm_state" if role == "teacher" else "scene.arm_state.student",
                              payload, source="scene_page",
                              ts=float(payload.get("ts") or 0.0) / 1000.0 if payload.get("ts") else now)
                return {"ok": True, "active": True, "hidden": True, "role": role,
                        "page_seq": pg["page_seq"], "ts": _iso()}
            return {"ok": True, "ignored": "hidden/legacy tab heartbeat (visible!=true)",
                    "role": role, "ts": _iso()}
        cur_ver = 0
        try:
            cur_ver = int(((pg.get("page") or {}).get("rt_version")) or 0)
        except Exception:                                         # noqa: BLE001
            cur_ver = 0
        try:
            new_ver = int(payload.get("rt_version") or 0)
        except Exception:                                         # noqa: BLE001
            new_ver = 0
        cur_visible = bool(((pg.get("page") or {}).get("visible", True)))
        if cur and cur != client and new_ver < cur_ver:
            # 旧页 (低版本 JS) 永远不能从新页接管; 防止渲染线程忙 >STICKY_S 时旧页抢走指令
            return {"ok": True, "ignored": "newer scene page already active (rt_version)",
                    "active_client": cur, "active_version": cur_ver, "role": role, "ts": _iso()}
        # 同角色粘性: 仅当前角色执行页 visible=True 且心跳新鲜时拒绝另一个可见页;
        # 执行页切后台(visible=False)或已 stale ⇒ 当前可见页立即接手
        if (cur and cur != client and cur_visible and pg.get("page_t")
                and (now - pg["page_t"]) < STICKY_S and new_ver <= cur_ver):
            return {"ok": True, "ignored": "another active scene page is alive (sticky client)",
                    "active_client": cur, "role": role, "ts": _iso()}
        if cur and cur != client:
            for cid in list(_CMD_ORDER):
                c = _T.get(cid)
                if c and c.get("status") == "running" and _norm_role(c.get("lane") or "teacher") == role:
                    c["status"] = "error"
                    c["ok"] = False
                    c["err"] = "stale: scene page client changed/reloaded"
                    c["finished_at"] = now
        pg["page"] = payload
        pg["client"] = client
        pg["page_t"] = now
        pg["page_seq"] += 1
        publish_state("scene.arm_state" if role == "teacher" else "scene.arm_state.student",
                      payload, source="scene_page",
                      ts=float(payload.get("ts") or 0.0) / 1000.0 if payload.get("ts") else now)
        seq = pg["page_seq"]
    return {"ok": True, "active": True, "role": role, "page_seq": seq, "ts": _iso()}


def scene_snapshot(include_history=10, role=None):
    with _LOCK:
        now = _now()
        hist = [ _cmd_view(_T[i]) for i in _CMD_ORDER[-max(1, int(include_history)):] if i in _T ]
        pages = {}
        for rr in ("teacher", "student"):
            pg = _PAGES[rr]
            age = round(now - pg["page_t"], 2) if pg.get("page_t") else None
            pages[rr] = {
                "role": rr,
                "page": copy.deepcopy(pg["page"]),
                "page_age_s": age,
                "page_connected": bool(pg.get("client") and pg.get("page_t")
                                       and (now - pg["page_t"]) < 3.0
                                       and (pg.get("page") or {}).get("visible", True) is True),
                "client": pg.get("client") or None,
                "page_seq": pg["page_seq"],
            }
        if role:
            pr = _norm_role(role)
        elif pages["teacher"]["client"] or pages["teacher"]["page"]:
            pr = "teacher"
        elif pages["student"]["client"] or pages["student"]["page"]:
            pr = "student"
        else:
            pr = "teacher"
        p = pages[pr]
        return {
            "ok": True,
            "service": "/space/scene_cmd",
            "seq": max((c.get("id", 0) for c in hist), default=_SEQ[0]),
            "page": p["page"],
            "page_age_s": p["page_age_s"],
            "page_connected": p["page_connected"],
            "client": p["client"],
            "role": pr,
            "page_seq": p["page_seq"],
            "pages": pages,
            "active_clients": [pages[r]["client"] for r in ("teacher", "student") if pages[r]["client"]],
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
        for pg in _PAGES.values():
            pg.update({"page": {}, "page_t": 0.0, "page_seq": 0, "client": ""})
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

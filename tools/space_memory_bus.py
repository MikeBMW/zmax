# -*- coding: utf-8 -*-
"""状态空间 · 进程内记忆总线 (in-process memory bus)

给 8888 space_server 进程用的共享数据总线:
- 每个 hook 节点一次求值 = 一次 call(inputs) -> value; 返回值按 node_id 存进进程内 dict
- 下游节点从总线取上游节点的最新值 (同一进程内零序列化, 不绕 HTTP 自环)
- hook 点三种:
    service  : /space/... 服务 (优先走同进程适配器直接调 Python 函数; 无适配器的才走 loopback HTTP, transport 如实标)
    function : "module:func" (直接 import 调 Python 函数)
    db       : sqlite 只读 SQL (SELECT/WITH/PRAGMA/EXPLAIN)
- 每条记忆带 ts / age_s / seq / calls / kind / transport / ok / err, 消费方可按新鲜度判据取用
- 真相声明: 跨进程/子进程的 hook (如 YOLO worker 8899) transport 标 http-loopback, 不冒充 inproc
"""
from __future__ import annotations

import copy
import importlib
import inspect
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPACE_BASE = os.environ.get("ZMAX_SPACE_BASE", "http://127.0.0.1:8888")
DEFAULT_DB = os.path.join(ROOT, "data", "database", "zmax", "zmax_engineering.db")

import space_unified_bus as _UB   # 🌐 统一数据空间单表: 记忆总线行与指令队列行同一张表

_LOCK = threading.RLock()
_SEQ = {"put": 0, "calls": 0, "errors": 0}

_SQL_READ_OK = ("select", "with", "pragma", "explain")


def now_iso(ts=None):
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(ts if ts is not None else time.time()))


def _json_safe(v, max_chars=None):
    """把任意返回值转成可 JSON 化的结构; 超长截断成 preview。"""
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


def _size_of(v):
    try:
        return len(json.dumps(v, ensure_ascii=False, default=str))
    except Exception:                                              # noqa: BLE001
        return -1


def put(node_id, value, *, kind="service", target="", endpoint=None, transport="inproc",
        ok=True, err=None, ms=0.0, inputs_from=None, meta=None):
    """把一次节点求值结果写入记忆总线 (覆盖该 node_id 的上一条记忆)。"""
    nid = str(node_id)
    ts = time.time()
    with _LOCK:
        _SEQ["put"] += 1
        old = {}
        try:
            _rec = _UB.get_state(nid, raw=True)
            if _rec and isinstance(_rec.get("value"), dict):
                old = _rec["value"]
        except Exception:                                          # noqa: BLE001
            old = {}
        entry = {
            "node_id": nid,
            "value": value,
            "kind": kind,
            "target": target or "",
            "endpoint": endpoint,
            "transport": transport,
            "ok": bool(ok),
            "err": (str(err) if err else None),
            "ms": round(float(ms or 0.0), 1),
            "ts": ts,
            "ts_iso": now_iso(ts),
            "seq": _SEQ["put"],
            "calls": int(old.get("calls") or 0) + 1,
            "inputs_from": list(inputs_from) if inputs_from else [],
            "meta": meta or {},
            "value_bytes": _size_of(value),
        }
        _UB.publish_state(nid, entry, source="memory_bus", ts=ts)
        if not entry["ok"]:
            _SEQ["errors"] += 1
        return _view(entry, with_value=False)


def _view(entry, with_value=True, max_chars=2000):
    if not isinstance(entry, dict):
        return None
    ts = entry.get("ts") or 0.0
    v = {
        "node_id": entry.get("node_id"),
        "kind": entry.get("kind"),
        "target": entry.get("target") or "",
        "endpoint": entry.get("endpoint"),
        "transport": entry.get("transport"),
        "ok": entry.get("ok"),
        "err": entry.get("err"),
        "ms": entry.get("ms"),
        "ts": ts,
        "ts_iso": entry.get("ts_iso"),
        "age_s": round(max(0.0, time.time() - ts), 2),
        "seq": entry.get("seq"),
        "calls": entry.get("calls"),
        "inputs_from": entry.get("inputs_from") or [],
        "value_bytes": entry.get("value_bytes"),
        "fresh": (time.time() - ts) <= 10.0,
    }
    if with_value:
        v["value"] = _json_safe(copy.deepcopy(entry.get("value")), max_chars=max_chars)
    else:
        val = entry.get("value")
        prev = _json_safe(val, max_chars=240)
        v["value_preview"] = prev
    return v


def get(key, max_age_s=None, with_value=True, max_chars=2000):
    """按 node_id 读记忆; max_age_s 给定时过期返回 None (新鲜度判据)。"""
    with _LOCK:
        _rec = _UB.get_state(str(key), raw=True)
        e = _rec.get("value") if isinstance(_rec, dict) else None
        if not isinstance(e, dict):
            return None
        if max_age_s is not None and (time.time() - float(e.get("ts") or 0.0)) > float(max_age_s):
            return None
        return _view(e, with_value=with_value, max_chars=max_chars)


def value(key, default=None):
    with _LOCK:
        _rec = _UB.get_state(str(key), raw=True)
        e = _rec.get("value") if isinstance(_rec, dict) else None
        return copy.deepcopy(e.get("value")) if isinstance(e, dict) else default


def snapshot(with_value=False, max_age_s=None, max_value_chars=2000, prefix=None):
    with _LOCK:
        entries = {}
        for k, _r in sorted(_UB.state_records(source="memory_bus")):
            e = _r.get("value") if isinstance(_r, dict) else None
            if not isinstance(e, dict):
                continue
            if prefix and not k.startswith(prefix):
                continue
            if max_age_s is not None and (time.time() - float(e.get("ts") or 0.0)) > float(max_age_s):
                continue
            entries[k] = _view(e, with_value=with_value, max_chars=max_value_chars)
        return {
            "ok": True,
            "service": "/space/state-space/memory_bus",
            "scope": "进程内 (8888 space_server, 单进程多线程)",
            "n": len(entries),
            "seq": _SEQ["put"],
            "calls": _SEQ["calls"],
            "errors": _SEQ["errors"],
            "updated_at": now_iso(),
            "note": "记忆总线: 每个 hook 节点一次求值一条记忆; 带 ts/age_s/transport; 进程重启清空",
            "entries": entries,
        }


def clear(node_id=None):
    with _LOCK:
        if node_id is None:
            recs = _UB.state_records(source="memory_bus")
            for topic, _r in recs:
                _UB.drop_state(topic, source="memory_bus")
            return {"ok": True, "cleared": len(recs)}
        had = _UB.drop_state(str(node_id), source="memory_bus")
        return {"ok": True, "cleared": int(had), "node_id": str(node_id)}


def upstream_values(links, node_id):
    """按画布 links 取入边上游节点的最新记忆值 {upstream_id: value}."""
    up = {}
    nid = str(node_id)
    for l in (links or []):
        if not isinstance(l, dict):
            continue
        if str(l.get("t") or l.get("to") or "") != nid:
            continue
        fid = str(l.get("f") or l.get("from") or "")
        if not fid:
            continue
        e = get(fid, with_value=True, max_chars=None)
        if e is not None:
            up[fid] = e.get("value")
    return up


# ───────────────────────── service: 同进程适配器 + loopback 兜底 ─────────────────────────

def _inproc_call(path, method, body):
    """8888 进程内已知服务 → Python 函数直调。返回 (code, out) 或 None (未适配需 HTTP)。"""
    p = path.split("?")[0].rstrip("/")
    meth = str(method or "GET").upper()
    b = body if isinstance(body, dict) else ({} if meth == "POST" else None)
    if p.startswith("/space/manifold"):
        import space_manifold_service as MF
        sub = p[len("/space/manifold"):] or "/status"
        code, out = MF.dispatch(meth, sub, b if meth == "POST" else None)
        return code, out
    if p in ("/space/plan/task_plan", "/space/plan/task_plan.json",
             "/space/plan/plan", "/space/plan/plan.json",
             "/space/plan/api/task_plan", "/space/plan/api/plan",
             "/space/plan/api/task_plan.json"):
        import space_plan_service as PL
        return 200, PL.task_plan(b)
    if p in ("/space/plan/task_ik", "/space/plan/task_ik.json",
             "/space/plan/ik", "/space/plan/ik.json",
             "/space/plan/api/task_ik", "/space/plan/api/ik",
             "/space/plan/api/task_ik.json"):
        import space_plan_service as PL
        return 200, PL.task_ik(b)
    if p in ("/space/plan/precision", "/space/plan/precision.json",
             "/space/plan/api/precision", "/space/plan/api/precision.json"):
        import space_plan_service as PL
        return 200, PL.precision_api(b)
    if p in ("/space/skill/precision", "/space/skill/precision.json",
             "/space/skill/api/precision", "/space/skill/api/precision.json"):
        import space_skill_service as SK
        return 200, SK.precision_api(b)
    if p in ("/space/skill/flip", "/space/skill/flip.json",
             "/space/skill/api/flip", "/space/skill/api/flip.json"):
        import space_flip_service as FL
        return 200, FL.flip_api(b)
    if p in ("/space/skill/exec", "/space/skill/exec.json",
             "/space/skill/api/exec", "/space/skill/api/exec.json"):
        import space_exec_service as EX
        return 200, (EX.exec_api(b) if meth == "POST" else EX.status_payload())
    if p in ("/space/skill/orchestrate", "/space/skill/orchestrate.json",
             "/space/skill/api/orchestrate", "/space/skill/api/orchestrate.json"):
        import space_orchestrator_service as OR
        return 200, (OR.orchestrate_api(b) if meth == "POST" else OR.status_payload())
    if p in ("/space/tray/scene/nav", "/space/tray/scene/nav.json",
             "/space/nav", "/space/nav.json"):
        import space_nav_service as NV
        return 200, (NV.nav_api(b) if meth == "POST" else NV.status_payload(live=True))
    if p in ("/space/tray/scene/scene.json", "/space/tray/scene/json"):
        import space_tray_scene_page as TS
        return 200, TS.scene_payload()
    return None


def call_service(path, method="GET", body=None, timeout=180):
    """调用 /space 服务: 先同进程适配器, 没适配才 loopback HTTP。返回 (code, out, ms, transport)."""
    t0 = time.time()
    meth = str(method or "GET").upper()
    try:
        r = _inproc_call(path, meth, body)
    except Exception as e:                                         # noqa: BLE001
        return 500, {"ok": False, "err": "inproc adapter: %s: %s" % (type(e).__name__, e)}, \
            round((time.time() - t0) * 1000, 1), "inproc"
    if r is not None:
        code, out = r
        return code, out, round((time.time() - t0) * 1000, 1), "inproc"
    # loopback HTTP
    url = SPACE_BASE + path
    data = None
    if meth == "GET":
        if isinstance(body, dict) and body:
            q = urllib.parse.urlencode(body, doseq=True)
            url += ("&" if "?" in url else "?") + q
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=meth,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                j = json.loads(raw)
            except Exception:                                      # noqa: BLE001
                j = {"raw": raw[:300]}
            return resp.status, j, round((time.time() - t0) * 1000, 1), "http-loopback"
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read().decode("utf-8", "replace"))
        except Exception:                                          # noqa: BLE001
            j = {"err": str(e)}
        return e.code, j, round((time.time() - t0) * 1000, 1), "http-loopback"
    except Exception as e:                                         # noqa: BLE001
        return 0, {"ok": False, "err": "http: %s: %s" % (type(e).__name__, e)}, \
            round((time.time() - t0) * 1000, 1), "http-loopback"


# ───────────────────────── function hook ─────────────────────────

def call_function(target, inputs=None, timeout=None):
    """直接调 Python 函数: target = 'module:func' 或 'module.func'. 返回 (value, call_style)."""
    if not isinstance(target, str) or not target.strip():
        raise ValueError("function hook 需要 target='module:func'")
    t = target.strip()
    if ":" in t:
        mod_name, fn_name = t.split(":", 1)
    elif "." in t:
        mod_name, fn_name = t.rsplit(".", 1)
    else:
        raise ValueError("function target 需形如 'module:func' (收到 %r)" % target)
    mod = importlib.import_module(mod_name)
    fn = getattr(mod, fn_name)
    if not callable(fn):
        raise ValueError("target 不可调用: %s" % target)
    try:
        sig = inspect.signature(fn)
        params = list(sig.parameters.values())
        positional = [p for p in params
                      if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.VAR_POSITIONAL)]
        if len(positional) >= 1:
            return fn(inputs if inputs is not None else {}), "fn(inputs)"
        return fn(), "fn()"
    except (ValueError, TypeError) as e:
        # signature 读不到/调用签名不匹配时, 退回无参调用
        if "signature" in str(e).lower() or "unexpected keyword" in str(e).lower():
            return fn(), "fn()"
        raise


# ───────────────────────── db hook ─────────────────────────

def validate_sql(sql):
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("db hook 需要非空 sql")
    s = sql.strip()
    # 去注释后看首个关键字
    first = s.split()[0].lower().strip("(")
    if first not in _SQL_READ_OK:
        raise ValueError("db hook 只允许只读 SQL (SELECT/WITH/PRAGMA/EXPLAIN), 收到 %r" % first)
    if ";" in s.rstrip(";"):
        raise ValueError("db hook 只允许单条 SQL")
    return s


def resolve_db_path(db):
    p = str(db or DEFAULT_DB).strip()
    if p.startswith("sqlite:///"):
        p = p[len("sqlite:///"):]
    if not os.path.isabs(p):
        p = os.path.join(ROOT, p)
    if not os.path.isfile(p):
        raise ValueError("数据库不存在: %s" % p)
    return p


def call_db(db, sql, params=None, limit=500):
    """sqlite 只读查询. 返回 {"db", "sql", "columns", "rows", "n", "truncated"}."""
    path = resolve_db_path(db)
    s = validate_sql(sql)
    lim = max(1, min(int(limit or 500), 5000))
    uri = "file:%s?mode=ro" % urllib.parse.quote(path)
    con = sqlite3.connect(uri, uri=True, timeout=5)
    try:
        cur = con.cursor()
        cur.execute(s, list(params) if isinstance(params, (list, tuple)) else [])
        cols = [d[0] for d in (cur.description or [])]
        rows = cur.fetchmany(lim + 1)
        trunc = len(rows) > lim
        rows = rows[:lim]
        return {
            "db": os.path.relpath(path, ROOT) if path.startswith(ROOT) else path,
            "sql": s,
            "columns": cols,
            "rows": [dict(zip(cols, r)) for r in rows],
            "n": len(rows),
            "truncated": trunc,
        }
    finally:
        con.close()


# ───────────────────────── hook dispatch + memory put ─────────────────────────

def call_hook(entry, node_id, inputs=None, timeout=180):
    """按 hook 记录 (kind=service|function|db) 求值一次, 结果写进记忆总线, 返回总线视图。"""
    if not isinstance(entry, dict):
        raise ValueError("hook entry 必须是 dict")
    kind = str(entry.get("kind") or "service").lower()
    inputs = inputs if isinstance(inputs, dict) else {}
    t0 = time.time()
    ok, err, value, transport, target, endpoint = False, None, None, "inproc", "", None
    try:
        if kind == "service":
            svc = entry.get("service")
            if not svc:
                raise ValueError("service hook 缺 service 路径")
            endpoint = entry.get("endpoint") or _default_endpoint(svc)
            meth = str(entry.get("method") or ("POST" if endpoint.startswith("POST ") else "GET")).upper()
            ep = endpoint
            if endpoint.startswith("POST ") or endpoint.startswith("GET "):
                m2, ep = endpoint.split(" ", 1)
                meth = m2.upper()
            body = entry.get("body")
            body = copy.deepcopy(body) if body is not None else None
            if meth == "POST" and inputs:
                if not isinstance(body, dict):
                    body = {}
                # 每个上游值单独限长: 避免 1 个 247KB 的 scene 源把整包打成 _truncated, 下游读不到 192 维潜向量
                body.setdefault("_bus_upstream", {str(k): _json_safe(v, max_chars=8000)
                                                  for k, v in inputs.items()})
            code, out, ms, transport = call_service(ep, meth, body if meth == "POST" else
                                                    (body if isinstance(body, dict) else None),
                                                    timeout=timeout)
            ok = 200 <= int(code) < 300 and not (isinstance(out, dict) and out.get("ok") is False)
            if not ok and err is None:
                err = "HTTP %s" % code
            value = out
            target = svc
            endpoint = "%s %s" % (meth, ep)
        elif kind == "function":
            target = entry.get("target") or ""
            value, style = call_function(target, inputs)
            transport = "python-call(%s)" % style
            ok = True
        elif kind == "db":
            target = entry.get("target") or ""
            body = entry.get("body") if isinstance(entry.get("body"), dict) else {}
            sql = body.get("sql") or entry.get("sql")
            value = call_db(target, sql, params=body.get("params"), limit=body.get("limit") or 500)
            transport = "sqlite-ro"
            ok = True
        else:
            raise ValueError("未知 hook kind: %r (只支持 service/function/db)" % kind)
    except Exception as e:                                         # noqa: BLE001
        ok = False
        err = "%s: %s" % (type(e).__name__, e)
        if value is None:
            value = {"ok": False, "err": err}
    ms = round((time.time() - t0) * 1000, 1)
    with _LOCK:
        _SEQ["calls"] += 1
    return put(node_id, value, kind=kind, target=target, endpoint=endpoint,
               transport=transport, ok=ok, err=err, ms=ms,
               inputs_from=list(inputs.keys()) if inputs else [])


def _default_endpoint(svc):
    s = str(svc or "").strip().rstrip("/")
    table = {
        "/space/tray/scene": "GET /space/tray/scene/scene.json",
        "/space/model/yolo": "GET /space/model/yolo.json",
        "/space/plan": "POST /space/plan/task_plan",
        "/space/plan/ik": "POST /space/plan/task_ik",
        "/space/manifold": "GET /space/manifold/api/v1/manifold/status",
        "/space/skill/precision": "POST /space/skill/precision",
    }
    if s in table:
        return table[s]
    return "GET " + s


if __name__ == "__main__":
    print(json.dumps(snapshot(with_value=True), ensure_ascii=False, indent=1)[:3000])

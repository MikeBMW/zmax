# -*- coding: utf-8 -*-
"""HTTP service contract (``/api/v1/state-space``).

Every response uses the standard envelope from :mod:`models`:
``{"ok": true, "api_version": "v1", "service": "lerobot.state_space", "data": ..., "meta": ...}``
or ``{"ok": false, "error": {"code", "message", "detail"}, ...}``.

The legacy ``/space/state-space/*`` routes stay untouched; this module is the
versioned, product-facing surface.
"""
from __future__ import annotations

import time
from urllib.parse import parse_qs, unquote

from .errors import MethodNotAllowedError, NotFoundError, ValidationError
from .models import (API_VERSION, FRAMEWORK_NAME, FRAMEWORK_VERSION, SERVICE_BASE,
                     failure_from_exception, success)
from .runtime import get_runtime

_TRUE = ("1", "true", "yes", "on", "y")


def _bool(v, default=False):
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    if isinstance(v, (list, tuple)):
        v = v[0] if v else ""
    return str(v).strip().lower() in _TRUE


def _q(qs, key, default=None):
    if not isinstance(qs, dict):
        return default
    v = qs.get(key, default)
    if isinstance(v, (list, tuple)):
        return v[0] if v else default
    return v


def _openapi():
    def op(summary, tag, *, params=None, body=None, responses=None):
        o = {"summary": summary, "tags": [tag]}
        if params:
            o["parameters"] = params
        if body is not None:
            o["requestBody"] = {"required": True, "content": {"application/json": {"schema": body}}}
        o["responses"] = responses or {"200": {"description": "standard success envelope"}}
        return o

    node_param = {"name": "node_id", "in": "path", "required": True, "schema": {"type": "string"}}
    topic_param = {"name": "topic", "in": "path", "required": True, "schema": {"type": "string"}}
    arm_param = {"name": "arm", "in": "path", "required": True,
                 "schema": {"type": "string", "description": "L|R|leftArm|rightArm"}}
    hook_body = {"type": "object", "properties": {
        "node_id": {"type": "string"},
        "kind": {"type": "string", "enum": ["service", "function", "db"]},
        "service": {"type": "string", "description": "e.g. /space/dataspace/state"},
        "method": {"type": "string", "enum": ["GET", "POST"]},
        "body": {"type": "object"},
        "note": {"type": "string"},
        "target": {"type": "string", "description": "module:func or sqlite path"},
        "endpoint": {"type": "string"},
        "db": {"type": "string"},
        "sql": {"type": "string"},
    }}
    return {
        "openapi": "3.0.3",
        "info": {"title": "Z-MAX State Space Framework API", "version": FRAMEWORK_VERSION,
                 "description": "Product API for the state-space canvas runtime "
                                "(nodes / hooks / unified bus / run_hooked)."},
        "servers": [{"url": SERVICE_BASE}],
        "tags": [{"name": "meta"}, {"name": "flow"}, {"name": "nodes"},
                 {"name": "hooks"}, {"name": "bus"}, {"name": "execution"},
                 {"name": "robot"}],
        "x-api-version": API_VERSION,
        "x-envelope": {
            "success": {"ok": True, "api_version": API_VERSION, "service": FRAMEWORK_NAME,
                        "data": "<endpoint-specific>", "meta": {"ts": "ISO8601", "elapsed_ms": 0}},
            "error": {"ok": False, "api_version": API_VERSION, "service": FRAMEWORK_NAME,
                      "error": {"code": "NOT_FOUND|VALIDATION_ERROR|HOOK_EXECUTION_ERROR|UPSTREAM_ERROR|INTERNAL_ERROR",
                                "message": "human readable", "detail": None},
                      "meta": {"ts": "ISO8601"}},
        },
        "paths": {
            "/": {"get": op("API index (endpoint list)", "meta")},
            "/health": {"get": op("Liveness + flow source fingerprint", "meta")},
            "/status": {"get": op("Framework status (flow / hooks / memory bus)", "meta")},
            "/openapi.json": {"get": op("This OpenAPI document", "meta")},
            "/flow": {"get": op("Full flow graph (nodes/links) + topology + validation", "flow",
                                params=[{"name": "include_nodes", "in": "query", "schema": {"type": "boolean"}},
                                        {"name": "include_links", "in": "query", "schema": {"type": "boolean"}}])},
            "/nodes": {"get": op("All canvas nodes with hook views + active_flow edges", "nodes")},
            "/nodes/{node_id}": {"get": op("Single node", "nodes", params=[node_param])},
            "/hooks": {
                "get": op("Hook registry (counts + per-node views)", "hooks"),
                "post": op("Install hook on node (body.node_id required)", "hooks", body=hook_body)},
            "/hooks/{node_id}": {
                "get": op("Single node hook", "hooks", params=[node_param]),
                "post": op("Install hook on path node", "hooks", params=[node_param], body=hook_body)},
            "/hooks/{node_id}/unhook": {"post": op("Remove hook (reset to suspended)", "hooks", params=[node_param])},
            "/hooks/suspend_all": {"post": op("Suspend all hooks", "hooks")},
            "/services": {"get": op("Hookable /space services catalogue", "hooks")},
            "/bus": {"get": op("Unified bus snapshot (state topics + cmd summary)", "bus",
                               params=[{"name": "prefix", "in": "query", "schema": {"type": "string"}},
                                       {"name": "with_value", "in": "query", "schema": {"type": "boolean"}},
                                       {"name": "max_chars", "in": "query", "schema": {"type": "integer"}}])},
            "/bus/topics": {"get": op("List bus topic names", "bus")},
            "/bus/topics/{topic}": {"get": op("Get one bus topic (404 if absent)", "bus", params=[topic_param])},
            "/bus/publish": {"post": op("Publish state topic", "bus", body={
                "type": "object", "required": ["topic", "value"],
                "properties": {"topic": {"type": "string"}, "value": {},
                               "source": {"type": "string"}, "status": {"type": "string"}}})},
            "/bus/clear": {"post": op("Clear one topic or node entry (topic|node_id required)", "bus", body={
                "type": "object", "properties": {"topic": {"type": "string"}, "node_id": {"type": "string"}}})},
            "/bus/call": {"post": op("Evaluate one enabled node hook and store result on bus", "bus",
                                     body={"type": "object", "required": ["node_id"],
                                           "properties": {"node_id": {"type": "string"},
                                                          "inputs": {"type": "object"}}})},
            "/nodes/{node_id}/call": {"post": op("Alias of /bus/call with node in path", "bus",
                                                 params=[node_param])},
            "/run_hooked": {"post": op("Run all enabled hooks in flow topological order", "execution",
                                       body={"type": "object", "additionalProperties": True})},
            "/run": {"post": op("Run legacy pipeline stage (vision|load|flip|all)", "execution",
                                body={"type": "object", "additionalProperties": True})},
            "/run/last": {"get": op("Last pipeline run record", "execution")},
            "/frames": {"get": op("Saved scene vision frames status", "execution")},
            "/robot": {"get": op("SceneRobot status (leftArm/rightArm, connected, busy)", "robot")},
            "/robot/arms/{arm}": {"get": op("One arm's live state (q rad, q_deg, tcp mm)", "robot", params=[arm_param])},
            "/robot/arms/{arm}/q": {"post": op("Set arm joint angles (q_deg[6] or q[6] rad)", "robot",
                                               params=[arm_param], body={"type": "object"})},
            "/robot/arms/{arm}/jog": {"post": op("Jog one joint (J1..J6) by delta_deg", "robot",
                                                 params=[arm_param], body={"type": "object"})},
            "/robot/arms/{arm}/tcp": {"post": op("Move arm TCP to xyz mm", "robot",
                                                 params=[arm_param], body={"type": "object"})},
            "/robot/home": {"post": op("Move both arms (or one via body.side) to saved/home pose", "robot",
                                       body={"type": "object"})},
        },
    }


# ───────────────────────────── GET ─────────────────────────────

def handle_get(sub, qs=None):
    rt = get_runtime()
    raw = str(sub or "")
    path, _, query = raw.partition("?")
    if qs is None:
        qs = parse_qs(query)
    s = "/" + path.strip("/") if path.strip("/") else "/"
    t0 = time.time()
    try:
        data = _dispatch_get(rt, s, qs)
        return 200, success(data, meta={"elapsed_ms": round((time.time() - t0) * 1000, 1)})
    except Exception as e:                                           # noqa: BLE001
        return failure_from_exception(e)


def _dispatch_get(rt, s, qs):
    if s == "/":
        return {"name": FRAMEWORK_NAME, "version": FRAMEWORK_VERSION, "api_version": API_VERSION,
                "base_path": SERVICE_BASE, "docs": "GET %s/openapi.json" % SERVICE_BASE,
                "endpoints": [
                    "GET %s/health" % SERVICE_BASE, "GET %s/status" % SERVICE_BASE,
                    "GET %s/flow" % SERVICE_BASE, "GET %s/nodes" % SERVICE_BASE,
                    "GET %s/nodes/{node_id}" % SERVICE_BASE, "GET %s/hooks" % SERVICE_BASE,
                    "POST %s/hooks" % SERVICE_BASE, "POST %s/hooks/{node_id}" % SERVICE_BASE,
                    "POST %s/hooks/{node_id}/unhook" % SERVICE_BASE,
                    "POST %s/hooks/suspend_all" % SERVICE_BASE,
                    "GET %s/bus" % SERVICE_BASE, "GET %s/bus/topics" % SERVICE_BASE,
                    "GET %s/bus/topics/{topic}" % SERVICE_BASE,
                    "POST %s/bus/publish" % SERVICE_BASE, "POST %s/bus/clear" % SERVICE_BASE,
                    "POST %s/bus/call" % SERVICE_BASE,
                    "POST %s/run_hooked" % SERVICE_BASE, "POST %s/run" % SERVICE_BASE,
                    "GET %s/run/last" % SERVICE_BASE, "GET %s/openapi.json" % SERVICE_BASE,
                    "GET %s/robot" % SERVICE_BASE, "GET %s/robot/arms/{arm}" % SERVICE_BASE,
                    "POST %s/robot/arms/{arm}/q|jog|tcp" % SERVICE_BASE,
                    "POST %s/robot/home" % SERVICE_BASE]}
    if s == "/health":
        return rt.health()
    if s == "/status":
        return rt.status()
    if s == "/openapi.json":
        return _openapi()
    if s == "/flow":
        return rt.flow(include_nodes=_bool(_q(qs, "include_nodes"), True),
                       include_links=_bool(_q(qs, "include_links"), True))
    if s == "/nodes":
        return rt.nodes()
    if s.startswith("/nodes/"):
        return rt.node(unquote(s[len("/nodes/"):]))
    if s == "/hooks":
        return rt.hooks.list()
    if s.startswith("/hooks/"):
        return rt.hooks.get(unquote(s[len("/hooks/"):]))
    if s == "/services":
        return rt.services()
    if s == "/bus":
        kw = {}
        prefix = _q(qs, "prefix")
        if prefix:
            kw["prefix"] = prefix
        if _q(qs, "with_value") is not None or _q(qs, "values") is not None:
            kw["with_value"] = _bool(_q(qs, "with_value") if _q(qs, "with_value") is not None
                                     else _q(qs, "values"))
        if _q(qs, "max_chars") is not None:
            try:
                kw["max_chars"] = int(_q(qs, "max_chars"))
            except (TypeError, ValueError):
                raise ValidationError("max_chars must be an integer")
        if _q(qs, "max_age_s") is not None:
            try:
                kw["max_age_s"] = float(_q(qs, "max_age_s"))
            except (TypeError, ValueError):
                raise ValidationError("max_age_s must be a number")
        return rt.bus_snapshot(**kw)
    if s == "/bus/topics":
        prefix = _q(qs, "prefix")
        names = rt.bus.topics(prefix=prefix)
        return {"n": len(names), "topics": names}
    if s.startswith("/bus/topics/"):
        topic = unquote(s[len("/bus/topics/"):])
        try:
            mc = int(_q(qs, "max_chars") or 4000)
        except (TypeError, ValueError):
            raise ValidationError("max_chars must be an integer")
        rec = rt.bus.get(topic, with_value=_bool(_q(qs, "with_value"), True), max_chars=mc)
        if rec is None:
            raise NotFoundError("topic not found: %s" % topic, detail={"topic": topic})
        return rec
    if s == "/run/last":
        return rt.run_last()
    if s == "/frames":
        return rt.frames()
    if s == "/robot":
        return rt.robot.status()
    if s.startswith("/robot/arms/"):
        rest = unquote(s[len("/robot/arms/"):]).strip("/")
        if rest and "/" not in rest:
            return rt.robot.arm(rest).state()
    raise NotFoundError("unknown GET endpoint: %s" % s)


# ───────────────────────────── POST ─────────────────────────────

def handle_post(sub, body=None):
    rt = get_runtime()
    s = "/" + str(sub or "").partition("?")[0].strip("/") if str(sub or "").strip("/") else "/"
    if body is None:
        body = {}
    if not isinstance(body, dict):
        code, env = failure_from_exception(ValidationError("request body must be a JSON object"))
        return code, env
    t0 = time.time()
    try:
        data = _dispatch_post(rt, s, body)
        return 200, success(data, meta={"elapsed_ms": round((time.time() - t0) * 1000, 1)})
    except Exception as e:                                           # noqa: BLE001
        return failure_from_exception(e)


def _dispatch_post(rt, s, body):
    if s == "/hooks/suspend_all" or s == "/hooks/suspend-all":
        return rt.hooks.suspend_all()
    if s == "/hooks":
        nid = str(body.get("node_id") or "").strip()
        if not nid:
            raise ValidationError("node_id is required")
        return rt.hooks.install(
            nid, kind=body.get("kind"), service=body.get("service"),
            method=body.get("method") or "GET", body=body.get("body"),
            note=body.get("note") or "", target=body.get("target"),
            endpoint=body.get("endpoint"), db=body.get("db"), sql=body.get("sql"))
    if s.startswith("/hooks/"):
        rest = unquote(s[len("/hooks/"):])
        if rest.endswith("/unhook"):
            return rt.hooks.remove(rest[:-len("/unhook")])
        return rt.hooks.install(
            rest, kind=body.get("kind"), service=body.get("service"),
            method=body.get("method") or "GET", body=body.get("body"),
            note=body.get("note") or "", target=body.get("target"),
            endpoint=body.get("endpoint"), db=body.get("db"), sql=body.get("sql"))
    if s == "/unhook":
        nid = str(body.get("node_id") or "").strip()
        if not nid:
            raise ValidationError("node_id is required")
        return rt.hooks.remove(nid)
    if s == "/bus/call":
        nid = str(body.get("node_id") or "").strip()
        if not nid:
            raise ValidationError("node_id is required")
        return rt.call_node(nid, inputs=body.get("inputs"))
    if s.startswith("/nodes/") and s.endswith("/call"):
        nid = unquote(s[len("/nodes/"):-len("/call")]).strip()
        if not nid:
            raise ValidationError("node_id is required")
        return rt.call_node(nid, inputs=body.get("inputs") if isinstance(body, dict) else None)
    if s == "/bus/publish":
        topic = str(body.get("topic") or "").strip()
        if not topic:
            raise ValidationError("topic is required")
        if "value" not in body:
            raise ValidationError("value is required")
        return rt.bus_publish(topic, body.get("value"),
                              source=body.get("source") or "api",
                              status=body.get("status") or "ok")
    if s == "/bus/clear":
        topic = body.get("topic")
        nid = body.get("node_id")
        if not topic and not nid:
            raise ValidationError("topic or node_id is required (clearing the whole bus is not allowed via API)")
        return rt.bus_clear(topic=topic, node_id=nid)
    if s == "/run_hooked":
        payload = body.get("payload") if isinstance(body.get("payload"), dict) else body
        return rt.run_hooked(payload)
    if s == "/run":
        return rt.run_pipeline(body)
    if s == "/robot/home":
        side = body.get("side")
        wait = _bool(body.get("wait"), True)
        dur = float(body.get("dur_ms") if body.get("dur_ms") is not None else 600)
        to = body.get("timeout")
        if side:
            return rt.robot.arm(side).home(dur_ms=dur, wait=wait, timeout=to)
        return rt.robot.home(dur_ms=dur, wait=wait, timeout=to)
    if s.startswith("/robot/arms/"):
        parts = s[len("/robot/arms/"):].strip("/").split("/")
        if len(parts) == 2:
            arm = rt.robot.arm(unquote(parts[0]))
            action = parts[1]
            wait = _bool(body.get("wait"), True)
            dur = float(body.get("dur_ms") if body.get("dur_ms") is not None
                        else (200 if action == "tcp" else 120))
            to = body.get("timeout")
            if action == "q":
                if body.get("q_deg") is not None:
                    return arm.set_q_deg(body.get("q_deg"), dur_ms=dur, wait=wait, timeout=to)
                if body.get("q") is not None:
                    return arm.set_q(body.get("q"), dur_ms=dur, wait=wait, timeout=to)
                raise ValidationError("q or q_deg is required")
            if action == "jog":
                if body.get("joint") is None or body.get("delta_deg") is None:
                    raise ValidationError("joint and delta_deg are required")
                return arm.jog(body.get("joint"), body.get("delta_deg"),
                               dur_ms=dur, wait=wait, timeout=to)
            if action == "tcp":
                if body.get("xyz") is None:
                    raise ValidationError("xyz is required")
                return arm.move_tcp(body.get("xyz"), dur_ms=dur, wait=wait, timeout=to)
            raise NotFoundError("unknown arm action: %s" % action)
    raise NotFoundError("unknown POST endpoint: %s" % s)

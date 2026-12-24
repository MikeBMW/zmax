# -*- coding: utf-8 -*-
"""Response envelope + version constants for the public API."""
from __future__ import annotations

import time

API_VERSION = "v1"
FRAMEWORK_NAME = "lerobot.state_space"
FRAMEWORK_VERSION = "1.0.0"
SERVICE_BASE = "/api/v1/state-space"


def now_iso(ts=None):
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(ts if ts is not None else time.time()))


def success(data, *, meta=None):
    """Standard success envelope."""
    out = {
        "ok": True,
        "api_version": API_VERSION,
        "service": FRAMEWORK_NAME,
        "data": data,
        "meta": {"ts": now_iso(), "framework_version": FRAMEWORK_VERSION},
    }
    if meta:
        out["meta"].update(meta)
    return out


def failure(code, message, *, detail=None, meta=None):
    """Standard error envelope."""
    out = {
        "ok": False,
        "api_version": API_VERSION,
        "service": FRAMEWORK_NAME,
        "error": {"code": str(code), "message": str(message), "detail": detail},
        "meta": {"ts": now_iso(), "framework_version": FRAMEWORK_VERSION},
    }
    if meta:
        out["meta"].update(meta)
    return out


def failure_from_exception(exc):
    """Build an error envelope from a StateSpaceError (or generic exception)."""
    code = getattr(exc, "code", "INTERNAL_ERROR")
    status = int(getattr(exc, "http_status", 500))
    detail = getattr(exc, "detail", None)
    if not isinstance(exc, Exception) or code == "INTERNAL_ERROR":
        detail = detail if detail is not None else "%s: %s" % (type(exc).__name__, exc)
    return status, failure(code, str(exc), detail=detail)

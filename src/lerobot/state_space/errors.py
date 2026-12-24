# -*- coding: utf-8 -*-
"""Public error model of the Z-MAX state-space framework.

Every HTTP error body is produced from one of these exceptions so the
service contract stays uniform::

    {"ok": false, "api_version": "v1",
     "error": {"code": "...", "message": "...", "detail": ...},
     "meta": {"ts": "..."}}
"""
from __future__ import annotations


class StateSpaceError(Exception):
    """Base error. ``code`` is a stable machine-readable string."""

    code = "STATE_SPACE_ERROR"
    http_status = 400

    def __init__(self, message="", *, detail=None, code=None, http_status=None):
        super().__init__(message or self.code)
        self.message = str(message or self.code)
        self.detail = detail
        if code:
            self.code = str(code)
        if http_status:
            self.http_status = int(http_status)


class NotFoundError(StateSpaceError):
    code = "NOT_FOUND"
    http_status = 404


class ValidationError(StateSpaceError):
    code = "VALIDATION_ERROR"
    http_status = 400


class MethodNotAllowedError(StateSpaceError):
    code = "METHOD_NOT_ALLOWED"
    http_status = 405


class HookExecutionError(StateSpaceError):
    code = "HOOK_EXECUTION_ERROR"
    http_status = 502


class UpstreamError(StateSpaceError):
    code = "UPSTREAM_ERROR"
    http_status = 502


class InternalError(StateSpaceError):
    code = "INTERNAL_ERROR"
    http_status = 500


class RobotCommandError(StateSpaceError):
    """The scene robot rejected or failed a command."""
    code = "ROBOT_COMMAND_ERROR"
    http_status = 502


class RobotTimeoutError(RobotCommandError):
    """No scene page picked up the command before the timeout."""
    code = "ROBOT_COMMAND_TIMEOUT"
    http_status = 504


class RobotNotConnectedError(RobotCommandError):
    """Scene page is not reporting its arm state."""
    code = "ROBOT_NOT_CONNECTED"
    http_status = 503

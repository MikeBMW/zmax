# -*- coding: utf-8 -*-
"""Z-MAX state-space engineering framework (product API, v1).

Public surface::

    from lerobot.state_space import StateSpaceRuntime, get_runtime
    rt = get_runtime()
    rt.health(); rt.status(); rt.flow(); rt.nodes(); rt.node("VEH.5.257")
    rt.hooks.list(); rt.hooks.install("VEH.5.257", service="/space/dataspace/state", note="...")
    rt.bus.snapshot(prefix="ds."); rt.bus.get("ds.scene.arm"); rt.bus.publish("api.demo", {...})
    rt.call_node("VEH.5.257"); rt.run_hooked({"only": ["VEH.5.257"]})

HTTP contract (served by space_server on 8888)::

    GET  http://127.0.0.1:8888/api/v1/state-space/openapi.json
    GET  http://127.0.0.1:8888/api/v1/state-space/status
    POST http://127.0.0.1:8888/api/v1/state-space/bus/call   {"node_id": "VEH.5.257"}

The legacy ``/space/state-space/*`` routes remain available and unchanged.
"""
from .bus import MemoryBus
from .errors import (HookExecutionError, InternalError, MethodNotAllowedError,
                     NotFoundError, RobotCommandError, RobotNotConnectedError,
                     RobotTimeoutError, StateSpaceError, UpstreamError,
                     ValidationError)
from .graph import FlowGraph
from .hooks import HookRegistry
from .models import (API_VERSION, FRAMEWORK_NAME, FRAMEWORK_VERSION,
                     SERVICE_BASE)
from .runtime import StateSpaceRuntime, get_runtime
from .scene_robot import Arm, SceneRobot
from .service import handle_get, handle_post

__all__ = [
    "API_VERSION", "FRAMEWORK_NAME", "FRAMEWORK_VERSION", "SERVICE_BASE",
    "StateSpaceRuntime", "get_runtime", "MemoryBus", "HookRegistry", "FlowGraph",
    "SceneRobot", "Arm", "handle_get", "handle_post",
    "StateSpaceError", "NotFoundError", "ValidationError", "HookExecutionError",
    "UpstreamError", "InternalError", "MethodNotAllowedError",
    "RobotCommandError", "RobotTimeoutError", "RobotNotConnectedError",
]

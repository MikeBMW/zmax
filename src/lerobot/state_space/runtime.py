# -*- coding: utf-8 -*-
"""StateSpaceRuntime — the single public Python entry point of the framework.

It wraps the legacy in-process implementation (``space_state_space_service``)
without duplicating any behaviour: graph loading, hook execution, memory bus,
pipeline runs all delegate to the proven code paths.  Callers get a stable,
documented API and a uniform error model.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from .bus import MemoryBus
from .errors import (HookExecutionError, InternalError, NotFoundError,
                     UpstreamError, ValidationError)
from .graph import FlowGraph
from .hooks import HookRegistry
from .models import (API_VERSION, FRAMEWORK_NAME, FRAMEWORK_VERSION, SERVICE_BASE)

_ROOT = Path(os.environ.get("ZMAX_ROOT") or Path(__file__).resolve().parents[3])
for _p in (str(_ROOT / "src"), str(_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import space_state_space_service as _LEGACY                      # noqa: E402


class StateSpaceRuntime:
    """Product-level facade over the Z-MAX state-space canvas runtime."""

    def __init__(self, *, flow_path=None):
        self._legacy = _LEGACY
        self.flow_path = str(flow_path or _LEGACY.FLOW_PATH)
        self.bus = MemoryBus()
        self.hooks = HookRegistry(_LEGACY)
        self._robot = None

    @property
    def robot(self):
        """Unified SceneRobot object (leftArm / rightArm) for the tray scene."""
        if self._robot is None:
            from .scene_robot import SceneRobot
            self._robot = SceneRobot()
        return self._robot

    # ── metadata ───────────────────────────────────────────────────────────
    def health(self):
        g = FlowGraph.load(self.flow_path)
        return {"healthy": True, "service": FRAMEWORK_NAME,
                "framework_version": FRAMEWORK_VERSION, "api_version": API_VERSION,
                "base_path": SERVICE_BASE, "flow_source": g.source,
                "flow_sha256_16": g.sha256_16, "n_nodes": len(g.nodes), "n_links": len(g.links)}

    def flow(self, *, include_nodes=True, include_links=True):
        g = FlowGraph.load(self.flow_path)
        out = g.to_dict(include_nodes=include_nodes, include_links=include_links)
        topo = g.topology()
        out["topology"] = {"cyclic": topo["cyclic"], "n_unresolved": len(topo["unresolved"]),
                           "cycle_edges": topo["cycle_edges"]}
        out["validation"] = g.validate()
        return out

    def status(self):
        p = self._legacy.status_payload()
        mem = p.get("memory_bus") or {}
        return {
            "healthy": bool(p.get("ok")),
            "flow": {
                "name": p.get("flow_name"), "version": p.get("flow_version"),
                "source": p.get("source"), "sha256_16": p.get("source_sha256_16"),
                "n_nodes": p.get("n_nodes"), "n_links": p.get("n_links"),
                "node_types": p.get("node_types") or {}, "sim": p.get("sim") or {},
            },
            "hooks": {
                "default_state": (p.get("hooks") or {}).get("default_state", "suspended"),
                "registry": (p.get("hooks") or {}).get("registry"),
                "total": (p.get("hooks") or {}).get("total", 0),
                "enabled": (p.get("hooks") or {}).get("enabled", 0),
                "hooked": (p.get("hooks") or {}).get("hooked", 0),
                "suspended": (p.get("hooks") or {}).get("suspended", 0),
            },
            "memory_bus": {"scope": "inproc(8888)", "n": mem.get("n"), "seq": mem.get("seq")},
            "framework": {"name": FRAMEWORK_NAME, "version": FRAMEWORK_VERSION,
                          "api_version": API_VERSION, "base_path": SERVICE_BASE},
            "legacy_service": "/space/state-space",
            "updated_at": p.get("updated_at"),
        }

    # ── nodes ──────────────────────────────────────────────────────────────
    def nodes(self):
        p = self._legacy.nodes_payload()
        items = p.get("nodes") or []
        return {"n_nodes": p.get("n_nodes", len(items)), "n_links": p.get("n_links"),
                "hooks": p.get("hooks") or {}, "sim": p.get("sim") or {},
                "nodes": items, "links": p.get("links") or [],
                "active_flow": p.get("active_flow"), "updated_at": p.get("updated_at")}

    def node(self, node_id):
        nid = str(node_id or "").strip()
        for n in self.nodes().get("nodes") or []:
            if n.get("id") == nid:
                return n
        raise NotFoundError("node not found: %s" % node_id, detail={"node_id": nid})

    def call_node(self, node_id, inputs=None):
        nid = str(node_id or "").strip()
        try:
            out = self._legacy.call_node_hook(nid, inputs=inputs)
        except KeyError as e:
            raise NotFoundError(str(e), detail={"node_id": nid})
        except ValueError as e:
            raise ValidationError(str(e), detail={"node_id": nid})
        except RuntimeError as e:
            raise UpstreamError(str(e), detail={"node_id": nid})
        except Exception as e:                                       # noqa: BLE001
            raise HookExecutionError("hook call failed: %s: %s" % (type(e).__name__, e),
                                     detail={"node_id": nid})
        if not out.get("ok"):
            raise HookExecutionError(
                "hook returned ok=false",
                detail={"node_id": nid, "hook": out.get("bus")},
            )
        return out

    # ── execution ──────────────────────────────────────────────────────────
    def run_hooked(self, payload=None):
        if payload is not None and not isinstance(payload, dict):
            raise ValidationError("run_hooked payload must be an object")
        try:
            out = self._legacy.run_hooked(dict(payload or {}))
        except ValueError as e:
            raise ValidationError(str(e))
        except Exception as e:                                       # noqa: BLE001
            raise UpstreamError("run_hooked failed: %s: %s" % (type(e).__name__, e))
        return out

    def run_pipeline(self, payload=None):
        if payload is not None and not isinstance(payload, dict):
            raise ValidationError("run payload must be an object")
        try:
            out = self._legacy.run_pipeline(dict(payload or {}))
        except ValueError as e:
            raise ValidationError(str(e))
        except Exception as e:                                       # noqa: BLE001
            raise UpstreamError("run_pipeline failed: %s: %s" % (type(e).__name__, e))
        return out

    def run_last(self):
        p = self._legacy.RUN_PATH
        if not os.path.isfile(p):
            return {"have_run": False}
        try:
            import json
            with open(p, encoding="utf-8") as f:
                return {"have_run": True, "run": json.load(f)}
        except Exception as e:                                       # noqa: BLE001
            raise InternalError("failed to read last run: %s" % e)

    def services(self):
        p = self._legacy.services_payload()
        return {"n": p.get("n", 0), "services": p.get("services") or [],
                "note": p.get("note") or ""}

    def frames(self):
        return self._legacy.frames_status()

    # ── bus shortcuts (explicit, stable names) ─────────────────────────────
    def bus_snapshot(self, **kw):
        return self.bus.snapshot(**kw)

    def bus_topic(self, topic, **kw):
        return self.bus.require(topic, **kw)

    def bus_publish(self, topic, value, **kw):
        return self.bus.publish(topic, value, **kw)

    def bus_clear(self, *, topic=None, node_id=None):
        if node_id is not None:
            return {"nodes": self.bus.clear_nodes(node_id)}
        if topic is not None:
            return {"topics": self.bus.clear(topic)}
        # clear both layers (state topics and node rows share one table)
        a = self.bus.clear(None)
        return {"topics": a}


_RUNTIME = None


def get_runtime():
    """Process-wide default runtime (lazily created)."""
    global _RUNTIME
    if _RUNTIME is None:
        _RUNTIME = StateSpaceRuntime()
    return _RUNTIME

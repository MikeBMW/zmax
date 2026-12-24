# -*- coding: utf-8 -*-
"""Flow graph model: load / validate / topologically order the canvas flow.

The graph is read from the same single source of truth used by the legacy
service (``data/database/zmax/sources/canvas/state_space_obs.json``); the
framework never maintains a second copy.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .errors import ValidationError

_DEFAULT_ROOT = Path(os.environ.get("ZMAX_ROOT") or Path(__file__).resolve().parents[3])
DEFAULT_FLOW_PATH = _DEFAULT_ROOT / "data" / "database" / "zmax" / "sources" / "canvas" / "state_space_obs.json"


class FlowGraph:
    """Immutable-ish view over the state-space flow JSON."""

    def __init__(self, raw, *, source=None, sha256_16=None):
        if not isinstance(raw, dict):
            raise ValidationError("flow JSON must be an object")
        self.raw = raw
        self.source = str(source or "")
        self.sha256_16 = sha256_16
        self.name = raw.get("name") or ""
        self.version = raw.get("version") or ""
        self.sim = raw.get("sim") or {}
        self.nodes = [n for n in (raw.get("nodes") or []) if isinstance(n, dict) and n.get("id")]
        self.links = [l for l in (raw.get("links") or []) if isinstance(l, dict)]
        self._node_map = {str(n["id"]): n for n in self.nodes}
        self._ids = list(self._node_map.keys())

    @classmethod
    def load(cls, path=None):
        p = Path(path or DEFAULT_FLOW_PATH)
        if not p.is_file():
            raise ValidationError("flow file not found: %s" % p)
        blob = p.read_bytes()
        try:
            raw = json.loads(blob.decode("utf-8"))
        except Exception as e:                                      # noqa: BLE001
            raise ValidationError("flow JSON parse error: %s" % e)
        return cls(raw, source=str(p), sha256_16=hashlib.sha256(blob).hexdigest()[:16])

    # ── lookups ────────────────────────────────────────────────────────────
    @property
    def node_ids(self):
        return list(self._ids)

    def node(self, node_id):
        return self._node_map.get(str(node_id))

    def _edge(self, link):
        f = str(link.get("f") or link.get("from") or "")
        t = str(link.get("t") or link.get("to") or "")
        return f, t

    def upstream(self, node_id, port=None):
        nid = str(node_id)
        out = []
        for l in self.links:
            f, t = self._edge(l)
            if t == nid and (port is None or l.get("t_port") == port):
                out.append({"from": f, "from_port": l.get("f_port"), "to": t,
                            "to_port": l.get("t_port"), "label": l.get("label") or ""})
        return out

    def downstream(self, node_id, port=None):
        nid = str(node_id)
        out = []
        for l in self.links:
            f, t = self._edge(l)
            if f == nid and (port is None or l.get("f_port") == port):
                out.append({"from": f, "from_port": l.get("f_port"), "to": t,
                            "to_port": l.get("t_port"), "label": l.get("label") or ""})
        return out

    # ── validation / topology ──────────────────────────────────────────────
    def validate(self):
        issues = []
        seen = set()
        for n in self.nodes:
            nid = str(n["id"])
            if nid in seen:
                issues.append({"code": "DUPLICATE_NODE", "node_id": nid})
            seen.add(nid)
        valid_ids = set(self._node_map)
        for l in self.links:
            f, t = self._edge(l)
            if not f or not t:
                issues.append({"code": "EMPTY_LINK_ENDPOINT", "link_id": l.get("id")})
                continue
            if f not in valid_ids:
                issues.append({"code": "DANGLING_LINK_SOURCE", "link_id": l.get("id"), "node_id": f})
            if t not in valid_ids:
                issues.append({"code": "DANGLING_LINK_TARGET", "link_id": l.get("id"), "node_id": t})
            if f == t:
                issues.append({"code": "SELF_LOOP", "link_id": l.get("id"), "node_id": f})
        return {"ok": not issues, "issues": issues, "n_nodes": len(self.nodes), "n_links": len(self.links)}

    def topology(self):
        """Kahn topological order (deterministic).  Cycles are reported, not raised:
        the canvas legitimately contains feedback loops (e.g. VEH.5.433/441/183)."""
        ids = list(self._ids)
        idset = set(ids)
        indeg = {n: 0 for n in ids}
        adj = {n: [] for n in ids}
        for l in self.links:
            f, t = self._edge(l)
            if f in idset and t in idset and f != t:
                adj[f].append(t)
                indeg[t] += 1
        queue = [n for n in ids if indeg[n] == 0]
        order = []
        while queue:
            n = queue.pop(0)
            order.append(n)
            for m in adj[n]:
                indeg[m] -= 1
                if indeg[m] == 0:
                    queue.append(m)
        unresolved = [n for n in ids if n not in set(order)]
        order.extend(unresolved)
        cycle_edges = []
        uset = set(unresolved)
        for l in self.links:
            f, t = self._edge(l)
            if f in uset and t in uset:
                cycle_edges.append({"from": f, "to": t, "label": l.get("label") or ""})
        return {"order": order, "cyclic": bool(unresolved),
                "unresolved": unresolved, "cycle_edges": cycle_edges}

    def summary(self):
        return {
            "name": self.name,
            "version": self.version,
            "sim": self.sim,
            "source": self.source,
            "sha256_16": self.sha256_16,
            "n_nodes": len(self.nodes),
            "n_links": len(self.links),
            "node_types": {t: sum(1 for n in self.nodes if (n.get("type") or "model") == t)
                           for t in sorted({(n.get("type") or "model") for n in self.nodes})},
        }

    def to_dict(self, include_nodes=True, include_links=True):
        out = self.summary()
        if include_nodes:
            out["nodes"] = [
                {"id": n["id"], "name": n.get("name") or n["id"], "type": n.get("type") or "model",
                 "icon": n.get("icon") or "", "x": n.get("x", 0), "y": n.get("y", 0),
                 "w": n.get("w", 280), "h": n.get("h", 110),
                 "params": n.get("params") if isinstance(n.get("params"), dict) else {}}
                for n in self.nodes
            ]
        if include_links:
            out["links"] = [
                {"id": l.get("id"), "from": str(l.get("f") or l.get("from") or ""),
                 "to": str(l.get("t") or l.get("to") or ""),
                 "from_port": l.get("f_port"), "to_port": l.get("t_port"),
                 "label": l.get("label") or ""}
                for l in self.links
            ]
        return out

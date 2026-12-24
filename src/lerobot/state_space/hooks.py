# -*- coding: utf-8 -*-
"""Hook registry facade: list / install / remove / suspend_all.

All mutations go through the legacy registry implementation so the on-disk
format and validation rules stay identical (single source of truth:
``zmax_data/state_space_hooks.json``).
"""
from __future__ import annotations

from .errors import NotFoundError, ValidationError


class HookRegistry:
    def __init__(self, legacy_service):
        self._ss = legacy_service

    def list(self):
        p = self._ss.hooks_payload()
        return {
            "counts": p.get("counts") or {},
            "default_state": p.get("default_state") or "suspended",
            "nodes": p.get("nodes") or {},
            "updated_at": p.get("updated_at"),
        }

    def get(self, node_id):
        nodes = self.list()["nodes"]
        key = str(node_id or "").strip()
        if key not in nodes:
            raise NotFoundError("node not found: %s" % node_id)
        return {"node_id": key, "hook": nodes[key]}

    def install(self, node_id, *, kind=None, service=None, method="GET", body=None,
                note="", target=None, endpoint=None, db=None, sql=None):
        try:
            out = self._ss.hook_node(str(node_id or "").strip(), service, method, body,
                                     note, kind=kind, target=target, endpoint=endpoint,
                                     db=db, sql=sql)
        except KeyError as e:
            raise NotFoundError(str(e), detail={"node_id": node_id})
        except ValueError as e:
            raise ValidationError(str(e), detail={"node_id": node_id})
        except RuntimeError as e:
            raise ValidationError(str(e), detail={"node_id": node_id})
        return out

    def remove(self, node_id):
        try:
            out = self._ss.unhook_node(str(node_id or "").strip())
        except (KeyError, ValueError) as e:
            raise NotFoundError(str(e), detail={"node_id": node_id})
        return out

    def suspend_all(self):
        return self._ss.suspend_all()

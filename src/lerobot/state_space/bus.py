# -*- coding: utf-8 -*-
"""Public in-process bus facade (统一数据空间单表).

Thin, typed wrapper over ``space_unified_bus`` / ``space_memory_bus``.  The
underlying table is process-local (8888 process); values are never persisted
to disk by the bus itself.
"""
from __future__ import annotations

import sys
from pathlib import Path

from .errors import NotFoundError

_ROOT = Path(__file__).resolve().parents[3]
for _p in (str(_ROOT / "src"), str(_ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import space_unified_bus as _UB                                    # noqa: E402
import space_memory_bus as _MB                                     # noqa: E402


class MemoryBus:
    """Product API for the unified single-table bus."""

    scope = "inproc(8888)"

    def publish(self, topic, value, *, source="api", status="ok", ts=None):
        return _UB.publish_state(str(topic), value, source=source, status=status, ts=ts)

    def get(self, topic, *, max_age_s=None, with_value=True, max_chars=4000):
        rec = _UB.get_state(str(topic), raw=True, max_age_s=max_age_s)
        if rec is None:
            return None
        return _UB._state_view(rec, with_value=with_value, max_chars=max_chars)

    def require(self, topic, **kw):
        rec = self.get(topic, **kw)
        if rec is None:
            raise NotFoundError("topic not found: %s" % topic)
        return rec

    def topics(self, prefix=None):
        names = sorted(t for t, _mid in _UB.state_records(source=None) if not prefix or t.startswith(prefix))
        return names

    def snapshot(self, *, prefix=None, with_value=False, max_age_s=None, max_chars=2000):
        """Normalized snapshot: state rows + cmd queue summary + table stats."""
        raw = _UB.snapshot_all(with_value=with_value, max_chars=max_chars, history=10)
        topics = {}
        for name, view in (raw.get("topics") or {}).items():
            if prefix and not name.startswith(prefix):
                continue
            if max_age_s is not None and (view.get("age_s") or 0) > float(max_age_s):
                continue
            topics[name] = view
        return {
            "seq": raw.get("seq"),
            "n_topics": len(topics),
            "n_cmds": raw.get("n_cmds"),
            "n_records": raw.get("n_records"),
            "topics": topics,
            "cmd": raw.get("cmd"),
            "updated_at": raw.get("updated_at"),
        }

    def clear(self, topic=None):
        if topic:
            n = _UB.drop_state(str(topic))
            return {"cleared": int(n), "topic": str(topic)}
        recs = _UB.state_records(source=None)
        for t, _r in recs:
            _UB.drop_state(t)
        return {"cleared": len(recs)}

    # ── node-entry (memory bus) API ────────────────────────────────────────
    def put_node(self, node_id, value, **meta):
        return _MB.put(str(node_id), value, **meta)

    def get_node(self, node_id, *, max_age_s=None, with_value=True, max_chars=4000):
        return _MB.get(str(node_id), max_age_s=max_age_s, with_value=with_value,
                       max_chars=max_chars)

    def node_snapshot(self, *, prefix=None, with_value=False, max_age_s=None, max_chars=2000):
        return _MB.snapshot(with_value=with_value, max_age_s=max_age_s,
                            max_value_chars=max_chars, prefix=prefix)

    def clear_nodes(self, node_id=None):
        return _MB.clear(node_id)

    def stats(self):
        return _UB.table_stats()

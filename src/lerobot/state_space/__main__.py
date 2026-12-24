# -*- coding: utf-8 -*-
"""CLI: ``python -m lerobot.state_space <command>``."""
from __future__ import annotations

import argparse
import json

from .runtime import get_runtime
from .service import _openapi


def main():
    ap = argparse.ArgumentParser(prog="python -m lerobot.state_space",
                                 description="Z-MAX state-space framework CLI")
    ap.add_argument("command", choices=["health", "status", "nodes", "node", "hooks",
                                        "flow", "bus", "openapi", "call"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--with-value", action="store_true")
    ap.add_argument("--prefix")
    ap.add_argument("--pretty", action="store_true")
    a = ap.parse_args()
    rt = get_runtime()
    if a.command == "health":
        out = rt.health()
    elif a.command == "status":
        out = rt.status()
    elif a.command == "nodes":
        out = rt.nodes()
    elif a.command == "node":
        out = rt.node(a.arg)
    elif a.command == "hooks":
        out = rt.hooks.list()
    elif a.command == "flow":
        out = rt.flow(include_nodes=False, include_links=True)
    elif a.command == "bus":
        out = rt.bus_snapshot(with_value=a.with_value, prefix=a.prefix)
    elif a.command == "call":
        out = rt.call_node(a.arg)
    else:
        out = _openapi()
    print(json.dumps(out, ensure_ascii=False, indent=2 if a.pretty else None))


if __name__ == "__main__":
    main()

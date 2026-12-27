#!/usr/bin/env python3
"""Audit /space SERVICES vs state-space mounts/hooks and tray-scene used_by."""
import json, os, re, sys

TOOLS = os.environ.get("ZMAX_TOOLS", "/home/ubuntu/zmax/tools")
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import space_feature_service as FS
import space_state_space_service as SS
import space_structure_page as SP


def main():
    structure = SP.structure_payload()
    services = {s["svc_id"]: s for s in structure.get("services", [])}
    mp = SS.mounts_payload()
    mounted = set()
    for nid, arr in (mp.get("nodes") or {}).items():
        for m in (arr or []):
            key = m.get("key") if isinstance(m, dict) else None
            if key and key.startswith("service:"):
                mounted.add(key.split(":", 1)[1])
    scene_ids = {f["fn_id"] for f in structure.get("functions", [])}
    scene_ids |= {f["flow_id"] for f in structure.get("flows", [])}
    no_scene = sorted(sid for sid, s in services.items()
                      if not any(x in (s.get("used_by") or "") for x in scene_ids))
    endpoint_text = " ".join((s.get("endpoint") or "") for s in services.values())
    hook_file = os.path.join(ROOT, "zmax_data", "state_space_hooks.json")
    hooks = json.load(open(hook_file, encoding="utf-8")).get("nodes", {})
    uncovered = []
    for nid, e in hooks.items():
        if not isinstance(e, dict) or e.get("state") not in ("enabled", "hooked"):
            continue
        svc = e.get("service") or ""
        if svc and svc not in endpoint_text:
            tail = svc.rstrip("/").rsplit("/", 1)[-1]
            if tail not in endpoint_text:
                uncovered.append((nid, svc))
    out = {
        "n_services": len(services),
        "unmounted_services": sorted(set(services) - mounted),
        "unknown_mounted_services": sorted(mounted - set(services)),
        "services_without_scene_used_by": no_scene,
        "hooks_not_mentioned_in_endpoints": uncovered,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    bad = any(out[k] for k in ("unmounted_services", "unknown_mounted_services",
                               "services_without_scene_used_by",
                               "hooks_not_mentioned_in_endpoints"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

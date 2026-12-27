#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 /space/structure/tray 的摆盘三层结构按节点/功能描述挂载到 /space/state-space。

只做 add (幂等)：不删除用户已挂载项；YOLO 节点已挂的 7 个感知功能原样保留。
用法: python3 tools/space_state_space_mount_tray.py [--dry-run]
"""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8888"
MOUNT_API = "/space/state-space/mount"
CATALOG_API = "/space/state-space/mount_catalog.json"
MOUNTS_API = "/space/state-space/mounts.json"

# structure item key -> state-space node ids (按实际节点描述与功能描述语义对应)
MOVES = {
    # 第一层 工艺
    "flow:FLOW-S900-01": ["VEH.5.522", "VEH.5.507"],

    # 第二层 功能 · 感知类 (VEH.5.252 已由用户挂载 7 项; 这里显式保留)
    "function:FN-SYS0-PERC-FLIP-01": ["VEH.5.252"],
    "function:FN-SYS0-PERC-PAN-01": ["VEH.5.252"],
    "function:FN-SYS0-PERC-SRC-01": ["VEH.5.252"],
    "function:FN-SYS0-PERC-TABLE-01": ["VEH.5.252"],
    "function:FN-SYS0-PERC-TOOLCH-01": ["VEH.5.252"],
    "function:FN-SYS0-PERC-TRAY-01": ["VEH.5.252"],
    "function:FN-SYS0-PERC-TRAYSLOT-01": ["VEH.5.252"],

    # 第二层 功能 · 规划类
    "function:FN-SYS1-PLAN-FIELD-01": ["VEH.5.261", "VEH.5.424"],
    "function:FN-SYS1-PLAN-MULTI-01": ["VEH.5.422", "VEH.5.522"],
    "function:FN-SYS1-PLAN-ORCH-01": ["VEH.5.522", "VEH.5.507", "VEH.5.511"],
    "function:FN-SYS1-PLAN-TASK-01": ["VEH.5.267", "VEH.5.261"],

    # 第二层 功能 · 执行类
    "function:FN-SYS0-EXEC-CART-01": ["VEH.5.422"],
    "function:FN-SYS0-EXEC-CHANGE-01": ["VEH.5.422"],
    "function:FN-SYS0-EXEC-DUALARM-01": ["VEH.5.522", "VEH.5.271"],
    "function:FN-SYS0-EXEC-FINEORI-01": ["VEH.5.270", "VEH.5.271"],
    "function:FN-SYS0-EXEC-FINEPOS-01": ["VEH.5.270", "VEH.5.271"],
    "function:FN-SYS0-EXEC-FLIP-01": ["VEH.5.268"],
    "function:FN-SYS0-EXEC-GRASP-01": ["VEH.5.274", "VEH.5.249"],
    "function:FN-SYS0-EXEC-MOTION-01": ["VEH.5.271"],
    "function:FN-SYS0-EXEC-PLACE-01": ["VEH.5.270", "VEH.5.249"],
    "function:FN-SYS0-EXEC-TOOLCH-01": ["VEH.5.271", "VEH.5.274"],
    "function:FN-SYS0-EXEC-TRAYSWAP-01": ["VEH.5.422"],

    # 第二层 功能 · 交互类
    "function:FN-SYS2-INTERACT-HMI-01": ["VEH.5.509", "VEH.5.185"],
    "function:FN-SYS2-INTERACT-LEARN-01": ["VEH.5.516", "VEH.5.502"],
    "function:FN-SYS2-INTERACT-MES-01": ["VEH.5.508"],
    "function:FN-SYS2-INTERACT-REC-01": ["VEH.5.184", "VEH.5.180"],
    "function:FN-SYS2-INTERACT-VIEW-01": ["VEH.5.185", "VEH.5.509"],

    # 第二层 功能 · 安全类
    "function:FN-SYS0-SAFE-CORRIDOR-01": ["VEH.5.440", "VEH.5.264", "VEH.5.422"],

    # 第三层 服务 · 算法 / 策略 / 学习 / 数据 / 接口
    "service:SVC-ALG-CORRIDOR-01": ["VEH.5.440", "VEH.5.435", "VEH.5.261"],
    "service:SVC-ALG-FLIP-01": ["VEH.5.268"],
    "service:SVC-ALG-ORCH-01": ["VEH.5.522"],
    "service:SVC-ALG-FUSION-01": ["VEH.5.522"],
    "service:SVC-ALG-EXEC-01": ["VEH.5.271"],
    "service:SVC-ALG-OBJECT-01": ["VEH.5.252"],
    "service:SVC-ALG-ACTION-01": ["VEH.5.267"],
    "service:SVC-ALG-PLAN-01": ["VEH.5.261"],
    "service:SVC-ALG-PRECISION-01": ["VEH.5.270", "VEH.5.271"],
    "service:SVC-ALG-YOLO-01": ["VEH.5.252"],
    "service:SVC-POLICY-INTACT-01": ["VEH.5.432", "VEH.5.436", "VEH.5.348", "VEH.5.347", "VEH.5.427", "VEH.5.437", "VEH.5.438"],
    "service:SVC-POLICY-SMOLVLA-01": ["VEH.5.347", "VEH.5.348"],
    "service:SVC-LEARN-STUDENT-01": ["VEH.5.516", "VEH.5.502"],
    "service:SVC-DATA-DATASPACE-01": ["VEH.5.501"],
    "service:SVC-DATA-RECORD-01": ["VEH.5.184", "VEH.5.180"],
    "service:SVC-DATA-SCENE-01": ["VEH.5.501", "VEH.5.267", "VEH.5.185"],
    "service:SVC-DATA-UPH-01": ["VEH.5.504"],
    "service:SVC-API-HMI-01": ["VEH.5.509", "VEH.5.185"],
    "service:SVC-API-NAV-01": ["VEH.5.422"],
    "service:SVC-API-THREE-01": ["VEH.5.185", "VEH.5.271", "VEH.5.501"],
}


def get_json(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.load(r)


def post_json(path, body):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    dry = "--dry-run" in sys.argv
    cat = get_json(CATALOG_API)
    keys = {it["key"] for it in (cat.get("items") or [])}
    nodes = {n["id"] for n in (get_json("/space/state-space/nodes.json").get("nodes") or [])
             if n.get("type") != "row_bg"}
    missing = [k for k in MOVES if k not in keys]
    bad_nodes = sorted({n for ns in MOVES.values() for n in ns if n not in nodes})
    uncovered = sorted(keys - set(MOVES))
    print("structure items: %d, mapping keys: %d" % (len(keys), len(MOVES)))
    if missing:
        print("MISSING structure keys:", missing)
    if bad_nodes:
        print("MISSING nodes:", bad_nodes)
    if uncovered:
        print("UNCOVERED structure keys:", uncovered)
    if missing or bad_nodes:
        return 2
    added = skipped = 0
    current = get_json(MOUNTS_API).get("nodes") or {}
    cur_by_node = {nid: {x["key"] for x in arr} for nid, arr in current.items()}
    for key, nlist in MOVES.items():
        for nid in nlist:
            have = key in cur_by_node.get(nid, set())
            if have:
                skipped += 1
                continue
            if dry:
                print("would add", key, "->", nid)
                added += 1
                continue
            r = post_json(MOUNT_API, {"node_id": nid, "key": key, "op": "add"})
            if not r.get("ok"):
                raise RuntimeError("mount failed %s -> %s: %s" % (key, nid, r))
            cur_by_node.setdefault(nid, set()).add(key)
            added += 1
    print("mount edges: added=%d skipped=%d" % (added, skipped))
    after = get_json(MOUNTS_API)
    print("nodes mounted=%d, total edges=%d" % (after.get("n_nodes_mounted", 0), after.get("n", 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

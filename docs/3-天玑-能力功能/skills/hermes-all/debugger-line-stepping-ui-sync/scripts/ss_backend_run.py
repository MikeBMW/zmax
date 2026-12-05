#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""状态空间 —— 只跑后端逻辑节点 (无 Qt 前端, 不碰窗口/鼠标).

用途: 用户要求「状态空间的代码是后端逻辑节点, 别每次都重启控制台前端, 要分开」时,
给一个可以单独 F5 的入口: 读画布 exec.order, 逐个调 runtime.execute_node_logic(),
断点会停在节点实现函数和模型 forward 里, 控制台前端不受影响。

用法:
  python tools/ss_backend_run.py [--only 名字子串] [--loop N]
环境: ZMAX_SINGLE_THREAD=1, ZMAX_INTACT_INPROC=1, INTACT_*, SS_L3_CK, SS_L3_ALLOW_DIM
(launch.json 里带齐; 且 **不要** 带 ZMAX_DEBUG_BREAK=1, 否则每个节点都停在调度器同一行)
"""
import argparse
import json
import os
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(REPO, "src"), REPO]

CANVAS_CANDIDATES = [
    "data/database/zmax/sources/canvas/state_space_obs.json",
    "flows/state_space_obs.json",
    "defaults/canvas/state_space_obs.json",
]


class _StubModule:
    """execute_node_logic 只读 module 上的日志/开关/缓存位 —— 不建 Qt。"""

    def __init__(self, nodes):
        self.nodes = nodes
        self._trace_nodes = bool(os.environ.get("ZMAX_TRACE"))
        self._ss_out = {}

    def _log(self, *a, **k):
        print("[%s] %s" % (time.strftime("%H:%M:%S"), " ".join(str(x) for x in a)), flush=True)


def load_nodes():
    for rel in CANVAS_CANDIDATES:
        p = os.path.join(REPO, rel)
        if os.path.isfile(p):
            d = json.load(open(p, encoding="utf-8"))
            nodes = [n for n in (d.get("nodes") or []) if n.get("type") != "row_bg"]
            if not nodes:
                continue
            by_id = {n.get("id"): n for n in nodes}
            order = (d.get("exec") or {}).get("order") or []
            seq = [by_id[i] for i in order if i in by_id] or nodes
            return seq, rel
    raise SystemExit("找不到有节点的画布 JSON: %s" % ", ".join(CANVAS_CANDIDATES))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--loop", type=int, default=1)
    a = ap.parse_args()

    from lerobot.engineering.runtime import execute_node_logic

    seq, rel = load_nodes()
    print("画布: %s | 节点 %d" % (rel, len(seq)))
    mod = _StubModule(seq)

    for it in range(a.loop):
        t0, ok = time.time(), 0
        for i, node in enumerate(seq, 1):
            name = str(node.get("name") or "")
            if a.only and a.only not in name:
                continue
            ts = time.time()
            try:
                out = execute_node_logic(mod, node, label=name)
                ok += 1 if out is not None else 0
                keys = list(out)[:6] if isinstance(out, dict) else type(out).__name__
                print("[%d/%d] %s · %.2fs · %s" % (i, len(seq), name[:44], time.time() - ts, keys))
            except Exception as e:                                    # noqa: BLE001
                print("[%d/%d] %s · FAIL %s: %s"
                      % (i, len(seq), name[:44], type(e).__name__, str(e)[:120]))
        print("第 %d 轮: %d 节点成功 · %.1fs" % (it + 1, ok, time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""canvas_add_arch_orch_node.py — 在 L2 基础层加「🧭 总调度 Orchestrator (分层架构升级)」节点。

老倪 2026-12-15 架构升级: 「L2 看清局部 / L3 理解意图 / L4 低频预测 / 11D 高频保命 /
总调度仲裁谁听谁的」。本脚本只改画布 JSON, 硬断言:
  ① 新 id 唯一 (VEH.5.522 = 现有最大 +1) · 坐标 int · 与全图实节点零重叠
  ② 落在 L2 基础 row_bg 行带内
  ③ 连线全前向 (f.x < t.x) · 源端口在既有连线里真实存在 · 无重复连线/id
  ④ 目标端口 in5: 若目标节点 inputs 列表未登记则补登记
  ⑤ 幂等: 已存在则退出
用法: ./gui-venv311/bin/python tools/canvas_add_arch_orch_node.py [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLOW = os.path.join(ROOT, "flows", "state_space_obs.json")

NODE_ID = "VEH.5.522"
X, Y, W, H = 7470, 5130, 300, 110
NODE = {
    "id": NODE_ID,
    "type": "model",
    "name": "🧭 总调度 Orchestrator (L2看清·L3理解·L4预测·11D保命 · 分层仲裁/降级)",
    "icon": "🧭",
    "color": "#f5c26b",
    "layer": "L2",
    "x": X, "y": Y, "w": W, "h": H,
    "inputs": ["in1", "in2", "in3", "in4", "in5"],
    "outputs": ["out1"],
    "params": {
        "state_space": True,
        "kind": "real",
        "cap_level": "L2",
        "pure_verified": True,
        "desc": ("[分层架构升级] 总调度 Orchestrator: 仲裁谁听谁的。入= L2 目标检测 / L3 长程意图 / "
                 "L4 INTACT 意图 / 11D 力-置信-成本门控 / 动作调制器候选动作; 出= 仲裁后动作增量 → "
                 "安全执行边界。规则: 力超限→force_safe 一票否决; 置信<0.3→暂停, <0.8→降速; "
                 "有候选→normal 走 6 航点规划; 未知无 L4→保持。所有增量经 ManifoldEngine11D.correct() "
                 "rate_cap 2mm/拍 限幅 (与 8888 /space/manifold/correct 同口径, 逐值对照已过)。影子只读, 不下发设备。"),
        "source": "src/lerobot/architecture/orchestrator.py",
        "source_symbol": "class Orchestrator · ManifoldEngine11D.correct",
        "api": "Orchestrator.step / ManifoldEngine11D.correct(law=natural_gradient|proportional) / LowLevelPlanner.plan(6航点)",
        "verifier": "tools/verify_architecture_upgrade.py",
        "note": "只出仲裁结论/门控/受限增量; 下发仍走 8793 授权 + L2 执行器",
    },
}
LINKS = [
    {"id": "lk_arch_l2", "f": "VEH.5.252", "t": NODE_ID, "f_port": "out1", "t_port": "in1",
     "label": "L2 目标检测/3D位姿 → 看清局部"},
    {"id": "lk_arch_l3", "f": "VEH.5.520", "t": NODE_ID, "f_port": "out1", "t_port": "in2",
     "label": "L3 长程意图/技能Token → 理解意图"},
    {"id": "lk_arch_l4", "f": "VEH.5.436", "t": NODE_ID, "f_port": "out1", "t_port": "in3",
     "label": "L4 INTACT 意图解码器 → 低频预测"},
    {"id": "lk_arch_gate", "f": "VEH.5.444", "t": NODE_ID, "f_port": "out2", "t_port": "in4",
     "label": "11D 力/置信/成本门控 → 保命"},
    {"id": "lk_arch_u", "f": "VEH.5.263", "t": NODE_ID, "f_port": "out1", "t_port": "in5",
     "label": "动作调制器候选动作 → 仲裁"},
    {"id": "lk_arch_out", "f": NODE_ID, "t": "VEH.5.264", "f_port": "out1", "t_port": "in5",
     "label": "总调度最终动作增量 → 安全执行边界 (饱和限幅)"},
]


def _ports_from_links(ls):
    ins, outs = {}, {}
    for l in ls:
        outs.setdefault(l.get("f"), set()).add(l.get("f_port") or "out1")
        ins.setdefault(l.get("t"), set()).add(l.get("t_port") or "in1")
    return ins, outs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    d = json.load(open(FLOW, encoding="utf-8"))
    ns, ls = d["nodes"], d["links"]
    by_id = {n["id"]: n for n in ns}
    if NODE_ID in by_id:
        print("已存在 %s (幂等退出)" % NODE_ID)
        return 0
    for need in ("VEH.5.252", "VEH.5.520", "VEH.5.436", "VEH.5.444", "VEH.5.263", "VEH.5.264"):
        assert need in by_id, "缺参考节点 %s" % need
    assert NODE_ID not in by_id

    # ① 不重叠 (跳过 row_bg/bg 容器)
    for n in ns:
        if n.get("type") == "row_bg" or (n.get("params") or {}).get("bg"):
            continue
        assert not (X < n["x"] + n.get("w", 0) and n["x"] < X + W
                    and Y < n["y"] + n.get("h", 0) and n["y"] < Y + H), "与 %s 重叠" % n["id"]
    real = [n for n in ns if n.get("type") != "row_bg"]
    print("① 坐标 %d,%d %dx%d · 与 %d 实节点零重叠 ✅" % (X, Y, W, H, len(real)))

    # ② 行带
    band = [n for n in ns if n.get("type") == "row_bg" and "L2 基础" in str(n.get("name", ""))]
    assert band, "找不到 L2 基础行带"
    b = band[0]
    assert b["x"] <= X <= b["x"] + b["w"] and b["y"] <= Y <= b["y"] + b["h"], "不在 L2 基础行带内"
    print("② 落在行带 [%s] ✅" % b["name"][:30])

    # ③ 连线 (端口存在 = 在既有连线里出现过; 前向; 不重复)
    _, outs_used = _ports_from_links(ls)
    ins_used, _ = _ports_from_links(ls)
    node_xy = {n["id"]: n["x"] for n in ns}
    node_xy[NODE_ID] = X
    for L in LINKS:
        assert L["f"] in by_id or L["f"] == NODE_ID
        assert L["t"] in by_id or L["t"] == NODE_ID
        if L["f"] != NODE_ID:
            assert L["f_port"] in outs_used.get(L["f"], set()), \
                "%s 的 %s 在既有连线中不存在" % (L["f"], L["f_port"])
        if L["t"] != NODE_ID and L["t_port"] not in ins_used.get(L["t"], set()):
            assert L["t_port"] == "in5", "目标端口未登记且不是本脚本要补的 in5: %s" % L
        assert node_xy[L["f"]] < node_xy[L["t"]], "非前向连线 %s→%s" % (L["f"], L["t"])
        assert not any(x.get("f") == L["f"] and x.get("t") == L["t"] and x.get("t_port") == L["t_port"]
                       for x in ls), "重复连线 %s" % L["id"]
        assert not any(x.get("id") == L["id"] for x in ls), "重复连线 id %s" % L["id"]
    print("③ 连线 %d 条: 端口存在 · 全前向 · 无重复 ✅" % len(LINKS))

    # ④ 目标节点 VEH.5.264 补登记 in5
    tgt = by_id["VEH.5.264"]
    tin = list(tgt.get("inputs") or [])
    if "in5" not in tin:
        tin.append("in5")
    tgt["inputs"] = tin
    print("④ 目标节点 %s inputs 补登记: %s" % (tgt["id"], tgt["inputs"]))

    if a.dry_run:
        print("(dry-run: 未写盘)")
        return 0
    bak = FLOW + ".bak_pre_archorch_%s" % time.strftime("%Y%m%d_%H%M%S")
    shutil.copy2(FLOW, bak)
    d["nodes"].append(dict(NODE))
    d["links"].extend(LINKS)
    # exec order: 插在 安全执行边界(VEH.5.264) 前, 保证同拍先仲裁后限幅
    order = d.get("exec", {}).get("order") or []
    if NODE_ID not in order:
        if "VEH.5.264" in order:
            order.insert(order.index("VEH.5.264"), NODE_ID)
        else:
            order.append(NODE_ID)
        d["exec"]["order"] = order
    with open(FLOW, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    # 回读核对
    d2 = json.load(open(FLOW, encoding="utf-8"))
    ids = {n["id"] for n in d2["nodes"]}
    assert NODE_ID in ids
    dangling = [l for l in d2["links"] if l.get("f") not in ids or l.get("t") not in ids]
    print("⑤ 写入 %s\n   节点 %d→%d · 连线 %d→%d · 悬空连线 %d · 备份 %s"
          % (FLOW, len(ns), len(d2["nodes"]), len(ls), len(d2["links"]), len(dangling),
             os.path.basename(bak)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

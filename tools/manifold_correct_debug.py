#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线调试流形引擎核心 /correct (每拍纠偏): 直接调 space_manifold_service 的
post_constraints → post_plan → post_correct (全在当前调试进程内, 不走 8888 HTTP)。

跑法: VSCode 启动配置选 "🎯 流形引擎 /correct 纠偏调试 (manifold_correct_debug)" 按 F5;
      断点可打在 space_manifold_service.py 的 post_correct(242) 任意行。
"""
import os
import sys
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.chdir(ROOT)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import space_manifold_service as svc

START = {"x": 765.0, "y": -163.0, "z": 31.0}
GOAL = {"x": 815.0, "y": -119.0, "z": 15.0}

# 与页面手算示例一致的一组输入 (plan 完第一次调用, 游标从 0 开始)
CUR = {"x": 770.0, "y": -160.0, "z": 68.0}
F = [0.1, -0.2, 1.8, 0, 0, 0]
LAW = "natural_gradient"


def main():
    code, cfg = svc.post_constraints({"task_id": "DEBUG-CORRECT", "sigma_radial": 0.3,
                                      "sigma_axial": 6.0, "cost_weight": 1.0, "max_velocity": 300.0})
    print("[1] /constraints ->", code, cfg["config_id"])
    code, pl = svc.post_plan({"config_id": cfg["config_id"], "start_pose": START, "goal_pose": GOAL})
    cid = pl["corridor_id"]
    print("[2] /plan ->", code, cid, "len", pl["metrics"]["length_mm"], "n", pl["metrics"]["n_points"])

    code, r = svc.post_correct({"corridor_id": cid, "current_pose": CUR,
                                "force_torque": F, "law": LAW})
    print("[3] /correct (natural_gradient) ->", code)
    print(json.dumps(r, ensure_ascii=False, indent=2))

    code, r2 = svc.post_correct({"corridor_id": cid, "current_pose": CUR,
                                 "force_torque": F, "law": "proportional", "reset_cursor": True})
    print("[4] /correct (proportional, reset_cursor) ->", code)
    print(json.dumps(r2, ensure_ascii=False, indent=2))
    return r


if __name__ == "__main__":
    main()

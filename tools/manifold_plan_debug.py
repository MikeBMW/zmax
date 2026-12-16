#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线调试流形引擎 /plan (规划管道): 直接调 space_manifold_service.post_plan,
不走 8888 HTTP, 不改在线服务状态。

跑法: VSCode 启动配置选 "🧭 流形引擎 /plan 规划调试 (manifold_plan_debug)" 按 F5;
      在 space_manifold_service.py 的 post_plan(189) / _corridor(68) 打红点断点单步。

改输入: 改下面的 START / GOAL / SIG_R / SIG_A / ENV_MM / UP_MM 即可。
"""
import os
import sys
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.chdir(ROOT)                     # 与 systemd 一致: WorkingDirectory=/home/ubuntu/zmax
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import space_manifold_service as svc

START = {"x": 535.0, "y": -433.7, "z": 81.0}   # 场景 tasks[2] 起点 (上料位)
GOAL = {"x": 485.3, "y": -119.1, "z": 15.0}    # 场景 tasks[2] attractor (料盘槽位)
SIG_R, SIG_A, V_MAX = 0.3, 6.0, 300.0
ENV_MM, UP_MM = 20.0, 50.0         # 与线上默认值一致


def main():
    code, cfg = svc.post_constraints({"task_id": "DEBUG-PLAN", "sigma_radial": SIG_R,
                                      "sigma_axial": SIG_A, "cost_weight": 1.0,
                                      "max_velocity": V_MAX})
    print("[1] /constraints ->", code, cfg["config_id"], cfg["echo"])
    body = {"config_id": cfg["config_id"], "start_pose": START, "goal_pose": GOAL,
            "env_mm": ENV_MM, "up_mm": UP_MM}
    code, pl = svc.post_plan(body)
    print("[2] /plan ->", code, "status", pl.get("status"), "corridor", pl.get("corridor_id"))
    m = pl["metrics"]
    print("    metrics:", json.dumps(m, ensure_ascii=False))
    print("    length=%s n_points=%s min_clearance=%s pass=%s solve_ms=%s" % (
        m["length_mm"], m["n_points"], m["min_clearance_mm"], m["pass"], pl["solve_ms"]))
    print("    waypoints:", pl["how"]["waypoints"])
    traj = pl["trajectory"]
    print("    traj[0]=%s" % (traj[0],))
    print("    traj[-1]=%s" % (traj[-1],))
    import numpy as np
    P = np.array([[q["x"], q["y"], q["z"]] for q in traj])
    for tag, w in (("start+up", (START["x"], START["y"], START["z"] + UP_MM)),
                   ("start", (START["x"], START["y"], START["z"])),
                   ("goal+up", (GOAL["x"], GOAL["y"], GOAL["z"] + UP_MM)),
                   ("goal", (GOAL["x"], GOAL["y"], GOAL["z"]))):
        j = int(np.argmin(np.linalg.norm(P - np.array(w), axis=1)))
        print("    %-8s idx=%3d s=%6.2f %s" % (tag, j, traj[j]["s"], w))
    return pl


if __name__ == "__main__":
    main()

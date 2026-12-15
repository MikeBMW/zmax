# -*- coding: utf-8 -*-
"""运行主循环 —— 给分段架构套上节拍 + 安全监控 (老倪 2026-12-15 骨架 §五)。

    rgb/depth/pose/force → Orchestrator.step → ActionCmd → send_to_robot(cmd)

安全监控: cmd.warning 含 force_over_gate ⇒ orch.mode = "force_safe" (Orchestrator 下一拍仍会
因为 |F|>gate 走 veto; 这里同步记一次, 与骨架 main_loop 一致)。
getters/send_to_robot 全部注入 —— 自检用假喂数, 真机接 8793 授权通道 + 位姿真值。
"""
from __future__ import annotations

import time


def main_loop(orchestrator, get_rgb, get_depth, get_pose, get_force, language: str,
              send_to_robot=None, hz: float = 10.0, max_steps: int = 0,
              sleep_fn=time.sleep) -> dict:
    n = 0
    log = []
    while True:
        if max_steps and n >= max_steps:
            break
        t0 = time.time()
        rgb = get_rgb()
        depth = get_depth() if callable(get_depth) else None
        pose = get_pose()
        force = get_force()
        cmd = orchestrator.step(rgb, depth, language, pose, force)
        if callable(send_to_robot):
            send_to_robot(cmd)
        n += 1
        log.append({"step": n, "mode": orchestrator.mode,
                    "cmd": cmd.to_dict(),
                    "warning": cmd.warning})
        if "force_over_gate" in str(cmd.warning):
            orchestrator.mode = "force_safe"
        if hz and hz > 0:
            dt = 1.0 / float(hz) - (time.time() - t0)
            if dt > 0:
                sleep_fn(dt)
    return {"steps": n, "log": log}

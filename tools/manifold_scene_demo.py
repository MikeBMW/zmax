#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一个摆盘场景步骤接到流形引擎服务 (/space/manifold) 上跑一圈。

用法:
  python3 tools/manifold_scene_demo.py                    # 默认 step 2 (上料位取模块→放进料盘槽)
  python3 tools/manifold_scene_demo.py --step 5 --law proportional
  python3 tools/manifold_scene_demo.py --base http://127.0.0.1:8888

流程 (就是文档里的 3 步):
  1. GET  /scene              拿摆盘场景 (74 步) 的 tasks[step]: start / attractor
  2. POST /constraints        配 σr / σa → config_id
  3. POST /plan               start → attractor 生成安全管道 → corridor_id + trajectory
  4. 沿管道 trajectory 每拍 POST /correct:
       current_pose = 管道点 + 模拟偏差 (真实系统里 = 真机当前 TCP 位姿)
       force_torque = 模拟接触力 (真实系统里 = 六维力传感器读数)
       执行侧: 位姿 += (delta_x, delta_y, delta_z)
     /correct 只负责把机器人拉回管道参考点, 沿轨迹前进由上位轨迹发生器负责。
"""
import argparse
import json
import math
import urllib.error
import urllib.request
from collections import Counter


def call(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"content-type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8888")
    ap.add_argument("--step", type=int, default=2, help="scene tasks 下标 (0..73)")
    ap.add_argument("--law", default="natural_gradient", choices=["natural_gradient", "proportional"])
    ap.add_argument("--sig-r", type=float, default=0.3)
    ap.add_argument("--sig-a", type=float, default=6.0)
    args = ap.parse_args()
    api = args.base.rstrip("/") + "/space/manifold/api/v1/manifold"

    code, sc = call(api, "GET", "/scene")
    if code != 200:
        raise SystemExit("GET /scene failed: %s %s" % (code, sc))
    tk = sc["dynamic_schedule"]["tasks"][args.step]
    st, at = tk["start"], tk["attractor"]
    print("场景契约: %d 步 / %d 点 @%sHz / %d 个障碍盒 · UPH %s" % (
        sc["meta"]["n_tasks"], sc["meta"]["n_points"], sc["meta"]["sampling_rate_hz"],
        sc["meta"]["n_obstacles"], sc["meta"]["uph"]))
    print("step %d (%s/%s): start=(%.1f, %.1f, %.1f) → attractor=(%.1f, %.1f, %.1f)" % (
        args.step, tk.get("kind"), tk.get("phase"), st["x"], st["y"], st["z"], at["x"], at["y"], at["z"]))

    code, cfg = call(api, "POST", "/constraints", {
        "task_id": "DEMO-STEP-%d" % args.step, "sigma_radial": args.sig_r,
        "sigma_axial": args.sig_a, "cost_weight": 1.0, "max_velocity": 300.0})
    print("\n[1/3] /constraints -> %s %s" % (code, cfg.get("config_id") or cfg))
    if code != 200:
        raise SystemExit(1)

    code, pl = call(api, "POST", "/plan", {
        "config_id": cfg["config_id"],
        "start_pose": {"x": st["x"], "y": st["y"], "z": st["z"]},
        "goal_pose": {"x": at["x"], "y": at["y"], "z": at["z"]}})
    if code != 200:
        print("[2/3] /plan ->", code, pl)
        raise SystemExit(1)
    m = pl["metrics"]
    traj = pl["trajectory"]
    print("[2/3] /plan -> corridor_id=%s status=%s 长 %.1fmm / %d 点 / 最小净空 %.2fmm / pass=%s / %.0fms" % (
        pl["corridor_id"], pl["status"], m["length_mm"], m["n_points"], m["min_clearance_mm"],
        m["pass"], pl["solve_ms"]))
    print("       轨迹: s 0 → %.1fmm, 起点 (%.1f, %.1f, %.1f)" % (
        traj[-1]["s"], traj[0]["x"], traj[0]["y"], traj[0]["z"]))

    # 模拟闭环: 轨迹发生器沿管道走, 执行侧带偏差, 引擎每拍纠偏
    err = [2.5, -1.8, 1.2]          # 初始偏差 mm (执行侧真实位置 - 管道点)
    warns = Counter()
    injected = 0
    err_norms = []
    print("\n[3/3] /correct 每拍循环 (law=%s, 初始偏差 ‖e‖=%.2fmm, 模拟轨迹发生器 4mm/拍推进)" % (
        args.law, math.sqrt(sum(x * x for x in err))))
    for i, p in enumerate(traj):
        # 位姿源: 管道点 + 执行偏差 + 小扰动 (真机时换成真机 TCP 位姿)
        wobble = [0.12 * math.sin(i * 0.9), 0.12 * math.cos(i * 0.7), 0.08 * math.sin(i * 0.5)]
        cur = {"x": p["x"] + err[0] + wobble[0], "y": p["y"] + err[1] + wobble[1],
               "z": p["z"] + err[2] + wobble[2]}
        # 力源: 真机时换成六维力传感器; 这里随偏差给一点接触力
        f = [0.4 * math.sin(i * 0.3), -0.3 * math.cos(i * 0.25), 1.0 + 0.6 * math.sin(i * 0.2)]
        code, c = call(api, "POST", "/correct", {
            "corridor_id": pl["corridor_id"], "current_pose": cur,
            "force_torque": f + [0, 0, 0], "law": args.law})
        if code != 200:
            print("  tick %d -> HTTP %s %s" % (i, code, c))
            break
        # 执行侧: 把 3 个修正量叠加到当前位姿 (= 位姿 + delta)
        err = [err[k] + (c["delta_x"], c["delta_y"], c["delta_z"])[k] for k in range(3)]
        injected += 1 if c["is_injected"] else 0
        warns[c["warning"]] += 1
        err_norms.append(c["error_norm_mm"])
        if i < 6 or i % 20 == 0:
            print("  tick %3d s=%6.1f  e=%6.2fmm  δ=(%+.3f,%+.3f,%+.3f)  V=%.2f  %s  inj=%s" % (
                i, c["s_mm"], c["error_norm_mm"], c["delta_x"], c["delta_y"], c["delta_z"],
                c["V"], c["warning"], c["is_injected"]))
    print("\n汇总: ticks=%d injected=%d/%d  error_norm 首=%.2f 末=%.2f  max=%.2f  warnings=%s" % (
        len(traj), injected, len(traj), err_norms[0], err_norms[-1], max(err_norms), dict(warns)))
    print("corridor_id 还在缓存里(30 分钟内有效): %s" % pl["corridor_id"])
    print("接真机时只换两处: current_pose ← 真机 TCP 真值, force_torque ← 六维力传感器; 执行侧 x+=delta_x,y+=delta_y,z+=delta_z")


if __name__ == "__main__":
    main()

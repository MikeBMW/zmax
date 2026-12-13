#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""URDF 反查机械臂「待机」姿态 —— 默认 = 正常人站姿(手在身前), 可选退避位。

为什么不用手调关节角: 手调的 q 常常举太高、把肘折成一团、或者整条臂向后甩, 用户一眼否。
正解是按 FK 采样 + 约束拒绝 + 打分, 让几何说话。

口径 (forward, 默认): TCP 在身前 (+250..+430)、肘比手高 ≥120mm(小臂朝前下)、
全链不绕到基座后方 (x ≥ -120)、不举高 (≤850)、不钻车体 (≥150)。

用法:
  curl -s http://127.0.0.1:8797/api/urdf -o /tmp/urdf.json
  python3 urdf_home_pose.py --urdf /tmp/urdf.json                      # 前伸自然位 (默认)
  python3 urdf_home_pose.py --urdf /tmp/urdf.json --mode retreat --max-x 300

输出: 一行 q(度) + 最高点/最前 x/TCP/包络, 直接填进页面 HOME_Q_DEG。

⚠️ 待机位要的是「看起来像人站着伸手」: 手在身前、上臂近竖直、只留一个主弯。
   把「越靠后越好」当目标函数会得到向后甩的姿势 (会被一句「正常人哪有双臂向后伸」打回)。
"""
import argparse
import json
import math

import numpy as np


def rpy2R(r, p, y):
    cr, sr, cp, sp, cy, sy = (math.cos(r), math.sin(r), math.cos(p),
                              math.sin(p), math.cos(y), math.sin(y))
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


def axrot(ax, q):
    ax = np.asarray(ax, float)
    n = np.linalg.norm(ax) or 1.0
    x, y, z = ax / n
    c, s = math.cos(q), math.sin(q)
    C = 1.0 - c
    return np.array([[x * x * C + c, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, y * y * C + c, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, z * z * C + c]])


def make_fk(joints):
    def fk(q):
        I = np.eye(3)
        M = {"world": (I, np.zeros(3))}
        qi = 0
        for j in joints:
            pR, pt = M.get(j["parent"], (I, np.zeros(3)))
            R = rpy2R(*j["rpy"])
            if j["type"] in ("revolute", "continuous"):
                R = R @ axrot(j["axis"], q[qi])
                qi += 1
            t = pR @ np.asarray(j["xyz"], float) + pt
            M[j["child"]] = (pR @ R, t)
        return M
    return fk


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--urdf", required=True)
    ap.add_argument("--mode", choices=["forward", "retreat"], default="forward",
                    help="forward=手在身前的自然站姿(默认); retreat=尽可能退到桌后")
    ap.add_argument("--max-x", type=float, default=None,
                    help="全链最前点 x 上限 mm (forward 默认 470; retreat 传 300)")
    ap.add_argument("--min-x", type=float, default=-120.0,
                    help="全链最后点 x 下限 mm (不许绕到基座后方)")
    ap.add_argument("--zmax", type=float, default=850.0, help="最高点上限 mm (不许举高)")
    ap.add_argument("--min-z", type=float, default=150.0,
                    help="最低点下限 mm; 别写 350 —— 连杆1天生在 328, 会一个候选都不剩")
    ap.add_argument("--tcp-x", nargs=2, type=float, default=[250.0, 430.0])
    ap.add_argument("--tcp-z", nargs=2, type=float, default=[400.0, 750.0])
    ap.add_argument("--drop", type=float, default=120.0,
                    help="肘比手高多少 mm 以上 (小臂朝前下; 0=不约束)")
    ap.add_argument("--n", type=int, default=600000)
    ap.add_argument("--seed", type=int, default=103)
    args = ap.parse_args()

    max_x = args.max_x if args.max_x is not None else (470.0 if args.mode == "forward" else 300.0)

    U = json.load(open(args.urdf, encoding="utf-8"))
    joints = U["joints"]
    fk = make_fk(joints)
    tip = U.get("tip") or "tool1"
    names = [j["child"] for j in joints if j["type"] != "fixed"]
    if tip not in names:
        names.append(tip)
    elbow = names[3] if len(names) > 3 else tip        # link4 = 肘

    rng = np.random.default_rng(args.seed)
    best = None
    n_ok = 0
    for _ in range(args.n):
        q = rng.uniform(-178, 178, 6) * math.pi / 180.0
        M = fk(q)
        P = np.array([M[k][1] for k in names]) * 1000.0
        if P[:, 0].max() > max_x or P[:, 0].min() < args.min_x:
            continue
        if P[:, 2].min() < args.min_z or P[:, 2].max() > args.zmax:
            continue
        tcp = P[-1]
        if args.mode == "forward":
            if not (args.tcp_x[0] <= tcp[0] <= args.tcp_x[1]):
                continue
            if not (args.tcp_z[0] <= tcp[2] <= args.tcp_z[1]):
                continue
            if args.drop > 0 and (P[names.index(elbow)][2] - tcp[2]) < args.drop:
                continue        # 小臂没朝下 = 手举在肘上方, 不像伸手
            n_ok += 1
            qd = np.degrees(q)
            bend = abs(qd[2]) + abs(qd[3]) + abs(qd[4])
            sc = (abs(qd[0]) * 0.8 + abs(qd[4]) * 0.6 + abs(qd[5]) * 0.4
                  + bend * 0.25 + abs(tcp[0] - 340) * 0.4
                  + abs(tcp[2] - 470) * 0.4 + abs(tcp[1]) * 0.5)
        else:
            if not (args.tcp_z[0] <= tcp[2] <= args.tcp_z[1]):
                continue
            n_ok += 1
            qd = np.degrees(q)
            bend = abs(qd[2]) + abs(qd[3]) + abs(qd[4])
            sc = bend + abs(tcp[2] - 0.5 * (args.tcp_z[0] + args.tcp_z[1])) * 0.35 + abs(tcp[1]) * 0.45
        if best is None or sc < best[0]:
            best = (sc, q.copy(), tcp.copy(), P, bend)

    if best is None:
        raise SystemExit("no candidate: 放宽 --min-z/--max-x/--tcp-x/--tcp-z 或 --zmax")
    sc, q, tcp, P, bend = best
    qd = [round(float(v), 1) for v in np.degrees(q)]
    print("mode", args.mode, "candidates", n_ok)
    print("HOME_Q_DEG =", qd)
    print("score %.1f  bend %.1f  zmax %.1f  minZ %.1f  minX %.1f  maxX %.1f"
          % (sc, bend, P[:, 2].max(), P[:, 2].min(), P[:, 0].min(), P[:, 0].max()))
    print("tcp mm", np.round(tcp, 1).tolist(), "elbow z %.0f" % P[names.index(elbow)][2])
    print("span mm x %.0f y %.0f" % (P[:, 0].max() - P[:, 0].min(),
                                     P[:, 1].max() - P[:, 1].min()))


if __name__ == "__main__":
    main()

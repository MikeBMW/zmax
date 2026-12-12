#!/usr/bin/env python3
"""相邻 waypoint 连续性体检: 报每侧 残差/净空/相邻关节跳变(中位,p90,max,>60°计数)。

用法: python3 waypoint_continuity.py zmax_data/space_tray_scene_task_ik.json [更多缓存...]
字段兼容: 老缓存没有 tilt_deg/clear, 一律 .get()。
"""
import json
import sys

KNEE = 60.0          # 用户眼里的「大回环」阈值(度)


def scan(path):
    r = json.load(open(path))
    for sd in r.get("sides", []):
        kf = sd.get("kf") or []
        if len(kf) < 2:
            continue
        jumps, worst = [], (0.0, -1, -1)
        for i in range(1, len(kf)):
            q0, q1 = kf[i - 1]["q"], kf[i]["q"]
            d = [abs((q1[j] - q0[j]) * 57.29578) for j in range(len(q0))]
            m = max(d)
            jumps.append(m)
            if m > worst[0]:
                worst = (m, i, d.index(m))
        s = sorted(jumps)
        n = len(s)
        over = sum(1 for x in s if x > KNEE)
        tilts = [f.get("tilt_deg") for f in kf if f.get("tilt_deg") is not None]
        clears = [f.get("clear") for f in kf if f.get("clear") is not None]
        print("%-28s %-2s n=%-5d 残差 max %-6s | 跳变 中位 %5.1f p90 %5.1f max %6.1f | >%d°: %d"
              % (path.split("/")[-1], sd.get("side"), len(kf), sd.get("errMax"),
                 s[n // 2], s[int(n * 0.9)], s[-1], int(KNEE), over))
        if tilts:
            print("     tilt 中位 %5.1f max %6.1f" % (sorted(tilts)[len(tilts) // 2], max(tilts)))
        if clears:
            print("     clear min %7.1f" % min(clears))
        if worst[0] > KNEE:
            print("     最差一处: kf[%d] J%d 跳 %.0f°" % (worst[1], worst[2] + 1, worst[0]))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        scan(p)

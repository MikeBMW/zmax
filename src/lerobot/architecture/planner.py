# -*- coding: utf-8 -*-
"""低频规划器 —— 六航点安全管道 (上升→平移→下降)。

与 tools/space_manifold_service.py /plan 的 how.waypoints 同口径:
    ["start+up", "start(pick)", "start+up(lift)", "goal+up(over)", "goal(place)", "goal+up(retreat)"]

只给几何航点 (不碰障碍物; 障碍包络/管道松弛是 11D HTTP 服务 /plan 的活)。
"""
from __future__ import annotations

from .types import Pose


class LowLevelPlanner:
    def __init__(self, up_mm: float = 50.0):
        self.up_mm = float(up_mm)

    def plan(self, start: Pose, goal: Pose) -> list:
        s, g, u = start, goal, self.up_mm
        return [
            Pose(x=s.x, y=s.y, z=s.z + u, qw=s.qw, qx=s.qx, qy=s.qy, qz=s.qz),   # 1 approach
            Pose(x=s.x, y=s.y, z=s.z,     qw=s.qw, qx=s.qx, qy=s.qy, qz=s.qz),   # 2 pick
            Pose(x=s.x, y=s.y, z=s.z + u, qw=s.qw, qx=s.qx, qy=s.qy, qz=s.qz),   # 3 lift
            Pose(x=g.x, y=g.y, z=g.z + u, qw=g.qw, qx=g.qx, qy=g.qy, qz=g.qz),   # 4 over
            Pose(x=g.x, y=g.y, z=g.z,     qw=g.qw, qx=g.qx, qy=g.qy, qz=g.qz),   # 5 place
            Pose(x=g.x, y=g.y, z=g.z + u, qw=g.qw, qx=g.qx, qy=g.qy, qz=g.qz),   # 6 retreat
        ]

# -*- coding: utf-8 -*-
"""Z-MAX 分层架构升级包 (老倪 2026-12-15).

    L2 YOLO/SAM  看清局部        → lerobot.architecture.perception.L2Perception
    L3 SmolVLA   理解意图/检查    → lerobot.architecture.smolvla.L3SmolVLA
    L4 INTACT    低频预测/反推    → lerobot.architecture.intact.L4Intact
    低频规划器   6 航点安全管道   → lerobot.architecture.planner.LowLevelPlanner
    11D 流形引擎 高频约束/力柔顺  → lerobot.architecture.manifold11.ManifoldEngine11D
    总调度      仲裁/降级/互锁    → lerobot.architecture.orchestrator.Orchestrator
    主循环      hz + 安全监控     → lerobot.architecture.loop.main_loop
"""
from .types import ActionCmd, Intent, ManifoldState, PerceptionResult, Pose
from .manifold11 import ManifoldEngine11D
from .planner import LowLevelPlanner
from .orchestrator import Orchestrator

__all__ = ["Pose", "PerceptionResult", "Intent", "ManifoldState", "ActionCmd",
           "ManifoldEngine11D", "LowLevelPlanner", "Orchestrator"]

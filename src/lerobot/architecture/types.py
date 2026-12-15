# -*- coding: utf-8 -*-
"""统一数据结构 —— Z-MAX 分层架构升级 (L2看清 / L3理解 / L4预测 / 11D保命 / 低频规划)。

口径 (老倪 2026-12-15 架构升级):
    L2 YOLO/SAM   负责"看清局部"   → PerceptionResult
    L3 SmolVLA    负责"理解意图"   → Intent
    L4 INTACT     负责"低频预测"   → Intent / 动作块 (propose_actions)
    11D 流形引擎  负责"高频约束"   → ActionCmd (correct / rate_cap)
    总调度 Orchestrator             → 仲裁 (normal / unknown / force_safe / degrade)

单位: Pose / ManifoldState 的位置一律 **mm** (与 tools/space_manifold_service.py 同口径,
rate_cap=2mm、force_gate=18N); L2 的 YOLO 3D 反投影输出是米, 在 perception.py 里 ×1000 转 mm。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Pose:
    """末端/目标位姿 (位置 mm; 姿态单位四元数 wxyz)。"""
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    qw: float = 1.0
    qx: float = 0.0
    qy: float = 0.0
    qz: float = 0.0

    def xyz(self) -> tuple:
        return (float(self.x), float(self.y), float(self.z))

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PerceptionResult:
    """L2 感知出一项 (目标检测/分割 → 3D 位姿)。"""
    obj_id: str
    pose: Pose
    morphology: str = "unknown"     # "RHS" / "IHS" / "unknown"
    orientation: str = "unknown"    # "label_up" / "label_down" / "unknown"
    confidence: float = 0.0
    tcp: Optional[Pose] = None
    cls: str = ""
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Intent:
    """L3/L4 的意图输出 (action_type: pick / place / flip / hold / unknown)。"""
    action_type: str = "unknown"
    target_pose: Optional[Pose] = None
    source_obj: Optional[str] = None
    need_flip: bool = False
    confidence: float = 0.0
    note: str = ""
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ManifoldState:
    """11D 流形引擎的输入态 (位置 mm; sigma_t 横向容差 / sigma_n 轴向容差, mm)。"""
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    t: float = 0.0
    fx: float = 0.0
    fy: float = 0.0
    fz: float = 0.0
    sigma_t: float = 0.3
    sigma_n: float = 6.0
    confidence: float = 1.0
    cost: float = 1.0

    @classmethod
    def from_pose(cls, p: Pose, **kw) -> "ManifoldState":
        return cls(x=float(p.x), y=float(p.y), z=float(p.z), **kw)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ActionCmd:
    """11D 流形引擎输出的一拍修正 (mm/拍), 也是待下发的最终命令。"""
    dx: float = 0.0
    dy: float = 0.0
    dz: float = 0.0
    is_injected: bool = False
    warning: str = "ok"
    source: str = "manifold"
    energy: Optional[float] = None
    law: str = ""
    mode: str = ""
    note: str = ""

    def delta(self) -> tuple:
        return (float(self.dx), float(self.dy), float(self.dz))

    def to_dict(self) -> dict:
        return asdict(self)

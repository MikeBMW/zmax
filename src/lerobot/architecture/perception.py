# -*- coding: utf-8 -*-
"""L2 感知适配器 (看清局部) —— 包现有真源 YoloPerception (真机域权重 yolo_peg_live.pt)。

- 权重解析: 显式参数 → 环境变量 ZMAX_YOLO_WEIGHTS → <repo>/models/yolo_peg_live.pt (在役)
            → perception_yolo.default_weights_path() (COCO 兜底, 会如实标注)
- 2D→3D: 直接复用 YoloPerception.to_3d (平面假设反投影, 米) → ×1000 转 mm (本架构统一单位)。
- 形态/朝向: 检测结果有该字段才传, 否则 "unknown" (不编造 RHS/label_up)。
"""
from __future__ import annotations

import os
import sys

import numpy as np

from .types import PerceptionResult, Pose

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def _live_weights() -> str:
    return os.path.join(REPO, "models", "yolo_peg_live.pt")


class L2Perception:
    def __init__(self, weights: str | None = None, conf: float = 0.4):
        src = os.path.join(REPO, "src")
        if src not in sys.path:
            sys.path.insert(0, src)
        from lerobot.policies.left_right.state_space.perception_yolo import (  # noqa: PLC0415
            YoloPerception, default_weights_path)

        w = weights or os.environ.get("ZMAX_YOLO_WEIGHTS") or None
        if not w:
            w = _live_weights() if os.path.isfile(_live_weights()) else default_weights_path()
        self.weights = w
        self.conf = float(conf)
        self.yolo = YoloPerception(weights=w)

    def infer(self, rgb, depth=None, conf: float | None = None) -> list:
        """一帧 RGB → [PerceptionResult] (3D 位置 mm; 平面假设反投影, 无深度时用标定平面)。"""
        if rgb is None:
            return []
        img = np.asarray(rgb)
        dets = self.yolo.detect_all(img, conf=(self.conf if conf is None else float(conf)))
        out = []
        for i, d in enumerate(dets):
            cls = str(d.get("cls") or "")
            pose = Pose()
            p3 = self.yolo.to_3d({cls: d})
            if cls in p3 and p3[cls] is not None:
                pt = np.asarray(p3[cls], float).ravel()
                pose = Pose(x=float(pt[0]) * 1000.0, y=float(pt[1]) * 1000.0, z=float(pt[2]) * 1000.0)
            out.append(PerceptionResult(
                obj_id="%s#%d" % (cls, i), pose=pose,
                morphology=str(d.get("morphology") or "unknown"),
                orientation=str(d.get("orientation") or "unknown"),
                confidence=float(d.get("conf") or 0.0), cls=cls,
                extra={"box": d.get("box"), "cx": d.get("cx"), "cy": d.get("cy"),
                       "units": "pose_mm (YOLO 3D ×1000)", "weights": os.path.basename(self.weights)},
            ))
        return out

    def status(self) -> dict:
        return {"weights": self.weights, "classes": len(getattr(self.yolo, "names", {}) or {})}

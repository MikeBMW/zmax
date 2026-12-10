# -*- coding: utf-8 -*-
"""manifold_guard.py — 后端流形安全通道：把策略输出的动作块过一遍引擎硬投影。

定位 (2026-12-09):
    这条通道**不是**新算法。它就是 core/manifold11d.step11 已有的那套:
      G11 各向异性度规 → ∇V_cost → 黎曼自然梯度修正 (速率上限 2mm/拍)
      → constrained_step (6D 隐藏量硬约束 QP) → abort 止损 (回撤 3mm) → gate
    本模块只做三件事: 单位与分量口径的显式映射 / 逐拍串联 / 留证 (改了哪一步、改了多少)。

红线 (与引擎同):
    · 不下发运动。只返回"被投影后的动作增量 + 门控 + 报告", 下发仍走 L2/授权链。
    · 夹爪维**原样透传**, 引擎只动 4D 宏观 (x,y,z,进度)。
    · 单位必须是米。策略若是归一化动作, 先反归一化再进来; 幅值 >50mm/拍 直接 ValueError, 不静默。
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np

from lerobot.manifold.core.manifold11d import DEFAULT_CARD, step11

MAX_STEP_M = 0.050          # 单拍宏观位移上限 (50mm), 超过视为单位/口径错
RATE_CAP_M = 0.002          # 引擎成本修正速率上限 (与 step11 的 np.clip 同口径)


class ManifoldGuard:
    """策略动作 → 引擎硬投影 → 安全动作块 + 逐拍报告。"""

    def __init__(
        self,
        card: dict | None = None,
        *,
        pos_slice: tuple[int, int] = (0, 3),
        rot_slice: tuple[int, int] | None = None,
        grip_index: int | None = None,
        pose: dict | None = None,
        enable: bool = True,
        max_step_m: float = MAX_STEP_M,
    ) -> None:
        self.card = dict(DEFAULT_CARD)
        if card:
            self.card.update({k: v for k, v in card.items() if k in DEFAULT_CARD})
        self.pos = pos_slice
        self.rot = rot_slice
        self.grip = grip_index
        self.pose = pose or {"xyz": [0.0, 0.0, 0.0], "progress": 0.5}
        self.enable = bool(enable)
        # 双保险: 引擎 QP 之外, 再给输出位移一道硬顶 (防止未来改引擎后输出大跳)
        self.max_step_m = float(max_step_m)

    # ── 单拍 ──────────────────────────────────────────────────────────
    def project_step(self, raw: np.ndarray, hidden: dict | None = None,
                     progress: float | None = None) -> dict:
        """raw: [A] 动作 (米/弧度, 已反归一化) → dict{action, raw, delta, report}"""
        raw = np.asarray(raw, float).ravel()
        a, b = self.pos
        dxyz = raw[a:b]
        if dxyz.size != 3:
            raise ValueError(f"pos_slice={self.pos} 取不到 3 维, 实际 {raw.shape}")
        if float(np.abs(dxyz).max()) > MAX_STEP_M:
            raise ValueError(
                f"单拍位移 {float(np.abs(dxyz).max())*1000:.1f}mm > {MAX_STEP_M*1000:.0f}mm"
                " — 动作可能没反归一化, 拒绝猜测")
        if not self.enable:
            return {"action": raw.copy(), "raw": raw.copy(), "delta": None,
                    "report": {"enabled": False}}

        pose = dict(self.pose)
        if progress is not None:
            pose["progress"] = float(progress)
        ctx = {
            "in1": {"xyz": list(map(float, pose.get("xyz", [0, 0, 0]))),
                    "progress": float(pose.get("progress", 0.5))},
            "in2": dict(hidden or {}),
            "in3": {"delta": [float(dxyz[0]), float(dxyz[1]), float(dxyz[2]), 0.0]},
            "in4": dict(self.card),
        }
        t0 = time.perf_counter()
        out = step11(ctx)
        dt_us = (time.perf_counter() - t0) * 1e6

        delta4 = np.asarray(out["delta"], float)           # 引擎投影后的 4D (m, 进度)
        act6 = np.asarray(out["action6"], float)           # [dx,dy,dz,dRx,dRy,dRz]
        safe = raw.copy()
        safe[a:b] = delta4[:3]                             # 只改位置; 姿态/夹爪不动
        if self.rot is not None:
            r0, r1 = self.rot
            if r1 - r0 == 3:
                safe[r0:r1] = act6[3:6]                    # 引擎给的姿态增量 (默认恒 0)
        capped = False
        step = float(np.abs(delta4[:3]).max())
        if step > self.max_step_m:                     # 输出位移硬顶
            delta4 = delta4.copy()
            delta4[:3] *= self.max_step_m / max(1e-12, step)
            safe[a:b] = delta4[:3]
            capped = True
        corr_mm = float(np.linalg.norm(delta4[:3] - dxyz) * 1000.0)
        return {
            "action": safe, "raw": raw.copy(), "delta": delta4,
            "report": {
                "enabled": True,
                "correction_mm": corr_mm,
                "at_rate_cap": bool(corr_mm >= RATE_CAP_M * 1000 * 0.999),
                "capped": capped,
                "step_mm": float(np.abs(delta4[:3]).max() * 1000.0),
                "hard_projected": bool(out.get("hard_projected")),
                "abort": bool(out.get("abort")),
                "gate": out.get("gate"),
                "utilization": out.get("utilization"),
                "C_tilde": out.get("C_tilde"),
                "V_cost": out.get("V_cost"),
                "arbitration": (out.get("arbitration") or {}).get("choice"),
                "engine_us": round(dt_us, 1),
                "src": "manifold11d.step11",
            },
        }

    # ── 一块 (T 拍) ────────────────────────────────────────────────────
    def project_chunk(self, chunk: np.ndarray, hidden: dict | None = None,
                      progress: float | None = None) -> dict:
        chunk = np.atleast_2d(np.asarray(chunk, float))
        acts, reps = [], []
        for t in range(chunk.shape[0]):
            r = self.project_step(chunk[t], hidden=hidden,
                                  progress=None if progress is None else progress + 0.01 * t)
            acts.append(r["action"]); reps.append(r["report"])
        return {"actions": np.stack(acts), "reports": reps,
                "any_abort": any(x.get("abort") for x in reps),
                "max_correction_mm": max((x.get("correction_mm", 0.0) for x in reps),
                                         default=0.0)}

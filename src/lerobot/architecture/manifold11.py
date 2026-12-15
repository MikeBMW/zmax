# -*- coding: utf-8 -*-
"""11D 流形引擎 (高频安全约束) —— 与 tools/space_manifold_service.py /correct 同口径。

数学 (与 HTTP 服务 2026-12-14 自然梯度律同一套, 只差"目标点由调用方直给"而非沿管道取):
    e = target − current
    度规 W = diag(1/σt², 1/σt², 1/σn²)      (σt 横向/Y X, σn 轴向 Z 容差)
    natural_gradient: d = e ⊙ (W / max(W))   (最敏感轴满步, 其余按 (σmin/σi)² 衰减)
    proportional    : d = α·e                 (各向同性, 插装类动作该用这条)
    力柔顺:          d += [−admittance·Fx, −admittance·Fy, 0]
    限幅:            ‖d‖ ≤ rate_cap (mm/拍)
    能量:            V = ½·eᵀWe + ½·(|F|/F_gate)²
    判定:            |F| > F_gate → force_over_gate (不注入) · ‖e‖ < 0.5 → converged

服务端真源: tools/space_manifold_service.py (RATE_CAP_MM=2.0 · F_GATE_N=18.0 ·
ALPHA=0.5 · ADMITTANCE=0.05)。本类是纯 numpy, 不依赖 torch, 可被状态空间节点/循环直接调用。
"""
from __future__ import annotations

import numpy as np

from .types import ActionCmd, ManifoldState


class ManifoldEngine11D:
    def __init__(self, rate_cap_mm: float = 2.0, force_gate: float = 18.0,
                 admittance: float = 0.05, alpha: float = 0.5):
        self.rate_cap = float(rate_cap_mm)
        self.force_gate = float(force_gate)
        self.admittance = float(admittance)
        self.alpha = float(alpha)

    def correct(self, current: ManifoldState, target: ManifoldState,
                force_xyz=(0.0, 0.0, 0.0), law: str = "natural_gradient",
                rate_cap_mm: float | None = None) -> ActionCmd:
        e = np.array([float(target.x) - float(current.x),
                      float(target.y) - float(current.y),
                      float(target.z) - float(current.z)], dtype=float)

        sr = max(float(target.sigma_t), 1e-3)
        sa = max(float(target.sigma_n), 1e-3)
        W = np.array([1.0 / sr ** 2, 1.0 / sr ** 2, 1.0 / sa ** 2], dtype=float)

        lw = str(law or "natural_gradient").lower()
        if lw in ("natural_gradient", "natural", "metric"):
            lw = "natural_gradient"
            d = e * (W / float(W.max()))
        elif lw in ("proportional", "prop", "iso"):
            lw = "proportional"
            d = self.alpha * e
        else:
            raise ValueError("law 只支持 natural_gradient | proportional (收到 %r)" % (law,))

        # 力柔顺退让: XY 按接触力反推, Z 不推 (免得往上跑; 与 HTTP 服务同口径)
        F = np.asarray(force_xyz, dtype=float).ravel()
        F = np.array([F[0] if F.size > 0 else 0.0,
                      F[1] if F.size > 1 else 0.0,
                      F[2] if F.size > 2 else 0.0], dtype=float)
        d = d + np.array([-self.admittance * F[0], -self.admittance * F[1], 0.0], dtype=float)

        cap = float(self.rate_cap if rate_cap_mm is None else rate_cap_mm)
        n = float(np.linalg.norm(d))
        if n > cap:
            d = d * (cap / n)

        fmag = float(np.linalg.norm(F))
        V = 0.5 * float(np.sum(W * e * e)) + 0.5 * (fmag / self.force_gate) ** 2
        warns = []
        if fmag > self.force_gate:
            warns.append("force_over_gate")
        if float(np.linalg.norm(e)) < 0.5:
            warns.append("converged")
        injected = (fmag <= self.force_gate) and (float(np.linalg.norm(d)) > 0.01)
        return ActionCmd(
            dx=float(d[0]), dy=float(d[1]), dz=float(d[2]),
            is_injected=bool(injected),
            warning=",".join(warns) if warns else "ok",
            source="manifold", energy=float(V), law=lw,
        )

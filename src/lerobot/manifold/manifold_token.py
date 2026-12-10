# -*- coding: utf-8 -*-
"""manifold_token.py — 流形 Token：把 11D 物理约束编成可注入潜空间的 192 维向量。

设计口径 (2026-12-09, 接 INTACT-JEPA 前端):
    物理量真源 = 引擎 step11 的返回 (V_cost / C~ / util / gate) + mani11_bus.latest()
    编码       = 10 个 O(1) 标量 → Linear(10, d)  **全零初始化**
    注入       = emb = emb + token   ⇒ 起步严格恒等, 加条件不影响已有权重 (零回归)

为什么不是提案里的 11→256→768 MLP:
    本 ckpt 的 ViT hidden = 192 (config.json: hidden_size 192), 762 维对不上;
    且随机初始化会把物理量当噪声灌进潜空间。零初始化的单层足够, 训练再把它拧开。

红线: 本模块**不改任何权重语义**, 只多一个可学习的加性偏置; 关掉 (weights=0) 与基线逐位相同。
"""
from __future__ import annotations

import numpy as np
import torch
from torch import nn

# 10 个标量的顺序与含义 (全部归一化到 O(1), 未归一化的口径写在备注里)
TOKEN_FIELDS = (
    "C_tilde",      # C / budget                     成本占预算比
    "V_cost",       # ½ g_C C~² + softplus 壁垒 (无量纲)
    "util_max",     # max 6D 隐藏量利用率 ∈[0,1]      1 = 顶到安全边界
    "force_rel",    # |F| / F_radial_max              接触力占允许力比
    "sigma_n_rel",  # σ_n / tol_normal_mm             法向公差占用
    "sigma_t_rel",  # σ_t / tol_tangent_mm            切向公差占用
    "conf",         # 感知置信度 ∈[0,1]
    "margin",       # 1 - util_max                    剩余裕度
    "abort",        # 0/1                             引擎判止损
    "corr_rel",     # |corr| / 2mm                    成本修正在速率上限里的占比
)
DIM_TOKEN = len(TOKEN_FIELDS)


def features_from_engine(out: dict, *, f_max: float = 60.0,
                         tol_n: float = 0.05, tol_t: float = 0.20,
                         rate_cap_mm: float = 2.0) -> np.ndarray:
    """引擎 step11 的一拍返回 → 10 维归一化标量。缺项按中性值, 不编数。"""
    _x = out.get("X11")
    X11 = np.asarray(_x if _x is not None else [], float).ravel()
    force = X11[4:7] if X11.size >= 7 else np.zeros(3)
    sig = X11[7:9] if X11.size >= 9 else np.zeros(2)
    _c = out.get("cost_correction")
    corr = np.asarray(_c if _c is not None else [0, 0, 0, 0], float).ravel()[:3]
    _u = out.get("utilization")
    util = np.asarray(_u if _u is not None else [0] * 6, float).ravel()
    return np.array([
        float(out.get("C_tilde", 0.0) or 0.0),
        float(out.get("V_cost", 0.0) or 0.0),
        float(np.max(util)) if util.size else 0.0,
        float(np.linalg.norm(force) / max(1e-9, f_max)),
        float(sig[0] / max(1e-9, tol_n)) if sig.size else 0.0,
        float(sig[1] / max(1e-9, tol_t)) if sig.size > 1 else 0.0,
        float((out.get("gate") or {}).get("conf_ok", 1.0)) and 1.0 or 0.0,
        1.0 - (float(np.max(util)) if util.size else 0.0),
        1.0 if out.get("abort") else 0.0,
        float(np.linalg.norm(corr) * 1000.0 / max(1e-9, rate_cap_mm)),
    ], float)


class ManifoldTokenEncoder(nn.Module):
    """10 → d 的单层线性, 全零初始化 ⇒ 初始输出恒 0 (加条件不影响既有权重)。"""

    def __init__(self, dim: int = 192, n_fields: int = DIM_TOKEN, scale: float = 1.0):
        super().__init__()
        self.proj = nn.Linear(n_fields, dim)
        nn.init.zeros_(self.proj.weight)
        nn.init.zeros_(self.proj.bias)
        self.scale = float(scale)

    def forward(self, feat: torch.Tensor) -> torch.Tensor:
        """feat: [..., 10] → [..., d]；初始 weigh=0 ⇒ 输出全 0。"""
        return self.scale * self.proj(feat)

    @torch.no_grad()
    def inject(self, emb: torch.Tensor, feat: torch.Tensor) -> torch.Tensor:
        """emb: [B,T,d] (JEPA encoder 出口) + feat: [B,T,10] → 加性注入后的 [B,T,d]。"""
        tok = self.forward(feat.to(emb.dtype))
        return emb + tok

    def is_noop(self, atol: float = 0.0) -> bool:
        return bool(self.proj.weight.abs().max().item() <= atol
                    and self.proj.bias.abs().max().item() <= atol)


def selftest() -> dict:
    """零初始化 ⇒ 注入后与基线逐位相同; 拧开权重后变化量与物理量单调。"""
    torch.manual_seed(0)
    d = 192
    enc = ManifoldTokenEncoder(d)
    emb = torch.randn(1, 3, d)
    feat = torch.zeros(1, 3, DIM_TOKEN)
    feat[..., 2] = 0.9                                   # util_max 很高 (危险)
    out0 = enc.inject(emb, feat)
    d0 = float((out0 - emb).abs().max())
    with torch.no_grad():                                 # 模拟训练后: 给 util 维一个正增益
        enc.proj.weight[0, 2] = 0.5
    out1 = enc.inject(emb, feat)
    d1 = float((out1 - emb).abs().max())
    feat2 = feat.clone(); feat2[..., 2] = 0.1
    d2 = float((enc.inject(emb, feat2) - emb).abs().max())
    return {
        "zero_init_bitexact": d0,      # 判据: == 0
        "after_train_max_delta": d1,   # 应 > 0
        "monotone_with_util": d1 > d2, # 危险时改动更大
        "is_noop_flag": ManifoldTokenEncoder(d).is_noop(),
        "fields": DIM_TOKEN, "dim": d,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(selftest(), ensure_ascii=False, indent=1))

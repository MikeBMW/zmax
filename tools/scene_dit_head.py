#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""DiT (Diffusion/Flow-Matching Transformer) action-chunk head with conditioning injection.

条件注入: cond vector (latent z_t 192 + goal delta 192 + manifold6 + skill_ctx 24 + prev_action 8 = 422)
  → cond MLP → 与 timestep embedding 相加 → 每个 DiT block 通过 adaLN-Zero (shift/scale/gate) 调制。
目标: 生成 [H=8, D=8] 动作块 (dq6 rad + gripper + pad), rectified-flow 速度场 v = a1 - a0。
"""
from __future__ import annotations
import math
import torch
import torch.nn as nn
import torch.nn.functional as F


def timestep_embedding(t: torch.Tensor, dim: int, max_period: int = 10000) -> torch.Tensor:
    half = dim // 2
    freqs = torch.exp(-math.log(max_period) * torch.arange(half, device=t.device, dtype=torch.float32) / half)
    args = t.float()[:, None] * freqs[None, :]
    emb = torch.cat([torch.cos(args), torch.sin(args)], dim=-1)
    if dim % 2 == 1:
        emb = torch.cat([emb, torch.zeros_like(emb[:, :1])], dim=-1)
    return emb


class DiTBlock(nn.Module):
    def __init__(self, dim: int, heads: int = 4, mlp_ratio: float = 4.0, dropout: float = 0.0):
        super().__init__()
        self.dim = int(dim)
        self.heads = int(heads)
        self.norm1 = nn.LayerNorm(dim, elementwise_affine=False)
        self.attn = nn.MultiheadAttention(dim, heads, batch_first=True, dropout=float(dropout))
        self.drop1 = nn.Dropout(float(dropout))
        self.norm2 = nn.LayerNorm(dim, elementwise_affine=False)
        self.mlp = nn.Sequential(nn.Linear(dim, int(dim * mlp_ratio)), nn.GELU(),
                                 nn.Linear(int(dim * mlp_ratio), dim))
        self.drop2 = nn.Dropout(float(dropout))
        self.ada = nn.Linear(dim, 6 * dim)
        nn.init.zeros_(self.ada.weight); nn.init.zeros_(self.ada.bias)

    @staticmethod
    def _mod(x, shift, scale):
        return x * (1 + scale) + shift

    def forward(self, x: torch.Tensor, c: torch.Tensor) -> torch.Tensor:
        # x [B,H,D], c [B,dim]
        mods = self.ada(F.silu(c)).chunk(6, dim=-1)
        sh1, sc1, g1, sh2, sc2, g2 = [m[:, None, :] for m in mods]
        h = self._mod(self.norm1(x), sh1, sc1)
        h = self.attn(h, h, h, need_weights=False)[0]
        x = x + (1.0 + g1) * self.drop1(h)
        h = self._mod(self.norm2(x), sh2, sc2)
        x = x + (1.0 + g2) * self.drop2(self.mlp(h))
        return x


class SceneDiTHead(nn.Module):
    def __init__(self, cond_dim: int = 422, action_dim: int = 8, horizon: int = 8,
                 hidden: int = 256, depth: int = 4, heads: int = 4, mlp_ratio: float = 4.0,
                 dropout: float = 0.0):
        super().__init__()
        self.cond_dim = int(cond_dim); self.action_dim = int(action_dim); self.horizon = int(horizon)
        self.hidden = int(hidden); self.depth = int(depth); self.heads = int(heads)
        self.dropout = float(dropout)
        self.cond_mlp = nn.Sequential(nn.Linear(cond_dim, hidden), nn.SiLU(), nn.Linear(hidden, hidden))
        self.t_mlp = nn.Sequential(nn.Linear(hidden, hidden), nn.SiLU(), nn.Linear(hidden, hidden))
        self.token_in = nn.Linear(action_dim, hidden)
        self.pos = nn.Parameter(torch.zeros(1, horizon, hidden))
        nn.init.trunc_normal_(self.pos, std=0.02)
        self.blocks = nn.ModuleList([DiTBlock(hidden, heads, mlp_ratio, dropout) for _ in range(depth)])
        self.norm_out = nn.LayerNorm(hidden, elementwise_affine=False)
        self.ada_out = nn.Linear(hidden, 2 * hidden)
        nn.init.zeros_(self.ada_out.weight); nn.init.zeros_(self.ada_out.bias)
        self.head = nn.Linear(hidden, action_dim)
        nn.init.zeros_(self.head.weight); nn.init.zeros_(self.head.bias)

    def forward(self, x_t: torch.Tensor, t: torch.Tensor, cond: torch.Tensor) -> torch.Tensor:
        # x_t [B,H,D], t [B] in [0,1], cond [B,C] → velocity [B,H,D]
        B, H, D = x_t.shape
        c = self.cond_mlp(cond) + self.t_mlp(timestep_embedding(t * 1000.0, self.hidden))
        h = self.token_in(x_t) + self.pos[:, :H]
        for blk in self.blocks:
            h = blk(h, c)
        sh, sc = self.ada_out(F.silu(c)).chunk(2, dim=-1)
        h = self._mod(self.norm_out(h), sh[:, None], sc[:, None])
        return self.head(h)

    @staticmethod
    def _mod(x, shift, scale):
        return x * (1 + scale) + shift

    @torch.no_grad()
    def sample(self, cond: torch.Tensor, steps: int = 12, seed: int = 0) -> torch.Tensor:
        g = torch.Generator(device=cond.device).manual_seed(int(seed))
        x = torch.randn(cond.size(0), self.horizon, self.action_dim, device=cond.device,
                        dtype=torch.float32, generator=g)
        for i in range(int(steps)):
            t = torch.full((cond.size(0),), i / float(steps), device=cond.device, dtype=torch.float32)
            v = self.forward(x, t, cond)
            x = x + v / float(steps)
        return x

    def config(self) -> dict:
        return {"cond_dim": self.cond_dim, "action_dim": self.action_dim, "horizon": self.horizon,
                "hidden": self.hidden, "depth": self.depth, "heads": self.heads,
                "dropout": self.dropout}

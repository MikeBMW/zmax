"""11D condition -> 192D latent conditioning (FiLM / additive condition field).

Scientific contract
-------------------
* The 11D condition is NOT multiplied element-wise with the 192D latent.
  It is first metric-normalized (using the same sigma_r/sigma_a definition as
  the manifold service), passed through an MLP, and used to produce FiLM
  parameters (gamma, beta):
      z' = z * (1 + gamma) + beta
* The last linear layer is zero-initialized, so at initialization
      z' == z   exactly (max|delta| == 0.0)
  which gives a bitwise no-op baseline until training intentionally moves it.
* Shape/dimension errors raise instead of silently broadcasting/truncating.
* confidence may be None/NaN; it is mapped to 0 and never propagated as NaN.

Input vector order (same as manifold /space/manifold debug/state):
  0 x, 1 y, 2 z, 3 t, 4 fx, 5 fy, 6 fz,
  7 sigma_radial, 8 sigma_axial, 9 confidence, 10 cost
Units: x/y/z mm, t s, force N, sigma mm.
"""
from __future__ import annotations

import torch
import torch.nn as nn

DIM_11 = 11
LATENT_DIM = 192


class Condition11D(nn.Module):
    """Metric-normalized 11D condition field for a 192D INTACT latent.

    Parameters
    ----------
    latent_dim : int
        Width of the latent (192 for INTACT ViT+Projector).
    hidden_dim : int
        Hidden width of the condition encoder.
    sigma_r, sigma_a : float
        Nominal radial/axial tolerances used for normalization (default 0.3 / 6 mm).
    force_gate : float
        Force normalization scale in newtons (default 18 N force fence).
    time_scale : float
        Time normalization scale in seconds.
    cost_scale : float
        Cost normalization scale.
    """

    def __init__(
        self,
        latent_dim: int = LATENT_DIM,
        hidden_dim: int = 64,
        sigma_r: float = 0.3,
        sigma_a: float = 6.0,
        force_gate: float = 18.0,
        time_scale: float = 1.0,
        cost_scale: float = 1.0,
    ) -> None:
        super().__init__()
        if latent_dim <= 0 or hidden_dim <= 0:
            raise ValueError("latent_dim and hidden_dim must be > 0")
        if sigma_r <= 0 or sigma_a <= 0 or force_gate <= 0 or time_scale <= 0 or cost_scale <= 0:
            raise ValueError("normalization scales must be > 0")
        self.latent_dim = int(latent_dim)
        self.hidden_dim = int(hidden_dim)
        self.register_buffer("sigma_r", torch.tensor(float(sigma_r)))
        self.register_buffer("sigma_a", torch.tensor(float(sigma_a)))
        self.register_buffer("force_gate", torch.tensor(float(force_gate)))
        self.register_buffer("time_scale", torch.tensor(float(time_scale)))
        self.register_buffer("cost_scale", torch.tensor(float(cost_scale)))
        self.net = nn.Sequential(
            nn.Linear(DIM_11, hidden_dim),
            nn.GELU(),
            nn.Linear(hidden_dim, hidden_dim),
            nn.GELU(),
            nn.Linear(hidden_dim, 2 * latent_dim),
        )
        # Exact identity baseline: z' = z at init.
        nn.init.zeros_(self.net[-1].weight)
        nn.init.zeros_(self.net[-1].bias)

    def normalize(self, s11: torch.Tensor, ref: torch.Tensor | None = None) -> torch.Tensor:
        """Normalize an 11D state relative to a reference state using the metric.

        `s11` and `ref` must have shape (..., 11). `ref` defaults to zeros;
        for positional channels x/y/z pass the attractor/goal so that the
        normalized coordinates are metric-scaled errors e_i / sigma_i.
        """
        if s11.shape[-1] != DIM_11:
            raise ValueError(f"expected 11D state in last dim, got {tuple(s11.shape)}")
        if ref is not None and ref.shape[-1] != DIM_11:
            raise ValueError(f"expected 11D ref in last dim, got {tuple(ref.shape)}")
        s = s11.to(dtype=torch.float32)
        r = torch.zeros_like(s) if ref is None else ref.to(dtype=s.dtype, device=s.device)
        if r.shape != s.shape:
            r = r.expand_as(s)
        # confidence may be NaN/None -> 0, never NaN.
        s = torch.nan_to_num(s, nan=0.0, posinf=0.0, neginf=0.0)
        r = torch.nan_to_num(r, nan=0.0, posinf=0.0, neginf=0.0)
        diff = s - r
        sr, sa = self.sigma_r.to(s.device, s.dtype), self.sigma_a.to(s.device, s.dtype)
        fg = self.force_gate.to(s.device, s.dtype)
        ts = self.time_scale.to(s.device, s.dtype)
        cs = self.cost_scale.to(s.device, s.dtype)
        u = torch.empty_like(s)
        u[..., 0] = diff[..., 0] / sr
        u[..., 1] = diff[..., 1] / sr
        u[..., 2] = diff[..., 2] / sa
        u[..., 3] = s[..., 3] / ts
        u[..., 4:7] = s[..., 4:7] / fg
        u[..., 7] = s[..., 7] / sr
        u[..., 8] = s[..., 8] / sa
        u[..., 9] = s[..., 9]  # confidence already 0 when missing
        u[..., 10] = s[..., 10] / cs
        # Keep arithmetic bounded but preserve sign (tested finite on huge inputs).
        return torch.clamp(u, -10.0, 10.0)

    def _modulate(self, z: torch.Tensor, u: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        if z.shape[-1] != self.latent_dim:
            raise ValueError(f"z last dim must be {self.latent_dim}, got {tuple(z.shape)}")
        if u.shape[-1] != DIM_11:
            raise ValueError(f"condition must be 11D, got {tuple(u.shape)}")
        # Support z (B, D) or (B, T, D) with s (B, 11) or (B, T, 11).
        if z.ndim == 2:
            if u.ndim != 2 or u.shape[0] != z.shape[0]:
                raise ValueError(f"shape mismatch z={tuple(z.shape)} s={tuple(u.shape)}")
            m = self.net(u)  # (B, 2D)
            gamma, beta = m.chunk(2, dim=-1)
            z_out = z * (1.0 + gamma) + beta
            return z_out, gamma, beta
        if z.ndim == 3:
            if u.ndim == 2:
                if u.shape[0] != z.shape[0]:
                    raise ValueError(f"shape mismatch z={tuple(z.shape)} s={tuple(u.shape)}")
                u = u.unsqueeze(1).expand(-1, z.shape[1], -1)
            elif u.ndim != 3 or u.shape[:2] != z.shape[:2]:
                raise ValueError(f"shape mismatch z={tuple(z.shape)} s={tuple(u.shape)}")
            m = self.net(u)  # (B, T, 2D)
            gamma, beta = m.chunk(2, dim=-1)
            z_out = z * (1.0 + gamma) + beta
            return z_out, gamma, beta
        raise ValueError(f"z must be 2D or 3D, got shape {tuple(z.shape)}")

    def forward(
        self,
        z: torch.Tensor,
        s11: torch.Tensor,
        ref: torch.Tensor | None = None,
    ) -> dict[str, torch.Tensor]:
        """Apply the 11D condition field to a 192D latent.

        Returns dict with:
          z_cond      : conditioned latent, same shape as z
          gamma, beta : FiLM parameters (B[,T], latent_dim)
          u           : normalized 11D condition (B[,T], 11)
          delta_norm  : per-token L2 norm of (z_cond - z)
          max_abs_delta : scalar max|z_cond - z|
        """
        if z.ndim not in (2, 3):
            raise ValueError(f"z must be 2D or 3D, got shape {tuple(z.shape)}")
        if s11.shape[-1] != DIM_11:
            raise ValueError(f"condition must be 11D, got shape {tuple(s11.shape)}")
        # Move condition to z's device/dim; u is built for the condition
        # leading dims, then _modulate handles B or B,T broadcasting.
        u = self.normalize(s11.to(device=z.device), None if ref is None else ref.to(device=z.device))
        z_out, gamma, beta = self._modulate(z, u)
        delta = z_out - z
        return {
            "z_cond": z_out,
            "gamma": gamma,
            "beta": beta,
            "u": u,
            "delta_norm": torch.linalg.vector_norm(delta, dim=-1),
            "max_abs_delta": delta.abs().max(),
        }

    def extra_repr(self) -> str:
        return (
            f"latent_dim={self.latent_dim}, hidden_dim={self.hidden_dim}, "
            f"sigma_r={float(self.sigma_r):.3g}, sigma_a={float(self.sigma_a):.3g}, "
            f"force_gate={float(self.force_gate):.3g}"
        )

# -*- coding: utf-8 -*-
"""INTACT-Frenet 训练骨架 (真数据 · 可跑 · 有基线对照)

口径 (老倪 12-28 设计):
  · 参考曲线 γ(s) = 安全管道中心线 (这里用真机轨迹的平滑标称线当管道), 法兰 = "车"
  · 目标不是绝对 xyz, 而是 Frenet 增量: Δ = (Δs, Δd_N, Δd_B, Δω_N, Δω_B, Δω_T)
  · 度规加权损失 w = diag(1/σa², 1/σr², 1/σr², 1,1,1)  (σa=6mm 轴向松, σr=0.3mm 径向紧)
  · 单拍限幅惩罚: max(0, |Δ_pos| - 2mm)²
  · 结构化区 (structured_mask=1, 近槽位段) → 抑制端到端动作监督, 只留潜空间预测
  · SADL 正则: Demand (latent 方差/去相关, 防坍缩) + Supply (H 范数包络, 目标 sg)
  · JEPA: predictor 预测下一拍潜变量, 目标 stop-grad + EMA target encoder
  · 对照: zero / mean / last_prev 三个平凡基线 (同口径, 同 split)

观测只给 state(s/L, dN, dB, ω3) + prev(上一拍 Δ); tgt 绝不进 obs (否则恒等映射)
数据: zmax_data/rokae_sdk/real_traj_demo.json (434 帧 30Hz 真值)
用法: /tmp/run_frenet.sh  (PYTHONPATH 指向带 torch 的 site-packages)
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from copy import deepcopy

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from lerobot.manifold.corridor_frenet import SIGMA_R, SIGMA_A, RATE_CAP_MM, F_GATE_N
from intact_frenet_data import build_dataset, TRAJ, TRAJS

REPORTS = os.path.join(ROOT, "reports")
DEV = os.environ.get("DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
torch.manual_seed(0)
np.random.seed(0)


# ── 模型 (INTACT-Frenet 骨架) ───────────────────────────────────────────────
class INTACTFrenet(nn.Module):
    def __init__(self, state_dim=6, action_dim=6, hidden=128, latent=64, obs_dim=14):
        super().__init__()
        self.encoder = nn.Sequential(nn.Linear(obs_dim, hidden), nn.GELU(),
                                     nn.Linear(hidden, hidden), nn.GELU())
        self.projector = nn.Sequential(nn.Linear(hidden, hidden), nn.GELU(),
                                       nn.Linear(hidden, latent))
        self.cond_embed = nn.Sequential(nn.Linear(state_dim, hidden), nn.GELU(),
                                        nn.Linear(hidden, hidden))
        self.act_embed = nn.Sequential(nn.Linear(action_dim, 16), nn.GELU(),
                                       nn.Linear(16, action_dim))
        self.predictor = nn.Sequential(nn.Linear(latent + action_dim + hidden, hidden), nn.GELU(),
                                       nn.Linear(hidden, hidden), nn.GELU(),
                                       nn.Linear(hidden, latent))
        self.frenet_head = nn.Sequential(nn.Linear(latent * 2 + hidden, hidden), nn.GELU(),
                                         nn.Linear(hidden, hidden), nn.GELU(),
                                         nn.Linear(hidden, action_dim))

    def encode(self, s):
        H = self.encoder(s)
        return H, self.projector(H)

    def forward(self, state_t, state_next, prev_act, cond, structured_mask=None):
        """state_t 为编码器输入 (obs: state+prev 摘要); cond 为 6d 干净状态."""
        H_t, Z_t = self.encode(state_t)
        with torch.no_grad():
            _, Z_next = self.encode(state_next)
        c = self.cond_embed(cond)
        Z_pred = self.predictor(torch.cat([Z_t, self.act_embed(prev_act), c], dim=-1))
        # 动作头同时看当前潜变量 (不许只信预测潜变量) 与一步预测
        delta = self.frenet_head(torch.cat([Z_t, Z_pred, c], dim=-1))
        if structured_mask is not None:                  # 结构化区: 抑制端到端动作
            delta = delta * (1.0 - structured_mask.float()).unsqueeze(-1)
        return {"H_t": H_t, "Z_t": Z_t, "Z_next": Z_next, "Z_pred": Z_pred, "delta": delta}


# ── SADL 正则 ──────────────────────────────────────────────────────────────
class SADL(nn.Module):
    def __init__(self, k0=8.0, kmax=16.0):
        super().__init__()
        self.k0, self.kmax = k0, kmax

    def demand(self, Z):                                 # 防坍缩: 方差→1 + 去相关
        z = Z - Z.mean(0, keepdim=True)
        std = z.std(0) + 1e-6
        cov = (z.T @ z) / max(1, Z.size(0) - 1)
        off = cov - torch.diag(torch.diag(cov))
        return ((std - 1.0) ** 2).mean() + 0.1 * (off ** 2).mean()

    def supply(self, H, Z):                              # 供给边界 (目标侧 sg)
        zn = Z.detach().norm(dim=-1)
        q = torch.sqrt(self.k0 * zn.clamp(min=1e-6))
        hn = H.norm(dim=-1)
        over = F.relu(hn - q)
        under = F.relu(0.2 * q - hn)
        return (over ** 2 + 0.1 * under ** 2).mean()


W = torch.tensor([1.0 / SIGMA_A ** 2, 1.0 / SIGMA_R ** 2, 1.0 / SIGMA_R ** 2,
                  1.0, 1.0, 1.0], dtype=torch.float32, device=DEV)


def frenet_loss(out, gt, struct=None, lam_jepa=1.0, lam_frenet=1.0, lam_safe=0.5,
                lam_latent=0.05, wn=None, sd=None):
    """gt/wn/sd 均为标准化空间 (sd=原始 per-axis std, 用于限幅项换算回 mm)."""
    loss_jepa = F.mse_loss(out["Z_pred"], out["Z_next"].detach())
    w = W if wn is None else wn
    loss_f = (w * (out["delta"] - gt) ** 2).mean()
    scale = torch.ones(3, device=gt.device) if sd is None else sd[:3]
    pos_mm = out["delta"][:, :3] * scale
    over = F.relu(pos_mm.norm(dim=-1) - RATE_CAP_MM) / (scale.mean() + 1e-9)
    loss_safe = (over ** 2).mean()
    if struct is not None:
        active = float((1.0 - struct).mean())
        loss_f = loss_f * active
        loss_safe = loss_safe * active
    lat_std = out["Z_t"].std(0).mean().detach()
    total = (lam_jepa * loss_jepa + lam_frenet * loss_f + lam_safe * loss_safe
             + lam_latent * max(0.0, 1.0 - float(lat_std)))
    return total, {"jepa": float(loss_jepa), "frenet": float(loss_f),
                   "safe": float(loss_safe), "lat_std": float(lat_std)}


def main():
    t0 = time.time()
    _dnpz = os.environ.get("FRENET_DATA_NPZ")
    if _dnpz and os.path.isfile(_dnpz):
        _z = np.load(_dnpz)
        D = {k: _z[k] for k in _z.files}
        if "n_frames" in D: D["n_frames"] = int(D["n_frames"])
        if "n_segs" in D: D["n_segs"] = int(D["n_segs"])
        if "dropped" in D: D["dropped"] = int(D["dropped"])
        if "L" in D: D["L"] = float(D["L"])
        print("[data] loaded FRENET_DATA_NPZ=%s" % _dnpz, flush=True)
    else:
        D = build_dataset(TRAJS)
    state = np.asarray(D["state"], float); prev = np.asarray(D["prev"], float)
    obs = np.asarray(D["obs"], float)
    tgt = np.asarray(D["tgt"], float); st = np.asarray(D["struct"], float)
    T = int(len(obs))
    print(f"[data] frames={D['n_frames']} segs={D['n_segs']} samples={T} "
          f"dropped={D['dropped']} L={float(D['L']):.1f}mm "
          f"structured={int(st.sum())} dev={DEV}", flush=True)
    blk = np.arange(T) // 25                     # 时间块切分 (防相邻帧泄漏)
    phase = int(os.environ.get("VA_PHASE", "0"))  # 5 折交叉验证: 轮换验块
    va_mask = ((blk + phase) % 5 == 0)
    tr = np.where(~va_mask)[0]; va = np.where(va_mask)[0]
    print(f"[split] train={len(tr)} val={len(va)} (block=25, fold={phase})", flush=True)

    # 标准化: 统计量只取训练折 (val 不参与), 缺 padding 的 std 兜底 1
    mu_o = obs[tr].mean(0); sd_o = obs[tr].std(0) + 1e-6
    obs = (obs - mu_o) / sd_o
    mu_s = state[tr].mean(0); sd_s = state[tr].std(0) + 1e-6
    state = (state - mu_s) / sd_s
    mu_g = tgt[tr].mean(0); sd_g = tgt[tr].std(0) + 1e-6
    tgt_n = (tgt - mu_g) / sd_g          # 训练用标准化目标
    prev = (prev - mu_g) / sd_g          # 上一拍增量同尺度
    WN = W * torch.tensor(sd_g, dtype=torch.float32, device=DEV) ** 2  # 度规权重换算到标准化空间
    SDG = torch.tensor(sd_g, dtype=torch.float32, device=DEV)

    st_t = torch.tensor(state, dtype=torch.float32, device=DEV)   # 6d 干净状态 (cond)
    ob_t = torch.tensor(obs, dtype=torch.float32, device=DEV)     # 14d 观测 (encoder)
    pv_t = torch.tensor(prev, dtype=torch.float32, device=DEV)
    gt_t = torch.tensor(tgt_n, dtype=torch.float32, device=DEV)
    raw_t = torch.tensor(tgt, dtype=torch.float32, device=DEV)   # 原始尺度 (报指标用)
    mk_t = torch.tensor(st, dtype=torch.float32, device=DEV)
    ob_next = torch.roll(ob_t, -1, dims=0)

    model = INTACTFrenet().to(DEV)
    ema = deepcopy(model).to(DEV)
    for p in ema.parameters():
        p.requires_grad_(False)
    sadl = SADL().to(DEV)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-3, weight_decay=1e-4)
    EPOCHS = int(os.environ.get("EPOCHS", "400"))
    BS = 32

    def pack(idx):
        return dict(st=ob_t[idx], nx=ob_next[idx], pv=pv_t[idx], cd=st_t[idx],
                    gt=gt_t[idx], mk=mk_t[idx])

    tr_t = torch.tensor(tr, device=DEV); va_t = torch.tensor(va, device=DEV)

    for ep in range(1, EPOCHS + 1):
        perm = tr_t[torch.randperm(len(tr_t))]
        tot = 0.0; nb = 0
        for i in range(0, len(perm), BS):
            b = pack(perm[i:i + BS])
            out = model(b["st"], b["nx"], b["pv"], b["cd"], b["mk"])
            loss, info = frenet_loss(out, b["gt"], b["mk"], wn=WN, sd=SDG)
            loss = loss + 0.1 * (sadl.supply(out["H_t"], out["Z_t"])
                                 + sadl.demand(out["Z_t"]))
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            opt.step()
            with torch.no_grad():                        # EMA
                for pe, pm in zip(ema.parameters(), model.parameters()):
                    pe.mul_(0.995).add_(pm.detach(), alpha=0.005)
            tot += float(loss); nb += 1
        if ep == 1 or ep % 25 == 0 or ep == EPOCHS:
            model.eval()
            with torch.no_grad():
                b = pack(va_t)
                out = model(b["st"], b["nx"], b["pv"], b["cd"], b["mk"])
                vl, _ = frenet_loss(out, b["gt"], b["mk"], wn=WN, sd=SDG)
                err = (out["delta"][:, :3] - b["gt"][:, :3]).abs() * SDG[:3]   # 换回 mm
                cos = F.cosine_similarity(out["delta"][:, 1:3] + 1e-6,
                                          b["gt"][:, 1:3] + 1e-6, dim=-1)
                dacc = float((cos > 0).float().mean())
            model.train()
            print(f"[ep {ep:3d}] tr={tot/max(1,nb):.4f} val={float(vl):.4f} "
                  f"axial_mae={float(err[:, 0].mean()):.2f}mm "
                  f"radial_mae={float(err[:, 1:].mean()):.2f}mm "
                  f"dir={dacc:.2f} sadlD={float(sadl.demand(out['Z_t'])):.2f}",
                  flush=True)

    # ── 评估: 模型 vs 平凡基线 (同 split) ──
    model.eval()
    with torch.no_grad():
        b = pack(va_t)
        out = model(b["st"], b["nx"], b["pv"], b["cd"], b["mk"])
        # 反标准化回 mm / rad 再报指标
        un = lambda t: t * torch.tensor(sd_g, dtype=torch.float32, device=DEV) + torch.tensor(mu_g, dtype=torch.float32, device=DEV)
        pred = un(out["delta"]); gt = raw_t[va_t]

        def rep(name, p):
            e = (p - gt).abs()
            return {"name": name,
                    "axial_mm": round(float(e[:, 0].mean()), 3),
                    "radial_mm": round(float(e[:, 1:3].mean()), 3),
                    "rot_deg": round(math.degrees(float(e[:, 3:].mean())), 2)}

        res = [rep("intact_frenet", pred), rep("zero", torch.zeros_like(gt)),
               rep("mean", raw_t[tr_t].mean(0, keepdim=True).expand_as(gt)),
               rep("last_prev", pv_t[va_t] * SDG + torch.tensor(mu_g, dtype=torch.float32, device=DEV))]
        cos = F.cosine_similarity(pred[:, 1:3] + 1e-6, gt[:, 1:3] + 1e-6, dim=-1)
        dir_acc = float((cos > 0).float().mean())
        lat_std = float(out["Z_t"].std(0).mean())
    print("[eval]", json.dumps(res, ensure_ascii=False), flush=True)
    print(f"[eval] 径向纠偏方向一致率={dir_acc:.3f} latent_std={lat_std:.3f}", flush=True)

    os.makedirs(REPORTS, exist_ok=True)
    rp = os.path.join(REPORTS, "intact_frenet_%s_f%d.json" % (time.strftime("%Y%m%d_%H%M%S"), phase))
    json.dump({"model": "intact_frenet", "data": TRAJS, "n_samples": T,
               "train": len(tr), "val": len(va), "epochs": EPOCHS, "dev": DEV,
               "metrics": res, "dir_consistency": dir_acc, "latent_std": lat_std,
               "rate_cap_mm": RATE_CAP_MM, "sigma_r": SIGMA_R, "sigma_a": SIGMA_A,
               "fold": phase, "elapsed_s": round(time.time() - t0, 1)},
              open(rp, "w"), indent=2, ensure_ascii=False)
    ck = os.path.join(REPORTS, "intact_frenet.pt")
    torch.save(model.state_dict(), ck)
    print(f"[save] {rp} | {ck} elapsed={time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()

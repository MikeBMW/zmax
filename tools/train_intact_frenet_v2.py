#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""INTACT-Frenet v2 (Bishop 6Δ) — residual + balanced loss + numpy export.

Changes vs v1:
  · residual prediction: delta = prev + head_res (head final layer zero-init -> starts at last_prev baseline)
  · balanced per-axis loss weights (metric scale): axial 1.0, normal 0.5+0.5, rot weight small
  · rotation output anchored to damped prev (rot_keep) — per-beat rotation target is noisy; zero/prev baseline wins
  · writes reports/intact_frenet.pt AND reports/intact_frenet_np.npz from the SAME training stats
    (v1 exporter recomputed stats from base data only -> live normalization mismatch)
Usage:
  DEVICE=musa EPOCHS=120 VA_PHASE=0 FRENET_DATA_NPZ=... python -u tools/train_intact_frenet_v2.py
  FRENET_FULL=1 ...  -> train on all samples and write production ckpt+npz
"""
from __future__ import annotations
import json, math, os, sys, time
from copy import deepcopy
import numpy as np
import torch, torch.nn as nn, torch.nn.functional as F

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "tools"))
from intact_frenet_data import build_dataset, TRAJS

REPORTS = os.path.join(ROOT, "reports")
DEV = os.environ.get("DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
torch.manual_seed(int(os.environ.get("FRENET_SEED", "0")))
np.random.seed(int(os.environ.get("FRENET_SEED", "0")))
ROT_KEEP = float(os.environ.get("FRENET_ROT_KEEP", "0.25"))
ROT_RES = float(os.environ.get("FRENET_ROT_RES", "0.0"))
RESIDUAL = os.environ.get("FRENET_RESIDUAL", "1").strip() not in ("0", "false", "no")
OBS_DIM = 14

class INTACTFrenetV2(nn.Module):
    def __init__(self, state_dim=6, action_dim=6, hidden=192, latent=96, obs_dim=OBS_DIM):
        super().__init__()
        self.encoder = nn.Sequential(nn.Linear(obs_dim, hidden), nn.GELU(), nn.Linear(hidden, hidden), nn.GELU())
        self.projector = nn.Sequential(nn.Linear(hidden, hidden), nn.GELU(), nn.Linear(hidden, latent))
        self.cond_embed = nn.Sequential(nn.Linear(state_dim, hidden), nn.GELU(), nn.Linear(hidden, hidden))
        self.act_embed = nn.Sequential(nn.Linear(action_dim, 32), nn.GELU(), nn.Linear(32, action_dim))
        self.predictor = nn.Sequential(nn.Linear(latent + action_dim + hidden, hidden), nn.GELU(),
                                       nn.Linear(hidden, hidden), nn.GELU(), nn.Linear(hidden, latent))
        self.frenet_head = nn.Sequential(nn.Linear(latent * 2 + hidden, hidden), nn.GELU(),
                                         nn.Linear(hidden, hidden), nn.GELU(), nn.Linear(hidden, action_dim))
        nn.init.zeros_(self.frenet_head[-1].weight)
        nn.init.zeros_(self.frenet_head[-1].bias)

    def forward(self, state_t, state_next, prev_act, cond, structured_mask=None):
        H_t = self.encoder(state_t)
        Z_t = self.projector(H_t)
        with torch.no_grad():
            H_n = self.encoder(state_next); Z_next = self.projector(H_n)
        c = self.cond_embed(cond)
        Z_pred = self.predictor(torch.cat([Z_t, self.act_embed(prev_act), c], dim=-1))
        res = self.frenet_head(torch.cat([Z_t, Z_pred, c], dim=-1))
        delta = (prev_act + res) if RESIDUAL else res
        if ROT_KEEP != 1.0 or ROT_RES != 1.0:
            delta = torch.cat([delta[:, :3], ROT_KEEP * prev_act[:, 3:] + ROT_RES * res[:, 3:]], dim=-1)
        if structured_mask is not None:
            delta = delta * (1.0 - structured_mask.float()).unsqueeze(-1)
        return {"H_t": H_t, "Z_t": Z_t, "Z_next": Z_next, "Z_pred": Z_pred, "delta": delta, "res": res}

def main():
    t0 = time.time()
    dnpz = os.environ.get("FRENET_DATA_NPZ")
    if dnpz and os.path.isfile(dnpz):
        z = np.load(dnpz)
        D = {k: z[k] for k in z.files}
        for k in ("n_frames", "n_segs", "dropped"):
            if k in D: D[k] = int(D[k])
        if "L" in D: D["L"] = float(D["L"])
        print("[data] loaded", dnpz, flush=True)
    else:
        D = build_dataset(TRAJS)
    state = np.asarray(D["state"], float); prev = np.asarray(D["prev"], float)
    obs = np.asarray(D["obs"], float); tgt = np.asarray(D["tgt"], float); st = np.asarray(D["struct"], float)
    T = len(obs)
    full = os.environ.get("FRENET_FULL", "0").strip() in ("1", "true", "yes")
    if full:
        tr = np.arange(T); va = np.arange(T)
    else:
        blk = np.arange(T) // 25
        phase = int(os.environ.get("VA_PHASE", "0"))
        va = np.where((blk + phase) % 5 == 0)[0]; tr = np.where((blk + phase) % 5 != 0)[0]
    mu_o, sd_o = obs[tr].mean(0), obs[tr].std(0) + 1e-6
    obs_n = (obs - mu_o) / sd_o
    mu_s, sd_s = state[tr].mean(0), state[tr].std(0) + 1e-6
    state_n = (state - mu_s) / sd_s
    mu_g, sd_g = tgt[tr].mean(0), tgt[tr].std(0) + 1e-6
    tgt_n = (tgt - mu_g) / sd_g
    prev_n = (prev - mu_g) / sd_g
    # balanced weights in standardized space (metric scale: axial 1, each normal 0.5, rot 0.1)
    W = torch.tensor([1.0, 0.5, 0.5, 0.1, 0.1, 0.1], dtype=torch.float32, device=DEV)
    WN = W * torch.tensor(sd_g, dtype=torch.float32, device=DEV) ** 2
    SDG = torch.tensor(sd_g, dtype=torch.float32, device=DEV)
    MUG = torch.tensor(mu_g, dtype=torch.float32, device=DEV)

    def tt(a): return torch.tensor(a, dtype=torch.float32, device=DEV)
    ob_t, st_t, pv_t, gt_t, mk_t, raw_t = tt(obs_n), tt(state_n), tt(prev_n), tt(tgt_n), tt(st), tt(tgt)
    if os.environ.get("FRENET_NO_STRUCT", "1").strip() in ("1", "true", "yes"):
        mk_t = torch.zeros_like(mk_t)
    nx_t = torch.roll(ob_t, -1, dims=0)
    model = INTACTFrenetV2().to(DEV)
    opt = torch.optim.AdamW(model.parameters(), lr=float(os.environ.get("FRENET_LR", "2e-3")), weight_decay=1e-4)
    EPOCHS = int(os.environ.get("EPOCHS", "120"))
    BS = int(os.environ.get("FRENET_BS", "64"))
    tr_t = torch.tensor(tr, device=DEV); va_t = torch.tensor(va, device=DEV)
    print(f"[data] frames={D.get('n_frames',T)} segs={D.get('n_segs','?')} samples={T} "
          f"train={len(tr)} val={len(va)} dev={DEV} full={full}", flush=True)

    def pack(idx):
        return ob_t[idx], nx_t[idx], pv_t[idx], st_t[idx], gt_t[idx], mk_t[idx]

    for ep in range(1, EPOCHS + 1):
        model.train(); perm = tr_t[torch.randperm(len(tr_t))]
        tot = 0.0; nb = 0
        for i in range(0, len(perm), BS):
            ix = perm[i:i + BS]
            ob, nx, pv, cd, gt, mk = pack(ix)
            out = model(ob, nx, pv, cd, mk)
            lj = F.mse_loss(out["Z_pred"], out["Z_next"].detach())
            lf = (WN * (out["delta"] - gt) ** 2).mean() * float((1.0 - mk).mean())
            loss = lj + lf
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0); opt.step()
            tot += float(loss); nb += 1
        if ep == 1 or ep % 25 == 0 or ep == EPOCHS:
            model.eval()
            with torch.no_grad():
                ob, nx, pv, cd, gt, mk = pack(va_t)
                out = model(ob, nx, pv, cd, mk)
                vl = float(((WN * (out["delta"] - gt) ** 2).mean()) * float((1.0 - mk).mean()))
            model.train()
            print(f"[ep {ep:3d}] tr={tot/max(1,nb):.4f} val={vl:.4f} t={time.time()-t0:.1f}s", flush=True)

    model.eval()
    with torch.no_grad():
        if not full:
            ob, nx, pv, cd, gt, mk = pack(va_t)
            out = model(ob, nx, pv, cd, mk)
            un = lambda t: t * SDG + MUG
            pred = un(out["delta"]); gt_raw = raw_t[va_t]
            def rep(name, p):
                e = (p - gt_raw).abs()
                return {"name": name,
                        "axial_mm": round(float(e[:, 0].mean()), 3),
                        "radial_mm": round(float(e[:, 1:3].mean()), 3),
                        "rot_deg": round(math.degrees(float(e[:, 3:].mean())), 2),
                        "v_T_mm_s": round(float(e[:, 0].mean()) / 0.08, 1),
                        "v_N_mm_s": round(float(e[:, 1:3].mean()) / 0.08, 1)}
            res = [rep("intact_frenet", pred), rep("zero", torch.zeros_like(gt_raw)),
                   rep("mean", raw_t[tr_t].mean(0, keepdim=True).expand_as(gt_raw)),
                   rep("last_prev", un(pv_t[va_t]))]
            print("[eval]", json.dumps(res, ensure_ascii=False), flush=True)
            cos = F.cosine_similarity(pred[:, 1:3] + 1e-6, gt_raw[:, 1:3] + 1e-6, dim=-1)
            dir_acc = float((cos > 0).float().mean())
            tag = "f%d" % int(os.environ.get("VA_PHASE", "0"))
        else:
            res = []; dir_acc = None; tag = "full"
    ts = time.strftime("%Y%m%d_%H%M%S")
    os.makedirs(REPORTS, exist_ok=True)
    rp = os.path.join(REPORTS, "intact_frenet_v2_%s_%s.json" % (ts, tag))
    json.dump({"model": "intact_frenet_v2", "data": dnpz, "n_samples": T, "train": len(tr),
               "val": len(va), "epochs": EPOCHS, "dev": DEV, "metrics": res,
               "dir_consistency": dir_acc, "fold": tag, "full": full,
               "residual": RESIDUAL, "rot_keep": ROT_KEEP, "rot_res": ROT_RES,
               "elapsed_s": round(time.time() - t0, 1)}, open(rp, "w"), indent=2, ensure_ascii=False)
    if full:
        ck = os.path.join(REPORTS, "intact_frenet.pt")
        sd = {k: v.detach().cpu() for k, v in model.state_dict().items()}
        tmp_ck = ck + ".tmp"
        torch.save(sd, tmp_ck); os.replace(tmp_ck, ck)
        out = {}
        for k, v in sd.items():
            out[k.replace(".", "__")] = v.numpy().astype(np.float32)
        out["mu_o"] = mu_o.astype(np.float64); out["sd_o"] = sd_o.astype(np.float64)
        out["mu_s"] = mu_s.astype(np.float64); out["sd_s"] = sd_s.astype(np.float64)
        out["mu_g"] = mu_g.astype(np.float64); out["sd_g"] = sd_g.astype(np.float64)
        out["dt_train"] = np.array([float(os.environ.get("FRENET_DT_TRAIN", "0.08"))], np.float64)
        out["residual"] = np.array([1 if RESIDUAL else 0], np.float64)
        out["rot_keep"] = np.array([ROT_KEEP], np.float64)
        out["rot_res"] = np.array([ROT_RES], np.float64)
        npz = os.path.join(REPORTS, "intact_frenet_np.npz")
        tmp_npz = npz + ".tmp.npz"
        np.savez(tmp_npz, **out); os.replace(tmp_npz, npz)
        print(f"[save] {rp} | {ck} | {npz} elapsed={time.time()-t0:.1f}s", flush=True)
    else:
        ck = os.path.join(ROOT, "zmax_data", "frenet_self", "v2_%s_%s.pt" % (ts, tag))
        os.makedirs(os.path.dirname(ck), exist_ok=True)
        torch.save(model.state_dict(), ck)
        print(f"[save] {rp} | {ck} elapsed={time.time()-t0:.1f}s", flush=True)

if __name__ == "__main__":
    main()

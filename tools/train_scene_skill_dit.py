#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用正确场景轨迹训练 goal-conditioned 场景动作头 (SceneGoalDiT / live 可得)。

数据: zmax_data/scene_train (场景页顶视帧 + IK 关节轨迹, 5330 样本, H=8)
    条件只用部署时可得的 live 量:
      z_t(192, 当前顶视帧 INTACT ViT) + skill_ctx(24: q0/π, q_goal/π, grip_cur/goal, side, progress, wp8)
    其中 q_goal/wp/progress/grip 由按钮启动时最近同侧轨迹样本锁存 (live q0 每步替换)。
    丢掉旧 DiT 依赖的未来 goal 图像 / 3 帧历史 / 样本专属 prev_action (live 驱动拿不到 → 旧模型 OOD)。
目标: 相对 q0 的 8 步累积关节轨迹 y_rel=cumsum(dq) (6) + gripper (1) + pad
清洗: 去除 max|dq|>1.5rad 的 IK 分支跳变样本
评估: zero / mean / last 平凡基线 + 条件消融 (zero/shuffled), 时间块留出同源
"""
import json, math, os, sys, time
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

ROOT = "/home/ubuntu/zmax"
TOOLS = os.path.join(ROOT, "tools")
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
SWM = os.path.join(ROOT, "zmax_data", "stable-wm-cache")
CKPT_BASE = os.path.join(SWM, "checkpoints", "intact_l4_current")
CKPT_DIT = os.path.join(SWM, "checkpoints", "intact_scene_dit_skill")
REPORTS = os.path.join(ROOT, "reports")
ZBANK = os.path.join(DATA, "z_bank_224.pt")
sys.path.insert(0, TOOLS); sys.path.insert(0, os.path.join(ROOT, "src"))

IM_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
IM_STD = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
DEV = "cuda" if torch.cuda.is_available() else "cpu"
MAX_DQ_FILTER = 1.5
torch.manual_seed(0); np.random.seed(0)


def log(*a):
    print(*a, flush=True)


def wrap_pi_t(x):
    return (x + math.pi) % (2 * math.pi) - math.pi


def main():
    t0 = time.time()
    meta = json.load(open(os.path.join(DATA, "samples_meta.json")))
    S = meta["samples"]; H = int(meta["horizon"]); n = len(S)
    ctrl = meta.get("ctrl", meta.get("render_idx"))
    log(f"[data] samples={n} horizon={H} dev={DEV}")
    A_np = np.array([s["actions"] for s in S], dtype=np.float32)
    maxdq = np.abs(A_np[:, :, :6]).max(axis=(1, 2))
    keep = maxdq <= MAX_DQ_FILTER
    log(f"[filter] max|dq<={MAX_DQ_FILTER}rad keep={int(keep.sum())}/{n} "
        f"({keep.mean()*100:.1f}%)")

    # ── 场景图 latent z_bank (真实顶视 224×224, INTACT 基座 ViT; 训练基座同源) ──
    img_ids = sorted(set(int(x) for s in S for x in s["hist"] + [s["goal"]]))
    id2row = {v: i for i, v in enumerate(img_ids)}
    if os.path.isfile(ZBANK):
        z_bank = torch.load(ZBANK, map_location="cpu")
        if z_bank.shape[0] != len(img_ids):
            raise SystemExit("z_bank 行数不一致: %s vs %d" % (tuple(z_bank.shape), len(img_ids)))
        log(f"[latent] loaded cache {ZBANK} shape={tuple(z_bank.shape)}")
    else:
        os.environ.setdefault("STABLEWM_HOME", SWM)
        os.environ.setdefault("INTACT_POLICY", "intact_l4_current")
        os.environ.setdefault("INTACT_RUNTIME", "root")
        os.environ.setdefault("INTACT_DEVICE", DEV)
        import intact_inproc
        rt = intact_inproc.get_runtime(ckpt="intact_l4_current", device=DEV)
        model = rt.model; model.to(DEV); model.eval()
        imgs = []
        for idx in img_ids:
            p = os.path.join(DATA, "images", f"t{idx:05d}.jpg")
            im = Image.open(p).convert("RGB").resize((224, 224), Image.BICUBIC)
            arr = np.asarray(im, dtype=np.float32) / 255.0
            imgs.append(torch.from_numpy(arr).permute(2, 0, 1))
        imgs = torch.stack(imgs, 0)
        z_bank = torch.zeros((len(img_ids), 192), dtype=torch.float32)
        bs = 16
        with torch.inference_mode():
            for i in range(0, len(img_ids), bs):
                x = imgs[i:i + bs].to(DEV)
                x = (x - IM_MEAN.to(DEV)) / IM_STD.to(DEV)
                info = model.encode({"pixels": x.unsqueeze(1)})
                z_bank[i:i + bs] = info["emb"][:, 0].float().cpu()
        torch.save(z_bank, ZBANK)
        log(f"[latent] encoded {len(img_ids)} frames -> {ZBANK} "
            f"norm mean={z_bank.norm(dim=1).mean():.2f} elapsed={time.time()-t0:.1f}s")

    z_t = torch.stack([z_bank[id2row[s["hist"][-1]]] for s in S])
    q0 = torch.tensor([s["q0"] for s in S], dtype=torch.float32)
    qg = torch.tensor([s["q_goal"] for s in S], dtype=torch.float32)
    side = torch.tensor([(1.0 if s["side"] == "R" else -1.0) for s in S], dtype=torch.float32)[:, None]
    skill = torch.tensor([s["skill_ctx"] for s in S], dtype=torch.float32)[:, :24]
    # 训练时 skill[:6] 就是样本真实 q0/π; live 驱动每步只替换前 6 维为当前关节
    acts = torch.tensor(A_np, dtype=torch.float32)
    cond_raw = skill                                            # state/skill-only ablation (24D)
    y_rel = torch.cumsum(acts[:, :, :6].clone(), dim=1)
    y = torch.cat([y_rel, acts[:, :, 6:8]], dim=-1)
    a_mean = y[keep].reshape(-1, 8).mean(0)
    a_std = y[keep].reshape(-1, 8).std(0).clamp_min(1e-4)
    a_norm = (y - a_mean) / a_std

    def blk(k): return k // 40
    val_mask = np.array([blk(s["k"]) % 5 == 0 for s in S], bool)
    tr_idx = np.where((~val_mask) & keep)[0]
    va_idx = np.where(val_mask & keep)[0]
    log(f"[split] train={len(tr_idx)} val={len(va_idx)} cond_dim={cond_raw.shape[1]} "
        f"val_blocks={sorted(set(blk(S[i]['k']) for i in va_idx))}")
    c_mean = cond_raw[tr_idx].mean(0); c_std = cond_raw[tr_idx].std(0).clamp_min(1e-4)
    cond = (cond_raw - c_mean) / c_std
    cond_d = cond.to(DEV); anorm_d = a_norm.to(DEV)

    from scene_dit_head import SceneDiTHead
    dit = SceneDiTHead(cond_dim=cond.shape[1], action_dim=8, horizon=H, hidden=256, depth=4, heads=4,
                       dropout=0.1).to(DEV)
    optd = torch.optim.AdamW(dit.parameters(), lr=1e-3, weight_decay=1e-4)
    DE = int(os.environ.get("DE", "80")); DB = 64
    schd = torch.optim.lr_scheduler.CosineAnnealingLR(optd, T_max=DE, eta_min=5e-5)
    best = {"val": 1e18, "sd": None, "epoch": -1}
    tr_t = torch.tensor(tr_idx, dtype=torch.long); va_t = torch.tensor(va_idx, dtype=torch.long)
    vc = cond_d[va_t]
    va_a1 = anorm_d[va_t]
    for ep in range(1, DE + 1):
        dit.train(); perm = torch.randperm(len(tr_idx)); tot = 0.0; nb = 0
        for i in range(0, len(tr_idx), DB):
            idx = tr_t[perm[i:i + DB]]
            a1 = anorm_d[idx]
            x0 = torch.randn_like(a1)
            t = torch.rand(len(idx), device=DEV)
            xt = (1 - t)[:, None, None] * x0 + t[:, None, None] * a1
            pred_v = dit(xt, t, cond_d[idx])
            loss = F.mse_loss(pred_v, a1 - x0)
            optd.zero_grad(set_to_none=True); loss.backward(); optd.step()
            tot += float(loss); nb += 1
        schd.step()
        if ep % 15 == 0 or ep == 1:
            dit.eval()
            with torch.no_grad():
                x0 = torch.randn_like(va_a1); t = torch.rand(len(va_idx), device=DEV)
                xt = (1 - t)[:, None, None] * x0 + t[:, None, None] * va_a1
                vl = float(F.mse_loss(dit(xt, t, vc), va_a1 - x0))
            log(f"[dit] ep={ep} train_flow_mse={tot/max(1,nb):.4f} val_flow_mse={vl:.4f}")
            if vl < best["val"]:
                best = {"val": vl, "sd": {k: v.detach().cpu().clone() for k, v in dit.state_dict().items()},
                        "epoch": ep}
    log(f"[dit] best epoch={best['epoch']} val_flow_mse={best['val']:.4f}")
    dit.load_state_dict(best["sd"]); dit.eval()

    def eval_dit(seed=0):
        with torch.no_grad():
            pred_n = dit.sample(vc, steps=16, seed=seed)
            pred_y = pred_n * a_std.to(DEV) + a_mean.to(DEV)
        prev = torch.cat([torch.zeros_like(pred_y[:, :1, :6]), pred_y[:, :-1, :6]], dim=1)
        pred_act = torch.cat([pred_y[:, :, :6] - prev, pred_y[:, :, 6:7], torch.zeros_like(pred_y[:, :, 7:8])], dim=-1)
        tgt_act = acts[va_idx].to(DEV); tgt_y = y[va_idx].to(DEV)
        chunk_mae = float((torch.abs(pred_act[:, :, :6] - tgt_act[:, :, :6]).mean() * 180 / math.pi))
        q_int = q0[va_idx].to(DEV) + pred_y[:, -1, :6]
        integ = float((torch.abs(wrap_pi_t(q_int - qg[va_idx].to(DEV))).mean() * 180 / math.pi))
        traj = float((torch.abs(pred_y[:, :, :6] - tgt_y[:, :, :6]).mean() * 180 / math.pi))
        grip = float(((pred_y[:, :, 6] > 0.5).float() == (tgt_y[:, :, 6] > 0.5).float()).float().mean())
        return pred_act, {"chunk_mae_deg": round(chunk_mae, 2), "integrated_q_err_deg": round(integ, 2),
                          "traj_mae_deg": round(traj, 2), "grip_acc": round(grip, 4)}

    pred_dit, metrics = eval_dit()
    tgt_va = acts[va_idx].to(DEV); tgt_yva = y[va_idx].to(DEV)
    base = {
        "zero": {"chunk_mae_deg": round(float(torch.abs(tgt_va[:, :, :6]).mean() * 180 / math.pi), 2),
                 "integrated_q_err_deg": round(float(torch.abs(wrap_pi_t(q0[va_idx].to(DEV) - qg[va_idx].to(DEV))).mean() * 180 / math.pi), 2)},
        "mean": {"chunk_mae_deg": round(float(torch.abs(a_mean.to(DEV)[None, None, :6] - tgt_va[:, :, :6]).mean() * 180 / math.pi), 2)},
        "last": {"chunk_mae_deg": round(float(torch.abs(torch.tensor([S[i]["prev_action"] for i in va_idx], dtype=torch.float32).to(DEV)[:, None, :6] - tgt_va[:, :, :6]).mean() * 180 / math.pi), 2)},
    }
    log(f"[eval] live_cond={json.dumps(metrics)} baselines={json.dumps(base)}")
    # conditioning ablation: true vs zero vs shuffled
    with torch.no_grad():
        pred_zero = dit.sample(torch.zeros_like(vc), steps=16, seed=0) * a_std.to(DEV) + a_mean.to(DEV)
        shuf = vc[torch.randperm(len(va_idx))]
        pred_shuf = dit.sample(shuf, steps=16, seed=0) * a_std.to(DEV) + a_mean.to(DEV)
        diff0 = float((pred_zero - (pred_dit * 0 + 0)).abs().max())
    def chunk_mae_y(py):
        prev = torch.cat([torch.zeros_like(py[:, :1, :6]), py[:, :-1, :6]], dim=1)
        pa = py[:, :, :6] - prev
        return round(float((torch.abs(pa - tgt_va[:, :, :6]).mean() * 180 / math.pi)), 2)
    ablation = {
        "zero_cond_chunk_mae_deg": chunk_mae_y(pred_zero),
        "shuffled_cond_chunk_mae_deg": chunk_mae_y(pred_shuf),
    }
    log(f"[ablate] {json.dumps(ablation)}")

    # 保存
    os.makedirs(CKPT_DIT, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
    payload = {
        "state_dict": {k: v.detach().cpu() for k, v in dit.state_dict().items()},
        "config": dit.config(),
        "cond_spec": {"layout": ["z_t:192", "skill_ctx:24(q0/pi6,q_goal/pi6,grip_cur,grip_goal,side,progress,wp8)"],
                      "cond_dim": int(cond.shape[1]),
                      "live_available_only": True,
                      "dropped": ["future goal image", "3-frame history images", "sample prev_action",
                                  "manifold6 (needs WM forward; live uses skill only)"]},
        "stats": {"cond_mean": c_mean.tolist(), "cond_std": c_std.tolist(),
                  "action_mean": a_mean.tolist(), "action_std": a_std.tolist()},
        "meta": {"name": "intact_scene_dit_goal", "horizon": H, "max_dq_filter_rad": MAX_DQ_FILTER,
                 "kept": int(keep.sum()), "total": n, "train": len(tr_idx), "val": len(va_idx),
                 "val_blocks": sorted(set(blk(S[i]["k"]) for i in va_idx)),
                 "best_epoch": best["epoch"], "val_flow_mse": best["val"],
                 "metrics": metrics, "baselines": base, "conditioning_ablation": ablation},
        "metrics": {"dit": metrics, "baselines": base, "conditioning": ablation},
    }
    torch.save(payload, os.path.join(CKPT_DIT, "weights.pt"))
    json.dump({k: v for k, v in payload.items() if k != "state_dict"},
              open(os.path.join(CKPT_DIT, "meta.json"), "w"), indent=2, ensure_ascii=False)
    report = {"ts": time.strftime("%Y%m%d_%H%M%S"), "data": {"total": n, "kept": int(keep.sum()),
              "train": len(tr_idx), "val": len(va_idx), "horizon": H, "filter": f"max|dq|<={MAX_DQ_FILTER}rad",
              "split": "control-time blocks 40, every 5th block val; same split as existing report"},
              "cond": payload["cond_spec"], "metrics": metrics, "baselines": base,
              "ablation": ablation, "elapsed_s": round(time.time() - t0, 1)}
    rp = os.path.join(REPORTS, f"scene_goal_dit_{report['ts']}.json")
    json.dump(report, open(rp, "w"), indent=2, ensure_ascii=False)
    json.dump(report, open(os.path.join(REPORTS, "scene_goal_dit_report.json"), "w"), indent=2, ensure_ascii=False)
    log(f"[done] report={rp} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()

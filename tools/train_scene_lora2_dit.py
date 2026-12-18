#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""训练真正的 LoRA2 (INTACT intent_actor/action_encoder) + 条件注入 DiT action head.
数据: /space/tray/scene 场景页顶视相机帧 (893 帧) + 左右臂 IK 轨迹 (1764 样本, H=8 动作块)。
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
CKPT_LORA = os.path.join(SWM, "checkpoints", "intact_scene_lora2")
CKPT_ADAPTER = os.path.join(SWM, "checkpoints", "intact_scene_lora2_adapter")
CKPT_DIT = os.path.join(SWM, "checkpoints", "intact_scene_dit")
REPORTS = os.path.join(ROOT, "reports")
sys.path.insert(0, TOOLS); sys.path.insert(0, os.path.join(ROOT, "src"))

IMAGENET_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
IMAGENET_STD = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
DEV = "cuda" if torch.cuda.is_available() else "cpu"
torch.manual_seed(0); np.random.seed(0)


def log(*a):
    print(*a, flush=True)


def wrap_pi_t(x):
    return (x + math.pi) % (2 * math.pi) - math.pi


def main():
    t0 = time.time()
    meta = json.load(open(os.path.join(DATA, "samples_meta.json")))
    samples = meta["samples"]; H = int(meta["horizon"])
    n = len(samples)
    log(f"[data] samples={n} horizon={H} dev={DEV}")
    # split by control-time blocks (no adjacent-time leak): block=40 control steps, every 5th block -> val
    def blk(k): return k // 40
    val_mask = np.array([blk(s["k"]) % 5 == 0 for s in samples], bool)
    tr_idx = np.where(~val_mask)[0]; va_idx = np.where(val_mask)[0]
    log(f"[split] train={len(tr_idx)} val={len(va_idx)} blocks val="
        f"{sorted(set(blk(samples[i]['k']) for i in va_idx))}")
    if len(va_idx) < 10:
        raise SystemExit("val 太少")
    # ── 载入 INTACT 基座 ──
    os.environ.setdefault("STABLEWM_HOME", SWM)
    os.environ.setdefault("INTACT_POLICY", "intact_l4_current")
    os.environ.setdefault("INTACT_RUNTIME", "root")
    os.environ.setdefault("INTACT_DEVICE", DEV)
    import intact_inproc
    rt = intact_inproc.get_runtime(ckpt="intact_l4_current", device=DEV)
    model = rt.model
    model.to(DEV); model.eval()
    base_keys = list(model.state_dict().keys())
    n_base = len(base_keys)
    log(f"[base] loaded={rt.trained} keys={n_base} dtype={next(model.parameters()).dtype}")

    # ── 图像编码 (冻结基座 ViT+projector, 真实场景顶视图) ──
    ctrl = meta.get("ctrl", meta.get("render_idx"))
    img_ids = sorted(set(int(x) for s in samples for x in s["hist"] + [s["goal"]]))
    id2row = {v: i for i, v in enumerate(img_ids)}
    imgs = []
    for idx in img_ids:
        p = os.path.join(DATA, "images", f"t{idx:05d}.jpg")
        im = Image.open(p).convert("RGB").resize((224, 224), Image.BICUBIC)
        arr = np.asarray(im, dtype=np.float32) / 255.0
        imgs.append(torch.from_numpy(arr).permute(2, 0, 1))
    imgs = torch.stack(imgs, 0)  # [N,3,224,224] 0-1
    z_bank = torch.zeros((len(img_ids), 192), dtype=torch.float32)
    bs = 8
    with torch.inference_mode():
        for i in range(0, len(img_ids), bs):
            x = imgs[i:i + bs].to(DEV)
            x = (x - IMAGENET_MEAN.to(DEV)) / IMAGENET_STD.to(DEV)
            info = model.encode({"pixels": x.unsqueeze(1)})  # [B,1,3,224,224]
            z_bank[i:i + bs] = info["emb"][:, 0].float().cpu()
    log(f"[latent] encoded {len(img_ids)} scene frames, norm mean={z_bank.norm(dim=1).mean():.2f} std={z_bank.norm(dim=1).std():.2f}")

    # ── 组装张量 ──
    z_t = torch.stack([z_bank[id2row[s["hist"][-1]]] for s in samples])
    z_p1 = torch.stack([z_bank[id2row[s["hist"][-2]]] for s in samples])
    z_p2 = torch.stack([z_bank[id2row[s["hist"][0]]] for s in samples])
    z_g = torch.stack([z_bank[id2row[s["goal"]]] for s in samples])
    delta = z_g - z_t
    prev_a = torch.tensor([s["prev_action"] for s in samples], dtype=torch.float32)
    skill = torch.tensor([s["skill_ctx"] for s in samples], dtype=torch.float32)
    acts = torch.tensor([s["actions"] for s in samples], dtype=torch.float32)  # [N,H,8]
    q0 = torch.tensor([s["q0"] for s in samples], dtype=torch.float32)
    qg = torch.tensor([s["q_goal"] for s in samples], dtype=torch.float32)
    # manifold6 (v5 真权重, 来自 z7=z192·W+b; 输入 action4=prev_a[:4])
    fm = json.load(open(os.path.join(ROOT, "models", "intact_fiber_map.json")))
    w7 = torch.tensor(fm["z7_morph"]["w"], dtype=torch.float32)  # [7,192]
    b7 = torch.tensor(fm["z7_morph"]["b"], dtype=torch.float32)
    from lerobot.manifold.predictor_layer import WorldModelPredictor
    mani_pred = WorldModelPredictor(z_dim=7, act_dim=4, hidden_dim=512, num_layers=4)
    sd_m = torch.load(os.path.join(ROOT, "models", "l4_mani_predictor_v5.pt"), map_location="cpu", weights_only=False)
    if isinstance(sd_m, dict) and "state_dict" in sd_m: sd_m = sd_m["state_dict"]
    miss = mani_pred.load_state_dict(sd_m, strict=False)
    log(f"[manifold] load missing={len(miss.missing_keys)}")
    mani_pred.eval()
    with torch.no_grad():
        z7 = z_t @ w7.T + b7
        mani6 = mani_pred(z7, prev_a[:, :4])["manifold"]
    log(f"[manifold] manifold6 mean={mani6.mean(0).numpy().round(3)} std={mani6.std(0).numpy().round(3)}")

    tr = torch.tensor(tr_idx, dtype=torch.long); va = torch.tensor(va_idx, dtype=torch.long)

    # ── LoRA2: 注入 + 训练 (只训 intent_actor/action_encoder 适配器, 基座冻结) ──
    import lora_inject as li
    model.train()
    lora_info = li.inject_lora(model, targets=["intent_actor", "action_encoder"], r=8, alpha=16,
                               dropout=0.1, verbose=True)
    if lora_info["injected"] <= 0:
        raise SystemExit("LoRA 注入 0 层")
    lora_params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(lora_params, lr=1e-3, weight_decay=5e-2)
    EPOCHS = 300; BS = 64
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS, eta_min=1e-4)
    Z = lambda idx: (z_t[idx].to(DEV), z_g[idx].to(DEV), prev_a[idx].to(DEV), skill[idx].to(DEV), acts[idx].to(DEV))
    # 梯度闸: 第一次 backward 后 B 必须非零 (A 第一次为零是 LoRA 正常现象)
    ztr = Z(tr); zva = Z(va)
    def actor_forward(zt, zg, pa, sk):
        # 与训练侧同口径: [B,1,D] 进 actor; action_encoder 输出 [B,1,192]
        prev_emb = model.action_encoder(pa.unsqueeze(1))
        mean, log_std = model.intent_actor(zt.unsqueeze(1), (zg - zt).unsqueeze(1),
                                            prev_emb, sk.unsqueeze(1))
        return mean[:, 0], log_std[:, 0]

    def forward_loss(zt, zg, pa, sk, ac, idx=None, use_cond=True):
        if idx is not None:
            zt, zg, pa, sk, ac = zt[idx], zg[idx], pa[idx], sk[idx], ac[idx]
        mean, log_std = actor_forward(zt, zg, pa, sk)
        tgt = ac[:, 0, :]
        loss = F.mse_loss(mean[:, :7], tgt[:, :7])
        return loss, mean
    best = {"val": 1e18, "sd": None, "epoch": -1}
    grad_checked = False
    for ep in range(1, EPOCHS + 1):
        perm = torch.randperm(len(tr))
        tot = 0.0; nb = 0
        for i in range(0, len(tr), BS):
            idx = perm[i:i + BS]
            loss, mean = forward_loss(*ztr, idx=idx)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            if not grad_checked:
                named = [(n, p) for n, p in model.named_parameters() if ".lora_" in n]
                bg = [n for n, p in named if ".lora_B" in n]
                zero_b = [n for n in bg if model.get_parameter(n).grad is None or float(model.get_parameter(n).grad.abs().max()) == 0]
                log(f"[grad-gate] lora params={len(named)} B={len(bg)} zero-B-grad={len(zero_b)} first_grad_checked")
                if zero_b:
                    raise SystemExit(f"LoRA B 没收到梯度: {zero_b[:5]}")
                grad_checked = True
            opt.step(); tot += float(loss); nb += 1
        sched.step()
        if ep % 40 == 0 or ep == 1:
            model.eval()
            with torch.no_grad():
                vl, vm = forward_loss(*zva)
                # MAE deg for joints
                mae = (torch.abs(vm[:, :6] - acts[va][:, 0, :6].to(DEV)).mean() * 180 / math.pi).item()
                gacc = ((vm[:, 6] > 0.5).float() == (acts[va][:, 0, 6].to(DEV) > 0.5).float()).float().mean().item()
            log(f"[lora] ep={ep} train_mse={tot/max(1,nb):.4f} val_mse={float(vl):.4f} val_mae_deg={mae:.2f} grip_acc={gacc:.3f}")
            model.train()
            if float(vl) < best["val"]:
                best = {"val": float(vl), "sd": {k: v.detach().cpu().clone() for k, v in li.lora_state_dict(model).items()},
                        "epoch": ep, "mae_deg": mae, "grip_acc": gacc}
    log(f"[lora] best epoch={best['epoch']} val_mse={best['val']:.4f}")
    li.load_lora_state_dict(model, best["sd"])
    model.eval()
    with torch.no_grad():
        vl, vm = forward_loss(*zva)
        lora_val_mae_deg = float((torch.abs(vm[:, :6] - acts[va][:, 0, :6].to(DEV)).mean() * 180 / math.pi))
        lora_grip_acc = float(((vm[:, 6] > 0.5).float() == (acts[va][:, 0, 6].to(DEV) > 0.5).float()).float().mean())
        lora_val_mse = float(vl)
    # 基线
    def deg_mae(pred, tgt): return float((torch.abs(pred[:, :6] - tgt[:, :6]).mean() * 180 / math.pi))
    tgt_va = acts[va][:, 0, :].to(DEV)
    b_zero = deg_mae(torch.zeros_like(tgt_va[:, :6]), tgt_va)
    tr_mean = acts[tr][:, 0, :].mean(0).to(DEV)
    b_mean = deg_mae(tr_mean[None].expand_as(tgt_va)[:, :6], tgt_va)
    b_last = deg_mae(prev_a[va].to(DEV)[:, :6], tgt_va)
    log(f"[lora-eval] lora_mae_deg={lora_val_mae_deg:.2f} grip_acc={lora_grip_acc:.3f} | zero={b_zero:.2f} mean={b_mean:.2f} last={b_last:.2f}")

    # ── DiT 训练 (条件注入) ──
    cond_raw = torch.cat([z_t, z_p1, z_p2, delta, mani6.cpu(), skill, prev_a], dim=-1)  # [N,806]
    c_mean = cond_raw[tr].mean(0); c_std = cond_raw[tr].std(0).clamp_min(1e-4)
    cond = (cond_raw - c_mean) / c_std
    # 目标: 相对 q0 的累计关节轨迹 y_rel = cumsum(dq) (连续可积) + gripper 绝对值 + pad
    y_rel = torch.cumsum(acts[:, :, :6].clone(), dim=1)
    y = torch.cat([y_rel, acts[:, :, 6:8]], dim=-1)
    a_mean = y[tr].reshape(-1, 8).mean(0); a_std = y[tr].reshape(-1, 8).std(0).clamp_min(1e-4)
    a_norm = (y - a_mean) / a_std
    from scene_dit_head import SceneDiTHead
    dit = SceneDiTHead(cond_dim=cond.shape[1], action_dim=8, horizon=H, hidden=256, depth=4, heads=4,
                       dropout=0.1).to(DEV)
    optd = torch.optim.AdamW(dit.parameters(), lr=1e-3, weight_decay=1e-4)
    DE = 320; DB = 64
    schd = torch.optim.lr_scheduler.CosineAnnealingLR(optd, T_max=DE, eta_min=5e-5)
    cond_d = cond.to(DEV); anorm_d = a_norm.to(DEV)
    best_d = {"val": 1e18, "sd": None, "epoch": -1}
    H_ = H
    for ep in range(1, DE + 1):
        dit.train(); perm = torch.randperm(len(tr)); tot = 0.0; nb = 0
        for i in range(0, len(tr), DB):
            idx = perm[i:i + DB]
            a1 = anorm_d[idx]
            x0 = torch.randn_like(a1)
            t = torch.rand(len(idx), device=DEV)
            xt = (1 - t)[:, None, None] * x0 + t[:, None, None] * a1
            target_v = a1 - x0
            pred_v = dit(xt, t, cond_d[idx])
            loss = F.mse_loss(pred_v, target_v)
            optd.zero_grad(set_to_none=True); loss.backward(); optd.step()
            tot += float(loss); nb += 1
        schd.step()
        if ep % 30 == 0 or ep == 1:
            dit.eval()
            with torch.no_grad():
                idx = torch.tensor(va_idx, dtype=torch.long)
                a1 = anorm_d[idx]; x0 = torch.randn_like(a1); t = torch.rand(len(idx), device=DEV)
                xt = (1 - t)[:, None, None] * x0 + t[:, None, None] * a1
                vl = float(F.mse_loss(dit(xt, t, cond_d[idx]), a1 - x0))
            log(f"[dit] ep={ep} train_flow_mse={tot/max(1,nb):.4f} val_flow_mse={vl:.4f}")
            if vl < best_d["val"]:
                best_d = {"val": vl, "sd": {k: v.detach().cpu().clone() for k, v in dit.state_dict().items()}, "epoch": ep}
    log(f"[dit] best epoch={best_d['epoch']} val_flow_mse={best_d['val']:.4f}")
    dit.load_state_dict(best_d["sd"]); dit.eval()

    def dit_eval(cond_var=None, seed=0) -> tuple[torch.Tensor, dict]:
        with torch.no_grad():
            c = cond_d[va] if cond_var is None else cond_var
            pred_n = dit.sample(c, steps=16, seed=seed)
            pred_y = pred_n * a_std.to(DEV) + a_mean.to(DEV)  # [Nv,H,8] y_rel轨迹
        # 派生动作: dq_h = y_h - y_{h-1} (y_{-1}=0); gripper = y[...,6]
        prev = torch.cat([torch.zeros_like(pred_y[:, :1, :6]), pred_y[:, :-1, :6]], dim=1)
        pred_act = torch.cat([pred_y[:, :, :6] - prev, pred_y[:, :, 6:7], torch.zeros_like(pred_y[:, :, 7:8])], dim=-1)
        tgt_act = acts[va].to(DEV); tgt_y = y[va].to(DEV)
        chunk_mae_deg = float((torch.abs(pred_act[:, :, :6] - tgt_act[:, :, :6]).mean() * 180 / math.pi))
        q_int = q0[va].to(DEV) + pred_y[:, -1, :6]
        integ_deg = float((torch.abs(wrap_pi_t(q_int - qg[va].to(DEV))).mean() * 180 / math.pi))
        traj_mae_deg = float((torch.abs(pred_y[:, :, :6] - tgt_y[:, :, :6]).mean() * 180 / math.pi))
        gacc = float(((pred_y[:, :, 6] > 0.5).float() == (tgt_y[:, :, 6] > 0.5).float()).float().mean())
        return pred_act, {"chunk_mae_deg": chunk_mae_deg, "integrated_q_err_deg": integ_deg,
                          "traj_mae_deg": traj_mae_deg, "grip_acc": gacc}

    pred_dit, dit_metrics = dit_eval(seed=0)
    tgt_va_chunk = acts[va].to(DEV)
    base_chunk = {
        "zero": {"chunk_mae_deg": float((torch.abs(tgt_va_chunk[:, :, :6]).mean() * 180 / math.pi)),
                 "integrated_q_err_deg": float((torch.abs(wrap_pi_t(q0[va].to(DEV) - qg[va].to(DEV))).mean() * 180 / math.pi))},
        "mean": {"chunk_mae_deg": float((torch.abs(a_mean.to(DEV)[None, None, :6] - tgt_va_chunk[:, :, :6]).mean() * 180 / math.pi))},
        "last": {"chunk_mae_deg": float((torch.abs(prev_a[va].to(DEV)[:, None, :6] - tgt_va_chunk[:, :, :6]).mean() * 180 / math.pi))},
    }
    base_chunk["mean"]["integrated_q_err_deg"] = float((torch.abs(wrap_pi_t(q0[va].to(DEV) + a_mean.to(DEV)[None, :6] * H_ - qg[va].to(DEV))).mean() * 180 / math.pi))
    base_chunk["last"]["integrated_q_err_deg"] = float((torch.abs(wrap_pi_t(q0[va].to(DEV) + prev_a[va].to(DEV)[:, :6] * H_ - qg[va].to(DEV))).mean() * 180 / math.pi))
    # conditioning ablation: true vs zero vs shuffled
    pred_zero_cond, m_zero = dit_eval(torch.zeros_like(cond_d[va]), seed=0)
    shuf = cond_d[va][torch.randperm(len(va_idx))]
    pred_shuf, m_shuf = dit_eval(shuf, seed=0)
    cond_eff = {"true": dit_metrics, "zero_cond": m_zero, "shuffled_cond": m_shuf,
                "max_abs_action_diff_true_vs_zero": float((pred_dit - pred_zero_cond).abs().max()),
                "max_abs_action_diff_true_vs_shuf": float((pred_dit - pred_shuf).abs().max())}
    log(f"[dit-eval] {json.dumps(cond_eff, ensure_ascii=False)}")
    log(f"[baselines-chunk] {json.dumps(base_chunk, ensure_ascii=False)}")

    # ── 保存产物 ──
    os.makedirs(CKPT_LORA, exist_ok=True); os.makedirs(CKPT_ADAPTER, exist_ok=True)
    os.makedirs(CKPT_DIT, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    # LoRA adapter + merged
    adapter_meta = {"name": "intact_scene_lora2", "base_policy": "intact_l4_current",
                    "targets": ["intent_actor", "action_encoder"], "r": 8, "alpha": 16,
                    "dataset": os.path.join(DATA, "samples_meta.json"), "n_samples": n,
                    "train_samples": len(tr_idx), "val_samples": len(va_idx),
                    "val_mae_deg": lora_val_mae_deg, "val_grip_acc": lora_grip_acc, "best_epoch": best["epoch"]}
    # adapter 单独目录: merged checkpoint 目录只留 weights.pt/config.json, 否则 load_pretrained 报多 .pt ambiguous
    ap = li.save_adapter(model, os.path.join(CKPT_ADAPTER, "lora2.pt"), meta=adapter_meta)
    log("[save] adapter", ap)
    # adapter vs merged equivalence check on a batch
    with torch.no_grad():
        _zt, _zg, _pa, _sk, _ac = Z(va[:32])
        m_before, _ = actor_forward(_zt, _zg, _pa, _sk)
    n_merged = li.merge_lora(model)
    with torch.no_grad():
        m_after, _ = actor_forward(_zt, _zg, _pa, _sk)
    merge_diff = float((m_before - m_after).abs().max())
    log(f"[merge] layers={n_merged} max|Δ| adapter_vs_merged={merge_diff:.3e}")
    sd = model.state_dict()
    merged_keys = list(sd.keys())
    if any(".base." in k for k in merged_keys):
        raise SystemExit("merge 后仍有 .base. 键")
    sd_cpu = {k: (v.detach().cpu() if torch.is_tensor(v) else v) for k, v in sd.items()}
    torch.save(sd_cpu, os.path.join(CKPT_LORA, "weights.pt"))
    # copy config.json
    cfg = json.load(open(os.path.join(CKPT_BASE, "config.json")))
    json.dump(cfg, open(os.path.join(CKPT_LORA, "config.json"), "w"), indent=2, ensure_ascii=False)
    json.dump({**adapter_meta, "merged_weights": os.path.join(CKPT_LORA, "weights.pt"),
               "merge_layers": n_merged, "adapter_vs_merged_max_diff": merge_diff,
               "base_key_count": n_base, "merged_key_count": len(merged_keys),
               "lora_injected_layers": lora_info["injected"],
               "trainable_params": lora_info["trainable_params"]},
              open(os.path.join(CKPT_LORA, "meta.json"), "w"), indent=2, ensure_ascii=False)
    # DiT checkpoint
    dit_payload = {"state_dict": {k: v.detach().cpu() for k, v in dit.state_dict().items()},
                   "config": dit.config(), "cond_spec": {"layout": ["z_t:192", "z_prev1:192", "z_prev2:192", "delta:192", "manifold6:6", "skill_ctx:24", "prev_action:8"],
                                                          "cond_dim": cond.shape[1]},
                   "stats": {"cond_mean": c_mean.numpy().tolist(), "cond_std": c_std.numpy().tolist(),
                             "action_mean": a_mean.numpy().tolist(), "action_std": a_std.numpy().tolist()},
                   "meta": {"name": "intact_scene_dit", "horizon": H, "target": "relative_q_traj_plus_grip",
                            "epoch": best_d["epoch"],
                            "val_flow_mse": best_d["val"], "n_samples": n,
                            "train_samples": len(tr_idx), "val_samples": len(va_idx)},
                   "metrics": {"dit": dit_metrics, "baselines": base_chunk, "conditioning": cond_eff}}
    torch.save(dit_payload, os.path.join(CKPT_DIT, "weights.pt"))
    json.dump({"config": dit.config(), "cond_spec": dit_payload["cond_spec"], "stats": dit_payload["stats"],
               "meta": dit_payload["meta"], "metrics": dit_payload["metrics"]},
              open(os.path.join(CKPT_DIT, "meta.json"), "w"), indent=2, ensure_ascii=False)
    report = {"ts": ts, "data": {"samples": n, "train": len(tr_idx), "val": len(va_idx),
                                 "horizon": H, "stride": meta.get("stride"), "images": len(img_ids),
                                 "split": "control-time blocks 40, every 5th block val"},
              "base": {"policy": "intact_l4_current", "keys": n_base},
              "lora2": {**adapter_meta, "injected_layers": lora_info["injected"],
                        "trainable_params": lora_info["trainable_params"],
                        "val_mse": lora_val_mse, "val_mae_deg": lora_val_mae_deg,
                        "val_grip_acc": lora_grip_acc, "baselines_single_step": {"zero": b_zero, "mean": b_mean, "last": b_last},
                        "adapter_path": ap["path"], "merged_weights": os.path.join(CKPT_LORA, "weights.pt"),
                        "adapter_vs_merged_max_diff": merge_diff},
              "dit": {"epoch": best_d["epoch"], "val_flow_mse": best_d["val"], "metrics": dit_metrics,
                      "baselines_chunk": base_chunk, "conditioning": cond_eff,
                      "weights": os.path.join(CKPT_DIT, "weights.pt")},
              "elapsed_s": round(time.time() - t0, 1)}
    rp = os.path.join(REPORTS, f"scene_lora2_dit_{ts}.json")
    json.dump(report, open(rp, "w"), indent=2, ensure_ascii=False)
    json.dump(report, open(os.path.join(DATA, "train_report.json"), "w"), indent=2, ensure_ascii=False)
    log(f"[done] report={rp} elapsed={time.time()-t0:.1f}s")

if __name__ == "__main__":
    main()

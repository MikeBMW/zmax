#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重新训练 INTACT 原生动作头 (LoRA2 on intent_actor/action_encoder), 右手专用, 真图像 ViT 条件.

口径:
- 数据: zmax_data/scene_train/samples_meta.json 右臂 R 样本 (5330 中的 R 侧), H=8
- 图像: z_bank_224.pt (INTACT ViT 对 2675 张真实场景顶视 224x224 图的编码, 192d)
  live 时当前图由场景页实时渲染 -> 同一 INTACT ViT encode; goal 图来自参考周期样本
- 条件: z_t(当前图 ViT) + (z_goal - z_t)(参考 goal 图 ViT) + prev_action(8) + skill_ctx(24)
- 目标: 原生 INTACT intent_actor 输出第 1 拍动作 [dq6 rad, gripper, pad] (与 live root action 同口径)
- 不是 SceneGoalDiTHead; 是 INTACT 自己的 action_encoder + intent_actor + DirectSolver/JEPA 链.
"""
import json, math, os, sys, time
import numpy as np
import torch
import torch.nn.functional as F

ROOT = os.environ.get("ZMAX_ROOT") or "/home/ubuntu/zmax"
TOOLS = os.path.join(ROOT, "tools")
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
SWM = os.path.join(ROOT, "zmax_data", "stable-wm-cache")
CKPT_BASE = os.path.join(SWM, "checkpoints", "intact_l4_current")
CKPT_OUT = os.path.join(SWM, "checkpoints", "intact_scene_vit_r")
CKPT_ADAPTER = os.path.join(SWM, "checkpoints", "intact_scene_vit_r_adapter")
REPORTS = os.path.join(ROOT, "reports")
ZBANK = os.path.join(DATA, "z_bank_224.pt")
sys.path.insert(0, TOOLS); sys.path.insert(0, os.path.join(ROOT, "src"))
DEV = os.environ.get("DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
MAX_DQ_FILTER = 1.5
torch.manual_seed(0); np.random.seed(0)


def log(*a):
    print(*a, flush=True)


def main():
    t0 = time.time()
    meta = json.load(open(os.path.join(DATA, "samples_meta.json")))
    S_all = meta["samples"]
    S = [s for s in S_all if s.get("side") == "R"]
    A_np = np.array([s["actions"] for s in S], dtype=np.float32)
    keep = np.abs(A_np[:, :, :6]).max(axis=(1, 2)) <= MAX_DQ_FILTER
    log(f"[data] R side samples={len(S)} keep={int(keep.sum())} dev={DEV}")

    img_ids = sorted(set(int(x) for s in S for x in s["hist"] + [s["goal"]]))
    id2row = {v: i for i, v in enumerate(img_ids)}
    z_bank = torch.load(ZBANK, map_location="cpu")
    if z_bank.shape[0] != len(img_ids):
        raise SystemExit("z_bank 行数不一致: %s vs %d" % (tuple(z_bank.shape), len(img_ids)))
    log(f"[latent] z_bank={tuple(z_bank.shape)} (真实场景图 INTACT ViT)")

    z_t = torch.stack([z_bank[id2row[int(s["hist"][-1])]] for s in S])
    z_g = torch.stack([z_bank[id2row[int(s["goal"])]] for s in S])
    prev_a = torch.tensor([s["prev_action"] for s in S], dtype=torch.float32)
    skill = torch.tensor([s["skill_ctx"] for s in S], dtype=torch.float32)[:, :24]
    acts = torch.tensor(A_np, dtype=torch.float32)
    q0 = torch.tensor([s["q0"] for s in S], dtype=torch.float32)
    qg = torch.tensor([s["q_goal"] for s in S], dtype=torch.float32)

    def blk(k): return k // 40
    val_mask = np.array([blk(int(s["k"])) % 5 == 0 for s in S], bool)
    tr_idx = np.where((~val_mask) & keep)[0]
    va_idx = np.where(val_mask & keep)[0]
    log(f"[split] train={len(tr_idx)} val={len(va_idx)} val_blocks={sorted(set(blk(int(S[i]['k'])) for i in va_idx))}")

    os.environ.setdefault("STABLEWM_HOME", SWM)
    os.environ.setdefault("INTACT_POLICY", "intact_l4_current")
    os.environ.setdefault("INTACT_RUNTIME", "root")
    os.environ.setdefault("INTACT_DEVICE", DEV)
    import intact_inproc
    rt = intact_inproc.get_runtime(ckpt="intact_l4_current", device=DEV)
    model = rt.model
    model.to(DEV); model.eval()
    n_base = len(model.state_dict())
    log(f"[base] loaded={rt.trained} keys={n_base} dtype={next(model.parameters()).dtype}")

    import lora_inject as li
    model.train()
    lora_info = li.inject_lora(model, targets=["intent_actor", "action_encoder"], r=16, alpha=32,
                               dropout=0.05, verbose=True)
    if lora_info["injected"] <= 0:
        raise SystemExit("LoRA 注入 0 层")
    lora_params = [p for p in model.parameters() if p.requires_grad]
    EPOCHS = int(os.environ.get("INTACT_VIT_EPOCHS", "120"))
    BS = 64
    opt = torch.optim.AdamW(lora_params, lr=1e-3, weight_decay=2e-2)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS, eta_min=1e-4)

    tr = torch.tensor(tr_idx, dtype=torch.long)
    va = torch.tensor(va_idx, dtype=torch.long)
    def Z(idx):
        return (z_t[idx].to(DEV), z_g[idx].to(DEV), prev_a[idx].to(DEV),
                skill[idx].to(DEV), acts[idx].to(DEV))
    ztr = Z(tr); zva = Z(va)

    def actor_forward(zt, zg, pa, sk):
        prev_emb = model.action_encoder(pa.unsqueeze(1))
        mean, log_std = model.intent_actor(zt.unsqueeze(1), (zg - zt).unsqueeze(1),
                                            prev_emb, sk.unsqueeze(1))
        return mean[:, 0], log_std[:, 0]

    def loss_fn(zt, zg, pa, sk, ac):
        mean, _ = actor_forward(zt, zg, pa, sk)
        return F.mse_loss(mean[:, :7], ac[:, 0, :7]), mean

    best = {"val": 1e18, "sd": None, "epoch": -1, "mae": None, "grip": None}
    for ep in range(1, EPOCHS + 1):
        perm = torch.randperm(len(tr))
        tot = 0.0; nb = 0
        for i in range(0, len(tr), BS):
            idx = perm[i:i + BS]
            loss, mean = loss_fn(ztr[0][idx], ztr[1][idx], ztr[2][idx], ztr[3][idx], ztr[4][idx])
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(lora_params, 5.0)
            opt.step(); tot += float(loss); nb += 1
        sched.step()
        if ep == 1 or ep % 10 == 0 or ep == EPOCHS:
            model.eval()
            with torch.no_grad():
                vl, vm = loss_fn(*zva)
                mae = float((torch.abs(vm[:, :6] - acts[va][:, 0, :6].to(DEV)).mean() * 180 / math.pi))
                gacc = float(((vm[:, 6] > 0.5).float() == (acts[va][:, 0, 6].to(DEV) > 0.5).float()).float().mean())
            model.train()
            log(f"[lora] ep={ep} loss={tot/max(1,nb):.4f} val_mse={float(vl):.4f} mae={mae:.2f}deg grip={gacc:.3f}")
            if float(vl) < best["val"]:
                best = {"val": float(vl), "sd": {k: v.detach().cpu().clone() for k, v in li.lora_state_dict(model).items()},
                        "epoch": ep, "mae": mae, "grip": gacc}
    log(f"[lora] best ep={best['epoch']} val_mse={best['val']:.4f} mae={best['mae']:.2f}deg")
    li.load_lora_state_dict(model, best["sd"])
    model.eval()

    with torch.no_grad():
        vl, vm = loss_fn(*zva)
        val_mae = float((torch.abs(vm[:, :6] - acts[va][:, 0, :6].to(DEV)).mean() * 180 / math.pi))
        grip_acc = float(((vm[:, 6] > 0.5).float() == (acts[va][:, 0, 6].to(DEV) > 0.5).float()).float().mean())
        tgt_va = acts[va][:, 0, :].to(DEV)
        def deg(pred):
            return float((torch.abs(pred[:, :6] - tgt_va[:, :6]).mean() * 180 / math.pi))
        b_zero = deg(torch.zeros_like(tgt_va[:, :6]))
        tr_mean = acts[tr][:, 0, :].mean(0).to(DEV)
        b_mean = deg(tr_mean[None].expand_as(tgt_va)[:, :6])
        b_last = deg(prev_a[va].to(DEV)[:, :6])
        # 真实图像条件消融: z_t=0 / z_g=0 / 图像全零
        vzero_t, _ = loss_fn(torch.zeros_like(zva[0]), zva[1], zva[2], zva[3], zva[4])
        mae_zero_t = float((torch.abs(actor_forward(torch.zeros_like(zva[0]), zva[1], zva[2], zva[3])[0][:, :6]
                                  - tgt_va[:, :6]).mean() * 180 / math.pi))
        mae_zero_img = float((torch.abs(actor_forward(torch.zeros_like(zva[0]), zva[0], zva[2], zva[3])[0][:, :6]
                                   - tgt_va[:, :6]).mean() * 180 / math.pi))
    log(f"[eval] native_intact_r mae={val_mae:.2f}deg grip={grip_acc:.4f} | zero={b_zero:.2f} mean={b_mean:.2f} last={b_last:.2f} | zero_z_t={mae_zero_t:.2f} zero_img={mae_zero_img:.2f}")

    os.makedirs(CKPT_OUT, exist_ok=True); os.makedirs(CKPT_ADAPTER, exist_ok=True)
    meta_out = {"name": "intact_scene_vit_r", "base_policy": "intact_l4_current",
                "targets": ["intent_actor", "action_encoder"], "r": 16, "alpha": 32,
                "side": "R", "dataset": os.path.join(DATA, "samples_meta.json"),
                "n_samples": len(S), "train_samples": len(tr_idx), "val_samples": len(va_idx),
                "image_input": "INTACT ViT-tiny 224x224 -> z_t(192) current + z_goal(192) reference goal",
                "val_mae_deg": val_mae, "val_grip_acc": grip_acc, "best_epoch": best["epoch"],
                "baselines_deg": {"zero": b_zero, "mean": b_mean, "last": b_last},
                "visual_ablation_deg": {"zero_z_t": mae_zero_t, "zero_all_images": mae_zero_img}}
    ap = li.save_adapter(model, os.path.join(CKPT_ADAPTER, "lora2.pt"), meta=meta_out)
    log("[save] adapter", ap)
    with torch.no_grad():
        _zt, _zg, _pa, _sk, _ac = Z(va[:32])
        m_before, _ = actor_forward(_zt, _zg, _pa, _sk)
    n_merged = li.merge_lora(model)
    with torch.no_grad():
        m_after, _ = actor_forward(_zt, _zg, _pa, _sk)
    merge_diff = float((m_before - m_after).abs().max())
    log(f"[merge] layers={n_merged} max|d|={merge_diff:.3e}")
    sd = {k: (v.detach().cpu() if torch.is_tensor(v) else v) for k, v in model.state_dict().items()}
    if any(".base." in k for k in sd):
        raise SystemExit("merge 后仍有 .base. 键")
    torch.save(sd, os.path.join(CKPT_OUT, "weights.pt"))
    cfg = json.load(open(os.path.join(CKPT_BASE, "config.json")))
    json.dump(cfg, open(os.path.join(CKPT_OUT, "config.json"), "w"), indent=2, ensure_ascii=False)
    meta_out.update({"merged_weights": os.path.join(CKPT_OUT, "weights.pt"), "merge_layers": n_merged,
                     "adapter_vs_merged_max_diff": merge_diff, "base_key_count": n_base,
                     "merged_key_count": len(sd), "elapsed_s": round(time.time() - t0, 1)})
    json.dump(meta_out, open(os.path.join(CKPT_OUT, "meta.json"), "w"), indent=2, ensure_ascii=False)
    os.makedirs(REPORTS, exist_ok=True)
    rp = os.path.join(REPORTS, "scene_intact_vit_r_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
    json.dump(meta_out, open(rp, "w"), indent=2, ensure_ascii=False)
    log(f"[done] {rp} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()

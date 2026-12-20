#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重新训练 SmolVLA 场景 action head: 左手专用, 真正消费真实场景图的 VLM/ViT embeds.

- 图像: smolvla_embeds_400.pt = 场景页顶视 224x224 真实渲染帧经 SmolVLA VLM/_get_multimodal_embeds
  编码的真实 token 序列 (与线上 /stage/encode 路径一致); 每样本映射到时间最近的缓存帧
- 状态: scene_state_39 (TCP + 锁存 goal_tcp) → l4_cond 39d (SmolVLA action head 无 self-attn, state 走 l4_cond)
- 目标: 下一参考关键帧 TCP 增量 clip((goal-tcp)/180, ±0.25) + gripper, H=7 行
- 训练: 仅左臂 L samples; 时间块 40 留出 1/5 做 val; 从旧场景 head 初始化 + 继续训练
- 产物: checkpoints/smolvla_scene_head_vit_left/action_model.pt + state_stats.json + report
"""
import json, math, os, sys, time
import numpy as np
import torch
import torch.nn.functional as F

ROOT = "/home/ubuntu/zmax"
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
SWM = os.path.join(ROOT, "zmax_data", "stable-wm-cache")
CKPT = os.path.join(ROOT, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")
OUT_DIR = os.path.join(SWM, "checkpoints", "smolvla_scene_head_vit_left")
OLD_DIR = os.path.join(SWM, "checkpoints", "smolvla_scene_head_dagger")
REPORTS = os.path.join(ROOT, "reports")
CACHE = os.path.join(DATA, "smolvla_embeds_400.pt")
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "tools"))
DEV = os.environ.get("DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
MM_PER_UNIT = 180.0; MAX_NORM = 0.25; TOKEN_POOL = 16
torch.manual_seed(0); np.random.seed(0)

from train_smolvla_scene_head import scene_state_39_raw, load_orig_action_model
from train_smolvla_full_dagger import _cfg, log


def main():
    t0 = time.time()
    cfg = _cfg(); H = int(cfg.chunk_size)
    cache = torch.load(CACHE, map_location="cpu", weights_only=False)
    img_ids = [int(v) for v in cache["img_ids"]]
    raw = cache["embeds"]
    emb_all = F.adaptive_avg_pool1d(raw.float().transpose(1, 2), TOKEN_POOL).transpose(1, 2).half().contiguous()
    del raw, cache
    log(f"[cache] real VLM embeds imgs={len(img_ids)} pooled={tuple(emb_all.shape)}")

    S = json.load(open(os.path.join(DATA, "samples_meta.json")))["samples"]
    ik = json.load(open(os.path.join(DATA, "ik.json")))["sides"]
    kf_by_side = {sd["side"]: sd["kf"] for sd in ik}
    ids_np = np.asarray(img_ids)
    rows = []
    NO_GOAL = str(os.environ.get("SMOLVLA_NO_GOAL", "0")).strip().lower() in ("1", "true", "yes", "on")
    OUT_DIR = os.environ.get("SMOLVLA_OUT_DIR") or OUT_DIR
    for s in S:
        if s.get("side") != "L":
            continue
        k = int(s["k"]); kf = kf_by_side["L"]
        if k + 1 >= len(kf):
            continue
        tcp = np.asarray(kf[k]["xyz"], dtype=np.float32)
        goal = np.asarray(kf[k + 1]["xyz"], dtype=np.float32)
        delta = np.clip((goal - tcp) / MM_PER_UNIT, -MAX_NORM, MAX_NORM).astype(np.float32)
        act = np.zeros((H, 4), dtype=np.float32)
        act[:, :3] = delta[None]; act[:, 3] = float(kf[k + 1].get("grip", 0.0))
        last = int(s["hist"][-1]) if s.get("hist") else k
        img_row = int(np.abs(ids_np - last).argmin())
        st = scene_state_39_raw(tcp, (tcp if NO_GOAL else goal))
        rows.append({"img_row": img_row, "state": st, "action": act, "sample": s, "tcp": tcp, "goal": goal})
    log(f"[data] L rows={len(rows)}")
    states = np.stack([r["state"] for r in rows], 0).astype(np.float32)
    acts = np.stack([r["action"] for r in rows], 0).astype(np.float32)
    val_mask = np.array([(int(r["sample"]["k"]) // 40) % 5 == 0 for r in rows], bool)
    tr_idx = np.where(~val_mask)[0]; va_idx = np.where(val_mask)[0]
    st_mean = states[tr_idx].mean(0); st_std = states[tr_idx].std(0).clip(1e-3, None)
    st_norm = ((states - st_mean) / st_std).astype(np.float32)
    img_rows = np.asarray([r["img_row"] for r in rows], dtype=np.int64)
    log(f"[split] train={len(tr_idx)} val={len(va_idx)} H={H} state_dim={states.shape[1]}")

    head, orig_sd = load_orig_action_model(cfg)
    head = head.float().to(DEV)
    head.ensure_l4_cond(39, out_dim=960, device=DEV)
    try:
        old = torch.load(os.path.join(OLD_DIR, "action_model.pt"), map_location="cpu", weights_only=False)
        miss, unexp = head.load_state_dict(old.get("state_dict", {}), strict=False)
        log(f"[init] from old scene head missing={len(miss)} unexpected={len(unexp)}")
    except Exception as e:
        log(f"[init] from orig head ({type(e).__name__}: {e})")
    # 冻结视觉编码器 (只训练 action_model + l4_cond_proj); embeds 是冻结的真实 VLM ViT 输出
    for p in head.parameters():
        p.requires_grad_(True)

    def eval_split(idx, emb_override=None, seed=0):
        head.eval(); outs = []
        with torch.no_grad():
            for i in range(0, len(idx), 48):
                bi = idx[i:i + 48]
                if emb_override is None:
                    emb = emb_all[img_rows[bi]].float().to(DEV)
                else:
                    emb = emb_override(bi)
                st = torch.from_numpy(st_norm[bi]).float().to(DEV)
                torch.manual_seed(int(seed))
                outs.append(head.predict_action(conditioning_tokens=emb, l4_cond=st).float().cpu())
        pred = torch.cat(outs, 0)
        tgt = torch.from_numpy(acts[idx])
        pa = pred[:, 0, :3].numpy() * MM_PER_UNIT
        ta = tgt[:, 0, :3].numpy() * MM_PER_UNIT
        mae_axis = float(np.abs(pa - ta).mean())
        tcp_err = float(np.linalg.norm(pa - ta, axis=-1).mean())
        grip = float(((pred[:, 0, 3] > 0.5).numpy() == (tgt[:, 0, 3] > 0.5).numpy()).mean())
        return {"first_axis_mae_mm": round(mae_axis, 2), "first_tcp_err_mm": round(tcp_err, 2), "grip_acc": round(grip, 4)}

    # 基线
    zero = {"first_axis_mae_mm": round(float(np.abs(acts[va_idx][:, 0, :3] * MM_PER_UNIT).mean()), 2),
            "first_tcp_err_mm": round(float(np.linalg.norm(acts[va_idx][:, 0, :3] * MM_PER_UNIT, axis=-1).mean()), 2)}
    mean_delta = acts[tr_idx][:, 0, :3].mean(0)
    mean = {"first_axis_mae_mm": round(float(np.abs((acts[va_idx][:, 0, :3] - mean_delta) * MM_PER_UNIT).mean()), 2),
            "first_tcp_err_mm": round(float(np.linalg.norm((acts[va_idx][:, 0, :3] - mean_delta) * MM_PER_UNIT, axis=-1).mean()), 2)}
    old_met = eval_split(va_idx)
    log(f"[baseline] zero={zero} mean={mean} old_scene_head={old_met}")

    EPOCHS = int(os.environ.get("SMOLVLA_LEFT_EPOCHS", "40"))
    BS = 16; lr = 2.5e-4
    opt = torch.optim.AdamW(head.parameters(), lr=lr, weight_decay=1e-4)
    sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS, eta_min=2e-5)
    best = {"val": 1e18, "sd": None, "ep": -1, "metrics": None}
    tr_t = torch.tensor(tr_idx, dtype=torch.long)
    for ep in range(1, EPOCHS + 1):
        head.train(); perm = torch.randperm(len(tr_idx)); tot = 0.0; nb = 0
        for i in range(0, len(tr_idx), BS):
            j = tr_t[perm[i:i + BS]]
            emb = emb_all[img_rows[j.numpy()]].float().to(DEV)
            st = torch.from_numpy(st_norm[j.numpy()]).float().to(DEV)
            ac = torch.from_numpy(acts[j.numpy()]).float().to(DEV)
            # 视觉 dropout 造真实图像依赖: 小比例丢 token, 但保留主条件
            if np.random.rand() < 0.15:
                emb = emb * 0.0
            loss = head(conditioning_tokens=emb, actions=ac, l4_cond=st)
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 5.0); opt.step()
            tot += float(loss); nb += 1
        sch.step()
        if ep == 1 or ep % 5 == 0 or ep == EPOCHS:
            met = eval_split(va_idx)
            log(f"[train] ep={ep}/{EPOCHS} loss={tot/max(1,nb):.5f} val={met}")
            if met["first_tcp_err_mm"] < best["val"]:
                best = {"val": met["first_tcp_err_mm"], "ep": ep, "metrics": met,
                        "sd": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()}}
            # 早停: 若 val 30 epoch 不再降, 退出
            if ep - best["ep"] >= 25:
                log(f"[early-stop] ep={ep} best={best['ep']}"); break

    head.load_state_dict(best["sd"]); head.eval()
    # 视觉消融: 真实 emb / 全零 / 打乱 (验证图像 ViT 是否真的被用)
    real = eval_split(va_idx)
    zero_emb = eval_split(va_idx, emb_override=lambda bi: torch.zeros((len(bi), emb_all.shape[1], emb_all.shape[2]), dtype=torch.float32, device=DEV))
    rng = np.random.default_rng(7)
    shuf_map = rng.permutation(len(img_ids))
    shuf_emb = eval_split(va_idx, emb_override=lambda bi: emb_all[shuf_map[img_rows[bi]]].float().to(DEV))
    log(f"[ablation] real={real} zero_emb={zero_emb} shuf_emb={shuf_emb}")
    os.makedirs(OUT_DIR, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
    payload = {
        "state_dict": {k: v.detach().cpu() for k, v in head.state_dict().items()},
        "stats": {"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
                  "action_mean": [0.0, 0.0, 0.0, 0.5], "action_std": [MAX_NORM, MAX_NORM, MAX_NORM, 0.5]},
        "action_space": {"delta_mm_per_unit": MM_PER_UNIT, "max_abs_unit": MAX_NORM},
        "token_pool": TOKEN_POOL, "l4_state": True, "l4_state_dim": 39,
        "meta": {"name": "smolvla_scene_head_vit_left", "side": "L", "selected_ep": best["ep"],
                 "selected_val": best["metrics"], "no_goal_state": NO_GOAL,
                 "baselines": {"zero": zero, "mean": mean, "old_scene_head": old_met},
                 "image_note": "real VLM/ViT embeds from 400 scene top frames, nearest frame; frozen VLM",
                 "base_ckpt": CKPT, "train_rows": len(tr_idx), "val_rows": len(va_idx)},
    }
    torch.save(payload, os.path.join(OUT_DIR, "action_model.pt"))
    json.dump({"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
               "action_space": payload["action_space"], "token_pool": TOKEN_POOL,
               "l4_state": True, "l4_state_dim": 39, "target_mode": "next_keyframe"},
              open(os.path.join(OUT_DIR, "state_stats.json"), "w"), indent=2, ensure_ascii=False)
    report = {"ts": time.strftime("%Y%m%d_%H%M%S"), "model": "smolvla_scene_head_vit_left",
              "data": {"side": "L", "samples": len(S), "rows": len(rows), "train": len(tr_idx), "val": len(va_idx),
                       "image_cache_frames": len(img_ids), "image_source": "real scene top 224 VLM embeds"},
              "metrics": {"selected": best["metrics"], "baselines": {"zero": zero, "mean": mean, "old_scene_head": old_met},
                          "visual_ablation": {"real_visual": real, "zero_visual": zero_emb, "shuffled_visual": shuf_emb}},
              "elapsed_s": round(time.time() - t0, 1)}
    json.dump(report, open(os.path.join(REPORTS, "scene_smolvla_vit_left.json"), "w"), indent=2, ensure_ascii=False)
    log(f"[done] selected ep={best['ep']} {best['metrics']} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()

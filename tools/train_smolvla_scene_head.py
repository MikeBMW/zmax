#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用正确场景轨迹 fine-tune SmolVLA 的 action head + state_encoder (VLM 冻结, 缓存 embeds)。

数据: zmax_data/scene_train 子集 (smolvla_embeds_400.pt 选了 400 张顶视 224 帧, 覆盖约 800 条轨迹样本)
条件: SmolVLA VLM 对当前顶视帧的真实 embeds (N=1135×960, 与线上 /stage/encode 同一路径)
      + 当前 TCP/锁存 goal_tcp 投影状态 39 维 (scene_state_39, 标准化用本训练集 stats)
目标: 朝锁存 goal_tcp 的 TCP 增量 (归一化动作口径: delta_mm/180, clip ±0.25 ⇒ 页面 ±45mm 上限)
      + gripper 目标 (0/1); chunk=7 行相同目标 (线上 bridge 取 action[0])
评估: 同一 val (时间块留出) 上 与 零动作 / 均值 / 原始 SmolVLA 头 对比, 统一 mm 口径
输出: zmax_data/stable-wm-cache/checkpoints/smolvla_scene_head/action_model.pt + meta.json
"""
import json, math, os, sys, time
import numpy as np
import torch

ROOT = "/home/ubuntu/zmax"
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
SWM = os.path.join(ROOT, "zmax_data", "stable-wm-cache")
CKPT = os.path.join(ROOT, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")
OUT_DIR = os.path.join(SWM, "checkpoints", "smolvla_scene_head")
REPORTS = os.path.join(ROOT, "reports")
CACHE = os.path.join(DATA, "smolvla_embeds_400.pt")
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
DEV = "cuda" if torch.cuda.is_available() else "cpu"
MM_PER_UNIT = 180.0
MAX_NORM = 0.25
torch.manual_seed(0); np.random.seed(0)


def log(*a):
    print(*a, flush=True)


def scene_state_39_raw(tcp, goal_xyz):
    """与 tools/space_smolvla_bridge.py scene_state_39 完全同口径 (object 缺省=当前 TCP)."""
    tcp = [float(v) for v in tcp[:3]]
    ex = 0.005 + max(0.0, min(1.0, (tcp[0] - 350.0) / 600.0)) * (0.083 - 0.005)
    ey = 0.528 + max(0.0, min(1.0, (tcp[1] + 550.0) / 1600.0)) * (0.673 - 0.528)
    ez = 0.10 + max(0.0, min(1.0, tcp[2] / 400.0)) * 0.10
    ox, oy, oz = ex, ey, max(0.05, ez - 0.05)
    gx = 0.005 + max(0.0, min(1.0, (float(goal_xyz[0]) - 350.0) / 600.0)) * 0.078
    gy = 0.528 + max(0.0, min(1.0, (float(goal_xyz[1]) + 550.0) / 1600.0)) * 0.145
    gz = 0.10 + max(0.0, min(1.0, float(goal_xyz[2]) / 400.0)) * 0.10
    block = np.array([ex, ey, ez, 0.0, 0.0, 0.0, 0.0, ox, oy, oz, gx, gy, gz], dtype=np.float32)
    return np.tile(block, 3).astype(np.float32)


def load_orig_action_model(cfg):
    from lerobot.policies.smolvla_lew.action_head import SmolVLALewActionHead
    from safetensors import safe_open
    head = SmolVLALewActionHead(cfg, cross_attention_dim=960)
    sd = {}
    with safe_open(os.path.join(CKPT, "model.safetensors"), framework="pt", device="cpu") as f:
        for k in f.keys():
            if k.startswith("model.action_model."):
                sd[k[len("model.action_model."):]] = f.get_tensor(k).float()
    miss, unexp = head.load_state_dict(sd, strict=False)
    if miss or unexp:
        log(f"[load] action_model missing={miss} unexpected={unexp}")
    return head, sd


def main():
    t0 = time.time()
    import json as _j
    from dataclasses import fields
    from lerobot.policies.smolvla_lew.configuration_smolvla_lew import SmolVLALewConfig
    cjson = _j.load(open(os.path.join(CKPT, "config.json")))
    valid = {f.name for f in fields(SmolVLALewConfig)}
    cfg = SmolVLALewConfig(**{k: v for k, v in cjson.items() if k in valid})
    cache = torch.load(CACHE, map_location="cpu", weights_only=False)
    img_ids = cache["img_ids"]; emb_all = cache["embeds"]
    TOKEN_POOL = int(os.environ.get("SMOLVLA_TOKEN_POOL", "0"))
    if TOKEN_POOL > 0:
        import torch.nn.functional as _F
        emb_all = _F.adaptive_avg_pool1d(emb_all.float().transpose(1, 2), TOKEN_POOL).transpose(1, 2).half()
        log(f"[pool] visual tokens 1135 -> {TOKEN_POOL} via adaptive_avg_pool1d")
    id2row = {int(v): i for i, v in enumerate(img_ids)}
    meta = _j.load(open(os.path.join(DATA, "samples_meta.json")))
    S = meta["samples"]; H = int(cfg.chunk_size)
    ik = _j.load(open(os.path.join(DATA, "ik.json")))["sides"]
    log(f"[load] cache imgs={len(img_ids)} embeds={tuple(emb_all.shape)} cfg H={H} state={cfg.state_dim} action={cfg.action_dim}")

    rows = []
    for s in S:
        last = int(s["hist"][-1])
        if last not in id2row:
            continue
        tcp = np.asarray(s["tcp"], dtype=np.float32)
        goal = np.asarray(s["goal_tcp"], dtype=np.float32)
        delta = np.clip((goal - tcp) / MM_PER_UNIT, -MAX_NORM, MAX_NORM).astype(np.float32)
        grip = float(s["skill_ctx"][13])                      # grip_goal 0/1
        act = np.zeros((H, 4), dtype=np.float32)
        act[:, :3] = delta[None]
        act[:, 3] = grip
        st = scene_state_39_raw(tcp, goal)
        rows.append({"sample": s, "img_row": id2row[last], "state": st, "action": act,
                     "delta_mm": (goal - tcp)})
    log(f"[data] rows={len(rows)} / samples={len(S)}")
    # 时间块留出 (与其它场景模型同一口径: control-time blocks 40, every 5th block val)
    val_mask = np.array([(int(r["sample"]["k"]) // 40) % 5 == 0 for r in rows], bool)
    tr_idx = np.where(~val_mask)[0]; va_idx = np.where(val_mask)[0]
    log(f"[split] train={len(tr_idx)} val={len(va_idx)} val_blocks={sorted(set(int(rows[i]['sample']['k'])//40 for i in va_idx))}")
    states = np.stack([r["state"] for r in rows], 0).astype(np.float32)
    acts = np.stack([r["action"] for r in rows], 0).astype(np.float32)
    st_mean = states[tr_idx].mean(0); st_std = states[tr_idx].std(0).clip(1e-3, None)
    st_norm = (states - st_mean) / st_std
    st_dim = int(states.shape[1])
    a_mean = acts[tr_idx].mean(0); a_std = acts[tr_idx].std(0).clip(1e-3, None)

    head, orig_sd = load_orig_action_model(cfg)
    head = head.float().to(DEV)
    L4_STATE = os.environ.get("SMOLVLA_L4_STATE") == "1"
    if L4_STATE:
        # 🎯 关键: 本 config action_num_layers=1 ⇒ DiT 只有 cross-attn, 无 self-attn;
        #    _build_inputs 里的 state token 根本进不了 action tokens (实测 state-only 仍 ≈ zero baseline).
        #    改用 head 现成的 l4_cond 通道 (apply_l4_cond 拼一个额外条件 token 进 cross-attn keys),
        #    把标准化 scene state(39) 作为 L4 条件 token 喂给 action head; 训练 l4_cond_proj + action head.
        head.ensure_l4_cond(st_dim, out_dim=960, device=DEV)
    head0 = load_orig_action_model(cfg)[0]
    head0.load_state_dict(orig_sd); head0.float().to(DEV).eval()
    opt = torch.optim.AdamW(head.parameters(), lr=2.5e-4, weight_decay=1e-4)
    EPOCHS = int(os.environ.get("SMOLVLA_EPOCHS", "24")); BS = 16
    sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS, eta_min=2e-5)

    def eval_head(model, idx, batch=48, K=1):
        model.eval(); outs = []
        with torch.no_grad():
            for i in range(0, len(idx), batch):
                bi = idx[i:i + batch]
                emb = emb_all[[rows[j]["img_row"] for j in bi]].float().to(DEV)
                if os.environ.get("SMOLVLA_EVAL_VIS_ZERO") == "1":
                    emb = emb * 0.0
                st = torch.from_numpy(st_norm[bi]).float().to(DEV)
                acc = 0.0
                for k in range(K):
                    torch.manual_seed(1000 + k)
                    if L4_STATE:
                        acc = acc + model.predict_action(conditioning_tokens=emb, l4_cond=st)
                    else:
                        acc = acc + model.predict_action(conditioning_tokens=emb, state=st)
                outs.append((acc / K).float().cpu())
        pred = torch.cat(outs, 0)
        tgt = torch.from_numpy(acts[idx])
        pa_mm = pred[:, 0, :3].numpy() * MM_PER_UNIT
        ta_mm = tgt[:, 0, :3].numpy() * MM_PER_UNIT
        mae_mm = float(np.abs(pa_mm - ta_mm).mean())
        tcp_err_mm = float(np.linalg.norm(pa_mm - ta_mm, axis=-1).mean())
        grip = float(((pred[:, 0, 3] > 0.5).numpy() == (tgt[:, 0, 3] > 0.5).numpy()).mean())
        return {"first_action_axis_mae_mm": round(mae_mm, 2), "first_action_tcp_err_mm": round(tcp_err_mm, 2),
                "grip_acc": round(grip, 4)}, pred

    best = {"val": 1e18, "sd": None, "ep": -1, "metrics": None}
    tr_t = torch.tensor(tr_idx, dtype=torch.long)
    VIS_DROP = float(os.environ.get("SMOLVLA_VIS_DROP", "0"))
    for ep in range(1, EPOCHS + 1):
        head.train(); perm = torch.randperm(len(tr_idx)); tot = 0.0; nb = 0
        for i in range(0, len(tr_idx), BS):
            j = tr_t[perm[i:i + BS]]
            emb = emb_all[[rows[x]["img_row"] for x in j.tolist()]].float().to(DEV)
            if VIS_DROP > 0:
                _keep = (torch.rand(emb.shape[0], device=DEV) > VIS_DROP)
                emb = emb * _keep[:, None, None]
            st = torch.from_numpy(st_norm[j.numpy()]).float().to(DEV)
            ac = torch.from_numpy(acts[j.numpy()]).float().to(DEV)
            if L4_STATE:
                loss = head(conditioning_tokens=emb, actions=ac, l4_cond=st)
            else:
                loss = head(conditioning_tokens=emb, actions=ac, state=st)
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 5.0); opt.step()
            tot += float(loss); nb += 1
        sch.step()
        if ep % 4 == 0 or ep == 1:
            met, _ = eval_head(head, va_idx)
            log(f"[train] ep={ep} loss={tot/max(1,nb):.5f} val={met}")
            if met["first_action_tcp_err_mm"] < best["val"]:
                best = {"val": met["first_action_tcp_err_mm"], "ep": ep,
                        "sd": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()},
                        "metrics": met}
    log(f"[train] best ep={best['ep']} val={best['metrics']}")
    head.load_state_dict(best["sd"]); head.to(DEV).eval()
    met_new_k1, _ = eval_head(head, va_idx, K=1)
    met_new_k4, _ = eval_head(head, va_idx, K=4)
    met_orig, _ = eval_head(head0, va_idx, K=1)
    tgt_mm = acts[va_idx][:, 0, :3] * MM_PER_UNIT
    am3 = a_mean[0, :3] * MM_PER_UNIT
    base_zero = {"first_action_axis_mae_mm": round(float(np.abs(tgt_mm).mean()), 2),
                 "first_action_tcp_err_mm": round(float(np.linalg.norm(tgt_mm, axis=-1).mean()), 2)}
    base_mean = {"first_action_axis_mae_mm": round(float(np.abs(tgt_mm - am3).mean()), 2),
                 "first_action_tcp_err_mm": round(float(np.linalg.norm(tgt_mm - am3, axis=-1).mean()), 2)}
    result = {"new_k1": met_new_k1, "new_k4": met_new_k4, "original_head": met_orig,
              "zero_action": base_zero, "mean_action": base_mean}
    log(f"[eval] {json.dumps(result)}")
    os.makedirs(OUT_DIR, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
    torch.save({"state_dict": {k: v.detach().cpu() for k, v in head.state_dict().items()},
                "stats": {"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
                          "action_mean": a_mean.tolist(), "action_std": a_std.tolist()},
                "action_space": {"delta_mm_per_unit": MM_PER_UNIT, "max_abs_unit": MAX_NORM,
                                 "target": "clip((goal_tcp - tcp)/180, ±0.25) repeated H=7; grip=skill_ctx[13]"},
                "token_pool": TOKEN_POOL,
                "l4_state": L4_STATE, "l4_state_dim": (st_dim if L4_STATE else 0),
                "meta": {"base_ckpt": CKPT, "cache": CACHE, "n_imgs": len(img_ids),
                         "rows": len(rows), "train": len(tr_idx), "val": len(va_idx),
                         "epochs": EPOCHS, "best_epoch": best["ep"],
                         "best_val": best["metrics"], "eval": result,
                         "frozen": "SmolVLA VLM+LEW frozen; fine-tuned action_model(38 tensors) + state_encoder",
                         "val_split": "control-time blocks 40, every 5th block val (same as scene models)"}},
               os.path.join(OUT_DIR, "action_model.pt"))
    json.dump({"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
               "action_space": {"delta_mm_per_unit": MM_PER_UNIT, "max_abs_unit": MAX_NORM},
               "token_pool": TOKEN_POOL, "l4_state": L4_STATE, "l4_state_dim": (st_dim if L4_STATE else 0),
               "target": "clip((goal_tcp - tcp)/180, ±0.25) repeated H=7; grip=skill_ctx[13]"},
              open(os.path.join(OUT_DIR, "state_stats.json"), "w"), indent=2, ensure_ascii=False)
    report = {"ts": time.strftime("%Y%m%d_%H%M%S"), "rows": len(rows), "train": len(tr_idx), "val": len(va_idx),
              "n_imgs": len(img_ids), "chunk_size": H, "epochs": EPOCHS, "best_epoch": best["ep"],
              "eval": result,
              "baselines_note": "original_head = 原始 SmolVLA action head on same val inputs; zero/mean = 平凡基线",
              "normalization": {"state": "z-score (train stats)", "action": "direct normalized delta (180mm/unit, ±0.25)",
                                "state_stats": {"mean_norm": round(float(np.linalg.norm(st_mean)), 3),
                                                "std_mean": round(float(st_std.mean()), 3)}},
              "elapsed_s": round(time.time() - t0, 1)}
    _j.dump(report, open(os.path.join(REPORTS, "smolvla_scene_head_report.json"), "w"), indent=2, ensure_ascii=False)
    _j.dump(report, open(os.path.join(OUT_DIR, "meta.json"), "w"), indent=2, ensure_ascii=False)
    log(f"[done] {os.path.join(OUT_DIR, 'action_model.pt')} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()

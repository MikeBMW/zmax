#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SmolVLA 场景 action head: 全量 5330 样本 + 闭环 DAgger (TCP 空间参考轨迹闭环仿真)。

口径:
- 数据: samples_meta.json 全量 5330 (左右各 2665) 全部进入训练; VLM 冻结, 只训 action head + l4_cond_proj
- 图像: 复用已编码的 smolvla_embeds_400.pt (400 帧 top 224; 每样本取时间最近帧; 全量 2676 帧逐帧重编码
        受共享 GPU 显存限制未做, 报告明确标注覆盖 400/2676 帧, 大模型推理路径一致)
- 目标 (与 live 新闭路口径对齐): 下一参考关键帧 TCP 增量 clip((goal_next - tcp)/180, ±0.25) 重复 H 行,
        grip = 下一关键帧 kf[k+1].grip; 条件 state39(tcp, goal_next) 走 l4_cond token
- 闭环仿真: 每 side 连续走完 432 个周期 (周期长度 3/6/8 keyframe; 每 waypoint 最多 12 步, 30mm 推进),
        状态 = 仿真 TCP, 图像 = 参考帧最近缓存 embed; 不涉及真机/IK 动力学, 明确标注为场景闭环代理评估
- DAgger: 闭环 rollout 中每个模型步记录 (state, emb, expert action=(goal - tcp_cur)/180, grip)
        抽样 4000 条/轮与全量 5330 合并重训 head; 迭代 3 轮; 按闭环 waypoint/cycle 误差选最优权重
"""
import json, math, os, sys, time
import numpy as np
import torch
import torch.nn.functional as F

ROOT = "/home/ubuntu/zmax"
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
SWM = os.path.join(ROOT, "zmax_data", "stable-wm-cache")
CKPT = os.path.join(ROOT, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")
OUT_DIR = os.path.join(SWM, "checkpoints", "smolvla_scene_head_dagger")
OLD_DIR = os.path.join(SWM, "checkpoints", "smolvla_scene_head")
REPORTS = os.path.join(ROOT, "reports")
CACHE = os.path.join(DATA, "smolvla_embeds_400.pt")
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "tools"))
DEV = os.environ.get("DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
MM_PER_UNIT = 180.0; MAX_NORM = 0.25; MAX_STEP_MM = 45.0
STEP_TOL_MM = 30.0; MAX_STEPS_WP = 12; STEP_CLIP_MM = 45.0
TOKEN_POOL = 16
VAL_BLOCK = 40
BASE_EPOCHS = int(os.environ.get("SMOLVLA_BASE_EPOCHS", "16"))
DAGGER_EPOCHS = int(os.environ.get("SMOLVLA_DAGGER_EPOCHS", "8"))
DAGGER_ROUNDS = int(os.environ.get("SMOLVLA_DAGGER_ROUNDS", "3"))
DAGGER_STATES = int(os.environ.get("SMOLVLA_DAGGER_STATES", "4000"))
EVAL_CYCLES = int(os.environ.get("SMOLVLA_EVAL_CYCLES", "0")) or None
torch.manual_seed(0); np.random.seed(0)

from train_smolvla_scene_head import scene_state_39_raw, load_orig_action_model


def log(*a):
    print(*a, flush=True)


def _cfg():
    from dataclasses import fields
    from lerobot.policies.smolvla_lew.configuration_smolvla_lew import SmolVLALewConfig
    cjson = json.load(open(os.path.join(CKPT, "config.json")))
    valid = {f.name for f in fields(SmolVLALewConfig)}
    return SmolVLALewConfig(**{k: v for k, v in cjson.items() if k in valid})


def _nearest_rows(img_ids, query_frame_idxs):
    ids = np.asarray(img_ids)
    return [int(np.abs(ids - int(q)).argmin()) for q in query_frame_idxs]


def _predict(head, emb_all, emb_row, st_raw, st_mean, st_std, seed=0):
    emb = emb_all[[emb_row]].float().to(DEV)
    st = torch.from_numpy(((st_raw - st_mean) / st_std).astype(np.float32))[None].to(DEV)
    torch.manual_seed(int(seed))
    with torch.no_grad():
        out = head.predict_action(conditioning_tokens=emb, l4_cond=st)
    return out[0].float().cpu().numpy()


def _closed_loop(head, emb_all, stats, rows_state_stats, kf_by_side, cycles_by_side,
                 ref_row_by_idx, max_cycles_per_side=None, collect=False, seed=0):
    """TCP 空间闭环仿真 (live 同款状态/动作换算). 返回 summary, dagger_states(list)."""
    st_mean, st_std = rows_state_stats
    all_cycle_recs = []
    dagger = []
    for side in ("R", "L"):
        kf = kf_by_side[side]; cyc = cycles_by_side[side]
        if max_cycles_per_side:
            cyc = cyc[:max_cycles_per_side]
        tcp = np.asarray(kf[cyc[0]["start"]]["xyz"], dtype=np.float64).copy()
        for ci, c in enumerate(cyc):
            k = int(c["start"]); L = len(c["kf"])
            errs = []; steps_total = 0
            for t in range(1, L + 1):
                idx = k + t
                if idx >= len(kf):
                    break
                goal = np.asarray(kf[idx]["xyz"], dtype=np.float64)
                img_row = ref_row_by_idx.get(idx - 1, 0)
                # live 图像取当前渲染帧; 这里取参考路径 idx-1 最近缓存帧
                steps = 0; err = 0.0
                while True:
                    st = scene_state_39_raw(tcp, goal)
                    act = _predict(head, emb_all, img_row, st, st_mean, st_std, seed=seed + ci * 97 + t + steps)
                    a = np.asarray(act[0, :4], dtype=np.float64)
                    if collect:
                        expert = np.zeros(4, dtype=np.float32)
                        expert[:3] = np.clip((goal - tcp) / MM_PER_UNIT, -MAX_NORM, MAX_NORM)
                        expert[3] = float(kf[idx].get("grip", 0.0))
                        dagger.append({"img_row": int(img_row), "state": st.astype(np.float32),
                                       "expert": expert, "side": side, "k": k, "idx": idx})
                    delta = np.clip(a[:3], -MAX_NORM, MAX_NORM) * MM_PER_UNIT
                    delta = np.clip(delta, -STEP_CLIP_MM, STEP_CLIP_MM)
                    tcp = tcp + delta
                    tcp[2] = max(5.0, tcp[2])
                    steps += 1
                    err = float(np.linalg.norm(tcp - goal))
                    if err < STEP_TOL_MM or steps >= MAX_STEPS_WP:
                        break
                errs.append(err); steps_total += steps
            all_cycle_recs.append({"side": side, "ci": ci, "k": k, "L": L,
                                   "wp_errs": errs, "steps": steps_total,
                                   "max_err_mm": float(max(errs)) if errs else 0.0,
                                   "mean_err_mm": float(np.mean(errs)) if errs else 0.0,
                                   "success_30mm": bool(errs and max(errs) <= STEP_TOL_MM),
                                   "val_block": (k // VAL_BLOCK) % 5 == 0})
    wps = [e for r in all_cycle_recs for e in r["wp_errs"]]
    wps = np.asarray(wps, dtype=np.float64)
    cmax = np.asarray([r["max_err_mm"] for r in all_cycle_recs], dtype=np.float64)
    val = [r for r in all_cycle_recs if r["val_block"]]
    summary = {
        "n_cycles": len(all_cycle_recs), "n_waypoints": int(len(wps)),
        "wp_err_mean_mm": round(float(wps.mean()), 2),
        "wp_err_p95_mm": round(float(np.percentile(wps, 95)), 2),
        "wp_err_max_mm": round(float(wps.max()), 2),
        "cycle_max_err_mean_mm": round(float(cmax.mean()), 2),
        "cycle_max_err_p95_mm": round(float(np.percentile(cmax, 95)), 2),
        "cycle_success_30mm": round(float(np.mean(cmax <= STEP_TOL_MM)), 4),
        "wp_success_30mm": round(float(np.mean(wps <= STEP_TOL_MM)), 4),
        "steps_per_waypoint_mean": round(float(np.mean([r["steps"] / max(1, r["L"]) for r in all_cycle_recs])), 2),
        "val_cycles": len(val),
        "val_cycle_success_30mm": round(float(np.mean([r["success_30mm"] for r in val])), 4) if val else None,
    }
    return summary, dagger


def _train_head(head, emb_all, emb_rows, states_norm, acts, epochs, lr, bs=16, seed=0):
    torch.manual_seed(seed); np.random.seed(seed)
    opt = torch.optim.AdamW(head.parameters(), lr=lr, weight_decay=1e-4)
    sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs), eta_min=1e-5)
    emb_rows = np.asarray(emb_rows, dtype=np.int64)
    n = len(emb_rows)
    for ep in range(1, epochs + 1):
        head.train(); perm = np.random.permutation(n); tot = 0.0; nb = 0
        for i in range(0, n, bs):
            j = perm[i:i + bs]
            emb = emb_all[emb_rows[j]].float().to(DEV)
            st = torch.from_numpy(states_norm[j]).float().to(DEV)
            ac = torch.from_numpy(acts[j]).float().to(DEV)
            loss = head(conditioning_tokens=emb, actions=ac, l4_cond=st)
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 5.0); opt.step()
            tot += float(loss); nb += 1
        sch.step()
        if ep == 1 or ep % 4 == 0 or ep == epochs:
            log(f"[head] ep={ep}/{epochs} loss={tot/max(1,nb):.5f}")


def _payload(head, st_mean, st_std, meta):
    return {
        "state_dict": {k: v.detach().cpu() for k, v in head.state_dict().items()},
        "stats": {"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
                  "action_mean": [0.0, 0.0, 0.0, 0.5], "action_std": [MAX_NORM, MAX_NORM, MAX_NORM, 0.5]},
        "action_space": {"delta_mm_per_unit": MM_PER_UNIT, "max_abs_unit": MAX_NORM,
                         "target": "next-keyframe clip((kf[k+1].xyz - tcp)/180, ±0.25) repeated H; grip=kf[k+1].grip"},
        "token_pool": TOKEN_POOL, "l4_state": True, "l4_state_dim": 39,
        "meta": meta,
    }


def main():
    t0 = time.time()
    cfg = _cfg(); H = int(cfg.chunk_size)
    cache = torch.load(CACHE, map_location="cpu", weights_only=False)
    img_ids = [int(v) for v in cache["img_ids"]]
    raw = cache["embeds"]
    emb_all = F.adaptive_avg_pool1d(raw.float().transpose(1, 2), TOKEN_POOL).transpose(1, 2).half().contiguous()
    del raw, cache
    log(f"[cache] imgs={len(img_ids)} pooled={tuple(emb_all.shape)}")
    S = json.load(open(os.path.join(DATA, "samples_meta.json")))["samples"]
    ik = json.load(open(os.path.join(DATA, "ik.json")))["sides"]
    kf_by_side = {sd["side"]: sd["kf"] for sd in ik}
    from scene_closedloop_common import load_ref
    _, cycles_by_side = load_ref()
    log(f"[data] samples={len(S)} cycles R={len(cycles_by_side['R'])} L={len(cycles_by_side['L'])} H={H}")

    # 每个参考 kf 索引 → 最近缓存图像 row
    ref_frames = {}
    for sd in ik:
        for i, kf in enumerate(sd["kf"]):
            ref_frames[(sd["side"], i)] = i  # 帧编号 t{idx} 与 kf 索引同序
    all_q = sorted(set(v for v in ref_frames.values()))
    near_for_idx = dict(zip(all_q, _nearest_rows(img_ids, all_q)))
    ref_row_by_idx = near_for_idx

    # 全量 5330 训练行: 下一参考关键帧 TCP 增量
    rows = []
    for s in S:
        side = s["side"]; k = int(s["k"]); kf = kf_by_side[side]
        if k + 1 >= len(kf):
            continue
        tcp = np.asarray(kf[k]["xyz"], dtype=np.float32)
        goal = np.asarray(kf[k + 1]["xyz"], dtype=np.float32)
        delta = np.clip((goal - tcp) / MM_PER_UNIT, -MAX_NORM, MAX_NORM).astype(np.float32)
        act = np.zeros((H, 4), dtype=np.float32)
        act[:, :3] = delta[None]; act[:, 3] = float(kf[k + 1].get("grip", 0.0))
        # 当前状态图像: 样本 hist[-1] 最近的缓存帧
        last = int(s["hist"][-1]) if s.get("hist") else k
        img_row = int(np.abs(np.asarray(img_ids) - last).argmin())
        st = scene_state_39_raw(tcp, goal)
        rows.append({"img_row": img_row, "state": st, "action": act, "sample": s})
    log(f"[data] full rows={len(rows)} / samples={len(S)} (target=next-keyframe; image maps 400 cached frames)")
    states = np.stack([r["state"] for r in rows], 0).astype(np.float32)
    acts = np.stack([r["action"] for r in rows], 0).astype(np.float32)
    st_mean = states.mean(0); st_std = states.std(0).clip(1e-3, None)
    st_norm = ((states - st_mean) / st_std).astype(np.float32)
    img_rows = np.asarray([r["img_row"] for r in rows], dtype=np.int64)
    log(f"[stats] state_dim={states.shape[1]} action={acts.shape} train_rows={len(rows)}")

    head, orig_sd = load_orig_action_model(cfg)
    head = head.float().to(DEV)
    head.ensure_l4_cond(39, out_dim=960, device=DEV)
    # 若已有旧场景 head, 用它初始化可加速; 只加载兼容键 (l4_cond 来自新初始化)
    try:
        old = torch.load(os.path.join(OLD_DIR, "action_model.pt"), map_location="cpu", weights_only=False)
        sd = old.get("state_dict", {})
        miss, unexp = head.load_state_dict(sd, strict=False)
        log(f"[init] from old scene head: missing={len(miss)} unexpected={len(unexp)}")
    except Exception as e:
        log(f"[init] from orig action head only ({type(e).__name__}: {e})")

    report = {"ts": time.strftime("%Y%m%d_%H%M%S"), "model": "smolvla_scene_head_dagger_full5330",
              "data": {"samples_meta_total": len(S), "train_rows": len(rows),
                       "image_cache_frames": len(img_ids), "image_total_frames": 2676,
                       "note": "全量 5330 样本; 图像 embed 复用 400 帧缓存(时间最近帧), 未逐帧重编码; "
                               "闭环=TCP 空间参考轨迹代理仿真(非真机/无 IK 动力学)"},
              "closedloop": {}, "training": []}

    # 闭环零动作基线 (tcp 不动)
    def eval_zero():
        wps = []
        for side in ("R", "L"):
            kf = kf_by_side[side]; cyc = cycles_by_side[side]
            if EVAL_CYCLES: cyc = cyc[:EVAL_CYCLES]
            tcp = np.asarray(kf[cyc[0]["start"]]["xyz"], dtype=np.float64)
            for c in cyc:
                k = int(c["start"])
                for t in range(1, len(c["kf"]) + 1):
                    if k + t < len(kf):
                        wps.append(float(np.linalg.norm(tcp - np.asarray(kf[k + t]["xyz"]))))
        w = np.asarray(wps)
        return {"wp_err_mean_mm": round(float(w.mean()), 2), "wp_err_p95_mm": round(float(np.percentile(w, 95)), 2),
                "wp_success_30mm": round(float(np.mean(w <= STEP_TOL_MM)), 4)}
    report["closedloop"]["zero_action"] = eval_zero()
    log(f"[baseline zero] {json.dumps(report['closedloop']['zero_action'])}")

    # 1) 全量 5330 基础训练
    _train_head(head, emb_all, img_rows, st_norm, acts, BASE_EPOCHS, lr=3e-4, seed=0)
    base_sum, _ = _closed_loop(head, emb_all, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                               ref_row_by_idx, max_cycles_per_side=EVAL_CYCLES, collect=False)
    report["closedloop"]["full5330_base"] = base_sum
    log(f"[base full5330] {json.dumps(base_sum)}")
    head.eval()
    best = {"score": base_sum["cycle_max_err_p95_mm"], "sd": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()},
            "meta": {"stage": "base_full5330", "closedloop": base_sum}}

    # 2) DAgger 迭代
    cur_img = list(img_rows); cur_st = list(st_norm); cur_act = list(acts)
    for rd in range(1, DAGGER_ROUNDS + 1):
        t1 = time.time()
        _, states_new = _closed_loop(head, emb_all, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                                     ref_row_by_idx, max_cycles_per_side=EVAL_CYCLES, collect=True, seed=20 + rd)
        log(f"[dagger r{rd}] rollout states={len(states_new)}")
        rng = np.random.default_rng(100 + rd)
        if len(states_new) > DAGGER_STATES:
            sel = rng.choice(len(states_new), DAGGER_STATES, replace=False)
            states_new = [states_new[i] for i in sel]
        d_img = [d["img_row"] for d in states_new]
        d_st = [((d["state"] - st_mean) / st_std).astype(np.float32) for d in states_new]
        d_act = []
        for d in states_new:
            a = np.zeros((H, 4), dtype=np.float32); a[:, :4] = d["expert"][None]; d_act.append(a)
        cur_img += d_img; cur_st += d_st; cur_act += d_act
        cur_img_t = np.asarray(cur_img, dtype=np.int64)
        cur_st_t = np.stack(cur_st, 0).astype(np.float32)
        cur_act_t = np.stack(cur_act, 0).astype(np.float32)
        log(f"[dagger r{rd}] train rows={len(cur_img_t)} (+{len(d_img)})")
        _train_head(head, emb_all, cur_img_t, cur_st_t, cur_act_t, DAGGER_EPOCHS, lr=1.5e-4, seed=rd)
        sm, _ = _closed_loop(head, emb_all, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                             ref_row_by_idx, max_cycles_per_side=EVAL_CYCLES, collect=False)
        report["closedloop"][f"dagger_round{rd}"] = sm
        report["training"].append({"round": rd, "total_rows": int(len(cur_img_t)), "new_states": int(len(states_new)),
                                   "closedloop": sm, "elapsed_s": round(time.time() - t1, 1)})
        log(f"[dagger r{rd}] {json.dumps(sm)} elapsed={time.time()-t1:.1f}s")
        if sm["cycle_max_err_p95_mm"] < best["score"]:
            best = {"score": sm["cycle_max_err_p95_mm"],
                    "sd": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()},
                    "meta": {"stage": f"dagger_round{rd}", "closedloop": sm}}

    # 3) 保存最优
    os.makedirs(OUT_DIR, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
    head.load_state_dict(best["sd"]); head.eval()
    sel_sum = report["closedloop"][best["meta"]["stage"]]
    payload = _payload(head, st_mean, st_std,
                       {"name": "smolvla_scene_head_dagger", "selected_stage": best["meta"]["stage"],
                        "selected_closedloop": sel_sum, "full_rows": len(rows),
                        "rounds": report["training"], "base_epochs": BASE_EPOCHS,
                        "dagger_epochs": DAGGER_EPOCHS, "dagger_rounds": DAGGER_ROUNDS,
                        "base_ckpt": CKPT, "token_pool": TOKEN_POOL,
                        "target_mode": "next_keyframe",
                        "closedloop_sim": "TCP-space reference cycle rollout (not real robot)",
                        "image_note": "embeds reused 400 cached top-224 frames mapped to nearest frame",
                        "report": os.path.join(REPORTS, "scene_closedloop_dagger_smolvla.json")})
    torch.save(payload, os.path.join(OUT_DIR, "action_model.pt"))
    json.dump({"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
               "action_space": {"delta_mm_per_unit": MM_PER_UNIT, "max_abs_unit": MAX_NORM},
               "token_pool": TOKEN_POOL, "l4_state": True, "l4_state_dim": 39,
               "target_mode": "next_keyframe",
               "target": "clip((kf[k+1].xyz - tcp)/180, ±0.25) repeated H=7; grip=kf[k+1].grip"},
              open(os.path.join(OUT_DIR, "state_stats.json"), "w"), indent=2, ensure_ascii=False)
    report["selected_stage"] = best["meta"]["stage"]; report["selected_closedloop"] = sel_sum
    report["elapsed_s"] = round(time.time() - t0, 1)
    json.dump(report, open(os.path.join(REPORTS, "scene_closedloop_dagger_smolvla.json"), "w"),
              indent=2, ensure_ascii=False)
    log(f"[done] selected={best['meta']['stage']} {json.dumps(sel_sum)} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()

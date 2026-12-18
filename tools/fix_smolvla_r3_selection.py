#!/usr/bin/env python3
"""r3 重训补丁: 从已保存 r2 head 出发, 用 base5330 + r3 闭环采集状态 (4000 上限) 做一轮 DAgger;
因为第一轮脚本按 p95 选模误选了 r2 (r3 的 success/mean 都更好)。"""
import json, os, sys, time
import numpy as np, torch
sys.path.insert(0, "/home/ubuntu/zmax/tools"); sys.path.insert(0, "/home/ubuntu/zmax/src")
import train_smolvla_full_dagger as T

ROOT = T.ROOT; DATA = T.DATA; OUT = T.OUT_DIR
cfg = T._cfg(); H = int(cfg.chunk_size)
cache = torch.load(T.CACHE, map_location="cpu", weights_only=False)
img_ids = [int(v) for v in cache["img_ids"]]
import torch.nn.functional as F
raw = cache["embeds"]
emb_all = F.adaptive_avg_pool1d(raw.float().transpose(1, 2), T.TOKEN_POOL).transpose(1, 2).half().contiguous()
del raw, cache
S = json.load(open(os.path.join(DATA, "samples_meta.json")))["samples"]
ik = json.load(open(os.path.join(DATA, "ik.json")))["sides"]
kf_by_side = {sd["side"]: sd["kf"] for sd in ik}
from scene_closedloop_common import load_ref
_, cycles_by_side = load_ref()
all_q = list(range(2676))
near = dict(zip(all_q, T._nearest_rows(img_ids, all_q)))
ref_row_by_idx = near

old = torch.load(os.path.join(OUT, "action_model.pt"), map_location="cpu", weights_only=False)
st_mean = np.asarray(old["stats"]["state_mean"], np.float32)
st_std = np.asarray(old["stats"]["state_std"], np.float32)
head, _ = T.load_orig_action_model(cfg)
head = head.float().to(T.DEV)
head.ensure_l4_cond(39, out_dim=960, device=T.DEV)
head.load_state_dict(old["state_dict"], strict=True)
head.eval()
log = T.log

rows = []
for s in S:
    side = s["side"]; k = int(s["k"]); kf = kf_by_side[side]
    if k + 1 >= len(kf): continue
    tcp = np.asarray(kf[k]["xyz"], np.float32); goal = np.asarray(kf[k + 1]["xyz"], np.float32)
    delta = np.clip((goal - tcp) / T.MM_PER_UNIT, -T.MAX_NORM, T.MAX_NORM).astype(np.float32)
    act = np.zeros((H, 4), np.float32); act[:, :3] = delta[None]; act[:, 3] = float(kf[k + 1].get("grip", 0.0))
    last = int(s["hist"][-1]) if s.get("hist") else k
    img_row = int(np.abs(np.asarray(img_ids) - last).argmin())
    rows.append({"img_row": img_row, "state": T.scene_state_39_raw(tcp, goal), "action": act})
base_img = np.asarray([r["img_row"] for r in rows], np.int64)
base_st = np.stack([r["state"] for r in rows], 0).astype(np.float32)
base_stn = ((base_st - st_mean) / st_std).astype(np.float32)
base_act = np.stack([r["action"] for r in rows], 0).astype(np.float32)
r2_sum, _ = T._closed_loop(head, emb_all, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                           ref_row_by_idx, max_cycles_per_side=72, collect=False, seed=0)
log("[r2 check] " + json.dumps(r2_sum))
t1 = time.time()
_, states_new = T._closed_loop(head, emb_all, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                               ref_row_by_idx, max_cycles_per_side=72, collect=True, seed=23)
rng = np.random.default_rng(103)
if len(states_new) > T.DAGGER_STATES:
    sel = rng.choice(len(states_new), T.DAGGER_STATES, replace=False)
    states_new = [states_new[i] for i in sel]
log(f"[r3retry] states={len(states_new)}")
d_img = [d["img_row"] for d in states_new]
d_st = [((d["state"] - st_mean) / st_std).astype(np.float32) for d in states_new]
d_act = []
for d in states_new:
    a = np.zeros((H, 4), np.float32); a[:, :4] = d["expert"][None]; d_act.append(a)
imgs = np.concatenate([base_img, np.asarray(d_img, np.int64)], 0)
sts = np.stack(list(base_stn) + d_st, 0).astype(np.float32)
acts = np.concatenate([base_act, np.stack(d_act, 0).astype(np.float32)], 0)
T._train_head(head, emb_all, imgs, sts, acts, 8, lr=1.5e-4, seed=3)
new_sum, _ = T._closed_loop(head, emb_all, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                            ref_row_by_idx, max_cycles_per_side=72, collect=False, seed=0)
log("[r3retry] " + json.dumps(new_sum) + f" elapsed={time.time()-t1:.1f}s")
best = ("r3retry", new_sum) if (new_sum["cycle_success_30mm"] > r2_sum["cycle_success_30mm"] and
                                new_sum["wp_err_mean_mm"] <= r2_sum["wp_err_mean_mm"] + 5) else ("r2", r2_sum)
if best[0] == "r3retry":
    meta = json.load(open(os.path.join(OUT, "action_model.pt"), encoding="utf-8")) if False else old.get("meta", {})
    payload = T._payload(head, st_mean, st_std, {
        **meta, "selected_stage": "dagger_round3_retry",
        "selected_closedloop": new_sum, "r2_closedloop": r2_sum, "r3_retry_rows": int(len(imgs)),
        "selection_note": "r3_retry selected by closed-loop success + mean err; original r3 lost due p95 selection bug"})
    torch.save(payload, os.path.join(OUT, "action_model.pt"))
    rep = json.load(open(os.path.join(T.REPORTS, "scene_closedloop_dagger_smolvla.json"), encoding="utf-8"))
    rep["closedloop"]["dagger_round3_retry"] = new_sum
    rep["selected_stage"] = "dagger_round3_retry"; rep["selected_closedloop"] = new_sum
    json.dump(rep, open(os.path.join(T.REPORTS, "scene_closedloop_dagger_smolvla.json"), "w"), indent=2, ensure_ascii=False)
log("[done] selected=" + best[0])

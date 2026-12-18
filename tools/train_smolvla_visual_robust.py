#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SmolVLA 场景 head 视觉鲁棒强化: 在全量5330+DAgger 状态上做 visual-token dropout 微调
(训练时随机把视觉 token 替换成 零/训练域均值/打乱帧, 逼 action head 依赖 l4_cond 状态),
使真实浏览器渲染差异 / 缓存视觉条件不再影响动作, 并可用固定均值视觉 token 走快路径。
"""
import json, os, sys, time, numpy as np, torch
import torch.nn.functional as F
sys.path.insert(0, "/home/ubuntu/zmax/tools"); sys.path.insert(0, "/home/ubuntu/zmax/src")
import train_smolvla_full_dagger as T
from scene_closedloop_common import load_ref

ROOT = T.ROOT; DATA = T.DATA; OUT = T.OUT_DIR
torch.manual_seed(7); np.random.seed(7)
log = T.log
cfg = T._cfg(); H = int(cfg.chunk_size)
cache = torch.load(T.CACHE, map_location="cpu", weights_only=False)
img_ids = [int(v) for v in cache["img_ids"]]
raw = cache["embeds"]
emb_all = F.adaptive_avg_pool1d(raw.float().transpose(1, 2), T.TOKEN_POOL).transpose(1, 2).half().contiguous()
del raw, cache
S = json.load(open(os.path.join(DATA, "samples_meta.json")))["samples"]
ik = json.load(open(os.path.join(DATA, "ik.json")))["sides"]
kf_by_side = {sd["side"]: sd["kf"] for sd in ik}
_, cycles_by_side = load_ref()
ref_row_by_idx = dict(zip(range(2676), T._nearest_rows(img_ids, range(2676))))

old_path = os.path.join(OUT, "action_model.pt")
old = torch.load(old_path, map_location="cpu", weights_only=False)
st_mean = np.asarray(old["stats"]["state_mean"], np.float32)
st_std = np.asarray(old["stats"]["state_std"], np.float32)
head, _ = T.load_orig_action_model(cfg)
head = head.float().to(T.DEV); head.ensure_l4_cond(39, out_dim=960, device=T.DEV)
head.load_state_dict(old["state_dict"], strict=True); head.eval()

# 全量 5330 base rows
rows = []
for s in S:
    side = s["side"]; k = int(s["k"]); kf = kf_by_side[side]
    if k + 1 >= len(kf): continue
    tcp = np.asarray(kf[k]["xyz"], np.float32); goal = np.asarray(kf[k + 1]["xyz"], np.float32)
    delta = np.clip((goal - tcp) / T.MM_PER_UNIT, -T.MAX_NORM, T.MAX_NORM).astype(np.float32)
    act = np.zeros((H, 4), np.float32); act[:, :3] = delta[None]; act[:, 3] = float(kf[k + 1].get("grip", 0.0))
    last = int(s["hist"][-1]) if s.get("hist") else k
    img_row = int(np.abs(np.asarray(img_ids) - last).argmin())
    st = T.scene_state_39_raw(tcp, goal)
    rows.append({"img_row": img_row, "state": st, "action": act})
base_img = np.asarray([r["img_row"] for r in rows], np.int64)
base_st = np.stack([r["state"] for r in rows], 0).astype(np.float32)
base_stn = ((base_st - st_mean) / st_std).astype(np.float32)
base_act = np.stack([r["action"] for r in rows], 0).astype(np.float32)
log(f"[data] base rows={len(rows)}")

# 现模型闭环采集 DAgger 状态
_, states_new = T._closed_loop(head, emb_all, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                               ref_row_by_idx, max_cycles_per_side=72, collect=True, seed=31)
rng = np.random.default_rng(777)
if len(states_new) > 4000:
    sel = rng.choice(len(states_new), 4000, replace=False)
    states_new = [states_new[i] for i in sel]
d_img = [d["img_row"] for d in states_new]
d_st = [((d["state"] - st_mean) / st_std).astype(np.float32) for d in states_new]
d_act = []
for d in states_new:
    a = np.zeros((H, 4), np.float32); a[:, :4] = d["expert"][None]; d_act.append(a)
imgs = np.concatenate([base_img, np.asarray(d_img, np.int64)], 0)
sts = np.stack(list(base_stn) + d_st, 0).astype(np.float32)
acts = np.concatenate([base_act, np.stack(d_act, 0).astype(np.float32)], 0)
log(f"[data] total rows={len(imgs)} (base + {len(states_new)} dagger states)")

mean_emb = emb_all.float().mean(0, keepdim=True)  # [1,16,960]
zero_emb = torch.zeros_like(mean_emb)

def eval_modes(emb_override, tag, n_cyc=72):
    s, _ = T._closed_loop(head, emb_override, None, (st_mean, st_std), kf_by_side, cycles_by_side,
                          ref_row_by_idx, max_cycles_per_side=n_cyc, collect=False, seed=0)
    log(f"[eval {tag}] {json.dumps(s)}")
    return s

s_before = eval_modes(emb_all, "before_actual", 72)
s_before_zero = eval_modes(torch.zeros_like(emb_all), "before_zero", 72)

# 视觉 token dropout 微调
epochs = int(os.environ.get("ROBUST_EPOCHS", "10")); bs = 16; lr = 2e-4
opt = torch.optim.AdamW(head.parameters(), lr=lr, weight_decay=1e-4)
sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs, eta_min=1e-5)
n = len(imgs)
for ep in range(1, epochs + 1):
    head.train(); perm = np.random.permutation(n); tot = 0.0; nb = 0
    for i in range(0, n, bs):
        j = perm[i:i + bs]
        emb = emb_all[imgs[j]].float().to(T.DEV)
        B = emb.shape[0]
        # 视觉 token 增强: real 0.30 / zero 0.35 / mean 0.20 / shuffle 0.15
        u = torch.rand(B, device=emb.device)
        mean_b = mean_emb.to(emb.device)
        zero_b = zero_emb.to(emb.device)
        perm_b = torch.randperm(B, device=emb.device)
        shuf_b = emb[perm_b]
        e_new = torch.where((u < 0.30)[:, None, None], emb,
                torch.where((u < 0.65)[:, None, None], zero_b,
                torch.where((u < 0.85)[:, None, None], mean_b, shuf_b)))
        st = torch.from_numpy(sts[j]).float().to(T.DEV)
        ac = torch.from_numpy(acts[j]).float().to(T.DEV)
        loss = head(conditioning_tokens=e_new, actions=ac, l4_cond=st)
        opt.zero_grad(set_to_none=True); loss.backward()
        torch.nn.utils.clip_grad_norm_(head.parameters(), 5.0); opt.step()
        tot += float(loss); nb += 1
    sch.step()
    log(f"[train] ep={ep}/{epochs} loss={tot/max(1,nb):.5f}")

head.eval()
out = {}
out["before_actual"] = s_before; out["before_zero"] = s_before_zero
out["after_actual"] = eval_modes(emb_all, "after_actual", 72)
out["after_zero"] = eval_modes(torch.zeros_like(emb_all), "after_zero", 72)
out["after_mean"] = eval_modes(mean_emb.expand_as(emb_all).contiguous(), "after_mean", 72)

ok = (out["after_zero"]["cycle_success_30mm"] >= max(0.75, out["before_actual"]["cycle_success_30mm"] - 0.05)
      and out["after_actual"]["cycle_success_30mm"] >= max(0.75, out["before_actual"]["cycle_success_30mm"] - 0.05))
if ok:
    import shutil
    if not os.path.exists(os.path.join(OUT, "action_model_r2_backup.pt")):
        shutil.copy2(old_path, os.path.join(OUT, "action_model_r2_backup.pt"))
    meta = old.get("meta", {})
    payload = T._payload(head, st_mean, st_std, {
        **meta, "selected_stage": "dagger_round2_visual_robust",
        "selected_closedloop": out["after_actual"], "robust_zero_closedloop": out["after_zero"],
        "robust_eval": out, "robust_note": "visual-token dropout(real/zero/mean/shuffle) 微调; 零/均值视觉条件闭环同样可用",
        "dagger_rows_added": len(states_new), "robust_epochs": epochs})
    torch.save(payload, old_path)
    rep = json.load(open(os.path.join(T.REPORTS, "scene_closedloop_dagger_smolvla.json"), encoding="utf-8"))
    rep["visual_robust"] = out
    rep["selected_stage"] = "dagger_round2_visual_robust"
    rep["selected_closedloop"] = out["after_actual"]
    json.dump(rep, open(os.path.join(T.REPORTS, "scene_closedloop_dagger_smolvla.json"), "w"), indent=2, ensure_ascii=False)
    log("[saved] robust model deployed payload")
else:
    log("[keep] robust does not meet gate, keep r2; out=" + json.dumps(out))
log("[done]")

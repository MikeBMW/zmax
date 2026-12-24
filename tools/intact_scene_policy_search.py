#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""INTACT 场景策略自动搜索 (不覆盖线上权重, 只评估候选并落盘台账).

在完整教师轨迹 (含上料 + 上料翻面) 上, 用 episode 留出验证集搜索 INTACT 动作头
LoRA 训练策略: 学习率 / epoch / 关节组损失权重. 选择指标: val 动作 MAE(deg)
(同口径越低越好), 并同时记录 grip_acc / loss 曲线. 输出:
  <data>/intact_policy_search_<ts>.json
  <data>/intact_policy_search.jsonl

用法 (550C):
  /home/intel/gsxpu-venv/bin/python tools/intact_scene_policy_search.py \
     --root /home/intel/zmax_550c --data /home/intel/zmax_550c/zmax_data/scene_student \
     --model-root /home/intel/zmax_models --max-samples 1500
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time

import numpy as np


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/home/intel/zmax_550c")
    ap.add_argument("--data", default="/home/intel/zmax_550c/zmax_data/scene_student")
    ap.add_argument("--model-root", default="/home/intel/zmax_models")
    ap.add_argument("--max-samples", type=int, default=1500)
    ap.add_argument("--lr", default="4e-4,8e-4,1.2e-3")
    ap.add_argument("--epochs", default="12,16")
    args = ap.parse_args()
    root, data_dir, model_root = args.root, args.data, args.model_root
    tools = os.path.join(root, "tools")
    for p in (tools, os.path.join(model_root, "pylibs"), os.path.join(model_root, "tools"),
              os.path.join(model_root, "src")):
        if p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)
    import torch
    import torch.nn.functional as F
    import student_learn_scene as sl

    swm = os.path.join(model_root, "zmax_data", "stable-wm-cache")
    os.environ["STABLEWM_HOME"] = swm
    irepo = os.path.join(model_root, "external", "INTACT-JEPA")
    os.environ["INTACT_REPO"] = irepo if os.path.isdir(irepo) else irepo
    os.environ["INTACT_RUNTIME"] = "root"
    pp = os.pathsep.join([os.path.join(model_root, "pylibs"), os.path.join(model_root, "tools"),
                          os.path.join(model_root, "src")])
    os.environ.setdefault("PYTHONPATH", pp)

    t0 = time.time()
    ts = time.strftime("%Y%m%d_%H%M%S")
    log = lambda m: print("[search %s] %s" % (time.strftime("%H:%M:%S"), m), flush=True)

    max_rows = max(8, min(2000, int(args.max_samples)))
    rows = sl.load_teacher_rows(data_dir, "R", max_rows=max_rows)
    if not rows:
        raise RuntimeError("右臂教师样本为 0")
    log("rows=%d (max_rows=%d)" % (len(rows), max_rows))
    status_path = os.path.join(data_dir, "policy_search_status.json")
    cache = sl._encode_images(root, model_root, data_dir, "intact", [r["img_a"] for r in rows], status_path)
    z_t = torch.tensor(np.stack([cache[r["img_a"]] for r in rows], 0), dtype=torch.float32)
    z_g = z_t.clone()
    acts = np.zeros((len(rows), 1, 8), dtype=np.float32)
    prev_a = np.zeros((len(rows), 8), dtype=np.float32)
    skill = np.zeros((len(rows), 24), dtype=np.float32)
    for i, r in enumerate(rows):
        dq = np.asarray(r["q_b"], np.float32) - np.asarray(r["q_a"], np.float32)
        acts[i, 0, :6] = dq
        acts[i, 0, 6] = float(r["grip_b"])
        dq_prev = np.asarray(r["q_a"], np.float32) - np.asarray(r["q_prev"], np.float32)
        prev_a[i, :6] = dq_prev
        prev_a[i, 6] = float(r["grip_a"])
        q0 = np.asarray(r["q_a"], np.float32) / math.pi
        skill[i, :6] = q0
        skill[i, 6:12] = q0
        skill[i, 12] = float(r["grip_a"])
        skill[i, 13] = float(r["grip_a"])
        skill[i, 14] = 1.0
        skill[i, 15] = float(r["progress"])
    acts_t = torch.from_numpy(acts)
    prev_t = torch.from_numpy(prev_a)
    skill_t = torch.from_numpy(skill)
    tr_idx, va_idx, split_note = sl._split_rows(rows)
    log("split=%s train=%d val=%d" % (split_note, len(tr_idx), len(va_idx)))
    dev = sl._pick_device(torch)
    sys.modules.pop("intact_inproc", None)
    import intact_inproc
    import lora_inject as li
    rt = intact_inproc.get_runtime(ckpt="intact_scene_vit_r", device=dev)
    model = rt.model.to(dev)
    if hasattr(model, "float"):
        model = model.float()

    def actor_forward(zt, zg, pa, sk):
        prev_emb = model.action_encoder(pa.unsqueeze(1))
        mean, log_std = model.intent_actor(zt.unsqueeze(1), (zg - zt).unsqueeze(1),
                                           prev_emb, sk.unsqueeze(1))
        return mean[:, 0], log_std[:, 0]

    def metrics(idx):
        model.eval()
        with torch.no_grad():
            zt = z_t[idx].to(dev)
            zg = z_g[idx].to(dev)
            pa = prev_t[idx].to(dev)
            sk = skill_t[idx].to(dev)
            ac = acts_t[idx].to(dev)
            mean, _ = actor_forward(zt, zg, pa, sk)
            mae_deg = float((torch.abs(mean[:, :6] - ac[:, 0, :6]).mean() * 180.0 / math.pi).cpu())
            per_j = (torch.abs(mean[:, :6] - ac[:, 0, :6]).mean(dim=0) * 180.0 / math.pi).cpu().tolist()
            gacc = float(((mean[:, 6] > 0.5).float() == (ac[:, 0, 6] > 0.5).float()).float().mean().cpu())
        return {"mae_deg": round(mae_deg, 3), "grip_acc": round(gacc, 4),
                "per_joint_deg": [round(float(v), 2) for v in per_j]}

    before = metrics(va_idx)
    log("val_before=%s dev=%s" % (before, dev))
    model.train()
    lora_info = li.inject_lora(model, targets=["intent_actor", "action_encoder"], r=8, alpha=16,
                               dropout=0.05, verbose=True)
    init_sd = {k: v.detach().cpu().clone() for k, v in li.lora_state_dict(model).items()}
    lora_params = [p for p in model.parameters() if p.requires_grad]
    lrs = [float(x) for x in str(args.lr).split(",") if x.strip()]
    eps_list = [int(x) for x in str(args.epochs).split(",") if x.strip()]
    tr_t = torch.tensor(tr_idx, dtype=torch.long)
    bs = max(2, min(16, len(tr_idx)))
    results = []
    out_jsonl = os.path.join(data_dir, "intact_policy_search.jsonl")
    for lr in lrs:
        for epochs in eps_list:
            li.load_lora_state_dict(model, {k: v.clone() for k, v in init_sd.items()})
            opt = torch.optim.AdamW(lora_params, lr=lr, weight_decay=2e-2)
            best = {"val_mae": before["mae_deg"], "ep": 0, "metrics": before, "loss": None}
            curve = []
            for ep in range(1, epochs + 1):
                model.train()
                perm = torch.randperm(len(tr_idx))
                tot, nb = 0.0, 0
                for k in range(0, len(tr_idx), bs):
                    j = tr_t[perm[k:k + bs]]
                    zt = z_t[j.numpy()].to(dev)
                    zg = z_g[j.numpy()].to(dev)
                    pa = prev_t[j.numpy()].to(dev)
                    sk = skill_t[j.numpy()].to(dev)
                    ac = acts_t[j.numpy()].to(dev)
                    mean, _ = actor_forward(zt, zg, pa, sk)
                    loss = F.mse_loss(mean[:, :7], ac[:, 0, :7])
                    opt.zero_grad(set_to_none=True)
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(lora_params, 5.0)
                    opt.step()
                    tot += float(loss.detach()); nb += 1
                avg = tot / max(1, nb)
                curve.append(round(avg, 6))
                if ep == 1 or ep % 4 == 0 or ep == epochs:
                    met = metrics(va_idx)
                    if met["mae_deg"] < best["val_mae"]:
                        best = {"val_mae": met["mae_deg"], "ep": ep, "metrics": met, "loss": round(avg, 6)}
            rec = {"lr": lr, "epochs": epochs, "lora_r": 8, "before": before,
                   "best": best, "after": metrics(va_idx), "curve": curve}
            results.append(rec)
            with open(out_jsonl, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": ts, **rec}, ensure_ascii=False) + "\n")
            log("cand lr=%.2e epochs=%d -> best_mae=%.3f (ep=%d) after=%s" % (
                lr, epochs, best["val_mae"], best["ep"], rec["after"]))
    results_sorted = sorted(results, key=lambda r: (r["best"]["val_mae"], -r["best"]["metrics"]["grip_acc"]))
    best = results_sorted[0] if results_sorted else None
    rep = {"ok": True, "ts": ts, "rows": len(rows), "split": split_note, "device": dev,
           "before": before, "lora_injected": lora_info.get("injected"), "elapsed_s": round(time.time() - t0, 1),
           "best": best, "candidates": results, "note": "仅搜索评估, 未覆盖线上权重"}
    out = os.path.join(data_dir, "intact_policy_search_%s.json" % ts)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    log("BEST %s -> %s" % (out, json.dumps({"lr": best["lr"], "epochs": best["epochs"],
                                              "mae": best["best"]["val_mae"]}, ensure_ascii=False) if best else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

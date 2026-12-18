#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端验证 /space/model/api/intact/chain/flow: 真实场景样本 (图+skill+prev) → 服务内 INTACT ViT 编码 → manifold6 → DiT → 动作块."""
import json, math, os, sys, time, urllib.request
import numpy as np
ROOT = "/home/ubuntu/zmax"
sys.path.insert(0, os.path.join(ROOT, "tools"))
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
meta = json.load(open(os.path.join(DATA, "samples_meta.json")))
S = meta["samples"]
val_idx = [i for i, s in enumerate(S) if (s["k"] // 40) % 5 == 0]
rng = np.random.RandomState(0)
pick = sorted(rng.choice(val_idx, size=min(30, len(val_idx)), replace=False).tolist())
def wrap(x): return (x + math.pi) % (2 * math.pi) - math.pi
errs_chunk, errs_integ, errs_traj, gacc = [], [], [], []
srv_t = []
for j, i in enumerate(pick):
    s = S[i]
    hist = [f"{DATA}/images/t{int(x):05d}.jpg" for x in s["hist"]]
    goal = f"{DATA}/images/t{int(s['goal']):05d}.jpg"
    body = {"scene_input": {"hist": hist, "goal": goal, "skill_ctx": s["skill_ctx"],
                            "prev_action": s["prev_action"], "q0": s["q0"]},
            "steps": 16, "seed": 0, "n_samples": 8, "q0": s["q0"]}
    req = urllib.request.Request("http://127.0.0.1:8888/space/model/api/intact/chain/flow",
                                 data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read().decode())
    srv_t.append((time.time() - t0) * 1000)
    if not d.get("ok"):
        print("FAIL", i, d.get("reason")); continue
    chunk = np.asarray(d["action_chunk"], np.float32)  # [H,8]
    tgt = np.asarray(s["actions"], np.float32)
    pred_q = np.asarray(d["q_target_pred"], np.float32)
    qg = np.asarray(s["q_goal"], np.float32)
    errs_chunk.append(np.degrees(np.abs(chunk[:, :6] - tgt[:, :6])))
    errs_integ.append(np.degrees(np.abs(wrap(pred_q - qg))))
    errs_traj.append(np.degrees(np.abs(np.cumsum(chunk[:, :6], 0) - np.cumsum(tgt[:, :6], 0))))
    gacc.append(((chunk[:, 6] > 0.5).astype(float) == (tgt[:, 6] > 0.5).astype(float)).mean())
    if j < 3:
        print(f"[sample {i}] k={s['k']} side={s['side']} ms={d.get('ms')} action={np.round(chunk[0],4).tolist()} "
              f"q_target_pred={np.round(pred_q,3).tolist()} q_goal={np.round(qg,3).tolist()} cond_source={d.get('cond_source')[:40]}")
ec = np.stack(errs_chunk); ei = np.stack(errs_integ); et = np.stack(errs_traj)
print(json.dumps({"n": len(ec), "service_ms_mean": round(float(np.mean(srv_t)), 1),
                  "chunk_mae_deg": round(float(ec.mean()), 2),
                  "integrated_q_err_deg": round(float(ei.mean()), 2),
                  "traj_mae_deg": round(float(et.mean()), 2),
                  "grip_acc": round(float(np.mean(gacc)), 4),
                  "per_joint_chunk_mae_deg": [round(float(x), 2) for x in ec.mean(axis=(0, 1))],
                  "per_joint_integ_deg": [round(float(x), 2) for x in ei.mean(axis=0)]}, ensure_ascii=False, indent=1))
json.dump({"picked": pick, "n": int(len(ec)), "chunk_mae_deg": float(ec.mean()),
           "integrated_q_err_deg": float(ei.mean()), "traj_mae_deg": float(et.mean()),
           "grip_acc": float(np.mean(gacc)), "service_ms_mean": float(np.mean(srv_t)),
           "per_joint_chunk_mae_deg": [float(x) for x in ec.mean(axis=(0, 1))],
           "per_joint_integ_deg": [float(x) for x in ei.mean(axis=0)],
           "endpoint": "/space/model/api/intact/chain/flow", "ensemble_samples": 8,
           "data": "zmax_data/scene_train/samples_meta.json", "split": "control-time blocks 40, every 5th val"},
          open(os.path.join(ROOT, "reports", "service_flow_scene_eval.json"), "w"), indent=2)

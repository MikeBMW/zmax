#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从已渲染的 scene_train/images 与 ik.json 生成 (obs3, goal, action chunk H, skill_ctx) 样本。"""
import argparse, json, math, os
import numpy as np

ROOT = "/home/ubuntu/zmax"
OUT = os.path.join(ROOT, "zmax_data", "scene_train")
WP_NAMES = ["approach", "pick", "lift", "up", "over", "down", "place", "retreat"]

def wrap_pi(a):
    return (a + np.pi) % (2 * np.pi) - np.pi

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stride", type=int, default=3)
    ap.add_argument("--horizon", type=int, default=8)
    a = ap.parse_args()
    d = json.load(open(os.path.join(OUT, "ik.json")))
    kfs = {s["side"]: s["kf"] for s in d["sides"]}
    n = min(len(kfs["R"]), len(kfs["L"]))
    ctrl = list(range(0, n, a.stride))
    if ctrl[-1] != n - 1:
        ctrl.append(n - 1)
    img_dir = os.path.join(OUT, "images")
    have = {int(f[1:6]) for f in os.listdir(img_dir) if f.startswith("t") and f.endswith(".jpg")}
    samples = []
    H = a.horizon
    for side in ("R", "L"):
        kf = kfs[side]
        for k in range(2, len(ctrl) - H - 1):
            i = ctrl[k]; gi = ctrl[k + H]
            hist = [ctrl[k - 2], ctrl[k - 1], i]
            if any(x not in have for x in hist + [gi]):
                continue
            q0 = wrap_pi(np.array(kf[i]["q"], np.float64))
            qg = wrap_pi(np.array(kf[gi]["q"], np.float64))
            acts = []
            for h in range(H):
                ia = ctrl[k + h]; ib = ctrl[k + h + 1]
                qa = np.array(kf[ia]["q"], np.float64); qb = np.array(kf[ib]["q"], np.float64)
                dq = wrap_pi(qb - qa)
                g_next = float(kf[ib]["grip"])
                acts.append(np.concatenate([dq, [g_next, 0.0]]).astype(np.float32))
            acts = np.stack(acts, 0)
            qp = np.array(kf[ctrl[k - 1]]["q"], np.float64)
            prev_dq = wrap_pi(q0 - wrap_pi(qp))
            prev_act = np.concatenate([prev_dq, [float(kf[i]["grip"]), 0.0]]).astype(np.float32)
            wp = kf[i]["wp"]
            wp_oh = np.zeros(8, np.float32)
            if wp in WP_NAMES: wp_oh[WP_NAMES.index(wp)] = 1.0
            prog = float(k / max(1, len(ctrl) - 1))
            ctx = np.concatenate([q0 / math.pi, qg / math.pi,
                                  [float(kf[i]["grip"]), float(kf[gi]["grip"]),
                                   1.0 if side == "R" else -1.0, prog], wp_oh]).astype(np.float32)
            ctx = ctx[:24]
            samples.append({
                "side": side, "k": k, "dense": i, "step": int(kf[i]["step"]), "wp": wp,
                "hist": hist, "goal": gi,
                "q0": q0.tolist(), "q_goal": qg.tolist(),
                "prev_action": prev_act.tolist(), "actions": acts.tolist(),
                "skill_ctx": ctx.tolist(),
                "tcp": kf[i].get("xyz"), "goal_tcp": kf[gi].get("xyz"),
            })
    meta = {"stride": a.stride, "horizon": H, "n_dense": n, "ctrl": ctrl,
            "samples": samples,
            "source": {"ik": os.path.join(OUT, "ik.json"), "images": img_dir,
                       "page": "http://127.0.0.1:8888/space/tray/scene", "view": "top 224x224",
                       "actions": "wrap_pi(dq6) rad + gripper(0/1) + pad -> 8D"}}
    mp = os.path.join(OUT, "samples_meta.json")
    json.dump(meta, open(mp, "w"), ensure_ascii=False)
    acts = np.array([s["actions"] for s in samples], np.float32)
    print("samples", len(samples), "side", {s: sum(1 for x in samples if x["side"] == s) for s in ("R", "L")})
    print("actions shape", acts.shape, "std", np.round(acts.reshape(-1, 8).std(0), 4), "absmax", np.round(np.abs(acts).max((0, 1)), 3))
    print("meta", mp)

if __name__ == "__main__":
    main()

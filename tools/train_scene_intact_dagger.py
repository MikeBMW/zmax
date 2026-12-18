#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""INTACT SceneGoalDiT: 全量 5330 样本训练 + 闭环 DAgger (参考轨迹周期闭环仿真)。

- 数据: zmax_data/scene_train samples_meta.json 全量 5330 条 (左右各 2665), H=8, skill_ctx(24d)
- 动作: y_rel = cumsum(dq6) 8 步 + gripper + pad; 与 live 服务完全同构 (cond 24d skill-only)
- FK: zmax_data/scene_train/urdf.json (8797 /api/urdf 快照), 与场景页 urdfFK 同式; 残差 ~0.3mm
- 闭环: 按 ik.json 的 step 周期 (3/6/8 关键帧) 连续执行; 模型每周期在 approach 输出 8 步 chunk,
        页面/live 只执行该周期长度 L 行; 按实测关节 trace TCP 误差评闭环成功
- DAgger: 用模型自己闭环 rollout 的状态 (含扰动起点的恢复状态) + expert labels (参考未来 8 关键帧)
          追加进训练集重训; 迭代 3 轮; 报闭环成功率/TCP 误差/关节误差 (全部来自真跑仿真)
"""
import json, math, os, sys, time, copy
import numpy as np
import torch
import torch.nn.functional as F

ROOT = "/home/ubuntu/zmax"
TOOLS = os.path.join(ROOT, "tools")
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
SWM = os.path.join(ROOT, "zmax_data", "stable-wm-cache")
OUT_DIR = os.path.join(SWM, "checkpoints", "intact_scene_dit_dagger")
OLD_DIR = os.path.join(SWM, "checkpoints", "intact_scene_dit_skill")
REPORTS = os.path.join(ROOT, "reports")
sys.path.insert(0, TOOLS); sys.path.insert(0, os.path.join(ROOT, "src"))
DEV = os.environ.get("DEVICE") or ("cuda" if torch.cuda.is_available() else "cpu")
torch.manual_seed(0); np.random.seed(0)

from scene_dit_head import SceneDiTHead
from scene_closedloop_common import FK, load_ref

DQ_CLIP = 0.35
Q_LIM = 6.5
VAL_BLOCK = 40
EVAL_CYCLES = int(os.environ.get("EVAL_CYCLES", "0")) or None


def log(*a):
    print(*a, flush=True)


def wrap_pi(x):
    return (x + math.pi) % (2 * math.pi) - math.pi


def build_base_arrays(S):
    acts = np.array([s["actions"] for s in S], dtype=np.float32)
    y_rel = np.cumsum(acts[:, :, :6], axis=1)
    y = np.concatenate([y_rel, acts[:, :, 6:8]], axis=2).astype(np.float32)
    cond = np.array([s["skill_ctx"][:24] for s in S], dtype=np.float32)
    return cond, y, acts


def train_dit(cond_raw, y, c_mean, c_std, a_mean, a_std, epochs=60, seed=0, lr=1e-3):
    torch.manual_seed(seed); np.random.seed(seed)
    cond = torch.from_numpy(((cond_raw - c_mean) / c_std).astype(np.float32))
    y_norm = torch.from_numpy(((y - a_mean) / a_std).astype(np.float32))
    n = len(cond); H = 8
    dit = SceneDiTHead(cond_dim=cond.shape[1], action_dim=8, horizon=H, hidden=256, depth=4, heads=4,
                       dropout=0.1).to(DEV)
    opt = torch.optim.AdamW(dit.parameters(), lr=lr, weight_decay=1e-4)
    sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs, eta_min=5e-5)
    bs = 64
    cond_d = cond.to(DEV); y_d = y_norm.to(DEV)
    for ep in range(1, epochs + 1):
        dit.train(); perm = torch.randperm(n); tot = 0.0; nb = 0
        for i in range(0, n, bs):
            idx = perm[i:i + bs]
            a1 = y_d[idx]
            x0 = torch.randn_like(a1)
            t = torch.rand(len(idx), device=DEV)
            xt = (1 - t)[:, None, None] * x0 + t[:, None, None] * a1
            pred_v = dit(xt, t, cond_d[idx])
            loss = F.mse_loss(pred_v, a1 - x0)
            opt.zero_grad(set_to_none=True); loss.backward(); opt.step()
            tot += float(loss); nb += 1
        sch.step()
        if ep % 10 == 0 or ep == epochs:
            log(f"[dit] ep={ep}/{epochs} flow_mse={tot/max(1,nb):.4f}")
    return dit.eval()


def payload_from_dit(dit, c_mean, c_std, a_mean, a_std, meta):
    return {
        "state_dict": {k: v.detach().cpu() for k, v in dit.state_dict().items()},
        "config": dit.config(),
        "cond_spec": {"layout": ["skill_ctx:24(q0/pi6,q_goal/pi6,grip_cur,grip_goal,side,progress,wp8)"],
                      "cond_dim": 24, "skill_only": True},
        "stats": {"cond_mean": c_mean.tolist(), "cond_std": c_std.tolist(),
                  "action_mean": a_mean.tolist(), "action_std": a_std.tolist()},
        "meta": meta,
    }


def load_payload_model(payload):
    cfg = payload["config"]
    m = SceneDiTHead(cond_dim=cfg["cond_dim"], action_dim=8, horizon=8, hidden=cfg["hidden"],
                     depth=cfg["depth"], heads=cfg["heads"], dropout=0).to(DEV).eval()
    m.load_state_dict(payload["state_dict"])
    st = payload["stats"]
    return m, (np.array(st["cond_mean"], np.float32), np.array(st["cond_std"], np.float32),
               np.array(st["action_mean"], np.float32), np.array(st["action_std"], np.float32))


@torch.no_grad()
def predict_y(model, stats, cond_rows, steps=16, seed=0):
    """cond_rows: [B,24] raw skill cond; returns y [B,8,8] (first 6 joint cumulative, 6 grip, 7 pad)."""
    c_mean, c_std, a_mean, a_std = stats
    x = torch.from_numpy(((cond_rows - c_mean) / c_std).astype(np.float32)).to(DEV)
    out = model.sample(x, steps=steps, seed=seed)               # [B,8,8] normalized
    y = out.cpu().numpy() * a_std[None, None, :] + a_mean[None, None, :]
    return y.astype(np.float32)


def act_rows_from_y(y):
    """y -> action rows [H,6] (dq)."""
    prev = np.concatenate([np.zeros_like(y[:1, :6]), y[:-1, :6]], axis=0)
    return (y[:, :6] - prev).astype(np.float32)


def exec_dq_rows(q, rows):
    """与 live 页面同款: 每行 dq 拆 <=0.35rad 子步, 关节限幅 ±6.5."""
    q = np.array(q, dtype=np.float64)
    for dr in rows[:6]:
        dr = np.asarray(dr, dtype=np.float64)
        nsub = max(1, min(8, int(math.ceil(float(np.max(np.abs(dr))) / DQ_CLIP))))
        for _ in range(nsub):
            step = np.clip(dr / nsub, -DQ_CLIP, DQ_CLIP)
            q = np.clip(q + step, -Q_LIM, Q_LIM)
    return q.astype(np.float32)


def cycle_len(cyc):
    return len(cyc["kf"])


def sample_by_side_k(S, side):
    d = {}
    for s in S:
        d.setdefault(s["side"], {})[int(s["k"])] = s
    return d


def skill_for_live_q(sample, q_cur):
    sk = np.array(sample["skill_ctx"][:24], dtype=np.float32).copy()
    sk[:6] = (np.asarray(q_cur, dtype=np.float32) / math.pi)
    return sk


def expert_y_for_k(kf, k, q_cur):
    """expert 8 步目标: kf[k+1..k+8].q - q_cur + gripper(kf[k+1..8]) + pad0."""
    if k + 8 >= len(kf):
        return None
    tgt = np.array([kf[k + t]["q"] for t in range(1, 9)], dtype=np.float32)
    y = np.zeros((8, 8), dtype=np.float32)
    y[:, :6] = tgt - np.asarray(q_cur, dtype=np.float32)[None, :]
    y[:, 6] = np.array([float(kf[k + t].get("grip", 0.0)) for t in range(1, 9)], dtype=np.float32)
    return y


def closed_loop_eval(model, stats, S, kf_by_side, cycles_by_side, fk, max_cycles_per_side=None, steps=16, seed=0):
    """连续闭环 rollout: 每 side 从 cycle0 的 approach 参考 q 起, 每周期预测一次 chunk,
    执行该周期 L 行, 一路走完(或 max_cycles); 记录每行结束 TCP 对参考 kf[k+t].xyz 的误差."""
    by_k = sample_by_side_k(S, ["R", "L"][0])  # placeholder
    smap = {}
    for s in S:
        smap[(s["side"], int(s["k"]))] = s
    results = {"cycles": [], "sides": {}}
    for side in ("R", "L"):
        kf = kf_by_side[side]
        cyc = cycles_by_side[side]
        if max_cycles_per_side:
            cyc = cyc[:max_cycles_per_side]
        q = np.asarray(kf[cyc[0]["start"]]["q"], dtype=np.float32).copy()
        errs = []
        for ci, c in enumerate(cyc):
            k = int(c["start"])
            L = len(c["kf"])
            s = smap.get((side, k))
            if s is None:
                # 取最近同侧 sample skill (仅 k=0/1 等边界)
                poss = [kk for (sd, kk) in smap if sd == side]
                kk = min(poss, key=lambda x: abs(x - k))
                s = smap[(side, kk)]
            cond = skill_for_live_q(s, q)[None, :]
            y = predict_y(model, stats, cond, steps=steps, seed=seed + ci)[0]
            rows = act_rows_from_y(y)
            # 只执行本周期长度 L 行 (<=8)
            for t in range(L):
                q = exec_dq_rows(q, rows[t:t + 1] if rows[t:t + 1].shape[1] == 6 else rows[t:t + 1, :6])
                tcp = fk.tcp(q, side)
                ref_idx = k + t + 1
                if ref_idx < len(kf):
                    ref_xyz = np.asarray(kf[ref_idx]["xyz"], dtype=np.float64)
                    err = float(np.linalg.norm(tcp - ref_xyz))
                    errs.append(err)
                    # 关节误差
                    qerr = float(np.abs(wrap_pi(q - np.asarray(kf[ref_idx]["q"]))).mean() * 180 / math.pi)
                else:
                    err = float("nan"); qerr = float("nan")
                results["cycles"].append({"side": side, "ci": ci, "k": k, "L": L, "t": t,
                                          "tcp_err_mm": err, "q_err_deg": qerr,
                                          "val_block": (k // VAL_BLOCK) % 5 == 0})
        side_e = [r["tcp_err_mm"] for r in results["cycles"] if r["side"] == side and not math.isnan(r["tcp_err_mm"])]
        results["sides"][side] = {"n": len(side_e),
                                  "tcp_err_mean_mm": round(float(np.mean(side_e)), 2) if side_e else None,
                                  "tcp_err_p95_mm": round(float(np.percentile(side_e, 95)), 2) if side_e else None}
    recs = [r for r in results["cycles"] if not math.isnan(r["tcp_err_mm"])]
    e = np.array([r["tcp_err_mm"] for r in recs], dtype=np.float64)
    qe = np.array([r["q_err_deg"] for r in recs], dtype=np.float64)
    # 每周期最大误差 -> 成功率 (阈值 25mm / 40mm)
    by_cycle = {}
    for r in recs:
        by_cycle.setdefault((r["side"], r["ci"]), []).append(r)
    cmax = [max(x["tcp_err_mm"] for x in v) for v in by_cycle.values()]
    cmean = [float(np.mean([x["tcp_err_mm"] for x in v])) for v in by_cycle.values()]
    val_recs = [r for r in recs if r["val_block"]]
    ve = np.array([r["tcp_err_mm"] for r in val_recs], dtype=np.float64) if val_recs else np.array([])
    summary = {
        "n_cycles": len(by_cycle), "n_steps": int(len(e)),
        "step_tcp_mean_mm": round(float(e.mean()), 2), "step_tcp_p95_mm": round(float(np.percentile(e, 95)), 2),
        "step_tcp_max_mm": round(float(e.max()), 2),
        "step_q_mean_deg": round(float(qe.mean()), 2),
        "cycle_max_mean_mm": round(float(np.mean(cmax)), 2),
        "cycle_max_p95_mm": round(float(np.percentile(cmax, 95)), 2),
        "cycle_success_25mm": round(float(np.mean(np.array(cmax) <= 25.0)), 4),
        "cycle_success_40mm": round(float(np.mean(np.array(cmax) <= 40.0)), 4),
        "val_blocks_tcp_mean_mm": round(float(ve.mean()), 2) if len(ve) else None,
        "val_blocks_tcp_p95_mm": round(float(np.percentile(ve, 95)), 2) if len(ve) else None,
        "sides": results["sides"],
    }
    return summary, results


def collect_dagger_states(model, stats, S, kf_by_side, cycles_by_side, fk, n_perturb=2, steps=16, seed=1):
    """DAgger: 连续 rollout 的每周期起点状态 + 参考 approach 附近扰动状态, 带 expert 8步标签."""
    smap = {(s["side"], int(s["k"])): s for s in S}
    rng = np.random.default_rng(seed)
    conds, ys, meta = [], [], []
    for side in ("R", "L"):
        kf = kf_by_side[side]; cyc = cycles_by_side[side]
        q = np.asarray(kf[cyc[0]["start"]]["q"], dtype=np.float32).copy()
        for ci, c in enumerate(cyc):
            k = int(c["start"]); L = len(c["kf"])
            # 1) on-policy state (模型上一周期走到的起点)
            s = smap.get((side, k))
            if s is not None:
                ey = expert_y_for_k(kf, k, q)
                if ey is not None:
                    conds.append(skill_for_live_q(s, q)); ys.append(ey)
                    meta.append("onpolicy")
            # 2) perturbed recovery states around reference approach
            for pi in range(n_perturb):
                qp = np.asarray(kf[k]["q"], dtype=np.float32) + rng.normal(0, 0.10, size=6).astype(np.float32)
                qp = np.clip(qp, -Q_LIM, Q_LIM)
                s2 = s
                if s2 is None:
                    continue
                ey = expert_y_for_k(kf, k, qp)
                if ey is not None:
                    conds.append(skill_for_live_q(s2, qp)); ys.append(ey)
                    meta.append("perturb")
            # advance model one cycle
            if s is not None:
                cond = skill_for_live_q(s, q)[None, :]
                y = predict_y(model, stats, cond, steps=steps, seed=seed + ci)[0]
                rows = act_rows_from_y(y)
                for t in range(L):
                    q = exec_dq_rows(q, rows[t:t + 1, :6])
    return np.stack(conds, 0), np.stack(ys, 0), meta


def main():
    t0 = time.time()
    meta = json.load(open(os.path.join(DATA, "samples_meta.json")))
    S = meta["samples"]
    fk = FK(); kf_by_side, cycles_by_side = load_ref()
    log(f"[data] samples={len(S)} cycles R={len(cycles_by_side['R'])} L={len(cycles_by_side['L'])} dev={DEV}")
    cond_row, y_row, acts = build_base_arrays(S)
    log(f"[data] cond={cond_row.shape} y={y_row.shape} max|dq| p50/p95/p100="
        f"{np.percentile(np.abs(acts[:,:,:6]).max(axis=(1,2)),[50,95,100]).round(2).tolist()}")

    # 固定统计量用全量 5330 (部署 payload 同源; DAgger 追加状态也用这套 stats)
    c_mean = cond_row.mean(0); c_std = cond_row.std(0).clip(1e-4)
    a_mean = y_row.reshape(-1, 8).mean(0); a_std = y_row.reshape(-1, 8).std(0).clip(1e-4)

    report = {"ts": time.strftime("%Y%m%d_%H%M%S"), "model": "intact_scene_dit_dagger",
              "data": {"samples": len(S), "sides": {"R": 2665, "L": 2665}, "horizon": 8,
                       "cond": "skill_ctx 24d (live q0/pi replaces [:6] each state)",
                       "target": "cumsum dq6 8-step + gripper + pad (expert from reference kf)",
                       "val_block": f"k//{VAL_BLOCK} %5==0", "note": "scene FK/keyframe labels, not real telemetry"},
              "closedloop": {}, "training": []}

    # 1) 旧部署模型 head-to-head 闭环基线
    old = torch.load(os.path.join(OLD_DIR, "weights.pt"), map_location="cpu", weights_only=False)
    om, ost = load_payload_model(old)
    old_sum, _ = closed_loop_eval(om, ost, S, kf_by_side, cycles_by_side, fk,
                                  max_cycles_per_side=EVAL_CYCLES)
    report["closedloop"]["old_intact_scene_dit_skill"] = old_sum
    log(f"[baseline old skill] {json.dumps(old_sum)}")

    # 2) 全量 5330 基础训练 (所有样本, 含 max|dq|>1.5; 不筛掉)
    dit = train_dit(cond_row, y_row, c_mean, c_std, a_mean, a_std, epochs=int(os.environ.get("BASE_EPOCHS", "60")))
    stats = (c_mean, c_std, a_mean, a_std)
    base_sum, _ = closed_loop_eval(dit, stats, S, kf_by_side, cycles_by_side, fk,
                                   max_cycles_per_side=EVAL_CYCLES)
    report["closedloop"]["full5330_base"] = base_sum
    log(f"[base full5330] {json.dumps(base_sum)}")
    best = {"score": base_sum["cycle_max_mean_mm"], "sd": {k: v.cpu() for k, v in dit.state_dict().items()},
            "meta": {"stage": "base_full5330", "closedloop": base_sum}}
    cur_cond = cond_row.copy(); cur_y = y_row.copy()

    # 3) DAgger 迭代
    n_rounds = int(os.environ.get("DAGGER_ROUNDS", "3"))
    for rd in range(1, n_rounds + 1):
        t1 = time.time()
        c_new, y_new, kinds = collect_dagger_states(dit, stats, S, kf_by_side, cycles_by_side, fk,
                                                    n_perturb=2, seed=10 + rd)
        log(f"[dagger r{rd}] new states={len(c_new)} kinds={dict((k, kinds.count(k)) for k in set(kinds))}")
        cur_cond = np.concatenate([cur_cond, c_new], 0)
        cur_y = np.concatenate([cur_y, y_new], 0)
        dit = train_dit(cur_cond, cur_y, c_mean, c_std, a_mean, a_std,
                        epochs=int(os.environ.get("DAGGER_EPOCHS", "40")), seed=rd)
        sm, _ = closed_loop_eval(dit, stats, S, kf_by_side, cycles_by_side, fk,
                                 max_cycles_per_side=EVAL_CYCLES)
        report["closedloop"][f"dagger_round{rd}"] = sm
        report["training"].append({"round": rd, "total_rows": int(len(cur_cond)), "new_states": int(len(c_new)),
                                   "kinds": {k: kinds.count(k) for k in set(kinds)},
                                   "closedloop": sm, "elapsed_s": round(time.time() - t1, 1)})
        log(f"[dagger r{rd}] {json.dumps(sm)} elapsed={time.time()-t1:.1f}s")
        if sm["cycle_max_mean_mm"] < best["score"]:
            best = {"score": sm["cycle_max_mean_mm"], "sd": {k: v.cpu() for k, v in dit.state_dict().items()},
                    "meta": {"stage": f"dagger_round{rd}", "closedloop": sm}}

    # 4) 保存 (与 service 兼容 payload; 模型选择按闭环 cycle_max_mean_mm)
    os.makedirs(OUT_DIR, exist_ok=True); os.makedirs(REPORTS, exist_ok=True)
    dit.load_state_dict(best["sd"]); dit.eval()
    sel_sum = report["closedloop"][best["meta"]["stage"]]
    payload = payload_from_dit(dit, c_mean, c_std, a_mean, a_std,
                               {"name": "intact_scene_dit_dagger", "selected_stage": best["meta"]["stage"],
                                "selected_closedloop": sel_sum, "base_rows": int(len(cond_row)),
                                "rounds": report["training"], "full_data": "5330/5330 samples",
                                "closedloop_sim": "scene FK/ik.json cycle rollout (not real robot)",
                                "report": os.path.join(REPORTS, "scene_closedloop_dagger_intact.json")})
    payload["meta"]["metrics"] = sel_sum
    torch.save(payload, os.path.join(OUT_DIR, "weights.pt"))
    json.dump({k: v for k, v in payload.items() if k != "state_dict"},
              open(os.path.join(OUT_DIR, "meta.json"), "w"), indent=2, ensure_ascii=False)
    report["selected_stage"] = best["meta"]["stage"]
    report["selected_closedloop"] = sel_sum
    report["elapsed_s"] = round(time.time() - t0, 1)
    json.dump(report, open(os.path.join(REPORTS, "scene_closedloop_dagger_intact.json"), "w"),
              indent=2, ensure_ascii=False)
    log(f"[done] selected={best['meta']['stage']} {json.dumps(sel_sum)} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()

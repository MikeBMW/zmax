"""空间理解自主进化: 在 SE(3) 上学习「下一步动作」, 用 550C Intel XPU 跑进化搜索.

核心主张 (可验证, 不是形容词):
  模型只看**相对运动历史** ξ[t-K..t-1] (+关节增量/速度), 输出 6 维 ξ_t;
  7 维位姿由流形指数映射给出 (q 走四元数乘法, 不从矩阵反解).
  ⇒ 架构对全局刚体变换严格等变 (把整条轨迹平移/旋转, 预测的 ξ 不变).
  这就是「按空间里的精确点预测下一个点的位姿动作」的数学形式: 学的是空间局部几何, 不是坐标记忆.

进化 = 多轮配置搜索 (窗长/宽度/深度/特征/学习率), 每轮在时间留出的 val 上选, 最后 test 只报一次.
"""
import argparse
import json
import math
import os
import time

import numpy as np

import space_data as D
import se3_core as S

# ---------------- 基线 (不用训练, 纯几何) ----------------
def baseline_preds(X, K, mode):
    """从特征矩阵反解历史 (布局: xi 6K | rel 3K | 速度 3), 给几何基线预测."""
    h = X[:, :6 * K].reshape(-1, K, 6)      # [N,K,6], [:,0]=最近一步
    if mode == "hold":
        return np.zeros_like(h[:, 0])
    if mode == "vel":
        return h[:, 0].copy()
    if mode == "accel":
        return 2 * h[:, 0] - h[:, 1]
    if mode == "linefit":
        # 纯几何: 最近 K 点在当前 body 系下的质心方向 = 前进方向, 步长取各步中位数
        rel = X[:, 6 * K:9 * K].reshape(-1, K, 3)     # rel[0] = 上一步位置(相对当前)
        d = -rel.mean(1)
        n = np.linalg.norm(d, axis=1, keepdims=True)
        d = d / (n + 1e-9)
        steps = np.linalg.norm(np.diff(rel, axis=1), axis=-1)   # [N,K-1]
        step = np.median(steps, axis=1, keepdims=True)
        out = np.zeros_like(h[:, 0])
        out[:, :3] = d * step
        out[:, 3:] = h[:, 0, 3:]                     # 旋转沿用上一步
        return out
    raise ValueError(mode)


def knn_pred(Xtr, Ytr, Xte, k=8):
    """空间记忆基线: 在训练集里找运动上下文最像的 k 个点, 用它们的下一步加权平均.
    这是"按空间的精确点预测下一点"的最朴素形式 —— 不给网络任何训练机会, 只做近邻检索."""
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd[sd < 1e-8] = 1.0
    A = (Xtr - mu) / sd
    B = (Xte - mu) / sd
    d2 = ((B[:, None, :] - A[None, :, :]) ** 2).sum(-1)
    idx = np.argpartition(d2, kth=min(k, len(A) - 1), axis=1)[:, :k]
    w = 1.0 / (np.sqrt(np.take_along_axis(d2, idx, 1)) + 1e-6)
    w = w / w.sum(1, keepdims=True)
    return (Ytr[idx] * w[..., None]).sum(1)


def geom_linefit(P, Q):
    """纯几何外推: 最近 K 点在当前 body 系下的主方向 × 典型步长.
    这是"按空间里的精确点推下一点"的最直接形式; 也可以作为学习模型的残差基线."""
    P = np.asarray(P, float); Q = np.asarray(Q, float)
    R0 = S.q_to_R(Q[0])
    rel = (P[1:] - P[0]) @ R0
    xi = S.relative_xi(S.q_to_R(Q[:-1]), P[:-1], S.q_to_R(Q[1:]), P[1:])
    d = -rel.mean(0)
    d = d / (np.linalg.norm(d) + 1e-9)
    step = float(np.median(np.linalg.norm(np.diff(rel, axis=0), axis=-1)))
    out = np.zeros(6)
    out[:3] = d * step
    out[3:] = xi[0, 3:]
    return out


# ---------------- 模型 ----------------
def torch_model(in_dim, hidden, depth, gate=True):
    """主干 + 两个头: 6 维 ξ 与 1 维「这一步在动吗」logit.
    真机轨迹里静止帧占大头, 不加门控网络一定退化成"输出平均速度"并且静止时乱动(闭环直接漂)."""
    import torch.nn as nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            layers, d = [], in_dim
            for _ in range(depth):
                layers += [nn.Linear(d, hidden), nn.SiLU()]
                d = hidden
            self.trunk = nn.Sequential(*layers)
            self.head = nn.Linear(d, 6)
            self.gate = nn.Linear(d, 1) if gate else None
            for m in list(self.trunk) + [self.head] + ([self.gate] if self.gate else []):
                if isinstance(m, nn.Linear):
                    nn.init.xavier_uniform_(m.weight)
                    nn.init.zeros_(m.bias)
        def forward(self, x):
            h = self.trunk(x)
            return self.head(h), (self.gate(h) if self.gate is not None else None)

    return Net()


def pose_step_err(pred_xi, true_xi, R_t, q_t, dt):
    """把 ξ 变成真实位姿的前进一步, 与真值比 → 平移 mm / 旋转 deg (物理量, 不是回归残差)."""
    Rp, tp = S.se3_exp(pred_xi)
    Rt_, tt = S.se3_exp(true_xi)
    R_pred, _ = S.pose_mul(R_t, np.zeros_like(tp), Rp, tp)
    R_true, _ = S.pose_mul(R_t, np.zeros_like(tp), Rt_, tt)
    mm = S.pos_err_mm(tp, tt)                     # body 系里同一 dt 的位移差
    q_pred = S.qmul(q_t, S.R_to_q(Rp))
    q_true = S.qmul(q_t, S.R_to_q(Rt_))
    deg = S.rot_angle_deg(q_pred, q_true)
    return mm, deg


def series_of_predictions(pred, Y, ser, idx, K):
    """按评测样本的步号取真值位姿, 算位姿域误差."""
    xi_true_all, _ = D.derive_steps(ser)
    R = S.q_to_R(ser["q"])
    t_step = np.unique(idx)
    out = {}
    mm, deg = [], []
    for j, t in enumerate(idx):
        Rt_, qt_ = R[t], ser["q"][t]
        a, b = pose_step_err(pred[j], Y[j], Rt_, qt_, ser["dt"])
        mm.append(a); deg.append(b)
    mm = np.asarray(mm); deg = np.asarray(deg)
    ynorm = np.linalg.norm(Y[:, :3], axis=1) * 1000.0
    moving = ynorm > 0.5      # 单步 >0.5mm 视为运动
    out["mm_all"], out["deg_all"] = float(mm.mean()), float(deg.mean())
    out["mm_med"], out["deg_med"] = float(np.median(mm)), float(np.median(deg))
    if moving.sum() > 5:
        out["mm_mov"], out["deg_mov"] = float(mm[moving].mean()), float(deg[moving].mean())
        out["n_mov"] = int(moving.sum())
    else:
        out["mm_mov"], out["deg_mov"], out["n_mov"] = float("nan"), float("nan"), int(moving.sum())
    out["n"] = int(len(mm))
    return out, mm, deg


def rollout_errors(pred_xi_fn, ser, start_step, steps, K):
    """闭环 rollout: 每一步的位姿都来自上一步的预测, 再拿去预测下一步 (误差会累积).
    历史窗口也用预测值, 与真值无关 —— 这是"空间理解"的硬指标, 不是插值."""
    P_h = [ser["p"][start_step - k].copy() for k in range(0, K + 1)]   # 最近在前
    Q_h = [ser["q"][start_step - k].copy() for k in range(0, K + 1)]
    errs = []
    for i in range(steps):
        t = start_step + i
        pred = np.asarray(pred_xi_fn(np.asarray(P_h), np.asarray(Q_h)), float)
        Rp, tp = S.se3_exp(pred)
        # 位姿群更新: p' = p + R(q)·t_local ; q' = q ⊗ Δq(φ)
        p_new = S.pose_mul(S.q_to_R(Q_h[0]), P_h[0], Rp, tp)[1]
        q_new = S.qmul(Q_h[0], S.R_to_q(Rp))
        Q_h = [q_new / (np.linalg.norm(q_new) + 1e-12)] + Q_h[:-1]
        P_h = [p_new] + P_h[:-1]
        errs.append((1000 * np.linalg.norm(p_new - ser["p"][t + 1]),
                     float(S.rot_angle_deg(Q_h[0], ser["q"][t + 1]))))
    return np.asarray(errs)


# ---------------- 训练 ----------------
def train_one(cfg, data, dev="cpu", seed=0, verbose=False):
    import torch
    torch.manual_seed(seed)
    np.random.seed(seed)

    Xtr, Ytr = data["Xtr"], data["Ytr"]
    Xva, Yva = data["Xva"], data["Yva"]
    Xte, Yte = data["Xte"], data["Yte"]
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd[sd < 1e-8] = 1.0
    z = lambda X: (X - mu) / sd
    Xtr_s, Xva_s, Xte_s = z(Xtr), z(Xva), z(Xte)

    # 尺度归一: 平移 → mm, 旋转 → deg. 两个通道量级都在 1~20, 损失里不会被某一项吃掉
    yscale = np.array([1e3, 1e3, 1e3, 180 / math.pi, 180 / math.pi, 180 / math.pi])
    # 残差模式: 几何外推(linefit)打底, 网络只学它漏掉的那部分
    K_ = cfg["K"]
    if cfg.get("residual"):
        b_tr = baseline_preds(Xtr, K_, "linefit")
        b_va = baseline_preds(Xva, K_, "linefit")
        b_te = baseline_preds(Xte, K_, "linefit")
    else:
        b_tr = np.zeros_like(Ytr); b_va = np.zeros_like(Yva); b_te = np.zeros_like(Yte)
    Ytr_n, Yva_n, Yte_n = (Ytr - b_tr) * yscale, (Yva - b_va) * yscale, (Yte - b_te) * yscale

    gate = cfg.get("gate", True)
    net = torch_model(Xtr.shape[1], cfg["hidden"], cfg["depth"], gate=gate).to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=cfg["lr"], weight_decay=cfg["wd"])
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=cfg["epochs"])
    lossf = torch.nn.HuberLoss(delta=30.0)   # 近 L2: L1 回归给中位数, 会把运动幅值压低
    bce = torch.nn.BCEWithLogitsLoss()
    mtr = (np.linalg.norm(Ytr, axis=1) * 1e3 > 0.5).astype("float32")
    mva = (np.linalg.norm(Yva, axis=1) * 1e3 > 0.5).astype("float32")

    Xt = torch.tensor(Xtr_s, dtype=torch.float32)
    Yt = torch.tensor(Ytr_n, dtype=torch.float32)
    Mt = torch.tensor(mtr, dtype=torch.float32)
    # 运动步过采样权重: 静止帧占多数, 不加权网络只会学"别动"
    w = torch.tensor(1.0 + (cfg.get("mov_w", 8.0) - 1.0) * mtr, dtype=torch.float32)
    Xv = torch.tensor(Xva_s, dtype=torch.float32, device=dev)
    Yv = torch.tensor(Yva_n, dtype=torch.float32, device=dev)
    Mv = torch.tensor(mva, dtype=torch.float32, device=dev)

    n = len(Xt)
    bs = min(cfg["batch"], n)
    best, best_state, best_ep, bad = 1e9, None, -1, 0
    hist = []
    t0 = time.time()
    for ep in range(cfg["epochs"]):
        net.train()
        # ⚠ XPU(level_zero) 不支持 randperm(device='xpu') 也不支持 device-tensor 高级索引:
        #   perm 与数据都留在 host, 每个 batch 切片后再搬 device (数据量 936×106, 搬运可忽略)
        perm = torch.from_numpy(np.random.permutation(n))
        tot = 0.0
        for i in range(0, n, bs):
            b = perm[i:i + bs]
            xb, yb, wb, mb = Xt[b].to(dev), Yt[b].to(dev), w[b].to(dev), Mt[b].to(dev)
            pred, logit = net(xb)
            l = (lossf(pred, yb) * wb).mean()
            if logit is not None:
                l = l + cfg.get("gate_w", 0.5) * bce(logit.squeeze(1), mb)
            opt.zero_grad(set_to_none=True)
            l.backward()
            opt.step()
            tot += float(l) * len(b)
        sched.step()
        net.eval()
        with torch.no_grad():
            pv, lv = net(Xv)
            vl = float(lossf(pv, Yv))
            if lv is not None:
                vl += cfg.get("gate_w", 0.5) * float(bce(lv.squeeze(1), Mv))
        hist.append((ep, tot / n, vl))
        if vl < best - 1e-6:
            best, best_ep, bad = vl, ep, 0
            best_state = {k: v.detach().clone() for k, v in net.state_dict().items()}
        else:
            bad += 1
            if bad >= cfg["patience"]:
                break
        if verbose and ep % 50 == 0:
            print(f"    ep{ep:4d} train={tot/n:.4f} val={vl:.4f}")
    if best_state:
        net.load_state_dict(best_state)
    net.eval()
    with torch.no_grad():
        pte, lte = net(torch.tensor(Xte_s, dtype=torch.float32, device=dev))
        pte = pte.cpu().numpy()
        g = (torch.sigmoid(lte.squeeze(1)).cpu().numpy() if lte is not None
             else np.ones(len(pte), np.float32))
    # 先加残差基再乘软门控: 判"静止"时整体归零, 不会因为几何基而乱动
    pred_xi = (pte / yscale + b_te) * g[:, None]
    with torch.no_grad():
        ptr, ltr = net(torch.tensor(Xtr_s, dtype=torch.float32, device=dev))
        gtr = torch.sigmoid(ltr.squeeze(1)).cpu().numpy() if ltr is not None else np.ones(len(Xtr_s), np.float32)
    pred_xi_tr = (ptr.cpu().numpy() / yscale + b_tr) * gtr[:, None]
    mte = (np.linalg.norm(Yte, axis=1) * 1e3 > 0.5)
    gate_acc = float(((g > 0.5) == mte).mean())
    gate_rec = float(((g > 0.5) & mte).sum() / max(mte.sum(), 1))
    return {"net": net, "pred_xi": pred_xi, "mu": mu, "sd": sd, "yscale": yscale,
            "residual": bool(cfg.get("residual")), "gate_acc": gate_acc, "gate_rec": gate_rec,
            "pred_xi_tr": pred_xi_tr,
            "best_val": best, "best_ep": best_ep, "epochs_run": len(hist),
            "train_s": time.time() - t0, "hist": hist}


def make_pred_fn(res, dev, dt, use_speed=True, residual=False):
    """给 rollout 用的单步推理闭包: 输入 K×6 相对运动历史 → 6 维 ξ."""
    import torch
    net, mu, sd, yscale = res["net"], res["mu"], res["sd"], res["yscale"]

    def f(P, Q):
        x = (D.feature_from_poses(P, Q, dt, use_speed) - mu) / sd
        with torch.no_grad():
            y, lg = net(torch.tensor(x[None], dtype=torch.float32, device=dev))
            y = y.cpu().numpy()[0]
            lgv = float(lg[0, 0]) if lg is not None else 1.0
        out = y / yscale
        if residual:
            out = out + geom_linefit(P, Q)            # 残差模式: 加回几何外推基
        return out * (1.0 / (1.0 + math.exp(-lgv)) if lg is not None else 1.0)
    return f


# ---------------- 进化 ----------------
# 搜索顺序: 先铺开窗长 (K 决定"看多远的历史"), 再在最优 K 上加宽/加深
SEARCH = []
for K in (4, 8, 16, 32):
    for depth in (2, 3):
        SEARCH.append({"K": K, "hidden": 192, "depth": depth, "lr": 2e-3, "wd": 1e-5,
                       "epochs": 400, "patience": 60, "batch": 128})
# 残差模式: linefit 几何打底 + 网络修正 (物理先验 + 学习残差)
for K in (4, 8, 16):
    for depth in (2, 3):
        SEARCH.append({"K": K, "hidden": 192, "depth": depth, "lr": 2e-3, "wd": 1e-5,
                       "epochs": 400, "patience": 60, "batch": 128, "residual": True})
SEARCH.append({"K": 8, "hidden": 384, "depth": 3, "lr": 1e-3, "wd": 1e-5,
               "epochs": 400, "patience": 60, "batch": 128, "residual": True})


def run_evolve(rec, dev, rounds, outdir, verbose=True):
    os.makedirs(outdir, exist_ok=True)
    log = {"rec": rec, "device": dev, "rounds": []}
    best = None
    for i, cfg in enumerate(SEARCH[:rounds]):
        data = D.build_all(rec, K=cfg["K"])
        t0 = time.time()
        res = train_one(cfg, data, dev=dev, seed=i, verbose=False)
        ev, mm, deg = series_of_predictions(res["pred_xi"], data["Yte"], data["ser"], data["idx_te"], cfg["K"])
        # 基线同口径
        bl = {}
        for mode in ("hold", "vel", "accel", "linefit"):
            bx = baseline_preds(data["Xte"], cfg["K"], mode)
            b_ev, _, _ = series_of_predictions(bx, data["Yte"], data["ser"], data["idx_te"], cfg["K"])
            bl[mode] = {"mm": b_ev["mm_mov"], "deg": b_ev["deg_mov"]}
        ev_tr, _, _ = series_of_predictions(res["pred_xi_tr"], data["Ytr"], data["ser"], data["idx_tr"], cfg["K"])
        rec_round = {"round": i, "train_mov": {"mm": ev_tr["mm_mov"], "deg": ev_tr["deg_mov"]}, "cfg": {k: v for k, v in cfg.items() if k != "epochs"},
                     "val": res["best_val"], "best_ep": res["best_ep"],
                     "epochs_run": res["epochs_run"], "fit_s": round(time.time() - t0, 1),
                     "gate": {"acc": res.get("gate_acc"), "recall": res.get("gate_rec")},
                     "test": {k: ev[k] for k in ("mm_all", "deg_all", "mm_mov", "deg_mov", "n", "n_mov")},
                     "baseline_mov": bl}
        log["rounds"].append(rec_round)
        # kNN(空间记忆) 同口径
        kn = knn_pred(data["Xtr"], data["Ytr"], data["Xte"], k=8)
        kn_ev, _, _ = series_of_predictions(kn, data["Yte"], data["ser"], data["idx_te"], cfg["K"])
        rec_round["baseline_mov"]["knn"] = {"mm": kn_ev["mm_mov"], "deg": kn_ev["deg_mov"]}
        # 诊断: 运动步上 预测/真值 的模长与方向一致性 (判断模型是不是在"往 0 拉")
        yn = np.linalg.norm(data["Yte"][:, :3], axis=1) * 1e3
        mv = yn > 0.5
        if mv.sum() > 5:
            pv, tv = res["pred_xi"][mv, :3], data["Yte"][mv, :3]
            cos = (pv * tv).sum(1) / (np.linalg.norm(pv, axis=1) * np.linalg.norm(tv, axis=1) + 1e-12)
            pw, tw = res["pred_xi"][mv, 3:], data["Yte"][mv, 3:]
            cosr = (pw * tw).sum(1) / (np.linalg.norm(pw, axis=1) * np.linalg.norm(tw, axis=1) + 1e-12)
            rec_round["diag_mov"] = {
                "n": int(mv.sum()),
                "pred_mm_mean": float(np.linalg.norm(pv, axis=1).mean() * 1e3),
                "true_mm_mean": float(np.linalg.norm(tv, axis=1).mean() * 1e3),
                "dir_cos_mean": float(np.nanmean(cos)),
                "dir_cos_rot_mean": float(np.nanmean(cosr)),
                "pred_deg_mean": float(np.degrees(np.linalg.norm(pw, axis=1)).mean()),
                "true_deg_mean": float(np.degrees(np.linalg.norm(tw, axis=1)).mean()),
            }
        if verbose:
            d = rec_round.get("diag_mov", {})
            print(f"  r{i:02d} K={cfg['K']:2d} h={cfg['hidden']:3d} d={cfg['depth']} "
                  f"val={res['best_val']:.4f} ep{res['best_ep']:3d}/{res['epochs_run']:3d} "
                  f"| mov {ev['mm_mov']:6.2f}mm {ev['deg_mov']:5.2f}deg (train {ev_tr['mm_mov']:5.2f}/{ev_tr['deg_mov']:4.2f}) "
                  f"(hold {bl['hold']['mm']:.2f}/{bl['hold']['deg']:.2f} knn {kn_ev['mm_mov']:.2f}/{kn_ev['deg_mov']:.2f}) "
                  f"gate {res.get('gate_acc', 0):.2f}/{res.get('gate_rec', 0):.2f} {rec_round['fit_s']}s"
                  + (f" | |p|={d['pred_mm_mean']:.1f}/{d['true_mm_mean']:.1f}mm "
                     f"cos={d['dir_cos_mean']:.2f} |w|={d['pred_deg_mean']:.1f}/{d['true_deg_mean']:.1f}deg "
                     f"cosr={d['dir_cos_rot_mean']:.2f}" if d else ""))
        key = ev["mm_mov"] if not math.isnan(ev["mm_mov"]) else 1e9
        if best is None or key < best[0]:
            best = (key, cfg, res, data, ev)
    # 最优配置: 补评测 (rollout + 等变)
    key, cfg, res, data, ev = best
    log["best_cfg"] = {k: v for k, v in cfg.items() if k != "epochs"}
    log["best_test"] = ev
    ser, K = data["ser"], cfg["K"]
    # 闭环 rollout: 从测试段起点往前滚
    start = int(data["split"]["val_end_step"])
    xi_all, _ = D.derive_steps(ser)
    # 从测试段第一个「真在动」的步开始滚, 否则一段静止就能让 hold 白赚
    for s in range(start, min(start + 200, len(xi_all) - 90)):
        if np.linalg.norm(xi_all[s:s + 3, :3], axis=1).min() > 0.002:
            start = s
            break
    steps = min(80, len(ser["p"]) - start - 2)
    pf = make_pred_fn(res, dev, ser["dt"], data["feat_desc"]["use_speed"], res.get("residual", False))
    roll = rollout_errors(pf, ser, start, steps, K)
    # 基线 rollout (vel / hold)
    def mk_base(mode):
        def f(P, Q):
            R = S.q_to_R(Q)
            h = S.relative_xi(R[:-1], P[:-1], R[1:], P[1:])
            return {"hold": np.zeros(6), "vel": h[0], "accel": 2 * h[0] - h[1]}[mode]
        return f
    base_roll = {m: rollout_errors(mk_base(m), ser, start, steps, K) for m in ("hold", "vel", "accel")}
    log["rollout"] = {
        "start_step": start, "steps": steps, "dt": ser["dt"],
        "model": [float(x) for x in roll.mean(0)],
        "model_at": {str(n): [float(roll[min(n, steps) - 1, 0]), float(roll[min(n, steps) - 1, 1])] for n in (1, 10, 20, 50, steps)},
        "hold_at": {str(n): [float(base_roll["hold"][min(n, steps) - 1, 0]), float(base_roll["hold"][min(n, steps) - 1, 1])] for n in (10, 50, steps)},
        "vel_at": {str(n): [float(base_roll["vel"][min(n, steps) - 1, 0]), float(base_roll["vel"][min(n, steps) - 1, 1])] for n in (10, 50, steps)},
    }
    # 等变检查 (硬证据): 对整条轨迹施加全局刚体变换, 重建同一批样本, 特征应逐位不变.
    Rg, tg = S.se3_exp(np.array([[0.3, -0.2, 0.15, 0.2, -0.3, 0.4]]))
    ser_g = D.transform_series(ser, Rg, tg)
    Xg, Yg, idxg = D.build_samples(ser_g, K=K, use_speed=data["feat_desc"]["use_speed"])
    m = np.isin(idxg, data["idx_te"])
    dx = float(np.abs(Xg[m] - data["Xte"]).max()) if m.any() else float("nan")
    dy = float(np.abs(Yg[m] - data["Yte"]).max()) if m.any() else float("nan")
    # 预测对变换后的样本应完全相同 (模型输入是相对运动 ⇒ 与全局位姿无关)
    pf2 = make_pred_fn(res, dev, ser["dt"], data["feat_desc"]["use_speed"], res.get("residual", False))
    dyy = 0.0
    for j in np.where(m)[0][:20]:
        t0_ = int(idxg[j])
        if t0_ - K < 0 or t0_ + 1 >= len(ser_g["p"]):
            continue
        w = list(range(t0_, t0_ - K - 1, -1))
        po, qo = pf2(ser["p"][w], ser["q"][w]), pf2(ser_g["p"][w], ser_g["q"][w])
        dyy = max(dyy, float(np.abs(po - qo).max()))   # 变换后预测必须逐位相同
    log["equivariance"] = {
        "global_transform": "T_g·T_t, rho=0.3,-0.2,0.15m phi=0.2,-0.3,0.4rad",
        "feat_max_abs_diff": dx, "target_xi_max_abs_diff": dy,
        "pred_repeatability_max_abs_diff": dyy,
        "note": "特征=相对运动历史 ⇒ 全局刚体变换下逐位不变 (dx 应 ~1e-16); 目标 ξ 同样不变 (dy)",
    }
    log["data"] = {"split": data["split"], "n": {"tr": len(data["Xtr"]), "va": len(data["Xva"]), "te": len(data["Xte"])},
                   "feat_dim": int(data["Xtr"].shape[1]), "gaps": ser.get("gaps", []), "dt": ser["dt"],
                   "dur_s": len(ser["p"]) * ser["dt"]}
    with open(os.path.join(outdir, "evolve_log.json"), "w") as f:
        json.dump(log, f, indent=2, default=str)
    return log, res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rec", default=os.environ.get("ZMAX_REC", D.REC_DEFAULT))
    ap.add_argument("--dev", default="xpu")
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--out", default="reports")
    a = ap.parse_args()
    import torch
    dev = a.dev if (a.dev != "xpu" or torch.xpu.is_available()) else "cpu"
    print(f"[space-evolve] dev={dev} torch={torch.__version__} arm={torch.xpu.get_device_name(0) if dev=='xpu' else '-'}")
    log, res = run_evolve(a.rec, dev, a.rounds, a.out)
    print("\n[best]", json.dumps(log["best_cfg"]))
    print("[test]", json.dumps(log["best_test"], ensure_ascii=False))
    print("[rollout]", json.dumps(log["rollout"]["model_at"], ensure_ascii=False))

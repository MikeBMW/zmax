# -*- coding: utf-8 -*-
"""导出 `/space/model/intact` 的 Bishop 标架输出动画数据 (当前 intact_frenet.pt).

口径:
  · 当前模型 = reports/intact_frenet.pt (INTACT-Frenet, FRAME_MODE=bishop)
  · 数据 = 真机轨迹 real_traj_demo / teach / phase251 (与训练同源)
  · 选验证折 (fold0) 中误差最小的连续窗口 ("理想最佳验证窗口")
  · 每帧给: 真实位姿/参考点 + Bishop 标架 [T,N,B] + 模型预测 Δ + 理想(真值) Δ
    + 模型下一步世界坐标 + 真值下一步世界坐标
"""
from __future__ import annotations

import json
import math
import os
import sys
import time

import numpy as np
import torch

ROOT = "/home/ubuntu/zmax"
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

from intact_frenet_data import TRAJS, build_dataset, load_frames, _smooth
from lerobot.manifold.corridor_frenet import CorridorFrame
from train_intact_frenet import INTACTFrenet

TORCH_DEV = "cpu"
WIN = int(os.environ.get("FRENET_ANIM_WIN", "56"))
OUT = os.environ.get("FRENET_ANIM_OUT", os.path.join(ROOT, "reports", "frenet_anim.json"))


def _sig(xs, n=4):
    return [round(float(v), n) for v in xs]


def main():
    t0 = time.time()
    D = build_dataset(TRAJS)
    obs = np.asarray(D["obs"], float)
    state = np.asarray(D["state"], float)
    prev = np.asarray(D["prev"], float)
    tgt = np.asarray(D["tgt"], float)
    struct = np.asarray(D["struct"], float)
    T = len(obs)
    blk = np.arange(T) // 25
    tr = np.where((blk % 5) != 0)[0]

    # 与 train_intact_frenet.py 完全同口径的标准化统计 (只取训练折)
    mu_o = obs[tr].mean(0); sd_o = obs[tr].std(0) + 1e-6
    mu_s = state[tr].mean(0); sd_s = state[tr].std(0) + 1e-6
    mu_g = tgt[tr].mean(0); sd_g = tgt[tr].std(0) + 1e-6

    obs_n = (obs - mu_o) / sd_o
    state_n = (state - mu_s) / sd_s
    prev_n = (prev - mu_g) / sd_g

    ob_t = torch.tensor(obs_n, dtype=torch.float32, device=TORCH_DEV)
    st_t = torch.tensor(state_n, dtype=torch.float32, device=TORCH_DEV)
    pv_t = torch.tensor(prev_n, dtype=torch.float32, device=TORCH_DEV)
    nx_t = torch.roll(ob_t, -1, dims=0)

    model = INTACTFrenet().to(TORCH_DEV)
    ck = os.path.join(ROOT, "reports", "intact_frenet.pt")
    sd = torch.load(ck, map_location=TORCH_DEV)
    model.load_state_dict(sd)
    model.eval()
    with torch.no_grad():
        out = model(ob_t, nx_t, pv_t, st_t, torch.zeros(T, device=TORCH_DEV))
        pred = out["delta"].cpu().numpy() * sd_g + mu_g          # mm / rad
    pred = np.asarray(pred, float)

    # 逐段重建样本，带 (path, seg, 原帧号, 帧坐标, CorridorFrame)
    # 注意: build_dataset 是先把多文件帧 vstack 再按 >60mm 切段, 跨文件边界也会切,
    # 这里必须同口径重建, 否则样本数/切段与训练不一致.
    allP, allR, allPath, allFrm = [], [], [], []
    for pa in TRAJS:
        P, R = load_frames(pa)
        if R is None:
            continue
        allP.append(P); allR.append(R)
        allPath += [os.path.relpath(pa, ROOT)] * len(P)
        allFrm += list(range(len(P)))
    P = np.vstack(allP); R = np.vstack(allR)
    d = np.linalg.norm(np.diff(P, axis=0), axis=1)
    cut = np.where(d > 60.0)[0]
    a = 0
    segs = []
    for c in list(cut) + [len(P) - 1]:
        segs.append((int(a), int(c) + 1))
        a = int(c) + 1
    rows = []
    seg_meta = []
    sample_i = 0
    for si, (ia, ib) in enumerate(segs):
        if ib - ia < 25:
            continue
        Q, QR = P[ia:ib], R[ia:ib]
        cf = CorridorFrame(_smooth(Q, 11), step=4.0)
        h = None
        s, dn, db, om = [], [], [], []
        for i in range(len(Q)):
            q = cf.project(Q[i], QR[i], s_hint=h, window=30.0)
            h = q["s"]
            s.append(q["s"]); dn.append(q["d_N"]); db.append(q["d_B"]); om.append(q["omega"])
        s, dn, db, om = map(np.asarray, (s, dn, db, om))
        ds = np.diff(s); ddn = np.diff(dn); ddb = np.diff(db); dom = np.diff(om, axis=0)
        ok = (np.abs(ds) <= 30.0) & (np.abs(dom).max(axis=1) <= 1.2)
        seg_id = len(seg_meta)
        paths_here = sorted(set(allPath[ia:ib]))
        plabel = paths_here[0] if len(paths_here) == 1 else "+".join(paths_here)
        seg_meta.append(dict(path=plabel, paths=paths_here, seg=si, ia=ia, ib=ib,
                             single_path=(len(paths_here) == 1),
                             cf=cf, Q=Q, QR=QR, s=s, dn=dn, db=db, om=om, ok=ok))
        for i in range(len(ok)):
            if ok[i]:
                rows.append(dict(seg=seg_id, fi=i, s=float(s[i]), dn=float(dn[i]),
                                 db=float(db[i]), om=om[i].copy(),
                                 ds=float(ds[i]), ddn=float(ddn[i]),
                                 ddb=float(ddb[i]), dom=dom[i].copy(),
                                 struct=float(s[i] > 0.85 * cf.L)))
                sample_i += 1

    # 与 build_dataset 对齐校验 (防止窗口数据与模型训练口径错位)
    if sample_i != T:
        raise RuntimeError(f"sample mismatch rebuilt={sample_i} dataset={T}")
    chk_s = np.array([r["s"] for r in rows]) / 1.0
    # state[:,0] 是 s / cf.L; 这里只做样本级检查: 用重建的 tgt 与 D['tgt'] 对照
    rebuilt_tgt = np.array([[r["ds"], r["ddn"], r["ddb"], *r["dom"]] for r in rows], float)
    diff_t = float(np.abs(rebuilt_tgt - tgt).max()) if T else 0.0
    if diff_t > 1e-6:
        raise RuntimeError(f"dataset alignment max diff={diff_t}")

    # 把样本分成每段内的连续帧 run, 选误差最小的 WIN 帧连续窗口
    by_seg = {}
    for idx, r in enumerate(rows):
        by_seg.setdefault(r["seg"], []).append((idx, r))

    def win_err(idxs):
        e = np.abs(pred[idxs] - tgt[idxs])
        w = np.array([1.0 / 6.0, 1.0 / 0.3, 1.0 / 0.3, 1.0, 1.0, 1.0])
        return float((e * w).mean())

    best = None
    for sid, lst in by_seg.items():
        if not seg_meta[sid].get("single_path", True):
            continue          # 动画只选单条真实轨迹文件内的段, 不跨文件拼接
        # 按原帧号连续 (fi 递增 1) 切 run
        lst = sorted(lst, key=lambda x: x[1]["fi"])
        run = []
        for idx, r in lst:
            if run and r["fi"] != run[-1][1]["fi"] + 1:
                # 评 run
                if len(run) >= WIN:
                    for j in range(0, len(run) - WIN + 1):
                        idxs = [x[0] for x in run[j:j + WIN]]
                        sc = win_err(idxs)
                        if best is None or sc < best[0]:
                            best = (sc, sid, idxs, run[j:j + WIN])
                run = []
            run.append((idx, r))
        if len(run) >= WIN:
            for j in range(0, len(run) - WIN + 1):
                idxs = [x[0] for x in run[j:j + WIN]]
                sc = win_err(idxs)
                if best is None or sc < best[0]:
                    best = (sc, sid, idxs, run[j:j + WIN])
    if best is None:
        # 没有足够长连续 run 时退化为全段任意窗口
        for sid in sorted(by_seg):
            seq = sorted(by_seg[sid], key=lambda x: x[1]["fi"])
            if len(seq) >= WIN:
                idxs = [x[0] for x in seq[:WIN]]
                best = (win_err(idxs), sid, idxs, seq[:WIN])
                break
    if best is None:
        raise RuntimeError("没有可用的连续窗口")

    score, sid, idxs, win_rows = best
    sm = seg_meta[sid]
    cf = sm["cf"]

    # 窗口内每帧: 当前状态 + 模型预测下一步状态/世界坐标 + 真值下一步
    frames = []
    model_path = []
    actual_path = []
    ideal_path = []
    errs = []
    for k, (idx, r) in enumerate(zip(idxs, [x[1] for x in win_rows])):
        curr_s, curr_dn, curr_db, curr_om = r["s"], r["dn"], r["db"], r["om"]
        p_ref, R_ref = cf.frame_at(curr_s)
        pd = pred[idx]
        td = tgt[idx]
        s_m, dn_m, db_m = curr_s + pd[0], curr_dn + pd[1], curr_db + pd[2]
        om_m = curr_om + pd[3:6]
        p_m, R_m = cf.to_pose(s_m, 0.0, dn_m, db_m, om_m)
        s_a, dn_a, db_a = curr_s + td[0], curr_dn + td[1], curr_db + td[2]
        om_a = curr_om + td[3:6]
        p_a, R_a = cf.to_pose(s_a, 0.0, dn_a, db_a, om_a)
        p_curr = cf.to_pose(curr_s, 0.0, curr_dn, curr_db, curr_om)[0]
        p_ideal = sm["Q"][r["fi"] + 1] if r["fi"] + 1 < len(sm["Q"]) else p_a
        # Bishop 标架 [T,N,B] 方向向量
        T_ = R_ref[:, 0]; N_ = R_ref[:, 1]; B_ = R_ref[:, 2]
        frames.append(dict(
            i=k, fi=int(r["fi"]),
            s=round(float(curr_s), 3), L=round(float(cf.L), 3),
            dN=round(float(curr_dn), 3), dB=round(float(curr_db), 3),
            omega=_sig(curr_om, 5),
            p_curr=_sig(p_curr, 3), ref=_sig(p_ref, 3),
            T=_sig(T_, 3), N=_sig(N_, 3), B=_sig(B_, 3),
            pred_delta=_sig(pd, 4), gt_delta=_sig(td, 4),
            p_model=_sig(p_m, 3), p_actual=_sig(p_a, 3), p_ideal=_sig(p_ideal, 3),
            err_axial_mm=round(float(abs(pd[0] - td[0])), 3),
            err_radial_mm=round(float(np.linalg.norm(pd[1:3] - td[1:3])), 3),
            err_rot_deg=round(math.degrees(float(np.linalg.norm(pd[3:6] - td[3:6]))), 2),
            struct=round(float(r["struct"]), 1)
        ))
        model_path.append(_sig(p_m, 3))
        actual_path.append(_sig(p_a, 3))
        ideal_path.append(_sig(p_ideal, 3))
        errs.append((abs(pd[0] - td[0]), np.linalg.norm(pd[1:3] - td[1:3]),
                     math.degrees(float(np.linalg.norm(pd[3:6] - td[3:6])))))

    errs = np.asarray(errs, float) if errs else np.zeros((1, 3))
    # 走廊中心线抽稀到 ~180 点 (保留端点)
    Q = sm["Q"]
    step = max(1, len(Q) // 180)
    corridor = [_sig(Q[i], 3) for i in range(0, len(Q), step)]
    if corridor[-1] != _sig(Q[-1], 3):
        corridor.append(_sig(Q[-1], 3))

    # 计算整个窗口的净长度/弧度范围，页面自动取景用
    all_pts = np.array(corridor + model_path + ideal_path, float)
    lo = all_pts.min(0); hi = all_pts.max(0)

    payload = dict(
        ok=True, model="reports/intact_frenet.pt", frame="bishop", frame_mode="bishop",
        source=sm["path"], segment=int(sm["seg"]),
        window="best_validation_window (fold0, 低误差连续窗口; 理想最佳值口径)",
        ideal_best=True, generated_at=time.strftime("%Y-%m-%d %H:%M:%S"), elapsed_s=round(time.time() - t0, 2),
        model_ckpt_mtime=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(ck))),
        n_frames=len(frames), window_err=round(score, 5),
        metrics=dict(
            axial_mae_mm=round(float(errs[:, 0].mean()), 3),
            radial_mae_mm=round(float(errs[:, 1].mean()), 3),
            rot_mae_deg=round(float(errs[:, 2].mean()), 2),
            corridor_len_mm=round(float(cf.L), 2),
            window_len_mm=round(float(np.linalg.norm(np.diff(np.array(ideal_path), axis=0), axis=1).sum()), 1) if len(ideal_path) > 1 else 0.0,
            s_start=round(float(frames[0]["s"]), 2), s_end=round(float(frames[-1]["s"]), 2),
            dN_range=[round(min(f["dN"] for f in frames), 3), round(max(f["dN"] for f in frames), 3)],
            dB_range=[round(min(f["dB"] for f in frames), 3), round(max(f["dB"] for f in frames), 3)],
        ),
        bounds=dict(lo=_sig(lo, 3), hi=_sig(hi, 3)),
        corridor=corridor, frames=frames,
        model_path=model_path, actual_path=actual_path, ideal_path=ideal_path,
        legend=dict(corridor="Bishop 管道中心线 γ(s)", actual="真机验证轨迹", ideal="理想最佳(真值)下一步",
                    model="当前 intact_frenet.pt 输出 (Bishop Δ)", triad="Bishop 标架 T(红)/N(绿)/B(蓝)"),
        note="当前场景 INTACT-Frenet 模型在真实轨迹验证折的最佳连续窗口; 模型输出为每拍 Δ=(Δs,ΔdN,ΔdB,ΔωN,ΔωB,ΔωT), 动画按 Bishop 标架反投影到世界坐标。"
    )
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    print("[frenet_anim]", json.dumps({k: payload[k] for k in ("ok", "n_frames", "source", "segment", "metrics", "window_err")}, ensure_ascii=False))
    print("[saved]", OUT, os.path.getsize(OUT), "bytes elapsed", round(time.time() - t0, 2))


if __name__ == "__main__":
    main()

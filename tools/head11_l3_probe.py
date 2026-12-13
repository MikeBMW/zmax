#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🧪 ①-b 域内大脑探针: SmolVLA-LeWM 的潜变量能不能解出"下一步位移"(mm)。

为什么要换大脑: ① INTACT(metaworld 25 维) 实测 z→ΔX 打不过"不动"基线, 且它不认识本工位。
域内大脑是 SmolVLA+LeWM (4 维动作, peg 数据集 131,383 帧训练)。

三个特征集分开报 (归因清楚, 不许混着报"联合有效"):
  A  VLM 当前帧 emb        (z_t)            —— 有没有物理状态
  B  LeWM rollout emb      (给真实动作)      —— 未来潜在里有没有"走多远"
  C  A⧺B 拼接                                —— 组合
目标: Δp = (state[t+h][0:3] − state[t][0:3]) × 1000  (mm, 真值来自数据集 observation.state)
基线: zero(不动) / mean(训练集均值)   模型: ridge / MLP
折: leave-one-episode-out (按 episode 分组, 不随机打散, 防同轨迹泄漏)

判据: 最好模型 MAE 比 zero(不动) 低 ≥10% ⇒ "能解出方向", 才值得建头。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import socket
import sys
import time

import numpy as np

ROOT = "/home/ubuntu/zmax"
DS = os.path.join(ROOT, "external/lerobot-smolvla-lew/data/smolvla_peg_v8_d1")
SOCK = os.path.join(ROOT, "zmax_data/run/smolvla_model.sock")
SHM = "/dev/shm"
T_HIST = 3


def rpc(path: str, body: dict | None = None, timeout: float = 300.0) -> dict:
    data = b"" if body is None else json.dumps(body).encode()
    head = "%s %s HTTP/1.1\r\nHost: local\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % (
        "GET" if body is None else "POST", path, len(data))
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(SOCK)
    s.sendall(head.encode() + data)
    buf = b""
    while True:
        chunk = s.recv(65536)
        if not chunk:
            break
        buf += chunk
        if b"\r\n\r\n" in buf:
            hd, _, rest = buf.partition(b"\r\n\r\n")
            n = 0
            for ln in hd.split(b"\r\n")[1:]:
                k, _, v = ln.partition(b":")
                if k.strip().lower() == b"content-length":
                    n = int(v.strip() or 0)
            if n and len(rest) >= n:
                break
    s.close()
    return json.loads(buf.partition(b"\r\n\r\n")[2].decode("utf-8", "replace"))


def ridge_fit(X, Y, alpha=1.0):
    mu, sd = X.mean(0), X.std(0) + 1e-8
    Xs = (X - mu) / sd
    W = np.linalg.solve(Xs.T @ Xs + alpha * np.eye(Xs.shape[1]), Xs.T @ (Y - Y.mean(0)))
    return {"mu": mu, "sd": sd, "W": W, "b": Y.mean(0)}


def ridge_pred(m, X):
    return ((X - m["mu"]) / m["sd"]) @ m["W"] + m["b"]


def mlp_fit(X, Y, seed=0):
    import torch  # noqa: PLC0415
    torch.manual_seed(seed)
    mu, sd = X.mean(0), X.std(0) + 1e-8
    ym, ys = Y.mean(0), Y.std(0) + 1e-8
    Xs = torch.tensor((X - mu) / sd, dtype=torch.float32)
    Ys = torch.tensor((Y - ym) / ys, dtype=torch.float32)
    net = torch.nn.Sequential(torch.nn.Linear(Xs.shape[1], 64), torch.nn.GELU(),
                              torch.nn.Dropout(0.15), torch.nn.Linear(64, 32),
                              torch.nn.GELU(), torch.nn.Linear(32, Y.shape[1]))
    opt = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=3e-2)
    lossf = torch.nn.MSELoss()
    for _ in range(500):
        opt.zero_grad()
        lossf(net(Xs), Ys).backward()
        opt.step()
    return {"net": net, "mu": mu, "sd": sd, "ym": ym, "ys": ys}


def mlp_pred(m, X):
    import torch  # noqa: PLC0415
    with torch.no_grad():
        o = m["net"](torch.tensor((X - m["mu"]) / m["sd"], dtype=torch.float32)).numpy()
    return o * m["ys"] + m["ym"]


def r2(y, p):
    return 1.0 - ((y - p) ** 2).sum(0) / (((y - y.mean(0)) ** 2).sum(0) + 1e-12)


def evaluate(F, Y, groups, tag):
    """leave-one-group-out; 报 pooled R² 与 MAE(mm)。"""
    ug = sorted(set(groups))
    preds = {k: np.zeros_like(Y) for k in ("zero", "mean", "ridge", "mlp")}
    ok = True
    for g in ug:
        te = np.array([i for i, gg in enumerate(groups) if gg == g])
        tr = np.array([i for i, gg in enumerate(groups) if gg != g])
        if len(tr) < 20 or len(te) < 5:
            continue
        preds["zero"][te] = 0.0
        preds["mean"][te] = Y[tr].mean(0)
        preds["ridge"][te] = ridge_pred(ridge_fit(F[tr], Y[tr]), F[te])
        try:
            preds["mlp"][te] = mlp_pred(mlp_fit(F[tr], Y[tr]), F[te])
        except Exception as e:
            ok = False
            preds["mlp"][te] = np.nan
            print("  mlp 失败:", e)
    out = {"tag": tag, "n": int(len(Y)), "y_std_mm": [round(float(v), 2) for v in Y.std(0)]}
    for k, p in preds.items():
        if np.isnan(p).any():
            out[k] = None
            continue
        mae = np.abs(Y - p).mean(0)
        out[k] = {"r2_mean": round(float(r2(Y, p).mean()), 3),
                  "mae_mm": round(float(mae.mean()), 3),
                  "mae_per_dim": [round(float(v), 3) for v in mae]}
    base = out["zero"]["mae_mm"]
    best = min(out[m]["mae_mm"] for m in ("ridge", "mlp") if out.get(m))
    out["verdict"] = {"zero_mae_mm": base, "best_mae_mm": round(best, 3),
                      "gain_vs_zero_pct": round(100 * (base - best) / base, 1),
                      "pass": bool((base - best) / base >= 0.10)}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", default="0,1,2")
    ap.add_argument("--stride", type=int, default=8)
    ap.add_argument("--horizons", default="3,10", help="预测未来多少个视频帧 (25fps ⇒ 3≈0.12s, 10≈0.4s)")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    import cv2  # noqa: PLC0415
    import pyarrow.parquet as pq  # noqa: PLC0415

    st = rpc("/status")
    print("SmolVLA: ok=%s loaded=%s device=%s params=%sM" % (
        st.get("ok"), st.get("loaded"), st.get("device"), st.get("params_m")))
    if not st.get("loaded"):
        print("先 POST /warmup"); return 2

    eps = [int(x) for x in a.episodes.split(",") if x.strip() != ""]
    HZ = [int(x) for x in a.horizons.split(",") if x.strip() != ""]
    epi = pq.read_table(os.path.join(DS, "meta/episodes/chunk-000/file-000.parquet")).to_pylist()
    meta = {int(r["episode_index"]): r for r in epi}

    tbf = sorted(glob.glob(os.path.join(DS, "data/**/*.parquet"), recursive=True))[0]
    cols = pq.read_table(tbf, columns=["observation.state", "action", "episode_index"]).to_pylist()

    F_vlm, F_lew, F_cat, G = [], [], [], []
    Yd = {h: [] for h in HZ}
    t0 = time.time()
    for e in eps:
        m = meta.get(e)
        if m is None:
            print("无 episode %d" % e); continue
        f0, ln = int(m["dataset_from_index"]), int(m["length"])
        vf = os.path.join(DS, "videos/observation.image/chunk-000/file-%03d.mp4"
                          % int(m["videos/observation.image/file_index"]))
        cap = cv2.VideoCapture(vf)
        if not cap.isOpened():
            print("打不开视频 %s" % vf); continue
        # 视频 25fps / 状态 ~100Hz: episodes.jsonl 的 length 是状态行数, 视频帧数要单独数
        cap_probe = cv2.VideoCapture(vf)
        nv = int(cap_probe.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap_probe.release()
        if nv <= 0:
            print("ep%d 视频帧数读不到, 跳过" % e); continue
        k = (ln - 1) / max(1, nv - 1)                  # 视频帧 → 状态行 的换算
        idxs = list(range(T_HIST - 1, nv - 1 - max(HZ), a.stride))
        print("ep%d  状态 %d 行 / 视频 %d 帧 (%.2f 行/帧)  → 采 %d 个窗口" % (e, ln, nv, k, len(idxs)))
        for n, i in enumerate(idxs):
            frames = []
            for j in (i - 2, i - 1, i):
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(j))
                okf, im = cap.read()
                if not okf:
                    break
                frames.append(cv2.resize(im, (256, 256), interpolation=cv2.INTER_AREA))
            if len(frames) != 3:
                continue
            # 当前帧 (LeWM 初帧)
            cur = next(reversed(frames))
            px = np.stack([np.transpose(f[..., ::-1].astype(np.float32) / 255.0, (2, 0, 1))
                           for f in frames], 0)[None]                      # [1,3,3,H,W]
            curx = np.transpose(cur[..., ::-1].astype(np.float32) / 255.0, (2, 0, 1))[None]
            si = f0 + int(round(i * k))                                     # 状态行
            rows_a = [f0 + min(ln - 1, int(round((i + j) * k))) for j in range(max(HZ))]
            acts = np.asarray([cols[r]["action"] for r in rows_a], np.float32)   # 真实动作序列 (4D)
            p0 = os.path.join(SHM, "l3probe_in_%d_%d.npz" % (os.getpid(), n))
            p1 = os.path.join(SHM, "l3probe_lew_%d_%d.npz" % (os.getpid(), n))
            try:
                np.savez(p0, images=px)                       # numpy 不能进 JSON, 走 bag
                r1 = rpc("/stage/encode", {"bag": p0})
                os.remove(p0)
                if not r1.get("ok"):
                    raise RuntimeError(r1.get("reason") or r1)
                emb = np.asarray(np.load(r1["out_npz"])["embeds"], np.float32)   # [1,N,D]
                np.savez(p1, init_frame=curx, actions=acts)
                r2_ = rpc("/stage/lew", {"bag": p1})
                os.remove(p1)
                if not r2_.get("ok"):
                    raise RuntimeError(r2_.get("reason") or r2_)
                roll = np.asarray(np.load(r2_["out_npz"])["rollout_emb"], np.float32)  # [1,T,192]
            except Exception as ex:
                print("  窗口 %d 失败: %s" % (i, str(ex)[:120])); continue
            zv = emb.mean(axis=1).ravel()                       # VLM token 均值
            zl = roll.mean(axis=1).ravel()                      # rollout 帧均值
            p_now = np.asarray(cols[si]["observation.state"][0:3], float)
            F_vlm.append(zv); F_lew.append(zl); F_cat.append(np.concatenate([zv, zl]))
            for h in HZ:
                p_h = np.asarray(cols[min(ln - 1, f0 + int(round((i + h) * k)))]["observation.state"][0:3], float)
                Yd[h].append((p_h - p_now) * 1000.0)
            G.append(e)
            if (n + 1) % 20 == 0:
                print("   ep%d %d/%d  %.0fs" % (e, n + 1, len(idxs), time.time() - t0))
        cap.release()

    if len(G) < 60:
        print("样本太少 (%d)" % len(G)); return 3
    G = np.asarray(G)
    Fv, Fl, Fc = (np.asarray(x, np.float32) for x in (F_vlm, F_lew, F_cat))

    rep = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "horizons_frames": HZ,
           "episodes": eps, "stride": a.stride, "n": int(len(G)),
           "elapsed_s": round(time.time() - t0, 1), "by_horizon": {}}
    for h in HZ:
        Y = np.asarray(Yd[h], float)
        rep["by_horizon"][str(h)] = {
            "y_std_mm": [round(float(v), 2) for v in Y.std(0)],
            "A_vlm_to_dp": evaluate(Fv, Y, G, "VLM emb → Δp (h=%d)" % h),
            "B_lew_to_dp": evaluate(Fl, Y, G, "LeWM rollout → Δp (h=%d)" % h),
            "C_cat_to_dp": evaluate(Fc, Y, G, "VLM+LeWM → Δp (h=%d)" % h)}

    for h in HZ:
        print("\n===== 未来 %d 帧 (%.2fs @25fps)  Δp 标准差 %s mm =====" % (
            h, h / 25.0, rep["by_horizon"][str(h)]["y_std_mm"]))
        for k in ("A_vlm_to_dp", "B_lew_to_dp", "C_cat_to_dp"):
            d = rep["by_horizon"][str(h)][k]
            print("\n%s  (n=%d)" % (d["tag"], d["n"]))
            for m in ("zero", "mean", "ridge", "mlp"):
                v = d.get(m)
                if not v:
                    print("  %-6s 不可用" % m); continue
                print("  %-6s R² %+.3f  MAE %.2fmm [%s]" % (
                    m, v["r2_mean"], v["mae_mm"], " ".join("%.2f" % x for x in v["mae_per_dim"])))
            print("  → vs 不动基线: %+.1f%%   判定: %s" % (
                d["verdict"]["gain_vs_zero_pct"], "可解" if d["verdict"]["pass"] else "不可解"))

    out = a.out or os.path.join(ROOT, "reports", "head11_l3_probe_%s.json"
                                % time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print("\n报告: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

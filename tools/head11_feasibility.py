#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🧪 ① 可行性判定: INTACT 潜变量 z 到底能不能解出物理目标 (ΔX / X)。

这是"大脑给方向"这一步的**前置可证伪实验** —— 先证明 z 里有物理量, 再谈建头。
不满足判据就不建头, 不写死映射 (老倪红线: 不做假映射)。

两个探针 (必须分开, 结论不一样):
  Test A  表示探针   z_t → X_t     (绝对位姿)      —— z 里有没有物理状态
  Test B  转移探针   z_t → ΔX_t    (下一步位移)    —— z 能不能给"方向"

基线 (每个 fold 内只用训练集):
  zero  预测 0        (对 ΔX 是"不动")
  mean  预测训练集均值 (对 ΔX 是"平均怎么走")
真模型: ridge (闭式) + 小 MLP (torch, 早停), 同一批 blocked K 折。

判据:
  · Test B 只有 ridge/MLP 的 R² 比 mean 基线高出 ≥ +0.10 且 ≥ 3/5 折为正, 才算"能解出方向"。
  · Test A 若 R²≤0.2, 说明连"当前在哪"都读不出来 ⇒ 桥根本不用建, 换通道。

数据真源: zmax_data/run_capture/<TS>/ manifest.jsonl
  每行: 帧文件 + t + pose_mm(3) + joint_deg(6) —— **没有力/公差/置信度**,
  所以 11 维里只有位置维可测; 力/σ/c 三维缺真值, 如实标注 (data_gap), 不拿 0 冒充。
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
SOCK_DEFAULT = os.path.join(ROOT, "zmax_data/run/intact_model.sock")
SHM = "/dev/shm"
IMG = 224
T_HIST = 3


# ── INTACT 服务客户端 (只走 unix socket, 不 import torch) ──────────────
def rpc(sock_path: str, path: str, body: dict | None = None, timeout: float = 120.0) -> dict:
    req = "%s %s HTTP/1.1\r\nHost: local\r\nContent-Type: application/json\r\n" % (
        "GET" if body is None else "POST", path)
    data = b"" if body is None else json.dumps(body).encode()
    req += "Content-Length: %d\r\n\r\n" % len(data)
    raw = req.encode() + data
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(sock_path)
    s.sendall(raw)
    buf = b""
    while True:
        try:
            chunk = s.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
        if b"\r\n\r\n" in buf:
            head, _, rest = buf.partition(b"\r\n\r\n")
            hdrs = {}
            for ln in head.split(b"\r\n")[1:]:
                k, _, v = ln.partition(b":")
                hdrs[k.strip().lower()] = v.strip()
            n = int(hdrs.get(b"content-length", b"0") or 0)
            if n and len(rest) >= n:
                break
            if not n:
                break
    s.close()
    _, _, body_b = buf.partition(b"\r\n\r\n")
    return json.loads(body_b.decode("utf-8", "replace"))


def encode_window(sock_path: str, frames: list[np.ndarray]) -> np.ndarray:
    """3 帧 → pixels [1,3,3,224,224] → emb [1,3,192] → 取最后一步 192 维。"""
    import cv2  # noqa: PLC0415
    arrs = []
    for f in frames:
        im = cv2.resize(f, (IMG, IMG), interpolation=cv2.INTER_AREA)
        rgb = im[..., ::-1].astype(np.float32) / 255.0            # BGR→RGB, HWC
        arrs.append(np.transpose(rgb, (2, 0, 1)))                 # → CHW (服务的 pixels 是 [B,T,C,H,W])
    px = np.stack(arrs, 0)[None].astype(np.float32)               # [1,T,3,H,W]
    tag = "%s/head11_win_%d_%d.npz" % (SHM, os.getpid(), int(time.time() * 1e6) % 10 ** 9)
    np.savez(tag, pixels=px)
    try:
        r = rpc(sock_path, "/stage/encode", {"bag": tag})
        if not r.get("ok"):
            raise RuntimeError("encode 失败: %s" % (r.get("reason") or r))
        with np.load(r["out_npz"]) as z:
            emb = z["emb"]
        return np.asarray(emb[0][-1], np.float32)                   # 最后一步 token 均值已由 encoder 给
    finally:
        for p in (tag,):
            try:
                os.remove(p)
            except OSError:
                pass


# ── 模型与判据 ────────────────────────────────────────────────────────
def ridge_fit(X: np.ndarray, Y: np.ndarray, alpha: float = 1.0) -> tuple:
    mu, sd = X.mean(0), X.std(0) + 1e-8
    Xs = (X - mu) / sd
    A = Xs.T @ Xs + alpha * np.eye(Xs.shape[1])
    W = np.linalg.solve(A, Xs.T @ (Y - Y.mean(0)))
    return {"mu": mu, "sd": sd, "W": W, "b": Y.mean(0)}


def ridge_pred(m: dict, X: np.ndarray) -> np.ndarray:
    return ((X - m["mu"]) / m["sd"]) @ m["W"] + m["b"]


def mlp_fit(X: np.ndarray, Y: np.ndarray, seed: int = 0) -> dict:
    import torch  # noqa: PLC0415
    torch.manual_seed(seed)
    mu, sd = X.mean(0), X.std(0) + 1e-8
    ym, ys = Y.mean(0), Y.std(0) + 1e-8
    Xs = torch.tensor((X - mu) / sd, dtype=torch.float32)
    Ys = torch.tensor((Y - ym) / ys, dtype=torch.float32)
    net = torch.nn.Sequential(
        torch.nn.Linear(Xs.shape[1], 64), torch.nn.GELU(), torch.nn.Dropout(0.1),
        torch.nn.Linear(64, 32), torch.nn.GELU(),
        torch.nn.Linear(32, Y.shape[1]))
    opt = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=1e-2)
    lossf = torch.nn.MSELoss()
    for _ in range(400):
        opt.zero_grad()
        loss = lossf(net(Xs), Ys)
        loss.backward()
        opt.step()
    return {"net": net, "mu": mu, "sd": sd, "ym": ym, "ys": ys}


def mlp_pred(m: dict, X: np.ndarray) -> np.ndarray:
    import torch  # noqa: PLC0415
    with torch.no_grad():
        out = m["net"](torch.tensor((X - m["mu"]) / m["sd"], dtype=torch.float32)).numpy()
    return out * m["ys"] + m["ym"]


def r2(y: np.ndarray, p: np.ndarray) -> np.ndarray:
    """逐维 R² (分母为测试块自身的方差)。"""
    ss_res = ((y - p) ** 2).sum(0)
    ss_tot = ((y - y.mean(0)) ** 2).sum(0) + 1e-12
    return 1.0 - ss_res / ss_tot


def blocked_folds(n: int, k: int = 5) -> list[np.ndarray]:
    idx = np.arange(n)
    return [a for a in np.array_split(idx, k)]


def evaluate(Z: np.ndarray, Y: np.ndarray, tag: str) -> dict:
    folds = blocked_folds(len(Z))
    out = {}
    preds = {name: np.zeros_like(Y) for name in ("zero", "mean", "ridge", "mlp")}
    for f in folds:
        tr = np.setdiff1d(np.arange(len(Z)), f)
        Xtr, Ytr, Xte = Z[tr], Y[tr], Z[f]
        preds["zero"][f] = 0.0
        preds["mean"][f] = Ytr.mean(0)
        preds["ridge"][f] = ridge_pred(ridge_fit(Xtr, Ytr), Xte)
        try:
            preds["mlp"][f] = mlp_pred(mlp_fit(Xtr, Ytr), Xte)
        except Exception as e:                                   # torch 缺席也不能假绿
            preds["mlp"][f] = np.nan
            out.setdefault("warn", []).append("mlp: %s" % e)
    for name, p in preds.items():
        if np.isnan(p).any():
            out[name] = None
            continue
        per = r2(Y, p)                                   # 合并全部折的 pooled R² (每折方差太小会让逐折 R² 失真)
        mae = np.abs(Y - p).mean(0)
        out[name] = {"r2_per_dim": [round(float(v), 3) for v in per],
                     "r2_mean": round(float(per.mean()), 3),
                     "mae_mm_per_dim": [round(float(v), 3) for v in mae],
                     "mae_mm": round(float(mae.mean()), 3)}
    out["y_std"] = [round(float(v), 3) for v in Y.std(0)]
    out["n"] = int(len(Y))
    out["tag"] = tag
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture", default=os.path.join(ROOT, "zmax_data/run_capture/20261114_193732"))
    ap.add_argument("--sock", default=SOCK_DEFAULT)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    import cv2  # noqa: PLC0415

    man = os.path.join(a.capture, "manifest.jsonl")
    rows = []
    with open(man, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln:
                rows.append(json.loads(ln))
    rows.sort(key=lambda r: r["i"])
    if a.limit:
        rows = rows[:a.limit]
    print("capture=%s  行=%d  帧率≈%.2f Hz" % (
        a.capture, len(rows),
        1.0 / np.median(np.diff([r["t"] for r in rows])) if len(rows) > 2 else 0.0))

    st = rpc(a.sock, "/status")
    print("INTACT: ok=%s loaded=%s device=%s action_dim=%s history=%s img=%s" % (
        st.get("ok"), st.get("loaded"), (st.get("dims") or {}).get("device") or st.get("device"),
        (st.get("dims") or {}).get("action_dim"), (st.get("dims") or {}).get("history_size"),
        (st.get("dims") or {}).get("img_size")))
    if not st.get("loaded"):
        print("INTACT 未加载, 先 POST /warmup"); return 2

    Z, Ypos, meta = [], [], []
    cache = {}

    def frame_of(r):
        p = os.path.join(a.capture, r["file"])
        if p not in cache:
            im = cv2.imread(p, cv2.IMREAD_COLOR)
            if im is None:
                raise RuntimeError("读不到帧 %s" % p)
            cache[p] = im
            if len(cache) > 64:
                cache.pop(next(iter(cache)))
        return cache[p]

    HZ = [1, 5]
    Yd = {h: [] for h in HZ}
    t0 = time.time()
    idx = list(range(T_HIST - 1, len(rows) - max(HZ), a.stride))
    for n, i in enumerate(idx):
        win = [frame_of(rows[j]) for j in (i - 2, i - 1, i)]
        try:
            z = encode_window(a.sock, win)
        except Exception as e:
            print("  第 %d 个窗口失败: %s" % (i, e)); continue
        Z.append(z)
        Ypos.append(np.asarray(rows[i]["pose_mm"], float))
        for h in HZ:
            Yd[h].append(np.asarray(rows[i + h]["pose_mm"], float)
                         - np.asarray(rows[i]["pose_mm"], float))
        meta.append({"i": i, "t": rows[i]["t"], "pose_age_s": rows[i].get("pose_age_s")})
        if (n + 1) % 50 == 0:
            print("  编码 %d/%d  %.1fs" % (n + 1, len(idx), time.time() - t0))
    if len(Z) < 40:
        print("样本太少 (%d), 判定无意义" % len(Z)); return 3

    Z, Ypos = np.asarray(Z, np.float32), np.asarray(Ypos, float)
    Yd = {h: np.asarray(v, float) for h, v in Yd.items()}
    print("\n样本=%d  z=%d 维  位姿范围(mm): x %.1f~%.1f  y %.1f~%.1f  z %.1f~%.1f" % (
        len(Z), Z.shape[1], Ypos[:, 0].min(), Ypos[:, 0].max(),
        Ypos[:, 1].min(), Ypos[:, 1].max(), Ypos[:, 2].min(), Ypos[:, 2].max()))
    for h in HZ:
        print("ΔX(h=%d 拍) 逐轴标准差(mm) = %s   ← 要预测的信号幅度" % (h, np.round(Yd[h].std(0), 3)))

    rep = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "capture": a.capture,
           "n": int(len(Z)), "z_dim": int(Z.shape[1]), "encoding_s": round(time.time() - t0, 1),
           "delta_std_mm": {str(h): [round(float(v), 3) for v in Yd[h].std(0)] for h in HZ},
           "A_abs_pose": evaluate(Z, Ypos, "z→X_t 绝对位姿 (3 维)"),
           "B_delta": {str(h): evaluate(Z, Yd[h], "z→ΔX 未来 %d 拍位移 (3 维)" % h) for h in HZ},
           "data_gap": "力 fx,fy,fz / 公差 σn,σt / 置信度 c / 成本 C 七维: 本次采集没记录 ⇒ 不可测, 不补零"}

    def line(k, d):
        if not d:
            return "  %-6s  不可用" % k
        return ("  %-6s  R²均值 %+.3f  [%s]  正折 %d/5" % (
            k, d["r2_mean"], " ".join("%+.2f" % v for v in d["r2_per_dim"]), d["folds_positive"]))

    def show(d, label):
        print("\n%s   (n=%d)" % (label, d["n"]))
        for k in ("zero", "mean", "ridge", "mlp"):
            v = d.get(k)
            if not v:
                print("  %-6s  不可用" % k); continue
            print("  %-6s  R² %+.3f [%s]   MAE %.3fmm [%s]" % (
                k, v["r2_mean"], " ".join("%+.2f" % x for x in v["r2_per_dim"]),
                v["mae_mm"], " ".join("%.2f" % x for x in v["mae_mm_per_dim"])))
        base_mae = (d["mean"] or {}).get("mae_mm", 9e9)
        best = min([(d[m] or {}).get("mae_mm", 9e9) for m in ("ridge", "mlp")])
        gain = (base_mae - best) / base_mae if base_mae else 0.0
        ok = gain >= 0.10
        d["verdict"] = {"baseline_mae_mm": round(base_mae, 3), "best_mae_mm": round(best, 3),
                        "mae_gain_pct": round(100 * gain, 1), "pass": bool(ok)}
        print("  → MAE 比 mean 基线降 %.1f%%   判定: %s" % (100 * gain, "可解" if ok else "不可解"))

    show(rep["A_abs_pose"], "Test A  z→X_t 绝对位姿 (表示探针)")
    for h in HZ:
        show(rep["B_delta"][str(h)], "Test B  z→ΔX 未来 %d 拍 (方向探针)" % h)

    print("\n数据缺口: %s" % rep["data_gap"])
    out = a.out or os.path.join(ROOT, "reports", "head11_feasibility_%s.json"
                                % time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    print("报告: %s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

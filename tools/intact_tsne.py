#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🎨 INTACT 潜变量 t-SNE 可视化 (真数据, 不造点)。

做什么:
  1) 渲染 metaworld 四任务 (push / door-open / drawer-open / button-press) —— INTACT 训练域
  2) 采集本工位四类真实画面 (peg 数据集 / 臂扫场 D435 / AOI 特写 / 托盘细节)
  3) 逐批送 /stage/encode 取 emb [B,1,192] → 按类聚合
  4) t-SNE 2D/3D + 有效秩 (协方差谱熵指数) → 暗色 PNG + meta JSON

为什么这么做: 潜变量在 192 维看不见; t-SNE 把"相对距离"压到 2 维, 只用来看
**类间是否分得开 / 类内是否致密**。t-SNE 的绝对坐标没有意义, 不要拿它当坐标用。

用法:
  PYTHONPATH=src ./gui-venv311/bin/python tools/intact_tsne.py --per-class 40
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import socket
import time

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "zmax_data", "reports", "intact_tsne")
BAG = "/dev/shm/intact_tsne_bag_%d.npz"
SOCK = os.path.join(REPO, "zmax_data", "run", "intact_model.sock")
COLORS = ["#7E57C2", "#26A69A", "#FFA726", "#EF5350"]


# ───────────────────────── 传输 ─────────────────────────
def rpc(path, payload, timeout=600):
    import http.client

    class _U(http.client.HTTPConnection):
        def __init__(self):
            super().__init__("localhost", timeout=timeout)

        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(timeout)
            self.sock.connect(SOCK)

    c = _U()
    c.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
    r = c.getresponse()
    body = r.read()
    if r.status != 200:
        raise RuntimeError("HTTP %d: %s" % (r.status, body[:300]))
    return json.loads(body)


def encode(frames_hwc: list, bs: int = 16) -> np.ndarray:
    """[HWC uint8]... → [n,192] (ViT cls token 过 projector, 与 /stage/encode 同口径)。"""
    outs = []
    for i in range(0, len(frames_hwc), bs):
        chunk = frames_hwc[i:i + bs]
        px = np.stack([np.transpose(f, (2, 0, 1)) for f in chunk]).astype(np.float32) / 255.0
        px = px[:, None]                                        # [B,1,3,H,W]
        p = BAG % i
        np.savez(p, pixels=px)
        d = rpc("/stage/encode", {"bag": p})
        z = np.load(d["out_npz"])["emb"].reshape(len(chunk), -1)  # [B,192]
        outs.append(z.astype(np.float32))
        os.unlink(p)
    return np.concatenate(outs, 0)


# ───────────────────────── 采图 ─────────────────────────
def _fit(img, size=480):
    import cv2
    if img is None:
        return None
    if img.shape[0] != size or img.shape[1] != size:
        img = cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    else:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    return img


def metaworld_frames(task: str, n: int, seed: int = 0) -> list:
    """官方域: 每个任务 reset→随机动作, 均匀抽 n 帧 (真渲染, 不是截图堆)。"""
    import metaworld
    mt = metaworld.MT1(task)
    env = mt.train_classes[task](render_mode="rgb_array")
    tasks = [t for t in mt.train_tasks if t.env_name == task]
    out = []
    epi = 0
    while len(out) < n and epi < 12:
        env.set_task(tasks[(seed + epi) % len(tasks)])
        env.reset(seed=seed * 100 + epi)
        for k in range(0, 200, 4):
            for _ in range(4):
                env.step(np.clip(env.action_space.sample(), -1, 1))
            f = env.render()
            if f is not None and k % 8 == 0:
                out.append(np.ascontiguousarray(f))
            if len(out) >= n:
                break
        epi += 1
    env.close()
    return out[:n]


def video_frames(path: str, n: int) -> list:
    import cv2
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 1
    out = []
    for i in np.linspace(0, max(total - 2, 0), n).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, fr = cap.read()
        if ok:
            out.append(_fit(fr))
    cap.release()
    return [f for f in out if f is not None]


def image_files(pattern: str, n: int) -> list:
    import cv2
    fs = sorted(glob.glob(pattern))
    if not fs:
        return []
    if len(fs) > n:
        idx = np.linspace(0, len(fs) - 1, n).astype(int)
        fs = [fs[i] for i in idx]
    return [f for f in (_fit(cv2.imread(p)) for p in fs) if f is not None]


# ───────────────────────── 指标 ─────────────────────────
def eff_rank(z: np.ndarray) -> float:
    """有效秩 = exp(谱熵): 协方差特征值归一化后的熵指数。越接近 1 越"塌", 越大信息维度越高。"""
    z = np.asarray(z, float)
    z = z - z.mean(0, keepdims=True)
    cov = np.cov(z, rowvar=False)
    ev = np.linalg.eigvalsh(cov)
    ev = ev[ev > 0]
    p = ev / ev.sum()
    p = p[p > 1e-12]
    return float(np.exp(-(p * np.log(p)).sum()))


def tsne(z: np.ndarray, dims: int, seed: int = 42):
    from sklearn.manifold import TSNE
    perp = float(min(30, max(5, (len(z) - 1) / 4.0)))
    kw = dict(n_components=dims, perplexity=perp, init="pca", random_state=seed)
    try:
        t = TSNE(max_iter=1000, **kw)
    except TypeError:                                            # 老版 sklearn 只认 n_iter
        t = TSNE(n_iter=1000, **kw)
    return t.fit_transform(z), perp


def plot(groups: dict, labels_order: list, emb2, emb3, rank_val: float, n_total: int,
         title: str, png: str, extra: str = ""):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    matplotlib.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Serif CJK SC",
                                             "WenQuanYi Zen Hei", "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False          # 中文环境负号不显示成方块

    fig = plt.figure(figsize=(15.2, 6.2), facecolor="#0d1117")
    ax1 = fig.add_subplot(1, 2, 1, facecolor="#0d1117")
    ax2 = fig.add_subplot(1, 2, 2, projection="3d", facecolor="#0d1117")
    for i, name in enumerate(labels_order):
        m = groups[name]["mask"]
        ax1.scatter(emb2[m, 0], emb2[m, 1], c=COLORS[i % 4], s=9, alpha=0.7,
                    linewidths=0, label="%s (%d)" % (name, int(m.sum())))
        ax2.scatter(emb3[m, 0], emb3[m, 1], emb3[m, 2], c=COLORS[i % 4], s=10,
                    alpha=0.85, linewidths=0, label=name, depthshade=False)
    ax1.set_title("2D t-SNE", color="#e6edf3", fontsize=13, pad=10)
    ax2.set_title("3D t-SNE", color="#e6edf3", fontsize=13, pad=10)
    for ax in (ax1, ax2):
        ax.tick_params(colors="#7d8590", labelsize=8)
        for s in ax.get_xticklabels() + ax.get_yticklabels():
            s.set_color("#7d8590")
        ax.grid(color="#21262d", lw=0.6)
        if ax is ax1:
            for sp in ax.spines.values():
                sp.set_color("#30363d")
    ax2.zaxis.set_tick_params(colors="#7d8590", labelsize=8)
    # 3D 画布默认是不透明灰板, 会把点全遮住 —— 四块 pane 必须透明
    for _ax in (ax2.xaxis, ax2.yaxis, ax2.zaxis):
        _ax.pane.set_facecolor((0, 0, 0, 0))
        _ax.pane.set_edgecolor("#30363d")
        _ax._axinfo["grid"]["color"] = "#21262d"
        _ax._axinfo["grid"]["linewidth"] = 0.5
    leg = ax1.legend(loc="best", fontsize=9, framealpha=0.15, facecolor="#161b22",
                     edgecolor="#30363d", labelcolor="#e6edf3")
    fig.suptitle("%s    rank %.1f | n=%d   %s" % (title, rank_val, n_total, extra),
                 color="#e6edf3", fontsize=12, y=0.975)
    try:
        fig.tight_layout(rect=(0, 0, 1, 0.95))
    except Exception:                                            # 3D 轴装饰会把边距算爆, 交给 bbox_inches
        pass
    os.makedirs(os.path.dirname(png), exist_ok=True)
    fig.savefig(png, dpi=140, facecolor="#0d1117", bbox_inches="tight")
    plt.close(fig)
    return png


# ───────────────────────── 主流程 ─────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-class", type=int, default=40)
    ap.add_argument("--only", default="both", choices=["both", "metaworld", "field"])
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    _lock = os.path.join(OUT, "RUNNING")
    with open(_lock, "w", encoding="utf-8") as _lf:
        _lf.write(str(os.getpid()))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    meta = {"ts": time.time(), "ts_str": time.strftime("%Y-%m-%d %H:%M:%S"),
            "per_class": a.per_class, "seed": a.seed, "panels": {}, "ms": {}}

    # ── 面板 A: metaworld 四任务 (INTACT 训练同域)
    if a.only in ("both", "metaworld"):
        t1 = time.time()
        tasks = ["push-v3", "door-open-v3", "drawer-open-v3", "button-press-v3"]
        names = ["Push", "DoorOpen", "DrawerOpen", "ButtonPress"]
        groups, Z, Y = {}, [], []
        for i, (task, nm) in enumerate(zip(tasks, names)):
            fr = metaworld_frames(task, a.per_class, seed=a.seed)
            if len(fr) < 5:
                print("⚠️ %s 只渲染到 %d 帧, 跳过" % (task, len(fr)))
                continue
            z = encode(fr)
            groups[nm] = {"n": len(z), "task": task}          # 掩码等拼完再用 Y 建
            Z.append(z)
            print("  %-12s %3d 帧 encode 完  (%.1fs)" % (nm, len(z), time.time() - t1))
        if len(Z) >= 2:
            Z = np.concatenate(Z, 0)
            y = []
            for i, nm in enumerate([n for n in names if n in groups]):
                y += [i] * groups[nm]["n"]
            Y = np.array(y)
            for i, nm in enumerate([n for n in names if n in groups]):
                groups[nm] = {"mask": (Y == i), "n": int((Y == i).sum()), "task": groups[nm]["task"]}
            e2, perp = tsne(Z, 2, a.seed)
            e3, _ = tsne(Z, 3, a.seed)
            rk = eff_rank(Z)
            png = os.path.join(OUT, "tsne_metaworld_%s.png" % stamp)
            plot(groups, [n for n in names if n in groups], e2, e3, rk, len(Z),
                 "INTACT 潜变量 · metaworld 四任务", png, extra="perplexity %.0f" % perp)
            meta["panels"]["metaworld"] = {
                "png": os.path.relpath(png, REPO), "n": int(len(Z)), "dims": int(Z.shape[1]),
                "rank_eff": round(rk, 2), "perplexity": perp,
                "classes": {k: v["n"] for k, v in groups.items()},
                "rank_per_class": {k: round(eff_rank(Z[v["mask"]]), 2) for k, v in groups.items()},
                "latents": os.path.relpath(os.path.join(OUT, "latents_metaworld_%s.npz" % stamp), REPO),
                "source": "metaworld 官方渲染 (MT1, render_mode=rgb_array)",
            }
            np.savez(os.path.join(OUT, "latents_metaworld_%s.npz" % stamp), z=Z, y=Y)
            meta["ms"]["metaworld"] = round((time.time() - t1) * 1000, 1)

    # ── 面板 B: 本工位四类真实画面 (诚实: 每类帧数就是实际采到的)
    if a.only in ("both", "field"):
        t1 = time.time()
        peg_mp4 = os.path.join(REPO, "external/lerobot-smolvla-lew/data/smolvla_peg_v8_d1/"
                               "videos/observation.image/chunk-000/file-000.mp4")
        cap_dir = sorted(glob.glob(os.path.join(REPO, "zmax_data/run_capture/*/frames")))[-1]
        src = {
            "peg数据集": video_frames(peg_mp4, a.per_class) if os.path.exists(peg_mp4) else [],
            "臂扫场D435": image_files(os.path.join(cap_dir, "*.jpg"), a.per_class) if cap_dir else [],
            "AOI特写": image_files(os.path.join(REPO, "zmax_data/aoi_frames/*.png"), a.per_class),
            "托盘细节": image_files(os.path.join(REPO, "zmax_data/tray/*.jpg"), a.per_class)
                        + image_files(os.path.join(REPO, "zmax_data/tray14_top.png"), 1),
        }
        groups, Z = {}, []
        for nm, fr in src.items():
            if len(fr) < 2:
                print("⚠️ %s 只有 %d 帧, 跳过" % (nm, len(fr)))
                continue
            z = encode(fr)
            Z.append(z)
            groups[nm] = {"n": len(z)}
            print("  %-12s %3d 帧 encode 完  (%.1fs)" % (nm, len(z), time.time() - t1))
        if len(Z) >= 2:
            names = [n for n in src if n in groups]
            Z = np.concatenate(Z, 0)
            Y = np.concatenate([[i] * groups[nm]["n"] for i, nm in enumerate(names)])
            for i, nm in enumerate(names):
                groups[nm] = {"mask": (Y == i), "n": int((Y == i).sum())}
            e2, perp = tsne(Z, 2, a.seed)
            e3, _ = tsne(Z, 3, a.seed)
            rk = eff_rank(Z)
            png = os.path.join(OUT, "tsne_field_%s.png" % stamp)
            plot(groups, names, e2, e3, rk, len(Z),
                 "INTACT 潜变量 · 本工位四类画面", png, extra="perplexity %.0f" % perp)
            meta["panels"]["field"] = {
                "png": os.path.relpath(png, REPO), "n": int(len(Z)), "dims": int(Z.shape[1]),
                "rank_eff": round(rk, 2), "perplexity": perp,
                "classes": {k: v["n"] for k, v in groups.items()},
                "rank_per_class": {k: round(eff_rank(Z[v["mask"]]), 2) for k, v in groups.items()},
                "latents": os.path.relpath(os.path.join(OUT, "latents_field_%s.npz" % stamp), REPO),
                "source": "本机真数据: peg 数据集视频 / run_capture 臂扫场 / AOI 抓拍 / 托盘截图",
            }
            np.savez(os.path.join(OUT, "latents_field_%s.npz" % stamp), z=Z, y=Y)
            meta["ms"]["field"] = round((time.time() - t1) * 1000, 1)

    meta["total_s"] = round(time.time() - t0, 1)
    latest = os.path.join(OUT, "latest.json")
    tmp = latest + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    os.replace(tmp, latest)
    print(json.dumps(meta, ensure_ascii=False, indent=1)[:1200])
    try:
        os.unlink(_lock)                                     # 算完才删; 崩了留着也带 pid 可判活
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

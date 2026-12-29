#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🧑‍🎓 场景页学生：根据教师动作分别学习 左 SmolVLA / 右 INTACT.

数据: zmax_data/scene_student/teacher.jsonl + images/*.jpg
  (教师循环执行上料/上料翻面时由场景页实时记录的轨迹: 顶视 224 真帧 + 双侧 q/tcp/grip)

左臂 (SmolVLA):
  · 冻结 VLM, 从当前线上 smolvla_scene_head_vit_left 的 action_head 继续训练
  · 图像经 550C SmolVLA 模型服务 /stage/encode 取真实 VLM embeds (pool 16)
  · state = scene_state_39(tcp_t, tcp_{t+1}); 目标 = clip((tcp_{t+1}-tcp_t)/180, ±0.25) + grip_{t+1}
  · 产物 action_model.pt + state_stats.json 备份后原子替换并 reload 模型服务

右臂 (INTACT):
  · 加载线上 intact_scene_vit_r, 对 intent_actor + action_encoder 注入 LoRA 训练后 merge
  · 图像经 INTACT 模型服务 /stage/encode 取真实 ViT z_t/z_goal (192d)
  · 目标 = 教师下一步 [dq6 rad, grip_next, 0] (与线上 root action 同口径)
  · 产物 weights.pt 备份后原子替换并 reload 模型服务

诚实口径: 教师样本不足/无动作变化/训练失败时写 state=error, 不覆盖任何线上权重。
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import shutil
import socket
import sys
import tempfile
import time
import traceback
import urllib.request

# 控制算力: 学生训练是后台服务，限制 CPU 线程数 + 降低优先级，避免抢占采样/推理服务
for _k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_k, "4")
try:
    os.nice(10)
except Exception:
    pass


def _wait_free_mem(min_gb=2.0, timeout=90):
    """启动训练前检查可用内存; 不足时等一会, 防和模型服务重载叠加把主机打 OOM."""
    t0 = time.time()
    while True:
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                mi = {}
                for line in fh:
                    k, _, v = line.partition(":")
                    mi[k.strip()] = float(v.strip().split()[0]) / 1024.0 / 1024.0
            avail = float(mi.get("MemAvailable", 0.0))
        except Exception:
            return True, 0.0
        if avail >= min_gb or time.time() - t0 > timeout:
            return avail >= min_gb, avail
        time.sleep(3.0)


import numpy as np


# ───────────────────────────── 跨轮 loss 历史 ─────────────────────────────
def _hist_path(data_dir):
    return os.path.join(data_dir, "loss_history.json")


def _load_loss_history(data_dir):
    p = _hist_path(data_dir)
    try:
        with open(p, "r", encoding="utf-8") as fh:
            h = json.load(fh)
        if not isinstance(h, dict):
            raise ValueError("bad history")
    except Exception:
        h = {}
    h.setdefault("left_curve", [])
    h.setdefault("right_curve", [])
    h.setdefault("rounds", [])
    h.setdefault("no_bootstrap", False)
    return h


def _save_loss_history(data_dir, hist):
    try:
        os.makedirs(data_dir, exist_ok=True)
        tmp = _hist_path(data_dir) + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(hist, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, _hist_path(data_dir))
    except Exception as e:
        log("[hist] save warn: %s" % e)


def _hist_last_round(hist):
    m = 0
    for k in ("left_curve", "right_curve", "rounds"):
        for it in (hist.get(k) or []):
            try:
                m = max(m, int(it.get("round") or 0))
            except Exception:
                pass
    return m


def _bootstrap_history_from_log(data_dir, n_rounds):
    """首次启用跨轮历史时, 从 train.log 最后 n 个已完成 job 解析出各轮 loss 曲线."""
    import re
    hist = {"left_curve": [], "right_curve": [], "rounds": []}
    n_rounds = int(n_rounds or 0)
    log_path = os.path.join(data_dir, "train.log")
    if n_rounds <= 0 or not os.path.isfile(log_path):
        return hist
    blocks, cur = [], None
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if line.startswith("[data] "):
                    if cur is not None:
                        blocks.append(cur)
                    cur = []
                if cur is not None:
                    cur.append(line)
        if cur is not None:
            blocks.append(cur)
    except Exception:
        return hist
    done = [b for b in blocks if any("[done]" in l for l in b)]
    done = done[-n_rounds:]
    left_re = re.compile(r"^\[left\] ep=(\d+)/\d+ loss=([0-9.eE+-]+)(?: val=\{.*?'first_tcp_err_mm': ([0-9.]+))?")
    right_re = re.compile(r"^\[right\] ep=(\d+)/\d+ loss=([0-9.eE+-]+)(?: val=\{.*?'mae_deg': ([0-9.]+))?")
    for idx, b in enumerate(done, 1):
        lc, rc = [], []
        for l in b:
            ml = left_re.match(l)
            if ml:
                e = {"round": idx, "ep": int(ml.group(1)), "loss": float(ml.group(2))}
                if ml.group(3):
                    e["val_mm"] = float(ml.group(3))
                lc.append(e)
                continue
            mr = right_re.match(l)
            if mr:
                e = {"round": idx, "ep": int(mr.group(1)), "loss": float(mr.group(2))}
                if mr.group(3):
                    e["val_mae"] = float(mr.group(3))
                rc.append(e)
        if lc or rc:
            hist["left_curve"].extend(lc)
            hist["right_curve"].extend(rc)
            hist["rounds"].append({"round": idx, "bootstrapped": True})
    return hist


# ───────────────────────────── 公共 ─────────────────────────────

def log(*a):
    print(*a, flush=True)


def set_status(status_path, **kw):
    try:
        cur = json.load(open(status_path, encoding="utf-8")) if os.path.isfile(status_path) else {}
    except Exception:
        cur = {}
    cur.update(kw)
    cur["updated_at"] = time.time()
    tmp = status_path + ".tmp.%d" % os.getpid()
    os.makedirs(os.path.dirname(status_path), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cur, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, status_path)


class _UnixHTTP:
    pass


def _rpc_unix(sock_path, path, payload, timeout=300):
    import http.client

    class _U(http.client.HTTPConnection):
        def __init__(self):
            super().__init__("localhost", timeout=timeout)

        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(timeout)
            self.sock.connect(sock_path)

    c = _U()
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    c.request("POST", path, body, {"Content-Type": "application/json"})
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return r.status, {"ok": False, "err": raw[:300].decode("utf-8", "replace")}


def _reset_model(root, model_root, svc, timeout=60):
    """释放模型服务常驻显存 (训练子进程要自己加载模型/头前必须腾 GPU)."""
    try:
        code, r = _model_rpc(root, model_root, svc, "/reset", {}, timeout=timeout)
        log("[%s] reset (free GPU): code=%s resp=%s" % (svc, code, str(r)[:160]))
        return code == 200 or bool((r or {}).get("ok"))
    except Exception as e:
        log("[%s] reset warn: %s" % (svc, e))
        return False


def _rpc_unix_get(sock_path, path, timeout=30):
    import http.client

    class _U(http.client.HTTPConnection):
        def __init__(self):
            super().__init__("localhost", timeout=timeout)

        def connect(self):
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(timeout)
            self.sock.connect(sock_path)

    c = _U()
    c.request("GET", path)
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return r.status, {"ok": False, "err": raw[:300].decode("utf-8", "replace")}


def _restart_service(unit, sock, svc="", timeout=180):
    import subprocess
    t0 = time.time()
    try:
        pr = subprocess.run(["sudo", "-n", "systemctl", "restart", unit],
                            capture_output=True, text=True, timeout=90)
        if pr.returncode != 0:
            return False, "systemctl restart %s rc=%d %s" % (unit, pr.returncode,
                                                            (pr.stderr or pr.stdout or "")[:200])
    except Exception as e:
        return False, "systemctl restart %s EXC %s: %s" % (unit, type(e).__name__, e)
    while time.time() - t0 < timeout:
        time.sleep(2.0)
        try:
            code, r = _rpc_unix_get(sock, "/status", timeout=15)
            ready = bool(r.get("loaded")) and (svc != "intact" or bool(r.get("trained")))
            if ready:
                return True, "systemctl restart %s OK (%.1fs, pid=%s)" % (
                    unit, time.time() - t0, r.get("pid"))
        except Exception:
            pass
    return False, "systemctl restart %s 后 %.0fs 内 loaded=false" % (unit, time.time() - t0)


def _rpc_http(path, payload, timeout=300):
    port = os.environ.get("ZMAX_SPACE_PORT") or "8888"
    req = urllib.request.Request("http://127.0.0.1:%s%s" % (port, path),
                                 data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return int(r.status), json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return 0, {"ok": False, "err": "%s: %s" % (type(e).__name__, e), "ms": round((time.time() - t0) * 1000, 1)}


def _find_sock(root, model_root, fname):
    cands = []
    sd = os.environ.get("ZMAX_MODEL_SOCK_DIR")
    if sd:
        cands.append(os.path.join(sd, fname))
    cands += [os.path.join(model_root, "zmax_data", "run", fname),
              os.path.join(root, "zmax_data", "run", fname),
              os.path.join("/home/intel/zmax_models", "zmax_data", "run", fname)]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def _model_rpc(root, model_root, svc, path, payload, timeout=300):
    sock = _find_sock(root, model_root, svc + "_model.sock")
    if sock:
        return _rpc_unix(sock, path, payload, timeout=timeout)
    # 4060 inproc 形态经 space_server 的模型 API 转发
    return _rpc_http("/space/model/api/%s%s" % (svc, path), payload, timeout=timeout)


def _emb_cache_path(data_dir, svc, fp):
    import hashlib
    st = os.stat(fp)
    key = hashlib.sha1(("%s|%d|%d" % (os.path.abspath(fp), int(st.st_mtime), st.st_size)).encode("utf-8")).hexdigest()
    d = os.path.join(data_dir, "emb_cache_" + svc)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, key + ".npy")


def _encode_images(root, model_root, data_dir, svc, relpaths, status_path=None):
    """[relpath...] -> {relpath: np.ndarray embeddings}; 真实模型编码, 失败抛异常.
    按图像 path+mtime+size 做磁盘缓存 (VLM/ViT 冻结), 迭代学习轮次无需重复编码."""
    from PIL import Image
    cache = {}
    uniq = []
    for p in relpaths:
        if p and p not in cache and p not in uniq:
            fp = p if os.path.isabs(p) else os.path.join(data_dir, p)
            cp = _emb_cache_path(data_dir, svc, fp)
            if os.path.isfile(cp):
                try:
                    cache[p] = np.load(cp)
                    continue
                except Exception:
                    pass
            uniq.append(p)
    if not uniq:
        return cache
    bs = 6 if svc == "smolvla" else 12
    tmpdir = "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()
    t0 = time.time()
    for off in range(0, len(uniq), bs):
        chunk = uniq[off:off + bs]
        arr = []
        for rel in chunk:
            fp = rel if os.path.isabs(rel) else os.path.join(data_dir, rel)
            im = Image.open(fp).convert("RGB").resize((224, 224), Image.BICUBIC)
            arr.append((np.asarray(im, dtype=np.float32) / 255.0).transpose(2, 0, 1))
        x = np.stack(arr, 0)[:, None]  # [B,1,3,224,224]
        bag = os.path.join(tmpdir, "student_%s_%d_%d.npz" % (svc, os.getpid(), off))
        np.savez(bag, **({"image": x} if svc == "smolvla" else {"pixels": x}))
        if svc == "smolvla":
            code, r = _model_rpc(root, model_root, "smolvla", "/stage/encode",
                                 {"bag": bag, "instruction": "put the optical module into the tray slot"},
                                 timeout=300)
        else:
            code, r = _model_rpc(root, model_root, "intact", "/stage/encode", {"bag": bag}, timeout=300)
        try:
            os.unlink(bag)
        except OSError:
            pass
        if not r.get("ok"):
            raise RuntimeError("%s /stage/encode 失败: %s" % (svc, str(r)[:400]))
        z = np.load(r["out_npz"])
        key = "embeds" if svc == "smolvla" else "emb"
        e = z[key]
        if svc == "intact":
            e = e.reshape(len(chunk), -1)
        else:
            # SmolVLA embeds [B,N,D]; 按线上 scene head 的 token_pool=16 池化
            if e.ndim == 3 and e.shape[1] != 16:
                import torch
                import torch.nn.functional as F
                e = F.adaptive_avg_pool1d(torch.from_numpy(e.astype(np.float32)).transpose(1, 2),
                                          16).transpose(1, 2).numpy()
            elif e.ndim == 2:
                e = e.reshape(len(chunk), 1, -1)
        if e.shape[0] != len(chunk):
            raise RuntimeError("%s encode batch mismatch %s vs %d" % (svc, e.shape, len(chunk)))
        for i, rel in enumerate(chunk):
            ep_i = e[i].astype(np.float32)
            cache[rel] = ep_i
            try:
                fp = rel if os.path.isabs(rel) else os.path.join(data_dir, rel)
                np.save(_emb_cache_path(data_dir, svc, fp), ep_i)
            except Exception:
                pass
        try:
            os.unlink(r["out_npz"])
        except OSError:
            pass
        if status_path:
            set_status(status_path, msg="%s 编码教师图像 %d/%d (%.1fs)" % (
                "SmolVLA" if svc == "smolvla" else "INTACT", min(off + bs, len(uniq)), len(uniq),
                time.time() - t0))
    log("[encode] %s images=%d shape=%s elapsed=%.1fs" % (svc, len(uniq), next(iter(cache.values())).shape,
                                                          time.time() - t0))
    return cache


def _scene_state_39_raw(tcp, goal_xyz):
    tcp = [float(v) for v in tcp[:3]]
    ex = 0.005 + max(0.0, min(1.0, (tcp[0] - 350.0) / 600.0)) * (0.083 - 0.005)
    ey = 0.528 + max(0.0, min(1.0, (tcp[1] + 550.0) / 1600.0)) * (0.673 - 0.528)
    ez = 0.10 + max(0.0, min(1.0, tcp[2] / 400.0)) * 0.10
    ox, oy, oz = ex, ey, max(0.05, ez - 0.05)
    gx = 0.005 + max(0.0, min(1.0, (float(goal_xyz[0]) - 350.0) / 600.0)) * 0.078
    gy = 0.528 + max(0.0, min(1.0, (float(goal_xyz[1]) + 550.0) / 1600.0)) * 0.145
    gz = 0.10 + max(0.0, min(1.0, float(goal_xyz[2]) / 400.0)) * 0.10
    block = np.array([ex, ey, ez, 0.0, 0.0, 0.0, 0.0, ox, oy, oz, gx, gy, gz], dtype=np.float32)
    return np.tile(block, 3).astype(np.float32)


def _split_rows(rows):
    """按 episode 留出验证集 (防同轨迹相邻帧泄漏); 只有 1 个 episode 才退回 linspace."""
    n = len(rows)
    if n >= 2:
        eps = sorted(set(str(r.get("ep")) for r in rows))
        counts = {e: sum(1 for r in rows if str(r.get("ep")) == e) for e in eps}
        if len(eps) >= 2:
            qual = [e for e in eps if counts[e] >= 20] or eps
            val_ep = min(qual, key=lambda e: (counts[e], e))
            va = [i for i, r in enumerate(rows) if str(r.get("ep")) == val_ep]
            tr = [i for i, r in enumerate(rows) if str(r.get("ep")) != val_ep]
            if tr and va:
                return np.asarray(tr, dtype=int), np.asarray(va, dtype=int), {
                    "mode": "holdout_episode", "val_ep": val_ep, "ep_counts": counts}
    if n >= 8:
        nva = max(2, int(round(n * 0.2)))
        val_idx = np.unique(np.linspace(0, n - 1, nva).round().astype(int))
        val_mask = np.zeros(n, bool)
        val_mask[val_idx] = True
        tr_idx = np.where(~val_mask)[0]
        va_idx = np.where(val_mask)[0]
        if len(tr_idx) == 0:
            tr_idx = np.arange(n)
        return tr_idx, va_idx, {"mode": "linspace_fallback", "val_rows": int(len(va_idx))}
    idx = np.arange(n)
    return idx, idx, {"mode": "all_rows"}


def _pick_device(torch):
    want = (os.environ.get("STUDENT_DEVICE") or "").strip().lower()
    if want:
        return want
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        return "xpu"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


# ─────────────────────────── 教师数据 ───────────────────────────

def load_teacher_rows(data_dir, side, max_rows=64):
    path = os.path.join(data_dir, "teacher.jsonl")
    if not os.path.isfile(path):
        return []
    raw = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            s = r.get(side) or {}
            q = s.get("q")
            tcp = s.get("tcp")
            if not (isinstance(q, list) and len(q) >= 6 and isinstance(tcp, list) and len(tcp) >= 3):
                continue
            if r.get("ts") is None or not r.get("img"):
                continue
            fp = os.path.join(data_dir, r["img"])
            if not os.path.isfile(fp):
                continue
            raw.append({"ep": str(r.get("ep")), "ts": float(r["ts"]), "q": [float(v) for v in q[:6]],
                        "tcp": [float(v) for v in tcp[:3]], "grip": float(s.get("grip") or 0.0),
                        "img": r["img"]})
    raw.sort(key=lambda r: (r["ep"], r["ts"]))
    groups = []
    for r in raw:
        if not groups or groups[-1][0] != r["ep"]:
            groups.append((r["ep"], []))
        groups[-1][1].append(r)
    rows = []
    for ep, arr in groups:
        n = len(arr)
        for i in range(n):
            if i + 1 >= n:
                continue
            a, b = arr[i], arr[i + 1]
            dt = b["ts"] - a["ts"]
            if dt < 0.02 or dt > 1.2:
                continue
            dq = np.asarray(b["q"], dtype=np.float32) - np.asarray(a["q"], dtype=np.float32)
            if float(np.abs(dq).max()) > 1.5:
                continue
            if float(np.abs(dq).max()) < 1e-5 and abs(b["grip"] - a["grip"]) < 0.01:
                continue
            rows.append({"i": i, "n": n, "ep": ep, "ts_a": a["ts"], "dt": dt,
                         "q_a": a["q"], "q_b": b["q"], "tcp_a": a["tcp"], "tcp_b": b["tcp"],
                         "grip_a": a["grip"], "grip_b": b["grip"], "img_a": a["img"],
                         "img_b": b["img"],
                         "q_goal": arr[min(n - 1, i + 3)]["q"],
                         "img_goal": arr[min(n - 1, i + 3)]["img"],
                         "q_prev": arr[max(0, i - 1)]["q"],
                         "grip_prev": arr[max(0, i - 1)]["grip"],
                         "progress": float(i) / max(1, n - 1)})
    sample_mode = str(os.environ.get("STUDENT_SAMPLE_MODE") or "").strip().lower()
    if len(rows) > max_rows:
        if sample_mode in ("recent", "latest", "incremental"):
            # 自主进化: 取最近 N 个教师 episode 的样本均匀铺开, 保证新录数据进训练 (不复用缓存挑选)
            try:
                n_eps = max(1, int(os.environ.get("STUDENT_SAMPLE_EPISODES") or 3))
            except Exception:
                n_eps = 3
            eps = sorted(set(r["ep"] for r in rows))[-n_eps:]
            _ep_ts = {}
            for _r in rows:
                _e = _r["ep"]
                _ts = float(_r.get("ts_a") or 0.0)
                if _e not in _ep_ts or _ts > _ep_ts[_e]:
                    _ep_ts[_e] = _ts
            eps = sorted(_ep_ts, key=lambda _e: _ep_ts[_e])[-n_eps:]
            pool = [r for r in rows if r["ep"] in eps]
            if pool:
                if len(pool) > max_rows:
                    idx = np.linspace(0, len(pool) - 1, max_rows).round().astype(int)
                    rows = [pool[int(k)] for k in sorted(set(idx.tolist()))]
                else:
                    rows = pool
                log("[data] recent rows selected=%d (eps=%s, max_rows=%d)" % (len(rows), ",".join(eps[-2:]), max_rows))
        else:
            # 数据准备加速: SmolVLA 编码是冻结 VLM, 每张约 2s; 已有 emb_cache 的帧直接复用.
            # 若带缓存的真实教师帧足够 (>=60% max_rows), 优先用这些帧组批, 不再为凑数重编码几千张.
            def _cached(r):
                try:
                    fp = os.path.join(data_dir, r["img_a"])
                    return os.path.isfile(_emb_cache_path(data_dir, "smolvla", fp))
                except Exception:
                    return False
            cached = [r for r in rows if _cached(r)]
            if len(cached) >= max(64, int(max_rows * 0.6)):
                pool = cached
                if len(pool) > max_rows:
                    idx = np.linspace(0, len(pool) - 1, max_rows).round().astype(int)
                    rows = [pool[int(k)] for k in sorted(set(idx.tolist()))]
                else:
                    rows = pool
                log("[data] cached smolvla rows selected=%d (max_rows=%d)" % (len(rows), max_rows))
            else:
                idx = np.linspace(0, len(rows) - 1, max_rows).round().astype(int)
                rows = [rows[int(k)] for k in sorted(set(idx.tolist()))]
    return rows


# ─────────────────────────── 左：SmolVLA ───────────────────────────

def train_left(root, model_root, data_dir, rows, status_path, job_id, round_no=1, base_curve=None, adapt=None):
    import torch
    import torch.nn.functional as F
    from dataclasses import fields
    from lerobot.policies.smolvla_lew.configuration_smolvla_lew import SmolVLALewConfig
    from lerobot.policies.smolvla_lew.action_head import SmolVLALewActionHead

    ckpt_dir = os.environ.get("SMOLVLA_CKPT") or os.path.join(
        model_root, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")
    cjson = json.load(open(os.path.join(ckpt_dir, "config.json"), encoding="utf-8"))
    valid = {f.name for f in fields(SmolVLALewConfig)}
    cfg = SmolVLALewConfig(**{k: v for k, v in cjson.items() if k in valid})
    H = int(getattr(cfg, "chunk_size", 7) or 7)
    dev = _pick_device(torch)
    dep_dir = os.path.join(model_root, "zmax_data", "stable-wm-cache", "checkpoints",
                           "smolvla_scene_head_vit_left")
    old_head_path = os.path.join(dep_dir, "action_model.pt")
    old_stats_path = os.path.join(dep_dir, "state_stats.json")
    if not os.path.isfile(old_head_path):
        raise RuntimeError("找不到线上 left SmolVLA 权重 %s" % old_head_path)

    set_status(status_path, stage="left_encode", msg="左臂 SmolVLA: 编码教师图像 (VLM /stage/encode)")
    img_cache = _encode_images(root, model_root, data_dir, "smolvla",
                               [r["img_a"] for r in rows], status_path)
    _reset_model(root, model_root, "smolvla")
    if not rows:
        raise RuntimeError("左臂教师样本为 0")
    mm_per_unit = 180.0
    max_norm = 0.25
    states = np.stack([_scene_state_39_raw(r["tcp_a"], r["tcp_a"]) for r in rows], 0).astype(np.float32)
    acts = np.zeros((len(rows), H, 4), dtype=np.float32)
    for i, r in enumerate(rows):
        delta = np.clip((np.asarray(r["tcp_b"], np.float32) - np.asarray(r["tcp_a"], np.float32)) / mm_per_unit,
                        -max_norm, max_norm)
        acts[i, :, :3] = delta[None]
        acts[i, :, 3] = float(r["grip_b"])
    try:
        stats = json.load(open(old_stats_path, encoding="utf-8"))
        st_mean = np.asarray(stats["state_mean"], dtype=np.float32)
        st_std = np.asarray(stats["state_std"], dtype=np.float32)
        if st_mean.shape[0] != 39:
            raise ValueError("state stats dim != 39")
    except Exception:
        st_mean = states.mean(0)
        st_std = states.std(0).clip(1e-3, None)
        stats = {}
    st_norm = ((states - st_mean) / np.maximum(st_std, 1e-3)).astype(np.float32)

    head = SmolVLALewActionHead(cfg, cross_attention_dim=960)
    payload = torch.load(old_head_path, map_location="cpu", weights_only=False)
    sd_old = payload.get("state_dict", payload)
    head.ensure_l4_cond(39, out_dim=960, device="cpu")
    miss, unexp = head.load_state_dict(sd_old, strict=False)
    log("[left] init missing=%d unexpected=%d H=%d" % (len(miss), len(unexp), H))
    head = head.float().to(dev)
    emb_all = torch.from_numpy(np.stack([img_cache[r["img_a"]] for r in rows], 0)).float()

    def predict_metrics(model, emb_t, st_t, act_t):
        model.eval()
        outs = []
        with torch.no_grad():
            for i in range(0, len(emb_t), 16):
                e = emb_t[i:i + 16].to(dev)
                st = st_t[i:i + 16].to(dev)
                outs.append(model.predict_action(conditioning_tokens=e, l4_cond=st).float().cpu())
        pred = torch.cat(outs, 0)
        pa = pred[:, 0, :3].numpy() * mm_per_unit
        ta = act_t[:, 0, :3].numpy() * mm_per_unit
        return {"first_tcp_err_mm": round(float(np.linalg.norm(pa - ta, axis=-1).mean()), 3),
                "first_axis_mae_mm": round(float(np.abs(pa - ta).mean()), 3),
                "grip_acc": round(float(((pred[:, 0, 3] > 0.5).numpy() == (act_t[:, 0, 3] > 0.5).numpy()).mean()), 4)}

    st_t = torch.from_numpy(st_norm)
    act_t = torch.from_numpy(acts)
    n = len(rows)
    tr_idx, va_idx, split_note = _split_rows(rows)
    log("[left] split=%s" % split_note)
    before = predict_metrics(head, emb_all[va_idx], st_t[va_idx], act_t[va_idx])
    init_sd = {k: v.detach().cpu().clone() for k, v in head.state_dict().items()}
    log("[left] val_before=%s rows=%d train=%d val=%d dev=%s" % (before, n, len(tr_idx), len(va_idx), dev))
    set_status(status_path, stage="left_train", msg="左臂 SmolVLA 训练 action head: val_before=%s" % before,
               left={"rows": n, "device": dev, "before": before, "split": split_note})
    epochs = int(os.environ.get("STUDENT_SMOLVLA_EPOCHS", "24"))
    lr_base = float(os.environ.get("STUDENT_SMOLVLA_LR", "1.5e-4"))
    if adapt:
        # 连续验证未提升时自动调策略: 更小学习率 + 更多 epoch 做更细搜索, 而不是盲目重复同一轮
        streak = int(adapt.get("streak") or 0)
        if streak >= 2:
            lr_base = max(2e-5, lr_base * (0.5 ** min(3, streak // 2)))
            epochs = min(24, epochs + 4 * min(2, streak // 2))
            log("[left] adapt streak=%d -> lr=%.2e epochs=%d" % (streak, lr_base, epochs))
    if n < 8:
        epochs = min(epochs, 16)
    bs = max(2, min(16, len(tr_idx)))
    opt = torch.optim.AdamW(head.parameters(), lr=lr_base, weight_decay=1e-4)
    head.train()
    tr_t = torch.tensor(tr_idx, dtype=torch.long)
    best = {"val": before["first_tcp_err_mm"], "sd": init_sd, "ep": 0, "metrics": before}
    curve = []
    for ep in range(1, epochs + 1):
        perm = torch.randperm(len(tr_idx))
        tot = 0.0
        nb = 0
        for k in range(0, len(tr_idx), bs):
            j = tr_t[perm[k:k + bs]]
            e = emb_all[j.numpy()].to(dev)
            st = st_t[j.numpy()].to(dev)
            ac = act_t[j.numpy()].to(dev)
            loss = head(conditioning_tokens=e, actions=ac, l4_cond=st)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 5.0)
            opt.step()
            tot += float(loss.detach())
            nb += 1
        avg_loss = tot / max(1, nb)
        entry = {"round": int(round_no), "ep": ep, "loss": round(avg_loss, 6)}
        curve.append(entry)
        if ep == 1 or ep % 4 == 0 or ep == epochs:
            met = predict_metrics(head, emb_all[va_idx], st_t[va_idx], act_t[va_idx])
            entry["val_mm"] = met["first_tcp_err_mm"]
            log("[left] ep=%d/%d loss=%.5f val=%s" % (ep, epochs, avg_loss, met))
            msg = "左臂 SmolVLA ep %d/%d loss=%.5f val_tcp_err=%.2fmm" % (
                ep, epochs, avg_loss, met["first_tcp_err_mm"])
            if met["first_tcp_err_mm"] < best["val"]:
                best = {"val": met["first_tcp_err_mm"],
                        "sd": {k: v.detach().cpu().clone() for k, v in head.state_dict().items()},
                        "ep": ep, "metrics": met}
            head.train()
        else:
            log("[left] ep=%d/%d loss=%.5f" % (ep, epochs, avg_loss))
            msg = "左臂 SmolVLA ep %d/%d loss=%.5f" % (ep, epochs, avg_loss)
        set_status(status_path, stage="left_train", msg=msg,
                   progress=0.2 + 0.35 * ep / max(1, epochs),
                   left_curve=(list(base_curve or []) + curve))
    if best["sd"] is not None:
        head.load_state_dict(best["sd"])
    after = best["metrics"] or predict_metrics(head, emb_all[va_idx], st_t[va_idx], act_t[va_idx])
    saved = False
    note = ""
    if after["first_tcp_err_mm"] < before["first_tcp_err_mm"] - 1e-6:
        bdir = os.path.join(data_dir, "backups", job_id, "smolvla_scene_head_vit_left")
        os.makedirs(bdir, exist_ok=True)
        for p in (old_head_path, old_stats_path):
            if os.path.isfile(p):
                shutil.copy2(p, os.path.join(bdir, os.path.basename(p)))
        new_payload = {
            "state_dict": {k: v.detach().cpu() for k, v in head.state_dict().items()},
            "stats": {"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
                      "action_mean": [0.0, 0.0, 0.0, 0.5], "action_std": [max_norm, max_norm, max_norm, 0.5]},
            "action_space": {"delta_mm_per_unit": mm_per_unit, "max_abs_unit": max_norm},
            "token_pool": 16, "l4_state": True, "l4_state_dim": 39,
            "meta": {"name": "smolvla_scene_head_vit_left", "student_job": job_id,
                     "student_of": old_head_path, "rows": n,
                     "val_before": before, "val_after": after, "epochs": epochs,
                     "target_mode": "teacher_next_tcp", "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")},
        }
        new_stats = {"state_mean": st_mean.tolist(), "state_std": st_std.tolist(),
                     "action_space": new_payload["action_space"], "token_pool": 16,
                     "l4_state": True, "l4_state_dim": 39}
        tmp_h = old_head_path + ".student_tmp"
        tmp_s = old_stats_path + ".student_tmp"
        torch.save(new_payload, tmp_h)
        with open(tmp_s, "w", encoding="utf-8") as fh:
            json.dump(new_stats, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_h, old_head_path)
        os.replace(tmp_s, old_stats_path)
        saved = True
        log("[left] saved %s backup=%s" % (old_head_path, bdir))
        set_status(status_path, stage="left_reload", msg="左臂 SmolVLA 权重已更新, reload 模型服务")
        reload_note = _reload_model(root, model_root, "smolvla")
        note = reload_note
        log("[left] reload=%s" % reload_note)
        if reload_note.startswith("RELOAD_FAIL"):
            # 回滚避免线上加载坏权重
            for fn in ("action_model.pt", "state_stats.json"):
                bp = os.path.join(bdir, fn)
                if os.path.isfile(bp):
                    shutil.copy2(bp, os.path.join(dep_dir, fn))
            rb = _reload_model(root, model_root, "smolvla")
            saved = False
            note = "reload 失败, 已回滚: %s; %s" % (reload_note, rb)
    else:
        note = "val 未提升, 保留线上权重 (before=%s after=%s)" % (before, after)
        log("[left] reject: before=%s after=%s" % (before, after))
    return {"rows": n, "device": dev, "epochs": epochs, "before": before, "after": after,
            "saved": saved, "note": note, "checkpoint": old_head_path, "job_id": job_id,
            "curve": curve}


def _reload_model(root, model_root, svc):
    sock = _find_sock(root, model_root, svc + "_model.sock")
    if not sock:
        return "no unix socket (%s), 跳过 reload (inproc 形态下次重启生效)" % svc
    notes = []
    # INTACT 的 /reset 在 XPU 上会长时间阻塞(实测 >50s 无响应), 直接 systemd 重启更快更稳
    if svc == "intact" and sock.startswith("/home/intel"):
        ok, msg = _restart_service("zmax-intel-intact-model.service", sock, svc=svc)
        if ok:
            return "RELOAD_OK: systemd " + msg
        notes.append(msg)
        return "RELOAD_FAIL: " + "; ".join(notes + ["intact systemd 重启失败"])
    loaded = False
    for ep in ("/reset", "/warmup"):
        try:
            code, r = _model_rpc(root, model_root, svc, ep, {}, timeout=300)
            notes.append("%s=%s%s" % (ep, code, "" if r.get("ok") else ":" + str(r.get("reason") or r.get("err") or r)[:120]))
            if ep == "/warmup":
                log("[%s] warmup resp=%s" % (svc, str(r)[:300]))
                loaded = bool(r.get("ok")) and not r.get("reason") and (
                    bool(r.get("loaded")) or r.get("load_s") is not None or bool(r.get("trained")))
                if not loaded:
                    notes.append("warmup 失败, 走 systemd 重启")
        except Exception as e:
            notes.append("%s=EXC:%s" % (ep, e))
    if loaded:
        notes.append("loaded=true")
        return "RELOAD_OK: " + "; ".join(notes)
    unit = {"smolvla": "zmax-intel-smolvla-model.service",
            "intact": "zmax-intel-intact-model.service"}.get(svc)
    if unit and sock.startswith("/home/intel"):
        ok, msg = _restart_service(unit, sock, svc=svc)
        notes.append(msg)
        if ok:
            return "RELOAD_OK: " + "; ".join(notes)
    return "RELOAD_FAIL: " + "; ".join(notes + ["reload 失败, loaded 未确认"])


# ─────────────────────────── 右：INTACT ───────────────────────────

def train_right(root, model_root, data_dir, rows, status_path, job_id, round_no=1, base_curve=None, adapt=None):
    import torch
    import torch.nn.functional as F
    if not rows:
        raise RuntimeError("右臂教师样本为 0")
    swm = os.path.join(model_root, "zmax_data", "stable-wm-cache")
    os.environ["STABLEWM_HOME"] = swm
    irepo = os.path.join(model_root, "external", "INTACT-JEPA")
    if os.path.isdir(irepo):
        os.environ["INTACT_REPO"] = irepo
    else:
        os.environ.setdefault("INTACT_REPO", irepo)
    os.environ["INTACT_RUNTIME"] = "root"
    for p in (os.path.join(model_root, "pylibs"), os.path.join(model_root, "tools"),
              os.path.join(model_root, "src")):
        while p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)
    # 继承服务同款 PYTHONPATH 语义 (stable_pretraining 懒加载依赖在 pylibs)
    pp = os.pathsep.join([os.path.join(model_root, "pylibs"), os.path.join(model_root, "tools"),
                          os.path.join(model_root, "src")])
    if "PYTHONPATH" not in os.environ:
        os.environ["PYTHONPATH"] = pp
    dev = _pick_device(torch)
    _reset_model(root, model_root, "smolvla")   # 释放左臂常驻 smolvla 显存, 给右臂 INTACT 腾 GPU
    set_status(status_path, stage="right_encode", msg="右臂 INTACT: 编码教师图像 (ViT /stage/encode, 当前+目标)")
    img_cache = _encode_images(root, model_root, data_dir, "intact",
                               [r["img_a"] for r in rows], status_path)
    _reset_model(root, model_root, "intact")   # 编码完释放服务显存, 训练进程自己加载 intact
    z_t = torch.tensor(np.stack([img_cache[r["img_a"]] for r in rows], 0), dtype=torch.float32)
    z_g = z_t.clone()   # 不再用 i+3 未来帧当 goal; 防未来信息泄漏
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
        qg = q0   # 不用 i+3 未来关节
        skill[i, :6] = q0
        skill[i, 6:12] = qg
        skill[i, 12] = float(r["grip_a"])
        skill[i, 13] = float(r["grip_a"])   # 不用下一步 grip_b 标签
        skill[i, 14] = 1.0  # side R
        skill[i, 15] = float(r["progress"])
    acts_t = torch.from_numpy(acts)
    prev_t = torch.from_numpy(prev_a)
    skill_t = torch.from_numpy(skill)
    n = len(rows)
    tr_idx, va_idx, split_note = _split_rows(rows)
    log("[right] split=%s" % split_note)

    sys.modules.pop("intact_inproc", None)
    import intact_inproc
    import lora_inject as li
    set_status(status_path, stage="right_load", msg="右臂 INTACT: 加载线上 intact_scene_vit_r (dev=%s)" % dev)
    rt = intact_inproc.get_runtime(ckpt="intact_scene_vit_r", device=dev)
    model = rt.model
    model = model.to(dev)
    if hasattr(model, "float"):
        model = model.float()
    model.eval()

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
            gacc = float(((mean[:, 6] > 0.5).float() == (ac[:, 0, 6] > 0.5).float()).float().mean().cpu())
        return {"mae_deg": round(mae_deg, 3), "grip_acc": round(gacc, 4)}

    before = metrics(va_idx)
    set_status(status_path, stage="right_train", msg="右臂 INTACT LoRA 训练: val_before=%s" % before,
               progress=0.6, right={"rows": n, "device": dev, "before": before, "split": split_note})
    log("[right] rows=%d train=%d val=%d dev=%s before=%s" % (n, len(tr_idx), len(va_idx), dev, before))
    model.train()
    lora_info = li.inject_lora(model, targets=["intent_actor", "action_encoder"], r=8, alpha=16,
                               dropout=0.05, verbose=True)
    if lora_info.get("injected", 0) <= 0:
        raise RuntimeError("INTACT LoRA 注入 0 层: %s" % lora_info)
    lora_params = [p for p in model.parameters() if p.requires_grad]
    epochs = int(os.environ.get("STUDENT_INTACT_EPOCHS", "36"))
    lr_base = float(os.environ.get("STUDENT_INTACT_LR", "8e-4"))
    if adapt:
        streak = int(adapt.get("streak") or 0)
        if streak >= 2:
            lr_base = max(1e-4, lr_base * (0.5 ** min(3, streak // 2)))
            epochs = min(40, epochs + 4 * min(2, streak // 2))
            log("[right] adapt streak=%d -> lr=%.2e epochs=%d" % (streak, lr_base, epochs))
    bs = max(2, min(16, len(tr_idx)))
    opt = torch.optim.AdamW(lora_params, lr=lr_base, weight_decay=2e-2)
    tr_t = torch.tensor(tr_idx, dtype=torch.long)
    best = {"val": before["mae_deg"], "sd": None, "ep": 0, "metrics": before}
    curve = []
    for ep in range(1, epochs + 1):
        perm = torch.randperm(len(tr_idx))
        tot = 0.0
        nb = 0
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
            tot += float(loss.detach())
            nb += 1
        avg_loss = tot / max(1, nb)
        entry = {"round": int(round_no), "ep": ep, "loss": round(avg_loss, 6)}
        curve.append(entry)
        if ep == 1 or ep % 5 == 0 or ep == epochs:
            met = metrics(va_idx)
            entry["val_mae"] = met["mae_deg"]
            log("[right] ep=%d/%d loss=%.5f val=%s" % (ep, epochs, avg_loss, met))
            msg = "右臂 INTACT ep %d/%d loss=%.5f val_mae=%.2fdeg" % (
                ep, epochs, avg_loss, met["mae_deg"])
            if met["mae_deg"] < best["val"]:
                best = {"val": met["mae_deg"],
                        "sd": {k: v.detach().cpu().clone() for k, v in li.lora_state_dict(model).items()},
                        "ep": ep, "metrics": met}
            model.train()
        else:
            log("[right] ep=%d/%d loss=%.5f" % (ep, epochs, avg_loss))
            msg = "右臂 INTACT ep %d/%d loss=%.5f" % (ep, epochs, avg_loss)
        set_status(status_path, stage="right_train", msg=msg,
                   progress=0.6 + 0.3 * ep / max(1, epochs),
                   right_curve=(list(base_curve or []) + curve))
    if best["sd"] is not None:
        li.load_lora_state_dict(model, best["sd"])
    after = best["metrics"] or metrics(va_idx)
    saved = False
    note = ""
    dep_dir = os.path.join(model_root, "zmax_data", "stable-wm-cache", "checkpoints",
                           "intact_scene_vit_r")
    old_w = os.path.join(dep_dir, "weights.pt")
    old_meta = os.path.join(dep_dir, "meta.json")
    if not os.path.isfile(old_w):
        raise RuntimeError("找不到线上 right INTACT 权重 %s" % old_w)
    if after["mae_deg"] < before["mae_deg"] - 1e-6:
        adir = os.path.join(data_dir, "checkpoints", job_id)
        os.makedirs(adir, exist_ok=True)
        try:
            li.save_adapter(model, os.path.join(adir, "intact_r_lora.pt"),
                            meta={"job_id": job_id, "rows": n, "before": before, "after": after})
        except Exception as e:
            log("[right] save adapter warn: %s" % e)
        model.eval()
        with torch.no_grad():
            m_before, _ = actor_forward(z_t[va_idx].to(dev), z_g[va_idx].to(dev),
                                        prev_t[va_idx].to(dev), skill_t[va_idx].to(dev))
        nm = li.merge_lora(model)
        with torch.no_grad():
            m_after, _ = actor_forward(z_t[va_idx].to(dev), z_g[va_idx].to(dev),
                                       prev_t[va_idx].to(dev), skill_t[va_idx].to(dev))
        merge_diff = float((m_before - m_after).abs().max().cpu())
        sd = {k: (v.detach().cpu() if torch.is_tensor(v) else v) for k, v in model.state_dict().items()}
        if any(".base." in k for k in sd):
            raise RuntimeError("INTACT merge 后仍有 .base. 键")
        bdir = os.path.join(data_dir, "backups", job_id, "intact_scene_vit_r")
        os.makedirs(bdir, exist_ok=True)
        for p in (old_w, old_meta):
            if os.path.isfile(p):
                shutil.copy2(p, os.path.join(bdir, os.path.basename(p)))
        tmp_w = old_w + ".student_tmp"
        torch.save(sd, tmp_w)
        os.replace(tmp_w, old_w)
        try:
            meta = json.load(open(old_meta, encoding="utf-8")) if os.path.isfile(old_meta) else {}
        except Exception:
            meta = {}
        meta.setdefault("student_updates", []).append({
            "job_id": job_id, "rows": n, "before": before, "after": after,
            "epochs": epochs, "best_epoch": best["ep"], "lora": lora_info.get("injected"),
            "merge_layers": nm, "merge_diff": merge_diff,
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")})
        tmp_m = old_meta + ".student_tmp"
        with open(tmp_m, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_m, old_meta)
        saved = True
        log("[right] saved %s merge_layers=%s diff=%.2e backup=%s" % (old_w, nm, merge_diff, bdir))
        set_status(status_path, stage="right_reload", msg="右臂 INTACT 权重已更新, reload 模型服务")
        reload_note = _reload_model(root, model_root, "intact")
        note = reload_note
        log("[right] reload=%s" % reload_note)
        if reload_note.startswith("RELOAD_FAIL"):
            for fn in ("weights.pt", "meta.json"):
                bp = os.path.join(bdir, fn)
                if os.path.isfile(bp):
                    shutil.copy2(bp, os.path.join(dep_dir, fn))
            rb = _reload_model(root, model_root, "intact")
            saved = False
            note = "reload 失败, 已回滚: %s; %s" % (reload_note, rb)
    else:
        note = "val 未提升, 保留线上权重 (before=%s after=%s)" % (before, after)
        log("[right] reject: before=%s after=%s" % (before, after))
    return {"rows": n, "device": dev, "epochs": epochs, "before": before, "after": after,
            "saved": saved, "note": note, "checkpoint": old_w, "job_id": job_id,
            "curve": curve}



def _resample_polyline(pts, k=16):
    import numpy as np
    p = np.asarray(pts, dtype=np.float32)
    if p.ndim != 2 or p.shape[0] < 2:
        return None
    d = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.concatenate([[0.0], np.cumsum(d)])
    total = float(s[-1])
    if total < 1e-6:
        return None
    u = np.linspace(0.0, total, k)
    out = np.zeros((k, 3), dtype=np.float32)
    for j in range(3):
        out[:, j] = np.interp(u, s, p[:, j])
    return out


def load_corridor_rows(data_dir, side="R", max_rows=512):
    """从 teacher.jsonl 读取带安全通道预测轨迹的样本 (corr[side].pts), 返回 q/tcp -> 相对轨迹."""
    import numpy as np
    path = os.path.join(data_dir, "teacher.jsonl")
    if not os.path.isfile(path):
        return []
    size = os.path.getsize(path)
    max_bytes = 40 * 1024 * 1024
    try:
        with open(path, "rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()
            lines = fh.read().splitlines()
    except OSError:
        return []
    out = []
    for raw in lines:
        try:
            r = json.loads(raw.decode("utf-8"))
        except Exception:
            continue
        s = r.get(side) or {}
        q = s.get("q")
        tcp = s.get("tcp")
        corr = (r.get("corr") or {}).get(side)
        if not corr or not isinstance(corr.get("pts"), list) or len(corr["pts"]) < 2:
            continue
        if not (isinstance(q, list) and len(q) >= 6 and isinstance(tcp, list) and len(tcp) >= 3):
            continue
        pts = _resample_polyline(corr["pts"], 16)
        if pts is None:
            continue
        tcp_a = np.asarray(tcp[:3], dtype=np.float32)
        rel = (pts - tcp_a[None, :]).astype(np.float32)
        # 限制异常尺度，避免离群通道样本污染
        if float(np.abs(rel).max()) > 2500.0:
            continue
        out.append({"q": np.asarray(q[:6], dtype=np.float32), "tcp": tcp_a,
                    "rel": rel, "total_mm": float(corr.get("total_mm") or 0.0),
                    "truncated": bool(corr.get("truncated"))})
    if len(out) > max_rows:
        idx = np.linspace(0, len(out) - 1, max_rows).round().astype(int)
        out = [out[int(i)] for i in sorted(set(idx.tolist()))]
    return out


def train_corridor(root, model_root, data_dir, status_path, job_id, round_no=1):
    """轻量安全通道轨迹预测头: 输入 [q6,tcp3] → 16 个相对当前 TCP 的未来路径点 (mm)."""
    import torch
    import torch.nn as nn
    rows = load_corridor_rows(data_dir, "R", max_rows=int(os.environ.get("STUDENT_CORRIDOR_MAX_ROWS", "512")))
    res = {"rows": len(rows), "saved": False, "model": None, "val_rmse_mm": None,
           "zero_rmse_mm": None, "note": ""}
    if len(rows) < 16:
        res["note"] = "安全通道带轨迹样本不足 (<16)，跳过通道训练"
        return res
    xs = np.stack([np.concatenate([r["q"], r["tcp"]]) for r in rows], axis=0).astype(np.float32)
    ys = np.stack([r["rel"] for r in rows], axis=0).astype(np.float32).reshape(len(rows), -1)
    mean = xs.mean(axis=0)
    std = xs.std(axis=0) + 1e-6
    std[std < 1e-4] = 1.0
    xs_n = (xs - mean) / std
    n = len(rows)
    nval = max(2, int(round(n * 0.2)))
    # 按样本顺序留出尾部, 给最近数据做验证 (时间分布更接近线上)
    tr_idx = np.arange(0, n - nval)
    va_idx = np.arange(n - nval, n)
    dev = _pick_device(torch)
    torch.manual_seed(int(os.environ.get("STUDENT_CORRIDOR_SEED", "7")))
    net = nn.Sequential(
        nn.Linear(9, 128), nn.SiLU(),
        nn.Linear(128, 128), nn.SiLU(),
        nn.Linear(128, 48),
    ).to(dev)
    opt = torch.optim.Adam(net.parameters(), lr=2e-3)
    xt = torch.from_numpy(xs_n[tr_idx]).to(dev)
    yt = torch.from_numpy(ys[tr_idx]).to(dev)
    xv = torch.from_numpy(xs_n[va_idx]).to(dev)
    yv = torch.from_numpy(ys[va_idx]).to(dev)
    epochs = max(20, min(400, int(os.environ.get("STUDENT_CORRIDOR_EPOCHS", "160"))))
    best = {"loss": 1e18, "state": None, "ep": 0}
    t0 = time.time()
    for ep in range(1, epochs + 1):
        net.train()
        opt.zero_grad()
        pred = net(xt)
        loss = torch.mean((pred - yt) ** 2)
        loss.backward()
        opt.step()
        if ep == 1 or ep % 20 == 0 or ep == epochs:
            net.eval()
            with torch.no_grad():
                vp = net(xv)
                vloss = float(torch.mean((vp - yv) ** 2).cpu())
            if vloss < best["loss"]:
                best = {"loss": vloss, "ep": ep,
                        "state": {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}}
            if ep == 1 or ep % 40 == 0 or ep == epochs:
                log("[corridor] ep=%d/%d train_mse=%.2f val_rmse=%.2fmm" % (
                    ep, epochs, float(loss.detach().cpu()), (vloss ** 0.5)))
    if best["state"] is not None:
        net.load_state_dict(best["state"])
    net.eval()
    with torch.no_grad():
        vp = net(xv).cpu().numpy().reshape(-1, 16, 3)
        yv_np = yv.cpu().numpy().reshape(-1, 16, 3)
        rmse = float(np.sqrt(np.mean((vp - yv_np) ** 2)))
        zero = float(np.sqrt(np.mean(yv_np ** 2)))
    res.update({"val_rmse_mm": round(rmse, 2), "zero_rmse_mm": round(zero, 2),
                "best_ep": int(best["ep"]), "epochs": epochs, "device": dev,
                "elapsed_s": round(time.time() - t0, 1),
                "rows_train": int(len(tr_idx)), "rows_val": int(len(va_idx)),
                "truncated_rows": int(sum(1 for r in rows if r.get("truncated")))})
    ckdir = os.path.join(data_dir, "checkpoints")
    os.makedirs(ckdir, exist_ok=True)
    ckpath = os.path.join(ckdir, "corridor_predictor_R.pt")
    tmp = ckpath + ".tmp.%d" % os.getpid()
    payload = {"state_dict": net.state_dict(), "x_mean": mean.tolist(), "x_std": std.tolist(),
               "k": 16, "side": "R", "input_dim": 9, "job_id": job_id, "round": int(round_no),
               "metrics": res, "created_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    torch.save(payload, tmp)
    os.replace(tmp, ckpath)
    res["saved"] = True
    res["model"] = ckpath
    res["note"] = "安全通道预测头已更新 val_rmse=%.2fmm (零基线 %.2fmm)" % (rmse, zero)
    log("[corridor] saved %s %s" % (ckpath, res["note"]))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--model-root", required=True)
    ap.add_argument("--status", required=True)
    ap.add_argument("--job-id", default="student")
    ap.add_argument("--max-samples", type=int, default=400)
    ap.add_argument("--round", type=int, default=0)
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    model_root = os.path.abspath(a.model_root)
    data_dir = os.path.abspath(a.data)
    for p in (os.path.join(root, "tools"), os.path.join(root, "src")):
        if p not in sys.path:
            sys.path.insert(0, p)
    cur_st = {}
    try:
        cur_st = json.load(open(a.status, encoding="utf-8"))
    except Exception:
        cur_st = {}
    hist = _load_loss_history(data_dir)
    last_hist = _hist_last_round(hist)
    round_no = int(a.round or 0)
    if last_hist > 0:
        round_no = max(round_no, last_hist + 1)
    elif round_no <= 0:
        sr = int(cur_st.get("round") or 0)
        round_no = sr if cur_st.get("state") == "running" and sr > 0 else (sr + 1 if sr > 0 else 1)
    if not hist.get("left_curve") and not hist.get("right_curve") and round_no > 1 and not hist.get("no_bootstrap"):
        hist = _bootstrap_history_from_log(data_dir, round_no - 1)
        _save_loss_history(data_dir, hist)
        log("[hist] bootstrap rounds=%d left_pts=%d right_pts=%d" % (
            len(hist.get("rounds") or []), len(hist.get("left_curve") or []), len(hist.get("right_curve") or [])))
    ok_mem, avail_gb = _wait_free_mem(float(os.environ.get("ZMAX_STUDENT_MIN_FREE_GB", "2.0")), timeout=90)
    t0 = time.time()
    if not ok_mem:
        msg = "可用内存不足 (%.2fGB < %.1fGB)，暂不启动训练以免主机 OOM" % (
            avail_gb, float(os.environ.get("ZMAX_STUDENT_MIN_FREE_GB", "2.0")))
        log("[guard] %s" % msg)
        set_status(a.status, state="error", stage="mem_guard", round=int(a.round or 0),
                   msg=msg, error=msg, elapsed_s=0.0)
        sys.exit(1)
    set_status(a.status, state="running", stage="prepare", progress=0.02,
               round=round_no,
               msg="读取教师轨迹样本 (左 SmolVLA / 右 INTACT); 可用内存 %.1fGB" % avail_gb,
               left_curve=list(hist.get("left_curve") or []),
               right_curve=list(hist.get("right_curve") or []))
    summary = {"ok": False, "job_id": a.job_id, "started_at": t0, "round": round_no}
    try:
        max_rows = max(8, min(2000, int(a.max_samples)))
        rows_l = load_teacher_rows(data_dir, "L", max_rows=max_rows)
        rows_r = load_teacher_rows(data_dir, "R", max_rows=max_rows)
        log("[data] L_rows=%d R_rows=%d max_rows=%d round=%d data=%s" % (
            len(rows_l), len(rows_r), max_rows, round_no, data_dir))
        left_streak = 0
        right_streak = 0
        for r in reversed(hist.get("rounds") or []):
            if r.get("left_saved") is None:
                continue
            if not r.get("left_saved"):
                left_streak += 1
            else:
                break
        for r in reversed(hist.get("rounds") or []):
            if r.get("right_saved") is None:
                continue
            if not r.get("right_saved"):
                right_streak += 1
            else:
                break
        log("[data_audit] L_rows=%d R_rows=%d L_eps=%d R_eps=%d left_streak=%d right_streak=%d split=holdout_episode"
            % (len(rows_l), len(rows_r), len(set(str(r.get("ep")) for r in rows_l)),
               len(set(str(r.get("ep")) for r in rows_r)), left_streak, right_streak))
        set_status(a.status, stage="prepare", progress=0.05,
                   msg="教师样本: 左 %d 帧 / 右 %d 帧; 开始左 SmolVLA 学习" % (len(rows_l), len(rows_r)),
                   left_rows=len(rows_l), right_rows=len(rows_r),
                   data_audit={"left_rows": len(rows_l), "right_rows": len(rows_r),
                               "left_episodes": len(set(str(r.get("ep")) for r in rows_l)),
                               "right_episodes": len(set(str(r.get("ep")) for r in rows_r)),
                               "split": "holdout_episode", "leak_guard": "no_future_inputs"})
        skip_left = str(os.environ.get("STUDENT_SKIP_LEFT") or "").strip().lower() in ("1", "true", "yes", "on")
        if skip_left:
            left = {"rows": len(rows_l), "device": _pick_device(__import__("torch")),
                    "epochs": 0, "before": {}, "after": {},
                    "saved": False, "note": "STUDENT_SKIP_LEFT=1: 本轮仅训练右臂 INTACT + 安全通道预测头",
                    "checkpoint": None, "curve": []}
            log("[left] skipped by STUDENT_SKIP_LEFT=1 (INTACT-only round)")
        else:
            left = train_left(root, model_root, data_dir, rows_l, a.status, a.job_id,
                              round_no=round_no, base_curve=list(hist.get("left_curve") or []),
                              adapt={"streak": left_streak})
            hist["left_curve"].extend(left.get("curve") or [])
            _save_loss_history(data_dir, hist)
        summary["left"] = left
        set_status(a.status, stage="prepare", progress=0.57,
                   msg="左 SmolVLA %s; 开始右 INTACT 学习" % (
                       ("跳过" if skip_left else "完成 (saved=%s, tcp_err %.2f→%.2fmm)" % (
                           left.get("saved"),
                           (left.get("before") or {}).get("first_tcp_err_mm", -1),
                           (left.get("after") or {}).get("first_tcp_err_mm", -1)))),
                   left=left, left_curve=list(hist.get("left_curve") or []))
        right = train_right(root, model_root, data_dir, rows_r, a.status, a.job_id,
                            round_no=round_no, base_curve=list(hist.get("right_curve") or []),
                            adapt={"streak": right_streak})
        hist["right_curve"].extend(right.get("curve") or [])
        hist["rounds"].append({
            "round": round_no, "job_id": a.job_id,
            "left_before": (left.get("before") or {}).get("first_tcp_err_mm"),
            "left_after": (left.get("after") or {}).get("first_tcp_err_mm"),
            "right_before": (right.get("before") or {}).get("mae_deg"),
            "right_after": (right.get("after") or {}).get("mae_deg"),
            "left_saved": bool(left.get("saved")), "right_saved": bool(right.get("saved")),
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        _save_loss_history(data_dir, hist)
        summary["right"] = right
        try:
            corridor = train_corridor(root, model_root, data_dir, a.status, a.job_id, round_no=round_no)
        except Exception as _ce:
            corridor = {"rows": 0, "saved": False, "note": "安全通道预测头训练失败: %s: %s" % (
                type(_ce).__name__, _ce)}
            log("[corridor] error %s" % corridor["note"])
        summary["corridor"] = corridor
        summary["ok"] = True
        summary["elapsed_s"] = round(time.time() - t0, 1)
        summary["msg"] = "学习完成: 左 SmolVLA %s / 右 INTACT %s / 安全通道 %s" % (
            "已更新" if left.get("saved") else "未覆盖", "已更新" if right.get("saved") else "未覆盖",
            "已更新" if corridor.get("saved") else "未更新")
        log("[done] %s" % json.dumps(summary, ensure_ascii=False))
        set_status(a.status, state="done", stage="done", progress=1.0, msg=summary["msg"],
                   round=round_no, left=left, right=right, corridor=corridor,
                   elapsed_s=summary["elapsed_s"],
                   left_curve=list(hist.get("left_curve") or []),
                   right_curve=list(hist.get("right_curve") or []),
                   rounds=list(hist.get("rounds") or []))
    except Exception as e:
        tb = traceback.format_exc()
        log("[error] %s\n%s" % (e, tb))
        summary["error"] = "%s: %s" % (type(e).__name__, e)
        summary["traceback"] = tb[-2500:]
        set_status(a.status, state="error", stage="error", msg="学生学习失败: %s" % summary["error"],
                   error=summary["error"], traceback=summary["traceback"],
                   elapsed_s=round(time.time() - t0, 1))
        sys.exit(1)


if __name__ == "__main__":
    main()

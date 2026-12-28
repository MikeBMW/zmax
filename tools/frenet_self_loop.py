#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""550C 自主闭环: 真机轨迹自采集 → 5 折训练 → zero/last_prev 对照 → 门槛不过不上线.

全部在 550C 本机完成:
  · 采集: 读本机 127.0.0.1:8811/pose (ros2 /robot/tcp_pose 真值, 只读 20Hz),
          只保留真正运动的段 (>=25 帧 / 路径 >=80mm / 速度连续), 存
          zmax_data/frenet_self/self_<ts>.json (frames: p mm, q [w,x,y,z])
  · 门槛: 新增样本 < min_new_samples 或没有有效段 → 直接停 (status=insufficient_data), 不训练不上线
  · 训练: 全部已有 3 条真机轨迹 + 自采集轨迹, 5 折 blocked CV, DEVICE=xpu,
          每折输出 zero / mean / last_prev 对照 (tools/train_intact_frenet.py, VA_PHASE=0..4)
  · 对照: 5 折均值; 要"轴向 < zero 且 < last_prev 且旋转不比 last_prev 差 >5%"才算候选
          (只是候选 reports/intact_frenet_candidate.pt, 绝不自动替换在役权重)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time
import urllib.request

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
SELF_DIR = os.path.join(ROOT, "zmax_data", "frenet_self")
REPORTS = os.path.join(ROOT, "reports")
POSE_URL = os.environ.get("ZMAX_POSE_URL", "http://127.0.0.1:8811/pose")
PY = os.environ.get("ZMAX_TRAIN_PY", "/home/intel/train_venv/bin/python")
LOG = os.path.join(SELF_DIR, "loop_log.jsonl")


def log(msg, **kw):
    os.makedirs(SELF_DIR, exist_ok=True)
    rec = {"ts": time.strftime("%F %T"), "msg": msg}
    rec.update(kw)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def _read_pose(timeout=1.0):
    d = json.loads(urllib.request.urlopen(POSE_URL, timeout=timeout).read().decode("utf-8"))
    if d.get("stale"):
        raise ValueError("pose stale")
    age = d.get("age_s")
    if age is not None and float(age) > 2.0:
        raise ValueError("pose age %.2fs" % float(age))
    x, y, z = float(d["x"]), float(d["y"]), float(d["z"])
    qx, qy, qz, qw = float(d["qx"]), float(d["qy"]), float(d["qz"]), float(d["qw"])
    n = math.sqrt(qw * qw + qx * qx + qy * qy + qz * qz) or 1.0
    return [x * 1000.0, y * 1000.0, z * 1000.0], [qw / n, qx / n, qy / n, qz / n], float(d.get("ts") or time.time())


def collect(sec, poll_hz=20.0):
    """采集 sec 秒, 返回有效运动段列表 [[{p,q,t},...], ...]"""
    raw, t0, next_t = [], time.time(), time.time()
    n_ok = n_bad = 0
    while time.time() - t0 < sec:
        try:
            p, q, ts = _read_pose()
            raw.append((ts, p, q))
            n_ok += 1
        except Exception:
            n_bad += 1
        next_t += 1.0 / poll_hz
        sl = next_t - time.time()
        if sl > 0:
            time.sleep(sl)
    # 先按时间断/跳变粗分
    chunks, cur = [], []
    for rec in raw:
        if cur:
            tprev, pprev, _ = cur[-1]
            if rec[0] - tprev > 1.0 or math.dist(rec[1], pprev) > 60.0:
                chunks.append(cur); cur = []
        cur.append(rec)
    if cur:
        chunks.append(cur)
    segs = []
    for ch in chunks:
        if len(ch) < 25:
            continue
        # 去掉首尾静止部分 (累积位移 < 3mm 的帧)
        def trim(arr):
            a, b = 0, len(arr) - 1
            acc = 0.0
            for i in range(1, len(arr)):
                acc += math.dist(arr[i][1], arr[i - 1][1])
                if acc > 3.0:
                    a = max(0, i - 1); break
            acc = 0.0
            for i in range(len(arr) - 2, -1, -1):
                acc += math.dist(arr[i][1], arr[i + 1][1])
                if acc > 3.0:
                    b = min(len(arr) - 1, i + 1); break
            return arr[a:b + 1]
        ch2 = trim(ch)
        if len(ch2) < 25:
            continue
        path = sum(math.dist(ch2[i][1], ch2[i - 1][1]) for i in range(1, len(ch2)))
        if path < 80.0:
            continue
        # 内部静止超过 1.5s 且位移 < 2mm 的连续帧剔除 (不要长停车)
        out, still = [], 0
        for i, rec in enumerate(ch2):
            if i > 0 and math.dist(rec[1], ch2[i - 1][1]) < 0.05:
                still += 1
            else:
                still = 0
            if still < 30:  # ~1.5s @20Hz
                out.append(rec)
        if len(out) >= 25:
            segs.append(out)
    log("collect_done", sec=round(sec, 1), polls_ok=n_ok, polls_bad=n_bad, raw=len(raw),
        valid_segments=len(segs), valid_frames=sum(len(s) for s in segs))
    return segs


def save_segments(segs):
    os.makedirs(SELF_DIR, exist_ok=True)
    fn = os.path.join(SELF_DIR, "self_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
    frames = []
    for si, s in enumerate(segs):
        for k, (ts, p, q) in enumerate(s):
            frames.append({"i": len(frames), "seg": si, "t": round(ts, 4),
                           "p": [round(v, 2) for v in p], "q": [round(v, 6) for v in q]})
    json.dump({"source": POSE_URL, "collected_at": time.strftime("%F %T"),
               "n_segs": len(segs), "frames": frames}, open(fn, "w"), ensure_ascii=False)
    return fn


def count_samples(paths):
    from intact_frenet_data import build_dataset
    try:
        D = build_dataset(paths)
        return int(D["n_samples"]), int(D["n_segs"])
    except Exception as e:
        log("count_failed", err=str(e))
        return 0, 0


def run_folds(extra_paths, epochs):
    env = os.environ.copy()
    env.update({"ZMAX_ROOT": ROOT, "DEVICE": "xpu", "EPOCHS": str(epochs),
                "FRENET_EXTRA_TRAJS": ":".join(extra_paths)})
    fold_res = []
    for f in range(5):
        env["VA_PHASE"] = str(f)
        log("train_fold_start", fold=f, epochs=epochs, extra=len(extra_paths))
        p = subprocess.run([PY, "-u", os.path.join(ROOT, "tools", "train_intact_frenet.py")],
                           env=env, cwd=ROOT, capture_output=True, text=True)
        metrics = None
        for line in p.stdout.splitlines():
            if line.startswith("[eval]") and "axial_mm" in line:
                try:
                    metrics = json.loads(line[len("[eval]"):].strip())
                except Exception:
                    pass
        if p.returncode != 0 or not metrics:
            log("train_fold_failed", fold=f, rc=p.returncode, tail=(p.stderr or p.stdout)[-300:])
            return None
        fold_res.append({"fold": f, "metrics": metrics})
        log("train_fold_done", fold=f, metrics=metrics)
    return fold_res


def summarize(fold_res):
    names = ["intact_frenet", "zero", "mean", "last_prev"]
    out = {}
    for nm in names:
        keys = ["axial_mm", "radial_mm", "rot_deg"]
        out[nm] = {k: round(sum(m["metrics"][[x["name"] for x in m["metrics"]].index(nm)][k]
                                for m in fold_res) / len(fold_res), 3) for k in keys}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--collect-sec", type=float, default=900.0)
    ap.add_argument("--min-new-samples", type=int, default=150)
    ap.add_argument("--epochs", type=int, default=400)
    ap.add_argument("--poll-hz", type=float, default=20.0)
    args = ap.parse_args()
    os.makedirs(SELF_DIR, exist_ok=True)
    segs = collect(args.collect_sec, args.poll_hz)
    if not segs:
        log("stopped_insufficient_data", reason="no_motion_segments", collect_sec=args.collect_sec)
        return 0
    fn = save_segments(segs)
    new_n, new_segs = count_samples([fn])
    if new_n < args.min_new_samples or new_segs < 1:
        log("stopped_insufficient_data", reason="new_samples_below_threshold",
            new_samples=new_n, min_new=args.min_new_samples, file=fn)
        try:
            os.remove(fn)  # 不留无训练价值的碎片
        except Exception:
            pass
        return 0
    extra = sorted([os.path.join(SELF_DIR, x) for x in os.listdir(SELF_DIR) if x.startswith("self_") and x.endswith(".json")])
    log("collected_saved", file=fn, new_samples=new_n, new_segs=new_segs, extra_files=len(extra))
    # 保护在役/影子权重: 训练脚本每折会覆盖 reports/intact_frenet.pt, 这里先备份, 训练完无论成败都还原
    live_ck = os.path.join(REPORTS, "intact_frenet.pt")
    bak = os.path.join(SELF_DIR, "_live_backup.pt")
    if os.path.exists(live_ck):
        import shutil
        shutil.copy(live_ck, bak)
    fold_res = run_folds(extra, args.epochs)
    last_fold_ck = os.path.join(REPORTS, "intact_frenet_lastfold.pt")
    if os.path.exists(live_ck):
        import shutil
        shutil.copy(live_ck, last_fold_ck)   # 本轮最后一折的模型另存
    if os.path.exists(bak):
        import shutil
        shutil.copy(bak, live_ck)            # 还原在役/影子权重
        os.remove(bak)
    if fold_res is None:
        log("stopped_training_failed", file=fn)
        return 2
    summ = summarize(fold_res)
    m, z, lp = summ["intact_frenet"], summ["zero"], summ["last_prev"]
    gate = {
        "axial_better_than_zero": m["axial_mm"] < z["axial_mm"],
        "axial_better_than_last_prev": m["axial_mm"] < lp["axial_mm"],
        "rot_not_worse_than_last_prev": m["rot_deg"] <= lp["rot_deg"] * 1.05,
    }
    passed = all(gate.values())
    status = "candidate_ready" if passed else "rejected_no_gain"
    out = {"ts": time.strftime("%F %T"), "status": status, "promoted": False,
           "n_samples_new": new_n, "extra_files": len(extra),
           "summary": summ, "gate": gate, "folds": fold_res,
           "note": "只写候选 reports/intact_frenet_candidate.pt, 不自动替换在役权重"}
    json.dump(out, open(os.path.join(REPORTS, "intact_frenet_self_eval.json"), "w"),
              indent=2, ensure_ascii=False)
    if passed and os.path.exists(last_fold_ck):
        import shutil
        shutil.copy(last_fold_ck, os.path.join(REPORTS, "intact_frenet_candidate.pt"))
    log("loop_done", status=status, promoted=False, gate=gate, summary=summ)
    return 0


if __name__ == "__main__":
    sys.exit(main())

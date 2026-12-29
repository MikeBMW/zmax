#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""影子模式自主学 (aibox): 只读 7 盘实采轨迹 → 候选重训 → 5 折对照 → 门槛不过不上线.

与 550C frenet_self_loop 的区别:
  · 数据来自 frenet_shadow_worker 只读记录的 reports/frenet_shadow_traj_*.jsonl
    (7 盘摆盘时真实臂 TCP/姿态, 不是 8811 真机 pose)
  · 原始采样 ~4Hz, 每段按中位 dt 换算到模型训练拍 dt_train=0.08s 后构建 (state, prev, tgt)
  · 与基础 3 条真机轨迹合并; 5 折 blocked CV; zero/mean/last_prev 同口径对照
  · 只在通过门槛时写候选 reports/intact_frenet_candidate.pt; 不自动替换在役/影子权重
  · 只读学习: 绝不写控制状态, 绝不下发动作
"""
from __future__ import annotations
import argparse, glob, json, math, os, shutil, subprocess, sys, time, urllib.request
import numpy as np

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from lerobot.manifold.corridor_frenet import CorridorFrame, rpy_to_R
from intact_frenet_data import build_dataset, TRAJS, _smooth

REPORTS = os.path.join(ROOT, "reports")
SELF_DIR = os.path.join(ROOT, "zmax_data", "frenet_self")
STATE = os.path.join(SELF_DIR, "shadow_learn_state.json")
LOG = os.path.join(SELF_DIR, "loop_log.jsonl")
EVAL = os.path.join(REPORTS, "intact_frenet_self_eval.json")
DT_TARGET = 0.08
BASE = os.environ.get("ZMAX_BASE", "http://127.0.0.1:8888")


def log(msg, **kw):
    os.makedirs(SELF_DIR, exist_ok=True)
    rec = {"ts": time.strftime("%F %T"), "msg": msg}
    rec.update(kw)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def _traj_files():
    fs = sorted(glob.glob(os.path.join(REPORTS, "frenet_shadow_traj_*.jsonl")))
    fs += sorted(glob.glob(os.path.join(REPORTS, "frenet_shadow_traj_*.jsonl")))
    return sorted(set(fs))


def _sig(files):
    return [[os.path.basename(f), os.path.getsize(f), int(os.path.getmtime(f))] for f in files]


def _load_rows(files):
    rows = []
    for fn in files:
        try:
            with open(fn, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    if r.get("p") and r.get("rpy") and r.get("t") is not None and r.get("side"):
                        rows.append(r)
        except Exception as e:  # noqa: BLE001
            log("read_fail", file=fn, err=str(e))
    return rows


def _segments(rows):
    """按 side 分开, 断点: t 间隔>0.8s / 跳变>60mm / ring 改变."""
    by_side = {"R": [], "L": []}
    for r in rows:
        sd = str(r.get("side") or "").upper()
        if sd in by_side:
            by_side[sd].append(r)
    segs = []
    for sd in ("R", "L"):
        arr = sorted(by_side[sd], key=lambda x: float(x["t"]))
        cur = []
        for r in arr:
            if cur:
                p0 = np.asarray(cur[-1]["p"], float); p1 = np.asarray(r["p"], float)
                if (float(r["t"]) - float(cur[-1]["t"]) > 0.9
                        or float(np.linalg.norm(p1 - p0)) > 400.0
                        or r.get("ring") != cur[-1].get("ring")):
                    segs.append((sd, cur)); cur = []
            cur.append(r)
        if cur:
            segs.append((sd, cur))
    return segs


def shadow_dataset(files):
    """返回 shadow-only 数据集 dict 与统计."""
    rows = _load_rows(files)
    segs = _segments(rows)
    states, prevs, tgts, structs = [], [], [], []
    used_segs = 0
    n_frames = 0
    maxL = 0.0
    drop = 0
    for sd, seg in segs:
        if len(seg) < 5:
            continue
        P = np.array([r["p"] for r in seg], float)
        if float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) < 25.0:
            continue
        try:
            R = np.array([rpy_to_R(*np.radians([float(v) for v in r["rpy"]])) for r in seg], float)
        except Exception:
            continue
        # 统一 TCP 到吸嘴端 (法兰 TCP 沿工具 z 轴偏移 mouth): 与安全通道/页面显示同一点
        P = P + R[:, :, 2] * (81.6 if sd == "R" else 95.6)
        T = np.array([float(r["t"]) for r in seg], float)
        n = len(P)
        kk = min(9, n if n % 2 == 1 else n - 1)
        if kk < 3:
            continue
        cf = CorridorFrame(_smooth(P, kk), step=4.0)
        L = max(float(cf.L), 1e-6)
        h = None
        s, dn, db, om = [], [], [], []
        for i in range(n):
            q = cf.project(P[i], R[i], s_hint=h, window=30.0)
            h = q["s"]
            s.append(q["s"]); dn.append(q["d_N"]); db.append(q["d_B"])
            om.append(q["omega"])
        s, dn, db, om = map(np.asarray, (s, dn, db, om))
        dt = np.diff(T)
        dtv = dt[(dt > 0.03) & (dt < 0.7)]
        dt_med = float(np.median(dtv)) if len(dtv) else 0.25
        kdt = DT_TARGET / max(dt_med, 1e-3)
        ds = np.diff(s) * kdt; ddn = np.diff(dn) * kdt
        ddb = np.diff(db) * kdt; dom = np.diff(om, axis=0) * kdt
        ok = (np.abs(ds) <= 30.0) & (np.abs(dom).max(axis=1) <= 1.2)
        drop += int((~ok).sum())
        if not ok.any():
            continue
        st = np.column_stack([s[:-1] / L, dn[:-1], db[:-1], om[:-1]])
        dl = np.column_stack([ds, ddn, ddb, dom])
        pv = np.zeros_like(dl)
        pair = ok[:-1] & ok[1:]
        pv[1:, :] = np.where(pair[:, None], dl[:-1], 0.0)
        states.append(st[ok]); tgts.append(dl[ok]); prevs.append(pv[ok])
        structs.append((s[:-1][ok] > 0.85 * L).astype(np.float32))
        used_segs += 1
        n_frames += n
        maxL = max(maxL, L)
    if not states:
        return None, dict(n_segs=len(segs), used_segs=0, n_frames=0, n_samples=0, dropped=drop)
    state = np.vstack(states); prev = np.vstack(prevs); tgt = np.vstack(tgts)
    struct = np.concatenate(structs)
    obs = np.column_stack([state, prev, np.linalg.norm(prev[:, :3], axis=1), np.linalg.norm(prev[:, 3:], axis=1)])
    D = dict(state=state, prev=prev, tgt=tgt, struct=struct, obs=obs,
             L=maxL, n_frames=n_frames, n_segs=used_segs, dropped=drop)
    stats = dict(n_segs=len(segs), used_segs=used_segs, n_frames=n_frames,
                 n_samples=int(len(state)), dropped=drop, L=round(maxL, 1))
    return D, stats


def build_combined(shadow, files):
    base = build_dataset(TRAJS)
    keys = ["state", "prev", "tgt", "struct", "obs"]
    D = {}
    for k in keys:
        a = np.asarray(base[k], float); b = np.asarray(shadow[k], float)
        D[k] = np.concatenate([a, b], axis=0) if a.ndim == 1 else np.vstack([a, b])
    D["n_frames"] = int(base["n_frames"]) + int(shadow["n_frames"])
    D["n_segs"] = int(base["n_segs"]) + int(shadow["n_segs"])
    D["dropped"] = int(base["dropped"]) + int(shadow["dropped"])
    D["L"] = max(float(base["L"]), float(shadow["L"]))
    return D, int(len(base["obs"])), int(len(shadow["obs"]))


def run_folds(npz, epochs, device, folds=5):
    env = os.environ.copy()
    env.update({"ZMAX_ROOT": ROOT, "DEVICE": device, "EPOCHS": str(epochs),
                "FRENET_DATA_NPZ": npz, "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"})
    if str(device).lower() == "cpu":
        env["TORCH_DEVICE_BACKEND_AUTOLOAD"] = "0"
    py = os.environ.get("ZMAX_TRAIN_PY") or sys.executable
    out = []
    for f in range(folds):
        env["VA_PHASE"] = str(f)
        log("train_fold_start", fold=f, epochs=epochs, device=device)
        p = subprocess.run([py, "-u", os.path.join(ROOT, "tools", "train_intact_frenet.py")],
                           env=env, cwd=ROOT, capture_output=True, text=True)
        metrics = None
        for line in p.stdout.splitlines():
            if line.startswith("[eval]") and "axial_mm" in line:
                try:
                    metrics = json.loads(line[len("[eval]"):].strip())
                except Exception:
                    pass
        if p.returncode != 0 or not metrics:
            log("train_fold_failed", fold=f, rc=p.returncode,
                tail=(p.stderr or p.stdout)[-400:])
            return None, str((p.stderr or p.stdout)[-400:])
        out.append({"fold": f, "metrics": metrics})
        log("train_fold_done", fold=f, metrics=metrics)
    return out, ""


def summarize(fold_res):
    names = ["intact_frenet", "zero", "mean", "last_prev"]
    out = {}
    for nm in names:
        keys = ["axial_mm", "radial_mm", "rot_deg"]
        out[nm] = {k: round(sum(m["metrics"][[x["name"] for x in m["metrics"]].index(nm)][k]
                                for m in fold_res) / len(fold_res), 3) for k in keys}
    return out


def write_eval(d):
    try:
        tmp = EVAL + ".tmp"
        json.dump(d, open(tmp, "w"), ensure_ascii=False, indent=2)
        os.replace(tmp, EVAL)
    except Exception as e:  # noqa: BLE001
        log("eval_write_fail", err=str(e))


def _scene_busy():
    try:
        d = json.loads(urllib.request.urlopen(BASE + "/space/tray/scene/arm_state", timeout=3.0).read().decode("utf-8"))
        pg = d.get("page") or {}
        return bool(pg.get("busy")), str(pg.get("action") or "")[:80]
    except Exception as e:  # noqa: BLE001
        return False, "arm_state unavailable: %s" % e


def run_once(min_new_samples, epochs, device, max_shadow_samples=600, allow_busy=False):
    files = _traj_files()
    sig = _sig(files)
    st = {}
    try:
        st = json.load(open(STATE, encoding="utf-8"))
    except Exception:
        st = {}
    if not files:
        log("stopped_insufficient_data", reason="no_shadow_traj_files")
        write_eval({"ts": time.strftime("%F %T"), "status": "insufficient_data",
                    "reason": "还没有 frenet_shadow_traj_*.jsonl（先跑 7 盘摆盘，影子 worker 会自动记录）",
                    "n_shadow_samples": 0, "n_segs": 0})
        return 0
    if st.get("sig") == sig and st.get("epochs") == epochs and st.get("device") == device:
        log("skip_no_new_traj", files=len(files))
        return 0
    if not allow_busy:
        _busy, _act = _scene_busy()
        if _busy:
            log("skip_scene_busy", action=_act)
            return 0
    shadow, ss = shadow_dataset(files)
    last_n = int(st.get("last_trained_shadow_samples") or 0)
    new_n = (ss["n_samples"] - last_n) if last_n > 0 else ss["n_samples"]
    if shadow is None or new_n < min_new_samples:
        out = {"ts": time.strftime("%F %T"), "status": "insufficient_data",
               "reason": "shadow 新样本不足 (%d 新增 / 总 %d, 需>=%d)" % (
                   max(0, new_n), ss.get("n_samples", 0), min_new_samples),
               "n_shadow_samples": ss.get("n_samples", 0),
               "new_shadow_samples": max(0, new_n), "last_trained_shadow_samples": last_n,
               "stats": ss, "traj_files": len(files),
               "note": "只读影子采集继续; 未训练"}
        log("stopped_insufficient_data", **{k: out[k] for k in ("reason", "n_shadow_samples", "stats")})
        write_eval(out)
        st.update({"sig": sig, "ts": time.strftime("%F %T"), "epochs": epochs, "device": device,
                   "last_status": out["status"]})
        os.makedirs(SELF_DIR, exist_ok=True)
        json.dump(st, open(STATE, "w"), ensure_ascii=False)
        return 0
    ts = time.strftime("%Y%m%d_%H%M%S")
    npz = os.path.join(SELF_DIR, "shadow_dataset_%s.npz" % ts)
    os.makedirs(SELF_DIR, exist_ok=True)
    # 限制单次训练影子样本数 (均匀抽样保留时间顺序), 防止数据变大后训练过慢
    n_sh_total = int(len(shadow["obs"]))
    if max_shadow_samples and n_sh_total > max_shadow_samples:
        idx = np.unique(np.linspace(0, n_sh_total - 1, int(max_shadow_samples)).astype(int))
        shadow = {k: (v[idx] if k in ("state", "prev", "tgt", "struct", "obs") else v)
                  for k, v in shadow.items()}
        ss["used_for_train"] = int(len(idx))
        ss["subsampled_from"] = n_sh_total
    else:
        ss["used_for_train"] = n_sh_total
    D, n_base, n_shadow = build_combined(shadow, files)
    np.savez_compressed(npz, **D)
    log("dataset_built", npz=npz, n_base=n_base, n_shadow=n_shadow,
        n_total=int(len(D["obs"])), segments=ss)
    # 备份在役权重, 训练后无论成败还原
    live_ck = os.path.join(REPORTS, "intact_frenet.pt")
    bak = os.path.join(SELF_DIR, "_live_backup.pt")
    if os.path.exists(live_ck):
        shutil.copy(live_ck, bak)
    fold_res, err_tail = run_folds(npz, epochs, device)
    last_fold_ck = os.path.join(SELF_DIR, "shadow_lastfold_%s.pt" % ts)
    if os.path.exists(live_ck):
        shutil.copy(live_ck, last_fold_ck)
    if os.path.exists(bak):
        shutil.copy(bak, live_ck)
        os.remove(bak)
    if fold_res is None:
        out = {"ts": time.strftime("%F %T"), "status": "training_failed", "err": err_tail,
               "n_shadow_samples": n_shadow, "n_base_samples": n_base, "folds": 0}
        log("stopped_training_failed", err=err_tail[-200:])
        write_eval(out)
        st.update({"sig": sig, "ts": time.strftime("%F %T"), "epochs": epochs, "device": device,
                   "last_status": "training_failed"})
        json.dump(st, open(STATE, "w"), ensure_ascii=False)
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
    cand = os.path.join(REPORTS, "intact_frenet_candidate.pt")
    if passed:
        shutil.copy(last_fold_ck, cand)
    out = {"ts": time.strftime("%F %T"), "source": "frenet_shadow_worker traj (shadow mode, read-only)",
           "status": status, "promoted": False, "n_shadow_samples": n_shadow,
           "n_shadow_total_samples": ss.get("n_samples", n_shadow),
           "n_base_samples": n_base, "n_total_samples": int(len(D["obs"])),
           "stats": ss, "summary": summ, "gate": gate, "folds": fold_res,
           "candidate": (cand if passed else None),
           "note": "影子只读学习: 只写候选/intact_frenet_candidate.pt; 不自动替换在役/影子权重, 不下发动作"}
    log("loop_done", status=status, promoted=False, gate=gate, summary=summ,
        n_shadow=n_shadow, n_total=int(len(D["obs"])))
    write_eval(out)
    st.update({"sig": sig, "ts": time.strftime("%F %T"), "epochs": epochs, "device": device,
               "last_status": status,
               "last_trained_shadow_samples": int(ss.get("n_samples", 0))})
    json.dump(st, open(STATE, "w"), ensure_ascii=False)
    return 0 if not passed else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-new-samples", type=int, default=200)
    ap.add_argument("--epochs", type=int, default=400)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--max-shadow-samples", type=int, default=600)
    ap.add_argument("--allow-busy", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=float, default=300.0)
    a = ap.parse_args()
    os.makedirs(SELF_DIR, exist_ok=True)
    if a.dry_run:
        files = _traj_files()
        shadow, ss = shadow_dataset(files)
        print(json.dumps({"files": len(files), "stats": ss,
                          "shadow_samples": (len(shadow["obs"]) if shadow is not None else 0)},
                         ensure_ascii=False, indent=2))
        return 0
    if a.watch:
        log("watch_start", interval=a.interval, min_new_samples=a.min_new_samples, epochs=a.epochs)
        while True:
            try:
                run_once(a.min_new_samples, a.epochs, a.device,
                         max_shadow_samples=a.max_shadow_samples, allow_busy=a.allow_busy)
            except Exception as e:  # noqa: BLE001
                log("loop_err", err="%s: %s" % (type(e).__name__, e))
            time.sleep(max(10.0, a.interval))
    else:
        return run_once(a.min_new_samples, a.epochs, a.device,
                        max_shadow_samples=a.max_shadow_samples, allow_busy=a.allow_busy)


if __name__ == "__main__":
    sys.exit(main())

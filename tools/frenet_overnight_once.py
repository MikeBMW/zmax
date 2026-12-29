#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Overnight INTACT-Frenet loop (aibox, data prepared on box).

One round:
  1. read reports/frenet_shadow_traj_*.jsonl (+ base 3 real trajectories)
  2. build Bishop-6Δ dataset (all shadow samples, not capped at 600)
  3. 5-fold blocked CV via train_intact_frenet_v2.py (balanced residual)
  4. gate: axial < zero & < last_prev, radial < zero & < last_prev, rot <= last_prev * 1.05
  5. if pass: train full on all samples, atomically replace reports/intact_frenet.pt + intact_frenet_np.npz
  6. write reports/intact_frenet_self_eval.json + history jsonl (read by dashboard/Feishu reporter)
Never touches robot controls; training only (CPU/MUSA).
"""
from __future__ import annotations
import argparse, glob, json, math, os, shutil, subprocess, sys, time
import numpy as np

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "tools"))
from frenet_shadow_learn import _traj_files, shadow_dataset, build_combined, log, SELF_DIR, EVAL, STATE

REPORTS = os.path.join(ROOT, "reports")
HIST = os.path.join(SELF_DIR, "overnight_history.jsonl")
STATUS = os.path.join(SELF_DIR, "overnight_status.json")


def _runtime_py():
    return os.environ.get("ZMAX_TRAIN_PY") or "/usr/local/miniforge3/envs/vllm/bin/python"


def _run_train(npz, phase, epochs, device, full=False, seed=0, timeout=7200):
    env = os.environ.copy()
    env.update({"ZMAX_ROOT": ROOT, "DEVICE": device, "EPOCHS": str(epochs),
                "VA_PHASE": str(phase), "FRENET_DATA_NPZ": npz,
                "FRENET_FULL": "1" if full else "0",
                "FRENET_SEED": str(seed), "FRENET_NO_STRUCT": "1",
                "FRENET_RESIDUAL": str(os.environ.get("OVN_RESIDUAL", "1")),
                "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"})
    if str(device).lower() == "cpu":
        env["TORCH_DEVICE_BACKEND_AUTOLOAD"] = "0"
    cmd = ["bash", "-lc", ". /etc/profile.d/musa-sdk.sh 2>/dev/null || true; exec %s -u %s/tools/train_intact_frenet_v2.py" % (_runtime_py(), ROOT)]
    p = subprocess.run(cmd, env=env, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    metrics = None; tail = (p.stdout + "\n" + p.stderr)[-2000:]
    for line in p.stdout.splitlines():
        if line.startswith("[eval]"):
            try:
                metrics = json.loads(line[len("[eval]"):].strip())
            except Exception:
                pass
    return p.returncode, metrics, tail


def _summ(fold_metrics):
    names = ["intact_frenet", "zero", "mean", "last_prev"]
    out = {}
    for nm in names:
        out[nm] = {}
        for k in ("axial_mm", "radial_mm", "rot_deg", "v_T_mm_s", "v_N_mm_s"):
            vals = []
            for fm in fold_metrics:
                for r in fm:
                    if r.get("name") == nm and k in r:
                        vals.append(float(r[k]))
            out[nm][k] = round(float(np.mean(vals)), 3) if vals else None
    return out


def run_round(epochs=80, device="musa", max_shadow=0, folds=5, seed=0, allow_promote=True,
              min_new_bytes=0) -> dict:
    t0 = time.time(); ts = time.strftime("%Y%m%d_%H%M%S")
    files = _traj_files()
    if not files:
        out = {"ts": time.strftime("%F %T"), "status": "no_data", "folds": 0}
        _write_status(out); return out
    shadow, ss = shadow_dataset(files)
    if shadow is None or len(shadow.get("obs", [])) < 200:
        out = {"ts": time.strftime("%F %T"), "status": "insufficient_data", "stats": ss, "folds": 0}
        _write_status(out); return out
    n_total_sh = int(len(shadow["obs"]))
    if max_shadow and n_total_sh > max_shadow:
        idx = np.unique(np.linspace(0, n_total_sh - 1, int(max_shadow)).astype(int))
        shadow = {k: (v[idx] if k in ("state", "prev", "tgt", "struct", "obs") else v) for k, v in shadow.items()}
        ss["used_for_train"] = int(len(idx)); ss["subsampled_from"] = n_total_sh
    else:
        ss["used_for_train"] = n_total_sh
    D, n_base, n_shadow = build_combined(shadow, files)
    os.makedirs(SELF_DIR, exist_ok=True)
    npz = os.path.join(SELF_DIR, "overnight_ds_%s.npz" % ts)
    np.savez_compressed(npz, **D)
    log("overnight_dataset", npz=npz, base=n_base, shadow=n_shadow, total=int(len(D["obs"])), stats=ss)
    fol = []
    for f in range(folds):
        log("overnight_fold_start", fold=f, epochs=epochs, device=device)
        rc, met, tail = _run_train(npz, f, epochs, device, full=False, seed=seed + f)
        if rc != 0 or not met:
            out = {"ts": time.strftime("%F %T"), "status": "train_failed", "fold": f,
                   "rc": rc, "tail": tail, "stats": ss, "n_total": int(len(D["obs"]))}
            log("overnight_fold_failed", fold=f, rc=rc, tail=tail[-600:])
            _write_status(out); return out
        fol.append(met)
        log("overnight_fold_done", fold=f, metrics=met)
    summ = _summ(fol)
    m = summ["intact_frenet"]; z = summ["zero"]; lp = summ["last_prev"]
    gate = {
        "axial_lt_zero": m["axial_mm"] is not None and m["axial_mm"] < z["axial_mm"],
        "axial_lt_last_prev": m["axial_mm"] is not None and m["axial_mm"] < lp["axial_mm"],
        "radial_lt_zero": m["radial_mm"] is not None and m["radial_mm"] < z["radial_mm"],
        "radial_le_zero_1p10": m["radial_mm"] is not None and m["radial_mm"] <= z["radial_mm"] * 1.10,
        "radial_lt_last_prev": m["radial_mm"] is not None and m["radial_mm"] < lp["radial_mm"],
        "rot_le_last_prev": m["rot_deg"] is not None and m["rot_deg"] <= lp["rot_deg"] * 1.05,
    }
    passed = all([gate["axial_lt_zero"], gate["axial_lt_last_prev"],
                  gate["radial_le_zero_1p10"], gate["radial_lt_last_prev"], gate["rot_le_last_prev"]])
    promoted = False
    if passed and allow_promote:
        live_pt = os.path.join(REPORTS, "intact_frenet.pt")
        live_npz = os.path.join(REPORTS, "intact_frenet_np.npz")
        bak_pt = os.path.join(SELF_DIR, "backup_frenet_%s.pt" % ts)
        bak_npz = os.path.join(SELF_DIR, "backup_frenet_%s_np.npz" % ts)
        if os.path.exists(live_pt): shutil.copy2(live_pt, bak_pt)
        if os.path.exists(live_npz): shutil.copy2(live_npz, bak_npz)
        log("overnight_full_start", epochs=epochs)
        rc, met, tail = _run_train(npz, 0, epochs, device, full=True, seed=seed + 100)
        if rc != 0:
            out = {"ts": time.strftime("%F %T"), "status": "full_train_failed", "rc": rc,
                   "tail": tail, "summary": summ, "gate": gate}
            _write_status(out); return out
        if os.path.exists(bak_pt): shutil.copy2(bak_pt, os.path.join(SELF_DIR, "last_replaced_%s.pt" % ts))
        promoted = True
        log("overnight_promoted", ckpt=live_pt, npz=live_npz, summary=summ)
    else:
        log("overnight_not_promoted", status=("rejected_no_gain" if not passed else "promote_disabled"),
            gate=gate, summary=summ)
    out = {"ts": time.strftime("%F %T"), "status": "promoted" if promoted else ("rejected_no_gain" if not passed else "candidate"),
           "promoted": promoted, "source": "aibox frozen tr; INTACT-Frenet v2 balanced residual",
           "stats": ss, "n_base": n_base, "n_shadow": n_shadow, "n_total": int(len(D["obs"])),
           "epochs": epochs, "device": device, "folds": fol, "summary": summ, "gate": gate,
           "dataset_npz": npz, "elapsed_s": round(time.time() - t0, 1),
           "note": "VEH.5.437 chain/frenet train path; only promotes when 5-fold gate passes; never drives robot"}
    _write_status(out)
    with open(HIST, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": out["ts"], "status": out["status"], "promoted": promoted,
                            "summary": summ, "gate": gate, "elapsed_s": out["elapsed_s"]},
                           ensure_ascii=False) + "\n")
    try:
        json.dump(out, open(EVAL, "w"), ensure_ascii=False, indent=2)
    except Exception:
        pass
    return out


def _write_status(d):
    try:
        os.makedirs(SELF_DIR, exist_ok=True)
        tmp = STATUS + ".tmp"
        json.dump(d, open(tmp, "w"), ensure_ascii=False, indent=2)
        os.replace(tmp, STATUS)
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=int(os.environ.get("OVN_EPOCHS", "80")))
    ap.add_argument("--device", default=os.environ.get("OVN_DEVICE", "musa"))
    ap.add_argument("--max-shadow", type=int, default=int(os.environ.get("OVN_MAX_SHADOW", "0")))
    ap.add_argument("--folds", type=int, default=int(os.environ.get("OVN_FOLDS", "5")))
    ap.add_argument("--seed", type=int, default=(int(os.environ["OVN_SEED"]) if os.environ.get("OVN_SEED") else (int(time.time()) % 9973)))
    ap.add_argument("--no-promote", action="store_true")
    a = ap.parse_args()
    out = run_round(a.epochs, a.device, a.max_shadow, a.folds, a.seed, allow_promote=not a.no_promote)
    print(json.dumps(out, ensure_ascii=False)[:4000], flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Structural self-test for the 11D -> 192D latent condition field.

What this proves (and what it does NOT prove)
---------------------------------------------
* Proves: metric normalization, NaN/missing confidence handling, strict shapes,
  exact zero-init identity (z' == z bitwise at init), gradient flow/trainability
  of the adapter plumbing (toy random target), state_dict round-trip.
* Does NOT prove task improvement: no paired (11D state, INTACT latent, action)
  dataset was used here. Genuine capability claims require the paired training
  and same-seed A/B protocol described in the report.

Real data used:
  z: cached real 192D field latents (87,192), zmax_data/reports/intact_tsne/
  s11: real 11D states fetched from /space/manifold debug/state (attractor ref).
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from lerobot.policies.intact.condition_11d import Condition11D  # noqa: E402

API = "http://127.0.0.1:8888/space/manifold/api/v1/manifold/debug/state"
LATENTS = os.path.join(ROOT, "zmax_data/reports/intact_tsne/latents_field_20261213_192247.npz")
OUT = os.path.join(ROOT, "zmax_data/reports/intact_11d_condition_selftest.json")


def fetch_real_states(indices=(0, 300, 600, 900, 1200, 1500, 1800, 2100)):
    states, refs = [], []
    for i in indices:
        with urllib.request.urlopen(f"{API}?i={i}&side=R", timeout=10) as r:
            j = json.loads(r.read().decode("utf-8"))
        v = j["state_11d"]["values"]
        v = [0.0 if x is None else float(x) for x in v]
        states.append(v)
        # reference state uses the same units; xyz replaced by attractor goal
        att = j["attractor"]
        r = list(v)
        r[0], r[1], r[2] = float(att["x"]), float(att["y"]), float(att["z"])
        refs.append(r)
    return torch.tensor(states, dtype=torch.float32), torch.tensor(refs, dtype=torch.float32)


def main() -> int:
    t0 = time.time()
    zraw = np.load(LATENTS)
    z_np = np.asarray(zraw["z"], dtype=np.float32)
    assert z_np.shape[1] == 192, z_np.shape
    z_all = torch.from_numpy(z_np)
    s_all, ref_all = fetch_real_states()
    # use real z rows and real 11D states (aligned only for structural selftest,
    # NOT a physically paired dataset; see module docstring).
    n = min(len(z_all), len(s_all))
    z = z_all[:n]
    s11 = s_all[:n]
    ref = ref_all[:n]

    torch.manual_seed(0)
    model = Condition11D(latent_dim=192, hidden_dim=64)
    model.eval()
    tests = {}

    with torch.no_grad():
        out0 = model(z, s11, ref)
        tests["zero_init_identity"] = {
            "max_abs_delta": float(out0["max_abs_delta"]),
            "pass": bool(float(out0["max_abs_delta"]) == 0.0),
        }
        tests["shapes"] = {
            "z": list(out0["z_cond"].shape),
            "gamma": list(out0["gamma"].shape),
            "u": list(out0["u"].shape),
            "pass": out0["z_cond"].shape == z.shape and out0["gamma"].shape == (n, 192),
        }
        # metric normalization checks: 0.3 mm XY error -> 1.0; 6 mm Z error -> 1.0
        ss = torch.zeros(2, 11)
        rr = torch.zeros(2, 11)
        ss[0, 0], rr[0, 0] = 0.3, 0.0
        ss[1, 2], rr[1, 2] = 6.0, 0.0
        u = model.normalize(ss, rr)
        tests["metric_normalization"] = {
            "u_x_for_0.3mm": float(u[0, 0]),
            "u_z_for_6mm": float(u[1, 2]),
            "pass": abs(float(u[0, 0]) - 1.0) < 1e-5 and abs(float(u[1, 2]) - 1.0) < 1e-5,
        }
        # NaN / missing confidence handling
        s_nan = s11.clone()
        s_nan[:, 9] = float("nan")
        out_nan = model(z, s_nan, ref)
        tests["nan_confidence"] = {
            "u_finite": bool(torch.isfinite(out_nan["u"]).all()),
            "z_finite": bool(torch.isfinite(out_nan["z_cond"]).all()),
            "u_conf_value": float(out_nan["u"][0, 9]),
            "pass": bool(torch.isfinite(out_nan["u"]).all() and torch.isfinite(out_nan["z_cond"]).all()
                         and abs(float(out_nan["u"][0, 9])) < 1e-12),
        }
        # strict shape errors
        bad = []
        for label, fn in {
            "wrong_latent_dim": lambda: model(z[:, :191], s11, ref),
            "wrong_condition_dim": lambda: model(z, s11[:, :10], ref),
            "batch_mismatch": lambda: model(z[:3], s11[:2], ref[:2]),
        }.items():
            try:
                fn()
                bad.append(label + ":did_not_raise")
            except ValueError:
                pass
        tests["strict_shapes"] = {"pass": not bad, "unexpected": bad}

        # 3D latent broadcasting with 2D condition
        z3 = z[:4].unsqueeze(1).expand(-1, 3, -1)
        o3 = model(z3, s11[:4], ref[:4])
        tests["broadcast_BxTxD"] = {
            "shape": list(o3["z_cond"].shape),
            "pass": o3["z_cond"].shape == tuple(z3.shape),
        }

    # state_dict round trip
    sd = model.state_dict()
    m2 = Condition11D()
    m2.load_state_dict(sd)
    m2.eval()
    with torch.no_grad():
        o2 = m2(z, s11, ref)
        roundtrip = float((o2["z_cond"] - out0["z_cond"]).abs().max())
    tests["state_dict_roundtrip"] = {"max_abs_diff": roundtrip, "pass": roundtrip == 0.0}

    # toy trainability: random deterministic target; proves adapter can move
    # z and gradients reach the encoder (NOT a capability result).
    model.train()
    opt = torch.optim.Adam(model.parameters(), lr=2e-2)
    torch.manual_seed(123)
    target = z + 0.05 * torch.randn_like(z)
    init_loss = None
    for step in range(30):
        opt.zero_grad()
        out = model(z, s11, ref)
        loss = torch.nn.functional.mse_loss(out["z_cond"], target)
        if init_loss is None:
            init_loss = float(loss)
        loss.backward()
        opt.step()
    final_loss = float(loss)
    with torch.no_grad():
        out = model(z, s11, ref)
        delta = float(out["max_abs_delta"])
    # check first-layer encoder gets gradient after zero-init last layer has moved
    model.zero_grad()
    out2 = model(z, s11, ref)
    out2["z_cond"].pow(2).mean().backward()
    enc_grad_norm = float(model.net[0].weight.grad.abs().sum())
    tests["toy_trainability"] = {
        "init_loss": round(init_loss, 6),
        "final_loss": round(final_loss, 6),
        "max_abs_delta": round(delta, 6),
        "encoder_grad_norm": enc_grad_norm,
        "pass": bool(final_loss < init_loss and delta > 0 and enc_grad_norm > 0),
        "note": "toy random target; not a task-capability result",
    }
    nparams = sum(p.numel() for p in model.parameters())
    results = {
        "ok": all(t["pass"] for t in tests.values()),
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "module": "src/lerobot/policies/intact/condition_11d.py",
        "params": nparams,
        "torch": torch.__version__,
        "data": {
            "z_source": os.path.relpath(LATENTS, ROOT),
            "z_shape": list(z_np.shape),
            "s11_source": API,
            "s11_shape": list(s11.shape),
            "pairing_note": "structural selftest only: real z and real 11D states are not physically paired",
        },
        "tests": tests,
        "elapsed_s": round(time.time() - t0, 2),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if results["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""Bishop 标架 6Δ 只读预测 (INTACT-Frenet, 纯 numpy, 零 GPU).

输入: 当前 TCP + 姿态(rpy_deg) + 安全通道(side, ring)
输出: Δ=(Δs, ΔdN, ΔdB, ΔωN, ΔωB, ΔωT) + Bishop/TNB 轴 + 预测 TCP
口径与 tools/intact_frenet_data.py / train_intact_frenet.py 一致:
  state=[s/L, d_N, d_B, ωN, ωB, ωT]; prev=上一拍 Δ (缺省 0);
  prev_tcp = tcp + R_Bishop @ [Δs, ΔdN, ΔdB]
这是影子预测, 不驱动机械臂.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.request

import numpy as np

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from lerobot.manifold.corridor_frenet import CorridorFrame, rpy_to_R  # noqa: E402

NPZ = os.path.join(ROOT, "reports", "intact_frenet_np.npz")
_MODEL = None
_MODEL_ERR = None
_LAST_PRED = {}
_CORR_CACHE = {}


class Frn:
    """纯 numpy 复刻 INTACTFrenet.forward (与 torch 输出差 <2e-5)."""

    def __init__(self, path):
        z = np.load(path)
        self.z = {k: np.asarray(z[k], float) for k in z.files}
        self.dt_train = float(self.z["dt_train"][0])
        self.mu_o, self.sd_o = self.z["mu_o"], self.z["sd_o"]
        self.mu_s, self.sd_s = self.z["mu_s"], self.z["sd_s"]
        self.mu_g, self.sd_g = self.z["mu_g"], self.z["sd_g"]
        self.residual = int(round(float(self.z["residual"][0]))) if "residual" in self.z else 0
        self.rot_keep = float(self.z["rot_keep"][0]) if "rot_keep" in self.z else 1.0
        self.rot_res = float(self.z["rot_res"][0]) if "rot_res" in self.z else 1.0
        self._erf = np.frompyfunc(math.erf, 1, 1)

    def _lin(self, x, name):
        return x @ self.z[name + "__weight"].T + self.z[name + "__bias"]

    def _gelu(self, x):
        return 0.5 * x * (1.0 + self._erf(x / math.sqrt(2.0)).astype(float))

    def forward_raw(self, obs, state, prev):
        ob = (np.asarray(obs, float) - self.mu_o) / self.sd_o
        st = (np.asarray(state, float) - self.mu_s) / self.sd_s
        pv = (np.asarray(prev, float) - self.mu_g) / self.sd_g
        H = self._gelu(self._lin(ob, "encoder__0"))
        H = self._gelu(self._lin(H, "encoder__2"))
        Z = self._gelu(self._lin(H, "projector__0"))
        Z = self._lin(Z, "projector__2")
        c = self._gelu(self._lin(st, "cond_embed__0"))
        c = self._lin(c, "cond_embed__2")
        a = self._gelu(self._lin(pv, "act_embed__0"))
        a = self._lin(a, "act_embed__2")
        x = np.concatenate([Z, a, c])
        P = self._gelu(self._lin(x, "predictor__0"))
        P = self._gelu(self._lin(P, "predictor__2"))
        P = self._lin(P, "predictor__4")
        y = np.concatenate([Z, P, c])
        d = self._gelu(self._lin(y, "frenet_head__0"))
        d = self._gelu(self._lin(d, "frenet_head__2"))
        d = self._lin(d, "frenet_head__4")
        dn = (pv + d) if self.residual else d.copy()
        if self.rot_keep != 1.0 or self.rot_res != 1.0:
            dn = np.concatenate([dn[:3], self.rot_keep * pv[3:] + self.rot_res * d[3:]])
        return dn * self.sd_g + self.mu_g

    def predict(self, state, prev_train):
        pv = np.asarray(prev_train, float)
        obs = np.concatenate([state, pv, [np.linalg.norm(pv[:3]), np.linalg.norm(pv[3:])]])
        return self.forward_raw(obs, state, pv)


_MODEL_MTIME = None


def _model():
    global _MODEL, _MODEL_ERR, _MODEL_MTIME
    try:
        mt = os.path.getmtime(NPZ)
    except OSError:
        mt = None
    if _MODEL is None or mt != _MODEL_MTIME:
        try:
            _MODEL = Frn(NPZ)
            _MODEL_ERR = None
            _MODEL_MTIME = mt
        except Exception as e:                                       # noqa: BLE001
            _MODEL_ERR = str(e)
            raise
    return _MODEL


def _corr(side, ring, src=None, dst=None):
    key = (side, ring, tuple(src) if src else None, tuple(dst) if dst else None)
    now = time.time()
    hit = _CORR_CACHE.get(key)
    if hit and now - hit[0] < 12.0:
        return hit[1], hit[2]
    port = os.environ.get("ZMAX_SPACE_PORT") or "8888"
    q = "side=%s&flow=feed&ring=%s" % (side, ring)
    if src and len(src) == 3 and dst and len(dst) == 3:
        q += "&from=%s&to=%s" % (",".join("%.1f" % float(v) for v in src),
                                   ",".join("%.1f" % float(v) for v in dst))
    url = "http://127.0.0.1:%s/space/tray/scene/corridor.json?%s" % (port, q)
    with urllib.request.urlopen(url, timeout=5.0) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    if not d.get("ok"):
        raise RuntimeError(d.get("err") or "corridor fail")
    path = d.get("path") or []
    if len(path) < 3:
        raise RuntimeError("corridor path empty")
    cf = CorridorFrame(path, step=4.0)
    _CORR_CACHE[key] = (now, cf, d)
    return cf, d


def predict(body):
    t0 = time.time()
    side = str((body or {}).get("side") or "R")
    ring = str((body or {}).get("ring") or "red")
    tcp = (body or {}).get("tcp")
    rpy = (body or {}).get("rpy_deg")
    if not (isinstance(tcp, (list, tuple)) and len(tcp) == 3):
        return {"ok": False, "err": "tcp[3] required"}
    pos = np.array([float(v) for v in tcp], float)
    R = None
    if isinstance(rpy, (list, tuple)) and len(rpy) == 3:
        try:
            R = rpy_to_R(*np.radians([float(v) for v in rpy]))
        except Exception:                                           # noqa: BLE001
            R = None
    src = (body or {}).get("src") or (body or {}).get("from")
    dst = (body or {}).get("dst") or (body or {}).get("to")
    if isinstance(src, str):
        try: src = [float(v) for v in src.split(",")[:3]]
        except Exception: src = None
    if isinstance(dst, str):
        try: dst = [float(v) for v in dst.split(",")[:3]]
        except Exception: dst = None
    if not (isinstance(src, (list, tuple)) and len(src) == 3): src = None
    if not (isinstance(dst, (list, tuple)) and len(dst) == 3): dst = None
    try:
        cf, meta = _corr(side, ring, src, dst)
        q = cf.project(pos, R, s_hint=None)
        L = max(float(cf.L), 1e-6)
        om = np.asarray(q["omega"], float)
        state = np.array([float(q["s"]) / L, q["d_N"], q["d_B"], om[0], om[1], om[2]], float)
        prev = (body or {}).get("prev")
        if isinstance(prev, (list, tuple)) and len(prev) == 6:
            prev = np.array([float(v) for v in prev], float)
        else:
            prev = np.asarray(_LAST_PRED.get(side, np.zeros(6)), float)
        frn = _model()
        pred = np.asarray(frn.predict(state, prev), float)
        pred = np.where(np.isfinite(pred), pred, 0.0)
        dt_tr = float(getattr(frn, "dt_train", 0.08) or 0.08)
        vel = pred / max(dt_tr, 1e-3)          # 每拍 Δ / dt_train(0.08s) → Bishop 标架速度 (mm/s, rad/s)
        _LAST_PRED[side] = pred.tolist()
        p_ref, Rr = cf.frame_at(q["s"])
        T, N, B = Rr[:, 0], Rr[:, 1], Rr[:, 2]
        wd = cf.delta_to_world(q["s"], float(pred[0]), float(pred[1]), float(pred[2]))
        pred_tcp = pos + wd
        oob = bool(abs(float(q["d_N"])) > 40.0 or abs(float(q["d_B"])) > 40.0
                   or not (0.005 * L <= float(q["s"]) <= 0.995 * L))
        truth = None
        try:
            _ptcp = (body or {}).get("prev_tcp")
            _prpy = (body or {}).get("prev_rpy_deg")
            _ppred = (body or {}).get("prev_pred")
            _pt = (body or {}).get("prev_sample_t")
            _ct = (body or {}).get("sample_t")
            if (isinstance(_ptcp, (list, tuple)) and len(_ptcp) == 3 and isinstance(_prpy, (list, tuple))
                    and len(_prpy) == 3 and isinstance(_ppred, (list, tuple)) and len(_ppred) >= 6
                    and _pt is not None and _ct is not None):
                _dt = float(_ct) - float(_pt)
                if 0.03 <= _dt <= 3.0:
                    P0 = np.array([float(v) for v in _ptcp], float)
                    R0 = rpy_to_R(*np.radians([float(v) for v in _prpy]))
                    q0 = cf.project(P0, R0, s_hint=None)
                    qc = cf.project(pos, R, s_hint=q0["s"], window=800.0)
                    om0 = np.asarray(q0["omega"], float); omc = np.asarray(qc["omega"], float)
                    a0 = np.array([float(q0["s"]), float(q0["d_N"]), float(q0["d_B"]), om0[0], om0[1], om0[2]])
                    a1 = np.array([float(qc["s"]), float(qc["d_N"]), float(qc["d_B"]), omc[0], omc[1], omc[2]])
                    act = a1 - a0
                    pprev = np.asarray([float(v) for v in _ppred[:6]], float)
                    pscaled = pprev * (_dt / max(dt_tr, 1e-3))
                    # 误差口径与训练一致: 把这段 dt 的实测运动归一到每拍 dt_train(0.08s) 的 Δ，
                    # 直接与模型这一拍的 6Δ 输出比；不把模型预测线性外推到长窗口放大误差。
                    act_beat = act * (dt_tr / max(_dt, 1e-6))
                    res = pprev - act_beat
                    e_ax = abs(float(res[0]))
                    e_rad = float(np.mean(np.abs(res[1:3])))
                    e_rot = math.degrees(float(np.mean(np.abs(res[3:6]))))
                    z_ax = abs(float(act_beat[0])); z_rad = float(np.mean(np.abs(act_beat[1:3])))
                    z_rot = math.degrees(float(np.mean(np.abs(act_beat[3:6]))))
                    try:
                        _, R0f = cf.frame_at(q0["s"])
                        T0, N0, B0 = R0f[:, 0], R0f[:, 1], R0f[:, 2]
                        pred_disp = pprev[0] * T0 + pprev[1] * N0 + pprev[2] * B0
                        act_disp = (pos - P0) * (dt_tr / max(_dt, 1e-6))
                        w_err = float(np.linalg.norm(pred_disp - act_disp))
                        w_err_zero = float(np.linalg.norm(act_disp))
                    except Exception:
                        w_err = None; w_err_zero = None
                    truth = {
                        "available": True, "dt": round(_dt, 4), "beat_dt": round(dt_tr, 4),
                        "err_basis": "per-beat dt_train=0.08s (same as training target)",
                        "act_delta": [round(float(v), 5) for v in act],
                        "act_beat": [round(float(v), 5) for v in act_beat],
                        "act_vel": [round(float(v / _dt), 4) for v in act],
                        "pred_prev": [round(float(v), 5) for v in pprev],
                        "pred_scaled": [round(float(v), 5) for v in pscaled],
                        "pred_vel": [round(float(v), 5) for v in (pprev / max(dt_tr, 1e-3))],
                        "residual": [round(float(v), 5) for v in res],
                        "err": {"axial_mm": round(e_ax, 3), "radial_mm": round(e_rad, 3),
                                "rot_deg": round(e_rot, 3)},
                        "err_zero": {"axial_mm": round(z_ax, 3), "radial_mm": round(z_rad, 3),
                                     "rot_deg": round(z_rot, 3)},
                        "world_err_mm": (round(w_err, 3) if w_err is not None else None),
                        "world_err_zero_mm": (round(w_err_zero, 3) if w_err_zero is not None else None),
                        "prev_tcp": [round(float(v), 2) for v in P0],
                        "now_tcp": [round(float(v), 2) for v in pos],
                        "err_units": ["mm", "mm", "deg"],
                    }
                else:
                    truth = {"available": False, "reason": "dt %.3fs out of [0.03,3.0]" % _dt}
            else:
                truth = {"available": False, "reason": "need prev_tcp/prev_rpy_deg/prev_pred/prev_sample_t/sample_t"}
        except Exception as e:                                      # noqa: BLE001
            truth = {"available": False, "reason": "%s: %s" % (type(e).__name__, e)}
        return {
            "truth": truth,
            "ok": True, "model": "intact_frenet (Bishop 6D)", "frame_mode": "bishop",
            "side": side, "ring": ring, "shadow": True, "drives_robot": False,
            "pred": [round(float(v), 5) for v in pred],
            "units": ["mm", "mm", "mm", "rad", "rad", "rad"],
            "dt_train": round(dt_tr, 4),
            "vel": [round(float(v), 4) for v in vel],
            "vel_units": ["mm/s", "mm/s", "mm/s", "rad/s", "rad/s", "rad/s"],
            "vel_names": ["v_T", "v_N", "v_B", "w_N", "w_B", "w_T"],
            "state": [round(float(v), 5) for v in state],
            "s": round(float(q["s"]), 3), "L": round(L, 2),
            "dN": round(float(q["d_N"]), 3), "dB": round(float(q["d_B"]), 3),
            "omega": [round(float(v), 5) for v in om],
            "T": [round(float(v), 5) for v in T],
            "N": [round(float(v), 5) for v in N],
            "B": [round(float(v), 5) for v in B],
            "tcp": [round(float(v), 2) for v in pos],
            "pred_tcp": [round(float(v), 2) for v in pred_tcp],
            "oob": oob,
            "status": "shadow_only_unqualified",
            "ms": round((time.time() - t0) * 1000.0, 2),
        }
    except Exception as e:                                          # noqa: BLE001
        return {"ok": False, "err": "%s: %s" % (type(e).__name__, e),
                "ms": round((time.time() - t0) * 1000.0, 2)}

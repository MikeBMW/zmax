#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🎯 L3 粗意图头 (coarse intent head) —— (z_t ⊕ z_goal) → 到目标的位移。

定位 (别夸大):
  · 输入只有视觉潜变量: 当前帧 z_t + 目标帧 z_goal, **不含动作**, 不预测力/公差/夹爪。
  · 输出是"到目标还有多远、往哪走"的**粗意图**, leave-one-episode-out 实测 39mm 级
    (目标幅度 ~113mm)。它负责"去哪"这一半, 毫米级定位与不撞碎由视觉几何 + 流形 QP 收口。
  · 权重是 ridge 闭式解, 无随机性; 指标与溯源写在 models/l3_intent_head.json 里,
    读不到权重就 ready=False, 不编数 (老倪红线: 不做假映射)。

用法:
    h = L3IntentHead()               # 默认 models/l3_intent_head.npz
    h.info()["cv_mae_mm"]            # 诚实误差
    out = h.predict(z_t, z_goal, pose_now_mm=[x,y,z], step_cap_mm=5.0)
    out["delta_step_m"]              # 每拍位移 (米, 4 维含进度=0) —— 直接当 ss_mani11 in3.delta
"""
from __future__ import annotations

import json
import os

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
NPZ = os.path.join(ROOT, "models/l3_intent_head.npz")
META = os.path.join(ROOT, "models/l3_intent_head.json")


class L3IntentHead:
    name = "l3_intent_head"
    version = "1.0"

    def __init__(self, npz: str | None = None, meta: str | None = None) -> None:
        self.npz_path = npz or NPZ
        self.meta_path = meta or META
        self.ready = False
        self.reason = ""
        self.info_d: dict = {}
        self._mu = self._sd = self._W = self._b = None
        try:
            with np.load(self.npz_path) as z:
                self._mu = np.asarray(z["mu"], float)
                self._sd = np.asarray(z["sd"], float)
                self._W = np.asarray(z["W"], float)
                self._b = np.asarray(z["b"], float)
            with open(self.meta_path, encoding="utf-8") as f:
                self.info_d = json.load(f)
            if self._W.shape[0] != self._mu.size:
                raise ValueError("权重维度不一致: W%s vs mu%d" % (self._W.shape, self._mu.size))
            self.ready = True
        except FileNotFoundError:
            self.reason = "权重不存在 (先跑 tools/train_l3_intent_head.py): %s" % self.npz_path
        except Exception as e:                                        # noqa: BLE001
            self.reason = "%s: %s" % (type(e).__name__, e)

    # ── 信息 ────────────────────────────────────────────────────
    def info(self) -> dict:
        if not self.ready:
            return {"ok": False, "ready": False, "reason": self.reason, "name": self.name}
        m = self.info_d
        return {"ok": True, "ready": True, "name": self.name,
                "feat_dim": int(m.get("feat_dim", self._mu.size)),
                "n": m.get("n"), "created": m.get("created"),
                "cv_r2": m.get("cv_r2"), "cv_mae_mm": m.get("cv_mae_mm"),
                "zero_mae_mm": m.get("zero_mae_mm"), "gain_vs_zero_pct": m.get("gain_vs_zero_pct"),
                "per_dim_mae_mm": m.get("cv_mae_per_dim_mm"),
                "goal_definition": m.get("goal_definition"),
                "caveat": m.get("usage_caveat"),
                "provenance": m.get("provenance")}

    # ── 预测 ────────────────────────────────────────────────────
    def predict(self, z_t, z_goal, pose_now_mm=None, step_cap_mm: float = 5.0,
                clip_mm: float = 60.0) -> dict:
        if not self.ready:
            return {"ok": False, "reason": self.reason}
        zt = np.asarray(z_t, np.float32).ravel()
        zg = np.asarray(z_goal, np.float32).ravel()
        if zt.size != zg.size:
            return {"ok": False, "reason": "z_t/z_goal 维度不一致 %d vs %d" % (zt.size, zg.size)}
        x = np.concatenate([zt, zg])
        if x.size != self._mu.size:
            return {"ok": False, "reason": "特征维度不符: 头要 %d, 收到 %d (近几拍 z 维度变了?)"
                    % (self._mu.size, x.size)}
        d_mm = ((x - self._mu) / self._sd) @ self._W + self._b
        d_mm = np.asarray(d_mm, float).ravel()[:3]
        d_used = np.clip(d_mm, -clip_mm, clip_mm)                   # 先挡掉病态幅度, 再按方向缩放
        norm = float(np.linalg.norm(d_used))
        scale = (min(norm, float(step_cap_mm)) / norm) if norm > 1e-9 else 0.0
        step = d_used * scale                                       # |step| = min(到目标, 每拍上限)
        out = {
            "ok": True, "source": self.name,
            "delta_to_goal_mm": [round(float(v), 2) for v in d_mm],
            "norm_mm": round(norm, 2),
            "delta_step_m": [round(float(v), 6) for v in (step / 1000.0)] + [0.0],
            "step_cap_mm": float(step_cap_mm),
            "err_expected_mm": self.info_d.get("cv_mae_mm"),
            "cv_r2": self.info_d.get("cv_r2"),
            "head_created": self.info_d.get("created"),
            "caveat": "粗意图 (39mm 级), 不是毫米级位姿; 毫米级由视觉几何 + QP 收口",
        }
        if pose_now_mm is not None and len(pose_now_mm) >= 3:
            out["target_xyz_mm"] = [round(float(pose_now_mm[k] + d_mm[k]), 2) for k in range(3)]
        return out


def load_default() -> L3IntentHead:
    return L3IntentHead()


def selftest() -> dict:
    h = L3IntentHead()
    info = h.info()
    if not h.ready:
        return {"ok": False, "reason": h.reason}
    rng = np.random.RandomState(0)
    zt = rng.randn(h._mu.size // 2).astype(np.float32)
    zg = rng.randn(h._mu.size // 2).astype(np.float32)
    p = h.predict(zt, zg, pose_now_mm=[400.0, -380.0, 540.0])
    return {"ok": bool(p.get("ok")), "info": info, "pred": p}


if __name__ == "__main__":
    import sys
    print(json.dumps(selftest(), ensure_ascii=False, indent=1))
    sys.exit(0)

# -*- coding: utf-8 -*-
"""arch_orch — 🧭 总调度 Orchestrator 节点实现 (L2看清/L3理解/L4预测/11D保命 · 分层仲裁)。

真源算法: src/lerobot/architecture/ (ManifoldEngine11D / Orchestrator / 规划器 / 适配器)
口径 (老倪 2026-12-15 架构升级):
    in1 ← L2  YOLO 目标检测输出        (看清局部)
    in2 ← L3  长程序列规划器/意图       (理解意图)
    in3 ← L4  INTACT 意图解码器输出     (低频预测)
    in4 ← 11D 门控 gate (force_ok/conf_ok/cost_ok/force_n/conf)
    in5 ← 动作调制器 融合后的候选动作 u
    out1 → 安全执行边界 (仲裁后的最终动作增量)

仲裁 (与 Orchestrator.step 同规则, 影子只读, 不下发):
    力否决 → force_safe (force_over_gate)
    置信低 → degrade (low_conf_pause / low_conf_slow)
    有候选 → normal; 都没有 → unknown (no_intent_hold)
最终增量一律经 ManifoldEngine11D.correct() 限幅 (rate_cap 2mm/拍)。
"""
from __future__ import annotations

import json
import os
import time

import numpy as np

from lerobot.architecture.manifold11 import ManifoldEngine11D
from lerobot.architecture.types import ManifoldState

_ENG = ManifoldEngine11D()
_FORCE_GATE = float(_ENG.force_gate)          # 18.0 N
_CONF_OK = 0.8
_CONF_PAUSE = 0.3
_LIVE_TS = {"t": 0.0}
_SS_LIVE = os.environ.get("ZMAX_SS_LIVE") or os.path.expanduser("~/zmax/zmax_data/ss_live")


def _v(ctx, port):
    x = (ctx or {}).get(port)
    if isinstance(x, dict) and "value" in x:
        return x.get("value")
    return x


def _num(x):
    try:
        if isinstance(x, bool):
            return None
        return float(x)
    except Exception:  # noqa: BLE001
        return None


def _walk_nums(x, n=3, out=None):
    out = [] if out is None else out
    if x is None or len(out) >= n:
        return out
    if isinstance(x, dict):
        for k in ("delta", "u", "action", "vec", "xyz", "value"):
            if k in x:
                _walk_nums(x[k], n, out)
                return out
        for v in x.values():
            _walk_nums(v, n, out)
        return out
    if isinstance(x, (list, tuple, np.ndarray)):
        for v in x:
            _walk_nums(v, n, out)
        return out
    v = _num(x)
    if v is not None:
        out.append(v)
    return out


def _gate_fields(gate, l4):
    force_ok = None
    force_n = None
    conf = None
    g = gate if isinstance(gate, dict) else {}
    if isinstance(g.get("gate"), dict):
        g = {**g, **g["gate"]}
    if "force_ok" in g:
        force_ok = bool(g.get("force_ok"))
    for k in ("force_n", "force_mag", "force"):
        v = _num(g.get(k)) if not isinstance(g.get(k), (list, tuple)) else None
        if v is not None:
            force_n = v
            break
    for k in ("conf", "confidence", "conf_ok"):
        v = _num(g.get(k)) if not isinstance(g.get(k), bool) else None
        if v is not None:
            conf = v
            break
    if conf is None and isinstance(l4, dict):
        for k in ("conf", "confidence", "w", "weight"):
            v = _num(l4.get(k))
            if v is not None:
                conf = v
                break
    return force_ok, force_n, conf


def _snapshot_out(d):
    try:
        now = time.time()
        if now - _LIVE_TS["t"] < 0.5:
            return
        _LIVE_TS["t"] = now
        os.makedirs(_SS_LIVE, exist_ok=True)
        p = os.path.join(_SS_LIVE, "arch_orch_live.json")
        tmp = p + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:  # noqa: BLE001
        pass


def node_arch_orch(ctx):
    """🧭 总调度 Orchestrator — 分层仲裁 (影子只读): 力否决/降级/规划; 所有增量经 11D 限幅。"""
    det = _v(ctx, "in1")
    plan_tok = _v(ctx, "in2")
    l4 = _v(ctx, "in3")
    gate = _v(ctx, "in4")
    u = _v(ctx, "in5")

    force_ok, force_n, conf = _gate_fields(gate, l4)

    # 规则 3: 力否决
    if force_ok is False or (force_n is not None and force_n > _FORCE_GATE):
        mode, base_warn = "force_safe", "force_over_gate"
    # 规则 4: 置信低
    elif conf is not None and conf < _CONF_PAUSE:
        mode, base_warn = "degrade", "low_conf_pause"
    elif conf is not None and conf < _CONF_OK:
        mode, base_warn = "degrade", "low_conf_slow"
    # 规则 1: 有候选动作/意图
    elif u is not None or plan_tok is not None:
        mode, base_warn = "normal", "ok"
    # 规则 2: 未知 → 若无 L4 则保持
    elif l4 is not None:
        mode, base_warn = "unknown", "ok"
    else:
        mode, base_warn = "unknown", "no_intent_hold"

    # 候选增量 → 11D 流形引擎限幅 (所有分支都经 correct; 否决/暂停态目标归零 = 不注入)
    vec = _walk_nums(u if u is not None else l4, 3) or [0.0, 0.0, 0.0]
    target = ManifoldState(x=vec[0], y=vec[1], z=vec[2], sigma_t=0.3, sigma_n=6.0)
    if mode == "force_safe" or base_warn == "low_conf_pause":
        target = ManifoldState(0.0, 0.0, 0.0)
    cur = ManifoldState(0.0, 0.0, 0.0)
    fvec = (0.0, 0.0, 0.0)   # 方向未知不乱造力矢量; 力闸结论已由 mode/warning 表达
    cap = None
    if mode == "degrade" and base_warn == "low_conf_slow" and conf is not None:
        cap = max(0.2, _ENG.rate_cap * (conf / _CONF_OK))
    cmd = _ENG.correct(cur, target, fvec, law="natural_gradient", rate_cap_mm=cap)
    warn = base_warn if cmd.warning in ("ok", "") else base_warn + "," + cmd.warning

    out = {
        "ok": True, "node": "arch_orch", "mode": mode, "warning": warn,
        "delta": [round(v, 4) for v in cmd.delta()],
        "is_injected": bool(cmd.is_injected and mode not in ("force_safe",) and base_warn != "low_conf_pause"),
        "energy": None if cmd.energy is None else round(float(cmd.energy), 4),
        "rate_cap_mm": _ENG.rate_cap,
        "inputs": {"l2": det is not None, "l3": plan_tok is not None,
                   "l4": l4 is not None, "gate": gate is not None, "u": u is not None},
        "conf": conf, "force_n": force_n, "force_ok": force_ok,
        "source": "arch_orchestrator", "ts": round(time.time(), 3),
    }
    _snapshot_out(out)
    return out


run = node_arch_orch

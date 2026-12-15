# -*- coding: utf-8 -*-
"""总调度 Orchestrator —— 仲裁谁听谁的 (老倪 2026-12-15 分层架构升级)。

仲裁原则 (写死):
  1) 正常已知机种 / 意图明确 (conf ≥ conf_ok): 低频规划器 + 11D 流形引擎主导; VLA 只做意图/检查。
  2) 未知/异常 (无明确意图或 conf_pause ≤ conf < conf_ok 的降级): L4 INTACT 给候选动作 → 流形引擎投影。
  3) 力超限 (|F| > force_gate 18N): 流形引擎一票否决 → force_safe (只出柔顺退让, 不注入)。
  4) 置信度低 (< conf_pause): 暂停保持 (仍过流形引擎)。中置信度: 降速 (rate_cap 按 conf 比例收缩)。
  5) 任何分支的最终命令都必须经过 ManifoldEngine11D.correct() 的 rate_cap 限幅。

模式: normal / unknown / force_safe / degrade
每步写 trace (最近 keep_trace 条), status() 可读 → 画布/遥测有据可查。
"""
from __future__ import annotations

import math

from .manifold11 import ManifoldEngine11D
from .planner import LowLevelPlanner
from .types import ActionCmd, Intent, ManifoldState, PerceptionResult, Pose

_ACTIONS_WITH_TARGET = ("pick", "place", "flip", "hold")


def _dist(a: Pose, b: Pose) -> float:
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


class Orchestrator:
    def __init__(self, perception=None, vla=None, intact=None, planner=None, manifold=None, *,
                 conf_ok: float = 0.8, conf_pause: float = 0.3, step_tol_mm: float = 1.0,
                 force_hold_ratio: float = 0.5, law: str = "natural_gradient",
                 keep_trace: int = 200):
        self.perception = perception
        self.vla = vla
        self.intact = intact
        self.planner = planner or LowLevelPlanner()
        self.manifold = manifold or ManifoldEngine11D()
        self.conf_ok = float(conf_ok)
        self.conf_pause = float(conf_pause)
        self.step_tol_mm = float(step_tol_mm)
        self.force_hold_ratio = float(force_hold_ratio)
        self.law = str(law)
        self.mode = "normal"
        self._plan = None
        self._wp_i = 0
        self._goal_key = None
        self._keep = int(keep_trace)
        self.trace = []
        self.steps = 0
        self.last_detail = {}

    # ── 内部小工具 ──
    @staticmethod
    def _st(p: Pose, **kw) -> ManifoldState:
        return ManifoldState(x=float(p.x), y=float(p.y), z=float(p.z), **kw)

    def _record(self, cmd: ActionCmd, detail: dict) -> ActionCmd:
        self.steps += 1
        self.last_detail = dict(detail or {})
        self.trace.append({"step": self.steps, "mode": self.mode, "cmd": cmd.to_dict(),
                           "detail": self.last_detail})
        if len(self.trace) > self._keep:
            self.trace = self.trace[-self._keep:]
        return cmd

    def _reset_plan(self):
        self._plan = None
        self._wp_i = 0
        self._goal_key = None

    def _follow_plan(self, cp: Pose, goal: Pose, cur: ManifoldState, F, *,
                     rate_cap_mm=None, warning_extra: str = "") -> ActionCmd:
        key = (round(goal.x, 2), round(goal.y, 2), round(goal.z, 2))
        if self._plan is None or self._goal_key != key:
            self._plan = self.planner.plan(cp, goal)
            self._wp_i = 0
            self._goal_key = key
        wp = self._plan[min(self._wp_i, len(self._plan) - 1)]
        while _dist(cp, wp) <= self.step_tol_mm and self._wp_i < len(self._plan) - 1:
            self._wp_i += 1
            wp = self._plan[self._wp_i]
        tgt = self._st(wp, sigma_t=0.3, sigma_n=6.0)
        cmd = self.manifold.correct(cur, tgt, F, law=self.law, rate_cap_mm=rate_cap_mm)
        if warning_extra:
            cmd.warning = (warning_extra if cmd.warning in ("ok", "") else
                           cmd.warning + "," + warning_extra)
        cmd.mode = self.mode
        cmd.source = "manifold"
        cmd.note = "waypoint %d/%d" % (self._wp_i + 1, len(self._plan))
        return cmd

    # ── 主入口 ──
    def step(self, rgb=None, depth=None, language: str = "",
             current_pose: Pose | None = None, force_xyz=(0.0, 0.0, 0.0)) -> ActionCmd:
        cp = current_pose or Pose()
        F = [float(x) for x in list(force_xyz)[:3]] + [0.0] * (3 - len(list(force_xyz)[:3]))
        fmag = math.sqrt(F[0] ** 2 + F[1] ** 2 + F[2] ** 2)
        cur = self._st(cp)
        detail = {"force_n": round(fmag, 3), "mode_in": self.mode}

        # 规则 3: 力超限/碰撞风险 → 流形引擎一票否决 (force_safe)
        if fmag > self.manifold.force_gate:
            self.mode = "force_safe"
            cmd = self.manifold.correct(cur, cur, F, law=self.law)
            cmd.mode = self.mode
            cmd.note = "force veto |F|=%.1fN > %.1fN" % (fmag, self.manifold.force_gate)
            detail["veto"] = "force_over_gate"
            return self._record(cmd, detail)

        if self.mode == "force_safe":
            if fmag > self.manifold.force_gate * self.force_hold_ratio:
                cmd = self.manifold.correct(cur, cur, F, law=self.law)
                cmd.mode = self.mode
                cmd.note = "force_safe hold |F|=%.1fN" % fmag
                detail["veto"] = "force_safe_hold"
                return self._record(cmd, detail)
            # 力回落 → 解除, 重新规划
            self.mode = "normal"
            self._reset_plan()
            detail["force_safe_released"] = True

        # L2 感知 (看清局部)
        perceptions: list[PerceptionResult] = []
        if self.perception is not None:
            try:
                perceptions = list(self.perception.infer(rgb, depth) or [])
            except Exception as e:  # noqa: BLE001
                detail["l2_err"] = "%s: %s" % (type(e).__name__, e)
        detail["n_perceptions"] = len(perceptions)

        # L3 意图 (理解意图)
        intent: Intent | None = None
        if self.vla is not None:
            try:
                intent = self.vla.infer_intent(rgb, language, perceptions, current_pose=cp)
            except Exception as e:  # noqa: BLE001
                detail["l3_err"] = "%s: %s" % (type(e).__name__, e)
        conf = float(getattr(intent, "confidence", 0.0) or 0.0) if intent is not None else 0.0
        detail["intent"] = None if intent is None else {
            "action_type": intent.action_type, "confidence": conf,
            "target": None if intent.target_pose is None else intent.target_pose.to_dict(),
            "note": intent.note}

        # 规则 4a: 置信度极低 → 暂停保持 (仍过流形引擎)
        if intent is not None and 0.0 < conf < self.conf_pause:
            self.mode = "degrade"
            cmd = self.manifold.correct(cur, cur, F, law=self.law)
            cmd.warning = "low_conf_pause" if cmd.warning in ("ok", "") else cmd.warning + ",low_conf_pause"
            cmd.mode = self.mode
            cmd.note = "conf %.2f < %.2f → 暂停请求人工" % (conf, self.conf_pause)
            return self._record(cmd, detail)

        has_target = (intent is not None and intent.target_pose is not None
                      and intent.action_type in _ACTIONS_WITH_TARGET)

        # 规则 1: 正常已知机种 → 低频规划器 + 流形引擎 (VLA 只做检查)
        if has_target and conf >= self.conf_ok:
            self.mode = "normal"
            cmd = self._follow_plan(cp, intent.target_pose, cur, F)
            detail["waypoint"] = self._wp_i
            detail["plan_len"] = len(self._plan or [])
            return self._record(cmd, detail)

        # 规则 4b: 中置信度 (conf_pause ≤ conf < conf_ok) → 降速照规划走
        if has_target:
            self.mode = "degrade"
            cap = max(0.2, self.manifold.rate_cap * (conf / max(1e-6, self.conf_ok)))
            cmd = self._follow_plan(cp, intent.target_pose, cur, F,
                                    rate_cap_mm=cap, warning_extra="low_conf_slow")
            cmd.note += " · conf %.2f → rate_cap %.2f" % (conf, cap)
            detail["rate_cap"] = cap
            return self._record(cmd, detail)

        # 规则 2: 未知/异常 → L4 INTACT 给候选动作, 流形引擎安全投影
        self.mode = "unknown"
        self._reset_plan()
        acts = None
        if self.intact is not None:
            try:
                acts = self.intact.propose_actions(
                    {"rgb": rgb, "perceptions": perceptions, "language": language,
                     "stage": (intent.action_type if intent is not None and intent.action_type != "unknown" else ""),
                     "skill_ctx": None, "decode": False},
                    horizon=5)
            except Exception as e:  # noqa: BLE001
                detail["l4_err"] = "%s: %s" % (type(e).__name__, e)
            detail["l4_note"] = getattr(self.intact, "last_note", "")
        if acts is not None and len(acts) > 0:
            try:
                a0 = list(acts[0]) if not hasattr(acts, "shape") else [float(v) for v in acts[0]]
            except Exception:  # noqa: BLE001
                a0 = []
            if len(a0) >= 3:
                tgt = ManifoldState(x=cp.x + float(a0[0]), y=cp.y + float(a0[1]),
                                    z=cp.z + float(a0[2]), sigma_t=0.5, sigma_n=8.0, confidence=conf)
                cmd = self.manifold.correct(cur, tgt, F, law=self.law)
                cmd.mode = self.mode
                cmd.note = "L4 proposal a0=%s" % ([round(float(v), 3) for v in a0[:3]],)
                detail["l4_action"] = [float(v) for v in a0[:3]]
                return self._record(cmd, detail)

        # 无可用意图 → 安全保持 (仍过流形引擎)
        cmd = self.manifold.correct(cur, cur, F, law=self.law)
        cmd.warning = "no_intent_hold" if cmd.warning in ("ok", "") else cmd.warning + ",no_intent_hold"
        cmd.mode = self.mode
        cmd.note = "无可用 L3/L4 意图 → 原地保持"
        return self._record(cmd, detail)

    # ── 可观测性 ──
    def status(self) -> dict:
        return {"mode": self.mode, "steps": self.steps,
                "plan_len": None if self._plan is None else len(self._plan),
                "waypoint": self._wp_i,
                "last": self.trace[-1] if self.trace else None,
                "trace_n": len(self.trace)}

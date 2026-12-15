# -*- coding: utf-8 -*-
"""L4 世界模型适配器 (低频预测 / 目标动作反推) —— 包现有 INTACT 意图服务真源。

真源: src/lerobot/policies/intact/service.py::get_service(root).run_once(...)
    · 返回 IntentReport: u_ff (4 维动作先验), l4_cond (L4→L3 条件), evidence_path 等
    · 零搜索 Direct 口径: 一次前向出动作块, 不做轨迹搜索
    · 本适配器只取 u_ff 作为候选动作块 (horizon 维复制), 不做任何数值造造:
      u_ff 为 None ⇒ 返回 None 并写 last_note。
显存/加载: 首次 run_once 才会加载权重; 本类不在构造时加载。
"""
from __future__ import annotations

import os

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


class L4Intact:
    def __init__(self, root: str | None = None):
        self.root = root or REPO
        self._svc = None
        self.last_note = ""

    def _service(self):
        if self._svc is None:
            import sys  # noqa: PLC0415
            src = os.path.join(self.root, "src")
            if src not in sys.path:
                sys.path.insert(0, src)
            from lerobot.policies.intact.service import get_service  # noqa: PLC0415
            self._svc = get_service(self.root)
        return self._svc

    def available(self) -> tuple:
        try:
            self._service()
            return True, ""
        except Exception as e:  # noqa: BLE001
            self.last_note = "%s: %s" % (type(e).__name__, e)
            return False, self.last_note

    def ready(self) -> tuple:
        """真加载权重/建 worker (可能耗时数秒) → (ok, why)。"""
        try:
            ok, why = self._service().ensure_ready()
            return bool(ok), str(why or "")
        except Exception as e:  # noqa: BLE001
            return False, "%s: %s" % (type(e).__name__, e)

    def propose_actions(self, info: dict, horizon: int = 5):
        """info: {obs_frame: dict|None, skill_ctx: 24维|None, stage: str, decode: bool}
        → np.ndarray (horizon, 3) 或 None (无 u_ff 时 last_note 写明原因)。"""
        info = info or {}
        try:
            rep = self._service().run_once(
                stage=str(info.get("stage") or ""),
                decode=bool(info.get("decode", False)),
                write_evidence=bool(info.get("write_evidence", False)),
                obs_frame=info.get("obs_frame"),
                skill_ctx=info.get("skill_ctx"),
            )
        except Exception as e:  # noqa: BLE001
            self.last_note = "run_once 失败: %s: %s" % (type(e).__name__, e)
            return None
        u = getattr(rep, "u_ff", None)
        if u is None:
            self.last_note = "u_ff=None (trained=%s policy=%s source=%s)" % (
                getattr(rep, "trained", None), getattr(rep, "policy", ""), getattr(rep, "source", ""))
            return None
        a = np.asarray(u, dtype=float).ravel()
        if a.size < 3:
            self.last_note = "u_ff 维度不足: %s" % (a.shape,)
            return None
        self.last_note = "u_ff 来自 INTACT (policy=%s trained=%s)" % (
            getattr(rep, "policy", ""), getattr(rep, "trained", None))
        return np.tile(a[:3], (int(max(1, horizon)), 1))

    def predict_target(self, current_latent, goal_latent):
        """INTACT 服务无公开 inverse-actor 接口 —— 如实返回 None, 用 propose_actions (Direct)。"""
        self.last_note = "INTACT 无公开 inverse-actor 接口; 用 propose_actions (Direct 零搜索) 或解码器 l4_cond"
        return None

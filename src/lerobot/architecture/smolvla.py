# -*- coding: utf-8 -*-
"""L3 语义/策略适配器 (理解意图 · 执行检查) —— 包现有 SmolVLA 常驻模型服务 (unix socket)。

真源: tools/smolvla_model_service.py
    GET  /status   → 加载态/ckpt/参数/延迟
    POST /infer    {"tensors": {"image": [3,H,W] float 0..1, "state": [39]}} → {"action": [...4]}
假调用: 服务没起/未加载 → 返回 confidence=0 的 Intent 并写 note, 不编造动作。
"""
from __future__ import annotations

import http.client
import json
import os
import socket

import numpy as np

from .types import Intent, Pose

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEF_SOCK = os.path.join(REPO, "zmax_data", "run", "smolvla_model.sock")

_KW = (("pick", "pick"), ("抓", "pick"), ("grasp", "pick"),
       ("place", "place"), ("放", "place"),
       ("flip", "flip"), ("翻", "flip"),
       ("hold", "hold"), ("停", "hold"), ("保持", "hold"))


def _action_type_of(language: str) -> str:
    s = (language or "").lower()
    for k, v in _KW:
        if k in s:
            return v
    return "unknown"


class L3SmolVLA:
    def __init__(self, sock: str | None = None, timeout: float = 30.0,
                 image_size=(64, 64), state_dim: int = 39):
        self.sock = sock or os.environ.get("ZMAX_MODEL_SVC_SOCK") or DEF_SOCK
        self.timeout = float(timeout)
        self.image_size = tuple(int(x) for x in image_size)
        self.state_dim = int(state_dim)
        self.last_error = ""

    # ── unix-socket HTTP ──
    def _req(self, method: str, path: str, body: dict | None = None) -> dict:
        if not os.path.exists(self.sock):
            raise RuntimeError("smolvla 服务 socket 不存在: %s" % self.sock)
        c = http.client.HTTPConnection("localhost", timeout=self.timeout)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self.sock)
        c.sock = s
        try:
            data = None if body is None else json.dumps(body).encode("utf-8")
            hdrs = {"Content-Type": "application/json"} if data is not None else {}
            c.request(method, path, body=data, headers=hdrs)
            r = c.getresponse()
            raw = r.read()
            out = json.loads(raw.decode("utf-8") or "{}")
            return out
        finally:
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass

    def status(self) -> dict:
        try:
            return self._req("GET", "/status")
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)}

    def available(self) -> tuple:
        st = self.status()
        if st.get("ok") and st.get("loaded"):
            return True, ""
        return False, str(st.get("reason") or "未加载")

    # ── 图像预处理: RGB uint8 → [3,H,W] float 0..1 (服务按 config.resize 缩到 64x64) ──
    def _image_tensor(self, rgb) -> list:
        from PIL import Image  # noqa: PLC0415
        a = np.asarray(rgb)
        if a.dtype != np.uint8:
            a = np.clip(a * 255.0, 0, 255).astype("uint8")
        if a.ndim == 2:
            a = np.stack([a, a, a], axis=-1)
        im = Image.fromarray(a[:, :, :3]).resize(self.image_size, resample=getattr(Image, "Resampling", Image).BOX)
        x = np.asarray(im, dtype="float32").transpose(2, 0, 1) / 255.0   # [3,64,64]
        return x.tolist()

    def infer_intent(self, rgb, language: str, perceptions=None,
                     current_pose: Pose | None = None) -> Intent:
        at = _action_type_of(language)
        if rgb is None:
            return Intent(action_type="unknown", confidence=0.0, note="无图像帧")
        try:
            body = {"tensors": {"image": self._image_tensor(rgb),
                                "state": [0.0] * self.state_dim}}
            r = self._req("POST", "/infer", body)
        except Exception as e:  # noqa: BLE001
            self.last_error = "%s: %s" % (type(e).__name__, e)
            return Intent(action_type="unknown", confidence=0.0, note="L3 调用失败: " + self.last_error)
        if not r.get("ok"):
            self.last_error = str(r.get("reason") or "infer not ok")
            return Intent(action_type="unknown", confidence=0.0, note="L3 推理失败: " + self.last_error)
        act = [float(v) for v in (r.get("action") or [])]
        target = None
        if current_pose is not None and len(act) >= 3:
            # 策略输出为动作增量 (口径 = 训练集数据归一化口径, 服务未反归一化: unnorm_out=false)
            # ⇒ 只按数值原样加到当前位置并显式标注口径, 不冒充已标定 mm
            target = Pose(x=current_pose.x + act[0], y=current_pose.y + act[1],
                          z=current_pose.z + act[2])
        return Intent(
            action_type=("unknown" if at == "unknown" and not act else (at if at != "unknown" else "pick")),
            target_pose=target, confidence=0.85, source_obj=None, need_flip=(at == "flip"),
            note="smolvla /infer 真调用 ms=%s queue_before=%s" % (r.get("ms"), r.get("queue_before")),
            extra={"raw_action": act, "shape": r.get("shape"), "ms": r.get("ms"),
                   "chunk_recomputed": r.get("chunk_recomputed"), "action_units": "策略输出口径(未反归一化)"},
        )

    def check_execution(self, before_rgb, after_rgb, checker=None) -> bool:
        """执行检查: 传 checker(before,after)->bool 就用它; 否则如实返回 False + 原因。"""
        if callable(checker):
            return bool(checker(before_rgb, after_rgb))
        self.last_error = "无 check 判据 (smolvla 服务无 check 接口)"
        return False

# -*- coding: utf-8 -*-
"""INTACT 实时推理的同构框架适配层.

目标: 保留原项目 external/INTACT-JEPA 的框架层次, 同时满足 Z-MAX 的实时推理需求.

原项目离线评测链路:
    eval.py
      -> swm.World / dataset (观测/目标/动作历史的来源)
      -> WorldModelPolicy (把环境观测整理成 info_dict)
      -> DirectSolver.solve(info_dict)
      -> JEPA.get_action(info_dict, horizon=...)
      -> JEPA.encode / JEPA.predict / action head

Z-MAX 实时链路:
    /space/tray/scene / 状态空间 / VSCode debug
      -> 实时输入 (npz 或页面 scene_input)
      -> LiveObservationAdapter   (只替换 World/dataset 这一层)
      -> DirectSolver.solve(info_dict)   (原项目求解器, 不重写)
      -> JEPA.get_action(info_dict, horizon=...)
      -> JEPA.encode / JEPA.predict / action head

额外能力:
  - LatentSpy: 只读截获 get_action 内部已算出的 encode/predict 结果
    (z_t / z_goal / delta / z_pred), 不重新前向、不改变模型行为.
  - LiveDirectPolicy: 对 DirectSolver 的薄封装, 管理每个 horizon 的 solver 配置,
    并把原项目 timing/diagnostics 原样带回.
  - 对没有 intent_actor 的 paper_runtime 权重提供显式 fallback, 不假装走 DirectSolver.

诚实原则:
  - 没有真实输入/模型未就绪时由上层报错, 这里不造数据.
  - DirectSolver 不可用时会在 describe() 里写明 fallback_reason.
"""
from __future__ import annotations

import inspect
import os
import sys
import time
from types import SimpleNamespace
from typing import Any, Callable, Mapping

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_REPO = os.environ.get("INTACT_REPO") or os.path.join(ROOT, "external", "INTACT-JEPA")


class LiveObservationAdapter:
    """实时输入适配器: 替代原项目 eval.py 里的 dataset/World/WorldModelPolicy 输入层.

    输入 npz 的键和形状与原训练/原评测口径一致:
      pixels   [B,T,C,H,W] float32
      goal     [B,T,C,H,W] float32 (通常 T=1)
      action   [B,T,D]     float32 (reset 时为 raw zero)
      skill_ctx[B,T,K]     float32 (可选, skill_dim>0 的 ckpt 必填)
    只做张量化、设备搬运和图像预处理; 不改变模型算法.
    """

    def __init__(
        self,
        device: str = "cuda",
        prep_images: Callable[[dict, Callable[..., Any]], str] | None = None,
        log: Callable[..., Any] | None = None,
    ) -> None:
        self.device = str(device)
        self.prep_images = prep_images
        self.log = log or (lambda *a, **k: None)

    def from_arrays(self, arrays: Mapping[str, Any]) -> tuple[dict, str]:
        """把 numpy 数组字典整理成模型 device 上的 info_dict."""
        import numpy as np
        import torch

        info: dict = {}
        for k, v in arrays.items():
            if isinstance(v, torch.Tensor):
                info[k] = v.to(self.device)
            elif isinstance(v, np.ndarray):
                if v.dtype == object:
                    continue
                info[k] = torch.from_numpy(v).to(self.device)
            else:
                info[k] = v
        prep = ""
        if self.prep_images is not None:
            prep = self.prep_images(info, self.log)
        return info, prep

    def from_npz(self, path: str) -> tuple[dict, str]:
        """读取真实 npz 张量袋 -> info_dict."""
        import numpy as np

        d = np.load(path, allow_pickle=True)
        arrays = {k: d[k] for k in d.files if d[k].dtype != object}
        return self.from_arrays(arrays)


class LiveDirectPolicy:
    """原项目 DirectSolver 的实时薄封装.

    求解器本体是 external/INTACT-JEPA/direct_solver.py 的 DirectSolver,
    这里只负责:
      1) 按 horizon 构造/配置原 solver (CEMSolver.configure 的轻量配置);
      2) 调 solver.solve(info_dict);
      3) 返回原 solver 的 actions/timing/diagnostics.

    对 paper_runtime (没有 intent_actor) 的权重, 原 DirectSolver 会拒绝,
    此时显式 fallback 到原 JEPA.get_action 并在 describe() 中标注原因.
    """

    def __init__(self, model, device: str = "cuda", seed: int = 0) -> None:
        self.model = model
        self.device = str(device)
        self.seed = int(seed)
        self._solvers: dict[int, Any] = {}
        self._solver_cls = None
        self._solver_err: str | None = None
        self._fallback_reason: str | None = None
        self._load_solver_cls()
        self._detect_mode()

    def _load_solver_cls(self) -> None:
        repo = os.environ.get("INTACT_REPO") or DEFAULT_REPO
        if repo and repo not in sys.path:
            sys.path.insert(0, repo)
        try:
            from direct_solver import DirectSolver  # noqa: PLC0415

            self._solver_cls = DirectSolver
        except Exception as e:  # noqa: BLE001
            self._solver_cls = None
            self._solver_err = f"{type(e).__name__}: {e}"

    def _detect_mode(self) -> None:
        if self._solver_cls is None:
            self._fallback_reason = f"DirectSolver import 失败: {self._solver_err}"
            return
        fn = getattr(self.model, "has_intent_actor", None)
        if not callable(fn):
            self._fallback_reason = (
                "当前权重没有 intent_actor (通常是 paper_runtime 的 inverse_actor 家族), "
                "原 DirectSolver 要求 trained intent actor"
            )
            return
        try:
            if not bool(fn()):
                self._fallback_reason = "模型 has_intent_actor()=False"
        except Exception as e:  # noqa: BLE001
            self._fallback_reason = f"has_intent_actor() 异常: {type(e).__name__}: {e}"

    @property
    def mode(self) -> str:
        return "direct_solver" if self._fallback_reason is None else "jepa_get_action_fallback"

    def _solver_for(self, horizon: int):
        key = int(horizon)
        if key in self._solvers:
            return self._solvers[key]
        if self._solver_cls is None:
            raise RuntimeError(f"DirectSolver 不可用: {self._solver_err}")
        import gymnasium as gym
        import numpy as np

        solver = self._solver_cls(
            model=self.model,
            batch_size=1,
            num_samples=1,
            n_steps=1,
            topk=1,
            device=self.device,
            seed=self.seed,
        )
        try:
            adim = int(self.model.get_action_dim(None) or 1)
        except Exception:  # noqa: BLE001
            adim = 1
        action_space = gym.spaces.Box(
            low=-np.inf, high=np.inf, shape=(1, max(1, adim)), dtype=np.float32
        )
        solver.configure(
            action_space=action_space,
            n_envs=1,
            config=SimpleNamespace(horizon=key, action_block=1),
        )
        self._solvers[key] = solver
        return solver

    def solve(self, info: dict, horizon: int = 8) -> dict:
        horizon = int(horizon)
        if self.mode == "direct_solver":
            solver = self._solver_for(horizon)
            result = solver.solve(info)
            actions = result["actions"]
            if not hasattr(actions, "detach"):
                import torch

                actions = torch.as_tensor(actions)
            timing = dict(result.get("timing") or {})
            timing["solver_class"] = "direct_solver.DirectSolver"
            timing["solver_module"] = getattr(self._solver_cls, "__module__", "")
            timing["framework_mode"] = self.mode
            timing["horizon"] = float(horizon)
            return {
                "actions": actions.detach().cpu(),
                "timing": timing,
                "framework_mode": self.mode,
                "solver": solver,
                "raw": result,
            }
        # 显式的 paper_runtime 兼容路径: 仍然调用原 JEPA.get_action, 不伪装成 DirectSolver.
        import torch

        t0 = time.perf_counter()
        with torch.inference_mode():
            actions = self.model.get_action(info, horizon=horizon)
        elapsed = time.perf_counter() - t0
        diag = {
            k: float(v)
            for k, v in (getattr(self.model, "last_direct_diagnostics", {}) or {}).items()
            if isinstance(v, (int, float))
        }
        timing = {
            "solve_time": elapsed,
            "get_cost_calls": 0.0,
            "candidate_sequences": 0.0,
            "solver_class": "JEPA.get_action (DirectSolver unavailable)",
            "framework_mode": self.mode,
            "horizon": float(horizon),
            **diag,
        }
        return {
            "actions": actions.detach().cpu(),
            "timing": timing,
            "framework_mode": self.mode,
            "solver": None,
            "fallback_reason": self._fallback_reason,
        }

    def timing_summary(self) -> dict:
        out: dict = {}
        for h, s in sorted(self._solvers.items()):
            try:
                out[str(h)] = s.timing_summary()
            except Exception:  # noqa: BLE001
                out[str(h)] = {}
        return out

    def describe(self) -> dict:
        cls = self._solver_cls
        solver_file = None
        try:
            if cls is not None:
                solver_file = inspect.getsourcefile(cls)
        except Exception:  # noqa: BLE001
            solver_file = None
        return {
            "framework": "INTACT-JEPA",
            "mode": self.mode,
            "source_pipeline": (
                "eval.py -> load_pretrained -> DirectSolver.solve -> "
                "JEPA.get_action -> JEPA.encode/predict"
            ),
            "live_pipeline": (
                "LiveObservationAdapter.from_npz -> DirectSolver.solve -> "
                "JEPA.get_action -> JEPA.encode/predict"
            ),
            "layers": [
                "LiveObservationAdapter",
                "DirectSolver",
                "JEPA.get_action",
                "JEPA.encode",
                "JEPA.predict",
            ],
            "solver_class": (f"{getattr(cls, '__module__', '')}.{getattr(cls, '__name__', '')}"
                             if cls is not None else None),
            "solver_file": solver_file,
            "evaluation_mode": getattr(cls, "evaluation_mode", None) if cls is not None else None,
            "configured": self.mode == "direct_solver",
            "fallback_reason": self._fallback_reason,
            "configured_horizons": sorted(self._solvers.keys()),
            "timing": self.timing_summary(),
        }


class LatentSpy:
    """只读截获 get_action 内部 encode/predict 的结果 (同源, 不额外前向).

    用法:
        with LatentSpy(model) as spy:
            result = policy.solve(info, horizon)
        lat = spy.extract(info, actions_np)

    __enter__ 时保存原 encode/predict 并在实例上安装包装方法;
    包装方法把结果原样返回, 只把 detach 后的张量追加到列表;
    __exit__ 时移除实例属性, 恢复类方法可见性.
    """

    def __init__(self, model) -> None:
        self.model = model
        self.encode_outputs: list = []
        self.predict_outputs: list = []
        self._orig_encode = None
        self._orig_predict = None
        self._installed = False

    def __enter__(self):
        import torch

        self._orig_encode = self.model.encode
        self._orig_predict = getattr(self.model, "predict", None)
        rec = self.encode_outputs
        rec_pred = self.predict_outputs

        def _spy(inf):
            out = self._orig_encode(inf)
            e = out.get("emb") if isinstance(out, dict) else None
            if torch.is_tensor(e):
                rec.append(e.detach())
            return out

        def _spy_predict(embedding, action_embedding):
            out = self._orig_predict(embedding, action_embedding)
            if torch.is_tensor(out):
                rec_pred.append(out.detach())
            return out

        try:
            self.model.encode = _spy
            if self._orig_predict is not None:
                self.model.predict = _spy_predict
            self._installed = True
        except Exception:
            self._cleanup()
            raise
        return self

    def _cleanup(self) -> None:
        if not self._installed:
            return
        mod_dict = getattr(self.model, "__dict__", {}) or {}
        for name in ("encode", "predict"):
            try:
                # 仅移除本次安装的实例属性; 原类方法重新可见
                if name in mod_dict:
                    delattr(self.model, name)
            except Exception:  # noqa: BLE001
                pass
        self._installed = False

    def __exit__(self, exc_type, exc, tb):
        self._cleanup()
        return False

    def extract(self, info: dict, actions_np, log: Callable[..., Any] | None = None) -> dict:
        """从截获结果导出 z_t/z_goal/delta/z_pred; 失败只记录不影响动作."""
        import numpy as np
        import torch

        log = log or (lambda *a, **k: None)
        lat: dict = {}
        try:
            if len(self.encode_outputs) >= 1:
                lat["z_t"] = self.encode_outputs[0][:, -1].float().cpu().numpy()
            if len(self.encode_outputs) >= 2:
                lat["z_goal"] = self.encode_outputs[1][:, -1].float().cpu().numpy()
            if "z_t" in lat and "z_goal" in lat:
                lat["delta"] = lat["z_goal"] - lat["z_t"]
            if len(self.predict_outputs) >= 1:
                _p0 = self.predict_outputs[0]
                lat["z_pred"] = (_p0[:, -1] if _p0.ndim == 3 else _p0).float().cpu().numpy()
            if len(self.predict_outputs) >= 2:
                _pn = self.predict_outputs[-1]
                lat["z_pred_last"] = (_pn[:, -1] if _pn.ndim == 3 else _pn).float().cpu().numpy()
            # direct 零搜索通常不调用 predictor (只有 prefix_actions 分支才调用),
            # 这里用模型自己的 predict() 显式推演计划动作, 逐位复刻 rollout_one_step.
            if "z_pred" not in lat and len(self.encode_outputs) >= 1:
                _emb = self.encode_outputs[0]
                _H = int(actions_np.shape[1]) if np.asarray(actions_np).ndim == 3 else 1
                _hs = int(getattr(self.model.predictor, "pos_embedding").size(1))
                _hs = max(1, min(_hs, int(_emb.size(1))))
                _a_hist = info.get("action")
                if _a_hist is None:
                    _a_hist = torch.zeros(
                        (1, _hs, int(np.asarray(actions_np).shape[-1])),
                        device=_emb.device,
                        dtype=_emb.dtype,
                    )
                _act_ctx = _a_hist[:, -_hs:].clone()
                _emb_ctx = _emb[:, -_hs:].clone()
                _seq = []
                _acts_t = torch.from_numpy(np.asarray(actions_np)).to(_emb.device, _emb.dtype)
                with torch.inference_mode():
                    for _i in range(_H):
                        _act_ctx[:, -1] = _acts_t[:, _i]
                        _nx = self.model.predict(
                            _emb_ctx, self.model.action_encoder(_act_ctx)
                        )[:, -1:]
                        _seq.append(_nx.detach())
                        _emb_ctx = torch.cat([_emb_ctx, _nx], dim=1)[:, -_hs:]
                lat["z_pred"] = _seq[0][:, -1].float().cpu().numpy()
                lat["z_pred_last"] = _seq[-1][:, -1].float().cpu().numpy()
                if len(_seq) > 1:
                    lat["z_pred_seq"] = torch.cat(_seq, dim=1)[0].float().cpu().numpy()
        except Exception as e:  # noqa: BLE001
            log("⚠️ 潜空间导出失败 (动作不受影响):", type(e).__name__, e)
            lat = {}
        return lat

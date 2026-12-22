#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""🧠 INTACT 常驻 worker (在 INTACT-JEPA 自己的 venv 里跑) — 节点的"外部世界"桥。

为什么要 worker: INTACT 依赖 stable_worldmodel/stable_pretraining/hydra 等, 与 GUI 工程的
venv 不兼容 → 用**子进程 + 行式 JSON 协议**封装, 节点侧只认协议, 不认实现。

协议 (stdin/stdout 每行一个 JSON):
  → {"cmd":"hello"}
  ← {"ok":true,"trained":bool,"dims":{...},"repo":...,"ckpt":...,"reason":...}
  → {"cmd":"act","in":"/tmp/x_in.npz","out":"/tmp/x_out.npz","horizon":8}
  ← {"ok":true,"out":"/tmp/x_out.npz","diagnostics":{...}}       # actions 写 npz(key=actions)
  → {"cmd":"reset"} / {"cmd":"bye"}

诚实原则: 依赖/权重缺失时**必须**回 ok=false + reason, 绝不返回假动作。

用法 (调试):
  /home/ubuntu/zmax/external/INTACT-JEPA/.venv/bin/python tools/intact_worker.py --repo /home/ubuntu/zmax/external/INTACT-JEPA
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback


def log(*a):
    print("[intact-worker]", *a, file=sys.stderr, flush=True)


_PROTO = None

# 🎯 图像预处理常量 —— 必须与 train.py 的 `get_img_preprocessor` (ToImage=ImageNet) 一致。
#   (2026-09-14: 运行时曾漏做这一步, 直接喂 0~255 原始像素 → 编码器退化, 详见 _prep_images)
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)
_IMG_KEYS = ("pixels", "goal", "waypoint")


def say(obj: dict) -> None:
    """把 JSON 写到私有协议口 (stdout 副本), 不与其他库的输出混流。"""
    import json as _j
    ( _PROTO or sys.stdout ).write(_j.dumps(obj) + "\n")
    ( _PROTO or sys.stdout ).flush()


def _prep_images(info: dict, log) -> str:
    """🎯 图像预处理与**训练侧逐位同口径** (2026-09-14 实锤修复)。

    训练侧 (train.py build_dataset): HDF5Dataset 出 **uint8** 像素 → `ToImage(scale=True)`
    = /255 → ImageNet 归一化 → 模型实际吃到的输入范围实测 [-2.118, 2.429] (mean 0.280)。
    而运行时各路径 (判闸回放 / 引擎 L4 直驱 / direct_rollout) 把 h5 里 **float32 的 0~255 原始像素**
    直接喂进来 → 尺度差 ~100 倍 + 巨大正向偏移 → ViT 编码器退化 → 动作头输出恒定且带偏移
    (实测: 预测 std/教师 std ≈ 0.08, MAE 打不过常数基线, 且与训练轮数无关)。
    这也是"判闸永远 ❌ / 直驱远差于解析链"的根因 —— 桥是唯一入口, 修这里所有运行时同时生效。
    """
    import torch

    def _stats_like(v):
        shape = (1,) * (v.ndim - 3) + (3, 1, 1)
        m = torch.tensor(IMAGENET_MEAN, device=v.device, dtype=torch.float32).view(shape)
        s = torch.tensor(IMAGENET_STD, device=v.device, dtype=torch.float32).view(shape)
        return m, s

    acts = []
    for k in _IMG_KEYS:
        v = info.get(k)
        if not torch.is_tensor(v) or v.ndim < 3 or v.shape[-3] != 3:
            continue
        # Intel XPU level_zero 对 min/max 归约有 UNSUPPORTED_FEATURE；统计与归一化放到 CPU 再做，结果搬回原设备
        v_cpu = v.detach().to("cpu").to(torch.float32)
        mn, mx = float(v_cpu.min()), float(v_cpu.max())
        m, s = _stats_like(v_cpu)
        if mx > 2.0:                       # 0~255 量级 (h5/引擎原生帧)
            v_cpu = (v_cpu / 255.0 - m) / s
            acts.append(f"{k}:0-255→/255+ImageNet")
        elif mn >= -0.01 and mx <= 1.01:   # 已 /255 但没做 ImageNet (如 skill 自检脚本)
            v_cpu = (v_cpu - m) / s
            acts.append(f"{k}:0-1→+ImageNet")
        else:                              # 已是归一化量级 → 原样 (防重复归一化)
            acts.append(f"{k}:已归一化(原样)")
        info[k] = v_cpu.to(v.device) if str(v.device) != "cpu" else v_cpu
    return ", ".join(acts)


class Runtime:
    """封装 INTACT 模型加载与推理 (官方代码路径, 不重写算法)。"""

    def __init__(self, repo: str, ckpt: str | None, task: str, hf_repo: str, hf_rev: str,
                 device: str = "cuda", policy: str = "direct", policy_name: str | None = None,
                 runtime_kind: str | None = None):
        self.repo = os.path.abspath(repo)
        self.ckpt = ckpt
        self.task = task
        self.hf_repo, self.hf_rev = hf_repo, hf_rev
        self.device = device
        self.policy = policy
        # 论文 revision 的规范训练 seed (manifest: 0 / 42 / 3072); 资产包名含 seed
        self.hf_rev_seed = int(os.environ.get("INTACT_SEED", "3072"))
        # 官方 load_pretrained 用的 policy 名 = 缓存 checkpoints/ 下的权重目录名
        self.policy_name = policy_name or os.environ.get(
            "INTACT_POLICY", f"recovery_delta_full_{task}_s{self.hf_rev_seed}")
        # 运行时选择: paper = 官方 paper_runtime (论文权重专用, 参数字布局不同);
        # root = 根运行时 (本仓库自己训练的 checkpoint)。论文 revision 默认 paper。
        self.runtime_kind = runtime_kind or os.environ.get(
            "INTACT_RUNTIME", "paper" if str(hf_rev).startswith("paper-") else "root")
        self.model = None
        self.solver = None
        self.live_policy = None
        self.observation_adapter = None
        self.framework: dict = {}
        self.trained = False
        self.reason = None
        self.dims: dict = {}

    # ── 加载 (官方路径: hydra instantiate + load_state_dict(strict=True) / load_pretrained) ──
    def load(self) -> None:
        sys.path.insert(0, self.repo)
        if self.runtime_kind == "paper":
            # 论文运行时优先 (其 jepa/module 里才有 InverseTransitionActor, 根运行时参数布局不同)
            pr = os.path.join(self.repo, "paper_runtime")
            sys.path.insert(0, pr)
            os.chdir(pr)
            try:
                import sitecustomize          # noqa: F401,PLC0415  确定性 Math-SDPA + CUBLAS_WORKSPACE_CONFIG
                log("paper_runtime 已加载 (sitecustomize 确定性 Math-SDPA)")
            except Exception as e:
                log("⚠️ sitecustomize 未加载:", type(e).__name__, e)
        else:
            os.chdir(self.repo)
        try:
            import torch                                     # noqa: PLC0415
            import hydra                                      # noqa: F401,PLC0415
            from omegaconf import OmegaConf                   # noqa: PLC0415
            import stable_worldmodel as swm                   # noqa: PLC0415
        except Exception as e:                                # 依赖没装好
            self.reason = f"依赖缺失: {type(e).__name__}: {e}"
            log(self.reason)
            return

        # 1) 权重: 显式路径 → 已解出的 swm 缓存 → HF 资产包 (tar.gz) 解包
        ckpt_path = self._resolve_weights()
        if not ckpt_path:
            log(self.reason)
            return

        # 2) 模型: 官方加载路径 (与仓库 eval.py:135 完全一致) ——
        #    swm.wm.utils.load_pretrained(<policy 名/路径>) → eval() → interpolate_pos_encoding=True
        #    → set_actor_warmstart(True) (Direct 需要 actor 参与, 否则 get_action 返回零)
        try:
            import stable_worldmodel as swm                  # noqa: PLC0415
            import torch                                     # noqa: PLC0415
            policy = os.environ.get("INTACT_POLICY", self.policy_name)
            model = swm.wm.utils.load_pretrained(policy)
            model = model.to(self.device)
            model = model.eval()
            model.requires_grad_(False)
            model.interpolate_pos_encoding = True
            if hasattr(model, "set_actor_warmstart"):
                model.set_actor_warmstart(True)
            elif hasattr(model, "actor_warmstart"):
                model.actor_warmstart = True
            self.model = model
            self.dims = {"embed_dim": int(getattr(model, "embed_dim", 0) or 0),
                         "action_dim": int(model.get_action_dim(None) or 0),
                         "history_size": int(model.predictor.pos_embedding.size(1)),
                         "img_size": 224}
            # 同构框架: 实时输入适配器 + 原项目 DirectSolver + 原 JEPA.get_action.
            try:
                _here = os.path.dirname(os.path.abspath(__file__))
                if _here not in sys.path:
                    sys.path.insert(0, _here)
                import intact_live_framework as LF               # noqa: PLC0415
                self.observation_adapter = LF.LiveObservationAdapter(
                    self.device, prep_images=_prep_images, log=log)
                self.live_policy = LF.LiveDirectPolicy(model, device=self.device)
                self.framework = self.live_policy.describe()
                log(f"框架同构: mode={self.framework.get('mode')} "
                    f"solver={self.framework.get('solver_class')} "
                    f"file={self.framework.get('solver_file')}")
            except Exception as e:                           # noqa: BLE001
                self.live_policy = None
                self.observation_adapter = None
                self.framework = {"framework": "INTACT-JEPA",
                                  "mode": "unavailable",
                                  "error": f"{type(e).__name__}: {e}"}
                log("⚠️ 同构框架初始化失败:", type(e).__name__, e)
            self.trained = True
            log(f"模型就绪 (官方 load_pretrained): policy={policy} "
                f"action_dim={self.dims['action_dim']} history={self.dims['history_size']}")
        except Exception as e:
            self.reason = (f"模型构建/加载失败: {type(e).__name__}: {e} "
                           f"(官方路径: swm.wm.utils.load_pretrained(policy) + set_actor_warmstart(True), "
                           f"见仓库 eval.py:135-146)")
            log(self.reason)
            log(traceback.format_exc(limit=3))

    def _cache_root(self) -> str:
        return os.environ.get("STABLEWM_HOME") or os.environ.get("LOCAL_DATASET_DIR") \
            or os.path.join(self.repo, ".cache")

    def _resolve_weights(self) -> str | None:
        """权重解析 (跨会话共用同一缓存, 不重复下载):
           1) --ckpt / $INTACT_WEIGHTS  (显式)
           2) $STABLEWM_HOME/checkpoints/recovery_delta_full_<task>_s<seed>/weights_epoch_5.pt (已解包)
           3) HF 资产包 intact-goal-e5-seed<seed>.tar.gz → 下载+解包 → 回到 (2)
        真实布局依据 checkpoints/PAPER_E5_GOAL_MANIFEST.json + HF 仓库树实测 (tar.gz ~315MB/包)。
        """
        expl = self.ckpt or os.environ.get("INTACT_WEIGHTS")
        if expl and os.path.isfile(expl):
            log("权重 (显式):", expl)
            return expl
        seed = self.hf_rev_seed
        wpath = os.path.join(self._cache_root(), "checkpoints",
                             f"recovery_delta_full_{self.task}_s{seed}", "weights_epoch_5.pt")
        if os.path.isfile(wpath):
            log("权重 (缓存):", wpath)
            return wpath
        try:
            from huggingface_hub import hf_hub_download      # noqa: PLC0415
            # 国内网络: 未显式设 HF_ENDPOINT 时走 hf-mirror (与另一会话下载数据同一镜像)
            os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
            asset = os.environ.get("INTACT_ASSET", f"intact-goal-e5-seed{seed}.tar.gz")
            pkg = hf_hub_download(repo_id=self.hf_repo, revision=self.hf_rev,
                                  filename=asset, repo_type="model")
            log("资产包:", pkg, "→ 解包到", self._cache_root())
            import tarfile                                    # noqa: PLC0415
            with tarfile.open(pkg) as tf:
                tf.extractall(self._cache_root())
        except Exception as e:
            self.reason = (f"权重不可用: {type(e).__name__}: {e} "
                           f"(可用 INTACT_WEIGHTS=/path/weights_epoch_5.pt 直指, 或先解包 "
                           f"HF {self.hf_repo}@{self.hf_rev} 的 intact-goal-e5-seed{seed}.tar.gz "
                           f"到 $STABLEWM_HOME/checkpoints/)")
            return None
        if os.path.isfile(wpath):
            return wpath
        self.reason = f"解包后仍找不到 {wpath} (检查资产包内路径)"
        return None

    def framework_info(self) -> dict:
        return dict(getattr(self, "framework", {}) or {})

    def act(self, info_path: str, out_path: str, horizon: int) -> dict:
        import os as _zo, sys as _zs
        if _zo.environ.get("ZMAX_BRK_ACT", "1") != "0" and (_zs.gettrace() is not None or "pydevd" in _zs.modules):
            breakpoint()  # ZMAX-BRK (调试会话下可用于停在 act; ZMAX_BRK_ACT=0 可关)
        """一次真实前向: 实时输入适配 -> 原项目 DirectSolver.solve -> JEPA.get_action (零搜索).

        同构口径 (原项目 eval.py 的实时替代):
          LiveObservationAdapter.from_npz(info_path)   # 替代 dataset/World/WorldModelPolicy
          -> DirectSolver.solve(info, horizon=...)     # 原项目 direct_solver.py
          -> JEPA.get_action -> encode/predict         # 原项目模型

        同时用 LatentSpy 只读截获 get_action 内部已算出的 encode/predict 结果:
          z_t = encode(obs 滑窗) 最后时间步 emb [B,192]
          z_goal = encode(goal 帧) emb [B,192]
          delta = z_goal - z_t
          z_pred / z_pred_last = 按计划动作用原 predict() 推演的潜空间
        不重新前向、不改变模型行为; 与 actions 同一个 npz 落盘.
        """
        import numpy as np                                    # noqa: PLC0415
        if not self.trained:
            raise RuntimeError(self.reason or "模型未就绪")
        try:
            import intact_live_framework as LF                # noqa: PLC0415
        except Exception as e:                                # noqa: BLE001
            raise RuntimeError(f"同构框架不可用: {type(e).__name__}: {e}") from e
        if self.observation_adapter is None or self.live_policy is None:
            if self.observation_adapter is None:
                self.observation_adapter = LF.LiveObservationAdapter(
                    self.device, prep_images=_prep_images, log=log)
            if self.live_policy is None:
                self.live_policy = LF.LiveDirectPolicy(self.model, device=self.device)
            self.framework = self.live_policy.describe()
        # 1) 实时输入适配 (原 dataset/World 这一层的替代)
        info, _img_acts = self.observation_adapter.from_npz(info_path)
        if not getattr(self, "_img_prep_logged", False):
            self._img_prep_logged = True
            log(f"🎯 图像预处理 (与训练同口径): {_img_acts or '无图像键'}")
        # 2) 原项目 DirectSolver 求解 + 只读潜空间截获
        with LF.LatentSpy(self.model) as spy:
            result = self.live_policy.solve(info, horizon=int(horizon))
        acts_t = result.get("actions")
        if hasattr(acts_t, "detach"):
            actions = acts_t.detach().cpu().numpy()
        else:
            actions = np.asarray(acts_t)
        lat = spy.extract(info, actions, log=log)
        np.savez(out_path, actions=actions, **lat)
        # 3) diagnostics: 原 solver timing/diagnostics + 潜空间统计
        fw_timing = dict(result.get("timing") or {})
        if self.live_policy is not None:
            try:
                self.framework = self.live_policy.describe()
            except Exception:                                 # noqa: BLE001
                pass
        fw_meta = dict(self.framework)
        fw_meta["mode"] = result.get("framework_mode") or fw_meta.get("mode")
        fw_meta["last_solver_class"] = fw_timing.get("solver_class")
        fw_meta["last_horizon"] = int(horizon)
        fw_meta["last_solve_s"] = round(float(fw_timing.get("solve_time") or 0.0), 6)
        if result.get("fallback_reason"):
            fw_meta["fallback_reason"] = result["fallback_reason"]
        diag: dict = {}
        for src in (fw_timing, getattr(self.model, "last_direct_diagnostics", {}) or {}):
            for k, v in src.items():
                if isinstance(v, (int, float)):
                    diag[k] = float(v)
        if not diag:
            diag = {"forward_calls": float(horizon), "candidate_sequences": 0.0,
                    "diag_source_worker": 1.0}
        if lat:
            _z = lat["z_t"].reshape(-1)
            _dl = lat.get("delta", np.zeros_like(_z)).reshape(-1)
            diag.update({"latent_norm": float(np.linalg.norm(_z)),
                         "intent_norm": float(np.linalg.norm(_dl)),
                         "latent_encode_calls": float(len(spy.encode_outputs)),
                         "latent_dim": float(_z.shape[0])})
        action_source = ("INTACT-JEPA DirectSolver.solve -> JEPA.get_action"
                         if fw_meta.get("mode") == "direct_solver"
                         else "JEPA.get_action (DirectSolver fallback)")
        return {"out": out_path, "diagnostics": {**diag, "img_prep_done": 1.0},
                "img_prep": _img_acts,
                "shape": list(actions.shape),
                "latent_keys": sorted(lat.keys()),
                "latent_path": out_path,
                "target_mode": os.environ.get("INVERSE_DIRECT_TARGET_MODE", "query"),
                "framework": fw_meta,
                "action_source": action_source,
                "pipeline": ["LiveObservationAdapter", "DirectSolver.solve",
                             "JEPA.get_action", "JEPA.encode", "JEPA.predict"]}

    def info(self) -> dict:
        return {"trained": bool(self.trained), "reason": self.reason, "dims": self.dims,
                "repo": self.repo, "ckpt": self.ckpt, "policy": self.policy,
                "task": self.task, "hf": f"{self.hf_repo}@{self.hf_rev}",
                "framework": self.framework}


def main() -> int:
    # ── 协议通道隔离 (必须最先做): 库日志 (loguru/JAX/httpx 等) 会往 stdout 打,
    #    污染行式 JSON → 节点侧解析失败。做法: 复制真 stdout 作私有协议口, 再把
    #    sys.stdout 指到 stderr —— 之后所有库输出进 stderr, JSON 只走协议口。
    global _PROTO
    _PROTO = os.fdopen(os.dup(1), "w", buffering=1)
    sys.stdout = sys.stderr

    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.environ.get("INTACT_REPO", "/home/ubuntu/zmax/external/INTACT-JEPA"))
    ap.add_argument("--ckpt", default=None)
    ap.add_argument("--task", default="pusht")
    ap.add_argument("--hf-repo", default="INTACT-JEPA/INTACT")
    ap.add_argument("--hf-rev", default="paper-e5-goal-v1")
    ap.add_argument("--device", default=os.environ.get("INTACT_DEVICE", "cuda"))
    ap.add_argument("--policy", default="direct")
    ap.add_argument("--policy-name", default=None,
                    help="官方 load_pretrained 的 policy 名 (默认 recovery_delta_full_<task>_s<seed>)")
    ap.add_argument("--runtime", default=None, choices=[None, "root", "paper"],
                    help="论文权重必须 paper (官方 paper_runtime; 根运行时布局不同)")
    a = ap.parse_args()

    rt = Runtime(a.repo, a.ckpt, a.task, a.hf_repo, a.hf_rev, a.device, a.policy,
                 a.policy_name, a.runtime)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            say({"ok": False, "reason": "bad json"})
            continue
        cmd = req.get("cmd")
        try:
            if cmd == "hello":
                if rt.model is None and not rt.trained:
                    rt.load()                      # 懒加载 (hello 时完成)
                say({"ok": True, **rt.info()})
            elif cmd == "act":
                r = rt.act(req["in"], req["out"], int(req.get("horizon", 8)))
                say({"ok": True, **r})
            elif cmd == "reset":
                say({"ok": True})
            elif cmd in ("bye", "exit"):
                say({"ok": True})
                return 0
            else:
                say({"ok": False, "reason": f"unknown cmd {cmd}"})
        except Exception as e:
            # ★ 把 traceback 尾部带回 reason: adapter 侧 stderr 被丢弃, 不带回就无法定位
            tb = traceback.format_exc().strip().splitlines()[-4:]
            say({"ok": False, "reason": f"{type(e).__name__}: {e} | " + " ⏎ ".join(x.strip() for x in tb)})
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""INTACT 进程内装配 (gui-venv311 直接跑, 不启 worker 子进程).

真源约定 (见 skill intact-jepa-integration §8):
  - 依赖在 tools/intact_inproc_libs (PYTHONPATH 注入, 不改 gui-venv311)
  - lancedb 用 meta_path 桩 (推理不用它, 但不能拖进重链)
  - root / paper 运行时按 config.json 的键选: 有 intent_actor ⇒ root; 有 inverse_actor ⇒ paper
  - jepa / module 影子模块先清再导, 避免解析到错的那一份
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import threading
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = os.path.join(ROOT, "tools", "intact_inproc_libs")
REPO = os.environ.get("INTACT_REPO", os.path.join(ROOT, "external", "INTACT-JEPA"))
SWM_HOME = os.environ.get("STABLEWM_HOME", os.path.join(ROOT, "zmax_data", "stable-wm-cache"))

_LOCK = threading.RLock()
_RUNTIME = None
_RUNTIME_KEY = None


def _install_libs():
    if LIBS in sys.path:
        sys.path.remove(LIBS)
    sys.path.insert(0, LIBS)


class _LanceStubFinder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "lancedb" or fullname.startswith("lancedb."):
            import importlib.machinery
            return importlib.machinery.ModuleSpec(fullname, self, is_package=True)
        return None

    def create_module(self, spec):
        m = types.ModuleType(spec.name)
        m.__path__ = []
        m.__package__ = spec.name
        return m

    def exec_module(self, module):
        pass


def _install_lancedb_stub():
    sys.modules.pop("lancedb", None)
    if not any(isinstance(f, _LanceStubFinder) for f in sys.meta_path):
        sys.meta_path.insert(0, _LanceStubFinder())


def _load_worker_module():
    """按路径加载 tools/intact_worker.py, 避免 'tools' 不是包时 import 失败。"""
    p = os.path.join(ROOT, "tools", "intact_worker.py")
    spec = importlib.util.spec_from_file_location("zmax_intact_worker", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _resolve_config_path(ckpt: str | None) -> tuple[str | None, str | None, str]:
    """返回 (config_path, weights_path, policy_name). ckpt 可为绝对路径/目录/相对 checkpoints 名。"""
    policy = ckpt or os.environ.get("INTACT_POLICY") or "intact_l4_current"
    cdir = policy
    if os.path.isfile(cdir):
        cdir = os.path.dirname(cdir)
    if not os.path.isabs(cdir):
        cdir = os.path.join(SWM_HOME, "checkpoints", cdir)
    cfg = os.path.join(cdir, "config.json")
    wts = None
    for cand in ("weights.pt", "weights_epoch_5.pt"):
        q = os.path.join(cdir, cand)
        if os.path.exists(q):
            wts = os.path.realpath(q)
            break
    return (cfg if os.path.isfile(cfg) else None), wts, cdir


def _runtime_kind(cfg_path: str | None) -> str:
    if os.environ.get("INTACT_RUNTIME"):
        return os.environ["INTACT_RUNTIME"].strip().lower()
    if not cfg_path:
        return "root"
    try:
        cfg = json.load(open(cfg_path, encoding="utf-8"))
    except Exception:                                              # noqa: BLE001
        return "root"
    if "intent_actor" in cfg:
        return "root"
    if "inverse_actor" in cfg:
        return "paper"
    return "root"


def get_runtime(root: str | None = None, ckpt: str | None = None, task: str = "cube",
                device: str | None = None, **kw):
    """加载并返回 Runtime (幂等, 同一 (ckpt, task, device) 复用)."""
    global _RUNTIME, _RUNTIME_KEY
    cdir = ckpt or os.environ.get("INTACT_POLICY") or "intact_l4_current"
    key = (str(root or REPO), str(cdir), str(task), str(device or os.environ.get("INTACT_DEVICE", "cuda")))
    with _LOCK:
        if _RUNTIME is not None and _RUNTIME_KEY == key:
            return _RUNTIME
        _install_libs()
        _install_lancedb_stub()
        repo = os.path.abspath(root or REPO)
        cfg_path, _wts, policy_dir = _resolve_config_path(ckpt)
        kind = _runtime_kind(cfg_path)
        # marker: 必须在 import stable_worldmodel 之前把 jepa/module 清干净
        for modname in list(sys.modules):
            if modname in ("jepa", "module") or modname == "stable_worldmodel" or \
                    modname.startswith("stable_worldmodel.") or modname == "stable_pretraining" or \
                    modname.startswith("stable_pretraining."):
                sys.modules.pop(modname, None)
        if kind == "paper":
            pr = os.path.join(repo, "paper_runtime")
            if pr not in sys.path:
                sys.path.insert(0, pr)
            while repo in sys.path:
                sys.path.remove(repo)
            os.chdir(pr)
        else:
            if repo not in sys.path:
                sys.path.insert(0, repo)
            while os.path.join(repo, "paper_runtime") in sys.path:
                sys.path.remove(os.path.join(repo, "paper_runtime"))
            os.chdir(repo)
        os.environ["INTACT_RUNTIME"] = kind
        os.environ["STABLEWM_HOME"] = SWM_HOME
        os.environ["INTACT_POLICY"] = policy_dir
        iw = _load_worker_module()
        rt = iw.Runtime(repo=repo, ckpt=_wts or ckpt, task=task,
                        hf_repo=kw.get("hf_repo", "INTACT-JEPA/INTACT"),
                        hf_rev=kw.get("hf_rev", "paper-e5-goal-v1"),
                        device=device or os.environ.get("INTACT_DEVICE", "cuda"),
                        runtime_kind=kind)
        rt.load()
        _RUNTIME, _RUNTIME_KEY = rt, key
        return rt


if __name__ == "__main__":
    print(json.dumps(get_runtime().info(), ensure_ascii=False, indent=1))

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""单进程内托管 YOLO / SmolVLA / INTACT(+DiT) 三个模型服务。

用法 (由 space_server.py 在 ZMAX_INPROC_MODELS=1 时调用):
  start_all(socket_dir=None, warm=True) -> 在同一 PID 内起三个 unix-socket HTTP 服务线程,
  并后台顺序 warmup (YOLO→SmolVLA→INTACT), 这样 8888 进程同时是页面/状态空间/模型服务。
不修改各服务模块内部逻辑; 仍用各自 unix socket 作为本地环路 (供 _model_api 复用, 不破坏既有接口)。
"""
from __future__ import annotations
import errno
import importlib.util
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
SERVICES = (("yolo", "yolo_model_service.py"),
            ("smolvla", "smolvla_model_service.py"),
            ("intact", "intact_model_service.py"))
_HOST = {"mods": {}, "servers": {}, "threads": {}, "warming": False, "warmed": {}, "cwd0": os.getcwd()}


def _log(*a):
    sys.stderr.write("[inproc-models] " + " ".join(str(x) for x in a) + "\n")
    sys.stderr.flush()


def _load_module(name: str, path: str):
    modname = "zmax_inproc_" + name
    if modname in sys.modules:
        return sys.modules[modname]
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def warm_all(sync=False):
    def _run():
        _HOST["warming"] = True
        cwd0 = os.getcwd()
        _only = [x.strip() for x in (os.environ.get("ZMAX_INPROC_WARM_ONLY") or "").split(",") if x.strip()]
        for name in ("yolo", "smolvla", "intact"):
            if _only and name not in _only:
                _log("warmup skip", name, "(ZMAX_INPROC_WARM_ONLY=%s)" % ",".join(_only))
                continue
            mod = _HOST["mods"].get(name)
            if mod is None:
                continue
            t0 = time.time()
            try:
                _log("warmup start", name)
                r = mod._warmup()
                _HOST["warmed"][name] = bool(r.get("ok"))
                _log("warmup done", name, "ok=%s" % r.get("ok"),
                     "load_s=%s" % r.get("load_s"), "%.1fs" % (time.time() - t0))
            except Exception as e:                              # noqa: BLE001
                _HOST["warmed"][name] = False
                _log("warmup FAIL", name, type(e).__name__, e)
            finally:
                # INTACT 运行时会 chdir 到 external/INTACT-JEPA; 恢复 8888 进程 cwd, 避免影响页面/状态空间相对路径
                try:
                    os.chdir(cwd0)
                except Exception:                               # noqa: BLE001
                    pass
        _HOST["warming"] = False
        _log("all warmup finished", _HOST["warmed"])
    if sync:
        _run()
        return None
    t = threading.Thread(target=_run, name="zmax-inproc-warm", daemon=True)
    t.start()
    return t


def start_all(socket_dir: str | None = None, warm: bool = True, wait_warm: bool = False):
    """在当进程内启动三个模型 unix HTTP 服务并可选 warmup. 幂等."""
    sockdir = socket_dir or os.path.join(ROOT, "zmax_data", "run")
    os.makedirs(sockdir, exist_ok=True)
    for name, fname in SERVICES:
        if name in _HOST["servers"]:
            continue
        path = os.path.join(TOOLS, fname)
        if not os.path.isfile(path):
            _log("skip", name, "缺少", path)
            continue
        mod = _load_module(name, path)
        _HOST["mods"][name] = mod
        sock = os.path.join(sockdir, "%s_model.sock" % name)
        try:
            if os.path.exists(sock):
                os.unlink(sock)
        except OSError as e:
            if e.errno != errno.ENOENT:
                raise
        try:
            srv = mod._UnixHTTPServer(sock, mod.H)
        except Exception as e:                                  # noqa: BLE001
            _log("bind FAIL", name, sock, type(e).__name__, e)
            continue
        th = threading.Thread(target=srv.serve_forever, name="zmax-inproc-%s" % name, daemon=True)
        th.start()
        _HOST["servers"][name] = srv
        _HOST["threads"][name] = th
        _log("serving", name, "unix=", sock, "pid=", os.getpid())
    if warm:
        t = warm_all(sync=wait_warm)
    else:
        t = None
    return {"pid": os.getpid(), "sockets": {k: getattr(v, "server_address", None) for k, v in _HOST["servers"].items()},
            "threads": list(_HOST["threads"]), "warm_thread": t}


def stop_all():
    for name, srv in list(_HOST["servers"].items()):
        try:
            srv.shutdown(); srv.server_close()
        except Exception:                                       # noqa: BLE001
            pass
        _HOST["servers"].pop(name, None)


def get_module(name: str):
    """返回进程内已加载的模型服务模块 (供同进程直接调用, 不再绕 socket/子进程)。"""
    return _HOST["mods"].get(name)


def status():
    return {"pid": os.getpid(), "warmed": dict(_HOST["warmed"]),
            "warming": bool(_HOST["warming"]), "mods": list(_HOST["mods"].keys()),
            "threads": list(_HOST["threads"].keys())}

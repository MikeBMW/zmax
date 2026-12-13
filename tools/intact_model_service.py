#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🎯 INTACT 模型服务 — 把 external/INTACT-JEPA 的论文权重包成**独立进程服务**。

为什么独立进程 (不是塞进 space_server / 画布):
  · 依赖污染只发生在本进程: hydra/omegaconf/stable_worldmodel 264MB 注入、lancedb 打桩、
    `jepa`/`module` 影子模块清除、paper_runtime 置 sys.path 最前 —— GUI/space_server 保持干净
  · 崩溃隔离: torch/pydevd 出事只死本进程, 上游只收到 reason
  · 显存独占 + 权重重训换软链后只需 /reset+/warmup, 不重启任何界面

接口 (默认 127.0.0.1:8795, 只监听本机; 8888 的 /space/model/api/* 反代到这里):
  GET  /health                      {"ok":true}
  GET  /status                      加载态 / ckpt / 显存 / 调用计数 / 延迟 / 最近错误
  POST /warmup                      加载权重 (幂等), 返回 load_s / trained / dims / reason
  POST /selftest                    只验权重与维度 (不跑 forward)
  POST /infer {"input_npz": path, "horizon": 8}   → actions/z_t/z_goal/delta + 耗时
  POST /reset                       释放模型 (下一次 /warmup 重新加载)

诚实口径: 未就绪或没有真实输入 → ok=false + reason, **绝不返回假动作**。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import threading
import time
import traceback
import socket
import socketserver
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEFAULT_CKPT_HOME = os.path.join(ROOT, "zmax_data", "stable-wm-cache")
# STABLEWM_HOME 必须在 import 官方加载器之前就位 (否则退回 <repo>/.cache, 权重全 FileNotFoundError)
os.environ.setdefault("STABLEWM_HOME", DEFAULT_CKPT_HOME)

_LOCK = threading.Lock()          # 模型 forward 串行化 (torch 状态 + 单实例)
_ST: dict = {
    "t0": time.time(),
    "loaded": False,
    "loading": False,
    "load_s": None,
    "trained": False,
    "reason": None,
    "dims": {},
    "device": os.environ.get("INTACT_DEVICE", "cuda"),
    "task": os.environ.get("INTACT_TASK", "cube"),
    "ckpt": None,
    "ckpt_realpath": None,
    "ckpt_bytes": None,
    "ckpt_mtime": None,
    "calls": 0,
    "ok_calls": 0,
    "err_calls": 0,
    "last_ms": None,
    "last_ts": None,
    "last_err": None,
    "last_shape": None,
}
_RT = {"rt": None}


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _ckpt_info() -> dict:
    """按官方解析规则找当前权重 (INTACT_POLICY > $STABLEWM_HOME/checkpoints/<policy_name>)。"""
    out: dict = {"ckpt": os.environ.get("INTACT_POLICY") or None}
    home = os.environ.get("STABLEWM_HOME") or DEFAULT_CKPT_HOME
    pol = os.environ.get("INTACT_POLICY_NAME") or "recovery_delta_full_%s_s%s" % (
        os.environ.get("INTACT_TASK", "cube"), os.environ.get("INTACT_SEED", "3072"))
    d = os.path.join(home, "checkpoints", pol)
    cand = out["ckpt"] or os.path.join(d, "weights.pt")
    if not out["ckpt"] and not os.path.isfile(cand):
        try:                                                 # 官方文件夹格式: 恰好一个 .pt + config.json
            pts = sorted(glob.glob(os.path.join(d, "*.pt")))
            if len(pts) == 1:
                cand = pts[0]
        except Exception:                                    # noqa: BLE001
            pass
    try:
        real = os.path.realpath(cand)
        if os.path.isfile(real):
            out.update({
                "ckpt_realpath": real,
                "ckpt_bytes": os.path.getsize(real),
                "ckpt_mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(real))),
            })
        else:
            out["ckpt_realpath"] = None
    except OSError:
        pass
    return out


def _vram_mb():
    try:
        import torch                                        # noqa: PLC0415
        if torch.cuda.is_available():
            return {"alloc_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
                    "peak_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
                    "total_mb": round(torch.cuda.get_device_properties(0).total_memory / 2**20, 1)}
    except Exception:                                        # noqa: BLE001
        pass
    return None


def _warmup() -> dict:
    """加载权重 (幂等)。真源 = tools/intact_inproc.get_runtime (与画布节点逐行同一套装配)。"""
    if _RT["rt"] is not None and _ST["loaded"]:
        return {"ok": True, "cached": True, "trained": _ST["trained"],
                "load_s": _ST["load_s"], "dims": _ST["dims"], "reason": _ST["reason"]}
    _ST["loading"] = True
    t = time.time()
    try:
        try:
            from tools import intact_inproc as _ip           # noqa: PLC0415
        except ImportError:                                  # 直接跑脚本时 tools 不是包
            import intact_inproc as _ip                      # noqa: PLC0415
        rt = _ip.get_runtime(ckpt=os.environ.get("INTACT_POLICY") or None,
                            task=_ST["task"], device=_ST["device"])
        _RT["rt"] = rt
        _ST.update({
            "loaded": True, "loading": False, "load_s": round(time.time() - t, 2),
            "trained": bool(getattr(rt, "trained", False)),
            "reason": getattr(rt, "reason", None),
            "dims": dict(getattr(rt, "dims", {}) or {}),
            "device": str(getattr(rt, "device", _ST["device"])),
            "task": str(getattr(rt, "task", _ST["task"])),
        })
        _ST.update(_ckpt_info())
        return {"ok": bool(_ST["trained"]), "cached": False, "trained": _ST["trained"],
                "load_s": _ST["load_s"], "dims": _ST["dims"], "reason": _ST["reason"],
                "ckpt_realpath": _ST["ckpt_realpath"], "vram": _vram_mb()}
    except Exception as e:                                   # noqa: BLE001
        _ST.update({"loaded": False, "loading": False, "trained": False,
                    "reason": "加载失败: %s: %s" % (type(e).__name__, e),
                    "last_err": traceback.format_exc()[-1200:]})
        return {"ok": False, "trained": False, "reason": _ST["reason"],
                "trace": _ST["last_err"]}


def _infer(req: dict) -> dict:
    rt = _RT["rt"]
    if rt is None or not _ST["loaded"]:
        return {"ok": False, "reason": "模型未加载 —— 先 POST /warmup"}
    if not getattr(rt, "trained", False):
        return {"ok": False, "reason": "模型未就绪(未训练/权重不匹配): %s" % (getattr(rt, "reason", "") or "")}
    inp = str(req.get("input_npz") or os.path.join(ROOT, "reports", "intact_last_input.npz"))
    if not os.path.isfile(inp):
        return {"ok": False, "reason": "没有真实输入: %s 不存在 —— 不造合成数据。"
                                       "用 INTACT_KEEP_INPUT=1 跑一次留档, 或直接传 input_npz" % inp,
                "input_npz": inp}
    horizon = int(req.get("horizon") or 8)
    out = os.path.join(ROOT, "reports", "intact_service_last_out.npz")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    t = time.time()
    _ST["calls"] += 1
    try:
        res = rt.act(inp, out, horizon)
        ms = round((time.time() - t) * 1000, 1)
        import numpy as np                                   # noqa: PLC0415
        z = np.load(out, allow_pickle=True)
        acts = z["actions"] if "actions" in z.files else None
        payload = {
            "ok": True,
            "ms": ms,
            "horizon": horizon,
            "shape": list(acts.shape) if acts is not None else None,
            "actions": np.asarray(acts).round(5).tolist() if acts is not None else None,
            "has_zt": "z_t" in z.files,
            "has_goal": "z_goal" in z.files,
            "delta_norm": float(np.linalg.norm(z["delta"])) if "delta" in z.files else None,
            "input_npz": inp,
            "out_npz": out,
            "worker": {k: res.get(k) for k in ("trained", "policy", "source", "reason") if k in res},
        }
        _ST.update({"ok_calls": _ST["ok_calls"] + 1, "last_ms": ms, "last_ts": _now(),
                    "last_shape": payload["shape"], "last_err": None})
        return payload
    except Exception as e:                                   # noqa: BLE001
        ms = round((time.time() - t) * 1000, 1)
        _ST.update({"err_calls": _ST["err_calls"] + 1, "last_ms": ms, "last_ts": _now(),
                    "last_err": "%s: %s" % (type(e).__name__, e)})
        return {"ok": False, "reason": _ST["last_err"], "ms": ms,
                "trace": traceback.format_exc()[-1200:]}


def _status() -> dict:
    return {
        "ok": True,
        "service": "intact-model",
        "pid": os.getpid(),
        "uptime_s": round(time.time() - _ST["t0"], 1),
        "ts": _now(),
        "loaded": _ST["loaded"], "loading": _ST["loading"],
        "trained": _ST["trained"], "reason": _ST["reason"],
        "device": _ST["device"], "task": _ST["task"], "dims": _ST["dims"],
        "load_s": _ST["load_s"],
        "ckpt": _ST["ckpt"], "ckpt_realpath": _ST["ckpt_realpath"],
        "ckpt_bytes": _ST["ckpt_bytes"], "ckpt_mtime": _ST["ckpt_mtime"],
        "ckpt_home": os.environ.get("STABLEWM_HOME"),
        "policy_name": os.environ.get("INTACT_POLICY_NAME")
        or "recovery_delta_full_%s_s%s" % (_ST["task"], os.environ.get("INTACT_SEED", "3072")),
        "calls": _ST["calls"], "ok_calls": _ST["ok_calls"], "err_calls": _ST["err_calls"],
        "last_ms": _ST["last_ms"], "last_ts": _ST["last_ts"], "last_shape": _ST["last_shape"],
        "last_err": _ST["last_err"],
        "vram": _vram_mb(),
    }


class _UnixHTTPServer(ThreadingHTTPServer):
    """unix domain socket 上的 HTTP —— 不占任何 TCP 号, 对外只有 8888 一个入口。"""

    address_family = socket.AF_UNIX
    daemon_threads = True

    def server_bind(self):
        try:
            os.unlink(self.server_address)
        except OSError:
            pass
        socketserver.UnixStreamServer.server_bind(self)
        try:
            os.chmod(self.server_address, 0o660)
        except OSError:
            pass

    def server_activate(self):
        socketserver.UnixStreamServer.server_activate(self)


class H(BaseHTTPRequestHandler):
    server_version = "zmax-intact-model/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):                          # noqa: A003
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % a))

    def _json(self, code: int, obj: dict):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(min(n, 4 * 1024 * 1024)).decode("utf-8"))
        except Exception:                                    # noqa: BLE001
            return {}

    def do_GET(self):                                        # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        if p in ("/health", "/"):
            return self._json(200, {"ok": True, "ts": _now()})
        if p == "/status":
            return self._json(200, _status())
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})

    def do_POST(self):                                       # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        if p == "/warmup":
            with _LOCK:
                return self._json(200, _warmup())
        if p == "/selftest":
            with _LOCK:
                r = _warmup() if not _ST["loaded"] else {"ok": bool(_ST["trained"]),
                                                         "cached": True, "load_s": _ST["load_s"]}
                return self._json(200, {"ok": bool(r.get("ok")), "trained": _ST["trained"],
                                        "dims": _ST["dims"], "reason": _ST["reason"],
                                        "ckpt_realpath": _ST["ckpt_realpath"],
                                        "ckpt_mtime": _ST["ckpt_mtime"],
                                        "ckpt_bytes": _ST["ckpt_bytes"],
                                        "ts": _now(), "vram": _vram_mb()})
        if p == "/infer":
            with _LOCK:
                return self._json(200, _infer(self._body()))
        if p == "/reset":
            with _LOCK:
                rt = _RT["rt"]
                _RT["rt"] = None
                try:
                    if rt is not None and hasattr(rt, "close"):
                        rt.close()
                except Exception:                            # noqa: BLE001
                    pass
                try:
                    import torch                             # noqa: PLC0415
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:                            # noqa: BLE001
                    pass
                _ST.update({"loaded": False, "trained": False, "load_s": None, "dims": {}})
                return self._json(200, {"ok": True, "reset": True, "ts": _now()})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unix", default=os.environ.get(
        "ZMAX_MODEL_SVC_SOCK", os.path.join(ROOT, "zmax_data", "run", "intact_model.sock")),
        help="unix socket 路径 (推荐: 不占端口, 对外只有 8888)")
    ap.add_argument("--port", type=int, default=0, help="0=不监听 TCP (默认); 仅调试时可给端口")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--warm", action="store_true", help="启动即加载权重")
    a = ap.parse_args()
    _ST.update(_ckpt_info())
    os.makedirs(os.path.dirname(a.unix), exist_ok=True)
    sys.stderr.write("[intact-model] %s unix=%s (tcp=%s)  STABLEWM_HOME=%s  ckpt=%s\n"
                     % (_now(), a.unix, a.port or "off", os.environ.get("STABLEWM_HOME"),
                        _ST.get("ckpt_realpath")))
    srv = _UnixHTTPServer(a.unix, H)
    if a.port:
        _tcp = ThreadingHTTPServer((a.host, a.port), H)
        _tcp.daemon_threads = True
        threading.Thread(target=_tcp.serve_forever, daemon=True).start()
        sys.stderr.write("[intact-model] 调试 TCP %s:%d 也在听\n" % (a.host, a.port))
    if a.warm:
        threading.Thread(target=lambda: (sys.stderr.write("[intact-model] warmup...\n"), _warmup(),
                                         sys.stderr.write("[intact-model] warmup done\n")),
                         daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

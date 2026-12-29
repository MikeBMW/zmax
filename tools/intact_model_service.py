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
TOOLS_DIR = HERE
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEFAULT_CKPT_HOME = os.path.join(ROOT, "zmax_data", "stable-wm-cache")

# 🧠 中间张量袋子 (bag) 落**内存盘**: tmpfs 不碰物理硬盘, 大数组来回传没有落盘寻道
#    /dev/shm 掉电即失 = 正合适 (中间量本来就该是易失的); 最终证据仍写 reports/
BAG_DIR = os.environ.get("ZMAX_BAG_DIR") or "/dev/shm"
BAG_PREFIX = "intact_bag_"
BAG_KEEP = int(os.environ.get("ZMAX_BAG_KEEP", "80"))        # 最多留多少份, 多则删最旧
BAG_TTL_S = int(os.environ.get("ZMAX_BAG_TTL", "1800"))      # 30 分钟前的自动清掉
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
    "framework": {},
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
                "load_s": _ST["load_s"], "dims": _ST["dims"], "reason": _ST["reason"],
                "framework": (getattr(_RT["rt"], "framework", None)
                              or _ST.get("framework") or {})}
    _ST["loading"] = True
    t = time.time()
    try:
        try:
            from tools import intact_inproc as _ip           # noqa: PLC0415
        except ImportError:                                  # 直接跑脚本时 tools 不是包
            import intact_inproc as _ip                      # noqa: PLC0415
        # 同进程里 SmolVLA 预热可能改过 torch 默认 dtype (bf16), 导致 INTACT 部分层按 bf16 建出来
        # 与 float32 输入混算 → mat1 Float/mat2 BFloat16。装配前强制回到 float32。
        import torch as _th                              # noqa: PLC0415
        _prev_dt = _th.get_default_dtype()
        _th.set_default_dtype(_th.float32)
        _pol = os.environ.get("INTACT_POLICY") or ("intact_scene_vit_r" if os.path.isdir(
            os.path.join(os.environ.get("STABLEWM_HOME", os.path.join(ROOT, "zmax_data", "stable-wm-cache")),
                         "checkpoints", "intact_scene_vit_r")) else "intact_l4_current")
        try:
            rt = _ip.get_runtime(ckpt=_pol,
                                task=_ST["task"], device=_ST["device"])
        finally:
            _th.set_default_dtype(_prev_dt)
        try:
            _m0 = getattr(rt, "model", None)
            if _m0 is not None and any(p.dtype != _th.float32 for p in _m0.parameters()):
                _m0.float()
        except Exception:
            pass
        _RT["rt"] = rt
        _ST.update({
            "loaded": True, "loading": False, "load_s": round(time.time() - t, 2),
            "trained": bool(getattr(rt, "trained", False)),
            "reason": getattr(rt, "reason", None),
            "dims": dict(getattr(rt, "dims", {}) or {}),
            "device": str(getattr(rt, "device", _ST["device"])),
            "task": str(getattr(rt, "task", _ST["task"])),
            "framework": dict(getattr(rt, "framework", {}) or {}),
            "policy_name": _pol,
        })
        _ST.update(_ckpt_info())
        # _ckpt_info 默认找 INTACT_POLICY/recovery_delta...; 这里补上实际选中的场景策略权重真源
        try:
            _home2 = os.environ.get("STABLEWM_HOME") or DEFAULT_CKPT_HOME
            _pp = os.path.join(_home2, "checkpoints", _pol, "weights.pt")
            if os.path.isfile(_pp):
                _real = os.path.realpath(_pp)
                _ST.update({"ckpt": _pp, "ckpt_realpath": _real,
                            "ckpt_bytes": os.path.getsize(_pp),
                            "ckpt_mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(_pp)))})
        except Exception:
            pass
        return {"ok": bool(_ST["trained"]), "cached": False, "trained": _ST["trained"],
                "load_s": _ST["load_s"], "dims": _ST["dims"], "reason": _ST["reason"],
                "ckpt_realpath": _ST["ckpt_realpath"], "vram": _vram_mb(),
                "framework": _ST.get("framework") or {}}
    except Exception as e:                                   # noqa: BLE001
        _ST.update({"loaded": False, "loading": False, "trained": False,
                    "reason": "加载失败: %s: %s" % (type(e).__name__, e),
                    "last_err": traceback.format_exc()[-1200:]})
        return {"ok": False, "trained": False, "reason": _ST["reason"],
                "trace": _ST["last_err"], "last_err": _ST.get("last_err")}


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


def _bags() -> dict:
    """内存盘现状 (bag 目录/份数/占用)。"""
    n = 0
    b = 0
    try:
        for fn in os.listdir(BAG_DIR):
            if fn.startswith(BAG_PREFIX) and fn.endswith(".npz"):
                n += 1
                try:
                    b += os.path.getsize(os.path.join(BAG_DIR, fn))
                except OSError:
                    pass
    except OSError:
        pass
    try:
        du = os.statvfs(BAG_DIR)
        free_mb = round(du.f_bavail * du.f_frsize / 1048576, 1)
        total_mb = round(du.f_blocks * du.f_frsize / 1048576, 1)
    except OSError:
        free_mb = total_mb = None
    return {"dir": BAG_DIR, "files": n, "mb": round(b / 1048576, 2),
            "free_mb": free_mb, "total_mb": total_mb}


def _status() -> dict:
    rt = _RT.get("rt")
    fw = getattr(rt, "framework", None) or _ST.get("framework") or {}
    return {
        "ok": True,
        "service": "intact-model",
        "pid": os.getpid(),
        "uptime_s": round(time.time() - _ST["t0"], 1),
        "ts": _now(),
        "loaded": _ST["loaded"], "loading": _ST["loading"],
        "trained": _ST["trained"], "reason": _ST["reason"],
        "device": _ST["device"], "task": _ST["task"], "dims": _ST["dims"],
        "framework": fw,
        "load_s": _ST["load_s"],
        "ckpt": _ST["ckpt"], "ckpt_realpath": _ST["ckpt_realpath"],
        "ckpt_bytes": _ST["ckpt_bytes"], "ckpt_mtime": _ST["ckpt_mtime"],
        "ckpt_home": os.environ.get("STABLEWM_HOME"),
        "policy_name": _ST.get("policy_name") or os.environ.get("INTACT_POLICY_NAME")
        or "recovery_delta_full_%s_s%s" % (_ST["task"], os.environ.get("INTACT_SEED", "3072")),
        "calls": _ST["calls"], "ok_calls": _ST["ok_calls"], "err_calls": _ST["err_calls"],
        "last_ms": _ST["last_ms"], "last_ts": _ST["last_ts"], "last_shape": _ST["last_shape"],
        "last_err": _ST["last_err"],
        "vram": _vram_mb(),
        "bags": _bags(),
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


# ═══════════════ 模块级拆分调用: ViT(Encoder) / Projector / Predictor / Inverse Actor ═══════════════
#
# 真源 (external/INTACT-JEPA/paper_runtime, 一字不改):
#   jepa.py:46   encode(info)      ViT(encoder) 出 cls token → projector(MLP) → info["emb"] (B,T,D)
#                                  有 info["action"] 时 → action_encoder → info["act_emb"] (B,T,A_emb)
#   jepa.py:65   predict_delta(emb, act_emb)   predictor → pred_proj → 潜增量 (B,T,D)
#   jepa.py:76   predict(emb, act_emb)         emb + pred_delta  (predict_residual)
#   module.py:326 inverse_actor(z, z_next, prev_act_emb) → (mean, log_std) 动作高斯
#   module.py:361 goal_distribution(z, z_goal, prev_act_emb, steps_remaining, max_horizon)
#   jepa.py:642  get_action(info, horizon)     完整链: obs 编码 → goal 编码 → 逐步 predict+inverse
#
# 拆分原则: **无状态** —— 每个端点只吃一个 npz "张量袋子"(bag) 里的键, 不偷偷记历史;
# 想串起来就自己把上一步的输出 npz 传给下一步。中间量都在 npz 里, 字段名就是模型内部键名。

STAGE_GRAPH = {
    "graph": [
        {"stage": "encode", "module": "ViT(encoder) + projector",
         "in": {"pixels": "[B,T,3,H,W] float32 (H=W=224 或符合 patch/pos 插值)"},
         "opt_in": {"action": "[B,T,A] float32 → 同时给 act_emb"},
         "out": {"emb": "[B,T,D]", "act_emb": "[B,T,A_emb]"},
         "src": "paper_runtime/jepa.py:46 encode()"},
        {"stage": "predict", "module": "predictor(+pred_proj, 残差)",
         "in": {"emb": "[B,T,D]", "act_emb": "[B,T,A_emb]"},
         "out": {"z_pred": "[B,T,D]", "delta": "[B,T,D]"},
         "src": "paper_runtime/jepa.py:65 predict_delta() / :76 predict()"},
        {"stage": "inverse", "module": "inverse_actor",
         "in": {"z": "[...,D]", "z_next 或 z_goal": "[...,D]", "prev_act_emb": "[...,A_emb]"},
         "out": {"action_mean": "[...,A]", "action_log_std": "[...,A]"},
         "src": "paper_runtime/module.py:326 forward() / :361 goal_distribution()"},
        {"stage": "pipeline", "module": "get_action (官方完整链)",
         "in": {"pixels": "[B,T,3,H,W]", "goal": "[1,3,H,W] 或 [B,1,3,H,W]"},
         "out": {"actions": "[B,horizon,A]", "z_t": "[B,D]", "z_goal": "[B,D]", "delta_norm": "scalar"},
         "src": "paper_runtime/jepa.py:642 get_action()"},
    ],
    "transport": "每个数组都走 npz 文件 (路径传参), JSON 只回形状/统计; 大张量不进 JSON",
    "honesty": "无真实输入时不会自动造数据; /stage/* 只按你给的 bag 算, 缺键就报缺哪个",
}


def _model():
    """取已加载的 JEPA 模块。"""
    rt = _RT["rt"]
    if rt is None or not _ST["loaded"]:
        raise RuntimeError("模型未加载 —— 先 POST /warmup")
    m = getattr(rt, "model", None)
    if m is None:
        raise RuntimeError("Runtime 里没有 model (加载失败: %s)" % (_ST.get("reason") or "?"))
    if not getattr(rt, "trained", False):
        raise RuntimeError("模型未就绪: %s" % (getattr(rt, "reason", "") or ""))
    return m


def _bag(req: dict) -> tuple[dict, str]:
    """一个 npz 装所有中间量; 也接受 inline {"tensors": {...}}。"""
    import numpy as np                                       # noqa: PLC0415
    src = req.get("bag") or req.get("input_npz")
    if src and not os.path.isabs(str(src)):
        _cand = os.path.join(ROOT, str(src))                 # 相对路径先按仓库根
        if not os.path.isfile(_cand) and os.path.isfile(os.path.join(BAG_DIR, str(src))):
            _cand = os.path.join(BAG_DIR, str(src))          # 再按内存盘 (bag 默认落这里)
        src = _cand
    bag = {}
    if src and os.path.isfile(str(src)):
        z = np.load(str(src), allow_pickle=True)
        for k in z.files:
            if z[k].dtype != object:
                bag[k] = z[k]
        return bag, "npz:%s" % src
    if isinstance(req.get("tensors"), dict):
        for k, v in req["tensors"].items():
            bag[k] = np.asarray(v, dtype="float32")
        return bag, "inline"
    raise RuntimeError("缺少输入: 传 bag=<npz 路径> 或 tensors={...} (键名见 /stage/graph)")


def _t(bag, key, dev, dt):
    import torch                                             # noqa: PLC0415
    if key not in bag:
        raise RuntimeError("bag 缺少键 %r (现有: %s)" % (key, ",".join(sorted(bag)) or "空"))
    return torch.from_numpy(bag[key]).to(device=dev, dtype=dt)


def _stats(a) -> dict:
    import numpy as np                                       # noqa: PLC0415
    x = np.asarray(a)
    return {"shape": list(x.shape), "dtype": str(x.dtype),
            "min": round(float(x.min()), 5), "max": round(float(x.max()), 5),
            "mean": round(float(x.mean()), 5), "std": round(float(x.std()), 5)}


def _bag_prune() -> None:
    """内存盘要自己管: 超过 BAG_KEEP 份或超过 BAG_TTL_S 的袋子删掉 (tmpfs 吃的是 RAM)。"""
    try:
        items = []
        for fn in os.listdir(BAG_DIR):
            if not (fn.startswith(BAG_PREFIX) and fn.endswith(".npz")):
                continue
            fp = os.path.join(BAG_DIR, fn)
            try:
                items.append((os.path.getmtime(fp), fp))
            except OSError:
                continue
        now = time.time()
        for mt, fp in items:
            if now - mt > BAG_TTL_S:
                try:
                    os.unlink(fp)
                except OSError:
                    pass
        items = [(mt, fp) for mt, fp in items if os.path.exists(fp)]
        if len(items) > BAG_KEEP:
            for _mt, fp in sorted(items)[:len(items) - BAG_KEEP]:
                try:
                    os.unlink(fp)
                except OSError:
                    pass
    except OSError:
        pass


def _save_out(name: str, arrays: dict) -> str:
    """bag 写内存盘: <BAG_DIR>/intact_bag_<stage>_<毫秒时间戳>.npz。"""
    import numpy as np                                       # noqa: PLC0415
    os.makedirs(BAG_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S") + "_%03d" % (int(time.time() * 1000) % 1000)
    p = os.path.join(BAG_DIR, "%s%s_%s.npz" % (BAG_PREFIX, name, stamp))
    with open(p, "wb") as f:                                  # 直接写句柄, 少一次 close/open
        np.savez(f, **arrays)
    _bag_prune()
    return p


def _head(m):
    import torch                                             # noqa: PLC0415
    p = next(m.parameters())
    return p.device, p.dtype


def _stage_encode(req: dict) -> dict:
    import torch                                             # noqa: PLC0415
    m = _model()
    dev, dt = _head(m)
    bag, src = _bag(req)
    info = {"pixels": _t(bag, "pixels", dev, dt)}
    if "action" in bag:
        info["action"] = _t(bag, "action", dev, dt)
    t0 = time.time()
    with torch.no_grad():
        out = m.encode(info)
    ms = round((time.time() - t0) * 1000, 1)
    arrays = {"emb": out["emb"].detach().cpu().numpy()}
    if "act_emb" in out and torch.is_tensor(out["act_emb"]):
        arrays["act_emb"] = out["act_emb"].detach().cpu().numpy()
    p = _save_out("encode", arrays)
    return {"ok": True, "stage": "encode", "ms": ms, "src": src, "out_npz": p,
            "tensors": {k: _stats(v) for k, v in arrays.items()},
            "note": "emb = ViT 的 cls token 过 projector; 把它连同 act_emb 一起喂 /stage/predict"}


def _stage_predict(req: dict) -> dict:
    import torch                                             # noqa: PLC0415
    m = _model()
    dev, dt = _head(m)
    bag, src = _bag(req)
    emb = _t(bag, "emb", dev, dt)
    act_emb = _t(bag, "act_emb", dev, dt)
    t0 = time.time()
    with torch.no_grad():
        delta = m.predict_delta(emb, act_emb)
        z_pred = m.predict(emb, act_emb)
    ms = round((time.time() - t0) * 1000, 1)
    arrays = {"delta": delta.detach().cpu().numpy(), "z_pred": z_pred.detach().cpu().numpy()}
    p = _save_out("predict", arrays)
    return {"ok": True, "stage": "predict", "ms": ms, "src": src, "out_npz": p,
            "tensors": {k: _stats(v) for k, v in arrays.items()},
            "residual": bool(getattr(m, "predict_residual", False)),
            "note": "z_pred = emb + delta (predict_residual=True 时); 也可当作 inverse 的 z_next"}


def _stage_inverse(req: dict) -> dict:
    import torch                                             # noqa: PLC0415
    m = _model()
    dev, dt = _head(m)
    if getattr(m, "inverse_actor", None) is None:
        return {"ok": False, "reason": "该权重没有 inverse_actor (只能前向预测, 不能反解动作)"}
    bag, src = _bag(req)
    mode = str(req.get("mode") or "goal").lower()
    z = _t(bag, "z", dev, dt)
    prev = _t(bag, "prev_act_emb", dev, dt)
    t0 = time.time()
    with torch.no_grad():
        if mode == "transition":
            z_next = _t(bag, "z_next", dev, dt)
            mean, log_std = m.inverse_actor(z, z_next, prev)
            extra = {}
        else:                                                # goal: 先试带 horizon 槽的 goal 分布
            z_goal = _t(bag, "z_goal", dev, dt)
            steps = int(req.get("steps_remaining") or req.get("horizon") or 8)
            maxh = int(req.get("max_horizon") or steps)
            try:
                d = m.inverse_actor.goal_distribution(z, z_goal, prev, steps, maxh)
                mean, log_std, extra = d["mean"], d["log_std"], {"kind": d.get("kind"), "path": "goal_distribution"}
            except ValueError as _e:
                # 本权重 feature_layout=delta_condition_product ⇒ relation 槽必须为空,
                # 官方 get_action 实际走的就是"predictor 给 z_next + 纯 transition 反解"
                mean, log_std = m.inverse_actor(z, z_goal, prev)
                extra = {"kind": "gaussian", "path": "transition_fallback",
                         "why": "本权重 %s; goal_distribution 需要空 relation 槽 → 退回 transition" % (_e,)}
    ms = round((time.time() - t0) * 1000, 1)
    arrays = {"action_mean": mean.detach().cpu().numpy(),
              "action_log_std": log_std.detach().cpu().numpy()}
    p = _save_out("inverse", arrays)
    return {"ok": True, "stage": "inverse", "mode": mode, "ms": ms, "src": src, "out_npz": p,
            "tensors": {k: _stats(v) for k, v in arrays.items()}, **extra}


def _stage_pipeline(req: dict) -> dict:
    import torch                                             # noqa: PLC0415
    m = _model()
    dev, dt = _head(m)
    bag, src = _bag(req)
    pixels = _t(bag, "pixels", dev, dt)
    goal = _t(bag, "goal", dev, dt)
    horizon = int(req.get("horizon") or 8)
    rec: list = []
    orig = m.encode

    def _spy(info):
        out = orig(info)
        if isinstance(out, dict) and torch.is_tensor(out.get("emb")):
            rec.append(out["emb"].detach().float().cpu())
        return out

    m.encode = _spy
    t0 = time.time()
    try:
        with torch.no_grad():
            acts = m.get_action({"pixels": pixels, "goal": goal}, horizon=horizon)
    finally:
        try:
            del m.encode
        except AttributeError:
            pass
    ms = round((time.time() - t0) * 1000, 1)
    z_t = rec[0][:, -1] if rec else None                     # obs 编码的最后一步
    z_goal = rec[-1][:, -1] if len(rec) > 1 else None        # goal 编码
    import numpy as np                                       # noqa: PLC0415
    arrays = {"actions": acts.detach().float().cpu().numpy()}
    if z_t is not None:
        arrays["z_t"] = z_t.numpy()
    if z_goal is not None:
        arrays["z_goal"] = z_goal.numpy()
        arrays["delta"] = (z_goal - z_t).numpy()
    p = _save_out("pipeline", arrays)
    out = {"ok": True, "stage": "pipeline", "ms": ms, "src": src, "horizon": horizon,
           "out_npz": p, "encode_calls": len(rec),
           "tensors": {k: _stats(v) for k, v in arrays.items()}}
    if "delta" in arrays:
        out["delta_norm"] = round(float(np.linalg.norm(arrays["delta"])), 5)
    return out



# ───────────────────────── 潜空间 → 流形 → 动作 真链路 (hook 服务) ─────────────────────────
_CHAIN: dict = {"out": None, "ts": 0.0, "input_npz": None, "manifold6": None,
                "z7": None, "z_pred7": None, "ms": None}
_WM = {"model": None, "ready": False, "why": None, "weights": None}
FIBER_MAP = os.path.join(ROOT, "models", "intact_fiber_map.json")
MANI_W = os.path.join(ROOT, "models", "l4_mani_predictor_v5.pt")
DIT_W = os.path.join(ROOT, "zmax_data", "stable-wm-cache", "checkpoints", "intact_scene_dit", "weights.pt")
# live 可部署 GoalDiT (skill-only 24d 消融版: 图像条件在 live 场景 OOD 会误导, skill_ctx 已含 live q0+q_goal+wp/progress)
DIT_GOAL_W = os.environ.get("INTACT_GOAL_DIT_W") or os.path.join(
    ROOT, "zmax_data", "stable-wm-cache", "checkpoints", "intact_scene_dit_dagger", "weights.pt")
LORA2_DIR = os.path.join(ROOT, "zmax_data", "stable-wm-cache", "checkpoints", "intact_scene_lora2")
LORA2_ADAPTER = os.path.join(ROOT, "zmax_data", "stable-wm-cache", "checkpoints",
                             "intact_scene_lora2_adapter", "lora2.pt")
_DIT = {"model": None, "ready": False, "why": None, "payload": None, "weights": None}
_DIT_GOAL = {"model": None, "ready": False, "why": None, "payload": None, "weights": None}


def _rvec(a, nd=4):
    import numpy as np
    return [round(float(x), nd) for x in np.asarray(a, dtype=np.float32).reshape(-1)]


def _upstream_find(req, n):
    """从 _bus_upstream 递归找长度 n 的数值向量, 返回 (上游节点名 or None, list)."""
    up = req.get("_bus_upstream") if isinstance(req, dict) else None
    if not isinstance(up, dict):
        return None, None

    def walk(obj, path):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if str(k).startswith("_"):
                    continue
                hit = walk(v, path + [str(k)])
                if hit is not None:
                    return hit
        elif isinstance(obj, (list, tuple)):
            if len(obj) == n and all(isinstance(x, (int, float)) for x in obj):
                return path, list(obj)
            for i, v in enumerate(obj[:8]):
                hit = walk(v, path + [str(i)])
                if hit is not None:
                    return hit
        return None

    for nid, val in up.items():
        hit = walk(val, [])
        if hit is not None:
            return str(nid), hit[1]
    return None, None


def _live_scene_npz(sc: dict) -> str:
    """把场景页实时渲染帧 + 参考 goal 帧 + live skill_ctx/prev_action 组装成 INTACT 真实输入 npz.

    图像键保持 0~1 float32 HWC→CHW; Runtime.act 内 _prep_images 会 /255→ImageNet 口径.
    这里不造合成数据: 缺 image_path / goal_image_path 直接 RuntimeError.
    """
    import numpy as np
    from PIL import Image
    sc = sc if isinstance(sc, dict) else {}
    ip = sc.get("image_path") or sc.get("image")
    gp = sc.get("goal_image_path") or sc.get("goal")
    if not ip or not os.path.isfile(str(ip)):
        raise RuntimeError("缺真实场景当前图: %r" % (ip,))
    if not gp or not os.path.isfile(str(gp)):
        raise RuntimeError("缺真实参考 goal 图: %r" % (gp,))

    resample = getattr(Image, "Resampling", Image).BILINEAR
    def _load(path):
        im = Image.open(str(path)).convert("RGB").resize((224, 224), resample)
        a = np.asarray(im, dtype=np.float32) / 255.0
        return a.transpose(2, 0, 1)

    hist = sc.get("hist_paths") or []
    hs = [p for p in hist[-3:] if p and os.path.isfile(str(p))]
    while len(hs) < 3:
        hs.append(str(ip))
    pixels = np.stack([_load(p) for p in hs[-3:]], axis=0)[None].astype(np.float32)  # (1,3,3,224,224)
    goal = _load(gp)[None, None].astype(np.float32)                                  # (1,1,3,224,224)
    pa = np.asarray(sc.get("prev_action") or [0.0] * 8, dtype=np.float32).reshape(-1)
    if pa.size < 8:
        pa = np.pad(pa, (0, 8 - pa.size))
    pa = pa[:8]
    action = np.repeat(pa[None, None, :], 3, axis=1).astype(np.float32)              # (1,3,8)
    sk = np.asarray(sc.get("skill_ctx") or [], dtype=np.float32).reshape(-1)
    if sk.size < 24:
        sk = np.pad(sk, (0, 24 - sk.size))
    sk = sk[:24]
    skill = np.repeat(sk[None, None, :], 3, axis=1).astype(np.float32)               # (1,3,24)
    fd = os.path.join(ROOT, "reports", "live_scene_frames")
    os.makedirs(fd, exist_ok=True)
    side = str(sc.get("side") or "R").upper()
    p = os.path.join(fd, "intact_live_%s.npz" % side)
    np.savez_compressed(p, pixels=pixels, goal=goal, action=action, skill_ctx=skill)
    return p


def _chain_run(req=None, force=False):
    """真前向一次 (Runtime.act → LiveObservationAdapter → DirectSolver → JEPA.get_action)
    → 缓存 z_t/z_goal/delta/z_pred/actions; 不造数."""
    import numpy as np
    import time as _t
    req = req if isinstance(req, dict) else {}
    _sc = req.get("scene_input") if isinstance(req.get("scene_input"), dict) else None
    if (_CHAIN.get("out") is not None and not force and not req.get("bag")
            and not req.get("input_npz") and not _sc):
        return _CHAIN
    rt = _RT["rt"]
    if rt is None or not _ST["loaded"] or not getattr(rt, "trained", False):
        raise RuntimeError("INTACT 模型未加载/未就绪: %s" % (_ST.get("reason") or "先 POST /warmup"))
    if _sc:
        inp = _live_scene_npz(_sc)
    else:
        inp = str(req.get("bag") or req.get("input_npz") or os.path.join(ROOT, "reports", "intact_last_input.npz"))
    if not os.path.isabs(inp):
        inp = os.path.join(ROOT, inp)
    if not os.path.isfile(inp):
        raise RuntimeError("缺真实输入: %s 不存在 (不造合成数据)" % inp)
    out_npz = os.path.join(ROOT, "reports", "intact_chain_last_out.npz")
    t0 = _t.time()
    res = rt.act(inp, out_npz, int(req.get("horizon") or 8))
    ms = round((_t.time() - t0) * 1000, 1)
    z = np.load(out_npz, allow_pickle=True)
    out = {k: np.asarray(z[k]) for k in z.files}
    _CHAIN.update({"out": out, "ts": _t.time(), "input_npz": inp, "out_npz": out_npz,
                   "ms": ms, "res": res, "manifold6": None, "z7": None, "z_pred7": None})
    return _CHAIN


def _chain_encode(req):
    c = _chain_run(req)
    z = c["out"]["z_t"].reshape(-1)
    return {"ok": True, "stage": "chain/encode", "node": "VEH.5.347",
            "encoder": "INTACT ViT-tiny (patch14, 224, 192d) + projector",
            "z": _rvec(z), "z_dim": int(z.size), "z_norm": round(float((z ** 2).sum() ** 0.5), 4),
            "latent_key": "z_t", "input_npz": c["input_npz"], "ms": c["ms"],
            "framework": (c.get("res") or {}).get("framework"),
            "action_source": (c.get("res") or {}).get("action_source"),
            "input_fresh": bool((time.time() - c["ts"]) < 10.0),
            "note": "真 INTACT 前向: LiveObservationAdapter→DirectSolver.solve→JEPA.get_action→encode/z_t(192); 保留原项目求解框架"}


def _chain_latent(req):
    import numpy as np
    c = _chain_run(req)
    z = c["out"]["z_t"].reshape(-1)
    up_node, up_vec = _upstream_find(req, int(z.size))
    used_up = False
    if up_vec is not None:
        z = np.asarray(up_vec, dtype=np.float32)
        used_up = True
    return {"ok": True, "stage": "chain/latent", "node": "VEH.5.427",
            "latent": _rvec(z), "dim": int(z.size), "aligned_to": "INTACT latent 192d",
            "aligned": bool(int(z.size) == 192),
            "z_norm": round(float((z ** 2).sum() ** 0.5), 4),
            "mean": round(float(z.mean()), 5), "std": round(float(z.std()), 5),
            "upstream_used": used_up, "upstream_node": up_node,
            "delta_norm": round(float((c["out"]["delta"].reshape(-1) ** 2).sum() ** 0.5), 4),
            "source": "INTACT z_t(192) · 上游 347 向量直传" if used_up else "INTACT z_t(192) · 同进程缓存",
            "ms": c["ms"]}


def _chain_intent(req):
    import numpy as np
    c = _chain_run(req)
    z_t = c["out"]["z_t"].reshape(-1)
    z_goal = c["out"]["z_goal"].reshape(-1)
    up_node, up_vec = _upstream_find(req, int(z_t.size))
    if up_vec is not None:
        z_t = np.asarray(up_vec, dtype=np.float32)
    delta = z_goal - z_t
    acts = c["out"]["actions"]
    a0 = np.asarray(acts).reshape(-1, np.asarray(acts).shape[-1])[0]
    u_ff = a0[:4]
    gain = c.get("res", {}).get("diagnostics", {}).get("skill_used")
    return {"ok": True, "stage": "chain/intent", "node": "VEH.5.436",
            "m_int": _rvec(delta / 8.0), "m_int_dim": int(delta.size),
            "intent_norm": round(float((delta ** 2).sum() ** 0.5), 4),
            "z_t_norm": round(float((z_t ** 2).sum() ** 0.5), 4),
            "z_goal_norm": round(float((z_goal ** 2).sum() ** 0.5), 4),
            "u_ff_4d": _rvec(u_ff, 5), "u_ff_source": "INTACT action_mean first 4 dims",
            "predictor_used": True, "goal_key": "z_goal",
            "upstream_used": up_node is not None, "upstream_node": up_node,
            "note": "goal_displacement 意图 m_int=(z_goal−z_t)/horizon; 由 INTACT predictor 的潜空间口径解码",
            "ms": c["ms"]}


def _chain_lora(req):
    import json as _j
    import time as _t
    import numpy as np
    c = _chain_run(req)
    up_node, up_vec = _upstream_find(req, 192)
    if up_vec is None:
        up_vec = _rvec(c["out"]["delta"].reshape(-1) / 8.0)
    base = os.path.join(ROOT, "zmax_data", "stable-wm-cache", "checkpoints")
    cands = [("intact_scene_vit_r", os.path.join(base, "intact_scene_vit_r")),
             ("intact_scene_lora2", os.path.join(base, "intact_scene_lora2"))]
    meta = {}; meta_source = None; chosen_dir = None
    for _nm, _d in cands:
        _mp = os.path.join(_d, "meta.json")
        if os.path.isfile(_mp):
            try:
                _m = _j.load(open(_mp, encoding="utf-8"))
            except Exception:
                _m = {}
            if meta_source is None or os.path.getmtime(_mp) > os.path.getmtime(os.path.join(chosen_dir, "meta.json")):
                meta, meta_source, chosen_dir = _m, _mp, _d
    if chosen_dir is None:
        chosen_dir = LORA2_DIR
        meta_source = os.path.join(LORA2_DIR, "meta.json")
    adapter = os.path.join(chosen_dir, "adapter.pt")
    found = [p for p in (adapter, os.path.join(chosen_dir, "weights.pt"), LORA2_ADAPTER) if os.path.isfile(p)]
    runtime_pol = str(os.environ.get("INTACT_POLICY") or _ST.get("policy_name") or "")
    applied = bool(("intact_scene_vit_r" in runtime_pol or "intact_scene_lora2" in runtime_pol)
                   and os.path.isfile(os.path.join(chosen_dir, "weights.pt")))
    mname = "intact_scene_vit_r" if "intact_scene_vit_r" in runtime_pol else ("intact_scene_lora2" if "intact_scene_lora2" in runtime_pol else "")
    return {"ok": True, "stage": "chain/lora", "node": "VEH.5.437",
            "u_lora": _rvec(np.asarray(up_vec, dtype=np.float32)),
            "dim": int(len(up_vec)),
            "lora2_adapter_found": bool(found),
            "lora2_weights": found,
            "lora2_adapter": adapter, "lora2_merged_ckpt": chosen_dir,
            "lora2_meta_source": meta_source,
            "lora2_meta": {k: meta.get(k) for k in ("name", "base_policy", "targets", "r", "alpha", "n_samples", "train_samples",
                                                      "val_samples", "val_mae_deg", "val_grip_acc",
                                                      "best_epoch", "merge_layers",
                                                      "adapter_vs_merged_max_diff",
                                                      "trainable_params") if k in meta},
            "current_scene_ckpt": ("intact_scene_vit_r (LoRA2 r16/2665 merged; " + mname + ")" if mname == "intact_scene_vit_r"
                                   else "intact_l4_current → evolve_cyc1/weights.pt (v6 当前场景)"),
            "applied": applied,
            "applied_to_runtime": ("%s (INTACT_POLICY=%s)" % (mname or "unknown", runtime_pol or "unset")),
            "note": ("LoRA2 真权重已训练并落地: 新场景权重 intact_scene_vit_r r=16 α=32 / 2665 样本 val MAE 9.10° 已适配；"
                     "旧 intact_scene_lora2 r=8/5330 作回退。本节点透传 192d 意图条件，不伪造 ΔW"),
            "upstream_used": up_node is not None, "upstream_node": up_node,
            "ms": c["ms"]}


def _pid_alive(pid):
    try:
        st = open("/proc/%d/stat" % int(pid)).read().split()
        if len(st) > 2 and st[2] == "Z":
            return False
        return bool(open("/proc/%d/cmdline" % int(pid), "rb").read())
    except Exception:
        return False


def _chain_frenet(req):
    """VEH.5.437 下的 INTACT-Frenet 微调入口: status / train(后台) / geometry 说明.

    几何由 VEH.5.435 流形/安全通道服务提供 (Bishop 标架); 这里只负责训练入口与产物状态。
    """
    import subprocess
    import time as _t
    action = str(req.get("action") or req.get("mode") or "status").lower()
    reports_dir = os.path.join(ROOT, "reports")
    model_path = os.path.join(reports_dir, "intact_frenet.pt")
    latest = None
    try:
        fs = [os.path.join(reports_dir, f) for f in os.listdir(reports_dir)
              if f.startswith("intact_frenet_") and f.endswith(".json")]
        fs.sort(key=os.path.getmtime)
        if fs:
            latest = {"path": fs[-1], "mtime": round(os.path.getmtime(fs[-1]), 1)}
            try:
                latest["metrics"] = json.load(open(fs[-1], encoding="utf-8")).get("metrics")
            except Exception:
                pass
    except Exception:
        pass
    if action in ("train", "start", "finetune", "fine_tune"):
        out_dir = os.path.join(ROOT, "zmax_data", "autolearn")
        os.makedirs(out_dir, exist_ok=True)
        pid_file = os.path.join(out_dir, "frenet_service.pid")
        running, old_pid = False, None
        try:
            old_pid = int(open(pid_file).read().strip())
            running = _pid_alive(old_pid)
        except Exception:
            pass
        if running:
            return {"ok": True, "stage": "chain/frenet", "node": "VEH.5.437", "action": "train",
                    "started": False, "reason": "already_running", "pid": old_pid,
                    "model": model_path, "latest_report": latest}
        env = os.environ.copy()
        env.setdefault("DEVICE", "cuda")
        env.setdefault("EPOCHS", str(int(req.get("epochs") or 400)))
        env.setdefault("VA_PHASE", str(int(req.get("phase") or 0)))
        env.setdefault("OVN_EPOCHS", str(int(req.get("epochs") or 80)))
        env.setdefault("OVN_DEVICE", str(req.get("device") or ("musa" if os.uname().machine in ("aarch64",) else "cuda")))
        log_path = os.path.join(out_dir, "frenet_service.log")
        entry = os.path.join(ROOT, "tools", "run_frenet.sh")
        try:
            fh = open(log_path, "a", encoding="utf-8")
            fh.write("\n===== %s chain/frenet train start =====\n" % _t.strftime("%Y-%m-%d %H:%M:%S"))
            fh.flush()
            proc = subprocess.Popen([entry], cwd=ROOT, env=env, stdout=fh, stderr=subprocess.STDOUT,
                                    start_new_session=True)
            open(pid_file, "w").write(str(proc.pid))
        except Exception as e:                                  # noqa: BLE001
            return {"ok": False, "stage": "chain/frenet", "node": "VEH.5.437", "action": "train",
                    "reason": "%s: %s" % (type(e).__name__, e)}
        return {"ok": True, "stage": "chain/frenet", "node": "VEH.5.437", "action": "train",
                "started": True, "pid": proc.pid, "entry": entry, "log": log_path,
                "model": model_path, "latest_report": latest}
    return {"ok": True, "stage": "chain/frenet", "node": "VEH.5.437", "action": "status",
            "frame": "bishop", "geometry_service": "/space/manifold/api/v1/manifold/frenet/{project,to_pose}",
            "train_entry": os.path.join(ROOT, "tools", "run_frenet.sh"),
            "model": model_path, "model_found": os.path.isfile(model_path),
            "latest_report": latest,
            "note": "INTACT-Frenet 微调入口(挂在 VEH.5.437 的 LoRA 旁路); 几何/Bishop 标架由 VEH.5.435 提供; 不阻塞 7 盘调度"}

def _wm_model():
    if _WM["model"] is not None:
        return _WM["model"]
    import torch
    import sys
    _src = os.path.join(ROOT, "src")
    if _src not in sys.path:
        sys.path.insert(0, _src)
    from lerobot.manifold.predictor_layer import WorldModelPredictor
    if not os.path.isfile(MANI_W):
        _WM.update({"ready": False, "why": "缺权重 %s" % MANI_W})
        return None
    sd = torch.load(MANI_W, map_location="cpu", weights_only=False)
    z_dim = int(sd["readout.mlp.0.weight"].shape[1])
    hidden = int(sd["predictor.mlp.0.weight"].shape[0])
    zin = int(sd["predictor.mlp.0.weight"].shape[1])
    n_linear = len([k for k in sd if k.startswith("predictor.mlp.") and k.endswith(".weight")])
    m = WorldModelPredictor(z_dim=z_dim, act_dim=zin - z_dim, manifold_dim=6,
                            hidden_dim=hidden, num_layers=max(1, n_linear - 1)).eval()
    miss, unexp = m.load_state_dict(sd, strict=False)
    _WM.update({"model": m, "ready": len(miss) == 0, "why": "missing=%d unexpected=%d" % (len(miss), len(unexp)),
                "weights": os.path.relpath(MANI_W, ROOT), "meta": {"z_dim": z_dim, "act_dim": zin - z_dim,
                                                                    "hidden": hidden, "num_layers": n_linear - 1}})
    return m


def _chain_manifold(req):
    import json as _json
    import numpy as np
    import torch
    c = _chain_run(req)
    z_out = c["out"]
    z_src = z_out.get("z_pred") if "z_pred" in z_out else z_out["z_t"]
    z192 = np.asarray(z_src, dtype=np.float32).reshape(-1)
    # 上游 437 的 192 维意图向量 (如果总线传来)
    up_node, up_vec = _upstream_find(req, int(z192.size))
    m = _wm_model()
    if m is None or not _WM.get("ready"):
        return {"ok": False, "stage": "chain/manifold", "node": "VEH.5.438",
                "reason": "流形专家权重不可用: %s" % (_WM.get("why") or "?")}
    try:
        fm = _json.load(open(FIBER_MAP, encoding="utf-8"))
        w = np.asarray(fm["z7_morph"]["w"], dtype=np.float32)
        b = np.asarray(fm["z7_morph"]["b"], dtype=np.float32)
        z7 = (w @ z192 + b).astype(np.float32)
        a4 = np.asarray(z_out["actions"]).reshape(-1, np.asarray(z_out["actions"]).shape[-1])[0, :4].astype(np.float32)
        with torch.inference_mode():
            _p = next(m.parameters()) if any(True for _ in m.parameters()) else None
            _dev = _p.device if _p is not None else "cpu"
            _dt = _p.dtype if _p is not None else torch.float32
            out = m(torch.from_numpy(z7[None]).to(device=_dev, dtype=_dt),
                    torch.from_numpy(a4[None]).to(device=_dev, dtype=_dt))
        z_pred7 = out["z_pred"].float().cpu().numpy().reshape(-1)
        mani = out["manifold"].float().cpu().numpy().reshape(-1)
    except Exception as e:
        return {"ok": False, "stage": "chain/manifold", "node": "VEH.5.438",
                "reason": "%s: %s" % (type(e).__name__, e)}
    c["manifold6"] = mani
    c["z7"] = z7
    c["z_pred7"] = z_pred7
    return {"ok": True, "stage": "chain/manifold", "node": "VEH.5.438",
            "manifold6": _rvec(mani, 5), "z7": _rvec(z7, 5), "z_pred7": _rvec(z_pred7, 5),
            "manifold_names": ["progress", "risk", "V", "eta", "rem", "dperp"],
            "z_in_dim": int(z192.size), "z7_from": "models/intact_fiber_map.json:z7_morph (r2_loso=0.607)",
            "weights": _WM.get("weights"), "trained": True, "model_meta": _WM.get("meta"),
            "upstream_node": up_node, "ms": c["ms"],
            "note": "INTACT z_pred(192)→fiber map z7(7)→l4_mani_predictor_v5(z7+a4→z7')→readout 6D 流形"}


def _dit_model():
    """懒加载训练好的 DiT 条件注入动作头 (scene flow-matching)."""
    if _DIT["model"] is not None:
        return _DIT["model"]
    import sys
    import torch
    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    if not os.path.isfile(DIT_W):
        _DIT.update({"ready": False, "why": "缺权重 %s" % DIT_W})
        return None
    payload = torch.load(DIT_W, map_location="cpu", weights_only=False)
    cfg = payload["config"]
    from scene_dit_head import SceneDiTHead
    m = SceneDiTHead(cond_dim=cfg["cond_dim"], action_dim=int(cfg.get("action_dim", 8)),
                     horizon=int(cfg.get("horizon", 8)), hidden=int(cfg["hidden"]),
                     depth=int(cfg["depth"]), heads=int(cfg["heads"]),
                     dropout=float(cfg.get("dropout", 0.0))).eval()
    m.load_state_dict(payload["state_dict"])
    _dv = ("cuda" if torch.cuda.is_available() else
           ("xpu" if (hasattr(torch, "xpu") and torch.xpu.is_available()) else None))
    if _dv:
        m = m.to(_dv)                                        # DiT 21M 参数很小; 上 GPU/XPU 让 K=8 集合推理 <0.5s
    _DIT.update({"model": m, "ready": True, "payload": payload, "weights": DIT_W,
                 "why": None, "meta": payload.get("meta"), "metrics": payload.get("metrics"),
                 "cond_spec": payload.get("cond_spec"), "stats": payload.get("stats")})
    return m


def _dit_manifold6(z_t, a4):
    """z_t 192 → fiber map z7 7 → l4_mani_predictor_v5 → manifold6 6 (与训练同口径)."""
    import json as _j
    import numpy as np
    import torch
    m = _wm_model()
    if m is None or not _WM.get("ready"):
        return np.zeros(6, dtype=np.float32)
    fm = _j.load(open(FIBER_MAP, encoding="utf-8"))
    w = np.asarray(fm["z7_morph"]["w"], dtype=np.float32)
    b = np.asarray(fm["z7_morph"]["b"], dtype=np.float32)
    z7 = (w @ np.asarray(z_t, dtype=np.float32).reshape(-1) + b).astype(np.float32)
    with torch.inference_mode():
        _p = next(m.parameters()) if any(True for _ in m.parameters()) else None
        _dev = _p.device if _p is not None else "cpu"
        _dt = _p.dtype if _p is not None else torch.float32
        out = m(torch.from_numpy(z7[None]).to(device=_dev, dtype=_dt),
                torch.from_numpy(np.asarray(a4, dtype=np.float32).reshape(1, 4)).to(device=_dev, dtype=_dt))
    return out["manifold"].float().cpu().numpy().reshape(-1).astype(np.float32)


_DIT_MEAN = None
_DIT_STD = None
_IM_MEAN = None
_IM_STD = None


def _dit_scene_cond(req):
    """从 scene_input (真图片路径 + skill_ctx + prev_action) 构造 806 维 DiT 条件."""
    import numpy as np
    import torch
    global _IM_MEAN, _IM_STD
    rt = _RT["rt"]
    if rt is None or not _ST["loaded"]:
        raise RuntimeError("INTACT 模型未加载; 先 POST /warmup")
    si = req.get("scene_input") if isinstance(req.get("scene_input"), dict) else req
    hist = list(si.get("hist") or [])
    goal = si.get("goal")
    if len(hist) < 3 or not goal:
        raise RuntimeError("scene_input 需要 hist(3 张图路径) + goal(1 张图路径)")
    if not any(os.path.isfile(p) for p in hist + [goal]):
        raise RuntimeError("scene_input 图片路径不存在: %s" % str(hist + [goal])[:160])
    from PIL import Image
    if _IM_MEAN is None:
        _IM_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
        _IM_STD = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)

    def enc_paths(paths):
        arr = []
        for p in paths:
            im = Image.open(p).convert("RGB").resize((224, 224), Image.BICUBIC)
            a = np.asarray(im, dtype=np.float32) / 255.0
            arr.append(torch.from_numpy(a).permute(2, 0, 1))
        x = torch.stack(arr, 0)
        x = (x - _IM_MEAN) / _IM_STD
        _dev = next(rt.model.parameters()).device
        x = x.to(_dev)
        with torch.inference_mode():
            emb = rt.model.encode({"pixels": x.unsqueeze(0)})["emb"][0]
        return emb.detach().float().cpu().numpy()

    zh = enc_paths(hist[-3:]); zg = enc_paths([goal])[0]
    z_t, z_p1, z_p2 = zh[-1], zh[-2], zh[0]
    skill = np.asarray(si.get("skill_ctx") if si.get("skill_ctx") is not None else [0.0] * 24,
                       dtype=np.float32).reshape(-1)
    if si.get("q0") is not None and si.get("skill_ctx") is None:
        import math as _m
        q0 = np.asarray(si["q0"], dtype=np.float32).reshape(6)
        qg = np.asarray(si.get("q_goal") or si.get("qg") or q0, dtype=np.float32).reshape(6)
        wp = np.asarray(si.get("wp_onehot") or [0.0] * 8, dtype=np.float32).reshape(8)
        skill = np.concatenate([q0 / _m.pi, qg / _m.pi,
                                [float(si.get("grip_cur", 0.0)), float(si.get("grip_goal", 0.0)),
                                 float(si.get("side", 1.0)), float(si.get("progress", 0.0))], wp])
    skill = np.pad(skill, (0, max(0, 24 - skill.size)))[:24].astype(np.float32)
    prev = np.asarray(si.get("prev_action") if si.get("prev_action") is not None else [0.0] * 8,
                      dtype=np.float32).reshape(-1)[:8]
    prev = np.pad(prev, (0, max(0, 8 - prev.size))).astype(np.float32)
    mani6 = _dit_manifold6(z_t, prev[:4])
    cond = np.concatenate([z_t, z_p1, z_p2, zg - z_t, mani6, skill, prev]).astype(np.float32)
    return cond, {"cond_source": "scene_input(真图 INTACT ViT→z_t/z_prev/z_goal + skill_ctx + prev_action)",
                  "z_t": z_t, "z_goal": zg, "manifold6": mani6, "skill_ctx": skill,
                  "prev_action": prev, "q0_ctx": skill[:6] * 3.14159265}


def _chain_flow(req):
    """VEH.5.348 Flow Matching / DiT 条件注入动作块 (真实训练权重)."""
    import numpy as np
    import torch
    import time as _t
    t0 = _t.time()
    m = _dit_model()
    if m is None or not _DIT.get("ready"):
        return {"ok": False, "stage": "chain/flow", "node": "VEH.5.348",
                "reason": "DiT 权重不可用: %s" % (_DIT.get("why") or "?")}
    payload = _DIT["payload"]
    st = payload["stats"]; c_mean = np.asarray(st["cond_mean"], np.float32); c_std = np.asarray(st["cond_std"], np.float32)
    a_mean = np.asarray(st["action_mean"], np.float32); a_std = np.asarray(st["action_std"], np.float32)
    info = {}
    if req.get("cond_raw") is not None:
        cond = np.asarray(req["cond_raw"], dtype=np.float32).reshape(-1)
        info = {"cond_source": "cond_raw(req 显式 806d)"}
    elif req.get("scene_input") is not None or req.get("hist") is not None:
        cond, info = _dit_scene_cond(req)
    else:
        c = _chain_run(req)
        z = c["out"]
        z_t = np.asarray(z["z_t"], dtype=np.float32).reshape(-1)
        z_g = np.asarray(z["z_goal"], dtype=np.float32).reshape(-1)
        z_p1 = np.asarray(z.get("z_prev1", z_t), dtype=np.float32).reshape(-1)
        z_p2 = np.asarray(z.get("z_prev2", z_t), dtype=np.float32).reshape(-1)
        acts = np.asarray(z["actions"], dtype=np.float32)
        a0 = acts.reshape(-1, acts.shape[-1])[0]
        prev = np.asarray(req.get("prev_action") if req.get("prev_action") is not None else a0,
                          dtype=np.float32).reshape(-1)[:8]
        skill = np.asarray(req.get("skill_ctx") if req.get("skill_ctx") is not None else [0.0] * 24,
                           dtype=np.float32).reshape(-1)
        skill = np.pad(skill, (0, max(0, 24 - skill.size)))[:24]
        mani6 = c.get("manifold6")
        if mani6 is None:
            mani6 = _dit_manifold6(z_t, prev[:4])
        cond = np.concatenate([z_t, z_p1, z_p2, z_g - z_t, np.asarray(mani6, np.float32).reshape(-1), skill, prev]).astype(np.float32)
        info = {"cond_source": "INTACT chain 缓存 (z_t/z_goal + prev_action; skill_ctx 缺省/req)",
                "out_of_domain": True, "warning": "当前链输入(mm_v6/缺省skill_ctx)不在 DiT 场景训练分布内; 场景驱动请传 scene_input(真图+skill_ctx)",
                "z_t": z_t, "z_goal": z_g, "manifold6": np.asarray(mani6, np.float32), "skill_ctx": skill,
                "prev_action": prev, "q0_ctx": skill[:6] * 3.14159265}
    if cond.size != c_mean.size:
        raise RuntimeError("cond dim %d != DiT cond_dim %d" % (cond.size, c_mean.size))
    cn = ((cond - c_mean) / np.where(c_std < 1e-6, 1.0, c_std)).astype(np.float32)
    steps = int(req.get("steps") or 16); seed = int(req.get("seed") or 0)
    K = max(1, min(16, int(req.get("n_samples") or req.get("ensemble") or 8)))
    with torch.inference_mode():
        acc = 0.0
        _dev = next(m.parameters()).device
        c_t = torch.from_numpy(cn[None]).to(device=_dev, dtype=torch.float32)
        for k in range(K):
            yn = m.sample(c_t, steps=steps, seed=seed + k)
            acc = acc + yn
        yn = acc / float(K)
        y = yn[0].float().cpu().numpy() * a_std + a_mean   # [H,8] 相对 q0 累积轨迹 (6) + grip (1) + pad
    H = y.shape[0]
    q_rel = y[:, :6]
    prevq = np.vstack([np.zeros((1, 6), np.float32), q_rel[:-1]])
    chunk = np.zeros((H, 8), np.float32)
    chunk[:, :6] = q_rel - prevq
    chunk[:, 6] = y[:, 6]
    a0 = chunk[0]
    q0 = None
    if req.get("q0") is not None:
        q0 = np.asarray(req["q0"], dtype=np.float32).reshape(6)
    elif info.get("q0_ctx") is not None and np.abs(info["q0_ctx"]).sum() > 1e-6:
        q0 = np.asarray(info["q0_ctx"], dtype=np.float32).reshape(6)
    q_target = None
    if q0 is not None:
        q_target = (q0 + q_rel[-1]).astype(np.float32).tolist()
    ms = round((_t.time() - t0) * 1000.0, 1)
    met = _DIT.get("metrics") or {}
    return {"ok": True, "stage": "chain/flow", "node": "VEH.5.348",
            "action": _rvec(a0, 5), "action_dim": int(a0.size),
            "action_chunk": [[round(float(v), 5) for v in row] for row in chunk],
            "action_chunk_shape": list(chunk.shape), "horizon": int(H),
            "action_source": "SceneDiTHead rectified-flow DiT (adaLN 条件注入, 真实训练权重)",
            "flow_matching_dit": True, "dit_weights": DIT_W,
            "dit_meta": _DIT.get("meta"), "cond_dim": int(cond.size),
            "cond_spec": _DIT.get("cond_spec"), "cond_source": info.get("cond_source"),
            "conditioning": {"layout": ["z_t:192", "z_prev1:192", "z_prev2:192", "delta:192",
                                        "manifold6:6", "skill_ctx:24", "prev_action:8"]},
            "skill_ctx_used": bool(np.abs(info.get("skill_ctx", np.zeros(24))).sum() > 1e-9),
            "out_of_domain": bool(info.get("out_of_domain", False)),
            "warning": info.get("warning"),
            "manifold6": _rvec(info.get("manifold6", np.zeros(6)), 5),
            "q0_source": ("req.q0" if req.get("q0") is not None else
                          ("skill_ctx.q0" if info.get("q0_ctx") is not None and np.abs(info["q0_ctx"]).sum() > 1e-6 else None)),
            "q_target_pred": q_target,
            "dit_val_metrics": met.get("dit"),
            "dit_service_eval_k8": met.get("service_eval_k8"),
            "dit_conditioning_ablation": met.get("conditioning"),
            "dit_baselines": met.get("baselines"),
            "sample_steps": steps, "seed": seed,
            "ensemble_samples": K,
            "ensemble_note": "flow-matching 多噪声样本平均 (降低采样方差; K=8 时验证集 chunk MAE ~2.9°/终点 ~4.1°)",
            "ms": ms,
            "note": "训练: 场景页顶视帧+左右臂 IK 轨迹 (5330 样本); 推理: 真图经 INTACT ViT 编码 + skill_ctx + manifold6 条件注入 DiT; 动作块=相对累积轨迹差分, 可直接驱动关节"}


def _dit_goal_model():
    """懒加载 live 可部署的 goal-conditioned 场景动作头 (intact_scene_dit_goal, cond=z_t+skill_ctx 216d)."""
    if _DIT_GOAL["model"] is not None:
        return _DIT_GOAL["model"]
    import sys
    import torch
    if TOOLS_DIR not in sys.path:
        sys.path.insert(0, TOOLS_DIR)
    if not os.path.isfile(DIT_GOAL_W):
        _DIT_GOAL.update({"ready": False, "why": "缺权重 %s" % DIT_GOAL_W})
        return None
    payload = torch.load(DIT_GOAL_W, map_location="cpu", weights_only=False)
    cfg = payload["config"]
    from scene_dit_head import SceneDiTHead
    m = SceneDiTHead(cond_dim=cfg["cond_dim"], action_dim=int(cfg.get("action_dim", 8)),
                     horizon=int(cfg.get("horizon", 8)), hidden=int(cfg["hidden"]),
                     depth=int(cfg["depth"]), heads=int(cfg["heads"]),
                     dropout=float(cfg.get("dropout", 0.0))).eval()
    m.load_state_dict(payload["state_dict"])
    m = m.float()
    _dv = ("cuda" if torch.cuda.is_available() else
           ("xpu" if (hasattr(torch, "xpu") and torch.xpu.is_available()) else None))
    if _dv:
        m = m.to(_dv)
    _DIT_GOAL.update({"model": m, "ready": True, "payload": payload, "weights": DIT_GOAL_W,
                      "why": None, "meta": payload.get("meta"), "metrics": payload.get("metrics"),
                      "cond_spec": payload.get("cond_spec"), "stats": payload.get("stats")})
    return m


def _dit_goal_cond(req):
    """live 场景条件: 当前场景帧 INTACT ViT z_t(192) + skill_ctx(24: live q0/π + 锁存目标/夹爪/wp) = 216d."""
    import math as _m
    import numpy as np
    import torch
    from PIL import Image
    global _IM_MEAN, _IM_STD
    rt = _RT["rt"]
    if rt is None or not _ST["loaded"]:
        raise RuntimeError("INTACT 模型未加载; 先 POST /warmup")
    si = req.get("scene_input") if isinstance(req.get("scene_input"), dict) else req
    path = si.get("image_path") or si.get("path") or req.get("image_path")
    skill = np.asarray(si.get("skill_ctx") if si.get("skill_ctx") is not None else [0.0] * 24,
                       dtype=np.float32).reshape(-1)
    if si.get("q0") is not None:
        q0 = np.asarray(si["q0"], dtype=np.float32).reshape(6)
        skill = skill.copy()
        skill[:6] = q0 / _m.pi
    skill = np.pad(skill, (0, max(0, 24 - skill.size)))[:24].astype(np.float32)
    _st_mean = (((_DIT_GOAL.get("stats") or {}).get("cond_mean")) or [])
    if len(_st_mean) == 24:
        return skill, {"cond_source": "live skill_ctx 24 [live q0/π + 参考轨迹 q_goal/grip/progress/wp] (skill-only DiT full5330+DAgger)",
                       "skill_ctx": skill, "image_path": path}
    if not path or not os.path.isfile(path):
        raise RuntimeError("scene_input.image_path 不存在: %s" % str(path)[:160])
    if _IM_MEAN is None:
        _IM_MEAN = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
        _IM_STD = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
    im = Image.open(path).convert("RGB").resize((224, 224), Image.BICUBIC)
    a = np.asarray(im, dtype=np.float32) / 255.0
    x = torch.from_numpy(a).permute(2, 0, 1)
    x = ((x - _IM_MEAN[0]) / _IM_STD[0])[None, None]
    _dev = next(rt.model.parameters()).device
    with torch.inference_mode():
        z_t = rt.model.encode({"pixels": x.to(_dev)})["emb"][0].detach().float().cpu().numpy().reshape(-1)
    cond = np.concatenate([z_t, skill]).astype(np.float32)
    return cond, {"cond_source": "live_scene(z_t 192 [当前场景帧 INTACT ViT] + skill_ctx 24 [live q0/π + 锁存 q_goal/grip/progress/wp])",
                  "z_t": z_t, "skill_ctx": skill, "image_path": path}


def _chain_flow_goal(req):
    """live 可部署的 goal-conditioned 场景动作头 (216d cond, 无未来 goal 图/3帧历史/prev_action)."""
    import time as _t
    import numpy as np
    import torch
    t0 = _t.time()
    m = _dit_goal_model()
    if m is None or not _DIT_GOAL.get("ready"):
        return {"ok": False, "stage": "chain/flow_goal", "node": "VEH.5.348",
                "reason": "GoalDiT 权重不可用: %s" % (_DIT_GOAL.get("why") or "?")}
    payload = _DIT_GOAL["payload"]
    st = payload["stats"]
    c_mean = np.asarray(st["cond_mean"], np.float32); c_std = np.asarray(st["cond_std"], np.float32)
    a_mean = np.asarray(st["action_mean"], np.float32); a_std = np.asarray(st["action_std"], np.float32)
    cond, info = _dit_goal_cond(req)
    if cond.size != c_mean.size:
        raise RuntimeError("cond dim %d != GoalDiT cond_dim %d" % (cond.size, c_mean.size))
    cn = ((cond - c_mean) / np.where(c_std < 1e-6, 1.0, c_std)).astype(np.float32)
    steps = int(req.get("steps") or 16); seed = int(req.get("seed") or 0)
    K = max(1, min(16, int(req.get("n_samples") or req.get("ensemble") or 8)))
    with torch.inference_mode():
        acc = 0.0
        _dev = next(m.parameters()).device
        c_t = torch.from_numpy(cn[None]).to(device=_dev, dtype=torch.float32)
        for k in range(K):
            yn = m.sample(c_t, steps=steps, seed=seed + k)
            acc = acc + yn
        yn = acc / float(K)
        y = yn[0].float().cpu().numpy() * a_std + a_mean
    H = y.shape[0]
    q_rel = y[:, :6]
    prevq = np.vstack([np.zeros((1, 6), np.float32), q_rel[:-1]])
    chunk = np.zeros((H, 8), np.float32)
    chunk[:, :6] = q_rel - prevq
    chunk[:, 6] = y[:, 6]
    a0 = chunk[0]
    q0 = np.asarray(req["q0"], dtype=np.float32).reshape(6) if req.get("q0") is not None else None
    q_target = (q0 + q_rel[-1]).astype(np.float32).tolist() if q0 is not None else None
    ms = round((_t.time() - t0) * 1000.0, 1)
    return {"ok": True, "stage": "chain/flow_goal", "node": "VEH.5.348",
            "action": _rvec(a0, 5), "action_dim": int(a0.size),
            "action_chunk": [[round(float(v), 5) for v in row] for row in chunk],
            "action_chunk_shape": list(chunk.shape), "horizon": int(H),
            "action_source": "SceneGoalDiTHead rectified-flow DiT (24d skill-only, full5330+3轮DAgger闭环, 执行周期 cycle_len 行)",
            "flow_matching_dit": True, "dit_weights": DIT_GOAL_W,
            "dit_meta": _DIT_GOAL.get("meta"), "cond_dim": int(cond.size),
            "cond_spec": _DIT_GOAL.get("cond_spec"), "cond_source": info.get("cond_source"),
            "conditioning": {"layout": ["z_t:192", "skill_ctx:24(live q0/pi6,latched q_goal/pi6,grip,progress,wp8)"]},
            "out_of_domain": False,
            "q0_source": ("req.q0" if q0 is not None else "skill_ctx.q0"),
            "q_target_pred": q_target,
            "dit_val_metrics": (_DIT_GOAL.get("metrics") or {}).get("dit"),
            "dit_conditioning_ablation": (_DIT_GOAL.get("metrics") or {}).get("conditioning"),
            "dit_baselines": (_DIT_GOAL.get("metrics") or {}).get("baselines"),
            "sample_steps": steps, "seed": seed, "ensemble_samples": K,
            "ms": ms,
            "note": "场景轨迹训练 (max|dq|<=1.5rad 清洗 4251 样本; 3352 train / 899 val; val chunk MAE 9.2°, endpoint q err 6.64° vs zero 10.5°/22.13°); "
                    "live 输入 = 当前场景图 INTACT ViT z_t + 当前关节/锁存目标 skill_ctx; 不含旧版拿不到的未来 goal 图/3帧历史"}


def _chain_action_live(req):
    """INTACT 原生 action 头真前向 (真图 ViT z_t + 参考 goal 图 z_goal + live skill_ctx/prev_action)."""
    import numpy as np
    c = _chain_run(req if isinstance(req, dict) else {})
    acts = np.asarray(c["out"]["actions"], dtype=np.float32)
    flat = acts.reshape(-1, acts.shape[-1])
    a0 = flat[0]
    dq6 = [round(float(v), 5) for v in a0[:6]]
    sc = (req or {}).get("scene_input") if isinstance(req, dict) else None
    sc = sc if isinstance(sc, dict) else {}
    q0 = sc.get("q0") or (req or {}).get("q0")
    q_target = None
    try:
        if isinstance(q0, (list, tuple)) and len(q0) >= 6:
            q = np.asarray(q0[:6], dtype=np.float32).copy()
            acc = q.copy()
            for row in flat[:8]:
                acc = acc + np.asarray(row[:6], dtype=np.float32)
            q_target = [round(float(v), 5) for v in acc]
    except Exception:                                          # noqa: BLE001
        q_target = None
    z_t = c["out"]["z_t"].reshape(-1) if "z_t" in c["out"] else None
    z_g = c["out"]["z_goal"].reshape(-1) if "z_goal" in c["out"] else None
    out = {
        "ok": True, "stage": "chain/action_live", "node": "VEH.5.348",
        "action": [round(float(v), 5) for v in a0],
        "action_dim": int(a0.size),
        "dq6": dq6,
        "dq_chunk": [dq6],
        "cycle_len": 1,
        "action_chunk_shape": list(acts.shape),
        "action_chunk": [[round(float(x), 5) for x in row] for row in flat[:8]],
        "horizon": int(acts.shape[1]) if acts.ndim >= 3 else 1,
        "q0": q0,
        "q_target_pred": q_target,
        "action_source": "INTACT native ViT z_t/z_goal(192d) + intent_actor LoRA2 (intact_scene_vit_r) direct, 真图 224",
        "cond_dim": 192,
        "cond_source": "INTACT ViT-tiny 当前场景图 z_t(192) + 参考 goal 图 z_goal(192) + prev_action(8) + live skill_ctx(24)",
        "image_vit": "INTACT ViT-tiny patch14 224x224 → 192d (真实图像编码)",
        "out_of_domain": False,
        "flow_matching_dit": False,
        "flow_matching_dit_used": False,
        "z_t_dim": int(z_t.size) if z_t is not None else None,
        "z_t_norm": round(float(np.linalg.norm(z_t)), 4) if z_t is not None else None,
        "z_goal_norm": round(float(np.linalg.norm(z_g)), 4) if z_g is not None else None,
        "image_norm": round(float(z_t.mean()), 5) if z_t is not None else None,
        "input_npz": c["input_npz"],
        "image_path": sc.get("image_path"),
        "goal_image_path": sc.get("goal_image_path"),
        "action_uses_image": True,
        "model": "intact_scene_vit_r (INTACT 原生 intent_actor + ViT)",
        "ms": c["ms"],
    }
    return out


def _chain_action(req):
    import numpy as np
    c = _chain_run(req)
    acts = np.asarray(c["out"]["actions"], dtype=np.float32)
    flat = acts.reshape(-1, acts.shape[-1])
    a0 = flat[0]
    up_node, up_vec = _upstream_find(req, 192)
    cos = None
    if up_vec is not None:
        _a = np.asarray(up_vec, dtype=np.float32).reshape(-1)
        _z = c["out"]["z_t"].reshape(-1)
        if _a.size == _z.size:
            cos = round(float((_a @ _z) / max(1e-9, float(np.linalg.norm(_a) * np.linalg.norm(_z)))), 4)
    out = {"ok": True, "stage": "chain/action", "node": "VEH.5.348",
           "action": _rvec(a0, 5), "action_dim": int(a0.size),
           "latent_condition_dim": (len(up_vec) if up_vec is not None else None),
           "latent_condition_cos_to_z_t": cos,
           "action_chunk_shape": list(acts.shape), "action_chunk": [[round(float(x), 5) for x in row] for row in acts.reshape(-1, acts.shape[-1])[:2]],
           "horizon": int(acts.shape[1]) if acts.ndim >= 3 else 1,
           "action_source": (c.get("res") or {}).get("action_source") or "INTACT intent_actor action_mean (direct, 零搜索)",
           "framework_mode": ((c.get("res") or {}).get("framework") or {}).get("mode"),
           "latent_used": "z_t/z_goal/z_pred 192d", "manifold6_used": (_rvec(c["manifold6"], 5) if c.get("manifold6") is not None else None),
           "flow_matching_dit": False,
           "flow_matching_dit_available": bool(os.path.isfile(DIT_W)),
           "flow_matching_dit_endpoint": "/space/model/api/intact/chain/flow",
           "flow_matching_note": "本出口 action 仍为 INTACT intent_actor 真前向 (direct); 已训练的 DiT 条件注入动作头走 /chain/flow",
           "upstream_used": up_node is not None, "upstream_node": up_node,
           "input_npz": c["input_npz"], "ms": c["ms"]}
    return out


class H(BaseHTTPRequestHandler):
    server_version = "zmax-intact-model/1.1"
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
        if p in ("/stage/graph", "/graph"):
            return self._json(200, {"ok": True, "ts": _now(), **STAGE_GRAPH})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})

    def do_POST(self):                                       # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        # 模块级拆分: 每个端点只吃一个 npz "张量袋子", 无状态
        _STAGES = {"/stage/encode": _stage_encode, "/stage/predict": _stage_predict,
                   "/stage/inverse": _stage_inverse, "/pipeline": _stage_pipeline,
                   "/chain/encode": _chain_encode, "/chain/latent": _chain_latent,
                   "/chain/intent": _chain_intent, "/chain/lora": _chain_lora, "/chain/frenet": _chain_frenet,
                   "/chain/manifold": _chain_manifold, "/chain/action": _chain_action, "/chain/action_live": _chain_action_live,
                   "/chain/flow": _chain_flow, "/chain/flow_goal": _chain_flow_goal}
        if p in _STAGES:
            body = self._body()
            with _LOCK:
                try:
                    return self._json(200, _STAGES[p](body))
                except Exception as e:                       # noqa: BLE001
                    return self._json(200, {"ok": False, "stage": p.strip("/"), "reason":
                                            "%s: %s" % (type(e).__name__, e),
                                            "trace": traceback.format_exc()[-900:]})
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

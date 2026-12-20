#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🧠 SmolVLA + LeWorldModel 模型服务 — 与 INTACT 服务同构的独立进程服务。

为什么独立进程 (与 INTACT 同一套理由):
  · 依赖污染只在本进程: transformers/smolvlm/mamba 只在模型进程, space_server 保持无 torch
  · 崩溃隔离: 8GB 显存被别的任务挤爆/OOM 只死本进程, 上游只收到 reason
  · 换 ckpt 只 /reset + /warmup, 不重启任何界面; 多消费方共用一份常驻权重

接口 (unix socket zmax_data/run/smolvla_model.sock; 8888 的 /space/model/api/smolvla/* 反代到这里):
  GET  /health                       {"ok":true}
  GET  /status                       加载态 / ckpt / 参数 / 显存 / 调用计数 / 延迟 / 最近错误
  GET  /stage/graph                  模块图 (每级 in/out 形状 + 源码位置)
  POST /warmup                       加载权重 (幂等), 返回 load_s / params / dims / reason
  POST /selftest                     只验权重与维度 (不跑大 forward)
  POST /sample {"episode":0,"frame":40}   从训练同域数据集取**真帧**造 bag (不造假数据)
  POST /infer {"bag": path}          按 select_action 口径 (含动作队列) 出一步动作
  POST /stage/encode                 image (+instruction) → VLM 多模态 tokens
  POST /stage/lew                    init_frame + actions → 世界模型 rollout 潜在序列
  POST /stage/policy                 embeds (+state) → 动作块 (DiT flow matching)
  POST /pipeline                     image (+state) → 动作块 + 各级中间量与耗时
  POST /reset                        释放模型

诚实口径: 未加载/没有真实输入/该 ckpt 没带世界模型 → ok=false + reason, **绝不返回假动作**。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import socket
import socketserver
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, "src"), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CKPT_DEFAULT = os.path.join(ROOT, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")
# 场景轨迹 fine-tune 的 action_model+state_encoder 叠加权重 (VLM 仍用原 ckpt);
# 路径由 SMOLVLA_SCENE_HEAD 指定, 置 "0" 关闭; 存在则 _warmup 时叠加并记录在 status.scene_head.
SCENE_HEAD_DEFAULT = os.path.join(ROOT, "zmax_data", "stable-wm-cache", "checkpoints",
                                  "smolvla_scene_head_vit_left", "action_model.pt")
DS_DEFAULT = os.path.join(ROOT, "external/lerobot-smolvla-lew/data/smolvla_peg_v8_d1")

# 中间张量袋子落内存盘 (与 INTACT 服务同一套: tmpfs, 不碰物理硬盘)
BAG_DIR = os.environ.get("ZMAX_BAG_DIR") or "/dev/shm"
BAG_PREFIX = "smolvla_bag_"
BAG_KEEP = int(os.environ.get("ZMAX_BAG_KEEP", "80"))
BAG_TTL_S = int(os.environ.get("ZMAX_BAG_TTL", "1800"))

os.environ.setdefault("HF_HOME", os.path.join(ROOT, "zmax_data", "hf"))

_LOCK = threading.Lock()            # forward 串行化 (单实例 + 动作队列是有状态的)
_P: dict = {"p": None}
_ST: dict = {
    "t0": time.time(),
    "loaded": False,
    "loading": False,
    "load_s": None,
    "reason": None,
    "device": os.environ.get("SMOLVLA_DEVICE", "cuda"),
    "ckpt": os.environ.get("SMOLVLA_CKPT") or CKPT_DEFAULT,
    "ckpt_realpath": None,
    "ckpt_bytes": None,
    "ckpt_mtime": None,
    "params_m": None,
    "dims": {},
    "calls": 0,
    "ok_calls": 0,
    "err_calls": 0,
    "last_ms": None,
    "last_ts": None,
    "last_err": None,
    "last_chunk_ms": None,
}


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _ckpt_info() -> dict:
    ck = _ST["ckpt"]
    out = {"ckpt": ck}
    try:
        real = os.path.realpath(ck)
        need = os.path.join(real, "model.safetensors")
        if os.path.isfile(need):
            out.update({"ckpt_realpath": real,
                        "ckpt_bytes": os.path.getsize(need),
                        "ckpt_mtime": time.strftime("%Y-%m-%d %H:%M:%S",
                                                    time.localtime(os.path.getmtime(need)))})
        else:
            out["ckpt_realpath"] = None
    except OSError:
        out["ckpt_realpath"] = None
    return out


def _device():
    import torch                                            # noqa: PLC0415
    want = (_ST["device"] or "cuda").lower()
    if want.startswith("cuda") and not torch.cuda.is_available():
        return "cpu"
    return want


def _vram_mb():
    try:
        import torch                                        # noqa: PLC0415
        if torch.cuda.is_available():
            return {"alloc_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
                    "peak_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
                    "free_mb": round((torch.cuda.get_device_properties(0).total_memory
                                      - torch.cuda.memory_reserved()) / 2**20, 1),
                    "total_mb": round(torch.cuda.get_device_properties(0).total_memory / 2**20, 1)}
    except Exception:                                        # noqa: BLE001
        pass
    return None


def _bags() -> dict:
    out = {"dir": BAG_DIR, "prefix": BAG_PREFIX, "files": 0, "mb": 0.0}
    try:
        st = os.statvfs(BAG_DIR)
        out["free_mb"] = round(st.f_bavail * st.f_frsize / 2**20, 1)
        out["total_mb"] = round(st.f_blocks * st.f_frsize / 2**20, 1)
        n, sz = 0, 0
        for fn in os.listdir(BAG_DIR):
            if fn.startswith(BAG_PREFIX) and fn.endswith(".npz"):
                try:
                    sz += os.path.getsize(os.path.join(BAG_DIR, fn))
                    n += 1
                except OSError:
                    pass
        out["files"], out["mb"] = n, round(sz / 2**20, 2)
    except OSError:
        pass
    return out


def _warmup() -> dict:
    """加载 SmolVLA-Lew (幂等)。真源 = lerobot.policies.smolvla_lew, 与 F5 调试脚本同一套。"""
    if _P["p"] is not None and _ST["loaded"]:
        return {"ok": True, "cached": True, "load_s": _ST["load_s"],
                "params_m": _ST["params_m"], "dims": _ST["dims"], "reason": None}
    _ST["loading"] = True
    t0 = time.time()
    try:
        import torch                                        # noqa: PLC0415
        from lerobot.policies.smolvla_lew.modeling_smolvla_lew import SmolVLALewPolicy  # noqa: PLC0415

        dev = _device()
        ck = _ST["ckpt"]
        if not os.path.isfile(os.path.join(ck, "model.safetensors")):
            raise FileNotFoundError("权重不在: %s (要 config.json + model.safetensors)" % ck)
        pol = SmolVLALewPolicy.from_pretrained(ck)
        pol.eval()
        pol.to(dev)
        # 动作头权重 ckpt 是 F32 (safetensors 38 个 action_model 张量全 F32); 防止加载路径被转成
        # bf16/fp16 后 predict_action 里 layer1(actions float32) 出现 mat1/mat2 dtype mismatch
        try:
            pol.model.action_model.float()
        except Exception:                                    # noqa: BLE001
            pass
        # 🎯 场景轨迹 fine-tune 叠加 (只替换 action_model+state_encoder, VLM/LEW 原权重冻结):
        #    来源 tools/train_smolvla_scene_head.py; 不存在或 SMOLVLA_SCENE_HEAD=0 时零改动.
        scene_head = None
        _sh_env = os.environ.get("SMOLVLA_SCENE_HEAD", "")
        if _sh_env != "0":
            _sh_path = _sh_env or SCENE_HEAD_DEFAULT
            if os.path.isfile(_sh_path):
                try:
                    _sh = torch.load(_sh_path, map_location="cpu", weights_only=False)
                    if _sh.get("l4_state"):
                        # L4 条件通道 (state→额外 cross-attn token) 必须在该 config 上懒创建;
                        # 本 config action_num_layers=1 只有 cross-attn, state token 在 _build_inputs 里不起作用.
                        pol.model.action_model.ensure_l4_cond(int(_sh.get("l4_state_dim") or 39),
                                                              out_dim=960)
                    _r = pol.model.action_model.load_state_dict(_sh["state_dict"], strict=False)
                    pol.model.action_model.float()
                    scene_head = {"path": _sh_path,
                                  "missing": list(getattr(_r, "missing_keys", [])),
                                  "unexpected": list(getattr(_r, "unexpected_keys", [])),
                                  "meta": _sh.get("meta"),
                                  "action_space": _sh.get("action_space"),
                                  "token_pool": _sh.get("token_pool"),
                                  "l4_state": _sh.get("l4_state"),
                                  "l4_state_dim": _sh.get("l4_state_dim")}
                except Exception as _e:                      # noqa: BLE001
                    scene_head = {"path": _sh_path, "error": "%s: %s" % (type(_e).__name__, _e)}
        cfg = pol.config
        lew = getattr(pol.model, "le_world_model", None)
        resize = getattr(cfg, "resize_images_to", None)
        dims = {
            "action_dim": getattr(cfg, "action_dim", None),
            "chunk_size": getattr(cfg, "chunk_size", None),
            "n_action_steps": getattr(cfg, "n_action_steps", None),
            "image_size": list(resize) if resize else None,
            "state_dim": len(cfg.input_features["observation.state"].shape) and
                          int(cfg.input_features["observation.state"].shape[0]),
            "vlm": getattr(cfg, "smolvlm_name", None),
            "lew_enabled": lew is not None,
            "lew_hidden": getattr(cfg, "lew_hidden_dim", None),
            "lew_layers": getattr(cfg, "lew_num_layers", None),
            "num_video_frames": getattr(cfg, "num_video_frames", None),
            "unnorm_out": bool(getattr(cfg, "unnorm_out", False)),
            "action_space": ("真机量纲 (unnorm_out=true)" if getattr(cfg, "unnorm_out", False)
                             else "数据集归一化口径 [-1,1] (unnorm_out=false ⇒ 真机量纲要反归一化)"),
            "flow_steps": getattr(getattr(pol.model, "action_model", None),
                                 "num_inference_timesteps", None),
        }
        _P["p"] = pol
        _ST.update({"loaded": True, "loading": False, "load_s": round(time.time() - t0, 2),
                    "reason": None, "dims": dims, "scene_head": scene_head,
                    "params_m": round(sum(p.numel() for p in pol.parameters()) / 1e6, 1),
                    "device": dev})
        sys.stderr.write("[smolvla-model] loaded %.2fs params=%.1fM device=%s lew=%s\n"
                         % (_ST["load_s"], _ST["params_m"], dev, dims["lew_enabled"]))
        return {"ok": True, "cached": False, "load_s": _ST["load_s"], "params_m": _ST["params_m"],
                "dims": dims, "reason": None, "device": dev, "vram": _vram_mb()}
    except Exception as e:                                   # noqa: BLE001
        _ST.update({"loaded": False, "loading": False, "load_s": None,
                    "reason": "%s: %s" % (type(e).__name__, e)})
        _P["p"] = None
        sys.stderr.write("[smolvla-model] warmup failed: %s\n" % (_ST["reason"],))
        return {"ok": False, "cached": False, "load_s": None, "params_m": None, "dims": {},
                "reason": _ST["reason"], "trace": traceback.format_exc()[-900:]}


def _status() -> dict:
    return {
        "ok": True,
        "service": "smolvla-lew",
        "ts": _now(),
        "uptime_s": round(time.time() - _ST["t0"], 1),
        "loaded": _ST["loaded"],
        "loading": _ST["loading"],
        "load_s": _ST["load_s"],
        "reason": _ST["reason"],
        "device": _ST["device"],
        "params_m": _ST["params_m"],
        "dims": _ST["dims"],
        "scene_head": _ST.get("scene_head"),
        "ckpt": _ST["ckpt"],
        "ckpt_realpath": _ST["ckpt_realpath"],
        "ckpt_bytes": _ST["ckpt_bytes"],
        "ckpt_mtime": _ST["ckpt_mtime"],
        "calls": _ST["calls"],
        "ok_calls": _ST["ok_calls"],
        "err_calls": _ST["err_calls"],
        "last_ms": _ST["last_ms"],
        "last_chunk_ms": _ST["last_chunk_ms"],
        "last_ts": _ST["last_ts"],
        "last_err": _ST["last_err"],
        "vram": _vram_mb(),
        "bags": _bags(),
    }


# ═══════════════ 模块级拆分: VLM(Encoder) / LeWorldModel / Action Head(DiT) ═══════════════
#
# 真源 (src/lerobot/policies/smolvla_lew, 一字不改):
#   modeling_smolvla_lew.py:150  _get_multimodal_embeds(images, instructions) → [B,N,D]  (SmolVLM2 + expert)
#   world_model_le.py:       rollout(init_frame[B,V,C,H,W], acts[B,T,A]) → [B,T+1,192]  (LeWorldModel 自回归)
#                            forward(videos, actions) → lew_loss (训练口径, 推理不用)
#   action_head.py:408         predict_action(conditioning_tokens, state, l4_cond, p_cond) → [B,H,A]
#                              DiT flow matching, num_inference_timesteps 步; 出口按 unnorm_out 反归一化
#   modeling_smolvla_lew.py:520 predict_action_chunk / :539 select_action (官方入口, 带动作队列)
#
# 拆分原则: 无状态 —— 每级只吃 bag 里的键; 上一步 out_npz 直接当下一步 bag。

STAGE_GRAPH = {
    "graph": [
        {"stage": "encode", "module": "SmolVLM2(视觉+语言+expert) → 多模态 tokens",
         "in": {"image": "[C,H,W] 或 [B,V,C,H,W] float32 0..1"},
         "json_in": {"instruction": "自然语言任务 (缺省用权重训练时那条)"},
         "out": {"embeds": "[B,N,D] (N=token 数, D=vlm hidden)"},
         "src": "smolvla_lew/modeling_smolvla_lew.py:150 _get_multimodal_embeds()"},
        {"stage": "lew", "module": "LeWorldModel (SigLIP CLS → projector → ARPredictor, adaln)",
         "in": {"init_frame": "[C,H,W] 或 [B,V,C,H,W]", "actions": "[T,A] 或 [B,T,A]"},
         "out": {"rollout_emb": "[B,T+1,192]", "drift": "[T] 相邻步潜在距离"},
         "src": "smolvla_lew/world_model_le.py rollout()"},
        {"stage": "policy", "module": "DiT flow-matching 动作头",
         "in": {"embeds": "[B,N,D]", "state": "[B,state_dim] (可缺)"},
         "out": {"actions": "[B,chunk_size,A] (已按 unnorm_out 反归一化)"},
         "src": "smolvla_lew/action_head.py:408 predict_action()"},
        {"stage": "pipeline", "module": "整链 (encode → policy, 可选 lew)",
         "in": {"image": "[C,H,W] 或 [B,V,C,H,W]", "state": "[B,state_dim]"},
         "out": {"actions": "[B,chunk_size,A]", "encode_ms/head_ms/total_ms": "耗时分解"},
         "src": "modeling_smolvla_lew.py:520 predict_action_chunk()"},
    ],
    "transport": "数组走 npz 袋子 (路径传参, 默认 /dev/shm/smolvla_bag_*.npz), JSON 只回形状/统计",
    "honesty": "该 ckpt 若未启用 LeWorldModel, /stage/lew 直接 ok=false 说明, 不假装有世界模型",
}


def _policy():
    p = _P["p"]
    if p is None or not _ST["loaded"]:
        raise RuntimeError("模型未加载 —— 先 POST /warmup (原因: %s)" % (_ST["reason"] or "未加载"))
    return p


def _bag(req: dict) -> tuple[dict, str]:
    import numpy as np                                       # noqa: PLC0415
    src = req.get("bag") or req.get("input_npz")
    if src and not os.path.isabs(str(src)):
        cand = os.path.join(ROOT, str(src))
        if not os.path.isfile(cand) and os.path.isfile(os.path.join(BAG_DIR, str(src))):
            cand = os.path.join(BAG_DIR, str(src))
        src = cand
    bag: dict = {}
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


def _need(bag, *keys):
    miss = [k for k in keys if k not in bag]
    if miss:
        raise RuntimeError("bag 缺少键 %s (现有: %s)" % (",".join(miss),
                                                        ",".join(sorted(bag)) or "空"))
    return [bag[k] for k in keys]


def _stats(a) -> dict:
    import numpy as np                                       # noqa: PLC0415
    x = np.asarray(a)
    return {"shape": list(x.shape), "dtype": str(x.dtype),
            "min": round(float(x.min()), 5), "max": round(float(x.max()), 5),
            "mean": round(float(x.mean()), 5), "std": round(float(x.std()), 5)}


def _bag_prune() -> None:
    try:
        items = []
        for fn in os.listdir(BAG_DIR):
            if fn.startswith(BAG_PREFIX) and fn.endswith(".npz"):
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
        items = [(mt, fp) for mt, fp in items if os.path.isfile(fp)]
        items.sort()
        for _mt, fp in items[:-BAG_KEEP] if len(items) > BAG_KEEP else []:
            try:
                os.unlink(fp)
            except OSError:
                pass
    except OSError:
        pass


def _save_out(name: str, arrays: dict) -> str:
    import numpy as np                                       # noqa: PLC0415
    os.makedirs(BAG_DIR, exist_ok=True)
    p = os.path.join(BAG_DIR, "%s%s_%s.npz" % (BAG_PREFIX, name, time.strftime("%Y%m%d_%H%M%S_") + "%03d" % (int(time.time() * 1000) % 1000)))
    np.savez(p, **arrays)
    _bag_prune()
    return p


def _pil_from_tensor(x):
    """[C,H,W] float 0..1 → PIL RGB (按 config.resize_images_to 缩放, 与 predict_action 同口径)。"""
    import numpy as np                                       # noqa: PLC0415
    from PIL import Image                                    # noqa: PLC0415
    a = np.asarray(x, dtype="float32")
    if a.max() <= 1.5:
        a = a * 255.0
    a = np.clip(a, 0, 255).astype("uint8").transpose(1, 2, 0)
    im = Image.fromarray(a)
    rs = _ST["dims"].get("image_size")
    if rs:
        w, h = int(rs[0]), int(rs[1])
        im = im.resize((w, h), resample=getattr(Image, "Resampling", Image).BOX)
    return im


def _img_batch(img):
    """bag 里的 image → [B,V,C,H,W] torch。接受 [C,H,W] / [B,C,H,W] / [B,V,C,H,W]。"""
    import numpy as np                                       # noqa: PLC0415
    import torch                                             # noqa: PLC0415
    x = torch.from_numpy(np.asarray(img, dtype="float32"))
    if x.ndim == 3:
        x = x.unsqueeze(0).unsqueeze(0)
    elif x.ndim == 4:
        if x.shape[1] in (1, 3):
            x = x.unsqueeze(1)
        else:
            x = x.unsqueeze(0)
    elif x.ndim != 5:
        raise RuntimeError("image 维度不支持: %s (要 [C,H,W]/[B,C,H,W]/[B,V,C,H,W])" % (tuple(x.shape),))
    return x


def _stage_encode(req: dict) -> dict:
    import numpy as np                                       # noqa: PLC0415
    import torch                                             # noqa: PLC0415
    from contextlib import nullcontext                       # noqa: PLC0415
    p = _policy()
    bag, src = _bag(req)
    (img,) = _need(bag, "image") if "image" in bag else _need(bag, "images")
    instr = (req.get("instruction") or req.get("prompt")
             or bag.get("instruction") or "put the optical module into the tray slot")
    if isinstance(instr, bytes):
        instr = instr.decode("utf-8", "ignore")
    x = _img_batch(img)
    dev = next(p.parameters()).device
    imgs = [[_pil_from_tensor(x[b, v]) for v in range(x.shape[1])] for b in range(x.shape[0])]
    instrs = [str(instr)] * len(imgs)
    t0 = time.time()
    ctx = torch.autocast(dev.type, dtype=torch.bfloat16) if dev.type == "cuda" else nullcontext()
    with torch.no_grad(), ctx:
        emb = p.model._get_multimodal_embeds(imgs, instrs)
    ms = (time.time() - t0) * 1000
    if dev.type == "cuda":
        torch.cuda.synchronize()
    arr = emb.float().cpu().numpy()
    out = _save_out("encode", {"embeds": arr})
    return {"ok": True, "stage": "encode", "in": src, "ms": round(ms, 1),
            "instruction": str(instr)[:120],
            "images": [len(v) for v in imgs], "image_hw": list(imgs[0][0].size[::-1]),
            "embeds": _stats(arr), "out_npz": out,
            "note": "embeds 是 [B,N,D] 的多模态 token 序列 (N 随图像 patch 数走); 下一步可喂 /stage/policy"}


def _stage_lew(req: dict) -> dict:
    import numpy as np                                       # noqa: PLC0415
    import torch                                             # noqa: PLC0415
    p = _policy()
    lm = getattr(p.model, "le_world_model", None)
    if lm is None:
        return {"ok": False, "stage": "lew",
                "reason": "该 ckpt 未启用 LeWorldModel (config.enable_lew_world_model=false)"
                          " —— 不是错误, 是这份权重没带世界模型; 换带 lew 的 ckpt 再 /warmup"}
    bag, src = _bag(req)
    fr, acts = _need(bag, "init_frame", "actions")
    x = _img_batch(fr)
    p0 = next(lm.parameters())            # LeWM 内部混合精度 (SigLIP bf16 + projector fp32) ⇒ 走 autocast
    dev = p0.device
    from contextlib import nullcontext     # noqa: PLC0415
    a = torch.from_numpy(np.asarray(acts, dtype="float32"))
    if a.ndim == 2:
        a = a.unsqueeze(0)
    ctx = torch.autocast(dev.type, dtype=torch.bfloat16) if dev.type == "cuda" else nullcontext()
    t0 = time.time()
    with torch.no_grad(), ctx:
        roll = lm.rollout(x.to(dev), a.to(dev))
    if dev.type == "cuda":
        torch.cuda.synchronize()
    ms = (time.time() - t0) * 1000
    arr = roll.float().cpu().numpy()
    drift = np.linalg.norm(np.diff(arr[0], axis=0), axis=-1)
    out = _save_out("lew", {"rollout_emb": arr})
    return {"ok": True, "stage": "lew", "in": src, "ms": round(ms, 1),
            "init_frame": list(x.shape), "actions": list(a.shape),
            "rollout_emb": _stats(arr), "drift": [round(float(v), 4) for v in drift],
            "out_npz": out,
            "note": "rollout_emb = 初始帧嵌入 + T 个自回归预测帧嵌入 (潜在空间, 不是像素)"}


def _stage_policy(req: dict) -> dict:
    import numpy as np                                       # noqa: PLC0415
    import torch                                             # noqa: PLC0415
    p = _policy()
    bag, src = _bag(req)
    (emb,) = _need(bag, "embeds")
    dev = next(p.parameters()).device
    dt = torch.float32
    e = torch.from_numpy(np.asarray(emb, dtype="float32")).to(dev, dt)
    _sh = _ST.get("scene_head") or {}
    _tp = int(_sh.get("token_pool") or 0)
    if _tp > 0 and e.shape[1] != _tp:
        e = torch.nn.functional.adaptive_avg_pool1d(e.transpose(1, 2), _tp).transpose(1, 2).contiguous()
    st = None
    if "state" in bag:
        st = torch.from_numpy(np.asarray(bag["state"], dtype="float32")).to(dev, dt)
        if st.ndim == 1:
            st = st.unsqueeze(0)
        st = st.unsqueeze(1) if st.ndim == 2 else st
    l4 = None
    if "l4_cond" in bag:
        l4 = torch.from_numpy(np.asarray(bag["l4_cond"], dtype="float32")).to(dev, dt)
        if l4.ndim == 1:
            l4 = l4.unsqueeze(0)
    t0 = time.time()
    with torch.no_grad():
        acts = p.model.action_model.predict_action(conditioning_tokens=e, state=st, l4_cond=l4)
    if dev.type == "cuda":
        torch.cuda.synchronize()
    ms = (time.time() - t0) * 1000
    arr = acts.float().cpu().numpy()
    out = _save_out("policy", {"actions": arr})
    return {"ok": True, "stage": "policy", "in": src, "ms": round(ms, 1),
            "embeds": _stats(e.float().cpu().numpy()), "actions": _stats(arr),
            "l4_cond": bool(l4 is not None), "unnorm_out": bool(_ST["dims"].get("unnorm_out")),
            "flow_steps": _ST["dims"].get("flow_steps"), "out_npz": out,
            "note": "actions 已是真机量纲 (unnorm_out=true 时出口反归一化 + 硬边界 clamp)"}


def _stage_pipeline(req: dict) -> dict:
    import numpy as np                                       # noqa: PLC0415
    import torch                                             # noqa: PLC0415
    p = _policy()
    bag, src = _bag(req)
    (img,) = _need(bag, "image") if "image" in bag else _need(bag, "images")
    instr = (req.get("instruction") or req.get("prompt")
             or bag.get("instruction") or "put the optical module into the tray slot")
    if isinstance(instr, bytes):
        instr = instr.decode("utf-8", "ignore")
    x = _img_batch(img)
    dev = next(p.parameters()).device
    imgs = [[_pil_from_tensor(x[b, v]) for v in range(x.shape[1])] for b in range(x.shape[0])]
    t_all = time.time()
    e = _stage_encode({"tensors": {"image": x[0, -1].numpy()},
                       "instruction": str(instr)})
    if not e.get("ok"):
        return e
    emb = np.load(e["out_npz"])["embeds"]
    st = bag.get("state")
    pt = {"embeds": emb}
    if st is not None:
        pt["state"] = np.asarray(st, dtype="float32").reshape(1, -1) if np.asarray(st).ndim == 1 else st
        if (_ST.get("scene_head") or {}).get("l4_state"):
            pt["l4_cond"] = np.asarray(st, dtype="float32").reshape(1, -1) if np.asarray(st).ndim == 1 else np.asarray(st, dtype="float32")[..., :39]
    po = _stage_policy({"tensors": pt})
    if not po.get("ok"):
        return po
    acts = np.load(po["out_npz"])["actions"]
    total_ms = (time.time() - t_all) * 1000
    lew = None
    if "actions_hist" in bag:
        lo = _stage_lew({"tensors": {"init_frame": x[0, -1].numpy(), "actions": bag["actions_hist"]}})
        lew = {"ok": lo.get("ok"), "ms": lo.get("ms"), "rollout_emb": (lo.get("rollout_emb") or {}).get("shape"),
               "reason": lo.get("reason")}
    out = _save_out("pipeline", {"actions": acts, "embeds": emb})
    return {"ok": True, "stage": "pipeline", "in": src, "total_ms": round(total_ms, 1),
            "encode_ms": e["ms"], "head_ms": po["ms"], "lew": lew,
            "images": [len(v) for v in imgs], "image_hw": list(imgs[0][0].size[::-1]),
            "embeds": e["embeds"], "actions": po["actions"], "out_npz": out,
            "note": "整链 = encode → action head; 与 predict_action_chunk 同口径 (队列逻辑见 /infer)"}


def _sample(req: dict) -> dict:
    """从训练同域数据集取**真帧**造 bag (parquet 状态 + mp4 帧), 不造数据。"""
    import numpy as np                                       # noqa: PLC0415
    ds = req.get("dataset") or DS_DEFAULT
    ep = int(req.get("episode", 0))
    fr = int(req.get("frame", 40))
    parq = sorted(glob.glob(os.path.join(ds, "data/**/*.parquet"), recursive=True))
    if not parq:
        return {"ok": False, "reason": "数据集里没有 parquet: %s" % ds}
    import pyarrow.parquet as pq                             # noqa: PLC0415
    tbl = pq.read_table(parq[0], columns=["observation.state", "action",
                                         "episode_index", "frame_index"]).to_pydict()
    eps = np.asarray(tbl["episode_index"])
    frm = np.asarray(tbl["frame_index"])
    hit = np.where((eps == ep) & (frm == fr))[0]
    if not len(hit):
        return {"ok": False, "reason": "episode=%d frame=%d 不存在 (该文件有 ep %s)"
                                      % (ep, fr, sorted(set(eps.tolist()))[:6])}
    row = int(hit[0])
    state = np.asarray(tbl["observation.state"][row], dtype="float32")
    act = np.asarray(tbl["action"][row], dtype="float32")
    # 同 episode 往后取 n_action_steps 步动作 = 给 /stage/lew 的真动作序列 (不造数据)
    n_hist = int((_ST["dims"] or {}).get("n_action_steps") or 7)
    same = np.where(eps == ep)[0]
    same = same[same >= row][:n_hist]
    hist = np.asarray([tbl["action"][int(i)] for i in same], dtype="float32")
    vids = sorted(glob.glob(os.path.join(ds, "videos/**/*file-%03d.mp4" % ep), recursive=True))
    if not vids:
        return {"ok": False, "reason": "episode %d 没有视频 (videos/**/file-%03d.mp4)" % (ep, ep)}
    import cv2                                               # noqa: PLC0415
    cap = cv2.VideoCapture(vids[0])
    cap.set(cv2.CAP_PROP_POS_FRAMES, float(fr))
    ok, bgr = cap.read()
    cap.release()
    if not ok:
        return {"ok": False, "reason": "视频读帧失败: %s frame=%d" % (vids[0], fr)}
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    img = rgb.astype("float32").transpose(2, 0, 1) / 255.0   # [3,H,W] 0..1
    p = _save_out("sample", {"image": img, "state": state, "action_gt": act,
                             "actions_hist": hist,
                             "episode": np.asarray(ep), "frame": np.asarray(frm)})
    return {"ok": True, "bag": p, "episode": ep, "frame": fr,
            "image": list(img.shape), "state": list(state.shape),
            "actions_hist": list(hist.shape),
            "action_gt": [round(float(v), 4) for v in act],
            "source": {"parquet": os.path.relpath(parq[0], ROOT),
                       "video": os.path.relpath(vids[0], ROOT)},
            "note": "真数据: 同一训练集里的 parquet 状态 + mp4 帧; action_gt 是同帧真值动作"}


def _infer(req: dict) -> dict:
    """select_action 口径: 队列空 → 重算整块 (慢), 有队列 → 直接 pop (快)。"""
    import numpy as np                                       # noqa: PLC0415
    import torch                                             # noqa: PLC0415
    p = _policy()
    bag, src = _bag(req)
    (img,) = _need(bag, "image") if "image" in bag else _need(bag, "images")
    st = bag.get("state")
    x = _img_batch(img)
    dev = next(p.parameters()).device
    obs = {"observation.image": x.to(dev)}
    if st is not None:
        s = torch.from_numpy(np.asarray(st, dtype="float32")).to(dev)
        if s.ndim == 1:
            s = s.unsqueeze(0)
        s = s.unsqueeze(1) if s.ndim == 2 else s
        obs["observation.state"] = s
    q_before = len(p._queues.get("action", []))
    t0 = time.time()
    with torch.no_grad():
        act = p.select_action(obs)
    if dev.type == "cuda":
        torch.cuda.synchronize()
    ms = (time.time() - t0) * 1000
    a = act.float().cpu().numpy()
    chunk = ms > 300.0
    if chunk:
        _ST["last_chunk_ms"] = round(ms, 1)
    arr = np.asarray(a).reshape(-1)
    out = _save_out("infer", {"action": arr})
    _ST.update({"calls": _ST["calls"] + 1, "ok_calls": _ST["ok_calls"] + 1,
                "last_ms": round(ms, 1), "last_ts": _now()})
    return {"ok": True, "in": src, "ms": round(ms, 1), "chunk_recomputed": chunk,
            "queue_before": q_before, "queue_after": len(p._queues.get("action", [])),
            "action": [round(float(v), 4) for v in arr], "shape": list(arr.shape),
            "out_npz": out,
            "note": "chunk_recomputed=true 的那一步才是 VLM+DiT 全跑 (≈1s); 其余是队列里取"}


def _head(m):
    _ST.update({"calls": _ST["calls"] + 1})
    if not m.get("ok"):
        _ST.update({"err_calls": _ST["err_calls"] + 1,
                    "last_err": (m.get("reason") or "")[:300], "last_ts": _now()})
    return m


# ═══════════════ HTTP (unix socket) ═══════════════
class _UnixHTTPServer(ThreadingHTTPServer):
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
    server_version = "zmax-smolvla-model/1.0"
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
            return self._json(200, {"ok": True, "ts": _now(), "service": "smolvla-lew"})
        if p == "/status":
            return self._json(200, _status())
        if p in ("/stage/graph", "/graph"):
            return self._json(200, {"ok": True, "ts": _now(), **STAGE_GRAPH})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})

    def do_POST(self):                                       # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        stages = {"/stage/encode": _stage_encode, "/stage/lew": _stage_lew,
                  "/stage/policy": _stage_policy, "/pipeline": _stage_pipeline}
        if p in stages:
            body = self._body()
            with _LOCK:
                try:
                    return self._json(200, stages[p](body))
                except Exception as e:                       # noqa: BLE001
                    return self._json(200, _head({"ok": False, "stage": p.strip("/"),
                                                  "reason": "%s: %s" % (type(e).__name__, e),
                                                  "trace": traceback.format_exc()[-900:]}))
        if p == "/warmup":
            with _LOCK:
                return self._json(200, _warmup())
        if p == "/selftest":
            with _LOCK:
                r = _warmup() if not _ST["loaded"] else {"ok": True, "cached": True}
                return self._json(200, {"ok": bool(r.get("ok")) and _ST["loaded"],
                                        "loaded": _ST["loaded"], "params_m": _ST["params_m"],
                                        "dims": _ST["dims"], "reason": _ST["reason"],
                                        "ckpt_realpath": _ST["ckpt_realpath"],
                                        "ckpt_mtime": _ST["ckpt_mtime"],
                                        "ckpt_bytes": _ST["ckpt_bytes"],
                                        "ts": _now(), "vram": _vram_mb()})
        if p == "/sample":
            with _LOCK:
                try:
                    return self._json(200, _sample(self._body()))
                except Exception as e:                       # noqa: BLE001
                    return self._json(200, _head({"ok": False, "reason": "%s: %s"
                                                  % (type(e).__name__, e),
                                                  "trace": traceback.format_exc()[-900:]}))
        if p == "/infer":
            with _LOCK:
                try:
                    return self._json(200, _infer(self._body()))
                except Exception as e:                       # noqa: BLE001
                    return self._json(200, _head({"ok": False, "reason": "%s: %s"
                                                  % (type(e).__name__, e),
                                                  "trace": traceback.format_exc()[-900:]}))
        if p == "/reset":
            with _LOCK:
                _P["p"] = None
                try:
                    import torch                             # noqa: PLC0415
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:                            # noqa: BLE001
                    pass
                _ST.update({"loaded": False, "load_s": None, "params_m": None, "dims": {}})
                return self._json(200, {"ok": True, "reset": True, "ts": _now()})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unix", default=os.environ.get(
        "ZMAX_MODEL_SVC_SOCK", os.path.join(ROOT, "zmax_data", "run", "smolvla_model.sock")),
        help="unix socket 路径 (不占端口, 对外只有 8888)")
    ap.add_argument("--port", type=int, default=0, help="0=不监听 TCP (默认)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--warm", action="store_true", help="启动即加载权重")
    a = ap.parse_args()
    _ST.update(_ckpt_info())
    os.makedirs(os.path.dirname(a.unix), exist_ok=True)
    sys.stderr.write("[smolvla-model] %s unix=%s ckpt=%s device=%s\n"
                     % (_now(), a.unix, _ST.get("ckpt_realpath") or _ST["ckpt"], _ST["device"]))
    srv = _UnixHTTPServer(a.unix, H)
    if a.port:
        tcp = ThreadingHTTPServer((a.host, a.port), H)
        tcp.daemon_threads = True
        threading.Thread(target=tcp.serve_forever, daemon=True).start()
        sys.stderr.write("[smolvla-model] 调试 TCP %s:%d 也在听\n" % (a.host, a.port))
    if a.warm:
        def _bg():
            sys.stderr.write("[smolvla-model] warmup...\n")
            _warmup()
            sys.stderr.write("[smolvla-model] warmup done\n")
        threading.Thread(target=_bg, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

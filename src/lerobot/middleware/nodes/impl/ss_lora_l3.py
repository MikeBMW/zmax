# -*- coding: utf-8 -*-
"""ss_lora_l3 — 节点实现正文 (文件名 = 画布节点: ss_lora_l3)。

🔧 2026-12-06 老倪: 「36 也没进入 intact policies…一个 policies 都没有」
   本节点原来只打印一行日志就 return True —— 是空壳。
   现在真跑 SmolVLA L3 策略: `lerobot.engineering.nodes.smolvla_lew_l3.infer()`
   (VLM 主干 + action expert 的 forward), 输出动作向量与耗时。

entry: node_ss_lora_l3   ·   registry key: ss_lora_l3
"""

from .shared_runtime import (  # noqa: F401
    _REPO_ROOT,
    os,
)

_CACHE: dict = {}


def node_ss_lora_l3(ctx):
    """🎛 L3 · SmolVLA 策略真推理 (VLM 注意力 + action expert · flow-matching 头)。"""
    import time

    import numpy as np

    log = (ctx or {}).get("log") or (lambda *a, **k: None)
    repo = _REPO_ROOT
    # 🐞 调试会话 + torch = abort (已验证三次); 调试下跳过, 真推理走命令行/进化循环
    if ("pydevd" in __import__("sys").modules or
            str(os.environ.get("ZMAX_DEBUG_SESSION", "0")) in ("1", "true", "yes")) and \
            str(os.environ.get("ZMAX_SMOLVLA_UNDER_DBG", "run")) != "run":
        log(f"   🐞 调试器下跳过 SmolVLA 推理 (pydevd+torch abort)")
        return {"kind": "ss_lora_l3", "ran": False, "skipped": "debugger"}

    try:
        from lerobot.engineering.nodes import smolvla_lew_l3 as SL
    except Exception as e:                                    # noqa: BLE001
        log(f"   ❌ SmolVLA 模块不可用: {type(e).__name__}: {e}")
        return {"kind": "ss_lora_l3", "ran": False, "err": f"{type(e).__name__}: {e}"}

    # ① 观测向量 (39 维) — 只构造一次
    if "obs39" not in _CACHE:
        try:
            obs39, meta = SL.build_obs39(repo)
        except Exception as e:                                # noqa: BLE001
            obs39, meta = None, {"err": f"{type(e).__name__}: {e}"}
        if obs39 is None:
            obs39 = np.random.RandomState(0).randn(39).astype("float32")
            log(f"   ⚠ obs39 缺 → 噪声占位: {str((meta or {}).get('err'))[:60]}")
        _CACHE["obs39"] = obs39

    # ② 真实渲染帧 (最近一张快照)
    img = None
    snap_dir = os.path.join(repo, "zmax_data", "runtime", "snaps")
    if os.path.isdir(snap_dir):
        fs = sorted(f for f in os.listdir(snap_dir)
                    if f.lower().endswith((".jpg", ".jpeg", ".png")))
        if fs:
            try:
                from PIL import Image
                img = np.array(Image.open(os.path.join(snap_dir, fs[-1])).convert("RGB"))
            except Exception:                                 # noqa: BLE001
                img = None
    if img is None:
        img = np.zeros((224, 224, 3), dtype=np.uint8)
        log("   ⚠ 无快照帧 → 零帧占位 (策略仍真跑 forward)")

    # ③ 真推理
    t0 = time.time()
    try:
        act, meta = SL.infer(img, _CACHE["obs39"], repo)
    except Exception as e:                                    # noqa: BLE001
        log(f"   ❌ SmolVLA 推理异常: {type(e).__name__}: {str(e)[:80]}")
        return {"kind": "ss_lora_l3", "ran": False, "err": f"{type(e).__name__}: {e}"}
    ms = int((time.time() - t0) * 1000)

    if act is None:
        log(f"   ❌ SmolVLA 推理未出动作: {str((meta or {}).get('err'))[:90]}")
        return {"kind": "ss_lora_l3", "ran": False, "ms": ms,
                "err": str((meta or {}).get("err"))}

    a = np.asarray(act).ravel()
    log(f"   ✅ SmolVLA 真推理 {ms}ms · 动作 {np.round(a[:7], 3).tolist()} · "
        f"帧 {img.shape[1]}x{img.shape[0]} · 权重 {str((meta or {}).get('ckpt', ''))[-42:]}")
    return {"kind": "ss_lora_l3", "ran": True, "ms": ms,
            "action": np.round(a[:7], 4).tolist(), "ckpt": str((meta or {}).get("ckpt", ""))}


# 与既有 *_impl.py 同约定: 外部也可以 from ... import run
run = node_ss_lora_l3

# -*- coding: utf-8 -*-
"""SmolVLA 场景图接口桥 — 场景页渲染图 → SmolVLA (进程内单例) → 动作 [dx,dy,dz,grip]。

口径 (诚实标注):
  · 图像: 场景页 Three.js 离屏渲染 480×480 真帧 (不是数据集 mp4 帧)
  · 状态: SmolVLA 权重在 metaworld_sawyer / smolvla_peg_v8_d1 上训练 (39 维状态);
          这里把场景 TCP/臂姿态按 Metaworld 量纲投影成 39 维代理状态 (scene_proxy_39d),
          没有在 Z-MAX 场景微调过, 所以动作只作为真实模型输出, 不代表任务精度。
  · 输出: 4 维归一化动作 [dx,dy,dz,grip] → delta_mm = clamp(dx*scale) → 目标 TCP,
          由场景页 IK 后写入 Three.js 机械臂 (真实驱动, 步长上限 45mm)。
"""
from __future__ import annotations

import base64
import json
import os
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(ROOT, "reports")
LAST_IMG = os.path.join(REPORT_DIR, "smolvla_scene_last.jpg")
LAST_JSON = os.path.join(REPORT_DIR, "smolvla_scene_last.json")

MM_PER_UNIT = float(os.environ.get("SMOLVLA_MM_PER_ACTION", "180"))
MAX_STEP_MM = float(os.environ.get("SMOLVLA_MAX_STEP_MM", "45"))
MAX_NORM = float(os.environ.get("SMOLVLA_MAX_NORM", "0.25"))
SCENE_HEAD_STATS = os.path.join(ROOT, "zmax_data", "stable-wm-cache", "checkpoints",
                                "smolvla_scene_head_vit_left", "state_stats.json")
_META_CACHE = {}
_GOAL_CACHE = {}
_EMB_CACHE = {}
_STATS_CACHE = {"stats": None, "loaded": False}


def _scene_stats():
    """本场景 fine-tune 的 state z-score 统计 (与 tools/train_smolvla_scene_head.py 同口径);
    文件不存在时返回 None (保持旧 proxy 原始量纲)."""
    if _STATS_CACHE["loaded"]:
        return _STATS_CACHE["stats"]
    _STATS_CACHE["loaded"] = True
    try:
        import numpy as np
        d = json.load(open(SCENE_HEAD_STATS, encoding="utf-8"))
        _STATS_CACHE["stats"] = {
            "mean": np.asarray(d["state_mean"], dtype="float32"),
            "std": np.asarray(d["state_std"], dtype="float32"),
            "l4_state": bool(d.get("l4_state")),
            "token_pool": int(d.get("token_pool") or 0),
        }
    except Exception:                                       # noqa: BLE001
        _STATS_CACHE["stats"] = None
    return _STATS_CACHE["stats"]


def _sample_bank():
    if _META_CACHE.get("samples") is not None:
        return _META_CACHE
    import numpy as np
    S = json.load(open(os.path.join(ROOT, "zmax_data", "scene_train", "samples_meta.json"),
                       encoding="utf-8"))["samples"]
    by = {"R": [], "L": []}
    for i, s in enumerate(S):
        if s.get("tcp") is None or s.get("goal_tcp") is None or s.get("side") not in by:
            continue
        by[s["side"]].append(i)
    tcp_by_k = {"R": {}, "L": {}}
    wp_by_k = {"R": {}, "L": {}}
    q0_by_k = {"R": {}, "L": {}}
    for sd in ("R", "L"):
        for i in by[sd]:
            s = S[i]
            if s.get("k") is not None:
                tcp_by_k[sd][int(s["k"])] = s["tcp"]
                wp_by_k[sd][int(s["k"])] = s.get("wp")
                if s.get("q0") is not None:
                    q0_by_k[sd][int(s["k"])] = s["q0"]
    _META_CACHE.update({"samples": S, "by_side": by,
                        "tcp": {k: np.asarray([S[i]["tcp"] for i in v], dtype="float32") for k, v in by.items()},
                        "goal": {k: np.asarray([S[i]["goal_tcp"] for i in v], dtype="float32") for k, v in by.items()},
                        "tcp_by_k": tcp_by_k, "wp_by_k": wp_by_k, "q0_by_k": q0_by_k})
    return _META_CACHE


def _pick_goal(side, tcp, latch_goal=False, reset_goal=False):
    """参考轨迹跟随 (闭路, next-keyframe 口径):
    启动时选距当前 TCP 最近的 approach 相位作为游标 k; 模型目标 = 下一关键帧 k+1 的 TCP
    (新全量 DAgger head 训练目标即 next-keyframe)。TCP 距目标 <30mm 或卡 12 步推进游标 +1,
    到下一关键帧; 走完整段后循环。"""
    import numpy as np
    try:
        bank = _sample_bank()
        idxs = bank["by_side"].get(side) or []
        if not idxs:
            return None, None, None
        by_k = bank["tcp_by_k"].get(side) or {}
        wp_k = bank["wp_by_k"].get(side) or {}
        q0_k = bank.get("q0_by_k", {}).get(side) or {}
        ks = sorted(by_k.keys())
        if not ks:
            return None, None, None
        q = np.asarray(tcp, dtype="float32").reshape(3)

        def _target(k_cur):
            nk = k_cur + 1
            if nk not in by_k:
                start = int((_GOAL_CACHE.get(side) or {}).get("start_k", ks[0]))
                nxt = [kk for kk in ks if kk > start and str(wp_k.get(kk)) == "approach"]
                nk = int(nxt[0]) if nxt else int(ks[0])
            return nk

        if reset_goal or (side not in _GOAL_CACHE) or (not latch_goal):
            appr = [k for k in ks if str(wp_k.get(k)) == "approach"]
            cand = appr or ks
            T = np.asarray([by_k[k] for k in cand], dtype="float32")
            d = np.linalg.norm(T - q[None, :], axis=1)
            k = int(cand[int(d.argmin())])
            tk = _target(k)
            info = {"index": None, "side": side, "k": tk, "wp": wp_k.get(tk),
                    "dist_tcp_mm": round(float(np.linalg.norm(q - np.asarray(by_k[tk], "float32"))), 2),
                    "tcp": by_k[tk], "goal_tcp": by_k[tk], "ref_k": k, "target_k": tk,
                    "ref_q0": q0_k.get(k), "cursor_wp": wp_k.get(k)}
            if latch_goal:
                _GOAL_CACHE[side] = {"k": tk, "cursor_k": k, "start_k": k, "steps": 0, "info": info}
            return [float(v) for v in by_k[tk]], info, bool(latch_goal)
        cache = _GOAL_CACHE[side]
        k_cur = int(cache.get("k", cache.get("start_k", ks[0])))
        goal = np.asarray(by_k[k_cur], dtype="float32")
        dist = float(np.linalg.norm(q - goal))
        cache["steps"] = int(cache.get("steps", 0)) + 1
        if dist < 30.0 or cache["steps"] >= 12:
            # 当前目标已到/卡满 12 步 → 游标推进到当前目标, 新目标 = 下一关键帧
            cursor = k_cur
            tk = _target(cursor)
            cache["cursor_k"] = cursor; cache["k"] = tk; cache["steps"] = 0
            goal = np.asarray(by_k[tk], dtype="float32")
            dist = float(np.linalg.norm(q - goal))
            cache["info"] = {"index": None, "side": side, "k": tk, "wp": wp_k.get(tk),
                             "dist_tcp_mm": round(dist, 2), "tcp": by_k[tk],
                             "goal_tcp": [float(v) for v in goal], "ref_k": cursor,
                             "target_k": tk, "advanced": True, "ref_q0": q0_k.get(cursor),
                             "cursor_wp": wp_k.get(cursor)}
        else:
            cursor = int(cache.get("cursor_k", cache.get("start_k", ks[0])))
            cache["info"] = {"index": None, "side": side, "k": k_cur, "wp": wp_k.get(k_cur),
                             "dist_tcp_mm": round(dist, 2), "tcp": by_k[k_cur],
                             "goal_tcp": [float(v) for v in goal], "ref_k": cursor,
                             "target_k": k_cur, "advanced": False, "ref_q0": q0_k.get(cursor),
                             "cursor_wp": wp_k.get(cursor)}
        return [float(v) for v in goal], cache["info"], True
    except Exception:                                       # noqa: BLE001
        return None, None, False


def decode_scene_image(data_url, size=480):
    """dataURL/base64 JPEG/PNG → [3,480,480] float32 0..1 RGB."""
    import numpy as np                                      # noqa: PLC0415
    import cv2                                              # noqa: PLC0415
    s = str(data_url or "")
    if "," in s and s.startswith("data:"):
        s = s.split(",", 1)[1]
    raw = base64.b64decode(s)
    arr = np.frombuffer(raw, np.uint8)
    bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if bgr is None:
        raise RuntimeError("场景图解码失败 (dataURL 不是合法图片)")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    if rgb.shape[0] != size or rgb.shape[1] != size:
        rgb = cv2.resize(rgb, (size, size), interpolation=cv2.INTER_AREA)
    return rgb.astype("float32").transpose(2, 0, 1) / 255.0, rgb


def scene_state_39(tcp, arm_q=None, object_xyz=None, goal_xyz=None):
    """Z-MAX 场景 TCP → Metaworld 风格 39 维代理状态 (13×3, 明确标注为代理投影)。

    每 13 维块: [eef_xyz(3), aux/quat(4), obj_xyz(3), goal_xyz(3)]。
    投影范围取自训练集 smolvla_peg_v8_d1 的 observation.state 典型范围:
      x ≈ 0.005..0.083, y ≈ 0.528..0.673, z ≈ 0.10..0.20。
    """
    import numpy as np                                      # noqa: PLC0415

    def _clip(v, a, b):
        return max(a, min(b, v))

    x, y, z = [float(v) for v in (tcp or [650.0, -95.0, 80.0])[:3]]
    # Z-MAX 黄桌工作区 x∈[350,950]mm, y∈[-550,1050]mm, z∈[0,400]mm → Metaworld 近似量纲
    ex = 0.005 + _clip((x - 350.0) / 600.0, 0.0, 1.0) * (0.083 - 0.005)
    ey = 0.528 + _clip((y + 550.0) / 1600.0, 0.0, 1.0) * (0.673 - 0.528)
    ez = 0.10 + _clip(z / 400.0, 0.0, 1.0) * 0.10
    if object_xyz is not None:
        ox = 0.005 + _clip((float(object_xyz[0]) - 350.0) / 600.0, 0.0, 1.0) * 0.078
        oy = 0.528 + _clip((float(object_xyz[1]) + 550.0) / 1600.0, 0.0, 1.0) * 0.145
        oz = 0.10 + _clip(float(object_xyz[2]) / 400.0, 0.0, 1.0) * 0.10
    else:
        ox, oy, oz = ex, ey, max(0.05, ez - 0.05)
    if goal_xyz is not None:
        gx = 0.005 + _clip((float(goal_xyz[0]) - 350.0) / 600.0, 0.0, 1.0) * 0.078
        gy = 0.528 + _clip((float(goal_xyz[1]) + 550.0) / 1600.0, 0.0, 1.0) * 0.145
        gz = 0.10 + _clip(float(goal_xyz[2]) / 400.0, 0.0, 1.0) * 0.10
    else:
        gx, gy, gz = 0.103, 0.673, 0.10
    block = np.array([ex, ey, ez, 0.0, 0.0, 0.0, 0.0, ox, oy, oz, gx, gy, gz],
                     dtype="float32")
    return np.tile(block, 3).astype("float32")


def _get_smolvla():
    mod = None
    try:
        import inproc_model_host as _IMH                     # noqa: PLC0415
        mod = _IMH.get_module("smolvla")
    except Exception:                                        # noqa: BLE001
        mod = None
    if mod is None:
        import smolvla_model_service as mod                  # noqa: PLC0415
    if not mod._ST.get("loaded"):
        # 服务刚重启时 inproc 后台线程可能正在 warmup (loading=True); 等它完成, 不并发重复加载
        t0 = time.time()
        while time.time() - t0 < 180.0:
            if mod._ST.get("loaded"):
                break
            if not mod._ST.get("loading"):
                mod._warmup()
                break
            time.sleep(0.5)
    return mod


def smolvla_scene_action(body: dict) -> dict:
    """场景图 → SmolVLA 真前向 (进程内) → 4 维动作 + 代理 TCP 增量。"""
    import numpy as np                                      # noqa: PLC0415
    from PIL import Image                                   # noqa: PLC0415

    t_all = time.time()
    tcp = [float(v) for v in (body.get("tcp") or [650.0, -95.0, 80.0])[:3]]
    if body.get("align"):
        _g, _info, _lat = _pick_goal(str(body.get("side") or "R").upper(), tcp, True, True)
        if not _info:
            return {"ok": False, "reason": "align: 找不到同侧参考轨迹"}
        return {"ok": True, "align": True, "side": str(body.get("side") or "R").upper(),
                "ref_q0": _info.get("ref_q0"), "ref_k": _info.get("ref_k"), "ref_wp": _info.get("wp"),
                "goal_xyz": _g, "nearest_sample": _info,
                "note": "仅返回参考轨迹起点姿态, 页面先平滑对齐; 之后 SmolVLA action head 沿参考 keyframe 闭路跟随"}
    img_src = body.get("image") or body.get("image_b64") or body.get("image_data")
    if not img_src:
        return {"ok": False, "reason": "缺少 image (场景页渲染的 dataURL)"}
    img, rgb = decode_scene_image(img_src, 224)
    arm_q = body.get("arm_q")
    obj = body.get("object_xyz")
    goal = body.get("goal_xyz")
    latched = None
    if goal is None:
        goal, latched, _lat = _pick_goal(str(body.get("side") or "R").upper(), tcp,
                                         bool(body.get("latch_goal")), bool(body.get("reset_goal")))
    state = body.get("state")
    if isinstance(state, (list, tuple)) and len(state) == 39:
        st = np.asarray(state, dtype="float32")
        state_mode = "caller_39d"
    else:
        st = scene_state_39(tcp, arm_q=arm_q, object_xyz=obj, goal_xyz=goal)
        state_mode = ("scene_goal_39_norm(13×3 TCP+锁存goal_tcp, 本场景 fine-tune 训练 stats z-score)"
                      if _scene_stats() is not None else
                      "scene_proxy_39d(metaworld量纲投影, 未在Z-MAX场景微调)")
        sc = _scene_stats()
        if sc is not None:
            st = ((st - sc["mean"]) / sc["std"]).astype("float32")
    mod = _get_smolvla()
    if not mod._ST.get("loaded"):
        return {"ok": False, "reason": "SmolVLA 未加载: %s" % (mod._ST.get("reason") or "未知")}
    t0 = time.time()
    try:
        # 不走 /infer 动作队列: 每次都用场景图重新跑 VLM 编码 + 动作头, 保证 ViT 看到的就是这一帧
        instr = str(body.get("instruction") or "put the optical module into the tray slot")
        _side_k = str(body.get("side") or "R").upper()
        _ttl = float(os.environ.get("SMOLVLA_EMB_TTL_S", "0"))
        _now = time.time()
        _c = _EMB_CACHE.get(_side_k)
        _hit = bool((not body.get("no_cache")) and _c and (_now - _c["t"] <= _ttl))
        if hasattr(mod, "_LOCK"):
            with mod._LOCK:
                if _hit:
                    emb = _c["emb"]; enc = {"ms": None, "cached": True}
                else:
                    enc = mod._stage_encode({"tensors": {"image": img}, "instruction": instr})
                    if not enc.get("ok"):
                        return {"ok": False, "reason": "SmolVLA encode 失败: %s"
                                % (enc.get("reason") or enc)}
                    emb = np.load(enc["out_npz"])["embeds"]
                    _EMB_CACHE[_side_k] = {"t": _now, "emb": emb}
                _pt = {"embeds": emb, "state": st}
                if (_scene_stats() or {}).get("l4_state"):
                    _pt["l4_cond"] = st
                pol = mod._stage_policy({"tensors": _pt})
        else:
            if _hit:
                emb = _c["emb"]; enc = {"ms": None, "cached": True}
            else:
                enc = mod._stage_encode({"tensors": {"image": img}, "instruction": instr})
                emb = np.load(enc["out_npz"])["embeds"]
                _EMB_CACHE[_side_k] = {"t": _now, "emb": emb}
            _pt = {"embeds": emb, "state": st}
            if (_scene_stats() or {}).get("l4_state"):
                _pt["l4_cond"] = st
            pol = mod._stage_policy({"tensors": _pt})
        if not pol.get("ok"):
            return {"ok": False, "reason": "SmolVLA policy 失败: %s"
                    % (pol.get("reason") or pol)}
        acts = np.load(pol["out_npz"])["actions"]
        arr = np.asarray(acts, dtype="float32").reshape(-1, int(np.asarray(acts).shape[-1]))
        act = [float(v) for v in arr[0].tolist()]
        out = {"ok": True, "action": act, "out_npz": pol.get("out_npz"),
               "encode_ms": enc.get("ms"), "head_ms": pol.get("ms"),
               "embeds_shape": list(np.asarray(emb).shape),
               "chunk_shape": list(np.asarray(acts).shape),
               "chunk_first4": [[round(float(v), 5) for v in r] for r in arr[:4].tolist()],
               "instruction": instr, "used_queue": False,
               "src": "encode→policy (每次重算, 不走动作队列)"}
    except Exception as e:                                  # noqa: BLE001
        return {"ok": False, "reason": "SmolVLA 场景推理失败: %s: %s" % (type(e).__name__, e),
                "trace": traceback.format_exc()[-1200:]}
    if not out.get("ok"):
        return {"ok": False, "reason": out.get("reason") or "SmolVLA 推理失败",
                "upstream": out}
    act = [float(v) for v in (out.get("action") or [])]
    if len(act) < 4:
        return {"ok": False, "reason": "SmolVLA 输出维度不是 4: %s" % act}
    # 4 维动作 → TCP 增量 (带硬上限, 防越界/一步跳太远)
    raw_mm = [act[0] * MM_PER_UNIT, act[1] * MM_PER_UNIT, act[2] * MM_PER_UNIT]
    delta = [max(-MAX_STEP_MM, min(MAX_STEP_MM, v)) for v in raw_mm]
    # 闭路安全兜底: 距目标 >30mm 且模型增量方向余弦 <0.5 (或幅度<10mm) 时,
    # 退回参考目标方向增量 clip((goal-tcp)/unit, ±0.25) — 仅在模型要跑偏时触发, 防离群失控.
    fallback = False
    goal_dist_mm = None
    try:
        if isinstance(goal, (list, tuple)) and len(goal) >= 3:
            gv = [float(goal[i]) - float(tcp[i]) for i in range(3)]
            dn = sum(v * v for v in gv) ** 0.5
            dm = sum(v * v for v in delta) ** 0.5
            goal_dist_mm = round(dn, 2)
            cos = (sum(delta[i] * gv[i] for i in range(3)) / (dm * dn + 1e-9)) if (dm > 1e-6 and dn > 1e-6) else -1.0
            if dn > 30.0 and (cos < 0.5 or dm < 10.0):
                delta = [max(-MAX_STEP_MM, min(MAX_STEP_MM,
                         max(-MAX_NORM, min(MAX_NORM, gv[i] / MM_PER_UNIT)) * MM_PER_UNIT)) for i in range(3)]
                fallback = True
    except Exception:                                       # noqa: BLE001
        fallback = False
    target = [round(tcp[0] + delta[0], 2), round(tcp[1] + delta[1], 2),
              round(max(5.0, tcp[2] + delta[2]), 2)]
    infer_ms = round((time.time() - t0) * 1000.0, 1)
    res = {
        "ok": True,
        "service": "smolvla-scene-bridge",
        "source": str(body.get("source") or "/space/tray/scene"),
        "side": str(body.get("side") or "R").upper(),
        "image_hw": [int(rgb.shape[0]), int(rgb.shape[1])],
        "image_source": "scene_page_render",
        "state_mode": state_mode,
        "state_39": [round(float(v), 5) for v in st.tolist()],
        "goal_xyz": goal,
        "goal_latched": bool(latched is not None),
        "nearest_sample": latched,
        "state_stats_used": _scene_stats() is not None,
        "state_mapping": "13×3: [eef_xyz(3), quat/aux(4), obj_xyz(3), goal_xyz(3)]; "
                         "x∈[350,950]mm→[0.005,0.083], y∈[-550,1050]mm→[0.528,0.673], z∈[0,400]mm→[0.10,0.20]",
        "tcp_before": tcp,
        "action": [round(v, 5) for v in act[:4]],
        "action_names": ["dx", "dy", "dz", "grip"],
        "mm_per_action_unit": MM_PER_UNIT,
        "max_step_mm": MAX_STEP_MM,
        "delta_mm": [round(v, 2) for v in delta],
        "fallback": bool(fallback), "goal_dist_mm": goal_dist_mm,
        "target_xyz": target,
        "infer_ms": infer_ms,
        "encode_ms": out.get("encode_ms"),
        "emb_cache_hit": bool(_hit), "emb_cache_age_s": round(_now - _c["t"], 2) if _hit else 0.0,
        "head_ms": out.get("head_ms"),
        "embeds_shape": out.get("embeds_shape"),
        "chunk_shape": out.get("chunk_shape"),
        "used_queue": False,
        "instruction": out.get("instruction"),
        "out_npz": out.get("out_npz"),
        "model": ("smolvla_lew_v10_1h/004000 + smolvla_scene_head_vit_left(左手专用, 真实场景图 VLM/ViT 冻结 embeds + l4_cond; " 
                  "VLM frozen; visual tokens pool16; next-keyframe 目标; state via l4_cond token)"
                  if _scene_stats() is not None else "smolvla_lew_v10_1h/004000"),
        "scene_head": (mod._ST.get("scene_head") if hasattr(mod, "_ST") else None),
        "note": ("SmolVLA VLM 看场景页顶视 224 真帧; action head 全量 5330 样本+3轮闭环DAgger fine-tune "
                 "(target=下一关键帧 TCP 增量/180 限 ±0.25, ±45mm/步); 闭环代理仿真(场景参考轨迹 TCP 空间, 非真机) "
                 "cycle_success@30mm 80.6% / val 92.9% (144周期抽样), wp_err_mean 47.8mm; 图像复用400帧缓存; VLM冻结"
                 if _scene_stats() is not None else
                 "SmolVLA ViT 看的是场景页真实离屏渲染图; 状态为 Metaworld 量纲代理投影; "
                 "动作按 180mm/单位换算并限幅 ±45mm, 由场景页 IK 驱动 Three.js"),
        "ms": round((time.time() - t_all) * 1000.0, 1),
    }
    # 留证: 最新场景图 + 推理结果落盘 (便于逐帧排查)
    try:
        os.makedirs(REPORT_DIR, exist_ok=True)
        Image.fromarray(rgb).save(LAST_IMG, quality=90)
        json.dump(res, open(LAST_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        res["evidence_image"] = os.path.relpath(LAST_IMG, ROOT)
        res["evidence_json"] = os.path.relpath(LAST_JSON, ROOT)
    except Exception:                                       # noqa: BLE001
        pass
    return res

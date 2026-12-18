# -*- coding: utf-8 -*-
"""INTACT / DiT 场景图接口桥 — 场景页渲染图 → INTACT-DiT (进程内) → 关节动作块。

口径 (诚实标注):
  · 图像: 场景页 Three.js 离屏渲染 480×480 真帧
  · 条件: 与自动调度 models 阶段 / 状态空间 VEH.5.348 同一套 DiT (Flow-Matching, 806d):
      scene_input = 本帧真图 (hist×3 + goal) + skill_ctx/prev_action (场景样本元数据) + q0 (页面当前关节)
  · 输出: action_chunk [H,8] (DiT 预测的相对关节累积轨迹差分; 前 6 维 = 每步关节增量 rad),
      action = chunk[0], q_target_pred = q0 + 累积预测终点;
  · 驱动侧只用 chunk[0][:6] 做单步增量, 并做硬限幅 (每关节 ±0.15 rad, 绝对 [-π,π]),
    再交给场景页 _driveQ 写 Three.js. 不把未限幅的 8 步累积 q_target_pred 直接下发。
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(ROOT, "reports")
SAMPLE_META = os.path.join(ROOT, "zmax_data", "scene_train", "samples_meta.json")


def _post_json(path, payload=None, timeout=180.0):
    port = os.environ.get("ZMAX_SPACE_PORT") or "8888"
    url = "http://127.0.0.1:%s%s" % (port, path)
    data = json.dumps(payload if payload is not None else {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            code = int(getattr(r, "status", 200) or 200)
        try:
            obj = json.loads(raw)
        except Exception:                                          # noqa: BLE001
            obj = {"ok": False, "err": "non-json: %s" % raw[:200]}
        return code, obj, round((time.time() - t0) * 1000.0, 1)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            obj = json.loads(raw)
        except Exception:                                          # noqa: BLE001
            obj = {"ok": False, "err": raw[:200]}
        return int(e.code), obj, round((time.time() - t0) * 1000.0, 1)
    except Exception as e:                                         # noqa: BLE001
        return 0, {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, round((time.time() - t0) * 1000.0, 1)


def _latest_sample():
    meta = json.load(open(SAMPLE_META, encoding="utf-8"))
    S = meta.get("samples") or []
    if not S:
        raise RuntimeError("samples_meta.json 没有 samples")
    val_idx = [i for i, s in enumerate(S) if (int(s.get("k", 0)) // 40) % 5 == 0]
    i = val_idx[0] if val_idx else 0
    return i, S[i]


_META_CACHE = {}
_GOAL_CACHE = {}


def _sample_bank():
    """加载场景训练样本 (只读一次), 按 side 分组用于找最近状态及其目标 q_goal。"""
    if _META_CACHE.get("samples") is not None:
        return _META_CACHE
    import numpy as np
    meta = json.load(open(SAMPLE_META, encoding="utf-8"))
    S = meta.get("samples") or []
    if not S:
        raise RuntimeError("samples_meta.json 没有 samples")
    _META_CACHE["samples"] = S
    _META_CACHE["by_side"] = {
        sd: np.array([i for i, s in enumerate(S) if str(s.get("side")).upper() == sd], dtype=np.int64)
        for sd in ("R", "L")
    }
    _META_CACHE["q0"] = np.asarray([s["q0"] for s in S], dtype=np.float32)
    return _META_CACHE


def _live_skill_ctx(side: str, q0, latch_goal: bool = False, reset_goal: bool = False):
    """用**当前 q0** 重建 skill_ctx 的 q0 段; 目标 q_goal/wp/progress/grip 从同侧最近
    训练样本借。latch_goal=True 时同一次连续驱动锁死同一目标 (不逐步换最近样本导致
    q_goal 在重复摆盘轨迹间跳变 → DiT 输出 3+rad 越界动作)。"""
    import math
    import numpy as np
    bank = _sample_bank()
    S = bank["samples"]
    idxs = bank["by_side"].get(side)
    if idxs is None or not len(idxs):
        raise RuntimeError("samples_meta 没有 side=%s 样本" % side)
    q = np.asarray(q0, dtype=np.float32).reshape(6)
    need_new = reset_goal or (side not in _GOAL_CACHE) or (not latch_goal)
    if need_new:
        Q = bank["q0"][idxs]
        d = np.linalg.norm(Q - q[None, :], axis=1)
        j = int(idxs[int(d.argmin())])
        s = S[j]
        base = list(s.get("skill_ctx") or [])
        if len(base) < 24:
            base = base + [0.0] * (24 - len(base))
        base = [float(v) for v in base[:24]]
        info = {"index": j, "side": side, "k": s.get("k"), "wp": s.get("wp"),
                "dist_rad": round(float(d.min()), 3), "goal_q": s.get("q_goal"),
                "q0_dist_note": "nearest same-side training q0; skill_ctx[:6] replaced by live q0/π"}
        if latch_goal:
            _GOAL_CACHE[side] = {"skill_base": base, "nearest": info}
    else:
        base = _GOAL_CACHE[side]["skill_base"]
        info = _GOAL_CACHE[side]["nearest"]
    sk = list(base)
    sk[:6] = (q / math.pi).astype(float).tolist()      # ← 关键: q0 必须是当前页面真实关节
    goal_q = info.get("goal_q")
    dist_goal = None
    if isinstance(goal_q, (list, tuple)) and len(goal_q) >= 6:
        gq = np.asarray(goal_q[:6], dtype=np.float32)
        dist_goal = round(float(np.linalg.norm(q - gq)), 3)
    return {"skill_ctx": sk, "nearest": info, "goal_q": goal_q,
            "dist_to_goal_rad": dist_goal, "latched": bool(latch_goal)}


def intact_scene_action(body: dict) -> dict:
    """场景图 + 当前关节 → DiT /chain/flow 真前向 → action_chunk / q_target_pred。"""
    t_all = time.time()
    body = body if isinstance(body, dict) else {}
    side = str(body.get("side") or "R").upper()
    img_src = body.get("image") or body.get("image_b64") or body.get("image_data")
    if not img_src:
        return {"ok": False, "reason": "缺少 image (场景页渲染的 dataURL)"}
    q0 = body.get("q0") or body.get("joints")
    if not isinstance(q0, (list, tuple)) or len(q0) < 6:
        return {"ok": False, "reason": "缺少/非法 q0[6]"}
    try:
        q0 = [float(v) for v in q0[:6]]
    except Exception:                                              # noqa: BLE001
        return {"ok": False, "reason": "缺少/非法 q0[6]"}
    if len(q0) != 6 or any(v != v or abs(v) == float("inf") for v in q0):
        return {"ok": False, "reason": "q0[6] invalid"}

    s64 = str(img_src)
    if "," in s64 and s64.startswith("data:"):
        s64 = s64.split(",", 1)[1]
    try:
        raw = base64.b64decode(s64)
        img_bytes = raw
    except Exception as e:                                         # noqa: BLE001
        return {"ok": False, "reason": "场景图解码失败: %s: %s" % (type(e).__name__, e)}
    fdir = os.path.join(REPORT_DIR, "live_scene_frames")
    os.makedirs(fdir, exist_ok=True)
    img_path = os.path.join(fdir, "intact_%s.jpg" % side)
    with open(img_path, "wb") as f:
        f.write(img_bytes)
    try:
        with open(os.path.join(REPORT_DIR, "intact_scene_last.jpg"), "wb") as f:
            f.write(img_bytes)
    except Exception:                                              # noqa: BLE001
        pass

    live_sk = _live_skill_ctx(side, q0, latch_goal=bool(body.get("latch_goal")),
                              reset_goal=bool(body.get("reset_goal")))
    skill_ctx = live_sk["skill_ctx"]
    prev_action = body.get("prev_action")
    if not isinstance(prev_action, (list, tuple)):
        # 与 live skill 同源: 用最近样本的 prev_action (8D)
        try:
            prev_action = _sample_bank()["samples"][live_sk["nearest"]["index"]].get("prev_action")
        except Exception:                                          # noqa: BLE001
            prev_action = [0.0] * 8
    scene_input = {"image_path": img_path, "skill_ctx": skill_ctx, "q0": q0, "side": side}

    # INTACT 服务可能刚重启尚未加载 -> 先 warmup (已加载时瞬时返回)
    _post_json("/space/model/api/intact/warmup", {}, timeout=180)
    code, flow, wall = _post_json("/space/model/api/intact/chain/flow_goal", {
        "scene_input": scene_input, "steps": 16, "seed": 0, "n_samples": 8, "q0": q0,
    }, timeout=180)
    if code != 200 or not flow.get("ok"):
        return {"ok": False, "service": "intact-scene-bridge",
                "reason": "INTACT /chain/flow_goal 失败: HTTP %s %s" % (code, str(flow)[:300]),
                "http": code}
    chunk = flow.get("action_chunk") or []
    act = flow.get("action") or (chunk[0] if chunk else [])
    try:
        act = [float(v) for v in act]
    except Exception:                                              # noqa: BLE001
        act = []
    chunk0 = []
    if chunk and isinstance(chunk[0], list):
        try:
            chunk0 = [float(v) for v in chunk[0]]
        except Exception:                                          # noqa: BLE001
            chunk0 = []
    if len(chunk0) < 6 and len(act) >= 6:
        chunk0 = act[:6]
    if len(chunk0) < 6:
        return {"ok": False, "service": "intact-scene-bridge",
                "reason": "INTACT action_chunk 首行不足 6 维: %s" % (chunk0 or act)}
    dq6 = chunk0[:6]                                               # 第一步相对关节增量 (rad)
    ms = round((time.time() - t_all) * 1000.0, 1)
    out = {
        "ok": True,
        "service": "intact-scene-bridge",
        "model": "INTACT ViT z_t + SceneGoalDiTHead (216d live cond: z_t+skill_ctx, Flow-Matching)",
        "side": side,
        "q0": q0,
        "dq6": dq6,
        "dq6_note": "DiT action_chunk[0][:6] = 预测单步关节增量 (rad); 场景页限幅 ±0.35rad/步后 _driveQ",
        "skill_ctx_live": [round(float(v), 5) for v in skill_ctx],
        "nearest_sample": live_sk["nearest"],
        "goal_q": live_sk.get("goal_q"),
        "dist_to_goal_rad": live_sk.get("dist_to_goal_rad"),
        "goal_latched": live_sk.get("latched"),
        "action": act,
        "action_chunk_shape": flow.get("action_chunk_shape"),
        "action_chunk0": chunk0,
        "q_target_pred": flow.get("q_target_pred"),
        "action_source": flow.get("action_source"),
        "cond_dim": flow.get("cond_dim"),
        "cond_source": flow.get("cond_source"),
        "out_of_domain": bool(flow.get("out_of_domain", False)),
        "manifold6": flow.get("manifold6"),
        "flow_ms": flow.get("ms"),
        "wall_ms": wall,
        "ms": ms,
        "evidence_source": {"image": "scene_page_render (480x480 Three.js dataURL)",
                            "condition": "z_t(当前帧 INTACT ViT 192d) + skill_ctx(24d: live q0/π + 最近同侧样本锁存 q_goal/grip/progress/wp)",
                            "endpoint": "/space/model/api/intact/chain/flow_goal"},
        "image_path": img_path,
        "evidence_image": "reports/intact_scene_last.jpg",
        "evidence_json": "reports/intact_scene_last.json",
        "scene_sample": {
            "index": live_sk["nearest"]["index"], "k": live_sk["nearest"].get("k"),
            "wp": live_sk["nearest"].get("wp"),
            "nearest_dist_rad": live_sk["nearest"]["dist_rad"],
            "skill_ctx_source": "live q0/π (当前页面关节) + nearest same-side sample q_goal/grip/progress/wp; "
                                "不再整份照搬 sample.skill_ctx",
            "prev_action_source": "body.prev_action" if body.get("prev_action") is not None
            else "samples_meta[nearest].prev_action",
        },
    }
    try:
        with open(os.path.join(REPORT_DIR, "intact_scene_last.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception:                                              # noqa: BLE001
        pass
    return out

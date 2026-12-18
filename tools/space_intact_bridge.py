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

    pick_i, s = _latest_sample()
    skill_ctx = body.get("skill_ctx")
    if not isinstance(skill_ctx, (list, tuple)):
        skill_ctx = s.get("skill_ctx")
    prev_action = body.get("prev_action")
    if not isinstance(prev_action, (list, tuple)):
        prev_action = s.get("prev_action")
    scene_input = {"hist": [img_path, img_path, img_path], "goal": img_path,
                   "skill_ctx": skill_ctx, "prev_action": prev_action, "q0": q0}

    # INTACT 服务可能刚重启尚未加载 -> 先 warmup (已加载时瞬时返回)
    _post_json("/space/model/api/intact/warmup", {}, timeout=180)
    code, flow, wall = _post_json("/space/model/api/intact/chain/flow", {
        "scene_input": scene_input, "steps": 16, "seed": 0, "n_samples": 8, "q0": q0,
    }, timeout=180)
    if code != 200 or not flow.get("ok"):
        return {"ok": False, "service": "intact-scene-bridge",
                "reason": "INTACT /chain/flow 失败: HTTP %s %s" % (code, str(flow)[:300]),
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
        "model": "INTACT + SceneDiTHead (Flow-Matching, 806d cond)",
        "side": side,
        "q0": q0,
        "dq6": dq6,
        "dq6_note": "DiT action_chunk[0][:6] = 预测单步关节增量 (rad); 场景页会再限幅 ±0.15rad 后 _driveQ",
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
        "image_source": "scene_page_render (480x480 Three.js dataURL)",
        "image_path": img_path,
        "evidence_image": "reports/intact_scene_last.jpg",
        "evidence_json": "reports/intact_scene_last.json",
        "scene_sample": {"index": pick_i, "k": s.get("k"),
                         "skill_ctx_source": "body.skill_ctx" if body.get("skill_ctx") is not None
                         else "samples_meta[val_idx[0]].skill_ctx",
                         "prev_action_source": "body.prev_action" if body.get("prev_action") is not None
                         else "samples_meta[val_idx[0]].prev_action"},
    }
    try:
        with open(os.path.join(REPORT_DIR, "intact_scene_last.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception:                                              # noqa: BLE001
        pass
    return out

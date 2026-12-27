# -*- coding: utf-8 -*-
"""总调度服务 (/space/skill/orchestrate) —— 状态空间 VEH.5.522

把「① 视觉引导 → ② 上料(红色拉环直入) → ⑦ 上料翻面(绿色拉环经翻转电机)」
编排成一次自动调度; 不需要人工在场景页点按钮。

调用链:
  VEH.5.522 总调度 (/space/skill/orchestrate)
    → VEH.5.271 动作执行器 (/space/skill/exec)
      → Three.js 场景页指令通道 (/space/tray/scene/cmd.json / cmd_ack)
        → 页面左右臂执行 (_redSideRun / _flipSideRun / runVision)
  感知节点 VEH.5.252 / 规划 VEH.5.261 / 运动规划 VEH.5.267 / 放置 VEH.5.270 /
  翻转 SK13 VEH.5.268 由场景页同一链路调用, 数据口径一致。

接口:
  GET  /space/skill/orchestrate           状态 (hook 安全, 无副作用)
  POST /space/skill/orchestrate {"task":"auto|cycle|vision|red|green",
                                 "limit":1, "wait":false}
       limit=1: 每侧只做 1 件 (调度冒烟); limit=0: 全量
  GET  /space/skill/orchestrate/last.json 最近一次调度记录
"""
from __future__ import annotations

import json
import os
import threading
import time

import space_exec_service as EX
import space_scene_cmd as CMD

SERVICE_PATH = "/space/skill/orchestrate"
NODE_ID = "VEH.5.522"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUN_PATH = os.path.join(ROOT, "zmax_data", "state_space_orchestrator_last.json")
_LOCK = threading.RLock()
_RUN = {"running": False, "run_id": 0, "task": None, "stages": [],
        "ok": None, "err": None, "started_at": None, "finished_at": None,
        "ms": None, "limit": None, "source": "VEH.5.522"}


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _sequence(task):
    t = str(task or "auto").lower()
    if t in ("auto_model", "model_auto", "full_model", "全流程模型摆盘", "模型摆盘", "f5"):
        # F5 全流程: 视觉(YOLO) → 全部模型真前向(INTACT+GoalDiT+SmolVLA) → 模型动作摆盘
        return [("vision", "vision"), ("models", "models"),
                ("model_load", "load_model")]
    if t in ("auto_intact", "intact_auto", "full_intact", "intact摆盘", "f5_intact"):
        # 全流程 INTACT: 视觉(YOLO) → 全部模型真前向 → INTACT GoalDiT action_chunk 真摆盘
        return [("vision", "vision"), ("models", "models"),
                ("intact_load", "load_intact")]
    if t in ("auto", "cycle", "all", "full", "全流程"):
        # 自动调度: 先跑完整模型链 (INTACT+DiT / SmolVLA; YOLO 在 vision 阶段),
        # 再做 ①视觉引导 → ②上料(右手单吸盘 + 左手 ee4 4吸盘) → ⑦上料翻面
        return [("vision", "vision"), ("models", "models"),
                ("red", "load_red"), ("green", "load_green")]
    if t in ("models", "model", "模型", "all_models"):
        return [("models", "models")]
    if t in ("vision", "vis", "视觉引导"):
        return [("vision", "vision")]
    if t in ("red", "load_red", "load", "上料"):
        return [("red", "load_red")]
    if t in ("green", "load_green", "flip_load", "上料翻面"):
        return [("green", "load_green")]
    if t in ("flip", "flip_motor", "set_flip", "flip_theta", "翻转电机"):
        return [("flip", "flip")]
    if t in ("handover", "swap_pan", "change_pan", "换盘"):
        return [("handover", "handover")]
    if t in ("toolchange", "change_tool", "tool_change", "换夹", "换吸盘"):
        return [("toolchange", "toolchange")]
    if t in ("model_load", "load_model", "模型动作摆盘"):
        return [("model_load", "load_model")]
    if t in ("intact_load", "load_intact", "intact摆盘单步"):
        return [("intact_load", "load_intact")]
    raise ValueError("unknown task: %r (use auto|auto_model|auto_intact|cycle|models|vision|red|green|load_model|load_intact)" % task)


def status_payload():
    with _LOCK:
        run = json.loads(json.dumps(_RUN, ensure_ascii=False))
    snap = CMD.snapshot(include_history=5)
    return {
        "ok": True,
        "service": SERVICE_PATH,
        "node_id": NODE_ID,
        "name": "总调度 (自动 视觉引导(YOLO)→全模型(INTACT+DiT+SmolVLA)→上料(单吸盘+4吸盘)→上料翻面)",
        "running": run.get("running"),
        "run": run,
        "scene_connected": snap.get("page_connected"),
        "page_age_s": snap.get("page_age_s"),
        "page": snap.get("page") or {},
        "pending": snap.get("pending"),
        "running_cmd": snap.get("running"),
        "last_cmd": snap.get("last"),
        "real_send": False,
        "api": {
            "status": "GET /space/skill/orchestrate",
            "start": "POST /space/skill/orchestrate {task:auto|vision|red|green,limit:1,wait:false}",
            "last": "GET /space/skill/orchestrate/last.json",
        },
    }


def _post_json(path, payload=None, timeout=180.0):
    """本机 8888 loopback POST JSON (自动调度 models 阶段调用模型/场景服务)."""
    import urllib.error
    import urllib.request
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


def _run_models_stage():
    """自动调度 models 阶段: 启用并真跑全部模型 (YOLO 已在 vision 阶段).

    - SmolVLA (VEH.5.346): 用刚缓存的本帧真实场景图 → ViT 编码 + 动作头 → [dx,dy,dz,grip];
    - INTACT 链 (VEH.5.347/427/436/437/438): 真实权重链路 (保存的真实输入 npz, 与状态空间 hook 同口径);
    - DiT Flow-Matching 动作头 (VEH.5.348): 用本帧真实场景图 + skill_ctx/prev_action → 806d 条件 →
      action_chunk / q_target_pred.
    返回结构化证据; 任一模型失败则 models 阶段 ok=False.
    """
    import base64
    t_all = time.time()
    fp = os.path.join(ROOT, "zmax_data", "state_space", "scene_vision_frames.json")
    if not os.path.isfile(fp):
        raise RuntimeError("缺少本帧场景图: %s (自动调度应先跑 vision 阶段)" % fp)
    fj = json.load(open(fp, encoding="utf-8"))
    frames = fj.get("frames") or []
    if not frames:
        raise RuntimeError("scene_vision_frames.json 没有 frames")
    frame = next((f for f in frames if str(f.get("side")).upper() == "R"), frames[0])
    frameL = next((f for f in frames if str(f.get("side")).upper() == "L"), frame)
    img = frame.get("img") or ""
    imgL = frameL.get("img") or img
    if not img:
        raise RuntimeError("场景帧没有图像数据")
    def _save_live(side, data_url):
        b64s = data_url.split(",", 1)[1] if str(data_url).startswith("data:") else str(data_url)
        p = os.path.join(fdir, "live_%s.jpg" % side)
        with open(p, "wb") as f:
            f.write(base64.b64decode(b64s))
        return p
    fdir = os.path.join(ROOT, "reports", "live_scene_frames")
    os.makedirs(fdir, exist_ok=True)
    rfile = _save_live("R", img)
    lfile = _save_live("L", imgL)

    # 场景训练样本提供 skill_ctx / prev_action (场景侧没有实时标签); q0 优先用场景页真实关节
    meta = json.load(open(os.path.join(ROOT, "zmax_data", "scene_train", "samples_meta.json"),
                          encoding="utf-8"))
    S = meta.get("samples") or []
    if not S:
        raise RuntimeError("samples_meta.json 没有 samples")
    val_idx = [i for i, s in enumerate(S) if (int(s.get("k", 0)) // 40) % 5 == 0]
    pick_i = val_idx[0] if val_idx else 0
    s = S[pick_i]
    try:
        pg = CMD.snapshot(include_history=0).get("page") or {}
    except Exception:                                              # noqa: BLE001
        pg = {}
    rarm = pg.get("R") if isinstance(pg.get("R"), dict) else {}
    q0 = rarm.get("q") if isinstance(rarm.get("q"), list) and len(rarm.get("q")) >= 6 else s.get("q0")
    tcp = rarm.get("tcp") if isinstance(rarm.get("tcp"), list) and len(rarm.get("tcp")) >= 3 else [650.0, -95.0, 430.0]
    q0_src = "scene_page.R.q" if q0 is rarm.get("q") else "samples_meta.q0"
    larm = pg.get("L") if isinstance(pg.get("L"), dict) else {}
    q0l = larm.get("q") if isinstance(larm.get("q"), list) and len(larm.get("q")) >= 6 else s.get("q0")
    tcpl = larm.get("tcp") if isinstance(larm.get("tcp"), list) and len(larm.get("tcp")) >= 3 else [650.0, 95.0, 430.0]
    goal_img = os.path.join(ROOT, "zmax_data", "scene_train", "images", "t%05d.jpg" % int(s.get("goal", 0)))
    if not os.path.isfile(goal_img):
        raise RuntimeError("缺少参考 goal 场景图: %s" % goal_img)
    scene_input = {"image_path": rfile, "goal_image_path": goal_img,
                   "hist_paths": [rfile, rfile, rfile],
                   "skill_ctx": s.get("skill_ctx"), "prev_action": s.get("prev_action"), "q0": q0, "side": "R"}

    models = {}
    # 预加载 INTACT 权重 (服务重启后首次调用需要 ~3s; 已加载时瞬时返回)
    code_w, iw, wall_w = _post_json("/space/model/api/intact/warmup", {}, timeout=180)
    preload = {"intact_warmup": {"ok": bool(iw.get("ok")), "http": code_w, "wall_ms": wall_w,
                                 "load_s": iw.get("load_s"), "device": iw.get("device"),
                                 "reason": iw.get("reason") or iw.get("err")}}
    # ---- INTACT 原生动作头 (VEH.5.348): 真图 224 → ViT z_t + 参考 goal 图 z_goal + skill_ctx → action ----
    code, flow, wall = _post_json("/space/model/api/intact/chain/action_live", {
        "scene_input": scene_input, "q0": q0, "horizon": 8}, timeout=180)
    models["intact_live_veh_5_348"] = {
        "ok": bool(flow.get("ok")), "http": code, "wall_ms": wall, "ms": flow.get("ms"),
        "cond_dim": flow.get("cond_dim"), "cond_source": flow.get("cond_source"),
        "cloud": flow.get("action_source"), "action_source": flow.get("action_source"),
        "model": flow.get("model"), "image_vit": flow.get("image_vit"),
        "z_t_norm": flow.get("z_t_norm"), "image_path": flow.get("image_path"),
        "goal_image_path": flow.get("goal_image_path"),
        "out_of_domain": flow.get("out_of_domain"), "action": flow.get("action"),
        "dq6": flow.get("dq6"), "cycle_len": flow.get("cycle_len"),
        "action_chunk_shape": flow.get("action_chunk_shape"),
        "q_target_pred": flow.get("q_target_pred"), "manifold6": flow.get("manifold6"),
        "reason": flow.get("reason") or flow.get("err"),
    }

    # ---- INTACT 链 (VEH.5.347/427/436/437/438) 也吃同一帧真图 ----
    code, enc, wall = _post_json("/space/model/api/intact/chain/encode", {"scene_input": scene_input}, timeout=120)
    models["intact_encode_veh_5_347"] = {
        "ok": bool(enc.get("ok")), "http": code, "wall_ms": wall, "ms": enc.get("ms"),
        "z_dim": enc.get("z_dim") or (len(enc.get("z") or []) if isinstance(enc.get("z"), list) else None),
        "z_norm": enc.get("z_norm"), "input_npz": enc.get("input_npz"),
        "framework": enc.get("framework"),
        "action_source": enc.get("action_source"),
        "reason": enc.get("reason") or enc.get("err")}
    code, lat, wall = _post_json("/space/model/api/intact/chain/latent",
                                 {"scene_input": scene_input, "_bus_upstream": {"VEH.5.347": {"z": enc.get("z")}}}, timeout=120)
    models["intact_latent_veh_5_427"] = {
        "ok": bool(lat.get("ok")), "http": code, "wall_ms": wall, "ms": lat.get("ms"),
        "dim": lat.get("dim"), "aligned": lat.get("aligned"),
        "upstream_used": lat.get("upstream_used"), "source": lat.get("source"),
        "reason": lat.get("reason") or lat.get("err")}
    code, it, wall = _post_json("/space/model/api/intact/chain/intent",
                                {"scene_input": scene_input,
                                 "_bus_upstream": {"VEH.5.427": {"latent": lat.get("latent")},
                                                   "VEH.5.347": {"z": enc.get("z")}}}, timeout=120)
    models["intact_intent_veh_5_436"] = {
        "ok": bool(it.get("ok")), "http": code, "wall_ms": wall, "ms": it.get("ms"),
        "intent_norm": it.get("intent_norm"), "u_ff_4d": it.get("u_ff_4d"),
        "upstream_used": it.get("upstream_used"),
        "reason": it.get("reason") or it.get("err")}
    code, lo, wall = _post_json("/space/model/api/intact/chain/lora",
                                {"scene_input": scene_input,
                                 "_bus_upstream": {"VEH.5.427": {"latent": lat.get("latent")}}}, timeout=120)
    models["intact_lora_veh_5_437"] = {
        "ok": bool(lo.get("ok")), "http": code, "wall_ms": wall, "ms": lo.get("ms"),
        "dim": lo.get("dim"), "lora2_adapter_found": lo.get("lora2_adapter_found"),
        "applied": lo.get("applied"), "reason": lo.get("reason") or lo.get("err")}
    code, ma, wall = _post_json("/space/model/api/intact/chain/manifold",
                               {"scene_input": scene_input,
                                "_bus_upstream": {"VEH.5.437": {"u_lora": lo.get("u_lora")}}}, timeout=120)
    models["intact_manifold_veh_5_438"] = {
        "ok": bool(ma.get("ok")), "http": code, "wall_ms": wall, "ms": ma.get("ms"),
        "manifold6": ma.get("manifold6"), "z_in_dim": ma.get("z_in_dim"),
        "upstream_node": ma.get("upstream_node"),
        "reason": ma.get("reason") or ma.get("err")}

    # ---- SmolVLA (VEH.5.346): 左手 L 真实场景图 → VLM ViT + 左手 action head → [dx,dy,dz,grip] ----
    code, sm, wall = _post_json("/space/tray/scene/smolvla_action", {
        "image": imgL, "side": "L", "tcp": tcpl,
        "instruction": "put the optical module into the tray slot"}, timeout=180)
    models["smolvla_scene_veh_5_346"] = {
        "ok": bool(sm.get("ok")), "http": code, "wall_ms": wall, "infer_ms": sm.get("infer_ms"),
        "encode_ms": sm.get("encode_ms"), "head_ms": sm.get("head_ms"),
        "action": sm.get("action"), "delta_mm": sm.get("delta_mm"),
        "target_tcp": sm.get("target_xyz") or sm.get("target_tcp"), "embeds_shape": sm.get("embeds_shape"),
        "used_queue": sm.get("used_queue"), "state_mode": sm.get("state_mode"),
        "side": "L", "model": sm.get("model"),
        "reason": sm.get("reason") or sm.get("err")}

    ok_all = all(bool(v.get("ok")) for v in models.values())
    bad = [k for k, v in models.items() if not v.get("ok")]
    out = {
        "ok": ok_all,
        "models": models,
        "preload": preload,
        "scene_frames": {"path": fp, "updated_at": fj.get("updated_at"),
                         "image_source": "live /space/tray/scene/yolo_vision 缓存 (网页 Three.js 离屏渲染)"},
        "scene_sample": {"index": pick_i, "k": s.get("k"),
                         "skill_ctx_source": "samples_meta[val_idx[0]].skill_ctx",
                         "prev_action_source": "samples_meta[val_idx[0]].prev_action",
                         "q0_source": q0_src, "q0": q0, "tcp": tcp},
        "note": ("自动调度 models 阶段: YOLO 在 vision 阶段真前向; SmolVLA 左手 L 真图→VLM ViT→左手 action head; "
                 "INTACT 右手 R 真图→INTACT ViT z_t/z_goal→intent_actor (intact_scene_vit_r) 真前向; "
                 "已禁用 SceneGoalDiTHead; 场景驱动分流: 左=SmolVLA, 右=INTACT"),
        "ms": round((time.time() - t_all) * 1000.0, 1),
    }
    if bad:
        out["err"] = "模型失败: " + ", ".join(bad)
    try:
        _atomic_write(os.path.join(ROOT, "reports", "models_stage_last.json"), out)
    except Exception:                                              # noqa: BLE001
        pass
    return out


def _run_task(run_id, task, limit, timeout, params=None):
    seq = _sequence(task)
    params = params if isinstance(params, dict) else {}
    t_all = time.time()
    stages = _RUN["stages"]
    ok_all = True
    err_all = None
    for name, action in seq:
        st = {"name": name, "action": action, "ok": None, "ms": None,
              "cmd_id": None, "started_at": _now_iso(), "err": None, "result": None}
        with _LOCK:
            stages.append(st)
        t0 = time.time()
        if action == "models":
            try:
                mr = _run_models_stage()
                st["ok"] = bool(mr.get("ok"))
                st["err"] = mr.get("err")
                st["result"] = mr
            except Exception as e:                                 # noqa: BLE001
                st["ok"] = False
                st["err"] = "models: %s: %s" % (type(e).__name__, e)
            st["ms"] = round((time.time() - t0) * 1000.0, 1)
            st["finished_at"] = _now_iso()
            if not st["ok"]:
                ok_all = False
                err_all = st.get("err") or "stage models failed"
                break
            continue
        try:
            body = {"op": "action", "action": action, "wait": True, "timeout": timeout}
            if limit is not None and action in ("load_red", "load_green", "load_model", "load_intact"):
                body["limit"] = limit
            for _k in ("theta", "deg", "side", "sides", "target_type", "target"):
                if params.get(_k) is not None:
                    body[_k] = params[_k]
            r = EX.exec_api(body)
            cmd = r.get("cmd") or {}
            st["cmd_id"] = cmd.get("id")
            res = r.get("result") or {}
            inner = res.get("result") if isinstance(res.get("result"), dict) else {}
            st["ok"] = bool(r.get("ok"))
            st["err"] = r.get("err") or res.get("err")
            st["result"] = {k: inner.get(k) for k in
                            ("action", "frozen", "done", "total", "limit", "stat",
                             "side", "placed", "results", "model", "mode", "steps",
                             "reason", "chunks", "attach", "carried", "theta",
                             "units", "skipped", "detail", "state") if k in inner}
            if inner.get("done") is not None:
                st["done"] = inner.get("done")
            if inner.get("total") is not None:
                st["total"] = inner.get("total")
        except Exception as e:                                     # noqa: BLE001
            st["ok"] = False
            st["err"] = "%s: %s" % (type(e).__name__, e)
        st["ms"] = round((time.time() - t0) * 1000, 1)
        st["finished_at"] = _now_iso()
        if not st["ok"]:
            ok_all = False
            err_all = st.get("err") or ("stage %s failed" % name)
            break
    with _LOCK:
        _RUN.update({"running": False, "ok": ok_all, "err": err_all,
                     "finished_at": _now_iso(),
                     "ms": round((time.time() - t_all) * 1000, 1),
                     "run_id": run_id})
        snap = json.loads(json.dumps(_RUN, ensure_ascii=False))
    snap["scene"] = CMD.snapshot(include_history=1).get("page")
    try:
        _atomic_write(RUN_PATH, snap)
    except Exception:                                              # noqa: BLE001
        pass


def orchestrate_api(body):
    global _RUN
    body = body if isinstance(body, dict) else {}
    try:
        seq = _sequence(body.get("task") or body.get("action") or "auto")
    except Exception as e:                                         # noqa: BLE001
        return {"ok": False, "service": SERVICE_PATH, "node_id": NODE_ID, "err": str(e)}
    try:
        if not EX.status_payload().get("scene_connected"):
            return {"ok": False, "service": SERVICE_PATH, "node_id": NODE_ID,
                    "err": "场景页未连接: 请先打开并保持 http://127.0.0.1:8888/space/tray/scene 页面在线",
                    "scene_connected": False}
    except Exception:                                              # noqa: BLE001
        pass
    with _LOCK:
        if _RUN.get("running"):
            return {"ok": False, "service": SERVICE_PATH, "node_id": NODE_ID,
                    "err": "orchestrator busy", "running": True, "run": _RUN}
        if body.get("limit") is None:
            limit = 1 if any(a in ("load_red", "load_green", "load_model", "load_intact") for _, a in seq) else None
        else:
            limit = max(0, int(body.get("limit") or 0))
        timeout = float(body.get("timeout") or 180.0)
        extra = {k: body.get(k) for k in ("theta", "deg", "side", "sides", "target_type", "target")
                 if body.get(k) is not None}
        run_id = int(_RUN.get("run_id") or 0) + 1
        _RUN = {"running": True, "run_id": run_id,
                "task": str(body.get("task") or "auto"),
                "limit": limit, "stages": [], "ok": None, "err": None,
                "started_at": _now_iso(), "finished_at": None, "ms": None,
                "source": "VEH.5.522"}
    th = threading.Thread(target=_run_task, args=(run_id, body.get("task") or "auto", limit, timeout, extra),
                          name="orchestrator-%d" % run_id, daemon=True)
    th.start()
    if body.get("wait"):
        th.join(timeout + 5.0)
        with _LOCK:
            run = json.loads(json.dumps(_RUN, ensure_ascii=False))
        out = {"ok": bool(run.get("ok")), "service": SERVICE_PATH, "node_id": NODE_ID,
               "run": run, "started": True}
        if run.get("running"):
            out.update({"ok": False, "err": "still running"})
        return out
    return {"ok": True, "service": SERVICE_PATH, "node_id": NODE_ID,
            "accepted": True, "run_id": run_id, "task": _RUN.get("task"),
            "limit": limit, "sequence": [a for _, a in seq],
            "started": True}

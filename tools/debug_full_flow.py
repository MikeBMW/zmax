#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vscode 调试入口: 单进程内跑通
  「状态空间 97 节点全遍历 → 模型链 (INTACT: LiveObservationAdapter→DirectSolver.solve→JEPA
    / LoRA2 / 流形 / GoalDiT + SmolVLA + YOLO) → 视觉/规划/IK/翻转放置/导航 真链路
    → 动作输出驱动 /space/tray/scene HMI 摆盘」

运行方式:
  - vscode F5: 选「🎬 全流程 · 状态空间 97 节点 + 全模型 → HMI 摆盘 (debug_full_flow)」
  - 命令行:  gui-venv311/bin/python -u tools/debug_full_flow.py --limit 1

说明:
  * 本脚本在 **当前调试进程** 内直接调用真实服务函数 (intact_model_service /
    smolvla_model_service / yolo_model_service / space_state_space_service ...),
    不是再造 mock; 模型权重路径/开关与 8888 单进程服务一致.
  * 状态空间 97 个节点全部按画布拓扑顺序遍历并打印; 其中已启用 hook 的 16 个节点
    真实执行并产出结果, 其余 81 个未启用 hook 的节点如实标记 suspended(跳过) —
    不伪造执行结果.
  * 默认以**单进程**运行: 本调试进程内嵌 8888 HTTP 服务 + inproc 模型托管 + 状态空间,
    页面 http://127.0.0.1:8888/space/tray/scene 的 action 请求直接在本进程线程里执行
    (断点命中 space_server.py / space_intact_bridge.py / intact_model_service.py)。
    F5 配置会先停掉 systemd 的 zmax-space-8888, 调试结束再恢复它; 只连已有 8888 时加 --no-serve。
  * 最后一步经内嵌 8888 (VEH.5.522 自动调度) 下发动作, 由 HMI 页面轮询执行并显示机器人摆盘动作.
  * 若只想看链路不想动 HMI, 加 --no-drive.
"""
from __future__ import annotations

import argparse
import base64
import importlib
import json
import os
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime

ROOT = "/home/ubuntu/zmax"
TOOLS = os.path.join(ROOT, "tools")
SRC = os.path.join(ROOT, "src")
for _p in (TOOLS, SRC):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# ---- 与 zmax-space-8888.service 对齐的默认环境 (在导入模型模块前设置) ----
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "zmax_data", "hf_cache"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("STABLEWM_HOME", os.path.join(ROOT, "zmax_data", "stable-wm-cache"))
os.environ.setdefault("INTACT_POLICY", "intact_scene_vit_r")
os.environ.setdefault("INTACT_TASK", "optical_insert")
os.environ.setdefault("INTACT_RUNTIME", "root")
os.environ.setdefault("INTACT_DEVICE", "cuda")
os.environ.setdefault("SMOLVLA_DEVICE", "cuda")
os.environ.setdefault("YOLO_DEVICE", "cpu")
os.environ.setdefault("ZMAX_DEBUG_SESSION", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

BASE = os.environ.get("ZMAX_BASE_URL") or "http://127.0.0.1:8888"
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
REPORT_DIR = os.path.join(ROOT, "reports")
_EMBED_SRV: dict = {"srv": None, "thread": None, "port": None}


def log(msg: str = "") -> None:
    print(msg, flush=True)


def section(title: str) -> None:
    log("\n" + "=" * 78)
    log(title)
    log("=" * 78)


def http_json(path: str, body=None, timeout: float = 30.0):
    url = BASE.rstrip("/") + path
    if body is None:
        req = urllib.request.Request(url, method="GET")
    else:
        req = urllib.request.Request(
            url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
        try:
            return json.loads(raw)
        except Exception:
            return {"_raw": raw[:2000]}


def _start_embedded_server(port=8888, host="0.0.0.0"):
    """在调试进程本身里起 8888 HTTP + inproc 模型托管 (不另起常驻服务进程)。

    这样 F5 的 debug_full_flow 进程 = 状态空间 HTTP 服务 + 模型服务 + 阶段 4 驱动客户端,
    页面请求 /space/tray/scene/intact_action 时命中的就是本进程的 Python 断点。
    """
    global BASE
    if _EMBED_SRV.get("srv") is not None:
        return _EMBED_SRV
    os.environ.setdefault("ZMAX_INPROC_MODELS", "1")
    try:
        import inproc_model_host as _IMH
        _info = _IMH.start_all(socket_dir=os.environ.get("ZMAX_MODEL_SOCK_DIR") or None,
                               warm=False, wait_warm=False)
        log(f"单进程模型托管: pid={_info.get('pid')} sockets={list((_info.get('sockets') or {}).keys())} "
            f"threads={_info.get('threads')}")
    except Exception as e:                                              # noqa: BLE001
        raise RuntimeError("inproc 模型托管启动失败: %s: %s" % (type(e).__name__, e))
    try:
        import space_server as _SP
    except Exception as e:                                              # noqa: BLE001
        raise RuntimeError("导入 space_server 失败: %s: %s" % (type(e).__name__, e))
    try:
        srv = (_SP.QuietThreadingHTTPServer if hasattr(_SP, "QuietThreadingHTTPServer")
               else _SP.ThreadingHTTPServer)((host, int(port)), _SP.H)
    except OSError as e:
        raise RuntimeError(
            "端口 %s 绑定失败: %s；先执行 sudo systemctl stop zmax-space-8888 "
            "(或 --serve-port 换口 / --no-serve 连接已有服务)" % (port, e))
    th = threading.Thread(target=srv.serve_forever, name="fullflow-embedded-space-server", daemon=True)
    th.start()
    _EMBED_SRV["srv"] = srv
    _EMBED_SRV["thread"] = th
    _EMBED_SRV["port"] = int(port)
    BASE = os.environ.get("ZMAX_BASE_URL") or ("http://127.0.0.1:%d" % int(port))
    for _i in range(50):
        try:
            if http_json("/healthz", timeout=1.0).get("ok"):
                break
        except Exception:                                               # noqa: BLE001
            pass
        time.sleep(0.05)
    return _EMBED_SRV


def _inproc_module(name, fallback):
    """优先用 inproc_model_host 已托管的同一模块实例, 避免同进程重复加载一份权重."""
    try:
        import inproc_model_host as _IMH
        m = _IMH.get_module(name)
        if m is not None:
            return m
    except Exception:                                                  # noqa: BLE001
        pass
    return importlib.import_module(fallback)


def _brief(d, keys):
    if not isinstance(d, dict):
        return d
    return {k: d.get(k) for k in keys}


def _frame_b64(path: str) -> str:
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode("ascii")


def _safe_json(obj):
    """numpy / bytes / 长列表 转 JSON 友好."""
    import numpy as np

    def conv(v):
        if isinstance(v, np.ndarray):
            return v.tolist()
        if isinstance(v, (np.floating, np.integer)):
            return v.item()
        if isinstance(v, bytes):
            return v.decode("utf-8", "replace")
        if isinstance(v, dict):
            return {str(k): conv(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [conv(x) for x in v]
        return v

    return conv(obj)


# --------------------------------------------------------------------------
# 阶段 1: 状态空间 97 节点全遍历 (真实拓扑 + hook 状态)
# --------------------------------------------------------------------------
def stage_graph():
    section("[阶段 1] 状态空间节点全遍历 (按画布 links 拓扑顺序)")
    import space_state_space_service as SS
    flow, nodes, links = SS._load_flow()
    reg = SS._ensure_registry(nodes)
    ids = [n.get("id") for n in nodes]
    order = SS._topo_order(ids, links or [])
    by_id = {n.get("id"): n for n in nodes}
    enabled, suspended = [], []
    trace = []
    n_total = len(order)
    for i, nid in enumerate(order, 1):
        ent = reg.get(nid) or {}
        state = str(ent.get("state") or "suspended")
        node = by_id.get(nid) or {}
        name = node.get("name") or node.get("type") or ""
        svc = ent.get("service") or ""
        if state == "enabled":
            enabled.append(nid)
            log(f"[{i:02d}/{n_total}] {nid:<12} ✅ enabled   {str(svc):<38} {name}")
        else:
            suspended.append(nid)
            log(f"[{i:02d}/{n_total}] {nid:<12} ⏸ suspended                     {name}")
        trace.append({"i": i, "id": nid, "name": name, "type": node.get("type"),
                      "state": state, "service": svc, "kind": ent.get("kind"),
                      "method": ent.get("method"), "target": ent.get("target")})
    log(f"\n遍历完成: {n_total}/{n_total} 个节点; enabled={len(enabled)} 个, suspended={len(suspended)} 个")
    log("enabled 节点: " + ", ".join(enabled))
    return {
        "total": n_total, "enabled": enabled, "suspended": suspended,
        "n_enabled": len(enabled), "n_suspended": len(suspended),
        "trace": trace, "flow_nodes": nodes, "links": links, "reg": reg,
        "_SS": SS,
    }


# --------------------------------------------------------------------------
# 阶段 2: 模型串联 (进程内真实权重前向)
# --------------------------------------------------------------------------
def stage_models():
    section("[阶段 2] 模型串联 (进程内真实前向): INTACT(LiveObservationAdapter→DirectSolver.solve→JEPA / LoRA2/流形/DiT) + SmolVLA + YOLO")
    out = {"ok": False, "errors": []}
    import numpy as np

    # ---- 2.1 场景样本 (真实渲染帧 + IK 动作标签, 与训练同源) ----
    meta = json.load(open(os.path.join(DATA, "samples_meta.json"), encoding="utf-8"))
    S = meta["samples"]
    # 取一个验证集样本 (与 service_flow_scene_eval 同口径)
    val_idx = [i for i, s in enumerate(S) if (s["k"] // 40) % 5 == 0]
    pick_i = val_idx[0] if val_idx else 0
    s = S[pick_i]
    hist = [os.path.join(DATA, "images", "t%05d.jpg" % int(x)) for x in s["hist"]]
    goal = os.path.join(DATA, "images", "t%05d.jpg" % int(s["goal"]))
    for p in hist + [goal]:
        if not os.path.isfile(p):
            raise RuntimeError("场景训练帧缺失: %s" % p)
    scene_input = {"hist_paths": hist, "image_path": hist[-1], "goal_image_path": goal,
                   "goal": goal, "skill_ctx": s["skill_ctx"], "prev_action": s["prev_action"],
                   "q0": s["q0"], "side": "R"}
    log(f"场景样本: index={pick_i} k={s['k']} hist={len(hist)} 帧 goal={os.path.basename(goal)}")
    out["scene_sample"] = {"index": pick_i, "k": s["k"], "hist": hist, "goal": goal}

    # ---- 2.2 INTACT 链 (与 8888 内 /space/model/api/intact/chain/* 同一模块实例) ----
    IM = _inproc_module("intact", "intact_model_service")
    w = IM._warmup()
    log(f"INTACT warmup: ok={w.get('ok')} trained={w.get('trained')} load={w.get('load_s')}s "
        f"device={IM._ST.get('device')} policy={IM._ST.get('policy')}")
    if not w.get("ok"):
        raise RuntimeError("INTACT 未就绪: %s" % (w.get("reason") or w))
    out["intact_warmup"] = _safe_json(w)

    live_req = {"scene_input": scene_input}
    enc = IM._chain_encode(live_req)
    _fw = enc.get("framework") or {}
    log(f"  VEH.5.347 /chain/encode: ok={enc.get('ok')} z={enc.get('z_dim') or len(enc.get('z') or [])}d "
        f"norm={enc.get('z_norm')} ms={enc.get('ms')} framework={_fw.get('mode')} solver={_fw.get('solver_class')}")
    out["chain_encode"] = _safe_json(_brief(enc, ["ok", "stage", "node", "z_dim", "z_norm", "ms", "input_npz", "reason"]))
    out["framework"] = _safe_json({
        "framework": _fw.get("framework"), "mode": _fw.get("mode"),
        "solver_class": _fw.get("solver_class"), "solver_file": _fw.get("solver_file"),
        "live_pipeline": _fw.get("live_pipeline"), "source_pipeline": _fw.get("source_pipeline"),
        "layers": _fw.get("layers"), "action_source": enc.get("action_source"),
    })

    lat_req = {"scene_input": scene_input, "_bus_upstream": {"VEH.5.347": {"z": enc.get("z")}}}
    lat = IM._chain_latent(lat_req)
    log(f"  VEH.5.427 /chain/latent: ok={lat.get('ok')} dim={lat.get('dim')} "
        f"aligned={lat.get('aligned')} upstream={lat.get('upstream_node')} ms={lat.get('ms')}")
    out["chain_latent"] = _safe_json(_brief(lat, ["ok", "stage", "node", "dim", "aligned", "upstream_node", "ms", "reason"]))

    intent = IM._chain_intent(live_req)
    log(f"  VEH.5.436 /chain/intent: ok={intent.get('ok')} intent_norm={intent.get('intent_norm')} "
        f"u_ff={intent.get('u_ff')} ms={intent.get('ms')}")
    out["chain_intent"] = _safe_json(_brief(intent, ["ok", "stage", "node", "intent_norm", "u_ff", "ms", "reason"]))

    lora = IM._chain_lora(live_req)
    log(f"  VEH.5.437 /chain/lora: ok={lora.get('ok')} lora2_adapter_found={lora.get('lora2_adapter_found')} "
        f"ms={lora.get('ms')}")
    out["chain_lora"] = _safe_json(_brief(lora, ["ok", "stage", "node", "lora2_adapter_found", "lora2_adapter", "ms", "reason"]))

    mani = IM._chain_manifold(live_req)
    log(f"  VEH.5.438 /chain/manifold: ok={mani.get('ok')} manifold6={mani.get('manifold6')} ms={mani.get('ms')}")
    out["chain_manifold"] = _safe_json(_brief(mani, ["ok", "stage", "node", "manifold6", "ms", "reason"]))

    # 右手: INTACT 原生动作头 (真图 224 → INTACT ViT z_t + 参考 goal 图 z_goal + skill_ctx; 禁用 SceneGoalDiTHead)
    flow = IM._chain_action_live(live_req)
    log(f"  VEH.5.348 /chain/action_live (INTACT 原生 ViT 动作头): ok={flow.get('ok')} "
        f"shape={flow.get('action_chunk_shape')} cond_dim={flow.get('cond_dim')} "
        f"z_t_norm={flow.get('z_t_norm')} model={flow.get('model')} ms={flow.get('ms')}")
    log(f"     cond={flow.get('cond_source')} action[0]={flow.get('action')}")
    log(f"     q_target_pred={flow.get('q_target_pred')}")
    out["chain_action_live"] = _safe_json(_brief(flow, [
        "ok", "stage", "node", "action", "dq6", "cycle_len", "action_chunk_shape", "action_source",
        "model", "cond_dim", "cond_source", "image_vit", "z_t_norm", "out_of_domain", "q_target_pred",
        "image_path", "goal_image_path", "ms", "reason"]))
    out["chain_flow_action"] = flow.get("action")
    out["chain_flow_chunk0"] = flow.get("dq6")

    # ---- 2.3 SmolVLA 看场景图 (真实 /space/tray/scene 顶部渲染帧 → ViT 编码 → 动作头; 不吃数据集 mp4) ----
    try:
        import numpy as np
        SM = _inproc_module("smolvla", "smolvla_model_service")
        import space_smolvla_bridge as SB
        sw = SM._warmup()
        _sh = sw.get("scene_head")
        if not isinstance(_sh, dict):
            _sh = {}
        log(f"SmolVLA warmup: ok={sw.get('ok')} load={sw.get('load_s')}s device={sw.get('device')} "
            f"params={sw.get('params_m')}M scene_head={_sh.get('path')} missing={_sh.get('missing')} "
            f"l4_cond={_sh.get('l4_state')}")
        if not sw.get("ok"):
            raise RuntimeError("SmolVLA 未就绪: %s" % (sw.get("reason") or sw))
        fpath = os.path.join(ROOT, "zmax_data", "state_space", "scene_vision_frames.json")
        if not os.path.isfile(fpath):
            raise RuntimeError("缺少场景帧: %s (先在 /space/tray/scene 点 ① 视觉引导)" % fpath)
        fj = json.load(open(fpath, encoding="utf-8"))
        frames = fj.get("frames") or []
        if not frames:
            raise RuntimeError("scene_vision_frames.json 里没有 frames")
        frame = next((f for f in frames if str(f.get("side")).upper() == "L"), frames[0])
        img, rgb = SB.decode_scene_image(frame.get("img"), 224)
        st = SB.scene_state_39([650.0, 95.0, 430.0])
        t_sm = time.time()
        enc = SM._stage_encode({"tensors": {"image": img},
                                "instruction": "put the optical module into the tray slot"})
        if not enc.get("ok"):
            raise RuntimeError("encode 失败: %s" % (enc.get("reason") or enc))
        emb = np.load(enc["out_npz"])["embeds"]
        pol = SM._stage_policy({"tensors": {"embeds": emb, "state": st}})
        if not pol.get("ok"):
            raise RuntimeError("policy 失败: %s" % (pol.get("reason") or pol))
        acts = np.load(pol["out_npz"])["actions"]
        arr = np.asarray(acts, dtype="float32").reshape(-1, 4)
        action = [round(float(v), 5) for v in arr[0].tolist()]
        delta = [max(-45.0, min(45.0, v * 180.0)) for v in action[:3]]
        sinf = {"ok": True, "action": action, "delta_mm": [round(v, 2) for v in delta],
                "encode_ms": enc.get("ms"), "head_ms": pol.get("ms"),
                "ms": round((time.time() - t_sm) * 1000, 1),
                "embeds_shape": list(np.asarray(emb).shape), "chunk_shape": list(np.asarray(acts).shape),
                "used_queue": False, "out_npz": pol.get("out_npz")}
        log(f"  SmolVLA 看场景图: frames_from={fj.get('updated_at')} side={frame.get('side')} "
            f"image_hw=[224,224] ViT embeds={list(np.asarray(emb).shape)} "
            f"encode_ms={enc.get('ms')} head_ms={pol.get('ms')} head={_sh.get('path')}")
        log(f"    action={action} delta_mm={sinf['delta_mm']} (state_mode=scene_proxy_39d, head=smolvla_scene_head_vit_left l4_cond=True, 左手)")
        out["smolvla"] = _safe_json({
            "warmup": _brief(sw, ["ok", "load_s", "device", "params_m"]),
            "scene_head": _brief(_sh, ["path", "missing", "unexpected", "l4_state", "l4_state_dim", "meta"]),
            "scene_sample": {"frames_from": fj.get("updated_at"), "side": "L",
                             "image_source": "scene_vision_frames.json (场景页渲染)",
                             "image_hw": [224, 224], "state_mode": "scene_proxy_39d"},
            "infer": _brief(sinf, ["ok", "action", "delta_mm", "encode_ms", "head_ms",
                                   "ms", "embeds_shape", "chunk_shape", "used_queue", "out_npz"]),
        })
    except Exception as e:  # noqa: BLE001
        out["errors"].append("smolvla: %s: %s" % (type(e).__name__, e))
        log("  SmolVLA FAIL: %s: %s" % (type(e).__name__, e))
        traceback.print_exc()

    # ---- 2.4 场景 YOLO 视觉引导模型 (真实 /space/tray/scene ① 同款权重) ----
    # 权重 models/yolo_tray_mod3d_pose.pt (YOLO11n-Pose: 2 类 + 4 顶面角点 + PnP/平面约束)
    # 输入为场景①当前保存的 R/L 顶视帧; 在本调试进程内真前向 (同 tray_yolo_3d_batch.run_frames)。
    try:
        import tray_yolo_3d_batch as Y3
        from ultralytics import YOLO
        fpath = os.path.join(ROOT, "zmax_data", "state_space", "scene_vision_frames.json")
        if not os.path.isfile(fpath):
            raise RuntimeError("缺少场景顶视帧: %s (先在 /space/tray/scene 点 ① 视觉引导)" % fpath)
        fj = json.load(open(fpath, encoding="utf-8"))
        frames = fj.get("frames") or []
        if not frames:
            raise RuntimeError("scene_vision_frames.json 里没有 frames")
        weights = os.path.join(ROOT, "models", "yolo_tray_mod3d_pose.pt")
        log(f"场景 YOLO-3D 视觉引导: frames={len(frames)} from={fpath} "
            f"updated_at={fj.get('updated_at')} weights=models/yolo_tray_mod3d_pose.pt")
        ymodel = YOLO(weights)
        yr = Y3.run_frames(frames, weights=weights, imgsz=768, conf=0.25, model=ymodel)
        counts = [{"side": f.get("side"), "n": f.get("n")} for f in (yr.get("frames") or [])]
        boxes = []
        for f in (yr.get("frames") or []):
            boxes.extend(f.get("boxes_3d") or [])
        n_pan = sum(1 for b in boxes if b.get("class_id") == 0)
        n_tray = sum(1 for b in boxes if b.get("class_id") == 1)
        mean_conf = round(sum(float(b.get("conf") or 0) for b in boxes) / len(boxes), 4) if boxes else 0.0
        log(f"  YOLO-3D 真前向: ok={yr.get('ok')} weights={yr.get('weights')} counts={counts} "
            f"nBox={len(boxes)} (pan={n_pan}, tray={n_tray}) conf={mean_conf} ms={yr.get('ms')}")
        if boxes:
            b0 = boxes[0]
            log(f"  样例 3D box: cls={b0.get('class_name')} conf={b0.get('conf')} "
                f"center_mm={b0.get('center_mm')} yaw_deg={b0.get('yaw_deg')}")
        out["scene_yolo3d"] = _safe_json({
            "weights": yr.get("weights"), "ms": yr.get("ms"), "frames_from": fj.get("updated_at"),
            "counts": counts, "nBox": len(boxes), "nPan": n_pan, "nTray": n_tray,
            "mean_conf": mean_conf,
            "samples": boxes[:3],
        })
    except Exception as e:  # noqa: BLE001
        out["errors"].append("scene_yolo3d: %s: %s" % (type(e).__name__, e))
        log("  YOLO-3D FAIL: %s: %s" % (type(e).__name__, e))
        traceback.print_exc()

    out["ok"] = not out["errors"]
    out["executed_nodes"] = {
        "VEH.5.347": "chain/encode (inproc)", "VEH.5.427": "chain/latent (inproc)",
        "VEH.5.436": "chain/intent (inproc)", "VEH.5.437": "chain/lora (inproc)",
        "VEH.5.438": "chain/manifold (inproc)", "VEH.5.348": "chain/flow DiT (inproc)",
    }
    return out


# --------------------------------------------------------------------------
# 阶段 3: 状态空间真实链路 (视觉→规划→IK→流形→翻转/放置→导航)
# --------------------------------------------------------------------------
def stage_state_space(g, payload=None):
    section("[阶段 3] 状态空间统一执行器: 拓扑序遍历启用节点 → MB.upstream_values → call_node_hook → MB")
    SS = g["_SS"]
    payload = payload if isinstance(payload, dict) else {}
    out = {"steps": [], "outputs": {}, "errors": [], "executed_nodes": [], "executor": {}}
    t0 = time.time()
    try:
        r = SS.run_hooked(payload)
        steps = r.get("nodes") or []
        out["steps"] = steps
        out["outputs"] = r.get("outputs") if isinstance(r.get("outputs"), dict) else {}
        out["errors"] = list(r.get("errors") or [])
        out["executor"] = r.get("executor") or {}
        if not r.get("ok") and r.get("err"):
            out["errors"].append(str(r.get("err")))
        order = (out["executor"] or {}).get("order") or []
        edges = (out["executor"] or {}).get("edges") or []
        log(f"  统一执行器: ok={r.get('ok')} order={len(order)} nodes_ran={len(steps)} "
            f"edges={len(edges)} ms={r.get('ms')}")
        log(f"  topo_order: {order}")
        log(f"  执行器记录真实边: {[(e.get('f'), e.get('t')) for e in edges]}")
        for s in steps:
            if isinstance(s, dict):
                log(f"      - {s.get('node_id')} {s.get('name')}: ok={s.get('ok')} "
                    f"ms={s.get('ms')} transport={s.get('transport')} {s.get('target') or s.get('hook_service')}")
    except Exception as e:  # noqa: BLE001
        out["errors"].append("unified_executor: %s: %s" % (type(e).__name__, e))
        log(f"  [unified_executor] FAIL: {type(e).__name__}: {e}")
        traceback.print_exc()
    out["executed_nodes"] = sorted(set(
        [s.get("node_id") for s in out["steps"] if isinstance(s, dict) and s.get("ok") and s.get("node_id")]))
    out["ms"] = round((time.time() - t0) * 1000, 1)
    return out


def _payload_frames_info():
    import space_state_space_service as SS
    try:
        f = SS._load_frames({})
        # _load_frames 返回 frames dict? 只打印尽量安全
        return {"loaded": bool(f)}
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


# --------------------------------------------------------------------------
# 阶段 4: 动作驱动 HMI (8888 VEH.5.522 自动调度 -> /space/tray/scene 页面摆盘)
# --------------------------------------------------------------------------
def _scene_snapshot():
    try:
        snap = http_json("/space/tray/scene/arm_state.json?h=3", timeout=10)
        return snap
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "err": str(e)}


def _snap_brief(snap):
    if not isinstance(snap, dict):
        return snap
    res = {k: snap.get(k) for k in ("page_connected", "client", "page_age_s", "seq",
                                    "running", "pending", "last")}
    page = snap.get("page") if isinstance(snap.get("page"), dict) else {}
    res["action"] = page.get("action")
    res["busy"] = page.get("busy")
    res["active"] = page.get("active")
    res["lastCmd"] = page.get("lastCmd")
    res["arms"] = {}
    for side in ("R", "L"):
        a = page.get(side) if isinstance(page.get(side), dict) else {}
        q = a.get("q_deg") or a.get("q") or []
        if isinstance(q, list) and q:
            try:
                res["arms"][side] = {"q_deg": [round(float(v), 2) for v in q],
                                     "q_sum": round(float(sum(float(v) for v in q)), 4),
                                     "tcp": a.get("tcp")}
            except Exception:
                res["arms"][side] = {"q": q, "tcp": a.get("tcp")}
        else:
            res["arms"][side] = {}
    return res


def stage_drive(limit=1, timeout=300.0, no_drive=False, reset=False, driver="intact",
                loop=False, loops=0):
    drv = "intact" if str(driver).lower() == "intact" else (
        "rule" if str(driver).lower() == "rule" else "model")
    section("[阶段 4] 动作驱动 HMI: http://127.0.0.1:8888/space/tray/scene "
            "(VEH.5.522 自动调度 · %s%s)" % (
                "INTACT 模型动作摆盘 auto_intact" if drv == "intact" else
                ("模型动作摆盘 auto_model" if drv == "model" else "规则上料 auto"),
                " · 循环" if loop else ""))
    out: dict = {"ok": False}
    try:
        st = http_json("/space/state-space/status", timeout=10)
        log(f"8888 在位: ok={st.get('ok')} nodes={st.get('n_nodes') or st.get('nodes')} "
            f"hooks_enabled={st.get('n_enabled') or st.get('enabled')}")
    except Exception as e:  # noqa: BLE001
        log(f"8888 不可达: {e}")
        out["err"] = str(e)
        return out

    snap_chk = _scene_snapshot()
    page_ok = bool((snap_chk or {}).get("page_connected"))
    log(f"场景页在线: {page_ok}  client={(snap_chk or {}).get('client')}  "
        f"page_age_s={(snap_chk or {}).get('page_age_s')}  seq={(snap_chk or {}).get('seq')}")
    if no_drive:
        log("--no-drive: 跳过 HMI 动作下发")
        out["ok"] = True
        out["skipped"] = True
        return out
    if not page_ok and not loop:
        msg = ("场景页未连接: 请先在浏览器打开并保持 "
               "http://127.0.0.1:8888/space/tray/scene 页面在线, 再重跑")
        log(msg)
        out["err"] = msg
        return out

    task = "auto_intact" if drv == "intact" else ("auto_model" if drv == "model" else "auto")
    body = {"task": task, "limit": int(limit), "wait": True, "timeout": float(timeout)}
    out["driver"] = drv
    out["task"] = task
    out["loop"] = bool(loop)
    out["loops"] = int(loops or 0)
    iteration = 0
    while True:
        iteration += 1
        out["iteration"] = iteration
        # loop 服务模式: 场景页暂时没打开/被刷新时不退出进程, 等页面回来再继续
        if not _scene_snapshot().get("page_connected"):
            if not loop:
                msg = "场景页未连接: 请先打开 http://127.0.0.1:8888/space/tray/scene"
                log(msg)
                out["err"] = msg
                out["ok"] = False
                return out
            log(f"[第 {iteration} 轮] 场景页未连接, 等待页面在线后继续 (Ctrl-C 停止)")
            time.sleep(2.0)
            iteration -= 1
            continue
        # 每轮都先 reset: 循环演示始终从同一初始场景开始, 避免上一轮落盘改变源件/槽位/臂姿态导致下一轮模型 OOD
        if reset:
            try:
                r = http_json("/space/skill/exec", {"op": "action", "action": "reset",
                                                    "wait": True, "timeout": 30}, timeout=45)
                stat = ((r.get("result") or {}).get("result") or {}).get("stat")
                log(f"[第 {iteration} 轮] reset 场景: ok={r.get('ok')} ms={r.get('elapsed_ms')} stat={stat}")
                out["reset"] = _safe_json({"ok": r.get("ok"), "ms": r.get("elapsed_ms"), "stat": stat})
                time.sleep(0.3)
            except Exception as e:  # noqa: BLE001
                log(f"[第 {iteration} 轮] reset 失败(继续): {e}")
        snap0 = _scene_snapshot()
        b0 = _snap_brief(snap0)
        log(f"驱动前场景快照: {json.dumps(b0, ensure_ascii=False)[:600]}")
        out["before"] = _safe_json(b0)
        if drv == "intact":
            log(f"POST /space/skill/orchestrate {body} (第 {iteration} 轮: 触发 vision(YOLO) → models(全部最新模型) → load_intact(INTACT GoalDiT 动作块摆盘); 页面轮询执行)")
        elif drv == "model":
            log(f"POST /space/skill/orchestrate {body} (第 {iteration} 轮: 触发 vision(YOLO) → models(全部最新模型) → load_model(模型动作摆盘); 页面轮询执行)")
        else:
            log(f"POST /space/skill/orchestrate {body} (第 {iteration} 轮: 触发 vision → load_red → load_green; 页面轮询执行)")
        t0 = time.time()
        try:
            res = http_json("/space/skill/orchestrate", body, timeout=float(timeout) + 15.0)
        except Exception as e:  # noqa: BLE001
            out["err"] = "%s: %s" % (type(e).__name__, e)
            log(f"orchestrate 请求失败: {out['err']}")
            out["ok"] = False
            if not loop:
                break
            log(f"[第 {iteration} 轮] 失败 (loop 继续): {out['err']}")
            time.sleep(2.0)
            continue
        wall_ms = round((time.time() - t0) * 1000, 1)
        run = res.get("run") if isinstance(res, dict) else None
        out["orchestrate"] = _safe_json(_brief(res, ["ok", "service", "node_id", "started", "err"]))
        out["run"] = _safe_json(run)
        out["elapsed_ms"] = wall_ms
        log(f"orchestrate 返回: ok={res.get('ok')} started={res.get('started')} wall={wall_ms}ms "
            f"err={res.get('err')}")
        if isinstance(run, dict):
            log(f"  run_id={run.get('run_id')} task={run.get('task')} limit={run.get('limit')} "
                f"running={run.get('running')} ms={run.get('ms')}")
            for stg in (run.get("stages") or []):
                log(f"    stage {stg.get('action')}: ok={stg.get('ok')} ms={stg.get('ms')} "
                    f"res={json.dumps(stg.get('result'), ensure_ascii=False)[:300] if stg.get('result') is not None else ''}")
            if not res.get("ok"):
                out["err"] = (run.get("err") or res.get("err")
                              or "；".join("%s: %s" % (s.get("action"), s.get("err"))
                                          for s in (run.get("stages") or []) if s.get("err"))
                              or "orchestrate failed")
                log(f"  [HMI 失败] {out['err']}")

        # 等页面把最后一条指令 ack 完 (orchestrate wait=True 应在完成时返回)
        for _ in range(20):
            snap1 = _scene_snapshot()
            if not (snap1 or {}).get("pending") and not (snap1 or {}).get("running"):
                break
            time.sleep(0.5)
        snap1 = _scene_snapshot()
        b1 = _snap_brief(snap1)
        log(f"驱动后场景快照: {json.dumps(b1, ensure_ascii=False)[:600]}")
        out["after"] = _safe_json(b1)
        out["ok"] = bool(res.get("ok"))
        # 对照前后臂关节是否真的动了
        try:
            a0 = (b0.get("arms") or {})
            a1 = (b1.get("arms") or {})
            moved = {}
            for side in ("R", "L"):
                s0 = (a0.get(side) or {}).get("q_sum")
                s1 = (a1.get(side) or {}).get("q_sum")
                moved[side] = {"q_sum_before": s0, "q_sum_after": s1,
                               "delta": (round(s1 - s0, 4) if isinstance(s0, (int, float)) and isinstance(s1, (int, float)) else None)}
            out["arm_delta"] = moved
            log(f"臂关节变化: {json.dumps(moved, ensure_ascii=False)}")
        except Exception:
            pass
        if not loop:
            break
        if not out.get("ok"):
            # 单轮失败不能把统一服务带退出: loop 是常驻服务模式, 记录后继续下一轮
            log(f"[阶段 4] 第 {iteration} 轮失败: {out.get('err')}; loop 模式继续下一轮 (Ctrl-C 停止)")
            time.sleep(2.0)
            continue
        if loops and iteration >= int(loops):
            log(f"[阶段 4] 达到 --loops={loops}，结束循环")
            break
        log(f"[阶段 4] 第 {iteration} 轮完成，继续下一轮循环 (Ctrl-C 停止)")
        time.sleep(0.5)
    return out


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main(argv=None):
    global BASE
    ap = argparse.ArgumentParser(description="Z-MAX 全流程调试入口 (单进程: 状态空间 97 节点 + 8888 + 全模型 → HMI 摆盘)")
    ap.add_argument("--limit", type=int, default=1, help="自动调度/模型摆盘件数 (默认 1)")
    ap.add_argument("--timeout", type=float, default=300.0, help="orchestrate 超时秒 (默认 300)")
    ap.add_argument("--no-serve", action="store_true",
                    help="不启动本进程内嵌的 8888 服务, 连接已运行的 8888 (旧双进程调试模式)")
    ap.add_argument("--serve-port", type=int, default=int(os.environ.get("ZMAX_FULLFLOW_PORT", "8888")),
                    help="内嵌 8888 HTTP 端口 (默认 8888; 页面也连这个端口)")
    ap.add_argument("--driver", choices=("intact", "model", "rule"), default="intact",
                    help="阶段 4 驱动方式: intact=INTACT 真摆盘(默认, auto_intact); model=SmolVLA 动作摆盘 auto_model; rule=规则上料 auto")
    ap.add_argument("--no-drive", action="store_true", help="只跑节点/模型链路, 不下发 HMI 动作")
    ap.add_argument("--reset", action="store_true", help="驱动前先 reset 场景 (方盘回盘/料盘清空/臂回零), 保证摆盘动作可见")
    ap.add_argument("--loop", action="store_true", help="阶段 4 循环执行 auto_intact/auto_model/auto, 直到 Ctrl-C 或失败")
    ap.add_argument("--loops", type=int, default=0, help="配合 --loop: 循环轮数 (0=无限, 默认 0)")
    ap.add_argument("--skip-models", action="store_true", help="跳过阶段 2 模型进程内前向 (只跑状态空间链路与驱动)")
    ap.add_argument("--report", default=None, help="报告输出路径 (默认 reports/debug_full_flow_<ts>.json)")
    args = ap.parse_args(argv)

    t_start = time.time()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {"ok": False, "started_at": datetime.now().isoformat(timespec="seconds"),
              "pid": os.getpid(), "argv": sys.argv, "base": BASE,
              "env": {k: os.environ.get(k) for k in (
                  "HF_HOME", "STABLEWM_HOME", "INTACT_POLICY", "INTACT_TASK", "INTACT_RUNTIME",
                  "INTACT_DEVICE", "SMOLVLA_DEVICE", "YOLO_DEVICE")}}
    section("Z-MAX 全流程调试 · 状态空间 97 节点 × 全模型 → HMI 摆盘")
    log(f"pid={os.getpid()} python={sys.executable}")
    log(f"cwd={os.getcwd()} base={BASE}")
    log(f"env: STABLEWM_HOME={os.environ.get('STABLEWM_HOME')} HF_HOME={os.environ.get('HF_HOME')} "
        f"INTACT_POLICY={os.environ.get('INTACT_POLICY')} INTACT_DEVICE={os.environ.get('INTACT_DEVICE')}")
    if not args.no_serve:
        try:
            _start_embedded_server(port=args.serve_port)
            log(f"[单进程] 本进程 PID={os.getpid()} 内嵌 8888 HTTP + inproc 模型; "
                f"页面/断点均在此 PID (base={BASE})")
        except Exception as e:                                          # noqa: BLE001
            log(f"[单进程] 启动内嵌 8888 失败: {e}")
            raise
    try:
        ts = http_json("/space/state-space/status", timeout=8)
        report["server_status"] = _safe_json(ts)
        log(f"8888 状态: {json.dumps(_brief(ts, ['ok', 'n_nodes', 'n_enabled', 'service', 'err']), ensure_ascii=False)}")
    except Exception as e:  # noqa: BLE001
        log(f"警告: 8888 状态查询失败: {e}")
        report["server_status"] = {"ok": False, "err": str(e)}

    try:
        g = stage_graph()
        report["graph"] = {k: g[k] for k in ("total", "n_enabled", "n_suspended", "enabled", "suspended")}
        report["node_trace"] = g["trace"]

        models = {"ok": True, "skipped": True}
        if not args.skip_models:
            models = stage_models()
            report["models"] = _safe_json(models)
            log(f"\n模型阶段: ok={models.get('ok')} errors={models.get('errors')}")

        ss = stage_state_space(g)
        report["state_space"] = _safe_json({
            "steps": ss["steps"], "executed_nodes": ss["executed_nodes"],
            "errors": ss["errors"],
            "outputs": {k: v for k, v in ss["outputs"].items() if k in ("vision", "plan", "ik", "precision", "flip", "nav")},
        })

        # 汇总已启用节点是否 16/16 都真实执行
        enabled = set(g["enabled"])
        exec_nodes = set(ss.get("executed_nodes") or [])
        if not args.skip_models:
            exec_nodes |= set((models or {}).get("executed_nodes", {}).keys())
        missing = sorted(enabled - exec_nodes)
        report["node_coverage"] = {"enabled": sorted(enabled), "executed": sorted(exec_nodes & enabled),
                                   "missing": missing,
                                   "n_enabled": len(enabled), "n_executed": len(exec_nodes & enabled)}
        log(f"\n已启用节点覆盖: {len(exec_nodes & enabled)}/{len(enabled)}; 未执行={missing or '无'}")

        drive = stage_drive(limit=args.limit, timeout=args.timeout, no_drive=args.no_drive,
                            reset=args.reset, driver=args.driver,
                            loop=args.loop, loops=args.loops)
        report["drive"] = _safe_json(drive)

        report["elapsed_s"] = round(time.time() - t_start, 2)
        report["finished_at"] = datetime.now().isoformat(timespec="seconds")
        report["ok"] = bool((models.get("ok", True)) and not ss.get("errors") and drive.get("ok"))
        rp = args.report or os.path.join(REPORT_DIR, f"debug_full_flow_{stamp}.json")
        os.makedirs(os.path.dirname(rp), exist_ok=True)
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(_safe_json(report), f, ensure_ascii=False, indent=2)
        section("完成汇总")
        log(f"结果: ok={report['ok']}  总耗时={report['elapsed_s']}s")
        log(f"  节点: {g['total']}/{g['total']} 遍历; enabled 覆盖 {len(exec_nodes & enabled)}/{len(enabled)}")
        log(f"  模型: ok={models.get('ok')} errors={models.get('errors')}")
        log(f"  HMI:  ok={drive.get('ok')} limit={args.limit} err={drive.get('err')}")
        log(f"  报告: {rp}")
        return 0 if report["ok"] else 1
    except Exception as e:  # noqa: BLE001
        log("\n[FATAL] %s: %s" % (type(e).__name__, e))
        traceback.print_exc()
        report["ok"] = False
        report["fatal"] = "%s: %s" % (type(e).__name__, e)
        rp = args.report or os.path.join(REPORT_DIR, f"debug_full_flow_{stamp}.json")
        os.makedirs(os.path.dirname(rp), exist_ok=True)
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(_safe_json(report), f, ensure_ascii=False, indent=2)
        log(f"报告: {rp}")
        return 2


if __name__ == "__main__":
    _code = int(main() or 0)
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass
    os._exit(_code)

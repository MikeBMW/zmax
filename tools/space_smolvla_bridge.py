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
    img_src = body.get("image") or body.get("image_b64") or body.get("image_data")
    if not img_src:
        return {"ok": False, "reason": "缺少 image (场景页渲染的 dataURL)"}
    img, rgb = decode_scene_image(img_src, 480)
    tcp = [float(v) for v in (body.get("tcp") or [650.0, -95.0, 80.0])[:3]]
    arm_q = body.get("arm_q")
    obj = body.get("object_xyz")
    goal = body.get("goal_xyz")
    state = body.get("state")
    if isinstance(state, (list, tuple)) and len(state) == 39:
        st = np.asarray(state, dtype="float32")
        state_mode = "caller_39d"
    else:
        st = scene_state_39(tcp, arm_q=arm_q, object_xyz=obj, goal_xyz=goal)
        state_mode = "scene_proxy_39d(metaworld量纲投影, 未在Z-MAX场景微调)"
    mod = _get_smolvla()
    if not mod._ST.get("loaded"):
        return {"ok": False, "reason": "SmolVLA 未加载: %s" % (mod._ST.get("reason") or "未知")}
    t0 = time.time()
    try:
        # 不走 /infer 动作队列: 每次都用场景图重新跑 VLM 编码 + 动作头, 保证 ViT 看到的就是这一帧
        instr = str(body.get("instruction") or "put the optical module into the tray slot")
        if hasattr(mod, "_LOCK"):
            with mod._LOCK:
                enc = mod._stage_encode({"tensors": {"image": img}, "instruction": instr})
                if not enc.get("ok"):
                    return {"ok": False, "reason": "SmolVLA encode 失败: %s"
                            % (enc.get("reason") or enc)}
                emb = np.load(enc["out_npz"])["embeds"]
                pol = mod._stage_policy({"tensors": {"embeds": emb, "state": st}})
        else:
            enc = mod._stage_encode({"tensors": {"image": img}, "instruction": instr})
            emb = np.load(enc["out_npz"])["embeds"]
            pol = mod._stage_policy({"tensors": {"embeds": emb, "state": st}})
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
        "state_mapping": "13×3: [eef_xyz(3), quat/aux(4), obj_xyz(3), goal_xyz(3)]; "
                         "x∈[350,950]mm→[0.005,0.083], y∈[-550,1050]mm→[0.528,0.673], z∈[0,400]mm→[0.10,0.20]",
        "tcp_before": tcp,
        "action": [round(v, 5) for v in act[:4]],
        "action_names": ["dx", "dy", "dz", "grip"],
        "mm_per_action_unit": MM_PER_UNIT,
        "max_step_mm": MAX_STEP_MM,
        "delta_mm": [round(v, 2) for v in delta],
        "target_xyz": target,
        "infer_ms": infer_ms,
        "encode_ms": out.get("encode_ms"),
        "head_ms": out.get("head_ms"),
        "embeds_shape": out.get("embeds_shape"),
        "chunk_shape": out.get("chunk_shape"),
        "used_queue": False,
        "instruction": out.get("instruction"),
        "out_npz": out.get("out_npz"),
        "model": "smolvla_lew_v10_1h/004000",
        "note": "SmolVLA ViT 看的是场景页真实离屏渲染图; 状态为 Metaworld 量纲代理投影; "
                "动作按 180mm/单位换算并限幅 ±45mm, 由场景页 IK 驱动 Three.js",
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

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🎯 YOLO 模型服务 — 与 INTACT / SmolVLA 同构的独立进程服务 (本机运行, 不依赖 AOI 远端)。

为什么独立进程 (同一套口径):
  · 依赖隔离: ultralytics/torch 只在本进程, space_server 保持无 torch
  · 崩溃隔离 + 权重重载只 /reset + /warmup, 不重启任何界面
  · 多消费方共用一份常驻权重 (画布节点 / 检测页面 / 调试脚本)

接口 (unix socket zmax_data/run/yolo_model.sock; 8888 的 /space/model/api/yolo/* 反代到这里):
  GET  /health                       {"ok":true}
  GET  /status                       加载态 / 权重 / 类别 / 设备 / 调用计数 / 延迟 / 检测数
  GET  /stage/graph                  模块图 (每级 in/out 形状 + 源码位置)
  POST /warmup                       加载权重 (幂等)
  POST /selftest                     只验权重与维度 (不跑 forward)
  POST /sample {"source":"dataset","episode":0,"frame":120}
                                     取**真帧**进 bag (数据集 mp4 帧, 或 {"image_path": 本机图片})
  POST /stage/preprocess             图像 → letterbox 张量 + meta (ratio/pad)
  POST /stage/forward                letterbox 张量 → 原始预测 [1, 4+nc, N] (未 NMS)
  POST /stage/postprocess            原始预测 + meta → NMS → 原图像素框
  POST /pipeline                     图像 → 框 (整链, 与 ultralytics predict 同口径)
  POST /infer {"bag"|"image_path"}   一步检测 (整链 + 计数 + 耗时)
  POST /reset                        释放模型

诚实口径: 未加载/没有输入 → ok=false + reason; 检测数就是模型输出, 不补框、不调阈值骗数。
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

# 在役权重 = 软链 (老倪口径: yolo_peg_live.pt 是唯一在役指针)
CKPT_DEFAULT = os.path.join(ROOT, "models", "yolo_peg_live.pt")
DS_DEFAULT = os.path.join(ROOT, "external/lerobot-smolvla-lew/data/smolvla_peg_v8_d1")

BAG_DIR = os.environ.get("ZMAX_BAG_DIR") or "/dev/shm"
BAG_PREFIX = "yolo_bag_"
BAG_KEEP = int(os.environ.get("ZMAX_BAG_KEEP", "80"))
BAG_TTL_S = int(os.environ.get("ZMAX_BAG_TTL", "1800"))

IMGSZ = int(os.environ.get("YOLO_IMGSZ", "640"))
CONF = float(os.environ.get("YOLO_CONF", "0.25"))
IOU = float(os.environ.get("YOLO_IOU", "0.45"))
MAX_DET = int(os.environ.get("YOLO_MAX_DET", "300"))

_LOCK = threading.Lock()
_M: dict = {"m": None}
_ST: dict = {
    "t0": time.time(),
    "loaded": False,
    "loading": False,
    "load_s": None,
    "reason": None,
    "device": os.environ.get("YOLO_DEVICE", "cpu"),   # 默认 CPU: 3M 参数, 不跟两个大模型抢显存
    "ckpt": os.environ.get("YOLO_CKPT") or CKPT_DEFAULT,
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
    "last_dets": None,
    "last_err": None,
}


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _ckpt_info() -> dict:
    ck = _ST["ckpt"]
    out = {"ckpt": ck}
    try:
        real = os.path.realpath(ck)          # 软链解引用 = 真实在役文件
        if os.path.isfile(real):
            out.update({"ckpt_realpath": real,
                        "ckpt_bytes": os.path.getsize(real),
                        "ckpt_mtime": time.strftime("%Y-%m-%d %H:%M:%S",
                                                    time.localtime(os.path.getmtime(real)))})
        else:
            out["ckpt_realpath"] = None
    except OSError:
        out["ckpt_realpath"] = None
    return out


def _basis() -> str:
    try:
        real = os.path.realpath(_ST["ckpt"])
        return "软链 %s → %s" % (_ST["ckpt"], real) if real != _ST["ckpt"] else "文件 %s" % real
    except OSError:
        return "—"


def _device():
    import torch                                             # noqa: PLC0415
    want = (_ST["device"] or "cpu").lower()
    if want.startswith("cuda") and not torch.cuda.is_available():
        return "cpu"
    return want


def _vram_mb():
    try:
        import torch                                         # noqa: PLC0415
        if torch.cuda.is_available():
            return {"alloc_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
                    "peak_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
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
    """加载在役 YOLO (幂等)。真源 = models/yolo_peg_live.pt 软链。"""
    if _M["m"] is not None and _ST["loaded"]:
        return {"ok": True, "cached": True, "load_s": _ST["load_s"], "params_m": _ST["params_m"],
                "dims": _ST["dims"], "reason": None}
    _ST["loading"] = True
    t0 = time.time()
    try:
        from ultralytics import YOLO                           # noqa: PLC0415
        import torch                                           # noqa: PLC0415

        ck = _ST["ckpt"]
        if not os.path.isfile(ck):
            raise FileNotFoundError("权重不在: %s" % ck)
        m = YOLO(ck)
        dev = _device()
        m.model.to(dev).float().eval()
        dims = {
            "task": m.task,
            "classes": {int(k): str(v) for k, v in m.names.items()},
            "nc": int(getattr(m.model, "nc", 0)),
            "imgsz": IMGSZ,
            "stride": [int(s) for s in (m.model.stride.tolist() if hasattr(m.model.stride, "tolist")
                                        else m.model.stride)],
            "conf": CONF, "iou": IOU, "max_det": MAX_DET,
            "pad_value": 114,
            "letterbox": "方形 %dx%d（等价 ultralytics rect=False）" % (IMGSZ, IMGSZ),
        }
        _M["m"] = m
        _ST.update({"loaded": True, "loading": False, "load_s": round(time.time() - t0, 2),
                    "reason": None, "dims": dims, "device": dev,
                    "params_m": round(sum(p.numel() for p in m.model.parameters()) / 1e6, 2)})
        sys.stderr.write("[yolo-model] loaded %.2fs params=%.2fM device=%s classes=%s\n"
                         % (_ST["load_s"], _ST["params_m"], dev, list(dims["classes"].values())))
        return {"ok": True, "cached": False, "load_s": _ST["load_s"], "params_m": _ST["params_m"],
                "dims": dims, "device": dev, "reason": None, "basis": _basis()}
    except Exception as e:                                     # noqa: BLE001
        _M["m"] = None
        _ST.update({"loaded": False, "loading": False, "load_s": None,
                    "reason": "%s: %s" % (type(e).__name__, e)})
        sys.stderr.write("[yolo-model] warmup failed: %s\n" % (_ST["reason"],))
        return {"ok": False, "reason": _ST["reason"], "trace": traceback.format_exc()[-900:]}


def _status() -> dict:
    return {"ok": True, "service": "yolo", "ts": _now(),
            "uptime_s": round(time.time() - _ST["t0"], 1),
            "loaded": _ST["loaded"], "loading": _ST["loading"], "load_s": _ST["load_s"],
            "reason": _ST["reason"], "device": _ST["device"], "params_m": _ST["params_m"],
            "dims": _ST["dims"], "ckpt": _ST["ckpt"], "ckpt_realpath": _ST["ckpt_realpath"],
            "ckpt_bytes": _ST["ckpt_bytes"], "ckpt_mtime": _ST["ckpt_mtime"],
            "basis": _basis(),
            "calls": _ST["calls"], "ok_calls": _ST["ok_calls"], "err_calls": _ST["err_calls"],
            "last_ms": _ST["last_ms"], "last_dets": _ST["last_dets"],
            "last_ts": _ST["last_ts"], "last_err": _ST["last_err"],
            "vram": _vram_mb(), "bags": _bags()}


# ═══════════════ 模块级拆分: letterbox / forward / NMS ═══════════════
#
# 真源 (ultralytics 8.4.126, 一字不改):
#   utils/augment.py LetterBox        → 等比缩放 + 灰边 (114) 到 stride 的整数倍
#   nn/tasks.py BaseModel.predict     → model.model(x) 出口是原始预测 (未 NMS)
#   utils/ops.py non_max_suppression  → 置信度筛 + 类内 NMS + max_det 截断
#   utils/ops.py scale_boxes          → 从 letterbox 坐标系还原到原图像素
#
# 拆分原则: 无状态 —— 每级只吃 bag 里的键; meta (ratio/pad/orig) 必须跟着传, 否则框还原不对。

STAGE_GRAPH = {
    "graph": [
        {"stage": "preprocess", "module": "letterbox（等比缩放 + 114 灰边 → stride 整数倍）",
         "in": {"image": "[H,W,3] uint8 或 [3,H,W] float 0..255/0..1"},
         "out": {"tensor": "[1,3,%d,%d] float32" % (IMGSZ, IMGSZ),
                 "meta": "ratio / pad_w / pad_h / orig_hw（还原框必须用）"},
         "src": "ultralytics/utils/augment.py LetterBox"},
        {"stage": "forward", "module": "YOLOv8 detect 头（backbone+neck+head，原始输出）",
         "in": {"tensor": "[1,3,%d,%d] float32" % (IMGSZ, IMGSZ)},
         "out": {"preds": "[1, 4+nc, N]（cx,cy,w,h + 类分数，未 NMS）"},
         "src": "ultralytics/nn/tasks.py BaseModel.predict → model.model(x)"},
        {"stage": "postprocess", "module": "NMS + 框还原",
         "in": {"preds": "[1, 4+nc, N]", "meta": "ratio/pad/orig_hw"},
         "out": {"boxes": "[k,4] xyxy 原图像素", "scores": "[k]", "classes": "[k]",
                 "counts": "逐类计数"},
         "src": "utils/nms.py non_max_suppression（8.4+；旧版在 utils/ops.py）+ ops.scale_boxes"},
        {"stage": "pipeline", "module": "整链（与 ultralytics predict rect=False 同口径）",
         "in": {"image": "同 preprocess"},
         "out": {"boxes/scores/classes/counts": "同上", "preprocess_ms/forward_ms/nms_ms": "耗时分解"},
         "src": "ultralytics/engine/model.py predict (本服务手写同序实现)",
         "caveat": "ultralytics 默认 rect=True: 非方图只 pad 到 stride 倍数, 输入尺寸与方形 letterbox 不同 → 结果会不同"
                   " (实测 640x480 图 rect=False 5 框 / rect=True 3 框, conf=0.02)"},
    ],
    "transport": "数组走 npz 袋子（默认 /dev/shm/yolo_bag_*.npz），JSON 只回形状/统计/框数组小的时候直接回",
    "honesty": "检测数就是输出，不按需补框；阈值 conf/iou 在 /status 的 dims 里可见，改阈值要重启服务（环境变量）",
}


def _model():
    m = _M["m"]
    if m is None or not _ST["loaded"]:
        raise RuntimeError("模型未加载 —— 先 POST /warmup (原因: %s)" % (_ST["reason"] or "未加载"))
    return m


def _bag(req: dict) -> tuple[dict, str]:
    import numpy as np                                        # noqa: PLC0415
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
            bag[k] = np.asarray(v)
        return bag, "inline"
    raise RuntimeError("缺少输入: 传 bag=<npz 路径> 或 tensors={...} (键名见 /stage/graph)")


def _stats(a) -> dict:
    import numpy as np                                        # noqa: PLC0415
    x = np.asarray(a)
    if x.size == 0:
        return {"shape": list(x.shape), "dtype": str(x.dtype), "empty": True}
    return {"shape": list(x.shape), "dtype": str(x.dtype),
            "min": round(float(x.min()), 4), "max": round(float(x.max()), 4)}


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
        for _mt, fp in (items[:-BAG_KEEP] if len(items) > BAG_KEEP else []):
            try:
                os.unlink(fp)
            except OSError:
                pass
    except OSError:
        pass


def _save_out(name: str, arrays: dict) -> str:
    import numpy as np                                        # noqa: PLC0415
    os.makedirs(BAG_DIR, exist_ok=True)
    p = os.path.join(BAG_DIR, "%s%s_%s.npz"
                     % (BAG_PREFIX, name, time.strftime("%Y%m%d_%H%M%S_")
                        + "%03d" % (int(time.time() * 1000) % 1000)))
    np.savez(p, **arrays)
    _bag_prune()
    return p


def _load_image(req: dict):
    """从 bag / image_path / tensors 取一张图 → (HWC uint8 RGB, 来源说明)。"""
    import numpy as np                                        # noqa: PLC0415
    path = req.get("image_path")
    if path:
        p = path if os.path.isabs(str(path)) else os.path.join(ROOT, str(path))
        if not os.path.isfile(p):
            raise RuntimeError("图片不存在: %s" % p)
        import cv2                                            # noqa: PLC0415
        bgr = cv2.imread(p)
        if bgr is None:
            raise RuntimeError("读图失败: %s" % p)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), "file:%s" % p
    bag, src = _bag(req)
    if "image" not in bag:
        raise RuntimeError("bag 缺少键 'image' (现有: %s)" % (",".join(sorted(bag)) or "空"))
    img = np.asarray(bag["image"])
    if img.ndim == 3 and img.shape[0] in (1, 3) and img.shape[2] not in (1, 3):
        img = np.transpose(img, (1, 2, 0))                    # CHW → HWC
    if img.dtype != np.uint8:
        v = img.astype("float32")
        if v.max() <= 1.5:
            v = v * 255.0
        img = np.clip(v, 0, 255).astype("uint8")
    return img, src


def _letterbox(img, new=IMGSZ, color=114, stride=32):
    """与 ultralytics LetterBox(auto=False, scaleFill=False, scaleup=True) 同算法。"""
    import cv2                                                # noqa: PLC0415
    import numpy as np                                        # noqa: PLC0415
    h, w = img.shape[:2]
    r = min(new / h, new / w)                                 # scaleup=True
    nw, nh = int(round(w * r)), int(round(h * r))
    if (w, h) != (nw, nh):
        img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    dw, dh = new - nw, new - nh
    dw, dh = dw / 2, dh / 2                                   # center=True
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    out = cv2.copyMakeBorder(img, top, bottom, left, right, cv2.BORDER_CONSTANT,
                             value=(color, color, color))
    return out, {"ratio": float(r), "pad_w": float(left), "pad_h": float(top),
                 "orig_hw": [int(h), int(w)], "new_hw": [int(out.shape[0]), int(out.shape[1])]}


def _stage_preprocess(req: dict) -> dict:
    import numpy as np                                        # noqa: PLC0415
    img, src = _load_image(req)
    t0 = time.time()
    lb, meta = _letterbox(img)
    arr = np.ascontiguousarray(lb.transpose(2, 0, 1)[None].astype("float32") / 255.0)
    ms = (time.time() - t0) * 1000
    out = _save_out("prep", {"tensor": arr,
                             "meta": np.asarray(json.dumps(meta))})
    return {"ok": True, "stage": "preprocess", "in": src, "ms": round(ms, 2),
            "image_hw": [int(img.shape[0]), int(img.shape[1])],
            "tensor": _stats(arr), "meta": meta, "out_npz": out,
            "note": "张量已 /255 到 0..1; meta 必须跟到 postprocess, 否则框还原错位"}


def _stage_forward(req: dict) -> dict:
    import numpy as np                                        # noqa: PLC0415
    import torch                                              # noqa: PLC0415
    m = _model()
    bag, src = _bag(req)
    if "tensor" not in bag:
        raise RuntimeError("bag 缺少键 'tensor' (先跑 /stage/preprocess)")
    x = torch.from_numpy(np.asarray(bag["tensor"], dtype="float32")).to(_ST["device"])
    t0 = time.time()
    with torch.no_grad():
        out = m.model(x)
    if _ST["device"].startswith("cuda"):
        torch.cuda.synchronize()
    ms = (time.time() - t0) * 1000
    preds = out[0] if isinstance(out, (tuple, list)) else out
    arr = preds.detach().float().cpu().numpy()
    keep = {"preds": arr}
    if "meta" in bag:                       # meta 跟着预测走, 下一步 postprocess 直接可用
        keep["meta"] = bag["meta"]
    p = _save_out("fwd", keep)
    return {"ok": True, "stage": "forward", "in": src, "ms": round(ms, 2),
            "preds": _stats(arr), "out_npz": p,
            "note": "原始预测未 NMS: 通道 0..3 是 cx,cy,w,h(letterbox 像素), 其后是各类分数"}


def _nms(preds, meta, conf=CONF, iou=IOU, max_det=MAX_DET):
    """ultralytics 同序: non_max_suppression → scale_boxes。"""
    import numpy as np                                        # noqa: PLC0415
    import torch                                              # noqa: PLC0415
    try:                                                       # 8.4+: utils/nms.py; 旧版在 utils/ops.py
        from ultralytics.utils import nms as _nms_mod          # noqa: PLC0415
        _nms_fn = _nms_mod.non_max_suppression
    except Exception:                                          # noqa: BLE001
        from ultralytics.utils import ops as _ops              # noqa: PLC0415
        _nms_fn = _ops.non_max_suppression
    t = torch.from_numpy(np.asarray(preds, dtype="float32"))
    t0 = time.time()
    det = _nms_fn(t, conf_thres=conf, iou_thres=iou, max_det=max_det)[0]
    nms_ms = (time.time() - t0) * 1000
    if det is None or len(det) == 0:
        return (np.zeros((0, 4), "float32"), np.zeros((0,), "float32"),
                np.zeros((0,), "int32"), {}, nms_ms)
    boxes = det[:, :4].clone()
    r = float(meta["ratio"]) if isinstance(meta, dict) else float(meta["ratio"])
    pw = float(meta["pad_w"]) if isinstance(meta, dict) else float(meta["pad_w"])
    ph = float(meta["pad_h"]) if isinstance(meta, dict) else float(meta["pad_h"])
    boxes[:, [0, 2]] -= pw
    boxes[:, [1, 3]] -= ph
    boxes /= r
    b = boxes.cpu().numpy()
    s = det[:, 4].cpu().numpy()
    c = det[:, 5].cpu().numpy().astype("int32")
    return b.astype("float32"), s.astype("float32"), c, None, nms_ms


def _counts(classes, names) -> dict:
    out: dict = {}
    for c in classes:
        k = names.get(int(c), str(int(c))) if isinstance(names, dict) else str(int(c))
        out[k] = out.get(k, 0) + 1
    return out


def _stage_postprocess(req: dict) -> dict:
    import numpy as np                                        # noqa: PLC0415
    m = _model()
    bag, src = _bag(req)
    if "preds" not in bag:
        raise RuntimeError("bag 缺少键 'preds' (先跑 /stage/forward)")
    if "meta" in bag:
        raw = bag["meta"]
        meta = json.loads(str(raw.item() if getattr(raw, "shape", ()) == () else raw))
    elif isinstance(req.get("meta"), dict):
        meta = req["meta"]
    else:
        raise RuntimeError("缺少 meta (ratio/pad_w/pad_h) —— 从 /stage/preprocess 的 out_npz 里带过来")
    b, s, c, _, nms_ms = _nms(bag["preds"], meta)
    cnt = _counts(c, m.names)
    p = _save_out("post", {"boxes": b, "scores": s, "classes": c})
    return {"ok": True, "stage": "postprocess", "in": src, "nms_ms": round(nms_ms, 2),
            "n": int(len(b)), "counts": cnt,
            "boxes": [[round(float(x), 1) for x in row] for row in b[:40]],
            "scores": [round(float(x), 3) for x in s[:40]],
            "classes": [int(x) for x in c[:40]],
            "n_shown": int(min(len(b), 40)), "out_npz": p,
            "note": "框是原图像素 xyxy; 超过 40 个只回前 40 (全量在 out_npz)"}


def _stage_pipeline(req: dict) -> dict:
    import numpy as np                                        # noqa: PLC0415
    import torch                                              # noqa: PLC0415
    m = _model()
    img, src = _load_image(req)
    t_all = time.time()
    lb, meta = _letterbox(img)
    x = np.ascontiguousarray(lb.transpose(2, 0, 1)[None].astype("float32") / 255.0)
    t0 = time.time()
    with torch.no_grad():
        out = m.model(torch.from_numpy(x).to(_ST["device"]))
    if _ST["device"].startswith("cuda"):
        torch.cuda.synchronize()
    fwd_ms = (time.time() - t0) * 1000
    preds = (out[0] if isinstance(out, (tuple, list)) else out).float().cpu().numpy()
    b, s, c, _, nms_ms = _nms(preds, meta)
    total = (time.time() - t_all) * 1000
    cnt = _counts(c, m.names)
    p = _save_out("pipe", {"boxes": b, "scores": s, "classes": c, "preds": preds})
    return {"ok": True, "stage": "pipeline", "in": src, "total_ms": round(total, 1),
            "forward_ms": round(fwd_ms, 1), "nms_ms": round(nms_ms, 2),
            "pre_ms": round(total - fwd_ms - nms_ms, 2),
            "image_hw": [int(img.shape[0]), int(img.shape[1])], "meta": meta,
            "n": int(len(b)), "counts": cnt,
            "boxes": [[round(float(v), 1) for v in row] for row in b[:40]],
            "scores": [round(float(v), 3) for v in s[:40]],
            "classes": [int(v) for v in c[:40]], "n_shown": int(min(len(b), 40)),
            "out_npz": p,
            "note": "整链 = letterbox → forward → NMS → 还原; 与 ultralytics predict 同口径"}


def _sample(req: dict) -> dict:
    """真数据: 数据集 mp4 帧 (默认) 或本机图片 → bag。不生成、不造假图。"""
    import numpy as np                                        # noqa: PLC0415
    if req.get("image_path"):
        img, src = _load_image(req)
        p = _save_out("sample", {"image": img})
        return {"ok": True, "bag": p, "image": list(img.shape), "source": src,
                "note": "本机图片原样进 bag"}
    ds = req.get("dataset") or DS_DEFAULT
    ep = int(req.get("episode", 0))
    fr = int(req.get("frame", 120))
    vids = sorted(glob.glob(os.path.join(ds, "videos/**/*file-%03d.mp4" % ep), recursive=True))
    if not vids:
        return {"ok": False, "reason": "数据集里没有 episode %d 的视频 (videos/**/file-%03d.mp4)"
                                      % (ep, ep)}
    import cv2                                                # noqa: PLC0415
    cap = cv2.VideoCapture(vids[0])
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if fr >= n:
        cap.release()
        return {"ok": False, "reason": "frame %d 越界 (该视频 %d 帧)" % (fr, n)}
    cap.set(cv2.CAP_PROP_POS_FRAMES, float(fr))
    ok, bgr = cap.read()
    cap.release()
    if not ok:
        return {"ok": False, "reason": "读帧失败: %s frame=%d" % (vids[0], fr)}
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    p = _save_out("sample", {"image": rgb})
    return {"ok": True, "bag": p, "image": list(rgb.shape),
            "source": os.path.relpath(vids[0], ROOT),
            "episode": ep, "frame": fr, "frames_in_video": n,
            "note": "训练同域数据集真帧 (mp4 → RGB), 不是合成图"}


def _infer(req: dict) -> dict:
    m = _model()
    t0 = time.time()
    img, src = _load_image(req)
    import numpy as np                                        # noqa: PLC0415
    import torch                                              # noqa: PLC0415
    lb, meta = _letterbox(img)
    x = np.ascontiguousarray(lb.transpose(2, 0, 1)[None].astype("float32") / 255.0)
    with torch.no_grad():
        out = m.model(torch.from_numpy(x).to(_ST["device"]))
    if _ST["device"].startswith("cuda"):
        torch.cuda.synchronize()
    preds = (out[0] if isinstance(out, (tuple, list)) else out).float().cpu().numpy()
    b, s, c, _, _nms_ms = _nms(preds, meta)
    ms = (time.time() - t0) * 1000
    cnt = _counts(c, m.names)
    rows = [{"cls": int(ci), "name": m.names.get(int(ci), str(int(ci))),
             "conf": round(float(si), 3),
             "box": [round(float(v), 1) for v in bi]}
            for bi, si, ci in zip(b, s, c)]
    _ST.update({"calls": _ST["calls"] + 1, "ok_calls": _ST["ok_calls"] + 1,
                "last_ms": round(ms, 1), "last_ts": _now(), "last_dets": int(len(b))})
    p = _save_out("infer", {"boxes": b, "scores": s, "classes": c})
    return {"ok": True, "in": src, "ms": round(ms, 1), "n": int(len(b)), "counts": cnt,
            "detections": rows[:40], "n_shown": int(min(len(rows), 40)),
            "image_hw": [int(img.shape[0]), int(img.shape[1])], "conf": CONF, "iou": IOU,
            "out_npz": p,
            "note": "阈值 conf=%s iou=%s 来自服务环境变量; 框为原图像素 xyxy" % (CONF, IOU)}


def _head(m):
    _ST.update({"calls": _ST["calls"] + 1})
    if not m.get("ok"):
        _ST.update({"err_calls": _ST["err_calls"] + 1,
                    "last_err": (m.get("reason") or "")[:300], "last_ts": _now()})
    return m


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
    server_version = "zmax-yolo-model/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):                           # noqa: A003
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
        except Exception:                                     # noqa: BLE001
            return {}

    def do_GET(self):                                         # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        if p in ("/health", "/"):
            return self._json(200, {"ok": True, "ts": _now(), "service": "yolo"})
        if p == "/status":
            return self._json(200, _status())
        if p in ("/stage/graph", "/graph"):
            return self._json(200, {"ok": True, "ts": _now(), **STAGE_GRAPH})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})

    def do_POST(self):                                        # noqa: N802
        p = self.path.split("?")[0].rstrip("/").lower()
        stages = {"/stage/preprocess": _stage_preprocess, "/stage/forward": _stage_forward,
                  "/stage/postprocess": _stage_postprocess, "/pipeline": _stage_pipeline}
        if p in stages:
            body = self._body()
            with _LOCK:
                try:
                    return self._json(200, stages[p](body))
                except Exception as e:                        # noqa: BLE001
                    return self._json(200, _head({"ok": False, "stage": p.strip("/"),
                                                  "reason": "%s: %s" % (type(e).__name__, e),
                                                  "trace": traceback.format_exc()[-900:]}))
        if p == "/warmup":
            with _LOCK:
                return self._json(200, _warmup())
        if p == "/selftest":
            with _LOCK:
                r = _warmup() if not _ST["loaded"] else {"ok": True}
                return self._json(200, {"ok": bool(r.get("ok")) and _ST["loaded"],
                                        "loaded": _ST["loaded"], "params_m": _ST["params_m"],
                                        "dims": _ST["dims"], "reason": _ST["reason"],
                                        "ckpt_realpath": _ST["ckpt_realpath"],
                                        "ckpt_mtime": _ST["ckpt_mtime"],
                                        "ckpt_bytes": _ST["ckpt_bytes"],
                                        "basis": _basis(), "ts": _now()})
        for path, fn in (("/sample", _sample), ("/infer", _infer)):
            if p == path:
                with _LOCK:
                    try:
                        return self._json(200, fn(self._body()))
                    except Exception as e:                    # noqa: BLE001
                        return self._json(200, _head({"ok": False, "reason": "%s: %s"
                                                      % (type(e).__name__, e),
                                                      "trace": traceback.format_exc()[-900:]}))
        if p == "/reset":
            with _LOCK:
                _M["m"] = None
                try:
                    import torch                              # noqa: PLC0415
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:                             # noqa: BLE001
                    pass
                _ST.update({"loaded": False, "load_s": None, "params_m": None, "dims": {}})
                return self._json(200, {"ok": True, "reset": True, "ts": _now()})
        return self._json(404, {"ok": False, "reason": "unknown path %s" % self.path})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unix", default=os.environ.get(
        "ZMAX_MODEL_SVC_SOCK", os.path.join(ROOT, "zmax_data", "run", "yolo_model.sock")))
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--warm", action="store_true")
    a = ap.parse_args()
    _ST.update(_ckpt_info())
    os.makedirs(os.path.dirname(a.unix), exist_ok=True)
    sys.stderr.write("[yolo-model] %s unix=%s ckpt=%s (%s) device=%s\n"
                     % (_now(), a.unix, _ST["ckpt"], _basis(), _ST["device"]))
    srv = _UnixHTTPServer(a.unix, H)
    if a.port:
        tcp = ThreadingHTTPServer((a.host, a.port), H)
        tcp.daemon_threads = True
        threading.Thread(target=tcp.serve_forever, daemon=True).start()
        sys.stderr.write("[yolo-model] 调试 TCP %s:%d 也在听\n" % (a.host, a.port))
    if a.warm:
        def _bg():
            sys.stderr.write("[yolo-model] warmup...\n")
            _warmup()
            sys.stderr.write("[yolo-model] warmup done\n")
        threading.Thread(target=_bg, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

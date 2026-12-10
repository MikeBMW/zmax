#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yolo_debug_run.py — 给 VSCode 单步/断点用的 YOLO 推理入口（真权重重跑，不造数据）。

用途: F5 起来后可直接在这些函数里下断点看变量:
    load_model()   ← 权重/设备/类别表
    open_source()  ← 取流 (文件 / 8791 MJPEG / 本机相机)
    infer()        ← 真正调用 ultralytics, 断点看 r[0].boxes / r[0].speed
    report()       ← 逐帧汇总

用法:
    gui-venv311/bin/python tools/yolo_debug_run.py --source /path/a.jpg
    gui-venv311/bin/python tools/yolo_debug_run.py --source cam8791 --max-frames 200
    gui-venv311/bin/python tools/yolo_debug_run.py --source 0            # 本机 USB 相机
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import cv2
import numpy as np

REPO = "/home/ubuntu/zmax"
DEFAULT_WEIGHTS = os.path.join(REPO, "models", "yolo_peg_live.pt")
CAMS = {
    "cam8791": "http://127.0.0.1:8791/arm.mjpg",     # 臂载相机 (MJPEG 流, 最新帧)
    "cam8801": "http://127.0.0.1:8801/stream.mjpg",
}


def load_model(weights: str, device: str):
    """加载权重。device: '0'=GPU, 'cpu'=CPU。"""
    from ultralytics import YOLO
    t0 = time.time()
    model = YOLO(weights)
    n_param = sum(p.numel() for p in model.model.parameters())
    print(f"[load] {os.path.basename(weights)}  {os.path.getsize(weights)//1024}KB  "
          f"参数 {n_param/1e6:.1f}M  类别 {model.names}  {time.time()-t0:.2f}s")
    return model


def open_source(source: str):
    """返回 (kind, obj)。kind ∈ image|video|camera。"""
    if source in CAMS:
        for url in (CAMS[source], source):
            cap = cv2.VideoCapture(url)
            if cap.isOpened():
                ok, frame = cap.read()
                if ok and frame is not None and frame.mean() > 1.0:
                    print(f"[open] MJPEG {url}  {frame.shape[1]}x{frame.shape[0]}  亮度 {frame.mean():.1f}")
                    return "camera", cap
                cap.release()
            print(f"[open] 打不开/空流: {url}  (相机没进流时 8791 会回 503)")
        raise SystemExit("取不到相机画面: 先确认相机在流 (curl -s -o /dev/null -w '%{http_code}' "
                         "http://127.0.0.1:8791/snapshot/arm.jpg 应为 200)")
    if source.isdigit():
        cap = cv2.VideoCapture(int(source))
        if not cap.isOpened():
            raise SystemExit(f"打不开相机 {source}")
        return "camera", cap
    if os.path.isdir(source):
        return "video", [os.path.join(source, f) for f in sorted(os.listdir(source))
                         if f.lower().endswith((".jpg", ".jpeg", ".png", ".bmp"))]
    if not os.path.exists(source):
        raise SystemExit(f"源不存在: {source}")
    if source.lower().endswith((".jpg", ".jpeg", ".png", ".bmp")):
        img = cv2.imread(source)
        print(f"[open] 图片 {source}  {img.shape[1]}x{img.shape[0]}  亮度 {img.mean():.1f}")
        return "image", img
    cap = cv2.VideoCapture(source)
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    print(f"[open] 视频 {source}  {n} 帧")
    return "video", cap


def infer(model, frame_bgr: np.ndarray, conf: float, imgsz: int, device: str):
    """单帧推理。断点放这里能看 boxes/conf/类别分布。"""
    rgb = frame_bgr[:, :, ::-1]                      # ultralytics 吃 BGR 也能跑, 但显式转 RGB 更稳
    r = model.predict(rgb, conf=conf, imgsz=imgsz, device=device, verbose=False)[0]
    boxes = r.boxes
    dets = []
    if boxes is not None and len(boxes):
        cls = boxes.cls.cpu().numpy().astype(int)
        cf = boxes.conf.cpu().numpy()
        xyxy = boxes.xyxy.cpu().numpy()
        for c, s, b in zip(cls, cf, xyxy):
            dets.append({"cls": int(c), "name": r.names[int(c)], "conf": float(s),
                         "xyxy": [round(float(v), 1) for v in b]})
    return dets, r.speed


def report(idx: int, dets: list, speed: dict, fps: float | None = None):
    names = {}
    for d in dets:
        names[d["name"]] = names.get(d["name"], 0) + 1
    line = f"帧 {idx:4d}  检出 {len(dets):2d}"
    if names:
        line += "  " + " ".join(f"{k}×{v}" for k, v in names.items())
        line += f"  最高置信 {max(d['conf'] for d in dets):.2f}"
    pre = speed.get("preprocess", 0.0); inf = speed.get("inference", 0.0)
    line += f"  | 前处理 {pre:.1f}ms 推理 {inf:.1f}ms"
    if fps:
        line += f"  {fps:.1f}FPS"
    print(line)


def iter_frames(kind: str, obj, max_frames: int):
    """把 图片/目录/视频/相机 统一成一帧一帧 (F10 单步时只有一处循环)。"""
    if kind == "image":
        yield obj
        return
    if kind == "video" and isinstance(obj, list):
        for p in obj[:max_frames]:
            fr = cv2.imread(p)
            if fr is not None:
                yield fr
        return
    for _ in range(max_frames):
        ok, fr = obj.read()
        if not ok:
            print("流结束")
            return
        yield fr


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="/home/ubuntu/.hermes/cache/scratch/patchviz/frame_raw.png",
                    help="图片/视频/目录路径 · '0'=本机相机 · 'cam8791'=臂载 MJPEG")
    ap.add_argument("--weights", default=DEFAULT_WEIGHTS)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--device", default="0", help="0=第一块 GPU, cpu=CPU")
    ap.add_argument("--max-frames", type=int, default=30, help="相机/视频最多跑多少帧")
    ap.add_argument("--save", default="", help="把带框结果写到这个目录")
    a = ap.parse_args()

    model = load_model(a.weights, a.device)
    kind, obj = open_source(a.source)
    if a.save:
        os.makedirs(a.save, exist_ok=True)

    n_infer, total_det, t_start = 0, 0, time.time()
    for i, fr in enumerate(iter_frames(kind, obj, a.max_frames)):
        if fr is None:
            continue
        dets, speed = infer(model, fr, a.conf, a.imgsz, a.device)
        n_infer += 1; total_det += len(dets)
        el = time.time() - t_start
        report(i + 1, dets, speed, fps=(i + 1) / el if kind == "camera" and el > 0 else None)
        if a.save:
            r = model.predict(fr[:, :, ::-1], conf=a.conf, imgsz=a.imgsz,
                              device=a.device, verbose=False)[0]
            cv2.imwrite(os.path.join(a.save, f"det_{i+1:04d}.jpg"), r.plot())
    if kind == "camera":
        obj.release()

    el = time.time() - t_start
    print(f"\n[汇总] {n_infer} 帧 · 检出 {total_det} 个 · 墙钟 {el:.2f}s "
          f"({n_infer/el if el else 0:.1f} FPS) · 权重 {os.path.basename(a.weights)}")
    if n_infer and total_det == 0:
        print("       空检出: 先确认画面里确实有工件、置信度阈值 --conf 是否太高")
    return 0


if __name__ == "__main__":
    sys.exit(main())

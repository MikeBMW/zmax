#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""yolo_input_snapshot.py — 抓一张图，跑 YOLO 真正的输入变换(letterbox+RGB+归一化)，落真实数据。

产出 (页面 /space/yolo/input 的真源):
    zmax_data/ss_live/yolo_input.json   形状/缩放/补边/通道统计/降采样体素/检出框/耗时
    zmax_data/ss_live/yolo_input.png    模型看到的像素(letterbox 之后, 原样)

用法:
    gui-venv311/bin/python tools/yolo_input_snapshot.py                 # 默认: 训练帧(有工件, 有检出)
    gui-venv311/bin/python tools/yolo_input_snapshot.py --source live   # 取 8791 真机画面
    gui-venv311/bin/python tools/yolo_input_snapshot.py --source /path/a.jpg
"""
from __future__ import annotations
import argparse, json, os, time
import numpy as np

REPO = "/home/ubuntu/zmax"
W_DEFAULT = os.path.join(REPO, "models", "yolo_peg_live.pt")
OUT_DIR = os.path.join(REPO, "zmax_data", "ss_live")
DS = 4                                     # 降采样步长: 640→160, 480→120


def grab(src: str):
    """取一张 BGR 图 + 来源说明。"""
    import cv2, urllib.request
    if src in ("live", "cam8791"):
        url = "http://127.0.0.1:8791/snapshot/arm.jpg"
        try:
            buf = urllib.request.urlopen(url, timeout=4).read()
            arr = np.frombuffer(buf, np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None and img.mean() > 1.0:
                return img, f"8791 臂载相机实时快照 ({len(buf)}B)"
        except Exception as e:
            print(f"[live] 取不到真机画面({type(e).__name__}), 退回文件")
        src = os.path.join(REPO, "zmax_data", "full_train", "peg_insert", "images", "train", "dm_ep000_s000.png")
    p = src if os.path.isabs(src) else os.path.join(REPO, src)
    img = cv2.imread(p)
    if img is None:
        raise SystemExit(f"读不了图片: {p}")
    return img, p


def model_input(img_bgr, weights: str, imgsz: int = 640, conf: float = 0.25, device: str = "0"):
    """用 ultralytics 自己的 LetterBox 做与 predict 完全相同的输入变换。"""
    from ultralytics import YOLO
    from ultralytics.data.augment import LetterBox
    m = YOLO(weights)
    lb = LetterBox((imgsz, imgsz), auto=True, stride=32)
    t0 = time.time()
    out = lb(image=img_bgr.copy())                 # 与 predict 同一实现, auto=True = rect 最少补边
    out_u8 = np.ascontiguousarray(out, dtype=np.uint8)
    chw = out_u8[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
    dt_pre = (time.time() - t0) * 1000

    m.predict(img_bgr[:, :, ::-1], imgsz=imgsz, conf=conf, device=device, verbose=False)   # warmup(CUDA 首次 ~1s)
    t1 = time.time()
    r = m.predict(img_bgr[:, :, ::-1], imgsz=imgsz, conf=conf, device=device, verbose=False)[0]
    dt_inf = (time.time() - t1) * 1000

    h0, w0 = img_bgr.shape[:2]
    h1, w1 = out_u8.shape[:2]
    dets = []
    if len(r.boxes):
        cls = r.boxes.cls.cpu().numpy().astype(int)
        cf = r.boxes.conf.cpu().numpy()
        xy = r.boxes.xyxy.cpu().numpy()
        for c, s, b in zip(cls, cf, xy):
            dets.append({"name": r.names[int(c)], "cls": int(c), "conf": round(float(s), 3),
                         "xyxy_orig": [round(float(v), 1) for v in b]})
    stats = []
    for c, nm in enumerate("RGB"):
        ch = chw[c]
        stats.append({"ch": nm, "min": round(float(ch.min()), 4), "max": round(float(ch.max()), 4),
                      "mean": round(float(ch.mean()), 4), "std": round(float(ch.std()), 4),
                      "nz": round(float((ch > 0).mean()), 4)})
    return dict(out_u8=out_u8, chw=chw, dets=dets, stats=stats,
                src_hw=[h0, w0], in_hw=[h1, w1],
                scale=[round(w1 / w0, 4), round(h1 / h0, 4)], pad=[0, 0],
                dt_pre_ms=round(dt_pre, 2), dt_inf_ms=round(dt_inf, 2),
                params=sum(p.numel() for p in m.model.parameters()))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=os.path.join(REPO, "zmax_data", "full_train", "peg_insert",
                                                    "images", "train", "dm_ep000_s000.png"))
    ap.add_argument("--weights", default=W_DEFAULT)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--conf", type=float, default=0.25)
    ap.add_argument("--device", default="0")
    ap.add_argument("--ds", type=int, default=DS)
    a = ap.parse_args()

    img, src_note = grab(a.source)
    r = model_input(img, a.weights, a.imgsz, a.conf, a.device)
    chw, out_u8 = r["chw"], r["out_u8"]
    C, H, W = chw.shape

    # 降采样体素 (页面用): 每 DS 像素取一格, 保留 RGB 原值
    ds = max(1, a.ds)
    gy, gx = H // ds, W // ds
    grid = chw[:, :gy * ds, :gx * ds].reshape(C, gy, ds, gx, ds).mean(axis=(2, 4))
    vox = np.round(grid.transpose(1, 2, 0).reshape(-1), 4)          # (gy*gx*3,) 行优先 H,W,C

    import cv2
    png = os.path.join(OUT_DIR, "yolo_input.png")
    cv2.imwrite(png, out_u8)
    payload = {
        "_doc": "YOLO 模型真正的输入: LetterBox(auto) → RGB → /255 → CHW。页面 /space/yolo/input 的真源",
        "_generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source_note": src_note,
        "weights": os.path.basename(a.weights),
        "imgsz": a.imgsz, "conf": a.conf, "device": a.device,
        "tensor_shape": [1, C, H, W], "dtype": "float32", "range": [0.0, 1.0],
        "src_hw": r["src_hw"], "in_hw": r["in_hw"], "scale": r["scale"], "pad": r["pad"],
        "letterbox": "ultralytics LetterBox(auto=True, stride=32): 长边缩到 imgsz, 短边按比例, 补齐到 32 倍数",
        "ch_stats": r["stats"],
        "dets": r["dets"],
        "timing_ms": {"preprocess_letterbox": r["dt_pre_ms"], "inference": r["dt_inf_ms"]},
        "params_m": round(r["params"] / 1e6, 3),
        "stride": [8, 16, 32],
        "feat_maps": [[H // 8, W // 8], [H // 16, W // 16], [H // 32, W // 32]],
        "png": "yolo_input.png",
        "voxel": {"ds": ds, "gw": gx, "gh": gy, "c": C, "data": vox.tolist()},
    }
    js = os.path.join(OUT_DIR, "yolo_input.json")
    with open(js, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    print(f"源      {src_note}")
    print(f"原图    {r['src_hw'][1]}x{r['src_hw'][0]} → 输入 {W}x{H}  缩放 {r['scale']}")
    print(f"张量    (1,{C},{H},{W}) float32 0~1   {os.path.getsize(js)//1024}KB JSON")
    for s in r["stats"]:
        print(f"  {s['ch']}: min {s['min']:.3f} max {s['max']:.3f} mean {s['mean']:.3f} std {s['std']:.3f} 非零 {s['nz']*100:.1f}%")
    print(f"检出    {len(r['dets'])} 个 " + ", ".join(f"{d['name']} {d['conf']}" for d in r["dets"]))
    print(f"耗时    前处理 {r['dt_pre_ms']}ms · 推理 {r['dt_inf_ms']}ms")
    print(f"落盘    {js}\n        {png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

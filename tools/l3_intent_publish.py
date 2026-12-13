#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🎯 发布 L3 粗意图 → zmax_data/ss_live/l3_intent.json (画布 ss_mani11 的 in3 兜底源)。

为什么要文件总线而不是直接调节点: 画布节点的 in3 端口由上游连线提供; 当那条线为空时,
节点读这个文件 (原子写 + TTL)。这样:
  · 有连线时行为与以前逐位相同 (文件被忽略)
  · 文件过期 (>TTL) 时节点当作没有, 不注入陈旧意图

两种数据源:
  数据集:  --episode 3 --frame 88            (goal = 该 episode 末帧)
  本机图:  --current a.jpg --goal b.jpg
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = "/home/ubuntu/zmax"
sys.path.insert(0, os.path.join(ROOT, "src"))
from head11_l3_probe import DS, rpc  # noqa: E402
from head11_l3_goal_probe import enc_window  # noqa: E402
from lerobot.manifold.intent_head import L3IntentHead  # noqa: E402

OUT = os.path.join(ROOT, "zmax_data/ss_live/l3_intent.json")


def encode_paths(sock_paths: list[str]) -> np.ndarray:
    """本机图片 (任意路径) → z (token 均值)。"""
    import cv2  # noqa: PLC0415
    frames = []
    for p in sock_paths:
        im = cv2.imread(p, cv2.IMREAD_COLOR)
        if im is None:
            raise RuntimeError("读不到图片 %s" % p)
        frames.append(cv2.resize(im, (256, 256), interpolation=cv2.INTER_AREA))
    px = np.stack([np.transpose(f[..., ::-1].astype(np.float32) / 255.0, (2, 0, 1))
                   for f in frames], 0)[None]
    p0 = os.path.join("/dev/shm", "l3pub_%d.npz" % os.getpid())
    np.savez(p0, images=px)
    try:
        r = rpc("/stage/encode", {"bag": p0})
        if not r.get("ok"):
            raise RuntimeError(r.get("reason") or r)
        emb = np.asarray(np.load(r["out_npz"])["embeds"], np.float32)
        return emb.mean(axis=1).ravel()
    finally:
        try:
            os.remove(p0)
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", type=int, default=-1)
    ap.add_argument("--frame", type=int, default=-1)
    ap.add_argument("--current", default="")
    ap.add_argument("--goal", default="")
    ap.add_argument("--pose", default="", help="当前位姿 mm, 逗号分隔 x,y,z (可选, 用于算 target_xyz_mm)")
    ap.add_argument("--step-cap", type=float, default=5.0, help="每拍最多走多少 mm")
    ap.add_argument("--ttl", type=float, default=5.0)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()

    h = L3IntentHead()
    if not h.ready:
        print("头未就绪: %s" % h.reason); return 2

    pose = None
    if a.pose:
        pose = [float(x) for x in a.pose.split(",")[:3]]

    if a.current and a.goal:
        zt = encode_paths([a.current] * 3)
        zg = encode_paths([a.goal] * 3)
        src = "images:%s|%s" % (os.path.basename(a.current), os.path.basename(a.goal))
    elif a.episode >= 0 and a.frame >= 0:
        import cv2  # noqa: PLC0415
        import pyarrow.parquet as pq  # noqa: PLC0415
        meta = {int(r["episode_index"]): r for r in pq.read_table(
            os.path.join(DS, "meta/episodes/chunk-000/file-000.parquet")).to_pylist()}
        m = meta.get(a.episode)
        if not m:
            print("无 episode %d" % a.episode); return 3
        vf = os.path.join(DS, "videos/observation.image/chunk-000/file-%03d.mp4"
                          % int(m["videos/observation.image/file_index"]))
        cap = cv2.VideoCapture(vf)
        nv = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        i = min(max(a.frame, 2), nv - 1)
        zt = enc_window(cap, [i - 2, i - 1, i], cv2)
        zg = enc_window(cap, [nv - 1] * 3, cv2)
        cap.release()
        src = "dataset:ep%d/frame%d (goal=ep 末帧 %d)" % (a.episode, i, nv - 1)
        if pose is None:
            f0, ln = int(m["dataset_from_index"]), int(m["length"])
            k = (ln - 1) / max(1, nv - 1)
            tbf = sorted(glob.glob(os.path.join(DS, "data/**/*.parquet"), recursive=True))[0]
            row = pq.read_table(tbf, columns=["observation.state"]).to_pylist()[
                f0 + int(round(i * k))]["observation.state"]
            pose = [float(v) * 1000.0 for v in row[0:3]]
    else:
        print("要么 --episode/--frame, 要么 --current/--goal"); return 3

    pred = h.predict(zt, zg, pose_now_mm=pose, step_cap_mm=a.step_cap)
    if not pred.get("ok"):
        print("预测失败: %s" % pred.get("reason")); return 4

    rec = {"ts": time.time(), "ts_str": time.strftime("%Y-%m-%d %H:%M:%S"),
           "ttl_s": float(a.ttl), "source": src, "pose_now_mm": pose,
           "intent": pred, "head": {"model": h.npz_path, "meta": h.meta_path,
                                    "cv_mae_mm": pred.get("err_expected_mm"),
                                    "cv_r2": pred.get("cv_r2"),
                                    "created": pred.get("head_created")}}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    os.replace(tmp, a.out)
    print(json.dumps({"ok": True, "wrote": a.out, "delta_to_goal_mm": pred["delta_to_goal_mm"],
                      "norm_mm": pred["norm_mm"], "delta_step_m": pred["delta_step_m"],
                      "err_expected_mm": pred.get("err_expected_mm"),
                      "target_xyz_mm": pred.get("target_xyz_mm"), "source": src},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

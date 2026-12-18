#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""缓存场景轨迹子集图的 SmolVLA VLM embeds (调用进程内 smolvla unix socket /stage/encode)。

只用于 fine-tune 场景 action head; 图像与训练数据同口径:
场景页 viewFrame('top',224,224) 渲染帧 zmax_data/scene_train/images/t*.jpg
(vlm processor 再缩到 config 64×64; 与线上 /stage/encode 完全同一条编码路径)
"""
import json, os, subprocess, time, sys
import numpy as np
import torch
from PIL import Image

ROOT = "/home/ubuntu/zmax"
DATA = os.path.join(ROOT, "zmax_data", "scene_train")
SOCK = os.path.join(ROOT, "zmax_data", "run", "smolvla_model.sock")
OUT = os.path.join(DATA, "smolvla_embeds_400.pt")
N_IMG = int(os.environ.get("SMOLVLA_CACHE_N", "400"))
BATCH = 4
INSTR = "put the optical module into the tray slot"


def main():
    meta = json.load(open(os.path.join(DATA, "samples_meta.json")))
    S = meta["samples"]
    last_ids = sorted(set(int(s["hist"][-1]) for s in S))
    if N_IMG >= len(last_ids):
        sel = last_ids
    else:
        idx = np.linspace(0, len(last_ids) - 1, N_IMG).round().astype(int)
        sel = [last_ids[int(i)] for i in sorted(set(idx.tolist()))]
    print(f"[select] unique_last={len(last_ids)} selected={len(sel)} batch={BATCH}", flush=True)
    embs = []
    t0 = time.time()
    for bi in range(0, len(sel), BATCH):
        chunk = sel[bi:bi + BATCH]
        arr = []
        for idx in chunk:
            im = Image.open(os.path.join(DATA, "images", f"t{idx:05d}.jpg")).convert("RGB")
            im = im.resize((224, 224), Image.BICUBIC)
            arr.append((np.asarray(im, dtype=np.float32) / 255.0).transpose(2, 0, 1))
        x = np.stack(arr, 0)[:, None]
        tmp = "/tmp/_smol_cache_batch.npz"
        np.savez(tmp, image=x)
        body = json.dumps({"bag": tmp, "instruction": INSTR})
        p = subprocess.run(["curl", "-s", "--unix-socket", SOCK, "-X", "POST",
                            "-H", "Content-Type: application/json", "-d", body,
                            "http://localhost/stage/encode"], capture_output=True, text=True, timeout=120)
        try:
            r = json.loads(p.stdout)
        except Exception:
            raise RuntimeError(f"encode 响应非法: {p.stdout[:300]} {p.stderr[:200]}")
        if not r.get("ok"):
            raise RuntimeError(f"encode 失败: {str(r)[:400]}")
        z = np.load(r["out_npz"])
        e = z["embeds"]
        if e.shape[0] != len(chunk):
            raise RuntimeError(f"batch shape mismatch {e.shape} vs {len(chunk)}")
        embs.append(torch.from_numpy(e.astype(np.float16)))
        try:
            os.unlink(r["out_npz"])
        except OSError:
            pass
        done = min(bi + BATCH, len(sel))
        if (bi // BATCH) % 5 == 0 or done == len(sel):
            print(f"[encode] {done}/{len(sel)} shape={tuple(e.shape)} elapsed={time.time()-t0:.1f}s", flush=True)
    emb = torch.cat(embs, 0)
    out = {"img_ids": sel, "embeds": emb, "instruction": INSTR,
           "image_hw": [224, 224], "image_view": "top 224x224 (scene_train)",
           "source": "/stage/encode on smolvla unix socket (same path as live)",
           "ts": time.strftime("%Y%m%d_%H%M%S")}
    torch.save(out, OUT)
    print(f"[done] {OUT} embeds={tuple(emb.shape)} bytes={os.path.getsize(OUT)} elapsed={time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()

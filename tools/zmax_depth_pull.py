#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""4060 深度源: 每 ~1.5s 从 Orin 臂上 D405 的实时 /depth.png 拉取 16 位深度,
原子写到 zmax_data/ss_live/zmax_scene/{depth_raw.npy,depth_meta.json} 供 8793 深度窗口上色。

与旧版区别:
  - 不再 scp 旧的 ~/.zmax/depth/ 静态文件(那个 11-14 后已停更), 也不在拉取失败时伪造 meta.t=now
  - Orin 8794 /depth.png 与臂上彩色 848x480 同源同分辨(彩色对齐), 单位 0.1mm (depth_scale=0.0001m)
  - 只有真正拿到并解码成功才更新 raw + meta; 失败时不改文件, 页面按真实帧龄报陈旧
"""
import json
import os
import time
import urllib.request

import cv2
import numpy as np

ORIN_STATUS = "http://10.163.149.129:8794/"
ORIN_DEPTH = "http://10.163.149.129:8794/depth.png"
DST = "/home/ubuntu/zmax/zmax_data/ss_live/zmax_scene"
NPY = os.path.join(DST, "depth_raw.npy")
META = os.path.join(DST, "depth_meta.json")
DEPTH_SCALE = 0.0001          # m / unit (D405 raw 0.1mm)
RANGE_M = [0.15, 1.20]
VALID_LO, VALID_HI = 0.05, 6.0
POLL_S = 0.8


def _get(url: str, timeout: float = 2.5) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def main() -> int:
    os.makedirs(DST, exist_ok=True)
    n = 0
    ts = []
    last_ok = 0.0
    while True:
        t0 = time.time()
        try:
            st = json.loads(_get(ORIN_STATUS).decode("utf-8"))
            data = _get(ORIN_DEPTH)
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
            if img is None or img.dtype != np.uint16 or img.ndim != 2:
                raise RuntimeError("bad depth png: %s %s" % (None if img is None else img.shape,
                                                             None if img is None else img.dtype))
            raw = np.ascontiguousarray(img)
            d = raw.astype(np.float32) * DEPTH_SCALE
            valid = (d > VALID_LO) & (d < VALID_HI)
            v = d[valid]
            h, w = raw.shape
            now = time.time()
            n += 1
            ts.append(now)
            ts = [t for t in ts if now - t < 5.0]
            meta = {
                "t": round(now, 3),
                "frames": n,
                "fps": round(len(ts) / max(0.1, now - ts[0]) if len(ts) > 1 else 0.0, 2),
                "w": w, "h": h, "depth_scale": DEPTH_SCALE, "range_m": RANGE_M,
                "valid_pct": round(float(valid.mean()) * 100.0, 1),
                "near_m": round(float(v.min()), 3) if v.size else None,
                "median_m": round(float(np.median(v)), 3) if v.size else None,
                "center_m": round(float(d[h // 2, w // 2]), 3) if d[h // 2, w // 2] > 0 else None,
                "src_stamp_age_s": round(float(st.get("depth_age_s") or 0.0)
                                          + (time.time() - t0), 3),
                "colored_by": "host",
                "pull_from": "orin:8794/depth.png",
                "src_age_s": st.get("age_s"),
                "src_fps": st.get("fps"),
            }
            tmp = NPY + ".tmp.npy"
            np.save(tmp, raw)
            os.replace(tmp, NPY)
            mtmp = META + ".tmp"
            with open(mtmp, "w", encoding="utf-8") as fh:
                json.dump(meta, fh, ensure_ascii=False)
            os.replace(mtmp, META)
            last_ok = now
        except Exception as e:                                                 # noqa: BLE001
            if time.time() - last_ok > 5.0:
                print("[depth-pull] err: %s: %s" % (type(e).__name__, str(e)[:160]), flush=True)
        time.sleep(max(0.2, POLL_S - (time.time() - t0)))


if __name__ == "__main__":
    raise SystemExit(main())

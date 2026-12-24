#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""轻量资源看门狗: 每 N 秒把 CPU/内存/swap/磁盘/加速卡/学生训练状态追加到 jsonl.

只读采样 + 写日志; 不改系统配置、不杀服务。阈值触发只记 alert 字段。
用法: python3 resource_watch.py [--interval 30] [--out zmax_data/resource_monitor/resource.jsonl]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENE_STUDENT = os.path.join(
    os.environ.get("ZMAX_STUDENT_DIR") or os.path.join(REPO, "zmax_data", "scene_student"),
    "status.json")


def _cmd(cmd, timeout=4):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (p.stdout or "").strip(), p.returncode
    except Exception:
        return "", 1


def _meminfo():
    d = {}
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                k, _, v = line.partition(":")
                parts = v.strip().split()
                if parts:
                    d[k.strip()] = float(parts[0]) / 1024.0 / 1024.0  # MiB -> GiB for MemTotal etc
    except Exception:
        pass
    return d


def _gpu():
    out = {"kind": None}
    s, rc = _cmd(["nvidia-smi",
                  "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                  "--format=csv,noheader,nounits"])
    if rc == 0 and s:
        parts = [x.strip() for x in s.splitlines()[0].split(",")]
        if len(parts) >= 6:
            try:
                out = {"kind": "nvidia", "name": parts[0], "util_pct": float(parts[1]),
                       "mem_used_mb": float(parts[2]), "mem_total_mb": float(parts[3]),
                       "temp_c": float(parts[4])}
            except Exception:
                pass
            return out
    s, rc = _cmd(["xpu-smi", "stats", "-d", "0"])
    if rc == 0 and s:
        util = None
        for line in s.splitlines():
            if "GPU Utilization" in line:
                try:
                    util = float(line.split(":")[-1].replace("%", "").strip().split()[0])
                except Exception:
                    pass
        out = {"kind": "intel_xpu", "util_pct": util}
    return out


def sample(interval):
    host = socket.gethostname()
    load = os.getloadavg()
    mem = _meminfo()
    total = mem.get("MemTotal", 0.0)
    avail = mem.get("MemAvailable", 0.0)
    swap_total = mem.get("SwapTotal", 0.0)
    swap_free = mem.get("SwapFree", 0.0)
    swap_used = max(0.0, swap_total - swap_free)
    du = shutil.disk_usage(REPO if os.path.isdir(REPO) else "/")
    rec = {
        "ts": time.time(),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "host": host,
        "load1": round(load[0], 2), "nproc": os.cpu_count(),
        "load_pct": round(100.0 * load[0] / max(1, os.cpu_count() or 1), 1),
        "mem_total_gb": round(total, 2), "mem_avail_gb": round(avail, 2),
        "mem_used_gb": round(total - avail, 2),
        "swap_total_gb": round(swap_total, 2), "swap_used_gb": round(swap_used, 2),
        "disk_used_pct": round(100.0 * du.used / max(1, du.total), 1),
        "gpu": _gpu(),
        "student": None,
        "alerts": [],
    }
    try:
        with open(SCENE_STUDENT, "r", encoding="utf-8") as fh:
            st = json.load(fh)
        rec["student"] = {"state": st.get("state"), "stage": st.get("stage"),
                          "round": st.get("round"), "msg": (st.get("msg") or "")[:120]}
    except Exception:
        rec["student"] = {"state": "idle"}
    if avail < 1.5:
        rec["alerts"].append("mem_avail<1.5GB")
    if total > 0 and total - avail > 0.94 * total:
        rec["alerts"].append("mem_used>94%")
    if rec["load_pct"] > 150:
        rec["alerts"].append("load>1.5*nproc")
    if rec["disk_used_pct"] > 92:
        rec["alerts"].append("disk>92%")
    if swap_total > 0 and swap_used > 0.85 * swap_total:
        rec["alerts"].append("swap>85%")
    os.makedirs(os.path.dirname(interval["out"]), exist_ok=True)
    with open(interval["out"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=30.0)
    ap.add_argument("--out", default=os.path.join(REPO, "zmax_data", "resource_monitor", "resource.jsonl"))
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    while True:
        try:
            sample({"out": a.out})
        except Exception as e:
            print("watch err:", e, flush=True)
        if a.once:
            break
        time.sleep(max(5.0, a.interval))


if __name__ == "__main__":
    main()

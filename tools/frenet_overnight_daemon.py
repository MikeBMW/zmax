#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aibox 通宵训练守护: 每轮通过 VEH.5.437 chain/frenet (HTTP) 触发训练, 循环到早上/停止文件.
不直接改机械臂; 只在 8888 本机模型服务上调用 train.
"""
import json, os, time, urllib.request
ROOT = "/home/aibox/zmax"
BASE = "http://127.0.0.1:8888"
PIDF = os.path.join(ROOT, "zmax_data", "autolearn", "frenet_service.pid")
STATUS = os.path.join(ROOT, "zmax_data", "frenet_self", "overnight_status.json")
LOG = os.path.join(ROOT, "zmax_data", "frenet_self", "overnight_daemon.log")
STOP = os.path.join(ROOT, "zmax_data", "frenet_self", "overnight_stop")

def log(s):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%F %T"), s))
    except Exception:
        pass
    print(s, flush=True)

def _running():
    try:
        pid = int(open(PIDF).read().strip())
        st = open("/proc/%d/stat" % pid).read().split()
        if len(st) > 2 and st[2] == "Z":
            return False, pid
        return bool(open("/proc/%d/cmdline" % pid, "rb").read()), pid
    except Exception:
        return False, None

def _post(obj):
    req = urllib.request.Request(BASE + "/space/model/api/intact/chain/frenet",
                                 data=json.dumps(obj).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())

def main():
    log("daemon_start")
    epochs_cycle = [80, 100, 120, 80, 100]
    rnd = 0
    while not os.path.exists(STOP):
        try:
            run, pid = _running()
            if run:
                time.sleep(20); continue
            ep = epochs_cycle[rnd % len(epochs_cycle)]
            r = _post({"action": "train", "epochs": ep, "device": "musa"})
            log("trigger round=%d epochs=%d -> ok=%s started=%s pid=%s reason=%s" % (
                rnd, ep, r.get("ok"), r.get("started"), r.get("pid"), r.get("reason")))
            if not r.get("started"):
                time.sleep(30); continue
            # wait for process exit
            t0 = time.time()
            while time.time() - t0 < 7200:
                time.sleep(15)
                run2, pid2 = _running()
                if not run2:
                    break
            time.sleep(3)
            try:
                st = json.load(open(STATUS))
                log("round_done round=%d status=%s gate=%s summary=%s" % (
                    rnd, st.get("status"), st.get("gate"), (st.get("summary") or {}).get("intact_frenet")))
            except Exception as e:
                log("round_done round=%d status_unreadable %s" % (rnd, e))
            rnd += 1
            time.sleep(45)
        except Exception as e:
            log("daemon_err %s: %s" % (type(e).__name__, e))
            time.sleep(30)

if __name__ == "__main__":
    main()

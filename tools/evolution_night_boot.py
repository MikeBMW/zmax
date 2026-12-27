#!/usr/bin/env python3
"""夜间进化引导: 等当前状态空间教师任务自然结束 → 重启 8888 加载页面补丁 → 启动 evolution_overnight (基线规则7盘录教师数据+训练)."""
import json, urllib.request, time, subprocess, sys, os
from datetime import datetime

LOG = "/home/ubuntu/zmax/reports/overnight_debug/evolution_night_boot.log"
RUNTIME = "http://127.0.0.1:8888/space/state-space/runtime"

def log(m):
    line = "[%s] %s" % (datetime.now().strftime("%F %T"), m)
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")
    except Exception: pass

def runtime():
    try:
        with urllib.request.urlopen(RUNTIME, timeout=10) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None

def main():
    log("boot: 等待当前状态空间任务结束 (不打断用户正在跑的融合7盘)")
    t0 = time.time()
    while time.time() - t0 < 3600:
        rt = runtime()
        if rt is not None:
            job = rt.get("job") or {}
            if not job.get("running") and not rt.get("teacher_running"):
                log("boot: 后端已空闲 (job=%s phase=%s trays=%s)" % (job.get("job_id"), job.get("phase"), job.get("trays_done")))
                break
            if int(time.time() - t0) % 60 < 6:
                log("boot: 等待中 job=%s mode=%s phase=%s trays=%s steps=%s" % (
                    job.get("job_id"), job.get("fusion_mode"), job.get("phase"), job.get("trays_done"), job.get("steps")))
        time.sleep(5)
    else:
        log("boot: 等待超时, 仍继续")
    log("boot: 重启 8888 加载 dataspace 链接补丁")
    subprocess.run(["sudo", "-n", "systemctl", "restart", "--no-block", "zmax-space-8888"], check=False)
    time.sleep(12)
    for _ in range(20):
        if runtime() is not None: break
        time.sleep(3)
    log("boot: 启动 evolution_overnight (role=student 基线规则页, 不抢用户教师页)")
    os.execv(sys.executable, [sys.executable, "/home/ubuntu/zmax/tools/evolution_overnight.py"])

if __name__ == "__main__":
    main()

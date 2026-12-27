#!/usr/bin/env python3
"""自主进化夜间循环: 正常 7 盘固定轨迹摆盘(记录教师数据) + 状态空间训练 SmolVLA/INTACT 并发.

每轮:
  1. 等待场景页空闲 → 点 7盘摆盘 (整页刷新复位 → 自动启动本地 teacherLoop 固定轨迹 7盘, 自动录教师帧)
  2. 同时在 8888 状态空间 runtime 启动学生训练 (cycle=false, sample_mode=recent 用最近教师 episode)
  3. 等两者结束 → 记录指标到 reports/evolution_overnight/rounds.jsonl → 下一轮
停止: touch reports/evolution_overnight/STOP 或到 EVO_HOURS/EVO_MAX_ROUNDS
"""
import json
import os
import subprocess
import sys
import time
import traceback
import urllib.request
from datetime import datetime

REPO = "/home/ubuntu/zmax"
OUT_DIR = os.path.join(REPO, "reports", "evolution_overnight")
os.makedirs(OUT_DIR, exist_ok=True)
LOG_PATH = os.path.join(OUT_DIR, "run.log")
ROUNDS_JSONL = os.path.join(OUT_DIR, "rounds.jsonl")
STOP_FILE = os.path.join(OUT_DIR, "STOP")
CDP_PORT = 9222
RUNTIME = "http://127.0.0.1:8888/space/state-space/runtime"
SCENE_URL = "http://127.0.0.1:8888/space/tray/scene_marvin_900?role=student&rt=15"
DATA_DIR = os.path.join(REPO, "zmax_data", "scene_student")
TEACHER_JSONL = os.path.join(DATA_DIR, "teacher.jsonl")
STATUS_JSON = os.path.join(DATA_DIR, "status.json")
LOSS_HISTORY = os.path.join(DATA_DIR, "loss_history.json")

CHROME = "/home/ubuntu/.hermes/tools/chromium-1208/chrome-linux64/chrome"
CHROME_DIR = "/home/ubuntu/.hermes/cache/scratch/chrome-scene900"

MAX_SAMPLES = int(os.environ.get("EVO_MAX_SAMPLES", "96"))
LEFT_EPOCHS = int(os.environ.get("EVO_LEFT_EPOCHS", "12"))
RIGHT_EPOCHS = int(os.environ.get("EVO_RIGHT_EPOCHS", "8"))
SAMPLE_EPISODES = int(os.environ.get("EVO_SAMPLE_EPISODES", "3"))
HOURS = float(os.environ.get("EVO_HOURS", "8"))
MAX_ROUNDS = int(os.environ.get("EVO_MAX_ROUNDS", "40"))
ROUND_TIMEOUT = float(os.environ.get("EVO_ROUND_TIMEOUT", "1500"))


def log(msg):
    line = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


def http_json(url, data=None, timeout=20):
    try:
        if data is None:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        req = urllib.request.Request(url, data=json.dumps(data, ensure_ascii=False).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"_err": "%s: %s" % (type(e).__name__, e)}


def runtime_get():
    return http_json(RUNTIME, timeout=10)


def _cdp_tabs():
    import urllib.request as _u
    with _u.urlopen("http://127.0.0.1:%d/json/list" % CDP_PORT, timeout=8) as r:
        return json.loads(r.read().decode())


def _cdp_tab():
    try:
        tabs = _cdp_tabs()
    except Exception:
        return None
    for t in tabs:
        if t.get("type") == "page" and "scene_marvin_900" in (t.get("url") or ""):
            return t
    return None


def _cdp_nav(url):
    """把已存在的 CDP 页导航到目标 URL (避免同端口重复启动 Chrome 失败)."""
    import websocket
    try:
        tabs = _cdp_tabs()
    except Exception:
        return False
    pg = next((t for t in tabs if t.get("type") == "page"), None)
    if not pg:
        return False
    try:
        ws = websocket.create_connection(pg["webSocketDebuggerUrl"], timeout=15, suppress_origin=True)
        try:
            ws.send(json.dumps({"id": 1, "method": "Page.navigate", "params": {"url": url}}))
            for _ in range(40):
                try:
                    resp = json.loads(ws.recv())
                except Exception:
                    break
                if resp.get("id") == 1:
                    break
        finally:
            try: ws.close()
            except Exception: pass
        return True
    except Exception as e:
        log("CDP 导航失败: %s" % e)
        return False


def ensure_chrome():
    try:
        if _cdp_tab():
            return True
        if _cdp_nav(SCENE_URL):
            for _ in range(25):
                time.sleep(1.5)
                if _cdp_tab():
                    time.sleep(6)
                    return True
    except Exception:
        pass
    log("场景页未找到, 尝试启动可见 Chromium (CDP %d)" % CDP_PORT)
    os.makedirs(CHROME_DIR, exist_ok=True)
    args = [CHROME, "--remote-debugging-port=%d" % CDP_PORT, "--user-data-dir=" + CHROME_DIR,
            "--no-first-run", "--no-default-browser-check", "--no-sandbox",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows", "--window-size=1400,950", SCENE_URL]
    try:
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    except Exception as e:
        log("启动 Chromium 失败: %s" % e)
        return False
    for _ in range(20):
        time.sleep(1.5)
        try:
            if _cdp_tab():
                time.sleep(5)
                return True
        except Exception:
            pass
    return False


def cdp_eval(expr, timeout=45):
    import websocket
    last = None
    for attempt in range(3):
        tab = _cdp_tab()
        if not tab:
            if ensure_chrome():
                tab = _cdp_tab()
            if not tab:
                last = RuntimeError("no scene tab on CDP %d" % CDP_PORT)
                time.sleep(2)
                continue
        try:
            ws = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=timeout, suppress_origin=True)
            try:
                ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
                    "expression": expr, "awaitPromise": True, "returnByValue": True}}))
                while True:
                    resp = json.loads(ws.recv())
                    if resp.get("id") == 1:
                        break
                res = resp.get("result", {})
                if "exceptionDetails" in res:
                    raise RuntimeError("js exception: %s" % str(res["exceptionDetails"])[:300])
                return res.get("result", {}).get("value")
            finally:
                try: ws.close()
                except Exception: pass
        except Exception as e:
            last = e
            time.sleep(2 + attempt * 2)
    raise last or RuntimeError("cdp_eval failed")


def js_state():
    expr = ("JSON.stringify({url:location.href,role:(typeof ROLE!=='undefined'?ROLE:'') ,"
            "btn:(document.getElementById('bState')||{}).textContent||'',"
            "stat:(document.getElementById('stat')||{}).textContent||'',"
            "on:!!(window.__STATE_GET&&window.__STATE_GET()&&window.__STATE_GET().on),"
            "traysDone:(window.__STATE_GET&&window.__STATE_GET()&&window.__STATE_GET().traysDone)||0,"
            "phase:(window.__TEACHER_STATUS&&window.__TEACHER_STATUS.phase)||'',"
            "action:(window.__TEACHER_STATUS&&window.__TEACHER_STATUS.action)||'',"
            "localMode:!!window.__TEACHER_LOCAL_MODE,"
            "hasStart:typeof window.__START_TEACHER_LOCAL,"
            "recOn:!!(window.__TEACHER_REC&&window.__TEACHER_REC.state().on)})")
    raw = cdp_eval(expr)
    try:
        return json.loads(raw) if isinstance(raw, str) else (raw or {})
    except Exception:
        return {}


def teacher_lines():
    try:
        with open(TEACHER_JSONL, "rb") as fh:
            return fh.read().count(b"\n")
    except Exception:
        return -1


def read_json_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def wait_idle_before_round(max_wait=1000):
    t0 = time.time()
    last_log = 0
    while time.time() - t0 < max_wait:
        st = js_state()
        rt = runtime_get()
        sj = rt.get("student_job") or {}
        if not st.get("on") and not sj.get("running"):
            return True
        if time.time() - last_log >= 30:
            last_log = time.time()
            log("等待上一轮结束: 场景 on=%s trays=%s phase=%s | 训练 running=%s stage=%s" % (
                st.get("on"), st.get("traysDone"), st.get("phase"),
                sj.get("running"), sj.get("stage")))
        time.sleep(3)
    return False


def start_local_7tray():
    """点 7盘摆盘 (刷新复位+自动固定轨迹), 必要时兜底直接启动本地 teacherLoop."""
    st = js_state()
    if st.get("on"):
        return True
    cdp_eval("document.getElementById('bState').click(); 'clicked'")
    t0 = time.time()
    while time.time() - t0 < 35:
        time.sleep(2)
        try:
            st = js_state()
        except Exception:
            continue
        if st.get("on"):
            break
    if not st.get("on"):
        # 兜底: 直接调用本地固定轨迹入口 (页面已加载新 JS 的情况)
        try:
            cdp_eval("(window.__START_TEACHER_LOCAL && window.__START_TEACHER_LOCAL()); 'fallback'")
        except Exception as e:
            log("兜底启动本地 teacherLoop 失败: %s" % e)
        t0 = time.time()
        while time.time() - t0 < 20:
            time.sleep(2)
            try:
                st = js_state()
            except Exception:
                continue
            if st.get("on"):
                break
    if not st.get("on"):
        log("7盘摆盘启动失败: %s" % json.dumps(st, ensure_ascii=False)[:500])
        return False
    # 确保教师记录打开 (新 JS 在 startTeacherLocal 里已自动 start)
    try:
        rec = cdp_eval("(function(){try{if(!window.__TEACHER_REC) return 'no_rec';"
                       "if(!window.__TEACHER_REC.state().on) window.__TEACHER_REC.start();"
                       "return JSON.stringify(window.__TEACHER_REC.state());}catch(e){return 'ERR '+e;}})()")
        log("教师记录: %s" % rec)
    except Exception as e:
        log("检查教师记录失败: %s" % e)
    return True


def start_training():
    body = {"cycle": False, "max_rounds": 1, "max_samples": MAX_SAMPLES,
            "left_epochs": LEFT_EPOCHS, "right_epochs": RIGHT_EPOCHS,
            "skip_warmup": False, "sample_mode": "recent",
            "sample_episodes": SAMPLE_EPISODES}
    r = http_json(RUNTIME + "/student/start", body, timeout=30)
    ok = bool(r.get("ok"))
    log("启动训练: ok=%s err=%s job=%s" % (ok, r.get("err"), r.get("job_id") or (r.get("job") or {}).get("job_id")))
    if not ok and "already running" in str(r.get("err") or ""):
        return True
    return ok


def wait_round(round_idx):
    t0 = time.time()
    last = 0
    train_done_at = None
    while time.time() - t0 < ROUND_TIMEOUT:
        try:
            st = js_state()
        except Exception:
            st = {}
        rt = runtime_get()
        sj = rt.get("student_job") or {}
        run_on = bool(st.get("on"))
        tr_on = bool(sj.get("running"))
        if time.time() - last >= 30:
            last = time.time()
            log("R%02d 进度: 摆盘 on=%s %s/7 %s | 训练 running=%s stage=%s round=%s" % (
                round_idx, run_on, st.get("traysDone"), st.get("action") or st.get("phase"),
                tr_on, sj.get("stage"), sj.get("round")))
        if not run_on and not tr_on:
            return True, time.time() - t0
        time.sleep(5)
    log("R%02d 超时 %.0fs, 尝试停止本地摆盘/保留训练收尾" % (round_idx, ROUND_TIMEOUT))
    try:
        cdp_eval("(window.__TEACHER_STOP && window.__TEACHER_STOP()); 'stopped'")
    except Exception:
        pass
    return False, time.time() - t0


def collect_metrics(round_idx, lines_before, secs, ok):
    st = js_state() if True else {}
    rt = runtime_get()
    sj = rt.get("student_job") or {}
    ls = read_json_file(STATUS_JSON)
    lh = read_json_file(LOSS_HISTORY)
    rounds = lh.get("rounds") or []
    last_round = rounds[-1] if rounds else {}
    rec = {
        "round": round_idx,
        "ts": datetime.now().isoformat(timespec="seconds"),
        "secs": round(secs, 1),
        "ok": bool(ok),
        "teacher_lines_added": teacher_lines() - lines_before,
        "teacher_lines_total": teacher_lines(),
        "scene": {"traysDone": st.get("traysDone"), "phase": st.get("phase"),
                  "action": st.get("action"), "stat": st.get("stat")},
        "train": {"job": {k: sj.get(k) for k in ("job_id", "running", "ok", "error", "rounds_done", "phase")},
                  "learn": {k: ls.get(k) for k in ("state", "stage", "round", "left_saved", "right_saved",
                                                   "left", "right", "all_done", "msg")},
                  "last_round": last_round},
    }
    with open(ROUNDS_JSONL, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with open(os.path.join(OUT_DIR, "round_%02d.json" % round_idx), "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=2)
    lft = (ls.get("left") or {})
    rgt = (ls.get("right") or {})
    log("R%02d 完成 ok=%s %.0fs: 新增教师帧=%d 总=%d | 左 saved=%s %s→%s | 右 saved=%s %s→%s" % (
        round_idx, ok, secs, rec["teacher_lines_added"], rec["teacher_lines_total"],
        ls.get("left_saved"),
        (lft.get("before") or {}).get("first_tcp_err_mm"), (lft.get("after") or {}).get("first_tcp_err_mm"),
        ls.get("right_saved"),
        (rgt.get("before") or {}).get("mae_deg"), (rgt.get("after") or {}).get("mae_deg")))
    with open(os.path.join(OUT_DIR, "pid.log"), "a", encoding="utf-8") as fh:
        fh.write("round=%d ts=%s secs=%.1f ok=%s\n" % (round_idx, rec["ts"], secs, ok))
    return rec


def main():
    log("=== 自主进化夜间循环启动 pid=%d 时长<=%.1fh 最多%d轮 max_samples=%d ===" % (
        os.getpid(), HOURS, MAX_ROUNDS, MAX_SAMPLES))
    if not ensure_chrome():
        log("没有场景页, 退出")
        return 1
    # 确保状态空间 runtime 可达, 且当前教师通道任务（如用户手动点的融合7盘）已结束
    for _ in range(30):
        rt = runtime_get()
        if "_err" not in rt:
            break
        time.sleep(3)
    log("等待当前状态空间任务结束...")
    for _ in range(360):
        rt = runtime_get()
        if "_err" in rt:
            time.sleep(4); continue
        job = rt.get("job") or {}
        if not job.get("running") and not rt.get("teacher_running"):
            log("状态空间空闲, 开始夜间循环")
            break
        log("等待后端任务: job=%s phase=%s trays=%s" % (job.get("job_id"), job.get("phase"), job.get("trays_done")))
        time.sleep(5)
    end_ts = time.time() + HOURS * 3600.0
    round_idx = 0
    fails = 0
    # 轮次编号接着已有 round 记录
    try:
        existing = [json.loads(x) for x in open(ROUNDS_JSONL, encoding="utf-8") if x.strip()]
        if existing:
            round_idx = max(int(r.get("round") or 0) for r in existing)
    except Exception:
        pass
    while time.time() < end_ts and round_idx < MAX_ROUNDS:
        if os.path.exists(STOP_FILE):
            log("发现 STOP 文件, 退出")
            break
        round_idx += 1
        lines_before = teacher_lines()
        try:
            log("R%02d 开始: 等场景空闲..." % round_idx)
            if not wait_idle_before_round():
                log("R%02d 上一轮未结束, 跳过本轮" % round_idx)
                round_idx -= 1
                time.sleep(10)
                continue
            ok_start = start_local_7tray()
            if not ok_start:
                fails += 1
                if fails >= 5:
                    log("连续 %d 次启动失败, 退出" % fails)
                    break
                time.sleep(8)
                round_idx -= 1
                continue
            fails = 0
            time.sleep(2)
            tr_ok = start_training()
            if not tr_ok:
                log("R%02d 训练启动失败, 但摆盘继续; 下一轮再试" % round_idx)
            ok_wait, secs = wait_round(round_idx)
            collect_metrics(round_idx, lines_before, secs, ok_wait and tr_ok)
        except Exception as e:
            log("R%02d 异常: %s" % (round_idx, traceback.format_exc()[-1200:]))
            fails += 1
            if fails >= 20:
                log("连续异常过多, 退出")
                break
            time.sleep(15)
        time.sleep(3)
    log("=== 自主进化循环结束 (rounds=%d) ===" % round_idx)
    return 0


if __name__ == "__main__":
    sys.exit(main())

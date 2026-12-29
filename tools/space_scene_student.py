# -*- coding: utf-8 -*-
"""👩‍🏫→🧑‍🎓 场景页教师轨迹记录 + 学生学习后台任务 (server 侧).

教师循环执行 ①视觉引导/②上料/⑦上料翻面 时, 页面把带顶视 224 图像与双臂 q/tcp/grip
的轨迹样本 POST 到 /space/tray/scene/teacher_record; 本模块落盘到
zmax_data/scene_student/{teacher.jsonl,images/}.

点击「学生」POST /space/tray/scene/student_learn: 启动 `student_learn_scene.py`
子进程, 左臂用 SmolVLA scene action head、右臂用 INTACT native intent_actor
分别从教师轨迹做行为克隆微调; 子进程写 status.json, 页面轮询 student_status.

本模块只依赖标准库, 可被 space_server.py 的 system python 直接 import.
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import subprocess
import sys
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(REPO, "zmax_data", "scene_student")
IMG_DIR = os.path.join(DATA_DIR, "images")
TEACHER_JSONL = os.path.join(DATA_DIR, "teacher.jsonl")
STATUS_JSON = os.path.join(DATA_DIR, "status.json")
LOG_FILE = os.path.join(DATA_DIR, "train.log")

_LOCK = threading.Lock()
MIN_L = 4
MIN_R = 4


def _ensure_dirs():
    os.makedirs(IMG_DIR, exist_ok=True)
    os.makedirs(os.path.join(DATA_DIR, "backups"), exist_ok=True)


def _counts():
    n = {"total": 0, "L": 0, "R": 0, "episodes": 0}
    eps = set()
    try:
        with open(TEACHER_JSONL, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                n["total"] += 1
                for sd in ("L", "R"):
                    q = (r.get(sd) or {}).get("q")
                    if isinstance(q, list) and len(q) >= 6:
                        n[sd] += 1
                if r.get("ep") is not None:
                    eps.add(str(r.get("ep")))
    except OSError:
        pass
    n["episodes"] = len(eps)
    return n


def _write_status(d):
    _ensure_dirs()
    tmp = STATUS_JSON + ".tmp.%d.%d.%d" % (os.getpid(), threading.get_ident(), time.time_ns())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, STATUS_JSON)


def _read_status():
    try:
        with open(STATUS_JSON, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _read_loss_history():
    try:
        with open(os.path.join(DATA_DIR, "loss_history.json"), "r", encoding="utf-8") as fh:
            h = json.load(fh)
        if isinstance(h, dict):
            h.setdefault("left_curve", [])
            h.setdefault("right_curve", [])
            h.setdefault("rounds", [])
            return h
    except Exception:
        pass
    return {"left_curve": [], "right_curve": [], "rounds": []}


def _pid_alive(pid):
    try:
        pid = int(pid)
        if pid <= 0:
            return False
        os.kill(pid, 0)
        # SIGTERM 后子进程可能变僵尸 (Z) 未被 waitpid 回收: os.kill(pid,0) 仍成功, 必须看 /proc 状态
        try:
            with open("/proc/%d/stat" % pid, "r", encoding="utf-8", errors="replace") as fh:
                s = fh.read()
            rp = s.rfind(")")
            if rp >= 0 and len(s) > rp + 2:
                state = s[rp + 2:rp + 3]
                if state in ("Z", "X", "x"):
                    try:
                        os.waitpid(pid, os.WNOHANG)
                    except Exception:
                        pass
                    return False
        except OSError:
            return False
        return True
    except Exception:
        return False


def record_samples(body):
    """保存页面发来的一批教师轨迹 (图像 dataURL 或空)."""
    if not isinstance(body, dict):
        return {"ok": False, "err": "body 必须是 JSON 对象"}
    samples = body.get("samples")
    if not isinstance(samples, list) or not samples:
        return {"ok": False, "err": "samples 为空"}
    if len(samples) > 200:
        samples = samples[:200]
    _ensure_dirs()
    saved = 0
    with _LOCK:
        with open(TEACHER_JSONL, "a", encoding="utf-8") as fp:
            for i, s in enumerate(samples):
                if not isinstance(s, dict):
                    continue
                rec = {
                    "ep": s.get("ep"),
                    "ts": s.get("ts"),
                    "R": s.get("R"),
                    "L": s.get("L"),
                    "img": None,
                }
                img = s.get("img")
                if isinstance(img, str) and len(img) > 100:
                    try:
                        raw = img.split(",", 1)[1] if img.startswith("data:") and "," in img else img
                        raw = base64.b64decode(raw)
                        if len(raw) >= 200:
                            name = "%d_%d_%s.jpg" % (int(time.time() * 1000), i,
                                                     secrets.token_hex(4))
                            with open(os.path.join(IMG_DIR, name), "wb") as fh:
                                fh.write(raw)
                            rec["img"] = "images/" + name
                    except Exception:
                        rec["img"] = None
                fp.write(json.dumps(rec, ensure_ascii=False) + "\n")
                saved += 1
            fp.flush()
            try:
                os.fsync(fp.fileno())
            except OSError:
                pass
    return {"ok": True, "saved": saved, "counts": _counts(), "data_dir": DATA_DIR}


def _pick_python():
    cands = [
        os.environ.get("ZMAX_STUDENT_PYTHON"),
        "/home/intel/gsxpu-venv/bin/python",
        "/home/ubuntu/zmax/.venv/bin/python",
        os.path.join(REPO, ".venv", "bin", "python"),
        os.path.join(REPO, "gui-venv311", "bin", "python"),
        sys.executable,
    ]
    for p in cands:
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return sys.executable


def _pick_model_root():
    env = os.environ.get("ZMAX_MODEL_ROOT")
    if env and os.path.isdir(env):
        return env
    for p in ("/home/intel/zmax_models", REPO):
        if os.path.isdir(os.path.join(p, "zmax_data", "stable-wm-cache", "checkpoints")):
            return p
    return REPO


_COUNTS_CACHE = {"key": None, "val": None, "ts": 0.0}


def _counts_cached(ttl=30.0):
    """_counts() 扫 35MB teacher.jsonl 约 6s; 页面 1s 轮询不能每次扫, 按 (mtime,size) 缓存."""
    try:
        st = os.stat(TEACHER_JSONL)
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    now = time.time()
    c = _COUNTS_CACHE
    if c["val"] is not None and (c["key"] == key or (now - c["ts"]) < ttl):
        return dict(c["val"])
    v = _counts()
    _COUNTS_CACHE.update(key=key, val=dict(v), ts=now)
    return v


def learn_status(fast=False):
    st = _read_status() or {"state": "idle", "stage": "", "msg": "尚未开始"}
    st = dict(st)
    if st.get("state") == "running":
        pid = st.get("pid")
        if pid and not _pid_alive(pid):
            st["state"] = "error"
            st["stage"] = "dead"
            st["msg"] = "训练进程已退出 (pid %s 不在), 查看日志 %s" % (pid, LOG_FILE)
            st["updated_at"] = time.time()
            # 只读检测, 绝不回写 status.json: 并发 learn_status() 会把旧 job 的 error 覆盖到新 job 上
    st["ok"] = True
    if not fast:
        st["counts"] = _counts_cached()
    st["log"] = LOG_FILE
    h = _read_loss_history()
    last_round = 0
    for arr in (h.get("left_curve") or [], h.get("right_curve") or [], h.get("rounds") or []):
        for it in arr:
            try:
                last_round = max(last_round, int(it.get("round") or 0))
            except Exception:
                pass
    st["last_round"] = max(last_round, int(st.get("round") or 0))
    return st


def start_learn(body=None):
    """POST /space/tray/scene/student_learn: 启动后台学生学习子进程."""
    body = body if isinstance(body, dict) else {}
    _ensure_dirs()
    with _LOCK:
        cur = _read_status() or {}
        if cur.get("state") == "running" and _pid_alive(cur.get("pid")):
            out = dict(cur)
            out["ok"] = True
            out["already"] = True
            out["counts"] = _counts()
            return out
        c = _counts_cached()
        miss = []
        if c["L"] < MIN_L:
            miss.append("左臂(SmolVLA) 需≥%d 帧, 当前 %d" % (MIN_L, c["L"]))
        if c["R"] < MIN_R:
            miss.append("右臂(INTACT) 需≥%d 帧, 当前 %d" % (MIN_R, c["R"]))
        if miss:
            return {"ok": False, "err": "教师动作样本不足: " + "; ".join(miss),
                    "counts": c, "hint": "先点「教师」让无限循环跑一段 (上料/翻面动作会被记录), 再点「学生」"}
        py = _pick_python()
        model_root = _pick_model_root()
        job_id = time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(2)
        script = os.path.join(REPO, "tools", "student_learn_scene.py")
        if not os.path.isfile(script):
            return {"ok": False, "err": "缺少训练脚本 %s" % script}
        log = open(LOG_FILE, "ab")
        env = dict(os.environ)
        env.setdefault("PYTHONUNBUFFERED", "1")
        for k, v in (("SMOLVLA_CKPT", os.path.join(model_root, "outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model")),
                     ("STABLEWM_HOME", os.path.join(model_root, "zmax_data/stable-wm-cache"))):
            env.setdefault(k, v)
        if body.get("left_epochs"):
            env["STUDENT_SMOLVLA_EPOCHS"] = str(max(1, int(body.get("left_epochs"))))
        if body.get("right_epochs"):
            env["STUDENT_INTACT_EPOCHS"] = str(max(1, int(body.get("right_epochs"))))
        if body.get("sample_mode"):
            env["STUDENT_SAMPLE_MODE"] = str(body.get("sample_mode"))
        if body.get("sample_episodes"):
            env["STUDENT_SAMPLE_EPISODES"] = str(max(1, int(body.get("sample_episodes"))))
        if body.get("skip_left"):
            env["STUDENT_SKIP_LEFT"] = "1"
        if body.get("train_corridor") is not None:
            env["STUDENT_TRAIN_CORRIDOR"] = "1" if body.get("train_corridor") else "0"
        hist = _read_loss_history()
        last_round = 0
        for arr in (hist.get("left_curve") or [], hist.get("right_curve") or [], hist.get("rounds") or []):
            for it in arr:
                try:
                    last_round = max(last_round, int(it.get("round") or 0))
                except Exception:
                    pass
        try:
            round_no = int(body.get("round") or 0)
        except Exception:
            round_no = 0
        if round_no <= 0:
            cur_r = int((_read_status() or {}).get("round") or 0)
            round_no = max(last_round + 1, cur_r)
        elif last_round > 0 and round_no <= last_round:
            round_no = last_round + 1
        cmd = [py, "-u", script, "--root", REPO, "--data", DATA_DIR,
               "--model-root", model_root, "--status", STATUS_JSON,
               "--job-id", job_id, "--max-samples", str(int(body.get("max_samples") or 400)),
               "--round", str(round_no)]
        try:
            pr = subprocess.Popen(cmd, cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT,
                                  start_new_session=True)
        except Exception as e:
            return {"ok": False, "err": "启动训练子进程失败: %s: %s" % (type(e).__name__, e)}
        st = {
            "ok": True, "state": "running", "job_id": job_id, "pid": pr.pid,
            "stage": "starting", "msg": "已启动: 左 SmolVLA / 右 INTACT 分别学习",
            "round": round_no, "last_round": max(last_round, round_no),
            "model_root": model_root, "python": py,
            "started_at": time.time(), "updated_at": time.time(),
            "log": LOG_FILE,
            "left_curve": list(hist.get("left_curve") or []),
            "right_curve": list(hist.get("right_curve") or []),
        }
        _write_status(st)
        out = dict(st)
        out["counts"] = c
        return out

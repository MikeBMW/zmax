#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Z-MAX 旁路调试 · 实时视频流（压缩版）
──────────────────────────────────────────────────────────────
老倪需求 (2026-09-26):
  「把实时视频流发过来；旁路调试时模型跑在 4060，笔记本内置相机走笔记本驱动，
    手臂相机从 Orin 过来；要提高实时性，视频流要压缩。」

架构:
  ① 手臂相机 (Orin → 4060): 读 ss_remote_tap 落盘的 cam_rs.png (由 ROS raw 话题解码)
     → JPEG 压缩 (默认 q70) → 体积 420KB → ~29KB (14.5x) → MJPEG 推流
  ② 笔记本内置相机 (本机驱动): /dev/videoN → JPEG → MJPEG 推流
  ③ 两路合并到一张页面 (并排)，供手机/PC 直接看

为什么这样压:
  · 原始 ROS Image 640x480x3 = 921KB/帧；tap 写 PNG = 420KB/帧 @10Hz = 4.2MB/s
  · JPEG q70 = 29KB/帧 → 同样 10Hz 只要 0.29MB/s (~10-15x 降)
  · MJPEG 天然免解码缓冲 → 低延迟；服务端只推"最新帧"，旧帧丢弃 (不积压)

接口:
  /                 两路并排看板 (自动刷新)
  /arm.mjpg         手臂相机 MJPEG (来自 Orin)
  /local.mjpg       笔记本内置相机 MJPEG
  /snapshot/arm.jpg 单帧 JPEG (给飞书/证据用)
  /snapshot/local.jpg
  /stats            JSON: fps / 每帧字节 / 压缩比 / 帧龄 (证据口径)

用法:
  gui-venv311/bin/python tools/cam_live_stream.py --port 8791 --quality 70
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import math
import os

# ── AOI 工控机地址可覆写 (2026-10-21) ─────────────────────────────────────────
#   本机不在产线网(没插产线网卡)时, 192.168.23.23 不可达 -> 用 ECS 隧道把
#   本机 127.0.0.1:10082/10083 转发到 Orin 再转工控机, 由启动器 export
#   ZMAX_AOI_HOST=127.0.0.1。不设 = 原行为 192.168.23.23 (零变化)。
_AOI_HOST = os.environ.get("ZMAX_AOI_HOST", "192.168.23.23")
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse

# 🔐 真动授权的**单一唯一依据**(文件 ctl_auth.py): 原来授权只活在本进程内存里 ⇒ ①GUI/脚本/自动流程
#   直接写 l2_cmd.fifo 完全绕过它 ②执行器下发前也不校验 ⇒ 撤销前排队的动作照样下发。
#   老倪 2026-09-29: 「我都取消授权了，手臂怎么还在动；点1 技能也要服从手动控制台的授权」
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import ctl_auth as CA
except Exception as _e:                                                 # noqa: BLE001
    CA = None
    print("!! ctl_auth 导入失败: %s ⇒ 真动授权将无法工作(运动侧一律拒发)" % _e, flush=True)
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

# ── 场景叠加（老倪 2026-09-27：把仿真场景边界框嵌进真实视频流）────────
# 独立渲染线程 + 独立帧槽: 只在开启时才付出「解码→画→重编码」开销,
# 原 arm/local 的"JPEG 直转"最快路径一字未改。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import scene_overlay as _SO
except Exception:                    # 叠加是可选能力，导入失败不拖累推流
    _SO = None
_OVERLAY_FPS = 12.0

# ── 全局：各路相机的最新 JPEG 帧 ───────────────────────────────
# 🎥 2026-09-27 老倪: 三路相机并存 —— arm(机器人臂上 D405, 走 Orin 网络) /
#   local(笔记本内置 /dev/video2) / local2(MAXHUB 电视顶摄 /dev/video0 或网络流)
#   叠加帧统一命名 ov_<源名>; 新源只需往 _FRAMES 注册 + 起一个 worker。
_LOCK = threading.Lock()
# 🔴 2026-09-28 老倪: 「帧龄标的是你这端合成帧的年龄, 源卡死了它照样显示 0.01s, 这是骗人」
#   所以帧槽除本端时间外, 还要留**源端新鲜度**的取证位:
#     _hdr_age_s    源端自报的帧龄 (响应头 X-Frame-Age-S; 没有就是 None)
#     _sig/_stall_since  帧字节签名 + 连续返回同一张图的起点 ⇒ 源卡死 ⇒ 「源已静止 Ns」
_FRAME_TPL = {"jpg": None, "ts": 0.0, "seq": 0, "src_ts": 0.0, "raw_kb": 0.0,
              "_sig": None, "_stall_since": 0.0, "_hdr_age_s": None}
_SRC_STALL_S = 2.0          # 源连续这么多秒返回同一张图 ⇒ 判「源已静止」(不再是实时)
_DEPTH_DEAD_S = 10.0        # 深度源文件龄 >10s ⇒ 判「深度源已断」(与位姿文件同一口径)
_FRAMES = {k: dict(_FRAME_TPL) for k in
           ("arm", "local", "local2", "depth", "aoi_gold", "aoi_surface",
            "ov_arm", "ov_local", "ov_local2")}
_OV_INFO = {}                        # 每路最近一次的叠加统计（画了多少框/跳过原因）
_CAM_LABEL = {}                      # 🎥 源名 → 真实相机名 (页面/画布直显"这是哪个摄像头")
_STOP = threading.Event()
# 🔭 臂源当前地址/切换次数 (2026-10-22: 本机无 192.168.23.0/24 路由 ⇒ 自动切到 ssh 转发口 18792)
_ARM_SRC = {"url": "", "n_switch": 0, "last_err": ""}


def _put(name: str, jpg: bytes, src_ts: float, raw_kb: float,
         src_age_s: float | None = None) -> None:
    """登记一路最新帧 (可带**源端自报**的帧龄 `src_age_s`, 如工控机响应头 X-Frame-Age-S)。

    🔴 帧龄口径 (2026-09-28 老倪: 「源卡死了帧龄还显示 0.01s, 这是骗人」):
      · `src_age_s` 有值 = 源端自己说的"这一帧有多旧" ⇒ 页面优先用它 (最可信)。
      · 同时按**帧字节签名**判源是否卡死: 源连续返回同一张图 ⇒ 记住起点, /stats 据此
        如实报「源已静止 Ns」。没有这个位, 源一卡死本端时间照样归零 = 假新鲜值。
    """
    now = time.time()
    with _LOCK:
        f = _FRAMES.setdefault(name, dict(_FRAME_TPL))   # 新源自动注册
        f["jpg"] = jpg
        f["ts"] = now
        f["seq"] += 1
        f["src_ts"] = src_ts or now
        f["raw_kb"] = raw_kb
        if jpg:
            sig = (len(jpg), hashlib.md5(jpg).digest())
            if sig != f.get("_sig"):
                f["_sig"] = sig
                f["_stall_since"] = now                 # 图变了 ⇒ 源在推进, 静止计时归零
            elif not f.get("_stall_since"):
                f["_stall_since"] = now
        else:
            f["_sig"] = None
            f["_stall_since"] = now
        if src_age_s is not None:
            f["_hdr_age_s"] = float(src_age_s)
        else:
            # 没有源端自报 ⇒ 清掉上一帧的旧值(否则会让这一帧"继承"上一个源的年龄 = 新的假口径)
            f["_hdr_age_s"] = None


def _hdr_age(headers) -> float | None:
    """从 HTTP 响应头取**源端自报的帧龄(秒)**; 源没给这类头就返回 None。

    实测(2026-09-28): 工控机 10082 `GET /picture?kind=crop` 返回
      `X-Frame-Source: memory` + `X-Frame-Age-S: 418.018`
    —— 那格画面实际取的是它内存里 418s 前那张图。原先页面只报本端"取回来的那一刻",
    显示成 0.87s, 完全是假的新鲜值。这里把源端口径原样带上来。

    ⚠️ 只认 X-Frame-Age-S / X-Frame-Age 这种**明确是帧龄**的头; 不碰标准 `Age`
    (那是代理缓存年龄, 语义不同, 拿来当帧龄又会造一个新的假口径)。
    """
    for k in ("X-Frame-Age-S", "X-Frame-Age"):
        try:
            v = headers.get(k)
        except Exception:                                                        # noqa: BLE001
            return None
        if v is None:
            continue
        try:
            return max(0.0, float(str(v).split(",")[0].strip()))
        except (TypeError, ValueError):
            continue
    return None


def _get(name: str):
    with _LOCK:
        f = _FRAMES.get(name)
        if f is None:
            return None, 0, 0.0, 0.0, 0.0
        return f["jpg"], f["seq"], f["ts"], f["src_ts"], f["raw_kb"]


# ── 动作同步：读 L2 执行器日志的最近一条运动（与相机同一时钟）──────────
_L2_LOG = os.path.expanduser("~/zmax/zmax_data/l2_daemon.log")
_DIRMAP = {"lift": "抬升(+Z)", "lower": "下降(-Z)", "left": "向左(+Y)",
           "right": "向右(-Y)", "forward": "前进(+X)", "backward": "后退(-X)"}


def _motion_state():
    """最近一次运动下发（含方向/目标/时刻），供看板与画面同步显示。"""
    out = {"ok": False, "skill": "", "dir": "", "pos": "", "delta": "",
           "age_s": -1.0, "line": ""}
    try:
        # 只读末尾 64KB，避免大日志全读
        sz = os.path.getsize(_L2_LOG)
        with open(_L2_LOG, "rb") as f:
            f.seek(max(0, sz - 65536))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return out
    now = time.time()
    for ln in reversed(tail):
        if "目标 L2." not in ln:
            continue
        out["line"] = ln.strip()
        # 形如: [18:10:04] 目标 L2.lift: pos=(...) · Δ=(...)mm ↑上升(+Z) · 位姿来源 direct
        try:
            tstr = ln.split("]")[0].strip("[ ")
            hh, mm, ss = [int(x) for x in tstr.split(":")]
            lt = time.localtime(now)
            when = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, ss, 0, 0, -1))
            out["age_s"] = round(max(0.0, now - when), 1)
        except Exception:
            pass
        try:
            out["skill"] = ln.split("目标 ")[1].split(":")[0].strip()
        except Exception:
            pass
        try:
            out["pos"] = ln.split("pos=")[1].split("·")[0].strip()
        except Exception:
            pass
        try:
            out["delta"] = ln.split("Δ=")[1].split("mm")[0].strip()
        except Exception:
            pass
        for k, v in _DIRMAP.items():
            if f"L2.{k}" in ln:
                out["dir"] = v
                break
        out["ok"] = True
        break
    return out


# ── ① 手臂相机：读 tap 落盘帧（Orin 那一路）────────────────────
def arm_worker(src_path: str, quality: int, fps_cap: float) -> None:
    """监视 tap 写的 cam_rs.png（mtime 变化即新帧），压成 JPEG。"""
    params = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
    last_mtime = 0.0
    misses = 0
    while not _STOP.is_set():
        t0 = time.time()
        try:
            st = os.stat(src_path)
        except OSError:
            misses += 1
            if misses % 50 == 1:
                print(f"[arm] 等帧中… {src_path} 不存在", flush=True)
            _STOP.wait(0.2)
            continue
        if st.st_mtime <= last_mtime:
            _STOP.wait(0.005)
            continue
        # 原子写保护：文件可能在写中；反复读直到大小稳定
        size_a = st.st_size
        _STOP.wait(0.004)
        try:
            size_b = os.stat(src_path).st_size
        except OSError:
            continue
        if size_a != size_b:
            continue
        img = cv2.imread(src_path, cv2.IMREAD_COLOR)
        if img is None:
            _STOP.wait(0.02)
            continue
        last_mtime = st.st_mtime
        ok, buf = cv2.imencode(".jpg", img, params)
        if not ok:
            continue
        _put("arm", buf.tobytes(), st.st_mtime, st.st_size / 1024.0)
        dt = time.time() - t0
        if fps_cap > 0 and dt < 1.0 / fps_cap:
            _STOP.wait(1.0 / fps_cap - dt)


# ── ①b 手臂相机（全速模式）：读容器落共享内存的原始帧 ──────────
# 背景: ss_remote_tap.py 是「raw 订阅, 1Hz 解码」→ 手臂流被节流到 ~0.5fps。
# 本模式改读 ros_arm_tap_raw.py（容器内，按相机原生 1.92Hz 落 /dev/shm），
# 本机 cv2 负责 JPEG 编码 → 帧龄从 ~1.8s 降到接近相机自身周期。
def arm_raw_worker(raw_path: str, meta_path: str, quality: int,
                   fps_cap: float) -> None:
    params = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
    last_seq = -1
    misses = 0
    while not _STOP.is_set():
        t0 = time.time()
        try:
            with open(meta_path, "r") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            misses += 1
            if misses % 30 == 1:
                print(f"[arm-raw] 等 {meta_path} …（容器 ros_arm_tap_raw.py 是否在跑？）",
                      flush=True)
            _STOP.wait(0.1)
            continue
        seq = int(meta.get("seq", 0))
        if seq == last_seq:
            _STOP.wait(0.004)
            continue
        w, h, nc = int(meta["w"]), int(meta["h"]), int(meta.get("nmask", 3))
        try:
            with open(raw_path, "rb") as f:
                buf = f.read(w * h * nc)
        except OSError:
            _STOP.wait(0.02)
            continue
        if len(buf) < w * h * nc:
            _STOP.wait(0.01)
            continue
        arr = np.frombuffer(buf, np.uint8).reshape(h, w, nc)
        img = arr if nc == 3 else cv2.cvtColor(arr[:, :, 0], cv2.COLOR_GRAY2BGR)
        ok, out = cv2.imencode(".jpg", img, params)
        if not ok:
            continue
        last_seq = seq
        _put("arm", out.tobytes(), float(meta.get("ts") or time.time()),
             float(meta.get("bytes", 0)) / 1024.0)
        dt = time.time() - t0
        if fps_cap > 0 and dt < 1.0 / fps_cap:
            _STOP.wait(1.0 / fps_cap - dt)


# ── ①b 手臂相机：从 Orin 高速 JPEG 通道取帧（D405 直驱 30fps，旁路 DDS）──
def arm_http_worker(url: str, fps_cap: float) -> None:
    """Orin 侧已压好 JPEG(640x480 q72, ~32KB)，这里原样转发不再重压 → 最快

    🔴 2026-10-22 老倪「机器人的相机看不到」根因: 本机只有 WiFi 10.163.146.78/23,
       **没有 192.168.23.0/24 路由** ⇒ 直连 `http://192.168.23.66:8792/frame.jpg` 必 No route to host,
       而 Orin 那侧相机是活的 (18792 转发口自报 age 0.1s, 累计 133 万帧)。
       ⇒ 这里做**候选源自动切换** (可在 --arm-http 里用逗号写多个, 环境变量 ZMAX_ARM_HTTP_FALLBACK 再补):
         直连失败 5 次就换下一个, 换到能出的那个后停在那儿; 只打一条切换日志, 不刷屏。
       状态里带 cur_url (arm 那一路), 一眼能看出这帧是从哪条路来的。
    """
    import urllib.request
    cands = [u.strip() for u in str(url or "").split(",") if u.strip()]
    for _c in str(os.environ.get("ZMAX_ARM_HTTP_FALLBACK")
                  or "http://127.0.0.1:18792/frame.jpg,"
                     "http://192.168.23.66:8792/frame.jpg,"
                     "http://192.168.23.66:8794/frame.jpg").split(","):
        if _c.strip() and _c.strip() not in cands:
            cands.append(_c.strip())
    if not cands:
        print("[arm-http] 没有任何候选源 (-arm-http 为空)", flush=True)
        return
    ci, fails, misses, last_len = 0, 0, 0, 0
    _ARM_SRC.update({"url": cands[0], "n_switch": 0, "last_err": ""})
    while not _STOP.is_set():
        _u = cands[ci % len(cands)]
        t0 = time.time()
        _src_age = None
        try:
            with urllib.request.urlopen(_u, timeout=2.0) as r:
                _src_age = _hdr_age(r.headers)          # 源端自报帧龄(有就给, 没有=None)
                data = r.read()
        except Exception as e:
            misses += 1
            fails += 1
            _ARM_SRC["last_err"] = str(e)[:80]
            if misses % 20 == 1:
                print(f"[arm-http] 取 {_u} 失败: {str(e)[:60]}", flush=True)
            if fails >= 5 and len(cands) > 1:                       # 换下一条候选路
                ci, fails = ci + 1, 0
                _ARM_SRC.update({"url": cands[ci % len(cands)],
                                 "n_switch": int(_ARM_SRC.get("n_switch") or 0) + 1})
                print(f"[arm-http] ⟳ 切换源 → {cands[ci % len(cands)]} "
                      f"(原 {_u} 连不通)", flush=True)
            _STOP.wait(0.15)
            continue
        if not data or len(data) < 500:
            _STOP.wait(0.05)
            continue
        misses = 0
        last_len = len(data)
        _put("arm", data, time.time(), last_len / 1024.0, src_age_s=_src_age)
        dt = time.time() - t0
        if fps_cap > 0 and dt < 1.0 / fps_cap:
            _STOP.wait(1.0 / fps_cap - dt)


# ── 🎛 笔记本这一路「内置 ↔ USB」换源 (2026-10-07 老倪: 「笔记本摄像头要有切换功能,
#     用户能选择内置摄像头, 或者是USB摄像头」) ─────────────────────────────────────────
#   口径: 换源只改**这一格 (frame_name="local") 采的是哪台设备**, 不改通道名 —— 页面/叠加/VL 安全层
#   都还是读 "local" 这一路, 所以换完自动全线跟随(不用改调用方)。
#   · 设备号**每次实时按卡名重扫**(c插拔/换口/重启后 /dev/videoN 会变, 记死号本机已踩过串线/近黑的坑)
#   · 选择**落盘**(~/zmax/zmax_data/cam_local_src.json) ⇒ 重启/换页仍是用户选的那台
#   · ⚠️ 安全层耦合: tools/vl_safety_fast.py 的 CAMS/REQUIRED_CAMS 把 "local" 当「笔记本相机(全局视角)」
#     ⇒ 换源会一起改变安全层看到的全局画面; 页面上如实标注, 不藏着。
_SRC_FILE = os.path.expanduser("~/zmax/zmax_data/cam_local_src.json")
_SRC_LOCK = threading.Lock()
_USBCFG = {"name": "USB2.0 Camera,RealSense", "dev": -1}   # USB 相机: 卡名匹配串(逗号=任一命中) + 可选预先固定号(-1=自动)
_LOCAL_SRC = {"kind": "builtin", "dev": -1, "builtin_dev": -1, "gen": 0}


def _v4l_scan() -> list:
    """列出所有 /dev/videoN: [{dev, name, fmt}] —— fmt 空 = 该节点不出图(纯 metadata), 换源时跳过。"""
    import glob as _g
    out = []
    paths = []
    for p in _g.glob("/sys/class/video4linux/video*"):
        m = re.search(r"(\d+)$", p)
        if m:
            paths.append((int(m.group(1)), p))
    for idx, p in sorted(paths):
        try:
            with open(os.path.join(p, "name"), encoding="utf-8") as f:
                nm = f.read().strip()
        except OSError:
            continue
        try:
            r = subprocess.run(["v4l2-ctl", "-d", "/dev/video%d" % idx, "--list-formats"],
                               capture_output=True, text=True, timeout=6)
            fmt = re.findall(r"'([A-Z0-9 ]{3,8})'", r.stdout or "")
        except Exception:                                                     # noqa: BLE001
            fmt = []
        out.append({"dev": idx, "name": nm, "fmt": fmt})
    return out


def _src_find(needle: str, exclude: int = -1) -> int:
    """按卡名找**真能出图**的节点: 优先 MJPG(JPEG) 路, 其次任何有像素格式的路; 找不到 = -1。

    needle 可用**逗号分隔多个关键字**(任一命中即算)。实测 2026-10-14: 外接 Intel RealSense D435 的卡名是
    "Intel(R) RealSense(TM) Depth Camera"; 它同时暴露多个节点, 其中只有彩色那一路是 YUYV
    (IR/深度那路是 GREY/UYVY/Y12I, metadata 节点列不出任何格式) ⇒ 靠"必须有 MJPG/JPEG/YUYV"这一条
    正好落在彩色那一路, 不会挑到 IR/深度节点。
    """
    keys = [k.strip().lower() for k in str(needle).split(",") if k.strip()]
    color_fb, any_fb = -1, -1
    for d in _v4l_scan():
        nm = (d["name"] or "").lower()
        if d["dev"] == exclude or not any(k in nm for k in keys):
            continue
        # 🔴 2026-10-20 现场事故: 这一路把 D435 抢走 ⇒ AR 服务 pyrealsense 直接
        #   `xioctl(VIDIOC_S_FMT) failed, errno=16 Device or resource busy` (dmesg 满屏 uvcvideo -71),
        #   页面表现就是"USB RealSense 不好使了"。RealSense 永远留给 AR 服务/手臂, 这里一律跳过。
        if "realsense" in nm:
            continue
        if any(f in ("MJPG", "JPEG") for f in d["fmt"]):
            return d["dev"]
        if color_fb < 0 and any(f in ("YUYV", "RGB3", "BGR3") for f in d["fmt"]):
            color_fb = d["dev"]                                  # 彩色但无 MJPG(RealSense 就是这种)
        if any_fb < 0 and d["fmt"]:
            any_fb = d["dev"]                                    # 保障(别拿它顶掉彩色节点)
    return color_fb if color_fb >= 0 else any_fb


def _src_kinds() -> list:
    """当前可选源 (实时扫硬件; dev<0 = 此刻不在位, 页面按钮照样显示但点了会如实说不在位)。"""
    opts = []
    # 🎥 2026-10-22: 「关」= 彻底放开摄像头。笔记本内置相机只有一个使用者: 常驻预览占着时,
    #   微信/腾讯会议的视频通话开不起来(REQBUFS EBUSY / open 失败) ⇒ 必须给一个显式关闭档。
    opts.append({"kind": "off", "dev": -1, "present": True,
                 "name": "关闭(把摄像头让给微信/视频通话)"})
    bd = int(_LOCAL_SRC.get("builtin_dev", -1))
    opts.append({"kind": "builtin", "dev": bd, "present": bd >= 0,
                 "name": (_v4l_name(bd) if bd >= 0 else "") or "内置相机"})
    ud = _src_find(_USBCFG["name"], exclude=bd)
    opts.append({"kind": "usb", "dev": ud, "present": ud >= 0,
                 "name": (_v4l_name(ud) if ud >= 0 else "") or "USB 摄像头"})
    return opts


def _src_dev(kind: str) -> int:
    if kind == "off":
        return -1
    if kind == "usb":
        preset = int(_USBCFG.get("dev", -1))
        if preset >= 0:                       # 命令行预先固定了号就以它为准(不在了如实报 -1)
            return preset if os.path.exists("/dev/video%d" % preset) else -1
        return _src_find(_USBCFG["name"], exclude=int(_LOCAL_SRC.get("builtin_dev", -1)))
    return int(_LOCAL_SRC.get("builtin_dev", -1))


def _src_label(kind: str, dev: int) -> str:
    if kind == "off":
        return "🚫 本机相机已关闭(让给微信/视频通话)"
    nm = _v4l_name(dev) if dev >= 0 else ""
    return "%s %s" % ("🔌 USB" if kind == "usb" else "💻 内置",
                      nm or ("/dev/video%d" % dev if dev >= 0 else "未接"))


def _src_load() -> str:
    try:
        with open(_SRC_FILE, encoding="utf-8") as f:
            k = (json.load(f) or {}).get("kind")
        return k if k in ("builtin", "usb", "off") else "builtin"
    except Exception:                                                          # noqa: BLE001
        return "builtin"


def _src_save(kind: str) -> None:
    try:
        os.makedirs(os.path.dirname(_SRC_FILE), exist_ok=True)
        with open(_SRC_FILE, "w", encoding="utf-8") as f:
            json.dump({"kind": kind, "ts": time.time()}, f, ensure_ascii=False)
    except Exception:                                                          # noqa: BLE001
        pass


def _src_apply(kind: str, persist: bool = True, why: str = "页面") -> dict:
    """切到 kind: 重解析设备号 + 抬 gen 让采集线程释放重开 + 更新页面标签 + 落盘。"""
    dev = _src_dev(kind)
    if dev < 0 and kind != "off":
        return {"ok": False, "code": 409, "kind": _LOCAL_SRC["kind"],
                "msg": "⛔ %s摄像头此刻不在位(按卡名 %r 没扫到能出图的节点), 仍用当前这一路"
                       % ("USB " if kind == "usb" else "内置", _USBCFG["name"]
                          if kind == "usb" else "cam_dev_resolve 解析结果")}
    with _SRC_LOCK:
        _LOCAL_SRC["kind"] = kind
        _LOCAL_SRC["dev"] = int(dev)
        _LOCAL_SRC["gen"] += 1
        _CAM_LABEL["local"] = _src_label(kind, int(dev))
        _gen = _LOCAL_SRC["gen"]
    if persist:
        _src_save(kind)
    return {"ok": True, "code": 200, "kind": kind, "dev": int(dev), "gen": _gen,
            "name": _v4l_name(int(dev)), "label": _CAM_LABEL["local"], "by": why,
            "msg": "✅ 笔记本这一路已切到 %s (记住选择, 重启后仍是它)"
                   % {"usb": "USB 摄像头", "off": "关闭(摄像头让给微信/视频通话)",
                      "builtin": "内置摄像头"}.get(kind, "内置摄像头")}


def _src_status() -> dict:
    with _SRC_LOCK:
        kind, dev = _LOCAL_SRC["kind"], int(_LOCAL_SRC["dev"])
    return {"ok": True, "ch": "local", "kind": kind, "dev": dev,
            "name": _v4l_name(dev) if dev >= 0 else "",
            "label": _CAM_LABEL.get("local", ""), "options": _src_kinds(),
            "file": _SRC_FILE,
            "note": "这一路同时是 VL 安全层「全局视角」的输入 ⇒ 换源会一起改变安全层看到的全局画面"}


def _src_cur() -> tuple:
    with _SRC_LOCK:
        return int(_LOCAL_SRC["gen"]), int(_LOCAL_SRC["dev"])


def _src_wait_change(prev_gen: int, timeout: float) -> bool:
    t0 = time.time()
    while not _STOP.is_set() and time.time() - t0 < timeout:
        if _LOCAL_SRC["gen"] != prev_gen:
            return True
        _STOP.wait(0.1)
    return False


# ── ② 本机 V4L2 相机：驱动直读 (笔记本内置 / USB / MAXHUB 电视顶摄 都是走这里) ────
# 🔴 2026-10-22 老倪: 「笔记本的摄像头，无法打开了，修好」—— 真因是**我们自己独占**了 /dev/video0:
#   tools/cam_live_stream.py(8791 工位总览本机那格) 从开机起一直握着设备, 微信视频通话
#   也去开同一个节点, REQBUFS 直接 EBUSY(实测 微信 pid 有 /dev/video0 的 fd, 但取不到帧)
#   ⇒ 用户看到「摄像头无法打开/黑的」。相机硬件没坏: 我们把设备让出来后
#   /dev/video0 立刻 640x480 mean=134.9 std=34.1 正常出图。
#   ⇒ 规矩: 本机相机是**共享资源**, 常驻预览必须让位给视频通话类应用(微信/腾讯会议)。
_DEV_YIELD_POLL = 1.0        # 每 1s 看一次「有没有别人在用这台相机」(单次全 /proc 扫描 ~21ms ⇒ 约 2% 单核)


def _dev_other_holders(dev: int, me: int | None = None) -> list:
    """除本进程外, 还有谁打开着 /dev/videoN(同用户可见; 微信与我们同是 ubuntu)。

    只读 /proc, 不碰设备本身 —— 用视频类节点做归属判定时, 「谁握着 fd」比「能不能 open」可靠:
    UVC 允许多进程 open, 真正的冲突发生在 REQBUFS/streaming 阶段, 所以对方 open 成功但取不到帧。
    性能: 先按 uid 过滤(内核线程/root 进程没有相机 fd), 把 600 个 pid 的扫描降到 ~2ms。
    """
    hit = []
    me = me or os.getpid()
    # 🪟 Windows 没有 os.getuid / /proc ⇒ 这套「谁占着相机」的探测直接判空(不抛异常, 别把采集线程打死)
    if not hasattr(os, "getuid"):
        return hit
    uid = os.getuid()
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return hit
    target = "/dev/video%d" % dev
    for ps in pids:
        pid = int(ps)
        if pid == me:
            continue
        try:
            if os.stat("/proc/%d" % pid).st_uid != uid:
                continue
        except OSError:
            continue
        try:
            fds = os.listdir("/proc/%d/fd" % pid)
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink("/proc/%d/fd/%s" % (pid, fd)) != target:
                    continue
            except OSError:
                continue
            try:
                nm = open("/proc/%d/comm" % pid, "r").read().strip()
            except OSError:
                nm = "?"
            hit.append("%d:%s" % (pid, nm))
            break
    return hit


def local_worker(dev_index: int, quality: int, width: int, height: int,
                 fps_cap: float, frame_name: str = "local",
                 switchable: bool = False) -> None:
    """switchable=True (= 笔记本这一路) 时支持**运行时换源**:
    控制端 _src_apply() 抬 gen ⇒ 本线程 break 出读循环、release 旧设备、按新号重开。
    先 release 再 open ⇒ 不会出现"两台一起占着/设备忙"。无法打开时线程**不退出**, 每 3s 重试
    (USB 可能刚插上), 这样用户点一次 [USB] 只要设备到位就一定能切过去。

    🎥 让位机制(2026-10-22): 检测到**别的进程**打开着同一个 /dev/videoN(微信视频通话等) 时,
    立刻 release 并挂起取帧, 对方松手后自动接回 —— 常驻预览不能把笔记本相机长期霸住,
    否则用户那边的视频通话表现为「摄像头无法打开/全黑」。
    """
    if switchable:
        gen, dev = _src_cur()          # dev<0 = 「关闭」档(把摄像头让给微信) 或设备不在位
    else:
        gen, dev = 0, dev_index
    params = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
    fails = 0
    yielded = False
    last_chk = 0.0
    me = os.getpid()
    while not _STOP.is_set():
        if switchable and dev < 0:
            # 🚫 「关闭」档: 一个字节都不碰设备, 只等页面把源切回来(不刷日志)
            if _src_wait_change(gen, 2.0):
                gen, dev = _src_cur()
            continue
        if yielded:
            # 等对方用完再开; 只在状态变化时打一行日志(不刷屏)
            others = _dev_other_holders(dev, me)
            if others:
                _STOP.wait(_DEV_YIELD_POLL)
                continue
            print(f"[{frame_name}] 让位结束 → 重新接管 /dev/video{dev}", flush=True)
            yielded = False
        cap = cv2.VideoCapture(dev)
        if not cap.isOpened():
            cap.release()
            print(f"[{frame_name}] /dev/video{dev} 无法打开（{_v4l_name(dev) or '无名'}）",
                  flush=True)
            if switchable:
                if _src_wait_change(gen, 3.0):
                    gen, dev = _src_cur()
            else:
                # 🎥 以前这里 return ⇒ 线程永久退出(别人占着就再也不回来); 改成重试
                if _STOP.wait(3.0):
                    break
            continue
        # 低延迟三件套：MJPG 采集 + 缓冲=1 + 固定分辨率
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if width:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        if height:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        print(f"[{frame_name}] 出图: /dev/video{dev} = {_v4l_name(dev) or '(无名)'}", flush=True)
        last_chk = 0.0
        while not _STOP.is_set():
            if switchable and _LOCAL_SRC["gen"] != gen:
                break                                          # 🔁 换源信号: 出去重开
            now = time.time()
            if now - last_chk >= _DEV_YIELD_POLL:
                last_chk = now
                others = _dev_other_holders(dev, me)
                if others:
                    print(f"[{frame_name}] 🎥 让位: 别的进程要用 /dev/video{dev} "
                          f"({','.join(others)}) ⇒ 释放设备, 用完自动接回", flush=True)
                    yielded = True
                    break
            t0 = time.time()
            ok, frame = cap.read()
            if not ok or frame is None:
                fails += 1
                if fails % 30 == 1:
                    print(f"[{frame_name}] 读帧失败 x{fails}", flush=True)
                _STOP.wait(0.05)
                continue
            ok, buf = cv2.imencode(".jpg", frame, params)
            if ok:
                _put(frame_name, buf.tobytes(), time.time(),
                     float(frame.nbytes) / 1024.0)
            dt = time.time() - t0
            if fps_cap > 0 and dt < 1.0 / fps_cap:
                _STOP.wait(1.0 / fps_cap - dt)
        cap.release()
        if _STOP.is_set():
            break
        if switchable:
            gen, dev = _src_cur()
            print(f"[local] 换源 → /dev/video{dev} = {_v4l_name(dev) or '(无名)'}", flush=True)


# ── ②b 网络相机：MAXHUB 等可联网相机 (HTTP-JPEG/MJPEG 直转 · RTSP 解码重压) ──
def url_cam_worker(url: str, fps_cap: float, frame_name: str = "local2",
                   quality: int = 70) -> None:
    """把一路网络相机接成 frame_name (默认 local2)。
    · http(s)://…jpg|mjpg  → 原样转发(不重压, 最快, 和手臂高速通道同款)
    · rtsp:// / rtmp://    → OpenCV 解码 → 重压 JPEG (相机若走 RTSP 用这条)
    """
    import urllib.request
    params = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
    misses = 0
    if url.lower().startswith(("rtsp://", "rtmp://")):
        cap = cv2.VideoCapture(url)
        if not cap.isOpened():
            print(f"[{frame_name}] 无法打开网络流 {url}", flush=True)
            return
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        while not _STOP.is_set():
            t0 = time.time()
            ok, frame = cap.read()
            if not ok or frame is None:
                misses += 1
                if misses % 30 == 1:
                    print(f"[{frame_name}] 读流失败 x{misses} ({url[:60]})", flush=True)
                _STOP.wait(0.2)
                continue
            misses = 0
            ok, buf = cv2.imencode(".jpg", frame, params)
            if ok:
                _put(frame_name, buf.tobytes(), time.time(),
                     float(frame.nbytes) / 1024.0)
            dt = time.time() - t0
            if fps_cap > 0 and dt < 1.0 / fps_cap:
                _STOP.wait(1.0 / fps_cap - dt)
        cap.release()
        return
    while not _STOP.is_set():
        t0 = time.time()
        _src_age = None
        try:
            with urllib.request.urlopen(url, timeout=2.0) as r:
                _src_age = _hdr_age(r.headers)          # 源端自报帧龄(有就给, 没有=None)
                data = r.read()
        except Exception as e:
            misses += 1
            if misses % 20 == 1:
                print(f"[{frame_name}] 取 {url[:60]} 失败: {str(e)[:50]}", flush=True)
            _STOP.wait(0.2)
            continue
        if not data or len(data) < 500:
            _STOP.wait(0.05)
            continue
        misses = 0
        _put(frame_name, data, time.time(), len(data) / 1024.0, src_age_s=_src_age)
        dt = time.time() - t0
        if fps_cap > 0 and dt < 1.0 / fps_cap:
            _STOP.wait(1.0 / fps_cap - dt)


# ── ③ 场景叠加渲染线程（解码 → 画仿真/大模型/检测框 → 重编码）──────────
# ══════════════════════════════════════════════════════════════════════════════
# 🌈 深度源 + 🏭 工控机 OPT 检测源 + 🕹 手动控制后端
#   (2026-09-27 老倪: 「6 个窗口同时显示 + 留出控制区, 手动控制机器人 X Y Z 平动 / A B C 绕轴旋转」)
# ══════════════════════════════════════════════════════════════════════════════
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # 同目录工具互导 (tools/*.py)
# 🪟 2026-11-09: 原来写死 /home/ubuntu/... ⇒ Windows 上整页指向一个不存在的目录。
#   改成按本仓库根推 (源码/冻结包都成立), 仍可用 ZMAX_SCENE_DIR 覆盖。
SCENE_DIR = os.environ.get("ZMAX_SCENE_DIR") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zmax_data", "ss_live", "zmax_scene")
DEPTH_NPY = SCENE_DIR + "/depth_raw.npy"
DEPTH_META = SCENE_DIR + "/depth_meta.json"
TCP_JSON = SCENE_DIR + "/tcp_pose.json"          # 容器 ros_tcp_cache 20Hz 落盘
ROBOT_STATUS_JSON = SCENE_DIR + "/robot_status.json"   # 同上的 /robot_status 三查缓存
# 🦾 位姿真值口径 (2026-09-28 现场修):
#   `/robot/tcp_pose` 的 DDS 端点已死(机器人栈时钟重同步后不再通告) ⇒ 老的
#   tcp_pose.json 停了 15h+, 页面却照读它 ⇒ 显示的是 1 号位的旧位姿(骗人)。
#   现改读 **ROKAE SDK 直采文件**(常驻采样器容器 rokae_tcp_sampler, 5Hz, 口径 endInRef)。
#   文件龄 >10s 判失效(与 tools/l2_daemon.py 直读位姿同一门槛), 页面必须如实标「源已静止 Ns」。
ROKAE_TCP_JSON = os.path.expanduser("~/zmax/zmax_data/rokae_sdk/tcp_out/latest.json")
ROKAE_TCP_MAX_AGE_S = 10.0

# 2026-11-25: 本机 rokae_tcp_sampler 容器常年不起 ⇒ tcp_out/latest.json 根本不存在,
# 页面「实时位姿」永远空。Orin(.66) 那边珞石桥一直在跑 (39061/status, 5Hz, endInRef 同口径),
# 所以文件读不到/陈旧时回退到它: 直连优先, 本机 SSH 隧道 19061 兜底。
ORIN_TCP_URLS = (
    os.environ.get("ZMAX_ORIN_SDK_URL", ""),
    "http://192.168.23.66:39061/status",
    "http://127.0.0.1:19061/status",
)


def _euler_quat_zxy(rx: float, ry: float, rz: float):
    """endInRef 的 RPY(rad) → (qx,qy,qz,qw)，与 tools/tcp_ar_server.py 同一套换算。"""
    sr, cr = math.sin(rx * 0.5), math.cos(rx * 0.5)
    sp, cp = math.sin(ry * 0.5), math.cos(ry * 0.5)
    sy, cy = math.sin(rz * 0.5), math.cos(rz * 0.5)
    return (cy * cp * sr - sy * sp * cr,
            sy * cp * sr + cy * sp * cr,
            sy * cp * cr - cy * sp * sr,
            cy * cp * cr + sy * sp * sr)


def _orin_tcp_http():
    """从 Orin 珞石桥 HTTP 取一帧 TCP 真值，返回 (rec, err)。rec 与 latest.json 同字段。"""
    err = "no url"
    for url in ORIN_TCP_URLS:
        if not url:
            continue
        try:
            with urllib.request.urlopen(url, timeout=1.5) as r:
                j = json.loads(r.read().decode("utf-8", "replace"))
            st = (j.get("status") or j) if isinstance(j, dict) else {}
            p6 = st.get("endInRef")
            if not p6 or len(p6) < 6:
                err = "%s: 桥里没有 endInRef" % url
                continue
            ts = time.time()
            qx, qy, qz, qw = _euler_quat_zxy(float(p6[3]), float(p6[4]), float(p6[5]))
            return {
                "ts": round(ts, 4),
                "t": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)),
                "x": round(float(p6[0]), 6), "y": round(float(p6[1]), 6), "z": round(float(p6[2]), 6),
                "rx": round(float(p6[3]), 6), "ry": round(float(p6[4]), 6), "rz": round(float(p6[5]), 6),
                "qx": round(qx, 6), "qy": round(qy, 6), "qz": round(qz, 6), "qw": round(qw, 6),
                "frame": "base_link",
                "src": "orin_bridge/珞石 endInRef @ %s" % url,
                "joint": st.get("jointPos"),
            }, None
        except Exception as e:                                                   # noqa: BLE001
            err = "%s: %s" % (type(e).__name__, str(e)[:80])
    return None, err
_AOI_INFO = {}            # port → {ok, err, http, t, kb, verdict, kind, src}
_AOI_LOCK = threading.Lock()
_DEPTH_INFO = {}
_JSON_WARNED = set()


def _json_safe(o):
    """json.dumps 保障: numpy 标量/数组 → 原生类型。

    🐛 2026-09-28 现场: `/station/status`(页面**唯一**那条状态请求) 与 /ctl/status /aoi/status
       都在 json.dumps 里抛 `TypeError: Object of type ndarray is not JSON serializable`
       ⇒ HTTP 处理器整个崩掉(实测 curl 返回 **000 空回复**) ⇒ 控制台面板永远「读取中…」、
       位姿/三查/授权全部看不到(老倪:「金手指和表面检测怎么没有图像」那轮一起暴露的)。
    这里保障转换 **并且** 打一行带类型的告警(第一次遇到才打), 便于回头把源头改干净。
    """
    t = type(o).__name__
    try:
        import numpy as np
        if isinstance(o, np.ndarray):
            _warn_json_once(t, o)
            return o.tolist()
        if isinstance(o, np.generic):
            _warn_json_once(t, o)
            return o.item()
    except Exception:                                                             # noqa: BLE001
        pass
    _warn_json_once(t, o)
    return str(o)


def _warn_json_once(t, o):
    if t in _JSON_WARNED:
        return
    _JSON_WARNED.add(t)
    try:
        print("⚠️ [json] payload 里出现非原生类型 %s → 已自动转换; 源头该改成原生类型 (repr=%r)"
              % (t, str(o)[:80]), flush=True)
    except Exception:                                                             # noqa: BLE001
        pass


def _jbytes(obj) -> bytes:
    """统一出口: 任何响应体都走这里 ⇒ 不会再因为一个 numpy 值整条请求崩掉。"""
    return json.dumps(obj, ensure_ascii=False, default=_json_safe).encode("utf-8")

# 🕹 手动控制: **服务级开关** —— 不加 --ctl-motion 时本进程只演练(dry), 真动需要
#   ①启动参数 --ctl-motion ②页面勾「授权真动」, 双重闸门(防止推流服务被当成遥控器)。
# 2026-10-12 老倪「延迟太大, 你是局域网啊, 得快速反馈」: 连点节流 1.5s → 0.35s(仅防"把臂当摇杆刷",
#   真安全闸在: 包络校验 + 快层 5Hz + 到位判据 + 授权窗, 不靠这个间隔)。可用 ZMAX_CTL_MIN_GAP 覆盖。
_CTL = {"motion": False, "min_gap": float(os.environ.get("ZMAX_CTL_MIN_GAP", "0.35")), "last_real": 0.0,
        "last": {"t": 0.0, "skill": "", "dry": True, "ok": False, "msg": "", "lines": []}}
_CTL_LOG = "/tmp/zmax_ctl.log"
# 🔐 真动授权 (2026-09-27 老倪: 「页面的授权真动 / 现场安全 / 授权」)
#   设计原则: **默认未授权**(现场有人时最安全), 真动必须由人**显式两步确认**授权;
#   授权**有时限**(默认 5 分钟, 到期自动失效, 不需要记得撤); 每次授权/撤销都记 IP+时刻(审计)。
#   ⚠️ 这个闸门在**服务端**强制, 不是页面上的样子货 —— 别的程序直接 POST {"arm":1} 一样被拒(403)。
_CTL_AUTH = {"until": 0.0, "since": 0.0, "ip": "", "window": 300.0, "events": []}
# 🧭 建图窗口(2026-10-07 老倪现场): 整轮建图 = 7 点采集 + 15000 步训练 ≈ 30~40 分钟, 而真动授权窗口
#   默认只有 10 分钟 ⇒ 中途到期, 后面每一步移动都会被"真动授权未开"拦下(现场表现: 走到一半不动了)。
#   口径: **不自动授权**, 只在"已经在有效窗口内"时把窗口延长到覆盖整轮(照旧写审计)。
_GS_MAP_WINDOW_S = float(os.environ.get("ZMAX_GS_MAP_WINDOW", "2700"))


def _st_age_s(st: dict) -> float:
    """建图状态文件里的 ts 取值口径 —— 可能是 'YYYY-mm-dd HH:MM:SS' 字符串, 也可能是 float 秒。

    2026-10-07 踩到: 直接 float(ts) 遇到字符串抛 ValueError ⇒ do_POST 处理线程崩、
    连接被掐断(页面看就是"点了没反应")。这里统一成"距现在多少秒", 认不出就当很久以前。
    """
    t = st.get("ts")
    if isinstance(t, (int, float)):
        return max(0.0, time.time() - float(t))
    for _f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return max(0.0, time.time() - time.mktime(time.strptime(str(t), _f)))
        except Exception:                                                       # noqa: BLE001
            continue
    return 1e9


def _move_transport_info() -> dict:
    """当前执行腿 —— 与 L2 执行器(l2_daemon._move_leg)同一个开关: env > 文件 > 默认 ros。"""
    t, why = "ros", "默认(产线 ROS 腿)"
    p = os.path.expanduser("~/zmax/zmax_data/move_transport.json")
    e = (os.environ.get("ZMAX_MOVE_TRANSPORT") or "").strip().lower()
    if e in ("ros", "sdk"):
        t, why = e, "env ZMAX_MOVE_TRANSPORT"
    else:
        try:
            j = json.loads(open(p, encoding="utf-8").read())
            _t = str(j.get("transport") or "ros").strip().lower()
            if _t in ("ros", "sdk"):
                t, why = _t, (j.get("note") or j.get("by") or p)
        except Exception:                                                   # noqa: BLE001
            pass
    return {"transport": t, "why": why, "file": p,
            "label": "本机SDK直连" if t == "sdk" else "产线ROS(/move_line)"}


def _auth_info() -> dict:
    """真动授权状态 —— 读**单一唯一依据**(ctl_auth.py 的文件), 执行器/GUI/脚本共用同一份。"""
    if CA is None:
        return {"armed": False, "left_s": 0.0, "window_s": 0.0, "ip": "", "since": 0.0,
                "epoch": 0, "events": [], "err": "ctl_auth 不可用"}
    st = CA.info()
    try:                                        # 🛑 撤销时由 ctl_revoke_stop 写的"在途叫停"实况
        _ls = json.loads(open(os.path.expanduser("~/zmax/zmax_data/ctl_last_stop.json"), encoding="utf-8").read())
    except Exception:                                                   # noqa: BLE001
        _ls = None
    return {"armed": bool(st["armed"]), "left_s": st["left_s"], "window_s": st["window"],
            "mode": st.get("mode") or "window", "debug": bool(st.get("debug")),
            "ip": st["ip"], "since": st["since"], "epoch": st["epoch"],
            "revoked_at": st["revoked_at"], "events": st["events"][-6:], "last_stop": _ls}


def _auth_set(on: bool, ip: str = "", note: str = "", mode: str = "window") -> dict:
    """授权/撤销真动。on=True 重新计时(epoch+1); on=False 立刻失效**且 epoch+1** ⇒ 已签发未下发的
    命令(带旧 epoch)在 L2 执行器里一律作废 —— 这样"等慢层 300s 期间人点了撤销"也不会再动。"""
    t = time.time()
    if CA is None:
        return _auth_info()
    if on:
        CA.grant(ip=ip, note=note, mode=("debug" if str(mode) == "debug" else "window"))
    else:
        CA.revoke(ip=ip, note=note)
    print("[授权] %s %s ip=%s %s" % ("🔓 真动已授权" if on else "🔒 真动已撤销",
          time.strftime("%H:%M:%S", time.localtime(t)), ip, note), flush=True)
    try:
        with open(_CTL_LOG, "a", encoding="utf-8") as f:      # 审计: 与动作日志同一条时间线
            f.write(json.dumps({"t": t, "auth": bool(on), "ip": ip, "note": note},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass
    return _auth_info()

_L2_FIFO = os.path.expanduser("~/zmax/zmax_data/l2_cmd.fifo")

_SKILL_AXIS_CACHE = {"t": 0.0, "m": {}}


def _skill_axis_map():
    """技能 id -> (ros, axis)。给 Windows 直连分支用(没有 l2_daemon 时把 line_rel 技能翻译成 move_rel)。"""
    now_ = time.time()
    if _SKILL_AXIS_CACHE["m"] and now_ - _SKILL_AXIS_CACHE["t"] < 60:
        return _SKILL_AXIS_CACHE["m"]
    out = {}
    try:
        with open(os.path.join(_REPO_ROOT, "data/skills/l2_atomic/registry.json"), encoding="utf-8") as f:
            d = json.load(f)
        sk = d.get("skills") if isinstance(d, dict) else d
        for x in (sk if isinstance(sk, list) else []):
            if isinstance(x, dict) and x.get("id"):
                out[x["id"]] = (x.get("ros"), x.get("axis"))
    except Exception:
        pass
    _SKILL_AXIS_CACHE["t"] = now_
    _SKILL_AXIS_CACHE["m"] = out
    return out

# 允许的指令白名单: 技能 → (参数名, 最小, 最大)。**只认这些**, 别的技能(含点位/多阶段技能)
# 一律拒绝 —— 手动控制区是给"点动"用的, 不是通用技能下发口。
_CTL_SKILLS = {
    # ⚠️ 2026-09-30 老倪: 「增加平动 1mm 的按钮, 现在的最小分辨率 5mm 有点大」⇒ 平动/升降最小步进 5 → 1mm。
    #    只放开**下界**(细调分辨率), 上界不动(lift/left/right/forward 300mm, lower 100mm/次不变)。
    "L2.forward": ("d_mm", 1, 300), "L2.backward": ("d_mm", 1, 300),
    "L2.left": ("d_mm", 1, 300), "L2.right": ("d_mm", 1, 300),
    "L2.lift": ("d_mm", 1, 300), "L2.lower": ("d_mm", 1, 100),
    "L2.rot_a_pos": ("deg", 1, 30), "L2.rot_a_neg": ("deg", 1, 30),
    "L2.rot_b_pos": ("deg", 1, 30), "L2.rot_b_neg": ("deg", 1, 30),
    "L2.rot_c_pos": ("deg", 1, 30), "L2.rot_c_neg": ("deg", 1, 30),
    # 🔩 2026-09-30 老倪: 「手动控制台增加让 6 轴独立旋转的按钮, 分成逆时针旋转和顺时针旋转」
    #   关节 J6(末端自转轴)单独转 —— 与 A/B/C 同一套闸门(白名单+授权+限流+FIFO+执行器+安全裁决);
    #   2026-09-30 老倪「放开到 30°/90°」⇒ 单次角度上限 10 → 90。要多转就一次 30/90 或连点。
    "L2.j6_ccw": ("deg", 1, 90), "L2.j6_cw": ("deg", 1, 90),
}

# 🎯 绝对点位技能(无数字参数): 只发 {skill, speed}, 目标点位由技能定义 point_locked 锁死(执行器侧)。
# 2026-09-29 老倪: 「把这个技能放到工位总览 金手指检测窗口 整板原图 按钮旁边, 添加一个『点1』按钮,
#   点击后即返回点一」。白名单里加的是**技能 id**(不是坐标) ⇒ 点位真值仍由示教点文件 + 执行器收口,
# 页面/接口都无法改点位; 仍走同一条 授权真动 + 限流 + FIFO + 回执 的路。
# 🔁 热读白名单覆盖层 (2026-10-01): 「加一个回点按钮就得重启推流服务」这件事去掉 ——
#    白名单 = 代码常量 ∪ data/skills/l2_atomic/ctl_abs_skills.json ({"skills": {"L2.xxx": "标签"}})。
#    严格校验: 只认 L2. 开头 + 字母数字下划线点 + 值是非空字符串 ⇒ 手误也塞不进危险 id。
#    注意: 点位真值仍只在示教点库 + 执行器 point_locked 收口, 覆盖层只放行**技能 id**, 放不进坐标。
_CTL_ABS_REL = "data/skills/l2_atomic/ctl_abs_skills.json"
_CTL_ABS_CACHE = {"mtime": None, "map": {}}


def _abs_skills() -> dict:
    # 注意: _REPO_ROOT 在本文件更下方才定义 ⇒ 路径必须**调用时**再拼(模块级拼会在导入期 NameError)
    extra = os.path.join(_REPO_ROOT, _CTL_ABS_REL)
    try:
        mt = os.path.getmtime(extra)
    except OSError:
        mt = None
    if mt != _CTL_ABS_CACHE["mtime"]:
        mp = {}
        if mt is not None:
            try:
                _j = json.load(open(extra, encoding="utf-8"))
                for _k, _v in dict((_j or {}).get("skills") or {}).items():
                    if (isinstance(_k, str) and _k.startswith("L2.") and len(_k) <= 48
                            and all(ch.isalnum() or ch in "._" for ch in _k)
                            and isinstance(_v, str) and _v.strip()):
                        mp[_k] = _v.strip()
            except Exception as _e:
                print("[ctl] 热读白名单解析失败(忽略覆盖层): %s" % str(_e)[:100], flush=True)
        _CTL_ABS_CACHE.update({"mtime": mt, "map": mp})
    out = dict(_CTL_ABS_SKILLS)
    out.update(_CTL_ABS_CACHE["map"])
    return out


_CTL_ABS_SKILLS = {
    # 🆕 2026-11-11 老倪: 「实时位姿下面加一个手动输入编辑栏, 输入位姿就移动到该位姿」
    #    与点1/点2 同一套链(授权真动 → 限流 → FIFO → 执行器裁决 → 回执), 唯一区别是
    #    目标位姿由页面输入(pose=6 个数字), 不再锁在示教点库里 —— 所以额外加了量纲闸
    #    (±2000mm / ±360°) 与单次 Δ 闸(≤300mm, ≤30°), 手输错一位数不当摇杆用。
    "L2.goto_tcp_abs": "🎯 移动到输入位姿",
    "L2.goto_gold_pt1": "🎯 回到金手指点1",
    # 🎯 2026-10-08 老倪: 「记录当前点，增加 金手指点2 按钮」 —— 与 goto_gold_pt1 同规格:
    #    只送技能 id, 目标点『金手指点2』真值在示教点库 + 执行器 point_locked 收口(页面/接口都改不了点位)。
    "L2.goto_gold_pt2": "🎯 回到金手指点2",
    # 🎯 2026-09-30 老倪: 「在侧面检测, 增加一个技能 侧面点1 的按钮, 放在侧面检测窗口的下面,
    #    类似 技能 返回 金手指点1 的技能」 —— 与 goto_gold_pt1 同规格: 只送技能 id,
    #    目标点『侧面点1』的真值在示教点库 + 执行器 point_locked 收口, 页面/接口都改不了点位。
    "L2.goto_surface_pt1": "🎯 回到侧面点1",
    # 🎯 2026-10-01 老倪: 「记录现在的表面检测的位姿, 侧面点2, 并增加侧面点2的技能,
    #    在表面检测窗口下面的侧面点1旁边增加 侧面点2 按钮」 —— 与 侧面点1 同规格:
    #    只送技能 id, 目标点『侧面点2』真值在示教点库 + 执行器 point_locked 收口。
    "L2.goto_surface_pt2": "🎯 回到侧面点2",
    "L2.goto_aoi_gold": "🎯 进入金手指检测区",
    # 🔧 2026-10-20 老倪: 「你自己插入, 如果遇到阻力, 调用 里萨如力控搜索算法」
    #    技能在册(L2.lissa_search / L2.lissa_insert), 但没进手动白名单 ⇒ 页面/接口发不进去。
    #    只放 id, 力控参数(6N/工具系/XY/李萨如 6mm3Hz+4mm2Hz/±10mm 盒)全在技能定义与产线配方里, 接口改不了。
    "L2.lissa_search": "🔧 里萨如力控搜索(6N)",
    "L2.lissa_insert": "🔧 里萨如力控插入",
    # 🤏 2026-09-29 老倪: 「在手动控制台 增加 关闭夹抓 和 打开夹抓 两个技能」
    #    无页面可调参数(夹持力/行程由技能定义 registry 固定) ⇒ 只送技能 id, 仍走同一条授权+收口路
    "L2.grip_close": "🤏 关闭夹爪(夹紧)",
    "L2.grip_open": "🤏 打开夹爪(松开)",
    # 📍 2026-09-30 老倪: 「页面左下角…增加技能点: 1号位 … 一直到7号位; 有记录的点就是绿色按钮,
    #    没有记录的点就是灰色按钮」 —— 白名单按**技能 id** 放行(不是坐标), 点位真值仍在示教点库
    #    taught_points.json + 执行器 point_locked 收口; 未示教的号位会被执行器干净拒发
    #    「点位 slotN 不在点位库」; 页面灰按钮根本不下发, 这里只是给绿按钮留通道。
    "L2.slot1": "🅰️ 1号位", "L2.slot2": "🅰️ 2号位", "L2.slot3": "🅰️ 3号位", "L2.slot4": "🅰️ 4号位",
    "L2.slot5": "🅰️ 5号位", "L2.slot6": "🅰️ 6号位", "L2.slot7": "🅰️ 7号位",
}


# 📍 号位 1~7 (2026-09-30 老倪): 页面「有记录=绿 / 没记录=灰」的判据**只能在服务端算** ——
#   页面自己判会出现"以为自己能发"的假绿(点位真值在执行器侧的示教点库, 页面读不到)。
_POINT_SLOTS = {1: "slot1", 2: "slot2", 3: "slot3", 4: "slot4", 5: "slot5", 6: "slot6", 7: "slot7"}
# 📝 允许"记住此点"写入的点位名(白名单): 只号位 —— 防手误把别的点名写坏/写歪。
# 🧭 空间 1~7 (老倪 2026-10-01: 「示教点控件下面再加一个控件, 空间1~空间7, 与1号位到7号位对齐」):
#    与号位**完全独立**的一套点 —— 存 data/skills/l2_atomic/space_points.json, 互不影响;
#    没有下发技能(只做显示+记录), 绿=已记 / 灰=未记。
_SPACE_SLOTS = {1: "space1", 2: "space2", 3: "space3", 4: "space4",
                5: "space5", 6: "space6", 7: "space7"}
# 🎯 2026-10-12 老倪: 「金手指 点1 点2 安全点, 侧面点 准备点/侧面点0~3 —— 都变成 标记模式和运动模式:
#    标记模式下, 点一下就清除, 再点一下就记录」。
#    ⇒ 这几个**在用示教点**允许从页面把当前 TCP 真值记进去(覆盖是安全的: 回点技能按点名**热读**点位库,
#      记完即生效; 技能本身只锁"去哪个点", 页面改不了点名, 只能改这个点的坐标)。
_POINT_TEACH_NAMES = {"金手指点1", "金手指点2", "准备点",
                      "侧面点0", "侧面点1", "侧面点2", "侧面点3"}
_POINT_RECORD_ALLOW = (set(_POINT_SLOTS.values()) | set(_SPACE_SLOTS.values()) | _POINT_TEACH_NAMES)
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _pt_abc_deg(_q):
    """🔴 2026-10-08 老倪「鼠标放上显示 x y z a b c 位姿的记录值」:
    四元数 → a b c(度)。**唯一口径** = tools/pt_pose.py(2026-10-12 收口: 页面/记录脚本/
    配置中心/一致性体检 都用它, 免得同一条记录在不同地方算出不同的角)。读不到返回 None(不编)。"""
    try:
        sys.path.insert(0, os.path.join(_REPO_ROOT, "tools"))
        import pt_pose as _pp
        return _pp.abc_deg(_q)
    except Exception:                                                   # noqa: BLE001
        return None


def _taught_points() -> dict:
    """示教点库(与执行器 _load_points 同一口径: 演示学习轨迹点 + L2 传授点库, 同名以传授点库为准)。"""
    pts: dict = {}
    for _pf in ("data/skills/l2_muscle/光模块_抓放_演示学习_v1.json",
                "data/skills/l2_atomic/taught_points.json"):
        try:
            with open(os.path.join(_REPO_ROOT, _pf), encoding="utf-8") as _f:
                pts.update(json.load(_f).get("points", {}))
        except Exception:                                                     # noqa: BLE001
            pass
    return pts


def _space_points() -> dict:
    """🧭 空间点库(与号位库分开) —— 页面只读。"""
    try:
        with open(os.path.join(_REPO_ROOT, "data/skills/l2_atomic/space_points.json"),
                  encoding="utf-8") as _f:
            return json.load(_f).get("points", {}) or {}
    except Exception:                                                         # noqa: BLE001
        return {}


def _registry_skill_ids() -> set:
    try:
        with open(os.path.join(_REPO_ROOT, "data/skills/l2_atomic/registry.json"), encoding="utf-8") as _f:
            return {str(_s.get("id")) for _s in json.load(_f).get("skills", [])}
    except Exception:                                                         # noqa: BLE001
        return set()


# ═══════════════════════════════════════════════════════════════════════════
# 空间点智能体 · 只读接口 (2026-11-27 stage 3)
#   老倪：「所有代码，所有服务，都与空间点连接起来」「要能在页面上看见整个空间」
#   数据源只有两处：config/space_intents.json + zmax_data/space_intent/*.jsonl
# ═══════════════════════════════════════════════════════════════════════════
_HERE = os.path.dirname(os.path.abspath(__file__))
_SPACE_ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(_HERE)
_SPACE_REG = os.path.join(_SPACE_ROOT, "config", "space_intents.json")
_SPACE_LOG_DIR = os.path.join(_SPACE_ROOT, "zmax_data", "space_intent")
_SPACE_REG_CACHE = None


def _space_registry():
    """读注册表；文件变了才重读（按 mtime 缓存，10Hz 轮询不打盘）。"""
    global _SPACE_REG_CACHE
    try:
        mt = os.path.getmtime(_SPACE_REG)
    except OSError:
        return {"ok": False, "why": "space_intents.json 不存在: %s" % _SPACE_REG, "points": {}}
    c = _SPACE_REG_CACHE
    if c and c.get("_mtime") == mt:
        return c["data"]
    try:
        d = json.load(open(_SPACE_REG, encoding="utf-8"))
    except Exception as e:                                                # noqa: BLE001
        return {"ok": False, "why": "注册表解析失败: %s" % str(e)[:80], "points": {}}
    data = {"ok": True, "version": d.get("version"), "frame": d.get("frame"),
            "roles": d.get("roles") or {}, "points": d.get("points") or {}}
    _SPACE_REG_CACHE = {"_mtime": mt, "data": data}
    return data


def _space_latest_log():
    try:
        fs = [os.path.join(_SPACE_LOG_DIR, f) for f in os.listdir(_SPACE_LOG_DIR)
              if f.endswith(".jsonl")]
        return max(fs, key=os.path.getmtime) if fs else ""
    except OSError:
        return ""


def _space_recent(n=50):
    """影子日志尾部 n 条（只读最后 256KB）。"""
    p = _space_latest_log()
    if not p or not os.path.exists(p):
        return {"ok": False, "why": "还没有影子日志（守护进程未跑或未到点）", "lines": []}
    try:
        sz = os.path.getsize(p)
        off = max(0, sz - 262144)
        t = _tail(p, off, 262144)
        ls = [l for l in t.splitlines() if l.strip()][-int(n):]
        out = []
        for l in ls:
            try:
                out.append(json.loads(l))
            except Exception:                                             # noqa: BLE001
                continue
        return {"ok": True, "file": os.path.basename(p), "n": len(out), "lines": out}
    except Exception as e:                                                # noqa: BLE001
        return {"ok": False, "why": "读日志失败: %s" % str(e)[:80], "lines": []}


def _space_status():
    """注册表 + 各点触发统计（从日志尾部聚合，不要求守护进程此刻在跑）。"""
    reg = _space_registry()
    rec = _space_recent(400)
    fires, hits, last = {}, {}, {}
    for r in rec.get("lines") or []:
        h = (r.get("hit") or {}).get("name")
        if h:
            hits[h] = hits.get(h, 0) + 1
            last[h] = r.get("t")
        for f in r.get("fired") or []:
            nm = f.get("point")
            if nm:
                fires[nm] = fires.get(nm, 0) + 1
    shadow = True
    if rec.get("lines"):
        shadow = bool(rec["lines"][-1].get("shadow", True))
    return {
        "ok": reg.get("ok", False),
        "version": reg.get("version"),
        "frame": reg.get("frame"),
        "n_points": len(reg.get("points") or {}),
        "shadow": shadow,
        "log": rec.get("file") or "",
        "sample_n": rec.get("n") or 0,
        "fired": fires,
        "hits": hits,
        "last_hit": last,
        "roles": {k: (v or {}).get("label", k) for k, v in (reg.get("roles") or {}).items()},
    }


def _ctl_points() -> dict:
    """📍 1~7 号位状态 —— 供页面画按钮:
       recorded = 示教点库里有 slotN(老倪口径: **有记录的点就是绿色**);
       has_skill = 注册表里有 L2.slotN(有下发壳才能真的按);
       ready = 两者都齐 ⇒ 绿+可点, 否则灰+不可点(点了也不下发, 服务端白名单同样拦)。"""
    pts, ids = _taught_points(), _registry_skill_ids()
    out = []
    for _no, _p in sorted(_POINT_SLOTS.items()):
        _sid = "L2." + _p
        _rec = _p in pts
        _pd = pts.get(_p) or {}
        _pos = _pd.get("pos") or _pd.get("position")
        out.append({
            "no": _no, "name": "%d号位" % _no, "point": _p, "skill": _sid,
            "recorded": bool(_rec), "has_skill": _sid in ids, "ready": bool(_rec and _sid in ids),
            "pos": [round(float(v), 4) for v in _pos] if (_rec and _pos) else None,
            "quat_taught": bool(_pd.get("quat")),
            "quat": _pd.get("quat") if _rec else None,
            "abc": _pt_abc_deg(_pd.get("quat")) if (_rec and _pd.get("quat")) else None,
            "at": str(_pd.get("at") or _pd.get("ts_str") or _pd.get("updated_at") or "") if _rec else "",
            "whitelisted": _sid in _abs_skills(),
        })
    _sp = _space_points()
    _sout = []
    for _no, _p in sorted(_SPACE_SLOTS.items()):
        _pd2, _rec2 = (_sp.get(_p) or {}), (_p in _sp)
        _pos2 = _pd2.get("pos")
        _sout.append({"no": _no, "name": "空间%d" % _no, "point": _p, "recorded": bool(_rec2),
                      "pos": [round(float(v), 4) for v in _pos2] if (_rec2 and _pos2) else None,
                      "at": str(_pd2.get("recorded_at") or "") if _rec2 else "",
                      "spread_pos_m": _pd2.get("spread_pos_m"),
                         "quat": _pd2.get("quat") if _rec2 else None,
                         "abc": _pt_abc_deg(_pd2.get("quat")) if (_rec2 and _pd2.get("quat")) else None})
    _tall = {}
    for _nm, _d0 in (pts or {}).items():
        if not isinstance(_d0, dict):
            continue
        _tall[str(_nm)] = {
            "pos": [round(float(v), 4) for v in (_d0.get("pos") or _d0.get("position") or [])][:3] or None,
            "abc": _pt_abc_deg(_d0.get("quat")) if _d0.get("quat") else None,
            "at": str(_d0.get("recorded_at") or _d0.get("at") or ""),
            "desc": str(_d0.get("desc") or "")[:120],
            "n_samples": _d0.get("n_samples"),
        }
    return {"ok": True, "slots": out, "green": sum(1 for _s in out if _s["ready"]), "n": len(out),
            "taught": _tall,
            "points_file": "data/skills/l2_atomic/taught_points.json",
            "spaces": _sout, "n_spaces": len(_sout),
            "green_spaces": sum(1 for _s in _sout if _s["recorded"]),
            "space_points_file": "data/skills/l2_atomic/space_points.json"}


# 🗂 2026-10-12 老倪: 「我已经通过标注模式更新了金手指点1, 但配置中心还是没更新; 要实时更新数据库, 全局数据要保持一致」
#   真因(实测): 8793 标记模式走 tools/record_l2_point.py —— **只写 L2 技能库**(taught_points.json),
#   而配置中心读的是 **AOI 台账** reports/aoi_points/<点名>.json(由 tools/record_point_sdk.py 写)
#   ⇒ 同一个物理点两套库、各写各的(实测: taught 已 13:14 更新, 台账还停在 10-09 13:37)。
#   收口: AOI 点(金手指点1/2 · 侧面点0~3 · 准备点 · 安全点N)改走 record_point_sdk.py ——
#   它一次把 **L2 技能库 + AOI 台账** 写成同一个值; 写完立刻重跑 task_build ⇒ 配置中心/画布同刻一致。
_AOI_POINT_NAMES = ("金手指点1", "金手指点2", "侧面点0", "侧面点1", "侧面点2", "侧面点3", "准备点")


def _is_aoi_point(name: str) -> bool:
    """这个点是不是 AOI 任务在用的点(要用 AOI 台账那份唯一依据)。"""
    _n = str(name or "")
    return (_n in _AOI_POINT_NAMES) or bool(re.fullmatch(r"安全点\d{1,2}", _n))


def _run_py(args, timeout=180):
    """跑一个工程内脚本, 返回 (rc, stdout+stderr)。"""
    try:
        _r = subprocess.run([sys.executable or "python3"] + list(args),
                            capture_output=True, text=True, timeout=timeout)
        return _r.returncode, (_r.stdout or "") + (_r.stderr or "")
    except Exception as _e:                                                        # noqa: BLE001
        return 124, "执行失败: %s" % str(_e)[:160]


def _last_json_line(txt):
    for _l in reversed((txt or "").splitlines()):
        _l = _l.strip()
        if _l.startswith("{") and _l.endswith("}"):
            try:
                return json.loads(_l)
            except ValueError:
                continue
    return None


def _config_sync(tag=""):
    """🔁 唯一依据变了 ⇒ 立刻重建任务配置(config/tasks/tasks.json), 让配置中心/画布读到的是新值。"""
    rc, txt = _run_py([os.path.join(_REPO_ROOT, "tools", "task_build.py")], timeout=120)
    ok = rc == 0
    print("[配置同步%s] task_build rc=%s%s" % (tag, rc, "" if ok else " · " + txt.strip()[-160:]), flush=True)
    return ok


# 🔴 2026-10-12 老倪: 「空间点7的位置我更新了, 但是你的配置中心还是没更新; 其它点, 得实时更新, 必须实时」
#   记录/清除接口只是**一条**写口(控制台示教/脚本/手改都绕得过) ⇒ 除了"写成功就同步",
#   再加一个盯着唯一依据的守护: 谁改都跟得上, 配置中心 2s 内自动刷新。
_CONFIG_SOURCES = ("data/skills/l2_atomic/space_points.json",
                   "data/skills/l2_atomic/taught_points.json",
                   "reports/aoi_points")


def _src_stamp():
    """三个点位唯一依据的指纹 (文件 mtime_ns+size / 目录里所有 .json 的指纹)。"""
    out = []
    for _rel in _CONFIG_SOURCES:
        _p = os.path.join(_REPO_ROOT, _rel)
        try:
            if os.path.isdir(_p):
                for _f in sorted(os.listdir(_p)):
                    if _f.endswith(".json"):
                        _s = os.stat(os.path.join(_p, _f))
                        out.append((_f, int(_s.st_mtime_ns), int(_s.st_size)))
            else:
                _s = os.stat(_p)
                out.append((_rel, int(_s.st_mtime_ns), int(_s.st_size)))
        except OSError:
            out.append((_rel, 0, 0))
    return tuple(out)


def _config_watch_worker(interval=1.5):
    """🔁 盯住点位唯一依据, 一变就重建配置 ⇒ 配置中心不用点按钮、不用重启就跟着变。"""
    _last = _src_stamp()
    while True:
        time.sleep(max(0.5, float(interval)))
        try:
            _cur = _src_stamp()
        except Exception:                                                     # noqa: BLE001
            continue
        if _cur != _last:
            _last = _cur
            try:
                _config_sync("唯一依据变更(守护)")
            except Exception as _e:                                          # noqa: BLE001
                print("[配置同步] 守护异常: %s" % str(_e)[:120], flush=True)


def _aoi_ledger_remove(name: str):
    """🗑 清除 AOI 点时把台账同一份也删掉(先备份, 可回滚) —— 否则配置中心会留一行"已删的点"。"""
    _fp = os.path.join(_REPO_ROOT, "reports", "aoi_points", "%s.json" % name)
    if not os.path.isfile(_fp):
        return {"removed": False, "ledger": _fp, "why": "台账里本来就没有"}
    try:
        _bak = "/tmp/aoi_ledger_%s_cleared_%s.json" % (name, time.strftime("%m%d_%H%M%S"))
        shutil.copy(_fp, _bak)
        with open(os.path.expanduser("~/zmax/zmax_data/aoi_ledger_removed.jsonl"), "a", encoding="utf-8") as _f:
            _f.write(json.dumps({"ts": time.time(), "name": name, "ledger": _fp, "backup": _bak},
                                ensure_ascii=False) + "\n")
        os.remove(_fp)
        return {"removed": True, "ledger": _fp, "backup": _bak}
    except Exception as _e:                                                        # noqa: BLE001
        return {"removed": False, "ledger": _fp, "why": str(_e)[:120]}


def _ctl_record_point(body: dict) -> dict:
    """📝 把**当前** TCP 真值记成号位示教点 (2026-09-30 老倪: 「4 5 6 号位, 你能自己实现记录么？」)。

    零运动 —— 记录只是"读真值 + 落盘", 所以不需要真动授权; 但仍然:
      · 只允许号位名 ``slot1..slot7``(防手误写坏别名的点);
      · 由 ``tools/record_l2_point.py`` 连采 6 帧判静止(极差 >1e-4m ⇒ 拒记), 并校验四元数自洽(4 分量);
      · 写前自动备份, 覆盖已有记录时回执里带 ``overwrote`` 让页面二次确认。
    页面路径: 点动到位 → 号位面板「📝 记住此点」→ POST /ctl/record_point → 按钮变绿。
    """
    name = str((body or {}).get("name") or "").strip()
    # 🔴 2026-10-09 老倪: 「当前位置记录，安全点，增加安全点 按钮」(8793 金手指窗口 点2 旁边)。
    #   「安全点N」与号位点同样只是"读真值 + 落盘"(零运动, 不需要真动授权), 所以放进同一道白名单;
    #   但仍按正则严格限定形状(只允许 安全点 + 1~2 位数字), 防手误写坏别名点。
    if (name not in _POINT_RECORD_ALLOW) and (not re.fullmatch(r"安全点\d{1,2}", name)):
        return {"ok": False, "code": 400,
                "msg": "只允许号位/空间点位/安全点N %s (收到 %r)" % ("/".join(sorted(_POINT_RECORD_ALLOW)), name)}
    dry = bool((body or {}).get("dry"))
    try:
        _ns = max(4, min(12, int((body or {}).get("samples") or 6)))
    except (TypeError, ValueError):
        _ns = 6
    _note = str((body or {}).get("note") or "").strip()
    if (not dry) and _is_aoi_point(name):
        # AOI 点: 一次写两库(L2 技能库 + AOI 台账) —— 配置中心的唯一依据就是台账, 这样两边永远同值
        cmd = [sys.executable or "python3", os.path.join(_REPO_ROOT, "tools", "record_point_sdk.py"),
               "--record", name, "--n", str(_ns), "--json"]
        if _note:
            cmd += ["--desc", _note]
    else:
        cmd = [sys.executable or "python3", os.path.join(_REPO_ROOT, "tools", "record_l2_point.py"),
               "--name", name, "--samples", str(_ns), "--json",
               "--store", ("space" if name.startswith("space") else "taught")]   # 🧭 空间点走独立库
        if _note:
            cmd += ["--desc", _note]
        if dry:
            cmd.append("--dry")
    try:
        # 2026-11-26: 必须显式 utf-8 —— Windows 上 text=True 走 locale(GBK), 脚本输出是 UTF-8 中文,
        # 解码失败会让 _r.stdout 变空 ⇒ 页面报「记录脚本无 JSON 回执」(tail 也是空)。
        _r = subprocess.run(cmd, capture_output=True, text=True, timeout=150,
                            encoding="utf-8", errors="replace")
    except Exception as _e:                                                   # noqa: BLE001
        return {"ok": False, "msg": "记录脚本执行失败: %s" % str(_e)[:160]}
    _out = None
    for _l in reversed((_r.stdout or "").splitlines()):
        _l = _l.strip()
        if _l.startswith("{") and _l.endswith("}"):
            try:
                _out = json.loads(_l)
                break
            except ValueError:
                continue
    if _out is None:
        return {"ok": False, "msg": "记录脚本无 JSON 回执: %s" % ((_r.stdout or _r.stderr or "")[-240:])}
    _out["dry"] = dry
    _out["tail"] = "\n".join([_x for _x in (_r.stdout or "").splitlines() if not _x.strip().startswith("{")][-6:])
    if _out.get("ok") and not dry:
        # 🗂 任何点(AOI 点 / 空间点 / 示教点)写成功 ⇒ 立刻重建配置 ⇒ 配置中心/画布同刻看到新值。
        #   老倪 2026-10-12: 「空间点7 的位置我更新了, 但是配置中心还是没更新 —— 其它点得实时更新, 必须实时」
        #   (上一版只对 AOI 点做这一步 ⇒ 空间点改了配置中心不动, 就是这个坑)
        if _is_aoi_point(name):
            _out["aoi_ledger"] = os.path.join("reports", "aoi_points", "%s.json" % name)
        _out["config_synced"] = _config_sync("记录 %s" % name)
    if _out.get("ok") and not dry:
        log_line = ("[记录点] %s ← (%.4f, %.4f, %.4f) · n=%s · 极差 %.1e m%s"
                    % (name, _out["pos"][0], _out["pos"][1], _out["pos"][2], _out.get("n_samples"),
                       _out.get("spread_pos_m") or 0.0, " · 覆盖" if _out.get("overwrote") else ""))
        print(log_line, flush=True)
        try:
            with open(_CTL_LOG, "a", encoding="utf-8") as _f:
                _f.write(json.dumps({"t": time.time(), "record_point": name, "pos": _out["pos"],
                                     "by": str((body or {}).get("by") or ""),
                                     "client": "8793"}, ensure_ascii=False) + "\n")
        except OSError:
            pass
    return _out


def _ctl_clear_point(body: dict) -> dict:
    """🗑 清除一个点(**空间点** 或 **示教点**)。

    2026-10-01 老倪: 「已经记录时, 再次点击, 就是清除这个记录」(空间点)。
    2026-10-12 老倪: 「金手指 点1 点2 安全点, 侧面点 准备点/侧面点0~3 —— 都变成 标记模式和运动模式:
      标记模式下, 点一下就清除, 再点一下就记录」⇒ 这几个**在用示教点**也开这个口子。
    ⚠️ 号位 ``slot1..7`` 仍然**不开** —— 产线 recipe 与多个技能在引用, 清掉会让在用的回点失效(要清走 tools 显式操作)。
    零运动(不碰机械臂); 删前原值备份到 ``/tmp/<库>.cleared_*.json`` + 追加一行到
    ``~/zmax/zmax_data/<库>_removed.jsonl`` (可追溯/可恢复), 再原子替换库文件。
    """
    name = str((body or {}).get("name") or "").strip()
    _is_space = name in set(_SPACE_SLOTS.values())
    _is_teach = (name in _POINT_TEACH_NAMES) or bool(re.fullmatch(r"安全点\d{1,2}", name))
    if not (_is_space or _is_teach):
        return {"ok": False, "code": 400,
                "msg": "只允许清除 空间点 %s 或 示教点 %s + 安全点N (号位 slot1..7 不开放; 收到 %r)"
                       % ("/".join(sorted(_SPACE_SLOTS.values())),
                          "/".join(sorted(_POINT_TEACH_NAMES)), name)}
    _kind = "空间点" if _is_space else "示教点"
    _stem = "space_points" if _is_space else "taught_points"
    dry = bool((body or {}).get("dry"))
    _p = os.path.join(_REPO_ROOT, "data/skills/l2_atomic/%s.json" % _stem)
    try:
        with open(_p, encoding="utf-8") as _f:
            st = json.load(_f)
    except Exception as _e:                                                   # noqa: BLE001
        return {"ok": False, "msg": "空间点库读不到: %s" % str(_e)[:80]}
    pts = st.get("points") or {}
    if name not in pts:
        return {"ok": False, "code": 404, "msg": "%s 本来就没有记录, 无需清除" % name}
    old = pts[name]
    out = {"ok": True, "name": name, "dry": dry, "cleared_pos": old.get("pos"),
           "cleared_at": old.get("recorded_at"), "removed": False}
    if dry:
        return out
    try:
        _bak = "/tmp/%s.cleared_%s_%s.json" % (_stem, name, time.strftime("%m%d_%H%M%S"))
        shutil.copy(_p, _bak)
        with open(os.path.expanduser("~/zmax/zmax_data/%s_removed.jsonl" % _stem), "a", encoding="utf-8") as _f:
            _f.write(json.dumps({"ts": time.time(), "ts_str": time.strftime("%F %T"), "name": name, "kind": _kind,
                                 "removed": old, "by": str((body or {}).get("by") or ""), "backup": _bak},
                                ensure_ascii=False) + "\n")
        if _is_aoi_point(name):
            out["aoi_ledger"] = _aoi_ledger_remove(name)      # 🗂 台账同一份也删(否则配置中心留一行死数据)
        pts.pop(name, None)
        st["points"] = pts
        st["updated_at"] = time.strftime("%F %T")
        _tmp = _p + ".tmp"
        with open(_tmp, "w", encoding="utf-8") as _f:
            json.dump(st, _f, ensure_ascii=False, indent=1)
        os.replace(_tmp, _p)
    except Exception as _e:                                                   # noqa: BLE001
        return {"ok": False, "msg": "清除失败: %s" % str(_e)[:100]}
    out.update({"removed": True, "backup": _bak})
    out["config_synced"] = _config_sync("清除 %s" % name)      # 任何点: 删了也要立刻重建配置
    try:
        print("[清除%s] %s ← 原 pos=(%.4f, %.4f, %.4f) · 备份 %s"
              % (_kind, name, old["pos"][0], old["pos"][1], old["pos"][2], _bak), flush=True)
    except Exception:                                                         # noqa: BLE001
        pass
    return out


def _read_json(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                                         # noqa: BLE001
        return default


def _age(t) -> float:
    return round(time.time() - float(t), 2) if t else -1.0


def _depth_worker(npy_path: str, meta_path: str, fps_cap: float) -> None:
    """🌈 深度源: 读容器落的 depth_raw.npy(+meta) → 伪彩 JPEG → 帧槽 "depth"。

    为什么不在容器里上色: 容器(ros:humble-ros-base)没 cv2, 装了重启即失。彩色化口径在
    tools/depth_colorize.py(两边共用), 宿主这里负责真正画。
    帧龄取「拍照时刻」= meta.t − src_stamp_age_s (容器写盘时贴的新鲜度), 不是读盘时刻。
    """
    def _diag(msg: str) -> None:
        try:
            _lp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs", "depth_diag.log")
            os.makedirs(os.path.dirname(_lp), exist_ok=True)
            if os.path.exists(_lp) and os.path.getsize(_lp) > 512_000:
                os.replace(_lp, _lp + ".1")
            with open(_lp, "a", encoding="utf-8") as _f:
                _f.write("%s %s" % (time.strftime("%m-%d %H:%M:%S"), msg) + os.linesep)
        except Exception:
            pass

    try:
        from depth_colorize import colorize as _colorize
    except Exception as e:                                                    # noqa: BLE001
        print("   ⚠ 深度源: depth_colorize 导入失败(%s) ⇒ 深度窗口不可用" % e, flush=True)
        _diag("depth_colorize 导入失败: %s" % e)
        return
    last_mtime = -1.0
    # 🌈 2026-12-04 老倪「深度图怎么没有」: 容器/Orin 没往本机落 depth_raw.npy 时,
    #   直接走 JPEG 中继(550C:8819 已把 Orin 8794 /depth.jpg 转出来), 别让整格空着。
    #   设 ZMAX_DEPTH_JPEG 才启用; 不设 = 原行为(npy 不存在就空着), 可一键回退。
    _jpeg_url = str(os.environ.get("ZMAX_DEPTH_JPEG") or "").strip()
    _use_jpeg = bool(_jpeg_url) and not os.path.exists(npy_path)
    _diag_done = [False]
    _tick = [0]
    if _use_jpeg:
        print("   🌈 深度源: %s 不存在 ⇒ 改走 JPEG 中继 %s" % (npy_path, _jpeg_url), flush=True)
        _diag("启用 JPEG 中继: %s (npy 缺失)" % _jpeg_url)
    while not _STOP.is_set():
        t0 = time.time()
        if _use_jpeg:
            _tick[0] += 1
            if _tick[0] <= 3:
                _diag("tick %d (循环已进)" % _tick[0])
            try:
                with urllib.request.urlopen(_jpeg_url, timeout=4) as _r:
                    _b = _r.read()
                if _b[:2] == b"\xff\xd8" or _b[:4] == b"\x89PNG":   # JPEG/PNG 魔数(8819 实际回 PNG)
                    _put("depth", _b, time.time(), len(_b) / 1024.0)
                    with _LOCK:
                        _DEPTH_INFO.update({"src": _jpeg_url, "kind": "jpeg-relay",
                                            "file_age_s": 0.0})
                        _DEPTH_INFO.pop("err", None)
                    if not _diag_done[0]:
                        _diag("JPEG 中继首帧 OK %d bytes" % len(_b))
                        _diag_done[0] = True
            except Exception as e:                                     # noqa: BLE001
                with _LOCK:
                    _DEPTH_INFO["err"] = str(e)[:140]
                _diag("JPEG 取帧失败(%s): %r" % (type(e).__name__, e))
            time.sleep(max(0.05, 1.0 / max(0.5, fps_cap)) - (time.time() - t0))
            continue
        try:
            mt = os.path.getmtime(meta_path)
            if mt != last_mtime:
                last_mtime = mt
                meta = _read_json(meta_path, {}) or {}
                raw = np.load(npy_path)                       # uint16 HxW (原子替换, 不会读半截)
                d = raw.astype(np.float32) * float(meta.get("depth_scale", 0.0001))
                jpg = _colorize(d, meta)
                if jpg:
                    src_ts = float(meta.get("t", time.time())) - float(meta.get("src_stamp_age_s", 0.0))
                    _put("depth", jpg, src_ts, raw.nbytes / 1024.0)
                    with _LOCK:
                        _DEPTH_INFO.clear()
                        _DEPTH_INFO.update(meta)
                        _DEPTH_INFO["file_age_s"] = _age(mt)
        except Exception as e:                                                    # noqa: BLE001
            with _LOCK:
                _DEPTH_INFO["err"] = str(e)[:140]
        time.sleep(max(0.05, 1.0 / max(0.5, fps_cap)) - (time.time() - t0))


_AOI_GOLD_ANGLE = {"deg": 2.75, "t": 0.0, "src": "默认值(还没从服务读到)"}


def _aoi_gold_angle(port: int = 10082, ttl: float = 60.0) -> float:
    """金手指条的倾角(度), 用于反向旋转去倾角。从工控机 /region 读 angle, 缓存 ttl 秒。

    读不到就用上一次的值(初始 2.75°) —— 倾角是机械安装量, 变化极慢; 宁可沿用也不要 0
    (传 0 = 不去倾角, 画面就是斜的, 那正是老倪要修的现象)。
    """
    now = time.time()
    if now - float(_AOI_GOLD_ANGLE.get("t") or 0) < ttl:
        return float(_AOI_GOLD_ANGLE.get("deg") or 0.0)
    try:
        import json as _json
        import urllib.request as _ur
        with _ur.urlopen("http://" + _AOI_HOST + ":%d/region?grab=0" % port, timeout=4) as r:
            d = _json.loads(r.read().decode("utf-8", "ignore"))
        a = d.get("angle")
        if a is None and isinstance(d.get("region"), dict):
            a = d["region"].get("angle")
        if a is not None and abs(float(a)) < 45.0:
            _AOI_GOLD_ANGLE.update({"deg": float(a), "t": now, "src": "服务 /region 实测"})
    except Exception as e:                                                    # noqa: BLE001
        _AOI_GOLD_ANGLE["t"] = now      # 失败也记时间, 避免每帧都去试
        _AOI_GOLD_ANGLE["src"] = "读失败(%s) ⇒ 沿用上次 %.3f°" % (str(e)[:40],
                                                                float(_AOI_GOLD_ANGLE.get("deg") or 0))
    return float(_AOI_GOLD_ANGLE.get("deg") or 0.0)


def _aoi_frame(bgr, clean: bool = True, out: int = 900, quality: int = 78, natural: bool = False,
               deskew_deg: float = 0.0, vstretch: float = 1.0, fix_hw=None):
    """工控机原图(BGR) → 判据图 JPEG。

    ⚠️ 色彩顺序坑: `aoi_exposure_fix.clean_judge_frame` 内部按 **RGB** 加权算灰度(过曝/边缘),
    喂它 BGR 会把红的过曝带判成别的 ⇒ **进出各转一次**; 传错的表现是"判据图偏色/裁错行"。

    2026-09-28 老倪: 「金手指区域不是标准的长方体, 你的图像显示歪斜了, 要调整成矩形, 不能有角度」
      · 根因1: clean_judge_frame 默认把细长条 **归一化到 out×out(正方形)** ⇒ 长宽比被破坏、
               只有 2.75° 的机械倾角被竖向放大成肉眼很明显的斜纹。
               ⇒ `natural=True` 走它的**原比例版** (return_natural), 保住长宽比。
      · 根因2: 相机视角本身让金手指条在画面里带 ~2.75° 倾角 (服务 /region 的 angle)。
               ⇒ `deskew_deg` 传实测角度, 这里按 -角度 反向旋转 ⇒ 裁出的区域**上下沿水平、左右边竖直**。
               旋转用白底填充(金手指区背景是亮底), 避免黑角干扰判据。
    """
    img, meta = bgr, {}
    # 2026-09-28 老倪: 「工控机拍摄的照片与你的金手指判据图不一样, 要跟判据图保持一致」
    #   工控机 kind=crop 取回来的**就是它自己的判据图**(crop_goldfinger_regular: 模板法规整裁剪 +
    #   去倾斜居中, 960×960 画布; method=template, 残余倾角实测 -0.25°), 与它存盘/送检同一张。
    #   这种"服务端已裁好"的情形必须**原样透传** —— 本地再 clean、再 resize 到 out 都会把它变成
    #   另一张图(960→900 方图), 那就又是"两边不一致"。所以这里直接编码返回, 不碰尺寸/比例。
    if not clean and not natural and fix_hw is None and abs(float(vstretch) - 1.0) < 0.01:
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
        return (buf.tobytes() if ok else b""), {
            "passthrough": True, "src": "工控机判据图(kind=crop, 未本地二次处理)",
            "size": [int(bgr.shape[1]), int(bgr.shape[0])]}
    if clean:
        try:
            from aoi_exposure_fix import clean_judge_frame
            _kw = {"out": out}
            if natural:
                _kw["return_natural"] = True
            clean_rgb, meta = clean_judge_frame(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), **_kw)
            if clean_rgb is not None:
                # 2026-09-28: return_natural 不改主返回值(它永远 resize 成 out×out 正方形),
                #   而是把**原比例条带**放进 meta["natural"] ⇒ 要真比例就得用它。
                if natural and isinstance(meta, dict) and meta.get("natural") is not None:
                    clean_rgb = meta["natural"]
                img = cv2.cvtColor(clean_rgb, cv2.COLOR_RGB2BGR)
                if abs(float(deskew_deg)) > 0.05:
                    h0, w0 = img.shape[:2]
                    M = cv2.getRotationMatrix2D((w0 / 2.0, h0 / 2.0), -float(deskew_deg), 1.0)
                    # 🔴 2026-10-12 老倪「判据图上下怎么有白色的边缘?」—— 根因就是这里:
                    #   细长条(2448x141)绕中心转 ~2.8° + 纵向拉伸, **白色填充**(255)被放大成上下两条白边
                    #   (实测: 不转时 0 白行; 带角度时 顶 6 / 底 8 行, 首行均值 172)。
                    #   ⇒ 填充改深色(与判据图底色一致), 白边消失。
                    img = cv2.warpAffine(img, M, (w0, h0), flags=cv2.INTER_LINEAR,
                                         borderMode=cv2.BORDER_CONSTANT, borderValue=(18, 18, 18))
                    meta = dict(meta or {})
                    meta["deskew_deg"] = round(float(deskew_deg), 3)
                # 2026-09-28 老倪: 「能再纵向拉伸成 3 倍长度么」—— 判据图是细长条(≈8:1),
                #   纵向放大便于肉眼分辨金手指间距/缺陷; 只拉高不拉宽(横向比例不动)。
                # 2026-09-28 老倪: 「判据图为什么总是一会儿大一会儿小？不要跳动」
                #   根因: 去死白自动裁的条带每帧高度不同(相机/曝光/白带判定都在动) ⇒ 输出高度逐帧变。
                #   修: 金手指这格**输出尺寸定死**(fix_hw), 内容按比例适配 ⇒ 画面不再跳动。
                if fix_hw:
                    img = cv2.resize(img, (int(fix_hw[0]), int(fix_hw[1])),
                                     interpolation=cv2.INTER_LINEAR)
                    meta = dict(meta or {})
                    meta["fix_hw"] = [int(fix_hw[0]), int(fix_hw[1])]
                elif abs(float(vstretch) - 1.0) > 0.01:
                    _h1, _w1 = img.shape[:2]
                    img = cv2.resize(img, (_w1, max(1, int(round(_h1 * float(vstretch))))),
                                     interpolation=cv2.INTER_LINEAR)
                    meta = dict(meta or {})
                    meta["vstretch"] = float(vstretch)
            else:
                meta = dict(meta or {})
                meta["fallback"] = "自裁失败 → 退回原图(如实标注, 不硬裁一张错的)"
        except Exception as e:                                                    # noqa: BLE001
            meta = {"ok": False, "err": str(e)[:120]}
    h, w = img.shape[:2]
    if max(h, w) > out:
        k = out / float(max(h, w))
        img = cv2.resize(img, (int(w * k), int(h * k)))
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return (buf.tobytes() if ok else b""), meta



def _gold_legacy_from_natural(nat_bgr, deskew_deg=0.0, vstretch=3.0, fix_hw=(900, 332),
                              quality=88, out=900):
    """旧口径渲染(旋转拉正 + 定尺/拉伸), 但**不重新裁剪** —— 新口径判死时用它回落,
    省掉第二次 clean_judge_frame(实测那样会让刷新从 0.66s 掉到 0.84s)。"""
    img = nat_bgr.copy()
    meta = {"legacy_from_natural": True}
    try:
        if abs(float(deskew_deg)) > 0.05:
            h0, w0 = img.shape[:2]
            M = cv2.getRotationMatrix2D((w0 / 2.0, h0 / 2.0), -float(deskew_deg), 1.0)
            img = cv2.warpAffine(img, M, (w0, h0), flags=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_CONSTANT, borderValue=(18, 18, 18))
            meta["deskew_deg"] = round(float(deskew_deg), 3)
        if fix_hw:
            img = cv2.resize(img, (int(fix_hw[0]), int(fix_hw[1])), interpolation=cv2.INTER_LINEAR)
            meta["fix_hw"] = [int(fix_hw[0]), int(fix_hw[1])]
        elif abs(float(vstretch) - 1.0) > 0.01:
            _h1, _w1 = img.shape[:2]
            img = cv2.resize(img, (_w1, max(1, int(round(_h1 * float(vstretch))))),
                             interpolation=cv2.INTER_LINEAR)
            meta["vstretch"] = float(vstretch)
        h, w = img.shape[:2]
        if max(h, w) > out:
            k = out / float(max(h, w))
            img = cv2.resize(img, (int(w * k), int(h * k)))
    except Exception as e:                                                        # noqa: BLE001
        return b"", {"legacy_from_natural": True, "err": str(e)[:120]}
    okq, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    return (buf.tobytes() if okq else b""), meta


def _gold_rectify(bgr, hw=(900, 332), stretch=1.0, margin_y=0.0, margin_x=0.0,
                  dark=(18, 18, 18), box=(63, 185, 80), box_th=2, frame_px=None,
                  skip_lattice=False, force_box=None, lock_key=None):
    """🔲 判据图 = 金手指条带**透视矫正**成严格矩形 + **等比**(不纵向拉伸) + 四周小余量 + 只画一个绿框。

    老倪 2026-10-12 三条投诉, 逐条对上:
      · 「上下怎么有白色的边缘?」  → 条带外的过曝白带不再裁进来(条带由 gold_roi() 给, 只贴它本身),
        画布其余部分是深色背景 ⇒ 白边消失。
      · 「上下边缘要平行啊」        → 用**左/中/右三段的上下沿**拟合两条直线(整段积分, 抗齿排内部结构),
        四角做透视变换 ⇒ 做完上下沿严格水平、左右严格竖直。
      · 「上边和下面少了一小部分 · 为什么反而更模糊」
          → 输入条带换成**真实金手指 ROI**(见 aoi_exposure_fix.gold_roi: 边缘锚 + 金色证据向外扩,
            不再切掉真金手指; x 也不再取全宽背景); 输出**严格等比**: Ws = min(输出宽上限, 条带自身宽)
            (绝不放大), Hs = 条带高 × Ws/条带宽 —— 不再纵向拉伸 ~2.8 倍(1 输出px 只对 0.36 源px = 糊的根)。
      · 「保留一个小区域 + 标记中间的矩形」 → 条带四周留小余量(默认按宽 0.8% 且 ≥6px), 只画一个绿框。

    🔴 2026-10-12 第二版(治「还在跳变」):
      · 几何**锚在锁定的条带自身边界**上(0~W0-1, 0~H0-1), 只用拟合出的上下沿斜率做透视 ⇒ 输出尺寸恒定;
        之前内部又自己估一次 y/x ⇒ 尺寸逐帧 329/335/340 乱跳(实测), 而且几道"判死"闸让整帧被丢 ⇒
        逐帧在两条渲染路之间换脸。
      · 拟合不成 ⇒ **不做透视、原样等比贴**(绝不丢帧); 生产工件在位与否只由下面的自检决定"画不画框"。
      · 齿排自检(列剖面自相关) r≥0.45 才画框; 画不画由调用方按**施密特触发**决定(见 _gold_rect_vote,
 上线 0.46 / 下线 0.36): force_box=True/False 时本函数只出几何、框跟随判定,
 ⇒ 几何与尺寸绝不随帧变, 只有框的显隐跟工件在位与否。

    返回 (jpg_bytes, meta); 只有条带本身不可用(空/太小)才返回 None —— 调用方回落旧口径并如实标注。
    """
    try:
        if bgr is None or bgr.size == 0:
            return None, {"rect_ok": False, "why": "空图"}
        H0, W0 = bgr.shape[:2]
        if W0 < 40 or H0 < 12:
            return None, {"rect_ok": False, "why": "条带太小(%dx%d)" % (W0, H0)}
        sc = min(1.0, 1200.0 / float(max(1, W0)))          # 分析用降采样, 几何再按比例还原
        small = cv2.resize(bgr, (int(W0 * sc), int(H0 * sc)), interpolation=cv2.INTER_AREA) if sc < 1.0 else bgr
        g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)
        h, w = g.shape
        gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3))
        ed = cv2.GaussianBlur(gx.mean(axis=1).reshape(-1, 1), (1, 9), 0).ravel()
        pk = int(np.argmax(ed))
        # ① 上/下沿拟合 —— 拟合不成也不丢帧, 退化成"原样等比贴"
        at = ab = 0.0
        bt_ = bb = 0.0
        hsrc = float(h)
        trap = 0.0
        cseq = [0.0, 0.0]
        slope_deg = {"top": 0.0, "bot": 0.0}
        geo = "straight(未拟合到上下沿)"
        if ed[pk] > 4.0:
            thr = 0.45 * float(ed[pk])
            y0 = pk
            while y0 > 0 and ed[y0 - 1] > thr:
                y0 -= 1
            y1 = pk
            while y1 < h - 1 and ed[y1 + 1] > thr:
                y1 += 1
            if y1 - y0 >= 8:
                win = max(6, int((y1 - y0) * 0.45))

                def _band_edges(xa, xb):
                    xa2, xb2 = max(0, int(xa)), min(w, int(xb))
                    if xb2 - xa2 < 12:
                        return None
                    off = max(0, y0 - win)
                    sub = g[off:min(h, y1 + win + 1), xa2:xb2]
                    if sub.shape[0] < 6:
                        return None
                    ed2 = np.abs(cv2.Sobel(sub, cv2.CV_32F, 1, 0, ksize=3)).mean(axis=1)
                    ed2 = cv2.GaussianBlur(ed2.reshape(-1, 1), (1, 7), 0).ravel()
                    pk3 = float(ed2.max())
                    if pk3 < 2.0:
                        return None
                    thr3 = 0.35 * pk3
                    yp = int(np.argmax(ed2))
                    u = yp
                    while u > 0 and ed2[u - 1] > thr3:
                        u -= 1
                    dn = yp
                    while dn < len(ed2) - 1 and ed2[dn + 1] > thr3:
                        dn += 1
                    return (float(off + u), float(off + dn), pk3)

                segL = _band_edges(0, 0.25 * w)
                segM = _band_edges(0.30 * w, 0.70 * w)
                segR = _band_edges(0.75 * w, w)
                if segL and segM and segR and min(segL[2], segM[2], segR[2]) >= 2.0:
                    tl, bl, cL = segL
                    tm, bm, cM = segM
                    tr, br, cR = segR
                    _hs = ((bl - tl) + (br - tr)) / 2.0
                    _band_h = float(y1 - y0)
                    _mid_ok = abs((tm + bm) / 2.0 - ((tl + bl) / 2.0 + (tr + br) / 2.0) / 2.0) <= 0.45 * _hs + 6.0
                    if 6.0 <= _hs <= 2.2 * _band_h + 60.0 and _mid_ok:
                        _cx_l, _cx_r = 0.125 * w, 0.875 * w          # 左/右段的中心 x
                        at = (tr - tl) / max(1.0, _cx_r - _cx_l)
                        ab = (br - bl) / max(1.0, _cx_r - _cx_l)
                        bt_ = tl - at * _cx_l
                        bb = bl - ab * _cx_l
                        hsrc = _hs
                        trap = float(((br - tr) - (bl - tl)) / max(1e-6, _hs))
                        cseq = [round(float(cL), 1), round(float(cM), 1), round(float(cR), 1)]
                        slope_deg = {"top": round(float(np.degrees(np.arctan(at))), 2),
                                     "bot": round(float(np.degrees(np.arctan(ab))), 2)}
                        geo = "persp(三段上下沿拟合)"
        # ② 四角 = 条带自身边界 × 拟合出的上下沿 ⇒ 几何稳定(尺寸不随帧变)
        _xr = float(w - 1)
        q = np.float32([[0, bt_], [_xr, at * _xr + bt_], [_xr, ab * _xr + bb], [0, bb]])
        Ws = int(min(hw[0], float(W0)))                       # 绝不放大(1 输出px ≥ 1 源px)
        _k = Ws / float(max(1, W0))
        Hs = int(max(16.0, round(float(H0) * _k * float(stretch))))     # stretch=1.0 ⇒ 严格等比
        _hmax = int(max(hw[1], 460))
        if Hs > _hmax:
            _k2 = _hmax / float(Hs)
            Ws, Hs = int(Ws * _k2), _hmax
        if Ws < 40 or Hs < 16:
            return None, {"rect_ok": False, "why": "输出尺寸异常(%dx%d)" % (Ws, Hs)}
        dst = np.float32([[0, 0], [Ws - 1, 0], [Ws - 1, Hs - 1], [0, Hs - 1]])
        M = cv2.getPerspectiveTransform(q / max(1e-6, sc), dst)
        strip = cv2.warpPerspective(bgr, M, (Ws, Hs), flags=cv2.INTER_LINEAR)
        # ③ 🔴 齿排自检: 框里得**真的**是一排周期性金手指, 否则不画框(绝不无中生有)
        gp = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY).astype(np.float32)
        core2 = gp[int(Hs * 0.25):max(int(Hs * 0.25) + 1, int(Hs * 0.75)), :]
        pr = core2.mean(axis=0)
        pr = pr - float(pr.mean())
        ac = np.correlate(pr, pr, "full")[len(pr) - 1:]
        ac = ac / (float(ac[0]) + 1e-9)
        lo_l, hi_l = max(8, int(Ws * 0.02)), max(24, int(Ws * 0.14))
        seg2 = ac[lo_l:hi_l]
        lag = (lo_l + int(np.argmax(seg2))) if len(seg2) else 0
        rr = float(ac[lag]) if lag else 0.0
        _lat_ok = not (len(seg2) < 3 or rr < 0.45 or lag in (lo_l, hi_l - 1))
        _draw = _lat_ok if force_box is None else bool(force_box)     # 框: 可由调用方按施密特判定覆盖
        if not _lat_ok and not skip_lattice and force_box is None:
            return None, {"rect_ok": False, "lattice_fail": True, "lattice_r": round(rr, 3), "lag": lag,
                          "why": "框内没有周期性齿排(自相关 r=%.2f @lag %d) ⇒ 不画框(工件不在位/没对准)"
                                 % (rr, lag)}
        # ④ 深色画布 + 四周小余量 + 只画一个绿框
        _fr = int(frame_px) if frame_px else max(6, int(round(Ws * 0.008)))
        ow, oh = Ws + 2 * _fr, Hs + 2 * _fr
        # 🔒 输出尺寸锁(2026-10-12): 首次算定后**恒定** —— 条带 ROI 抖几行会让 Hs 变成 348/351 来回
        #    (老倪「还在跳变」的另一条)。锁定后条带按等比塞进内框, 差 <1% ⇒ 肉眼无感, 但尺寸绝不变。
        if lock_key is not None:
            _lk = _GOLD_OUT_LOCK.get(int(lock_key))
            if _lk is None:
                _GOLD_OUT_LOCK[int(lock_key)] = (int(ow), int(oh))
            else:
                ow, oh = int(_lk[0]), int(_lk[1])
        iw, ih = max(16, ow - 2 * _fr), max(16, oh - 2 * _fr)
        trim = 1
        core = strip[trim:Hs - trim, trim:Ws - trim]
        _kk = min(iw / float(core.shape[1]), ih / float(core.shape[0]))     # 等比塞进锁定的内框
        if abs(_kk - 1.0) > 0.002:
            core = cv2.resize(core, (max(8, int(round(core.shape[1] * _kk))),
                                     max(8, int(round(core.shape[0] * _kk)))),
                              interpolation=cv2.INTER_AREA if _kk < 1 else cv2.INTER_LINEAR)
        out = np.full((oh, ow, 3), dark, np.uint8)
        _bx = _fr + max(0, (iw - core.shape[1]) // 2)
        _by = _fr + max(0, (ih - core.shape[0]) // 2)
        out[_by:_by + core.shape[0], _bx:_bx + core.shape[1]] = core
        if _draw:
            cv2.rectangle(out, (_bx - 1, _by - 1), (_bx + core.shape[1], _by + core.shape[0]), box, int(box_th))
        ok, buf = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        meta = {"rect_ok": True, "ver": "rect-v3-anchored-20261012", "out": [int(ow), int(oh)],
                "box": [_bx, _by, int(core.shape[1]), int(core.shape[0])], "frame_px": _fr,
                "size_lock": bool(lock_key is not None), "uniform_k": round(_k, 4),
                "src_px_per_out_px": round(1.0 / max(1e-6, _k), 3),
                "geometry": geo, "edge_contrast": cseq,
                "slope_before": slope_deg, "trapez": round(trap, 4),
                "band": [int(pk), int(pk)], "cols": [0, int(W0)],
                "h_src_px": float(H0), "hline_px": round(hsrc, 1), "w_src_px": float(W0),
                "lattice": {"r": round(rr, 3), "lag_px": lag, "ok": bool(_lat_ok)},
                "box_drawn": bool(_draw), "force_box": force_box,
                "margin_px": [_fr, _fr, _fr, _fr]}
        return (buf.tobytes() if ok else None), meta
    except Exception as e:                                                        # noqa: BLE001
        return None, {"rect_ok": False, "why": "异常: %s" % str(e)[:100]}


_AOI_AUTO = {10082: True, 10083: False}   # 自动取景: 工控机内存里没照片时, 由本服务现拍一张

# 判据图新口径(老倪 2026-10-12): 条带**透视矫正**成严格矩形 + 深色画布 + 只画一个绿色外框。
# 置 ZMAX_AOI_GOLD_RECT=0 即回旧口径(旋转拉正 + 白底), 作为一键回退。
_AOI_GOLD_RECT = os.environ.get("ZMAX_AOI_GOLD_RECT", "1") != "0"
_AOI_RECT_LAST: dict = {}                 # 口径决策日志去抖(状态变化才打一行)


_GOLD_RECT_VOTE: dict = {}         # 工件在位状态(施密特: 单帧抖动不改状态 ⇒ 绿框不闪/口径不跳)


def _gold_rect_vote(port, rr, base_ok=True, up=0.46, down=0.36):
    """🔒 「工件在位」判定用 **施密特触发**(默认 上线 0.46 / 下线 0.36) —— 老倪「还在跳变」的真因:
    实测自检值 r 在门限 0.45 上下抖(0.43 / 0.47 / 0.52 …), 单门限 ⇒ 绿框和渲染口径逐帧来回切。
    上线取 0.46(与老门限 0.45 同量级 ⇒ 该画框的时候照样画), 下线 0.36 ⇒ 0.36~0.46 之间的抖动不起作用;
    真摆正(r 0.7~0.9)立刻进, 真拿走(r<0.2)立刻出。"""
    try:
        k = int(port or 0)
        prev = bool(_GOLD_RECT_VOTE.get(k, False))
        if not base_ok:
            _GOLD_RECT_VOTE[k] = False
            return False
        if prev:
            if float(rr) < float(down):
                _GOLD_RECT_VOTE[k] = False
        else:
            if float(rr) >= float(up):
                _GOLD_RECT_VOTE[k] = True
        return bool(_GOLD_RECT_VOTE.get(k, False))
    except Exception:                                                            # noqa: BLE001
        return bool(base_ok)


_GOLD_ROI_LAST: dict = {}          # 🔒 帧间锁框(抗 ±1px 抖动被纵向拉伸放大)
_GOLD_ROI_PEND: dict = {}          # 去抖: 待确认的新框 (roi, 连续帧数)
_GOLD_OUT_LOCK: dict = {}          # 🔒 输出尺寸锁: port → (w, h), 首次算定后恒定(尺寸不随帧变)
_GOLD_ROI_INFO: dict = {}          # 最近一次 ROI 证据(进 meta/日志, 供审计)


def _gold_roi_hold(port, roi, tol_y=6, tol_x=12, need=3):
    """帧间锁框 + 去抖(老倪「还在跳变」的真因之一):
      · 与上次框的差 ≤tol ⇒ **沿用小框**(源图每帧框抖 ±1~4px 不再传下去);
      · 差超 tol ⇒ 要**连续 need 帧都指向同一个新框**才切(防单帧误检) —— 实拍 2Hz ⇒ ~1.5s 跟随,
        工件真移动/换位照样跟得上, 但单帧噪声不会让判据图忽大忽小。"""
    try:
        k = int(port or 0)
        roi = tuple(int(v) for v in roi)
        prev = _GOLD_ROI_LAST.get(k)
        if not prev:
            _GOLD_ROI_LAST[k] = roi
            _GOLD_ROI_PEND[k] = 0
            return roi
        dy = max(abs(roi[1] - prev[1]), abs(roi[3] - prev[3]))
        dx = max(abs(roi[0] - prev[0]), abs(roi[2] - prev[2]))
        if dy <= tol_y and dx <= tol_x:
            _GOLD_ROI_PEND[k] = 0
            return prev
        pend = _GOLD_ROI_PEND.get(k)
        n = 1
        if pend:
            p_roi, p_n = pend
            if max(abs(roi[i] - p_roi[i]) for i in range(4)) <= tol_y:
                n = p_n + 1
        if n >= need:
            _GOLD_ROI_LAST[k] = roi
            _GOLD_ROI_PEND[k] = 0
            return roi
        _GOLD_ROI_PEND[k] = (roi, n)
        return prev
    except Exception:                                                            # noqa: BLE001
        return roi


def _judge_level(band, gamma: float = 0.9, lo_p: float = 2.0, hi_p: float = 98.0):
    """判据图**软件提亮**(不改硬件曝光)。

    为什么必须软件做: 10082 的 OPT 相机在采集过程中写 ExposureTime/Gain **必失败**,
    停采集再写会卡死相机(实测记录在 v20 /param 注释里) ⇒ 硬件只能固定一个档位(现场 700us)。
    700us 下金属片那一排亮度只有 ~24/255, 但结构还在(列自相关 r=0.97, 节距 35px),
    所以按**片排自身**的分位数做局部自动色阶, 把它拉到 ~150 亮度、对比翻倍, 供人眼判读。
    """
    try:
        lab = cv2.cvtColor(band, cv2.COLOR_BGR2LAB)
        L = lab[:, :, 0].astype(np.float32)
        lo, hi = np.percentile(L, lo_p), np.percentile(L, hi_p)
        if hi - lo < 4.0:                      # 本来就没信息(全黑/全平): 不瞎拉, 原样返回
            return band
        L = np.clip((L - lo) * 255.0 / (hi - lo), 0, 255)
        if gamma and abs(gamma - 1.0) > 1e-3:
            L = 255.0 * np.power(L / 255.0, float(gamma))
        lab[:, :, 0] = L.astype(np.uint8)
        return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    except Exception:                                                             # noqa: BLE001
        return band



# ─────────────────────────────────────────────────────────────────────────────
# 🧭 判据图取景调试页 (2026-11-17): 老倪「判据图看不到金手指, 你的算法在哪里?」
#   问题: 自动找"金属连接片那一横排"的判据(列自相关周期)会把一块平滑边缘也判成周期结构,
#        结果裁出来是一块平滑亮块(实测: 页面图里没有任何金属片)。
#   做法: 给出整帧 + 200px 网格刻度 + 当前自动框, 让现场一句话指出"金手指在第几格",
#        比在本地猜几何快得多, 也不会再把错的框当成对。

# ═════════════════════════════════════════════════════════════════════════════
# 🏷 /station/gold —— 原始图像标注金手指页 (老倪 2026-11-17:
#    「这个窗口没有图像; 你重新建立一个服务 http://10.163.146.76:8793/station/gold
#      用于通过原始图像标注金手指, 然后给状态空间工程的 yolo 来训练」)
#   设计: 服务自己取**原始图 2448x2048**(10082 ?kind=origin) → 页面上拖框标 19 根金手指
#        → POST 落进 data/datasets/yolo_annot (类别 OPT_Gold) → 一键训练 (yolo_annot_train.py)
#   与 aoi_inspect_console 的区别: 那个窗口依赖本地驱动/缓存帧, 常出现"没有图像";
#        这个页只走 HTTP 取图, 任何人任何机器打开都能看到当前帧。
_GOLD_ANNOT = {"rgb": None, "ts": 0.0, "dims": (0, 0), "src": ""}
_GOLD_ANNOT_LOCK = threading.Lock()
_GOLD_TRAIN = {"pid": 0, "log": "/tmp/gold_annot_train.log", "started": 0.0, "name": ""}



def _gold_annot_page():
    """金手指标注页 (原始图 2448x2048, 拖框 → 存 YOLO 数据集 → 训练)。纯前台 HTML+Canvas, 无外部依赖。"""
    return r"""<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>金手指标注 · 原始图 → YOLO</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0b0f14;color:#e6edf3;font:14px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
header{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:8px 12px;background:#111823;border-bottom:1px solid #223}
h1{font-size:15px;margin:0;font-weight:600}
button{background:#1b2735;color:#dbe7f3;border:1px solid #2d4054;border-radius:6px;padding:6px 11px;font-size:13px;cursor:pointer}
button:hover{background:#243449;border-color:#3d5a78}
button.primary{background:#1f6f43;border-color:#2a8f57}
button.warn{background:#5a2020;border-color:#8a3030}
button:disabled{opacity:.45;cursor:default}
#wrap{padding:8px 12px}
#stage{position:relative;width:100%;background:#05080b;border:1px solid #223;border-radius:6px;overflow:hidden}
canvas{display:block;width:100%;height:auto;cursor:crosshair}
#hud{display:flex;gap:16px;flex-wrap:wrap;padding:6px 2px;color:#9fb3c8;font-size:12.5px}
#msg{padding:6px 12px;font-size:13px;color:#7ee787;min-height:22px}
#msg.err{color:#ff7b72}
pre{background:#0e151d;border:1px solid #223;border-radius:6px;padding:8px;font-size:11.5px;
    max-height:190px;overflow:auto;color:#9fb3c8;margin:0 12px 12px;white-space:pre-wrap}
kbd{background:#1b2735;border:1px solid #2d4054;border-radius:4px;padding:1px 5px;font-size:11px}
</style>
<header>
  <h1>🏷 金手指标注 · 原始图 → 状态空间 YOLO</h1>
  <button id="b-new" class="primary">📸 取新图</button>
  <button id="b-auto">🤖 自动找19根</button>
  <button id="b-even">📐 等距19根</button>
  <button id="b-echo">📤 回显给我看</button>
  <button id="b-mode">✏️ 画框(拖=新建)</button>
  <button id="b-clear" class="warn">🗑 清空</button>
  <button id="b-save" class="primary">💾 保存样本</button>
  <button id="b-train">🚀 训练</button>
  <button id="b-stat">🔄 统计</button>
</header>
<div id="wrap">
  <div id="stage"><canvas id="cv"></canvas></div>
  <div id="hud">
    <span id="h-dim">—</span><span id="h-box">框 0</span><span id="h-sel">选中 —</span>
    <span id="h-samp">样本 —</span><span id="h-wt">权重 —</span>
    <span>拖空白=画框 · 拖框内=移动 · 拖角/边=缩放 · 方向键=微调(Shift×10) · <kbd>Del</kbd>=删 · <kbd>Esc</kbd>=取消</span>
  </div>
</div>
<div id="msg"></div>
<pre id="log">（训练日志会在这里滚动）</pre>
<script>
const cv=document.getElementById('cv'), ctx=cv.getContext('2d');
let IMG=null, boxes=[], sel=-1, drag=null, scale=1, curFrameTs=0;
const $=id=>document.getElementById(id);
function msg(t,err){const m=$('msg');m.textContent=t;m.className=err?'err':'';}
function hud(){ $('h-box').textContent='框 '+boxes.length; $('h-sel').textContent='选中 '+(sel>=0?('#'+(sel+1)):'—');
  $('h-dim').textContent=IMG?('图 '+IMG.naturalWidth+'×'+IMG.naturalHeight):'—'; }
function draw(){
  if(!IMG) return;
  const maxW=Math.min(1500, window.innerWidth-40);
  scale=maxW/IMG.naturalWidth;
  cv.width=Math.round(IMG.naturalWidth*scale); cv.height=Math.round(IMG.naturalHeight*scale);
  ctx.drawImage(IMG,0,0,cv.width,cv.height);
  ctx.lineWidth=2;
  boxes.forEach((b,i)=>{
    const x=b[0]*scale,y=b[1]*scale,w=(b[2]-b[0])*scale,h=(b[3]-b[1])*scale;
    ctx.strokeStyle=(i===sel)?'#ffd166':'#38d17a'; ctx.strokeRect(x,y,w,h);
    ctx.fillStyle=(i===sel)?'#ffd166':'#38d17a'; ctx.font='12px system-ui';
    ctx.fillText('#'+(i+1),x+2,Math.max(12,y-4));
    if(i===sel){                                  // 4 角 + 4 边手柄(可拖缩放)
      const hs=6;
      [[x,y],[x+w,y],[x,y+h],[x+w,y+h],[x+w/2,y],[x+w/2,y+h],[x,y+h/2],[x+w,y+h/2]].forEach(([px,py])=>{
        ctx.fillStyle='#ffd166'; ctx.fillRect(px-hs/2,py-hs/2,hs,hs);
        ctx.strokeStyle='#111'; ctx.lineWidth=1; ctx.strokeRect(px-hs/2,py-hs/2,hs,hs); ctx.lineWidth=2;});
    }
  });
  if(drag&&drag.x2!=null){
    ctx.strokeStyle='#7cc4ff'; ctx.setLineDash([6,4]);
    ctx.strokeRect(drag.x1*scale,drag.y1*scale,(drag.x2-drag.x1)*scale,(drag.y2-drag.y1)*scale);
    ctx.setLineDash([]);
  }
  hud();
}
function pos(ev){const r=cv.getBoundingClientRect();
  // 🔴 2026-11-17 老倪「画的边界框, 不是我鼠标点击的位置」的根因:
  //   canvas 的 CSS 是 `width:100%;height:auto`, 实际显示宽度由 #stage 决定(≈ innerWidth-24),
  //   而 scale 是按 min(1500, innerWidth-40)/naturalWidth 算的。宽屏时两者差 20% 以上,
  //   用 scale 反算就把点击坐标放大到右边很远(算出 1579 而实际该在 1243)。
  //   ⇒ 一律用 getBoundingClientRect() 的**实测比例**换算, 不再信 scale。
  const sx=(r.width/IMG.naturalWidth)||scale, sy=(r.height/IMG.naturalHeight)||scale;
  return {x:(ev.clientX-r.left)/sx, y:(ev.clientY-r.top)/sy};}
const HIT=6;                        // 屏幕像素命中半径
function tol(){const r=cv.getBoundingClientRect();
  return HIT/((r.width/IMG.naturalWidth)||scale);}   // → 图像像素, 同 pos() 用实测比例
function hitBox(q){
  // 🔴 2026-11-17 老倪「19 根要用鼠标拖」: 自动找的框宽约 45px、相邻间距最小只有 40px, 命中半径
  //   原来是 10px ⇒ 一根鼠标会同时压住左右两根; 又因为「倒序遍历、命中即返回」, 点左边那根也总
  //   选中右边那根, 拖起来就是"跳框"。三处改: ① HIT 10→6  ② 先判选中框的 4 角 4 边(缩放)
  //   ③ 多框重叠时取**中心最近**的那根, 想调哪根就点哪根。
  const t=tol();
  if(sel>=0&&boxes[sel]){const b=boxes[sel];
    const nx=v=>Math.abs(q.x-v)<=t, ny=v=>Math.abs(q.y-v)<=t;
    if(nx(b[0])&&ny(b[1]))return{i:sel,mode:'nw'};
    if(nx(b[2])&&ny(b[1]))return{i:sel,mode:'ne'};
    if(nx(b[0])&&ny(b[3]))return{i:sel,mode:'sw'};
    if(nx(b[2])&&ny(b[3]))return{i:sel,mode:'se'};
    if(nx(b[0]))return{i:sel,mode:'w'};
    if(nx(b[2]))return{i:sel,mode:'e'};
    if(ny(b[1]))return{i:sel,mode:'n'};
    if(ny(b[3]))return{i:sel,mode:'s'};
  }
  let best=null, bd=1e9;
  for(let i=0;i<boxes.length;i++){const b=boxes[i];
    if(q.x>=b[0]-t&&q.x<=b[2]+t&&q.y>=b[1]-t&&q.y<=b[3]+t){
      const d=Math.hypot(q.x-(b[0]+b[2])/2, q.y-(b[1]+b[3])/2);
      if(d<bd){bd=d;best={i:i,mode:'move'};}
    }
  }
  return best;
}
let act=null;
// 🔴 2026-11-17 老倪「我画第二个的时候总变成移动」: 19 根框宽 52px、间距 70px, 框与框之间的空隙
//   只有 18px, 而命中半径 ±12px 几乎把空隙占满 ⇒ 画新框的起点必然落在上一根的命中区里, 一按下
//   就变成拖动上一根。加显式模式开关: 画框模式下**任何拖动都是新建**(永不捕获已有框),
//   只有切到编辑模式才在框上拖动/缩放。
let MODE='draw';                       // 'draw' | 'edit'
function cursorFor(h){ return (MODE==='edit' && h) ? 'move' : 'crosshair'; }
function applyAct(q){
  if(!act)return;
  const b=boxes[act.i]; if(!b)return;
  const dx=q.x-act.start.x, dy=q.y-act.start.y, o=act.orig;
  const W=IMG.naturalWidth, H=IMG.naturalHeight, min=4;
  if(act.mode==='move'){
    let w=o[2]-o[0], h=o[3]-o[1];
    let x1=Math.min(Math.max(0,o[0]+dx), W-w), y1=Math.min(Math.max(0,o[1]+dy), H-h);
    b[0]=Math.round(x1); b[1]=Math.round(y1); b[2]=Math.round(x1+w); b[3]=Math.round(y1+h);
  }else{
    const m=act.mode;
    if(m.includes('w')) b[0]=Math.round(Math.min(Math.max(0,o[0]+dx), o[2]-min));
    if(m.includes('e')) b[2]=Math.round(Math.max(Math.min(W,o[2]+dx), o[0]+min));
    if(m.includes('n')) b[1]=Math.round(Math.min(Math.max(0,o[1]+dy), o[3]-min));
    if(m.includes('s')) b[3]=Math.round(Math.max(Math.min(H,o[3]+dy), o[1]+min));
  }
  draw();
}
cv.addEventListener('mousedown',ev=>{const q=pos(ev);
  const h=(MODE==='edit')?hitBox(q):null;   // 画框模式: 不捕获已有框, 拖哪里都新建
  if(h){sel=h.i; act={mode:h.mode,i:h.i,start:q,orig:boxes[h.i].slice()};
        cv.style.cursor='move'; draw(); return;}
  sel=-1; drag={x1:q.x,y1:q.y,x2:null,y2:null}; draw();});
cv.addEventListener('mousemove',ev=>{const q=pos(ev);
  if(act){applyAct(q);return;}
  if(!drag){ const h=(MODE==='edit')?hitBox(q):null;
    // 只两态: 编辑模式且命中框=move, 其它一律 crosshair(画框)。画框模式下光标永远不动。
    cv.style.cursor = cursorFor(h);
    return; }
  drag.x2=q.x;drag.y2=q.y;draw();});
window.addEventListener('mouseup',ev=>{
  if(act){const m=act.mode; act=null;
    // 光标不在 mouseup 里硬设 —— 交给 mousemove 按当前所在位置决定(在框上仍是 move), 否则刚松手会闪一下十字
    msg((m==='move'?'已移动':'已缩放')+' #'+(sel+1)+'（未保存）· 记得点 💾保存样本'); draw(); return;}
  if(!drag)return;
  const q=pos(ev);
  if(drag.x2==null){drag.x2=q.x;drag.y2=q.y;}
  const x1=Math.min(drag.x1,drag.x2),x2=Math.max(drag.x1,drag.x2);
  const y1=Math.min(drag.y1,drag.y2),y2=Math.max(drag.y1,drag.y2);
  drag=null;
  if(x2-x1>=4&&y2-y1>=4){boxes.push([Math.round(x1),Math.round(y1),Math.round(x2),Math.round(y2)]);sel=boxes.length-1;msg('已加框 #'+boxes.length+'（未保存）');}
  draw();});
window.addEventListener('keydown',ev=>{
  if(sel<0){ if(ev.key==='Escape'){drag=null;draw();} return; }
  const b=boxes[sel]; const st=ev.shiftKey?10:1;
  const mv=(dx,dy)=>{b[0]+=dx;b[1]+=dy;b[2]+=dx;b[3]+=dy;draw();
                     msg('#'+(sel+1)+' 挪动 '+(dx||dy?'':'')+'（未保存）');ev.preventDefault();};
  if(ev.key==='ArrowLeft')mv(-st,0);
  else if(ev.key==='ArrowRight')mv(st,0);
  else if(ev.key==='ArrowUp')mv(0,-st);
  else if(ev.key==='ArrowDown')mv(0,st);
  else if(ev.key==='Delete'||ev.key==='Backspace'){boxes.splice(sel,1);sel=-1;msg('已删一个框（未保存）');draw();ev.preventDefault();}
  else if(ev.key==='Escape'){act=null;drag=null;sel=-1;draw();}});
function loadFrame(refresh){
  msg(refresh?'正在取新图（10082 原始图）…':'正在取图…');
  const t=Date.now();
  IMG=new Image();
  IMG.onload=()=>{curFrameTs=t;boxes=[];sel=-1;draw();msg('已取图 '+IMG.naturalWidth+'×'+IMG.naturalHeight+'（拖框标金手指，或点『自动找19根』）');};
  IMG.onerror=()=>msg('取图失败：10082 无响应',true);
  IMG.src='/station/gold/frame.png?grab='+(refresh?1:0)+'&t='+t;
}
$('b-new').onclick=()=>loadFrame(true);
$('b-auto').onclick=async()=>{
  try{const r=await fetch('/station/gold/auto?t='+Date.now());const j=await r.json();
    if(!j.ok){msg(j.msg||'自动找框失败',true);return;}
    boxes=j.boxes.map(b=>[b[0],b[1],b[2],b[3]]);sel=-1;draw();
    msg('自动给了 '+j.n+' 个框（规则: '+(j.rule||'')+'，间距 '+(j.pitch||'?')+'px）— 目检后改，再点保存');}
  catch(e){msg('自动找框请求失败: '+e,true);}};
$('b-even').onclick=()=>{
  // 🔴 2026-11-17 老倪「改」: 自动找只给 18 根、间距 40~95px 忽宽忽窄。这里按**首尾两根的中心**等距
  //   生成 19 根, 宽/高沿用第一根 —— 只要把最左、最右两根拖准, 中间 17 根自动摆齐, 再逐根微调。
  if(boxes.length<2){msg('先拖出最左、最右两根（或点『自动找19根』），再点这里',true);return;}
  const src=boxes.slice().sort((a,b)=>a[0]-b[0]);
  const f=src[0], l=src[src.length-1];
  // 用首尾两框的**平均值**定宽高: 实测老倪手画的两个框是 左52×62 / 右57×74 —— 有 12px 的透视差,
  // 只取左边会让右端偏小。取平均(≈55×68) 居中更稳; 真要逐根贴合就等生成完再单根拖。
  const w=Math.max(4,((f[2]-f[0])+(l[2]-l[0]))/2);
  const y1=Math.round((f[1]+l[1])/2), y2=Math.round((f[3]+l[3])/2);
  const c0=(f[0]+f[2])/2, c1=(l[0]+l[2])/2, N=19;
  if(Math.abs(c1-c0)<N*2){msg('首尾中心只差 '+Math.round(Math.abs(c1-c0))+'px，撑不开 19 根',true);return;}
  const step=(c1-c0)/(N-1);
  const hw=Math.round(w)/2;
  boxes=[];
  for(let i=0;i<N;i++){
    const x0=Math.round(c0+step*i-hw);
    boxes.push([x0, Math.round(y1), x0+Math.round(w), Math.round(y2)]);
  }
  sel=-1; draw();
  msg('已按首尾中心等距生成 19 根 · 间距 '+step.toFixed(1)+'px · 宽 '+Math.round(w)+'px — 目检后逐根微调再保存');
};
$('b-echo').onclick=async()=>{
  // 📤 把当前框原样发到服务端 /tmp/gold_boxes_echo.json —— 框只在浏览器内存里, 不落盘我看不到
  if(!boxes.length){msg('还没有框：先拖或点自动找19根',true);return;}
  try{const r=await fetch('/station/gold/echo',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({boxes:boxes,note:'回显'})});
    const j=await r.json();
    msg(j.ok?('✓ '+j.msg+' · '+j.n+' 个框'):(j.msg||'回显失败'), !j.ok);}
  catch(e){msg('回显请求失败: '+e,true);}};
$('b-mode').onclick=()=>{
  MODE=(MODE==='draw')?'edit':'draw';
  $('b-mode').textContent=(MODE==='draw')?'✏️ 画框(拖=新建)':'🖐 拖框(点到框=移动)';
  cv.style.cursor='crosshair'; draw();
  msg(MODE==='draw'
    ? '✏️ 画框模式：拖哪里都是新建一个框，绝不会动到已有的框'
    : '🖐 拖框模式：鼠标点到框上才能移动/缩放');
};
$('b-clear').onclick=()=>{boxes=[];sel=-1;draw();msg('已清空（页面上，未保存）');};
$('b-save').onclick=async()=>{
  if(!boxes.length){msg('没有框：先拖框或自动找19根',true);return;}
  $('b-save').disabled=true;msg('保存中…');
  try{const r=await fetch('/station/gold/save',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({boxes:boxes,note:'原始图标注'})});
    const j=await r.json(); msg(j.ok?('✓ 已存入 YOLO 数据集: '+j.stem+'（'+j.n+' 个框, 会话 '+j.session+'）'):(j.msg||'保存失败'), !j.ok);
    if(j.ok) stats();}
  catch(e){msg('保存请求失败: '+e,true);} finally{$('b-save').disabled=false;}};
$('b-train').onclick=async()=>{
  if(!confirm('开始训练 YOLO？会先 build 数据集，再用 RTX 4060 跑 (默认 100 轮)。')) return;
  msg('正在启动训练…');
  try{const r=await fetch('/station/gold/train',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({epochs:100,imgsz:640})});
    const j=await r.json(); msg(j.ok?('🚀 训练已启动 pid '+j.pid+' · 名称 '+j.name):(j.msg||'启动失败'), !j.ok);
    stats();}
  catch(e){msg('训练请求失败: '+e,true);}};
async function stats(){
  try{const r=await fetch('/station/gold/stats?t='+Date.now());const j=await r.json();
    if(!j.ok){msg(j.msg||'统计失败',true);return;}
    $('h-samp').textContent='样本 '+j.samples+' · 类别 '+j.classes.join('/');
    $('h-wt').textContent='权重 '+(j.weights.length?(j.weights[0].name+' '+new Date(j.weights[0].mtime*1000).toLocaleString()):'无(未训练)');
    $('log').textContent=j.tail||'（还没有训练日志）';
    if(j.train&&j.train.running) msg('训练进行中 pid '+j.train.pid+' …');
  }catch(e){}}
$('b-stat').onclick=stats;
loadFrame(true); stats();
setInterval(()=>{ if(document.getElementById('log').textContent.includes('%')) stats(); }, 6000);
</script></html>"""


def _gold_annot_fetch(timeout=60):
    """从 10082 取一帧**原始图**(2448x2048), 转 RGB 存进内存(标注与保存用同一帧)。"""
    import urllib.request as _u
    r = _u.Request("http://192.168.23.23:10082/picture?kind=origin&grab=1",
                   headers={"User-Agent": "zmax-gold-annot"})
    raw = _u.urlopen(r, timeout=timeout).read()
    bgr = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if bgr is None:
        return None
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    with _GOLD_ANNOT_LOCK:
        _GOLD_ANNOT.update({"rgb": rgb, "ts": time.time(),
                            "dims": (rgb.shape[1], rgb.shape[0]), "src": "10082 origin"})
    return bgr


def _gold_annot_auto(bgr=None, live_band=True):
    """自动给一版 19 根框(人工再修): /region 条带 + 列剖面周期峰值 → 原图坐标框。

    live_band=False 时**不向 10082 问条带**, 改用图自身的行方差找条带 —— 离线跑历史图必须这样:
    原来无条件 `_gold_region_band(10082, max_age=0.5)`, 处理历史图时会拿到**当前实时帧**的条带坐标,
    用到历史图上就整片错位, 列剖面找不到峰 ⇒ 返回 0 框(实测 30 张历史图全 0, 而同一算法跑当前帧给 18 框)。
    """
    try:
        with _GOLD_ANNOT_LOCK:
            rgb = _GOLD_ANNOT.get("rgb")
        if bgr is None:
            if rgb is None:
                return {"ok": False, "msg": "还没有帧, 先取图"}
            bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        H, W = bgr.shape[:2]
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        rb = _gold_region_band(10082, max_age=0.5) if live_band else None
        if rb:
            y0, y1 = rb["y0"], rb["y1"]
            x0, x1 = rb["x0"], rb["x1"]
        else:
            rv = g.std(axis=1)
            ys = np.where(rv > np.percentile(rv, 70))[0]
            y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, 0, W
        band = g[y0:y1, x0:x1]
        # 先用自相关测出**真实手指周期**(实测 71px), 再用它去趋势 + 定最小间距:
        # 之前用固定 15px 去趋势 ⇒ 一根手指被判成左右两条边(间距 35px), 只覆盖半条 → 框全错。
        _cnt, _lag, _r, _sd = _gold_period_count(band.astype(np.uint8), expect=19)
        lag = float(_lag if _lag >= 20 else max(20, (x1 - x0) / 20.0))
        k = max(3, int(round(lag)))
        pr = band.mean(axis=0)
        pr = pr - np.convolve(pr, np.ones(k) / k, mode="same")
        thr = 0.30 * float(np.abs(pr).max() or 1.0)
        cand = [i for i in range(3, len(pr) - 3) if pr[i] > thr and pr[i] >= pr[i - 1] and pr[i] > pr[i + 1]]
        merged = []
        for i in cand:
            if not merged or i - merged[-1] >= 0.55 * lag:
                merged.append(i)
            elif pr[i] > pr[merged[-1]]:
                merged[-1] = i
        if len(merged) > 19:
            # 19 连窗口: 选间距最规整(方差最小)且峰值和最大的一段
            best = None
            for st in range(0, len(merged) - 19 + 1):
                seg = merged[st:st + 19]
                d = np.diff(seg)
                sc = d.std() - 1e-3 * float(sum(pr[i] for i in seg))
                if best is None or sc < best[0]:
                    best = (sc, seg)
            merged = best[1]
        merged = merged[:19] if len(merged) >= 19 else merged
        pitch = float(np.median(np.diff(merged))) if len(merged) > 1 else 60.0
        half = max(3.0, pitch * 0.30)
        boxes = [[int(max(0, x0 + x - half)), int(y0), int(min(W - 1, x0 + x + half)), int(y1)] for x in merged]
        return {"ok": True, "w": W, "h": H, "boxes": boxes, "n": len(boxes),
                "band": [int(x0), int(y0), int(x1), int(y1)], "pitch": round(pitch, 1),
                "rule": "/region 模板条带 + 列剖面周期峰值(取19)"}
    except Exception as e:                                                        # noqa: BLE001
        return {"ok": False, "msg": "自动找框失败: %s" % e}


def _gold_annot_save(boxes, note=""):
    """把当前帧 + 人工框存进 YOLO 标定数据集(类别 OPT_Gold)。"""
    try:
        import yolo_annot_dataset as _DS
        with _GOLD_ANNOT_LOCK:
            rgb = _GOLD_ANNOT.get("rgb")
            ts = _GOLD_ANNOT.get("ts") or time.time()
        if rgb is None:
            return {"ok": False, "msg": "还没有帧, 先取图再标"}
        if not boxes:
            return {"ok": False, "msg": "一个框都没有: 先拖框或点『自动找19根』"}
        bx = []
        for b in boxes:
            x1, y1, x2, y2 = [float(v) for v in b[:4]]
            bx.append((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2), "OPT_Gold"))
        rec = _DS.save_sample(_DS.ROOT_DEFAULT, rgb, bx,
                              device="10082-OPT-CC1-GG50",
                              src="原始图 2448x2048 (标注页 /station/gold)",
                              annotator="人工标注(/station/gold)", tag="gold_finger",
                              ts=ts, extra={"truth": {"fingers": len(bx), "note": note,
                                                      "exposure": "700us/16.38dB"}})
        return {"ok": True, "stem": rec["stem"], "session": rec["session"],
                "n": rec["n_boxes"], "image": os.path.basename(rec["image"])}
    except Exception as e:                                                        # noqa: BLE001
        return {"ok": False, "msg": "保存失败: %s" % e}


def _gold_annot_stats():
    try:
        import yolo_annot_dataset as _DS
        P = _DS.paths(_DS.ROOT_DEFAULT)
        n_img = 0
        sdir = P["sessions"]
        if os.path.isdir(sdir):
            for ses in os.listdir(sdir):
                f = os.path.join(sdir, ses, "frames")
                if os.path.isdir(f):
                    n_img += len([x for x in os.listdir(f) if x.lower().endswith((".jpg", ".png"))])
        wts = []
        for proj in ("outputs/yolo_annot", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "outputs/yolo_annot")):
            if os.path.isdir(proj):
                for t in os.listdir(proj):
                    wp = os.path.join(proj, t, "weights", "best.pt")
                    if os.path.isfile(wp):
                        wts.append({"name": t, "best": wp, "mtime": os.path.getmtime(wp)})
        wts.sort(key=lambda d: -d["mtime"])
        tk = _GOLD_TRAIN
        alive = False
        if tk.get("pid"):
            try:
                os.kill(int(tk["pid"]), 0)
                alive = True
            except Exception:
                alive = False
        tail = ""
        if os.path.isfile(tk["log"]):
            try:
                with open(tk["log"], "rb") as f:
                    f.seek(max(0, os.path.getsize(tk["log"]) - 4000))
                    tail = f.read().decode("utf-8", "replace")
            except Exception:
                tail = ""
        return {"ok": True, "samples": n_img, "classes": _DS.load_classes(_DS.ROOT_DEFAULT),
                "weights": wts[:3], "train": {"running": alive, "pid": tk.get("pid"),
                                              "name": tk.get("name"), "log": tk.get("log"),
                                              "started": tk.get("started")},
                "tail": tail[-1800:]}
    except Exception as e:                                                        # noqa: BLE001
        return {"ok": False, "msg": "统计失败: %s" % e}


def _gold_annot_train(epochs=100, imgsz=640, name=""):
    """后台启动训练: 先 --build 数据集, 再 yolo_annot_train.py --device 0 (RTX 4060)。"""
    try:
        tk = _GOLD_TRAIN
        if tk.get("pid"):
            try:
                os.kill(int(tk["pid"]), 0)
                return {"ok": False, "msg": "已经在训练中 (pid %s)" % tk["pid"]}
            except Exception:
                pass
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        py = os.path.join(root, "gui-venv311", "bin", "python")
        if not os.path.isfile(py):
            py = sys.executable
        nm = name or ("gold_" + time.strftime("%m%d_%H%M"))
        log = tk["log"]
        cmd = ("cd %s && %s tools/yolo_annot_dataset.py --build --check >%s 2>&1; "
               "%s tools/yolo_annot_train.py --epochs %d --imgsz %d --device 0 --name %s "
               "--detached >>%s 2>&1" % (root, py, log, py, int(epochs), int(imgsz), nm, log))
        pr = subprocess.Popen(["/bin/bash", "-lc", cmd], start_new_session=True,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=root)
        tk.update({"pid": pr.pid, "started": time.time(), "name": nm})
        return {"ok": True, "pid": pr.pid, "name": nm, "log": log, "epochs": int(epochs)}
    except Exception as e:                                                        # noqa: BLE001
        return {"ok": False, "msg": "启动训练失败: %s" % e}


def _gold_debug_frame_png():
    try:
        import urllib.request as _u
        _r = _u.Request("http://192.168.23.23:10082/picture?kind=origin&grab=1",
                        headers={"User-Agent": "zmax-debug"})
        _raw = _u.urlopen(_r, timeout=60).read()
        im = cv2.imdecode(np.frombuffer(_raw, np.uint8), cv2.IMREAD_COLOR)
        if im is None:
            return None
        H, W = im.shape[:2]
        out = im.copy()
        for x in range(0, W, 200):
            cv2.line(out, (x, 0), (x, H), (60, 60, 60), 1)
            cv2.putText(out, "x%d" % x, (x + 3, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
        for y in range(0, H, 200):
            cv2.line(out, (0, y), (W, y), (60, 60, 60), 1)
            cv2.putText(out, "y%d" % y, (3, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1, cv2.LINE_AA)
        # 当前自动框(绿) + 判定说明
        try:
            rw = _gold_row_auto(im)
        except Exception:
            rw = None
        if rw:
            cv2.rectangle(out, (rw["x0"], rw["y0"]), (rw["x1"], rw["y1"]), (0, 255, 0), 3)
            cv2.putText(out, "AUTO y=%d..%d r=%.2f pitch=%.0f" % (rw["y0"], rw["y1"], rw["r"], rw["pitch"]),
                        (rw["x0"] + 6, max(24, rw["y0"] - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2, cv2.LINE_AA)
        # 上半/中/下三段参考线(便于口头指位)
        for fy, lab in ((0.33, "上1/3"), (0.5, "中"), (0.66, "下2/3")):
            yy = int(H * fy)
            cv2.line(out, (0, yy), (W, yy), (255, 120, 0), 2)
            cv2.putText(out, lab, (W - 120, yy - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 120, 0), 2, cv2.LINE_AA)
        ok, buf = cv2.imencode(".png", out)
        return buf.tobytes() if ok else None
    except Exception:                                                             # noqa: BLE001
        return None


def _gold_debug_page():
    return """<!doctype html><meta charset="utf-8"><title>金手指取景调试</title>
<body style="margin:0;background:#111;color:#ddd;font:14px/1.6 system-ui">
<div style="padding:10px 14px">
<b>🧭 金手指取景调试</b> —— 整帧 + 200px 刻度 + 当前自动框(绿)。<br>
绿框 = 现在判据图裁的位置(如果不含金属片, 说明找错了)。<br>
<span style="color:#ffd166">请回我一句: 金属连接片那一横排在哪(例如「y1000 附近」「中线上方」「绿框下面一格」), 我按你指的坐标锁死。</span>
</div>
<img src="/gold_debug/frame.png" style="width:100%;display:block">
</body>"""


def _gold_row_auto(bgr, pad_frac: float = 0.25):
    """🔍 自动找**金属连接片那一横排**(老倪 2026-11-17: 「判据图需要你显示金属连接片」)。

    为什么不用 /region 的模板框: 实测同一帧 template 框落在 y=960~1036(模块外壳边),
    而真正的金属片排(等宽亮条 + 暗缝, 节距 50~70px)在 y≈1770~1850 —— 框错了地方
    ⇒ 判据图裁出来是一条没有金属片的边, 现场"看不到金手指"。

    判据 = 行带的 **列方向自相关峰(周期结构) × 对比度**, 两者都高才算数;
    找不到(score 低/对比低)就返回 None, 由调用方回落到旧口径(不硬编一条错的)。
    """
    try:
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32) if bgr.ndim == 3 else bgr.astype(np.float32)
        H, W = g.shape
        sc = min(1.0, 1200.0 / float(max(1, W)))
        small = cv2.resize(g, (int(W * sc), int(H * sc)), interpolation=cv2.INTER_AREA) if sc < 1.0 else g
        h, w = small.shape
        best = None
        for hh in (40, 50, 60, 70, 80, 90, 110, 130):
            if hh >= h:
                continue
            for y in range(int(h * 0.15), h - hh, max(6, hh // 8)):
                b = small[y:y + hh]
                pr = b.mean(axis=0)
                pr = pr - float(pr.mean())
                sd = float(pr.std())
                if sd < 6.0:
                    continue
                ac = np.correlate(pr, pr, "full")[len(pr) - 1:]
                ac = ac / (float(ac[0]) + 1e-9)
                lo = max(20, int(40 * sc))
                hi = min(len(ac) - 1, int(100 * sc))
                if hi <= lo:
                    continue
                seg = ac[lo:hi]
                lag = lo + int(np.argmax(seg))
                r = float(ac[lag])
                score = r * min(1.0, sd / 45.0)
                if best is None or score > best["score"]:
                    best = {"score": score, "y0": int(y / sc), "y1": int((y + hh) / sc),
                            "pitch": float(lag / sc), "r": r, "contrast": sd,
                            "mean": float(b.mean())}
        if best is None or best["r"] < 0.55 or best["contrast"] < 15.0:
            return None
        # 留一点上下余量(金属片上下沿), 但不吞进别的结构
        _pad = int((best["y1"] - best["y0"]) * float(pad_frac))
        y0 = max(0, best["y0"] - _pad)
        y1 = min(H, best["y1"] + _pad)
        # 横向: 只留"有成排亮条"的列跨度(左右各留 1%)
        band = g[y0:y1]
        colm = band.mean(axis=0)
        thr = float(np.median(colm))
        cols = np.where(colm > thr * 0.8)[0]
        x0 = int(cols[0]) if len(cols) else 0
        x1 = int(cols[-1]) + 1 if len(cols) else W
        mx = int((x1 - x0) * 0.01)
        x0 = max(0, x0 - mx)
        x1 = min(W, x1 + mx)
        best.update({"x0": x0, "x1": x1, "h": y1 - y0, "w": x1 - x0,
                     "rule": "列自相关周期(40~100px) × 对比度, 阈值 r≥0.55 & 对比≥15"})
        return best
    except Exception:                                                             # noqa: BLE001
        return None


_GOLD_REGION_CACHE = {}


def _gold_region_band(port, max_age=2.0):
    """从 10082 的 /region 取**模板匹配**给出的金手指条带 (bbox), 2 秒缓存。

    为什么以它为准(2026-11-17 实测): /region 的 bbox=[564,964,1455,76] 这一条,
    列剖面自相关 lag=71px、r=0.89 ⇒ 1455/71 ≈ 20 个周期 = 现场数到的 **19 根金手指**;
    而"按周期自相关自动找排"会挑到别处(lag=15px, 约 97 个周期), 那是噪声不是手指。
    """
    try:
        key = int(port or 0)
        c = _GOLD_REGION_CACHE.get(key)
        if c and (time.time() - c[0]) < max_age:
            return c[1]
        import urllib.request as _u
        r = _u.urlopen("http://192.168.23.23:10082/region", timeout=8)
        d = json.loads(r.read().decode("utf-8", "replace"))
        bb = ((d.get("region") or {}).get("bbox") or None)
        if not bb or len(bb) != 4:
            _GOLD_REGION_CACHE[key] = (time.time(), None)
            return None
        x, y, w, h = [int(v) for v in bb]
        out = {"x0": max(0, x), "y0": max(0, y), "x1": x + w, "y1": y + h,
               "angle": float((d.get("region") or {}).get("angle") or 0.0),
               "focus": float(d.get("focus") or 0.0), "src": "/region 模板框"}
        _GOLD_REGION_CACHE[key] = (time.time(), out)
        return out
    except Exception:                                                             # noqa: BLE001
        return None


def _gold_period_count(band, expect=19):
    """条带里"有几根手指": 列剖面自相关 → 周期 lag → 宽度/lag。返回 (根数, lag, r, std)。"""
    try:
        g = band if band.ndim == 2 else cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
        g = g.astype(np.float32)
        pr = g.mean(axis=0)
        pr = pr - float(pr.mean())
        sd = float(pr.std())
        if sd < 5.0:
            return (0, 0, 0.0, sd)
        ac = np.correlate(pr, pr, "full")[len(pr) - 1:]
        ac = ac / (float(ac[0]) + 1e-9)
        lo, hi = max(8, int(len(pr) / (expect * 3.5))), max(20, int(len(pr) / 4))
        hi = min(hi, len(ac) - 1)
        if hi <= lo:
            return (0, 0, 0.0, sd)
        lag = lo + int(np.argmax(ac[lo:hi]))
        return (int(round(len(pr) / max(1, lag))), int(lag), float(ac[lag]), sd)
    except Exception:                                                             # noqa: BLE001
        return (0, 0, 0.0, 0.0)


def _gold_natural_bgr(bgr, port=None):
    """取「原比例条带」的 BGR 版(判据图**同一裁剪口径**), 供透视矫正用; 不出条带返回 None。

    🔲 2026-10-12 新裁剪口径(老倪: 「上边和下面少了一小部分 / 为什么反而更模糊」):
      · 用 aoi_exposure_fix.gold_roi() 的**真实金手指 ROI**(边缘锚 + 金色证据向外扩; 产线帧 8 帧实测
        框完全一致、抖动 ≤1px) —— 旧口径(边缘密集带 + 上下 8 行)实测切掉真金手指, 且 x 取全宽
        (真金手指只占 ~65% 宽 ⇒ 37% 背景白占像素, 判据图被挤糊);
      · 帧间锁框 _gold_roi_hold() ⇒ 小抖动不跟, 画面不跳;
      · 找不到 ROI ⇒ 回落旧口径 clean_judge_frame(零回退风险)。"""
    try:
        from aoi_exposure_fix import gold_roi, clean_judge_frame
        # 🆕 2026-11-17 老倪「判据图需要你显示金属连接片」: 先用**周期结构**定位金属片那一横排
        #   (/region 的模板框实测落在模块外壳边 y≈960~1036, 裁出来根本没有金属片)。
        # ① 先按 /region 模板框(测得的 19 根手指就在这里) —— 并用"根数"做闸, 不符就换候选
        _rb = _gold_region_band(port)
        _cands = []
        if _rb:
            _h = max(8, _rb["y1"] - _rb["y0"])
            _pad = int(_h * 0.22)
            _cands.append(("region", max(0, _rb["y0"] - _pad), min(bgr.shape[0], _rb["y1"] + _pad),
                           _rb["x0"], _rb["x1"]))
        _row = _gold_row_auto(bgr)
        if _row is not None:
            _cands.append(("auto", _row["y0"], _row["y1"], _row["x0"], _row["x1"]))
        _best = None
        for _nm, _y0, _y1, _x0, _x1 in _cands:
            _cnt, _lag, _r, _sd = _gold_period_count(bgr[_y0:_y1, _x0:_x1])
            _err = abs(_cnt - 19) if _cnt else 99
            if _best is None or _err < _best[0]:
                _best = (_err, _nm, _y0, _y1, _x0, _x1, _cnt, _lag, _r)
        if _best is not None:
            _err, _nm, _y0, _y1, _x0, _x1, _cnt, _lag, _r = _best
            _band = bgr[_y0:_y1, _x0:_x1].copy()
            _band = _judge_level(_band)
            _GOLD_ROI_INFO[int(port or 0)] = {
                "src": "%s 条带(19 根闸)" % ("/region 模板框" if _nm == "region" else "周期自动找"),
                "y0": _y0, "y1": _y1, "x0": _x0, "x1": _x1,
                "fingers": _cnt, "period_px": _lag, "period_r": round(_r, 3),
                "expect": 19, "diff": _err, "level": "软件自动色阶(p2..p98, gamma0.9)"}
            return _band
        if False:
            _GOLD_ROI_INFO[int(port or 0)] = {"row_auto": _row,
                                              "src": "金属连接片排(列自相关周期×对比度)"}
            _band = bgr[_row["y0"]:_row["y1"], _row["x0"]:_row["x1"]].copy()
            # 硬件固定 700us ⇒ 片排偏暗, 判据图按片排自身分位提亮(不动曝光)
            _band = _judge_level(_band)
            _GOLD_ROI_INFO[int(port or 0)]["level"] = "软件自动色阶(p2..p98, gamma0.9)"
            return _band
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        roi, info = gold_roi(rgb)
        if roi is not None:
            roi = _gold_roi_hold(port, roi)
            x0, y0, x1, y1 = [int(v) for v in roi]
            _GOLD_ROI_INFO[int(port or 0)] = dict(info, held_box=[x0, y0, x1, y1])
            return bgr[y0:y1, x0:x1].copy()
        _GOLD_ROI_INFO[int(port or 0)] = {"fallback": "gold_roi 未检出", "info": info}
        _rgb, meta = clean_judge_frame(rgb, out=900, return_natural=True)
        nat = meta.get("natural") if isinstance(meta, dict) else None
        return None if nat is None else cv2.cvtColor(nat, cv2.COLOR_RGB2BGR)
    except Exception as e:                                                        # noqa: BLE001
        print("[aoi_gold] 取原比例条带失败: %s" % str(e)[:120], flush=True)
        return None
_AOI_AUTO_AT = {10082: 0.0, 10083: 0.0}   # 上次自动现拍的时刻(限流: 最快 30s 一次)
_AOI_AUTO_MIN_S = 60.0

# 🔴 2026-09-27 老倪: 「工位总览 10082 10083 通道不是实时的推流, 改成实时视频流」
#   实测事实(先量后改):
#     · OPT 相机**只在被触发拍照时**才更新内存里的图 —— 不触发时连读 3 次(隔 3s)指纹完全一样;
#     · 单张耗时: 10082 `GET /picture?kind=origin&grab=1` 实测 0.67~0.73s;
#       10083 `GET /picture?kind=crop&grab=1` ≈0.6s(class); 只读 /picture 是 8~11ms(拿旧图)。
#     ⇒ **硬件上限 ≈1.4~1.7 帧/秒**, 这是 OPT 相机取一张图的时间, 不是网络/代码的锅; 不可能到 25fps。
#   做法: 有人正在看这一格(MJPEG 客户端在取帧)时, 采集线程**每轮都带 grab 触发一帧并立刻取回**
#        = 顶到设备上限的连续流; 没人看就退回"只读不触发"的慢速 —— 不长时间占着产线相机。
#   心跳(时刻)而不用引用计数: 客户端被强杀也不会泄漏计数 ⇒ 不会永久顶着重拍相机。
_AOI_VIEW_TS = {}          # 帧槽名 → 最后一次被 MJPEG 客户端取帧的时刻
_AOI_LIVE_WIN_S = 8.0      # 心跳在这么多秒内 ⇒ 认为"有人在看", 走实时触发模式
# 🆕 2026-10-08 老倪: 「last_result 是不是调用 yolo 的结果? 在金手指和侧面检测的窗口增加这个按钮」
#   现场实测的真因: 只要有人看着那一格, 本服务推流端每轮都带 `&grab=1`(≈2 次/秒) 去抓产线相机;
#   而页面「🔍 请求检测」走 POST /capture_detect 也要独占同一台 OPT 相机(其 SDK 不支持并发抓图)
#   ⇒ **一边看画面一边点请求检测, 必回 500「图像抓取失败」**(直连工控机则成功) —— 按钮没坏, 是抢相机。
#   修法: 页面触发检测期间, 推流端只读内存帧、绝不 grab; 检测返回后再留一个收尾窗口才恢复。
#   注意: 只闸"推流端的 grab", 不闸 _aoi_capture/其它取图 —— 检测本身照常跑。
_AOI_DETECT_BUSY = {}      # port → 忙到什么时候(time.time() 秒)
_AOI_DETECT_WIN_S = 30.0   # 进门就占住: 覆盖 POST 往返(含冷启重连相机)
_AOI_DETECT_TAIL_S = 4.0   # 出门留的尾巴: 给相机 SDK 一个干净收尾窗口


def _aoi_busy(port) -> bool:
    try:
        return float(_AOI_DETECT_BUSY.get(int(port), 0.0)) > time.time()
    except Exception:                                                        # noqa: BLE001
        return False


def _aoi_busy_enter(port) -> None:
    try:
        _AOI_DETECT_BUSY[int(port)] = time.time() + _AOI_DETECT_WIN_S
    except Exception:                                                        # noqa: BLE001
        pass


def _aoi_busy_release(port) -> None:
    try:
        _AOI_DETECT_BUSY[int(port)] = time.time() + _AOI_DETECT_TAIL_S
    except Exception:                                                        # noqa: BLE001
        pass


# 🔴 2026-11-10 实测事故: 10083 的 `GET /picture?grab=1` 在对端相机卡住时**一个字节都不回**,
#   而 urlopen(timeout=) 只管单次 recv ⇒ 8791 的 aoi-surface 线程在 getresponse 里挂了 2396s(40 分钟),
#   页面那格一直显示旧帧, 服务本身却健康(py-spy 才看出来)。两条处置:
#   ① 取图改成**整体墙钟超时**(工作线程 + join), 超时就抛掉这次请求, worker 继续跑下一轮;
#   ② 连续卡死进**冷却**(这段时间只读内存帧, 不再 grab), 免得每轮都挂一个孤儿线程去撞同一台卡死的相机。
_AOI_FETCH_STUCK = {}       # port → 冷却到期时刻
_AOI_STUCK_COOL_S = 30.0    # 卡死一次冷却多久
_AOI_GET_TOTAL_S = 8.0      # 单次取图整体上限(含等首字节 + 读完 body)


def _aoi_fetch_stuck(port) -> bool:
    try:
        return float(_AOI_FETCH_STUCK.get(int(port), 0.0)) > time.time()
    except Exception:                                                        # noqa: BLE001
        return False


def _http_get_bounded(url, total_s=None, headers=None):
    """整体墙钟超时的 HTTP GET → (code, raw, err, hdrs)。

    code=0 = 没拿到响应(超时/连不上)。HTTPError 也照实回 code + body 前 400B,
    这样 404 判"老版没有该路由"的逻辑不用改。
    """
    _total = float(total_s or _AOI_GET_TOTAL_S)
    box = {}

    def _run():
        try:
            req = urllib.request.Request(url, headers=headers or {"User-Agent": "zmax-station"})
            with urllib.request.urlopen(req, timeout=_total) as r:
                box["code"] = r.status
                box["hdrs"] = dict(r.headers or {})
                box["raw"] = r.read()
        except urllib.error.HTTPError as e:
            box["code"] = e.code
            try:
                box["raw"] = e.read()[:400]
            except Exception:                                                # noqa: BLE001
                box["raw"] = b""
            try:
                box["hdrs"] = dict(e.headers or {})
            except Exception:                                                # noqa: BLE001
                box["hdrs"] = {}
        except Exception as e:                                               # noqa: BLE001
            box["err"] = str(e)[:140]

    th = threading.Thread(target=_run, daemon=True, name="aoi-get")
    th.start()
    th.join(_total)
    if th.is_alive():
        return 0, b"", "整体超时 %.0fs (对端卡死, 本次已放弃; 不会拖住 worker)" % _total, {}
    return int(box.get("code") or 0), box.get("raw") or b"", box.get("err") or "", box.get("hdrs") or {}


# 🎛 按点位切曝光 (老倪 2026-10-08: 「按点位切曝光」)
#   实测(2026-10-08 21:16, 零重启): 工控机 /param 的**实时写入是有效的** —— 自动曝光关掉之后,
#   POST /param?exposure=40000 回 applied{ok:True} 且**下一帧 p50 33→67**(正中标定值 63 附近)。
#   程序注释里"采集过程中写曝光必失败"是**自动曝光还开着**那天的旧观察(那时任何写入都 rv=100100010)
#   ⇒ 不必重启服务、不必动产线程序, 本服务转发即可实现"按点位切曝光"。
#   ⚠️ 档位只放**现场实测过**的值; 未知档位会被拒(不乱写相机参数)。
AOI_EXPOSURE_PROFILES = {
    "pt1": {"exposure": 20000, "gain": 8, "desc": "金手指点1(正面; 产线已验收的档, 前视 p50≈63)"},
    "pt2": {"exposure": 40000, "gain": 8, "desc": "金手指点2(背面; 实测 20000 时 p50=33 太暗, 40000 → p50=67)"},
}


# 🔴 2026-10-08 现场「判据图还是总变」的根因(之一, 但是压死的那根): 按点位切档**不持久** ——
#   10082 一重启(部署/异常/人工)取像参数就打回程序默认 20000, 而点2(背面)在 20000 下太暗 ⇒
#   行带在"齿排 y≈990-1039"与"下方焊死亮面 y→1469"之间乱跳 ⇒ 判据图整幅换区域 = 老倪看到的"总变"。
#   实测: 20000 下 10 帧 kept_rows 在 1039/1469/1199 跳、帧间差异 55.6%/30.3%; 切 40000 后恒 [990,1039]、差异 1~12%。
#   ⇒ 档位落盘, 重启后自动复原(_restore_cam_param)。
_AOI_PARAM_PERSIST = os.path.expanduser("~/zmax/zmax_data/aoi_v4/cam_param_persist.json")


def _persist_cam_param(port, exposure, gain, profile, why):
    """把**已生效**的取像档位落盘(供重启后复原)。落盘失败不影响本次生效。"""
    try:
        import json as _json
        d = {}
        if os.path.exists(_AOI_PARAM_PERSIST):
            try:
                d = _json.load(open(_AOI_PARAM_PERSIST, encoding="utf-8")) or {}
            except Exception:
                d = {}
        d[str(int(port))] = {"exposure_us": exposure, "gain_db": gain, "profile": profile,
                             "src": why, "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
        os.makedirs(os.path.dirname(_AOI_PARAM_PERSIST), exist_ok=True)
        _json.dump(d, open(_AOI_PARAM_PERSIST, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    except Exception as e:
        print("[aoi] 档位落盘失败(不影响本次生效): %r" % (e,))


def _restore_cam_param(port: int = 10082) -> dict:
    """重启后把上次落盘的档位补回去(部署器 ⑤b / 启动时调用)。**不假装成功**, 如实回执。"""
    try:
        import json as _json
        import urllib.request as _ur
        e = (_json.load(open(_AOI_PARAM_PERSIST, encoding="utf-8")) or {}).get(str(int(port))) or {}
        q = []
        if e.get("exposure_us"):
            q.append("exposure=%g" % e["exposure_us"])
        if e.get("gain_db"):
            q.append("gain=%g" % e["gain_db"])
        if not q:
            return {"ok": False, "msg": "没有落盘的档位(port=%d)" % int(port)}
        with _ur.urlopen("http://" + _AOI_HOST + ":%d/param?%s" % (int(port), "&".join(q)), timeout=15) as r:
            d = _json.loads(r.read().decode("utf-8", "ignore"))
        return {"ok": bool(d.get("ok")), "port": int(port), "restored": e, "applied": d.get("applied"), "now": d.get("now")}
    except Exception as e:
        return {"ok": False, "msg": repr(e)}


def _aoi_param(port: int = 10082, profile=None, exposure=None, gain=None, why: str = "页面") -> dict:
    """把取像参数(曝光/增益)转发到工控机 `GET/POST /param`。

    只动相机**采集参数**, 不动裁剪/判据/模型口径。profile 见 AOI_EXPOSURE_PROFILES;
    也可直接给 exposure=/gain= 覆盖(自定义档)。**不假装成功**: 回执如实带 applied/now。
    """
    import json as _json
    import urllib.request as _ur
    _pf = str(profile or "").strip().lower()
    prof = AOI_EXPOSURE_PROFILES.get(_pf)
    if _pf and not prof and exposure in (None, "") and gain in (None, ""):
        return {"ok": False, "code": 400, "msg": "未知曝光档 %r, 可选: %s"
                % (_pf, ", ".join(sorted(AOI_EXPOSURE_PROFILES)))}
    try:
        ex = float(exposure) if exposure not in (None, "") else float((prof or {}).get("exposure") or 0)
        gn = float(gain) if gain not in (None, "") else float((prof or {}).get("gain") or 0)
    except (TypeError, ValueError):
        return {"ok": False, "code": 400, "msg": "exposure/gain 不是数字"}
    q = []
    if ex:
        q.append("exposure=%g" % ex)
    if gn:
        q.append("gain=%g" % gn)
    if not q:
        return {"ok": False, "code": 400, "msg": "没有要写的参数(给 profile 或 exposure/gain)"}
    try:
        with _ur.urlopen("http://" + _AOI_HOST + ":%d/param?%s" % (int(port), "&".join(q)), timeout=15) as r:
            d = _json.loads(r.read().decode("utf-8", "ignore"))
        ok = bool(d.get("ok"))
        if ok:
            _persist_cam_param(int(port), ex, gn, _pf, why)      # 落盘 ⇒ 重启后能自动复原
        return {"ok": ok, "port": int(port), "profile": _pf, "src": why,
                "want": {"exposure_us": ex, "gain_db": gn}, "applied": d.get("applied"), "now": d.get("now"),
                "msg": ("切换曝光档 %s: 曝光 %gus · 增益 %.1fdB(%s) —— 实测实时生效, 不用重启"
                        % (_pf or "自定义", ex, gn, (prof or {}).get("desc") or why)) if ok
                       else ("工控机拒绝写入: %s" % str(d)[:150])}
    except Exception as e:                                                          # noqa: BLE001
        return {"ok": False, "port": int(port), "msg": "转发 /param 失败: %s" % str(e)[:150]}


def _tcp_pose_mm() -> dict:
    """当前 TCP 位姿(mm) —— 读控制器落盘的 tcp_out/latest.json(米)。

    页面点「位姿调整」时不该自己拼位姿: 位姿真值只有一处(控制器 → latest.json),
    多一个来源就多一个能对不上的地方。读不到就返回 {}, 让 /guide_pose 自己降级
    (它拿不到 pose 时只报 off_px, 不返回 pose_target)。
    """
    import json as _json
    for _p in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "zmax_data",
                            "rokae_sdk", "tcp_out", "latest.json"),
               "/home/ubuntu/zmax/zmax_data/rokae_sdk/tcp_out/latest.json"):
        try:
            with open(_p, "r", encoding="utf-8") as _f:
                _d = _json.load(_f)
            _x, _y, _z = float(_d["x"]), float(_d["y"]), float(_d["z"])
            return {"x": round(_x * 1000.0, 3), "y": round(_y * 1000.0, 3), "z": round(_z * 1000.0, 3)}
        except Exception:                                                        # noqa: BLE001
            continue
    return {}


def _aoi_guide(port: int = 10082, pose: dict = None, axis: str = "Y",
               target_px: float = 0.0, max_step_mm: float = 8.0) -> dict:
    """🎯 AOI 位姿调整 —— 转发工控机 POST /guide_pose, 把"偏多少 / 该走多少"取回来。

    老倪(2026-11-18): 「金手指检测 有位姿调整的服务, 能用么? 增加位姿调整按钮,
    同理表面检测也要增加, 要有发出位姿的服务」。

    链路: 本服务 POST /api/aoi/guide?port=10082
          → 工控机 POST /guide_pose {pose, axis, target_px, max_step_mm}
          → 工控机抓一帧、定位 19 根、与画面中心比、按 k_mm_px/axis_sign 算 d_mm
          → 返回 {gold:{n,center_px,off_px,pitch_px}, guide:{act,d_mm,pose_target}, converged}

    ⚠️ 本函数**只取位姿, 不下发任何运动**。真要让机器人动, 由调用方拿 pose_target/d_mm
       另行触发(轨迹通道在 8797), 两者刻意分开 —— 取数与动臂不能绑在一个按钮里。
    """
    import json as _json
    import urllib.request as _ur
    _aoi_busy_enter(port)          # 与 detect 共用忙标记: 推流端在此期间不许抢相机
    out = {"ok": False, "port": port, "cmd": "POST /guide_pose"}
    _body = {"pose": pose or {}, "axis": str(axis or "Y").upper(), "mode": "auto",
             "target_px": float(target_px or 0.0), "max_step_mm": float(max_step_mm or 8.0)}
    try:
        req = _ur.Request("http://" + _AOI_HOST + ":%d/guide_pose" % int(port),
                          data=_json.dumps(_body).encode("utf-8"), method="POST",
                          headers={"Content-Type": "application/json"})
        with _ur.urlopen(req, timeout=60) as r:
            _d = _json.loads(r.read().decode("utf-8", "ignore") or "{}")
        out.update(_d)
        out["ok"] = bool(_d.get("ok"))
        out["request"] = _body
    except Exception as e:                                                       # noqa: BLE001
        _code = getattr(e, "code", None)
        out["err"] = "%s%s" % ("HTTP %s: " % _code if _code else "", str(e)[:200])
    finally:
        _aoi_busy_release(port)
    return out


def _aoi_guide_move(port: int = 10082, max_step_mm: float = 5.0, speed: float = 5.0,
                    dry: bool = False) -> dict:
    """🎯 位姿调整 → **真机移动** (老倪 2026-11-18「位姿调整, 机器人可以动了」)

    三段式, 每段都留证:
      ① 取位姿   _aoi_guide() → off_px / d_mm / axis      (相机抓帧, 不动臂)
      ② 下发     8797 POST /api/arm/move_rel {dy:d_mm}     (笛卡尔平移, 姿态不变)
      ③ 回读     再取一次位姿, 报移动后的 off_px            (证明真的挪了, 不是发了就算)

    刻意做成独立接口、不塞进 /api/aoi/guide:
      取数是只读动作, 移动是不可逆动作。混在一个按钮里, 出问题时无法判断
      "是它动了" 还是 "只是取了个数", 现场就不敢点。

    方向由标定决定: gold_guide_calib.json 的 axis_sign=+1 ⇒ d_mm 为正就是 base Y 正向。
    单次位移在 8797 侧还有 8mm 闸、sdk_ctl.py 侧 5mm/50mm 闸, 这里再叠 max_step_mm。
    """
    import json as _json
    import urllib.request as _ur
    out = {"ok": False, "port": port, "stage": "init"}
    # ① 取位姿
    g = _aoi_guide(port=port)
    out["guide_before"] = {"ok": g.get("ok"), "gold": g.get("gold"), "guide": g.get("guide")}
    if not g.get("ok"):
        out["stage"] = "guide"
        out["err"] = "取位姿失败: %s" % (g.get("err") or (g.get("diag") or {}).get("err") or "unknown")
        return out
    gd = g.get("guide") or {}
    axis = str(gd.get("axis") or "Y").upper()
    if gd.get("act") != "move":
        out.update({"ok": True, "stage": "hold", "moved": False,
                    "note": gd.get("note") or "已居中, 不动"})
        return out
    try:
        d_mm = float(gd.get("d_mm") or 0.0)
    except (TypeError, ValueError):
        out.update({"stage": "parse", "err": "d_mm 不是数字: %r" % gd.get("d_mm")})
        return out
    d_clip = max(-abs(max_step_mm), min(abs(max_step_mm), d_mm))
    out["plan"] = {"axis": axis, "d_mm_raw": round(d_mm, 3), "d_mm_sent": round(d_clip, 3),
                   "clipped": abs(d_clip - d_mm) > 1e-6, "max_step_mm": max_step_mm,
                   "speed_mm_s": speed, "dry": bool(dry)}
    if not d_clip:
        out.update({"ok": True, "stage": "noop", "moved": False, "note": "位移为 0"})
        return out
    # ② 下发——只允许单轴(与标定口径一致, 不擅自加 Z/姿态补偿)
    _payload = {"speed": float(speed), "max_mm": float(abs(max_step_mm) + 0.01), "dry": bool(dry)}
    if axis == "Y":
        _payload["dy"] = d_clip
    elif axis == "X":
        _payload["dx"] = d_clip
    elif axis == "Z":
        _payload["dz"] = d_clip
    else:
        out.update({"stage": "axis", "err": "轴 %s 不支持(只认 X/Y/Z)" % axis})
        return out
    out["stage"] = "move"
    try:
        req = _ur.Request("http://127.0.0.1:8797/api/arm/move_rel",
                          data=_json.dumps(_payload).encode("utf-8"), method="POST",
                          headers={"Content-Type": "application/json"})
        with _ur.urlopen(req, timeout=140) as r:
            _mv = _json.loads(r.read().decode("utf-8", "ignore") or "{}")
    except Exception as e:                                                       # noqa: BLE001
        out["err"] = "下发失败: %s" % str(e)[:200]
        return out
    out["move"] = _mv
    if not _mv.get("ok"):
        out["stage"] = "move"
        out["err"] = _mv.get("err") or _mv.get("stage") or "8797 拒绝"
        return out
    if dry:
        out.update({"ok": True, "stage": "dry", "moved": False, "note": "dry: 未真动"})
        return out
    # ③ 回读: 再取一次位姿, 用 off_px 证明真的挪了
    time.sleep(0.8)
    g2 = _aoi_guide(port=port)
    out["guide_after"] = {"ok": g2.get("ok"), "gold": g2.get("gold"), "guide": g2.get("guide")}
    _off1 = ((g.get("gold") or {}).get("off_px"))
    _off2 = ((g2.get("gold") or {}).get("off_px"))
    out.update({"ok": True, "stage": "done", "moved": True,
                "off_px_before": _off1, "off_px_after": _off2})
    if _off1 is not None and _off2 is not None:
        out["off_px_delta"] = round(float(_off2) - float(_off1), 1)
        out["k_mm_px_effective"] = (round(abs(float(d_clip) / (float(_off2) - float(_off1))), 6)
                                    if abs(float(_off2) - float(_off1)) > 0.5 else None)
    return out


GOLD_DEFECT_URL = os.environ.get("ZMAX_GOLD_DEFECT_URL", "http://192.168.23.70:8821")

def _gold_true_verdict(lr):
    """从 10082 /last_result 合成**真判决**(不信 finger_det.verdict)。

    背景: 工控机 GF19_ON=0 ⇒ finger_det 那路永远 verdict=OK / n=0 / off=true。
    但 fingers 那路是活的: 每根给出 S(饱和)/V(亮度)/grad(梯度) 与 flag。
    判据(实测标定, 2026-11-27):
      · flag 含 DARK   ⇒ 该根暗(氧化倾向)
      · flag 含 SMOOTH ⇒ 该根无梯度(划伤/镀层缺失趋向平滑)
      · 或 fingers.bad 里点名
    只要有一根被判, 整体就是 NG —— 老倪的原话: 「现在就是有缺陷的状态，你要检查出来」。
    """
    if not isinstance(lr, dict):
        return None
    fs = lr.get("fingers") or {}
    arr = fs.get("fingers") or []
    bad = list(fs.get("bad") or [])
    if not arr:
        return None
    vs = [float(f.get("V") or 0) for f in arr]
    v_med = sorted(vs)[len(vs) // 2] if vs else 0.0
    ng = []
    for f in arr:
        k = f.get("k")
        flag = f.get("flag") or []
        v = float(f.get("V") or 0)
        if k in bad or "DARK" in flag or "SMOOTH" in flag:
            ng.append(int(k) if k is not None else -1)
        elif v_med > 0 and v < v_med * 0.70:            # 比中位亮度暗 30% 以上也算
            ng.append(int(k) if k is not None else -1)
    ng = sorted(set(x for x in ng if x > 0))
    fd = lr.get("finger_det") or {}
    return {
        "verdict": "NG" if ng else "OK",
        "ng": ng,
        "n": len(arr),
        "n_ng": len(ng),
        "v_median": round(v_med, 1),
        "relied_on": "fingers(bad/flag/V-drop)",
        "ignored": {"finger_det.verdict": fd.get("verdict"), "off": fd.get("off"),
                    "note": fd.get("note"), "why": "GF19_ON=0 时这一路恒 OK, 不可信"},
    }


_GOLD_GEO = {"mod": None, "err": ""}


def _gold_geometry_of(strip_bgr):
    """调 tools/gold_geometry_probe.probe() —— 尺寸/面积/节距 + QSFP 几何合规。"""
    if _GOLD_GEO["mod"] is None:
        try:
            import sys as _sys
            _tdir = os.path.join(_REPO_ROOT, "tools")
            if _tdir not in _sys.path:
                _sys.path.insert(0, _tdir)
            import gold_geometry_probe as _gp
            _GOLD_GEO["mod"] = _gp
        except Exception as e:                                         # noqa: BLE001
            _GOLD_GEO["err"] = str(e)[:160]
            raise
    r = _GOLD_GEO["mod"].probe(strip_bgr)
    # 精简: 只回执汇总 + 逐根, 不带冗余
    return {"ok": True, "n": r.get("n"), "px_per_mm": r.get("px_per_mm"),
            "pitch_mm": r.get("pitch_mm"), "w_mm": r.get("w_mm"),
            "h_mm": r.get("h_mm"), "area_mm2": r.get("area_mm2"), "duty": r.get("duty"),
            "geometry_ok": r.get("geometry_ok"), "violations": r.get("violations") or [],
            "area_suspect": r.get("area_suspect") or [],
            "rects": [{k: x.get(k) for k in ("i", "w_mm", "h_mm", "area_mm2", "pitch_mm")}
                      for x in (r.get("rects") or [])]}



def _gold_defect_check(timeout: float = 30.0) -> dict:
    """段级缺陷判定: 抓原图 → 按 /region 裁条带 → 550C:8821/predict_tiles。

    2026-11-27 现场: 「AOI检测, 每次请求, 要回实际的结果」。
    工控机那套 YOLO 是加密的、给的是"判决/缺陷数", 我们改不了它;
    这里补一路**我们自训的 gold_defect 模型**(19 根逐根 OK/NG), 作为可解释的第二意见:
    返回里带每根的序号/置信度, 页面能把"哪几根 NG"直接标出来。
    模型限制(见数据集 README): 单工件 19 样本 + 增强, 只用于跑通闭环。
    """
    try:
        import base64 as _b64
        import urllib.request as _u
        import cv2 as _cv
        import numpy as _np
        q, wh = _gold_region()
        if not q:
            return {"ok": False, "err": "取不到 /region 四边形"}
        with _u.urlopen("http://" + _AOI_HOST + ":10082/picture?kind=origin&grab=1", timeout=12) as r:
            o = _cv.imdecode(_np.frombuffer(r.read(), _np.uint8), _cv.IMREAD_COLOR)
        if o is None:
            return {"ok": False, "err": "原图解码失败"}
        ow, oh = int(round(wh[0])), int(round(wh[1]))
        M = _cv.getPerspectiveTransform(_np.float32(q),
                                        _np.float32([[0, 0], [ow - 1, 0], [ow - 1, oh - 1], [0, oh - 1]]))
        strip = _cv.warpPerspective(o, M, (ow, oh), flags=_cv.INTER_LINEAR,
                                    borderMode=_cv.BORDER_REPLICATE)
        ok, buf = _cv.imencode(".jpg", strip, [int(_cv.IMWRITE_JPEG_QUALITY), 95])
        if not ok:
            return {"ok": False, "err": "条带编码失败"}
        payload = json.dumps({"b64": _b64.b64encode(buf.tobytes()).decode(), "n": 19}).encode("utf-8")
        req = _u.Request(GOLD_DEFECT_URL + "/predict_tiles", data=payload, method="POST",
                         headers={"Content-Type": "application/json"})
        with _u.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        d["src"] = GOLD_DEFECT_URL
        # ⚖️ 真判决合成(与 YOLO 并列, 两条独立证据)
        try:
            _lr = d.get("last_result") or {}
            _tv = _gold_true_verdict(_lr)
            if _tv:
                d["true_verdict"] = _tv
        except Exception as _te:                                       # noqa: BLE001
            d["true_verdict"] = {"err": str(_te)[:100]}
        # 📐 2026-11-27: 同一张条带顺手做几何测量(19 个矩形的长/宽/面积/节距/合规),
        #    几何与 YOLO 是两条独立证据: 一个看"形状对不对", 一个看"表面脏不脏"。
        try:
            d["geometry"] = _gold_geometry_of(strip)
        except Exception as _ge:                                       # noqa: BLE001
            d["geometry"] = {"ok": False, "err": str(_ge)[:120]}
        return d
    except Exception as e:                                             # noqa: BLE001
        return {"ok": False, "err": str(e)[:160], "src": GOLD_DEFECT_URL}


def _arch_status() -> dict:
    """架构窗口(L2→L5)的实时状态聚合。

    2026-11-27: 架构窗口不能只写静态文字 —— 每层都要有**当前实测值**, 否则看不出系统是不是活的。
    L2 执行: 手臂位姿流是否在更新 / 授权窗
    L3 感知: AOI 两路的 fps
    L4 世界模型: 550C 的采集提交数 / 训练队列 / 3DGS 高斯数与帧率
    L5 规划: 授权模式(window/debug)与剩余
    """
    import urllib.request as _u
    out = {"ts": time.time()}
    # L2: 直接读本服务的 /pose(真值源, 由 8797 提供)
    try:
        with _u.urlopen("http://127.0.0.1:8793/pose", timeout=2.5) as r:
            _p = json.loads(r.read().decode("utf-8", "ignore"))
        out["l2"] = {"arm_online": not bool(_p.get("stale")),
                      "pose_age_s": _p.get("age_s")}
    except Exception:
        out["l2"] = {"arm_online": None}
    try:
        import ctl_auth as _ca
        a = _ca.info()
        out["l5"] = {"armed": bool(a.get("armed")), "mode": a.get("mode"),
                     "left_s": round(float(a.get("left_s") or 0), 1),
                     "ip": a.get("ip")}
        out["l2"]["armed"] = bool(a.get("armed"))
    except Exception:
        out["l5"] = {}
    # L3: AOI fps 来自本服务 /stats
    try:
        with _u.urlopen("http://127.0.0.1:8793/stats", timeout=2.5) as r:
            s2 = json.loads(r.read().decode("utf-8", "ignore"))
        out["l3"] = {"aoi_gold_fps": round(float((s2.get("aoi_gold") or {}).get("fps") or 0), 2),
                     "aoi_surface_fps": round(float((s2.get("aoi_surface") or {}).get("fps") or 0), 2)}
    except Exception:
        out["l3"] = {}
    # L4: 550C 三路
    l4 = {}
    for key, url in (("autocap", "http://192.168.23.70:8806/health"),
                     ("train", "http://192.168.23.70:8814/health"),
                     ("gs", "http://192.168.23.70:8816/health")):
        try:
            with _u.urlopen(url, timeout=3.0) as r:
                d = json.loads(r.read().decode("utf-8", "ignore"))
            if key == "autocap":
                l4["autocap_trains"] = d.get("trains_submitted")
                l4["autocap_session"] = (d.get("cur") or {}).get("id")
            elif key == "train":
                l4["train_jobs"] = len(d.get("jobs") or []) if isinstance(d.get("jobs"), list) else d.get("jobs")
                l4["train_busy"] = bool(d.get("busy"))
                l4["gpu"] = d.get("gpu")
            else:
                l4["gs_gaussians"] = d.get("gaussians")
                l4["gs_fps"] = d.get("fps")
        except Exception:
            pass
    out["l4"] = l4
    return out


def _aoi_detect(port: int = 10082, wait_s: float = 4.0) -> dict:
    """触发工控机产线正常检测命令 POST /capture_detect, 并把判决取回来。

    2026-09-28 老倪: 「增加一个请求按钮, 发出正常的检测命令, 工控机本地也可以保存图片」
      · `/capture_detect` = 产线**正常检测那条命令**(相机拍照 + 后台 YOLO), 不是我们自造的接口;
      · 工控机自己会落盘 incoming 原图(回执/判决里的 saved_incoming, 实测
        `D:\AOI_images\gf\incoming\20260928_090231_003.png`) ⇒ "本地保存图片"这一条由它保证;
      · 拍照+推理约 1.5~2s, 这里等 wait_s 再读 /last_result(读不到也如实说, 不编判决)。
    """
    import json as _json
    import urllib.request as _ur
    # 🆕 2026-09-30: 表面(housing)单帧推理实测 ~7.8s, 金手指 ~1.6s ⇒ 等待时间分开, 免得一上来就报"还没出结果"
    if float(wait_s) == 4.0 and int(port) == 10083:
        wait_s = 13.0
    _aoi_busy_enter(port)      # 🔴 先占住: 本服务推流端在检测期间不许再 grab 相机(见 _aoi_busy 注释)
    out = {"ok": False, "port": port, "cmd": "POST /capture_detect"}
    # 🆕 2026-09-30 修「点了请求检测却报上一帧」: 先记下**点之前**的检测序号, POST 之后必须等到序号变了,
    #   才算"这一次"的结果。否则表面推理 8.9s、等待到点没等到 ⇒ 页面把上一次(可能几分钟前)的判决当本次报出来。
    _n0 = None
    try:
        with _ur.urlopen("http://" + _AOI_HOST + ":%d/last_result" % int(port), timeout=8) as _r0:
            _n0 = _json.loads(_r0.read().decode("utf-8", "ignore")).get("n")
    except Exception:                                                             # noqa: BLE001
        _n0 = None
    out["n_before"] = _n0
    try:
        req = _ur.Request("http://" + _AOI_HOST + ":%d/capture_detect" % port, data=b"", method="POST")
        with _ur.urlopen(req, timeout=60) as r:
            out["capture"] = _json.loads(r.read().decode("utf-8", "ignore"))
        out["ok"] = True
    except Exception as e:                                                        # noqa: BLE001
        out["err"] = "触发检测失败: %s" % str(e)[:180]
        _aoi_busy_release(port)
        return out
    try:
        _dl = time.monotonic() + max(0.0, float(wait_s))
        d, _fresh = None, False
        _slept = False
        _last_code = None
        while True:
            if _slept:
                time.sleep(0.6)
            _slept = True
            try:
                with _ur.urlopen("http://" + _AOI_HOST + ":%d/last_result" % port, timeout=20) as r:
                    d = _json.loads(r.read().decode("utf-8", "ignore"))
                _last_code = 200
            except Exception as _e1:                                              # noqa: BLE001
                _last_code = getattr(_e1, "code", None)
                if _last_code not in (404, 500, 502, 503):
                    raise
                d = None        # 工控机还没有任何结果(冷启后第一次) ⇒ 继续等, 不当失败
            if d and d.get("n") is not None and (out["n_before"] is None or d.get("n") != out["n_before"]):
                _fresh = True
                break
            if time.monotonic() >= _dl:
                break
        if d:
            out["last_result"] = d
            out["fresh"] = bool(_fresh)
            out["saved_locally"] = d.get("saved_incoming") or ""
            if _fresh:
                out["msg"] = ("✅ 检测完成: 判决 %s · 缺陷 %s 处 · 用时 %sms · 工控机本地存图 %s"
                              % (d.get("verdict"), d.get("count"), d.get("ms"),
                                 d.get("saved_incoming") or "(未返回路径)"))
            else:
                out["msg"] = ("⚠️ 这一次还没出结果(检测仍在跑, 过几秒点「🧾 最后结果」) —— 下面是**上一次**(序号 %s): "
                              "判决 %s · 缺陷 %s 处 · 用时 %sms"
                              % (d.get("n"), d.get("verdict"), d.get("count"), d.get("ms")))
        else:
            out["fresh"] = False
            out["msg"] = ("⚠️ 工控机还没出结果(HTTP %s, 冷启动第一次检测要等模型加载完): 过几秒点「🧾 最后结果」"
                          % (_last_code or "?"))
    except Exception as e:                                                        # noqa: BLE001
        out["err2"] = "取判决失败(检测可能仍在跑, 稍后看判决格): %s" % str(e)[:150]
    # 🧪 我们自训的段级缺陷判定(19 根逐根), 作为可解释的第二意见 —— 失败不影响工控机判决
    if int(port) == 10082:
        try:
            out["defect_check"] = _gold_defect_check()
        except Exception as _e3:                                       # noqa: BLE001
            out["defect_check"] = {"ok": False, "err": str(_e3)[:120]}
        # ⚖️ 2026-11-27 老倪「这是金手指检测 request 的反馈么？不是标出氧化了么？msg 要返回真实值」——
        #   capture.msg="success" 只是**工控机命令执行成功**, 不是检测判定;
        #   而 /last_result 的 finger_det.verdict 在 GF19_ON=0 时恒为 OK(off=true, n=0), 也不可信。
        #   真判决 = fingers 那一路(逐根 S/V/grad + flag) 合成, 与自训 YOLO 并列两条独立证据。
        try:
            out["true_verdict"] = _gold_true_verdict(out.get("last_result") or {})
        except Exception as _e4:                                       # noqa: BLE001
            out["true_verdict"] = {"err": str(_e4)[:120]}
        # 🎯 2026-11-27 老倪「success 时有光模块且没缺陷; fail 时有光模块但有氧化划伤;
        #    没看到金手指时即使 request 也只能回 none」+「根据位姿掌握当前是点1还是点2」
        try:
            import aoi_tristate as _ts
            _geo = (out.get("defect_check") or {}).get("geometry") or {}
            _vis, _why = _ts.visible_from_geometry(_geo)
            _ng_geo = bool(_why.get("n") is not None and not _vis)
            _ng_yolo = ((out.get("defect_check") or {}).get("verdict") == "NG")
            _tv = out.get("true_verdict") or {}
            _ng_tcp = (_tv.get("verdict") == "NG")
            _tcp = {}
            try:
                _tcp = _rokae_pose() or {}          # 完整位姿(xyz + quat + abc)，与页面 /station/status 同源
            except Exception:                                          # noqa: BLE001
                _tcp = {}
            _face = _ts.which_face(_tcp.get("xyz"), _tcp.get("quat"))
            out["result"] = _ts.tri_state(_vis, (_ng_yolo or _ng_tcp), {
                "visible": _vis, "visible_why": _why,
                "face": _face,
                "ng_sources": {"trained_yolo": _ng_yolo, "controller_fingers": _ng_tcp},
            })
        except Exception as _e5:                                       # noqa: BLE001
            out["result"] = {"verdict": "none", "err": str(_e5)[:140]}
    _aoi_busy_release(port)
    return out


def _aoi_last_result(port: int = 10082) -> dict:
    """🔎 读工控机 GET /last_result(最近一次检测的判决) —— **只读, 不拍照、不检测**。

    2026-09-30 老倪: 「在请求检测按钮旁边, 增加 最后结果 按钮, 实现 /last_result 功能, 最终得有结果啊」
      · 与 /api/aoi/detect 的区别: detect 要 POST 触发产线相机拍照; 这个只 GET 把结果取回来;
      · 结果里带工控机那一帧的时间 t, 这里再算一个 age_s(帧龄) —— 页面必须显示"照片是什么时候拍的";
      · 工控机说"尚无检测结果"(404) 时如实回报(不编判决), 并提示先点「请求检测」。
    """
    import json as _json
    import urllib.request as _ur
    out = {"ok": False, "port": int(port), "cmd": "GET /last_result", "fetched_at": time.time()}
    try:
        with _ur.urlopen("http://" + _AOI_HOST + ":%d/last_result" % int(port), timeout=12) as r:
            d = _json.loads(r.read().decode("utf-8", "ignore"))
        out["ok"] = True
        out["last_result"] = d
        if isinstance(d.get("t"), (int, float)) and d.get("t"):
            out["age_s"] = round(time.time() - float(d["t"]), 1)
        out["msg"] = ("最近一次检测: 判决 %s · 缺陷 %s 处 · 耗时 %sms · 检测序号 %s"
                      % (d.get("verdict"), d.get("count"), d.get("ms"), d.get("n")))
    except Exception as e:                                                        # noqa: BLE001
        _code = getattr(e, "code", None)
        if _code == 404:
            out["msg"] = "工控机还没有出过结果(HTTP 404 尚无检测结果) —— 先点「🔍 请求检测」, 等 2 秒再点这个"
        elif _code:
            out["msg"] = "工控机 /last_result 返回 HTTP %s" % _code
        else:
            out["msg"] = ("连不上工控机 192.168.23.23:%d (这路的程序在跑吗? 看 %s 上「%s」进程): %s"
                          % (int(port), "工控机", ("cam_finger_10082_work_v6.py" if int(port) == 10082
                                                 else "cam_surface_10083_work_v12.py"), str(e)[:120]))
    return out


def _aoi_auto_status() -> dict:
    return {str(p): bool(_AOI_AUTO.get(p)) for p in (10082, 10083)}


# ────────────────── 🎚 判据口径开关 (canonical / same) ──────────────────
# 老倪 2026-09-28: 「改成一样的, 产线可以切换」
#   canonical(默认) = 工控机用模板法规整裁剪 960x960 送检; 页面按老口径本地渲染(origin→原比例+去倾角+3×→900x332)
#   same            = 工控机**直接吃**与页面同一口径的那张(原比例+去倾斜+定尺 900x332), 这张同时是送检输入 +
#                     落盘判据图 + kind=crop 内存帧 ⇒ 本页**取回来就用**(零本地加工), 页面显示 == 模型吃的那张。
_AOI_CAL = {"mode": None, "t": 0.0, "port": 0, "src": "还没读", "raw": {}}


def _aoi_modelin_get(suffix: str = "", port: int = 10082):
    """🆕 v11: 从工控机取**模型实际吃的那张图**(`GET /picture?kind=modelin`)。

    为什么需要: 页面上那格显示的是「判据图」(人看的), 而模型吃的是同帧派生的 960x960 方图
    (在工控机 %TEMP%, 检测完即删)。老倪问「实际输入给模型的图片长什么样」⇒ 这个口把
    **提供给 detector.detect() 的同一份像素**无损取回来, 并且 /last_result.model_input_md5
    与它的像素 md5 逐位对得上(同源硬证据, 不是"看起来像")。
    """
    url = "http://" + _AOI_HOST + ":%d/picture?kind=modelin%s" % (int(port), suffix)
    req = urllib.request.Request(url, headers={"User-Agent": "zmax-station"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, r.read(), dict(r.headers)


def _aoi_caliber(port: int = 10082, ttl: float = 8.0) -> dict:
    """读工控机的判据口径 (GET /caliber)。读不到就沿用上次值, 并在 src 里如实写"读失败"。"""
    now = time.time()
    if _AOI_CAL.get("mode") and (now - float(_AOI_CAL.get("t") or 0.0)) < ttl:
        return dict(_AOI_CAL)
    try:
        with urllib.request.urlopen("http://" + _AOI_HOST + ":%d/caliber" % int(port), timeout=4) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        c = d.get("caliber") or {}
        _AOI_CAL.update({"mode": str(c.get("mode") or "canonical"), "t": now, "port": int(port),
                         "raw": c, "err": "",
                         "src": "工控机 GET /caliber 实测 @%s" % time.strftime("%H:%M:%S")})
    except Exception as e:                                                        # noqa: BLE001
        _AOI_CAL["t"] = now                      # 失败也记时间, 别每轮都去试
        _AOI_CAL["err"] = str(e)[:80]
        _AOI_CAL["src"] = "读失败(%s) ⇒ 沿用 %s" % (str(e)[:50], _AOI_CAL.get("mode") or "canonical(默认)")
        if not _AOI_CAL.get("mode"):
            _AOI_CAL["mode"] = "canonical"
    return dict(_AOI_CAL)


def _aoi_set_caliber(port: int = 10082, mode: str = "canonical") -> dict:
    """页面「判据口径」开关 → 转发工控机 POST /caliber?mode=... (回执带 mode/切换时刻/累计次数)。"""
    m = str(mode or "").strip().lower()
    if m not in ("canonical", "same"):
        return {"ok": False, "code": 400, "msg": "mode 只能是 canonical(规范) 或 same(同一口径)"}
    url = "http://" + _AOI_HOST + ":%d/caliber?mode=%s" % (int(port), m)
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=b"", method="POST",
                                     headers={"User-Agent": "zmax-station",
                                              "Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(req, timeout=15) as r:
            code = r.status
            d = json.loads(r.read().decode("utf-8", "ignore"))
    except urllib.error.HTTPError as e:                                           # noqa: BLE001
        try:
            d = json.loads(e.read().decode("utf-8", "ignore"))
        except Exception:                                                         # noqa: BLE001
            d = {}
        d.setdefault("ok", False)
        d.setdefault("msg", "HTTP %s" % e.code)
        code = e.code
    except Exception as e:                                                        # noqa: BLE001
        return {"ok": False, "code": 0, "mode": m, "ms": round((time.time() - t0) * 1000),
                "msg": "切不了: 工控机 /caliber 打不通(%s)" % str(e)[:120]}
    c = d.get("caliber") or {}
    _AOI_CAL.update({"mode": str(c.get("mode") or m), "t": time.time(), "port": int(port),
                     "raw": c, "err": "", "src": "页面切换 %s @%s" % (m, time.strftime("%H:%M:%S"))})
    out = {"ok": bool(d.get("ok", code == 200)), "code": int(d.get("code") or code), "mode": c.get("mode") or m,
           "switched_at": c.get("t"), "switched_at_str": (time.strftime("%H:%M:%S", time.localtime(float(c["t"])))
                                                          if c.get("t") else ""),
           "switches": c.get("switches"), "by": c.get("by"), "changed": d.get("changed"),
           "input": d.get("input"), "ms": round((time.time() - t0) * 1000),
           "msg": d.get("msg") or ("口径=%s" % m)}
    _aoi_note(port, caliber_out=out)
    return out


def _slim(o, max_items: int = 64, max_depth: int = 6):
    """状态响应瘦身: 绝不让"整张图的像素数组"进 JSON。

    为什么(2026-09-28 实测): 工控机 /last_result 的 caliber_meta.natural 是 2448×2048×3 的整图
    列表 = 5.16MB; 页面每 1.5s 轮询 /station/status ⇒ 一轮 10MB+, 页面直接拖死/假无图。
    只替换"超长数组"为摘要, 标量/短列表/字典原样保留 ⇒ 页面字段名不变, 改动对前端透明。
    """
    if isinstance(o, dict):
        return {k: (_slim(v, max_items, max_depth - 1) if max_depth > 0 else v) for k, v in o.items()}
    if hasattr(o, "shape") and hasattr(o, "size"):          # numpy ndarray(会被 default= 序列化成巨list)
        try:
            if int(o.size) > max_items:
                return {"_omitted": True, "_shape": [int(x) for x in o.shape], "_dtype": str(o.dtype),
                        "_why": "超长数组(疑似图像像素), 状态响应不带"}
        except Exception:                                                                   # noqa: BLE001
            return {"_omitted": True, "_why": "不可摘要数组"}
        return o
    if isinstance(o, (list, tuple)):
        if len(o) > max_items:
            return {"_omitted": True, "_len": len(o), "_why": "超长数组(疑似图像像素), 状态响应不带",
                    "_head": [_slim(v, max_items, max_depth - 1) for v in list(o)[:8]] if max_depth > 0 else []}
        return [_slim(v, max_items, max_depth - 1) if max_depth > 0 else v for v in o]
    return o


_AOI_LOG = {}             # 2026-11-26: port → deque[(hhmmss, ok, http, kb, kind, err)]
_AOI_LOG_MAX = 120        # 每路最近 120 条请求（约 1-2 分钟，1~2Hz 拉图）


def _aoi_note(port: int, **kw) -> None:
    with _AOI_LOCK:
        d = _AOI_INFO.setdefault(port, {})
        d.update({k: _slim(v) for k, v in kw.items()})       # ⚠️ 一律瘦身后再进状态(页面轮询很轻)
        d["t"] = time.time()
        # 🔴 2026-11-26 老倪: 「在金手指和表面检测这两个窗口下面增加一个终端, 记录是否有请求」
        #   所有 AOI 状态更新都从 _aoi_note 进来(拉图/检测/取参), 所以这里是唯一记录点,
        #   不需要在十几个调用点各埋一遍。环形缓冲, 只留最近 N 条, 不涨内存。
        try:
            from collections import deque as _dq
            q = _AOI_LOG.get(int(port))
            if q is None:
                q = _dq(maxlen=_AOI_LOG_MAX)
                _AOI_LOG[int(port)] = q
            q.append({
                "ts": round(time.time(), 3),
                "hhmmss": time.strftime("%H:%M:%S", time.localtime()),
                "ok": (bool(kw.get("ok")) if "ok" in kw else None),
                "http": kw.get("http"),
                "kb": round(float(kw.get("kb") or 0), 1) if kw.get("kb") is not None else None,
                "kind": (str(kw.get("kind") or ""))[:16],
                "src": (str(kw.get("src") or ""))[:20],
                "verdict": (str(kw.get("verdict") or ""))[:60],
                "err": (str(kw.get("err") or ""))[:90],
            })
        except Exception:                                                          # noqa: BLE001
            pass


# 2026-10-12 老倪: 「侧面检测的曝光太大了，你能改么？」—— 实测结论(见 docs/): 真降曝光会让表面判据 v12.1
#   **连续失败**(judge_ok=False 3/3, 原因「找过曝亮条(掩膜)」找不到), 而且 10083 的判据图是"亮条归一化渲染",
#   降曝光它也不会变暗(逐像素平均差 0.25/255)。所以:**显示**这侧压高光(不设假的暗, 只把死白压到浅灰,
#   让模块边界/丝印看得见), 相机曝光 / 判据 / 模型的输入图**一律不动**。可用 ZMAX_SURFACE_DEGLARE=0 关掉。
# 2026-10-19 老倪「别变暗, 要调节曝光」⇒ 默认**关**(画面如实反映相机曝光, 不去人为压暗)。
#   需要临时压高光看细节再设 ZMAX_SURFACE_DEGLARE=1。
_SURFACE_DEGLARE = os.environ.get("ZMAX_SURFACE_DEGLARE", "0") != "0"
# 2026-10-19 老倪「曝光还是太大」: 原 knee=200/top=214 只压 >200 的像素, 而实测判据图
#   mean=116 / p90=195 ⇒ **画面整体亮度一点没被压**(p90 还在 knee 之下), 他只看到"还是太亮"。
#   改成 160/185: 从 160 起压, 高光落到 185 ⇒ p90 195 会被压到 ~170, 观感明显降但结构/边界保留
#   (仍只作用于**显示帧**, 相机曝光/判据/模型输入一行未动)。env ZMAX_SURFACE_DEGLARE_KNEE/TOP 可现场调。
# 2026-10-19 老倪连说三次「还是太亮」⇒ 160/185 只把 p90 压到 165, 观感仍偏亮。
#   实测同一帧各档: 未压 p90=181 · 160/185→165 · 130/155→139 · 110/135→121 · 90/115→103
#   取 110/135: 相对原始暗 60 个灰阶(肉眼可辨), 结构/边界/丝印仍在 (死白始终 0%)。
#   现场还能用 env 继续调: ZMAX_SURFACE_DEGLARE_KNEE / _TOP (越小越暗)。
_DEGLARE_KNEE = int(os.environ.get("ZMAX_SURFACE_DEGLARE_KNEE", "110"))
_DEGLARE_TOP = int(os.environ.get("ZMAX_SURFACE_DEGLARE_TOP", "135"))


def _deglare_bgr(bgr, knee: int = _DEGLARE_KNEE, top: int = _DEGLARE_TOP):
    """只压高光、不动其它: x<=knee 原样; x>knee 映射到 [knee, top]。**只用于显示**, 不参与判据/模型。"""
    try:
        lut = np.arange(256, dtype=np.float32)
        m = lut > knee
        lut[m] = knee + (top - knee) * (lut[m] - knee) / float(255 - knee)
        lut = np.clip(lut, 0, 255).astype(np.uint8)
        return cv2.LUT(bgr, lut)
    except Exception:                                                             # noqa: BLE001
        return bgr


def _aoi_full_frame(bgr, max_side: int = 1400) -> bytes:
    """整板原图 → 缩到长边 ≤max_side 的 JPEG (给「判据图 / 整板原图」切换用)。

    为什么要原图: 金手指那路取回来的 origin 是 2448×2048 整板(6MB PNG), 判据图只留了其中
    一条区域(900×900 拉正) —— 老倪目检时要能看**整板**对着看, 只有一条区域像"没图"。
    """
    try:
        h, w = bgr.shape[:2]
        s = max_side / float(max(h, w)) if max(h, w) > max_side else 1.0
        if s < 1.0:
            bgr = cv2.resize(bgr, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        return buf.tobytes() if ok else b""
    except Exception:                                                             # noqa: BLE001
        return b""


def _put_aoi_pair(port: int, name: str, bgr) -> None:
    """一张工控机图 → 两路帧槽: 判据/显示图 (`name`) + 整板缩图 (`name_raw`, 仅 10082 金手指)。

    判据图口径 = `_aoi_frame(clean=...)`: 10082 去死白 + 拉正; 10083 原样缩。
    """
    jpg, _m = _aoi_frame(bgr, clean=(port != 10083))
    if jpg:
        # 这张是**刚真拍的**(人点「拍一帧」触发的 _aoi_capture) ⇒ 源帧龄就是 0
        _put(name, jpg, time.time(), 0.0, src_age_s=0.0)
    if port == 10082:
        fj = _aoi_full_frame(bgr)
        if fj:
            _put(name + "_raw", fj, time.time(), 0.0, src_age_s=0.0)


# 🆕 2026-11-18: 默认**关** —— 老倪要的是「原图 + 规整图」两张, 规整图由工控机给,
#   本地再切刚体会把它变成第三张图。要旧口径: ZMAX_AOI_SURFACE_RECT=1
_SURFACE_RECT_JUDGE = os.environ.get("ZMAX_AOI_SURFACE_RECT", "0") != "0"
_SURFACE_META: dict = {}


def _surface_rect_pair(bgr):
    """🏭 10083 侧面「本机判据图」口径: **搜索矩形刚体 → 纯旋转摆正 → 按真实尺寸裁剪**。

    为什么要这一层(老倪 2026-10-13: 「判据图还是显示原图, 不对」):
      工控机 `GET /picture?kind=judge` 会**退化** —— 程序没在画面里找到模块时回的是
      `Surface_Letterbox_W1280_H1280_No_<n>.png`(整幅 letterbox 规范图, 且可能是几小时前的旧图)
      ⇒ 那一格直通显示它 = 看着就是"判据图=整幅原图"。
      ⇒ 改从 `kind=origin`(2448×2048 原图) 本机自己搜框 + 摆正 + 裁剪: 判据图口径由我们保证。
    宁缺勿假: 找不到合规刚体(矩形度 <0.45) ⇒ 返回 (None, 原图+原因, meta), 调用方回落原样(不伪造)。
    """
    try:
        from aoi_surface_rect import surface_judge
    except Exception as e:                                                        # noqa: BLE001
        return None, None, {"ok": False, "why": "aoi_surface_rect 导入失败: %s" % str(e)[:80]}
    try:
        crop, ov, meta = surface_judge(bgr, out_long=1400)
        return crop, ov, meta
    except Exception as e:                                                        # noqa: BLE001
        return None, None, {"ok": False, "why": "surface_judge 异常: %s" % str(e)[:100]}


def _aoi_worker(port: int, name: str, fps: float, kind: str = "origin",
                clean: bool = True, verdict: bool = True, full_name: str = "",
                full_kind: str = "", full_every: int = 0) -> None:
    """🏭 工控机 OPT 检测图 → 帧槽。**只 GET, 不带 grab** ⇒ 取服务端内存里最近一张, 不触发拍照。

    · 10082 金手指: `/picture?kind=origin`(实测 6.07MB PNG/0.07s) → 去死白 → 判据图
      (`name`), 另存一张**整板缩图** (`full_name`); 顺带每轮读 `/last_result`。
    · 10083 表面: v2 无取图路由(只有 POST /capture_detect) ⇒ 如实报「取图失败/无路由」;
      **升级到 v4 后**本 worker 零改动就有图: v4 增加了 GET /picture?kind=crop(规范图 1280, 喂模型的图)/
      kind=origin(原图)/ last_result / crop_info。这里取 kind=crop(=模型真正看到的那张) + 读 /last_result。
    """
    url = "http://" + _AOI_HOST + ":%d/picture?kind=%s" % (port, kind)
    vurl = "http://" + _AOI_HOST + ":%d/last_result" % port
    n = 0
    while not _STOP.is_set():
        t0 = time.time()
        n += 1
        # 🔴 2026-09-27 老倪: 有人看这一格 ⇒ 每轮都带 grab 触发一帧(顶到 OPT 上限 ~1.4/1.7fps);
        #   没人看 ⇒ 保持只读(不触发拍照, 不长时间占产线相机)。
        _watching = ((not _aoi_busy(port))           # 🔴 检测进行中 ⇒ 只读内存帧, 不抢相机
                     and (not _aoi_fetch_stuck(port))  # 🔴 对端刚卡死过 ⇒ 冷却期内只读内存帧
                     and ((time.time() - _AOI_VIEW_TS.get(name, 0.0)) < _AOI_LIVE_WIN_S
                          or (full_name and (time.time() - _AOI_VIEW_TS.get(full_name, 0.0)) < _AOI_LIVE_WIN_S)))
        _url_live = url + ("&grab=1" if "?" in url else "?grab=1")
        _req_url = _url_live if _watching else url
        code, raw, err = 0, b"", ""
        _src_age = None
        # 🔴 2026-11-10: 走**整体超时**取图 —— urlopen(timeout=) 只管单次 recv,
        #   相机卡住时对端一字节不回 ⇒ 本线程会永久挂在 getresponse(实测挂过 2396s)。
        code, raw, err, _hdrs = _http_get_bounded(_req_url)
        # 🆕 2026-12-04 老倪「表面检测怎么没有图像」: 10083 在"这一轮没产出判据图"时
        #   kind=judge 直接 404(实测 judge 404 / origin 200+210KB) ⇒ 整格掉成黑格。
        #   这里依次回退 crop → origin, 有图就先显示, 别让窗口空着。
        if code != 200 and int(port) == 10083:
            for _k in ("crop", "origin"):
                if _k == kind:
                    continue
                _u2 = "http://" + _AOI_HOST + ":%d/picture?kind=%s" % (int(port), _k)
                _c2, _r2, _e2, _h2 = _http_get_bounded(_u2)
                if _c2 == 200 and _r2:
                    code, raw, err, _hdrs = _c2, _r2, "", _h2
                    print("[aoi] 10083 kind=%s 无图 ⇒ 回退 %s (%dKB)" % (kind, _k, len(_r2) // 1024), flush=True)
                    break
        # 🕒 源端自报帧龄: 工控机 10082 会给 X-Frame-Age-S(memory 里那帧多旧) ——
        #    不拿它, 页面就会把一张 400s 前的图显示成"刚取到, 0.9s"。
        _src_age = _hdr_age(_hdrs)
        if code == 0:
            _AOI_FETCH_STUCK[int(port)] = time.time() + _AOI_STUCK_COOL_S
            if n % 20 == 1:
                print("[aoi] %d %s: %s ⇒ %.0fs 内只读内存帧" % (port, name, err, _AOI_STUCK_COOL_S), flush=True)
        elif code == 200 and raw:
            _AOI_FETCH_STUCK.pop(int(port), None)
        if code and code != 200 and not err:
            err = raw[:200].decode("utf-8", "ignore")
        if code == 200 and raw:
            bgr = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if bgr is not None:
                # 🆕 2026-10-13 老倪: 「判据图还是显示原图, 不对 / 刚体在图像里是垂直角度」⇒ 10083 改**本机口径**:
                #   从 kind=origin 原图**搜索矩形刚体 → 纯旋转摆正 → 按真实尺寸裁剪** ⇒ 判据图那格出摆正后的刚体;
                #   整板原图那格 = 原图 + 搜索到的矩形(绿框/四角/倾角标注), 供对照。
                #   找不到合规刚体(矩形度 <0.45) ⇒ 不伪造: 该格保留原样并如实报 why。
                #   置 ZMAX_AOI_SURFACE_RECT=0 一键回退旧口径(kind=judge 直通)。
                _surf_crop = None
                # 🔴 2026-11-27: kind=judge 时**直接用 10083 自己产出的判据图**（1400×192 宽条），
                #   本机 surface_judge 不再二次加工 —— 10083 已把竖直长条转 90° 摆正、judge_ok=True，
                #   它给的就是我们要的那张；本机再切反而认不出刚体（转后是竖版 2048×2448）⇒ 回退原图。
                if port == 10083 and _SURFACE_RECT_JUDGE and kind != "judge":
                    _surf_crop, _surf_ov, _sm = _surface_rect_pair(bgr)
                    _SURFACE_META[int(port)] = _sm
                    if _surf_crop is not None:
                        bgr = _surf_crop                      # ⇒ 判据图 = 摆正后的刚体
                        clean = False
                    elif _surf_ov is not None:
                        # 宁缺勿假, 但**不留空**(空帧槽 = 页面 503): 显示原图 + "NO RECT: <原因>" 标注
                        bgr = _surf_ov
                        clean = False
                    if _surf_ov is not None and full_name:
                        # 2026-10-19 老倪「曝光还是太大」: 这一格在 deglare 之前就 put 了 ⇒
                        #   切换看「整板原图」时看到的仍是原始过曝 (实测死白 5.16% / p90 181)。
                        #   与判据图同口径压一遍再入队 (绿框在 166 灰阶仍清晰可见)。
                        _ov_show = _deglare_bgr(_surf_ov) if _SURFACE_DEGLARE else _surf_ov
                        _fj = _aoi_full_frame(_ov_show)
                        if _fj:
                            _put(full_name, _fj, time.time(), len(raw) / 1024.0, src_age_s=_src_age)
                # 2026-09-28: 金手指那格走"原比例 + 去倾角"(老倪: 要矩形、不能有角度)
                # 2026-09-28 老倪: 「工控机拍摄的照片与你的金手指判据图不一样, 要跟判据图保持一致」
                #   金手指已改为直接取工控机自己的判据图(kind=crop) ⇒ 本地**一律不再加工**
                #   (服务端已完成 template 规整裁剪 + 去倾角, 残余倾角实测 -0.25°)。本地再 natural/
                #   deskew/3×/定尺 都会把它变成另一张图 ⇒ 那又回到"两边不一致"。故 kind=crop 时全停。
                _nat = (name == "aoi_gold")
                _ds = _aoi_gold_angle() if _nat else 0.0
                if port == 10083 and _SURFACE_DEGLARE:      # 🔴 仅显示: 表面判据图整体过曝(实测白区 43%)
                    bgr = _deglare_bgr(bgr)   # bgr 就地改写 ⇒ 下面 2197「整板原图」那一路自动继承
                jpg, _meta = _aoi_frame(bgr, clean=clean, natural=_nat, deskew_deg=_ds,
                                        vstretch=(3.0 if _nat else 1.0),
                                        out=(1660 if _nat else 900),   # 2026-11-17: 金手指判据图 900×1660, 上限不压它
                                        fix_hw=((900, 1660) if _nat else None))
                if jpg:
                    _put(name, jpg, time.time(), len(raw) / 1024.0, src_age_s=_src_age)
                if full_name and not full_kind and not (port == 10083 and _SURFACE_RECT_JUDGE):
                    fj = _aoi_full_frame(bgr)   # 10083 本机口径时, 该槽已放"原图+搜索框"(见上)
                    if fj:
                        _put(full_name, fj, time.time(), len(raw) / 1024.0, src_age_s=_src_age)
                _aoi_note(port, ok=True, src=name, url=_req_url, http=code, kb=round(len(raw) / 1024.0, 1),
                          shape=[int(bgr.shape[0]), int(bgr.shape[1])], err="", live=bool(_watching),
                          deglare=bool(port == 10083 and _SURFACE_DEGLARE),
                          local_rect=(_SURFACE_META.get(int(port)) if port == 10083 else None),
                          src_frame_age_s=(round(_src_age, 1) if _src_age is not None else None))
            else:
                _aoi_note(port, ok=False, src=name, url=url, http=code,
                          err="取到 %d 字节但解不出图(不是图片?)" % len(raw))
        else:
            # 🔁 自动取景: 工控机**只在检测/拍照时留图**, 闲着的时候 GET 就是 404「尚无照片」
            #    —— 这就是老倪看到"这一格没图像"的原因。开了自动取景就替它现拍一张(最快 30s 一次)。
            #    拍过之后的 90s 内: 面板按**在线**报(画面确实是新的), 不要让"取图失败"这句话
            #    把一格里明明是新拍的图说成坏的 —— 老倪会照着字面理解。
            _no_photo = (code == 404 and ("grab=1" in err or "尚无" in err))
            _did_grab = False
            if (_no_photo and _AOI_AUTO.get(port) and (not _aoi_busy(port))
                    and (time.time() - _AOI_AUTO_AT.get(port, 0.0)) >= _AOI_AUTO_MIN_S):
                _AOI_AUTO_AT[port] = time.time()
                g = _aoi_capture(port, name, timeout=60.0)
                _did_grab = bool(g.get("ok"))
            _fresh_grab = _no_photo and (time.time() - _AOI_AUTO_AT.get(port, 0.0)) < 90.0
            if _did_grab or _fresh_grab:
                _aoi_note(port, ok=True, src=name, url=url, http=200, err="",
                          auto_grab=True,
                          # 源帧龄如实标: 刚替它现拍 = 0.0; 显示 90s 内那次现拍的图 = 距那次多久
                          src_frame_age_s=(0.0 if _did_grab else
                                           round(time.time() - _AOI_AUTO_AT.get(port, 0.0), 1)),
                          note=("自动取景: 刚替它现拍了一张" if _did_grab else
                                "自动取景: 工控机里没照片, 显示的是最近现拍的那张"))
            else:
                _aoi_note(port, ok=False, src=name, url=url, http=code,
                          err=("HTTP %d %s" % (code, err)).strip() or "取图失败")
        # 🐢 整板原图(体积大: 10082 origin 实测 4.9MB) 单独按更低频率取: 每 full_every 轮一次, 不拖累主流
        # 🔴 2026-11-27 老倪「表面检测，原图没有啊」——
        #   带 grab 才出新帧, 而这里只在 n%4==0 才取 ⇒ 切到「原图」后要等好几轮
        #   (实测 img.complete=false / naturalWidth=0, 浏览器卡在等首帧)。
        #   改成: 有人正在看这格 ⇒ 每轮都取(与金手指那格同口径), 没人看才按低频。
        _raw_watched = (time.time() - _AOI_VIEW_TS.get(full_name, 0.0)) < _AOI_LIVE_WIN_S
        if full_name and full_kind and full_every and ((n % int(full_every) == 0) or _raw_watched):
            try:
                _fu_kind = full_kind
                if _raw_watched:
                    fu = "http://" + _AOI_HOST + ":%d/picture?kind=%s&grab=1" % (port, _fu_kind)
                else:
                    fu = "http://" + _AOI_HOST + ":%d/picture?kind=%s" % (port, _fu_kind)
                with urllib.request.urlopen(
                        urllib.request.Request(fu, headers={"User-Agent": "zmax-station"}),
                        timeout=20) as r:
                    if r.status == 200:
                        fb = cv2.imdecode(np.frombuffer(r.read(), np.uint8), cv2.IMREAD_COLOR)
                        if fb is not None:
                            fj = _aoi_full_frame(fb)
                            if fj:
                                _put(full_name, fj, time.time(), 0.0)
            except Exception:                                                     # noqa: BLE001
                pass
        if verdict:
            try:
                with urllib.request.urlopen(vurl, timeout=6) as r:
                    v = json.loads(r.read().decode("utf-8", "ignore"))
                _aoi_note(port, verdict=v)
            except Exception as e:                                                # noqa: BLE001
                _aoi_note(port, verdict_err=str(e)[:100])
        if _watching:
            _STOP.wait(0.01)          # 🔴 实时模式: 不等, 立刻下一轮(节奏 = OPT 取图耗时 0.6~0.7s/帧)
        else:
            time.sleep(max(0.05, max(0.2, 1.0 / max(0.1, fps)) - (time.time() - t0)))


_AOI_PREVIEW_OK: dict = {}          # 工控机是否支持 /preview.jpg (快取图路由) —— 遇到 404 即永久回落老路


_GOLD_RECTIFY = os.environ.get("ZMAX_GOLD_RECTIFY", "1").strip().lower() not in ("0", "off", "false")
# 2026-11-26: 「为什么你的金手指图片一直在动」—— 每帧重新拟合边界 ⇒ 矩阵逐帧微变 ⇒ 画面抖。
#   M 做指数平滑(旧 85% + 新 15%), 既能抹掉微抖又跟得上慢变(工件被挪动)。
_GOLD_RECT = {"M": None}


_GOLD_TILT = {"deg": 0.0, "t": 0.0}


def _gold_edge_tilt(bgr):
    """量"整排的上下边沿"还剩多少倾斜(度)。正=右端偏低。

    做法: 逐列找亮区上边界 y, 拟合直线取斜率。比逐条条纹质心更贴合"边沿歪"这个观感
    (用户看的就是那条边)。低矮图上亮区可能连成一片, 所以同时用上和下两条边界的平均。
    """
    try:
        import cv2 as _cv
        import numpy as _np
        g = _cv.cvtColor(bgr, _cv.COLOR_BGR2GRAY)
        h, w = g.shape
        thr = int((float(g.min()) + float(g.max())) / 2.0)
        _, bw = _cv.threshold(g, thr, 255, _cv.THRESH_BINARY)
        xs, ts, bs = [], [], []
        for x in range(w):
            idx = _np.nonzero(bw[:, x])[0]
            if len(idx) < max(4, h * 0.3):
                continue
            xs.append(x); ts.append(int(idx[0])); bs.append(int(idx[-1]))
        if len(xs) < 30:
            return 0.0
        xa = _np.asarray(xs, dtype=_np.float32)
        ta = _np.asarray(ts, dtype=_np.float32)
        ba = _np.asarray(bs, dtype=_np.float32)
        at = _np.polyfit(xa, ta, 1)[0]
        ab = _np.polyfit(xa, ba, 1)[0]
        return float(_np.degrees(_np.arctan((at + ab) / 2.0)))
    except Exception:
        return 0.0


# 📐 金手指标准窗口规格 —— 2026-11-27 现场定稿「以后每次都要显示这样的窗口大小」
#    任何改动都必须同步 docs + skill `zmax-gold-window`; 运行时会在偏离时告警(不阻断)。
GOLD_SPEC = {"w": 1341, "h": 206, "tol_w": 90, "tol_h": 40}
_GOLD_SPEC_WARNED = {}

_GOLD_QUAD = {"q": None, "wh": None, "t": 0.0}


def _gold_region(ttl: float = 5.0):
    """/region 的金手指四边形(原图坐标) + 尺寸, 缓存 ttl 秒。"""
    now = time.time()
    if _GOLD_QUAD["q"] is not None and now - _GOLD_QUAD["t"] < ttl:
        return _GOLD_QUAD["q"], _GOLD_QUAD["wh"]
    try:
        import urllib.request as _u
        with _u.urlopen("http://" + _AOI_HOST + ":10082/region?grab=1", timeout=6) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        g = d.get("region") or {}
        q = g.get("quad")
        w, h = float(g.get("w") or 0), float(g.get("h") or 0)
        # 🔴 2026-11-27: 「金手指窗口变了, 不是19根了」—— region 偶发返回很小/很怪的区域(实测 w=365),
        #   直接用就把整幅裁成 336x54。这里加合理性闸: 条带宽度须在 800~3000px、高度 30~400px,
        #   不合理就**不更新缓存**, 继续沿用上一次的好值(并在 /health 里能看到被拒次数)。
        if q and len(q) == 4 and 800 <= w <= 3000 and 30 <= h <= 400:
            _GOLD_QUAD.update({"q": q, "wh": (w, h), "t": now})
            return q, (w, h)
        if q:
            _GOLD_QUAD["rejected"] = int(_GOLD_QUAD.get("rejected") or 0) + 1
    except Exception:
        pass
    return _GOLD_QUAD["q"], _GOLD_QUAD["wh"]


def _rectify_gold_show(bgr):
    """规整图 = 从**原图**按 /region 的四边形透视裁出来的金手指(真实像素, 完整, 不拉伸)。

    2026-11-26 现场: 「就把原图的金手指截出来, 放到规整图上」「右侧下部在扩大, 不完整」
      · 工控机那张 crop(960x330) 是把原图 1456x89 的条带**纵向拉伸 3.7 倍**得来的,
        再怎么压缩/还原都会丢内容(尤其右下角), 因为它已经不是原像素了;
      · 正解是直接用 kind=origin(2448x2048) + /region.quad 做透视裁切:
        输出就是原图里那条金手指的**真实像素**(约 1456x89), 不缩放不拉伸, 一个像素都不编。
    代价: origin 每帧约 0.7s ⇒ 帧率降到 ~1.3fps(原来 crop 0.13s)。
    """
    if not _GOLD_RECTIFY:
        return bgr, None
    try:
        import cv2 as _cv
        import numpy as _np
        import urllib.request as _u
        q, wh = _gold_region()
        if not q:
            return bgr, None
        with _u.urlopen("http://" + _AOI_HOST + ":10082/picture?kind=origin&grab=1", timeout=6) as r:
            o = _cv.imdecode(_np.frombuffer(r.read(), _np.uint8), _cv.IMREAD_COLOR)
        if o is None:
            return bgr, None
        ow, oh = int(round(wh[0])), int(round(wh[1]))
        if ow < 20 or oh < 8:
            return bgr, None
        src = _np.float32(q)                                  # 左上/右上/右下/左下(工控机就是这个顺序)
        # 🔴 2026-11-27 老倪「规整图，左下角和右上角，怎么拉长了」——
        #   根因: 之前为了"把右下角找回来/收边"叠了三层**人工偏移**
        #         （_GX=0.95 横向收缩 + _trim 左边收 3% + _up 上边下移 5%），
        #         这些偏移把 quad 的四角拉成不等腰的四边 ⇒ 透视变换后每根宽度不等
        #         （实测: 最左 20px、中间 43px、最右 31px，正常应 ≈37px 均匀）。
        #   修法: **回到 quad 原始四角做纯透视**，不再叠加任何人工偏移。
        #         要收边就改工控机的 /region（那是测量源头），不要在裁剪这一层硬掰。
        _GX, _GY = 0.9216, 1.47   # 1341/1455=0.9216(对称缩到标准宽, 不破坏均匀性); 1.47 使 ×2 后正好 206
        # 🔴 2026-11-27 老倪「规整图，上下边缘，又少了」——
        #   上一版把 _GY 也归 1.0 ⇒ 高度 70×2=140(标准要 206)。纵向外扩是**对称**的，
        #   不会破坏横向宽度均匀性，所以恢复它、只按 206 反算比例: 206/2/70 = 1.471。
        if abs(_GY - 1.0) > 0.01:
            _c = src.mean(axis=0)
            _cx, _cy = float(_c[0]), float(_c[1])
            src = _np.float32([[_cx + (float(p[0]) - _cx) * _GX,
                                _cy + (float(p[1]) - _cy) * _GY] for p in src])
            ow = int(round(ow * _GX))
            oh = int(round(oh * _GY))
        dst = _np.float32([[0, 0], [ow - 1, 0], [ow - 1, oh - 1], [0, oh - 1]])
        M = _cv.getPerspectiveTransform(src, dst)
        out = _cv.warpPerspective(o, M, (ow, oh), flags=_cv.INTER_LINEAR,
                                  borderMode=_cv.BORDER_REPLICATE)
        # 🔴 2026-11-26 现场: 「你能将高度, 变成2倍么?」—— 纵向拉伸 2 倍(只改高度, 宽度不动)
        _VS = 2.0
        if abs(_VS - 1.0) > 0.01:
            oh = int(round(oh * _VS))
            out = _cv.resize(out, (ow, oh), interpolation=_cv.INTER_LINEAR)
        # 🔴 2026-11-26 现场: 「边沿稍微有点歪斜, 只是一点点, 还能再自动修正么」
        #   每 5s 量一次边缘残留倾角, 用 warpAffine 小角度转回来; 边缘复制填充, 不产生黑角。
        _now = time.time()
        if _now - _GOLD_TILT["t"] > 5.0:
            _GOLD_TILT["deg"] = _gold_edge_tilt(out)
            _GOLD_TILT["t"] = _now
        _d = float(_GOLD_TILT["deg"])
        if abs(_d) > 0.02:
            _M2 = _cv.getRotationMatrix2D((ow / 2.0, oh / 2.0), _d, 1.0)   # 方向实测: 正角才抬右端
            out = _cv.warpAffine(out, _M2, (ow, oh), flags=_cv.INTER_LINEAR,
                                 borderMode=_cv.BORDER_REPLICATE)
        _sp = GOLD_SPEC
        _off = abs(ow - _sp["w"]) > _sp["tol_w"] or abs(oh - _sp["h"]) > _sp["tol_h"]
        if _off and not _GOLD_SPEC_WARNED.get("t") or (_off and time.time() - _GOLD_SPEC_WARNED.get("t", 0) > 60):
            _GOLD_SPEC_WARNED["t"] = time.time()
            print("[aoi_gold] ⚠ 窗口尺寸偏离标准: %dx%d (标准 %dx%d) —— 先查 /region 的 w 是否 800~3000"
                  % (ow, oh, _sp["w"], _sp["h"]), flush=True)
        return out, {"from_origin": True, "out": [ow, oh], "derot_deg": round(_d, 3),
                     "spec_ok": not _off}
    except Exception:
        return bgr, None


_GOLD_ALIGN = {"ref": None, "max": 64}


def _align_gold_vertical(bgr):
    """把规整图逐帧对齐到第一帧的垂直位置。

    2026-11-26 现场: 「规整图一直在晃动」。实测连拍三帧, 水平位移 0px、**垂直位移 -41px**、
    亮度只差 0.2% —— 说明东西没动、光也没闪, 是**工控机每次 grab 都重新走模板裁剪(486ms),
    裁出来的行带位置会上下跳一个带高**(它在 /crop_info 里自报每帧现算)。所以按行亮度剖面做
    一维互相关找位移, 用 warpAffine 补回去, 边缘用 BORDER_REPLICATE 复制而不是黑边。
    只动显示帧, 不碰送 YOLO 的那张(那张仍由工控机产出)。
    """
    try:
        import cv2 as _cv
        import numpy as _np
        g = _cv.cvtColor(bgr, _cv.COLOR_BGR2GRAY)
        h, w = g.shape
        row = g.mean(axis=1).astype(_np.float32)
        st = _GOLD_ALIGN
        ref = st.get("ref")
        if ref is None or getattr(ref, "shape", None) != row.shape:
            st["ref"] = row
            return bgr, 0
        m = int(st.get("max") or 64)
        best, bestv = 0, -2.0
        for sh in range(-m, m + 1):
            if sh >= 0:
                a, b = ref[sh:], row[:h - sh]
            else:
                a, b = ref[:h + sh], row[-sh:]
            if len(a) < h * 0.55:
                continue
            aa = a - a.mean()
            bb = b - b.mean()
            den = float(_np.linalg.norm(aa) * _np.linalg.norm(bb)) + 1e-9
            v = float((aa * bb).sum() / den)
            if v > bestv:
                bestv, best = v, sh
        # 相关性太低 ⇒ 画面内容已换(工件被挪走/大位移), 直接换参考帧, 不要硬按旧基准对齐
        if bestv < 0.75:
            st["ref"] = row
            return bgr, 0
        if best == 0:
            return bgr, 0
        M = _np.float32([[1, 0, 0], [0, 1, float(best)]])
        out = _cv.warpAffine(bgr, M, (w, h), borderMode=_cv.BORDER_REPLICATE)
        return out, int(best)
    except Exception:
        return bgr, 0


def _aoi_gold_worker(port: int = 10082, name: str = "aoi_gold", fps: float = 1.0,
                     full_name: str = "aoi_gold_raw", anno_name: str = "aoi_gold_anno") -> None:
    """🔍 金手指格 —— **口径感知**: 让"页面显示的那张"必然等于"检测吃的那张"。

      口径 canonical (默认, 产线现状):
        取 kind=origin 原图 → **本地**原比例(不压方)+去倾角+纵向3× → 定死 900x332 (老口径, 一字未改)
      口径 same (同一口径):
        取 kind=crop 的**内存帧** —— 工控机那张已经做完"原比例+去倾斜+定尺 900x332"并**送检/落盘的同一张**
        ⇒ 本服务**零本地加工**直接上屏 ⇒ 页面 == 模型输入 (不是"看起来像", 是同一张)
      另外: kind=anno (判据图 + YOLO 框 + 判决文字, 工控机端画好) 走 /aoi_gold_anno.mjpg 给现场看结果。
    """
    raw_every = 3          # same 口径下, "整板原图"这格低频单独取(省带宽, 不拖累判据图)
    vurl = "http://" + _AOI_HOST + ":%d/last_result" % port
    n = 0
    while not _STOP.is_set():
        t0 = time.time()
        n += 1
        cal = _aoi_caliber(port)
        mode = cal["mode"]
        # 🆕 2026-10-08 老倪「金手指也没变化啊」根因: 本机 canonical(取 kind=origin 本地加工)那张
        #   **没有黑底**, 把金属外壳白块/背景一起带进画面 ⇒ 现场看到"右侧有方块区域, 不是金手指"。
        #   工控机 v22 的判据图(kind=crop: 纯黑底 + 等宽键 + 右侧灰块已切)才是"只看金手指"那张,
        #   而且它就是**落盘/送检的同一张** ⇒ 这里默认直接用它(本机零加工, 页面 == 判据图)。
        #   要回到老街口: 环境变量 ZMAX_AOI_GOLD_CALIBER=canonical(重启本服务生效)。
        # 🆕 2026-10-12 老倪: 「判据图怎么显示这么多根? 不要显示那么多高亮的条, 就显示你截取的金手指区域即可」
        #   工控机那张 kind=crop 是**程序按认领规则画上去的**(v36 自报 n_keys_raw=46 · 节距 35.5px · 行带 350 行);
        #   当这一帧根本没拍到金手指排时(实测 /region bbox=null · quad=null · focus=0.1), 它**照样画一排名** ⇒
        #   现场看到的就是"这么多根, 还对应不上"。⇒ 默认改成**本机从原始帧裁切**(实拍像素, 一个字都不画)。
        #   要回到工控机画的那张: 环境变量 ZMAX_AOI_GOLD_CALIBER=same (重启本服务生效)。
        # 🆕 2026-11-18 老倪: 「金手指改成原图和规整图」——
        #   主图直取工控机的**规整图**(kind=crop = 送进 YOLO 的 960x960), 本地零加工;
        #   另一格是原图。不再本地渲染判据图(900x332 那套口径取消)。
        #   要回到旧口径: ZMAX_AOI_GOLD_CALIBER=canonical
        if os.environ.get("ZMAX_AOI_GOLD_CALIBER", "same").strip().lower() == "canonical":
            mode = "canonical"
        else:
            mode = "same"
        kind = "crop" if mode == "same" else "origin"
        url = "http://" + _AOI_HOST + ":%d/picture?kind=%s" % (port, kind)
        # 有人在看这一格 ⇒ 每轮带 grab 顶到 OPT 上限 (~1.4/1.7fps); 没人看就只读内存帧(不占产线相机)
        _watching = ((not _aoi_busy(port))           # 🔴 同上: 检测期间不抢相机
                     and (not _aoi_fetch_stuck(port))  # 🔴 对端刚卡死过 ⇒ 冷却期内只读内存帧
                     and any((time.time() - _AOI_VIEW_TS.get(k, 0.0)) < _AOI_LIVE_WIN_S
                             for k in (name, full_name, anno_name)))
        # 🆕 2026-10-12 老倪「金手指刷新图像的延迟怎么这么大, 得5秒多才能更新, 优化, 延迟要小于1秒」
        #   根因(工控机自报 /crop_info): 旧路 /picture?grab=1 每帧都要做**模板裁剪 486ms + 判据渲染 1393ms**
        #   ⇒ 实测 2.17~3.5s/帧(偶发 5s+) ⇒ 页面 2.2s 才换一帧(实测)。
        #   修法: 工控机新增 /preview.jpg(只 抓帧+JPEG 编码, 实测 **130ms**; 不裁剪/不渲染/不落盘/不动模型输入),
        #   本机仍做**同一套** canonical 加工(原比例+去倾角+纵向3× → 900x332) ⇒ 显示口径不变, 只是取帧快了 ~16×。
        #   老版工控机无此路由 ⇒ 404 自动永久回落老路(零影响)。
        if mode == "same":
            # 🆕 2026-11-18: 同一口径 = 工控机那张**就是**送 YOLO 的 960x330, 本地零加工。
            #
            # 🔴 2026-11-18 晚 修正(老倪「图像更新很慢啊」「显示 200 多秒静止」):
            #   上一版这里**写死** &file=1(只读磁盘落盘图, 从不抓帧), 我当时以为"不占相机"是优点。
            #   实际后果是死图: 落盘图只在 /capture_detect 或 /guide_pose 时才产生,
            #   不点「请求检测」磁盘上就没有新文件 ⇒ 画面一动不动, 帧龄一路涨到 200+ 秒。
            #
            #   正确口径: **有人在看这一格就现抓**(&grab=1: 抓帧+裁剪, 不落盘、不起模型),
            #   没人看才退回读磁盘最新那张(零开销)。抓帧闸仍在外面: _watching 里已排除
            #   _aoi_busy(检测期间不抢相机) 和 _aoi_fetch_stuck(对端刚卡死过的冷却期)。
            if _watching:
                _req_url = "http://" + _AOI_HOST + ":%d/picture?kind=crop&grab=1" % port
            else:
                _req_url = "http://" + _AOI_HOST + ":%d/picture?kind=crop&file=1" % port
            _use_prev = False
        elif _watching and _AOI_PREVIEW_OK.get(port, True):
            _req_url = "http://" + _AOI_HOST + ":%d/preview.jpg?q=88" % port
            _use_prev = True
        else:
            _req_url = url + ("&grab=1" if _watching else "")
            _use_prev = False
        code, raw, err, _src_age = 0, b"", "", None
        # 🔴 2026-11-10: 整体超时取图(同 _aoi_worker 注释); preview 404 仍永久回落老路
        code, raw, err, _hdrs = _http_get_bounded(_req_url)
        _src_age = 0.0 if _use_prev else _hdr_age(_hdrs)   # preview 必是当帧现抓 ⇒ 帧龄 0
        if code == 0:
            _AOI_FETCH_STUCK[int(port)] = time.time() + _AOI_STUCK_COOL_S
            if n % 20 == 1:
                print("[aoi_gold] %d %s: %s ⇒ %.0fs 内只读内存帧"
                      % (port, name, err, _AOI_STUCK_COOL_S), flush=True)
        elif code == 200 and raw:
            _AOI_FETCH_STUCK.pop(int(port), None)
        elif _use_prev and code == 404:
            _AOI_PREVIEW_OK[port] = False
            print("[aoi_gold] 工控机没有 /preview.jpg ⇒ 永久回落 /picture?grab=1")

        if code == 200 and raw:
            bgr = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if bgr is not None:
                if mode == "same":
                    # 🎯 同一口径: 工控机那张就是判据图 ⇒ 不裁不缩放;
                    #    唯一例外是**垂直对齐**(见 _align_gold_vertical: 工控机每帧重算模板裁剪,
                    #    行带位置会跳 ~41px, 不对齐页面就在晃)。
                    if name == "aoi_gold":
                        bgr, _dy = _align_gold_vertical(bgr)
                        # 📐 用户反复反馈"不正" ⇒ 显示层把梯形透视拉平(单根条纹是直的, 斜的是整排上下边界)
                        bgr, _rect_info = _rectify_gold_show(bgr)
                        _meta_align = {}
                        if _dy:
                            _meta_align["align_dy"] = _dy
                        if _rect_info:
                            _meta_align["rectify"] = _rect_info
                    else:
                        _meta_align = {}
                    jpg, meta = _aoi_frame(bgr, clean=False, natural=False, deskew_deg=0.0,
                                           vstretch=1.0, fix_hw=None, quality=92)
                    meta = dict(meta or {})
                    meta["caliber"] = "same"
                else:
                    # 🔲 新口径(2026-10-12 老倪): 条带透视矫正成严格矩形 + 深色画布 + 只画一个外框。
                    #    齿排自检不过 ⇒ 不画框、回落旧口径, 并在 meta 里如实写原因(绝不无中生有)。
                    _rj, _rm = (None, {})
                    if _AOI_GOLD_RECT:
                        _pre = _gold_natural_bgr(bgr, port)
                        if _pre is None:
                            _rm = {"why": "取原比例条带失败(gold_roi 与旧口径都没给出条带)"}
                        else:
                            # 🔴 2026-10-12: 几何**恒定**(锚在锁定的条带上), 绿框单独跟"工件在位"判定
                            #   ⇒ 不再逐帧在"有框/无框/旧渲染"之间换脸(老倪「还在跳变」的主因)。
                            _r0, _m0 = _gold_rectify(_pre, stretch=5.0, hw=(900, 2200), lock_key=port)
                            _lat = _m0.get("lattice") or {}
                            _inplace = _gold_rect_vote(port, float(_lat.get("r") or 0.0),
                                                       bool(_lat.get("ok")))
                            _r1, _m1 = _gold_rectify(_pre, stretch=5.0, hw=(900, 2200), force_box=_inplace, lock_key=port)
                            _rj, _rm = (_r1, _m1) if _r1 else (_r0, _m0)
                            if not _rj and _inplace:                     # 保障: 自检不过但在位 ⇒ 只出几何
                                _r2, _m2 = _gold_rectify(_pre, stretch=5.0, hw=(900, 2200), skip_lattice=True)
                                _rj, _rm = (_r2 or _r0), (_m2 or _m0)
                            _rm = dict(_rm or {})
                            _rm["inplace"] = bool(_inplace)
                            _rm["inplace_rule"] = "schmitt 0.46/0.36"
                    if not _rj:
                        if _pre is not None:
                            # 复用已经裁好的条带(不再第二次 clean) ⇒ 回落也不拖慢刷新节奏
                            jpg, meta = _gold_legacy_from_natural(
                                _pre, deskew_deg=_aoi_gold_angle(port), vstretch=5.0,
                                fix_hw=None, quality=90, out=2200)
                        else:
                            jpg, meta = _aoi_frame(bgr, clean=True, natural=True,
                                                   deskew_deg=_aoi_gold_angle(port), vstretch=1.0,
                                                   fix_hw=None)
                        meta = dict(meta or {})
                        meta["rect"] = False
                        meta["rect_why"] = str((_rm or {}).get("why") or "未走新口径")
                    else:
                        jpg, meta = _rj, dict(_rm or {})
                        meta["rect"] = True
                    meta["caliber"] = "canonical"
                    meta["gold_roi"] = _GOLD_ROI_INFO.get(int(port or 0))
                    _rc = bool(meta.get("rect"))
                    if _rc != _AOI_RECT_LAST.get(name):
                        _AOI_RECT_LAST[name] = _rc
                        print("[aoi_gold] %s 判据图口径: %s%s" % (
                            name, "透视矫正+外框" if _rc else "旧口径(不画框)",
                            "" if _rc else " · 原因: %s" % str(meta.get("rect_why"))[:90]), flush=True)
                if jpg:
                    _put(name, jpg, time.time(), len(raw) / 1024.0, src_age_s=_src_age)
                # 整板原图那格: canonical 下复用同一张 origin; same 下另取一次(低频)
                if full_name and (mode == "canonical" or (n % raw_every == 0)
                                  or (time.time() - _AOI_VIEW_TS.get(full_name, 0.0)) < _AOI_LIVE_WIN_S):
                    if mode == "canonical":
                        fj = _aoi_full_frame(bgr)
                        if fj:
                            _put(full_name, fj, time.time(), len(raw) / 1024.0, src_age_s=_src_age)
                    else:
                        try:
                            with urllib.request.urlopen(
                                    urllib.request.Request("http://" + _AOI_HOST + ":%d/picture?kind=origin" % port,
                                                           headers={"User-Agent": "zmax-station"}),
                                    timeout=20) as r2:
                                if r2.status == 200:
                                    b2 = cv2.imdecode(np.frombuffer(r2.read(), np.uint8), cv2.IMREAD_COLOR)
                                    if b2 is not None:
                                        fj = _aoi_full_frame(b2)
                                        if fj:
                                            _put(full_name, fj, time.time(), 0.0, src_age_s=_hdr_age(r2.headers))
                        except Exception:                                         # noqa: BLE001
                            pass
                _aoi_note(port, ok=True, src=name, url=_req_url, http=code, kb=round(len(raw) / 1024.0, 1),
                          shape=[int(bgr.shape[0]), int(bgr.shape[1])], err="", live=bool(_watching),
                          caliber=mode, caliber_src=cal.get("src"), caliber_mode_src=kind,
                          caliber_meta=meta,
                          src_frame_age_s=(round(_src_age, 1) if _src_age is not None else None))
            else:
                _aoi_note(port, ok=False, src=name, url=url, http=code, caliber=mode,
                          err="取到 %d 字节但解不出图(不是图片?)" % len(raw))
        else:
            _no_photo = (code == 404 and ("grab=1" in err or "尚无" in err))
            _did_grab = False
            if (_no_photo and _AOI_AUTO.get(port) and (not _aoi_busy(port))
                    and (time.time() - _AOI_AUTO_AT.get(port, 0.0)) >= _AOI_AUTO_MIN_S):
                _AOI_AUTO_AT[port] = time.time()
                g = _aoi_capture(port, name, timeout=60.0)
                _did_grab = bool(g.get("ok"))
            _fresh_grab = _no_photo and (time.time() - _AOI_AUTO_AT.get(port, 0.0)) < 90.0
            if _did_grab or _fresh_grab:
                _aoi_note(port, ok=True, src=name, url=url, http=200, err="", auto_grab=True, caliber=mode,
                          src_frame_age_s=(0.0 if _did_grab else
                                           round(time.time() - _AOI_AUTO_AT.get(port, 0.0), 1)),
                          note=("自动取景: 刚替它现拍了一张" if _did_grab else
                                "自动取景: 工控机里没照片, 显示的是最近现拍的那张"))
            else:
                _aoi_note(port, ok=False, src=name, url=url, http=code, caliber=mode,
                          err=("HTTP %d %s" % (code, err)).strip() or "取图失败")

        # 🧾 检测结果叠加 (kind=anno): 有人看那一格才取(内存帧, 8~11ms); 字节直传, 本地零加工
        if (time.time() - _AOI_VIEW_TS.get(anno_name, 0.0)) < _AOI_LIVE_WIN_S:
            try:
                au = "http://" + _AOI_HOST + ":%d/picture?kind=anno" % port
                with urllib.request.urlopen(
                        urllib.request.Request(au, headers={"User-Agent": "zmax-station"}), timeout=10) as r3:
                    if r3.status == 200:
                        ab = r3.read()
                        _put(anno_name, ab, time.time(), len(ab) / 1024.0, src_age_s=_hdr_age(r3.headers))
                        _aoi_note(port, anno={"http": 200, "kb": round(len(ab) / 1024.0, 1),
                                              "boxes": r3.headers.get("X-Anno-Boxes"),
                                              "verdict": r3.headers.get("X-Anno-Verdict"),
                                              "age_s": r3.headers.get("X-Anno-Age-S"),
                                              "mem_key": r3.headers.get("X-Frame-Mem-Key"),
                                              "note": r3.headers.get("X-Anno-Note") or "",
                                              "url": au})
            except Exception as e:                                                # noqa: BLE001
                _aoi_note(port, anno={"http": 0, "err": str(e)[:100], "url": "GET %s" % (port,)})

        if _watching:
            _STOP.wait(0.01)
        else:
            time.sleep(max(0.05, max(0.2, 1.0 / max(0.1, fps)) - (time.time() - t0)))
        try:
            with urllib.request.urlopen(vurl, timeout=6) as r:
                v = json.loads(r.read().decode("utf-8", "ignore"))
            _aoi_note(port, verdict=v)
        except Exception as e:                                                    # noqa: BLE001
            _aoi_note(port, verdict_err=str(e)[:100])


def _aoi_capture(port: int, name: str, timeout: float = 90.0) -> dict:
    """「拍帧」: 让工控机**现拍一张** —— 这是**有副作用**的动作(现场真的拍一张并跑检测),
    所以只能由人点按钮触发, 绝不自动轮询。回执里若带图(base64 或直接图片字节)就存成该路帧。

    两条路实测口径不同(别照抄):
      · 10082 金手指: 服务自己的 404 提示就是「先 POST /capture_detect 或 **GET /picture?grab=1**」
        ⇒ 用 GET /picture?kind=origin&grab=1, 响应体直接是图片。**平时不要带 grab**(那会拍照)!
      · 10083 表面: 只有 POST /capture_detect, 回执是个 JSON(可能带 base64 图)。
    """
    if port == 10082:
        url = "http://" + _AOI_HOST + ":%d/picture?kind=origin&grab=1" % port
        how, method = "GET /picture?grab=1", "GET"
    else:
        url = "http://" + _AOI_HOST + ":%d/capture_detect" % port
        how, method = "POST /capture_detect", "POST"
    try:
        if method == "POST":
            req = urllib.request.Request(url, data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "zmax-station"})
        else:
            req = urllib.request.Request(url, headers={"User-Agent": "zmax-station"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            code = r.status
            raw = r.read()
    except urllib.error.HTTPError as e:
        return {"ok": False, "http": e.code, "how": how,
                "msg": (e.read()[:300].decode("utf-8", "ignore"))}
    except Exception as e:                                                        # noqa: BLE001
        return {"ok": False, "http": 0, "how": how, "msg": str(e)[:200]}
    out = {"ok": code == 200, "http": code, "bytes": len(raw), "how": how, "msg": ""}
    try:
        j = json.loads(raw.decode("utf-8", "ignore"))
    except Exception:                                                             # noqa: BLE001
        j = None
    if isinstance(j, dict):
        out["msg"] = str(j.get("msg") or j.get("message") or j.get("error") or "")[:200]
        for k in ("image_base64", "image_b64", "jpeg_base64", "jpg_base64", "image"):
            v = j.get(k)
            if isinstance(v, str) and len(v) > 500:
                try:
                    img = cv2.imdecode(np.frombuffer(base64.b64decode(v.split(",")[-1]),
                                                     np.uint8), cv2.IMREAD_COLOR)
                    if img is not None:
                        _put_aoi_pair(port, name, img)
                        out["got_image"] = True
                except Exception as e:                                            # noqa: BLE001
                    out["msg"] = (out["msg"] + " | base64 解图失败: " + str(e)[:80])[:240]
                break
    if not out.get("got_image"):          # 直接返回图片字节(GET /picture?grab=1 就是这种)
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is not None:
            _put_aoi_pair(port, name, img)
            out["got_image"] = True
            out["shape"] = [int(img.shape[0]), int(img.shape[1])]
    if out.get("ok") and not out.get("got_image"):
        # v4(表面/金手指): /capture_detect 回执不带图, 但拍完内存里就有照片了
        #  ⇒ 顺手 GET 一次 /picture 把图取回来(这一步是只读取图, 不会再拍)
        try:
            gurl = "http://" + _AOI_HOST + ":%d/picture?kind=%s" % (
                port, "crop" if port == 10083 else "origin")
            with urllib.request.urlopen(
                    urllib.request.Request(gurl, headers={"User-Agent": "zmax-station"}),
                    timeout=min(30.0, timeout)) as r:
                if r.status == 200:
                    img = cv2.imdecode(np.frombuffer(r.read(), np.uint8), cv2.IMREAD_COLOR)
                    if img is not None:
                        _put_aoi_pair(port, name, img)
                        out["got_image"] = True
                        out["shape"] = [int(img.shape[0]), int(img.shape[1])]
                        out["via"] = gurl
        except Exception as e:                                                # noqa: BLE001
            out["msg"] = (out.get("msg") or "" + " | 拍后取图失败: " + str(e)[:80])[-240:]
    _aoi_note(port, last_capture=out)
    return out


def _tail(path: str, off: int, limit: int = 8192) -> str:
    """读 from offset 的新内容 (给"下发后等执行器回执"用, 不依赖时间戳解析)"""
    try:
        with open(path, "rb") as f:
            f.seek(off)
            return f.read(limit).decode("utf-8", "ignore")
    except Exception:                                                             # noqa: BLE001
        return ""


def _beep_alive() -> bool:
    """🚨 移动/抬升警报服务(tools/motion_beep.py)是否在跑 —— **抬升的前置条件**判据。

    口径(2026-10-09 现场): 抬升是现场授权动作, **警报是它的前置条件**(老倪: 「有警报就可以,
    我授权了, 当然可以抬升」)。警报服务不在线 ⇒ 抬升一律拒发, 绝不放「无声抬升」过去。
    判据 = 扫 /proc/<pid>/cmdline 里是否有进程在跑 motion_beep.py(与 motion_beep_start.sh 的
    pgrep -f 同口径); 不在请求路径里 fork 子进程, 免得在 HTTP 处理里起进程/踩音频环境。
    ⚠️ 只判进程存活, 不判其位姿通道是否新鲜(motion_beep 位姿读不到会自行静音) —— 见报告已知残留。
    """
    try:
        pids = os.listdir("/proc")
    except OSError:
        # Windows 没有 /proc: 用 Win32_Process 找 motion_beep.py / motion_beep_win.py
        try:
            import subprocess as _sp
            _ps = ("Get-CimInstance Win32_Process | Where-Object { ($_.CommandLine -like '*motion_beep.py*' "
                   "-or $_.CommandLine -like '*motion_beep_win.py*') "
                   "-and $_.Name -notin @('powershell.exe','bash.exe','cmd.exe','sh.exe','conhost.exe') } "
                   "| Select-Object -First 1 -ExpandProperty ProcessId")
            _si = None
            if os.name == "nt":
                _si = _sp.STARTUPINFO()
                _si.dwFlags |= _sp.STARTF_USESHOWWINDOW
                _si.wShowWindow = 0
            _o = _sp.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _ps],
                         capture_output=True, text=True, timeout=6,
                         encoding="utf-8", errors="replace",
                         creationflags=(getattr(_sp, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0),
                         startupinfo=_si).stdout.strip()
            return _o.isdigit()
        except Exception:
            return False
    for _p in pids:
        if not _p.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % _p, "rb") as f:
                if "motion_beep.py" in f.read().decode("utf-8", "replace"):
                    return True
        except OSError:
            continue
    return False


def _daemon_has_feature(name: str, max_age_s: float = 3600.0) -> bool:
    """执行器自报能力(l2_features.json, 由 daemon 启动时写)。

    🆕 2026-11-11: 绝对位姿上线时踩到的真风险 —— 老版执行器不认识 spec.pose6, 会落到
    line_abs 的默认点(home): 演练回执里目标变成 (0.6639,-0.0293,0.2935), 与页面输入无关,
    而页面看不出差别 ⇒ 一授权真动就是往 home 飞。所以**下发前先问执行器支不支持**。
    """
    p = os.path.join(os.path.dirname(_L2_FIFO), "l2_features.json")
    try:
        if (time.time() - os.path.getmtime(p)) > max_age_s:
            return False
        d = json.load(open(p, encoding="utf-8")) or {}
        return bool(d.get(name))
    except Exception:                                                        # noqa: BLE001
        return False


def _ctl_move(req: dict) -> dict:
    """🕹 手动点动: 白名单校验 → 双重授权 → 限流 → 写执行器 FIFO → **等回执**。

    返回里一定带 `lines`(执行器的原始日志行) —— 老倪口径: 点了必须有结果, 而且是可复制的证据,
    不是"已发送"这种自报。
    """
    sid = str(req.get("skill") or "")
    # 🆕 2026-11-11 绝对位姿输入: 先把 6 个数字解析干净并过量纲/Δ 闸, 再进通用授权链。
    #   手输 596→5.96 这种量纲错误, 靠人眼看不住 —— 这里直接拒, 不进 FIFO。
    _v6, _pose_raw, _dmm = None, "", None
    if sid == "L2.goto_tcp_abs":
        _pose_raw = str(req.get("pose") if req.get("pose") is not None else "").replace("，", ",").strip()
        _parts = [x for x in _pose_raw.replace(" ", ",").split(",") if x != ""]
        try:
            _v6 = [float(x) for x in _parts]
        except (TypeError, ValueError):
            return {"ok": False, "msg": "位姿要 6 个数字(x,y,z 毫米 · a,b,c 度), 收到: %r" % _pose_raw}
        if len(_v6) != 6:
            return {"ok": False, "msg": "位姿要 6 个数字(x,y,z,a,b,c), 收到 %d 个: %r" % (len(_v6), _pose_raw)}
        _x, _y, _z, _a, _b, _c = _v6
        if not (-2000.0 <= _x <= 2000.0 and -2000.0 <= _y <= 2000.0 and -300.0 <= _z <= 2300.0):
            return {"ok": False, "msg": "位置超界(毫米): x/y ∈ ±2000, z ∈ -300~2300"}
        if not all(-360.0 <= _v <= 360.0 for _v in (_a, _b, _c)):
            return {"ok": False, "msg": "姿态角超界(度): a/b/c ∈ ±360"}
        if not _daemon_has_feature("pose6"):
            return {"ok": False, "denied": True, "code": 503,
                    "msg": "🚫 执行器还没加载「绝对位姿」能力(缺 zmax_data/l2_features.json 的 pose6 标记): "
                           "先在主机执行 `sudo systemctl restart zmax-l2-daemon`, 再点一次"}

        _pz = _rokae_pose()
        _cur, _cab = _pz.get("xyz") or [], _pz.get("abc_deg") or []
        if not _pz.get("stale") and len([_v for _v in _cur if _v is not None]) == 3:
            _dx = (_x / 1000.0 - _cur[0]) * 1000.0
            _dy = (_y / 1000.0 - _cur[1]) * 1000.0
            _dz = (_z / 1000.0 - _cur[2]) * 1000.0
            _dmm = (_dx * _dx + _dy * _dy + _dz * _dz) ** 0.5
            if _dmm > 300.0:
                return {"ok": False, "msg": "单次平动 %.0fmm 超 300mm 上限(Δ=%+.0f,%+.0f,%+.0fmm): 请分两步走"
                        % (_dmm, _dx, _dy, _dz)}
            if len([_v for _v in _cab if _v is not None]) == 3:
                _da = max(abs(_a - _cab[0]), abs(_b - _cab[1]), abs(_c - _cab[2]))
                if _da > 30.0:
                    return {"ok": False, "msg": "单次姿态变化 %.1f° 超 30° 上限(当前 a/b/c=%s): 请分两步转"
                            % (_da, _cab)}
    _abs = _abs_skills().get(sid)
    if sid not in _CTL_SKILLS and _abs is None:
        return {"ok": False, "msg": "技能 %r 不在手动控制白名单里" % sid}
    if _abs is not None:
        # 🎯 绝对点位技能: 没有数字参数(点位锁在技能定义里) ⇒ 不校验 d_mm/deg
        pname, val = None, 0.0
    else:
        pname, lo, hi = _CTL_SKILLS[sid]
        try:
            val = float(req.get(pname, 0))
        except (TypeError, ValueError):
            return {"ok": False, "msg": "参数 %s 不是数字" % pname}
        if not (lo <= val <= hi):
            return {"ok": False, "msg": "%s=%.1f 超出允许范围 [%d, %d]" % (pname, val, lo, hi)}
    # 🆕 2026-10-13 老倪: 「改变速度的表达, 变成每秒多少毫米, 即 1 10 20 50 100 200, 最大每秒 200 毫米」
    #   页面从此按 **mm/s** 说事 (speed_mm_s); 服务层换算成执行器一直在用的"相对量" units:
    #       units = mm/s / 0.0935     (腿里就是 sp_mm = 0.0935 × units, 见 tools/rokae/l2_transport_sdk.py:406)
    #   旧字段 speed(相对量) 保持原语义不动 —— gs_map_run / loop_points 还在用它, 不能改口径。
    _mm = req.get("speed_mm_s")
    if _mm is None or str(_mm) == "":
        try:
            speed = float(req.get("speed", 8))
        except (TypeError, ValueError):
            speed = 8.0
        speed = max(1.0, min(1000.0, speed))      # 手动控制速度上限(2026-09-30 老倪: 「转速太慢了，加速。别限制，我在现场，安全」)
        speed_mm_s = speed * 0.0935               # 回显口径: 相对量 → mm/s
    else:
        try:
            speed_mm_s = max(1.0, min(1000.0, float(_mm)))    # 上限 1000 mm/s (老倪 2026-10-13「再增加 500 和 1000」)
        except (TypeError, ValueError):
            return {"ok": False, "msg": "speed_mm_s 不是数字"}
        speed = max(1.0, min(11000.0, round(speed_mm_s / 0.0935, 1)))   # units 上限 = 1000mm/s ÷ 0.0935
    #   口径: 页面档位 8/60/200/500 + 可自己填数字; 上限定 1000(相对量, 线性实测 ≈0.0999mm/s 每单位,
    #   即 speed=1000 ≈ 100mm/s) —— 真正的物理上限由控制器自己的关节限速兜, 这里只挡住"填错量级"。
    #   实测基线: speed=60 → 腕部 10° 花 ~10s (~1°/s), 所以想快 5 倍就用 300。
    # 🔐 2026-10-01 修正(老倪: 「手机远程解除授权不好用」): 原来这里读 _CTL["motion"] —— 那个标志只在
    #   启动时按 --ctl-motion 设一次, **撤销后不会变** ⇒ 撤销只写进授权对象(执行器 epoch 会拦住),
    #   页面与这里的判断却永远显示"已授权"。现在统一改读**唯一依据** _auth_info()["armed"](窗口内 且 未撤销)。
    want_real = bool(req.get("arm")) and bool(_auth_info().get("armed"))
    if want_real and not _auth_info()["armed"]:
        # 🔐 现场安全: 真动必须由人显式授权(且授权未过期)。拒绝时**明确告诉怎么授权**, 不给含糊的失败。
        _win = float(_CTL_AUTH["window"]) / 60.0
        return {"ok": False, "denied": True, "code": 403, "auth": _auth_info(),
                "msg": "未授权真动(现场安全): 先点页面上『🔓 授权真动』并二次确认(现场确认无人), "
                       "再操作; 授权 %.0f 分钟后自动失效" % _win}
    cmd = {"skill": sid, "speed": speed} if pname is None else {"skill": sid, pname: val, "speed": speed}
    if _v6 is not None:
        # 绝对位姿: 执行器 build_move 见到 pose6 就直接走 /move_pose(位置+姿态一次到位)
        cmd["pose6"] = [round(v, 4) for v in _v6]
        cmd["manual_point"] = True          # 与"点1"同口径: 人工单点回位(抬升闸不硬拦, 绝对值红线照旧)
        if _dmm is not None:
            cmd["req_d_mm"] = round(_dmm, 1)
    # 🧭 2026-10-18 老倪: 「步长…补上」+「要在 trace 和信号分析看到 plan 节点的信号」——
    #   把**页面口径**一起带给执行器 (mm/s 与步长), 让它落进段表 req_* 字段;
    #   执行器只读不用 (真实速度仍用换算后的 speed), 纯溯源, 零行为变化。
    try:
        cmd["speed_mm_s"] = round(float(speed_mm_s), 3)
    except Exception:                                                        # noqa: BLE001
        pass
    if pname == "d_mm":
        try:
            cmd["d_mm"] = float(val)
        except Exception:                                                    # noqa: BLE001
            pass
    # 🧗 2026-10-12 老倪: 「点击 安全点1 就要移动到这个点」—— 安全点/准备点这类**目标本身就更高**的点,
    #   计划里必带一段上升(实测 准备点 z=0.4172 → 安全点1 z=0.6362 = **+219mm**), 会被「升高 >10cm 必须先问人」
    #   的闸拦住(那条规矩来自 2026-10-01 碰撞)。规矩不改, 但必须给人一条**显式**放行通道:
    #   请求里带 allow_climb_mm=<现场确认的净空高度>才放行(不带 ⇒ 照旧拦)。上限 1000mm 挡填错量级。
    try:
        # 🖐 2026-10-12 老倪点头: 页面点"已记的点"时带 manual_point=1 ⇒ 执行器按"人工单点回位"处理
        #   (抬升闸不硬拦 + 限速 + 相对下向守卫不拦; 绝对值红线 z_floor/包络/天花板/VL 快层全照旧)
        if req.get("manual_point"):
            cmd["manual_point"] = True
        _ac = req.get("allow_climb_mm")
        if _ac is not None and str(_ac) != "":
            cmd["allow_climb_mm"] = max(0.0, min(1000.0, float(_ac)))
    except (TypeError, ValueError):
        return {"ok": False, "msg": "allow_climb_mm 不是数字"}
    if not want_real:
        cmd["dry"] = True
        why = "服务未授权真动(--ctl-motion)" if not _CTL["motion"] else "未授权真动(只算目标, 不下发)"
    else:
        why = ""
        gap = time.time() - float(_CTL["last_real"])
        _is_grip = ("grip" in sid) or ("夹爪" in sid)
        if (not _is_grip) and gap < float(_CTL["min_gap"]):
            return {"ok": False, "msg": "太快了(距上一条 %.1fs < %.1fs), 防连点把臂当摇杆刷"
                    % (gap, _CTL["min_gap"])}
    # 🔐 带上"签发时的授权 epoch": 执行器下发前会比对; 撤销 (+1) 后旧命令一律作废(在途也能拦)
    try:
        cmd["auth_epoch"] = CA.epoch() if CA is not None else None
    except Exception:                                                   # noqa: BLE001
        cmd["auth_epoch"] = None
    # 🚨 抬升前置条件(2026-10-09): 抬升是现场授权动作, **警报是它的前置条件**。警报服务
    #    (tools/motion_beep.py, 判据 vz_ema > 0.30mm/s ⇒ 抬升警报音) 不在线 ⇒ 拒绝下发抬升,
    #    绝不放「无声抬升」过去。选"拒绝"而非"请求里自动拉起": HTTP 处理路径 fork 常驻音频
    #    进程不稳(音频环境/重复起/静默失败反倒更危险), 且失败朝安全侧(不放行)。恢复方式写在文案里。
    if sid == "L2.lift" and want_real and not _beep_alive():
        return {"ok": False, "denied": True, "code": 503, "auth": _auth_info(),
                "msg": "🚫 抬升前置条件未满足: 警报服务(移动提示音 motion_beep.py)不在线 ⇒ 拒发抬升。"
                       "请先在工控机执行 `bash tools/motion_beep_start.sh`, 再重试抬升"}
    # 🪟 Windows 版没有 l2_daemon(FIFO 通道), 但平动技能可以直接翻译成 8797 的 move_rel 下发
    if os.name == "nt":
        _ros, _axis = (_skill_axis_map().get(sid) or (None, None))
        _pname = ((_CTL_SKILLS.get(sid) or ("d_mm", 0, 0))[0]) or "d_mm"
        try:
            _d = abs(float(req.get(_pname) or 0))
        except (TypeError, ValueError):
            _d = 0.0
        _MAP = {"x_pos": ("dx", 1), "x_neg": ("dx", -1), "y_pos": ("dy", 1),
                "y_neg": ("dy", -1), "z_pos": ("dz", 1), "z_neg": ("dz", -1)}
        if _ros == "line_rel" and _axis in _MAP and _d > 0:
            _key, _sgn = _MAP[_axis]
            _cap = min(_d, 5.0)
            _payload = {"speed": 5.0, "max_mm": _cap + 0.01, _key: _sgn * _cap, "dry": (not want_real)}
            try:
                import urllib.request as _urq
                _rq = _urq.Request("http://127.0.0.1:8797/api/arm/move_rel",
                                   data=json.dumps(_payload).encode("utf-8"), method="POST",
                                   headers={"Content-Type": "application/json"})
                with _urq.urlopen(_rq, timeout=140) as _rh:
                    _mv = json.loads(_rh.read().decode("utf-8", "ignore") or "{}")
            except Exception as e:                                       # noqa: BLE001
                return {"ok": False, "msg": "Windows 直连移动失败: %s" % str(e)[:160]}
            if _mv.get("ok"):
                _CTL["last_real"] = time.time()
                return {"ok": True, "direct": True, "skill": sid, "axis": _axis,
                        "d_mm": round(_sgn * _cap, 3), "clipped": abs(_cap - _d) > 1e-6,
                        "move": _mv, "msg": "Windows 直连: %s %.2fmm 已下发" % (_axis, _cap)}
            return {"ok": False, "direct": True, "skill": sid,
                    "msg": "8797 拒绝: %s" % str((_mv.get("raw_tail") or _mv.get("err") or _mv))[-200:]}
        # 🔄 旋转类 (L2.rot_a/b/c_pos|neg): 走 8797 新增的 rot_rel —— 读当前 RPY 改一个角再 move-abs
        if _ros == "pose_rot" and _axis in ("a", "b", "c"):
            try:
                _deg = abs(float(req.get("deg") or 5.0))
            except (TypeError, ValueError):
                _deg = 5.0
            _sign = 1.0 if sid.endswith("_pos") else -1.0
            _cap = min(_deg, 5.0) * _sign
            _rp = {"axis": _axis, "deg": _cap, "speed": 5.0, "dry": (not want_real)}
            try:
                import urllib.request as _ur2
                _rq2 = _ur2.Request("http://127.0.0.1:8797/api/arm/rot_rel",
                                    data=json.dumps(_rp).encode("utf-8"), method="POST",
                                    headers={"Content-Type": "application/json"})
                with _ur2.urlopen(_rq2, timeout=160) as _rh2:
                    _rv = json.loads(_rh2.read().decode("utf-8", "ignore") or "{}")
            except Exception as e:                                       # noqa: BLE001
                return {"ok": False, "direct": True, "skill": sid,
                        "msg": "Windows 旋转下发失败: %s" % str(e)[:160]}
            if _rv.get("ok"):
                _CTL["last_real"] = time.time()
                return {"ok": True, "direct": True, "skill": sid, "axis": _axis,
                        "deg": round(_cap, 2), "clipped": abs(_cap) < _deg - 1e-9,
                        "rot": _rv, "msg": "Windows 直连旋转: %s 轴 %+.2f° 已下发" % (_axis.upper(), _cap)}
            return {"ok": False, "direct": True, "skill": sid,
                    "msg": "8797 拒绝旋转: %s" % str((_rv.get("raw_tail") or _rv.get("err") or _rv))[-200:]}
        return {"ok": False, "direct": True, "skill": sid,
                "msg": "Windows 版无 l2_daemon: 平动(x/y/z)与旋转(A/B/C 轴)可直连执行; "
                       "其余技能(回位/夹爪/示教点)仍需 Linux 端执行器"}

    try:
        fd = os.open(_L2_FIFO, os.O_WRONLY | os.O_NONBLOCK)
    except OSError as e:
        return {"ok": False, "msg": "执行器 FIFO 无法打开(%s) —— L2 常驻执行器没在跑?" % e}
    off = 0
    try:
        off = os.path.getsize(_L2_LOG)
    except OSError:
        pass
    try:
        os.write(fd, (json.dumps(cmd, ensure_ascii=False) + "\n").encode("utf-8"))
    except OSError as e:
        os.close(fd)
        return {"ok": False, "msg": "写入执行器失败: %s" % e}
    os.close(fd)
    if want_real:
        _CTL["last_real"] = time.time()
    # 等回执: 执行器要先直读真值位姿再算目标, 实测 1~3s
    buf, t0 = "", time.time()
    while time.time() - t0 < 9.0:
        time.sleep(0.4)
        buf += _tail(_L2_LOG, off)
        if sid in buf and ("受理" in buf or "拒绝" in buf or "失败" in buf):
            break
    lines = [l.strip() for l in buf.splitlines() if l.strip()][-6:]
    # 🛡 语义层(VL)在场时: 执行器先「告知 VL」并等针对本次动作的裁决(实测 45~190s, 上限 300s) ——
    #    这 9s 窗口里只会有「目标 / 告知 VL」两行。如实报「执行器已收到, 在等裁决」,
    #    **不冒充当次已下发**(也不让现场把"还没动"当成"点了没反应/坏了"); 页面继续追 /ctl/log
    #    直到出现「受理: 已下发」或「🛑 被拦(...) ⇒ 拒发」那一行。
    _pend = bool(buf) and ("受理" not in buf) and ("等针对该动作的裁决" in buf or "告知 VL" in buf)
    _par = ({"pose": _pose_raw, "d_mm": (None if _dmm is None else round(_dmm, 1))}
            if _v6 is not None else ({} if pname is None else {pname: val}))
    out = {"ok": True, "dry": not want_real, "skill": sid, "param": _par, "speed": speed,
           "speed_mm_s": round(speed_mm_s, 1),
           "pending": bool(_pend and want_real),
           "msg": ("⏳ 执行器已收到: 正在等安全裁决(最多 300s, 实测 45~190s) — 机械臂还没动, 继续追裁决"
                   if _pend else (("演练(未下发): %s" % why) if not want_real else "已下发(真动)")),
           "elapsed_s": round(time.time() - t0, 2), "lines": lines}
    rec = {"t": time.time(), "skill": sid, "param": _par, "speed": speed,
           "speed_mm_s": round(speed_mm_s, 1),
           "dry": not want_real, "lines": lines}
    _CTL["last"] = {"t": rec["t"], "skill": sid, "dry": not want_real, "ok": True,
                    "pending": out["pending"], "msg": out["msg"], "lines": lines}
    try:
        with open(_CTL_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return out


def _depth_src_dead(threshold: float = _DEPTH_DEAD_S):
    """🌈 深度源是否已断: 返回 (dead, 断了多少秒)。

    判据 = **源文件龄**(容器 ros_depth_stream 落的 depth_meta.json / depth_raw.npy) ——
    源停写就说停写。绝不能因为它最后一帧还在帧槽里, 就把那张旧图报成"在线/0.0s"。
    """
    now = time.time()
    for p in (DEPTH_META, DEPTH_NPY):
        try:
            age = now - os.path.getmtime(p)
        except OSError:
            continue
        return bool(age > threshold), round(age, 1)
    return True, -1.0            # 文件都不在 = 从来没起过/已被删


def _rokae_pose() -> dict:
    """🦾 手动控制台显示的机械臂位姿 —— **ROKAE SDK 直采** (绕开已死的 DDS 话题)。

    源: ~/zmax/zmax_data/rokae_sdk/tcp_out/latest.json (常驻容器 rokae_tcp_sampler, 5Hz,
    frame=base_link, src=rokae_xcoresdk/endInRef)。字段 ts/t/x/y/z/rx/ry/rz/qx/qy/qz/qw。

    ⚠️ 判真口径: **文件龄 >10s 即判失效**(stale=True) —— 页面据此显示「源已静止 Ns」,
    绝不把停更 15 小时的旧值当实时位姿报出去(原先就是这个毛病)。
    """
    d = _read_json(ROKAE_TCP_JSON, None)
    src_tag = "ROKAE SDK 直采 (rokae_tcp_sampler 5Hz · endInRef)"
    try:
        file_age = round(time.time() - os.path.getmtime(ROKAE_TCP_JSON), 2)
    except OSError:
        file_age = -1.0
    # 文件不存在/陈旧 ⇒ 回退 Orin 珞石桥直连(同口径 endInRef), 页面才有实时位姿
    if not isinstance(d, dict) or file_age < 0.0 or file_age > ROKAE_TCP_MAX_AGE_S:
        _rec, _oerr = _orin_tcp_http()
        if isinstance(_rec, dict):
            d, file_age = _rec, 0.0
            src_tag = "Orin 桥直连 (珞石 endInRef · 5Hz)"
        elif not isinstance(d, dict):
            return {"xyz": None, "quat": None, "age_s": -1.0, "file_age_s": -1.0,
                    "stale": True, "frame_id": "", "src": "ROKAE SDK 直采 (文件不可读 · Orin 桥也不通)",
                    "src_file": ROKAE_TCP_JSON,
                    "err": "latest.json 不存在 · 桥读不到(%s)" % str(_oerr)[:80]}
    stale = (file_age < 0.0) or (file_age > ROKAE_TCP_MAX_AGE_S)
    # 🅰️🅱️🅲 a b c = SDK 原生 p6[3..5] (endInRef 世界系欧拉角), 示教器/产线 /robot/tcp_pose 同口径。
    #    单位 rad, 页面上给度 —— **直接透传, 不由我方从四元数反算**(反算只在需要比对方便时用,
    #    已实测: quat 按 ZYX(绕X→Y→Z 命名) 反算与原生 abc 差 ≤1e-6 rad)。
    _abc = [d.get("rx"), d.get("ry"), d.get("rz")]
    return {
        "xyz": [d.get("x"), d.get("y"), d.get("z")],
        "abc_rad": _abc,
        "abc_deg": [None if v is None else round(math.degrees(v), 3) for v in _abc],
        "abc_src": "SDK 原生 p6[3..5] endInRef (与示教器/产线 /robot/tcp_pose 同口径)",
        "quat": [d.get("qx"), d.get("qy"), d.get("qz"), d.get("qw")],
        "age_s": _age(d.get("ts")),          # 数据自身时间(ts)的年龄
        "file_age_s": file_age,              # 采样器最后一次落盘的年龄(判失效用它)
        "stale": bool(stale),
        "frame_id": d.get("frame", ""),
        "src": src_tag,
        "src_file": ROKAE_TCP_JSON,
        "err": "" if not stale else "位姿源已静止 %.1fs (>%.0fs 判失效)" % (file_age, ROKAE_TCP_MAX_AGE_S),
    }


COLLISION_LEDGER = os.path.expanduser("~/zmax/zmax_data/collision_points.json")


def _collisions(limit: int = 80) -> list:
    """🔴 碰撞点台账 (2026-10-01 老倪: 「增加技能, 记录所有碰撞点…显示在右上角实时位姿下面, 紧挨着,
    红色字体, 小窗口, 高度与实时位姿一样, 可以拖动显示所有碰撞点, 最上面显示最新的」)。

    数据源: 控制器报警日志缓存 `state.json.recent`(rokae_tcp_sampler 1Hz 采, 原生 #30400/#13036)
            + 撞后**立刻**采到的 TCP 位姿真值(SDK 直采)。
    口径(不编): 只有「撞后 90s 内」首次看到该条目才采位姿 —— 碰撞会触发柔顺停止, 臂停住 ⇒ 那时的位姿≈碰撞点;
    更早的历史条目采不到位姿 ⇒ 如实记 "位姿未采到", 不拿现在的位姿冒充过去。
    #13036(RSC)与 #30400(力矩超限)常是同一次碰撞的两行 ⇒ 5s 内配对, 只留一行。
    """
    import re

    def _code_int(_x):
        """台账 code 既可能是数字(30400)也可能是字符串('COLLISION') ⇒ 不能直接 int()。
        2026-10-25 实测: 一条手写的 COLLISION 记录让 /stats 整个 500, 页面状态刷不出来。"""
        try:
            return int(_x.get("code") or 0)
        except (TypeError, ValueError):
            return -1

    led = []
    try:
        if os.path.exists(COLLISION_LEDGER):
            led = json.load(open(COLLISION_LEDGER, encoding="utf-8")) or []
    except Exception:
        led = []
    have = {x.get("ts") for x in led}
    stj = _read_json(os.path.expanduser("~/zmax/zmax_data/rokae_sdk/tcp_out/state.json"), {}) or {}
    now = time.time()
    new = []
    for r in (stj.get("recent") or []):
        try:
            rid = int(r.get("id"))
        except Exception:
            continue
        ts = str(r.get("ts") or "")
        if not ts or ts in have or rid not in (30400, 13036):
            continue
        new.append((ts, rid, str(r.get("content") or "")))
    # #13036 若 5s 内有 #30400 ⇒ 同一次碰撞, 丢掉 RSC 那行
    keep = []
    for ts, rid, content in new:
        if rid == 13036:
            try:
                t0 = time.mktime(time.strptime(ts, "%Y-%m-%d %H:%M:%S"))
            except Exception:
                t0 = 0
            _pool = [(t1, r1) for t1, r1, _ in new if r1 == 30400] + \
                    [(str(x.get("ts")), _code_int(x)) for x in led if _code_int(x) == 30400]
            if any(abs(t0 - time.mktime(time.strptime(t1, "%Y-%m-%d %H:%M:%S"))) <= 5
                   for t1, r1 in _pool):
                continue
        keep.append((ts, rid, content))
    for ts, rid, content in keep:
        joint = ""
        m = re.search(r"关节\[(\d+)\s*\]", content) or re.search(r"(\d)\s*轴关节传动力矩", content)
        if m:
            joint = "J" + m.group(1)
        tor = lim = None
        m = re.search(r"测量值为\s*([\d.]+)\s*Nm.*?限定力矩\s*([\d.]+)\s*Nm", content)
        if m:
            tor, lim = float(m.group(1)), float(m.group(2))
        pose, note = {}, ""
        try:
            tstamp = time.mktime(time.strptime(ts, "%Y-%m-%d %H:%M:%S"))
        except Exception:
            tstamp = 0
        # 采集窗口 90s → 300s (2026-10-01: 08:51:21 那次因为窗口太窄漏了位姿)
        if tstamp and (now - tstamp) <= 300:
            pj = _read_json(ROKAE_TCP_JSON, {}) or {}
            if pj.get("x") is not None and (now - float(pj.get("ts") or 0)) <= 10:
                pose = {k: round(float(pj[k]), 5) for k in ("x", "y", "z", "rx", "ry", "rz")
                        if pj.get(k) is not None}
        if not pose:
            note = "位姿未采到(发现该条目时已超 300s / 位姿源不新鲜)"
        led.append({"ts": ts, "code": rid, "joint": joint, "torque": tor, "limit": lim,
                    "content": content[:180], "pose": pose, "pose_note": note})
        have.add(ts)
    if new:
        try:
            led = sorted(led, key=lambda x: str(x.get("ts") or ""), reverse=True)
            tmp = COLLISION_LEDGER + ".tmp"
            json.dump(led, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            os.replace(tmp, COLLISION_LEDGER)
        except Exception:
            pass
    led = sorted(led, key=lambda x: str(x.get("ts") or ""), reverse=True)
    # 读时去重(幂等): #13036 与前后的 #30400 是同一次碰撞 ⇒ 只留 #30400 那行(带力矩数值)
    def _sec(x):
        try:
            return time.mktime(time.strptime(str(x.get("ts")), "%Y-%m-%d %H:%M:%S"))
        except Exception:
            return 0.0
    _t304 = [_sec(x) for x in led if _code_int(x) == 30400]
    led = [x for x in led
           if not (_code_int(x) == 13036 and any(abs(_sec(x) - t) <= 5 for t in _t304))]
    return led[:limit]


def _gate_state():
    """🛡 安全闸现状(只读) —— 页面「安全」区那行提示用。

    老倪 2026-10-12: 「别拦我，有提示就行了。」
      ⇒ 快反射层只提示不拦, 但现场必须**看得见**提示(不许静默)。
    返回 {fast:{safe,why,age_s,unsafe,degraded}, warn_only:{on,by,note,ts_str}, slow_enabled, line}
    """
    d = {"fast": {}, "warn_only": {"on": False}, "slow_enabled": False, "line": "—"}
    try:
        fp = os.path.expanduser("~/zmax/zmax_data/vl_safety_fast.json")
        f = json.loads(open(fp, encoding="utf-8").read())
        d["fast"] = {"safe": bool(f.get("safe")), "why": str(f.get("why") or ""),
                     "age_s": _age(f.get("ts")), "unsafe": f.get("unsafe_cams") or [],
                     "degraded": f.get("degraded_cams") or []}
    except Exception:                                                   # noqa: BLE001
        d["fast"] = {"safe": None, "why": "裁决文件读不到", "age_s": None, "unsafe": [], "degraded": []}
    try:
        wp = os.path.expanduser("~/zmax/zmax_data/vl_fast_warn_only.json")
        w = json.loads(open(wp, encoding="utf-8").read())
        u = w.get("until")
        alive = bool(w.get("enabled")) and (not u or float(u) > time.time())
        d["warn_only"] = {"on": alive, "by": w.get("by"), "note": w.get("note"),
                          "ts_str": w.get("ts_str"), "until_str": w.get("until_str")}
    except Exception:                                                   # noqa: BLE001
        pass
    d["slow_enabled"] = os.environ.get("ZMAX_VL_SLOW", "0").strip().lower() in ("1", "true", "yes", "on")
    f = d["fast"]
    age = ("%.1fs 前" % f["age_s"]) if isinstance(f.get("age_s"), (int, float)) else "帧龄未知"
    if f.get("safe") is None:
        body = "⛔ 读不到画面判据"
    elif f["safe"]:
        body = "✅ 画面判据正常"
    else:
        body = "⚠️ %s" % (f.get("why") or "画面判据异常")[:80]
    tail = []
    if d["warn_only"]["on"]:
        tail.append("只提示·不拦(%s%s)" % (d["warn_only"].get("ts_str") or "开",
                                       " · by=%s" % d["warn_only"]["by"] if d["warn_only"].get("by") else ""))
    else:
        tail.append("拦(拒发)")
    if f.get("degraded"):
        tail.append("降级不否决: %s" % ",".join(f["degraded"]))
    tail.append("裁决 %s" % age)
    d["line"] = "🛡 %s · %s" % (body, " · ".join(tail))
    return d


def _ctl_status() -> dict:
    """页面 1.5s 轮询用的一把抓状态: 三查 + TCP 位姿 + 最近运动 + 各路源心跳。"""
    st = _read_json(ROBOT_STATUS_JSON, {}) or {}
    with _LOCK:
        depth = dict(_DEPTH_INFO)
        aoi = {str(k): dict(v) for k, v in _AOI_INFO.items()}
    now = time.time()
    _d_dead, _d_dead_s = _depth_src_dead()
    return {
        "motion_armed": bool(_auth_info().get("armed")),   # 🔐 唯一依据(窗口内且未撤销), 不再用启动时的静态标志
        "robot": _robot_status(st, now),
        # 🚚 移动执行腿 (2026-10-07): 与 L2 执行器同一开关(env > 文件 > ros) —— 页面直接看得见
        "move_transport": _move_transport_info(),
        # 🦾 位姿真值: 走 SDK 直采文件 (老的 tcp_pose.json 是死数据, 已不读)
        "tcp": _rokae_pose(),
        "motion": _motion_state(),
        "auth": _auth_info(),        # 🔐 真动授权状态(页面横幅/倒计时靠它)
        "depth": dict(depth, age_s=_age(depth.get("t")),
                      dead=_d_dead, dead_s=_d_dead_s),
        "aoi": aoi,
        "last_cmd": dict(_CTL["last"], age_s=_age(_CTL["last"].get("t"))),
        "server_time": now,
        "labels": dict(_CAM_LABEL),
        "exec": _exec_health(),      # 🛠 执行器在不在(页面显示; 离线时按钮点了不动)
        "collisions": _collisions(),  # 🔴 碰撞点台账(右上角实时位姿下面那张红字卡片)
        "gate": _gate_state(),        # 🛡 画面安全闸现状 + 是否"只提示不拦"(2026-10-12 老倪「别拦我, 有提示就行了」)
    }


_EXEC_CACHE = {"t": 0.0, "v": {}}


def _exec_health() -> dict:
    """L2 常驻执行器健康 —— 页面必须能显示"离线"。

    2026-10-01 现场(老倪): 我按安全把执行器停掉后, 页面只有「上电 on · 报警 无」(是 42h 前的旧帧),
    他点回点按钮「没反应」—— 真因(执行器没在跑, FIFO 没人读)页面上一个字都没有。
    ⇒ 状态里显式给 exec.online/pid/skills/log_age_s, 页面在手动控制台顶部显示。
    判据同 keepalive: /proc/*/cmdline 的 argv 以 tools/l2_daemon.py 结尾(不靠 pgrep -f, 免自匹配)。
    """
    now = time.time()
    if _EXEC_CACHE["t"] and now - _EXEC_CACHE["t"] < 5.0:
        return dict(_EXEC_CACHE["v"], cached=True)
    online, pid = False, None
    if os.name == "nt":
        # Windows 没有 /proc ⇒ 走 Win32_Process 查 cmdline(带 5s 缓存, 开销可接受)
        try:
            import subprocess as _sp
            _ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*l2_daemon.py*' "
                   "-and $_.Name -notin @('powershell.exe','bash.exe','cmd.exe','sh.exe','conhost.exe') } "
                   "| Select-Object -First 1 -ExpandProperty ProcessId")
            _si = None
            if os.name == "nt":
                _si = _sp.STARTUPINFO()
                _si.dwFlags |= _sp.STARTF_USESHOWWINDOW
                _si.wShowWindow = 0
            _o = _sp.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _ps],
                         capture_output=True, text=True, timeout=6,
                         encoding="utf-8", errors="replace",
                         creationflags=(getattr(_sp, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0),
                         startupinfo=_si).stdout.strip()
            if _o.isdigit():
                online, pid = True, int(_o)
        except Exception:
            pass
    else:
        try:
            for d in os.listdir("/proc"):
                if not d.isdigit():
                    continue
                try:
                    with open("/proc/%s/cmdline" % d, "rb") as f:
                        argv = f.read().split(b"\0")
                except Exception:
                    continue
                if any(a.endswith(b"tools/l2_daemon.py") for a in argv[1:]):
                    online, pid = True, int(d)
                    break
        except Exception:
            pass
    skills = None
    try:
        with open(os.path.join(_REPO_ROOT, "data/skills/l2_atomic/registry.json"), encoding="utf-8") as f:
            _r = json.load(f)
        _l = _r.get("skills") if isinstance(_r, dict) else _r
        skills = len(_l) if isinstance(_l, list) else None
    except Exception:
        pass
    v = {"online": online, "pid": pid, "skills": skills,
         "log_age_s": (_age(os.path.getmtime(_L2_LOG)) if os.path.exists(_L2_LOG) else -1.0)}
    if os.name == "nt" and not online:
        # Windows 版没有 l2_daemon(命令通道是 Unix FIFO, os.mkfifo 不存在) ⇒ 报"不适用"而非"离线",
        # 免得页面把「位姿移动」这类不依赖 daemon 的按钮也标成红字不能动。
        v["online"] = None
        v["note"] = "Windows 版不提供 l2_daemon（FIFO 通道不支持）"
    _EXEC_CACHE.update({"t": now, "v": v})
    return v


def _robot_status(st: dict, now: float) -> dict:
    """三查(上电/运行/报警) —— 优先走**直连活路**, 话题缓存只保障。

    2026-10-01 老倪: 「我在现场，怎么还是43小时的数据，赶快更新啊」。
    根因: 页面三查只读 Orin 的 /robot_status 话题缓存 (robot_status.json), 而该发布者 09-29 起不再
    通告端点 ⇒ 文件停在 09-29 13:46。而直连采样器 (rokae_tcp_sampler → 192.168.23.160, 5Hz)
    一直新鲜 ⇒ 上电/运行取 SDK 原生, 报警取**控制器日志**(带时间戳的真值, 不推测"无碰撞")。
    报警 id: 13013 = 急停触发 · 13036/30400 = 检测到碰撞/关节力矩超限触发安全停止。
    """
    ds, dst = {}, 0.0
    try:
        _p = os.path.expanduser("~/zmax/zmax_data/rokae_sdk/tcp_out/state.json")
        if os.path.exists(_p):
            ds = _read_json(_p, {}) or {}
            dst = float(ds.get("ts") or 0.0)
    except Exception:                                                 # noqa: BLE001
        ds, dst = {}, 0.0
    if dst > 0 and (now - dst) < 30.0:                                # 直连新鲜 ⇒ 以它为准
        al = ds.get("last_alarm") or {}
        al_age = None
        try:
            if al.get("ts"):
                al_age = now - time.mktime(time.strptime(str(al["ts"]), "%Y-%m-%d %H:%M:%S"))
        except Exception:                                             # noqa: BLE001
            al_age = None
        just = (al_age is not None and 0 <= al_age < 180)             # 3 分钟内的报警才算"当前"
        aid = int(al.get("id") or 0)
        return {
            "ok": True, "src": "rokae_direct(192.168.23.160 · SDK 直读)",
            "power": ds.get("power") or "", "operation": ds.get("op") or "",
            "mode": ds.get("mode") or "",
            "has_error": bool(just), "error_code": (str(aid) if just else ""),
            "error_reason": (al.get("content") or "" if just else ""),
            "error_context": ("controller_log" if just else ""),
            "controller_error_logs": ([al.get("content") or ""] if just else []),
            "estop": bool(just and aid == 13013),                     # 急停触发
            "collision": bool(just and aid in (13036, 30400)),        # 碰撞/安全停止
            "last_alarm": al or None, "last_alarm_age_s": al_age,     # 页面可展示"最近报警"(历史, 不当当前)
            "last_collision": ds.get("last_collision") or None,       # 上一次碰撞(安全停止) —— 老倪: 记住每一次碰撞
            "last_estop": ds.get("last_estop") or None,
            "recent": ds.get("recent") or [],
            "age_s": now - dst,
        }
    return {                                                          # 保障: 旧话题缓存(会标旧值)
        "ok": bool(st.get("success")), "src": "topic_cache(09-29 起停更)",
        "power": st.get("power_state", ""), "operation": st.get("operation_state", ""),
        "has_error": st.get("has_error"), "error_code": st.get("error_code", ""),
        "error_reason": st.get("error_reason", ""), "error_context": st.get("error_context", ""),
        "controller_error_logs": st.get("controller_error_logs") or [],
        "estop": st.get("estop_detected"), "collision": st.get("collision_detected"),
        "last_alarm": None, "last_alarm_age_s": None,
        "age_s": _age(st.get("t")),
    }


def _aoi_note_init() -> None:
    """开局就给两路 AOI 建个状态槽, 免得页面在首帧前读不到键"""
    for port, nm in ((10082, "aoi_gold"), (10083, "aoi_surface")):
        _aoi_note(port, ok=None, src=nm, err="启动中…")


_TCP_LATEST = {"tcp": None, "ts": 0.0, "err": ""}


def _tcp_label(tcp, age) -> str:
    """TCP 标签: 带上是**多久前**的真值 —— 别把缓存值说成实时(老倪口径: 实时数据必须标时间)。"""
    s = "TCP=(%.4f, %.4f, %.4f) 真值" % (float(tcp[0]), float(tcp[1]), float(tcp[2]))
    if age is not None:
        s += " · %.1fs前" % age
    return s


def _tcp_refresher(interval: float = 2.0) -> None:
    """后台刷 TCP 位姿真值, 供叠加循环**非阻塞**取用。

    为什么必须独立成线程(2026-09-27 实测):
      读 TCP 的快速路径是容器写的 tcp_pose.json 缓存; 但 read_tcp 只在缓存
      **新鲜度 ≤1.5s** 时才认它。容器栈一停, 缓存立刻变陈旧 ⇒ 每次都回退到
      `sshpass ssh … ros2 topic echo --once`(单次 0.3~8s)。叠加循环每 2 秒同步
      做一次这种读, 实测把 ov_arm 从 10fps 拖到 **2.1~4.3fps**(中位 3.0)。
      拆成后台线程后: 循环只取最新值 ⇒ 帧率回到上限, TCP 最多旧一个刷新周期
      (标签里会写明是多少秒前的值, 不装实时)。
    """
    while not _STOP.is_set():
        try:
            if _SO is not None:
                v = _SO.read_tcp(timeout=8, allow_ssh=True)
                if v is not None:
                    with _LOCK:
                        _TCP_LATEST["tcp"] = v
                        _TCP_LATEST["ts"] = time.time()
                        _TCP_LATEST["err"] = ""
                elif _TCP_LATEST["tcp"] is None:
                    with _LOCK:
                        _TCP_LATEST["err"] = "读不到 TCP"
        except Exception as e:                                             # noqa: BLE001
            with _LOCK:
                _TCP_LATEST["err"] = str(e)[:80]
        _STOP.wait(max(0.5, interval))


def overlay_worker(src_name: str, fps_cap: float) -> None:
    """
    把 src_name 的最新帧解码, 叠加 data/scene/overlay_spec.json 里的框, 存到 ov_<src>。
    规格每帧重读（文件小，几 KB）⇒ 外部生成器一写就立刻生效，不用重启服务。
    TCP 位姿按 2s 缓存（投影需要；读 Orin 有开销，不能每帧读）。
    """
    out_name = "ov_" + src_name
    tcp, tcp_ts = None, 0.0
    params = [int(cv2.IMWRITE_JPEG_QUALITY), 78]
    last_seq = -1
    while not _STOP.is_set():
        t0 = time.time()
        if _SO is None:
            _STOP.wait(0.5)
            continue
        jpg, seq, ts, src_ts, _ = _get(src_name)
        if jpg is None or seq == last_seq:
            _STOP.wait(0.01)
            continue
        last_seq = seq
        arr = np.frombuffer(jpg, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            continue
        try:
            spec = _SO.load_spec()
            he = _SO.load_handeye()
            # 只有本路真有需要投影的 3D 框时才去读 TCP（读 Orin 有开销；否则白等拖帧率）
            cam_boxes = (spec.get("cameras") or {}).get(src_name, {}).get("boxes") or []
            need_tcp = any(b.get("box3d") for b in cam_boxes)
            if need_tcp:
                # ★ 非阻塞取值: 后台 _tcp_refresher 刷, 本循环绝不在这里等 ssh
                #   (曾同步读 ⇒ ov_arm 被拖到 2.1~4.3fps)
                with _LOCK:
                    tcp = _TCP_LATEST.get("tcp")
                    tcp_age = (time.time() - _TCP_LATEST["ts"]) if _TCP_LATEST["ts"] else None
            else:
                tcp_age = None
            extra: dict = {
                "frame_age": "帧龄 %.1fs · 源 %s" % (max(0.0, time.time() - src_ts),
                                                    time.strftime("%H:%M:%S", time.localtime(src_ts))),
                "handeye": ("手眼 cam→tcp |t|=%.0fmm (%s/%s位姿)"
                            % (np.linalg.norm(he["X"][:3, 3]) * 1000, he.get("method"), he.get("n_poses")))
                           if he["ok"] else "手眼未标定 ⇒ 仿真框无法投影",
                "tcp": (_tcp_label(tcp, tcp_age) if tcp is not None
                        else ("TCP 未读到（仿真投影将跳过）" if need_tcp else "本路无 3D 投影框（不需要 TCP）")),
            }
            # 🧭 把"这一路当前是哪台相机"告诉渲染器 (辅助线只在它当初量的那台相机上画):
            #   只有 local 路有换源概念; 其它路不给 cam_src ⇒ 渲染器不拦(保持原行为)。
            if src_name == "local":
                try:
                    _st = _src_status()
                    extra["cam_src"] = {"kind": _st.get("kind"), "dev": _st.get("dev"),
                                        "name": _st.get("name"), "wh": [img.shape[1], img.shape[0]]}
                except Exception:                                              # noqa: BLE001
                    pass
            # 🧹 2026-10-25 老倪: 「中央相机和手臂相机窗口下面的文字显示，都删掉」
            #   这三路(臂上/本机/中央)的叠加帧一律不烧底部真值带; 深度/AOI 不受影响。
            if src_name in ("arm", "local", "local2"):
                extra["no_band"] = True
            img2, info = _SO.draw_overlay(img, spec, src_name, tcp, extra)
            ok, buf = cv2.imencode(".jpg", img2, params)
            if ok:
                _put(out_name, buf.tobytes(), src_ts, float(buf.size) / 1024.0)
                with _LOCK:
                    _OV_INFO[src_name] = {
                        "drawn": len(info["drawn"]), "skipped": info["skipped"],
                        "origins": {o: sum(1 for d in info["drawn"] if d["origin"] == o)
                                    for o in ("sim", "vlm", "det")},
                        "mode": spec.get("mode"), "source": spec.get("source"),
                        "spec_age_s": round(time.time() - spec.get("ts", 0), 1),
                        "tcp_ok": tcp is not None, "ts": time.time(),
                        # 🖱 可交互 3D 框: 像素几何 + 稳定 id + 已删清单(页面选中/删除用)
                        "boxes": info.get("boxes") or [], "deleted": info.get("deleted") or [],
                        "n_3d": info.get("n_3d", 0), "n_2d": info.get("n_2d", 0),
                        # 🧩 掩膜绑帧口径: 画面已变/无签名而没画的历史分割有几条(页面上要能说清)
                        "seg_stale": info.get("seg_stale", 0), "seg_legacy": info.get("seg_legacy", 0),
                        "guide_off_src": info.get("guide_off_src", 0),
                    }
        except Exception as e:
            with _LOCK:
                _OV_INFO[src_name] = {"error": str(e)[:200], "ts": time.time()}
        dt = time.time() - t0
        if fps_cap > 0 and dt < 1.0 / fps_cap:
            _STOP.wait(1.0 / fps_cap - dt)


# ── ④ 规格生成触发器（页面按钮 → 后台跑，不阻塞请求）──────────────
def _boxes_payload(cam: str = "arm") -> dict:
    """🖱 给页面用的可交互框清单(像素几何 + 稳定 id + 已删清单)。

    优先用叠加线程刚画出来的那份(与画面同帧); 没人看流时叠加线程没跑 ⇒ 现算一遍,
    免得好按钮点了没反应。老倪口径: 工具按钮点了必出结果。
    """
    cam = cam or "arm"
    with _LOCK:
        inf = dict(_OV_INFO.get(cam) or {})
    if inf.get("boxes") or inf.get("drawn") is not None:
        return {"ok": True, "cam": cam, "src": "live", "ts": inf.get("ts"),
                "boxes": inf["boxes"], "deleted": inf.get("deleted") or [],
                "drawn": inf.get("drawn"), "n_3d": inf.get("n_3d"), "n_2d": inf.get("n_2d"),
                "skipped": inf.get("skipped"),
                # 🧩 掩膜绑帧口径: 画面已变/无签名而没画的历史分割有几条
                "seg_stale": inf.get("seg_stale"), "seg_legacy": inf.get("seg_legacy"),
                "guide_off_src": inf.get("guide_off_src"),
                "spec_age_s": inf.get("spec_age_s"), "mode": inf.get("mode")}
    if _SO is None:
        return {"ok": False, "cam": cam, "msg": "scene_overlay 未加载", "boxes": []}
    try:
        spec = _SO.load_spec()
        # TCP 真值: 先用后台线程缓存的那份(与画面同源口径), 没有才同步读一次
        with _LOCK:
            tcp = _TCP_LATEST.get("tcp")
        if tcp is None:
            tcp = _SO.read_tcp(timeout=8, allow_ssh=True)
        # 🐛 2026-10-07: 原来这里拿**全黑图**当画布 ⇒ 掩膜绑帧闸一算签名就判"画面已变",
        #   分割掩膜在框清单里永远不出现(页面就选不中/删不掉)。改成用该路**当前真帧**;
        #   真帧也拿不到才退回黑图(此时分割本来也没有"当前画面"可比)。
        _fj = _get(cam)[0]
        _img0 = None
        if _fj:
            _img0 = cv2.imdecode(np.frombuffer(_fj, np.uint8), cv2.IMREAD_COLOR)
        if _img0 is None:
            _img0 = np.zeros((480, 640, 3), np.uint8)
        # 🧭 框清单也要用同一套"当前相机源"口径, 否则清单里会列出画面上实际没有的辅助线
        _ex: dict = {}
        if cam == "local":
            try:
                _st = _src_status()
                _ex["cam_src"] = {"kind": _st.get("kind"), "dev": _st.get("dev"),
                                  "name": _st.get("name"), "wh": [_img0.shape[1], _img0.shape[0]]}
            except Exception:                                                  # noqa: BLE001
                pass
        _img, info = _SO.draw_overlay(_img0, spec, cam, tcp, _ex)
        return {"ok": True, "cam": cam, "src": "computed", "boxes": info.get("boxes") or [],
                "deleted": info.get("deleted") or [], "drawn": len(info.get("drawn") or []),
                "n_3d": info.get("n_3d", 0), "n_2d": info.get("n_2d", 0),
                "skipped": info.get("skipped"),
                "seg_stale": info.get("seg_stale"), "seg_legacy": info.get("seg_legacy"),
                "guide_off_src": info.get("guide_off_src"),
                "frame": ("live" if _fj else "blank"), "tcp_ok": tcp is not None}
    except Exception as e:                                                        # noqa: BLE001
        return {"ok": False, "cam": cam, "msg": str(e)[:200], "boxes": []}


def _boxes_edit(cam: str, ids, mode: str) -> dict:
    """🗑 删除/恢复叠加框(操作者点选后调用)。

    id 是 `origin|label` (同名重复的加 #2…), 由 `scene_overlay.draw_overlay` 生成 ⇒
    同一件东西在重新生成后 id 仍然一样, 所以"删掉的别再冒出来"能持久, 不靠内存状态。
    """
    cam = cam or "arm"
    ids = [str(i) for i in (ids or []) if str(i).strip()]
    if _SO is None:
        return {"ok": False, "msg": "scene_overlay 未加载"}
    if not ids and mode != "restore_all":
        return {"ok": False, "msg": "没给框 id (先在上面的框上点一下选中)"}
    spec = _SO.load_spec()
    del_map = spec.setdefault("deleted", {})
    cur = set(del_map.get(cam) or [])
    if mode == "delete":
        cur |= set(ids)
    elif mode == "restore":
        cur -= set(ids)
    else:                                  # restore_all
        cur = set()
    del_map[cam] = sorted(cur)
    spec["deleted"] = del_map
    _SO.save_spec(spec)
    # 立刻让页面能核对(不等下一帧叠加)
    with _LOCK:
        inf = _OV_INFO.get(cam)
        if isinstance(inf, dict):
            inf["deleted"] = sorted(cur)
    labels = sorted(x.split("|")[-1] for x in cur)
    return {"ok": True, "cam": cam, "deleted": sorted(cur), "n": len(cur),
            "labels": labels,
            "msg": ("🗑 已删除 %d 个框: %s" % (len(ids), "、".join(i.split("|")[-1] for i in ids)))
            if mode == "delete" else
            ("↩ 已恢复 %d 个框" % len(ids) if mode == "restore"
             else "↩ 已恢复全部（清空删除清单）"),
            "note": "删除只作用于本叠加层, 原始物体没动; 重新标注时会把已删项作为'不要再给'的指示传给大模型"}


def _deleted_labels(cam: str = "arm") -> list:
    if _SO is None:
        return []
    try:
        spec = _SO.load_spec()
        return sorted({x.split("|")[-1] for x in ((spec.get("deleted") or {}).get(cam or "arm") or [])})
    except Exception:                                                             # noqa: BLE001
        return []


_GEN_STATE = {"busy": None, "last": None, "ts": 0.0}
_GEN_KINDS = {"sim": "仿真场景投影", "scene": "场景契约", "vlm": "L5 大模型理解", "det": "真机检测"}

# 🧩 开放词汇分割 (SAM3) —— L2 感知原语的服务化调用 (2026-09-29)
#   为什么走独立进程: SAM3 = 848M/1008px, 显存 ≈2GB, 与推流/GUI 同进程会打架
#   (本机红线: 同刻仅一模型进程) ⇒ 真执行件是常驻服务 `tools/sam3_seg.py --serve --port 8796`,
#   这里只做**转发 + 落规格**(origin='seg', kind='mask'), 失败时如实把原因回给页面。
_SEG_URL = os.environ.get("ZMAX_SEG_URL", "http://127.0.0.1:8796")
# ⚠️ 概念词必须**英文** (2026-09-29 实测: SAM3 文本塔是 CLIP, 中文提示词返回 0 实例; "光模块"→0, "green connector"→6)
# 默认概念 = 实测在这台工位真帧上有命中的三个词 (socket/gripper/optical module 实测 0 实例)
_SEG_DEFAULT_TEXTS = os.environ.get("ZMAX_SEG_TEXT", "green connector,slot,metal pin")
_SEG_STATE = {"at": None, "cam": None, "texts": None, "count": 0, "ms": None, "err": None}


def _seg_run(cam: str = "arm", texts: str = "", three_d: bool = True, timeout: float = 180.0) -> dict:
    """调常驻分割服务: 一帧 + 概念提示词 → 所有实例掩膜, 并写进叠加规格 (origin='seg')"""
    ts = [t.strip() for t in (texts or "").split(",") if t.strip()]
    used_default = False
    if not ts:
        ts = [t.strip() for t in _SEG_DEFAULT_TEXTS.split(",") if t.strip()]
        used_default = True
    body = json.dumps({"cam": cam, "texts": ts, "three_d": bool(three_d),
                       "write_spec": True, "cam_name": cam,
                       "note": "叠加页按钮 🧩 开放词汇分割 (L2/SAM3)"}).encode("utf-8")
    t0 = time.time()
    try:
        req = urllib.request.Request(_SEG_URL + "/seg", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            j = json.loads(r.read().decode("utf-8"))
    except Exception as e:                                                    # noqa: BLE001
        err = "%s: %s" % (type(e).__name__, str(e)[:150])
        _SEG_STATE.update(at=time.strftime("%H:%M:%S"), cam=cam, texts=ts, count=0,
                          ms=None, err=err)
        print("[seg] ✗ 分割服务调用失败: %s (URL %s)" % (err, _SEG_URL), flush=True)
        return {"ok": False, "count": 0, "texts": ts,
                "msg": "分割服务未响应 (%s) — 先起: python tools/sam3_seg.py --serve --port 8796" % err}
    dt = (time.time() - t0) * 1000
    _SEG_STATE.update(at=time.strftime("%H:%M:%S"), cam=cam, texts=ts,
                      count=int(j.get("count") or 0), ms=j.get("ms"),
                      err=None if j.get("ok") else (j.get("err") or "服务返回 ok=false"))
    if not j.get("ok"):
        return {"ok": False, "count": 0, "texts": ts, "msg": "分割失败: %s" % (j.get("err") or j)}
    n3d = sum(1 for it in (j.get("instances") or []) if (it.get("c3d") or {}).get("ok"))
    print("[seg] ✓ %s · 概念=%s · 实例 %d (其中 3D 成功 %d) · 推理 %.0fms · 端到端 %.0fms"
          % (cam, ts, j.get("count") or 0, n3d, j.get("ms") or -1, dt), flush=True)
    return {"ok": True, "count": j.get("count"), "texts": ts, "ms": j.get("ms"),
            "end2end_ms": round(dt), "n_3d": n3d, "size": j.get("size"),
            "ts_used_default": used_default,
            "instances": [{"label": it.get("label"), "score": it.get("score"),
                           "area_px": it.get("area_px"), "box_xyxy": it.get("box_xyxy"),
                           "c3d": (it.get("c3d") if (it.get("c3d") or {}).get("ok") else None)}
                          for it in (j.get("instances") or [])],
            "msg": "🧩 分割完成: 概念 %s → %d 个实例掩膜%s · 推理 %.0fms"
                   % ("/".join(ts), j.get("count") or 0,
                      ("(默认概念)" if used_default else ""), j.get("ms") or -1)}



# 生成卡死上限(秒): VLM 实测 5~120s, 网络最坏 300s(gen_overlay_from_vlm 的 urlopen timeout)
# ⇒ 留足余量; 超了判卡死并自动解锁, 避免 busy 永久占位把 4 个按钮全变哑巴
_GEN_STALE_S = 360.0


def _gen_worker(kind: str, cam: str = "", hint: str = "") -> None:
    """生成一路的来源框。🎥 2026-09-27: 支持按相机生成 ——
    · sim/scene 走真几何投影(手眼) ⇒ **只对臂上相机成立**; 本机/USB 相机如实拒绝, 不假装画得上
    · vlm/det 是纯 2D 视觉 ⇒ 三路相机都能跑
    💬 2026-09-28 老倪: vlm 支持带**现场指示(hint)** 重新标注 —— 人删掉错的框 + 给方向,
       大模型按指示重标; 被删的 label 作为"不要再给"的负项一起传下去。
    """
    cam = cam or "arm"
    try:
        if kind in ("sim", "scene"):
            if cam != "arm":
                r = "✗ %s 只支持臂上相机（仿真框要手眼真几何, 本机/USB 相机未标定）" % _GEN_KINDS[kind]
            else:
                # ⚠️ 2026-09-28 修: 这里是 save_spec(build_from_sim()) **整体覆盖** ——
                #   会把 vlm/det 的框与"已删清单"一起抹掉(页面上表现=点一次「重建仿真元素」,
                #   别家的框全没了, 老倪点一下就能撞上)。改为**按 origin 合并**: 只换 sim。
                fresh = _SO.build_from_sim() if kind == "sim" else _SO.build_from_scene_state()
                fboxes = ((fresh.get("cameras") or {}).get("arm", {}).get("boxes")) or []
                spec = _SO.merge_origin(_SO.load_spec(), "arm", "sim", fboxes,
                                        {"at": time.strftime("%H:%M:%S"), "by": "重建仿真元素",
                                         "src": str(fresh.get("source", ""))[:120], "n": len(fboxes)})
                _SO.save_spec(spec)
                _kept = sorted({b.get("origin") for c in (spec.get("cameras") or {}).values()
                                for b in (c.get("boxes") or [])})
                r = "%s: %d 框 (源 %s) · 保留其它来源 %s" % (
                    _GEN_KINDS[kind], len(fboxes), fresh.get("source"), _kept)
        else:
            mod = __import__("gen_overlay_from_" + ("vlm" if kind == "vlm" else "det"))
            if kind == "vlm":
                r = mod.main_cli(cam=cam, hint=hint, negatives=_deleted_labels(cam))
            else:
                r = mod.main_cli(cam=cam)
    except Exception as e:
        r = "✗ %s/%s: %s" % (kind, cam, str(e)[:180])
    with _LOCK:
        _GEN_STATE.update(busy=None, last=r, ts=time.time())
    print("[gen] %s/%s → %s" % (kind, cam, r), flush=True)


def _spawn_gen(kind: str, cam: str = "", hint: str = "") -> str:
    """启动一次生成。

    ★ 卡死自愈: VLM 走网络(DeepSeek), 单次可长达 120~300s; 若网断/进程被卡,
      busy 标志会永久占位 ⇒ 页面上 4 个按钮全变哑巴(点了没反应)。所以超过
      上限 + 余量还不回收, 就判为卡死并自动解锁, 同时如实报出"上次占了多久"。
    """
    cam = cam or "arm"
    with _LOCK:
        b = _GEN_STATE["busy"]
        age = time.time() - _GEN_STATE.get("ts", 0)
        if b and age > _GEN_STALE_S:
            print("[gen] ⚠ 上一次 %s 已占 %.0fs 未回收(超上限 %.0fs), 判为卡死 → 自动解锁"
                  % (b, age, _GEN_STALE_S), flush=True)
            _GEN_STATE.update(last="⚠ 上一次 %s 卡死 %.0fs 已自动解锁" % (b, age))
            b = None
        if b:
            return "已有生成在跑: %s (已 %.0fs, 上限 %.0fs)" % (b, age, _GEN_STALE_S)
        _GEN_STATE.update(busy="%s/%s" % (kind, cam), ts=time.time())
    threading.Thread(target=_gen_worker, args=(kind, cam, hint), daemon=True).start()
    return "已启动: %s (%s · %s)%s" % (_GEN_KINDS.get(kind, kind), kind, cam,
                                      (" · 带指示「%s」" % hint.strip()[:40]) if (hint or "").strip() else "")


# ── HTTP 服务 ─────────────────────────────────────────────────
PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Z-MAX 旁路调试 · 实时视频流（压缩）</title>
<style>
 body{margin:0;background:#0b0f14;color:#e6edf3;font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif}
 header{padding:10px 14px;background:#111820;border-bottom:1px solid #223}
 h1{margin:0;font-size:16px;font-weight:600}
 .meta{color:#8b98a5;font-size:12px;margin-top:3px}
 .wrap{display:grid;grid-template-columns:1fr;gap:10px;padding:10px}
@media(min-width:900px){.wrap{grid-template-columns:1fr 1fr}}
@media(min-width:1400px){.wrap{grid-template-columns:1fr 1fr 1fr}}
 .card{background:#111820;border:1px solid #223;border-radius:10px;overflow:hidden}
 .card h2{margin:0;padding:8px 12px;font-size:13px;font-weight:600;background:#0e151c;
          border-bottom:1px solid #223;display:flex;justify-content:space-between}
 .tag{font-weight:400;color:#8b98a5;font-size:11px}
 img{display:block;width:100%;height:auto;background:#000}
 .note{padding:8px 12px;color:#8b98a5;font-size:11px;border-top:1px solid #223}
 .motion{margin:0 10px 10px;padding:10px 14px;background:#111820;border:1px solid #223;
         border-radius:10px;display:flex;align-items:center;gap:12px;font-size:14px;
         position:sticky;bottom:0}
 .motion b{color:#7ee787;font-size:15px}
 .dot{width:11px;height:11px;border-radius:50%;background:#555;flex:0 0 auto}
 .dot.on{background:#3fb950;box-shadow:0 0 10px #3fb950}
 .dot.off{background:#6e7681}
 code{color:#7ee787}
</style></head><body>
<header>
  <h1>🎥 Z-MAX 旁路调试 · 实时视频流（压缩版）</h1>
  <div class="meta">手臂相机 = Orin 经 ROS 传来（JPEG 压缩推流） · 本机相机① 已下线（笔记本内置相机整台让给微信/视频通话） · <span id="stat">—</span></div>
</header>
<div class="wrap">
  <div class="card">
    <h2>🦾 手臂相机 <span class="tag" id="t_arm">Orin → 4060</span></h2>
    <img src="/arm.mjpg" alt="arm">
    <div class="note">源: <code>/realsense/color/image_raw</code> (Orin) · 帧龄 <b id="age_arm">—</b></div>
  </div>
  <!-- 🚫 2026-11-24 老倪: 「本机相机 内置这个功能删掉, 不要与我本机的摄像头冲突, 我要用微信视频」
       本机相机① 这一格已移除; 服务以 --no-local 启动, 进程不 open /dev/video0。 -->
  <div class="card">
    <h2>📺 本机相机② <span class="tag" id="t_local2">MAXHUB 电视顶摄</span></h2>
    <img src="/local2.mjpg" alt="local2">
    <div class="note">源: <code>/dev/videoN 或 rtsp://</code> · 帧龄 <b id="age_local2">—</b></div>
  </div>
</div>
<div class="motion" id="motion">
  <span class="dot" id="dot"></span>
  <b id="m_dir">等待动作</b>
  <span id="m_pos">—</span>
  <span id="m_age" class="tag">—</span>
</div>
<script>
async function tick(){
  try{const r=await fetch('/stats');const s=await r.json();
    const a=s.arm,l=s.local,x=s.local2;
    const f=(o)=>{const p=document.getElementById('age_'+o[0]); if(p) p.textContent = o[1] ? (o[1].age_s.toFixed(2)+'s ('+o[1].fps.toFixed(1)+'fps)') : '未接';};
    f(['arm',a]);f(['local',l]);f(['local2',x]);
    const lb=(id,o)=>{const e=document.getElementById(id); if(e&&o&&o.label) e.textContent=o.label;};
    lb('t_arm',a);lb('t_local',l);lb('t_local2',x);
    document.getElementById('stat').textContent =
      (a?`手臂 ${a.kb_per_frame.toFixed(0)}KB/帧 ${a.compress_x.toFixed(0)}x压`:'手臂 -')+
      (l?`  |  相机① ${l.kb_per_frame.toFixed(0)}KB/帧`:'')+
      (x?`  |  相机② ${x.kb_per_frame.toFixed(0)}KB/帧`:'  |  相机② 未接');
  }catch(e){}
  try{const r2=await fetch('/motion');const m=await r2.json();
    const d=document.getElementById('dot');
    if(m.ok){
      document.getElementById('m_dir').textContent = m.dir || m.skill;
      document.getElementById('m_pos').textContent = 'Δ='+m.delta+'mm  pos='+m.pos;
      document.getElementById('m_age').textContent = m.age_s>=0 ? ('下发于 '+m.age_s+'s 前') : '';
      d.className = 'dot ' + (m.age_s>=0 && m.age_s<20 ? 'on' : 'off');
    } else { document.getElementById('m_dir').textContent='未读到动作'; }
  }catch(e){}
}
setInterval(tick,700);tick();
</script></body></html>"""


# ══════════════════════════════════════════════════════════════
# 📱 手机版场景叠加页 (Z-MAX APP 入口的跳转目标)
#    唯一依据 = 仓库 tools/web/scene-overlay.html —— 改完不用重启(按 mtime 重读)
#    为什么由 4060 自己提供: 站点是 HTTPS, 页面里再取 http:// 的 MJPEG
#    属"混合内容"会被浏览器拦死 ⇒ 页面必须跟视频流同源(都是 http, 同一个端口)
# ══════════════════════════════════════════════════════════════
_MOBILE_CACHE = {"t": None, "b": b""}


def _mobile_page() -> bytes:
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "scene-overlay.html")
    try:
        m = os.path.getmtime(p)
        if _MOBILE_CACHE["t"] != m:
            with open(p, "rb") as f:
                _MOBILE_CACHE["b"] = f.read()
            _MOBILE_CACHE["t"] = m
        return _MOBILE_CACHE["b"]
    except Exception as e:
        return ("<!doctype html><meta charset=utf-8>"
                "<h2>📱 手机叠加页缺失</h2><p>%s</p><p>期望: %s</p>" % (e, p)).encode("utf-8")


_STATION_CACHE = {"t": None, "b": b""}


# ═══════════════════════════════════════════════════════════════════════════
# 🧭 station 点位 → 状态空间规划 → 输出 L2  (§5 设计文档 · 只规划/执行分离)
# ---------------------------------------------------------------------------
# 老倪架构原则: 上层只给意图/条件; 执行永远由 L2 收口; 规划器永不执行, 执行器永不规划。
#   中间唯一产物 = "段表(计划)" 这个数据。
#   · POST /station/plan      意图 → moveit_plan_req 写请求 → 等 live_plan_latest.json
#                             → plan_to_l2 段化 → 返回段表 + 落台账(event=planned)。**不动臂**。
#   · GET  /station/plan/<id> 段表 + 状态
#   · POST /station/exec_plan {plan_id,seg_ids,confirm} → 无 confirm/无授权窗 ⇒ 403;
#                             有 ⇒ 逐段调 8793 /ctl/move, 每段等着停稳+读真值对账, 失败即停手。
#   · GET  /station/ledger    最近规划/执行记录
# 红线: 真机动作仍只走 l2_daemon(8793 /ctl/move); 规划器只用 allow_trajectory_execution=False
#       的 plan-only move_group ⇒ 构造上不可能动臂。
# ═══════════════════════════════════════════════════════════════════════════
_PLAN_DIR = os.path.expanduser(os.environ.get("SS_PLAN_DIR", "~/zmax/zmax_data/runtime/moveit_plan"))
_PLAN_LATEST = os.path.join(_PLAN_DIR, "live_plan_latest.json")
_PLAN_REQ_TOOL = os.path.join(_REPO_ROOT, "tools", "moveit_plan_req.py")
_PLAN_TO_L2 = os.path.join(_REPO_ROOT, "tools", "plan_to_l2.py")
_TAUGHT_JSON = os.path.join(_REPO_ROOT, "data", "skills", "l2_atomic", "taught_points.json")
_SPACE_JSON = os.path.join(_REPO_ROOT, "data", "skills", "l2_atomic", "space_points.json")
STATION_LEDGER = os.path.join(_REPO_ROOT, "reports", "station_plan_ledger.jsonl")
_PLAN_WAIT_S = float(os.environ.get("STATION_PLAN_WAIT_S", "15"))     # 等规划结果超时
_SEG_SPEED = 200.0                                                    # 执行段速度(150~300 口径)
_SEG_POS_TOL_MM = 5.0                                                 # 段残差容差(超 ⇒ 停手)
_SEG_DEG_TOL = 3.0
_PLAN_CACHE = {}                                                      # plan_id → 段表(进程内, 供 GET)
# 🛰 plan 节点右侧 station 开关 (老倪 2026-10-25): 画布 params.station_link = 唯一依据
#   · 缺省 True = 连接 (现状: station 本来就能规划)
#   · 断开 ⇒ /station/plan 一律 403 (fail-closed, 不许静默放行)
_STATION_LINK_CACHE = {}
_CANVAS_JSON_PATH = os.path.join(_REPO_ROOT, "flows", "state_space_obs.json")


def _plan_node_station_link() -> bool:
    """读 plan 节点的 station 开关。唯一依据 = 画布 JSON (flows/ 是软链到工程唯一依据); mtime 变了才重读。"""
    _p = os.environ.get("ZMAX_CANVAS_JSON") or _CANVAS_JSON_PATH
    try:
        _st = os.stat(_p)
        _key = (_p, _st.st_mtime_ns)
        if _STATION_LINK_CACHE.get("key") == _key:
            return bool(_STATION_LINK_CACHE.get("val", True))
        with open(_p, "r", encoding="utf-8") as _f:
            _d = json.load(_f)
        _val = True
        for _n in (_d.get("nodes") or []):
            _pr = _n.get("params") or {}
            if "bridge_vff" in _pr:            # plan 节点 = 桥接开关所在的那个节点
                _val = bool(_pr.get("station_link", True))
                break
        _STATION_LINK_CACHE.update({"key": _key, "val": _val})
        return _val
    except Exception as _e:                     # 读不到就按"连接"放行, 但必须留一行痕迹
        print("[station/gate] 读画布 station_link 失败(%s) ⇒ 按连接放行" % _e, flush=True)
        return True


def _ledger_append(rec: dict):
    try:
        os.makedirs(os.path.dirname(STATION_LEDGER), exist_ok=True)
        with open(STATION_LEDGER, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError as _e:                                              # noqa: BLE001
        print("[station-ledger] 写台账失败: %s" % _e, flush=True)


def _ledger_read(n: int = 20) -> list:
    try:
        with open(STATION_LEDGER, encoding="utf-8") as f:
            lines = f.readlines()[-max(1, min(int(n), 500)):]
    except OSError:
        return []
    out = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except Exception:                                              # noqa: BLE001
            pass
    return out


def _ledger_find_plan(plan_id: str):
    """从台账里找某 plan_id 的段表(planned 事件里带了完整 segments)。"""
    for rec in reversed(_ledger_read(500)):
        if rec.get("plan_id") == plan_id and rec.get("event") == "planned" and rec.get("segments"):
            return rec
    return None


def _ledger_status(plan_id: str) -> str:
    evs = [r.get("event") for r in _ledger_read(500) if r.get("plan_id") == plan_id]
    if not evs:
        return "unknown"
    if "exec_fail" in evs:
        return "failed"
    if evs.count("exec_ok") and evs[-1] == "exec_ok":
        return "done" if "exec_done" in evs else "executing"
    if "planned" in evs:
        return "executing" if "exec_start" in evs else "planned"
    return "unknown"


def _resolve_target(target: str):
    """目标名 → (goal_xyz[3], goal_quat[4], label)。空间点(spaceN)优先, 再示教点。
    这是"校验就绪度"的一环: 点位不存在 ⇒ 不规划, 不编造。"""
    for path, kind in ((_SPACE_JSON, "space_points"), (_TAUGHT_JSON, "taught_points")):
        try:
            pts = (json.load(open(path, encoding="utf-8")) or {}).get("points") or {}
        except Exception:                                              # noqa: BLE001
            continue
        v = pts.get(target)
        if not v:
            continue
        p = v.get("pos") or v.get("p") or v.get("xyz")
        q = v.get("quat") or v.get("q")
        if not p:
            continue
        q = [float(x) for x in (q or [])]
        if len(q) == 3:                    # 示教点省略 w≈0 (与 moveit_plan_req 同口径)
            q = q + [0.0]
        if len(q) != 4:
            return None, None, "%s 的 quat 非 3/4 维" % target
        return [float(x) for x in p], q, "%s@%s" % (target, kind)
    return None, None, "点位不存在: %s (space_points/taught_points 都没有)" % target


def _station_plan(body: dict) -> dict:
    """① 校验授权窗与就绪度 ② 写规划请求 ③ 等 live_plan_latest.json(带超时) ④ 段化 ⑤ 落台账。不动臂。"""
    # 🛰 第一道闸 = plan 节点右侧 station 开关 (画布 params.station_link); 断开即拒, 连门都不进
    if not _plan_node_station_link():
        _ledger_append({"t": time.time(), "event": "plan_denied", "ok": False, "denied_by": "station_link",
                        "target": body.get("target"), "reason": "plan 节点 station 开关=断开"})
        return {"ok": False, "code": 403, "denied": True, "denied_by": "station_link", "event": "plan_denied",
                "reason": "plan 节点的 station 开关是『断开』⇒ 拒绝 (画布 plan 节点右侧开关点一下变成 station 连接)",
                "msg": "⛔ station 通道已断开: 到画布把 plan 节点右侧开关点成『station 连接』再发。"}
    ai = _auth_info()
    if not ai.get("armed"):
        _ledger_append({"t": time.time(), "event": "plan_denied", "ok": False,
                        "target": body.get("target"), "solver": body.get("solver") or "moveit",
                        "reason": "未授权真动/授权窗不在"})
        return {"ok": False, "code": 403, "denied": True, "event": "plan_denied",
                "reason": "未授权真动/授权窗不在 ⇒ 拒绝规划(校验授权窗)", "auth": ai,
                "msg": "⛔ 未授权真动: 先点页面上『🔓 授权真动』(二次确认) 再规划; 授权到时自动失效。"}
    solver = str(body.get("solver") or "moveit").strip().lower()
    if solver != "moveit":
        return {"ok": False, "code": 400, "reason": "solver=%r 目前只支持 moveit(状态空间唯一规划源)" % solver}
    goal_xyz, goal_quat = body.get("goal_xyz"), body.get("goal_quat")
    if goal_xyz and goal_quat:
        if len(goal_xyz) != 3 or len(goal_quat) != 4:
            return {"ok": False, "code": 400, "reason": "goal_xyz 要 3 个数, goal_quat 要 4 个数(xyzw)"}
        gx = [float(x) for x in goal_xyz]; gq = [float(x) for x in goal_quat]
        label = "cli"
    elif body.get("target"):
        gx, gq, label = _resolve_target(str(body["target"]).strip())
        if gx is None:
            return {"ok": False, "code": 404, "reason": label}
    else:
        return {"ok": False, "code": 400, "reason": "缺 target 或 goal_xyz+goal_quat"}

    # ② 写规划请求 (只写文件, 不动臂)
    req_ts = time.time()
    cmd = [sys.executable, _PLAN_REQ_TOOL, "--goal-xyz", *["%.6f" % v for v in gx],
           "--goal-quat", *["%.6f" % v for v in gq], "--once"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except Exception as _e:                                            # noqa: BLE001
        return {"ok": False, "code": 503, "reason": "写规划请求失败: %s" % str(_e)[:160]}
    if r.returncode not in (0,):
        # 真机 tap 无数据 ⇒ 规划请求器返回 3 ⇒ 就绪度不足(不编造)
        out = {"ok": False, "code": 503, "event": "planned", "moved": False,
               "reason": "规划请求器失败(rc=%s): %s" % (r.returncode, (r.stdout or r.stderr or "").strip()[-200:]),
               "hint": "真机只读 tap(~/zmax/zmax_data/ss_live/state_*.jsonl) 是否有数据?",
               "target": label}
        out["plan_id"] = "pl_" + time.strftime("%Y%m%d_%H%M%S")
        out["meta"] = {"solver": "moveit", "source": _PLAN_REQ_TOOL, "target": label, "req_ready": False}
        _ledger_append({"t": time.time(), "event": "planned", "ok": False, "plan_id": out["plan_id"],
                        "target": label, "solver": "moveit", "reason": out["reason"]})
        return out

    # ③ 等 live_plan_latest.json 刷新 (带超时; 容器离线 ⇒ 超时 ⇒ ok:false)
    got, waited = None, 0.0
    t0 = time.time()
    while time.time() - t0 < _PLAN_WAIT_S:
        try:
            if os.path.getmtime(_PLAN_LATEST) >= req_ts - 1.0:
                got = _read_json(_PLAN_LATEST, None)
                if got:
                    break
        except OSError:
            pass
        time.sleep(0.5)
        waited = time.time() - t0
    if not got:
        out = {"ok": False, "code": 503, "event": "planned",
               "reason": "规划容器离线/超时: %.0fs 内 %s 未刷新 (moveit plan-only 容器是否在跑?)"
                         % (_PLAN_WAIT_S, os.path.basename(_PLAN_LATEST)),
               "target": label, "goal_xyz": gx, "waited_s": round(waited, 1), "moved": False}
        out["plan_id"] = "pl_" + time.strftime("%Y%m%d_%H%M%S")
        out["meta"] = {"solver": "moveit", "source": _PLAN_LATEST, "target": label}
        _ledger_append({"t": time.time(), "event": "planned", "ok": False, "plan_id": out["plan_id"],
                        "target": label, "solver": "moveit", "reason": out["reason"]})
        return out

    # ④ 段化 (plan_to_l2 是纯数据转换, 不连臂)
    try:
        p2 = subprocess.run([sys.executable, _PLAN_TO_L2, "--file", _PLAN_LATEST, "--json"],
                            capture_output=True, text=True, timeout=30)
        seg = json.loads((p2.stdout or "").strip().splitlines()[-1]) if p2.stdout.strip() else {}
    except Exception as _e:                                            # noqa: BLE001
        seg = {"ok": False, "reason": "段化器调用失败: %s" % str(_e)[:160]}
    seg.setdefault("meta", {}).update({"target": label, "goal_xyz": gx, "goal_quat": gq,
                                       "req_wait_s": round(waited, 2)})
    seg["moved"] = False                     # 🔒 规划只规划: 此步之后机器人位置一字未变
    # ⑤ 落台账(event=planned; 成功时带完整段表, 供 GET /station/plan/<id> 与逐段执行)
    rec = {"t": time.time(), "event": "planned", "ok": bool(seg.get("ok")),
           "plan_id": seg.get("plan_id"), "target": label, "solver": "moveit",
           "n_segments": (seg.get("meta") or {}).get("n_segments"),
           "meta": seg.get("meta"), "reason": seg.get("reason")}
    if seg.get("ok"):
        rec.pop("reason", None)
        rec["segments"] = seg["segments"]
        _PLAN_CACHE[seg["plan_id"]] = seg
    _ledger_append(rec)
    return seg


def _wait_move_settle(prev_xyz, timeout=30.0):
    """等本次动作停稳: 连续两次真值位移 <0.2mm 即认为停稳。返回 (pose, settled_bool)。"""
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        time.sleep(0.5)
        pose = _rokae_pose()
        xyz = pose.get("xyz")
        if not xyz or pose.get("stale"):
            continue
        if last is not None:
            d = math.dist(xyz, last)
            if d < 0.2:
                return pose, True
        last = xyz
    return _rokae_pose(), False


def _station_exec_plan(body: dict) -> dict:
    """逐段执行: 每段 下发 → 等停稳 → 读真值对账 → 下一段; 任一段失败/残差超限 ⇒ 停手(不重发/不补偿)。"""
    if not body.get("confirm"):
        _ledger_append({"t": time.time(), "event": "exec_denied", "ok": False,
                        "plan_id": body.get("plan_id"), "reason": "缺 confirm:true"})
        return {"ok": False, "code": 403, "denied": True,
                "reason": "缺 confirm:true ⇒ 拒绝执行(不产生任何动作)",
                "msg": "⛔ 未带 confirm:true: 段表只能看, 不能走。"}
    ai = _auth_info()
    if not ai.get("armed"):
        _ledger_append({"t": time.time(), "event": "exec_denied", "ok": False,
                        "plan_id": body.get("plan_id"), "reason": "未授权真动/授权窗不在"})
        return {"ok": False, "code": 403, "denied": True, "auth": ai,
                "reason": "未授权真动/授权窗不在 ⇒ 拒绝执行(不产生任何动作)",
                "msg": "⛔ 未授权真动: 先点页面上『🔓 授权真动』(二次确认) 再执行。"}
    plan_id = str(body.get("plan_id") or "").strip()
    if not plan_id:
        return {"ok": False, "code": 400, "reason": "缺 plan_id"}
    plan = _PLAN_CACHE.get(plan_id) or _ledger_find_plan(plan_id)
    if not plan or not plan.get("segments"):
        return {"ok": False, "code": 404, "reason": "找不到段表: %s (先 POST /station/plan)" % plan_id}
    segs = plan["segments"]
    ids = body.get("seg_ids")
    if ids:
        want = set(int(x) for x in ids)
        segs = [s for s in segs if s["seg_id"] in want]
    if not segs:
        return {"ok": False, "code": 400, "reason": "seg_ids 没选中任何段"}
    try:
        speed = float(body.get("speed", _SEG_SPEED))
    except (TypeError, ValueError):
        speed = _SEG_SPEED
    speed = max(150.0, min(300.0, speed))                 # 规划执行段速度口径 150~300

    _ledger_append({"t": time.time(), "event": "exec_start", "plan_id": plan_id,
                    "n_seg": len(segs), "seg_ids": [s["seg_id"] for s in segs]})
    results, stopped = [], False
    for s in segs:
        sid, skill = s["seg_id"], s["L2_skill"]
        params = dict(s.get("params") or {})
        if s.get("unsupported") or skill not in _CTL_SKILLS and _abs_skills().get(skill) is None:
            stopped = True
            reason = ("段不支持: %s (L2 无对应原子技能)" % skill) if s.get("unsupported") \
                     else ("段技能 %s 不在下发白名单" % skill)
            _ledger_append({"t": time.time(), "event": "exec_fail", "plan_id": plan_id,
                            "seg_id": sid, "skill": skill, "reason": reason, "before_seg": True})
            results.append({"seg_id": sid, "skill": skill, "ok": False, "reason": reason})
            break
        before = _rokae_pose()
        req = {"skill": skill, "arm": 1, "speed": speed}
        req.update(params)
        mv = _ctl_move(req)
        pred = s.get("pred_delta") or {}
        if not mv.get("ok") or mv.get("pending"):
            # pending = 等安全裁决; 本版: 视为未完成 ⇒ 停手(不重发)
            stopped = True
            _ledger_append({"t": time.time(), "event": "exec_fail", "plan_id": plan_id, "seg_id": sid,
                            "skill": skill, "params": params, "reason": mv.get("msg"),
                            "pending": bool(mv.get("pending"))})
            results.append({"seg_id": sid, "skill": skill, "ok": False, "msg": mv.get("msg")})
            break
        pose, settled = _wait_move_settle(before.get("xyz"))
        xyz = pose.get("xyz")
        resid = None
        if xyz and before.get("xyz"):
            exp = [before["xyz"][i] + (pred.get(["", "dx", "dy", "dz"][i]) or 0) / 1000.0 for i in range(3)]
            resid = round(math.dist(xyz, exp) * 1000.0, 2)
        moved = round(math.dist(xyz, before["xyz"]) * 1000.0, 2) if (xyz and before.get("xyz")) else None
        ok = bool(settled and (resid is None or resid <= _SEG_POS_TOL_MM))
        rec = {"t": time.time(), "event": "exec_ok" if ok else "exec_fail", "plan_id": plan_id,
               "seg_id": sid, "skill": skill, "params": params, "pred_delta": pred,
               "moved_mm": moved, "residual_mm": resid, "settled": bool(settled),
               "tcp": xyz, "lines": mv.get("lines")}
        _ledger_append(rec)
        results.append({"seg_id": sid, "skill": skill, "ok": ok, "moved_mm": moved,
                        "residual_mm": resid, "settled": bool(settled)})
        if not ok:
            stopped = True
            break
    _ledger_append({"t": time.time(), "event": "exec_done" if not stopped else "exec_stopped",
                    "plan_id": plan_id, "results": results})
    return {"ok": not stopped, "code": 200, "plan_id": plan_id, "stopped": stopped,
            "n_done": sum(1 for r in results if r.get("ok")), "results": results,
            "msg": "✅ 逐段执行完成" if not stopped else "⛔ 执行中止(失败/残差超限) — 不重发、不自动补偿"}


def _station_ver() -> int:
    """页面版本号 = tools/web/station.html 的 mtime(取整秒)。页面靠它判自己是不是老版本。"""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "station.html")
    try:
        return int(os.path.getmtime(p))
    except Exception:                                                         # noqa: BLE001
        return 0


def _aoi_big_html(name: str) -> bytes:
    """金手指/表面 大图独立页。

    2026-11-26 现场: 「右键打开独立窗口的功能, 可以全屏显示」「独立窗口能继续放大么」
    「独立窗口怎么不跟着我的移动变化呢」
      · 原来用 window.open('')+document.write 拼页面, 部分 Chrome 写不进去 ⇒ 改成真路由;
      · mjpg 是长连接, worker 停帧时 TCP 还活着、error 不触发 ⇒ 加 /stats 的 age_s 心跳自愈;
      · img 不能预置 src: 先请求一次再用 JS 换 src, 浏览器会复用那条连接停在第一帧。
    注意: 本函数**不用 % 格式化** —— 模板里 HTML/CSS/JS 的裸百分号(100%、Math.round(z*100)+"%")
    会把格式参数吃光(TypeError: not all arguments converted)。统一用占位符 replace。
    """
    _title = {"aoi_gold": "金手指规整图", "aoi_gold_raw": "金手指 · 原图",
              "aoi_surface": "表面检测规整图", "aoi_surface_raw": "表面检测 · 原图"}.get(name, name)
    h = """<!doctype html><html><head><meta charset="utf-8"><title>@@TITLE@@</title><style>
html,body{margin:0;height:100%;background:#000;overflow:hidden}
#wrap{position:fixed;inset:0;overflow:hidden;cursor:grab}
#wrap.drag{cursor:grabbing}
#im{position:absolute;left:0;top:0;width:100%;height:100%;object-fit:contain;
    transform-origin:0 0;will-change:transform;user-select:none;-webkit-user-drag:none}
#hud{position:fixed;right:12px;top:10px;color:#8b949e;font:12px/1.6 ui-monospace,Consolas,monospace;
     background:rgba(0,0,0,.6);padding:6px 10px;border-radius:6px;pointer-events:none;white-space:pre;transition:opacity .35s}
body:hover #hud{opacity:.28}
</style></head><body>
<div id="wrap"><img id="im" alt="stream" draggable="false"></div>
<div id="hud"></div>
<script>
var NAME="@@NAME@@";
var wrap=document.getElementById('wrap'),im=document.getElementById('im'),hud=document.getElementById('hud');
var BASE='/'+NAME+'.mjpg?t=';
var z=1,tx=0,ty=0,drag=null;
function apply(q){ if(!q) hud.textContent=Math.round(z*100)+"%  ·  滚轮缩放 / 拖动平移 / 双击全屏 / 0 复位 / R 重连 / Esc 退出全屏";
  im.style.transform="translate("+tx+"px,"+ty+"px) scale("+z+")"; }
function fit(){ z=1;tx=0;ty=0;apply(); }
function zoomAt(cx,cy,k){ var nz=Math.min(16,Math.max(0.25,z*k)), kk=nz/z;
  tx=cx-(cx-tx)*kk; ty=cy-(cy-ty)*kk; z=nz; apply(); }
wrap.addEventListener("wheel",function(e){ e.preventDefault();
  var r=wrap.getBoundingClientRect(); zoomAt(e.clientX-r.left,e.clientY-r.top, e.deltaY<0?1.18:1/1.18); },{passive:false});
wrap.addEventListener("mousedown",function(e){ if(e.button!==0) return; drag={x:e.clientX-tx,y:e.clientY-ty}; wrap.classList.add("drag"); });
window.addEventListener("mousemove",function(e){ if(!drag) return; tx=e.clientX-drag.x; ty=e.clientY-drag.y; apply(true); });
window.addEventListener("mouseup",function(){ drag=null; wrap.classList.remove("drag"); });
wrap.addEventListener("dblclick",function(){ if(!document.fullscreenElement){
    if(document.documentElement.requestFullscreen) document.documentElement.requestFullscreen(); }
  else document.exitFullscreen(); });
document.addEventListener("keydown",function(e){
  if(e.key==="Escape" && document.fullscreenElement){ document.exitFullscreen(); return; }
  if(e.key==="0") fit();
  if(e.key==="1"){ z=1;tx=0;ty=0;apply(); }
  if(e.key==="+"||e.key==="="){ var r=wrap.getBoundingClientRect(); zoomAt(r.width/2,r.height/2,1.25); }
  if(e.key==="-"||e.key==="_"){ var r2=wrap.getBoundingClientRect(); zoomAt(r2.width/2,r2.height/2,1/1.25); }
  if(e.key==="r"||e.key==="R"){ im.src=BASE+Date.now(); fit(); } });
im.addEventListener("error",function(){ setTimeout(function(){ im.src=BASE+Date.now(); },1200); });
/* 停帧自愈: worker 停帧但 TCP 还活着时 error 不会触发, 靠 /stats 的 age_s 判停 */
var _stall=0;
setInterval(function(){
  fetch('/stats?t='+Date.now(),{cache:'no-store'}).then(function(r){ return r.json(); }).then(function(j){
    var v=j&&j[NAME]; if(!v||v.age_s===undefined) return;
    if(Number(v.age_s)>6){ if(++_stall>=2){ im.src=BASE+Date.now(); _stall=0; } }
    else { _stall=0; }
  }).catch(function(){ if(++_stall>=2){ im.src=BASE+Date.now(); _stall=0; } });
}, 4000);
im.src=BASE+Date.now();
apply();
</script></body></html>"""
    h = h.replace("@@TITLE@@", _title).replace("@@NAME@@", name)
    return h.encode("utf-8")


def _station_page() -> bytes:
    """🛰 工位总览页唯一依据 = `tools/web/station.html`(按 mtime 热读)。

    2026-09-29: 原来页面是**本文件内嵌的 STATION_PAGE** ⇒ 改一个按钮就得重启推流服务,
    而重启会掐断现场正在看的 MJPEG 流(且授权真动随进程失效)。改成外部文件热读后,
    以后加/改按钮**不用重启**(没这个文件时退回内嵌副本, 行为与老版本一致)。
    """
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "station.html")
    try:
        m = os.path.getmtime(p)
        if _STATION_CACHE["t"] != m:
            with open(p, "rb") as f:
                _b = f.read()
            _b = _b.replace(b"__HTMLVER__", str(int(m)).encode())
            _STATION_CACHE["b"] = _b
            _STATION_CACHE["t"] = m
        return _STATION_CACHE["b"]
    except Exception:                                                         # noqa: BLE001
        return STATION_PAGE.encode("utf-8")



def _web_lib_bytes(p: str):
    """同域静态库: `/lib/...` → `tools/web/lib/...`(3DGS 查看器 JS 等)。

    只认 `lib/` 前缀 + 扩展名白名单 + realpath 必须落在 web/ 内(防越界读文件)。
    """
    rel = p.lstrip("/")
    if not rel.startswith("lib/") or ".." in rel:
        return None
    if not re.match(r"^lib/[A-Za-z0-9_./\-]{1,160}\.(js|css|png|jpg|svg|wasm|json)$", rel):
        return None
    root = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web"))
    fp = os.path.realpath(os.path.join(root, rel))
    if not fp.startswith(root + os.sep) or not os.path.isfile(fp):
        return None
    try:
        with open(fp, "rb") as f:
            return f.read()
    except Exception:                                                            # noqa: BLE001
        return None


_GSVIEW_CACHE = {"t": 0, "b": b""}


def _gs_assets():
    """列 3DGS 资产(`~/zmax/zmax_data/gs_assets/<名>/gs.splat`), 按 mtime 新→旧。"""
    root = os.path.expanduser("~/zmax/zmax_data/gs_assets")
    out = []
    try:
        names = os.listdir(root)
    except Exception:                                                            # noqa: BLE001
        return out
    for n in names:
        sp = os.path.join(root, n, "gs.splat")
        if not os.path.isfile(sp):
            continue
        rep = {}
        try:
            with open(os.path.join(root, n, "train_report.json"), encoding="utf-8") as f:
                rep = json.load(f)
        except Exception:                                                        # noqa: BLE001
            rep = {}
        out.append({"name": n, "splat": sp, "size": os.path.getsize(sp),
                    "mtime": os.path.getmtime(sp), "psnr_holdout": rep.get("psnr_holdout_db"),
                    "n_gaussians": rep.get("n_gaussians"), "steps": rep.get("steps")})
    out.sort(key=lambda d: d["mtime"], reverse=True)
    return out


def _ppt_mod():
    """📊 2026-10-23 老倪「评估分析里直接加载 PPTX」: 交付件预览模块(tools/ppt_preview.py)。

    懒加载 —— 模块缺依赖(soffice/poppler)或本身报错时只让 PPT 预览不可用,
    **绝不影响相机流/控制这两个主服务**(本文件是最重的常驻进程)。
    """
    try:
        import sys as _s
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _s.path:
            _s.path.insert(0, _d)
        import ppt_preview
        return ppt_preview
    except Exception as _e:                                         # noqa: BLE001
        print("⚠️ ppt_preview 不可用: %r" % (_e,), flush=True)
        return None


def _eval_ppt_page() -> bytes:
    """评估分析 · 行业分析 PPT 页面(唯一依据 tools/web/eval_ppt.html, 按 mtime 热读)。"""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "eval_ppt.html")
    try:
        with open(p, "rb") as f:
            return f.read()
    except Exception as _e:                                         # noqa: BLE001
        return ("<h3>页面文件缺失</h3><pre>%s</pre><pre>%r</pre>" % (p, _e)).encode("utf-8")


def _gs_latest_render():
    """最新资产(按 gs.splat mtime)的留出视角渲染图 → (path, 资产名, mtime)。

    🐛 2026-10-14 老倪「参考渲染图是一个历史帧(应该是这轮手臂相机建的图)」:
       原实现是 `sorted(glob('*/renders/holdout_00.png'))[-1]` —— 按**路径字母序**取最后一个,
       取到的是 10-01/10-07 那些老资产(名字排序靠后, 如 verify_train_*/scene_*), 跟"最新建图"无关。
       现在与资产列表/3D 查看器**同一口径**: 取 gs.splat 最新的那个资产的渲染图。"""
    for d in _gs_assets():                       # 已按 splat mtime 新 → 旧
        base = os.path.dirname(d["splat"])
        for rel in ("renders/holdout_00.png", "renders/holdout_01.png"):
            p = os.path.join(base, rel)
            if os.path.isfile(p):
                return p, d["name"], os.path.getmtime(p)
    return None, "", 0.0


def _gs_recon_json() -> bytes:
    """高保真重建状态: 读节点 out3 真源文件(不重算), 缺文件就明写 missing。"""
    p = os.path.join(_REPO_ROOT, "zmax_data", "mapping", "gs_recon_live.json")
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        d["_served_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        d["_source"] = os.path.relpath(p, _REPO_ROOT)
        return json.dumps(d, ensure_ascii=False).encode("utf-8")
    except Exception as e:
        return json.dumps({"ok": False, "err": "%s: %s" % (type(e).__name__, e),
                           "hint": "先跑 gui-venv311/bin/python tools/gs_recon_state.py once"},
                          ensure_ascii=False).encode("utf-8")


def _gs_list_json() -> bytes:
    a = _gs_assets()
    return json.dumps({"latest": (a[0]["name"] if a else ""), "assets": [
        {"name": d["name"], "size": d["size"],
         "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(d["mtime"])),
         "psnr_holdout_db": (round(d["psnr_holdout"], 2) if d["psnr_holdout"] else None),
         "n_gaussians": d["n_gaussians"], "steps": d["steps"],
         "url": "gs/" + d["name"] + ".splat"} for d in a]}, ensure_ascii=False).encode("utf-8")


def _gs_display_splat(name: str, kmax: int = 60000):
    """🪶 2026-10-14 老倪「打开太卡, 阻塞鼠标和其它窗口」的收口:
    页面原来直接拉**全量** splat(284 万高斯 / 86.7MB), 浏览器要整份下载 + 解析, 同源连接还被工位页
    那几路视频流占着 ⇒ 主线程卡死, 整个浏览器(鼠标/别的窗口)都跟着卡。
    这里在服务端预算出「最实的 kmax 个」做成轻量显示资产(60k ⇒ 约 1.9MB), 页面默认拉它 —— 下载量降 45 倍。
    挑法与前端一致: 按第 27 字节(alpha) 取前 kmax 大, 保证页面看到的点与全量降采样是同一套。缓存到
    `<资产>/gs.display60k.splat`(不叫 gs.splat, 不会被当成新资产列出来)。"""
    root = os.path.expanduser("~/zmax/zmax_data/gs_assets")
    src = os.path.join(root, name, "gs.splat")
    if not os.path.isfile(src):
        return None
    # 🔴 2026-11-19 老倪「还是很模糊」: 60k 降采样是当年为 86.7MB/284万高斯资产的妥协;
    #   现在特写模型只有 8.5 万高斯 / 2.7MB, 再砍到 6 万点等于白丢 30% 的点 ⇒ 小资产直接给全量。
    try:
        if os.path.getsize(src) <= 8 * 1024 * 1024:
            kmax = 10 ** 9
    except Exception:                                                    # noqa: BLE001
        pass
    dst = os.path.join(root, name, ("gs.displayfull.splat" if kmax > 10 ** 8
                                    else "gs.display%dk.splat" % (kmax // 1000)))
    try:
        if os.path.isfile(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
            return dst
        import numpy as np
        a = np.fromfile(src, dtype=np.uint8)
        a = a[:(len(a) // 32) * 32].reshape(-1, 32)
        if a.shape[0] > kmax:
            idx = np.argpartition(a[:, 27].astype(np.int16), -kmax)[-kmax:]
            a = a[idx]
        a.tofile(dst)
        return dst
    except Exception:                                                            # noqa: BLE001
        return None


def _gs_display_bytes(p: str):
    """`/gs/latest_display.splat` → 最新资产的轻量副本; `/gs/<名>.display60k.splat` → 指定资产。"""
    if p.rstrip("/").endswith("/latest_display.splat"):
        a = _gs_assets()
        if not a:
            return None
        nm = a[0]["name"]
    else:
        nm = p.rsplit("/", 1)[-1][:-len(".display60k.splat")]
        if not re.match(r"^[A-Za-z0-9_.\-]{1,80}$", nm):
            return None
    fp = _gs_display_splat(nm)
    if not fp:
        return None
    try:
        with open(fp, "rb") as f:
            return f.read()
    except Exception:                                                            # noqa: BLE001
        return None


def _gs_splat_bytes(p: str):
    """`/gs/latest.splat` → 最新资产; `/gs/<名>.splat` → 指定资产; 白名单+存在性校验, 否则 None。"""
    root = os.path.expanduser("~/zmax/zmax_data/gs_assets")
    if p.rstrip("/").endswith("/latest.splat"):
        a = _gs_assets()
        if not a:
            return None
        fp = a[0]["splat"]
    else:
        nm = p.rsplit("/", 1)[-1][:-len(".splat")]
        if not re.match(r"^[A-Za-z0-9_.\-]{1,80}$", nm):
            return None
        fp = os.path.join(root, nm, "gs.splat")
        if not os.path.isfile(fp):
            return None
    try:
        with open(fp, "rb") as f:
            return f.read()
    except Exception:                                                            # noqa: BLE001
        return None


def _gsview_page() -> bytes:
    """🧊 3DGS 场景查看页唯一依据 = `tools/web/gs_view.html`(按 mtime 热读, 改页面不用重启)。

    资产走**同域** `/gs/latest.splat` ⇒ 本机 8793 与公网 `/st/` 反代都能看(手机可开),
    查看器 JS 放在同域 lib/splat/, 不依赖 CDN。老倪 2026-10-08: "要在 3DGS 窗口看到场景"。
    """
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "gs_view.html")
    try:
        m = os.path.getmtime(p)
        if _GSVIEW_CACHE["t"] != m:
            with open(p, "rb") as f:
                _GSVIEW_CACHE["b"] = f.read()
            _GSVIEW_CACHE["t"] = m
        return _GSVIEW_CACHE["b"]
    except Exception:                                                            # noqa: BLE001
        return "<!doctype html><meta charset=utf-8><h1>gs_view.html 缺失</h1>".encode("utf-8")

# ══════════════════════════════════════════════════════════════
# 场景叠加页（老倪：把仿真场景的检测框嵌进真实视频流 + 按钮切换来源）
# ══════════════════════════════════════════════════════════════
OVERLAY_PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Z-MAX 场景叠加 · 真实视频流 + 仿真边界框</title>
<style>
 html,body{margin:0;height:100%;background:#0b0f14;color:#e6edf3;
   font:16px/1.5 -apple-system,Segoe UI,Roboto,sans-serif}
 body{display:flex;flex-direction:column;overflow:hidden}
 header{padding:8px 14px;background:#111820;border-bottom:1px solid #223;flex:0 0 auto}
 h1{margin:0;font-size:17px;font-weight:600}
 .meta{color:#8b98a5;font-size:12px;margin-top:2px}
 .bar{display:flex;flex-wrap:wrap;gap:6px;padding:7px 14px;background:#0e151c;
      border-bottom:1px solid #223;flex:0 0 auto;align-items:center}
 button{font:14px/1 inherit;padding:9px 13px;border-radius:8px;border:1px solid #2d3a47;
        background:#16202b;color:#e6edf3;cursor:pointer}
 button:hover{background:#1d2a37}
 button.on{background:#1f6feb;border-color:#1f6feb;color:#fff}
 button.go{background:#238636;border-color:#238636;color:#fff;font-weight:600}
 .sep{width:1px;height:22px;background:#223;margin:0 4px}
 /* 舞台: 吃满剩余高度 —— 图像尽量大 (老倪: 图像要大一些) */
 #stage{flex:1 1 auto;min-height:0;position:relative;background:#000}
 #stage img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;
            display:none;cursor:zoom-in;background:#000}
 body.m_ov   #ov{display:block}
 body.m_raw  #raw{display:block}
 body.m_both #stage{display:grid;grid-template-columns:1fr 1fr;gap:6px;background:#0b0f14}
 body.m_both #stage img{position:static;display:block;height:100%}
 #tape{position:absolute;left:0;right:0;bottom:0;padding:5px 10px;background:rgba(8,12,16,.72);
       color:#7ee787;font:13px/1.4 ui-monospace,Menlo,Consolas,monospace;pointer-events:none;
       white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 body.m_both #tape{position:static;grid-column:1/-1;background:#0b0f14}
 .foot{flex:0 0 auto;display:flex;gap:16px;flex-wrap:wrap;padding:6px 14px;background:#0e151c;
       border-top:1px solid #223;font-size:13px;color:#8b98a5}
 .foot b{color:#e6edf3}
 .lg{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:4px;vertical-align:-1px}
 .msg{flex:0 0 auto;padding:6px 14px;color:#d29922;font-size:13px;background:#0e151c}
/* 🖵 铺满窗口 (老倪: 「图要大一些」) —— 藏页眉/按钮/页脚, 舞台占满整窗; 画面自带真值带+底部 #tape 仍在 */
body.m_full header,body.m_full .bar,body.m_full .foot,body.m_full .msg{display:none}
body.m_full #stage{position:fixed;inset:0;z-index:5}
#exitfull{display:none}
body.m_full #exitfull{display:block;position:fixed;right:12px;top:12px;z-index:9;
  opacity:.30;font-size:13px;padding:7px 11px}
body.m_full #exitfull:hover{opacity:1}
/* 并排两格各自尽量大 (宽屏用满宽度: 单格 4:3 在宽屏上只能占 46% 宽 —— 老倪说的"小窗口") */
body.m_both #stage img{width:100%;height:100%;object-fit:contain}
code{color:#7ee787;font-size:12px}
</style></head><body class="m_both">
<header>
  <h1>🧩 场景叠加 · 真实视频流 + 仿真场景边界框</h1>
  <div class="meta">真实画面 = 原始视频流 · 框 = 仿真投影 / L5 大模型理解 / 真机检测（颜色区分，不混为一谈）· 点画面=全屏</div>
  <div class="meta" style="margin-top:4px">
    <a href="/room" style="color:#ffd98a;font-weight:700;font-size:15px">📱 手机现场页（全看相机 + 人机在环 + 远程操作）</a>
&#160;·&#160;<a href="/station" style="color:#7ee787;font-weight:600;font-size:15px">🛰 工位总览（6 路同屏: 三相机+深度图+金手指+表面检测 · 右侧手动控制机器人）→</a>
  </div>
</header>
<div class="bar">
  <button id="c_arm" class="on" onclick="setCam('arm')">🦾 臂上相机</button>
  <button id="c_local2" onclick="setCam('local2')">📺 MAXHUB 顶摄</button>
  <span class="sep"></span>
  <button id="m_ov" onclick="setMode('m_ov')">🧩 叠加图</button>
  <button id="m_raw" onclick="setMode('m_raw')">📷 原始图</button>
  <button id="m_both" class="on" onclick="setMode('m_both')">▣ 并排</button>
  <span class="sep"></span>
  <button id="m_full" onclick="setFull(true)">🖵 铺满窗口</button>
  <button onclick="fs()">⛶ 真全屏</button>
</div>
<div class="bar">
  <button class="go" onclick="gen('sim')">🎯 仿真场景投影</button>
  <button class="go" onclick="gen('vlm')">🧠 L5 大模型理解</button>
  <button class="go" onclick="gen('scene')">📋 场景契约框</button>
  <button onclick="gen('det')">🔍 真机检测</button>
  <span class="sep"></span>
  <button onclick="load()">↻ 刷新</button>
</div>
<div id="msg" class="msg"></div>
<div id="stage">
  <img id="raw" src="/arm.mjpg" alt="raw" onclick="fs()">
  <img id="ov" src="/overlay/arm.mjpg" alt="overlay" onclick="fs()">
  <div id="tape">帧龄 —</div>
  <button id="exitfull" onclick="setFull(false)">✕ 退出铺满</button>
</div>
<div class="foot">
  <span>规格 <b id="mode">—</b></span>
  <span>更新 <b id="age">—</b></span>
  <span><span class="lg" style="background:#22c55e"></span>仿真 <b id="n_sim">0</b></span>
  <span><span class="lg" style="background:#00b0ff"></span>大模型 <b id="n_vlm">0</b></span>
  <span><span class="lg" style="background:#eb3c3c"></span>检测 <b id="n_det">0</b></span>
  <span><span class="lg" style="background:#888"></span>跳过 <b id="n_skip">0</b></span>
  <span>手眼 <b id="he">—</b></span>
  <span>TCP <b id="tcp">—</b></span>
  <span>画框 <b id="ov_tag">0</b></span>
  <span>源 <b id="src">—</b></span>
  <span>任务 <b id="gen">—</b></span>
  <span>跳过 <b id="skip">—</b></span>
</div>
<script>
let CAM='arm', MODE='m_both', t0=Date.now();
const CAMS=['arm','local','local2'];
function setCam(c){
  CAM=c; t0=Date.now();
  CAMS.forEach(n=>{const b=document.getElementById('c_'+n); if(b) b.className=(n===c)?'on':'';});
  document.getElementById('raw').src='/'+c+'.mjpg?t='+t0;
  document.getElementById('ov').src='/overlay/'+c+'.mjpg?t='+t0;
}
function setMode(m){
  MODE=m;
  // 🐛 原写法 document.body.className=m 会把 m_full(铺满) 一起抹掉 ⇒ 用 classList 增删
  document.body.classList.remove('m_ov','m_raw','m_both');
  document.body.classList.add(m);
  ['m_ov','m_raw','m_both'].forEach(x=>{
    const b=document.getElementById(x); if(b) b.className=(x===m)?'on':'';});
}
function setFull(v){
  // 🖵 铺满: 藏页眉/按钮/页脚, 舞台占满整窗(图因此大 ~1.6 倍); Esc 或右上角 ✕ 退出
  document.body.classList.toggle('m_full', !!v);
  const b=document.getElementById('m_full'); if(b) b.className = v ? 'on' : '';
}
document.addEventListener('keydown', e=>{ if(e.key==='Escape') setFull(false); });
function fs(){
  // 点画面 = 全屏 (要更大的图就再点一次退出)
  if(!document.fullscreenElement){ (document.documentElement.requestFullscreen||function(){}).call(document.documentElement); }
  else { (document.exitFullscreen||function(){}).call(document); }
}
async function gen(kind){
  const r=await fetch('/gen?kind='+kind+'&cam='+CAM); const j=await r.json();
  document.getElementById('msg').textContent='⏳ '+j.msg+'（大模型理解约需 1~2 分钟，跑完自动出现在画面里）';
  setTimeout(load,1500);
}
async function load(){
  try{
    const r=await fetch('/scene.json'); const s=await r.json();
    const inf=(s._overlay_info||{})[CAM]||{};
    const g=s._gen||{};
    document.getElementById('mode').textContent=s.mode||'空';
    document.getElementById('src').textContent=(s.source||'').split('/').slice(-1)[0]||'—';
    document.getElementById('age').textContent=s.updated_at||'—';
    const o=inf.origins||{};
    document.getElementById('n_sim').textContent=o.sim||0;
    document.getElementById('n_vlm').textContent=o.vlm||0;
    document.getElementById('n_det').textContent=o.det||0;
    document.getElementById('n_skip').textContent=(inf.skipped||[]).length;
    document.getElementById('he').textContent=inf.tcp_ok?'已标定（见画面真值带）':'—';
    document.getElementById('tcp').textContent=inf.tcp_ok?'实时读取中':'未读到';
    const sk=(inf.skipped||[]).map(x=>x[0]+'('+x[1]+')').join(' · ')||'—';
    document.getElementById('skip').textContent=sk;
    document.getElementById('gen').textContent=(g.busy?('跑: '+g.busy):(g.last||'空闲'));
    document.getElementById('ov_tag').textContent=(inf.drawn||0);
    if(g.last) document.getElementById('msg').textContent='✓ '+g.last;
    // 真值带: 帧龄口径与工位总览一致 —— 优先源端自报, 其次「源已静止」, 最后才本端帧龄
    const st=await (await fetch('/stats')).json();
    const sv=st['ov_'+CAM]||st[CAM]||{};
    let _sa;
    if(sv.src_age_s!==undefined&&sv.src_age_s!==null) _sa='源帧龄 '+sv.src_age_s+'s';
    else if(sv.stalled) _sa='⛔ 源已静止 '+Math.round(sv.stall_s)+'s';
    else _sa='帧龄 '+(sv.age_s!==undefined?sv.age_s+'s':'—');
    document.getElementById('tape').textContent =
      '相机 '+CAM+' · '+_sa+
      ' · 源 '+(sv.fps!==undefined?sv.fps+'fps':'—')+
      ' · 画框 '+((inf.origins?Object.entries(inf.origins).map(([k,v])=>k+v).join(' '):''))+
      ' · '+(inf.tcp_ok?'手眼OK':'无手眼')+
      ' · '+new Date().toLocaleTimeString();
  }catch(e){}
}
setInterval(load,1500);load();
</script></body></html>"""


# 🎥 2026-09-27 老倪(三相机): 通用相机路由 —— 新增相机源不用再改路由表
STATION_PAGE = r"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Z-MAX 工位总览 · 6 路同屏 + 手动控制</title>
<style>
*{box-sizing:border-box}
html,body{margin:0;min-height:100%;background:#0d1117;color:#e6edf3;
  font:16px/1.45 system-ui,"Noto Sans CJK SC","Microsoft YaHei",sans-serif;
  /* 2026-09-28 老倪: 「工位总览这个页面怎么无法上下移动？只能看到6个视频窗口，下面的用鼠标无法滚动」
     原布局把整页锁成 height:100% + main 固定 calc(100% - 62px) ⇒ 内容超出就永远滚不到
     (3 倍高的判据图把它撑破，下面的面板/按钮全都够不着) ⇒ 改成整页可滚动：只留最小高度。 */
  overflow-y:auto;overflow-x:hidden}
header{display:flex;align-items:center;gap:14px;padding:10px 16px;background:#161b22;
  border-bottom:1px solid #30363d;position:sticky;top:0;z-index:9}
h1{font-size:24px;margin:0;letter-spacing:.5px}
.hint{color:#8b949e;font-size:15px}
.sp{flex:1}
.clk{font-variant-numeric:tabular-nums;color:#8b949e;font-size:17px}
.warnbar{background:#4b2b1a;border:1px solid #d29922;color:#f0c674;padding:5px 10px;
  border-radius:8px;font-size:15px;max-width:60vw}
main{display:grid;grid-template-columns:minmax(0,1fr) 640px;gap:12px;padding:12px}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;align-content:start}
.panel{background:#161b22;border:1px solid #30363d;border-radius:12px;overflow:hidden;
  display:flex;flex-direction:column;min-height:0}
.cap{display:flex;justify-content:space-between;align-items:baseline;gap:8px;padding:7px 10px;
  border-bottom:1px solid #21262d}
.ttl{font-size:18px;font-weight:600}
.meta{font-size:14px;color:#8b949e;font-variant-numeric:tabular-nums;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.panel img{width:100%;display:block;background:#010409;aspect-ratio:4/3;object-fit:contain}
.note{padding:8px 10px;font-size:15px;color:#f0c674;background:#2a2012;
  border-top:1px solid #4b3a1a;line-height:1.5}
.note b{color:#ffd479}
.dim{color:#8b949e}
.ok{color:#3fb950}.wa{color:#d29922}.bad{color:#f85149}
/* ── 右侧控制台 ── */
aside{display:flex;flex-direction:column;gap:10px;overflow:auto;min-height:0;padding-right:2px}
.card{background:#161b22;border:1px solid #30363d;border-radius:12px;padding:10px 12px}
.card h2{font-size:18px;margin:0 0 8px;color:#c9d1d9;letter-spacing:.3px}
.big{font-size:30px;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.25}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.row+.row{margin-top:8px}
.k{font-size:15px;color:#8b949e}
button{background:#21262d;color:#e6edf3;border:1px solid #30363d;border-radius:10px;
  font-size:20px;padding:12px 10px;cursor:pointer;font-family:inherit;touch-action:manipulation}
button:hover:not(:disabled){background:#2d333b;border-color:#8b949e}
button:disabled{opacity:.4;cursor:not-allowed}
.seg button{padding:10px 12px;font-size:19px;min-width:56px}
.seg button.on{background:#1f6feb;border-color:#1f6feb;color:#fff;font-weight:700}
#armbar{display:flex;align-items:center;gap:12px;padding:12px 14px;border-radius:12px;
  border:1px solid #d29922;background:#2a2012;font-size:20px;font-weight:700;color:#f0c674;
  width:100%;text-align:left}
#armbar.on{border-color:#3fb950;background:#0f2b17;color:#7ee787}
#armbar .st{font-size:22px}
.pad{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:8px}
.pad button{height:92px;font-size:24px;font-weight:600}
.pad .mid{background:#0d1117;border-style:dashed;font-size:19px;color:#8b949e;cursor:default;
  display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px}
.pad .mid b{font-size:30px;color:#e6edf3}
.rot{display:grid;grid-template-columns:1fr auto auto;gap:8px;align-items:center;margin-top:8px}
.rot button{font-size:21px;padding:14px 12px;min-width:104px}
.rot .lbl{font-size:17px;color:#c9d1d9}
.flash{animation:fl .9s ease-out}
body.locked .pad button[data-skill],body.locked .rot button[data-skill]{opacity:.55}
@keyframes fl{0%{background:#1f6feb;border-color:#58a6ff}100%{background:#21262d}}
#msg{font-size:22px;font-weight:700;margin:2px 0 6px;word-break:break-all}
#lines{background:#0d1117;border:1px solid #21262d;border-radius:8px;padding:8px;margin:0;
  font:14px/1.5 ui-monospace,Consolas,monospace;color:#9fb0c0;white-space:pre-wrap;
  max-height:190px;overflow:auto}
label.arm{display:flex;gap:10px;align-items:flex-start;cursor:pointer}
input[type=checkbox]{width:22px;height:22px;margin-top:2px}
input.num{width:84px;background:#0d1117;border:1px solid #30363d;border-radius:8px;
  color:#e6edf3;font-size:20px;padding:8px;font-family:inherit}
@media (max-width:1500px){
  main{grid-template-columns:minmax(0,1fr);height:auto}
  .grid{grid-template-columns:repeat(2,minmax(0,1fr))}
  aside{overflow:visible}
}
@media (max-width:900px){.grid{grid-template-columns:1fr}}
</style></head><body>
<header>
  <h1>🛰 工位总览</h1>
  <span class="hint">6 路同屏 · 右侧手动控制 (X Y Z 平动 / A B C 绕轴旋转)</span>
  <span class="sp"></span>
  <span class="warnbar" id="warn" style="display:none"></span>
  <span class="clk" id="clk"></span>
</header>
<main>
  <section class="grid">
    <div class="panel"><div class="cap"><span class="ttl">🦾 机器人臂上 D405</span>
      <span class="meta" id="m_arm">…</span></div>
      <img id="i_arm" data-mode="snap" data-src="/snapshot/overlay_arm.jpg" data-every="800"></div>
    <div class="panel"><div class="cap"><span class="ttl">💻 笔记本内置相机</span>
      <span class="meta" id="m_local">…</span></div>
      <img id="i_local" data-mode="snap" data-src="/snapshot/overlay_local.jpg" data-every="400"></div>
    <div class="panel"><div class="cap"><span class="ttl">📺 MAXHUB 顶摄</span>
      <span class="meta" id="m_local2">…</span></div>
      <img id="i_local2" data-mode="snap" data-src="/snapshot/overlay_local2.jpg" data-every="400"></div>
    <div class="panel"><div class="cap"><span class="ttl">🌈 D405 深度图</span>
      <span class="meta" id="m_depth">…</span></div>
      <img id="i_depth" data-mode="snap" data-src="/snapshot/depth.jpg" data-every="1500">
      <div class="note" id="n_depth" style="display:none"></div></div>
    <div class="panel"><div class="cap"><span class="ttl">🔍 金手指检测 (工控机 10082)</span>
      <span class="meta" id="m_aoi_gold">…</span></div>
      <img id="i_aoi_gold" data-mode="mjpg" data-src="/aoi_gold.mjpg">
      <div class="row" style="padding:6px 10px 2px"><span class="seg" id="gview">
        <button data-stream="/aoi_gold.mjpg" class="on">规整图</button>
        <button data-stream="/aoi_gold_raw.mjpg">原图</button></span></div>
      <div class="note" id="n_aoi_gold" style="display:none"></div>
      <div class="row" style="padding:4px 10px 2px">
        <button onclick="shot(10082)">📸 拍一帧</button>
        <button onclick="aoiDetect(10082)" style="font-weight:600">🔍 请求检测</button>
        <span id="aoi_det_msg" style="margin-left:8px;font-size:12px;opacity:.85"></span>
        <script>
        /* 2026-09-28 老倪: 「增加一个请求按钮, 发出正常的检测命令, 工控机本地也可以保存图片」
           走本服务 POST /api/aoi/detect → 转发工控机产线正常命令 POST /capture_detect
           (相机拍照 + 后台 YOLO); 工控机自己把原图落盘(saved_incoming)。
           结果整段 JSON 打在下面 <pre> 里 —— 可选中复制, 不弹窗、不截断。 */
        async function aoiDetect(port){
          const m=document.getElementById('aoi_det_msg'), o=document.getElementById('aoi_det_out');
          m.textContent='⏳ 已发出检测命令, 等判决…'; o.style.display='block'; o.textContent='';
          try{
            const t0=performance.now();
            const r=await fetch(_u('/api/aoi/detect?port='+port),{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
            const j=await r.json();
            m.textContent=(j.ok===true?'✅ ':'❌ ')+(j.msg||j.err||j.err2||'见下方 JSON')
                          +'  · 用时 '+((performance.now()-t0)/1000).toFixed(1)+'s';
            o.textContent=JSON.stringify(j,null,1);
          }catch(e){ m.textContent='❌ 请求失败: '+e; }
        }
        </script>
        <pre id="aoi_det_out" style="display:none;margin:4px 10px 8px;padding:8px;max-height:220px;overflow:auto;
             background:#0b1018;color:#cfe3ff;font-size:11px;line-height:1.45;border-radius:6px;
             white-space:pre-wrap;word-break:break-all;user-select:text"></pre>
        <label class="arm" style="font-size:15px;color:#8b949e">
          <input type="checkbox" id="auto82" style="width:18px;height:18px" checked>
          <span>自动取景(没照片时现拍一张)</span></label></div></div>
    <div class="panel"><div class="cap"><span class="ttl">🔍 表面检测 (工控机 10083)</span>
      <span class="meta" id="m_aoi_surface">…</span></div>
      <img id="i_aoi_surface" data-mode="mjpg" data-src="/aoi_surface.mjpg">
      <div class="note" id="n_aoi_surface"></div>
      <div class="row" style="padding:4px 10px 10px">
        <button onclick="shot(10083)">📸 拍帧 (真拍一次)</button></div></div>
  </section>
  <aside>
    <div class="card">
      <h2>🕹 手动控制台</h2>
      <div id="armbar">
        <button id="armbtn" onclick="armClick()" style="font-size:19px;padding:14px 16px;min-width:230px"
          title="现场安全: 真动必须先显式授权"><span id="armtxt">🔓 授权真动</span></button>
        <div style="flex:1">
          <div id="armstate2" style="font-size:19px">⛔ <b>未授权</b> · 点方向键只会算目标, <b>机械臂不会动</b></div>
          <span class="hint" id="armhint">现场安全: 只让守在机器旁的人授权 —— 先点「🔓 授权真动」, 再点一次「⚠️ 现场确认无人」。授权 5 分钟自动失效; 刷新页面也回到未授权(不记忆)。</span></div>
      </div>
      <div class="row" style="margin-top:10px">
        <span class="big" id="robot" style="font-size:20px">读取中…</span></div>
      <div class="hint" id="robot2"></div>
      <div class="big" id="tcp" style="margin-top:8px">X — Y — Z —</div>
      <div class="hint" id="tcp2"></div>
    </div>
    <div class="card">
      <h2>⏩ 平动 (走 /move_line)</h2>
      <div class="row"><span class="k">步长</span>
        <span class="seg" id="sX"><button data-v="5">5</button><button data-v="10" class="on">10</button>
        <button data-v="20">20</button><button data-v="50">50</button><button data-v="100">100</button></span>
        <span class="k">mm</span></div>
      <div class="pad">
        <span class="mid"></span>
        <button data-skill="L2.forward" data-p="d_mm">⏩ 前进<br><span class="hint">+X</span></button>
        <span class="mid"></span>
        <button data-skill="L2.left" data-p="d_mm">⬅️ 左移<br><span class="hint">+Y</span></button>
        <span class="mid">步长<b id="stepshow">10</b>mm</span>
        <button data-skill="L2.right" data-p="d_mm">➡️ 右移<br><span class="hint">−Y</span></button>
        <span class="mid"></span>
        <button data-skill="L2.backward" data-p="d_mm">⏪ 后退<br><span class="hint">−X</span></button>
        <span class="mid"></span>
        <button data-skill="L2.lift" data-p="d_mm">⬆️ 抬升<br><span class="hint">抬升需授权 · 警报会响(vz&gt;0.3mm/s)</span></button>
        <span class="mid"></span>
        <button data-skill="L2.lower" data-p="d_mm">⬇️ 下降<br><span class="hint">−Z</span></button>
        <span class="mid"></span>
      </div>
      <div class="hint" style="margin-top:8px">键盘: ↑↓←→ = 前后左右 · PgUp/PgDn = 升降 (真动时同样受执行器 1.5s 间隔限制)</div>
    </div>
    <div class="card">
      <h2>🔄 绕轴旋转 (走 /move_pose, 位置不动)</h2>
      <div class="row"><span class="k">角度</span>
        <span class="seg" id="sA"><button data-v="1">1</button><button data-v="5" class="on">5</button>
        <button data-v="10">10</button><button data-v="20">20</button></span>
        <span class="k">°</span></div>
      <div class="rot"><span class="lbl">A 绕工具X轴 · 俯仰</span>
        <button data-skill="L2.rot_a_neg" data-p="deg">↻ −A <span class="hint">5°</span></button>
        <button data-skill="L2.rot_a_pos" data-p="deg">↺ +A <span class="hint">5°</span></button></div>
      <div class="rot"><span class="lbl">B 绕工具Y轴 · 倾侧</span>
        <button data-skill="L2.rot_b_neg" data-p="deg">↻ −B <span class="hint">5°</span></button>
        <button data-skill="L2.rot_b_pos" data-p="deg">↺ +B <span class="hint">5°</span></button></div>
      <div class="rot"><span class="lbl">C 绕工具Z轴 · 自转</span>
        <button data-skill="L2.rot_c_neg" data-p="deg">↻ −C <span class="hint">5°</span></button>
        <button data-skill="L2.rot_c_pos" data-p="deg">↺ +C <span class="hint">5°</span></button></div>
      <div class="row" style="margin-top:8px"><span class="k">速度 (mm/s · 上限 1000)</span>
        <span class="seg" id="sSpd"><button data-v="1">1</button>
        <button data-v="10" class="on">10</button><button data-v="20">20</button><button data-v="50">50</button>
        <button data-v="100">100</button><button data-v="200">200</button>
        <button data-v="500">500</button><button data-v="1000">1000</button></span>
        <input class="num" id="spd" value="10"></div>
      <div class="hint" style="margin-top:6px">速度单位 = <b>mm/s</b>(1/10/20/50/100/200/<b>500</b>/<b>1000</b>, 上限 1000)。
        这是下给执行器的<b>名义</b>速度; 实际跑多快还受控制器自己的速度倍率限(在役实测约 10%: 名义 100 ⇒ 实际约
        10mm/s) —— 每次动作的「实测速率」在执行器日志里, <b>以实测为准</b>。键盘: A/B/C 加 Shift = 反向;
        单次 ≤30°(执行层守卫)。整页没有软急停, 急停请用示教器。</div>
    </div>
    <div class="card">
      <h2>📋 最近一次动作 (可复制)</h2>
      <div id="msg">—</div>
      <div class="row"><button id="copyb" onclick="copylog()">📄 复制原始日志</button>
        <button id="mq" onclick="moveReal()" style="display:none">🔓 授权真动(现场确认无人)</button></div>
      <pre id="lines">(点上面的按钮，这里出执行器的原始回执)</pre>
    </div>
    <div class="card">
      <h2>🛡 安全</h2>
      <div class="hint" id="armstate"></div>
      <div class="hint">急停请用示教器 / 现场急停按钮 —— 本页<b>没有</b>软急停，也不提供未验证的停止指令。
        真动前三查应: 上电 on · 无急停 · 无碰撞。</div>
    </div>
  </aside>
</main>
<script>
const $=(s)=>document.querySelector(s);
// 页面基址: 根目录访问(/station)时为空; 走子路径反代(/st/station, ECS 转发)时为 '/st'。
// 所有站内相对地址一律经 _u() 过一遍 —— 否则子路径反代下图片/接口都会打到站点根(404)。
// (2026-09-28 老倪: 「8793 这个通道推流到 ECS」)
const B=(location.pathname.replace(/\/[^/]*$/,'')||'');
const _u=(u)=>(typeof u==='string'&&u.charAt(0)==='/')?(B+u):u;
let STEP_MM=10, STEP_DEG=5;
/* 🔐 ARMED 不再预先固定: 由**服务端授权状态**决定(默认 false=未授权), 见 applyAuth()。
   老倪 2026-09-27: 「页面的授权真动 / 现场安全 / 授权」 —— 默认必须是未授权, 真动要人显式两步确认。 */
let ARMED=false, AUTH_LEFT=0, ARMWIN=300, AUTH_IP='', AUTH_PENDING=0;
function seg(id,cb){document.querySelectorAll('#'+id+' button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('#'+id+' button').forEach(x=>x.classList.remove('on'));
  b.classList.add('on'); cb(b.dataset.v);});}
seg('sX',v=>{STEP_MM=parseFloat(v); $('#stepshow').textContent=STEP_MM;
  document.querySelectorAll('.pad button[data-p=d_mm] .hint').forEach(h=>h.textContent=STEP_MM+'mm');});
seg('sA',v=>{STEP_DEG=parseFloat(v); document.querySelectorAll('.rot .hint').forEach(h=>h.textContent=STEP_DEG+'°');});
seg('sSpd',v=>{ $('#spd').value=v; });
function hhmmss(a){const d=new Date(Date.now()-a*1000);const p=n=>String(n).padStart(2,'0');
  return p(d.getHours())+':'+p(d.getMinutes())+':'+p(d.getSeconds());}
function fmt(x,n){return (x===null||x===undefined)?'—':Number(x).toFixed(n);}
async function post(url,body,ms){
  const ac=new AbortController(); const t=setTimeout(()=>ac.abort(), ms||20000);
  try{
    const r=await fetch(_u(url),{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body||{}),signal:ac.signal});
    return await r.json();
  } finally { clearTimeout(t); }
}
async function getj(url,ms){
  const ac=new AbortController(); const t=setTimeout(()=>ac.abort(), ms||8000);
  try{
    const r=await fetch(_u(url),{cache:'no-store',signal:ac.signal});
    return await r.json();
  } finally { clearTimeout(t); }
}
function _btns(on){document.querySelectorAll('button[data-skill]').forEach(b=>b.disabled=!on);}
function paintArm(){
  const b=$('#armbar'), on=ARMED;
  b.classList.toggle('on',on);
  $('#armtxt').textContent = on ? '🔒 立即撤销授权'
                                : (AUTH_PENDING?'⚠️ 再点一次: 现场确认无人':'🔓 授权真动');
  $('#armstate2').innerHTML = on
    ? ('✅ <b>真动已授权</b> · 剩 <b>'+Math.floor(AUTH_LEFT/60)+'分'
       +String(Math.max(0,Math.floor(AUTH_LEFT%60))).padStart(2,'0')+'秒</b>后自动失效 · 授权IP '+(AUTH_IP||'本机'))
    : '⛔ <b>未授权</b> · 点方向键只会算目标, <b>机械臂不会动</b>';
  $('#armhint').textContent = on
    ? '现场安全: 授权期内每点一次方向键, 机械臂就真的动一次(速度按下面档位, 执行器 1.5s 间隔); 人离开前点左边「🔒 立即撤销授权」。'
    : '现场安全: 只让守在机器旁的人授权 —— 点「🔓 授权真动」→ 再点一次「⚠️ 现场确认无人」。授权 '
      +Math.round(ARMWIN/60)+' 分钟自动失效; 刷新页面也回到未授权(不记忆)。';
  document.body.classList.toggle('locked',!on);
}
async function armClick(){
  if(ARMED){                                   // 撤销
    const j=await post('/ctl/arm',{on:false},8000);
    ARMED=false; AUTH_LEFT=0; paintArm();
    $('#msg').textContent=(j.msg||'🔒 已撤销授权: 现在点方向键不会动臂'); $('#msg').className='wa';
    return;
  }
  if(!AUTH_PENDING){                           // 第 1 步: 进入待确认(6s 内必须再点一次)
    AUTH_PENDING=Date.now(); paintArm();
    $('#msg').textContent='⚠️ 已按第 1 步 —— 确认机器旁没人、手不在臂内, 再点一次按钮上的「⚠️ 再点一次: 现场确认无人」才真正授权';
    $('#msg').className='wa';
    setTimeout(()=>{ if(AUTH_PENDING && Date.now()-AUTH_PENDING>6000){AUTH_PENDING=0;paintArm();} },6500);
    return;
  }
  AUTH_PENDING=0;                              // 第 2 步: 真授权
  const j=await post('/ctl/arm',{on:true,note:'页面两步确认(现场安全)'},8000);
  ARMED=!!j.armed; AUTH_LEFT=j.left_s||0; ARMWIN=j.window_s||ARMWIN; AUTH_IP=j.ip||'';
  paintArm();
  $('#msg').textContent=(j.msg||'✅ 真动已授权'); $('#msg').className='ok';
}
function applyAuth(a){                          // 服务端状态是唯一真相(到期/别人撤销都会同步过来)
  if(!a) return;
  const was=ARMED;
  ARMED=!!a.armed; AUTH_LEFT=a.left_s||0; ARMWIN=a.window_s||ARMWIN; AUTH_IP=a.ip||'';
  if(was&&!ARMED){
    const ls=a.last_stop||null, fresh=ls&&ls.ts&&(Date.now()/1000-ls.ts<180);
    let extra='';
    if(fresh&&ls.stopped) extra=' ⏹ 已对**在途动作**下达停止(/robot_stop 成功) —— 臂不会再多走。';
    else if(fresh) extra=' ⏹ 近 3 分钟内没有已下发的动作, 无需叫停。';
    else extra=' ⚠️ 已经下发到控制器的动作无法收回(慢速指令会走完), 只能等它到位或按急停 —— 本次已自动尝试叫停在途动作。';
    $('#msg').textContent='⌛ 授权已到期(或已被撤销) —— 自动回到未授权(现场安全)。要继续操作就先重新授权'+extra;
    $('#msg').className='wa';
  }
  paintArm();
}
function moveReal(){ armClick(); }              // 兼容旧按钮名
function flash(btn){try{btn.classList.remove('flash');void btn.offsetWidth;btn.classList.add('flash');}catch(e){}}
async function move(btn,force){
  const skill=btn.dataset.skill, p=btn.dataset.p;
  const v=(p==='deg')?STEP_DEG:STEP_MM;
  const spd=Math.max(1,Math.min(1000,parseFloat($('#spd').value||'10')||10));
  _lastMove={skill:skill,p:p,v:v};
  const real=ARMED;   // 🔐 只有已授权才真下发(服务端还会再拦一次); 未授权一律 dry-run 演练
  _btns(false); flash(btn);
  const unlock=setTimeout(()=>_btns(true),15000);   // 保障: 请求阻塞也必须把按钮放开
  $('#msg').textContent='下发中… (最多等 15s)'; $('#msg').className='wa';
  $('#mq').style.display='none';
  try{
    const j=await post('/ctl/move',{skill:skill,[p]:v,speed_mm_s:spd,arm:real?1:0},18000);
    const _el=(typeof j.elapsed_s==='number')?(' · 用时 '+j.elapsed_s.toFixed(1)+'s'):'';
    $('#msg').textContent=(j.ok?(j.dry?'🧪 ':'✅ ')+j.msg+_el:'⛔ '+j.msg+_el)
      +'  (对上 X/Y/Z 看有没有变就知道动没动)';
    $('#msg').className=(j.ok?(j.dry?'wa':'ok'):'bad');
    $('#lines').textContent=(j.lines&&j.lines.length?j.lines.join('\n'):'(执行器还没有回执)');
    if(j.denied||(j.ok&&j.dry)){           // 未授权点了 → 给**授权入口**(不绕闸门), 绝不"点了没反应"
      $('#mq').style.display='';
      $('#mq').textContent='🔓 授权真动(现场确认无人) —— 授权完再点一次刚才那个方向键';
    }
  }catch(e){
    $('#msg').textContent='请求没发出去/超时: '+e+' —— 若反复如此, 请关掉其它本机页面(浏览器对同一端口只有 6 条连接)';
    $('#msg').className='bad';
  }
  clearTimeout(unlock); _btns(true);
  poll();
}
let _lastMove=null;
async function moveReal(){ if(_lastMove) move(_lastMove,true); }
document.querySelectorAll('button[data-skill]').forEach(b=>b.onclick=()=>move(b));
function copylog(){
  const t=$('#lines').textContent+'\n'+$('#msg').textContent;
  navigator.clipboard.writeText(t).then(()=>{$('#msg').textContent='✅ 已复制到剪贴板';
    $('#msg').className='ok';},()=>{$('#msg').textContent='复制失败, 请手动选择文本';$('#msg').className='bad';});
}
async function shot(port){
  $('#msg').textContent='拍帧中(工控机要真拍一张并跑检测，可能要几十秒)…'; $('#msg').className='wa';
  try{const j=await post('/api/aoi/capture?port='+port,{},100000);
    $('#msg').textContent=(j.ok?'✅ ':'⛔ ')+('HTTP '+j.http+' '+(j.msg||'')+(j.got_image?' · 已取到图并显示':''));
    $('#msg').className=(j.ok?'ok':'bad');
    $('#lines').textContent=JSON.stringify(j,null,1);}catch(e){$('#msg').textContent='失败: '+e;}
  poll();
}
function panel(id,st,label){
  const m=$('#m_'+id); if(!m) return;
  const _im=$('#i_'+id);
  const _live=(_im&&_im.dataset.mode==='mjpg')?' · 🔴 实时推流':'';
  if(!st){m.textContent='未接'+_live; return;}
  const _pre=(label?label+' · ':'');
  // ⛔ 源已断(如深度源文件停更): 如实报警, 绝不把上一帧旧图说成在线/新鲜
  if(st.dead){
    m.innerHTML=_pre+'<span class="bad">⛔ 源已断 '+fmt(st.dead_s,1)+'s（无新帧, 不显示假新鲜值）</span>'+_live;
    return;
  }
  if(!st.online){m.textContent=_pre+'无帧'+_live; return;}
  /* 🕒 帧龄口径 (2026-09-28 修): 标的是**源端那一帧**的年龄, 不是本端合成帧的年龄。
     ① 源端自报(X-Frame-Age-S 之类) → 直接用它的数;
     ② 源连续返回同一张图 ≥2s     → 醒目报「源已静止 Ns」(源卡死也不许显示 0.01s);
     ③ 都没有(本地相机)           → 本端帧龄即源帧龄, 照实标。 */
  let _age;
  if(st.src_age_s!==undefined&&st.src_age_s!==null){
    _age='源帧龄 '+fmt(st.src_age_s,2)+'s'
      +(st.src_age_s>3?'<span class="bad">（源端那帧本来就旧）</span>':'');
  }else if(st.stalled){
    _age='<span class="bad">⛔ 源已静止 '+fmt(st.stall_s,0)+'s（源卡死, 不是实时）</span>';
  }else{
    _age='本端帧龄 '+fmt(st.age_s,2)+'s';   // 源端没自报、也没卡死: 明说这是"本端"量, 不冒充源端时间
  }
  m.innerHTML=_pre+_age+' · '+fmt(st.fps,1)+'fps · '+fmt(st.kb_per_frame,0)+'KB'+_live;
}
let _pollBusy=false, _okAt=Date.now(), _pollAt=0;
async function poll(){
  if(_pollBusy) return; _pollBusy=true; _pollAt=Date.now();
  let s=null, aoi=null, st=null;
  try{
    const j=await getj('/station/status?t='+Date.now(),6000);
    s=j.ctl; aoi=j.aoi; st=j.stats; _okAt=Date.now();
    try{ window.__stats=st||{}; }catch(_e){}
    const a82=$('#auto82');
    if(a82){const want=((j.aoi_auto||{})['10082']!==false); if(a82.checked!==want) a82.checked=want;}
  }catch(e){}
  try{
    if(!s) throw 0;
    const r=s.robot||{}, tp=s.tcp||{};
    $('#robot').innerHTML=(r.operation&&r.operation!=='idle'
        ?'<span class="wa">🔄 移动中 </span>':'')
      +'上电 '+(r.power==='on'?'<span class="ok">on</span>':'<span class="bad">'+(r.power||'?')+'</span>')
      +' · 运行 <span class="'+(r.operation==='idle'?'ok':'wa')+'">'+(r.operation||'?')+'</span>'
      +' · 报警 '+(r.has_error?'<span class="bad">有 '+(r.error_code||'')+'</span>':'<span class="ok">无</span>');
    const _ce=r.controller_error_logs||[];
    if(r.has_error){
      const _bridge=(!(_ce.length)&&(r.error_context||'')==='wait_until_idle');
      $('#robot').innerHTML+='<div class="hint" style="margin-top:4px">'
        +(_bridge
          ? '⚠ 这是<b>我们桥自己记的超时标记</b>(等机械臂 30s 没回 idle), 控制器侧无报警; '
            +'按现场规矩<b>不要重发同一条指令</b>, 手动点一下别的轴或重新上电即可清除。'
          : '控制器报警详情: '+_ce.join(' | '))
        +'<br>'+(r.error_reason||'')+'</div>';
    }
    $('#robot2').textContent='急停 '+(r.estop?'有':'无')+' · 碰撞 '+(r.collision?'有':'无')
      +' · 状态帧龄 '+fmt(r.age_s,2)+'s ('+(s.motion_armed?'服务侧已授权真动':'服务侧未授权=只能演练')+')';
    if(tp.xyz&&tp.xyz[0]!==null&&tp.xyz[0]!==undefined){
      $('#tcp').textContent='X '+fmt(tp.xyz[0],4)+'   Y '+fmt(tp.xyz[1],4)+'   Z '+fmt(tp.xyz[2],4);
      $('#tcp').className='big'+(tp.stale?' bad':'');
    }else{$('#tcp').textContent='读不到位姿';$('#tcp').className='big bad';}
    /* 🦾 位姿口径 (2026-09-28 修): 读 ROKAE SDK 直采文件(5Hz, endInRef), 不再是停更 15h 的
       tcp_pose.json。文件龄 >10s ⇒ 判失效, 醒目报「源已静止 Ns」, 绝不当作实时位姿。 */
    const _qs=(tp.quat||[]).map(v=>fmt(v,3)).join(', ');
    $('#tcp2').innerHTML=(tp.stale
      ? '<span class="bad">⚠ 位姿源已静止 '+fmt(tp.file_age_s,1)+'s（ROKAE SDK 直采文件龄 >10s, 判定失效 —— 上面数字是最后一帧, 勿当实时位姿）</span>'
      : '源 '+((tp.src||'')||'—')+' · 帧龄 '+fmt(tp.age_s,2)+'s')
      +' · 四元数 '+(_qs||'—');
    $('#armstate').innerHTML=(s.motion_armed
      ? '服务侧 <span class="ok">已开 --ctl-motion</span>：授权后才真的动臂。'
      : '服务侧 <span class="bad">未开 --ctl-motion</span>：无论怎么点都只演练不下发。')
      +'<br>🔐 真动授权: '+(s.auth&&s.auth.armed
        ? '<span class="ok">已授权 · 剩 '+Math.floor((s.auth.left_s||0)/60)+'分'
          +String(Math.max(0,Math.floor((s.auth.left_s||0)%60))).padStart(2,'0')+'秒</span> · 授权IP '
          +(s.auth.ip||'—')+' · 授权时刻 '+hhmmss(Math.max(0,(s.server_time||0)-(s.auth.since||0)))
        : '<span class="bad">未授权</span> · 默认就是未授权, 要动臂先在上面授权(两步确认)')
      +'<br>🚚 移动执行腿: '+(s.move_transport
        ? '<span class="'+(s.move_transport.transport==='sdk'?'ok':'')+'">'+s.move_transport.label+'</span>'
          +(s.move_transport.transport==='sdk'
             ? '（本机 SDK 直连 · 不经 Orin）' : '（Orin /move_line 那套栈没在跑时, 点按钮不会动）')
        : '—');
    applyAuth(s.auth);
    /* 🌈 深度格 (2026-09-28 修): 深度源(容器 ros_depth_stream 落的 depth_raw.npy)早断更,
       原先显示「帧龄 57312s · 拍照 17:43:49 · 0.0fps」像"有一路在用" ⇒ 改成醒目「深度源已断 Ns」。 */
    const d=s.depth||{};
    if(d.dead){
      $('#m_depth').innerHTML='<span class="bad">⛔ 深度源已断 '+fmt(d.dead_s,1)+'s</span>';
      const _nd=$('#n_depth');
      if(_nd){
        _nd.style.display='block';
        _nd.innerHTML='深度源 = <code>/home/ubuntu/zmax/zmax_data/ss_live/zmax_scene/depth_raw.npy</code>'
          +'(容器 ros_depth_stream 落盘)。该文件已 <b>'+fmt(d.dead_s,0)+'s</b> 没更新 ⇒ <b>源早断</b>。'
          +'这一格显示的是<b>最后一帧旧图</b>, 不是实时画面; 帧龄/拍照时刻一律按源停写那一刻算, 不伪造新鲜值。';
      }
    }else{
      $('#m_depth').innerHTML='帧龄 '+fmt(d.age_s,2)+'s · 拍照 '+hhmmss(d.age_s)
        +' · 中位 '+fmt(d.median_m,3)+'m · 有效 '+fmt(d.valid_pct,1)+'%';
      const _nd=$('#n_depth'); if(_nd) _nd.style.display='none';
    }
  }catch(e){}
  try{
    if(!st) throw 0;
    panel('arm',st.arm,(st.arm&&st.arm.label)||'');
    panel('local',st.local,(st.local&&st.local.label)||'');
    panel('local2',st.local2,(st.local2&&st.local2.label)||'');
    panel('depth',st.depth,'深度');
    panel('aoi_gold',st.aoi_gold,'规整图');
    panel('aoi_surface',st.aoi_surface,'表面');
  }catch(e){}
  if(aoi){
    const g=aoi['10082']||{}, sf=aoi['10083']||{};
    const gv=(g.verdict&&(g.verdict.count!==undefined||g.verdict.n!==undefined))
      ? ' · 上轮检出 '+((g.verdict.count!==undefined)?g.verdict.count:g.verdict.n)+' 个' : '';
    /* 🕒 金手指格帧龄也让**源端**说话: 工控机响应头 X-Frame-Age-S(g.src_frame_age_s)。
       没这个数才退回本端"取回来的时刻" —— 原来只报本端, 取回一张 100s 前的内存图也显示 0.9s。 */
    const _gsa=g.src_frame_age_s;
    $('#m_aoi_gold').innerHTML=(g.ok?'判据图在线':'取图失败')+gv
      +' · 源 '+fmt(g.kb,0)+'KB/帧 · '
      +((_gsa===null||_gsa===undefined)
        ? '本端帧龄 '+fmt(Date.now()/1000-(g.t||0),1)+'s'
        : '源帧龄 '+fmt(_gsa,2)+'s'+(_gsa>3?'<span class="bad">（工控机内存里那帧本就旧, 非实时）</span>':''));
    const ng=$('#n_aoi_gold');
    const noPhoto=/尚无照片|grab=1/.test(g.err||'');
    ng.style.display=((g.ok===false)||g.auto_grab)?'block':'none';
    if(g.ok===true&&g.auto_grab){
      ng.innerHTML='🔁 <b>自动取景</b>：工控机内存里没照片时替它现拍一张(最快 30s 一次) —— '
        +'这一格显示的是最近现拍的那张。<span class="dim">'+(g.note||'')+'</span>';
    } else if(g.ok===false){
      ng.innerHTML=(noPhoto
        ? '<b>工控机内存里当前没有照片</b> —— OPT 只在检测/拍照时留图, 它闲着的时候取就是 404「尚无照片」, '
          +'这就是这一格没画面的原因(不是我们链路断了)。<br>下面「自动取景」已默认打开: 发现没照片就替你现拍一张'
          +'(最快 30s 一次); 不想让它自己拍就取消勾选, 改用手点「📸 拍一帧」。拍过之后即使它又闲着, 这一格也保留最后一张。'
        : '取图失败：'+g.err);
      ng.innerHTML+='<br><span class="dim">源: '+(g.url||'')+'</span>';
    }
    const sfv=(sf.verdict&&(sf.verdict.count!==undefined))
      ? ' · 上轮判定 '+(sf.verdict.verdict||'')+' ('+sf.verdict.count+' 缺陷 · 推理 '+fmt(sf.verdict.ms,0)+'ms)' : '';
    if(sf.ok===true){ $('#m_aoi_surface').textContent+=' · 规整图=模型输入 kind=crop'+sfv; }
    if(sf.ok===false){
      $('#n_aoi_surface').style.display='block';
      $('#n_aoi_surface').innerHTML='<b>这一格还没有画面 —— 10083 那台程序还是 v2(没有取图路由)</b><br>'
        +'实测: 10083 上 55 条候选路径全 404, 只有 POST /capture_detect; 工控机上也没有第二个 HTTP 服务能取表面相机的图。<br>'
        +'<b>修法已经备好, 只等在那台机器上执行</b>: 把 <code>surface_10083_work_v4.py</code> 拷进 '
        +'<code>D:\\xspace\\ultralytics_AOI</code>, 停掉 v2 的进程后运行它 —— 端口还是 10083, '
        +'<b>v2 的文件一个字都不改</b>(出问题原样回 v2)。<br>'
        +'<b>它一上线, 本页不用改一行就出图</b> —— 这一格一直在轮询 <code>GET /picture?kind=crop</code> '
        +'(v4 新增的取图路由), 还会顺带显示它上一轮的判定(OK/NG + 缺陷数 + 推理耗时)。<br>'
        +'现在能做的: 点「📸 拍帧」真拍一次(图会存到工控机 ./surface_images/, 但在 v2 下取不回来)。';
      const lc=sf.last_capture;
      if(lc) $('#n_aoi_surface').innerHTML+='<br>上次拍帧: HTTP '+lc.http+' '+(lc.msg||'')
        +(lc.got_image?' · 已取到图':(lc.how?' · '+lc.how:''));
    } else { $('#n_aoi_surface').style.display='none'; }
  }
  $('#clk').textContent=new Date().toLocaleTimeString();
  const lag=(Date.now()-_okAt)/1000;
  const w=$('#warn');
  if(lag>7){ w.style.display=''; w.textContent='⚠ 状态已 '+lag.toFixed(0)
      +'s 没更新 —— 浏览器对同一主机(端口)只有 6 条连接, 可能被别的页面占满了。'
      +'本页已改成只剩 2 条(状态+串行快照), 若还卡请关掉同一个浏览器里其它本机页面再刷新。'; }
  else { w.style.display='none'; }
  _pollBusy=false;
}
setInterval(()=>{ if(_pollBusy && Date.now()-_pollAt>8000){ _pollBusy=false; } }, 2000);
/* ── 取图调度: 本页**一格 MJPEG 都不用**(HTTP/1.1 对同一 host:port 只有 6 条连接, 长连接会把
      状态/按钮请求全饿死) —— 6 格全走单帧快照且全局串行, 常占 1 条连接。 */
const _q=[]; let _busy=false;
function _pump(){ if(_busy||!_q.length) return; _busy=true;
  const f=_q.shift(); f(()=>{_busy=false;_pump();}); }
function _enq(f){_q.push(f);_pump();}
/* 🛡 2026-10-07 老倪现场实测(必须修): 本页(8793)的媒体把**同源 6 条名额**占满
   (ss 实测: 8793 已建立 6 条 / 8791 0 条) ⇒ 同一端口上的**控制请求排队/超时/迟到**,
   现场表现: 「点了没反应」、`Failed to fetch`、甚至迟到的旧动作才执行。
   修法: 本页**媒体**改走 8791(同一个进程 · 独立连接名额), 控制/状态请求独占 8793。
   只在"站台跑在 8793 且从内网/本机访问"时生效 —— 手机走隧道的情况不受影响。 */
/* 2026-11-25 Windows 冻结包: 只起单端口(--port 8793), 8791 根本不存在
   ⇒ 媒体一律走同端口(相对路径), 否则页面所有相机图 100% 加载失败 */
const _mb=()=>'';
const SNAPS=[...document.querySelectorAll('img[data-mode=snap]')].map(im=>({
  im:im, url:_u(_mb()+im.dataset.src), every:parseInt(im.dataset.every||'2000'), due:0, miss:0}));
/* 🔴 2026-09-27 老倪: 「金手指和表面检测要实时推流」 —— 这两格改走 MJPEG 长连接
   (各占 1 条连接; 加上 1 条状态轮询 + 1 条串行快照 = ≤4 条, 仍在本机 6 条名额内)。
   源侧本身是"每次检测才有一张", 所以看起来是"有新图就立刻推" + 帧龄如实标。 */
document.querySelectorAll('img[data-mode=mjpg]').forEach(im=>{
  im.classList.add('live'); im.src=_mb()+im.dataset.src+'?t='+Date.now();
});
/* 🔁 MJPEG 断线/停帧自愈 (2026-09-28 老倪: 「金手指和表面检测怎么没有图像」)
   根因: 推流进程一重启(换相机 / 守护纠正映射 / 控制台重新拉流), 这两格的长连接会**停在死连接**上
   —— 快照格每轮自己再请求所以自动恢复, MJPEG 不会 ⇒ 那两格永远空着(实测: 服务侧 /stats 帧序号在涨、
   curl 取流有真帧, 页面却是空的 ⇒ 问题在**页面连接**这一层)。
   判据(不猜, 都有数): ① img.onerror 立刻重连 ② 每 6s 比对 /stats 的 frames_served:
   在涨=连接活着; 连续 2 轮不涨 ⇒ 换 src(新时间戳)强制重连。 */
const MJPG=[...document.querySelectorAll('img[data-mode=mjpg]')].map(im=>({im:im, url:_u(_mb()+im.dataset.src), seen:-1, still:0}));
MJPG.forEach(rec=>{ rec.im.onerror=()=>setTimeout(()=>{ rec.im.src=rec.url+'?t='+Date.now(); rec.still=0; },1500); });
setInterval(()=>{
  const st=window.__stats||{};
  MJPG.forEach(rec=>{
    const v=st[rec.im.id.replace(/^i_/,'')]; if(!v) return;
    const n=v.frames_served; if(n===undefined||n===null) return;
    if(rec.seen<0){ rec.seen=n; return; }
    if(n>rec.seen){ rec.seen=n; rec.still=0; return; }
    if(++rec.still>=2){ rec.im.src=rec.url+'?t='+Date.now(); rec.still=0; }
  });
}, 6000);
document.querySelectorAll('#gview button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('#gview button').forEach(x=>x.classList.remove('on'));
  b.classList.add('on');
  const im=$('#i_aoi_gold');                    // 现在是 MJPEG 流: 换 src 就等于换源(旧连接自动断)
  if(im) im.src=_u(b.dataset.stream)+'?t='+Date.now();
});
const _a82=$('#auto82');
if(_a82) _a82.onchange=async()=>{
  $('#msg').textContent='切换自动取景…'; $('#msg').className='wa';
  try{const j=await post('/api/aoi/auto?port=10082&on='+(_a82.checked?1:0),{},8000);
    $('#msg').textContent=(j.ok?'✅ ':'⛔ ')+(j.note||''); $('#msg').className=(j.ok?'ok':'bad');
  }catch(e){$('#msg').textContent='切换失败: '+e; $('#msg').className='bad';}
};
setInterval(()=>{
  const t=Date.now();
  const p=SNAPS.filter(x=>x.due<=t).sort((a,b)=>a.due-b.due)[0];
  if(!p) return;
  _enq(done=>{
    const u=p.url+'?t='+Date.now();
    const pre=new Image();
    pre.onload=()=>{ p.im.src=u; p.due=Date.now()+p.every; p.miss=0; done(); };
    pre.onerror=()=>{ p.due=Date.now()+Math.max(3000,p.every); p.miss++; done(); };
    pre.src=u;
  });
}, 250);
/* 键盘: 方向键 = X/Y 点动, PgUp/PgDn = Z, A/B/C(+Shift 反向) = 绕轴旋转 */
const KEYS={'ArrowUp':'L2.forward','ArrowDown':'L2.backward','ArrowLeft':'L2.left',
  'ArrowRight':'L2.right','PageUp':'L2.lift','PageDown':'L2.lower'};
addEventListener('keydown',(e)=>{
  const t=e.target.tagName;
  if(t==='INPUT'||t==='TEXTAREA') return;
  let skill=KEYS[e.key];
  if(!skill && /^[abcABC]$/.test(e.key)){
    const ax=e.key.toLowerCase();
    skill='L2.rot_'+ax+(e.shiftKey?'_neg':'_pos');
  }
  if(!skill) return;
  const b=document.querySelector('button[data-skill="'+skill+'"]');
  if(b && !b.disabled){ e.preventDefault(); move(b); }
});
poll(); setInterval(poll,1500);
</script></body></html>

"""


_RE_MJPG = re.compile(r"^/(?P<ov>overlay/)?(?P<name>[A-Za-z0-9_]+)\.mjpg$")
_RE_SNAP = re.compile(r"^/snapshot/(?P<ov>overlay_)?(?P<name>[A-Za-z0-9_]+)\.jpg$")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    station_port = 0        # 工位总览专用端口, main() 里按 --station-port 设

    def log_message(self, *a):  # 静音
        pass

    def _send_gs_live(self):
        """代理取 Intel 渲染帧 —— 本机只转发, 不渲染。

        🔴 2026-11-17 老倪「intel 的 3dgs 没有推流么? 看不到 3dgs 的图像了」根因:
           这里原来写死 `http://127.0.0.1:8816`, 但本机**没有** 8816 的 ssh 隧道(只有 8812)
           ⇒ 每次 urlopen 直接 Connection refused ⇒ 页面拿到 503 ⇒ 3DGS 那格一直空。
           而 Intel 上 8816 是 0.0.0.0 监听, 本机直连 192.168.23.70:8816 是通的(实测 200/11KB)。
           ⇒ 改成可配置基址, 默认直连 Intel; 要回到隧道就设 ZMAX_GS_RENDER=http://127.0.0.1:8816。
        """
        _base = os.environ.get("ZMAX_GS_RENDER", "http://192.168.23.70:8816").rstrip("/")
        try:
            r = urllib.request.urlopen(_base + "/frame.jpg", timeout=6)
            b = r.read()
            age = r.headers.get("X-Frame-Age", "")
            self._send(200, "image/jpeg", b, {"Cache-Control": "no-store, max-age=0",
                                              "X-GS-Age": age, "X-GS-Src": "intel-xpu"})
        except Exception as e:                                               # noqa: BLE001
            self._send(503, "text/plain; charset=utf-8",
                       ("Intel 渲染流取不到: %s" % str(e)[:120]).encode())

    def _send_gs_live_health(self):
        """Intel 渲染器的健康/帧率透传(页面与 curl 取证用)。基址同上, 默认直连 Intel:8816。"""
        _base = os.environ.get("ZMAX_GS_RENDER", "http://192.168.23.70:8816").rstrip("/")
        try:
            r = urllib.request.urlopen(_base + "/health", timeout=5)
            self._send(200, "application/json; charset=utf-8", r.read(), {"Cache-Control": "no-store"})
        except Exception as e:                                               # noqa: BLE001
            self._send(503, "application/json; charset=utf-8",
                       ('{"ok": false, "err": "%s"}' % str(e)[:100]).encode())

    def do_GET(self):
        p = self.path.split("?")[0]
        # 📊 2026-10-23 老倪「这个分析最好能在控制台评估分析里直接加载 PPTX」:
        #   交付目录(zmax_data/deliverables 等)里的 .pptx 转成幻灯片 PNG 画廊, 同源直出。
        #   只读原文件; 转换结果按 (文件名, mtime, size) 缓存在 zmax_data/eval/ppt_cache。
        if p in ("/eval/ppt", "/eval/ppt/"):
            self._send(200, "text/html; charset=utf-8", _eval_ppt_page())
            return
        if p in ("/eval/ppt/list", "/eval/ppt/meta"):
            import json as _json
            _pp = _ppt_mod()
            _q = {}
            if "?" in self.path:
                for _kv in self.path.split("?", 1)[1].split("&"):
                    if "=" in _kv:
                        _k, _v = _kv.split("=", 1)
                        _q[_k] = _v
            if _pp is None:
                body = _json.dumps({"ok": False, "err": "ppt_preview 模块不可用(见服务日志)"},
                                   ensure_ascii=False).encode()
            elif p == "/eval/ppt/list":
                body = _json.dumps({"ok": True, "decks": _pp.list_decks()},
                                   ensure_ascii=False).encode()
            else:
                from urllib.parse import unquote as _uq
                _f = _uq(_q.get("f", ""))
                _force = _q.get("force") == "1"
                _m = _pp.deck_meta(_f, convert=True)
                if _force and _m.get("ok"):
                    import shutil as _sh
                    _d0 = _pp._find(_f)
                    if _d0:
                        _sh.rmtree(_pp._cache_dir(_d0), ignore_errors=True)   # noqa: SLF001
                    _m = _pp.deck_meta(_f, convert=True)
                body = _json.dumps(_m, ensure_ascii=False).encode()
            self._send(200, "application/json; charset=utf-8", body)
            return
        if p == "/eval/ppt/slide":
            _pp = _ppt_mod()
            _q = {}
            if "?" in self.path:
                for _kv in self.path.split("?", 1)[1].split("&"):
                    if "=" in _kv:
                        _k, _v = _kv.split("=", 1)
                        _q[_k] = _v
            from urllib.parse import unquote as _uq
            _f = _uq(_q.get("f", ""))
            try:
                _n = int(_q.get("n", "1"))
            except ValueError:
                _n = 1
            _sp = _pp.slide_path(_f, _n) if _pp else None
            if not _sp:
                self._send(404, "text/plain; charset=utf-8",
                           ("没有这一页: %s #%s" % (_f, _n)).encode("utf-8"))
            else:
                with open(_sp, "rb") as _fh:
                    self._send(200, "image/png", _fh.read())
            return
        if p == "/eval/ppt/file":
            _q = {}
            if "?" in self.path:
                for _kv in self.path.split("?", 1)[1].split("&"):
                    if "=" in _kv:
                        _k, _v = _kv.split("=", 1)
                        _q[_k] = _v
            from urllib.parse import unquote as _uq
            _f = _uq(_q.get("f", ""))
            _pp = _ppt_mod()
            _d = _pp._find(_f) if _pp else None                                    # noqa: SLF001
            if not _d:
                self._send(404, "text/plain; charset=utf-8", ("没有这个文件: %s" % _f).encode("utf-8"))
            else:
                with open(_d["path"], "rb") as _fh:
                    self._send(200, "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                               _fh.read(), {"Content-Disposition": 'attachment; filename="%s"' % _f})
            return
        # 🖼 2026-10-08 老倪「3DGS窗口白屏」: /gs_render.png 原来放在 elif 链尾部,
        #   被后面的通用保障分支截走 ⇒ 一律返回 not found ⇒ 面板图永远加载不出(白屏)。
        #   这里提到链首优先处理; 且 _send 必须收 bytes(传 str 会 TypeError 崩)。
        if p in ("/gs_render.png", "/api/gs_render.png"):
            # 🔴 2026-10-14 老倪「参考渲染图是一个历史帧」: 这里原来自己 sorted(glob(…), key=mtime) 取最新,
            #   与资产列表/查看器各自一套口径; 更早的版本还有个**字母序**取尾的重复分支(名字排序靠后
            #   的老资产会被当成"最新", 现场读到的正是"历史帧") —— 一条路径两个处理器, 改一个另一个照样生效。
            #   现在统一走 `_gs_latest_render()`: 与 `/gs/list`、3D 查看器**同一个**资产(按 gs.splat mtime)。
            #   渲染图来自哪个资产/什么时候渲的由状态 JSON 带给页面(自定义 X-* 头会被 _send 白名单丢掉)。
            _rp, _ra, _rm = _gs_latest_render()
            if not _rp:
                self._send(404, "text/plain", b"no render yet")
            else:
                try:
                    with open(_rp, "rb") as _f:
                        _d = _f.read()
                    self._send(200, "image/png", _d, {"Cache-Control": "no-store"})
                except Exception as _e:
                    self._send(500, "text/plain", ("render err: %s" % _e).encode())
            return
        if p in ("/", "/index.html"):
            body = PAGE.replace("__IDX__", str(self.server.local_dev)).encode("utf-8")
            self._send(200, "text/html; charset=utf-8", body)
        elif p in ("/ar", "/ar.html", "/ar3d", "/ar3d.html"):
            # 🥽 2026-10-19 老倪「回到以前 http://10.163.146.78:8793/ar 的状态吧, 以前就不卡」:
            #   他记的这个地址要能用。AR 页面/取帧/判据 API 的唯一依据在 8797(同一台机, 同源 /api 与 /snap),
            #   所以这里**只做 302**, 不在 8793 上再挂一层代理 —— 相机流服务(8791/8793)是本机最重的常驻进程,
            #   让 AR 页面的 10Hz 取帧穿它一趟只会把视频流拖慢。
            #   🧭 /ar3d = 独立三维页(只有三维视图), 同样只做 302 到 8797 的同名路径。
            _h = (self.headers.get("Host") or "").split(":")[0] or "127.0.0.1"
            self.send_response(302)
            self.send_header("Location", "http://%s:8797%s" % (_h, p))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        elif p in ("/overlay", "/overlay.html", "/scene", "/live"):
            # 🧩 2026-09-27: 叠加/现场实况页 —— 唯一依据 = tools/web/scene-overlay.html(按 mtime 热读)。
            #   之前这里发的是本文件内嵌的 OVERLAY_PAGE 旧副本 ⇒ 改 html 不生效(内嵌副本只认 arm 那路)。
            #   /app 原先也被 room.html 那条分支**抢先命中**(死代码), 现一并归位到同一份唯一依据。
            self._send(200, "text/html; charset=utf-8", _mobile_page())
        elif p.startswith("/dl/"):
            # 📦 2026-09-27 交付件下载(手机 APP 装包等): 只服务 tools/web/dl/ 这一个目录,
            #   文件名取 basename ⇒ 就算路径里塞 ../ 也穿不出去。
            _dl = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "dl")
            _fn = os.path.basename(p[len("/dl/"):])
            try:
                with open(os.path.join(_dl, _fn), "rb") as f:
                    _b = f.read()
                self._send(200, "application/vnd.android.package-archive"
                           if _fn.endswith(".apk") else "application/octet-stream", _b)
            except Exception as e:                                          # noqa: BLE001
                self._send(404, "text/plain; charset=utf-8",
                           ("没有这个文件: %s (%s)" % (_fn, e)).encode("utf-8"))
        elif p in ("/room", "/room.html", "/hil-live"):
            # 📱 2026-09-27 老倪: 手机 APP 现场页 —— 视频会议式看全工位相机 + 🙋 HIL 人机在环 + 🕹 远程操作
            #   页面本体独立成 tools/web/room.html(便于维护, 手机竖屏优先);
            #   HIL 部分直连本机 8795 的本地 HIL API = 与画布 n_hil 节点同一个大脑。
            #   ⚠ /app 与 /app.html 归 **场景叠加/现场实况页**(它们原来的分支被这里抢先命中成了死代码)。
            _rp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "room.html")
            try:
                with open(_rp, encoding="utf-8") as f:
                    _body = f.read()
                self._send(200, "text/html; charset=utf-8", _body.encode("utf-8"))
            except Exception as e:                                          # noqa: BLE001
                self._send(500, "text/plain; charset=utf-8",
                           ("room.html 读不到(%s): %s" % (_rp, e)).encode("utf-8"))
        elif p.startswith("/lib/"):
            # 📚 同域静态库(tools/web/lib/) —— 3DGS 查看器 JS 走这里, 不依赖 CDN
            _lb = _web_lib_bytes(p)
            if _lb is None:
                self._send(404, "text/plain", b"not found")
            else:
                _ct = ("application/javascript; charset=utf-8" if p.endswith(".js")
                       else ("text/css; charset=utf-8" if p.endswith(".css")
                             else "application/octet-stream"))
                self._send(200, _ct, _lb)
        elif p in ("/gs/live.jpg", "/gs/render.jpg"):
            # 🖥 2026-10-25 老倪: 「4060 只是显示，而 intel 要渲染好，推流过来」
            #   Intel 侧 gs_render_stream_intel.py 用 XPU 渲一帧(环绕相机路径) → 本机隧道 8812 风格转发。
            #   这里只做**代理取帧**, 本机不做任何 GPU 渲染。
            self._send_gs_live()
        elif p in ("/gs/live/health", "/gs/render/health"):
            self._send_gs_live_health()
        elif p in ("/gsview", "/gsview.html", "/3dgs", "/splat"):
            # 🧊 3DGS 场景(高斯球)查看页 —— 唯一依据 tools/web/gs_view.html 热读; 资产同域 /gs/*.splat
            self._send(200, "text/html; charset=utf-8", _gsview_page())
        elif p in ("/gs/list", "/api/gs/list"):
            # 资产清单(页面下拉用; 手机可 curl 取证)
            self._send(200, "application/json; charset=utf-8", _gs_list_json())
        elif p in ("/central/snap.jpg", "/central_snap.jpg"):
            # 中央相机(8812 只在 127.0.0.1, 是 ssh 隧道) ⇒ 由 8793 代取, 页面同源可用
            try:
                import urllib.request as _u
                with _u.urlopen("http://127.0.0.1:8812/snap.jpg", timeout=4) as _r:
                    self._send(200, "image/jpeg", _r.read())
            except Exception as _e:                                       # noqa: BLE001
                self._send(503, "text/plain; charset=utf-8", ("central cam 不可用: %s" % _e).encode())
        elif p == "/central_calib":
            # 🎯 中央相机标定点选页 (老倪 2026-11-19: 「怎么标定？」—— 6 个已知点 → PnP)
            _html = os.path.join(_REPO_ROOT, "tools", "web", "central_calib.html")
            try:
                with open(_html, "rb") as f:
                    self._send(200, "text/html; charset=utf-8", f.read())
            except OSError as e:
                self._send(404, "text/plain; charset=utf-8", ("缺 %s: %s" % (_html, e)).encode())
        elif p in ("/gs/recon", "/api/gs/recon"):
            # 📡 融合定位建图节点 out3: 高保真重建(3DGS)状态真源
            #    唯一依据 zmax_data/mapping/gs_recon_live.json (tools/gs_recon_state.py 写);
            #    本端点只读转发 + 带自身读取时刻, 不复制任何数字。
            self._send(200, "application/json; charset=utf-8", _gs_recon_json())
        elif p in ("/gs/latest_display.splat", "/api/gs/latest_display.splat") or p.endswith(".display60k.splat"):
            # 🪶 轻量显示副本(服务端预算 6 万高斯 ≈ 1.9MB): 页面默认走它。
            #    全量 86.7MB 只在用户显式要「🐘 全量」时才拉(新窗口/明确点击), 避免一开页就阻塞主线程。
            _b = _gs_display_bytes(p)
            if _b is None:
                self._send(404, "text/plain; charset=utf-8", b"display splat not available")
            else:
                self._send(200, "application/octet-stream", _b)
        elif p in ("/gs/latest.splat", "/api/gs/latest.splat") or p.endswith(".splat"):
            _b = _gs_splat_bytes(p)
            if _b is None:
                self._send(404, "text/plain; charset=utf-8", b"splat not found")
            else:
                self._send(200, "application/octet-stream", _b)
        elif p == "/gold_debug/frame.png":
            _b = _gold_debug_frame_png()
            if _b is None:
                self._send(500, "text/plain; charset=utf-8", b"frame fetch failed")
            else:
                self._send(200, "image/png", _b)
        elif p in ("/gold_debug", "/gold_debug.html"):
            self._send(200, "text/html; charset=utf-8", _gold_debug_page())
        elif p == "/station/gold/frame.png":
            _bgr = _gold_annot_fetch()
            if _bgr is None:
                with _GOLD_ANNOT_LOCK:
                    _rgb = _GOLD_ANNOT.get("rgb")
                _bgr = None if _rgb is None else cv2.cvtColor(_rgb, cv2.COLOR_RGB2BGR)
            if _bgr is None:
                self._send(502, "application/json; charset=utf-8",
                           json.dumps({"ok": False, "msg": "10082 取图失败"}).encode())
            else:
                _okp, _buf = cv2.imencode(".png", _bgr)
                self._send(200 if _okp else 500, "image/png", _buf.tobytes() if _okp else b"")
        elif p in ("/station/gold", "/station/gold.html"):
            self._send(200, "text/html; charset=utf-8", _gold_annot_page().encode("utf-8"))
        elif p == "/station/gold/auto":
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(_gold_annot_auto(), ensure_ascii=False).encode("utf-8"))
        elif p in ("/station/gold/stats", "/station/gold/train/status"):
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(_gold_annot_stats(), ensure_ascii=False).encode("utf-8"))
        elif p == "/aoi_big":
            # 🖥 金手指/表面 大图独立页 (右键打开, 可缩放/全屏)
            try:
                from urllib.parse import parse_qs as _pqs, urlparse as _up
                _qq = _pqs(_up(self.path).query)
                _nm = (_qq.get("name") or ["aoi_gold"])[0]
            except Exception:
                _nm = "aoi_gold"
            _nm = re.sub(r"[^A-Za-z0-9_]", "", str(_nm)) or "aoi_gold"
            self._send(200, "text/html; charset=utf-8", _aoi_big_html(_nm))
        elif p in ("/station", "/station.html", "/board"):
            # 🛰 工位总览: 6 窗同屏(3 相机 + 深度 + 金手指 + 表面) + 手动控制区
            # 老倪的浏览器里曾有两个窗口都开着本机页面, 把「同一主机 6 条连接」占满 ⇒
            # 本页的图/状态/按钮全排队(看起来就是"没图像 + 按钮点不动")。
            # 所以本页有**自己的端口**(--station-port, 默认 8793): 主端口的 /station 一律 302 过去,
            # 两个端口各自 6 条连接名额, 互不影响。
            sp = int(getattr(Handler, "station_port", 0) or 0)
            if sp and not getattr(self.server, "is_station", False):
                host = (self.headers.get("Host") or "").split(":")[0] or self.client_address[0]
                self.send_response(302)
                self.send_header("Location", "http://%s:%d%s" % (host, sp, p))
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            self._send(200, "text/html; charset=utf-8", _station_page())
        elif p in ("/app", "/app.html", "/m"):
            # 📱 手机版场景叠加页 (Z-MAX APP 首页「🧩 场景叠加」的跳转目标)
            self._send(200, "text/html; charset=utf-8", _mobile_page())
        elif p == "/scene.json":
            spec = _SO.load_spec() if _SO else {"error": "scene_overlay 未加载"}
            with _LOCK:
                spec = dict(spec)
                spec["_overlay_info"] = dict(_OV_INFO)
                spec["_gen"] = dict(_GEN_STATE)
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(spec, ensure_ascii=False).encode("utf-8"))
        elif p == "/gen":
            kind = cam = hint = ""
            if "?" in self.path:
                for kv in self.path.split("?", 1)[1].split("&"):
                    if kv.startswith("kind="):
                        kind = kv.split("=", 1)[1]
                    elif kv.startswith("cam="):
                        cam = kv.split("=", 1)[1]
                    elif kv.startswith("hint="):
                        hint = urllib.parse.unquote_plus(kv.split("=", 1)[1])
            if _SO is None:
                msg = "scene_overlay 未加载，叠加能力不可用"
            else:
                msg = _spawn_gen(kind, cam, hint) if kind in _GEN_KINDS else "未知 kind=%s" % kind
            self._send(200, "application/json; charset=utf-8",
                       json.dumps({"msg": msg}, ensure_ascii=False).encode("utf-8"))
        elif p == "/seg":
            # 🧩 开放词汇分割 (SAM3): 概念提示词 → 所有实例掩膜(像素级), 写 origin='seg' 进叠加规格
            #    GET /seg?cam=arm&texts=光模块,插孔&three_d=1   (texts 空 = 用默认三个概念, 回执里标明)
            cam, texts, t3d = "arm", "", "1"
            if "?" in self.path:
                for kv in self.path.split("?", 1)[1].split("&"):
                    if kv.startswith("cam="):
                        cam = urllib.parse.unquote_plus(kv.split("=", 1)[1])
                    elif kv.startswith("texts=") or kv.startswith("text="):
                        texts = urllib.parse.unquote_plus(kv.split("=", 1)[1])
                    elif kv.startswith("three_d="):
                        t3d = kv.split("=", 1)[1]
            res = _seg_run(cam, texts, t3d not in ("0", "false", "no", "off"))
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(res, ensure_ascii=False).encode("utf-8"))
        elif p == "/boxes":
            # 🖱 可交互框清单: 像素几何(3D 线框 8 角点 / 2D xyxy) + 稳定 id + 已删清单
            cam = "arm"
            if "?" in self.path:
                for kv in self.path.split("?", 1)[1].split("&"):
                    if kv.startswith("cam="):
                        cam = urllib.parse.unquote_plus(kv.split("=", 1)[1])
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(_boxes_payload(cam), ensure_ascii=False).encode("utf-8"))
        elif p == "/arm.mjpg":
            self._mjpeg("arm")
        elif p == "/local.mjpg":
            self._mjpeg("local")
        elif p == "/overlay/arm.mjpg":
            self._mjpeg("ov_arm")
        elif p == "/overlay/local.mjpg":
            self._mjpeg("ov_local")
        elif p == "/aoi_modelin.png":
            # 🆕 v11: 模型**实际吃的那张**(960x960 同帧派生图) 原样转发 —— 无损 PNG,
            #   像素与喂进 YOLO 的逐位相同; 响应头带 md5/尺寸/编号, 便于与 /last_result 对账。
            try:
                _st, _raw, _hd = _aoi_modelin_get()
                self._send(_st, "image/png", _raw, extra={
                    "X-Zmax-Modelin-Md5": _hd.get("X-Zmax-Modelin-Md5", ""),
                    "X-Zmax-Modelin-HW": _hd.get("X-Zmax-Modelin-HW", ""),
                    "X-Zmax-Modelin-N": _hd.get("X-Zmax-Modelin-N", "")})
            except Exception as _e:                                               # noqa: BLE001
                self._send(502, "application/json; charset=utf-8",
                           _jbytes({"code": 502, "msg": "取模型输入图失败: %s" % str(_e)[:120]}))
        elif p == "/aoi_surface_modelin.png":
            # 🆕 2026-09-30: 表面 10083 的"模型实际吃的那张"(v12 起的 /picture?kind=modelin)
            try:
                _st, _raw, _hd = _aoi_modelin_get("", 10083)
                self._send(_st, "image/png", _raw, extra={
                    "X-Zmax-Modelin-Md5": _hd.get("X-Zmax-Modelin-Md5", ""),
                    "X-Zmax-Modelin-HW": _hd.get("X-Zmax-Modelin-HW", ""),
                    "X-Zmax-Modelin-N": _hd.get("X-Zmax-Modelin-N", "")})
            except Exception as _e:                                               # noqa: BLE001
                self._send(502, "application/json; charset=utf-8",
                           _jbytes({"code": 502, "msg": "取表面模型输入图失败: %s" % str(_e)[:120]}))
        elif p == "/aoi_surface_modelin_meta":
            try:
                _st, _raw, _hd = _aoi_modelin_get("&meta=1", 10083)
                self._send(_st, "application/json; charset=utf-8", _raw)
            except Exception as _e:                                               # noqa: BLE001
                self._send(502, "application/json; charset=utf-8",
                           _jbytes({"code": 502, "msg": str(_e)[:120]}))
        elif p == "/aoi_modelin_meta":
            try:
                _st, _raw, _hd = _aoi_modelin_get("&meta=1")
                self._send(_st, "application/json; charset=utf-8", _raw)
            except Exception as _e:                                               # noqa: BLE001
                self._send(502, "application/json; charset=utf-8",
                           _jbytes({"code": 502, "msg": str(_e)[:120]}))
        elif p == "/snapshot/arm.jpg":
            self._snapshot("arm")
        elif p == "/snapshot/local.jpg":
            self._snapshot("local")
        elif p == "/snapshot/overlay_arm.jpg":
            self._snapshot("ov_arm")
        elif p == "/snapshot/overlay_local.jpg":
            self._snapshot("ov_local")
        elif p == "/stats":
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(self._stats(), ensure_ascii=False).encode("utf-8"))
        elif p == "/arch_status":
            # 🏛 架构窗口 L2→L5 聚合状态
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(_arch_status(), ensure_ascii=False).encode("utf-8"))
        elif p == "/motion":
            self._send(200, "application/json; charset=utf-8", _jbytes(_motion_state()))
        elif p == "/pose":
            # 🅰️🅱️🅲 右上角实时位姿 HUD 的**专用轻量端点** (2026-10-01 老倪: 「在这个页面的右上角,
            # 实时显示 x y z a b c 的数值」)。和 /ctl/status 里的 tcp 字段调**同一个函数** _rokae_pose()
            # ⇒ 同源同口径(不会出现页面两处读数不一样); 只读一个 5Hz 小 JSON, 开销微秒级,
            # 页面用 250ms 快轮询也不会给服务器添负担(整页 /station/status 聚合重, 保持 1.5s 不变)。
            self._send(200, "application/json; charset=utf-8", _jbytes(_rokae_pose()))
        elif p == "/ctl/status":
            self._send(200, "application/json; charset=utf-8", _jbytes(_ctl_status()))
        elif p == "/ctl/points":
            # 📍 1~7 号位状态(只读, GET 安全): 页面用它决定「绿按钮(有记录/可点) / 灰按钮(没记录)」。
            # 2026-09-30 老倪: 「有记录的点就是绿色按钮, 没有记录的点就是灰色按钮」。判据在服务端
            # (示教点库 + 注册表 + 白名单), 页面只画不算 —— 免得页面画出假绿(点了却没通道)。
            self._send(200, "application/json; charset=utf-8", _jbytes(_ctl_points()))
        elif p == "/api/space/points":
            # 🗺 69 个空间点（面板画地图）。只读。
            self._send(200, "application/json; charset=utf-8", _jbytes(_space_registry()))
        elif p == "/api/space/status":
            # 🧠 空间智能体总览：注册表版本 + shadow + 各点触发统计
            self._send(200, "application/json; charset=utf-8", _jbytes(_space_status()))
        elif p == "/api/space/recent":
            _n = 50
            for kv in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&"):
                if kv.startswith("n="):
                    try:
                        _n = max(1, min(400, int(kv.split("=", 1)[1])))
                    except ValueError:
                        pass
            self._send(200, "application/json; charset=utf-8", _jbytes(_space_recent(_n)))
        elif p == "/ctl/log":
            # 📜 执行器日志尾(只读, GET 安全): 页面用它追「等安全裁决 → 受理·已下发 / 拒发」这一行。
            # 为什么需要: 带 VL 安全闸时, 一次动作的最终结果在 45~190s 后才落在执行器日志里,
            # 而 /ctl/move 的回执只有 9s 窗口 —— 没有这个接口页面就只能停在"已收到"上, 现场会判"没反应"。
            _n = 14
            for kv in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&"):
                if kv.startswith("n="):
                    try:
                        _n = max(1, min(80, int(kv.split("=", 1)[1])))
                    except ValueError:
                        pass
            _sz = os.path.getsize(_L2_LOG) if os.path.exists(_L2_LOG) else 0
            _off = max(0, _sz - 60000)                      # 只看尾部 60KB(日志已 MB 级, 别整读)
            _t = _tail(_L2_LOG, _off, 60000)
            _ls = [l.strip() for l in _t.splitlines() if l.strip()][-_n:]
            _done = ""
            for l in _ls:
                if "受理:" in l or "🛑 被拦" in l or "⇒ 拒发" in l:
                    _done = l
            self._send(200, "application/json; charset=utf-8",
                       _jbytes({"ok": True, "n": len(_ls), "lines": _ls,
                                "done": bool(_done), "verdict": _done,
                                "log": _L2_LOG, "size": _sz}))
        elif p == "/station/status":
            # 🛰 页面只发**一条**状态请求 (3 条合并成 1) —— 见页面注释里的 HTTP/1.1 六连接坑
            payload = {"stats": self._stats(), "ctl": _ctl_status(),
                       "aoi_auto": _aoi_auto_status(),
                       # 🎛 2026-10-07: 笔记本相机当前源 (内置/USB) 也塞进这条, 页面不再多发一条请求
                       "cam_src": _src_status(),
                       # 🔁 2026-10-25: 模板版本号(= station.html mtime)。页面拿它和自己内联的
                       #    HTML_VER 比, 不一致就自动 reload —— 否则改完页面, 现场那个老标签页
                       #    还按老 data-src 取 overlay 烧字图, 看起来像"改了没生效"。
                       "html_ver": _station_ver()}
            with _AOI_LOCK:
                payload["aoi"] = {str(k): dict(v) for k, v in _AOI_INFO.items()}
            self._send(200, "application/json; charset=utf-8", _jbytes(payload))
        elif p.startswith("/station/plan/"):
            # 🧭 段表 + 状态 (只读; 不产生动作)
            _id = p[len("/station/plan/"):].strip("/")
            _p = _PLAN_CACHE.get(_id) or _ledger_find_plan(_id)
            if not _p:
                self._send(404, "application/json; charset=utf-8", _jbytes(
                    {"ok": False, "plan_id": _id, "reason": "找不到段表(先 POST /station/plan)"}))
            else:
                out = dict(_p)
                out["status"] = _ledger_status(_id)
                out["ok"] = True
                self._send(200, "application/json; charset=utf-8", _jbytes(out))
        elif p == "/station/ledger":
            # 🧾 最近规划/执行记录
            _n = 20
            for _kv in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&"):
                if _kv.startswith("n="):
                    try:
                        _n = max(1, min(200, int(_kv.split("=", 1)[1])))
                    except ValueError:
                        pass
            self._send(200, "application/json; charset=utf-8",
                       _jbytes({"ok": True, "n": _n, "events": _ledger_read(_n),
                                "ledger": STATION_LEDGER}))
        elif p in ("/cam/src", "/api/cam/src"):
            # 🎛 笔记本这一路换源状态 (只读; 换源必须 POST —— 与"只有 POST 能改状态"同一条规矩)
            self._send(200, "application/json; charset=utf-8", _jbytes(_src_status()))
        elif p in ("/api/aoi/last_result", "/aoi/last_result"):
            # 🧾 2026-09-30: 页面「最后结果」按钮 → 工控机 GET /last_result(只读)
            _p = 10082
            for _kv in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&"):
                if _kv.startswith("port="):
                    try:
                        _p = int(_kv.split("=", 1)[1])
                    except ValueError:
                        _p = 10082
            self._send(200, "application/json; charset=utf-8", _jbytes(_aoi_last_result(_p)))
        elif p in ("/api/aoi/log", "/aoi/log"):
            # 🔴 2026-11-26 老倪: 「在金手指和表面检测这两个窗口下面增加一个终端, 记录是否有请求」
            #   数据源 = _aoi_note() 里那个环形缓冲(所有拉图/检测/取参都从那儿过)。
            #   只读, 不改任何状态。
            _lp, _ln = 10082, 40
            for _kv in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&"):
                if _kv.startswith("port="):
                    try:
                        _lp = int(_kv.split("=", 1)[1])
                    except ValueError:
                        _lp = 10082
                elif _kv.startswith("n="):
                    try:
                        _ln = max(1, min(_AOI_LOG_MAX, int(_kv.split("=", 1)[1])))
                    except ValueError:
                        _ln = 40
            with _AOI_LOCK:
                _lq = list(_AOI_LOG.get(_lp) or [])
                _live = dict(_AOI_INFO.get(_lp) or {})
            self._send(200, "application/json; charset=utf-8",
                       _jbytes({"ok": True, "port": _lp, "n_all": len(_lq),
                                "now": _live, "lines": _lq[-_ln:]}))
        elif p == "/aoi/status":
            with _AOI_LOCK:
                d = {str(k): dict(v) for k, v in _AOI_INFO.items()}
            self._send(200, "application/json; charset=utf-8", _jbytes(d))
        else:
            # 🎥 2026-09-27: 通用路由 —— 任意相机源自动可用 (加相机不用改路由表)
            #   /<cam>.mjpg · /overlay/<cam>.mjpg · /snapshot/<cam>.jpg · /snapshot/overlay_<cam>.jpg
            m = _RE_MJPG.match(p)
            if m:
                self._mjpeg(("ov_" if m.group("ov") else "") + m.group("name"))
                return
            m = _RE_SNAP.match(p)
            if m:
                self._snapshot(("ov_" if m.group("ov") else "") + m.group("name"))
                return
            self._send(404, "text/plain", b"not found")

    def _real_ip(self) -> str:
        """真实来访 IP(授权/审计用)。

        🐛 2026-10-02: 手机 → ECS nginx → SSH 隧道 → 本机闸门 → 这里, 原来一律记成 127.0.0.1,
           页面上就显示「授权IP 127.0.0.1」(老倪报的 bug) —— 等于不知道谁授的权。
           闸门(tunnel_proxy._real_ip)已把 nginx 给的 X-Real-IP/X-Forwarded-For 透传下来, 这里取用。
        ⚠️ 只在**本机回环链路**(peer=127.0.0.1/::1)上采信这两个头: 产线网里别的机器直连时,
           头可伪造, 一律以真实 peer 为准。
        """
        peer = str((self.client_address or ("", 0))[0])
        if peer not in ("127.0.0.1", "::1", "localhost"):
            return peer
        xr = (self.headers.get("X-Real-IP") or "").strip()
        xf = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return xr or xf or peer

    def do_POST(self):
        """🕹 只有 POST 能触发动作(点动/拍帧) —— GET 一律不行。

        原因: 浏览器预取、截图工具、爬虫、甚至我自己的取证脚本都会 GET;
        绝不能因为一次预取就把机械臂动了 / 让产线相机拍一张。
        """
        p = self.path.split("?")[0]
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        body = {}
        if n:
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8", "ignore"))
            except Exception:                                                     # noqa: BLE001
                body = {}
        if p == "/api/central_pairs":
            # 🎯 中央相机标定: 页面点完 6 点 POST 上来 → 落 zmax_data/calib/central_pairs.json
            _pts = []
            for _it in (body.get("points") or []):
                try:
                    _pts.append({"name": str(_it.get("name") or "p%d" % len(_pts)),
                                 "p_base_mm": [float(v) for v in _it["p_base_mm"]],
                                 "px": [float(v) for v in _it["px"]]})
                except Exception:                                             # noqa: BLE001
                    continue
            _out = {"schema": "zmax.central_pairs.v1", "wh": [640, 480],
                    "t": time.strftime("%F %T"), "ip": self._real_ip(), "points": _pts}
            _p = os.path.join(_REPO_ROOT, "zmax_data", "calib", "central_pairs.json")
            os.makedirs(os.path.dirname(_p), exist_ok=True)
            try:
                with open(_p, "w", encoding="utf-8") as _f:
                    json.dump(_out, _f, ensure_ascii=False, indent=1)
                self._send(200, "application/json; charset=utf-8",
                           json.dumps({"ok": True, "n": len(_pts), "path": "zmax_data/calib/central_pairs.json"},
                                      ensure_ascii=False).encode())
            except OSError as e:
                self._send(500, "application/json; charset=utf-8",
                           json.dumps({"ok": False, "err": str(e)}).encode())
            return
        if p == "/station/gold/echo":
            # 📤 回显: 把页面上当前的框原样落到 /tmp, 让 agent 能读到"你画的是哪几根"。
            #    只读用途, 不写 YOLO 数据集(保存才写)。2026-11-17 老倪「我画完两个边界框了, 你看到了么」——
            #    框只在浏览器内存里, 服务端不落盘谁都不知道。
            try:
                _bs = [[int(round(float(v))) for v in _b[:4]] for _b in (body.get("boxes") or [])][:80]
            except Exception:                                                 # noqa: BLE001
                _bs = []
            _rec = {"t": time.strftime("%F %T"), "n": len(_bs), "boxes": _bs,
                    "note": str(body.get("note") or ""), "ip": self._real_ip()}
            _p = os.path.join("/tmp", "gold_boxes_echo.json")
            try:
                with open(_p, "w", encoding="utf-8") as _f:
                    json.dump(_rec, _f, ensure_ascii=False, indent=1)
                _msg = "已回显 %d 个框到 %s" % (len(_bs), _p)
            except Exception as _e:                                           # noqa: BLE001
                _msg = "回显失败: %s" % _e
            print("[gold/echo] %s" % _msg, flush=True)
            self._send(200, "application/json; charset=utf-8",
                       json.dumps({"ok": True, "msg": _msg, "n": len(_bs)},
                                  ensure_ascii=False).encode("utf-8"))
            return
        if p == "/station/gold/save":
            _r = _gold_annot_save(body.get("boxes") or [], body.get("note") or "")
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(_r, ensure_ascii=False).encode("utf-8"))
            return
        if p == "/station/gold/train":
            _r = _gold_annot_train(int(body.get("epochs") or 100), int(body.get("imgsz") or 640),
                                   body.get("name") or "")
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(_r, ensure_ascii=False).encode("utf-8"))
            return
        if p in ("/ctl/arm", "/api/ctl/arm"):
            # 🔐 授权真动 / 撤销(只有 POST 能改, 且记 IP+时刻审计)
            on = bool((body or {}).get("on"))
            _mode = str((body or {}).get("mode") or "window").lower()
            out = _auth_set(on, self._real_ip(),
                            str((body or {}).get("note") or ("页面授权" if on else "页面撤销")),
                            mode=_mode)
            if on and _mode == "debug":
                _m = "✅ 真动已授权(调试档 · 无时间限制): 只有点『🔒 立即撤销授权』或重启页面撤销才失效"
            elif on:
                _m = "✅ 真动已授权: %.0f 分钟内可直接操作, 到期自动失效" % ((out["left_s"] or 0) / 60.0)
            else:
                _m = "🔒 已撤销授权: 现在点方向键只算目标, 机械臂不会动"
            out.update({"ok": True, "code": 200, "msg": _m})
        elif p in ("/ctl/move", "/api/ctl/move"):
            out = _ctl_move(body if isinstance(body, dict) else {})
        elif p in ("/station/plan", "/api/station/plan"):
            # 🧭 点位 → 状态空间规划 → 段表 (只规划; 规划容器 plan-only ⇒ 构造上不动臂)
            out = _station_plan(body if isinstance(body, dict) else {})
        elif p in ("/station/exec_plan", "/api/station/exec_plan"):
            # 🕹 段表 → 逐段走 L2 (确认 + 授权窗缺一不可 ⇒ 403)
            out = _station_exec_plan(body if isinstance(body, dict) else {})
        elif p in ("/ctl/gs_map", "/api/ctl/gs_map"):
            # 🧭 3DGS 建图 (老倪 2026-10-01): GET=状态 / POST 一次=启动后台自动跑点建图(空间1→7)。
            #   跑点走既有授权+收口链; 采集/训练在 tools/gs_map_run.py; 状态文件让页面轮询。
            import glob as _g
            stf = os.path.expanduser("~/zmax/zmax_data/gs_map/status.json")
            if self.command == "POST":
                # 🐛 2026-10-01: 原来这里又 self.rfile.read(...) 读一次 body —— 而通用前奏已经读过,
                #   第二次读会**阻塞挂死**(页面点"开始建图"就没反应)。改成复用已读到的 body。
                _b = body if isinstance(body, dict) else {}
                if (_b.get("action") or "start") == "status":
                    pass                                    # 取状态 ⇒ 落到下面统一返回
                else:
                    # 🖐 2026-10-13 老倪定案: 建图改成「**我走点 + 你同步建图**」——
                    #   臂永远在现场手上 ⇒ 不授权真动、不碰手动白名单、不下发任何动作;
                    #   我们只做两件事: ① 全程连续采帧(横移过程全录) ② 每 45s 增量建图一轮。
                    #   回到旧的"程序自己跑点"模式: 环境变量 GS_MAP_MODE=auto 重启推流服务。
                    _manual = (os.environ.get("GS_MAP_MODE", "manual") != "auto")
                    _ai = {} if _manual else _auth_info()
                    if (not _manual) and (not _ai.get("armed")):
                        # 2026-10-07 现场: 点"开始建图"比点"授权真动"早 5 秒 ⇒ 后台任务启动瞬间读到
                        # motion_armed=false, fail-closed 立刻退出且**不重试** ⇒ 页面毫无反应。
                        # 现在当场拒 + 把原因返给页面(不再偷偷起一个必死的后台任务)。
                        return self._send(200, "application/json", json.dumps(
                            {"ok": False, "armed": False,
                             "msg": "⛔ 未授权真动 ⇒ 建图第一步就会被拦(而且它不会自己重试)。"
                                    "先点『🔓 授权真动』(二次确认), 再点『开始建图』。"},
                            ensure_ascii=False).encode("utf-8"))
                    try:
                        _st0 = json.load(open(stf, encoding="utf-8"))
                    except Exception:                                                 # noqa: BLE001
                        _st0 = {}
                    _run_age = _st_age_s(_st0)
                    if _st0.get("running") and _run_age < 300:
                        return self._send(200, "application/json", json.dumps(
                            {"ok": False, "armed": True,
                             "msg": "⚠️ 已有一轮建图在跑(%.0f 秒前开始, %s), 不重复启动。"
                                    % (_run_age, _st0.get("step") or "?")},
                            ensure_ascii=False).encode("utf-8"))
                    _win_old = float(_ai.get("window_s") or 0)
                    _win_msg = ""
                    if (not _manual) and (CA is not None):
                        try:
                            CA.grant(ip=_ai.get("ip") or "", window=_GS_MAP_WINDOW_S,
                                     note="自动建图 %s 起 · 窗口延长覆盖整轮(现场已在授权窗口内)"
                                          % time.strftime("%H:%M:%S"))
                            _win_msg = " · 真动授权窗口 %.0f→%.0f 分钟(覆盖整轮)" % (
                                _win_old / 60.0, _GS_MAP_WINDOW_S / 60.0)
                            print("[授权] 建图启动 ⇒ 窗口延长到 %.0fs (原 %.0fs)" % (_GS_MAP_WINDOW_S, _win_old), flush=True)
                        except Exception as _e:                                       # noqa: BLE001
                            print("[授权] 延长窗口失败(不影响启动): %s" % str(_e)[:80], flush=True)
                    _log = os.path.expanduser("~/zmax/zmax_data/gs_map/run.log")
                    os.makedirs(os.path.dirname(_log), exist_ok=True)
                    _flags = ("--manual --incremental --inc-steps 3000" if _manual else "")
                    subprocess.Popen(["bash", "-lc",
                                      "cd %s && nohup /home/ubuntu/zmax/venvs/gs-venv/bin/python tools/gs_map_run.py %s >> %s 2>&1 &"
                                      % (_REPO_ROOT, _flags, _log)],
                                     start_new_session=True)
                    return self._send(200, "application/json", json.dumps(
                        {"ok": True, "armed": True,
                         "msg": (("🖐 已启动**人工走点建图**: 臂不动(不用授权), 你走到哪就采到哪, "
                                  "每 45s 增量建图一轮; 收工点『⏹ 停止建图』") if _manual else
                                 ("已启动后台自动跑点建图(空间1→7)%s · 执行腿=%s"
                                  % (_win_msg, _move_transport_info()["label"]))),
                         "log": _log}, ensure_ascii=False).encode("utf-8"))
            try:
                _st = json.load(open(stf, encoding="utf-8"))
            except Exception:                                                         # noqa: BLE001
                _st = {"running": False, "status_line": "还没有跑过建图", "step": "idle"}
            _rp, _ra, _rm = _gs_latest_render()
            if _rp:
                _st["image_url"] = "/gs_render.png?t=__T__"
                # 渲染图来自哪个资产 + 什么时候渲的 ⇒ 页面就地标注, 避免"历史帧"再被误当当前图
                _st["image_asset"] = _ra
                _st["image_ts"] = time.strftime("%H:%M:%S", time.localtime(_rm))
                _st["image_age_s"] = int(max(0, time.time() - _rm))
            # 🐛 2026-10-01: _send 要的是 bytes, 原来这里传 str ⇒ 按钮点了必崩
            #   (TypeError: a bytes-like object is required, not 'str') ⇒ 页面看到空白/无反应。
            return self._send(200, "application/json", json.dumps(_st, ensure_ascii=False).encode("utf-8"))
        elif p in ("/ctl/record_point", "/api/ctl/record_point"):
            # 📝 把当前 TCP 真值记成号位示教点(零运动, 不需要真动授权; 只允许 slot1~slot7)。
            #    2026-09-30 老倪: 「4 5 6 号位, 你能自己实现记录么？」 ⇒ 现场点动到位后一键记住。
            out = _ctl_record_point(body if isinstance(body, dict) else {})
        elif p in ("/ctl/clear_point", "/api/ctl/clear_point"):
            # 🗑 清除一个空间点(老倪 2026-10-01: 「已经记录时, 再次点击, 就是清除这个记录」)。
            #    只收 space1~7; 零运动; 删前备份 + 留痕(space_points_removed.jsonl)。
            out = _ctl_clear_point(body if isinstance(body, dict) else {})
        elif p in ("/boxes/delete", "/api/boxes/delete"):
            # 🗑 删除选中的叠加框(操作者点选后)
            out = _boxes_edit(str((body or {}).get("cam") or "arm"),
                              (body or {}).get("ids") or [], "delete")
        elif p in ("/boxes/restore", "/api/boxes/restore"):
            # ↩ 恢复: 给 ids 恢复这些; 不给 ids ⇒ 清空删除清单
            _ids = (body or {}).get("ids") or []
            out = _boxes_edit(str((body or {}).get("cam") or "arm"), _ids,
                              "restore" if _ids else "restore_all")
        elif p in ("/api/aoi/detect", "/aoi/detect"):
            # 2026-09-28 老倪: 「增加一个请求按钮, 发出正常的检测命令, 工控机本地也可以保存图片」
            #   发的是**产线正常检测命令** POST /capture_detect(触发相机拍照 + 后台 YOLO),
            #   工控机自己会把 incoming 原图落盘(回执里的 saved_incoming) —— 这里只做转发,
            #   再把判决(/last_result: verdict/count/defects/耗时)取回来给页面显示。
            #   必须 POST(与点动同规矩): 预取/爬虫的 GET 绝不能触发产线相机拍照。
            _port = 10082
            if "port=" in self.path:
                try:
                    _port = int(self.path.split("port=")[1].split("&")[0])
                except Exception:                                                # noqa: BLE001
                    _port = 10082
            out = _aoi_detect(_port)
        elif p in ("/api/aoi/capture", "/aoi/capture"):
            port = 10083
            for kv in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&"):
                if kv.startswith("port="):
                    try:
                        port = int(kv.split("=", 1)[1])
                    except ValueError:
                        pass
            out = _aoi_capture(port, "aoi_surface" if port == 10083 else "aoi_gold")
        elif p in ("/api/aoi/auto", "/aoi/auto"):
            # 🔁 自动取景开关(只 POST 能改): 工控机内存里没照片时, 由本服务每 ≥30s 现拍一张
            port, on = 10082, None
            for kv in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&"):
                if kv.startswith("port="):
                    try:
                        port = int(kv.split("=", 1)[1])
                    except ValueError:
                        pass
                elif kv.startswith("on="):
                    on = kv.split("=", 1)[1] not in ("0", "false", "off", "")
            if on is not None:
                _AOI_AUTO[port] = bool(on)
            out = {"ok": True, "port": port, "auto": bool(_AOI_AUTO.get(port)),
                   "aoi_auto": _aoi_auto_status(),
                   "note": "自动取景 %s" % ("开(工控机没照片时现拍一张, 最快30s一次)"
                                          if _AOI_AUTO.get(port) else "关(只在手动点「拍一帧」时拍)")}
        elif p in ("/api/aoi/guide", "/aoi/guide"):
            # 🎯 位姿调整(老倪 2026-11-18): ?port=10082|10083, body 可带 {pose:{x,y,z}, axis, target_px}
            #   pose 缺省时用当前 TCP 真值(latest.json) —— 页面不需要自己拼位姿。
            _kv2 = dict(kv.split("=", 1) for kv in
                        (self.path.split("?", 1)[1] if "?" in self.path else "").split("&") if "=" in kv)
            _pt2 = _kv2.get("port") or "10082"
            try:
                _pt2 = int(_pt2)
            except (TypeError, ValueError):
                _pt2 = 10082
            _b2 = body if isinstance(body, dict) else {}
            _pose2 = _b2.get("pose")
            if not isinstance(_pose2, dict) or not _pose2:
                _pose2 = _tcp_pose_mm()
            out = _aoi_guide(port=_pt2, pose=_pose2,
                             axis=(_b2.get("axis") or "Y"),
                             target_px=float(_b2.get("target_px") or 0.0),
                             max_step_mm=float(_b2.get("max_step_mm") or 8.0))
        elif p in ("/api/aoi/guide_move", "/aoi/guide_move"):
            # 🎯 位姿调整→真机移动: ?port=10082|10083, body {max_step_mm, speed, dry}
            _kv3 = dict(kv.split("=", 1) for kv in
                        (self.path.split("?", 1)[1] if "?" in self.path else "").split("&") if "=" in kv)
            _pt3 = _kv3.get("port") or "10082"
            try:
                _pt3 = int(_pt3)
            except (TypeError, ValueError):
                _pt3 = 10082
            _b3 = body if isinstance(body, dict) else {}
            out = _aoi_guide_move(port=_pt3,
                                  max_step_mm=float(_b3.get("max_step_mm") or 5.0),
                                  speed=float(_b3.get("speed") or 5.0),
                                  dry=bool(_b3.get("dry")))
        elif p in ("/api/aoi/param", "/aoi/param"):
            # 🎛 按点位切曝光(老倪 2026-10-08): ?profile=pt1|pt2 或 ?exposure=&gain= —— 转发工控机 /param。
            #   实测实时生效(自动曝光关掉后写入被接受, 下一帧 p50 33→67) ⇒ **不用重启服务**。
            _kv = dict(kv.split("=", 1) for kv in
                       (self.path.split("?", 1)[1] if "?" in self.path else "").split("&") if "=" in kv)
            _pt = _kv.get("port") or "10082"
            try:
                _pt = int(_pt)
            except (TypeError, ValueError):
                _pt = 10082
            out = _aoi_param(port=_pt, profile=(_kv.get("profile") or "").strip() or None,
                             exposure=(_kv.get("exposure") or None), gain=(_kv.get("gain") or None), why="页面")
        elif p in ("/cam/src", "/api/cam/src"):
            # 🎛 2026-10-07 老倪: 笔记本这一路换源 (内置 ↔ USB)。
            #   只改"这一格采哪台设备" —— 通道名还是 "local" ⇒ 页面/叠加/VL 安全层自动跟随。
            _b = body if isinstance(body, dict) else {}
            _k = str(_b.get("kind") or "").strip().lower()
            if _k not in ("builtin", "usb", "off"):
                out = {"ok": False, "code": 400, "msg": "kind 只能是 builtin / usb / off"}
                out.update(_src_status())
            else:
                out = _src_apply(_k, persist=True, why="页面")
                out.update(_src_status())
                if not out.get("ok"):
                    out["code"] = 409
        else:
            self._send(404, "text/plain", b"not found")
            return
        self._send(int(out.get("code") or 200) if isinstance(out, dict) else 200,
                   "application/json; charset=utf-8",
                   json.dumps(out, ensure_ascii=False).encode("utf-8"))

    def _send(self, code: int, ctype: str, body: bytes, extra: dict = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for _k, _v in (extra or {}).items():
            if _v:
                self.send_header(_k, _v)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _snapshot(self, name: str):
        jpg, seq, _, _, _ = _get(name)
        # 2026-11-25 Windows 冻结包: 没带 --overlay 时 ov_* 帧槽永远是空的
        #   ⇒ 页面 arm/local/local2/depth 四格全 503、相机全黑。这里如实回落原图(不编造)。
        if (not jpg) and name.startswith("ov_"):
            jpg, seq, _, _, _ = _get(name[3:])
        # 🚫 2026-10-22: 本机相机被**主动关闭**(off 档, 让给微信视频通话)时, 别再回旧帧 ——
        #   否则页面停在一张冻住的画面上, 看着像"还在拍", 比明说没图更容易误导现场。
        if name in ("local", "ov_local") and int(_LOCAL_SRC.get("dev", -1)) < 0 \
                and _LOCAL_SRC.get("kind") == "off":
            self._send(503, "text/plain; charset=utf-8",
                       "本机相机已关闭(让给微信/视频通话): 在页面把本机那格切回「内置相机」即可恢复"
                       .encode("utf-8"))
            return
        if not jpg:
            self._send(503, "text/plain; charset=utf-8",
                       "该路还没有帧（检查相机/源）".encode("utf-8"))
            return
        self._send(200, "image/jpeg", jpg)

    def _mjpeg(self, name: str):
        self.send_response(200)
        self.send_header("Content-Type",
                         "multipart/x-mixed-replace; boundary=zmaxframe")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        last_seq = -1
        while not _STOP.is_set():
            # 🔴 2026-09-27 老倪: "有人在看这一格" 的心跳 —— AOI 两格靠它决定是否顶到设备上限连续触发
            _AOI_VIEW_TS[name] = time.time()
            jpg, seq, ts, src_ts, raw_kb = _get(name)
            if jpg is None or seq == last_seq:
                _STOP.wait(0.004)
                continue
            last_seq = seq
            try:
                self.wfile.write(b"--zmaxframe\r\n")
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(f"Content-Length: {len(jpg)}\r\n".encode())
                self.wfile.write(f"X-Frame-Age-S: {time.time()-src_ts:.3f}\r\n".encode())
                self.wfile.write(b"\r\n")
                self.wfile.write(jpg)
                self.wfile.write(b"\r\n")
            except (BrokenPipeError, ConnectionResetError, OSError):
                break

    def _stats(self):
        now = time.time()
        out = {}
        # 🎥 2026-09-27: 原始路全报 (arm/local/local2); 叠加路只在真有帧时报
        # 🛰 2026-09-27 工位总览: 深度源与工控机两路也一并报 (页面靠这张表出每格帧龄)
        names = [n for n in ("arm", "local", "local2", "depth", "aoi_gold", "aoi_gold_raw",
                            "aoi_surface")
                 if _FRAMES.get(n)]
        names += [n for n in sorted(_FRAMES) if n.startswith("ov_")
                  and _FRAMES.get(n, {}).get("jpg") is not None]
        for name in names:
            jpg, seq, ts, src_ts, raw_kb = _get(name)
            kb = (len(jpg) / 1024.0) if jpg else 0.0
            with _LOCK:
                f = _FRAMES[name]
                hist = f.setdefault("_hist", [])
                hist.append((now, seq))
                if len(hist) > 60:
                    hist.pop(0)
                if len(hist) >= 2 and (hist[-1][0] - hist[0][0]) > 0.2:
                    fps = (hist[-1][1] - hist[0][1]) / (hist[-1][0] - hist[0][0])
                else:
                    fps = 0.0
                # 🕒 源端新鲜度取证 (帧龄口径修, 2026-09-28):
                #   src_age_s  = 源端自报的帧龄(响应头 X-Frame-Age-S), 没有 = None
                #   stall_s    = 源连续返回同一张图的时长(帧字节签名不变)
                _hdr = f.get("_hdr_age_s")
                _stall_since = float(f.get("_stall_since") or 0.0)
                _stall_s = round(now - _stall_since, 1) if _stall_since else 0.0
                _stalled = bool(_stall_since) and _stall_s >= _SRC_STALL_S
            out[name] = {
                "online": jpg is not None,
                "fps": round(fps, 2),
                "kb_per_frame": round(kb, 1),
                "raw_kb_per_frame": round(raw_kb, 1),
                "compress_x": round(raw_kb / kb, 1) if kb > 0 else 0.0,
                "age_s": round(now - src_ts, 2) if src_ts else -1.0,
                # ── 帧龄如实口径 ──
                "src_age_s": (round(float(_hdr), 2) if _hdr is not None else None),
                "stall_s": _stall_s,
                "stalled": _stalled,
                "age_basis": ("hdr" if _hdr is not None else ("stall" if _stalled else "local")),
                "frames_served": seq,
                "label": _CAM_LABEL.get(name.replace("ov_", ""), ""),
            }
            if name == "arm":
                # 臂源这一帧到底从哪条路来 (直连 Orin / ssh 转发口), 页面/我都能核对
                out[name]["src_url"] = _ARM_SRC.get("url") or ""
                out[name]["src_switch"] = int(_ARM_SRC.get("n_switch") or 0)
                out[name]["src_err"] = _ARM_SRC.get("last_err") or ""
            if name == "depth":
                # 🌈 深度格: 源文件停更 ⇒ 如实报「深度源已断 Ns」(不是"帧龄 5 万秒"那种含糊)
                _dd, _dd_s = _depth_src_dead()
                out[name]["dead"] = _dd
                out[name]["dead_s"] = _dd_s
                out[name]["src_file"] = DEPTH_NPY
        return out


def _v4l_name(idx: int) -> str:
    """读 /dev/videoN 的真实设备名 (页面/日志直接显示"到底哪个摄像头", 不靠猜)"""
    try:
        with open("/sys/class/video4linux/video%d/name" % idx, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--quality", type=int, default=70, help="JPEG 质量 (60-80 推荐)")
    ap.add_argument("--fps", type=float, default=15.0, help="推流上限 fps")
    ap.add_argument("--arm-src", default="/home/ubuntu/zmax/zmax_data/ss_live/cam_rs.png",
                    help="手臂相机帧来源 (tap 落盘 PNG, 慢速模式)")
    ap.add_argument("--arm-raw", action="store_true",
                    help="手臂走全速模式: 读 ros_arm_tap_raw.py 落的 /dev/shm 原始帧")
    ap.add_argument("--arm-raw-path", default="/dev/shm/zmax_arm.raw")
    ap.add_argument("--arm-meta-path", default="/dev/shm/zmax_arm.meta")
    ap.add_argument("--arm-http", default="",
                    help="手臂走高速通道: 从 Orin rs_fast_node 的 JPEG 端点取帧(如 http://192.168.23.66:8792/frame.jpg)")
    ap.add_argument("--arm-fps", type=float, default=30.0, help="手臂取帧上限 fps")
    ap.add_argument("--local-dev", type=int, default=0, help="相机①本机 /dev/videoN")
    # 🎛 2026-10-07 老倪: 「笔记本摄像头要有切换功能, 用户能选择内置摄像头, 或者是USB摄像头」
    ap.add_argument("--local-src", default="auto", choices=["auto", "builtin", "usb"],
                    help="笔记本这一路开机先出哪台: auto(默认)=沿用页面上次的选择"
                         "(~/zmax/zmax_data/cam_local_src.json, 没有记录就是内置)")
    ap.add_argument("--usb-dev", type=int, default=-1,
                    help="USB 摄像头 /dev/videoN (-1=按卡名自动扫; 推荐自动 —— 插拔/换口后序号会变)")
    ap.add_argument("--usb-name", default="USB2.0 Camera",   # ⛔ 不含 RealSense: D435/D405 是 AR/手臂专用
                    help="USB 摄像头卡名匹配串(逗号分隔多个, 任一命中即可; 取 v4l2 卡名 —— "
                         "默认 'USB2.0 Camera,RealSense': 实测外接 Intel RealSense D435 的卡名是 "
                         "'Intel(R) RealSense(TM) Depth Camera', 只认 USB2.0 Camera 会把它判成不在位)")
    # 2026-11-25 (Windows 现场): 本机相机是独占的, 一抓就抢掉微信/浏览器视频通话的摄像头。
    #   工位总览/硬件工具箱要的是 8793 的 /station/status (不用摄像头帧), 所以默认不开本机两路,
    #   需要看画面时 ZMAX_CAM_LOCAL=1 (或手工带 --local/--local2) 再启动。
    ap.add_argument("--no-local", action="store_true",
                    default=not os.environ.get("ZMAX_CAM_LOCAL"),
                    help="不启第一路本机相机 (默认不启; ZMAX_CAM_LOCAL=1 打开)")
    # 🎥 2026-09-27 老倪: 三相机兼容 —— 第二路本机相机 (MAXHUB 电视顶摄) 或网络相机
    ap.add_argument("--local2-dev", type=int, default=-1,
                    help="相机②本机 /dev/videoN (MAXHUB 电视顶摄; -1=关)")
    ap.add_argument("--local2-url", default="",
                    help="相机②走网络: http(s) JPEG/MJPEG 或 rtsp:// (MAXHUB 联网模式)")
    ap.add_argument("--local2-label", default="",
                    help="相机②显示名 (如 '🎥 中央相机'); 空=按设备名/URL 自动取")
    ap.add_argument("--local2-fps", type=float, default=0.0,
                    help="相机②单独限帧 (0=沿用 --fps; 网络相机按源端真实帧率给, 别跟着 30 空转)")
    ap.add_argument("--no-local2", action="store_true",
                    default=not os.environ.get("ZMAX_CAM_LOCAL"),
                    help="不启第二路相机 (默认不启; ZMAX_CAM_LOCAL=1 打开)")
    ap.add_argument("--width", type=int, default=640)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--overlay", action="store_true", default=False,
                    help="开启场景叠加（真实流 + 仿真/大模型/检测框；页面 /overlay）")
    ap.add_argument("--overlay-src", default="arm",
                    choices=["arm", "local", "local2", "both", "all"],
                    help="叠加哪几路 (both=arm+local; all=三路)")
    ap.add_argument("--overlay-fps", type=float, default=12.0, help="叠加渲染上限 fps")
    # 🌈🏭🕹 2026-09-27 老倪: 工位总览 6 窗 —— 深度源 / 工控机 OPT 检测源 / 手动控制闸门
    ap.add_argument("--depth-fps", type=float, default=4.0, help="深度源刷新上限 fps (源话题实测仅 ~0.24Hz)")
    ap.add_argument("--station-port", type=int, default=8793,
                    help="工位总览 /station 专用端口 (0=不另开, 直接在主端口出页)。"
                         "为什么要单独端口: 浏览器对**同一主机:端口**只有 6 条连接, "
                         "老倪同时开着别的本机页面时会把主端口占满 ⇒ 总览页图表全排队")
    ap.add_argument("--no-depth", action="store_true", help="不起深度源 (D405 深度图窗口)")
    ap.add_argument("--depth-npy", default=DEPTH_NPY, help="容器 ros_depth_stream 落的原始深度数组")
    ap.add_argument("--depth-meta", default=DEPTH_META, help="同上配套的元数据 JSON")
    ap.add_argument("--aoi-fps", type=float, default=1.0,
                    help="工控机 OPT 取图频率 (默认 0.25 = 每 4s; 原图 6MB/帧, 别调太高)")
    ap.add_argument("--no-aoi", action="store_true", help="不起工控机金手指/表面检测源")
    ap.add_argument("--ctl-motion", action="store_true",
                    help="⚠️ 允许页面「授权真动」真的下发运动 (不加则一律 dry-run 演练)")
    ap.add_argument("--ctl-auth-window", type=float, default=300.0,
                    help="🔐 真动授权有效期(秒, 默认 300); 页面每次授权后这么久内有效, 到期自动失效")
    args = ap.parse_args()

    print(f"🎥 Z-MAX 实时视频流（压缩）· JPEG q{args.quality} · 推流 ≤{args.fps}fps",
          flush=True)
    if args.arm_http:
        print(f"   手臂源(高速HTTP): {args.arm_http} ← Orin D405 直驱节点", flush=True)
        threading.Thread(target=arm_http_worker,
                         args=(args.arm_http, args.arm_fps),
                         daemon=True, name="arm-http").start()
    elif args.arm_raw:
        print(f"   手臂源(全速): {args.arm_raw_path} ← ros_arm_tap_raw.py", flush=True)
        threading.Thread(target=arm_raw_worker,
                         args=(args.arm_raw_path, args.arm_meta_path,
                               args.quality, args.fps),
                         daemon=True, name="arm-raw").start()
    else:
        print(f"   手臂源(慢速): {args.arm_src}", flush=True)
        threading.Thread(target=arm_worker,
                         args=(args.arm_src, args.quality, args.fps),
                         daemon=True, name="arm").start()
        # 2026-11-25 Windows 现场: tap 落盘文件(/home/ubuntu/...、/dev/shm/...)根本不存在,
        #   arm_worker 永远等不到帧 ⇒ 同时挂一路 Orin JPEG 直取(8792/8794), 拿到就出图。
        if not os.path.exists(str(args.arm_src)):
            print("   手臂源: 本机 tap 文件不存在 → 追加 Orin HTTP 直取", flush=True)
            threading.Thread(target=arm_http_worker,
                             args=("", args.arm_fps),
                             daemon=True, name="arm-http-fallback").start()
    _CAM_LABEL["arm"] = "🦾 机器人臂上 D405 (Orin)"
    if not args.no_local:
        # 🎛 笔记本这一路 = 「内置 ↔ USB」可换源 (页面 [内置|USB] 按钮 → POST /cam/src,
        #   本进程内即时重开设备; 选择落盘 ⇒ 重启后仍是用户选的那台)
        _USBCFG["name"] = args.usb_name
        _USBCFG["dev"] = int(args.usb_dev)
        _LOCAL_SRC["builtin_dev"] = int(args.local_dev)
        want = args.local_src if args.local_src in ("builtin", "usb") else _src_load()
        # 2026-11-07 修: kind=off 时 _src_dev() 恒 -1, 原逻辑会把它当"设备不在位"退回 builtin
        #   ⇒ 用户把这一路让给微信/视频通话后, 任何一次 systemd 重启都立刻抢回 /dev/video0
        #   (推流守护因此每 5 分钟判 ❌ 再重启一次)。off 必须原样保留。
        if want != "off" and _src_dev(want) < 0:   # 选中的那台不在位 ⇒ 退回内置 (不空转/不黑屏)
            if want == "usb":
                print(f"   ⚠ 上次选的是 USB 摄像头, 但按卡名 '{args.usb_name}' 现在没扫到 ⇒ 先按内置起"
                      f"（插上后在页面点 [USB] 即可切过去）", flush=True)
            want = "builtin"
        _LOCAL_SRC["kind"] = want
        _LOCAL_SRC["dev"] = _src_dev(want)
        _dev0 = _LOCAL_SRC["dev"] if _LOCAL_SRC["dev"] >= 0 else args.local_dev
        _CAM_LABEL["local"] = _src_label(want, _dev0)
        print(f"   相机① 笔记本: {_CAM_LABEL['local']}", flush=True)
        print("      可换源(页面 [内置|USB]): " + " · ".join(
            "%s→%s" % (o["kind"], ("/dev/video%d" % o["dev"]) if o["dev"] >= 0 else "未接")
            for o in _src_kinds()), flush=True)
        threading.Thread(target=local_worker,
                         args=(_dev0, args.quality, args.width, args.height,
                               args.fps, "local", True),
                         daemon=True, name="local").start()
    # 🎥 三相机: 第二路 (MAXHUB 电视顶摄: 本机 USB 或网络流二选一)
    if not args.no_local2 and (args.local2_url or args.local2_dev >= 0):
        if args.local2_url:
            _CAM_LABEL["local2"] = args.local2_label or ("📺 " + args.local2_url.split("//")[-1][:34])
            print(f"   相机② 网络: {args.local2_url}  名: {_CAM_LABEL['local2']}", flush=True)
            threading.Thread(target=url_cam_worker,
                             args=(args.local2_url, (args.local2_fps or args.fps), "local2",
                                   args.quality),
                             daemon=True, name="local2-url").start()
        else:
            _nm2 = _v4l_name(args.local2_dev)
            _CAM_LABEL["local2"] = (args.local2_label or ("📺 " + (_nm2 or ("/dev/video%d" % args.local2_dev))))
            print(f"   相机② 本机: /dev/video{args.local2_dev} = {_nm2 or '(无名)'}", flush=True)
            threading.Thread(target=local_worker,
                             args=(args.local2_dev, args.quality, args.width,
                                   args.height, args.fps, "local2"),
                             daemon=True, name="local2").start()

    # ── 🔁 点位唯一依据 → 配置实时跟随（老倪 2026-10-12: 「其它点, 得实时更新, 必须实时」）──
    threading.Thread(target=_config_watch_worker, args=(1.5,), daemon=True,
                     name="cfg-watch").start()
    print("   🔁 配置实时跟随: 盯 %s ⇒ 一变就重建 config/tasks/tasks.json"
          % " · ".join(_CONFIG_SOURCES), flush=True)

    # ── 场景叠加（老倪 2026-09-27）──
    if args.overlay:
        if _SO is None:
            print("   ⚠ 场景叠加: scene_overlay 未加载 ⇒ 叠加不可用（纯推流不受影响）", flush=True)
        else:
            he = _SO.load_handeye()
            _m = {"arm": ["arm"], "local": ["local"], "local2": ["local2"],
                  "both": ["arm", "local"], "all": ["arm", "local", "local2"]}
            srcs = _m.get(args.overlay_src, ["arm"])
            # TCP 真值改由后台线程刷, 叠加循环只取最新值(否则每 2s 一次 ssh 读会把帧率拖到 3fps)
            threading.Thread(target=_tcp_refresher, args=(2.0,), daemon=True,
                             name="tcp-refresh").start()
            for s in srcs:
                threading.Thread(target=overlay_worker, args=(s, args.overlay_fps),
                                 daemon=True, name="ov-" + s).start()
            print(f"   🧩 场景叠加: 已开 [{'+'.join(srcs)}] ≤{args.overlay_fps}fps · "
                  f"手眼 {'✓ |t|=%.0fmm' % (np.linalg.norm(he['X'][:3, 3]) * 1000) if he['ok'] else '✗未标定(仅臂上臂有真几何)'}"
                  f" · 规格 {_SO.SPEC_PATH}", flush=True)
            print("      注: 真几何投影(仿真框)只对**臂上相机**成立 —— 本机/USB 相机无手眼标定,"
                  " 那两路只画 检测/大模型 2D 框", flush=True)
            print(f"      叠加页: http://0.0.0.0:{args.port}/overlay", flush=True)

    # ── 🌈 深度源 (D405 深度图) ──
    if not args.no_depth:
        _CAM_LABEL["depth"] = "🌈 D405 深度图 (彩色化)"
        threading.Thread(target=_depth_worker,
                         args=(args.depth_npy, args.depth_meta, args.depth_fps),
                         daemon=True, name="depth").start()
        print(f"   🌈 深度源: {args.depth_npy} ≤{args.depth_fps}fps "
              f"(容器 ros_depth_stream.py 落盘; 话题实测 ~0.24Hz ⇒ 帧龄如实标)", flush=True)
    # ── 🏭 工控机 OPT 检测源 (10082 金手指 / 10083 表面) ──
    if not args.no_aoi:
        _aoi_note_init()
        _CAM_LABEL["aoi_gold"] = "🔍 金手指检测 (工控机 OPT)"
        _CAM_LABEL["aoi_gold_anno"] = "🧾 金手指检测框 (叠加结果)"
        _CAM_LABEL["aoi_surface"] = "🔍 表面检测 (工控机 OPT)"
        _CAM_LABEL["aoi_surface_raw"] = "🖼 表面检测整板原图 (工控机 OPT)"
        # 2026-09-28 老倪: 「工控机拍摄的照片与你的金手指判据图不一样, 要跟判据图保持一致」+
        #   「改成一样的, 产线可以切换」⇒ 金手指格改**口径感知** (见 _aoi_gold_worker 文档):
        #     口径 canonical(默认) = 老口径(kind=origin → 本地原比例+去倾角+3× → 900x332)
        #     口径 same           = 工控机送检那张(kind=crop 内存帧) 本地零加工直显 ⇒ 页面 == 模型输入
        #   页面上的「判据口径：规范/同一」按钮 = POST /api/aoi/caliber → 转发工控机 POST /caliber。
        threading.Thread(target=_aoi_gold_worker,
                         args=(10082, "aoi_gold", args.aoi_fps, "aoi_gold_raw", "aoi_gold_anno"),
                         daemon=True, name="aoi-gold").start()
        # 2026-09-30 老倪: 「表面检测也要增加判据图, 将光模块整体切割出来, 调整好水平状态, 不要背景;
        #   增加判据图 和 整板原图 两个按钮」⇒ 表面格改成:
        #     判据图 = 取工控机 v12.1 的 **kind=judge**(已在工控机切好模块+调平+定尺 1600x300) ⇒ 本地零加工;
        #     整板原图 = 低频取 kind=origin(原图缩图) ⇒ /aoi_surface_raw.mjpg。
        #   模型输入那张(1280 全幅规范图)不受影响, 仍可在 /aoi_surface_modelin.png 看。
        # 🆕 2026-11-18 老倪「10083 一样」: 表面主图 = 工控机 kind=crop(letterbox 1280 规范图,
        #   就是送 YOLO 那张), 本地零加工; 另一格是原图。不再本地切刚体当判据图。
        # 🔴 2026-11-27 老倪「规整图要水平，你现在是垂直的」「表面窗口太小」——
        #   10083 现在抓图后会先把竖直长条转 90° 变水平（judge_ok 已能通过），
        #   但 worker 取 kind=crop 是**方形 1280 letterbox**（模型输入那份），
        #   本机 surface_judge 在方形图上裁不出刚体 ⇒ 一直回退方形图 ⇒ 左右大黑边、窗口显小。
        #   改取 kind=origin(原图，且已是转正后的横图) ⇒ surface_judge 能裁出 1400×192 宽条。
        threading.Thread(target=_aoi_worker,
                         args=(10083, "aoi_surface", args.aoi_fps, "judge", False, True,
                               "aoi_surface_raw", "origin", 4),
                         daemon=True, name="aoi-surface").start()
        print(f"   🏭 工控机检测源: 10082 金手指(**口径感知**: canonical=本地 原比例+去倾角+3×→900×332 · "
              f"same=直接显示工控机送检那张 kind=crop, 零本地加工; 另推 /aoi_gold_anno.mjpg = 判据图+检测框) "
              f"+ 10083 表面 @≤{args.aoi_fps}Hz (只 GET 不触发拍照; /aoi_surface.mjpg=**判据图**(工控机 v12.1 切模块+调平) "
              f"· /aoi_surface_raw.mjpg=整板原图; 模型输入那张看 /aoi_surface_modelin.png) "
              f"· 两路都推 MJPEG: /aoi_gold.mjpg · /aoi_surface.mjpg", flush=True)
    # ── 🕹 手动控制闸门 (双重: 这里 + 页面勾选) ──
    _CTL["motion"] = bool(args.ctl_motion)
    _CTL_AUTH["window"] = max(30.0, float(args.ctl_auth_window))
    print("   🕹 手动控制: %s" % ("服务侧允许真动; 🔐 页面还需显式授权(默认未授权, 授权 %.0f 分钟自动失效)"
                                 % (_CTL_AUTH["window"] / 60.0)
                                 if args.ctl_motion else
                                 "仅演练(dry-run) —— 要真动加 --ctl-motion 重启本服务"), flush=True)

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.local_dev = args.local_dev
    srv.is_station = False
    Handler.station_port = int(args.station_port or 0) if int(args.station_port or 0) != args.port else 0
    print(f"   ✅ 看板: http://0.0.0.0:{args.port}/   (手机/PC 同网可开)", flush=True)
    if Handler.station_port:
        try:
            st2 = ThreadingHTTPServer((args.host, Handler.station_port), Handler)
            st2.local_dev = args.local_dev
            st2.is_station = True
            threading.Thread(target=st2.serve_forever, daemon=True, name="station-port").start()
            print(f"   ✅ 工位总览: http://0.0.0.0:{Handler.station_port}/station  "
                  f"(6 路同屏 + 手动控制; 独立端口 = 独立 6 条连接名额)", flush=True)
            print(f"      (主端口 /station 会 302 跳到这里)", flush=True)
        except OSError as e:
            Handler.station_port = 0
            print(f"   ⚠️ 工位总览专用端口 {args.station_port} 起不来({e}) —— 退回主端口出页", flush=True)
            print(f"   ✅ 工位总览: http://0.0.0.0:{args.port}/station", flush=True)
    else:
        print(f"   ✅ 工位总览: http://0.0.0.0:{args.port}/station  (6 路同屏 + 手动控制)", flush=True)
    if args.overlay:
        print(f"   ✅ 叠加: http://0.0.0.0:{args.port}/overlay", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        _STOP.set()


if __name__ == "__main__":
    main()

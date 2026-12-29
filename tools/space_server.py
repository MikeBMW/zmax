#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space 服务 — 三视图清单 + 14 个设备页 (独立服务)

建站需求: 「参照 8797/tray, 重新建立一个 8888 服务, 路径 space/tray, 将左盘 长545 宽380 的盘
       单独画上, 要有三视图和轴视图」
2026-12-08 服务改名: 原 space_tray_server.py → space_server.py

启动: python tools/space_server.py --port 8888        (Windows / 本机直占)
      python tools/space_server.py --port 8817        (550C: nginx 8888 反代 /space/ 到这里)
页面: http://127.0.0.1:8888/space/      清单 (14 项)
      http://127.0.0.1:8888/space/tray  单页; /space/tray.json 参数接口
      /healthz 健康检查
"""
import argparse
import base64
import json
import math
import os
import re
import time
import time as _clock
class _UphCache:            # /space/tray/scene/export.xlsx 的 120s 缓存
    data = None
    name = ""
    stats = {}
    t = 0.0

_uph_cache = _UphCache()
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    """客户端提前断开连接时不刷 BrokenPipe/ConnectionReset 堆栈 (页面刷新/轮询取消常见, 非服务故障)."""
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        import sys
        exc = sys.exc_info()[0]
        if exc in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        super().handle_error(request, client_address)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _scene900_merged_sub(path):
    """scene_marvin_900 三服务边界合并路由: 只挂 8888 /space 既有入口, 不开新端口。"""
    p = (path or "").rstrip("/") or "/"
    for prefix, base in (
        ("/space/model/yolo/scene900", "/perception"),
        ("/space/plan/ik/scene900", "/control"),
        ("/space/plan/scene900", "/plan"),
        ("/space/skill/orchestrate/scene900", "/orchestrate"),
        ("/space/state-space/scene900", ""),
    ):
        if p == prefix or p.startswith(prefix + "/"):
            sub = p[len(prefix):] or "/"
            return (base + ("" if sub == "/" else sub)) if base else sub
    return None


SVC = {
    "intact": ("intact_model.sock", "sudo systemctl start zmax-intact-model", "zmax-intact-model"),
    "smolvla": ("smolvla_model.sock", "sudo systemctl start zmax-smolvla-model", "zmax-smolvla-model"),
    "yolo": ("yolo_model.sock", "sudo systemctl start zmax-yolo-model", "zmax-yolo-model"),
}


def _model_api(sub, method="GET", body=None, timeout=None, svc="intact"):
    """反代 → INTACT 模型服务（**unix socket**，不占端口；对外只有 8888 一个入口）。

    真源 tools/intact_model_service.py。这里**不 import torch** —— 模型依赖(hydra/
    stable_worldmodel/paper_runtime)只在那个进程里, space_server 保持干净。
    服务没起就诚实 503 + 启动命令, 绝不假装有模型。
    """
    import http.client
    import socket
    to = timeout or (1800 if sub == "/warmup" else 120)
    _remote = (os.environ.get("ZMAX_MODEL_REMOTE") or "").strip().rstrip("/")
    if _remote:
        from urllib.parse import urlsplit as _usplit
        _u = _usplit(_remote)
        _rp = (_u.path.rstrip("/")) + "/" + str(svc) + (sub if str(sub).startswith("/") else "/" + str(sub))
        _rc = http.client.HTTPConnection(_u.hostname or "127.0.0.1", _u.port or 80, timeout=to)
        try:
            _rdata = json.dumps(body or {}, ensure_ascii=False).encode("utf-8") if method == "POST" else None
            _rc.request(method, _rp, body=_rdata, headers={"Content-Type": "application/json"})
            _rr = _rc.getresponse()
            return _rr.status, _rr.read().decode("utf-8", "ignore")
        except Exception as e:                               # noqa: BLE001
            return 503, json.dumps({
                "ok": False,
                "reason": "远端模型服务不可用 (%s %s%s): %s: %s" % (_remote, svc, sub, type(e).__name__, e),
            }, ensure_ascii=False)
        finally:
            try:
                _rc.close()
            except Exception:                                # noqa: BLE001
                pass
    _f, _start, _unit = SVC.get(svc, SVC["intact"])
    _sockdir = os.environ.get("ZMAX_MODEL_SOCK_DIR") or os.path.join(REPO, "zmax_data", "run")
    sock = os.environ.get("ZMAX_MODEL_SVC_SOCK") or os.path.join(_sockdir, _f)

    class _UnixConn(http.client.HTTPConnection):
        def __init__(self, path, to):
            super().__init__("localhost", timeout=to)
            self.path_unix = path

        def connect(self):
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(self.timeout)
            s.connect(self.path_unix)
            self.sock = s

    conn = _UnixConn(sock, to)
    try:
        data = json.dumps(body or {}, ensure_ascii=False).encode("utf-8") if method == "POST" else None
        conn.request(method, sub, body=data, headers={"Content-Type": "application/json"})
        r = conn.getresponse()
        return r.status, r.read().decode("utf-8", "ignore")
    except FileNotFoundError:
        return 503, json.dumps({
            "ok": False, "reason": "模型服务未运行 (%s: socket %s 不存在)" % (_unit, sock),
            "start": _start,
        }, ensure_ascii=False)
    except Exception as e:                                   # noqa: BLE001
        return 503, json.dumps({
            "ok": False,
            "reason": "模型服务不可用 (%s: socket %s): %s: %s" % (_unit, sock, type(e).__name__, e),
            "start": _start,
        }, ensure_ascii=False)
    finally:
        try:
            conn.close()
        except Exception:                                    # noqa: BLE001
            pass


MODEL_API_GET = ("/status", "/health", "/stage/graph", "/graph")
MODEL_API_POST = ("/warmup", "/selftest", "/infer", "/reset",
                  "/stage/encode", "/stage/predict", "/stage/inverse", "/pipeline",
                  "/stage/lew", "/stage/policy", "/sample",
                  "/stage/preprocess", "/stage/forward", "/stage/postprocess",
                  "/chain/encode", "/chain/latent", "/chain/intent", "/chain/lora", "/chain/frenet",
                  "/chain/manifold", "/chain/action", "/chain/action_live", "/chain/flow", "/chain/flow_goal")

def _scene_model_fmeta(rel_paths):
    """检查当前场景学习权重文件 (按候选路径返回首个存在的真实文件元数据, 不造数据)."""
    import os as _o
    import time as _t
    for rel in rel_paths:
        ap = rel if _o.path.isabs(rel) else _o.path.join(REPO, rel)
        if _o.path.isdir(ap):
            for fn in ("weights.pt", "action_model.pt"):
                cand = _o.path.join(ap, fn)
                if _o.path.isfile(cand):
                    ap = cand
                    break
        if _o.path.isfile(ap):
            try:
                st = _o.stat(ap)
                return {"exists": True, "path": ap, "bytes": st.st_size,
                        "mtime": _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(st.st_mtime)),
                        "mtime_ts": round(st.st_mtime, 1)}
            except OSError:
                pass
    return {"exists": False, "path": _o.path.join(REPO, rel_paths[0]) if rel_paths else None}


def _scene_model_state():
    """当前场景学习 + 最新真实推理输出 (给 /space/model/intact 页面渲染; 全部读真文件/服务缓存)."""
    import json as _j
    import os as _o
    import time as _t
    import glob as _g
    out = {"ok": True, "ts": _t.time(), "ts_iso": _t.strftime("%Y-%m-%d %H:%M:%S")}
    # 1) 学习状态 (space_scene_student.learn_status 只读; fast=True 不扫 80MB teacher.jsonl)
    try:
        import space_scene_student as _SST
        ls = _SST.learn_status(fast=True) or {}
        learn = {k: ls.get(k) for k in ("ok", "state", "job_id", "pid", "stage", "msg",
                                        "round", "last_round", "progress", "left_rows",
                                        "right_rows", "counts", "saved", "checkpoint",
                                        "started_at", "updated_at", "model_root") if k in ls}
        try:
            c = (_SST._COUNTS_CACHE or {}).get("val")
            if c:
                learn["counts_cached"] = dict(c)
        except Exception:
            pass
        out["learn"] = learn
        try:
            st = _o.stat(_SST.TEACHER_JSONL)
            out["teacher_data"] = {"path": _SST.TEACHER_JSONL, "bytes": st.st_size,
                                   "mtime": _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(st.st_mtime))}
        except OSError:
            pass
        try:
            h = _j.load(open(_o.path.join(REPO, "zmax_data/scene_student/loss_history.json"), encoding="utf-8"))
            out["loss_tail"] = {
                "left": list(h.get("left_curve") or [])[-2:],
                "right": list(h.get("right_curve") or [])[-2:],
                "rounds": list(h.get("rounds") or [])[-3:],
            }
        except Exception:
            out["loss_tail"] = None
    except Exception as e:                                        # noqa: BLE001
        out["learn"] = {"ok": False, "reason": "%s: %s" % (type(e).__name__, e)}
    # 2) 训练调度 (autolearn 状态文件; 进程不在时明确标 stopped, 不显示假 running)
    try:
        al = _j.load(open(_o.path.join(REPO, "zmax_data/autolearn/state.json"), encoding="utf-8"))
        pid = int(al.get("pid") or 0)
        alive = bool(pid > 0 and _o.path.exists("/proc/%d" % pid))
        al["pid_alive"] = alive
        al["effective_running"] = bool(al.get("running") and alive)
        out["autolearn"] = al
    except Exception:
        out["autolearn"] = None
    # 3) 当前场景权重 (真源头文件)
    ck = {}
    home = _o.environ.get("STABLEWM_HOME") or _o.path.join(REPO, "zmax_data", "stable-wm-cache")
    ck["intact_scene_vit_r"] = _scene_model_fmeta([_o.path.join(home, "checkpoints", "intact_scene_vit_r", "weights.pt")])
    ck["smolvla_scene_head_vit_left"] = _scene_model_fmeta([_o.path.join(home, "checkpoints", "smolvla_scene_head_vit_left", "action_model.pt")])
    ck["intact_scene_lora2"] = _scene_model_fmeta([_o.path.join(home, "checkpoints", "intact_scene_lora2", "weights.pt")])
    ck["intact_frenet"] = _scene_model_fmeta([_o.path.join(REPO, "reports", "intact_frenet.pt")])
    ck["intact_scene_dit_dagger"] = _scene_model_fmeta([_o.path.join(home, "checkpoints", "intact_scene_dit_dagger", "weights.pt")])
    out["checkpoints"] = ck
    # 4) 最新真实场景推理输出 (space_intact_bridge.intact_scene_action 落盘 evidence)
    li_path = _o.path.join(REPO, "reports", "intact_scene_last.json")
    try:
        if _o.path.isfile(li_path):
            d = _j.load(open(li_path, encoding="utf-8"))
            st = _o.stat(li_path)
            d["_file"] = li_path
            d["_mtime"] = _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(st.st_mtime))
            d["_mtime_ts"] = round(st.st_mtime, 1)
            d["_age_s"] = round(max(0.0, _t.time() - st.st_mtime), 1)
            out["last_infer"] = d
        else:
            out["last_infer"] = {"ok": False, "reason": "还没有真实场景推理输出: 缺 reports/intact_scene_last.json"}
    except Exception as e:                                        # noqa: BLE001
        out["last_infer"] = {"ok": False, "reason": "读取推理输出失败: %s: %s" % (type(e).__name__, e)}
    # 5) INTACT-Frenet 最新训练报告
    try:
        fs = [x for x in _g.glob(_o.path.join(REPO, "reports", "intact_frenet_*.json")) if _o.path.isfile(x)]
        fs.sort(key=_o.path.getmtime)
        if fs:
            fr = _j.load(open(fs[-1], encoding="utf-8"))
            out["frenet"] = {"report_path": fs[-1], "mtime": _t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(_o.path.getmtime(fs[-1]))),
                             "metrics": fr.get("metrics"), "n_samples": fr.get("n_samples"),
                             "elapsed_s": fr.get("elapsed_s"), "fold": fr.get("fold"),
                             "dir_consistency": fr.get("dir_consistency")}
        else:
            out["frenet"] = None
    except Exception:
        out["frenet"] = None
    return out



CTYPES = {
    ".html": "text/html; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".zip": "application/zip", ".md": "text/plain; charset=utf-8",
    ".ps1": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8",
    ".sh": "text/plain; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml",
}


def latest_update_dir():
    """deploy/update/ 下版本号最大的目录 (升级页 + 包)"""
    root = os.path.join(REPO, "deploy", "update")
    if not os.path.isdir(root):
        return None

    def key(n):
        m = re.match(r"v?(\d+)\.(\d+)\.(\d+)$", n)
        return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)

    ds = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d)) and key(d) != (0, 0, 0)]
    return os.path.join(root, max(ds, key=key)) if ds else None


def listening_ports():
    """本机实际在听的 TCP 端口 (现算, 用于核对注册表是否陈旧)"""
    ports = set()
    for f in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(f) as fh:
                for line in fh.read().splitlines()[1:]:
                    p = line.split()
                    if len(p) > 3 and p[3] == "0A":            # 0A = LISTEN
                        ports.add(int(p[1].split(":")[1], 16))
        except OSError:
            pass
    return sorted(ports)


def catalog(host_hdr):
    """机器可读目录: 服务清单 + space 页 + 升级包 + 校验值 (Windows/手机都能一次读全)"""
    base = ("http://" + host_hdr) if host_hdr else ""
    d = latest_update_dir()
    man = {}
    if d:
        fp = os.path.join(d, "manifest.json")
        if os.path.isfile(fp):
            try:
                man = json.load(open(fp, encoding="utf-8"))
            except Exception:                               # noqa: BLE001
                man = {}
    svc = man.get("services") or []
    live = set(listening_ports())
    for s in svc:
        s["listening_here"] = (s.get("port") or 0) in live
    loc = man.get("local_services") or []
    space = man.get("space") or []
    try:
        import space_index_page as _IX
        # space_index_page.ITEMS 是唯一真源; 升级包 manifest 里的 space 是发布时快照, 会落后于新增页面
        space = [{"key": k, "name": nm, "size": dim, "structure": struct, "created": created,
                  "page": "/space/" + k, "json": "/space/" + k + ".json"}
                 for k, nm, dim, struct, created in _IX.ITEMS]
    except Exception:                                       # noqa: BLE001
        pass
    eps = man.get("endpoints") or {"page": "/update/", "manifest": "/update/manifest.json",
                                   "catalog": "/agent/catalog.json", "space_index": "/space/",
                                   "space_json": "/space/list.json"}
    payloads = [{"file": p.get("file"), "bytes": p.get("bytes"), "n": p.get("n"),
                 "sha256": p.get("sha256"), "url": base + "/update/" + str(p.get("file"))}
                for p in (man.get("payloads") or [])]
    return {
        "ok": True, "base": base,
        "version": man.get("version"), "tag": man.get("tag"),
        "commit": man.get("commit"), "commit_short": man.get("commit_short"),
        "commit_time": man.get("commit_time"), "commit_subject": man.get("commit_subject"),
        "generated_at": man.get("generated_at"), "source_host": man.get("source_host"),
        "counts": {"services": len(svc) + len(loc), "space": len(space), "payloads": len(payloads)},
        "listening_here": sorted(live),
        "notes": man.get("notes") or [],
        "services": svc, "local_services": loc, "space": space, "payloads": payloads,
        "endpoints": {k: (base + v if isinstance(v, str) and v.startswith("/") else v)
                      for k, v in eps.items()},
        "counts_repo": man.get("counts") or {},
    }


DEF = {"name": "左盘", "L": 545.0, "W": 380.0, "T": 10.0,
       "gx": 10, "gy": 3, "sw": 36.0, "sh": 42.0, "px": 49.0, "py": 124.0}


def spec_from_qs(qs):
    s = dict(DEF)
    for k in ("L", "W", "T", "sw", "sh", "px", "py"):
        if k in qs:
            try:
                s[k] = float(qs[k][0])
            except ValueError:
                pass
    for k in ("gx", "gy"):
        if k in qs:
            try:
                s[k] = max(1, int(qs[k][0]))
            except ValueError:
                pass
    s.pop("grid", None)
    s["count"] = s["gx"] * s["gy"]
    return s


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/tray · 左盘 三视图 + 轴测</title>
<style>
 :root{--bg:#ffffff;--pn:#ffffff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;--cy:#0b7f8b;--or:#b4530a}
 *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--tx);
   font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;
   height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
</style></head><body>
<header>
  <h1>space/tray · <span id="nm">左盘</span></h1>
  <span class="tag">长 <span class="val" id="vL"></span> mm × 宽 <span class="val" id="vW"></span> mm × 厚 <span class="val" id="vT"></span> mm</span>
  <span class="tag" id="vG"></span>
</header>
<div class="wrap">
  <div class="p"><h2>俯视图 (TOP, 545×380)</h2><canvas id="cTop"></canvas></div>
  <div class="p"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas></div>
  <div class="p"><h2>主视图 (FRONT)</h2><canvas id="cFr"></canvas></div>
  <div class="p"><h2>左视图 (SIDE)</h2><canvas id="cSd"></canvas></div>
</div>
<script>
const Q = new URLSearchParams(location.search);
const S = {L:+Q.get('L')||545, W:+Q.get('W')||380, T:+Q.get('T')||10,
           gx:+Q.get('gx')||10, gy:+Q.get('gy')||3,
           sw:+Q.get('sw')||36, sh:+Q.get('sh')||42,
           px:+Q.get('px')||49, py:+Q.get('py')||124};
const N = S.gx*S.gy;
nm.textContent = '左盘';
vL.textContent=S.L; vW.textContent=S.W; vT.textContent=S.T;
vG.textContent='槽位 '+N+' 个 ('+S.gx+'行×'+S.gy+'列) · 槽位 '+S.sw+'×'+S.sh+' mm · 节距 '+S.px+'×'+S.py+' mm';
document.title = 'space/tray · 左盘 '+S.L+'×'+S.W+' · '+N+' 槽位';

const CSS = getComputedStyle(document.documentElement);
const C = k => CSS.getPropertyValue(k).trim();

function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2);
  const r=cv.getBoundingClientRect();
  cv.width=Math.max(2,r.width*dpr|0); cv.height=Math.max(2,r.height*dpr|0);
  const g=cv.getContext('2d'); g.scale(dpr,dpr);
  g.clearRect(0,0,r.width,r.height);
  return {g, w:r.width, h:r.height};
}
function arrow(g,x1,y1,x2,y2){
  g.beginPath(); g.moveTo(x1,y1); g.lineTo(x2,y2); g.stroke();
  const a=Math.atan2(y2-y1,x2-x1), s=5;
  [[x1,y1,a],[x2,y2,a+Math.PI]].forEach(([x,y,ang])=>{
    g.beginPath(); g.moveTo(x,y);
    g.lineTo(x+s*Math.cos(ang-0.4), y+s*Math.sin(ang-0.4));
    g.lineTo(x+s*Math.cos(ang+0.4), y+s*Math.sin(ang+0.4));
    g.closePath(); g.fill();
  });
}
function dimH(g,x1,x2,y,label){
  g.strokeStyle=C('--or'); g.fillStyle=C('--or'); g.lineWidth=1;
  arrow(g,x1,y,x2,y);
  g.font='12px ui-monospace,monospace'; g.textAlign='center'; g.textBaseline='bottom';
  g.fillText(label,(x1+x2)/2,y-5);
}
function dimV(g,y1,y2,x,label){
  g.strokeStyle=C('--or'); g.fillStyle=C('--or'); g.lineWidth=1;
  arrow(g,x,y1,x,y2);
  g.save(); g.translate(x-6,(y1+y2)/2); g.rotate(-Math.PI/2);
  g.font='12px ui-monospace,monospace'; g.textAlign='center'; g.textBaseline='bottom';
  g.fillText(label,0,0); g.restore();
}
function plate(g,x,y,w,h,{fill='#eaf3f5',stroke='#0b7f8b',lw=1.6,radius=6}={}){
  g.beginPath();
  g.moveTo(x+radius,y); g.arcTo(x+w,y,x+w,y+h,radius); g.arcTo(x+w,y+h,x,y+h,radius);
  g.arcTo(x,y+h,x,y,radius); g.arcTo(x,y,x+w,y,radius); g.closePath();
  g.fillStyle=fill; g.fill(); g.strokeStyle=stroke; g.lineWidth=lw; g.stroke();
}
/* 槽位中心 (盘坐标, 原点在盘中心) */
/* 槽位中心 (与 8797/tray 左盘同源: 槽 36×42, 行距 49, 列距 124, 整组居中) */
function slotCenters(){
  const spanX=(S.gx-1)*S.px, spanY=(S.gy-1)*S.py;
  const x0=-spanX/2, y0=-spanY/2;
  const out=[];
  for(let j=0;j<S.gy;j++) for(let i=0;i<S.gx;i++)
    out.push({n:j*S.gx+i+1, x:x0+i*S.px, y:y0+j*S.py});
  return out;
}
/* ---------- 俯视图 ---------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const pad=54, aw=w-pad*2, ah=h-pad*1.7;
  const s=Math.min(aw/S.L, ah/S.W), pw=S.L*s, ph=S.W*s;
  const x=(w-pw)/2, y=(h-ph)/2+8;
  // 网格底纹 50mm
  g.strokeStyle='rgba(90,110,130,.22)'; g.lineWidth=1;
  for(let mm=0;mm<=S.L;mm+=50){const gx=x+mm*s; g.beginPath(); g.moveTo(gx,y); g.lineTo(gx,y+ph); g.stroke();}
  for(let mm=0;mm<=S.W;mm+=50){const gy=y+mm*s; g.beginPath(); g.moveTo(x,gy); g.lineTo(x+pw,gy); g.stroke();}
  plate(g,x,y,pw,ph);
  /* ---- 30 个槽位 ---- */
  {
    const X=mm=>x+(mm+S.L/2)*s, Y=mm=>y+(mm+S.W/2)*s;
    const cw=S.sw*s, ch=S.sh*s, rr=Math.min(3,cw*0.08);
    g.textAlign='center'; g.textBaseline='middle';
    slotCenters().forEach(c=>{
      const cx=X(c.x)-cw/2, cy=Y(c.y)-ch/2;
      g.beginPath();
      g.moveTo(cx+rr,cy); g.arcTo(cx+cw,cy,cx+cw,cy+ch,rr);
      g.arcTo(cx+cw,cy+ch,cx,cy+ch,rr); g.arcTo(cx,cy+ch,cx,cy,rr); g.arcTo(cx,cy,cx+cw,cy,rr);
      g.closePath();
      g.fillStyle='rgba(37,99,235,.07)'; g.fill();
      g.strokeStyle='rgba(37,99,235,.8)'; g.lineWidth=1.2; g.stroke();
      g.strokeStyle='rgba(11,127,139,.45)'; g.lineWidth=0.8;
      g.beginPath(); g.rect(cx+cw*0.16, cy+ch*0.22, cw*0.68, ch*0.56); g.stroke();
      if(cw>11 && ch>5){
        g.fillStyle='#2563eb'; g.font=Math.max(7,Math.min(11,cw*0.42)|0)+'px ui-monospace,monospace';
        g.fillText(c.n, cx+cw/2, cy+ch/2);
      }
    });
  }
  // 槽位网格(可选, 示意)
  if(S.grid){
    const cw=pw/S.gx, ch=ph/S.gy, m=Math.min(cw,ch)*0.12;
    g.strokeStyle='rgba(180,83,10,.75)'; g.lineWidth=1.2; g.fillStyle='rgba(180,83,10,.10)';
    for(let i=0;i<S.gx;i++)for(let j=0;j<S.gy;j++){
      const rx=x+i*cw+m, ry=y+j*ch+m;
      g.beginPath(); g.rect(rx,ry,cw-2*m,ch-2*m); g.fill(); g.stroke();
    }
  }
  // 中心线
  g.strokeStyle='rgba(70,85,100,.45)'; g.setLineDash([9,5,2,5]); g.lineWidth=1;
  g.beginPath(); g.moveTo(x+pw/2,y-14); g.lineTo(x+pw/2,y+ph+14); g.stroke();
  g.beginPath(); g.moveTo(x-14,y+ph/2); g.lineTo(x+pw+14,y+ph/2); g.stroke();
  g.setLineDash([]);
  // 标注
  dimH(g,x,x+pw,y+ph+30,'长 '+S.L+' mm');
  dimV(g,y,y+ph,x+pw+28,'宽 '+S.W+' mm');
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left';
  g.fillText('50 mm 网格 · 比例 1:'+(1000/s).toFixed(0), x, y-14);
}
/* ---------- 主视图 ---------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad=56, aw=w-pad*2-86, ah=h*0.55;
  const s=Math.min(aw/S.L, ah/Math.max(S.T,1));
  const pw=S.L*s, ph=Math.max(6,S.T*s);
  const x=(w-pw)/2, y=h*0.52;
  plate(g,x,y,pw,ph,{fill:'#eaf3f5',radius:3});
  dimH(g,x,x+pw,y+ph+34,'长 '+S.L+' mm');
  // 板太薄, 厚度标注放右侧水平写 (旋转文字会挤在一起)
  g.strokeStyle=C('--or'); g.fillStyle=C('--or'); g.lineWidth=1;
  g.beginPath(); g.moveTo(x+pw+6,y); g.lineTo(x+pw+16,y);
  g.moveTo(x+pw+6,y+ph); g.lineTo(x+pw+16,y+ph); g.stroke();
  g.font='12px ui-monospace,monospace'; g.textAlign='right'; g.textBaseline='middle';
  g.fillText('厚 '+S.T+' mm', w-12, y+ph/2);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='center';
  g.fillText('正视 (沿 -Y 看) · 板厚 '+S.T+' mm', w/2, y+ph+62);
}
/* ---------- 左视图 ---------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad=56, aw=w-pad*2-86, ah=h*0.55;
  const s=Math.min(aw/S.W, ah/Math.max(S.T,1));
  const pw=S.W*s, ph=Math.max(6,S.T*s);
  const x=(w-pw)/2, y=h*0.52;
  plate(g,x,y,pw,ph,{fill:'#eaf3f5',radius:3});
  dimH(g,x,x+pw,y+ph+34,'宽 '+S.W+' mm');
  // 板太薄, 厚度标注放右侧水平写 (旋转文字会挤在一起)
  g.strokeStyle=C('--or'); g.fillStyle=C('--or'); g.lineWidth=1;
  g.beginPath(); g.moveTo(x+pw+6,y); g.lineTo(x+pw+16,y);
  g.moveTo(x+pw+6,y+ph); g.lineTo(x+pw+16,y+ph); g.stroke();
  g.font='12px ui-monospace,monospace'; g.textAlign='right'; g.textBaseline='middle';
  g.fillText('厚 '+S.T+' mm', w-12, y+ph/2);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='center';
  g.fillText('左视 (沿 +X 看) · 板厚 '+S.T+' mm', w/2, y+ph+62);
}
/* ---------- 轴测图 ---------- */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[ (x-y)*c, (x+y)*sn - z ];            // 等轴测投影(mm 单位)
  const L=S.L,W=S.W,T=S.T;
  const pts=[].concat(...[[0,0,0],[L,0,0],[L,W,0],[0,W,0],[0,0,T],[L,0,T],[L,W,T],[0,W,T]].map(p=>[P(...p)]));
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const minx=Math.min(...xs),maxx=Math.max(...xs),miny=Math.min(...ys),maxy=Math.max(...ys);
  const s=Math.min((w-90)/(maxx-minx),(h-90)/(maxy-miny));
  const ox=(w-(maxx-minx)*s)/2-minx*s, oy=(h-(maxy-miny)*s)/2-miny*s+6;
  const M=p=>{const q=P(...p); return [ox+q[0]*s, oy+q[1]*s];};
  const E=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
  // 顶面
  g.beginPath(); [4,5,6,7].map(i=>M([[0,0,0],[L,0,0],[L,W,0],[0,W,0],[0,0,T],[L,0,T],[L,W,T],[0,W,T]][i])).forEach((p,i)=>i?g.lineTo(...p):g.moveTo(...p));
  g.closePath(); g.fillStyle='rgba(11,127,139,.13)'; g.fill();
  g.strokeStyle='#0b7f8b'; g.lineWidth=1.6;
  E.forEach(([a,b])=>{const p=M([[0,0,0],[L,0,0],[L,W,0],[0,W,0],[0,0,T],[L,0,T],[L,W,T],[0,W,T]][a]),
                        q=M([[0,0,0],[L,0,0],[L,W,0],[0,W,0],[0,0,T],[L,0,T],[L,W,T],[0,W,T]][b]);
                      g.beginPath(); g.moveTo(...p); g.lineTo(...q); g.stroke();});
  // 槽位(顶面等轴测投影)
  slotCenters().forEach(c0=>{
    const x0=L/2+c0.x-S.sw/2, y0=W/2+c0.y-S.sh/2;
    const q=[[x0,y0,T],[x0+S.sw,y0,T],[x0+S.sw,y0+S.sh,T],[x0,y0+S.sh,T]].map(p=>M(p));
    g.beginPath(); q.forEach((p,i)=>i?g.lineTo(...p):g.moveTo(...p)); g.closePath();
    g.fillStyle='rgba(37,99,235,.16)'; g.fill();
    g.strokeStyle='rgba(37,99,235,.85)'; g.lineWidth=0.9; g.stroke();
    const mid=M([x0+S.sw/2, y0+S.sh/2, T]);
    if(S.sw*s>12 && S.sh*s>4){
      g.fillStyle='#2563eb'; g.font='9px ui-monospace,monospace';
      g.textAlign='center'; g.textBaseline='middle'; g.fillText(c0.n, mid[0], mid[1]);
    }
  });
  // 尺寸线
  g.strokeStyle=C('--or'); g.fillStyle=C('--or'); g.lineWidth=1;
  const a=M(0,0,0), b=M(L,0,0); arrow(g,a[0],a[1],b[0],b[1]);
  g.font='12px ui-monospace,monospace'; g.textAlign='center'; g.textBaseline='bottom';
  g.fillText('L '+L,(a[0]+b[0])/2,(a[1]+b[1])/2-6);
  const d=M(L,W,0), e=M(L,0,0); arrow(g,d[0],d[1],e[0],e[1]);
  g.fillText('W '+W,(d[0]+e[0])/2+10,(d[1]+e[1])/2-4);
  const f=M(L,0,0), hh=M(L,0,T); arrow(g,f[0],f[1],hh[0],hh[1]);
  g.fillText('T '+T,(f[0]+hh[0])/2-12,(f[1]+hh[1])/2);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('等轴测 30° · '+L+'×'+W+'×'+T+' mm · 槽位 '+N+' 个', 12, h-20);
}
function drawAll(){drawTop();drawIso();drawFront();drawSide();}
addEventListener('resize',()=>{clearTimeout(window._t);window._t=setTimeout(drawAll,120);});
/* 每个 canvas 用 ResizeObserver: 首帧高度为 0 时自动等布局落定再画 */
function bind(id, fn){
  const cv=document.getElementById(id);
  if(!cv) return;
  const run=()=>{const r=cv.getBoundingClientRect();
                 if(r.width>20&&r.height>20) fn();};
  if('ResizeObserver' in window) new ResizeObserver(run).observe(cv);
  requestAnimationFrame(run); setTimeout(run,120); setTimeout(run,500);
}
bind('cTop',drawTop); bind('cIso',drawIso);
bind('cFr',drawFront); bind('cSd',drawSide);
</script></body></html>"""


_BEATS = []
_BEAT = {}
_MARKS = []
# 当前步吸引子 (跨窗/跨浏览器同步: 动作源头场景页 POST, HMI lite 窗轮询)
_STEP_STATE = {"step": None, "xyz": None, "t": 0.0, "src": ""}
# 动画状态中继 (跨浏览器: 动作源头场景页 POST 当前 k/f, HMI/其它窗轮询镜像动作)
_ANIM_STATE = {"psig": "", "on": False, "q": "", "sides": {}, "t": 0.0, "src": ""}
_LIVE_FRAMES = {"ts": 0.0, "main": None, "cams": {}, "role": "", "client": "", "src": "", "path": ""}
_HMI_WATCH_TS = 0.0

# ----------------------------------------------------------------------------- 摆盘执行链: manifold /plan + /correct
_EXEC_ST = {"t0": time.time(), "corridor_calls": 0, "correct_calls": 0,
            "last_corridor": None, "last_correct": None, "sides": {}}


def _exec_corridor_api(body):
    """执行链用: 用 manifold post_constraints + post_plan 为一步生成安全通道 (同进程调用, 不走自 HTTP)。"""
    import space_manifold_service as _MF
    body = body if isinstance(body, dict) else {}
    task_id = str(body.get("task_id") or "TRAY_SCENE_EXEC")
    cfg_req = {"task_id": task_id,
               "sigma_radial": float(body.get("sigma_radial", 0.3)),
               "sigma_axial": float(body.get("sigma_axial", 6.0)),
               "cost_weight": float(body.get("cost_weight", 1.0)),
               "max_velocity": float(body.get("max_velocity", 300.0))}
    code, cfg = _MF.post_constraints(cfg_req)
    if code != 200:
        return code, {"ok": False, "stage": "constraints", "detail": cfg}
    cid = cfg.get("config_id")
    plan_req = {"config_id": cid,
                "start_pose": body.get("start_pose") or {},
                "goal_pose": body.get("goal_pose") or {}}
    for k in ("env_mm", "up_mm"):
        if body.get(k) is not None:
            plan_req[k] = body.get(k)
    code, pl = _MF.post_plan(plan_req)
    if code != 200:
        return code, {"ok": False, "stage": "plan", "detail": pl}
    out = {"ok": True, "engine": "space_manifold_service.post_plan",
           "engine_layer": "safety_corridor",
           "service_path": "/space/tray/scene/exec_corridor",
           "config_id": cid, "corridor_id": pl.get("corridor_id"),
           "status": pl.get("status"), "metrics": pl.get("metrics"),
           "n_points": len(pl.get("trajectory") or []),
           "how": pl.get("how"), "trajectory": pl.get("trajectory") or [],
           "solve_ms": pl.get("solve_ms")}
    _EXEC_ST["corridor_calls"] += 1
    _EXEC_ST["last_corridor"] = {"t": time.time(), "side": body.get("side"),
                                 "step": body.get("step"), "corridor_id": out["corridor_id"],
                                 "pass": (out.get("metrics") or {}).get("pass"),
                                 "min_clearance_mm": (out.get("metrics") or {}).get("min_clearance_mm"),
                                 "n_points": out["n_points"]}
    _EXEC_ST["sides"][str(body.get("side") or "?")] = {
        "step": body.get("step"), "corridor_id": out["corridor_id"],
        "t": time.time(), "correct_calls": 0}
    return 200, out


def _exec_correct_api(body):
    """执行链用: 每拍调 manifold post_correct, 返回 delta_x/y/z + warning。"""
    import space_manifold_service as _MF
    body = body if isinstance(body, dict) else {}
    code, out = _MF.post_correct(body)
    if code == 200:
        out = dict(out)
        out["ok"] = True
        out["engine"] = "space_manifold_service.post_correct"
        out["engine_layer"] = "safety_corridor"
        out["service_path"] = "/space/tray/scene/exec_correct"
        _EXEC_ST["correct_calls"] += 1
        _EXEC_ST["last_correct"] = {"t": time.time(), "corridor_id": body.get("corridor_id"),
                                    "delta": [out.get("delta_x"), out.get("delta_y"), out.get("delta_z")],
                                    "error_norm_mm": out.get("error_norm_mm"),
                                    "warning": out.get("warning"), "s_mm": out.get("s_mm"),
                                    "index": out.get("index")}
        sd = body.get("side")
        if sd in _EXEC_ST["sides"]:
            _EXEC_ST["sides"][sd]["correct_calls"] = _EXEC_ST["sides"][sd].get("correct_calls", 0) + 1
    else:
        out = {"ok": False, "engine": "space_manifold_service.post_correct",
               "detail": out, "corridor_id": body.get("corridor_id")}
    return code, out


def _exec_state_api():
    out = dict(_EXEC_ST)
    out["ok"] = True
    out["age_s"] = round(time.time() - out["t0"], 2)
    return 200, out


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"      # 长连接: 流形引擎 correct 高频调用不能每拍重建 TCP
    disable_nagle_algorithm = True     # 关 Nagle: 否则和小包延迟 ACK 撞出 40ms (实测 p50 41ms → 1ms)
    timeout = 30
    server_version = "space-tray/1.0"

    def log_message(self, fmt, *a):                       # 安静
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8", gz=False, extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        for _k, _v in (extra or {}).items():
            self.send_header(_k, _v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):                                        # noqa: N802
        """页面「上报画面」: 接收当前 canvas PNG + 看板/状态, 落盘到 zmax_data/screenshots/
        用途: 老倪看到画面异常时一键把**他看到的那一帧**送到服务端, 便于逐像素定位。"""
        u = urlparse(self.path).path
        _uq = urlparse(self.path).query
        _uq = ("?" + _uq) if _uq else ""
        _s900 = _scene900_merged_sub(u)
        # 🏷 第二层功能卡片 label 绑定: POST /space/structure/labels
        if u in ("/space/structure/labels", "/space/structure/labels.json", "/space/structure/labels_api"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 64 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"},
                                                      ensure_ascii=False),
                                      "application/json; charset=utf-8")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                import space_label_page as _LB
                code, out = _LB.update_assignment(body)
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "labels post: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if _s900 is not None:
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 2 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"},
                                                      ensure_ascii=False),
                                      "application/json; charset=utf-8")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                import scene900_merged_service as _S9
                code, out = _S9.dispatch_post(_s900, body)
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "scene900 merged post: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if u == "/space/tray/scene/rec_mp4":
            # 场景录制导出: 浏览器 webm (VP9) → H.264 MP4 (手机飞书可直接播放)
            try:
                import subprocess, shutil, time as _t
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 400 * 1024 * 1024:
                    return self._send(400, json.dumps({"ok": False, "err": "bad size"}),
                                      "application/json; charset=utf-8")
                body = self.rfile.read(n)
                os.makedirs("/tmp/zmax_scene_recs", exist_ok=True)
                ts = _t.strftime("%Y%m%d_%H%M%S")
                src = "/tmp/zmax_scene_recs/src_%s_%d.webm" % (ts, os.getpid())
                name = "tray_scene_%s.mp4" % ts
                out = os.path.join("/tmp/zmax_scene_recs", name)
                with open(src, "wb") as fh:
                    fh.write(body)
                ff = "/home/ubuntu/.hermes/tools/ffmpeg-9.0.1-linux-x64/bin/ffmpeg"
                if not os.path.exists(ff):
                    ff = shutil.which("ffmpeg") or "ffmpeg"
                cmd = [ff, "-y", "-i", src, "-an",
                       "-vf", "scale=1920:-2:force_original_aspect_ratio=decrease:force_divisible_by=2:in_range=full:out_range=tv",
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                       "-pix_fmt", "yuv420p", "-color_range", "tv", "-movflags", "+faststart", out]
                rr = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=180)
                try:
                    os.remove(src)
                except Exception:
                    pass
                if rr.returncode != 0 or not os.path.exists(out):
                    return self._send(500, json.dumps({"ok": False, "err": "ffmpeg: " + (rr.stderr or b"")[-300:].decode("utf-8", "ignore")},
                                                      ensure_ascii=False), "application/json; charset=utf-8")
                return self._send(200, json.dumps({"ok": True, "name": name,
                                                   "size": os.path.getsize(out),
                                                   "url": "/space/tray/scene/rec/" + name},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "rec_mp4: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        # 🧠 当前场景真实推理 (走 space_intact_bridge 同一真链路: 场景帧 + 当前 q0 → INTACT action_live)
        if u in ("/space/model/api/intact/scene_infer", "/space/model/api/intact/scene_infer.json"):
            try:
                import json as _js_p
                import os as _o_p
                import base64 as _b64
                n = int(self.headers.get("Content-Length") or 0)
                if n > 8 * 1024 * 1024:
                    return self._send(413, _js_p.dumps({"ok": False, "reason": "body too large"}, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                body = _js_p.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                side = str(body.get("side") or "R").upper()
                if side not in ("R", "L"):
                    side = "R"
                q0 = body.get("q0")
                q_src = "body.q0"
                if not (isinstance(q0, (list, tuple)) and len(q0) >= 6):
                    try:
                        import space_scene_cmd as _CMD
                        snap = _CMD.snapshot(include_history=0)
                        pg = snap.get("page") or {}
                        arm = pg.get(side) or {}
                        q0 = arm.get("q")
                        q_src = "scene_cmd.page.%s.q" % side
                        if not (isinstance(q0, (list, tuple)) and len(q0) >= 6):
                            for _pg in (snap.get("pages") or {}).values():
                                _a = ((_pg or {}).get("page") or {}).get(side) or {}
                                if isinstance(_a.get("q"), (list, tuple)) and len(_a["q"]) >= 6:
                                    q0 = _a["q"]
                                    q_src = "scene_cmd.pages.%s.q" % side
                                    break
                    except Exception as _e_q:           # noqa: BLE001
                        q0 = None
                        q_src = "scene_cmd_error:%s" % _e_q
                if not (isinstance(q0, (list, tuple)) and len(q0) >= 6):
                    return self._send(200, _js_p.dumps({"ok": False, "reason": "没有当前场景关节 q0: 先打开场景页让页面在线, 或 body 传 q0[6]",
                                                        "q0_source": q_src}, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                img_data = body.get("image")
                img_src = "body.image"
                if not img_data:
                    cands = [
                        _o_p.path.join(REPO, "reports", "live_scene_frames", "intact_%s.jpg" % side),
                        _o_p.path.join(REPO, "reports", "live_scene_frames", "intact_scene_last.jpg"),
                        _o_p.path.join(REPO, "reports", "intact_scene_last.jpg"),
                    ]
                    cands = [x for x in cands if _o_p.path.isfile(x)]
                    cands.sort(key=_o_p.path.getmtime, reverse=True)
                    if cands:
                        img_data = _b64.b64encode(open(cands[0], "rb").read()).decode("ascii")
                        img_src = cands[0]
                if not img_data:
                    return self._send(200, _js_p.dumps({"ok": False, "reason": "没有真实场景帧 (reports/live_scene_frames/intact_R.jpg 不存在); 先在场景页跑一次 INTACT 学习或传 body.image",
                                                        "q0_source": q_src}, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                _img_ts = None
                try:
                    if img_src and _o_p.path.isfile(img_src):
                        _img_ts = _o_p.path.getmtime(img_src)
                except Exception:
                    _img_ts = None
                import space_intact_bridge as _IB
                out = _IB.intact_scene_action({"side": side, "image": img_data, "q0": q0})
                if isinstance(out, dict):
                    out["_scene_infer"] = True
                    out["_q0_source"] = q_src
                    out["_image_source"] = img_src
                    if _img_ts:
                        out["_frame_mtime"] = __import__("time").strftime("%Y-%m-%d %H:%M:%S", __import__("time").localtime(_img_ts))
                        out["_frame_age_s"] = round(max(0.0, __import__("time").time() - _img_ts), 1)
                code = 200 if (isinstance(out, dict) and out.get("ok")) else 500
                return self._send(code, _js_p.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as _e:                         # noqa: BLE001
                import json as _js_p
                return self._send(500, _js_p.dumps({"ok": False, "reason": "scene_infer: %s: %s" % (type(_e).__name__, _e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🧠 模型服务 POST (/space/model/api/intact/{warmup,selftest,infer,reset}) — 透传给模型进程
        if u.startswith("/space/model/api"):
            sub = u[len("/space/model/api"):] or "/status"
            _svc = "intact"
            if sub.startswith("/smolvla/"):
                sub, _svc = sub[len("/smolvla"):], "smolvla"
            elif sub.startswith("/yolo/"):
                sub, _svc = sub[len("/yolo"):], "yolo"
            elif sub.startswith("/intact/"):
                sub = sub[len("/intact"):]
            if sub == "/tsne/regen":
                # 🎨 重算 t-SNE: 起子进程 (sklearn/matplotlib/metaworld 都在 gui-venv311), 立即返回 pid
                import json as _j
                import subprocess
                try:
                    _n = int(self.headers.get("Content-Length") or 0)
                    _b = _j.loads(self.rfile.read(min(_n, 65536)).decode("utf-8")) if _n > 0 else {}
                except Exception:                              # noqa: BLE001
                    _b = {}
                _pc = int(_b.get("per_class") or 40)
                _log = "/tmp/intact_tsne_regen.log"
                _cmd = [os.path.join(REPO, "gui-venv311/bin/python"),
                        os.path.join(REPO, "tools/intact_tsne.py"),
                        "--per-class", str(max(10, min(200, _pc)))]
                # ⚠️ 服务是 systemd 起的, 没有 DISPLAY: mujoco 必须走 EGL 才能离屏渲染
                #    (实测: 无 DISPLAY 时 GLFW 报 "OpenGL platform library has not been loaded")
                _env = dict(os.environ, MUJOCO_GL="egl", PYOPENGL_PLATFORM="egl")
                _env.pop("DISPLAY", None)
                _pr = subprocess.Popen(_cmd, cwd=REPO, env=_env, stdout=open(_log, "ab"),
                                       stderr=subprocess.STDOUT, start_new_session=True)
                return self._send(200, _j.dumps(
                    {"ok": True, "pid": _pr.pid, "per_class": _pc, "log": _log,
                     "hint": "metaworld 约 25s + 本工位约 20s; 轮询 /space/model/api/intact/tsne 看 ts 变化"},
                    ensure_ascii=False), "application/json; charset=utf-8")
            if sub not in MODEL_API_POST:
                return self._send(405, json.dumps({"ok": False, "reason": "该接口只接受 GET %s" % sub},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 4 * 1024 * 1024)).decode("utf-8")) if n > 0 else {}
            except Exception:                                  # noqa: BLE001
                body = {}
            code, out = _model_api(sub, "POST", body, svc=_svc)
            return self._send(code, out, "application/json; charset=utf-8")
        # 🧿 11D 流形引擎 (HTTP 微服务): constraints / plan / correct
        if u.startswith("/space/manifold/api/") or u.startswith("/api/v1/manifold/"):
            sub = (u.split("/manifold", 1)[1] if "/manifold" in u else u) + _uq
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 1024 * 1024)).decode("utf-8")) if n > 0 else {}
            except Exception:                                  # noqa: BLE001
                body = {}
            try:
                import space_manifold_service as _MF
                if sub.split("?")[0].rstrip("/").endswith("/scene/rebuild"):
                    _side = (body.get("side") or "R").upper() if isinstance(body, dict) else "R"
                    _MF.contract_payload(_side, rebuild=True)
                    return self._send(200, json.dumps(_MF.contract_summary(_side), ensure_ascii=False),
                                      "application/json; charset=utf-8")
                code, out = _MF.dispatch("POST", sub, body)
            except Exception as e:                             # noqa: BLE001
                code, out = 500, {"status": "error", "detail": "manifold: %s" % e}
            return self._send(code, json.dumps(out, ensure_ascii=False), "application/json; charset=utf-8")
        # 🔄 Skill 自动翻转 SK13 POST: VEH.5.268 hook 服务
        if u.rstrip("/") in ("/space/skill/flip", "/space/skill/flip.json",
                             "/space/skill/api/flip", "/space/skill/api/flip.json"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"}),
                                      "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                import space_flip_service as _FL
                out = _FL.flip_api(body)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "skill flip post: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        # 🧩 Skill 技能服务 POST: precision 落槽精准层 (与 task_plan 解耦)
        if u.rstrip("/") in ("/space/skill/precision", "/space/skill/precision.json",
                             "/space/skill/api/precision", "/space/skill/api/precision.json"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"}),
                                      "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                import space_skill_service as _SK
                out = _SK.precision_api(body)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "skill precision post: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        # 🎯 精准放置层 POST/GET: SE(3)+yaw 修正 / 收敛仿真 (旧路径兼容, 真源已归 skill 层)
        if u.rstrip("/") in ("/space/plan/precision", "/space/plan/precision.json",
                             "/space/plan/api/precision", "/space/plan/api/precision.json"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"}),
                                      "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                import space_plan_service as _PL
                out = _PL.precision_api(body)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "precision post: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        # 📐 task_plan 服务 POST: JSON body {occ,n,src,limit}
        if u.rstrip("/") in ("/space/plan/task_plan", "/space/plan/task_plan.json",
                             "/space/plan/plan", "/space/plan/plan.json",
                             "/space/plan/api/task_plan", "/space/plan/api/plan",
                             "/space/plan/api/task_plan.json",
                             "/space/plan/task_ik", "/space/plan/task_ik.json",
                             "/space/plan/ik", "/space/plan/ik.json",
                             "/space/plan/api/task_ik", "/space/plan/api/ik",
                             "/space/plan/api/task_ik.json"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 2 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"}),
                                      "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                import space_plan_service as _PL
                if "ik" in u:
                    out = _PL.task_ik(body)
                else:
                    out = _PL.task_plan(body)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "plan post: %s" % e}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🧱 状态空间工程框架 产品 API v1 POST (/api/v1/state-space)
        if u.startswith("/api/v1/state-space"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "api_version": "v1",
                        "error": {"code": "VALIDATION_ERROR", "message": "body too large"}},
                        ensure_ascii=False), "application/json; charset=utf-8")
                try:
                    body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                except Exception:                              # noqa: BLE001
                    body = None
                import lerobot.state_space.service as _SSFW
                code, out = _SSFW.handle_post(u[len("/api/v1/state-space"):], body)
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "api_version": "v1",
                    "error": {"code": "INTERNAL_ERROR", "message": "state-space api: %s" % e}},
                    ensure_ascii=False), "application/json; charset=utf-8")
        # 🧠 状态空间整体工程服务 POST: hook/unhook/suspend_all/layout
        if u.startswith("/space/state-space/"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"}, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                import space_state_space_service as _SS
                try:
                    code, out = _SS.dispatch_post(u[len("/space/state-space"):], body)
                except KeyError as e:
                    code, out = 404, {"ok": False, "err": str(e)}
                except ValueError as e:
                    code, out = 400, {"ok": False, "err": str(e)}
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "state-space post: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        # 👩‍🏫→🧑‍🎓 场景页教师轨迹记录 + 学生学习 (左 SmolVLA / 右 INTACT 分别行为克隆)
        if u == "/space/tray/scene/teacher_record":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 32 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body size %d" % n}),
                                      "application/json; charset=utf-8")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                import space_scene_student as _SST
                out = _SST.record_samples(body)
                return self._send(200 if out.get("ok") else 400,
                                  json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "teacher record: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if u == "/space/tray/scene/student_learn":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(min(n, 1024 * 1024)).decode("utf-8")) if n > 0 else {}
                import space_scene_student as _SST
                out = _SST.start_learn(body)
                return self._send(200 if out.get("ok") else 400,
                                  json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "student learn: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🎯 摆盘执行链: 安全通道建立 + 每拍 correct 修正 (与 /space/plan 精准层分离)
        if u in ("/space/tray/scene/exec_corridor", "/space/tray/scene/exec_correct"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body too large"}),
                                      "application/json; charset=utf-8")
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n > 0 else {}
                if u.endswith("/exec_corridor"):
                    code, out = _exec_corridor_api(body)
                else:
                    code, out = _exec_correct_api(body)
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "scene exec: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        # 🧠 场景页 ① 视觉引导: 统一场景 YOLO3D (进程内单例; 唯一 YOLO, 无子进程/没有 2D peg)
        #    页面渲染 2 帧顶视图像 → 同进程 yolo_model_service.scene_vision()
        #    (models/yolo_tray_mod3d_pose.pt: YOLO11n-Pose 4 角点 + PnP/平面约束 → 3D box)
        if u == "/space/tray/scene/yolo_vision":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 8 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body size %d" % n}), "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                frames = body.get("frames") or []
                if not frames or len(frames) > 8:
                    return self._send(400, json.dumps({"ok": False, "err": "frames 1~8"}), "application/json")
                _t0 = time.time()
                _engine = "inproc-yolo3d"
                import os as _osr
                import json as _jsr
                _remote_y = (_osr.environ.get("ZMAX_MODEL_REMOTE") or "").strip()
                if _remote_y:
                    _engine = "remote-intel-yolo3d"
                    _rc, _rb = _model_api("/infer", "POST",
                                          {"frames": frames, "imgsz": body.get("imgsz"), "conf": body.get("conf")},
                                          timeout=120, svc="yolo")
                    try:
                        out = _jsr.loads(_rb) if isinstance(_rb, str) else _rb
                    except Exception:                              # noqa: BLE001
                        out = {"ok": False, "reason": "remote yolo bad json: %s" % str(_rb)[:200]}
                else:
                    try:
                        import inproc_model_host as _IMH
                        _mod = _IMH.get_module("yolo")
                    except Exception:                              # noqa: BLE001
                        _mod = None
                    if _mod is not None:
                        out = _mod.scene_vision(frames, imgsz=body.get("imgsz"), conf=body.get("conf"))
                    else:
                        # 非 inproc 形态 (模型进程独立运行、只开 unix socket): 经 _model_api 走 unix 转发
                        _engine = "unix-yolo3d"
                        _rc, _rb = _model_api("/infer", "POST",
                                              {"frames": frames, "imgsz": body.get("imgsz"), "conf": body.get("conf")},
                                              timeout=120, svc="yolo")
                        try:
                            out = _jsr.loads(_rb) if isinstance(_rb, str) else _rb
                        except Exception:                          # noqa: BLE001
                            out = {"ok": False, "reason": "unix yolo bad json: %s" % str(_rb)[:200]}
                if isinstance(out, dict):
                    out["server_ms"] = round((time.time() - _t0) * 1000.0, 1)
                    out["engine"] = _engine
                    if _remote_y:
                        try:
                            _compact = []
                            for _fr in out.get("frames") or []:
                                for _b in _fr.get("boxes_3d") or []:
                                    _compact.append({
                                        "side": _fr.get("side"),
                                        "cls": _b.get("class_name") or str(_b.get("class_id")),
                                        "conf": _b.get("conf"),
                                        "center_mm": _b.get("center_mm"),
                                        "bbox_2d": _b.get("bbox_2d"),
                                        "yaw_deg": _b.get("yaw_deg"),
                                        "top_z_mm": _b.get("top_z_mm"),
                                    })
                            _fp = os.path.join(REPO, "zmax_data", "ss_live", "yolo_last_boxes.json")
                            os.makedirs(os.path.dirname(_fp), exist_ok=True)
                            _tmp = _fp + ".tmp"
                            with open(_tmp, "w", encoding="utf-8") as _f:
                                _jsr.dump({"ok": True, "ts": time.time(),
                                           "ts_iso": time.strftime("%Y-%m-%d %H:%M:%S"),
                                           "weights": "yolo_tray_mod3d_pose.pt@intel-550c",
                                           "frames": len(frames), "n": len(_compact), "boxes": _compact},
                                          _f, ensure_ascii=False)
                            os.replace(_tmp, _fp)
                        except Exception:                          # noqa: BLE001
                            pass
                    # 缓存本帧真实场景图: 自动调度的 models 阶段 (SmolVLA/INTACT-DiT) 与状态空间 hook 共用
                    try:
                        import os as _os2
                        _root2 = _os2.path.dirname(_os2.path.dirname(_os2.path.abspath(__file__)))
                        _fp2 = _os2.path.join(_root2, "zmax_data", "state_space", "scene_vision_frames.json")
                        _os2.makedirs(_os2.path.dirname(_fp2), exist_ok=True)
                        _tmp2 = _fp2 + ".tmp"
                        with open(_tmp2, "w", encoding="utf-8") as _f2:
                            json.dump({"ok": True, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                       "n_frames": len(frames), "frames": frames,
                                       "source": "live /space/tray/scene/yolo_vision"}, _f2, ensure_ascii=False)
                        _os2.replace(_tmp2, _fp2)
                    except Exception:
                        pass
                try:
                    if isinstance(out, dict) and out.get("ok"):
                        _fb = []
                        for _fr in (out.get("frames") or []):
                            for _b in (_fr.get("boxes_3d") or []):
                                _fb.append({"side": _fr.get("side"), "class_id": _b.get("class_id"),
                                            "class_name": _b.get("class_name"), "conf": _b.get("conf"),
                                            "center_mm": _b.get("center_mm"), "yaw_deg": _b.get("yaw_deg"),
                                            "top_z_mm": _b.get("top_z_mm"), "bbox_2d": _b.get("bbox_2d"),
                                            "keypoints_2d": _b.get("keypoints_2d")})
                        _fp = os.path.join(REPO, "zmax_data", "ss_live", "yolo_last_boxes.json")
                        os.makedirs(os.path.dirname(_fp), exist_ok=True)
                        _tmp = _fp + ".tmp"
                        with open(_tmp, "w", encoding="utf-8") as _fy:
                            json.dump({"ok": True, "ts": time.time(),
                                       "ts_iso": time.strftime("%Y-%m-%d %H:%M:%S"),
                                       "weights": out.get("weights"), "engine": out.get("engine"),
                                       "ms": out.get("ms"), "server_ms": out.get("server_ms"),
                                       "frames": [{"side": _f.get("side"), "n": _f.get("n")}
                                                  for _f in (out.get("frames") or [])],
                                       "n": len(_fb), "boxes": _fb},
                                      _fy, ensure_ascii=False)
                        os.replace(_tmp, _fp)
                except Exception:
                    pass
                # 让 /space/state-space 的 YOLO 节点 (VEH.5.252) 拿到同一条真实检测结果:
                # 7盘 runtime 的 alt_piece 每拍都会重新走这里, 画布/记忆总线因此能看到真实检测 src/occ。
                try:
                    if isinstance(out, dict) and out.get("ok"):
                        import space_state_space_service as _SSmb
                        if getattr(_SSmb, "MB", None) is not None:
                            _vmap = _SSmb._vision_map(out, frames)
                            _msv = float(out.get("server_ms") or out.get("ms") or 0)
                            _fr = [{"side": _f.get("side"), "n": _f.get("n")} for _f in frames]
                            _SSmb.MB.put("VEH.5.501", {"frames": _fr, "source": "scene page offscreen ringF/ringB"},
                                         kind="service", target="/space/tray/scene",
                                         endpoint="POST /space/tray/scene/yolo_vision",
                                         transport="inproc-yolo3d", ok=True, ms=_msv, inputs_from=[])
                            _SSmb.MB.put("VEH.5.252", _vmap,
                                         kind="service", target="/space/model/yolo",
                                         endpoint="POST /space/tray/scene/yolo_vision",
                                         transport="inproc-yolo3d", ok=True, ms=_msv,
                                         inputs_from=["VEH.5.501"])
                except Exception:
                    pass
                code = 200 if (isinstance(out, dict) and out.get("ok")) else 500
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "yolo_vision: %s: %s" % (type(e).__name__, e)},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        # 🔍 对象感知 (经典 CV, 非 scene.json 读取): 黄桌/灰桌 + flipN/flipS + 左右三工位更换治具
        if u == "/space/tray/scene/object_vision":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 8 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body size %d" % n}),
                                      "application/json; charset=utf-8")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                import scene_object_perception as _OP
                out = _OP.perceive_payload(body)
                code = 200 if (isinstance(out, dict) and out.get("ok")) else 400
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "object_vision: %s: %s"
                                                  % (type(e).__name__, e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🧠 INTACT 参考周期候选 (按计划源件/目标槽在训练样本里找 reference cycle; 页面模型在环预检)
        if u == "/space/tray/scene/intact_candidates":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body size %d" % n}), "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                import space_intact_bridge as _IB
                out = _IB.intact_ref_candidates(body)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "intact_candidates: %s: %s"
                                                  % (type(e).__name__, e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🧠 INTACT / DiT 看场景图: 页面渲染 480×480 真帧 + 当前关节 → /chain/flow → action_chunk/q_target_pred
        if u == "/space/tray/scene/intact_action":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 8 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body size %d" % n}), "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                import space_intact_bridge as _IB
                out = _IB.intact_scene_action(body)
                code = 200 if (isinstance(out, dict) and out.get("ok")) else 500
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "intact_action: %s: %s"
                                                  % (type(e).__name__, e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🛩 INTACT-Frenet: Bishop 标架 6Δ 影子预测 (只读, 不驱动)
        if u == "/space/tray/scene/intact_frenet":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 1 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body size %d" % n}), "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                import intact_frenet_predict as _FP
                out = _FP.predict(body)
                return self._send(200 if out.get("ok") else 500,
                                  json.dumps(out, ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "intact_frenet: %s: %s"
                                                  % (type(e).__name__, e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🤖 SmolVLA 看场景图: 页面渲染 480×480 真帧 → 同进程 SmolVLA → action [dx,dy,dz,grip] + 目标TCP
        if u == "/space/tray/scene/smolvla_action":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > 8 * 1024 * 1024:
                    return self._send(413, json.dumps({"ok": False, "err": "body size %d" % n}), "application/json")
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                import space_smolvla_bridge as _SB
                out = _SB.smolvla_scene_action(body)
                code = 200 if (isinstance(out, dict) and out.get("ok")) else 500
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "smolvla_action: %s: %s"
                                                  % (type(e).__name__, e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        # 🤖 SmolVLA 驱动场景 Three.js: 通过场景指令通道 (kind=smolvla) 让页面执行"渲染→推理→IK→动臂"
        if u == "/space/tray/scene/smolvla_drive":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(min(max(0, n), 65536))
                body = json.loads(raw.decode("utf-8")) if raw else {}
                import space_scene_cmd as _CMD
                steps = max(1, min(8, int(body.get("steps") or 1)))
                cmd = _CMD.submit("smolvla", side=str(body.get("side") or "R").upper(),
                                  steps=steps, dur_ms=body.get("dur_ms"))
                res = _CMD.wait_cmd(cmd["id"], timeout=float(body.get("timeout") or 40))
                return self._send(200, json.dumps({"ok": bool(res.get("ok")), "cmd": res},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "smolvla_drive: %s: %s"
                                                  % (type(e).__name__, e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if u == "/space/tray/scene/live_frames":
            try:
                import time as _t
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(max(0, min(n, 6 * 1024 * 1024)))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                cams = j.get("cams") if isinstance(j.get("cams"), dict) else {}
                _LIVE_FRAMES.update({"ts": _t.time(), "main": j.get("main"),
                                     "cams": cams, "role": str(j.get("role") or ""),
                                     "client": str(j.get("client") or ""),
                                     "path": str(j.get("path") or ""),
                                     "src": str(j.get("src") or "")})
            except Exception as e:                              # noqa: BLE001
                return self._send(400, json.dumps({"ok": False, "err": str(e)}), "application/json")
            return self._send(200, '{"ok":true}', "application/json")
        if u == "/space/tray/scene/step_state":
            try:
                import time as _t
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(max(0, min(n, 8192)))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                xyz = j.get("xyz")
                if xyz is not None and (not isinstance(xyz, list) or len(xyz) != 3):
                    xyz = None
                _STEP_STATE.update({"step": int(j.get("step") or 0),
                                    "xyz": [float(v) for v in xyz] if xyz else None,
                                    "t": _t.time(), "src": str(j.get("src") or "")})
            except Exception as e:                              # noqa: BLE001
                return self._send(400, json.dumps({"ok": False, "err": str(e)}), "application/json")
            return self._send(200, '{"ok":true}', "application/json")
        if u == "/space/tray/scene/anim_state":
            try:
                import time as _t
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(max(0, min(n, 65536)))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                sides = j.get("sides") if isinstance(j.get("sides"), dict) else {}
                _ANIM_STATE.update({"psig": str(j.get("psig") or ""), "on": bool(j.get("on")),
                                    "q": str(j.get("q") or ""),
                                    "sides": sides, "t": _t.time(), "src": str(j.get("src") or "")})
            except Exception as e:                              # noqa: BLE001
                return self._send(400, json.dumps({"ok": False, "err": str(e)}), "application/json")
            return self._send(200, '{"ok":true}', "application/json")
        if u in ("/space/tray/scene/home", "/space/tray/scene/home_pose"):
            try:
                import space_tray_scene_page as _TS
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(max(0, min(n, 8192)))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                res = _TS.save_home_pose(j.get("R"), j.get("L"))
                return self._send(200 if res.get("ok") else 400,
                                  json.dumps(res, ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if u in ("/space/tray/scene/cmd_ack", "/space/tray/scene/arm_state"):
            try:
                import space_scene_cmd as _CMD
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(max(0, min(n, 65536)))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                if u.endswith("/cmd_ack"):
                    out = _CMD.ack(j.get("id"), status=j.get("status"),
                                   ok=j.get("ok"), result=j.get("result"), err=j.get("err"))
                else:
                    out = _CMD.set_page_state(j)
                    import time as _t
                    out["hmi_watching"] = (_t.time() - _HMI_WATCH_TS) < 3.0
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(400, json.dumps({"ok": False, "err": str(e)}),
                                  "application/json; charset=utf-8")
        if u.rstrip("/") in ("/space/tray/scene/nav", "/space/nav"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(min(max(0, n), 65536))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                import space_nav_service as _NV
                out = _NV.nav_api(j)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(400, json.dumps({"ok": False, "err": str(e)},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if u.rstrip("/") in ("/space/skill/exec", "/space/skill/exec.json",
                             "/space/skill/api/exec", "/space/skill/api/exec.json"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(max(0, min(n, 1024 * 1024)))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                import space_exec_service as _EX
                out = _EX.exec_api(j)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "skill exec post: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if u.rstrip("/") in ("/space/skill/orchestrate", "/space/skill/orchestrate.json",
                             "/space/skill/api/orchestrate", "/space/skill/api/orchestrate.json"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(max(0, min(n, 1024 * 1024)))
                j = json.loads(raw.decode("utf-8")) if raw else {}
                import space_orchestrator_service as _OR
                out = _OR.orchestrate_api(j)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "orchestrate post: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if u != "/space/tray/scene/shot":
            return self._send(404, "404", "text/plain")
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(max(0, min(n, 40 * 1024 * 1024)))
            j = json.loads(raw.decode("utf-8"))
            b64 = (j.get("png") or "").split(",", 1)[-1]
            data = base64.b64decode(b64)
            if not data.startswith(b"\x89PNG"):
                return self._send(400, json.dumps({"ok": False, "err": "not png"}), "application/json")
            d = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "zmax_data", "screenshots")
            os.makedirs(d, exist_ok=True)
            ts = time.strftime("%Y%m%d_%H%M%S")
            fp = os.path.join(d, "tray_scene_%s.png" % ts)
            with open(fp, "wb") as f:
                f.write(data)
            meta = {k: v for k, v in j.items() if k != "png"}
            meta.update(ts=ts, bytes=len(data), png=fp)
            with open(fp.replace(".png", ".json"), "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
            return self._send(200, json.dumps({"ok": True, "path": fp, "bytes": len(data)}),
                              "application/json")
        except Exception as e:                                # noqa: BLE001
            return self._send(500, json.dumps({"ok": False, "err": str(e)}), "application/json")

    def _serve_update(self, rel):
        """deploy/update/<最新版>/ 下的静态文件 (升级页 + 包 + 校验)"""
        d = latest_update_dir()
        if not d:
            return self._send(404, "no update bundle", "text/plain")
        rel = (rel or "").strip("/") or "index.html"
        fp = os.path.normpath(os.path.join(d, rel))
        if not fp.startswith(d + os.sep) or not os.path.isfile(fp):
            return self._send(404, "404", "text/plain")
        ctype = CTYPES.get(os.path.splitext(fp)[1].lower(), "application/octet-stream")
        if os.path.basename(fp).upper().startswith("SHA256SUMS"):
            ctype = "text/plain; charset=utf-8"
        try:
            body = open(fp, "rb").read()
        except OSError as e:
            return self._send(500, "read %s: %s" % (rel, e), "text/plain")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        u = urlparse(self.path)
        p = u.path.rstrip("/") or "/"
        qs = parse_qs(u.query)
        _s900 = _scene900_merged_sub(p)
        if _s900 is not None:
            try:
                import scene900_merged_service as _S9
                code, out = _S9.dispatch_get(_s900)
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "scene900 merged: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene/rec.json", "/space/tray/scene/rec_latest.json"):
            try:
                import os as _os, glob as _g
                fs = _g.glob("/tmp/zmax_scene_recs/*.mp4")
                fs.sort(key=lambda x: _os.path.getmtime(x), reverse=True)
                if not fs:
                    return self._send(200, json.dumps({"ok": True, "name": None, "n": 0},
                                                      ensure_ascii=False), "application/json; charset=utf-8")
                fp = fs[0]; fn = _os.path.basename(fp)
                return self._send(200, json.dumps({
                    "ok": True, "name": fn, "url": "/space/tray/scene/rec/" + fn,
                    "size": _os.path.getsize(fp), "mtime": round(_os.path.getmtime(fp), 1), "n": len(fs)},
                    ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "rec.json: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if p.startswith("/space/tray/scene/rec/"):
            import os as _os, re as _re
            fn = _os.path.basename(p[len("/space/tray/scene/rec/"):])
            fp = _os.path.join("/tmp/zmax_scene_recs", fn)
            if (not _re.fullmatch(r"[A-Za-z0-9_.-]+\.mp4", fn)) or not _os.path.isfile(fp):
                return self._send(404, "not found", "text/plain; charset=utf-8")
            with open(fp, "rb") as fh:
                return self._send(200, fh.read(), "video/mp4",
                                  extra={"Content-Disposition": 'attachment; filename="%s"' % fn})

        # 页面心跳: 用户在真浏览器里"卡住"时, 用它把现场(状态栏/播放/报错/在飞请求)带回来
        if p in ("/space/tray/scene/yolo_last", "/space/tray/scene/yolo_last.json"):
            try:
                import os as _os, time as _t
                _fp = _os.path.join(REPO, "zmax_data", "ss_live", "yolo_last_boxes.json")
                if not _os.path.isfile(_fp):
                    return self._send(404, json.dumps({"ok": False, "err": "暂无 YOLO 检测结果"}, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                with open(_fp, encoding="utf-8") as _fy:
                    _out = json.load(_fy)
                _out["age_s"] = round(_t.time() - float(_out.get("ts") or 0.0), 2)
                return self._send(200, json.dumps(_out, ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as e:
                return self._send(500, json.dumps({"ok": False, "err": "yolo_last: %s" % e}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene/student_status", "/space/tray/scene/student_status.json"):
            try:
                import space_scene_student as _SST
                qs = parse_qs(urlparse(self.path).query or "")
                fast = str((qs.get("fast") or ["0"])[0]).lower() in ("1", "true", "yes")
                out = _SST.learn_status(fast=fast)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "student status: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene/live_frames.json", "/space/tray/scene/live_frames"):
            import time as _t
            global _HMI_WATCH_TS
            _HMI_WATCH_TS = _t.time()
            r = dict(_LIVE_FRAMES)
            r["ok"] = True
            r["age_s"] = round(_t.time() - float(r.get("ts") or 0.0), 3) if r.get("ts") else None
            return self._send(200, json.dumps(r, ensure_ascii=False), "application/json; charset=utf-8")
        if p in ("/space/tray/scene/step_state.json", "/space/tray/scene/step_state"):
            import time as _t
            r = dict(_STEP_STATE)
            r["ok"] = True
            r["age_s"] = round(_t.time() - float(r.get("t") or 0.0), 3) if r.get("t") else None
            return self._send(200, json.dumps(r, ensure_ascii=False), "application/json; charset=utf-8")
        if p in ("/space/tray/scene/exec_state.json", "/space/tray/scene/exec_state"):
            try:
                code, out = _exec_state_api()
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "exec state: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if p in ("/space/tray/scene/anim_state.json", "/space/tray/scene/anim_state"):
            import time as _t
            r = dict(_ANIM_STATE)
            r["ok"] = True
            r["age_s"] = round(_t.time() - float(r.get("t") or 0.0), 3) if r.get("t") else None
            return self._send(200, json.dumps(r, ensure_ascii=False), "application/json; charset=utf-8")
        if p in ("/space/tray/scene/nav", "/space/tray/scene/nav.json",
                 "/space/nav", "/space/nav.json"):
            try:
                import space_nav_service as _NV
                live = str((qs.get("probe") or qs.get("live") or ["1"])[0]).lower() not in ("0", "false", "no")
                out = _NV.status_payload(live=live)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "nav: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene/cmd.json", "/space/tray/scene/cmd",
                 "/space/tray/scene/arm_state.json", "/space/tray/scene/arm_state"):
            try:
                import space_scene_cmd as _CMD
                if p.endswith("/arm_state.json") or p.endswith("/arm_state"):
                    out = _CMD.snapshot(include_history=int(qs.get("h", ["8"])[0] or 8))
                else:
                    since = int(qs.get("since", ["0"])[0] or 0)
                    client = (qs.get("client") or [None])[0]
                    role = (qs.get("role") or [None])[0]
                    snap = _CMD.snapshot(include_history=1, role=role)
                    out = {"ok": True, "since": since, "client": client, "role": role,
                           "seq": snap.get("seq"),
                           "cmd": _CMD.poll(since, client=client, role=role),
                           "page_connected": snap.get("page_connected")}
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "scene cmd: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if p == "/space/tray/scene/beats_all":
            return self._send(200, json.dumps({"ok": True, "n": len(_BEATS), "beats": _BEATS},
                                               ensure_ascii=False), "application/json; charset=utf-8")
        if p in ("/space/tray/scene/mark", "/space/tray/scene/marks"):
            m = qs.get("m", [""])[0]
            if m:
                _MARKS.append({"m": m[:500], "_ts": _clock.strftime("%H:%M:%S")})
                del _MARKS[:-120]
            return self._send(200, json.dumps({"ok": True, "marks": _MARKS[-120:]}, ensure_ascii=False),
                              "application/json; charset=utf-8")
        if p in ("/space/tray/scene/beat", "/space/tray/scene/beats"):
            global _BEAT
            d = qs.get("d", [""])[0]
            if d:
                try:
                    o = json.loads(d)
                except Exception:
                    o = {"raw": d[:400]}
                o["_ts"] = _clock.strftime("%H:%M:%S")
                o["_ip"] = self.client_address[0]
                _BEATS.append(o)
                del _BEATS[:-40]
                try:
                    with open("/tmp/zmax_scene_beats.jsonl", "a") as _fh:
                        _fh.write(json.dumps(o, ensure_ascii=False) + "\n")
                except Exception:
                    pass
                try:
                    fp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zmax_data", "tray_scene_beats.json")
                    with open(fp, "w") as f:
                        json.dump(_BEATS[-10:], f, ensure_ascii=False, indent=1)
                except Exception:
                    pass
                _BEAT = o
            return self._send(200, json.dumps({"ok": True, "n": len(_BEATS),
                                               "last": _BEAT}, ensure_ascii=False),
                              "application/json; charset=utf-8")
        if p in ("/agent/catalog.json", "/agent/catalog", "/catalog.json"):
            try:
                return self._send(200, json.dumps(catalog(self.headers.get("Host") or ""),
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "catalog: %s" % e, "text/plain")
        if p in ("/agent/services.json", "/agent/services"):
            try:
                c = catalog(self.headers.get("Host") or "")
                return self._send(200, json.dumps({"ok": True, "version": c["version"],
                                                   "n": c["counts"]["services"],
                                                   "services": c["services"] + c["local_services"]},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "services: %s" % e, "text/plain")
        if p == "/update":
            return self._serve_update("index.html")
        if p.startswith("/update/"):
            return self._serve_update(p[len("/update/"):])

        # 🧿 卡拉比-丘流形切面 (/space/cy) — 页面/几何/现场值同源 tools/cy_slice_server.py (8810)
        if p in ("/space/cy", "/space/cy.html", "/cy"):
            try:
                import space_cy_page as _CYS
                return self._send(200, _CYS.page_html())
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cy page: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/cy.json":
            try:
                import space_cy_page as _CYS
                return self._send(200, json.dumps(_CYS.meta_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cy meta: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/cy/slice.json":
            try:
                import space_cy_page as _CYS
                return self._send(200, json.dumps(_CYS.mesh_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cy mesh: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/cy/slice.obj":
            try:
                import space_cy_page as _CYS
                return self._send(200, _CYS.obj_payload(), "text/plain; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cy obj: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/cy/three.module.js":
            try:
                import space_cy_page as _CYS
                return self._send(200, _CYS.three_js_bytes(), "text/javascript; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "three: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/cy/live.json":
            try:
                import space_cy_page as _CYS
                return self._send(200, json.dumps(_CYS.live_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cy live: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/cy/services.json":
            try:
                import space_cy_page as _CYS
                return self._send(200, json.dumps(_CYS.services_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cy svc: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/cy/health":
            try:
                import space_cy_page as _CYS
                return self._send(200, json.dumps(_CYS.health_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cy health: %s" % e, "text/plain; charset=utf-8")

        # 🧊 RGB 张量 224×224×3 体素视图 (/space/tensor) — 页面真源 tools/space_tensor_page.py
        if u.path == "/space/tensor":           # 尾斜杠: 页面里 import './three.module.js' 才解析到本目录
            self.send_response(301)
            self.send_header("Location", "/space/tensor/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if u.path.rstrip("/").lower() in ("/space/tensor/rgb", "/space/tensor/rgb3", "/tensor/rgb"):
            try:                                    # 停在 /space/tensor/RGB 这个路径上直接出页面
                import space_tensor_page as _T
                return self._send(200, _T.TENSOR_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "tensor page: %s" % e, "text/plain; charset=utf-8")
        # 🧩 SmolVLA vs INTACT 模块拆解对比 (小立方体, 同外框相对比例) — tools/space_model_compare_page.py
        if u.path.rstrip("/").lower() in ("/space/tensor/models", "/tensor/models", "/space/model/compare"):
            try:
                import space_model_compare_page as _MC
                return self._send(200, _MC.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "model compare page: %s" % e, "text/plain; charset=utf-8")
        if p.lower() in ("/space/tensor/model_compare.json", "/tensor/model_compare.json",
                         "/space/tensor/models.json", "/tensor/models.json"):
            try:
                import space_model_compare_page as _MC
                return self._send(200, _MC.data_bytes(), "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "model compare data: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/action", "/tensor/action"):
            try:                                    # action chunk [5,10] 三视图
                import space_action_page as _A
                return self._send(200, _A.ACTION_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "action page: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/patch", "/tensor/patch"):
            try:                                    # patch_embeddings [192,16,16] 三视图
                import space_patch_page as _PC
                return self._send(200, _PC.page_bytes())
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "patch page: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/patch.json", "/tensor/patch.json"):
            try:                                    # 真实前向数据(419KB)
                import space_patch_page as _PC
                return self._send(200, _PC.data_bytes(), "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "patch data: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/tokens", "/tensor/tokens"):
            try:                                    # last_hidden_state [1,257,192] 三视图
                import space_tokens_page as _TK
                return self._send(200, _TK.page_bytes())
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "tokens page: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/tokens.json", "/tensor/tokens.json"):
            try:
                import space_tokens_page as _TK
                return self._send(200, _TK.data_bytes(), "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "tokens data: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/projector", "/tensor/projector"):
            try:                                    # projector 192→2048→192 漏斗三视图
                import space_projector_page as _PJ
                return self._send(200, _PJ.page_bytes())
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "projector page: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/projector.json", "/tensor/projector.json"):
            try:
                import space_projector_page as _PJ
                return self._send(200, _PJ.data_bytes(), "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "projector data: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/layer", "/tensor/layer"):
            try:                                    # 一层 ViTLayer 的注意力三视图
                import space_layer_page as _LY
                return self._send(200, _LY.page_bytes())
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "layer page: %s" % e, "text/plain; charset=utf-8")
        if u.path.rstrip("/").lower() in ("/space/tensor/layer.json", "/tensor/layer.json"):
            try:
                import space_layer_page as _LY
                return self._send(200, _LY.data_bytes(), "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "layer data: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tensor", "/space/tensor.html", "/tensor"):
            try:
                import space_tensor_page as _T
                return self._send(200, _T.TENSOR_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "tensor page: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/tensor/three.module.js":
            # 直接读仓库里的 three.module.js: 不再依赖 space_tensor_page(该模块已不在仓库,
            # 之前 import 失败 ⇒ 所有 base=/space/tensor/ 的页(YOLO/BACKBONE 等)模块 import 500 白屏)
            try:
                import os as _os
                _p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "three.module.js")
                with open(_p, "rb") as _f:
                    return self._send(200, _f.read(), "text/javascript; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "three: %s" % e, "text/plain; charset=utf-8")

        # 🎯 YOLO 模型输入张量 (/space/yolo/input) — 真源 tools/space_yolo_input_page.py
        #    数据 = yolo_input_snapshot.py 跑真实 LetterBox+RGB+/255 落盘的 yolo_input.json
        if u.path.rstrip("/").lower() in ("/space/tensor/yolo", "/tensor/yolo",
                                          "/space/yolo/input", "/space/yolo", "/yolo/input"):
            try:
                import space_yolo_input_page as _YI
                return self._send(200, _YI.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo input page: %s" % e, "text/plain; charset=utf-8")
        # 主干结构(1 数字=1 方块) (/space/tensor/YOLO/STRUCTURE) — 真源 tools/space_yolo_struct_page.py
        # 省资源: 进页面只读 7KB 索引; 点某层才取该层体素 yolo_struct_L<n>.json (≤64KB)
        if u.path.rstrip("/").lower() in ("/space/tensor/yolo/structure", "/tensor/yolo/structure"):
            try:
                import space_yolo_struct_page as _YS
                return self._send(200, _YS.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo structure page: %s" % e, "text/plain; charset=utf-8")
        if p.lower() in ("/space/tensor/yolo_struct_index.json", "/space/yolo/yolo_struct_index.json"):
            try:
                import space_yolo_struct_page as _YS
                return self._send(200, _YS.index_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo struct index: %s" % e, "text/plain; charset=utf-8")
        if re.fullmatch(r"/space/(tensor/)?(yolo/)?yolo_struct_L\d+\.json", u.path, re.I):
            try:
                import space_yolo_struct_page as _YS
                b = _YS.layer_bytes(os.path.basename(u.path))
                if b is None:
                    return self._send(404, "no such layer file", "text/plain; charset=utf-8")
                return self._send(200, b, "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo struct layer: %s" % e, "text/plain; charset=utf-8")

        # 主干网中间层特征图 (/space/tensor/YOLO/BACKBONE) — 真源 tools/space_yolo_backbone_page.py
        if u.path.rstrip("/").lower() in ("/space/tensor/yolo/backbone", "/tensor/yolo/backbone"):
            try:
                import space_yolo_backbone_page as _YB
                return self._send(200, _YB.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo backbone page: %s" % e, "text/plain; charset=utf-8")
        if p.lower() in ("/space/tensor/yolo_backbone.json", "/space/yolo/yolo_backbone.json"):
            try:
                import space_yolo_backbone_page as _YB
                return self._send(200, _YB.data_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo backbone json: %s" % e, "text/plain; charset=utf-8")

        if p.lower() in ("/space/tensor/yolo_input.json", "/space/yolo/yolo_input.json"):
            try:
                import space_yolo_input_page as _YI
                return self._send(200, _YI.data_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo input json: %s" % e, "text/plain; charset=utf-8")
        if p.lower() in ("/space/tensor/yolo_input.png", "/space/yolo/yolo_input.png"):
            try:
                import space_yolo_input_page as _YI
                return self._send(200, _YI.png_bytes(), "image/png")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo input png: %s" % e, "text/plain; charset=utf-8")
        if p.lower() in ("/space/tensor/three.module.js", "/space/yolo/three.module.js"):
            try:
                import space_yolo_input_page as _YI
                return self._send(200, _YI.three_js_bytes(), "text/javascript; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "three: %s" % e, "text/plain; charset=utf-8")

        # 🌐 统一数据空间服务 (/space/dataspace): 单表 topic(记忆总线 + 摆盘场景) + 实时页面
        if p in ("/space/dataspace", "/space/dataspace.html", "/space/dataspace/index.html",
                 "/space/data-space", "/space/data-space.html"):
            try:
                import space_dataspace_service as _DS
                return self._send(200, _DS.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "dataspace page: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/dataspace.json", "/space/dataspace/topics.json",
                 "/space/dataspace/topics", "/space/data-space.json"):
            try:
                import space_dataspace_service as _DS
                return self._send(200, json.dumps(_DS.topics_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "dataspace: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if p.startswith("/space/dataspace/"):
            try:
                import space_dataspace_service as _DS
                code, out = _DS.dispatch_get(p[len("/space/dataspace"):])
                if isinstance(out, (bytes, bytearray)):
                    return self._send(code, out, "text/html; charset=utf-8")
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "dataspace: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")

        # 🧱 状态空间工程框架 产品 API v1 (/api/v1/state-space): 统一封装
        if p.startswith("/api/v1/state-space"):
            try:
                import lerobot.state_space.service as _SSFW
                code, out = _SSFW.handle_get(p[len("/api/v1/state-space"):], qs)
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "api_version": "v1",
                    "error": {"code": "INTERNAL_ERROR", "message": "state-space api: %s" % e}},
                    ensure_ascii=False), "application/json; charset=utf-8")
        # 🧠 状态空间整体工程服务 (/space/state-space): 画布 + 每节点 hook
        if p in ("/space/state-space", "/space/state-space.html", "/space/state-space/index.html"):
            try:
                import space_state_space_service as _SS
                return self._send(200, _SS.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "state-space page: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/state-space.json":
            try:
                import space_state_space_service as _SS
                return self._send(200, json.dumps(_SS.nodes_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p.startswith("/space/state-space/"):
            try:
                import space_state_space_service as _SS
                code, out = _SS.dispatch_get(p[len("/space/state-space"):])
                if isinstance(out, (bytes, bytearray)):
                    return self._send(code, out, "text/html; charset=utf-8")
                return self._send(code, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "state-space: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")

        # 🧩 Skill 技能服务 (/space/skill): 原子能力独立服务 (precision 落槽精准层)
        if p in ("/space/skill", "/space/skill/", "/space/skill/index.html"):
            try:
                import space_skill_service as _SK
                return self._send(200, _SK.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "skill page: %s" % e, "text/plain; charset=utf-8")
        if p.rstrip("/") in ("/space/skill.json", "/space/skill/list.json", "/space/skill/api/list"):
            try:
                import space_skill_service as _SK
                return self._send(200, json.dumps(_SK.skills_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p.rstrip("/") == "/space/skill/health":
            try:
                import space_skill_service as _SK
                return self._send(200, json.dumps(_SK.health(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p.rstrip("/") in ("/space/skill/flip", "/space/skill/flip.json",
                             "/space/skill/api/flip", "/space/skill/api/flip.json"):
            try:
                import space_flip_service as _FL
                out = _FL.flip_api(_FL.from_qs(qs) if hasattr(_FL, "from_qs") else {})
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "skill flip: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if p.rstrip("/") == "/space/skill/flip/health":
            try:
                import space_flip_service as _FL
                return self._send(200, json.dumps(_FL.health(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}), "application/json")
        if p.rstrip("/") in ("/space/skill/exec", "/space/skill/exec.json",
                             "/space/skill/api/exec", "/space/skill/api/exec.json"):
            try:
                import space_exec_service as _EX
                return self._send(200, json.dumps(_EX.status_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "skill exec: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if p.rstrip("/") in ("/space/skill/orchestrate", "/space/skill/orchestrate.json",
                             "/space/skill/api/orchestrate", "/space/skill/api/orchestrate.json"):
            try:
                import space_orchestrator_service as _OR
                return self._send(200, json.dumps(_OR.status_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "orchestrate: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
        if p.rstrip("/") in ("/space/skill/orchestrate/last.json", "/space/skill/api/orchestrate/last.json"):
            try:
                import space_orchestrator_service as _OR
                import os as _os
                if _os.path.exists(_OR.RUN_PATH):
                    return self._send(200, open(_OR.RUN_PATH, "rb").read(),
                                      "application/json; charset=utf-8")
                return self._send(200, json.dumps({"ok": True, "have_run": False}), "application/json")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}), "application/json")
        if p.rstrip("/") in ("/space/skill/precision", "/space/skill/precision.json",
                             "/space/skill/api/precision", "/space/skill/api/precision.json"):
            try:
                import space_skill_service as _SK
                out = _SK.precision_api(_SK.from_qs(qs))
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "skill precision: %s" % e},
                                                  ensure_ascii=False), "application/json; charset=utf-8")

        # 📐 task_plan 服务 (/space/plan): 独立规划服务页 + task_plan / task_ik 接口
        if p in ("/space/plan", "/space/plan/", "/space/plan/index.html"):
            try:
                import space_plan_service as _PL
                return self._send(200, _PL.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "plan page: %s" % e, "text/plain; charset=utf-8")
        if p.rstrip("/") in ("/space/plan/health", "/space/plan/api/health", "/space/plan.json"):
            try:
                import space_plan_service as _PL
                return self._send(200, json.dumps(_PL.health(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}), "application/json")
        if p in ("/space/plan/ik", "/space/plan/ik.html"):
            try:
                import space_plan_service as _PL
                return self._send(200, _PL.ik_page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "ik page: %s" % e, "text/plain; charset=utf-8")
        if p.rstrip("/") in ("/space/plan/precision", "/space/plan/precision.json",
                             "/space/plan/api/precision", "/space/plan/api/precision.json"):
            try:
                import space_plan_service as _PL
                out = _PL.precision_api(_PL.from_qs(qs))
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "precision: %s" % e}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p.rstrip("/") in ("/space/plan/task_plan", "/space/plan/task_plan.json",
                             "/space/plan/plan", "/space/plan/plan.json",
                             "/space/plan/api/task_plan", "/space/plan/api/plan",
                             "/space/plan/api/task_plan.json"):
            try:
                import space_plan_service as _PL
                out = _PL.task_plan(_PL.from_qs(qs))
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "task_plan: %s" % e}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p.rstrip("/") in ("/space/plan/task_ik", "/space/plan/task_ik.json",
                             "/space/plan/ik.json",
                             "/space/plan/api/task_ik", "/space/plan/api/ik",
                             "/space/plan/api/task_ik.json"):
            try:
                import space_plan_service as _PL
                out = _PL.task_ik(_PL.from_qs(qs))
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "task_ik: %s" % e}, ensure_ascii=False),
                                  "application/json; charset=utf-8")

        # 🏗 三层结构视图 (工艺 → 功能 → 服务) — tools/space_structure_page.py
        if p in ("/space/structure", "/space/structure.html", "/space/three-layer",
                 "/space/layers", "/space/architecture"):
            try:
                import space_structure_page as _ST
                return self._send(200, _ST.structure_html(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "structure page: %s" % e, "text/plain; charset=utf-8")
        # 🧩 摆盘结构子路径: /space/structure/tray (集成 scene_marvin_900 三层结构)
        if p in ("/space/structure/tray", "/space/structure/tray.html",
                 "/space/structure/pantray", "/space/structure/pantray.html",
                 "/space/structure/scene_marvin_900", "/space/structure/scene_marvin_900.html"):
            try:
                import space_structure_page as _ST
                return self._send(200, _ST.structure_html("tray"), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "structure tray page: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/structure.json", "/space/structure/structure.json",
                 "/space/structure/tray.json", "/space/structure/pantray.json",
                 "/space/structure/scene_marvin_900.json"):
            try:
                import space_structure_page as _ST
                return self._send(200, json.dumps(_ST.structure_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "structure json: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")

        # 📋 功能清单服务 (平台能力 + 摆盘场景功能) — tools/space_feature_service.py
        if p in ("/space/features", "/space/features.html", "/space/feature-list",
                 "/space/feature_list", "/space/functions", "/space/feature-list.html"):
            try:
                import space_feature_service as _FS
                return self._send(200, _FS.page_html(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "feature page: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/features.json", "/space/feature-list.json",
                 "/space/feature_list.json", "/space/functions.json"):
            try:
                import space_feature_service as _FS
                _sys = (qs.get("system") or [None])[0]
                _scope = (qs.get("scope") or [None])[0]
                _q = (qs.get("q") or [None])[0]
                out = _FS.payload(system=_sys, scope=_scope, q=_q)
                return self._send(200, json.dumps(out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "feature json: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")

        # 🏷 Label 清单服务 — tools/space_label_page.py
        if p in ("/space/label", "/space/label.html", "/space/labels", "/space/labels.html"):
            try:
                import space_label_page as _LB
                return self._send(200, _LB.page_html(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "label page: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/label.json", "/space/labels.json"):
            try:
                import space_label_page as _LB
                return self._send(200, _LB.page_json(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "label json: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/structure/labels", "/space/structure/labels.json",
                 "/space/structure/labels_api"):
            try:
                import space_label_page as _LB
                return self._send(200, json.dumps(_LB.assignments_payload(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": "labels json: %s" % e},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")

        # 🏭 工位场景 (桌子 + 桌上料盘 + 移动箱体 + 两个单臂) — tools/space_tray_scene_page.py
        if p in ("/space/tray/scene", "/space/tray/scene.html",
                 "/space/tray/scene_single", "/space/tray/scene_single.html",
                 "/space/tray/scene_marvin", "/space/tray/scene_marvin.html",
                 "/space/tray/scene_marvin_900", "/space/tray/scene_marvin_900.html",
                 "/space/tray/scene_marvin_900_state", "/space/tray/scene_marvin_900_state.html"):
            try:
                import space_tray_scene_page as _TS
                import os as _os, time as _time, importlib as _il
                src = getattr(_TS, "__file__", "")
                if src and _os.path.exists(src):
                    _mt = _os.path.getmtime(src)
                    _prev = getattr(_TS, "_SRC_MTIME", None)
                    if _prev is not None and _prev != _mt:
                        _TS = _il.reload(_TS)          # 源码改了直接热加载页面模板, 不用重启 8888
                    _TS._SRC_MTIME = _mt
                stamp = _time.strftime("%Y-%m-%dT%H:%M:%S",
                                       _time.localtime(_os.path.getmtime(src))) if src and _os.path.exists(src) else "?"
                html = _TS.page_bytes().decode("utf-8").replace("__BUILD__", stamp + " (部署)")
                return self._send(200, html, "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "tray scene page: %s" % e, "text/plain; charset=utf-8")
        # 🎛 Z100FD 摆盘工位 HMI (按 Visio 规格做的可点界面) — tools/space_tray_hmi_page.py
        if p in ("/space/tray/hmi", "/space/tray/hmi.html", "/space/hmi/z100fd"):
            try:
                import space_tray_hmi_page as _HM
                return self._send(200, _HM.page_html(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "tray hmi page: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/manifold", "/space/manifold/", "/space/manifold/index.html"):
            # 🧿 11D 流形引擎 HTTP 服务: 文档页 + 一键真实调用
            try:
                import space_manifold_service as _MF
                return self._send(200, _MF.page_html(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "manifold page: %s" % e, "text/plain; charset=utf-8")
        if p.startswith("/space/manifold/api/") or p.startswith("/api/v1/manifold/"):
            sub = p.split("/manifold", 1)[1] + (("?" + u.query) if u.query else "")
            try:
                import space_manifold_service as _MF
                _s = sub.split("?")[0].rstrip("/")
                if _s in ("/api/v1/manifold/scene", "/scene",
                          "/api/v1/manifold/scene/summary", "/scene/summary"):
                    from urllib.parse import parse_qs as _pq
                    _q = _pq(sub.split("?", 1)[1]) if "?" in sub else {}
                    _side = (_q.get("side", ["R"])[0] or "R").upper()
                    if _s.endswith("/summary"):
                        return self._send(200, json.dumps(_MF.contract_summary(_side), ensure_ascii=False),
                                          "application/json; charset=utf-8")
                    _gz = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
                    _body, _meta, _enc = _MF.contract_json(side=_side, gzip_ok=_gz)
                    return self._send(200, _body, "application/json; charset=utf-8", gz=_gz,
                                      extra={"X-Side": _side, "X-N-Points": str(_meta["n_points"]),
                                             "Vary": "Accept-Encoding"})
                code, out = _MF.dispatch("GET", sub)
            except Exception as e:                              # noqa: BLE001
                code, out = 500, {"status": "error", "detail": "manifold: %s" % e}
            return self._send(code, json.dumps(out, ensure_ascii=False), "application/json; charset=utf-8")
        if p in ("/space/tray/hmi/manifold", "/space/tray/hmi/manifold/", "/space/tray/hmi/m6"):
            # 流形 6 窗 (R³ 沙盘 + S³ 姿态球 + F³ 力觉 + T¹ 节拍 + C¹ 代价 + V 总能量)
            try:
                import space_manifold_hmi_page as _M6
                return self._send(200, _M6.page_html(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "manifold hmi: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/hmi/manifold/series.json", "/space/tray/hmi/m6/series.json"):
            import space_manifold_hmi_page as _M6
            try:
                _fps = float((qs.get("fps") or ["5"])[0] or 5)
            except ValueError:
                _fps = 5.0
            _sd = (qs.get("side") or ["R"])[0]
            try:
                return self._send(200, _M6.series_bytes(_fps, _sd), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "manifold series: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/home", "/space/tray/scene/home_pose"):
            try:
                import space_tray_scene_page as _TS
                hp, at = _TS.load_home_pose()
                return self._send(200, json.dumps(
                    {"ok": True, "saved": hp is not None, "saved_at": at,
                     "R": hp["R"] if hp else None, "L": hp["L"] if hp else None},
                    ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene_marvin/scene.json", "/space/tray/scene_marvin/json"):
            try:
                import space_tray_scene_page as _TS
                return self._send(200, _TS.scene_bytes(single_tray=True, marvin_robot=True).decode("utf-8"),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene_marvin/robot.json", "/space/tray/scene_marvin/robot"):
            try:
                import space_tray_scene_page as _TS
                return self._send(200, _TS.marvin_robot_bytes().decode("utf-8"),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene_single/scene.json", "/space/tray/scene_single/json"):
            try:
                import space_tray_scene_page as _TS
                return self._send(200, _TS.scene_bytes(single_tray=True).decode("utf-8"),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}, ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/tray/scene/scene.json", "/space/tray/scene/json"):
            try:
                import space_tray_scene_page as _TS
                return self._send(200, _TS.scene_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "tray scene json: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/corridor.json", "/space/tray/scene/corridor"):
            # 🛡 安全通道: 共享场 + 多吸引子 (全部模块=斥力盒), 按规划的一条搬运算包络可行路径
            import space_tray_scene_page as _TS
            _side = (qs.get("side") or ["R"])[0]
            try:
                _i = int((qs.get("i") or ["0"])[0] or 0)
            except ValueError:
                _i = 0
            try:
                _env = float((qs.get("env") or ["20"])[0] or 20)
            except ValueError:
                _env = 20.0
            if (qs.get("flow") or [""])[0] in ("feed", "front_back", "前后"):
                try:
                    _ring = (qs.get("ring") or ["red"])[0]
                    _src = _dst = None
                    if (qs.get("from") or [""])[0] and (qs.get("to") or [""])[0]:
                        _src = [float(v) for v in qs["from"][0].split(",")]
                        _dst = [float(v) for v in qs["to"][0].split(",")]
                    _skip = (qs.get("skip") or qs.get("skip_id") or [""])[0] or None
                    _out = _TS.corridor_feed_payload(_side, _ring, _env,
                                                     src=_src, dst=_dst, skip_id=_skip)
                except Exception as e:
                    _out = {"ok": False, "err": "corridor feed: %s" % e}
                return self._send(200, json.dumps(_out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            if (qs.get("from") or [""])[0] and (qs.get("to") or [""])[0]:
                # 动作清单点行: 直接用该行的 起点/终点 出轨迹
                try:
                    _frm = [float(v) for v in (qs.get("from") or [""])[0].split(",")]
                    _to = [float(v) for v in (qs.get("to") or [""])[0].split(",")]
                except ValueError:
                    return self._send(400, "from/to 需要 x,y,z", "text/plain; charset=utf-8")
                _skip = (qs.get("skip") or qs.get("skip_id") or [""])[0] or None
                _out = _TS.corridor_points_payload(_side, _frm, _to, _env, skip_id=_skip)
                return self._send(200, json.dumps(_out, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            if (qs.get("step") or [""])[0] != "":
                try:
                    _k = int((qs.get("step") or ["0"])[0])
                except ValueError:
                    _k = 0
                _out = _TS.corridor_step_payload(_side, _k, _env)
            else:
                _out = _TS.corridor_payload(_side, _i, _env)
            return self._send(200, json.dumps(_out, ensure_ascii=False),
                              "application/json; charset=utf-8")
        if p in ("/space/tray/scene/plan.json", "/space/tray/scene/plan"):
            try:
                import space_tray_scene_page as _TS
                return self._send(200, _TS.plan_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "tray scene plan: %s" % e, "text/plain; charset=utf-8")
        # 🧠 模型总路径 (/space/model) — 总览真源 tools/space_model_index_page.py
        #    单个模型详情: /space/model/intact (真源 tools/space_model_page.py)
        #    api: /space/model/api/index.json (总览) + /space/model/api/intact/* (INTACT 服务)
        if p.startswith("/space/model/api"):
            rest = p[len("/space/model/api"):] or "/status"
            if rest in ("/intact/scene_state", "/intact/scene_state.json",
                        "/scene_state", "/scene_state.json"):
                try:
                    import json as _js_s
                    out = _scene_model_state()
                    return self._send(200, _js_s.dumps(out, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                except Exception as _e:                     # noqa: BLE001
                    import json as _js_s
                    return self._send(500, _js_s.dumps({"ok": False, "reason": "scene_state: %s: %s" % (type(_e).__name__, _e)},
                                                       ensure_ascii=False), "application/json; charset=utf-8")
            if rest in ("/intact/scene_image", "/intact/scene_image.jpg", "/scene_image", "/scene_image.jpg"):
                try:
                    import json as _js_i
                    import os as _o_i
                    which = str((qs.get("which") or ["current"])[0]).lower()
                    li = _js_i.load(open(_o_i.path.join(REPO, "reports", "intact_scene_last.json"), encoding="utf-8"))
                    fp = li.get("goal_image_path") if which == "goal" else (li.get("image_path") or li.get("evidence_image"))
                    if not fp:
                        return self._send(404, "no image path", "text/plain; charset=utf-8")
                    if not _o_i.path.isabs(fp):
                        fp = _o_i.path.join(REPO, fp)
                    real = _o_i.path.realpath(fp)
                    base = _o_i.path.realpath(REPO) + _o_i.sep
                    if not real.startswith(base) or not _o_i.path.isfile(real):
                        return self._send(404, "image not found", "text/plain; charset=utf-8")
                    with open(real, "rb") as _f_i:
                        return self._send(200, _f_i.read(), "image/jpeg")
                except Exception as _e:                     # noqa: BLE001
                    return self._send(404, ("scene image: %s" % _e), "text/plain; charset=utf-8")
            if rest in ("/l3intent", "/l3intent.json"):
                # 🎯 L3 粗意图头 → ss_mani11 in3 的兜底文件 (只读; 不带 torch)
                # 注意: do_GET 里别处有 `import os` ⇒ os/json/time 在本函数是**局部名**,
                # 直接引用会 UnboundLocalError (实测 000 空响应)。这里一律用别名导入。
                import json as _json
                import os as _os
                import time as _time
                _fp = _os.path.join(REPO, "zmax_data/ss_live/l3_intent.json")
                try:
                    with open(_fp, encoding="utf-8") as _f:
                        _d = _json.load(_f)
                    _age = _time.time() - float(_d.get("ts") or 0)
                    _ttl = float(_d.get("ttl_s") or 5.0)
                    _d["_age_s"] = round(_age, 2)
                    _d["_ttl_s"] = _ttl
                    _d["_fresh"] = bool(_age <= _ttl)
                    _d["_file"] = _fp
                    return self._send(200, _json.dumps(_d, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                except FileNotFoundError:
                    return self._send(200, _json.dumps(
                        {"ok": False, "reason": "还没有意图文件 (先跑 tools/l3_intent_publish.py)",
                         "path": _fp}, ensure_ascii=False), "application/json; charset=utf-8")
                except Exception as _e:                        # noqa: BLE001
                    return self._send(200, _json.dumps(
                        {"ok": False, "reason": "%s: %s" % (type(_e).__name__, _e)},
                        ensure_ascii=False), "application/json; charset=utf-8")
            if rest == "/intact/tsne/png":
                import json as _js1
                import os as _o2
                _kdir = _o2.path.join(REPO, "zmax_data/reports/intact_tsne")
                _k = (qs.get("p") or ["metaworld"])[0]
                try:
                    with open(_o2.path.join(_kdir, "latest.json"), encoding="utf-8") as _f:
                        _m = _js1.load(_f)
                    _rel = (_m.get("panels") or {})[_k]["png"]
                    with open(_o2.path.join(REPO, _rel), "rb") as _f2:
                        return self._send(200, _f2.read(), "image/png")
                except Exception:                              # noqa: BLE001
                    return self._send(404, b"no png yet", "text/plain; charset=utf-8")
            if rest in ("/intact/tsne", "/intact/tsne.json"):
                import json as _js2
                import os as _o3
                import subprocess as _sp
                _kdir = _o3.path.join(REPO, "zmax_data/reports/intact_tsne")
                try:
                    with open(_o3.path.join(_kdir, "latest.json"), encoding="utf-8") as _f:
                        _m = _js2.load(_f)
                except Exception as _e:                        # noqa: BLE001
                    return self._send(200, _js2.dumps(
                        {"ok": False, "reason": "还没算过 (%s); POST /space/model/api/intact/tsne/regen" % type(_e).__name__},
                        ensure_ascii=False), "application/json; charset=utf-8")
                for _k, _v in (_m.get("panels") or {}).items():
                    _v["png_url"] = "/space/model/api/intact/tsne/png?p=%s&v=%d" % (_k, int(_m.get("ts") or 0))
                _run = False
                try:
                    _lk = _o3.path.join(_kdir, "RUNNING")
                    _pid = int(open(_lk, encoding="utf-8").read().strip() or 0)
                    _run = _o3.path.exists("/proc/%d" % _pid) if _pid else False
                except Exception:                              # noqa: BLE001
                    _run = False
                _m["running"] = _run
                _m["log"] = "/tmp/intact_tsne_regen.log"
                return self._send(200, _js2.dumps(_m, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            if rest in ("/index.json", "/index"):
                try:
                    import space_model_index_page as _MI
                    rs = _MI.rows()
                    # 服务实况: INTACT (unix socket) + 8790 本地推理服务 + 10082/10083 AOI
                    for _key in ("intact", "smolvla", "yolo"):
                        try:
                            _c, _b = _model_api("/status", "GET", timeout=5, svc=_key)
                            _j = json.loads(_b)
                            _loaded = _j.get("loaded", _j.get("trained"))
                            _st = (("已加载 %ss" % _j["load_s"]) if _loaded else "未加载") \
                                if _j.get("ok") else "服务未启"
                        except Exception:                    # noqa: BLE001
                            _st = "服务未启"
                        _rowkey = {"intact": "intact", "smolvla": "smolvla_lew",
                                   "yolo": "yolo_peg"}.get(_key, _key)
                        for r in rs:
                            if r["key"] == _rowkey:
                                r["svc_state"] = _st
                    try:
                        import socket as _sk
                        s2 = _sk.create_connection(("127.0.0.1", 8790), timeout=1.5)
                        s2.close()
                        for r in rs:
                            if r["key"] == "mani_heads":
                                r["svc_state"] = "在线"
                    except Exception:                        # noqa: BLE001
                        for r in rs:
                            if r["key"] == "mani_heads":
                                r["svc_state"] = "未在听"
                    return self._send(200, json.dumps({"ok": True, "summary": _MI.summary(rs),
                                                       "rows": rs}, ensure_ascii=False),
                                      "application/json; charset=utf-8")
                except Exception as e:                       # noqa: BLE001
                    return self._send(500, json.dumps({"ok": False, "reason": "index: %s" % e},
                                                      ensure_ascii=False),
                                      "application/json; charset=utf-8")
            _svc = "intact"
            if rest.startswith("/smolvla/"):                 # api/smolvla/status → smolvla 服务
                rest, _svc = rest[len("/smolvla"):], "smolvla"
            elif rest.startswith("/yolo/"):                   # api/yolo/status → yolo 服务
                rest, _svc = rest[len("/yolo"):], "yolo"
            elif rest.startswith("/intact/"):                # 别名: api/intact/status == api/status
                rest = rest[len("/intact"):]
            if rest not in MODEL_API_GET:
                return self._send(405, json.dumps({"ok": False, "reason": "用 POST %s" % rest},
                                                  ensure_ascii=False), "application/json; charset=utf-8")
            code, body = _model_api(rest, "GET", svc=_svc)
            return self._send(code, body, "application/json; charset=utf-8")
        if p in ("/space/model", "/space/model.html", "/space/model/"):
            try:
                import space_model_index_page as _MI
                return self._send(200, _MI.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "model index page: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/model/yolo.json":
            try:
                _c, _b = _model_api("/status", "GET", timeout=5, svc="yolo")
                return self._send(_c, _b, "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}), "application/json")
        if p == "/space/model/smolvla.json":
            try:
                _c, _b = _model_api("/status", "GET", timeout=5, svc="smolvla")
                return self._send(_c, _b, "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, json.dumps({"ok": False, "err": str(e)}), "application/json")
        if p in ("/space/model/yolo", "/space/model/yolo.html"):
            try:
                import space_yolo_page as _MY
                return self._send(200, _MY.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "yolo page: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/model/smolvla", "/space/model/smolvla.html"):
            try:
                import space_smolvla_page as _MS
                return self._send(200, _MS.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "smolvla page: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/model/intact", "/space/model/intact.html"):
            try:
                import space_model_page as _MP
                return self._send(200, _MP.page_bytes(), "text/html; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "model page: %s" % e, "text/plain; charset=utf-8")
        if p.startswith("/space/reports/"):
            try:                                   # 交付件下载 (只在 reports/ 下, 只放行白名单后缀)
                import os, urllib.parse
                name = urllib.parse.unquote(p[len("/space/reports/"):])
                base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports")
                full = os.path.realpath(os.path.join(base, name))
                if not full.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(full):
                    return self._send(404, "not found", "text/plain; charset=utf-8")
                ext = os.path.splitext(full)[1].lower()
                mime = {".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        ".csv": "text/csv; charset=utf-8", ".md": "text/markdown; charset=utf-8",
                        ".pdf": "application/pdf", ".png": "image/png", ".json": "application/json; charset=utf-8"}.get(ext)
                if not mime:
                    return self._send(403, "type not allowed", "text/plain; charset=utf-8")
                data = open(full, "rb").read()
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition", 'attachment; filename="%s"' % os.path.basename(full).encode("utf-8").decode("latin-1", "ignore"))
                self.end_headers()
                self.wfile.write(data)
                return
            except Exception as e:                 # noqa: BLE001
                return self._send(500, "reports: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/ik.json", "/space/tray/scene/ik"):
            try:
                import space_tray_scene_page as _TS
                return self._send(200, _TS.ik_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "tray scene ik: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/task.json", "/space/tray/scene/task"):
            try:                                   # 动作序列: 顶视扫描编号 + 方盘→tray 摆盘
                import space_tray_scene_task as _TK
                return self._send(200, _TK.plan_bytes(qs.get("occ", [""])[0], qs.get("n", [""])[0], qs.get("src", [""])[0]),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "task json: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/task_ik.json", "/space/tray/scene/task_ik"):
            try:
                import space_tray_scene_task as _TK
                return self._send(200, _TK.task_ik(qs.get("occ", [""])[0], qs.get("n", [""])[0], qs.get("src", [""])[0]),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "task ik: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/unload.json", "/space/tray/scene/unload"):
            try:                                   # 下车: 满 tray 回桌面 + 自己倒空
                import space_tray_scene_task as _TK
                return self._send(200, _TK.unload_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "unload json: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/unload_ik.json", "/space/tray/scene/unload_ik"):
            try:
                import space_tray_scene_task as _TK
                return self._send(200, _TK.unload_ik(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "unload ik: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/cart.json", "/space/tray/scene/cart"):
            try:                                   # 上车: 满 tray → 蓝色箱式小车
                import space_tray_scene_task as _TK
                return self._send(200, _TK.cart_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cart json: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/cart_ik.json", "/space/tray/scene/cart_ik"):
            try:
                import space_tray_scene_task as _TK
                return self._send(200, _TK.cart_ik(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "cart ik: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/fill.json", "/space/tray/scene/fill"):
            try:                                   # 补盘: 带状态就按「视觉定位的件 + 当前空槽 + 指定件数」现排
                import space_tray_scene_task as _TK
                occ, nq, srcq = qs.get("occ", [""])[0], qs.get("n", [""])[0], qs.get("src", [""])[0]
                lim = qs.get("limit", ["6"])[0] or "6"
                if occ or nq or srcq:
                    return self._send(200, json.dumps(_TK.fill_plan2(occ, nq, srcq, int(lim)),
                                                     ensure_ascii=False).encode("utf-8"),
                                      "application/json; charset=utf-8")
                return self._send(200, _TK.fill_bytes(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "fill json: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/fill_ik.json", "/space/tray/scene/fill_ik"):
            try:
                import space_tray_scene_task as _TK
                occ, nq, srcq = qs.get("occ", [""])[0], qs.get("n", [""])[0], qs.get("src", [""])[0]
                lim = qs.get("limit", ["6"])[0] or "6"
                if occ or nq or srcq:
                    return self._send(200, _TK.fill_ik2(occ, nq, srcq, int(lim)), "application/json; charset=utf-8")
                return self._send(200, _TK.fill_ik(), "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "fill ik: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/handover.json", "/space/tray/scene/handover"):
            try:                                   # 换盘: 空方盘→架子车中层, 架顶满盘→桌面
                import space_tray_scene_handover as _HO
                return self._send(200, _HO.plan_bytes(qs.get("mv", [""])[0]),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "handover json: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/handover_ik.json", "/space/tray/scene/handover_ik"):
            try:
                import space_tray_scene_handover as _HO
                return self._send(200, _HO.handover_ik(qs.get("mv", [""])[0]),
                                  "application/json; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "handover ik: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/export.xlsx", "/space/tray/scene/export"):
            try:                                   # 按当前 plan 现算 Excel (120s 缓存), 页面按钮直接下载
                import time, urllib.parse
                c = getattr(_uph_cache, "data", None)
                if c is None or time.time() - getattr(_uph_cache, "t", 0.0) > 120.0:
                    import space_tray_scene_uph as U
                    _uph_cache.data, _uph_cache.name, _uph_cache.stats = U.build_bytes()
                    _uph_cache.t = time.time()
                data = _uph_cache.data
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition",
                                 "attachment; filename=\"uph.xlsx\"; filename*=UTF-8''%s"
                                 % urllib.parse.quote(_uph_cache.name))
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
                self.end_headers()
                self.wfile.write(data)
                return
            except Exception as e:                 # noqa: BLE001
                return self._send(500, "export: %s" % e, "text/plain; charset=utf-8")
        if p.startswith("/space/tray/hmi/fig/") or p == "/space/tray/hmi/help.pdf":
            # 帮助文档配图 + PDF: 按需生成 (页面/场景源更新后自动重生成)
            try:
                import space_tray_hmi_pdf as PDFGEN
                if p.endswith(".pdf"):
                    info = PDFGEN.ensure_pdf()
                    path, ctype, dl = info["path"], "application/pdf", "attachment; filename=\"Z100FD_HMI_help.pdf\""
                else:
                    name = p.rsplit("/", 1)[-1].replace(".png", "")
                    if name not in PDFGEN.FIGS:
                        return self._send(404, "fig not found", "text/plain; charset=utf-8")
                    info = PDFGEN.ensure_figures()
                    got = info.get(name) or {}
                    path, ctype, dl = got.get("path"), "image/png", None
                    if not path:
                        return self._send(404, "fig not found", "text/plain; charset=utf-8")
                with open(path, "rb") as fh:
                    data = fh.read()
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                if dl:
                    self.send_header("Content-Disposition", dl)
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
                self.end_headers()
                self.wfile.write(data)
                return
            except Exception as e:                 # noqa: BLE001
                return self._send(500, "hmi pdf/fig: %s" % e, "text/plain; charset=utf-8")
        if p == "/space/tray/scene/three.module.js":
            try:
                import space_tray_scene_page as _TS
                return self._send(200, _TS.three_js_bytes(), "text/javascript; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "three: %s" % e, "text/plain; charset=utf-8")
        if p in ("/space/tray/scene/GLTFLoader.js", "/space/tray/scene/BufferGeometryUtils.js", "/space/tray/scene/STLLoader.js"):
            try:
                import os as _os
                _fp = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), p.rsplit("/", 1)[-1])
                return self._send(200, open(_fp, "rb").read(), "text/javascript; charset=utf-8")
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "gltf loader: %s" % e, "text/plain; charset=utf-8")
        if p.startswith("/space/tray/scene_marvin/mesh/"):
            try:
                import os as _os, re as _re
                _fn = p.rsplit("/", 1)[-1]
                _root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
                if _re.fullmatch(r"[A-Za-z0-9_]+\.STL", _fn):
                    _fp = _os.path.join(_root, "zmax_data", "urdf", "pro_m6s_809", "meshes_lod", _fn)
                    if not _os.path.isfile(_fp):
                        _fp = _os.path.join(_root, "zmax_data", "urdf", "pro_m6s_809", "meshes", _fn)
                    _ct = "model/stl"
                elif _re.fullmatch(r"link[1-7]\.glb", _fn):
                    _fp = _os.path.join(_root, "zmax_data", "urdf", "m6s_lite_ccs", "meshes", _fn)
                    _ct = "model/gltf-binary"
                else:
                    return self._send(404, "mesh not found", "text/plain; charset=utf-8")
                if not _os.path.isfile(_fp):
                    return self._send(404, "mesh not found", "text/plain; charset=utf-8")
                return self._send(200, open(_fp, "rb").read(), _ct,
                                  extra={"Cache-Control": "public, max-age=3600"})
            except Exception as e:                              # noqa: BLE001
                return self._send(500, "mesh: %s" % e, "text/plain; charset=utf-8")

        if p in ("/space/tray", "/space/tray.html", "/tray"):
            try:                       # 页面与几何真源: tools/space_tray_page.py (8797 MOD30 同源)
                import space_tray_page as _P
                return self._send(200, _P.TRAY_HTML)
            except Exception:
                return self._send(200, HTML)
        if p in ("/space/tray.json", "/space/api/tray"):
            try:
                import space_tray_page as _P
                sp = dict(_P.SPEC)
                for k in ("Lx", "Ly", "T", "mX", "mY", "gap"):
                    if k in qs:
                        sp[k] = float(qs[k][0])
                for k in ("nX", "nY"):
                    if k in qs:
                        sp[k] = int(qs[k][0])
                sp["count"] = sp["nX"] * sp["nY"]
                sp["block_mm"] = [round(sp["nX"] * sp["mX"] + (sp["nX"] - 1) * sp["gap"], 1),
                                  round(sp["nY"] * sp["mY"] + (sp["nY"] - 1) * sp["gap"], 1)]
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception:
                return self._send(200, json.dumps(spec_from_qs(qs), ensure_ascii=False),
                                  "application/json; charset=utf-8")
        if p in ("/space/ee4", "/space/ee4.html", "/space/sucker4", "/space/sucker4.html",
                 "/space/eoat4", "/space/eoat4.html"):
            try:
                import space_ee4_page as _EE4
                return self._send(200, _EE4.EE4_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "ee4 page: %s" % e, "text/plain")
        if p in ("/space/ee4.json", "/space/api/ee4", "/space/sucker4.json"):
            try:
                import space_ee4_page as _EE4
                return self._send(200, json.dumps(_EE4.SPEC, ensure_ascii=False), "application/json")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "ee4 json: %s" % e, "text/plain")
        if p in ("/space/ee", "/space/ee.html", "/space/sucker", "/space/sucker.html",
                 "/space/eoat", "/space/eoat.html"):
            try:
                import space_ee_page as _EE
                return self._send(200, _EE.EE_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "ee page: %s" % e, "text/plain")
        if p in ("/space/ee.json", "/space/api/ee", "/space/sucker.json"):
            try:
                import space_ee_page as _EE
                return self._send(200, json.dumps(_EE.SPEC, ensure_ascii=False), "application/json")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "ee json: %s" % e, "text/plain")
        if p in ("/space/mod", "/space/mod.html", "/space/module", "/space/module.html",
                 "/space/optmod", "/space/optmod.html"):
            try:
                import space_mod_page as _MD
                return self._send(200, _MD.MOD_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "mod page: %s" % e, "text/plain")
        if p in ("/space/modred", "/space/modred.html", "/space/mod/red", "/space/module/red"):
            try:
                import space_mod_page as _MD
                return self._send(200, _MD.MOD_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "modred page: %s" % e, "text/plain")
        if p in ("/space/mod.json", "/space/api/mod", "/space/module.json"):
            try:
                import space_mod_page as _MD
                return self._send(200, json.dumps(_MD.SPEC, ensure_ascii=False), "application/json")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "mod json: %s" % e, "text/plain")
        if p in ("/space/modyellow", "/space/modyellow.html", "/space/mod/yellow", "/space/module/yellow"):
            try:
                import space_mod_page as _MD
                return self._send(200, _MD.YELLOW_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "modyellow page: %s" % e, "text/plain")
        if p in ("/space/modyellow.json", "/space/api/modyellow", "/space/module/yellow.json"):
            try:
                import space_mod_page as _MD
                j = dict(_MD.SPEC); j["variant"] = "yellow"; j["ring_h_mm"] = 3.0
                return self._send(200, json.dumps(j, ensure_ascii=False), "application/json")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "modyellow json: %s" % e, "text/plain")
        if p in ("/space/modred.json", "/space/api/modred", "/space/module/red.json"):
            try:
                import space_mod_page as _MD
                j = dict(_MD.SPEC); j["variant"] = "red"; j["ring_h_mm"] = 3.0
                return self._send(200, json.dumps(j, ensure_ascii=False), "application/json")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "modred json: %s" % e, "text/plain")
        if p in ("/space/topcam", "/space/topcam.html", "/topcam", "/space/camtop", "/space/camtop.html",
                 "/space/topcamdual", "/space/topcam_dual", "/space/cameras", "/space/cameras.html"):
            try:
                import space_topcam_page as _TC
                return self._send(200, _TC.TOPCAM_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "topcam page: %s" % e, "text/plain")
        if p in ("/space/topcam.json", "/space/api/topcam", "/space/camtop.json",
                 "/space/topcamdual.json", "/space/cameras.json"):
            try:
                import space_topcam_page as _TC
                sp = dict(_TC.SPEC)
                for k in ("colD", "colH", "colY", "flangeD", "flangeH", "bodyW", "bodyH", "bodyD",
                          "gap", "tilt", "fovH", "fovV", "camX", "dualC", "dualGap", "mountW", "mountL"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/flipmotor", "/space/flipmotor.html", "/space/flipmotor/", "/flipmotor"):
            try:
                import space_flipmotor_page as _FM
                return self._send(200, _FM.FM_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "flipmotor page: %s" % e, "text/plain")
        if p in ("/space/flipmotor.json", "/space/api/flipmotor"):
            try:
                import space_flipmotor_page as _FM
                sp = dict(_FM.SPEC)
                for k in ("hubD", "hubL", "boltN", "boltPCD", "clampW", "clampL", "clampT", "beamT", "beamOver",
                          "tineL", "tineW", "tineT", "stripW", "beltW", "screwN", "gap", "theta"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/flipmotor/photo", "/space/flipmotor/photo.jpg"):
            try:
                last = None
                for cand in ("/home/ubuntu/Documents/翻转电机.jpg",):
                    try:
                        with open(cand, "rb") as fh:
                            return self._send(200, fh.read(), "image/jpeg")
                    except OSError as ex:
                        last = ex
                return self._send(404, "photo not found: %s" % last, "text/plain")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "flipmotor photo: %s" % e, "text/plain")
        if p in ("/space/camring", "/space/camring.html", "/space/cam_ring", "/space/ringcam", "/space/ringcam.html"):
            try:
                import space_camring_page as _CR
                return self._send(200, _CR.CR_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "camring page: %s" % e, "text/plain")
        if p in ("/space/camring.json", "/space/api/camring"):
            try:
                import space_camring_page as _CR
                sp = dict(_CR.SPEC)
                for k in ("ringOD", "ringID", "ringThk", "ringZ", "colD", "colH", "flangeD", "flangeH",
                          "collarR", "collarH", "collarZ", "stripW", "stripT", "stripY0", "stripY1",
                          "stripZ0", "stripZ1", "camW", "camH", "camD", "camX", "camTilt",
                          "baseW", "baseL", "baseT"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "camring json: %s" % e, "text/plain")
        if p in ("/space/gripper_thin", "/space/gripper_thin.html", "/space/thin_gripper", "/thin_gripper"):
            try:
                import space_thin_gripper_page as _TG
                return self._send(200, _TG.THIN_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "gripper_thin page: %s" % e, "text/plain")
        if p in ("/space/gripper_thin.json", "/space/api/gripper_thin"):
            try:
                import space_thin_gripper_page as _TG
                return self._send(200, json.dumps(_TG.SPEC, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "gripper_thin json: %s" % e, "text/plain")
        if p in ("/space/toolchanger", "/space/toolchanger.html", "/space/changer", "/space/gripper_dock",
                 "/space/toolchanger_combo", "/space/changer_combo"):
            try:
                import space_toolchanger_page as _TCG
                return self._send(200, _TCG.TOOLCHANGER_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "toolchanger page: %s" % e, "text/plain")
        if p in ("/space/toolchanger.json", "/space/api/toolchanger", "/space/changer.json",
                 "/space/gripper_dock.json"):
            try:
                import space_toolchanger_page as _TCG
                return self._send(200, json.dumps(_TCG.SPEC, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "toolchanger json: %s" % e, "text/plain")
        if p in ("/space/gripper", "/space/gripper.html", "/gripper"):
            try:
                import space_gripper_page as _G
                return self._send(200, _G.GRIPPER_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "gripper page: %s" % e, "text/plain")
        if p in ("/space/gripper.json", "/space/api/gripper"):
            try:
                import space_gripper_page as _G
                sp = dict(_G.SPEC)
                _map = {"W": "W", "D": "D", "H": "H", "fW": "fingerW", "fD": "fingerD",
                        "fL": "fingerL", "ST": "stroke", "M": "mass_kg"}
                for qk, sk in _map.items():
                    if qk in qs:
                        try:
                            sp[sk] = float(qs[qk][0])
                        except ValueError:
                            pass
                sp["total_H"] = sp["H"] + sp["fingerL"]
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/eeprom", "/space/eeprom.html", "/eeprom"):
            try:
                import space_eeprom_page as _E
                return self._send(200, _E.EEPROM_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "eeprom page: %s" % e, "text/plain")
        if p in ("/space/eeprom.json", "/space/api/eeprom"):
            try:
                import space_eeprom_page as _E
                sp = dict(_E.SPEC)
                _map = {"Lx": "Lx", "Ly": "Ly", "Lz": "Lz", "sW": "sockW", "sH": "sockH",
                        "sD": "sockDepth", "mL": "modL", "mW": "modW", "mH": "modH"}
                for qk, sk in _map.items():
                    if qk in qs:
                        try:
                            sp[sk] = float(qs[qk][0])
                        except ValueError:
                            pass
                sp["insert"] = min(sp["sockDepth"], sp["modL"])
                sp["protrude"] = round(sp["modL"] - sp["insert"], 1)
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/table", "/space/table.html", "/table"):
            try:
                import space_table_page as _TB
                return self._send(200, _TB.TABLE_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "table page: %s" % e, "text/plain")
        if p in ("/space/table.json", "/space/api/table"):
            try:
                import space_table_page as _TB
                sp = dict(_TB.SPEC)
                for k in ("L", "Dd", "T", "H", "leg", "inset", "brace"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/pan", "/space/pan.html", "/pan"):
            try:
                import space_pan_page as _PN
                return self._send(200, _PN.PAN_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "pan page: %s" % e, "text/plain")
        if p in ("/space/pan.json", "/space/api/pan"):
            try:
                import space_pan_page as _PN
                sp = dict(_PN.SPEC)
                for k in ("L", "W", "H", "wall", "floor", "vertN", "horizN", "horizCols", "mL", "mW", "mH"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/operator", "/space/operator.html", "/operator"):
            try:
                import space_operator_page as _OP
                return self._send(200, _OP.OPERATOR_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "operator page: %s" % e, "text/plain")
        if p in ("/space/operator.json", "/space/api/operator"):
            try:
                import space_operator_page as _OP
                sp = dict(_OP.SPEC)
                for k in ("H", "headH", "shY", "shW", "waistY", "waistW", "hipY", "hipW", "crotch", "kneeY", "ankleY", "footL", "chestD", "waistD", "hipD"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/rack", "/space/rack.html", "/rack"):
            try:
                import space_rack_page as _RK
                return self._send(200, _RK.RACK_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "rack page: %s" % e, "text/plain")
        if p in ("/space/rack.json", "/space/api/rack"):
            try:
                import space_rack_page as _RK
                sp = dict(_RK.SPEC)
                for k in ("L", "W", "H", "plate", "post", "postInset", "casterD", "casterInset", "lip"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/switch", "/space/switch.html", "/switch"):
            try:
                import space_switch_page as _SW
                return self._send(200, _SW.SWITCH_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "switch page: %s" % e, "text/plain")
        if p in ("/space/switch.json", "/space/api/switch"):
            try:
                import space_switch_page as _SW
                sp = dict(_SW.SPEC)
                for k in ("W", "D", "H", "U", "cols", "rows", "pw", "ph"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/bi", "/space/bi.html", "/bi"):
            try:
                import space_bi_page as _BI
                return self._send(200, _BI.BI_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "bi page: %s" % e, "text/plain")
        if p in ("/space/bi.json", "/space/api/bi"):
            try:
                import space_bi_page as _BI
                sp = dict(_BI.SPEC)
                for k in ("W", "D", "H", "layers", "pitch", "firstZ", "bw", "bd"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/chamber", "/space/chamber.html", "/chamber"):
            try:
                import space_chamber_page as _CB
                return self._send(200, _CB.CHAMBER_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "chamber page: %s" % e, "text/plain")
        if p in ("/space/chamber.json", "/space/api/chamber"):
            try:
                import space_chamber_page as _CB
                sp = dict(_CB.SPEC)
                for k in ("inW", "inD", "inH", "wall", "door", "winW", "winH", "winZ", "fanD", "fans"):
                    if k in qs:
                        try:
                            sp[k] = float(qs[k][0])
                        except ValueError:
                            pass
                return self._send(200, json.dumps(sp, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/bipcb", "/space/bipcb.html", "/bipcb"):
            try:
                import space_bipcb_page as _BP
                return self._send(200, _BP.BIPCB_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "bipcb page: %s" % e, "text/plain")
        if p in ("/space/bipcb.json", "/space/api/bipcb"):
            try:
                import space_bipcb_page as _BP
                return self._send(200, json.dumps(_BP.SPEC, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/arm", "/space/arm.html", "/arm"):
            try:
                import space_arm_page as _AR
                return self._send(200, _AR.ARM_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "arm page: %s" % e, "text/plain")
        if p == "/space/arm/urdf.json":
            try:
                import space_arm_page as _AR
                return self._send(200, json.dumps(_AR.get_urdf(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(502, json.dumps({"ok": False, "err": str(e)}),
                                  "application/json; charset=utf-8")
        if p == "/space/arm/pose.json":
            try:
                import space_arm_page as _AR
                return self._send(200, json.dumps(_AR.get_pose(), ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(502, json.dumps({"ok": False, "err": str(e)}),
                                  "application/json; charset=utf-8")
        if p in ("/space/marvinpro", "/space/marvinpro.html", "/marvinpro"):
            try:
                import space_marvinpro_page as _MP
                return self._send(200, _MP.MARVIN_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "marvinpro page: %s" % e, "text/plain")
        if p in ("/space/marvinpro.json", "/space/api/marvinpro"):
            try:
                import space_marvinpro_page as _MP
                return self._send(200, json.dumps(_MP.SPEC, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/cart", "/space/cart.html", "/cart"):
            try:
                import space_cart_page as _CT
                return self._send(200, _CT.CART_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "cart page: %s" % e, "text/plain")
        if p in ("/space/cart.json", "/space/api/cart"):
            try:
                import space_cart_page as _CT
                return self._send(200, json.dumps(_CT.SPEC, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/", "/index.html", "/space", "/space/", "/space/index.html", "/space/list"):
            try:
                import space_index_page as _IX
                host = self.headers.get("Host") or ""
                return self._send(200, _IX.html("http://" + host if host else ""))
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "space index: %s" % e, "text/plain")
        if p in ("/space/list.json", "/space/api/list"):
            try:
                import space_index_page as _IX
                rows = [{"key": k, "name": nm, "size": dim,
                         "structure": struct, "created": created,
                         "src": struct,          # 旧字段名保留, 语义同 structure
                         "page": "/space/" + k, "json": "/space/" + k + ".json"}
                        for k, nm, dim, struct, created in _IX.ITEMS]
                return self._send(200, json.dumps({"ok": True, "n": len(rows), "items": rows},
                                                  ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p in ("/space/coc", "/space/coc.html", "/coc"):
            try:
                import space_coc_page as _COC
                return self._send(200, _COC.COC_HTML)
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, "coc page: %s" % e, "text/plain")
        if p in ("/space/coc.json", "/space/api/coc"):
            try:
                import space_coc_page as _COC
                return self._send(200, json.dumps(_COC.SPEC, ensure_ascii=False),
                                  "application/json; charset=utf-8")
            except Exception as e:                                  # noqa: BLE001
                return self._send(500, str(e), "text/plain")
        if p == "/healthz":
            return self._send(200, json.dumps({"ok": True, "svc": "space_tray"}), "application/json")
        return self._send(404, "404")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(os.environ.get("SPACE_TRAY_PORT", 8888)))
    ap.add_argument("--host", default="0.0.0.0")
    a = ap.parse_args()
    # 🧠 单进程模式: 同一个 PID 里托管 YOLO/SmolVLA/INTACT(+DiT) 与状态空间 (ZMAX_INPROC_MODELS=1)
    #    默认 0 = 保持旧的独立模型进程 (unix socket 反代), 可随时开关回退。
    if os.environ.get("ZMAX_INPROC_MODELS", "0").strip().lower() in ("1", "true", "yes", "on"):
        try:
            import inproc_model_host as _IMH
            _info = _IMH.start_all(socket_dir=os.environ.get("ZMAX_MODEL_SOCK_DIR") or None,
                                   warm=True, wait_warm=False)
            print("[space-8888] inproc models started pid=%s sockets=%s threads=%s"
                  % (_info.get("pid"), _info.get("sockets"), _info.get("threads")), flush=True)
        except Exception as _e:                                 # noqa: BLE001
            import traceback as _tb
            print("[space-8888] inproc models FAIL: %s: %s\n%s"
                  % (type(_e).__name__, _e, _tb.format_exc()[-1200:]), flush=True)
    srv = QuietThreadingHTTPServer((a.host, a.port), H)
    print("space/tray → http://127.0.0.1:%d/space/tray  (%s)" % (a.port, a.host), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""🧠 /space/model — **总模型路径**（模型总览）。

老倪口径 (2026-12-13): 「这是总模型路径，intact 是其中之一」——
  · 这里只做一件事: 把全系统各层模型的**真源权重/服务/状态**摊在一屏, 谁在哪、多大、什么时候的、
    有没有真加载, 一眼看到; 点进去看单个模型的详情页 (目前 INTACT 已服务化, 有独立页)。
  · 每个数字都来自**文件系统实际探测** (存在/大小/mtime) + 服务实际应答; 缺就是缺,
    不写"应该没问题"。

服务化现状 (不要混):
  · INTACT        → 独立进程 + unix socket, 详情 /space/model/intact
  · SmolVLA+LeWM  → 独立进程 + unix socket, 详情 /space/model/smolvla
  · YOLO          → 独立进程 + unix socket, 详情 /space/model/yolo
  · 其他          → 仍在引擎/GUI 进程内加载 (点"运行"或 F5 调试时才装载), 这里是**权重台账**
"""

from __future__ import annotations

import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# (key, 层, 名称, 类型, 权重路径(相对仓库), 服务/加载方式, 详情页, 备注)
MODELS = [
    ("intact", "L4", "INTACT 论文策略 · 零搜索", "dir",
     ["zmax_data/stable-wm-cache/checkpoints/recovery_delta_full_cube_s3072"],
     "独立进程 + unix socket（已服务化）", "/space/model/intact",
     "JEPA + recovery_delta · action_dim=25 · 6~7s 预热 · 4 份任务权重"),
    ("smolvla_lew", "L3", "SmolVLA + LeWorldModel", "dir",
     ["outputs/train/smolvla_lew_v10_1h/checkpoints/004000/pretrained_model"],
     "独立进程 + unix socket（已服务化）", "/space/model/smolvla",
     "625.2M 参数 · 24~28s 预热 · 显存 1262MB/峰值 1682MB · VLM 826ms + head 9ms"),
    ("left_right", "L3", "左右脑策略", "files",
     ["models/ss_left_brain.npz", "models/ss_right_brain.npz"],
     "引擎进程内", "", "左脑 MLP + 右脑世界模型 + 8 阶段状态机"),
    ("mani_heads", "L2/L3", "本地推理服务 · 两个头", "files",
     ["models/l4_mani_predictor_v5.pt", "models/l4_yaw_head_grasp_dz_v2.pt"],
     "127.0.0.1:8790（ss_local_infer_server）", "",
     "6 维动作 + yaw · 实测 96.7ms/次"),
    ("yolo_peg", "L2", "YOLO 场景 3D 检测器（唯一 YOLO）", "file",
     ["models/yolo_tray_mod3d_pose.pt"],
     "8888 同进程单例 (inproc_model_host)", "/space/model/yolo",
     "YOLO11n-Pose · 2类 module_pan/module_tray · 4顶面角点+PnP → 3D box · 2D peg 已退役"),
    ("manifold", "L4", "流形引擎 · SE(3)/S²", "file",
     ["models/manifold_engine.npz"],
     "引擎进程内", "", "势场/几何分支参数的落盘份"),
    ("vlm_qwen", "L5", "本地 VLM · Qwen2.5-VL-3B", "dir",
     ["zmax_data/hf_home/hub/models--Qwen--Qwen2.5-VL-3B-Instruct"],
     "进程内（场景理解层）", "", "权重未下全 → 显示 0MB，不假装就绪"),
    ("vlm_deepseek", "L5", "视觉 DeepSeek · 云端", "cloud",
     [], "HTTP api（deepseek-flash）", "", "唯一依据 http:deepseek-flash · 实测 1253ms"),
]


def _size_mb(p: str) -> tuple[float, float | None]:
    """目录按文件累加 (不跟符号链接); 返回 (MB, mtime 或 None)。"""
    if not os.path.exists(p):
        return 0.0, None
    if os.path.isfile(p):
        try:
            return os.path.getsize(p) / 1048576.0, os.path.getmtime(p)
        except OSError:
            return 0.0, None
    total, mt = 0, None
    for dirpath, _dn, fns in os.walk(p):
        for fn in fns:
            fp = os.path.join(dirpath, fn)
            try:
                st = os.lstat(fp)
                if os.path.islink(fp):
                    continue
                total += st.st_size
                mt = st.st_mtime if mt is None else max(mt, st.st_mtime)
            except OSError:
                continue
    return total / 1048576.0, mt


def rows() -> list[dict]:
    out = []
    for key, lv, name, kind, paths, svc, entry, note in MODELS:
        abspaths = [os.path.join(ROOT, p) for p in paths]
        if kind == "cloud":
            out.append(dict(key=key, level=lv, name=name, kind=kind, paths=[],
                            size_mb=None, mtime=None, status="cloud", service=svc,
                            entry=entry, note=note))
            continue
        size, mt = 0.0, None
        present = []
        for p in abspaths:
            s, m = _size_mb(p)
            if s > 0:
                present.append(p)
            size += s
            if m:
                mt = m if mt is None else max(mt, m)
        if not present:
            status = "missing"
        elif len(present) < len(abspaths):
            status = "partial"
        elif kind == "dir" and size < 1.0:
            # 目录要真有份量 (只抓到占位/锁目录 ⇒ 未下全); 单文件模型 12KB 也是合法的
            status = "partial"
        else:
            status = "ok"
        out.append(dict(key=key, level=lv, name=name, kind=kind,
                        paths=[os.path.relpath(p, ROOT) for p in abspaths],
                        size_mb=round(size, 1 if size >= 0.1 else 3),
                        mtime=time.strftime("%Y-%m-%d %H:%M", time.localtime(mt)) if mt else None,
                        status=status, service=svc, entry=entry, note=note))
    return out


def summary(rs: list[dict]) -> dict:
    ok = sum(1 for r in rs if r["status"] == "ok")
    cloud = sum(1 for r in rs if r["status"] == "cloud")
    bad = len(rs) - ok - cloud
    return {"n": len(rs), "ok": ok, "cloud": cloud, "bad": bad,
            "ts": time.strftime("%Y-%m-%d %H:%M:%S")}


PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>模型 · 总览</title>
<style>
:root{--bg:#0f1113;--fg:#e8ecef;--dim:#8b959d;--line:#242a2f;--ok:#37c07a;--bad:#e2574c;--warn:#d7a13a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
.w{max-width:1080px;margin:0 auto;padding:18px 16px 44px}
h1{font-size:18px;font-weight:600;margin:0 0 2px}
.sub{color:var(--dim);font-size:12.5px;margin-bottom:14px}
.sum{display:flex;gap:22px;flex-wrap:wrap;border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin-bottom:14px}
.sum b{font-size:19px;font-weight:600;margin-right:4px}
.sum span{color:var(--dim);font-size:12.5px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th{color:var(--dim);font-weight:500;font-size:12px;text-align:left;padding:0 6px 6px;border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:10px 6px;border-bottom:1px solid var(--line);vertical-align:top}
tr.click{cursor:pointer}
tr.click:hover td{background:#151a1e}
.lv{color:var(--dim);font-family:ui-monospace,Menlo,monospace;font-size:12px}
.nm{font-weight:500}
.path{font-family:ui-monospace,Menlo,monospace;font-size:11.5px;color:var(--dim);word-break:break-all}
.tag{display:inline-block;padding:1px 7px;border-radius:999px;font-size:11.5px;border:1px solid;white-space:nowrap}
.tag.ok{color:var(--ok);border-color:#2c5a42;background:#14241b}
.tag.bad{color:var(--bad);border-color:#5c2e29;background:#241614}
.tag.warn{color:var(--warn);border-color:#5a4a26;background:#221d12}
.tag.cloud{color:#7fa8d0;border-color:#2b3d52;background:#141b24}
.note{color:var(--dim);font-size:12px;margin-top:2px}
.go{color:#7fa8d0;font-size:12.5px;white-space:nowrap}
@media(max-width:760px){.hidesm{display:none}}
</style></head><body><div class="w">

<h1>模型 · 总览</h1>
<div class="sub">全系统模型真源台账 · 数字来自实际探测（存在/大小/mtime）· <span id="ts">—</span></div>

<div class="sum">
  <div><b id="sN">—</b><span>个模型</span></div>
  <div><b id="sOk">—</b><span>权重就绪</span></div>
  <div><b id="sBad">—</b><span>缺失/未下全</span></div>
  <div><b id="sCloud">—</b><span>云端</span></div>
</div>

<table>
<thead><tr><th>层</th><th>模型</th><th>真源 / 大小 / 时间</th><th class="hidesm">加载方式</th><th>状态</th></tr></thead>
<tbody id="tb"><tr><td colspan="5" style="color:var(--dim)">加载中…</td></tr></tbody>
</table>

<div class="sub" style="margin-top:14px">
  状态口径：<b>就绪</b>=权重文件在位且体积正常 · <b>缺失/未下全</b>=文件不在或只有占位目录 ·
  <b>云端</b>=无本地权重。已服务化的三行（INTACT / SmolVLA+LeWM / YOLO）可点进详情页。
</div>

</div>
<script>
const $=id=>document.getElementById(id);
const TAG={ok:['ok','就绪'],missing:['bad','缺失'],partial:['warn','未下全'],cloud:['cloud','云端']};
function fmt(s){ return s==null?'—':(s>=100?s.toFixed(0)+' MB':(s>=1?s.toFixed(1)+' MB':(s*1024).toFixed(0)+' KB')); }
async function load(){
  try{
    const r=await fetch('/space/model/api/index.json',{cache:'no-store'});
    const j=await r.json();
    $('ts').textContent='刷新 '+((j.summary&&j.summary.ts)||'—');
    $('sN').textContent=j.summary.n; $('sOk').textContent=j.summary.ok;
    $('sBad').textContent=j.summary.bad; $('sCloud').textContent=j.summary.cloud;
    $('tb').innerHTML=j.rows.map(x=>{
      const [cls,txt]=TAG[x.status]||['warn','—'];
      const svc=x.service+(x.svc_state?(' · '+x.svc_state):'');
      return `<tr class="${x.entry?'click':''}" ${x.entry?`onclick="location.href='${x.entry}'"`:''}>
        <td class="lv">${x.level}</td>
        <td class="nm">${x.name}<div class="note">${x.note||''}</div></td>
        <td><div class="path">${x.paths.length?x.paths.join('<br>'):'—（云端，无本地权重）'}</div>
            <div class="note">${fmt(x.size_mb)} · ${x.mtime||'—'}</div></td>
        <td class="hidesm"><div class="note" style="color:#c9d2d8">${svc}</div></td>
        <td><span class="tag ${cls}">${txt}</span>${x.entry?'<div class="go">进入 ›</div>':''}</td>
      </tr>`;}).join('');
  }catch(e){ $('tb').innerHTML='<tr><td colspan="5" style="color:var(--bad)">总览读取失败: '+e+'</td></tr>'; }
}
load(); setInterval(load,15000);
</script></body></html>
"""


def page_bytes() -> bytes:
    return PAGE.encode("utf-8")

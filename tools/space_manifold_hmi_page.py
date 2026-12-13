# -*- coding: utf-8 -*-
"""流形 6 窗 HMI —— 把 11D 拆成 5 个子空间 + 总能量 V 同时展示

  R³  3D 物理沙盘      (iframe 复用 /space/tray/scene)
  S³  姿态流形球       四元数虚部 → 球面上的点 (翻转时沿极轴滑动)
  F³  力觉示波器       势场斥力 Fx/Fy/Fz  ← 几何计算, 不是传感器 (页面上标注)
  T¹  节拍时间轴       逐步甘特 + 当前游标 + UPH
  C¹  代价仪表盘       V_total 归一化指针 (绿/黄/红区)
  V   总能量曲线       V = V_R3 + V_S3 + V_F + V_T + V_C

数据口径 (每块都标来源):
  位置/时间/阶段   plan.json 真值 (74 步, 每步 wps + t_s + rot_deg)
  距离 d_min        到全部 432 个模块盒面的最小距离 (Minkowski: 盒半尺寸)
  F³                势场斥力 k*(1-d/env), 上限 ±18N —— 与 manifold11d 同一势函数形式
  S³                plan 的 rot_deg (0/180°) 构造四元数, 取虚部方向投影到球面
  T¹                plan 的累计 t_s
  全部是 npy 预计算, 客户端只播放; 以后接真机遥测就把 series.json 换掉

单独开窗口: /space/tray/hmi/manifold?only=att|force|time|cost|v|3d
"""
from __future__ import annotations

import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _scene() -> dict:
    import space_tray_scene_page as TS
    return TS.scene_payload()


def _plan() -> dict:
    import space_tray_scene_page as TS
    return TS.plan_payload()


_CACHE: dict = {}


def series_payload(fps: float = 5.0, side: str = "R", env_mm: float = 20.0,
                   gate_mm: float = 5.0) -> dict:
    """把整轮计划采样成流形诊断序列 (t / xyz / d_min / F / 5 个能量项 + 总和)"""
    key = (round(fps, 2), side, env_mm, gate_mm)
    if key in _CACHE:
        return _CACHE[key]

    d = _scene()
    pl = _plan()
    md = d["module"]
    h = np.array([md["L"] / 2.0, md["W"] / 2.0, md["H"] / 2.0], float)
    mods = (d.get("pan") or {}).get("mods") or []
    C = np.asarray([m["xyz"] for m in mods], float) if mods else np.zeros((0, 3))
    ids = [m.get("id") for m in mods]

    sd = next((s for s in (pl.get("sides") or []) if s.get("side") == side), None)
    if not sd or not sd.get("ok"):
        return {"ok": False, "err": "no side %s" % side}

    speed = float(sd.get("speed_mm_s") or 350.0)
    speed_pan = float(sd.get("speed_pan_mm_s") or 800.0)
    up_mm = float(sd.get("up_mm") or 50.0)

    T, XYZ, STEP, PHASE, DMIN, FMAG, FX, FY, FZ = [], [], [], [], [], [], [], [], []
    VR3, VF, VS3, VT, VC, VTOT = [], [], [], [], [], []
    t0 = 0.0
    gantt = []
    for k, st in enumerate(sd.get("steps") or []):
        t_s = float(st.get("t_s") or 0.0)
        wps = st.get("wps") or []
        if not wps:
            continue
        P = np.asarray([w["xyz"] for w in wps], float)
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        L = float(cum[-1]) or 1e-6
        v = speed_pan if st.get("kind") in ("pan", "tray") else speed
        n = max(3, int(round(t_s * fps)))
        # 不搬件的那几步不算"手上有货", 距离口径不变
        for i in range(n):
            u = i / float(n - 1)
            s = u * L
            j = int(np.searchsorted(cum, s, side="right") - 1)
            j = max(0, min(len(seg) - 1, j))
            f = 0.0 if seg[j] <= 1e-9 else (s - cum[j]) / seg[j]
            xyz = P[j] + (P[j + 1] - P[j]) * f
            # 距全部模块盒面的最小距离 (被搬的那件排除)
            if len(C):
                dd = np.abs(C - xyz[None, :]) - h[None, :]
                surf = np.linalg.norm(np.maximum(dd, 0.0), axis=1)
                inside = np.all(dd < 0, axis=1)
                # 被搬的东西不能算障碍: mod 步排除那一件; 盘步排除整盘 (盘里的件跟着盘走)
                keep = np.ones(len(C), bool)
                if st.get("mod_id") in ids:
                    keep[ids.index(st["mod_id"])] = False
                pid = st.get("pan_id")
                if pid:
                    for q, mid in enumerate(ids):
                        if mid and pid in mid:
                            keep[q] = False
                surf = np.where(keep, surf, 1e9)
                inside_surf = np.where(inside & keep, 0.0, surf)
                i_min = int(np.argmin(inside_surf))
                dmin = float(inside_surf[i_min])
                nrm = xyz - C[i_min]
            else:
                dmin, nrm = 1e9, np.zeros(3)
            # 势场斥力 (与 manifold11d 同形式): 进包络才有力
            # 力栅栏用 5mm 接触包络 (设计包络 20mm 是给臂/夹具的; 盘内件间距本来只有 2mm,
            # 用 20mm 算斥力会全程饱和, 没有诊断价值)
            f_mag = 0.0 if dmin >= gate_mm else min(18.0, 18.0 * (1.0 - dmin / gate_mm))
            nv = np.linalg.norm(nrm)
            fn = (nrm / nv) * f_mag if nv > 1e-9 else np.zeros(3)

            vr3 = max(0.0, 1.0 - dmin / env_mm) ** 2
            vf = abs(f_mag) / 18.0
            rot = abs(float(st.get("rot_deg") or 0.0))
            vs3 = min(1.0, (rot % 360.0) / 180.0) * 0.35          # 需要翻转的姿态代价
            vt = 0.0
            vc = 0.0
            vtot = 0.5 * vr3 + 0.3 * vf + 0.15 * vs3

            T.append(t0 + u * t_s); XYZ.append(xyz.tolist()); STEP.append(k); PHASE.append(st.get("phase") or "")
            DMIN.append(dmin); FMAG.append(f_mag)
            FX.append(float(fn[0])); FY.append(float(fn[1])); FZ.append(float(fn[2]))
            VR3.append(vr3); VF.append(vf); VS3.append(vs3); VT.append(vt); VC.append(vc); VTOT.append(vtot)
        _wp = [w.get("xyz") for w in wps]
        _goal = _wp[4] if (st.get("kind") == "mod" and len(_wp) > 4) else _wp[-1]
        gantt.append({"k": k, "kind": st.get("kind"), "phase": st.get("phase"), "what": st.get("what"),
                      "t0": round(t0, 3), "t1": round(t0 + t_s, 3), "t_s": round(t_s, 3),
                      "rot_deg": st.get("rot_deg"),
                      "start": [round(float(v), 1) for v in _wp[0]],
                      "goal": [round(float(v), 1) for v in _goal]})
        t0 += t_s

    n_mod = int(sd.get("n_mod") or 0)
    # ---- 俯视势场图所需: 障碍(模块盒) + 场地矩形(桌/车/架/盘) + 视窗
    obs, rects = [], []
    for m in mods:
        obs.append([round(float(m["xyz"][0]), 1), round(float(m["xyz"][1]), 1),
                    round(md["L"] / 2.0, 1), round(md["W"] / 2.0, 1)])
    def _rect(o, sp, kind):
        if not o or not sp:
            return
        sz = o.get("size_mm") or []
        L = W = None
        if sz and sz[0] and len(sz) > 1 and sz[1]:
            L, W = float(sz[0]), float(sz[1])
        elif sp.get("L") and sp.get("W"):
            L, W = float(sp["L"]), float(sp["W"])
        elif kind == "tray":
            L, W = 545.0, 380.0          # space/tray SPEC (MOD30): 545×380
        if L is None:
            return
        pos = o.get("pos_mm") or []
        many = pos and isinstance(pos[0], (list, tuple))
        for pq in (pos if many else [pos]):
            if not pq or len(pq) < 2:
                continue
            rects.append({"x": round(float(pq[0]), 1), "y": round(float(pq[1]), 1),
                          "w": round(L, 1), "d": round(W, 1), "kind": kind})
    _rect(d.get("table"), (d.get("table") or {}).get("spec"), "table")
    _rect(d.get("cart"), (d.get("cart") or {}).get("spec"), "cart")
    _rect(d.get("tray"), (d.get("tray") or {}).get("spec"), "tray")
    for rk in (d.get("racks") or {}).values():
        _rect(rk, (rk or {}).get("spec"), "rack")
    # 方盘轮廓: 按盘内 12 个模块的实际包络定朝向。orient='V' 时模块沿 Y 排,
    # 盘的长边(315)在 Y —— 直接拿 spec L 当 X 会把框画成 315×230, 沿 Y 比 12 个模块还小。
    _pp = (d.get("pan") or {})
    _ps = _pp.get("spec") or {}
    _pl, _pw = float(_ps.get("L") or 315.0), float(_ps.get("W") or 230.0)
    _pg = {}
    for _m in (mods or []):
        _pg.setdefault(tuple(_m.get("pan") or []), []).append(_m["xyz"])
    for _key, _pts in _pg.items():
        _xs2 = [q[0] for q in _pts]
        _ys2 = [q[1] for q in _pts]
        _sx, _sy = max(_xs2) - min(_xs2), max(_ys2) - min(_ys2)
        _w, _d = (_pw, _pl) if _sy >= _sx else (_pl, _pw)
        rects.append({"x": round((max(_xs2) + min(_xs2)) / 2.0, 1),
                      "y": round((max(_ys2) + min(_ys2)) / 2.0, 1),
                      "w": round(max(_w, _sx + 10.0), 1), "d": round(max(_d, _sy + 10.0), 1),
                      "kind": "pan"})
    # tray 槽位: spec nX×nY, 槽心按 Lx/nX, Ly/nY 排, 槽尺寸 = 模块外形 mX×mY
    _ts = (d.get("tray") or {}).get("spec") or {}
    if _ts.get("nX") and _ts.get("nY"):
        _Lx, _Ly = float(_ts["Lx"]), float(_ts["Ly"])
        _nx, _ny = int(_ts["nX"]), int(_ts["nY"])
        _mx, _my = float(_ts.get("mX") or 149.7), float(_ts.get("mY") or 22.58)
        for _st in ((d.get("tray") or {}).get("stacks") or []):
            _px, _py = float(_st["pos"][0]), float(_st["pos"][1])
            for _i in range(_nx):
                for _j in range(_ny):
                    rects.append({"x": round(_px + (_i - (_nx - 1) / 2.0) * (_Lx / _nx), 1),
                                  "y": round(_py + (_j - (_ny - 1) / 2.0) * (_Ly / _ny), 1),
                                  "w": round(_mx, 1), "d": round(_my, 1),
                                  "kind": "slot", "tray": _st.get("ids", ["?"])[0]})
    _xs = [o[0] for o in obs] + [g["goal"][0] for g in gantt] + [g["start"][0] for g in gantt]
    _ys = [o[1] for o in obs] + [g["goal"][1] for g in gantt] + [g["start"][1] for g in gantt]
    world = {"x0": round(min(_xs) - 80, 1), "x1": round(max(_xs) + 80, 1),
             "y0": round(min(_ys) - 80, 1), "y1": round(max(_ys) + 80, 1)}
    # 固定视窗: 只取 桌/方盘/tray 三类轮廓 + 150mm 余量。播放时恒定, 视角不跳
    _fx, _fy = [], []
    _tb = next((r for r in rects if r["kind"] == "table"), None)
    for r in rects:
        if r["kind"] == "pan":
            # 架车上的方盘 (y 在桌面之外) 不进固定视窗, 否则视窗又被撑回全场
            if _tb and abs(r["y"] - _tb["y"]) > _tb["d"] / 2.0:
                continue
        if r["kind"] in ("table", "pan", "tray", "slot"):
            _fx += [r["x"] - r["w"] / 2.0, r["x"] + r["w"] / 2.0]
            _fy += [r["y"] - r["d"] / 2.0, r["y"] + r["d"] / 2.0]
    view = {"x0": round(max(world["x0"], min(_fx) - 150), 1), "x1": round(min(world["x1"], max(_fx) + 150), 1),
            "y0": round(max(world["y0"], min(_fy) - 150), 1), "y1": round(min(world["y1"], max(_fy) + 150), 1)}

    out = {
        "ok": True, "unit": "mm", "side": side, "fps": fps, "env_mm": env_mm, "gate_mm": gate_mm,
        "obstacles": obs, "geo": rects, "world": world, "view": view,
        "t_total_s": round(t0, 3), "n_steps": len(gantt), "n_mod": n_mod,
        "uph": round(3600.0 / (t0 / max(1, n_mod)), 1) if n_mod and t0 > 0 else None,
        "src": {
            "pos_time": "plan.json (74 步 wps + t_s)",
            "dmin": "到 432 个模块盒面的最小距离 (盒半尺寸 Minkowski)",
            "force": "势场斥力 18*(1-d/%.0fmm), 上限 18N —— 几何计算, 非力传感器" % gate_mm,
            "att": "plan rot_deg 构造四元数, 取虚部方向",
            "cost": "V = 0.5*V_R3 + 0.3*V_F + 0.15*V_S3 (+V_T +V_C 正常为 0)",
        },
        "gantt": gantt,
        "t": [round(x, 3) for x in T],
        "xyz": [[round(v, 1) for v in q] for q in XYZ],
        "step": STEP, "phase": PHASE,
        "dmin_mm": [round(x, 2) for x in DMIN],
        "f_n": [round(x, 2) for x in FMAG],
        "f_xyz": [[round(FX[i], 2), round(FY[i], 2), round(FZ[i], 2)] for i in range(len(T))],
        "v": {"R3": [round(x, 4) for x in VR3], "F": [round(x, 4) for x in VF],
              "S3": [round(x, 4) for x in VS3], "T": VT, "C": VC,
              "total": [round(x, 4) for x in VTOT]},
        "stats": {
            "dmin": round(float(min(DMIN)), 2) if DMIN else None,
            "f_peak": round(float(max(FMAG)), 2) if FMAG else None,
            "v_peak": round(float(max(VTOT)), 4) if VTOT else None,
            "v_mean": round(float(sum(VTOT) / len(VTOT)), 4) if VTOT else None,
        },
    }
    _CACHE[key] = out
    return out


HTML = r"""<!doctype html><html lang="zh-CN"><head>
<meta charset="utf-8"><title>流形 6 窗 · 摆盘工位</title>
<style>
:root{--bg:#0a0e13;--pn:#10161f;--ln:#1d2836;--tx:#dbe4ee;--tx2:#8494a5;
 --cy:#22d3ee;--gn:#34d399;--yl:#fbbf24;--rd:#f87171;--pu:#a78bfa;--or:#fb923c}
*{box-sizing:border-box}html,body{margin:0;height:100%;background:var(--bg);color:var(--tx);
 font:12px/1.45 "Noto Sans CJK SC","Microsoft YaHei",system-ui,sans-serif;overflow:hidden}
#wrap{height:100%;display:grid;gap:6px;padding:6px;
 grid-template-columns:1.5fr 1fr 1fr;
 grid-template-rows:30px 1.2fr 1fr 0.8fr;
 grid-template-areas:"hdr hdr hdr" "sand att cost" "sand force force" "time time v"}
#sand{grid-area:sand}#att{grid-area:att}#cost{grid-area:cost}
#force{grid-area:force}#time{grid-area:time}#vc{grid-area:v}
.pn{background:var(--pn);border:1px solid var(--ln);border-radius:8px;display:flex;flex-direction:column;overflow:hidden}
.pn h3{margin:0;padding:5px 9px;font-size:11px;font-weight:600;letter-spacing:.3px;
 border-bottom:1px solid var(--ln);display:flex;align-items:center;gap:6px;color:#b9c7d6}
.pn h3 .sub{font-weight:400;color:#63748a;font-size:10px}
.pn h3 .go{margin-left:auto;font-size:10px;color:#7c8fa3;text-decoration:none;border:1px solid var(--ln);
 border-radius:5px;padding:1px 6px}
.pn h3 .go:hover{color:var(--cy);border-color:#1d6b7f}
.pn .bd{flex:1;position:relative;min-height:0}
canvas{display:block;width:100%;height:100%}
#hdr{grid-area:hdr;display:flex;gap:10px;align-items:center;
 background:var(--pn);border:1px solid var(--ln);border-radius:8px;padding:0 10px;font-size:11px}
#hdr b{color:var(--cy)} #hdr .k{color:#8fa2b5}
#play{background:#12303a;border:1px solid #1d6b7f;color:#a5f3fc;border-radius:5px;padding:2px 9px;cursor:pointer}
#spd{background:#141c26;border:1px solid var(--ln);color:#cbd5e1;border-radius:5px;padding:2px 6px}
.only{display:none}
body.single #wrap{grid-template-columns:1fr;grid-template-rows:30px 1fr;grid-template-areas:"hdr" "one"}
body.single .pn{display:none}
body.single .pn.on{display:flex;grid-area:one!important}
</style></head><body>
<div id="wrap">
  <div id="hdr"><a href="/space/tray/hmi" style="color:#7c8fa3;text-decoration:none;border:1px solid var(--ln);border-radius:5px;padding:1px 6px">← HMI</a><b>流形 6 窗</b><span class="k">t</span><span id="tv">0.0s</span>
  <span class="k">步</span><span id="sv">–</span><span class="k">d_min</span><span id="dv">–</span>
  <span class="k">|F|</span><span id="fv">–</span><span class="k">V</span><span id="vv">–</span>
  <button id="play">暂停</button><select id="spd"><option value="1">×1</option><option value="4" selected>×4</option><option value="12">×12</option><option value="40">×40</option></select>
</div>
  <div class="pn" id="sand" data-p="3d"><h3>R³ 俯视势场图 <span class="sub">红圈=引力坑(目标) · 蓝块=排斥山(432 模块) · 线色=受力 · 轨迹为计划采样点</span>
    <a class="go" href="/space/tray/scene" target="_blank">3D 场景 ↗</a></h3><div class="bd"><canvas id="cField"></canvas></div></div>

  <div class="pn" id="att" data-p="att"><h3>S³ 姿态流形球 <span class="sub">四元数虚部 → 球面点</span><button id="bFlip" title="本轮计划没有翻转工序(rot 全 0°), 用演示看 180° 翻转在球面上怎么走" style="background:#1a2230;border:1px solid #2a3849;color:#93a4b8;border-radius:5px;padding:1px 6px;font-size:10px;cursor:pointer">演示 180°</button>
    <a class="go" href="?only=att" target="_blank">独立 ↗</a></h3><div class="bd"><canvas id="cAtt"></canvas></div></div>

  <div class="pn" id="cost" data-p="cost"><h3>C¹ 代价仪表盘 <span class="sub">V_total 归一化</span>
    <a class="go" href="?only=cost" target="_blank">独立 ↗</a></h3><div class="bd"><canvas id="cCost"></canvas></div></div>

  <div class="pn" id="force" data-p="force"><h3>F³ 力觉示波器 <span class="sub">势场斥力 Fx/Fy/Fz（几何计算，非传感器）</span>
    <a class="go" href="?only=force" target="_blank">独立 ↗</a></h3><div class="bd"><canvas id="cForce"></canvas></div></div>

  <div class="pn" id="time" data-p="time"><h3>T¹ 节拍时间轴 <span class="sub">74 步甘特 · 游标 · UPH</span>
    <a class="go" href="?only=time" target="_blank">独立 ↗</a></h3><div class="bd"><canvas id="cTime"></canvas></div></div>

  <div class="pn" id="vc" data-p="v"><h3>V 总能量 <span class="sub">V_R3 + V_S3 + V_F + V_T + V_C</span>
    <a class="go" href="?only=v" target="_blank">独立 ↗</a></h3><div class="bd"><canvas id="cV"></canvas></div></div>
</div>

<script>
const QS=new URLSearchParams(location.search), ONLY=QS.get('only')||'';
if(ONLY){ document.body.classList.add('single');
  const el=document.querySelector('.pn[data-p="'+ONLY+'"]'); if(el) el.classList.add('on');
  if(ONLY!=='3d'){ const s=document.getElementById('sand'); if(s) s.style.display='none'; } }
document.querySelectorAll('.pn .go').forEach(a=>{ if(!ONLY) return; a.style.display='none'; });

const $=id=>document.getElementById(id);
const fmt=(v,n=1)=>v==null?'–':(+v).toFixed(n);
const DPR=Math.min(2,devicePixelRatio||1);
function fit(cv){ const r=cv.parentElement.getBoundingClientRect();
  cv.width=Math.max(60,Math.round(r.width*DPR)); cv.height=Math.max(40,Math.round(r.height*DPR));
  const x=cv.getContext('2d'); x.setTransform(DPR,0,0,DPR,0,0); return {w:r.width,h:r.height,g:x}; }

let S=null, T=0, playing=true, speed=4, DEMO=false;

/* ---------- R³ 俯视势场图: 引力坑(目标) + 排斥山(模块) + 计划轨迹(按受力着色) ---------- */
function drawField(){ const cv=$('cField'); if(!cv) return; const {w,h,g}=fit(cv);
  g.fillStyle='#0a1016'; g.fillRect(0,0,w,h);
  if(!S||!S.world) return;
  const Wd=S.world, n=S.t.length, i=idx();
  const cur=S.xyz[Math.min(i,n-1)], st=S.gantt[S.step[i]]||{}, gl=st.goal||cur;
  // 固定视窗 (桌+方盘+tray 轮廓), 播放全过程恒定 —— 只有本步轨迹在换, 视角不跟着跳
  const Vw=(/[?&]view=all\b/.test(location.search)?Wd:(S.view||Wd));   // 默认固定视窗; ?view=all 看全场
  const cy0=Vw.y0, cy1=Vw.y1, cx0=Vw.x0, cx1=Vw.x1;
  const spanY=Math.max(200,cy1-cy0), spanX=Math.max(160,cx1-cx0), pad=10, legendH=14;
  const k=Math.min((w-pad*2)/spanY, (h-pad*2-legendH)/spanX);
  const ox=(w-spanY*k)/2, oy=(h-legendH-spanX*k)/2+2;
  const P=(x,y)=>[ox+(y-cy0)*k, oy+(x-cx0)*k];   // 横=Y(桌长), 竖=X(桌深, 下=朝观察者)

  // 场地轮廓
  const kindCol={table:'#33475e',cart:'#283a4d',rack:'#283a4d',tray:'#3a5068',pan:'#33475e'};
  g.save(); g.beginPath(); g.rect(0,0,w,h-legendH); g.clip();
  (S.geo||[]).forEach(r=>{
    const a=P(r.x-r.w/2, r.y-r.d/2), b=P(r.x+r.w/2, r.y+r.d/2);
    g.strokeStyle=kindCol[r.kind]||'#2b3b4c'; g.lineWidth=r.kind==='table'?1.6:1;
    g.strokeRect(Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(b[0]-a[0]),Math.abs(b[1]-a[1]));
  });
  // tray 槽位 (3×10/盘, 空槽也能看见) + 盘号
  const trayBox={};
  (S.geo||[]).forEach(r=>{
    if(r.kind!=='slot') return;
    const a=P(r.x-r.w/2,r.y-r.d/2), b=P(r.x+r.w/2,r.y+r.d/2);
    const x0=Math.min(a[0],b[0]), y0=Math.min(a[1],b[1]), ww=Math.abs(b[0]-a[0]), hh=Math.abs(b[1]-a[1]);
    g.strokeStyle='rgba(148,163,184,.40)'; g.lineWidth=0.8; g.strokeRect(x0,y0,ww,hh);
    const t=r.tray||'?'; const tx=trayBox[t]||(trayBox[t]=[1e9,1e9,-1e9,-1e9]);
    tx[0]=Math.min(tx[0],x0); tx[1]=Math.min(tx[1],y0); tx[2]=Math.max(tx[2],x0+ww); tx[3]=Math.max(tx[3],y0+hh);
  });
  g.font='9px ui-monospace,monospace';
  Object.entries(trayBox).forEach(([t,bx])=>{
    g.fillStyle='rgba(148,163,184,.75)'; g.fillText(t, bx[0], bx[1]-4);
  });
  // 排斥山 (432 模块): 离手越近越深
  (S.obstacles||[]).forEach(o=>{
    const a0=P(o[0]-o[2],o[1]-o[3]), b0=P(o[0]+o[2],o[1]+o[3]);
    const x0=Math.min(a0[0],b0[0]), y0=Math.min(a0[1],b0[1]);
    if(x0>w||y0>h||x0+Math.abs(b0[0]-a0[0])<0||y0+Math.abs(b0[1]-a0[1])<0) return;
    const d=Math.hypot(o[0]-cur[0],o[1]-cur[1]);
    const a=Math.max(0.08,Math.min(0.38,0.38-d/900));
    const ww=Math.max(1.4,Math.abs(b0[0]-a0[0])), hh=Math.max(1.4,Math.abs(b0[1]-a0[1]));
    g.fillStyle='rgba(56,132,255,'+a.toFixed(3)+')'; g.fillRect(x0,y0,ww,hh);
    if(a>0.24){ g.strokeStyle='rgba(125,190,255,'+(a*0.8).toFixed(2)+')'; g.lineWidth=0.6; g.strokeRect(x0,y0,ww,hh); }
  });
  // 本步轨迹 (按 |F| 着色) + 已走过的一小段 (淡)
  let stEnd=i; while(stEnd<n-1 && S.step[stEnd]===S.step[i]) stEnd++;
  g.strokeStyle='rgba(148,163,184,.22)'; g.lineWidth=1; g.beginPath();
  for(let j=Math.max(0,i-40);j<i;j++){ const q=P(S.xyz[j][0],S.xyz[j][1]); j>Math.max(0,i-40)?g.lineTo(q[0],q[1]):g.moveTo(q[0],q[1]); }
  g.stroke();
  for(let j=i;j<stEnd;j++){
    const a=P(S.xyz[j][0],S.xyz[j][1]), b2=P(S.xyz[j+1][0],S.xyz[j+1][1]);
    const f=Math.min(1,(S.f_n[j]||0)/18);
    g.strokeStyle='rgb('+Math.round(34+221*f)+','+Math.round(211-150*f)+','+Math.round(238-180*f)+')';
    g.lineWidth=1.4+2.6*f; g.beginPath(); g.moveTo(a[0],a[1]); g.lineTo(b2[0],b2[1]); g.stroke();
  }
  // 引力坑
  const c=P(gl[0],gl[1]), br=1+0.10*Math.sin(performance.now()/380);
  const r0=Math.max(6, 7.5*br);
  const grd=g.createRadialGradient(c[0],c[1],1,c[0],c[1],r0*4.2);
  grd.addColorStop(0,'rgba(248,113,113,.60)'); grd.addColorStop(.40,'rgba(251,191,36,.24)'); grd.addColorStop(1,'rgba(251,191,36,0)');
  g.fillStyle=grd; g.beginPath(); g.arc(c[0],c[1],r0*4.2,0,7); g.fill();
  for(let q=3;q>=0;q--){ g.strokeStyle='rgba(248,113,113,'+(0.9-q*0.19).toFixed(2)+')'; g.lineWidth=q?1:2;
    g.beginPath(); g.arc(c[0],c[1],r0*(1+q*0.92),0,7); g.stroke(); }
  g.setLineDash([2,2]); g.strokeStyle='rgba(226,232,240,.50)'; g.lineWidth=1;
  g.beginPath(); g.arc(c[0],c[1],r0*4.2+4,0,7); g.stroke(); g.setLineDash([]);
  g.fillStyle='#fca5a5'; g.font='10px ui-monospace,monospace'; g.fillText('引力坑', c[0]+12, c[1]-8);
  g.fillStyle='#7c8c9e'; g.font='9px ui-monospace,monospace'; g.fillText('σ 0.3mm', c[0]+12, c[1]+4);
  // 当前 TCP (大小随 z)
  const pc=P(cur[0],cur[1]);
  const rr=3.4+Math.max(0,Math.min(3.6,(cur[2]+50)/420*3.6));
  g.fillStyle='#eef2f7'; g.beginPath(); g.arc(pc[0],pc[1],rr,0,7); g.fill();
  g.strokeStyle='#22d3ee'; g.lineWidth=1.6; g.beginPath(); g.arc(pc[0],pc[1],rr+2.4,0,7); g.stroke();
  g.strokeStyle='rgba(238,242,247,.55)'; g.lineWidth=1;
  g.beginPath(); g.moveTo(pc[0]-9,pc[1]); g.lineTo(pc[0]+9,pc[1]); g.moveTo(pc[0],pc[1]-9); g.lineTo(pc[0],pc[1]+9); g.stroke();
  // 比例尺 100mm
  g.strokeStyle='#54677a'; g.lineWidth=2; g.beginPath();
  g.moveTo(10,h-legendH-8); g.lineTo(10+100*k,h-legendH-8); g.stroke();
  g.fillStyle='#54677a'; g.font='9px ui-monospace,monospace'; g.fillText('100mm',12,h-legendH-12);
  g.restore();
  // 图例
  g.fillStyle='#54677a'; g.font='9px ui-monospace,monospace';
  g.fillText('横=Y(桌长) 竖=X(桌深) · 白点=TCP z='+cur[2].toFixed(0)+'mm · 线色=|F|/18N · 第 '+(S.step[i]+1)+'/'+S.n_steps+' 步', 8, h-3);
  g.fillStyle='#94a3b8'; g.fillText('▭ 槽位', w-206, h-3);
  g.fillStyle='#3884ff'; g.fillText('■ 排斥山', w-152, h-3);
  g.fillStyle='#f87171'; g.fillText('◎ 引力坑', w-98, h-3);
  g.fillStyle='#22d3ee'; g.fillText('● 当前', w-46, h-3);

}

function drawAtt(){ const cv=$('cAtt'); if(!cv) return; const {w,h,g}=fit(cv);
  g.clearRect(0,0,w,h); const cx=w/2, cy=h/2+4, R=Math.min(w,h)*0.34;
  // 球 + 经纬
  g.strokeStyle='#22303f'; g.lineWidth=1; g.beginPath(); g.arc(cx,cy,R,0,7); g.stroke();
  g.strokeStyle='#1a2532'; [0.35,0.7].forEach(k=>{ g.beginPath(); g.ellipse(cx,cy,R*k,R,0,0,7); g.stroke(); });
  g.beginPath(); g.moveTo(cx-R,cy); g.lineTo(cx+R,cy); g.stroke();
  g.beginPath(); g.moveTo(cx,cy-R); g.lineTo(cx,cy+R); g.stroke();
  g.fillStyle='#4a5b6d'; g.font='10px ui-monospace,monospace';
  g.fillText('+Z', cx-9, cy-R-6); g.fillText('−Z', cx-9, cy+R+13);
  if(!S) return;
  const i=idx();
  const anyFlip=S.gantt.some(g=>Math.abs(g.rot_deg||0)>1);
  let rot=Math.abs((S.gantt[S.step[i]]||{}).rot_deg||0);
  if(DEMO) rot=180*Math.abs(Math.sin(performance.now()/900));   // 仅演示, 不是数据
  const th=rot*Math.PI/180, qz=Math.sin(th/2), qw=Math.cos(th/2);   // Rz(θ): q=(cos,0,0,sin)
  const cz=qz/Math.max(1e-6,Math.hypot(qw,qz));                      // 虚部方向 → 球面
  const py=cy-cz*R;
  g.fillStyle='rgba(167,139,250,.20)'; g.strokeStyle='#a78bfa';
  g.beginPath(); g.moveTo(cx,cy); g.lineTo(cx,py); g.stroke();
  g.beginPath(); g.arc(cx,py,6,0,7); g.fill(); g.stroke();
  // 最近 40 个采样点的轨迹
  if(anyFlip){
    g.strokeStyle='rgba(167,139,250,.45)'; g.lineWidth=1; g.beginPath();
    for(let j=Math.max(0,i-40);j<=i;j++){
      const r2=Math.abs((S.gantt[S.step[j]]||{}).rot_deg||0), q2=Math.sin(r2*Math.PI/360);
      const y2=cy-q2*R; j===Math.max(0,i-40)?g.moveTo(cx,y2):g.lineTo(cx,y2);
    } g.stroke();
  }
  g.fillStyle='#cbd5e1'; g.font='11px ui-monospace,monospace';
  g.fillText('θ '+rot.toFixed(0)+'°'+(DEMO?' (演示)':''), 8, 14);
  g.fillStyle='#4a5b6d'; g.font='9px ui-monospace,monospace';
  g.fillText(anyFlip? '本轮含翻转工序' : '本轮 74 步 rot_deg = 0° → 点停在中心', 8, 26);
  g.fillStyle='#4a5b6d'; g.fillText('q = (cos θ/2, 0, 0, sin θ/2)', 8, h-14);
}

function idx(){ const t=S.t, n=t.length; let lo=0,hi=n-1;
  while(lo<hi){ const m=(lo+hi)>>1; if(t[m]<T) lo=m+1; else hi=m; } return lo; }

function drawForce(){ const cv=$('cForce'); if(!cv) return; const {w,h,g}=fit(cv);
  g.clearRect(0,0,w,h); const n=S.t.length, i=idx();
  const win=Math.max(30, Math.round(6*S.fps)), a=Math.max(0,i-win), b=Math.min(n,i+1);
  const ymax=18, pad=14, W=w-pad*2, H=h-2*pad-6;
  g.strokeStyle='#22303f'; g.lineWidth=1;
  for(let k=0;k<=3;k++){ const y=pad+H*k/3; g.beginPath(); g.moveTo(pad,y); g.lineTo(w-6,y); g.stroke(); }
  g.fillStyle='#54677a'; g.font='9px ui-monospace,monospace';
  [18,12,6,0].forEach((v,k)=>g.fillText(v+'N', 2, pad+H*k/3+3));
  const cols=['#f87171','#34d399','#22d3ee'], names=['Fx','Fy','Fz'];
  for(let c=0;c<3;c++){
    g.strokeStyle=cols[c]; g.lineWidth=1.4; g.beginPath();
    for(let j=a;j<b;j++){
      const x=pad+W*(j-a)/Math.max(1,(b-a-1));
      const v=S.f_xyz[j][c], y=pad+H*(1-(v+ymax)/(2*ymax));
      j===a?g.moveTo(x,y):g.lineTo(x,y);
    } g.stroke();
  }
  const cur=S.f_xyz[Math.min(i,n-1)]||[0,0,0];
  g.font='10px ui-monospace,monospace';
  cols.forEach((c,k)=>{ g.fillStyle=c; g.fillText(names[k]+' '+cur[k].toFixed(1), 8+k*58, 10); });
  g.fillStyle='#6b7c8f'; g.fillText('势场斥力 (几何) · 上限 18N', w-172, 10);
}

function drawTime(){ const cv=$('cTime'); if(!cv) return; const {w,h,g}=fit(cv);
  g.clearRect(0,0,w,h); const tt=S.t_total_s||1, pad=8, H=h-26;
  const col={mod:'#22d3ee',pan:'#fb923c',tray:'#a78bfa'};
  S.gantt.forEach(st=>{ const x0=pad+(w-pad*2)*st.t0/tt, x1=pad+(w-pad*2)*st.t1/tt;
    g.fillStyle=col[st.kind]||'#64748b'; g.globalAlpha=.75;
    g.fillRect(x0, 8, Math.max(0.7,x1-x0-0.4), H); });
  g.globalAlpha=1;
  const x=pad+(w-pad*2)*Math.min(1,T/tt);
  g.strokeStyle='#fbbf24'; g.lineWidth=1.6; g.beginPath(); g.moveTo(x,4); g.lineTo(x,h-18); g.stroke();
  g.fillStyle='#8fa2b5'; g.font='10px ui-monospace,monospace';
  g.fillText('t '+T.toFixed(1)+'s / '+tt.toFixed(0)+'s · 件 '+S.n_mod+' · UPH '+(S.uph||'–'), 8, h-5);
  g.fillStyle='#22d3ee'; g.fillText('■ 上料', w-116, h-5);
  g.fillStyle='#fb923c'; g.fillText('■ 搬盘', w-74, h-5);
}

function drawCost(){ const cv=$('cCost'); if(!cv) return; const {w,h,g}=fit(cv);
  g.clearRect(0,0,w,h);
  const cx=w/2, cy=h*0.66, R=Math.min(w*0.42,h*0.56);
  const i=idx(), v=(S.v.total[i]||0), vmax=Math.max(0.05,S.stats.v_peak||0.2);
  const u=Math.max(0,Math.min(1,v/vmax));
  // 底弧: 三段区间
  [[0,.4,'#134e3a'],[.4,.7,'#4a3a12'],[.7,1,'#4a1d1d']].forEach(([a,b,c])=>{
    g.strokeStyle=c; g.lineWidth=10; g.beginPath();
    g.arc(cx,cy,R, Math.PI+a*Math.PI, Math.PI+b*Math.PI); g.stroke(); });
  // 值弧: 起点 → 当前 (清楚, 不会误读)
  const col = u<0.4?'#34d399' : u<0.7?'#fbbf24' : '#f87171';
  if(u>0.001){ g.strokeStyle=col; g.lineWidth=10; g.beginPath();
    g.arc(cx,cy,R, Math.PI, Math.PI+u*Math.PI); g.stroke(); }
  // 指针
  const ang=Math.PI+u*Math.PI;
  g.strokeStyle='#e2e8f0'; g.lineWidth=2; g.beginPath(); g.moveTo(cx,cy);
  g.lineTo(cx+Math.cos(ang)*R*0.86, cy+Math.sin(ang)*R*0.86); g.stroke();
  g.fillStyle='#e2e8f0'; g.beginPath(); g.arc(cx,cy,3.4,0,7); g.fill();
  g.textAlign='center';
  g.font='bold 15px ui-monospace,monospace'; g.fillStyle=col;
  g.fillText(v.toFixed(3), cx, cy-R*0.30);
  g.font='10px ui-monospace,monospace'; g.fillStyle='#8494a5';
  g.fillText(u<0.4?'正常':u<0.7?'警告':'危险', cx, cy-R*0.30+15);
  g.font='9px ui-monospace,monospace'; g.fillStyle='#54677a';
  g.fillText('0', cx-R-4, cy+13); g.fillText('max', cx+R+2, cy+13);
  g.textAlign='left';
}

function drawV(){ const cv=$('cV'); if(!cv) return; const {w,h,g}=fit(cv);
  g.clearRect(0,0,w,h); const n=S.t.length, pad=12, W=w-pad*2, H=h-2*pad;
  const ymax=Math.max(0.05,(S.stats.v_peak||0.2)*1.15);
  g.strokeStyle='#22303f'; g.beginPath(); g.moveTo(pad,pad); g.lineTo(pad,pad+H); g.lineTo(pad+W,pad+H); g.stroke();
  const tt=S.t_total_s||1;
  g.strokeStyle='#22d3ee'; g.lineWidth=1.3; g.beginPath();
  for(let j=0;j<n;j++){ const x=pad+W*(S.t[j]/tt), y=pad+H*(1-(S.v.total[j]||0)/ymax);
    j?g.lineTo(x,y):g.moveTo(x,y); } g.stroke();
  const i=idx(); const x=pad+W*(S.t[i]/tt), y=pad+H*(1-(S.v.total[i]||0)/ymax);
  g.strokeStyle='#fbbf24'; g.lineWidth=1; g.beginPath(); g.moveTo(x,pad); g.lineTo(x,pad+H); g.stroke();
  g.fillStyle='#fbbf24'; g.beginPath(); g.arc(x,y,3.2,0,7); g.fill();
  g.fillStyle='#54677a'; g.font='9px ui-monospace,monospace';
  g.fillText(ymax.toFixed(2), 2, pad+7); g.fillText('0', 2, pad+H+3);
  g.fillStyle='#8fa2b5'; g.fillText('峰值 '+fmt(S.stats.v_peak,3)+' · 均值 '+fmt(S.stats.v_mean,3), w-140, pad+8);
}

function hud(){ const i=idx();
  $('tv').textContent=T.toFixed(1)+'s';
  const st=S.gantt[S.step[i]]||{};
  $('sv').textContent=(S.step[i]+1)+'/'+S.n_steps+' '+(st.kind||'');
  $('dv').textContent=fmt(S.dmin_mm[i],1)+'mm';
  $('fv').textContent=fmt(S.f_n[i],1)+'N';
  $('vv').textContent=fmt(S.v.total[i],3);
}

let last=performance.now();
function loop(now){
  const dt=Math.max(0,(now-last)/1000); last=now;   // rAF 时间戳可能早于 performance.now()
  if(S && playing){ T+=dt*speed; if(T>(S.t_total_s||0)) T=0; }
  if(S){ drawField(); drawAtt(); drawForce(); drawTime(); drawCost(); drawV(); hud(); }
  requestAnimationFrame(loop);
}
fetch('/space/tray/hmi/manifold/series.json').then(r=>r.json()).then(j=>{
  if(!j.ok){ document.getElementById('hdr').innerHTML='<b style="color:#f87171">序列不可用</b> '+(j.err||''); return; }
  S=j; T=0; last=performance.now(); requestAnimationFrame(loop);
}).catch(e=>{ document.getElementById('hdr').innerHTML='<b style="color:#f87171">取数据失败</b> '+e; });
$('play').onclick=()=>{ playing=!playing; $('play').textContent=playing?'暂停':'播放'; };
const bf=document.getElementById('bFlip');
if(bf) bf.onclick=()=>{ DEMO=!DEMO; bf.style.borderColor=DEMO?'#7c5cff':'#2a3849'; bf.style.color=DEMO?'#c4b5fd':'#93a4b8'; };
window.__M6={ seek:t=>{ T=Math.max(0,Math.min(S?S.t_total_s:0,+t||0)); }, get t(){return T;},
  pause:()=>{ playing=false; $('play').textContent='播放'; },
  data:()=>S, peakF:()=>{ if(!S) return null; let bi=0; S.f_n.forEach((v,i)=>{ if(v>S.f_n[bi]) bi=i; }); return {i:bi,t:S.t[bi],f:S.f_n[bi]}; } };
$('spd').onchange=e=>{ speed=+e.target.value; };
window.addEventListener('resize',()=>{ last=performance.now(); });
</script></body></html>"""


def page_html() -> bytes:
    return HTML.encode("utf-8")


def series_bytes(fps: float = 5.0, side: str = "R") -> bytes:
    return json.dumps(series_payload(fps=fps, side=side), ensure_ascii=False).encode("utf-8")

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/mod 页面 — 光模块 (绿拉环) 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-12): 「http://…/space/tray/scene 将这个场景的绿色光模块, 单独做一个三视图」
扩展 (2026-12-17): 增加红色拉环光模块三视图; 红拉环高 3.0mm, 顶面与本体上表面平齐 (z 7..10), 底边与模块底边平行

几何真源 = 8797 AR3D 页 tools/web/tcp-ar.html 的 MOD30 常量 (与 space_tray_page.SPEC 同源):
    L 149.7 × W 22.58 × H 10.0 mm
    沿长边分段 (fMetal .52 / fPlast .72):
        0 – 52%  金属壳   77.8 mm  #cdd5dd
        52 – 72% 塑料尾   30.0 mm  #2b333d
        72 – 100% 绿拉环  41.9 mm  #2ee05f   (高 3.0 mm, 底边与模块底边齐平/平行; 原 13.2 是 tcp-ar ring_h 顶面口径, 2026-12-17 老倪纠正)
    拉环孔 (俯视通孔, drawModOne 的 ix/iy 口径): 长 32.9 × 宽 10.8, 居中于拉环段
    拉环 28% 是 2026-11-16 老倪「看得出样子」定的口径 (原 0.93 只有 6px 看不成绿色)

本页只画这一个零件, 不含料盘/机械臂; 料盘 30 槽口径见 /space/tray。
"""
SPEC = {
    "name": "space/mod",
    "model": "光模块 MOD30 (绿拉环)",
    "pn": "8797 tcp-ar.html MOD30",
    "L_mm": 149.7, "W_mm": 22.58, "H_mm": 10.0,
    "segments_mm": {"metal": 77.8, "plastic": 29.9, "ring": 41.9},
    "ring_h_mm": 3.0,
    "hole_mm": {"L": 32.9, "W": 10.84},
    "colors": {"metal": "#cdd5dd", "plastic": "#2b333d", "ring": "#2ee05f", "hole": "#0d2f16"},
    "src": "tcp-ar.html MOD30 (fMetal .52 / fPlast .72; 拉环高按老倪口径 3.0mm, 底边与模块底边平行/齐平) = space_tray_page.SPEC 同源",
    "variants": {
        "green": {"ring_h_mm": 3.0, "align": "bottom: 底边与模块底边齐平/平行, 顶面低于本体 7.0mm"},
        "red":   {"ring_h_mm": 3.0, "align": "top flush: 顶面与本体上表面平齐 (z 7.0–10.0), 底边与模块底边平行"},
        "yellow": {"ring_h_mm": 3.0, "align": "top flush + heatsink: 黄拉环顶面与本体上表面平齐; 金属壳上表面加散热片 64×18×8 (基板2 + 7翅片×1.4×6, 槽1.37)"},
    },
    "heatsink_mm": {"L": 64.0, "W": 18.0, "base_t": 2.0, "fin_h": 6.0, "n_fin": 7, "fin_t": 1.4, "fin_gap": 1.3667, "total_h": 8.0,
                    "x_range": [-68.0, -4.0], "z_range": [10.0, 18.0], "material": "6061-T6 黑色阳极氧化"},
    "note": "与 /space/tray 30 槽同一份几何; 拉环 28% 为 2026-11-16 老倪定的可辨识口径; 红拉环为同尺寸顶面平齐变体 (2026-12-17 增加); 黄拉环为同尺寸顶面平齐 + 金属壳上表面散热片 64×18×8 变体 (2026-12-23 增加, modred 页显示红/黄)",
}


MOD_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/mod · 光模块 MOD30 149.7×22.58×10 (金属 / 塑料尾 / 绿/红拉环)</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --steel:#8d99a6;--steel2:#a7b3c0;--body:#2a333f;--body2:#3b4855;--edge:#6b7a8a;
       --rub:#1b2229;--mod:#c3cedb;--modEdge:#7f8c9b;--lens:#1d4ed8;--cu:#eab308}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:12px;padding:9px 15px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
 .wrap{display:grid;grid-template-columns:1fr 1fr 1fr;grid-template-rows:1.25fr 1fr;gap:10px;padding:10px;height:calc(50vh - 26px);min-height:380px}
 .sec{padding:8px 15px 2px;font-size:13px;font-weight:600;color:#8f1d22;border-top:1px solid var(--ln);margin-top:4px}
 .sec.ysec{color:#8a6d05;display:none}
 .wrap.ywrap{display:none}
 body.redonly .gwrap{display:none}
 body.redonly .wrap{height:calc(50vh - 46px);min-height:420px}
 body.redonly .ysec{display:block}
 body.redonly .wrap.ywrap{display:grid}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr,#rpFr,#ypFr{grid-column:1 / span 3}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/mod · <span id="nm">光模块 (绿拉环 / 红拉环)</span></h1>
  <span class="tag">MOD30 <span class="val" id="vL"></span>×<span class="val" id="vW"></span>×<span class="val" id="vH"></span>
    ‖ 金属 <span class="val" id="vM"></span> / 塑料 <span class="val" id="vP"></span> / 拉环 <span class="val" id="vR"></span> (高 <span class="val" id="vRH"></span>) · 红/黄拉环顶面平齐
    ‖ 黄拉环顶面散热片 64×18×8 ‖ 拉环孔 <span class="val" id="vHL"></span>×<span class="val" id="vHW"></span> ‖ 与 /space/tray 30 槽同源</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制整张四联图">📋 复制整图</button>
</header>
<div class="wrap gwrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT, 沿 −Y 看) · X–Z · 长度分段</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>俯视图 (TOP) · X–Y · 三段与拉环孔</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE, 沿 +X 看) · Y–Z</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<div class="sec rsec">红色拉环光模块 · 拉环高 3.0mm · 顶面与本体上表面平齐 (z 7.0–10.0, 底边与模块底边平行) · MOD30 149.7×22.58×10</div>
<div class="wrap rwrap">
  <div class="p" id="rpFr"><h2>红色拉环 · 主视图 (FRONT, 沿 −Y 看) · X–Z</h2><canvas id="rFr"></canvas></div>
  <div class="p" id="rpTp"><h2>红色拉环 · 俯视图 (TOP) · X–Y</h2><canvas id="rTp"></canvas></div>
  <div class="p" id="rpSd"><h2>红色拉环 · 左视图 (SIDE, 沿 +X 看) · Y–Z</h2><canvas id="rSd"></canvas></div>
  <div class="p" id="rpIs"><h2>红色拉环 · 轴测图 (ISO 30°)</h2><canvas id="rIs"></canvas></div>
</div>
<div class="sec ysec">黄色拉环光模块 · 拉环高 3.0mm 顶面与本体上表面平齐 · 金属壳上表面增加散热片 64×18×8 (基板 2 + 7 翅片 × 1.4 × 6, 槽 1.37)</div>
<div class="wrap ywrap">
  <div class="p" id="ypFr"><h2>黄色拉环 + 散热片 · 主视图 (FRONT, 沿 −Y 看) · X–Z · 总高 18</h2><canvas id="yFr"></canvas></div>
  <div class="p" id="ypTp"><h2>黄色拉环 + 散热片 · 俯视图 (TOP) · X–Y · 7 翅片沿 X</h2><canvas id="yTp"></canvas></div>
  <div class="p" id="ypSd"><h2>黄色拉环 + 散热片 · 左视图 (SIDE, 沿 +X 看) · Y–Z · 散热片 18×8</h2><canvas id="ySd"></canvas></div>
  <div class="p" id="ypIs"><h2>黄色拉环 + 散热片 · 轴测图 (ISO 30°)</h2><canvas id="yIs"></canvas></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const ONLY_RED = /modred/.test(location.pathname) || Q.get('ring')==='red' || Q.get('only')==='red';
if(ONLY_RED){ document.title='space/modred · 光模块 MOD30 (红拉环 / 黄拉环+散热片) 三视图'; document.body.classList.add('redonly');
  const _h=document.querySelector('h1'); if(_h) _h.innerHTML='space/modred · <span id="nm">光模块 (红拉环 / 黄拉环+散热片)</span>'; }
/* ===== 光模块 MOD30 (8797 tcp-ar.html 同源) ===== */
const S={L:149.7,W:22.58,H:10.0,fM:0.52,fP:0.72,ringH:3.0,holeLip:0.03,holeW:0.48};
[['L','l'],['W','w'],['H','h'],['ringH','rh']].forEach(([k,q])=>{
  const v=parseFloat(Q.get(q)); if(isFinite(v)&&v>0) S[k]=v; });
const LX=S.L/2;                                  // 74.85  半长
const XM=-LX+S.L*S.fM;                           // +2.95  金属|塑料
const XP=-LX+S.L*S.fP;                           // +32.95 塑料|拉环
const RH=S.ringH;                                // 3.0    拉环高 (底边在 z=0, 与模块底边平行/齐平)
const SEGM=XM+LX, SEGP=XP-XM, SEGR=LX-XP;        // 77.8 / 30.0 / 41.9
const HY0=XP+S.L*S.holeLip, HY1=LX-S.L*S.holeLip;// 拉环孔沿长边
const HW=S.W*S.holeW;                            // 孔宽 10.84
/* 黄色拉环变体 · 金属壳上表面散热片 (64×18×8: 基板2 + 7翅片×1.4×6, 槽1.37) */
const HS={x0:-68.0,x1:-4.0,L:64.0,W:18.0,base:2.0,finH:6.0,n:7,finT:1.4,gap:(18.0-7*1.4)/6,z0:S.H,z1:S.H+8.0};
const HSCX=(HS.x0+HS.x1)/2;
const hsFinYs=()=>Array.from({length:HS.n},(_,k)=>-HS.W/2+HS.finT/2+k*(HS.finT+HS.gap));
document.getElementById('vL').textContent=S.L.toFixed(1);
document.getElementById('vW').textContent=S.W.toFixed(2);
document.getElementById('vH').textContent=S.H.toFixed(1);
document.getElementById('vM').textContent=SEGM.toFixed(1);
document.getElementById('vP').textContent=SEGP.toFixed(1);
document.getElementById('vR').textContent=SEGR.toFixed(1);
document.getElementById('vRH').textContent=RH.toFixed(1);
document.getElementById('vHL').textContent=(HY1-HY0).toFixed(1);
document.getElementById('vHW').textContent=HW.toFixed(1);
const CMT='#cdd5dd', CMP='#e6ecf4', CPT='#2b333d', CPP='#3a4451', CRG='#2ee05f', CRGT='#4dea7d',
      CHO='#0d2f16', CE='#6b7a8a', CSEAM='#0f1419';
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();

/* ── 基础工具 (与 space/topcam 页同一套) ── */
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2), host=cv.parentElement;
  const w=Math.max(2,(host.clientWidth||cv.clientWidth||320)-2), h=Math.max(2,(host.clientHeight||cv.clientHeight||240)-2);
  cv.width=w*dpr|0; cv.height=h*dpr|0; cv.style.width=w+'px'; cv.style.height=h+'px';
  const g=cv.getContext('2d'); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,w,h); return {g,w,h};
}
function arrow(g,x1,y1,x2,y2,s0){
  g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
  const a=Math.atan2(y2-y1,x2-x1),s=s0||5;
  [[x1,y1,a],[x2,y2,a+Math.PI]].forEach(([x,y,ang])=>{g.beginPath();g.moveTo(x,y);
    g.lineTo(x+s*Math.cos(ang-.4),y+s*Math.sin(ang-.4));g.lineTo(x+s*Math.cos(ang+.4),y+s*Math.sin(ang+.4));g.closePath();g.fill();});
}
function dimH(g,x1,x2,y,t){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;arrow(g,x1,y,x2,y);
  g.font='bold 11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.5;g.strokeStyle='rgba(255,255,255,.95)';g.strokeText(t,(x1+x2)/2,y-5);
  g.fillStyle=C('--or');g.fillText(t,(x1+x2)/2,y-5);
}
function dimV(g,y1,y2,x,t,side){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;arrow(g,x,y1,x,y2);
  g.save();g.translate(x+(side<0?-6:6),(y1+y2)/2);g.rotate(side<0?-Math.PI/2:Math.PI/2);
  g.font='bold 11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.5;g.strokeStyle='rgba(255,255,255,.95)';g.strokeText(t,0,0);
  g.fillStyle=C('--or');g.fillText(t,0,0);g.restore();
}
function poly(g,pts,fill,stroke,lw,dash){
  if(!pts||pts.some(p=>!p))return;
  g.beginPath();pts.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.setLineDash(dash||[]);g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();g.setLineDash([]);}
}
function lbl(g,x,y,t,color,align,baseline){
  g.font='bold 11px ui-monospace,monospace';g.textAlign=align||'left';g.textBaseline=baseline||'alphabetic';
  g.lineWidth=3.5;g.strokeStyle='rgba(255,255,255,.95)';g.strokeText(t,x,y);
  g.fillStyle=color||C('--dim');g.fillText(t,x,y);
}
function note(g,x,y,t){g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillStyle=C('--dim');g.fillText(t,x,y);}
function leader(g,x1,y1,x2,y2){g.strokeStyle='#94a3b8';g.lineWidth=1;g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();}
const V={
  Fr:{P:p=>[p[0],p[2]], d:p=>p[1]},
  Sd:{P:p=>[p[1],p[2]], d:p=>p[0]},
  Tp:{P:p=>[p[0],p[1]], d:p=>-p[2]},
  Is:{P:p=>[(p[0]-p[1])*Math.cos(Math.PI/6), p[2]-(p[0]+p[1])*Math.sin(Math.PI/6)], d:p=>-(p[0]+p[1]+p[2])}
};
function mkFit(view,pts,w,h,pad){
  const uv=pts.map(view.P);
  const u0=Math.min(...uv.map(q=>q[0])),u1=Math.max(...uv.map(q=>q[0]));
  const v0=Math.min(...uv.map(q=>q[1])),v1=Math.max(...uv.map(q=>q[1]));
  const s=Math.min((w-pad.l-pad.r)/Math.max(1e-6,u1-u0),(h-pad.t-pad.b)/Math.max(1e-6,v1-v0));
  const ox=pad.l+(w-pad.l-pad.r-(u1-u0)*s)/2-u0*s, oy=pad.t+(h-pad.t-pad.b-(v1-v0)*s)/2+v1*s;
  return {s,P:p=>{const q=view.P(p);return [ox+q[0]*s,oy-q[1]*s];},xy:(u,v)=>[ox+u*s,oy-v*s]};
}
function circle2(n,cx,cy,r){const o=[];for(let i=0;i<n;i++){const a=2*Math.PI*i/n;o.push([cx+r*Math.cos(a),cy+r*Math.sin(a)]);}return o;}

/* ── 几何: 各部件 (box: 中心×宽×深×z0..z1) ── */
function boxC(cx,cy,w,d,z0,z1){
  const x0=cx-w/2,x1=cx+w/2,y0=cy-d/2,y1=cy+d/2;
  return [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]];
}
const FACES=[[0,1,2,3],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]];
const VAR={
  green:{key:'green', label:'绿拉环', ring:CRG, ringTop:CRGT, hole:CHO, edge:'#1d7a3a',
         z0:0, z1:RH, holeFill:'rgba(13,47,22,.16)'},
  red:{key:'red', label:'红拉环', ring:'#e5484d', ringTop:'#f0666b', hole:'#4a0d0d', edge:'#8f1d22',
       z0:S.H-RH, z1:S.H, holeFill:'rgba(74,13,13,.16)'},
  yellow:{key:'yellow', label:'黄拉环', ring:'#f2c31a', ringTop:'#ffd84d', hole:'#4a3a0a', edge:'#9a7408',
       z0:S.H-RH, z1:S.H, holeFill:'rgba(74,58,10,.16)', heatsink:true}
};
function partsOf(v){
  const out=[
    {pts:boxC((-LX+XM)/2,0,SEGM,S.W,0,S.H), col:CMT,  top:CMP },   // 金属壳
    {pts:boxC((XM+XP)/2 ,0,SEGP,S.W,0,S.H), col:CPT,  top:CPP },   // 塑料尾
    {pts:boxC((XP+LX)/2 ,0,SEGR,S.W,v.z0,v.z1), col:v.ring, top:v.ringTop }  // 拉环 (厚 3mm)
  ];
  if(v.heatsink){
    out.push({pts:boxC(HSCX,0,HS.L,HS.W,S.H,S.H+HS.base), col:'#252b31', top:'#333a42'});          // 散热片基板 64×18×2
    hsFinYs().forEach(yc=>{
      out.push({pts:boxC(HSCX,yc,HS.L,HS.finT,S.H+HS.base,HS.z1), col:'#343c45', top:'#56616d'});    // 7 翅片 64×1.4×6
    });
  }
  return out;
}
Object.values(VAR).forEach(v=>{ v.topZ=v.heatsink?HS.z1:S.H; v.parts=partsOf(v); v.all=v.parts.flatMap(p=>p.pts); });
const IDS={green:{fr:'cFr',tp:'cTp',sd:'cSd',is:'cIs'}, red:{fr:'rFr',tp:'rTp',sd:'rSd',is:'rIs'},
           yellow:{fr:'yFr',tp:'yTp',sd:'ySd',is:'yIs'}};
/* ---------- 主视 X–Z: 三段 + 高度台阶 ---------- */
function drawFront(v,ids){
  const {g,w,h}=setup(ids.fr);
  const pad={l:96,r:104,t:56,b:104};
  const F=mkFit(V.Fr,v.all,w,h,pad);
  const A=(x,z)=>F.P([x,0,z]);
  const zOf=z=>A(0,z)[1];
  // 金属 / 塑料尾
  poly(g,[A(-LX,0),A(XM,0),A(XM,S.H),A(-LX,S.H)],CMT,CE,1.4);
  poly(g,[A(XM,0),A(XP,0),A(XP,S.H),A(XM,S.H)],CPT,CE,1.4);
  // 拉环 (高 3mm; 绿=底边齐平 / 红·黄=顶面平齐)
  poly(g,[A(XP,v.z0),A(LX,v.z0),A(LX,v.z1),A(XP,v.z1)],v.ring,v.edge,1.4);
  poly(g,[A(HY0,v.z0),A(HY1,v.z0),A(HY1,v.z1),A(HY0,v.z1)],v.holeFill,v.hole,1,[5,4]);
  // 黄色变体: 金属壳上表面散热片 (前视轮廓 64×8)
  if(v.heatsink){
    poly(g,[A(HS.x0,S.H),A(HS.x1,S.H),A(HS.x1,S.H+HS.base),A(HS.x0,S.H+HS.base)],'#252b31','#0f1419',1.2);
    poly(g,[A(HS.x0,S.H+HS.base),A(HS.x1,S.H+HS.base),A(HS.x1,HS.z1),A(HS.x0,HS.z1)],'#343c45','#0f1419',1.2);
    // 翅片端部刻画 (7 片沿 X 延伸, 前视看到整体)
    g.strokeStyle='rgba(148,163,184,.35)';g.lineWidth=.9;
    for(let k=1;k<7;k++){const x=HS.x0+HS.L*k/7;const p0=A(x,S.H+HS.base),p1=A(x,HS.z1);g.beginPath();g.moveTo(p0[0],p0[1]);g.lineTo(p1[0],p1[1]);g.stroke();}
    const pT=A(HSCX,HS.z1);
    leader(g,pT[0],pT[1],pT[0],pT[1]-16);
    lbl(g,pT[0],pT[1]-18,'散热片 64×18×8 (7 翅片)','#8a6d05','center');
  }
  // 分界缝
  g.strokeStyle=CSEAM;g.lineWidth=1.4;
  [[XM],[XP]].forEach(([x])=>{const p0=A(x,0),p1=A(x,S.H);g.beginPath();g.moveTo(p0[0],p0[1]);g.lineTo(p1[0],p1[1]);g.stroke();});
  // 段标签
  const topY=A(0,S.H)[1], topAll=A(0,v.topZ)[1];
  if(v.heatsink) lbl(g,A((-LX+XM)/2,S.H)[0],topAll-34,'金属壳 '+SEGM.toFixed(1),'#41505f','center');
  else lbl(g,A((-LX+XM)/2,S.H)[0],topY-9,'金属壳 '+SEGM.toFixed(1),'#41505f','center');
  lbl(g,A((XM+XP)/2 ,S.H)[0],topY-9,'塑料尾 '+SEGP.toFixed(1),'#41505f','center');
  lbl(g,A((XP+LX)/2 ,S.H)[0],topY-9,v.label+' '+SEGR.toFixed(1),v.edge,'center');
  // 尺寸
  const by=A(0,0)[1];
  dimH(g,A(-LX,0)[0],A(XM,0)[0],by+20,SEGM.toFixed(1));
  dimH(g,A(XM,0)[0], A(XP,0)[0],by+20,SEGP.toFixed(1));
  dimH(g,A(XP,0)[0], A(LX,0)[0],by+20,SEGR.toFixed(1));
  dimH(g,A(-LX,0)[0],A(LX,0)[0],by+44,S.L.toFixed(1)+' (总长)');
  if(v.heatsink){
    dimV(g,zOf(0),zOf(HS.z1),A(-LX,0)[0]-26,HS.z1.toFixed(1)+' 总高',-1);
    dimV(g,zOf(S.H),zOf(HS.z1),A(HS.x0,0)[0]-16,'+8',-1);
  } else {
    dimV(g,zOf(0),zOf(S.H),A(-LX,0)[0]-26,S.H.toFixed(1),-1);
  }
  dimV(g,zOf(v.z0),zOf(v.z1),A(LX,0)[0]+24,RH.toFixed(1),1);
  const rest=(S.H-RH).toFixed(1);
  if(v.key==='green') dimV(g,zOf(v.z1),zOf(S.H),A(LX,0)[0]+50,rest+' 低','1');
  else dimV(g,zOf(0),zOf(v.z0),A(LX,0)[0]+50,rest+' 下','1');
  // 注记
  const rn = v.key==='green'
    ? '拉环高 '+RH.toFixed(1)+' mm, 底边与模块底边平行/齐平, 顶面低于本体 '+rest+' mm'
    : (v.key==='yellow'
      ? '黄拉环高 '+RH.toFixed(1)+' mm 顶面平齐; 金属壳上表面散热片 64×18×8 (基板 2 + 7 翅片×1.4×6, 槽 '+HS.gap.toFixed(2)+', 6061-T6 黑阳极)'
      : '红拉环高 '+RH.toFixed(1)+' mm, 顶面与本体上表面平齐 (z '+ (S.H-RH).toFixed(1)+'–'+S.H.toFixed(1)+'), 底边与模块底边平行');
  note(g,14,h-40,'分段取 8797 MOD30: 金属 0–52% · 塑料 52–72% · 拉环 72–100% ('+rn+')');
  note(g,14,h-23,'真源: tools/web/tcp-ar.html MOD30 (L 149.7 · W 22.58 · H 10); 原 ring_h 13.2 是顶面口径, 拉环厚度 3.0mm; 红/黄拉环顶面平齐, 黄拉环增顶面散热片');
}

/* ---------- 俯视 X–Y: 三段 + 拉环孔 ---------- */
function drawTop(v,ids){
  const {g,w,h}=setup(ids.tp);
  const pad={l:44,r:44,t:66,b:66};
  const F=mkFit(V.Tp,v.all,w,h,pad);
  const A=(x,y)=>F.P([x,y,0]);
  poly(g,[A(-LX,-S.W/2),A(XM,-S.W/2),A(XM,S.W/2),A(-LX,S.W/2)],CMT,CE,1.3);
  poly(g,[A(XM,-S.W/2),A(XP,-S.W/2),A(XP,S.W/2),A(XM,S.W/2)],CPT,CE,1.3);
  poly(g,[A(XP,-S.W/2),A(LX,-S.W/2),A(LX,S.W/2),A(XP,S.W/2)],v.ring,v.edge,1.3);
  poly(g,[A(HY0,-HW/2),A(HY1,-HW/2),A(HY1,HW/2),A(HY0,HW/2)],v.hole,v.hole,1);
  if(v.heatsink){
    poly(g,[A(HS.x0,-HS.W/2),A(HS.x1,-HS.W/2),A(HS.x1,HS.W/2),A(HS.x0,HS.W/2)],'#252b31','#0f1419',1.3);
    hsFinYs().forEach((yc,k)=>{
      poly(g,[A(HS.x0,yc-HS.finT/2),A(HS.x1,yc-HS.finT/2),A(HS.x1,yc+HS.finT/2),A(HS.x0,yc+HS.finT/2)],
           k%2?'#414b56':'#3a434d','#10151a',.8);
    });
    lbl(g,A(HSCX,0)[0],A(0,0)[1]+4,'散热片 64×18×8','#f8fafc','center');
  } else {
    lbl(g,A((-LX+XM)/2,0)[0],A(0,0)[1]+4,'金属','#41505f','center');
  }
  lbl(g,A((XM+XP)/2 ,0)[0],A(0,0)[1]+4,'塑料','#dfe6ee','center');
  lbl(g,A((XP+LX)/2 ,0)[0],A(0,0)[1]+4,'拉环',v.key==='green'?'#0b4a22':(v.key==='yellow'?'#3a2b00':'#fff'),'center');
  const yTop=A(0,S.W/2)[1], yBot=A(0,-S.W/2)[1];
  const yUp=yTop-26;
  leader(g,A(HY0,HW/2)[0],yTop,A(HY0,HW/2)[0],yUp);
  leader(g,A(HY1,HW/2)[0],yTop,A(HY1,HW/2)[0],yUp);
  dimH(g,A(HY0,0)[0],A(HY1,0)[0],yUp,'孔 '+(HY1-HY0).toFixed(1)+' × '+HW.toFixed(1));
  if(v.heatsink){
    leader(g,A(HS.x0,HS.W/2)[0],yTop,A(HS.x0,HS.W/2)[0],yUp);
    leader(g,A(HS.x1,HS.W/2)[0],yTop,A(HS.x1,HS.W/2)[0],yUp);
    dimH(g,A(HS.x0,0)[0],A(HS.x1,0)[0],yUp,'散热片 '+HS.L.toFixed(0)+'×'+HS.W.toFixed(0));
  }
  dimH(g,A(-LX,0)[0],A(LX,0)[0],yBot+22,S.L.toFixed(1)+' (总长)');
  dimV(g,yBot,yTop,A(-LX,0)[0]-22,S.W.toFixed(2),-1);
  note(g,12,h-22,'拉环孔 '+((HY1-HY0)).toFixed(1)+'×'+HW.toFixed(1)+' · 两端各留 '+(S.L*S.holeLip).toFixed(1)+' · 通孔 · '+v.label+'高 '+RH.toFixed(1)+' ('+(v.key==='green'?'底边齐平':'顶面平齐')+')'
       +(v.heatsink?' · 顶面散热片 64×18×8: 7 翅片×1.4, 槽 '+HS.gap.toFixed(2)+' (沿 X 长条)':''));
}

/* ---------- 左视 Y–Z ---------- */
function drawSide(v,ids){
  const {g,w,h}=setup(ids.sd);
  const pad={l:84,r:96,t:52,b:96};
  const F=mkFit(V.Sd,v.all,w,h,pad);
  const A=(y,z)=>F.P([0,y,z]);
  poly(g,[A(-S.W/2,0),A(S.W/2,0),A(S.W/2,S.H),A(-S.W/2,S.H)],CMT,CE,1.4);
  // 远端拉环: 高 3mm; 绿=底部 / 红·黄=顶部平齐 (虚线表示在后面)
  const ringCol=v.key==='green'?'rgba(46,224,95,.55)':(v.key==='yellow'?'rgba(242,195,26,.60)':'rgba(229,72,77,.60)');
  poly(g,[A(-S.W/2,v.z0),A(S.W/2,v.z0),A(S.W/2,v.z1),A(-S.W/2,v.z1)],ringCol,v.edge,1.2,[6,4]);
  // 黄色变体: 顶面散热片侧剖 18 宽 × 8 高 (基板 2 + 7 翅片 6)
  if(v.heatsink){
    poly(g,[A(-HS.W/2,S.H),A(HS.W/2,S.H),A(HS.W/2,S.H+HS.base),A(-HS.W/2,S.H+HS.base)],'#252b31','#0f1419',1.2);
    hsFinYs().forEach((yc,k)=>{
      poly(g,[A(yc-HS.finT/2,S.H+HS.base),A(yc+HS.finT/2,S.H+HS.base),A(yc+HS.finT/2,HS.z1),A(yc-HS.finT/2,HS.z1)],
           k%2?'#3d4752':'#343c45','#0f1419',.9);
    });
    dimV(g,A(0,S.H)[1],A(0,HS.z1)[1],A(S.W/2,0)[0]+24,'8',1);
  }
  lbl(g,A(0,v.topZ)[0],A(0,v.topZ)[1]-10,'远端'+v.label+' (高 '+RH.toFixed(1)+', '+(v.key==='green'?'底边平行':'顶面平齐')+')',v.edge,'center');
  dimV(g,A(0,v.z0)[1],A(0,v.z1)[1],A(-S.W/2,0)[0]-26,RH.toFixed(1),-1);
  dimH(g,A(-S.W/2,0)[0],A(S.W/2,0)[0],A(0,0)[1]+22,S.W.toFixed(2));
  note(g,12,h-24, v.heatsink
       ? '本体 22.58×10 · 黄拉环高 3.0 · 顶面散热片 18×8 (7 翅片)'
       : '本体 '+S.W.toFixed(2)+' × '+S.H.toFixed(1)+' · '+v.label+'高 '+RH.toFixed(1)+' ('+(v.key==='green'?'底边齐平':'顶面平齐, 底边平行')+')');
}

/* ---------- 轴测 ---------- */
function _hull(pts){
  const P=pts.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const cross=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const lo=[];for(const p of P){while(lo.length>=2&&cross(lo[lo.length-2],lo[lo.length-1],p)<=0)lo.pop();lo.push(p);}
  const up=[];for(let i=P.length-1;i>=0;i--){const p=P[i];while(up.length>=2&&cross(up[up.length-2],up[up.length-1],p)<=0)up.pop();up.push(p);}
  lo.pop();up.pop();return lo.concat(up);
}
function drawIso(v,ids){
  const {g,w,h}=setup(ids.is);
  const pad={l:54,r:54,t:40,b:54};
  const F=mkFit(V.Is,v.all,w,h,pad);
  v.parts.forEach(p=>{
    const items=[];
    FACES.forEach((f,fi)=>items.push({p:f.map(k=>F.P(p.pts[k])),
      d:f.reduce((a,k)=>a+V.Is.d(p.pts[k]),0)/4, fill:(fi===1?p.top:p.col)}));
    items.sort((a,b)=>a.d-b.d);
    items.forEach(it=>poly(g,it.p,it.fill,CE,0.9));
  });
  const hp=[[HY0,-HW/2],[HY1,-HW/2],[HY1,HW/2],[HY0,HW/2]].map(q=>F.P([q[0],q[1],v.z1+0.05]));
  poly(g,hp,v.hole,v.hole,1);
  lbl(g,w/2,h-12, v.heatsink
       ? '黄拉环 3.0 + 顶面散热片 64×18×8 (7 翅片)'
       : '金属壳 → 塑料尾 → '+v.label+' (高 '+RH.toFixed(1)+' mm, '+(v.key==='green'?'底边与本体底边平行':'顶面与本体上表面平齐')+')','#5c6672','center');
}
function drawAll(){
  drawFront(VAR.green,IDS.green); drawTop(VAR.green,IDS.green); drawSide(VAR.green,IDS.green); drawIso(VAR.green,IDS.green);
  drawFront(VAR.red,IDS.red);     drawTop(VAR.red,IDS.red);     drawSide(VAR.red,IDS.red);     drawIso(VAR.red,IDS.red);
  drawFront(VAR.yellow,IDS.yellow); drawTop(VAR.yellow,IDS.yellow); drawSide(VAR.yellow,IDS.yellow); drawIso(VAR.yellow,IDS.yellow);
}
window.addEventListener('resize',()=>{clearTimeout(window.__t);window.__t=setTimeout(drawAll,120);});
drawAll();
/* 复制: 右键单图 / 按钮四联 */
const CANV={iFr:'cFr',iSd:'cSd',iTp:'cTp',iIs:'cIs'};
Object.entries(CANV).forEach(([img,id])=>{
  const el=document.getElementById(img);
  el.addEventListener('contextmenu',e=>{e.preventDefault();
    const c=document.getElementById(id);
    c.toBlob(b=>{navigator.clipboard&&navigator.clipboard.write?navigator.clipboard.write([new ClipboardItem({'image/png':b})]):0;});
  });
});
document.getElementById('bCopy').onclick=()=>{
  const rows=(ONLY_RED?[['rFr','rSd','rTp','rIs'],['yFr','ySd','yTp','yIs']]:[['cFr','cSd','cTp','cIs'],['rFr','rSd','rTp','rIs']]).map(r=>r.map(i=>document.getElementById(i)));
  const W=Math.max(...rows.map(r=>r.reduce((a,c)=>a+c.width,0))), H=rows.reduce((a,r)=>a+Math.max(...r.map(c=>c.height)),0);
  const o=document.createElement('canvas'); o.width=W; o.height=H;
  const g=o.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,W,H);
  let y=0; rows.forEach(r=>{ let x=0; const rh=Math.max(...r.map(c=>c.height)); r.forEach(c=>{g.drawImage(c,x,y); x+=c.width;}); y+=rh; });
  o.toBlob(b=>{ if(navigator.clipboard&&window.ClipboardItem){
      navigator.clipboard.write([new ClipboardItem({'image/png':b})]).then(
        ()=>{document.getElementById('bCopy').textContent='✅ 已复制';setTimeout(()=>document.getElementById('bCopy').textContent='📋 复制整图',1500);},
        ()=>{const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='space_ee.png';a.click();});
    } else {const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='space_ee.png';a.click();} });
};
</script></body></html>
"""


# ── 黄色拉环光模块 + 顶面散热片 单独三视图页 (/space/modyellow) ──
_YELLOW_CSS = """
 body.yellowonly .wrap.gwrap, body.yellowonly .wrap.rwrap, body.yellowonly .sec.rsec{display:none}
 body.yellowonly .sec.ysec{display:block}
 body.yellowonly .wrap.ywrap{display:grid;height:calc(100vh - 110px);min-height:520px}
"""
YELLOW_HTML = (MOD_HTML
    .replace('<title>space/mod · 光模块 MOD30 149.7×22.58×10 (金属 / 塑料尾 / 绿/红拉环)</title>',
             '<title>space/modyellow · 黄色拉环光模块 + 顶面散热片 三视图</title>')
    .replace('</style>', _YELLOW_CSS + '</style>')
    .replace('<h1>space/mod · <span id="nm">光模块 (绿拉环 / 红拉环)</span></h1>',
             '<h1>space/modyellow · <span id="nm">黄色拉环光模块 + 顶面散热片</span></h1>')
    .replace('红/黄拉环顶面平齐', '黄拉环顶面与本体上表面平齐')
    .replace("const ONLY_RED = /modred/.test(location.pathname) || Q.get('ring')==='red' || Q.get('only')==='red';",
             "const ONLY_RED = /modred/.test(location.pathname) || Q.get('ring')==='red' || Q.get('only')==='red';\nconst ONLY_YELLOW = /modyellow/.test(location.pathname) || Q.get('only')==='yellow';\nif(ONLY_YELLOW){ document.body.classList.add('yellowonly'); }")
    .replace("const rows=(ONLY_RED?[['rFr','rSd','rTp','rIs'],['yFr','ySd','yTp','yIs']]:[['cFr','cSd','cTp','cIs'],['rFr','rSd','rTp','rIs']]).map",
             "const rows=(ONLY_YELLOW?[['yFr','ySd','yTp','yIs']]:(ONLY_RED?[['rFr','rSd','rTp','rIs'],['yFr','ySd','yTp','yIs']]:[['cFr','cSd','cTp','cIs'],['rFr','rSd','rTp','rIs']])).map")
)


def render(qs=None):
    return MOD_HTML


def spec():
    return SPEC


if __name__ == "__main__":
    print(SPEC["name"], SPEC["model"], SPEC["pn"])

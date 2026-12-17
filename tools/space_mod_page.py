#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/mod 页面 — 光模块 (绿拉环) 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-12): 「http://…/space/tray/scene 将这个场景的绿色光模块, 单独做一个三视图」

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
    "note": "与 /space/tray 30 槽同一份几何; 拉环 28% 为 2026-11-16 老倪定的可辨识口径",
}


MOD_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/mod · 光模块 MOD30 149.7×22.58×10 (金属 / 塑料尾 / 绿拉环)</title>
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
 .wrap{display:grid;grid-template-columns:1fr 1fr 1fr;grid-template-rows:1.25fr 1fr;gap:10px;padding:10px;height:calc(100vh - 50px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-column:1 / span 3}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/mod · <span id="nm">光模块 (绿拉环)</span></h1>
  <span class="tag">MOD30 <span class="val" id="vL"></span>×<span class="val" id="vW"></span>×<span class="val" id="vH"></span>
    ‖ 金属 <span class="val" id="vM"></span> / 塑料 <span class="val" id="vP"></span> / 绿拉环 <span class="val" id="vR"></span> (高 <span class="val" id="vRH"></span>)
    ‖ 拉环孔 <span class="val" id="vHL"></span>×<span class="val" id="vHW"></span> ‖ 与 /space/tray 30 槽同源</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制整张四联图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT, 沿 −Y 看) · X–Z · 长度分段</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>俯视图 (TOP) · X–Y · 三段与拉环孔</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE, 沿 +X 看) · Y–Z</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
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
const PARTS=[
  {pts:boxC((-LX+XM)/2,0,SEGM,S.W,0,S.H), col:CMT,  top:CMP },   // 金属壳
  {pts:boxC((XM+XP)/2 ,0,SEGP,S.W,0,S.H), col:CPT,  top:CPP },   // 塑料尾
  {pts:boxC((XP+LX)/2 ,0,SEGR,S.W,0,RH ), col:CRG,  top:CRGT},   // 绿拉环 (高 3, 底边 z=0 与模块底边平行)
];
const ALL=PARTS.flatMap(p=>p.pts);
/* ---------- 主视 X–Z: 三段 + 高度台阶 ---------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad={l:96,r:104,t:52,b:104};
  const F=mkFit(V.Fr,ALL,w,h,pad);
  const A=(x,z)=>F.P([x,0,z]);
  const zOf=z=>A(0,z)[1];
  // 金属
  poly(g,[A(-LX,0),A(XM,0),A(XM,S.H),A(-LX,S.H)],CMT,CE,1.4);
  // 塑料尾
  poly(g,[A(XM,0),A(XP,0),A(XP,S.H),A(XM,S.H)],CPT,CE,1.4);
  // 绿拉环 (顶面高出本体)
  poly(g,[A(XP,0),A(LX,0),A(LX,RH),A(XP,RH)],CRG,'#1d7a3a',1.4);
  // 拉环孔 (俯视通孔; 前视用虚线示意其边界)
  poly(g,[A(HY0,0),A(HY1,0),A(HY1,RH),A(HY0,RH)],'rgba(13,47,22,.16)',CHO,1,[5,4]);
  // 分界缝
  g.strokeStyle=CSEAM;g.lineWidth=1.4;
  [[XM],[XP]].forEach(([x])=>{const p0=A(x,0),p1=A(x,S.H);g.beginPath();g.moveTo(p0[0],p0[1]);g.lineTo(p1[0],p1[1]);g.stroke();});
  // 段标签
  lbl(g,A((-LX+XM)/2,S.H)[0],A(0,S.H)[1]-9,'金属壳 '+SEGM.toFixed(1),'#41505f','center');
  lbl(g,A((XM+XP)/2 ,S.H)[0],A(0,S.H)[1]-9,'塑料尾 '+SEGP.toFixed(1),'#41505f','center');
  lbl(g,A((XP+LX)/2 ,S.H)[0],A(0,S.H)[1]-9,'绿拉环 '+SEGR.toFixed(1),'#1d7a3a','center');
  // 尺寸
  const by=A(0,0)[1];
  dimH(g,A(-LX,0)[0],A(XM,0)[0],by+20,SEGM.toFixed(1));
  dimH(g,A(XM,0)[0], A(XP,0)[0],by+20,SEGP.toFixed(1));
  dimH(g,A(XP,0)[0], A(LX,0)[0],by+20,SEGR.toFixed(1));
  dimH(g,A(-LX,0)[0],A(LX,0)[0],by+44,S.L.toFixed(1)+' (总长)');
  dimV(g,zOf(0),zOf(S.H),A(-LX,0)[0]-26,S.H.toFixed(1),-1);
  dimV(g,zOf(0),zOf(RH ),A(LX,0)[0]+24,RH.toFixed(1),1);
  dimV(g,zOf(RH),zOf(S.H),A(LX,0)[0]+50,(S.H-RH).toFixed(1)+' 低','1');
  // 注记
  note(g,14,h-40,'分段取 8797 MOD30: 金属 0–52% · 塑料 52–72% · 绿拉环 72–100% (拉环高 '+RH.toFixed(1)+' mm, 底边与模块底边平行/齐平, 顶面低于本体 '+(S.H-RH).toFixed(1)+' mm)');
  note(g,14,h-23,'真源: tools/web/tcp-ar.html MOD30 (L 149.7 · W 22.58 · H 10) = /space/tray 30 槽同一份几何; 原 ring_h 13.2 是顶面口径, 拉环厚度按 3.0mm');
}

/* ---------- 俯视 X–Y: 三段 + 拉环孔 ---------- */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const pad={l:44,r:44,t:66,b:66};
  const F=mkFit(V.Tp,ALL,w,h,pad);
  const A=(x,y)=>F.P([x,y,0]);
  poly(g,[A(-LX,-S.W/2),A(XM,-S.W/2),A(XM,S.W/2),A(-LX,S.W/2)],CMT,CE,1.3);
  poly(g,[A(XM,-S.W/2),A(XP,-S.W/2),A(XP,S.W/2),A(XM,S.W/2)],CPT,CE,1.3);
  poly(g,[A(XP,-S.W/2),A(LX,-S.W/2),A(LX,S.W/2),A(XP,S.W/2)],CRG,'#1d7a3a',1.3);
  poly(g,[A(HY0,-HW/2),A(HY1,-HW/2),A(HY1,HW/2),A(HY0,HW/2)],CHO,CHO,1);
  // 段名 (带内短标签)
  lbl(g,A((-LX+XM)/2,0)[0],A(0,0)[1]+4,'金属','#41505f','center');
  lbl(g,A((XM+XP)/2 ,0)[0],A(0,0)[1]+4,'塑料','#dfe6ee','center');
  lbl(g,A((XP+LX)/2 ,0)[0],A(0,0)[1]+4,'拉环','#0b4a22','center');
  // 孔尺寸: 引到上方空白 (注意 +Y 在屏幕上是"上")
  const yTop=A(0,S.W/2)[1], yBot=A(0,-S.W/2)[1];
  const yUp=yTop-26;
  leader(g,A(HY0,HW/2)[0],yTop,A(HY0,HW/2)[0],yUp);
  leader(g,A(HY1,HW/2)[0],yTop,A(HY1,HW/2)[0],yUp);
  dimH(g,A(HY0,0)[0],A(HY1,0)[0],yUp,'孔 '+(HY1-HY0).toFixed(1)+' × '+HW.toFixed(1));
  // 总长 / 宽
  dimH(g,A(-LX,0)[0],A(LX,0)[0],yBot+22,S.L.toFixed(1)+' (总长)');
  dimV(g,yBot,yTop,A(-LX,0)[0]-22,S.W.toFixed(2),-1);
  note(g,12,h-22,'拉环孔 '+((HY1-HY0)).toFixed(1)+'×'+HW.toFixed(1)+' (沿长边居中, 两端各留 '+(S.L*S.holeLip).toFixed(1)+') · 俯视为通孔');
}

/* ---------- 左视 Y–Z ---------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad={l:84,r:96,t:52,b:96};
  const F=mkFit(V.Sd,ALL,w,h,pad);
  const A=(y,z)=>F.P([0,y,z]);
  poly(g,[A(-S.W/2,0),A(S.W/2,0),A(S.W/2,S.H),A(-S.W/2,S.H)],CMT,CE,1.4);
  // 远端拉环: 只占底部 3mm 高, 底边与本体底边平行/齐平 (虚线表示在后面)
  poly(g,[A(-S.W/2,0),A(S.W/2,0),A(S.W/2,RH),A(-S.W/2,RH)],'rgba(46,224,95,.55)','#1d7a3a',1.2,[6,4]);
  lbl(g,A(0,S.H)[0],A(0,S.H)[1]-10,'远端绿拉环 (高 '+RH.toFixed(1)+', 底边平行)','#1d7a3a','center');
  dimV(g,A(0,0)[1],A(0,RH)[1],A(-S.W/2,0)[0]-26,RH.toFixed(1),-1);
  dimH(g,A(-S.W/2,0)[0],A(S.W/2,0)[0],A(0,0)[1]+22,S.W.toFixed(2));
  note(g,12,h-24,'本体截面 '+S.W.toFixed(2)+' × '+S.H.toFixed(1)+' · 绿拉环高 '+RH.toFixed(1)+' (底边与本体底边平行/齐平)');
}

/* ---------- 轴测 ---------- */
function _hull(pts){
  const P=pts.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const cross=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const lo=[];for(const p of P){while(lo.length>=2&&cross(lo[lo.length-2],lo[lo.length-1],p)<=0)lo.pop();lo.push(p);}
  const up=[];for(let i=P.length-1;i>=0;i--){const p=P[i];while(up.length>=2&&cross(up[up.length-2],up[up.length-1],p)<=0)up.pop();up.push(p);}
  lo.pop();up.pop();return lo.concat(up);
}
function drawIso(){
  const {g,w,h}=setup('cIs');
  const pad={l:54,r:54,t:40,b:54};
  const F=mkFit(V.Is,ALL,w,h,pad);
  PARTS.forEach(p=>{
    const items=[];
    FACES.forEach((f,fi)=>items.push({p:f.map(k=>F.P(p.pts[k])),
      d:f.reduce((a,k)=>a+V.Is.d(p.pts[k]),0)/4, fill:(fi===1?p.top:p.col)}));
    items.sort((a,b)=>a.d-b.d);
    items.forEach(it=>poly(g,it.p,it.fill,CE,0.9));
  });
  // 拉环孔 (顶面)
  const hp=[[HY0,-HW/2],[HY1,-HW/2],[HY1,HW/2],[HY0,HW/2]].map(q=>F.P([q[0],q[1],RH+0.05]));
  poly(g,hp,CHO,CHO,1);
  lbl(g,w/2,h-12,'金属壳 → 塑料尾 → 绿拉环 (拉环高 '+RH.toFixed(1)+' mm, 底边与本体底边平行)','#5c6672','center');
}
function drawAll(){drawFront();drawSide();drawTop();drawIso();}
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
  const ids=['cFr','cSd','cTp','cIs'], cs=ids.map(i=>document.getElementById(i));
  const W=cs.reduce((a,c)=>a+c.width,0), H=Math.max(...cs.map(c=>c.height));
  const o=document.createElement('canvas'); o.width=W; o.height=H;
  const g=o.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,W,H);
  let x=0; cs.forEach(c=>{g.drawImage(c,x,0); x+=c.width;});
  o.toBlob(b=>{ if(navigator.clipboard&&window.ClipboardItem){
      navigator.clipboard.write([new ClipboardItem({'image/png':b})]).then(
        ()=>{document.getElementById('bCopy').textContent='✅ 已复制';setTimeout(()=>document.getElementById('bCopy').textContent='📋 复制整图',1500);},
        ()=>{const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='space_ee.png';a.click();});
    } else {const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='space_ee.png';a.click();} });
};
</script></body></html>
"""


def render(qs=None):
    return MOD_HTML


def spec():
    return SPEC


if __name__ == "__main__":
    print(SPEC["name"], SPEC["model"], SPEC["pn"])

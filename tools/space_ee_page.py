#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/ee 页面 — 吸盘末端执行器 (Festo OVEH + VAS-15) 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-12): 「参考这个(费斯托 OVEH + ESG/ESS 吸盘方案), 你来找一个实际的吸盘末端执行器,
在 space 路径下, 增加一个吸盘末端执行器的三视图」

实测选型 (全部取厂商样本, 不猜):
  · 真空发生器  Festo OVEH-10-H-Q6-G18-UA-C-PNLK-R12-HRC   订货号 8205189
      尺寸 B1×B2×H1 = 107.3 × 50 × 49.6 mm · 重 415 g
      真空度 92% · 抽气量 18 l/min(@大气) · 拉伐尔 0.95 mm
      气源 Q6 (⌀6 管) · 真空口 G1/8 · 电气 M8x1 8针 (R12 插头, 直角出线 0.3 m) · 过滤 40 µm
      机器人接口 ISO 9409-1-50-4-M6 (PCD 50, 4×M6) —— 珞石 xMate CR 系列末端即此规格, 免转接板
      来源: festo.com/media/catalog/297464_documentation.pdf (真空產生器 OVEH, 尺寸表 + 订货表)
  · 真空吸盘    Festo VAS-15-1/8-PUR-B   订货号 1396087
      ⌀15 · 总长 L=20 · 螺纹 G1/8 · 吸持力 8.5 N @ -0.7 bar · 有效直径 12.4 · 容积 0.228 cm³
      高度补偿 1.2 mm · 重 11 g · PUR 蓝色
      来源: festo.com VAS/VASB 样本 (尺寸表: D2=15, L=20, L1=12, L2=4.7, L3=15.3)
  · 机器人端法兰  标准 ISO 9409-1-50-4-M6 (⌀63 盘 + ⌀50 h7 止口) —— 标准件, 非 Festo 供货范围
  · 负载          EOAT 自重 415 + 11 = 426 g (+ 光模块 约 20 g)
  · 工件          光模块 149.7 × 22.58 × 10 (本项目 MOD30 口径, 与 8797 一致)

坐标: z=0 = 法兰安装面 (tool0), 工具向下悬挂; 单位 mm。
"""

SPEC = {
    "name": "吸盘末端执行器 (Festo OVEH)",
    "model": "OVEH-10-H-Q6-G18-UA-C-PNLK-R12-HRC",
    "pn": "8205189",
    "flD": 63.0, "flT": 12.0, "pcd": 50.0,          # 机器人端法兰 (ISO 9409-1-50-4-M6)
    "b1": 107.3, "b2": 50.0, "h1": 49.6,            # OVEH 本体
    "cupD": 15.0, "cupL": 20.0,                     # VAS-15
    "modL": 149.7, "modW": 22.58, "modT": 10.0,     # 光模块
    "weight": 415, "cupWeight": 11, "force": 8.5,
    "src": "Festo 297464 OVEH 尺寸表 / VAS-VASB 样本",
    "note": "OVEH 107.3×50×49.6 415g · VAS-15 ⌀15 L20 8.5N · ISO 9409-1-50-4-M6 (PCD50 4×M6)",
}

EE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/ee · 吸盘末端执行器 Festo OVEH 107.3×50×49.6 + VAS-15 ⌀15</title>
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
 .wrap{display:grid;grid-template-columns:1fr 1fr .96fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 50px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pSd{grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/ee · <span id="nm">吸盘末端执行器</span></h1>
  <span class="tag">OVEH <span class="val" id="vB1"></span>×<span class="val" id="vB2"></span>×<span class="val" id="vH1"></span> · 415 g · 92% · 18 L/min
    ‖ 吸盘 VAS-15 φ<span class="val" id="vCD"></span> L<span class="val" id="vCL"></span> · 8.5 N ‖ 法兰 ISO 9409-1-50-4-M6 (PCD <span class="val" id="vP"></span> · 4×M6)</span>
  <a class="btn" href="/space/ee4" style="text-decoration:none;color:inherit" title="4 个 VAS-15 沿Y并列, 一吸盘吸1个光模块(共4个), 间距 26–40 mm 可调">4吸盘并列 →</a>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT, 沿 −Y 看) · X–Z</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE, 沿 +X 看) · Y–Z</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p"><h2>俯视图 (TOP) · X–Y · 法兰 PCD 与吸盘位置</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={flD:63,flT:12,pcd:50,b1:107.3,b2:50,h1:49.6,cupD:15,cupL:20,modL:149.7,modW:22.58,modT:10};
["flD","flT","pcd","b1","b2","h1","cupD","cupL","modL","modW","modT"]
  .forEach(k=>{const v=parseFloat(Q.get(k)); if(isFinite(v)) S[k]=v;});
vB1.textContent=S.b1; vB2.textContent=S.b2; vH1.textContent=S.h1;
vCD.textContent=S.cupD; vCL.textContent=S.cupL; vP.textContent=S.pcd;

/* ── 层高 (z=0 = 法兰面, 工具向下) ── */
const Z_FL=-S.flT;                       // 法兰下沿
const Z_BOT=Z_FL-S.h1;                   // OVEH 下沿
const Z_CUP=Z_BOT-S.cupL;                // 吸盘唇口 (= 工件上表面)
const Z_MOD=Z_CUP-S.modT;                // 工件下表面
const HALL=-(Z_MOD);                     // 总高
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
  {k:'fl',  name:'机器人法兰 ⌀63 × 12 (ISO 9409-1-50-4-M6)', pts:null, col:'--steel', top:'--steel2'},
  {k:'oveh',name:'OVEH 真空发生器 107.3×50×49.6 · 415 g', pts:null, col:'--body', top:'--body2'},
  {k:'cup', name:'VAS-15 吸盘 ⌀15 · L20 · G1/8', pts:null, col:'--rub', top:'--rub'},
  {k:'mod', name:'光模块 149.7×22.58×10', pts:null, col:'--mod', top:'--modEdge'}
];
PARTS[0].pts=boxC(0,0,S.flD,S.flD,0,Z_FL);
PARTS[1].pts=boxC(0,0,S.b1,S.b2,Z_FL,Z_BOT);
PARTS[2].pts=boxC(0,0,S.cupD,S.cupD,Z_BOT,Z_CUP);
PARTS[3].pts=boxC(0,0,S.modL,S.modW,Z_CUP,Z_MOD);
const ALL=PARTS.flatMap(p=>p.pts);

/* ═════════════ 主视: X–Z ═════════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad={l:118,r:74,t:48,b:96};
  const F=mkFit(V.Fr,ALL,w,h,pad);
  const A=(x,z)=>F.xy(x,z);
  // 各部件正投影矩形 (按 z 从下往上画)
  const rect=(cx,w2,z0,z1,col)=>{
    const p=[[cx-w2/2,z0],[cx+w2/2,z0],[cx+w2/2,z1],[cx-w2/2,z1]].map(q=>A(q[0],q[1]));
    poly(g,p,C(col),C('--edge'),1.2);
  };
  rect(0,S.modL,Z_MOD,Z_CUP,'--mod');                // 光模块 (最外侧)
  rect(0,S.flD,Z_FL,0,'--steel');
  rect(0,S.b1,Z_BOT,Z_FL,'--body');
  // 吸盘 (梯形: 上窄下宽)
  const cw=S.cupD/2, sw=cw*0.42;
  poly(g,[A(-sw,Z_BOT),A(sw,Z_BOT),A(cw,Z_CUP),A(-cw,Z_CUP)],C('--rub'),C('--edge'),1.2);
  poly(g,[A(-cw,Z_CUP),A(cw,Z_CUP),A(cw,Z_CUP+2.2),A(-cw,Z_CUP+2.2)],C('--rub'),C('--edge'),1);  // 唇口
  // OVEH 面板细节: 2 位数码窗 + 2 个 LED + 2 个按键
  const dp=[[-34,26,-24,4],[-14,22,-24,4],[6,10,-24,-16],[22,10,-24,-16]];
  dp.forEach(([x0,x1,z0,z1])=>poly(g,[A(x0,z0),A(x1,z0),A(x1,z1),A(x0,z1)],'#0f151b',C('--edge'),1));
  // 气源 Q6 接头 (右上)  +  消音器 (左上)
  poly(g,[A(30,Z_FL),A(40,Z_FL),A(40,Z_FL-14),A(30,Z_FL-14)],C('--steel2'),C('--edge'),1);
  poly(g,[A(30,Z_FL-14),A(40,Z_FL-14),A(40,Z_FL-20),A(30,Z_FL-20)],'#111a22',C('--edge'),1);
  // 电缆出口 (右下, M8 直角)
  poly(g,[A(-46,Z_BOT),A(-30,Z_BOT),A(-30,Z_BOT+12),A(-46,Z_BOT+12)],'#111a22',C('--edge'),1);
  // 台面/工件基准线
  const y0=A(0,Z_MOD)[1];
  g.strokeStyle='#c6ced8';g.lineWidth=1;g.beginPath();g.moveTo(A(-96,Z_MOD)[0],y0);g.lineTo(w-10,y0);g.stroke();
  // 尺寸
  const zOf=z=>A(0,z)[1];
  const xR=A(S.b1/2,0)[0];
  dimV(g,zOf(0),zOf(Z_BOT),A(-S.b1/2,0)[0]-26,'49.6',-1);
  dimV(g,zOf(Z_FL),zOf(0),A(-S.b1/2,0)[0]-6,'12',-1);
  dimV(g,zOf(Z_BOT),zOf(Z_CUP),xR+16,'20',1);
  dimV(g,zOf(Z_CUP),zOf(Z_MOD),xR+16,'10',1);
  dimV(g,zOf(0),zOf(Z_MOD),xR+52,'91.6',1);
  dimH(g,A(-S.b1/2,0)[0],A(S.b1/2,0)[0],y0+52,'107.3');
  dimH(g,A(-S.modL/2,0)[0],A(S.modL/2,0)[0],y0+30,'149.7 (光模块)');
  // 标注: 从本体左侧引出, 不压面板
  const lx=A(-S.b1/2,0)[0], lz1=zOf(Z_FL-14), lz2=zOf(Z_BOT+12);
  leader(g,lx-4,lz1,lx-26,lz1-10); lbl(g,lx-30,lz1-13,'OVEH-10-H · 415 g','#0b7f8b','right');
  leader(g,lx-4,lz2,lx-26,lz2+10); lbl(g,lx-30,lz2+18,'真空口 G1/8','#5c6672','right');
  lbl(g,A(S.b1/2,0)[0]+4,zOf(Z_FL)-6,'Q6 气源','#5c6672','left');
  lbl(g,A(0,Z_CUP+3)[0]+10,zOf(Z_CUP+3)-4,'VAS-15','#0b7f8b','left');
  lbl(g,A(0,(Z_CUP+Z_MOD)/2)[0],A(0,(Z_CUP+Z_MOD)/2)[1]+16,'光模块 10 mm','#5c6672','center');
  note(g,14,h-58,'结构: 法兰 → OVEH → VAS-15 → 工件');
  note(g,14,h-40,'法兰接口 ISO 9409-1-50-4-M6 (PCD50·4×M6), 外形 ⌀63×12 典型值');
  note(g,14,h-22,'真源: festo.com 297464 (OVEH) + VAS/VASB 样本');
}

/* ═════════════ 左视: Y–Z (沿 +X 看) ═════════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad={l:66,r:70,t:48,b:92};
  const F=mkFit(V.Sd,ALL,w,h,pad);
  const A=(y,z)=>F.xy(y,z);
  const rect=(cy,d,z0,z1,col)=>{
    poly(g,[[cy-d/2,z0],[cy+d/2,z0],[cy+d/2,z1],[cy-d/2,z1]].map(q=>A(q[0],q[1])),C(col),C('--edge'),1.2);
  };
  rect(0,S.modW,Z_MOD,Z_CUP,'--mod');
  rect(0,S.flD,Z_FL,0,'--steel');
  rect(0,S.b2,Z_BOT,Z_FL,'--body');
  const cw=S.cupD/2, sw=cw*0.42;
  poly(g,[A(-sw,Z_BOT),A(sw,Z_BOT),A(cw,Z_CUP),A(-cw,Z_CUP)],C('--rub'),C('--edge'),1.2);
  poly(g,[A(-cw,Z_CUP),A(cw,Z_CUP),A(cw,Z_CUP+2.2),A(-cw,Z_CUP+2.2)],C('--rub'),C('--edge'),1);
  // 侧面: M8 直角出线 (贴在本体上, 不伸出底面) + 气源 Q6
  poly(g,[A(-14,Z_BOT+26),A(-14,Z_BOT+10),A(-24,Z_BOT+10),A(-24,Z_BOT+26)],'#111a22',C('--edge'),1);
  g.strokeStyle='#111a22';g.lineWidth=3;g.beginPath();
  const p1=A(-24,Z_BOT+18),p2=A(-40,Z_BOT+18),p3=A(-40,Z_BOT+34);
  g.moveTo(p1[0],p1[1]);g.lineTo(p2[0],p2[1]);g.lineTo(p3[0],p3[1]);g.stroke();
  poly(g,[A(12,Z_FL-2),A(12,Z_FL-14),A(22,Z_FL-14),A(22,Z_FL-2)],C('--steel2'),C('--edge'),1);
  const y0=A(0,Z_MOD)[1];
  g.strokeStyle='#c6ced8';g.lineWidth=1;g.beginPath();g.moveTo(A(-46,Z_MOD)[0],y0);g.lineTo(w-10,y0);g.stroke();
  const zOf=z=>A(0,z)[1];
  dimV(g,zOf(0),zOf(Z_BOT),A(-S.b2/2-26,0)[0],'49.6',-1);
  dimV(g,zOf(0),zOf(Z_MOD),w-28,'91.6',1);
  dimH(g,A(-S.b2/2,0)[0],A(S.b2/2,0)[0],y0+50,'50');
  dimH(g,A(-S.modW/2,0)[0],A(S.modW/2,0)[0],y0+28,'22.58');
  lbl(g,A(0,Z_FL-22)[0],A(0,Z_FL-22)[1],'M8 8 针 · R12','#0b7f8b','center');
  note(g,14,h-24,'侧向尺寸: OVEH 宽 50 · 光模块宽 22.58 · 法兰 ⌀63');
}

/* ═════════════ 俯视: X–Y ═════════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const pad={l:52,r:52,t:40,b:62};
  const F=mkFit(V.Tp,ALL,w,h,pad);
  const A=(x,y)=>F.xy(x,y);
  // 工件 (被压在最下面, 虚线)
  poly(g,[A(-S.modL/2,-S.modW/2),A(S.modL/2,-S.modW/2),A(S.modL/2,S.modW/2),A(-S.modL/2,S.modW/2)],
       'rgba(195,206,219,.45)',C('--modEdge'),1,[5,4]);
  // 法兰 ⌀63
  poly(g,circle2(48,0,0,S.flD/2).map(p=>A(p[0],p[1])),'rgba(141,153,166,.22)',C('--steel'),1,[6,4]);
  // OVEH 本体
  poly(g,[A(-S.b1/2,-S.b2/2),A(S.b1/2,-S.b2/2),A(S.b1/2,S.b2/2),A(-S.b1/2,S.b2/2)],
       'rgba(42,51,63,.16)',C('--body'),1.4);
  // PCD 圆 + 4×M6
  g.setLineDash([6,4]);g.strokeStyle='#b4530a';g.lineWidth=1;
  g.beginPath();circle2(64,0,0,S.pcd/2).map(p=>A(p[0],p[1])).forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();g.stroke();g.setLineDash([]);
  [0,90,180,270].forEach(a=>{
    const r=S.pcd/2, cx=r*Math.cos(a*Math.PI/180), cy=r*Math.sin(a*Math.PI/180);
    poly(g,circle2(20,cx,cy,3).map(p=>A(p[0],p[1])),'#fff',C('--or'),1);
    poly(g,circle2(20,cx,cy,5).map(p=>A(p[0],p[1])),null,C('--or'),0.8,[2,2]);
  });
  // 吸盘 ⌀15
  poly(g,circle2(40,0,0,S.cupD/2).map(p=>A(p[0],p[1])),C('--rub'),C('--edge'),1.2);
  poly(g,circle2(40,0,0,S.cupD/2*0.55).map(p=>A(p[0],p[1])),null,'#63707d',0.8,[2,2]);
  // 尺寸
  const yb=A(0,-S.b2/2)[1];
  dimH(g,A(-S.b1/2,0)[0],A(S.b1/2,0)[0],yb+34,'107.3');
  const xl=A(-S.b1/2,0)[0];
  dimV(g,A(0,-S.b2/2)[1],A(0,S.b2/2)[1],xl-22,'50',-1);
  dimH(g,A(-S.flD/2,0)[0],A(S.flD/2,0)[0],A(0,S.flD/2)[1]-14,'⌀63');
  lbl(g,A(0,0)[0],A(0,0)[1]-6,'⌀15 吸盘','#0b7f8b','center');
  lbl(g,A(S.pcd/2,0)[0]+8,A(S.pcd/2,0)[1],'PCD50 · 4×M6','#b4530a','left');
  note(g,10,h-10,'工件 149.7×22.58 (虚线, 在吸盘正下方) · 吸盘 ⌀15 落在模块中线');
}

/* ═════════════ 轴测 ═════════════ */
function _hull(pts){
  const P=pts.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const cross=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const lo=[];for(const p of P){while(lo.length>=2&&cross(lo[lo.length-2],lo[lo.length-1],p)<=0)lo.pop();lo.push(p);}
  const up=[];for(let i=P.length-1;i>=0;i--){const p=P[i];while(up.length>=2&&cross(up[up.length-2],up[up.length-1],p)<=0)up.pop();up.push(p);}
  lo.pop();up.pop();return lo.concat(up);
}
/* 立式圆柱/圆台: 侧面用两圈点的凸包, 顶面画圆 */
function cylIso(F,cx,cy,r0,r1,z0,z1,side,top,n){
  n=n||36;
  const A0=circle2(n,cx,cy,r0).map(p=>F.P([p[0],p[1],z1]));
  const B0=circle2(n,cx,cy,r1).map(p=>F.P([p[0],p[1],z0]));
  return {side:_hull(A0.concat(B0)), cap:A0, fill:side, capFill:top};
}
function drawIso(){
  const {g,w,h}=setup('cIs');
  const pad={l:44,r:44,t:34,b:46};
  const F=mkFit(V.Is,ALL,w,h,pad);
  const box=(idx)=>{
    const p=PARTS[idx], items=[];
    FACES.forEach((f,fi)=>items.push({p:f.map(k=>F.P(p.pts[k])),
      d:f.reduce((a,k)=>a+V.Is.d(p.pts[k]),0)/4, fill:C(fi===1?p.top:p.col)}));
    items.sort((a,b)=>a.d-b.d);
    items.forEach(it=>poly(g,it.p,it.fill,C('--edge'),0.9));
  };
  // 由低到高画: 光模块 → 吸盘(圆台) → OVEH → 法兰(圆柱)
  box(3);
  const cup=cylIso(F,0,0,S.cupD/2,S.cupD/2*0.42,Z_BOT,Z_CUP,C('--rub'),'#2b333d');
  poly(g,cup.side,cup.fill,C('--edge'),0.9);
  poly(g,cup.cap,cup.capFill,C('--edge'),0.8);
  box(1);
  const fl=cylIso(F,0,0,S.flD/2,S.flD/2,0,Z_FL,C('--steel'),C('--steel2'),48);
  poly(g,fl.side,fl.fill,C('--edge'),0.9);
  poly(g,fl.cap,fl.capFill,C('--edge'),0.8);
  [0,90,180,270].forEach(a=>{
    const r=S.pcd/2, cx=r*Math.cos(a*Math.PI/180), cy=r*Math.sin(a*Math.PI/180);
    poly(g,circle2(16,cx,cy,3).map(p=>F.P([p[0],p[1],0])),'#e6ecf2',C('--edge'),0.7);
  });
  lbl(g,w/2,h-10,'OVEH + VAS-15 · 总高 91.6 mm (含光模块)','#5c6672','center');
}

/* ═════════════ 绘制 / 复制 ═════════════ */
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
    return EE_HTML


def spec():
    return SPEC


if __name__ == "__main__":
    print(SPEC["name"], SPEC["model"], SPEC["pn"])

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/ee4 页面 — 4 吸盘并列吸盘模组 (一吸盘一光模块, OVEH + 4×VAS-15 + 可调间距歧管条)

设计口径:
  · 沿用 /space/ee 的 OVEH-10-H (107.3×50×49.6, 415 g) 与 VAS-15 ⌀15 L20 (11 g, 8.5 N @ -0.7 bar)
  · 4 个 VAS-15 沿 Y 并列, 一吸盘对一光模块: 同时吸取 4 个 149.7×22.58×10 光模块 (长轴沿 X 平行排列)
    光模块宽 22.58, 所以吸盘间距沿 Y 定义; 间距可调 26–40 mm (等距联动, 4 个滑块独立锁紧可微调)
    - 最小 26 mm: 相邻光模块净距 3.42 mm; 滑块宽 20 → 滑块间隙 6 mm
    - 最大 40 mm: 模块中心 ±60, 模块外沿 ±71.29; 歧管条 Y 长 150 半长 75 → 端余量 3.71 mm
      (杯 ⌀15 仍居中落在各模块 22.58 宽度内, 单侧余量 3.79 mm)
  · OVEH 下加 150(Y)×30(X)×14 的 1 进 4 出分流歧管条 (6061 铝, 估算约 150 g), 底部 T 形长槽 + 4 个
    20(Y)×24(X)×18 吸盘滑块 (每个滑块 G1/8 口 + M4 锁紧 + O 形圈与条内真空腔密封); 总高仍 105.6 mm
  · 4 杯共用 1 台 OVEH-10 (18 L/min), 每杯 8.5 N @ -0.7 bar, 名义合计 34 N (实际随密封/平面度)
    ⚠ 共用真空腔: 4 杯需同时贴合 4 个模块; 若要单杯独立吸取/缺件判定, 需每杯加真空阀+压力开关
  · 法兰仍为 ISO 9409-1-50-4-M6 (PCD50, 4×M6)
坐标: z=0 = 法兰安装面 (tool0), 工具向下悬挂; 单位 mm。
"""

SPEC = {
    "name": "4 吸盘并列可调间距吸盘模组 (一吸盘一光模块: OVEH + 4×VAS-15 + 150 歧管条)",
    "model": "OVEH-10-H + 4×VAS-15-1/8-PUR-B + slotted manifold 150(Y)×30(X)×14 + 4×光模块",
    "pn": "8205189 + 4×1396087",
    "nCup": 4, "nModule": 4, "pitch": 35.0, "pitchMin": 26.0, "pitchMax": 40.0,
    "flD": 63.0, "flT": 12.0, "pcd": 50.0,
    "b1": 107.3, "b2": 50.0, "h1": 49.6,
    "barL": 150.0, "barW": 30.0, "barH": 14.0,
    "blkW": 20.0, "blkD": 24.0, "blkH": 18.0, "blkBelow": 8.0,
    "cupD": 15.0, "cupL": 20.0,
    "modL": 149.7, "modW": 22.58, "modT": 10.0,
    "weight": 415, "cupWeight": 11, "force": 8.5, "forceTotal": 34.0,
    "totalH": 105.6, "totalW": 630,
    "src": "Festo 297464 OVEH 尺寸表 / VAS-VASB 样本 / 150 长槽歧管条+滑块为设计补充",
    "note": "一吸盘一光模块: 4×VAS-15 沿Y并列吸4×光模块, 间距26–40mm可调(默认35), 名义吸力4×8.5=34N, 总高105.6, 歧管条质量估算",
}

EE4_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/ee4 · 4吸盘各吸1个光模块(共4个) · OVEH + 4×VAS-15 ⌀15 · 间距26–40</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --steel:#8d99a6;--steel2:#a7b3c0;--body:#2a333f;--body2:#3b4855;--edge:#6b7a8a;
       --rub:#1b2229;--mod:#c3cedb;--modEdge:#7f8c9b;--lens:#1d4ed8;--cu:#eab308}
 *{box-sizing:border-box}
 html{height:100%}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif;
      display:flex;flex-direction:column;min-height:100vh}
 header{display:flex;align-items:center;gap:10px;padding:9px 15px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap;flex:none}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer;text-decoration:none;color:inherit;display:inline-block}
 .btn:hover{background:#f2f6f8}
 .btn.on{border-color:var(--cy);color:var(--cy);font-weight:600}
 input[type=range]{width:120px;vertical-align:middle;accent-color:var(--cy)}
 .wrap{flex:1 1 auto;min-height:680px;display:grid;grid-template-columns:1fr 1fr .96fr;grid-template-rows:1.25fr 1fr;gap:10px;padding:10px 10px 6px}
 .cmp{flex:none;display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:0 10px 10px;height:300px}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04);min-height:0}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pSd{grid-row:span 2}
 canvas{display:block;width:100%;height:100%;visibility:hidden}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:fill;display:block;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/ee4 · <span id="nm">4 吸盘并列吸盘模组 · 一吸盘一光模块</span></h1>
  <span class="tag">OVEH <span class="val" id="vB1"></span>×<span class="val" id="vB2"></span>×<span class="val" id="vH1"></span> · 415 g
    ‖ 4× VAS-15 ⌀<span class="val" id="vCD"></span> L<span class="val" id="vCL"></span> · 间距 <span class="val" id="vPitch"></span> mm
    (可调 <span class="val" id="vPMin"></span>–<span class="val" id="vPMax"></span>) · 4 杯吸 4 个光模块 · 名义 34 N
    ‖ 歧管条 <span class="val" id="vBarL"></span>(Y)×30(X)×<span class="val" id="vBarH"></span> · 长槽滑块
    ‖ 法兰 PCD <span class="val" id="vP"></span> ‖ 总高 <span class="val" id="vHAll"></span> mm</span>
  <label class="tag" for="pitchRange">调间距</label>
  <input id="pitchRange" type="range" min="26" max="40" step="1" value="35" title="4 吸盘沿Y等距可调 26–40 mm (每杯吸1个光模块)">
  <button class="btn" id="bMin" title="最小间距 26 mm: 相邻光模块净距 3.42 mm, 滑块间隙 6 mm">最小 26</button>
  <button class="btn" id="bMax" title="最大间距 40 mm: 模块外沿 ±71.29 < 歧管条半长 75">最大 40</button>
  <a class="btn" href="/space/ee" title="返回单吸盘末端执行器 /space/ee">← 单吸盘</a>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT, 沿 −Y 看) · X–Z · 4 模块重合</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE, 沿 +X 看) · Y–Z · 4 吸盘各吸 1 个光模块</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p"><h2>俯视图 (TOP) · X–Y · 4 吸盘沿 Y 对 4 个光模块</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO · 低仰角) · 4 吸盘 / 4 光模块</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<div class="cmp">
  <div class="p"><h2>最小间距 26 mm (侧视局部) · 模块净距 3.42 · 外沿跨度 100.58</h2><canvas id="cMin"></canvas><img id="iMin" class="shot" alt="最小间距"></div>
  <div class="p"><h2>最大间距 40 mm (侧视局部) · 模块净距 17.42 · 外沿跨度 142.58</h2><canvas id="cMax"></canvas><img id="iMax" class="shot" alt="最大间距"></div>
</div>
<script>
const S={flD:63,flT:12,pcd:50,b1:107.3,b2:50,h1:49.6,barL:150,barW:30,barH:14,
         blkW:20,blkD:24,blkH:18,blkBelow:8,
         cupD:15,cupL:20,nCup:4,nModule:4,pitchMin:26,pitchMax:40,pitch:35,modL:149.7,modW:22.58,modT:10};
vB1.textContent=S.b1; vB2.textContent=S.b2; vH1.textContent=S.h1;
vCD.textContent=S.cupD; vCL.textContent=S.cupL; vP.textContent=S.pcd;
vPMin.textContent=S.pitchMin; vPMax.textContent=S.pitchMax; vBarL.textContent=S.barL; vBarH.textContent=S.barH;

/* ── 层高 (z=0 = 法兰面, 工具向下) ── */
const Z_FL=-S.flT;                 // -12.0   法兰下沿
const Z_BOT=Z_FL-S.h1;             // -61.6   OVEH 下沿
const Z_BAR=Z_BOT-S.barH;          // -75.6   歧管条下沿
const Z_BLK=Z_BAR-S.blkBelow;      // -83.6   滑块下沿 (滑块高18 跨入条内)
const Z_CUP=Z_BAR-S.cupL;          // -95.6   吸盘唇口 (= 工件上表面)
const Z_MOD=Z_CUP-S.modT;          // -105.6  工件下表面
const HALL=-(Z_MOD);
let PITCH=35, CUPY=[];
function setPitch(p){
  PITCH=Math.max(S.pitchMin,Math.min(S.pitchMax,Math.round(+p||35)));
  CUPY=[-1.5,-0.5,0.5,1.5].map(k=>k*PITCH);
  vPitch.textContent=PITCH;
}
const qPitch=parseFloat(new URLSearchParams(location.search).get('pitch'));
setPitch(isFinite(qPitch)?qPitch:S.pitch);
vHAll.textContent=HALL.toFixed(1);
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();

/* ── 基础工具 (与 space/ee 同一套) ── */
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2), host=cv.parentElement;
  const w=Math.max(2,(host.clientWidth||cv.clientWidth||320)-2), h=Math.max(2,(host.clientHeight||cv.clientHeight||240)-2);
  cv.width=w*dpr|0; cv.height=h*dpr|0; cv.style.width=w+'px'; cv.style.height=h+'px';
  const g=cv.getContext('2d'); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,w,h); return {g,w,h};
}
function snap(cid,iid){
  const cv=document.getElementById(cid), im=document.getElementById(iid);
  if(!cv||!im)return; im.src=cv.toDataURL('image/png');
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
  Is:{P:p=>[(p[0]-p[1])*Math.cos(Math.PI/6), p[2]-(p[0]+p[1])*0.15], d:p=>-(p[0]+p[1]+p[2])}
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

/* ── 几何 ── */
function boxC(cx,cy,w,d,z0,z1){
  const x0=cx-w/2,x1=cx+w/2,y0=cy-d/2,y1=cy+d/2;
  return [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]];
}
const FACES=[[0,1,2,3],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]];
const ALL=[];
function addBox(cx,cy,w,d,z0,z1){ ALL.push(...boxC(cx,cy,w,d,z0,z1)); }
[-60,-20,20,60].forEach(cy=>addBox(0,cy,S.cupD,S.cupD,Z_CUP,Z_BLK));
addBox(0,0,S.barW,S.barL,Z_BOT,Z_BAR);
[-60,-20,20,60].forEach(cy=>addBox(0,cy,S.blkD,S.blkW,Z_BLK,Z_BAR+10));
addBox(0,0,S.flD,S.flD,0,Z_FL);
addBox(0,0,S.b1,S.b2,Z_FL,Z_BOT);
[-60,-20,20,60].forEach(cy=>addBox(0,cy,S.modL,S.modW,Z_MOD,Z_CUP));

/* ═════════════ 主视: X–Z ═════════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad={l:62,r:62,t:48,b:142};
  const F=mkFit(V.Fr,ALL,w,h,pad);
  const A=(x,z)=>F.xy(x,z);
  const rect=(cx,w2,z0,z1,col)=>{
    poly(g,[A(cx-w2/2,z0),A(cx+w2/2,z0),A(cx+w2/2,z1),A(cx-w2/2,z1)],C(col),C('--edge'),1.2);
  };
  // 工件: 4 个光模块沿 Y 并列, 主视 (沿−Y) 投影重合, 画 1 个 149.7×10
  rect(0,S.modL,Z_MOD,Z_CUP,'--mod');
  // 歧管条: Y 长 150, 主视见 X 宽 30
  rect(0,S.barW,Z_BOT,Z_BAR,'--steel');
  // 滑块 (X 宽 24) + 吸盘: 4 个沿 Y 排在条下, 主视重合画 1 个
  const cw=S.cupD/2, sw=cw*0.42;
  poly(g,[A(-S.blkD/2,Z_BLK),A(S.blkD/2,Z_BLK),A(S.blkD/2,Z_BAR+10),A(-S.blkD/2,Z_BAR+10)],
       C('--steel2'),C('--edge'),1.0);
  poly(g,circle2(12,0,Z_BAR+1,1.7).map(p=>A(p[0],p[1])),'#f4f7fa',C('--edge'),0.7);
  poly(g,[A(-sw,Z_BLK),A(sw,Z_BLK),A(cw,Z_CUP),A(-cw,Z_CUP)],C('--rub'),C('--edge'),1.1);
  poly(g,[A(-cw,Z_CUP),A(cw,Z_CUP),A(cw,Z_CUP+2.2),A(-cw,Z_CUP+2.2)],C('--rub'),C('--edge'),0.9);
  poly(g,[A(-4.8,Z_BLK),A(4.8,Z_BLK),A(4.8,Z_BLK+5),A(-4.8,Z_BLK+5)],C('--steel2'),C('--edge'),0.8);
  // OVEH 本体
  rect(0,S.b1,Z_FL,Z_BOT,'--body2');
  // 面板细节: 2 位数码窗 + 2 LED + 2 按键
  const win=(x0,x1,z0,z1,fill)=>poly(g,[A(x0,z0),A(x1,z0),A(x1,z1),A(x0,z1)],fill,'#0f151b',0.9);
  win(-36,-20,Z_FL-12,Z_FL-26,'#0f151b');
  win(-14,2,Z_FL-12,Z_FL-26,'#0f151b');
  [ -18, -22 ].forEach(z=>{g.strokeStyle='#334155';g.lineWidth=0.7;g.beginPath();
    g.moveTo(A(-33,z)[0],A(-33,z)[1]);g.lineTo(A(-23,z)[0],A(-23,z)[1]);
    g.moveTo(A(-11,z)[0],A(-11,z)[1]);g.lineTo(A(0,z)[0],A(0,z)[1]);g.stroke();});
  win(15,19,Z_FL-14,Z_FL-18,'#22c55e');
  win(25,29,Z_FL-14,Z_FL-18,'#f59e0b');
  win(14,22,Z_FL-34,Z_FL-42,'#0f151b');
  win(28,36,Z_FL-34,Z_FL-42,'#0f151b');
  // 气源 Q6 (右侧) + M8 电缆出口 (左下)
  poly(g,[A(38,Z_FL-4),A(48,Z_FL-4),A(48,Z_FL-18),A(38,Z_FL-18)],C('--steel2'),C('--edge'),1);
  poly(g,[A(38,Z_FL-18),A(48,Z_FL-18),A(48,Z_FL-25),A(38,Z_FL-25)],'#111a22',C('--edge'),1);
  poly(g,[A(-48,Z_BOT+4),A(-37,Z_BOT+4),A(-37,Z_BOT+16),A(-48,Z_BOT+16)],'#111a22',C('--edge'),1);
  // 基准线
  const y0=A(0,Z_MOD)[1];
  g.strokeStyle='#c6ced8';g.lineWidth=1;g.beginPath();g.moveTo(A(-96,Z_MOD)[0],y0);g.lineTo(w-10,y0);g.stroke();
  // 尺寸
  const zOf=z=>A(0,z)[1];
  const xL=A(-S.modL/2,0)[0]-24;
  dimV(g,zOf(0),zOf(Z_MOD),xL,'105.6',-1);
  const xR=A(S.modL/2,0)[0]+18;
  dimV(g,zOf(Z_FL),zOf(Z_BOT),xR,'49.6',1);
  dimV(g,zOf(Z_BOT),zOf(Z_BAR),xR+22,'14',1);
  dimH(g,A(-S.modL/2,0)[0],A(S.modL/2,0)[0],y0+24,'149.7 (光模块)');
  dimH(g,A(-S.b1/2,0)[0],A(S.b1/2,0)[0],y0+48,'107.3 (OVEH)');
  dimH(g,A(-S.barW/2,0)[0],A(S.barW/2,0)[0],y0+72,'30 (歧管条宽)');
  const fmt=n=>String(Math.round(n*10)/10);
  note(g,14,h-126,'结构: 法兰 → OVEH → 150(Y)长槽歧管条 → 4×VAS-15 → 4×光模块');
  note(g,14,h-108,'一吸盘一模块: 4×光模块149.7×22.58×10 沿Y并列 (正视重合, 见左视/俯视)');
  note(g,14,h-90,`当前间距 ${PITCH}mm · 4模块中心 ±${fmt(PITCH/2)}/±${fmt(PITCH*1.5)} · 外杯中心距 ${fmt(PITCH*3)}`);
  note(g,14,h-72,'间距26–40: 最小模块净隙3.42 · 最大模块外沿±71.29(距条端3.71)');
  note(g,14,h-54,'歧管150(Y)×30(X)×14 · 滑块20(Y)×24(X)×18 M4 · 估算~150g');
  note(g,14,h-36,'4杯共用1台OVEH-10(18L/min) · 每杯8.5N/模块 · 单杯独立需加阀');
  note(g,14,h-18,'含4光模块约0.71kg (本体~0.63kg) · 总高105.6mm');
  snap('cFr','iFr');
}

/* ═════════════ 左视: Y–Z (沿 +X 看) ═════════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad={l:60,r:60,t:48,b:142};
  const F=mkFit(V.Sd,ALL,w,h,pad);
  const A=(y,z)=>F.xy(y,z);
  const rect=(cy,d,z0,z1,col)=>{
    poly(g,[A(cy-d/2,z0),A(cy+d/2,z0),A(cy+d/2,z1),A(cy-d/2,z1)],C(col),C('--edge'),1.2);
  };
  // 4 个光模块沿 Y 并列 (一吸盘一模块)
  CUPY.forEach((cy,i)=>{
    rect(cy,S.modW,Z_MOD,Z_CUP,'--mod');
    lbl(g,A(cy,(Z_MOD+Z_CUP)/2)[0],A(cy,(Z_MOD+Z_CUP)/2)[1],'M'+(i+1),'#5c6672','center');
  });
  // 歧管条 (Y 长 150) + 长槽
  rect(0,S.barL,Z_BOT,Z_BAR,'--steel');
  g.strokeStyle='rgba(255,255,255,.6)';g.lineWidth=1.4;g.setLineDash([8,4]);
  g.beginPath();g.moveTo(A(-S.barL/2+8,Z_BAR+4)[0],A(-S.barL/2+8,Z_BAR+4)[1]);
  g.lineTo(A(S.barL/2-8,Z_BAR+4)[0],A(S.barL/2-8,Z_BAR+4)[1]);g.stroke();g.setLineDash([]);
  // 4 个滑块 + 吸盘 (沿 Y 分开, 各对一个模块)
  const cw=S.cupD/2, sw=cw*0.42;
  CUPY.forEach(cy=>{
    poly(g,[A(cy-S.blkW/2,Z_BLK),A(cy+S.blkW/2,Z_BLK),A(cy+S.blkW/2,Z_BAR+10),A(cy-S.blkW/2,Z_BAR+10)],
         C('--steel2'),C('--edge'),1.0);
    poly(g,circle2(12,cy,Z_BAR+1,1.7).map(p=>A(p[0],p[1])),'#f4f7fa',C('--edge'),0.7);
    poly(g,[A(cy-sw,Z_BLK),A(cy+sw,Z_BLK),A(cy+cw,Z_CUP),A(cy-cw,Z_CUP)],C('--rub'),C('--edge'),1.1);
    poly(g,[A(cy-cw,Z_CUP),A(cy+cw,Z_CUP),A(cy+cw,Z_CUP+2.2),A(cy-cw,Z_CUP+2.2)],C('--rub'),C('--edge'),0.9);
    poly(g,[A(cy-4.8,Z_BLK),A(cy+4.8,Z_BLK),A(cy+4.8,Z_BLK+5),A(cy-4.8,Z_BLK+5)],C('--steel2'),C('--edge'),0.8);
  });
  rect(0,S.b2,Z_FL,Z_BOT,'--body2');
  rect(0,S.flD,0,Z_FL,'--steel');
  // M8 直角出线 (左) + Q6 气源 (右)
  poly(g,[A(-S.b2/2+2,Z_BOT+26),A(-S.b2/2+2,Z_BOT+10),A(-S.b2/2-8,Z_BOT+10),A(-S.b2/2-8,Z_BOT+26)],'#111a22',C('--edge'),1);
  g.strokeStyle='#111a22';g.lineWidth=3;g.beginPath();
  const p1=A(-S.b2/2-8,Z_BOT+18),p2=A(-S.b2/2-20,Z_BOT+18),p3=A(-S.b2/2-20,Z_BOT+34);
  g.moveTo(p1[0],p1[1]);g.lineTo(p2[0],p2[1]);g.lineTo(p3[0],p3[1]);g.stroke();
  poly(g,[A(S.b2/2-14,Z_FL-2),A(S.b2/2-14,Z_FL-14),A(S.b2/2-4,Z_FL-14),A(S.b2/2-4,Z_FL-2)],C('--steel2'),C('--edge'),1);
  // 基准线
  const y0=A(0,Z_MOD)[1];
  g.strokeStyle='#c6ced8';g.lineWidth=1;g.beginPath();g.moveTo(A(-S.barL/2-6,Z_MOD)[0],y0);g.lineTo(w-10,y0);g.stroke();
  const zOf=z=>A(0,z)[1];
  const xL=A(-S.flD/2,0)[0]-22;
  dimV(g,zOf(Z_FL),zOf(Z_BOT),xL,'49.6',-1);
  dimV(g,zOf(Z_BOT),zOf(Z_BAR),xL-20,'14',-1);
  const xR=w-26;
  dimV(g,zOf(0),zOf(Z_MOD),xR,'105.6',1);
  dimH(g,A(CUPY[0]-S.modW/2,0)[0],A(CUPY[0]+S.modW/2,0)[0],y0+24,'22.58');
  dimH(g,A(-S.barL/2,0)[0],A(S.barL/2,0)[0],y0+46,'150 (歧管条Y长)');
  dimH(g,A(-S.flD/2,0)[0],A(S.flD/2,0)[0],y0+68,'⌀63');
  note(g,14,h-38,`侧视(沿+X): 4吸盘各吸1个光模块 (M1–M4) · 当前间距 ${PITCH}mm`);
  note(g,14,h-18,'总高 105.6 = 法兰12 + OVEH49.6 + 歧管14 + 吸盘20 + 模块10');
  snap('cSd','iSd');
}

/* ═════════════ 俯视: X–Y ═════════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const pad={l:58,r:58,t:40,b:92};
  const F=mkFit(V.Tp,ALL,w,h,pad);
  const A=(x,y)=>F.xy(x,y);
  // 4 个光模块 149.7×22.58 沿 Y 并列 (最下, 虚线)
  CUPY.forEach(cy=>{
    poly(g,[A(-S.modL/2,cy-S.modW/2),A(S.modL/2,cy-S.modW/2),A(S.modL/2,cy+S.modW/2),A(-S.modL/2,cy+S.modW/2)],
         'rgba(195,206,219,.45)',C('--modEdge'),1.1,[5,4]);
  });
  // OVEH 本体
  poly(g,[A(-S.b1/2,-S.b2/2),A(S.b1/2,-S.b2/2),A(S.b1/2,S.b2/2),A(-S.b1/2,S.b2/2)],
       'rgba(42,51,63,.14)',C('--body'),1.2);
  // 歧管条 30(X)×150(Y) + 长槽
  poly(g,[A(-S.barW/2,-S.barL/2),A(S.barW/2,-S.barL/2),A(S.barW/2,S.barL/2),A(-S.barW/2,S.barL/2)],
       'rgba(141,153,166,.35)',C('--steel'),1.5);
  g.setLineDash([9,5]);g.strokeStyle='rgba(255,255,255,.9)';g.lineWidth=1.6;
  g.beginPath();g.moveTo(A(0,-S.barL/2+8)[0],A(0,-S.barL/2+8)[1]);
  g.lineTo(A(0,S.barL/2-8)[0],A(0,S.barL/2-8)[1]);g.stroke();g.setLineDash([]);
  // 4 个滑块 24(X)×20(Y) 沿槽滑动 + M4
  CUPY.forEach(cy=>{
    poly(g,[A(-S.blkD/2,cy-S.blkW/2),A(S.blkD/2,cy-S.blkW/2),A(S.blkD/2,cy+S.blkW/2),A(-S.blkD/2,cy+S.blkW/2)],
         'rgba(167,179,192,.55)',C('--edge'),1.1);
    [-8,8].forEach(cx=>poly(g,circle2(12,cx,cy,1.6).map(p=>A(p[0],p[1])),'#f4f7fa',C('--edge'),0.7));
  });
  // 法兰 ⌀63 + PCD50 4×M6
  poly(g,circle2(48,0,0,S.flD/2).map(p=>A(p[0],p[1])),'rgba(141,153,166,.16)',C('--steel'),1,[6,4]);
  g.setLineDash([6,4]);g.strokeStyle='#b4530a';g.lineWidth=1;
  g.beginPath();circle2(64,0,0,S.pcd/2).map(p=>A(p[0],p[1])).forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();g.stroke();g.setLineDash([]);
  [0,90,180,270].forEach(a=>{
    const r=S.pcd/2, cx=r*Math.cos(a*Math.PI/180), cy=r*Math.sin(a*Math.PI/180);
    poly(g,circle2(20,cx,cy,3).map(p=>A(p[0],p[1])),'#fff',C('--or'),1);
    poly(g,circle2(20,cx,cy,5).map(p=>A(p[0],p[1])),null,C('--or'),0.8,[2,2]);
  });
  // 4 吸盘 ⌀15 (沿 Y 并列, 一吸盘对一光模块)
  CUPY.forEach(cy=>{
    poly(g,circle2(40,0,cy,S.cupD/2).map(p=>A(p[0],p[1])),C('--rub'),C('--edge'),1.2);
    poly(g,circle2(32,0,cy,S.cupD/2*0.55).map(p=>A(p[0],p[1])),null,'#63707d',0.8,[2,2]);
    poly(g,circle2(16,0,cy,4.8).map(p=>A(p[0],p[1])),'rgba(167,179,192,.8)',C('--edge'),0.8);
  });
  // 尺寸: 模块长 149.7 (X) / 歧管条长 150 (Y)
  const yb=A(0,-S.barL/2)[1];
  dimH(g,A(-S.modL/2,0)[0],A(S.modL/2,0)[0],yb+26,'149.7 (光模块)');
  dimV(g,A(0,-S.barL/2)[1],A(0,S.barL/2)[1],A(-S.modL/2,0)[0]-16,'150',-1);
  const fmt2=n=>String(Math.round(n*10)/10);
  note(g,10,h-46,`当前${PITCH}mm · 4模块中心±${fmt2(PITCH/2)}/±${fmt2(PITCH*1.5)} · 外杯中心距${fmt2(PITCH*3)}`);
  note(g,10,h-26,'4×光模块沿Y并列 · 歧管150×30(长槽+4滑块) · PCD50 4×M6');
  snap('cTp','iTp');
}

/* ═════════════ 轴测 ═════════════ */
function _hull(pts){
  const P=pts.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const cross=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const lo=[];for(const p of P){while(lo.length>=2&&cross(lo[lo.length-2],lo[lo.length-1],p)<=0)lo.pop();lo.push(p);}
  const up=[];for(let i=P.length-1;i>=0;i--){const p=P[i];while(up.length>=2&&cross(up[up.length-2],up[up.length-1],p)<=0)up.pop();up.push(p);}
  lo.pop();up.pop();return lo.concat(up);
}
function cylIso(F,cx,cy,rTop,rBot,zTop,zBot,sideFill,topFill,n){
  n=n||36;
  const top=circle2(n,cx,cy,rTop).map(p=>F.P([p[0],p[1],zTop]));
  const bot=circle2(n,cx,cy,rBot).map(p=>F.P([p[0],p[1],zBot]));
  return {side:_hull(top.concat(bot)), cap:top, fill:sideFill, capFill:topFill};
}
function drawBoxIso(g,F,pts,cols,edge){
  const items=FACES.map((f,fi)=>{
    const ps=f.map(k=>pts[k]), pp=ps.map(p=>F.P(p));
    const d=-(ps.reduce((a,p)=>a+p[0],0)+ps.reduce((a,p)=>a+p[1],0)+ps.reduce((a,p)=>a+p[2],0))/ps.length;
    return {pp,d,fill:cols[fi]};
  }).sort((a,b)=>b.d-a.d);
  items.forEach(it=>poly(g,it.pp,it.fill,edge,0.9));
}
function drawIso(){
  const {g,w,h}=setup('cIs');
  const pad={l:44,r:44,t:34,b:52};
  const F=mkFit(V.Is,ALL,w,h,pad);
  const edge=C('--edge');
  // 按深度: 4 光模块 (远→近) → 4 吸盘+滑块 (远→近) → 歧管条 → OVEH → 法兰
  CUPY.slice().sort((a,b)=>a-b).forEach(cy=>{
    drawBoxIso(g,F,boxC(0,cy,S.modL,S.modW,Z_MOD,Z_CUP),
      ['#aab6c4','#d3dde8','#b7c3d1','#c3cedb','#c9d4e1','#b7c3d1'],C('--modEdge'));
  });
  CUPY.slice().sort((a,b)=>a-b).forEach(cy=>{
    const cup=cylIso(F,0,cy,S.cupD/2*0.42,S.cupD/2,Z_BLK,Z_CUP,C('--rub'),'#2b333d',30);
    poly(g,cup.side,cup.fill,C('--edge'),0.9);
    poly(g,cup.cap,cup.capFill,C('--edge'),0.8);
    // 滑块 24(X)×20(Y)×18 (跨入条内 10, 探出条下 8)
    drawBoxIso(g,F,boxC(0,cy,S.blkD,S.blkW,Z_BLK,Z_BAR+10),
      ['#7f8c99','#b3bfcb','#9aa7b4','#a7b3c0','#a2afbc','#95a2af'],C('--edge'));
  });
  drawBoxIso(g,F,boxC(0,0,S.barW,S.barL,Z_BOT,Z_BAR),
    ['#7a8794','#a7b3c0','#8d99a6','#9aa7b4','#95a2af','#8794a1'],C('--edge'));
  drawBoxIso(g,F,boxC(0,0,S.b1,S.b2,Z_FL,Z_BOT),
    ['#232b35','#3b4855','#2a333f','#303a47','#2d3743','#26303b'],C('--edge'));
  const fl=cylIso(F,0,0,S.flD/2,S.flD/2,0,Z_FL,C('--steel'),C('--steel2'),48);
  poly(g,fl.side,fl.fill,C('--edge'),0.9);
  poly(g,fl.cap,fl.capFill,C('--edge'),0.8);
  [0,90,180,270].forEach(a=>{
    const r=S.pcd/2, cx=r*Math.cos(a*Math.PI/180), cy=r*Math.sin(a*Math.PI/180);
    poly(g,circle2(16,cx,cy,3.8).map(p=>F.P([p[0],p[1],0])),'#f4f7fa',C('--or'),0.9);
  });
  const fmt3=n=>String(Math.round(n*10)/10);
  lbl(g,w/2,h-40,'OVEH + 150 长槽歧管条 + 4滑块 + 4×VAS-15 · 4×光模块','#5c6672','center');
  lbl(g,w/2,h-24,`一吸盘一模块 · 当前间距 ${PITCH}mm · 4模块中心±${fmt3(PITCH/2)}/±${fmt3(PITCH*1.5)}`,'#5c6672','center');
  lbl(g,w/2,h-9,'间距26–40可调 · 滑块20×24×18 · 歧管150×30×14 · 总高105.6','#5c6672','center');
  snap('cIs','iIs');
}

/* ═════════════ 间距对比: 最小 26 / 最大 40 (侧视局部, 一吸盘一模块) ═════════════ */
function drawCmp(cid,iid,pitch){
  const {g,w,h}=setup(cid);
  const cy=[-1.5,-0.5,0.5,1.5].map(k=>k*pitch);
  const fp=[[0,-S.barL/2,Z_BAR],[0,S.barL/2,Z_MOD]];
  const pad={l:56,r:56,t:32,b:42};
  const F=mkFit(V.Sd,fp,w,h,pad);
  const A=(y,z)=>F.xy(y,z);
  const rect=(cy2,d,z0,z1,fill,edge)=>{
    poly(g,[A(cy2-d/2,z0),A(cy2+d/2,z0),A(cy2+d/2,z1),A(cy2-d/2,z1)],fill,edge,1.2);
  };
  // 4 个光模块沿 Y 并列 (每个吸盘对1个模块)
  cy.forEach((y,i)=>{
    rect(y,S.modW,Z_MOD,Z_CUP,'rgba(195,206,219,.55)',C('--modEdge'));
    lbl(g,A(y,(Z_MOD+Z_CUP)/2)[0],A(y,(Z_MOD+Z_CUP)/2)[1],'M'+(i+1),'#5c6672','center');
  });
  // 歧管条 (Y 长 150) + 长槽
  rect(0,S.barL,Z_BOT,Z_BAR,C('--steel'),C('--edge'));
  g.setLineDash([8,4]);g.strokeStyle='rgba(255,255,255,.9)';g.lineWidth=1.6;
  g.beginPath();g.moveTo(A(-S.barL/2+8,Z_BAR+4)[0],A(-S.barL/2+8,Z_BAR+4)[1]);
  g.lineTo(A(S.barL/2-8,Z_BAR+4)[0],A(S.barL/2-8,Z_BAR+4)[1]);g.stroke();g.setLineDash([]);
  // 4 个滑块 + 吸盘 + M4
  const cw=S.cupD/2, sw=cw*0.42;
  cy.forEach(y=>{
    rect(y,S.blkW,Z_BLK,Z_BAR+10,C('--steel2'),C('--edge'));
    poly(g,circle2(12,y,Z_BAR+1,1.7).map(p=>A(p[0],p[1])),'#f4f7fa',C('--edge'),0.7);
    poly(g,[A(y-sw,Z_BLK),A(y+sw,Z_BLK),A(y+cw,Z_CUP),A(y-cw,Z_CUP)],C('--rub'),C('--edge'),1.1);
    poly(g,[A(y-cw,Z_CUP),A(y+cw,Z_CUP),A(y+cw,Z_CUP+2.2),A(y-cw,Z_CUP+2.2)],C('--rub'),C('--edge'),0.9);
    poly(g,[A(y-4.8,Z_BLK),A(y+4.8,Z_BLK),A(y+4.8,Z_BLK+5),A(y-4.8,Z_BLK+5)],C('--steel2'),C('--edge'),0.8);
  });
  // 节距尺寸 (中间相邻两杯/两模块之间, 沿 Y)
  const yb=A(0,Z_MOD)[1];
  dimH(g,A(cy[1],0)[0],A(cy[2],0)[0],yb+24,'节距 '+pitch+' mm');
  lbl(g,w/2,h-8,'歧管条150(Y) · 4×光模块149.7×22.58 · 一吸盘一模块','#5c6672','center');
  snap(cid,iid);
}

/* ═════════════ 绘制 / 交互 / 复制 ═════════════ */
function drawAll(){
  drawFront(); drawSide(); drawTop(); drawIso();
  drawCmp('cMin','iMin',S.pitchMin);
  drawCmp('cMax','iMax',S.pitchMax);
}
const pitchRange=document.getElementById('pitchRange');
const bMin=document.getElementById('bMin'), bMax=document.getElementById('bMax');
function syncCtl(){
  pitchRange.value=PITCH;
  bMin.classList.toggle('on', PITCH===S.pitchMin);
  bMax.classList.toggle('on', PITCH===S.pitchMax);
}
function applyPitch(p){ setPitch(p); syncCtl(); drawAll(); }
pitchRange.oninput=e=>applyPitch(+e.target.value);
bMin.onclick=()=>applyPitch(S.pitchMin);
bMax.onclick=()=>applyPitch(S.pitchMax);
syncCtl();
window.__EE4={ready:true,spec:S,getPitch:()=>PITCH,getCupY:()=>CUPY.slice(),
  pitchMin:S.pitchMin,pitchMax:S.pitchMax,setPitch:applyPitch,
  geom:{Z_FL,Z_BOT,Z_BAR,Z_BLK,Z_CUP,Z_MOD,HALL,get CUPY(){return CUPY;}},
  parts:{front:4,side:4,top:4,iso:4,modules:4}};
window.addEventListener('resize',()=>{clearTimeout(window.__t);window.__t=setTimeout(drawAll,120);});
drawAll();
document.getElementById('bCopy').onclick=()=>{
  const ids=['cFr','cSd','cTp','cIs'], cs=ids.map(i=>document.getElementById(i));
  const W=cs.reduce((a,c)=>a+c.width,0), H=Math.max(...cs.map(c=>c.height));
  const o=document.createElement('canvas'); o.width=W; o.height=H;
  const g=o.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,W,H);
  let x=0; cs.forEach(c=>{g.drawImage(c,x,0); x+=c.width;});
  o.toBlob(b=>{ if(navigator.clipboard&&window.ClipboardItem){
      navigator.clipboard.write([new ClipboardItem({'image/png':b})]).then(
        ()=>{document.getElementById('bCopy').textContent='✅ 已复制';setTimeout(()=>document.getElementById('bCopy').textContent='📋 复制整图',1500);},
        ()=>{const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='space_ee4.png';a.click();});
    } else {const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='space_ee4.png';a.click();} });
};
</script></body></html>
"""


def render(qs=None):
    return EE4_HTML


def spec():
    return SPEC


if __name__ == "__main__":
    print(SPEC["name"], SPEC["model"], SPEC["pn"])

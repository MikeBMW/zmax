#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/ee4 页面 — 4 吸盘并列吸盘模组 (OVEH + 4×VAS-15 + 可调间距歧管条) 三视图 + 轴测

设计口径:
  · 沿用 /space/ee 的 OVEH-10-H (107.3×50×49.6, 415 g) 与 VAS-15 ⌀15 L20 (11 g, 8.5 N @ -0.7 bar)
  · 4 个 VAS-15 沿光模块长轴 X 一字并列; 节距可调 22–40 mm (等距联动, 4 个滑块独立锁紧可微调)
    - 最小 22 mm: 杯净距 7 mm; 滑块宽 20 → 滑块间隙 2 mm (不干涉下限)
    - 最大 40 mm: 外杯中心 ±60, 杯外沿 ±67.5, 距模块半长 74.85 余量 7.35; 滑块外沿 ±70, 距条端 75 余量 5
    模块宽 22.58 放不下 4×⌀15, 所以只能沿长轴 149.7 排
  · OVEH 下加 150×30×14 的 1 进 4 出分流歧管条 (6061 铝, 估算约 150 g), 底面 T 形长槽 + 4 个 20×24×18 吸盘滑块
    (每个滑块 G1/8 口 + M4 锁紧 + O 形圈与条内真空腔密封); 吸盘螺纹旋入滑块, 总高仍 105.6 mm
  · 总高 = 法兰 12 + OVEH 49.6 + 歧管 14 + 吸盘(含滑块内螺纹) 20 + 模块 10 = 105.6 mm
  · 4 吸盘共用 1 台 OVEH-10 (18 L/min), 名义吸力 4×8.5 = 34 N @ -0.7 bar (实际随密封/平面度)
  · 法兰仍为 ISO 9409-1-50-4-M6 (PCD50, 4×M6)
坐标: z=0 = 法兰安装面 (tool0), 工具向下悬挂; 单位 mm。
"""

SPEC = {
    "name": "4 吸盘并列可调间距吸盘模组 (Festo OVEH + 4×VAS-15 + 150 歧管条)",
    "model": "OVEH-10-H + 4×VAS-15-1/8-PUR-B + slotted manifold 150×30×14",
    "pn": "8205189 + 4×1396087",
    "nCup": 4, "pitch": 35.0, "pitchMin": 22.0, "pitchMax": 40.0,
    "flD": 63.0, "flT": 12.0, "pcd": 50.0,
    "b1": 107.3, "b2": 50.0, "h1": 49.6,
    "barL": 150.0, "barW": 30.0, "barH": 14.0,
    "blkW": 20.0, "blkD": 24.0, "blkH": 18.0, "blkBelow": 8.0,
    "cupD": 15.0, "cupL": 20.0,
    "modL": 149.7, "modW": 22.58, "modT": 10.0,
    "weight": 415, "cupWeight": 11, "force": 8.5, "forceTotal": 34.0,
    "totalH": 105.6, "totalW": 630,
    "src": "Festo 297464 OVEH 尺寸表 / VAS-VASB 样本 / 150 长槽歧管条+滑块为设计补充",
    "note": "4×VAS-15 沿模块长轴 X 等距可调 22–40mm · 默认35 · 名义吸力4×8.5=34N · 总高105.6 · 歧管条质量估算",
}

EE4_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/ee4 · 4吸盘并列模组 OVEH + 4×VAS-15 ⌀15 间距可调 22–40</title>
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
 .wrap{flex:1 1 auto;min-height:503px;display:grid;grid-template-columns:1fr 1fr .96fr;grid-template-rows:1.25fr 1fr;gap:10px;padding:10px 10px 6px}
 .cmp{flex:none;display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:0 10px 10px;height:184px}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04);min-height:0}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pSd{grid-row:span 2}
 canvas{display:block;width:100%;height:100%;visibility:hidden}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:fill;display:block;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/ee4 · <span id="nm">4 吸盘并列可调间距模组</span></h1>
  <span class="tag">OVEH <span class="val" id="vB1"></span>×<span class="val" id="vB2"></span>×<span class="val" id="vH1"></span> · 415 g
    ‖ 4× VAS-15 ⌀<span class="val" id="vCD"></span> L<span class="val" id="vCL"></span> · 间距 <span class="val" id="vPitch"></span> mm
    (可调 <span class="val" id="vPMin"></span>–<span class="val" id="vPMax"></span>) · 名义 34 N
    ‖ 歧管条 <span class="val" id="vBarL"></span>×30×<span class="val" id="vBarH"></span> · 长槽滑块
    ‖ 法兰 PCD <span class="val" id="vP"></span> ‖ 总高 <span class="val" id="vHAll"></span> mm</span>
  <label class="tag" for="pitchRange">调间距</label>
  <input id="pitchRange" type="range" min="22" max="40" step="1" value="35" title="4 吸盘等距可调 22–40 mm">
  <button class="btn" id="bMin" title="最小间距 22 mm: 杯净距 7 mm, 滑块间隙 2 mm">最小 22</button>
  <button class="btn" id="bMax" title="最大间距 40 mm: 杯外沿 ±67.5 < 模块半长 74.85">最大 40</button>
  <a class="btn" href="/space/ee" title="返回单吸盘末端执行器 /space/ee">← 单吸盘</a>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT, 沿 −Y 看) · X–Z</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE, 沿 +X 看) · Y–Z</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p"><h2>俯视图 (TOP) · X–Y · 当前间距</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<div class="cmp">
  <div class="p"><h2>最小间距 22 mm (俯视) · 杯净距 7 · 外杯中心距 66</h2><canvas id="cMin"></canvas><img id="iMin" class="shot" alt="最小间距"></div>
  <div class="p"><h2>最大间距 40 mm (俯视) · 杯净距 25 · 外杯中心距 120</h2><canvas id="cMax"></canvas><img id="iMax" class="shot" alt="最大间距"></div>
</div>
<script>
const S={flD:63,flT:12,pcd:50,b1:107.3,b2:50,h1:49.6,barL:150,barW:30,barH:14,
         blkW:20,blkD:24,blkH:18,blkBelow:8,
         cupD:15,cupL:20,nCup:4,pitchMin:22,pitchMax:40,pitch:35,modL:149.7,modW:22.58,modT:10};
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
let PITCH=35, CUPX=[];
function setPitch(p){
  PITCH=Math.max(S.pitchMin,Math.min(S.pitchMax,Math.round(+p||35)));
  CUPX=[-1.5,-0.5,0.5,1.5].map(k=>k*PITCH);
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

/* ── 几何 ── */
function boxC(cx,cy,w,d,z0,z1){
  const x0=cx-w/2,x1=cx+w/2,y0=cy-d/2,y1=cy+d/2;
  return [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]];
}
const FACES=[[0,1,2,3],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]];
const ALL=[];
function addBox(cx,cy,w,d,z0,z1){ ALL.push(...boxC(cx,cy,w,d,z0,z1)); }
addBox(0,0,S.flD,S.flD,0,Z_FL);
addBox(0,0,S.b1,S.b2,Z_FL,Z_BOT);
addBox(0,0,S.barL,S.barW,Z_BOT,Z_BAR);
[-60,-20,20,60].forEach(cx=>addBox(cx,0,S.cupD,S.cupD,Z_CUP,Z_BAR));
addBox(0,0,S.modL,S.modW,Z_MOD,Z_CUP);

/* ═════════════ 主视: X–Z ═════════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad={l:62,r:62,t:48,b:126};
  const F=mkFit(V.Fr,ALL,w,h,pad);
  const A=(x,z)=>F.xy(x,z);
  const rect=(cx,w2,z0,z1,col)=>{
    poly(g,[A(cx-w2/2,z0),A(cx+w2/2,z0),A(cx+w2/2,z1),A(cx-w2/2,z1)],C(col),C('--edge'),1.2);
  };
  // 工件
  rect(0,S.modL,Z_MOD,Z_CUP,'--mod');
  // 歧管条 (长槽)
  rect(0,S.barL,Z_BOT,Z_BAR,'--steel');
  // 槽线 (条形内部纵向虚线, 示意可调长槽)
  g.strokeStyle='rgba(255,255,255,.55)';g.lineWidth=1.5;g.setLineDash([8,4]);
  g.beginPath();g.moveTo(A(-S.barL/2+10,Z_BAR+4)[0],A(-S.barL/2+10,Z_BAR+4)[1]);
  g.lineTo(A(S.barL/2-10,Z_BAR+4)[0],A(S.barL/2-10,Z_BAR+4)[1]);g.stroke();g.setLineDash([]);
  // 4 个吸盘滑块 (20×24×18, 沿长槽滑动) + 吸盘 (圆台)
  const cw=S.cupD/2, sw=cw*0.42;
  CUPX.forEach(cx=>{
    // 滑块 (跨入条内 10, 探出条下 8)
    poly(g,[A(cx-S.blkW/2,Z_BLK),A(cx+S.blkW/2,Z_BLK),A(cx+S.blkW/2,Z_BAR+10),A(cx-S.blkW/2,Z_BAR+10)],
         C('--steel2'),C('--edge'),1.0);
    // M4 锁紧螺钉
    poly(g,circle2(12,cx,Z_BAR+1,1.7).map(p=>A(p[0],p[1])),'#f4f7fa',C('--edge'),0.7);
    // 吸盘 (从滑块下沿到唇口)
    poly(g,[A(cx-sw,Z_BLK),A(cx+sw,Z_BLK),A(cx+cw,Z_CUP),A(cx-cw,Z_CUP)],C('--rub'),C('--edge'),1.1);
    // 唇口 2.2mm
    poly(g,[A(cx-cw,Z_CUP),A(cx+cw,Z_CUP),A(cx+cw,Z_CUP+2.2),A(cx-cw,Z_CUP+2.2)],C('--rub'),C('--edge'),0.9);
    // G1/8 螺纹套 (滑块下沿)
    poly(g,[A(cx-4.8,Z_BLK),A(cx+4.8,Z_BLK),A(cx+4.8,Z_BLK+5),A(cx-4.8,Z_BLK+5)],C('--steel2'),C('--edge'),0.8);
  });
  // OVEH 本体
  rect(0,S.b1,Z_FL,Z_BOT,'--body2');
  // 面板细节: 2 位数码窗 + 2 LED + 2 按键
  const win=(x0,x1,z0,z1,fill)=>poly(g,[A(x0,z0),A(x1,z0),A(x1,z1),A(x0,z1)],fill,'#0f151b',0.9);
  win(-36,-20,Z_FL-12,Z_FL-26,'#0f151b');
  win(-14,2,Z_FL-12,Z_FL-26,'#0f151b');
  // 数码窗补两条横线
  [ -18, -22 ].forEach(z=>{g.strokeStyle='#334155';g.lineWidth=0.7;g.beginPath();
    g.moveTo(A(-33,z)[0],A(-33,z)[1]);g.lineTo(A(-23,z)[0],A(-23,z)[1]);
    g.moveTo(A(-11,z)[0],A(-11,z)[1]);g.lineTo(A(0,z)[0],A(0,z)[1]);g.stroke();});
  win(15,19,Z_FL-14,Z_FL-18,'#22c55e');
  win(25,29,Z_FL-14,Z_FL-18,'#f59e0b');
  win(14,22,Z_FL-34,Z_FL-42,'#0f151b');
  win(28,36,Z_FL-34,Z_FL-42,'#0f151b');
  // 气源 Q6 (右侧)
  poly(g,[A(38,Z_FL-4),A(48,Z_FL-4),A(48,Z_FL-18),A(38,Z_FL-18)],C('--steel2'),C('--edge'),1);
  poly(g,[A(38,Z_FL-18),A(48,Z_FL-18),A(48,Z_FL-25),A(38,Z_FL-25)],'#111a22',C('--edge'),1);
  // M8 电缆出口 (左下)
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
  dimH(g,A(-S.modL/2,0)[0],A(S.modL/2,0)[0],y0+22,'149.7 (光模块)');
  dimH(g,A(-S.barL/2,0)[0],A(S.barL/2,0)[0],y0+42,'150 (带长槽歧管条)');
  dimH(g,A(-S.b1/2,0)[0],A(S.b1/2,0)[0],y0+62,'107.3 (OVEH)');
  const fmt=n=>String(Math.round(n*10)/10);
  note(g,14,h-108,'结构: 法兰 → OVEH → 150 长槽歧管条 → 4×VAS-15 → 光模块');
  note(g,14,h-90,`当前间距 ${PITCH} mm · 中心 ±${fmt(PITCH/2)}/±${fmt(PITCH*1.5)} · 外杯中心距 ${fmt(PITCH*3)}`);
  note(g,14,h-72,'间距22–40: 最小杯净距7(滑块隙2) · 最大杯沿±67.5(距端7.35)');
  note(g,14,h-54,'歧管条 150×30×14 · 4滑块20×24×18 · M4锁紧 · 估算~150g');
  note(g,14,h-36,'4杯共用1台OVEH-10 (18L/min) · 名义吸力34N @-0.7bar');
  note(g,14,h-18,'总高105.6=12+49.6+14+20+10 · 重约0.63kg (不含螺钉/接头)');
  snap('cFr','iFr');
}

/* ═════════════ 左视: Y–Z (沿 +X 看) ═════════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad={l:66,r:68,t:48,b:118};
  const F=mkFit(V.Sd,ALL,w,h,pad);
  const A=(y,z)=>F.xy(y,z);
  const rect=(cy,d,z0,z1,col)=>{
    poly(g,[A(cy-d/2,z0),A(cy+d/2,z0),A(cy+d/2,z1),A(cy-d/2,z1)],C(col),C('--edge'),1.2);
  };
  rect(0,S.modW,Z_MOD,Z_CUP,'--mod');
  // 歧管条 + 滑块 (侧视 4 个重叠)
  rect(0,S.barW,Z_BOT,Z_BAR,'--steel');
  rect(0,S.blkD,Z_BLK,Z_BAR+10,'--steel2');
  // 滑块侧视: 槽口标记
  poly(g,[A(-S.blkD/2+4,Z_BLK+3),A(S.blkD/2-4,Z_BLK+3),A(S.blkD/2-4,Z_BLK+5),A(-S.blkD/2+4,Z_BLK+5)],'rgba(255,255,255,.55)',C('--edge'),0.6);
  // 4 个吸盘在侧视中沿 X 重合, 画 1 个 + 虚线提示后方 3 个
  const cw=S.cupD/2, sw=cw*0.42;
  for(let i=1;i<S.nCup;i++){
    g.strokeStyle='rgba(27,34,41,.35)';g.lineWidth=0.8;g.setLineDash([3,3]);
    g.beginPath();g.moveTo(A(-sw,Z_BLK)[0]+i*1.2,A(-sw,Z_BLK)[1]);g.lineTo(A(-cw,Z_CUP)[0]+i*1.2,A(-cw,Z_CUP)[1]);g.stroke();
    g.beginPath();g.moveTo(A(sw,Z_BLK)[0]-i*1.2,A(sw,Z_BLK)[1]);g.lineTo(A(cw,Z_CUP)[0]-i*1.2,A(cw,Z_CUP)[1]);g.stroke();
    g.setLineDash([]);
  }
  poly(g,[A(-sw,Z_BLK),A(sw,Z_BLK),A(cw,Z_CUP),A(-cw,Z_CUP)],C('--rub'),C('--edge'),1.2);
  poly(g,[A(-cw,Z_CUP),A(cw,Z_CUP),A(cw,Z_CUP+2.2),A(-cw,Z_CUP+2.2)],C('--rub'),C('--edge'),0.9);
  poly(g,[A(-4.8,Z_BLK),A(4.8,Z_BLK),A(4.8,Z_BLK+5),A(-4.8,Z_BLK+5)],C('--steel2'),C('--edge'),0.9);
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
  g.strokeStyle='#c6ced8';g.lineWidth=1;g.beginPath();g.moveTo(A(-46,Z_MOD)[0],y0);g.lineTo(w-10,y0);g.stroke();
  const zOf=z=>A(0,z)[1];
  const xL=A(-S.flD/2,0)[0]-24;
  dimV(g,zOf(Z_FL),zOf(Z_BOT),xL,'49.6',-1);
  dimV(g,zOf(Z_BOT),zOf(Z_BAR),xL-20,'14',-1);
  const xR=w-30;
  dimV(g,zOf(0),zOf(Z_MOD),xR,'105.6',1);
  dimH(g,A(-S.modW/2,0)[0],A(S.modW/2,0)[0],y0+24,'22.58');
  dimH(g,A(-S.b2/2,0)[0],A(S.b2/2,0)[0],y0+44,'50');
  dimH(g,A(-S.flD/2,0)[0],A(S.flD/2,0)[0],y0+64,'⌀63');
  lbl(g,A(0,(Z_CUP+Z_MOD)/2)[0],A(0,(Z_CUP+Z_MOD)/2)[1],'光模块','#5c6672','center');
  note(g,14,h-38,'侧视: 4吸盘沿X重合(仅见1个) · 歧管宽30 · 滑块宽24 · OVEH宽50');
  note(g,14,h-18,'总高 105.6 = 法兰12 + OVEH49.6 + 歧管14 + 吸盘20 + 模块10');
  snap('cSd','iSd');
}

/* ═════════════ 俯视: X–Y ═════════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const pad={l:58,r:58,t:40,b:92};
  const F=mkFit(V.Tp,ALL,w,h,pad);
  const A=(x,y)=>F.xy(x,y);
  // 工件 (最下, 虚线)
  poly(g,[A(-S.modL/2,-S.modW/2),A(S.modL/2,-S.modW/2),A(S.modL/2,S.modW/2),A(-S.modL/2,S.modW/2)],
       'rgba(195,206,219,.45)',C('--modEdge'),1,[5,4]);
  // OVEH 本体
  poly(g,[A(-S.b1/2,-S.b2/2),A(S.b1/2,-S.b2/2),A(S.b1/2,S.b2/2),A(-S.b1/2,S.b2/2)],
       'rgba(42,51,63,.14)',C('--body'),1.2);
  // 歧管条 (长槽)
  poly(g,[A(-S.barL/2,-S.barW/2),A(S.barL/2,-S.barW/2),A(S.barL/2,S.barW/2),A(-S.barL/2,S.barW/2)],
       'rgba(141,153,166,.35)',C('--steel'),1.5);
  // 长槽中心虚线
  g.setLineDash([9,5]);g.strokeStyle='rgba(255,255,255,.85)';g.lineWidth=1.6;
  g.beginPath();g.moveTo(A(-S.barL/2+8,0)[0],A(-S.barL/2+8,0)[1]);
  g.lineTo(A(S.barL/2-8,0)[0],A(S.barL/2-8,0)[1]);g.stroke();g.setLineDash([]);
  // 4 个吸盘滑块 (20×24) 沿槽滑动
  CUPX.forEach(cx=>{
    poly(g,[A(cx-S.blkW/2,-S.blkD/2),A(cx+S.blkW/2,-S.blkD/2),A(cx+S.blkW/2,S.blkD/2),A(cx-S.blkW/2,S.blkD/2)],
         'rgba(167,179,192,.55)',C('--edge'),1.1);
    // M4 锁紧螺钉 (y=±8)
    [-8,8].forEach(cy=>poly(g,circle2(12,cx,cy,1.6).map(p=>A(p[0],p[1])),'#f4f7fa',C('--edge'),0.7));
  });
  // 法兰 ⌀63 (最上, 虚线)
  poly(g,circle2(48,0,0,S.flD/2).map(p=>A(p[0],p[1])),'rgba(141,153,166,.16)',C('--steel'),1,[6,4]);
  // PCD 圆 + 4×M6
  g.setLineDash([6,4]);g.strokeStyle='#b4530a';g.lineWidth=1;
  g.beginPath();circle2(64,0,0,S.pcd/2).map(p=>A(p[0],p[1])).forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();g.stroke();g.setLineDash([]);
  [0,90,180,270].forEach(a=>{
    const r=S.pcd/2, cx=r*Math.cos(a*Math.PI/180), cy=r*Math.sin(a*Math.PI/180);
    poly(g,circle2(20,cx,cy,3).map(p=>A(p[0],p[1])),'#fff',C('--or'),1);
    poly(g,circle2(20,cx,cy,5).map(p=>A(p[0],p[1])),null,C('--or'),0.8,[2,2]);
  });
  // 4 吸盘 ⌀15 (沿 X 并列, 间距可调)
  CUPX.forEach(cx=>{
    poly(g,circle2(40,cx,0,S.cupD/2).map(p=>A(p[0],p[1])),C('--rub'),C('--edge'),1.2);
    poly(g,circle2(32,cx,0,S.cupD/2*0.55).map(p=>A(p[0],p[1])),null,'#63707d',0.8,[2,2]);
    poly(g,circle2(16,cx,0,4.8).map(p=>A(p[0],p[1])),'rgba(167,179,192,.8)',C('--edge'),0.8);
  });
  // 尺寸
  const yb=A(0,-S.flD/2)[1];
  dimH(g,A(-S.modL/2,0)[0],A(S.modL/2,0)[0],yb+24,'149.7 (光模块)');
  dimH(g,A(-S.barL/2,0)[0],A(S.barL/2,0)[0],yb+44,'150 (长槽歧管条)');
  dimV(g,A(0,-S.barW/2)[1],A(0,S.barW/2)[1],A(-S.barL/2,0)[0]-16,'30',-1);
  const fmt2=n=>String(Math.round(n*10)/10);
  note(g,10,h-46,`当前${PITCH}mm · 中心±${fmt2(PITCH/2)}/±${fmt2(PITCH*1.5)} · 外杯中心距${fmt2(PITCH*3)}`);
  note(g,10,h-26,'歧管 150×30(长槽+4滑块) · OVEH 107.3×50 · 法兰 PCD50 4×M6');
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
  // 按深度: 光模块 → 4 吸盘(远→近) → 歧管条 → OVEH → 法兰
  drawBoxIso(g,F,boxC(0,0,S.modL,S.modW,Z_MOD,Z_CUP),
    ['#aab6c4','#d3dde8','#b7c3d1','#c3cedb','#c9d4e1','#b7c3d1'],C('--modEdge'));
  // 4 个吸盘 + 滑块, 远 (x 小) → 近 (x 大)
  CUPX.forEach(cx=>{
    const cup=cylIso(F,cx,0,S.cupD/2*0.42,S.cupD/2,Z_BLK,Z_CUP,C('--rub'),'#2b333d',30);
    poly(g,cup.side,cup.fill,C('--edge'),0.9);
    poly(g,cup.cap,cup.capFill,C('--edge'),0.8);
    // 滑块 20×24×18 (跨入条内 10, 探出条下 8)
    drawBoxIso(g,F,boxC(cx,0,S.blkW,S.blkD,Z_BLK,Z_BAR+10),
      ['#7f8c99','#b3bfcb','#9aa7b4','#a7b3c0','#a2afbc','#95a2af'],C('--edge'));
  });
  drawBoxIso(g,F,boxC(0,0,S.barL,S.barW,Z_BOT,Z_BAR),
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
  lbl(g,w/2,h-40,'OVEH + 150 长槽歧管条 + 4滑块 + 4×VAS-15 · 总高 105.6 mm','#5c6672','center');
  lbl(g,w/2,h-24,`当前间距 ${PITCH} mm · 4杯中心 ±${fmt3(PITCH/2)}/±${fmt3(PITCH*1.5)}`,'#5c6672','center');
  lbl(g,w/2,h-9,'间距22–40可调 · 滑块20×24×18 (M4) · 歧管150×30×14','#5c6672','center');
  snap('cIs','iIs');
}

/* ═════════════ 间距对比: 最小 22 / 最大 40 (俯视) ═════════════ */
function drawCmp(cid,iid,pitch){
  const {g,w,h}=setup(cid);
  const cx=[-1.5,-0.5,0.5,1.5].map(k=>k*pitch);
  const fp=[[-S.modL/2,-S.modW/2,0],[S.modL/2,S.modW/2,0],[S.barL/2,S.barW/2,0],[-S.barL/2,-S.barW/2,0]];
  const pad={l:64,r:64,t:34,b:40};
  const F=mkFit(V.Tp,fp,w,h,pad);
  const A=(x,y)=>F.xy(x,y);
  // 光模块虚线
  poly(g,[A(-S.modL/2,-S.modW/2),A(S.modL/2,-S.modW/2),A(S.modL/2,S.modW/2),A(-S.modL/2,S.modW/2)],
       'rgba(195,206,219,.4)',C('--modEdge'),1,[5,4]);
  // 歧管条
  poly(g,[A(-S.barL/2,-S.barW/2),A(S.barL/2,-S.barW/2),A(S.barL/2,S.barW/2),A(-S.barL/2,S.barW/2)],
       'rgba(141,153,166,.32)',C('--steel'),1.4);
  // 长槽
  g.setLineDash([8,4]);g.strokeStyle='rgba(255,255,255,.85)';g.lineWidth=1.4;
  g.beginPath();g.moveTo(A(-S.barL/2+8,0)[0],A(-S.barL/2+8,0)[1]);
  g.lineTo(A(S.barL/2-8,0)[0],A(S.barL/2-8,0)[1]);g.stroke();g.setLineDash([]);
  // 滑块 + 吸盘
  cx.forEach(x=>{
    poly(g,[A(x-S.blkW/2,-S.blkD/2),A(x+S.blkW/2,-S.blkD/2),A(x+S.blkW/2,S.blkD/2),A(x-S.blkW/2,S.blkD/2)],
         'rgba(167,179,192,.55)',C('--edge'),1);
    poly(g,circle2(32,x,0,S.cupD/2).map(p=>A(p[0],p[1])),C('--rub'),C('--edge'),1.1);
    poly(g,circle2(24,x,0,S.cupD/2*0.55).map(p=>A(p[0],p[1])),null,'#63707d',0.7,[2,2]);
  });
  // 节距尺寸 (标在第一、二杯之间)
  const yb=A(0,-S.barW/2)[1];
  dimH(g,A(cx[0],0)[0],A(cx[1],0)[0],yb+18,'节距 '+pitch);
  // 两端余量标注
  lbl(g,A(-S.barL/2,0)[0]-4,yb-6,'条长150','#5c6672','right');
  lbl(g,A(S.barL/2,0)[0]+4,yb-6,'条长150','#5c6672','left');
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
window.__EE4={ready:true,spec:S,getPitch:()=>PITCH,getCupX:()=>CUPX.slice(),
  pitchMin:S.pitchMin,pitchMax:S.pitchMax,setPitch:applyPitch,
  geom:{Z_FL,Z_BOT,Z_BAR,Z_BLK,Z_CUP,Z_MOD,HALL,get CUPX(){return CUPX;}},
  parts:{front:4,side:4,top:4,iso:4}};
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

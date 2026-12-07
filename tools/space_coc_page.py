#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/coc 页面 — 光模块 COC 上下料料笼 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-06): 「做一个光模块 COC 上下料的料笼, 金属外形, 里面 10 层, 每层高 1cm,
                  每层放 4 个光模块的 PCB 板, 板子是裸板, 只有光引擎 (COC 和 DSP 芯片),
                  准备进入光耦合工序; 给出三视图」

本页口径 (需求未给具体尺寸时按 COC 工序常规取, 全部写在页面上, 可 URL 覆盖):
    料笼外形   280 (X) × 54 (Y) × 148 (Z) mm   —— 不锈钢/铝 钣金 + 4 角柱
    内腔       272 × 46 × 100                    —— 10 层 × 层距 10 (整 1cm)
    层数/位     10 层, 每层 4 位 (沿 X: 4-64 / 72-132 / 140-200 / 208-268, 位间 8)
    PCB 裸板    60 (X) × 40 (Y) × 1.0 (Z)        —— 只贴 COC + DSP, 无壳无金手指
    COC 光引擎  4 × 4 × 0.7, 板前缘中线 (光纤耦合面, 朝外)
    DSP        12 × 12 × 1.0, 板后部
    容量       40 块/笼 (10 × 4)
    结构        两侧板 4 + 前后挡边 + 每层 4 对托条 (2 mm) + 顶部提手 36 高 + 定位销
"""

SPEC = {"name": "光模块 COC 料笼 (10 层 × 4 位)",
        "L": 280.0, "D": 54.0, "H": 148.0,
        "inL": 272.0, "inD": 46.0, "inH": 100.0,
        "layers": 10, "pitch": 10.0, "slots": 4,
        "board": {"L": 60.0, "D": 40.0, "T": 1.0},
        "coc": {"L": 4.0, "D": 4.0, "H": 0.7, "y": 8.0},
        "dsp": {"L": 12.0, "D": 12.0, "H": 1.0, "y": 26.0},
        "cap": 40, "handle": 36.0, "wall": 4.0, "rail": 2.0,
        "note": "10 层 × 4 位 = 40 块; 裸板仅 COC + DSP; 前缘 COC 朝外, 便于光耦合上下料"}

COC_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/coc · COC 料笼 10 层 × 4 位 = 40 块裸板</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --met:#c3ccd6;--met2:#aab6c2;--metE:#5b6673;--metD:#7b8896;
       --pcb:#1f4d3d;--pcbE:#0e2b21;--gold:#c8a44a;--chip:#1b1f26;--ink:#101820}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 1fr 0.95fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pTop{grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/coc · <span id="nm">COC 料笼</span></h1>
  <span class="tag"><span class="val" id="vL"></span>×<span class="val" id="vD"></span>×<span class="val" id="vH"></span> mm · <span class="val" id="vY"></span> 层 × <span class="val" id="vS"></span> 位 = <span class="val" id="vC"></span> 块 · 层距 <span class="val" id="vP"></span> · 板 <span class="val" id="vB"></span></span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · X–Z · 280 × 148 · 10 层 × 4 位</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pTop"><h2>俯视图 (TOP) · X–Y · 280 × 54 · 4 块裸板 + 单板放大</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · Y–Z · 54 × 148 · 层距 10</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIso"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={L:+Q.get('L')||280, D:+Q.get('D')||54, H:+Q.get('H')||148,
         inL:+Q.get('inL')||272, inD:+Q.get('inD')||46, inH:+Q.get('inH')||100,
         layers:+Q.get('layers')||10, pitch:+Q.get('pitch')||10, slots:+Q.get('slots')||4,
         bL:+Q.get('bL')||60, bD:+Q.get('bD')||40, bT:1.0,
         cocL:4, cocD:4, cocH:0.7, dspL:12, dspD:12, dspH:1.0,
         wall:4, rail:2, handle:36, baseT:6, topT:6};
S.cap=S.layers*S.slots;
S.slotPitch=(S.inL-2*4)/S.slots;           // 位节距 (含位间 8 的空隙)
vL.textContent=S.L; vD.textContent=S.D; vH.textContent=S.H;
vY.textContent=S.layers; vS.textContent=S.slots; vC.textContent=S.cap; vP.textContent=S.pitch;
vB.textContent=S.bL+'×'+S.bD+'×'+S.bT;
document.title='space/coc · COC 料笼 '+S.layers+'×'+S.slots+'='+S.cap;
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2);
  const host=cv.parentElement;
  const w=Math.max(2,(host.clientWidth||cv.clientWidth||320)-2);
  const h=Math.max(2,(host.clientHeight||cv.clientHeight||240)-2);
  cv.width=w*dpr|0; cv.height=h*dpr|0; cv.style.width=w+'px'; cv.style.height=h+'px';
  const g=cv.getContext('2d'); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,w,h);
  return {g,w,h};
}
function arrow(g,x1,y1,x2,y2,s0){
  g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
  const a=Math.atan2(y2-y1,x2-x1),s=s0||5;
  [[x1,y1,a],[x2,y2,a+Math.PI]].forEach(([x,y,ang])=>{
    g.beginPath();g.moveTo(x,y);
    g.lineTo(x+s*Math.cos(ang-.4),y+s*Math.sin(ang-.4));
    g.lineTo(x+s*Math.cos(ang+.4),y+s*Math.sin(ang+.4));
    g.closePath();g.fill();});
}
function dimH(g,x1,x2,y,t){g.strokeStyle=C('--or');g.lineWidth=1;
  arrow(g,x1,y,x2,y);g.font='bold 11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.5; g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText(t,(x1+x2)/2,y-5);
  g.fillStyle=C('--or'); g.fillText(t,(x1+x2)/2,y-5);}
function dimV(g,y1,y2,x,t,side){g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x,y1,x,y2);g.save();g.translate(x+(side<0?-6:6),(y1+y2)/2);
  g.rotate(side<0?-Math.PI/2:Math.PI/2);
  g.font='bold 11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.5; g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText(t,0,0);
  g.fillStyle=C('--or'); g.fillText(t,0,0);g.restore();}
function rrect(g,x,y,w,h,r,fill,stroke,lw){
  g.beginPath(); r=Math.max(0,Math.min(r,Math.abs(w)/2,Math.abs(h)/2));
  g.moveTo(x+r,y); g.arcTo(x+w,y,x+w,y+h,r); g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r); g.arcTo(x,y,x+w,y,r); g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}
}
/* 单板俯视 (带 COC + DSP), 供俯视放大用; (x,y) 为板左上角, s 为 mm→px */
function boardTop(g,x,y,s,label){
  const bl=S.bL*s, bd=S.bD*s;
  g.fillStyle=C('--pcb'); g.fillRect(x,y,bl,bd);
  g.strokeStyle=C('--pcbE'); g.lineWidth=0.9; g.strokeRect(x,y,bl,bd);
  // 板边沉金
  g.strokeStyle='rgba(200,164,74,.55)'; g.lineWidth=1;
  g.strokeRect(x+1.5,y+1.5,bl-3,bd-3);
  // DSP (后部)
  const dw=S.dspL*s, dh=S.dspD*s;
  g.fillStyle=C('--chip');
  g.fillRect(x+bl*0.30, y+bd*0.58, dw, dh);
  g.strokeStyle='#39424e'; g.lineWidth=0.8; g.strokeRect(x+bl*0.30, y+bd*0.58, dw, dh);
  // COC (前缘中线)
  const cw=S.cocL*s, chh=S.cocD*s;
  g.fillStyle=C('--gold');
  g.fillRect(x+bl/2-cw/2, y+bd*0.10, cw, chh);
  g.strokeStyle='#8d7233'; g.lineWidth=0.8; g.strokeRect(x+bl/2-cw/2, y+bd*0.10, cw, chh);
  // 光纤端口示意
  g.strokeStyle='rgba(200,164,74,.9)'; g.lineWidth=1.2;
  g.beginPath(); g.moveTo(x+bl/2, y+bd*0.10); g.lineTo(x+bl/2, y+2); g.stroke();
  // 定位孔
  [[0.14,0.22],[0.86,0.22]].forEach(([fx,fy])=>{
    g.beginPath(); g.arc(x+bl*fx, y+bd*fy, Math.max(1,1.2*s), 0, 7);
    g.fillStyle='#0b1a15'; g.fill();
  });
  if(label){
    g.fillStyle='rgba(240,248,255,.92)'; g.font='9px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='top';
    g.fillText('DSP', x+bl*0.30+dw/2, y+bd*0.58+dh+2);
    g.textAlign='center'; g.textBaseline='bottom';
    g.fillText('COC', x+bl/2, y+bd*0.10-2);
  }
}
/* ---------------- 主视 X–Z ---------------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=76,padR=92,padT=48,padB=88;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/(S.H+S.handle));
  const bw=S.L*s, bh=(S.H+S.handle)*s;
  const x=padL+(w-padL-padR-bw)/2, yb=padT+(h-padT-padB-bh)/2+bh;   // yb = 笼底
  const X=v=>x+v*s, Y=v=>yb-v*s;
  // 地面/台面
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-26,yb); g.lineTo(x+bw+26,yb); g.stroke();
  // 笼体(钣金)
  const bodyTop=Y(S.H), bodyBot=yb;
  rrect(g, x, bodyTop, bw, bodyBot-bodyTop, 3, C('--met'), C('--metE'), 1.8);
  // 内腔(深色) + 10 层 × 4 位
  const ix=X(S.wall), iy=Y(S.H-S.topT), iw=(S.L-2*S.wall)*s, ih=(S.inH)*s;
  g.fillStyle='#20262e'; g.fillRect(ix, iy, iw, ih);
  g.strokeStyle='rgba(91,102,115,.9)'; g.lineWidth=1; g.strokeRect(ix, iy, iw, ih);
  // 每层: 托条 + 4 块板端面(深绿) + COC 金点
  for(let i=0;i<S.layers;i++){
    const zTop=S.baseT+i*S.pitch+S.pitch;             // 该层顶
    const yy=Y(zTop);
    // 托条
    g.strokeStyle='rgba(195,204,214,.55)'; g.lineWidth=1;
    g.beginPath(); g.moveTo(ix, yy+2); g.lineTo(ix+iw, yy+2); g.stroke();
    for(let k=0;k<S.slots;k++){
      const bx0=4+k*S.slotPitch;
      const px=X(S.wall+bx0), pw=(S.bL)*s;
      // 板端面
      const ph=Math.max(2, S.bT*s*2.4);
      g.fillStyle=C('--pcb'); g.fillRect(px, yy+2, pw, ph);
      g.strokeStyle=C('--pcbE'); g.lineWidth=0.6; g.strokeRect(px, yy+2, pw, ph);
      // COC 光引擎(前缘, 金色小块) —— 主视看到的是板端面的 COC
      g.fillStyle=C('--gold');
      const cw=Math.max(2, S.cocL*s), chh=Math.max(1.6, 3*s);
      g.fillRect(px+pw/2-cw/2, yy+2-ph*0.9, cw, chh);
    }
  }
  // 顶部提手
  const hx0=X(S.L*0.30), hx1=X(S.L*0.70), hy=Y(S.H);
  g.strokeStyle=C('--metD'); g.lineWidth=Math.max(3,6*s);
  g.beginPath(); g.moveTo(hx0,hy); g.lineTo(hx0+6, hy-S.handle*s+6);
  g.lineTo(hx1-6, hy-S.handle*s+6); g.lineTo(hx1, hy); g.stroke();
  // 角柱
  [S.wall/2, S.L-S.wall/2].forEach(cx=>{
    g.fillStyle=C('--met2'); g.fillRect(X(cx-S.wall/2), bodyTop, S.wall*s, bodyBot-bodyTop);
    g.strokeStyle=C('--metE'); g.lineWidth=1; g.strokeRect(X(cx-S.wall/2), bodyTop, S.wall*s, bodyBot-bodyTop);
  });
  // 铭牌
  g.fillStyle='#f2f6fa'; g.fillRect(X(S.L*0.10), Y(S.H*0.16), 52*s*1.0, 16*s);
  g.strokeStyle=C('--metE'); g.lineWidth=0.8; g.strokeRect(X(S.L*0.10), Y(S.H*0.16), 52*s, 16*s);
  g.fillStyle='#33414f'; g.font=Math.max(6,Math.min(9,9*s))+'px ui-monospace,monospace';
  g.textAlign='left'; g.textBaseline='middle';
  g.fillText('COC-40', X(S.L*0.10)+3, Y(S.H*0.16)+8*s);
  // 尺寸
  dimH(g, X(0), X(S.L), yb+34, '长 '+S.L+' mm');
  dimV(g, Y(S.H), yb, x+bw+34, '高 '+S.H, 1);
  dimV(g, Y(S.H+S.handle), Y(S.H), x-26, '提手 '+S.handle, -1);
  dimV(g, Y(S.baseT+S.pitch*3), Y(S.baseT), ix-22, '3×'+S.pitch, -1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText(S.layers+' 层 × '+S.slots+' 位 = '+S.cap+' 块 · 层距 '+S.pitch+' · 板 '+S.bL+'×'+S.bD+'×'+S.bT+' · COC 朝外', 12, h-9);
}
/* ---------------- 俯视 X–Y ---------------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=64,padR=96,padT=48,padB=232;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/S.D);
  const bw=S.L*s, bd=S.D*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  const X=v=>x+v*s, Y=v=>y+v*s;
  // 笼体外框 + 内腔
  rrect(g, x, y, bw, bd, 3, C('--met'), C('--metE'), 1.8);
  const ix=X(S.wall), iy=Y(S.wall), iw=(S.L-2*S.wall)*s, ih=(S.D-2*S.wall)*s;
  g.fillStyle='#20262e'; g.fillRect(ix, iy, iw, ih);
  // 4 块板 (取最上层)
  for(let k=0;k<S.slots;k++){
    const bx=ix+(4+k*S.slotPitch)*s;
    boardTop(g, bx, iy+2*s, s, k===1);
  }
  // 前缘(COC 侧)标注
  g.fillStyle='rgba(240,248,255,.9)'; g.font='bold 10px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='top';
  g.fillText('↓ 前缘 = COC 光耦合面 (朝外)', X(S.L*0.5), Y(S.D)-1);
  // 单板放大 (板组下方的空白区, 居中)
  const iw2=Math.min(196, Math.max(110, bw*0.62));
  const s2=iw2/S.bL, ih2=S.bD*s2;
  const bx2=x+(bw-iw2)/2, by2=y+bd+92;
  rrect(g, bx2-10, by2-16, iw2+20, ih2+34, 5, 'rgba(255,255,255,.97)', C('--metE'), 1.2);
  boardTop(g, bx2, by2, s2, true);
  g.fillStyle='rgba(60,72,86,.95)'; g.font='10px ui-monospace,monospace';
  g.textAlign='left'; g.textBaseline='top';
  g.fillText('单板放大 '+S.bL+'×'+S.bD+'×'+S.bT, bx2-6, by2-13);
  g.fillStyle=C('--dim'); g.font='10px ui-monospace,monospace';
  g.textAlign='right'; g.textBaseline='bottom';
  g.fillText('COC '+S.cocL+'×'+S.cocD+' / DSP '+S.dspL+'×'+S.dspD, bx2+iw2+6, by2+ih2+16);
  // 尺寸
  dimH(g, X(0), X(S.L), y+bd+28, '长 '+S.L+' mm');
  dimV(g, Y(0), Y(S.D), x+bw+26, '宽 '+S.D+' mm', 1);
  dimH(g, X(S.wall+4), X(S.wall+4+S.slotPitch), y+bd+56, '位节距 '+S.slotPitch.toFixed(0)+' (板'+S.bL+'+空'+(S.slotPitch-S.bL).toFixed(0)+')');
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视 · 4 位/层 · COC 前缘朝外 · 单板 60×40', 12, h-9);
}
/* ---------------- 左视 Y–Z ---------------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=70,padR=86,padT=48,padB=88;
  const s=Math.min((w-padL-padR)/S.D,(h-padT-padB)/(S.H+S.handle));
  const bd=S.D*s, bh=(S.H+S.handle)*s;
  const x=padL+(w-padL-padR-bd)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-18,yb); g.lineTo(x+bd+18,yb); g.stroke();
  const bodyTop=Y(S.H);
  rrect(g, x, bodyTop, bd, yb-bodyTop, 3, C('--met'), C('--metE'), 1.8);
  const ix=X(S.wall), iy=Y(S.H-S.topT), iw=(S.D-2*S.wall)*s, ih=S.inH*s;
  g.fillStyle='#20262e'; g.fillRect(ix, iy, iw, ih);
  g.strokeStyle='rgba(91,102,115,.9)'; g.lineWidth=1; g.strokeRect(ix, iy, iw, ih);
  // 10 层: 板剖面(深绿 1mm) + 托条 + COC 凸起
  for(let i=0;i<S.layers;i++){
    const zTop=S.baseT+i*S.pitch+S.pitch, yy=Y(zTop);
    const th=Math.max(2, S.bT*s*3);
    g.fillStyle=C('--pcb'); g.fillRect(ix+2*s, yy+2, iw-4*s, th);
    g.strokeStyle=C('--pcbE'); g.lineWidth=0.6; g.strokeRect(ix+2*s, yy+2, iw-4*s, th);
    // COC 凸起(前缘)
    g.fillStyle=C('--gold');
    g.fillRect(ix+2*s, yy+2-th*0.8, Math.max(2,S.cocD*s), Math.max(1.6,2.4*s));
    // 托条
    g.strokeStyle='rgba(195,204,214,.45)'; g.lineWidth=1;
    g.beginPath(); g.moveTo(ix, yy+2+th); g.lineTo(ix+iw, yy+2+th); g.stroke();
  }
  // 提手
  g.strokeStyle=C('--metD'); g.lineWidth=Math.max(3,6*s);
  g.beginPath(); g.moveTo(X(S.D*0.28), bodyTop); g.lineTo(X(S.D*0.34), bodyTop-S.handle*s+6);
  g.lineTo(X(S.D*0.66), bodyTop-S.handle*s+6); g.lineTo(X(S.D*0.72), bodyTop); g.stroke();
  // 定位销(底部)
  [S.D*0.25, S.D*0.75].forEach(cx=>{
    g.fillStyle=C('--metE'); g.fillRect(X(cx)-Math.max(2,2*s), yb, Math.max(4,4*s), Math.max(3,3*s));
  });
  dimH(g, X(0), X(S.D), yb+30, '宽 '+S.D+' mm');
  dimV(g, Y(S.H), yb, x+bd+26, '高 '+S.H, 1);
  dimV(g, Y(S.baseT+S.pitch), Y(S.baseT), ix-20, '层距 '+S.pitch, -1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · 左=COC 面 · 10 层剖面 · 板 1.0 + 托条 2', 12, h-9);
}
/* ---------------- 轴测 ---------------- */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const W=S.L, D=S.D, H=S.H, wl=S.wall;
  const pts=[];
  [[0,0,0],[W,0,0],[W,D,0],[0,D,0],[0,0,H],[W,0,H],[W,D,H],[0,D,H]].forEach(p=>pts.push(P(p[0],p[1],p[2])));
  const xs=pts.map(q=>q[0]), ys=pts.map(q=>q[1]);
  const s=Math.min((w-96)/(Math.max(...xs)-Math.min(...xs)),(h-96)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=(x,y,z)=>{const q=P(x,y,z);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]);}); g.closePath();
    if(fill){g.fillStyle=fill;g.fill();} if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();}};
  // 左右侧板
  face([M(0,0,0),M(0,D,0),M(0,D,H),M(0,0,H)],C('--met'),C('--metE'),1.4);
  face([M(W,0,0),M(W,D,0),M(W,D,H),M(W,0,H)],C('--met2'),C('--metE'),1.4);
  // 里面: 10 层 × 4 块板 (简易立体块)
  const box=(x0,y0,z0,dx,dy,dz,f1,f2,f3)=>{
    face([M(x0,y0+dy,z0),M(x0+dx,y0+dy,z0),M(x0+dx,y0+dy,z0+dz),M(x0,y0+dy,z0+dz)],f2,C('--metE'),0.5);
    face([M(x0,y0,z0+dz),M(x0+dx,y0,z0+dz),M(x0+dx,y0+dy,z0+dz),M(x0,y0+dy,z0+dz)],f1,C('--metE'),0.5);
    face([M(x0+dx,y0,z0),M(x0+dx,y0+dy,z0),M(x0+dx,y0+dy,z0+dz),M(x0+dx,y0,z0+dz)],f3,C('--metE'),0.5);
  };
  for(let i=0;i<S.layers;i++){
    const z=S.baseT+i*S.pitch+1;
    for(let k=0;k<S.slots;k++){
      const bx=wl+4+k*S.slotPitch;
      box(bx, wl, z, S.bL, S.bD, S.bT, C('--pcb'), '#173a2e', '#0b241c');
      // COC 金块
      box(bx+S.bL/2-2, wl+2, z+S.bT, 4, 4, 0.7, C('--gold'), '#b8933f', '#8d7233');
    }
  }
  // 顶面(开架) + 提手
  face([M(0,0,H),M(W,0,H),M(W,D,H),M(0,D,H)],'rgba(195,204,214,.55)',C('--metE'),1.0);
  const h0=M(W*0.30,D*0.5,H), h1=M(W*0.70,D*0.5,H+S.handle);
  g.strokeStyle=C('--metD'); g.lineWidth=Math.max(3,7*s);
  g.beginPath(); g.moveTo(M(W*0.30,D*0.3,H)[0],M(W*0.30,D*0.3,H)[1]);
  g.lineTo(M(W*0.34,D*0.5,H+S.handle)[0],M(W*0.34,D*0.5,H+S.handle)[1]);
  g.lineTo(M(W*0.66,D*0.5,H+S.handle)[0],M(W*0.66,D*0.5,H+S.handle)[1]);
  g.lineTo(M(W*0.70,D*0.3,H)[0],M(W*0.70,D*0.3,H)[1]); g.stroke();
  // 坐标
  const O=M(0,0,0);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=1.8;
  [['X',[1,0,0]],['Y',[0,1,0]],['Z',[0,0,1]]].forEach(([nm,d])=>{
    const e=M(d[0]*80,d[1]*80,d[2]*80);
    arrow(g,O[0],O[1],e[0],e[1],5);
    g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='middle';
    g.fillText(nm,e[0]+4,e[1]);
  });
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('料笼 '+S.L+'×'+S.D+'×'+S.H+' · '+S.layers+' 层 × '+S.slots+' 位 = '+S.cap+' 块裸板 (COC+DSP)', 12, h-20);
}
function publish(id){
  const cv=document.getElementById(id), im=document.getElementById('i'+id.slice(1));
  if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
}
function bind(id,fn){const cv=document.getElementById(id);if(!cv)return;
  const host=cv.parentElement;
  const run=()=>{ if(host.clientWidth>40&&host.clientHeight>40){ fn(); publish(id); } };
  if('ResizeObserver' in window) new ResizeObserver(run).observe(host);
  addEventListener('resize',run);
  requestAnimationFrame(run); setTimeout(run,150); setTimeout(run,600);}
function composite(){
  const ids=['cFr','cTop','cSd','cIso'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas'); cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/coc · COC 料笼 '+S.layers+' 层 × '+S.slots+' 位 = '+S.cap+' 块 · '+S.L+'×'+S.D+'×'+S.H, pad, 30);
  const pos=[[pad,40+pad],[pad+cw+pad,40+pad],[pad,40+pad+ch+pad],[pad+cw+pad,40+pad+ch+pad]];
  ids.forEach((id,i)=>g.drawImage(document.getElementById(id),pos[i][0],pos[i][1],cw,ch));
  return cv;
}
function showAll(){
  const cv=composite();
  try{ cv.toBlob(function(b){
      if(navigator.clipboard&&window.ClipboardItem){
        navigator.clipboard.write([new ClipboardItem({'image/png':b})])
          .then(()=>{bCopy.textContent='✅ 已复制到剪贴板';setTimeout(()=>bCopy.textContent='📋 复制整图',1800);})
          .catch(()=>openBig(cv));
      } else openBig(cv);
  },'image/png'); }catch(e){ openBig(cv); }
}
function openBig(cv){
  const w=window.open(''); if(!w) return;
  const d=w.document; d.title='space/coc 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cTop',drawTop); bind('cSd',drawSide); bind('cIso',drawIso);
</script></body></html>"""

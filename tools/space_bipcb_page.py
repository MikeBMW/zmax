#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/bipcb 页面 — BI 测试 PCB 载板 42 块 (2 列 × 21 层 × 4 模块) 三视图 (端口 8888)

原始需求 (2026-12-06): 「再增加这些 BI 测试的 PCB 板子, PCB 载板 42 块, 每块 4 个光模块,
                   将这 42 个板子分成两列, 每列 21 个, 按照老化箱的布局, 等比例, 一起画出来,
                   只要这 42 块板子, 落在一起的三视图」

几何 (与 space/bi 机架、space/chamber 老化箱同一套常量):
    PCB 载板   300 (宽 X) × 200 (深 Y) × 1.6 (厚)   — 高速板材 (Megtron 6/7) + 4 个 OSFP Cage
    排布       2 列 (左右各 1 列, 列间 40 = 中柱) × 21 层, 层距 66
    Cage/模块  每板 4 个; 模块 OSFP 107.5 (长) × 22.58 (宽) × 13.0 (高), 前缘外露 40
    总量       42 块 × 4 = 168 颗   (口述的 128 与算式不符, 按 42×4=168)
    整块尺寸   640 (X, 两列) × 200 (Y) × 1326 (Z, 20 层距) — 内腔 1000×860×1900 内居中
"""

SPEC = {"name": "BI 测试 PCB 载板 (42 块 × 4 = 168 颗)",
        "boardW": 300.0, "boardD": 200.0, "boardT": 1.6,
        "cols": 2, "layers": 21, "perBoard": 4, "boards": 42, "modules": 168,
        "colGap": 40.0, "pitch": 66.0,
        "modL": 107.5, "modW": 22.58, "modH": 13.0, "protrude": 40.0,
        "block": {"X": 640.0, "Y": 200.0, "Z": 1326.0},
        "case": {"inW": 1000.0, "inD": 860.0, "inH": 1900.0},
        "note": "42 块 × 4 = 168 颗 (口述 128 为笔误); 2 列 × 21 层, 层距 66, 列间 40"}

BIPCB_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/bipcb · BI 测试 PCB 载板 42 块 · 2 列 × 21 层 × 4 = 168 颗</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --pcb:#eef3f9;--pcbEdge:#93a6ba;--gold:#c8b26a;--goldE:#8d7233;
       --cage:#31404f;--led:#ef4444;--ink:#1f2937}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1.06fr 1fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/bipcb · <span id="nm">BI 测试 PCB 载板</span></h1>
  <span class="tag"><span class="val" id="vB"></span> 块 × <span class="val" id="vM"></span> 颗/块 = <span class="val" id="vT"></span> 颗 · <span class="val" id="vC"></span> 列 × <span class="val" id="vL"></span> 层 · 板 <span class="val" id="vS"></span> · 层距 <span class="val" id="vP"></span></span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制三联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · 2 列 × 21 层, 每板 4 颗模块端面</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>俯视图 (TOP) · 单层两列 640 × 200 (21 层重合)</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · 深 200 + 外露 40, 21 层</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={bW:+Q.get('bw')||300, bD:+Q.get('bd')||200, bT:1.6,
         cols:2, layers:+Q.get('layers')||21, perBoard:4,
         gap:+Q.get('gap')||40, pitch:+Q.get('pitch')||66,
         mL:107.5, mW:22.58, mH:13.0, pro:40};
S.boards=S.cols*S.layers; S.mods=S.boards*S.perBoard;
S.blockX=S.cols*S.bW+(S.cols-1)*S.gap; S.blockZ=(S.layers-1)*S.pitch+S.bT;
vB.textContent=S.boards; vM.textContent=S.perBoard; vT.textContent=S.mods;
vC.textContent=S.cols; vL.textContent=S.layers;
vS.textContent=S.bW+'×'+S.bD+'×'+S.bT; vP.textContent=S.pitch;
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2);
  const host=cv.parentElement;
  const w=Math.max(2,(host.clientWidth||cv.clientWidth||320)-2);
  const h=Math.max(2,(host.clientHeight||cv.clientHeight||240)-2);
  cv.width=w*dpr|0; cv.height=h*dpr|0;
  cv.style.width=w+'px'; cv.style.height=h+'px';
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
/* 一块板在 (bx,bz) 处, 宽 bW, 高 4 个模块端面 —— 主视图用 */
function boardFront(g,X,Y,s,px,bz,bw,label){
  const th=Math.max(3, S.bT*s*4);           // 板厚视觉放大
  const yb=Y(bz), x0=X(px), wb=bw*s;
  // PCB
  g.fillStyle=C('--pcb'); g.fillRect(x0, yb-th, wb, th);
  g.strokeStyle=C('--pcbEdge'); g.lineWidth=0.9; g.strokeRect(x0, yb-th, wb, th);
  // 4 个 Cage + 模块端面
  const seg=bw/S.perBoard;
  for(let k=0;k<S.perBoard;k++){
    const cw=seg*0.80*s, ch=Math.max(5, S.mH*s);
    const cx=x0+(k*seg+seg*0.10)*s;
    // cage 外框
    g.fillStyle=C('--cage'); g.fillRect(cx-1, yb-th-ch-1, cw+2, ch+2);
    // 模块端面(金)
    g.fillStyle=C('--gold'); g.fillRect(cx, yb-th-ch, cw, ch);
    g.strokeStyle=C('--goldE'); g.lineWidth=0.7; g.strokeRect(cx, yb-th-ch, cw, ch);
    // 拉环(绿)
    g.fillStyle='#3fae6a'; g.fillRect(cx+cw*0.36, yb-th-ch-ch*0.30, cw*0.28, ch*0.26);
    // LED
    g.beginPath(); g.arc(cx+cw*0.90, yb-th-ch*0.35, Math.max(1.1, s*1.6), 0, 7);
    g.fillStyle=C('--led'); g.fill();
  }
  // 板号
  g.fillStyle='rgba(90,102,114,.95)'; g.font=Math.max(8,Math.min(10,s*10))+'px ui-monospace,monospace';
  g.textAlign='right'; g.textBaseline='middle';
  // (号在外部由调用方画)
}
/* ---------------- 主视: 2 列 × 21 层 ---------------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=86,padR=92,padT=48,padB=88;
  const H=S.blockZ;
  const s=Math.min((w-padL-padR)/S.blockX,(h-padT-padB)/H);
  const bw=S.blockX*s, bh=H*s;
  const x=padL+(w-padL-padR-bw)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  // 层基准线(浅)
  g.strokeStyle='rgba(147,166,186,.28)'; g.lineWidth=0.8;
  for(let i=0;i<S.layers;i++){
    const yy=Y(i*S.pitch);
    g.beginPath(); g.moveTo(X(0)-6, yy); g.lineTo(X(S.blockX)+6, yy); g.stroke();
  }
  // 两列
  let n=0;
  for(let c=0;c<S.cols;c++){
    const px=c*(S.bW+S.gap);
    for(let i=0;i<S.layers;i++){
      boardFront(g,X,Y,s,px,i*S.pitch,S.bW);
      n++;
      // 板号
      g.fillStyle='rgba(90,102,114,.9)'; g.font=Math.max(8,Math.min(10,s*7))+'px ui-monospace,monospace';
      if(c===0){ g.textAlign='right'; g.fillText('B'+n, X(px)-5, Y(i*S.pitch)-Math.max(3,S.bT*s*2)); }
      else { g.textAlign='left'; g.fillText('B'+n, X(px+S.bW)+5, Y(i*S.pitch)-Math.max(3,S.bT*s*2)); }
    }
    // 列框
    g.strokeStyle='rgba(107,119,132,.55)'; g.lineWidth=1; g.setLineDash([4,3]);
    g.strokeRect(X(px)-2, Y((S.layers-1)*S.pitch)-Math.max(8,S.bT*s*6), (S.bW)*s+4, bh+Math.max(8,S.bT*s*6));
    g.setLineDash([]);
    g.fillStyle='rgba(90,102,114,.95)'; g.font='bold 10px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='top';
    g.fillText(c===0?'左列 B1~B21':'右列 B22~B42', X(px+S.bW/2), yb+56);
  }
  // 尺寸
  dimH(g, X(0), X(S.bW), Y((S.layers-1)*S.pitch)-30, '单板 '+S.bW);
  dimH(g, X(0), X(S.blockX), yb+34, '两列 '+S.blockX);
  dimV(g, Y((S.layers-1)*S.pitch), yb, X(S.blockX)+34, '21 层 '+(S.layers-1)*S.pitch, 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText(S.boards+' 块 = 2 列 × '+S.layers+' 层 · 每块 '+S.perBoard+' 颗 → '+S.mods+' 颗 · 层距 '+S.pitch+' · 列间 '+S.gap, 12, h-9);
}
/* ---------------- 俯视: 单层两列 ---------------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=64,padR=84,padT=46,padB=100;
  const Wtot=S.blockX, Dtot=S.bD+S.pro;
  const s=Math.min((w-padL-padR)/Wtot,(h-padT-padB)/Dtot);
  const bw=Wtot*s, bd=Dtot*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  const X=v=>x+v*s, Yd=v=>y+(Dtot-v)*s;      // v=0 为前(门)侧 → 画在下方
  for(let c=0;c<S.cols;c++){
    const px=c*(S.bW+S.gap);
    // PCB
    rrect(g, X(px), Yd(S.pro+S.bD), S.bW*s, S.bD*s, 2, C('--pcb'), C('--pcbEdge'), 1.3);
    // 板号
    g.fillStyle='rgba(90,102,114,.9)'; g.font='10px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='top';
    g.fillText(c===0?'左列 B1~B21':'右列 B22~B42', X(px+S.bW/2), Yd(S.pro+S.bD)+4);
    // 4 个模块(长 107.5, 宽 22.58, 前缘外露 40)
    const y0=S.pro;                       // 板前缘(插入口)
    for(let k=0;k<S.perBoard;k++){
      const cx=px+ (k+0.5)*(S.bW/S.perBoard) - S.mW/2;
      // 模块本体(在板上方, 向板内延伸 mL)
      g.fillStyle=C('--gold');
      g.fillRect(X(cx), Yd(y0+S.mL), S.mW*s, S.mL*s);
      g.strokeStyle=C('--goldE'); g.lineWidth=0.8;
      g.strokeRect(X(cx), Yd(y0+S.mL), S.mW*s, S.mL*s);
      // 外露段(前缘 0..pro, 画在最下方)
      g.fillStyle='#d8c684';
      g.fillRect(X(cx), Yd(S.pro), S.mW*s, S.pro*s);
      g.strokeRect(X(cx), Yd(S.pro), S.mW*s, S.pro*s);
      // 拉环(前缘外)
      g.fillStyle='#3fae6a';
      g.fillRect(X(cx+S.mW*0.30), Yd(0), S.mW*0.40*s, Math.max(3,7*s));
      // 编号
      if(s>0.5){
        g.fillStyle='rgba(60,50,20,.85)'; g.font='9px ui-monospace,monospace';
        g.textAlign='center'; g.textBaseline='middle';
        g.fillText((c*S.layers*0+ (k+1)), X(cx+S.mW/2), Yd(S.pro+S.mL*0.55));
      }
    }
  }
  // 中缝
  g.strokeStyle='rgba(107,119,132,.5)'; g.setLineDash([5,4]); g.lineWidth=1;
  g.beginPath(); g.moveTo(X(S.bW), y-4); g.lineTo(X(S.bW), y+bd+4); g.stroke(); g.setLineDash([]);
  // 尺寸
  dimH(g, X(0), X(S.bW), y+bd+24, '单板宽 '+S.bW);
  dimH(g, X(0), X(Wtot), y+bd+48, '两列 '+S.blockX);
  dimV(g, Yd(S.pro+S.bD), Yd(S.pro), X(Wtot)+24, '板深 '+S.bD, 1);
  dimV(g, Yd(S.pro), Yd(0), X(Wtot)+56, '外露 '+S.pro, 1);
  // 坐标
  const ax0=x-42, ay0=y+34;
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(ax0,ay0,3.5,0,7); g.fill();
  arrow(g,ax0,ay0,ax0+64,ay0,6); arrow(g,ax0,ay0,ax0,ay0-52,6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',ax0+70,ay0); g.textAlign='center'; g.fillText('Y',ax0,ay0-64);
  g.textAlign='left'; g.fillText('O(0,0)',ax0-2,ay0+14);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视 · 单层两列 640×200 (21 层重合) · 每板 4 模块 107.5×22.58 · 前(下)为门侧, 外露 40', 12, h-8);
}
/* ---------------- 左视: 深 + 21 层 ---------------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=66,padR=80,padT=44,padB=74;
  const Dtot=S.bD+S.pro, Htot=S.blockZ;
  const s=Math.min((w-padL-padR)/Dtot,(h-padT-padB)/Htot);
  const bd=Dtot*s, bh=Htot*s;
  const x=padL+(w-padL-padR-bd)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  for(let i=0;i<S.layers;i++){
    const yy=Y(i*S.pitch), th=Math.max(3,S.bT*s*3.5);
    // 板(剖面)
    g.fillStyle=C('--pcb'); g.fillRect(X(S.pro), yy-th, S.bD*s, th);
    g.strokeStyle=C('--pcbEdge'); g.lineWidth=0.8; g.strokeRect(X(S.pro), yy-th, S.bD*s, th);
    // 模块(前缘外露, 高 mH)
    const mh=Math.max(4,S.mH*s*2.0);
    g.fillStyle=C('--gold'); g.fillRect(X(0), yy-th-mh, S.pro*s, mh);
    g.strokeStyle=C('--goldE'); g.lineWidth=0.7; g.strokeRect(X(0), yy-th-mh, S.pro*s, mh);
    // 板上模块本体(细线示意)
    g.strokeStyle='rgba(200,178,106,.75)'; g.lineWidth=0.8; g.setLineDash([3,3]);
    g.beginPath(); g.moveTo(X(S.pro), yy-th-mh*0.6); g.lineTo(X(S.pro+S.mL), yy-th-mh*0.6); g.stroke();
    g.setLineDash([]);
  }
  // 层基准
  g.strokeStyle='rgba(147,166,186,.25)'; g.lineWidth=0.8;
  for(let i=0;i<S.layers;i++){
    const yy=Y(i*S.pitch);
    g.beginPath(); g.moveTo(x-6, yy); g.lineTo(x+bd+6, yy); g.stroke();
  }
  g.fillStyle='rgba(90,102,114,.95)'; g.font='bold 10px ui-monospace,monospace';
  g.textAlign='left';  g.textBaseline='bottom'; g.fillText('FRONT', X(0), yb+14);
  g.textAlign='right'; g.textBaseline='top';    g.fillText('REAR', X(Dtot), Y(Htot)-12);
  dimH(g, X(0), X(Dtot), yb+34, '深 '+(S.bD+S.pro)+' (板 '+S.bD+' + 外露 '+S.pro+')');
  dimV(g, Y(Htot), yb, x+bd+30, '21 层 '+(S.layers-1)*S.pitch, 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · 每层 板 1.6 + 模块 13 高 · 层距 '+S.pitch+' · 21 层叠高 '+(S.layers-1)*S.pitch, 12, h-9);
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
  const ids=['cFr','cTop','cSd'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*3+pad*4; cv.height=ch+pad*2+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/bipcb · PCB 载板 '+S.boards+' 块 = 2 列 × '+S.layers+' 层 × '+S.perBoard+' = '+S.mods+' 颗', pad, 30);
  ids.forEach((id,i)=>g.drawImage(document.getElementById(id), pad+i*(cw+pad), 40+pad, cw, ch));
  return cv;
}
function showAll(){
  const cv=composite();
  try{ cv.toBlob(function(b){
      if(navigator.clipboard && window.ClipboardItem){
        navigator.clipboard.write([new ClipboardItem({'image/png':b})])
          .then(()=>{bCopy.textContent='✅ 已复制到剪贴板';setTimeout(()=>bCopy.textContent='📋 复制整图',1800);})
          .catch(()=>{openBig(cv);});
      } else openBig(cv);
    },'image/png'); }catch(e){ openBig(cv); }
}
function openBig(cv){
  const w=window.open(''); if(!w) return;
  const d=w.document; d.title='space/bipcb 三联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cTop',drawTop); bind('cSd',drawSide);
</script></body></html>"""

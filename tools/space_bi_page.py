#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/bi 页面 — 光模块 Burn-in 老化机架 三视图 + 轴测 (端口 8888)

规格 (2026-12-06): 21 层 × 2 排(左右) × 4 模块/板 = 168 颗 800G/1.6T
    立式铝型材机柜, 中间两根立柱分左右两排; 每层左右各 1 块 PCB 载板(4×Cage);
    导轨滚轮抽拉, 红色 LED 状态灯, 下进上出垂直风道, 后侧集中供电/高速走线.

画法取值 (按"高 1600 / 宽 700 / 深 560"这一档):
    外形     宽 700 (X) × 深 560 (Y) × 高 1600 (Z)
    层数     21 层, 层距 66 mm, 首层台面 z=160
    PCB 载板  300 (宽) × 200 (深) × 1.6 mm, 每层左右各 1 块 → 42 块
    Cage     每板 4 个 OSFP 笼 (24 mm 节距), 插 800G/1.6T 模块 → 168 颗
    立柱     40×40 铝型材 ×5 (左右角柱 2 + 中柱 2 + 背柱 1)
    脚轮     φ100 ×4 + 地脚, 底部风机墙 (4 风机), 顶部出风
    满载功耗 168 × 20 W ≈ 3.4 kW (估算), 建议地面承重按 180 kg 设计
"""

SPEC = {"name": "Burn-in 老化机架 (21 层 × 2 排 × 4)", "W": 700.0, "D": 560.0, "H": 1600.0,
        "layers": 21, "rows": 2, "perBoard": 4, "total": 168,
        "pitch": 66.0, "firstZ": 160.0,
        "boardW": 300.0, "boardD": 200.0, "boardT": 1.6,
        "post": 40.0, "casterD": 100.0, "fans": 4,
        "temptC": 70, "hours": 168, "powerW": 20,
        "note": "168 颗满载 ≈ 3.4 kW; 满载约 150~180 kg; 建议地脚+防倾倒固定"}

BI_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/bi · Burn-in 老化机架 21×2×4 = 168</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --frame:#8b98a6;--frameEdge:#5b6673;--pcb:#eef3f9;--pcbEdge:#9fb0c2;
       --gold:#c8b26a;--cage:#31404f;--led:#ef4444;--fan:#3c4753;--ink:#1f2937}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 0.92fr 0.92fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pIso{grid-row:span 2} #pSd{grid-row:span 1}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/bi · <span id="nm">Burn-in 老化机架</span></h1>
  <span class="tag"><span class="val" id="vL"></span> 层 × <span class="val" id="vR"></span> 排 × <span class="val" id="vB"></span> 颗 = <span class="val" id="vT"></span> 颗 · <span class="val" id="vW"></span>×<span class="val" id="vD"></span>×<span class="val" id="vH"></span> mm</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · 700 × 1600 · 21 层 × 2 排</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>俯视图 (TOP) · 700 × 560</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE) · 深 560 × 高 1600</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIso"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={W:+Q.get('W')||700, D:+Q.get('D')||560, H:+Q.get('H')||1600,
         layers:+Q.get('layers')||21, rows:2, perBoard:4,
         pitch:+Q.get('pitch')||66, firstZ:+Q.get('firstZ')||160,
         boardW:+Q.get('bw')||300, boardD:+Q.get('bd')||200, boardT:1.6,
         post:40, casterD:100, fans:4, powerW:20};
S.total=S.layers*S.rows*S.perBoard;
vL.textContent=S.layers; vR.textContent=S.rows; vB.textContent=S.perBoard; vT.textContent=S.total;
vW.textContent=S.W; vD.textContent=S.D; vH.textContent=S.H;
document.title='space/bi · Burn-in 机架 '+S.layers+'×'+S.rows+'×'+S.perBoard+'='+S.total;
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2);
  const r=cv.getBoundingClientRect();
  cv.width=Math.max(2,r.width*dpr|0); cv.height=Math.max(2,r.height*dpr|0);
  const g=cv.getContext('2d'); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,r.width,r.height);
  return {g,w:r.width,h:r.height};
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
  g.beginPath(); r=Math.min(r,Math.abs(w)/2,Math.abs(h)/2);
  g.moveTo(x+r,y); g.arcTo(x+w,y,x+w,y+h,r); g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r); g.arcTo(x,y,x+w,y,r); g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}
}
/* 一层的高度 z (台面) */
const lvZ=i=>S.firstZ+i*S.pitch;

/* ---------------- 主视 ---------------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=62,padR=78,padT=42,padB=54;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/S.H);
  const bw=S.W*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bw)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  const ps=S.post*s;
  // 地面线
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-24,yb); g.lineTo(x+bw+24,yb); g.stroke();
  // 底板/风机墙 (0 ~ firstZ-20)
  const fanTop=Y(S.firstZ-24);
  rrect(g, X(S.post), fanTop, bw-2*ps, yb-fanTop, 2, '#1f2831', C('--frameEdge'), 1.2);
  for(let i=0;i<S.fans;i++){
    const cx=x+bw*(i+0.5)/S.fans, cy=(fanTop+yb)/2, rr=Math.max(3,Math.min(Math.abs(yb-fanTop)*0.40, bw/(S.fans*3)));
    g.beginPath(); g.arc(cx,cy,rr,0,7); g.fillStyle=C('--fan'); g.fill();
    g.strokeStyle='#8b98a6'; g.lineWidth=1; g.stroke();
    for(let k=0;k<5;k++){const a=k*Math.PI*2/5;
      g.beginPath(); g.moveTo(cx,cy); g.lineTo(cx+rr*0.85*Math.cos(a), cy+rr*0.85*Math.sin(a));
      g.strokeStyle='rgba(200,215,230,.5)'; g.stroke();}
  }
  // 21 层: 左右各一块 PCB 载板 + 4 个 Cage + LED
  const leftX0=S.post, leftX1=S.W/2-20, rightX0=S.W/2+20, rightX1=S.W-S.post;
  for(let i=0;i<S.layers;i++){
    const z=lvZ(i), yb0=Y(z), th=Math.max(2,S.boardT*s*3.2);
    // 层横梁
    g.strokeStyle='rgba(139,152,166,.85)'; g.lineWidth=1;
    g.beginPath(); g.moveTo(X(S.post), yb0); g.lineTo(X(S.W-S.post), yb0); g.stroke();
    [[leftX0,leftX1],[rightX0,rightX1]].forEach(([x0,x1])=>{
      // PCB
      g.fillStyle=C('--pcb'); g.fillRect(X(x0), yb0-th, (x1-x0)*s, th);
      g.strokeStyle=C('--pcbEdge'); g.lineWidth=0.8; g.strokeRect(X(x0), yb0-th, (x1-x0)*s, th);
      // 4 个 Cage(已插模块, 金色)
      const n=S.perBoard, seg=(x1-x0)/n;
      for(let k=0;k<n;k++){
        const cx0=X(x0+k*seg), cw=(seg*s)*0.74, ch=Math.max(3, th*1.15);
        g.fillStyle=C('--gold'); g.fillRect(cx0+(seg*s-cw)/2, yb0-th-ch*0.15, cw, ch);
        g.strokeStyle='#8d7233'; g.lineWidth=0.6; g.strokeRect(cx0+(seg*s-cw)/2, yb0-th-ch*0.15, cw, ch);
        // LED
        if((i+k)%3===0){
          g.beginPath(); g.arc(cx0+(seg*s)/2, yb0-th*0.5, Math.max(1.2,s*2.2), 0, 7);
          g.fillStyle=C('--led'); g.fill();
        }
      }
    });
  }
  // 5 根立柱 (左右角柱 + 中间 2 根)
  [[S.post/2],[S.W/2-20],[S.W/2+20],[S.W-S.post/2]].forEach(([cx0])=>{
    g.fillStyle=C('--frame'); g.fillRect(X(cx0-ps/2), Y(S.H), ps, (S.H-S.firstZ+24)*s);
    g.strokeStyle=C('--frameEdge'); g.lineWidth=1; g.strokeRect(X(cx0-ps/2), Y(S.H), ps, (S.H-S.firstZ+24)*s);
  });
  // 顶部封板
  rrect(g, X(S.post), Y(S.H), bw-2*ps, Math.max(4,18*s), 1, '#a4b0bd', C('--frameEdge'), 1);
  // 脚轮
  [S.W*0.18, S.W*0.82].forEach(cx0=>{
    const r=S.casterD/2*s;
    g.beginPath(); g.arc(X(cx0), yb-r*0.9, r, 0, 7);
    g.fillStyle='#2b3441'; g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1.3; g.stroke();
    g.beginPath(); g.arc(X(cx0), yb-r*0.9, r*0.32, 0, 7); g.fillStyle='#9aa5b1'; g.fill();
  });
  // 尺寸
  dimH(g, X(0), X(S.W), yb+30, '宽 '+S.W+' mm');
  dimV(g, Y(S.H), yb, x+bw+32, '高 '+S.H+' mm', 1);
  dimV(g, Y(lvZ(0)), yb, x-26, '首层 '+(S.firstZ), -1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText(S.layers+' 层 × 2 排 × '+S.perBoard+' = '+S.total+' 颗 · 层距 '+S.pitch+' · 单板 '+(S.W/2-20-S.post).toFixed(0), 12, h-9);
}
/* ---------------- 俯视 ---------------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=66,padR=70,padT=42,padB=96;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/S.D);
  const bw=S.W*s, bd=S.D*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  const X=v=>x+v*s, Y=v=>y+v*s;
  // 外框
  rrect(g,x,y,bw,bd,2,'rgba(139,152,166,.12)',C('--frameEdge'),1.6);
  // 4 角柱 + 中柱
  const ps=S.post*s;
  [[0,0],[S.W-S.post,0],[0,S.D-S.post],[S.W-S.post,S.D-S.post],[S.W/2-20,0],[S.W/2-20,S.D-S.post]]
    .forEach(([px,py])=>{ g.fillStyle=C('--frame'); g.fillRect(X(px),Y(py),ps,ps);
      g.strokeStyle=C('--frameEdge'); g.lineWidth=1; g.strokeRect(X(px),Y(py),ps,ps); });
  // 左右两排 PCB(虚线)
  g.setLineDash([5,4]); g.strokeStyle='rgba(49,64,79,.75)'; g.lineWidth=1.2;
  [[S.post, S.W/2-20],[S.W/2+20, S.W-S.post]].forEach(([x0,x1])=>{
    g.strokeRect(X(x0), Y(S.D-S.boardD-40), (x1-x0)*s, S.boardD*s);
  });
  g.setLineDash([]);
  // 前部风机墙(4 风机)
  const fy=Y(S.D-24);
  for(let i=0;i<S.fans;i++){
    const cx=x+bw*(i+0.5)/S.fans, cy=fy+Math.max(6,10*s);
    g.beginPath(); g.arc(cx,cy,Math.min(9, bw/(S.fans*3.4)), 0, 7);
    g.fillStyle=C('--fan'); g.fill(); g.strokeStyle='#8b98a6'; g.lineWidth=0.9; g.stroke();
  }
  // 气流箭头(前→后)
  g.strokeStyle='rgba(34,197,94,.85)'; g.fillStyle='rgba(34,197,94,.85)'; g.lineWidth=1.8;
  arrow(g, x+bw*0.5, y+bd-8, x+bw*0.5, y+bd*0.25, 7);
  // 坐标
  const ax0=x-22, ay0=y+bd+26;
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(x,y+bd,3.5,0,7); g.fill();
  arrow(g,ax0,ay0,ax0+70,ay0,6); arrow(g,ax0,ay0,ax0,ay0-58,6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',ax0+76,ay0); g.textAlign='center'; g.fillText('Y',ax0,ay0-70);
  g.textAlign='right'; g.fillText('O(0,0)',x-8,y+bd+10);
  dimH(g, x, x+bw, y+bd+50, '宽 '+S.W+' mm');
  dimV(g, y, y+bd, x+bw+28, '深 '+S.D+' mm', 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视 · 两排 PCB 各 '+(S.W/2-20-S.post).toFixed(0)+' 宽 · 中柱分隔 · 风机墙 '+S.fans+' 台', 12, h-9);
}
/* ---------------- 左视: 深 560 × 高 1600 (前面在左) ---------------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=64,padR=64,padT=44,padB=48;
  const s=Math.min((w-padL-padR)/S.D,(h-padT-padB)/S.H);
  const bd=S.D*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bd)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  const ps=S.post*s;
  // 地面
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-18,yb); g.lineTo(x+bd+18,yb); g.stroke();
  // 风机墙(前, 左端)
  const fanTop=Y(S.firstZ-24);
  rrect(g, X(0), fanTop, Math.max(10, 30*s), yb-fanTop, 2, '#1f2831', C('--frameEdge'), 1.1);
  // 21 层: 板(边缘) + 前端模块
  for(let i=0;i<S.layers;i++){
    const z=lvZ(i), y0=Y(z), th=Math.max(2,3*s);
    // PCB 深度 200, 从 y=40 起
    g.fillStyle=C('--pcb'); g.fillRect(X(40), y0-th, S.boardD*s, th);
    g.strokeStyle=C('--pcbEdge'); g.lineWidth=0.7; g.strokeRect(X(40), y0-th, S.boardD*s, th);
    // 前端模块(金色, 前缘 0..40)
    g.fillStyle=C('--gold'); g.fillRect(X(6), y0-th-Math.max(2,9*s), Math.max(3,30*s), Math.max(2,9*s));
    g.strokeStyle='#8d7233'; g.lineWidth=0.5;
    g.strokeRect(X(6), y0-th-Math.max(2,9*s), Math.max(3,30*s), Math.max(2,9*s));
  }
  // 前后立柱
  [0, S.D-S.post].forEach(px=>{
    g.fillStyle=C('--frame'); g.fillRect(X(px), Y(S.H), ps, (S.H-S.firstZ+24)*s);
    g.strokeStyle=C('--frameEdge'); g.lineWidth=1; g.strokeRect(X(px), Y(S.H), ps, (S.H-S.firstZ+24)*s);
  });
  // 顶板
  rrect(g, X(0), Y(S.H), bd, Math.max(4,16*s), 1, '#a4b0bd', C('--frameEdge'), 1);
  // 脚轮
  [S.D*0.2, S.D*0.8].forEach(cx0=>{
    const r=S.casterD/2*s;
    g.beginPath(); g.arc(X(cx0), yb-r*0.9, r, 0, 7);
    g.fillStyle='#2b3441'; g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1.2; g.stroke();
  });
  // FRONT / REAR
  g.fillStyle='rgba(90,102,114,.95)'; g.font='bold 10px ui-monospace,monospace';
  g.textAlign='left'; g.textBaseline='bottom'; g.fillText('FRONT', X(1), yb-4);
  g.textAlign='right'; g.textBaseline='top';   g.fillText('REAR', X(S.D), Y(S.H)-10);
  dimH(g, X(0), X(S.D), yb+28, '深 '+S.D+' mm');
  dimV(g, Y(S.H), yb, x-24, '高 '+S.H, -1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · 前(左) 模块面 + 风机墙 → 后(右) 走线 · 层距 '+S.pitch, 12, h-8);
}
/* ---------------- 轴测 ---------------- */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const Wd=S.W, Dd=S.D, Ht=S.H, ps=S.post;
  const pts=[];
  const push=p=>{const q=P(...p); pts.push(q);};
  [[0,0,0],[Wd,0,0],[Wd,Dd,0],[0,Dd,0],[0,0,Ht],[Wd,0,Ht],[Wd,Dd,Ht],[0,Dd,Ht]].forEach(push);
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const s=Math.min((w-100)/(Math.max(...xs)-Math.min(...xs)),(h-84)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();}};
  const box=(x0,y0,z0,dx,dy,dz,f1,f2,f3,st,lw)=>{
    face([[x0,y0+dy,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f2,st,lw);
    face([[x0+dx,y0,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0+dx,y0,z0+dz]],f3,st,lw);
    face([[x0,y0,z0+dz],[x0+dx,y0,z0+dz],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f1,st,lw);
    face([[x0,y0,z0],[x0+dx,y0,z0],[x0+dx,y0,z0+dz],[x0,y0,z0+dz]],f3,st,lw);
  };
  // 立柱
  const posts=[[0,0],[Wd-ps,0],[0,Dd-ps],[Wd-ps,Dd-ps],[Wd/2-20,0],[Wd/2-20,Dd-ps]];
  posts.slice().sort((a,b)=>(b[0]+b[1])-(a[0]+a[1])).forEach(([px,py])=>{
    box(px,py,S.casterD/2,ps,ps,Ht-S.casterD/2,'#b7c2cd',C('--frame'),C('--frameEdge'),C('--frameEdge'),1);
  });
  // 21 层 PCB (每层左右各一块), 从远到近
  const leftX0=ps, leftX1=Wd/2-20, rightX0=Wd/2+20, rightX1=Wd-ps;
  for(let i=S.layers-1;i>=0;i--){
    const z=lvZ(i);
    [[leftX0,leftX1],[rightX0,rightX1]].forEach(([x0,x1])=>{
      const y0=44;
      // 板
      box(x0, y0, z-3, x1-x0, S.boardD, 3, C('--pcb'), '#cdd8e4', '#b7c4d2', C('--pcbEdge'), 0.7);
      // 4 个已插模块(金色, 前缘露出)
      const n=S.perBoard, seg=(x1-x0)/n;
      for(let k=0;k<n;k++){
        box(x0+seg*k+seg*0.14, 0, z, seg*0.70, 42, 12, '#c8b26a','#b8a05e','#a08a4e','#8d7233',0.5);
      }
    });
  }
  // 底部风机墙
  box(ps, 2, 18, Wd-2*ps, 26, S.firstZ-42, '#232c36', '#2d3843', '#1b232b', '#5b6673', 0.8);
  // 脚轮
  posts.slice(0,4).forEach(([px,py])=>{
    const c0=M([px+ps/2, py+ps/2, S.casterD/2]);
    g.beginPath(); g.arc(c0[0],c0[1], S.casterD/2*s*0.85, 0, 7);
    g.fillStyle='#2b3441'; g.fill(); g.strokeStyle='#11161b'; g.lineWidth=1.1; g.stroke();
  });
  // 坐标
  const O=M([0,0,0]), AX=M([Wd*0.45,0,0]), AY=M([0,Dd*0.5,0]), AZ=M([0,0,Ht*1.06]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6); arrow(g,O[0],O[1],AY[0],AY[1],6); arrow(g,O[0],O[1],AZ[0],AZ[1],6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',AX[0]+5,AX[1]); g.fillText('Y',AY[0]+5,AY[1]);
  g.textAlign='center'; g.fillText('Z',AZ[0],AZ[1]-11);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('Burn-in 机架 '+S.layers+' 层 × 2 排 × '+S.perBoard+' = '+S.total+' 颗 · '+Wd+'×'+Dd+'×'+Ht+' mm', 12, h-20);
}
function publish(id){
  const cv=document.getElementById(id), im=document.getElementById('i'+id.slice(1));
  if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
}
function bind(id,fn){const cv=document.getElementById(id);if(!cv)return;
  const run=()=>{const r=cv.getBoundingClientRect(); if(r.width>20&&r.height>20){ fn(); publish(id); }};
  if('ResizeObserver' in window) new ResizeObserver(run).observe(cv);
  requestAnimationFrame(run); setTimeout(run,120); setTimeout(run,500);}
function composite(){
  const ids=['cFr','cTop','cSd','cIso'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/bi · Burn-in 老化机架 '+S.layers+' 层 × 2 排 × '+S.perBoard+' = '+S.total+' 颗 · '+S.W+'×'+S.D+'×'+S.H, pad, 30);
  const pos=[[pad,40+pad],[pad+cw+pad,40+pad],[pad,40+pad+ch+pad],[pad+cw+pad,40+pad+ch+pad]];
  ids.forEach((id,i)=>g.drawImage(document.getElementById(id),pos[i][0],pos[i][1],cw,ch));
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
  const d=w.document; d.title='space/bi 三联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cIso',drawIso); bind('cTop',drawTop); bind('cSd',drawSide);
</script></body></html>"""

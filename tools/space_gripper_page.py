#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/gripper 页面 — 微型电动夹爪 三视图 + 轴测 (端口 8888)

设计取值 (老倪给的范围 → 选定):
    本体宽度 W = 36 mm      (30~40 微型款典型)
    本体深度 D = 40 mm      (30~45 方形截面)
    本体高度 H = 80 mm      (70~90, 决定安装空间)
    夹指   8 × 12 × 30 mm   (两片, 可换)
    总高    110 mm          (80 + 30, 落在 100~120)
    开口行程 ST = 20 mm     (单侧 ±10)
    重量    ≈ 0.5 kg        (0.4~0.6 微型款)

坐标: 原点在**本体底面中心**(法兰安装面), +X 右(宽 36), +Y 后(深 40), +Z 上(高)
"""

SPEC = {"name": "微型电动夹爪", "W": 36.0, "D": 40.0, "H": 80.0,
        "fingerW": 8.0, "fingerD": 12.0, "fingerL": 30.0,
        "stroke": 20.0, "mass_kg": 0.5,
        "total_H": 110.0}

GRIPPER_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/gripper · 微型电动夹爪 36×40×80 · 总高 110</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;--body:#2b3441;--body2:#1d242e;--fg:#8b98a5}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1.45fr .75fr;gap:10px;padding:10px;
       height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/gripper · <span id="nm">微型电动夹爪</span></h1>
  <span class="tag">本体 <span class="val" id="vW"></span>×<span class="val" id="vD"></span>×<span class="val" id="vH"></span> mm · 总高 <span class="val" id="vTH"></span> mm · 行程 <span class="val" id="vST"></span> mm · <span class="val" id="vM"></span> kg</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p"><h2>主视图 (FRONT) · 宽 36 × 总高 110</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p"><h2>左视图 (SIDE) · 深 40 × 总高 110</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p"><h2>俯视图 (TOP) · 36 × 40 · 开口 20</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={W:+Q.get('W')||36, D:+Q.get('D')||40, H:+Q.get('H')||80,
         fW:+Q.get('fW')||8, fD:+Q.get('fD')||12, fL:+Q.get('fL')||30,
         ST:+Q.get('ST')||20, M:+Q.get('M')||0.5};
const TH=S.H+S.fL;                       // 总高
vW.textContent=S.W; vD.textContent=S.D; vH.textContent=S.H;
document.getElementById('vTH').textContent=TH;
document.getElementById('vST').textContent=S.ST;
document.getElementById('vM').textContent=S.M;
document.title='space/gripper · 电动夹爪 '+S.W+'×'+S.D+'×'+S.H+' · 总高 '+TH;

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
function dimH(g,x1,x2,y,t){g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x1,y,x2,y);g.font='12px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText(t,(x1+x2)/2,y-5);}
function dimV(g,y1,y2,x,t,side){g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x,y1,x,y2);g.save();g.translate(x+(side<0?-7:7),(y1+y2)/2);
  g.rotate(side<0?-Math.PI/2:Math.PI/2);
  g.font='12px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText(t,0,0);g.restore();}
function rrect(g,x,y,w,h,r,fill,stroke,lw){
  g.beginPath(); r=Math.min(r,w/2,h/2);
  g.moveTo(x+r,y);g.arcTo(x+w,y,x+w,y+h,r);g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r);g.arcTo(x,y,x+w,y,r);g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.4;g.stroke();}
}
/* 主视图: 宽(X) × 高(Z) */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padT=40,padB=54,padL=76,padR=90;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/TH);
  const bw=S.W*s, bh=S.H*s, fl=S.fL*s, fw=S.fW*s, gap=S.ST*s;
  const cx=padL+(w-padL-padR)/2, baseY=padT+(h-padT-padB-bh-fl)/2+bh+fl;   // 夹指下端
  const bx=cx-bw/2, by=baseY-fl-bh;                                        // 本体左上
  // 夹指(两片): 外缘对齐本体宽
  const fy=baseY-fl;
  rrect(g, bx, fy, fw, fl, 2, '#43505f', '#22303c', 1.3);
  rrect(g, bx+bw-fw, fy, fw, fl, 2, '#43505f', '#22303c', 1.3);
  // 本体
  rrect(g, bx, by, bw, bh, 4, C('--body'), '#111820', 1.8);
  // 散热槽/丝印
  g.strokeStyle='rgba(255,255,255,.10)'; g.lineWidth=1;
  for(let i=1;i<=4;i++){const yy=by+bh*0.16*i; g.beginPath();g.moveTo(bx+4,yy);g.lineTo(bx+bw-4,yy);g.stroke();}
  // 安装法兰(顶面) + LED
  g.fillStyle='#3a4756'; g.fillRect(bx-3, by-6, bw+6, 6);
  g.fillStyle='#22c55e'; g.beginPath(); g.arc(bx+bw-8, by+10, 2.6, 0, 7); g.fill();
  // 开口标注
  g.strokeStyle=C('--cy'); g.fillStyle=C('--cy'); g.lineWidth=1;
  const midX=cx, igL=bx+fw, igR=bx+bw-fw;
  arrow(g, midX-gap/2, fy+fl*0.55, midX+gap/2, fy+fl*0.55, 4);
  g.font='10px ui-monospace,monospace'; g.textAlign='center'; g.textBaseline='bottom';
  g.fillText('开口 '+S.ST, midX, fy+fl*0.5);
  // 尺寸
  dimH(g,bx,bx+bw,by-22,'宽 '+S.W);
  dimV(g,by,by+bh,bx-26,'本体高 '+S.H,-1);
  dimV(g,by,baseY,bx+bw+34,'总高 '+TH,1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('夹指 '+S.fW+'×'+S.fL+' mm (可换) · 本体 '+S.W+'×'+S.D+'×'+S.H+' mm · 法兰 4×M3', 14, h-12);
}
/* 左视图: 深(Y) × 高(Z) */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padT=40,padB=54,padL=76,padR=90;
  const s=Math.min((w-padL-padR)/S.D,(h-padT-padB)/TH);
  const bw=S.D*s, bh=S.H*s, fl=S.fL*s, fd=S.fD*s;
  const cx=padL+(w-padL-padR)/2;
  const baseY=padT+(h-padT-padB-bh-fl)/2+bh+fl;
  const bx=cx-bw/2, by=baseY-fl-bh, fy=baseY-fl;
  // 夹指(侧看: 一片厚度方向 = 深 12)
  rrect(g, bx+(bw-fd)/2, fy, fd, fl, 2, '#43505f', '#22303c', 1.3);
  rrect(g, bx, by, bw, bh, 4, C('--body'), '#111820', 1.8);
  g.strokeStyle='rgba(255,255,255,.10)'; g.lineWidth=1;
  for(let i=1;i<=4;i++){const yy=by+bh*0.16*i; g.beginPath();g.moveTo(bx+4,yy);g.lineTo(bx+bw-4,yy);g.stroke();}
  g.fillStyle='#3a4756'; g.fillRect(bx-3, by-6, bw+6, 6);
  // 线缆出口
  g.fillStyle='#1b2530'; g.fillRect(bx+bw-6, by+bh*0.42, 7, bh*0.28);
  dimH(g,bx,bx+bw,by-22,'深 '+S.D);
  dimV(g,by,by+bh,bx-26,'本体高 '+S.H,-1);
  dimV(g,by,baseY,bx+bw+34,'总高 '+TH,1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('夹指厚(沿深) '+S.fD+' mm · 线缆侧出 · 行程 '+S.ST+' mm', 14, h-12);
}
/* 俯视图: 宽(X) × 深(Y), 夹指在下(前) */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padT=42,padB=54,padL=84,padR=96;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/S.D);
  const bw=S.W*s, bd=S.D*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  // 本体俯视(方截面)
  rrect(g,x,y,bw,bd,4,C('--body'),'#111820',1.8);
  // 两片夹指(在深方向的前沿, 左右各一片)
  const fw=S.fW*s, fd=S.fD*s, gap=S.ST*s;
  const fy=y+bd-fd*0.75;
  rrect(g, x+(bw-gap)/2-fw, fy, fw, fd, 2, '#43505f', '#22303c', 1.2);
  rrect(g, x+(bw+gap)/2,    fy, fw, fd, 2, '#43505f', '#22303c', 1.2);
  // 开口
  g.strokeStyle=C('--cy'); g.fillStyle=C('--cy'); g.lineWidth=1;
  arrow(g,(x+bw)/2-gap/2, fy+fd*0.5, (x+bw)/2+gap/2, fy+fd*0.5, 4);
  g.font='10px ui-monospace,monospace'; g.textAlign='center'; g.textBaseline='bottom';
  g.fillText('开口 '+S.ST, (x+bw)/2, fy+fd*0.5-2);
  // 中心线
  g.strokeStyle='rgba(70,85,100,.4)';g.setLineDash([8,5,2,5]);g.lineWidth=1;
  g.beginPath();g.moveTo(x+bw/2,y-10);g.lineTo(x+bw/2,y+bd+10);g.stroke();
  g.beginPath();g.moveTo(x-10,y+bd/2);g.lineTo(x+bw+10,y+bd/2);g.stroke();g.setLineDash([]);
  dimH(g,x,x+bw,y-20,'宽 '+S.W);
  dimV(g,y,y+bd,x+bw+30,'深 '+S.D,1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('方截面 '+S.W+'×'+S.D+' mm · 法兰 4×M3 · 本体高 '+S.H+' mm · 重量 ≈'+S.M+' kg', 14, h-12);
}
/* 轴测 */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const W=S.W,D=S.D,H=S.H,FL=S.fL,FW=S.fW,FDep=S.fD,ST=S.ST;
  const box=[[0,0,0],[W,0,0],[W,D,0],[0,D,0],[0,0,H],[W,0,H],[W,D,H],[0,D,H]];
  const pts=box.map(p=>P(...p)).concat([P(-ST/2-FW,D,-FL),P(ST/2+FW,D,-FL)]);
  const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);
  const s=Math.min((w-110)/(Math.max(...xs)-Math.min(...xs)),(h-110)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}};
  // 本体三面
  face([[W,0,0],[W,D,0],[W,D,H],[W,0,H]],'#20272f','#0f151b',1.4);      // 右
  face([[0,D,0],[W,D,0],[W,D,H],[0,D,H]],'#2b3441','#0f151b',1.4);      // 前
  face([[0,0,H],[W,0,H],[W,D,H],[0,D,H]],'#3a4756','#0f151b',1.6);      // 顶
  // 法兰
  face([[-3,-3,H],[W+3,-3,H],[W+3,D+3,H],[-3,D+3,H]],'#3a4756','#0f151b',1.4);
  // 两片夹指(自前下方伸出)
  [[W/2-ST/2-FW,W/2-ST/2],[W/2+ST/2,W/2+ST/2+FW]].forEach(([x0,x1])=>{
    const y0=D-FDep, y1=D;
    face([[x0,y0,0],[x1,y0,0],[x1,y1,0],[x0,y1,0]],'#43505f','#22303c',1.1);
    face([[x0,y1,0],[x1,y1,0],[x1,y1,-FL],[x0,y1,-FL]],'#4b5a6a','#22303c',1.1);
    face([[x1,y0,0],[x1,y1,0],[x1,y1,-FL],[x1,y0,-FL]],'#39424f','#22303c',1.1);
    face([[x0,y0,-FL],[x1,y0,-FL],[x1,y1,-FL],[x0,y1,-FL]],'#54637a','#22303c',1.1);
  });
  // 坐标轴
  const O=M([0,0,0]), AX=M([W*0.55,0,0]), AY=M([0,D*0.9,0]), AZ=M([0,0,H*0.55]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6); arrow(g,O[0],O[1],AY[0],AY[1],6); arrow(g,O[0],O[1],AZ[0],AZ[1],6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',AX[0]+6,AX[1]);
  g.fillText('Y',AY[0]+6,AY[1]); g.textAlign='center'; g.fillText('Z',AZ[0],AZ[1]-12);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='top';
  g.fillText('本体 '+W+'×'+D+'×'+H+' · 总高 '+(H+FL)+' · 开口 '+ST+' · 夹指 '+FW+'×'+FDep+'×'+FL+' mm',12,h-20);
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
  const ids=['cFr','cIso','cSd','cTop'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/gripper · 微型电动夹爪 '+S.W+'×'+S.D+'×'+S.H+' · 总高 '+(S.H+S.fL)+' · 开口 '+S.ST+' mm', pad, 30);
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
  const d=w.document; d.title='space/gripper 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cIso',drawIso); bind('cSd',drawSide); bind('cTop',drawTop);
</script></body></html>"""

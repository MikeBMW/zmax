#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/table 页面 — 实验桌(工作台) 三视图 + 轴测 (端口 8888)

几何真源: 8797/tray 场景的 /api/place_cells → cell.structure.table
    "实验桌(工作台)"  pos_mm [650, 250, -15], size_mm [600, 1600, 30]
    ⇒ 台面 600(深) × 1600(长) × 30(厚), 台面顶面 z=0, 地面 z=-750 ⇒ 台高 750 mm

画法取值:
    台面  长 X = 1600 mm · 深 Y = 600 mm · 厚 Z = 30 mm
    台高  750 mm (地面 → 台面顶)
    桌腿  50 × 50 × 720 mm ×4, 内缩 60 mm
    横撑  40 × 40 方管, 两侧长向各 1 根 (离地 120)
"""

SPEC = {"name": "实验桌(工作台)", "L": 1600.0, "Dd": 600.0, "T": 30.0,
        "H": 750.0, "leg": 50.0, "inset": 60.0, "brace": 40.0,
        "src": "place_cells: cell.structure.table [600,1600,30] @z-15, 地面 -750"}

TABLE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/table · 实验桌 1600×600×750</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;--top:#d8ccb4;--lg:#8a7a5c}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/table · <span id="nm">实验桌(工作台)</span></h1>
  <span class="tag">台面 <span class="val" id="vL"></span>×<span class="val" id="vD"></span>×<span class="val" id="vT"></span> mm · 台高 <span class="val" id="vH"></span> mm</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · 长 1600 × 台高 750</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pTop"><h2>俯视图 (TOP) · 1600 × 600 · 台面 30 厚</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE) · 深 600 × 台高 750</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIso"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={L:+Q.get('L')||1600, Dd:+Q.get('D')||600, T:+Q.get('T')||30,
         H:+Q.get('H')||750, leg:+Q.get('leg')||50, inset:+Q.get('inset')||60,
         brace:+Q.get('brace')||40};
const LH=S.H-S.T;                       // 腿高
vL.textContent=S.L; vD.textContent=S.Dd; vT.textContent=S.T; vH.textContent=S.H;
document.title='space/table · 实验桌 '+S.L+'×'+S.Dd+'×'+S.H;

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
function box(g,x,y,w,h,fill,stroke,lw){g.fillStyle=fill;g.fillRect(x,y,w,h);
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.strokeRect(x,y,w,h);}}
/* 主视图: 长(X) × 高(Z) */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=64,padR=76,padT=44,padB=64;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/S.H);
  const bw=S.L*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bw)/2, topY=padT+(h-padT-padB-bh)/2;   // 台面顶
  const tbH=S.T*s, legW=S.leg*s, lgH=LH*s;
  const zTop=topY, zUnder=topY+tbH;                                // 台面下表面
  // 腿(两根可见, 内缩 inset)
  const ix=S.inset*s;
  box(g, x+ix, zUnder, legW, lgH, C('--lg'), '#6b5d45', 1);
  box(g, x+bw-ix-legW, zUnder, legW, lgH, C('--lg'), '#6b5d45', 1);
  // 横撑(离地 120)
  const by=zUnder+lgH-120*s;
  box(g, x+ix, by, bw-2*ix, S.brace*s, C('--lg'), '#6b5d45', 1);
  // 台面
  box(g, x, zTop, bw, tbH, C('--top'), '#8a7a5c', 1.6);
  // 地面线
  g.strokeStyle='#b9c2cc'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-20, topY+bh); g.lineTo(x+bw+20, topY+bh); g.stroke();
  dimH(g,x,x+bw,topY+bh+24,'长 '+S.L+' mm');
  dimV(g,topY,topY+bh,x+bw+30,'台高 '+S.H+' mm',1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('台面 '+S.L+'×'+S.Dd+'×'+S.T+' · 腿 '+S.leg+'×'+S.leg+'×'+LH+' ×4 (内缩 '+S.inset+') · 横撑 '+S.brace+'×'+S.brace, 12, h-8);
}
/* 俯视图: 长(X) × 深(Y) */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=56,padR=64,padT=34,padB=44;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/S.Dd);
  const bw=S.L*s, bd=S.Dd*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  box(g,x,y,bw,bd,C('--top'),'#8a7a5c',1.6);
  // 腿位(虚线)
  const ix=S.inset*s, legW=S.leg*s;
  g.setLineDash([6,4]); g.strokeStyle='#6b5d45'; g.lineWidth=1.2;
  [[x+ix,y+ix],[x+bw-ix-legW,y+ix],[x+ix,y+bd-ix-legW],[x+bw-ix-legW,y+bd-ix-legW]]
    .forEach(([lx,ly])=>{ g.strokeRect(lx,ly,legW,legW); });
  g.setLineDash([]);
  // 中心线
  g.strokeStyle='rgba(70,85,100,.4)';g.setLineDash([8,5,2,5]);g.lineWidth=1;
  g.beginPath();g.moveTo(x+bw/2,y-8);g.lineTo(x+bw/2,y+bd+8);g.stroke();
  g.beginPath();g.moveTo(x-8,y+bd/2);g.lineTo(x+bw+8,y+bd/2);g.stroke();g.setLineDash([]);
  dimH(g,x,x+bw,y+bd+26,'长 '+S.L+' mm');
  dimV(g,y,y+bd,x+bw+28,'深 '+S.Dd+' mm',1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('俯视 · 腿位虚线 '+S.leg+'×'+S.leg+' ×4', 12, h-10);
}
/* 左视图: 深(Y) × 高(Z) */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=72,padR=84,padT=34,padB=44;
  const s=Math.min((w-padL-padR)/S.Dd,(h-padT-padB)/S.H);
  const bd=S.Dd*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bd)/2, topY=padT+(h-padT-padB-bh)/2;
  const tbH=S.T*s, legW=S.leg*s, lgH=LH*s, ix=S.inset*s;
  box(g, x+ix, topY+tbH, legW, lgH, C('--lg'), '#6b5d45', 1);
  box(g, x+bd-ix-legW, topY+tbH, legW, lgH, C('--lg'), '#6b5d45', 1);
  box(g, x+ix, topY+tbH+lgH-120*s, bd-2*ix, S.brace*s, C('--lg'), '#6b5d45', 1);
  box(g, x, topY, bd, tbH, C('--top'), '#8a7a5c', 1.6);
  g.strokeStyle='#b9c2cc'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-18, topY+bh); g.lineTo(x+bd+18, topY+bh); g.stroke();
  dimH(g,x,x+bd,topY+bh+26,'深 '+S.Dd+' mm');
  dimV(g,topY,topY+bh,x+bd+26,'台高 '+S.H+' mm',1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('左视 · 台面 '+S.T+' 厚 · 腿 '+LH+' 高', 12, h-10);
}
/* 轴测 */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const L=S.L, Dd=S.Dd, Ht=S.H, T=S.T, lg=S.leg, ins=S.inset, br=S.brace;
  const legs=[[ins,ins],[L-ins-lg,ins],[ins,Dd-ins-lg],[L-ins-lg,Dd-ins-lg]];
  const xs=[],ys=[];
  const push=(p)=>{const q=P(...p);xs.push(q[0]);ys.push(q[1]);};
  [[0,0,Ht-T],[L,0,Ht-T],[L,Dd,Ht-T],[0,Dd,Ht-T],[0,0,Ht],[L,0,Ht],[L,Dd,Ht],[0,Dd,Ht]].forEach(push);
  legs.forEach(([lx,ly])=>{push([lx,ly,0]);push([lx+lg,ly,0]);push([lx,ly,Ht-T]);});
  const s=Math.min((w-100)/(Math.max(...xs)-Math.min(...xs)),(h-100)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(pts,fill,stroke,lw)=>{g.beginPath();
    pts.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}};
  const cuboid=(x0,y0,z0,dx,dy,dz,f1,f2,f3)=>{
    face([[x0,y0+dy,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f2,'#6b5d45',1);
    face([[x0+dx,y0,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0+dx,y0,z0+dz]],f3,'#6b5d45',1);
    face([[x0,y0,z0+dz],[x0+dx,y0,z0+dz],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f1,'#6b5d45',1);
  };
  // 先腿(远→近), 再横撑, 最后台面
  legs.slice().sort((a,b)=>(b[0]+b[1])-(a[0]+a[1])).forEach(([lx,ly])=>{
    cuboid(lx,ly,0,lg,lg,Ht-T,'#b8a986','#9c8d6b','#7d7156');
  });
  cuboid(ins,ins,Ht-T-120, L-2*ins, br, br, '#b8a986','#9c8d6b','#8a7a5c');
  cuboid(ins,Dd-ins-br,Ht-T-120, L-2*ins, br, br, '#b8a986','#9c8d6b','#8a7a5c');
  cuboid(0,0,Ht-T,L,Dd,T,'#e4d9c2','#c9bb9c','#b1a184');
  // 尺寸
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  const a=M([0,0,0]), b=M([L,0,0]); arrow(g,a[0],a[1],b[0],b[1]);
  dimV(g,M([0,0,0])[1],M([0,0,Ht])[1],M([0,0,0])[0]-34,'高 '+Ht,-1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='top';
  g.fillText('实验桌 '+L+'×'+Dd+'×'+Ht+' · 台面 '+T+' 厚 · 腿 '+lg+'×'+lg+'×'+(Ht-T)+' ×4',12,h-20);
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
  g.fillText('space/table · 实验桌 '+S.L+'×'+S.Dd+' · 台高 '+S.H+' mm · 台面 '+S.T+' 厚', pad, 30);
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
  const d=w.document; d.title='space/table 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cTop',drawTop); bind('cSd',drawSide); bind('cIso',drawIso);
</script></body></html>"""

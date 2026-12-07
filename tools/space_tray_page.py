#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/tray 页面 — 左盘 545(长,X 横向) × 380(宽,Y 向上) × 10(厚), 30 光模块

几何来源 (8797/tray 页面 MOD30 常量, 已核对原文):
    MOD30 = {L:0.1497, W:0.02258, H:0.010, nRowY:3, nColX:10, gap:0.015}
    · 单块 149.7(长) × 22.58(宽) × 10(厚) mm, 长轴沿盘的长边
    · 10 个一排(沿盘宽 380) × 3 排(沿盘长 545) = 30, 间隙 15 mm
    · 整块 479.1(沿长) × 360.8(沿宽) mm, 盘内居中

坐标 (老倪 2026-12-06): 原点在盘左下角, +X 从左向右(长边 545), +Y 向上(宽 380)
"""

SPEC = {"name": "左盘", "Lx": 545.0, "Ly": 380.0, "T": 10.0,
        "nX": 3, "nY": 10, "mX": 149.7, "mY": 22.58, "gap": 15.0}

TRAY_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/tray · 左盘 545×380 · 30 光模块(3排×10)</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--bl:#2563eb;--ax:#0f172a}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1.55fr .65fr;gap:10px;padding:10px;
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
  <h1>space/tray · <span id="nm">左盘</span></h1>
  <span class="tag">长 <span class="val" id="vLx"></span> (X, 横向) × 宽 <span class="val" id="vLy"></span> (Y, 向上) × 厚 <span class="val" id="vT"></span> mm</span>
  <span class="tag" id="vG"></span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p"><h2>俯视图 (TOP) · 长边横向 545 · 原点左下角</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p"><h2>主视图 (FRONT, 沿 -Y 看 · 545 长)</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>左视图 (SIDE, 沿 +X 看 · 380 宽)</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={Lx:+Q.get('Lx')||545, Ly:+Q.get('Ly')||380, T:+Q.get('T')||10,
         nX:+Q.get('nX')||3, nY:+Q.get('nY')||10,
         mX:+Q.get('mX')||Q.get('mL')||149.7, mY:+Q.get('mY')||Q.get('mW')||22.58,
         gap:+Q.get('gap')||15};
const N=S.nX*S.nY;
const BX=S.nX*S.mX+(S.nX-1)*S.gap;      // 整块沿 X(长)
const BY=S.nY*S.mY+(S.nY-1)*S.gap;      // 整块沿 Y(宽)
vLx.textContent=S.Lx; vLy.textContent=S.Ly; vT.textContent=S.T;
vG.textContent='光模块 '+N+' 个 ('+S.nX+'排×'+S.nY+'只) · 单块 '+S.mX+'×'+S.mY+'×10 mm · 间隙 '+S.gap+' mm';
document.title='space/tray · 左盘 '+S.Lx+'×'+S.Ly+' · '+N+' 光模块';

const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2);
  const r=cv.getBoundingClientRect();
  cv.width=Math.max(2,r.width*dpr|0); cv.height=Math.max(2,r.height*dpr|0);
  const g=cv.getContext('2d'); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,r.width,r.height);
  return {g,w:r.width,h:r.height};
}
function arrow(g,x1,y1,x2,y2,headSize){
  g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
  const a=Math.atan2(y2-y1,x2-x1),s=headSize||5;
  [[x1,y1,a],[x2,y2,a+Math.PI]].forEach(([x,y,ang])=>{
    g.beginPath();g.moveTo(x,y);
    g.lineTo(x+s*Math.cos(ang-.4),y+s*Math.sin(ang-.4));
    g.lineTo(x+s*Math.cos(ang+.4),y+s*Math.sin(ang+.4));
    g.closePath();g.fill();});
}
function dimH(g,x1,x2,y,t){g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x1,y,x2,y);g.font='12px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText(t,(x1+x2)/2,y-5);}
function dimV(g,y1,y2,x,t){g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x,y1,x,y2);g.save();g.translate(x-7,(y1+y2)/2);g.rotate(-Math.PI/2);
  g.font='12px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText(t,0,0);g.restore();}
function plate(g,x,y,w,h,r=5){
  g.beginPath();g.moveTo(x+r,y);g.arcTo(x+w,y,x+w,y+h,r);g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r);g.arcTo(x,y,x+w,y,r);g.closePath();
  g.fillStyle='#12161a';g.fill();g.strokeStyle='#3a444f';g.lineWidth=1.8;g.stroke();
}
/* 光模块中心 (mm, 盘中心为原点; X=长545 横向, Y=宽380 向上) */
function mods(){
  const out=[];
  for(let r=0;r<S.nX;r++) for(let c=0;c<S.nY;c++)       // r=排(沿X) c=只(沿Y)
    out.push({n:r*S.nY+c+1,
              x:-BX/2+S.mX/2+r*(S.mX+S.gap),
              y:-BY/2+S.mY/2+c*(S.mY+S.gap)});
  return out;
}
function drawModRect(g,cx,cy,mw,mh,num){
  const x=cx-mw/2,y=cy-mh/2;
  g.beginPath(); g.rect(x,y,mw,mh);
  g.fillStyle='rgba(200,178,106,.55)'; g.fill();
  g.strokeStyle='#a8873a'; g.lineWidth=1.1; g.stroke();
  // 金属头 / 塑料尾 分界(沿长轴前 60%)
  g.beginPath(); g.moveTo(x+mw*0.6,y); g.lineTo(x+mw*0.6,y+mh);
  g.strokeStyle='rgba(120,95,30,.55)'; g.lineWidth=0.9; g.stroke();
  if(mw>18 && mh>7){
    g.fillStyle='#1b1206'; g.font='bold 10px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='middle';
    g.fillText(num, cx, cy);
  }
}
/* ---------- 俯视图: 长边横向, 原点左下角, +X 右 / +Y 上 ---------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=86,padR=64,padT=44,padB=108;
  const s=Math.min((w-padL-padR)/S.Lx,(h-padT-padB)/S.Ly);
  const pw=S.Lx*s, ph=S.Ly*s;
  const x=padL+(w-padL-padR-pw)/2, y=padT+(h-padT-padB-ph)/2;
  // 盘坐标系: 原点在盘左下角(x, y+ph)
  const seq_x=x, seq_y=y+ph;                       // origin on screen
  const X=mm=>x+mm*s, Y=mm=>y+ph-mm*s;             // mm→screen, +Y 向上
  g.strokeStyle='rgba(255,255,255,.07)';g.lineWidth=1;
  for(let mm=0;mm<=S.Lx;mm+=50){g.beginPath();g.moveTo(X(mm),y);g.lineTo(X(mm),y+ph);g.stroke();}
  for(let mm=0;mm<=S.Ly;mm+=50){g.beginPath();g.moveTo(x,Y(mm));g.lineTo(x+pw,Y(mm));g.stroke();}
  plate(g,x,y,pw,ph);
  mods().forEach(m=>drawModRect(g,X(m.x+S.Lx/2),Y(m.y+S.Ly/2),S.mX*s,S.mY*s,m.n));
  // 中心线
  g.strokeStyle='rgba(235,242,248,.40)';g.setLineDash([9,5,2,5]);g.lineWidth=1;
  g.beginPath();g.moveTo(x+pw/2,y);g.lineTo(x+pw/2,y+ph);g.stroke();
  g.beginPath();g.moveTo(x,y+ph/2);g.lineTo(x+pw,y+ph/2);g.stroke();g.setLineDash([]);
  // 尺寸
  dimH(g,x,x+pw,y+ph+58,'长 '+S.Lx+' mm  (X)');
  dimV(g,y,y+ph,x+pw+34,'宽 '+S.Ly+' mm  (Y)');
  /* ---- 坐标系: 原点=盘左下角, X→右, Y→上 (轴画在盘外, 不压模块) ---- */
  {
    const ox2=x-30, oy2=y+ph+24;                       // 轴起点(盘左下角外侧)
    const Lx2=Math.min(130, pw*0.42), Ly2=Math.min(110, ph*0.5);
    g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
    g.beginPath(); g.arc(x,y+ph,4.2,0,7); g.fill();     // 原点 O
    arrow(g, ox2, oy2, ox2+Lx2, oy2, 7);               // X → 右
    arrow(g, ox2, oy2, ox2, oy2-Ly2, 7);               // Y ↑ 上
    g.font='bold 13px ui-monospace,monospace'; g.textBaseline='middle';
    g.textAlign='left';   g.fillText('X', ox2+Lx2+7, oy2);
    g.textAlign='center'; g.fillText('Y', ox2, oy2-Ly2-13);
    g.font='11px ui-monospace,monospace'; g.textAlign='right'; g.textBaseline='top';
    g.fillText('O(0,0)', x-8, y+ph+6);
  }
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText(N+' 块 · 整块 '+BX.toFixed(1)+'(X) × '+BY.toFixed(1)+'(Y) mm · 间隙 '+S.gap+' mm', x, y+ph+92);
}
/* ---------- 轴测 ---------- */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const Lx=S.Lx,Ly=S.Ly,T=S.T;
  const box=[[0,0,0],[Lx,0,0],[Lx,Ly,0],[0,Ly,0],[0,0,T],[Lx,0,T],[Lx,Ly,T],[0,Ly,T]];
  const pts=box.map(p=>P(...p));
  const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);
  const s=Math.min((w-100)/(Math.max(...xs)-Math.min(...xs)),(h-100)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s+8;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(pts,fill,stroke,lw)=>{g.beginPath();
    pts.forEach((p,i)=>{const q=M(p); i?g.lineTo(...q):g.moveTo(...q);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.3;g.stroke();}};
  face([[0,0,0],[Lx,0,0],[Lx,0,T],[0,0,T]],'#171c21','#4a5560',1);
  face([[Lx,0,0],[Lx,Ly,0],[Lx,Ly,T],[Lx,0,T]],'#0e1216','#4a5560',1);
  face([[0,0,T],[Lx,0,T],[Lx,Ly,T],[0,Ly,T]],'#12161a','#55636f',1.8);
  const MH=10;
  mods().sort((a,b)=>b.y-a.y).forEach(m=>{                  // 远→近
    const x0=Lx/2+m.x-S.mX/2, y0=Ly/2+m.y-S.mY/2;
    const x1=x0+S.mX, y1=y0+S.mY, z0=T+MH;
    face([[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0]],'rgba(200,178,106,.55)','#a8873a',0.8);
    face([[x1,y1,T],[x1,y1,z0],[x0,y1,z0],[x0,y1,T]],'rgba(168,135,58,.45)','#a8873a',0.7);
    face([[x1,y0,T],[x1,y0,z0],[x1,y1,z0],[x1,y1,T]],'rgba(150,120,50,.45)','#a8873a',0.7);
    const q=M([x0+S.mX/2,y0+S.mY/2,z0]);
    if(S.mX*s>26){g.fillStyle='#20180a';g.font='8px ui-monospace,monospace';
      g.textAlign='center';g.textBaseline='middle';g.fillText(m.n,q[0],q[1]);}
  });
  // 坐标系(与俯视图同口径)
  const O=M([0,0,T]), AX=M([Lx*0.22,0,T]), AY=M([0,Ly*0.30,T]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6);
  arrow(g,O[0],O[1],AY[0],AY[1],6);
  g.font='bold 12px ui-monospace,monospace';g.textBaseline='middle';g.textAlign='left';
  g.fillText('X',AX[0]+6,AX[1]); g.fillText('Y',AY[0]-14,AY[1]);
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  const a=M([0,0,0]), b=M([Lx,0,0]); arrow(g,a[0],a[1],b[0],b[1]);
  g.font='12px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText('长 '+Lx,(a[0]+b[0])/2,(a[1]+b[1])/2+16);
  const d=M([Lx,Ly,0]), e=M([Lx,0,0]); arrow(g,d[0],d[1],e[0],e[1]);
  g.fillText('宽 '+Ly,(d[0]+e[0])/2+18,(d[1]+e[1])/2-2);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='top';
  g.fillText('等轴测 30° · 盘 '+Lx+'×'+Ly+'×'+T+' mm · 模块 '+N+' 块('+S.mX+'×'+S.mY+'×10)',12,h-20);
}
/* ---------- 主视 / 左视 ---------- */
function drawElev(id, span, label, tag){
  const {g,w,h}=setup(id);
  const pad=52, aw=w-pad*2-96, ah=h*0.5;
  const s=Math.min(aw/span, ah/10);
  const pw=span*s, ph=Math.max(8,S.T*s);
  const x=(w-pw)/2-24, y=h*0.5;
  plate(g,x,y,pw,ph,3);
  dimH(g,x,x+pw,y+ph+34,tag+' '+span+' mm');
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  g.beginPath();g.moveTo(x+pw+6,y);g.lineTo(x+pw+16,y);g.moveTo(x+pw+6,y+ph);g.lineTo(x+pw+16,y+ph);g.stroke();
  g.font='12px ui-monospace,monospace';g.textAlign='right';g.textBaseline='middle';
  g.fillText('厚 '+S.T+' mm', w-12, y+ph/2);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='alphabetic';
  g.fillText(label+' · 盘厚 '+S.T+' mm · 模块顶面高 '+(S.T+10)+' mm', w/2, y+ph+62);
}
function publish(id){
  const cv=document.getElementById(id);
  const im=document.getElementById('i'+id.slice(1));
  if(!cv||!im) return;
  try{
    im.src=cv.toDataURL('image/png');
    im.style.display='block';
    cv.style.visibility='hidden';
  }catch(e){}
}
function bind(id,fn){const cv=document.getElementById(id);if(!cv)return;
  const run=()=>{const r=cv.getBoundingClientRect(); if(r.width>20&&r.height>20){ fn(); publish(id); }};
  if('ResizeObserver' in window) new ResizeObserver(run).observe(cv);
  requestAnimationFrame(run); setTimeout(run,120); setTimeout(run,500);}
/* 四联整图 */
function composite(){
  const ids=['cTop','cIso','cFr','cSd'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/tray · 左盘 '+S.Lx+'×'+S.Ly+' mm · 光模块 '+N+' 块 ('+S.nX+'×'+S.nY+')', pad, 30);
  const pos=[[pad,40+pad],[pad+cw+pad,40+pad],[pad,40+pad+ch+pad],[pad+cw+pad,40+pad+ch+pad]];
  ids.forEach((id,i)=>g.drawImage(document.getElementById(id),pos[i][0],pos[i][1],cw,ch));
  return cv;
}
function showAll(){
  const cv=composite();
  try{
    cv.toBlob(function(b){
      if(navigator.clipboard && window.ClipboardItem){
        navigator.clipboard.write([new ClipboardItem({'image/png':b})])
          .then(()=>{bCopy.textContent='✅ 已复制到剪贴板';setTimeout(()=>bCopy.textContent='📋 复制整图',1800);})
          .catch(()=>{openBig(cv);});
      } else openBig(cv);
    },'image/png');
  }catch(e){ openBig(cv); }
}
function openBig(cv){
  const w=window.open(''); if(!w) return;
  const d=w.document; d.title='space/tray 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cTop',drawTop); bind('cIso',drawIso);
bind('cFr',()=>drawElev('cFr',S.Lx,'正视 (沿 -Y 看)','长'));
bind('cSd',()=>drawElev('cSd',S.Ly,'左视 (沿 +X 看)','宽'));
</script></body></html>"""

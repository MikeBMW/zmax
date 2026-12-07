#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/eeprom 页面 — EEPROM 测试设备 100×100×50 + 前端 OSFP 标准插槽 (端口 8888)

原始需求 (2026-12-06): 「增加 eeprom 设备, 长10cm 宽10cm, 高5cm, 设备的前端有个 OSFP 光模块的标准插槽,
                  你来设计三视图」

设计取值:
    本体  长 X = 100 mm · 宽(深) Y = 100 mm · 高 Z = 50 mm
    OSFP 插槽(前端面 Y=0, 居中): 开口 23.0 × 13.6 mm, 笼体深 72 mm
    OSFP 模块外形: 22.58 × 13.0 × 107.5 mm, 插入 72 → 外露 35.5 mm
    两侧 M3 螺钉 ×2, 右侧状态 LED ×1, 顶部散热窗

坐标: 原点在**本体前端面左下角**, +X 右(100 长), +Y 后(100 深), +Z 上(50 高)
"""

SPEC = {"name": "EEPROM 测试设备", "Lx": 100.0, "Ly": 100.0, "Lz": 50.0,
        "sockW": 23.0, "sockH": 13.6, "sockDepth": 72.0,
        "modL": 107.5, "modW": 22.58, "modH": 13.0, "insert": 72.0}

EEPROM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/eeprom · EEPROM 设备 100×100×50 · OSFP 插槽</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;--body:#2b3441;--gold:#c8b26a}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1.05fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/eeprom · <span id="nm">EEPROM 测试设备</span></h1>
  <span class="tag">本体 <span class="val" id="vL"></span>×<span class="val" id="vW"></span>×<span class="val" id="vH"></span> mm · 前端 OSFP 插槽 <span class="val" id="vS"></span> mm</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · 100 × 50 · OSFP 插槽居中</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pIso"><h2>轴测图 (ISO 30°) · 模块插入状态</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p" id="pTop"><h2>俯视图 (TOP) · 100 × 100 · 笼体深 72</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE) · 深 100 × 高 50 · 插槽在左(前端)</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={Lx:+Q.get('Lx')||100, Ly:+Q.get('Ly')||100, Lz:+Q.get('Lz')||50,
         sW:+Q.get('sW')||23.0, sH:+Q.get('sH')||13.6, sD:+Q.get('sD')||72.0,
         mL:+Q.get('mL')||107.5, mW:+Q.get('mW')||22.58, mH:+Q.get('mH')||13.0};
const INS=Math.min(S.sD, S.mL);          // 插入量
const PRO=S.mL-INS;                       // 外露
vL.textContent=S.Lx; vW.textContent=S.Ly; vH.textContent=S.Lz;
document.getElementById('vS').textContent=S.sW+'×'+S.sH+' (笼深 '+S.sD+')';
document.title='space/eeprom · 设备 '+S.Lx+'×'+S.Ly+'×'+S.Lz+' · OSFP 插槽';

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
/* 主视图: 前端面 100×50, 插槽居中出现 */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=84,padR=96,padT=44,padB=52;
  const s=Math.min((w-padL-padR)/S.Lx,(h-padT-padB)/S.Lz);
  const bw=S.Lx*s, bh=S.Lz*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bh)/2;
  // 本体
  rrect(g,x,y,bw,bh,4,C('--body'),'#101820',1.8);
  // 插槽开口(居中)
  const sw=S.sW*s, sh=S.sH*s;
  const sx=x+bw/2-sw/2, sy=y+bh/2-sh/2;
  rrect(g,sx,sy,sw,sh,1.5,'#070b0f','#7f8b99',1.2);
  // 笼体内台阶
  g.strokeStyle='rgba(200,210,220,.35)'; g.lineWidth=0.9;
  g.strokeRect(sx+1.6, sy+1.6, sw-3.2, sh-3.2);
  // 插入的模块面板(金色)
  const mw=S.mW*s, mh=S.mH*s;
  g.fillStyle='rgba(200,178,106,.85)';
  g.fillRect(x+bw/2-mw/2, y+bh/2-mh/2, mw, mh);
  g.strokeStyle='#8d7233'; g.lineWidth=1; g.strokeRect(x+bw/2-mw/2, y+bh/2-mh/2, mw, mh);
  // 拉环(绿色)
  g.strokeStyle='#22c55e'; g.lineWidth=2;
  g.beginPath(); g.arc(x+bw/2, y+bh/2, Math.max(4,mh*0.55), Math.PI*0.15, Math.PI*0.85); g.stroke();
  // 两侧 M3 螺钉
  [-1,1].forEach(sgn=>{
    const cx=x+bw/2+sgn*(sw/2+16), cy=y+bh/2;
    g.beginPath(); g.arc(cx,cy,4.6,0,7); g.fillStyle='#3d4b5a'; g.fill();
    g.strokeStyle='#98a4b1'; g.lineWidth=1; g.stroke();
    g.beginPath(); g.moveTo(cx-3,cy); g.lineTo(cx+3,cy); g.stroke();
  });
  // LED
  g.beginPath(); g.arc(x+bw-12, y+10, 3.2, 0, 7); g.fillStyle='#22c55e'; g.fill();
  // 尺寸
  dimH(g,x,x+bw,y+bh+32,'长 '+S.Lx+' mm');
  dimV(g,y,y+bh,x+bw+34,'高 '+S.Lz+' mm',1);
  dimH(g,sx,sx+sw,y-16,'槽 '+S.sW);
  g.fillStyle=C('--cy'); g.font='11px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='top';
  g.fillStyle='rgba(235,242,248,.9)'; g.font='10px ui-monospace,monospace';
  g.fillText('OSFP '+S.sW+'×'+S.sH, x+bw/2, y+bh-12);
  g.fillStyle=C('--dim'); g.textAlign='left';
  g.fillText('前端面 · 插槽居中 · 两侧 M3 · 右上 LED', 14, h-12);
}
/* 俯视图: 100(X) × 100(Y深), 前端在下 */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=84,padR=96,padT=36,padB=52;
  const s=Math.min((w-padL-padR)/S.Lx,(h-padT-padB)/(S.Ly+(S.mL-INS)));
  const bw=S.Lx*s, bd=S.Ly*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  rrect(g,x,y,bw,bd,4,C('--body'),'#101820',1.8);
  // 笼体(虚线, 从前面向后 72)
  const sw=S.sW*s, sd=S.sD*s, sy=y+bd;
  g.setLineDash([7,5]); g.strokeStyle='rgba(11,127,139,.95)'; g.lineWidth=1.3;
  g.strokeRect(x+bw/2-sw/2, sy-sd, sw, sd);
  g.setLineDash([]);
  // 插入模块(从笼体向前伸出 PRO)
  const mw=S.mW*s, pro=S.mL-INS;
  const mx=x+bw/2-mw/2, myTop=sy-INS*s, mH=(INS+pro)*s;      // 插入段在内, 外露段伸出前端
  g.fillStyle='rgba(200,178,106,.75)'; g.fillRect(mx,myTop,mw,mH);
  g.strokeStyle='#8d7233'; g.lineWidth=1.1; g.strokeRect(mx,myTop,mw,mH);
  // 尺寸
  dimH(g,x,x+bw,y-18,'长 '+S.Lx+' mm');
  dimV(g,y,y+bd,x-40,'深 '+S.Ly+' mm',-1);
  dimV(g,sy-sd,sy,x+bw+28,'笼深 '+S.sD,1);
  dimV(g,sy,sy+pro*s,mx-16,'外露 '+pro.toFixed(0),-1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('前端在下 · 笼深 '+S.sD+' mm · 插入 '+INS+' · 外露 '+pro.toFixed(1)+' mm', 14, h-12);
}
/* 左视图: 深(Y, 横向) × 高(Z) */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=96,padR=110,padT=26,padB=30;
  const s=Math.min((w-padL-padR)/(S.Ly+PRO),(h-padT-padB)/S.Lz);
  const bd=S.Ly*s, bh=S.Lz*s;
  const x0=padL+(w-padL-padR-(bd+PRO*s))/2;          // 模块外露段起点
  const x=x0+PRO*s, y=padT+(h-padT-padB-bh)/2;
  // 模块(外露段)
  const mh=S.mH*s, cy=y+bh/2;
  g.fillStyle='rgba(200,178,106,.8)';
  g.fillRect(x0, cy-mh/2, (PRO+INS)*s, mh);                    // 外露 + 插入段
  g.strokeStyle='#8d7233'; g.lineWidth=1; g.strokeRect(x0, cy-mh/2, (PRO+INS)*s, mh);
  // 本体
  rrect(g,x,y,bd,bh,4,C('--body'),'#101820',1.8);
  // 笼体(本体内部虚线)
  g.setLineDash([7,5]); g.strokeStyle='rgba(11,127,139,.95)'; g.lineWidth=1.2;
  g.strokeRect(x, cy-S.sH*s/2, S.sD*s, S.sH*s);
  g.setLineDash([]);
  // 顶部散热窗
  g.strokeStyle='rgba(255,255,255,.14)'; g.lineWidth=1;
  for(let i=1;i<=5;i++){const xx=x+bd*0.2+i*bd*0.11;
    g.beginPath(); g.moveTo(xx,y+6); g.lineTo(xx,y+bh*0.28); g.stroke();}
  dimH(g,x0,x+bd,y+bh+24,'深 '+S.Ly+' mm');
  dimV(g,y,y+bh,x+bd+30,'高 '+S.Lz+' mm',1);

  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('前端在左 · 插入 '+INS+' · 外露 '+PRO.toFixed(1)+' · OSFP '+S.mL+'×'+S.mW+'×'+S.mH+' mm', 14, h-8);
}
/* 轴测 */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const Lx=S.Lx,Ly=S.Ly,Lz=S.Lz;
  const pts=[];
  [[0,0,0],[Lx,0,0],[Lx,Ly,0],[0,Ly,0],[0,0,Lz],[Lx,0,Lz],[Lx,Ly,Lz],[0,Ly,Lz]].forEach(p=>pts.push(P(...p)));
  pts.push(P(Lx/2,0,-PRO));                     // 模块外露端
  const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);
  const s=Math.min((w-110)/(Math.max(...xs)-Math.min(...xs)),(h-110)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();} if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}};
  const mw=S.mW, mh=S.mH, cx=Lx/2, zc=Lz/2;
  // 本体
  face([[Lx,0,0],[Lx,Ly,0],[Lx,Ly,Lz],[Lx,0,Lz]],'#20272f','#0f151b',1.3);
  face([[0,0,0],[Lx,0,0],[Lx,0,Lz],[0,0,Lz]],'#2b3441','#0f151b',1.4);
  face([[0,0,Lz],[Lx,0,Lz],[Lx,Ly,Lz],[0,Ly,Lz]],'#3a4756','#0f151b',1.6);
  // 前面上的插槽口
  const sw=S.sW, shh=S.sH;
  face([[cx-sw/2,0,zc-shh/2],[cx+sw/2,0,zc-shh/2],[cx+sw/2,0,zc+shh/2],[cx-sw/2,0,zc+shh/2]],'#070b0f','#7f8b99',1.1);
  // 装配状态: 模块面板齐平(外露 35.5 见主/俯/左视)
  face([[cx-mw/2,-2,zc-mh/2],[cx+mw/2,-2,zc-mh/2],[cx+mw/2,-2,zc+mh/2],[cx-mw/2,-2,zc+mh/2]],'rgba(200,178,106,.95)','#8d7233',1.2);
  face([[cx-mw/2,-2,zc-mh/2],[cx+mw/2,-2,zc-mh/2],[cx+mw/2,0,zc-mh/2],[cx-mw/2,0,zc-mh/2]],'#b8a05e','#8d7233',1);
  // 坐标
  const O=M([0,0,0]), AX=M([Lx*0.45,0,0]), AY=M([0,Ly*0.45,0]), AZ=M([0,0,Lz*0.8]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6); arrow(g,O[0],O[1],AY[0],AY[1],6); arrow(g,O[0],O[1],AZ[0],AZ[1],6);
  g.font='bold 12px ui-monospace,monospace';g.textBaseline='middle';
  g.textAlign='left';g.fillText('X',AX[0]+6,AX[1]);
  g.fillText('Y',AY[0]+6,AY[1]); g.textAlign='center'; g.fillText('Z',AZ[0],AZ[1]-12);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='top';
  g.fillText('本体 '+Lx+'×'+Ly+'×'+Lz+' · OSFP 槽 '+S.sW+'×'+S.sH+' 笼深 '+S.sD+' · 模块外露 '+PRO.toFixed(1)+' mm',12,h-20);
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
  const ids=['cFr','cIso','cTop','cSd'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/eeprom · 设备 '+S.Lx+'×'+S.Ly+'×'+S.Lz+' mm · OSFP 插槽 '+S.sW+'×'+S.sH+' mm (笼深 '+S.sD+')', pad, 30);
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
  const d=w.document; d.title='space/eeprom 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cIso',drawIso); bind('cTop',drawTop); bind('cSd',drawSide);
</script></body></html>"""

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/switch 页面 — 800G 交换机(4U, 72×OSFP, 144×800G) 三视图 + 轴测 (端口 8888)

老倪 2026-12-06 给的规格表 (NVIDIA Q3400-RA 档):
    4U · 72 × OSFP (144 × 800G) · 438 (宽) × 850 (深) × 177.8 (高) mm

画法取值:
    外形    宽 438 × 深 850 × 高 177.8 mm (4U = 177.8)
    前面板  18 列 × 4 行 = 72 个 OSFP 笼口; 单口开口 23 × 13.6 mm, 列距 24.0 ((438-6)/18)
    其余    顶部 3 个状态灯 + 型号铭牌; 后面板 4 个 PSU + 6 个风扇盘; 两侧机架耳把
"""

SPEC = {"name": "800G 交换机 (4U · 72 OSFP)", "W": 438.0, "D": 850.0, "H": 177.8, "U": 4,
        "cols": 18, "rows": 4, "ports": 72, "portW": 23.0, "portH": 13.6,
        "pitch": 24.0, "margin": 3.0, "psu": 4, "fans": 6,
        "note": "NVIDIA Q3400-RA 档: 4U, 72×OSFP, 144×800G"}

SWITCH_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/switch · 800G 交换机 4U 72×OSFP</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --chassis:#2b3441;--chEdge:#101820;--cage:#0b1016;--cageIn:#05080b;
       --gold:#c8b26a;--green:#22c55e}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1.15fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/switch · <span id="nm">800G 交换机</span></h1>
  <span class="tag"><span class="val" id="vU"></span>U · <span class="val" id="vW"></span>×<span class="val" id="vD"></span>×<span class="val" id="vH"></span> mm · <span class="val" id="vP"></span>×OSFP (144×800G)</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p"><h2>主视图 (FRONT) · 438 × 177.8 · 18 列 × 4 行 = 72 口</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p"><h2>俯视图 (TOP) · 438 × 850</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · 深 850 × 高 177.8</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={W:+Q.get('W')||438, D:+Q.get('D')||850, H:+Q.get('H')||177.8, U:+Q.get('U')||4,
         cols:+Q.get('cols')||18, rows:+Q.get('rows')||4,
         portW:+Q.get('pw')||23, portH:+Q.get('ph')||13.6, psu:4, fans:6};
S.ports=S.cols*S.rows;
S.fill=(Q.get('fill')||'1')!=='0';      // 1=72 口全部插满 800G 模块
S.pitch=(S.W-2*3)/S.cols;
vU.textContent=S.U; vW.textContent=S.W; vD.textContent=S.D; vH.textContent=S.H; vP.textContent=S.ports;
document.title='space/switch · 800G 交换机 '+S.U+'U '+S.ports+'×OSFP';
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
  g.beginPath(); r=Math.min(r,w/2,h/2);
  g.moveTo(x+r,y); g.arcTo(x+w,y,x+w,y+h,r); g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r); g.arcTo(x,y,x+w,y,r); g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.4;g.stroke();}
}
/* ---------------- 主视: 前面板 72 口 ---------------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=70,padR=78,padT=46,padB=52;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/S.H);
  const bw=S.W*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bh)/2;
  // 机箱
  rrect(g,x,y,bw,bh,3,C('--chassis'),C('--chEdge'),1.8);
  // 两侧机架耳把
  [-1,1].forEach(sg=>{
    const hx = sg<0 ? x-7*s : x+bw+1*s;
    rrect(g,hx,y+6,7*s,bh-12,2,'#1b232c','#0d1318',1);
  });
  // 端口阵列: 18 列 × 4 行
  const pw=S.portW*s, ph=S.portH*s, pitch=S.pitch*s, m=3*s;
  const topBand=28*s, botBand=12*s;                       // 上: 铭牌/灯 下: 气流标识
  const usable=bh-topBand-botBand;
  const gapY=S.rows>1 ? (usable-S.rows*ph)/(S.rows-1) : 0;
  const y0=y+topBand;
  for(let r=0;r<S.rows;r++){
    for(let c=0;c<S.cols;c++){
      const px=x+m+c*pitch+(pitch*0.0)+ (S.pitch-S.portW)/2*s*0.0;
      const cx=x+m+c*pitch, cy=y0+r*(ph+(S.rows>1?gapY:0));
      // 笼体
      g.fillStyle=C('--cage'); g.fillRect(cx,cy,pw,ph);
      g.strokeStyle='#5a6672'; g.lineWidth=0.8; g.strokeRect(cx,cy,pw,ph);
      // 笼内反光
      g.fillStyle=C('--cageIn'); g.fillRect(cx+pw*0.10,cy+ph*0.18,pw*0.8,ph*0.64);
      if(S.fill){
        // 已插入 800G OSFP: 金色模块面板 + 拉环孔
        const mw=pw*0.78, mh=ph*0.66, mx=cx+(pw-mw)/2, my=cy+(ph-mh)/2;
        g.fillStyle=C('--gold'); g.fillRect(mx,my,mw,mh);
        g.strokeStyle='#8d7233'; g.lineWidth=0.7; g.strokeRect(mx,my,mw,mh);
        g.fillStyle='rgba(30,22,8,.75)'; g.fillRect(mx+mw*0.30, my+mh*0.34, mw*0.40, mh*0.32);  // 拉环孔
        if(pw>16){ g.fillStyle='#22c55e'; g.fillRect(mx+mw*0.44, my+mh*0.36, mw*0.12, mh*0.28); } // 绿拉环
      }
      // 序号(每排首口)
      if(c===0||c===S.cols-1){
        g.fillStyle='rgba(140,160,180,.95)'; g.font='bold '+(Math.max(6,6.5*s*S.pitch/24*1.0)).toFixed(1)+'px ui-monospace,monospace';
        g.textAlign='left'; g.textBaseline='middle';
        if(c===0) g.fillText(String(r*S.cols+1), cx-pw*0.9, cy+ph/2);
        else      g.fillText(String(r*S.cols+S.cols), cx+pw*1.12, cy+ph/2);
      }
    }
  }
  // 顶部: 型号铭牌 + 状态灯
  g.fillStyle='rgba(232,240,248,.92)'; g.font='bold 11px ui-monospace,monospace';
  g.textAlign='left'; g.textBaseline='middle';
  g.fillText('800G SPINE · '+S.ports+'×OSFP · '+(S.fill?(S.ports+'/'+S.ports+' 插满'):'空槽')+' · '+S.U+'U', x+10*s, y+16*s);
  ['#22c55e','#ef4444','#38bdf8'].forEach((col,i)=>{
    g.beginPath(); g.arc(x+bw-(52-i*14)*s, y+16*s, 2.6*s+1.2, 0, 7);
    g.fillStyle=col; g.fill();
  });
  // 尺寸
  dimH(g,x,x+bw,y+bh+26,'宽 '+S.W+' mm');
  dimV(g,y,y+bh,x+bw+34,'高 '+S.H+' mm · '+S.U+'U',1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText(S.cols+' 列 × '+S.rows+' 行 = '+S.ports+' 口 · '+(S.fill?'全部插满 800G OSFP (72/72)':'空槽')+' · 单口 '+S.portW+'×'+S.portH+' · 列距 '+S.pitch.toFixed(1)+' mm', 12, h-9);
}
/* ---------------- 俯视: 438 × 850 ---------------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=64,padR=70,padT=42,padB=66;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/S.D);
  const bw=S.W*s, bd=S.D*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  rrect(g,x,y,bw,bd,3,C('--chassis'),C('--chEdge'),1.8);
  // 前面板(下方)
  g.fillStyle='#1a222b'; g.fillRect(x,y+bd-10*s,bw,10*s);
  // PSU 4 个(后部, 左右各 2)
  for(let i=0;i<4;i++){
    const px=x+(i%2===0? 6*s : bw-6*s-70*s), py=y+6*s+Math.floor(i/2)*34*s;
    rrect(g,px,py,70*s,30*s,2,'#3a4553','#1f2831',1);
    g.fillStyle='rgba(180,195,210,.85)'; g.font='9px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='middle';
    g.fillText('P'+(i+1), px+35*s, py+15*s);
  }
  // 风扇 6 个(中部一排)
  for(let i=0;i<6;i++){
    const fx=x+8*s+i*((bw-16*s)/6), fy=y+bd*0.42, rr=Math.min((bw-16*s)/12, 22*s);
    g.beginPath(); g.arc(fx+rr,fy,rr,0,7);
    g.fillStyle='#39434f'; g.fill(); g.strokeStyle='#1f2831'; g.lineWidth=1; g.stroke();
    for(let k=0;k<5;k++){
      const a=k*Math.PI*2/5;
      g.beginPath(); g.moveTo(fx+rr,fy);
      g.lineTo(fx+rr+rr*0.85*Math.cos(a), fy+rr*0.85*Math.sin(a));
      g.strokeStyle='rgba(200,215,230,.35)'; g.lineWidth=1.2; g.stroke();
    }
    g.fillStyle='rgba(160,175,190,.75)'; g.font='7px ui-monospace,monospace'; g.textAlign='center';
    if(rr>9) g.fillText(String(i+1), fx+rr, fy+rr*0.15);
  }
  // 气流箭头
  g.strokeStyle='rgba(34,197,94,.85)'; g.fillStyle='rgba(34,197,94,.85)'; g.lineWidth=1.6;
  arrow(g, x+bw*0.5, y+bd-16*s, x+bw*0.5, y+bd*0.62, 6);
  // 尺寸
  dimH(g,x,x+bw,y-16,'宽 '+S.W+' mm');
  dimV(g,y,y+bd,x+bw+26,'深 '+S.D+' mm',1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视 · 前(下) 端口面 → 后(上) 电源 P1~P4 + 风扇 ×6 · 前进后出', 12, h-9);
}
/* ---------------- 左视: 850 × 177.8 ---------------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=58,padR=80,padT=42,padB=50;
  const s=Math.min((w-padL-padR)/S.D,(h-padT-padB)/S.H);
  const bd=S.D*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bd)/2, y=padT+(h-padT-padB-bh)/2;
  rrect(g,x,y,bd,bh,3,C('--chassis'),C('--chEdge'),1.8);
  // 前面板(左端)
  g.fillStyle='#1a222b'; g.fillRect(x,y,10*s,bh);
  // 后部 PSU 与风扇(右端)
  g.fillStyle='#333c48'; g.fillRect(x+bd-150*s,y+bh*0.16,140*s,bh*0.52);
  // 导轨
  g.strokeStyle='rgba(200,215,230,.5)'; g.lineWidth=1.4;
  [0.2,0.8].forEach(f=>{ g.beginPath(); g.moveTo(x+30*s,y+bh*f); g.lineTo(x+bd-160*s,y+bh*f); g.stroke(); });
  // 前后面标注
  g.fillStyle='rgba(232,240,248,.9)'; g.font='10px ui-monospace,monospace';
  g.textAlign='left'; g.textBaseline='top'; g.fillText('FRONT', x+14*s, y+6);
  g.textAlign='right'; g.fillText('REAR', x+bd-6, y+6);
  dimH(g,x,x+bd,y+bh+26,'深 '+S.D+' mm');
  dimV(g,y,y+bh,x+bd+28,'高 '+S.H+' mm · '+S.U+'U',1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · 4U 机箱 · 前端口面到后 PSU/风扇全深 '+S.D+' · 机架导轨', 12, h-8);
}
/* ---------------- 轴测 ---------------- */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const Wd=S.W, Dd=S.D, Ht=S.H;
  const pts=[];
  [[0,0,0],[Wd,0,0],[Wd,Dd,0],[0,Dd,0],[0,0,Ht],[Wd,0,Ht],[Wd,Dd,Ht],[0,Dd,Ht]].forEach(p=>{
    const q=P(...p); pts.push(q);
  });
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const s=Math.min((w-110)/(Math.max(...xs)-Math.min(...xs)),(h-96)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();}};
  // 顶面 / 右侧 / 前面
  face([[0,0,Ht],[Wd,0,Ht],[Wd,Dd,Ht],[0,Dd,Ht]],'#3b4552',C('--chEdge'),1.4);
  face([[Wd,0,0],[Wd,Dd,0],[Wd,Dd,Ht],[Wd,0,Ht]],'#232b35',C('--chEdge'),1.3);
  face([[0,0,0],[Wd,0,0],[Wd,0,Ht],[0,0,Ht]],C('--chassis'),C('--chEdge'),1.6);
  // 前面板端口阵列(简化: 4 行 × 18 列小方块)
  const m=6, pitch=(Wd-2*m)/S.cols, ph=(Ht-46)/S.rows;
  for(let r=0;r<S.rows;r++) for(let cc=0;cc<S.cols;cc++){
    const x0=m+cc*pitch+1.6, z0=26+r*ph;
    face([[x0,0,z0],[x0+pitch-3.4,0,z0],[x0+pitch-3.4,0,z0+ph-4.4],[x0,0,z0+ph-4.4]],
         '#05080b','#8b98a6',0.7);
    if(S.fill){   // 模块面板略微凸出前脸
      const ix=x0+1.1, iz=z0+1.2, iw=pitch-5.6, ih=ph-6.8;
      face([[ix,-2.4,iz],[ix+iw,-2.4,iz],[ix+iw,-2.4,iz+ih],[ix,-2.4,iz+ih]],'#c8b26a','#8d7233',0.5);
    }
  }
  // 顶面铆钉/铭牌
  face([[Wd*0.1,10,Ht],[Wd*0.5,10,Ht],[Wd*0.5,26,Ht],[Wd*0.1,26,Ht]],'rgba(200,215,230,.20)',null);
  // 坐标
  const O=M([0,0,0]), AX=M([Wd*0.55,0,0]), AY=M([0,Dd*0.35,0]), AZ=M([0,0,Ht*2.6]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6); arrow(g,O[0],O[1],AY[0],AY[1],6); arrow(g,O[0],O[1],AZ[0],AZ[1],6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',AX[0]+5,AX[1]); g.fillText('Y',AY[0]+5,AY[1]);
  g.textAlign='center'; g.fillText('Z',AZ[0],AZ[1]-11);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('800G 交换机 '+S.U+'U · '+Wd+'×'+Dd+'×'+Ht+' mm · '+S.ports+'×OSFP(144×800G)', 12, h-20);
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
  g.fillText('space/switch · 800G 交换机 '+S.U+'U · '+S.W+'×'+S.D+'×'+S.H+' mm · '+S.ports+'×OSFP', pad, 30);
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
  const d=w.document; d.title='space/switch 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cIso',drawIso); bind('cTop',drawTop); bind('cSd',drawSide);
</script></body></html>"""

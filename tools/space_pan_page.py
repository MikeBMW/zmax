#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/pan 页面 — 4#方盘(周转盘) 三视图 + 轴测 (端口 8888)

几何真源: 8797/tray 页面 CARRY.JOBS.box.pan
    pan:{L:0.315, W:0.230, H:0.040, wall:0.005, fill:'#8a5a2b', inner:'#4a2f16', edge:'#e0b070'}
    ⇒ 315 × 230 × 40 mm, 壁厚 5 mm, 内腔 305 × 220, 内底厚 4 mm
装载: 12 个光模块(149.7×22.58×10) — **竖放**, 长轴沿 230 边, 沿 315 边排 1 行 12 个
堆叠: 场景里 8 层堆叠(层高 40), 抓最上一层盘底 = 7×40 = 280
"""

SPEC = {"name": "4#方盘(周转盘)", "L": 315.0, "W": 230.0, "H": 40.0, "wall": 5.0,
        "floor": 4.0, "nRow": 1, "nCol": 12, "orient": "V",
        "modL": 149.7, "modW": 22.58, "modH": 10.0, "layers": 8,
        "fill": "#12161a", "inner": "#0b0f13", "edge": "#3f4a55",
        "src": "8797/tray CARRY.JOBS.box.pan L0.315 W0.230 H0.040 wall0.005"}

PAN_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/pan · 4#方盘 315×230×40 · 12 竖放 + 4 横放</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;--pan:#12161a;--pin:#0b0f13;--ped:#3f4a55;--gold:#c8b26a}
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
  <h1>space/pan · <span id="nm">4#方盘(周转盘)</span></h1>
  <span class="tag">外廓 <span class="val" id="vL"></span>×<span class="val" id="vW"></span>×<span class="val" id="vH"></span> mm · 壁厚 <span class="val" id="vT"></span> · 上排 12 竖放(靠上沿) + 下排 4 横放</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p"><h2>俯视图 (TOP) · 315 × 230 · 上 12 竖放(靠上沿) + 下 4 横放</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>轴测图 (ISO 30°) · 盘 + 12 竖放 + 4 横放</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p"><h2>主视图 (FRONT) · 长 315 × 高 40</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>左视图 (SIDE) · 深 230 × 高 40</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={L:+Q.get('L')||315, W:+Q.get('W')||230, H:+Q.get('H')||40, wall:+Q.get('wall')||5,
         floor:+Q.get('floor')||4,
         vertN:+Q.get('vertN')||12, horizN:+Q.get('horizN')||4, horizCols:+Q.get('horizCols')||2,
         modL:+Q.get('mL')||149.7, modW:+Q.get('mW')||22.58, modH:+Q.get('mH')||10};
vL.textContent=S.L; vW.textContent=S.W; vH.textContent=S.H; vT.textContent=S.wall;
document.title='space/pan · 4#方盘 '+S.L+'×'+S.W+'×'+S.H+' · 16 模块';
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
/* 16 个模块在盘内的位置 (相对盘内腔左下角, 单位 mm) */
function md(){ return {w:S.modW, h:S.modL}; }        // 竖放模块占位: 22.58 宽 × 149.7 高

// 布局: 上排 12 个竖放, 长轴沿 230, 紧靠上边沿; 下排 4 个横放(长轴沿 315) 2 列 × 2 行, 宽度正好摆满
function mods(){
  const out=[], d=md();
  const innerL=S.L-2*S.wall, innerW=S.W-2*S.wall;
  const topInnerY=S.W-S.wall;                    // 内腔上边沿
  const vy=topInnerY-d.h;                        // 竖放: 顶到上边沿
  const vx=(innerL-S.vertN*d.w)/2;
  for(let i=0;i<S.vertN;i++)
    out.push({x:S.wall+vx+i*d.w, y:vy, w:d.w, h:d.h, n:i+1, v:true});
  // 横放区: 竖放带以下到内腔下沿
  const hw=S.modL, hh=S.modW;
  const rows=Math.max(1,Math.round(S.horizN/S.horizCols)), cols=S.horizCols;
  const bw=cols*hw, bh=rows*hh;
  const bandTop=vy, bandBot=S.wall;
  const hx=S.wall+(innerL-bw)/2, hy=bandBot+(bandTop-bandBot-bh)/2;
  for(let r=0;r<rows;r++) for(let c=0;c<cols;c++)
    out.push({x:hx+c*hw, y:hy+(rows-1-r)*hh, w:hw, h:hh, n:S.vertN+r*cols+c+1, v:false});
  return out;
}
/* 俯视: X=315 横向, Y=230 向上, 原点盘左下角 */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=54,padR=66,padT=36,padB=62;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/S.W);
  const pw=S.L*s, ph=S.W*s;
  const px=padL+(w-padL-padR-pw)/2, py=padT+(h-padT-padB-ph)/2;
  const Y=mm=>py+ph-mm*s, X=mm=>px+mm*s;
  // 盘体
  g.fillStyle=C('--pan'); g.fillRect(px,py,pw,ph);
  g.strokeStyle=C('--ped'); g.lineWidth=1.6; g.strokeRect(px,py,pw,ph);
  // 内腔
  const iw=S.wall*s, i=S.wall*s;
  g.fillStyle=C('--pin'); g.fillRect(px+i,py+i,pw-2*i,ph-2*i);
  g.strokeStyle='rgba(180,195,210,.45)'; g.lineWidth=1; g.strokeRect(px+i,py+i,pw-2*i,ph-2*i);
  // 16 模块
  mods().forEach(m=>{
    const x=X(m.x), y=Y(m.y+m.h), ww=m.w*s, hh=m.h*s;
    g.fillStyle=C('--gold'); g.fillRect(x,y,ww,hh);
    g.strokeStyle='#8d7233'; g.lineWidth=0.8; g.strokeRect(x,y,ww,hh);
    g.fillStyle='#1b1206'; g.font='bold 9px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='middle';
    g.fillText(String(m.n), x+ww/2, y+hh/2);
  });
  // 坐标轴(盘左下角外侧)
  const ax0=px-26, ay0=py+ph+24, Lx=Math.min(92,pw*0.34), Ly=Math.min(78,ph*0.42);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(px,py+ph,3.5,0,7); g.fill();
  arrow(g,ax0,ay0,ax0+Lx,ay0,6); arrow(g,ax0,ay0,ax0,ay0-Ly,6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',ax0+Lx+5,ay0);
  g.textAlign='center'; g.fillText('Y',ax0,ay0-Ly-11);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left';
  g.textAlign='right'; g.textBaseline='middle'; g.fillText('O(0,0)',px-8,py+ph+6);
  // 尺寸
  dimH(g,px,px+pw,py+ph+40,'长 '+S.L+' mm');
  dimV(g,py,py+ph,px+pw+26,'宽 '+S.W+' mm',1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('盘 315×230×40 · 壁 '+S.wall+' · 内腔 '+(S.L-2*S.wall)+'×'+(S.W-2*S.wall)+' · 上 '+S.vertN+' 竖放(靠上沿) + 下 '+S.horizN+' 横放', 12, h-10);
}
/* 主视: 长 × 高, 剖出壁厚 */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=86,padR=76,padT=34,padB=44;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/S.H);
  const bw=S.L*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bh)/2;
  // 外廓
  g.fillStyle=C('--pan'); g.fillRect(x,y,bw,bh);
  g.strokeStyle=C('--ped'); g.lineWidth=1.6; g.strokeRect(x,y,bw,bh);
  // 内腔剖面(壁厚 + 内底)
  const wl=S.wall*s, fl=S.floor*s;
  g.fillStyle='#0b0f13';
  g.fillRect(x+wl,y+wl,bw-2*wl, (bh-wl-fl));                  // 内腔空洞(深色)
  g.fillStyle=C('--pin');
  g.fillRect(x+wl,y+bh-fl,bw-2*wl,fl);                        // 内底
  g.strokeStyle='rgba(180,195,210,.45)'; g.lineWidth=0.9;
  g.strokeRect(x+wl,y+wl,bw-2*wl,bh-fl-wl);
  // 模块(顶面高 10, 在内腔里) —— 虚线示意
  g.setLineDash([4,3]); g.strokeStyle='rgba(200,178,106,.85)';
  g.strokeRect(x+wl+2, y+bh-fl-S.modH*s, bw-2*wl-4, S.modH*s);
  g.setLineDash([]);
  dimH(g,x,x+bw,y+bh+24,'长 '+S.L+' mm');
  dimV(g,y,y+bh,x+bw+26,'高 '+S.H+' mm',1);
  dimV(g,y+bh-fl,y+bh,x+bw+54,'底 '+S.floor,1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('主视 · 壁厚 '+S.wall+' · 内底 '+S.floor+' · 模块顶面高 '+S.modH+' (虚线)', 12, h-10);
}
/* 左视: 深 × 高 */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=76,padR=88,padT=34,padB=44;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/S.H);
  const bd=S.W*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bd)/2, y=padT+(h-padT-padB-bh)/2;
  g.fillStyle=C('--pan'); g.fillRect(x,y,bd,bh);
  g.strokeStyle=C('--ped'); g.lineWidth=1.6; g.strokeRect(x,y,bd,bh);
  const wl=S.wall*s, fl=S.floor*s;
  g.fillStyle='#0b0f13'; g.fillRect(x+wl,y+wl,bd-2*wl,bh-fl-wl);
  g.fillStyle=C('--pin'); g.fillRect(x+wl,y+bh-fl,bd-2*wl,fl);
  g.strokeStyle='rgba(180,195,210,.45)'; g.lineWidth=0.9;
  g.strokeRect(x+wl,y+wl,bd-2*wl,bh-fl-wl);
  dimH(g,x,x+bd,y+bh+24,'深 '+S.W+' mm');
  dimV(g,y,y+bh,x+bd+26,'高 '+S.H+' mm',1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('左视 · 内腔 '+(S.L-2*S.wall)+'×'+(S.W-2*S.wall)+'×'+(S.H-S.floor), 12, h-10);
}
/* 轴测: 盘壳 + 16 模块 */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const L=S.L,Wd=S.W,Ht=S.H,wl=S.wall;
  const pts=[];
  [[0,0,0],[L,0,0],[L,Wd,0],[0,Wd,0],[0,0,Ht],[L,0,Ht],[L,Wd,Ht],[0,Wd,Ht]].forEach(p=>pts.push(P(...p)));
  mods().forEach(m=>{ pts.push(P(m.x,m.y,Ht)); pts.push(P(m.x+m.w,m.y+m.h,Ht)); });
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const s=Math.min((w-110)/(Math.max(...xs)-Math.min(...xs)),(h-110)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.1;g.stroke();}};
  const box=(x0,y0,z0,dx,dy,dz,f1,f2,f3,st)=>{
    face([[x0,y0+dy,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f2,st,1);
    face([[x0+dx,y0,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0+dx,y0,z0+dz]],f3,st,1);
    face([[x0,y0,z0+dz],[x0+dx,y0,z0+dz],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f1,st,1);
  };
  // 盘壳: 外壳 + 内腔(用 4 面壁代替, 简化: 先画内腔底面, 再画 16 模块, 再画 4 面壁)
  box(0,0,0,L,Wd,S.floor,C('--pin'),'#151b21','#0e1318','#3f4a55');       // 盘底
  mods().slice().sort((a,b)=>(b.x+b.y)-(a.x+a.y)).forEach(m=>{
    box(m.x,m.y,S.floor,m.w,m.h,S.modH,C('--gold'),'#b8a05e','#a08a4e','#8d7233');
  });
  // 前后左右四面壁
  face([[0,0,S.floor],[L,0,S.floor],[L,0,Ht],[0,0,Ht]],C('--pan'),C('--ped'),1.3);
  face([[L,0,S.floor],[L,Wd,S.floor],[L,Wd,Ht],[L,0,Ht]],'#191f26',C('--ped'),1.2);
  face([[0,Wd,S.floor],[L,Wd,S.floor],[L,Wd,Ht],[0,Wd,Ht]],'#141a20',C('--ped'),1.1);
  face([[0,0,S.floor],[0,Wd,S.floor],[0,Wd,Ht],[0,0,Ht]],'#1c232b',C('--ped'),1.1);
  // 坐标
  const O=M([0,0,0]), AX=M([L*0.4,0,0]), AY=M([0,Wd*0.45,0]), AZ=M([0,0,Ht*1.9]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6); arrow(g,O[0],O[1],AY[0],AY[1],6); arrow(g,O[0],O[1],AZ[0],AZ[1],6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',AX[0]+5,AX[1]); g.fillText('Y',AY[0]+5,AY[1]);
  g.textAlign='center'; g.fillText('Z',AZ[0],AZ[1]-11);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='top';
  g.fillText('4#方盘 '+L+'×'+Wd+'×'+Ht+' · 壁 '+wl+' · '+S.vertN+' 竖放 + '+S.horizN+' 横放',12,h-20);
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
  const ids=['cTop','cIso','cFr','cSd'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/pan · 4#方盘 '+S.L+'×'+S.W+'×'+S.H+' mm · 上 '+S.vertN+' 竖放 + 下 '+S.horizN+' 横放', pad, 30);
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
  const d=w.document; d.title='space/pan 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cTop',drawTop); bind('cIso',drawIso); bind('cFr',drawFront); bind('cSd',drawSide);
</script></body></html>"""

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/rack 页面 — 三层小架子车 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-06): 「画一个跟桌子一样高的小架子车, 长60厘米, 宽45厘米, 三层的架子, 在 space 路径下, 画三视图」

尺寸:
    台面     长 600 (X) × 宽 450 (Y) · 层板厚 20
    总高     750 mm  ← 与 8797/tray 场景实验桌台面(顶面 z=0, 地面 -750)同高
    三层     层板顶面 120 / 435 / 750 (层间距 315)
    立柱     30×30 方管 ×4, 内缩 25, 从 40 到 750
    脚轮     4 × φ75 (轮心 z=40), 内缩 60
    挡边     层板四周 15 mm 折边
"""

SPEC = {"name": "三层小架子车", "L": 600.0, "W": 450.0, "H": 750.0,
        "plate": 20.0, "levels": [120.0, 435.0, 750.0], "post": 30.0,
        "postInset": 25.0, "casterD": 75.0, "casterInset": 60.0, "lip": 15.0,
        "note": "总高 750 = 实验桌台面高; 三层 120/435/750 (层距 315, 与标准三视图一致; 场景 world z=-630/-315/0)"}

RACK_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/rack · 三层小架子车 600×450×750</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --plate:#dde5ee;--plateEdge:#8d9aa8;--post:#7c8896;--postEdge:#5a6570;--wheel:#30373f;--ink:#1f2937}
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
  <h1>space/rack · <span id="nm">三层小架子车</span></h1>
  <span class="tag">长 <span class="val" id="vL"></span> × 宽 <span class="val" id="vW"></span> × 高 <span class="val" id="vH"></span> mm · 三层 · 与实验桌同高</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p"><h2>主视图 (FRONT) · 长 600 × 高 750</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>轴测图 (ISO 30°) · 三层 + 四脚轮</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p"><h2>俯视图 (TOP) · 600 × 450</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · 宽 450 × 高 750</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={L:+Q.get('L')||600, W:+Q.get('W')||450, H:+Q.get('H')||750,
         plate:+Q.get('plate')||20, post:+Q.get('post')||30, postInset:+Q.get('postInset')||25,
         casterD:+Q.get('casterD')||75, casterInset:+Q.get('casterInset')||60, lip:+Q.get('lip')||15};
const LV=[+Q.get('l1')||120, +Q.get('l2')||435, +Q.get('l3')||S.H];   // 层板顶面高度
vL.textContent=S.L; vW.textContent=S.W; vH.textContent=S.H;
document.title='space/rack · 三层小架子车 '+S.L+'×'+S.W+'×'+S.H;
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

/* 主视: 长×高 */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=64,padR=82,padT=38,padB=52;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/S.H);
  const bw=S.L*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bw)/2, yb=padT+(h-padT-padB-bh)/2+bh;   // 地面
  const X=v=>x+v*s, Y=v=>yb-v*s;                                     // mm → 像素
  // 地面线
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-22,yb); g.lineTo(x+bw+22,yb); g.stroke();
  // 立柱(前后两根可见)
  [-1,1].forEach(sg=>{
    const px = sg<0 ? X(S.postInset) : X(S.L-S.postInset-S.post);
    g.fillStyle=C('--post'); g.fillRect(px, Y(S.H), S.post*s, (S.H-40)*s);
    g.strokeStyle=C('--postEdge'); g.lineWidth=1; g.strokeRect(px, Y(S.H), S.post*s, (S.H-40)*s);
  });
  // 三层板(带 15 挡边)
  LV.forEach((lv,i)=>{
    const y=Y(lv), th=S.plate*s, lip=S.lip*s;
    g.fillStyle=C('--plate'); g.fillRect(x, y, bw, th);
    g.strokeStyle=C('--plateEdge'); g.lineWidth=1.4; g.strokeRect(x, y, bw, th);
    // 前后挡边
    g.fillStyle='#c6d1dd'; g.fillRect(x, y-th*0.55, bw, th*0.55);
    g.strokeRect(x, y-th*0.55, bw, th*0.55);
  });
  // 脚轮(两个可见)
  [S.casterInset, S.L-S.casterInset].forEach(cx0=>{
    const cx=X(cx0), r=S.casterD/2*s;
    g.beginPath(); g.arc(cx, yb-r, r, 0, 7);
    g.fillStyle=C('--wheel'); g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1.4; g.stroke();
    g.beginPath(); g.arc(cx, yb-r, r*0.35, 0, 7); g.fillStyle='#9aa5b1'; g.fill();
  });
  // 尺寸
  dimH(g, x, x+bw, yb+30, '长 '+S.L+' mm');
  dimV(g, yb-S.H*s, yb, x+bw+34, '高 '+S.H+' mm', 1);
  dimV(g, Y(LV[0]), Y(LV[1]), x-26, '层距 '+(LV[1]-LV[0]), -1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('三层板顶面 '+LV[0]+' / '+LV[1]+' / '+LV[2]+' mm · 立柱 '+(S.post)+'×'+S.post+' 内缩 '+S.postInset, 12, h-9);
}
/* 左视: 宽×高 */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=70,padR=84,padT=38,padB=52;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/S.H);
  const bw=S.W*s, bh=S.H*s;
  const x=padL+(w-padL-padR-bw)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-18,yb); g.lineTo(x+bw+18,yb); g.stroke();
  [-1,1].forEach(sg=>{
    const px = sg<0 ? X(S.postInset) : X(S.W-S.postInset-S.post);
    g.fillStyle=C('--post'); g.fillRect(px, Y(S.H), S.post*s, (S.H-40)*s);
    g.strokeStyle=C('--postEdge'); g.lineWidth=1; g.strokeRect(px, Y(S.H), S.post*s, (S.H-40)*s);
  });
  LV.forEach(lv=>{
    const y=Y(lv), th=S.plate*s;
    g.fillStyle=C('--plate'); g.fillRect(x, y, bw, th);
    g.strokeStyle=C('--plateEdge'); g.lineWidth=1.4; g.strokeRect(x, y, bw, th);
    g.fillStyle='#c6d1dd'; g.fillRect(x, y-th*0.55, bw, th*0.55); g.strokeRect(x, y-th*0.55, bw, th*0.55);
  });
  [S.casterInset, S.W-S.casterInset].forEach(cx0=>{
    const cx=X(cx0), r=S.casterD/2*s;
    g.beginPath(); g.arc(cx, yb-r, r, 0, 7);
    g.fillStyle=C('--wheel'); g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1.4; g.stroke();
    g.beginPath(); g.arc(cx, yb-r, r*0.35, 0, 7); g.fillStyle='#9aa5b1'; g.fill();
  });
  dimH(g, x, x+bw, yb+30, '宽 '+S.W+' mm');
  dimV(g, yb-S.H*s, yb, x+bw+32, '高 '+S.H+' mm', 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · 脚轮 φ'+S.casterD+' ×4 · 内缩 '+S.casterInset, 12, h-9);
}
/* 俯视: 长×宽 */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=56,padR=72,padT=40,padB=84;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/S.W);
  const bw=S.L*s, bd=S.W*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  const X=v=>x+v*s, Y=v=>y+v*s;
  // 顶层板
  g.fillStyle=C('--plate'); g.fillRect(x,y,bw,bd);
  g.strokeStyle=C('--plateEdge'); g.lineWidth=1.8; g.strokeRect(x,y,bw,bd);
  // 挡边
  g.strokeStyle='#c6d1dd'; g.lineWidth=S.lip*s; g.strokeRect(x+S.lip*s/2,y+S.lip*s/2,bw-S.lip*s,bd-S.lip*s);
  // 立柱 4 个
  [[S.postInset,S.postInset],[S.L-S.postInset-S.post,S.postInset],
   [S.postInset,S.W-S.postInset-S.post],[S.L-S.postInset-S.post,S.W-S.postInset-S.post]].forEach(([px,py])=>{
    g.fillStyle=C('--post'); g.fillRect(X(px),Y(py),S.post*s,S.post*s);
    g.strokeStyle=C('--postEdge'); g.lineWidth=1; g.strokeRect(X(px),Y(py),S.post*s,S.post*s);
  });
  // 脚轮(虚线, 下层)
  g.setLineDash([5,4]); g.strokeStyle='rgba(48,55,63,.75)'; g.lineWidth=1.3;
  [[S.casterInset,S.casterInset],[S.L-S.casterInset,S.casterInset],
   [S.casterInset,S.W-S.casterInset],[S.L-S.casterInset,S.W-S.casterInset]].forEach(([cx,cy])=>{
    g.beginPath(); g.arc(X(cx),Y(cy), S.casterD/2*s*0.55, 0, 7); g.stroke();
  });
  g.setLineDash([]);
  // 坐标轴
  const ax0=x-24, ay0=y+bd+22;
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(x,y+bd,3.5,0,7); g.fill();
  arrow(g,ax0,ay0,ax0+72,ay0,6); arrow(g,ax0,ay0,ax0,ay0-64,6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',ax0+78,ay0); g.textAlign='center'; g.fillText('Y',ax0,ay0-76);
  g.textAlign='right'; g.fillText('O(0,0)',x-8,y+bd+8);
  dimH(g, x, x+bw, y+bd+44, '长 '+S.L+' mm');
  dimV(g, y, y+bd, x+bw+30, '宽 '+S.W+' mm', 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视(顶层) · 立柱 30×30 ×4 内缩 '+S.postInset+' · 脚轮 φ'+S.casterD+' ×4 内缩 '+S.casterInset, 12, h-8);
}
/* 轴测 */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const L=S.L, Wd=S.W, Ht=S.H, th=S.plate, ps=S.post, pi=S.postInset, cr=S.casterD/2;
  const pts=[];
  const push=p=>{const q=P(...p); pts.push(q);};
  [[0,0,0],[L,0,0],[L,Wd,0],[0,Wd,0],[0,0,Ht],[L,0,Ht],[L,Wd,Ht],[0,Wd,Ht]].forEach(push);
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const s=Math.min((w-110)/(Math.max(...xs)-Math.min(...xs)),(h-100)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();}};
  const box=(x0,y0,z0,dx,dy,dz,f1,f2,f3,st)=>{
    face([[x0,y0+dy,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f2,st,1);
    face([[x0+dx,y0,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0+dx,y0,z0+dz]],f3,st,1);
    face([[x0,y0,z0+dz],[x0+dx,y0,z0+dz],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f1,st,1);
    face([[x0,y0,z0],[x0+dx,y0,z0],[x0+dx,y0,z0+dz],[x0,y0,z0+dz]],f3,st,1);
  };
  // 立柱(先画远的)
  const posts=[[pi,pi],[L-pi-ps,pi],[pi,Wd-pi-ps],[L-pi-ps,Wd-pi-ps]];
  posts.slice().sort((a,b)=>(b[0]+b[1])-(a[0]+a[1])).forEach(([px,py])=>{
    box(px,py,cr,ps,ps,Ht-cr,'#9aa5b1',C('--post'),C('--postEdge'),C('--postEdge'));
  });
  // 层板(自下而上)
  LV.forEach(lv=>{
    box(0,0,lv-th,L,Wd,th,C('--plate'),'#b9c6d4','#a9b7c6',C('--plateEdge'));
    // 挡边
    box(0,0,lv, L, S.lip, 0.8, '#c6d1dd','#c6d1dd','#c6d1dd',C('--plateEdge'));
    box(0,Wd-S.lip,lv, L, S.lip, 0.8, '#c6d1dd','#c6d1dd','#c6d1dd',C('--plateEdge'));
  });
  // 脚轮
  posts.forEach(([px,py])=>{
    const c0=M([px+ps/2,py+ps/2,cr]);
    g.beginPath(); g.arc(c0[0],c0[1], cr*s*0.85, 0, 7);
    g.fillStyle=C('--wheel'); g.fill(); g.strokeStyle='#11161b'; g.lineWidth=1.2; g.stroke();
    g.beginPath(); g.arc(c0[0],c0[1], cr*s*0.30, 0, 7); g.fillStyle='#9aa5b1'; g.fill();
  });
  // 坐标
  const O=M([0,0,0]), AX=M([L*0.4,0,0]), AY=M([0,Wd*0.5,0]), AZ=M([0,0,Ht*1.15]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6); arrow(g,O[0],O[1],AY[0],AY[1],6); arrow(g,O[0],O[1],AZ[0],AZ[1],6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',AX[0]+5,AX[1]); g.fillText('Y',AY[0]+5,AY[1]);
  g.textAlign='center'; g.fillText('Z',AZ[0],AZ[1]-11);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('三层小架子车 '+L+'×'+Wd+'×'+Ht+' · 三层 '+LV[0]+'/'+LV[1]+'/'+LV[2]+' · 脚轮 φ'+(cr*2), 12, h-20);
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
  g.fillText('space/rack · 三层小架子车 '+S.L+'×'+S.W+'×'+S.H+' mm · 与实验桌同高', pad, 30);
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
  const d=w.document; d.title='space/rack 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cIso',drawIso); bind('cTop',drawTop); bind('cSd',drawSide);
</script></body></html>"""

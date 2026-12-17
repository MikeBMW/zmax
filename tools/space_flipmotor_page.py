#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/flipmotor 页面 — 长叉夹爪 (翻转电机驱动的双长指夹爪) 三视图 + 轴测 (端口 8888)

历史: 2026-12-17 首版画成了「翻转电机本体」; 用户纠正:
  「错了, 我要的不是电机, 是那个电机控制的那个长叉子的夹抓」
⇒ 本页画**长叉夹爪**本体 (翻转电机输出端驱动的长叉形夹爪):
  双长指(内银条 + 同步带(齿形) + 外银条, 外条 4×M4 螺钉) + 上端横梁 + 翻转轴毂/夹持板;
  两滑块: 开档 gap (夹爪张开/夹紧) + 翻转角 θ (整体绕 X 翻转 0..180°)。

⚠ 真源口径: 唯一资料是现场照片 /home/ubuntu/Documents/翻转电机.jpg (3648×1680, 无任何尺寸标注)。
   照片可见: 左侧翻转电机 (EPAS 集成伺服, 输出端带银色夹持板); 右侧为长叉夹爪:
   两根平行长指 (每指=两条银条夹一条同步带, 内嵌齿形), 上端黑色滑座/横梁挂在上方安装板, 手指朝下,
   量级: 照片比例估算手指长 ~420mm; 2026-12-17 按用户要求改为指长 100mm (10cm), 指宽 ~34mm, 两指开档 ~90mm。
   ⇒ 全部尺寸为**按照片比例估算的示意口径** (不是图纸尺寸); 页面/JSON 显式标注, URL 可覆盖。
"""

SPEC = {
    "name": "长叉夹爪 (翻转电机驱动的双长指夹爪)",
    "src": "/home/ubuntu/Documents/翻转电机.jpg (现场照片, 无尺寸标注 → 几何为按照片比例估算的示意口径)",
    "note": "翻转轴毂 Ø84×26 (6×M6 @PCD70) + 夹持板 40×68×8 (2×M6, 接电机输出端) → 横梁 厚34 两端越出指宽 12 "
            "→ 两根长指 100×34×22 (每指: 内银条 11 + 同步带 12(齿形) + 外银条 11, 外条 4×M4 螺钉; 指长按用户要求 2026-12-17 由 420 改 100mm) "
            "→ 两指间开档 gap=90 (滑块可调) · 整个长叉绕 X 翻转 θ=0..180° (滑块)。尺寸按照片比例估算(示意)。",
    "hubD": 84.0, "hubL": 26.0, "boltN": 6.0, "boltPCD": 70.0,
    "clampW": 40.0, "clampL": 68.0, "clampT": 8.0,
    "beamT": 34.0, "beamOver": 12.0,
    "tineL": 100.0, "tineW": 34.0, "tineT": 22.0,
    "stripW": 11.0, "beltW": 12.0, "screwN": 4.0,
    "gap": 90.0, "theta": 0.0,
}

FM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/flipmotor · 长叉夹爪 (翻转电机驱动) 三视图</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --steel:#2a333f;--steel2:#3f4d5c;--edge:#7d8ea1;--ink:#0f151b}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:10px;padding:8px 12px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap;font-size:12px}
 h1{font-size:14px;margin:0;font-weight:600;white-space:nowrap}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
 .sl{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--dim)}
 input[type=range]{width:86px;accent-color:var(--cy)}
 .wrap{display:grid;grid-template-columns:1fr 1fr .96fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 44px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pSd{grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 #photoWrap{display:none;position:fixed;inset:0;background:rgba(8,12,18,.88);z-index:9;align-items:center;justify-content:center}
 #photoWrap img{max-width:96vw;max-height:94vh;border-radius:6px;box-shadow:0 10px 40px rgba(0,0,0,.5)}
 #photoWrap span{position:absolute;top:12px;right:18px;color:#fff;font:12px system-ui;opacity:.8}
</style></head><body>
<header>
  <h1>space/flipmotor · 长叉夹爪 (翻转电机驱动)</h1>
  <span class="tag">长指 <span class="val" id="vL"></span>×<span class="val" id="vW"></span>×<span class="val" id="vT"></span>×2 · 开档 <span class="val" id="vG"></span> · 带 <span class="val" id="vB"></span> · 梁 <span class="val" id="vBM"></span></span>
  <span class="sl">开档<input type="range" id="gp" min="40" max="150" step="1" value="90"><span class="val" id="vGap">90</span></span>
  <span class="sl">θ<input type="range" id="th" min="0" max="180" step="1" value="0"><span class="val" id="vTh">0</span>°</span>
  <button class="btn" id="bPhoto" title="对照原始照片 /home/ubuntu/Documents/翻转电机.jpg">📷 对照照片</button>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (从 −X 看) · Y–Z · 叉形轮廓</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>侧视图 (从 −Y 看) · X–Z · 翻转轴端</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="侧视图"></div>
  <div class="p"><h2>俯视图 (从 +Z 看) · X–Y</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<div id="photoWrap"><span>点任意处关闭 · 原图 /home/ubuntu/Documents/翻转电机.jpg</span><img src="/space/flipmotor/photo" alt="长叉夹爪照片"></div>
<script>
const Q=new URLSearchParams(location.search);
const S={hubD:84,hubL:26,boltN:6,boltPCD:70,
         clampW:40,clampL:68,clampT:8,beamT:34,beamOver:12,
         tineL:100,tineW:34,tineT:22,stripW:11,beltW:12,screwN:4,gap:90,theta:0};
["hubD","hubL","boltN","boltPCD","clampW","clampL","clampT","beamT","beamOver",
 "tineL","tineW","tineT","stripW","beltW","screwN","gap","theta"].forEach(k=>{
  const v=parseFloat(Q.get(k)); if(isFinite(v)) S[k]=v;
});
const gEl=document.getElementById('gp'); if(gEl) gEl.value=S.gap;
const thEl=document.getElementById('th'); if(thEl) thEl.value=S.theta;
[['vL',S.tineL],['vW',S.tineW],['vT',S.tineT],['vG',S.gap],['vB',S.beltW],
 ['vBM',S.beamT],['vH',S.hubD],['vHL',S.hubL],['vGap',Math.round(S.gap)],['vTh',Math.round(S.theta)]]
 .forEach(([id,v])=>{const el=document.getElementById(id); if(el) el.textContent=v;});

const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
/* ── 几何: 原点=翻转轴心 (轴沿 X); 未翻转时叉子朝 −Z ── */
const HR=S.hubD/2;
const BEAM_Z1=-S.hubD/2, BEAM_Z0=BEAM_Z1-S.beamT;      // 横梁紧贴轮毂下
const TINE_Z1=BEAM_Z0, TINE_Z0=TINE_Z1-S.tineL;        // 长指 z 范围
function halfBeam(){ return S.gap/2 + S.tineW + S.beamOver; }
function rotX(p){
  const t=S.theta*Math.PI/180, c=Math.cos(t), s=Math.sin(t);
  return [p[0], p[1]*c - p[2]*s, p[1]*s + p[2]*c];
}
const V={
  Fr:{P:p=>[p[1],p[2]]},              // 从 −X 看: Y 右 / Z 上
  Sd:{P:p=>[p[0],p[2]]},              // 从 −Y 看: X 右 / Z 上
  Tp:{P:p=>[p[0],p[1]]},              // 从 +Z 看: X 右 / Y 上
  Is:{P:p=>[(p[0]-p[1])*Math.cos(Math.PI/6), p[2]-(p[0]+p[1])*Math.sin(Math.PI/6)]}
};
function mkFit(view3,pts,w,h,pad){
  const uv=pts.map(view3.P);
  const u0=Math.min(...uv.map(q=>q[0])), u1=Math.max(...uv.map(q=>q[0]));
  const v0=Math.min(...uv.map(q=>q[1])), v1=Math.max(...uv.map(q=>q[1]));
  const s=Math.min((w-pad.l-pad.r)/Math.max(1e-6,u1-u0),(h-pad.t-pad.b)/Math.max(1e-6,v1-v0));
  const ox=pad.l+(w-pad.l-pad.r-(u1-u0)*s)/2-u0*s;
  const oy=pad.t+(h-pad.t-pad.b-(v1-v0)*s)/2+v1*s;
  return {s, P:p=>{const q=view3.P(p);return [ox+q[0]*s, oy-q[1]*s];},
              xy:(u,v)=>[ox+u*s, oy-v*s]};
}
/* 3D 盒 (未旋转) → 旋转后 8 角 */
function box8(x0,x1,y0,y1,z0,z1){
  return [[x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],
          [x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]].map(rotX);
}
function tineY(sgn){
  const g=S.gap/2;
  return sgn>0 ? [g, g+S.tineW] : [-(g+S.tineW), -g];
}
function tineBox(sgn){ const [a,b]=tineY(sgn); return [-S.tineT/2,S.tineT/2,a,b,TINE_Z0,TINE_Z1]; }
function beamBox(){ const hb=halfBeam(); return [-S.hubL/2,S.hubL/2,-hb,hb,BEAM_Z0,BEAM_Z1]; }
function clampBox(){ const t=S.hubL/2;
  return [-t-S.clampT,-t,-S.clampW/2,S.clampW/2,-S.clampL/2,S.clampL/2]; }
function allCorners(){
  let pts=[];
  pts=pts.concat(box8(...beamBox()));
  pts=pts.concat(box8(...tineBox(1)), box8(...tineBox(-1)));
  const h=S.hubL/2;
  pts=pts.concat(box8(-h,h,-HR,HR,-HR,HR));
  pts=pts.concat(box8(...clampBox()));
  return pts;
}
/* ── 基础工具 ── */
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
function dimH(g,x1,x2,y,t){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x1,y,x2,y);
  g.font='bold 11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.5; g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText(t,(x1+x2)/2,y-5);
  g.fillStyle=C('--or'); g.fillText(t,(x1+x2)/2,y-5);
}
function dimV(g,y1,y2,x,t,side){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x,y1,x,y2);g.save();g.translate(x+(side<0?-6:6),(y1+y2)/2);
  g.rotate(side<0?-Math.PI/2:Math.PI/2);
  g.font='bold 11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.5; g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText(t,0,0);
  g.fillStyle=C('--or'); g.fillText(t,0,0);g.restore();
}
function poly(g,pts,fill,stroke,lw,dash){
  if(!pts||pts.some(p=>!p)) return;
  g.beginPath(); pts.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.setLineDash(dash||[]);g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();g.setLineDash([]);}
}
function lbl(g,x,y,t,color,align,baseline){
  g.font='bold 11px ui-monospace,monospace'; g.textAlign=align||'left'; g.textBaseline=baseline||'alphabetic';
  g.lineWidth=3.5; g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText(t,x,y);
  g.fillStyle=color||C('--dim'); g.fillText(t,x,y);
}
function note(g,x,y,t){ g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillStyle=C('--dim'); g.fillText(t,x,y); }
function leader(g,x1,y1,x2,y2){
  g.strokeStyle='#94a3b8'; g.lineWidth=1; g.beginPath(); g.moveTo(x1,y1); g.lineTo(x2,y2); g.stroke();
}
function _hull(P){
  const p=P.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const cr=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const lo=[]; for(const q of p){ while(lo.length>=2&&cr(lo[lo.length-2],lo[lo.length-1],q)<=0)lo.pop(); lo.push(q); }
  const up=[]; for(let i=p.length-1;i>=0;i--){ const q=p[i]; while(up.length>=2&&cr(up[up.length-2],up[up.length-1],q)<=0)up.pop(); up.push(q); }
  return lo.slice(0,-1).concat(up.slice(0,-1));
}
function centerline(g,a,b,color){
  g.save(); g.setLineDash([10,3,2,3]); g.strokeStyle=color||'#94a3b8'; g.lineWidth=0.9;
  g.beginPath(); g.moveTo(a[0],a[1]); g.lineTo(b[0],b[1]); g.stroke(); g.restore();
}
function projHull(g,F,bb,fill,stroke,lw){
  poly(g,_hull(box8(...bb).map(p=>F.P(p))),fill,stroke,lw);
}
/* ═════════ 主视: Y–Z (从 −X 看) — 旋转平面内 2D 画, 最清楚显示叉形 ═════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const F=mkFit(V.Fr,allCorners(),w,h,{l:118,r:124,t:74,b:104});
  const R=p=>{const q=rotX(p); return F.xy(q[1],q[2]);};
  const A=(y,z)=>F.xy(y,z);
  const gh=S.gap/2;
  [-1,1].forEach(sgn=>{
    const ys=sgn>0
      ? [gh, gh+S.stripW, gh+S.stripW+S.beltW, gh+S.tineW]
      : [-(gh+S.tineW), -(gh+S.stripW+S.beltW), -(gh+S.stripW), -gh];
    const seg=[[ys[0],ys[1],'#cfd6dd'],[ys[1],ys[2],'#2b3440'],[ys[2],ys[3],'#c2cad3']];
    seg.forEach(([y0,y1,fill])=>{
      poly(g,[R([0,y0,TINE_Z0]),R([0,y0,TINE_Z1]),R([0,y1,TINE_Z1]),R([0,y1,TINE_Z0])],fill,'#5b6b7c',1.2);
    });
    // 同步带齿
    g.strokeStyle='rgba(180,195,210,.55)'; g.lineWidth=0.8;
    for(let z=TINE_Z1-8; z>TINE_Z0+6; z-=9){
      const a=R([0,ys[1],z]), b=R([0,ys[2],z]);
      g.beginPath(); g.moveTo(a[0],a[1]); g.lineTo(b[0],b[1]); g.stroke();
    }
    // 外条 4×M4 螺钉
    const yc=sgn>0 ? ys[3]-S.stripW/2 : ys[0]+S.stripW/2;
    const n=Math.max(2,Math.round(S.screwN));
    for(let i=0;i<n;i++){
      const z=TINE_Z1-40-(S.tineL-110)*(i/(n-1));
      const p=R([0,yc,z]);
      g.beginPath(); g.arc(p[0],p[1],Math.max(2.2,4.2*F.s),0,7);
      g.fillStyle='#e6ebf0'; g.fill(); g.strokeStyle='#4b5563'; g.lineWidth=1; g.stroke();
      g.beginPath(); g.arc(p[0],p[1],Math.max(1,1.8*F.s),0,7); g.fillStyle='#4b5563'; g.fill();
    }
  });
  // 横梁
  const hb=halfBeam();
  poly(g,[R([0,-hb,BEAM_Z0]),R([0,-hb,BEAM_Z1]),R([0,hb,BEAM_Z1]),R([0,hb,BEAM_Z0])],'#2a333f','#8aa0b8',1.3);
  // 轮毂 (圆柱轴沿 X: 主视见圆 ØhubD) + 螺栓圈
  const c=F.xy(0,0), rh=HR*F.s;
  g.beginPath(); g.arc(c[0],c[1],rh,0,7); g.fillStyle='#2a3644'; g.fill();
  g.strokeStyle='#8aa0b8'; g.lineWidth=1.4; g.stroke();
  const nb=Math.max(2,Math.round(S.boltN));
  for(let i=0;i<nb;i++){
    const a=2*Math.PI*i/nb+Math.PI/nb;
    const p=F.xy((S.boltPCD/2)*Math.cos(a),(S.boltPCD/2)*Math.sin(a));
    g.beginPath(); g.arc(p[0],p[1],Math.max(2,3.6*F.s),0,7);
    g.fillStyle='#8f9aa8'; g.fill(); g.strokeStyle='#4b5563'; g.lineWidth=1; g.stroke();
  }
  // 中心线
  centerline(g,A(0,70),A(0,-90));
  centerline(g,A(-(hb+16),0),A(hb+16,0));
  // 信息块 (画布固定位置; 随 θ 旋转后仍正确读数)
  g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.lineWidth=3.5; g.strokeStyle='rgba(255,255,255,.95)';
  const L1='开档 '+S.gap+' · 指宽 '+S.tineW+' · 指长 '+S.tineL+' · 横梁 '+Math.round(2*hb)+'×'+S.beamT;
  const L2='轴毂 φ'+S.hubD+'×'+S.hubL+' · '+nb+'×M6@PCD'+S.boltPCD+' · 夹持板 '+S.clampW+'×'+S.clampL+'×'+S.clampT;
  g.strokeText(L1,12,42); g.fillStyle='#334155'; g.fillText(L1,12,42);
  g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText(L2,12,58); g.fillStyle='#334155'; g.fillText(L2,12,58);
  note(g,12,h-26,'主视(从 −X 看): 每指=内银条'+S.stripW+'+同步带'+S.beltW+'+外银条'+S.stripW+' · 外条 '+S.screwN+'×M4');
  note(g,12,h-8,'示意尺寸(原图无标注) · 绕 X 翻转 θ='+Math.round(S.theta)+'° · 电机输出端驱动');
}
/* ═════════ 侧视: X–Z (从 −Y 看) ═════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const F=mkFit(V.Sd,allCorners(),w,h,{l:112,r:110,t:58,b:104});
  const A=(x,z)=>F.xy(x,z);
  // 轮毂 (轴沿 X) → 矩形
  const hx=S.hubL/2;
  poly(g,[A(-hx,-HR),A(hx,-HR),A(hx,HR),A(-hx,HR)],'#2a3644','#8aa0b8',1.3);
  projHull(g,F,clampBox(),'#cfd6dd','#5b6b7c',1.2);
  projHull(g,F,beamBox(),'#2a333f','#8aa0b8',1.2);
  projHull(g,F,tineBox(1),'#c8d0d8','#5b6b7c',1.2);
  projHull(g,F,tineBox(-1),'#bcc4cd','#5b6b7c',1.2);
  centerline(g,A(-90,0),A(60,0));
  // 翻转弧
  const O=F.xy(0,0), R0=Math.max(46,Math.min(w,h)*0.16);
  g.strokeStyle='rgba(11,127,139,.8)'; g.lineWidth=1.3;
  g.beginPath(); g.arc(O[0],O[1],R0,Math.PI*0.72,Math.PI*0.28,true); g.stroke();
  lbl(g,O[0]+8,O[1]-R0-8,'绕 X 翻转 θ='+Math.round(S.theta)+'°','#0b7f8b','left');
  dimH(g,A(-hx-S.clampT,0)[0],A(hx,0)[0],h-58,'夹持板 '+S.clampT+' + 毂 '+S.hubL);
  dimV(g,A(0,-HR)[1],A(0,HR)[1],A(-hx-S.clampT,0)[0]-24,'φ'+S.hubD,-1);
  note(g,12,h-26,'侧视(−Y 看): 轮毂沿 X · 夹持板接电机 · 长指在 Y–Z 面翻转');
  note(g,12,h-8,'示意尺寸 · 当前 θ='+Math.round(S.theta)+'°');
}
/* ═════════ 俯视: X–Y (从 +Z 看) ═════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const F=mkFit(V.Tp,allCorners(),w,h,{l:112,r:100,t:54,b:100});
  const A=(x,y)=>F.xy(x,y);
  const hx=S.hubL/2;
  poly(g,[A(-hx,-HR),A(hx,-HR),A(hx,HR),A(-hx,HR)],'#2a3644','#8aa0b8',1.3);
  projHull(g,F,clampBox(),'#cfd6dd','#5b6b7c',1.2);
  projHull(g,F,beamBox(),'#2a333f','#8aa0b8',1.2);
  projHull(g,F,tineBox(1),'#c8d0d8','#5b6b7c',1.2);
  projHull(g,F,tineBox(-1),'#bcc4cd','#5b6b7c',1.2);
  centerline(g,A(-90,0),A(60,0));
  lbl(g,A(hx+S.clampT,0)[0]+8,A(0,0)[1]-10,'夹持板(接电机)','#334155','left');
  lbl(g,A(hx,0)[0]+8,A(0,0)[1]+14,'轴毂 φ'+S.hubD,'#334155','left');
  // 开档: 仅当 θ≈0/180 (未翻转) 时画真值尺寸; 翻转后投影长度会变, 改写在注释里
  const th=S.theta%180;
  if(th<0.5||th>179.5){
    const p1=F.P(rotX([0,-S.gap/2,TINE_Z0])), p2=F.P(rotX([0,S.gap/2,TINE_Z0]));
    dimV(g,Math.min(p1[1],p2[1]),Math.max(p1[1],p2[1]),(p1[0]+p2[0])/2,'开档 '+S.gap,-1);
  }
  note(g,12,h-26,'俯视(+Z): X 右 / Y 上 · θ=0 叉子竖直朝下, 只见截面对开档');
  note(g,12,h-8,'尺寸按照片比例估算(示意) · 开档 '+S.gap+'mm · θ='+Math.round(S.theta)+'°');
}
/* ═════════ 轴测 ═════════ */
function drawIso(){
  const {g,w,h}=setup('cIs');
  const F=mkFit(V.Is,allCorners(),w,h,{l:70,r:66,t:44,b:86});
  // 轮毂圆柱 (沿 X)
  const ring=(x,r,n)=>{const o=[];for(let i=0;i<n;i++){const a=2*Math.PI*i/n;
    o.push(rotX([x,r*Math.cos(a),r*Math.sin(a)]));}return o;};
  const hx=S.hubL/2, A0=ring(hx,HR,32), B0=ring(-hx,HR,32);
  poly(g,_hull([...A0,...B0].map(p=>F.P(p))),'#2a3644','#8aa0b8',1.3);
  poly(g,A0.map(p=>F.P(p)),'#3f4d5c','#8aa0b8',1.2);
  projHull(g,F,clampBox(),'#cfd6dd','#5b6b7c',1.2);
  projHull(g,F,beamBox(),'#2a333f','#8aa0b8',1.2);
  projHull(g,F,tineBox(1),'#c8d0d8','#5b6b7c',1.2);
  projHull(g,F,tineBox(-1),'#9aa4ae','#5b6b7c',1.2);
  const tip=F.P(rotX([0,-halfBeam()*0.85,TINE_Z0-10]));
  lbl(g,tip[0]+8,tip[1]+14,'长指 '+S.tineL+'×'+S.tineW+'×'+S.tineT+' ×2','#334155','left');
  const hb=F.P(rotX([hx,0,0]));
  lbl(g,hb[0]+10,hb[1]-12,'轴毂 φ'+S.hubD+' / 夹持板','#334155','left');
  note(g,10,h-26,'轴测30° · 双长指(银条+带)×2 + 横梁 + 轴毂/夹持板');
  note(g,10,h-8,'示意尺寸 · 原图无标注 · θ='+Math.round(S.theta)+'°');
}
/* ── 发布 / 绑定 / 整图 ── */
function publish(id){
  const cv=document.getElementById(id), im=document.getElementById('i'+id.slice(1));
  if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
}
const DRAW={cFr:drawFront,cSd:drawSide,cTp:drawTop,cIs:drawIso};
function redrawAll(){
  Object.keys(DRAW).forEach(id=>{
    const host=document.getElementById(id).parentElement;
    if(host.clientWidth>40&&host.clientHeight>40){ DRAW[id](); publish(id); }
  });
}
function bind(id,fn){const cv=document.getElementById(id);if(!cv)return;
  const host=cv.parentElement;
  const run=()=>{ if(host.clientWidth>40&&host.clientHeight>40){ fn(); publish(id); } };
  if('ResizeObserver' in window) new ResizeObserver(run).observe(host);
  addEventListener('resize',run);
  requestAnimationFrame(run); setTimeout(run,150); setTimeout(run,600);}
function composite(){
  const ids=['cFr','cSd','cTp','cIs'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas'); cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+44;
  const g=cv.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('长叉夹爪 (翻转电机驱动) 三视图 · 长指 '+S.tineL+'×'+S.tineW+'×'+S.tineT+' ×2 · 开档 '+S.gap+' · θ='+Math.round(S.theta)+'°', pad, 32);
  const pos=[[pad,44+pad],[pad+cw+pad,44+pad],[pad,44+pad+ch+pad],[pad+cw+pad,44+pad+ch+pad]];
  ids.forEach((id,i)=>{ try{ g.drawImage(ws[i],pos[i][0],pos[i][1],cw,ch); }catch(e){} });
  try{ const u=cv.toDataURL('image/png'); const a=document.createElement('a'); a.href=u; a.download='forkgripper_3view.png'; a.click(); }catch(e){}
}
function setTheta(v){
  S.theta=Math.max(0,Math.min(180,+v||0));
  const el=document.getElementById('vTh'); if(el) el.textContent=Math.round(S.theta);
  const sl=document.getElementById('th'); if(sl) sl.value=S.theta;
  redrawAll();
}
function setGap(v){
  S.gap=Math.max(40,Math.min(150,+v||90));
  const el=document.getElementById('vGap'); if(el) el.textContent=Math.round(S.gap);
  const sl=document.getElementById('gp'); if(sl) sl.value=S.gap;
  const vg=document.getElementById('vG'); if(vg) vg.textContent=Math.round(S.gap);
  redrawAll();
}
addEventListener('load',()=>{
  setTimeout(()=>{try{bCopy.onclick=composite;}catch(e){}},300);
  try{ thEl.oninput=()=>setTheta(thEl.value); }catch(e){}
  try{ gEl.oninput=()=>setGap(gEl.value); }catch(e){}
  try{ bPhoto.onclick=()=>{const w0=document.getElementById('photoWrap');
    w0.style.display=(w0.style.display==='flex')?'none':'flex';}; }catch(e){}
  try{ document.getElementById('photoWrap').onclick=function(){ this.style.display='none'; }; }catch(e){}
});
bind('cFr',drawFront); bind('cSd',drawSide); bind('cTp',drawTop); bind('cIs',drawIso);
window.__FM={S,DRAW,setTheta,setGap,redrawAll,publish,allCorners,TINE_Z0,TINE_Z1};
</script>
</body></html>
"""

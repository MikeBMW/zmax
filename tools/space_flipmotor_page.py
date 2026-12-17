#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/flipmotor 页面 — 翻转电机 (旋转执行器 + 翻转拨片) 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-17): 「/home/ubuntu/Documents 翻转电机.jpg 这个翻转电机, 你能看到么?
在 space 路径里, 建立一个翻转电机的三视图」

⚠ 真源口径: 给定资料是一张现场照片 (/home/ubuntu/Documents/翻转电机.jpg), 上面**没有任何尺寸标注/型号铭牌尺寸**。
   照片可辨认的结构 (按轴向从左到右, 照片中电机轴水平):
     ① 尾部黑色圆柱端盖 (贴白标 "JL-JC-400", 尾部带航插)  →
     ② 银色接缝环 →
     ③ 带横向散热筋的主筒体 (贴 "EPA5" 标签)            →
     ④ 大安装法兰环 (带一圈螺栓)                       →
     ⑤ 方形前端座 (4 角沉孔 + 中部 2 孔)                →
     ⑥ 黑色输出轴 + 轴套 (深色方毂)                      →
     ⑦ 银色扁平翻转拨片 (带 2 孔, 随轴绕 X 翻转)
   因此下列尺寸是**按照片比例估算的示意口径**(标称值), 不是厂家图纸尺寸; 页面/JSON 显式标注
   "尺寸按照片比例估算(示意, 无标注)"。需要真实尺寸时用 URL 参数覆盖 (见 SPEC) 并接现场实测。
"""

SPEC = {
    "name": "翻转电机 (集成伺服旋转执行器 + 翻转拨片)",
    "src": "/home/ubuntu/Documents/翻转电机.jpg (现场照片, 无尺寸标注 → 几何为按照片比例估算的示意口径)",
    "note": "轴沿 X; 尾盖 Ø118×38 → 接缝环 Ø124×8 → 主筒体 Ø120×150(3 道筋 Ø126) → 法兰 Ø162×16 "
            "(6×M8 @PCD140) → 方座 124×124×36 (4×Ø10 角孔 + 2×Ø8) → 输出轴 Ø26×62 + 毂 Ø44×14 → "
            "翻转拨片 100×44×6 (2×Ø7 孔 @r64/92) 绕 X 翻转 θ=0..180°。尺寸按照片比例估算(示意)。",
    # ── 标称尺寸 (mm, 按照片比例估算) ──
    "bodyD": 120.0, "bodyL": 150.0,        # 主筒体
    "rearL": 38.0, "rearD": 118.0,         # 尾部端盖
    "ringL": 8.0, "ringD": 124.0,          # 银色接缝环
    "ribD": 126.0,                         # 散热筋外径 (3 道)
    "flangeD": 162.0, "flangeH": 16.0,     # 大安装法兰
    "flangeBoltN": 6.0, "flangePCD": 140.0,
    "sqW": 124.0, "sqL": 36.0,             # 方形前端座
    "shaftD": 26.0, "shaftL": 62.0,        # 输出轴
    "hubD": 44.0, "hubL": 14.0,            # 轴毂
    "armLen": 100.0, "armW": 44.0, "armT": 6.0, "armR0": 18.0,
    "armHoleR1": 64.0, "armHoleR2": 92.0,
    "connD": 26.0, "connL": 18.0,          # 尾部航插 (示意)
    "theta": 0.0,                          # 翻转角 (绕 X, 0..180°)
}

FM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/flipmotor · 翻转电机 三视图</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --steel:#2a333f;--steel2:#3f4d5c;--edge:#7d8ea1;--ink:#0f151b;--silver:#c8d0d8}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
 .sl{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--dim)}
 input[type=range]{width:170px;accent-color:var(--cy)}
 .wrap{display:grid;grid-template-columns:1fr 1fr .96fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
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
  <h1>space/flipmotor · 翻转电机 (集成伺服 + 翻转拨片)</h1>
  <span class="tag">筒体 φ<span class="val" id="vB"></span>×<span class="val" id="vBL"></span> · 法兰 φ<span class="val" id="vF"></span> (6×M8 @PCD<span class="val" id="vP"></span>) · 方座 <span class="val" id="vQ"></span>×<span class="val" id="vQ"></span> · 轴 φ<span class="val" id="vS"></span> · 拨片 <span class="val" id="vA"></span>×<span class="val" id="vAW"></span></span>
  <span class="sl">翻转角 θ <input type="range" id="th" min="0" max="180" step="1" value="0"><span class="val" id="vTh">0</span>°</span>
  <button class="btn" id="bPhoto" title="对照原始照片 /home/ubuntu/Documents/翻转电机.jpg">📷 对照照片</button>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (从 −Y 看) · X–Z</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>左视图 (从 +X 看) · Y–Z · 输出轴面向观察者</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p"><h2>俯视图 (从 +Z 看) · X–Y</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<div id="photoWrap"><span>点任意处关闭 · 原图 /home/ubuntu/Documents/翻转电机.jpg</span><img src="/space/flipmotor/photo" alt="翻转电机照片"></div>
<script>
const Q=new URLSearchParams(location.search);
const S={bodyD:120,bodyL:150,rearL:38,rearD:118,ringL:8,ringD:124,ribD:126,
         flangeD:162,flangeH:16,flangeBoltN:6,flangePCD:140,
         sqW:124,sqL:36,shaftD:26,shaftL:62,hubD:44,hubL:14,
         armLen:100,armW:44,armT:6,armR0:18,armHoleR1:64,armHoleR2:92,
         connD:26,connL:18,theta:0};
["bodyD","bodyL","rearL","rearD","ringL","ringD","ribD","flangeD","flangeH","flangeBoltN","flangePCD",
 "sqW","sqL","shaftD","shaftL","hubD","hubL","armLen","armW","armT","armR0","armHoleR1","armHoleR2",
 "connD","connL","theta"].forEach(k=>{const v=parseFloat(Q.get(k)); if(isFinite(v)) S[k]=v;});
const thEl=document.getElementById('th'); if(thEl && isFinite(S.theta)) thEl.value=Math.max(0,Math.min(180,S.theta));
document.getElementById('vB').textContent=S.bodyD; document.getElementById('vBL').textContent=S.bodyL;
document.getElementById('vF').textContent=S.flangeD; document.getElementById('vP').textContent=S.flangePCD;
document.getElementById('vQ').textContent=S.sqW; document.getElementById('vS').textContent=S.shaftD;
document.getElementById('vA').textContent=S.armLen; document.getElementById('vAW').textContent=S.armW;
document.getElementById('vTh').textContent=Math.round(S.theta);

const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
/* ── 轴向布局 (x=0 尾部端面, +X 朝输出轴) ── */
const xRear0=0, xRear1=S.rearL;
const xRing0=xRear1, xRing1=xRing0+S.ringL;
const xBody0=xRing1, xBody1=xBody0+S.bodyL;
const xRibs=[xBody0+8,xBody0+38,xBody0+68], ribT=4;
const xFl0=xBody1, xFl1=xFl0+S.flangeH;
const xSq0=xFl1, xSq1=xSq0+S.sqL;
const xSh0=xSq1, xSh1=xSh0+S.shaftL;
const xHub0=xSh0+14, xHub1=xHub0+S.hubL;
const xArm0=xHub1, xArm1=xArm0+S.armT;
const LEN=xSh1;                                 // 总长
const CNS={r:S.connD/2, y:0, z:-(S.rearD/2-26)};  // 尾部航插 (示意, 尾部偏下)
/* ── 翻转角 θ: 拨片绕 X 转 (θ=0 → 径向 −Z 向下) ── */
function armFrame(){
  const t=S.theta*Math.PI/180;
  return {u:[0,Math.sin(t),-Math.cos(t)], w:[0,Math.cos(t),Math.sin(t)]};
}
function armCorners(){
  const {u,w}=armFrame(), s0=S.armR0, s1=S.armR0+S.armLen, hw=S.armW/2, out=[];
  [xArm0,xArm1].forEach(x=>[s0,s1].forEach(s=>[-hw,hw].forEach(t=>{
    out.push([x, s*u[1]+t*w[1], s*u[2]+t*w[2]]);
  })));
  return out;
}
function allPts(){
  const P=[[xRear0,0,S.rearD/2],[xRear1,0,S.rearD/2],
           [xRing0,0,S.ringD/2],[xRing1,0,S.ringD/2],
           [xBody0,0,S.bodyD/2],[xBody1,0,S.bodyD/2],
           [xBody0,0,-S.bodyD/2],[xBody1,0,-S.bodyD/2],
           [xFl0,0,S.flangeD/2],[xFl1,0,S.flangeD/2],
           [xFl0,0,-S.flangeD/2],[xFl1,0,-S.flangeD/2],
           [xSq0,S.sqW/2,S.sqW/2],[xSq1,-S.sqW/2,-S.sqW/2],
           [xSh0,0,S.shaftD/2],[xSh1,0,-S.shaftD/2],
           [xArm0,0,0],[xArm1,0,0],
           [xRear0,CNS.y+S.connD/2,CNS.z],[xRear0,CNS.y,CNS.z+S.connD/2],
           [xRear0-S.connL,CNS.y,CNS.z]];
  return P.concat(armCorners());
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
function ringYZ(x,r,n){
  const o=[]; for(let i=0;i<(n||36);i++){const a=2*Math.PI*i/(n||36);
    o.push([x,r*Math.cos(a),r*Math.sin(a)]);} return o;
}
/* 视图: P=投影[u,v(向上)], d=离观察者距离(近大) */
const V={
  Fr:{P:p=>[p[0],p[2]], d:p=>p[1]},        // 从 −Y 看: X 右 / Z 上
  Sd:{P:p=>[p[1],p[2]], d:p=>p[0]},        // 从 +X 看: Y 右 / Z 上
  Tp:{P:p=>[p[0],p[1]], d:p=>-p[2]},       // 从 +Z 看: X 右 / Y 上
  Is:{P:p=>[(p[0]-p[1])*Math.cos(Math.PI/6), p[2]-(p[0]+p[1])*Math.sin(Math.PI/6)], d:p=>-(p[0]+p[1]+p[2])}
};
function mkFit(view,pts,w,h,pad){
  const uv=pts.map(view.P);
  const u0=Math.min(...uv.map(q=>q[0])), u1=Math.max(...uv.map(q=>q[0]));
  const v0=Math.min(...uv.map(q=>q[1])), v1=Math.max(...uv.map(q=>q[1]));
  const s=Math.min((w-pad.l-pad.r)/Math.max(1e-6,u1-u0),(h-pad.t-pad.b)/Math.max(1e-6,v1-v0));
  const ox=pad.l+(w-pad.l-pad.r-(u1-u0)*s)/2-u0*s;
  const oy=pad.t+(h-pad.t-pad.b-(v1-v0)*s)/2+v1*s;
  return {s, u0,u1,v0,v1,
    P:p=>{const q=view.P(p);return [ox+q[0]*s, oy-q[1]*s];},
    xy:(u,v)=>[ox+u*s, oy-v*s]};
}
function centerline(g,a,b,color){
  g.save(); g.setLineDash([10,3,2,3]); g.strokeStyle=color||'#94a3b8'; g.lineWidth=0.9;
  g.beginPath(); g.moveTo(a[0],a[1]); g.lineTo(b[0],b[1]); g.stroke(); g.restore();
}
/* 主视/俯视共用的横向矩形件: 给定 [x0,x1] 与半高/半宽 r, 沿轴画 rect */
const PARTS=[
  {x0:xRear0,x1:xRear1,r:S.rearD/2,fill:'#1d2733',stroke:'#8aa0b8'},
  {x0:xRing0,x1:xRing1,r:S.ringD/2,fill:'#cfd6dd',stroke:'#8aa0b8'},
  {x0:xBody0,x1:xBody1,r:S.bodyD/2,fill:'#232f3c',stroke:'#8aa0b8'},
  {x0:xFl0,x1:xFl1,r:S.flangeD/2,fill:'#2a3644',stroke:'#8aa0b8'}
];
const RIBSPARTS=xRibs.map(x=>[{x0:x,x1:x+ribT,r:S.ribD/2,fill:'#3f4d5c',stroke:'#8aa0b8'}]);
/* ═════════════════ 主视: X–Z (从 −Y 看) ═════════════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad={l:128,r:70,t:56,b:104};
  const F=mkFit(V.Fr,allPts(),w,h,pad);
  const A=(x,z)=>F.xy(x,z);
  const z0=A(0,0)[1];
  // 主筒体 / 尾盖 / 环 / 筋
  PARTS.forEach(p=>poly(g,[[p.x0,-p.r],[p.x1,-p.r],[p.x1,p.r],[p.x0,p.r]].map(([x,z])=>A(x,z)),p.fill,p.stroke,1.2));
  RIBSPARTS.flat().forEach(p=>poly(g,[[p.x0,-p.r],[p.x1,-p.r],[p.x1,p.r],[p.x0,p.r]].map(([x,z])=>A(x,z)),p.fill,p.stroke,1));
  // 航插 (尾部)
  poly(g,[[xRear0-S.connL,CNS.z-CNS.r],[xRear0,CNS.z-CNS.r],[xRear0,CNS.z+CNS.r],[xRear0-S.connL,CNS.z+CNS.r]].map(([x,z])=>A(x,z)),'#1d2733','#8aa0b8',1);
  // 方形前端座
  const sq=S.sqW/2;
  poly(g,[[xSq0,-sq],[xSq1,-sq],[xSq1,sq],[xSq0,sq]].map(([x,z])=>A(x,z)),'#1b2430','#8aa0b8',1.2);
  // 输出轴 / 毂
  poly(g,[[xSh0,-S.shaftD/2],[xSh1,-S.shaftD/2],[xSh1,S.shaftD/2],[xSh0,S.shaftD/2]].map(([x,z])=>A(x,z)),'#202a35','#8aa0b8',1.2);
  poly(g,[[xHub0,-S.hubD/2],[xHub1,-S.hubD/2],[xHub1,S.hubD/2],[xHub0,S.hubD/2]].map(([x,z])=>A(x,z)),'#151d26','#8aa0b8',1.2);
  // 拨片 (投影 8 角点凸包)
  poly(g,_hull(armCorners().map(p=>A(p[0],p[2]))),'#cbd3db','#5b6b7c',1.4);
  // 轴线
  centerline(g,A(-26,0),A(LEN+22,0));
  // 标注
  lbl(g,A(4,S.rearD/2)[0],A(0,S.rearD/2)[1]-12,'尾盖 φ'+S.rearD+'×'+S.rearL,'#334155','left');
  lbl(g,A(xBody0+6,S.bodyD/2)[0],A(0,S.bodyD/2)[1]-30,'主筒体 φ'+S.bodyD+'×'+S.bodyL+' (EPA5)','#334155','left');
  lbl(g,A(xSq0-6,-sq)[0],A(0,-sq)[1]+20,'方座 '+S.sqW+'×'+S.sqW+'×'+S.sqL,'#334155','right');
  lbl(g,A(xSh0+4,S.shaftD/2)[0],A(0,S.shaftD/2)[1]-12,'轴 φ'+S.shaftD+' 毂 φ'+S.hubD,'#334155','left');
  const tipF=armCorners().reduce((m,p)=>p[2]<m[2]?p:m,[0,0,1e9]);
  lbl(g,A(xArm1+8,tipF[2])[0],A(xArm1,tipF[2])[1],'拨片 θ='+Math.round(S.theta)+'°','#0b7f8b','left','middle');
  dimH(g,A(0,0)[0],A(LEN,0)[0],h-56,'总长 '+Math.round(LEN)+' (x=0 尾端 → 轴端)');
  dimV(g,A(0,-S.bodyD/2)[1],A(0,S.bodyD/2)[1],A(0,0)[0]-46,'φ'+S.bodyD,-1);
  dimV(g,A(0,-S.flangeD/2)[1],A(0,S.flangeD/2)[1],A(LEN,0)[0]+34,'φ'+S.flangeD,1);
  note(g,12,h-26,'主视: 尾盖→环→筒体(3筋)→法兰→方座→轴/毂→拨片');
  note(g,12,h-8,'尺寸按照片比例估算(示意) · 拨片 '+S.armLen+'×'+S.armW+'×'+S.armT+' · θ='+Math.round(S.theta)+'°');
}
/* ═════════════════ 左视: Y–Z (从 +X 看) ═════════════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad={l:118,r:132,t:64,b:100};
  const F=mkFit(V.Sd,allPts(),w,h,pad);
  const A=(y,z)=>F.xy(y,z);
  const O=A(0,0);
  function circ(r,fill,stroke,lw){
    g.beginPath(); g.arc(O[0],O[1],r*F.s,0,7);
    if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}
  }
  // 远端 → 近端: 尾盖 / 环 / 筒体+筋 / 法兰 / 方座 / 毂 / 轴 / 拨片
  circ(S.rearD/2,'#1d2733','#8aa0b8',1.2);
  circ(S.ringD/2,'#cfd6dd','#8aa0b8',1);
  circ(S.bodyD/2,'#232f3c','#8aa0b8',1.2);
  circ(S.ribD/2,'#3f4d5c','#8aa0b8',0.9);
  circ(S.bodyD/2,'#232f3c','#8aa0b8',1.2);
  circ(S.flangeD/2,'#2a3644','#8aa0b8',1.3);
  // 法兰螺栓圈 (PCD)
  const nb=Math.round(S.flangeBoltN);
  for(let i=0;i<nb;i++){
    const a=2*Math.PI*i/nb+Math.PI/nb;
    const p=A((S.flangePCD/2)*Math.cos(a),(S.flangePCD/2)*Math.sin(a));
    g.beginPath(); g.arc(p[0],p[1],Math.max(2,4.2*F.s),0,7);
    g.fillStyle='#8f9aa8'; g.fill(); g.strokeStyle='#4b5563'; g.lineWidth=1; g.stroke();
  }
  // 方座
  const sq=S.sqW/2;
  poly(g,[[-sq,-sq],[sq,-sq],[sq,sq],[-sq,sq]].map(([y,z])=>A(y,z)),'#1b2430','#8aa0b8',1.3);
  // 方座面孔: 4×Ø10 角孔 + 2×Ø8 中孔
  [[-47,-47],[47,-47],[47,47],[-47,47]].forEach(([y,z])=>{
    const p=A(y,z); g.beginPath(); g.arc(p[0],p[1],Math.max(2,5*F.s),0,7);
    g.fillStyle='#0f151b'; g.fill(); g.strokeStyle='#8aa0b8'; g.lineWidth=1; g.stroke();});
  [[0,-30],[0,30]].forEach(([y,z])=>{
    const p=A(y,z); g.beginPath(); g.arc(p[0],p[1],Math.max(1.5,4*F.s),0,7);
    g.fillStyle='#0f151b'; g.fill(); g.strokeStyle='#8aa0b8'; g.lineWidth=1; g.stroke();});
  // 毂 / 轴
  circ(S.hubD/2,'#151d26','#8aa0b8',1.2);
  circ(S.shaftD/2,'#202a35','#8aa0b8',1.2);
  // 拨片 (投影 8 角点凸包) + 2 孔
  const ac=armCorners();
  poly(g,_hull(ac.map(p=>A(p[1],p[2]))),'#cbd3db','#5b6b7c',1.5);
  const {u,w:wt}=armFrame();
  [S.armHoleR1,S.armHoleR2].forEach(r=>{
    const p=A(r*u[1],r*u[2]);
    g.beginPath(); g.arc(p[0],p[1],Math.max(1.8,3.5*F.s),0,7);
    g.fillStyle='#8b98a6'; g.fill(); g.strokeStyle='#5b6b7c'; g.lineWidth=1; g.stroke();
  });
  // 中心线
  centerline(g,A(-S.flangeD/2-16,0),A(S.flangeD/2+16,0));
  centerline(g,A(0,-S.flangeD/2-8),A(0,S.flangeD/2+8));
  // 翻转弧箭头
  const R0=(S.flangeD/2+26)*F.s;
  g.strokeStyle='rgba(11,127,139,.8)'; g.lineWidth=1.3; g.beginPath();
  g.arc(O[0],O[1],R0,Math.PI*0.5,Math.PI*1.42,false); g.stroke();
  arrow(g,O[0]+R0*Math.cos(Math.PI*1.42+0.06),O[1]+R0*Math.sin(Math.PI*1.42+0.06),
        O[0]+R0*Math.cos(Math.PI*1.42-0.06),O[1]+R0*Math.sin(Math.PI*1.42-0.06));
  lbl(g,O[0]+R0*0.72,O[1]-R0*0.82,'绕 X 翻转 θ','#0b7f8b','left');
  // 引出标注
  const P1=A(-S.flangeD/2*0.82,S.flangeD/2*0.57);
  leader(g,P1[0],P1[1],w-134,P1[1]);
  lbl(g,w-130,P1[1]+4,'法兰 φ'+S.flangeD+' · '+nb+'×M8','#334155','left');
  lbl(g,w-130,P1[1]+20,'PCD '+S.flangePCD,'#334155','left');
  const P2=A(S.sqW/2*0.82,S.sqW/2*0.55);
  leader(g,P2[0],P2[1],w-134,P2[1]);
  lbl(g,w-130,P2[1]+4,'方座 '+S.sqW+'×'+S.sqW,'#334155','left');
  lbl(g,w-130,P2[1]+20,'4×Ø10 + 2×Ø8','#334155','left');
  const P3=A(S.shaftD/2*0.7,S.shaftD/2*0.7);
  leader(g,P3[0],P3[1],w-134,P3[1]+86);
  lbl(g,w-130,P3[1]+90,'轴 φ'+S.shaftD+' · 毂 φ'+S.hubD,'#334155','left');
  const P4=A(u[1]*S.armHoleR2*0.2-20,u[2]*S.armHoleR2);
  leader(g,P4[0],P4[1],w-134,P4[1]+50);
  lbl(g,w-130,P4[1]+54,'拨片 '+S.armLen+'×'+S.armW+'×'+S.armT,'#334155','left');
  dimH(g,A(-S.flangeD/2,0)[0],A(S.flangeD/2,0)[0],h-58,'法兰 φ'+S.flangeD);
  dimV(g,A(0,-S.flangeD/2)[1],A(0,S.flangeD/2)[1],A(-S.flangeD/2,0)[0]-26,'φ'+S.flangeD,-1);
  note(g,12,h-26,'左视(+X 看) · 拨片绕 X 翻转 θ='+Math.round(S.theta)+'° (0°→−Z)');
  note(g,12,h-8,'尺寸按照片比例估算(示意, 原图无标注)');
}
/* ═════════════════ 俯视: X–Y (从 +Z 看) ═════════════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const pad={l:128,r:66,t:52,b:100};
  const F=mkFit(V.Tp,allPts(),w,h,pad);
  const A=(x,y)=>F.xy(x,y);
  PARTS.forEach(p=>poly(g,[[p.x0,-p.r],[p.x1,-p.r],[p.x1,p.r],[p.x0,p.r]].map(([x,y])=>A(x,y)),p.fill,p.stroke,1.2));
  RIBSPARTS.flat().forEach(p=>poly(g,[[p.x0,-p.r],[p.x1,-p.r],[p.x1,p.r],[p.x0,p.r]].map(([x,y])=>A(x,y)),p.fill,p.stroke,1));
  const sq=S.sqW/2;
  poly(g,[[xSq0,-sq],[xSq1,-sq],[xSq1,sq],[xSq0,sq]].map(([x,y])=>A(x,y)),'#1b2430','#8aa0b8',1.2);
  poly(g,[[xSh0,-S.shaftD/2],[xSh1,-S.shaftD/2],[xSh1,S.shaftD/2],[xSh0,S.shaftD/2]].map(([x,y])=>A(x,y)),'#202a35','#8aa0b8',1.2);
  poly(g,[[xHub0,-S.hubD/2],[xHub1,-S.hubD/2],[xHub1,S.hubD/2],[xHub0,S.hubD/2]].map(([x,y])=>A(x,y)),'#151d26','#8aa0b8',1.2);
  poly(g,_hull(armCorners().map(p=>A(p[0],p[1]))),'#cbd3db','#5b6b7c',1.4);
  centerline(g,A(-26,0),A(LEN+22,0));
  const yTip=armCorners().reduce((m,p)=>Math.abs(p[1])>Math.abs(m[1])?p:m,[0,0,0]);
  lbl(g,A(xFl0,0)[0]-6,A(0,-S.flangeD/2)[1]-10,'法兰 φ'+S.flangeD,'#334155','right');
  lbl(g,A(xArm1,0)[0],A(0,0)[1]+Math.max(18,Math.abs(yTip[1])*F.s+14),'拨片 θ='+Math.round(S.theta)+'°','#0b7f8b','right','middle');
  lbl(g,A(4,0)[0],A(0,S.rearD/2)[1]-10,'尾盖 φ'+S.rearD,'#334155','left');
  dimH(g,A(xSq0,0)[0],A(xSq1,0)[0],h-58,'方座 '+S.sqL);
  dimH(g,A(0,0)[0],A(LEN,0)[0],h-36,'总长 '+Math.round(LEN));
  dimV(g,A(0,-S.flangeD/2)[1],A(0,S.flangeD/2)[1],A(LEN,0)[0]+18,'φ'+S.flangeD,1);
  note(g,12,h-26,'俯视(+Z 看): X 右 / Y 上 · 拨片在 Y–Z 平面扫过');
  note(g,12,h-8,'尺寸按照片比例估算(示意) · θ='+Math.round(S.theta)+'°');
}
/* ═════════════════ 轴测 ═════════════════ */
function isoCyl(g,F,x0,x1,r,side,cap,stroke){
  const A=ringYZ(x0,r), B=ringYZ(x1,r);
  poly(g,_hull([...A,...B].map(p=>F.P(p))),side,stroke,1.2);
  poly(g,B.map(p=>F.P(p)),cap,stroke,1.2);
}
function drawIso(){
  const {g,w,h}=setup('cIs');
  const F=mkFit(V.Is,allPts(),w,h,{l:70,r:60,t:44,b:86});
  isoCyl(g,F,xRear0,xRear1,S.rearD/2,'#1d2733','#33404e','#8aa0b8');
  isoCyl(g,F,xRear0-S.connL,xRear0,CNS.r,'#161e27','#33404e','#8aa0b8');
  isoCyl(g,F,xRing0,xRing1,S.ringD/2,'#b9c2cb','#e2e8ee','#8aa0b8');
  isoCyl(g,F,xBody0,xBody1,S.bodyD/2,'#232f3c','#3f4d5c','#8aa0b8');
  xRibs.forEach(x=>isoCyl(g,F,x,x+ribT,S.ribD/2,'#3f4d5c','#556678','#8aa0b8'));
  isoCyl(g,F,xFl0,xFl1,S.flangeD/2,'#2a3644','#3f4d5c','#8aa0b8');
  // 方座 (盒子)
  const sq=S.sqW/2, P8=[[xSq0,-sq,-sq],[xSq1,-sq,-sq],[xSq1,sq,-sq],[xSq0,sq,-sq],
                        [xSq0,-sq,sq],[xSq1,-sq,sq],[xSq1,sq,sq],[xSq0,sq,sq]];
  poly(g,_hull(P8.map(p=>F.P(p))),'#1b2430','#8aa0b8',1.2);
  poly(g,[5,6,7,4].map(k=>F.P(P8[k])),'#33404e','#8aa0b8',1.2);
  isoCyl(g,F,xHub0,xHub1,S.hubD/2,'#151d26','#33404e','#8aa0b8');
  isoCyl(g,F,xSh0,xSh1,S.shaftD/2,'#202a35','#3f4d5c','#8aa0b8');
  // 拨片 (盒子)
  const ac=armCorners();
  poly(g,_hull(ac.map(p=>F.P(p))),'#cbd3db','#5b6b7c',1.4);
  const L=F.P(armCorners()[4]);
  lbl(g,L[0]+8,L[1]+18,'拨片 θ='+Math.round(S.theta)+'°','#0b7f8b','left');
  lbl(g,F.P([xRear1+20,S.bodyD/2,0])[0],F.P([xRear1+20,S.bodyD/2,0])[1]-10,'EPA5 筒体 φ'+S.bodyD,'#334155','left');
  lbl(g,F.P([0,0,-S.flangeD/2])[0]-10,F.P([0,0,-S.flangeD/2])[1]+16,'法兰 φ'+S.flangeD,'#334155','right');
  note(g,10,h-26,'轴测 30° · 尾盖/环/筒体/法兰/方座/轴毂/拨片');
  note(g,10,h-8,'尺寸按照片比例估算(示意) · 原图无标注');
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
  g.fillText('翻转电机 三视图 · 筒体 φ'+S.bodyD+'×'+S.bodyL+' · 法兰 φ'+S.flangeD+' · 方座 '+S.sqW+' · 拨片 '+S.armLen+'×'+S.armW+' θ='+Math.round(S.theta)+'°', pad, 32);
  const pos=[[pad,44+pad],[pad+cw+pad,44+pad],[pad,44+pad+ch+pad],[pad+cw+pad,44+pad+ch+pad]];
  ids.forEach((id,i)=>{ try{ g.drawImage(ws[i],pos[i][0],pos[i][1],cw,ch); }catch(e){} });
  try{ const u=cv.toDataURL('image/png'); const a=document.createElement('a'); a.href=u; a.download='flipmotor_3view.png'; a.click(); }catch(e){}
}
function setTheta(v){
  S.theta=Math.max(0,Math.min(180,+v||0));
  const el=document.getElementById('vTh'); if(el) el.textContent=Math.round(S.theta);
  const sl=document.getElementById('th'); if(sl) sl.value=S.theta;
  redrawAll();
}
addEventListener('load',()=>{
  setTimeout(()=>{try{bCopy.onclick=composite;}catch(e){}},300);
  try{ thEl.oninput=()=>setTheta(thEl.value); }catch(e){}
  try{ bPhoto.onclick=()=>{const w0=document.getElementById('photoWrap');
    w0.style.display=(w0.style.display==='flex')?'none':'flex';}; }catch(e){}
  try{ document.getElementById('photoWrap').onclick=function(){ this.style.display='none'; }; }catch(e){}
});
bind('cFr',drawFront); bind('cSd',drawSide); bind('cTp',drawTop); bind('cIs',drawIso);
window.__FM={S,DRAW,setTheta,redrawAll,publish,LEN,armCorners};
</script>
</body></html>
"""

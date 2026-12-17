#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/camring 页面 — 环形前后相机 (φ200 相机安装环 + 前/后双视相机) 三视图 + 轴测 (端口 8888)

对应 /space/tray/scene 里黑色机器人顶视相机立柱上方的 cam_ring (2026-12-17):
  · 立柱 φ140×328 + 法兰 φ189×12 (顶视相机立柱, z=0 为车顶板)
  · φ200 环形圈: OD200 / ID168 (带宽 16) / 厚 14, z 433..447
  · 两侧细长钢条 22×4×L118: 从立柱抱箍 (φ146, z 306..326) 两侧 y=±74 斜上到环底 y=±88
    抱箍每侧 2×M5 夹紧 + 环顶每侧 2×M5 压紧
  · 环 +X 前 / −X 后 各 1 只相机 90×25×25 (同 /space/topcam SPEC), 俯角 35°, 分别向前/向后看
两滑块: 俯角 tilt (0..60°) 与环外径 ringOD (160..260, ID=OD−32, 相机/钢条位置联动)。
数据口径与 /space/tray/scene scene.json 的 cam_ring 一致。
"""

SPEC = {
    "name": "环形前后相机 (φ200 相机安装环 + 前后双视相机)",
    "src": "/space/tray/scene cam_ring + /space/topcam SPEC (body 90×25×25 / tilt 35°)",
    "note": "黑色机器人顶视相机立柱 (φ140×328 + 法兰 φ189×12) 上方 φ200 环形圈 (OD200/ID168/厚14, z433..447); "
            "环 +X 前 / −X 后各 1 只相机 90×25×25 俯角 35°; 两侧钢条 22×4×L118 从立柱抱箍 φ146 (z306..326) "
            "y=±74 斜上到环底 y=±88; 抱箍每侧 2×M5 + 环顶每侧 2×M5。",
    "ringOD": 200.0, "ringID": 168.0, "ringThk": 14.0, "ringZ": 440.0,
    "colD": 140.0, "colH": 328.0, "flangeD": 189.0, "flangeH": 12.0,
    "collarR": 73.0, "collarH": 20.0, "collarZ": 316.0,
    "stripW": 22.0, "stripT": 4.0, "stripY0": 74.0, "stripY1": 88.0, "stripZ0": 316.0, "stripZ1": 433.0,
    "camW": 90.0, "camH": 25.0, "camD": 25.0, "camX": 86.0, "camTilt": 35.0,
    "baseW": 34.0, "baseL": 44.0, "baseT": 10.0,
}

CR_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/camring · 环形前后相机 (φ200 安装环) 三视图</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a}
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
 .wrap{display:grid;grid-template-columns:1fr 1fr .96fr;grid-template-rows:1.12fr .88fr;gap:10px;padding:10px;height:calc(100vh - 44px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pSd{grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/camring · 环形前后相机 (φ200 安装环)</h1>
  <span class="tag">环 OD <span class="val" id="vOD"></span> / ID <span class="val" id="vID"></span> / 厚 <span class="val" id="vTH"></span> · 相机 <span class="val" id="vCW"></span>×<span class="val" id="vCD"></span>×<span class="val" id="vCH"></span> 俯 <span class="val" id="vTL"></span>°</span>
  <span class="sl">俯角<input type="range" id="tl" min="0" max="60" step="1" value="35"><span class="val" id="vTil">35</span>°</span>
  <span class="sl">环径<input type="range" id="od" min="160" max="260" step="2" value="200"><span class="val" id="vOd">200</span></span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (从 +X 看) · Y–Z · 环正面</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>侧视图 (从 +Y 看) · X–Z · 前后相机对向</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="侧视图"></div>
  <div class="p"><h2>俯视图 (从 +Z 看) · X–Y</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={ringOD:200,ringID:168,ringThk:14,ringZ:440,
         colD:140,colH:328,flangeD:189,flangeH:12,
         collarR:73,collarH:20,collarZ:316,
         stripW:22,stripT:4,stripY0:74,stripY1:88,stripZ0:316,stripZ1:433,
         camW:90,camH:25,camD:25,camX:86,camTilt:35,
         baseW:34,baseL:44,baseT:10};
["ringOD","ringID","ringThk","ringZ","colD","colH","flangeD","flangeH","collarR","collarH","collarZ",
 "stripW","stripT","stripY0","stripY1","stripZ0","stripZ1","camW","camH","camD","camX","camTilt",
 "baseW","baseL","baseT"].forEach(k=>{const v=parseFloat(Q.get(k)); if(isFinite(v)) S[k]=v;});
/* 派生量: 环内径/相机半径/钢条上端随环径联动 (OB 宽 16 时 ID=OD-32, camX=OD/2-14, stripY1=OD/2-12) */
function syncDerived(keepID){
  if(!keepID) S.ringID=Math.max(60,S.ringOD-32);
  S.camX=S.ringOD/2-14;
  S.stripY1=S.ringOD/2-12;
}
if(!(Q.get('ringID'))) syncDerived(true);
const elTl=document.getElementById('tl'), elOd=document.getElementById('od');
if(elTl) elTl.value=S.camTilt;
if(elOd) elOd.value=S.ringOD;
[['vOD',Math.round(S.ringOD)],['vID',Math.round(S.ringID)],['vTH',S.ringThk],
 ['vCW',S.camW],['vCD',S.camD],['vCH',S.camH],['vTL',Math.round(S.camTilt)],
 ['vTil',Math.round(S.camTilt)],['vOd',Math.round(S.ringOD)]]
 .forEach(([id,v])=>{const el=document.getElementById(id); if(el) el.textContent=v;});

const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
/* ── 几何 (同 scene.json cam_ring): 原点 = 立柱底面中心 (车顶板 z=0) ── */
const RB=S.ringZ-S.ringThk/2, RT=S.ringZ+S.ringThk/2;      // 环 z 433..447
const CAMZ=RT+S.baseT;                                      // 相机组原点 z = 453
const COL={ring:'#8b98a6', ringD:'#6d7a88', steel:'#9aa8b6', dark:'#2a333f',
           cam:'#46586e', face:'#111a24', lens:'#1d4ed8', lensD:'#0b0f14',
           col:'#5f6c7b', flange:'#6a7786', coldark:'#33404d'};
const V={
  Fr:{P:p=>[p[1],p[2]]},               // 从 +X 看: Y 右 / Z 上
  Sd:{P:p=>[p[0],p[2]]},               // 从 +Y 看: X 右 / Z 上
  Tp:{P:p=>[p[0],p[1]]},               // 从 +Z 看: X 右 / Y 上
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
/* 相机: 局部 (x 前后, y 左右, z 上, 原点=底面中心 z=0)
   前相机: 绕 Y 俯 tilt; 后相机: 同样绕 Y 俯 tilt 后绕 Z 转 180° (与前相机安装完全对称, 顶部朝向仍朝上) */
function camPt(dir,p){
  const t=S.camTilt*Math.PI/180, c=Math.cos(t), s=Math.sin(t);
  let q=[p[0]*c+p[2]*s, p[1], -p[0]*s+p[2]*c];
  if(dir<0){ q=[-q[0], -q[1], q[2]]; }
  return [dir*S.camX+q[0], q[1], CAMZ+q[2]];
}
function camCorner(dir,i){
  const hx=S.camD/2, hy=S.camW/2, hz=S.camH;
  const xs=[-hx,hx], ys=[-hy,hy], zs=[0,hz];
  const x=xs[i&1], y=ys[(i>>1)&1], z=zs[(i>>2)&1];
  return camPt(dir,[x,y,z]);
}
function camBox(dir){ const out=[]; for(let i=0;i<8;i++) out.push(camCorner(dir,i)); return out; }
function camNormal(dir){ const t=S.camTilt*Math.PI/180; return dir>0?[Math.cos(t),0,-Math.sin(t)]:[-Math.cos(t),0,-Math.sin(t)]; }
function camLensPts(dir,yy,zz,r,n){
  n=n||20; const out=[], x=S.camD/2+1.6;
  for(let i=0;i<n;i++){ const a=2*Math.PI*i/n; out.push(camPt(dir,[x, yy+r*Math.cos(a), zz+r*Math.sin(a)])); }
  return out;
}
function camFaceCorner(dir,i){
  const hy=S.camW/2, hz=S.camH;
  const ys=[-hy,hy], zs=[0,hz];
  return camPt(dir,[S.camD/2+1.2, ys[i&1], zs[(i>>1)&1]]);
}
/* 钢条: x ±stripW/2, 沿 (sy*stripY0, stripZ0) → (sy*stripY1, stripZ1), 厚 stripT (垂直方向) */
function stripCorners(sy){
  const y0=sy*S.stripY0, z0=S.stripZ0, y1=sy*S.stripY1, z1=S.stripZ1;
  const dy=y1-y0, dz=z1-z0, L=Math.hypot(dy,dz);
  const ny=dz/L*S.stripT/2, nz=-dy/L*S.stripT/2;
  const hx=S.stripW/2, out=[];
  [[y0,z0],[y1,z1]].forEach(([yc,zc])=>{
    out.push([-hx, yc+ny, zc+nz], [hx, yc+ny, zc+nz], [hx, yc-ny, zc-nz], [-hx, yc-ny, zc-nz]);
  });
  return out;
}
function ringPts(r,z,n){ n=n||56; const out=[]; for(let i=0;i<n;i++){ const a=2*Math.PI*i/n; out.push([r*Math.cos(a),r*Math.sin(a),z]); } return out; }
function circPts(cx,cy,r,z,axis,n){
  n=n||44; const out=[];
  for(let i=0;i<n;i++){ const a=2*Math.PI*i/n, c=Math.cos(a)*r, s=Math.sin(a)*r;
    if(axis==='z') out.push([cx+c,cy+s,z]);
    else if(axis==='x') out.push([cx,cy+c,z+s]);
    else out.push([cx+c,cy,z+s]); }
  return out;
}
function allCorners(){
  let pts=[];
  const R=S.ringOD/2;
  pts=pts.concat(ringPts(R,RB),ringPts(R,RT),ringPts(S.ringID/2,RT));
  const fr=S.flangeD/2, cr=S.colD/2;
  [fr,cr,S.collarR].forEach(r=>{ pts=pts.concat(circPts(0,0,r,0,'z'),circPts(0,0,r,S.collarZ+S.collarH/2,'z')); });
  pts=pts.concat(circPts(0,0,cr,S.colH,'z'));
  pts.push([-cr,-cr,0],[cr,cr,0],[-cr,-cr,S.colH],[cr,cr,S.colH]);
  pts=pts.concat(stripCorners(1),stripCorners(-1));
  pts=pts.concat(camBox(1),camBox(-1));
  [-1,1].forEach(dx=>{
    const cx=dx*S.camX;
    pts.push([cx-S.baseW/2,-S.baseL/2,RT],[cx+S.baseW/2,S.baseL/2,RT],
             [cx-S.baseW/2,-S.baseL/2,CAMZ],[cx+S.baseW/2,S.baseL/2,CAMZ]);
  });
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
function centerline(g,a,b,color){
  g.save(); g.setLineDash([10,3,2,3]); g.strokeStyle=color||'#94a3b8'; g.lineWidth=0.9;
  g.beginPath(); g.moveTo(a[0],a[1]); g.lineTo(b[0],b[1]); g.stroke(); g.restore();
}
function _hull(P){
  const p=P.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const cr=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const lo=[]; for(const q of p){ while(lo.length>=2&&cr(lo[lo.length-2],lo[lo.length-1],q)<=0)lo.pop(); lo.push(q); }
  const up=[]; for(let i=p.length-1;i>=0;i--){ const q=p[i]; while(up.length>=2&&cr(up[up.length-2],up[up.length-1],q)<=0)up.pop(); up.push(q); }
  return lo.slice(0,-1).concat(up.slice(0,-1));
}
function drawHull(g,F,pts,fill,stroke,lw,dash){ poly(g,_hull(pts.map(p=>F.P(p))),fill,stroke,lw,dash); }
function drawCyl(g,F,cx,cy,r,z0,z1,sideCol,topCol,topStroke){
  const bot=circPts(cx,cy,r,z0,'z'), top=circPts(cx,cy,r,z1,'z');
  drawHull(g,F,bot.concat(top),sideCol,C('--ln'),1);
  poly(g,top.map(p=>F.P(p)),topCol,topStroke||'#64748b',1);
}
function drawAnnulusTop(g,F,R,RI,z,fill,stroke){
  const n=64, c=F.P([0,0,z]);
  g.beginPath();
  for(let i=0;i<n;i++){const a=2*Math.PI*i/n; const p=F.P([R*Math.cos(a),R*Math.sin(a),z]); i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]);}
  g.closePath();
  for(let i=n-1;i>=0;i--){const a=2*Math.PI*i/n; const p=F.P([RI*Math.cos(a),RI*Math.sin(a),z]); g.lineTo(p[0],p[1]);}
  g.closePath();
  g.fillStyle=fill; g.fill('evenodd');
  g.strokeStyle=stroke; g.lineWidth=1.2; g.stroke();
}
function drawRing(g,F){
  const R=S.ringOD/2, RI=S.ringID/2;
  const bot=ringPts(R,RB), top=ringPts(R,RT);
  drawHull(g,F,bot.concat(top),COL.ring,'#475569',1.2);
  poly(g,top.map(p=>F.P(p)),null,'#475569',1.2);
  poly(g,ringPts(RI,RT).map(p=>F.P(p)),null,'#94a3b8',1,[4,3]);
  poly(g,bot.map(p=>F.P(p)),null,'#64748b',1);
}
function drawCam(g,F,dir,viewName){
  const body=camBox(dir);
  drawHull(g,F,body,COL.cam,'#1e293b',1.2);
  // 面板 (嘴面 +X 局部面) 与镜头: 只在可见时画
  const n=camNormal(dir);
  const vis = viewName==='Fr' ? n[0]>0.15 : viewName==='Is' ? (n[0]*0.7 + n[2]*0.55 > 0.15) : false;
  if(vis){
    poly(g,[0,1,2,3].map(i=>F.P(camFaceCorner(dir,i))),COL.face,'#0f172a',1);
    [-S.camW/2+14,0,S.camW/2-14].forEach((yy,idx)=>{
      poly(g,camLensPts(dir,yy,S.camH/2,6,18).map(p=>F.P(p)),
           idx===1?COL.lens:COL.lensD,'#0f172a',0.8);
    });
  }
  // 光轴箭头: 从嘴面中心沿法向 34mm
  const fc=camPt(dir,[S.camD/2+1.6,0,S.camH/2]);
  const fe=[fc[0]+n[0]*34, fc[1], fc[2]+n[2]*34];
  const p1=F.P(fc), p2=F.P(fe);
  g.strokeStyle=C('--cy'); g.fillStyle=C('--cy'); g.lineWidth=1.4;
  arrow(g,p1[0],p1[1],p2[0],p2[1],4);
}
function drawStatic(g,F,viewName){
  // 法兰/立柱/抱箍 (轴测只画上半段, 底端画折断线)
  const isIso=(viewName==='Is'), colBot=isIso?150:S.flangeH;
  if(!isIso) drawCyl(g,F,0,0,S.flangeD/2,0,S.flangeH,COL.flange,COL.flange);
  drawCyl(g,F,0,0,S.colD/2,colBot,S.colH,COL.col,COL.col);
  if(isIso){                                         // 折断线
    const cr=S.colD/2, pL=F.P([-cr,0,colBot]), pR=F.P([cr,0,colBot]);
    g.strokeStyle='#64748b'; g.lineWidth=1.2; g.beginPath();
    const n=8;
    for(let i=0;i<=n;i++){
      const t=i/n, x=pL[0]+(pR[0]-pL[0])*t, y=pL[1]+(pR[1]-pL[1])*t+((i%2)?5:-5);
      i?g.lineTo(x,y):g.moveTo(x,y);
    }
    g.stroke();
  }
  drawCyl(g,F,0,0,S.collarR,S.collarZ-S.collarH/2,S.collarZ+S.collarH/2,COL.coldark,COL.coldark);
  // 两侧钢条
  [-1,1].forEach(sy=>{
    const pts=stripCorners(sy);
    drawHull(g,F,pts,COL.steel,'#475569',1);
  });
  // 相机底座
  [-1,1].forEach(dx=>{
    const cx=dx*S.camX, hw=S.baseW/2, hl=S.baseL/2;
    drawHull(g,F,[[cx-hw,-hl,RT],[cx+hw,-hl,RT],[cx+hw,hl,RT],[cx-hw,hl,RT],
                  [cx-hw,-hl,CAMZ],[cx+hw,-hl,CAMZ],[cx+hw,hl,CAMZ],[cx-hw,hl,CAMZ]],
             COL.coldark,'#1e293b',1);
  });
  // 钢条螺栓 (抱箍 2×M5/侧, 环顶 2×M5/侧)
  [-1,1].forEach(sy=>{
    [S.collarZ-6, S.collarZ+5].forEach(zb=>{
      const k=(zb-S.stripZ0)/Math.max(1,S.stripZ1-S.stripZ0);
      const yb=sy*(S.stripY0+(S.stripY1-S.stripY0)*k)+sy*2.6;
      const c=F.P([0,yb,zb]);
      g.beginPath(); g.arc(c[0],c[1],Math.max(2,3.2*F.s),0,7); g.fillStyle='#cbd5e1'; g.fill();
      g.strokeStyle='#334155'; g.lineWidth=0.9; g.stroke();
    });
    [-6,6].forEach(xb=>{
      const yb=sy*(S.stripY1+2);
      const c=F.P([xb,yb,RT]);
      g.beginPath(); g.arc(c[0],c[1],Math.max(2,3.4*F.s),0,7); g.fillStyle='#cbd5e1'; g.fill();
      g.strokeStyle='#334155'; g.lineWidth=0.9; g.stroke();
    });
  });
  // 环
  drawRing(g,F);
}
/* ═════════ 主视: 从 +X 看 (Y–Z) ═════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const F=mkFit(V.Fr,allCorners(),w,h,{l:88,r:104,t:84,b:100});
  const R=S.ringOD/2;
  drawStatic(g,F,'Fr');
  drawCam(g,F,1,'Fr'); drawCam(g,F,-1,'Fr');
  centerline(g,F.xy(0,RT+66),F.xy(0,0));
  centerline(g,F.xy(-R-30,S.colH),F.xy(R+30,S.colH));
  // 信息块
  g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  const L1='环 OD '+S.ringOD+' / ID '+S.ringID+' / 厚 '+S.ringThk+' @z'+S.ringZ+' (z '+RB+'..'+RT+')';
  const L2='前(+X)/后(−X) 相机 '+S.camW+'×'+S.camD+'×'+S.camH+' @x±'+S.camX+' z'+CAMZ+' 俯 '+S.camTilt+'°';
  g.strokeStyle='rgba(255,255,255,.95)'; g.lineWidth=3.5;
  g.strokeText(L1,12,40); g.fillStyle='#334155'; g.fillText(L1,12,40);
  g.strokeText(L2,12,56); g.fillStyle='#334155'; g.fillText(L2,12,56);
  // 尺寸
  dimH(g,F.xy(-R,0)[0],F.xy(R,0)[0],F.xy(0,RT)[1]-18,'OD '+S.ringOD);
  dimH(g,F.xy(-S.colD/2,0)[0],F.xy(S.colD/2,0)[0],F.xy(0,0)[1]+20,'立柱 φ'+S.colD);
  dimV(g,F.xy(0,0)[1],F.xy(0,S.colH)[1],F.xy(-S.flangeD/2,0)[0]-18,'立柱 '+S.colH+' (含法兰'+S.flangeH+')',-1);
  // 引线标签 (避免压字: 环/抱箍/钢条 都放到右侧)
  const rg=F.P([R,0,RB]);
  lbl(g,rg[0]+10,rg[1]+14,'环 φ'+S.ringOD+'×'+S.ringThk,'#334155','left');
  const cl=F.P([S.collarR,0,S.collarZ]);
  lbl(g,cl[0]+12,cl[1]+2,'抱箍 φ'+(S.collarR*2)+' z'+(S.collarZ-S.collarH/2)+'..'+(S.collarZ+S.collarH/2),'#334155','left');
  lbl(g,cl[0]+12,cl[1]+18,'钢条 '+S.stripW+'×'+S.stripT+' ×2 (y±'+S.stripY0+'→±'+S.stripY1+')','#334155','left');
  lbl(g,F.P([S.camX,0,CAMZ+S.camH])[0]+8,F.P([S.camX,0,CAMZ+S.camH])[1]-6,
      '前相机 朝+X 俯'+S.camTilt+'°','#0b7f8b','left');
  lbl(g,F.P([-S.camX,0,CAMZ+S.camH])[0]-8,F.P([-S.camX,0,CAMZ+S.camH])[1]-6,
      '后相机 朝−X','#334155','right');
  note(g,12,h-26,'主视(+X): 环正面 (内孔虚线) · 前相机镜头朝向观察者, 后相机朝 −X');
  note(g,12,h-8,'数据同 /space/tray/scene cam_ring · 俯角 '+S.camTilt+'° · 环径 '+S.ringOD+'mm');
}
/* ═════════ 侧视: 从 +Y 看 (X–Z) ═════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const F=mkFit(V.Sd,allCorners(),w,h,{l:94,r:104,t:112,b:100});
  const R=S.ringOD/2;
  // 钢条在柱后 (y=±74..88) → 先画虚线
  [-1,1].forEach(sy=>{ if(sy<0) drawHull(g,F,stripCorners(sy),'rgba(154,168,182,.35)','#94a3b8',1,[4,3]); });
  drawStatic(g,F,'Sd');
  [-1,1].forEach(sy=>{ if(sy>0) drawHull(g,F,stripCorners(sy),COL.steel,'#475569',1); });
  drawCam(g,F,1,'Sd'); drawCam(g,F,-1,'Sd');
  centerline(g,F.xy(-R-40,RT),F.xy(R+40,RT));
  centerline(g,F.xy(0,S.colH+130),F.xy(0,0));
  g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  const L1='侧视: 环 φ'+S.ringOD+'×'+S.ringThk+' @z'+RB+'..'+RT+' · 前/后相机中心 x=±'+S.camX+' @z'+CAMZ;
  const L2='相机 '+S.camW+'×'+S.camD+'×'+S.camH+' 绕 Y 俯 '+S.camTilt+'°: 前朝 +X↓ / 后朝 −X↓ (光轴箭头)';
  g.strokeStyle='rgba(255,255,255,.95)'; g.lineWidth=3.5;
  g.strokeText(L1,12,40); g.fillStyle='#334155'; g.fillText(L1,12,40);
  g.strokeText(L2,12,56); g.fillStyle='#334155'; g.fillText(L2,12,56);
  dimH(g,F.xy(-R,0)[0],F.xy(R,0)[0],F.xy(0,RT)[1]-18,'φ'+S.ringOD);
  dimV(g,F.xy(0,0)[1],F.xy(0,S.colH)[1],F.xy(-S.flangeD/2,0)[0]-20,'立柱 '+S.colH,-1);
  const p1=F.P([S.camX+S.camD/2,0,CAMZ+S.camH/2]);
  lbl(g,p1[0]+12,p1[1]-6,'前 +X 俯'+S.camTilt+'°','#0b7f8b','left');
  const p2=F.P([-S.camX-S.camD/2,0,CAMZ+S.camH/2]);
  lbl(g,p2[0]-12,p2[1]-6,'后 −X 俯'+S.camTilt+'°','#334155','right');
  note(g,12,h-26,'侧视(+Y): 环投影为 φ'+S.ringOD+'×'+S.ringThk+' 矩形 · 钢条近实/远虚 (柱两侧 y±'+S.stripY0+'→±'+S.stripY1+')');
  note(g,12,h-8,'抱箍 φ'+(S.collarR*2)+' z'+(S.collarZ-S.collarH/2)+'..'+(S.collarZ+S.collarH/2)+' · 钢条 '+S.stripW+'×'+S.stripT+'×L'+Math.hypot(S.stripY1-S.stripY0,S.stripZ1-S.stripZ0).toFixed(0));
}
/* ═════════ 俯视: 从 +Z 看 (X–Y) ═════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const F=mkFit(V.Tp,allCorners(),w,h,{l:44,r:70,t:62,b:52});
  const R=S.ringOD/2, RI=S.ringID/2;
  // 法兰/立柱/抱箍圆
  poly(g,circPts(0,0,S.flangeD/2,0,'z').map(p=>F.P(p)),'#cbd5e1','#64748b',1);
  poly(g,circPts(0,0,S.colD/2,0,'z').map(p=>F.P(p)),COL.col,'#334155',1);
  poly(g,circPts(0,0,S.collarR,0,'z').map(p=>F.P(p)),null,'#334155',1);
  // 钢条 (俯视: 小矩形 x ±11, y 74..88)
  [-1,1].forEach(sy=>{
    drawHull(g,F,stripCorners(sy),COL.steel,'#475569',1);
  });
  // 环 (真实环带: 外圆 - 内孔)
  drawAnnulusTop(g,F,R,RI,RT,COL.ring,'#475569');
  // 相机底座 + 相机
  [-1,1].forEach(dx=>{
    const cx=dx*S.camX, hw=S.baseW/2, hl=S.baseL/2;
    poly(g,[[cx-hw,-hl],[cx+hw,-hl],[cx+hw,hl],[cx-hw,hl]].map(([x,y])=>F.P([x,y,CAMZ])),COL.coldark,'#1e293b',1);
    drawCam(g,F,dx,'Tp');
  });
  // 螺栓标记 (抱箍 2×M5/侧 @x=0, 环顶 2×M5/侧)
  [-1,1].forEach(sy=>{
    const yc=sy*(S.stripY0+4);
    [ -6, 6 ].forEach(()=>{});
    const c=F.P([0,yc,(S.collarZ+S.collarH/2)]);
    g.beginPath(); g.arc(c[0],c[1],Math.max(1.6,2.6*F.s),0,7); g.fillStyle='#e2e8f0'; g.fill(); g.strokeStyle='#334155'; g.lineWidth=.8; g.stroke();
    [-6,6].forEach(xb=>{
      const c2=F.P([xb,sy*(RI+6),RT]);
      g.beginPath(); g.arc(c2[0],c2[1],Math.max(1.6,2.6*F.s),0,7); g.fillStyle='#e2e8f0'; g.fill(); g.strokeStyle='#334155'; g.lineWidth=.8; g.stroke();
    });
  });
  centerline(g,F.xy(-R-34,0),F.xy(R+34,0));
  centerline(g,F.xy(0,-R-30),F.xy(0,R+30));
  g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  const L1='俯视: 环 OD'+S.ringOD+'/ID'+S.ringID+' 宽'+((S.ringOD-S.ringID)/2)+' · 相机 前+X/后−X · 钢条 y±'+S.stripY0+'→±'+S.stripY1;
  g.strokeStyle='rgba(255,255,255,.95)'; g.lineWidth=3.5;
  g.strokeText(L1,10,38); g.fillStyle='#334155'; g.fillText(L1,10,38);
  dimH(g,F.xy(-R,0)[0],F.xy(R,0)[0],F.xy(0,-R)[1]+12,'OD '+S.ringOD);
  const fc=F.P([S.camX,0,CAMZ]);
  lbl(g,fc[0],fc[1]-S.camW*0.45*F.s-6,'前+X','#0b7f8b','center');
  const bc=F.P([-S.camX,0,CAMZ]);
  lbl(g,bc[0],bc[1]-S.camW*0.45*F.s-6,'后−X','#334155','center');
  note(g,10,h-24,'抱箍 2×M5/侧 + 环顶 2×M5/侧 · 立柱 φ'+S.colD+'/法兰 φ'+S.flangeD+' · 相机宽 '+S.camW);
  note(g,10,h-8,'环为真实环带 (外圆/内孔) · 同 /space/tray/scene cam_ring');
}
/* ═════════ 轴测 ═════════ */
function isoCorners(){
  const cr=S.colD/2, zc=150;
  return allCorners().filter(p=>p[2]>=zc).concat([[-cr,-cr,zc],[cr,-cr,zc],[cr,cr,zc],[-cr,cr,zc]]);
}
function drawIso(){
  const {g,w,h}=setup('cIs');
  const F=mkFit(V.Is,isoCorners(),w,h,{l:40,r:60,t:78,b:84});
  const R=S.ringOD/2;
  drawStatic(g,F,'Is');
  // 相机: 远 (−X 后) 先画, 近 (+X 前) 后画
  drawCam(g,F,-1,'Is'); drawCam(g,F,1,'Is');
  g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.strokeStyle='rgba(255,255,255,.95)'; g.lineWidth=3.5;
  const L1='ISO · 环 φ'+S.ringOD+'×'+S.ringThk+' + 前后相机 2 只 (俯'+S.camTilt+'°)';
  g.strokeText(L1,8,40); g.fillStyle='#334155'; g.fillText(L1,8,40);
  const rp=F.P([-R*0.85,-R*0.35,RT]);
  lbl(g,rp[0]-2,rp[1]-6,'环 φ'+S.ringOD,'#334155','right');
  const cf=F.P([S.camX,0,CAMZ]);
  lbl(g,cf[0]+S.camD*0.6*F.s+4,cf[1]+14,'前相机','#0b7f8b','left');
  lbl(g,8,h-24,'轴测30° · 环/相机/钢条/抱箍/立柱(折断)','#5c6672');
  note(g,8,h-8,'数据同 /space/tray/scene cam_ring · 俯'+S.camTilt+'° · OD'+S.ringOD);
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
  g.fillText('环形前后相机 (φ'+S.ringOD+' 安装环) 三视图 · 前/后相机 '+S.camW+'×'+S.camD+'×'+S.camH+' 俯'+S.camTilt+'°', pad, 32);
  const pos=[[pad,44+pad],[pad+cw+pad,44+pad],[pad,44+pad+ch+pad],[pad+cw+pad,44+pad+ch+pad]];
  ids.forEach((id,i)=>{ try{ g.drawImage(ws[i],pos[i][0],pos[i][1],cw,ch); }catch(e){} });
  try{ const u=cv.toDataURL('image/png'); const a=document.createElement('a'); a.href=u; a.download='camring_3view.png'; a.click(); }catch(e){}
}
function setTilt(v){
  S.camTilt=Math.max(0,Math.min(60,+v||0));
  const el=document.getElementById('vTil'); if(el) el.textContent=Math.round(S.camTilt);
  const e2=document.getElementById('vTL'); if(e2) e2.textContent=Math.round(S.camTilt);
  const sl=document.getElementById('tl'); if(sl) sl.value=S.camTilt;
  redrawAll();
}
function setOD(v){
  S.ringOD=Math.max(160,Math.min(260,+v||200));
  syncDerived(false);
  const el=document.getElementById('vOd'); if(el) el.textContent=Math.round(S.ringOD);
  const e1=document.getElementById('vOD'); if(e1) e1.textContent=Math.round(S.ringOD);
  const e2=document.getElementById('vID'); if(e2) e2.textContent=Math.round(S.ringID);
  const sl=document.getElementById('od'); if(sl) sl.value=S.ringOD;
  redrawAll();
}
addEventListener('load',()=>{
  setTimeout(()=>{try{document.getElementById('bCopy').onclick=composite;}catch(e){}},300);
  try{ elTl.oninput=()=>setTilt(elTl.value); }catch(e){}
  try{ elOd.oninput=()=>setOD(elOd.value); }catch(e){}
});
bind('cFr',drawFront); bind('cSd',drawSide); bind('cTp',drawTop); bind('cIs',drawIso);
window.__CR={S,DRAW,setTilt,setOD,redrawAll,publish,allCorners,camBox,camNormal,vb:[RB,RT,CAMZ]};
</script>
</body></html>
"""

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/topcam 页面 — 顶视相机(具身智能第三视角) 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-12): 「参考 8797 /tray 这个场景 (宽桌 + 左右双臂), 做一个单独顶视相机的三视图」

几何真源: tools/web/tcp-ar.html
    var TCAM={show:true, y:0.25, r:0.070, tilt:35, fovH:87, fovV:58, body:[0.090,0.025,0.025]};
    function axis1H()  ⇒ 立柱高 = URDF joint_1 xyz[2] = 0.328 m (1 轴高度), 实测缺省 0.328
    drawTopCam()       ⇒ 立柱 Ø140 立在两臂原心中线 (x=0, y=+250); 底座法兰 R×1.35 (=Ø189) 厚 12;
                         相机机身 90(Y)×25(Z)×25(X) mm 坐在立柱顶 +6mm, 绕 Y 俯 35° 朝 +X (工作区);
                         镜头面在 x=+D/2; 视场 87°(H)×58°(V), 打到台面 z=0 的覆盖区。
    · 立柱/法兰/相机机身 = 本项目设计口径 (原始需求 2026-10-26: 「在左右臂之间增加一个圆柱体,
      顶部有个相机, 按照 realsense 为模板, 圆柱的高度与 1 轴的高度相同」)—— 客户未给结构件, 属补的。
"""

SPEC = {
    "name": "顶视相机 (具身智能第三视角)",
    "colD": 140.0, "colH": 328.0, "colY": 250.0,      # 立柱 Ø140 × 高 328 (=1 轴高), 立在 y=+250
    "flangeD": 189.0, "flangeH": 12.0,                # 底座法兰 Ø189 (R×1.35) × 12
    "bodyW": 90.0, "bodyH": 25.0, "bodyD": 25.0,      # 相机机身: 宽(沿Y) 90 · 高(Z) 25 · 厚(X) 25
    "gap": 6.0, "tilt": 35.0, "fovH": 87.0, "fovV": 58.0,
    # 相机不再居中: 移到立柱边缘 (= R - bodyD/2 = 70-12.5 = 57.5), 镜头面越出柱边, 陡角视线不被柱顶遮挡
    "camX": 57.5,                                     # 单前视相机中心沿 +X 偏 (外侧面与立柱 φ140 边缘平齐)
    "dualC": 57.5,                                    # 双视: 前/后机身中心 ±57.5 (镜像), 背净距 = 2*57.5 - 25 = 90
    "dualGap": 90.0,
    "mountW": 18.0, "mountL": 36.0,                   # 中座 (每机一个, 坐在立柱顶)
    "dualMode": 0,                                    # 0=单前视(原) 1=前后双视
    "src": "tools/web/tcp-ar.html · TCAM + axis1H (URDF joint_1 z=0.328)",
    "note": "立柱 Ø140 h328 (=1轴高) @ x0/y+250 · 法兰 Ø189×12 · 相机 D435 模板 90×25×25 俯角 35° FOV 87°×58° · "
            "相机移到立柱边缘: 单前视中心 x=+57.5 (外沿 70 平齐柱边, 镜头面 x≈74.9 越出柱边) · "
            "前后双视 前/后 ±57.5 镜像, 背净距 90mm, 中座 18×36 ×2",
}

TOPCAM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/topcam · 顶视相机 Ø140 h328 · 相机 90×25×25 俯角 35°</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --steel:#2a333f;--steel2:#3f4d5c;--edge:#7d8ea1;--ink:#0f151b;--lens:#1d4ed8}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
 .btn.on{background:var(--cy);border-color:var(--cy);color:#fff}
 .seg{display:inline-flex;gap:0}
 .seg .btn{border-radius:0;margin-left:-1px}
 .seg .btn:first-child{border-radius:6px 0 0 6px;margin-left:0}
 .seg .btn:last-child{border-radius:0 6px 6px 0}
 .wrap{display:grid;grid-template-columns:1fr 1fr .96fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pSd{grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/topcam · <span id="nm">顶视相机 (具身智能第三视角)</span></h1>
  <span class="seg"><button class="btn on" id="bSingle" title="原单前视相机 (朝 +X)">① 单前视</button><button class="btn" id="bDual" title="新增: 前视+后视双相机, 关于 x=0 镜像, 前后对称">② 前后双视</button></span>
  <span class="tag">立柱 φ<span class="val" id="vD"></span> × 高 <span class="val" id="vH"></span> mm (1 轴高) · 法兰 φ<span class="val" id="vF"></span>×12 · 机身 <span class="val" id="vW"></span>×25×25 · 俯角 <span class="val" id="vT"></span>° · FOV <span class="val" id="vFH"></span>°×<span class="val" id="vFV"></span>°</span>
  <span class="tag" id="dualTag" style="display:none">双视: 前视+后视 对称 ±<span class="val" id="vDC"></span>mm · 背净距 <span class="val" id="vDG"></span>mm</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片; 点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT, 沿 −Y 看) · X–Z</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>左视图 (SIDE, 沿 +X 看) · Y–Z · 镜头面朝向观察者</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p"><h2>俯视图 (TOP) · X–Y</h2><canvas id="cTp"></canvas><img id="iTp" class="shot" alt="俯视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO 30°)</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={colD:140,colH:328,colY:250,flangeD:189,flangeH:12,
         bodyW:90,bodyH:25,bodyD:25,gap:6,tilt:35,fovH:87,fovV:58,
         camX:57.5,dualC:57.5,dualGap:90,mountW:18,mountL:36};
["colD","colH","colY","flangeD","flangeH","bodyW","bodyH","bodyD","gap","tilt","fovH","fovV",
 "camX","dualC","dualGap","mountW","mountL"]
  .forEach(k=>{const v=parseFloat(Q.get(k)); if(isFinite(v)) S[k]=v;});
/* 相机装到立柱边缘: 中心偏 = R - bodyD/2 (未显式给 camX/dualC 时自动跟随 colD/bodyD) */
if(Q.get('camX')===null) S.camX = S.colD/2 - S.bodyD/2;
if(Q.get('dualC')===null) S.dualC = S.colD/2 - S.bodyD/2;
if(Q.get('dualGap')===null) S.dualGap = +(2*S.dualC - S.bodyD).toFixed(1);
let MODE=(Q.get('mode')==='dual'||Q.get('dual')==='1'||/dual/i.test(location.pathname))?'dual':'single';
vD.textContent=S.colD; vH.textContent=S.colH; vF.textContent=S.flangeD;
vW.textContent=S.bodyW; vT.textContent=S.tilt; vFH.textContent=S.fovH; vFV.textContent=S.fovV;

const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
const R=S.colD/2, RF=S.flangeD/2, H=S.colH, CY=S.colY, FH=S.flangeH;
const TILT=S.tilt*Math.PI/180, CT=Math.cos(TILT), ST=Math.sin(TILT);
const ORG=[0,CY,H+S.gap];                                   // 相机局部原点 (立柱顶 +6)
function CW(p){ return [ORG[0]+p[0]*CT+p[2]*ST, ORG[1]+p[1], ORG[2]-p[0]*ST+p[2]*CT]; }
function CWS(p){ const q=CW(p); return [q[0]+S.camX, q[1], q[2]]; }   // 单前视: 整体移到立柱 +X 边缘
const CCL=[[-S.bodyD/2,-S.bodyW/2,0],[S.bodyD/2,-S.bodyW/2,0],[S.bodyD/2,S.bodyW/2,0],[-S.bodyD/2,S.bodyW/2,0],
           [-S.bodyD/2,-S.bodyW/2,S.bodyH],[S.bodyD/2,-S.bodyW/2,S.bodyH],[S.bodyD/2,S.bodyW/2,S.bodyH],[-S.bodyD/2,S.bodyW/2,S.bodyH]];
const CC=CCL.map(CWS);
const FACES=[[0,1,2,3],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]];
const BFILL=['#1d2733','#3f4d5c','#232f3c','#1b2430','#232f3c','#28323d'];
const LENS=CWS([S.bodyD/2,0,S.bodyH/2]);
/* ── 新增 ② 前后双视相机: 前视(朝+X) + 后视(朝−X, 绕 Z 转 180°) 关于 x=0 镜像, 俯角同为 35° ⇒ 前后对称 ── */
const DX=S.dualC;
function CWF(p){ const q=CW(p); return [q[0]+DX, q[1], q[2]]; }      // 前视机身 (整体 +DX)
function CWR(p){ const q=CWF(p); return [-q[0], q[1], q[2]]; }     // 后视机身 = 前视关于 x=0 镜像
const CF=CCL.map(CWF), CR=CCL.map(CWR);
const LENS_F=CWF([S.bodyD/2,0,S.bodyH/2]), LENS_R=CWR([S.bodyD/2,0,S.bodyH/2]);
/* 中座: 每只相机一个 (mountW×mountL, 坐在立柱顶 z H-10..H+gap), 中心随相机偏移 */
function mountAt(cx){
  const hw=S.mountW/2, hl=S.mountL/2, z0=H-10, z1=H+S.gap;
  return [[cx-hw,CY-hl,z0],[cx+hw,CY-hl,z0],[cx+hw,CY+hl,z0],[cx-hw,CY+hl,z0],
          [cx-hw,CY-hl,z1],[cx+hw,CY-hl,z1],[cx+hw,CY+hl,z1],[cx-hw,CY+hl,z1]];
}
const MOUNT_F=mountAt(S.camX), MOUNT_DF=mountAt(S.dualC), MOUNT_DR=mountAt(-S.dualC);
/* ── 视锥: 87°×58° 打到台面 z=0 的覆盖区 (与 tcp-ar.html drawTopCam 同式) ── */
const FWD=[CT,0,-ST], RGT=[0,1,0], UPV=[ST,0,CT];
const FWD_R=[-CT,0,-ST], RGT_R=[0,-1,0], UPV_R=[-ST,0,CT];
const TH=Math.tan(S.fovH*Math.PI/360), TV=Math.tan(S.fovV*Math.PI/360);
const SGN=[[-1,-1],[1,-1],[1,1],[-1,1]];
function hitRay(L,sx,sy,fr){
  const F=fr.f, R_=fr.r, U=fr.u;
  const d=[F[0]+R_[0]*TH*sx+U[0]*TV*sy,
           F[1]+R_[1]*TH*sx+U[1]*TV*sy,
           F[2]+R_[2]*TH*sx+U[2]*TV*sy];
  if(d[2]>=-1e-9) return null;
  const t=-L[2]/d[2];
  return [L[0]+d[0]*t, L[1]+d[1]*t, 0];
}
const FR_S={f:FWD,r:RGT,u:UPV}, FR_D={f:FWD_R,r:RGT_R,u:UPV_R};
const FP=SGN.map(s=>hitRay(LENS,s[0],s[1],FR_S));
const covOf=ps=>{ const xn=Math.min(...ps.map(p=>p[0])), xf=Math.max(...ps.map(p=>p[0]));
  return {xn,xf,yn:[Math.min(ps[0][1],ps[1][1]),Math.max(ps[0][1],ps[1][1])]}; };
const CV=covOf(FP), XN=CV.xn, XF=CV.xf, YN=CV.yn;
const FPF=SGN.map(s=>hitRay(LENS_F,s[0],s[1],FR_S)), FPR=SGN.map(s=>hitRay(LENS_R,s[0],s[1],FR_D));
const CVF=covOf(FPF), CVR=covOf(FPR);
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
/* 视图: P=投影[u,v(向上)], d=离观察者距离(远→近 排序用) */
const V={
  Fr:{P:p=>[p[0],p[2]], d:p=>p[1]},
  Sd:{P:p=>[p[1],p[2]], d:p=>p[0]},
  Tp:{P:p=>[p[0],p[1]], d:p=>-p[2]},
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
function circle3(n,cx,cy,r,z){const o=[];for(let i=0;i<n;i++){const a=2*Math.PI*i/n;o.push([cx+r*Math.cos(a),cy+r*Math.sin(a),z]);}return o;}
const COLTOP=circle3(36,0,CY,R,H), COLBOT=circle3(36,0,CY,R,0);
const FLTOP=circle3(36,0,CY,RF,FH), FLBOT=circle3(36,0,CY,RF,0);
function bodyFaces(V2,F,P8){
  const B=P8||CC;
  return FACES.map((f,i)=>({i,p:f.map(k=>F.P(B[k])),
      d:f.reduce((a,k)=>a+V2.d(B[k]),0)/4})).sort((a,b)=>b.d-a.d);
}
const BOXEDG=[[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]];
function polyBox(g,F,P8,fill,stroke,lw){
  poly(g,[0,1,2,3].map(k=>F.P(P8[k])),fill,stroke,lw);
  poly(g,[4,5,6,7].map(k=>F.P(P8[k])),fill,stroke,lw);
  BOXEDG.forEach(([a,b])=>{const p=F.P(P8[a]),q=F.P(P8[b]);
    g.beginPath();g.moveTo(p[0],p[1]);g.lineTo(q[0],q[1]);g.strokeStyle=stroke||'#8aa0b8';g.lineWidth=lw||1;g.stroke();});
}
function raySet(g,F,L,pts,col,dash){
  const s0=F.P(L);
  (pts||[]).forEach(p3=>{
    if(!p3) return;
    const s=F.P(p3);
    g.setLineDash(dash||[5,4]); g.strokeStyle=col||'rgba(13,148,136,.75)'; g.lineWidth=1.1;
    g.beginPath(); g.moveTo(s0[0],s0[1]); g.lineTo(s[0],s[1]); g.stroke(); g.setLineDash([]);
  });
  return s0;
}
function lensDot(g,F,L,r){
  const s=F.P(L);
  g.beginPath(); g.arc(s[0],s[1],Math.max(2.5,(r||5)*F.s),0,7); g.fillStyle=C('--lens'); g.fill();
  g.strokeStyle='#c9d1d9'; g.lineWidth=1; g.stroke();
  return s;
}
/* ═════════════════ 主视: X–Z (沿 −Y 看) ═════════════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const dual=MODE==='dual';
  const pad={l:150,r:64,t:58,b:110};
  const fitPts=dual?[...COLTOP,...COLBOT,...FLBOT,...CC,...CF,...CR,LENS_F,LENS_R]
                   :[...COLTOP,...COLBOT,...FLBOT,...CC,LENS];
  const F=mkFit(V.Fr,fitPts,w,h,pad);
  const A=(x,z)=>F.xy(x,z);
  const y0=A(0,0)[1];
  // 台面线 (左右到画布边 → 覆盖继续)
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(8, y0); g.lineTo(w-8, y0); g.stroke();
  lbl(g,A(-RF-72,0)[0]+4,y0+14,'台面 z=0','#94a3b8','left');
  // 视锥先画 (半透明虚线)
  if(dual){
    raySet(g,F,LENS_F,FPF); raySet(g,F,LENS_R,FPR);
  } else {
    raySet(g,F,LENS,FP);
  }
  // 法兰 + 立柱
  poly(g,[A(-RF,0),A(RF,0),A(RF,FH),A(-RF,FH)],'#202a35',C('--edge'),1.4);
  poly(g,[A(-R,FH),A(R,FH),A(R,H),A(-R,H)],C('--steel'),C('--edge'),1.6);
  g.fillStyle='rgba(255,255,255,.07)'; g.fillRect(A(-R*0.62,FH)[0],A(0,H)[1]+2,Math.max(3,R*0.42*F.s),(H-FH)*F.s-4);
  g.beginPath(); g.moveTo(...A(0,FH+4)); g.lineTo(...A(0,H));
  g.setLineDash([8,3,2,3]); g.strokeStyle='rgba(210,225,240,.8)'; g.lineWidth=1; g.stroke(); g.setLineDash([]);
  if(dual){
    // 中座 (每机一个 18×36, 随相机移到 ±dualC)
    [MOUNT_DF,MOUNT_DR].forEach(m=>polyBox(g,F,m,'rgba(32,42,53,.9)',C('--edge'),1.1));
    // 前视 + 后视 机身 (关于 x=0 镜像)
    bodyFaces(V.Fr,F,CF).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
    bodyFaces(V.Fr,F,CR).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
    const Lf=lensDot(g,F,LENS_F,5), Lr=lensDot(g,F,LENS_R,5);
    // 俯角弧 (前 +X 侧; 后镜像)
    [[Lf,LENS_F,+1],[Lr,LENS_R,-1]].forEach(([L3,P3,sg])=>{
      const ax2=F.xy(P3[0]+sg*70*CT, P3[2]-70*ST);
      g.setLineDash([3,3]); g.strokeStyle=C('--or'); g.lineWidth=1;
      g.beginPath(); g.moveTo(L3[0],L3[1]); g.lineTo(...F.xy(P3[0]+sg*105,P3[2])); g.stroke(); g.setLineDash([]);
      const a1=Math.atan2(L3[1]-ax2[1],ax2[0]-L3[0]);
      g.beginPath(); g.arc(L3[0],L3[1],28, sg>0?a1:Math.PI, sg>0?0:a1);
      g.strokeStyle=C('--or'); g.lineWidth=1.2; g.stroke();
    });
    lbl(g,Math.min(Lf[0]+34,w-118),Lf[1]+18,S.tilt+'° 俯角 →+X',C('--or'));
    lbl(g,Math.max(Lr[0]-34,126),Lr[1]+18,S.tilt+'° 俯角 →−X (镜像)',C('--or'),'right');
    // 机身标注
    const bF=F.P(CF[7]), bR=F.P(CR[7]);
    lbl(g,bF[0]+10,bF[1]-26,'前视 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD,'#334155','left');
    lbl(g,bR[0]-10,bR[1]-26,'后视 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD+' (镜像)','#334155','right');
    // 尺寸: 对称 + 净距
    dimH(g,A(-DX,H)[0],A(DX,H)[0],y0+70,'前后对称 ±'+S.dualC+' · 背净距 '+S.dualGap+'mm');
  } else {
    // 中座 (坐在立柱顶, 随相机移到 +X 边缘)
    polyBox(g,F,MOUNT_F,'rgba(32,42,53,.9)',C('--edge'),1.1);
    // 相机机身
    bodyFaces(V.Fr,F).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
    // 镜头点
    const L=lensDot(g,F,LENS,5);
    // 俯角弧
    const ax2=F.xy(LENS[0]+70*CT,LENS[2]-70*ST);
    g.setLineDash([3,3]); g.strokeStyle=C('--or'); g.lineWidth=1;
    g.beginPath(); g.moveTo(L[0],L[1]); g.lineTo(...F.xy(LENS[0]+105,LENS[2])); g.stroke(); g.setLineDash([]);
    const a1=Math.atan2(L[1]-ax2[1],ax2[0]-L[0]);
    g.beginPath(); g.arc(L[0],L[1],28,a1,0); g.strokeStyle=C('--or'); g.lineWidth=1.2; g.stroke();
    lbl(g,Math.min(L[0]+34,w-64),L[1]+18,S.tilt+'° 俯角',C('--or'));
    // 相机标注 (左上引出)
    const bTop=F.P(CC[7]);
    lbl(g,bTop[0]-14,bTop[1]-26,'相机 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD,'#334155','right');
    leader(g,bTop[0]-12,bTop[1]-22,bTop[0]-2,bTop[1]-6);
  }
  // 尺寸
  dimV(g,A(0,FH)[1],A(0,H)[1],A(-RF,0)[0]-26,'立柱 φ'+S.colD,-1);
  dimV(g,A(0,0)[1],A(0,H)[1],A(-RF,0)[0]-68,'高 '+S.colH+' (1轴高)',-1);
  dimH(g,A(-RF,0)[0],A(RF,0)[0],y0+40,'法兰 φ'+S.flangeD+'×'+S.flangeH);
  // 视锥注记 (右侧)
  if(dual){
    lbl(g,w-12,pad.t-12,'视锥 '+S.fovH+'°×'+S.fovV+'° (前→+X / 后→−X)','#0d9488','right');
    note(g,12,h-26,'双视主视 · 前视→+X + 后视→−X 关于 x=0 镜像 · 俯角 '+S.tilt+'° · 机身×2');
    note(g,12,h-8,'覆盖 前 '+Math.round(CVF.xn)+'..'+Math.round(CVF.xf)+' / 后 '+Math.round(CVR.xn)+'..'+Math.round(CVR.xf)+' mm · 净距 '+S.dualGap);
  } else {
    lbl(g,w-12,A(0,0)[1]-14,'视锥 '+S.fovH+'°×'+S.fovV+'°','#0d9488','right');
    note(g,12,h-26,'主视 · 立柱 φ'+S.colD+'×h'+S.colH+' (1轴高) · 相机在柱边 x=+'+S.camX+' · 镜头 x≈'+LENS[0].toFixed(1));
    note(g,12,h-8,'俯角 '+S.tilt+'° 朝 +X · 台面 z=0 覆盖: 近边 x≈'+Math.round(XN)+' / 远边 x≈'+Math.round(XF)+' mm');
  }
}
/* ═════════════════ 左视: Y–Z (沿 +X 看, 看镜头面) ═════════════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const dual=MODE==='dual';
  const pad={l:96,r:96,t:74,b:96};
  const fitPts=dual?[...COLTOP,...COLBOT,...FLBOT,...CC,...CF,...CR,LENS_F,LENS_R]
                   :[...COLTOP,...COLBOT,...FLBOT,...CC,LENS];
  const F=mkFit(V.Sd,fitPts,w,h,pad);
  const A=(y,z)=>F.xy(y,z);
  const y0=A(0,0)[1];
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(A(CY-RF-46,0)[0], y0); g.lineTo(A(CY+RF+46,0)[0], y0); g.stroke();
  poly(g,[A(CY-RF,0),A(CY+RF,0),A(CY+RF,FH),A(CY-RF,FH)],'#202a35',C('--edge'),1.4);
  poly(g,[A(CY-R,FH),A(CY+R,FH),A(CY+R,H),A(CY-R,H)],C('--steel'),C('--edge'),1.6);
  g.beginPath(); g.moveTo(...A(CY,FH+4)); g.lineTo(...A(CY,H));
  g.setLineDash([8,3,2,3]); g.strokeStyle='rgba(210,225,240,.8)'; g.lineWidth=1; g.stroke(); g.setLineDash([]);
  if(dual){
    // 左视沿 +X 看: 前视镜头面朝观察者; 后视与它在 Y–Z 投影完全重合 (被前视/立柱挡住) → 用虚线叠画示意
    polyBox(g,F,MOUNT_DF,'rgba(32,42,53,.9)',C('--edge'),1.1);
    bodyFaces(V.Sd,F,CR).forEach(o=>poly(g,o.p,'rgba(60,80,100,.35)','rgba(13,148,136,.75)',1,[4,3]));
    bodyFaces(V.Sd,F,CF).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
  } else {
    polyBox(g,F,MOUNT_F,'rgba(32,42,53,.9)',C('--edge'),1.1);
    bodyFaces(V.Sd,F).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
  }
  // 镜头面 (正对观察者): 左IR / RGB / 右IR + 红外投射器
  [[-S.bodyW/2+14,'#0b0f14'],[0,'#1d4ed8'],[S.bodyW/2-14,'#0b0f14']].forEach(kv=>{
    const s=F.P(CW([S.bodyD/2+1,kv[0],S.bodyH/2]));
    g.beginPath(); g.arc(s[0],s[1],Math.max(2.5,6.5*F.s),0,7); g.fillStyle=kv[1]; g.fill();
    g.strokeStyle='#c9d1d9'; g.lineWidth=1; g.stroke();
  });
  const pj=F.P(CW([S.bodyD/2+1,S.bodyW/2-5,S.bodyH*0.2]));
  g.beginPath(); g.arc(pj[0],pj[1],Math.max(2,2.6*F.s),0,7); g.fillStyle='#ef476f'; g.fill();
  // 注释 (右引出, 两行)
  const bp=F.P(CC[6]);
  leader(g,bp[0]+2,bp[1]+2,bp[0]+26,bp[1]+26);
  lbl(g,bp[0]+30,bp[1]+22, dual?'前视 IR·RGB·IR':'左IR · RGB · 右IR','#334155','left');
  lbl(g,bp[0]+30,bp[1]+38, dual?'虚线=后视(重合)':'红点 = 红外投射器','#ef476f','left');
  // 尺寸
  dimH(g,A(CY-S.bodyW/2,H)[0],A(CY+S.bodyW/2,H)[0],A(0,H)[1]-26,'机身宽 '+S.bodyW);
  dimV(g,A(0,0)[1],A(0,H)[1],A(CY+RF,0)[0]+32,'高 '+S.colH,1);
  dimH(g,A(CY-RF,0)[0],A(CY+RF,0)[0],y0+38,'法兰 φ'+S.flangeD);
  if(dual){
    note(g,12,h-26,'双视左视(沿+X) · 前视镜头面朝观察者 · 虚线=后视(投影重合)');
    note(g,12,h-8,'对称 ±'+S.dualC+' 净距 '+S.dualGap+' · 同步俯 '+S.tilt+'° · 立柱 φ'+S.colD+'×h'+S.colH);
  } else {
    note(g,12,h-26,'左视 · 沿 +X 看 ⇒ 镜头面朝向观察者 · 立柱 φ'+S.colD+' × h'+S.colH);
    note(g,12,h-8,'机身 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD+' 坐在立柱 +X 边缘 (x=+'+S.camX+') · 俯角 '+S.tilt+'°');
  }
}
/* ═════════════════ 俯视: X–Y ═════════════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const dual=MODE==='dual';
  const pad={l:78,r:92,t:52,b:104};
  const near0=[XN,YN[0],0], near1=[XN,YN[1],0];
  const fitPts=dual?[...COLTOP,...FLBOT,...CC,...CF,...CR,LENS_F,LENS_R,
                     [CVF.xn,CVF.yn[0],0],[CVF.xn,CVF.yn[1],0],
                     [CVR.xf,CVR.yn[0],0],[CVR.xf,CVR.yn[1],0]]
                   :[...COLTOP,...FLBOT,...CC,LENS,[XN,CY,0]];
  const F=mkFit(V.Tp,fitPts,w,h,pad);
  const A=(x,y)=>F.xy(x,y);
  // 覆盖近边 + 覆盖延伸箭头
  if(dual){
    // 前视 (→ +X)
    const fn0=F.P([CVF.xn,CVF.yn[0],0]), fn1=F.P([CVF.xn,CVF.yn[1],0]);
    g.setLineDash([5,4]); g.strokeStyle='rgba(13,148,136,.85)'; g.lineWidth=1.3;
    g.beginPath(); g.moveTo(fn0[0],fn0[1]); g.lineTo(fn1[0],fn1[1]); g.stroke();
    g.strokeStyle='rgba(13,148,136,.22)'; g.lineWidth=0.9;
    [[CVF.xn,CVF.yn[0],0],[CVF.xn,CVF.yn[1],0]].forEach(p=>{const s=F.P(p);
      g.beginPath(); g.moveTo(...F.P(LENS_F)); g.lineTo(s[0],s[1]); g.stroke();});
    // 后视 (→ −X, 镜像)
    const rn0=F.P([CVR.xf,CVR.yn[0],0]), rn1=F.P([CVR.xf,CVR.yn[1],0]);
    g.setLineDash([5,4]); g.strokeStyle='rgba(13,148,136,.85)'; g.lineWidth=1.3;
    g.beginPath(); g.moveTo(rn0[0],rn0[1]); g.lineTo(rn1[0],rn1[1]); g.stroke();
    g.strokeStyle='rgba(13,148,136,.22)'; g.lineWidth=0.9;
    [[CVR.xf,CVR.yn[0],0],[CVR.xf,CVR.yn[1],0]].forEach(p=>{const s=F.P(p);
      g.beginPath(); g.moveTo(...F.P(LENS_R)); g.lineTo(s[0],s[1]); g.stroke();});
    g.setLineDash([]);
    // 外扩箭头
    const sa=F.P([CVF.xn,CY,0]), ea=F.P([CVF.xn+160,CY,0]);
    g.strokeStyle='rgba(13,148,136,.9)'; g.fillStyle='rgba(13,148,136,.9)';
    arrow(g,sa[0],sa[1],ea[0],ea[1],4);
    const sb=F.P([CVR.xf,CY,0]), eb=F.P([CVR.xf-160,CY,0]);
    arrow(g,sb[0],sb[1],eb[0],eb[1],4);
    lbl(g,w-10,pad.t+22,'前视覆盖 → x≈'+Math.round(CVF.xf),'#0d9488','right');
    lbl(g,10,pad.t+22,'后视覆盖 → x≈'+Math.round(CVR.xn),'#0d9488','left');
  } else {
    const n0=F.P(near0), n1=F.P(near1);
    g.setLineDash([5,4]); g.strokeStyle='rgba(13,148,136,.85)'; g.lineWidth=1.3;
    g.beginPath(); g.moveTo(n0[0],n0[1]); g.lineTo(n1[0],n1[1]); g.stroke();
    g.strokeStyle='rgba(13,148,136,.35)'; g.lineWidth=1;
    [near0,near1].forEach(p=>{const s=F.P(p); g.beginPath(); g.moveTo(...F.P(LENS)); g.lineTo(s[0],s[1]); g.stroke();});
    g.setLineDash([]);
    // 覆盖继续
    const sa=F.P([XN,CY,0]), ea=F.P([XN+160,CY,0]);
    g.strokeStyle='rgba(13,148,136,.9)'; g.fillStyle='rgba(13,148,136,.9)';
    arrow(g,sa[0],sa[1],ea[0],ea[1],4);
    lbl(g,w-10,pad.t+22,'覆盖 → x≈'+Math.round(XF),'#0d9488','right');
  }
  // 法兰(虚线) + 立柱
  const cc=A(0,CY);
  g.beginPath(); g.arc(cc[0],cc[1],RF*F.s,0,7);
  g.setLineDash([6,4]); g.strokeStyle='#94a3b8'; g.lineWidth=1.1; g.stroke(); g.setLineDash([]);
  g.beginPath(); g.arc(cc[0],cc[1],R*F.s,0,7);
  g.fillStyle='#2a333f'; g.fill(); g.strokeStyle=C('--edge'); g.lineWidth=1.4; g.stroke();
  const cr=R*F.s;
  g.beginPath(); g.arc(cc[0],cc[1],cr*0.24,0,7); g.fillStyle='#0f151b'; g.fill();
  for(let k=0;k<6;k++){ const a=k*Math.PI/3;
    g.beginPath(); g.arc(cc[0]+cr*0.68*Math.cos(a),cc[1]+cr*0.68*Math.sin(a),Math.max(1.8,3.2*F.s),0,7);
    g.fillStyle='#7d8ea1'; g.fill(); }
  if(dual){
    // 中座俯视 (每机一个 18×36, ±dualC)
    [MOUNT_DF,MOUNT_DR].forEach(m=>polyBox(g,F,m,'rgba(32,42,53,.9)',C('--edge'),1.1));
    poly(g,[CF[4],CF[5],CF[6],CF[7]].map(p=>F.P(p)),'rgba(27,36,48,.92)','#8aa0b8',1.3);
    poly(g,[CR[4],CR[5],CR[6],CR[7]].map(p=>F.P(p)),'rgba(27,36,48,.92)','#8aa0b8',1.3);
    lensDot(g,F,LENS_F,5); lensDot(g,F,LENS_R,5);
    const bF=F.P(CF[5]), bR=F.P(CR[4]);
    lbl(g,bF[0]+12,bF[1]+2,'前视 →+X','#334155','left','middle');
    lbl(g,bR[0]-12,bR[1]+2,'后视 →−X','#334155','right','middle');
    lbl(g,cc[0],cc[1]+cr+15,'轴心 (0,+'+S.colY+')','#334155','center','top');
    note(g,12,h-26,'双视俯视 · 前→+X / 后→−X 关于 x=0 镜像 · 各偏 ±'+S.dualC+' 净距 '+S.dualGap);
    note(g,12,h-8,'覆盖近边 前 '+Math.round(CVF.xn)+' / 后 '+Math.round(CVR.xf)+' · 远边 '+Math.round(CVF.xf)+' / '+Math.round(CVR.xn)+' mm');
  } else {
    // 中座俯视 + 相机俯视投影 (顶面 25×90, 倾斜后沿 X 缩短; 已移到立柱 +X 边缘)
    polyBox(g,F,MOUNT_F,'rgba(32,42,53,.9)',C('--edge'),1.1);
    poly(g,[CC[4],CC[5],CC[6],CC[7]].map(p=>F.P(p)),'rgba(27,36,48,.92)','#8aa0b8',1.3);
    const lp=F.P(LENS);
    g.beginPath(); g.arc(lp[0],lp[1],Math.max(2.5,5*F.s),0,7); g.fillStyle=C('--lens'); g.fill();
    g.strokeStyle='#c9d1d9'; g.lineWidth=1; g.stroke();
    // 标注
    const bp=F.P(CC[5]);
    lbl(g,bp[0]+10,bp[1]+22,'相机 '+Math.round(S.bodyD*CT)+'×'+S.bodyW,'#334155','left');
    leader(g,bp[0]+8,bp[1]+18,bp[0]+3,bp[1]+3);
    lbl(g,cc[0]-cr-10,cc[1],'轴心 (0,+'+S.colY+')','#334155','right','middle');
    // 尺寸 (立柱/法兰 尺寸见主视/左视)
    note(g,12,h-26,'俯视 · X 右=工作区 · 相机在柱边 x=+'+S.camX+' (外沿 70) · 镜头 x≈'+LENS[0].toFixed(1));
    note(g,12,h-8,'覆盖近边 x≈'+Math.round(XN)+' (宽 '+Math.round(YN[1]-YN[0])+') · 远边 x≈'+Math.round(XF)+' · 只画近区');
  }
}
/* ═════════════════ 轴测 ═════════════════ */
function _hull(P){
  const p=P.slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  const cr=(o,a,b)=>(a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0]);
  const lo=[]; for(const q of p){ while(lo.length>=2&&cr(lo[lo.length-2],lo[lo.length-1],q)<=0)lo.pop(); lo.push(q); }
  const up=[]; for(let i=p.length-1;i>=0;i--){ const q=p[i]; while(up.length>=2&&cr(up[up.length-2],up[up.length-1],q)<=0)up.pop(); up.push(q); }
  return lo.slice(0,-1).concat(up.slice(0,-1));
}
function drawIso(){
  const {g,w,h}=setup('cIs');
  const dual=MODE==='dual';
  const fitPts=dual?[...COLTOP,...COLBOT,...FLBOT,...CC,...CF,...CR,LENS_F,LENS_R]
                   :[...COLTOP,...COLBOT,...FLBOT,...CC,LENS];
  const F=mkFit(V.Is,fitPts,w,h,{l:74,r:66,t:44,b:76});
  const M=(x,y,z)=>F.P([x,y,z]);
  const ky=Math.sin(Math.PI/6);
  // 法兰
  const fc=M(0,CY,0);
  g.beginPath(); g.ellipse(fc[0],fc[1],RF*F.s,RF*F.s*ky,0,0,7);
  g.fillStyle='#202a35'; g.fill(); g.strokeStyle=C('--edge'); g.lineWidth=1.3; g.stroke();
  // 立柱 = 上下圆投影点的凸包 (圆柱轮廓)
  poly(g,_hull([...COLTOP,...COLBOT].map(p=>F.P(p))),C('--steel'),C('--edge'),1.3);
  // 顶部圆
  const tc=M(0,CY,H);
  g.beginPath(); g.ellipse(tc[0],tc[1],R*F.s,R*F.s*ky,0,0,7);
  g.fillStyle='#3f4d5c'; g.fill(); g.strokeStyle='#7d8ea1'; g.lineWidth=1.2; g.stroke();
  if(dual){
    [MOUNT_DR,MOUNT_DF].forEach(m=>polyBox(g,F,m,'rgba(32,42,53,.9)',C('--edge'),1.1));
    bodyFaces(V.Is,F,CR).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
    bodyFaces(V.Is,F,CF).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
    // 视向: 前视 +X / 后视 −X 各 4 条短射线 (截到 |x|=300)
    [ [LENS_F,FPF,+1], [LENS_R,FPR,-1] ].forEach(([L3,PS,sg])=>{
      const L=F.P(L3);
      PS.forEach(p3=>{
        let t=((sg>0?300:-300)-L3[0])/(p3[0]-L3[0]);
        if(!isFinite(t)||t<=0) t=1;
        t=Math.max(0.05,Math.min(1,t));
        const pt=L3.map((v,k)=>v+(p3[k]-v)*t);
        const s=F.P(pt);
        g.setLineDash([4,4]); g.strokeStyle='rgba(13,148,136,.75)'; g.lineWidth=1;
        g.beginPath(); g.moveTo(L[0],L[1]); g.lineTo(s[0],s[1]); g.stroke(); g.setLineDash([]);
      });
    });
    const Lf=F.P(LENS_F), Lr=F.P(LENS_R);
    lbl(g,Lf[0]+16,Lf[1]+26,'前视 → +X','#0d9488','left');
    lbl(g,Lr[0]-16,Lr[1]+26,'后视 → −X','#0d9488','right');
    note(g,10,h-26,'双视轴测 · 前+后 关于 x=0 镜像 · 各俯 '+S.tilt+'° · 机身×2 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD);
    note(g,10,h-8,'立柱 φ'+S.colD+'×h'+S.colH+' + 法兰 φ'+S.flangeD+'×'+S.flangeH+' + 中座 '+S.mountW+'×'+S.mountL+' ×2');
  } else {
    // 中座 + 相机 (已移到立柱 +X 边缘)
    polyBox(g,F,MOUNT_F,'rgba(32,42,53,.9)',C('--edge'),1.1);
    bodyFaces(V.Is,F).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
    // 视向 (短射线, 截到 x=280)
    const L=F.P(LENS);
    FP.forEach(p3=>{
      let t=(280-LENS[0])/(p3[0]-LENS[0]);
      t=Math.max(0.05,Math.min(1,isFinite(t)&&t>0?t:1));
      const pt=LENS.map((v,k)=>v+(p3[k]-v)*t);
      const s=F.P(pt);
      g.setLineDash([4,4]); g.strokeStyle='rgba(13,148,136,.75)'; g.lineWidth=1;
      g.beginPath(); g.moveTo(L[0],L[1]); g.lineTo(s[0],s[1]); g.stroke(); g.setLineDash([]);
    });
    lbl(g,L[0]+20,L[1]+30,'→ +X 视向','#0d9488','left');
    note(g,10,h-26,'立柱 φ'+S.colD+'×h'+S.colH+' + 法兰 φ'+S.flangeD+'×'+S.flangeH);
    note(g,10,h-8,'相机 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD+' 俯角 '+S.tilt+'° (结构件为设计口径)');
  }
}
/* ── 发布 / 绑定 / 整图 ── */
function publish(id){
  const cv=document.getElementById(id), im=document.getElementById('i'+id.slice(1));
  if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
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
  g.fillText(MODE==='dual'
    ? '前后双视相机 (前视+后视 · 关于 x=0 对称) · 立柱 φ'+S.colD+'×h'+S.colH+' · 机身 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD+' ×2 俯角 '+S.tilt+'°'
    : '顶视相机 · 立柱 φ'+S.colD+'×h'+S.colH+' · 相机 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD+' 俯角 '+S.tilt+'°', pad, 32);
  const pos=[[pad,44+pad],[pad+cw+pad,44+pad],[pad,44+pad+ch+pad],[pad+cw+pad,44+pad+ch+pad]];
  ids.forEach((id,i)=>g.drawImage(document.getElementById(id),pos[i][0],pos[i][1],cw,ch));
  return cv;
}
function showAll(){
  const cv=composite();
  try{ cv.toBlob(function(b){
      if(navigator.clipboard&&window.ClipboardItem){
        navigator.clipboard.write([new ClipboardItem({'image/png':b})])
          .then(()=>{bCopy.textContent='✅ 已复制到剪贴板';setTimeout(()=>bCopy.textContent='📋 复制整图',1800);})
          .catch(()=>openBig(cv));
      } else openBig(cv);
  },'image/png'); }catch(e){ openBig(cv); }
}
function openBig(cv){
  const w=window.open(''); if(!w) return;
  const d=w.document; d.title='space/topcam 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
function applyMode(){
  const dual=MODE==='dual';
  const bS=document.getElementById('bSingle'), bD=document.getElementById('bDual');
  if(bS) bS.classList.toggle('on',!dual);
  if(bD) bD.classList.toggle('on',dual);
  const nm=document.getElementById('nm');
  if(nm) nm.textContent = dual ? '前后双视相机 (前视 + 后视 · 前后对称)' : '顶视相机 (具身智能第三视角)';
  const dt=document.getElementById('dualTag');
  if(dt) dt.style.display = dual ? '' : 'none';
  document.title = dual ? 'space/topcam · 前后双视相机 (前+后 · 对称) 三视图' : 'space/topcam · 顶视相机 Ø140 h328 · 相机 90×25×25 俯角 35°';
  [['cFr',drawFront],['cSd',drawSide],['cTp',drawTop],['cIs',drawIso]].forEach(([id,fn])=>{
    const host=document.getElementById(id).parentElement;
    if(host&&host.clientWidth>40&&host.clientHeight>40){ fn(); publish(id); }
  });
}
function setMode(m){ const v=(m==='dual')?'dual':'single'; if(v===MODE) return; MODE=v; applyMode(); }
addEventListener('load',()=>{
  setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);
  try{
    const s=parseFloat(Q.get('dualC')); document.getElementById('vDC').textContent=S.dualC;
    document.getElementById('vDG').textContent=S.dualGap;
    bSingle.onclick=()=>setMode('single');
    bDual.onclick=()=>setMode('dual');
  }catch(e){}
  applyMode();
});
bind('cFr',drawFront); bind('cSd',drawSide); bind('cTp',drawTop); bind('cIs',drawIso);
window.__TC={S,FP,XN,XF,YN,LENS,CC,CF,CR,LENS_F,LENS_R,CV,CVF,CVR,MOUNT_F,MOUNT_DF,MOUNT_DR,drawFront,drawSide,drawTop,drawIso,publish,applyMode,setMode};
window.__MODE=()=>MODE;
</script></body></html>"""

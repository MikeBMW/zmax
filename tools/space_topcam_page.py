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
    "src": "tools/web/tcp-ar.html · TCAM + axis1H (URDF joint_1 z=0.328)",
    "note": "立柱 Ø140 h328 (=1轴高) @ x0/y+250 · 法兰 Ø189×12 · 相机 D435 模板 90×25×25 俯角 35° FOV 87°×58°",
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
  <span class="tag">立柱 φ<span class="val" id="vD"></span> × 高 <span class="val" id="vH"></span> mm (1 轴高) · 法兰 φ<span class="val" id="vF"></span>×12 · 机身 <span class="val" id="vW"></span>×25×25 · 俯角 <span class="val" id="vT"></span>° · FOV <span class="val" id="vFH"></span>°×<span class="val" id="vFV"></span>°</span>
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
         bodyW:90,bodyH:25,bodyD:25,gap:6,tilt:35,fovH:87,fovV:58};
["colD","colH","colY","flangeD","flangeH","bodyW","bodyH","bodyD","gap","tilt","fovH","fovV"]
  .forEach(k=>{const v=parseFloat(Q.get(k)); if(isFinite(v)) S[k]=v;});
vD.textContent=S.colD; vH.textContent=S.colH; vF.textContent=S.flangeD;
vW.textContent=S.bodyW; vT.textContent=S.tilt; vFH.textContent=S.fovH; vFV.textContent=S.fovV;

const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
const R=S.colD/2, RF=S.flangeD/2, H=S.colH, CY=S.colY, FH=S.flangeH;
const TILT=S.tilt*Math.PI/180, CT=Math.cos(TILT), ST=Math.sin(TILT);
const ORG=[0,CY,H+S.gap];                                   // 相机局部原点 (立柱顶 +6)
function CW(p){ return [ORG[0]+p[0]*CT+p[2]*ST, ORG[1]+p[1], ORG[2]-p[0]*ST+p[2]*CT]; }
const CC=[[-S.bodyD/2,-S.bodyW/2,0],[S.bodyD/2,-S.bodyW/2,0],[S.bodyD/2,S.bodyW/2,0],[-S.bodyD/2,S.bodyW/2,0],
          [-S.bodyD/2,-S.bodyW/2,S.bodyH],[S.bodyD/2,-S.bodyW/2,S.bodyH],[S.bodyD/2,S.bodyW/2,S.bodyH],[-S.bodyD/2,S.bodyW/2,S.bodyH]]
         .map(CW);
const FACES=[[0,1,2,3],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]];
const BFILL=['#1d2733','#3f4d5c','#232f3c','#1b2430','#232f3c','#28323d'];
const LENS=CW([S.bodyD/2,0,S.bodyH/2]);
/* ── 视锥: 87°×58° 打到台面 z=0 的覆盖区 (与 tcp-ar.html drawTopCam 同式) ── */
const FWD=[CT,0,-ST], RGT=[0,1,0], UPV=[ST,0,CT];
const TH=Math.tan(S.fovH*Math.PI/360), TV=Math.tan(S.fovV*Math.PI/360);
function hitZ0(sx,sy){
  const d=[FWD[0]+RGT[0]*TH*sx+UPV[0]*TV*sy,
           FWD[1]+RGT[1]*TH*sx+UPV[1]*TV*sy,
           FWD[2]+RGT[2]*TH*sx+UPV[2]*TV*sy];
  if(d[2]>=-1e-9) return null;
  const t=-LENS[2]/d[2];
  return [LENS[0]+d[0]*t, LENS[1]+d[1]*t, 0];
}
const FP=[[-1,-1],[1,-1],[1,1],[-1,1]].map(s=>hitZ0(s[0],s[1]));
const XN=Math.min(...FP.map(p=>p[0])), XF=Math.max(...FP.map(p=>p[0]));
const YN=[Math.min(FP[0][1],FP[1][1]),Math.max(FP[0][1],FP[1][1])];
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
function bodyFaces(V2,F){
  return FACES.map((f,i)=>({i,p:f.map(k=>F.P(CC[k])),
      d:f.reduce((a,k)=>a+V2.d(CC[k]),0)/4})).sort((a,b)=>b.d-a.d);
}
/* ═════════════════ 主视: X–Z (沿 −Y 看) ═════════════════ */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad={l:150,r:64,t:58,b:110};
  const F=mkFit(V.Fr,[...COLTOP,...COLBOT,...FLBOT,...CC,LENS],w,h,pad);
  const A=(x,z)=>F.xy(x,z);
  const y0=A(0,0)[1];
  // 台面线 (到画布右缘 → 表示覆盖继续)
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(A(-RF-70,0)[0], y0); g.lineTo(w-8, y0); g.stroke();
  lbl(g,A(-RF-72,0)[0]+4,y0+14,'台面 z=0','#94a3b8','left');
  // 视锥先画 (压在柱体后面也无妨: 半透明虚线)
  const L=F.P(LENS);
  FP.forEach(p3=>{
    const s=F.P(p3);
    g.setLineDash([5,4]); g.strokeStyle='rgba(13,148,136,.75)'; g.lineWidth=1.1;
    g.beginPath(); g.moveTo(L[0],L[1]); g.lineTo(s[0],s[1]); g.stroke(); g.setLineDash([]);
  });
  // 法兰 + 立柱
  poly(g,[A(-RF,0),A(RF,0),A(RF,FH),A(-RF,FH)],'#202a35',C('--edge'),1.4);
  poly(g,[A(-R,FH),A(R,FH),A(R,H),A(-R,H)],C('--steel'),C('--edge'),1.6);
  g.fillStyle='rgba(255,255,255,.07)'; g.fillRect(A(-R*0.62,FH)[0],A(0,H)[1]+2,Math.max(3,R*0.42*F.s),(H-FH)*F.s-4);
  g.beginPath(); g.moveTo(...A(0,FH+4)); g.lineTo(...A(0,H));
  g.setLineDash([8,3,2,3]); g.strokeStyle='rgba(210,225,240,.8)'; g.lineWidth=1; g.stroke(); g.setLineDash([]);
  // 相机机身
  bodyFaces(V.Fr,F).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
  // 镜头点
  g.beginPath(); g.arc(L[0],L[1],Math.max(2.5,5*F.s),0,7); g.fillStyle=C('--lens'); g.fill();
  g.strokeStyle='#c9d1d9'; g.lineWidth=1; g.stroke();
  // 俯角弧
  const ax2=F.xy(LENS[0]+70*CT,LENS[2]-70*ST);
  g.setLineDash([3,3]); g.strokeStyle=C('--or'); g.lineWidth=1;
  g.beginPath(); g.moveTo(L[0],L[1]); g.lineTo(...F.xy(LENS[0]+105,LENS[2])); g.stroke(); g.setLineDash([]);
  const a1=Math.atan2(L[1]-ax2[1],ax2[0]-L[0]);
  g.beginPath(); g.arc(L[0],L[1],28,a1,0); g.strokeStyle=C('--or'); g.lineWidth=1.2; g.stroke();
  lbl(g,L[0]+34,L[1]+18,S.tilt+'° 俯角',C('--or'));
  // 相机标注 (左上引出)
  const bTop=F.P(CC[7]);
  lbl(g,bTop[0]-14,bTop[1]-26,'相机 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD,'#334155','right');
  leader(g,bTop[0]-12,bTop[1]-22,bTop[0]-2,bTop[1]-6);
  // 尺寸
  dimV(g,A(0,FH)[1],A(0,H)[1],A(-RF,0)[0]-26,'立柱 φ'+S.colD,-1);
  dimV(g,A(0,0)[1],A(0,H)[1],A(-RF,0)[0]-68,'高 '+S.colH+' (1轴高)',-1);
  dimH(g,A(-RF,0)[0],A(RF,0)[0],y0+40,'法兰 φ'+S.flangeD+'×'+S.flangeH);
  // 视锥注记 (右侧)
  lbl(g,w-12,A(0,0)[1]-14,'视锥 '+S.fovH+'°×'+S.fovV+'°','#0d9488','right');
  note(g,12,h-26,'主视 · 立柱 φ'+S.colD+' h'+S.colH+' (=1轴高 joint_1 z=0.328) · 法兰 φ'+S.flangeD+'×'+S.flangeH);
  note(g,12,h-8,'俯角 '+S.tilt+'° 朝 +X · 台面 z=0 覆盖: 近边 x≈'+Math.round(XN)+' / 远边 x≈'+Math.round(XF)+' mm');
}
/* ═════════════════ 左视: Y–Z (沿 +X 看, 看镜头面) ═════════════════ */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad={l:96,r:96,t:74,b:96};
  const F=mkFit(V.Sd,[...COLTOP,...COLBOT,...FLBOT,...CC,LENS],w,h,pad);
  const A=(y,z)=>F.xy(y,z);
  const y0=A(0,0)[1];
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(A(CY-RF-46,0)[0], y0); g.lineTo(A(CY+RF+46,0)[0], y0); g.stroke();
  poly(g,[A(CY-RF,0),A(CY+RF,0),A(CY+RF,FH),A(CY-RF,FH)],'#202a35',C('--edge'),1.4);
  poly(g,[A(CY-R,FH),A(CY+R,FH),A(CY+R,H),A(CY-R,H)],C('--steel'),C('--edge'),1.6);
  g.beginPath(); g.moveTo(...A(CY,FH+4)); g.lineTo(...A(CY,H));
  g.setLineDash([8,3,2,3]); g.strokeStyle='rgba(210,225,240,.8)'; g.lineWidth=1; g.stroke(); g.setLineDash([]);
  bodyFaces(V.Sd,F).forEach(o=>poly(g,o.p,BFILL[o.i],'#8aa0b8',1.1));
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
  lbl(g,bp[0]+30,bp[1]+22,'左IR · RGB · 右IR','#334155','left');
  lbl(g,bp[0]+30,bp[1]+38,'红点 = 红外投射器','#ef476f','left');
  // 尺寸
  dimH(g,A(CY-S.bodyW/2,H)[0],A(CY+S.bodyW/2,H)[0],A(0,H)[1]-26,'机身宽 '+S.bodyW);
  dimV(g,A(0,0)[1],A(0,H)[1],A(CY+RF,0)[0]+32,'高 '+S.colH,1);
  dimH(g,A(CY-RF,0)[0],A(CY+RF,0)[0],y0+38,'法兰 φ'+S.flangeD);
  note(g,12,h-26,'左视 · 沿 +X 看 ⇒ 镜头面朝向观察者 · 立柱 φ'+S.colD+' × h'+S.colH);
  note(g,12,h-8,'机身 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD+' 坐在 y=+'+S.colY+' 中线上 · 俯角 '+S.tilt+'°');
}
/* ═════════════════ 俯视: X–Y ═════════════════ */
function drawTop(){
  const {g,w,h}=setup('cTp');
  const pad={l:78,r:92,t:52,b:104};
  const near0=[XN,YN[0],0], near1=[XN,YN[1],0];
  const F=mkFit(V.Tp,[...COLTOP,...FLBOT,...CC,LENS,[XN,CY,0]],w,h,pad);
  const A=(x,y)=>F.xy(x,y);
  // 近边覆盖线 + 覆盖延伸箭头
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
  // 相机俯视投影 (顶面 25×90, 倾斜后沿 X 缩短)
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
  note(g,12,h-26,'俯视 · X 右 = 工作区 (+X) · Y 上 · 相机沿 X 投影 '+Math.round(S.bodyD*CT));
  note(g,12,h-8,'覆盖近边 x≈'+Math.round(XN)+' (宽 '+Math.round(YN[1]-YN[0])+') · 远边 x≈'+Math.round(XF)+' · 只画近区');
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
  const F=mkFit(V.Is,[...COLTOP,...COLBOT,...FLBOT,...CC,LENS],w,h,{l:74,r:66,t:44,b:76});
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
  // 相机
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
  g.fillText('顶视相机 · 立柱 φ'+S.colD+'×h'+S.colH+' · 相机 '+S.bodyW+'×'+S.bodyH+'×'+S.bodyD+' 俯角 '+S.tilt+'°', pad, 32);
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
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cSd',drawSide); bind('cTp',drawTop); bind('cIs',drawIso);
window.__TC={S,FP,XN,XF,YN,LENS,CC,drawFront,drawSide,drawTop,drawIso,publish};
</script></body></html>"""

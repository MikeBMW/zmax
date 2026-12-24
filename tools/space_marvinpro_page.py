#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/marvinpro 页面 — 双臂 + 顶视觉机器人 三视图 + 轴测 (端口 8888)

需求 (2026-12-23): 「https://www.tianjizn.com/products/marvin-pro/ 参考 tianji机器人
marvin-pro 双臂+顶视觉，做一个三视图。底盘用 /space/cart 的底盘，不要箱体」

几何真源:
    · 底盘: tools/space_cart_page.py SPEC — 600(X)×800(Y), 轮 φ150×4,
      轴距 500 / 轮距 560; 去掉 680 高箱体后保留下层移动底盘 (顶板 z=220, 轮心 z=75)
    · 上装: 参考天机 Marvin Pro 双臂 + 顶视觉: 中央立柱/肩梁 + 7-DOF×2 双臂 +
      头部前视 Gemini 335 / 后视 Gemini 335 / 侧视 Gemini 305 (俯仰可调)
    · 全部尺寸为本项目按参考外形定的结构口径, 标注在页面/SPEC 里
"""

SPEC = {
    "name": "双臂 + 顶视觉机器人 (Marvin Pro 参考 · 底盘无箱体 · M6S CCS-809 双臂)",
    "base_L": 600.0, "base_W": 800.0, "H": 1570.0,
    "deck_z0": 150.0, "deck_z1": 220.0, "deck_T": 70.0,
    "wheelD": 150.0, "wheelBase": 500.0, "wheelTrack": 560.0,
    "shoulder_y": 145.5, "shoulder_span": 291.0, "shoulder_z": 1290.0,
    "fixed_posts": {"count": 4, "xy_mm": [[-330, -365], [330, -365], [-330, 365], [330, 365]], "r": 20, "pad_r": 42, "h": 165},
    "arm_dof": 7, "arm_reach_mm": 809.0,
    "arm_urdf": "Marvin M6S CCS-809 (tianji Pro-m6-809-gripper / Marvin M6-S-CCS-809-V4.0 URDF + STL)",
    "arm_pose_left_deg": [61.2, -57.6, 125.1, 45.0, -74.8, 0.0, 90.0],
    "arm_pose_right_deg": [-60.8, -53.7, 28.0, -61.4, -18.9, -0.5, -88.5],
    "cam_z": 1500.0, "cam_pitch_deg": 35.0,
    "cam": "前视 Gemini 335 + 后视 Gemini 335 + 左右侧视 Gemini 305 ×2 (俯仰可调, 默认向下 35°)",
    "cameras": {
        "front": {"model": "Gemini 335", "size_mm": [90, 25, 30], "face": "+X", "x": 90.0, "z": 1500.0, "pitch_down_deg": 35.0, "mount_mm": 10.0},
        "rear": {"model": "Gemini 335", "size_mm": [90, 25, 30], "face": "-X", "x": -90.0, "z": 1500.0, "pitch_down_deg": 35.0, "mount_mm": 10.0},
        "side": {"model": "Gemini 305", "count": 2, "size_mm": [42, 42, 23], "face": "±Y", "x": 0.0, "y": 150.0, "z": 1500.0, "pitch_down_deg": 35.0, "recessed_active": True, "mount_mm": 0.0},
    },
    "src": "space_cart_page.SPEC (底盘 600×800 / 轮 φ150×4 / 轴距500 / 轮距560, 去箱体) + Marvin Pro 参考外形 + M6S CCS-809 URDF 真实网格",
    "note": "固定式底盘无箱体 (四角固定立柱 ×4, 轮子虚线示意); 中央立柱/基座/颈部/头部全部与底盘中心同轴 (x=0, 前后对称); 立柱宽 200/厚 150mm, 基座 300×200mm; 肩关节外露并抬高到立柱顶=脖颈交界高度 z=1290 (外伸连接座 + 同心关节毂, 连接点中线 x=0 与身体前后对称); 双臂 Marvin M6S CCS-809 URDF (7-DOF×2, 臂展 809); 方型头部 300×180×200, 前后对称 (x=0), 短颈 80mm; 前脸保留两枚圆形眼 (y=±84, z=1470, 位于头部上下对称线, 更低更靠近) + 中央 Gemini 335, 后视 Gemini 335 对称; 左右侧视 Gemini 305 内嵌于头部侧面不突出 (flush, 默认下俯 35°); 总高 1570mm, 相机高度 1500mm",
}

MARVIN_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/marvinpro · 双臂(M6S CCS-809) + Gemini 335/305 前/后/侧视机器人 (底盘无箱体)</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --body:#1b2732;--body2:#232f3c;--plate:#31404f;--edge:#7f95ad;
       --tyre:#161c24;--hub:#9aa5b1;--ink:#0f151b;--hmi:#38bdf8;--red:#ef4444;
       --shell:#eef2f6;--shell2:#e2e8ef;--shell3:#cfd8e3;--shellE:#8b98a6;
       --joint:#2b3441;--joint2:#3a4656;--teal:#0b7f8b}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1.06fr 1fr 1fr;grid-template-rows:1.05fr 0.58fr 0.78fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pTop{grid-row:span 2} #pCam{grid-column:1/4}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/marvinpro · <span id="nm">M6S CCS-809 双臂 + 前/后视 Gemini 335 + 侧视 Gemini 305</span></h1>
  <span class="tag">底盘 <span class="val">600 × 800</span> (无箱体) · 高 <span class="val" id="vH">1570</span> · 臂 <span class="val">M6S CCS-809 URDF · 7-DOF×2</span> · 头部 <span class="val">方型 300 · 前后对称 · 圆形眼 ×2 + Gemini 335 / 侧视 305 内嵌 · 相机高 1500 · 俯仰 35°↓</span></span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · 横向 Y / Z · 从 +X 看</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pTop"><h2>俯视图 (TOP) · X–Y · Z 向下看</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · X–Z · 沿 −Y 看</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIso"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p" id="pCam"><h2>头部相机特写 (放大) · 前视/后视 Gemini 335 + 侧视 Gemini 305 ×2 · 俯仰可调 (默认下俯 35°)</h2><canvas id="cCam"></canvas><img id="iCam" class="shot" alt="相机特写"></div>
</div>
<script>
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
const ARM_VIEWS=null;
/* ---------- 几何口径 (mm); X 前(+X 为机器人正面), Y 左(+)/右(-), Z 向上 ---------- */
const S={
  L:600, W:800, H:1570,
  deckZ0:150, deckZ1:220, wheelD:150, wheelR:75,
  wheelX:250, wheelY:280,
  ped:{x:[-100,100], y:[-150,150], z:[220,300]},
  col:{x:[-75,75],   y:[-100,100], z:[300,1290]},
  neck:{x:[-45,45],   y:[-45,45],  z:[1290,1370]},
  head:{x:[-90,90],   y:[-150,150], z:[1370,1570]},
  camZ:1500, camPitch:35, eyeY:84, eyeZ:1470,
  frontCam:{x:90, z:1500, W:90, H:25, D:30, mount:10, pitch:35},
  rearCam:{x:-90, z:1500, W:90, H:25, D:30, mount:10, pitch:35},
  sideCam:{x:0, y:150, z:1500, W:42, H:42, D:23, mount:0, pitch:35, recess:11},
  sh:{x:0, y:145.5, z:1290},
  fovX:520
};
vH.textContent=S.H;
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
function dimH(g,x1,x2,y,t){g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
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
  g.beginPath(); r=Math.max(0,Math.min(r,Math.abs(w)/2,Math.abs(h)/2));
  g.moveTo(x+r,y); g.arcTo(x+w,y,x+w,y+h,r); g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r); g.arcTo(x,y,x+w,y,r); g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}
}
function wheel(g,cx,cy,r){
  g.beginPath(); g.arc(cx,cy,r,0,7); g.fillStyle=C('--tyre'); g.fill();
  g.strokeStyle=C('--ink'); g.lineWidth=1.6; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.44,0,7); g.fillStyle='#28313c'; g.fill();
  g.strokeStyle='#4b5563'; g.lineWidth=1; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.16,0,7); g.fillStyle=C('--hub'); g.fill();
  for(let k=0;k<6;k++){ const a=k*Math.PI/3;
    g.beginPath(); g.moveTo(cx+r*0.18*Math.cos(a), cy+r*0.18*Math.sin(a));
    g.lineTo(cx+r*0.40*Math.cos(a), cy+r*0.40*Math.sin(a));
    g.strokeStyle='rgba(154,165,177,.55)'; g.lineWidth=1.2; g.stroke(); }
}
function wheelDashed(g,cx,cy,r){
  // 轮子用虚线示意 (固定式底盘, 仅作参考轮廓)
  g.save();
  g.setLineDash([5,4]);
  g.beginPath(); g.arc(cx,cy,r,0,Math.PI*2);
  g.fillStyle='rgba(127,149,173,.06)'; g.fill();
  g.strokeStyle='rgba(92,106,122,.85)'; g.lineWidth=1.5; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.46,0,Math.PI*2);
  g.strokeStyle='rgba(127,149,173,.7)'; g.lineWidth=1.15; g.stroke();
  for(let k=0;k<6;k++){ const a=k*Math.PI/3;
    g.beginPath(); g.moveTo(cx+r*0.18*Math.cos(a), cy+r*0.18*Math.sin(a));
    g.lineTo(cx+r*0.43*Math.cos(a), cy+r*0.43*Math.sin(a));
    g.strokeStyle='rgba(127,149,173,.62)'; g.lineWidth=1.05; g.stroke(); }
  g.beginPath(); g.arc(cx,cy,Math.max(1.6,r*0.12),0,Math.PI*2);
  g.strokeStyle='rgba(92,106,122,.8)'; g.lineWidth=1.1; g.stroke();
  g.restore();
}
function limb(g,p1,p2,w,fill,edge){
  g.lineCap='round';
  g.strokeStyle=edge||C('--shellE'); g.lineWidth=w+4;
  g.beginPath(); g.moveTo(p1[0],p1[1]); g.lineTo(p2[0],p2[1]); g.stroke();
  g.strokeStyle=fill||C('--shell'); g.lineWidth=w;
  g.beginPath(); g.moveTo(p1[0],p1[1]); g.lineTo(p2[0],p2[1]); g.stroke();
}
function joint(g,p,r,fill){
  g.beginPath(); g.arc(p[0],p[1],r+2.2,0,7); g.fillStyle=C('--shellE'); g.fill();
  g.beginPath(); g.arc(p[0],p[1],r,0,7); g.fillStyle=fill||C('--joint'); g.fill();
  g.strokeStyle='rgba(255,255,255,.38)'; g.lineWidth=1.2;
  g.beginPath(); g.arc(p[0],p[1],r*0.62,0,7); g.stroke();
  g.beginPath(); g.arc(p[0],p[1],r*0.22,0,7); g.fillStyle=C('--hub'); g.fill();
}
function tagText(g,text,x,y,color,align,size){
  g.font=(size||10)+'px ui-monospace,"Noto Sans CJK SC",monospace';
  g.textAlign=align||'left'; g.textBaseline='middle';
  g.lineWidth=3.6; g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText(text,x,y);
  g.fillStyle=color||C('--dim'); g.fillText(text,x,y);
}
const ARM_FILL={white:'#eef2f6',silver:'#c8d3df',black:'#2b3441'};
const ARM_EDGE={white:'#7f95ad',silver:'#8798ab',black:'#0f151b'};
function drawArmView(g,view,toScreen){
  if(!ARM_VIEWS||!ARM_VIEWS.arms||!ARM_VIEWS.arms[view]) return;
  const v=ARM_VIEWS.arms[view];
  const sides=view==='side'?['left']:['left','right'];
  g.save(); g.lineJoin='round';
  sides.forEach(side=>{
    const av=v[side]; if(!av) return;
    av.links.forEach(link=>{
      link.prims.forEach(pr=>{
        if(!pr.pts||pr.pts.length<3) return;
        g.beginPath();
        pr.pts.forEach((p,i)=>{
          const q=toScreen(p[0],p[1]);
          if(i) g.lineTo(q[0],q[1]); else g.moveTo(q[0],q[1]);
        });
        g.closePath();
        g.fillStyle=ARM_FILL[pr.mat]||ARM_FILL.white; g.fill();
        g.strokeStyle=ARM_EDGE[pr.mat]||ARM_EDGE.white; g.lineWidth=0.9; g.stroke();
      });
    });
  });
  g.restore();
}
function poly(g,pts,fill,stroke,lw){
  g.beginPath();
  pts.forEach((p,i)=>{ i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]); });
  g.closePath();
  if(fill){ g.fillStyle=fill; g.fill(); }
  if(stroke){ g.strokeStyle=stroke; g.lineWidth=lw||1; g.stroke(); }
}
function pitchArcPts(g,toScreen,ox,oz,dir,pitch,radius,col,label){
  const p=pitch*Math.PI/180, pts=[];
  for(let i=0;i<=20;i++){ const a=p*i/20; pts.push(toScreen(ox+dir*radius*Math.cos(a), oz-radius*Math.sin(a))); }
  g.save(); g.strokeStyle=col; g.fillStyle=col; g.lineWidth=1.35;
  g.beginPath(); pts.forEach((q,i)=>{ i?g.lineTo(q[0],q[1]):g.moveTo(q[0],q[1]); }); g.stroke();
  const q1=pts[pts.length-2], q2=pts[pts.length-1];
  const ang=Math.atan2(q2[1]-q1[1], q2[0]-q1[0]), sz=5.2;
  g.beginPath(); g.moveTo(q2[0],q2[1]);
  g.lineTo(q2[0]-sz*Math.cos(ang-0.45), q2[1]-sz*Math.sin(ang-0.45));
  g.lineTo(q2[0]-sz*Math.cos(ang+0.45), q2[1]-sz*Math.sin(ang+0.45));
  g.closePath(); g.fill(); g.restore();
  if(label){
    const mid=toScreen(ox+dir*radius*Math.cos(p*0.5), oz-radius*Math.sin(p*0.5));
    tagText(g,label,mid[0]+(dir>0?3:-3),mid[1]-10,col,dir>0?'left':'right',9);
  }
}
/* 侧视剖面: 可俯仰相机 (头面枢轴 ox,oz; dir=+1/-1 朝外) + 水平虚影 + 下俯 FOV */
function camProfile(g,toScreen,ox,oz,dir,pitch,D,H,mount,opt){
  opt=opt||{};
  const p=pitch*Math.PI/180, nx=dir*Math.cos(p), nz=-Math.sin(p), hx=dir*Math.sin(p), hz=Math.cos(p);
  const P=toScreen;
  const pt=(s,t)=>P(ox+nx*s+hx*t, oz+nz*s+hz*t);
  const pt0=(s,t)=>P(ox+dir*s, oz+t);
  // 水平 0° 虚影 (表示可调范围/可向下转动)
  if(opt.ghost!==false){
    g.save(); g.setLineDash([3,3]);
    poly(g,[pt0(mount,-H/2),pt0(mount+D,-H/2),pt0(mount+D,H/2),pt0(mount,H/2)],'rgba(56,189,248,.035)','rgba(56,189,248,.45)',1);
    g.restore();
  }
  // FOV 向下楔形
  if(opt.fovLen){
    const half=(opt.fovHalf||32.5)*Math.PI/180;
    const fc0=P(ox+nx*(mount+D), oz+nz*(mount+D));
    const a0=p-half, a1=p+half;
    const r1=P(ox+nx*(mount+D)+dir*opt.fovLen*Math.cos(a0), oz+nz*(mount+D)-opt.fovLen*Math.sin(a0));
    const r2=P(ox+nx*(mount+D)+dir*opt.fovLen*Math.cos(a1), oz+nz*(mount+D)-opt.fovLen*Math.sin(a1));
    g.save();
    g.beginPath(); g.moveTo(fc0[0],fc0[1]); g.lineTo(r1[0],r1[1]); g.lineTo(r2[0],r2[1]); g.closePath();
    g.fillStyle='rgba(56,189,248,.11)'; g.fill();
    g.strokeStyle='rgba(56,189,248,.58)'; g.lineWidth=1.05; g.setLineDash([4,3]); g.stroke();
    g.restore();
  }
  // 安装座
  poly(g,[P(ox,oz-H*0.28),pt(4,-H*0.28),pt(4,H*0.28),P(ox,oz+H*0.28)],C('--joint2'),C('--ink'),1);
  // 相机本体 (倾斜)
  poly(g,[pt(mount,-H/2),pt(mount+D,-H/2),pt(mount+D,H/2),pt(mount,H/2)],C('--body'),C('--edge'),1.35);
  // 镜头面 (朝外下方)
  const f0=pt(mount+D,-H/2), f1=pt(mount+D,H/2);
  g.strokeStyle=C('--hmi'); g.lineWidth=1.7;
  g.beginPath(); g.moveTo(f0[0],f0[1]); g.lineTo(f1[0],f1[1]); g.stroke();
  if(opt.lensRpx){
    const fc=P(ox+nx*(mount+D), oz+nz*(mount+D));
    g.beginPath(); g.arc(fc[0],fc[1],opt.lensRpx,0,7); g.fillStyle='#070c11'; g.fill();
    g.strokeStyle=C('--hmi'); g.lineWidth=1.2; g.stroke();
  }
  // 枢轴
  const pv=P(ox,oz);
  g.beginPath(); g.arc(pv[0],pv[1],3.6,0,7); g.fillStyle=C('--hmi'); g.fill();
  g.strokeStyle=C('--ink'); g.lineWidth=1; g.stroke();
  if(opt.arc!==false) pitchArcPts(g,P,ox,oz,dir,pitch,mount+D+22,opt.arcCol||C('--cy'),opt.arcLabel||'');
  return {face:P(ox+nx*(mount+D),oz+nz*(mount+D)), pivot:pv};
}
function gem335Face(g,cx,cy,s,wMM,hMM){
  const W=wMM*s, H=hMM*s;
  rrect(g,cx-W/2,cy-H/2,W,H,Math.min(6*s,5),C('--body'),C('--edge'),1.25);
  // Gemini 335: 双目基线 50mm (两枚立体镜头 ±25) + 中央 RGB + 小 IR 指示
  const lr=Math.max(1.4,Math.min(6.6,hMM*0.30)*s);
  [-25,25].forEach(dy=>{
    g.beginPath(); g.arc(cx+dy*s,cy,lr,0,7); g.fillStyle='#070c11'; g.fill();
    g.strokeStyle=C('--hmi'); g.lineWidth=1.15; g.stroke();
    g.beginPath(); g.arc(cx+dy*s,cy,lr*0.40,0,7); g.fillStyle='#38bdf8'; g.fill();
  });
  const rr=Math.max(1.0,Math.min(4.2,hMM*0.19)*s);
  g.beginPath(); g.arc(cx,cy,rr,0,7); g.fillStyle='#070c11'; g.fill();
  g.strokeStyle='#22c55e'; g.lineWidth=1.05; g.stroke();
  g.beginPath(); g.arc(cx+35*s,cy,Math.max(1.0,1.5*s),0,7); g.fillStyle='#ef4444'; g.fill();
}
function gem305Face(g,cx,cy,s,wMM,hMM){
  const W=(wMM||42)*s, H=(hMM||42)*s;
  rrect(g,cx-W/2,cy-H/2,W,H,Math.min(5*s,4),C('--body'),C('--edge'),1.25);
  // Gemini 305: 紧凑 42×42, 基线 18mm (两枚立体镜头 ±9) + 中央 RGB
  [-9,9].forEach(dx=>{
    const r=Math.max(1.5,Math.min(5.6,H*0.13),5.2*s);
    g.beginPath(); g.arc(cx+dx*s,cy,Math.min(r,Math.min(W,H)*0.19),0,7); g.fillStyle='#070c11'; g.fill();
    g.strokeStyle=C('--hmi'); g.lineWidth=1.1; g.stroke();
  });
  const rr=Math.max(0.9,Math.min(W,H)*0.055);
  g.beginPath(); g.arc(cx,cy,rr,0,7); g.fillStyle='#070c11'; g.fill();
  g.strokeStyle='#22c55e'; g.lineWidth=0.9; g.stroke();
}
function shoulderHub(g,cx,cy,r){
  g.beginPath(); g.arc(cx,cy,r*1.14,0,7); g.fillStyle=C('--shell3'); g.fill(); g.strokeStyle=C('--shellE'); g.lineWidth=1.4; g.stroke();
  g.beginPath(); g.arc(cx,cy,r,0,7); g.fillStyle=C('--joint2'); g.fill(); g.strokeStyle=C('--edge'); g.lineWidth=1.6; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.72,0,7); g.fillStyle='#4a5666'; g.fill(); g.strokeStyle='rgba(255,255,255,.35)'; g.lineWidth=1; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.42,0,7); g.fillStyle=C('--hub'); g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.18,0,7); g.fillStyle=C('--hmi'); g.fill();
  for(let k=0;k<8;k++){ const a=k*Math.PI/4; g.beginPath(); g.arc(cx+r*0.86*Math.cos(a), cy+r*0.86*Math.sin(a), Math.max(1.1,r*0.075),0,7); g.fillStyle='rgba(230,238,246,.85)'; g.fill(); }
}
function shoulderConnFront(g,U,V,s,sg){
  const y0=sg*94, y1=sg*146, z=S.sh.z;
  const xa=Math.min(U(y0),U(y1)), xb=Math.max(U(y0),U(y1));
  const hh=38*s;
  rrect(g,xa,V(z+38),xb-xa,2*hh,Math.min(8,7*s),C('--shell3'),C('--shellE'),1.3);
  g.strokeStyle='rgba(92,106,122,.55)'; g.lineWidth=1;
  g.beginPath(); g.moveTo(xa+2,V(z+14)); g.lineTo(xb-2,V(z+14)); g.stroke();
  g.beginPath(); g.moveTo(xa+2,V(z-14)); g.lineTo(xb-2,V(z-14)); g.stroke();
  const fx=U(sg*100), f2=U(sg*108);
  rrect(g,Math.min(fx,f2)-3,V(z+54),Math.abs(f2-fx)+6,108*s,4,C('--shell'),C('--shellE'),1.2);
}
function drawRoundEye(g,cx,cy,r){
  g.beginPath(); g.arc(cx,cy,r*1.22,0,7); g.fillStyle=C('--shell3'); g.fill(); g.strokeStyle=C('--shellE'); g.lineWidth=1.4; g.stroke();
  g.beginPath(); g.arc(cx,cy,r,0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle='#38bdf8'; g.lineWidth=1.7; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.62,0,7); g.fillStyle='#0a1a24'; g.fill(); g.strokeStyle='rgba(56,189,248,.55)'; g.lineWidth=1; g.stroke();
  g.beginPath(); g.arc(cx,cy,r*0.34,0,7); g.fillStyle='#38bdf8'; g.fill();
  g.beginPath(); g.arc(cx-r*0.35,cy-r*0.35,r*0.16,0,7); g.fillStyle='rgba(255,255,255,.85)'; g.fill();
}
/* 侧视 Gemini 305 内嵌头部侧面 (不突出): 主视剖面 (Y-Z) */
function drawSideCamFlushFront(g,U,V,s,sg){
  const sc=S.sideCam, p=sc.pitch*Math.PI/180, c=Math.cos(p), sn=Math.sin(p), hh=sc.H/2;
  const yF=sg*(S.head.y[1]-sc.recess), zF=sc.z;
  const yB=yF - sg*sc.D*c, zB=zF + sc.D*sn;
  const hy=sg*sn, hz=c;
  const P=(y,z)=>[U(y),V(z)];
  const pts=[P(yB-hy*hh,zB-hz*hh), P(yB+hy*hh,zB+hz*hh), P(yF+hy*hh,zF+hz*hh), P(yF-hy*hh,zF-hz*hh)];
  poly(g,pts,'#0c131b',C('--edge'),1.25);
  g.strokeStyle=C('--hmi'); g.lineWidth=1.6; g.beginPath(); g.moveTo(pts[3][0],pts[3][1]); g.lineTo(pts[2][0],pts[2][1]); g.stroke();
  g.beginPath(); g.arc(U(yF),V(zF),Math.max(1.3,4.8*s),0,7); g.fillStyle='#38bdf8'; g.fill();
}
/* 侧视 Gemini 305 内嵌头部侧面: 俯视 (X-Y) */
function drawSideCamFlushTop(g,U,V,s,sg){
  const sc=S.sideCam, p=sc.pitch*Math.PI/180, c=Math.cos(p), sn=Math.sin(p), hh=sc.H/2;
  const yF=sg*(S.head.y[1]-sc.recess);
  const yB=yF - sg*sc.D*c;
  const ys=[yF-sg*sn*hh, yF+sg*sn*hh, yB-sg*sn*hh, yB+sg*sn*hh];
  const yMin=Math.min(...ys), yMax=Math.max(...ys);
  const x0=sc.x-sc.W/2, x1=sc.x+sc.W/2;
  rrect(g,U(x0),V(yMax),U(x1)-U(x0),V(yMin)-V(yMax),3,'#0c131b',C('--edge'),1.15);
  g.strokeStyle=C('--hmi'); g.lineWidth=1.4; const yf=V(yF);
  g.beginPath(); g.moveTo(U(x0+2),yf); g.lineTo(U(x1-2),yf); g.stroke();
  [-9,9].forEach(dx=>{
    g.beginPath(); g.arc(U(sc.x+dx),yf,Math.max(1.1,3.4*s),0,7); g.fillStyle='#070c11'; g.fill();
    g.strokeStyle=C('--hmi'); g.lineWidth=0.9; g.stroke();
  });
}
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=64,padR=100,padT=44,padB=92;
  const Y0=-535,Y1=535,Z0=0,Z1=S.H+28;
  const s=Math.min((w-padL-padR)/(Y1-Y0),(h-padT-padB)/(Z1-Z0));
  const ux=padL+(w-padL-padR-(Y1-Y0)*s)/2;
  const vy=padT+(h-padT-padB-(Z1-Z0)*s)/2;
  const U=v=>ux+(v-Y0)*s, V=v=>vy+(Z1-v)*s;
  const yb=V(0), P2=(u,v)=>[U(u),V(v)];
  g.strokeStyle='#c6ced8'; g.lineWidth=1; g.beginPath(); g.moveTo(U(Y0)+8,yb); g.lineTo(U(Y1)-8,yb); g.stroke();
  drawArmView(g,'front',P2);
  [-S.wheelY,S.wheelY].forEach(yy=>{ wheelDashed(g,U(yy),V(S.wheelR),S.wheelR*s); });
  [-365,365].forEach(yy=>{
    rrect(g,U(yy-42),V(14),U(yy+42)-U(yy-42),V(0)-V(14),2,C('--hub'),C('--ink'),1.2);
    rrect(g,U(yy-20),V(165),U(yy+20)-U(yy-20),V(14)-V(165),4,'#9aa6b2',C('--edge'),1.4);
    rrect(g,U(yy-32),V(160),U(yy+32)-U(yy-32),V(132)-V(160),3,'#7f8c9c',C('--edge'),1.1);
  });
  rrect(g,U(-400),V(S.deckZ1),U(400)-U(-400),V(S.deckZ0)-V(S.deckZ1),5,C('--plate'),C('--edge'),1.8);
  g.fillStyle='rgba(127,149,173,.45)'; g.fillRect(U(-400),V(S.deckZ1),U(400)-U(-400),2);
  // 中央基座 / 立柱 (宽 200) / 外露肩关节 / 颈 / 方形头部
  rrect(g,U(S.ped.y[0]),V(S.ped.z[1]),U(S.ped.y[1])-U(S.ped.y[0]),V(S.ped.z[0])-V(S.ped.z[1]),5,C('--shell2'),C('--shellE'),1.4);
  rrect(g,U(S.col.y[0]),V(S.col.z[1]),U(S.col.y[1])-U(S.col.y[0]),V(S.col.z[0])-V(S.col.z[1]),10,C('--shell'),C('--shellE'),1.6);
  g.fillStyle='rgba(139,152,166,.22)'; g.fillRect(U(S.col.y[0]+12),V(S.col.z[1]-20),18,V(S.col.z[0]+30)-V(S.col.z[1]-20));
  rrect(g,U(-58),V(1040),U(58)-U(-58),V(360)-V(1040),8,'rgba(0,0,0,0)',C('rgba(139,152,166,.5)'),1);
  [420,520,620,720,820,920].forEach(zz=>{
    g.strokeStyle='rgba(139,152,166,.35)'; g.lineWidth=1;
    g.beginPath(); g.moveTo(U(-34),V(zz)); g.lineTo(U(34),V(zz)); g.stroke();
  });
  [1,-1].forEach(sg=>shoulderConnFront(g,U,V,s,sg));
  shoulderHub(g,U(-S.sh.y),V(S.sh.z),Math.max(5,40*s));
  shoulderHub(g,U( S.sh.y),V(S.sh.z),Math.max(5,40*s));
  rrect(g,U(S.neck.y[0]),V(S.neck.z[1]),U(S.neck.y[1])-U(S.neck.y[0]),V(S.neck.z[0])-V(S.neck.z[1]),4,C('--joint'),C('--ink'),1.2);
  // 方形头部 (300×180×180; 前后对称) + 黑面板 + 侧视内嵌 + 前视 Gemini335 + 圆形眼×2
  {
    const hd=S.head;
    rrect(g,U(hd.y[0]),V(hd.z[1]),U(hd.y[1])-U(hd.y[0]),V(hd.z[0])-V(hd.z[1]),4,C('--shell'),C('--shellE'),1.7);
    // 顶部/侧边方型倒角线
    g.strokeStyle='rgba(139,152,166,.45)'; g.lineWidth=1;
    g.beginPath(); g.moveTo(U(hd.y[0]+6),V(hd.z[1]-6)); g.lineTo(U(hd.y[1]-6),V(hd.z[1]-6)); g.stroke();
    rrect(g,U(-139),V(hd.z[1]-14),U(139)-U(-139),V(hd.z[0]+14)-V(hd.z[1]-14),3,C('--body'),C('--edge'),1.25);
    [1,-1].forEach(sg=>drawSideCamFlushFront(g,U,V,s,sg));
    const fc=S.frontCam, p=fc.pitch*Math.PI/180;
    const drop=(fc.mount+fc.D)*Math.sin(p), hProj=fc.H*Math.cos(p), zc=fc.z-drop;
    g.save(); g.setLineDash([4,3]);
    rrect(g,U(-fc.W/2),V(fc.z+fc.H/2),U(fc.W/2)-U(-fc.W/2),V(fc.z-fc.H/2)-V(fc.z+fc.H/2),4,'rgba(56,189,248,.04)','rgba(56,189,248,.5)',1);
    g.restore();
    gem335Face(g,U(0),V(zc),s,fc.W,hProj);
    const ax=U(fc.W/2+14), ay0=V(fc.z), ay1=V(zc);
    g.strokeStyle=C('--cy'); g.fillStyle=C('--cy'); g.lineWidth=1.2; arrow(g,ax,ay0,ax,ay1,4.4);
    tagText(g,'35°↓',ax+4,(ay0+ay1)/2,C('--cy'),'left',8.5);
    // 前部两边圆形眼
    [-S.eyeY,S.eyeY].forEach(yy=>drawRoundEye(g,U(yy),V(S.eyeZ),Math.max(4,22*s)));
  }
  tagText(g,'前视 Gemini 335 + 圆形眼 ×2 · 俯仰 35°↓',U(0),V(S.H+10)-12,C('--cy'),'center',10);
  tagText(g,'侧视 305 内嵌 ×2 · 俯仰 35°↓',U(105),V(1344),C('--cy'),'left',9);
  tagText(g,'头宽 300',U(S.head.y[1])+8,V(1392),C('--dim'),'left',9);
  tagText(g,'固定式底盘 (无箱体 · 轮子虚线示意)',U(0),V(176)+28,C('--dim'),'center',10);
  dimH(g,U(-400),U(400),yb+34,'底盘宽 800 mm');
  dimV(g,V(0),V(S.H),U(Y1)-16,'总高 '+S.H+' mm',1);
  dimV(g,V(0),V(220),U(Y0)+18,'底盘 220',-1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,"Noto Sans CJK SC",monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('主视 · 横向 Y / Z · 从 +X 看 · 总高 1570 · 方头 300 · 身体 200 · 肩关节外露 · 相机高 1500 · 前/后视 Gemini 335 + 侧视 305 内嵌 (下俯35°)', 12, h-10, w-24);
}
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=54,padR=62,padT=30,padB=50;
  const X0=-440,X1=560,Z0=0,Z1=S.H+42;
  const s=Math.min((w-padL-padR)/(X1-X0),(h-padT-padB)/(Z1-Z0));
  const ux=padL+(w-padL-padR-(X1-X0)*s)/2;
  const vy=padT+(h-padT-padB-(Z1-Z0)*s)/2;
  const U=v=>ux+(v-X0)*s, V=v=>vy+(Z1-v)*s;
  const yb=V(0), P2=(u,v)=>[U(u),V(v)];
  g.strokeStyle='#c6ced8'; g.lineWidth=1; g.beginPath(); g.moveTo(U(X0)+4,yb); g.lineTo(U(X1)-4,yb); g.stroke();
  drawArmView(g,'side',P2);
  [-S.wheelX,S.wheelX].forEach(xx=>{ wheelDashed(g,U(xx),V(S.wheelR),S.wheelR*s); });
  [-330,330].forEach(xx=>{
    rrect(g,U(xx-42),V(14),U(xx+42)-U(xx-42),V(0)-V(14),2,C('--hub'),C('--ink'),1.2);
    rrect(g,U(xx-20),V(165),U(xx+20)-U(xx-20),V(14)-V(165),4,'#9aa6b2',C('--edge'),1.4);
    rrect(g,U(xx-32),V(160),U(xx+32)-U(xx-32),V(132)-V(160),3,'#7f8c9c',C('--edge'),1.1);
  });
  rrect(g,U(-300),V(S.deckZ1),U(300)-U(-300),V(S.deckZ0)-V(S.deckZ1),5,C('--plate'),C('--edge'),1.8);
  // 基座 / 立柱 / 外露肩关节 / 短颈 / 方形头
  rrect(g,U(S.ped.x[0]),V(S.ped.z[1]),U(S.ped.x[1])-U(S.ped.x[0]),V(S.ped.z[0])-V(S.ped.z[1]),5,C('--shell2'),C('--shellE'),1.4);
  rrect(g,U(S.col.x[0]),V(S.col.z[1]),U(S.col.x[1])-U(S.col.x[0]),V(S.col.z[0])-V(S.col.z[1]),10,C('--shell'),C('--shellE'),1.6);
  g.fillStyle='rgba(139,152,166,.22)'; g.fillRect(U(S.col.x[0])+4,V(S.col.z[1]-20),8,V(S.col.z[0]+30)-V(S.col.z[1]-20));
  shoulderHub(g,U(S.sh.x),V(S.sh.z),Math.max(5,40*s));
  tagText(g,'肩关节外露',U(S.sh.x)+10,V(S.sh.z),C('--cy'),'left',9);
  rrect(g,U(S.neck.x[0]),V(S.neck.z[1]),U(S.neck.x[1])-U(S.neck.x[0]),V(S.neck.z[0])-V(S.neck.z[1]),4,C('--joint'),C('--ink'),1.2);
  {
    const hd=S.head;
    rrect(g,U(hd.x[0]),V(hd.z[1]),U(hd.x[1])-U(hd.x[0]),V(hd.z[0])-V(hd.z[1]),4,C('--shell'),C('--shellE'),1.6);
    // 前后对称黑色端面 (各 8mm)
    rrect(g,U(hd.x[1]-8),V(hd.z[1]-6),8*s,V(hd.z[0]+6)-V(hd.z[1]-6),2,C('--body'),C('--edge'),1.1);
    rrect(g,U(hd.x[0]),V(hd.z[1]-6),8*s,V(hd.z[0]+6)-V(hd.z[1]-6),2,C('--body'),C('--edge'),1.1);
    // 侧面内嵌 Gemini 305 (flush, 不突出)
    const sc=S.sideCam, p=sc.pitch*Math.PI/180, hProj=sc.H*Math.cos(p);
    rrect(g,U(sc.x-sc.W/2-3),V(sc.z+hProj/2+3),(sc.W+6)*s,V(sc.z-hProj/2-3)-V(sc.z+hProj/2+3),3,C('--shell3'),C('--shellE'),1.1);
    gem305Face(g,U(sc.x),V(sc.z),s,sc.W,hProj);
    tagText(g,'侧视 305 内嵌',U(42),V(1340),C('--cy'),'left',9);
  }
  camProfile(g,P2, S.frontCam.x, S.frontCam.z, +1, S.frontCam.pitch, S.frontCam.D, S.frontCam.H, S.frontCam.mount,
    {fovLen:280, fovHalf:32.5, arc:true, lensRpx:2.4, arcLabel:'35°↓'});
  camProfile(g,P2, S.rearCam.x, S.rearCam.z, -1, S.rearCam.pitch, S.rearCam.D, S.rearCam.H, S.rearCam.mount,
    {fovLen:240, fovHalf:32.5, arc:true, lensRpx:2.4, arcLabel:'35°↓'});
  tagText(g,'前视 335 · 35°↓',U(150),V(1586),C('--cy'),'left',9);
  tagText(g,'后视 335 · 35°↓',U(-180),V(1586),C('--cy'),'right',9);
  dimH(g,U(-300),U(300),yb+22,'底盘长 600');
  dimV(g,V(0),V(S.H),U(X1)-10,'总高 1570',1);
  dimV(g,V(0),V(S.camZ),U(X0)+10,'相机 1500',-1);
  g.fillStyle=C('--dim'); g.font='10px ui-monospace,"Noto Sans CJK SC",monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · X–Z · 沿 −Y 看 · 前脸+X在右 · 方头 300 前后对称(x中心0) · 短颈 · 身体 200 · 侧视305内嵌 · 相机高 1500', 10, h-9, w-20);
}
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=64,padR=88,padT=44,padB=92;
  const X0=-400,X1=660,Y0=-535,Y1=535;
  const s=Math.min((w-padL-padR)/(X1-X0),(h-padT-padB)/(Y1-Y0));
  const ux=padL+(w-padL-padR-(X1-X0)*s)/2;
  const vy=padT+(h-padT-padB-(Y1-Y0)*s)/2;
  const U=v=>ux+(v-X0)*s, V=v=>vy+(Y1-v)*s;
  drawArmView(g,'top',(u,v)=>[U(u),V(v)]);
  [[-S.wheelX,-S.wheelY],[-S.wheelX,S.wheelY],[S.wheelX,-S.wheelY],[S.wheelX,S.wheelY]].forEach(([xx,yy])=>{
    rrect(g,U(xx-45),V(yy+60),U(xx+45)-U(xx-45),V(yy-60)-V(yy+60),6,'rgba(22,28,36,.18)','rgba(60,72,86,.55)',1);
    g.setLineDash([3,3]); g.strokeStyle='rgba(60,72,86,.55)'; g.lineWidth=1;
    g.beginPath(); g.moveTo(U(xx-45),V(yy)); g.lineTo(U(xx+45),V(yy)); g.stroke(); g.setLineDash([]);
  });
  [[-330,-365],[330,-365],[-330,365],[330,365]].forEach(([xx,yy])=>{
    g.save(); g.setLineDash([4,3]);
    g.beginPath(); g.arc(U(xx),V(yy),42*s,0,7); g.fillStyle='rgba(154,165,177,.16)';
    g.fill(); g.strokeStyle='rgba(92,106,122,.7)'; g.lineWidth=1.1; g.stroke(); g.restore();
    g.beginPath(); g.arc(U(xx),V(yy),20*s,0,7); g.fillStyle='#9aa6b2'; g.fill();
    g.strokeStyle=C('--edge'); g.lineWidth=1.3; g.stroke();
    g.beginPath(); g.arc(U(xx),V(yy),8*s,0,7); g.fillStyle=C('--hub'); g.fill();
    g.strokeStyle=C('--ink'); g.lineWidth=0.9; g.stroke();
  });
  rrect(g,U(-300),V(400),U(300)-U(-300),V(-400)-V(400),8,C('--plate'),C('--edge'),1.8);
  rrect(g,U(-280),V(380),U(280)-U(-280),V(-380)-V(380),6,null,'rgba(127,149,173,.35)',1);
  [[-270,-370],[-270,370],[270,-370],[270,370]].forEach(([xx,yy])=>{
    g.beginPath(); g.arc(U(xx),V(yy),Math.max(1.6,4*s),0,7); g.fillStyle='rgba(154,165,177,.7)'; g.fill();
  });
  // FOV (前/后 Gemini 335 下俯35°; 侧视 305 内嵌不画外凸 FOV)
  g.save();
  g.beginPath(); g.moveTo(U(125),V(0)); g.lineTo(U(480),V(315)); g.lineTo(U(480),V(-315)); g.closePath();
  g.fillStyle='rgba(56,189,248,.08)'; g.strokeStyle='rgba(56,189,248,.55)'; g.lineWidth=1.1; g.setLineDash([5,4]); g.fill(); g.stroke();
  g.beginPath(); g.moveTo(U(-125),V(0)); g.lineTo(U(-360),V(315)); g.lineTo(U(-360),V(-315)); g.closePath();
  g.fillStyle='rgba(56,189,248,.07)'; g.strokeStyle='rgba(56,189,248,.45)'; g.lineWidth=1; g.setLineDash([5,4]); g.fill(); g.stroke();
  g.restore();
  // 基座 / 立柱 / 颈 / 方形头
  rrect(g,U(S.ped.x[0]),V(S.ped.y[1]),U(S.ped.x[1])-U(S.ped.x[0]),V(S.ped.y[0])-V(S.ped.y[1]),7,C('--shell2'),C('--shellE'),1.3);
  rrect(g,U(S.col.x[0]),V(S.col.y[1]),U(S.col.x[1])-U(S.col.x[0]),V(S.col.y[0])-V(S.col.y[1]),9,C('--shell'),C('--shellE'),1.5);
  rrect(g,U(S.neck.x[0]),V(S.neck.y[1]),U(S.neck.x[1])-U(S.neck.x[0]),V(S.neck.y[0])-V(S.neck.y[1]),4,C('--joint'),C('--ink'),1.2);
  {
    const hd=S.head;
    rrect(g,U(hd.x[0]),V(hd.y[1]),U(hd.x[1])-U(hd.x[0]),V(hd.y[0])-V(hd.y[1]),4,C('--shell'),C('--shellE'),1.55);
    // 前后对称黑色端面
    rrect(g,U(hd.x[1]-7),V(hd.y[1]-6),7*s,V(hd.y[0]+6)-V(hd.y[1]-6),2,C('--body'),C('--edge'),1.05);
    rrect(g,U(hd.x[0]),V(hd.y[1]-6),7*s,V(hd.y[0]+6)-V(hd.y[1]-6),2,C('--body'),C('--edge'),1.05);
    // 侧视 305 内嵌 (不突出)
    [1,-1].forEach(sg=>drawSideCamFlushTop(g,U,V,s,sg));
  }
  // 外露肩关节 ×2
  [1,-1].forEach(sg=>{
    const y0=sg*100, y1=sg*S.sh.y, yA=Math.min(y0,y1), yB=Math.max(y0,y1);
    rrect(g,U(-28),V(yB),U(28)-U(-28),V(yA)-V(yB),3,C('--shell3'),C('--shellE'),1.15);
    const cx=U(S.sh.x), cy=V(sg*S.sh.y), r=Math.max(5,40*s);
    g.beginPath(); g.arc(cx,cy,r*1.14,0,7); g.fillStyle=C('--shell3'); g.fill(); g.strokeStyle=C('--shellE'); g.lineWidth=1.2; g.stroke();
    g.beginPath(); g.arc(cx,cy,r,0,7); g.fillStyle=C('--joint2'); g.fill(); g.strokeStyle=C('--edge'); g.lineWidth=1.3; g.stroke();
    g.beginPath(); g.arc(cx,cy,r*0.62,0,7); g.fillStyle=C('--hub'); g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1; g.stroke();
    g.beginPath(); g.arc(cx,cy,r*0.24,0,7); g.fillStyle=C('--hmi'); g.fill();
  });
  // 前视 / 后视 Gemini 335 (朝 +X / -X)
  {
    const fc=S.frontCam, p=fc.pitch*Math.PI/180, c0=Math.cos(p);
    const x0=fc.x+fc.mount*0.92, x1=fc.x+(fc.mount+fc.D)*c0;
    g.save(); g.setLineDash([3,3]);
    rrect(g,U(x0),V(fc.W/2),U(fc.x+fc.mount+fc.D)-U(x0),V(-fc.W/2)-V(fc.W/2),4,'rgba(56,189,248,.03)','rgba(56,189,248,.45)',1);
    g.restore();
    rrect(g,U(x0),V(fc.W/2),U(x1)-U(x0),V(-fc.W/2)-V(fc.W/2),4,C('--body'),C('--edge'),1.15);
    [-25,25].forEach(dy=>{ g.beginPath(); g.arc(U(x1-2),V(dy),Math.max(1.4,6*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle=C('--hmi'); g.lineWidth=1; g.stroke(); });
    g.beginPath(); g.arc(U(x1-2),V(0),Math.max(1.1,3.4*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle='#22c55e'; g.lineWidth=0.9; g.stroke();
  }
  {
    const rc=S.rearCam, p=rc.pitch*Math.PI/180, c0=Math.cos(p);
    const x0=rc.x-(rc.mount+rc.D)*c0, x1=rc.x-rc.mount*0.92;
    g.save(); g.setLineDash([3,3]);
    rrect(g,U(rc.x-(rc.mount+rc.D)),V(rc.W/2),U(x1)-U(rc.x-(rc.mount+rc.D)),V(-rc.W/2)-V(rc.W/2),4,'rgba(56,189,248,.03)','rgba(56,189,248,.45)',1);
    g.restore();
    rrect(g,U(x0),V(rc.W/2),U(x1)-U(x0),V(-rc.W/2)-V(rc.W/2),4,C('--body'),C('--edge'),1.15);
    [-25,25].forEach(dy=>{ g.beginPath(); g.arc(U(x0+2),V(dy),Math.max(1.4,6*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle=C('--hmi'); g.lineWidth=1; g.stroke(); });
    g.beginPath(); g.arc(U(x0+2),V(0),Math.max(1.1,3.4*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle='#22c55e'; g.lineWidth=0.9; g.stroke();
  }
  tagText(g,'头宽 300',U(S.sideCam.x),V(0),C('--dim'),'center',9);
  tagText(g,'肩关节外露',U(0),V(185),C('--cy'),'center',9);
  tagText(g,'前脸 +X',U(350),V(-375),C('--dim'),'center',10);
  tagText(g,'固定立柱 ×4 · 轮子虚线示意',U(-330),V(480),C('--dim'),'left',9);
  dimH(g,U(-300),U(300),V(-400)+28,'底盘长 600 mm');
  dimV(g,V(400),V(-400),U(X1)-18,'底盘宽 800 mm',1);
  dimV(g,V(280),V(-280),U(-300)-22,'轮距 560',-1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,"Noto Sans CJK SC",monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视 · X–Y · +X 在右 · 方头 300 前后对称 · 前/后视 335 + 侧视 305 内嵌(不突出) · 相机高1500 · 身体200 · 肩关节外露×2', 12, h-10, w-24);
}
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P0=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const corners=[[-375,-420,0],[400,420,0],[-375,420,S.H+30],[400,-420,S.H+30]];
  const pts=corners.map(p=>P0(p[0],p[1],p[2]));
  const armIsoPts=[];
  if(ARM_VIEWS&&ARM_VIEWS.arms&&ARM_VIEWS.arms.iso){
    Object.values(ARM_VIEWS.arms.iso).forEach(av=>av.links.forEach(l=>l.prims.forEach(pr=>pr.pts.forEach(p=>armIsoPts.push(p)))));
  }
  armIsoPts.forEach(p=>pts.push(p));
  const xs=pts.map(q=>q[0]), ys=pts.map(q=>q[1]);
  const minX=Math.min(...xs), maxX=Math.max(...xs), minY=Math.min(...ys), maxY=Math.max(...ys);
  const padT=30, padB=30;
  const s=Math.min((w-34)/(maxX-minX),(h-padT-padB)/(maxY-minY));
  const ox=(w-(maxX-minX)*s)/2-minX*s;
  const oy=padT+(h-padT-padB-(maxY-minY)*s)/2-minY*s;
  const M=(x,y,z)=>{const q=P0(x,y,z);return [ox+q[0]*s,oy+q[1]*s];};
  const M2=(u,v)=>[ox+u*s,oy+v*s];
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]);}); g.closePath();
    if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();}};
  const box=(x0,x1,y0,y1,z0,z1,cTop,cX,cY,st,lw)=>{
    face([M(x1,y0,z0),M(x1,y1,z0),M(x1,y1,z1),M(x1,y0,z1)],cX,st,lw);
    face([M(x0,y1,z0),M(x1,y1,z0),M(x1,y1,z1),M(x0,y1,z1)],cY,st,lw);
    face([M(x0,y0,z1),M(x1,y0,z1),M(x1,y1,z1),M(x0,y1,z1)],cTop,st,lw);
  };
  const obox=(cc,ax,ay,az,hx,hy,hz,cols,st,lw)=>{
    const axes=[ax,ay,az];
    const corner=(sx,sy,sz)=>M(cc[0]+ax[0]*sx*hx+ay[0]*sy*hy+az[0]*sz*hz,
                               cc[1]+ax[1]*sx*hx+ay[1]*sy*hy+az[1]*sz*hz,
                               cc[2]+ax[2]*sx*hx+ay[2]*sy*hy+az[2]*sz*hz);
    const defs=[{idx:0,sg:1,col:cols[0]},{idx:1,sg:1,col:cols[1]},{idx:2,sg:1,col:cols[2]},
                {idx:0,sg:-1,col:cols[0]},{idx:1,sg:-1,col:cols[1]},{idx:2,sg:-1,col:cols[2]}];
    defs.forEach(d=>{
      const n=[axes[d.idx][0]*d.sg,axes[d.idx][1]*d.sg,axes[d.idx][2]*d.sg];
      if(n[0]+n[1]+n[2]<=0.02) return;
      const idxs=[[-1,-1],[1,-1],[1,1],[-1,1]];
      const q=idxs.map(([a,b])=>{ const sv=[0,0,0]; const oth=[0,1,2].filter(k=>k!==d.idx);
        sv[oth[0]]=a; sv[oth[1]]=b; sv[d.idx]=d.sg; return corner(sv[0],sv[1],sv[2]); });
      face(q,d.col,st,lw);
    });
  };
  drawArmView(g,'iso',(u,v)=>M2(u,v));
  g.save(); g.translate((w)*0.5,(h)*0.82); g.scale(1,0.26);
  g.beginPath(); g.arc(0,0,Math.min(w,h)*0.30,0,7); g.fillStyle='rgba(15,23,42,.06)'; g.fill(); g.restore();
  [[-330,-365],[330,-365],[-330,365],[330,365]].forEach(([xx,yy])=>{
    box(xx-20,xx+20,yy-20,yy+20,14,165,'#9aa6b2','#7f8c9c','#a9b4c0',C('--edge'),1.1);
    box(xx-42,xx+42,yy-42,yy+42,0,14,C('--hub'),'#202833','#28313c',C('--ink'),1.0);
  });
  [[-S.wheelX,-S.wheelY],[-S.wheelX,S.wheelY],[S.wheelX,-S.wheelY],[S.wheelX,S.wheelY]].forEach(([xx,yy])=>{
    const c0=M(xx,yy,S.wheelR);
    const rx=S.wheelR*s*0.72, ry=S.wheelR*s*0.90;
    g.save(); g.setLineDash([4,3]);
    g.beginPath(); g.ellipse(c0[0],c0[1],rx,ry,0,0,7);
    g.fillStyle='rgba(127,149,173,.06)'; g.fill();
    g.strokeStyle='rgba(92,106,122,.85)'; g.lineWidth=1.25; g.stroke();
    g.beginPath(); g.ellipse(c0[0],c0[1],rx*0.40,ry*0.40,0,0,7);
    g.strokeStyle='rgba(127,149,173,.7)'; g.lineWidth=1.0; g.stroke();
    g.restore();
  });
  // 底盘 / 基座 / 立柱 / 外露肩关节 / 颈 / 方形头
  box(-300,300,-400,400,S.deckZ0,S.deckZ1,C('--plate'),'#28323d','#1f2832',C('--edge'),1.3);
  box(S.ped.x[0],S.ped.x[1],S.ped.y[0],S.ped.y[1],S.ped.z[0],S.ped.z[1],C('--shell2'),'#c4ceda','#d4dde7',C('--shellE'),1.1);
  box(S.col.x[0],S.col.x[1],S.col.y[0],S.col.y[1],S.col.z[0],S.col.z[1],C('--shell'),'#d8e0e9','#e6ecf2',C('--shellE'),1.2);
  [1,-1].forEach(sg=>{
    const yA=Math.min(sg*S.col.y[1],sg*S.sh.y), yB=Math.max(sg*S.col.y[1],sg*S.sh.y);
    box(-30,30,yA,yB,S.sh.z-38,S.sh.z+38,C('--shell3'),'#b7c2cf','#c8d1dc',C('--shellE'),1.1);
    const q=M(S.sh.x,sg*S.sh.y,S.sh.z), rr=Math.max(4.5,42*s);
    g.beginPath(); g.arc(q[0],q[1],rr*1.14,0,7); g.fillStyle=C('--shell3'); g.fill(); g.strokeStyle=C('--shellE'); g.lineWidth=1.2; g.stroke();
    g.beginPath(); g.arc(q[0],q[1],rr,0,7); g.fillStyle=C('--joint2'); g.fill(); g.strokeStyle=C('--edge'); g.lineWidth=1.3; g.stroke();
    g.beginPath(); g.arc(q[0],q[1],rr*0.62,0,7); g.fillStyle=C('--hub'); g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1; g.stroke();
    g.beginPath(); g.arc(q[0],q[1],rr*0.24,0,7); g.fillStyle=C('--hmi'); g.fill();
  });
  box(S.neck.x[0],S.neck.x[1],S.neck.y[0],S.neck.y[1],S.neck.z[0],S.neck.z[1],C('--joint2'),'#1f2937','#283444',C('--ink'),1.1);
  box(S.head.x[0],S.head.x[1],S.head.y[0],S.head.y[1],S.head.z[0],S.head.z[1],C('--shell'),'#d8e0e9','#e6ecf2',C('--shellE'),1.2);
  // 前/后黑色端面 + 前部圆形眼
  face([M(S.head.x[1]+0.4,S.head.y[0]+6,S.head.z[0]+6),M(S.head.x[1]+0.4,S.head.y[1]-6,S.head.z[0]+6),M(S.head.x[1]+0.4,S.head.y[1]-6,S.head.z[1]-6),M(S.head.x[1]+0.4,S.head.y[0]+6,S.head.z[1]-6)],C('--body'),C('--edge'),1);
  face([M(S.head.x[0]-0.4,S.head.y[0]+6,S.head.z[0]+6),M(S.head.x[0]-0.4,S.head.y[1]-6,S.head.z[0]+6),M(S.head.x[0]-0.4,S.head.y[1]-6,S.head.z[1]-6),M(S.head.x[0]-0.4,S.head.y[0]+6,S.head.z[1]-6)],C('--body'),C('--edge'),1);
  [-S.eyeY,S.eyeY].forEach(yy=>{ const q=M(S.head.x[1]+0.8,yy,S.eyeZ), rr=Math.max(2.0,20*s);
    g.beginPath(); g.arc(q[0],q[1],rr,0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle='#38bdf8'; g.lineWidth=1.3; g.stroke();
    g.beginPath(); g.arc(q[0],q[1],rr*0.40,0,7); g.fillStyle='#38bdf8'; g.fill(); });
  // 相机 (前/后 335 倾斜 35°; 侧视 305 内嵌 flush)
  const pd=S.camPitch*Math.PI/180, cp=Math.cos(pd), sp=Math.sin(pd);
  {
    const fc=S.frontCam, n=[cp,0,-sp], h=[sp,0,cp], ctr=[fc.x+(fc.mount+fc.D/2)*cp, 0, fc.z-(fc.mount+fc.D/2)*sp];
    obox(ctr,n,[0,1,0],h,fc.D/2,fc.W/2,fc.H/2,['#101820','#16202a','#1b2732'],C('--edge'),1.05);
    const fctr=[fc.x+(fc.mount+fc.D)*cp, 0, fc.z-(fc.mount+fc.D)*sp];
    [-25,25].forEach(dy=>{ const q=M(fctr[0],dy,fctr[2]);
      g.beginPath(); g.arc(q[0],q[1],Math.max(1.4,5.0*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle='#38bdf8'; g.lineWidth=1.05; g.stroke(); });
  }
  {
    const rc=S.rearCam, n=[-cp,0,-sp], h=[-sp,0,cp], ctr=[rc.x-(rc.mount+rc.D/2)*cp, 0, rc.z-(rc.mount+rc.D/2)*sp];
    obox(ctr,n,[0,1,0],h,rc.D/2,rc.W/2,rc.H/2,['#101820','#16202a','#1b2732'],C('--edge'),1.05);
  }
  {
    const sc=S.sideCam;
    box(sc.x-sc.W/2,sc.x+sc.W/2,sc.y-2,sc.y+1.2,sc.z-sc.H/2,sc.z+sc.H/2,'#101820','#16202a','#1b2732',C('--edge'),1.0);
    [-9,9].forEach(dx=>{ const q=M(sc.x+dx,sc.y+1.8,sc.z);
      g.beginPath(); g.arc(q[0],q[1],Math.max(1.1,4.0*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle='#38bdf8'; g.lineWidth=1; g.stroke(); });
  }
  // 标注引线
  const lead=(txt,ax,ay,bx,by,col)=>{
    g.strokeStyle='rgba(92,102,114,.7)'; g.lineWidth=1;
    g.beginPath(); g.moveTo(ax,ay); g.lineTo(bx,by); g.stroke();
    g.beginPath(); g.arc(ax,ay,2.2,0,7); g.fillStyle=col||C('--cy'); g.fill();
    tagText(g,txt,bx+(bx>ax?6:-6),by+(by<ay?-6:8),col||C('--cy'),bx>ax?'left':'right',9.5);
  };
  const fcp=M(125,0,1485), ch=M(120,190,1080);
  lead('前/后视 Gemini 335 ×2 · 侧视 305 内嵌 ×2 · 35°↓',fcp[0],fcp[1],Math.min(w-14,fcp[0]+44),Math.max(24,fcp[1]-26),C('--cy'));
  lead('M6S CCS-809 双臂',ch[0],ch[1],Math.min(w-14,ch[0]+30),ch[1]+22,C('--dim'));
  const O=M(0,0,0);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=1.7;
  [['X',[1,0,0]],['Y',[0,1,0]],['Z',[0,0,1]]].forEach(([nm,d])=>{
    const e=M(d[0]*190,d[1]*190,d[2]*190);
    arrow(g,O[0],O[1],e[0],e[1],5);
    g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='middle';
    g.fillText(nm,e[0]+4,e[1]);
  });
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,"Noto Sans CJK SC",monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('方型头 300 前后对称 · 前后视 Gemini 335 + 侧视 305 内嵌 · 相机高 1500 · 身体 200 + 肩关节外露 · 双臂 M6S CCS-809 · 总高 1570', 12, h-18, w-24);
}
function drawCamDetail(){
  const {g,w,h}=setup('cCam');
  const pad=10, gap=10, titleH=24;
  const subW=(w-2*pad-2*gap)/3, y0=titleH-4, subH=Math.max(80,h-y0-10);
  g.strokeStyle='rgba(215,221,229,.9)'; g.lineWidth=1;
  for(let i=1;i<3;i++){ const xx=pad+i*(subW+gap)-gap/2; g.beginPath(); g.moveTo(xx,y0); g.lineTo(xx,y0+subH); g.stroke(); }
  // ① 主视特写
  {
    const ox=pad; g.save(); g.beginPath(); g.rect(ox,y0,subW,subH); g.clip();
    const Y0=-230,Y1=230,Z0=1292,Z1=1610;
    const s=Math.min((subW-30)/(Y1-Y0),(subH-30)/(Z1-Z0));
    const ux=ox+(subW-(Y1-Y0)*s)/2, vy=y0+24+(subH-24-(Z1-Z0)*s)/2;
    const U=v=>ux+(v-Y0)*s, V=v=>vy+(Z1-v)*s;
    tagText(g,'① 主视特写 · 方型头部 300 + 前视 Gemini335 + 圆形眼×2 + 侧视305内嵌',ox+10,y0+11,C('--dim'),'left',10);
    rrect(g,U(-45),V(1370),U(45)-U(-45),V(1322)-V(1370),3,C('--joint'),C('--ink'),1);
    const hd=S.head;
    rrect(g,U(hd.y[0]),V(hd.z[1]),U(hd.y[1])-U(hd.y[0]),V(hd.z[0])-V(hd.z[1]),4,C('--shell'),C('--shellE'),1.6);
    rrect(g,U(-139),V(hd.z[1]-14),U(139)-U(-139),V(hd.z[0]+14)-V(hd.z[1]-14),3,C('--body'),C('--edge'),1.25);
    [1,-1].forEach(sg=>drawSideCamFlushFront(g,U,V,s,sg));
    const fc=S.frontCam, p=fc.pitch*Math.PI/180;
    const drop=(fc.mount+fc.D)*Math.sin(p), hProj=fc.H*Math.cos(p), zc=fc.z-drop;
    g.save(); g.setLineDash([4,3]);
    rrect(g,U(-fc.W/2),V(fc.z+fc.H/2),U(fc.W/2)-U(-fc.W/2),V(fc.z-fc.H/2)-V(fc.z+fc.H/2),4,'rgba(56,189,248,.04)','rgba(56,189,248,.5)',1);
    g.restore();
    gem335Face(g,U(0),V(zc),s,fc.W,hProj);
    const ax=U(fc.W/2+12), ay0=V(fc.z), ay1=V(zc);
    g.strokeStyle=C('--cy'); g.fillStyle=C('--cy'); g.lineWidth=1.2; arrow(g,ax,ay0,ax,ay1,4.2);
    [-S.eyeY,S.eyeY].forEach(yy=>drawRoundEye(g,U(yy),V(S.eyeZ),Math.max(4,22*s)));
    tagText(g,'前视 335 90×25×30 + 圆眼×2 · 俯仰35°↓ (虚线0°)',U(0),V(1590),C('--cy'),'center',9.5);
    tagText(g,'侧视 305 内嵌 ×2 · 42×42×23 · 不再外凸',U(0),V(1306),C('--cy'),'center',9.5);
    tagText(g,'头宽 300',U(150)+8,V(1440),C('--dim'),'left',9);
    g.restore();
  }
  // ② 侧视特写
  {
    const ox=pad+subW+gap; g.save(); g.beginPath(); g.rect(ox,y0,subW,subH); g.clip();
    const X0=-270,X1=280,Z0=1248,Z1=1610;
    const s=Math.min((subW-30)/(X1-X0),(subH-30)/(Z1-Z0));
    const ux=ox+(subW-(X1-X0)*s)/2, vy=y0+24+(subH-24-(Z1-Z0)*s)/2;
    const U=v=>ux+(v-X0)*s, V=v=>vy+(Z1-v)*s, P=(u,v)=>[U(u),V(v)];
    tagText(g,'② 侧视特写 · 方头前后对称 (x中心0) · 短颈 · 侧视305内嵌',ox+10,y0+11,C('--dim'),'left',10);
    rrect(g,U(S.neck.x[0]),V(1370),U(S.neck.x[1])-U(S.neck.x[0]),V(1295)-V(1370),3,C('--joint'),C('--ink'),1);
    const hd=S.head;
    rrect(g,U(hd.x[0]),V(hd.z[1]),U(hd.x[1])-U(hd.x[0]),V(hd.z[0])-V(hd.z[1]),4,C('--shell'),C('--shellE'),1.6);
    rrect(g,U(hd.x[1]-8),V(hd.z[1]-6),8*s,V(hd.z[0]+6)-V(hd.z[1]-6),2,C('--body'),C('--edge'),1.1);
    rrect(g,U(hd.x[0]),V(hd.z[1]-6),8*s,V(hd.z[0]+6)-V(hd.z[1]-6),2,C('--body'),C('--edge'),1.1);
    const sc=S.sideCam, p=sc.pitch*Math.PI/180, hProj=sc.H*Math.cos(p);
    rrect(g,U(sc.x-sc.W/2-3),V(sc.z+hProj/2+3),(sc.W+6)*s,V(sc.z-hProj/2-3)-V(sc.z+hProj/2+3),3,C('--shell3'),C('--shellE'),1.1);
    gem305Face(g,U(sc.x),V(sc.z),s,sc.W,hProj);
    camProfile(g,P, S.frontCam.x, S.frontCam.z, +1, S.frontCam.pitch, S.frontCam.D, S.frontCam.H, S.frontCam.mount,
      {fovLen:62, fovHalf:32.5, arc:true, lensRpx:2.0, arcLabel:'35°↓'});
    camProfile(g,P, S.rearCam.x, S.rearCam.z, -1, S.rearCam.pitch, S.rearCam.D, S.rearCam.H, S.rearCam.mount,
      {fovLen:62, fovHalf:32.5, arc:true, lensRpx:2.0, arcLabel:'35°↓'});
    tagText(g,'前视 335 (虚线0°→35°↓)',U(52),V(1590),C('--cy'),'left',9);
    tagText(g,'后视 335',U(-100),V(1590),C('--cy'),'right',9);
    tagText(g,'侧视305内嵌 · 前后335下俯35° (虚线0°) · FOV=65°俯视',U(0),V(1270),C('--cy'),'center',9);
    g.restore();
  }
  // ③ 俯视特写
  {
    const ox=pad+2*(subW+gap); g.save(); g.beginPath(); g.rect(ox,y0,subW,subH); g.clip();
    const X0=-190,X1=170,Y0=-220,Y1=220;
    const s=Math.min((subW-30)/(X1-X0),(subH-30)/(Y1-Y0));
    const ux=ox+(subW-(X1-X0)*s)/2, vy=y0+24+(subH-24-(Y1-Y0)*s)/2;
    const U=v=>ux+(v-X0)*s, V=v=>vy+(Y1-v)*s;
    tagText(g,'③ 俯视特写 · 方头 300 前后对称 · 侧视305内嵌不突出',ox+10,y0+11,C('--dim'),'left',10);
    g.save();
    g.beginPath(); g.moveTo(U(125),V(0)); g.lineTo(U(160),V(85)); g.lineTo(U(160),V(-85)); g.closePath();
    g.fillStyle='rgba(56,189,248,.10)'; g.strokeStyle='rgba(56,189,248,.55)'; g.lineWidth=1; g.setLineDash([4,3]); g.fill(); g.stroke();
    g.beginPath(); g.moveTo(U(-125),V(0)); g.lineTo(U(-160),V(75)); g.lineTo(U(-160),V(-75)); g.closePath();
    g.fillStyle='rgba(56,189,248,.08)'; g.fill(); g.stroke(); g.restore();
    const hd=S.head;
    rrect(g,U(hd.x[0]),V(hd.y[1]),U(hd.x[1])-U(hd.x[0]),V(hd.y[0])-V(hd.y[1]),4,C('--shell'),C('--shellE'),1.6);
    rrect(g,U(hd.x[1]-7),V(hd.y[1]-6),7*s,V(hd.y[0]+6)-V(hd.y[1]-6),2,C('--body'),C('--edge'),1.1);
    rrect(g,U(hd.x[0]),V(hd.y[1]-6),7*s,V(hd.y[0]+6)-V(hd.y[1]-6),2,C('--body'),C('--edge'),1.1);
    [1,-1].forEach(sg=>drawSideCamFlushTop(g,U,V,s,sg));
    const fc=S.frontCam, c0=Math.cos(fc.pitch*Math.PI/180);
    const fx0=fc.x+fc.mount*0.92, fx1=fc.x+(fc.mount+fc.D)*c0;
    rrect(g,U(fx0),V(fc.W/2),U(fx1)-U(fx0),V(-fc.W/2)-V(fc.W/2),3,C('--body'),C('--edge'),1.15);
    [-25,25].forEach(dy=>{ g.beginPath(); g.arc(U(fx1-1),V(dy),Math.max(1.2,4.6*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle=C('--hmi'); g.lineWidth=1; g.stroke(); });
    const rc=S.rearCam, c1=Math.cos(rc.pitch*Math.PI/180);
    const rx0=rc.x-(rc.mount+rc.D)*c1, rx1=rc.x-rc.mount*0.92;
    rrect(g,U(rx0),V(rc.W/2),U(rx1)-U(rx0),V(-rc.W/2)-V(rc.W/2),3,C('--body'),C('--edge'),1.15);
    [-25,25].forEach(dy=>{ g.beginPath(); g.arc(U(rx0+1),V(dy),Math.max(1.2,4.6*s),0,7); g.fillStyle='#070c11'; g.fill(); g.strokeStyle=C('--hmi'); g.lineWidth=1; g.stroke(); });
    tagText(g,'头宽 300',U(S.sideCam.x),V(20),C('--dim'),'center',9);
    tagText(g,'前视335',U(125),V(120),C('--cy'),'center',8.5);
    tagText(g,'后视335',U(-125),V(-120),C('--cy'),'center',8.5);
    tagText(g,'侧视305 内嵌 ×2',U(S.sideCam.x),V(-195),C('--cy'),'center',9);
    g.restore();
  }
}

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
  const ids=['cFr','cTop','cSd','cIso'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cam=document.getElementById('cCam');
  const W=cw*2+pad*3;
  const camW=W-2*pad, camH=cam?Math.round(camW*cam.height/Math.max(1,cam.width)):0;
  const topH=40+pad+ch*2+pad;
  const cv=document.createElement('canvas'); cv.width=W; cv.height=topH+pad+camH+pad;
  const g=cv.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/marvinpro · M6S CCS-809 双臂 + 前/后视 Gemini 335 + 侧视 Gemini 305 · 头部 300 · 总高 1570', pad, 30);
  const pos=[[pad,40+pad],[pad+cw+pad,40+pad],[pad,40+pad+ch+pad],[pad+cw+pad,40+pad+ch+pad]];
  ids.forEach((id,i)=>g.drawImage(document.getElementById(id),pos[i][0],pos[i][1],cw,ch));
  if(cam) g.drawImage(cam,pad,topH+pad,camW,camH);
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
  const d=w.document; d.title='space/marvinpro 四联图 + 相机特写';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cTop',drawTop); bind('cSd',drawSide); bind('cIso',drawIso); bind('cCam',drawCamDetail);
</script></body></html>"""

# 注入 M6S CCS-809 URDF 投影轮廓 (tools/gen_m6s_809_arm_views.py 生成)
try:
    from space_marvinpro_arm_geom import ARM_VIEWS_JSON as _ARM_VIEWS_JSON
except Exception:
    _ARM_VIEWS_JSON = "{}"
MARVIN_HTML = MARVIN_HTML.replace("const ARM_VIEWS=null;", "const ARM_VIEWS=" + _ARM_VIEWS_JSON + ";")

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/toolchanger 页面 — 三工位切换治具集成三视图 (单吸盘 S / 4吸盘 Q / 薄片夹爪 T)

集成来源:
  · scene_marvin 单吸盘/4吸盘切换治具: 底板 + 精加工面板 + 侧面锁止气缸 + 定位柱/状态灯;
    原 2 工位 (S 单吸盘 / Q 4吸盘) 中心 (415,-297.5), 旋转90° (长边沿 Y);
    本集成版扩展为 3 工位, 保持短边 X=180 不变, 长边 Y 扩到 460:
      S 单吸盘 (Festo OVEH + VAS-15, 总高 81.6)
      Q 4吸盘  (OVEH + 4×VAS-15 + 150 歧管条, 总高 95.6)
      T 薄片夹爪 (0.8 钢 + 0.2 PU 薄片, 总高 72, 双薄片朝下停放在两根防护支承轨上)
  · 工位中心局部 Y = -136 / 0 / +136 (间距 136); 场景原位中心 (415,-297.5) 旋转90°:
      S 世界 y=-433.5 · Q y=-297.5 · T y=-161.5; 占地 x[325,505] × y[-527.5,-67.5]
    在黄色桌面 x[230,830] × y[-550,1050] 内, 距桌边 y 22.5, 距相邻方盘 x 25, 距 tray 约 127
"""

SPEC = {
    "name": "三工位切换治具 (单吸盘 S / 4吸盘 Q / 薄片夹爪 T)",
    "base_mm": {"X": 180.0, "Y": 460.0, "H": 10.0},
    "top_plate_mm": {"X": 160.0, "Y": 440.0, "H": 2.0, "top_z": 12.0},
    "stations": [
        {"key": "S", "name": "单吸盘", "y_mm": -136.0, "tool": "OVEH + VAS-15", "total_h": 81.6, "top_z": 93.6},
        {"key": "Q", "name": "4吸盘", "y_mm": 0.0, "tool": "OVEH + 4×VAS-15 + 150 歧管条", "total_h": 95.6, "top_z": 107.6},
        {"key": "T", "name": "薄片夹爪", "y_mm": 136.0, "tool": "136×48 双薄片 0.8钢+0.2PU", "total_h": 72.0, "top_z": 85.0},
    ],
    "station_pitch_mm": 136.0,
    "lock_mm": {"X": 42.0, "Y": 22.0, "H": 70.0, "z0": 11.0, "z1": 81.0, "indicator_top_z": 89.0, "y": 210.0},
    "bay_posts": {"dx": 64.0, "dy": 59.0, "r": 5.0, "h": 48.0, "tip_h": 10.0, "pad_r": 46.0},
    "thin_dock": {"blade_x": 136.0, "blade_z0": 13.0, "blade_z1": 61.0, "blade_t": 1.0,
                  "body_x": 132.0, "body_y": 34.0, "body_z0": 61.0, "body_z1": 79.0,
                  "flange_x": 56.0, "flange_y": 40.0, "flange_z0": 79.0, "flange_z1": 85.0,
                  "rail_y": 15.5, "rail_w": 3.0, "rail_l": 150.0, "rail_z0": 12.0, "rail_z1": 61.0,
                  "blade_y": 12.29, "clearance_tip": 1.0},
    "scene_placement": {"center_mm": [415.0, -297.5, 0.0], "rot_deg": 90.0,
                        "stations_world_y": {"S": -433.5, "Q": -297.5, "T": -161.5},
                        "footprint_xy": [[325.0, 505.0], [-527.5, -67.5]]},
    "has_suction": 2,
    "note": "在 scene_marvin 单/4吸盘治具基础上集成第三工位 T=薄片夹爪; 短边180不变, 长边扩为460, 三工位间距136; T 工位用两根防护支承轨托住本体, 薄片刀尖离底板1mm, 不插槽; S/Q 工位沿用原定位柱/状态灯/端部锁止气缸",
}

_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/toolchanger · 三工位切换治具 · 单吸盘 S / 4吸盘 Q / 薄片夹爪 T</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;--body:#2b3441;--steel:#aebccb;--steel2:#7c8997;--dark:#252b31;--line:#0f151b}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:10px;padding:8px 14px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .btn{margin-left:0;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer;text-decoration:none;color:inherit}
 .btn:hover{background:#f2f6f8}
 #bCopy{margin-left:auto}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1.12fr 1fr;gap:9px;padding:9px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:7px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/toolchanger · <span id="nm">三工位切换治具</span></h1>
  <span class="tag">底板 <span class="val">180×460×10</span> · 面板 <span class="val">160×440×2</span> · 工位 <span class="val">S / Q / T</span> · 间距 <span class="val">136</span> · 总高 <span class="val">Q 107.6 / S 93.6 / T 85</span> mm</span>
  <a class="btn" href="/space/gripper_thin" title="薄片夹爪三视图">薄片夹爪 ↗</a>
  <a class="btn" href="/space/tray/scene_marvin" title="scene_marvin 场景">scene_marvin ↗</a>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pTop"><h2>俯视图 (TOP) · Y–X · S 单吸盘 (y=-136) / Q 4吸盘 (y=0) / T 薄片夹爪 (y=+136)</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p" id="pFr"><h2>主视图 (沿 −X 看) · Y–Z · 三工位高度 / 间距</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pSd"><h2>左视图 (沿 +Y 看) · X–Z · T 薄片夹爪在前, S/Q 虚线在后</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIs"><h2>轴测图 (ISO) · 三工位集成治具</h2><canvas id="cIs"></canvas><img id="iIs" class="shot" alt="轴测图"></div>
</div>
<script>
const S=__SPEC__;
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
const $=id=>document.getElementById(id);
const COL={base:'#2b3441',top:'#3a4756',steel:'#aebccb',steel2:'#7c8997',dark:'#252b31',fin:'#3d4752',
           pad:'#1f2937',post:'#aeb9c6',teal:'#0b7f8b',or:'#b4530a',yellow:'#f2c31a',ringRed:'#e5484d',ringYel:'#f2c31a',
           bodyS:'#34404d',bodyQ:'#2f3a46',bodyT:'#2b3441',blade:'#c9d4df',pu:'#0b7f8b'};
const ZS=12;   // 治具顶面 z=12
function setup(id){
  const cv=$(id), dpr=Math.min(devicePixelRatio||1,2);
  const r=cv.getBoundingClientRect();
  cv.width=Math.max(2,r.width*dpr|0); cv.height=Math.max(2,r.height*dpr|0);
  const g=cv.getContext('2d'); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,r.width,r.height);
  return {g,w:r.width,h:r.height};
}
function arrow(g,x1,y1,x2,y2,s0){
  g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();
  const a=Math.atan2(y2-y1,x2-x1),s=s0||4;
  [[x1,y1,a],[x2,y2,a+Math.PI]].forEach(([x,y,ang])=>{
    g.beginPath();g.moveTo(x,y);
    g.lineTo(x+s*Math.cos(ang-.4),y+s*Math.sin(ang-.4));
    g.lineTo(x+s*Math.cos(ang+.4),y+s*Math.sin(ang+.4));
    g.closePath();g.fill();});
}
function dimH(g,x1,x2,y,t){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;arrow(g,x1,y,x2,y,3.5);
  g.font='bold 10px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.2;g.strokeStyle='rgba(255,255,255,.95)';g.strokeText(t,(x1+x2)/2,y-3);
  g.fillStyle=C('--or');g.fillText(t,(x1+x2)/2,y-3);
}
function dimV(g,y1,y2,x,t,side){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;arrow(g,x,y1,x,y2,3.5);
  g.save();g.translate(x+(side<0?-5:5),(y1+y2)/2);g.rotate(side<0?-Math.PI/2:Math.PI/2);
  g.font='bold 10px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.lineWidth=3.2;g.strokeStyle='rgba(255,255,255,.95)';g.strokeText(t,0,0);
  g.fillStyle=C('--or');g.fillText(t,0,0);g.restore();
}
function rect(g,x,y,w,h,fill,stroke,lw,dash){
  if(fill){g.fillStyle=fill;g.fillRect(x,y,w,h);}
  if(stroke){g.save();g.setLineDash(dash||[]);g.strokeStyle=stroke;g.lineWidth=lw||1.1;g.strokeRect(x,y,w,h);g.restore();}
}
function poly(g,pts,fill,stroke,lw,dash){
  if(!pts||pts.some(p=>!p))return;
  g.beginPath();pts.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.save();g.setLineDash(dash||[]);g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();g.restore();}
}
function lbl(g,x,y,t,color,align,base){
  g.font='bold 10px ui-monospace,monospace';g.textAlign=align||'left';g.textBaseline=base||'alphabetic';
  g.lineWidth=3.2;g.strokeStyle='rgba(255,255,255,.95)';g.strokeText(t,x,y);
  g.fillStyle=color||C('--dim');g.fillText(t,x,y);
}
function note(g,x,y,t,size){g.font=(size||10)+'px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillStyle=C('--dim');g.fillText(t,x,y);}
function leader(g,x1,y1,x2,y2){g.strokeStyle='#94a3b8';g.lineWidth=1;g.beginPath();g.moveTo(x1,y1);g.lineTo(x2,y2);g.stroke();}
function circle(g,x,y,r,fill,stroke,lw,dash){
  g.beginPath();g.arc(x,y,r,0,7);
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.save();g.setLineDash(dash||[]);g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();g.restore();}
}
function mkFit(w,h,pad,pts){
  const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const s=Math.min((w-pad.l-pad.r)/Math.max(1e-6,x1-x0),(h-pad.t-pad.b)/Math.max(1e-6,y1-y0));
  const ox=pad.l+(w-pad.l-pad.r-(x1-x0)*s)/2-x0*s;
  const oy=pad.t+(h-pad.t-pad.b-(y1-y0)*s)/2+y1*s;
  return {s, X:x=>ox+x*s, Y:y=>oy-y*s};
}

/* ── 俯视: 横向 Y(460), 纵向 X(180), 逻辑坐标直接映射(+X 向上) ── */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const pad={l:54,r:60,t:64,b:72};
  const F=mkFit(w,h,pad,[[-230,-90],[230,-90],[230,90],[-230,90]]);
  const X=u=>F.X(u), Y=v=>F.Y(v);
  const R=(u0,u1,v0,v1,fill,stroke,lw,dash)=>{
    const l=X(Math.min(u0,u1)), t=Y(Math.max(v0,v1));
    rect(g,l,t,Math.abs(u1-u0)*F.s,Math.abs(v1-v0)*F.s,fill,stroke,lw,dash);
  };
  const C=(u,v,r,fill,stroke,lw,dash)=>circle(g,X(u),Y(v),r*F.s,fill,stroke,lw,dash);
  // base & top plate
  R(-230,230,-90,90,COL.base,'#111820',1.4);
  R(-220,220,-80,80,COL.top,'#111820',1.2);
  // 4 corner bolts
  [[-72,-206],[72,-206],[-72,206],[72,206]].forEach(([x,y])=>{ C(y,x,4,'#94a3b8','#334155',1); });
  // lock cylinder at +Y end (u=199..221, X ±21)
  R(199,221,-21,21,COL.fin,'#111820',1.1);
  C(210,0,5,'#f59e0b','#7c2d12',1);
  lbl(g,X(210),Y(30),'锁止','#8a6d05','center');
  // bays: pads + posts
  const bayMeta=[{k:'S',y:-136,name:'S 单吸盘',col:'#0e7490'},{k:'Q',y:0,name:'Q 4吸盘',col:'#b45309'},{k:'T',y:136,name:'T 薄片夹爪',col:'#475569'}];
  bayMeta.forEach(b=>{
    if(b.k!=='T'){
      C(b.y,0,S.bay_posts.pad_r,'rgba(31,41,55,.10)','#94a3b8',1,[4,3]);
      [[-64,-59],[64,-59],[-64,59],[64,59]].forEach(([px,py])=>{ C(b.y+py,px,5,'#aeb9c6','#475569',0.9); });
    }
  });
  // S tool top view
  {
    const cy=-136;
    R(cy-25,cy+25,-53.65,53.65,'rgba(52,64,77,.30)',COL.steel2,1,[5,3]);
    C(cy,0,31.5,COL.steel,'#334155',1.4);
    C(cy,0,8,'#94a3b8','#334155',1);
  }
  // Q tool top view: 4 cups + bar + body/flange
  {
    const cy=0;
    R(cy-75,cy+75,-15,15,'#26303a','#0f151b',1.2);
    [-52.5,-17.5,17.5,52.5].forEach(yc=>C(yc,0,7.5,'#1f2937','#0f151b',1));
    R(cy-25,cy+25,-53.65,53.65,'rgba(52,64,77,.22)',COL.steel2,1,[5,3]);
    C(cy,0,31.5,COL.steel,'#334155',1.4);
    C(cy,0,7,'#94a3b8','#334155',1);
  }
  // T tool top view: rails, blades, body, flange
  {
    const cy=136, T=S.thin_dock;
    [-1,1].forEach(sg=>{
      R(cy+sg*T.rail_y-T.rail_w/2, cy+sg*T.rail_y+T.rail_w/2, -T.rail_l/2, T.rail_l/2, '#3d4752','#111820',1);
    });
    [-1,1].forEach(sg=>{
      R(cy+sg*T.blade_y-0.5, cy+sg*T.blade_y+0.5, -T.blade_x/2, T.blade_x/2, COL.blade,'#334155',0.9);
    });
    R(cy-T.body_y/2, cy+T.body_y/2, -T.body_x/2, T.body_x/2, COL.bodyT,'#111820',1.3);
    R(cy-T.flange_y/2, cy+T.flange_y/2, -T.flange_x/2, T.flange_x/2, '#64748b','#0f151b',1.2);
  }
  // station labels below base
  const yBot=Y(-90);
  bayMeta.forEach(b=>{ lbl(g,X(b.y),yBot+16,b.name,b.col,'center'); });
  // dims
  dimH(g,X(-230),X(230),yBot+40,'底板 '+S.base_mm.Y.toFixed(0)+' (Y)');
  dimV(g,Y(-90),Y(90),X(-230)-22,S.base_mm.X.toFixed(0),-1);
  dimH(g,X(-136),X(0),Y(90)-18,'136');
  dimH(g,X(0),X(136),Y(90)-18,'136');
  // centerline
  g.save();g.strokeStyle='rgba(70,85,100,.35)';g.setLineDash([9,4,2,4]);g.lineWidth=1;
  g.beginPath();g.moveTo(X(-230)-10,Y(0));g.lineTo(X(230)+10,Y(0));g.stroke();g.restore();
  note(g,10,h-9,'scene_marvin 原位 (415,-297.5) 旋转90°: S/Q/T y=-433.5/-297.5/-161.5; 占地 180×460 (不碰 tray/方盘)');
}

function S_stations(){
  return [
    {key:'S', y:-136, cups:[]},
    {key:'Q', y:0, cups:[-52.5,-17.5,17.5,52.5]},
    {key:'T', y:136, cups:[]}
  ];
}

/* ── 主视: 横向 Y(460), 纵向 Z(0..118), 沿 -X 看 ── */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const pad={l:50,r:64,t:50,b:56};
  const F=mkFit(w,h,pad,[[-230,0],[230,0],[230,118],[-230,118]]);
  const X=y=>F.X(y), Y=z=>F.Y(z);
  const W2=D=>D*F.s;
  // base & top plate
  rect(g,X(-230),Y(10),W2(460),W2(10),COL.base,'#111820',1.3);
  rect(g,X(-220),Y(12),W2(440),W2(2),COL.top,'#111820',1.1);
  // lock cylinder end +Y
  rect(g,X(210-11),Y(81),W2(22),W2(70),COL.fin,'#111820',1.1);
  rect(g,X(210-6),Y(89),W2(12),W2(8),'#f59e0b','#7c2d12',1);
  lbl(g,X(210),Y(89)-8,'锁止','#8a6d05','center');
  // bays posts/pads
  [-136,0].forEach(by0=>{
    rect(g,X(by0-46),Y(13),W2(92),W2(2),'#1f2937','#111820',0.8);
    [-59,59].forEach(dy=>{
      const py=by0+dy;
      rect(g,X(py-5),Y(60),W2(10),W2(48),COL.post,'#334155',1);
      poly(g,[[X(py-8),Y(60)],[X(py+8),Y(60)],[X(py),Y(70)]],'#c3cedb','#334155',1);
    });
  });
  // S single
  {
    const y=-136;
    rect(g,X(y-7.5),Y(32),W2(15),W2(20),'#64748b','#111820',1);
    rect(g,X(y-25),Y(81.6),W2(50),W2(49.6),COL.bodyS,'#111820',1.3);
    rect(g,X(y-31.5),Y(93.6),W2(63),W2(12),'#4b5a6b','#111820',1.2);
    lbl(g,X(y),Y(93.6)-8,'S 单吸盘 93.6','#0e7490','center');
  }
  // Q 4cup
  {
    const y=0;
    const cups=[-52.5,-17.5,17.5,52.5];
    cups.forEach(cx=>{
      rect(g,X(cx-10),Y(42),W2(20),W2(18),'#26303a','#111820',0.8);
      rect(g,X(cx-7.5),Y(32),W2(15),W2(20),'#64748b','#111820',0.8);
    });
    rect(g,X(y-75),Y(46),W2(150),W2(14),'#26303a','#111820',1.2);
    rect(g,X(y-25),Y(95.6),W2(50),W2(49.6),COL.bodyQ,'#111820',1.3);
    rect(g,X(y-31.5),Y(107.6),W2(63),W2(12),'#4b5a6b','#111820',1.2);
    lbl(g,X(y),Y(107.6)-8,'Q 4吸盘 107.6','#b45309','center');
  }
  // T thin gripper
  {
    const y=136, T=S.thin_dock;
    [-1,1].forEach(sg=>{
      rect(g,X(y+sg*T.rail_y-T.rail_w/2),Y(61),W2(T.rail_w),W2(49),'#3d4752','#111820',0.9);
    });
    [-1,1].forEach(sg=>{
      rect(g,X(y+sg*T.blade_y-0.5),Y(61),W2(1.0),W2(48),COL.blade,'#334155',0.9);
    });
    rect(g,X(y-17),Y(79),W2(34),W2(18),COL.bodyT,'#111820',1.3);
    rect(g,X(y-20),Y(85),W2(40),W2(6),'#64748b','#111820',1.1);
    lbl(g,X(y),Y(85)-8,'T 薄片夹爪 85','#475569','center');
  }
  // dims
  dimH(g,X(-230),X(230),Y(0)+36,'底板 460');
  dimV(g,Y(0),Y(108),X(-230)-18,'107.6','-1');
}

/* ── 左视: 横向 X(180), 纵向 Z(0..118), 沿 +Y 看; T 在前, S/Q 虚线 ── */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const pad={l:56,r:70,t:46,b:54};
  const F=mkFit(w,h,pad,[[-90,0],[90,0],[90,118],[-90,118]]);
  const X=x=>F.X(x), Y=z=>F.Y(z);
  const W2=D=>D*F.s;
  // base & top
  rect(g,X(-90),Y(10),W2(180),W2(10),COL.base,'#111820',1.3);
  rect(g,X(-80),Y(12),W2(160),W2(2),COL.top,'#111820',1.1);
  // lock behind (dashed)
  rect(g,X(-21),Y(81),W2(42),W2(70),'rgba(61,71,82,.20)','#7c8997',1,[5,4]);
  // S / Q ghosts
  [[107.3,32,81.6,-31.5,63,'S'],[107.3,46,95.6,-31.5,63,'Q']].forEach(([bw,z0,z1,fw,fcol])=>{
    rect(g,X(-bw/2),Y(z0),W2(bw),W2(z1-z0),'rgba(174,188,203,.08)','#9aa7b5',1,[5,4]);
    rect(g,X(-fw/2),Y(z1),W2(fw),W2(12),'rgba(174,188,203,.08)','#9aa7b5',1,[5,4]);
  });
  lbl(g,X(0),Y(107.6)-6,'Q 虚线 (107.3 宽)','#7c8997','center');
  // T thin gripper solid (front-most; y=+136)
  const T=S.thin_dock;
  // rails behind blade
  rect(g,X(-T.rail_l/2),Y(61),W2(T.rail_l),W2(49),'rgba(61,71,82,.50)','#334155',1,[4,3]);
  // two blades edge-on along X? Looking +Y: blades length136 along X, height48 → overlap
  rect(g,X(-T.blade_x/2),Y(61),W2(T.blade_x),W2(48),COL.blade,'#334155',1.3);
  // PU pad strip dashed (z 14..22? map from thin page relative: pad z3..11 from tip13 =>16..24)
  rect(g,X(-65),Y(24),W2(130),W2(8),'rgba(11,127,139,.35)',COL.teal,1,[4,3]);
  rect(g,X(-T.body_x/2),Y(79),W2(T.body_x),W2(18),COL.bodyT,'#111820',1.3);
  rect(g,X(-T.flange_x/2),Y(85),W2(T.flange_x),W2(6),'#64748b','#111820',1.1);
  lbl(g,X(0),Y(85)-8,'T 薄片夹爪 (136 薄片, 总高 72)','#475569','center');
  // dims
  dimH(g,X(-90),X(90),Y(0)+36,'底板 180');
  dimV(g,Y(0),Y(108),X(-90)-18,'107.6','-1');
  dimV(g,Y(13),Y(61),X(90)+22,'48','1');
  note(g,10,h-9,'T 工位: 两根防护支承轨 y=±15.5×3×150, 刀尖 z=13 离底板 1mm; 本体 z61..79 / 法兰 79..85; S/Q 以虚线示廓');
}

/* ── 轴测: 简化实体 + 三工位工具 ── */
function drawIso(){
  const {g,w,h}=setup('cIs');
  const cs=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*cs,(x+y)*sn-z];
  const boxes=[];
  const addBox=(x0,x1,y0,y1,z0,z1,ct,cs2,cf,op)=>{
    boxes.push({x0,x1,y0,y1,z0,z1,ct,cs:cs2,cf,op:op||1,
      cx:(x0+x1)/2, cy:(y0+y1)/2, cz:(z0+z1)/2});
  };
  // fixture base & top plate
  addBox(-90,90,-230,230,0,10,'#3a4756','#2b3441','#232c37');
  addBox(-80,80,-220,220,10,12,'#4f5f70','#3a4756','#2d3744');
  // lock
  addBox(-21,21,199,221,11,81,'#4b5a6b','#334155','#26303a');
  addBox(-8,8,204,216,79,89,'#f59e0b','#c28005','#8a5a04');
  // pads/posts for S/Q stations only (T has rails)
  [-136,0].forEach(by0=>{
    addBox(-46,46,by0-46,by0+46,11,13,'#2a3440','#1f2937','#1a232c');
    [[-64,-59],[64,-59],[-64,59],[64,59]].forEach(([px,py])=>{
      addBox(px-5,px+5,by0+py-5,by0+py+5,12,60,'#8a98a6','#74828f','#5f6c79');
      addBox(px-8,px+8,by0+py-8,by0+py+8,60,70,'#98a6b4','#82909d','#6c7a88');
    });
  });
  // S single tool (y=-136)
  {
    const y=-136;
    addBox(-7.5,7.5,y-7.5,y+7.5,12,32,'#8c9aa8','#72808e','#5a6774');
    addBox(-53.65,53.65,y-25,y+25,32,81.6,'#6d7f92','#526375','#3f4e5d');
    addBox(-31.5,31.5,y-31.5,y+31.5,81.6,93.6,'#d0dae5','#a7b5c4','#8291a1');
  }
  // Q four-cup tool (y=0)
  {
    const y=0;
    [-52.5,-17.5,17.5,52.5].forEach(cy=>{
      addBox(-10,10,cy-10,cy+10,24,42,'#3b4855','#2a3440','#1f2937');
      addBox(-7.5,7.5,cy-7.5,cy+7.5,12,32,'#8c9aa8','#72808e','#5a6774');
    });
    addBox(-15,15,y-75,y+75,32,46,'#4b5a68','#36434f','#28333d');
    addBox(-53.65,53.65,y-25,y+25,46,95.6,'#617386','#48596a','#374654');
    addBox(-31.5,31.5,y-31.5,y+31.5,95.6,107.6,'#d0dae5','#a7b5c4','#8291a1');
  }
  // T thin gripper (y=+136)
  {
    const y=136, T=S.thin_dock;
    // rails
    [-1,1].forEach(sg=>{
      addBox(-T.rail_l/2,T.rail_l/2,y+sg*T.rail_y-T.rail_w/2,y+sg*T.rail_y+T.rail_w/2,12,61,'#4b5a6b','#3d4752','#2b3441');
    });
    // blades (136 x 48 x 1)
    [-1,1].forEach(sg=>{
      addBox(-T.blade_x/2,T.blade_x/2,y+sg*T.blade_y-0.5,y+sg*T.blade_y+0.5,13,61,COL.blade,'#9fb0c1','#7f90a1');
    });
    addBox(-T.body_x/2,T.body_x/2,y-T.body_y/2,y+T.body_y/2,61,79,'#596a7c','#415160','#303d49');
    addBox(-T.flange_x/2,T.flange_x/2,y-T.flange_y/2,y+T.flange_y/2,79,85,'#9cadbe','#7f90a1','#657688');
  }
  // fit bounds
  const allP=boxes.flatMap(b=>[[b.x0,b.y0,b.z0],[b.x1,b.y0,b.z0],[b.x1,b.y1,b.z0],[b.x0,b.y1,b.z0],
                                 [b.x0,b.y0,b.z1],[b.x1,b.y0,b.z1],[b.x1,b.y1,b.z1],[b.x0,b.y1,b.z1]]).map(p=>P(...p));
  const xs=allP.map(p=>p[0]), ys=allP.map(p=>p[1]);
  const s=Math.min((w-38)/(Math.max(...xs)-Math.min(...xs)),(h-48)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-12-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const near=b=>(b.cx - b.cy + b.cz);
  boxes.sort((a,b)=>near(a)-near(b));
  boxes.forEach(b=>{
    const faces=[
      {pts:[[b.x0,b.y0,b.z1],[b.x1,b.y0,b.z1],[b.x1,b.y1,b.z1],[b.x0,b.y1,b.z1]],fill:b.ct},        // top
      {pts:[[b.x0,b.y0,b.z0],[b.x1,b.y0,b.z0],[b.x1,b.y0,b.z1],[b.x0,b.y0,b.z1]],fill:b.cf},        // -Y front
      {pts:[[b.x1,b.y0,b.z0],[b.x1,b.y1,b.z0],[b.x1,b.y1,b.z1],[b.x1,b.y0,b.z1]],fill:b.cs},        // +X side
    ];
    faces.forEach(f=>poly(g,f.pts.map(q=>M(q)),f.fill,'#0f151b',0.65));
  });
  // station labels above tools
  [['S',-136,100,'#0e7490'],['Q',0,114,'#b45309'],['T',136,92,'#334155']].forEach(([k,y,z,c])=>{
    const p=M([0,y,z]); lbl(g,p[0],p[1],k+' '+({S:'单吸盘',Q:'4吸盘',T:'薄片夹爪'})[k],c,'center');
  });
  // 坐标轴
  const O=M([0,0,0]), AX=M([60,0,0]), AY=M([0,80,0]), AZ=M([0,0,60]);
  g.strokeStyle=C('--ax');g.fillStyle=C('--ax');g.lineWidth=1.6;
  g.beginPath();g.arc(O[0],O[1],2.6,0,7);g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],4);arrow(g,O[0],O[1],AY[0],AY[1],4);arrow(g,O[0],O[1],AZ[0],AZ[1],4);
  g.font='bold 10px ui-monospace,monospace';g.textBaseline='middle';
  g.textAlign='left';g.fillText('X',AX[0]+4,AX[1]);g.fillText('Y',AY[0]+4,AY[1]);
  g.textAlign='center';g.fillText('Z',AZ[0],AZ[1]-10);
  lbl(g,w/2,h-11,'S 单吸盘 / Q 4吸盘 / T 薄片夹爪 (单/4吸盘沿用 scene_marvin 治具, T 工位集成)','#5c6672','center');
  note(g,10,h-27,'底板 180×460×10 · 面板 160×440×2 · 工位间距 136 · 总体 Q 最高 107.6 · 约 3.2 kg (估算)');
}

function publish(id){
  const cv=$(id), im=$('i'+id.slice(1)); if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
}
const DRAW={'cTop':drawTop,'cFr':drawFront,'cSd':drawSide,'cIs':drawIso};
function drawOne(id){ const cv=$(id); if(!cv) return; const r=cv.getBoundingClientRect(); if(r.width>20&&r.height>20){ DRAW[id](); publish(id); } }
function drawAll(){ ['cTop','cFr','cSd','cIs'].forEach(id=>{ const cv=$(id),im=$('i'+id.slice(1)); if(im)im.style.display='none'; if(cv)cv.style.visibility='visible'; drawOne(id); }); }
function bind(id){
  const cv=$(id); if(!cv) return;
  const run=()=>{ const im=$('i'+id.slice(1)); if(im)im.style.display='none'; cv.style.visibility='visible'; drawOne(id); };
  if('ResizeObserver' in window) new ResizeObserver(run).observe(cv);
  requestAnimationFrame(run); setTimeout(run,120); setTimeout(run,500);
}
function composite(){
  const ids=['cTop','cFr','cSd','cIs'], pad=24;
  const ws=ids.map(i=>$(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+44;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/toolchanger · 三工位切换治具 · S 单吸盘 / Q 4吸盘 / T 薄片夹爪 · 底板 180×460×10 · 间距 136', pad, 30);
  const pos=[[pad,44+pad],[pad+cw+pad,44+pad],[pad,44+pad+ch+pad],[pad+cw+pad,44+pad+ch+pad]];
  ids.forEach((id,i)=>g.drawImage($(id),pos[i][0],pos[i][1],cw,ch));
  return cv;
}
function showAll(){
  const cv=composite();
  try{ cv.toBlob(function(b){
      if(navigator.clipboard && window.ClipboardItem){
        navigator.clipboard.write([new ClipboardItem({'image/png':b})])
          .then(()=>{ $('bCopy').textContent='✅ 已复制到剪贴板'; setTimeout(()=>$('bCopy').textContent='📋 复制整图',1800); })
          .catch(()=>{ openBig(cv); });
      } else openBig(cv);
    },'image/png'); }catch(e){ openBig(cv); }
}
function openBig(cv){
  const w=window.open(''); if(!w) return;
  const d=w.document; d.title='space/toolchanger 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{ setTimeout(()=>{ try{$('bCopy').onclick=showAll;}catch(e){} },400); });
bind('cTop'); bind('cFr'); bind('cSd'); bind('cIs');
</script></body></html>"""

TOOLCHANGER_HTML = _HTML.replace("__SPEC__", __import__("json").dumps(SPEC, ensure_ascii=False))


def page_bytes():
    return TOOLCHANGER_HTML


if __name__ == "__main__":
    print(len(TOOLCHANGER_HTML))

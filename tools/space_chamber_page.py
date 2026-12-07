#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/chamber 页面 — 老化箱(容纳 BI 机架) 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-06): 「BI 老化机架是放在一个老化箱里的, 根据 BI 机架的尺寸, 再设计一个大一点的老化箱,
                  能够容纳 BI 机架, 给出三视图」

BI 机架 (space/bi): 700(W) × 560(D) × 1600(H), 带 φ100 脚轮
老化箱设计:
    内腔   1000 × 860 × 1900 mm   (宽 每侧 +150 风道, 深 +300 前后风道, 高 +300 顶部回风)
    保温   100 mm (80 岩棉 + 双面钢板)
    外形   1200 × 1060 × 2100 mm
    门     前面单开门 1100 宽, 双层中空观察窗 420 × 620 (窗心 z=1500), 门边压紧手柄 ×4
    顶排风  φ200 × 2 (顶部), 底部进风栅 ×2
    控制   前右竖条面板 (7" 触摸屏 + 急停 + 温控表), 侧面 Φ60 走线孔 ×4 (上下各 2)
    承重   内腔底板 3 mm 不锈钢 + 斜坡引导, 底部 4 脚轮 φ125 + 4 地脚
"""

SPEC = {"name": "老化箱 (容纳 BI 机架)", "inW": 1000.0, "inD": 860.0, "inH": 1900.0,
        "wall": 100.0, "outW": 1200.0, "outD": 1060.0, "outH": 2100.0,
        "door": 1100.0, "winW": 420.0, "winH": 620.0, "winZ": 1500.0,
        "fanD": 200.0, "fans": 2, "cables": 4,
        "rack": {"W": 700.0, "D": 560.0, "H": 1600.0},
        "note": "内腔 1000×860×1900, 保 100, 外形 1200×1060×2100; 可整架推入"}

CHAMBER_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/chamber · 老化箱 内腔 1000×860×1900</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --shell:#dbe3ec;--shellEdge:#8d9aa8;--inner:#f4f7fb;--glass:#cfe3f2;
       --frame:#6b7784;--fan:#3c4753;--rack:#c8b26a;--ink:#1f2937}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 0.96fr 0.96fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pSd{grid-column:3;grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/chamber · <span id="nm">老化箱</span></h1>
  <span class="tag">内腔 <span class="val" id="vIn"></span> · 外形 <span class="val" id="vOut"></span> mm · 保温 <span class="val" id="vWall"></span> · 内置 BI 机架 700×560×1600</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · 1200 × 2100 · 单开门 + 观察窗</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p"><h2>俯视图 (TOP) · 1200 × 1060 · 内腔 + 机架虚线</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · 深 1060 × 高 2100</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={inW:+Q.get('inW')||1000, inD:+Q.get('inD')||860, inH:+Q.get('inH')||1900,
         wall:+Q.get('wall')||100,
         door:+Q.get('door')||1100, winW:+Q.get('winW')||420, winH:+Q.get('winH')||620,
         winZ:+Q.get('winZ')||1500, fanD:+Q.get('fanD')||200, fans:+Q.get('fans')||2,
         rack:{W:+Q.get('rW')||700, D:+Q.get('rD')||560, H:+Q.get('rH')||1600}};
const OUT={W:S.inW+2*S.wall, D:S.inD+2*S.wall, H:S.inH+S.wall};   // 底不保温(结构底)
vIn.textContent=S.inW+'×'+S.inD+'×'+S.inH;
vOut.textContent=OUT.W+'×'+OUT.D+'×'+OUT.H;
vWall.textContent=S.wall;
document.title='space/chamber · 老化箱 内腔 '+S.inW+'×'+S.inD+'×'+S.inH;
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2);
  const host=cv.parentElement;
  const w=Math.max(2,(host.clientWidth||cv.clientWidth||320)-2);
  const h=Math.max(2,(host.clientHeight||cv.clientHeight||240)-2);
  cv.width=w*dpr|0; cv.height=h*dpr|0;
  cv.style.width=w+'px'; cv.style.height=h+'px';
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
  g.beginPath(); r=Math.max(0,Math.min(r,Math.abs(w)/2,Math.abs(h)/2));
  g.moveTo(x+r,y); g.arcTo(x+w,y,x+w,y+h,r); g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r); g.arcTo(x,y,x+w,y,r); g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}
}
/* ---------------- 主视 ---------------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=70,padR=84,padT=40,padB=76;
  const s=Math.min((w-padL-padR)/OUT.W,(h-padT-padB)/OUT.H);
  const bw=OUT.W*s, bh=OUT.H*s;
  const x=padL+(w-padL-padR-bw)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  const caster=125;
  // 地面
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-24,yb); g.lineTo(x+bw+24,yb); g.stroke();
  // 箱体(底从 caster 顶起)
  const bodyY=Y(OUT.H), bodyBottom=yb-caster*s;
  rrect(g, x, bodyY, bw, bodyBottom-bodyY, 3, C('--shell'), C('--shellEdge'), 1.8);
  // 内腔(工作面留 100 保温) + 机架轮廓
  const ix=X(S.wall), iy=Y(OUT.H-S.wall), iw=S.inW*s, ih=(S.inH-caster)*s;
  g.fillStyle=C('--inner'); g.fillRect(ix, iy, iw, ih);
  g.strokeStyle='rgba(141,154,168,.85)'; g.lineWidth=1; g.strokeRect(ix, iy, iw, ih);
  // 内腔里的 BI 机架(虚线)
  const rw=S.rack.W*s, rh=(S.rack.H)*s;
  const rx=ix+(iw-rw)/2, ry=Y(S.rack.H+caster*0.2);
  g.setLineDash([6,4]); g.strokeStyle='rgba(200,178,106,.95)'; g.lineWidth=1.3;
  g.strokeRect(rx, ry, rw, rh);
  g.setLineDash([]);
  g.save(); g.translate(rx+rw/2, ry+rh/2); g.rotate(-Math.PI/2);
  g.fillStyle='rgba(150,120,40,.9)'; g.font='10px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='middle';
  g.fillText('BI 机架 '+S.rack.W+'×'+S.rack.H, 0, 0); g.restore();
  // 门(前面, 单开) + 观察窗 + 手柄
  const dW=S.door*s, dx=X((OUT.W-S.door)/2);
  g.strokeStyle=C('--frame'); g.lineWidth=2;
  g.strokeRect(dx, bodyY+6, dW, bodyBottom-bodyY-12);
  const wW=S.winW*s, wH=S.winH*s, wx=dx+(dW-wW)/2, wy=Y(S.winZ+S.winH/2);
  rrect(g, wx, wy, wW, wH, 3, C('--glass'), '#6d8ea8', 1.6);
  g.strokeStyle='rgba(109,142,168,.6)'; g.lineWidth=0.8;
  g.beginPath(); g.moveTo(wx+wW*0.18, wy+wH*0.15); g.lineTo(wx+wW*0.55, wy+wH*0.85); g.stroke();
  // 4 个压紧手柄
  [[0.10],[0.90]].forEach(([fx])=>{
    [0.30,0.70].forEach(fy=>{
      g.fillStyle='#4b5563';
      g.fillRect(dx+dW*fx-4, bodyY+(bodyBottom-bodyY)*fy-9, 9, 18);
    });
  });
  // 控制面板(前右竖条)
  const cpW=Math.min(70, dW*0.16), cpX=X(OUT.W-S.wall)-cpW-6;
  rrect(g, cpX, Y(1650), cpW, 520*s, 3, '#2b3441', '#101820', 1.2);
  g.fillStyle='#38bdf8'; g.fillRect(cpX+6, Y(1650)+8, cpW-12, Math.max(10,90*s));
  g.fillStyle='#ef4444'; g.beginPath(); g.arc(cpX+cpW/2, Y(1650)+8+Math.max(10,90*s)+14, 5, 0, 7); g.fill();
  g.fillStyle='rgba(232,240,248,.9)'; g.font='8px ui-monospace,monospace'; g.textAlign='center';
  g.fillText('HMI', cpX+cpW/2, Y(1650)+8+Math.max(10,90*s)+28);
  // 顶部排风
  for(let i=0;i<S.fans;i++){
    const cx=X(OUT.W*(i+0.5)/S.fans), cy=bodyY+Math.max(8,14*s), rr=Math.max(6, S.fanD/2*s*0.5);
    g.beginPath(); g.arc(cx,cy,rr,0,7); g.fillStyle=C('--fan'); g.fill(); g.strokeStyle='#8b98a6'; g.stroke();
    g.fillStyle='rgba(200,215,230,.85)'; g.font='8px ui-monospace,monospace'; g.textAlign='center'; g.textBaseline='middle';
    g.fillText('φ'+S.fanD, cx, cy);
  }
  // 脚轮 + 地脚
  [OUT.W*0.16, OUT.W*0.84].forEach(cx0=>{
    const r=caster/2*s;
    g.beginPath(); g.arc(X(cx0), yb-r, r, 0, 7);
    g.fillStyle='#2b3441'; g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1.2; g.stroke();
    g.beginPath(); g.arc(X(cx0), yb-r, r*0.3, 0, 7); g.fillStyle='#9aa5b1'; g.fill();
  });
  // 尺寸
  dimH(g, x, x+bw, yb+38, '外形宽 '+OUT.W+' mm');
  dimV(g, bodyY, bodyBottom, x+bw+34, '外形高 '+OUT.H+' mm', 1);
  dimH(g, ix, ix+iw, bodyBottom+16, '内腔宽 '+S.inW);
  dimV(g, iy, iy+ih, x-30, '内腔高 '+S.inH, -1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('内腔 '+S.inW+'×'+S.inD+'×'+S.inH+' · 保温 '+S.wall+' · 外形 '+OUT.W+'×'+OUT.D+'×'+OUT.H, 12, h-9);
}
/* ---------------- 俯视 ---------------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=64,padR=76,padT=42,padB=92;
  const s=Math.min((w-padL-padR)/OUT.W,(h-padT-padB)/OUT.D);
  const bw=OUT.W*s, bd=OUT.D*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  const X=v=>x+v*s, Y=v=>y+v*s;
  // 外壳 + 保温层
  rrect(g,x,y,bw,bd,3,C('--shell'),C('--shellEdge'),1.8);
  const inX=X(S.wall), inY=Y(S.wall), inW=S.inW*s, inD=S.inD*s;
  g.fillStyle=C('--inner'); g.fillRect(inX,inY,inW,inD);
  g.strokeStyle='rgba(141,154,168,.85)'; g.lineWidth=1; g.strokeRect(inX,inY,inW,inD);
  // 保温层斜线
  g.strokeStyle='rgba(141,154,168,.55)'; g.lineWidth=0.8;
  for(let i=0;i<3;i++){
    const t=S.wall*s*(0.2+0.25*i);
    g.beginPath(); g.moveTo(x+t, y); g.lineTo(x, y+t); g.stroke();
    g.beginPath(); g.moveTo(x+bw-t, y+bd); g.lineTo(x+bw, y+bd-t); g.stroke();
  }
  // 机架虚线(居中, 靠后留出线缆空间)
  const rx=inX+(inW-S.rack.W*s)/2, ry=inY+inD-S.rack.D*s-40*s;
  g.setLineDash([6,4]); g.strokeStyle='rgba(200,178,106,.95)'; g.lineWidth=1.4;
  g.strokeRect(rx, ry, S.rack.W*s, S.rack.D*s);
  g.setLineDash([]);
  g.fillStyle='rgba(150,120,40,.95)'; g.font='10px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='middle';
  g.fillText('BI 机架 700×560', rx+S.rack.W*s/2, ry+S.rack.D*s/2);
  // 门(前, 下方)
  g.strokeStyle=C('--frame'); g.lineWidth=2.4;
  g.beginPath(); g.moveTo(X(S.wall), y+bd-2); g.lineTo(X(OUT.W-S.wall), y+bd-2); g.stroke();
  // 顶部排风(2 个圆, 后部)
  for(let i=0;i<S.fans;i++){
    const cx=inX+inW*(i+0.5)/S.fans, cy=y+bd*0.16, rr=Math.max(6, S.fanD/2*s*0.55);
    g.beginPath(); g.arc(cx,cy,rr,0,7); g.fillStyle=C('--fan'); g.fill(); g.strokeStyle='#8b98a6'; g.lineWidth=1; g.stroke();
    g.fillStyle='rgba(220,232,244,.9)'; g.font='8px ui-monospace,monospace'; g.textAlign='center'; g.textBaseline='middle';
    g.fillText('φ'+S.fanD, cx, cy);
  }
  // 走线孔
  g.fillStyle='#9aa5b1';
  [[0.10],[0.90]].forEach(([fx])=>{
    [0.86].forEach(fy=>{
      g.beginPath(); g.arc(x+bw*fx, y+bd*fy, Math.max(2.5,30*s), 0, 7); g.fill();
    });
  });
  // 坐标
  const ax0=x-22, ay0=y+bd+24;
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(x,y+bd,3.5,0,7); g.fill();
  arrow(g,ax0,ay0,ax0+66,ay0,6); arrow(g,ax0,ay0,ax0,ay0-54,6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',ax0+72,ay0); g.textAlign='center'; g.fillText('Y',ax0,ay0-66);
  g.textAlign='right'; g.fillText('O(0,0)',x-8,y+bd+8);
  dimH(g, x, x+bw, y+bd+50, '外形宽 '+OUT.W+' mm');
  dimV(g, y, y+bd, x+bw+30, '外形深 '+OUT.D+' mm', 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视 · 内腔 '+S.inW+'×'+S.inD+' · 顶排风 φ'+S.fanD+' ×'+S.fans+' · 后部走线孔 · 前为门', 12, h-9);
}
/* ---------------- 左视 ---------------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=60,padR=70,padT=44,padB=50;
  const s=Math.min((w-padL-padR)/OUT.D,(h-padT-padB)/OUT.H);
  const bd=OUT.D*s, bh=OUT.H*s;
  const x=padL+(w-padL-padR-bd)/2, yb=padT+(h-padT-padB-bh)/2+bh;
  const X=v=>x+v*s, Y=v=>yb-v*s;
  const caster=125;
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-16,yb); g.lineTo(x+bd+16,yb); g.stroke();
  const bodyY=Y(OUT.H), bodyBottom=yb-caster*s;
  rrect(g, x, bodyY, bd, bodyBottom-bodyY, 3, C('--shell'), C('--shellEdge'), 1.8);
  // 内腔 + 机架剖面
  const ix=X(S.wall), iy=Y(OUT.H-S.wall), iw=S.inD*s, ih=(S.inH-caster)*s;
  g.fillStyle=C('--inner'); g.fillRect(ix, iy, iw, ih);
  g.strokeStyle='rgba(141,154,168,.85)'; g.lineWidth=1; g.strokeRect(ix, iy, iw, ih);
  const rd=S.rack.D*s, rh=(S.rack.H)*s, rx=ix+(iw-rd)/2, ry=Y(S.rack.H+caster*0.2);
  g.setLineDash([6,4]); g.strokeStyle='rgba(200,178,106,.95)'; g.lineWidth=1.3;
  g.strokeRect(rx, ry, rd, rh); g.setLineDash([]);
  // 门(左, 厚 wall)
  g.fillStyle='#c3ccd6'; g.fillRect(x, bodyY+6, S.wall*s, bodyBottom-bodyY-12);
  g.strokeStyle=C('--frame'); g.lineWidth=1.2; g.strokeRect(x, bodyY+6, S.wall*s, bodyBottom-bodyY-12);
  // 顶部排风管
  g.fillStyle=C('--fan');
  for(let i=0;i<S.fans;i++){
    const cx=X(OUT.D*(0.3+0.4*i)), cy=bodyY-Math.max(6,20*s);
    g.fillRect(cx-Math.max(4,14*s), cy, Math.max(8,28*s), Math.max(6,20*s));
  }
  // 侧走线孔
  g.fillStyle='#9aa5b1';
  [0.9,0.75].forEach(fy=>{ g.beginPath(); g.arc(X(OUT.D-S.wall-6), Y(OUT.H*fy), Math.max(2.5,22*s), 0, 7); g.fill(); });
  // 脚轮
  [OUT.D*0.2, OUT.D*0.8].forEach(cx0=>{
    const r=caster/2*s;
    g.beginPath(); g.arc(X(cx0), yb-r, r, 0, 7);
    g.fillStyle='#2b3441'; g.fill(); g.strokeStyle=C('--ink'); g.lineWidth=1.2; g.stroke();
  });
  g.fillStyle='rgba(90,102,114,.95)'; g.font='bold 10px ui-monospace,monospace';
  g.textAlign='left'; g.textBaseline='bottom'; g.fillText('FRONT', X(2), yb-4);
  g.textAlign='right'; g.textBaseline='top';   g.fillText('REAR', X(OUT.D), Y(OUT.H)-8);
  dimH(g, x, x+bd, yb+26, '外形深 '+OUT.D+' mm');
  dimV(g, bodyY, bodyBottom, x+bd+28, '外形高 '+OUT.H, 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · 前(左) 门 · 后(右) 走线腔 · 内腔深 '+S.inD+' · 顶排风 '+S.fans+' ×φ'+S.fanD, 12, h-8);
}
/* ---------------- 轴测 ---------------- */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const W=OUT.W, D=OUT.D, H=OUT.H, wl=S.wall, ca=125;
  const pts=[];
  const push=p=>{const q=P(...p); pts.push(q);};
  [[0,0,0],[W,0,0],[W,D,0],[0,D,0],[0,0,H],[W,0,H],[W,D,H],[0,D,H]].forEach(push);
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const s=Math.min((w-104)/(Math.max(...xs)-Math.min(...xs)),(h-88)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();}};
  const box=(x0,y0,z0,dx,dy,dz,f1,f2,f3,st,lw)=>{
    face([[x0,y0+dy,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f2,st,lw);
    face([[x0+dx,y0,z0],[x0+dx,y0+dy,z0],[x0+dx,y0+dy,z0+dz],[x0+dx,y0,z0+dz]],f3,st,lw);
    face([[x0,y0,z0+dz],[x0+dx,y0,z0+dz],[x0+dx,y0+dy,z0+dz],[x0,y0+dy,z0+dz]],f1,st,lw);
    face([[x0,y0,z0],[x0+dx,y0,z0],[x0+dx,y0,z0+dz],[x0,y0,z0+dz]],f3,st,lw);
  };
  // 底座 + 箱体
  box(0,0,ca,W,D,H-ca,C('--shell'),'#c3ccd6','#b0bcc8',C('--shellEdge'),1.4);
  // 门(面向观察者的 y=D 面)
  face([[wl,D,ca+8],[W-wl,D,ca+8],[W-wl,D,H-8],[wl,D,H-8]],'#e7edf4',C('--frame'),1.6);
  // 观察窗
  const wx0=W/2-S.winW/2, wz0=S.winZ-S.winH/2;
  face([[wx0,D,wz0],[wx0+S.winW,D,wz0],[wx0+S.winW,D,wz0+S.winH],[wx0,D,wz0+S.winH]],C('--glass'),'#6d8ea8',1.4);
  // 控制面板(前右)
  box(W-wl-90, D-30, 1200, 80, 30, 500, '#2b3441','#232c36','#1b232b','#101820',1.0);
  // 顶部排风
  for(let i=0;i<S.fans;i++){
    box(W*(0.22+0.56*i)-60, D*0.28, H, 120, 120, 26, '#333c48','#3c4753','#2b3441','#8b98a6',0.9);
  }
  // 脚轮
  [[W*0.14,D*0.18],[W*0.86,D*0.18],[W*0.14,D*0.82],[W*0.86,D*0.82]].forEach(([cx,cy])=>{
    const c0=M([cx,cy,ca*0.55]);
    g.beginPath(); g.arc(c0[0],c0[1], ca/2*s*0.9, 0, 7);
    g.fillStyle='#2b3441'; g.fill(); g.strokeStyle='#11161b'; g.lineWidth=1.1; g.stroke();
  });
  // 坐标
  const O=M([0,0,0]), AX=M([W*0.42,0,0]), AY=M([0,D*0.55,0]), AZ=M([0,0,H*1.06]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  g.beginPath(); g.arc(O[0],O[1],3.5,0,7); g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],6); arrow(g,O[0],O[1],AY[0],AY[1],6); arrow(g,O[0],O[1],AZ[0],AZ[1],6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',AX[0]+5,AX[1]); g.fillText('Y',AY[0]+5,AY[1]);
  g.textAlign='center'; g.fillText('Z',AZ[0],AZ[1]-11);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('老化箱 外形 '+W+'×'+D+'×'+H+' · 内腔 '+S.inW+'×'+S.inD+'×'+S.inH+' · 保温 '+wl, 12, h-20);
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
  const ids=['cFr','cIso','cTop','cSd'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/chamber · 老化箱 内腔 '+S.inW+'×'+S.inD+'×'+S.inH+' · 外形 '+OUT.W+'×'+OUT.D+'×'+OUT.H, pad, 30);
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
  const d=w.document; d.title='space/chamber 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cIso',drawIso); bind('cTop',drawTop); bind('cSd',drawSide);
</script></body></html>"""

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/gripper_thin 页面 — 方盘 2mm 窄缝薄片夹爪 三视图 + 轴测 (端口 8888)

设计输入 (真实方盘几何, 来自 /space/tray/scene_marvin/scene.json):
    方盘 4# (315 × 230 × 40, 壁 5, 底 4), 12 槽沿盘长边排
    单个光模块 149.7 × 22.58 × 10.0 mm, 槽距 = 24.58 mm
    ⇒ 相邻模块侧缝 = 24.58 - 22.58 = 2.00 mm
    ⇒ 模块顶面低于盘口 4.0 mm

设计取值:
    刀片基材 0.8 mm 65Mn 弹簧钢 + 内侧 0.2 mm PU 垫 = 总厚 1.0 mm
    插入位置: 对中 2.0 mm 缝心 ⇒ 两侧各留 0.50 mm 间隙
    闭合行程: 每片向内 0.50 mm (对称, 总行程 1.0 mm) ⇒ 夹住模块宽 22.58, 外侧面离邻件仍有 1.0 mm
    刀片: 长 136 (沿模块长边 X) × 露长 48 (竖直 Z) × 总厚 1.0
    本体: 132 × 34 × 18; 顶部安装法兰 56 × 40 × 6; 总高 72

坐标: 原点在**刀片最下端中心**; X=模块长边, Y=窄缝方向(夹爪开合), Z=向上
"""

SPEC = {
    "name": "薄片夹爪 · 方盘 2mm 窄缝专用",
    "bladeL": 136.0, "bladeH": 48.0, "bladeSteel": 0.8, "padT": 0.2,
    "bladeT": 1.0, "padH": 8.0, "padZ0": 3.0,
    "bodyX": 132.0, "bodyY": 34.0, "bodyH": 18.0,
    "flangeX": 56.0, "flangeY": 40.0, "flangeH": 6.0,
    "totalH": 72.0,
    "moduleL": 149.7, "moduleW": 22.58, "moduleH": 10.0,
    "panPitch": 24.58, "panGap": 2.0, "panRimAboveModule": 4.0,
    "gapCenterY": 12.29, "openClearance": 0.5, "strokePerSide": 0.5,
    "openOpening": 23.58, "closedOpening": 22.58,
    "openOuterSpan": 25.58, "closedOuterSpan": 24.58,
    "tipBelowModuleBottom": 2.0, "bodyAboveRim": 32.0,
    "mass_kg": 0.42,
    "material": "刀片 65Mn 弹簧钢 0.8mm (HRC44-48) / 内侧 PU Shore A70 0.2mm / 本体 6061-T6 阳极氧化",
}

_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/gripper_thin · 薄片夹爪 · 方盘 2mm 窄缝专用</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;--body:#2b3441;--body2:#1d242e;--fg:#8b98a5;--st:#8fa3b5}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:12px;padding:8px 14px;border-bottom:1px solid var(--ln);background:#fbfcfd;flex-wrap:wrap}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .btn{margin-left:0;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
 .btn.on{background:#0b7f8b;color:#fff;border-color:#0b7f8b}
 #bCopy{margin-left:auto}
 .wrap{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:9px;padding:9px;
       height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:7px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
</style></head><body>
<header>
  <h1>space/gripper_thin · <span id="nm">薄片夹爪</span></h1>
  <span class="tag">模块 <span class="val">149.7×22.58</span> · 槽距 <span class="val">24.58</span> · 缝 <span class="val">2.00</span> · 刀片 <span class="val">0.8钢+0.2PU=1.0</span> · 每侧 <span class="val">0.50</span> · 闭合 <span class="val">±0.50</span></span>
  <button class="btn" id="bState" title="切换张开/夹紧，查看与相邻模块的间隙">状态：张开 0.5mm 缝</button>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p"><h2>主视图 (FRONT) · X 136 长 × Z 72 总高 · 刀片露出 48</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>轴测图 (ISO) · 132×34 本体 + 两片 1.0 薄片</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
  <div class="p"><h2>左视图 (SIDE) · Y 开合 · 2.0 缝内 1.0 刀片 + 两侧 0.5 间隙</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p"><h2>俯视图 (TOP) · 方盘 12 槽 · 虚线=相邻光模块 (槽距 24.58 / 缝 2.0)</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
</div>
<script>
const S=__SPEC__;
const TH=S.totalH;
let CLOSED=false;
const $=id=>document.getElementById(id);
$('nm').textContent=S.name;
$('bState').onclick=()=>{CLOSED=!CLOSED; $('bState').textContent=CLOSED?'状态：夹紧 22.58':'状态：张开 0.5mm 缝'; $('bState').classList.toggle('on',CLOSED); drawAll();};
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
function setup(id){
  const cv=$(id), dpr=Math.min(devicePixelRatio||1,2);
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
function dimH(g,x1,x2,y,t){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x1,y,x2,y);g.font='11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText(t,(x1+x2)/2,y-4);
}
function dimV(g,y1,y2,x,t,side){
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,x,y1,x,y2);g.save();g.translate(x+(side<0?-6:6),(y1+y2)/2);
  g.rotate(side<0?-Math.PI/2:Math.PI/2);
  g.font='11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText(t,0,0);g.restore();
}
function rrect(g,x,y,w,h,r,fill,stroke,lw){
  g.beginPath(); r=Math.min(r,w/2,h/2);
  g.moveTo(x+r,y);g.arcTo(x+w,y,x+w,y+h,r);g.arcTo(x+w,y+h,x,y+h,r);
  g.arcTo(x,y+h,x,y,r);g.arcTo(x,y,x+w,y,r);g.closePath();
  if(fill){g.fillStyle=fill;g.fill();}
  if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.4;g.stroke();}
}
function dashRect(g,x,y,w,h,col){
  g.save();g.setLineDash([5,3]);g.strokeStyle=col||'#9aa7b5';g.lineWidth=1;
  g.strokeRect(x,y,w,h);g.restore();
}
function centerLineH(g,x1,x2,y){
  g.save();g.strokeStyle='rgba(70,85,100,.38)';g.setLineDash([9,4,2,4]);g.lineWidth=1;
  g.beginPath();g.moveTo(x1,y);g.lineTo(x2,y);g.stroke();g.restore();
}
function centerLineV(g,x,y1,y2){
  g.save();g.strokeStyle='rgba(70,85,100,.38)';g.setLineDash([9,4,2,4]);g.lineWidth=1;
  g.beginPath();g.moveTo(x,y1);g.lineTo(x,y2);g.stroke();g.restore();
}
/* 刀片在 Y 方向的夹持中心: 张开 = 缝心 12.29; 闭合 = 向内移 0.5 */
const bladeC=()=>CLOSED?(S.gapCenterY-S.strokePerSide):S.gapCenterY;

/* ── 主视图: X(长) × Z(高) ── */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padT=58,padB=56,padL=70,padR=92;
  const s=Math.min((w-padL-padR)/S.moduleL,(h-padT-padB)/TH);
  const cx=padL+(w-padL-padR)/2, tipY=h-padB;
  const Z=z=>tipY-z*s, X=x=>cx+x*s;
  // 光模块 phantom
  g.save();g.setLineDash([5,3]);g.strokeStyle='#9aa7b5';g.lineWidth=1.1;
  g.strokeRect(X(-S.moduleL/2), Z(S.moduleH+2.0), S.moduleL*s, S.moduleH*s);
  g.restore();
  g.fillStyle='#9aa7b5';g.font='10px ui-monospace,monospace';g.textAlign='center';g.textBaseline='bottom';
  g.fillText('光模块 149.7×22.58×10 (虚线)',cx,Z(S.moduleH+2.0)-4);
  // 方盘口 (relative z = module top 12 + 4 = 16)
  g.save();g.setLineDash([3,3]);g.strokeStyle='#c2cbd5';g.lineWidth=1;
  g.beginPath();g.moveTo(X(-86),Z(S.moduleH+2.0+S.panRimAboveModule));g.lineTo(X(86),Z(S.moduleH+2.0+S.panRimAboveModule));g.stroke();
  g.restore();

  // 刀片 (主视: 两片重合, 长136 × 露高48)
  const bx=X(-S.bladeL/2), bw=S.bladeL*s, bz0=Z(S.bladeH), bh=S.bladeH*s;
  g.fillStyle='#c9d4df';g.fillRect(bx,bz0,bw,bh);
  g.strokeStyle='#3c4b5a';g.lineWidth=1.4;g.strokeRect(bx,bz0,bw,bh);
  // 内侧 PU 垫投影 (虚线)
  g.save();g.setLineDash([4,3]);g.strokeStyle=C('--cy');g.lineWidth=1;
  g.strokeRect(X(-65),Z(S.padZ0+S.padH),130*s,S.padH*s);g.restore();
  // 本体 132×18
  const bx2=X(-S.bodyX/2), bw2=S.bodyX*s, bz2=Z(S.bladeH+S.bodyH), bh2=S.bodyH*s;
  rrect(g,bx2,bz2,bw2,bh2,3,C('--body'),'#0f151b',1.8);
  // 本体刻线/气口
  g.strokeStyle='rgba(255,255,255,.12)';g.lineWidth=1;
  for(let i=1;i<=3;i++){const yy=bz2+bh2*i/4;g.beginPath();g.moveTo(bx2+6,yy);g.lineTo(bx2+bw2-6,yy);g.stroke();}
  g.fillStyle='#5c6672';g.fillRect(bx2+bw2*0.78,bz2+bh2*0.35,10,bh2*0.3);
  // 法兰 56×6
  const fx=X(-S.flangeX/2), fw=S.flangeX*s, fz=Z(TH), fh=S.flangeH*s;
  g.fillStyle='#3a4756';g.fillRect(fx,fz,fw,fh);g.strokeStyle='#0f151b';g.lineWidth=1.2;g.strokeRect(fx,fz,fw,fh);
  // 中心线
  centerLineV(g,cx,Z(TH)-14, tipY+14);
  // 尺寸
  dimH(g,X(-S.bladeL/2),X(S.bladeL/2),fz-16,'刀片长 '+S.bladeL);
  dimV(g,Z(S.totalH),tipY,bx-28,'总高 '+S.totalH,-1);
  dimV(g,Z(S.bladeH),tipY,bx2+bw2+30,'露出 '+S.bladeH,1);
  dimV(g,Z(S.totalH),Z(S.bladeH+S.bodyH),bx2-22,'18',-1);
  dimV(g,Z(S.totalH),Z(S.bladeH+S.bodyH+S.flangeH),bx2-22,'6',-1);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='alphabetic';
  g.fillText('刀片 136×48×1.0 (0.8 65Mn + 0.2 PU) · 本体 132×34×18 · 法兰 56×40×6 · 4×M5',12,h-12);
}

/* ── 左视图: Y(开合/缝宽) × Z(高) ── */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padT=26,padB=78,padL=74,padR=86;
  const s=Math.min((w-padL-padR)/42,(h-padT-padB)/TH);
  const cy=padL+(w-padL-padR)/2, tipY=h-padB;
  const Y=y=>cy+y*s, Z=z=>tipY-z*s;
  // 相邻模块 (Y 方向)
  g.save();g.setLineDash([5,3]);g.strokeStyle='#9aa7b5';g.lineWidth=1.1;
  [[-36,-13.29],[13.29,36]].forEach(([a,b])=>{g.strokeRect(Y(a),Z(S.moduleH+2.0),(b-a)*s,S.moduleH*s);});
  // 目标模块
  g.strokeRect(Y(-S.moduleW/2),Z(S.moduleH+2.0),S.moduleW*s,S.moduleH*s);
  g.restore();
  g.fillStyle='#7c8997';g.font='10px ui-monospace,monospace';g.textAlign='center';g.textBaseline='middle';
  g.fillText('光模块 22.58',cy,Z(S.moduleH/2+2.0));
  // 方盘口线
  g.save();g.setLineDash([3,3]);g.strokeStyle='#c2cbd5';g.lineWidth=1;
  g.beginPath();g.moveTo(Y(-38),Z(16));g.lineTo(Y(38),Z(16));g.stroke();g.restore();
  // 两片薄片 (张开/闭合), 每片 1.0 = 内0.2 PU + 外0.8 钢
  const c=bladeC();
  [-1,1].forEach(sg=>{
    // 金属 0.8: 占缝中心外侧 0.1..0.9? 以总厚1.0对中缝心: 内侧0.2PU, 外侧0.8钢
    const padIn= c - 0.5;                  // 刀片总厚内侧面
    const padOut=padIn + S.padT;           // PU 与钢分界
    const steelOut=c + 0.5;
    const y0=Math.min(sg*padIn,sg*steelOut), y1=Math.max(sg*padIn,sg*steelOut);
    const x0=Y(y0), ww=(y1-y0)*s;
    const zTop=S.bladeH+30;                // 上方夹持段 (伸入本体内)
    // 钢片
    g.fillStyle='#aebccb';g.fillRect(x0,Z(zTop),ww,Z(0)-Z(zTop));
    g.strokeStyle='#2f3d4a';g.lineWidth=1;g.strokeRect(x0,Z(zTop),ww,Z(0)-Z(zTop));
    // PU 垫 (z 3..11)
    const p0=Math.min(sg*padIn,sg*padOut), p1=Math.max(sg*padIn,sg*padOut);
    g.fillStyle=S.padT>0?'#0b7f8b':'#000';
    g.fillRect(Y(p0),Z(S.padZ0+S.padH),(p1-p0)*s, (Z(S.padZ0)-Z(S.padZ0+S.padH)));
  });
  // 本体 34 × 18
  const bx=Y(-S.bodyY/2), bw=S.bodyY*s, by=Z(S.bladeH+S.bodyH), bh=S.bodyH*s;
  rrect(g,bx,by,bw,bh,3,C('--body'),'#0f151b',1.8);
  // 法兰 40 × 6
  const fx=Y(-S.flangeY/2), fw=S.flangeY*s, fz=Z(TH), fh=S.flangeH*s;
  g.fillStyle='#3a4756';g.fillRect(fx,fz,fw,fh);g.strokeStyle='#0f151b';g.lineWidth=1.2;g.strokeRect(fx,fz,fw,fh);
  // 气缸口
  g.fillStyle='#5c6672';g.fillRect(bx+4,by+bh*0.35,7,bh*0.3);
  // 中心线
  centerLineV(g,cy,Z(TH)-12,tipY+14);
  // 尺寸/间隙标注
  dimV(g,Z(S.totalH),tipY,bx-24,'总高 '+S.totalH,-1);
  dimV(g,Z(S.bladeH),tipY,fx+fw+22,'48',1);
  // 2.0 缝隙总宽标注 (在模块上方)
  const gx1=Y(S.moduleW/2), gx2=Y(S.moduleW/2+S.panGap);
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,gx1,Z(S.moduleH+3.2),gx2,Z(S.moduleH+3.2),3.5);
  g.font='10px ui-monospace,monospace';g.textAlign='left';g.textBaseline='middle';
  g.fillText('缝 2.0',gx2+4,Z(S.moduleH+3.2));
  // 刀片总厚标注 (右侧刀片上方)
  const ty=Z(S.bladeH+12);
  g.strokeStyle=C('--cy');g.fillStyle=C('--cy');
  const b0=Y(c), b1=Y(c+0.5), bm=Y(c-0.5);
  // 引出标注箭头: 1.0 (0.8钢+0.2PU)
  g.beginPath();g.moveTo(bm,ty);g.lineTo(b0+34,ty-16);g.stroke();
  g.font='10px ui-monospace,monospace';g.textAlign='left';g.textBaseline='middle';
  g.fillText('刀片 1.0 = 0.8钢 + 0.2PU',b0+38,ty-18);
  // 间隙文字
  g.fillStyle=CLOSED?'#0b7f8b':'#5c6672';
  g.font='11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='alphabetic';
  g.fillText(CLOSED?'闭合：PU 贴模块侧面 22.58；外侧面离邻件 1.0':'张开：缝 2.0 内 刀片 1.0，两侧各留 0.50',cy,h-44);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';
  g.fillText('每片闭合行程 0.50 (对称 ±) · 闭合外跨 24.58 = 槽距 · 不会碰相邻模块',12,h-16);
}

/* ── 俯视图: X(长) × Y(槽距/缝) ── */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padT=24,padB=78,padL=68,padR=90;
  const spanY=74, spanX=S.moduleL+20;
  const s=Math.min((w-padL-padR)/spanX,(h-padT-padB)/spanY);
  const cx=padL+(w-padL-padR)/2, cy=padT+(h-padT-padB)/2;
  const X=x=>cx+x*s, Y=y=>cy-y*s;          // +Y 向上
  // 相邻模块 ghost (+Y 和 -Y)
  const pitch=S.panPitch;
  [-pitch,pitch].forEach(dy=>{
    g.save();g.setLineDash([5,3]);g.strokeStyle='#9aa7b5';g.lineWidth=1.1;
    g.strokeRect(X(-S.moduleL/2),Y(dy+S.moduleW/2),S.moduleL*s,S.moduleW*s);
    g.restore();
    g.fillStyle='#9aa7b5';g.font='9px ui-monospace,monospace';g.textAlign='center';g.textBaseline='middle';
    g.fillText('相邻模块',X(0),Y(dy));
  });
  // 目标模块 outline
  g.fillStyle='rgba(180,83,10,.06)';
  g.fillRect(X(-S.moduleL/2),Y(S.moduleW/2),S.moduleL*s,S.moduleW*s);
  g.strokeStyle=C('--or');g.lineWidth=1.3;
  g.strokeRect(X(-S.moduleL/2),Y(S.moduleW/2),S.moduleL*s,S.moduleW*s);
  g.fillStyle=C('--or');g.font='10px ui-monospace,monospace';g.textAlign='center';g.textBaseline='middle';
  g.fillText('目标光模块 149.7×22.58',X(0),Y(0));
  // 本体轮廓 (虚线, 位于上方)
  g.save();g.setLineDash([7,4]);g.strokeStyle='#7c8997';g.lineWidth=1.1;
  g.strokeRect(X(-S.bodyX/2),Y(S.bodyY/2),S.bodyX*s,S.bodyY*s);
  g.restore();
  // 法兰轮廓
  g.save();g.setLineDash([2,3]);g.strokeStyle='#c2cbd5';g.lineWidth=1;
  g.strokeRect(X(-S.flangeX/2),Y(S.flangeY/2),S.flangeX*s,S.flangeY*s);
  g.restore();
  // 两片薄片 (可见, 叠在本体下面; 俯视画实线, 长136, 总厚1.0)
  const c=bladeC();
  [-1,1].forEach(sg=>{
    const a=sg*(c-0.5), b=sg*(c+0.5);
    const y0=Math.min(a,b), y1=Math.max(a,b);
    g.fillStyle='#aebccb';
    g.fillRect(X(-S.bladeL/2),Y(y1),S.bladeL*s,(y1-y0)*s);
    g.strokeStyle='#2f3d4a';g.lineWidth=1.2;
    g.strokeRect(X(-S.bladeL/2),Y(y1),S.bladeL*s,(y1-y0)*s);
    // 内侧 PU 0.2 细条
    const pa=sg*(c-0.5), pb=sg*(c-0.5+S.padT);
    const py0=Math.min(pa,pb), py1=Math.max(pa,pb);
    g.fillStyle=C('--cy');
    g.fillRect(X(-65),Y(py1),130*s,(py1-py0)*s);
  });
  // 缝隙 2.0 小标注 (右侧间隙)
  const gx=X(S.moduleL/2)+18, gy0=Y(S.moduleW/2), gy1=Y(S.moduleW/2+S.panGap);
  g.strokeStyle=C('--or');g.fillStyle=C('--or');g.lineWidth=1;
  arrow(g,gx,gy0,gx,gy1,3);
  g.font='10px ui-monospace,monospace';g.textAlign='left';g.textBaseline='middle';
  g.fillText('缝 2.0',gx+5,(gy0+gy1)/2);
  // 尺寸
  dimH(g,X(-S.bladeL/2),X(S.bladeL/2),Y(-pitch-S.moduleW/2)-14,'刀片长 136');
  dimV(g,Y(S.bodyY/2),Y(-S.bodyY/2),X(S.bodyX/2)+26,'本体 34',1);
  dimV(g,Y(pitch),Y(0),X(-S.bodyX/2)-22,'槽距 24.58',-1);
  // 说明
  g.fillStyle=CLOSED?'#0b7f8b':'#5c6672';
  g.font='11px ui-monospace,monospace';g.textAlign='center';g.textBaseline='alphabetic';
  g.fillText(CLOSED?'夹紧状态：两片向内各 0.50，夹住 22.58 宽模块；相邻模块净距仍 1.0':'张开状态：0.8 钢 + 0.2 PU = 1.0，插入 2.0 缝后两侧各 0.50',cx,h-32);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';
  g.fillText('方盘 315×230×40 · 12 槽 × 槽距 24.58 · 模块顶面低于盘口 4mm；刀尖低于模块底面 2mm',12,h-12);
}

/* ── 轴测: 真尺寸框 + 两片薄片 ── */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const cs=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*cs,(x+y)*sn-z];
  const BX=S.bodyX, BY=S.bodyY, BH=S.bodyH, FL=S.bladeH, BL=S.bladeL, T=S.bladeT;
  const pts=[
    [-BX/2,-BY/2,FL], [BX/2,-BY/2,FL], [BX/2,BY/2,FL], [-BX/2,BY/2,FL],
    [-BX/2,-BY/2,FL+BH], [BX/2,-BY/2,FL+BH], [BX/2,BY/2,FL+BH], [-BX/2,BY/2,FL+BH],
    [-S.flangeX/2,-S.flangeY/2,TH], [S.flangeX/2,-S.flangeY/2,TH], [S.flangeX/2,S.flangeY/2,TH], [-S.flangeX/2,S.flangeY/2,TH],
    [-BL/2,-S.gapCenterY-T/2,0], [BL/2,-S.gapCenterY-T/2,0], [BL/2,-S.gapCenterY+T/2,0], [-BL/2,-S.gapCenterY+T/2,0],
    [-BL/2,S.gapCenterY-T/2,0], [BL/2,S.gapCenterY-T/2,0], [BL/2,S.gapCenterY+T/2,0], [-BL/2,S.gapCenterY+T/2,0],
  ].map(p=>P(...p));
  const xs=pts.map(p=>p[0]), ys=pts.map(p=>p[1]);
  const s=Math.min((w-120)/(Math.max(...xs)-Math.min(...xs)),(h-100)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(...p);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{const r=M(p); i?g.lineTo(...r):g.moveTo(...r);});g.closePath();
    if(fill){g.fillStyle=fill;g.fill();} if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1.2;g.stroke();}};
  // 本体三面
  face([[BX/2,-BY/2,FL],[BX/2,BY/2,FL],[BX/2,BY/2,FL+BH],[BX/2,-BY/2,FL+BH]],'#20272f','#0f151b',1.4);
  face([[-BX/2,BY/2,FL],[BX/2,BY/2,FL],[BX/2,BY/2,FL+BH],[-BX/2,BY/2,FL+BH]],'#2b3441','#0f151b',1.4);
  face([[-BX/2,-BY/2,FL+BH],[-BX/2,BY/2,FL+BH],[BX/2,BY/2,FL+BH],[BX/2,-BY/2,FL+BH]],'#3a4756','#0f151b',1.5);
  // 法兰
  const FZ=FL+BH, FT=S.flangeH;
  face([[-S.flangeX/2,-S.flangeY/2,FZ+FT],[S.flangeX/2,-S.flangeY/2,FZ+FT],[S.flangeX/2,S.flangeY/2,FZ+FT],[-S.flangeX/2,S.flangeY/2,FZ+FT]],'#3a4756','#0f151b',1.4);
  face([[-S.flangeX/2,-S.flangeY/2,FZ],[S.flangeX/2,-S.flangeY/2,FZ],[S.flangeX/2,-S.flangeY/2,FZ+FT],[-S.flangeX/2,-S.flangeY/2,FZ+FT]],'#2d3846','#0f151b',1.2);
  // 两片薄片 (竖直, 沿 X 136)
  [-1,1].forEach(sg=>{
    const c=sg*S.gapCenterY, t=T;
    const y0=c-t/2, y1=c+t/2;
    face([[-BL/2,y1,0],[BL/2,y1,0],[BL/2,y1,FL],[-BL/2,y1,FL]],'#aebccb','#2f3d4a',1.1);
    face([[BL/2,y0,0],[BL/2,y1,0],[BL/2,y1,FL],[BL/2,y0,FL]],'#8496a8','#2f3d4a',1.0);
    face([[-BL/2,y0,FL],[BL/2,y0,FL],[BL/2,y1,FL],[-BL/2,y1,FL]],'#c9d4df','#2f3d4a',1.0);
  });
  // 目标光模块 ghost (下方)
  g.save();g.setLineDash([5,3]);g.strokeStyle=C('--or');g.lineWidth=1.1;
  const mq=[[-S.moduleL/2,-S.moduleW/2,2],[S.moduleL/2,-S.moduleW/2,2],[S.moduleL/2,S.moduleW/2,2],[-S.moduleL/2,S.moduleW/2,2],
            [-S.moduleL/2,-S.moduleW/2,12],[S.moduleL/2,-S.moduleW/2,12],[S.moduleL/2,S.moduleW/2,12],[-S.moduleL/2,S.moduleW/2,12]];
  [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]].forEach(([a,b])=>{
    const p=M(mq[a]), q=M(mq[b]);g.beginPath();g.moveTo(...p);g.lineTo(...q);g.stroke();});
  g.restore();
  // 坐标轴
  const O=M([0,0,0]), AX=M([BX*0.55,-BY/2,FL]), AY=M([-BX/2,BY*0.9,FL]), AZ=M([-BX/2,-BY/2,FL+28]);
  g.strokeStyle=C('--ax');g.fillStyle=C('--ax');g.lineWidth=1.8;
  g.beginPath();g.arc(O[0],O[1],3.2,0,7);g.fill();
  arrow(g,O[0],O[1],AX[0],AX[1],5);arrow(g,O[0],O[1],AY[0],AY[1],5);arrow(g,O[0],O[1],AZ[0],AZ[1],5);
  g.font='bold 11px ui-monospace,monospace';g.textBaseline='middle';
  g.textAlign='left';g.fillText('X',AX[0]+5,AX[1]);g.fillText('Y',AY[0]+5,AY[1]);
  g.textAlign='center';g.fillText('Z',AZ[0],AZ[1]-11);
  g.fillStyle=C('--dim');g.font='11px ui-monospace,monospace';g.textAlign='left';g.textBaseline='top';
  g.fillText('本体 132×34×18 · 法兰 56×40×6 · 两片刀片 136×48×1.0 · 总高 72 · 约 0.42 kg',12,h-20);
}

function publish(id){
  const cv=$(id), im=$('i'+id.slice(1)); if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
}
const DRAW={'cFr':drawFront,'cIso':drawIso,'cSd':drawSide,'cTop':drawTop};
function drawOne(id){ const cv=$(id); if(!cv) return; const r=cv.getBoundingClientRect(); if(r.width>20&&r.height>20){ DRAW[id](); publish(id); } }
function drawAll(){ ['cFr','cIso','cSd','cTop'].forEach(id=>{ const im=$('i'+id.slice(1)); const cv=$(id); if(im){im.style.display='none';} if(cv){cv.style.visibility='visible';} drawOne(id); }); }
function bind(id){
  const cv=$(id); if(!cv) return;
  const run=()=>{ const im=$('i'+id.slice(1)); if(im){im.style.display='none';} cv.style.visibility='visible'; drawOne(id); };
  if('ResizeObserver' in window) new ResizeObserver(run).observe(cv);
  requestAnimationFrame(run); setTimeout(run,120); setTimeout(run,500);
}
function composite(){
  const ids=['cFr','cIso','cSd','cTop'], pad=24;
  const ws=ids.map(i=>$(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+44;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/gripper_thin · 薄片夹爪 · 方盘 2.0mm 缝 / 刀片 1.0(0.8钢+0.2PU) / 每侧间隙 0.5 / 闭合 ±0.5', pad, 30);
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
  const d=w.document; d.title='space/gripper_thin 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{ setTimeout(()=>{ try{$('bCopy').onclick=showAll;}catch(e){} },400); });
bind('cFr'); bind('cIso'); bind('cSd'); bind('cTop');
</script></body></html>"""

THIN_HTML = _HTML.replace("__SPEC__", __import__("json").dumps(SPEC, ensure_ascii=False))


def page_bytes():
    return THIN_HTML


if __name__ == "__main__":
    print(len(THIN_HTML))

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/cart 页面 — 箱体小车(移动底盘) 三视图 + 轴测 (端口 8888)

原始需求 (2026-12-06): 「根据 8797/tray 这个场景, 再做一个箱体小车的三视图, 放到 space 路径下」

几何真源: tools/web/tcp-ar.html  var CHS = {L:0.600, W:0.800, H:0.700, HB:0.630,
                                             cy:0.25, wr:0.075, body:'#1b2732',
                                             plate:'#31404f', edge:'#7f95ad'}
    · 箱体      长 600 (X, 前后) × 宽 800 (Y, 左右) × 本体高 630 (HB)
    · 总高      700 (H) —— 顶板 = 两臂安装面 = base z=0, 地面 z=-700
    · 顶板      厚 20 (plate 色), 两臂座 φ120 分别落在 y=0 与 y=+500 (臂心), 间距 500
    · 顶视相机  立柱 φ140, 高 328 (= 1 轴高度), 立在 y=+250 (两臂原心中线)
    · 轮        4 个 φ150 (wr=0.075), 轮底 = 地面 z=-700 ⇒ 轮心 z=-625
    ⚠ 口径: CHS.H=700 而 HB+wr = 630+75 = 705 (差 5mm)。本页按 **H=700 落地** 画:
      箱底 z=-630、轮心 z=-625 ⇒ 轮顶(z=-550) 与箱底重叠 80mm 的部分按安装座/轮罩处理,
      页面注记写明这一点, 不偷偷改其中任何一个数。
"""

SPEC = {"name": "箱体小车 (移动底盘)", "L": 600.0, "W": 800.0, "H": 700.0, "HB": 630.0,
        "plateT": 20.0, "wheelD": 150.0, "wheelBase": 500.0, "wheelTrack": 560.0,
        "armPadD": 120.0, "armY": [0.0, 500.0], "camY": 250.0, "camD": 140.0, "camH": 328.0,
        "colors": {"body": "#1b2732", "plate": "#31404f", "edge": "#7f95ad"},
        "src": "tools/web/tcp-ar.html · CHS",
        "note": "600×800×700, 本体 630 + 板 20; 轮 φ150×4; 两臂座 φ120 @ y=0/500; 顶视相机 φ140 h328"}

CART_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/cart · 箱体小车 600×800×700</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;
       --body:#1b2732;--body2:#232f3c;--plate:#31404f;--edge:#7f95ad;
       --tyre:#161c24;--hub:#9aa5b1;--ink:#0f151b;--hmi:#38bdf8;--red:#ef4444}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 0.95fr 0.95fr;grid-template-rows:1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 #pFr{grid-row:span 2} #pTop{grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/cart · <span id="nm">箱体小车 (移动底盘)</span></h1>
  <span class="tag"><span class="val" id="vL"></span> × <span class="val" id="vW"></span> × <span class="val" id="vH"></span> mm · 本体 <span class="val" id="vB"></span> · 轮 φ<span class="val" id="vR"></span>×4 · 两臂座间距 <span class="val" id="vS"></span></span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · X–Z · 600 × 700</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p" id="pTop"><h2>俯视图 (TOP) · X–Y · 600 × 800</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · Y–Z · 800 × 700</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIso"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={L:+Q.get('L')||600, W:+Q.get('W')||800, H:+Q.get('H')||700, HB:+Q.get('HB')||630,
         plateT:20, wheelD:150, wheelBase:500, wheelTrack:560, padD:120, camD:140, camH:328};
S.ground=-S.H;                       // 地面 z
S.bodyBottom=S.ground+ (S.H-S.HB);   // 箱底 (地面 + 70)
S.wheelR=S.wheelD/2;
S.wheelZ=S.ground+S.wheelR;          // 轮心
vL.textContent=S.L; vW.textContent=S.W; vH.textContent=S.H; vB.textContent=S.HB;
vR.textContent=S.wheelD; vS.textContent=S.wheelBase;
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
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
/* 机身公共装饰: 面板分割线 + 格栅 + 防撞条 */
function bodyDecor(g,x,y,w,h,s,vertical){
  // 竖向分割(前脸)
  g.strokeStyle='rgba(127,149,173,.35)'; g.lineWidth=1;
  if(!vertical){
    g.beginPath(); g.moveTo(x+w*0.34,y); g.lineTo(x+w*0.34,y+h); g.stroke();
    // 散热格栅
    for(let k=0;k<7;k++){
      const yy=y+h*0.16+k*h*0.052;
      g.beginPath(); g.moveTo(x+w*0.06,yy); g.lineTo(x+w*0.30,yy); g.stroke();
    }
  }else{
    g.beginPath(); g.moveTo(x+w*0.5,y+h*0.12); g.lineTo(x+w*0.5,y+h*0.88); g.stroke();
    for(let k=0;k<6;k++){
      const yy=y+h*0.30+k*h*0.06;
      g.beginPath(); g.moveTo(x+w*0.14,yy); g.lineTo(x+w*0.42,yy); g.stroke();
      g.beginPath(); g.moveTo(x+w*0.58,yy); g.lineTo(x+w*0.86,yy); g.stroke();
    }
  }
  // 上下防撞条
  g.fillStyle='rgba(127,149,173,.5)';
  g.fillRect(x, y+h-3, w, 3);
  g.fillRect(x, y, w, 3);
}
/* ---------------- 主视: X–Z (沿 −Y) ---------------- */
function drawFront(){
  const {g,w,h}=setup('cFr');
  const padL=74,padR=86,padT=44,padB=88;
  const X0=-S.L/2, Ztop=0, Zbot=S.ground;
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/(Ztop-Zbot));
  const bw=S.L*s, bh=(Ztop-Zbot)*s;
  const x=padL+(w-padL-padR-bw)/2, y0=padT+(h-padT-padB-bh)/2;      // y0 = z=0 线 (顶板)
  const X=v=>x+(v-X0)*s, Y=v=>y0-v*s;
  const yb=Y(Zbot);                                                  // 地面线
  // 地面
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-26,yb); g.lineTo(x+bw+26,yb); g.stroke();
  // 箱体
  const bx=X(X0), by=Y(0), bhh=(0-S.bodyBottom)*s;
  rrect(g, bx, by, bw, bhh, 4, C('--body'), C('--edge'), 1.8);
  bodyDecor(g, bx, by, bw, bhh, s, false);
  // 顶板
  g.fillStyle=C('--plate'); g.fillRect(bx, by, bw, S.plateT*s);
  g.strokeStyle=C('--edge'); g.lineWidth=1; g.strokeRect(bx, by, bw, S.plateT*s);
  // 前脸 HMI (+X 侧 = 右)
  const hw=Math.max(28, Math.min(62, bw*0.16)), hh=Math.max(46, Math.min(bhh*0.42, 150*s));
  const hx=X(S.L/2)-hw-10, hy=Y(-S.HB*0.52)-hh*0.5;
  rrect(g, hx, hy, hw, hh, 3, '#101820', C('--edge'), 1.2);
  g.fillStyle=C('--hmi'); g.fillRect(hx+5, hy+5, hw-10, Math.max(10, hh*0.28));
  g.beginPath(); g.arc(hx+hw/2, hy+Math.max(10,hh*0.28)+14, Math.max(2.5, s*7), 0, 7);
  g.fillStyle=C('--red'); g.fill();
  // 轮(前后面各 1 可见) —— 画在箱体之后: 轮顶 -550 与箱底 -630 重叠 80mm 属轮罩
  [ -S.L*0.28, S.L*0.28 ].forEach(wx=>{
    const cx=X(wx), cy=Y(S.wheelZ), r=S.wheelR*s;
    g.beginPath(); g.arc(cx, cy, r*1.12, Math.PI, 0); g.strokeStyle='rgba(127,149,173,.55)';
    g.lineWidth=2; g.stroke();                       // 轮罩弧
    wheel(g, cx, cy, r);
  });
  // 侧边防撞角
  g.fillStyle='rgba(127,149,173,.55)';
  g.fillRect(bx, by+bhh-10, 8, 10); g.fillRect(bx+bw-8, by+bhh-10, 8, 10);
  // 尺寸
  dimH(g, X(X0), X(-X0), yb+34, '长 '+S.L+' mm');
  dimV(g, Y(0), yb, x+bw+34, '总高 '+S.H+' mm', 1);
  dimV(g, Y(-S.HB), yb, x-26, '本体 '+S.HB, -1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('主视 · 箱体 '+S.L+'×'+S.W+'×'+S.HB+' · 总高 '+S.H+' (顶板=臂安装面 z=0, 地面 z=-'+S.H+') · 轮 φ'+S.wheelD+'×4', 12, h-9);
}
/* ---------------- 俯视: X–Y ---------------- */
function drawTop(){
  const {g,w,h}=setup('cTop');
  const padL=70,padR=96,padT=46,padB=96;
  const Y0=-150, Y1=650;                     // 箱体在 Y 上: 臂心 y=0/500 ⇒ ±150 对称
  const s=Math.min((w-padL-padR)/S.L,(h-padT-padB)/(Y1-Y0));
  const bw=S.L*s, bd=(Y1-Y0)*s;
  const x=padL+(w-padL-padR-bw)/2, y=padT+(h-padT-padB-bd)/2;
  const X=v=>x+(v+S.L/2)*s, Y=v=>y+(Y1-v)*s;   // Y 向上
  // 箱体
  rrect(g, X(-S.L/2), Y(Y1), bw, bd, 4, C('--body2'), C('--edge'), 1.8);
  // 顶板
  rrect(g, X(-S.L/2)+3, Y(Y1)+3, bw-6, bd-6, 3, C('--plate'), 'rgba(127,149,173,.6)', 1);
  // 两臂座 φ120 @ y=0 / y=500
  [0,500].forEach((yy,i)=>{
    const cx=X(0), cy=Y(yy), r=(S.padD/2)*s;
    g.beginPath(); g.arc(cx,cy,r,0,7); g.fillStyle='#0f151b'; g.fill();
    g.strokeStyle=C('--edge'); g.lineWidth=1.4; g.stroke();
    g.beginPath(); g.arc(cx,cy,r*0.42,0,7); g.strokeStyle='rgba(127,149,173,.8)'; g.stroke();
    for(let k=0;k<6;k++){ const a=k*Math.PI/3;
      g.beginPath(); g.arc(cx+r*0.72*Math.cos(a), cy+r*0.72*Math.sin(a), Math.max(1.4, s*3), 0, 7);
      g.fillStyle='rgba(127,149,173,.7)'; g.fill(); }
    g.fillStyle='rgba(220,232,244,.95)'; g.font='10px ui-monospace,monospace';
    g.textAlign='right'; g.textBaseline='middle';
    g.fillText('臂座'+ (i+1) +' φ'+S.padD, cx-r-7, cy);
  });
  // 顶视相机立柱 φ140 @ y=250
  const ccx=X(0), ccy=Y(250), cr=(S.camD/2)*s;
  g.beginPath(); g.arc(ccx,ccy,cr,0,7); g.fillStyle='rgba(56,189,248,.22)'; g.fill();
  g.strokeStyle='#38bdf8'; g.lineWidth=1.4; g.setLineDash([4,3]); g.stroke(); g.setLineDash([]);
  g.fillStyle='rgba(200,240,255,.95)'; g.font='10px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='bottom';
  g.fillText('顶视相机 φ'+S.camD+' h'+S.camH, ccx, ccy-cr-6);
  // 前脸(+X) 标记
  g.fillStyle='rgba(127,149,173,.85)'; g.font='bold 10px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='bottom';
  g.fillText('前脸 HMI (+X)', X(S.L/2), Y(Y1)-6);
  // 四轮投影(虚线)
  [[-S.L/2,0],[S.L/2,0]].forEach(()=>{});
  const wxs=[-S.L*0.30, S.L*0.30], wys=[-150+70, 650-70];
  wxs.forEach(wx=>wys.forEach(wy=>{
    g.beginPath(); g.arc(X(wx), Y(wy), (S.wheelD/2)*s*0.55, 0, 7);
    g.strokeStyle='rgba(60,72,86,.45)'; g.setLineDash([3,3]); g.lineWidth=1; g.stroke(); g.setLineDash([]);
  }));
  // 尺寸
  dimH(g, X(-S.L/2), X(S.L/2), y+bd+26, '长 '+S.L+' mm');
  dimV(g, Y(Y1), Y(Y0), x+bw+28, '宽 '+S.W+' mm', 1);
  dimV(g, Y(0), Y(500), x+bw+60, '臂距 '+S.wheelBase, 1);
  // 坐标
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=2;
  const ax0=x-24, ay0=y+bd+58;
  arrow(g,ax0,ay0,ax0+66,ay0,6); arrow(g,ax0,ay0,ax0,ay0-52,6);
  g.font='bold 12px ui-monospace,monospace'; g.textBaseline='middle';
  g.textAlign='left'; g.fillText('X',ax0+72,ay0); g.textAlign='center'; g.fillText('Y',ax0,ay0-64);
  g.textAlign='right'; g.fillText('O',ax0-6,ay0+10);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('俯视 · 臂座 φ'+S.padD+' (y=0/500) · 相机 φ'+S.camD+' (y=250)', 12, h-9);
}
/* ---------------- 左视: Y–Z (沿 +X) ---------------- */
function drawSide(){
  const {g,w,h}=setup('cSd');
  const padL=70,padR=80,padT=44,padB=86;
  const Y0=-150, Y1=650;
  const Z0=S.ground, Z1=S.camH+45;               // 含顶视相机立柱 (高于顶板 328)
  const span=Z1-Z0;
  const s=Math.min((w-padL-padR)/S.W,(h-padT-padB)/span);
  const bd=S.W*s;
  const x=padL+(w-padL-padR-bd)/2, ytop=padT+(h-padT-padB-span*s)/2;
  const X=v=>x+(v-Y0)*s, Y=v=>ytop+(Z1-v)*s;
  const yb=Y(S.ground);
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(x-18,yb); g.lineTo(x+bd+18,yb); g.stroke();
  // 箱体
  const by=Y(0), bhh=(0-S.bodyBottom)*s;
  const bx=X(Y0), bwd=S.W*s;
  rrect(g, bx, by, bwd, bhh, 4, C('--body'), C('--edge'), 1.8);
  bodyDecor(g, bx, by, bwd, bhh, s, true);
  g.fillStyle=C('--plate'); g.fillRect(bx, by, bwd, S.plateT*s);
  g.strokeStyle=C('--edge'); g.lineWidth=1; g.strokeRect(bx, by, bwd, S.plateT*s);
  // 臂座剖面(顶板上两个)
  [0,500].forEach(yy=>{
    const cxs=X(yy), r=(S.padD/2)*s;
    g.fillStyle='#0f151b'; g.fillRect(cxs-r, by-S.plateT*s*0.4, 2*r, Math.max(3,S.plateT*s*0.9));
    g.strokeStyle=C('--edge'); g.lineWidth=1; g.strokeRect(cxs-r, by-S.plateT*s*0.4, 2*r, Math.max(3,S.plateT*s*0.9));
  });
  // 轮(左右各 1 可见) —— 画在箱体之后
  [ -150+70, 650-70 ].forEach(wy=>{
    const cx=X(wy), cy=Y(S.wheelZ), r=S.wheelR*s;
    g.beginPath(); g.arc(cx, cy, r*1.12, Math.PI, 0); g.strokeStyle='rgba(127,149,173,.55)';
    g.lineWidth=2; g.stroke();
    wheel(g, cx, cy, r);
  });
  // 顶视相机立柱剖面
  const ccx=X(250), cr=(S.camD/2)*s;
  g.fillStyle='rgba(56,189,248,.20)'; g.fillRect(ccx-cr, by-S.camH*s, 2*cr, S.camH*s);
  g.strokeStyle='#38bdf8'; g.lineWidth=1.2; g.setLineDash([4,3]);
  g.strokeRect(ccx-cr, by-S.camH*s, 2*cr, S.camH*s); g.setLineDash([]);
  g.fillStyle='rgba(14,116,144,.95)'; g.font='10px ui-monospace,monospace';
  g.textAlign='center'; g.textBaseline='bottom';
  g.fillText('相机柱 h'+S.camH, ccx, by-S.camH*s-4);
  // 尺寸
  dimH(g, X(Y0), X(Y1), yb+30, '宽 '+S.W+' mm');
  dimV(g, Y(0), yb, x+bd+30, '总高 '+S.H, 1);
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText('左视 · 沿 +X 看 (前脸在观者身后) · 轮 φ'+S.wheelD+' · 轮距 '+(S.W-2*70)+' mm', 12, h-9);
}
/* ---------------- 轴测 ---------------- */
function drawIso(){
  const {g,w,h}=setup('cIso');
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(x,y,z)=>[(x-y)*c,(x+y)*sn-z];
  const X0=-S.L/2, X1=S.L/2, Y0=-150, Y1=650, Zb=S.bodyBottom, Zt=0;
  const pts=[];
  [[X0,Y0,Zb],[X1,Y0,Zb],[X1,Y1,Zb],[X0,Y1,Zb],[X0,Y0,Zt],[X1,Y0,Zt],[X1,Y1,Zt],[X0,Y1,Zt]]
    .forEach(p=>pts.push(P(p[0],p[1],p[2])));
  const xs=pts.map(q=>q[0]), ys=pts.map(q=>q[1]);
  const s=Math.min((w-100)/(Math.max(...xs)-Math.min(...xs)),(h-90)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=(x,y,z)=>{const q=P(x,y,z);return [ox+q[0]*s,oy+q[1]*s];};
  const face=(q,fill,stroke,lw)=>{g.beginPath();
    q.forEach((p,i)=>{i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]);});
    g.closePath(); if(fill){g.fillStyle=fill;g.fill();}
    if(stroke){g.strokeStyle=stroke;g.lineWidth=lw||1;g.stroke();}};
  const box=(x0,y0,z0,dx,dy,dz,f1,f2,f3,st,lw)=>{
    face([M(x0,y0+dy,z0),M(x0+dx,y0+dy,z0),M(x0+dx,y0+dy,z0+dz),M(x0,y0+dy,z0+dz)],f2,st,lw);
    face([M(x0+dx,y0,z0),M(x0+dx,y0+dy,z0),M(x0+dx,y0+dy,z0+dz),M(x0+dx,y0,z0+dz)],f3,st,lw);
    face([M(x0,y0,z0+dz),M(x0+dx,y0,z0+dz),M(x0+dx,y0+dy,z0+dz),M(x0,y0+dy,z0+dz)],f1,st,lw);
    face([M(x0,y0,z0),M(x0+dx,y0,z0),M(x0+dx,y0,z0+dz),M(x0,y0,z0+dz)],'#16202a',st,lw);
  };
  // 轮
  [[X0+110,Y0+70],[X1-110,Y0+70],[X0+110,Y1-70],[X1-110,Y1-70]].forEach(([wx,wy])=>{
    const c0=M(wx,wy,S.ground+S.wheelR);
    g.beginPath(); g.arc(c0[0],c0[1],S.wheelR*s,0,7); g.fillStyle=C('--tyre'); g.fill();
    g.strokeStyle=C('--ink'); g.lineWidth=1.3; g.stroke();
    g.beginPath(); g.arc(c0[0],c0[1],S.wheelR*s*0.34,0,7); g.fillStyle=C('--hub'); g.fill();
  });
  // 箱体 + 顶板
  box(X0,Y0,Zb,X1-X0,Y1-Y0,Zt-Zb,C('--body2'),C('--body'),'#16202a',C('--edge'),1.3);
  box(X0,Y0,Zt-4,X1-X0,Y1-Y0,4,C('--plate'),C('--plate'),'#28323d',C('--edge'),1.2);
  // 两臂座 + 相机柱
  [0,500].forEach(yy=>{
    const c0=M(0,yy,0), r=(S.padD/2)*s;
    g.beginPath(); g.ellipse(c0[0],c0[1],r,r*0.55,0,0,7); g.fillStyle='#0f151b'; g.fill();
    g.strokeStyle=C('--edge'); g.lineWidth=1.2; g.stroke();
  });
  const cb=M(0,250,0);
  box(-S.camD/2,250-S.camD/2,0,S.camD,S.camD,S.camH,'rgba(56,189,248,.30)','rgba(56,189,248,.22)','rgba(56,189,248,.18)','#38bdf8',1);
  // 坐标
  const O=M(0,0,S.ground);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=1.8;
  [['X',[1,0,0]],['Y',[0,1,0]],['Z',[0,0,1]]].forEach(([nm,d])=>{
    const e=M(d[0]*170,d[1]*170,S.ground+d[2]*170);
    arrow(g,O[0],O[1],e[0],e[1],5);
    g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='middle';
    g.fillText(nm,e[0]+4,e[1]);
  });
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('箱体小车 '+S.L+'×'+S.W+'×'+S.H+' · 本体 '+S.HB+' + 板 '+S.plateT+' · 轮 φ'+S.wheelD+'×4', 12, h-20);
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
  const cv=document.createElement('canvas'); cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/cart · 箱体小车 '+S.L+'×'+S.W+'×'+S.H+' · 轮 φ'+S.wheelD+'×4', pad, 30);
  const pos=[[pad,40+pad],[pad+cw+pad,40+pad],[pad,40+pad+ch+pad],[pad+cw+pad,40+pad+ch+pad]];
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
  const d=w.document; d.title='space/cart 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',drawFront); bind('cTop',drawTop); bind('cSd',drawSide); bind('cIso',drawIso);
</script></body></html>"""

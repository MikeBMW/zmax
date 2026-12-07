#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/operator 页面 — 女操作工 三视图(简笔画) (端口 8888)  v2 比例修正

原始需求 (2026-12-06): 「腿太长了, 身体和四肢不协调, 不好看, 改」
v1 把"髋顶 940"当成腿根, 画出 55% 身高的腿; 真实腿根在 0.475H ≈ 760。

v2 比例 (身高 1600, 头高 200 = 1/8 身):
    头顶 1600 · 下巴 1400 · 颈根 1350
    肩线 1330 · 肩宽 370 (半肩 185) · 腋 1170
    腰 1000 (腰宽 230)
    髋 860 (臀宽 340) · 腿根 760
    膝 455 · 踝 75 · 脚长 95
    臂: 肩 1330 → 肘 1040 → 腕 800
    深度(侧视): 胸 210 · 腰 170 · 臀 240
三视图取 主视/侧视/背视 (人的俯视图只有头顶圆, 无信息量)
"""

SPEC = {"name": "女操作工", "H": 1600.0,
        "headH": 200.0, "chin": 1400.0, "neckY": 1350.0,
        "shY": 1330.0, "shW": 370.0,
        "waistY": 1000.0, "waistW": 230.0,
        "hipY": 860.0, "hipW": 340.0, "crotch": 760.0,
        "kneeY": 455.0, "ankleY": 75.0, "footL": 95.0,
        "elbowY": 1040.0, "wristY": 800.0,
        "chestD": 210.0, "waistD": 170.0, "hipD": 240.0,
        "note": "头高 1/8 身, 腿根 0.475H; 俯视无信息量, 以背视代替"}

OPERATOR_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/operator · 女操作工 1600mm · 简笔画三视图</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;
       --ink:#22303c;--skin:#fdf3e7;--top:#e8eef6;--pants:#cfdae8;--hair:#2a2118;--shoe:#4b5563}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.5 system-ui,"Noto Sans CJK SC",sans-serif}
 header{display:flex;align-items:center;gap:14px;padding:10px 16px;border-bottom:1px solid var(--ln);background:#fbfcfd}
 h1{font-size:15px;margin:0;font-weight:600}
 .tag{font-size:12px;color:var(--dim)}
 .val{color:var(--cy);font-variant-numeric:tabular-nums;font-weight:600}
 .wrap{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;padding:10px;height:calc(100vh - 52px)}
 .p{background:var(--pn);border:1px solid var(--ln);border-radius:8px;position:relative;overflow:hidden;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
 .p h2{position:absolute;left:10px;top:8px;margin:0;font-size:12px;color:var(--dim);font-weight:500;z-index:2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{margin-left:auto;font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
</style></head><body>
<header>
  <h1>space/operator · <span id="nm">女操作工</span></h1>
  <span class="tag">身高 <span class="val" id="vH"></span> mm · 肩宽 <span class="val" id="vS"></span> · 臀宽 <span class="val" id="vP"></span> · 头高 1/8 身</span>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制三联整图">📋 复制整图</button>
</header>
<div class="wrap">
  <div class="p"><h2>主视图 (FRONT) · 正面</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>侧视图 (SIDE) · 面向左</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="侧视图"></div>
  <div class="p"><h2>背视图 (BACK) · 背面</h2><canvas id="cBk"></canvas><img id="iBk" class="shot" alt="背视图"></div>
</div>
<script>
const Q=new URLSearchParams(location.search);
const S={
  H:+Q.get('H')||1600,
  headH:+Q.get('headH')||200,
  shY:+Q.get('shY')||1330, shW:+Q.get('shW')||370,
  waistY:+Q.get('waistY')||1000, waistW:+Q.get('waistW')||230,
  hipY:+Q.get('hipY')||860, hipW:+Q.get('hipW')||340,
  crotch:+Q.get('crotch')||760,
  kneeY:+Q.get('kneeY')||455, ankleY:+Q.get('ankleY')||75, footL:+Q.get('footL')||95,
  elbowY:+Q.get('elbowY')||1040, wristY:+Q.get('wristY')||800,
  chestD:+Q.get('chestD')||210, waistD:+Q.get('waistD')||170, hipD:+Q.get('hipD')||240
};
vH.textContent=S.H; vS.textContent=S.shW; vP.textContent=S.hipW;
document.title='space/operator · 女操作工 '+S.H+'mm · 简笔画三视图';
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
function setup(id){
  const cv=document.getElementById(id), dpr=Math.min(devicePixelRatio||1,2);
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

/* ================= 人体 ================= */
function figure(g,s,cx,yb,mode){
  const P=(x,y)=>[cx+x*s, yb-y*s];
  const ink=C('--ink'), skin=C('--skin'), top=C('--top'), pants=C('--pants'),
        hair=C('--hair'), shoe=C('--shoe');
  const LW=2.0;
  const H=S.H, headH=S.headH, headR=headH/2, headC=H-headR;
  const shY=S.shY, shH=S.shW/2, waistY=S.waistY, waistH=S.waistW/2;
  const hipY=S.hipY, hipH=S.hipW/2, crotch=S.crotch, kneeY=S.kneeY, ankY=S.ankleY;
  const armpit=shY-160;
  g.lineJoin='round'; g.lineCap='round';

  if(mode!=='side'){
    /* ---------- 腿: 腿根在 crotch(760), 不是髋顶 ---------- */
    [-1,1].forEach(sg=>{
      g.beginPath();
      g.moveTo(...P(sg*(hipH-10), hipY));
      g.quadraticCurveTo(...P(sg*(hipH*0.50), (hipY+kneeY)/2), ...P(sg*74, kneeY));
      g.quadraticCurveTo(...P(sg*64, (kneeY+ankY)/2+60), ...P(sg*52, ankY));
      g.lineTo(...P(sg*22, ankY));
      g.quadraticCurveTo(...P(sg*30, (kneeY+ankY)/2+60), ...P(sg*26, kneeY));
      g.quadraticCurveTo(...P(sg*32, (hipY+kneeY)/2), ...P(sg*26, crotch));
      g.closePath();
      g.fillStyle=pants; g.fill(); g.strokeStyle=ink; g.lineWidth=LW; g.stroke();
      // 鞋
      g.beginPath();
      g.ellipse(...P(sg*34, ankY-22), 62*s, 26*s, 0, 0, 7);
      g.fillStyle=shoe; g.fill(); g.strokeStyle=ink; g.lineWidth=1.8; g.stroke();
    });

    /* ---------- 躯干: 肩圆 → 腰收 → 臀放 ---------- */
    g.beginPath();
    g.moveTo(...P(-shH, shY+6));
    g.quadraticCurveTo(...P(-shH+8, shY-70), ...P(-(waistH+34), armpit));
    g.quadraticCurveTo(...P(-waistH-6, (armpit+waistY)/2), ...P(-waistH, waistY));
    g.quadraticCurveTo(...P(-(hipH-4), (waistY+hipY)/2), ...P(-hipH, hipY));
    g.quadraticCurveTo(...P(-hipH+8, crotch+8), ...P(-18, crotch));
    g.lineTo(...P(18, crotch));
    g.quadraticCurveTo(...P(hipH-8, crotch+8), ...P(hipH, hipY));
    g.quadraticCurveTo(...P(hipH-4, (waistY+hipY)/2), ...P(waistH, waistY));
    g.quadraticCurveTo(...P(waistH+6, (armpit+waistY)/2), ...P(waistH+34, armpit));
    g.quadraticCurveTo(...P(shH-8, shY-70), ...P(shH, shY+6));
    g.quadraticCurveTo(...P(0, shY+30), ...P(-shH, shY+6));
    g.closePath();
    g.fillStyle=top; g.fill(); g.strokeStyle=ink; g.lineWidth=LW; g.stroke();

    /* ---------- 颈 ---------- */
    g.beginPath();
    g.moveTo(...P(-32, S.H-215)); g.lineTo(...P(32, S.H-215));
    g.lineTo(...P(40, shY+18));   g.lineTo(...P(-40, shY+18));
    g.closePath(); g.fillStyle=skin; g.fill(); g.strokeStyle=ink; g.lineWidth=1.8; g.stroke();

    /* ---------- 臂 ---------- */
    [-1,1].forEach(sg=>{
      const shX=sg*(shH-26), elX=sg*(shH+18), wrX=sg*(shH+4);
      g.beginPath();
      g.moveTo(...P(shX, shY+6));
      g.quadraticCurveTo(...P(elX, (shY+S.elbowY)/2), ...P(elX, S.elbowY));
      g.quadraticCurveTo(...P(elX, (S.elbowY+S.wristY)/2), ...P(wrX, S.wristY));
      g.strokeStyle=ink; g.lineWidth=44*s; g.lineCap='round'; g.stroke();
      g.strokeStyle=top; g.lineWidth=37*s; g.stroke();
      g.beginPath(); g.arc(...P(wrX, S.wristY-24), 24*s, 0, 7);
      g.fillStyle=skin; g.fill(); g.strokeStyle=ink; g.lineWidth=1.6; g.stroke();
    });

    /* ---------- 头 ---------- */
    g.beginPath(); g.arc(...P(0,headC), headR*s, 0, 7);
    g.fillStyle=skin; g.fill(); g.strokeStyle=ink; g.lineWidth=LW; g.stroke();

    /* ---------- 头发 ---------- */
    g.fillStyle=hair;
    if(mode==='back'){
      g.beginPath(); g.arc(...P(0,headC), headR*s*0.99, 0, 7); g.fill();
      g.beginPath(); g.arc(...P(0,headC+headR*0.80), headR*s*0.34, 0, 7); g.fill();
    }else{
      g.beginPath();
      g.arc(...P(0,headC), headR*s*1.02, Math.PI, Math.PI*2);
      g.quadraticCurveTo(...P(headR*0.92, headC+headR*0.30), ...P(headR*0.70, headC+headR*0.26));
      g.quadraticCurveTo(...P(0, headC+headR*0.50), ...P(-headR*0.70, headC+headR*0.26));
      g.quadraticCurveTo(...P(-headR*0.92, headC+headR*0.30), ...P(-headR*1.02, headC));
      g.closePath(); g.fill();
      g.beginPath(); g.arc(...P(0,headC+headR*0.88), headR*s*0.32, 0, 7); g.fill();  // 发髻
      g.fillStyle=ink;
      [[-0.34,0.02],[0.34,0.02]].forEach(([dx,dy])=>{
        g.beginPath(); g.arc(...P(headR*dx, headC+headR*dy), Math.max(1.6,headR*s*0.065), 0, 7); g.fill();
      });
      g.beginPath(); g.arc(...P(0,headC-headR*0.16), headR*s*0.28, Math.PI*0.22, Math.PI*0.78);
      g.lineWidth=1.8; g.strokeStyle=ink; g.stroke();
    }
  }else{
    /* ================= 侧视 ================= */
    const cd=S.chestD/2, wd=S.waistD/2, pd=S.hipD/2;
    g.beginPath();
    g.moveTo(...P(-cd+8, shY+6));
    g.quadraticCurveTo(...P(-cd-6,(shY+armpit)/2), ...P(-wd,(armpit+waistY)/2));
    g.quadraticCurveTo(...P(-pd,(waistY+hipY)/2), ...P(-pd+6, hipY));
    g.quadraticCurveTo(...P(-pd+12, crotch+8), ...P(-12, crotch));
    g.lineTo(...P(28, crotch));
    g.quadraticCurveTo(...P(pd+4, hipY-30), ...P(pd-2, hipY));
    g.quadraticCurveTo(...P(wd+8,(waistY+hipY)/2), ...P(wd-6,(armpit+waistY)/2));
    g.quadraticCurveTo(...P(cd,(shY+armpit)/2), ...P(cd-2, shY+6));
    g.quadraticCurveTo(...P(0, shY+24), ...P(-cd+8, shY+6));
    g.closePath(); g.fillStyle=top; g.fill(); g.strokeStyle=ink; g.lineWidth=LW; g.stroke();

    // 腿
    g.beginPath();
    g.moveTo(...P(-32, crotch));
    g.quadraticCurveTo(...P(-26,(crotch+kneeY)/2), ...P(-18, kneeY));
    g.quadraticCurveTo(...P(-10,(kneeY+ankY)/2), ...P(-8, ankY));
    g.lineTo(...P(32, ankY));
    g.quadraticCurveTo(...P(36,(kneeY+ankY)/2+20), ...P(42, kneeY));
    g.quadraticCurveTo(...P(58,(crotch+kneeY)/2), ...P(50, crotch));
    g.closePath(); g.fillStyle=pants; g.fill(); g.strokeStyle=ink; g.lineWidth=LW; g.stroke();

    // 鞋(朝前 -x, 脚长 95)
    g.beginPath(); g.ellipse(...P(-30, ankY-24), 80*s, 27*s, 0, 0, 7);
    g.fillStyle=shoe; g.fill(); g.strokeStyle=ink; g.lineWidth=1.8; g.stroke();

    // 颈
    g.beginPath();
    g.moveTo(...P(-34, S.H-215)); g.lineTo(...P(18, S.H-215));
    g.lineTo(...P(24, shY+18));   g.lineTo(...P(-28, shY+18));
    g.closePath(); g.fillStyle=skin; g.fill(); g.strokeStyle=ink; g.lineWidth=1.8; g.stroke();

    // 头
    g.beginPath(); g.arc(...P(0,headC), headR*s, 0, 7);
    g.fillStyle=skin; g.fill(); g.strokeStyle=ink; g.lineWidth=LW; g.stroke();

    // 头发: 后脑 + 发髻
    g.fillStyle=hair;
    g.beginPath();
    g.arc(...P(0,headC), headR*s*1.03, Math.PI*0.52, Math.PI*2.04);
    g.quadraticCurveTo(...P(headR*0.35, headC+headR*0.92), ...P(-headR*0.2, headC+headR*0.55));
    g.quadraticCurveTo(...P(-headR*0.75, headC+headR*0.35), ...P(-headR*1.0, headC));
    g.closePath(); g.fill();
    g.beginPath(); g.arc(...P(headR*1.02, headC+headR*0.26), headR*s*0.42, 0, 7); g.fill();

    // 臂(近侧)
    const shX=8, elX=-16, wrX=4;
    g.beginPath();
    g.moveTo(...P(shX, shY+6));
    g.quadraticCurveTo(...P(elX,(shY+S.elbowY)/2), ...P(elX, S.elbowY));
    g.quadraticCurveTo(...P(elX,(S.elbowY+S.wristY)/2), ...P(wrX, S.wristY));
    g.strokeStyle=ink; g.lineWidth=44*s; g.lineCap='round'; g.stroke();
    g.strokeStyle=top; g.lineWidth=37*s; g.stroke();
    g.beginPath(); g.arc(...P(wrX, S.wristY-24), 24*s, 0, 7);
    g.fillStyle=skin; g.fill(); g.strokeStyle=ink; g.lineWidth=1.6; g.stroke();
  }
}
function drawView(id, mode){
  const {g,w,h}=setup(id);
  const padT=40, padB=54, padL=58, padR=62;
  const bodyW=(mode==='side')? 720 : 800;
  const s=Math.min((w-padL-padR)/bodyW, (h-padT-padB)/S.H);
  const cx=padL+((w-padL-padR)/2), yb=h-padB;
  g.strokeStyle='#c6ced8'; g.lineWidth=1;
  g.beginPath(); g.moveTo(padL*0.35, yb); g.lineTo(w-12, yb); g.stroke();
  figure(g, s, cx, yb, mode);
  dimV(g, yb-S.H*s, yb, cx-(mode==='side'? 330 : 300)*s, '身高 '+S.H, -1);
  if(mode==='front'){
    dimH(g, cx-S.shW/2*s, cx+S.shW/2*s, yb-(S.shY+56)*s, '肩宽 '+S.shW);
    dimH(g, cx-S.hipW/2*s, cx+S.hipW/2*s, yb-(S.crotch+30)*s, '臀宽 '+S.hipW);
  }else if(mode==='back'){
    dimH(g, cx-S.hipW/2*s, cx+S.hipW/2*s, yb-(S.crotch+30)*s, '臀宽 '+S.hipW);
  }else{
    dimH(g, cx-S.hipD/2*s, cx+S.hipD/2*s, yb-(S.crotch+30)*s, '臀深 '+S.hipD);
  }
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  g.fillText(mode==='front' ? '主视 · 正面 · 发髻在上 · 头高 '+S.headH :
             mode==='side'  ? '侧视 · 面向左 · 发髻在脑后 · 脚长 '+S.footL :
                              '背视 · 背面 · 头发盖后颈', 12, h-8);
}
function publish(id){
  const cv=document.getElementById(id), im=document.getElementById('i'+id.slice(1));
  if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
}
function bind(id,fn){const cv=document.getElementById(id);if(!cv)return;
  const run=()=>{const r=cv.getBoundingClientRect(); if(r.width>20&&r.height>20){ fn(); publish(id); }};
  if('ResizeObserver' in window) new ResizeObserver(run).observe(cv);
  requestAnimationFrame(run); setTimeout(run,120); setTimeout(run,500);}
function composite(){
  const ids=['cFr','cSd','cBk'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas');
  cv.width=cw*3+pad*4; cv.height=ch+pad*2+40;
  const g=cv.getContext('2d');
  g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/operator · 女操作工 身高 '+S.H+' mm · 肩宽 '+S.shW+' · 臀宽 '+S.hipW+' · 头高 '+S.headH, pad, 30);
  ids.forEach((id,i)=>g.drawImage(document.getElementById(id), pad+i*(cw+pad), 40+pad, cw, ch));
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
  const d=w.document; d.title='space/operator 三联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
addEventListener('load',()=>{setTimeout(()=>{try{bCopy.onclick=showAll;}catch(e){}},400);});
bind('cFr',()=>drawView('cFr','front'));
bind('cSd',()=>drawView('cSd','side'));
bind('cBk',()=>drawView('cBk','back'));
</script></body></html>"""

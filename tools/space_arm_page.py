#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/arm 页面 — 单臂机器人三视图 (当前 8797 场景的真机姿势) (端口 8888)

原始需求 (2026-12-06): 「根据 8797/tray 这个场景的机器人, 做一个单臂机器人的三视图;
                  这个单臂, 就用当前这个场景的姿势, 放到 space 路径下」

真源 (不自己编):
    · 外形   GET http://127.0.0.1:8797/api/urdf  → 7 条 link 的点云(link 系, 米) + 9 个关节链
    · 姿势   GET http://127.0.0.1:8797/api/tcp    → joints[6] (rad, 真机遥测) + tcp x/y/z + quat
    页面用与 AR 页完全相同的正运动学 (urdfFK: parent · trans·rpy · axisRot) 逐点变换,
    再按三视图投影 + 凸包填充, 得到这条臂在当前姿势下的真实外形。

本文件同时提供 8888 侧的两个代理(避免浏览器跨域):
    /space/arm/urdf.json   转发 8797 /api/urdf (服务端缓存 60s)
    /space/arm/pose.json   转发 8797 /api/tcp  (实时)
"""

import json
import os
import time
import urllib.request

AR = os.environ.get("ZMAX_AR_BASE", "http://127.0.0.1:8797")
_cache = {"t": 0.0, "urdf": None}


def get_urdf():
    """8797 的 URDF 外形 (点云+关节链), 60 秒缓存 (文件不变, 不必每次拉)"""
    now = time.time()
    if _cache["urdf"] and now - _cache["t"] < 60:
        return _cache["urdf"]
    with urllib.request.urlopen(AR + "/api/urdf", timeout=8) as r:
        d = json.loads(r.read().decode("utf-8"))
    _cache.update(t=now, urdf=d)
    return d


def get_pose():
    """8797 的当前真机遥测 (关节角 + TCP + 姿态四元数)"""
    with urllib.request.urlopen(AR + "/api/tcp", timeout=5) as r:
        d = json.loads(r.read().decode("utf-8"))
    return {"ok": bool(d.get("ok")), "joints": d.get("joints"),
            "tcp": [d.get("x"), d.get("y"), d.get("z")],
            "quat": d.get("quat"), "t": d.get("t"), "age_s": d.get("age_s"),
            "stale": d.get("stale"), "frame": d.get("frame"), "src": d.get("src")}


ARM_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space/arm · 单臂机器人三视图 (8797 场景当前姿势)</title>
<style>
 :root{--bg:#fff;--pn:#fff;--ln:#d7dde5;--tx:#151a21;--dim:#5c6672;
       --cy:#0b7f8b;--or:#b4530a;--ax:#0f172a;--met:#8b98a6;--metE:#3f4a55;
       --ink:#1f2937;--base:#2b3441}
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
 #pFr{grid-row:span 2} #pIso{grid-column:3;grid-row:span 2}
 canvas{display:block;width:100%;height:100%}
 .shot{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none;cursor:context-menu}
 .btn{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer}
 .btn:hover{background:#f2f6f8}
 .segb.on{background:#0b7f8b;border-color:#0b7f8b;color:#fff}
 .sep{width:1px;height:20px;background:var(--ln);margin:0 2px}
</style></head><body>
<header>
  <h1>space/arm · <span id="nm">单臂 (XMS5-R800) 当前姿势</span></h1>
  <span class="tag">关节 q = <span class="val" id="vQ"></span> rad · TCP <span class="val" id="vT"></span> mm</span>
  <button class="btn" id="bRe">🔄 重新取姿态</button>
  <button class="btn" id="bCopy" title="右键任意视图 → 复制图片；点这里复制四联整图">📋 复制整图</button>
  <span class="sep"></span>
  <span class="tag">腕部相机：</span>
  <button class="btn segb on" id="bCamR">右腕 (+52mm)</button>
  <button class="btn segb" id="bCamL">左腕 (−52mm)</button>
  <button class="btn segb" id="bCamOff">关相机</button>
  <span class="tag" id="vCam"></span>
</header>
<div class="wrap">
  <div class="p" id="pFr"><h2>主视图 (FRONT) · X–Z · 沿 −Y 看</h2><canvas id="cFr"></canvas><img id="iFr" class="shot" alt="主视图"></div>
  <div class="p"><h2>俯视图 (TOP) · X–Y · Z 向下看</h2><canvas id="cTop"></canvas><img id="iTop" class="shot" alt="俯视图"></div>
  <div class="p"><h2>左视图 (SIDE) · Y–Z · 沿 +X 看</h2><canvas id="cSd"></canvas><img id="iSd" class="shot" alt="左视图"></div>
  <div class="p" id="pIso"><h2>轴测图 (ISO 30°)</h2><canvas id="cIso"></canvas><img id="iIso" class="shot" alt="轴测图"></div>
</div>
<script>
const CSS=getComputedStyle(document.documentElement), C=k=>CSS.getPropertyValue(k).trim();
let URDF=null, POSE=null, CHAIN=null, Q=null, CAM_SIDE='R';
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

/* ---------- 正运动学 (与 tools/web/tcp-ar.html 的 urdfFK 同源) ---------- */
function _m3mul(a,b){const o=[[0,0,0],[0,0,0],[0,0,0]];for(let i=0;i<3;i++)for(let j=0;j<3;j++){let s=0;for(let k=0;k<3;k++)s+=a[i][k]*b[k][j];o[i][j]=s;}return o;}
function _mv(a,v){return [a[0][0]*v[0]+a[0][1]*v[1]+a[0][2]*v[2],a[1][0]*v[0]+a[1][1]*v[1]+a[1][2]*v[2],a[2][0]*v[0]+a[2][1]*v[1]+a[2][2]*v[2]];}
function _rpy2R(r,p,y){
  const cr=Math.cos(r),sr=Math.sin(r),cp=Math.cos(p),sp=Math.sin(p),cy=Math.cos(y),sy=Math.sin(y);
  return [[cy*cp, cy*sp*sr-sy*cr, cy*sp*cr+sy*sr],
          [sy*cp, sy*sp*sr+cy*cr, sy*sp*cr-cy*sr],
          [-sp,   cp*sr,          cp*cr]];
}
function _axisRot(ax,q){
  const n=Math.hypot(ax[0],ax[1],ax[2])||1, x=ax[0]/n,y=ax[1]/n,z=ax[2]/n, c=Math.cos(q),s=Math.sin(q),C=1-c;
  return [[x*x*C+c, x*y*C-z*s, x*z*C+y*s],
          [y*x*C+z*s, y*y*C+c, y*z*C-x*s],
          [z*x*C-y*s, z*y*C+x*s, z*z*C+c]];
}
function urdfFK(joints){
  const I=[[1,0,0],[0,1,0],[0,0,1]], M={}; M['world']={R:I,t:[0,0,0]};
  let qi=0;
  for(const j of (URDF.joints||[])){
    const par=M[j.parent]||{R:I,t:[0,0,0]};
    let R=_rpy2R(j.rpy[0],j.rpy[1],j.rpy[2]); const tl=j.xyz.slice();
    if(j.type==='revolute'||j.type==='continuous'){
      const q=(joints&&joints[qi]!=null)?joints[qi]:0; qi++;
      R=_m3mul(R,_axisRot(j.axis,q));
    }
    const pr=_mv(par.R,tl);
    M[j.child]={R:_m3mul(par.R,R),t:[pr[0]+par.t[0],pr[1]+par.t[1],pr[2]+par.t[2]]};
  }
  return M;
}
/* 顶点收集: [{p:[x,y,z], link}] 全部变换到 base 系 (米) */
function buildChain(joints){
  const M=urdfFK(joints), out=[], jointsPos=[];
  for(const j of URDF.joints){
    const m=M[j.child]; if(!m) continue;
    if(j.type==='revolute'||j.type==='continuous') jointsPos.push(m.t.slice());
  }
  (URDF.links||[]).forEach(L=>{
    const m=M[L.name]; if(!m||!L.pts) return;
    L.pts.forEach(p=>{ out.push({p:_mv(m.R,p).map((v,i)=>v+m.t[i]), link:L.name}); });
  });
  const fl=(M['tool0']&&M['tool0'].t)||null;
  return {pts:out, joints:jointsPos, M:M, flange:fl};
}
/* ---------- 2D 凸包 (单调链) ---------- */
function hull2(ps){
  if(ps.length<3) return ps.slice();
  const a=ps.slice().sort((u,v)=>u[0]-v[0]||u[1]-v[1]);
  const cr=(o,p,q)=>(p[0]-o[0])*(q[1]-o[1])-(p[1]-o[1])*(q[0]-o[0]);
  const lo=[],up=[];
  for(const p of a){ while(lo.length>=2&&cr(lo[lo.length-2],lo[lo.length-1],p)<=0) lo.pop(); lo.push(p); }
  for(let i=a.length-1;i>=0;i--){ const p=a[i]; while(up.length>=2&&cr(up[up.length-2],up[up.length-1],p)<=0) up.pop(); up.push(p); }
  up.pop(); lo.pop();
  return lo.concat(up);
}
/* ---------- 投影配置 ---------- */
function proj(view,p){                       // p 单位米 (base 系)
  if(view==='front') return [p[0], p[2]];    // X 右, Z 上
  if(view==='side')  return [p[1], p[2]];    // Y 右, Z 上
  return [p[0], p[1]];                       // top: X 右, Y 上
}
/* ---------- 腕部相机 (eye-in-hand 仿真，与场景页 wristPose 同口径) ---------- */
const V3={
  sub:(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]],
  add:(a,b)=>[a[0]+b[0],a[1]+b[1],a[2]+b[2]],
  mul:(a,s)=>[a[0]*s,a[1]*s,a[2]*s],
  cross:(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]],
  norm:a=>{const l=Math.hypot(a[0],a[1],a[2])||1; return [a[0]/l,a[1]/l,a[2]/l];}
};
function armTcp(){
  let t=[POSE.tcp[0],POSE.tcp[1],POSE.tcp[2]];
  const p6=CHAIN&&CHAIN.flange;
  if(p6&&CHAIN.M&&CHAIN.M['tool1']){
    const t1=CHAIN.M['tool1'].t;
    const d=Math.hypot(t[0]-p6[0],t[1]-p6[1],t[2]-p6[2]);
    if(!(d>0.05&&d<0.35)) t=t1.slice();
  }
  return t;
}
function camRig(){
  if(!CHAIN||CAM_SIDE==='off') return null;
  const p6=CHAIN.flange || (CHAIN.M&&CHAIN.M['tool0']&&CHAIN.M['tool0'].t);
  if(!p6) return null;
  const tcp=armTcp();
  const ax=V3.norm(V3.sub(tcp,p6));
  let lat=V3.cross(ax,[0,1,0]);
  if(Math.hypot(lat[0],lat[1],lat[2])<1e-4) lat=V3.cross(ax,[1,0,0]);
  lat=V3.norm(lat);
  const sgn=CAM_SIDE==='R'?52:-52;
  const pos=[p6[0]-0.028*ax[0]+lat[0]*sgn/1000, p6[1]-0.028*ax[1]+lat[1]*sgn/1000, p6[2]-0.028*ax[2]+lat[2]*sgn/1000];
  const tgt=[tcp[0]+0.170*ax[0], tcp[1]+0.170*ax[1], tcp[2]+0.170*ax[2]];
  return {p6,tcp,ax,lat,pos,tgt,look:V3.norm(V3.sub(tgt,pos))};
}
function camGeo(rig){
  if(!rig) return null;
  const l=rig.look;
  let r=V3.cross(l,[0,0,1]); if(Math.hypot(r[0],r[1],r[2])<1e-4) r=V3.cross(l,[0,1,0]); r=V3.norm(r);
  const u=V3.norm(V3.cross(r,l));
  // 与 /space/topcam 同型相机: 90(Y宽)×25(Z高)×25(X深)，FOV 87°×58°
  const hw=0.045,hh=0.0125,hd=0.0125, body=[];
  for(const a of [-1,1]) for(const b of [-1,1]) for(const c of [-1,1]){
    body.push([rig.pos[0]+r[0]*hw*a+u[0]*hh*b+l[0]*hd*c,
               rig.pos[1]+r[1]*hw*a+u[1]*hh*b+l[1]*hd*c,
               rig.pos[2]+r[2]*hw*a+u[2]*hh*b+l[2]*hd*c]);
  }
  const D=0.20, radR=D*Math.tan(43.5*Math.PI/180), radU=D*Math.tan(29*Math.PI/180);
  const cone=[[-1,-1],[1,-1],[1,1],[-1,1]].map(([a,b])=>[
    rig.pos[0]+l[0]*D+r[0]*radR*a+u[0]*radU*b,
    rig.pos[1]+l[1]*D+r[1]*radR*a+u[1]*radU*b,
    rig.pos[2]+l[2]*D+r[2]*radR*a+u[2]*radU*b]);
  return {body,cone,r,u,l};
}
function drawRig(g,P2,rig,CG,big){
  if(!rig||!CG) return;
  const cp=P2(rig.pos), poly=CG.cone.map(P2);
  g.save();
  g.beginPath(); poly.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.closePath();
  g.fillStyle='rgba(245,158,11,.08)'; g.fill();
  g.strokeStyle='rgba(180,83,9,.55)'; g.lineWidth=1; g.setLineDash([4,3]);
  poly.forEach(p=>{g.beginPath(); g.moveTo(cp[0],cp[1]); g.lineTo(p[0],p[1]); g.stroke();});
  g.beginPath(); poly.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.closePath(); g.stroke();
  g.setLineDash([]);
  const tp=P2(rig.tgt);
  g.beginPath(); g.moveTo(cp[0],cp[1]); g.lineTo(tp[0],tp[1]);
  g.strokeStyle='rgba(180,83,9,.75)'; g.setLineDash([5,3]); g.stroke(); g.setLineDash([]);
  const hl=hull2(CG.body.map(P2));
  g.beginPath(); hl.forEach((p,k)=>k?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.closePath();
  g.fillStyle='rgba(245,158,11,.95)'; g.fill(); g.strokeStyle='#92400e'; g.lineWidth=1.4; g.stroke();
  const lp=P2(V3.add(rig.pos,V3.mul(rig.look,0.014)));
  g.beginPath(); g.arc(lp[0],lp[1],3.2,0,7); g.fillStyle='#7c2d12'; g.fill();
  g.strokeStyle='#fff'; g.lineWidth=1; g.stroke();
  g.font='bold '+(big?11:10)+'px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='bottom';
  g.lineWidth=3.2; g.strokeStyle='rgba(255,255,255,.95)'; g.strokeText('腕部相机', cp[0]+8, cp[1]-8);
  g.fillStyle='#92400e'; g.fillText('腕部相机', cp[0]+8, cp[1]-8);
  g.restore();
}
/* 单幅视图绘制 */
function drawView(id, view, big){
  const {g,w,h}=setup(id);
  if(!CHAIN){ return; }
  const padL=big?86:66, padR=big?96:74, padT=big?46:42, padB=big?62:56;
  // 范围: base 原点 + 全部点 + 腕部相机/视锥
  const RIG=camRig(), CG=camGeo(RIG), TP=armTcp();
  let mn=[1e9,1e9], mx=[-1e9,-1e9];
  let all=CHAIN.pts.map(o=>proj(view,o.p)).concat([[0,0]]);
  if(RIG){ all.push(proj(view,RIG.pos)); all.push(proj(view,RIG.tgt));
    CG.body.forEach(p=>all.push(proj(view,p))); CG.cone.forEach(p=>all.push(proj(view,p))); }
  all.forEach(q=>{ mn[0]=Math.min(mn[0],q[0]); mn[1]=Math.min(mn[1],q[1]);
                   mx[0]=Math.max(mx[0],q[0]); mx[1]=Math.max(mx[1],q[1]); });
  if(view==='top'){                            // 俯视把底盘 600×800 也纳入
    mn[0]=Math.min(mn[0],-0.30); mx[0]=Math.max(mx[0],0.30);
    mn[1]=Math.min(mn[1],-0.40); mx[1]=Math.max(mx[1],0.40);
  }
  const sp=0.05;
  mn[0]-=sp; mn[1]-=sp; mx[0]+=sp; mx[1]+=sp;
  const s=Math.min((w-padL-padR)/(mx[0]-mn[0]),(h-padT-padB)/(mx[1]-mn[1]));
  const ox=padL+(w-padL-padR-(mx[0]-mn[0])*s)/2-mn[0]*s;
  const oy=padT+(h-padT-padB-(mx[1]-mn[1])*s)/2+(mx[1])*s;
  const P2=p=>{const q=proj(view,p); return [ox+q[0]*s, oy-q[1]*s];};

  // 网格(0.1 m)
  g.strokeStyle='rgba(148,163,184,.18)'; g.lineWidth=0.6;
  for(let x=Math.ceil(mn[0]/0.2)*0.2; x<=mx[0]; x+=0.2){
    g.beginPath(); g.moveTo(P2([x, mn[1],0])[0], P2([x, mn[1],0])[1]); g.lineTo(P2([x, mx[1],0])[0], P2([x,mx[1],0])[1]); g.stroke();
  }
  for(let y=Math.ceil(mn[1]/0.2)*0.2; y<=mx[1]; y+=0.2){
    g.beginPath(); g.moveTo(P2([mn[0], y,0])[0], P2([mn[0],y,0])[1]); g.lineTo(P2([mx[0],y,0])[0], P2([mx[0],y,0])[1]); g.stroke();
  }
  // 底盘 (600×800, 顶面 z=0)
  if(view==='top'){
    const a=P2([-0.30,-0.40,0]), b=P2([0.30,0.40,0]);
    g.fillStyle='rgba(43,52,65,.10)'; g.fillRect(Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(b[0]-a[0]),Math.abs(b[1]-a[1]));
    g.strokeStyle='rgba(43,52,65,.55)'; g.setLineDash([6,4]); g.lineWidth=1.2;
    g.strokeRect(Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(b[0]-a[0]),Math.abs(b[1]-a[1])); g.setLineDash([]);
    g.fillStyle='rgba(90,102,114,.85)'; g.font='10px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='bottom';
    g.fillText('底盘 600×800 (顶板 z=0)', (a[0]+b[0])/2, Math.min(a[1],b[1])-4);
  }else{
    const a=P2([-0.30,0,0]), b=P2([0.30,0,0]);
    g.strokeStyle='rgba(43,52,65,.65)'; g.lineWidth=3;
    g.beginPath(); g.moveTo(a[0],a[1]); g.lineTo(b[0],b[1]); g.stroke();
  }
  // 每条 link 的投影凸包
  const byLink={};
  CHAIN.pts.forEach(o=>{ (byLink[o.link]=byLink[o.link]||[]).push(P2(o.p)); });
  const order=(URDF.links||[]).map(L=>L.name);
  order.forEach((nm,i)=>{
    const pts=byLink[nm]; if(!pts||pts.length<3) return;
    const hl=hull2(pts);
    g.beginPath(); hl.forEach((p,k)=>k?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.closePath();
    const t=i/Math.max(1,order.length-1);
    const cc=Math.round(150+40*t), cd=Math.round(168+30*t);
    g.fillStyle='rgb('+cc+','+cd+','+(cd+6)+')';
    g.fill();
    g.strokeStyle=C('--metE'); g.lineWidth=1.1; g.stroke();
  });
  // 关节中心 + 编号
  CHAIN.joints.forEach((jp,i)=>{
    const p=P2(jp);
    g.beginPath(); g.arc(p[0],p[1],big?4:3.2,0,7);
    g.fillStyle='#fff'; g.fill(); g.strokeStyle=C('--metE'); g.lineWidth=1.4; g.stroke();
    g.fillStyle='rgba(60,72,86,.95)'; g.font='bold 10px ui-monospace,monospace';
    g.textAlign='left'; g.textBaseline='bottom';
    g.fillText('J'+(i+1), p[0]+5, p[1]-4);
  });
  // 法兰 → TCP (工具段, URDF 点云不含 tool 几何)
  if(CHAIN.flange){
    const fl=P2(CHAIN.flange);
    g.strokeStyle='rgba(190,18,60,.75)'; g.lineWidth=1.3; g.setLineDash([5,3]);
    g.beginPath(); g.moveTo(fl[0],fl[1]);
    const t0=P2(TP); g.lineTo(t0[0],t0[1]); g.stroke();
    g.setLineDash([]);
    g.save(); g.translate(fl[0],fl[1]); g.rotate(-Math.PI/2);
    g.fillStyle='rgba(90,102,114,.9)'; g.font='9px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='bottom'; g.fillText('法兰',0,-2); g.restore();
  }
  // 腕部相机（eye-in-hand 仿真）: 画在法兰下方/侧面，带 FOV 视锥与光轴
  drawRig(g,P2,RIG,CG,big);
  // TCP
  const tcp=P2(TP);   // 有效末端（URDF 零位/遥测一致）
  g.beginPath(); g.arc(tcp[0],tcp[1],5,0,7); g.fillStyle='#e11d48'; g.fill();
  g.strokeStyle='#7f1d1d'; g.lineWidth=1.2; g.stroke();
  g.fillStyle='#be123c'; g.font='bold 10px ui-monospace,monospace';
  g.textAlign='left'; g.textBaseline='bottom';
  g.fillText('TCP', tcp[0]+7, tcp[1]-7);
  // 坐标三轴
  const O=P2([0,0,0]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=1.8;
  g.beginPath(); g.arc(O[0],O[1],3,0,7); g.fill();
  const L=0.09*s;
  const axs = view==='front' ? [['X',[1,0,0]],['Z',[0,0,1]]]
           : view==='side'   ? [['Y',[0,1,0]],['Z',[0,0,1]]]
                             : [['X',[1,0,0]],['Y',[0,1,0]]];
  axs.forEach(([nm,dir])=>{
    const e=P2([dir[0]*0.09, dir[1]*0.09, dir[2]*0.09]);
    arrow(g,O[0],O[1],e[0],e[1],5);
    g.fillStyle=C('--ax'); g.font='bold 11px ui-monospace,monospace';
    g.textAlign='center'; g.textBaseline='middle';
    g.fillText(nm, e[0]+(e[0]>O[0]?9:(e[0]<O[0]?-9:0)), e[1]+(e[1]<O[1]?-8:10));
  });
  g.fillStyle=C('--dim'); g.font='bold 10px ui-monospace,monospace';
  g.textAlign='right'; g.textBaseline='bottom'; g.fillText('O', O[0]-5, O[1]+13);
  // 尺寸
  const tcpM=[TP[0], TP[1], TP[2]];      // 米
  if(view==='front'){ dimH(g, P2([0,0,0])[0], tcp[0], P2([0,0,0])[1]+46, 'X '+(tcpM[0]*1000).toFixed(0)+' mm'); }
  if(view==='top'){   dimV(g, P2([0,0,0])[1], tcp[1], w-26, 'Y '+(tcpM[1]*1000).toFixed(0)+' mm', 1); }
  if(view==='side'){  dimH(g, P2([0,0,0])[0], tcp[0], P2([0,0,0])[1]+46, 'Y '+(tcpM[1]*1000).toFixed(0)+' mm'); }
  // 注记
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='alphabetic';
  const lbl = view==='front' ? '主视 · 沿 −Y 看 (X 右 / Z 上) · 6 轴姿态取 8797 真机遥测'
            : view==='side'  ? '侧视 · 沿 +X 看 (Y 右 / Z 上)'
                             : '俯视 · Z 向下 (X 右 / Y 上) · 底盘 600×800';
  g.fillText(lbl, 12, h-8);
}
/* 轴测 */
function drawIso(){
  const {g,w,h}=setup('cIso');
  if(!CHAIN) return;
  const RIG=camRig(), CG=camGeo(RIG), TP=armTcp();
  const c=Math.cos(Math.PI/6), sn=Math.sin(Math.PI/6);
  const P=(p)=>[(p[0]-p[1])*c,(p[0]+p[1])*sn-p[2]];
  let all=CHAIN.pts.map(o=>P(o.p)).concat([P([0,0,0])]);
  if(RIG){ all.push(P(RIG.pos)); all.push(P(RIG.tgt)); CG.body.forEach(p=>all.push(P(p))); CG.cone.forEach(p=>all.push(P(p))); }
  const xs=all.map(q=>q[0]), ys=all.map(q=>q[1]);
  const s=Math.min((w-90)/(Math.max(...xs)-Math.min(...xs)),(h-80)/(Math.max(...ys)-Math.min(...ys)));
  const ox=(w-(Math.max(...xs)-Math.min(...xs))*s)/2-Math.min(...xs)*s;
  const oy=(h-(Math.max(...ys)-Math.min(...ys))*s)/2-Math.min(...ys)*s;
  const M=p=>{const q=P(p);return [ox+q[0]*s,oy+q[1]*s];};
  // 底盘
  const q4=[[-0.30,-0.40,0],[0.30,-0.40,0],[0.30,0.40,0],[-0.30,0.40,0]].map(M);
  g.beginPath(); q4.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.closePath();
  g.fillStyle='rgba(43,52,65,.16)'; g.fill(); g.strokeStyle='rgba(43,52,65,.6)'; g.lineWidth=1.4; g.stroke();
  // 按 link 画 (由粗到细, 用投影点云凸包不行 → 用点云圆圈近似)
  const byLink={};
  CHAIN.pts.forEach(o=>{ (byLink[o.link]=byLink[o.link]||[]).push(M(o.p)); });
  const order=(URDF.links||[]).map(L=>L.name);
  order.forEach((nm,i)=>{
    const pts=byLink[nm]; if(!pts||pts.length<3) return;
    const hl=hull2(pts);
    g.beginPath(); hl.forEach((p,k)=>k?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1])); g.closePath();
    const t=i/Math.max(1,order.length-1);
    g.fillStyle='rgb('+Math.round(158+34*t)+','+Math.round(172+28*t)+','+Math.round(186+26*t)+')';
    g.fill(); g.strokeStyle=C('--metE'); g.lineWidth=1.1; g.stroke();
  });
  CHAIN.joints.forEach((jp,i)=>{
    const p=M(jp);
    g.beginPath(); g.arc(p[0],p[1],3,0,7); g.fillStyle='#fff'; g.fill();
    g.strokeStyle=C('--metE'); g.lineWidth=1.2; g.stroke();
    g.fillStyle='rgba(60,72,86,.9)'; g.font='bold 9px ui-monospace,monospace';
    g.textAlign='left'; g.textBaseline='bottom'; g.fillText('J'+(i+1), p[0]+4, p[1]-3);
  });
  if(CHAIN.flange){
    const fl=M(CHAIN.flange), t1=M(TP);
    g.strokeStyle='rgba(190,18,60,.75)'; g.lineWidth=1.3; g.setLineDash([5,3]);
    g.beginPath(); g.moveTo(fl[0],fl[1]); g.lineTo(t1[0],t1[1]); g.stroke(); g.setLineDash([]);
  }
  drawRig(g,M,RIG,CG,false);
  const tcp=M(TP);      // 米
  g.beginPath(); g.arc(tcp[0],tcp[1],5,0,7); g.fillStyle='#e11d48'; g.fill();
  g.fillStyle='#be123c'; g.font='bold 10px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('TCP', tcp[0]+7, tcp[1]+2);
  // 坐标
  const O=M([0,0,0]);
  g.strokeStyle=C('--ax'); g.fillStyle=C('--ax'); g.lineWidth=1.8;
  [['X',[1,0,0]],['Y',[0,1,0]],['Z',[0,0,1]]].forEach(([nm,d])=>{
    const e=M([d[0]*0.14,d[1]*0.14,d[2]*0.14]);
    arrow(g,O[0],O[1],e[0],e[1],5);
    g.font='bold 11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='middle';
    g.fillText(nm, e[0]+4, e[1]);
  });
  g.fillStyle=C('--dim'); g.font='11px ui-monospace,monospace'; g.textAlign='left'; g.textBaseline='top';
  g.fillText('单臂 · URDF 点云 · '+(RIG?('腕部相机 '+CAM_SIDE+'腕 · topcam同型90×25×25 · −28mm轴/±52mm侧向 · FOV87°×58° 仿真'):'相机已关')+
             ' · TCP ('+(TP[0]*1000).toFixed(0)+', '+(TP[1]*1000).toFixed(0)+', '+(TP[2]*1000).toFixed(0)+') mm', 12, h-20);
}
function publish(id){
  const cv=document.getElementById(id), im=document.getElementById('i'+id.slice(1));
  if(!cv||!im) return;
  try{ im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'; }catch(e){}
}
function drawAll(){
  drawView('cFr','front',true);
  drawView('cTop','top',false);
  drawView('cSd','side',false);
  drawIso();
  publish('cFr'); publish('cTop'); publish('cSd'); publish('cIso');
}
async function load(){
  const [u,p]=await Promise.all([
    fetch('/space/arm/urdf.json',{cache:'no-store'}).then(r=>r.json()),
    fetch('/space/arm/pose.json',{cache:'no-store'}).then(r=>r.json())
  ]);
  URDF=u; POSE=p;
  if(!URDF||!URDF.ok||!URDF.links){ document.getElementById('vQ').textContent='URDF 取不到'; return; }
  Q=(POSE&&POSE.joints&&POSE.joints.length>=6)?POSE.joints.slice(0,6):[0,0,0,0,0,0];
  CHAIN=buildChain(Q);
  const D=180/Math.PI, TP=armTcp();
  const stale=!(POSE&&POSE.joints&&POSE.joints.length>=6);
  document.getElementById('vQ').textContent=Q.map(v=>(v*D).toFixed(1)).join(', ')+(stale?' (8797遥测缺关节→URDF零位)':'');
  document.getElementById('vT').textContent='('+(TP[0]*1000).toFixed(0)+', '+
      (TP[1]*1000).toFixed(0)+', '+(TP[2]*1000).toFixed(0)+')';
  document.getElementById('vCam').textContent = CAM_SIDE==='off'?'腕部相机: 关':
      ('腕部相机: '+(CAM_SIDE==='R'?'右腕 +52mm':'左腕 −52mm')+' · 与 topcam 同型 90×25×25 · p6−28mm·轴 ±52mm侧向 · FOV87°×58° (仿真)');
  document.title='space/arm · 带腕部相机 '+CAM_SIDE+' · TCP('+(TP[0]*1000).toFixed(0)+','+(TP[1]*1000).toFixed(0)+','+(TP[2]*1000).toFixed(0)+')';
  drawAll();
}
/* 复制四联图 */
function composite(){
  const ids=['cFr','cTop','cSd','cIso'], pad=24;
  const ws=ids.map(i=>document.getElementById(i));
  const cw=Math.max(...ws.map(c=>c.width)), ch=Math.max(...ws.map(c=>c.height));
  const cv=document.createElement('canvas'); cv.width=cw*2+pad*3; cv.height=ch*2+pad*3+40;
  const g=cv.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,cv.width,cv.height);
  g.fillStyle='#151a21'; g.font='bold 22px system-ui';
  g.fillText('space/arm · 单臂 当前姿态 · q='+Q.map(v=>(v*180/Math.PI).toFixed(1)).join('/')+' deg', pad, 30);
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
  const d=w.document; d.title='space/arm 四联图';
  d.body.style.margin='0'; d.body.style.background='#fff';
  const im=d.createElement('img'); im.src=cv.toDataURL('image/png');
  im.style.maxWidth='100vw'; d.body.appendChild(im);
}
function setCamSide(v){
  CAM_SIDE=v;
  [['R','bCamR'],['L','bCamL'],['off','bCamOff']].forEach(([k,id])=>document.getElementById(id).classList.toggle('on',k===v));
  document.getElementById('vCam').textContent = v==='off'?'腕部相机: 关':
      ('腕部相机: '+(v==='R'?'右腕 +52mm':'左腕 −52mm')+' · 与 topcam 同型 90×25×25 · p6−28mm·轴 ±52mm侧向 · FOV87°×58° (仿真)');
  if(CHAIN) drawAll();
}
addEventListener('resize',()=>{ if(CHAIN) drawAll(); });
bRe.onclick=()=>load();
bCopy.onclick=showAll;
bCamR.onclick=()=>setCamSide('R');
bCamL.onclick=()=>setCamSide('L');
bCamOff.onclick=()=>setCamSide('off');
load();
setInterval(()=>{ if(!document.hidden) load(); }, 4000);
</script></body></html>"""

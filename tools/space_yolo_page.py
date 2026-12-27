# -*- coding: utf-8 -*-
"""/space/model/yolo — YOLO3D 场景检测服务（实际应用接口）只读跟随页。

不改 YOLO 服务本身：页面只读 /space/model/api/yolo/status 与 /space/tray/scene/yolo_last。
实际程序入口是 POST /space/tray/scene/yolo_vision（场景页 ① 视觉引导调用）。
"""

PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>YOLO3D 场景检测服务</title>
<style>
:root{--bg:#0f1113;--fg:#e8ecef;--dim:#8b959d;--line:#242a2f;--ok:#37c07a;--bad:#e2574c;--warn:#d7a13a;--blue:#4a9eff}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.55 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
.w{max-width:1180px;margin:0 auto;padding:16px 14px 36px}
a{color:#7fa8d0;text-decoration:none}
h1{font-size:18px;font-weight:600;margin:0 0 2px}
h2{font-size:13px;color:var(--dim);font-weight:600;margin:18px 0 8px;text-transform:uppercase;letter-spacing:.6px}
.sub{color:var(--dim);font-size:12.5px;margin-bottom:14px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:1px;background:var(--dim)}
.dot.on{background:var(--ok)}.dot.off{background:var(--bad)}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:8px}
@media(max-width:760px){.grid{grid-template-columns:repeat(2,1fr)}}
.card{border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:#12161a}
.k{color:var(--dim);font-size:11.5px}.v{font-size:21px;font-weight:600;letter-spacing:.3px;margin:2px 0}.vs{font-size:14px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
td,th{padding:6px 6px;border-bottom:1px solid var(--line);vertical-align:top;text-align:left}
td:first-child,th:first-child{color:var(--dim);white-space:nowrap}
th{color:var(--dim);font-weight:500;font-size:11.5px;background:#12161a}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;word-break:break-all}
.bar{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 4px}
button,.btn{background:#1a1f24;color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:8px 12px;font-size:13px;cursor:pointer;text-decoration:none;display:inline-block}
button:active{transform:translateY(1px)}button[disabled]{opacity:.45;cursor:default}
button.p{background:#1f3a2c;border-color:#2c5a42}
.box{border:1px solid var(--line);border-radius:10px;background:#0b0d0f;padding:10px 12px;margin-bottom:10px}
.box .path{color:#7fa8d0;font-family:ui-monospace,Menlo,monospace;font-size:12px}
.box .note{color:var(--dim);font-size:11.5px;margin-top:2px}
pre{margin:0;padding:10px;border:1px solid var(--line);border-radius:8px;background:#0b0d0f;font-family:ui-monospace,Menlo,monospace;font-size:11.5px;white-space:pre-wrap;word-break:break-all;max-height:240px;overflow:auto}
.scroll{max-height:360px;overflow:auto;border:1px solid var(--line);border-radius:10px}
.scroll table td,.scroll table th{border-bottom:1px solid #1a2025}
.bad{color:var(--bad)}.ok{color:var(--ok)}.warn{color:var(--warn)}.dim{color:var(--dim)}
.cp{background:none;border:none;color:var(--dim);cursor:pointer;font-size:11px;padding:0 4px}
.ev{border:1px solid var(--line);border-radius:10px;background:#0b0d0f;margin-bottom:10px;overflow:hidden}
.evh{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px;padding:8px 10px;background:#12161a;border-bottom:1px solid var(--line);font-size:12px}
.evh b{color:#dbeafe}.ev pre{margin:0;border:0;border-radius:0;max-height:280px}
.histbar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px;margin:0 0 8px;color:var(--dim);font-size:12px}
.flow{display:flex;flex-wrap:wrap;gap:6px;align-items:center;color:var(--dim);font-size:12px}
#v3dWrap{position:relative;height:420px;border:1px solid var(--line);border-radius:8px;overflow:hidden;background:#0b0d0f}
@media(max-width:760px){#v3dWrap{height:320px}}
#v3c{width:100%;height:100%;display:block;touch-action:none;cursor:grab}
#v3c:active{cursor:grabbing}
.v3bar button{padding:5px 10px;font-size:12px}
.step{border:1px solid var(--line);border-radius:7px;padding:6px 9px;background:#12161a;color:#dbe3ea}
.arrow{color:#5d6b75}
</style></head><body><div class="w">
<div style="font-size:12.5px;margin-bottom:8px"><a href="/space/model">‹ 模型总览</a> · <a href="/space/tray/scene_marvin_900_state">打开实际场景页 ↗</a></div>
<h1><span id="dot" class="dot"></span>YOLO3D 场景检测服务 <span class="dim" style="font-size:12px;font-weight:400">· 实际应用接口</span></h1>
<div class="sub">本页 <span class="mono">/space/model/yolo</span> · <span id="clock">—</span> · 轮询 <span id="lat">—</span> · 只读跟随，不修改 YOLO 服务</div>

<div class="grid">
  <div class="card"><div class="k">服务状态</div><div class="v vs" id="sState">—</div><div class="k" id="sWhy">—</div></div>
  <div class="card"><div class="k">调用 / 成功</div><div class="v" id="sCalls">—</div><div class="k" id="sCallsWhy">—</div></div>
  <div class="card"><div class="k">最近一次模型耗时</div><div class="v" id="sMs">—</div><div class="k">服务器端 / 模型端</div></div>
  <div class="card"><div class="k">最近检测框数</div><div class="v" id="sDets">—</div><div class="k" id="sCounts">—</div></div>
</div>

<h2>实际程序链路</h2>
<div class="box flow">
  <span class="step">ringF / ringB<br>800×450</span><span class="arrow">→</span>
  <span class="step">YOLO11n-Pose<br>单类 module + 4 角点</span><span class="arrow">→</span>
  <span class="step">NMS<br>conf 0.25 · IoU 0.45</span><span class="arrow">→</span>
  <span class="step">射线-平面反投影<br>ringB z=36 / ringF z=10</span><span class="arrow">→</span>
  <span class="step">红车/非目标区过滤<br>→ boxes_3d</span>
</div>

<h2>实际应用接口（场景页当前在用）</h2>
<div class="box">
  <div class="path">POST /space/tray/scene/yolo_vision</div>
  <div class="note">场景页 ① 视觉引导调用：提交 frames（ringF / ringB 图像 + 相机内外参），返回 frames[].boxes_3d；随后写入 yolo_last_boxes.json。</div>
</div>
<div class="box">
  <div class="path">GET /space/tray/scene/yolo_last</div>
  <div class="note">本页与场景页共用的最近一次真实检测结果（只存位置，不存图像）。</div>
</div>
<div class="box">
  <div class="path">GET /space/model/api/yolo/status</div>
  <div class="note">YOLO3D 服务状态：权重、设备、类别、阈值、累计调用、最近耗时与检测数。</div>
</div>

<div class="bar">
  <button class="p" id="bRefresh">刷新</button>
  <button id="bCopyJson">复制最新检测 JSON</button>
  <button id="bCopyIface">复制接口清单</button>
  <a class="btn" href="/space/tray/scene_marvin_900_state" target="_blank" rel="noopener">打开场景页</a>
</div>

<h2>服务详情</h2>
<table>
  <tr><td>服务名</td><td class="mono" id="rSvc">—</td></tr>
  <tr><td>权重文件</td><td class="mono" id="rCkpt">—</td></tr>
  <tr><td>权重时间 / 大小</td><td class="mono" id="rCkptMeta">—</td></tr>
  <tr><td>任务 / 类别 / 设备</td><td class="mono" id="rModel">—</td></tr>
  <tr><td>输入 / 阈值</td><td class="mono" id="rPre">—</td></tr>
  <tr><td>几何平面</td><td class="mono" id="rGeo">—</td></tr>
  <tr><td>引擎 / 部署</td><td class="mono" id="rEngine">—</td></tr>
  <tr><td>最近调用</td><td class="mono" id="rLast">—</td></tr>
  <tr><td>最近错误</td><td class="mono" id="rErr">—</td></tr>
</table>

<h2>3D 检测结果（boxes_3d 实时绘制）</h2>
<div class="box" style="padding:8px">
  <div class="bar v3bar" style="margin:0 0 8px">
    <button id="bV3All" class="p">全部</button>
    <button id="bV3F">ringF</button>
    <button id="bV3B">ringB</button>
    <button id="bV3Reset">重置视角</button>
    <span id="v3dInfo" class="dim" style="font-size:12px;align-self:center">等待检测结果…</span>
  </div>
  <div id="v3dWrap">
    <canvas id="v3c"></canvas>
    <div id="v3dEmpty" class="dim" style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none;font-size:13px">暂无检测框</div>
  </div>
  <div class="dim" style="font-size:11.5px;margin-top:6px">橙 = ringF 前黄桌 tray (z=10) · 青 = ringB 后灰桌方盘 (z=36) · 每框按真实尺寸 149.7×22.58×10 mm 绘制 · 拖拽旋转 / 滚轮缩放</div>
</div>

<h2>最近一次检测结果</h2>
<div class="box" id="lastSummary"><span class="dim">等待检测结果…</span></div>
<div class="scroll">
  <table id="boxTable">
    <thead><tr><th>相机</th><th>类别</th><th>置信度</th><th>3D 中心 (mm)</th><th>yaw°</th><th>顶面 z (mm)</th><th>2D 框</th></tr></thead>
    <tbody><tr><td colspan="7" class="dim">—</td></tr></tbody>
  </table>
</div>

<h2>每次检测结果 JSON</h2>
<div class="histbar">
  <span id="histMeta">等待检测结果…</span>
  <button class="cp" id="bClearHist" style="border:1px solid var(--line);border-radius:6px;padding:3px 8px">清空本页历史</button>
</div>
<div id="histList"></div>

<h2>直接调用示例（只读）</h2>
<pre id="hint">curl -s http://127.0.0.1:8888/space/model/api/yolo/status | python3 -m json.tool
curl -s http://127.0.0.1:8888/space/tray/scene/yolo_last | python3 -m json.tool</pre>

</div><script>
const $=id=>document.getElementById(id);
const esc=v=>String(v==null?'':v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let LAST_YOLO=null, LAST_STATUS=null;
const HIST_KEY='zmax_yolo_hist_v1', HIST_MAX=20;
let HIST=[], LAST_TS=null;
try{ const _h=JSON.parse(localStorage.getItem(HIST_KEY)||'[]'); if(Array.isArray(_h)){ HIST=_h.filter(x=>x&&x.j&&x.ts!=null).slice(0,HIST_MAX); LAST_TS=HIST.length?HIST[0].ts:null; } }catch(e){ HIST=[]; }
function renderHist(){
  const meta=$('histMeta');
  if(!HIST.length){ meta.textContent='等待检测结果…'; $('histList').innerHTML=''; return; }
  meta.textContent='已记录 '+HIST.length+' 次检测（自动保留最近 '+HIST_MAX+' 次；每次新结果按 ts 追加，完整 JSON 如下）';
  $('histList').innerHTML=HIST.map(function(ev,i){
    const j=ev.j||{}, bs=j.boxes||[], fr=(j.frames||[]).map(x=>(x.side||'?')+' '+x.n).join(' / ');
    const title=(i===0?'最新 · ':'')+(j.ts_iso||j.ts||'—');
    const sm='共 '+(j.n!=null?j.n:bs.length)+' 框 · '+(fr||'—')+' · 模型 '+Math.round(Number(j.ms||0))+' ms / 服务端 '+Math.round(Number(j.server_ms||0))+' ms';
    return '<div class="ev"><div class="evh"><span><b>'+esc(title)+'</b> · '+esc(sm)+'</span><button class="cp" data-copy-ts="'+esc(ev.ts)+'" style="border:1px solid var(--line);border-radius:6px;padding:3px 8px">复制 JSON</button></div><pre>'+esc(JSON.stringify(j,null,2))+'</pre></div>';
  }).join('');
}
function saveHist(){ try{ localStorage.setItem(HIST_KEY,JSON.stringify(HIST)); }catch(e){} }
$('histList').addEventListener('click',function(ev){
  const b=ev.target.closest('button[data-copy-ts]'); if(!b) return;
  const rec=HIST.find(x=>String(x.ts)===String(b.dataset.copyTs)); if(rec) copyText(JSON.stringify(rec.j,null,2),b);
});
$('bClearHist').onclick=function(){ HIST=[]; LAST_TS=null; saveHist(); renderHist(); };
if(HIST.length) renderHist();
function msText(v){ if(v==null||isNaN(v)) return '—'; v=Number(v); if(Math.abs(v)>=1000) return (v/1000).toFixed(2)+' s'; return Math.round(v)+' ms'; }
function fmtArr(a,n){ if(!Array.isArray(a)) return '—'; return a.slice(0,Math.max(3,n||3)).map(x=>Number(x).toFixed(n&&n>0?1:0)).join(', '); }
async function getJSON(u){ const r=await fetch(u,{cache:'no-store'}); if(!r.ok) throw new Error('HTTP '+r.status); return await r.json(); }
function paintStatus(s){
  LAST_STATUS=s;
  const loaded=!!s.loaded;
  $('dot').className='dot '+(loaded?'on':'off');
  $('sState').textContent=loaded?'已加载':(s.loading?'加载中':'未加载');
  $('sState').className='v vs '+(loaded?'ok':'bad');
  $('sWhy').textContent=(s.service||'yolo-scene3d')+' · '+(s.device||'—')+' · '+(s.params_m!=null?s.params_m+'M':'—');
  $('sCalls').textContent=(s.ok_calls!=null?s.ok_calls:'—')+' / '+(s.calls!=null?s.calls:'—');
  $('sCallsWhy').textContent='成功 / 总计'+(s.err_calls?' · 失败 '+s.err_calls:'');
  $('sMs').textContent=msText(s.last_ms);
  $('sDets').textContent=(s.last_dets!=null?s.last_dets:'—');
  $('sCounts').textContent=(s.last_counts||[]).map(x=>(x.side||'?')+' '+x.n).join(' · ')||'—';
  $('rSvc').textContent=(s.service||'—')+' · uptime '+Math.round(Number(s.uptime_s||0))+' s';
  $('rCkpt').textContent=s.ckpt||'—';
  $('rCkptMeta').textContent=(s.ckpt_mtime||'—')+' · '+(s.ckpt_bytes?(Number(s.ckpt_bytes)/1048576).toFixed(2)+' MB':'—');
  const d=s.dims||{}, cls=Object.entries(d.classes||{}).map(([k,v])=>k+'='+v).join(', ');
  $('rModel').textContent=(d.task||'pose')+' · '+(cls||'—')+' · '+(s.device||'—');
  $('rPre').textContent='imgsz '+ (d.imgsz||'—')+' · conf '+(d.conf!=null?d.conf:'—')+' · iou '+(d.iou!=null?d.iou:'—')+' · stride '+JSON.stringify(d.stride||[]);
  const g=d.geometry_planes_z_mm||{module_pan:36,module_tray:10};
  $('rGeo').textContent='ringB(方盘) z='+g.module_pan+' mm · ringF(tray) z='+g.module_tray+' mm';
  $('rEngine').textContent='inproc-yolo3d · 8888 进程内单例 · unix socket zmax_data/run/yolo_model.sock（无独立端口）';
  $('rLast').textContent=(s.last_ts||'—')+' · '+msText(s.last_ms)+' · '+(s.last_dets!=null?s.last_dets:'—')+' 框 · '+JSON.stringify(s.last_counts||[]);
  $('rErr').textContent=s.last_err||'无';
  $('rErr').className='mono '+(s.last_err?'bad':'ok');
}
function paintLast(j){
  LAST_YOLO=j;
  if(!j || !j.ok){ $('lastSummary').innerHTML='<span class="bad">读取失败</span>'; return; }
  if(j.ts!=null && String(j.ts)!==String(LAST_TS)){
    LAST_TS=j.ts;
    let snap=null;
    try{ snap=JSON.parse(JSON.stringify(j)); delete snap.age_s; }catch(e){ snap=j; }
    HIST.unshift({ts:j.ts, j:snap});
    HIST=HIST.slice(0,HIST_MAX);
    saveHist(); renderHist();
  }
  const bs=j.boxes||[], fr=(j.frames||[]).map(x=>(x.side||'?')+' '+x.n).join(' / ');
  window.__LAST_YOLO_BOXES=bs;
  if(window.__YOLO3D_DRAW) { try{ window.__YOLO3D_DRAW(bs); }catch(e){} }
  const age=j.age_s!=null?(Number(j.age_s).toFixed(1)+' s 前'):'—';
  $('lastSummary').innerHTML='<span class="mono">'+(esc(j.ts_iso||'—'))+'</span> · 共 <b>'+(j.n!=null?j.n:bs.length)+'</b> 框 · '+(esc(fr)||'—')
    +' · 模型 '+esc(Math.round(Number(j.ms||0)))+' ms / 服务端 '+esc(Math.round(Number(j.server_ms||0)))+' ms · 帧龄 '+esc(age)
    +' · <span class="dim">'+esc(j.weights||'—')+' · '+esc(j.engine||'—')+'</span>';
  const tb=$('boxTable').querySelector('tbody');
  if(!bs.length){ tb.innerHTML='<tr><td colspan="7" class="dim">当前没有检测框</td></tr>'; return; }
  tb.innerHTML=bs.map(b=>{
    const c=Array.isArray(b.center_mm)?b.center_mm.map(v=>Number(v).toFixed(1)).join(', '):'—';
    const bb=Array.isArray(b.bbox_2d)?b.bbox_2d.map(v=>Math.round(Number(v))).join(', '):'—';
    const nm=b.class_name||b.cls||('class '+(b.class_id!=null?b.class_id:'?'));
    const cf=b.conf!=null?Number(b.conf).toFixed(3):'—';
    return '<tr><td>'+esc(b.side||'—')+'</td><td>'+esc(nm)+'</td><td>'+esc(cf)+'</td><td class="mono">'+esc(c)+'</td><td>'+esc(b.yaw_deg!=null?Number(b.yaw_deg).toFixed(1):'—')+'</td><td>'+esc(b.top_z_mm!=null?Number(b.top_z_mm).toFixed(1):'—')+'</td><td class="mono">'+esc(bb)+'</td></tr>';
  }).join('');
}
async function refresh(){
  const t0=performance.now();
  try{ paintStatus(await getJSON('/space/model/api/yolo/status')); }catch(e){ $('sState').textContent='读取失败'; $('sState').className='v vs bad'; $('sWhy').textContent=String(e); }
  try{ paintLast(await getJSON('/space/tray/scene/yolo_last')); }catch(e){ $('lastSummary').innerHTML='<span class="bad">'+esc(String(e))+'</span>'; }
  $('clock').textContent=new Date().toLocaleTimeString();
  $('lat').textContent=Math.round(performance.now()-t0)+' ms';
}
async function copyText(t,btn){
  try{ await navigator.clipboard.writeText(t); const o=btn.textContent; btn.textContent='已复制'; setTimeout(()=>btn.textContent=o,1200); }
  catch(e){ alert('复制失败：'+e); }
}
$('bRefresh').onclick=refresh;
$('bCopyJson').onclick=function(){ copyText(JSON.stringify(LAST_YOLO||{},null,2),this); };
$('bCopyIface').onclick=function(){
  const lines=[
    'GET  http://127.0.0.1:8888/space/model/api/yolo/status',
    'GET  http://127.0.0.1:8888/space/tray/scene/yolo_last',
    'POST http://127.0.0.1:8888/space/tray/scene/yolo_vision',
    'body: {"frames":[{"side":"ringF","img":"data:image/jpeg;base64,...","cam":{"K":[...],"mat":[...]}},{"side":"ringB",...}]}'
  ].join('\n');
  copyText(lines,this);
};
refresh(); setInterval(refresh,1000);
</script>
<script type="module">
import * as THREE from '/space/tray/scene/three.module.js';
const wrap=document.getElementById('v3dWrap'), canvas=document.getElementById('v3c');
const empty=document.getElementById('v3dEmpty'), info=document.getElementById('v3dInfo');
const renderer=new THREE.WebGLRenderer({canvas,antialias:true,alpha:false});
renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));
renderer.setClearColor(0x0b0d0f,1);
const scene=new THREE.Scene();
const camera=new THREE.PerspectiveCamera(38,1,10,30000);
scene.add(new THREE.HemisphereLight(0xffffff,0x223344,1.1));
const dl=new THREE.DirectionalLight(0xffffff,1.35); dl.position.set(1200,-900,1600); scene.add(dl);
const dl2=new THREE.DirectionalLight(0x88aaff,.55); dl2.position.set(-1100,800,600); scene.add(dl2);
let root=new THREE.Group(); scene.add(root);
const target=new THREE.Vector3(-200,200,20);
let radius=1300, theta=-0.75, phi=0.95, userMoved=false, lastBoxes=[];
function render(){ camera.up.set(0,0,1); const st=Math.sin(phi), ct=Math.cos(phi);
  camera.position.set(target.x+radius*st*Math.cos(theta), target.y+radius*st*Math.sin(theta), target.z+radius*ct);
  camera.lookAt(target); renderer.render(scene,camera); }
function resize(){ const w=wrap.clientWidth||800, h=wrap.clientHeight||420; renderer.setSize(w,h,false); camera.aspect=w/h; camera.updateProjectionMatrix(); render(); }
function disposeRoot(){ root.traverse(function(o){ if(o.geometry) o.geometry.dispose(); if(o.material){ if(Array.isArray(o.material)) o.material.forEach(m=>m.dispose()); else o.material.dispose(); } }); scene.remove(root); root=new THREE.Group(); scene.add(root); }
function boundsOf(bs){
  let minx=1e9,maxx=-1e9,miny=1e9,maxy=-1e9,minz=1e9,maxz=-1e9,n=0;
  (bs||[]).forEach(function(b){ const c=b.center_mm; if(!Array.isArray(c)||c.length<3) return; n++;
    const x=Number(c[0]), y=Number(c[1]), z=Number(c[2]); if(!isFinite(x)||!isFinite(y)||!isFinite(z)) return;
    minx=Math.min(minx,x-85); maxx=Math.max(maxx,x+85); miny=Math.min(miny,y-85); maxy=Math.max(maxy,y+85);
    minz=Math.min(minz,z-10); maxz=Math.max(maxz,z+10);
  });
  if(!n||minx>maxx) return null;
  return {minx:minx,maxx:maxx,miny:miny,maxy:maxy,minz:minz,maxz:maxz,n:n};
}
function fitTo(bs, keepAngles){
  const b=boundsOf(bs); if(!b) return false;
  target.set((b.minx+b.maxx)/2,(b.miny+b.maxy)/2,(b.minz+b.maxz)/2);
  const dx=b.maxx-b.minx, dy=b.maxy-b.miny, dz=b.maxz-b.minz;
  radius=Math.max(dx,dy,dz*2,300)*1.25+250;
  if(keepAngles!==true){ theta=-0.75; phi=0.95; }
  render(); return true;
}
function addSide(bs, side, colorHex, defTopZ){
  const pts=(bs||[]).filter(function(b){ return String(b.side||'')===side && Array.isArray(b.center_mm) && b.center_mm.length>=3; });
  if(!pts.length) return 0;
  let minx=1e9,maxx=-1e9,miny=1e9,maxy=-1e9,topz=defTopZ;
  pts.forEach(function(b){ const x=Number(b.center_mm[0]), y=Number(b.center_mm[1]); if(!isFinite(x)||!isFinite(y)) return;
    minx=Math.min(minx,x-95); maxx=Math.max(maxx,x+95); miny=Math.min(miny,y-95); maxy=Math.max(maxy,y+95);
    if(b.top_z_mm!=null && isFinite(Number(b.top_z_mm))) topz=Number(b.top_z_mm);
  });
  if(minx>maxx){ return 0; }
  const ww=maxx-minx, hh=maxy-miny;
  const pg=new THREE.PlaneGeometry(ww,hh);
  const pm=new THREE.MeshBasicMaterial({color:colorHex,transparent:true,opacity:0.06,side:THREE.DoubleSide,depthWrite:false});
  const plane=new THREE.Mesh(pg,pm); plane.position.set((minx+maxx)/2,(miny+maxy)/2,topz); root.add(plane);
  const border=new THREE.LineSegments(new THREE.EdgesGeometry(pg),new THREE.LineBasicMaterial({color:colorHex,transparent:true,opacity:0.35}));
  border.position.copy(plane.position); root.add(border);
  const L=149.7, W=22.58, T=10.0;
  pts.forEach(function(b){
    const c=b.center_mm; if(!Array.isArray(c)||c.length<3) return;
    const x=Number(c[0]), y=Number(c[1]), z=Number(c[2]); if(!isFinite(x)||!isFinite(y)||!isFinite(z)) return;
    const geo=new THREE.BoxGeometry(L,W,T);
    const mesh=new THREE.Mesh(geo,new THREE.MeshBasicMaterial({color:colorHex,transparent:true,opacity:0.16,side:THREE.DoubleSide,depthWrite:false}));
    mesh.position.set(x,y,z); mesh.rotation.z=Number(b.yaw_deg||0)*Math.PI/180; root.add(mesh);
    const edges=new THREE.LineSegments(new THREE.EdgesGeometry(geo),new THREE.LineBasicMaterial({color:colorHex}));
    edges.position.copy(mesh.position); edges.rotation.copy(mesh.rotation); root.add(edges);
  });
  return pts.length;
}
function draw3D(boxes){
  lastBoxes=Array.isArray(boxes)?boxes:[];
  disposeRoot();
  const nF=addSide(lastBoxes,'ringF',0xf59e0b,10.0);
  const nB=addSide(lastBoxes,'ringB',0x22d3ee,36.0);
  const n=nF+nB;
  empty.style.display=n?'none':'flex';
  info.textContent=n?('已显示 '+n+' 框 · ringF '+nF+' (z=10) / ringB '+nB+' (z=36)'):'暂无检测框';
  if(n){ if(!userMoved){ fitTo(lastBoxes,false); } else { render(); } } else { render(); }
  window.__YOLO3D_STATE={n:n, ringF:nF, ringB:nB, target:target.toArray(), radius:radius, theta:theta, phi:phi};
}
window.__YOLO3D_DRAW=draw3D;
function focusSide(side){
  const sub=side?lastBoxes.filter(function(b){ return String(b.side||'')===side; }):lastBoxes;
  userMoved=false; fitTo(sub,false);
}
document.getElementById('bV3All').onclick=function(){ focusSide(null); };
document.getElementById('bV3F').onclick=function(){ focusSide('ringF'); };
document.getElementById('bV3B').onclick=function(){ focusSide('ringB'); };
document.getElementById('bV3Reset').onclick=function(){ userMoved=false; fitTo(lastBoxes,false); };
let drag=null;
canvas.addEventListener('pointerdown',function(e){ drag={x:e.clientX,y:e.clientY}; try{ canvas.setPointerCapture(e.pointerId); }catch(_){} });
canvas.addEventListener('pointermove',function(e){ if(!drag) return; const dx=e.clientX-drag.x, dy=e.clientY-drag.y; drag.x=e.clientX; drag.y=e.clientY;
  theta-=dx*0.008; phi=Math.max(0.08,Math.min(Math.PI/2-0.05,phi-dy*0.008)); userMoved=true; render(); });
canvas.addEventListener('pointerup',function(){ drag=null; });
canvas.addEventListener('pointercancel',function(){ drag=null; });
canvas.addEventListener('wheel',function(e){ e.preventDefault(); const k=1+Math.sign(e.deltaY)*0.08; radius=Math.max(180,Math.min(9000,radius*k)); userMoved=true; render(); },{passive:false});
window.addEventListener('resize',resize);
resize();
if(Array.isArray(window.__LAST_YOLO_BOXES)) draw3D(window.__LAST_YOLO_BOXES);
</script>
</body></html>
"""


def page_bytes() -> bytes:
    return PAGE.encode("utf-8")

# -*- coding: utf-8 -*-
"""space_yolo_backbone_page.py — /space/tensor/YOLO/BACKBONE: 主干网中间层特征图 · 三视图(高度场)。

数据真源: tools/yolo_backbone_snapshot.py 真跑一次前向, 每层 hook 出 (B,C,H,W),
         取通道均值场/峰值场 → 降采样 ≤64×64 → zmax_data/ss_live/yolo_backbone.json
"""
from __future__ import annotations
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
JSON_PATH = os.path.join(REPO, "zmax_data", "ss_live", "yolo_backbone.json")

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>YOLO 主干网中间层 · 三视图</title>
<style>
  :root{--bg:#fff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);overflow:hidden;
    font:13px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased}
  #top{display:flex;align-items:baseline;gap:12px;padding:7px 14px 5px;border-bottom:1px solid var(--line)}
  #top b{font-size:15px}
  #meta{color:var(--dim);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #layers{display:flex;gap:5px;padding:5px 14px;border-bottom:1px solid var(--line);overflow-x:auto;font-size:12px}
  #layers button{white-space:nowrap;padding:2px 8px;border-radius:14px}
  #layers button.on{background:#ddf4ff;border-color:var(--acc);color:var(--acc)}
  #ctrl{display:flex;align-items:center;gap:14px;padding:5px 14px;border-bottom:1px solid var(--line);font-size:12px}
  #ctrl label{color:var(--dim)}
  #ctrl input[type=range]{width:90px;vertical-align:middle;accent-color:var(--acc)}
  button{background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px}
  button:hover{border-color:var(--acc);color:var(--acc)}
  button.on{border-color:var(--acc);color:var(--acc);background:#ddf4ff}
  #views{position:absolute;top:0;left:0;right:0;bottom:30px;overflow:hidden;background:#fff}
  #views canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none;background:#fff}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none}
  .hline{position:absolute;top:50%;left:0;right:0;height:1px;background:var(--line);pointer-events:none}
  .lbl{position:absolute;color:var(--dim);font-size:11px;letter-spacing:.04em;
       background:rgba(255,255,255,.9);padding:2px 6px;border-radius:4px;pointer-events:none}
  #bar{position:absolute;left:0;right:0;bottom:0;height:30px;display:flex;align-items:center;gap:14px;
       padding:0 14px;border-top:1px solid var(--line);color:var(--dim);font-size:12px;background:#fff;overflow:hidden}
  #bar b{color:var(--fg);font-weight:500}
  #hv{margin-left:auto;color:var(--acc);font-variant-numeric:tabular-nums;white-space:nowrap}
  #err{position:absolute;inset:0;display:none;align-items:center;justify-content:center;
       color:#b42318;font-size:13px;text-align:center;padding:30px;white-space:pre-wrap}
</style></head><body>
<div id="top"><b>YOLO 主干网 · 中间层特征图</b><span id="meta">加载中…</span></div>
<div id="layers"></div>
<div id="ctrl">
  <span><label>高度</label><input id="hs" type="range" min="10" max="200" value="60"></span>
  <span><label>阈值</label><input id="th" type="range" min="0" max="100" value="0"><b id="thv">0.00</b></span>
  <button id="mode" class="on">通道均值</button>
  <button id="rot" class="on">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
</div>
<div id="views">
  <div class="lbl" style="left:10px;top:6px">主视图 · 正视(高度剖面)</div>
  <div class="lbl" style="left:calc(50% + 10px);top:6px">左视图 · 侧视(高度剖面)</div>
  <div class="lbl" style="left:10px;top:calc(50% + 6px)">俯视图 · 俯视(热力图)</div>
  <div class="lbl" style="left:calc(50% + 10px);top:calc(50% + 6px)">轴视图 · 等轴测(拖动旋转)</div>
  <div class="vline"></div><div class="hline"></div>
  <div id="err"></div>
</div>
<div id="bar">
  <span id="ly">层 —</span>
  <span>输出 <b id="shp">—</b></span>
  <span>网格 <b id="gr">—</b></span>
  <span>通道 <b id="ch">—</b></span>
  <span>均值/std <b id="ms">—</b></span>
  <span>&gt;0 <b id="ac">—</b></span>
  <span>参数 <b id="pp">—</b></span>
  <span id="hv">悬停取数(轴视图)</span>
</div>
<script type="module">
import * as THREE from './three.module.js';

const showErr = m => { const e = document.getElementById('err'); e.style.display = 'flex'; e.textContent = m; };
let J;
try {
  const r = await fetch('./yolo_backbone.json', {cache: 'no-store'});
  if (!r.ok) throw new Error('HTTP ' + r.status);
  J = await r.json();
} catch (e) { showErr('读不到 yolo_backbone.json\n' + e.message +
  '\n\n先生成: gui-venv311/bin/python tools/yolo_backbone_snapshot.py'); throw e; }

const L = J.layers;
const renderer = new THREE.WebGLRenderer({antialias:true, powerPreference:'high-performance', preserveDrawingBuffer:true});
renderer.setPixelRatio(2); renderer.setClearColor(0xffffff, 1); renderer.setScissorTest(true);
document.getElementById('views').appendChild(renderer.domElement);
const scene = new THREE.Scene();
const unit = new THREE.BoxGeometry(1, 1, 1);
const mat = new THREE.MeshBasicMaterial({});
let mesh = null, cur = 0, HMAX = 60, cell = 1, GW = 1, GH = 1, usePeak = false, rotate = true;

function colormap(v) {                       // 蓝→青→绿→黄→红
  const c = new THREE.Color();
  if (v < 0.25) c.setRGB(0.10, 0.25 + 3.0 * v, 0.95);
  else if (v < 0.5) c.setRGB(0.10, 0.75, 0.95 - 3.4 * (v - 0.25));
  else if (v < 0.75) c.setRGB(0.10 + 3.4 * (v - 0.5), 0.95, 0.10);
  else c.setRGB(0.95, 0.95 - 3.4 * (v - 0.75), 0.10);
  return c;
}

function build() {
  if (mesh) { scene.remove(mesh); mesh.dispose(); }
  const d = L[cur], g = d.grid;
  GW = g[0]; GH = g[1];
  const arr = usePeak ? d.peak : d.map;
  cell = 100 / Math.max(GW, GH);
  const th = +document.getElementById('th').value / 100;
  mesh = new THREE.InstancedMesh(unit, mat, GW * GH);
  mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  mesh.frustumCulled = false;
  const dm = new THREE.Object3D(), col = new THREE.Color();
  let k = 0;
  for (let iy = 0; iy < GH; iy++) for (let ix = 0; ix < GW; ix++) {
    let v = arr[iy * GW + ix];
    if (v < th) v = 0;
    const h = Math.max(0.4, v * HMAX);
    dm.position.set((ix - (GW - 1) / 2) * cell, ((GH - 1) / 2 - iy) * cell, h / 2);
    dm.scale.set(cell * 0.88, cell * 0.88, h);
    dm.updateMatrix();
    mesh.setMatrixAt(k, dm.matrix);
    col.copy(colormap(v));
    mesh.setColorAt(k, col);
    k++;
  }
  mesh.instanceColor.needsUpdate = true;
  mesh.instanceMatrix.needsUpdate = true;
  scene.add(mesh);
  placeCams(dom.clientWidth, dom.clientHeight);
  const s = d.stat;
  document.getElementById('ly').textContent = `层 ${d.idx} · ${d.cls}`;
  document.getElementById('shp').textContent = `(${d.shape.join(', ')})`;
  document.getElementById('gr').textContent = `${GW}×${GH} (原生 ${d.native[0]}×${d.native[1]})`;
  document.getElementById('ch').textContent = d.channels;
  document.getElementById('ms').textContent = `${s.mean.toFixed(3)} / ${s.std.toFixed(3)}`;
  document.getElementById('ac').textContent = (s.active_ratio * 100).toFixed(1) + '%';
  document.getElementById('pp').textContent = d.params.toLocaleString();
}

const camF = new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);
const camS = new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);
const camT = new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);
const camI = new THREE.OrthographicCamera(-1,1,1,-1,0.1,6000);
let yaw = Math.PI/4, pitch = 0.62, dist = 700, zoomF=1, zoomS=1, zoomT=1, zoomI=1;

function fit(cam, aspect, halfW, halfH, zoom) {
  const hw = halfW / zoom, hh = halfH / zoom;
  const r = aspect;                       // 视口宽高比
  let w = hw, h = hh;
  if (w / h < r) w = h * r; else h = w / r;   // 保持内容可见, 不拉伸
  cam.left = -w; cam.right = w; cam.top = h; cam.bottom = -h;
  cam.updateProjectionMatrix();
}

function placeCams(w, h) {
  const aspect = (w/2)/(h/2);
  const planeW = GW * cell * 0.6, planeH = GH * cell * 0.6, hh = HMAX * 0.62;
  const maxW = Math.max(planeW, hh);
  camF.position.set(0, -dist, HMAX * 0.45); camF.up.set(0, 0, 1); camF.lookAt(0, 0, HMAX * 0.45);
  fit(camF, aspect, maxW, Math.max(planeH, HMAX * 0.5), zoomF);
  camS.position.set(-dist, 0, HMAX * 0.45); camS.up.set(0, 0, 1); camS.lookAt(0, 0, HMAX * 0.45);
  fit(camS, aspect, maxW, Math.max(planeH, HMAX * 0.5), zoomS);
  camT.position.set(0, 0, dist); camT.up.set(0, 1, 0); camT.lookAt(0, 0, 0);
  fit(camT, aspect, planeW, planeH, zoomT);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  camI.position.set(dist * cp * Math.cos(yaw), dist * cp * Math.sin(yaw), dist * sp);
  camI.up.set(0, 0, 1); camI.lookAt(0, 0, HMAX * 0.35);
  fit(camI, aspect, Math.max(planeW, planeH) * 1.1, Math.max(planeW, planeH, HMAX) * 1.15, zoomI);
}

const dom = renderer.domElement;
let drag = null;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2();
const local = ev => { const r = dom.getBoundingClientRect(); return {x: ev.clientX-r.left, y: ev.clientY-r.top, w: r.width, h: r.height}; };
const cellOf = q => (q.x < q.w/2 ? 0 : 1) + (q.y < q.h/2 ? 0 : 2);

dom.addEventListener('pointerdown', e => { drag = {x:e.clientX,y:e.clientY,yaw,pitch,cell:cellOf(local(e))}; dom.setPointerCapture(e.pointerId); });
dom.addEventListener('pointermove', e => {
  if (!drag) { hover(e); return; }
  if (drag.cell !== 3) return;
  yaw = drag.yaw - (e.clientX - drag.x) * 0.008;
  pitch = Math.max(-0.05, Math.min(1.45, drag.pitch + (e.clientY - drag.y) * 0.006));
  placeCams(dom.clientWidth, dom.clientHeight);
});
dom.addEventListener('pointerup', () => { drag = null; });
dom.addEventListener('pointerleave', () => { drag = null; });
dom.addEventListener('wheel', e => {
  e.preventDefault();
  const k = e.deltaY > 0 ? 0.9 : 1.1, c = cellOf(local(e)), set = v => Math.max(0.2, Math.min(12, v));
  if (c===0) zoomF = set(zoomF*k); else if (c===1) zoomS = set(zoomS*k);
  else if (c===2) zoomT = set(zoomT*k); else zoomI = set(zoomI*k);
  placeCams(dom.clientWidth, dom.clientHeight);
}, {passive:false});

function hover(e) {
  const el = document.getElementById('hv'), q = local(e);
  if (cellOf(q) !== 3) { el.textContent = '悬停取数(轴视图)'; return; }
  const hw = q.w/2, hh = q.h/2;
  pv.set(((q.x-hw)/hw)*2-1, -(((q.y-hh)/hh)*2-1));
  ray.setFromCamera(pv, camI);
  const hit = ray.intersectObject(mesh, false)[0];
  if (!hit) { el.textContent = '—'; return; }
  const idx = hit.instanceId, ix = idx % GW, iy = (idx - ix) / GW;
  const d = L[cur], arr = usePeak ? d.peak : d.map;
  el.textContent = `层${d.idx} 格(${ix},${iy}) ${usePeak ? '峰值' : '均值'}=${arr[idx].toFixed(3)}`;
}

/* 层按钮 */
const bar = document.getElementById('layers');
L.forEach((d, i) => {
  const b = document.createElement('button');
  b.textContent = `${d.idx} ${d.cls} ${d.native[0]}×${d.native[1]}`;
  b.className = i === 0 ? 'on' : '';
  b.onclick = () => { cur = i; [...bar.children].forEach(x => x.classList.remove('on')); b.classList.add('on'); build(); };
  bar.appendChild(b);
});

document.getElementById('hs').oninput = e => { HMAX = +e.target.value; build(); };
document.getElementById('th').oninput = e => { document.getElementById('thv').textContent = (e.target.value/100).toFixed(2); build(); };
document.getElementById('mode').onclick = e => { usePeak = !usePeak; e.target.textContent = usePeak ? '通道峰值' : '通道均值'; e.target.classList.toggle('on', !usePeak); build(); };
document.getElementById('rot').onclick = e => { rotate = !rotate; e.target.classList.toggle('on', rotate); };
document.getElementById('reset').onclick = () => { yaw = Math.PI/4; pitch = 0.62; zoomF=zoomS=zoomT=zoomI=1; placeCams(dom.clientWidth, dom.clientHeight); };
document.getElementById('shot').onclick = () => {
  const d = L[cur], a = document.createElement('a');
  a.download = `yolo_backbone_L${d.idx}_${d.cls}_${d.shape.join('x')}.png`;
  a.href = renderer.domElement.toDataURL('image/png'); a.click();
};

document.getElementById('meta').textContent =
  `${J.source.split('/').pop()} · ${J.weights} imgsz=${J.imgsz} · 主干 ${L.length} 层(模块 0~${L[L.length-1].idx}) · ${J._generated_at}`;

function resize() {
  const r = document.getElementById('views').getBoundingClientRect();
  const w = Math.max(2, Math.floor(r.width)), h = Math.max(2, Math.floor(r.height));
  renderer.setSize(w, h, false);
  placeCams(w, h);
}

let t0 = performance.now();
function loop() {
  const now = performance.now(), dt = (now-t0)/1000; t0 = now;
  if (rotate && !drag) { yaw += dt*0.30; placeCams(dom.clientWidth, dom.clientHeight); }
  const w = dom.clientWidth, h = dom.clientHeight;
  const qw = Math.floor(w/2), qh = Math.floor(h/2);
  renderer.setScissorTest(false); renderer.clear(); renderer.setScissorTest(true);
  const cells = [[0,qh,camF],[qw,qh,camS],[0,0,camT],[qw,0,camI]];
  for (const [x,y,cam] of cells) { renderer.setViewport(x,y,qw,qh); renderer.setScissor(x,y,qw,qh); renderer.render(scene, cam); }
  requestAnimationFrame(loop);
}

/* 视图区顶部给 layers/ctrl 让位 */
function layout() {
  const top = document.getElementById('ctrl').getBoundingClientRect().bottom;
  const v = document.getElementById('views');
  v.style.top = Math.round(top) + 'px';
}
new ResizeObserver(() => { layout(); resize(); }).observe(document.body);
window.__B = {renderer, scene, camF, camS, camT, camI, L, get cur(){return cur;}, build};
layout(); build(); resize(); loop();
</script>
</body></html>
"""


def page_bytes() -> bytes:
    return HTML.encode("utf-8")


def data_bytes() -> bytes:
    with open(JSON_PATH, "rb") as f:
        return f.read()


def three_js_bytes() -> bytes:
    with open(os.path.join(HERE, "three.module.js"), "rb") as f:
        return f.read()

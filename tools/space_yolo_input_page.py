# -*- coding: utf-8 -*-
"""space_yolo_input_page.py — /space/yolo/input: YOLO 模型真正输入张量的三视图。

与 /space/tensor/RGB 同一套视觉: 四格 = 工程三视图 + 轴视图, 白底, 悬停取数。
区别: 这里的体素颜色不是程序生成的, 而是 tools/yolo_input_snapshot.py 跑真实
LetterBox + RGB + /255 之后落盘的 zmax_data/ss_live/yolo_input.json。
"""
from __future__ import annotations
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
JSON_PATH = os.path.join(REPO, "zmax_data", "ss_live", "yolo_input.json")
PNG_PATH = os.path.join(REPO, "zmax_data", "ss_live", "yolo_input.png")

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>YOLO 输入张量 · 三视图 (space/tensor/YOLO)</title>
<style>
  :root{--bg:#fff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);overflow:hidden;
    font:13px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased}
  #top{display:flex;align-items:baseline;gap:12px;padding:8px 14px 6px;border-bottom:1px solid var(--line)}
  #top b{font-size:15px}
  #meta{color:var(--dim);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ctrl{display:flex;align-items:center;gap:14px;padding:6px 14px;border-bottom:1px solid var(--line);font-size:12px}
  #ctrl label{color:var(--dim)}
  #ctrl input[type=range]{width:100px;vertical-align:middle;accent-color:var(--acc)}
  button{background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px}
  button:hover{border-color:var(--acc);color:var(--acc)}
  button.on{border-color:var(--acc);color:var(--acc);background:#ddf4ff}
  #views{position:absolute;top:88px;left:0;right:0;bottom:30px;overflow:hidden;background:#fff}
  #views canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none;background:#fff}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none}
  .hline{position:absolute;top:50%;left:0;right:0;height:1px;background:var(--line);pointer-events:none}
  .lbl{position:absolute;color:var(--dim);font-size:11px;letter-spacing:.04em;
       background:rgba(255,255,255,.88);padding:2px 6px;border-radius:4px;pointer-events:none}
  #bar{position:absolute;left:0;right:0;bottom:0;height:30px;display:flex;align-items:center;gap:16px;
       padding:0 14px;border-top:1px solid var(--line);color:var(--dim);font-size:12px;background:#fff;overflow:hidden}
  #bar b{color:var(--fg);font-weight:500}
  #hv{margin-left:auto;color:var(--acc);font-variant-numeric:tabular-nums;white-space:nowrap}
  #err{position:absolute;inset:0;display:none;align-items:center;justify-content:center;
       color:#b42318;font-size:13px;text-align:center;padding:30px;white-space:pre-wrap}
</style></head><body>
<div id="top"><b>YOLO 输入 · LetterBox→RGB→/255</b><span id="meta">加载中…</span></div>
<div id="ctrl">
  <span><label>厚向</label><input id="zs" type="range" min="1" max="40" value="6"></span>
  <span><label>阈值</label><input id="th" type="range" min="0" max="100" value="0"><b id="thv">0.00</b></span>
  <button id="rot" class="on">自动旋转</button>
  <button id="box" class="on">检出框</button>
  <button id="cmp" class="on">真彩合成</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
</div>
<div id="views">
  <div class="lbl" id="lblF" style="left:10px;top:6px">主视图 · 正视(输入像素真彩)</div>
  <div class="lbl" style="left:calc(50% + 10px);top:6px">左视图 · 侧视</div>
  <div class="lbl" style="left:10px;top:calc(50% + 6px)">俯视图 · 俯视</div>
  <div class="lbl" style="left:calc(50% + 10px);top:calc(50% + 6px)">轴视图 · 等轴测(拖动旋转)</div>
  <div class="vline"></div><div class="hline"></div>
  <div id="err"></div>
</div>
<div id="bar">
  <span>张量 <b id="shp">—</b></span>
  <span>体素 <b id="nv">—</b></span>
  <span>非零 <b id="nz">—</b></span>
  <span>min/max <b id="mm">—</b></span>
  <span>缩放 <b id="sc">—</b></span>
  <span>检出 <b id="nd">—</b></span>
  <span>耗时 <b id="tm">—</b></span>
  <span id="hv">悬停取数(轴视图)</span>
</div>
<script type="module">
import * as THREE from './three.module.js';

const showErr = m => { const e = document.getElementById('err'); e.style.display = 'flex'; e.textContent = m; };
let J;
try {
  const res = await fetch('./yolo_input.json', {cache: 'no-store'});
  if (!res.ok) throw new Error('HTTP ' + res.status);
  J = await res.json();
} catch (e) { showErr('读不到真实数据 yolo_input.json\n' + e.message +
  '\n\n先生成: gui-venv311/bin/python tools/yolo_input_snapshot.py'); throw e; }

const [B, C, H, W] = J.tensor_shape;
const V = J.voxel, VW = V.gw, VH = V.gh;
const DATA = V.data;                       // (VH*VW*C) 行优先, 原值 0~1
const at = (iy, ix, c) => DATA[((iy * VW + ix) * C) + c];

const renderer = new THREE.WebGLRenderer({antialias: true, powerPreference: 'high-performance',
                                          preserveDrawingBuffer: true});
renderer.setPixelRatio(2);
renderer.setClearColor(0xffffff, 1);
renderer.setScissorTest(true);
document.getElementById('views').appendChild(renderer.domElement);

const LAY = C;                              // 3 层 = R/G/B 三通道叠厚
const geo = new THREE.BoxGeometry(1, 1, 1);
const mesh = new THREE.InstancedMesh(geo, new THREE.MeshBasicMaterial({}), VW * VH * LAY);
mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
mesh.frustumCulled = false;
const scene = new THREE.Scene();
scene.add(mesh);

/* ── 检出框: 按 src→输入 的缩放把原图坐标投到输入平面 ── */
const boxGroup = new THREE.Group();
scene.add(boxGroup);
const sx = J.in_hw[1] / J.src_hw[1], sy = J.in_hw[0] / J.src_hw[0];
(J.dets || []).forEach(d => {
  const [x1, y1, x2, y2] = d.xyxy_orig;
  const bx1 = x1 * sx, bx2 = x2 * sx, by1 = y1 * sy, by2 = y2 * sy;
  const cx = (bx1 + bx2) / 2 - (W - 1) / 2, cy = (H - 1) / 2 - (by1 + by2) / 2;
  const bw = bx2 - bx1, bh = by2 - by1;
  const pts = [
    -bw/2,-bh/2,0,  bw/2,-bh/2,0,   bw/2,-bh/2,0,  bw/2,bh/2,0,
     bw/2,bh/2,0,  -bw/2,bh/2,0,   -bw/2,bh/2,0,  -bw/2,-bh/2,0,
  ];
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
  const l = new THREE.LineSegments(g, new THREE.LineBasicMaterial({color: 0xe5484d}));
  l.position.set(cx, cy, (LAY - 1) * 4 + 6);
  boxGroup.add(l);
});

const dummy = new THREE.Object3D(), col = new THREE.Color();
let layerZ = 6, DS = V.ds;

let compose = true;
function place() {
  let k = 0;
  const zs = compose ? 0 : 1;
  for (let iy = 0; iy < VH; iy++) for (let ix = 0; ix < VW; ix++) for (let i = 0; i < LAY; i++) {
    const x = ix * DS, y = iy * DS;
    dummy.position.set(x - (W - 1) / 2, (H - 1) / 2 - y,
                       compose ? 0 : (i - (LAY - 1) / 2) * layerZ);
    dummy.scale.set(DS * 0.92, DS * 0.92, compose ? 1.6 : 0.8 * zs);
    dummy.updateMatrix();
    mesh.setMatrixAt(k++, dummy.matrix);
  }
  mesh.instanceMatrix.needsUpdate = true;
}

function paint(th) {
  let k = 0, nz = 0, mn = 9, mx = -9;
  for (let iy = 0; iy < VH; iy++) for (let ix = 0; ix < VW; ix++) {
    const r = at(iy, ix, 0), g = at(iy, ix, 1), b = at(iy, ix, 2);
    const l = Math.max(r, g, b);
    if (l > 0) { nz++; if (l < mn) mn = l; if (l > mx) mx = l; }
    for (let c = 0; c < C; c++) {
      let v = at(iy, ix, c);
      if (v < th) v = 0;
      if (compose) {
        col.setRGB(0.06 + 0.94 * r, 0.06 + 0.94 * g, 0.06 + 0.94 * b);   // 像素真彩
      } else {
        const t = 0.06 + 0.94 * v;                                        // 分通道: 各显本色
        col.setRGB(c === 0 ? t : 0.02, c === 1 ? t : 0.02, c === 2 ? t : 0.02);
      }
      mesh.setColorAt(k++, col);
    }
  }
  mesh.instanceColor.needsUpdate = true;
  return [nz, mn, mx];
}

const camF = new THREE.OrthographicCamera(-1,1,1,-1,0.1,9000);
const camS = new THREE.OrthographicCamera(-1,1,1,-1,0.1,9000);
const camT = new THREE.OrthographicCamera(-1,1,1,-1,0.1,9000);
const camI = new THREE.OrthographicCamera(-1,1,1,-1,0.1,9000);
let yaw = Math.PI/4, pitch = 0.62, dist = 2400;
let zoomF = 1, zoomS = 1, zoomT = 1, zoomI = 1;

function fit(cam, aspect, half, zoom, byWidth) {
  let hw, hh;
  if (byWidth) { hw = half/zoom; hh = half/aspect/zoom; }
  else { hh = half/zoom; hw = half*aspect/zoom; }
  cam.left = -hw; cam.right = hw; cam.top = hh; cam.bottom = -hh;
  cam.updateProjectionMatrix();
}

function placeCams(w, h) {
  const aspect = (w/2)/(h/2), half = Math.max(W, H) * 0.56;
  camF.position.set(0,0,dist); camF.up.set(0,1,0); camF.lookAt(0,0,0);
  fit(camF, aspect, half, zoomF, false);
  camS.position.set(-dist,0,0); camS.up.set(0,1,0); camS.lookAt(0,0,0);
  fit(camS, aspect, Math.max(H*0.56, 26), zoomS, true);
  camT.position.set(0,dist,0); camT.up.set(0,0,-1); camT.lookAt(0,0,0);
  fit(camT, aspect, Math.max(W*0.56, 26), zoomT, true);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  camI.position.set(dist*cp*Math.cos(yaw), dist*sp, dist*cp*Math.sin(yaw));
  camI.up.set(0,1,0); camI.lookAt(0,0,0);
  fit(camI, aspect, Math.max(W,H)*0.72, zoomI, false);
}

const dom = renderer.domElement;
let drag = null;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2();
const local = ev => { const r = dom.getBoundingClientRect(); return {x: ev.clientX-r.left, y: ev.clientY-r.top, w: r.width, h: r.height}; };
const cellOf = q => (q.x < q.w/2 ? 0 : 1) + (q.y < q.h/2 ? 0 : 2);

dom.addEventListener('pointerdown', e => { drag = {x:e.clientX, y:e.clientY, yaw, pitch, cell:cellOf(local(e))}; dom.setPointerCapture(e.pointerId); });
dom.addEventListener('pointermove', e => {
  if (!drag) { hover(e); return; }
  if (drag.cell !== 3) return;
  yaw = drag.yaw - (e.clientX-drag.x)*0.008;
  pitch = Math.max(-1.25, Math.min(1.35, drag.pitch + (e.clientY-drag.y)*0.006));
  placeCams(dom.clientWidth, dom.clientHeight);
});
dom.addEventListener('pointerup', () => { drag = null; });
dom.addEventListener('pointerleave', () => { drag = null; });
dom.addEventListener('wheel', e => {
  e.preventDefault();
  const k = e.deltaY > 0 ? 0.9 : 1.1, c = cellOf(local(e)), set = v => Math.max(0.2, Math.min(12, v));
  if (c === 0) zoomF = set(zoomF*k); else if (c === 1) zoomS = set(zoomS*k);
  else if (c === 2) zoomT = set(zoomT*k); else zoomI = set(zoomI*k);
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
  const idx = hit.instanceId, c = idx % LAY, t = (idx-c)/LAY, ix = t % VW, iy = (t-ix)/VW;
  const px = ix*DS, py = iy*DS;
  el.textContent = `x=${px} y=${py} ${'RGB'[c]}=${at(iy, ix, c).toFixed(3)}`;
}

let rotate = true;
document.getElementById('zs').oninput = e => { layerZ = +e.target.value; place(); };
document.getElementById('th').oninput = e => { document.getElementById('thv').textContent = (e.target.value/100).toFixed(2); show(); };
document.getElementById('rot').onclick = e => { rotate = !rotate; e.target.classList.toggle('on', rotate); };
document.getElementById('box').onclick = e => { boxGroup.visible = !boxGroup.visible; e.target.classList.toggle('on', boxGroup.visible); };
document.getElementById('cmp').onclick = e => {
  compose = !compose; e.target.classList.toggle('on', compose);
  e.target.textContent = compose ? '真彩合成' : '分通道';
  document.getElementById('lblF').textContent = compose ? '主视图 · 正视(输入像素真彩)' : '主视图 · 正视(R|G|B 三层分开)';
  document.getElementById('zs').disabled = compose;
  place(); show();
};
document.getElementById('reset').onclick = () => { yaw = Math.PI/4; pitch = 0.62; zoomF=zoomS=zoomT=zoomI=1; placeCams(dom.clientWidth, dom.clientHeight); };
document.getElementById('shot').onclick = () => {
  const a = document.createElement('a');
  a.download = `yolo_input_${B}x${C}x${H}x${W}.png`;
  a.href = renderer.domElement.toDataURL('image/png'); a.click();
};

function show() {
  const th = +document.getElementById('th').value/100;
  const [nz, mn, mx] = paint(th);
  document.getElementById('nz').textContent = nz.toLocaleString();
  document.getElementById('mm').textContent = `${mn === 9 ? 0 : mn.toFixed(3)} / ${mx === -9 ? 0 : mx.toFixed(3)}`;
}

document.getElementById('shp').textContent = `(${B}, ${C}, ${H}, ${W})`;
document.getElementById('nv').textContent = (VW*VH*LAY).toLocaleString();
document.getElementById('sc').textContent = `${J.src_hw[1]}×${J.src_hw[0]} → ${J.in_hw[1]}×${J.in_hw[0]} (×${J.scale[0]})`;
document.getElementById('nd').textContent = `${(J.dets||[]).length} 个`;
document.getElementById('tm').textContent = `前处理 ${J.timing_ms.preprocess_letterbox}ms · 推理 ${J.timing_ms.inference}ms`;
document.getElementById('meta').textContent =
  `${J.source_note.split('/').pop()} · ${J.weights} imgsz=${J.imgsz} · ds 1/${DS}(${VW}×${VH}×${C}) · ${J._generated_at} · 模型输入是这张图按通道叠出来的张量`;

function resize() {
  const r = document.getElementById('views').getBoundingClientRect();
  const w = Math.max(2, Math.floor(r.width)), h = Math.max(2, Math.floor(r.height));
  renderer.setSize(w, h, false);
  placeCams(w, h);
}
new ResizeObserver(resize).observe(document.getElementById('views'));

let t0 = performance.now();
function loop() {
  const now = performance.now(), dt = (now-t0)/1000; t0 = now;
  if (rotate && !drag) { yaw += dt*0.35; placeCams(dom.clientWidth, dom.clientHeight); }
  const w = dom.clientWidth, h = dom.clientHeight;
  const qw = Math.floor(w/2), qh = Math.floor(h/2);
  const cells = [[0,qh,camF],[qw,qh,camS],[0,0,camT],[qw,0,camI]];
  renderer.setScissorTest(false); renderer.clear(); renderer.setScissorTest(true);   // 整画布铺白, 再把四格画上去
  for (const [x,y,cam] of cells) { renderer.setViewport(x,y,qw,qh); renderer.setScissor(x,y,qw,qh); renderer.render(scene, cam); }
  requestAnimationFrame(loop);
}

window.__Y = {renderer, scene, mesh, boxGroup, camF, camS, camT, camI, J};
place(); show(); resize(); loop();
</script>
</body></html>
"""


def three_js_bytes() -> bytes:
    with open(os.path.join(HERE, "three.module.js"), "rb") as f:
        return f.read()


def page_bytes() -> bytes:
    return HTML.encode("utf-8")


def data_bytes() -> bytes:
    with open(JSON_PATH, "rb") as f:
        return f.read()


def png_bytes() -> bytes:
    with open(PNG_PATH, "rb") as f:
        return f.read()

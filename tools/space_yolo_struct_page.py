# -*- coding: utf-8 -*-
"""space_yolo_structure_page.py — /space/tensor/YOLO/STRUCTURE (精简版, 省资源)

1 个权重数字 = 1 个方块, 但只在需要时取一层:
    索引 yolo_struct_index.json (7KB)   27 层摘要, 进页面只读这个
    体素 yolo_struct_L<n>.json (≤64KB)  每层 ≤12000 块, 点哪层取哪层
渲染: pixelRatio=1 · 默认不旋转 · 无常驻 requestAnimationFrame, 只在交互时重画
"""
from __future__ import annotations
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
LIVE = os.path.join(REPO, "zmax_data", "ss_live")
INDEX = os.path.join(LIVE, "yolo_struct_index.json")

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>YOLO 主干结构 · 1 数字 = 1 方块</title>
<style>
  :root{--bg:#fff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);overflow:hidden;
    font:13px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased}
  #top{display:flex;align-items:baseline;gap:12px;padding:7px 14px 5px;border-bottom:1px solid var(--line)}
  #top b{font-size:15px}
  #meta{color:var(--dim);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #layers{display:flex;gap:4px;padding:4px 14px;border-bottom:1px solid var(--line);overflow-x:auto;font-size:11px}
  #layers button{white-space:nowrap;padding:1px 7px;border-radius:12px;font-size:11px;background:var(--btn);
                 border:1px solid var(--line);cursor:pointer;color:var(--fg)}
  #layers button.on{background:#ddf4ff;border-color:var(--acc);color:var(--acc)}
  #ctrl{display:flex;align-items:center;gap:12px;padding:5px 14px;border-bottom:1px solid var(--line);font-size:12px}
  button{background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:3px 10px;
         cursor:pointer;font-size:12px}
  button:hover{border-color:var(--acc);color:var(--acc)}
  button.on{border-color:var(--acc);color:var(--acc);background:#ddf4ff}
  #views{position:absolute;top:0;left:0;right:0;bottom:30px;overflow:hidden;background:#fff}
  #views canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;
                touch-action:none;background:#fff}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none}
  .hline{position:absolute;top:50%;left:0;right:0;height:1px;background:var(--line);pointer-events:none}
  .lbl{position:absolute;color:var(--dim);font-size:11px;background:rgba(255,255,255,.9);padding:2px 6px;
       border-radius:4px;pointer-events:none}
  #bar{position:absolute;left:0;right:0;bottom:0;height:30px;display:flex;align-items:center;gap:14px;
       padding:0 14px;border-top:1px solid var(--line);color:var(--dim);font-size:12px;background:#fff;overflow:hidden}
  #bar b{color:var(--fg);font-weight:500}
  #hv{margin-left:auto;color:var(--acc);white-space:nowrap;font-variant-numeric:tabular-nums}
  #err{position:absolute;inset:0;display:none;align-items:center;justify-content:center;color:#b42318;
       text-align:center;padding:30px;white-space:pre-wrap}
</style></head><body>
<div id="top"><b>YOLO 主干结构 · 1 个权重 = 1 个方块</b><span id="meta">加载中…</span></div>
<div id="layers"></div>
<div id="ctrl">
  <button id="ladder" class="on">整网阶梯(27 块)</button>
  <button id="one">该层按数字</button>
  <button id="rot">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
  <span id="pick" style="color:var(--dim)">点上面某一层 → 看它的权重方块</span>
</div>
<div id="views">
  <div class="lbl" style="left:10px;top:6px">主视图 · 输入通道 × 输出通道</div>
  <div class="lbl" style="left:calc(50% + 10px);top:6px">左视图 · 卷积核方向</div>
  <div class="lbl" style="left:10px;top:calc(50% + 6px)">俯视图 · 输入 × 核位置</div>
  <div class="lbl" style="left:calc(50% + 10px);top:calc(50% + 6px)">轴视图 · 拖动旋转</div>
  <div class="vline"></div><div class="hline"></div>
  <div id="err"></div>
</div>
<div id="bar">
  <span><b id="nly">—</b> 卷积层</span>
  <span>权重数字 <b id="nw">—</b></span>
  <span>方块 <b id="nv">—</b></span>
  <span id="hv">整网阶梯</span>
</div>
<script type="module">
import * as THREE from './three.module.js';
const $ = id => document.getElementById(id);
const showErr = m => { $('err').style.display = 'flex'; $('err').textContent = m; };

let IDX;
try { IDX = await (await fetch('./yolo_struct_index.json', {cache:'no-store'})).json(); }
catch (e) {
  showErr('读不到 yolo_struct_index.json\n' + e.message +
    '\n\n先生成: gui-venv311/bin/python tools/yolo_backbone_voxel_snapshot.py');
  throw e;
}

const L = IDX.layers, COLS = 7;
const MAXI = Math.max(...L.map(d => d.wshape[0])), MAXO = Math.max(...L.map(d => d.wshape[1]));
const PITCH_X = MAXI + 24, PITCH_Y = MAXO + 26, ROWS = Math.ceil(L.length / COLS);
const TOTAL_W = COLS * PITCH_X, TOTAL_H = ROWS * PITCH_Y, MAXK = Math.max(...L.map(d => d.kernel[0] * d.kernel[1]));
L.forEach((d, i) => {
  const gx = i % COLS, gy = Math.floor(i / COLS);
  d.ox = gx * PITCH_X + (MAXI - d.wshape[0]) / 2;
  d.oy = (ROWS - 1 - gy) * PITCH_Y;
});

const renderer = new THREE.WebGLRenderer({antialias: false, powerPreference: 'default', preserveDrawingBuffer: true});
renderer.setPixelRatio(1);
renderer.setClearColor(0xffffff, 1);
renderer.setScissorTest(true);
$('views').appendChild(renderer.domElement);
const scene = new THREE.Scene();
const unit = new THREE.BoxGeometry(1, 1, 1);
const mat = new THREE.MeshBasicMaterial({});
let mesh = null, mode = 'ladder', sel = 0, rotate = false;
const voxCache = {};

const col = new THREE.Color(), dm = new THREE.Object3D();
function colorOf(v) {
  const a = Math.min(1, Math.pow(Math.abs(v), 0.7) * 1.15);
  if (v >= 0) col.setRGB(0.92, 0.35 - 0.22 * a, 0.24 - 0.14 * a);
  else col.setRGB(0.20 - 0.08 * a, 0.44 - 0.18 * a, 0.90);
  return col.multiplyScalar(0.16 + 0.84 * a);
}

/* 阶梯: 27 个实心块, 体积 = 该层权重数 */
function drawLadder() {
  if (mesh) { scene.remove(mesh); mesh.dispose(); }
  mesh = new THREE.InstancedMesh(unit, mat, L.length);
  L.forEach((d, i) => {
    const I = d.wshape[0], O = d.wshape[1], K = d.kernel[0] * d.kernel[1];
    dm.position.set(d.ox + I / 2, d.oy + O / 2, K / 2);
    dm.scale.set(I * 0.94, O, K);
    dm.updateMatrix();
    mesh.setMatrixAt(i, dm.matrix);
    const t = Math.min(1, Math.log10(1 + d.n_weights) / 5.6);
    mesh.setColorAt(i, col.setRGB(0.20 + 0.78 * t, 0.45 + 0.30 * t, 0.95 - 0.75 * t));
  });
  mesh.instanceColor.needsUpdate = true;
  mesh.instanceMatrix.needsUpdate = true;
  scene.add(mesh);
  $('nly').textContent = L.length;
  $('nv').textContent = L.length + ' 个实心块';
  $('hv').textContent = '整网阶梯';
  placeCams(); draw();
}

/* 该层按数字: 只取这一层的体素文件 */
async function drawLayer() {
  const d = L[sel];
  if (!voxCache[sel]) {
    $('nv').textContent = '取该层体素…';
    const r = await fetch('./' + d.file, {cache: 'no-store'});
    voxCache[sel] = (await r.json()).vox;
  }
  const vox = voxCache[sel];
  if (mesh) { scene.remove(mesh); mesh.dispose(); }
  mesh = new THREE.InstancedMesh(unit, mat, vox.length);
  const scaleW = IDX.w_abs_max / (d.w_abs_max || IDX.w_abs_max);
  for (let k = 0; k < vox.length; k++) {
    const v = vox[k];
    dm.position.set(v[0] + 0.5, v[1] + 0.5, v[2] + 0.5);
    dm.scale.set(0.9, 0.9, 0.9);
    dm.updateMatrix();
    mesh.setMatrixAt(k, dm.matrix);
    mesh.setColorAt(k, colorOf(v[3] * scaleW));
  }
  mesh.instanceColor.needsUpdate = true;
  mesh.instanceMatrix.needsUpdate = true;
  scene.add(mesh);
  $('nly').textContent = 1;
  $('nv').textContent = vox.length.toLocaleString() + ' 块' + (d.stride > 1 ? ' (每 ' + d.stride + ' 抽 1)' : '');
  $('pick').textContent = d.path + ' · 权重 (I=' + d.wshape[0] + ', O=' + d.wshape[1] +
    ', k=' + d.kernel[0] + '×' + d.kernel[1] + ') · 数字 ' + d.n_weights.toLocaleString() +
    ' · |w|max ' + d.w_abs_max + ' · 稀疏 ' + (d.sparsity * 100).toFixed(1) + '%';
  placeCams(); draw();
}

const camF = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 30000);
const camS = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 30000);
const camT = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 30000);
const camI = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 30000);
let yaw = Math.PI / 4, pitch = 0.62, zooms = [1, 1, 1, 1], dist = 9000;

function fit(cam, aspect, hw, hh, z) {
  let w = hw / z, h = hh / z;
  if (w / h < aspect) w = h * aspect; else h = w / aspect;
  cam.left = -w; cam.right = w; cam.top = h; cam.bottom = -h;
  cam.updateProjectionMatrix();
}

function placeCams() {
  const w = renderer.domElement.clientWidth, h = renderer.domElement.clientHeight;
  const aspect = (w / 2) / (h / 2);
  const one = mode === 'one', d = L[sel];
  const W2 = one ? d.wshape[0] : TOTAL_W;
  const H2 = one ? d.wshape[1] : TOTAL_H;
  const D2 = one ? d.kernel[0] * d.kernel[1] : MAXK;
  const cx = W2 / 2, cy = H2 / 2, cz = D2 / 2;
  camF.position.set(cx, cy, cz - dist); camF.up.set(0, 1, 0); camF.lookAt(cx, cy, cz);
  fit(camF, aspect, W2 * 0.55, H2 * 0.58, zooms[0]);
  camS.position.set(cx - dist, cy, cz); camS.up.set(0, 1, 0); camS.lookAt(cx, cy, cz);
  fit(camS, aspect, Math.max(D2 * 1.2, 3), H2 * 0.58, zooms[1]);
  camT.position.set(cx, cy + dist, cz); camT.up.set(0, 0, -1); camT.lookAt(cx, cy, cz);
  fit(camT, aspect, W2 * 0.55, Math.max(D2 * 0.8, 2.5), zooms[2]);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  camI.position.set(cx - dist * cp * Math.cos(yaw), cy - dist * sp * 0.9, cz - dist * cp * Math.sin(yaw));
  camI.up.set(0, 1, 0); camI.lookAt(cx, cy, cz);
  fit(camI, aspect, Math.max(W2, H2) * 0.60, Math.max(W2, H2) * 0.60, zooms[3]);
}

/* 只在需要时画 (没有常驻动画循环) */
function draw() {
  const w = renderer.domElement.clientWidth, h = renderer.domElement.clientHeight;
  const qw = Math.floor(w / 2), qh = Math.floor(h / 2);
  renderer.setScissorTest(false); renderer.clear(); renderer.setScissorTest(true);
  const cells = [[0, qh, camF], [qw, qh, camS], [0, 0, camT], [qw, 0, camI]];
  for (const c of cells) {
    renderer.setViewport(c[0], c[1], qw, qh);
    renderer.setScissor(c[0], c[1], qw, qh);
    renderer.render(scene, c[2]);
  }
}

const dom = renderer.domElement;
let drag = null;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2();
const local = ev => {
  const r = dom.getBoundingClientRect();
  return {x: ev.clientX - r.left, y: ev.clientY - r.top, w: r.width, h: r.height};
};
const cellOf = q => (q.x < q.w / 2 ? 0 : 1) + (q.y < q.h / 2 ? 0 : 2);

dom.addEventListener('pointerdown', e => {
  drag = {x: e.clientX, y: e.clientY, yaw: yaw, pitch: pitch, cell: cellOf(local(e))};
  dom.setPointerCapture(e.pointerId);
});
dom.addEventListener('pointermove', e => {
  if (!drag) { hover(e); return; }
  if (drag.cell !== 3) return;
  yaw = drag.yaw - (e.clientX - drag.x) * 0.008;
  pitch = Math.max(0.05, Math.min(1.45, drag.pitch + (e.clientY - drag.y) * 0.006));
  placeCams(); draw();
});
dom.addEventListener('pointerup', () => { drag = null; });
dom.addEventListener('pointerleave', () => { drag = null; });
dom.addEventListener('wheel', e => {
  e.preventDefault();
  const k = e.deltaY > 0 ? 0.9 : 1.1, c = cellOf(local(e));
  zooms[c] = Math.max(0.15, Math.min(20, zooms[c] * k));
  placeCams(); draw();
}, {passive: false});

function hover(e) {
  if (mode !== 'one' || !mesh) { $('hv').textContent = '整网阶梯'; return; }
  const q = local(e);
  if (cellOf(q) !== 3) { $('hv').textContent = '悬停取数(轴视图)'; return; }
  pv.set(((q.x - q.w / 4) / (q.w / 4)) * 2 - 1, -(((q.y - q.h / 4) / (q.h / 4)) * 2 - 1));
  ray.setFromCamera(pv, camI);
  const hit = ray.intersectObject(mesh, false)[0];
  if (!hit) { $('hv').textContent = '—'; return; }
  const v = voxCache[sel][hit.instanceId];
  $('hv').textContent = 'I=' + v[0] + ' O=' + v[1] + ' k=' + v[2] + ' w=' + (v[3] * IDX.w_abs_max).toFixed(4);
}

const strip = $('layers');
L.forEach((d, i) => {
  const b = document.createElement('button');
  b.textContent = i + ' ' + d.wshape[1] + '←' + d.wshape[0];
  b.title = d.path + ' I=' + d.wshape[0] + ' O=' + d.wshape[1] + ' k=' + d.kernel[0] + '×' + d.kernel[1] +
            ' 数字 ' + d.n_weights + ' 文件 ' + d.file_kb + 'KB';
  b.onclick = () => {
    sel = i;
    for (const x of strip.children) x.classList.remove('on');
    b.classList.add('on');
    $('one').classList.add('on'); $('ladder').classList.remove('on');
    mode = 'one';
    drawLayer();
  };
  strip.appendChild(b);
});

$('ladder').onclick = () => {
  mode = 'ladder';
  $('ladder').classList.add('on'); $('one').classList.remove('on');
  drawLadder();
};
$('one').onclick = () => {
  mode = 'one';
  $('one').classList.add('on'); $('ladder').classList.remove('on');
  [...strip.children].forEach((x, i) => x.classList.toggle('on', i === sel));
  drawLayer();
};
$('rot').onclick = e => {
  rotate = !rotate;
  e.target.classList.toggle('on', rotate);
  if (rotate) {
    const step = () => {
      if (!rotate) return;
      yaw += 0.012; placeCams(); draw();
      requestAnimationFrame(step);
    };
    step();
  }
};
$('reset').onclick = () => { yaw = Math.PI / 4; pitch = 0.62; zooms = [1, 1, 1, 1]; placeCams(); draw(); };
$('shot').onclick = () => {
  const a = document.createElement('a');
  a.download = 'yolo_backbone_structure.png';
  a.href = dom.toDataURL('image/png');
  a.click();
};

$('meta').textContent = IDX.weights + ' · 主干 ' + IDX.backbone_modules + ' 模块 · ' + IDX.n_conv +
  ' 个卷积层 · 权重 ' + IDX.n_weights_total.toLocaleString() + ' 个 · ' + IDX._generated_at +
  ' · 点层才加载该层体素';
$('nw').textContent = IDX.n_weights_total.toLocaleString();

function resize() {
  const r = $('views').getBoundingClientRect();
  renderer.setSize(Math.max(2, Math.floor(r.width)), Math.max(2, Math.floor(r.height)), false);
  placeCams(); draw();
}
function layout() {
  $('views').style.top = Math.round($('ctrl').getBoundingClientRect().bottom) + 'px';
  resize();
}
new ResizeObserver(layout).observe(document.body);
window.__S = {renderer: renderer, scene: scene, L: L, IDX: IDX, get mode() { return mode; }, draw: draw};
layout(); drawLadder();
</script>
</body></html>
"""


def page_bytes() -> bytes:
    return HTML.encode("utf-8")


def index_bytes() -> bytes:
    with open(INDEX, "rb") as f:
        return f.read()


def layer_bytes(name: str):
    """只允许 yolo_struct_L<数字>.json, 防目录穿越。"""
    m = re.fullmatch(r"yolo_struct_L(\d+)\.json", name)
    if not m:
        return None
    p = os.path.join(LIVE, name)
    if not os.path.isfile(p):
        return None
    with open(p, "rb") as f:
        return f.read()

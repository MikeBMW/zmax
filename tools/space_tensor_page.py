# -*- coding: utf-8 -*-
"""RGB 张量 224x224x3 体素立方体视图 (8888 /space/tensor/RGB)

布局: 四格 = 工程三视图 + 轴视图 (白底)
  左上 主视图(正视,+Z)      右上 左视图(侧视,-X)
  左下 俯视图(俯视,+Y)      右下 轴视图(等轴测,拖动旋转 / 悬停取数)

每个 tensor 数值 = 一个 1mm 立方体, 150,528 块堆叠成 224x224x3 mm 的板;
三个通道沿厚度分层: R 下层, G 中间, B 上层, 颜色 = 通道原色 x 数值。
方块之间留 18% 缝(白底透出), 每格 5~6 设备像素, 保证方格边界均匀可见。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
THREE = os.path.join(HERE, "three.module.js")


def three_js_bytes() -> bytes:
    with open(THREE, "rb") as fh:
        return fh.read()


TENSOR_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>INTACT 输入 224×224×9(3帧×RGB)</title>
<style>
  :root{--bg:#ffffff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa}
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
  #views canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none}
  .hline{position:absolute;top:50%;left:0;right:0;height:1px;background:var(--line);pointer-events:none}
  .lbl{position:absolute;color:var(--dim);font-size:11px;letter-spacing:.04em;
       background:rgba(255,255,255,.88);padding:2px 6px;border-radius:4px;pointer-events:none}
  #bar{position:absolute;left:0;right:0;bottom:0;height:30px;display:flex;align-items:center;gap:18px;
       padding:0 14px;border-top:1px solid var(--line);color:var(--dim);font-size:12px;background:#fff}
  #bar b{color:var(--fg);font-weight:500}
  #hv{margin-left:auto;color:var(--acc);font-variant-numeric:tabular-nums}
</style></head><body>
<div id="top"><b>INTACT 输入 · 3帧×RGB</b><span id="meta">—</span></div>
<div id="ctrl">
  <span><label>厚向</label><input id="zs" type="range" min="1" max="40" value="1"></span>
  <span><label>阈值</label><input id="th" type="range" min="0" max="100" value="0"><b id="thv">0.00</b></span>
  <button id="rot" class="on">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
</div>
<div id="views">
  <div class="lbl" style="left:10px;top:6px">主视图 · 正视</div>
  <div class="lbl" style="left:calc(50% + 10px);top:6px">左视图 · 侧视</div>
  <div class="lbl" style="left:10px;top:calc(50% + 6px)">俯视图 · 俯视</div>
  <div class="lbl" style="left:calc(50% + 10px);top:calc(50% + 6px)">轴视图 · 等轴测(拖动旋转)</div>
  <div class="vline"></div>
  <div class="hline"></div>
</div>
<div id="bar">
  <span>形状 <b>[3,3,224,224]</b></span>
  <span>体素 <b id="nv">150,528</b></span>
  <span>非零 <b id="nz">—</b></span>
  <span>min/max <b id="mm">—</b></span>
  <span id="hv">悬停取数(轴视图)</span>
</div>
<script type="module">
import * as THREE from './three.module.js';

const W = 224, H = 224, C = 3, T = 3;      // INTACT 输入: [T=3 帧, C=3 通道, 224, 224]
const LAY = T * C;                          // 9 层 = 3 帧 x RGB

/* ── 张量: 3 帧 RGB, 帧间横向平移, 每层都是 224x224 满量程 ── */
function gen() {
  const img = new Float32Array(W * H * C * T);
  for (let f = 0; f < T; f++) for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = ((f * H + y) * W + x) * C;
    const sx = (x / W + 0.06 * f) % 1, sy = y / H;
    img[i]     = (0.75 * sx + 0.25 * sy) % 1;
    img[i + 1] = (0.25 * sx + 0.75 * sy) % 1;
    img[i + 2] = (0.60 - 0.45 * sx + 0.35 * sy) % 1;
  }
  return img;
}
const IMG = gen();

/* ── 渲染器 ── */
const renderer = new THREE.WebGLRenderer({antialias: true, powerPreference: 'high-performance',
                                          preserveDrawingBuffer: true});
renderer.setPixelRatio(2);
renderer.setClearColor(0xffffff, 1);          // 白色背景
renderer.setScissorTest(true);
document.getElementById('views').appendChild(renderer.domElement);

const gl = renderer.getContext();
const dbg = gl.getExtension('WEBGL_debug_renderer_info');
const gpuName = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)) : '';
const software = /swiftshader|llvmpipe|software/i.test(gpuName);

let DS = 1;
const qs = new URLSearchParams(location.search).get('ds');
if (qs) DS = Math.max(1, Math.min(8, parseInt(qs, 10) || 1));
else if (software || T * C * W * H > 150000) DS = 2;   /* 451k 块 ×4 视口 ×dpr2 会把页面卡死(实测 ?ds=1 超 60s) */

const WX = Math.ceil(W / DS), WY = Math.ceil(H / DS), N = WX * WY * LAY;

/* ── 场景 ── */
const scene = new THREE.Scene();
const geo = new THREE.BoxGeometry(0.82 * DS, 0.82 * DS, 0.82 * DS);
const mesh = new THREE.InstancedMesh(geo, new THREE.MeshBasicMaterial({}), N);
mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
mesh.frustumCulled = false;
scene.add(mesh);

const dummy = new THREE.Object3D(), col = new THREE.Color();
const BASE = [[0.90, 0.11, 0.11], [0.10, 0.72, 0.24], [0.15, 0.38, 0.95]];   // R / G / B
let layerZ = 1;

function place() {
  let k = 0;
  for (let iy = 0; iy < WY; iy++) for (let ix = 0; ix < WX; ix++) for (let i = 0; i < LAY; i++) {
    const x = ix * DS, y = iy * DS;
    dummy.position.set(x - (W - 1) / 2, (H - 1) / 2 - y, (i - (LAY - 1) / 2) * layerZ);
    dummy.updateMatrix(); mesh.setMatrixAt(k++, dummy.matrix);
  }
  mesh.instanceMatrix.needsUpdate = true;
}

function paint(img, th) {
  let k = 0, nz = 0, mn = 1e9, mx = -1e9;
  for (let iy = 0; iy < WY; iy++) for (let ix = 0; ix < WX; ix++) {
    const y = iy * DS, x = ix * DS;
    for (let i = 0; i < LAY; i++) {
      const f = Math.floor(i / C), c = i % C;
      let v = img[((f * H + y) * W + x) * C + c];
      if (v > 0) { nz++; if (v < mn) mn = v; if (v > mx) mx = v; }
      if (v < th) v = 0;
      const b = BASE[c], t = 0.10 + 0.90 * v;
      col.setRGB(b[0] * t, b[1] * t, b[2] * t);
      mesh.setColorAt(k++, col);
    }
  }
  mesh.instanceColor.needsUpdate = true;
  return [nz, mn, mx];
}

/* ── 四台正交相机 ── */
const camF = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 6000);   // 主 正视 +Z
const camS = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 6000);   // 左 侧视 -X
const camT = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 6000);   // 俯 俯视 +Y
const camI = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 6000);   // 轴 等轴测

let yaw = Math.PI / 4, pitch = 0.62, dist = 900;
let zoomF = 1, zoomS = 1, zoomT = 1, zoomI = 1;

function fit(cam, aspect, half, zoom, byWidth) {
  let hw, hh;
  if (byWidth) { hw = half / zoom; hh = half / aspect / zoom; }        // 宽适配: 224mm 宽铺满, 厚度按比例
  else         { hh = half / zoom; hw = half * aspect / zoom; }        // 高适配: 224mm 高铺满, 两侧留白
  cam.left = -hw; cam.right = hw; cam.top = hh; cam.bottom = -hh;
  cam.updateProjectionMatrix();
}

function placeCams(w, h) {
  const aspect = (w / 2) / (h / 2);
  camF.position.set(0, 0, dist); camF.up.set(0, 1, 0); camF.lookAt(0, 0, 0);
  fit(camF, aspect, 118, zoomF, false);   // 主视图: 方形 224x224 完整显示
  camS.position.set(-dist, 0, 0); camS.up.set(0, 1, 0); camS.lookAt(0, 0, 0);
  fit(camS, aspect, 118, zoomS, true);    // 左视图: 224mm 高 + 3mm 厚, 细条
  camT.position.set(0, dist, 0); camT.up.set(0, 0, -1); camT.lookAt(0, 0, 0);
  fit(camT, aspect, 118, zoomT, true);    // 俯视图: 224mm 宽 + 3mm 厚, 细条
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  camI.position.set(dist * cp * Math.cos(yaw), dist * sp, dist * cp * Math.sin(yaw));
  camI.up.set(0, 1, 0); camI.lookAt(0, 0, 0);
  fit(camI, aspect, 150, zoomI, false);   // 轴视图: 等轴测整块
}

/* ── 交互: 轴视图格拖动旋转, 各格滚轮缩放 ── */
const dom = renderer.domElement;
let drag = null;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2();

function local(ev) { const r = dom.getBoundingClientRect(); return {x: ev.clientX - r.left, y: ev.clientY - r.top, w: r.width, h: r.height}; }
function cellOf(q) { return (q.x < q.w / 2 ? 0 : 1) + (q.y < q.h / 2 ? 0 : 2); }   // 0主 1左 2俯 3轴

dom.addEventListener('pointerdown', e => {
  drag = {x: e.clientX, y: e.clientY, yaw, pitch, cell: cellOf(local(e))};
  dom.setPointerCapture(e.pointerId);
});
dom.addEventListener('pointermove', e => {
  if (!drag) { hover(e); return; }
  if (drag.cell !== 3) return;
  yaw = drag.yaw - (e.clientX - drag.x) * 0.008;
  pitch = Math.max(-1.25, Math.min(1.35, drag.pitch + (e.clientY - drag.y) * 0.006));
  placeCams(dom.clientWidth, dom.clientHeight);
});
dom.addEventListener('pointerup', () => { drag = null; });
dom.addEventListener('pointerleave', () => { drag = null; });
dom.addEventListener('wheel', e => {
  e.preventDefault();
  const k = e.deltaY > 0 ? 0.9 : 1.1, c = cellOf(local(e));
  const set = v => Math.max(0.2, Math.min(12, v));
  if (c === 0) zoomF = set(zoomF * k);
  else if (c === 1) zoomS = set(zoomS * k);
  else if (c === 2) zoomT = set(zoomT * k);
  else zoomI = set(zoomI * k);
  placeCams(dom.clientWidth, dom.clientHeight);
}, {passive: false});

function hover(e) {
  const el = document.getElementById('hv'), q = local(e);
  if (cellOf(q) !== 3) { el.textContent = '悬停取数(轴视图)'; return; }
  const hw = q.w / 2, hh = q.h / 2;
  pv.set(((q.x - hw) / hw) * 2 - 1, -(((q.y - hh) / hh) * 2 - 1));
  ray.setFromCamera(pv, camI);
  const hit = ray.intersectObject(mesh, false)[0];
  if (!hit) { el.textContent = '—'; return; }
  const idx = hit.instanceId, i = idx % LAY, t = (idx - i) / LAY, ix = t % WX, iy = (t - ix) / WX;
  const xx = ix * DS, yy = iy * DS, f = Math.floor(i / C), c = i % C;
  el.textContent = `帧${f} x=${xx} y=${yy} ${'RGB'[c]}=${IMG[((f * H + yy) * W + xx) * C + c].toFixed(3)}`;
}

/* ── 控件 ── */
let rotate = true;
document.getElementById('zs').oninput = e => { layerZ = +e.target.value; place(); metaLine(); };
document.getElementById('th').oninput = e => { document.getElementById('thv').textContent = (e.target.value / 100).toFixed(2); show(); };
document.getElementById('rot').onclick = e => { rotate = !rotate; e.target.classList.toggle('on', rotate); };
document.getElementById('reset').onclick = () => {
  yaw = Math.PI / 4; pitch = 0.62; zoomF = zoomS = zoomT = zoomI = 1;
  placeCams(dom.clientWidth, dom.clientHeight);
};
document.getElementById('shot').onclick = () => {
  const a = document.createElement('a');
  a.download = `intact_input_${T}x${C}x${W}x${H}${DS > 1 ? '_ds' + DS : ''}.png`;
  a.href = renderer.domElement.toDataURL('image/png'); a.click();
};

function show() {
  const th = +document.getElementById('th').value / 100;
  const [nz, mn, mx] = paint(IMG, th);
  document.getElementById('nz').textContent = nz.toLocaleString();
  document.getElementById('mm').textContent = `${mn === 1e9 ? 0 : mn.toFixed(2)} / ${mx < -1e9 ? 0 : mx.toFixed(2)}`;
}

const GEN = new Date().toLocaleString('zh-CN');
function metaLine() {
  const ds = DS > 1 ? ` · 采样 1/${DS}(${WX}×${WY}×${LAY}, ${N.toLocaleString()} 块)` : ` · 全采样 ${N.toLocaleString()} 块`;
  document.getElementById('meta').textContent =
    `输入 [3帧×RGB] = 224×224×9 mm(1 体素=1mm) · 生成 ${GEN}` + ds + ` · 厚向视觉 ×${layerZ}`;
  document.getElementById('nv').textContent = N.toLocaleString();
}

/* ── 尺寸 / 主循环 ── */
function resize() {
  const r = document.getElementById('views').getBoundingClientRect();
  const w = Math.max(2, Math.floor(r.width)), h = Math.max(2, Math.floor(r.height));
  renderer.setSize(w, h, false);
  placeCams(w, h);
}
new ResizeObserver(resize).observe(document.getElementById('views'));

let t0 = performance.now(), _lastDraw = 0;
function loop() {
  const now = performance.now(), dt = (now - t0) / 1000; t0 = now;
  if (rotate && !drag) { yaw += dt * 0.35; placeCams(dom.clientWidth, dom.clientHeight); }
  /* 限帧 15fps: 4 个视口 × 11 万级实例, 60fps 满速会把核/风扇顶满 */
  if (document.hidden) { requestAnimationFrame(loop); return; }
  if (now - _lastDraw < 1000 / 15 - 1) { requestAnimationFrame(loop); return; }
  _lastDraw = now;
  const w = dom.clientWidth, h = dom.clientHeight;
  const qw = Math.floor(w / 2), qh = Math.floor(h / 2);
  // WebGL 视口 y 从底部算: 左上=主, 右上=左, 左下=俯, 右下=轴
  const cells = [[0, qh, camF], [qw, qh, camS], [0, 0, camT], [qw, 0, camI]];
  for (const [x, y, cam] of cells) {
    renderer.setViewport(x, y, qw, qh);
    renderer.setScissor(x, y, qw, qh);
    renderer.render(scene, cam);
  }
  requestAnimationFrame(loop);
}

window.__T = {renderer, camF, camS, camT, camI, mesh, scene,
              get state(){ return {yaw, pitch, zoomF, zoomS, zoomT, zoomI, DS, WX, WY, N, layerZ}; }};
place(); show(); metaLine(); resize(); loop();
</script>
</body></html>
"""

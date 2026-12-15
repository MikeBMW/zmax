# -*- coding: utf-8 -*-
"""INTACT action chunk 三视图 (8888 /space/tensor/action)

数据: recovery_delta_full_pusht_s3072 一次真实前向的输出 chunk [5 步, 10 维]
      (输入是合成观测, 只用于看形状/数值分布, 不代表真机动作质量)

每个数值 = 一个 1mm 方块, z 坐标 = 数值本身(厚向视觉放大 8x, 顶部标注),
颜色: 正值红 / 负值蓝 / 零灰。四格: 主视图(正视) / 左视图(侧视) / 俯视图 / 轴视图。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
THREE = os.path.join(HERE, "three.module.js")

# 真实 chunk: .venv/bin/python 跑 debug_single_step 同口径前向得到
CHUNK = [
    [-0.12737268209457397, -0.10755510628223419, -0.2367887645959854, -0.28226789832115173, -0.33199840784072876, -0.4652585983276367, -0.35025402903556824, -0.5182135105133057, -0.38067135214805603, -0.5862522721290588],
    [-0.3683483600616455, -0.1426466703414917, -0.36251410841941833, -0.03643600642681122, -0.3589901626110077, -0.023647502064704895, -0.38708069920539856, 0.04760083928704262, -0.596540093421936, -0.09565301984548569],
    [-0.6091448664665222, -0.022171584889292717, -0.41277799010276794, -0.07084091007709503, -0.1628953516483307, -0.02078912779688835, -0.039060819894075394, 0.03470290079712868, 0.06207737326622009, 0.11700654774904251],
    [-0.038733553141355515, 0.27525028586387634, -0.0738135352730751, 0.6209093332290649, -0.09626114368438721, 0.8247092366218567, -0.3202475309371948, 0.6964666843414307, -0.3809564411640167, 0.5488146543502808],
    [-0.256921648979187, 0.40036576986312866, -0.2769629657268524, 0.12940244376659393, -0.22827576100826263, -0.024218589067459106, -0.2669380009174347, -0.10096794366836548, -0.21712836623191833, -0.0015021903673186898],
]


def three_js_bytes() -> bytes:
    with open(THREE, "rb") as fh:
        return fh.read()


ACTION_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>action chunk 5×10 三视图</title>
<style>
  :root{--bg:#fff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);overflow:hidden;
    font:13px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
  #top{display:flex;align-items:baseline;gap:12px;padding:8px 14px 6px;border-bottom:1px solid var(--line)}
  #top b{font-size:15px}
  #meta{color:var(--dim);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ctrl{display:flex;align-items:center;gap:14px;padding:6px 14px;border-bottom:1px solid var(--line);font-size:12px}
  #ctrl label{color:var(--dim)}
  #ctrl input[type=range]{width:100px;vertical-align:middle;accent-color:var(--acc)}
  button{background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px}
  button:hover{border-color:var(--acc);color:var(--acc)}
  button.on{border-color:var(--acc);color:var(--acc);background:#ddf4ff}
  #views{position:absolute;top:88px;left:0;right:0;bottom:150px;overflow:hidden;background:#fff}
  #views canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none}
  .hline{position:absolute;top:50%;left:0;right:0;height:1px;background:var(--line);pointer-events:none}
  .lbl{position:absolute;color:var(--dim);font-size:11px;background:rgba(255,255,255,.88);padding:2px 6px;border-radius:4px;pointer-events:none}
  #tbl{position:absolute;left:0;right:0;bottom:0;height:150px;border-top:1px solid var(--line);
       padding:6px 14px;overflow:auto;font:11px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;color:#24292f;background:#fbfcfd}
  #tbl table{border-collapse:collapse}
  #tbl td,#tbl th{padding:1px 6px;text-align:right;border-bottom:1px solid #eef1f4}
  #tbl th{color:#57606a;font-weight:500;text-align:right}
  #tbl .neg{color:#0969da}
  #tbl .pos{color:#cf222e}
  #hv{position:absolute;right:14px;bottom:156px;color:var(--acc);font:12px ui-monospace,monospace}
</style></head><body>
<div id="top"><b>action chunk 5×10</b><span id="meta">—</span></div>
<div id="ctrl">
  <span><label>厚向</label><input id="zs" type="range" min="1" max="40" value="8"></span>
  <button id="rot" class="on">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
</div>
<div id="views">
  <div class="lbl" style="left:10px;top:6px">主视图 · 正视(步 × 维)</div>
  <div class="lbl" style="left:calc(50% + 10px);top:6px">左视图 · 侧视(维 × 值)</div>
  <div class="lbl" style="left:10px;top:calc(50% + 6px)">俯视图 · 俯视(步 × 维)</div>
  <div class="lbl" style="left:calc(50% + 10px);top:calc(50% + 6px)">轴视图 · 等轴测(拖动旋转)</div>
  <div class="vline"></div><div class="hline"></div>
</div>
<div id="hv">悬停取数(轴视图)</div>
<div id="tbl"></div>
<script type="module">
import * as THREE from './three.module.js';

const CHUNK = __CHUNK__;
const S = CHUNK.length;                 // 5 步
const D = CHUNK[0].length;              // 10 维
const GAP = 1.35;

/* ── 渲染器 ── */
const renderer = new THREE.WebGLRenderer({antialias: true, powerPreference: 'high-performance',
                                          preserveDrawingBuffer: true});
renderer.setPixelRatio(2);
renderer.setClearColor(0xffffff, 1);
renderer.setScissorTest(true);
document.getElementById('views').appendChild(renderer.domElement);

/* ── 场景: 每个数值一个 1mm 方块, z = 数值 × zScale ── */
const scene = new THREE.Scene();
const N = S * D;
const geo = new THREE.BoxGeometry(0.82, 0.82, 0.82);
const mesh = new THREE.InstancedMesh(geo, new THREE.MeshBasicMaterial({}), N);
mesh.frustumCulled = false;
scene.add(mesh);

const dummy = new THREE.Object3D(), col = new THREE.Color();
const VMAX = Math.max(...CHUNK.flat().map(Math.abs)) || 1;
let zScale = 8;

function place() {
  let k = 0;
  for (let s = 0; s < S; s++) for (let d = 0; d < D; d++) {
    dummy.position.set((d - (D - 1) / 2) * GAP, ((S - 1) / 2 - s) * GAP, CHUNK[s][d] * zScale);
    dummy.updateMatrix(); mesh.setMatrixAt(k++, dummy.matrix);
  }
  mesh.instanceMatrix.needsUpdate = true;
}
function paint() {
  let k = 0;
  for (let s = 0; s < S; s++) for (let d = 0; d < D; d++) {
    const v = CHUNK[s][d], a = Math.abs(v) / VMAX;
    if (Math.abs(v) < 1e-6) col.setHSL(0, 0, 0.55);                    // 零 = 灰
    else col.setHSL(v > 0 ? 0.0 : 0.60, 0.78, 0.34 + 0.30 * a);        // 正 = 红, 负 = 蓝

    mesh.setColorAt(k++, col);
  }
  mesh.instanceColor.needsUpdate = true;
}

/* ── 四相机 ── */
const camF = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
const camS = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
const camT = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
const camI = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
let yaw = Math.PI / 4, pitch = 0.6, dist = 400;
let zoomF = 1, zoomS = 1, zoomT = 1, zoomI = 1;

function fit(cam, aspect, half, zoom, byWidth) {
  let hw, hh;
  if (byWidth) { hw = half / zoom; hh = half / aspect / zoom; }
  else         { hh = half / zoom; hw = half * aspect / zoom; }
  cam.left = -hw; cam.right = hw; cam.top = hh; cam.bottom = -hh;
  cam.updateProjectionMatrix();
}

function placeCams(w, h) {
  const aspect = (w / 2) / (h / 2);
  // 三视图统一比例尺: 同一个半高 (世界单位), 各视图每像素对应的 mm 一致
  const SH = 9.8;
  camF.position.set(0, 0, dist); camF.up.set(0, 1, 0); camF.lookAt(0, 0, 0);
  fit(camF, aspect, SH, zoomF, false);
  camS.position.set(-dist, 0, 0); camS.up.set(0, 1, 0); camS.lookAt(0, 0, 0);
  fit(camS, aspect, SH, zoomS, false);
  camT.position.set(0, dist, 0); camT.up.set(0, 0, -1); camT.lookAt(0, 0, 0);
  fit(camT, aspect, SH, zoomT, false);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  camI.position.set(dist * cp * Math.cos(yaw), dist * sp, dist * cp * Math.sin(yaw));
  camI.up.set(0, 1, 0); camI.lookAt(0, 0, 0);
  fit(camI, aspect, SH * 1.15, zoomI, false);
}

/* ── 交互 ── */
const dom = renderer.domElement;
let drag = null;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2();
function local(ev) { const r = dom.getBoundingClientRect(); return {x: ev.clientX - r.left, y: ev.clientY - r.top, w: r.width, h: r.height}; }
function cellOf(q) { return (q.x < q.w / 2 ? 0 : 1) + (q.y < q.h / 2 ? 0 : 2); }

dom.addEventListener('pointerdown', e => { drag = {x: e.clientX, y: e.clientY, yaw, pitch, cell: cellOf(local(e))}; dom.setPointerCapture(e.pointerId); });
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
  if (c === 0) zoomF = set(zoomF * k); else if (c === 1) zoomS = set(zoomS * k);
  else if (c === 2) zoomT = set(zoomT * k); else zoomI = set(zoomI * k);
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
  const i = hit.instanceId, s = Math.floor(i / D), d = i % D;
  el.textContent = `step=${s} dim=${d} v=${CHUNK[s][d].toFixed(3)}`;
}

/* ── 控件 ── */
let rotate = true;
document.getElementById('zs').oninput = e => { zScale = +e.target.value; place(); metaLine(); };
document.getElementById('rot').onclick = e => { rotate = !rotate; e.target.classList.toggle('on', rotate); };
document.getElementById('reset').onclick = () => { yaw = Math.PI / 4; pitch = 0.6; zoomF = zoomS = zoomT = zoomI = 1; placeCams(dom.clientWidth, dom.clientHeight); };
document.getElementById('shot').onclick = () => { const a = document.createElement('a'); a.download = 'action_chunk_5x10.png'; a.href = renderer.domElement.toDataURL('image/png'); a.click(); };

const GEN = new Date().toLocaleString('zh-CN');
function metaLine() {
  document.getElementById('meta').textContent =
    `真实前向输出(pusht 权重 · 合成输入) · 形状 [5,10] · 输入历史 action [1,3,10] 全零 · 生成 ${GEN} · 厚向视觉 ×${zScale}(数值即 z, 单位 mm)`;
}

/* ── 数值表(可复制) ── */
(function table() {
  let h = '<table><tr><th>step</th>';
  for (let d = 0; d < D; d++) h += `<th>d${d}</th>`;
  h += '</tr>';
  for (let s = 0; s < S; s++) {
    h += `<tr><th>${s}</th>`;
    for (let d = 0; d < D; d++) {
      const v = CHUNK[s][d];
      h += `<td class="${v < 0 ? 'neg' : 'pos'}">${v.toFixed(3)}</td>`;
    }
    h += '</tr>';
  }
  h += '</table>';
  document.getElementById('tbl').innerHTML = h;
})();

function resize() {
  const r = document.getElementById('views').getBoundingClientRect();
  const w = Math.max(2, Math.floor(r.width)), h = Math.max(2, Math.floor(r.height));
  renderer.setSize(w, h, false);
  placeCams(w, h);
}
new ResizeObserver(resize).observe(document.getElementById('views'));

let t0 = performance.now(), _ld = 0;
function loop() {
  const now = performance.now(), dt = (now - t0) / 1000; t0 = now;
  if (rotate && !drag) { yaw += dt * 0.35; placeCams(dom.clientWidth, dom.clientHeight); }
  if (document.hidden) { requestAnimationFrame(loop); return; }
  if (now - _ld < 1000 / 20 - 1) { requestAnimationFrame(loop); return; }   /* 限帧 20fps */
  _ld = now;
  const w = dom.clientWidth, h = dom.clientHeight, qw = Math.floor(w / 2), qh = Math.floor(h / 2);
  for (const [x, y, cam] of [[0, qh, camF], [qw, qh, camS], [0, 0, camT], [qw, 0, camI]]) {
    renderer.setViewport(x, y, qw, qh); renderer.setScissor(x, y, qw, qh);
    renderer.render(scene, cam);
  }
  requestAnimationFrame(loop);
}

window.__T = {renderer, mesh, scene, get state(){ return {yaw, pitch, zScale, S, D, N}; }};
renderer.setClearColor(0xffffff, 1);
place(); paint(); metaLine(); resize(); loop();
</script>
</body></html>
"""

ACTION_HTML = ACTION_HTML.replace("__CHUNK__", repr(CHUNK).replace(" ", ""))

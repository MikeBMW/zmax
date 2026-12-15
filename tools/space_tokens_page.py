# -*- coding: utf-8 -*-
"""last_hidden_state 张量 [1,257,192] 三视图 (8888 /space/tensor/tokens)

数据真源: /home/ubuntu/zmax/zmax_data/ss_live/tensor_tokens.json
  = 同一次真实前向的 ViTModel 输出 last_hidden_state [1,257,192]:
    t=0 是 CLS, t=1..256 是 16x16 patch token(行优先, t = 1 + i*16 + j)
  输入 = pusht 评测视频 agent 面板 220x220 帧 -> 224x224 -> ImageNet 标准化

轴向: X = patch 列 j(16) · Y = patch 行 i(16, 上=0) · Z = 维度 d(192, 前=0)
CLS(t=0) 单独画成左侧一列金色方块(192 个), 不进 16x16 网格
颜色: 正=红 / 负=蓝 / ≈0=灰, 亮度 ∝ |v|/p99
四个视图: 主视图(沿维度轴看 = 16x16 patch 网格) · 左视图(维度×行) · 俯视图(维度×列) · 轴视图
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
THREE = os.path.join(HERE, "three.module.js")
DATA = "/home/ubuntu/zmax/zmax_data/ss_live/tensor_tokens.json"


def three_js_bytes() -> bytes:
    with open(THREE, "rb") as fh:
        return fh.read()


def data_bytes() -> bytes:
    with open(DATA, "rb") as fh:
        return fh.read()


TOKENS_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>last_hidden_state [1,257,192] 三视图</title>
<style>
  :root{--bg:#fff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);overflow:hidden;
    font:13px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
  #top{display:flex;align-items:baseline;gap:12px;padding:8px 14px 6px;border-bottom:1px solid var(--line)}
  #top b{font-size:15px;white-space:nowrap}
  #meta{color:var(--dim);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ctrl{display:flex;align-items:center;gap:12px;padding:6px 14px;border-bottom:1px solid var(--line);font-size:12px;flex-wrap:wrap}
  #ctrl label{color:var(--dim)}
  #ctrl input[type=range]{width:96px;vertical-align:middle;accent-color:var(--acc)}
  button{background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px}
  button:hover{border-color:var(--acc);color:var(--acc)}
  button.on{border-color:var(--acc);color:var(--acc);background:#ddf4ff}
  #views{position:absolute;top:92px;left:0;right:0;bottom:196px;overflow:hidden;background:#fff}
  #views canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none}
  .hline{position:absolute;top:50%;left:0;right:0;height:1px;background:var(--line);pointer-events:none}
  .lbl{position:absolute;color:var(--dim);font-size:11px;background:rgba(255,255,255,.9);padding:2px 6px;border-radius:4px;pointer-events:none;z-index:3}
  #hv{position:absolute;right:12px;top:96px;color:var(--acc);font:12px ui-monospace,monospace;background:rgba(255,255,255,.92);padding:3px 8px;border-radius:5px;border:1px solid var(--line)}
  #lg{position:absolute;left:14px;top:96px;background:rgba(255,255,255,.92);border:1px solid var(--line);border-radius:6px;padding:6px 8px;font-size:11px;color:var(--dim);pointer-events:none}
  #lg i{display:block;width:132px;height:9px;border-radius:2px;margin:3px 0;
        background:linear-gradient(to right,#1a5fd0,#8fb4ea,#d0d0d0,#ef8f8f,#cf222e)}
  #tbl{position:absolute;left:0;right:0;bottom:0;height:196px;border-top:1px solid var(--line);
       padding:6px 14px;overflow:auto;font:11px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace;background:#fbfcfd}
  #tbl table{border-collapse:collapse}
  #tbl td,#tbl th{padding:0 5px;text-align:right}
  #tbl th{color:#57606a;font-weight:500}
  #tbl .neg{color:#0969da}#tbl .pos{color:#cf222e}
  #tbl .sel{outline:2px solid #0969da;outline-offset:-2px}
  #tblhead{color:#57606a;font:12px -apple-system,"Segoe UI","Noto Sans SC",sans-serif;margin-bottom:4px}
</style></head><body>
<div id="top"><b>last_hidden_state · [1,257,192]</b><span id="meta">加载中…</span></div>
<div id="ctrl">
  <span><label>维度 d</label><input id="cs" type="range" min="0" max="191" value="0"><span id="cv" style="color:#57606a">0</span></span>
  <span><label>维度轴压缩 ×</label><input id="ks" type="range" min="10" max="100" value="25"><span id="kv" style="color:#57606a">0.25</span></span>
  <button id="iso1">只看该维度</button>
  <button id="lock">比例锁 1:1</button>
  <button id="rot" class="on">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="tsv">复制本维度 TSV</button>
  <button id="shot">导出 PNG</button>
  <span style="color:#57606a">拖动=旋转轴视图 · 滚轮=各自缩放 · 点视图=选通道</span>
</div>
<div id="views">
  <div class="lbl" style="left:10px;top:6px">主视图 · 沿维度轴看（16×16 patch token 网格，d=0 在前）</div>
  <div class="lbl" style="left:calc(50% + 10px);top:6px">左视图 · 维度 d（192，横）× patch 行 i（16，竖）</div>
  <div class="lbl" style="left:10px;top:calc(50% + 6px)">俯视图 · 维度 d（192，横）× patch 列 j（16，竖）</div>
  <div class="lbl" style="left:calc(50% + 10px);top:calc(50% + 6px)">轴视图 · 等轴测（拖动旋转）</div>
  <div class="vline"></div><div class="hline"></div>
</div>
<div id="lg"><span id="lgv">|v| ≤ —</span><i></i><span>负 ← → 正（亮度 ∝ 幅值）</span></div>
<div id="hv">悬停取数</div>
<div id="tbl"><div id="tblhead">通道 0 的 16×16 数值表</div></div>
<script type="module">
import * as THREE from './three.module.js';

const J = 16, I = 16, C = 192, GAP = 1.0, CUBE = 0.80;
const N = C * I * J + C;        // 256 个 patch token + 192 个 CLS 方块
let D = null;                       // D[t][d]: t=0 CLS, t=1..256 = 1+i*16+j

const renderer = new THREE.WebGLRenderer({antialias: true, powerPreference: 'high-performance',
                                          preserveDrawingBuffer: true});
renderer.setPixelRatio(2);
renderer.setClearColor(0xffffff, 1);
renderer.setScissorTest(true);
document.getElementById('views').appendChild(renderer.domElement);

const scene = new THREE.Scene();
const geo = new THREE.BoxGeometry(CUBE, CUBE, CUBE);
const mat = new THREE.MeshBasicMaterial({});
const mesh = new THREE.InstancedMesh(geo, mat, N);
mesh.frustumCulled = false;
scene.add(mesh);

const dummy = new THREE.Object3D(), col = new THREE.Color();

function idx(c, i, j) { return (c * I + i) * J + j; }
const CLS_X = -(J / 2) * GAP - 1.2;             // CLS 那一列: 网格左上方之外(三视图里都不被遮挡)
const CLS_Y = (I - 1) / 2 * GAP + 1.5;
function valAt(d, i, j) { return D ? D[1 + i * J + j][d] : 0; }   // 该维度的 patch token 值
function clsAt(d) { return D ? D[0][d] : 0; }
function posOf(c, i, j) { return [(j - (J - 1) / 2) * GAP, ((I - 1) / 2 - i) * GAP, chanZ(c)]; }

let VM = 1;                          // 色标满量程 = |v| 的 p99
let onlyC = -1;                      // ≥0 只看该维度
let selC = 0;
let K = 0.25;                        // 通道轴视觉压缩(192 层真的 12:1, 压到 3:1 才看得清; 几何示意, 页面标注)

function chanZ(c) { return ((C - 1) / 2 - c) * K; }

function build() {
  let k = 0;
  const sz = Math.max(0.02, Math.min(1, K));      // 压缩后沿通道轴的薄片厚度
  for (let c = 0; c < C; c++) for (let i = 0; i < I; i++) for (let j = 0; j < J; j++) {
    const p = posOf(c, i, j);
    dummy.position.set(p[0], p[1], p[2]);
    const show = (onlyC < 0 || c === onlyC);
    dummy.scale.set(show ? 1 : 1e-4, show ? 1 : 1e-4, show ? sz : 1e-4);
    dummy.updateMatrix(); mesh.setMatrixAt(k, dummy.matrix);
    const v = valAt(c, i, j);
    const t = Math.min(1, Math.abs(v) / VM);
    if (Math.abs(v) < 1e-6) col.setHSL(0, 0, 0.62);
    else col.setHSL(v > 0 ? 0.0 : 0.60, 0.80, 0.34 + 0.28 * t);
    mesh.setColorAt(k, col);
    k++;
  }
  // CLS(t=0): 网格左侧一整列, 每个维度一个金色方块
  for (let c = 0; c < C; c++) {
    dummy.position.set(CLS_X, CLS_Y, chanZ(c));
    const show = (onlyC < 0 || c === onlyC);
    dummy.scale.set(show ? 1 : 1e-4, show ? 1 : 1e-4, show ? sz : 1e-4);
    dummy.updateMatrix(); mesh.setMatrixAt(k, dummy.matrix);
    const v = clsAt(c), t = Math.min(1, Math.abs(v) / VM);
    col.setHSL(0.11, 0.85, 0.30 + 0.30 * t);
    mesh.setColorAt(k, col);
    k++;
  }
  mesh.instanceMatrix.needsUpdate = true;
  if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
}

/* ── 四相机 ── */
const camF = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
const camS = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
const camT = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
const camI = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
let yaw = Math.PI / 4, pitch = 0.5, dist = 400;
let zoomF = 1, zoomS = 1, zoomT = 1, zoomI = 1;
let lockScale = false;

// 各视图内容半宽/半高(世界单位): 主视 16x16 · 左视 通道192 x 行16 · 俯视 列16 x 通道192
function ext(k) {
  const base = (C - 1) / 2 * K + 0.6;      // 通道轴半长(已压缩)
  return [[10.6, 10.6], [base, 10.6], [base, 10.6]][k];   // 留出 CLS 那一角
}

function halfFor(k, aspect) {        // contain: 两边都装下
  const e = ext(k), hw0 = e[0], hh0 = e[1];
  const hh = Math.max(hh0, hw0 / aspect) * 1.04;
  return hh;
}

function placeCams(w, h) {
  const aspect = (w / 2) / (h / 2);
  let hs = [halfFor(0, aspect), halfFor(1, aspect), halfFor(2, aspect)];
  if (lockScale) { const M = Math.max(...hs); hs = [M, M, M]; }   // 统一比例尺

  camF.position.set(0, 0, dist); camF.up.set(0, 1, 0); camF.lookAt(0, 0, 0);
  fit(camF, aspect, hs[0], zoomF);
  camS.position.set(-dist, 0, 0); camS.up.set(0, 1, 0); camS.lookAt(0, 0, 0);
  fit(camS, aspect, hs[1], zoomS);
  camT.position.set(0, dist, 0); camT.up.set(1, 0, 0); camT.lookAt(0, 0, 0);
  fit(camT, aspect, hs[2], zoomT);

  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  camI.position.set(dist * cp * Math.cos(yaw), dist * sp, dist * cp * Math.sin(yaw));
  camI.up.set(0, 1, 0); camI.lookAt(0, 0, 0);
  fit(camI, aspect, Math.max(...hs) * 1.05, zoomI);
}

function fit(cam, aspect, hh, zoom) {
  hh = hh / zoom;
  cam.top = hh; cam.bottom = -hh; cam.right = hh * aspect; cam.left = -hh * aspect;
  cam.updateProjectionMatrix();
}

/* ── 交互: 轴视图拖动旋转 / 滚轮各自缩放 / 悬停取数 / 点击选通道 ── */
const dom = renderer.domElement;
let drag = null;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2();
const planeF = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);    // z = +95.5K (c=0, 离相机最近)
const planeS = new THREE.Plane(new THREE.Vector3(1, 0, 0), ((J - 1) / 2) * GAP);
const planeT = new THREE.Plane(new THREE.Vector3(0, 1, 0), -((I - 1) / 2) * GAP);
function syncPlanes() { planeF.constant = -((C - 1) / 2) * K; }

function local(ev) { const r = dom.getBoundingClientRect(); return {x: ev.clientX - r.left, y: ev.clientY - r.top, w: r.width, h: r.height}; }
function cellOf(q) { return (q.x < q.w / 2 ? 0 : 1) + (q.y < q.h / 2 ? 0 : 2); }   // 0=左上主视 1=右上左视 2=左下俯视 3=右下轴视
function ndc(q) { const hw = q.w / 2, hh = q.h / 2, ox = (cellOf(q) % 2) * hw, oy = Math.floor(cellOf(q) / 2) * hh;
  return [(q.x - ox) / hw * 2 - 1, -((q.y - oy) / hh * 2 - 1)]; }

function pick(q) {
  const cell = cellOf(q); if (cell === 3) return null;
  const n = ndc(q);
  pv.set(n[0], n[1]);
  ray.setFromCamera(pv, cell === 0 ? camF : cell === 1 ? camS : camT);
  const pt = new THREE.Vector3();
  const plane = cell === 0 ? planeF : cell === 1 ? planeS : planeT;
  if (!ray.ray.intersectPlane(plane, pt)) return null;
  if (Math.abs(pt.z) > ((C - 1) / 2 + 0.3) * K) return null;
  const c = Math.round((C - 1) / 2 - pt.z / K);
  if (c < 0 || c >= C) return null;
  if (Math.abs(pt.x - CLS_X) < 0.55 && Math.abs(pt.y - CLS_Y) < 0.7) return {c, cls: true, i: null, j: null, v: clsAt(c), cell};
  if (Math.abs(pt.x) > (J / 2 + 0.3) * GAP || Math.abs(pt.y) > (I / 2 + 0.3) * GAP) return null;
  const j = Math.round(pt.x / GAP + (J - 1) / 2);
  const i = Math.round((I - 1) / 2 - pt.y / GAP);
  if (j < 0 || j >= J || i < 0 || i >= I) return null;
  return {c, i, j, v: valAt(c, i, j), cell};
}

dom.addEventListener('pointerdown', e => {
  drag = {x: e.clientX, y: e.clientY, yaw, pitch, cell: cellOf(local(e))};
  dom.setPointerCapture(e.pointerId);
});
dom.addEventListener('pointermove', e => {
  const q = local(e);
  if (drag) {
    if (drag.cell !== 3) return;
    yaw = drag.yaw - (e.clientX - drag.x) * 0.008;
    pitch = Math.max(-1.25, Math.min(1.35, drag.pitch + (e.clientY - drag.y) * 0.006));
    placeCams(dom.clientWidth, dom.clientHeight);
    return;
  }
  const p = pick(q), el = document.getElementById('hv');
  if (!p) { el.textContent = '悬停取数'; return; }
  const near = p.cls ? `CLS (t=0) d=${p.c}`
             : `t=${1 + p.i * J + p.j} (i=${p.i} j=${p.j}) d=${p.c}`;
  el.textContent = `${near}  v=${p.v.toFixed(3)}`;
  if (!p.cls) hlCell(p.i, p.j);
});
dom.addEventListener('pointerup', e => {
  const wasDrag = drag ? drag.cell : -1;
  if (drag && wasDrag === 3 && Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) < 3) {
    /* 轴视图轻点: 不选通道 */
  }
  drag = null;
  const p = pick(local(e));
  if (p && p.cell !== 3) { selC = p.c; document.getElementById('cs').value = p.c; onChannel(); }
});
dom.addEventListener('pointerleave', () => { drag = null; });
dom.addEventListener('wheel', e => {
  e.preventDefault();
  const k = e.deltaY > 0 ? 0.9 : 1.1, c = cellOf(local(e));
  const set = v => Math.max(0.2, Math.min(24, v));
  if (c === 0) zoomF = set(zoomF * k); else if (c === 1) zoomS = set(zoomS * k);
  else if (c === 2) zoomT = set(zoomT * k); else zoomI = set(zoomI * k);
  placeCams(dom.clientWidth, dom.clientHeight);
}, {passive: false});

/* ── 控件 ── */
let rotate = true;
function onChannel() {
  selC = +document.getElementById('cs').value;
  document.getElementById('cv').textContent = selC;
  if (onlyC >= 0) { onlyC = selC; build(); }
  drawTable();
}
document.getElementById('cs').oninput = onChannel;
document.getElementById('ks').oninput = e => {
  K = +e.target.value / 100;
  document.getElementById('kv').textContent = K.toFixed(2);
  syncPlanes(); build(); placeCams(dom.clientWidth, dom.clientHeight); metaLine();
};
document.getElementById('iso1').onclick = e => {
  onlyC = (onlyC >= 0) ? -1 : selC;
  e.target.classList.toggle('on', onlyC >= 0);
  e.target.textContent = onlyC >= 0 ? '显示全部 192 层' : '只看该维度';
  build();
};
document.getElementById('lock').onclick = e => {
  lockScale = !lockScale; e.target.classList.toggle('on', lockScale);
  placeCams(dom.clientWidth, dom.clientHeight);
};
document.getElementById('rot').onclick = e => { rotate = !rotate; e.target.classList.toggle('on', rotate); };
document.getElementById('reset').onclick = () => {
  yaw = Math.PI / 4; pitch = 0.5; zoomF = zoomS = zoomT = zoomI = 1;
  placeCams(dom.clientWidth, dom.clientHeight);
};
document.getElementById('tsv').onclick = e => {
  if (!D) return;
  let t = 't\ti\tj\td\tv\n';
  t += `0\t-\t-\t${selC}\t${clsAt(selC).toFixed(4)}\n`;
  for (let i = 0; i < I; i++) for (let j = 0; j < J; j++) t += `${1 + i * J + j}\t${i}\t${j}\t${selC}\t${valAt(selC, i, j).toFixed(4)}\n`;
  const done = () => { e.target.textContent = '✅ 已复制 ' + (I * J + 1) + ' 格'; setTimeout(() => e.target.textContent = '复制本维度 TSV', 1600); };
  const fallback = () => {
    const ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta);
    ta.select(); try { document.execCommand('copy'); done(); } catch (err) { alert('复制失败: ' + err.message); }
    ta.remove();
  };
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done, fallback);
  else fallback();
};
document.getElementById('shot').onclick = () => {
  const a = document.createElement('a');
  a.download = 'patch_embeddings_192x16x16.png';
  a.href = renderer.domElement.toDataURL('image/png'); a.click();
};

/* ── 数值表 (可复制 TSV) ── */
let hl = null;
function hlCell(i, j) { if (hl && hl.i === i && hl.j === j) return; hl = {i, j}; markTable(); }
function markTable() {
  const t = document.getElementById('tb');
  if (!t || !hl) return;
  for (const el of t.querySelectorAll('td.sel')) el.classList.remove('sel');
  const el = t.querySelector(`td[data-i="${hl.i}"][data-j="${hl.j}"]`);
  if (el) el.classList.add('sel');
}
function drawTable() {
  const host = document.getElementById('tbl');
  document.getElementById('tblhead').textContent =
    `维度 d=${selC}：下面 16×16 是 patch token（t=1..256），另有 CLS（t=0）= ${clsAt(selC).toFixed(3)}；` +
    `可框选复制，或点上方「复制本维度 TSV」导出 257 行`;
  let h = '<table id="tb"><tr><th></th>';
  for (let j = 0; j < J; j++) h += `<th>j${j}</th>`;
  h += '</tr>';
  for (let i = 0; i < I; i++) {
    h += `<tr><th>i${i}</th>`;
    for (let j = 0; j < J; j++) {
      const v = valAt(selC, i, j);
      h += `<td data-i="${i}" data-j="${j}" class="${v < 0 ? 'neg' : 'pos'}">${v.toFixed(2)}</td>`;
    }
    h += '</tr>';
  }
  const keep = document.getElementById('tblhead');
  host.innerHTML = '';
  host.appendChild(keep);
  const box = document.createElement('div'); box.style.overflow = 'auto'; box.style.maxHeight = '150px';
  box.innerHTML = h; host.appendChild(box);
  hl = null;
}

/* ── 取回真实数据 ── */
let META = null;
async function load() {
  const r = await fetch('tokens.json', {cache: 'no-store'});
  if (!r.ok) throw new Error('HTTP ' + r.status);
  META = await r.json();
  D = META.data;
  // 色标满量程取 |v| 的 99 分位
  const all = D.flat().map(Math.abs).sort((a, b) => a - b);
  VM = all[Math.floor(all.length * 0.99)] || 1;
  document.getElementById('lgv').textContent = `|v| ≤ ${VM.toFixed(2)}（p99）`;
  build(); drawTable(); syncPlanes();
  metaLine();
}

function metaLine() {
  if (!META) return;
  const s = META.stats;
  const el = document.getElementById('meta');
  el.textContent =
    `${META.name} · 运行时张量 ${JSON.stringify(META.tensor_shape)} = 逻辑 ${JSON.stringify(META.shape)} · ` +
    `min ${s.min.toFixed(2)} max ${s.max.toFixed(2)} mean ${s.mean.toFixed(3)} std ${s.std.toFixed(2)} ` +
    `正占 ${(s.pos_frac * 100).toFixed(1)}% · 维度轴视觉压缩 ×${K}(192 层真实比例 12:1, 仅示意) · ` +
    `权重 ${META.weights} · 输入 ${META.input} · 生成 ${META.generated}`;
  el.title = el.textContent;      // 截断后悬停可看全文
}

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

window.__P = {
  get ready() { return !!D; },
  get state() { return {N, J, I, C, VM, onlyC, selC, lockScale, stats: META && META.stats}; },
  stats() { const g = renderer.info.render; return {calls: g.calls, triangles: g.triangles}; },
  cellOf, pick: (x, y) => pick({x, y, w: dom.clientWidth, h: dom.clientHeight}),
  setChannel(c) { selC = c; document.getElementById('cs').value = c; onChannel(); }
};

build(); syncPlanes(); resize(); loop();
load().catch(e => {
  document.getElementById('meta').textContent = '数据加载失败: ' + e.message + '（检查 /space/tensor/tokens.json）';
});
</script>
</body></html>
"""

TOKENS_HTML_BYTES = None


def page_bytes() -> bytes:
    global TOKENS_HTML_BYTES
    if TOKENS_HTML_BYTES is None:
        TOKENS_HTML_BYTES = TOKENS_HTML.encode("utf-8")
    return TOKENS_HTML_BYTES

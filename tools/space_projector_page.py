# -*- coding: utf-8 -*-
"""projector 漏斗 192→2048→192 · 三视图 (8888 /space/tensor/projector)

数据真源: /home/ubuntu/zmax/zmax_data/ss_live/tensor_projector.json
  = pusht encoder(第5层后) 的 CLS → 投影头 module.MLP 的逐层真实向量:
    pixels_emb[192] → fc1[2048] → BN[2048] → GELU[2048] → emb[192]

物件: X = 特征维序号(宽度即维数, 所以是漏斗), Y = 阶段, Z = 该维的真实数值(有符号)
  主视  = 漏斗轮廓(192 → 2048 → 2048 → 2048 → 192)
  左视  = 每个阶段的数值包络(正负分色)
  俯视  = 特征维上的数值剖面
  轴视  = 立体, 可拖动
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
THREE = os.path.join(HERE, "three.module.js")
DATA = "/home/ubuntu/zmax/zmax_data/ss_live/tensor_projector.json"


def three_js_bytes() -> bytes:
    with open(THREE, "rb") as fh:
        return fh.read()


def data_bytes() -> bytes:
    with open(DATA, "rb") as fh:
        return fh.read()


PROJ_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>projector 192→2048→192 · 三视图</title>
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
  #main{position:absolute;top:92px;left:0;right:314px;bottom:214px;overflow:hidden;background:#fff}
  #main canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none}
  .hline{position:absolute;top:50%;left:0;right:0;height:1px;background:var(--line);pointer-events:none}
  .lbl{position:absolute;color:var(--dim);font-size:11px;background:rgba(255,255,255,.9);padding:1px 6px;border-radius:4px;pointer-events:none;z-index:3}
  #hv{position:absolute;left:14px;bottom:220px;color:var(--acc);font:12px ui-monospace,monospace;
      background:rgba(255,255,255,.94);padding:3px 8px;border-radius:5px;border:1px solid var(--line);z-index:4}
  #side{position:absolute;top:92px;right:0;width:314px;bottom:214px;border-left:1px solid var(--line);
        padding:8px 10px;overflow:auto;background:#fbfcfd}
  #side h4{margin:6px 0 4px;font-size:11.5px;color:var(--dim);font-weight:600}
  #side canvas{width:100%;display:block;border:1px solid var(--line);border-radius:4px;background:#fff}
  #side .hint{font-size:10.5px;color:var(--dim);margin:2px 0 8px;line-height:1.35}
  #bot{position:absolute;left:0;right:0;bottom:0;height:214px;border-top:1px solid var(--line);
       padding:6px 14px;overflow:auto;background:#fbfcfd;font:11.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace}
  #bot table{border-collapse:collapse;min-width:900px}
  #bot th,#bot td{padding:1px 9px;text-align:right;border-bottom:1px solid #eef1f4;white-space:nowrap}
  #bot th{color:#57606a;font-weight:500}
  #bot td.l,#bot th.l{text-align:left}
  #kpi{color:#57606a;font:11.5px/1.5 -apple-system,"Segoe UI","Noto Sans SC",sans-serif}
</style></head><body>
<div id="top"><b>projector 漏斗 · 192 → 2048 → 192</b><span id="meta">加载中…</span></div>
<div id="ctrl">
  <span><label>值轴 ×</label><input id="zs" type="range" min="20" max="300" value="100"><span id="zv" style="color:#57606a">1.00</span></span>
  <span id="stg" style="display:flex;gap:4px"></span>
  <button id="lock" class="on">比例锁 1:1</button>
  <button id="rot" class="on">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
  <span style="color:#57606a">拖动轴视图=旋转 · 滚轮=该格缩放 · 悬停=读 (阶段, 维度, 值)</span>
</div>
<div id="main">
  <div class="vline"></div><div class="hline"></div>
  <div class="lbl" style="left:8px;top:4px">主视 · 漏斗轮廓（X=特征维，Y=阶段；宽度=维数）</div>
  <div class="lbl" style="left:calc(50% + 8px);top:4px">左视 · 数值包络（横=值 ±，纵=阶段）</div>
  <div class="lbl" style="left:8px;top:calc(50% + 2px)">俯视 · 最近一层数值剖面（横=值 ±，纵=特征维；上方阶段按钮可切层）</div>
  <div class="lbl" style="left:calc(50% + 8px);top:calc(50% + 2px)">轴视 · 拖动旋转</div>
</div>
<div id="hv">悬停取数</div>
<div id="side">
  <h4>BN / GELU 前后分布（同一 bin 网格 −4..4）</h4>
  <canvas id="hist" height="140"></canvas>
  <div class="hint"><b>fc1</b> 2048 维、std 1.17 → <b>BN</b> 归一化后 std 0.75、范围收到 −2.84..1.61 → <b>GELU</b> 把负的那 74.4% 压到≈0，只剩正半轴（|act| 0.934 → 0.172）。</div>
  <h4>投影前后 192 维散点（点 = 同一维）</h4>
  <canvas id="scat" height="200"></canvas>
  <div class="hint">横= pixels_emb 那一维，纵= emb 同一维。若有恒等/线性关系，点会排在一条斜线上；实际是一团乱云 ⇒ <b>cos = 0.115</b>，85/192 维符号翻转：投影把特征重写到了另一块空间，不能当恒等用。</div>
</div>
<div id="bot"><div id="kpi">加载中…</div></div>
<script>
window.addEventListener('error', e => console.error('JSERR', e.message, '|', e.filename + ':' + e.lineno, '|', e.error && e.error.stack));
window.addEventListener('unhandledrejection', e => console.error('JSREJ', String(e.reason && e.reason.stack || e.reason)));
</script>
<script type="module">
import * as THREE from './three.module.js';

let M = null, V = null, S = 0, only = -1;   // only>=0: 只看这一层
const PITCH = 0.26, SP = 64, ZS0 = 22;
let ZS = ZS0, VM = 4.2;

const renderer = new THREE.WebGLRenderer({antialias: true, powerPreference: 'high-performance',
                                          preserveDrawingBuffer: true});
renderer.setPixelRatio(2);
renderer.setClearColor(0xffffff, 1);
renderer.setScissorTest(true);
document.getElementById('main').appendChild(renderer.domElement);

const scene = new THREE.Scene();
const geo = new THREE.BoxGeometry(1, 1, 1);
const mat = new THREE.MeshBasicMaterial({});
const dummy = new THREE.Object3D(), col = new THREE.Color();
let mesh = null;

function stageY(i) { return (i - (S - 1) / 2) * SP; }
function xOf(i, idx) { return (idx - (V[i].length - 1) / 2) * PITCH; }

function heat(v) {
  const t = Math.min(1, Math.abs(v) / VM);
  if (Math.abs(v) < 1e-4) return col.setHSL(0, 0, 0.66);
  return col.setHSL(v > 0 ? 0.015 : 0.60, 0.82, 0.34 + 0.30 * t);
}

function build() {
  const total = V.reduce((a, b) => a + b.length, 0);
  if (mesh) { scene.remove(mesh); mesh.dispose(); }
  mesh = new THREE.InstancedMesh(geo, mat, total);
  mesh.frustumCulled = false; scene.add(mesh);
  let k = 0;
  for (let i = 0; i < S; i++) {
    const n = V[i].length, show = (only < 0 || i === only);
    for (let idx = 0; idx < n; idx++) {
      const v = V[i][idx];
      dummy.position.set(xOf(i, idx), stageY(i), Math.sign(v) * Math.max(0.35, Math.abs(v) * ZS));
      const s = show ? 1 : 1e-4;
      dummy.scale.set(PITCH * 0.78 * s, SP * 0.52 * s, Math.max(0.8, Math.abs(v) * ZS) * s);
      dummy.updateMatrix(); mesh.setMatrixAt(k, dummy.matrix);
      mesh.setColorAt(k, heat(v));
      k++;
    }
  }
  mesh.instanceMatrix.needsUpdate = true;
  if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
}

/* ── 四相机 ── */
const cams = [0, 1, 2, 3].map(() => new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 6000));
let yaw = 0.62, pitch = 0.34;
const dist = 1600;
let zoom = [1, 1, 1, 1], lockScale = true, rotate = true;

function ext(k) {
  if (!V) return [[300, 300], [100, 300], [100, 300], [0, 0]][k];   // 数据未到时给个占位
  const hx = (only >= 0 ? V[only].length : Math.max(...V.map(v => v.length))) * PITCH / 2 + 12;
  const hy = only >= 0 ? SP * 0.6 : ((S - 1) / 2) * SP + SP * 0.4;
  const hz = VM * ZS + 6;
  // 俯视只看"离相机最近的那一层", 按它自己的跨度取景, 否则会被 2048 撑成一条线
  const hxN = (only >= 0 ? V[only].length : V[0].length) * PITCH / 2 + 8;
  return [[hx, hy], [hz, hy], [hz, hxN], [0, 0]][k];
}
function fit(cam, aspect, hh, z) {
  hh = hh / z;
  cam.top = hh; cam.bottom = -hh; cam.right = hh * aspect; cam.left = -hh * aspect;
  cam.updateProjectionMatrix();
}
function placeCams(w, h) {
  const aspect = (w / 2) / (h / 2);
  let hs = [0, 1, 2, 3].map(k => { const e = ext(k); return Math.max(e[1], e[0] / aspect) * 1.04; });
  if (lockScale) { const m = Math.max(hs[0], hs[1]); hs[0] = m; hs[1] = m; }
  hs[3] = Math.max(hs[0], hs[1]) * 1.05;
  cams[0].position.set(0, 0, dist); cams[0].up.set(0, 1, 0); cams[0].lookAt(0, 0, 0);
  fit(cams[0], aspect, hs[0], zoom[0]);
  cams[1].position.set(-dist, 0, 0); cams[1].up.set(0, 1, 0); cams[1].lookAt(0, 0, 0);
  fit(cams[1], aspect, hs[1], zoom[1]);
  cams[2].position.set(0, dist, 0); cams[2].up.set(1, 0, 0); cams[2].lookAt(0, 0, 0);
  fit(cams[2], aspect, hs[2], zoom[2]);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  cams[3].position.set(dist * cp * Math.cos(yaw), dist * sp, dist * cp * Math.sin(yaw));
  cams[3].up.set(0, 1, 0); cams[3].lookAt(0, 0, 0);
  fit(cams[3], aspect, Math.max(...hs) * 1.05, zoom[3]);
}

/* ── 悬停取数 ── */
const dom = renderer.domElement;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2(), hp = new THREE.Vector3();
const pF = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);
const pS = new THREE.Plane(new THREE.Vector3(1, 0, 0), 0);
const pT = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
function local(ev) { const r = dom.getBoundingClientRect(); return {x: ev.clientX - r.left, y: ev.clientY - r.top, w: r.width, h: r.height}; }
function cellOf(q) { return (q.x < q.w / 2 ? 0 : 1) + (q.y < q.h / 2 ? 0 : 2); }
function ndc(q) {
  const hw = q.w / 2, hh = q.h / 2, ox = (cellOf(q) % 2) * hw, oy = Math.floor(cellOf(q) / 2) * hh;
  return [(q.x - ox) / hw * 2 - 1, -((q.y - oy) / hh * 2 - 1)];
}
function pick(q) {
  const cell = cellOf(q);
  pv.set(...ndc(q));
  ray.setFromCamera(pv, cams[cell]);
  if (cell === 0) {                          // 主视: x=特征维, y=阶段
    if (!ray.ray.intersectPlane(pF, hp)) return null;
    const i = Math.round(hp.y / SP + (S - 1) / 2);
    if (i < 0 || i >= S) return null;
    const n = V[i].length, idx = Math.round(hp.x / PITCH + (n - 1) / 2);
    if (idx < 0 || idx >= n) return null;
    return {cell, i, idx, v: V[i][idx]};
  }
  if (cell === 1) {                          // 左视: 横=值, 纵=阶段 → 吸附到该层真实方块
    if (!ray.ray.intersectPlane(pS, hp)) return null;
    const i = Math.round(hp.y / SP + (S - 1) / 2);
    if (i < 0 || i >= S) return null;
    const want = hp.z / ZS, sign = want >= 0 ? 1 : -1;
    let best = -1, bd = 1e9;
    const vec = V[i];
    for (let idx = 0; idx < vec.length; idx++) {
      const v = vec[idx];
      if (Math.sign(v) !== sign) continue;
      const d = Math.abs(Math.abs(v) - Math.abs(want));
      if (d < bd) { bd = d; best = idx; }
    }
    if (best < 0 || bd > 0.6) return null;     // 那儿是空白, 不当数值报
    return {cell, i, idx: best, v: vec[best]};
  }
  if (cell === 2) {                          // 俯视: 横=值, 纵=特征维; 最近层 = 顶层(i=S-1)
    if (!ray.ray.intersectPlane(pT, hp)) return null;
    const i = 0, n = V[i].length;            // 相机在 +Y, 最近的是 y 最大的那一层 = i=0
    const idx = Math.round(hp.x / PITCH + (n - 1) / 2);
    if (idx < 0 || idx >= n) return null;
    return {cell, i, idx, v: V[i][idx]};
  }
  return null;
}
dom.addEventListener('pointermove', e => {
  const q = local(e), el = document.getElementById('hv');
  if (drag) {
    if (drag.cell !== 3) return;
    yaw = drag.yaw - (e.clientX - drag.x) * 0.008;
    pitch = Math.max(-1.25, Math.min(1.35, drag.pitch + (e.clientY - drag.y) * 0.006));
    placeCams(dom.clientWidth, dom.clientHeight); return;
  }
  const p = pick(q);
  if (!p) { el.textContent = '悬停取数'; return; }
  const st = M.stages[p.i];
  el.textContent = p.idx === null
    ? `${st.label} · 该处值 ≈ ${p.v.toFixed(3)}`
    : `${st.label}[${p.idx}] = ${p.v.toFixed(4)}`;
});
let drag = null;
dom.addEventListener('pointerdown', e => { drag = {x: e.clientX, y: e.clientY, yaw, pitch, cell: cellOf(local(e))}; dom.setPointerCapture(e.pointerId); });
dom.addEventListener('pointerup', () => { drag = null; });
dom.addEventListener('pointerleave', () => { drag = null; });
dom.addEventListener('wheel', e => {
  e.preventDefault();
  const c = cellOf(local(e)), k = e.deltaY > 0 ? 0.9 : 1.1;
  zoom[c] = Math.max(0.2, Math.min(24, zoom[c] * k));
  placeCams(dom.clientWidth, dom.clientHeight);
}, {passive: false});

/* ── 控件 ── */
document.getElementById('lock').onclick = e => { lockScale = !lockScale; e.target.classList.toggle('on', lockScale); placeCams(dom.clientWidth, dom.clientHeight); };
document.getElementById('rot').onclick = e => { rotate = !rotate; e.target.classList.toggle('on', rotate); };
document.getElementById('reset').onclick = () => { yaw = 0.62; pitch = 0.34; zoom = [1, 1, 1, 1]; ZS = ZS0; document.getElementById('zs').value = 100; document.getElementById('zv').textContent = '1.00'; build(); placeCams(dom.clientWidth, dom.clientHeight); };
document.getElementById('zs').oninput = e => {
  ZS = ZS0 * (+e.target.value / 100);
  document.getElementById('zv').textContent = (+e.target.value / 100).toFixed(2);
  build(); placeCams(dom.clientWidth, dom.clientHeight);
};
document.getElementById('shot').onclick = () => {
  const a = document.createElement('a'); a.download = 'projector_192_2048_192.png';
  a.href = renderer.domElement.toDataURL('image/png'); a.click();
};

/* ── 右侧: 直方图 + 散点 ── */
function drawHist() {
  const cv = document.getElementById('hist'), dpr = 2;
  const W = cv.clientWidth || 290, H = 140;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = '#fff'; g.fillRect(0, 0, W, H);
  const padL = 6, padR = 6, padT = 18, padB = 14, NB = 44, lo = -4, hi = 4;
  const series = [['fc1', '#8fb4ea'], ['bn', '#0969da'], ['gelu', '#cf222e']];
  const hs = series.map(([k]) => {
    const h = new Array(NB).fill(0);
    for (const v of V[M.stages.findIndex(s => s.key === k)]) {
      const b = Math.floor((Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo) * NB);
      h[Math.min(NB - 1, Math.max(0, b))]++;
    }
    return h;
  });
  const mx = Math.max(...hs.flat());
  const bx = i => padL + i * (W - padL - padR) / NB, bw = (W - padL - padR) / NB;
  series.forEach(([k, c], si) => {
    g.beginPath(); g.moveTo(padL, H - padB);
    hs[si].forEach((n, i) => { g.lineTo(bx(i) + bw / 2, H - padB - (n / mx) * (H - padT - padB)); });
    g.lineTo(W - padR, H - padB); g.closePath();
    g.fillStyle = c + '33'; g.fill(); g.strokeStyle = c; g.lineWidth = 1.2; g.stroke();
  });
  // 0 轴
  const x0 = padL + (0 - lo) / (hi - lo) * (W - padL - padR);
  g.strokeStyle = '#d8dee4'; g.beginPath(); g.moveTo(x0, padT - 4); g.lineTo(x0, H - padB); g.stroke();
  g.fillStyle = '#57606a'; g.font = '9.5px sans-serif';
  g.fillText('−4', padL, H - 4); g.fillText('0', x0 - 2, H - 4); g.fillText('+4', W - padR - 12, H - 4);
  series.forEach(([k, c], i) => {
    g.fillStyle = c; g.fillRect(padL + i * 62, 4, 8, 8);
    g.fillStyle = '#57606a'; g.fillText(k, padL + i * 62 + 11, 12);
  });
}

function drawScat() {
  const cv = document.getElementById('scat'), dpr = 2;
  const W = cv.clientWidth || 290, H = 200;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = '#fff'; g.fillRect(0, 0, W, H);
  const pad = 16, a = V[0], b = V[4];
  let mx = 0, my = 0;
  for (let i = 0; i < a.length; i++) { mx = Math.max(mx, Math.abs(a[i])); my = Math.max(my, Math.abs(b[i])); }
  mx = Math.max(mx, my) * 1.08;
  const X = v => pad + (v + mx) / (2 * mx) * (W - pad * 2), Y = v => H - pad - (v + mx) / (2 * mx) * (H - pad * 2);
  g.strokeStyle = '#eef1f4'; g.lineWidth = 1;
  [0.25, 0.5, 0.75].forEach(t => {
    g.beginPath(); g.moveTo(pad, pad + t * (H - 2 * pad)); g.lineTo(W - pad, pad + t * (H - 2 * pad)); g.stroke();
    g.beginPath(); g.moveTo(pad + t * (W - 2 * pad), pad); g.lineTo(pad + t * (W - 2 * pad), H - pad); g.stroke();
  });
  g.strokeStyle = '#d8dee4';
  g.beginPath(); g.moveTo(pad, Y(0)); g.lineTo(W - pad, Y(0)); g.moveTo(X(0), pad); g.lineTo(X(0), H - pad); g.stroke();
  g.strokeStyle = '#cf222e55'; g.setLineDash([3, 3]);
  g.beginPath(); g.moveTo(X(-mx), Y(-mx)); g.lineTo(X(mx), Y(mx)); g.stroke();   // y=x 参考线
  g.setLineDash([]);
  for (let i = 0; i < a.length; i++) {
    g.fillStyle = 'rgba(9,105,218,.55)';
    g.beginPath(); g.arc(X(a[i]), Y(b[i]), 1.7, 0, Math.PI * 2); g.fill();
  }
  g.fillStyle = '#57606a'; g.font = '9.5px sans-serif';
  g.fillText('y=x 参考线（红虚线）', pad + 4, pad + 10);
  g.fillText('pixels_emb →', W - pad - 62, H - 4);
}

/* ── 底部表 ── */
function drawTable() {
  const s = M.summary;
  document.getElementById('kpi').textContent =
    `参数量 ${M.params_total.toLocaleString()}（encoder 5.5M 的 1/7）· cos(pixels_emb, emb) = ${s.cos_in_out.toFixed(4)} · ` +
    `192 维里 ${s.sign_flip} 维符号翻转 · BN: running_mean 均值 ${s.bn_rm_mean.toFixed(4)}（±1.3）、running_var 均值 ${s.bn_rv_mean.toFixed(3)}、num_batches ${s.bn_batches.toLocaleString()} · ` +
    `单帧推理若误用 batch 统计 ⇒ 归一化后 |值| 最大 ${s.batch_stat_collapse.toExponential(1)}（整层塌 0）· GELU 输出仍有 ${(s.gelu_neg_frac * 100).toFixed(1)}% 为负但 ≈0`;
  let h = '<table><tr><th class="l">阶段</th><th>维数</th><th>参数量</th><th>|值|均值</th><th>std</th><th>min</th><th>max</th><th class="l">说明</th></tr>';
  for (const st of M.stages) {
    h += `<tr><td class="l">${st.label}</td><td>${st.n}</td><td>${st.params ? st.params.toLocaleString() : '—'}</td>` +
         `<td>${st.absmean.toFixed(3)}</td><td>${st.std.toFixed(3)}</td><td>${st.min.toFixed(2)}</td><td>${st.max.toFixed(2)}</td>` +
         `<td class="l" style="color:#57606a">${st.note}</td></tr>`;
  }
  h += '</table>';
  document.getElementById('bot').innerHTML = '<div id="kpi"></div>' + h;
  document.getElementById('kpi').textContent =
    `参数量 ${M.params_total.toLocaleString()} · cos(pixels_emb, emb) = ${s.cos_in_out.toFixed(4)} · ${s.sign_flip}/192 维符号翻转 · ` +
    `BN running_mean ${s.bn_rm_mean.toFixed(4)} / running_var ${s.bn_rv_mean.toFixed(3)} / ${s.bn_batches.toLocaleString()} 批 · ` +
    `误用 batch 统计 ⇒ 输出 |max| ${s.batch_stat_collapse.toExponential(1)}（塌 0） · GELU 输出 ${(s.gelu_neg_frac * 100).toFixed(1)}% 仍为负但≈0`;
}

function resize() {
  const r = document.getElementById('main').getBoundingClientRect();
  const w = Math.max(2, Math.floor(r.width)), h = Math.max(2, Math.floor(r.height));
  renderer.setSize(w, h, false);
  placeCams(w, h);
  if (V) { drawHist(); drawScat(); }
}
new ResizeObserver(resize).observe(document.getElementById('main'));

let _ld = 0;
function loop() {
  const _now = performance.now();
  if (document.hidden) { requestAnimationFrame(loop); return; }
  if (_now - _ld < 1000 / 20 - 1) { requestAnimationFrame(loop); return; }   /* 限帧 20fps */
  _ld = _now;
  if (rotate && !drag) { yaw += 0.0022; placeCams(dom.clientWidth, dom.clientHeight); }
  const w = dom.clientWidth, h = dom.clientHeight, hw = w / 2, hh = h / 2;
  renderer.setScissorTest(true);
  for (let c = 0; c < 4; c++) {
    const x = (c % 2) * hw, y = (c < 2 ? hh : 0);
    renderer.setViewport(x, y, hw, hh);
    renderer.setScissor(x, y, hw, hh);
    renderer.render(scene, cams[c]);
  }
  requestAnimationFrame(loop);
}

window.__P = {
  get ready() { return !!V; },
  stats() { const g = renderer.info.render; return {calls: g.calls, triangles: g.triangles}; },
  get view() { return {yaw, pitch, zoom: zoom.slice(), ZS}; },
  pick: (x, y) => pick({x, y, w: dom.clientWidth, h: dom.clientHeight}),
  val: (i, idx) => V[i][idx],
};

async function load() {
  const r = await fetch('projector.json', {cache: 'no-store'});
  if (!r.ok) throw new Error('HTTP ' + r.status);
  M = await r.json();
  V = M.stages.map(s => M.vecs[s.key]);
  S = V.length;
  const all = V.flat().filter(v => Math.abs(v) > 1e-6).map(Math.abs).sort((a, b) => a - b);
  VM = all[Math.floor(all.length * 0.995)];
  document.getElementById('meta').textContent =
    `${M.arch} · ${M.ckpt} · 输入 ${M.input} · 生成 ${M.generated}`;
  document.getElementById('meta').title = document.getElementById('meta').textContent;
  const box = document.getElementById('stg');
  const mk = (lab, val) => {
    const b = document.createElement('button'); b.textContent = lab; b.dataset.v = val;
    if (val === -1) b.classList.add('on');
    b.onclick = () => {
      only = val;
      [...box.children].forEach(c => c.classList.toggle('on', +c.dataset.v === only));
      build(); drawScat(); placeCams(dom.clientWidth, dom.clientHeight);
    };
    box.appendChild(b);
  };
  mk('全部', -1);
  M.stages.forEach((s, i) => mk(s.key === 'pixels_emb' ? 'CLS' : s.key, i));
  build(); drawTable(); drawHist(); drawScat();
  placeCams(dom.clientWidth, dom.clientHeight);
}
placeCams(800, 400); resize(); loop();
load().catch(e => { document.getElementById('meta').textContent = '数据加载失败: ' + e.message + '（检查 /space/tensor/projector.json）'; });
document.addEventListener('keydown', e => { if (e.key === 'r') { yaw = 0.62; pitch = 0.34; placeCams(dom.clientWidth, dom.clientHeight); } });
</script>
</body></html>
"""

_BYTES = None


def page_bytes() -> bytes:
    global _BYTES
    if _BYTES is None:
        _BYTES = PROJ_HTML.encode("utf-8")
    return _BYTES

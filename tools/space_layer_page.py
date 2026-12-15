# -*- coding: utf-8 -*-
"""ViTLayer 第 5 层 · 注意力三视图 (8888 /space/tensor/layer)

数据真源: /home/ubuntu/zmax/zmax_data/ss_live/tensor_layer.json
  = pusht encoder(ViT-Tiny/14) 第 5 层的一次真实前向:
     注意力权重 [3 head, 257 query, 257 key] (log 量化到 0..255)
     层内各张量真实形状/参数量/激活强度 (9 块)
     关键指标: 对角线均值 vs 均匀值, CLS 行, 注意力熵

三张图:
  1 主视 —— 257×257 注意力全图(三个 head 前后并列, 拖动可看其它 head)
  2 侧视 —— CLS 行剖面 (q=0 这一行: 3 head × 257 key)
  3 俯视 —— 17×17 分块聚合 (CLS + 16×16 patch, 看空间结构)
  ⚠️ 一张平面图的严格正交侧视退化成一条线, 所以侧视/俯视用"剖面/聚合"替代, 页面已标注。
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
THREE = os.path.join(HERE, "three.module.js")
DATA = "/home/ubuntu/zmax/zmax_data/ss_live/tensor_layer.json"


def three_js_bytes() -> bytes:
    with open(THREE, "rb") as fh:
        return fh.read()


def data_bytes() -> bytes:
    with open(DATA, "rb") as fh:
        return fh.read()


LAYER_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>ViTLayer 第5层 · 注意力三视图</title>
<style>
  :root{--bg:#fff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);overflow:hidden;
    font:13px/1.5 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
  #top{display:flex;align-items:baseline;gap:12px;padding:8px 14px 6px;border-bottom:1px solid var(--line)}
  #top b{font-size:15px;white-space:nowrap}
  #meta{color:var(--dim);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ctrl{display:flex;align-items:center;gap:10px;padding:6px 14px;border-bottom:1px solid var(--line);font-size:12px;flex-wrap:wrap}
  button{background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:3px 10px;cursor:pointer;font-size:12px}
  button:hover{border-color:var(--acc);color:var(--acc)}
  button.on{border-color:var(--acc);color:var(--acc);background:#ddf4ff}
  #main{position:absolute;top:92px;left:0;right:312px;bottom:236px;background:#fff;overflow:hidden}
  #main canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none}
  #side{position:absolute;top:92px;right:0;width:312px;bottom:236px;border-left:1px solid var(--line);
        padding:8px 10px;overflow:auto;background:#fbfcfd}
  #side h4{margin:6px 0 4px;font-size:11.5px;color:var(--dim);font-weight:600}
  #side canvas{width:100%;display:block;border:1px solid var(--line);border-radius:4px;background:#fff}
  #side .hint{font-size:10.5px;color:var(--dim);margin:2px 0 8px;line-height:1.35}
  .lbl{position:absolute;color:var(--dim);font-size:11px;background:rgba(255,255,255,.9);padding:2px 6px;
       border-radius:4px;pointer-events:none;z-index:3}
  #hv{position:absolute;right:326px;top:98px;color:var(--acc);font:12px ui-monospace,monospace;
      background:rgba(255,255,255,.94);padding:3px 8px;border-radius:5px;border:1px solid var(--line);z-index:4}
  #lg{position:absolute;left:14px;bottom:246px;background:rgba(255,255,255,.94);border:1px solid var(--line);
      border-radius:6px;padding:6px 8px;font-size:11px;color:var(--dim);pointer-events:none;z-index:4}
  #lg i{display:block;width:150px;height:9px;border-radius:2px;margin:3px 0}
  #bot{position:absolute;left:0;right:0;bottom:0;height:236px;border-top:1px solid var(--line);
       padding:6px 14px;overflow:auto;background:#fbfcfd;font:11.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace}
  #bot table{border-collapse:collapse;min-width:760px}
  #bot th,#bot td{padding:1px 9px;text-align:right;border-bottom:1px solid #eef1f4;white-space:nowrap}
  #bot th{color:#57606a;font-weight:500;text-align:right}
  #bot td.l{text-align:left}
  #kpi{color:#57606a;font-size:11.5px;margin-bottom:4px;font-family:-apple-system,"Segoe UI","Noto Sans SC",sans-serif}
</style></head><body>
<div id="top"><b>ViTLayer 第 5 层 · 注意力 [3,257,257]</b><span id="meta">加载中…</span></div>
<div id="ctrl">
  <button id="h0" class="on">head 0</button>
  <button id="h1" class="on">head 1</button>
  <button id="h2" class="on">head 2</button>
  <button id="face">正视/轴视</button>
  <button id="rot">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
  <span style="color:#57606a">拖动=旋转 · 滚轮=缩放 · 悬停=读 (head, query, key, 权重)</span>
</div>
<div id="main">
  <div class="lbl" style="left:10px;bottom:6px">主视图 · 注意力 257×257 × 3 head（行=query，列=key；左→右 head 0/1/2，拖动旋转）</div>
</div>

<div id="hv">悬停取数</div>
<div id="side">
  <h4>侧视 · CLS 行剖面（q=0）× 3 head</h4>
  <canvas id="clsRow" height="78"></canvas>
  <div class="hint">每一格 = CLS 这个 query 对某个 key 的注意力。key 0 是 CLS 自己，1..256 是 16×16 patch 按行优先。</div>
  <h4>俯视 · 17×17 分块聚合</h4>
  <canvas id="blk"></canvas>
  <div class="hint">0 行/列是 CLS，1..16 各代表一整行/列 patch（平均）。看的是"哪一带 patch 互相看得多"。</div>
  <h4>色标</h4>
  <div id="lg" style="position:static;border:0;padding:0;background:none">
    <span id="lgv">权重 →</span><i style="display:block;width:100%;height:10px;border-radius:2px;margin:4px 0"></i>
    <span style="font-size:10.5px;color:#57606a">低 ← → 高（p50~p99.5，log 色标）。三个 head 共用一个色标，可以直接横向比：越浅=这个 head 越"平"（注意力越分散）。</span>
  </div>
</div>
<div id="bot"><div id="kpi">加载中…</div></div>
<script type="module">
import * as THREE from './three.module.js';

const T = 257, H = 3, GAP = 1.0, CUBE = 0.92, HGAP = 44;   // 三个 head 并排摆, 间距 44 格
const WPITCH = T + HGAP;                                   // 一个 head 的墙宽 + 间隙
let QLO = 0, QHI = 255;                                    // 显示用的量化区间(按数据分位, 否则一片糊)
let Q = null, SC = null, META = null;
const N1 = T * T;

const renderer = new THREE.WebGLRenderer({antialias: true, powerPreference: 'high-performance',
                                          preserveDrawingBuffer: true});
renderer.setPixelRatio(2);
renderer.setClearColor(0xffffff, 1);
document.getElementById('main').appendChild(renderer.domElement);
const scene = new THREE.Scene();
const geo = new THREE.BoxGeometry(CUBE, CUBE, 0.5);
const mats = [0, 1, 2].map(() => new THREE.MeshBasicMaterial({}));
const meshes = [0, 1, 2].map(h => {
  const m = new THREE.InstancedMesh(geo, mats[h], N1);
  m.frustumCulled = false; m.userData.head = h; scene.add(m); return m;
});
const dummy = new THREE.Object3D(), col = new THREE.Color();

function wallX(h) { return (h - 1) * WPITCH; }      // head0 在左, head2 在右, 三张图并排
function heat(q) {                                   // q: 0..255 → 近白 → 深蓝(单色相, 弱/强一眼分得开)
  const t = Math.max(0, Math.min(1, (q - QLO) / Math.max(1, QHI - QLO)));
  col.setHSL(0.60, 0.04 + 0.90 * Math.pow(t, 0.55), 0.975 - 0.745 * Math.pow(t, 0.8));
  return col;
}

function build(head) {
  const m = meshes[head];
  let k = 0;
  for (let q = 0; q < T; q++) for (let kk = 0; kk < T; kk++) {
    dummy.position.set(wallX(head) + kk - (T - 1) / 2, (T - 1) / 2 - q, 0);
    dummy.updateMatrix(); m.setMatrixAt(k, dummy.matrix);
    m.setColorAt(k, heat(Q[head][q * T + kk]));
    k++;
  }
  m.instanceMatrix.needsUpdate = true;
  if (m.instanceColor) m.instanceColor.needsUpdate = true;
}

/* ── 相机 ── */
const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 4000);
let yaw = 0.0, pitch = 0.0, dist = 900, zoom = 1;
function placeCam(w, h) {
  const aspect = w / h;
  const R = T / 2, D = 1.5 * WPITCH;
  // 旋转后的投影包围(保守): 三面墙并排, 横向 ~3 倍宽
  const vNeed = R * Math.cos(pitch) + D * Math.abs(Math.sin(pitch));
  const hNeed = D * Math.cos(yaw) + R * Math.abs(Math.sin(yaw)) + D * Math.abs(Math.sin(yaw));
  const hh0 = Math.max(vNeed, hNeed / aspect) * 1.06 / zoom;
  const hh = hh0, hw = hh * aspect;
  cam.left = -hw; cam.right = hw; cam.top = hh; cam.bottom = -hh; cam.updateProjectionMatrix();
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  cam.position.set(dist * cp * Math.sin(yaw), dist * sp, dist * cp * Math.cos(yaw));
  cam.up.set(0, 1, 0); cam.lookAt(0, 0, 0);
}

/* ── 交互 ── */
const dom = renderer.domElement;
let drag = null;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2(), hp = new THREE.Vector3();
const plane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);   // 三张图共面(z=0), 靠 x 区分 head
dom.addEventListener('pointerdown', e => { drag = {x: e.clientX, y: e.clientY, yaw, pitch}; dom.setPointerCapture(e.pointerId); });
dom.addEventListener('pointermove', e => {
  const r = dom.getBoundingClientRect();
  if (drag) {
    yaw = drag.yaw - (e.clientX - drag.x) * 0.006;
    pitch = Math.max(-1.3, Math.min(1.35, drag.pitch + (e.clientY - drag.y) * 0.005));
    placeCam(dom.clientWidth, dom.clientHeight); return;
  }
  // 悬停: 与三个墙面的交点里取离相机最近且在范围内的
  pv.set(((e.clientX - r.left) / r.width) * 2 - 1, -(((e.clientY - r.top) / r.height) * 2 - 1));
  ray.setFromCamera(pv, cam);
  const el = document.getElementById('hv');
  let best = null;
  if (ray.ray.intersectPlane(plane, hp)) {
    const h = Math.round(hp.x / WPITCH) + 1;                       // x → head
    const kk = Math.round(hp.x - wallX(h) + (T - 1) / 2);
    const q = Math.round((T - 1) / 2 - hp.y);
    if (h >= 0 && h < 3 && meshes[h].visible && kk >= 0 && kk < T && q >= 0 && q < T) best = {h, q, kk};
  }
  if (!best) { el.textContent = '悬停取数'; return; }
  const qq = Q[best.h][best.q * T + best.kk];
  el.textContent = `head ${best.h} · query ${best.q} · key ${best.kk} · w=${dec(qq).toFixed(5)}`;
});
dom.addEventListener('pointerup', () => { drag = null; });
dom.addEventListener('pointerleave', () => { drag = null; });
dom.addEventListener('wheel', e => {
  e.preventDefault();
  zoom = Math.max(0.4, Math.min(12, zoom * (e.deltaY > 0 ? 0.9 : 1.1)));
  placeCam(dom.clientWidth, dom.clientHeight);
}, {passive: false});

let rotate = false;
document.getElementById('rot').onclick = e => { rotate = !rotate; e.target.classList.toggle('on', rotate); };
document.getElementById('reset').onclick = () => { yaw = 0.0; pitch = 0.0; zoom = 1; placeCam(dom.clientWidth, dom.clientHeight); };
document.getElementById('face').onclick = e => {
  const faceOn = Math.abs(yaw) > 0.05;
  yaw = faceOn ? 0 : 0.34; pitch = faceOn ? 0 : 0.22;
  zoom = Math.max(zoom, 1);
  placeCam(dom.clientWidth, dom.clientHeight);
};
[0, 1, 2].forEach(h => {
  document.getElementById('h' + h).onclick = e => {
    const m = meshes[h]; m.visible = !m.visible;
    e.target.classList.toggle('on', m.visible);
  };
});
document.getElementById('shot').onclick = () => {
  const a = document.createElement('a'); a.download = 'vit_layer5_attention.png';
  a.href = renderer.domElement.toDataURL('image/png'); a.click();
};

/* ── 右侧两张 2D 图 ── */
function dec(q) { return SC.vmin * Math.pow(SC.vmax / SC.vmin, q / 255); }
function drawClsRow() {
  const cv = document.getElementById('clsRow'), dpr = 2;
  const W = cv.clientWidth || 290, Hh = 78;
  cv.width = Math.round(W * dpr); cv.height = Math.round(Hh * dpr);
  const g = cv.getContext('2d'); g.scale(dpr, dpr);
  g.fillStyle = '#fff'; g.fillRect(0, 0, W, Hh);
  const rows = 3, padT = 16, padB = 6, padL = 28, rh = (Hh - padT - padB) / rows;
  g.font = '9px ui-monospace,monospace'; g.fillStyle = '#57606a';
  for (let h = 0; h < rows; h++) {
    g.fillText('h' + h, 4, padT + h * rh + rh * 0.7);
    for (let k = 0; k < T; k++) {
      const q = Q[h][0 * T + k];
      g.fillStyle = '#' + heat(q).getHexString();
      g.fillRect(padL + k * (W - padL - 2) / T, padT + h * rh, Math.max(1, (W - padL - 2) / T) + 0.6, rh - 1.5);
    }
  }
  g.fillStyle = '#57606a'; g.font = '9px sans-serif';
  g.fillText('key 0 = CLS', padL, 10); g.fillText('key 1..256 = patch', padL + 66, 10);
}
function drawBlocks() {
  const cv = document.getElementById('blk'), dpr = 2;
  const S = 17, cell = Math.min(Math.floor((cv.clientWidth || 290) / S) - 1, 11);
  const W = cell * S, Hh = cell * S;
  cv.width = W * dpr; cv.height = Hh * dpr; cv.style.height = Hh + 'px';
  const g = cv.getContext('2d'); g.scale(dpr, dpr);
  g.fillStyle = '#fff'; g.fillRect(0, 0, W, Hh);
  // 分块平均: 索引 0 = CLS, 1..16 = 该行/列 patch
  const idxOf = t => t === 0 ? [0] : Array.from({length: 16}, (_, j) => 1 + ((t - 1) >> 4) * 16 + j);
  const idxOfK = t => t === 0 ? [0] : Array.from({length: 16}, (_, i) => 1 + i * 16 + ((t - 1) & 15));
  const qOf = q => q === 0 ? [0] : Array.from({length: 16}, (_, j) => 1 + ((q - 1) >> 4) * 16 + j);
  const kOf = k => k === 0 ? [0] : Array.from({length: 16}, (_, i) => 1 + i * 16 + ((k - 1) & 15));
  for (let bi = 0; bi < S; bi++) for (let bj = 0; bj < S; bj++) {
    let s = 0, n = 0;
    for (const q of qOf(bi)) for (const k of kOf(bj)) { s += dec(Q[0][q * T + k]); n++; }
    const v = s / n;
    const qq = Math.round(Math.log10(Math.max(v, SC.vmin) / SC.vmin) / Math.log10(SC.vmax / SC.vmin) * 255);
    g.fillStyle = '#' + heat(Math.max(0, Math.min(255, qq))).getHexString();
    g.fillRect(bj * cell, bi * cell, cell - 0.6, cell - 0.6);
  }
  g.strokeStyle = '#0969da'; g.lineWidth = 1;
  g.strokeRect(0, 0, cell, cell);                     // CLS×CLS 那一格
  g.fillStyle = '#fff'; g.font = 'bold 9px sans-serif'; g.fillText('C', 3, 10);
}

/* ── 底部: 层内张量表 + 指标 ── */
function drawTable() {
  const s = META.summary, b = META.blocks;
  document.getElementById('kpi').textContent =
    `第 ${s.layer} 层 · 参数量 ${META.params_total.toLocaleString()} · 本层相对改写 ‖Δh‖/‖h‖ = ${s.rel_delta} · ` +
    `对角线均值 ${s.diag_mean.toFixed(4)}（均匀值 ${s.uniform.toFixed(4)}，即自己看自己的倍率 ${(s.diag_mean / s.uniform).toFixed(2)}×）· ` +
    `CLS→patch 均值 ${s.cls_to_patch_mean.toFixed(4)} · 注意力熵 ${s.entropy_mean.toFixed(2)}/${s.entropy_max.toFixed(2)}(越接近越均匀) · ` +
    `输入 ${META.input}`;
  let h = '<table><tr><th>张量</th><th>形状</th><th>参数量</th><th>|激活|均值</th><th>min</th><th>max</th><th class="l">说明</th></tr>';
  for (const r of b) {
    h += `<tr><td class="l">${r.label}</td><td>[${r.shape.slice(1).join(',')}]</td>` +
         `<td>${r.params ? r.params.toLocaleString() : '—'}</td>` +
         `<td>${r.absmean.toFixed(3)}</td><td>${r.min.toFixed(2)}</td><td>${r.max.toFixed(2)}</td>` +
         `<td class="l" style="color:#57606a">${r.note}</td></tr>`;
  }
  h += '</table>';
  document.getElementById('bot').innerHTML = '<div id="kpi"></div>' + h;
  document.getElementById('kpi').textContent =
    `第 ${s.layer} 层 · 参数量 ${META.params_total.toLocaleString()} · 相对改写 ${s.rel_delta} · ` +
    `对角线均值 ${s.diag_mean.toFixed(4)}（均匀 ${s.uniform.toFixed(4)} ⇒ ${(s.diag_mean / s.uniform).toFixed(2)}×）· ` +
    `CLS→patch ${s.cls_to_patch_mean.toFixed(4)} · 熵 ${s.entropy_mean.toFixed(2)}/${s.entropy_max.toFixed(2)}`;
}

function resize() {
  const r = document.getElementById('main').getBoundingClientRect();
  const w = Math.max(2, Math.floor(r.width)), h = Math.max(2, Math.floor(r.height));
  renderer.setSize(w, h, false); placeCam(w, h);
  if (Q) { drawClsRow(); drawBlocks(); }
}
new ResizeObserver(resize).observe(document.getElementById('main'));

let t0 = performance.now(), _ld = 0;
function loop() {
  const now = performance.now(), dt = (now - t0) / 1000; t0 = now;
  if (rotate && !drag) { yaw += dt * 0.12; placeCam(dom.clientWidth, dom.clientHeight); }
  if (document.hidden) { requestAnimationFrame(loop); return; }
  if (now - _ld < 1000 / 20 - 1) { requestAnimationFrame(loop); return; }   /* 限帧 20fps */
  _ld = now;
  renderer.render(scene, cam);
  requestAnimationFrame(loop);
}

window.__L = {
  get ready() { return !!Q; },
  stats() { const g = renderer.info.render; return {calls: g.calls, triangles: g.triangles}; },
  get view() { return {yaw, pitch, zoom}; },
  decode: q => dec(q),
  hide(h, v) { meshes[h].visible = v; },
};

async function load() {
  const r = await fetch('layer.json', {cache: 'no-store'});
  if (!r.ok) throw new Error('HTTP ' + r.status);
  META = await r.json(); SC = META.attn_scale;
  Q = META.attn_q.map(hd => hd.flat());
  const sorted = Array.from(Q[0]).sort((a, b) => a - b);
  QLO = sorted[Math.floor(sorted.length * 0.50)];
  QHI = sorted[Math.floor(sorted.length * 0.995)];
  console.log('显示区间 q', QLO, QHI, '=> 权重', dec(QLO), dec(QHI));
  document.getElementById('lgv').textContent =
    `权重 ${dec(QLO).toFixed(4)} → ${dec(QHI).toFixed(3)}（p50~p99.5, log 色标）`;
  const grad = []; for (let i = 0; i <= 10; i++) grad.push('#' + heat(QLO + (QHI - QLO) * i / 10).getHexString());
  document.querySelector('#lg i').style.background = 'linear-gradient(to right,' + grad.join(',') + ')';
  document.getElementById('meta').textContent =
    `${META.name} · 注意力 ${JSON.stringify((META.blocks.find(b=>b.key==='attn_w')||{shape:[0,0,0,0]}).shape.slice(1))} · ${META.arch} · ` +
    `权重 ${META.weights} · 输入 ${META.input} · 生成 ${META.generated}`;
  document.getElementById('meta').title = document.getElementById('meta').textContent;
  for (let h = 0; h < 3; h++) build(h);
  drawTable(); drawClsRow(); drawBlocks();
}
placeCam(800, 400); resize(); loop();
load().catch(e => { document.getElementById('meta').textContent = '数据加载失败: ' + e.message + '（检查 /space/tensor/layer.json）'; });
</script>
</body></html>
"""

LAYER_HTML_BYTES = None


def page_bytes() -> bytes:
    global LAYER_HTML_BYTES
    if LAYER_HTML_BYTES is None:
        LAYER_HTML_BYTES = LAYER_HTML.encode("utf-8")
    return LAYER_HTML_BYTES

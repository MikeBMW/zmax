# -*- coding: utf-8 -*-
"""SmolVLA vs INTACT 模块拆解对比页 (/space/tensor/MODELS)

视觉语言: 仿 /space/tensor/RGB —— 白底 + 工程视图 + 小立方体;
这里把两个模型并排放在同尺寸外框里: 每个模块 = 一簇小立方体, 体积只跟模块参数量成正比,
两个模型各自归一化到同样多的方块 (默认 1600), 所以能直接比"结构占比",
同时顶部保留真实参数量 (SmolVLA 625.20M vs INTACT 20.98M), 可切"全局同尺度"看真实体量差.

数据真源: zmax_data/ss_live/model_compare.json (tools/model_compare_snapshot.py 从权重实算)
"""
from __future__ import annotations

import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DATA = os.path.join(REPO, "zmax_data", "ss_live", "model_compare.json")


def page_bytes() -> bytes:
    return HTML.encode("utf-8")


def data_bytes() -> bytes:
    with open(DATA, "rb") as f:
        return f.read()


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<base href="/space/tensor/">
<title>SmolVLA vs INTACT · 模块拆解对比</title>
<style>
  :root{--bg:#fff;--fg:#1f2328;--dim:#57606a;--line:#d8dee4;--acc:#0969da;--btn:#f6f8fa;--soft:#f6f8fa}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--fg);overflow:hidden;
    font:13px/1.45 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased}
  body{display:flex;flex-direction:column}
  #top{display:flex;align-items:baseline;gap:12px;padding:8px 14px 6px;border-bottom:1px solid var(--line);flex:none}
  #top b{font-size:15px}
  #meta{color:var(--dim);font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #ctrl{display:flex;align-items:center;gap:10px;padding:5px 14px;border-bottom:1px solid var(--line);
        font-size:12px;flex:none;overflow-x:auto;white-space:nowrap}
  #ctrl label{color:var(--dim)}
  button,select{background:var(--btn);color:var(--fg);border:1px solid var(--line);border-radius:6px;
    padding:3px 9px;cursor:pointer;font-size:12px}
  button:hover,select:hover{border-color:var(--acc);color:var(--acc)}
  button.on{border-color:var(--acc);color:var(--acc);background:#ddf4ff}
  .seg{display:inline-flex}
  .seg button{border-radius:0;margin-left:-1px}
  .seg button:first-child{border-radius:6px 0 0 6px;margin-left:0}
  .seg button:last-child{border-radius:0 6px 6px 0}
  #legend{display:flex;align-items:center;gap:10px;margin-left:auto;color:var(--dim);font-size:11px}
  #legend span{display:inline-flex;align-items:center;gap:4px;white-space:nowrap}
  #legend i{width:9px;height:9px;border-radius:2px;display:inline-block}
  #stage{position:relative;flex:1;min-height:240px;overflow:hidden;background:#fff}
  #stage canvas{position:absolute;inset:0;width:100%!important;height:100%!important;display:block;touch-action:none}
  #heads{flex:none;display:grid;grid-template-columns:1fr 1fr;padding:4px 0 5px;border-bottom:1px solid var(--line);background:#fff}
  .head{text-align:center;line-height:1.25}
  .head b{display:block;font-size:13.5px;color:var(--fg)}
  .head span{font-size:11px;color:var(--dim)}
  .vline{position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--line);pointer-events:none;z-index:1}
  #arrows{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:2;overflow:visible}
  .flow-casing{fill:none;stroke:#fff;stroke-width:5.2;stroke-linecap:round;opacity:.88}
  .flow-casing.dim{opacity:0}
  .flow-edge{fill:none;stroke-linecap:round;transition:opacity .12s}
  .flow-edge.main{stroke:#0969da;stroke-width:2.2}
  .flow-edge.aux{stroke:#8c959f;stroke-width:1.5;stroke-dasharray:5 4}
  .flow-head{stroke:#fff;stroke-width:1.3;stroke-linejoin:round}
  .flow-head.main{fill:#0969da}
  .flow-head.aux{fill:#8c959f}
  .flow-edge.hot{stroke-width:2.9}
  .flow-edge.dim,.flow-head.dim{opacity:.16}
  #labels{position:absolute;inset:0;pointer-events:none;z-index:3;overflow:hidden}
  .mlabel{position:absolute;transform:translate(-50%,-100%);background:rgba(255,255,255,.92);
    border:1px solid #e1e6ec;border-radius:5px;padding:1px 4px 2px;text-align:center;white-space:nowrap;
    box-shadow:0 1px 2px rgba(27,31,36,.06);line-height:1.2}
  .mlabel i{display:inline-block;width:6px;height:6px;border-radius:1px;margin-right:3px;vertical-align:1px}
  .mlabel b{font-size:9.5px;font-weight:600;color:var(--fg)}
  .mlabel em{display:block;font-style:normal;font-size:9px;color:var(--dim);font-variant-numeric:tabular-nums}
  .mlabel.active{border-color:var(--acc);background:#fff;box-shadow:0 0 0 2px rgba(9,105,218,.16)}
  #stage.abs .mlabel{display:none}
  #stage.abs .mlabel.active{display:block!important}
  #err{position:absolute;inset:0;display:none;align-items:center;justify-content:center;color:#b42318;
       text-align:center;padding:30px;white-space:pre-wrap;z-index:5}
  #detail{flex:none;height:28px;line-height:27px;padding:0 14px;border-top:1px solid var(--line);
          color:var(--dim);font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;background:#fff}
  #detail b{color:var(--fg);font-weight:600}
  #panel{flex:none;height:226px;border-top:1px solid var(--line);display:grid;grid-template-columns:1fr 1fr;overflow:hidden}
  .pcol{padding:5px 10px 6px;overflow:hidden;min-width:0}
  .pcol + .pcol{border-left:1px solid var(--line)}
  .phead{display:flex;align-items:baseline;gap:8px;margin-bottom:4px}
  .phead b{font-size:11.5px}
  .phead span{font-size:10.5px;color:var(--dim)}
  .cards{display:grid;grid-template-columns:1fr 1fr;gap:4px 6px}
  .mod{background:var(--soft);border:1px solid var(--line);border-radius:6px;padding:3px 6px;
       min-width:0;cursor:pointer;line-height:1.3}
  .mod:hover,.mod.active{border-color:var(--acc);background:#f0f8ff}
  .mod .mtop{display:flex;align-items:baseline;gap:4px;min-width:0}
  .mod .mtop i{width:8px;height:8px;border-radius:2px;flex:none;display:inline-block}
  .mod .mtop b{font-size:10.5px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1;min-width:0}
  .mod .mnum{font-size:9.5px;color:var(--dim);font-variant-numeric:tabular-nums;flex:none}
  .mod .msub{font-size:9px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}
  @media (max-width:1000px){
    #legend{display:none}
    #panel{height:250px}
    .cards{grid-template-columns:1fr}
    .pcol{overflow-y:auto}
  }
</style></head><body>
<div id="top"><b>SmolVLA vs INTACT · 模块拆解对比</b><span id="meta">加载权重统计…</span></div>
<div id="ctrl">
  <span class="seg"><button id="rel" class="on">相对比例（各自归一）</button><button id="abs">全局同尺度</button></span>
  <label>方块数 <select id="budget"><option value="800">800</option><option value="1600" selected>1600</option></select></label>
  <button id="rot">自动旋转</button>
  <button id="reset">重置视角</button>
  <button id="shot">导出 PNG</button>
  <span id="legend">
    <span><i style="background:#1c7ed6"></i>编码器</span>
    <span><i style="background:#364fc7"></i>语言/VLM</span>
    <span><i style="background:#9c36b5"></i>预测器</span>
    <span><i style="background:#e8590c"></i>动作头</span>
    <span><i style="background:#0ca678"></i>投影/状态</span>
    <span><i style="background:none;border-top:2px solid #0969da;height:0;width:14px;border-radius:0"></i>主路径</span>
    <span><i style="background:none;border-top:2px dashed #8c959f;height:0;width:14px;border-radius:0"></i>辅助</span>
  </span>
</div>
<div id="heads">
  <div class="head"><b>SmolVLA + LeWM</b><span id="hs">—</span></div>
  <div class="head"><b>INTACT-JEPA</b><span id="hi">—</span></div>
</div>
<div id="stage">
  <div class="vline"></div>
  <svg id="arrows" xmlns="http://www.w3.org/2000/svg"></svg>
  <div id="labels"></div>
  <div id="err"></div>
</div>
<div id="detail">悬停任意方块或卡片 → 看结构与参数；点击锁定；拖拽旋转（同步视角）/ 滚轮缩放；蓝色实线 = 动作主路径，灰色虚线 = 辅助/世界模型/语言支路。</div>
<div id="panel">
  <div class="pcol" id="p-smolvla"></div>
  <div class="pcol" id="p-intact"></div>
</div>
<script type="module">
import * as THREE from './three.module.js';
const $ = id => document.getElementById(id);
const err = m => { $('err').style.display = 'flex'; $('err').textContent = m; };
const fmtM = v => v >= 1e6 ? (v / 1e6).toFixed(2) + 'M' : (v / 1e3).toFixed(1) + 'K';
const GROUPS = {
  encoder:   {name: '编码器',      color: '#1c7ed6'},
  language:  {name: '语言/VLM',    color: '#364fc7'},
  predictor: {name: '预测器',      color: '#9c36b5'},
  action:    {name: '动作头',      color: '#e8590c'},
  projection:{name: '投影/状态',   color: '#0ca678'},
};
let D;
try {
  const r = await fetch('./model_compare.json', {cache: 'no-store'});
  if (!r.ok) throw new Error('HTTP ' + r.status);
  D = await r.json();
} catch (e) {
  err('读不到 model_compare.json\n' + e.message + '\n\n先生成: gui-venv311/bin/python tools/model_compare_snapshot.py');
  throw e;
}
const MODELS = D.models;
const MAX_TOTAL = Math.max(...MODELS.map(m => m.total_params));
const SLOT_X = [-20.25, -6.75, 6.75, 20.25];
const SLOT_Z = [-8, 8];
const STAGE_W = 54, STAGE_H = 15, STAGE_D = 30;

/* ── 渲染器 / 两个独立场景 (各自居中, 同样相机/同样外框 ⇒ 同尺寸面板) ── */
const stage = $('stage');
const renderer = new THREE.WebGLRenderer({antialias: true, powerPreference: 'default', preserveDrawingBuffer: true});
renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
renderer.setClearColor(0xffffff, 1);
renderer.setScissorTest(true);
stage.appendChild(renderer.domElement);
const unitGeo = new THREE.BoxGeometry(0.86, 0.86, 0.86);
const unitMat = new THREE.MeshBasicMaterial({color: 0xffffff});
const dummy = new THREE.Object3D(), col = new THREE.Color();
const sceneList = [new THREE.Scene(), new THREE.Scene()];

/* 同尺寸外框 (两个模型完全一致) */
for (const sc of sceneList) {
  const b = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.BoxGeometry(STAGE_W, STAGE_H, STAGE_D)),
    new THREE.LineBasicMaterial({color: 0xc9d1d9, transparent: true, opacity: 0.8}));
  b.position.set(0, STAGE_H / 2, 0); sc.add(b);
  const base = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.PlaneGeometry(STAGE_W, STAGE_D)),
    new THREE.LineBasicMaterial({color: 0xe3e8ee, transparent: true, opacity: 0.8}));
  base.rotation.x = -Math.PI / 2; base.position.set(0, 0.002, 0); sc.add(base);
}

/* ── 相机 ── */
const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 1200);
const target = new THREE.Vector3(0, 7.2, 0);
const state = {mode: 'relative', budget: 1600, selected: null, hover: null,
               yaw: Math.PI / 4, pitch: 0.57, zoom: 1, rotate: false};
let labelList = [], ranges = [], meshList = [null, null], NEED_RENDER = true, labelEls = {};
const LABEL_DX = [-4.0, 0, 0, 4.0];
const SHORT_NAME = {
  vision: 'Vision Encoder', text: 'VLM Text Backbone', connector: 'VLM Connector',
  lm_head: 'LM Head', expert: 'SmolVLA Expert', action: 'Action Head',
  lew_pred: 'LeWM Predictor', lew_enc: 'LeWM Action/Proj',
  encoder: 'Vision Encoder', predictor: 'Predictor · AR', projector: 'Projector',
  pred_proj: 'Pred Projector', actor: 'Intent Actor', action_encoder: 'Action Encoder',
};

function placeCamera() {
  const w = Math.max(2, stage.clientWidth), h = Math.max(2, stage.clientHeight);
  const aspect = (w / 2) / h, cp = Math.cos(state.pitch), sp = Math.sin(state.pitch), dist = 260;
  camera.position.set(target.x + dist * cp * Math.cos(state.yaw), target.y + dist * sp,
                      target.z + dist * cp * Math.sin(state.yaw));
  camera.up.set(0, 1, 0); camera.lookAt(target);
  let hw = 30 / state.zoom, hh = 17.4 / state.zoom;
  if (hw / hh < aspect) hw = hh * aspect; else hh = hw / aspect;
  camera.left = -hw; camera.right = hw; camera.top = hh; camera.bottom = -hh;
  camera.updateProjectionMatrix();
}

/* ── 方块分配: 每个模型内按参数占比分方块; 绝对模式按总参数缩小总块数 ── */
function allocCubes(mods, target) {
  const n = mods.length, total = mods.reduce((a, m) => a + m.params, 0);
  const raw = mods.map(m => m.params / total * target);
  const c = raw.map(v => Math.max(1, Math.floor(v)));
  let sum = c.reduce((a, b) => a + b, 0);
  if (sum < target) {
    const order = raw.map((v, i) => ({i, f: v - Math.floor(v)})).sort((a, b) => b.f - a.f);
    let k = 0;
    while (sum < target) { c[order[k % n].i]++; sum++; k++; }
  } else if (sum > target) {
    const order = raw.map((v, i) => ({i, e: c[i] - v})).sort((a, b) => b.e - a.e);
    let k = 0, guard = 0;
    while (sum > target && guard++ < 10000) {
      const i = order[k % n].i;
      if (c[i] > 1) { c[i]--; sum--; }
      k++;
    }
  }
  return c;
}

function dimsFor(count) {
  const nx = Math.ceil(Math.cbrt(count));
  const ny = Math.ceil(Math.cbrt(count));
  const nz = Math.ceil(count / (nx * ny));
  return [nx, ny, nz];
}

function hexRGB(h) {
  const v = parseInt(h.slice(1), 16);
  return [((v >> 16) & 255) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255];
}

/* ── 重建方块 ── */
function rebuild() {
  const targets = MODELS.map(m => state.mode === 'relative'
    ? state.budget
    : Math.max(m.modules.length, Math.round(state.budget * m.total_params / MAX_TOTAL)));
  const perModel = MODELS.map((m, mi) => allocCubes(m.modules, targets[mi]));

  for (let mi = 0; mi < 2; mi++) {
    if (meshList[mi]) { sceneList[mi].remove(meshList[mi]); meshList[mi].dispose(); meshList[mi] = null; }
  }
  ranges = [];
  const labelBox = $('labels'); labelBox.innerHTML = '';
  labelList = [];

  MODELS.forEach((m, mi) => {
    const totalCubesM = perModel[mi].reduce((a, b) => a + b, 0);
    const mesh = new THREE.InstancedMesh(unitGeo, unitMat, totalCubesM);
    mesh.instanceMatrix.setUsage(THREE.StaticDrawUsage);
    mesh.frustumCulled = false;
    sceneList[mi].add(mesh);
    meshList[mi] = mesh;
    const BASE = new Float32Array(totalCubesM * 3);
    let k = 0;
    m.modules.forEach((mod, idx) => {
      const count = perModel[mi][idx];
      const [nx, ny, nz] = dimsFor(count);
      const [sx, sz] = mod.slot;
      const bx = SLOT_X[sx], bz = SLOT_Z[sz];
      const base = hexRGB(GROUPS[mod.group]?.color || '#888888');
      const r = {modelIdx: mi, modelId: m.id, key: mod.key, mk: m.id + ':' + mod.key,
                 start: k, count, nx, ny, nz, x: bx, z: bz, top: ny, mod, base: BASE};
      ranges.push(r);
      let made = 0;
      outer:
      for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) for (let iz = 0; iz < nz; iz++) {
        if (made >= count) break outer;
        const x = bx + (ix - (nx - 1) / 2);
        const y = iy + 0.5;
        const z = bz + (iz - (nz - 1) / 2);
        dummy.position.set(x, y, z); dummy.scale.set(1, 1, 1); dummy.rotation.set(0, 0, 0);
        dummy.updateMatrix(); mesh.setMatrixAt(k, dummy.matrix);
        const t = ((ix * 13 + iy * 7 + iz * 11 + idx * 5 + mi * 3) % 9) / 8;
        const f = 0.76 + 0.24 * t + 0.05 * (iy / Math.max(1, ny - 1) - 0.5);
        const cr = Math.min(1, base[0] * f), cg = Math.min(1, base[1] * f), cb = Math.min(1, base[2] * f);
        BASE[k * 3] = cr; BASE[k * 3 + 1] = cg; BASE[k * 3 + 2] = cb;
        col.setRGB(cr, cg, cb); mesh.setColorAt(k, col);
        made++; k++;
      }
      const el = document.createElement('div');
      el.className = 'mlabel'; el.dataset.mk = r.mk;
      el.innerHTML = `<i style="background:${GROUPS[mod.group]?.color || '#888'}"></i><b>${SHORT_NAME[mod.key] || mod.name}</b>`;
      el.title = `${mod.name} · ${fmtM(mod.params)} · ${(mod.params / m.total_params * 100).toFixed(1)}% · ${count}块`;
      labelBox.appendChild(el);
      labelList.push({el, mk: r.mk, mi, x: bx + LABEL_DX[sx], y: ny + 0.55, z: bz});
      labelEls[r.mk] = el;
    });
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  });

  /* 卡片数字 / 标题 */
  MODELS.forEach((m, mi) => {
    const totalCubesM = perModel[mi].reduce((a, b) => a + b, 0);
    $(m.id === 'smolvla' ? 'hs' : 'hi').textContent =
      `${fmtM(m.total_params)} 参数 · ${totalCubesM.toLocaleString()} 方块 · ${state.mode === 'relative' ? '各自归一' : '全局同尺度'}`;
    m.modules.forEach((mod, idx) => {
      const card = document.querySelector(`.mod[data-mid="${m.id}:${mod.key}"]`);
      if (card) card.querySelector('.mnum').textContent =
        `${fmtM(mod.params)} · ${(mod.params / m.total_params * 100).toFixed(1)}% · ${perModel[mi][idx]}块`;
    });
  });
  const unit = MAX_TOTAL / state.budget;
  stage.classList.toggle('abs', state.mode === 'absolute');
  $('meta').textContent = state.mode === 'relative'
    ? `真实权重统计 ${D.generated} · 相对比例: 每个模型各自归一 ${state.budget} 块, 方块体积 = 模块参数占比 · 同尺寸外框`
    : `真实权重统计 ${D.generated} · 全局同尺度: 1 块 ≈ ${Math.round(unit).toLocaleString()} 参数 · SmolVLA ${state.budget} 块 vs INTACT ${Math.max(MODELS[1].modules.length, Math.round(state.budget * MODELS[1].total_params / MAX_TOTAL))} 块 · 悬停卡片/方块显示模块标签`;
  applyHighlight();
  NEED_RENDER = true;
}

/* ── 卡片 ── */
function buildCards() {
  MODELS.forEach(m => {
    const box = $(m.id === 'smolvla' ? 'p-smolvla' : 'p-intact');
    box.innerHTML = `<div class="phead"><b>${m.name}</b><span>${fmtM(m.total_params)} · ${m.modules.length} 个模块 · 自研/部署权重</span></div>
      <div class="cards">` + m.modules.map(mod =>
        `<div class="mod" data-mid="${m.id}:${mod.key}">
           <div class="mtop"><i style="background:${GROUPS[mod.group]?.color || '#888'}"></i><b>${mod.name}</b><span class="mnum"></span></div>
           <div class="msub" title="${mod.structure}">${mod.structure}</div>
         </div>`).join('') + '</div>';
  });
  document.querySelectorAll('.mod').forEach(el => {
    const mk = el.dataset.mid;
    el.addEventListener('mouseenter', () => { state.hover = mk; applyHighlight(); setDetail(mk); NEED_RENDER = true; });
    el.addEventListener('mouseleave', () => { if (state.hover === mk) state.hover = null; applyHighlight(); setDetail(state.selected); NEED_RENDER = true; });
    el.addEventListener('click', () => {
      state.selected = (state.selected === mk) ? null : mk;
      applyHighlight(); setDetail(state.hover || state.selected); NEED_RENDER = true;
    });
  });
}

function findMod(mk) {
  const [mid, key] = mk.split(':');
  const mi = MODELS.findIndex(m => m.id === mid);
  if (mi < 0) return null;
  const mod = MODELS[mi].modules.find(x => x.key === key);
  const r = ranges.find(x => x.mk === mk);
  return mod ? {m: MODELS[mi], mod, r, mi} : null;
}

function setDetail(mk) {
  if (!mk) {
    $('detail').textContent = '悬停任意方块或卡片 → 看结构与参数；点击锁定；拖拽旋转（同步视角）/ 滚轮缩放；蓝色实线 = 动作主路径，灰色虚线 = 辅助/世界模型/语言支路。';
    return;
  }
  const f = findMod(mk); if (!f) return;
  const c = f.r ? ` · ${f.r.count} 块` : '';
  $('detail').innerHTML = `<b>${f.m.name} · ${f.mod.name}</b> — ${fmtM(f.mod.params)}（${(f.mod.params / f.m.total_params * 100).toFixed(1)}%）${c} · ${f.mod.detail}`;
}

function applyHighlight() {
  if (!meshList[0] || !meshList[0].instanceColor || !meshList[1] || !meshList[1].instanceColor) return;
  const active = state.hover || state.selected;
  for (const r of ranges) {
    const mesh = meshList[r.modelIdx], base = r.base;
    const factor = !active ? 1 : (r.mk === active ? 1.22 : 0.24);
    for (let i = r.start; i < r.start + r.count; i++) {
      const j = i * 3;
      col.setRGB(Math.min(1, base[j] * factor), Math.min(1, base[j + 1] * factor), Math.min(1, base[j + 2] * factor));
      mesh.setColorAt(i, col);
    }
  }
  for (const mesh of meshList) if (mesh && mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  for (const L of labelList) L.el.classList.toggle('active', L.mk === active);
  document.querySelectorAll('.mod').forEach(el => el.classList.toggle('active', el.dataset.mid === active));
  NEED_RENDER = true;
}

/* ── 投影标签 ── */
const _v = new THREE.Vector3();
function updateLabels() {
  const w = stage.clientWidth, h = stage.clientHeight, pw = w / 2;
  const items = [];
  for (const L of labelList) {
    _v.set(L.x, L.y, L.z).project(camera);
    const x = L.mi * pw + (_v.x * 0.5 + 0.5) * pw;
    const y = (-_v.y * 0.5 + 0.5) * h;
    L.el.style.display = (_v.z > 1) ? 'none' : '';
    const lw = L.el.offsetWidth, lh = L.el.offsetHeight;
    if (!lw || !lh) continue;
    items.push({L, x, y, lw, lh});
  }
  // 同一面板内做竖直错位, 避免标签互相压住 (名字已精简为单行)
  for (let mi = 0; mi < 2; mi++) {
    const its = items.filter(it => it.L.mi === mi).sort((a, b) => a.y - b.y);
    const placed = [];
    for (const it of its) {
      const off = mi * pw;
      const lx = it.x - off;
      const cx = Math.max(it.lw / 2 + 4, Math.min(pw - it.lw / 2 - 4, lx));
      const x = off + cx;
      const baseTop = it.y - it.lh;
      const cand = [0, -19, 19, -38, 38, -57, 57, -76, 76, -95, 95];
      let chosen = null;
      for (const dy of cand) {
        const top = baseTop + dy;
        if (top < 3 || top + it.lh > h - 3) continue;
        const r = {x0: x - it.lw / 2, x1: x + it.lw / 2, y0: top, y1: top + it.lh};
        if (!placed.some(p => !(r.x1 <= p.x0 + 2 || r.x0 >= p.x1 - 2 || r.y1 <= p.y0 + 2 || r.y0 >= p.y1 - 2))) {
          chosen = {x, top, r}; break;
        }
      }
      if (!chosen) chosen = {x, top: baseTop, r: {x0: x - it.lw / 2, x1: x + it.lw / 2, y0: baseTop, y1: baseTop + it.lh}};
      placed.push(chosen.r);
      it.L.el.style.left = chosen.x + 'px';
      it.L.el.style.top = (chosen.top + it.lh) + 'px';
    }
  }
}

/* ── 模块传递方向箭头 (SVG 覆盖层, 跟随 3D 投影) ── */
const SVGNS = 'http://www.w3.org/2000/svg';
let edgeObjs = [];
function buildArrows() {
  const svg = $('arrows'); svg.innerHTML = ''; edgeObjs = [];
  const list = [];
  MODELS.forEach((m, mi) => (m.edges || []).forEach(e => list.push({...e, mi})));
  list.sort((a, b) => (a.kind === 'aux' ? 0 : 1) - (b.kind === 'aux' ? 0 : 1));
  for (const e of list) {
    const casing = document.createElementNS(SVGNS, 'path');
    const path = document.createElementNS(SVGNS, 'path');
    const head = document.createElementNS(SVGNS, 'polygon');
    casing.setAttribute('class', 'flow-casing');
    path.setAttribute('class', 'flow-edge ' + (e.kind || 'main'));
    head.setAttribute('class', 'flow-head ' + (e.kind || 'main'));
    svg.appendChild(casing); svg.appendChild(path); svg.appendChild(head);
    edgeObjs.push({mi: e.mi, from: e.from, to: e.to, kind: e.kind || 'main',
                   bend: e.bend || 0, casing, path, head});
  }
}
function projScreen(x, y, z, mi, w, h, pw) {
  _v.set(x, y, z).project(camera);
  return {x: mi * pw + (_v.x * 0.5 + 0.5) * pw, y: (-_v.y * 0.5 + 0.5) * h};
}
function rangeBBox(r, w, h, pw) {
  // 箭头走"地面"层 (块基座), 避开块顶的标签层, 读起来像工艺流向
  const hx = (r.nx - 1) / 2 + 0.45, hz = (r.nz - 1) / 2 + 0.45;
  let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
  for (const dx of [-hx, hx]) for (const dz of [-hz, hz]) {
    const p = projScreen(r.x + dx, 0.12, r.z + dz, r.modelIdx, w, h, pw);
    x0 = Math.min(x0, p.x); x1 = Math.max(x1, p.x);
    y0 = Math.min(y0, p.y); y1 = Math.max(y1, p.y);
  }
  return {x0: x0 - 2, x1: x1 + 2, y0: y0 - 2, y1: y1 + 2};
}
function edgePoint(b, tx, ty, pad = 5) {
  const cx = (b.x0 + b.x1) / 2, cy = (b.y0 + b.y1) / 2;
  const dx = tx - cx, dy = ty - cy;
  if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) return {x: cx, y: cy};
  let t = Infinity;
  if (dx > 1e-6) t = Math.min(t, (b.x1 + pad - cx) / dx);
  else if (dx < -1e-6) t = Math.min(t, (b.x0 - pad - cx) / dx);
  if (dy > 1e-6) t = Math.min(t, (b.y1 + pad - cy) / dy);
  else if (dy < -1e-6) t = Math.min(t, (b.y0 - pad - cy) / dy);
  if (!isFinite(t)) t = 0;
  return {x: cx + dx * t, y: cy + dy * t};
}
function updateArrows() {
  const w = stage.clientWidth, h = stage.clientHeight, pw = w / 2;
  const byKey = {};
  for (const r of ranges) byKey[r.mk] = r;
  const active = state.hover || state.selected;
  for (const E of edgeObjs) {
    const a = byKey[MODELS[E.mi].id + ':' + E.from];
    const b = byKey[MODELS[E.mi].id + ':' + E.to];
    if (!a || !b) { E.casing.style.display = E.path.style.display = E.head.style.display = 'none'; continue; }
    // 以模块基座中心为锚点: 箭头从源块中心附近起笔、指向目标块中心附近,
    // 白色描边保证压在方块上也能看清; 始终至少有可见长度, 不会因相邻块太近而消失.
    const pa = projScreen(a.x, 0.15, a.z, a.modelIdx, w, h, pw);
    const pb = projScreen(b.x, 0.15, b.z, b.modelIdx, w, h, pw);
    const vx = pb.x - pa.x, vy = pb.y - pa.y;
    const dist = Math.hypot(vx, vy);
    if (dist < 16) { E.casing.style.display = E.path.style.display = E.head.style.display = 'none'; continue; }
    E.casing.style.display = E.path.style.display = E.head.style.display = '';
    const s = {x: pa.x + vx * 0.20, y: pa.y + vy * 0.20};
    const t = {x: pa.x + vx * 0.82, y: pa.y + vy * 0.82};
    const dx = t.x - s.x, dy = t.y - s.y;
    const len = Math.hypot(dx, dy);
    const nx = -dy / len, ny = dx / len;
    const mx = (s.x + t.x) / 2 + nx * E.bend;
    const my = (s.y + t.y) / 2 + ny * E.bend;
    let tx = t.x - mx, ty = t.y - my;
    const tl = Math.hypot(tx, ty) || 1; tx /= tl; ty /= tl;
    const L = 9.5, HW = 4.8;
    const bx = t.x - tx * L, by = t.y - ty * L;
    const px = -ty, py = tx;
    const d = `M ${s.x.toFixed(1)} ${s.y.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ` +
              `${(t.x - tx * 1.5).toFixed(1)} ${(t.y - ty * 1.5).toFixed(1)}`;
    E.casing.setAttribute('d', d);
    E.path.setAttribute('d', d);
    E.head.setAttribute('points',
      `${t.x.toFixed(1)},${t.y.toFixed(1)} ` +
      `${(bx + px * HW).toFixed(1)},${(by + py * HW).toFixed(1)} ` +
      `${(bx - px * HW).toFixed(1)},${(by - py * HW).toFixed(1)}`);
    const hot = !!active && (a.mk === active || b.mk === active);
    const dim = !!active && !hot;
    E.casing.classList.toggle('dim', dim);
    E.path.classList.toggle('hot', hot); E.path.classList.toggle('dim', dim);
    E.head.classList.toggle('hot', hot); E.head.classList.toggle('dim', dim);
  }
}

/* ── 交互: 拖拽旋转 / 滚轮缩放 / 悬停取模块 / 点击锁定 ── */
const dom = renderer.domElement;
const ray = new THREE.Raycaster(), pv = new THREE.Vector2();
let drag = null;
function local(ev) {
  const r = dom.getBoundingClientRect();
  return {x: ev.clientX - r.left, y: ev.clientY - r.top, w: r.width, h: r.height};
}
function pick(ev) {
  const q = local(ev), pw = q.w / 2, mi = q.x < pw ? 0 : 1;
  const mesh = meshList[mi]; if (!mesh) return null;
  const lx = q.x - mi * pw;
  pv.set((lx / pw) * 2 - 1, -((q.y / q.h) * 2 - 1));
  ray.setFromCamera(pv, camera);
  const hit = ray.intersectObject(mesh, false)[0];
  if (!hit || hit.instanceId === undefined) return null;
  const id = hit.instanceId;
  for (const r of ranges) if (r.modelIdx === mi && id >= r.start && id < r.start + r.count) return r.mk;
  return null;
}
dom.addEventListener('pointerdown', e => {
  drag = {x: e.clientX, y: e.clientY, yaw: state.yaw, pitch: state.pitch, moved: false};
  dom.setPointerCapture(e.pointerId);
});
dom.addEventListener('pointermove', e => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
    if (drag.moved) {
      state.yaw = drag.yaw - dx * 0.009;
      state.pitch = Math.max(-0.15, Math.min(1.25, drag.pitch + dy * 0.007));
      placeCamera(); NEED_RENDER = true;
    }
    return;
  }
  const mk = pick(e);
  if (mk !== state.hover) {
    state.hover = mk;
    applyHighlight();
    setDetail(mk || state.selected);
    NEED_RENDER = true;
  }
});
dom.addEventListener('pointerup', e => {
  if (!drag) return;
  const wasClick = !drag.moved;
  drag = null;
  if (wasClick) {
    const mk = pick(e);
    if (mk) state.selected = (state.selected === mk) ? null : mk;
    else state.selected = null;
    applyHighlight(); setDetail(state.hover || state.selected); NEED_RENDER = true;
  }
});
dom.addEventListener('pointerleave', () => {
  drag = null;
  if (state.hover) { state.hover = null; applyHighlight(); setDetail(state.selected); NEED_RENDER = true; }
});
dom.addEventListener('wheel', e => {
  e.preventDefault();
  state.zoom = Math.max(0.55, Math.min(3.2, state.zoom * (e.deltaY > 0 ? 0.9 : 1.1)));
  placeCamera(); NEED_RENDER = true;
}, {passive: false});
window.addEventListener('keydown', e => {
  if (e.key === 'Escape') { state.selected = null; state.hover = null; applyHighlight(); setDetail(null); NEED_RENDER = true; }
});

/* ── 控件 ── */
function setMode(mode) {
  state.mode = mode;
  $('rel').classList.toggle('on', mode === 'relative');
  $('abs').classList.toggle('on', mode === 'absolute');
  rebuild(); placeCamera(); NEED_RENDER = true;
}
$('rel').onclick = () => setMode('relative');
$('abs').onclick = () => setMode('absolute');
$('budget').onchange = e => { state.budget = parseInt(e.target.value, 10) || 1600; rebuild(); NEED_RENDER = true; };
$('rot').onclick = e => { state.rotate = !state.rotate; e.target.classList.toggle('on', state.rotate); };
$('reset').onclick = () => {
  state.yaw = Math.PI / 4; state.pitch = 0.57; state.zoom = 1;
  placeCamera(); NEED_RENDER = true;
};
$('shot').onclick = () => {
  draw();
  const a = document.createElement('a');
  a.download = `model_compare_${state.mode}_${state.budget}.png`;
  a.href = renderer.domElement.toDataURL('image/png'); a.click();
};

function resize() {
  const r = stage.getBoundingClientRect();
  const w = Math.max(2, Math.floor(r.width)), h = Math.max(2, Math.floor(r.height));
  renderer.setSize(w, h, false);
  placeCamera(); NEED_RENDER = true;
}
new ResizeObserver(resize).observe(stage);

function draw() {
  const w = dom.clientWidth, h = dom.clientHeight, pw = Math.floor(w / 2);
  renderer.setViewport(0, 0, pw, h); renderer.setScissor(0, 0, pw, h);
  renderer.render(sceneList[0], camera);
  renderer.setViewport(pw, 0, w - pw, h); renderer.setScissor(pw, 0, w - pw, h);
  renderer.render(sceneList[1], camera);
  updateLabels();
  updateArrows();
}

let lastT = performance.now();
function loop(now) {
  const dt = Math.min(0.05, (now - lastT) / 1000); lastT = now;
  if (state.rotate && !drag) {
    state.yaw += dt * 0.34;
    placeCamera(); NEED_RENDER = true;
  }
  if (NEED_RENDER) { draw(); NEED_RENDER = false; }
  requestAnimationFrame(loop);
}

buildCards();
buildArrows();
resize();
rebuild();
placeCamera();
draw();
requestAnimationFrame(loop);
window.__MC = {state, get ranges() { return ranges; }, get models() { return MODELS; }, camera, meshes: () => meshList};
</script>
</body></html>
"""

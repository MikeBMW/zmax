# -*- coding: utf-8 -*-
"""🎯 /space/model/yolo 页面 — 本机 YOLO 检测服务 (L2) 的只读跟随页 + 按钮。

口径与 INTACT / SmolVLA 页一致: 一屏、每个数字带来源、按钮点了必有结果(服务端原文)、可复制。
"""

PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>模型服务 · YOLO (L2)</title>
<style>
:root{--bg:#0f1113;--fg:#e8ecef;--dim:#8b959d;--line:#242a2f;--ok:#37c07a;--bad:#e2574c;--warn:#d7a13a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
.w{max-width:1120px;margin:0 auto;padding:18px 16px 40px}
h1{font-size:18px;font-weight:600;margin:0 0 2px}
.sub{color:var(--dim);font-size:12.5px;margin-bottom:16px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:1px;background:var(--dim)}
.dot.on{background:var(--ok)}.dot.off{background:var(--bad)}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:14px}
@media(max-width:700px){.grid{grid-template-columns:repeat(2,1fr)}}
.card{border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.k{color:var(--dim);font-size:12px}
.v{font-size:22px;font-weight:600;letter-spacing:.3px}
table{width:100%;border-collapse:collapse;font-size:13px}
td{padding:6px 4px;border-bottom:1px solid var(--line);vertical-align:top}
td:first-child{color:var(--dim);width:132px;white-space:nowrap}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;word-break:break-all}
.bar{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 10px}
button{background:#1a1f24;color:var(--fg);border:1px solid var(--line);border-radius:8px;padding:9px 14px;font-size:14px;cursor:pointer}
button:active{transform:translateY(1px)}
button[disabled]{opacity:.45;cursor:default}
button.p{background:#1f3a2c;border-color:#2c5a42}
pre{margin:0;padding:12px;border:1px solid var(--line);border-radius:10px;background:#0b0d0f;font-family:ui-monospace,Menlo,monospace;font-size:12.5px;white-space:pre-wrap;word-break:break-all;max-height:320px;overflow:auto}
.h{color:var(--dim);font-size:12px;margin:16px 0 6px;text-transform:uppercase;letter-spacing:.6px}
.bad{color:var(--bad)}.ok{color:var(--ok)}.warn{color:var(--warn)}
.cp{background:none;border:none;color:var(--dim);cursor:pointer;font-size:11.5px;padding:0 0 0 6px}
</style></head><body><div class="w">

<div style="font-size:12.5px;margin-bottom:8px"><a href="/space/model" style="color:#7fa8d0;text-decoration:none">‹ 模型总览</a></div>
<h1><span id="dot" class="dot"></span>YOLO 统一场景 3D 检测服务 (L2)</h1>
<div class="sub">8888 同进程单例 (inproc_model_host 线程) · 唯一 YOLO = 场景 YOLO3D (YOLO11n-Pose 4 角点 + PnP/平面约束) · /space/model/yolo 与 /space/tray/scene/yolo_vision 共用同一权重 · <span id="clock">—</span></div>

<div class="grid">
  <div class="card"><div class="k">权重</div><div class="v" id="mState">—</div><div class="k" id="mStateWhy"></div></div>
  <div class="card"><div class="k">调用 / 成功 / 失败</div><div class="v" id="mCalls">—</div><div class="k" id="mLast">—</div></div>
  <div class="card"><div class="k">单次延迟</div><div class="v" id="mMs">—</div><div class="k" id="mNote">letterbox → forward → NMS</div></div>
  <div class="card"><div class="k">最近检测数</div><div class="v" id="mDets">—</div><div class="k" id="mDev">—</div></div>
</div>

<table>
  <tr><td>权重文件</td><td class="mono" id="rCkpt">—</td></tr>
  <tr><td>权重时间 / 大小</td><td class="mono" id="rCkptMeta">—</td></tr>
  <tr><td>模型 / 设备</td><td class="mono" id="rModel">—</td></tr>
  <tr><td>类别</td><td class="mono" id="rNames">—</td></tr>
  <tr><td>预处理 / 阈值</td><td class="mono" id="rPre">—</td></tr>
  <tr><td>中间量（内存盘）</td><td class="mono" id="rBags">—</td></tr>
  <tr><td>最近错误</td><td class="mono" id="rErr">—</td></tr>
</table>

<div class="bar">
  <button class="p" id="bWarm">预热（加载权重）</button>
  <button id="bSelf">自检</button>
  <button id="bSample">取一帧真数据</button>
  <button id="bInfer">检测一次</button>
  <button id="bReset">重置</button>
</div>

<div class="h">架构图 · 旧 2D peg 权重已退役；当前唯一 YOLO = 场景 YOLO3D: 顶视帧 → YOLO11n-Pose (box + 4 顶面角点) → PnP/水平面约束 → 3D center/yaw/top_z → 槽位映射</div>
<svg viewBox="0 0 1120 944" style="width:100%;height:auto;border:1px solid var(--line);border-radius:12px;background:#0b0d0f">
  <defs>
    <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto">
      <path d="M0,0 L10,5 L0,10 z" fill="#5d6b75"/></marker>
    <style>
      .b{fill:#151b20;stroke:#2b333a;stroke-width:1}
      .bb{fill:#131a22;stroke:#4a9eff;stroke-width:1.2}
      .bf{fill:#171425;stroke:#8b7cf6;stroke-width:1.2}
      .bn{fill:#121d18;stroke:#37c07a;stroke-width:1.2}
      .bh{fill:#1d1a12;stroke:#d7a13a;stroke-width:1.2}
      .t{fill:#e8ecef;font:12.5px -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
      .ts{fill:#93a0a8;font:10.5px ui-monospace,Menlo,monospace}
      .tl{fill:#aab4bb;font:10.5px -apple-system,"Segoe UI",Roboto,sans-serif}
      .ln{stroke:#5d6b75;stroke-width:1.3;fill:none;marker-end:url(#ah)}
      .band{fill:none;stroke:#3a444d;stroke-width:1.1;stroke-dasharray:7 5}
      .bnd{fill:#0e1216;stroke:#43505b;stroke-width:1;stroke-dasharray:7 5}
    </style>
  </defs>

  <rect class="bnd" x="6" y="8" width="1108" height="928" rx="14"/>
  <text class="ts" x="20" y="26" fill="#9aa5ad">④ POST /pipeline　整链 = letterbox → backbone → neck(FPN+PAN) → Detect → NMS　实测 162~297ms/帧（CPU）</text>

  <!-- ① letterbox -->
  <rect class="band" x="26" y="34" width="250" height="56" rx="8" stroke="#4a9eff"/>
  <text class="ts" x="26" y="104" fill="#4a9eff" style="font-size:11px">① /stage/preprocess = letterbox（640×640 · pad 114）</text>
  <rect class="b" x="34" y="44" width="234" height="38" rx="7"/>
  <text class="t" x="46" y="61" style="font-size:12px">input 640×640×3</text>
  <text class="ts" x="46" y="76">tensor [1,3,640,640] 0..1</text>

  <!-- ② forward 区域 -->
  <rect class="band" x="26" y="108" width="1088" height="542" rx="10"/>
  <text class="ts" x="26" y="124" fill="#37c07a">② /stage/forward　= DetectionModel.forward（23 层 · 形状来自 forward hook 实测）· 3.011M 参数</text>

  <text class="ts" x="40" y="146" fill="#4a9eff">backbone 1.273M</text>
  <text class="ts" x="300" y="146" fill="#8b7cf6">neck: FPN 自顶向下 0.987M</text>
  <text class="ts" x="560" y="146" fill="#37c07a">neck: PAN 自底向上（同属 neck）</text>
  <text class="ts" x="830" y="146" fill="#d7a13a">Detect head 0.752M</text>

  <rect class="bb" x="40" y="152" width="210" height="34" rx="6"/><text class="t" x="50" y="165">0  Conv 3→16  k3 s2</text><text class="ts" x="50" y="180">320² × 16</text>
  <rect class="bb" x="40" y="202" width="210" height="34" rx="6"/><text class="t" x="50" y="215">1  Conv 16→32  k3 s2</text><text class="ts" x="50" y="230">160² × 32</text>
  <rect class="bb" x="40" y="252" width="210" height="34" rx="6"/><text class="t" x="50" y="265">2  C2f 32</text><text class="ts" x="50" y="280">160² × 32   P2</text>
  <rect class="bb" x="40" y="302" width="210" height="34" rx="6"/><text class="t" x="50" y="315">3  Conv 32→64  k3 s2</text><text class="ts" x="50" y="330">80² × 64</text>
  <rect class="bb" x="40" y="352" width="210" height="34" rx="6"/><text class="t" x="50" y="365">4  C2f 64</text><text class="ts" x="50" y="380">80² × 64   P3 ↑</text>
  <rect class="bb" x="40" y="402" width="210" height="34" rx="6"/><text class="t" x="50" y="415">5  Conv 64→128  k3 s2</text><text class="ts" x="50" y="430">40² × 128</text>
  <rect class="bb" x="40" y="452" width="210" height="34" rx="6"/><text class="t" x="50" y="465">6  C2f 128</text><text class="ts" x="50" y="480">40² × 128   P4 ↑</text>
  <rect class="bb" x="40" y="502" width="210" height="34" rx="6"/><text class="t" x="50" y="515">7  Conv 128→256  k3 s2</text><text class="ts" x="50" y="530">20² × 256</text>
  <rect class="bb" x="40" y="552" width="210" height="34" rx="6"/><text class="t" x="50" y="565">8  C2f 256</text><text class="ts" x="50" y="580">20² × 256</text>
  <rect class="bb" x="40" y="602" width="210" height="34" rx="6"/><text class="t" x="50" y="615">9  SPPF 256  k5</text><text class="ts" x="50" y="630">20² × 256   P5</text>
  <rect class="bf" x="300" y="602" width="210" height="34" rx="6"/><text class="t" x="310" y="615">10 Upsample ×2</text><text class="ts" x="310" y="630">256 → 40² × 256</text>
  <rect class="bf" x="300" y="552" width="210" height="34" rx="6"/><text class="t" x="310" y="565">11 Concat [10, 6]</text><text class="ts" x="310" y="580">40² × 384</text>
  <rect class="bf" x="300" y="502" width="210" height="34" rx="6"/><text class="t" x="310" y="515">12 C2f 384→128</text><text class="ts" x="310" y="530">40² × 128</text>
  <rect class="bf" x="300" y="452" width="210" height="34" rx="6"/><text class="t" x="310" y="465">13 Upsample ×2</text><text class="ts" x="310" y="480">128 → 80² × 128</text>
  <rect class="bf" x="300" y="402" width="210" height="34" rx="6"/><text class="t" x="310" y="415">14 Concat [13, 4]</text><text class="ts" x="310" y="430">80² × 192</text>
  <rect class="bf" x="300" y="352" width="210" height="34" rx="6"/><text class="t" x="310" y="365">15 C2f 192→64</text><text class="ts" x="310" y="380">80² × 64  → Detect</text>
  <rect class="bn" x="560" y="352" width="210" height="34" rx="6"/><text class="t" x="570" y="365">16 Conv 64  k3 s2</text><text class="ts" x="570" y="380">40² × 64</text>
  <rect class="bn" x="560" y="402" width="210" height="34" rx="6"/><text class="t" x="570" y="415">17 Concat [16, 12]</text><text class="ts" x="570" y="430">40² × 192</text>
  <rect class="bn" x="560" y="452" width="210" height="34" rx="6"/><text class="t" x="570" y="465">18 C2f 192→128</text><text class="ts" x="570" y="480">40² × 128  → Detect</text>
  <rect class="bn" x="560" y="502" width="210" height="34" rx="6"/><text class="t" x="570" y="515">19 Conv 128  k3 s2</text><text class="ts" x="570" y="530">20² × 128</text>
  <rect class="bn" x="560" y="552" width="210" height="34" rx="6"/><text class="t" x="570" y="565">20 Concat [19, 9]</text><text class="ts" x="570" y="580">20² × 384</text>
  <rect class="bn" x="560" y="602" width="210" height="34" rx="6"/><text class="t" x="570" y="615">21 C2f 384→256</text><text class="ts" x="570" y="630">20² × 256  → Detect</text>

  <!-- backbone 竖链 -->
  <path class="ln" d="M145,84 L145,150"/>
  <path class="ln" d="M145,188 L145,200"/>
  <path class="ln" d="M145,238 L145,250"/>
  <path class="ln" d="M145,288 L145,300"/>
  <path class="ln" d="M145,338 L145,350"/>
  <path class="ln" d="M145,388 L145,400"/>
  <path class="ln" d="M145,438 L145,450"/>
  <path class="ln" d="M145,488 L145,500"/>
  <path class="ln" d="M145,538 L145,550"/>
  <path class="ln" d="M145,588 L145,600"/>

  <!-- FPN 自顶向下 -->
  <path class="ln" d="M250,619 L296,619"/>
  <path class="ln" d="M405,600 L405,588"/>
  <path class="ln" d="M405,550 L405,538"/>
  <path class="ln" d="M405,500 L405,488"/>
  <path class="ln" d="M405,450 L405,438"/>
  <path class="ln" d="M405,400 L405,388"/>
  <path class="ln" d="M250,469 L273,469 L273,569 L296,569"/>
  <text class="tl" x="250" y="455" fill="#8b7cf6">P4</text>
  <path class="ln" d="M250,369 L283,369 L283,419 L296,419"/>
  <text class="tl" x="250" y="355" fill="#8b7cf6">P3</text>

  <!-- PAN 自底向上 -->
  <path class="ln" d="M510,369 L556,369"/>
  <path class="ln" d="M665,388 L665,400"/>
  <path class="ln" d="M510,519 L533,519 L533,419 L556,419"/>
  <text class="tl" x="512" y="507" fill="#37c07a">P4</text>
  <path class="ln" d="M665,488 L665,500"/>
  <path class="ln" d="M665,538 L665,550"/>
  <path class="ln" d="M145,636 L145,656 L540,656 L540,569 L556,569"/>
  <text class="tl" x="150" y="672" fill="#37c07a">P5（SPPF 输出）也直接进 PAN</text>

  <!-- Detect -->
  <rect class="bh" x="830" y="300" width="250" height="340" rx="8"/>
  <text class="t" x="844" y="324">22 Detect（共享权重 · 3 分支）</text>
  <text class="ts" x="844" y="352">P3  80×80   stride 8</text>
  <text class="ts" x="844" y="368">     box 64ch + cls 2ch → 6400 行</text>
  <text class="ts" x="844" y="412">P4  40×40   stride 16</text>
  <text class="ts" x="844" y="428">     box 64ch + cls 2ch → 1600 行</text>
  <text class="ts" x="844" y="472">P5  20×20   stride 32</text>
  <text class="ts" x="844" y="488">     box 64ch + cls 2ch → 400 行</text>
  <text class="ts" x="844" y="536" fill="#8b959d">anchor-free：直接回归 cx,cy,w,h</text>
  <text class="ts" x="844" y="552" fill="#8b959d">+ 2 个类分数（peg / OPT_Gold）</text>
  <text class="ts" x="844" y="588" fill="#8b959d">三尺度 = 小/中/大目标分别负责</text>

  <path class="ln" d="M510,356 L536,356 L536,340 L826,340"/>
  <path class="ln" d="M770,469 L790,469 L790,420 L826,420"/>
  <path class="ln" d="M770,619 L800,619 L800,480 L826,480"/>

  <!-- ③ postprocess -->
  <rect class="band" x="820" y="676" width="270" height="152" rx="10" stroke="#d7a13a"/>
  <text class="ts" x="820" y="670" fill="#d7a13a" style="font-size:11px">③ /stage/postprocess = NMS + 还原</text>
  <rect class="b" x="830" y="684" width="250" height="34" rx="6"/><text class="t" x="840" y="697">preds [1, 6, 8400]</text><text class="ts" x="840" y="712">6400 + 1600 + 400</text>
  <rect class="bh" x="830" y="738" width="250" height="34" rx="6"/><text class="t" x="840" y="751">NMS  conf .25 · iou .45</text><text class="ts" x="840" y="766">max_det 300 · 类内抑制</text>
  <rect class="b" x="830" y="792" width="250" height="34" rx="6"/><text class="t" x="840" y="805">boxes [k,4] xyxy</text><text class="ts" x="840" y="820">原图像素 + 逐类计数</text>
  <path class="ln" d="M955,640 L955,682"/>
  <path class="ln" d="M955,718 L955,736"/>
  <path class="ln" d="M955,772 L955,790"/>

  <!-- 图例与口径 -->
  <rect x="30" y="828" width="10" height="10" rx="2" fill="#4a9eff"/><text class="ts" x="46" y="837">backbone</text>
  <rect x="118" y="828" width="10" height="10" rx="2" fill="#8b7cf6"/><text class="ts" x="134" y="837">FPN（自顶向下）</text>
  <rect x="248" y="828" width="10" height="10" rx="2" fill="#37c07a"/><text class="ts" x="264" y="837">PAN（自底向上）</text>
  <rect x="388" y="828" width="10" height="10" rx="2" fill="#d7a13a"/><text class="ts" x="404" y="837">Detect / NMS</text>
  <text class="ts" x="30" y="860">结构真源: ultralytics DetectionModel · model.model 共 23 层 · 形状由本机 forward hook 逐层实测（640×640 输入）</text>
  <text class="ts" x="30" y="880">跳跃连接: P3 = 层 4 · P4 = 层 6 · P5 = 层 9(SPPF) → 进 FPN 的 Concat[13,4] / Concat[10,6] 与 PAN 的 Concat[19,9]</text>
  <text class="ts" x="30" y="900">特征金字塔: P3 80²(s8) · P4 40²(s16) · P5 20²(s32) — FPN 自顶向下传语义, PAN 自底向上传定位, Detect 三尺度分工小/中/大目标</text>
  <text class="ts" x="30" y="920">接口: ① letterbox = /stage/preprocess　② 主干+颈+头 = /stage/forward　③ NMS = /stage/postprocess　④ 全链 = /pipeline</text>
</svg>

<div class="h">接口一览（点复制拿 curl）</div>
<table id="apiTbl"><thead><tr><th style="text-align:left;color:var(--dim);font-size:11.5px">方法</th>
<th style="text-align:left;color:var(--dim);font-size:11.5px">路径</th>
<th style="text-align:left;color:var(--dim);font-size:11.5px">输入</th>
<th style="text-align:left;color:var(--dim);font-size:11.5px">输出</th><th></th></tr></thead><tbody></tbody></table>

<div class="h">模块图（服务端真源）</div>
<pre id="dag">读取中…</pre>

<div class="h">服务返回（原文）</div>
<pre id="out">点上面的按钮，这里打服务端返回的原始 JSON。</pre>

<div class="h">命令行等价</div>
<pre id="cmds"></pre>

<div class="h">分级调用</div>
<pre id="stagecmds"></pre>

</div>
<script>
const API='/space/model/api/yolo';
const $=id=>document.getElementById(id);
let lastBag=null;

function age(t){ if(!t) return '—'; const d=(Date.now()-new Date(t.replace(/-/g,'/')).getTime())/1000;
  return d<0?'—':(d<60?Math.round(d)+' 秒前':(d<3600?Math.round(d/60)+' 分钟前':Math.round(d/3600)+' 小时前')); }

function paint(s){
  $('clock').textContent='刷新 '+new Date().toLocaleTimeString('zh-CN',{hour12:false});
  $('dot').className='dot '+(s&&s.ok?'on':'off');
  if(!s||!s.ok){ $('mState').textContent='离线'; $('mState').className='v bad';
    $('mStateWhy').textContent=(s&&s.reason)?String(s.reason).slice(0,90):'模型进程未启动'; return; }
  $('mState').textContent = s.loaded?'已就绪':'未加载';
  $('mState').className='v '+(s.loaded?'ok':(s.loading?'warn':'bad'));
  $('mStateWhy').textContent = s.reason?String(s.reason).slice(0,90):(s.load_s?('加载 '+s.load_s+'s'):'');
  $('mCalls').textContent=(s.calls||0)+' / '+(s.ok_calls||0)+' / '+(s.err_calls||0);
  $('mLast').textContent=s.last_ts?('末次 '+s.last_ts+'（'+age(s.last_ts)+'）'):'暂无调用';
  $('mMs').textContent=s.last_ms!=null?(s.last_ms+' ms'):'—';
  $('mMs').className='v '+(s.last_ms!=null&&s.last_ms>500?'warn':'');
  $('mDets').textContent=s.last_dets!=null?s.last_dets:'—';
  $('mDev').textContent=(s.device||'—')+' · '+(s.params_m||'—')+'M 参数';
  $('rCkpt').textContent=s.ckpt_realpath||s.ckpt||'—';
  $('rCkptMeta').textContent=(s.ckpt_mtime||'—')+'  ·  '+(s.ckpt_bytes?(s.ckpt_bytes/1048576).toFixed(1)+' MB':'—');
  $('rModel').textContent=(s.basis||'')+'  ·  '+(s.device||'—');
  const d=s.dims||{};
  $('rNames').textContent=d.classes?(Object.entries(d.classes).map(([k,v])=>k+'='+v).join(' · ')+'  (nc='+d.nc+')'):'—';
  $('rPre').textContent=d.imgsz?(('imgsz '+d.imgsz+' · stride '+JSON.stringify(d.stride)+' · pad '+d.pad_value+
    ' · conf '+d.conf+' · iou '+d.iou+' · '+(d.letterbox||''))):'—';
  const bg=s.bags||{};
  $('rBags').textContent=(bg.dir||'—')+' · '+bg.files+' 份 / '+bg.mb+' MB · 剩余 '+bg.free_mb+' / '+bg.total_mb+' MB（tmpfs，不落盘）';
  $('rErr').textContent=s.last_err||'—';
  $('rErr').className='mono '+(s.last_err?'bad':'');
}

async function status(){
  try{ const r=await fetch(API+'/status',{cache:'no-store'}); paint(await r.json()); }
  catch(e){ paint(null); }
}

async function call(path,body){
  $('out').textContent='… 请求 '+path;
  const t0=performance.now();
  try{
    const r=await fetch(API+path,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body||{})});
    const j=await r.json();
    j.__wall_ms=Math.round(performance.now()-t0); j.__at=new Date().toLocaleString('zh-CN',{hour12:false});
    $('out').textContent=JSON.stringify(j,null,2);
    if(j.bag) lastBag=j.bag;
    return j;
  }catch(e){ $('out').textContent='请求失败: '+e; }
  finally{ status(); }
}

$('bWarm').onclick=()=>{ $('bWarm').disabled=true; call('/warmup');
  setTimeout(()=>{$('bWarm').disabled=false;},120000); };
$('bSelf').onclick=()=>call('/selftest');
$('bSample').onclick=async()=>{ const j=await call('/sample',{episode:0,frame:120}); if(j&&j.bag) lastBag=j.bag; };
$('bInfer').onclick=async()=>{
  if(!lastBag){ const j=await call('/sample',{episode:0,frame:120}); if(!j||!j.bag) return; }
  call('/infer',{bag:lastBag});
};
$('bReset').onclick=()=>{ if(confirm('释放模型？下次要重新加载（~2s）')) call('/reset'); };

const base='http://10.163.146.76:8888/space/model/api/yolo';
$('cmds').textContent=[
 '# 状态',
 'curl -s '+base+'/status | python3 -m json.tool',
 '# 加载权重（幂等）',
 'curl -s -X POST '+base+'/warmup | python3 -m json.tool',
 '# 取一帧真数据（训练同域数据集 ep0/frame120）',
 "curl -s -X POST "+base+"/sample -H 'Content-Type: application/json' -d '{\"episode\":0,\"frame\":120}' | python3 -m json.tool",
 '# 检测一次',
 "curl -s -X POST "+base+"/infer -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/yolo_bag_sample_xxx.npz\"}' | python3 -m json.tool",
 '# 直接给本机图片路径也行（不经过 bag）',
 "curl -s -X POST "+base+"/infer -H 'Content-Type: application/json' -d '{\"image_path\":\"zmax_data/snap_insert_now.jpg\"}' | python3 -m json.tool"
].join('\n');

async function dag(){
  try{
    const r=await fetch(API+'/stage/graph',{cache:'no-store'});
    const j=await r.json();
    $('dag').textContent=(j.graph||[]).map(g=>
      g.stage.padEnd(12)+'| '+g.module+'\n         in  '+
      Object.entries(g.in).map(([k,v])=>k+' '+v).join(', ')+
      '\n         out '+Object.entries(g.out).map(([k,v])=>k+' '+v).join(', ')+
      '\n         src '+g.src+(g.caveat?('\n         ⚠ '+g.caveat):'')).join('\n\n')+
      '\n\n传输: '+(j.transport||'')+'\n诚实: '+(j.honesty||'');
  }catch(e){ $('dag').textContent='图读取失败: '+e; }
}
dag();

const APIROWS=[
 ['GET','/stage/graph','—','模块图: 每级 in/out 形状 + 源码位置','curl -s '+base+'/stage/graph'],
 ['POST','/stage/preprocess','bag(image) / image_path','tensor [1,3,640,640] + meta(ratio/pad)',"curl -s -X POST "+base+"/stage/preprocess -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/yolo_bag_sample_xxx.npz\"}'"],
 ['POST','/stage/forward','bag(tensor)','preds [1,6,8400]（未 NMS）',"curl -s -X POST "+base+"/stage/forward -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/yolo_bag_prep_xxx.npz\"}'"],
 ['POST','/stage/postprocess','bag(preds+meta)','boxes [k,4] xyxy + counts',"curl -s -X POST "+base+"/stage/postprocess -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/yolo_bag_fwd_xxx.npz\"}'"],
 ['POST','/pipeline','bag(image) / image_path','boxes + forward_ms/nms_ms/pre_ms',"curl -s -X POST "+base+"/pipeline -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/yolo_bag_sample_xxx.npz\"}'"],
 ['POST','/sample','episode, frame 或 image_path','真数据 bag（mp4 帧 / 本机图片）',"curl -s -X POST "+base+"/sample -H 'Content-Type: application/json' -d '{\"episode\":0,\"frame\":120}'"],
 ['POST','/infer','bag 或 image_path','检测列表 + 逐类计数 + 耗时',"curl -s -X POST "+base+"/infer -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/yolo_bag_sample_xxx.npz\"}'"],
 ['GET','/status','—','加载态/权重/类别/设备/阈值/内存盘',"curl -s "+base+"/status"],
 ['POST','/warmup','—','加载权重（幂等，~2s）',"curl -s -X POST "+base+"/warmup"],
];
(function(){
  const tb=document.querySelector('#apiTbl tbody');
  tb.innerHTML=APIROWS.map((r,i)=>`<tr>
    <td class="mono" style="width:56px">${r[0]}</td>
    <td class="mono" style="width:150px">${r[1]}</td>
    <td class="mono">${r[2]}</td>
    <td class="mono">${r[3]}</td>
    <td style="width:60px"><button class="cp" data-i="${i}" style="border:1px solid var(--line);border-radius:6px;padding:3px 8px">复制</button></td>
  </tr>`).join('');
  tb.querySelectorAll('button.cp').forEach(b=>b.onclick=()=>{
    const c=APIROWS[+b.dataset.i][4];
    navigator.clipboard.writeText(c).then(()=>{b.textContent='已复制';setTimeout(()=>b.textContent='复制',1200);},
      ()=>{prompt('复制这段:',c);});
  });
})();

$('stagecmds').textContent=[
'# 0) 模块图',
'curl -s '+base+'/stage/graph | python3 -m json.tool',
'',
'# 1) 取真数据（数据集 mp4 第 120 帧，480x480）',
"BAG=$(curl -s -X POST "+base+"/sample -H 'Content-Type: application/json' -d '{\"episode\":0,\"frame\":120}' | python3 -c 'import sys,json;print(json.load(sys.stdin)[\"bag\"])')",
'echo $BAG',
'',
'# 2) letterbox：image → tensor[1,3,640,640] + meta',
'PRE=$(curl -s -X POST '+base+'/stage/preprocess -H \'Content-Type: application/json\' -d "{\\"bag\\":\\"$BAG\\"}" | python3 -c \'import sys,json;print(json.load(sys.stdin)["out_npz"])\')',
'echo $PRE',
'',
'# 3) forward：tensor → preds[1,6,8400]（未 NMS，meta 一起带过去）',
'FWD=$(curl -s -X POST '+base+'/stage/forward -H \'Content-Type: application/json\' -d "{\\"bag\\":\\"$PRE\\"}" | python3 -c \'import sys,json;print(json.load(sys.stdin)["out_npz"])\')',
'echo $FWD',
'',
'# 4) postprocess：preds+meta → 框（原图像素）',
'curl -s -X POST '+base+'/stage/postprocess -H \'Content-Type: application/json\' -d "{\\"bag\\":\\"$FWD\\"}" | python3 -m json.tool',
'',
'# 5) 整链（一次搞定，带耗时分解）',
'curl -s -X POST '+base+'/pipeline -H \'Content-Type: application/json\' -d "{\\"bag\\":\\"$BAG\\"}" | python3 -m json.tool'
].join('\n');

status(); setInterval(status,2000);
</script></body></html>
"""


def page_bytes() -> bytes:
    return PAGE.encode("utf-8")

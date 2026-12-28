# -*- coding: utf-8 -*-
"""🎯 /space/model 页面 — INTACT 模型服务（unix socket，不占端口）的只读跟随页 + 4 个按钮。

口径 (老倪的页面规矩):
  · 极简: 一屏, 字少不挤, 手机能点
  · 每个数字都带来源/时间 (last_ts 同时给出"距今多少秒"= 帧龄)
  · 按钮点了**必有结果**: 成功/失败都把服务端原文 JSON 打出来, 不吞错
  · 可复制: ckpt 路径、curl 命令都带复制按钮
  · 不刷新整个页面, 只轮询 /space/model/api/status
"""

PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>INTACT 模型服务</title>
<style>
:root{--bg:#0f1113;--fg:#e8ecef;--dim:#8b959d;--line:#242a2f;--ok:#37c07a;--bad:#e2574c;--warn:#d7a13a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
.w{max-width:980px;margin:0 auto;padding:18px 16px 40px}
h1{font-size:18px;font-weight:600;margin:0 0 2px}
.sub{color:var(--dim);font-size:12.5px;margin-bottom:16px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:1px;background:var(--dim)}
.dot.on{background:var(--ok)}.dot.off{background:var(--bad)}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:14px}
@media(max-width:700px){.grid{grid-template-columns:repeat(2,1fr)}}
.card{border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.k{color:var(--dim);font-size:12px}
.v{font-size:22px;font-weight:600;letter-spacing:.3px}
.v.sm{font-size:15px;font-weight:500;word-break:break-all}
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
.two{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px}
@media(max-width:700px){.two{grid-template-columns:1fr}}
canvas.chart{width:100%;height:auto;border:1px solid var(--line);border-radius:10px;background:#0b0d0f}
</style></head><body><div class="w">

<div style="font-size:12.5px;margin-bottom:8px"><a href="/space/model" style="color:#7fa8d0;text-decoration:none">‹ 模型总览</a></div>
<h1><span id="dot" class="dot"></span>INTACT 模型服务</h1>
<div class="sub">本页 <span class="mono">/space/model/intact</span> · <span id="clock">—</span></div>

<div class="grid">
  <div class="card"><div class="k">权重</div><div class="v" id="mState">—</div><div class="k" id="mStateWhy"></div></div>
  <div class="card"><div class="k">调用 / 成功 / 失败</div><div class="v" id="mCalls">—</div><div class="k" id="mLast">—</div></div>
  <div class="card"><div class="k">单次延迟</div><div class="v" id="mMs">—</div><div class="k" id="mShape">—</div></div>
  <div class="card"><div class="k">显存</div><div class="v" id="mVram">—</div><div class="k" id="mUp">—</div></div>
</div>

<div class="h">当前场景学习（教师轨迹 → 左 SmolVLA / 右 INTACT）</div>
<table>
  <tr><td>学习状态</td><td class="mono" id="sLearnState">—</td></tr>
  <tr><td>轮次 / 阶段</td><td class="mono" id="sLearnMeta">—</td></tr>
  <tr><td>教师样本</td><td class="mono" id="sTeacher">—</td></tr>
  <tr><td>最近 loss</td><td class="mono" id="sLoss">—</td></tr>
  <tr><td>场景权重</td><td class="mono" id="sCkpt">—</td></tr>
  <tr><td>INTACT-Frenet</td><td class="mono" id="sFrenet">—</td></tr>
</table>

<div class="h">学习后模型 · 当前场景推理输出</div>
<div class="sub">真源：当前场景渲染帧 + 当前关节 q0 → /space/tray/scene/intact_action → /space/model/api/intact/chain/action_live（不造数据；下面是最近一次真实输出，每 2s 跟随）</div>
<div class="bar">
  <button class="p" id="bSceneInfer">运行推理一次（当前场景）</button>
  <span class="k" id="sInferMeta">—</span>
</div>
<div class="two">
  <div><div class="k">当前场景帧</div><img id="sImg" alt="当前场景帧" style="width:100%;height:auto;border:1px solid var(--line);border-radius:10px;background:#0d1117"></div>
  <div><div class="k">参考 goal 帧</div><img id="sGoal" alt="参考 goal 帧" style="width:100%;height:auto;border:1px solid var(--line);border-radius:10px;background:#0d1117"></div>
</div>
<div class="two">
  <div><div class="k">dq6（模型输出 rad/步 · 限幅后）</div><canvas id="sDq" class="chart" width="560" height="190"></canvas></div>
  <div><div class="k">action_chunk（8 拍 × 8 维）</div><canvas id="sChunk" class="chart" width="460" height="190"></canvas></div>
</div>
<pre id="sOut">等待真实推理输出…</pre>

<div class="h">当前模型 · Bishop 标架输出动画（理想最佳值）</div>
<div class="sub">当前场景学习模型 <span class="mono">reports/intact_frenet.pt</span>（INTACT-Frenet · FRAME_MODE=bishop）· 真机验证折最佳连续窗口 · 模型输出 Δ=(Δs,ΔdN,ΔdB,ΔωN,ΔωB,ΔωT) 按 Bishop 标架反投影到世界坐标；蓝=管道中心线 γ(s)，橙=当前模型输出，青=理想最佳(真值) Δ，三元轴 T红/N绿/B蓝。</div>
<div class="bar">
  <button class="p" id="bFrenetPlay">暂停</button>
  <span class="k mono" id="frenetMeta">加载 Bishop 动画数据…</span>
</div>
<canvas id="frenetCv" class="chart" width="960" height="440" style="width:100%;height:auto"></canvas>
<div class="k mono" id="frenetLegend" style="margin-top:6px">—</div>

<div class="h">影子模式 · 7 盘摆盘实时（只读 · 0 GPU · 纯 numpy）</div>
<div class="sub">7 盘运行中每拍把真实臂 TCP/姿态投影到安全通道 Bishop 标架 → 模型输出 6 维 Δ=(Δs,ΔdN,ΔdB,ΔωN,ΔωB,ΔωT)，下一拍与真值对账（zero / last_prev 同口径基线）。worker: <span class="mono">tools/frenet_shadow_worker.py</span>，只读 arm_state；数据 <span class="mono">reports/frenet_shadow_live.json</span> + jsonl。</div>
<div class="bar"><span class="k mono" id="shMeta">等待影子数据…</span></div>
<div class="two">
  <div><div class="k">同口径示例（实采轨迹中心线 · Δs 预测 vs 真值）</div><canvas id="shCv" class="chart" width="560" height="220"></canvas></div>
  <div><pre id="shOut" style="margin:0;white-space:pre-wrap">—</pre></div>
</div>
<div class="k mono" id="shLeg" style="margin-top:6px">—</div>

<table>
  <tr><td>权重文件</td><td class="mono" id="rCkpt">—</td></tr>
  <tr><td>权重时间 / 大小</td><td class="mono" id="rCkptMeta">—</td></tr>
  <tr><td>任务 / 设备</td><td class="mono" id="rTask">—</td></tr>
  <tr><td>维度</td><td class="mono" id="rDims">—</td></tr>
  <tr><td>缓存根</td><td class="mono" id="rHome">—</td></tr>
  <tr><td>中间量（内存盘）</td><td class="mono" id="rBags">—</td></tr>
  <tr><td>最近错误</td><td class="mono" id="rErr">—</td></tr>
</table>

<div class="bar">
  <button class="p" id="bWarm">预热（加载权重）</button>
  <button id="bSelf">自检</button>
  <button id="bInfer">推理一次</button>
  <button id="bReset">重置</button>
</div>

<div class="h">架构图 · 4 个模块 / 4 个接口</div>
<svg viewBox="0 0 980 620" style="width:100%;height:auto;border:1px solid var(--line);border-radius:12px;background:#0b0d0f">
  <defs>
    <marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
      <path d="M0,0 L10,5 L0,10 z" fill="#5d6b75"/></marker>
    <style>
      .b{fill:#151b20;stroke:#2b333a;stroke-width:1}
      .t{fill:#e8ecef;font:13.5px -apple-system,"Segoe UI",Roboto,"Noto Sans SC",sans-serif}
      .ts{fill:#8b959d;font:11px ui-monospace,Menlo,monospace}
      .tl{fill:#aab4bb;font:11px -apple-system,"Segoe UI",Roboto,sans-serif}
      .ln{stroke:#5d6b75;stroke-width:1.4;fill:none;marker-end:url(#ah)}
      .lnd{stroke:#4a5560;stroke-width:1.2;fill:none;stroke-dasharray:5 4;marker-end:url(#ah)}
      .band{fill:none;stroke:#3a444d;stroke-width:1.1;stroke-dasharray:7 5}
      .bnd{fill:#0e1216;stroke:#43505b;stroke-width:1;stroke-dasharray:7 5}
    </style>
  </defs>

  <!-- ④ 整链外框 -->
  <rect class="bnd" x="8" y="10" width="964" height="600" rx="14"/>
  <text class="ts" x="22" y="32" fill="#9aa5ad">④ POST /pipeline　整链 = 官方 get_action　实测 51.4ms　pixels + goal → actions[1,8,25] + z_t / z_goal</text>

  <!-- ① encode 带 -->
  <rect class="band" x="20" y="44" width="940" height="150" rx="10"/>
  <text class="ts" x="30" y="62" fill="#4a9eff">① POST /stage/encode · 12.8ms</text>

  <!-- 行 A: pixels → ViT → Projector → emb -->
  <rect class="b" x="34" y="76" width="196" height="50" rx="8"/>
  <text class="t" x="46" y="98">pixels</text><text class="ts" x="46" y="115">1×3×3×224×224</text>

  <rect class="b" x="278" y="76" width="188" height="50" rx="8" stroke="#4a9eff" stroke-width="1.6"/>
  <text class="t" x="290" y="98">ViT encoder</text><text class="ts" x="290" y="115">12 层 · patch14 · 192d · cls（输出 257×192 tokens，取 CLS）</text>

  <rect class="b" x="512" y="76" width="176" height="50" rx="8" stroke="#8b7cf6" stroke-width="1.6"/>
  <text class="t" x="524" y="98">Projector</text><text class="ts" x="524" y="115">MLP 192→2048→192</text>

  <rect class="b" x="734" y="76" width="196" height="50" rx="8"/>
  <text class="t" x="746" y="98">emb</text><text class="ts" x="746" y="115">1×3×192</text>

  <path class="ln" d="M230,101 L274,101"/>
  <path class="ln" d="M466,101 L508,101"/>
  <path class="ln" d="M688,101 L730,101"/>

  <!-- 行 B: goal → (复用) → z_goal -->
  <rect class="b" x="34" y="152" width="196" height="46" rx="8"/>
  <text class="t" x="46" y="172">goal</text><text class="ts" x="46" y="189">1×1×3×224×224</text>
  <path class="lnd" d="M230,175 L274,140"/>
  <text class="tl" x="232" y="196" fill="#8b959d">同一份 ViT/Projector（权重共用）</text>

  <rect class="b" x="734" y="152" width="196" height="46" rx="8"/>
  <text class="t" x="746" y="172">z_goal</text><text class="ts" x="746" y="189">1×192（末帧编码）</text>
  <path class="lnd" d="M688,126 L700,126 L700,168 L730,168"/>
  <text class="tl" x="596" y="146" fill="#8b959d">复用</text>

  <!-- 行 C: action → ActionEncoder → act_emb -->
  <rect class="b" x="34" y="240" width="196" height="46" rx="8"/>
  <text class="t" x="46" y="260">action 历史</text><text class="ts" x="46" y="277">1×3×25</text>

  <rect class="b" x="278" y="240" width="188" height="46" rx="8" stroke="#6b7a86" stroke-width="1.6"/>
  <text class="t" x="290" y="260">ActionEncoder</text><text class="ts" x="290" y="277">25 → 192</text>

  <rect class="b" x="512" y="240" width="176" height="46" rx="8"/>
  <text class="t" x="524" y="260">act_emb</text><text class="ts" x="524" y="277">1×3×192</text>
  <path class="ln" d="M230,263 L274,263"/>
  <path class="ln" d="M466,263 L508,263"/>

  <!-- ② predict 带 -->
  <rect class="band" x="262" y="318" width="450" height="76" rx="10"/>
  <text class="ts" x="272" y="336" fill="#37c07a">② POST /stage/predict · 5.3ms</text>

  <rect class="b" x="278" y="348" width="188" height="50" rx="8" stroke="#37c07a" stroke-width="1.6"/>
  <text class="t" x="290" y="370">Predictor</text><text class="ts" x="290" y="387">transformer（时序）</text>

  <rect class="b" x="512" y="348" width="176" height="50" rx="8"/>
  <text class="t" x="524" y="370">delta → z_pred</text><text class="ts" x="524" y="387">1×3×192（+emb 残差）</text>

  <!-- emb → Predictor (右走廊 x=835 下来, 再左转) -->
  <path class="ln" d="M711,101 L711,300 L470,300 L470,344"/>
  <text class="tl" x="716" y="296" fill="#8b959d">emb</text>
  <!-- act_emb → Predictor -->
  <path class="ln" d="M600,286 L600,314 L398,314 L398,344"/>
  <text class="tl" x="606" y="310" fill="#8b959d">act_emb</text>
  <path class="ln" d="M466,373 L508,373"/>

  <!-- ③ inverse 带 -->
  <rect class="band" x="498" y="428" width="392" height="78" rx="10"/>
  <text class="ts" x="508" y="446" fill="#d7a13a">③ POST /stage/inverse · 6.3ms</text>

  <rect class="b" x="512" y="458" width="188" height="50" rx="8" stroke="#d7a13a" stroke-width="1.6"/>
  <text class="t" x="524" y="480">Inverse Actor</text><text class="ts" x="524" y="497">MLP 1024×3 → 高斯</text>

  <rect class="b" x="744" y="458" width="186" height="50" rx="8"/>
  <text class="t" x="756" y="480">actions</text><text class="ts" x="756" y="497">1×8×25 + log_std</text>

  <!-- z_pred → Inverse -->
  <path class="ln" d="M600,398 L600,454"/>
  <text class="tl" x="606" y="432" fill="#8b959d">z_pred</text>
  <!-- z_goal → Inverse (右走廊 x=900) -->
  <path class="ln" d="M930,175 L955,175 L955,530 L600,530 L600,514"/>
  <text class="tl" x="930" y="360" fill="#8b959d">z_goal</text>
  <!-- act_emb → Inverse (prev_act_emb, 虚线) -->
  <path class="lnd" d="M688,263 L716,263 L716,470 L700,470"/>
  <text class="tl" x="690" y="424" fill="#8b959d">prev_act_emb</text>
  <!-- Inverse → actions -->
  <path class="ln" d="M700,483 L740,483"/>

  <!-- 图例 -->
  <text class="ts" x="22" y="540">模块 → 接口: VitT+Projector = ① encode　|　Predictor = ② predict　|　Inverse Actor = ③ inverse　|　全链 = ④ pipeline</text>
  <text class="ts" x="22" y="560">中间量: 全部走 npz 袋子 /dev/shm/intact_bag_*.npz（内存盘 tmpfs，不落盘）；上一步 out_npz 直接当下一步 bag</text>
  <text class="ts" x="22" y="580">无状态: 每级只吃自己的键（pixels/action/emb/act_emb/z/z_pred/z_goal/prev_act_emb）；形状与耗时是本机实测（真实渲染帧输入）</text>
  <rect x="22" y="590" width="9" height="9" rx="2" fill="#4a9eff"/><text class="ts" x="36" y="598">ViT</text>
  <rect x="74" y="590" width="9" height="9" rx="2" fill="#8b7cf6"/><text class="ts" x="88" y="598">Projector</text>
  <rect x="156" y="590" width="9" height="9" rx="2" fill="#37c07a"/><text class="ts" x="170" y="598">Predictor</text>
  <rect x="238" y="590" width="9" height="9" rx="2" fill="#d7a13a"/><text class="ts" x="252" y="598">Inverse Actor</text>
  <rect x="344" y="590" width="9" height="9" rx="2" fill="#6b7a86"/><text class="ts" x="358" y="598">ActionEncoder</text>
</svg>

<div class="h">潜变量 t-SNE（192 维 → 2D / 3D，真数据）</div>
<div class="sub" style="margin-bottom:8px">口径：224×224×3 帧 → ViT-tiny(patch14, 192d) 输出 [257,192] token 序列 → 只取 CLS [:,0] 得 192d → Projector MLP(192→2048→192) → z/emb (192d)；t-SNE 画的是这个 projector 后的 192d 潜向量，不是裸 ViT 257 个 token；t-SNE 是可视化嵌入，不是流形坐标本身。</div>
<div class="sub" style="margin:0 0 8px">
  只看<b>类间是否分开 / 类内是否致密</b>；t-SNE 的绝对坐标没有意义。rank = 中心化后特征协方差谱熵指数（越低越塌）。
  点图可放大。数据源与帧数标在每张图标题行。
</div>
<div class="bar" style="margin-bottom:8px">
  <button id="bTsne">重算 t-SNE（真渲染 + 真画面）</button>
  <span class="k" id="tsMeta">—</span>
</div>
<div style="display:grid;grid-template-columns:1fr;gap:12px;margin-bottom:10px">
  <a id="tsMwA" target="_blank" rel="noopener"><img id="tsMw" alt="metaworld 四任务 t-SNE" style="width:100%;height:auto;border:1px solid var(--line);border-radius:10px;background:#0d1117"></a>
  <a id="tsFdA" target="_blank" rel="noopener"><img id="tsFd" alt="本工位四类画面 t-SNE" style="width:100%;height:auto;border:1px solid var(--line);border-radius:10px;background:#0d1117"></a>
</div>
<div class="k" id="tsNote"></div>

<div class="h">接口一览（点复制拿到 curl）</div>
<table id="apiTbl"><tbody></tbody></table>

<div class="h">服务返回（原文）</div>
<pre id="out">点上面任意按钮 → 这里显示服务端返回的 JSON（含耗时/原因/槽位）。</pre>

<div class="h">模块拆分调用 · ViT(Encoder) / Projector / Predictor / Inverse Actor</div>
<div class="sub" style="margin:0 0 6px">无状态：每个端点只吃一个 npz "张量袋子"，中间量按模型内部键名传；袋子落 <b>内存盘 /dev/shm</b>（tmpfs，不碰物理硬盘），JSON 只回形状/统计。</div>
<pre id="dag">…</pre>
<pre id="stagecmds"></pre>

<div class="h">命令行（可直接复制）</div>
<pre id="cmds"></pre>

</div>
<script>
const $=id=>document.getElementById(id);
const API='/space/model/api/intact';
function _fmtB(n){ return n==null?'—':((n/1048576).toFixed(1)+' MB'); }
function _ckTxt(e){ if(!e||!e.exists) return '缺失'; return (e.path||'').split('/').slice(-2).join('/')+' · '+(e.mtime||'—')+' · '+_fmtB(e.bytes); }
function _drawDq(d){
  const c=$('sDq'); if(!c) return; const ctx=c.getContext('2d');
  const W=c.width,H=c.height; ctx.clearRect(0,0,W,H);
  const xs=(d&&d.dq6)||[]; const raw=(d&&d.dq6_model)||xs; const n=6; const padL=34,padR=10,padT=16,padB=30;
  const bw=(W-padL-padR)/n; const mid=padT+(H-padT-padB)/2; const sc=(H-padT-padB)/2/0.5;
  ctx.strokeStyle='#2b333a'; ctx.beginPath(); ctx.moveTo(padL,mid); ctx.lineTo(W-padR,mid); ctx.stroke();
  ctx.font='11px ui-monospace,Menlo,monospace'; ctx.textAlign='center';
  for(let i=0;i<n;i++){
    const v=Number(xs[i]||0); const x=padL+bw*i+5; const w=bw-10;
    const h=Math.max(1,Math.min(mid-padT,Math.abs(v)*sc));
    ctx.fillStyle=v>=0?'#37c07a':'#e2574c';
    ctx.fillRect(x, v>=0?mid-h:mid, w, h);
    ctx.fillStyle='#aab4bb'; ctx.fillText('q'+(i+1), x+w/2, H-10);
    ctx.fillStyle='#dbeafe'; ctx.fillText(v.toFixed(3), x+w/2, v>=0?mid-h-4:mid+h+11);
  }
  ctx.textAlign='left'; ctx.fillStyle='#8b959d'; ctx.font='11px ui-monospace,Menlo,monospace';
  ctx.fillText('±0.5 rad', 4, padT+2);
  if(d&&d.dq6_clamped){ ctx.fillStyle='#d7a13a'; ctx.fillText('clamped', W-76, 14); }
}
function _drawChunk(d){
  const c=$('sChunk'); if(!c) return; const ctx=c.getContext('2d');
  const W=c.width,H=c.height; ctx.clearRect(0,0,W,H);
  const ch=(d&&d.action_chunk)||[]; const rows=Math.min(8,ch.length); const cols=rows?Math.min(8,ch[0].length):0;
  if(!rows||!cols){ ctx.fillStyle='#8b959d'; ctx.font='12px system-ui'; ctx.fillText('无 action_chunk',12,24); return; }
  let mx=1e-6; for(let r=0;r<rows;r++) for(let j=0;j<cols;j++) mx=Math.max(mx,Math.abs(Number(ch[r][j]||0)));
  const padL=42,padT=14,tw=W-padL-10,th=H-padT-26; const cw=tw/cols,rh=th/rows;
  ctx.font='10px ui-monospace,Menlo,monospace'; ctx.textAlign='center';
  for(let r=0;r<rows;r++) for(let j=0;j<cols;j++){
    const v=Number(ch[r][j]||0); const a=Math.min(1,Math.abs(v)/mx);
    ctx.fillStyle=v>=0?('rgba(55,192,122,'+(0.12+0.75*a)+')'):('rgba(226,87,76,'+(0.12+0.75*a)+')');
    ctx.fillRect(padL+j*cw,padT+r*rh,cw-1,rh-1);
    if(cw>34&&rh>16){ ctx.fillStyle='#e8ecef'; ctx.fillText(v.toFixed(2),padL+j*cw+cw/2,padT+r*rh+rh/2+3); }
  }
  ctx.textAlign='right'; ctx.fillStyle='#8b959d';
  for(let r=0;r<rows;r++) ctx.fillText('h'+r, padL-4, padT+r*rh+rh/2+3);
  ctx.textAlign='center'; ctx.fillStyle='#8b959d';
  for(let j=0;j<cols;j++) ctx.fillText(j<6?('q'+(j+1)):(j===6?'grip':'p'), padL+j*cw+cw/2, H-8);
}
function paintScene(d){
  if(!d||!d.ok){ $('sLearnState').textContent=(d&&d.reason)||'读不到 scene_state'; return; }
  const L=d.learn||{}, al=d.autolearn||{};
  $('sLearnState').textContent=(L.state||'—')+(L.stage?(' · '+L.stage):'')+(L.msg?(' · '+String(L.msg).slice(0,120)):'');
  $('sLearnState').className='mono '+(L.state==='error'?'bad':(L.state==='running'?'ok':''));
  let meta='round '+(L.round!=null?L.round:'—')+' / last '+(L.last_round!=null?L.last_round:'—');
  if(L.pid) meta+=' · pid '+L.pid;
  if(L.progress!=null) meta+=' · progress '+Number(L.progress).toFixed(2);
  if(al.effective_running) meta+=' · 自动调度 运行中 pid '+al.pid;
  else if(al && al.pid) meta+=' · 自动调度 已停止 (pid '+al.pid+(al.pid_alive?' alive':' dead')+')';
  $('sLearnMeta').textContent=meta;
  const td=d.teacher_data||{};
  $('sTeacher').textContent='L '+(L.left_rows!=null?L.left_rows:'—')+' / R '+(L.right_rows!=null?L.right_rows:'—')+
    (L.counts?(' · 总 '+L.counts.total):'')+(td.mtime?(' · teacher.jsonl '+_fmtB(td.bytes)+' @ '+td.mtime):'');
  const lt=d.loss_tail||{};
  const rf=(lt.right||[]).slice(-1)[0], lf=(lt.left||[]).slice(-1)[0];
  $('sLoss').textContent='R INTACT '+(rf?('loss '+rf.loss+(rf.val_mae!=null?(' val_mae '+rf.val_mae+'°'):'')):'—')+
    ' | L SmolVLA '+(lf?('loss '+lf.loss+(lf.val_mm!=null?(' val '+lf.val_mm+'mm'):'')):'—');
  const ck=d.checkpoints||{};
  $('sCkpt').textContent='INTACT: '+_ckTxt(ck.intact_scene_vit_r)+'  |  SmolVLA: '+_ckTxt(ck.smolvla_scene_head_vit_left);
  const fr=d.frenet||{};
  $('sFrenet').textContent=fr.metrics?('模型 '+_ckTxt(ck.intact_frenet)+' · 报告 '+fr.mtime+' · '+JSON.stringify(fr.metrics).slice(0,180)):('模型 '+_ckTxt(ck.intact_frenet)+' · 暂无报告');
  const li=d.last_infer||{};
  if(li && li.ok){
    $('sInferMeta').textContent=(li.side||'—')+' 臂 · 前向 '+(li.flow_ms||li.ms||'—')+' ms · 墙钟 '+(li.ms||'—')+' ms · '+(li.action_chunk_shape?JSON.stringify(li.action_chunk_shape):'')+
      ' · 输出 '+li._mtime+' ('+li._age_s+'s 前)'+(li._frame_mtime?(' · 帧 '+li._frame_mtime):'');
    $('sInferMeta').className='k '+(li._age_s>600?'warn':'');
    $('sOut').textContent=JSON.stringify(li,null,2);
    _drawDq(li); _drawChunk(li);
    const v=li._mtime_ts||Date.now()/1000;
    $('sImg').src='/space/model/api/intact/scene_image?which=current&v='+v;
    $('sGoal').src='/space/model/api/intact/scene_image?which=goal&v='+v;
  } else {
    $('sInferMeta').textContent='还没有真实推理输出';
    $('sOut').textContent=(li&&li.reason)||'等待场景页 INTACT 推理';
    _drawDq({}); _drawChunk({});
  }
}
async function sceneState(){
  try{ const r=await fetch('/space/model/api/intact/scene_state',{cache:'no-store'}); paintScene(await r.json()); }
  catch(e){ $('sLearnState').textContent='scene_state 读取失败: '+e; }
}
$('bSceneInfer').onclick=async()=>{
  const btn=$('bSceneInfer'); btn.disabled=true;
  $('sOut').textContent='… 正在用当前场景帧 + 当前关节跑 INTACT 真推理';
  try{
    let q0=null;
    try{ const a=await fetch('/space/tray/scene/arm_state?h=0',{cache:'no-store'}).then(r=>r.json());
         const pg=a.page||{}; const arm=pg.R||{}; if(Array.isArray(arm.q)) q0=arm.q; }catch(e){}
    const t0=performance.now();
    const r=await fetch('/space/model/api/intact/scene_infer',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({side:'R',q0:q0})});
    const j=await r.json(); j.__wall_ms=Math.round(performance.now()-t0);
    $('sOut').textContent=JSON.stringify(j,null,2);
    if(j.ok) await sceneState();
  }catch(e){ $('sOut').textContent='推理请求失败: '+e; }
  finally{ btn.disabled=false; }
};
sceneState(); setInterval(sceneState,2000);

/* ── 当前模型 Bishop 标架输出动画 (reports/frenet_anim.json) ── */
let FA=null, faPhase=0, faLast=0, faPlay=true;
function _faIso(p){
  /* 等距投影: x,y 平面铺开, z 轴拉高, 便于看管道+标架+高度 */
  const a=(p[0]-p[1])*0.7071;
  const b=(p[0]+p[1])*0.38 - p[2]*1.25;
  return [a,b];
}
function _faDraw(){
  const c=$('frenetCv'); if(!c) return;
  const ctx=c.getContext('2d'), W=c.width, H=c.height;
  ctx.clearRect(0,0,W,H);
  ctx.fillStyle='#0b0d0f'; ctx.fillRect(0,0,W,H);
  if(!FA||!FA.frames||!FA.frames.length){
    ctx.fillStyle='#8b959d'; ctx.font='13px system-ui'; ctx.fillText('等待 Bishop 动画数据…', 24, 32); return;
  }
  const corr=FA.corridor||[], mod=FA.model_path||[], ideal=FA.ideal_path||[];
  const all=corr.concat(mod, ideal); let loa=1e9,hia=-1e9,lob=1e9,hib=-1e9;
  all.forEach(p=>{ const q=_faIso(p); loa=Math.min(loa,q[0]); hia=Math.max(hia,q[0]); lob=Math.min(lob,q[1]); hib=Math.max(hib,q[1]); });
  const padL=34,padR=18,padT=36,padB=44;
  const sc=Math.min((W-padL-padR)/Math.max(1,hia-loa), (H-padT-padB)/Math.max(1,hib-lob));
  const ox=padL+((W-padL-padR)-sc*(hia-loa))/2 - loa*sc;
  const oy=padT+((H-padT-padB)-sc*(hib-lob))/2 + hib*sc;
  const M=(p)=>{ const q=_faIso(p); return [ox+q[0]*sc, oy-q[1]*sc]; };
  const n=FA.frames.length;
  const ph=((faPhase%n)+n)%n, i0=Math.floor(ph), frac=ph-i0, i1=(i0+1)%n;
  const f=FA.frames[i0], f2=FA.frames[i1];
  const lerp=(a,b,t)=>a.map((v,k)=>v+(Number(b[k])-v)*t);
  // 背景网格
  ctx.strokeStyle='rgba(36,42,47,.55)'; ctx.lineWidth=1;
  for(let gx=1;gx<5;gx++){ ctx.beginPath(); ctx.moveTo(padL,H-padB); ctx.lineTo(padL+(W-padL-padR)*gx/5,H-padB); ctx.stroke(); }
  function poly(pts,color,width,dash){
    if(!pts||pts.length<2) return;
    ctx.save(); ctx.strokeStyle=color; ctx.lineWidth=width; ctx.setLineDash(dash||[]);
    ctx.lineJoin='round'; ctx.lineCap='round'; ctx.beginPath();
    pts.forEach((p,k)=>{ const q=M(p); if(k===0) ctx.moveTo(q[0],q[1]); else ctx.lineTo(q[0],q[1]); });
    ctx.stroke(); ctx.restore();
  }
  poly(corr,'rgba(96,165,250,.55)',2.2,[]);              // 管道中心线
  poly(ideal,'rgba(34,211,238,.9)',1.6,[4,3]);          // 理想最佳(真值) Δ
  poly(mod,'#f59e0b',2.4,[]);                           // 当前模型输出
  // Bishop 标架三轴 (T/N/B) 画在当前参考点
  const ref=f.ref;
  function axis(vec,color,label){
    const a=M(ref); const b=M([ref[0]+vec[0]*22, ref[1]+vec[1]*22, ref[2]+vec[2]*22]);
    ctx.strokeStyle=color; ctx.fillStyle=color; ctx.lineWidth=2.2;
    ctx.beginPath(); ctx.moveTo(a[0],a[1]); ctx.lineTo(b[0],b[1]); ctx.stroke();
    const dx=b[0]-a[0], dy=b[1]-a[1], L=Math.hypot(dx,dy)||1;
    const ux=dx/L, uy=dy/L;
    ctx.beginPath(); ctx.moveTo(b[0],b[1]); ctx.lineTo(b[0]-ux*8-uy*4, b[1]-uy*8+ux*4);
    ctx.lineTo(b[0]-ux*8+uy*4, b[1]-uy*8-ux*4); ctx.closePath(); ctx.fill();
    ctx.font='11px ui-monospace,Menlo,monospace'; ctx.fillText(label, b[0]+5, b[1]-4);
  }
  axis(f.T,'#e2574c','T'); axis(f.N,'#37c07a','N'); axis(f.B,'#60a5fa','B');
  // 当前帧点: 模型输出 (实心橙) + 理想最佳 (青环)
  const pm=lerp(f.p_model, f2.p_model, frac), pi=lerp(f.p_ideal, f2.p_ideal, frac);
  let q=M(pm); ctx.fillStyle='#f59e0b'; ctx.beginPath(); ctx.arc(q[0],q[1],5,0,Math.PI*2); ctx.fill();
  ctx.strokeStyle='#fff'; ctx.lineWidth=1.2; ctx.beginPath(); ctx.arc(q[0],q[1],7.5,0,Math.PI*2); ctx.stroke();
  q=M(pi); ctx.strokeStyle='#22d3ee'; ctx.lineWidth=2; ctx.beginPath(); ctx.arc(q[0],q[1],5.5,0,Math.PI*2); ctx.stroke();
  // 画面文字
  ctx.fillStyle='#e8ecef'; ctx.font='13px system-ui'; ctx.textAlign='left';
  ctx.fillText('Bishop 标架输出 · '+(FA.model||'intact_frenet.pt'), 14, 20);
  ctx.fillStyle='#8b959d'; ctx.font='11px ui-monospace,Menlo,monospace';
  ctx.fillText('帧 '+(i0+1)+'/'+n+'  s='+Number(f.s).toFixed(1)+'mm  dN='+Number(f.dN).toFixed(2)+'  dB='+Number(f.dB).toFixed(2), 14, H-10);
  // 图例
  const lx=W-220, ly=18;
  const leg=[['#60a5fa','管道中心线 γ(s)'],['#f59e0b','当前模型输出 Δ'],['#22d3ee','理想最佳(真值) Δ']];
  leg.forEach((it,k)=>{ ctx.strokeStyle=it[0]; ctx.lineWidth=2.2; ctx.beginPath(); ctx.moveTo(lx,ly+k*15); ctx.lineTo(lx+18,ly+k*15); ctx.stroke();
    ctx.fillStyle='#8b959d'; ctx.font='11px system-ui'; ctx.fillText(it[1], lx+24, ly+k*15+4); });
  // 当前帧 Δ 数值
  const pd=f.pred_delta||[], gd=f.gt_delta||[];
  $('frenetLegend').textContent='帧 '+(i0+1)+'/'+n+' · s='+Number(f.s).toFixed(2)+' / L='+Number(f.L).toFixed(1)+
    ' · dN='+Number(f.dN).toFixed(2)+' dB='+Number(f.dB).toFixed(2)+
    ' · 模型Δ=['+pd.map(v=>Number(v).toFixed(2)).join(', ')+']'+
    ' · 理想Δ=['+gd.map(v=>Number(v).toFixed(2)).join(', ')+']'+
    ' · 误差 axial '+Number(f.err_axial_mm).toFixed(2)+'mm / radial '+Number(f.err_radial_mm).toFixed(2)+'mm';
}
function faTick(ts){
  if(!FA) return;
  if(faPlay){ if(!faLast) faLast=ts; const dt=Math.min(0.08,(ts-faLast)/1000); faLast=ts; faPhase=(faPhase+dt*5)%FA.frames.length; }
  else faLast=ts;
  _faDraw();
  requestAnimationFrame(faTick);
}
$('bFrenetPlay').onclick=()=>{ faPlay=!faPlay; $('bFrenetPlay').textContent=faPlay?'暂停':'播放'; };
async function loadFrenetAnim(){
  try{
    const r=await fetch('/space/reports/frenet_anim.json',{cache:'no-store'});
    const d=await r.json();
    if(!d.ok){ $('frenetMeta').textContent='Bishop 动画数据不可用: '+(d.reason||'—'); return; }
    FA=d; faPhase=0; faLast=0;
    const m=d.metrics||{};
    $('frenetMeta').textContent='当前模型 '+d.model+' · '+String(d.frame||'bishop').toUpperCase()+' 标架 · '+d.n_frames+
      ' 帧最佳验证窗口（理想最佳值口径）· axial '+m.axial_mae_mm+'mm / radial '+m.radial_mae_mm+'mm / rot '+m.rot_mae_deg+
      '° · 源 '+d.source+' · 生成 '+d.generated_at;
    $('bFrenetPlay').disabled=false;
    requestAnimationFrame(faTick);
  }catch(e){ $('frenetMeta').textContent='Bishop 动画加载失败: '+e; }
}
$('bFrenetPlay').disabled=true;
loadFrenetAnim();
let lastTs=null;

function age(t){ if(!t) return '—'; const d=(Date.now()-new Date(t.replace(/-/g,'/')).getTime())/1000;
  return d<0?'—':(d<60?Math.round(d)+' 秒前':(d<3600?Math.round(d/60)+' 分钟前':Math.round(d/3600)+' 小时前')); }

function paint(s){
  $('clock').textContent='刷新 '+new Date().toLocaleTimeString('zh-CN',{hour12:false});
  $('dot').className='dot '+(s&&s.ok?'on':'off');
  if(!s||!s.ok){ $('mState').textContent='离线'; $('mState').className='v bad';
    $('mStateWhy').textContent='模型进程未启动'; return; }
  $('mState').textContent = s.trained?'已就绪':(s.loaded?'未就绪':'未加载');
  $('mState').className='v '+(s.trained?'ok':(s.loaded?'warn':'bad'));
  $('mStateWhy').textContent = s.reason?String(s.reason).slice(0,80):('加载 '+s.load_s+'s');
  $('mCalls').textContent=(s.calls||0)+' / '+(s.ok_calls||0)+' / '+(s.err_calls||0);
  $('mLast').textContent=s.last_ts?('末次 '+s.last_ts+'（'+age(s.last_ts)+'）'):'暂无调用';
  $('mMs').textContent=s.last_ms!=null?(s.last_ms+' ms'):'—';
  $('mMs').className='v '+(s.last_ms!=null&&s.last_ms>500?'warn':'');
  $('mShape').textContent=s.last_shape?('chunk '+JSON.stringify(s.last_shape)):'';
  $('mVram').textContent=s.vram?(s.vram.alloc_mb+' MB'):'—';
  $('mUp').textContent=s.vram?('峰值 '+s.vram.peak_mb+' / 总 '+s.vram.total_mb+' MB'):'';
  $('rCkpt').textContent=s.ckpt_realpath||s.ckpt||'—（按 policy_name 解析）';
  $('rCkptMeta').textContent=(s.ckpt_mtime||'—')+'  ·  '+(s.ckpt_bytes?(s.ckpt_bytes/1048576).toFixed(1)+' MB':'—');
  $('rTask').textContent=(s.task||'—')+'  ·  '+(s.device||'—')+'  ·  pid '+(s.pid||'—')+'  ·  策略 '+(s.policy_name||'—');
  $('rDims').textContent=s.dims&&Object.keys(s.dims).length?JSON.stringify(s.dims):'—';
  $('rHome').textContent=s.ckpt_home||'—';
  const bg=s.bags||{};
  $('rBags').textContent=(bg.dir||'—')+' · '+bg.files+' 份 / '+bg.mb+' MB · 剩余 '+bg.free_mb+' / '+bg.total_mb+' MB（tmpfs，不落盘）';
  $('rErr').textContent=s.last_err||'—';
  $('rErr').className='mono '+(s.last_err?'bad':'');
}

let _regen=false, _lastTs=0;
async function tsne(){
  const M=$('tsMeta'), N=$('tsNote');
  try{
    const r=await fetch('/space/model/api/intact/tsne',{cache:'no-store'});
    const d=await r.json();
    if(!d.panels){ M.textContent = d.reason||'还没算过'; N.textContent=''; return; }
    const mw=d.panels.metaworld, fd=d.panels.field;
    if(mw){ $('tsMw').src=mw.png_url; $('tsMwA').href=mw.png_url; }
    else { $('tsMw').style.display='none'; }
    if(fd){ $('tsFd').src=fd.png_url; $('tsFdA').href=fd.png_url; $('tsFd').style.display=''; }
    else { $('tsFd').style.display='none'; }
    M.textContent = (mw?('metaworld rank '+mw.rank_eff+' · n='+mw.n):'') +
                    (fd?('　|　本工位 rank '+fd.rank_eff+' · n='+fd.n):'') +
                    '　·　'+(d.ts_str||'') + (d.running?'　·　重算中…':'');
    if(d.running){ _regen=true; N.textContent='重算中… '+(d.ts_str||''); }
    else if(_regen){ _regen=false; N.textContent='已重算完成 · '+(d.ts_str||'')+'（图已更新）'; }
    else if(!_regen){ N.textContent = '源: '+(mw?mw.source:'')+' '+(fd?('| '+fd.source):''); }
    _lastTs = d.ts||0;
  }catch(e){ M.textContent='读不到 t-SNE 元数据'; }
}
$('bTsne').onclick=async()=>{
  const N=$('tsNote'); N.textContent='已提交, 约 60s…'; _regen=true;
  try{
    const r=await fetch('/space/model/api/intact/tsne/regen',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({per_class:40})});
    const d=await r.json();
    N.textContent = d.ok?('重算中 pid '+d.pid+' ('+(d.per_class||40)+' 帧/类), 完成后自动刷新'):('失败: '+(d.reason||''));
    const t0=Date.now();
    const iv=setInterval(async()=>{
      await tsne();
      if(!_regen || Date.now()-t0>240000){ clearInterval(iv); }
    },3000);
  }catch(e){ N.textContent='提交失败: '+e; }
};
tsne();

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
    if(j.__wall_ms>3000) $('out').textContent='… 仍在等（预热首次加载 10~60s，别刷新）';
    $('out').textContent=JSON.stringify(j,null,2);
  }catch(e){ $('out').textContent='请求失败: '+e; }
  status();
}

$('bWarm').onclick=()=>{ $('bWarm').disabled=true; call('/warmup');
  setTimeout(()=>{$('bWarm').disabled=false;},120000); };
$('bSelf').onclick=()=>call('/selftest');
$('bInfer').onclick=()=>call('/infer',{horizon:8});
$('bReset').onclick=()=>{ if(confirm('释放模型？下次要重新加载（10~60s）')) call('/reset'); };

const cmds=[
 '# 状态',
 'curl -s http://10.163.146.76:8888/space/model/api/intact/status | python3 -m json.tool',
 '# 加载权重',
 "curl -s -X POST http://10.163.146.76:8888/space/model/api/intact/warmup | python3 -m json.tool",
 '# 推理一次（有真实输入时）',
 "curl -s -X POST http://10.163.146.76:8888/space/model/api/intact/infer -H 'Content-Type: application/json' -d '{\"input_npz\":\"/path/intact_input.npz\",\"horizon\":8}'"
].join('\n');
$('cmds').textContent=cmds;

async function dag(){
  try{
    const r=await fetch('/space/model/api/intact/stage/graph',{cache:'no-store'});
    const j=await r.json();
    $('dag').textContent=(j.graph||[]).map(g=>
      g.stage.padEnd(9)+'| '+g.module+'\n         in  '+
      Object.entries(g.in).map(([k,v])=>k+' '+v).join(', ')+
      (g.opt_in?('\n         opt '+Object.entries(g.opt_in).map(([k,v])=>k+' '+v).join(', ')):'')+
      '\n         out '+Object.entries(g.out).map(([k,v])=>k+' '+v).join(', ')+
      '\n         src '+g.src).join('\n\n');
  }catch(e){ $('dag').textContent='图读取失败: '+e; }
}
dag();

const base='http://10.163.146.76:8888/space/model/api/intact';
const APIROWS=[
 ['GET','/stage/graph','—','模块图: 每级 in/out 形状 + 源码行号','curl -s '+base+'/stage/graph'],
 ['POST','/stage/encode','pixels (+action)','emb [1,3,192] · act_emb [1,3,192]','curl -s -X POST '+base+'/stage/encode -H \'Content-Type: application/json\' -d \'{"bag":"/dev/shm/intact_bag_input.npz"}\''],
 ['POST','/stage/predict','emb, act_emb','delta · z_pred [1,3,192]','curl -s -X POST '+base+'/stage/predict -H \'Content-Type: application/json\' -d \'{"bag":"/dev/shm/intact_bag_encode_xxx.npz"}\''],
 ['POST','/stage/inverse','z, z_goal, prev_act_emb','action_mean [1,25] · log_std','curl -s -X POST '+base+'/stage/inverse -H \'Content-Type: application/json\' -d \'{"bag":"/dev/shm/intact_bag_inverse_input.npz","mode":"goal","steps_remaining":8}\''],
 ['POST','/pipeline','pixels, goal','actions [1,8,25] + z_t/z_goal','curl -s -X POST '+base+'/pipeline -H \'Content-Type: application/json\' -d \'{"bag":"/dev/shm/intact_bag_input.npz","horizon":8}\''],
 ['GET','/status','—','加载态/ckpt/显存/调用计数/内存盘','curl -s '+base+'/status'],
 ['POST','/warmup','—','加载权重（幂等）','curl -s -X POST '+base+'/warmup'],
];
(function(){
  const tb=document.querySelector('#apiTbl tbody');
  tb.innerHTML=APIROWS.map((r,i)=>`<tr>
    <td class="mono" style="width:70px">${r[0]}</td>
    <td class="mono" style="width:150px">${r[1]}</td>
    <td class="mono">${r[2]}</td>
    <td class="mono">${r[3]}</td>
    <td style="width:70px"><button class="cp" data-i="${i}" style="border:1px solid var(--line);border-radius:6px;padding:3px 8px">复制</button></td>
  </tr>`).join('');
  tb.querySelectorAll('button.cp').forEach(b=>b.onclick=()=>{
    const c=APIROWS[+b.dataset.i][4];
    navigator.clipboard.writeText(c).then(()=>{b.textContent='已复制';setTimeout(()=>b.textContent='复制',1200);},
      ()=>{prompt('复制这段:',c);});
  });
})();
const stageCmds=[
'# 0) 看模块图 + 每级输入输出形状',
'curl -s '+base+'/stage/graph | python3 -m json.tool',
'',
'# 1) ViT + Projector：pixels[B,T,3,H,W] → emb[B,T,D]',
"curl -s -X POST "+base+"/stage/encode -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/intact_bag_input.npz\"}'",
'',
'# 2) Predictor：emb + act_emb → delta / z_pred[B,T,D]',
"curl -s -X POST "+base+"/stage/predict -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/intact_bag_encode_<时间戳>.npz\"}'",
'',
'# 3) Inverse Actor：z + z_next(或 z_goal) + prev_act_emb → action_mean[A]',
"curl -s -X POST "+base+"/stage/inverse -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/intact_bag_inverse_input.npz\",\"mode\":\"goal\",\"steps_remaining\":8}'",
'',
'# 4) 整链（官方 get_action）：pixels + goal → actions[B,horizon,A] + z_t/z_goal',
"curl -s -X POST "+base+"/pipeline -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/intact_bag_input.npz\",\"horizon\":8}'"
].join('\n');
$('stagecmds').textContent=stageCmds;

status(); setInterval(status,2000);

/* ── 影子模式: 7盘实时 (frenet_shadow_live.json) + 同口径评估 (frenet_shadow_eval.json) ── */
let SH_LIVE=null, SH_EVAL=null, SH_EVAT=0;
function _shE(e){ return e ? (e.axial_mm.toFixed(2)+' / '+e.radial_mm.toFixed(2)+' / '+e.rot_deg.toFixed(2)) : '—'; }
function _shDraw(){
  const c=document.getElementById('shCv'); if(!c) return;
  const ctx=c.getContext('2d'); const W=c.width, H=c.height;
  ctx.clearRect(0,0,W,H); ctx.fillStyle='#0b0f14'; ctx.fillRect(0,0,W,H);
  const ex=SH_EVAL && SH_EVAL.example;
  if(!ex || !ex.curve || ex.curve.length<2){
    ctx.fillStyle='#7f8c9a'; ctx.font='13px monospace'; ctx.fillText('同口径评估数据等待 7 盘实采轨迹…', 14, 26); return;
  }
  const cur=ex.curve; let lo=1e9, hi=-1e9;
  for(const p of cur){ lo=Math.min(lo,p.gt[0],p.pred[0]); hi=Math.max(hi,p.gt[0],p.pred[0]); }
  if(hi-lo<5){ const m=(hi+lo)/2; lo=m-5; hi=m+5; }
  const pad=26, X=i=>pad+(W-pad-10)*i/(cur.length-1), Y=v=>H-pad-(H-pad-16)*(v-lo)/(hi-lo);
  ctx.strokeStyle='#22303c'; ctx.beginPath(); ctx.moveTo(pad,16); ctx.lineTo(pad,H-pad); ctx.lineTo(W-10,H-pad); ctx.stroke();
  ctx.fillStyle='#7f8c9a'; ctx.font='11px monospace';
  ctx.fillText('Δs(mm/拍)  '+hi.toFixed(1), 4, 14); ctx.fillText(lo.toFixed(1), 4, H-pad+12);
  ctx.strokeStyle='#35d0ff'; ctx.lineWidth=1.6; ctx.beginPath();
  cur.forEach((p,i)=>{ const x=X(i), y=Y(p.gt[0]); i?ctx.lineTo(x,y):ctx.moveTo(x,y); }); ctx.stroke();
  ctx.strokeStyle='#ff9d42'; ctx.lineWidth=1.6; ctx.beginPath();
  cur.forEach((p,i)=>{ const x=X(i), y=Y(p.pred[0]); i?ctx.lineTo(x,y):ctx.moveTo(x,y); }); ctx.stroke();
}
async function shadowTick(){
  try{
    const r=await fetch('/space/reports/frenet_shadow_live.json',{cache:'no-store'});
    const d=await r.json(); SH_LIVE=d;
    const m=d.metrics||{};
    const ageS=Math.max(0,Math.round(Date.now()/1000-(d.t||0)));
    document.getElementById('shMeta').textContent='采集 '+d.ts+' · '+(d.busy?'7盘运行中':'静置')+' · ring '+d.ring+
      ' · tag '+(d.tag||'—')+' · 帧龄 '+ageS+'s · 样本 '+d.n_samples;
    const fr=(d.frames||[]); const last=fr.length?fr[fr.length-1]:null;
    const lines=[];
    lines.push('在线(安全通道中心线口径) n='+d.n_samples+'  [轴向 / 径向 / 旋转°, mm, deg]');
    lines.push('  model     '+_shE(m.model));
    lines.push('  zero      '+_shE(m.zero));
    lines.push('  last_prev '+_shE(m.last_prev));
    lines.push('  世界系 位移误差 mm: model '+(m.world_err_mm!=null?m.world_err_mm.toFixed(2):'—')+
      ' | zero '+(m.world_err_zero_mm!=null?m.world_err_zero_mm.toFixed(2):'—')+
      ' | last_prev '+(m.world_err_last_prev_mm!=null?m.world_err_last_prev_mm.toFixed(2):'—'));
    if(last){
      lines.push('');
      lines.push('最新一拍 '+last.side+' '+last.ring+' piece#'+last.piece);
      lines.push('  真值 Δ = ['+last.act.map(v=>v.toFixed(3)).join(', ')+']');
      lines.push('  预测 Δ = ['+last.pred.map(v=>v.toFixed(3)).join(', ')+']');
      lines.push('  误差   '+_shE(last.err));
    }
    const ev=SH_EVAL;
    if(ev && ev.metrics && ev.metrics.model){
      const em=ev.metrics;
      lines.push('');
      lines.push('同口径(实采轨迹平滑中心线) '+ev.n_segments+' 段 / '+ev.n_samples+' 样本  [轴向/径向/旋转]');
      lines.push('  model     '+_shE(em.model));
      lines.push('  zero      '+_shE(em.zero));
      lines.push('  last_prev '+_shE(em.last_prev));
    }
    document.getElementById('shOut').textContent=lines.join('\n');
    document.getElementById('shLeg').textContent=last?('最新: '+last.side+' '+last.ring+' · 预测Δ按 dt_train='+d.dt_train+'s 归一后乘 dt 换算到本拍 · JSONL '+d.jsonl+' · 只读影子, 不参与控制'):'等待下一拍…';
    _shDraw();
    if(Date.now()-SH_EVAT>4000){
      SH_EVAT=Date.now();
      try{ const r2=await fetch('/space/reports/frenet_shadow_eval.json',{cache:'no-store'}); SH_EVAL=await r2.json(); }catch(e){}
    }
  }catch(e){
    const el=document.getElementById('shMeta'); if(el) el.textContent='影子数据未就绪: '+e;
  }
}
shadowTick(); setInterval(shadowTick,1500);
</script></body></html>
"""


def page_bytes() -> bytes:
    return PAGE.encode("utf-8")

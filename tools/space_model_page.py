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
<title>模型服务 · INTACT (L4)</title>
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
</style></head><body><div class="w">

<div style="font-size:12.5px;margin-bottom:8px"><a href="/space/model" style="color:#7fa8d0;text-decoration:none">‹ 模型总览</a></div>
<h1><span id="dot" class="dot"></span>INTACT 模型服务 (L4)</h1>
<div class="sub">独立进程 · 内部 unix socket（不占端口） · 本页 <span class="mono">/space/model/intact</span> · <span id="clock">—</span></div>

<div class="grid">
  <div class="card"><div class="k">权重</div><div class="v" id="mState">—</div><div class="k" id="mStateWhy"></div></div>
  <div class="card"><div class="k">调用 / 成功 / 失败</div><div class="v" id="mCalls">—</div><div class="k" id="mLast">—</div></div>
  <div class="card"><div class="k">单次延迟</div><div class="v" id="mMs">—</div><div class="k" id="mShape">—</div></div>
  <div class="card"><div class="k">显存</div><div class="v" id="mVram">—</div><div class="k" id="mUp">—</div></div>
</div>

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
</script></body></html>
"""


def page_bytes() -> bytes:
    return PAGE.encode("utf-8")

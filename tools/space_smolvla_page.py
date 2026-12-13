# -*- coding: utf-8 -*-
"""🧠 /space/model/smolvla 页面 — SmolVLA + LeWorldModel 模型服务 (L3) 的只读跟随页 + 按钮。

与 INTACT 详情页同一套口径 (老倪的页面规矩):
  · 极简一屏、字少不挤、手机能点
  · 每个数字带来源/时间; 按钮点了必有结果 (服务端原文 JSON 全打出来)
  · 可复制: ckpt 路径、curl 命令都带「复制」
  · 只轮询 /space/model/api/smolvla/status, 不刷新整页、不动别人页面
"""

PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>模型服务 · SmolVLA + LeWM (L3)</title>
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
<h1><span id="dot" class="dot"></span>SmolVLA + LeWorldModel 模型服务 (L3)</h1>
<div class="sub">独立进程 · 内部 unix socket（不占端口） · 本页 <span class="mono">/space/model/smolvla</span> · <span id="clock">—</span></div>

<div class="grid">
  <div class="card"><div class="k">权重</div><div class="v" id="mState">—</div><div class="k" id="mStateWhy"></div></div>
  <div class="card"><div class="k">调用 / 成功 / 失败</div><div class="v" id="mCalls">—</div><div class="k" id="mLast">—</div></div>
  <div class="card"><div class="k">单次延迟</div><div class="v" id="mMs">—</div><div class="k" id="mChunk">—</div></div>
  <div class="card"><div class="k">显存</div><div class="v" id="mVram">—</div><div class="k" id="mUp">—</div></div>
</div>

<div class="card" style="margin-bottom:14px">
  <div class="k">L3 粗意图 → ss_mani11 in3　<span id="iState" class="warn">—</span>
    <span class="k" id="iAge" style="float:right"></span></div>
  <div class="v" id="iNorm" style="font-size:19px">—</div>
  <div class="k mono" id="iDetail" style="margin-top:4px">—</div>
</div>

<table>
  <tr><td>权重目录</td><td class="mono" id="rCkpt">—</td></tr>
  <tr><td>权重时间 / 大小</td><td class="mono" id="rCkptMeta">—</td></tr>
  <tr><td>参数 / 设备</td><td class="mono" id="rParam">—</td></tr>
  <tr><td>维度</td><td class="mono" id="rDims">—</td></tr>
  <tr><td>动作口径</td><td class="mono" id="rSpace">—</td></tr>
  <tr><td>中间量（内存盘）</td><td class="mono" id="rBags">—</td></tr>
  <tr><td>最近错误</td><td class="mono" id="rErr">—</td></tr>
</table>

<div class="bar">
  <button class="p" id="bWarm">预热（加载权重）</button>
  <button id="bSelf">自检</button>
  <button id="bSample">取一帧真数据</button>
  <button id="bInfer">推理一次</button>
  <button id="bReset">重置</button>
</div>

<div class="h">架构图 · 3 个模块 / 5 个接口</div>
<svg viewBox="0 0 980 580" style="width:100%;height:auto;border:1px solid var(--line);border-radius:12px;background:#0b0d0f">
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

  <rect class="bnd" x="8" y="10" width="964" height="540" rx="14"/>
  <text class="ts" x="22" y="32" fill="#9aa5ad">④ POST /pipeline　encode → DiT head（+可选 LeWM）　实测 954ms（encode 826 + head 9 + lew 51）</text>

  <!-- ① encode -->
  <rect class="band" x="20" y="44" width="940" height="140" rx="10"/>
  <text class="ts" x="30" y="62" fill="#4a9eff">① POST /stage/encode · 826~1368ms（VLM 是瓶颈）</text>

  <rect class="b" x="34" y="76" width="190" height="48" rx="8"/>
  <text class="t" x="46" y="97">image</text><text class="ts" x="46" y="114">[3,480,480] 0..1</text>

  <rect class="b" x="268" y="76" width="212" height="48" rx="8" stroke="#4a9eff" stroke-width="1.6"/>
  <text class="t" x="280" y="97">SmolVLM2-500M</text><text class="ts" x="280" y="114">SigLIP + 语言 + expert</text>

  <rect class="b" x="524" y="76" width="204" height="48" rx="8"/>
  <text class="t" x="536" y="97">embeds</text><text class="ts" x="536" y="114">[1,1135,960]</text>

  <rect class="b" x="34" y="138" width="190" height="34" rx="8"/>
  <text class="t" x="46" y="159" style="font-size:12.5px">instruction（文字）</text>

  <path class="ln"  d="M224,100 L264,100"/>
  <path class="ln"  d="M480,100 L520,100"/>
  <path class="lnd" d="M224,155 L250,155 L250,124"/>

  <!-- ③ policy -->
  <rect class="band" x="20" y="196" width="940" height="118" rx="10"/>
  <text class="ts" x="30" y="214" fill="#37c07a">③ POST /stage/policy · 9~52ms（flow matching 2 步）</text>

  <rect class="b" x="34" y="228" width="190" height="48" rx="8"/>
  <text class="t" x="46" y="249">embeds</text><text class="ts" x="46" y="266">上一步 out_npz</text>

  <rect class="b" x="268" y="228" width="212" height="48" rx="8" stroke="#37c07a" stroke-width="1.6"/>
  <text class="t" x="280" y="249">DiT action head</text><text class="ts" x="280" y="266">flow matching · chunk 7</text>

  <rect class="b" x="524" y="228" width="204" height="48" rx="8"/>
  <text class="t" x="536" y="249">actions</text><text class="ts" x="536" y="266">[1,7,4] 归一化口径</text>

  <path class="lnd" d="M626,124 L626,190 L129,190 L129,224"/>
  <text class="tl" x="640" y="186" fill="#8b959d">同一步的 out_npz</text>
  <path class="ln"  d="M224,252 L264,252"/>
  <path class="ln"  d="M480,252 L520,252"/>

  <!-- ② lew -->
  <rect class="band" x="20" y="336" width="940" height="150" rx="10"/>
  <text class="ts" x="30" y="354" fill="#8b7cf6">② POST /stage/lew · 37~51ms（世界模型，可选）</text>

  <rect class="b" x="34" y="368" width="190" height="48" rx="8"/>
  <text class="t" x="46" y="389">init_frame</text><text class="ts" x="46" y="406">[3,480,480]</text>

  <rect class="b" x="268" y="364" width="212" height="62" rx="8" stroke="#8b7cf6" stroke-width="1.6"/>
  <text class="t" x="280" y="384">LeWorldModel</text><text class="ts" x="280" y="401">SigLIP CLS → projector</text><text class="ts" x="280" y="417">→ ARPredictor 6 层 · adaln</text>

  <rect class="b" x="524" y="368" width="204" height="48" rx="8"/>
  <text class="t" x="536" y="389">rollout_emb</text><text class="ts" x="536" y="406">[1,8,192] 潜在序列</text>

  <rect class="b" x="34" y="430" width="190" height="34" rx="8"/>
  <text class="t" x="46" y="451" style="font-size:12.5px">actions_hist（7×4）</text>

  <path class="ln"  d="M224,392 L264,392"/>
  <path class="ln"  d="M480,392 L520,392"/>
  <path class="lnd" d="M224,447 L250,447 L250,424"/>
  <path class="lnd" d="M626,276 L626,312 L374,312 L374,364"/>
  <text class="tl" x="640" y="308" fill="#8b959d">把动作序列喂世界模型，看未来潜在</text>

  <text class="ts" x="22" y="508">模块 → 接口: SmolVLM2 = ① encode　|　DiT head = ③ policy　|　LeWorldModel = ② lew　|　全链 = ④ pipeline</text>
  <text class="ts" x="22" y="528">中间量: npz 袋子 /dev/shm/smolvla_bag_*.npz（内存盘）；上一步 out_npz 直接当下一步 bag</text>
  <text class="ts" x="22" y="546">真数据: POST /sample 从训练同域数据集取 mp4 真帧 + parquet 39D 状态 + 真值动作（不造数据）</text>
  <rect x="22" y="552" width="9" height="9" rx="2" fill="#4a9eff"/><text class="ts" x="36" y="560">SmolVLM2</text>
  <rect x="104" y="552" width="9" height="9" rx="2" fill="#37c07a"/><text class="ts" x="118" y="560">DiT head</text>
  <rect x="186" y="552" width="9" height="9" rx="2" fill="#8b7cf6"/><text class="ts" x="200" y="560">LeWorldModel</text>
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
const API='/space/model/api/smolvla';
const $=id=>document.getElementById(id);
let lastBag=null, lastTs=null;

function age(t){ if(!t) return '—'; const d=(Date.now()-new Date(t.replace(/-/g,'/')).getTime())/1000;
  return d<0?'—':(d<60?Math.round(d)+' 秒前':(d<3600?Math.round(d/60)+' 分钟前':Math.round(d/3600)+' 小时前')); }

function paint(s){
  $('clock').textContent='刷新 '+new Date().toLocaleTimeString('zh-CN',{hour12:false});
  $('dot').className='dot '+(s&&s.ok?'on':'off');
  if(!s||!s.ok){ $('mState').textContent='离线'; $('mState').className='v bad';
    $('mStateWhy').textContent=(s&&s.reason)?String(s.reason).slice(0,90):'模型进程未启动';
    return; }
  $('mState').textContent = s.loaded?'已就绪':'未加载';
  $('mState').className='v '+(s.loaded?'ok':(s.loading?'warn':'bad'));
  $('mStateWhy').textContent = s.reason?String(s.reason).slice(0,90):(s.load_s?('加载 '+s.load_s+'s'):'');
  $('mCalls').textContent=(s.calls||0)+' / '+(s.ok_calls||0)+' / '+(s.err_calls||0);
  $('mLast').textContent=s.last_ts?('末次 '+s.last_ts+'（'+age(s.last_ts)+'）'):'暂无调用';
  $('mMs').textContent=s.last_ms!=null?(s.last_ms+' ms'):'—';
  $('mMs').className='v '+(s.last_ms!=null&&s.last_ms>300?'warn':'');
  $('mChunk').textContent=s.last_chunk_ms?('整块重算 '+s.last_chunk_ms+' ms'):'队列命中（毫秒级）';
  $('mVram').textContent=s.vram?(s.vram.alloc_mb+' MB'):'—';
  $('mUp').textContent=s.vram?('峰值 '+s.vram.peak_mb+' / 总 '+s.vram.total_mb+' MB'):'';
  $('rCkpt').textContent=s.ckpt_realpath||s.ckpt||'—';
  $('rCkptMeta').textContent=(s.ckpt_mtime||'—')+'  ·  '+(s.ckpt_bytes?(s.ckpt_bytes/1048576).toFixed(1)+' MB':'—');
  $('rParam').textContent=(s.params_m||'—')+' M 参数  ·  '+(s.device||'—');
  const d=s.dims||{};
  $('rDims').textContent=Object.keys(d).length?('action_dim '+d.action_dim+' · chunk '+d.chunk_size+
    ' · state '+(d.state_dim||'—')+' · 图像 '+JSON.stringify(d.image_size)+' · VLM '+d.vlm+
    ' · LeWM hidden '+d.lew_hidden+'×'+d.lew_layers+' 层 · flow '+(d.flow_steps||'—')+' 步'):'—';
  $('rSpace').textContent=d.action_space||'—';
  const bg=s.bags||{};
  $('rBags').textContent=(bg.dir||'—')+' · '+bg.files+' 份 / '+bg.mb+' MB · 剩余 '+bg.free_mb+' / '+bg.total_mb+' MB（tmpfs，不落盘）';
  $('rErr').textContent=s.last_err||'—';
  $('rErr').className='mono '+(s.last_err?'bad':'');
}

async function status(){
  try{ const r=await fetch(API+'/status',{cache:'no-store'}); paint(await r.json()); }
  catch(e){ paint(null); }
  try{ const r2=await fetch('/space/model/api/l3intent',{cache:'no-store'}); paintIntent(await r2.json()); }
  catch(e){ paintIntent(null); }
}

function paintIntent(d){
  const st=$('iState'), vr=$('iNorm'), dt=$('iDetail'), ag=$('iAge');
  if(!d||d.ok===false||!d.intent){
    st.textContent='无意图'; st.className='warn';
    vr.textContent='—'; vr.className='v';
    dt.textContent=(d&&d.reason)?String(d.reason).slice(0,110):'意图文件不存在或不可读';
    ag.textContent=''; return;
  }
  const fresh=!!d._fresh;
  st.textContent = fresh?('在位 · '+d.source||'') : 'STALE';
  st.className = fresh?'ok':'bad';
  const i=d.intent||{};
  vr.textContent = (i.delta_to_goal_mm?('到目标 '+Math.round(i.norm_mm)+' mm'):'—');
  vr.className='v '+(fresh?'':'bad');
  const ax=(i.delta_to_goal_mm||[]).map((v,k)=>['x','y','z'][k]+' '+v.toFixed(1)).join(' · ');
  const step=(i.delta_step_m||[]).slice(0,3).map(v=>(v*1000).toFixed(2)).join(' / ');
  const tgt=(i.target_xyz_mm||[]).map(v=>v.toFixed(1)).join(', ');
  dt.textContent = ax+'  |  每拍步长 '+step+' mm  |  期望误差 ±'+i.err_expected_mm+' mm  |  目标 '+(tgt||'—');
  ag.textContent = (d._age_s!=null?('帧龄 '+d._age_s+'s / TTL '+d._ttl_s+'s · '+d.ts_str):'');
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
  setTimeout(()=>{$('bWarm').disabled=false;},180000); };
$('bSelf').onclick=()=>call('/selftest');
$('bSample').onclick=async()=>{ const j=await call('/sample',{episode:0,frame:40}); if(j&&j.bag) lastBag=j.bag; };
$('bInfer').onclick=async()=>{
  if(!lastBag){ const j=await call('/sample',{episode:0,frame:40}); if(!j||!j.bag) return; }
  call('/infer',{bag:lastBag});
};
$('bReset').onclick=()=>{ if(confirm('释放模型？下次要重新加载（25~30s）')) call('/reset'); };

const base='http://10.163.146.76:8888/space/model/api/smolvla';
$('cmds').textContent=[
 '# 状态',
 'curl -s '+base+'/status | python3 -m json.tool',
 '# 加载权重（幂等）',
 'curl -s -X POST '+base+'/warmup | python3 -m json.tool',
 '# 取一帧真数据（训练同域数据集 ep0/frame40）',
 "curl -s -X POST "+base+"/sample -H 'Content-Type: application/json' -d '{\"episode\":0,\"frame\":40}' | python3 -m json.tool",
 '# 按 select_action 口径推理一次（含动作队列）',
 "curl -s -X POST "+base+"/infer -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/smolvla_bag_sample_xxx.npz\"}' | python3 -m json.tool"
].join('\n');

async function dag(){
  try{
    const r=await fetch(API+'/stage/graph',{cache:'no-store'});
    const j=await r.json();
    $('dag').textContent=(j.graph||[]).map(g=>
      g.stage.padEnd(9)+'| '+g.module+'\n         in  '+
      Object.entries(g.in).map(([k,v])=>k+' '+v).join(', ')+
      (g.json_in?('\n         json '+Object.entries(g.json_in).map(([k,v])=>k+' '+v).join(', ')):'')+
      '\n         out '+Object.entries(g.out).map(([k,v])=>k+' '+v).join(', ')+
      '\n         src '+g.src).join('\n\n')+
      '\n\n传输: '+(j.transport||'')+'\n诚实: '+(j.honesty||'');
  }catch(e){ $('dag').textContent='图读取失败: '+e; }
}
dag();

const APIROWS=[
 ['GET','/stage/graph','—','模块图: 每级 in/out 形状 + 源码位置','curl -s '+base+'/stage/graph'],
 ['POST','/stage/encode','image (+instruction)','embeds [1,N,960]（VLM token 序列）',"curl -s -X POST "+base+"/stage/encode -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/smolvla_bag_sample_xxx.npz\"}'"],
 ['POST','/stage/lew','init_frame, actions','rollout_emb [1,T+1,192] + drift',"curl -s -X POST "+base+"/stage/lew -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/smolvla_bag_lewtest.npz\"}'"],
 ['POST','/stage/policy','embeds (+state)','actions [1,7,4]（归一化口径）',"curl -s -X POST "+base+"/stage/policy -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/smolvla_bag_encode_xxx.npz\"}'"],
 ['POST','/pipeline','image (+state)','actions + encode_ms/head_ms/lew',"curl -s -X POST "+base+"/pipeline -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/smolvla_bag_sample_xxx.npz\"}'"],
 ['POST','/sample','episode, frame','真数据 bag（图像+39D状态+真值动作）',"curl -s -X POST "+base+"/sample -H 'Content-Type: application/json' -d '{\"episode\":0,\"frame\":40}'"],
 ['POST','/infer','bag','一步动作 + 队列状态 + 耗时',"curl -s -X POST "+base+"/infer -H 'Content-Type: application/json' -d '{\"bag\":\"/dev/shm/smolvla_bag_sample_xxx.npz\"}'"],
 ['GET','/status','—','加载态/参数/显存/内存盘/计数',"curl -s "+base+"/status"],
 ['POST','/warmup','—','加载权重（幂等）',"curl -s -X POST "+base+"/warmup"],
];
(function(){
  const tb=document.querySelector('#apiTbl tbody');
  tb.innerHTML=APIROWS.map((r,i)=>`<tr>
    <td class="mono" style="width:56px">${r[0]}</td>
    <td class="mono" style="width:130px">${r[1]}</td>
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
'# 0) 模块图 + 每级形状',
'curl -s '+base+'/stage/graph | python3 -m json.tool',
'',
'# 1) 取真数据 bag（图像 480×480 + 39D 状态 + 7×4 真值动作）',
"BAG=$(curl -s -X POST "+base+"/sample -H 'Content-Type: application/json' -d '{\"episode\":0,\"frame\":40}' | python3 -c 'import sys,json;print(json.load(sys.stdin)[\"bag\"])')",
'echo $BAG',
'',
'# 2) SmolVLM2 编码：image → embeds [1,N,960]',
'curl -s -X POST '+base+'/stage/encode -H \'Content-Type: application/json\' -d "{\\"bag\\":\\"$BAG\\"}"',
'',
'# 3) DiT 动作头：embeds → actions [1,7,4]（吃上一步的 out_npz）',
'EMB=$(ls -t /dev/shm/smolvla_bag_encode_*.npz | head -1)',
'curl -s -X POST '+base+'/stage/policy -H \'Content-Type: application/json\' -d "{\\"bag\\":\\"$EMB\\"}"',
'',
'# 4) 世界模型：初始帧 + 动作序列 → 未来潜在 [1,8,192]',
'python3 -c "import numpy as np;z=np.load(\\"$BAG\\");np.savez(\\"/dev/shm/smolvla_bag_lewtest.npz\\",init_frame=z[\\"image\\"],actions=z[\\"actions_hist\\"])"',
'curl -s -X POST '+base+'/stage/lew -H \'Content-Type: application/json\' -d \'{"bag":"/dev/shm/smolvla_bag_lewtest.npz"}\'',
'',
'# 5) 整链：image → actions + 各级耗时',
'curl -s -X POST '+base+'/pipeline -H \'Content-Type: application/json\' -d "{\\"bag\\":\\"$BAG\\"}"'
].join('\n');

status(); setInterval(status,2000);
</script></body></html>
"""


def page_bytes() -> bytes:
    return PAGE.encode("utf-8")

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
<h1><span id="dot" class="dot"></span>YOLO 检测服务 (L2)</h1>
<div class="sub">独立进程 · 本机在役权重 · 内部 unix socket（不占端口） · 本页 <span class="mono">/space/model/yolo</span> · <span id="clock">—</span></div>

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

<div class="h">架构图 · 3 个模块 / 4 个接口</div>
<svg viewBox="0 0 980 540" style="width:100%;height:auto;border:1px solid var(--line);border-radius:12px;background:#0b0d0f">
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

  <rect class="bnd" x="8" y="10" width="964" height="500" rx="14"/>
  <text class="ts" x="22" y="32" fill="#9aa5ad">④ POST /pipeline　整链（= ultralytics predict rect=False 口径）　实测 176~297ms/帧（CPU）</text>

  <!-- ① preprocess -->
  <rect class="band" x="20" y="44" width="940" height="120" rx="10"/>
  <text class="ts" x="30" y="62" fill="#4a9eff">① POST /stage/preprocess · 6~13ms</text>

  <rect class="b" x="34" y="76" width="190" height="48" rx="8"/>
  <text class="t" x="46" y="97">image</text><text class="ts" x="46" y="114">[H,W,3] uint8 RGB</text>

  <rect class="b" x="268" y="76" width="212" height="48" rx="8" stroke="#4a9eff" stroke-width="1.6"/>
  <text class="t" x="280" y="97">letterbox</text><text class="ts" x="280" y="114">等比缩放 + 114 灰边 → 640</text>

  <rect class="b" x="524" y="76" width="204" height="48" rx="8"/>
  <text class="t" x="536" y="97">tensor</text><text class="ts" x="536" y="114">[1,3,640,640] /255</text>

  <path class="ln" d="M224,100 L264,100"/>
  <path class="ln" d="M480,100 L520,100"/>

  <!-- ② forward -->
  <rect class="band" x="20" y="176" width="940" height="124" rx="10"/>
  <text class="ts" x="30" y="194" fill="#37c07a">② POST /stage/forward · 175~290ms（CPU 上就是主耗时）</text>

  <rect class="b" x="34" y="208" width="190" height="48" rx="8"/>
  <text class="t" x="46" y="229">tensor</text><text class="ts" x="46" y="246">上一步 out_npz</text>

  <rect class="b" x="268" y="206" width="212" height="54" rx="8" stroke="#37c07a" stroke-width="1.6"/>
  <text class="t" x="280" y="227">YOLOv8-n 检测头</text><text class="ts" x="280" y="244">backbone+neck+head 3.01M</text>

  <rect class="b" x="524" y="208" width="204" height="48" rx="8"/>
  <text class="t" x="536" y="229">preds（未 NMS）</text><text class="ts" x="536" y="246">[1, 6, 8400]</text>

  <path class="lnd" d="M626,124 L626,168 L129,168 L129,204"/>
  <text class="tl" x="640" y="164" fill="#8b959d">同一步的 out_npz（tensor 原样）</text>
  <path class="ln" d="M224,232 L264,232"/>
  <path class="ln" d="M480,232 L520,232"/>

  <!-- ③ postprocess -->
  <rect class="band" x="20" y="312" width="940" height="130" rx="10"/>
  <text class="ts" x="30" y="330" fill="#d7a13a">③ POST /stage/postprocess · 1~5ms（NMS + 还原到原图像素）</text>

  <rect class="b" x="34" y="344" width="190" height="48" rx="8"/>
  <text class="t" x="46" y="365">preds + meta</text><text class="ts" x="46" y="382">ratio / pad 必须带</text>

  <rect class="b" x="268" y="342" width="212" height="54" rx="8" stroke="#d7a13a" stroke-width="1.6"/>
  <text class="t" x="280" y="363">NMS</text><text class="ts" x="280" y="380">conf 0.25 · iou 0.45 · max 300</text>

  <rect class="b" x="524" y="344" width="204" height="48" rx="8"/>
  <text class="t" x="536" y="365">boxes</text><text class="ts" x="536" y="382">[k,4] xyxy 原图像素</text>

  <path class="lnd" d="M626,256 L626,300 L129,300 L129,340"/>
  <text class="tl" x="640" y="296" fill="#8b959d">preds 原样（meta 已在里面）</text>
  <path class="ln" d="M224,368 L264,368"/>
  <path class="ln" d="M480,368 L520,368"/>

  <text class="ts" x="22" y="466">模块 → 接口: letterbox = ① preprocess　|　YOLOv8 头 = ② forward　|　NMS = ③ postprocess　|　全链 = ④ pipeline</text>
  <text class="ts" x="22" y="486">中间量: npz 袋子 /dev/shm/yolo_bag_*.npz（内存盘）；meta(ratio/pad) 必须跟着 preds 走，否则框错位</text>
  <text class="ts" x="22" y="504">本机: 权重 models/yolo_peg_live.pt 软链解引用 · 设备 CPU（不跟两个大模型抢显存）</text>
  <rect x="22" y="512" width="9" height="9" rx="2" fill="#4a9eff"/><text class="ts" x="36" y="520">letterbox</text>
  <rect x="104" y="512" width="9" height="9" rx="2" fill="#37c07a"/><text class="ts" x="118" y="520">YOLOv8 head</text>
  <rect x="200" y="512" width="9" height="9" rx="2" fill="#d7a13a"/><text class="ts" x="214" y="520">NMS</text>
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

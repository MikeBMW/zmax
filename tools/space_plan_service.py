#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""task_plan 服务 — 摆盘任务轨迹规划 (space_server 8888 下 /space/plan)。

对外接口 (GET 查询串 / POST JSON 均支持):
  GET  /space/plan/health
  GET  /space/plan/task_plan?occ=..&n=..&src=..[&limit=N]   → 每件 6 航点任务计划
  GET  /space/plan/task_ik?occ=..&n=..&src=..               → 每航点 6 轴关节关键帧
  POST /space/plan/task_plan   body: {"occ":"..","n":"..","src":"..","limit":0}
  POST /space/plan/task_ik     body: {"occ":"..","n":"..","src":".."}
  GET  /space/plan                                           → 本页面

核心算法复用 space_tray_scene_task.task_plan2() / task_ik(), 不复制第二份实现。
"""
import json
import time
import urllib.parse

STATE = {"calls": 0, "t0": time.time(), "last": None, "last_kind": None}


def _s(v):
    if v is None:
        return ""
    return str(v)


def _inputs(payload):
    occ = _s(payload.get("occ"))
    n = _s(payload.get("n"))
    src = _s(payload.get("src"))
    try:
        limit = int(payload.get("limit") or 0)
    except Exception:                                          # noqa: BLE001
        limit = 0
    return occ, n, src, limit


def from_qs(qs):
    def g(k):
        v = qs.get(k)
        if isinstance(v, (list, tuple)):
            return v[0] if v else ""
        return v if v is not None else ""
    return {"occ": g("occ"), "n": g("n"), "src": g("src"), "limit": g("limit")}


def health():
    return {
        "ok": True,
        "service": "task_plan",
        "version": "1.0",
        "uptime_s": round(time.time() - STATE["t0"], 1),
        "calls": STATE["calls"],
        "last_kind": STATE["last_kind"],
        "last": STATE["last"],
        "endpoints": {
            "page": "/space/plan",
            "health": "/space/plan/health",
            "task_plan": "/space/plan/task_plan?occ=R:0,L:0&n=24,24&src=",
            "task_ik": "/space/plan/task_ik?occ=R:0,L:0&n=24,24&src=",
        },
        "consumer": "http://127.0.0.1:8888/space/tray/scene ① 视觉引导",
        "note": "task_plan2() 生成 6 航点/件 (抬升 50mm) 并 +TOOL_LEN=86.6mm; task_ik() 解 6 轴关节关键帧并缓存",
    }


def task_plan(payload):
    occ, n, src, limit = _inputs(payload)
    t0 = time.time()
    import space_tray_scene_task as _TK
    out = _TK.task_plan2(occ=occ, n=n, src=src, limit=limit)
    ms = round((time.time() - t0) * 1000, 1)
    if isinstance(out, dict):
        out["service"] = "task_plan"
        out["service_path"] = "/space/plan/task_plan"
        out["plan_ms"] = ms
        rnd = out.get("round") or {}
        STATE["calls"] += 1
        STATE["last_kind"] = "task_plan"
        STATE["last"] = {"t": time.time(), "ms": ms, "n_mod": out.get("n_mod"),
                         "steps_per_side": rnd.get("steps_per_side"), "safe_all": out.get("safe_all")}
    return out


def task_ik(payload):
    occ, n, src, _limit = _inputs(payload)
    t0 = time.time()
    import space_tray_scene_task as _TK
    b = _TK.task_ik(occ=occ, n=n, src=src)
    ms = round((time.time() - t0) * 1000, 1)
    try:
        out = json.loads(b.decode("utf-8") if isinstance(b, (bytes, bytearray)) else str(b))
    except Exception as e:                                     # noqa: BLE001
        out = {"ok": False, "err": "bad ik json: %s" % e}
    if isinstance(out, dict):
        out["service"] = "task_plan"
        out["service_path"] = "/space/plan/task_ik"
        out["ik_ms"] = ms
        STATE["calls"] += 1
        STATE["last_kind"] = "task_ik"
        STATE["last"] = {"t": time.time(), "ms": ms, "ok": out.get("ok"), "n": out.get("n"),
                         "errMax": [(s.get("side"), s.get("errMax")) for s in (out.get("sides") or [])]}
    return out


def page_html():
    return r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>space/plan · task_plan 摆盘轨迹规划服务</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0a111a;--card:#111b28;--line:#243447;--fg:#e8f1fb;--mut:#8ea6bf;--acc:#38bdf8;--ok:#22c55e;--warn:#f59e0b}
*{box-sizing:border-box} body{margin:0;background:linear-gradient(180deg,#08101a,#0d1724 60%,#0a111a);color:var(--fg);
font:14px/1.65 system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1160px;margin:0 auto;padding:24px 22px 60px}
h1{font-size:22px;margin:0 0 6px} h2{font-size:15px;margin:24px 0 10px;color:#cfe6ff}
.sub{color:var(--mut);margin:0 0 16px}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:12px 0 18px}
.pill{padding:4px 10px;border-radius:999px;border:1px solid var(--line);background:#0d1825;color:var(--mut);font-size:12px}
.pill.on{color:#b7f7cd;border-color:#1f6f43;background:#0b2418}
.btn{border:1px solid #2a4a66;background:#12304a;color:#dff2ff;border-radius:8px;padding:8px 14px;cursor:pointer;font-size:13px}
.btn:hover{background:#183d5c} .btn.p{background:#0f5132;border-color:#1f7a4a}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:12px 0}
table{width:100%;border-collapse:collapse;font-size:13px} th,td{border-bottom:1px solid #1c2a3a;padding:7px 8px;text-align:left;vertical-align:top}
th{color:#a9c6e0;font-weight:600} code{background:#0a1420;border:1px solid #1d2f43;border-radius:5px;padding:1px 5px;color:#9fe3ff;word-break:break-all}
.row{display:flex;gap:10px;flex-wrap:wrap;margin:8px 0} .row>label{flex:1 1 220px;color:var(--mut);font-size:12px}
input,textarea{width:100%;margin-top:4px;background:#0a1420;color:#e6f3ff;border:1px solid #263a50;border-radius:7px;padding:8px 10px;font:12px ui-monospace,Menlo,Consolas,monospace}
textarea{min-height:74px;resize:vertical}
pre{background:#07101a;border:1px solid #1e3044;border-radius:9px;padding:12px;overflow:auto;font:12px/1.55 ui-monospace,Menlo,Consolas,monospace;color:#cfe9ff;max-height:420px}
a{color:#7dd3fc} .ok{color:#86efac}.warn{color:#fbbf24}.mut{color:var(--mut)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}@media(max-width:860px){.grid{grid-template-columns:1fr}}
</style></head><body><div class="wrap">
<h1>space/plan · task_plan 摆盘轨迹规划服务</h1>
<p class="sub">输入 = 视觉引导给的 <code>occ</code> 占位掩码 / <code>n</code> 件数 / <code>src</code> 实测源件；输出 = 每件 6 航点任务轨迹与 6 轴关节关键帧。全流程页面：<a href="/space/tray/scene" target="_blank">/space/tray/scene</a> · YOLO 模型页：<a href="/space/model/yolo" target="_blank">/space/model/yolo</a></p>
<div class="bar"><span id="health" class="pill">检查中…</span><span class="pill">服务模块: space_tray_scene_task.task_plan2 / task_ik</span><span class="pill">端口: 8888</span></div>

<h2>接口</h2>
<div class="card" style="padding:0"><table>
<tr><th>方法</th><th>路径</th><th>说明</th></tr>
<tr><td>GET</td><td><code>/space/plan/health</code></td><td>服务状态、调用计数、最近一次结果摘要</td></tr>
<tr><td>GET / POST</td><td><code>/space/plan/task_plan?occ=..&amp;n=..&amp;src=..</code></td><td>任务轨迹规划：每件 6 航点（approach/pick/lift/over/place/retreat）+ 蛇形目标槽 + 最近源件</td></tr>
<tr><td>GET / POST</td><td><code>/space/plan/task_ik?occ=..&amp;n=..&amp;src=..</code></td><td>对同一份规划解 6 轴关节关键帧（按 occ|n|src 缓存）</td></tr>
<tr><td>GET</td><td><code>/space/plan</code></td><td>本页面</td></tr>
</table></div>

<h2>在线试算</h2>
<div class="card">
<div class="row">
<label>occ 占位掩码（R:mask,L:mask，十六进制）<input id="occ" value="R:0,L:0"></label>
<label>n 每侧件数（R件数,L件数）<input id="n" value="24,24"></label>
<label>limit 限制件数（0=不限制）<input id="limit" value="0"></label>
</div>
<label class="mut">src 实测源件（格式 id@panId:k@x,y,z，多条用 ; 连接；留空则用方盘名义槽位）</label>
<textarea id="src" placeholder="例如 y_R_tab1_10_0@R_tab1:10@762.5,-192.6,31;..."></textarea>
<div class="row" style="margin-top:10px">
<button class="btn p" id="bPlan">生成 task_plan</button>
<button class="btn" id="bIk">生成 task_ik</button>
<button class="btn" id="bBoth">task_plan + task_ik</button>
<button class="btn" id="bClear">清空输出</button>
</div>
<div id="sum" class="mut" style="margin:8px 0 4px">填写参数后点击按钮；全流程页面 ① 视觉引导 会自动走同一组接口。</div>
<pre id="out">// 输出将显示在这里</pre>
</div>

<h2>curl 示例（可直接复制）</h2>
<div class="card"><pre id="curl">curl -s 'http://127.0.0.1:8888/space/plan/health'
curl -s 'http://127.0.0.1:8888/space/plan/task_plan?occ=R:0,L:0&amp;n=24,24&amp;src='
curl -s 'http://127.0.0.1:8888/space/plan/task_ik?occ=R:0,L:0&amp;n=24,24&amp;src='
curl -s -X POST 'http://127.0.0.1:8888/space/plan/task_plan' -H 'content-type: application/json' -d '{"occ":"R:0,L:0","n":"24,24","src":""}'</pre></div>

<h2>规划口径</h2>
<div class="card grid">
<div><b>航点（每件 6 个）</b><table>
<tr><th>航点</th><th>位置</th><th>grip</th></tr>
<tr><td>approach</td><td>源件 (x,y,z+50)</td><td>0</td></tr>
<tr><td>pick</td><td>源件 (x,y,z)</td><td>0</td></tr>
<tr><td>lift</td><td>源件 (x,y,z+50)</td><td>1</td></tr>
<tr><td>over</td><td>目标槽 (x,y,z+50)</td><td>1</td></tr>
<tr><td>place</td><td>目标槽 (x,y,z)</td><td>1</td></tr>
<tr><td>retreat</td><td>目标槽 (x,y,z+50)</td><td>0</td></tr>
</table></div>
<div><b>规则</b><ul class="mut" style="margin-top:4px;padding-left:18px">
<li>目标槽：每侧 tray 30 槽，按空槽蛇形顺序（靠近观察者一排先填，逐排交替方向）。</li>
<li>源件：每个目标槽从剩余源件里挑 XY 距离最近的一件，减少空跑。</li>
<li>所有航点 Z 统一加 <code>TOOL_LEN=86.6mm</code>（法兰→工件中心）；<code>UP_MM=50mm</code> 安全抬升。</li>
<li>IK：<code>space_tray_scene_ik.build()</code> 逐航点解 6 轴关节角，按 <code>occ|n|src</code> 哈希缓存。</li>
<li>页面播放按关节角线性插值；每段耗时取 max(240ms, 直线距离/300mm/s, 最大关节角/200°/s)。</li>
</ul></div>
</div>
</div>
<script>
const $=id=>document.getElementById(id);
function body(){ return {occ:$('occ').value.trim(), n:$('n').value.trim(), src:$('src').value.trim(), limit:$('limit').value.trim()||'0'}; }
async function getHealth(){
  try{ const r=await fetch('/space/plan/health',{cache:'no-store'}); const j=await r.json();
    $('health').className='pill on'; $('health').textContent='● task_plan 在线 · 调用 '+j.calls+' 次 · 最近 '+(j.last_kind||'-');
  }catch(e){ $('health').className='pill warn'; $('health').textContent='● 离线: '+e.message; }
}
function q(b){ return '?occ='+encodeURIComponent(b.occ)+'&n='+encodeURIComponent(b.n)+'&src='+encodeURIComponent(b.src)+(b.limit&&b.limit!=='0'?'&limit='+encodeURIComponent(b.limit):''); }
async function call(path,b){
  const t0=performance.now(); $('sum').textContent='请求 '+path+' …'; $('out').textContent='…';
  try{
    const r=await fetch(path+q(b),{cache:'no-store'}); const j=await r.json();
    const ms=Math.round(performance.now()-t0);
    $('out').textContent=JSON.stringify(j,null,2);
    if(path.indexOf('task_plan')>=0){
      const rd=j.round||{}, sp=rd.steps_per_side||{};
      $('sum').innerHTML='<span class="ok">✓ task_plan</span> · R '+((sp.R)||0)+' 步 / L '+((sp.L)||0)+' 步 · 共 '+(j.n_mod||0)+' 件 · 行程 '+((rd.travel_mm||0)/1000).toFixed(2)+' m · 预计 '+((rd.t_s)||0).toFixed(1)+' s · safe_all '+j.safe_all+' · 往返 '+ms+' ms';
    }else{
      $('sum').innerHTML='<span class="ok">✓ task_ik</span> · 关键帧 '+(j.n||0)+' · '+((j.sides||[]).map(s=>s.side+' errMax '+s.errMax+'mm').join(' / ')||'')+' · 往返 '+ms+' ms';
    }
    getHealth();
  }catch(e){ $('sum').innerHTML='<span class="warn">失败: '+e.message+'</span>'; }
}
$('bPlan').onclick=()=>call('/space/plan/task_plan',body());
$('bIk').onclick=()=>call('/space/plan/task_ik',body());
$('bBoth').onclick=async()=>{ await call('/space/plan/task_plan',body()); await call('/space/plan/task_ik',body()); };
$('bClear').onclick=()=>{ $('out').textContent='// 输出将显示在这里'; $('sum').textContent='已清空'; };
getHealth();
</script></body></html>'''


def page_bytes():
    return page_html().encode("utf-8")

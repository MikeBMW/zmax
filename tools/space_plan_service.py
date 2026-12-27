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
    out = {"occ": g("occ"), "n": g("n"), "src": g("src"), "limit": g("limit")}
    for k in ("simulate", "converge", "target_xyz", "target_yaw_deg", "max_ticks",
              "current", "target", "force", "clearance_mm"):
        if k in qs:
            out[k] = g(k)
    return out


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
            "precision": "/space/plan/precision?simulate=1",
            "skill_precision": "/space/skill/precision?simulate=1",
        },
        "consumer": "http://127.0.0.1:8888/space/tray/scene ① 视觉引导",
        "note": "task_plan2() 生成 6 航点/件 (抬升 50mm) 并 +TOOL_LEN=86.6mm; task_ik() 解 6 轴关节关键帧并缓存",
    }


def _as_dict(v):
    if isinstance(v, dict):
        return v
    if isinstance(v, str) and v.strip():
        try:
            return json.loads(v)
        except Exception:                                      # noqa: BLE001
            return {}
    return {}


def precision_api(payload):
    """精准放置层: SE(3)+yaw 误差/修正/收敛仿真 (与 11D 安全通道解耦)."""
    import space_place_precision as _PP
    payload = payload if isinstance(payload, dict) else {}
    cur = _as_dict(payload.get("current"))
    tgt = _as_dict(payload.get("target"))
    if not tgt and payload.get("target_xyz"):
        tgt = {"xyz": payload.get("target_xyz"),
               "yaw_deg": payload.get("target_yaw_deg", 0.0)}
    sim = str(payload.get("simulate") or payload.get("converge") or "").lower() in ("1", "true", "yes", "on")
    if not tgt:
        tgt = {"xyz": [650.0, 50.0, 5.0], "yaw_deg": 0.0}
    out = {"ok": True, "service": "precision_place",
           "service_path": "/space/plan/precision",
           "config": _PP.config_public(),
           "explain": "精准层: e=[dx,dy,dz,dyaw], V=0.5Σ(e/σ)^2, 各自 rate_cap, 无软斥力, 仅硬veto+公差门"}
    if sim and not cur:
        cur = {"xyz": [tgt["xyz"][0] + 2.0, tgt["xyz"][1] - 1.5, tgt["xyz"][2] + 1.2],
               "yaw_deg": 3.0}
    if not cur and not sim:
        # 只查配置/给 target 生成 precision block + fine_wps
        if payload.get("target_xyz") or payload.get("target"):
            out["precision"] = _PP.precision_block(tgt["xyz"], tgt.get("yaw_deg", 0.0))
        STATE["calls"] += 1
        STATE["last_kind"] = "precision_config"
        return out
    t0 = time.time()
    if sim:
        res = _PP.converge(cur, tgt, max_ticks=payload.get("max_ticks"))
        out["mode"] = "converge"
    else:
        res = _PP.correct(cur, tgt, force=payload.get("force"),
                          clearance_mm=payload.get("clearance_mm"))
        out["mode"] = "correct"
    out["result"] = res
    out["ms"] = round((time.time() - t0) * 1000, 2)
    out["converged"] = bool(res.get("converged"))
    out["target"] = tgt
    out["current"] = cur
    STATE["calls"] += 1
    STATE["last_kind"] = "precision_" + out["mode"]
    STATE["last"] = {"t": time.time(), "ms": out["ms"], "mode": out["mode"],
                     "converged": out["converged"],
                     "ticks": res.get("ticks"), "veto": res.get("veto")}
    return out


def task_plan(payload):
    if str((payload or {}).get("mode") or "") == "action_seq":
        import space_tray_action_plan as _AP
        t0 = time.time()
        out = _AP.action_sequence(payload)
        ms = round((time.time() - t0) * 1000.0, 1)
        if isinstance(out, dict):
            out["plan_ms"] = ms
            STATE["calls"] += 1
            STATE["last_kind"] = "action_seq"
            STATE["last"] = {"t": time.time(), "ms": ms, "ok": out.get("ok"),
                             "seq": out.get("seq"), "side": out.get("side"),
                             "n_actions": out.get("n_actions"), "err": out.get("err")}
        return out
    if str((payload or {}).get("mode") or "") == "alt_piece":
        import space_tray_scene_task as _TK
        t0 = time.time()
        out = _TK.alt_plan(payload)
        ms = round((time.time() - t0) * 1000, 1)
        if isinstance(out, dict):
            out["plan_ms"] = ms
            out["round"] = {"steps_per_side": {s["side"]: s["n"] for s in out.get("sides") or []}}
            STATE["calls"] += 1
            STATE["last_kind"] = "alt_plan"
            STATE["last"] = {"t": time.time(), "ms": ms, "n_mod": out.get("n_mod"),
                             "steps_per_side": out["round"]["steps_per_side"]}
        return out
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
    if str((payload or {}).get("mode") or "") == "arm_batch":
        import space_tray_scene_traj as _TR
        t0 = time.time()
        out = _TR.arm_batch(payload)
        ms = round((time.time() - t0) * 1000.0, 1)
        if isinstance(out, dict):
            out["ik_ms"] = ms
            STATE["calls"] += 1
            STATE["last_kind"] = "arm_batch"
            STATE["last"] = {"t": time.time(), "ms": ms, "ok": out.get("ok"),
                             "side": out.get("side"), "steps": out.get("n_steps"),
                             "done": out.get("done_steps"), "err": out.get("err")}
        return out
    if str((payload or {}).get("mode") or "") == "arm_traj":
        import space_tray_scene_traj as _TR
        t0 = time.time()
        out = _TR.arm_traj(payload)
        ms = round((time.time() - t0) * 1000, 1)
        if isinstance(out, dict):
            out["ik_ms"] = ms
            STATE["calls"] += 1
            STATE["last_kind"] = "arm_traj"
            STATE["last"] = {"t": time.time(), "ms": ms, "ok": out.get("ok"),
                             "side": out.get("side"), "tag": out.get("tag"),
                             "n": out.get("n"), "minClr": out.get("minClr"),
                             "maxErr": out.get("maxErr"), "dir": out.get("dir"),
                             "colliders": out.get("colliders"),
                             "err": out.get("err")}
        return out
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
<p class="sub">输入 = 视觉引导给的 <code>occ</code> 占位掩码 / <code>n</code> 件数 / <code>src</code> 实测源件；输出 = 每件 6 航点任务轨迹与 6 轴关节关键帧。全流程页面：<a href="/space/tray/scene" target="_blank">/space/tray/scene</a> · IK 服务页：<a href="/space/plan/ik" target="_blank">/space/plan/ik</a> · YOLO 模型页：<a href="/space/model/yolo" target="_blank">/space/model/yolo</a></p>
<div class="bar"><span id="health" class="pill">检查中…</span><span class="pill">服务模块: space_tray_scene_task.task_plan2 / task_ik</span><span class="pill">端口: 8888</span></div>

<h2>接口</h2>
<div class="card" style="padding:0"><table>
<tr><th>方法</th><th>路径</th><th>说明</th></tr>
<tr><td>GET</td><td><code>/space/plan/health</code></td><td>服务状态、调用计数、最近一次结果摘要</td></tr>
<tr><td>GET / POST</td><td><code>/space/plan/task_plan?occ=..&amp;n=..&amp;src=..</code></td><td>任务轨迹规划：每件 6 航点（approach/pick/lift/over/place/retreat）+ 蛇形目标槽 + 最近源件</td></tr>
<tr><td>GET / POST</td><td><code>/space/plan/task_ik?occ=..&amp;n=..&amp;src=..</code></td><td>对同一份规划解 6 轴关节关键帧（按 occ|n|src 缓存）</td></tr>
<tr><td>GET</td><td><code>/space/plan</code></td><td>本页面</td></tr>
<tr><td>GET / POST</td><td><code>/space/plan/precision</code></td><td>精准放置层 SE(3)+yaw 单拍修正/收敛仿真（与 11D 安全通道解耦）</td></tr>
<tr><td>GET</td><td><code>/space/plan/ik</code></td><td>task_ik 关节关键帧独立服务页</td></tr>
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
<button class="btn" id="bPrec">精准放置层仿真 (2mm 偏置→落槽)</button>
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

<h2>精准放置层 (落槽) — 与 11D 安全通道解耦</h2>
<div class="card">
<p class="mut" style="margin:0 0 8px">安全层继续用 11D 斥力包络管 approach/over/retreat；落槽的 <code>place</code> 单独走 SE(3)+yaw 精准层，目标附近不做软斥力，只留硬 veto + 公差门。每件 task_plan 的 <code>steps[].precision</code> 带此策略与 5mm 细下探点 <code>fine_wps</code>。</p>
<div class="grid">
<div><b>公差门 / 限速</b><table>
<tr><th>轴</th><th>公差 gate</th><th>σ 权重</th><th>每拍上限 rate_cap</th></tr>
<tr><td>x/y</td><td>±0.8 mm</td><td>0.4 mm</td><td>0.3 mm/拍</td></tr>
<tr><td>z</td><td>±0.4 mm</td><td>0.3 mm</td><td>0.3 mm/拍</td></tr>
<tr><td>yaw</td><td>±0.5°</td><td>0.5°</td><td>0.5°/拍</td></tr>
</table></div>
<div><b>边界</b><ul class="mut" style="margin-top:4px;padding-left:18px">
<li><code>soft_repulsion=false</code>：目标附近不用斥力，避免被推离槽心</li>
<li>硬 veto：净空 &lt; <code>0.5mm</code> 或接触力 &gt; <code>5N</code> → 停手不压</li>
<li>接口：<code>GET/POST /space/plan/precision</code>（POST current/target/force/clearance_mm/simulate）</li>
<li>安全通道接口与算法不变：<code>solve_corridor()</code> 仍由 <code>/space/manifold</code> 共用</li>
</ul></div>
</div>
</div>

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
async function callPrec(){
  $('sum').textContent='精准放置层收敛仿真 …'; $('out').textContent='…';
  try{
    const r=await fetch('/space/plan/precision?simulate=1',{cache:'no-store'}); const j=await r.json();
    $('out').textContent=JSON.stringify(j,null,2);
    const q=j.result||{};
    $('sum').innerHTML='<span class="ok">✓ precision_place</span> · '+(j.converged?'收敛':'未收敛')
      +' · 拍数 '+(q.ticks||'-')+' · 终点误差 '+JSON.stringify(q.final_error||{})
      +' · 步长上限 xy '+((q.max_delta_xy_mm!=null)?q.max_delta_xy_mm:'-')+'mm/z '+((q.max_delta_z_mm!=null)?q.max_delta_z_mm:'-')
      +'mm/yaw '+((q.max_delta_yaw_deg!=null)?q.max_delta_yaw_deg:'-')+'° · soft_repulsion='+(j.config&&j.config.soft_repulsion)
      +' · 往返 '+j.ms+' ms';
    getHealth();
  }catch(e){ $('sum').innerHTML='<span class="warn">失败: '+e.message+'</span>'; }
}
$('bPrec').onclick=()=>callPrec();
getHealth();
</script></body></html>'''


def ik_page_html():
    return r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>space/plan/ik · task_ik 关节关键帧服务</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0a111a;--card:#111b28;--line:#243447;--fg:#e8f1fb;--mut:#8ea6bf;--ok:#22c55e;--warn:#f59e0b}
*{box-sizing:border-box}body{margin:0;background:linear-gradient(180deg,#08101a,#0d1724 60%,#0a111a);color:var(--fg);
font:14px/1.65 system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:24px 22px 60px}
h1{font-size:22px;margin:0 0 6px}h2{font-size:15px;margin:22px 0 10px;color:#cfe6ff}.sub,.mut{color:var(--mut)}
a{color:#7dd3fc}code{background:#0a1420;border:1px solid #1d2f43;border-radius:5px;padding:1px 5px;color:#9fe3ff;word-break:break-all}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin:12px 0}
.bar{display:flex;gap:10px;flex-wrap:wrap;margin:10px 0 16px}.pill{padding:4px 10px;border-radius:999px;border:1px solid var(--line);background:#0d1825;color:var(--mut);font-size:12px}
.pill.on{color:#b7f7cd;border-color:#1f6f43;background:#0b2418}
.row{display:flex;gap:10px;flex-wrap:wrap}.row>label{flex:1 1 220px;color:var(--mut);font-size:12px}
input,textarea{width:100%;margin-top:4px;background:#0a1420;color:#e6f3ff;border:1px solid #263a50;border-radius:7px;padding:8px 10px;font:12px ui-monospace,Menlo,Consolas,monospace}
textarea{min-height:64px}button{border:1px solid #2a4a66;background:#12304a;color:#dff2ff;border-radius:8px;padding:8px 14px;cursor:pointer;font-size:13px;margin:8px 8px 0 0}
button.p{background:#0f5132;border-color:#1f7a4a}button:hover{opacity:.9}
pre{background:#07101a;border:1px solid #1e3044;border-radius:9px;padding:12px;overflow:auto;font:12px/1.55 ui-monospace,Menlo,Consolas,monospace;color:#cfe9ff;max-height:380px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{border-bottom:1px solid #1c2a3a;padding:7px 8px;text-align:left}th{color:#a9c6e0}
</style></head><body><div class="wrap">
<h1>space/plan/ik · task_ik 关节关键帧求解服务</h1>
<p class="sub">属于 task_plan 规划服务；把 task_plan 的每件 6 航点 → 6 轴关节关键帧 q。页面：<a href="/space/plan" target="_blank">/space/plan</a> · 场景全流程：<a href="/space/tray/scene" target="_blank">/space/tray/scene</a></p>
<div class="bar"><span class="pill on">● task_ik 接口在线</span><span class="pill">GET/POST /space/plan/task_ik</span><span class="pill">缓存键 occ|n|src</span></div>
<div class="card" style="padding:0"><table>
<tr><th>接口</th><th>说明</th></tr>
<tr><td><code>GET /space/plan/task_ik?occ=..&amp;n=..&amp;src=..</code></td><td>返回 sides[].kf 关节关键帧（step, wp, grip, xyz, q, err, tilt_deg, clear）</td></tr>
<tr><td><code>POST /space/plan/task_ik</code></td><td>JSON body <code>{"occ":"R:0,L:0","n":"24,24","src":""}</code></td></tr>
<tr><td><code>GET /space/plan/ik.json?...</code></td><td>与 task_ik 等价的 JSON 别名</td></tr>
<tr><td><code>GET /space/plan/health</code></td><td>服务状态 / 最近一次 ik 调用摘要</td></tr>
</table></div>
<h2>在线试算</h2>
<div class="card">
<div class="row">
<label>occ（占位掩码）<input id="occ" value="R:0,L:0"></label>
<label>n（R件数,L件数）<input id="n" value="1,1"></label>
</div>
<label class="mut">src（实测源件，留空用名义槽位）</label><textarea id="src" placeholder="id@panId:k@x,y,z;..."></textarea>
<div><button class="p" id="bIk">生成 task_ik</button><button id="bClear">清空</button></div>
<div id="sum" class="mut" style="margin-top:8px">填写参数 → 点「生成 task_ik」；首次解算约 6s（冷缓存），之后按 occ|n|src 秒回。</div>
<pre id="out">// 输出将显示在这里</pre>
</div>
<h2>curl 示例</h2>
<div class="card"><pre id="curl">curl -s 'http://127.0.0.1:8888/space/plan/task_ik?occ=R:0,L:0&amp;n=1,1&amp;src='
curl -s -X POST 'http://127.0.0.1:8888/space/plan/task_ik' -H 'content-type: application/json' -d '{"occ":"R:0,L:0","n":"1,1","src":""}'</pre></div>
</div>
<script>
const $=id=>document.getElementById(id);
function q(){return '?occ='+encodeURIComponent($('occ').value.trim())+'&n='+encodeURIComponent($('n').value.trim())+'&src='+encodeURIComponent($('src').value.trim());}
$('bIk').onclick=async()=>{
  const t0=performance.now(); $('sum').textContent='task_ik 求解中…'; $('out').textContent='…';
  try{
    const r=await fetch('/space/plan/task_ik'+q(),{cache:'no-store'}); const j=await r.json(); const ms=Math.round(performance.now()-t0);
    $('out').textContent=JSON.stringify(j,null,2);
    if(!j.ok) throw new Error(j.err||'ik ok=false');
    const sides=(j.sides||[]).map(s=>s.side+' 关键帧 '+(s.kf||[]).length+' · errMax '+s.errMax+'mm · tiltMax '+s.tiltMax+'°').join(' / ');
    $('sum').innerHTML='<span class="ok" style="color:#86efac">✓ task_ik</span> · 关键帧 '+(j.n||0)+' · '+sides+' · 往返 '+ms+' ms（服务端 ik_ms '+j.ik_ms+' ms）';
  }catch(e){ $('sum').innerHTML='<span style="color:#fbbf24">失败: '+e.message+'</span>'; }
};
$('bClear').onclick=()=>{ $('out').textContent='// 输出将显示在这里'; $('sum').textContent='已清空'; };
</script></body></html>"""


def ik_page_bytes():
    return ik_page_html().encode("utf-8")

def page_bytes():
    return page_html().encode("utf-8")

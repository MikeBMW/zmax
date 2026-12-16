"""Skill 技能服务 (/space/skill)

把原子能力/技能从 plan 规划服务里独立出来，挂在 8888 /space 下：
- 页面 /space/skill           技能清单 + 测试按钮
- GET/POST /space/skill/precision   精准放置技能 (SE(3)+yaw)
- /space/plan/precision 保留为旧兼容别名，转调同一真源 space_place_precision.py

口径: 安全通道 (11D 流形) 管避障; precision 是 skill 层负责落槽精度;
task_plan 只在每一步引用本 skill 的 precision 策略，不再自己定义精度逻辑。
"""
from __future__ import annotations

import json
import time

STATE = {"calls": 0, "t0": time.time(), "last": None}


def _precision_meta():
    try:
        import space_place_precision as PP
        c = PP.config_public()
    except Exception as e:                                        # noqa: BLE001
        return {"ok": False, "err": str(e)}
    return {
        "id": "precision",
        "name": "精准放置 · 落槽精准层",
        "layer": c.get("layer"),
        "model": c.get("model"),
        "tolerance": {"xy_mm": c.get("gate_xy_mm"), "z_mm": c.get("gate_z_mm"),
                      "yaw_deg": c.get("gate_yaw_deg")},
        "sigmas": {"xy_mm": c.get("sigma_xy_mm"), "z_mm": c.get("sigma_z_mm"),
                   "yaw_deg": c.get("sigma_yaw_deg")},
        "rate_cap": {"xy_mm": c.get("rate_cap_xy_mm"), "z_mm": c.get("rate_cap_z_mm"),
                     "yaw_deg": c.get("rate_cap_yaw_deg")},
        "soft_repulsion": False,
        "hard_veto_mm": c.get("hard_veto_mm"),
        "force_cap_n": c.get("force_cap_n"),
        "service_path": "/space/skill/precision",
        "legacy_path": "/space/plan/precision",
        "module": "tools/space_place_precision.py",
        "call": "GET/POST /space/skill/precision (simulate=1 收敛; current/target/force/clearance_mm 单拍)",
        "consumer": "task_plan 每步 steps[].precision / 场景页落槽",
    }


def skills_payload():
    sk = _precision_meta()
    skills = [sk] if sk.get("ok", True) and "err" not in sk else []
    return {
        "ok": True,
        "service": "/space/skill",
        "name": "Skill 技能服务",
        "n": len(skills),
        "skills": skills,
        "note": "技能服务可被 canvas 节点 hook 替代原代码; precision 已从 /space/plan 语义归位到 /space/skill",
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def health():
    return {
        "ok": True,
        "service": "skill",
        "version": "1.0",
        "uptime_s": round(time.time() - STATE["t0"], 1),
        "calls": STATE["calls"],
        "last": STATE["last"],
        "skills": ["precision"],
        "endpoints": {
            "page": "/space/skill",
            "list": "/space/skill.json",
            "health": "/space/skill/health",
            "precision": "/space/skill/precision?simulate=1",
        },
    }


def precision_api(payload):
    """转调真源 space_plan_service.precision_api；只把口径路径改回 skill 层。"""
    import space_plan_service as PL
    payload = payload if isinstance(payload, dict) else {}
    t0 = time.time()
    out = PL.precision_api(payload)
    if isinstance(out, dict):
        out["service_path"] = "/space/skill/precision"
        out["legacy_path"] = "/space/plan/precision"
        out["skill"] = "precision"
        out["skill_layer"] = "skill"
        if isinstance(out.get("precision"), dict):
            out["precision"].setdefault("service_path", "/space/skill/precision")
            out["precision"].setdefault("skill", "precision")
    STATE["calls"] += 1
    STATE["last"] = {"t": time.time(), "ms": round((time.time() - t0) * 1000, 1),
                     "mode": (out or {}).get("mode") if isinstance(out, dict) else None,
                     "converged": (out or {}).get("converged") if isinstance(out, dict) else None}
    return out


def from_qs(qs):
    import space_plan_service as PL
    return PL.from_qs(qs)


PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Skill 技能服务 · 8888 /space/skill</title>
<style>
:root{--ln:#e2e8f0;--tx:#0f172a;--dim:#64748b;--cy:#0b7f8b;--bg:#fff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.6 system-ui,"Noto Sans CJK SC",sans-serif}
header{display:flex;align-items:baseline;gap:12px;padding:16px 22px;border-bottom:1px solid var(--ln)}
h1{font-size:17px;margin:0;font-weight:600}.sub{font-size:12px;color:var(--dim)}
main{padding:18px 22px 40px;max-width:1080px}
.card{border:1px solid var(--ln);border-radius:10px;padding:16px 18px;margin-bottom:14px}
.card h2{font-size:15px;margin:0 0 4px}
.badge{display:inline-block;font-size:11px;padding:1px 7px;border:1px solid #99f6e4;background:#f0fdfa;color:var(--cy);border-radius:999px;margin-left:8px}
.kv{display:grid;grid-template-columns:120px 1fr;gap:4px 10px;font-size:13px;margin-top:10px}
.kv .k{color:var(--dim)}
code{font-family:ui-monospace,monospace;font-size:12px;background:#f8fafc;padding:1px 5px;border-radius:4px;border:1px solid var(--ln)}
button{font:inherit;font-size:13px;padding:7px 12px;border:1px solid var(--cy);background:var(--cy);color:#fff;border-radius:6px;cursor:pointer}
button:hover{opacity:.9}
pre{background:#0f172a;color:#e2e8f0;padding:12px;border-radius:8px;overflow:auto;font-size:12px;line-height:1.5;margin-top:10px;max-height:340px}
.mut{color:var(--dim);font-size:12px}
</style></head>
<body>
<header><h1>Skill 技能服务</h1><span class="sub">8888 /space/skill · 原子能力独立服务（可被画布节点 hook 替代原代码）</span></header>
<main>
  <div class="card" id="skcard"><div class="mut">加载技能清单…</div></div>
  <div class="card">
    <h2>测试 precision 技能</h2>
    <div class="mut">调用 <code>GET /space/skill/precision?simulate=1</code> 做 SE(3)+yaw 收敛仿真；旧路径 <code>/space/plan/precision</code> 仍兼容。</div>
    <p><button id="bTest">运行 precision 收敛测试</button></p>
    <pre id="out">—</pre>
  </div>
</main>
<script>
const $=id=>document.getElementById(id);
async function load(){
  const r=await fetch('/space/skill.json',{cache:'no-store'}); const j=await r.json();
  const d=$('skcard');
  if(!j.skills||!j.skills.length){ d.innerHTML='<div class="mut">暂无技能</div>'; return; }
  d.innerHTML=j.skills.map(s=>`
    <h2>${s.name}<span class="badge">skill · ${s.id}</span></h2>
    <div class="kv">
      <div class="k">服务路径</div><div><code>${s.service_path}</code> <span class="mut">(兼容 ${s.legacy_path})</span></div>
      <div class="k">层 / 模型</div><div>${s.layer} · ${s.model}</div>
      <div class="k">公差</div><div>xy ±${s.tolerance.xy_mm}mm · z ±${s.tolerance.z_mm}mm · yaw ±${s.tolerance.yaw_deg}°</div>
      <div class="k">σ 容差</div><div>xy ${s.sigmas.xy_mm} · z ${s.sigmas.z_mm} · yaw ${s.sigmas.yaw_deg}°</div>
      <div class="k">每拍限幅</div><div>xy ${s.rate_cap.xy_mm}mm · z ${s.rate_cap.z_mm}mm · yaw ${s.rate_cap.yaw_deg}°/拍</div>
      <div class="k">硬闸</div><div>净空&lt;${s.hard_veto_mm}mm 或力&gt;${s.force_cap_n}N veto · 软斥力关</div>
      <div class="k">调用</div><div>${s.call}</div>
      <div class="k">消费方</div><div>${s.consumer}</div>
      <div class="k">真源</div><div><code>${s.module}</code></div>
    </div>`).join('');
}
$('bTest').onclick=async()=>{
  $('out').textContent='运行中…';
  try{ const r=await fetch('/space/skill/precision?simulate=1',{cache:'no-store'}); const j=await r.json();
    $('out').textContent=JSON.stringify(j,null,1);
  }catch(e){ $('out').textContent='错误: '+e.message; }
};
load();
</script>
</body></html>
"""


def page_bytes():
    return PAGE.encode("utf-8")

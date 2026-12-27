#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三维结构视图页 — 8888 /space/structure
把 第一层 工艺 → 第二层 功能 → 第三层 服务 放在同一页展示。
"""
import json
import time

import space_feature_service as _FS
import space_label_page as _LB


def structure_payload():
    p = _FS.payload()
    scene_funcs = [f for f in p.get("functions", []) if f.get("scope") == "scene"]
    return {
        "ok": True,
        "title": "状态空间工程 · 三层结构",
        "scene_id": "scene_marvin_900_state",
        "hierarchy": p.get("hierarchy"),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "flows": p.get("scene_flows", []),
        "functions": scene_funcs,
        "services": p.get("services", []),
        "labels": [{"id": x["id"], "name": x["name"], "desc": x["desc"]} for x in _LB.LABELS],
        "function_labels": _LB.load_assignments(),
        "summary": {
            "process": len(p.get("scene_flows", [])),
            "function": len(scene_funcs),
            "service": len(p.get("services", [])),
            "total_functions": p.get("summary", {}).get("total"),
        },
        "links": {
            "detail": "/space/features",
            "json": "/space/features.json",
            "structure_json": "/space/structure.json",
            "tray": "/space/structure/tray",
            "tray_json": "/space/structure/tray.json",
            "state_space": "/space/state-space",
            "labels": "/space/label",
            "labels_api": "/space/structure/labels",
        },
    }


_STRUCTURE_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>三层结构 · 工艺 → 功能 → 服务</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0d1117;color:#e6edf3;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px}
header{padding:18px 24px 14px;border-bottom:1px solid #21262d;display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;align-items:flex-start}
h1{font-size:20px;margin:0 0 5px;font-weight:650}.sub{color:#8b949e;font-size:12px;line-height:1.7}
.tools{display:flex;gap:8px;flex-wrap:wrap}
a.btn{border:1px solid #30363d;background:#161b22;color:#e6edf3;border-radius:6px;padding:7px 10px;font-size:12px;text-decoration:none}
a.btn:hover{border-color:#58a6ff;color:#58a6ff}
main{max-width:1180px;margin:0 auto;padding:16px 24px 44px}
.strip{display:flex;align-items:center;gap:10px;flex-wrap:wrap;background:#161b22;border:1px solid #30363d;border-radius:8px;padding:12px 14px;margin-bottom:16px}
.step{display:flex;align-items:center;gap:8px}.num{display:inline-flex;width:22px;height:22px;align-items:center;justify-content:center;border-radius:50%;background:#1f6feb;color:#fff;font-size:11px;font-weight:700}
.step b{font-size:13px}.step span{color:#8b949e;font-size:11px}.arr{color:#58a6ff;font-size:18px}
.layer{border:1px solid #30363d;border-radius:10px;background:#0d1117;margin:0 0 10px;overflow:hidden}
.lhead{display:flex;align-items:center;gap:10px;padding:12px 14px;background:#161b22;border-bottom:1px solid #21262d}
.lhead .tag{font-size:10px;border:1px solid #30363d;border-radius:10px;padding:2px 8px;color:#79c0ff;background:#0d2238}
.lhead h2{font-size:15px;margin:0;font-weight:650}.lhead .hint{color:#8b949e;font-size:11px;margin-left:auto}
.lbody{padding:12px 14px}
.group{margin:0 0 12px}.group:last-child{margin-bottom:0}
.ghead{display:flex;align-items:center;gap:8px;margin:0 0 8px;color:#c9d1d9;font-size:12px;font-weight:600}
.ghead .badge{font-weight:400}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px}
.card{border:1px solid #30363d;border-radius:8px;background:#111820;padding:11px 12px;min-width:0}
.card.hl{border-color:#1f6feb88;box-shadow:0 0 0 1px #1f6feb22 inset}
.cid{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:11px;color:#79c0ff;white-space:nowrap}
.cname{font-size:13px;font-weight:650;margin:5px 0 7px;line-height:1.4}
.cmeta{color:#8b949e;font-size:11px;line-height:1.6;word-break:break-word}
.cmeta b{color:#c9d1d9;font-weight:500}
.chips{display:flex;gap:5px;flex-wrap:wrap;margin-top:8px}
.badge{display:inline-block;border-radius:10px;padding:1px 7px;font-size:10px;white-space:nowrap;border:1px solid #30363d;color:#c9d1d9}
.b-perc{color:#a5d6ff;border-color:#1f6feb55;background:#0d2238}
.b-plan{color:#f0b72f;border-color:#9e6a0055;background:#2a1f08}
.b-exec{color:#7ee787;border-color:#23863655;background:#10251a}
.b-alg{color:#d2a8ff;border-color:#8957e555;background:#21152f}
.b-data{color:#7ee787;border-color:#23863655;background:#10251a}
.b-api{color:#ffa657;border-color:#bb6a0055;background:#2b1b0b}
.b-safe{color:#f85149;border-color:#da363355;background:#2b1113}
.b-interact{color:#56d4dd;border-color:#1d6b7f;background:#0c2a30}
.b-policy{color:#39c5cf;border-color:#1f6feb55;background:#0d2238}
.b-learn{color:#db61a2;border-color:#bc4c8055;background:#2a1220}
.rel{color:#8b949e;font-size:11px;margin-top:7px;line-height:1.55}.rel b{color:#79c0ff;font-weight:500}
.lblbar{display:flex;align-items:center;flex:0 0 auto;margin:0}
.lblbar select.lblsel{width:78px;max-width:78px;background:#0b1117;color:#c9d1d9;border:1px solid #30363d;border-radius:6px;padding:3px 4px;font-size:11px;outline:none;cursor:pointer;font-family:inherit;text-overflow:ellipsis}
.lblbar select.lblsel:hover,.lblbar select.lblsel:focus{border-color:#1f6feb;color:#79c0ff}
.lblbar select.lblsel:disabled{opacity:.55;cursor:wait}
.cardtop{display:flex;align-items:flex-start;gap:6px;justify-content:space-between}
.cardtop .cid{flex:1;min-width:0;white-space:normal;word-break:break-word}
.lblchips{display:flex;flex-direction:column;gap:7px;margin-top:9px;padding:10px 12px;border:1px solid #1d6b7f;border-left:4px solid #56d4dd;background:#0c2a30;border-radius:7px;box-shadow:0 0 0 1px #1d6b7f33 inset}
.lbltop{font-size:12px;color:#79c0ff;font-weight:650;letter-spacing:.02em}
.lblrow{display:flex;align-items:flex-start;gap:8px;justify-content:space-between}
.lblchip{display:inline-flex;align-items:center;gap:5px;border:1px solid #56d4dd88;background:#0e3d48;color:#8ff0f7;border-radius:8px;padding:4px 10px;font-family:inherit;font-size:15px;font-weight:700;line-height:1.5;max-width:100%;word-break:break-word}
.lblchip b{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-weight:800;font-size:15px;color:#ffffff}
.lblrm{border:1px solid #30363d;background:#161b22;color:#9fb0c0;cursor:pointer;font-size:11px;padding:3px 8px;border-radius:5px;line-height:1.4;white-space:nowrap;flex:0 0 auto}
.lblrm:hover{border-color:#f85149;color:#f85149}
.lbldesc{color:#d0d7de;font-size:13px;line-height:1.65;margin:5px 0 0;word-break:break-word}
.lblmsg{position:fixed;right:16px;bottom:16px;background:#1f6feb;color:#fff;border-radius:6px;padding:7px 11px;font-size:12px;opacity:0;transition:opacity .18s;pointer-events:none;z-index:99;max-width:80vw}
.lblmsg.show{opacity:1}
.autosave{font-size:11px;border:1px solid #238636;background:#10251a;color:#7ee787;border-radius:10px;padding:3px 8px;line-height:1.4;white-space:nowrap}
.autosave.saving{border-color:#9e6a00;background:#2a1f08;color:#f0b72f}
.autosave.err{border-color:#da3633;background:#2b1113;color:#f85149}
.arrowline{text-align:center;color:#58a6ff;font-size:12px;padding:1px 0 8px}.arrowline span{color:#8b949e}
.empty{color:#8b949e;padding:16px;text-align:center}
footer{color:#6e7681;font-size:11px;margin-top:16px;line-height:1.6}
@media(max-width:720px){main{padding:12px}.cards{grid-template-columns:1fr}.lhead .hint{display:none}}
</style></head><body>
<header>
  <div><h1>🏗 状态空间工程 · 三层结构</h1>
  <div class="sub">scene_marvin_900_state · 第一层 工艺 → 第二层 功能 → 第三层 服务</div></div>
  <div class="tools"><span class="autosave" id="autosave">✓ 自动保存</span><a class="btn" href="/space/structure/tray">🧩 摆盘结构</a><a class="btn" href="/space/features">📋 功能清单明细</a><a class="btn" href="/space/label">🏷 Label 清单</a><a class="btn" href="/space/features.json" target="_blank">导出 JSON</a><a class="btn" href="/space/state-space">状态空间</a></div>
</header>
<main>
  <div class="strip">
    <div class="step"><span class="num">1</span><b>工艺</b><span>任务链 / 流程</span><span id="n1" class="badge b-perc">-</span></div>
    <span class="arr">→</span>
    <div class="step"><span class="num">2</span><b>功能</b><span>原子能力</span><span id="n2" class="badge b-plan">-</span></div>
    <span class="arr">→</span>
    <div class="step"><span class="num">3</span><b>服务</b><span>算法 / 策略 / 学习 / 数据 / 接口</span><span id="n3" class="badge b-api">-</span></div>
  </div>
  <section class="layer" id="layer1">
    <div class="lhead"><span class="tag">第一层</span><h2>工艺 · 任务链</h2><span class="hint">把多个功能编排成可执行流程</span></div>
    <div class="lbody" id="l1body"></div>
  </section>
  <div class="arrowline">↓ <span>编排 / 调用</span></div>
  <section class="layer" id="layer2">
    <div class="lhead"><span class="tag">第二层</span><h2>功能 · 原子能力</h2><span class="hint">按功能类目分组，System 0 / 1 / 2</span></div>
    <div class="lbody" id="l2body"></div>
  </section>
  <div class="arrowline">↓ <span>依赖 / 暴露</span></div>
  <section class="layer" id="layer3">
    <div class="lhead"><span class="tag">第三层</span><h2>服务 · 算法 / 策略 / 学习 / 数据 / 接口</h2><span class="hint">功能落到具体服务</span></div>
    <div class="lbody" id="l3body"></div>
  </section>
  <footer id="foot"></footer>
</main>
<div class="lblmsg" id="lblmsg">已保存</div>
<script>
let DATA=__DATA__;
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function fcat(f){
  const id=f.fn_id||'';
  if(id.indexOf('-PERC-')>=0)return {key:'perception',label:'感知类',cls:'b-perc'};
  if(id.indexOf('-SAFE-')>=0)return {key:'safe',label:'安全类',cls:'b-safe'};
  if(id.indexOf('-INTERACT-')>=0 || id.indexOf('-HMI-')>=0)return {key:'interaction',label:'交互类',cls:'b-interact'};
  if(id.indexOf('-PLAN-')>=0)return {key:'planning',label:'规划类',cls:'b-plan'};
  if(id.indexOf('-EXEC-')>=0)return {key:'execution',label:'执行类',cls:'b-exec'};
  return {key:'other',label:'其他功能',cls:'badge'};
}
function scls(t){return {algorithm:'b-alg',exec:'b-exec',policy:'b-policy',learn:'b-learn',data:'b-data',api:'b-api'}[t]||'badge';}
function flowCard(x){
  return '<div class="card hl"><div class="cid">'+esc(x.flow_id)+'</div><div class="cname">'+esc(x.name)+'</div>'
    +'<div class="cmeta"><b>组成：</b>'+esc(x.composition)+'<br><b>说明：</b>'+esc(x.note)+'</div></div>';
}
function labelDef(id){return (DATA.labels||[]).filter(function(x){return x.id===id;})[0]||{id:id,name:id,desc:''};}
function labelChips(f){
  const ids=(DATA.function_labels||{})[f.fn_id]||[];
  if(!ids.length)return '';
  return '<div class="lblchips">'+ids.map(function(id){
    const l=labelDef(id);
    return '<div class="lblrow"><div><span class="lblchip" title="'+esc(l.desc)+'"><b>'+esc(l.id)+'</b> · '+esc(l.name)+'</span>'
      +'<div class="lbldesc">'+esc(l.desc)+'</div></div>'
      +'<button class="lblrm" data-fn="'+esc(f.fn_id)+'" data-label="'+esc(id)+'" title="移除 '+esc(l.id)+'">移除</button></div>';
  }).join('')+'</div>';
}
function labelSelect(f){
  const ids=(DATA.function_labels||{})[f.fn_id]||[];
  let opts='<option value="">＋ label</option>';
  (DATA.labels||[]).forEach(function(l){
    opts+='<option value="'+esc(l.id)+'"'+(ids.indexOf(l.id)>=0?' disabled':'')+'>'+esc(l.id)+' · '+esc(l.name)+'</option>';
  });
  return '<div class="lblbar"><select class="lblsel" data-fn="'+esc(f.fn_id)+'" title="给本功能添加 label">'+opts+'</select></div>';
}
function toastMsg(t){
  const el=document.getElementById('lblmsg');
  if(!el)return;
  el.textContent=t; el.classList.add('show');
  clearTimeout(window.__lblmsgT);
  window.__lblmsgT=setTimeout(function(){el.classList.remove('show');},1400);
}
function funcCard(f){
  const services=(DATA.services||[]).filter(function(s){return (s.used_by||'').indexOf(f.fn_id)>=0;});
  const cat=fcat(f);
  let chips='<span class="badge '+cat.cls+'">'+esc(cat.label)+'</span><span class="badge">'+esc(f.system_name||f.system_id)+'</span><span class="badge b-perc">'+esc(f.scope_label||f.scope)+'</span>';
  let rel=services.length?'<div class="rel"><b>调用服务：</b>'+services.map(function(s){return esc(s.svc_id);}).join(' · ')+'</div>':'';
  return '<div class="card"><div class="cardtop"><div class="cid">'+esc(f.fn_id)+'</div>'+labelSelect(f)+'</div>'+labelChips(f)+'<div class="cname">'+esc(f.name)+'</div>'
    +'<div class="chips">'+chips+'</div><div class="cmeta" style="margin-top:8px">'+esc(f.note_state||f.status||'')+'</div>'+rel+'</div>';
}
function svcCard(s){
  return '<div class="card"><div class="cid">'+esc(s.svc_id)+'</div><div class="cname">'+esc(s.name)+'</div>'
    +'<div class="chips"><span class="badge '+scls(s.svc_type)+'">'+esc(s.svc_type_label)+'</span></div>'
    +'<div class="cmeta" style="margin-top:8px"><b>入口：</b>'+esc(s.endpoint||'')+'<br><b>来源：</b>'+esc(s.source||'')+'<br><b>被使用：</b>'+esc(s.used_by||'')+'</div></div>';
}
function render(){
  const s=DATA.summary||{};
  document.getElementById('n1').textContent=s.process+' 条';
  document.getElementById('n2').textContent=s.function+' 条';
  document.getElementById('n3').textContent=s.service+' 条';
  const l1=document.getElementById('l1body');
  l1.innerHTML=(DATA.flows||[]).length?(DATA.flows.map(flowCard).join('')):'<div class="empty">无工艺</div>';
  const l2=document.getElementById('l2body');
  if(!(DATA.functions||[]).length){l2.innerHTML='<div class="empty">无场景功能</div>';}
  else{
    const order=['perception','planning','execution','interaction','safe','other']; let h='';
    for(const k of order){
      const items=DATA.functions.filter(function(f){return fcat(f).key===k;});
      if(!items.length)continue;
      const cat=fcat(items[0]);
      h+='<div class="group"><div class="ghead"><span class="badge '+cat.cls+'">'+esc(cat.label)+'</span><span>'+items.length+' 条</span></div><div class="cards">'+items.map(funcCard).join('')+'</div></div>';
    }
    l2.innerHTML=h;
  }
  const l3=document.getElementById('l3body');
  if(!(DATA.services||[]).length){l3.innerHTML='<div class="empty">无服务</div>';}
  else{
    const types=[['algorithm','算法服务','b-alg'],['policy','策略服务','b-policy'],['learn','学习服务','b-learn'],['data','数据服务','b-data'],['api','接口服务','b-api']]; let h='';
    for(const t of types){
      const items=DATA.services.filter(function(x){return x.svc_type===t[0];});
      if(!items.length)continue;
      h+='<div class="group"><div class="ghead"><span class="badge '+t[2]+'">'+t[1]+'</span><span>'+items.length+' 条</span></div><div class="cards">'+items.map(svcCard).join('')+'</div></div>';
    }
    l3.innerHTML=h;
  }
  document.getElementById('foot').textContent='数据时间 '+esc(DATA.generated_at||'')+' · 页面只读 · 全量功能见 /space/features';
  bindLabelEvents();
}
const LBL_LS_KEY='zmax_structure_labels_v1';
let _lblBusy=false;
function setSaveState(txt,cls){
  const el=document.getElementById('autosave'); if(!el)return;
  el.textContent=txt; el.className='autosave'+(cls?' '+cls:'');
}
function localSnapshot(){
  try{localStorage.setItem(LBL_LS_KEY,JSON.stringify({t:Date.now(),assignments:DATA.function_labels||{}}));}catch(e){}
}
async function saveLabel(fn,lid,op,prev){
  if(_lblBusy){toastMsg('正在保存，请稍候…');return false;}
  _lblBusy=true;
  const cur=Object.assign({},DATA.function_labels||{});
  let arr=(cur[fn]||[]).slice();
  if(op==='add'){ if(arr.indexOf(lid)<0)arr.push(lid); }
  else { arr=arr.filter(function(x){return x!==lid;}); }
  if(arr.length)cur[fn]=arr; else delete cur[fn];
  DATA.function_labels=cur;
  setSaveState('自动保存中…','saving');
  render();
  try{
    const r=await fetch('/space/structure/labels',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({fn_id:fn,label_id:lid,op:op})});
    const j=await r.json();
    if(!j.ok)throw new Error(j.err||('HTTP '+r.status));
    DATA.function_labels=j.assignments||{};
    localSnapshot();
    setSaveState('✓ 已自动保存','');
    toastMsg('已自动保存：'+(op==='add'?'添加 ':'移除 ')+lid);
    render();
    return true;
  }catch(e){
    DATA.function_labels=prev; render();
    setSaveState('自动保存失败','err');
    toastMsg('自动保存失败：'+((e&&e.message)||e));
    return false;
  }finally{ _lblBusy=false; }
}
(function restoreLocalDraft(){
  try{
    const raw=JSON.parse(localStorage.getItem(LBL_LS_KEY)||'null');
    if(raw&&raw.assignments&&Object.keys(DATA.function_labels||{}).length===0&&Object.keys(raw.assignments).length){
      DATA.function_labels=raw.assignments;
      setTimeout(function(){toastMsg('已从本机恢复未同步的 label 设置');},300);
    }
  }catch(e){}
})();
function bindLabelEvents(){
  document.querySelectorAll('.lblsel').forEach(function(sel){
    sel.onchange=async function(){
      const fn=sel.getAttribute('data-fn'), lid=sel.value;
      if(!lid)return;
      const prev=JSON.parse(JSON.stringify(DATA.function_labels||{}));
      sel.disabled=true;
      await saveLabel(fn,lid,'add',prev);
    };
  });
  document.querySelectorAll('.lblrm').forEach(function(b){
    b.onclick=async function(){
      const fn=b.getAttribute('data-fn'), lid=b.getAttribute('data-label');
      const prev=JSON.parse(JSON.stringify(DATA.function_labels||{}));
      b.disabled=true;
      await saveLabel(fn,lid,'remove',prev);
    };
  });
}
render();
</script></body></html>'''


def structure_html(subpath=None):
    data = json.dumps(structure_payload(), ensure_ascii=False).replace("</", "<\\/")
    html = _STRUCTURE_HTML.replace("__DATA__", data)
    if str(subpath or "").strip("/").lower() == "tray":
        html = html.replace("🏗 状态空间工程 · 三层结构", "🏗 摆盘结构 · 三层结构")
        html = html.replace(
            "scene_marvin_900_state · 第一层 工艺 → 第二层 功能 → 第三层 服务",
            "摆盘 · scene_marvin_900_state · 7 盘自动循环 · 第一层 工艺 → 第二层 功能 → 第三层 服务",
        )
        html = html.replace(
            '<a class="btn" href="/space/structure/tray">🧩 摆盘结构</a>',
            '<a class="btn" href="/space/structure">← 结构总览</a>',
        )
    return html


def structure_bytes():
    return structure_html().encode("utf-8")

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Label 清单网页服务 — 8888 /space/label

标签字典（label + 名称 + 定义）的唯一真源；页面 /space/label、JSON /space/label.json。
"""
import html
import json
import os
import re
import threading
import time

LABELS = [
    {"id": "sOBJ-02-04", "name": "光模块位姿估计(图像)",
     "desc": "无序来料分割、条码区域识别、拉环/正反面朝向判断"},
    {"id": "MANI-05-02", "name": "光模块柔性抓取",
     "desc": "针对IHS散热片的定制夹爪方案；平顶模块常规真空吸取"},
    {"id": "MANI-03", "name": "位置微调",
     "desc": "在粗定位完成后对XYZ位置进行微调 , 结合模型算法实现亚毫米级入槽（<=1mm）"},
    {"id": "MANI-04", "name": "姿态微调",
     "desc": "对Roll/Pitch/Yaw进行精细修正，防止因角度偏差碰撞,结合模型算法实现亚毫米级入槽（<=1mm）"},
    {"id": "MANI-08", "name": "双臂协同",
     "desc": "单台机器人的两条机械臂（左臂与右臂）在同一个物理工作空间内，围绕同一组任务（如正反向摆盘）进行的实时动作配合控制。"},
    {"id": "MANI-09", "name": "多机动作协同",
     "desc": "两台或多台独立设备/机器人系统之间（如主双臂机器人、辅助机械臂），在更大的空间内，为了完成产线的物料流转（例如上下料），进行的联合调度与协同。"},
    {"id": "MANI-10", "name": "自动翻转放料",
     "desc": "根据拉环朝向自动翻转180度，满足运动包络约束，完成放下物料"},
    {"id": "MANI-11", "name": "盘搬运与调度（桌面）",
     "desc": "Tray盘自动叠盘、周转盘自动补盘和放盘、尾盘自动提示"},
    {"id": "COM-07", "name": "上位业务系统接口",
     "desc": "向MES、WMS、MCS或客户调度系统提供标准任务接口,扫码硬件接口预留，支持条码读取（sRMP-02 条码识别）并上报MES"},
    {"id": "SAF-01-A01", "name": "碰撞检测与避障",
     "desc": "融合头部环视视觉、机械臂状态和必要的近距传感器，对人员、设备及机器人自身运动进行安全约束。"},
]


def _prepare():
    items = []
    for it in LABELS:
        g = it["id"].split("-")[0]
        items.append({"id": it["id"], "name": it["name"], "desc": it["desc"], "group": g})
    return items


def payload():
    items = _prepare()
    groups = []
    for g in ("sOBJ", "MANI", "COM", "SAF"):
        n = sum(1 for x in items if x["group"] == g)
        if n:
            groups.append({"key": g, "count": n})
    return {
        "ok": True,
        "title": "Label 清单",
        "count": len(items),
        "groups": groups,
        "items": items,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "links": {"html": "/space/label", "json": "/space/label.json", "space": "/space/"},
    }


_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Label 清单</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#0d1117;color:#e6edf3;font-family:system-ui,-apple-system,"Segoe UI","Noto Sans SC",sans-serif;font-size:14px}
header{padding:18px 24px 14px;border-bottom:1px solid #21262d;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:flex-start}
h1{font-size:20px;margin:0 0 5px;font-weight:650}.sub{color:#8b949e;font-size:12px;line-height:1.7}
.tools{display:flex;gap:8px;flex-wrap:wrap}
button.btn{border:1px solid #30363d;background:#161b22;color:#e6edf3;border-radius:6px;padding:7px 10px;font-size:12px;cursor:pointer}
button.btn:hover{border-color:#58a6ff;color:#58a6ff}
main{max-width:1040px;margin:0 auto;padding:16px 24px 44px}
.bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
input#q{flex:1;min-width:180px;background:#161b22;border:1px solid #30363d;color:#e6edf3;border-radius:6px;padding:8px 10px;font-size:13px;outline:none}
input#q:focus{border-color:#58a6ff}
.chip{border:1px solid #30363d;background:#161b22;color:#8b949e;border-radius:14px;padding:4px 10px;font-size:11px;cursor:pointer}
.chip.on{border-color:#1f6feb;color:#79c0ff;background:#0d2238}
.item{display:flex;gap:12px;border:1px solid #30363d;border-radius:8px;background:#111820;padding:12px 14px;margin-bottom:9px;align-items:flex-start}
.item.hide{display:none}
.grp{flex:0 0 74px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:11px;color:#79c0ff;padding-top:3px}
.body{flex:1;min-width:0}
.code{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12px;color:#7ee787;word-break:break-all}
.name{font-size:14px;font-weight:650;margin:4px 0 6px;line-height:1.45}
.desc{color:#c9d1d9;font-size:12.5px;line-height:1.75;word-break:break-word}
.cp{flex:0 0 auto;border:1px solid #30363d;background:#161b22;color:#9fb0c0;border-radius:6px;padding:4px 8px;font-size:11px;cursor:pointer;white-space:nowrap}
.cp:hover{border-color:#1f6feb;color:#79c0ff}
.empty{color:#8b949e;text-align:center;padding:30px 0;font-size:13px}
.toast{position:fixed;right:18px;bottom:18px;background:#1f6feb;color:#fff;border-radius:6px;padding:7px 11px;font-size:12px;opacity:0;transition:opacity .18s;pointer-events:none}
.toast.show{opacity:1}
@media(max-width:620px){header,main{padding-left:14px;padding-right:14px}.grp{flex-basis:52px}.item{padding:11px 10px;gap:9px}}
</style></head><body>
<header>
  <div><h1>Label 清单</h1><div class="sub" id="sub">—</div></div>
  <div class="tools">
    <button class="btn" id="copyAll">复制全部</button>
    <a class="btn" href="/space/label.json" target="_blank" style="text-decoration:none;color:#e6edf3">JSON</a>
    <a class="btn" href="/space/" style="text-decoration:none;color:#e6edf3">/space</a>
  </div>
</header>
<main>
  <div class="bar">
    <input id="q" placeholder="搜索 label / 名称 / 描述 …">
    <span id="chips" style="display:flex;gap:6px;flex-wrap:wrap"></span>
  </div>
  <div id="list"></div>
  <div class="empty" id="empty" style="display:none">没有匹配的 label</div>
</main>
<div class="toast" id="toast">已复制</div>
<script>
const DATA=__DATA__;
const state={g:'all',q:''};
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function toast(t){const el=document.getElementById('toast');el.textContent=t;el.classList.add('show');clearTimeout(window.__tt);window.__tt=setTimeout(()=>el.classList.remove('show'),1200);}
function copyText(t,msg){if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(()=>toast(msg||'已复制')).catch(()=>fallbackCopy(t,msg));}else fallbackCopy(t,msg);}
function fallbackCopy(t,msg){const ta=document.createElement('textarea');ta.value=t;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();try{document.execCommand('copy');toast(msg||'已复制');}catch(e){toast('复制失败');}ta.remove();}
function rowHtml(it){return '<div class="item" data-g="'+esc(it.group)+'" data-id="'+esc(it.id)+'">'+
  '<div class="grp">'+esc(it.group)+'</div>'+
  '<div class="body"><div class="code">'+esc(it.id)+'</div>'+
  '<div class="name">'+esc(it.name)+'</div>'+
  '<div class="desc">'+esc(it.desc)+'</div></div>'+
  '<button class="cp" title="复制这一条">📋 复制</button></div>';}
function render(){
  const q=state.q.trim().toLowerCase();
  const rows=DATA.items.filter(it=>{
    if(state.g!=='all'&&it.group!==state.g) return false;
    if(!q) return true;
    return (it.id+' '+it.name+' '+it.desc).toLowerCase().indexOf(q)>=0;
  });
  document.getElementById('list').innerHTML=rows.map(rowHtml).join('');
  document.getElementById('empty').style.display=rows.length?'none':'block';
  document.querySelectorAll('.item .cp').forEach((b,i)=>{
    const it=rows[i];
    b.onclick=()=>copyText(it.id+' '+it.name+'\n'+it.desc,'已复制 '+it.id);
  });
}
function buildChips(){
  let h='<span class="chip on" data-g="all">全部 '+DATA.count+'</span>';
  for(const g of DATA.groups){
    h+='<span class="chip" data-g="'+esc(g.key)+'">'+esc(g.key)+' '+g.count+'</span>';
  }
  const box=document.getElementById('chips');
  box.innerHTML=h;
  box.querySelectorAll('.chip').forEach(c=>{
    c.onclick=()=>{
      state.g=c.getAttribute('data-g');
      box.querySelectorAll('.chip').forEach(x=>x.classList.toggle('on',x===c));
      render();
    };
  });
}
buildChips();
document.getElementById('q').addEventListener('input',e=>{state.q=e.target.value;render();});
document.getElementById('copyAll').onclick=()=>{
  const all=DATA.items.map(it=>it.id+' '+it.name+'\n'+it.desc).join('\n\n');
  copyText(all,'已复制全部 '+DATA.count+' 条');
};
document.getElementById('sub').textContent=DATA.count+' 条 · '+DATA.groups.map(g=>g.key+' '+g.count).join(' / ')+' · 来源 /space/label.json';
render();
</script>
</body></html>'''


def page_html():
    data = json.dumps(payload(), ensure_ascii=False)
    return _HTML.replace("__DATA__", data)


def page_json():
    return json.dumps(payload(), ensure_ascii=False)


# ── 第二层功能卡片的自定义 label 绑定（持久化 zmax_data/space_function_labels.json）──
_STORE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "zmax_data", "space_function_labels.json")
_STORE_LOCK = threading.Lock()
_LABEL_IDS = {x["id"] for x in LABELS}


def load_assignments():
    """返回 {fn_id: [label_id, ...]}；文件缺失/损坏时返回空 dict。"""
    try:
        with open(_STORE, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            src = raw.get("assignments") if isinstance(raw.get("assignments"), dict) else raw
            out = {}
            for fn, ids in (src or {}).items():
                if not isinstance(fn, str) or not isinstance(ids, list):
                    continue
                clean = []
                for lid in ids:
                    if lid in _LABEL_IDS and lid not in clean:
                        clean.append(lid)
                if clean:
                    out[fn] = clean
            return out
    except Exception:
        pass
    return {}


def _save_assignments(assignments):
    os.makedirs(os.path.dirname(_STORE), exist_ok=True)
    tmp = _STORE + ".tmp.%d" % os.getpid()
    data = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "assignments": assignments}
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, _STORE)


def assignments_payload():
    return {"ok": True, "labels": [{"id": x["id"], "name": x["name"], "desc": x["desc"]} for x in LABELS],
            "assignments": load_assignments(),
            "store": os.path.relpath(_STORE, os.path.dirname(os.path.dirname(_STORE)))}


def update_assignment(body):
    """POST 体: {fn_id, label_id, op:'add'|'remove'} 或 {fn_id, labels:[...]}。"""
    if not isinstance(body, dict):
        return 400, {"ok": False, "err": "body must be JSON object"}
    fn_id = str(body.get("fn_id") or "").strip()
    if not re.match(r"^FN-[A-Za-z0-9_-]+$", fn_id):
        return 400, {"ok": False, "err": "bad fn_id"}
    op = str(body.get("op") or "").strip().lower()
    with _STORE_LOCK:
        all_map = load_assignments()
        cur = list(all_map.get(fn_id) or [])
        if "labels" in body and isinstance(body.get("labels"), list):
            req = [str(x) for x in body["labels"]]
            bad = [x for x in req if x not in _LABEL_IDS]
            if bad:
                return 404, {"ok": False, "err": "unknown label: %s" % ", ".join(bad)}
            cur = []
            for x in req:
                if x not in cur:
                    cur.append(x)
        elif op == "remove":
            lid = str(body.get("label_id") or "").strip()
            if lid not in _LABEL_IDS:
                return 404, {"ok": False, "err": "unknown label"}
            cur = [x for x in cur if x != lid]
        else:
            lid = str(body.get("label_id") or "").strip()
            if lid not in _LABEL_IDS:
                return 404, {"ok": False, "err": "unknown label"}
            if lid not in cur:
                cur.append(lid)
        if cur:
            all_map[fn_id] = cur
        else:
            all_map.pop(fn_id, None)
        _save_assignments(all_map)
    return 200, {"ok": True, "fn_id": fn_id, "labels": cur, "assignments": all_map}


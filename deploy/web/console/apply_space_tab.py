#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 550C:8888 控制台首页 (nginx root=/home/intel/zmax_web/console) 注入
「📐 space 三视图」tab —— 数据从 /space/list.json 现取, 不写死条数。

幂等: 已存在 id="spc" 直接退出。
用法 (在 550C 上): python3 apply_space_tab.py [index.html 路径]
"""
import os
import sys
import time

PATH = sys.argv[1] if len(sys.argv) > 1 else "/home/intel/zmax_web/console/index.html"

NAV_ANCHOR = '  <button data-tab="xh">🧠 小红 (Windows)</button>\n'
NAV_ADD = NAV_ANCHOR + '  <button data-tab="spc">📐 space 三视图</button>\n'

SECTION = '''
  <section id="spc">
    <div class="hint">设备/工位三视图清单 · 单一真源 <a href="/space/list.json" target="_blank" style="color:var(--cy)">/space/list.json</a> ·
      清单页 <a href="/space/" target="_blank" style="color:var(--cy)">/space/</a>
      <span id="spcn" style="color:var(--dim)"></span>
    </div>
    <table class="tbl" style="max-width:960px"><thead><tr>
      <th style="width:44px">#</th><th style="width:180px">名称</th><th>关键尺寸 (mm)</th>
      <th>几何真源</th><th style="width:120px">打开</th></tr></thead><tbody id="spcrows"></tbody></table>
  </section>
'''

JS_HOOK = "    if(b.dataset.tab==='viz')syncViz();\n"
JS_HOOK_NEW = JS_HOOK + "    if(b.dataset.tab==='spc')syncSpace();\n"

JS_FN = '''
function syncSpace(){
  const tb=document.getElementById('spcrows');
  if(!tb || tb.dataset.done) return;
  fetch('/space/list.json',{cache:'no-store'}).then(r=>r.json()).then(d=>{
    tb.innerHTML=(d.items||[]).map((it,i)=>`<tr>
      <td style="color:var(--dim)">${String(i+1).padStart(2,'0')}</td>
      <td><a href="${it.page}" target="_blank" style="color:var(--cy);text-decoration:none">${it.name}</a></td>
      <td style="font-family:ui-monospace,monospace;font-size:12px">${it.size}</td>
      <td style="color:var(--dim);font-size:12px">${it.src}</td>
      <td><a href="${it.page}" target="_blank" style="color:var(--cy)">三视图 ↗</a>
          <a href="${it.json}" target="_blank" style="color:var(--dim)">JSON</a></td></tr>`).join('');
    const n=document.getElementById('spcn'); if(n) n.textContent='· 共 '+(d.items||[]).length+' 项';
    tb.dataset.done='1';
  }).catch(e=>{ tb.innerHTML=`<tr><td colspan="5" style="color:#f0883e">/space/ 读取失败: ${e}</td></tr>`; });
}
'''


def main():
    src = open(PATH, encoding="utf-8").read()
    if 'id="spc"' in src:
        print("SKIP: 已有 space tab")
        return
    for anchor in (NAV_ANCHOR, JS_HOOK, "</main>"):
        if anchor not in src:
            sys.exit("锚点缺失: %r" % anchor)
    ts = time.strftime("%Y%m%d_%H%M")
    open(PATH + ".bak-" + ts, "w", encoding="utf-8").write(src)
    out = src.replace(NAV_ANCHOR, NAV_ADD, 1)
    out = out.replace(JS_HOOK, JS_HOOK_NEW, 1)
    out = out.replace("</main>", SECTION + "</main>", 1)
    out = out.replace("</script>", JS_FN + "</script>", 1)
    open(PATH, "w", encoding="utf-8").write(out)
    print("OK: 注入 space tab (%d -> %d B), 备份 %s.bak-%s" % (len(src), len(out), PATH, ts))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「小红 (Windows)」tab 打进 550C 服务站的 index.html —— 幂等。

为什么要有这个脚本: 550C 上的 index.html 不在本仓里(它是 /home/intel/zmax_web/console/
的静态页), 改一次就是手改一次。这里把三处插入点固化下来, 换机/重建站点时一条命令复现:

  scp intel@10.163.149.123:/home/intel/zmax_web/console/index.html /tmp/index.html
  python tools/publish_xiaohong_card.py --src /tmp/index.html --out /tmp/index_new.html
  scp /tmp/index_new.html intel@10.163.149.123:/home/intel/zmax_web/console/index.html

内容源: deploy/web/agent/xiaohong.json + xiaohong.html (同目录, 拷到站点的 agent/ 下)。
已含 tab 的页面直接跳过, 重复跑不会插两遍。
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAV_OLD = '  <button data-tab="agent">🤖 Agent 技能</button>\n</nav>'
NAV_NEW = ('  <button data-tab="agent">🤖 Agent 技能</button>\n'
           '  <button data-tab="xh">🧠 小红 (Windows)</button>\n</nav>')

SECTION = '''  <section id="xh">
    <div class="hint">Windows 工位机上的 Hermes agent「小红」· 仓库 D:\\zmax ·
      数据源 <a href="/agent/xiaohong.json" target="_blank" style="color:var(--cy)">/agent/xiaohong.json</a> ·
      整页 <a href="/agent/xiaohong.html" target="_blank" style="color:var(--cy)">/agent/xiaohong.html</a>
    </div>
    <div class="hint" id="xhsum">读取中…</div>
    <div class="grid" id="xhcards" style="max-width:960px"></div>
    <div class="t" style="font-size:12px;color:var(--dim);margin:18px 0 6px">今日动作（实测）</div>
    <table class="tbl" style="max-width:960px"><thead><tr><th style="width:80px">时间</th><th>做了什么</th></tr></thead><tbody id="xhrows"></tbody></table>
    <div class="t" style="font-size:12px;color:var(--dim);margin:18px 0 6px">与交接口径不一致（都已绕开） / 待办</div>
    <ul id="xhlists" style="font-size:12px;max-width:960px;padding-left:20px"></ul>
  </section>

'''

JS = '''
// ── 小红 (Windows 工位机) 卡片 — 读 /agent/xiaohong.json ──────────
(function(){
  const cards=document.getElementById('xhcards');
  if(!cards) return;
  const sum=document.getElementById('xhsum');
  const card=(t,n,p)=>`<div class="card"><div class="t">${t}</div><div class="n">${n}</div>${p?`<div class="p">${p}</div>`:''}</div>`;
  fetch('/agent/xiaohong.json?t='+Date.now(),{cache:'no-store'})
    .then(r=>{ if(!r.ok) throw new Error('HTTP '+r.status); return r.json(); })
    .then(d=>{
      sum.innerHTML=`<b style="color:var(--ok)">${d.agent}</b> · ${d.role} · ${d.host.name} · ${d.host.ip_lan} ·
        代码 <b style="color:var(--ok)">v${d.repo.version}</b> · tag <code>${d.repo.tag}</code> · commit <code>${d.repo.commit}</code> · 更新 ${d.updated}`;
      cards.innerHTML=
        card('主机', d.host.name, d.host.user+' · '+d.host.os+' · '+d.host.gpu.split(' · ')[0])+
        card('地址', d.host.ip_lan, d.host.ip_prod)+
        card('磁盘可用', 'C '+d.host.disk.C.split(' 可用')[0], 'D '+d.host.disk.D)+
        card('Windows 侧服务', d.state.windows_services_running+' 个在跑', d.state.control_console)+
        card('画布真源', d.state.canvas.nodes+' 节点 / '+d.state.canvas.links+' 连线', d.state.canvas.source)+
        card('仓库', d.repo.path, d.repo.note);
      document.getElementById('xhrows').innerHTML=d.today.map(x=>`<tr><td style="color:var(--dim)">${x.t}</td><td>${x.what}</td></tr>`).join('');
      document.getElementById('xhlists').innerHTML=
        d.findings.map(x=>`<li>${x}</li>`).join('')+
        d.pending.map(x=>`<li style="color:var(--warn)">待办: ${x}</li>`).join('');
    })
    .catch(e=>{ sum.innerHTML='<span style="color:var(--bad)">JSON 读取失败: '+e+'</span>'; });
})();
'''


def patch(html: str) -> str:
    """三处插入: nav 按钮 / section 块 / 渲染脚本。已存在则原样返回。"""
    if 'data-tab="xh"' in html and 'id="xhcards"' in html:
        return html
    if html.count(NAV_OLD) != 1:
        raise SystemExit('nav 锚点不唯一 (%d 处) — index.html 结构变了, 先看一眼再改'
                         % html.count(NAV_OLD))
    if html.count('  <section id="viz">') != 1:
        raise SystemExit('section 锚点不唯一 — index.html 结构变了')
    if html.count('\n</script>\n</body>') != 1:
        raise SystemExit('/script 收尾锚点不唯一 — index.html 结构变了')
    out = html.replace(NAV_OLD, NAV_NEW, 1)
    out = out.replace('  <section id="viz">', SECTION + '  <section id="viz">', 1)
    out = out.replace('\n</script>\n</body>', JS + '\n</script>\n</body>', 1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True, help='现有 index.html (可从 550C scp 下来)')
    ap.add_argument('--out', required=True, help='打完 tab 的输出文件')
    a = ap.parse_args()
    html = open(a.src, encoding='utf-8').read()
    out = patch(html)
    open(a.out, 'w', encoding='utf-8', newline='').write(out)
    print('%s → %s  %d B → %d B  %s' % (
        a.src, a.out, len(html.encode('utf-8')), len(out.encode('utf-8')),
        '已存在, 未改动' if out is html or out == html else '已注入 tab'))
    print('配套文件: %s/{xiaohong.json,xiaohong.html} → 站点 agent/' % HERE)
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_update_bundle.py — 生成"升级包 + 升级说明页" (供 550C:8888/update 对外)

老倪 2026-12-07: 「保存数据, 保存记忆… 准备关机切 Windows。你要留下升级提示,
              在 550C 的 8888 服务 update 路径, 提供升级的必要信息, 让 Windows 同步升级到
              5.50.787, 所有功能/服务/数据都要同步」

产物 (输出目录, 默认 deploy/update/<版本>):
    index.html          升级说明页 (人看; 表格/命令块一键复制)
    manifest.json       机器读: 版本/提交/清单/哈希/服务/数据/步骤
    SHA256SUMS          对所有产物 + 关键文件的 sha256
    sync_windows.ps1    Windows 一键同步脚本 (git 拉 tag + 技能/记忆 + 数据核验 + 自检)
    README.md           纯文本版说明 (SSH/离线也能看)
    skills.zip          技能 + 记忆 (软链已解引用 cp -L 等效, 见打包红线)
    data_core.zip       关键小数据 (点位/标定/ss_live 配置/CPM 记忆), 大权重不进包

用法:
    python3 tools/make_update_bundle.py                # 版本取 VERSION.md 最新
    python3 tools/make_update_bundle.py --version 5.50.787 --out deploy/update/5.50.787
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ── 要一起同步的数据(小体量, 关键) ────────────────────────────────────────────
DATA_CORE = [
    "data/skills/l2_atomic/place_cells.json",
    "zmax_data/ss_live/ar_cmd.json",
    "zmax_data/ss_live/ar_cmd_chain.json",
    "zmax_data/ss_live/cpm11_memory.jsonl",
    "zmax_data/ss_live/skill_dispatch.json",
    "zmax_data/rokae_sdk/tcp_out/latest.json",
    "zmax_data/rokae_sdk/tcp_out/state.json",
    "data/database/zmax/sources/canvas/state_space_obs.json",
    "data/database/zmax/sources/canvas/state_space.json",
    "server/services.json",
    "server/arch_map.json",
    "VERSION.md",
    ".hermes/launch.json",
]
# 技能/记忆目录 (打包时解引用软链)
SKILL_DIRS = ["docs/skills/hermes-all", "docs/skills/xspace", ".hermes/skills", ".hermes/memories"]


def sh(cmd: str) -> str:
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=REPO).stdout.strip()


def latest_version() -> str:
    """VERSION.md 里最新的 vX.Y.Z (版本历史表从上到下)"""
    try:
        txt = open(os.path.join(REPO, "VERSION.md"), encoding="utf-8").read()
    except OSError:
        return "0.0.0"
    vs = re.findall(r"v(5\.\d+\.\d+)", txt)
    if not vs:
        return "0.0.0"
    def key(v):
        return tuple(int(x) for x in v.split("."))
    return max(vs, key=key)


def count_files(root: str, exts=None, skip=(".git", "node_modules", "__pycache__", ".venv",
                                           "hf", "models", "weights", "videos", "record", "datasets",
                                           "site-packages", "dist", "build", ".mypy_cache")) -> int:
    n = 0
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in skip]
        for f in fns:
            if exts and not f.endswith(tuple(exts)):
                continue
            n += 1
    return n


def dir_size(p: str) -> int:
    tot = 0
    for dp, dns, fns in os.walk(p):
        dns[:] = [d for d in dns if d not in (".git", "__pycache__", "node_modules")]
        for f in fns:
            try:
                tot += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return tot


def sha256_file(p: str) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def zip_dir(zf: zipfile.ZipFile, src: str, arc_prefix: str, budget=None):
    """把目录写进 zip; 软链解引用(打包红线: cp -L 等效, 否则 Windows 画布崩)"""
    for dp, dns, fns in os.walk(src):
        dns[:] = [d for d in dns if d not in (".git", "__pycache__", "node_modules")]
        for f in sorted(fns):
            full = os.path.join(dp, f)
            try:
                if os.path.islink(full) and not os.path.exists(full):
                    continue
                data = open(full, "rb").read()
            except OSError:
                continue
            if budget is not None:
                budget[0] -= len(data)
                if budget[0] < 0:
                    return
            rel = os.path.relpath(full, src)
            zf.writestr(os.path.join(arc_prefix, rel), data)


def build(out: str, version: str) -> dict:
    os.makedirs(out, exist_ok=True)
    head = sh("git log -1 --format='%H'")
    short = sh("git log -1 --format='%h'")
    when = sh("git log -1 --format='%ad' --date='format:%Y-%m-%d %H:%M'")
    subject = sh("git log -1 --format='%s'")
    branch = sh("git rev-parse --abbrev-ref HEAD")
    dirty = sh("git status --porcelain | wc -l")

    svc = json.load(open(os.path.join(REPO, "server/services.json"), encoding="utf-8"))
    services = svc.get("services", [])

    st_path = os.path.join(REPO, "reports/ss86_state/20261206_0903/state.json")
    nodes = {}
    if os.path.exists(st_path):
        s = json.load(open(st_path, encoding="utf-8"))
        nodes = {"saved_at": s.get("saved_at"), "total": s.get("nodes_total"),
                 "layers": s.get("layer_stats"),
                 "last_run": s.get("last_full_run", {}).get("lines", [])}

    code_dirs = [d for d in ("tools", "src", "server", "dds", "docs", "tests", "scripts", "framework")
                 if os.path.isdir(os.path.join(REPO, d))]
    counts = {
        "py": sum(count_files(os.path.join(REPO, d), [".py"]) for d in code_dirs),
        "doc": sum(count_files(os.path.join(REPO, d), [".md", ".docx", ".pdf", ".pptx", ".xlsx"]) for d in code_dirs),
        "skills": sum(len(fs) for _, _, fs in os.walk(os.path.join(REPO, "docs/skills"))) if os.path.isdir(os.path.join(REPO, "docs/skills")) else 0,
        "data_gb": round(dir_size(os.path.join(REPO, "zmax_data")) / float(1 << 30), 1),
    }

    # ── skills.zip (技能+记忆) ───────────────────────────────────────────────
    skills_zip = os.path.join(out, "skills.zip")
    n_sk = 0
    with zipfile.ZipFile(skills_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for d in SKILL_DIRS:
            p = os.path.join(REPO, d)
            if os.path.isdir(p):
                before = len(zf.namelist())
                zip_dir(zf, p, d.replace("/", "_"))
                n_sk += len(zf.namelist()) - before

    # ── data_core.zip (关键小数据, 上限 60MB) ──────────────────────────────
    data_zip = os.path.join(out, "data_core.zip")
    budget = [60 * 1024 * 1024]
    n_d = 0
    with zipfile.ZipFile(data_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in DATA_CORE:
            p = os.path.join(REPO, rel)
            if os.path.isfile(p):
                b = open(p, "rb").read()
                if len(b) <= budget[0]:
                    budget[0] -= len(b)
                    zf.writestr(rel, b)
                    n_d += 1

    sha_skills = sha256_file(skills_zip)
    sha_data = sha256_file(data_zip)

    manifest = {
        "ok": True,
        "version": version,
        "tag": "v" + version,
        "commit": head,
        "commit_short": short,
        "commit_time": when,
        "commit_subject": subject,
        "branch": branch,
        "dirty_files": int(dirty or 0),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source_host": os.uname().nodename,
        "repo": "zmax (MikeBMW/zmax)",
        "counts": counts,
        "services": [{"id": s.get("id"), "name": s.get("name"), "port": s.get("port"),
                      "host": s.get("host"), "script": s.get("script")} for s in services],
        "payloads": [
            {"file": "skills.zip", "bytes": os.path.getsize(skills_zip), "n": n_sk,
             "sha256": sha_skills, "what": "技能库 + 记忆 (软链已解引用)"},
            {"file": "data_core.zip", "bytes": os.path.getsize(data_zip), "n": n_d,
             "sha256": sha_data, "what": "关键小数据 (点位/标定/ss_live/CPM记忆/服务清单)"},
        ],
        "nodes86": nodes,
        "steps_windows": [
            "1) 断开 550C 以外的写入; 备份 D:\\zmax → D:\\zmax_bak_<日期>",
            "2) cd D:\\zmax && git fetch --tags && git checkout v%s && git pull --ff-only" % version,
            "3) 解压 update\\skills.zip → 覆盖 技能库; update\\data_core.zip → 覆盖 data_core 对应路径",
            "4) python tools/canvas_selfheal.py  (新版必跑: 画布节点/接线自检)",
            "5) 启动控制台: D:\\ZMAX启动控制台.bat, 逐页确认 服务灯/相机/AOI/位姿 全绿",
        ],
        "verify": ["sha256sum -c SHA256SUMS", "curl http://192.168.23.70:8888/update.json"],
        "rollback": ["git checkout v5.50.786", "恢复 D:\\zmax_bak_<日期>"],
    }

    # ── SHA256SUMS ──────────────────────────────────────────────────────────
    sums = []
    for f in ("skills.zip", "data_core.zip", "manifest.json"):
        p = os.path.join(out, f)
        if os.path.exists(p):
            sums.append("%s  %s" % (sha256_file(p), f))
    open(os.path.join(out, "SHA256SUMS"), "w", encoding="utf-8").write("\n".join(sums) + "\n")

    json.dump(manifest, open(os.path.join(out, "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    # ── index.html ──────────────────────────────────────────────────────────
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(html(manifest))
    open(os.path.join(out, "README.md"), "w", encoding="utf-8").write(readme(manifest))
    open(os.path.join(out, "sync_windows.ps1"), "w", encoding="utf-8").write(ps1(manifest))
    return manifest


def html(m: dict) -> str:
    rows_svc = "\n".join(
        "<tr><td class='id'>%s</td><td>%s</td><td class='pt'>%s</td><td class='hs'>%s</td></tr>"
        % (s["id"], s["name"], s["port"], s["host"]) for s in m["services"])
    steps = "\n".join(
        "<li><span class='st'>%s</span></li>" % s.replace("<", "&lt;") for s in m["steps_windows"])
    payloads = "\n".join(
        "<tr><td class='id'>%s</td><td>%s</td><td class='pt'>%.1f MB</td><td class='hs'>%d 个文件</td>"
        "<td class='mono'>%s…</td></tr>"
        % (p["file"], p["what"], p["bytes"] / 1048576.0, p["n"], p["sha256"][:16]) for p in m["payloads"])
    nodes = m.get("nodes86") or {}
    layer = nodes.get("layers") or {}
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Z-MAX 升级 · v{m['version']} · 550C</title>
<style>
:root{{--bg:#0a0e14;--pn:#121821;--pn2:#0f141c;--ln:#1e2836;--tx:#c9d4e3;--dim:#6b7a90;
--ok:#3fb950;--warn:#d29922;--cy:#58a6ff}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--tx);
font:14px/1.7 system-ui,"Noto Sans CJK SC",sans-serif}}
header{{padding:18px 26px;border-bottom:1px solid var(--ln);display:flex;align-items:baseline;gap:16px;flex-wrap:wrap}}
h1{{font-size:19px;margin:0}} .badge{{background:#16351f;color:var(--ok);border:1px solid #1f5130;
padding:2px 9px;border-radius:99px;font-size:12px}}
.sub{{color:var(--dim);font-size:12px}}
main{{padding:18px 26px 60px;max-width:1180px}}
section{{background:var(--pn);border:1px solid var(--ln);border-radius:10px;padding:16px 18px;margin:0 0 14px}}
h2{{font-size:15px;margin:0 0 10px}}
table{{width:100%;border-collapse:collapse}} th,td{{padding:6px 8px;border-bottom:1px solid var(--ln);text-align:left}}
th{{font-size:12px;color:var(--dim);font-weight:500}}
.mono,.mono td,td.mono{{font-family:ui-monospace,monospace;font-size:12.5px}}
.id{{font-family:ui-monospace,monospace;color:var(--cy)}} .pt{{font-variant-numeric:tabular-nums}}
.hs{{color:var(--dim);font-size:12px}}
ol{{margin:6px 0 0;padding-left:22px}} li{{margin:5px 0}}
.st{{display:inline-block}}
pre{{background:var(--pn2);border:1px solid var(--ln);border-radius:8px;padding:10px 12px;overflow:auto;
font:12.5px/1.75 ui-monospace,monospace;color:#dbe7f3;margin:8px 0 0}}
.btn{{float:right;font:12px system-ui;padding:3px 10px;border:1px solid var(--ln);background:#182231;
color:var(--tx);border-radius:6px;cursor:pointer}}
.btn:hover{{background:#1d2a3a}}
.kv{{display:grid;grid-template-columns:150px 1fr;gap:4px 14px;font-size:13px}}
.kv b{{color:var(--dim);font-weight:500}}
.ok{{color:var(--ok)}} .warn{{color:var(--warn)}}
</style></head><body>
<header>
  <h1>Z-MAX 升级说明 · v{m['version']}</h1>
  <span class="badge">目标端: Windows</span>
  <span class="sub">提交 {m['commit_short']} · {m['commit_time']} · 生成 {m['generated_at']} · 源 {m['source_host']}</span>
</header>
<main>

<section>
  <h2>一口话</h2>
  <div>Windows 侧把 <code>update\\sync_windows.ps1</code> 跑一遍，或按下面 5 步手动执行，即可从当前版本同步升到
  <b>v{m['version']}</b>（tag <code>{m['tag']}</code>，提交 <code>{m['commit_short']}</code>）。
  代码走 git，技能/记忆与小数据走本页的两个 zip，模型权重/录像等大文件不进包（走数据盘）。</div>
  <pre>git fetch --tags &amp;&amp; git checkout {m['tag']} &amp;&amp; git pull --ff-only
# 然后: 解压 skills.zip + data_core.zip, 跑 canvas_selfheal, 起控制台</pre>
</section>

<section>
  <h2>版本与仓库</h2>
  <div class="kv">
    <b>版本</b><div>v{m['version']} <span class="hs">（tag {m['tag']}）</span></div>
    <b>提交</b><div class="mono">{m['commit']}</div>
    <b>提交说明</b><div>{m['commit_subject']}</div>
    <b>分支 / 未提交</b><div>{m['branch']} · 工作区改动 {m['dirty_files']} 个（已在包内体现，如需干净基线请以 tag 为准）</div>
    <b>代码/文档/技能/数据</b><div>{m['counts']['py']} py · {m['counts']['doc']} 文档 · {m['counts']['skills']} 技能文件 · {m['counts']['data_gb']} GB 数据</div>
    <b>服务</b><div>{len(m['services'])} 个（见下表）</div>
  </div>
</section>

<section>
  <h2>同步步骤（Windows，按顺序）</h2>
  <ol>{steps}</ol>
  <pre>cd D:\\zmax
git fetch --tags
git checkout {m['tag']}
git pull --ff-only
Expand-Archive -Force .\\update\\skills.zip .\\docs\\skills\\_stage
Expand-Archive -Force .\\update\\data_core.zip .
python tools\\canvas_selfheal.py
.\\ZMAX启动控制台.bat</pre>
</section>

<section>
  <h2>随包文件（下载地址：本页同目录）</h2>
  <table><thead><tr><th>文件</th><th>内容</th><th>大小</th><th>数量</th><th>sha256</th></tr></thead>
  <tbody>{payloads}</tbody></table>
  <pre>curl -O http://192.168.23.70:8888/update/skills.zip
curl -O http://192.168.23.70:8888/update/data_core.zip
curl -O http://192.168.23.70:8888/update/SHA256SUMS
sha256sum -c SHA256SUMS</pre>
</section>

<section>
  <h2>服务清单（{len(m['services'])} 个 · 同步后逐个确认）</h2>
  <table><thead><tr><th>id</th><th>名称</th><th>端口</th><th>宿主</th></tr></thead><tbody>{rows_svc}</tbody></table>
</section>

<section>
  <h2>86 节点连续运行态（本机最后一份）</h2>
  <div class="kv">
    <b>快照时间</b><div>{nodes.get('saved_at','—')}</div>
    <b>节点数</b><div>{nodes.get('total','—')} 个（L1 {layer.get('1','?')} · L2 {layer.get('2','?')} · L3 {layer.get('3','?')} · L4 {layer.get('4','?')} · L5 {layer.get('5','?')}）</div>
    <b>上一轮日志</b><div class="mono">{(nodes.get('last_run') or ['—'])[-1]}</div>
  </div>
  <div class="hs">状态文件：<code>reports/ss86_state/20261206_0903/state.json</code> · 单步入口 <code>tools/ss_backend_run.py</code> · 节奏 <code>ZMAX_BE_PACE_MS</code></div>
</section>

<section>
  <h2>校验与回滚</h2>
  <pre># 校验
sha256sum -c SHA256SUMS
curl -s http://192.168.23.70:8888/update.json | head -40

# 回滚到上一版
git checkout v5.50.786
# 或整目录还原
move D:\\zmax D:\\zmax_fail_%DATE% &amp;&amp; move D:\\zmax_bak_%DATE% D:\\zmax</pre>
</section>

<section>
  <h2>注意（红线）</h2>
  <ul>
    <li>打包/复制必须 <b>软链解引用</b>（本包已做）：Windows 上带软链的画布会崩。</li>
    <li>新版第一次启动<b>必须</b>跑 <code>tools/canvas_selfheal.py</code>，否则画布节点/接线可能不自愈。</li>
    <li>大文件（权重/录像/rosbag/zip）<b>不进 git</b>，走数据盘；本次未打包权重。</li>
    <li>版本号只认 <code>VERSION.md</code>；本页数字由生成脚本现算，不手写。</li>
  </ul>
</section>

</main>
<script>
document.querySelectorAll('pre').forEach(function(pre){{
  var b=document.createElement('button'); b.className='btn'; b.textContent='复制';
  b.onclick=function(){{
    navigator.clipboard.writeText(pre.innerText).then(function(){{
      b.textContent='✅ 已复制'; setTimeout(function(){{b.textContent='复制';}},1500);
    }}).catch(function(){{ b.textContent='选中后 Ctrl+C'; }});
  }};
  pre.style.position='relative'; pre.appendChild(b);
}});
</script>
</body></html>"""


def readme(m: dict) -> str:
    L = []
    L.append("Z-MAX 升级说明 v%s (tag %s)" % (m["version"], m["tag"]))
    L.append("=" * 60)
    L.append("提交      : %s (%s)" % (m["commit"], m["commit_time"]))
    L.append("说明      : %s" % m["commit_subject"])
    L.append("生成      : %s @ %s" % (m["generated_at"], m["source_host"]))
    L.append("规模      : %d py / %d 文档 / %d 技能 / %.1f GB 数据 / %d 服务"
             % (m["counts"]["py"], m["counts"]["doc"], m["counts"]["skills"],
                m["counts"]["data_gb"], len(m["services"])))
    L.append("")
    L.append("随包: skills.zip (技能+记忆) / data_core.zip (关键小数据) / SHA256SUMS")
    for p in m["payloads"]:
        L.append("  - %-14s %6.1f MB  %4d 个  sha256=%s" % (p["file"], p["bytes"] / 1048576.0, p["n"], p["sha256"][:16]))
    L.append("")
    L.append("Windows 步骤:")
    for s in m["steps_windows"]:
        L.append("  " + s)
    L.append("")
    L.append("命令:")
    L.append("  cd D:\\zmax && git fetch --tags && git checkout %s && git pull --ff-only" % m["tag"])
    L.append("  Expand-Archive -Force .\\update\\skills.zip .\\docs\\skills\\_stage")
    L.append("  Expand-Archive -Force .\\update\\data_core.zip .")
    L.append("  python tools\\canvas_selfheal.py")
    L.append("")
    L.append("校验: sha256sum -c SHA256SUMS")
    L.append("回滚: git checkout v5.50.786")
    return "\n".join(L) + "\n"


def ps1(m: dict) -> str:
    return r"""# sync_windows.ps1 — Z-MAX 同步升级到 v%(ver)s (生成于 %(gen)s)
# 用法: 右键"使用 PowerShell 运行", 或在 D:\zmax 下执行:
#   powershell -ExecutionPolicy Bypass -File .\update\sync_windows.ps1
$ErrorActionPreference = "Stop"
$Hub     = "http://192.168.23.70:8888"
$Version = "v%(ver)s"
$Repo    = if ($env:ZMAX_REPO) { $env:ZMAX_REPO } else { "D:\zmax" }
$Stamp   = Get-Date -Format "yyyyMMdd_HHmm"

Write-Host "== Z-MAX 升级 -> $Version ==" -ForegroundColor Cyan
Write-Host "仓库: $Repo"

# 0) 读清单 (确认 550C 上的版本与哈希)
$man = (Invoke-WebRequest -UseBasicParsing "$Hub/update/manifest.json").Content | ConvertFrom-Json
Write-Host ("远端版本: v" + $man.version + "  提交: " + $man.commit_short)
if ("v" + $man.version -ne $Version) { Write-Warning "远端版本 ($($man.version)) 与脚本目标 ($Version) 不一致, 继续按远端走" }

# 1) 备份
$Bak = "D:\zmax_bak_$Stamp"
if (Test-Path $Repo) {
  Write-Host "备份 -> $Bak"
  robocopy $Repo $Bak /E /NFL /NDL /NJH /NJS /XD .git node_modules __pycache__ .venv | Out-Null
}

# 2) 代码: git 拉 tag
Push-Location $Repo
git fetch --tags
git checkout $Version
git pull --ff-only
Pop-Location

# 3) 技能 + 记忆, 关键小数据 (软链已在包内解引用)
$tmp = Join-Path $env:TEMP "zmax_upd_$Stamp"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
foreach ($f in @("skills.zip", "data_core.zip", "SHA256SUMS")) {
  Invoke-WebRequest -UseBasicParsing "$Hub/update/$f" -OutFile (Join-Path $tmp $f)
}
# 校验
$sums = Get-Content (Join-Path $tmp "SHA256SUMS")
foreach ($line in $sums) {
  if ($line -match "^\s*([0-9a-f]{64})\s+(.+)$") {
    $want = $Matches[1]; $name = $Matches[2].Trim()
    $p = Join-Path $tmp $name
    if (Test-Path $p) {
      $got = (Get-FileHash -Algorithm SHA256 $p).Hash.ToLower()
      if ($got -ne $want) { throw "校验失败: $name" }
      Write-Host "  ok  $name"
    }
  }
}
Expand-Archive -Force (Join-Path $tmp "skills.zip")     (Join-Path $Repo "update\_skills")
Expand-Archive -Force (Join-Path $tmp "data_core.zip")  $Repo
Write-Host "技能已解到 $Repo\update\_skills (按需合并到 docs\skills / .hermes)"

# 4) 自检
Set-Location $Repo
python tools\canvas_selfheal.py

# 5) 服务清单提示
Write-Host ""
Write-Host "服务应全部起来 (端口):" -ForegroundColor Cyan
$man.services | ForEach-Object { Write-Host ("  {0,-12} {1,6}  {2}" -f $_.id, $_.port, $_.name) }
Write-Host ""
Write-Host "启动控制台: $Repo\ZMAX启动控制台.bat" -ForegroundColor Green
Write-Host "回滚: git checkout v5.50.786 ; 备份在 $Bak" -ForegroundColor Yellow
""" % {"ver": m["version"], "gen": m["generated_at"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    ver = a.version or latest_version()
    out = a.out or os.path.join(REPO, "deploy", "update", "v" + ver)
    m = build(out, ver)
    print(json.dumps({"out": out, "version": m["version"], "commit": m["commit_short"],
                      "payloads": [(p["file"], round(p["bytes"] / 1048576.0, 1)) for p in m["payloads"]],
                      "services": len(m["services"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

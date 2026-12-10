#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space 清单页 — 汇总 8888 下所有三视图页面的链接 (端口 8888)

建站需求 (2026-12-06): 把 space 路径下的三视图汇总成一个清单页。

本文件是清单的唯一真源: 新增一个 space_*_page.py 时, 在这里 ITEMS 里加一行即可
(名称 / 路径 / 关键尺寸 / 几何结构 / 建立时间), 页面和 /space/list.json 同时生效。
"""

BASE = "http://127.0.0.1:8888"

# (key, 名称, 关键尺寸, 几何结构(形状/构成 + 数据来源), 建立时间)
ITEMS = [
    ("tensor/YOLO/STRUCTURE", "YOLO 主干结构 · 1数字1方块", "27 个卷积层 · 1,267,632 个权重",
     "每层 nn.Conv2d.weight 直接摊开: 1 个数字 = 1 个 1mm 方块 (x=输入通道 y=输出通道 z=核位置) · 真源 zmax_data/ss_live/yolo_backbone_voxel.json",
     "2026-12-10 10:50"),
    ("tensor/YOLO/BACKBONE", "YOLO 主干网中间层", "10 层 · 320²→20² · 通道 16→256",
     "每层 forward hook 真实特征图 · 通道均值/峰值场 降采样 ≤64×64 · 真源 zmax_data/ss_live/yolo_backbone.json",
     "2026-12-10 10:45"),
    ("tensor/YOLO", "YOLO 输入张量",      "640 × 640 × 3 · 张量 (1,3,640,640)",
     "LetterBox(auto,stride32) → RGB → /255 → CHW · 真源 zmax_data/ss_live/yolo_input.json (yolo_input_snapshot.py 实跑落盘)",
     "2026-12-10 10:35"),
    ("tray",     "左盘 tray",            "545 × 380 × 10 · 30 模块 (3 排 × 10)",
     "盒体 545×380×10 · 3 排 × 10 槽 · 槽 36×42 · 节距 49/124 (取 8797 场景 MOD30)",
     "2026-12-06 17:40"),
    ("pan",      "4# 方盘 pan",          "315 × 230 × 40 · 12 竖放 + 4 横放",
     "盒体 315×230×40 · 内腔 305×220 · 底 4 · 竖放 12 + 横放 4 (8797 CARRY.JOBS.box.pan)",
     "2026-12-06 18:18"),
    ("gripper",  "电动夹爪",             "36 × 40 × 80 · 总高 110 · 开口 20",
     "本体 36×40×80 · 两平行指 · 总高 110 · 开口 20 (需求给的尺寸区间内取值)",
     "2026-12-06 17:51"),
    ("eeprom",   "EEPROM 设备",          "100 × 100 × 50 · OSFP 槽 23.0×13.6",
     "盒体 100×100×50 · 前端 OSFP 槽 23.0×13.6 (外形取自需求, 槽口按 OSFP 标准)",
     "2026-12-06 17:59"),
    ("table",    "实验桌",               "1600 × 600 × 30 · 台高 750",
     "台面 1600×600×30 · 台高 750 (8797 cell.structure.table / floor, 地面 z=-750)",
     "2026-12-06 18:12"),
    ("operator", "女操作工",             "身高 1600 · 腿占 43%",
     "身高 1600 · 头 1/8 身高 · 腿根 0.475H · 肩 0.83H (人体比例, 主/侧/背三视)",
     "2026-12-06 18:34"),
    ("rack",     "三层架子车",           "600 × 450 × 750 · 层板 120/435/750",
     "600×450×750 · 三层板 z=120/435/750 · 立柱 40×40 + 脚轮 (外形取自需求)",
     "2026-12-06 18:39"),
    ("switch",   "800G 交换机",          "438 × 850 × 177.8 (4U) · 72×OSFP",
     "机箱 438×850×177.8 (4U) · 72 个 OSFP 口 · 单口 23×13.6 (NVIDIA Q3400-RA 规格)",
     "2026-12-06 19:39"),
    ("bi",       "BI 老化机架",          "700 × 560 × 1600 · 21 层 × 2 排 × 4",
     "机架 700×560×1600 · 21 层 × 2 排 × 4 模块 = 168 · 层距 66 · 首层 160",
     "2026-12-06 20:23"),
    ("bipcb",    "BI 测试 PCB 载板",     "300 × 200 × 1.6 · 42 块 × 4 = 168",
     "载板 300×200×1.6 · 每板 4 个 Cage · 42 板 × 4 = 168 (与 bi 同一套层距/列距)",
     "2026-12-06 20:39"),
    ("chamber",  "老化箱",               "内腔 1000×860×1900 · 外形 1200×1060×2100",
     "内腔 1000×860×1900 · 保温 100 · 外形 1200×1060×2100 (按 BI 机架三向加余量外扩)",
     "2026-12-06 20:28"),
    ("arm",      "单臂机器人(当前姿态)", "XMS5-R800 · TCP 实时",
     "XMS5-R800 · 7 条 link 点云 + 9 关节链 · 姿态与 TCP 实时取 (8797 /api/urdf + /api/tcp)",
     "2026-12-06 21:22"),
    ("cart",     "箱体小车(移动底盘)",   "600 × 800 × 750 · 轮 φ150×4",
     "底盘 600×800 · 本体高 680 · 总高 750 · 轮 φ150×4 (8797 tcp-ar.html CHS 常量)",
     "2026-12-06 21:25"),
    ("coc",      "COC 料笼",             "280 × 54 × 148 · 10 层 × 4 位 = 40 块裸板",
     "外形 280×54×148 · 10 层 · 每层 4 位 · 位节距 66 (板 60 + 空 6) · 侧板+角柱+托条 (COC 工序常规)",
     "2026-12-06 21:49"),
    ("cy",       "卡拉比-丘流形切面",    "亏格 g=6 · 7200 顶点 / 13680 面",
     "x⁵+y⁵=1 五次 Fermat 切面 (复二维→实二维) · 5 分支 · 孔洞数=亏格 6 · 逐点残差 3.6e-15 (calabi_yau.py 现算, 鼠标可旋转)",
     "2026-12-08 10:40"),
]


def html(base: str = "") -> str:
    """base: 外部可达前缀 (如 http://10.163.149.123:8888)，用于「复制全部链接」。
    空串时退回本机默认 BASE —— 页面本身一律用相对路径 /space/xx，反代/改端口都不漂。"""
    full = (base or BASE).rstrip("/")
    rows = "\n".join(
        f"""  <tr>
    <td class="n">{i+1:02d}</td>
    <td class="nm"><a href="/space/{k}" target="_blank">{nm}</a></td>
    <td class="dm">{dim}</td>
    <td class="src">{struct}</td>
    <td class="tm">{created}</td>
    <td class="op"><a class="b" href="/space/{k}" target="_blank">{'🖱 可旋转 ↗' if k == 'cy' else '三视图 ↗'}</a>
        <a class="b g" href="/space/{k}.json" target="_blank">JSON</a></td>
  </tr>""" for i, (k, nm, dim, struct, created) in enumerate(ITEMS))

    links = "\\n".join(f"{full}/space/{k}" for k, *_ in ITEMS)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>space · 三视图清单 ({len(ITEMS)})</title>
<style>
 :root{{--ln:#e2e8f0;--tx:#111827;--dim:#64748b;--cy:#0b7f8b;--bg:#fff}}
 *{{box-sizing:border-box}}
 body{{margin:0;background:var(--bg);color:var(--tx);font:14px/1.65 system-ui,"Noto Sans CJK SC",sans-serif}}
 header{{display:flex;align-items:baseline;gap:14px;padding:16px 22px;border-bottom:1px solid var(--ln)}}
 h1{{font-size:17px;margin:0;font-weight:600}}
 .sub{{font-size:12px;color:var(--dim)}}
 main{{padding:10px 22px 40px;max-width:1280px}}
 table{{width:100%;border-collapse:collapse;margin-top:8px}}
 th,td{{text-align:left;padding:9px 8px;border-bottom:1px solid var(--ln);vertical-align:middle}}
 th{{font-size:12px;color:var(--dim);font-weight:500;border-bottom:1px solid #cbd5e1}}
 td.n{{color:#94a3b8;font-variant-numeric:tabular-nums;width:44px;font-size:12px}}
 td.nm{{white-space:nowrap}}
 td.nm a{{color:var(--tx);font-weight:600;text-decoration:none;border-bottom:1px dashed transparent}}
 td.nm a:hover{{border-bottom-color:var(--cy);color:var(--cy)}}
 td.dm{{font-family:ui-monospace,monospace;font-size:12.5px;color:#0f172a;white-space:nowrap}}
 td.src{{font-size:12px;color:var(--dim)}}
 td.tm{{font-size:12px;color:var(--dim);white-space:nowrap;font-variant-numeric:tabular-nums;width:128px}}
 td.op{{width:180px;white-space:nowrap;text-align:right}}
 .b{{display:inline-block;font-size:12px;padding:3px 9px;border:1px solid var(--ln);border-radius:6px;
     color:var(--cy);text-decoration:none;background:#fff;margin-left:6px}}
 .b:hover{{background:#f1f7f9;border-color:#b9d8de}}
 .b.g{{color:var(--dim)}}
 .btn{{font:12px system-ui;padding:6px 12px;border:1px solid var(--ln);background:#fff;border-radius:6px;cursor:pointer;margin-left:auto}}
 .btn:hover{{background:#f2f6f8}}
 #lbx{{display:none;position:fixed;left:0;right:0;bottom:0;background:#0f172a;color:#e8eef5;padding:14px 22px;
      box-shadow:0 -6px 24px rgba(15,23,42,.25);z-index:9}}
 #lbx h3{{margin:0 0 8px;font-size:13px;font-weight:600}}
 #ltx{{width:100%;height:150px;font:12.5px/1.7 ui-monospace,monospace;background:#111c2b;color:#dbe7f3;
       border:1px solid #334155;border-radius:6px;padding:8px;resize:vertical}}
 #lx{{margin-top:8px;font:12px system-ui;padding:4px 12px;border:1px solid #334155;background:#1e293b;color:#e8eef5;
      border-radius:6px;cursor:pointer}}
 code{{background:#f6f8fa;padding:1px 5px;border-radius:4px;font-size:12px}}
</style></head><body>
<header>
  <h1>space · 三视图清单</h1>
  <span class="sub">{len(ITEMS)} 个页面 · 全部在 <code>{full}/space/…</code> · 每页右键可复制图片，JSON 为参数接口</span>
  <button class="btn" id="bc">📋 复制全部链接</button>
</header>
<main>
<table>
  <thead><tr><th>#</th><th>名称</th><th>关键尺寸 (mm)</th><th>几何结构</th><th>建立时间</th><th style="text-align:right">打开</th></tr></thead>
  <tbody>
{rows}
  </tbody>
</table>
<p class="sub" style="margin-top:18px">
  说明：页面由 <code>tools/space_server.py</code> 现算（同一份代码两端都跑；550C 走 systemd
  <code>zmax-space-8817</code> + nginx 8888 反代，Windows 裸进程直占 8888）；每页地址可带参数覆盖尺寸，例如
  <code>/space/bi?layers=24&amp;pitch=62</code>、<code>/space/switch?cols=36&amp;rows=2</code>。
</p>
</main>
<script>
const LINKS = `{links}`;
function showBox(){{
  var b=document.getElementById('lbx');
  b.style.display='block';
  var t=document.getElementById('ltx');
  t.value=LINKS; t.focus(); t.select();
}}
document.getElementById('bc').onclick = function(){{
  const el=document.getElementById('bc');
  const done=(ok)=>{{ el.textContent = ok ? `✅ 已复制 {len(ITEMS)} 条` : '⚠️ 已展开，Ctrl+C 复制';
                    setTimeout(()=>el.textContent='📋 复制全部链接', 2600); }};
  if(navigator.clipboard && navigator.clipboard.writeText){{
    navigator.clipboard.writeText(LINKS).then(()=>done(true)).catch(()=>{{ showBox(); done(false); }});
  }} else {{ showBox(); done(false); }}
}};
document.getElementById('lx').onclick = function(){{ document.getElementById('lbx').style.display='none'; }};
</script>
<div id="lbx">
  <h3>{len(ITEMS)} 条链接（已全选，Ctrl+C 复制；或右键复制）</h3>
  <textarea id="ltx" readonly></textarea>
  <button id="lx">关闭</button>
</div>
</body></html>"""

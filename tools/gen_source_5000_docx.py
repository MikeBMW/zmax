#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出 5000 行源程序 Word（软著鉴别材料：每页 50 行 / 共 100 页）

真实代码按模块顺序拼接，不重复、不填充；超出 5000 行处截断并标注。
用法: gui-venv311/bin/python tools/gen_source_5000_docx.py
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

import gen_soft_copyright_docx as M   # 复用 SW_ 常量与页眉页脚/域工具

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "软著" / "05_11D流形引擎_源程序_5000行.docx"

TARGET = 5000
PER_PAGE = 50
MONO = "Consolas"

# 模块顺序 = 调用依赖顺序：服务主体 → 度规 → 意图头 → 可视化数据 → 场景/管道
MODULES = [
    ("tools/space_manifold_service.py",
     "服务主体：配置 / 规划 / 修正 / 契约 / 调试口 / 调试页"),
    ("src/lerobot/manifold/core/metric_field.py",
     "11 维度规场：g 构造 / Cholesky 解算 / 正定性"),
    ("src/lerobot/manifold/intent_head.py",
     "L3 粗意图头：回归推理 / 步长限幅"),
    ("tools/space_manifold_hmi_page.py",
     "六窗数据服务：采样序列 / 甘特 / 代价"),
    ("tools/space_tray_scene_page.py",
     "场景与管道求解：六航点 / 盒距 / 松弛"),
]


def _dwidth(t):
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in t)


def _clip(t, cols):
    out, w = [], 0
    for ch in t:
        cw = 2 if ord(ch) > 0x2E7F else 1
        if w + cw > cols:
            break
        out.append(ch)
        w += cw
    return "".join(out)


def build_lines():
    out, meta = [], []
    for i, (rel, desc) in enumerate(MODULES, 1):
        p = ROOT / rel
        src = p.read_text(encoding="utf-8", errors="replace").splitlines()
        head = ["# " + "=" * 94,
                "# 模块 %d/%d  %s" % (i, len(MODULES), rel),
                "# %s" % desc,
                "# 源文件行数 %d" % len(src),
                "# " + "=" * 94]
        chunk = head + src + [""]
        room = TARGET - len(out)
        used = min(len(chunk), max(room, 0))
        out.extend(chunk[:used])
        meta.append({"i": i, "rel": rel, "full": len(src),
                     "used": max(0, min(len(src), used - len(head))), "desc": desc})
        if len(out) >= TARGET:
            break
    cut = False
    if len(out) >= TARGET:
        out = out[:TARGET - 1]
        out.append("# …… 已达材料 5000 行上限，后续程序从略 ……")
        cut = True
    while len(out) < TARGET:
        out.append("")
    return out[:TARGET], meta, cut


def main():
    lines, meta, cut = build_lines()
    n_pages = (len(lines) + PER_PAGE - 1) // PER_PAGE

    doc = Document()
    st = doc.styles["Normal"]
    st.font.size = Pt(7.5)
    st.font.name = MONO
    st.element.rPr.rFonts.set(qn("w:eastAsia"), M.CJK)

    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(15)
    sec.bottom_margin = Mm(12)
    sec.left_margin = Mm(18)
    sec.right_margin = Mm(13)
    sec.header_distance = Mm(8)
    sec.footer_distance = Mm(6)
    M.header_footer(doc, "%s %s  源程序" % (M.SW_FULL, M.SW_VER), footer_prefix="第 ")

    # ── 第 0 页：清单（不计入 100 页正文） ──
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("源 程 序 清 单")
    r.font.size = Pt(20)
    r.bold = True
    M.set_cjk(r, M.CJK_H)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run(M.SW_FULL + "  " + M.SW_VER)
    r.font.size = Pt(11)
    M.set_cjk(r, M.CJK_H)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("共 %d 行 · 每页 %d 行 · 共 %d 页" % (len(lines), PER_PAGE, n_pages))
    r.font.size = Pt(10)
    r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    M.set_cjk(r)

    doc.add_paragraph()
    rows = [["序", "源文件", "全文件", "本材料收录", "说明"]]
    for m in meta:
        rows.append([str(m["i"]), m["rel"], "%d 行" % m["full"], "%d 行" % m["used"], m["desc"]])
    sep = len(lines) - sum(m["used"] for m in meta)
    rows.append(["", "合计", "%d 行" % sum(m["full"] for m in meta),
                 "%d 行" % len(lines),
                 "含模块分隔注释 %d 行 · 每页 %d 行共 %d 页%s" % (sep, PER_PAGE, n_pages, "，末页截断" if cut else "")])
    tb = doc.add_table(rows=0, cols=5)
    tb.style = "Table Grid"
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    widths = [10, 72, 16, 19, 61]
    for row in rows:
        cells = tb.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            par = cells[i].paragraphs[0]
            par.paragraph_format.space_after = Pt(1)
            par.paragraph_format.line_spacing = 1.1
            r = par.add_run(str(v))
            r.font.size = Pt(8)
            r.bold = (row[0] in ("序", "") )
            M.set_cjk(r, M.CJK_H if r.bold else M.CJK)
    tb.autofit = False
    _sc = 156.0 / float(sum(widths))
    for i, w in enumerate(widths):
        tb.columns[i].width = Mm(w * _sc)      # 同时写 tblGrid, 否则 LibreOffice 仍按等宽排
    for row in tb.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Mm(w * _sc)

    doc.add_paragraph()
    for txt in [
        "说明一：本材料为软件源程序，按模块调用依赖顺序连续排列，行号连续，未做重复填充。",
        "说明二：代码为 Python 3.10 源码，含缩进与注释；单行超过 100 列（中文按 2 列计）时以“…”截尾，不改变语义。",
        "说明三：模块 1 为服务主体（HTTP 接口、规划、修正、契约、调试口、内嵌调试页）；模块 2 为 11 维度规场；"
        "模块 3 为粗意图头；模块 4 为六窗数据服务；模块 5 为摆盘场景与管道求解。",
        "说明四：本材料与《软件说明书》附录 C 的模块清单一致，行数为各源文件实际行数统计值。",
    ]:
        par = doc.add_paragraph()
        par.paragraph_format.line_spacing = 1.35
        r = par.add_run(txt)
        r.font.size = Pt(9)
        M.set_cjk(r)

    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ── 正文 100 页 ──
    for i, line in enumerate(lines, start=1):
        if i > 1 and (i - 1) % PER_PAGE == 0:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        par = doc.add_paragraph()
        pf = par.paragraph_format
        pf.line_spacing = Pt(14.5)   # 精确行距: 50 行 × 14.5pt = 256mm, 稳落 270mm 版心
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.left_indent = Pt(0)
        txt = line.replace("\t", "    ")
        if _dwidth(txt) > 100:
            txt = _clip(txt, 98) + "…"
        r1 = par.add_run("%4d  " % i)
        r1.font.size = Pt(7.5)
        r1.font.name = MONO
        r1.font.color.rgb = RGBColor(0x90, 0x90, 0x90)
        r2 = par.add_run(txt if txt else " ")
        r2.font.size = Pt(7.5)
        r2.font.name = MONO
        r2._element.get_or_add_rPr()
        rf = r2._element.rPr.find(qn("w:rFonts"))
        if rf is not None:
            rf.set(qn("w:eastAsia"), MONO)

    doc.save(OUT)
    print("输出:", OUT)
    print("行数 %d | 每页 %d | 正文 %d 页 | 文件 %.0f KB" % (len(lines), PER_PAGE, n_pages, OUT.stat().st_size / 1024))
    for m in meta:
        print("  模块%d  %-44s 全 %5d 行 / 收录 %5d 行" % (m["i"], m["rel"], m["full"], m["used"]))


if __name__ == "__main__":
    main()

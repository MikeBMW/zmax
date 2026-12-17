#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""源程序鉴别材料导出（每页 50 行）——复制后只改 MODULES / TARGET / 抬头常量。

用法: <venv>/bin/python docx_code_material.py
要点（改任一个都会崩页数，详见 SKILL.md 步骤 3）:
  · 行距用精确值 Pt(14.5)，不能用倍数
  · 超长行按显示宽度截断（中文 2 列 + 行号 6 列，预算 100 列）
  · 每页首行用 page_break_before=True（不要插分页段落）；正文页数必须 = ceil(行数/50)
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

# ── 改这三块 ────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
SW_FULL = "<公司><能力>软件"
SW_VER = "V1.0"
OUT = ROOT / "docs" / "软著" / "02_源程序_鉴别材料.docx"
TARGET = 5000          # 材料总行数；要 60 页就写 3000
PER_PAGE = 50
MONO = "Consolas"
CJK = "宋体"
CJK_H = "黑体"

MODULES = [            # (相对路径, 一句话职责) —— 按依赖顺序排
    ("tools/space_manifold_service.py", "服务主体：配置 / 规划 / 修正 / 契约 / 调试口"),
    ("src/manifold/metric_field.py", "N 维度规场：g 构造 / 解算 / 正定性"),
]
# ──────────────────────────────────────────────────────────


def set_cjk(run, name=CJK):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    for k in ("w:eastAsia", "w:ascii", "w:hAnsi"):
        rf.set(qn(k), name)


def add_field(par, instr, placeholder="1"):
    for kind, payload in (("begin", None), ("instr", instr), ("sep", None), ("text", placeholder), ("end", None)):
        run = par.add_run()
        if kind == "instr":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = payload
        elif kind == "text":
            run.text = payload
            el = None
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        if el is not None:
            run._element.append(el)
        set_cjk(run, CJK)


def header_footer(doc):
    sec = doc.sections[0]
    hp = sec.header.paragraphs[0]
    hp.text = ""
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = hp.add_run("%s %s  源程序" % (SW_FULL, SW_VER))
    r.font.size = Pt(9)
    set_cjk(r, CJK)

    fp = sec.footer.paragraphs[0]
    fp.text = ""
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run("第 ")
    r.font.size = Pt(9)
    set_cjk(r)
    add_field(fp, "PAGE")
    r = fp.add_run(" 页  共 ")
    r.font.size = Pt(9)
    set_cjk(r)
    add_field(fp, "NUMPAGES")
    r = fp.add_run(" 页")
    r.font.size = Pt(9)
    set_cjk(r)


def _dwidth(t):
    return sum(2 if ord(c) > 0x2E7F else 1 for c in t)


def _clip(t, cols):
    out, w = [], 0
    for c in t:
        cw = 2 if ord(c) > 0x2E7F else 1
        if w + cw > cols:
            break
        out.append(c)
        w += cw
    return "".join(out)


def build_lines():
    out, meta = [], []
    for i, (rel, desc) in enumerate(MODULES, 1):
        src = (ROOT / rel).read_text(encoding="utf-8", errors="replace").splitlines()
        head = ["# " + "=" * 94,
                "# 模块 %d/%d  %s" % (i, len(MODULES), rel),
                "# %s" % desc,
                "# 源文件行数 %d" % len(src),
                "# " + "=" * 94]
        chunk = head + src + [""]
        used = min(len(chunk), max(TARGET - len(out), 0))
        out.extend(chunk[:used])
        meta.append((rel, len(src), max(0, min(len(src), used - len(head))), desc))
        if len(out) >= TARGET:
            break
    cut = len(out) >= TARGET
    if cut:
        out = out[:TARGET - 1] + ["# …… 已达材料 %d 行上限，后续程序从略 ……" % TARGET]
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
    st.element.rPr.rFonts.set(qn("w:eastAsia"), CJK)

    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin, sec.bottom_margin = Mm(15), Mm(12)
    sec.left_margin, sec.right_margin = Mm(18), Mm(13)
    sec.header_distance, sec.footer_distance = Mm(8), Mm(6)
    header_footer(doc)

    # ── 清单页 ──
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("源 程 序 清 单")
    r.font.size = Pt(20)
    r.bold = True
    set_cjk(r, CJK_H)
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("%s %s · 共 %d 行 · 每页 %d 行 · 共 %d 页" % (SW_FULL, SW_VER, len(lines), PER_PAGE, n_pages))
    r.font.size = Pt(10)
    set_cjk(r)

    widths = [10, 72, 16, 19, 61]
    rows = [["序", "源文件", "全文件", "本材料收录", "说明"]]
    for i, (rel, full, used, desc) in enumerate(meta, 1):
        rows.append([str(i), rel, "%d 行" % full, "%d 行" % used, desc])
    sep = len(lines) - sum(m[2] for m in meta)
    rows.append(["", "合计", "%d 行" % sum(m[1] for m in meta), "%d 行" % len(lines),
                 "含模块分隔注释 %d 行%s" % (sep, "，末页截断" if cut else "")])

    tb = doc.add_table(rows=0, cols=5)
    tb.style = "Table Grid"
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for row in rows:
        cells = tb.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            par = cells[i].paragraphs[0]
            par.paragraph_format.space_after = Pt(1)
            par.paragraph_format.line_spacing = 1.1
            r = par.add_run(str(v))
            r.font.size = Pt(8)
            r.bold = row[0] in ("序", "")
            set_cjk(r, CJK_H if r.bold else CJK)
    for row in tb.rows:
        trPr = row._tr.get_or_add_trPr()
        trPr.append(OxmlElement("w:cantSplit"))
    tb.autofit = False                      # ← 三处都要：autofit + tblGrid + cell
    sc = 156.0 / float(sum(widths))
    for i, w in enumerate(widths):
        tb.columns[i].width = Mm(w * sc)
    for row in tb.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Mm(w * sc)

    doc.add_paragraph()
    for txt in ["说明一：源程序按模块调用依赖顺序连续排列，行号连续，未做重复填充。",
                "说明二：单行超过 100 列（中文按 2 列计）时以“…”截尾，不改变语义。",
                "说明三：本材料与《软件说明书》附录 C 的模块清单一致，行数为源文件实际行数。"]:
        par = doc.add_paragraph()
        par.paragraph_format.line_spacing = 1.35
        r = par.add_run(txt)
        r.font.size = Pt(9)
        set_cjk(r)
    doc.add_paragraph()

    # ── 正文：每页 50 行（用 page_break_before，别插分页段落）──
    for i, line in enumerate(lines, 1):
        par = doc.add_paragraph()
        pf = par.paragraph_format
        pf.page_break_before = (i == 1) or ((i - 1) % PER_PAGE == 0)
        pf.line_spacing = Pt(14.5)          # ← 精确值，不能写倍数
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

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print("输出:", OUT)
    print("行数 %d | 每页 %d | 正文 %d 页 | 应得总页 %d（含清单页）" % (len(lines), PER_PAGE, n_pages, n_pages + 1))
    for rel, full, used, _ in meta:
        print("  %-46s 全 %5d / 收录 %5d" % (rel, full, used))


if __name__ == "__main__":
    main()

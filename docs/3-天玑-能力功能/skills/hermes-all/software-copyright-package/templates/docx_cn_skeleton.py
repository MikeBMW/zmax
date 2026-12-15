# -*- coding: utf-8 -*-
"""中文正式文档 docx 骨架：CJK 字体 / 域 / 列宽归一表格 / 代码块 / 图注。

复制本文件改内容即可；生成后用 soffice 转 PDF 数页，再 docx_validate 校验。
"""
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

CJK, CJK_H, MONO = "宋体", "黑体", "Consolas"
TEXT_W_MM = 156.0          # A4 210 - 左边距 28 - 右边距 26


def set_cjk(run, name=CJK):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    for k in ("w:eastAsia", "w:ascii", "w:hAnsi"):
        rf.set(qn(k), name)


def add_field(par, instr, placeholder=""):
    """PAGE / NUMPAGES / TOC 域；打开后需 Ctrl+A → F9 才求值。"""
    for kind, text in (("begin", None), (None, instr), ("separate", None), (None, placeholder), ("end", None)):
        run = par.add_run()
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
            run._element.append(el)
        elif text == instr:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = instr
            run._element.append(el)
        else:
            run.text = text or ""
        set_cjk(run)


def style_doc(doc, body_pt=10.5):
    st = doc.styles["Normal"]
    st.font.size = Pt(body_pt)
    st.font.name = CJK
    st.element.rPr.rFonts.set(qn("w:eastAsia"), CJK)
    st.paragraph_format.line_spacing = 1.45
    for i, sz in ((1, 18), (2, 14), (3, 12)):
        h = doc.styles["Heading %d" % i]
        h.font.size = Pt(sz)
        h.font.bold = True
        h.font.color.rgb = RGBColor(0, 0, 0)
        h.font.name = CJK_H
        h.element.rPr.rFonts.set(qn("w:eastAsia"), CJK_H)


def header_footer(doc, header_text, prefix="第 "):
    sec = doc.sections[0]
    hp = sec.header.paragraphs[0]
    hp.text = ""
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = hp.add_run(header_text)
    r.font.size = Pt(9)
    set_cjk(r)
    fp = sec.footer.paragraphs[0]
    fp.text = ""
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for txt, fld in ((prefix, "PAGE"), (None, None), (" 页  共 ", "NUMPAGES"), (" 页", None)):
        if fld:
            add_field(fp, fld, "1")
        elif txt:
            r = fp.add_run(txt)
            r.font.size = Pt(9)
            set_cjk(r)


def add_table(doc, header, rows, widths=None, font_pt=9, style="Table Grid"):
    """列宽按 156mm 自动归一 + autofit=False，否则超宽会把每列挤成多行。"""
    t = doc.add_table(rows=1, cols=len(header))
    t.style = style
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        cell = t.rows[0].cells[i]
        cell.text = ""
        par = cell.paragraphs[0]
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = par.add_run(str(h))
        r.bold = True
        r.font.size = Pt(font_pt)
        set_cjk(r, CJK_H)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), "E8EEF7")
        cell._tc.get_or_add_tcPr().append(shd)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            par = cells[i].paragraphs[0]
            par.paragraph_format.line_spacing = 1.15
            par.paragraph_format.space_after = Pt(0)
            r = par.add_run(str(v))
            r.font.size = Pt(font_pt)
            set_cjk(r)
    if widths:
        scale = TEXT_W_MM / (float(sum(widths)) or 1.0)
        t.autofit = False
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Mm(w * scale)
    return t


def code_block(doc, text, size=8.5, shade="F4F4F4"):
    """带底纹代码块；keep_with_next 保证整块不被分页切开。"""
    for line in text.rstrip("\n").split("\n"):
        par = doc.add_paragraph()
        pf = par.paragraph_format
        pf.line_spacing = 1.0
        pf.space_after = Pt(0)
        pf.left_indent = Pt(12)
        pf.keep_together = True
        pf.keep_with_next = True
        r = par.add_run(line if line else " ")
        r.font.size = Pt(size)
        r.font.name = MONO
        pPr = par._element.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), shade)
        pPr.append(shd)


def caption(doc, text):
    par = doc.add_paragraph()
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    par.paragraph_format.keep_together = True
    par.paragraph_format.space_after = Pt(8)
    r = par.add_run(text)
    r.font.size = Pt(9)
    r.bold = True
    set_cjk(r, CJK_H)


def page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


if __name__ == "__main__":
    doc = Document()
    style_doc(doc)
    header_footer(doc, "示例软件 V1.0  说明书")
    doc.add_heading("1  示例章节", level=1)
    code_block(doc, '{"ok": true}')
    caption(doc, "图 1-1  示例")
    doc.save("demo.docx")

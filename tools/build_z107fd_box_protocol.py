# -*- coding: utf-8 -*-
"""Build Z107FD BOX 摆盘系统技术协议 (docx).

对外功能名称/编号/定义严格采用 /space/label 的 10 条 label；不写入内部工程编码/名称。
节拍、UPH 与系统设计框架采用 7 盘自动循环场景基线（210 件 / 780 s / 969 件/h）。
"""
import os
from docx import Document
from docx.shared import Mm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

OUT_DIR = "/home/ubuntu/Downloads"
ASSET_DIR = "/home/ubuntu/zmax/zmax_data/deliverables/z107fd_box"
OUT = os.path.join(OUT_DIR, "Z107FD BOX 摆盘系统技术协议.docx")

NAVY = RGBColor(0x1F, 0x4E, 0x79)
DARK = RGBColor(0x1A, 0x1A, 0x1A)
GRAY = RGBColor(0x59, 0x59, 0x59)
BLUE = RGBColor(0x2E, 0x75, 0xB6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "等线"
FONT_EN = "Arial"
USABLE_MM = 170.0

LABELS = [
    ("sOBJ-02-04", "光模块位姿估计(图像)", "无序来料分割、条码区域识别、拉环/正反面朝向判断"),
    ("MANI-05-02", "光模块柔性抓取", "针对IHS散热片的定制夹爪方案；平顶模块常规真空吸取"),
    ("MANI-03", "位置微调", "在粗定位完成后对XYZ位置进行微调 , 结合模型算法实现亚毫米级入槽（<=1mm）"),
    ("MANI-04", "姿态微调", "对Roll/Pitch/Yaw进行精细修正，防止因角度偏差碰撞,结合模型算法实现亚毫米级入槽（<=1mm）"),
    ("MANI-08", "双臂协同", "单台机器人的两条机械臂（左臂与右臂）在同一个物理工作空间内，围绕同一组任务（如正反向摆盘）进行实时动作配合控制。"),
    ("MANI-09", "多机动作协同", "两台或多台独立设备/机器人系统之间（如主双臂机器人、辅助机械臂），在更大的空间内，为了完成产线的物料流转（例如上下料），进行的联合调度与协同。"),
    ("MANI-10", "自动翻转放料", "根据拉环朝向自动翻转180度，满足运动包络约束，完成放下物料"),
    ("MANI-11", "盘搬运与调度（桌面）", "Tray盘自动叠盘、周转盘自动补盘和放盘、尾盘自动提示"),
    ("COM-07", "上位业务系统接口", "向MES、WMS、MCS或客户调度系统提供标准任务接口,扫码硬件接口预留，支持条码读取（sRMP-02 条码识别）并上报MES"),
    ("SAF-01-A01", "碰撞检测与避障", "融合头部环视视觉、机械臂状态和必要的近距传感器，对人员、设备及机器人自身运动进行安全约束。"),
]


def set_run_font(run, size=None, bold=None, color=None, name=FONT):
    run.font.name = FONT_EN
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def set_cell_margins(table, top=40, bottom=40, left=85, right=85):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tblPr.append(mar)


def set_table_borders(table, color="BFBFBF", sz="4"):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), sz)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tblPr.append(borders)


def mark_header_row(row):
    trPr = row._tr.get_or_add_trPr()
    h = OxmlElement("w:tblHeader")
    h.set(qn("w:val"), "true")
    trPr.append(h)


def no_split(row):
    trPr = row._tr.get_or_add_trPr()
    c = OxmlElement("w:cantSplit")
    c.set(qn("w:val"), "true")
    trPr.insert(0, c)


TBLPR_ORDER = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
               "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd",
               "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook",
               "tblCaption", "tblDescription", "tblPrChange"]


def reorder_tblPr(table):
    tblPr = table._tbl.tblPr
    children = list(tblPr)
    def key(el):
        tag = el.tag.split("}")[-1]
        return TBLPR_ORDER.index(tag) if tag in TBLPR_ORDER else 99
    children.sort(key=key)
    for c in children:
        tblPr.remove(c)
    for c in children:
        tblPr.append(c)


def set_col_widths(table, widths_mm):
    # fixed layout; widths are scaled to USABLE_MM
    total = sum(widths_mm)
    widths_mm = [w * USABLE_MM / total for w in widths_mm]
    tblPr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblPr.append(layout)
    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(int(Mm(USABLE_MM).twips)))
    tblW.set(qn("w:type"), "dxa")
    tblPr.append(tblW)
    # grid
    grid = table._tbl.tblGrid
    for i, gc in enumerate(grid.gridCol_lst):
        if i < len(widths_mm):
            gc.set(qn("w:w"), str(int(Mm(widths_mm[i]).twips)))
    for row in table.rows:
        for i, cell in enumerate(row.cells):
            if i < len(widths_mm):
                cell.width = Mm(widths_mm[i])
    reorder_tblPr(table)
    return widths_mm


def add_table(doc, headers, rows, widths, font_size=8.2, header_size=8.5, first_col_bold=False, align_center_cols=()):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table, "B4C6E7", "4")
    set_cell_margins(table)
    set_col_widths(table, widths)
    hdr = table.rows[0]
    mark_header_row(hdr)
    no_split(hdr)
    for i, h in enumerate(headers):
        cell = hdr.cells[i]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        shade(cell, "1F4E79")
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.15
        r = p.add_run(h)
        set_run_font(r, header_size, True, WHITE)
    for ridx, row in enumerate(rows, 1):
        cells = table.add_row().cells
        no_split(table.rows[-1])
        for i, val in enumerate(row):
            cell = cells[i]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            if ridx % 2 == 0:
                shade(cell, "F2F6FB")
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if i in align_center_cols or (i == 0 and len(headers) > 2) else WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.22
            lines = str(val).split("\n")
            for k, line in enumerate(lines):
                if k:
                    p.add_run().add_break()
                r = p.add_run(line)
                set_run_font(r, font_size, bool(first_col_bold and i == 0), DARK)
    return table


def add_body(doc, text, indent=True, size=10.5, bold=False, color=DARK, space_after=4, align=WD_ALIGN_PARAGRAPH.JUSTIFY):
    p = doc.add_paragraph()
    p.alignment = align
    pf = p.paragraph_format
    pf.line_spacing = 1.38
    pf.space_before = Pt(0)
    pf.space_after = Pt(space_after)
    if indent:
        pf.first_line_indent = Pt(size * 2)
    r = p.add_run(text)
    set_run_font(r, size, bold, color)
    return p


def add_bullet(doc, text, size=10.2):
    p = doc.add_paragraph(style="List Bullet")
    pf = p.paragraph_format
    pf.line_spacing = 1.3
    pf.space_before = Pt(0)
    pf.space_after = Pt(2)
    pf.left_indent = Mm(6)
    r = p.add_run(text)
    set_run_font(r, size, False, DARK)
    return p


def add_caption(doc, text, kind="表"):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if kind == "图" else WD_ALIGN_PARAGRAPH.LEFT
    pf = p.paragraph_format
    pf.space_before = Pt(5 if kind == "表" else 2)
    pf.space_after = Pt(2)
    pf.keep_with_next = True
    r = p.add_run(text)
    set_run_font(r, 8.8, True, NAVY)
    return p


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.space_before = Pt(15 if level == 1 else 9)
    p.paragraph_format.space_after = Pt(6 if level == 1 else 4)
    r = p.add_run(text)
    set_run_font(r, 15.5 if level == 1 else 12.5, True, NAVY)
    if level == 1:
        # bottom border line
        pPr = p._p.get_or_add_pPr()
        pbdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "8")
        bottom.set(qn("w:space"), "2")
        bottom.set(qn("w:color"), "1F4E79")
        pbdr.append(bottom)
        pPr.append(pbdr)
    return p


def add_note(doc, text, size=8.5):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.25
    r = p.add_run(text)
    set_run_font(r, size, False, GRAY)
    return p


def add_field(paragraph, instr, size=8, color=GRAY):
    r = paragraph.add_run()
    fldBegin = OxmlElement("w:fldChar")
    fldBegin.set(qn("w:fldCharType"), "begin")
    instrText = OxmlElement("w:instrText")
    instrText.set(qn("xml:space"), "preserve")
    instrText.text = f" {instr} "
    fldEnd = OxmlElement("w:fldChar")
    fldEnd.set(qn("w:fldCharType"), "end")
    r._r.append(fldBegin)
    r2 = paragraph.add_run()
    r2._r.append(instrText)
    r3 = paragraph.add_run()
    r3._r.append(fldEnd)
    for rr in (r, r2, r3):
        set_run_font(rr, size, False, color)


def setup_styles(doc):
    st = doc.styles["Normal"]
    st.font.name = FONT_EN
    st._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT)
    st.font.size = Pt(10.5)
    st.font.color.rgb = DARK
    st.paragraph_format.space_before = Pt(0)
    st.paragraph_format.space_after = Pt(4)
    st.paragraph_format.line_spacing = 1.38
    for lvl in (1, 2):
        hs = doc.styles[f"Heading {lvl}"]
        hs.font.name = FONT_EN
        hs._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT)
        hs.font.bold = True
        hs.font.color.rgb = NAVY
        hs.font.size = Pt(15.5 if lvl == 1 else 12.5)


def add_header_footer(doc):
    sec = doc.sections[0]
    sec.different_first_page_header_footer = True
    # header
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = hp.add_run("Z107FD BOX 摆盘系统技术协议 ｜ v1.0")
    set_run_font(r, 7.8, False, GRAY)
    # bottom border on header paragraph
    pPr = hp._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "4")
    bottom.set(qn("w:space"), "2")
    bottom.set(qn("w:color"), "B4C6E7")
    pbdr.append(bottom)
    pPr.append(pbdr)
    # footer
    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run("第 ")
    set_run_font(r, 8, False, GRAY)
    add_field(fp, "PAGE")
    r = fp.add_run(" 页 / 共 ")
    set_run_font(r, 8, False, GRAY)
    add_field(fp, "NUMPAGES")
    r = fp.add_run(" 页")
    set_run_font(r, 8, False, GRAY)


def build_cover(doc):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(25)
    r = p.add_run("Z107FD BOX")
    set_run_font(r, 28, True, NAVY)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("摆盘系统技术协议")
    set_run_font(r, 26, True, DARK)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(24)
    r = p.add_run("Technical Agreement for Z107FD BOX Tray Loading System")
    set_run_font(r, 10.5, False, GRAY)

    # thin rule
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(18)
    pPr = p._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "2E75B6")
    pbdr.append(bottom)
    pPr.append(pbdr)

    meta = [
        ("文件版本", "v1.0"),
        ("编制日期", "2026-12-25"),
        ("甲方（采购方）", "苏州旭创科技有限公司"),
        ("乙方（供应方）", "苏州智蜂创元科技有限公司"),
    ]
    t = doc.add_table(rows=0, cols=2)
    t.autofit = False
    set_col_widths(t, [38, 132])
    for k, v in meta:
        cells = t.add_row().cells
        for i, val in enumerate((k, v)):
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(val)
            set_run_font(r, 11 if i == 0 else 11, i == 0, NAVY if i == 0 else DARK)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run("修订记录")
    set_run_font(r, 11, True, NAVY)
    add_table(doc,
              ["版本", "日期", "修改内容", "编制/修改"],
              [["v1.0", "2026-12-25",
                "依据 Z107FD 技术协议基线编制；按对外统一 Label 名称与定义重构功能口径；补充 Z107FD BOX 系统方案、7 盘工艺、节拍/UPH 计算、验收判据与工程验证边界。",
                "乙方项目组"]],
              [16, 24, 108, 22], font_size=8.8, header_size=8.8,
              align_center_cols=(0, 1))

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("本文件为甲乙双方技术与验收依据，未经双方书面同意不得向第三方披露。")
    set_run_font(r, 8.5, False, GRAY)


def build_preamble(doc):
    add_heading(doc, "前言", 1)
    add_body(doc, "Z107FD BOX 摆盘系统（以下简称“本系统”）用于 800G/1.6T 光模块测试工位前端的自动摆盘：来料光模块经视觉引导定位后，由固定双臂机器人完成取件、翻面、转运并码入 Tray 盘；盘具由桌面叠盘与周转盘机构完成自动换盘、补盘和尾盘提示。本技术协议明确本系统的技术指标、系统架构、工艺方案、节拍与 UPH 计算、验收判据以及甲乙双方职责边界，作为设计、制造、调试、验收和交付的依据。")
    add_body(doc, "本协议所有对外功能名称、功能编号和定义，一律采用对外统一 Label 清单（见 2.1 节）；系统设计、操作界面、培训与验收文件均使用统一的 Label 名称。")
    add_body(doc, "本协议中的节拍和 UPH 以 7 盘自动循环场景的示教完整运行为基线：红 4 盘 → 绿 2 盘 → 黄 1 盘，共 7 盘 / 210 件 / 51 拍 / 780 s，整线单件节拍 3.71 s/件、整线 UPH 969 件/h。该组数据为当前场景完整运行实测值；真机验收按第 3 章连续运行复测，优化配置与底线口径见 2.6 节。")


def build_ch1(doc):
    add_heading(doc, "1 设备基本信息与职责边界", 1)
    add_heading(doc, "1.1 设备名称与型号", 2)
    add_table(doc, ["项目", "内容"], [
        ["设备名称", "Z107FD BOX 摆盘系统"],
        ["设备型号", "Z107FD BOX"],
        ["适用工序", "光模块（800G/1.6T）测试工位前端摆盘、分盘、翻面、入 Tray、满盘换盘、周转盘补盘与尾盘回收等工序。"],
        ["系统形态", "一体化箱式桌面摆盘工位：固定式双臂机器人、单/四吸盘与薄片夹末端、双翻转电机、三工位换夹治具、双桌与中间过渡台面、视觉感知及工位 HMI/数据服务。"],
        ["对外功能口径", "10 个对外统一 Label：sOBJ-02-04、MANI-05-02、MANI-03、MANI-04、MANI-08、MANI-09、MANI-10、MANI-11、COM-07、SAF-01-A01（名称与定义见 2.1 节）。"],
    ], [32, 138], font_size=9.0, header_size=9.0, first_col_bold=True)

    add_heading(doc, "1.2 项目背景与供货范围", 2)
    add_body(doc, "本系统基于 Z107FD 摆盘工位基线进行 BOX 化集成设计，不改动甲方测试工位的工艺路线及测试设备结构，替代人工重复吸取、翻面、摆盘与换盘操作。系统按前后双桌与中间过渡台面布局，盘具采用 4# 方盘（1×12 槽）与 Tray 盘（3×10 槽，30 槽）组合，作业批次按红色拉环 4 盘 → 绿色拉环 2 盘 → 黄色拉环/带散热片 1 盘组织。")
    add_body(doc, "乙方供货范围包括：Z107FD BOX 摆盘系统软硬件、双臂本体及末端执行机构、双翻转电机、三工位换夹治具、视觉感知与标定、盘搬运与调度、工位 HMI/数据服务、系统联调以及上位业务接口开发与联调配合。光模块、Tray 盘、周转盘、机种数模与样本由甲方提供。")
    add_body(doc, "系统边界内完成桌面范围内的 Tray 盘叠盘、周转盘补盘/放盘、满盘换盘与尾盘提示；跨工位/仓库到桌面的上游配送由甲方 AGV 或人工负责，系统按 COM-07 预留接口。现场设备长度不得超过 3.0 m、深度不得超过 1.5 m、高度不得超过 1.8 m；单站设计包络按 2.3 m × 1.5 m × 1.8 m 控制，最终以冻结总装图为准；影响进出电梯的尺寸段超过 2 m 时须分段运输。")

    add_heading(doc, "1.3 甲乙双方职责划分", 2)
    add_caption(doc, "表 1-1 甲乙双方职责划分（按对外统一 Label 名称）")
    add_table(doc, ["系统模块 / 对外功能", "乙方职责", "甲方职责"], [
        ["设备本体与工作台", "提供 Z107FD BOX 双臂本体、箱式工作台、双桌与中间过渡台面、末端与治具安装基准、防静电与安全结构设计制造。", "确认光模块机种、来料形态、Tray/周转盘规格、工位高度、现场边界及安全规范。"],
        ["sOBJ-02-04 光模块位姿估计(图像)", "提供 2D/3D 视觉、光模块位姿估计、容器/槽位/朝向感知算法、相机标定及运行维护接口。", "提供 11 机种图纸/数模/样本、来料包装规范、现场光照与环境条件。"],
        ["MANI-05-02 光模块柔性抓取\nMANI-03 位置微调\nMANI-04 姿态微调\nMANI-08 双臂协同\nMANI-10 自动翻转放料", "提供单吸盘/四吸盘/薄片夹、三工位自动换夹、双翻转电机、双臂协同、位置/姿态微调与入槽控制。", "提供样件、摆盘工艺验证条件、SN 绑定与异常处理策略，并参与真机调试验收。"],
        ["MANI-09 多机动作协同\nMANI-11 盘搬运与调度（桌面）", "提供 Tray 盘自动叠盘、周转盘自动补/放盘、满盘换盘、尾盘提示及桌面物流车导航/调度接口。", "提供盘具规格与数量、现场布局、过道/电梯条件以及 AGV/物流对接边界。"],
        ["SAF-01-A01 碰撞检测与避障", "提供碰撞检测与避障、安全通道/势场纠偏、急停/模式/互锁软件及安全调试。", "提供现场安全规范、E-stop/光幕/安全门接口与安全验收组织。"],
        ["COM-07 上位业务系统接口", "提供标准任务接口、状态/报警/追溯上报、条码读取接口预留及联调配合。", "提供 MES/WMS/MCS 接口规范、扫码硬件、网络、账号权限及业务数据。"],
        ["项目验收", "提供出厂/现场测试、培训、技术资料与问题闭环。", "提供场地、样件、试运行条件并组织 FAT/SAT 验收。"],
    ], [40, 65, 65], font_size=8.5, header_size=8.5, first_col_bold=True)

    add_heading(doc, "1.4 术语定义", 2)
    add_table(doc, ["术语", "定义"], [
        ["本系统 / Z107FD BOX", "Z107FD BOX 摆盘系统，单台设备内集成双臂机器人、视觉、末端、翻转、换夹、盘具与工位数据服务的箱式桌面摆盘工位。"],
        ["主机器人 / 双臂", "本系统内的左臂与右臂两条 6 轴机械臂；两臂在同一物理工作空间内围绕同一组任务进行实时动作配合。"],
        ["协同设备 / 多机", "主双臂机器人之外参与物料流转或盘具调度的辅助机械臂、桌面物流车等独立设备/系统。"],
        ["IHS / RHS", "IHS（Integrated Heat Spreader）集成散热盖；RHS（Ring Heatsink）带拉环散热片。"],
        ["6D 位姿", "目标在三维空间中的位置（x, y, z）与姿态（roll, pitch, yaw）六个自由度。"],
        ["TCP", "Tool Center Point，工具中心点；本系统用于描述吸盘/夹爪作用点及入槽定位点。"],
        ["Tray 盘", "目标摆盘盘具，规格 545 mm × 380 mm × 10 mm，3 排 × 10 列 = 30 槽，槽距按机种与吸盘间距匹配。"],
        ["4# 方盘 / 周转盘", "来源/周转盘具，规格 315 mm × 230 mm × 40 mm，1 排 × 12 槽，用于来料供给与回收。"],
        ["叠盘 / 补盘 / 尾盘", "Tray 盘自动叠盘、周转盘自动补盘和放盘、尾盘自动提示（对应 MANI-11 盘搬运与调度（桌面））。"],
        ["对外统一 Label", "本协议唯一对外功能命名的“编号 + 名称 + 定义”集合，共 10 条，见 2.1 节；操作界面、培训、验收与接口文档统一采用。"],
        ["安全必过项", "防跌落、越线干涉、防压损、紧急停止与互锁；任一项不通过即整体安全不通过。"],
        ["CT / UPH", "CT 为单件节拍（s/件）；UPH 为每小时产出件数（件/h），计算口径见 2.6 节。"],
    ], [34, 136], font_size=8.6, header_size=8.8, first_col_bold=True)


def build_ch2(doc):
    add_heading(doc, "2 系统总体方案与对外统一功能定义", 1)
    add_heading(doc, "2.1 对外统一功能名称（以 Label 清单为准）", 2)
    add_body(doc, "本协议对外功能统一采用下表 10 条 Label 的编号、名称与定义。编号、名称和定义与对外 Label 清单逐字一致；除本表外，不引入其他对外功能名称。")
    add_caption(doc, "表 2-1 对外统一功能名称与定义（10 条）")
    rows = []
    for lid, name, desc in LABELS:
        rows.append([lid, name, desc])
    add_table(doc, ["Label 编号", "统一名称", "定义（对外统一口径）"], rows,
              [30, 47, 93], font_size=8.6, header_size=8.8, first_col_bold=True)
    add_note(doc, "注：表中名称与定义作为本协议功能、指标、界面与验收的统一命名口径；正文中涉及这 10 项能力时均直接使用上述名称。")

    add_heading(doc, "2.2 系统三层设计框架（工艺—功能—服务）", 2)
    add_body(doc, "系统设计按“工艺层—功能层—服务层”三层组织：工艺层定义 7 盘自动循环；功能层在系统内部由 28 项原子能力组合实现，对外统一归并为 10 个 Label 名称；服务层提供 16 项支撑服务（算法 6 项、策略 2 项、学习 1 项、数据 4 项、接口 3 项）。支撑性感知、任务规划、流程编排、HMI、录制/回放与在线学习等能力不单独对外命名，而是作为 Label 的实现支撑。")
    add_caption(doc, "图 2-1 Z107FD BOX 系统三层设计框架")
    doc.add_picture(os.path.join(ASSET_DIR, "fig_architecture.png"), width=Mm(168))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.space_after = Pt(4)
    add_caption(doc, "表 2-2 三层设计框架与对外内容")
    add_table(doc, ["层级", "对外内容", "设计说明"], [
        ["工艺层", "7 盘自动循环（红 4 → 绿 2 → 黄 1）", "共 7 盘 / 210 件 / 51 拍；示教完整实跑 780 s、3.71 s/件、969 件/h；前 6 盘满盘自动换盘，绿色翻面 180°，黄色薄片夹侧夹，第 7 盘黄满停。"],
        ["功能层", "10 个对外统一 Label（视觉感知 1、精细微操 5、盘搬运与多机协同 2、安全 1、业务接口 1）", "系统内部由 28 项原子能力组合实现；对外统一使用 2.1 节名称；支撑能力包括容器/工位识别、任务规划与逆解、势场引导、流程编排、视图/录制/回放、示教与在线学习等。"],
        ["服务层", "16 项服务：算法 6、策略 2、学习 1、数据 4、接口 3", "算法：视觉位姿、对象识别、任务规划/逆解、运动执行、精准微调、安全通道/势场；策略：两套数据驱动策略（仿真验证）；学习：示教/在线学习；数据：场景几何、示教录制、统一数据、UPH/节拍；接口：场景执行、导航、HMI。"],
    ], [22, 55, 93], font_size=8.5, header_size=8.7, first_col_bold=True)

    add_heading(doc, "2.3 服务层组成与职责", 2)
    add_caption(doc, "表 2-3 服务层组成（按服务类别）")
    add_table(doc, ["服务类别", "数量", "主要内容", "支撑的对外统一功能", "当前形态与边界"], [
        ["算法服务", "6", "光模块检测与位姿；场景对象识别（工作桌、翻转电机、换夹治具、方盘、Tray 盘）；摆盘任务规划/逆解；运动执行控制；精准放置/微调；安全通道/势场。", "sOBJ-02-04；MANI-05-02；MANI-03；MANI-04；MANI-08；MANI-10；SAF-01-A01", "视觉/规划/执行/安全接口已在场景中运行；真机执行与标定待接入。"],
        ["策略服务", "2", "两套数据驱动策略并行，用于场景驱动的动作生成与仿真调试。", "MANI-05-02；MANI-08；MANI-10（动作调试支撑）", "场景仿真验证；不作为真机默认下发通道，真机须完成安全授权与验收。"],
        ["学习服务", "1", "示教轨迹复现、学生在线学习与动作技能迭代。", "MANI-05-02；MANI-08；MANI-10（技能迭代支撑）", "页面/仿真验证；真机在线学习待接入。"],
        ["数据服务", "4", "摆盘场景几何；示教轨迹/录制；统一数据空间/单表总线；UPH/节拍计算与导出。", "全流程追溯；MANI-11；节拍/UPH 统计", "场景/仿真数据链路在役；真机数据接入待联调。"],
        ["接口服务", "3", "三维场景执行接口（仅接场景显示）；物理世界导航（桌面物流车换车/上下盘）；工位 HMI 接口。", "MANI-09；MANI-11；COM-07；操作交互", "场景/HMI/导航演示在役；COM-07 业务系统接口待实现与联调。"],
    ], [18, 12, 56, 42, 42], font_size=8.1, header_size=8.4, first_col_bold=True, align_center_cols=(1,))

    add_heading(doc, "2.4 对外统一功能的系统实现与验证边界", 2)
    add_body(doc, "下表按 10 条对外统一 Label 给出本系统的输入、处理实现、输出/判据及当前工程验证状态。表中“当前工程验证状态”用于区分协议要求与已取得的工程证据，未完成真机验证的项目在验收阶段按第 3 章补证。")
    add_caption(doc, "表 2-4 对外统一功能实现矩阵")
    impl_rows = [
        ["sOBJ-02-04\n光模块位姿估计(图像)",
         "输入：R/L 顶视图像、方盘/Tray 盘几何与槽位、相机标定与手眼关系。\n处理：图像分割与 2D/3D 融合检测，估计光模块 6D 位姿、拉环/正反面朝向与安全抓取点；方盘源件按 1×12 槽位归槽。",
         "输出：xyz、yaw、置信度、槽位号、抓取点。\n判据：位姿引导误差 ≤1 mm（协议要求）；抓取点不碰拉环/散热片。",
         "仿真已实现方盘源件 3D 位姿与方盘归槽（顶视单帧约 33–50 ms）；条码区域识别、拉环/正反面朝向判断尚未实现，11 机种与真机误差待补测。"],
        ["MANI-05-02\n光模块柔性抓取",
         "输入：位姿/槽位、模块形态（平顶/散热片）、夹爪类型。\n处理：平顶模块采用常规真空吸取；针对 IHS 散热片采用定制夹爪方案；四吸盘分别对应 4 个不同槽位，槽间距按 24.58–37.58 mm 自适应（默认 35 mm）；三工位换夹治具自动切换单吸盘/四吸盘/薄片夹。",
         "输出：抓取结果、夹持状态、无损确认。\n判据：逐机种吸取成功率 ≥99%；金手指/散热片无划伤；四吸盘不得同槽。",
         "仿真已实现单吸盘、四吸盘、薄片夹与三工位自动换夹；IHS 定制夹爪、真空压力/侧夹力控与真机 11 机种验证待接。"],
        ["MANI-03\n位置微调",
         "输入：粗定位位姿、目标槽位、安全间隙与精度策略。\n处理：粗定位完成后对 XYZ 位置微调，结合模型/精度收敛算法将模块导入目标槽，输出微调量与精放入槽轨迹。",
         "输出：Δxyz、微调后目标位姿、精度判定。\n判据：亚毫米级入槽（≤1 mm）；入槽横向偏差 ≤±0.5 mm（协议要求）；不碰撞槽壁/相邻模块。",
         "精准放置接口与仿真在役（仿真配置 σ_xy=0.4 mm、门限 0.8 mm、硬否决 0.5 mm）；真机未接，≤1 mm/±0.5 mm 待真机实测。"],
        ["MANI-04\n姿态微调",
         "输入：粗定位 Roll/Pitch/Yaw、目标槽位姿态、角向安全裕度。\n处理：对 Roll/Pitch/Yaw 进行精细修正，防止因角度偏差碰撞；与位置微调协同完成亚毫米级入槽。",
         "输出：Δroll/Δpitch/Δyaw、姿态修正后目标位姿。\n判据：姿态误差满足入槽安全裕度；亚毫米级入槽（≤1 mm）；无角度碰撞。",
         "精准放置接口与仿真在役（仿真配置 σ_yaw=0.5°、门限 0.5°）；真机未接，≤1 mm 与重复定位 ≤±0.05 mm 待实测。"],
        ["MANI-08\n双臂协同",
         "输入：左右臂任务、末端/工具状态、同一物理工作空间的占用与槽位状态。\n处理：左右臂实时协同；红/绿阶段右单吸盘 1 件/拍 + 左四吸盘 4 件/拍 = 5 件/拍，黄阶段 2 件/拍；双臂共享安全空间与避碰约束。",
         "输出：协同动作序列、摆盘件数、碰撞/冲突判定。\n判据：同槽冲突 0；双臂/设备间无碰撞；7 盘 210 件节拍达标。",
         "双臂仿真已完整执行 7 盘/210 件循环；真机双臂协同、±0.05 mm 重复定位与真机节拍待验收。"],
        ["MANI-09\n多机动作协同",
         "输入：主双臂机器人、辅助机械臂/桌面物流车任务、时间窗口、互斥资源与来料/盘具状态。\n处理：多设备联合调度、上下料/换车协同、占位与互锁管理。",
         "输出：联合任务序列、调度指令、状态回报。\n判据：任务冲突 0；按时间窗口完成；异常可回退。",
         "已实现桌面红/蓝车导航与单机流程编排；辅助机械臂多机联合调度未接入，当前为部分实现。"],
        ["MANI-10\n自动翻转放料",
         "输入：光模块位姿、拉环朝向/正反面、运动包络约束、盘槽位置。\n处理：根据拉环朝向决定是否翻转；需翻转件由翻转电机夹持翻转 180°（0–180° 可编程），翻后二次对位再入槽；本系统红色/黄色不翻面，绿色翻面 180°。",
         "输出：翻转角度/状态、翻面后位姿、入槽结果。\n判据：翻面后拉环/标签朝上；运动包络满足行程与槽间距；模块无损伤。",
         "仿真双翻转电机 0–180°、右侧单前叉/左侧前后双叉，绿色 2 盘 60 件 300 s 已跑通；真机翻转/夹持无损待验收。"],
        ["MANI-11\n盘搬运与调度（桌面）",
         "输入：Tray 盘 30 槽占用、4# 方盘 12 槽占用、叠盘/补盘库存、工位与物流车状态。\n处理：Tray 盘自动叠盘、周转盘自动补盘和放盘、满盘自动换盘、尾盘自动提示；与 MANI-09 协同桌面盘流转。",
         "输出：换盘/叠盘/补盘动作、盘位状态、满盘/尾盘/缺料提示。\n判据：Tray 盘 1→6 层、周转盘 1→8 层；换盘不混盘；第 7 盘黄满停并提示尾盘。",
         "仿真已实现 7 盘过程满盘自动换盘、空方盘自动换盘与第 7 盘黄满停；物流车 4/5/6 为独立演示，未接入自动循环；叠盘/补盘层数与真机盘机构待验收。"],
        ["COM-07\n上位业务系统接口",
         "输入：MES/WMS/MCS 任务、扫码硬件条码（sRMP-02 预留）与设备状态。\n处理：向 MES、WMS、MCS 或客户调度系统提供标准任务接口，支持条码读取（sRMP-02 条码识别）并上报 MES，回传任务状态、报警、盘具与追溯数据。",
         "输出：任务接收/回执、状态/报警/条码/MES 上报、追溯记录。\n判据：接口协议评审通过；72 h 联调无数据丢失；MES 追溯 100%。",
         "当前仅完成接口定义与预留；MES/WMS/MCS 业务接口、扫码硬件与 72 h 联调未实现，待甲方提供规范后开发验收。"],
        ["SAF-01-A01\n碰撞检测与避障",
         "输入：头部环视视觉、机械臂状态、必要的近距传感器、运动包络/安全通道。\n处理：融合感知对人员、设备及机器人自身运动进行安全约束；安全通道/势场纠偏，超限减速/停止/否决。",
         "输出：安全速度/路径/停止指令、安全通过判定。\n判据：安全必过项 100% 通过（防跌落、越线干涉、防压损、紧急停止与互锁）。",
         "仿真已实现 20 mm 安全通道、路径否决与纠偏；头部 4 相机 BEV、近距传感器与真机碰撞/急停硬件未接入，待现场安全联调验收。"],
    ]
    add_table(doc, ["统一功能", "输入与处理", "输出与判据", "当前工程验证状态"], impl_rows,
              [30, 58, 42, 40], font_size=7.9, header_size=8.4, first_col_bold=True)
    add_note(doc, "注：表中仿真精度配置仅用于当前工程验证，不等同于真机验收实测值；真机指标按第 3 章验收表复测。")

    add_heading(doc, "2.5 工位布局、硬件组成与系统边界", 2)
    add_body(doc, "工位采用前后双桌与中间过渡台面布局：前黄桌、后灰桌各 1600 mm × 600 mm，中间 300 mm 过渡台面用于翻转电机与治具安装；双臂机器人位于两桌之间，双臂共享同一物理工作空间。系统设计包络控制在长 ≤2.3 m、深 ≤1.5 m、高 ≤1.8 m；安装场地边界 ≤3.0 m × 1.5 m × 1.8 m，维护通道 ≥1.5 m。")
    add_caption(doc, "表 2-5 主要硬件配置与系统参数")
    add_table(doc, ["组成", "配置 / 关键参数", "功能与说明 / 状态"], [
        ["双臂机器人", "固定式双 6 轴机械臂，同一物理工作空间；默认右臂单吸盘、左臂四吸盘；双臂重复定位 ≤±0.05 mm（验收要求）。", "承担光模块取放、翻面转运与摆盘；当前为场景仿真，真机按冻结 BOM 集成并验收。"],
        ["末端执行器与换夹", "单吸盘（1 件/拍）；四吸盘（4 件/拍，4×VAS-15，槽间距 24.58–37.58 mm 可调、默认 35 mm）；薄片夹（IHS 散热片侧夹，×2）；左右各 1 套三工位换夹治具（3 个工位间距 136 mm）。", "支持单/四吸盘切换与 S/Q/T 自动换夹；四吸盘不得同槽；仿真已覆盖，真机真空/夹持力与换夹到位检测待接。"],
        ["翻转机构", "翻转电机 ×2（EPAS 一体化伺服 150×82×82），翻转 0–180°，轴高 200 mm，夹口 gap 24 mm；右侧单前叉、左侧前后双叉。", "用于绿色拉环翻面 180°；红色/黄色不翻面；仿真已覆盖，真机无损翻转待验收。"],
        ["盘具与工件", "4# 方盘 315×230×40 mm（1×12 槽）；Tray 盘 545×380×10 mm（3×10=30 槽）；光模块 149.7×22.58×10 mm，拉环高 3 mm，散热片总高 18 mm；槽宽 24–25 mm。", "按机种与吸盘间距匹配；方盘/Tray 盘几何为场景设计真源；最终盘具与样件由甲方冻结确认。"],
        ["视觉与安全传感", "R/L 顶视相机（960×720）用于位姿/容器识别；头部环视、胸前近场、腕部相机按感知与安全方案配置（腕部预留/选配）；光源与标定按现场条件配置。", "顶视感知已在场景运行；头部环视/近距/腕部与真机安全传感器的型号、安装与标定按冻结 BOM 和现场安全验收确定。"],
        ["工作台与箱体", "双桌 1600×600 mm + 中间 300 mm 过渡台面；一体化防静电工作台面、挡边、定位基准与安装治具；箱式防护/分段结构。", "满足 ESD 与现场边界；超过 2 m 的尺寸段分段运输；最终以总装图为准。"],
        ["控制、算力与 HMI", "实时控制单元 + 边缘计算单元 + 工位 HMI/数据服务主机；工业总线/安全 IO；HMI 画面、节拍/UPH 曲线与数据导出。", "仿真/演示环境已在场景运行；真机控制柜、安全回路与 HMI 按冻结 BOM 集成验收。"],
    ], [24, 86, 60], font_size=8.2, header_size=8.6, first_col_bold=True)

    add_heading(doc, "2.6 七盘自动循环工艺与节拍/UPH 计算", 2)
    add_body(doc, "工艺批次按红色拉环 4 盘 → 绿色拉环 2 盘 → 黄色拉环/带散热片 1 盘执行。每盘 30 槽，共 7 盘 / 210 件；示教完整运行 780 s、51 拍。取件后先抬升 ≥50 mm 再横移，避免越过方盘/Tray 盘边缘；空载回程避开翻转电机、换夹治具与另一机械臂工作空间。")
    add_caption(doc, "表 2-6 七盘自动循环工艺与节拍/UPH 口径")
    add_table(doc, ["阶段", "盘数 / 件数", "工具与动作策略", "拍数与时间", "实跑 CT / UPH", "优化配置 / 底线"], [
        ["红色拉环（不翻面）", "4 盘 / 120 件", "右单吸盘 1 件 + 左四吸盘 4 件 = 5 件/拍；单吸盘/四吸盘按槽位并行；满盘自动换盘。", "6 拍/盘 × 4 = 24 拍；实跑 255 s。", "2.13 s/件；1694 件/h", "优化 1208 件/h（2.98 s/件）；底线 900 件/h"],
        ["绿色拉环（翻面 180°）", "2 盘 / 60 件", "右单吸盘 1 件 + 左四吸盘 4 件 = 5 件/拍；翻面件经翻转电机 180° 翻面并二次对位后入槽；左四吸盘分两批翻面。", "6 拍/盘 × 2 = 12 拍；实跑 300 s。", "5.00 s/件；720 件/h", "优化 886 件/h（4.06 s/件）；底线 660 件/h"],
        ["黄色拉环 / 带散热片", "1 盘 / 30 件", "薄片夹 T 慢速侧夹；右 1 件 + 左 1 件 = 2 件/拍；黄阶段前换薄片夹 13 s；表面视觉与力控贴合为真机验收要求。", "15 拍/盘 × 1 = 15 拍；实跑 225 s（含换夹）。", "7.50 s/件；480 件/h", "优化 604 件/h（5.96 s/件）；底线 450 件/h"],
        ["整线（7 盘）", "7 盘 / 210 件", "红 4 → 绿 2 → 黄 1；前 6 盘满盘自动换盘；第 7 盘黄满停、不换盘；共 51 拍。", "实跑 780 s（13 min）。", "3.71 s/件；969 件/h", "整线目标 969 件/h；分色底线 900 / 660 / 450"],
    ], [28, 22, 58, 28, 26, 30], font_size=8.0, header_size=8.4, first_col_bold=True)
    add_note(doc, "注：实跑值来自 7 盘自动循环场景示教完整运行（2026-12-24 07:22:02–07:35:02，红 4→绿 2→黄 1，210 件/780 s）。整线 3.71 s/件 为 780÷210 的加权单件节拍；红/绿/黄分色节拍为各阶段独立折算，不直接相加。")

    add_caption(doc, "表 2-7 七盘实跑时间线（合计 780 s）")
    add_table(doc, ["阶段", "实跑时间线（s）", "小计"], [
        ["红色 4 盘", "红1 57 + 换盘 6 + 红2 54 + 换盘 6 + 红3 48 + 换盘 6 + 红4 75 + 换盘 3", "255 s"],
        ["绿色 2 盘", "绿1 105 + 换盘 6 + 绿2 183 + 换盘 6", "300 s"],
        ["黄色 1 盘", "换薄片夹 13 + 黄1 212（第 7 盘满盘停，不换盘）", "225 s"],
        ["合计", "红 4 盘 + 绿 2 盘 + 黄 1 盘", "780 s"],
    ], [26, 120, 24], font_size=8.5, header_size=8.7, first_col_bold=True, align_center_cols=(2,))
    add_caption(doc, "图 2-2 七盘自动循环节拍分解（实跑 210 件 / 780 s / 整线 969 件/h）")
    doc.add_picture(os.path.join(ASSET_DIR, "fig_takt.png"), width=Mm(168))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.paragraphs[-1].paragraph_format.space_after = Pt(4)

    add_heading(doc, "2.6.1 动作链与工艺规则", 3)
    add_bullet(doc, "红色拉环：不翻面；接近 → 单/四吸盘吸取 → 抬起 ≥50 mm → 移载 → 放入 Tray 槽 → 退出；右 1 件 + 左 4 件并行，5 件/拍。")
    add_bullet(doc, "绿色拉环：需翻面 180°；右单吸盘吸取 → 送翻转电机 → 退避 → 翻转 180° → 再吸/取 → 放置；左四吸盘分两批翻转，翻面后二次对位再入槽。")
    add_bullet(doc, "黄色拉环/带散热片：不翻面；换薄片夹 T 后慢速侧夹；接近速度按正常速度的 1/3（仿真设置）；表面视觉与力控贴合按真机验收要求补充；右 1 件 + 左 1 件 = 2 件/拍。")
    add_bullet(doc, "盘具规则：Tray 盘 30 槽，前 6 盘满盘自动换盘；4# 方盘 1×12 槽，空盘自动换盘；第 7 盘黄色满盘停止并提示尾盘，不执行换盘。")

    add_heading(doc, "2.6.2 节拍与 UPH 计算公式", 3)
    add_body(doc, "单件节拍：CT_i = T_i / N_i；单色 UPH：UPH_i = N_i / T_i × 3600 = 3600 / CT_i；整线加权节拍：CT_line = ΣT_i / ΣN_i；整线 UPH：UPH_line = ΣN_i / ΣT_i × 3600。其中 T_i 为该阶段总时长（s），N_i 为该阶段件数。", indent=False)
    add_body(doc, "以实跑 7 盘 / 210 件 / 780 s 计：CT_line = 780 / 210 = 3.714 s/件 → 3.71 s/件；UPH_line = 210 / 780 × 3600 = 969.23 → 969 件/h。分色实跑：红 120/255×3600 = 1694 件/h；绿 60/300×3600 = 720 件/h；黄 30/225×3600 = 480 件/h。", indent=False)
    add_body(doc, "优化配置：以底线红 900 / 绿 660 / 黄 450 件/h 为分色最低门槛，按等安全余量（约 1.34× 底线）分配优化配置红 1208 / 绿 886 / 黄 604 件/h；对应单件节拍分别为 2.980 / 4.063 / 5.960 s/件，阶段预算时长 120×2.980=357.6 s、60×4.063=243.8 s、30×5.960=178.8 s，合计 780.2 s；整线 UPH = 210/780.2×3600 = 969.1 → 969 件/h。", indent=False)
    add_body(doc, "若三色均按底线配置，则加权单件节拍 CT = (120×4.000 + 60×5.455 + 30×8.000) / 210 = 4.987 s/件，整线仅 3600/4.987 = 722 件/h，无法达到整线 969 件/h。因此，优化配置 1208/886/604 作为节拍目标分配，底线 900/660/450 作为分色最低门槛，整线验收目标为 969 件/h。", indent=False)

    add_caption(doc, "表 2-8 节拍与 UPH 口径对照")
    add_table(doc, ["口径", "红色", "绿色", "黄色", "整线"], [
        ["底线 UPH（件/h）", "≥900", "≥660", "≥450", "722（三色均取底线）"],
        ["优化配置 UPH（件/h）", "1208", "886", "604", "969"],
        ["优化配置 CT（s/件）", "2.98", "4.06", "5.96", "3.71"],
        ["优化配置预算时长（s）", "357.6", "243.8", "178.8", "780.2"],
        ["示教实跑（件 / 时长）", "120 件 / 255 s", "60 件 / 300 s", "30 件 / 225 s", "210 件 / 780 s"],
        ["示教实测 CT / UPH", "2.13 s/件；1694 件/h", "5.00 s/件；720 件/h", "7.50 s/件；480 件/h", "3.71 s/件；969 件/h"],
    ], [38, 32, 32, 32, 36], font_size=8.4, header_size=8.6, first_col_bold=True, align_center_cols=(1, 2, 3, 4))
    add_note(doc, "注：实时 HMI 节拍/UPH 曲线采用 10 min 滚动窗口，基准 969 件/h，用于运行监控；对外验收采用完整 7 盘 / 210 件批次口径（780 s / 969 件/h）。所有数据来自当前场景实跑；真机按第 3 章复测。")

    add_heading(doc, "2.7 作业对象与工艺策略矩阵", 2)
    add_body(doc, "作业对象覆盖 OSFP 11 机种（800G DR8/2xFR4/GFR4/PSM8、1.6T DR8），按 IHS/RHS、平顶/散热片、标签/拉环朝向分别匹配抓取与翻转策略；目标状态统一为拉环朝上、金手指朝向正确、可全部入 Tray 槽。机种清单与尺寸以 Z107FD 技术协议基线为参考，最终以甲方提供样本/数模冻结确认。")
    add_caption(doc, "表 2-9 作业对象与工艺策略矩阵")
    add_table(doc, ["序号", "机种", "形态", "正向来料（标签 / 拉环）", "抓取 / 翻转策略", "含拉环总长（mm）"], [
        ["1", "800G DR8 IHS(699)", "散热片", "标签朝上，拉环朝上", "定制抓取，不翻转", "167"],
        ["2", "800G DR8 IHS(688)", "平顶", "标签朝上，拉环朝下", "平顶吸取，翻转 180°", "167 / 180.6"],
        ["3", "800G DR8 RHS(699)", "平顶", "标签朝上，拉环朝下", "平顶吸取，翻转 180°", "167 / 180.6"],
        ["4", "800G 2xFR4(699)", "平顶", "标签朝下，拉环朝下", "平顶吸取，翻转 180°", "165.7 / 180.6"],
        ["5", "800G 2xFR4(678)", "平顶", "标签朝上，拉环朝上", "平顶吸取，不翻转", "165.7 / 180.6"],
        ["6", "800G 2xFR4(666)", "平顶", "标签朝上，拉环朝下", "平顶吸取，翻转 180°", "165.7 / 180.6"],
        ["7", "800G 2xFR4(688)", "平顶", "标签朝下，拉环朝下", "平顶吸取，翻转 180°", "165.7 / 180.6"],
        ["8", "800G GFR4(666)", "平顶", "标签朝上，拉环朝上", "平顶吸取，不翻转", "145"],
        ["9", "1.6T DR8(678)", "平顶", "标签朝上，拉环朝上", "平顶吸取，不翻转", "149.95"],
        ["10", "1.6T DR8(699)", "平顶", "标签朝上，拉环朝上", "平顶吸取，不翻转", "149.95"],
        ["11", "800G PSM8", "平顶", "标签朝上，拉环朝下", "平顶吸取，翻转 180°", "143.5"],
    ], [12, 38, 16, 40, 40, 34], font_size=8.1, header_size=8.4, align_center_cols=(0, 2, 5))
    add_note(doc, "注：表中机种/尺寸为 Z107FD 技术协议基线；IHS 件按 MANI-05-02 光模块柔性抓取采用定制夹爪，平顶件按常规真空吸取；翻转策略按拉环朝向与 MANI-10 自动翻转放料规则执行。")

    add_heading(doc, "2.8 来料异常处理与安全互锁", 2)
    add_caption(doc, "表 2-10 异常处理与安全互锁要求")
    add_table(doc, ["项目", "技术要求", "当前验证状态 / 验收证据"], [
        ["来料异常防呆", "对环压、交叉、翘起、缺件、数量/盘型不一致等异常不错误抓取；识别后报警并停止本盘，异常件不计入 UPH。", "仿真已覆盖槽位占用/缺料/尾盘与满盘停；环压、交叉、翘起需甲方样件与真机视觉/传感补测，验收提供异常样件测试记录。"],
        ["急停与安全回路", "独立物理急停按钮 + 软件急停 + 模式选择 + 安全门联锁；急停最高优先级，人工复位；安全必过项 100%。", "软件状态机与安全通道仿真已覆盖；真机硬件安装、安全回路与 FAT/SAT 测试待验收。"],
        ["供电 / 气动 / 通信保护", "断电、断气、断网或控制超时进入安全停止，恢复后需人工确认，不得自动恢复动作。", "控制状态机设计要求；真机 FAT/SAT 验证并留存日志。"],
        ["抓取 / 掉落保护", "吸附/夹持失败、掉件或到位超时立即停止并报警；异常件不得继续转运或入槽。", "仿真具备动作否决与状态显示；真机真空压力、侧夹力与防跌落传感待接。"],
        ["翻转 / 换夹异常", "翻转超时、角度异常或换夹未到位时禁止取放件；换夹前退至安全位。", "仿真覆盖翻转/换夹流程；真机限位、力矩与到位检测待验收。"],
        ["尾盘 / 缺料", "第 7 盘黄色满盘自动停并提示尾盘；空盘不足提示补盘；不得混盘/错盘。", "仿真已实现第 7 盘黄满停与满盘换盘；叠盘/补盘与 MES 提示联调待验收。"],
    ], [28, 78, 64], font_size=8.3, header_size=8.6, first_col_bold=True)

    add_heading(doc, "2.9 碰撞检测与避障（SAF-01-A01）", 2)
    add_body(doc, "SAF-01-A01 碰撞检测与避障定义为：融合头部环视视觉、机械臂状态和必要的近距传感器，对人员、设备及机器人自身运动进行安全约束。系统安全设计分为三层：① 运动包络与本质安全（速度限制、取放抬升 ≥50 mm、禁入区、安全距离）；② 感知与状态融合（头部环视视觉、机械臂状态、近距传感器）；③ 控制与人工（安全通道/势场否决、减速/停止、急停/安全门、人工复位与授权）。安全必过项包括防跌落、越线干涉、防压损、紧急停止与互锁，任一项不通过即整体不通过。")
    add_body(doc, "当前工程验证状态：场景侧已实现 20 mm 安全通道包络、路径硬否决与纠偏仿真；头部环视 4 相机 BEV、近距传感器、真机碰撞检测与硬件急停/安全门回路尚未接入。EVT/DVT 阶段须完成真机安全联调，并以安全必过项 100% 通过的测试报告作为验收证据。")

    add_heading(doc, "2.10 上位业务系统接口（COM-07）", 2)
    add_body(doc, "COM-07 上位业务系统接口向 MES、WMS、MCS 或客户调度系统提供标准任务接口，扫码硬件接口预留，支持条码读取（sRMP-02 条码识别）并上报 MES。接口设计以标准任务、状态上报、报警事件和追溯查询为主线，字段与协议在双方接口评审后冻结。")
    add_caption(doc, "表 2-11 COM-07 接口内容（协议设计约束）")
    add_table(doc, ["接口内容", "方向", "关键字段", "触发时机"], [
        ["标准任务下发", "甲方 → 本系统", "任务号、机种、盘序/颜色策略、批次数量、优先级、截止时间", "MES/WMS/MCS/调度系统下达任务时"],
        ["任务回执", "本系统 → 甲方", "任务号、接收状态、计划开始时间、预计完成时间", "任务接收后立即回执"],
        ["生产状态上报", "本系统 → 甲方", "任务号、盘号、已摆件数、阶段、当前 CT/UPH、设备状态", "事件触发及周期上报"],
        ["条码读取 / 上报", "本系统 ↔ 甲方", "模块 SN 条码、盘号、槽位号、扫描时间、绑定结果", "扫码触发；条码硬件接口预留（sRMP-02）"],
        ["盘具状态 / 报警", "本系统 → 甲方", "Tray/周转盘状态、满盘/尾盘/缺料提示、报警等级、处置状态", "满盘、尾盘、缺料或异常发生时"],
        ["追溯查询", "甲方 → 本系统", "任务号、批次号、SN、盘号、时间范围、操作记录", "甲方追溯查询或定期对账"],
    ], [30, 24, 70, 46], font_size=8.3, header_size=8.6, first_col_bold=True)
    add_note(doc, "当前状态：仅完成接口定义与扫码硬件接口预留；MES/WMS/MCS/客户调度系统的实际端点、条码硬件及 72 h 联调尚未实现。甲方提供接口规范与网络条件后，乙方完成开发并联合调试，验收要求 72 h 无数据丢失、MES 追溯 100%。")

    add_heading(doc, "2.11 人机界面、数据追溯与运行监控", 2)
    add_body(doc, "工位 HMI 面向操作、调试与维护三类角色，提供：① 七画面总览与流程状态；② 双臂 12 轴点动/回零（仅授权与低速条件，仿真状态显示）；③ 10 min 实时节拍/UPH 曲线（基准 969 件/h）与三色配置选择（红 1208 / 绿 886 / 黄 604，底线 900 / 660 / 450）；④ 甘特/阶段步骤、事件与报警日志；⑤ 示教录制/回放与节拍/UPH、甘特数据导出；⑥ 权限分级与安全状态最高优先级显示；⑦ 盘号、槽位、计数和时间追溯，并为 COM-07 上报预留。当前场景/HMI 演示在役；真机 HMI、权限与 MES 上报待联调。")


def build_ch3(doc):
    add_heading(doc, "3 交付节点、验收与变更控制", 1)
    add_heading(doc, "3.1 交付节点", 2)
    add_caption(doc, "表 3-1 交付节点与达成条件")
    add_table(doc, ["阶段", "时间", "主要目标", "达成条件"], [
        ["EVT", "2027-03-30", "Z107FD BOX 首版样机/系统集成；7 盘自动循环工程验证；红/绿/黄各 1 盘工艺打通；视觉/位姿与扫码接口协议确认；网络/接口预留。", "单色无翻面产能逻辑达到 900 件/h；单机种无损伤；扫码接口协议达成。"],
        ["DVT", "2027-06-30", "11 机种全覆盖与 900 场景验证；节拍/UPH 达到优化配置与底线；双场景（不翻面/翻面与散热片）生产验证；模型覆盖率/精度达标；MES 联调准备。", "11 机种全覆盖；红/绿/黄节拍达到底线与整线 969 目标；模型识别/位姿精度达标；双场景稳定运行。"],
        ["PVT", "2027-09-30", "客户端生产验证；批量一致性与稳定性；连续运行 72 h；故障/报警/追溯与 MES 100%；完成 SAT 验收与交付。", "连续 72 h 无数据丢失；MES 追溯 100%；10K 良率 100%；客户现场验收通过。"],
    ], [16, 24, 74, 56], font_size=8.5, header_size=8.7, first_col_bold=True, align_center_cols=(0, 1))

    add_heading(doc, "3.2 验收项目与判据", 2)
    add_caption(doc, "表 3-2 验收项目、通过判据与交付证据")
    add_table(doc, ["序号", "验收项目", "通过判据", "交付证据"], [
        ["1", "外廓与环境", "单站设计包络长 ≤2.3 m、深 ≤1.5 m、高 ≤1.8 m；现场边界长 ≤3.0 m、深 ≤1.5 m、高 ≤1.8 m；ESD 达标；超过 2 m 的尺寸段可进电梯。", "总装图、现场测量照片/记录、分段运输说明。"],
        ["2", "七盘自动循环", "红 4 → 绿 2 → 黄 1，7 盘 / 210 件 / 51 拍；前 6 盘满盘自动换盘；第 7 盘黄满停；全程无人工干预；连续 2 个批次完整运行。", "示教运行日志、节拍/UPH 核算书（Excel）、HMI 曲线及过程视频。"],
        ["3", "节拍与 UPH", "整线目标 969 件/h（完整 7 盘 / 210 件 / 780 s 口径）；分色底线红 ≥900、绿 ≥660、黄 ≥450 件/h；单件节拍 3.71 s/件；优化配置目标红 1208 / 绿 886 / 黄 604；连续 3 批次平均整线 ≥969 件/h 且单色不低于底线。", "连续批次统计报表、节拍/UPH 计算明细、HMI 数据导出。"],
        ["4", "运行成功率", "≥99%（DVT >99%）；吸盘/夹爪失败、掉件、错槽、翻转错误可统计且可恢复。", "连续运行统计报表、报警记录与恢复记录。"],
        ["5", "感知与定位精度", "sOBJ-02-04 位姿引导误差 ≤1 mm；MANI-03 位置微调、MANI-04 姿态微调入槽 ≤1 mm，入槽横向偏差 ≤±0.5 mm；MANI-08 双臂重复定位 ≤±0.05 mm；11 机种全覆盖。", "标定报告、精度测量记录、机种测试矩阵；当前仿真精度参数仅作工程参考。"],
        ["6", "柔性与无损", "MANI-05-02 覆盖平顶真空吸取与 IHS 定制夹爪 11 机种，金手指零划痕；MANI-10 绿色件翻转 180° 后拉环朝上，无碰撞/无损伤；黄色件薄片夹侧夹无损。", "样件测试报告、显微检查记录、过程视频。"],
        ["7", "盘搬运与调度", "MANI-11 Tray 盘自动叠盘、周转盘自动补盘/放盘、满盘换盘与尾盘提示；Tray 盘 1→6 层、周转盘 1→8 层；第 7 盘黄满停；MANI-09 桌面物流车/多机协同可联调。", "盘具循环记录、尾盘提示日志、多机联调记录。"],
        ["8", "安全与急停", "SAF-01-A01 安全必过项（防跌落、越线干涉、防压损、紧急停止与互锁）100% 通过；急停/安全门/模式切换/人工复位有效。", "安全测试报告、FAT/SAT 签字记录。"],
        ["9", "上位接口与追溯", "COM-07 标准任务接口评审通过；扫码硬件接口预留并支持条码读取（sRMP-02 条码识别）；MES 上报；72 h 联调无数据丢失；追溯 100%。", "接口协议、联调报告、72 h 日志、追溯查询截图。"],
        ["10", "HMI、数据与文档", "实时节拍/UPH 曲线（10 min）、甘特/报警日志、示教录制/回放、Excel 导出；操作/调试/维护权限；文档齐套。", "HMI 验收记录、导出文件、文档清单与培训记录。"],
    ], [10, 26, 86, 48], font_size=8.0, header_size=8.4, align_center_cols=(0,))
    add_note(doc, "注：本协议节拍/UPH 基线来自 7 盘自动循环示教完整运行（2026-12-24 07:22:02–07:35:02，210 件 / 780 s / 969 件/h）；当前工程验证以场景/仿真为主，真机相关项目按上表复测；未闭环项及补证计划见附录 A。")

    add_heading(doc, "3.3 变更控制", 2)
    add_body(doc, "凡涉及节拍、UPH、精度、安全、上位接口协议、关键执行机构或盘具规格的变更，均须经甲乙双方书面确认后实施，并按影响范围重新开展验证/验收。乙方提交的软件版本、参数配置和标定文件实行版本管理；每次变更应记录变更内容、影响分析、验证结果和回退方案。")


def build_ch4(doc):
    add_heading(doc, "4 供货清单、运行环境、安装调试与培训", 1)
    add_heading(doc, "4.1 供货清单与甲供件分工", 2)
    add_caption(doc, "表 4-1 供货清单")
    add_table(doc, ["序号", "项目", "数量", "供货方", "备注"], [
        ["1", "Z107FD BOX 摆盘系统主机（双臂本体、箱式工作台、控制与标定）", "1 套", "乙方", "含双桌、中间过渡台面、安装基准与 ESD 结构。"],
        ["2", "末端与执行机构（单吸盘、四吸盘、薄片夹、三工位换夹治具、双翻转电机、防跌落/安全结构）", "1 套", "乙方", "按冻结 BOM 配置；保证单/四吸盘切换与四吸盘不同槽。"],
        ["3", "感知与视觉组件（顶视相机、头部环视/近距/腕部按方案配置、光源与标定件）", "1 套", "乙方", "腕部相机为选配/预留；真机型号与外参现场复核。"],
        ["4", "摆盘系统软件（感知、规划、执行、流程编排、数据、HMI、导航与安全通道）", "1 套", "乙方", "软件版本受控；对外功能名称采用 10 条 Label。"],
        ["5", "上位业务系统接口与联调（COM-07；MES/WMS/MCS）", "1 套", "乙方提供接口、甲方提供主体与规范", "含扫码硬件接口预留（sRMP-02 条码识别）；实际端点联调按甲方规范。"],
        ["6", "光模块、Tray 盘、周转盘、机种数模/样本、扫码硬件、MES/WMS/MCS、网络与现场条件", "按项目", "甲方", "甲方按项目计划提供并确认规格。"],
    ], [10, 75, 16, 32, 37], font_size=8.3, header_size=8.5, align_center_cols=(0, 2))

    add_heading(doc, "4.2 运行环境与保密要求", 2)
    add_body(doc, "设备安装场地须清洁、防静电，环境温湿度与洁净度按甲方光模块测试区要求执行。设备长度不得超过 3.0 m、高度不得超过 1.8 m、深度不得超过 1.5 m，维护通道 ≥1.5 m；进入电梯的尺寸段超过 2 m 时须分段运输。供电、气源、网络与安全接口按甲方现场条件确认。甲乙双方对图纸、程序、参数、客户数据及商业信息承担保密义务；项目结束后按约定归还或销毁涉密资料。")

    add_heading(doc, "4.3 安装调试与技术支持", 2)
    add_body(doc, "实施流程：POC 验证 → 整机装配 → 相机/手眼/工具/盘具标定 → 7 盘工艺调试 → COM-07/MES 联调 → FAT/SAT 验收。乙方指定接口人提供远程与现场技术支持，负责使用、调试、维护与保密；乙方交付的软件版本、配置文件和标定参数须与交付记录一致，升级前须经甲方确认并具备回退条件。")

    add_heading(doc, "4.4 培训", 2)
    add_body(doc, "乙方为甲方提供操作、调试和维护培训，内容包括：安全与急停、7 盘自动循环、单/四吸盘与薄片夹换夹、翻转电机、盘具叠盘/补盘/换盘、视觉与盘具标定、异常处理、HMI 与数据导出、权限与版本升级、易损件更换。培训后进行书面或实操考核并留存记录；随设备提供易损件与备件清单。")


def build_ch5(doc):
    add_heading(doc, "5 技术资料与知识产权", 1)
    add_heading(doc, "5.1 随设备提供的技术资料", 2)
    add_table(doc, ["序号", "资料名称", "主要内容"], [
        ["1", "技术协议与验收文件", "本技术协议、FAT/SAT 计划与测试报告、验收记录。"],
        ["2", "操作与维护手册", "操作流程、安全与急停、7 盘循环、换夹/翻转/盘具操作、异常处理、易损件与备件清单。"],
        ["3", "安装与标定图纸", "总装图/布置图、电气与气动原理图、接线图、相机/手眼/工具/盘具标定手册。"],
        ["4", "接口与软件文档", "对外统一 Label 功能说明、COM-07 接口协议、HMI 说明、软件版本与发布说明。"],
        ["5", "培训资料与记录", "培训教材、实操考核记录、维护记录。"],
    ], [10, 46, 114], font_size=8.5, header_size=8.7, align_center_cols=(0,))

    add_heading(doc, "5.2 知识产权与成果保护", 2)
    add_body(doc, "本系统设备本体、控制、感知、执行与软件的知识产权归乙方所有；甲方系统接口协议、业务数据、MES/WMS/MCS 系统及甲方专有工艺归甲方所有。乙方就本系统交付的文档、数据和定制成果仅限甲方项目使用；未经甲方书面同意，乙方不得向第三方披露甲方产品图纸、工艺数据及客户信息；未经乙方书面同意，甲方不得对乙方设备进行仿制、拆解复制或用于本项目以外的商业化生产。双方另有约定的，从其约定。")


def build_appendix(doc):
    add_heading(doc, "附录 A 当前工程验证状态与补证计划（截至协议编制日）", 1)
    add_body(doc, "本附录用于明确本协议编制时的工程证据与真机验收边界，避免将仿真/设计目标误作真机实测结果。下表逐项列出当前状态与补证计划。")
    add_table(doc, ["项目 / 对外统一名称", "当前工程验证状态", "补证与验收计划"], [
        ["7 盘自动循环（工艺层）", "场景/仿真示教完整运行：红 4→绿 2→黄 1，210 件 / 51 拍 / 780 s / 969 件/h；真机尚未整批运行。", "EVT 单盘/单色 → DVT 整批 7 盘连续运行 → PVT 连续 72 h 验收。"],
        ["sOBJ-02-04 光模块位姿估计(图像)", "顶视 3D 位姿与方盘归槽仿真在役；条码区域识别、拉环/正反面朝向未实现；11 机种精度未真机实测。", "采集 11 机种样本、补齐条码/朝向算法、完成真机标定与 ≤1 mm 精度测试。"],
        ["MANI-05-02 光模块柔性抓取", "仿真单吸盘、四吸盘、薄片夹与三工位换夹；IHS 定制夹爪、真空/侧夹力控与真机 11 机种未验证。", "装调定制夹爪与压力/力控检测，完成 11 机种无损抓取样件测试。"],
        ["MANI-03 位置微调；MANI-04 姿态微调", "精准放置接口与仿真在役（仿真精度参数仅作参考）；真机未接。", "真机标定后完成 ≤1 mm、入槽横向 ≤±0.5 mm 与重复定位 ≤±0.05 mm 实测。"],
        ["MANI-08 双臂协同", "双臂仿真完成 7 盘/210 件；真机双臂协同与节拍未验收。", "真机双臂协同/避碰/重复定位与整线节拍验收。"],
        ["MANI-09 多机动作协同", "桌面红/蓝车导航与单机编排部分实现；辅助机械臂多机联合调度未接入。", "完成多机联合调度、互锁与物流车接入，进行联合调试。"],
        ["MANI-10 自动翻转放料", "双翻转电机 0–180°、右单前叉/左双叉仿真，绿色 2 盘 60 件 300 s 跑通；真机无损翻转未验证。", "真机翻转 180°、二次对位与 11 机种无损伤验收。"],
        ["MANI-11 盘搬运与调度（桌面）", "仿真实现满盘换盘、空方盘换盘与第 7 盘黄满停；物流车 4/5/6 为独立演示，未接入自动循环；叠盘/补盘机构未真机验证。", "完成 Tray 1→6 层、周转盘 1→8 层叠盘/补盘与物流车自动循环联调。"],
        ["COM-07 上位业务系统接口", "接口职责与字段设计、扫码硬件接口预留；MES/WMS/MCS 端点与 72 h 联调未实现。", "甲方提供接口规范与网络后完成开发，72 h 联调、MES 追溯 100% 验收。"],
        ["SAF-01-A01 碰撞检测与避障", "仿真 20 mm 安全通道/路径否决/纠偏；头部环视 4 相机 BEV、近距传感、真机碰撞与急停回路未接入。", "真机安装安全传感与急停/安全门，完成安全必过项 100% FAT/SAT 验收。"],
    ], [36, 72, 62], font_size=8.1, header_size=8.5, first_col_bold=True)
    add_note(doc, "注：本附录与第 3 章验收判据配套使用；真机补证完成前，相关项目不得对外声明为“已验收”。")

    # signature page
    doc.add_page_break()
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(8)
    r = p.add_run("（以下无正文，为签署页）")
    set_run_font(r, 9, False, GRAY)

    t = doc.add_table(rows=4, cols=2)
    t.autofit = False
    set_col_widths(t, [85, 85])
    rows = [
        ("甲方：苏州旭创科技有限公司（盖章）", "乙方：苏州智蜂创元科技有限公司（盖章）"),
        ("授权代表：", "授权代表："),
        ("签字日期：    年    月    日", "签字日期：    年    月    日"),
        ("", ""),
    ]
    for ri, (a, b) in enumerate(rows):
        for ci, val in enumerate((a, b)):
            cell = t.rows[ri].cells[ci]
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(8)
            r = p.add_run(val)
            set_run_font(r, 10, False, DARK)


def main():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.left_margin = Mm(20)
    sec.right_margin = Mm(20)
    sec.top_margin = Mm(18)
    sec.bottom_margin = Mm(18)
    sec.header_distance = Mm(9)
    sec.footer_distance = Mm(9)
    setup_styles(doc)
    add_header_footer(doc)
    doc.core_properties.title = "Z107FD BOX 摆盘系统技术协议"
    doc.core_properties.subject = "Z107FD BOX 摆盘系统技术协议（对外统一 Label 版）"
    doc.core_properties.author = "苏州智蜂创元科技有限公司"
    doc.core_properties.keywords = "Z107FD BOX, 摆盘系统, 技术协议, Label, UPH, 7盘自动循环"

    build_cover(doc)
    doc.add_page_break()
    build_preamble(doc)
    build_ch1(doc)
    build_ch2(doc)
    build_ch3(doc)
    build_ch4(doc)
    build_ch5(doc)
    build_appendix(doc)
    os.makedirs(OUT_DIR, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()

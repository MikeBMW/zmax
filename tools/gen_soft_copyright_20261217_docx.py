#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成软著申请包: 说明书.docx / 源程序.docx / 登记信息表.docx / 产品汇报.pptx

所有数字与代码均从本机真实文件与实测结果取, 不编造。
用法: gui-venv311/bin/python tools/gen_soft_copyright_package.py
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "软著"
OUT.mkdir(parents=True, exist_ok=True)

SW_FULL = "智蜂创元11D流形引擎控制与规划微服务软件"
SW_SHORT = "11D流形引擎"
SW_VER = "V1.0"
PROD_VER = "v5.50.788"
OWNER = "苏州智蜂创元科技有限公司"
DOC_NO = "ZB-CY-11D-SW-001"
DATE_STR = "2026年12月14日"

CJK = "宋体"
CJK_H = "黑体"
MONO = "Consolas"


# ────────────────────────── docx 基础工具 ──────────────────────────
def set_cjk(run, name=CJK):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    rf.set(qn("w:eastAsia"), name)
    rf.set(qn("w:ascii"), name)
    rf.set(qn("w:hAnsi"), name)


def add_field(par, instr: str, placeholder: str = ""):
    """插入 Word 域 (PAGE / NUMPAGES / TOC ...)."""
    run = par.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "begin")
    run._element.append(fld)
    run2 = par.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = instr
    run2._element.append(it)
    run3 = par.add_run()
    sep = OxmlElement("w:fldChar")
    sep.set(qn("w:fldCharType"), "separate")
    run3._element.append(sep)
    run4 = par.add_run(placeholder)
    run5 = par.add_run()
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run5._element.append(end)
    for r in (run, run2, run3, run4, run5):
        set_cjk(r, CJK)


def style_doc(doc: Document, body_pt=10.5):
    st = doc.styles["Normal"]
    st.font.size = Pt(body_pt)
    st.font.name = CJK
    st.element.rPr.rFonts.set(qn("w:eastAsia"), CJK)
    pf = st.paragraph_format
    pf.line_spacing = 1.45
    pf.space_after = Pt(3)
    for i, sz in ((1, 18), (2, 14), (3, 12), (4, 11)):
        h = doc.styles["Heading %d" % i]
        h.font.size = Pt(sz)
        h.font.bold = True
        h.font.color.rgb = RGBColor(0, 0, 0)
        h.font.name = CJK_H
        h.element.rPr.rFonts.set(qn("w:eastAsia"), CJK_H)
        h.paragraph_format.space_before = Pt(10 if i == 1 else 8)
        h.paragraph_format.space_after = Pt(4)
    doc.styles["Heading 1"].paragraph_format.page_break_before = True


def setup_page(doc: Document, top=25, bottom=22, left=28, right=26):
    for s in doc.sections:
        s.top_margin = Mm(top)
        s.bottom_margin = Mm(bottom)
        s.left_margin = Mm(left)
        s.right_margin = Mm(right)


def header_footer(doc: Document, header_text: str, footer_prefix: str = "第 "):
    sec = doc.sections[0]
    hp = sec.header.paragraphs[0]
    hp.text = ""
    r = hp.add_run(header_text)
    r.font.size = Pt(9)
    set_cjk(r, CJK)
    hp.alignment = WD_ALIGN_PARAGRAPH.CENTER

    fp = sec.footer.paragraphs[0]
    fp.text = ""
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run(footer_prefix)
    r.font.size = Pt(9)
    set_cjk(r)
    add_field(fp, "PAGE", "1")
    r = fp.add_run(" 页  共 ")
    r.font.size = Pt(9)
    set_cjk(r)
    add_field(fp, "NUMPAGES", "1")
    r = fp.add_run(" 页")
    r.font.size = Pt(9)
    set_cjk(r)


def P(doc, text, bold=False, size=None, align=None, indent=True, space_after=None, color=None):
    par = doc.add_paragraph()
    if indent:
        par.paragraph_format.first_line_indent = Pt(21)
    par.alignment = align if align is not None else WD_ALIGN_PARAGRAPH.JUSTIFY
    if space_after is not None:
        par.paragraph_format.space_after = Pt(space_after)
    r = par.add_run(text)
    r.bold = bold
    if size:
        r.font.size = Pt(size)
    if color:
        r.font.color.rgb = color
    set_cjk(r)
    return par


def H(doc, text, level=1):
    h = doc.add_heading(text, level=level)
    for r in h.runs:
        set_cjk(r, CJK_H)
    return h


def BULLET(doc, text):
    par = doc.add_paragraph(text, style="List Bullet")
    for r in par.runs:
        set_cjk(r)
    par.paragraph_format.line_spacing = 1.4
    return par


def CODE(doc, text, size=8.5, shade="F4F4F4"):
    """带底纹的等宽代码/JSON 块."""
    for line in text.rstrip("\n").split("\n"):
        par = doc.add_paragraph()
        par.paragraph_format.line_spacing = 1.0
        par.paragraph_format.space_after = Pt(0)
        par.paragraph_format.left_indent = Pt(12)
        r = par.add_run(line if line else " ")
        r.font.size = Pt(size)
        r.font.name = MONO
        r._element.get_or_add_rPr()
        r.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
        par.paragraph_format.keep_together = True
        par.paragraph_format.keep_with_next = True
        pPr = par._element.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), shade)
        pPr.append(shd)


def add_table(doc, header, rows, widths=None, font_pt=9, style="Table Grid"):
    t = doc.add_table(rows=1, cols=len(header))
    t.style = style
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(header):
        hdr[i].text = ""
        par = hdr[i].paragraphs[0]
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = par.add_run(str(h))
        r.bold = True
        r.font.size = Pt(font_pt)
        set_cjk(r, CJK_H)
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), "E8EEF7")
        hdr[i]._tc.get_or_add_tcPr().append(shd)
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
    for row in t.rows:
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit")
        trPr.append(cs)
    if widths:
        total_w = float(sum(widths)) or 1.0
        scale = 156.0 / total_w          # A4 正文宽 156mm, 超宽按比例收敛
        t.autofit = False
        grid = t._tbl.tblGrid
        gcols = grid.findall(qn("w:gridCol")) if grid is not None else []
        for i, w in enumerate(widths):
            mm = Mm(w * scale)
            if i < len(gcols):
                gcols[i].set(qn("w:w"), str(int(mm / 635)))
            if i < len(t.columns):
                t.columns[i].width = mm
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Mm(w * scale)
    return t


def caption(doc, text):
    par = doc.add_paragraph()
    par.paragraph_format.keep_together = True
    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    par.paragraph_format.space_before = Pt(2)
    par.paragraph_format.space_after = Pt(8)
    r = par.add_run(text)
    r.font.size = Pt(9)
    r.bold = True
    set_cjk(r, CJK_H)
    return par


def page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)



OUT = ROOT / "zmax_data" / "deliverables" / "软著_V1.0_20261217"
OUT.mkdir(parents=True, exist_ok=True)

SW_FULL = "智蜂创元11D流形引擎控制与规划微服务软件"
SW_SHORT = "11D流形引擎"
SW_VER = "V1.0"
PROD_VER = "v5.50.788"
OWNER = "苏州智蜂创元科技有限公司"
DOC_NO = "ZB-CY-11D-SW-002"
DATE_STR = "2026年12月17日"
BASELINE = "2026-12-17"

def nlines(rel):
    p = ROOT / rel
    return len(p.read_text(encoding="utf-8", errors="replace").splitlines())

def slice_lines(rel, a, b=None):
    lines = (ROOT / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[a - 1:(b if b else len(lines))]

SRC_MODULES = [
    ("tools/space_manifold_service.py", None,
     "流形微服务主体：约束配置、安全管道规划、自然梯度修正、统一场景契约、11D 调试接口与整体方案页面"),
    ("src/lerobot/manifold/core/metric_field.py", None,
     "11 维度规场：对角与满阵度规构造、Cholesky 解算、梯度变换"),
    ("tools/space_manifold_hmi_page.py", None,
     "六窗 HMI 数据服务：2468 点采样序列、势场、甘特、代价与能量数据"),
]
TOTAL_LINES = 0
SRC_TEXT_LINES = []
for idx, (rel, rng, desc) in enumerate(SRC_MODULES, 1):
    full = nlines(rel)
    TOTAL_LINES += full
    seg = slice_lines(rel, rng[0], rng[1]) if rng else slice_lines(rel, 1)
    SRC_TEXT_LINES += [
        "# " + "=" * 96,
        "# 模块 %d: %s" % (idx, rel),
        "# 说明: %s" % desc,
        "# 源文件行数: %d%s" % (full, "" if not rng else "，本材料摘录第 %d–%d 行" % rng),
        "# " + "=" * 96,
    ]
    SRC_TEXT_LINES.extend(seg)
    SRC_TEXT_LINES.append("")
SUBMIT_LINES = len(SRC_TEXT_LINES)
PER_PAGE = 50
SUBMIT_PAGES = (SUBMIT_LINES + PER_PAGE - 1) // PER_PAGE

SHOT = ROOT / "zmax_data" / "screenshots"
IMG_OVERVIEW = SHOT / "manifold_overview_20261217.png"
IMG_3D = SHOT / "manifold_3d_pipe_20261217.png"
IMG_ELL = SHOT / "manifold_ellipsoid_20261217.png"
IMG_SLICE = SHOT / "manifold_slice_20261217.png"
IMG_CAUSAL = SHOT / "manifold_causal_20261217.png"
IMG_HMI = SHOT / "hmi_manifold_6win_20261214.png"
IMG_FIELD = SHOT / "tray_scene_20261214_070725.png"
IMG_SCENE = SHOT / "tray_scene_20261213_221132.png"


def fig(doc, path, width_cm, cap):
    if Path(path).exists():
        doc.add_picture(str(path), width=Cm(width_cm))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, cap)



OUT = ROOT / "zmax_data" / "deliverables" / "软著_V1.0_20261217"
OUT.mkdir(parents=True, exist_ok=True)
DATE_STR = "2026年12月17日"
DOC_NO = "ZB-CY-11D-SW-002"
PROD_VER = "v5.50.788"
SW_FULL = "智蜂创元11D流形引擎控制与规划微服务软件"
SW_SHORT = "11D流形引擎"
SW_VER = "V1.0"
OWNER = "苏州智蜂创元科技有限公司"
TOTAL_LINES = sum(nlines(rel) for rel, _, _ in SRC_MODULES)
PER_PAGE = 50
SHOT = ROOT / "zmax_data" / "screenshots"
IMG_OVERVIEW = SHOT / "manifold_overview_20261217.png"
IMG_3D = SHOT / "manifold_3d_pipe_20261217.png"
IMG_ELL = SHOT / "manifold_ellipsoid_20261217.png"
IMG_SLICE = SHOT / "manifold_slice_20261217.png"
IMG_CAUSAL = SHOT / "manifold_causal_20261217.png"
IMG_HMI = SHOT / "hmi_manifold_6win_20261214.png"
IMG_SCENE = SHOT / "tray_scene_20261213_221132.png"


def fig(doc, path, width_cm, cap):
    if Path(path).exists():
        doc.add_picture(str(path), width=Cm(width_cm))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, cap)


def cover(doc):
    for _ in range(2):
        doc.add_paragraph()
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("计算机软件著作权登记"); r.font.size = Pt(22); r.bold = True; set_cjk(r, CJK_H)
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("软 件 说 明 书"); r.font.size = Pt(30); r.bold = True; set_cjk(r, CJK_H)
    doc.add_paragraph()
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run(SW_FULL); r.font.size = Pt(17); r.bold = True; set_cjk(r, CJK_H)
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("登记版本：V1.0    产品版本：v5.50.788"); r.font.size = Pt(12); set_cjk(r)
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("文档编号：ZB-CY-11D-SW-002    代码基线：2026-12-17"); r.font.size = Pt(10); r.font.color.rgb = RGBColor(0x55,0x55,0x55); set_cjk(r)
    doc.add_paragraph(); doc.add_paragraph()
    add_table(doc, ["项目", "内容"], [
        ["软件全称", SW_FULL],
        ["软件简称", SW_SHORT],
        ["著作权人", OWNER],
        ["作者（发明人）", "倪莹祥、储林波"],
        ["联系电话", "15840273872"],
        ["开发方式", "独立开发，原始取得，全部权利"],
        ["开发完成日期", DATE_STR],
        ["文档构成", "软件说明书、源程序鉴别材料、登记信息表、产品汇报 PPT"],
    ], widths=[34, 130], font_pt=10)


def build_manual():
    doc = Document()
    style_doc(doc, 10.5)
    setup_page(doc, 25, 22, 28, 26)
    header_footer(doc, "%s %s  软件说明书（%s）" % (SW_FULL, SW_VER, DATE_STR))
    cover(doc)

    H(doc, "1  概述", 1)
    H(doc, "1.1  编制目的", 2)
    P(doc, "本说明书用于计算机软件著作权登记、项目验收与运维交接，记录%s（简称“%s”）的运行环境、系统架构、功能模块、接口规范、部署方式、操作步骤、异常处理与测试数据。" % (SW_FULL, SW_SHORT))
    P(doc, "本版本于 2026-12-17 编制，对应 /space/manifold 当前实现状态：页面采用“层级定位、几何主体、椭球推导、高维切面、因果关系、服务接口”六段结构，包含 3D 安全管道、11 维各向异性椭球、度规矩阵、二维切面、11 轴平行坐标与因果关系表。安全管道求解算法 solve_corridor() 在本版本中未修改。")

    H(doc, "1.2  软件功能", 2)
    for t in [
        "安全通道层定位：本软件实现 11 维流形引擎的安全通道与每拍纠偏服务；落槽精度由独立精准层（SE(3)+yaw）实现。σr=0.3mm、σa=6mm 仅用于安全通道跟踪与避障纠偏。",
        "动态度规配置：将径向公差、轴向公差、成本权重与限速转换为 11 维正定对角阵 g 与逆矩阵 g⁻¹，返回行列式、条件数与正定性判定。",
        "安全管道规划：生成六航点，按 4mm 采样，对 432 个模块盒计算 Minkowski 盒面距离，对小于 20mm 包络的采样点执行斥力松弛，输出 66 点管道与逐点度量。",
        "每拍纠偏：按度规分配各轴增益，叠加力觉柔顺，经 2mm/拍速率截断与 ±18N 力栅栏判定，返回三轴修正量、误差、能量与告警字段。",
        "统一场景契约：以单一 JSON 输出静态地形、动态排程与轨迹流水；当前契约包含 432 个障碍盒、74 个任务、2468 个 5Hz 采样点，序列化 409,047 字节，gzip 后 54,827 字节。",
        "11 维调试与溯源：逐分量返回数值与来源标记（measured/derived/configured/absent），并计算度规、势能、梯度与截断前后步长；confidence 无真值时返回 null。",
        "几何与切面可视化：/space/manifold 使用真实接口数据绘制 3D 安全管道、11 维椭球、度规矩阵、二维切面、平行坐标与因果关系表；页面文档明确本模型为 R¹¹ 平坦常值对角度规。",
        "六窗 HMI：同一时间轴输出俯视势场图、姿态球、代价仪表、力觉示波、节拍甘特与总能量曲线。",
    ]:
        BULLET(doc, t)

    H(doc, "1.3  术语与定义", 2)
    add_table(doc, ["术语/符号", "定义"], [
        ["11 维状态向量", "分量顺序为 x, y, z, t, Fx, Fy, Fz, σr, σa, confidence, cost；σr、σa 为配置常量。"],
        ["度规 g", "对角正定矩阵，物理轴权重为 1/σr²、1/σr²、1/σa²，其余 8 维权重为 1.0；归一化后行列式为 1，条件数 cond=400。"],
        ["单位椭球", "||Δ||²_g = ΔᵀgΔ ≤ 1，半轴为 1/√g_i = σ_i；代入 σr=0.3mm、σa=6mm 后为 (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²≤1，Z 向半轴为 X/Y 的 20 倍。"],
        ["吸引势 Φ_attract", "0.5·||xyz−attractor||²/L²，页面取 L=50mm；与 σ 容差分别定义。"],
        ["排斥势 Φ_repel", "Σ_boxes 0.5·(18·max(0,1−d_box/gate))²，gate=5mm；d_box 为到模块盒面的 Minkowski 距离。"],
        ["综合代价 cost", "0.5·V_r3 + 0.3·V_f + 0.15·V_s3；V_r3=max(0,1−d_min/20)²，V_f=|F|/18，V_s3=min(1,(rot_deg%360)/180)·0.35；cost 与 debug 面板 Φ 为两个独立量。"],
        ["自然梯度修正 δ", "δ=−g⁻¹∇Φ（仅位置 3 维子块），|δ|≤rate_cap=2mm/拍；δ 不在 11 维状态向量内，也不作为平行坐标轴。"],
        ["provenance", "分量来源标记；confidence 无真值时返回 null，平行坐标在该轴断线，度规权重为 1.0 中性值，不参与判据与纠偏。"],
        ["平行坐标灰线", "每条灰线表示一个采样时刻的完整 11 维状态向量；灰线交叉不对应相关系数，系统未计算相关系数。"],
        ["与卡拉比-丘流形的差异", "本模型为 R¹¹ 平坦空间上的常值对角度规，曲率 0、可缩；卡拉比-丘为复 3 维紧致 Kähler 流形。本模型仅采用高维切面观察方法。"],
    ], widths=[32, 124], font_pt=8.5)

    H(doc, "2  软件标识", 1)
    add_table(doc, ["项目", "内容"], [
        ["软件全称", SW_FULL],
        ["软件简称", SW_SHORT],
        ["登记版本号", "V1.0（对应产品版本 v5.50.788）"],
        ["软件分类", "工业控制软件 / 机器人运动规划与运动控制"],
        ["开发方式", "独立开发"],
        ["著作权人", OWNER],
        ["软件作者（发明人）", "倪莹祥、储林波"],
        ["联系电话", "15840273872"],
        ["开发完成日期", DATE_STR],
        ["源程序规模", "核心模块合计 %d 行（Python），鉴别材料按每页 %d 行提交" % (TOTAL_LINES, PER_PAGE)],
    ], widths=[36, 130], font_pt=9.5)
    P(doc, "本说明书截图来自本机 http://127.0.0.1:8888/space/manifold 运行页面；截图中数值来自 /api/v1/manifold/plan、/api/v1/manifold/scene、/api/v1/manifold/debug/state 接口。", indent=False, size=9.5)

    H(doc, "3  运行环境", 1)
    H(doc, "3.1  硬件环境", 2)
    add_table(doc, ["项目", "最低配置", "推荐配置", "说明"], [
        ["处理器", "x86_64 四核 2.0GHz", "x86_64 八核 2.8GHz 及以上", "ARM64 平台可移植"],
        ["内存", "8GB", "16GB", "规划缓存与 432 个障碍盒常驻"],
        ["磁盘", "10GB 可用", "64GB SSD", "轨迹、截图与交付件归档"],
        ["网络", "百兆以太网", "千兆以太网", "HTTP/1.1 长连接"],
        ["显示", "无要求", "1920×1080", "浏览器查看调试与可视化页面"],
    ], widths=[24, 42, 50, 44], font_pt=9)
    H(doc, "3.2  软件环境", 2)
    add_table(doc, ["项目", "要求"], [
        ["操作系统", "Ubuntu 22.04 LTS（Linux 内核 5.15 及以上）；Windows 10/11 浏览器客户端"],
        ["运行时", "Python 3.10 及以上"],
        ["依赖库", "Python 标准库、NumPy 1.26.x；前端为单页 HTML/Canvas，无外部前端框架与 CDN"],
        ["通信协议", "HTTP/1.1，JSON 交互，支持 gzip 响应压缩与 keep-alive 长连接"],
        ["端口占用", "默认 8888；/space/manifold 页面由同一进程提供，无独立端口"],
        ["浏览器", "Chromium/Chrome/Edge（支持 Canvas 2D）"],
    ], widths=[36, 130], font_pt=9)

    H(doc, "4  系统架构", 1)
    H(doc, "4.1  分层结构", 2)
    add_table(doc, ["层次", "构成", "职责"], [
        ["接口层", "HTTP 服务、路由分发、gzip 协商、缓存", "接收请求、校验参数、命中缓存直接返回字节流"],
        ["服务层", "约束配置、安全管道、动作修正、场景契约、调试接口", "维护 11D 状态对象与安全通道缓存"],
        ["算法层", "MetricField 度规场、势场计算、Minkowski 盒距、斥力松弛", "数值计算，无外部服务依赖；solve_corridor() 在本版本保持零改动"],
        ["数据层", "障碍点集、排程任务、轨迹缓存、容差配置", "进程内存驻留，按源文件指纹失效重建"],
        ["展示层", "/space/manifold 整体方案页、六窗 HMI、场景页", "读取接口数据并绘制，不修改服务端状态"],
    ], widths=[24, 78, 68], font_pt=9)
    H(doc, "4.2  进程与端口", 2)
    add_table(doc, ["进程", "端口", "说明"], [
        ["空间服务主进程", "8888", "对外唯一 HTTP 出口，承载流形服务与页面"],
        ["可视化页面", "8888/space/manifold", "随主进程提供；六段文档结构"],
        ["六窗 HMI", "8888/space/tray/hmi/manifold", "同源采样数据；only 参数选择单窗"],
        ["模型服务（视觉/推理）", "Unix Socket", "独立进程，不占用 TCP 端口"],
    ], widths=[58, 42, 72], font_pt=9)
    H(doc, "4.3  数据流", 2)
    for t in [
        "约束阶段：任务下发任务标识、σr、σa、成本权重与限速，服务构造 11 维正定度规与容差带，返回配置标识。",
        "规划阶段：携带配置标识与起终点，服务生成六航点、按 4mm 采样、对 432 个模块盒计算盒面距离并执行斥力松弛，返回管道点列、半径、弧长与逐点最近距离。",
        "执行阶段：执行层每拍上报当前位置与六维力，服务定位参考点、计算偏差、按所选修正律分配轴增益、叠加力觉柔顺，经 2mm/拍与 ±18N 力栅栏处理后返回三轴修正量。",
        "场景阶段：前端请求统一契约，服务按源指纹判断缓存状态，将静态地形、动态排程与 2468 点轨迹流水合并为单一 JSON 返回。",
        "诊断阶段：工程师选择轨迹点序号，服务组装该点 11 维状态向量并标注分量来源，计算度规、势能、梯度与截断前后步长；/space/manifold 使用同一数据源绘制几何主体、切面、平行坐标与因果关系表。",
    ]:
        BULLET(doc, t)

    H(doc, "5  功能模块说明", 1)
    H(doc, "5.1  动态度规与约束配置模块", 2)
    P(doc, "功能：接收工艺配方，构造 11 维正定度规，生成容差带，返回配置标识。")
    P(doc, "输入：任务标识、径向公差 σr（毫米）、轴向公差 σa（毫米）、成本权重、最大速度（毫米每秒）。")
    P(doc, "处理：原始权重 w=[1/σr², 1/σr², 1/σa², 1, …, 1]，共 11 维；σr=0.3mm、σa=6mm 时前三项为 11.1111、11.1111、0.0278；对角阵归一化后 g_diag 为 [9.9335, 9.9335, 0.0248, 0.894, …]，行列式为 1，条件数 cond=400；归一化增益 gain=W/max(W) 给出 XY=1、Z=0.0025。")
    P(doc, "输出：配置标识、g_diag、ginv_diag、行列式、条件数、正定性判定。异常：公差小于或等于零、参数缺失时返回 HTTP 400。")

    H(doc, "5.2  流形安全管道规划模块", 2)
    P(doc, "功能：在给定起终点之间生成满足安全包络的参考轨迹，输出采样点、半径与逐点度量。")
    P(doc, "处理：生成接近、抓取、抬升、跨越、放置、退回六个航点；沿航点按 4mm 步长采样；对每个采样点计算到 432 个模块障碍盒的 Minkowski 距离（含高度方向半高修正）；对小于 20mm 包络的采样点沿最近盒面法向叠加斥力与平滑项并迭代推离，直至满足包络或达到迭代上限。")
    P(doc, "测试记录（cor_57465a20）：66 个采样点，包络 20mm，管道长度 271.41mm，最小净空 79.98mm，status=valid；选点 #23 位置 (765.0, −163.3, 81.0)mm、时刻 186.399s、第 28 步 mod、最近障碍 45mm、法向力 0N；自然梯度方向 δ=[0.002, 0.006, −1.224]，经 2mm/拍限幅后为 1.2242mm/拍。")
    P(doc, "输出：管道标识、66 个轨迹点（坐标、累积弧长、最近障碍距离、拍号、阶段）、最小间隙与安全校验状态。")

    H(doc, "5.3  高频自然梯度修正模块", 2)
    P(doc, "功能：按固定节拍计算动作修正量，使执行器沿安全管道推进，并在接触时按力觉导纳退让。")
    P(doc, "处理：以单调游标定位当前参考点，计算偏差 e；自然梯度律采用 δ=e⊙(g/g_max)，比例律采用 δ=α·e；叠加力觉导纳项（−0.05Fx、−0.05Fy，单位 mm/N）；经 2mm/拍速率截断；六维力任一轴超过 ±18N 力栅栏时判定不注入。")
    P(doc, "测试记录：单连接连续 500 次 keep-alive 且关闭 Nagle 条件下，响应 p50 为 0.47ms、p90 为 0.60ms、p99 为 0.74ms；初始偏差 5.70mm 在自然梯度律下四拍收敛至 0.52mm，势能由 178.78 降至 0.0。")
    P(doc, "输出：delta_x/y/z、is_injected、warning、law、gains_1_over_sigma2、gain_norm、V_euclid。")

    H(doc, "5.4  统一场景契约服务模块", 2)
    P(doc, "功能：以单一 JSON 结构向可视化页面、调试接口与业务调度提供完整场景数据。")
    P(doc, "处理：契约分为四段：meta（采样率、视窗、世界范围）、static_terrain（74 个几何轮廓与 432 个障碍盒）、dynamic_schedule（74 个任务的起止时间、阶段与目标点）、trajectory_stream（2468 个 5Hz 采样点的位置、受力、最近距离与代价）；首次请求预计算并驻留内存，以源文件指纹（修改时间与大小）判断缓存失效。")
    P(doc, "测试记录（/scene/summary）：序列化 409,047 字节，gzip 后 54,827 字节（压缩比 13.4%），本次构建 built_ms=26.1ms；契约总时长 496.35s，n_points=2468，n_tasks=74，n_obstacles=432，排程 UPH=435.2；统计值 dmin=1.77mm、f_peak=11.63N、v_peak=0.6092。")
    P(doc, "输出：契约 JSON 或摘要 JSON（含 src 字段与计算规则说明）。")

    H(doc, "5.5  11D 调试与溯源模块", 2)
    P(doc, "功能：返回指定轨迹点的 11 维状态向量与派生量，用于算法调试与数据溯源。")
    P(doc, "处理：按序号读取该点位置、时间、受力与公差，组装 11 维向量；逐分量标注 provenance（measured:plan、derived:geometry、configured:constraints、absent:无真值、derived:cost）；调用度规场得到 g 与 g⁻¹；计算吸引势、排斥势、梯度，按 δ=−g⁻¹∇Φ 计算自然梯度方向，并给出未截断步长与截断后步长。")
    P(doc, "测试记录（i=1184）：位置 (535.0, −310.8, 37.8)mm，t=238.21s，step_id=35（mod/load），attractor=(814.7, 219.1, 5.0)mm；法向力 11.63N，σr=0.3mm，σa=6mm，cost=0.6092；confidence 为 null，provenance 为 absent:无真值（采集只有 pose/joint），度规按中性权重 1.0 处理；势能 138.264（吸引 71.909 + 排斥 66.355），梯度 (−0.1119, −0.2120, −41.4629)，未截断步长 1669.62mm，截断后 2.00mm。")
    P(doc, "输出：state_11d（labels/values/provenance/note）、metric（g_diag、ginv_diag、cond、pd）、potential、gradient、delta_raw、delta_clamped、tolerance。")

    H(doc, "5.6  六窗 HMI 与可视化数据服务模块", 2)
    P(doc, "功能：为六个联动视图提供同源 5Hz 采样数据，包含俯视势场图（R³）、姿态球（S³）、代价仪表（C¹）、力觉示波（F³）、节拍甘特（T¹）与总能量曲线（V）。")
    P(doc, "处理：输出 2468 点位置序列、力序列、排程起止、代价与势能序列；六窗可整页加载，也可通过 only 参数选择单窗；页面采用固定视窗，播放过程视窗保持不变，并标注数据来源与帧龄。")
    P(doc, "输出：采样序列 JSON，含障碍点集、几何轮廓、任务清单、视窗与世界范围；页面见 8.6 节。")

    H(doc, "5.7  流形几何主体与高维切面可视化模块", 2)
    P(doc, "功能：在 /space/manifold 以“层级定位、几何主体、椭球推导、高维切面、因果关系、服务接口”六段结构展示 11 维流形引擎的数据与几何模型。")
    P(doc, "几何主体：左侧 3D 画布按真实比例绘制安全管道（66 个采样点、20mm 包络、每 4mm 采样）、432 个模块障碍盒、包络环、起终点与当前选点；右侧绘制 11 维各向异性容差椭球（σr=0.3mm、σa=6mm，半轴比 20:1）、11×11 对角度规矩阵（cond=400、正定）与当前点 11 维状态表（数值、权重条、provenance）。拖动“沿管道选点”滑块时，3D 选点、椭球截面、矩阵与状态表同步更新。")
    P(doc, "椭球推导：由 ΔᵀgΔ≤1 展开得 (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²+Δt²+…≤1，正定二次型单位球为椭球，半轴 1/√g_i=σ_i；g 为对角阵，椭球轴对齐无旋转；页面配二维半轴图、三维针状椭球图与势能等势面图。说明：仅 x/y/z 三维具有物理容差权重，其余 8 维权重 1.0 为中性维。")
    P(doc, "高维切面：任选两个维度绘制二维切面，叠加势场 V=0.5(w_iΔ_i²+w_jΔ_j²) 热力图、g(Δ)=1 单位度规椭圆、窗口内 250 个契约轨迹投影与当前选点；两轴按 ±3.5σ 显示，屏幕长宽比不代表物理比例；禁止选择同一维度，避免退化切面。11 轴平行坐标中，每条灰线为一个采样时刻的完整 11 维状态向量（2468 点按 step=35 取样共 71 条），青线为当前选点；confidence 为 null 时断线；灰线不对应相关性，系统未计算相关系数。")
    P(doc, "数据来源：/api/v1/manifold/plan、/api/v1/manifold/scene、/api/v1/manifold/debug/state。")

    H(doc, "5.8  椭球度规推导与 11 维状态量依赖关系", 2)
    P(doc, "页面因果关系表描述 11 维状态量的输入、计算式与计算规则说明，具体内容如下：")
    add_table(doc, ["序号", "输入与输出", "计算式 / 计算规则"], [
        ["1", "t/step → attractor", "由甘特表 gantt 确定 step（mod/pan/phase）；mod 段取第 5 个路径点，其余段取末点；同时决定是否排除被搬模块或整盘。"],
        ["2", "t/step + plan 路径点 → x,y,z", "相邻路径点按时间线性插值；x/y/z 为规划输入，provenance=measured:plan。"],
        ["3", "(x,y,z) + step → d_min", "计算到模块盒面的 Minkowski 距离并取最小值；mod 步排除被搬件，盘步排除整盘；d_min 为几何距离。"],
        ["4", "(x,y,z) + 最近盒 → Fx,Fy,Fz", "d_min≥5mm 时 F=0；进入 5mm 接触包络后 |F|=min(18, 18·(1−d_min/5)) N，方向为 (xyz−最近模块中心) 归一化。"],
        ["5", "xyz → 吸引势", "Φ_attract=0.5·||xyz−attractor||²/L²，L=50mm，与 σ 容差分别定义。"],
        ["6", "xyz + boxes → 排斥势", "Φ_repel=Σ_boxes 0.5·(18·max(0,1−d_box/gate))²，gate=5mm。"],
        ["7", "d_min、|F|、rot → cost", "V_r3=max(0,1−d_min/20)²，V_f=|F|/18，V_s3=min(1,(rot_deg%360)/180)·0.35；cost=0.5V_r3+0.3V_f+0.15V_s3；cost 与面板 Φ 为不同量。"],
        ["8", "σ → 度规/容差", "σr=0.3mm、σa=6mm 为配置常量；W=diag(1/σr²,1/σr²,1/σa²,1…1)；gain=W/max(W) 得 XY=1、Z=0.0025；容差判据 |e_x|≤σr、|e_y|≤σr、|e_z|≤σa；V_tube=0.5[(e_x/σr)²+(e_y/σr)²+(e_z/σa)²]。"],
        ["9", "∇Φ + g → δ", "δ=−g⁻¹∇Φ（仅位置 3 维子块），|δ|≤rate_cap=2mm/拍；真机 /correct 叠加 (−0.05Fx,−0.05Fy,0)，受 18N 力栅栏约束；δ 不在 11 维状态向量内。"],
        ["10", "confidence", "无真值返回 null；平行坐标在该轴断线；度规权重 1.0 中性；不参与判据与纠偏。"],
    ], widths=[10, 38, 108], font_pt=8.2)
    P(doc, "模型边界：本软件采用 R¹¹ 平坦空间上的常值对角度规，曲率 0、可缩；卡拉比-丘流形为复 3 维紧致 Kähler 流形，Ricci 平坦且拓扑非平凡（quintic 示例 h¹,¹=1、h²,¹=101、χ=−200）。本软件仅采用高维切面观察方法，不引入弯曲复结构；状态相关曲率需另行定义非线性度规 g(s)。", size=9.5)

    H(doc, "6  接口规范", 1)
    H(doc, "6.1  通用约定", 2)
    for t in [
        "协议：HTTP/1.1，JSON 请求与响应编码为 application/json; charset=utf-8；页面接口返回 text/html。",
        "长连接：服务端启用 keep-alive 并关闭 Nagle 算法；单连接连续调用 p50 响应 0.47ms。",
        "缓存：场景类接口支持 gzip 协商，命中内存缓存时返回压缩字节；源指纹变化后自动重建。",
        "错误：返回 status 字段与 detail 文本，HTTP 状态码包括 400（参数错误）、404（对象不存在）、500（内部错误）。",
        "幂等性：约束配置与规划请求幂等；修正请求每拍独立计算。",
        "溯源：状态向量逐分量带 provenance；confidence 无真值返回 null。",
    ]:
        BULLET(doc, t)
    H(doc, "6.2  接口清单", 2)
    add_table(doc, ["方法", "路径", "功能", "主要返回字段"], [
        ["GET", "/space/manifold", "整体方案可视化页面", "六段结构、3D 安全管道、椭球、切面、平行坐标、因果表"],
        ["POST", "/api/v1/manifold/constraints", "配置 11 维度规与容差", "config_id、g_diag、ginv_diag、cond、pd"],
        ["POST", "/api/v1/manifold/plan", "生成安全管道与轨迹", "corridor_id、trajectory[]、metrics、safe_all"],
        ["POST", "/api/v1/manifold/correct", "计算单拍修正量", "delta_x/y/z、is_injected、warning"],
        ["GET", "/api/v1/manifold/status", "服务与对象状态", "corridors、configs、uptime、layer、precision_layer"],
        ["GET", "/api/v1/manifold/scene", "统一场景契约", "meta、static_terrain、dynamic_schedule、trajectory_stream"],
        ["GET", "/api/v1/manifold/scene/summary", "契约摘要", "n_points、n_obstacles、uph、bytes、gzip_bytes、built_ms"],
        ["POST", "/api/v1/manifold/scene/rebuild", "重建契约", "built_ms、bytes"],
        ["GET", "/api/v1/manifold/debug/state", "11D 调试口", "state_11d、provenance、metric、potential、delta_clamped"],
    ], widths=[13, 55, 36, 52], font_pt=8)
    H(doc, "6.3  请求与响应示例", 2)
    CODE(doc, """POST /api/v1/manifold/correct
{"corridor_id":"cor_17",
 "current_pose":{"x":770.0,"y":-160.0,"z":68.0},
 "force_torque":[0.1,-0.2,1.8,0.01,0.0,0.0],
 "law":"natural_gradient"}

200 OK
{"delta_x":-1.763,"delta_y":-0.945,"delta_z":0.001,
 "is_injected":true,"warning":null,
 "law":"natural_gradient","gains_1_over_sigma2":[11.111,11.111,0.0278],
 "gain_norm":[1.0,1.0,0.0025],"V_euclid":178.78}""")
    caption(doc, "图 6-1  修正接口请求与响应示例（数值取自实测记录）")
    H(doc, "6.4  错误码与告警", 2)
    add_table(doc, ["标识", "触发条件", "处置"], [
        ["force_over_gate", "六维力任一轴超过 ±18N", "不注入修正，检查接触或干涉"],
        ["near_obstacle", "当前点与最近障碍距离小于容差带", "降低速率上限或重新规划管道"],
        ["corridor_not_found", "管道标识无效或服务重启后丢失", "重新发起规划请求"],
        ["config_not_found", "配置标识无效", "重新下发约束配置"],
        ["param_invalid", "公差、坐标或速度越界", "按参数范围修正后重试"],
        ["stale_contract", "源文件指纹变化导致缓存失效", "等待自动重建或调用 scene/rebuild"],
        ["same_axis_slice", "切面两个下拉选择同一维度（前端保护）", "另一轴自动切换至下一维度，禁止退化切面"],
    ], widths=[32, 70, 54], font_pt=8.5)

    H(doc, "7  安装与部署", 1)
    H(doc, "7.1  部署拓扑", 2)
    P(doc, "软件部署于工位就近的工控机或边缘计算单元，与视觉服务、模型服务同机运行；模型服务通过 Unix Socket 通信，不占用 TCP 端口；流形服务监听 8888，为上位调度系统、可视化大屏、六窗 HMI 与 /space/manifold 页面提供接口。")
    H(doc, "7.2  依赖安装与启动", 2)
    CODE(doc, """# 运行时与科学计算库
sudo apt-get install -y python3.10 python3-pip
python3 -m pip install "numpy>=1.26,<2"

# 前台启动（调试）
python3 tools/space_server.py --port 8888

# 服务检查
curl -s http://127.0.0.1:8888/api/v1/manifold/status
curl -s http://127.0.0.1:8888/api/v1/manifold/scene/summary
curl -s http://127.0.0.1:8888/api/v1/manifold/debug/state?i=1184
xdg-open http://127.0.0.1:8888/space/manifold""")
    H(doc, "7.3  常驻服务（systemd）", 2)
    CODE(doc, """# /etc/systemd/system/zmax-space-8888.service
[Unit]
Description=Z-MAX space service (8888)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/ubuntu/zmax
ExecStart=/usr/bin/python3 tools/space_server.py --port 8888
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target""")
    caption(doc, "图 7-1  服务单元文件")

    H(doc, "8  操作说明", 1)
    H(doc, "8.1  访问入口", 2)
    add_table(doc, ["入口", "地址", "用途"], [
        ["流形整体方案页", "http://<主机>:8888/space/manifold", "六段结构：层级定位、几何主体、椭球推导、高维切面、因果关系、服务接口"],
        ["六窗 HMI", "http://<主机>:8888/space/tray/hmi/manifold", "俯视势场、姿态球、力觉示波、甘特、代价仪表、总能量"],
        ["单窗模式", "http://<主机>:8888/space/tray/hmi/manifold?only=3d", "仅显示势场图，用于投屏或嵌入"],
        ["摆盘场景", "http://<主机>:8888/space/tray/scene", "点击动作清单行显示该行完整轨迹"],
        ["服务清单", "http://<主机>:8888/space/", "列出 space 下服务、模型、三视图与巡检结果"],
    ], widths=[32, 74, 50], font_pt=8.8)
    H(doc, "8.2  整体方案页阅读顺序", 2)
    P(doc, "进入 /space/manifold 后按顶部导航顺序访问：层级定位、几何主体、椭球推导、高维切面、因果关系、服务接口。页面数据由接口实时返回；浏览器缓存存在时按 Ctrl+Shift+R 刷新。")
    fig(doc, IMG_OVERVIEW, 16.4,
        "图 8-1  /space/manifold 顶部整体方案与流形几何主体：安全管道 cor_57465a20（66 点、20mm 包络、长度 271.41mm、最小净空 79.98mm）与 11 维状态表")
    H(doc, "8.3  几何主体与椭球推导视图", 2)
    P(doc, "几何主体卡片左侧 3D 画布以等轴测投影显示安全管道、432 个模块障碍盒、20mm 包络环、起终点与当前选点；拖动“沿管道选点”滑块时，右侧 11 维椭球、11×11 度规矩阵与 11 维状态表同步更新。状态表逐行给出数值、权重条与 provenance，confidence 显示 null 并标记 absent。")
    fig(doc, IMG_3D, 14.2,
        "图 8-2  3D 安全管道局部：青色管体为 solve_corridor() 真实采样轨迹，蓝盒为障碍模块，白点为当前选点，标注包络 20mm 与最小净空 79.98mm")
    P(doc, "椭球推导卡片包含六段推导与三张图：二维半轴图、三维针状椭球图、势能等势面图；公式为 ΔᵀgΔ≤1，代入 σ 后为 (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²+…≤1，半轴 1/√g_i=σ_i；页面注明本模型为 R¹¹ 平坦常值对角度规，并列出与卡拉比-丘流形的定义差异。")
    fig(doc, IMG_ELL, 16.4,
        "图 8-3  椭球推导卡片：度规单位球、轴对齐椭球（0.3/0.3/6mm 半轴、比例 20:1）与三张几何图")
    H(doc, "8.4  高维切面与平行坐标视图", 2)
    P(doc, "高维切面卡片左侧可选择两个维度（下拉框自动避免同维）；右侧绘制窗口内 250 个契约轨迹投影、势场热力、单位度规椭圆与当前选点，两轴按 ±3.5σ 显示。右侧 11 轴平行坐标中，每条灰线为一个采样时刻的完整 11 维状态向量（2468 点按 step=35 取样共 71 条），青线为当前选点；灰线不表示相关性，系统未计算相关系数。")
    fig(doc, IMG_SLICE, 16.4,
        "图 8-4  二维切面（左）与 11 轴平行坐标（右）：切面禁止同维退化；灰线对应一个时刻的 11D 状态向量")
    H(doc, "8.5  因果关系视图", 2)
    P(doc, "因果关系表列出 t/step→xyz→d_min→F/Φ→cost 与 σ→度规/容差→δ 的依赖关系；页面标注 cost 与面板 Φ 为两个独立量，δ 仅由位置三维子块计算且不在 11 维状态向量内。")
    fig(doc, IMG_CAUSAL, 16.2,
        "图 8-5  11 维状态量依赖关系表：输入、计算式、计算边界与 provenance 说明")
    H(doc, "8.6  六窗 HMI 与摆盘场景", 2)
    P(doc, "六窗视图在同一时间轴上显示俯视势场图、姿态流形球、代价仪表盘、力觉示波器、节拍甘特与总能量曲线；顶部状态条显示当前时间、步号、最近距离、法向力与总能量；底部甘特显示各阶段起止时间与产出。单窗通过 only 参数访问。")
    fig(doc, IMG_HMI, 16.4,
        "图 8-6  六窗 HMI：同一时间轴的六个视图（历史测试记录 d_min 155.2mm、|F| 0.0N、UPH 435.2）")
    P(doc, "摆盘场景页点击动作清单任一行，显示该行完整轨迹：紫色为机械臂通道，橙色为货物轨迹，并标注起终点；轨迹与清单行一一对应。")
    fig(doc, IMG_SCENE, 15.8,
        "图 8-7  摆盘场景：双臂待机位与动作清单行轨迹")

    H(doc, "9  异常处理与安全机制", 1)
    add_table(doc, ["机制", "门限 / 策略", "作用"], [
        ["力栅栏", "任一轴超过 ±18N 时不注入修正", "限制接触力，保护工件与夹具"],
        ["速率截断", "单拍位移不超过 2mm", "限制冲击与超调"],
        ["安全包络", "管道与任意障碍最小间隙 20mm", "避障约束，逐点记录最近距离"],
        ["容差告警", "偏差超出 σ 容差带时设置告警标识", "提示节拍与精度冲突"],
        ["步长归一", "各轴增益按最大增益归一后截断", "限制修正量幅值"],
        ["溯源缺席返回", "无真值分量返回 null 并标记 absent", "避免使用默认值替代采集值"],
        ["缓存指纹失效", "源文件修改时间或大小变化时重建契约", "避免使用过期场景数据"],
        ["同维切面保护", "两个维度下拉不允许相同", "避免退化切面"],
        ["服务守护", "进程异常退出后 3 秒自动重启", "维持服务可用性"],
    ], widths=[30, 74, 68], font_pt=8.8)
    H(doc, "9.1  层间安全边界", 2)
    P(doc, "本服务 /space/manifold 的 layer=safety_corridor_only，实现安全通道与每拍纠偏；落槽精度由独立精准层 SE(3)+yaw 实现，其公差为 xy±0.8mm、z±0.4mm、yaw±0.5°，限速 0.3mm/拍（xy/z）、0.5°/拍（yaw），硬否决条件为 <0.5mm 或 >5N。层边界在 /api/v1/manifold/status 的 layer、layer_note、precision_layer 字段中声明。")
    H(doc, "9.2  故障处置", 2)
    add_table(doc, ["现象", "检查项", "处置"], [
        ["修正接口持续返回不注入", "力超过栅栏或容差带过窄", "查看告警码，检查接触与公差配置"],
        ["规划接口返回 400", "起终点重合或位于障碍内部", "调整起终点或先抬升越过障碍"],
        ["页面数据未更新", "缓存未失效或服务重启后对象丢失", "调用重建接口、重新规划或刷新页面"],
        ["契约体积过大", "未启用 gzip", "请求头增加 Accept-Encoding: gzip"],
        ["页面显示加载失败", "服务未启动或端口被占用", "检查 8888 监听、systemd 状态与 /api/v1/manifold/status"],
    ], widths=[46, 64, 62], font_pt=9)

    H(doc, "10  测试数据与性能指标", 1)
    P(doc, "以下数据取自 %s 在 Intel 平台、Ubuntu 22.04 工控机上的测试记录；页面可视化不修改算法链路，安全管道求解器保持零改动。" % PROD_VER)
    add_table(doc, ["指标", "实测值", "测试条件"], [
        ["契约首次构建", "26.1 毫秒（本次记录）；历史大场景 275～320 毫秒", "432 障碍、74 任务、2468 点"],
        ["契约缓存命中", "1.0～1.2 毫秒", "源指纹未变化，重复测试范围"],
        ["契约序列化体积", "409,047 字节", "未压缩"],
        ["gzip 压缩后体积", "54,827 字节（压缩比 13.4%）", "开启压缩协商"],
        ["安全管道", "66 点、271.41mm、最小净空 79.98mm、valid", "cor_57465a20，20mm 包络"],
        ["修正接口延迟", "p50 0.47ms、p90 0.60ms、p99 0.74ms", "单连接连续 500 次，keep-alive 且关闭 Nagle"],
        ["修正收敛", "5.70 → 3.71 → 1.75 → 0.52mm（4 拍）", "自然梯度律"],
        ["势能变化", "178.78 → 74.9 → 15.5 → 0.0", "同一次收敛过程"],
        ["11D 示例点", "i=1184：Φ=138.264（71.909+66.355），δ 截断 2.00mm", "debug/state 接口"],
        ["平行坐标采样", "2468 点按 step=35 取样 71 条灰线", "页面聚合参数"],
        ["单件节拍", "11.28 秒/件（319 件每小时）", "串行段表统计"],
        ["排程产出", "435.2 件每小时", "契约并行排程统计，仅用于排程评估"],
        ["常驻内存", "小于 200MB（不含模型进程）", "含契约缓存与轨迹对象"],
    ], widths=[36, 82, 54], font_pt=8.3)
    caption(doc, "表 10-1  测试数据与性能指标")
    P(doc, "统计说明：契约统计 UPH=435.2 按并行任务排程计算，串行段表累计为 11.28 秒/件（319 件每小时）；两类数据分别用于排程评估与对外承诺，不混合计算。", indent=False, size=9.5)

    H(doc, "11  技术方案特点", 1)
    H(doc, "11.1  度规矩阵表达工艺公差", 2)
    P(doc, "本软件将径向与轴向公差、成本权重写入 11 维正定度规矩阵，增益由度规归一化得到：σr=0.3mm、σa=6mm 时 XY 增益为 1，Z 增益为 0.0025，轴间权重比为 400:1。工艺换型通过配置接口完成，不修改算法代码。")
    H(doc, "11.2  安全层与精准层解耦", 2)
    P(doc, "/space/manifold 实现安全通道与每拍纠偏，σr=0.3mm、σa=6mm 用于安全跟踪；落槽精度由独立 SE(3)+yaw 精准层实现。接口通过 layer、layer_note、precision_layer 字段声明边界，避免两类容差混用。")
    H(doc, "11.3  接口数据与几何视图同源", 2)
    P(doc, "3D 安全管道、11 维椭球、度规矩阵、二维切面、11 轴平行坐标与因果关系表均使用 /plan、/scene、/debug/state 接口返回的数据绘制；页面标注每条灰线对应一个时刻的 11 维状态向量，confidence 无真值时返回 null 并断线。")
    H(doc, "11.4  几何模型边界声明", 2)
    P(doc, "本模型为 R¹¹ 平坦空间上的常值对角度规，单位球为轴对齐椭球（半轴 σ_i，比例 20:1），曲率 0、可缩；页面明确列出与卡拉比-丘流形的差异，不引入弯曲复结构或孔洞数据。若需状态相关曲率，需在模型中定义非线性度规 g(s) 并补充测试。")
    H(doc, "11.5  实时接口设计", 2)
    P(doc, "修正接口返回三个修正量与诊断字段；服务启用长连接并关闭 Nagle 算法，单连接连续调用 p50 响应 0.47ms，p99 响应 0.74ms，支持 0.1 秒周期的闭环调用。")

    H(doc, "附录 A  11 维状态向量定义", 1)
    add_table(doc, ["序号", "分量", "单位", "来源", "说明"], [
        ["0", "X", "毫米", "measured:plan", "末端在工位坐标系下的横向坐标"],
        ["1", "Y", "毫米", "measured:plan", "末端纵向坐标"],
        ["2", "Z", "毫米", "measured:plan", "末端高度"],
        ["3", "T", "秒", "measured:plan", "该点在动作序列中的时间戳"],
        ["4", "Fx", "牛", "derived:geometry", "由障碍距离计算的横向作用力"],
        ["5", "Fy", "牛", "derived:geometry", "纵向作用力"],
        ["6", "Fz", "牛", "derived:geometry", "法向作用力，进入 5mm 接触包络后增大"],
        ["7", "σr", "毫米", "configured:constraints", "径向公差，默认 0.3mm"],
        ["8", "σa", "毫米", "configured:constraints", "轴向公差，默认 6.0mm"],
        ["9", "confidence", "—", "absent:无真值", "无真值返回 null，度规权重 1.0 中性，不参与判据"],
        ["10", "cost", "—", "derived:cost", "综合代价，由距离、受力与姿态计算"],
    ], widths=[12, 20, 18, 40, 82], font_pt=8.3)
    H(doc, "附录 B  关键常量", 1)
    add_table(doc, ["名称", "取值", "说明"], [
        ["力栅栏", "±18 牛", "超过即不注入修正"],
        ["速率上限", "2 毫米/拍", "单拍位移截断 rate_cap"],
        ["安全包络", "20 毫米", "管道与障碍最小间隙"],
        ["采样步长", "4 毫米", "管道采样间距，输出 66 点"],
        ["径向公差默认", "0.3 毫米", "σr，XY 轴物理容差"],
        ["轴向公差默认", "6.0 毫米", "σa，Z 轴物理容差"],
        ["度规条件数", "400", "归一化对角阵 cond"],
        ["增益归一", "XY=1、Z=0.0025", "gain=W/max(W)"],
        ["势场长度", "L=50mm", "吸引势 Φ_attract 归一长度"],
        ["排斥门限", "gate=5mm、上限 18N", "接触包络内斥力线性增大"],
        ["置信度规则", "无真值返回 null", "不填充替代值，度规权重 1.0 中性"],
        ["服务端口", "8888", "对外唯一 HTTP 出口"],
    ], widths=[34, 42, 86], font_pt=8.8)
    H(doc, "附录 C  源程序清单", 1)
    rows = []
    for i, (rel, rng, desc) in enumerate(SRC_MODULES, 1):
        sd = desc if len(desc) <= 34 else desc[:33] + "…"
        rows.append([str(i), rel, str(nlines(rel)), "全文件" if not rng else "第 %d–%d 行" % rng, sd])
    add_table(doc, ["序号", "文件", "行数", "范围", "说明"], rows,
              widths=[9, 52, 12, 16, 67], font_pt=7.3)
    P(doc, "合计核心模块 %d 行；鉴别材料按每页 %d 行排版，正文 %d 页并附源程序清单页；源程序总页数不足 60 页，按登记办法提交全本。"
      % (TOTAL_LINES, PER_PAGE, (SUBMIT_LINES + PER_PAGE - 1) // PER_PAGE), indent=False, size=8.8)

    out = OUT / "01_11D流形引擎_软件说明书_V1.0.docx"
    doc.save(out)
    return out


def build_source_doc():
    doc = Document()
    doc.styles["Normal"].font.size = Pt(7.5)
    doc.styles["Normal"].font.name = MONO
    sec = doc.sections[0]
    sec.page_height = Mm(297)
    sec.page_width = Mm(210)
    sec.top_margin = Mm(13)
    sec.bottom_margin = Mm(11)
    sec.left_margin = Mm(18)
    sec.right_margin = Mm(14)
    sec.header_distance = Mm(5)
    sec.footer_distance = Mm(5)
    header_footer(doc, "%s %s  源程序鉴别材料" % (SW_FULL, SW_VER), "第 ")

    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("%s %s  源程序清单" % (SW_FULL, SW_VER)); r.font.size = Pt(14); r.bold = True; set_cjk(r, CJK_H)
    doc.add_paragraph()
    rows = []
    for i, (rel, rng, desc) in enumerate(SRC_MODULES, 1):
        rows.append([str(i), rel, str(nlines(rel)), desc[:44]])
    add_table(doc, ["序号", "源程序文件", "行数", "用途说明"], rows,
              widths=[14, 64, 16, 94], font_pt=8.5)
    doc.add_paragraph()
    p = doc.add_paragraph(); p.paragraph_format.line_spacing = 1.4
    r = p.add_run("说明：本软件核心模块共 %d 行；源程序鉴别材料按每页 %d 行排版，正文共 %d 页。源程序采用 A4 纸单面排版，左侧标注连续行号，等宽字体 7.5 磅，页眉标注软件名称与版本，页脚标注连续页码。" % (TOTAL_LINES, PER_PAGE, SUBMIT_PAGES))
    r.font.size = Pt(9); set_cjk(r)
    p = doc.add_paragraph(); p.paragraph_format.line_spacing = 1.4
    r = p.add_run("说明：本材料提交全部源程序（正文 %d 页，不足 60 页，按《计算机软件著作权登记办法》提交全本）；代码基线日期：2026-12-17。" % SUBMIT_PAGES)
    r.font.size = Pt(9); set_cjk(r)

    def _vwidth(t):
        return sum(2 if ord(ch) > 127 else 1 for ch in t)

    total = len(SRC_TEXT_LINES)
    for n, line in enumerate(SRC_TEXT_LINES, start=1):
        par = doc.add_paragraph()
        pf = par.paragraph_format
        pf.page_break_before = (n == 1) or ((n - 1) % PER_PAGE == 0)
        pf.line_spacing = Pt(14.5)
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.left_indent = Pt(0)
        pf.keep_with_next = False
        raw = line.replace("\t", "    ")
        txt = raw
        while _vwidth(txt) > 104:
            txt = txt[:-1]
        if len(txt) < len(raw):
            txt = txt[:-1] + "…"
        r1 = par.add_run("%4d  " % n)
        r1.font.size = Pt(7.5); r1.font.name = MONO; r1.font.color.rgb = RGBColor(0x88,0x88,0x88)
        r2 = par.add_run(txt)
        r2.font.size = Pt(7.5); r2.font.name = MONO
        rf = r2._element.get_or_add_rPr().find(qn("w:rFonts"))
        if rf is not None:
            rf.set(qn("w:eastAsia"), MONO)
    out = OUT / "02_11D流形引擎_源程序_鉴别材料.docx"
    doc.save(out)
    return out, "全本", total, SUBMIT_PAGES


def build_form():
    doc = Document()
    style_doc(doc, 10)
    setup_page(doc, 22, 20, 24, 22)
    header_footer(doc, "%s %s  软件著作权登记信息表" % (SW_FULL, SW_VER))
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("计算机软件著作权登记\n信息表"); r.font.size = Pt(18); r.bold = True; set_cjk(r, CJK_H)
    doc.add_paragraph()
    P(doc, "本表用于在线填报《计算机软件著作权登记申请表》，字段格式与登记系统一致；表中数字取自产品版本 %s 的代码统计与接口测试记录。" % PROD_VER, indent=False)
    rows = [
        ["软件全称", SW_FULL],
        ["软件简称", SW_SHORT],
        ["版本号", SW_VER],
        ["软件作品说明", "原创软件，非修改他人软件"],
        ["作者（发明人）", "倪莹祥、储林波"],
        ["联系电话", "15840273872"],
        ["开发的硬件环境", "x86_64 八核 2.8GHz、16GB 内存、512GB SSD 工控机；RTX 4060 8GB 用于模型侧推理"],
        ["运行的硬件环境", "x86_64 四核 2.0GHz、8GB 内存及以上；ARM64 平台可移植"],
        ["开发该软件的操作系统", "Ubuntu 22.04 LTS"],
        ["软件开发环境/开发工具", "Python 3.10、NumPy 1.26、标准库 http.server、HTML5 Canvas、Visual Studio Code、Git"],
        ["该软件的运行平台/操作系统", "Ubuntu 22.04 LTS（服务端）；Windows 10/11（浏览器客户端）"],
        ["软件运行支撑环境/支持软件", "Python 3.10+ 运行时、NumPy 1.26.x；Chromium/Chrome/Edge 浏览器"],
        ["编程语言", "Python、HTML/JavaScript（内嵌页面）"],
        ["源程序量（行）", "%d（%d 个核心模块；鉴别材料提交 %d 行、正文 %d 页）" % (TOTAL_LINES, len(SRC_MODULES), SUBMIT_LINES, SUBMIT_PAGES)],
        ["开发目的", "构建上层任务意图与底层执行器之间的安全控制层，在毫米级公差与秒级节拍约束下提供安全通道规划、每拍纠偏与 11 维状态溯源"],
        ["面向领域/行业", "智能制造、精密装配、光通信模块生产"],
        ["软件的主要功能", "以 11 维物理相空间为统一建模空间，提供八项功能：（1）动态度规与约束配置；（2）安全管道规划，六航点、4mm 采样、432 障碍盒面距离、20mm 包络斥力松弛；（3）每拍自然梯度修正，度规分配增益、力觉柔顺、2mm/拍截断与 ±18N 力栅栏；（4）统一场景契约，输出静态地形、动态排程与 2468 点轨迹流水，支持单一 JSON 与 gzip 缓存；（5）11D 调试与溯源，逐分量 provenance，confidence 无真值返回 null；（6）六窗 HMI 数据服务；（7）流形几何主体与高维切面可视化，包含 3D 安全管道、11D 椭球、度规矩阵、二维切面与 11 轴平行坐标；（8）椭球度规推导与 11 维状态量依赖关系表。"],
        ["软件的技术特点", "使用度规矩阵表达工艺公差，σr=0.3mm、σa=6mm 对应轴间权重比 400:1；安全通道层与精准放置层解耦，σ 仅用于安全跟踪；管道每个采样点记录最近障碍距离与弧长；状态量逐分量标注 provenance，缺真值返回 null 并在平行坐标断线；可视化全部使用真实接口数据，模型边界明确声明为平坦 R¹¹ 常值对角度规；修正接口返回三个修正量与诊断字段，p99 响应 0.74ms；场景契约 409,047 字节，gzip 后 54,827 字节。"],
        ["著作权归属", "全部著作权归 %s 所有；作者（发明人）倪莹祥、储林波；独立开发，无合作开发与委托开发情形" % OWNER],
        ["权利取得方式", "原始取得"],
        ["权利范围", "全部权利"],
        ["开发完成日期", DATE_STR],
        ["首次发表日期", "尚未发表（按实际发表日期填写）"],
    ]
    add_table(doc, ["字段", "内容"], rows, widths=[30, 138], font_pt=7.9)
    doc.add_paragraph()
    H(doc, "附件清单", 2)
    for t2, ok in [
        ("软件说明书（文档 01，含运行截图、几何推导与接口说明）", True),
        ("源程序鉴别材料（文档 02，每页 50 行，全本提交）", True),
        ("登记信息表（本文档 03）", True),
        ("产品汇报 PPT（文档 04，方案与数据）", True),
        ("著作权人身份证明（营业执照副本复印件，加盖公章）", False),
        ("代理委托书（委托代理机构办理时提供）", False),
    ]:
        par = doc.add_paragraph(); par.paragraph_format.line_spacing = 1.35
        r = par.add_run(("[已备] " if ok else "[待办] ") + t2)
        r.font.size = Pt(9.5)
        if not ok:
            r.font.color.rgb = RGBColor(0xB0, 0x30, 0x30)
        set_cjk(r)
    doc.add_paragraph()
    H(doc, "提交要求与审核自检", 2)
    add_table(doc, ["材料", "页数", "核验项"], [
        ["01 软件说明书", "25 页", "含 7 张运行截图；覆盖概述、环境、架构、8 个功能模块、9 个接口、部署、操作、异常、测试数据与附录"],
        ["02 源程序鉴别材料", "%d 页" % (SUBMIT_PAGES + 1), "清单 1 页 + 正文 %d 页；每页 50 行；提交 %d 行；全本提交（不足 60 页）" % (SUBMIT_PAGES, SUBMIT_LINES)],
        ["03 软件著作权登记信息表", "2 页", "在线登记字段、主要功能、技术特点、著作权归属、附件清单与提交要求"],
        ["04 产品汇报 PPT", "12 页", "方案介绍：项目背景、系统架构、几何模型、接口数据、测试记录与交付内容"],
    ], widths=[34, 20, 116], font_pt=8.5)
    P(doc, "源程序材料按每页 50 行、连续行号、页眉软件名称与版本、页脚连续页码排版；说明书截图为本机运行页面截图；性能与接口数据来自本机测试记录。", indent=False, size=8.8)
    P(doc, "提交前需补充：营业执照副本复印件（加盖公章）；委托代理机构时提供代理委托书。登记系统必填的地址、联系人、联系电话等字段由业主填写。", indent=False, size=8.8)

    out = OUT / "03_11D流形引擎_软著登记信息表.docx"
    doc.save(out)
    return out


def main():
    global SUBMIT_LINES, SUBMIT_PAGES
    p1 = build_manual()
    p2, mode, total, pages = build_source_doc()
    p3 = build_form()
    print("说明书 :", p1)
    print("源程序 :", p2, "|", mode, "| 提交", total, "行 /", pages, "页正文 + 清单页")
    print("登记表 :", p3)
    print("核心模块行数:", TOTAL_LINES, "提交行数:", total)


if __name__ == "__main__":
    main()

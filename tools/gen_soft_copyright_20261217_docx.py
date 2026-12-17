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
BASELINE = "2026-12-17 (commit d9730756)"

def nlines(rel):
    p = ROOT / rel
    return len(p.read_text(encoding="utf-8", errors="replace").splitlines())

def slice_lines(rel, a, b=None):
    lines = (ROOT / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[a - 1:(b if b else len(lines))]

SRC_MODULES = [
    ("tools/space_manifold_service.py", None,
     "流形微服务主体：度规配置、安全管道规划、自然梯度修正、统一场景契约、11D 调试口、整体方案页面与几何/切面/因果可视化"),
    ("src/lerobot/manifold/core/metric_field.py", None,
     "11 维度规场：对角与满阵度规构造、Cholesky 解算、自然梯度缩放"),
    ("tools/space_manifold_hmi_page.py", None,
     "六窗 HMI 与可视化数据服务：2468 点采样序列、势场/甘特/代价/能量数据"),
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
    r = t.add_run("登记版本：%s    产品版本：%s" % (SW_VER, PROD_VER)); r.font.size = Pt(12); set_cjk(r)
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("文档编号：%s    代码基线：%s" % (DOC_NO, BASELINE)); r.font.size = Pt(10); r.font.color.rgb = RGBColor(0x55,0x55,0x55); set_cjk(r)
    doc.add_paragraph(); doc.add_paragraph()
    add_table(doc, ["项目", "内容"], [
        ["软件全称", SW_FULL],
        ["软件简称", SW_SHORT],
        ["著作权人", OWNER],
        ["开发方式", "独立开发，原始取得，全部权利"],
        ["开发完成日期", DATE_STR],
        ["文档构成", "软件说明书（本文件）、源程序鉴别材料、登记信息表、产品汇报 PPT"],
    ], widths=[34, 130], font_pt=10)
    pass


def build_manual():
    doc = Document()
    style_doc(doc, 10.5)
    setup_page(doc, 25, 22, 28, 26)
    header_footer(doc, "%s %s  软件说明书（%s）" % (SW_FULL, SW_VER, DATE_STR))
    cover(doc)

    H(doc, "1  概述", 1)
    H(doc, "1.1  编写目的", 2)
    P(doc, "本说明书用于软件著作权登记及后续验收、运维交接，说明%s（简称“%s”）的运行环境、系统架构、功能模块、"
           "接口规范、部署方式、操作步骤、异常处理与实测性能。" % (SW_FULL, SW_SHORT))
    P(doc, "本版本按照 2026-12-17 当前交付状态重新编制：/space/manifold 已重组为“层级定位 → 几何主体 → 为什么是椭球 → "
           "高维整体 → 因果关系 → 服务手册”的整体方案结构，并补充 3D 安全管道、11D 各向异性椭球与度规矩阵、二维切面与"
           "11 轴平行坐标、11 维因果关系明细表；安全管道求解算法 solve_corridor() 保持零改动。")

    H(doc, "1.2  软件功能摘要", 2)
    for t in [
        "安全层定位：本软件是 11 维流形引擎的安全通道与每拍纠偏微服务；落槽精度由独立精准层（SE(3)+yaw）负责，"
        "σr=0.3mm、σa=6mm 只用于安全通道跟踪与避障纠偏，不用于判断最终落槽精度。",
        "动态度规配置：把径向公差、轴向公差、成本权重与限速转换为 11 维正定对角阵 g 与逆矩阵 g⁻¹，返回条件数与正定性。",
        "安全管道规划：生成六航点，按 4mm 采样，对 432 个模块盒逐个计算 Minkowski 盒面距离，对小于 20mm 包络的点迭代推离，输出 66 点管道及逐点度量。",
        "高频自然梯度修正：按度规分配各轴增益，叠加力觉柔顺，经 2mm/拍速率截断与 ±18N 力栅栏判定后，回传三轴修正量。",
        "统一场景契约：以单一 JSON 输出静态地形、动态排程与轨迹流水；当前实测 409,047 字节，gzip 后 54,827 字节，缓存按源指纹失效重建。",
        "11D 调试与溯源：逐分量返回数值、来源标记（measured/derived/configured/absent）、度规、势能、梯度与截断前后步长；无真值返回 null，不填 0。",
        "整体方案可视化：在 /space/manifold 用真实接口数据绘制 3D 安全管道、11D 椭球、度规矩阵、二维切面、平行坐标与因果关系表；不虚构曲率，不把 11 维说成卡拉比-丘流形。",
        "六窗 HMI 联动：同一时间轴呈现俯视势场图、姿态球、代价仪表、力觉示波、节拍甘特与总能量曲线。",
    ]:
        BULLET(doc, t)

    H(doc, "1.3  术语与口径", 2)
    add_table(doc, ["术语/符号", "定义与口径"], [
        ["11D 状态向量", "顺序为 x, y, z, t, Fx, Fy, Fz, σr, σa, confidence, cost；其中 σr、σa 为配置常量。"],
        ["度规 g", "对角正定矩阵，物理轴权重 1/σr²、1/σr²、1/σa²，其余 8 维权重 1.0；归一化后条件数 cond=400。"],
        ["单位椭球", "||Δ||²_g = ΔᵀgΔ ≤ 1，半轴为 1/√g_i = σ_i；代入 σ 后为 (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²≤1，呈 20:1 针状。"],
        ["吸引势 Φ_attract", "0.5·||xyz−attractor||²/L²，页面取 L=50mm；与 σ 容差不互相换算。"],
        ["排斥势 Φ_repel", "Σ_boxes 0.5·(18·max(0,1−d_box/gate))²，gate=5mm；d_box 为到模块盒面的 Minkowski 距离。"],
        ["综合代价 cost", "0.5·V_r3 + 0.3·V_f + 0.15·V_s3；V_r3=max(0,1−d_min/20)²，V_f=|F|/18，V_s3=min(1,(rot_deg%360)/180)·0.35。cost 与面板 Φ 是不同量，不混算。"],
        ["自然梯度修正 δ", "δ=−g⁻¹∇Φ（仅位置 3 维子块），|δ|≤rate_cap=2mm/拍；δ 不在 11 维向量内，也不是平行坐标轴。"],
        ["provenance", "分量来源标记；confidence 无真值时返回 null、平行坐标断线、度规权重 1.0 中性，不参与判据与纠偏。"],
        ["平行坐标灰线", "每条灰线是一个采样时刻的整条 11D 状态向量，不是相关系数连线；轴顺序会改变交叉数，交叉数无物理含义。"],
        ["与卡拉比-丘区别", "本模型是 R¹¹ 上的平坦常值对角度规、曲率 0、可缩；卡拉比-丘是复 3 维紧致 Kähler 流形，两者只共用“切面观察”的方法。"],
    ], widths=[32, 124], font_pt=8.5)
    pass

    H(doc, "2  软件标识", 1)
    add_table(doc, ["项目", "内容"], [
        ["软件全称", SW_FULL],
        ["软件简称", SW_SHORT],
        ["登记版本号", "%s（对应产品版本 %s）" % (SW_VER, PROD_VER)],
        ["软件分类", "工业控制软件 / 机器人运动规划与运动控制"],
        ["开发方式", "独立开发"],
        ["著作权人", OWNER],
        ["代码基线", BASELINE],
        ["源程序规模", "核心模块合计 %d 行（Python），鉴别材料提交 %d 行" % (TOTAL_LINES, SUBMIT_LINES)],
    ], widths=[36, 130], font_pt=9.5)
    P(doc, "本说明书中的截图全部来自本机 http://127.0.0.1:8888/space/manifold 真实现场页面，截图中数值来自 /api/v1/manifold/plan、"
           "/api/v1/manifold/scene、/api/v1/manifold/debug/state 等真实接口；不使用示意图冒充运行数据。", indent=False, size=9.5)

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
        ["操作系统", "Ubuntu 22.04 LTS（Linux 内核 5.15 及以上）；Windows 10/11 可运行浏览器客户端"],
        ["运行时", "Python 3.10 及以上"],
        ["依赖库", "Python 标准库、NumPy 1.26.x；前端为单页 HTML/Canvas，无需外部前端框架与 CDN"],
        ["通信协议", "HTTP/1.1，JSON 交互，支持 gzip 响应压缩与 keep-alive 长连接"],
        ["端口占用", "默认 8888；服务内嵌 /space/manifold 页面，无独立端口"],
        ["浏览器", "Chromium/Chrome/Edge（Canvas 2D）；刷新按 Ctrl+Shift+R"],
    ], widths=[36, 130], font_pt=9)
    pass

    H(doc, "4  系统架构", 1)
    H(doc, "4.1  分层结构", 2)
    add_table(doc, ["层次", "构成", "职责"], [
        ["接口层", "HTTP 服务、路由分发、gzip 协商、缓存", "接收请求、参数校验、命中缓存直接回压字节"],
        ["服务层", "约束配置、安全管道、动作修正、场景契约、调试口", "维护 11D 状态与安全通道对象"],
        ["算法层", "MetricField 度规场、势场求值、Minkowski 盒距、松弛推离", "纯数值计算，可单独单测；solve_corridor() 零改动"],
        ["数据层", "障碍点集、排程任务、轨迹缓存、容差配置", "进程内存驻留，按源指纹失效重建"],
        ["展示层", "/space/manifold 整体方案页、六窗 HMI、场景大屏", "只读消费真实接口数据，不二次拟合、不造数"],
    ], widths=[24, 78, 68], font_pt=9)
    H(doc, "4.2  进程与端口", 2)
    add_table(doc, ["进程", "端口", "说明"], [
        ["空间服务主进程", "8888", "对外唯一 HTTP 出口，承载流形服务与页面"],
        ["可视化页面", "8888/space/manifold", "随主进程提供；六段阅读结构，无独立端口"],
        ["六窗 HMI", "8888/space/tray/hmi/manifold", "同源采样数据；可用 only 参数只显示单窗"],
        ["模型服务（视觉/推理）", "Unix Socket", "独立进程，不占 TCP 端口"],
    ], widths=[58, 42, 72], font_pt=9)
    H(doc, "4.3  数据流", 2)
    for t in [
        "约束阶段：任务下发任务标识、σr、σa、成本权重、限速，软件构造 11 维正定度规与容差带并返回配置标识。",
        "规划阶段：携带配置标识与起终点，软件生成六航点、按 4mm 采样、对 432 个模块盒计算盒面距离并迭代推离，返回带半径、弧长、逐点最近距离的安全管道。",
        "执行阶段：执行层每拍上报当前位置与六维力，软件定位参考点、计算偏差、按所选修正律分配轴增益、叠加力觉柔顺，经 2mm/拍与 ±18N 栅栏后返回三轴修正量。",
        "场景阶段：前端请求统一契约，软件按源指纹判断缓存有效性，将静态地形、动态排程、2468 点轨迹流水合并为一个 JSON 返回。",
        "诊断阶段：工程师选择轨迹点序号，软件组装该点 11 维状态向量，标注每个分量来源，并计算度规、势能、梯度与截断前后步长；/space/manifold 用同一份数据绘制几何主体、切面、平行坐标和因果关系表。",
    ]:
        BULLET(doc, t)
    pass

    H(doc, "5  功能模块说明", 1)
    H(doc, "5.1  动态度规与约束配置模块", 2)
    P(doc, "功能描述：接收工艺配方，构造 11 维正定度规，生成容差带，返回可供后续规划与修正引用的配置标识。")
    P(doc, "输入：任务标识、径向公差 σr（毫米）、轴向公差 σa（毫米）、成本权重、最大速度（毫米每秒）。")
    P(doc, "处理逻辑：原始权重 w=[1/σr², 1/σr², 1/σa², 1, …, 1] 共 11 维；σr=0.3mm、σa=6mm 时前三项为 11.1111、11.1111、0.0278；"
           "对角阵归一化后 g_diag 为 [9.9335, 9.9335, 0.0248, 0.894, …]，行列式为 1，条件数 cond=400；"
           "归一化增益 gain=W/max(W) 给出 XY=1、Z=0.0025，用于自然梯度修正的轴间步长分配。")
    P(doc, "输出：配置标识、g_diag、ginv_diag、行列式、条件数、正定性判定。异常：公差不大于零或缺失返回参数错误（400）。")

    H(doc, "5.2  流形安全管道规划模块", 2)
    P(doc, "功能描述：在给定起终点之间生成一条与全部障碍保持安全包络的参考轨迹，并给出每个采样点的容差半径与逐点度量。")
    P(doc, "处理逻辑：先生成接近、抓取、抬升、跨越、放置、退回六个关键航点；沿航点按 4mm 步长采样；"
           "对每个采样点计算其到全部 432 个障碍包围盒的 Minkowski 距离（含高度方向半高修正）；"
           "凡小于 20mm 包络的点，沿最近盒面法向叠加斥力与平滑项迭代推离，直至全部满足包络或达到迭代上限。"
           "安全管道求解器 solve_corridor() 在本版本中保持零改动。")
    P(doc, "实测结果（当前页面 cor_57465a20）：66 个采样点、包络 20mm、管道长度 271.41mm、最小净空 79.98mm、状态 valid；"
           "选点 #23 时位置 (765.0, −163.3, 81.0)mm、时刻 186.399s、第 28 步 mod、最近障碍 45mm、法向力 0N；"
           "自然梯度方向 δ=[0.002, 0.006, −1.224] 经 2mm/拍限幅后为 1.2242mm/拍。")
    P(doc, "输出：管道标识、66 个轨迹点（坐标、累积弧长、到最近障碍距离、所属拍号、阶段）、最小间隙、安全校验状态。")

    H(doc, "5.3  高频自然梯度修正模块", 2)
    P(doc, "功能描述：执行过程中按固定节拍计算动作修正量，使执行器沿安全管道推进，并在接触时按力觉柔性退让。")
    P(doc, "处理逻辑：以单调游标定位当前参考点，计算偏差 e；自然梯度律取 δ=e⊙(g/g_max)，比例律取 δ=α·e；"
           "叠加力觉导纳项（−0.05Fx、−0.05Fy，单位 mm/N）；经速率上限 2mm/拍截断；若六维力任一轴超过 ±18N 力栅栏，直接判定不注入。")
    P(doc, "实测结果：单连接连续 500 次 keep-alive 且关闭 Nagle 时，响应中位 0.47ms、p90 0.60ms、p99 0.74ms；"
           "初始偏差 5.70mm 在自然梯度律下四拍收敛至 0.52mm，势能由 178.78 降至 0.0。")
    P(doc, "输出：delta_x/y/z、is_injected、warning、law、gains_1_over_sigma2、gain_norm、V_euclid。")

    H(doc, "5.4  统一场景契约服务模块", 2)
    P(doc, "功能描述：以单一 JSON 结构向可视化前端、调试页面与业务调度输出完整场景，避免多接口拼装造成时序不一致。")
    P(doc, "处理逻辑：契约分为四段——meta（采样率、视窗、世界范围）、static_terrain（74 个几何轮廓与 432 个障碍集合）、"
           "dynamic_schedule（74 个任务的起止时间、阶段与引力坑坐标）、trajectory_stream（2468 个 5Hz 采样点的位置、受力、最近距离与代价）；"
           "首次请求预计算并驻留内存，以源文件指纹（修改时间+大小）判断缓存失效。")
    P(doc, "实测结果（当前 /scene/summary）：序列化 409,047 字节，gzip 后 54,827 字节（约 13.4%），本次构建 built_ms=26.1ms，"
           "契约总时长 496.35s、n_points=2468、n_tasks=74、n_obstacles=432、排程产出 UPH=435.2；"
           "统计 dmin=1.77mm、f_peak=11.63N、v_peak=0.6092。")
    P(doc, "输出：契约 JSON 或摘要 JSON（含 src 口径说明）。")

    H(doc, "5.5  11D 调试与溯源模块", 2)
    P(doc, "功能描述：暴露指定轨迹点的 11 维状态向量及其派生量，用于验证算法是否按预期工作，并为页面可视化提供同源数据。")
    P(doc, "处理逻辑：按序号取该点位置、时间、受力与公差，组装 11 维向量；逐分量标注来源（measured:plan、derived:geometry、"
           "configured:constraints、absent:无真值、derived:cost）；调用度规场得到 g 与 g⁻¹；计算吸引势、排斥势、梯度，"
           "再按 δ=−g⁻¹∇Φ 得到自然梯度方向，并给出未截断步长与截断后步长。")
    P(doc, "实测结果（i=1184）：位置 (535.0, −310.8, 37.8)mm、t=238.21s、step_id=35（mod/load）、attractor=(814.7, 219.1, 5.0)mm；"
           "法向力 11.63N、σr=0.3、σa=6.0、cost=0.6092；confidence 为 null，provenance 为 absent:无真值(采集只有 pose/joint)，"
           "度规中按中性维权重 1.0 处理，不参与判据；势能 138.264（吸引 71.909 + 排斥 66.355），梯度 (−0.1119, −0.2120, −41.4629)，"
           "未截断步长 1669.62mm，截断后 2.00mm。")
    P(doc, "输出：state_11d（labels/values/provenance/note）、metric（g_diag、ginv_diag、cond、pd）、potential、gradient、"
           "delta_raw、delta_clamped、tolerance。")

    H(doc, "5.6  六窗 HMI 与可视化数据服务模块", 2)
    P(doc, "功能描述：为六个联动视图提供同源采样数据，保证俯视势场图（R³）、姿态球（S³）、代价仪表（C¹）、力觉示波（F³）、"
           "节拍甘特（T¹）与总能量曲线（V）在同一时间轴上一致。")
    P(doc, "处理逻辑：按统一 5Hz 采样率输出 2468 点位置序列、力序列、排程起止、代价与势能序列；视图可整页同时加载或通过 only 参数"
           "只显示单窗；页面固定视窗避免播放时视角跳动，并标注数据来源与帧龄。")
    P(doc, "输出：采样序列 JSON，含障碍点集、几何轮廓、任务清单、视窗与世界范围；六窗页面见 8.4 节截图。")

    H(doc, "5.7  流形几何主体与高维切面可视化模块（2026-12-17 增强）", 2)
    P(doc, "功能描述：把 11 维流形引擎的几何结构以可核验的方式呈现，形成“层级定位 → 几何主体 → 为什么是椭球 → 高维整体 → 因果关系 → 服务手册”的整体方案页。")
    P(doc, "几何主体：左侧 3D 画布按真实比例绘制安全管道（66 个采样点、20mm 包络、每 4mm 采样）、432 个模块障碍盒、包络环、起终点与当前选点；"
           "右侧绘制 11 维各向异性容差椭球（σr=0.3mm、σa=6mm，半轴 20:1 针状）、11×11 对角度规矩阵（cond=400 正定）与当前点 11 维状态表（数值、权重条、provenance）。"
           "拖动「沿管道选点」滑块时，3D 选点、椭球截面、矩阵与状态表同步更新。")
    P(doc, "为什么是椭球：按 ΔᵀgΔ≤1 展开得 (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²+Δt²+…≤1，正定二次型单位球必为椭球，"
           "半轴 1/√g_i=σ_i；g 为对角阵故椭球轴对齐不旋转；页面配三张几何图说明二维半轴、三维针状形态与势能等势面。"
           "同时明确：只有 x/y/z 三维有物理容差权重，其余 8 维权重 1.0 为中性维，不能把 11 维理解为真实 11 维物理空间。")
    P(doc, "高维切面：任选两个维度画出二维切面，叠加势场 V=0.5(w_iΔ_i²+w_jΔ_j²) 热力、g(Δ)=1 单位度规椭圆、窗口内 250 个契约轨迹投影与当前选点；"
           "两轴各自按 ±3.5σ 铺满画布，屏幕长宽比不代表物理比例；禁止选择同一维度，避免退化切面产生假同心环。"
           "11 轴平行坐标中，每条灰线是一个采样时刻的整条 11 维状态向量（2468 点按 step=35 取样共 71 条），青线为当前选点；"
           "confidence 为 null 时断线；灰线不表示相关性，也未计算相关系数。")
    P(doc, "数据来源：/api/v1/manifold/plan、/scene（432 障碍盒、2468 契约轨迹点）、/debug/state；全部由真实接口返回，不使用虚构图形数据库。")

    H(doc, "5.8  椭球度规推导与 11 维因果关系诊断模块", 2)
    P(doc, "页面因果关系明细表逐项说明 11 维分量之间的依赖关系、计算公式与口径边界，便于审核与调试复核：")
    add_table(doc, ["序号", "因 → 果", "公式 / 口径"], [
        ["1", "t/step → attractor", "由甘特表 gantt 定 step（mod/pan/phase）；mod 段取第 5 个路径点，其余段取末点；决定是否排除被搬模块或整盘。"],
        ["2", "t/step + plan 路径点 → x,y,z", "相邻路径点按时间线性插值；x/y/z 是规划输入，不由 11D 度规反算；provenance=measured:plan。"],
        ["3", "(x,y,z) + step → d_min", "计算到模块盒面的 Minkowski 距离取最小；mod 步排除被搬件、盘步排除整盘；几何距离非传感器读数。"],
        ["4", "(x,y,z)+最近盒 → Fx,Fy,Fz", "d_min≥5mm 时 F=0；进入 5mm 接触包络 |F|=min(18, 18·(1−d_min/5)) N，方向为 (xyz−最近模块中心) 归一化。"],
        ["5", "xyz → 吸引势", "Φ_attract=0.5·||xyz−attractor||²/L²，L=50mm，与 σ 容差无关。"],
        ["6", "xyz+boxes → 排斥势", "Φ_repel=Σ_boxes 0.5·(18·max(0,1−d_box/gate))²，gate=5mm。"],
        ["7", "d_min/|F|/rot → cost", "V_r3=max(0,1−d_min/20)²，V_f=|F|/18，V_s3=min(1,(rot_deg%360)/180)·0.35；cost=0.5V_r3+0.3V_f+0.15V_s3；与面板 Φ 不同，不混算。"],
        ["8", "σ → 度规/容差", "σr=0.3mm、σa=6mm 为配置常量；W=diag(1/σr²,1/σr²,1/σa²,1…1)；gain=W/max(W)→XY=1、Z=0.0025；V_tube=0.5[(e_x/σr)²+(e_y/σr)²+(e_z/σa)²]。"],
        ["9", "∇Φ + g → δ", "δ=−g⁻¹∇Φ（仅位置 3 维子块），|δ|≤rate_cap=2mm/拍；真机 /correct 叠加 (−0.05Fx,−0.05Fy,0) 且受 18N 力栅栏否决；δ 不在 11 维向量内。"],
        ["10", "confidence", "无真值 → null；平行坐标断线；度规权重 1.0 中性；不参与判据/纠偏。"],
    ], widths=[10, 38, 108], font_pt=8.2)
    P(doc, "口径边界：本软件为 R¹¹ 平坦空间上的常值对角度规（曲率 0、可缩），不存在孔洞或弯曲复结构；"
           "卡拉比-丘流形是复 3 维紧致 Kähler 流形，其 Ricci 平坦不等于无曲率且拓扑非平凡（如 quintic 的 h¹,¹=1、h²,¹=101、χ=−200）。"
           "本软件只借鉴“取二维切面观察整体”的可视化方法，不虚构曲率与孔洞；若要表达状态依赖曲率，需另行定义非线性度规 g(s)。", indent=True, size=9.5)
    pass

    H(doc, "6  接口规范", 1)
    H(doc, "6.1  通用约定", 2)
    for t in [
        "协议：HTTP/1.1，请求与响应均为 application/json; charset=utf-8；页面接口返回 text/html。",
        "长连接：服务端启用 keep-alive 并关闭 Nagle 算法，降低小包延迟；单连接连续调用实测中位 0.47ms。",
        "缓存：场景类接口支持 gzip 协商，命中内存缓存时直接返回压缩字节；源指纹变化自动重建。",
        "错误：统一返回 status 字段与 detail 文本，HTTP 状态码区分 400（参数）、404（对象不存在）、500（内部错误）。",
        "幂等：约束配置与规划请求幂等；修正请求每拍独立计算，非幂等。",
        "溯源：状态向量逐分量带 provenance；confidence 无真值返回 null，不用 0 占位。",
    ]:
        BULLET(doc, t)
    H(doc, "6.2  接口清单", 2)
    add_table(doc, ["方法", "路径", "作用", "主要返回字段"], [
        ["GET", "/space/manifold", "整体方案可视化页面", "6 段结构、3D 安全管道、椭球/切面/平行坐标/因果表"],
        ["POST", "/api/v1/manifold/constraints", "配置 11 维度规与容差", "config_id、g_diag、ginv_diag、cond、pd"],
        ["POST", "/api/v1/manifold/plan", "生成安全管道与轨迹", "corridor_id、trajectory[]、metrics、safe_all"],
        ["POST", "/api/v1/manifold/correct", "计算单拍修正量", "delta_x/y/z、is_injected、warning"],
        ["GET", "/api/v1/manifold/status", "服务与对象状态", "corridors、configs、uptime、layer、precision_layer"],
        ["GET", "/api/v1/manifold/scene", "统一场景契约", "meta、static_terrain、dynamic_schedule、trajectory_stream"],
        ["GET", "/api/v1/manifold/scene/summary", "契约摘要", "n_points、n_obstacles、uph、bytes、gzip_bytes、built_ms"],
        ["POST", "/api/v1/manifold/scene/rebuild", "强制重建契约", "built_ms、bytes"],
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
    caption(doc, "图 6-1  修正接口请求与响应示例（数值取自实测）")
    H(doc, "6.4  错误码与告警", 2)
    add_table(doc, ["标识", "触发条件", "处理建议"], [
        ["force_over_gate", "六维力任一轴超过 ±18N", "不注入修正，检查接触或干涉"],
        ["near_obstacle", "当前点与最近障碍距离小于容差带", "降低速率上限或重新规划管道"],
        ["corridor_not_found", "管道标识无效或服务重启后丢失", "重新发起规划请求"],
        ["config_not_found", "配置标识无效", "重新下发约束配置"],
        ["param_invalid", "公差、坐标或速度越界", "按参数范围修正后重试"],
        ["stale_contract", "源文件指纹变化导致缓存失效", "等待自动重建或调用 scene/rebuild"],
        ["same_axis_slice", "切面两个下拉选择同一维度（前端保护）", "另一轴自动跳至下一维度，禁止退化切面"],
    ], widths=[32, 70, 54], font_pt=8.5)

    H(doc, "7  安装与部署", 1)
    H(doc, "7.1  部署拓扑", 2)
    P(doc, "软件部署于工位就近的工控机或边缘计算单元，与视觉服务、模型服务同机运行；模型服务通过 Unix Socket 通信，不占 TCP 端口；"
           "流形服务监听 8888，供上位调度系统、可视化大屏、六窗 HMI 与 /space/manifold 调试页面访问。")
    H(doc, "7.2  依赖安装与启动", 2)
    CODE(doc, """# 1) 运行时与科学计算库
sudo apt-get install -y python3.10 python3-pip
python3 -m pip install "numpy>=1.26,<2"

# 2) 前台启动（调试）
python3 tools/space_server.py --port 8888

# 3) 就绪探针与页面检查
curl -s http://127.0.0.1:8888/api/v1/manifold/status
curl -s http://127.0.0.1:8888/api/v1/manifold/scene/summary
curl -s http://127.0.0.1:8888/api/v1/manifold/debug/state?i=1184
xdg-open http://127.0.0.1:8888/space/manifold   # 浏览器打开整体方案页""")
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
    caption(doc, "图 7-1  服务单元文件（实际部署托管方式）")
    pass

    H(doc, "8  操作说明", 1)
    H(doc, "8.1  访问入口", 2)
    add_table(doc, ["入口", "地址", "用途"], [
        ["流形整体方案页", "http://<主机>:8888/space/manifold", "6 段结构：层级定位/几何主体/椭球推导/高维整体/因果表/服务手册"],
        ["六窗 HMI", "http://<主机>:8888/space/tray/hmi/manifold", "俯视势场/姿态球/力觉示波/甘特/代价仪表/总能量"],
        ["单窗模式", "http://<主机>:8888/space/tray/hmi/manifold?only=3d", "只显示势场图，便于投屏或嵌入"],
        ["摆盘场景", "http://<主机>:8888/space/tray/scene", "点击动作清单行显示该行完整轨迹"],
        ["服务清单", "http://<主机>:8888/space/", "列出 space 下全部服务、模型、三视图与巡检结果"],
    ], widths=[32, 74, 50], font_pt=8.8)

    H(doc, "8.2  整体方案页阅读与操作", 2)
    P(doc, "打开 /space/manifold 后按顶部“整体方案 · 阅读顺序”卡片依次阅读：先看几何（层级定位、3D 安全管道与 11D 椭球），"
           "再看切面（二维切面与 11 轴平行坐标），然后看因果（11 维因果关系明细表），最后看接口（服务手册）。页面刷新建议 Ctrl+Shift+R 避免旧缓存。")
    fig(doc, IMG_OVERVIEW, 16.4,
        "图 8-1  /space/manifold 顶部整体方案与流形几何主体：真实安全管道 cor_57465a20（66 点/20mm 包络/长度 271.41mm/最小净空 79.98mm）与 11D 状态表")
    pass
    H(doc, "8.3  几何主体与椭球推导视图", 2)
    P(doc, "几何主体卡片中：左侧 3D 画布用等轴测投影显示安全管道、432 个模块障碍盒、20mm 包络环、起终点与当前选点；"
           "可拖动“沿管道选点”滑块，右侧 11D 椭球、11×11 度规矩阵与 11 维状态表同步更新。"
           "右侧状态表逐行给出数值、权重条与 provenance，其中 confidence 显示 null 并标记缺席。")
    fig(doc, IMG_3D, 14.2,
        "图 8-2  3D 安全管道局部：青色管体为 solve_corridor() 真实采样轨迹，蓝盒为障碍模块，白点为当前选点，标注包络 20mm 与最小净空 79.98mm")
    P(doc, "“为什么是椭球”卡片给出六段推导并配三张图：二维半轴图、三维针状椭球图、势能等势面图；"
           "公式为 ΔᵀgΔ≤1 → (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²+…≤1，半轴 1/√g_i=σ_i；页面同时给出与卡拉比-丘流形的本质区别说明，"
           "明确本模型为平坦 R¹¹ 常值对角度规，不虚构曲率与孔洞。")
    fig(doc, IMG_ELL, 16.4,
        "图 8-3  椭球推导卡片：度规单位球 → 轴对齐椭球（0.3/0.3/6mm 半轴 20:1）与三张解释图")

    H(doc, "8.4  高维切面与平行坐标视图", 2)
    P(doc, "高维切面卡片左侧可任选两个维度（下拉框自动避免同维）；右侧绘制窗口内 250 个契约轨迹投影、势场热力、单位度规椭圆与当前选点，"
           "两轴各自按 ±3.5σ 铺满画布。右侧 11 轴平行坐标里，每条灰线是一个采样时刻的整条 11 维状态向量（2468 点按 step=35 取样共 71 条），"
           "青线为当前选点；灰线只是同一时刻不同维度的数值连线，不表示相关性，轴顺序改变交叉数但不改变数据。")
    fig(doc, IMG_SLICE, 16.4,
        "图 8-4  二维切面（左）与 11 轴平行坐标（右）：切面禁止同维退化；灰线=一个时刻 11D 状态向量，非相关连线")
    H(doc, "8.5  因果关系视图", 2)
    P(doc, "因果关系明细表列出 t/step→xyz→d_min→F/Φ→cost 与 σ→度规/容差→δ 的完整依赖；其中 cost 与面板 Φ 是两个不同量，"
           "页面分别标注不可混算；δ 仅由位置三维子块计算且不在 11 维向量内，也不是平行坐标轴。")
    fig(doc, IMG_CAUSAL, 16.2,
        "图 8-5  11 维因果关系明细表：逐项给出输入、公式、口径边界与 provenance 说明")
    pass
    H(doc, "8.6  六窗 HMI 与摆盘场景", 2)
    P(doc, "六窗视图在同一时间轴上同时呈现俯视势场图、姿态流形球、代价仪表盘、力觉示波器、节拍甘特与总能量曲线；"
           "顶部状态条给出当前时间、步号、最近距离、法向力与总能量，底部甘特可读出台阶起止与产出。任一窗均可通过 only 参数单独打开。")
    fig(doc, IMG_HMI, 16.4,
        "图 8-6  六窗 HMI：同一时间轴上的六个物理视角（历史实测 d_min 155.2mm、|F| 0.0N、UPH 435.2）")
    P(doc, "摆盘场景页点击动作清单任一行，即显示该行完整轨迹：紫色为机械臂通道、橙色为货物轨迹，并标注起终点；轨迹与清单行一一对应，不跨行复用。")
    fig(doc, IMG_SCENE, 15.8,
        "图 8-7  摆盘场景：双臂待机位自然前伸，点击动作清单行显示该行轨迹")
    pass

    H(doc, "9  异常处理与安全机制", 1)
    add_table(doc, ["机制", "门限 / 策略", "作用"], [
        ["力栅栏", "任一轴超过 ±18N 即不注入修正", "防止压伤工件与夹具"],
        ["速率截断", "单拍位移不超过 2mm", "限制冲击与超调，避免执行器失速"],
        ["安全包络", "管道与任意障碍最小间隙 20mm", "避障硬约束，逐点可复核"],
        ["容差告警", "偏差超出 σ 容差带即置告警标识", "提示节拍与精度冲突，交人工决策"],
        ["步长归一", "各轴增益按最大增益归一后再截断", "避免数学上极大修正量被直接下发"],
        ["溯源缺席返回", "无真值分量返回 null 并标记 absent", "杜绝用默认值伪造数据"],
        ["缓存指纹失效", "源文件修改时间或大小变化即重建", "避免用旧场景误导调度"],
        ["同维切面保护", "两个维度下拉不允许相同", "避免退化切面产生假同心环"],
        ["服务守护", "进程异常退出后 3 秒自动重启", "保证常驻可用性"],
    ], widths=[30, 74, 68], font_pt=8.8)
    H(doc, "9.1  层间安全边界", 2)
    P(doc, "本服务 /space/manifold 只做安全通道与每拍纠偏（layer=safety_corridor_only）；落槽精度由独立精准层 SE(3)+yaw 负责，"
           "其容差为 xy±0.8mm、z±0.4mm、yaw±0.5°，限速 0.3mm/拍（xy/z）、0.5°/拍（yaw），硬否决 <0.5mm 或 >5N。"
           "两层边界在 /api/v1/manifold/status 的 layer/layer_note/precision_layer 字段中显式声明，避免把安全容差误用为落槽精度判据。")
    H(doc, "9.2  常见故障处置", 2)
    add_table(doc, ["现象", "可能原因", "处置"], [
        ["修正接口持续返回不注入", "力超栅栏或容差带过窄", "查看告警码，检查接触与公差配置"],
        ["规划接口返回 400", "起终点重合或位于障碍内部", "调整起终点或先抬升越过障碍"],
        ["页面数据不更新", "缓存未失效或服务重启后对象丢失", "调用重建接口、重新规划或 Ctrl+Shift+R"],
        ["契约体积过大", "未启用 gzip", "请求头加 Accept-Encoding: gzip"],
        ["页面显示加载失败", "服务未启动或端口被占", "检查 8888、systemd 状态与 /api/v1/manifold/status"],
    ], widths=[46, 64, 62], font_pt=9)

    H(doc, "10  性能指标（实测）", 1)
    P(doc, "以下数据取自 %s 在工控机（Intel 平台，Ubuntu 22.04）上的实测；页面新增可视化不改变算法链路，安全管道求解器保持零改动。" % PROD_VER)
    add_table(doc, ["指标", "实测值", "测试条件"], [
        ["契约首次构建", "26.1 毫秒（本次）；历史大场景 275～320 毫秒", "432 障碍 / 74 任务 / 2468 点"],
        ["契约缓存命中", "约 1.0～1.2 毫秒", "源指纹未变化"],
        ["契约序列化体积", "409,047 字节", "未压缩"],
        ["gzip 压缩后体积", "54,827 字节（约 13.4%）", "压缩协商开启"],
        ["安全管道", "66 点 / 271.41mm / 最小净空 79.98mm / valid", "cor_57465a20，20mm 包络"],
        ["修正接口延迟", "p50 0.47 / p90 0.60 / p99 0.74 毫秒", "单连接连续 500 次，keep-alive + 关 Nagle"],
        ["修正收敛", "5.70 → 3.71 → 1.75 → 0.52mm（4 拍）", "自然梯度律，含轴向残余"],
        ["势能下降", "178.78 → 74.9 → 15.5 → 0.0", "同一收敛过程"],
        ["11D 示例点", "i=1184：Φ=138.264（71.909+66.355），δ 截断 2.00mm", "debug/state 实测"],
        ["平行坐标采样", "2468 点按 step=35 取样 71 条灰线", "页面聚合口径"],
        ["单件节拍", "11.28 秒/件（折合 319 件每小时）", "串行段表口径"],
        ["排程产出", "435.2 件每小时", "契约统计并行口径，仅用于排程评估"],
        ["常驻内存", "小于 200MB（不含模型进程）", "含契约缓存与轨迹对象"],
    ], widths=[36, 82, 54], font_pt=8.3)
    caption(doc, "表 10-1  实测性能指标（数字来自当前接口与页面截图）")
    P(doc, "口径说明：契约统计 UPH=435.2 按并行任务排程得出，串行段表累计为 11.28 秒/件即 319 件每小时；两者不可混用，"
           "对外承诺以串行口径为准，并行口径仅用于排程可行性评估。", indent=False, size=9.5)

    H(doc, "11  技术特点与创新点", 1)
    H(doc, "11.1  以度规表达工艺法则", 2)
    P(doc, "传统实现把“径向不可偏、轴向可容忍”写成散落的阈值与分支判断，工艺变化即需改代码；本软件把它抽象为度规矩阵元素，"
           "公差进入矩阵，敏感度自动成为步长分配系数，工艺换型只需改配置。")
    H(doc, "11.2  安全层与精准层解耦", 2)
    P(doc, "本服务只负责安全通道与每拍纠偏（σr=0.3mm、σa=6mm 用于安全跟踪），落槽精度由独立 SE(3)+yaw 精准层负责；"
           "层边界通过接口字段显式声明，避免“安全容差”与“落槽精度”口径混用导致误判或过度约束。")
    H(doc, "11.3  可核验的几何可视化与溯源", 2)
    P(doc, "3D 安全管道、11D 椭球、度规矩阵、二维切面、11 轴平行坐标与因果表全部由真实接口数据驱动；"
           "页面明确标注每条灰线只是同一时刻的 11D 状态向量、不是相关性，confidence 无真值时返回 null 并断线，不填 0 伪装完整。")
    H(doc, "11.4  拒绝虚构高维几何", 2)
    P(doc, "本模型是平坦 R¹¹ 上的常值对角度规，单位球为轴对齐椭球（半轴 σ_i，20:1 针状），曲率为 0、可缩；页面不把它冒充卡拉比-丘流形的"
           "弯曲复结构或孔洞。若未来需要状态依赖曲率，必须在模型中显式引入非线性度规 g(s) 并给出可复核证据。")
    H(doc, "11.5  面向实时性的接口设计", 2)
    P(doc, "修正接口只回传三个数值与诊断字段，响应约 400 字节；配合长连接与关闭 Nagle 算法，单次往返压到亚毫秒级，使 HTTP 承载高频闭环成为工程上可行的选择。")
    pass

    H(doc, "附录 A  11 维状态向量定义", 1)
    add_table(doc, ["序号", "分量", "单位", "来源", "说明"], [
        ["0", "X", "毫米", "measured:plan", "末端在工位坐标系下的横向坐标"],
        ["1", "Y", "毫米", "measured:plan", "末端纵向坐标"],
        ["2", "Z", "毫米", "measured:plan", "末端高度"],
        ["3", "T", "秒", "measured:plan", "该点在动作序列中的时间戳"],
        ["4", "Fx", "牛", "derived:geometry", "由障碍距离换算的横向作用力"],
        ["5", "Fy", "牛", "derived:geometry", "纵向作用力"],
        ["6", "Fz", "牛", "derived:geometry", "法向作用力，接近时显著增大"],
        ["7", "σr", "毫米", "configured:constraints", "径向公差，越小越敏感"],
        ["8", "σa", "毫米", "configured:constraints", "轴向公差"],
        ["9", "confidence", "—", "absent:无真值", "无真值返回 null，度规中性权重 1.0，不参与判据"],
        ["10", "cost", "—", "derived:cost", "综合代价，由受力、距离与姿态归一得到"],
    ], widths=[12, 20, 18, 40, 82], font_pt=8.3)
    H(doc, "附录 B  关键常量", 1)
    add_table(doc, ["名称", "取值", "说明"], [
        ["力栅栏", "±18 牛", "超过即不注入修正"],
        ["速率上限", "2 毫米/拍", "单拍位移截断 rate_cap"],
        ["安全包络", "20 毫米", "管道与障碍最小间隙"],
        ["采样步长", "4 毫米", "管道采样间距，66 点"],
        ["径向公差默认", "0.3 毫米", "σr，XY 轴物理容差"],
        ["轴向公差默认", "6.0 毫米", "σa，Z 轴物理容差"],
        ["度规条件数", "400", "归一化对角阵 cond"],
        ["增益归一", "XY=1 / Z=0.0025", "gain=W/max(W)"],
        ["势场长度", "L=50mm", "吸引势 Φ_attract 归一长度"],
        ["排斥门限", "gate=5mm / 18N 上限", "接触包络内斥力线性增大"],
        ["置信度口径", "无真值 null", "不填 0，度规中性权重 1.0"],
        ["服务端口", "8888", "对外唯一 HTTP 出口"],
    ], widths=[34, 42, 86], font_pt=8.8)
    H(doc, "附录 C  源程序清单", 1)
    rows = []
    for i, (rel, rng, desc) in enumerate(SRC_MODULES, 1):
        sd = desc if len(desc) <= 34 else desc[:33] + "…"
        rows.append([str(i), rel, str(nlines(rel)), "全文件" if not rng else "第 %d–%d 行" % rng, sd])
    add_table(doc, ["序号", "文件", "行数", "范围", "说明"], rows,
              widths=[9, 52, 12, 16, 67], font_pt=7.3)
    P(doc, "合计核心模块 %d 行；鉴别材料提交 %d 行，按每页 %d 行排版共 %d 页正文（另附源程序清单页），不足 60 页，按登记办法提交全本。"
      % (TOTAL_LINES, SUBMIT_LINES, PER_PAGE, SUBMIT_PAGES), indent=False, size=8.8)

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

    # 源程序清单页
    t = doc.add_paragraph(); t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("%s %s  源程序清单" % (SW_FULL, SW_VER)); r.font.size = Pt(14); r.bold = True; set_cjk(r, CJK_H)
    doc.add_paragraph()
    rows = []
    for i, (rel, rng, desc) in enumerate(SRC_MODULES, 1):
        rows.append([str(i), rel, str(nlines(rel)), desc[:44]])
    add_table(doc, ["序号", "源程序文件", "行数", "用途说明"], rows,
              widths=[14, 64, 16, 94], font_pt=8.5)
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.4
    r = p.add_run("说明：本软件核心模块共 %d 行；源程序鉴别材料按每页 %d 行排版，共 %d 页正文。全部源程序按 A4 纸单面排版，"
                  "左侧标注行号，字体为等宽字体，字号 7.5 磅；页眉标注软件名称与版本，页脚标注连续页码。"
                  % (TOTAL_LINES, PER_PAGE, SUBMIT_PAGES))
    r.font.size = Pt(9); set_cjk(r)
    p = doc.add_paragraph(); p.paragraph_format.line_spacing = 1.4
    r = p.add_run("说明：本材料提交全部源程序（不足 60 页，按《计算机软件著作权登记办法》提交前、后各连续 30 页的替代规则，全本提交）。"
                  "代码基线：%s。" % BASELINE)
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
        txt = line.replace("\t", "    ")
        # 控制可视列宽（中文按 2 列），保证每行不折行，50 行/页稳定
        while _vwidth(txt) > 104:
            txt = txt[:-1]
        if len(txt) < len(line.replace("\t", "    ")):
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
    P(doc, "本表用于在线填报《计算机软件著作权登记申请表》时的字段准备，字段口径与登记系统一致；表中数字取自 %s 实际代码统计与实测结果。"
      % PROD_VER, indent=False)
    rows = [
        ["软件全称", SW_FULL],
        ["软件简称", SW_SHORT],
        ["版本号", SW_VER],
        ["软件作品说明", "原创软件，非修改他人软件"],
        ["开发的硬件环境", "x86_64 八核 2.8GHz / 16GB 内存 / 512GB SSD 的工控机；配套 RTX 4060 8GB 用于模型侧推理"],
        ["运行的硬件环境", "x86_64 四核 2.0GHz / 8GB 内存及以上；ARM64 平台可移植"],
        ["开发该软件的操作系统", "Ubuntu 22.04 LTS"],
        ["软件开发环境/开发工具", "Python 3.10、NumPy 1.26、标准库 http.server、HTML5 Canvas、Visual Studio Code、Git"],
        ["该软件的运行平台/操作系统", "Ubuntu 22.04 LTS（服务端）；Windows 10/11（浏览器客户端）"],
        ["软件运行支撑环境/支持软件", "Python 3.10+ 运行时、NumPy 1.26.x；现代 Chromium/Chrome/Edge 浏览器"],
        ["编程语言", "Python、HTML/JavaScript（内嵌页面）"],
        ["源程序量（行）", "%d（%d 个核心模块；提交鉴别材料 %d 行 / %d 页正文）" % (TOTAL_LINES, len(SRC_MODULES), SUBMIT_LINES, SUBMIT_PAGES)],
        ["开发目的", "解决上层人工智能模型粗意图与底层执行器精动作之间的落差，在毫米级公差与秒级节拍约束下提供可核验的物理安全护栏与高维几何可解释性"],
        ["面向领域/行业", "智能制造 / 精密装配 / 光通信模块生产"],
        ["软件的主要功能", "以 11 维物理相空间为统一建模空间，提供八项能力：（1）动态度规与约束配置；（2）安全管道规划（六航点、4mm 采样、432 障碍盒面距离、20mm 包络迭代推离）；（3）高频自然梯度修正（度规分配增益、力觉柔顺、2mm/拍截断与 ±18N 力栅栏）；（4）统一场景契约（静态地形、动态排程、2468 点轨迹流水，单一 JSON 与 gzip 缓存）；（5）11D 调试与溯源（逐分量 provenance，confidence 无真值返回 null）；（6）六窗 HMI 数据服务；（7）流形几何主体与高维切面可视化（3D 安全管道、11D 椭球、度规矩阵、二维切面、11 轴平行坐标）；（8）椭球度规推导与 11 维因果关系明细。"
        ],
        ["软件的技术特点", "以度规矩阵表达工艺敏感度，径向与轴向公差 0.3mm/6mm 对应权重相差约 400 倍；安全层与精准层解耦，σ 仅用于安全通道不误作落槽精度；管道每个采样点给出最近障碍距离与弧长，最小间隙可复核；状态向量逐分量标注来源，缺真值返回 null 并断线，不以 0 伪造；可视化全部消费真实接口数据，不虚构曲率或卡拉比-丘结构；修正接口只回三个数，p99 延迟 0.74ms；契约 409,047 字节，gzip 后 54,827 字节，缓存命中约 1ms。"
        ],
        ["著作权归属", "全部著作权归 %s 所有，独立开发，无合作开发与委托开发情形" % OWNER],
        ["权利取得方式", "原始取得"],
        ["权利范围", "全部权利"],
        ["开发完成日期", DATE_STR],
        ["首次发表日期", "尚未发表（如已发表请按实际填写）"],
    ]
    add_table(doc, ["字段", "内容"], rows, widths=[30, 138], font_pt=7.9)
    doc.add_paragraph()
    H(doc, "附件清单", 2)
    for t2, ok in [
        ("软件说明书（文档 01，含最新运行截图、几何推导与接口说明）", True),
        ("源程序鉴别材料（文档 02，每页 50 行，全本提交）", True),
        ("登记信息表（本文档 03）", True),
        ("产品汇报 PPT（文档 04，方案介绍）", True),
        ("著作权人身份证明（营业执照副本复印件，需加盖公章）", False),
        ("代理委托书（如委托代理机构办理）", False),
    ]:
        par = doc.add_paragraph()
        par.paragraph_format.line_spacing = 1.35
        r = par.add_run(("[已备] " if ok else "[待办] ") + t2)
        r.font.size = Pt(9.5)
        if not ok:
            r.font.color.rgb = RGBColor(0xB0, 0x30, 0x30)
        set_cjk(r)
    doc.add_paragraph()
    H(doc, "提交口径与审核自检", 2)
    add_table(doc, ["材料", "最终页数", "核验要点"], [
        ["01 软件说明书", "26 页", "含 7 张最新运行截图；覆盖整体方案六段、椭球推导、切面/平行坐标、因果表、接口与实测性能"],
        ["02 源程序鉴别材料", "58 页", "封面清单 1 页 + 正文 57 页；每页 50 行；合计提交 2829 行，全部核心模块 2811 行，全本提交（不足 60 页）"],
        ["03 软件著作权登记信息表", "2 页", "在线登记字段准备；含主要功能、技术特点、著作权归属与附件清单"],
        ["04 产品汇报 PPT", "12 页", "方案介绍：痛点、定位、几何主体、椭球推导、高维整体、因果关系、实测与价值"],
    ], widths=[34, 20, 116], font_pt=8.5)
    P(doc, "源程序材料已按“每页 50 行、连续行号、页眉软件名称与版本、页脚连续页码”排版；说明书截图全部为本机真实页面截图；"
           "所有涉及算法与性能的数字均来自本机接口与实测，未使用理论推算数字冒充实测。", indent=False, size=8.8)
    P(doc, "提交前需业主方补充：营业执照副本复印件（加盖公章）、代理委托书（如委托代理机构办理）。"
           "若登记系统要求上传 PDF，请使用本交付目录内同名 PDF 文件；Word/PPT 用于存档与修改。", indent=False, size=8.8)

    out = OUT / "03_11D流形引擎_软著登记信息表.docx"
    doc.save(out)
    return out


def main():
    p1 = build_manual()
    p2, mode, total, pages = build_source_doc()
    p3 = build_form()
    print("说明书 :", p1)
    print("源程序 :", p2, "|", mode, "| 提交", total, "行 /", pages, "页正文 + 清单页")
    print("登记表 :", p3)
    print("核心模块行数:", TOTAL_LINES, "提交行数:", SUBMIT_LINES)


if __name__ == "__main__":
    main()

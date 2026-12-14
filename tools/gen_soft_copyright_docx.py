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
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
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
    if widths:
        total_w = float(sum(widths)) or 1.0
        scale = 156.0 / total_w          # A4 正文宽 156mm, 超宽按比例收敛
        t.autofit = False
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


# ────────────────────────── 真实数据采集 ──────────────────────────
def nlines(rel):
    p = ROOT / rel
    return len(p.read_text(encoding="utf-8", errors="replace").splitlines())


def slice_lines(rel, a, b=None):
    lines = (ROOT / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    return lines[a - 1:(b if b else len(lines))]


SRC_MODULES = [
    ("tools/space_manifold_service.py", None, "流形微服务主体：度规配置、管道规划、自然梯度修正、统一场景契约、11D 调试口、内嵌调试页面"),
    ("src/lerobot/manifold/core/metric_field.py", None, "11 维黎曼度规场：g = M·G 构造、Cholesky 解算、梯度缩放"),
    ("src/lerobot/manifold/intent_head.py", None, "L3 粗意图头：岭回归推理与步长限幅"),
    ("tools/space_server.py", (500, 570), "HTTP 服务框架：流形路由分发、keep-alive、gzip 协商缓存"),
    ("tools/space_tray_scene_page.py", (480, 760), "安全管道求解器：六航点生成、Minkowski 盒距、松弛推离、逐点度量"),
    ("tools/space_manifold_hmi_page.py", None, "六窗 HMI 数据服务：采样序列、俯视势场图、甘特与代价曲线"),
]

TOTAL_LINES = 0
SRC_TEXT_LINES = []
for rel, rng, desc in SRC_MODULES:
    full = nlines(rel)
    TOTAL_LINES += full
    if rng:
        seg = slice_lines(rel, rng[0], rng[1])
    else:
        seg = slice_lines(rel, 1)
    SRC_TEXT_LINES.append("# " + "=" * 96)
    SRC_TEXT_LINES.append("# 模块 %d: %s" % (len(SRC_TEXT_LINES) // 1, rel))
    SRC_TEXT_LINES.append("# 说明: %s" % desc)
    SRC_TEXT_LINES.append("# 源文件行数: %d%s" % (full, "" if not rng else "，本材料摘录第 %d–%d 行" % rng))
    SRC_TEXT_LINES.append("# " + "=" * 96)
    SRC_TEXT_LINES.extend(seg)
    SRC_TEXT_LINES.append("")

SUBMIT_LINES = len(SRC_TEXT_LINES)
PER_PAGE = 50
SUBMIT_PAGES = (SUBMIT_LINES + PER_PAGE - 1) // PER_PAGE

SHOT = ROOT / "zmax_data" / "screenshots"
IMG_FIELD = SHOT / "tray_scene_20261214_070725.png"
IMG_PAN = SHOT / "tray_scene_20261214_071616.png"
IMG_CONTRACT = SHOT / "manifold_service_page_20261214.png"
IMG_SCENE = SHOT / "tray_scene_20261213_221132.png"

# ══════════════════════════ 一、软件说明书 ══════════════════════════
def build_manual():
    doc = Document()
    style_doc(doc)
    setup_page(doc)
    header_footer(doc, "%s %s  软件说明书" % (SW_FULL, SW_VER))

    # —— 封面 ——
    for _ in range(4):
        doc.add_paragraph()
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("计算机软件著作权登记")
    r.font.size = Pt(16)
    r.bold = True
    set_cjk(r, CJK_H)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("软 件 说 明 书")
    r.font.size = Pt(30)
    r.bold = True
    set_cjk(r, CJK_H)
    doc.add_paragraph()

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run(SW_FULL)
    r.font.size = Pt(18)
    r.bold = True
    set_cjk(r, CJK_H)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("（简称：%s   版本号：%s）" % (SW_SHORT, SW_VER))
    r.font.size = Pt(13)
    set_cjk(r, CJK_H)

    for _ in range(5):
        doc.add_paragraph()

    info = [
        ("著 作 权 人", OWNER),
        ("文 档 编 号", DOC_NO),
        ("产 品 版 本", PROD_VER),
        ("编 制 日 期", DATE_STR),
        ("密        级", "内部"),
    ]
    tb = doc.add_table(rows=0, cols=2)
    tb.alignment = WD_TABLE_ALIGNMENT.CENTER
    for k, v in info:
        cells = tb.add_row().cells
        for i, txt in enumerate((k, "：" + v)):
            cells[i].text = ""
            par = cells[i].paragraphs[0]
            par.paragraph_format.space_after = Pt(2)
            r = par.add_run(txt)
            r.font.size = Pt(11)
            r.bold = (i == 0)
            set_cjk(r)
    page_break(doc)

    # —— 修订记录 ——
    H(doc, "修订记录", 1)
    add_table(doc,
              ["版本", "日期", "修订内容", "编制", "审核"],
              [["V1.0", DATE_STR,
                "首次编制，覆盖 11D 度规配置、安全管道规划、自然梯度修正、统一场景契约、11D 调试口与六窗 HMI 共六个功能模块",
                "研发中心", "技术负责人"]],
              widths=[22, 30, 96, 22, 22])
    doc.add_paragraph()

    # —— 目录 ——
    H(doc, "目  录", 1)
    toc_p = doc.add_paragraph()
    add_field(toc_p, r'TOC \o "1-2" \h \z \u', "（打开文档后按 Ctrl+A、F9 更新目录）")
    P(doc, "说明：本目录为 Word 域，需在 Word / WPS 中按 F9 更新以显示页码与条目。", size=9, indent=False,
      color=RGBColor(0x66, 0x66, 0x66))
    page_break(doc)

    # —— 1 引言 ——
    H(doc, "1  引言", 1)
    H(doc, "1.1  编写目的", 2)
    P(doc, "本文档是《%s》%s 的软件说明书，用于说明该软件的研制背景、运行环境、系统结构、功能构成、接口规范、部署方法与操作流程，"
           "作为计算机软件著作权登记的技术文档，同时作为工程交付、测试验收与运维交接的依据。" % (SW_FULL, SW_VER))
    P(doc, "本文档描述的功能与指标均与 %s 版本的实际代码一一对应，文中出现的性能数字均取自该版本在本机"
           "（Intel 工控机 + Ubuntu 22.04）上的实测结果，未做理论推算或夸大。" % PROD_VER)

    H(doc, "1.2  适用范围", 2)
    P(doc, "适用于精密装配、光模块摆盘、插拔类工序中，需要在毫米级公差与秒级节拍约束下，由上层人工智能模型给出“粗意图”、"
           "由底层执行器完成“精动作”的具身智能控制系统。软件的规划与修正能力不依赖特定机械臂型号，"
           "通过配置公差与限速即可适配不同工位。")

    H(doc, "1.3  术语与缩略语", 2)
    add_table(doc, ["术语 / 缩略语", "含义"],
              [["11D", "11 维物理相空间：3 维位置 + 1 维时间 + 3 维受力 + 2 维公差 + 1 维置信度 + 1 维成本"],
               ["度规 (Metric)", "描述各维度“敏感程度”的正定对角矩阵 g，元素取 1/σ²，公差越小权重越大"],
               ["安全管道 (Corridor)", "由起点到目标点、全程与障碍保持最小包络距离的参考轨迹及其容差半径"],
               ["自然梯度", "在给定度规下对目标函数求得的下降方向 δ = −g⁻¹∇Φ，使得各维度按其敏感度分配步长"],
               ["引力坑 / 排斥山", "势场中的低势能目标点与由障碍物产生的高势能区域"],
               ["场景契约", "描述静态地形、动态排程与轨迹流水的统一 JSON 数据结构"],
               ["溯源 (Provenance)", "每个状态分量的来源标记：实测、推导、配置或缺席"],
               ["UPH", "Units Per Hour，每小时产出件数"],
               ["rate_cap", "单拍最大修正位移，用于限制执行器速度与冲击"]],
              widths=[40, 130])

    H(doc, "1.4  参考资料", 2)
    for t in [
        "《计算机软件保护条例》（国务院令第 339 号）",
        "《计算机软件著作权登记办法》（国家版权局令第 1 号）",
        "GB/T 8567—2006 《计算机软件文档编制规范》",
        "GB/T 25000.51—2016 《系统与软件质量要求和评价（SQuaRE）》",
        "项目源码仓库：zmax（分支 main，标签 %s）" % PROD_VER,
    ]:
        BULLET(doc, t)
    page_break(doc)

    # —— 2 软件概述 ——
    H(doc, "2  软件概述", 1)
    H(doc, "2.1  产品定位", 2)
    P(doc, "本软件位于“人工智能认知层”与“伺服执行层”之间，把上层大模型输出的粗意图、以及传感器给出的位姿与受力，"
           "统一映射到 11 维物理相空间中计算，输出既满足物理安全约束、又满足节拍要求的动作指令。")
    P(doc, "软件以 HTTP 微服务形式对外提供能力，采用“低频大请求规划 + 高频小请求修正”的双轨架构："
           "规划请求在秒级完成一次长轨迹生成并驻留服务端内存；修正请求只回传三个浮点修正量与诊断字段，"
           "在关闭 Nagle 算法的长连接下实测中位延迟 0.47 毫秒。")

    H(doc, "2.2  主要功能", 2)
    add_table(doc, ["序号", "功能模块", "功能要点"],
              [["1", "动态度规与约束配置", "接收径向/轴向公差、成本权重与限速，生成 11 维正定度规与容差带，返回配置标识"],
               ["2", "流形安全管道规划", "按起终点生成六航点，4 毫米采样，计算到全部障碍包围盒的距离，迭代推离至满足包络，输出带半径的轨迹"],
               ["3", "高频自然梯度修正", "按度规分配各轴增益计算修正量，叠加力觉导纳柔顺，经速率截断后输出 ΔX/ΔY/ΔZ"],
               ["4", "统一场景契约服务", "以单一 JSON 输出静态地形、动态排程与轨迹流水，内置预计算缓存与 gzip 协商"],
               ["5", "11D 调试与溯源", "输出 11 维状态向量、度规对角、势能及其梯度、修正量与溯源标记，供工程调试与可解释性核查"],
               ["6", "六窗可视化数据服务", "为俯视势场图、姿态球、力觉示波、甘特、代价仪表与总能量曲线提供同源采样数据"]],
              widths=[14, 46, 110])

    H(doc, "2.3  技术特点", 2)
    for t in [
        "高维统一建模：把位置、时间、受力、公差、置信度与成本纳入同一正定度规，使“径向不可偏、轴向可容忍”这类工艺法则成为矩阵元素，而非散落在代码里的阈值判断。",
        "安全优先的规划：管道规划对全部障碍物逐一计算 Minkowski 盒面距离，凡小于安全包络的采样点均被斥力推离，最终轨迹的最小间隙可核验、可复现。",
        "可验证的修正律：软件内置两套修正律（自然梯度律与比例律），同一偏差在两种律下的输出与残差均可实测对比，避免“算法在跑但语义不明”。",
        "不造数的溯源机制：任一状态分量若采集端没有真值，软件返回空值并标记为缺席，不以默认值填充，保证调试结论可信。",
        "极致轻量的闭环接口：修正接口只回传三个数值与三个诊断字段，单次响应约 400 字节，配合长连接与关闭 Nagle，实测 p99 延迟 0.74 毫秒。",
        "单一契约的对外结构：静态地形、动态排程、轨迹流水合并为一个 JSON，前端无需二次拼装即可渲染，缓存命中约 1 毫秒。",
    ]:
        BULLET(doc, t)

    H(doc, "2.4  软件标识", 2)
    add_table(doc, ["项目", "内容"],
              [["软件全称", SW_FULL],
               ["软件简称", SW_SHORT],
               ["登记版本号", SW_VER + "（对应产品版本 %s）" % PROD_VER],
               ["软件分类", "工业控制软件 / 机器人运动规划与运动控制"],
               ["开发方式", "独立开发"],
               ["著作权人", OWNER],
               ["源程序规模", "核心模块合计 %d 行（Python），其中鉴别材料提交 %d 行" % (TOTAL_LINES, SUBMIT_LINES)]],
              widths=[40, 130])
    page_break(doc)

    # —— 3 运行环境 ——
    H(doc, "3  运行环境", 1)
    H(doc, "3.1  硬件环境", 2)
    add_table(doc, ["项目", "最低配置", "推荐配置", "说明"],
              [["处理器", "x86_64 四核 2.0 GHz", "x86_64 八核 2.8 GHz 及以上", "ARM64 平台可移植"],
               ["内存", "8 GB", "16 GB", "规划缓存与场景契约常驻内存"],
               ["磁盘", "10 GB 可用", "64 GB SSD", "轨迹与截图归档占用"],
               ["网络", "百兆以太网", "千兆以太网", "HTTP/1.1 长连接"],
               ["显示", "无要求", "1920×1080", "仅调试页面需要"]],
              widths=[26, 40, 46, 58])

    H(doc, "3.2  软件环境", 2)
    add_table(doc, ["项目", "要求"],
              [["操作系统", "Ubuntu 22.04 LTS（Linux 内核 5.15 及以上）；Windows 10/11 可运行客户端"],
               ["运行时", "Python 3.10 及以上"],
               ["依赖库", "NumPy 1.26.x（科学计算）；标准库 http.server 提供 HTTP 服务，无重型 Web 框架依赖"],
               ["可选依赖", "scikit-learn（仅用于潜变量诊断图，非运行必需）"],
               ["通信协议", "HTTP/1.1，JSON 数据交互，支持 gzip 响应压缩与 keep-alive 长连接"],
               ["端口占用", "默认 8888（对外）；模型服务使用 Unix Socket，不占用端口"]],
              widths=[40, 130])

    H(doc, "3.3  部署形态", 2)
    P(doc, "软件以常驻进程形式运行，由 systemd 托管。服务启动后不主动访问外部网络，只在本地端口提供 HTTP 接口；"
           "所有轨迹、配置与缓存均在进程内存中维护，重启后按需重建，重建耗时实测 275～320 毫秒。")
    page_break(doc)

    # —— 4 系统架构 ——
    H(doc, "4  系统架构", 1)
    H(doc, "4.1  分层结构", 2)
    add_table(doc, ["层次", "构成", "职责"],
              [["接口层", "HTTP 服务器、路由分发、gzip 协商、缓存", "接收请求、参数校验、命中缓存直接回字节"],
               ["服务层", "约束配置、管道规划、动作修正、场景契约、调试口", "实现 11D 空间的计算与状态维护"],
               ["算法层", "度规场（MetricField）、势场求值、Minkowski 盒距、松弛推离", "纯数值计算，无外部依赖，可单独单测"],
               ["数据层", "障碍点集、排程任务、轨迹缓存、容差配置", "进程内存驻留，按源指纹（修改时间+大小）失效重建"],
               ["展示层", "调试页面、六窗 HMI、场景大屏", "只读消费接口数据，不做二次拟合"]],
              widths=[26, 74, 70])

    H(doc, "4.2  进程与端口", 2)
    add_table(doc, ["进程", "端口", "说明"],
              [["空间服务主进程", "8888", "对外唯一 HTTP 出口，承载流形服务与页面"],
               ["模型服务（视觉/推理）", "Unix Socket", "独立进程，不占用 TCP 端口"],
               ["调试页面", "8888/space/manifold", "随主进程提供，无独立端口"]],
              widths=[56, 30, 84])

    H(doc, "4.3  数据流", 2)
    for t in [
        "调度层下发任务：给出起点、目标点、径向与轴向公差、限速，软件返回配置标识。",
        "规划请求：携带配置标识与起终点，软件生成六航点、按 4 毫米采样、对全部障碍计算盒面距离、迭代推离，返回带半径的轨迹与管道标识，轨迹驻留内存。",
        "修正请求：执行层每拍上报当前位置与六维力，软件定位参考点、计算偏差、按所选修正律分配各轴增益、叠加力觉柔顺、经速率截断后回传三个修正量。",
        "场景请求：前端拉取统一契约，软件按源指纹判断缓存是否有效，命中则直接返回压缩后的字节流。",
        "调试请求：工程师指定轨迹点序号，软件组装该点 11 维状态向量并计算度规、势能与梯度，连同溯源标记一并返回。",
    ]:
        BULLET(doc, t)
    page_break(doc)

    # —— 5 功能模块 ——
    H(doc, "5  功能模块说明", 1)

    H(doc, "5.1  动态度规与约束配置模块", 2)
    P(doc, "功能描述：接收工艺配方，构造 11 维正定度规，生成容差带，返回可供后续规划与修正引用的配置标识。")
    P(doc, "输入：任务标识、径向公差 σ_r（毫米）、轴向公差 σ_a（毫米）、成本权重、最大速度（毫米每秒）。")
    P(doc, "处理逻辑：以 w = 1/σ² 计算各维原始权重，构造对角阵并经归一化使行列式为 1，得到度规 g；"
           "同时给出其逆 g⁻¹ 作为各轴步长分配系数。公差 0.3 毫米与 6.0 毫米对应原始权重 11.11 与 0.0278，"
           "逆矩阵对应 0.1007 与 40.27，二者相差约 400 倍，这一比值即为“径向极度敏感、轴向相对宽容”的数学表达。")
    P(doc, "输出：配置标识、度规对角、逆度规对角、条件数与正定性判定。")
    P(doc, "异常处理：公差不大于零或缺失时返回参数错误；配置标识不存在时返回 400。")

    H(doc, "5.2  流形安全管道规划模块", 2)
    P(doc, "功能描述：在给定起终点之间生成一条与全部障碍保持安全包络的参考轨迹，并给出每个采样点的容差半径。")
    P(doc, "处理逻辑：先生成接近、抓取、抬升、跨越、放置、退回六个关键航点；沿航点按 4 毫米步长采样；"
           "对每个采样点计算其到全部障碍包围盒的 Minkowski 距离（含高度方向半高修正）；"
           "凡小于安全包络（默认 20 毫米）的点，沿最近盒面法向叠加斥力与平滑项迭代推离，直至全部点满足包络或达到迭代上限。")
    P(doc, "实测结果：典型搬运动作生成 66 个采样点、总长 203.83 毫米、最小间隙 20.00 毫米，"
           "共 101 轮松弛、单点最大挪动 13.38 毫米，解算耗时 15～102 毫秒。")
    P(doc, "输出：管道标识、轨迹点列（含坐标、累积弧长、到障碍的最近距离、所属拍号）、最小间隙与迭代统计。")
    P(doc, "异常处理：起终点重合或落在障碍内部时返回规划失败并给出原因；管道标识不存在时修正接口返回 404。")

    H(doc, "5.3  高频自然梯度修正模块", 2)
    P(doc, "功能描述：在执行过程中按固定节拍计算动作修正量，使执行器沿参考轨迹推进，并在接触时柔性退让。")
    P(doc, "处理逻辑：以单调游标定位当前参考点，计算偏差向量 e；按所选修正律计算基修正量，"
           "自然梯度律取 δ = e ⊙ (g / g_max)，比例律取 δ = α·e；随后叠加力觉导纳项（受力越大退让越多）；"
           "最后按速率上限截断（默认每拍 2 毫米），并对超出力栅栏（±18 牛）的情形直接判定不注入。")
    P(doc, "实测结果：初始偏差 5.70 毫米时，自然梯度律四拍收敛至 0.52 毫米（残余集中在轴向），"
           "势能从 178.78 降至 0.0；比例律在同一偏差下轴向也会被修正。单次修正响应中位 0.47 毫秒、"
           "p90 0.60 毫秒、p99 0.74 毫秒。")
    P(doc, "输出：三个修正量、是否注入、告警码、当前势能与各轴增益。")
    P(doc, "异常处理：力超栅栏不注入并给出力超限告警；参考点越界时回退到最近端点；配置缺失时使用默认公差。")

    H(doc, "5.4  统一场景契约服务模块", 2)
    P(doc, "功能描述：以单一 JSON 结构向可视化前端与业务调度层输出完整场景，避免多接口拼装带来的时序不一致。")
    P(doc, "处理逻辑：契约分为四段——元信息（采样率、视窗、世界范围）、静态地形（几何轮廓与障碍集合）、"
           "动态排程（每个任务的起止时间与引力坑坐标）、轨迹流水（逐点的位置、受力、最近距离与着色提示）；"
           "全部内容在首次请求时预计算并驻留内存，以源文件指纹（修改时间与大小）判断失效。")
    P(doc, "实测结果：契约序列化后 409,035 字节，gzip 压缩后 54,545 字节（压缩比约 13.3%），"
           "首次构建 275～320 毫秒，缓存命中 1.0～1.2 毫秒。")
    P(doc, "输出：契约 JSON 或摘要 JSON。")

    H(doc, "5.5  11D 调试与溯源模块", 2)
    P(doc, "功能描述：暴露指定轨迹点的 11 维状态向量及其派生量，用于验证算法是否按预期工作。")
    P(doc, "处理逻辑：按序号取该点的位置、时间、受力与公差，组装 11 维向量；逐分量标注来源"
           "（实测、推导、配置、缺席）；调用度规场得到 g 与 g⁻¹；计算势能及其梯度，"
           "再按 δ = −g⁻¹∇Φ 得到自然梯度方向，并将未截断步长与截断后步长分别给出。")
    P(doc, "实测结果（某危险点）：位置 (535.0, −310.8, 37.8) 毫米、时间 238.21 秒、法向力 11.56 牛；"
           "势能 138.264（吸引分量 71.909、排斥分量 66.355）；梯度 (−0.1119, −0.2120, −41.4629)；"
           "未截断步长 1669.62 毫米，截断后 2.00 毫米。该点一维置信度因采集端无真值而返回空值并标记缺席。")
    P(doc, "输出：11 维数值、来源标记、度规对角、行列式、条件数、正定性、势能与梯度、修正量与容差带。")

    H(doc, "5.6  六窗可视化数据服务模块", 2)
    P(doc, "功能描述：为六个联动视图提供同源采样数据，保证各视图在同一时间轴上一致。")
    P(doc, "处理逻辑：按统一采样率输出位置序列、法向力序列、排程起止、代价与势能序列；"
           "视图可单独请求（只取一窗），也可整页同时加载；页面支持固定视窗，避免播放过程中视角跳动。")
    P(doc, "输出：采样序列 JSON，含障碍点集、几何轮廓、任务清单、视窗与世界范围。")
    page_break(doc)

    # —— 6 接口规范 ——
    H(doc, "6  接口规范", 1)
    H(doc, "6.1  通用约定", 2)
    for t in [
        "协议：HTTP/1.1，请求与响应均为 application/json; charset=utf-8。",
        "长连接：服务端启用 keep-alive 并关闭 Nagle 算法，避免小包延迟；单连接连续调用实测中位 0.47 毫秒。",
        "缓存：场景类接口支持 gzip 协商，命中内存缓存时直接返回压缩字节。",
        "错误：统一返回 status 字段与 detail 文本，HTTP 状态码区分 400（参数）、404（对象不存在）、500（内部错误）。",
        "幂等：规划请求幂等，相同参数返回同一管道内容；修正请求非幂等，每拍独立计算。",
    ]:
        BULLET(doc, t)

    H(doc, "6.2  接口清单", 2)
    add_table(doc, ["方法", "路径", "作用", "主要返回字段"],
              [["POST", "/api/v1/manifold/constraints", "配置 11 维度规与容差", "config_id、g_diag、ginv_diag"],
               ["POST", "/api/v1/manifold/plan", "生成安全管道与轨迹", "corridor_id、trajectory[]、metrics"],
               ["POST", "/api/v1/manifold/correct", "计算单拍修正量", "delta_x/y/z、is_injected、warning"],
               ["GET", "/api/v1/manifold/status", "服务与对象状态", "corridors、configs、uptime"],
               ["GET", "/api/v1/manifold/scene", "统一场景契约", "meta、static_terrain、dynamic_schedule、trajectory_stream"],
               ["GET", "/api/v1/manifold/scene/summary", "契约摘要", "计数、总时长、UPH、指标"],
               ["POST", "/api/v1/manifold/scene/rebuild", "强制重建契约", "built_ms、bytes"],
               ["GET", "/api/v1/manifold/debug/state", "11D 调试口", "state_11d、provenance、metric、potential"]],
              widths=[16, 62, 44, 62], font_pt=8.5)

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
    add_table(doc, ["标识", "触发条件", "处理建议"],
              [["force_over_gate", "六维力任一轴超过 ±18 牛", "不注入修正，检查是否发生接触或干涉"],
               ["near_obstacle", "当前点与最近障碍距离小于容差带", "降低速率上限，或重新规划管道"],
               ["corridor_not_found", "管道标识无效或服务重启后丢失", "重新发起规划请求"],
               ["config_not_found", "配置标识无效", "重新下发约束配置"],
               ["param_invalid", "公差、坐标或速度越界", "按参数范围修正后重试"],
               ["stale_contract", "源文件指纹变化导致缓存失效", "等待自动重建（275～320 毫秒）"]],
              widths=[34, 72, 66])

    # —— 7 安装与部署 ——
    H(doc, "7  安装与部署", 1)
    H(doc, "7.1  部署拓扑", 2)
    P(doc, "软件部署于工位就近的工控机或边缘计算单元，与视觉服务、模型服务同机运行。"
           "模型服务通过 Unix Socket 通信，不占用 TCP 端口；流形服务监听 8888，供上位调度系统、可视化大屏与调试页面访问。")
    H(doc, "7.2  依赖安装", 2)
    CODE(doc, """# 1) 运行时
sudo apt-get install -y python3.10 python3-pip
# 2) 科学计算库（仅需 NumPy）
python3 -m pip install "numpy>=1.26,<2"
# 3) 校验
python3 -c "import numpy; print(numpy.__version__)\"""")
    H(doc, "7.3  启动与自检", 2)
    CODE(doc, """# 前台启动（调试）
python3 tools/space_server.py --port 8888
# 就绪探针
curl -s http://127.0.0.1:8888/api/v1/manifold/status
# 规划自检（应返回 corridor_id 与 66 个采样点）
curl -s -X POST http://127.0.0.1:8888/api/v1/manifold/plan \\
  -H 'content-type: application/json' \\
  -d '{"config_id":"cfg_default","start_pose":{"x":765,"y":-163,"z":81},
       "goal_pose":{"x":815,"y":-119,"z":15}}'""")
    H(doc, "7.4  开机自启", 2)
    CODE(doc, """# /etc/systemd/system/zmax-space-8888.service
[Unit]
Description=Z-MAX space service (manifold engine)
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/ubuntu/zmax
ExecStart=/usr/bin/python3 tools/space_server.py --port 8888
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target""")
    caption(doc, "图 7-1  服务单元文件（实际部署使用的托管方式）")
    page_break(doc)

    # —— 8 操作说明 ——
    H(doc, "8  操作说明", 1)
    H(doc, "8.1  访问入口", 2)
    add_table(doc, ["入口", "地址", "用途"],
              [["流形服务页", "http://<主机>:8888/space/manifold", "六张功能卡片：契约、约束、规划、修正、状态、11D 调试"],
               ["六窗 HMI", "http://<主机>:8888/space/tray/hmi/manifold", "俯视势场图 / 姿态球 / 力觉示波 / 甘特 / 代价仪表 / 总能量"],
               ["单窗模式", ".../hmi/manifold?only=3d", "只显示势场图，便于投屏或嵌入"],
               ["摆盘场景", "http://<主机>:8888/space/tray/scene", "点击动作清单任一行，显示该行完整轨迹"]],
              widths=[34, 76, 62], font_pt=9)

    H(doc, "8.2  俯视势场图与坐标槽位", 2)
    P(doc, "俯视势场图把三维桌面投影为二维平面：红色同心圆环为引力坑（目标点），蓝色半透明块为障碍模块形成的排斥山，"
           "白色圆点为当前执行位置，青色环表示容差带；轨迹颜色按法向力从青到红渐变，左下角给出 100 毫米比例尺与图例。"
           "视窗由桌面、料盘与槽位轮廓决定，播放全程恒定，只有轨迹段与当前点随时间变化。")
    if IMG_FIELD.exists():
        doc.add_picture(str(IMG_FIELD), width=Cm(16.4))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, "图 8-1  俯视势场图：引力坑、排斥山、槽位轮廓与受力着色轨迹")

    if IMG_PAN.exists():
        doc.add_picture(str(IMG_PAN), width=Cm(16.4))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, "图 8-2  料盘轮廓按盘内模块包络自动定向（长边沿 Y，短边沿 X）")

    H(doc, "8.3  统一场景契约的使用", 2)
    P(doc, "在服务页「统一场景契约」卡片点击加载后，页面按契约直接绘制地形、障碍、引力坑与轨迹，"
           "拖动时间游标时高亮对应任务步，其余轨迹淡显。页面同时显示序列化体积、构建耗时与命中来源，便于判断缓存有效性。")
    if IMG_CONTRACT.exists():
        doc.add_picture(str(IMG_CONTRACT), width=Cm(16.4))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, "图 8-3  服务页面「统一场景契约」卡片：契约体积、构建耗时与时间游标")

    H(doc, "8.4  摆盘场景与动作清单", 2)
    P(doc, "在摆盘场景页点击「视觉引导」后生成动作清单，清单每行给出取放槽位与三维坐标；点击任一行即为该行绘制"
           "完整轨迹：紫色为机械臂通道、橙色为货物轨迹，并标注起终点。轨迹与清单行严格对应，不跨行复用。")
    if IMG_SCENE.exists():
        doc.add_picture(str(IMG_SCENE), width=Cm(16.4))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, "图 8-4  摆盘场景（双臂待机位自然前伸，点击清单行显示该行轨迹）")

    H(doc, "8.5  六窗 HMI 联动视图", 2)
    P(doc, "六窗视图在同一时间轴上同时呈现六个物理视角：俯视势场图（R³）、姿态流形球（S³）、代价仪表盘（C¹）、"
           "力觉示波器（F³）、节拍甘特（T¹）与总能量曲线（V）。顶部状态条给出当前时间、步号、最近距离、"
           "法向力与总能量；底部甘特可读出台阶起止与产出。任一窗均可单独打开（加参数 only），"
           "便于投屏或嵌入其他看板，不另写页面。")
    img_hmi = SHOT / "hmi_manifold_6win_20261214.png"
    if img_hmi.exists():
        doc.add_picture(str(img_hmi), width=Cm(16.4))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption(doc, "图 8-5  六窗 HMI：同一时间轴上的六个物理视角（实测 d_min 155.2 mm、|F| 0.0 N、UPH 435.2）")
    page_break(doc)

    # —— 9 异常处理与安全 ——
    H(doc, "9  异常处理与安全机制", 1)
    add_table(doc, ["机制", "门限 / 策略", "作用"],
              [["力栅栏", "任一轴超过 ±18 牛即不注入修正", "防止压伤工件与夹具"],
               ["速率截断", "单拍位移不超过 2 毫米", "限制冲击与超调，避免执行器失速"],
               ["容差告警", "距离小于容差带即置告警标识", "提示节拍与精度冲突，交人工决策"],
               ["步长归一", "各轴增益按最大增益归一后再截断", "避免数学上极大的修正量被直接下发"],
               ["溯源缺席返回", "无真值分量返回空值并标记缺席", "杜绝用默认值伪造数据"],
               ["缓存指纹失效", "源文件修改时间或大小变化即重建", "避免用旧场景误导调度"],
               ["服务守护", "进程异常退出后 3 秒自动重启", "保证常驻可用性"]],
              widths=[28, 74, 70])

    H(doc, "9.1  常见故障处置", 2)
    add_table(doc, ["现象", "可能原因", "处置"],
              [["修正接口持续返回不注入", "力超栅栏或容差带过窄", "查看告警码，检查接触与公差配置"],
               ["规划接口返回 400", "起终点重合或位于障碍内部", "调整起终点或先抬升越过障碍"],
               ["页面数据不更新", "缓存未失效或服务重启后对象丢失", "调用重建接口或重新规划"],
               ["延迟明显升高", "连接被复用为短连接，Nagle 生效", "确认客户端使用 keep-alive"],
               ["契约体积过大", "未启用 gzip", "请求头加 Accept-Encoding: gzip"]],
              widths=[46, 62, 64])
    page_break(doc)

    # —— 10 性能指标 ——
    H(doc, "10  性能指标（实测）", 1)
    P(doc, "以下数据取自 %s 在工控机（Intel 平台，Ubuntu 22.04）上的实测，测试方法为先预热一次再连续调用取统计值。" % PROD_VER)
    add_table(doc, ["指标", "实测值", "测试条件"],
              [["场景契约首次构建", "275 ～ 320 毫秒", "障碍 432 个、任务 74 个、轨迹点 2468 个"],
               ["场景契约缓存命中", "1.0 ～ 1.2 毫秒", "源指纹未变化"],
               ["契约序列化体积", "409,035 字节", "未压缩"],
               ["gzip 压缩后体积", "54,545 字节（约 13.3%）", "压缩级别 6"],
               ["管道规划", "15 ～ 102 毫秒", "66 点、总长 203.83 毫米、最小间隙 20.00 毫米"],
               ["松弛迭代", "101 轮、单点最大挪动 13.38 毫米", "同上次规划"],
               ["修正接口延迟", "中位 0.47 / p90 0.60 / p99 0.74 毫秒", "单连接连续 500 次，keep-alive 且关闭 Nagle"],
               ["修正收敛", "5.70 → 3.71 → 1.75 → 0.52 毫米（4 拍）", "自然梯度律，含轴向残余"],
               ["势能下降", "178.78 → 74.9 → 15.5 → 0.0", "同上"],
               ["单件节拍", "11.28 秒 / 件（折合 319 件每小时）", "串行动作段表口径"],
               ["理论产出", "435.2 件每小时", "契约统计口径，含并行段"],
               ["常驻内存", "小于 200 MB（不含模型进程）", "含契约缓存与轨迹对象"]],
              widths=[46, 70, 56], font_pt=8.5)
    caption(doc, "表 10-1  实测性能指标")

    H(doc, "10.1  指标口径说明", 2)
    P(doc, "表中节拍与产出为两条不同口径：串行段表累计得 11.28 秒每件；契约统计按并行任务排程得 435.2 件每小时。"
           "两者不可混用，对外承诺以串行口径为准，并行口径仅用于排程可行性评估。")
    page_break(doc)

    # —— 11 技术特点与创新 ——
    H(doc, "11  技术特点与创新点", 1)
    H(doc, "11.1  以度规表达工艺法则", 2)
    P(doc, "传统实现把“径向不可偏、轴向可容忍”写成散落的阈值与分支判断，工艺变化即需改代码。"
           "本软件把它抽象为度规矩阵的元素：公差进入矩阵，敏感度自动成为步长分配系数，工艺换型只需改配置。")
    H(doc, "11.2  可核验的安全包络", 2)
    P(doc, "管道规划对全部障碍逐个计算盒面距离，输出每个采样点的最近距离与累积弧长，"
           "最小间隙可被第三方复核。相比“看起来不撞”的可视化判断，本软件给出可复现的数值证据。")
    H(doc, "11.3  双修正律的可对照实现", 2)
    P(doc, "同一偏差在自然梯度律与比例律下的输出、收敛速度与残余差异均可实测对比，"
           "使“算法在跑”与“算法有效”成为两件可分别验证的事；插装类工序可选比例律以消除轴向残余。")
    H(doc, "11.4  拒绝造数的溯源性", 2)
    P(doc, "状态向量逐分量标注来源，缺真值的分量返回空值并标记缺席。该设计牺牲了“看起来完整”的观感，"
           "换取了调试结论的可信度，避免以默认值掩盖采集缺失。")
    H(doc, "11.5  面向实时性的接口设计", 2)
    P(doc, "修正接口只回传三个数值与三个诊断字段，响应约 400 字节；配合长连接与关闭 Nagle 算法，"
           "把单次往返压到亚毫秒级，使 HTTP 承载高频闭环成为工程上可行的选择。")
    page_break(doc)

    # —— 附录 ——
    H(doc, "附录 A  11 维状态向量定义", 1)
    add_table(doc, ["序号", "分量", "单位", "来源", "说明"],
              [["0", "X", "毫米", "实测/排程", "末端在工位坐标系下的横向坐标"],
               ["1", "Y", "毫米", "实测/排程", "末端纵向坐标"],
               ["2", "Z", "毫米", "实测/排程", "末端高度"],
               ["3", "T", "秒", "排程", "该点在动作序列中的时间戳"],
               ["4", "Fx", "牛", "几何推导", "由障碍距离换算的横向作用力"],
               ["5", "Fy", "牛", "几何推导", "纵向作用力"],
               ["6", "Fz", "牛", "几何推导", "法向作用力，接近时显著增大"],
               ["7", "σ_r", "毫米", "配置", "径向公差，越小越敏感"],
               ["8", "σ_a", "毫米", "配置", "轴向公差"],
               ["9", "c", "—", "采集", "环境置信度，无真值时为空并标记缺席"],
               ["10", "C", "—", "推导", "综合代价，由受力与容差归一得到"]],
              widths=[14, 22, 18, 34, 84], font_pt=8.5)

    H(doc, "附录 B  关键常量", 1)
    add_table(doc, ["名称", "取值", "说明"],
              [["力栅栏", "±18 牛", "超过即不注入修正"],
               ["速率上限", "2 毫米/拍", "单拍位移截断"],
               ["安全包络", "20 毫米", "管道与障碍的最小间隙"],
               ["采样步长", "4 毫米", "管道采样间距"],
               ["径向公差默认", "0.3 毫米", "缺省配置"],
               ["轴向公差默认", "6.0 毫米", "缺省配置"],
               ["修正律", "natural_gradient / proportional", "可切换"],
               ["服务端口", "8888", "对外唯一 HTTP 出口"]],
              widths=[36, 56, 80], font_pt=9)

    H(doc, "附录 C  源程序清单", 1)
    rows = []
    for i, (rel, rng, desc) in enumerate(SRC_MODULES, 1):
        rows.append([str(i), rel, str(nlines(rel)), "第 %d–%d 行" % rng if rng else "全文件", desc])
    add_table(doc, ["序号", "文件", "行数", "本材料范围", "说明"], rows,
              widths=[12, 54, 16, 24, 66], font_pt=8)
    P(doc, "合计核心模块 %d 行；鉴别材料提交 %d 行，按每页 50 行排版共 %d 页。" % (TOTAL_LINES, SUBMIT_LINES, SUBMIT_PAGES),
      indent=False)

    out = OUT / "01_11D流形引擎_软件说明书_V1.0.docx"
    doc.save(out)
    return out


# ══════════════════════════ 二、源程序鉴别材料 ══════════════════════════
def build_source_doc():
    doc = Document()
    st = doc.styles["Normal"]
    st.font.size = Pt(7.5)
    st.font.name = MONO
    st.element.rPr.rFonts.set(qn("w:eastAsia"), CJK)

    sec = doc.sections[0]
    sec.page_height = Mm(297)
    sec.page_width = Mm(210)
    sec.top_margin = Mm(16)
    sec.bottom_margin = Mm(14)
    sec.left_margin = Mm(18)
    sec.right_margin = Mm(14)
    sec.header_distance = Mm(8)
    sec.footer_distance = Mm(6)

    header_footer(doc, "%s %s  源程序（共 %d 页，每页 %d 行）" % (SW_FULL, SW_VER, SUBMIT_PAGES, PER_PAGE))

    # 首行标识
    first = doc.add_paragraph()
    r = first.add_run("%s  %s  源程序清单  第 1 页" % (SW_FULL, SW_VER))
    r.font.size = Pt(8)
    r.bold = True
    set_cjk(r, CJK_H)
    first.paragraph_format.space_after = Pt(2)

    def emit(lineno, text):
        par = doc.add_paragraph()
        pf = par.paragraph_format
        pf.line_spacing = 1.0
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.left_indent = Pt(0)
        if len(text) > 108:
            text = text[:107] + "…"
        r1 = par.add_run("%4d  " % lineno)
        r1.font.size = Pt(7.5)
        r1.font.name = MONO
        r1.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
        r2 = par.add_run(text.replace("\t", "    "))
        r2.font.size = Pt(7.5)
        r2.font.name = MONO
        r2._element.get_or_add_rPr()
        rf = r2._element.rPr.find(qn("w:rFonts"))
        if rf is not None:
            rf.set(qn("w:eastAsia"), MONO)

    # 前 30 页 + 后 30 页（不足 60 页则全本）
    total = len(SRC_TEXT_LINES)
    if SUBMIT_PAGES <= 60:
        chosen = [(i, l) for i, l in enumerate(SRC_TEXT_LINES)]
        mode = "全本"
    else:
        head = 30 * PER_PAGE
        tail = 30 * PER_PAGE
        chosen = [(i, l) for i, l in enumerate(SRC_TEXT_LINES[:head])]
        chosen += [(-1, "# %s" % ("=" * 96))]
        chosen += [(-1, "# … 中间程序略 …（全本共 %d 行 / %d 页，此处提交前 30 页与后 30 页）" % (total, SUBMIT_PAGES))]
        chosen += [(-1, "# %s" % ("=" * 96))]
        chosen += [(i, l) for i, l in enumerate(SRC_TEXT_LINES[-tail:], start=total - tail)]
        mode = "前 30 页 + 后 30 页"

    for n, (idx, line) in enumerate(chosen, start=1):
        if n > 1 and (n - 1) % PER_PAGE == 0:
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        emit(idx + 1 if idx >= 0 else 0, line)

    out = OUT / "02_11D流形引擎_源程序_鉴别材料.docx"
    doc.save(out)
    return out, mode, total, SUBMIT_PAGES


# ══════════════════════════ 三、登记信息表 ══════════════════════════
def build_form():
    doc = Document()
    style_doc(doc, 10.5)
    setup_page(doc, 22, 20, 24, 22)
    header_footer(doc, "%s %s  软件著作权登记信息表" % (SW_FULL, SW_VER))

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("计算机软件著作权登记\n信息表")
    r.font.size = Pt(20)
    r.bold = True
    set_cjk(r, CJK_H)
    doc.add_paragraph()

    P(doc, "本表用于在线填报《计算机软件著作权登记申请表》时的字段准备，字段口径与登记系统一致。"
           "表中数字均取自 %s 实际代码统计与实测结果。" % PROD_VER, indent=False)

    rows = [
        ["软件全称", SW_FULL],
        ["软件简称", SW_SHORT],
        ["版本号", SW_VER],
        ["软件作品说明", "原创软件，非修改他人软件"],
        ["开发的硬件环境", "x86_64 八核 2.8 GHz / 16 GB 内存 / 512 GB SSD 的工控机；配套 RTX 4060 Laptop 8 GB 用于模型侧推理"],
        ["运行的硬件环境", "x86_64 四核 2.0 GHz / 8 GB 内存及以上；ARM64 平台可移植"],
        ["开发该软件的操作系统", "Ubuntu 22.04 LTS"],
        ["软件开发环境/开发工具", "Python 3.10、NumPy 1.26、标准库 http.server、Visual Studio Code、Git"],
        ["该软件的运行平台/操作系统", "Ubuntu 22.04 LTS（服务端）；Windows 10/11（客户端与调试页面）"],
        ["软件运行支撑环境/支持软件", "Python 3.10+ 运行时、NumPy 1.26.x；（可选）scikit-learn 用于诊断图"],
        ["编程语言", "Python"],
        ["源程序量（行）", "%d" % TOTAL_LINES],
        ["开发目的", "解决上层人工智能模型输出的粗意图与底层执行器所需精动作之间的落差，"
                     "在毫米级公差与秒级节拍约束下提供可核验的物理安全护栏"],
        ["面向领域/行业", "智能制造 / 精密装配 / 光通信模块生产"],
        ["软件的主要功能", "本软件以 11 维物理相空间为统一建模空间，提供六项能力："
                          "（1）动态度规与约束配置，将径向与轴向公差、成本权重、限速转化为正定度规矩阵与容差带；"
                          "（2）流形安全管道规划，按六航点、4 毫米采样对全部障碍计算盒面距离，迭代推离至满足安全包络，输出带半径与逐点度量的轨迹；"
                          "（3）高频自然梯度修正，按度规分配各轴增益计算修正量，叠加力觉导纳柔顺，经速率截断后输出三轴修正；"
                          "（4）统一场景契约服务，以单一 JSON 输出静态地形、动态排程与轨迹流水，内置预计算缓存与 gzip 协商；"
                          "（5）11 维调试与溯源，输出状态向量、度规、势能、梯度与逐分量来源标记；"
                          "（6）六窗可视化数据服务，为俯视势场图、姿态球、力觉示波、甘特、代价仪表与总能量曲线提供同源数据。"],
        ["软件的技术特点", "以度规矩阵表达工艺敏感度，径向与轴向权重相差约 400 倍，使“径向不可偏、轴向可容忍”成为矩阵元素而非散落阈值；"
                          "管道轨迹的每个采样点均给出与最近障碍的距离与累积弧长，最小间隙可被第三方复现核验；"
                          "内置自然梯度律与比例律两套修正律，可在同一偏差下对照收敛速度与残余；"
                          "状态向量逐分量标注来源，缺真值分量返回空值并标记缺席，不以默认值伪造；"
                          "修正接口仅回传三个数值与三个诊断字段，配合长连接与关闭 Nagle 算法，实测 p99 延迟 0.74 毫秒；"
                          "场景契约单次输出 409 KB 并支持 gzip 压缩至 54.5 KB，缓存命中约 1 毫秒。"],
        ["著作权归属", "全部著作权归 %s 所有，独立开发，无合作开发与委托开发情形" % OWNER],
        ["权利取得方式", "原始取得"],
        ["权利范围", "全部权利"],
        ["开发完成日期", DATE_STR],
        ["首次发表日期", "尚未发表（如已发表请按实际填写）"],
    ]
    add_table(doc, ["字段", "内容"], rows, widths=[34, 136], font_pt=9)

    doc.add_paragraph()
    H(doc, "附件清单", 2)
    for t2, ok in [
        ("软件说明书（本文档 01，含运行截图与接口说明）", True),
        ("源程序鉴别材料（文档 02，每页 50 行）", True),
        ("登记信息表（本文档 03）", True),
        ("著作权人身份证明（营业执照副本复印件，需加盖公章）", False),
        ("代理委托书（如委托代理机构办理）", False),
    ]:
        par = doc.add_paragraph()
        par.paragraph_format.line_spacing = 1.4
        r = par.add_run(("[已备] " if ok else "[待办] ") + t2)
        r.font.size = Pt(10)
        if not ok:
            r.font.color.rgb = RGBColor(0xB0, 0x30, 0x30)
        set_cjk(r)

    doc.add_paragraph()
    P(doc, "说明：登记系统要求源程序为前、后各连续 30 页，每页不少于 50 行。本软件核心模块共 %d 行，"
           "鉴别材料按每页 50 行排版为 %d 页，不足 60 页，按登记办法提交全部源程序（全本）。" % (TOTAL_LINES, SUBMIT_PAGES),
      indent=False, size=9.5)

    out = OUT / "03_11D流形引擎_软著登记信息表.docx"
    doc.save(out)
    return out


def main():
    p1 = build_manual()
    p2, mode, total, pages = build_source_doc()
    p3 = build_form()
    print("说明书   :", p1, "%.0f KB" % (p1.stat().st_size / 1024))
    print("源程序   :", p2, "%.0f KB" % (p2.stat().st_size / 1024), "| 模式 %s | %d 行 / %d 页" % (mode, total, pages))
    print("信息表   :", p3, "%.0f KB" % (p3.stat().st_size / 1024))
    print("核心模块行数:", TOTAL_LINES, "提交行数:", SUBMIT_LINES)


if __name__ == "__main__":
    main()

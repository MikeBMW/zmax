#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build Word + PPT deliverables from docs/tray_system_design.md."""
import re, os, json, sys, subprocess
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Wedge, Circle, Rectangle
import matplotlib.font_manager as fm
from docx import Document
from docx.shared import Mm, Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pptx import Presentation
from pptx.util import Inches as PInches, Pt as PPt
from pptx.dml.color import RGBColor as PRGB
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from PIL import Image as PILImage

BASE = Path("/home/ubuntu/zmax/docs")
ASSETS = BASE / "assets"
ASSETS.mkdir(exist_ok=True)
MD = BASE / "tray_system_design.md"
FONT = "Noto Sans CJK SC"

# ---------------- assets ----------------
def make_architecture(path):
    fig, ax = plt.subplots(figsize=(14, 6.8), dpi=190)
    fig.patch.set_facecolor("white"); ax.set_xlim(0, 140); ax.set_ylim(0, 68); ax.axis("off")
    navy = "#0B2540"; teal = "#0E7C86"; blue = "#1F5F99"; amber = "#D9851F"; ink = "#15293D"
    def box(x, y, w, h, text, fc="#F4F8FB", ec=blue, fs=14, bold=True, tc=ink):
        p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6,rounding_size=1.6",
                           linewidth=1.6, edgecolor=ec, facecolor=fc, zorder=2)
        ax.add_patch(p)
        ax.text(x + w/2, y + h/2, text, ha="center", va="center", fontsize=fs,
                color=tc, fontweight="bold" if bold else "normal", linespacing=1.35, zorder=3,
                fontfamily=FONT)
    def arrow(x1, y1, x2, y2, color=navy, lw=1.8):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>",
                     mutation_scale=14, linewidth=lw, color=color, zorder=1))
    box(31, 57, 78, 8, "上层业务系统  MES / WMS / MCS  ·  COM-07 标准任务接口", fc="#EAF2FB", ec=navy, fs=15)
    arrow(70, 57, 70, 51.5, navy)
    box(23, 43, 94, 8, "MANI-09 多机协同调度器  ·  任务派单 / 时间窗 / 资源互斥锁", fc="#E7F5F6", ec=teal, fs=15)
    arrow(70, 43, 70, 37.5, teal)
    p = FancyBboxPatch((4, 3.5), 132, 33.5, boxstyle="round,pad=0.6,rounding_size=1.8",
                       linewidth=1.5, edgecolor="#9DB4C8", facecolor="#FBFDFE", linestyle="--", zorder=0)
    ax.add_patch(p)
    ax.text(8, 34.0, "单机双工作区 · MANI-08 双臂实时协同收口", fontsize=13, color=teal, fontweight="bold", fontfamily=FONT)
    box(10, 22.5, 34, 8.5, "MANI-11 盘搬运与调度\n满盘叠盘 / 空盘补充 / 尾盘停止", fc="#FFF6E8", ec=amber, fs=12.5)
    box(96, 22.5, 34, 8.5, "MANI-08 双臂协同\nR1+L4 / R1+L1 · 空间分区", fc="#EAF2FB", ec=blue, fs=12.5)
    box(46, 21.0, 46, 12.6, "SAF-01-A01 环视安全（增强 · 标配）\n头部前/后/左/右 4 相机 → BEV 360°\n人员 / 设备 / 地面障碍 / 本体碰撞约束\n减速 → 绕行 → 停止 · 统一安全闸", fc="#FDECEC", ec="#B03A2E", fs=10.2, tc="#7B1E18")
    ax.add_patch(FancyArrowPatch((92, 27.2), (96, 27.2), arrowstyle="<|-|>", mutation_scale=12, linewidth=1.5, color="#B03A2E", linestyle="--", zorder=2))
    ax.add_patch(FancyArrowPatch((69.5, 21.0), (69.5, 15.8), arrowstyle="-|>", mutation_scale=12, linewidth=1.5, color="#B03A2E", linestyle="--", zorder=2))
    ax.text(71.0, 18.2, "安全否决", fontsize=9.2, color="#B03A2E", fontweight="bold", fontfamily=FONT)
    chain = [
        (8.5, "sOBJ-02-04\n光模块位姿估计", "#F0F7FF", blue),
        (42.0, "MANI-05-02\n柔性抓取", "#F0FAF8", teal),
        (75.5, "MANI-03/04\n位置/姿态微调", "#F5F1FB", "#6B4FA3"),
        (105.5, "MANI-10\n自动翻转放料", "#FFF4EC", amber),
    ]
    for x, text, fc, ec in chain:
        box(x, 6.3, 28.5, 9.5, text, fc=fc, ec=ec, fs=12.5)
    for i in range(3):
        x1 = chain[i][0] + 28.5; x2 = chain[i+1][0]
        arrow(x1, 11.05, x2, 11.05, ink, lw=1.8)
    # status strip
    ax.text(70, 0.8, "当前 7 盘（scene_marvin_900）：红 4 → 绿 2 → 黄 1 · 30 槽/盘 · 210 件  |  SAF-01-A01 环视安全：头部 4 相机 → BEV 360°",
            ha="center", fontsize=11.2, color="#4B5F73", fontfamily=FONT)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.12, facecolor="white")
    plt.close(fig)

def make_bev_safety(path):
    import numpy as np
    fig = plt.figure(figsize=(8.6, 5.15), dpi=200)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0.025, 0.06, 0.56, 0.87])
    ax.set_xlim(0, 140); ax.set_ylim(0, 100); ax.set_aspect("equal"); ax.axis("off")
    ax.set_title("BEV 360° 环视安全（俯视示意 · 1 m 网格 / 5 cm 栅格）", fontsize=12.6, fontweight="bold",
                 color="#0B2540", fontfamily=FONT, pad=8)
    for x in range(0, 141, 20):
        ax.plot([x, x], [0, 100], color="#E5ECF3", lw=0.7, zorder=0)
    for y in range(0, 101, 20):
        ax.plot([0, 140], [y, y], color="#E5ECF3", lw=0.7, zorder=0)
    # tables / station blocks
    for (x, y, w, h, txt) in [(8, 62, 54, 28, "前工作台 / tray 区"), (8, 10, 54, 28, "后工作台 / 料盘区")]:
        ax.add_patch(Rectangle((x, y), w, h, fc="#F2F5F8", ec="#B8C7D6", lw=1.0, ls="--", zorder=0.5))
        ax.text(x + w / 2, y + h / 2, txt, ha="center", va="center", fontsize=8.9, color="#64788C", fontfamily=FONT)
    # camera wedges from head (robot at 70,50)
    for th1, th2, r, col, label, lx, ly in [
        (-45, 45, 66, "#1F5F99", "前 · Gemini 335\nDepth 90°", 122, 50),
        (135, 225, 66, "#1F5F99", "后 · Gemini 335\nDepth 90°", 18, 50),
        (45, 135, 34, "#0E7C86", "左 · Gemini 305\n88°", 70, 86),
        (-135, -45, 34, "#0E7C86", "右 · Gemini 305\n88°", 70, 14),
    ]:
        ax.add_patch(Wedge((70, 50), r, th1, th2, width=r, facecolor=col, alpha=0.13, edgecolor=col, lw=0.8, zorder=1))
        ax.text(lx, ly, label, ha="center", va="center", fontsize=8.5, color=col, fontfamily=FONT,
                bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="none", alpha=0.82), zorder=4)
    # safety envelopes
    ax.add_patch(Circle((70, 50), 24, fill=False, ec="#D9851F", lw=1.6, ls=(0, (5, 3)), zorder=3))
    ax.add_patch(Circle((70, 50), 12, fill=False, ec="#C0392B", lw=1.8, ls=(0, (4, 2)), zorder=3))
    ax.text(96.0, 63.0, "警告 1.2 m\n限速 ≤0.5 m/s", fontsize=8.2, color="#A25A0A", fontfamily=FONT)
    ax.text(88.0, 36.5, "停止 0.6 m\n停止/急停", fontsize=8.2, color="#A5281E", fontfamily=FONT)
    # robot body + heading
    ax.add_patch(Rectangle((59, 40), 22, 20, fc="#0B2540", ec="#0B2540", alpha=0.92, zorder=5))
    ax.text(70, 50, "机器人\n0.6×0.8m\n+膨胀0.25m", ha="center", va="center", fontsize=7.9, color="white", fontfamily=FONT, zorder=6)
    ax.annotate("", xy=(88, 50), xytext=(72, 50), arrowprops=dict(arrowstyle="-|>", color="#0B2540", lw=1.5), zorder=6)
    # obstacles
    obs = [(112, 78, "人员", "#C0392B", 6.0), (108, 22, "料车 / 障碍", "#D9851F", 7.0), (33, 30, "AGV", "#6B4FA3", 6.5)]
    for ox, oy, lab, col, rad in obs:
        ax.add_patch(Circle((ox, oy), rad, fc=col, ec=col, alpha=0.22, zorder=4))
        ax.add_patch(Circle((ox, oy), rad * 0.45, fc=col, ec=col, alpha=0.75, zorder=5))
        ax.text(ox, oy - rad - 3.0, lab, ha="center", va="top", fontsize=8.4, color=col, fontfamily=FONT)
    ax.text(4, 4, "图例：扇形=4 相机视场  |  橙虚线=警告包络  |  红虚线=停止包络  |  圆点+外圈=障碍物 + 安全膨胀",
            fontsize=7.9, color="#4B5F73", fontfamily=FONT)
    # right pipeline
    ax2 = fig.add_axes([0.65, 0.06, 0.34, 0.87])
    ax2.set_xlim(0, 100); ax2.set_ylim(0, 100); ax2.axis("off")
    ax2.set_title("处理链路（目标 10–15 Hz）", fontsize=12.6, fontweight="bold", color="#0B2540", fontfamily=FONT, pad=8)
    boxes = [
        (81.5, "① 输入 · 头部 4 相机", "前/后 335（90°）+ 左/右 305（88°）\nRGB-D → 时间同步 / 外参 / 帧龄"),
        (62.5, "② BEV 感知", "2D 检测 + 深度 → IPM / 3D 反投影\nBEV 栅格 5 cm：占用 / 高度 / 速度"),
        (43.5, "③ 碰撞风险评估", "障碍聚类/跟踪 + 安全膨胀 0.25 m\n距离 / TTC / 侵入预测 + 本体碰撞体"),
        (24.5, "④ 三级响应", "减速 ≤0.5 m/s → 绕行/限速 → 停止/急停\n按最近距离 & TTC 仲裁"),
        (5.5, "⑤ 安全收口", "SAF 安全闸否决底盘/双臂/升降指令\n日志 / 回放 / 相机丢失 → 安全停"),
    ]
    for y, title, body in boxes:
        p = FancyBboxPatch((3, y), 94, 14.2, boxstyle="round,pad=0.3,rounding_size=1.6",
                           linewidth=1.2, edgecolor="#9DB4C8", facecolor="#F7FAFC", zorder=2)
        ax2.add_patch(p)
        ax2.text(7, y + 10.6, title, fontsize=9.8, fontweight="bold", color="#0B2540", fontfamily=FONT, va="center")
        ax2.text(7, y + 5.2, body, fontsize=8.9, color="#33485C", fontfamily=FONT, va="center", linespacing=1.3)
    for y in [80.0, 61.0, 42.0, 23.0]:
        ax2.add_patch(FancyArrowPatch((50, y), (50, y - 4.2), arrowstyle="-|>", mutation_scale=10, lw=1.2, color="#0E7C86"))
    ax2.text(50, 0.2, "端到端 ≤100 ms · 急停输出 ≤50 ms", ha="center", fontsize=8.8, color="#7A8FA3", fontfamily=FONT)
    fig.savefig(path, bbox_inches="tight", pad_inches=0.10, facecolor="white")
    plt.close(fig)

def make_uph_chart(path):
    fig, ax = plt.subplots(figsize=(7.6, 4.4), dpi=190)
    fig.patch.set_facecolor("white")
    labels = ["配置1 标准摆盘（红）", "配置2 增加翻面（绿）", "配置3 带散热面（黄）"]
    vals = [1694, 720, 480]
    colors = ["#0E7C86", "#1F5F99", "#D9851F"]
    y = [2, 1, 0]
    bars = ax.barh(y, vals, height=0.5, color=colors, edgecolor="none")
    ax.set_yticks(y); ax.set_yticklabels(labels, fontsize=11.5, fontfamily=FONT)
    ax.set_xlim(0, 2000); ax.set_xlabel("实测 UPH（件/h，整线，900 教师实跑，含换盘）", fontsize=11, fontfamily=FONT)
    ax.tick_params(axis="x", labelsize=10)
    ax.grid(axis="x", linestyle="--", alpha=0.3); ax.set_axisbelow(True)
    ax.axvline(1741, color="#C0392B", linestyle="--", linewidth=1.6)
    ax.text(1741 + 25, 2.38, "参考基准 1741 件/h（外部参考线）", color="#C0392B", fontsize=9.5, fontweight="bold", fontfamily=FONT)
    for b, v in zip(bars, vals):
        ax.text(v + 25, b.get_y() + b.get_height()/2, f"{v} 件/h", va="center", fontsize=11.5,
                fontweight="bold", color="#15293D", fontfamily=FONT)
    for sp in ["top", "right", "left"]:
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", pad_inches=0.08, facecolor="white")
    plt.close(fig)

ARCH = ASSETS / "architecture.png"
UPH = ASSETS / "uph_chart.png"
BEV = ASSETS / "fig_bev_safety.png"
make_architecture(ARCH)
make_uph_chart(UPH)
make_bev_safety(BEV)
# 重新生成工位/相机/翻转电机布置图（真源常量在 make_tray_design_figs.py 内）
subprocess.run([sys.executable, str(BASE / "make_tray_design_figs.py")], check=True)
subprocess.run([sys.executable, str(BASE / "make_tray_gantt_fig.py")], check=True)
sys.path.insert(0, str(BASE.parent / "tools"))
from space_tray_scene_uph import BOM as BOM_ROWS  # noqa: E402

# ---------------- Word ----------------
def set_run_font(run, size=None, bold=None, color=None, font=FONT):
    run.font.name = font
    r = run._element.get_or_add_rPr()
    rf = r.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts"); r.append(rf)
    rf.set(qn("w:ascii"), font); rf.set(qn("w:hAnsi"), font); rf.set(qn("w:eastAsia"), font)
    if size is not None: run.font.size = Pt(size)
    if bold is not None: run.bold = bold
    if color is not None: run.font.color.rgb = RGBColor.from_string(color.lstrip("#"))

def style_font(style, size=None, bold=None, color=None):
    style.font.name = FONT
    rpr = style.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts"); rpr.append(rf)
    rf.set(qn("w:ascii"), FONT); rf.set(qn("w:hAnsi"), FONT); rf.set(qn("w:eastAsia"), FONT)
    if size is not None: style.font.size = Pt(size)
    if bold is not None: style.font.bold = bold
    if color is not None: style.font.color.rgb = RGBColor.from_string(color.lstrip("#"))

def add_inline(p, text, size=None, color=None, base_bold=False):
    # split inline markdown bold/code
    parts = re.split(r"(\*\*.*?\*\*|`.*?`)", text)
    for part in parts:
        if not part: continue
        if part.startswith("**") and part.endswith("**"):
            r = p.add_run(part[2:-2]); set_run_font(r, size=size, bold=True, color=color)
        elif part.startswith("`") and part.endswith("`"):
            r = p.add_run(part[1:-1]); set_run_font(r, size=(size or 10.5) - 0.5, color="#0B5560", font="Consolas")
        else:
            r = p.add_run(part); set_run_font(r, size=size, bold=base_bold, color=color)

def clean_md(text):
    text = text.replace("**", "").replace("`", "")
    return text.strip()

def shade_cell(cell, hexcolor):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexcolor); tcPr.append(shd)

def set_cell_margin(cell, top=60, bottom=60, left=90, right=90):
    tcPr = cell._tc.get_or_add_tcPr()
    mar = OxmlElement("w:tcMar")
    for k, v in (("top",top),("bottom",bottom),("left",left),("right",right)):
        el = OxmlElement(f"w:{k}"); el.set(qn("w:w"), str(v)); el.set(qn("w:type"), "dxa"); mar.append(el)
    tcPr.append(mar)

def add_page_field(par, instr):
    fld = OxmlElement("w:fldSimple"); fld.set(qn("w:instr"), instr)
    r = OxmlElement("w:r"); t = OxmlElement("w:t"); t.text = "1"; r.append(t); fld.append(r)
    par._p.append(fld)

def add_toc_line(doc, text, level=0):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Mm(5 * level)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(text); set_run_font(r, size=11 if level == 0 else 10, bold=(level == 0), color="#243B53")

def build_word():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.top_margin, sec.bottom_margin = Mm(20), Mm(18)
    sec.left_margin, sec.right_margin = Mm(20), Mm(18)
    sec.header_distance, sec.footer_distance = Mm(9), Mm(9)
    style_font(doc.styles["Normal"], size=10.5, color="#243B53")
    doc.styles["Normal"].paragraph_format.line_spacing = 1.28
    doc.styles["Normal"].paragraph_format.space_after = Pt(5)
    style_font(doc.styles["Heading 1"], size=16, bold=True, color="#0B2540")
    style_font(doc.styles["Heading 2"], size=12.5, bold=True, color="#0E7C86")
    style_font(doc.styles["Heading 3"], size=11.5, bold=True, color="#1F5F99")
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(16)
    doc.styles["Heading 1"].paragraph_format.space_after = Pt(7)
    doc.styles["Heading 2"].paragraph_format.space_before = Pt(11)
    doc.styles["Heading 2"].paragraph_format.space_after = Pt(4)
    # header
    hp = sec.header.paragraphs[0]; hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = hp.add_run("Z100FD 摆盘系统功能设计  ·  内部技术文档"); set_run_font(r, size=8.5, color="#7A8FA3")
    # footer page
    fp = sec.footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run("第 "); set_run_font(r, size=8.5, color="#7A8FA3")
    add_page_field(fp, "PAGE")
    r = fp.add_run(" 页 / 共 "); set_run_font(r, size=8.5, color="#7A8FA3")
    add_page_field(fp, "NUMPAGES")
    r = fp.add_run(" 页"); set_run_font(r, size=8.5, color="#7A8FA3")

    # Cover
    for _ in range(4): doc.add_paragraph()
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = p.add_run("Z100FD 摆盘系统"); set_run_font(r, size=30, bold=True, color="#0B2540")
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(6)
    r = p.add_run("功能设计 · 硬件布置与节拍/UPH 分析"); set_run_font(r, size=24, bold=True, color="#0E7C86")
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(14)
    r = p.add_run("基于 /space/tray/scene_marvin_900 当前场景（2026-12-24）"); set_run_font(r, size=13, color="#4B5F73")
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(26)
    r = p.add_run("功能编号覆盖：sOBJ-02-04 · SAF-01-A01 · MANI-05-02 · MANI-03 · MANI-04 · MANI-08 · MANI-09 · MANI-10 · MANI-11 · COM-07")
    set_run_font(r, size=10.5, color="#1F5F99")
    for line in ["版本口径：2026-12-24 当前态（scene_marvin_900）",
                 "场景：红 4 → 绿 2 → 黄 1（7 盘 / 210 件）；900 实跑 红 1694 / 绿 720 / 黄 480，整线 969 件/h",
                 "新增：SAF-01-A01 环视安全（头部 4 相机→BEV 360° 碰撞检测与避障）、HMI 显示与操作指引、机器人/头部相机三视图、全部相机位置角度、翻转电机位置、传感器/执行器布置、900实跑 UPH、甘特图、BOM（传感器11+执行器9+控制器4，含 Thor 控制器）",
                 "附件 Excel：docs/Z100FD_摆盘系统_甘特_UPH_BOM.xlsx（9 表：UPH/甘特/甘特拆解步骤/BOM清单等）",
                 "文档：docs/tray_system_design.md"]:
        p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(3)
        r = p.add_run(line); set_run_font(r, size=10, color="#4B5F73")
    doc.add_page_break()

    # TOC page
    p = doc.add_paragraph(); r = p.add_run("目录"); set_run_font(r, size=18, bold=True, color="#0B2540")
    p.paragraph_format.space_after = Pt(12)
    for item, lvl in [("1. 总览：三层架构", 0),
                      ("2. 功能逐项设计", 0),
                      ("   2.1 sOBJ-02-04 光模块位姿估计（图像）", 1),
                      ("   2.2 MANI-05-02 光模块柔性抓取", 1),
                      ("   2.3 MANI-03 位置微调", 1),
                      ("   2.4 MANI-04 姿态微调", 1),
                      ("   2.5 MANI-08 双臂协同", 1),
                      ("   2.6 MANI-09 多机动作协同", 1),
                      ("   2.7 MANI-10 自动翻转放料", 1),
                      ("   2.8 MANI-11 盘搬运与调度（桌面）", 1),
                      ("   2.9 COM-07 上位业务系统接口", 1),
                      ("   2.10 SAF-01-A01 环视安全：碰撞检测与避障（增强 · 标配）", 1),
                      ("3. 机器人、相机、翻转电机与工位硬件布置", 0),
                      ("   3.1 整机高度与安装基准（含机器人三视图）", 1),
                      ("   3.2 头部相机三视图与全部相机位置/角度", 1),
                      ("   3.3 翻转电机与长叉夹爪（2 台）位置方案", 1),
                      ("   3.4 整体传感器/执行器布置与工作区域外形尺寸", 1),
                      ("   3.5 HMI 当前显示", 1),
                      ("4. 节拍与 UPH 详细分析（scene_marvin_900 实跑：红1694/绿720/黄480，整线969）", 0),
                      ("   4.5 HMI 显示口径说明", 1),
                      ("5. 甘特图、UPH 与传感器/执行器 BOM（交付 Excel 附件）", 0),
                      ("   5.1 甘特图：7 盘 / 210 件实跑（14 段 / 780 s）", 1),
                      ("   5.2 传感器 BOM（11 项）", 1),
                      ("   5.3 执行器 BOM（9 项）", 1),
                      ("   5.4 控制器 / 算力 BOM（4 项，含 Thor 控制器）", 1),
                      ("6. 已具备/待补齐清单", 0)]:
        add_toc_line(doc, item, lvl)
    doc.add_page_break()

    lines = MD.read_text(encoding="utf-8").splitlines()
    i = 0
    title_done = False
    section_num = 0
    chart_added = True
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1; continue
        if line.startswith("```"):
            # skip architecture code block -> insert image
            i += 1
            while i < len(lines) and not lines[i].startswith("```"): i += 1
            i += 1
            p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(); run.add_picture(str(ARCH), width=Mm(168))
            cap = doc.add_paragraph(); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = cap.add_run("图 1  摆盘系统三层架构与单机双工作区（含 SAF-01-A01 环视安全）"); set_run_font(r, size=8.5, color="#7A8FA3")
            continue
        if line.startswith("# "):
            i += 1; continue
        if line.startswith("## "):
            h = line[3:].strip()
            p = doc.add_paragraph(style="Heading 1"); r = p.add_run(h); set_run_font(r, size=16, bold=True, color="#0B2540")
            i += 1; continue
        if line.startswith("### "):
            h = line[4:].strip()
            p = doc.add_paragraph(style="Heading 2"); r = p.add_run(h); set_run_font(r, size=12.5, bold=True, color="#0E7C86")
            i += 1; continue
        # markdown image: ![caption](relative path)
        m_img = re.match(r"^!\[(.*?)\]\((.*?)\)$", line.strip())
        if m_img:
            alt, rel = m_img.group(1), m_img.group(2)
            imgp = BASE / rel
            p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(4); p.paragraph_format.space_after = Pt(2)
            p.add_run().add_picture(str(imgp), width=Mm(168))
            cap = doc.add_paragraph(); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cap.paragraph_format.space_after = Pt(8)
            r = cap.add_run(alt); set_run_font(r, size=8.6, color="#5C7084")
            i += 1; continue
        # table
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i+1].strip()):
            headers = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            ncols = len(headers)
            table = doc.add_table(rows=1, cols=ncols)
            table.style = "Table Grid"; table.alignment = WD_TABLE_ALIGNMENT.CENTER
            widths = None
            if ncols == 6: widths = [40, 20, 42, 24, 18, 28]
            elif ncols == 7: widths = [16, 22, 20, 24, 24, 20, 20]
            elif ncols == 5: widths = [22, 46, 40, 24, 40]
            elif ncols == 4: widths = [22, 52, 46, 52]
            elif ncols == 3: widths = [26, 70, 70]
            # repeat header row on page breaks
            trPr = table.rows[0]._tr.get_or_add_trPr()
            tblHeader = OxmlElement("w:tblHeader"); tblHeader.set(qn("w:val"), "true"); trPr.append(tblHeader)
            for j, h in enumerate(headers):
                cell = table.rows[0].cells[j]; cell.text = ""
                p = cell.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = p.add_run(clean_md(h)); set_run_font(r, size=8.8, bold=True, color="FFFFFF")
                shade_cell(cell, "0B2540"); set_cell_margin(cell)
                if widths: cell.width = Mm(widths[j])
            for ri, row in enumerate(rows):
                cells = table.add_row().cells
                for j in range(ncols):
                    txt = row[j] if j < len(row) else ""
                    cell = cells[j]; cell.text = ""
                    p = cell.paragraphs[0]
                    add_inline(p, txt, size=8.4, color="#243B53")
                    if widths: cell.width = Mm(widths[j])
                    set_cell_margin(cell)
                    if ri % 2 == 1: shade_cell(cell, "F2F6FA")
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
            # add chart once after first 6-col metrics table
            if ncols == 6 and not chart_added:
                chart_added = True
                p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.add_run().add_picture(str(UPH), width=Mm(122))
                cap = doc.add_paragraph(); cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = cap.add_run("图 2  三套配置实测 UPH（scene_marvin_900 教师实跑 7 盘/210 件，整线 969 件/h）"); set_run_font(r, size=8.5, color="#7A8FA3")
            continue
        if line.startswith("- "):
            txt = line[2:].strip()
            is_sub = False
            p = doc.add_paragraph(); p.paragraph_format.left_indent = Mm(4)
            p.paragraph_format.space_after = Pt(3)
            r = p.add_run("• "); set_run_font(r, size=10.5, color="#0E7C86", bold=True)
            add_inline(p, txt, size=10.2)
            i += 1; continue
        if re.match(r"^\s+\d+\)", line):
            txt = line.strip()
            p = doc.add_paragraph(); p.paragraph_format.left_indent = Mm(10)
            p.paragraph_format.space_after = Pt(3)
            add_inline(p, txt, size=10.0)
            i += 1; continue
        if re.match(r"^\s+- ", line):
            txt = re.sub(r"^\s+- ", "", line).strip()
            p = doc.add_paragraph(); p.paragraph_format.left_indent = Mm(10)
            p.paragraph_format.space_after = Pt(3)
            r = p.add_run("– "); set_run_font(r, size=10, color="#7A8FA3")
            add_inline(p, txt, size=10.0)
            i += 1; continue
        # normal paragraph (maybe description lines)
        txt = line.strip()
        p = doc.add_paragraph()
        add_inline(p, txt, size=10.2)
        i += 1
    out = BASE / "tray_system_design.docx"
    doc.save(out)
    print("DOCX", out, out.stat().st_size)

# ---------------- PPT ----------------
SW, SH = 13.333, 7.5
C_NAVY = PRGB(0x0B, 0x25, 0x40)
C_TEAL = PRGB(0x0E, 0x7C, 0x86)
C_BLUE = PRGB(0x1F, 0x5F, 0x99)
C_AMBER = PRGB(0xD9, 0x85, 0x1F)
C_INK = PRGB(0x1B, 0x2E, 0x42)
C_MUTED = PRGB(0x5C, 0x70, 0x84)
C_BG = PRGB(0xF6, 0xF9, 0xFC)
C_WHITE = PRGB(0xFF, 0xFF, 0xFF)
C_LINE = PRGB(0xD8, 0xE3, 0xED)

def set_font(run, size, bold=False, color=C_INK, name=FONT):
    run.font.name = name; run.font.size = PPt(size); run.font.bold = bold
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {}); rPr.append(ea)
    ea.set("typeface", name)

def add_slide_blank(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.background.fill; bg.solid(); bg.fore_color.rgb = C_WHITE
    return s

def add_topbar(s, title, kicker=None, num=None):
    # thin accent bar
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, PInches(0), PInches(0), PInches(0.18), PInches(7.5))
    bar.fill.solid(); bar.fill.fore_color.rgb = C_TEAL; bar.line.fill.background()
    if kicker:
        tb = s.shapes.add_textbox(PInches(0.62), PInches(0.35), PInches(10.8), PInches(0.32))
        p = tb.text_frame.paragraphs[0]
        r = p.add_run(); r.text = kicker; set_font(r, 11, True, C_TEAL)
    tb = s.shapes.add_textbox(PInches(0.6), PInches(0.66), PInches(11.7), PInches(0.62))
    p = tb.text_frame.paragraphs[0]
    r = p.add_run(); r.text = title; set_font(r, 27, True, C_NAVY)
    if num is not None:
        tb = s.shapes.add_textbox(PInches(12.1), PInches(7.04), PInches(0.8), PInches(0.25))
        p = tb.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.RIGHT
        r = p.add_run(); r.text = f"{num:02d}"; set_font(r, 9, False, C_MUTED)

def add_para_box(s, x, y, w, h, items, size=16, color=C_INK, spacing=6, bullet=True):
    tb = s.shapes.add_textbox(PInches(x), PInches(y), PInches(w), PInches(h))
    tf = tb.text_frame; tf.word_wrap = True
    tf.margin_left = tf.margin_right = PInches(0.02); tf.margin_top = tf.margin_bottom = PInches(0.02)
    first = True
    for item in items:
        if isinstance(item, tuple):
            text, kw = item
        else:
            text, kw = item, {}
        text = text.replace("`", "")
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        p.space_after = PPt(kw.get("spacing", spacing)); p.line_spacing = kw.get("line_spacing", 1.18)
        if kw.get("align") == "center": p.alignment = PP_ALIGN.CENTER
        if bullet and kw.get("bullet", True):
            r = p.add_run(); r.text = "•  "; set_font(r, kw.get("size", size), True, kw.get("accent", C_TEAL))
        # inline bold split
        parts = re.split(r"(\*\*.*?\*\*)", text)
        for part in parts:
            if not part: continue
            is_bold = part.startswith("**") and part.endswith("**")
            txt = part[2:-2] if is_bold else part
            r = p.add_run(); r.text = txt
            set_font(r, kw.get("size", size), kw.get("bold", False) or is_bold, kw.get("color", color))
    return tb

def add_card(s, x, y, w, h, title=None, body=None, accent=C_TEAL, fill=PRGB(0xF7,0xFA,0xFC), title_size=16, body_size=13, tag=None):
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, PInches(x), PInches(y), PInches(w), PInches(h))
    box.fill.solid(); box.fill.fore_color.rgb = fill; box.line.color.rgb = C_LINE; box.line.width = PPt(1)
    box.shadow.inherit = False
    # accent strip left
    strip = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, PInches(x), PInches(y), PInches(0.09), PInches(h))
    strip.fill.solid(); strip.fill.fore_color.rgb = accent; strip.line.fill.background()
    tx = x + 0.22
    if title:
        tb = s.shapes.add_textbox(PInches(tx), PInches(y + 0.13), PInches(w - 0.32), PInches(0.36))
        p = tb.text_frame.paragraphs[0]
        r = p.add_run(); r.text = title; set_font(r, title_size, True, C_NAVY)
        if tag:
            tb2 = s.shapes.add_textbox(PInches(x + w - 1.18), PInches(y + 0.17), PInches(1.02), PInches(0.26))
            p2 = tb2.text_frame.paragraphs[0]; p2.alignment = PP_ALIGN.CENTER
            r2 = p2.add_run(); r2.text = tag; set_font(r2, 9.5, True, accent)
    if body:
        yy = y + (0.58 if title else 0.14)
        hh = h - (0.68 if title else 0.22)
        add_para_box(s, tx, yy, w - 0.34, hh, body, size=body_size, spacing=5)

def add_table(s, x, y, w, h, headers, rows, col_widths=None, font=11, header_font=11):
    shape = s.shapes.add_table(len(rows)+1, len(headers), PInches(x), PInches(y), PInches(w), PInches(h))
    tbl = shape.table
    if col_widths:
        for i, cw in enumerate(col_widths): tbl.columns[i].width = PInches(cw)
    for j, htxt in enumerate(headers):
        cell = tbl.cell(0, j); cell.text = ""
        cell.fill.solid(); cell.fill.fore_color.rgb = C_NAVY
        cell.margin_left = cell.margin_right = PInches(0.08); cell.margin_top = cell.margin_bottom = PInches(0.05)
        p = cell.text_frame.paragraphs[0]
        r = p.add_run(); r.text = htxt; set_font(r, header_font, True, C_WHITE)
    for i, row in enumerate(rows, 1):
        for j, val in enumerate(row):
            cell = tbl.cell(i, j); cell.text = ""
            cell.fill.solid(); cell.fill.fore_color.rgb = C_WHITE if i % 2 else PRGB(0xF1,0xF6,0xFA)
            cell.margin_left = cell.margin_right = PInches(0.08); cell.margin_top = cell.margin_bottom = PInches(0.045)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            parts = re.split(r"(\*\*.*?\*\*)", str(val).replace("`", ""))
            for part in parts:
                if not part: continue
                b = part.startswith("**") and part.endswith("**")
                r = p.add_run(); r.text = part[2:-2] if b else part
                set_font(r, font, b, C_INK)
    return tbl

def add_picture_fit(s, path, x, y, w, h):
    """Place image inside box (inches), keep aspect ratio, centered."""
    iw, ih = PILImage.open(str(path)).size
    ar = iw / ih
    if w / h > ar:
        ph, pw = h, h * ar
    else:
        pw, ph = w, w / ar
    px = x + (w - pw) / 2; py = y + (h - ph) / 2
    return s.shapes.add_picture(str(path), PInches(px), PInches(py), width=PInches(pw), height=PInches(ph))

def build_ppt():
    prs = Presentation(); prs.slide_width = PInches(SW); prs.slide_height = PInches(SH)
    n = 0

    # 1 cover
    n += 1; s = add_slide_blank(prs)
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid(); bg.fill.fore_color.rgb = C_NAVY; bg.line.fill.background()
    acc = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, PInches(0.75), PInches(1.55), PInches(1.15), PInches(0.08))
    acc.fill.solid(); acc.fill.fore_color.rgb = C_TEAL; acc.line.fill.background()
    tb = s.shapes.add_textbox(PInches(0.75), PInches(1.85), PInches(11.5), PInches(1.1))
    r = tb.text_frame.paragraphs[0].add_run(); r.text = "Z100FD 摆盘系统"; set_font(r, 40, True, C_WHITE)
    tb = s.shapes.add_textbox(PInches(0.75), PInches(2.92), PInches(11.5), PInches(0.8))
    r = tb.text_frame.paragraphs[0].add_run(); r.text = "功能设计 · 硬件布置与节拍 / UPH 分析"; set_font(r, 29, True, PRGB(0x7F,0xE3,0xE8))
    tb = s.shapes.add_textbox(PInches(0.78), PInches(4.0), PInches(11.3), PInches(0.55))
    r = tb.text_frame.paragraphs[0].add_run(); r.text = "基于 /space/tray/scene_marvin_900 当前场景（2026-12-24）"; set_font(r, 16, False, PRGB(0xC9,0xD8,0xE6))
    tb = s.shapes.add_textbox(PInches(0.78), PInches(5.35), PInches(11.5), PInches(1.1))
    tf = tb.text_frame; tf.word_wrap = True
    for k, line in enumerate(["功能覆盖：sOBJ-02-04 · SAF-01-A01 · MANI-05-02 · MANI-03 · MANI-04 · MANI-08 · MANI-09 · MANI-10 · MANI-11 · COM-07",
                              "7 盘 / 210 件：红 4（不翻面）→ 绿 2（翻面）→ 黄 1（带散热片 / 薄片夹）",
                              "新增：SAF-01-A01 环视安全（头部 4 相机→BEV 360° 碰撞检测与避障）· HMI · 三视图 · 相机/翻转/布置 · 900 实跑 UPH"]):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        p.space_after = PPt(4)
        r = p.add_run(); r.text = line; set_font(r, 11.5 if k < 2 else 10, False, PRGB(0x8F,0xA7,0xBC))
    tb = s.shapes.add_textbox(PInches(11.85), PInches(7.02), PInches(0.9), PInches(0.25))
    p = tb.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.RIGHT
    r = p.add_run(); r.text = "01"; set_font(r, 9, False, PRGB(0x6F,0x88,0x9E))

    # 2 contents / main line
    n += 1; s = add_slide_blank(prs); add_topbar(s, "核心业务主线：感知 → 微操 → 集群协同 + 安全贯穿", "CONTENTS / OVERVIEW", n)
    layers = [
        ("第一层  感知与输入", "sOBJ-02-04", "2D/3D 视觉融合，输出 6D 绝对位姿、形态与安全抓取点", C_BLUE),
        ("第二层  单体微操技能", "MANI-05-02 / 03 / 04 / 08 / 10", "柔性抓取、亚毫米微调、双臂协同、自动翻转放料", C_TEAL),
        ("第三层  全局统筹协同", "MANI-09 / 11 / COM-07", "多机调度、盘搬运与补盘、MES/WMS/MCS 标准接口", C_AMBER),
        ("贯穿层  环视安全（增强 · 标配）", "SAF-01-A01", "头部前/后/左/右 4 相机 → BEV 360° → 碰撞检测 → 减速 / 绕行 / 停止", PRGB(0xB0,0x3A,0x2E)),
    ]
    for i, (layer, ids, desc, col) in enumerate(layers):
        y = 1.40 + i * 1.27
        add_card(s, 0.65, y, 12.0, 1.05, None, None, accent=col, fill=PRGB(0xF8,0xFB,0xFD))
        tb = s.shapes.add_textbox(PInches(0.9), PInches(y + 0.12), PInches(3.75), PInches(0.32))
        r = tb.text_frame.paragraphs[0].add_run(); r.text = layer; set_font(r, 15.5, True, C_NAVY)
        tb = s.shapes.add_textbox(PInches(0.9), PInches(y + 0.54), PInches(3.75), PInches(0.34))
        r = tb.text_frame.paragraphs[0].add_run(); r.text = ids; set_font(r, 11.5, True, col)
        tb = s.shapes.add_textbox(PInches(4.65), PInches(y + 0.46), PInches(7.6), PInches(0.44))
        r = tb.text_frame.paragraphs[0].add_run(); r.text = desc; set_font(r, 11.2, False, C_MUTED)
    add_para_box(s, 0.7, 6.72, 12.0, 0.4, ["当前场景（scene_marvin_900）：红 4 → 绿 2 → 黄 1，30 槽/盘，共 210 件；前 6 盘满盘换盘，第 7 盘满后停止。"],
                 size=10.8, bullet=False, color=C_MUTED, spacing=0)

    # 3 architecture
    n += 1; s = add_slide_blank(prs); add_topbar(s, "系统总览：三层架构与单机双工作区（含 SAF-01-A01 环视安全）", "SYSTEM ARCHITECTURE · SAFETY ENVELOPE", n)
    s.shapes.add_picture(str(ARCH), PInches(0.68), PInches(1.34), width=PInches(11.95))

    # 4 SAF-01-A01 function + BEV figure
    n += 1; s = add_slide_blank(prs); add_topbar(s, "SAF-01-A01 环视安全：头部 4 相机 BEV 碰撞检测与避障", "SAF-01-A01  ·  增强 · 标配  ·  复用头部前/后/左/右相机（Gemini 335×2 + 305×2）", n)
    add_picture_fit(s, BEV, 0.50, 1.38, 7.45, 3.95)
    add_card(s, 8.05, 1.38, 4.73, 1.83, "功能描述", [
        "**4 相机 RGB-D → BEV 360°**：时间同步/外参 → 5cm 栅格（占用/高度/速度）",
        "**约束对象**：人员/设备/地面障碍/料车 + 机器人本体/双臂/翻转电机；减速→绕行→停止",
        "**统一安全闸**：否决底盘/双臂/升降；相机丢失/帧龄/过载 → fail-safe 安全停",
    ], accent=PRGB(0xB0,0x3A,0x2E), body_size=9.2, tag="增强·标配")
    add_card(s, 8.05, 3.35, 4.73, 1.95, "系统框架位置与边界", [
        "**贯穿层**：与 MANI-03/04/08/09/11 并行、最高优先级；不替代急停/安全光幕",
        "**视场**：前/后 335 0.3–3.0m、左/右 305 0.29–1.5m；0.3m 内胸前 435 / 环视 D435 / 急停补盲",
        "**算力**：Thor/Orin；BEV ≥10Hz、端到端 ≤100ms；当前新增设计，待接真机 4 相机流",
    ], accent=C_TEAL, body_size=9.2, tag="贯穿层")
    add_card(s, 0.55, 5.48, 12.23, 1.30, "输入 → 处理 → 输出（功能契约）", [
        "**输入**：4 路 RGB-D 帧 `{camera_id, ts, frame_age_ms, rgb, depth, K, T_base_cam}`；**输出**：`{obstacles[], risk{min_dist_m,ttc_s,zone}, action{speed_limit_mps,stop_requested}, degraded, latency_ms}`",
        "**处理**：2D 检测+深度 → IPM/3D 反投影 → BEV 5cm 栅格 → 障碍聚类/跟踪 → 安全膨胀 0.25m + 本体包络 → 距离/TTC 风险 → 三级响应 → 安全闸",
    ], accent=C_BLUE, body_size=8.9, tag="契约")

    # 5 SAF-01-A01 test metrics
    n += 1; s = add_slide_blank(prs); add_topbar(s, "SAF-01-A01 测试验证指标：感知 / 决策 / 执行 / 失效保护", "TEST & VALIDATION  ·  设计验收指标（待真机/场景实测回填）", n)
    headers_m = ["类别", "指标", "验收阈值（设计目标）", "测试方法 / 场景"]
    rows_m = [
        ["覆盖", "360° 水平覆盖 / 近场盲区", "前/后 0.3–3.0m、左/右 0.29–1.5m；0.3m 内由胸前 435 / 环视 D435 / 急停补盲", "4 相机 FOV 标定 + 地面网格覆盖测试"],
        ["实时性", "BEV 更新率 / 端到端延迟", "BEV ≥10Hz；相机→安全决策 ≤100ms；急停输出 ≤50ms", "时间戳打点 / 硬件在环"],
        ["检测", "人员/设备/地面障碍召回率", "召回 ≥99.5%；误报 ≤1 次/8h；遮挡 ≤30% 仍可检出", "场景回放 + 真人/假人/料车注入"],
        ["定位", "BEV 障碍物位置 / 速度误差", "0.3–3m：位置误差 ≤5cm（1σ）；动态速度误差 ≤0.2m/s", "全站仪 / 动捕 / 已知靶标对比"],
        ["决策", "三级响应正确率", "减速/绕行/停止按阈值触发；响应正确率 ≥99%；无效急停 ≤0.1%", "故障注入：人员闯入 / 障碍横穿 / 静止 / 遮挡"],
        ["安全", "碰撞次数 / 停止距离", "1000 次注入 0 碰撞；1.0m/s 时停止距离 ≤0.15m（含响应）", "低速滑台 / 实机空跑（先仿真后真机）"],
        ["失效", "相机丢失 / 帧龄 / 算力过载", "任一路失效 ≤100ms 检测；fail-safe 安全停；不得静默降级", "拔线 / 遮镜 / 延迟注入 / CPU 压测"],
        ["稳定性", "长时间运行", "8h 连续运行无重启；CPU/GPU 占用 ≤70%；日志可回放", "8h 烤机 + 日志抽查"],
        ["合规", "安全链独立性", "环视安全为增强层，不替代急停/安全光幕；安全回路独立", "安全评审 + 现场验收"],
    ]
    add_table(s, 0.55, 1.50, 12.23, 5.25, headers_m, rows_m, col_widths=[0.85, 2.25, 4.18, 4.95], font=9.0, header_font=9.6)
    add_para_box(s, 0.65, 6.95, 11.9, 0.34, ["口径：以上为新增 SAF-01-A01 的设计验收阈值；当前场景已有 RIGID/逻辑碰撞与急停接口，BEV 软件与真机 4 路相机流待接，实测后回填。"],
                 size=9.8, bullet=False, color=C_MUTED, spacing=0)

    # 4 hardware heights + cameras
    n += 1; s = add_slide_blank(prs); add_topbar(s, "硬件定义（一）：机器人高度与头部/胸前相机", "HEIGHT · CAMERAS · FOV · 35° / 40° 俯角", n)
    add_card(s, 0.62, 1.5, 5.15, 5.4, "整机高度与安装基准", [
        "**整机高度 1570mm**（地面 0..1570）；台面高 **750mm**，台面以上 820mm",
        "**头部** 180×300×200mm，z=1370..1570；头相机光心 **z=1500mm**",
        "**胸前 Gemini 435** z=1100（台面上 350mm），机身正面 x=75，下俯 **40°**",
        "**肩关节轴高 z=1290mm**；左右肩座中心 y≈±146mm",
        "**立柱** 150×200×990 @(80,250)；**底盘** 600×800×70 + 4 支腿（约 744×814）",
        "基准：台面 z=0；翻转电机叉轴 z=200；待机 TCP z≈930",
        "全部来自 scene 几何 / URDF 真源；真机安装后需复核",
    ], accent=C_BLUE, body_size=11.1)
    add_card(s, 5.9, 1.5, 6.85, 5.4, "头部相机总成（4 只）+ 胸前相机：当前 35° / 40°", [
        "**前/后视 Gemini 335** 90×25×30；Depth 90×65° / RGB 86×55°；x=±90,z=1500，光轴 ±X，**下俯 35°**；观察 **0.31–3m**（光轴落点 1.07m）",
        "**左/右侧视 Gemini 305** 42×42×23；Depth 88×65° / RGB 94×68°；y≈±144,z=1500，光轴 ±Y，**下俯 35°**；近场 **0.29–1.5m**（原水平已改朝外下倾）",
        "**胸前 Gemini 435** 浅色平面嵌入机身（不凸出、不画角度）；x=75,y=0,z=1100，+X，**下俯 40°**；近场 **0.13–1.2m**；HMI ② 胸前",
        "**环前/环后 D435** 90×25×25，FOV 87×58°；台面以上 z=453，x=±86，光轴 ±X，**下俯 35°**；观察 0.22–1.5m；HMI ⑥⑦",
        "**顶视 88° 合成 / 腕部 eye-in-hand** 为 HMI ③ 与仿真辅助；真机腕部相机型号与外参待接",
        "近台面定位由 胸前 435 + 环视 D435 + 顶视/腕部 + 场景真值 oracle 承担；头 335 负责外沿/人员通道",
    ], accent=C_TEAL, body_size=10.6)

    # 5 robot three-view + work area envelope
    n += 1; s = add_slide_blank(prs); add_topbar(s, "机器人三视图与工作区域外形尺寸", "ROBOT THREE-VIEW · WORK ENVELOPE · mm 真源", n)
    add_picture_fit(s, ASSETS / "fig_robot_threeview.png", 0.55, 1.35, 7.65, 2.72)
    add_card(s, 8.38, 1.4, 4.38, 5.55, "尺寸 / 工作范围（scene 真源）", [
        "**整机高 1570mm**；台面 750mm；台面上方 820mm",
        "**头部** 180×300×200 @z=1370..1570；头相机光心 z=1500",
        "**胸前 435** x=75,y=0,z=1100，下俯 40°（浅色嵌入）",
        "**底盘** 600×800×70；4 支腿 84×84 @±330/±365；含支腿约 744×814",
        "**工作桌区 1500×1600**：前黄桌 600×1600 @x=530；后灰桌 @x=−370；桌净距 300",
        "**整体占地（含 4 台架子车）约 2150×1950**：架子车 600×450×750 @x=−1020，y=−500/0/500/1000",
        "**900 仿真上限**：平移 1700mm/s、关节 3.1rad/s（真机前须核对手册）",
    ], accent=C_TEAL, body_size=11.0)
    add_card(s, 0.55, 4.35, 7.65, 1.95, "三视图说明（主视 / 俯视 / 左视）", [
        "主视：头 180×300×200、光心 z=1500、肩轴 z=1290、立柱 150×200×990、底盘 600×800×70",
        "俯视：前后桌 600×1600、间距 300、机器人 x=80 居中、肩宽 y≈±146",
        "左视：整机高度 1570、台面以上 820、头部与立柱/颈部比例按真源；胸前 435 在 z=1100 正面嵌入",
    ], accent=C_BLUE, body_size=11.2)

    # 6 head camera three-view
    n += 1; s = add_slide_blank(prs); add_topbar(s, "头部相机三视图：Gemini 335×2 + 305×2 + 胸前 435", "HEAD CAMERA ×4 + CHEST · 35° / 40° · FOV / 观察区", n)
    add_picture_fit(s, ASSETS / "fig_head_camera_threeview.png", 0.55, 1.32, 12.2, 3.5)
    cards = [
        ("头部前 / 后视  Gemini 335", [
            "90×25×30mm；Depth 90×65°，RGB 86×55°",
            "x=±90,y=0,z=1500；+X / −X，**下俯 35°**",
            "台面以上 0.31–3m；光轴落点 1.07m",
            "前桌远端 / 对向车 / 人员通道；HMI 环后取环后视角",
        ], C_BLUE),
        ("头部左 / 右侧视  Gemini 305", [
            "42×42×23mm；Depth 88×65°，RGB 94×68°",
            "y≈±144,z=1500；±Y，**朝外+下倾 35°**",
            "侧向近场 0.29–1.5m：人员 / 防夹 / 治具高位",
            "HMI ④ 左侧 / ⑤ 右侧；不承担台面件 6D 定位",
        ], C_TEAL),
        ("胸前  Gemini 435（新增）", [
            "浅色平面嵌入机身正面 x=75，不凸出、不画角度",
            "x=75,y=0,z=1100；+X，**下俯 40°**；FOV 约 87×58°",
            "台面近场 0.13–1.2m；光轴落点 0.42m",
            "HMI ② 原名“前视”改为“胸前”",
        ], C_AMBER),
    ]
    for i, (ttl, lines, col) in enumerate(cards):
        add_card(s, 0.55 + i * 4.08, 4.95, 3.88, 1.95, ttl, lines, accent=col, body_size=9.9, title_size=14)

    # 7 all cameras layout
    n += 1; s = add_slide_blank(prs); add_topbar(s, "所有相机位置与角度总图（头部 / 胸前 / 环视 / 腕部）", "CAMERA LAYOUT · X–Y PLAN + X–Z ELEVATION · 前/后/侧 35° · 胸前 40° · 环视 35°", n)
    add_picture_fit(s, ASSETS / "fig_camera_layout.png", 0.35, 1.30, 12.65, 5.78)

    # 5 flip motor hardware
    n += 1; s = add_slide_blank(prs); add_topbar(s, "硬件定义（二）：翻转电机与前后双叉夹爪", "FLIP MOTOR ×2  ·  EPAS 一体化伺服", n)
    add_card(s, 0.62, 1.5, 5.95, 3.45, "flipN（左 / +Y，前后双叉）", [
        "安装 **fork_axis [91, 980, 200]**，yaw 0°，叉指沿 +X",
        "电机 **EPAS 一体化伺服** 150×82×82mm，卧式平躺；本体**下沉 −90mm**（中心 z≈110）让出后叉通道",
        "**前后双叉**：前叉夹持中心 x=211 / 叉尖 231；后叉夹持中心 x=−29 / 叉尖 −49",
        "每副 2 指 100×34×22mm；开档 90mm，夹紧 gap 24mm；同步带 12mm",
        "底板 160×120×12 + 低底块 140×86，4×M8（x[-69,91], y[920,1040]）",
    ], accent=C_AMBER, body_size=11.3)
    add_card(s, 6.76, 1.5, 5.95, 3.45, "flipS（右 / −Y，单前叉）", [
        "安装 **fork_axis [91, −489, 200]**，yaw 0°，叉指沿 +X",
        "同型号 **EPAS 一体化伺服** 150×82×82mm；本体 center z=200（不下沉）",
        "**单前叉**：夹持中心 x=211 / 叉尖 231；夹持对象 149.7×22.58×10mm",
        "轴毂 φ84×26、6×M6 @PCD70；夹持板 40×68×8；底板 160×120×12 + 4×M8",
        "左右模块中心均落 X 旋转轴；θ 0..180°，默认 90° 水平",
    ], accent=C_TEAL, body_size=11.3)
    add_card(s, 0.62, 5.12, 12.09, 1.8, "共同电气/控制与节拍定义", [
        "输出轴 = X 轴，与两叉中心线重合；翻转只改滚转角，模块中心不甩动；最大扭矩/额定电流按负载惯量选型（铭牌待现场确认）",
        "控制：0–180° 位置模式；原点 + 双限位 + 使能/抱闸/电流反馈；EtherCAT 或脉冲+方向，以 Thor 控制器手册确认",
        "节拍（场景演示 ×3）：正翻 **167ms**、回零 **140ms**、最短 60ms、手动预览 533ms；工程真机需按惯量设角加速度/限位保护",
    ], accent=C_BLUE, body_size=11.4)

    # 8 flip motor layout scheme
    n += 1; s = add_slide_blank(prs); add_topbar(s, "翻转电机位置方案：flipS 单前叉 / flipN 前后双叉", "FLIP MOTOR LAYOUT · EPAS 150×82×82 · AXIS z=200", n)
    add_picture_fit(s, ASSETS / "fig_flip_motor_layout.png", 0.4, 1.35, 8.55, 5.2)
    add_card(s, 9.15, 1.38, 3.68, 5.6, "位置 / 尺寸方案", [
        "**flipS（右/−Y）**：fork_axis [91,−489,200]，yaw 0°，+X 单前叉",
        "**flipN（左/+Y）**：fork_axis [91,980,200]，yaw 0°，+X 前后双叉",
        "**叉轴高 z=200mm**（台面以上）；安装于中间夹桌 ±Y 填充板",
        "**前叉**：夹持中心 x=211 / 叉尖 x=231",
        "**flipN 后叉**：夹持中心 x=−29 / 叉尖 x=−49",
        "**电机本体**：EPAS 150×82×82 卧式；flipN 下沉 center z≈110（让出后叉通道），flipS 中心 z=200",
        "**底板** 160×120×12 + 低底块，4×M8；轴毂 φ84×26、法兰 φ96×10",
        "**夹持对象** 149.7×22.58×10，中心落 X 轴；开档 90 / gap 24 / 长指 100×34×22",
        "**行程** θ0..180° 默认90°；演示正翻167ms、回零140ms；真机需按惯量设保护",
    ], accent=C_AMBER, body_size=10.1)

    # 9 station sensor/actuator layout
    n += 1; s = add_slide_blank(prs); add_topbar(s, "整体传感器 / 执行器布置与工作区域外形尺寸", "STATION LAYOUT · SENSORS / ACTUATORS · WORK AREA", n)
    add_picture_fit(s, ASSETS / "fig_station_layout.png", 0.4, 1.35, 5.65, 5.35)
    add_card(s, 6.25, 1.38, 6.62, 5.6, "布置方案与外形尺寸（mm）", [
        "**工作桌区 1500×1600**（x−670..830，y−550..1050）；前黄桌 600×1600 @x=530；后灰桌 @x=−370；净距 300",
        "**整体占地含 4 台三层架子车约 2150×1950**（x−1320..830，y−725..1225）；架子车 600×450×750 @x=−1020，y=−500/0/500/1000",
        "**机器人**：中心 (80,250)；底盘 600×800×70 + 4 支腿；总高 1570；地面 −750 / 台面 0",
        "**相机**：头 335×2（±X）+ 305×2（±Y）全 35°；胸前 435 40°；环前/环后 D435×2 35°；顶视/腕部仿真预留",
        "**执行器**：M6S 双臂×2；单吸盘 S（右）+ 四吸盘 Q（左）+ 薄片夹 T；三工位换夹治具 R/L 180×460×12 @x=415；flipS/flipN 翻转电机×2",
        "**载具/工件**：Tray 545×380（30 槽）；方盘 315×230×40；模块 149.7×22.58×10；黄散热片 64×18×8",
        "**待接传感器/执行器**：安全光幕、急停、关节限位、真空压力、薄片夹力控（当前仿真以逻辑碰撞/行程限位替代）",
    ], accent=C_TEAL, body_size=10.7)

    # 10 HMI display
    n += 1; s = add_slide_blank(prs); add_topbar(s, "HMI 当前显示与操作指引：默认接入 scene_marvin_900", "HMI OVERVIEW · 6 CAMERA VIEWS · 3-COLOR UPH · UX GUIDE", n)
    add_picture_fit(s, ASSETS / "fig_hmi_display.png", 0.45, 1.35, 8.45, 3.75)
    add_card(s, 9.1, 1.38, 3.72, 5.6, "HMI 要点（/space/tray/hmi）", [
        "**默认场景**：iframe 接入 `scene_marvin_900?hmi=1`；总览/流程/配置三界面顶部内置操作指引卡片；底栏可编辑链接（自动补 hmi=1，持久化）",
        "**六相机小窗**：②胸前 Gemini435·俯40°；③俯视 88°合成；④左侧 305·35°；⑤右侧 305·35°；⑥环前 D435·35°；⑦环后 D435·35°（正立）",
        "**右侧各色实测 UPH（整线，HMI 总览按 900 显示）**：红色拉环·不翻面 **900 件/h**（实跑 4盘/120件/255s 折算 1694）；绿色拉环·翻面 **720 件/h**；黄色拉环·散热片 **480 件/h**",
        "**控制**：开始/停止教师、双臂复位、复位场景、×1…×64 倍速；报警/事件流",
        "**顶/底栏**：登录、帮助、全屏；场景、批次 7 盘/210 件、上料 7 盘·210 件",
        "**同步**：HMI 切档/启停/复位与场景教师联动；场景 HUD 仅在嵌入式隐藏生产节拍",
    ], accent=C_BLUE, body_size=10.4)
    add_card(s, 0.45, 5.25, 8.45, 1.72, "HMI 与 scene 显示口径", [
        "右侧“各色实测 UPH”：红色拉环·不翻面 **900 件/h**（HMI 总览显示；实跑 4盘/120件/255s 折算 1694）/ 绿 720 / 黄 480；配置卡与整线取 scene_marvin_900 教师实跑 7盘/210件（780s），整线 **969 件/h · 3.71 s/件**，不再使用理论值或 __PHYS.log 峰值",
        "绿色虚线基准 1741 件/h 仅为外部产线参考线；实时曲线是运行累计/10min 窗口值；如显示旧值请 Ctrl+Shift+R",
    ], accent=C_TEAL, body_size=10.9)

    # 10b HMI operation guide (UI/UX)
    n += 1; s = add_slide_blank(prs); add_topbar(s, "HMI 操作说明（UI/UX）：总览 / 作业流程 / 配置选择", "UI/UX GUIDE · 三块界面顶部内置“操作指引”卡片 · 如何操作 + 反馈规则", n)
    ux_cards = [
        ("总览 — 如何操作", "看全局 → 看细节 → 读状态 → 启停/切换", [
            "**1 看全局**：中间 3D 自动跟随教师步序；按住拖动旋转、滚轮缩放；左上叠层读步/件/动作/阶段/帧龄/倍速",
            "**2 看细节**：点击 ②~⑦ 相机小窗（胸前/俯视/左右侧/环前环后）切换为主画面放大，再点 ① 场景切回",
            "**3 读状态**：右栏“各色实测 UPH”红 900（HMI 总览显示）/ 绿 720 / 黄 480（整线件/h，900实跑）；报警弹窗看详情、事件流看历史",
            "**4 启停/切换**：右下 ▶开始（运行后 ■停止）/ ↺双臂复位 / ⟳复位场景；倍速×1~×64；底栏「链接」改地址→应用",
            "**UX 规则**：3D 自动跟随不手动翻页；单大+六小不重载 iframe；报警灯/弹窗/事件流三处联动",
        ], C_BLUE),
        ("作业流程 — 如何操作", "启动 → 读三色甘特拆解 → 看指标 → 异常/复位", [
            "**1 启动自动流程**：右侧点「▶ 开始」教师按红4→绿2→黄1 的 7 盘顺序运行；本页自动跟步无需翻页；「■ 停止」暂停",
            "**2 读三色甘特拆解**：按 scene_marvin_900 甘特图拆解步骤——红 6 步 接近→吸取→抬起→移载→放置→退出；绿 7 步 吸取→送夹→退避→翻面→再吸→放置→停放；黄 6 步 同红（薄片夹侧夹、接近慢速×3）；当前配置/步骤实时高亮",
            "**3 看生产指标**：产量 / UPH / 生产节拍取场景真源实时计算；实时行显示步号×/210、动作、阶段、完成件数、当前甘特步/配置",
            "**4 异常与复位**：报警弹窗看详情、事件流看历史；「↺ 双臂复位」「⟳ 复位场景」在右侧；只展示上料正向流程",
            "**UX 规则**：红/绿/黄三行甘特拆解卡；停止不丢当前进度；进度条按 7 盘 210 件整批推进；启动/停止/复位写事件流",
        ], C_TEAL),
        ("配置选择 — 如何操作", "选配置 → 查机种 → 导出 → 确认生效范围", [
            "**1 选择配置**：点三张配置卡（红=不翻面 1694 / 绿=翻面 720 / 黄=散热面 480 件/h 整线）；选中高亮",
            "**2 查机种表**：工艺主数据 11 种机种，按机种→物理形态→来料状态→正向动作策略查阅；散热片不翻转、平顶拉环朝下翻转 180°",
            "**3 导出**：点「⬇ 导出 Excel (三配置)」下载 9 表（UPH总览/三配置UPH/动作拆解/辅助动作/甘特图/甘特拆解步骤/BOM清单/参数/口径来源）",
            "**4 生效范围**：配置只切换本页节拍/UPH 口径与 KPI 显示，不改变场景 7 盘顺序与教师动作；右栏三色 UPH 与 900 实跑同源",
            "**UX 规则**：选中卡高亮并写事件流；KPI/节拍即时联动；不提供改写场景 PLAN 的隐藏入口",
        ], C_AMBER),
    ]
    for i, (ttl, sub, lines, col) in enumerate(ux_cards):
        x = 0.62 + i * 4.12
        add_card(s, x, 1.5, 3.92, 5.45, ttl, [f"**界面流程**：{sub}"] + lines, accent=col, body_size=11.2)

    # 6 perception + grasp
    n += 1; s = add_slide_blank(prs); add_topbar(s, "感知与柔性抓取：位姿源 → 策略路由", "sOBJ-02-04 · MANI-05-02", n)
    add_card(s, 0.62, 1.5, 5.95, 5.35, "sOBJ-02-04  光模块位姿估计", [
        "**输入**：顶视 / 腕部相机帧 + 相机内参 + 时间戳",
        "**分割与识别**：实例 mask、条码 ROI 解码、拉环朝向 / 正反面",
        "**形态分类**：平面 RHS / 带齿 IHS",
        "**输出**：6D 位姿 xyz+quat、TCP 安全抓取点、置信度、帧龄",
        "**当前**：scene.json 真值 oracle 驱动；推理端点保留，下一阶段接真实相机与检测模型",
        "**判据**：位姿误差 ≤1mm / ≤1°，帧龄超阈值拒绝执行",
    ], accent=C_BLUE, body_size=12.4)
    add_card(s, 6.76, 1.5, 5.95, 5.35, "MANI-05-02  柔性抓取", [
        "**红色 / 绿色**：右臂单吸盘 1 件 + 左臂 ee4 四吸盘 4 件",
        "**黄色散热片**：双臂 T 位薄片夹侧夹，`CUP=67`，不启用真空",
        "**自动换夹**：进入黄段前 `_ensureToolsFor('yellow')` 走三工位治具",
        "**防压伤**：抓取前 `_flipClear` 检查件 / 盘 / 治具 / 翻转电机 / 本体间隙",
        "**安全余量**：默认 3mm，桥接失败最后兜底 1.8mm（负间隙拒绝）",
        "**验收**：100% 避开拉环与散热齿；同一 tray 不重复槽位",
    ], accent=C_TEAL, body_size=12.4)

    # 5 fine adjustment
    n += 1; s = add_slide_blank(prs); add_topbar(s, "亚毫米微调：位置与姿态双闭环设计", "MANI-03 · MANI-04", n)
    add_card(s, 0.62, 1.55, 5.95, 4.95, "MANI-03  位置微调", [
        "粗定位后仅允许 **±5mm** 小窗口修正；限速 ≤10mm/s",
        "偏差 `e = p_vision - p_tcp`，先 XY 对中 ≤0.5mm，再 Z 下降放料",
        "末端偏置补偿：右吸盘 +1.8mm / 左吸盘 -12.2mm",
        "每帧 IK 重算 + 碰撞检查；超差拒绝并上报",
        "当前：IK 精确落位；`_corrPieceStart` 预留视觉闭环入口",
    ], accent=C_TEAL, body_size=13)
    add_card(s, 6.76, 1.55, 5.95, 4.95, "MANI-04  姿态微调", [
        "Roll / Pitch / Yaw 小角度限幅：单步 ≤1.5°，总 ≤8°",
        "误差 `e_rpy = rpy_vision - rpy_tcp`，线性 / 四元数插值",
        "翻转后强制回目标四元数；入槽前校验末端轴线与槽中心夹角",
        "关节限位：J1 252° · J2/J3 149° · J4/J5 115° · J6 86°",
        "当前：六轴 IK + 短弧优先 + 本体避让；实测无穿身碰撞",
    ], accent=C_BLUE, body_size=13)

    # 6 dual arm
    n += 1; s = add_slide_blank(prs); add_topbar(s, "双臂协同：真值绑定、原子成对、空间分区", "MANI-08  ·  抢节拍的同时不碰撞", n)
    cards = [
        ("硬条件 1  真值绑定", ["槽位、模板、源盘来自同一份 scene / plan 数据", "左右臂不各算一套目标"], C_BLUE),
        ("硬条件 2  原子成对", ["红 / 绿一拍 R1 + L4；黄一拍 R1 + L1", "Promise.allSettled 并发，单侧失败立即取消另一侧"], C_TEAL),
        ("硬条件 3  空间分区", ["右前 / 左后分区；冲突区进统一 RIGID 刚体表", "绕行半径 430→500→580mm，本体 3 个碰撞盒"], C_AMBER),
    ]
    for i, (ttl, lines, col) in enumerate(cards):
        x = 0.62 + i * 4.18
        add_card(s, x, 1.55, 3.92, 2.55, ttl, lines, accent=col, body_size=12.2)
    add_card(s, 0.62, 4.42, 12.08, 1.95, "节拍与防卡机制", [
        "双臂并行取 **max(T_R, T_L)**，不串行等待；jtravel / 碰撞异常不静默跳过",
        "桥接高台擦件：自动抬 Z **+80 / +160** 重试；临界余量：软余量兜底 **1.8mm**（仍拒绝负穿透）",
        "已验收：`hits().n === 0`；红 / 绿 / 黄单拍与整盘跑通",
    ], accent=C_TEAL, body_size=12.5)

    # 7 multi machine
    n += 1; s = add_slide_blank(prs); add_topbar(s, "多机动作协同：上层只派任务，不碰关节", "MANI-09  ·  独立于单机内部动作", n)
    steps = [
        ("任务派单", "统一队列\ntask_id / from / to\ndeadline / priority", C_BLUE),
        ("时间窗", "申请空间资源\nzone_id\n返回 [t_start, t_end]", C_TEAL),
        ("资源 Mutex", "共享工位 / 料盘\n翻转电机 / 通道\nowner 超时释放", C_AMBER),
        ("故障降级", "等待队列重排\n死锁检测（资源环）\n主辅臂错峰补缺", PRGB(0x6B,0x4F,0xA3)),
    ]
    for i, (ttl, desc, col) in enumerate(steps):
        x = 0.65 + i * 3.12
        add_card(s, x, 1.7, 2.72, 2.35, ttl, [desc], accent=col, body_size=12, fill=PRGB(0xF8,0xFB,0xFD))
        if i < 3:
            ar = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, PInches(x + 2.78), PInches(2.62), PInches(0.28), PInches(0.32))
            ar.fill.solid(); ar.fill.fore_color.rgb = PRGB(0x9F,0xB3,0xC6); ar.line.fill.background()
    add_card(s, 0.65, 4.45, 12.0, 1.85, "边界与当前状态", [
        "上层只发“取 / 放 / 翻 / 换盘”原子任务；单机内部运动仍由 MANI-08 收口",
        "当前单机场景已具备任务 / 槽位 / 互斥资源模型；多机层待接辅助臂节点",
        "接口建议：HTTP JSON + 资源租约表；现场遥测走 DDS",
    ], accent=C_BLUE, body_size=13)

    # 8 flip + tray
    n += 1; s = add_slide_blank(prs); add_topbar(s, "翻转放料与盘调度：朝向正确、满盘必换", "MANI-10 · MANI-11", n)
    add_card(s, 0.62, 1.5, 5.95, 5.4, "MANI-10  自动翻转放料", [
        "判定：`ring_face=='down'` 或产品规则要求翻面",
        "机构：右臂 flipS（y=-489）、左臂 flipN（y=980）前后双叉",
        "绿色左臂 4 连翻：吸 4 → 外侧 2 翻 → 空杯吸回 → 里侧 2 翻 → 一起入 tray",
        "翻转时长 500→167ms（×3）；回零 420→140ms；翻后回默认角防甩飞",
        "红色不翻面直入；黄色薄片夹直接摆盘不参与翻转",
        "已实现 `_greenFlip4L` / `_flipSideRun` / `_flipTheta` / `_flipArmTo`",
    ], accent=C_AMBER, body_size=12.4)
    add_card(s, 6.76, 1.5, 5.95, 5.4, "MANI-11  盘搬运与调度", [
        "状态机：空盘 / 在装 / 满盘 / 待换 / 已叠盘；30/30 判满",
        "满盘运至右侧叠盘位 (1180,550,5)；从红车备料垛补空 tray → (530,250,5)",
        "黄段前 `_PREP_YELLOW()`：两盘黄满盘 → 后灰桌 G_tab0 / G_tab1",
        "尾盘：PLAN 最后一盘满后不再换盘，traysDone clamp 0..7",
        "`runTraySwap` 统一调度，换盘期间禁止上料抢盘",
        "已验收：红 4 → 绿 2 → 黄 1 整盘换盘/尾盘通过",
    ], accent=C_TEAL, body_size=12.4)

    # 9 COM-07
    n += 1; s = add_slide_blank(prs); add_topbar(s, "COM-07 上位业务接口：标准任务与扫码回传", "MES / WMS / MCS / 客户调度系统", n)
    add_card(s, 0.62, 1.55, 6.0, 4.9, "REST 任务接口", [
        "`POST /api/v1/tasks` 创建任务",
        "`POST /api/v1/tasks/{id}/ack` 确认接单",
        "`GET /api/v1/tasks/{id}` 查询状态",
        "`POST /api/v1/telemetry` 上报节拍 / UPH / 报警 / 条码",
        "任务字段：`task_id` `trace_id` `mode=flip|noflip|ihs` `tray_count` `qty` `deadline`",
        "业务层不直接控制关节，只调任务接口；本地调试端点 `/space/tray/scene/*`",
    ], accent=C_BLUE, body_size=12.6)
    add_card(s, 6.82, 1.55, 5.88, 2.15, "扫码链路（sRMP-02 预留）", [
        "条码枪 / 相机 ROI 解码 → barcode 绑定 part_id → 完成事件回传 MES",
    ], accent=C_TEAL, body_size=12.5)
    add_card(s, 6.82, 4.0, 5.88, 2.45, "幂等与恢复", [
        "任务状态落盘；设备断线恢复后按状态机续跑",
        "接口契约先固化，再接客户系统适配层",
    ], accent=C_AMBER, body_size=12.5)

    # 10 takt audit dual metrics
    n += 1; s = add_slide_blank(prs); add_topbar(s, "节拍 / UPH：scene_marvin_900 教师实跑数据", "TAKT · 7盘/210件 · 780s · 整线 3.71s/件 · 969件/h", n)
    headers = ["配置 / 颜色", "实跑阶段", "盘/件", "时长", "单件", "实测 UPH"]
    rows = [
        ["配置1 标准摆盘（红）", "07:22:02–07:26:17", "4盘/120件", "255s", "2.13s", "**1694 件/h**"],
        ["配置2 增加翻面（绿）", "07:26:17–07:31:17", "2盘/60件", "300s", "5.00s", "**720 件/h**"],
        ["配置3 带散热面（黄）", "07:31:17–07:35:02", "1盘/30件", "225s", "7.50s", "**480 件/h**"],
        ["整线合计（7盘）", "07:22:02–07:35:02", "7盘/210件", "780s", "3.71s", "**969 件/h**"],
    ]
    add_table(s, 0.62, 1.55, 7.45, 2.25, headers, rows, col_widths=[1.45, 1.78, 0.95, 0.78, 0.74, 1.35], font=9.8, header_font=9.8)
    s.shapes.add_picture(str(UPH), PInches(8.25), PInches(1.42), width=PInches(4.85))
    add_card(s, 0.62, 4.05, 12.09, 2.85, "口径与复核（scene_marvin_900 真实教师实跑）", [
        "**数据源**：scene_marvin_900 教师模式 2026-12-24 07:22:02–07:35:02 完整 7 盘（红4→绿2→黄1，210 件），整批 780s",
        "**三配置实测**：红 120÷255×3600=1694；绿 60÷300×3600=720；黄 30÷225×3600=480；整线 210÷780×3600=**969 件/h**",
        "**加权校验**：210÷(255+300+225)×3600=969；红/绿每拍右1+左4=5件并行，没有乘2；旧理论推算值已全部撤回",
        "**HUD 口径**：运行中“实测节拍/UPH”按有效用时动态累计（07:29:27 中间读数 1.94s/件·1859件/h），验收按完整批次 969；1741 为外部参考线",
    ], accent=C_AMBER, body_size=11.2)

    # 11 detailed takt breakdown
    n += 1; s = add_slide_blank(prs); add_topbar(s, "三色实测节拍拆解：7 盘 / 210 件实跑", "MEASURED TAKT · RED 4 / GREEN 2 / YELLOW 1 · 07:22:02–07:35:02", n)
    headers = ["阶段", "盘数 / 件数", "时长", "单件节拍", "实测 UPH"]
    rows = [
        ["红·标准摆盘（不翻面）", "4盘 / 120件", "255 s", "2.13 s/件", "1694 件/h"],
        ["绿·翻面摆盘（翻转180°）", "2盘 / 60件", "300 s", "5.00 s/件", "720 件/h"],
        ["黄·散热面（薄片夹+力控）", "1盘 / 30件", "225 s", "7.50 s/件", "480 件/h"],
        ["整批（红4+绿2+黄1）", "7盘 / 210件", "780 s", "3.71 s/件", "**969 件/h**"],
    ]
    add_table(s, 0.62, 1.5, 6.4, 3.0, headers, rows, col_widths=[1.75, 1.15, 0.75, 1.05, 1.25], font=10.0, header_font=10.0)
    add_card(s, 6.95, 1.5, 5.78, 3.0, "各阶段动作与口径", [
        "**红 4 盘**：4 次满盘换盘；120 件 / 255 s → 1694 件/h",
        "**绿 2 盘**：翻转 180° + 翻面后二次对位 + 2 次换盘；60 件 / 300 s → 720 件/h",
        "**黄 1 盘**：薄片夹慢速侧夹 + 表面视觉 + 力控贴合 + 换盘；30 件 / 225 s → 480 件/h",
        "**并行口径**：红/绿每拍右 1 件 + 左 4 件 = 5 件，双臂并行不串行、无额外乘 2",
    ], accent=C_TEAL, body_size=10.8)
    add_card(s, 0.62, 4.72, 12.09, 2.18, "整线实测与页面口径", [
        "**整线**：7 盘 / 210 件 / 780 s → **3.71 s/件 · 969 件/h**；HMI 配置卡、右栏三色实测 UPH、HUD 标准注与 Excel 导出统一引用",
        "**HUD 注**：实测 7盘/210件: 3.71 s/件 · 969 件/h（红1694 / 绿720 / 黄480）；运行中有效节拍会随阶段波动，验收按整批 969 件/h",
        "**基准线**：绿色虚线 1741 件/h 为外部产线参考/目标线，不是本场景配置实测值；实时曲线为 10min 运行窗口",
    ], accent=C_BLUE, body_size=10.9)

    # 11b gantt
    n += 1; s = add_slide_blank(prs); add_topbar(s, "甘特图：scene_marvin_900 教师实跑 7 盘 / 210 件（780 s）", "GANTT · 14 段实测 · 红 255s / 绿 300s / 黄 225s", n)
    add_picture_fit(s, str(ASSETS / "fig_gantt_900.png"), 0.62, 1.42, 12.05, 4.28)
    add_card(s, 0.62, 5.86, 12.09, 1.28, "甘特拆解与 Excel 附件", [
        "**14 段实测** = 7 盘摆盘 + 6 次换盘 + 1 次黄盘换夹；甘特步骤：红 6 步（接近→吸取→抬起→移载→放置→退出）/ 绿 7 步（吸取→送夹→退避→翻面→再吸→放置→停放）/ 黄 6 步（同红，薄片夹侧夹、接近慢速×3）",
        "**交付 Excel**：docs/Z100FD_摆盘系统_甘特_UPH_BOM.xlsx（9 表：UPH 总览 / 三配置 UPH / 动作拆解 / 辅助动作 / 甘特图 / 甘特拆解步骤 / BOM 清单 / 参数与达标 / 口径与来源）；HMI「导出 Excel」同源",
    ], accent=C_TEAL, body_size=10.4)

    # 11c BOM sensors
    def _bom_rows(cat, with_cost=False):
        out = []
        for r in BOM_ROWS:
            if r[0] != cat:
                continue
            c, name, spec, qty, unit, pos, func, status, cost = r
            extra = ("" if (not with_cost or cost == "待核价") else "；参考成本 " + cost)
            out.append([name, spec, "%s %s · %s" % (qty, unit, pos), func + "；" + status + extra])
        return out

    n += 1; s = add_slide_blank(prs); add_topbar(s, "BOM（一）：传感器 / 相机 11 项", "SENSORS · 相机 7 只 + 腕部 2 + 真空/力控/安全 3 · 与 §3.4 同源", n)
    add_table(s, 0.55, 1.38, 12.18, 5.38,
              ["物料", "型号 / 规格", "数量 · 安装位置", "功能 / 状态"], _bom_rows("传感器"),
              col_widths=[1.45, 3.05, 2.65, 5.03], font=7.2, header_font=9.4)

    # 11d BOM actuators
    n += 1; s = add_slide_blank(prs); add_topbar(s, "BOM（二）：执行器 9 项（含翻转电机 EPAS ×2、薄片夹 T）", "ACTUATORS · 机械臂 / 吸盘 / 薄片夹 / 治具 / 翻转电机 / 气缸", n)
    add_table(s, 0.55, 1.38, 12.18, 4.78,
              ["物料", "型号 / 规格", "数量 · 安装位置", "功能 / 状态"], _bom_rows("执行器"),
              col_widths=[1.45, 3.05, 2.65, 5.03], font=7.4, header_font=9.4)

    # 11e BOM controllers
    n += 1; s = add_slide_blank(prs); add_topbar(s, "BOM（三）：控制器 / 算力 4 项（含 Thor 控制器）", "CONTROLLERS · Thor T5000 · Orin 32GB · 550C · 珞石 xCore", n)
    add_table(s, 0.55, 1.38, 12.18, 2.55,
              ["物料", "型号 / 规格", "数量 · 安装位置", "功能 / 状态 / 参考成本"], _bom_rows("控制器/算力", with_cost=True),
              col_widths=[1.45, 3.05, 2.65, 5.03], font=8.2, header_font=9.4)
    add_card(s, 0.62, 4.22, 5.95, 2.08, "Thor 控制器（BOM 口径）", [
        "**型号**：NVIDIA Jetson AGX Thor T5000（算力单元，1 台）",
        "**职责**：主计算，视觉感知 / 规划 / 调度 / 模型推理（L2–L5）",
        "**成本依据**：reports/compute/BOM_COST.md「Thor T5000 算力单元 2.50 万元」；采购未核价",
        "**注意**：产品 BOM 口径为 Thor T5000；当前现场服务部署在 550C，真机实时链路在 Orin 32GB",
    ], accent=C_AMBER, body_size=10.2)
    add_card(s, 6.78, 4.22, 5.95, 2.08, "BOM 清单与 Excel 附件", [
        "**BOM 共 24 项**：传感器 11 项 + 执行器 9 项 + 控制器/算力 4 项",
        "**相机**：头部 Gemini 335×2 + 305×2、胸前 Gemini 435、环前/环后 D435、腕部 ×2",
        "**翻转电机**：EPAS 一体化伺服 ×2（flipS 单前叉 / flipN 前后双叉，轴高 z=200）",
        "**附件**：docs/Z100FD_摆盘系统_甘特_UPH_BOM.xlsx → 「BOM清单」表（含 24 项完整规格）",
    ], accent=C_TEAL, body_size=10.2)

    # 12 status/roadmap    # 12 status/roadmap    # 11 status/roadmap
    n += 1; s = add_slide_blank(prs); add_topbar(s, "实施状态与下一步：已闭环 / 待接入", "STATUS & ROADMAP", n)
    headers = ["功能", "当前场景状态", "下一步"]
    rows = [
        ["sOBJ-02-04", "场景真值 oracle；推理端点保留", "真实相机 → 同一 JSON 契约替换"],
        ["MANI-05-02", "单吸 / ee4 / 薄片夹 + 自动换夹", "真机夹爪力 / 真空反馈"],
        ["MANI-03/04", "IK 精确落位；翻转四元数回正", "视觉偏差闭环 XY / RPY 微调"],
        ["MANI-08", "双臂并行 / 刚体碰撞 / 防卡兜底", "真机实时同步 / 力限接入"],
        ["SAF-01-A01 环视安全", "新增设计：头部 4 相机→BEV 360°→三级响应→统一安全闸；复用现有相机", "接真机 4 路相机流/标定 → BEV 5cm 栅格/跟踪 → 按 9 项指标验收"],
        ["MANI-09", "任务 / 资源模型已具备", "多机任务队列 + 辅助臂"],
        ["MANI-10/11", "翻转 / 换盘 / 尾盘停止已跑通", "朝向闭环 + PLC / 扫码对接"],
        ["HMI / 硬件布置", "900默认；六视角；三色实测UPH 红1694/绿720/黄480、整线969；三视图/相机/翻转/布置图已更新", "真机相机流/标定/铭牌复核"],
        ["COM-07", "本地调试端点；标准契约已定", "接 MES / WMS / MCS 适配层"],
    ]
    add_table(s, 0.62, 1.50, 12.05, 4.95, headers, rows, col_widths=[1.50, 4.65, 5.9], font=10.3, header_font=10.8)
    add_para_box(s, 0.7, 6.62, 11.7, 0.42, ["优先顺序：先固化视觉输出契约 → 接 SAF-01-A01 环视安全/真机 4 相机 → MANI-03/04 闭环 → 多机调度与 MES。"],
                 size=11.0, bullet=False, color=C_MUTED, spacing=0)

    # 12 closing
    n += 1; s = add_slide_blank(prs)
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid(); bg.fill.fore_color.rgb = C_NAVY; bg.line.fill.background()
    tb = s.shapes.add_textbox(PInches(0.85), PInches(2.1), PInches(11.6), PInches(0.8))
    r = tb.text_frame.paragraphs[0].add_run(); r.text = "从“感知世界”到“单体微操”，再到“多机集群协作”"; set_font(r, 25, True, C_WHITE)
    tb = s.shapes.add_textbox(PInches(0.87), PInches(3.15), PInches(11.5), PInches(1.4))
    tf = tb.text_frame; tf.word_wrap = True
    for k, line in enumerate(["当前场景 7 盘 / 210 件全链路可运行；UPH 统一采用 scene_marvin_900 教师实跑：红1694/绿720/黄480，整线969 件/h。",
                              "文档：/home/ubuntu/zmax/docs/tray_system_design.docx",
                              "源文件：/home/ubuntu/zmax/docs/tray_system_design.md"]):
        p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
        p.space_after = PPt(8)
        r = p.add_run(); r.text = line; set_font(r, 13, False, PRGB(0xC9,0xD8,0xE6))
    tb = s.shapes.add_textbox(PInches(11.85), PInches(7.02), PInches(0.9), PInches(0.25))
    p = tb.text_frame.paragraphs[0]; p.alignment = PP_ALIGN.RIGHT
    r = p.add_run(); r.text = f"{n:02d}"; set_font(r, 9, False, PRGB(0x6F,0x88,0x9E))

    out = BASE / "tray_system_design.pptx"
    prs.save(out)
    print("PPTX", out, out.stat().st_size, "slides", len(prs.slides))

if __name__ == "__main__":
    build_word()
    build_ppt()

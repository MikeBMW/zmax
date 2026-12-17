#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成《11D流形引擎》产品汇报 PPT（16:9 深色科技风，数字全部取自实测）"""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "zmax_data" / "deliverables" / "软著_V1.0_20261217" / "04_11D流形引擎_产品汇报_V1.0.pptx"
SHOT = ROOT / "zmax_data" / "screenshots"

BG = RGBColor(0x0B, 0x12, 0x20)
BG2 = RGBColor(0x11, 0x1C, 0x2E)
CY = RGBColor(0x22, 0xD3, 0xEE)
CY_D = RGBColor(0x0E, 0x74, 0x90)
TXT = RGBColor(0xE6, 0xEE, 0xF9)
MUT = RGBColor(0x8F, 0xA3, 0xBF)
WARN = RGBColor(0xF8, 0x71, 0x71)
OK = RGBColor(0x34, 0xD3, 0x99)
CJK = "微软雅黑"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]


def sld():
    s = prs.slides.add_slide(BLANK)
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    r.fill.solid()
    r.fill.fore_color.rgb = BG
    r.line.fill.background()
    r.shadow.inherit = False
    return s


def tb(s, l, t, w, h, text, size=16, bold=False, color=TXT, align=PP_ALIGN.LEFT,
       spacing=1.25, anchor=MSO_ANCHOR.TOP):
    box = s.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        run = p.add_run()
        run.text = ln
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
        run.font.name = CJK
    return box


def bullets(s, l, t, w, h, items, size=15, gap=10, color=TXT, lead_color=CY):
    box = s.shapes.add_textbox(Inches(l), Inches(t), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_top = 0
    for i, it in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        p.line_spacing = 1.3
        r0 = p.add_run()
        r0.text = "▪ "
        r0.font.size = Pt(size)
        r0.font.color.rgb = lead_color
        r0.font.name = CJK
        if isinstance(it, tuple):
            head, rest = it
            r1 = p.add_run()
            r1.text = head
            r1.font.size = Pt(size)
            r1.font.bold = True
            r1.font.color.rgb = color
            r1.font.name = CJK
            r2 = p.add_run()
            r2.text = rest
            r2.font.size = Pt(size)
            r2.font.color.rgb = MUT
            r2.font.name = CJK
        else:
            r1 = p.add_run()
            r1.text = it
            r1.font.size = Pt(size)
            r1.font.color.rgb = color
            r1.font.name = CJK
    return box


def head(s, kicker, title, page):
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.62), Inches(0.52), Inches(0.09), Inches(0.62))
    bar.fill.solid()
    bar.fill.fore_color.rgb = CY
    bar.line.fill.background()
    bar.shadow.inherit = False
    tb(s, 0.85, 0.46, 11.6, 0.3, kicker, 11, False, CY_D)
    tb(s, 0.85, 0.72, 11.6, 0.5, title, 26, True, TXT)
    ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.62), Inches(1.42), Inches(12.1), Emu(9525))
    ln.fill.solid()
    ln.fill.fore_color.rgb = RGBColor(0x1E, 0x2C, 0x42)
    ln.line.fill.background()
    ln.shadow.inherit = False
    tb(s, 12.05, 6.92, 0.8, 0.3, "%02d" % page, 11, False, MUT, PP_ALIGN.RIGHT)
    tb(s, 0.62, 6.92, 7.0, 0.3, "智蜂创元 · 11D 流形引擎 V1.0", 10, False, RGBColor(0x4B, 0x5C, 0x75))


def card(s, l, t, w, h, title, value, unit="", note="", accent=CY):
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(t), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = BG2
    box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43)
    box.line.width = Pt(0.75)
    box.shadow.inherit = False
    box.adjustments[0] = 0.06
    tb(s, l + 0.28, t + 0.20, w - 0.5, 0.3, title, 10.5, False, MUT)
    tb(s, l + 0.28, t + 0.52, w - 0.5, 0.66, value, 28, True, accent)
    if unit:
        tb(s, l + 0.28, t + 1.14, w - 0.5, 0.3, unit, 9.5, False, MUT)
    if note:
        tb(s, l + 0.28, t + h - 0.42, w - 0.5, 0.34, note, 9, False, RGBColor(0x6C, 0x7F, 0x99))


def table(s, l, t, w, rows, cols_w, data, fs=10.5, header_h=0.36, row_h=0.33):
    shp = s.shapes.add_table(len(data), len(rows), Inches(l), Inches(t), Inches(w), Inches(header_h + row_h * (len(data) - 1)))
    tbl = shp.table
    for i, cw in enumerate(cols_w):
        tbl.columns[i].width = Inches(cw)
    for r, row in enumerate(data):
        tbl.rows[r].height = Inches(header_h if r == 0 else row_h)
        for c, val in enumerate(row):
            cell = tbl.cell(r, c)
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.06)
            cell.margin_top = Inches(0.03)
            cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if c else PP_ALIGN.LEFT
            run = p.add_run()
            run.text = str(val)
            run.font.size = Pt(fs if r else fs)
            run.font.bold = (r == 0)
            run.font.name = CJK
            run.font.color.rgb = CY if r == 0 else TXT
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor(0x14, 0x20, 0x33) if r == 0 else (
                BG2 if r % 2 else RGBColor(0x0E, 0x18, 0x28))
    return tbl


def pic(s, path, l, t, w=None, h=None):
    kw = {}
    if w:
        kw["width"] = Inches(w)
    if h:
        kw["height"] = Inches(h)
    return s.shapes.add_picture(str(path), Inches(l), Inches(t), **kw)



OUT.parent.mkdir(parents=True, exist_ok=True)

# ───────────── S1 封面 ─────────────
s = sld()
band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(13.333), Inches(0.06))
band.fill.solid(); band.fill.fore_color.rgb = CY; band.line.fill.background(); band.shadow.inherit = False
tb(s, 1.1, 1.45, 11, 0.4, "具身智能 · 精密装配 · 高维控制", 13, False, CY)
tb(s, 1.1, 1.92, 11.4, 1.4, "11D 流形引擎", 60, True, TXT)
tb(s, 1.1, 3.30, 11.4, 1.0, "把工艺法则写进度规矩阵，把 11 维几何讲清楚、可复核、可追溯", 21, False, RGBColor(0xB8, 0xC8, 0xDE))
ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.1), Inches(4.28), Inches(2.2), Emu(19050))
ln.fill.solid(); ln.fill.fore_color.rgb = CY; ln.line.fill.background(); ln.shadow.inherit = False
tb(s, 1.1, 4.58, 6.6, 0.35, "软件著作权 V1.0 · 产品版本 v5.50.788 · 整体方案更新", 14, False, MUT)
tb(s, 1.1, 5.78, 6.0, 0.32, "苏州智蜂创元科技有限公司", 13, True, TXT)
tb(s, 1.1, 6.13, 6.4, 0.32, "2026 年 12 月 17 日 · 代码基线 d9730756", 12, False, MUT)
card(s, 8.45, 4.95, 4.0, 1.85, "当前安全管道", "79.98", "mm · 最小净空（cor_57465a20）", "66 点 · 271.41mm · 20mm 包络 · valid")

# ───────────── S2 痛点 ─────────────
s = sld()
head(s, "01  业务痛点", "大模型能动，但不能“负责”", 2)
bullets(s, 0.85, 1.78, 6.5, 4.0, [
    ("认知与执行错位：", "视觉语言模型输出概率性粗意图，缺少毫米级物理常识，直接驱动电机等于把安全交给抽样。"),
    ("传统控制维度不足：", "PID 只看三轴误差，无法同时表达受力上限、径向与轴向公差、置信度与代价。"),
    ("节拍压力：", "串行段表节拍 11.28 秒/件，单次决策可用时间只有毫秒量级，重模型无法进入内环。"),
    ("高维模型不可解释：", "11 维向量、度规与势场如果只以数字日志出现，审核与现场故障定位无法复核。"),
], size=14, gap=14)
box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.75), Inches(1.78), Inches(4.75), Inches(4.5))
box.fill.solid(); box.fill.fore_color.rgb = RGBColor(0x1A, 0x12, 0x18); box.line.color.rgb = RGBColor(0x4A, 0x24, 0x2C); box.shadow.inherit = False; box.adjustments[0] = 0.05
tb(s, 8.05, 2.0, 4.2, 0.3, "缺的那一层", 12, True, WARN)
tb(s, 8.05, 2.42, 4.2, 3.6,
   "一个既不接管“想”，也不替代“动”的中间层：\n\n"
   "它把工艺约束变成数学结构，\n"
   "把安全边界变成可复核的数字，\n"
   "把 11 维几何变成可读的图形与因果链，\n"
   "把毫秒级修正做成轻量接口。\n\n"
   "这就是 11D 流形引擎要占的位置。", 14, False, RGBColor(0xD9, 0xC7, 0xC7), spacing=1.42)

# ───────────── S3 定位 ─────────────
s = sld()
head(s, "02  产品定位", "安全层与精准层解耦：安全通道 + 每拍纠偏 + 可解释几何", 3)
for i, (t1, t2, t3) in enumerate([
    ("安全层  20mm 包络", "安全管道规划", "六航点 → 4mm 采样 → 432 个障碍盒面距离 → 松弛推离\n66 点 / 271.41mm / 最小净空 79.98mm / valid"),
    ("引擎内核  11D", "度规、势场与椭球", "g = diag(1/σ²) 归一化 · cond=400 · XY/Z 增益 400:1\nΔᵀgΔ≤1 单位球 = 半轴 σ 的 20:1 针状椭球"),
    ("高频修正  亚毫秒", "每拍只回 3 个数", "偏差 → 轴增益 → 力觉柔顺 → 2mm 截断 → ±18N 栅栏\np50 0.47ms · p99 0.74ms · 约 400 字节"),
]):
    l = 0.85 + i * 4.06
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(1.85), Inches(3.78), Inches(3.05))
    box.fill.solid(); box.fill.fore_color.rgb = BG2; box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43); box.shadow.inherit = False; box.adjustments[0] = 0.06
    tb(s, l + 0.26, 2.03, 3.3, 0.3, t1, 11, False, CY)
    tb(s, l + 0.26, 2.36, 3.3, 0.4, t2, 17, True, TXT)
    tb(s, l + 0.26, 2.92, 3.28, 1.85, t3, 10.5, False, MUT, spacing=1.42)
tb(s, 0.85, 5.18, 11.6, 1.2,
   "本服务 /space/manifold 只做安全通道与避障纠偏，σr=0.3mm、σa=6mm 不用于落槽精度；"
   "落槽精度由独立 SE(3)+yaw 精准层负责（xy±0.8mm、z±0.4mm、yaw±0.5°）。", 13, False, RGBColor(0xB8, 0xC8, 0xDE), spacing=1.35)

# ───────────── S4 几何主体 ─────────────
s = sld()
head(s, "03  流形几何主体", "真实安全管道 + 11D 状态：同一页看清在哪里、受多大力、容差多少", 4)
if (SHOT / "manifold_overview_20261217.png").exists():
    pic(s, SHOT / "manifold_overview_20261217.png", 0.45, 1.55, w=4.75)
    tb(s, 0.48, 6.55, 4.8, 0.35, "真实页面截图 /space/manifold（2026-12-17）", 9, False, MUT)
bullets(s, 5.55, 1.72, 7.1, 4.1, [
    ("3D 安全管道：", "左侧等轴测画布按真实比例绘制 66 个采样点、20mm 包络环、432 个障碍模块盒、起终点与当前选点；滑块可沿管道选点。"),
    ("11D 各向异性椭球：", "σr=0.3mm、σa=6mm，半轴 20:1 针状；只有 x/y/z 三维有物理容差权重，其余 8 维中性权重 1.0。"),
    ("度规矩阵：", "11×11 对角度规 cond=400 正定；增益 XY=1、Z=0.0025，体现径向高度敏感。"),
    ("11 维状态表：", "逐行给出数值、权重条与 provenance；confidence 无真值显示 null，不填 0。"),
], size=12.2, gap=12)
tb(s, 5.55, 5.95, 7.1, 0.85, "数据来源：/plan、/scene（432 障碍盒、2468 轨迹点）、/debug/state；未修改 solve_corridor() 算法。", 10.5, False, CY, spacing=1.3)

# ───────────── S5 椭球推导 ─────────────
s = sld()
head(s, "04  为什么是椭球", "度规单位球 ⇔ 各向异性椭球：半轴 1/√g_i = σ_i", 5)
bullets(s, 0.85, 1.70, 5.55, 4.6, [
    ("定义：", "度规 g 定义长度平方 ||Δ||²_g = ΔᵀgΔ；对角阵 g=diag(1/σr²,1/σr²,1/σa²,1,…,1)。"),
    ("单位球：", "取 ||Δ||²_g ≤ 1，展开得 (Δx/σr)²+(Δy/σr)²+(Δz/σa)²+Δt²+…≤1。"),
    ("代入：", "σr=0.3mm、σa=6mm ⇒ (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²≤1，X/Y/Z 半轴为 0.3/0.3/6mm，20:1 针状。"),
    ("轴对齐：", "g 为对角阵，椭球无旋转；势能 V=0.5ΔᵀgΔ 的等值面就是同心椭球面。"),
    ("边界：", "本模型是 R¹¹ 平坦常值度规，曲率 0、可缩；不是卡拉比-丘复流形，页面只借用“切面观察”的方法，不虚构曲率。"),
], size=11.6, gap=11)
if (SHOT / "manifold_ellipsoid_20261217.png").exists():
    pic(s, SHOT / "manifold_ellipsoid_20261217.png", 6.55, 1.72, w=6.25)
    tb(s, 6.58, 5.45, 6.2, 0.35, "页面截图：六段推导 + 二维半轴 / 三维椭球 / 势能等势面三张图", 9.5, False, MUT)
tb(s, 6.58, 5.95, 6.2, 0.9, "Φ_attract = 0.5·||xyz−attractor||²/L²（L=50mm）\nΦ_repel = Σ 0.5·(18·max(0,1−d/gate))²（gate=5mm）", 10.5, False, CY, spacing=1.3)

# ───────────── S6 高维切面/平行坐标 ─────────────
s = sld()
head(s, "05  高维整体", "二维切面 + 11 轴平行坐标：把一条 11D 状态向量画出来", 6)
if (SHOT / "manifold_slice_20261217.png").exists():
    pic(s, SHOT / "manifold_slice_20261217.png", 0.55, 1.68, w=7.85)
    tb(s, 0.58, 5.60, 7.8, 0.35, "页面截图：任选二维切面（热力/单位椭圆/轨迹投影）+ 11 轴平行坐标", 9.5, False, MUT)
bullets(s, 8.65, 1.72, 4.15, 4.5, [
    ("二维切面：", "任选两个维度，禁止同维退化；画窗口内 250 个契约轨迹点、单位度规椭圆与势能热力；两轴各自按 ±3.5σ 铺满画布。"),
    ("平行坐标：", "每根灰线 = 一个采样时刻的整条 11 维状态向量；2468 点按 step=35 取 71 条；青线为当前选点。"),
    ("不是相关性：", "灰线交叉只代表数值不同，轴顺序会改变交叉数；未计算相关系数。"),
    ("缺值处理：", "confidence 无真值 → null → 灰线断线，不填 0。"),
], size=11.5, gap=11)

# ───────────── S7 因果关系 ─────────────
s = sld()
head(s, "06  因果关系", "11 维不是孤立的数：逐条列出“因 → 果 → 公式 → 口径”", 7)
if (SHOT / "manifold_causal_20261217.png").exists():
    pic(s, SHOT / "manifold_causal_20261217.png", 0.45, 1.65, w=6.65)
    tb(s, 0.48, 5.15, 6.6, 0.35, "页面截图：11 维因果关系明细表（真实页面）", 9.5, False, MUT)
bullets(s, 7.35, 1.68, 5.4, 4.8, [
    ("时间/步骤 → 位置：", "t 由选点索引插值；step 定阶段与 attractor；x/y/z 是规划输入，不由度规反算。"),
    ("位置 → 力/距离：", "d_min 为到 432 个模块盒面的 Minkowski 最小距离；进入 5mm 接触包络才产生斥力，上限 18N。"),
    ("势能：", "吸引势 0.5·||xyz−attractor||²/L²；排斥势 Σ0.5·(18·max(0,1−d/gate))²。"),
    ("代价 cost：", "0.5·V_r3+0.3·V_f+0.15·V_s3；与面板 Φ 是两个不同量，不混算。"),
    ("修正 δ：", "δ=−g⁻¹∇Φ（仅位置 3 维子块），|δ|≤2mm/拍；δ 不在 11 维向量内，也不是平行坐标轴。"),
], size=11.4, gap=10)

# ───────────── S8 实测数据 ─────────────
s = sld()
head(s, "07  实测数据", "全部数字来自本机真实接口与页面截图，非理论推算", 8)
table(s, 0.85, 1.68, 11.6,
      ["项目", "结果", "条件"],
      [3.3, 4.5, 3.8],
      [["项目", "结果", "条件"],
       ["安全管道", "66 点 / 271.41mm / 最小净空 79.98mm", "cor_57465a20，20mm 包络，valid"],
       ["场景契约", "409,047 字节 / gzip 54,827 字节", "432 障碍 / 74 任务 / 2468 点 / 26.1ms"],
       ["修正接口", "p50 0.47ms / p99 0.74ms", "单连接 500 次，keep-alive + 关 Nagle"],
       ["修正收敛", "5.70 → 3.71 → 1.75 → 0.52mm（4 拍）", "自然梯度律，剩余轴向分量"],
       ["11D 示例点", "Φ=138.264（71.909+66.355）", "i=1184；δ 未截断 1669.62 → 2.00mm"],
       ["节拍 / 产出", "11.28s/件（319 UPH）/ 排程 435.2 UPH", "串行与并行口径分开，不混用"]],
      fs=10, row_h=0.46)
tb(s, 0.85, 5.25, 11.6, 0.6, "页面可视化消费同一批真实接口数据；安全管道算法 solve_corridor() 零改动。", 11, False, CY)
tb(s, 0.85, 5.80, 11.6, 0.9, "两条节拍口径不可混用：对外承诺取串行 319 UPH；契约排程 435.2 UPH 仅用于并行可行性评估。", 11, False, WARN)

# ───────────── S9 工程落地 ─────────────
s = sld()
head(s, "08  工程实现", "四个数字说明它能不能上产线", 9)
card(s, 0.85, 1.78, 2.85, 2.15, "修正延迟 p50", "0.47", "毫秒（keep-alive + 关 Nagle）", "连续 500 次：p90 0.60 / p99 0.74ms")
card(s, 3.95, 1.78, 2.85, 2.15, "单拍位移上限", "2", "毫米/拍（rate_cap）", "数学步长再大也不直接下发")
card(s, 7.05, 1.78, 2.85, 2.15, "力栅栏", "±18", "牛（超过即不注入）", "接触即退让，不压伤金手指")
card(s, 10.15, 1.78, 2.55, 2.15, "最小净空", "79.98", "毫米（当前管道）", "66 点 / 271.41mm / valid")
bullets(s, 0.9, 4.25, 11.9, 2.2, [
    ("单一契约：", "地形 / 排程 / 轨迹合并为 409KB JSON，gzip 后 54.8KB；缓存按源指纹失效重建。"),
    ("两套修正律：", "natural_gradient 与 proportional 可同台对照，插装类工序用比例律消除轴向残余。"),
    ("可核验：", "每个采样点带最近距离与弧长；3D 管道、切面、平行坐标、因果表全部真源可查。"),
], size=12.8, gap=11)

# ───────────── S10 六窗 HMI ─────────────
s = sld()
head(s, "09  落地形态", "一屏六窗：同一时间轴上的六个物理视角", 10)
if (SHOT / "hmi_manifold_6win_20261214.png").exists():
    pic(s, SHOT / "hmi_manifold_6win_20261214.png", 0.55, 1.78, w=8.6)
    tb(s, 0.58, 5.72, 8.5, 0.3, "六窗 HMI：势场图 / 姿态球 / 代价仪表 / 力觉示波 / 甘特 / 总能量", 9.5, False, MUT)
bullets(s, 9.48, 1.80, 3.4, 4.4, [
    ("R³ 势场图：", "引力坑与 432 座排斥山，轨迹按法向力着色。"),
    ("T¹ 甘特：", "74 步起止与游标，UPH 直接读出。"),
    ("C¹ / V：", "代价表盘与总能量曲线，峰值可复核。"),
], size=12, gap=12)
tb(s, 9.48, 5.55, 3.4, 1.0, "契约：2468 点 / 74 任务\n432 障碍 / 5Hz 采样", 10, False, CY)

# ───────────── S11 价值 ─────────────
s = sld()
head(s, "10  客户价值", "省的不是算法，是换型、返工与被索赔的时间", 11)
for i, (t1, t2) in enumerate([
    ("零刮擦", "力栅栏 + 20mm 包络推离 + 2mm/拍截断三重约束，插拔无损可复现"),
    ("不拖节拍", "亚毫秒修正接口，11.28 秒/件节拍内不额外占时"),
    ("换型只改配置", "公差与限速进矩阵，新机种不改算法代码"),
    ("可定责", "逐分量 provenance + 可复核间隙 + 因果表，故障定位不靠猜"),
]):
    l = 0.85 + (i % 2) * 6.05
    t = 1.80 + (i // 2) * 2.05
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(t), Inches(5.6), Inches(1.75))
    box.fill.solid(); box.fill.fore_color.rgb = BG2; box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43); box.shadow.inherit = False; box.adjustments[0] = 0.07
    tb(s, l + 0.3, t + 0.2, 5.0, 0.35, t1, 16, True, CY)
    tb(s, l + 0.3, t + 0.68, 5.0, 0.9, t2, 11, False, MUT, spacing=1.4)
tb(s, 0.85, 5.92, 11.6, 0.7, "壁垒不在公式，而在“公式—接口—可核验几何证据”三件套被同一条链路串起来。", 13, False, RGBColor(0xB8, 0xC8, 0xDE))

# ───────────── S12 结语 ─────────────
s = sld()
band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(7.44), Inches(13.333), Inches(0.06))
band.fill.solid(); band.fill.fore_color.rgb = CY; band.line.fill.background(); band.shadow.inherit = False
tb(s, 1.1, 2.35, 11.2, 1.4, "用高维几何，兜底物理世界", 52, True, TXT)
tb(s, 1.1, 3.85, 11.2, 0.6, "位置只是开始，力、公差、代价与可解释性才是产线的真实约束。", 19, False, RGBColor(0xB8, 0xC8, 0xDE))
ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.15), Inches(4.75), Inches(2.0), Emu(19050))
ln.fill.solid(); ln.fill.fore_color.rgb = CY; ln.line.fill.background(); ln.shadow.inherit = False
tb(s, 1.1, 5.05, 8.0, 0.35, "苏州智蜂创元科技有限公司  ·  2026 年 12 月 17 日", 12, False, MUT)

prs.save(OUT)
print("PPT:", OUT, "%.0f KB" % (OUT.stat().st_size / 1024), "| slides:", len(prs.slides._sldIdLst))

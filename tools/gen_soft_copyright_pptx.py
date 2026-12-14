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
OUT = ROOT / "docs" / "软著" / "04_11D流形引擎_产品汇报_V1.0.pptx"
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


# ───────────── S1 封面 ─────────────
s = sld()
band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(13.333), Inches(0.06))
band.fill.solid()
band.fill.fore_color.rgb = CY
band.line.fill.background()
band.shadow.inherit = False

tb(s, 1.1, 1.55, 11, 0.4, "具身智能 · 精密装配 · 高维控制", 13, False, CY)
tb(s, 1.1, 2.05, 11.4, 1.5, "11D 流形引擎", 64, True, TXT)
tb(s, 1.1, 3.45, 11.4, 1.0, "把工艺法则写进度规矩阵，把物理安全做成可核验的数值", 22, False, RGBColor(0xB8, 0xC8, 0xDE))
ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.1), Inches(4.42), Inches(2.2), Emu(19050))
ln.fill.solid()
ln.fill.fore_color.rgb = CY
ln.line.fill.background()
ln.shadow.inherit = False
tb(s, 1.1, 4.72, 6.2, 0.35, "面向光模块摆盘与插拔工序的控制与规划微服务", 14, False, MUT)
tb(s, 1.1, 5.95, 6.0, 0.32, "苏州智蜂创元科技有限公司", 13, True, TXT)
tb(s, 1.1, 6.30, 6.0, 0.32, "V1.0   产品版本 v5.50.788   2026 年 12 月", 12, False, MUT)
card(s, 8.55, 5.18, 3.9, 1.72, "实测修正延迟 (p50)", "0.47", "毫秒 · 单连接 keep-alive", "p99 0.74 ms · 响应约 400 字节")

# ───────────── S2 痛点 ─────────────
s = sld()
head(s, "01  业务痛点", "大模型能动，但不能“负责”", 2)
bullets(s, 0.85, 1.78, 6.5, 3.9, [
    ("认知与执行错位：", "视觉语言模型输出的是概率性粗意图，缺少毫米级物理常识，直接驱动电机等于把安全交给抽样。"),
    ("传统控制维度不足：", "PID 只看三轴误差，无法同时表达受力上限、径向与轴向公差、置信度与代价。"),
    ("节拍压力：", "每件 11.28 秒的节拍下，单次决策可用时间只有毫秒量级，重模型无法进入内环。"),
    ("调试不可信：", "日志里“有值”不等于“链路真跑”，无真值维度被默认值填满，故障无法定责。"),
], size=14.5, gap=14)
box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.75), Inches(1.78), Inches(4.75), Inches(4.5))
box.fill.solid()
box.fill.fore_color.rgb = RGBColor(0x1A, 0x12, 0x18)
box.line.color.rgb = RGBColor(0x4A, 0x24, 0x2C)
box.shadow.inherit = False
box.adjustments[0] = 0.05
tb(s, 8.05, 2.0, 4.2, 0.3, "缺的那一层", 12, True, WARN)
tb(s, 8.05, 2.42, 4.2, 3.6,
   "一个既不接管“想”，也不替代“动”的中间层：\n\n"
   "它把工艺约束变成数学结构，\n"
   "把安全边界变成可复核的数字，\n"
   "把毫秒级修正做成轻量接口。\n\n"
   "这就是 11D 流形引擎要占的位置。",
   14, False, RGBColor(0xD9, 0xC7, 0xC7), spacing=1.45)

# ───────────── S3 定位 ─────────────
s = sld()
head(s, "02  产品定位", "低频规划 + 高频修正：双轨制微服务", 3)
for i, (t1, t2, t3) in enumerate([
    ("低频规划  0.2 秒级", "安全管道生成", "六航点 → 4mm 采样 → 432 个障碍盒面距离 → 松弛推离\n66 点 / 203.83 mm / 最小间隙 20.00 mm"),
    ("引擎内核  11D", "度规与势场", "g = diag(1/σ²) 归一化 · 径向/轴向权重差 400 倍\n势能 Φ 与自然梯度 δ = −g⁻¹∇Φ"),
    ("高频修正  亚毫秒", "每拍只回 3 个数", "偏差 → 各轴增益 → 力觉柔顺 → 2mm 截断\np50 0.47 ms · p99 0.74 ms · 约 400 字节"),
]):
    l = 0.85 + i * 4.06
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(1.85), Inches(3.78), Inches(3.05))
    box.fill.solid()
    box.fill.fore_color.rgb = BG2
    box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43)
    box.shadow.inherit = False
    box.adjustments[0] = 0.06
    tb(s, l + 0.26, 2.03, 3.3, 0.3, t1, 11, False, CY)
    tb(s, l + 0.26, 2.36, 3.3, 0.4, t2, 17, True, TXT)
    tb(s, l + 0.26, 2.92, 3.28, 1.85, t3, 10.5, False, MUT, spacing=1.45)
tb(s, 0.85, 5.15, 11.6, 1.2,
   "解耦点：AI 只负责“去哪”，引擎负责“怎么去才不碰、才不超力、才够快”。"
   "换机种时改公差与限速，不改算法代码。", 14, False, RGBColor(0xB8, 0xC8, 0xDE), spacing=1.35)

# ───────────── S4 11D ─────────────
s = sld()
head(s, "03  核心建模", "11 维相空间：位置之外的六个约束", 4)
tb(s, 0.85, 1.72, 4.6, 0.5, "为什么是 11 维", 15, True, CY)
bullets(s, 0.85, 2.12, 4.55, 4.2, [
    ("4 维时空：", "X / Y / Z 与时间 T，管住“在哪、什么时候到”。"),
    ("3 维受力：", "由障碍距离换算的法向与切向作用力，管住“能压多狠”。"),
    ("2 维公差：", "径向 0.3 mm、轴向 6.0 mm，管住“偏多少算废”。"),
    ("2 维决策量：", "置信度与综合代价，管住“看不清时该不该继续”。"),
], size=13, gap=13)
table(s, 5.85, 1.72, 6.7,
      ["#", "分量", "单位", "来源"],
      [1.4, 1.75, 1.3, 2.25],
      [["序号", "分量", "单位", "来源"],
       ["0–2", "X / Y / Z", "mm", "实测·排程"],
       ["3", "T", "s", "排程"],
       ["4–6", "Fx / Fy / Fz", "N", "几何推导"],
       ["7", "σ_r", "mm", "配置"],
       ["8", "σ_a", "mm", "配置"],
       ["9", "c 置信度", "—", "采集（可缺席）"],
       ["10", "C 代价", "—", "推导"]],
      fs=10, row_h=0.35)
tb(s, 5.85, 5.42, 6.7, 1.1,
   "缺真值就返回空值并标记“缺席”，不用默认值凑满 11 维——这是能拿去定责的前提。",
   11, False, MUT, spacing=1.35)

# ───────────── S5 算法 ─────────────
s = sld()
head(s, "04  核心算法", "引力坑、排斥山与度规扭曲", 5)
if (SHOT / "tray_scene_20261214_070725.png").exists():
    pic(s, SHOT / "tray_scene_20261214_070725.png", 0.6, 1.68, w=7.9)
    tb(s, 0.62, 4.90, 7.9, 0.3, "俯视势场图：红色引力坑、蓝色排斥山、按法向力着色的轨迹", 9.5, False, MUT)
bullets(s, 8.78, 1.75, 4.0, 4.3, [
    ("吸引项：", "目标点形成低势能坑，轨迹沿梯度滑入。"),
    ("排斥项：", "432 个模块盒各自产生斥力，距离越近越陡。"),
    ("度规分配：", "同样 1 mm 偏差，径向增益是轴向的 400 倍。"),
    ("截断：", "数学步长可到 1669 mm，实际每拍只走 2 mm。"),
], size=12.5, gap=13)
tb(s, 8.78, 5.62, 4.0, 0.9, "Φ = 138.264（吸引 71.909 + 排斥 66.355）\n∇Φ = (−0.112, −0.212, −41.463)", 10, False, CY)

# ───────────── S6 工程落地 ─────────────
s = sld()
head(s, "05  工程实现", "四个数字说明它能不能上产线", 6)
card(s, 0.85, 1.80, 2.85, 2.15, "修正延迟 p50", "0.47", "毫秒（keep-alive + 关 Nagle）", "连续 500 次：p90 0.60 / p99 0.74 ms")
card(s, 3.95, 1.80, 2.85, 2.15, "单拍位移上限", "2", "毫米 / 拍（rate_cap）", "数学步长再大也不直接下发")
card(s, 7.05, 1.80, 2.85, 2.15, "力栅栏", "±18", "牛（超过即不注入）", "接触即退让，不压伤金手指")
card(s, 10.15, 1.80, 2.55, 2.15, "场景契约", "409", "KB · gzip 后 54.5 KB", "缓存命中 1.0–1.2 ms")
bullets(s, 0.9, 4.30, 11.9, 2.2, [
    ("单一契约：", "地形 / 排程 / 轨迹合并为一个 JSON，前端不拼装，缓存按源指纹失效重建（275–320 ms）。"),
    ("两套修正律：", "natural_gradient 与 proportional 可同台对照，插装类工序用比例律消除轴向残余。"),
    ("可核验：", "每个采样点带最近距离与累积弧长，最小间隙可被第三方复现。"),
], size=13, gap=11)

# ───────────── S7 实测 ─────────────
s = sld()
head(s, "06  实测数据", "全部数字来自本机实测，非理论推算", 7)
table(s, 0.85, 1.72, 11.6,
      ["项目", "结果", "条件"],
      [3.4, 4.2, 4.0],
      [["项目", "结果", "条件"],
       ["管道规划", "66 点 / 203.83 mm / 最小间隙 20.00 mm", "432 障碍，101 轮松弛，15–102 ms"],
       ["修正收敛", "5.70 → 3.71 → 1.75 → 0.52 mm（4 拍）", "自然梯度律，残差集中在轴向"],
       ["势能下降", "178.78 → 74.9 → 15.5 → 0.0", "同一收敛过程"],
       ["契约构建 / 命中", "275–320 ms / 1.0–1.2 ms", "2468 点，源指纹判定"],
       ["单件节拍", "11.28 秒 / 件（319 UPH）", "串行段表口径"],
       ["排程产出", "435.2 UPH", "并行任务口径，仅用于可行性"]],
      fs=10.5, row_h=0.5)
tb(s, 0.85, 5.95, 11.6, 0.6, "两条节拍口径不可混用：对外承诺取串行 319 UPH，并行 435.2 只用于排程评估。", 11, False, WARN)

# ───────────── S8 场景 ─────────────
s = sld()
head(s, "07  落地形态", "一屏六窗：同一时间轴上的六个物理视角", 8)
if (SHOT / "hmi_manifold_6win_20261214.png").exists():
    pic(s, SHOT / "hmi_manifold_6win_20261214.png", 0.55, 1.78, w=8.6)
    tb(s, 0.58, 5.72, 8.5, 0.3, "六窗 HMI：势场图 / 姿态球 / 代价仪表 / 力觉示波 / 甘特 / 总能量，同一时间轴联动", 9.5, False, MUT)
bullets(s, 9.48, 1.80, 3.4, 4.4, [
    ("R³ 势场图：", "引力坑与 432 座排斥山，轨迹按法向力着色。"),
    ("T¹ 甘特：", "74 步起止与游标，UPH 435.2 直接读出。"),
    ("C¹ / V：", "代价表盘与总能量曲线，峰值 0.607 可复核。"),
], size=12, gap=12)
tb(s, 9.48, 5.55, 3.4, 1.0, "第 1 行：203.8 mm / 102 拍\n契约：2468 点 / 435.2 UPH", 10, False, CY)

# ───────────── S9 价值 ─────────────
s = sld()
head(s, "08  客户价值", "省的不是算法，是换型与被索赔的时间", 9)
for i, (t1, t2) in enumerate([
    ("零刮擦", "力栅栏 + 包络推离 + 速率截断三重约束，插拔无损可复现"),
    ("不拖节拍", "亚毫秒修正接口，11.28 秒/件节拍内不额外占时"),
    ("换型只改配置", "公差与限速进矩阵，新机种不改算法代码"),
    ("可定责", "逐分量溯源与可复核间隙，故障定位不靠猜"),
]):
    l = 0.85 + (i % 2) * 6.05
    t = 1.80 + (i // 2) * 2.05
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(t), Inches(5.6), Inches(1.75))
    box.fill.solid()
    box.fill.fore_color.rgb = BG2
    box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43)
    box.shadow.inherit = False
    box.adjustments[0] = 0.07
    tb(s, l + 0.3, t + 0.2, 5.0, 0.35, t1, 16, True, CY)
    tb(s, l + 0.3, t + 0.68, 5.0, 0.9, t2, 11, False, MUT, spacing=1.4)
tb(s, 0.85, 5.92, 11.6, 0.7, "壁垒不在公式，而在“公式—接口—可核验证据”三件套被同一条链路串起来。", 13, False, RGBColor(0xB8, 0xC8, 0xDE))

# ───────────── S10 结语 ─────────────
s = sld()
band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(7.44), Inches(13.333), Inches(0.06))
band.fill.solid()
band.fill.fore_color.rgb = CY
band.line.fill.background()
band.shadow.inherit = False
tb(s, 1.1, 2.35, 11.2, 1.4, "用高维几何，兜底物理世界", 52, True, TXT)
tb(s, 1.1, 3.85, 11.2, 0.6, "位置只是开始，力、公差与代价才是产线的真实约束。", 20, False, RGBColor(0xB8, 0xC8, 0xDE))
ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.15), Inches(4.75), Inches(2.0), Emu(19050))
ln.fill.solid()
ln.fill.fore_color.rgb = CY
ln.line.fill.background()
ln.shadow.inherit = False
tb(s, 1.1, 5.05, 7.0, 0.35, "苏州智蜂创元科技有限公司  ·  2026 年 12 月", 12, False, MUT)

prs.save(OUT)
print("PPT:", OUT, "%.0f KB" % (OUT.stat().st_size / 1024), "| slides:", len(prs.slides.__iter__.__self__._sldIdLst))

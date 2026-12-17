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
tb(s, 1.1, 1.45, 11, 0.4, "计算机软件著作权 V1.0 · 技术方案", 13, False, CY)
tb(s, 1.1, 1.92, 12.0, 1.4, "11D 流形引擎控制与规划微服务软件", 46, True, TXT)
tb(s, 1.1, 3.35, 11.4, 1.0, "安全通道规划、每拍纠偏与 11 维状态可视化", 21, False, RGBColor(0xB8, 0xC8, 0xDE))
ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.1), Inches(4.28), Inches(2.2), Emu(19050))
ln.fill.solid(); ln.fill.fore_color.rgb = CY; ln.line.fill.background(); ln.shadow.inherit = False
tb(s, 1.1, 4.58, 7.0, 0.35, "登记版本 V1.0 · 产品版本 v5.50.788", 14, False, MUT)
tb(s, 1.1, 5.78, 6.0, 0.32, "苏州智蜂创元科技有限公司", 13, True, TXT)
tb(s, 1.1, 6.04, 6.4, 0.32, "2026 年 12 月 17 日", 12, False, MUT)
tb(s, 1.1, 6.42, 7.0, 0.32, "作者（发明人）：倪莹祥、储林波   联系电话：15840273872", 11, False, MUT)
card(s, 8.45, 4.95, 4.0, 1.85, "安全管道实测", "79.98", "mm · 最小净空（cor_57465a20）", "66 点 · 271.41mm · 20mm 包络 · valid")

# ───────────── S2 项目背景 ─────────────
s = sld()
head(s, "01  项目背景与建设目标", "上层任务意图与底层执行器之间的安全控制层", 2)
bullets(s, 0.85, 1.75, 6.6, 4.2, [
    ("任务接口：", "上层模型输出任务级意图，底层执行器接收位置修正量；系统需要统一的安全约束、几何校验与状态记录接口。"),
    ("状态维度：", "常规 PID 控制使用三轴误差；本软件在 11 维状态向量中同时记录位置、时间、三轴力、径向与轴向公差、confidence 与 cost。"),
    ("节拍条件：", "串行段表节拍 11.28 秒/件；修正接口需要毫秒级响应，单拍修正量限制在 2mm。"),
    ("建设目标：", "在 8888 端口实现安全通道规划、每拍纠偏、统一场景契约、11D 调试接口与几何可视化页面。"),
], size=13.2, gap=13)
box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(7.80), Inches(1.75), Inches(4.70), Inches(4.45))
box.fill.solid(); box.fill.fore_color.rgb = BG2; box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43); box.shadow.inherit = False; box.adjustments[0] = 0.05
tb(s, 8.08, 1.98, 4.15, 0.3, "系统边界与数据规模", 12, True, CY)
tb(s, 8.08, 2.38, 4.15, 3.6,
   "安全通道层（本软件）\nσr=0.3mm、σa=6mm，用于安全通道跟踪与避障纠偏\n\n"
   "精准放置层（独立服务）\nSE(3)+yaw，公差 xy±0.8mm、z±0.4mm、yaw±0.5°\n\n"
   "运行入口\n/space/manifold、/space/tray/hmi/manifold、/api/v1/manifold/*\n\n"
   "场景数据\n432 个障碍盒、74 个任务、2468 个 5Hz 轨迹点",
   11.2, False, RGBColor(0xD5, 0xDD, 0xE8), spacing=1.35)

# ───────────── S3 系统架构 ─────────────
s = sld()
head(s, "02  系统架构与接口", "配置、规划、修正三层接口与同源场景数据", 3)
for i, (t1, t2, t3) in enumerate([
    ("接口层 · 8888", "配置与规划", "POST /constraints → config_id、g_diag、cond=400\nPOST /plan → 66 点安全管道、271.41mm、最小净空 79.98mm"),
    ("算法层", "度规与势场", "g=diag(1/σr²,1/σr²,1/σa²,1,…,1)\nΦ_attract 与 Φ_repel；δ=−g⁻¹∇Φ；2mm/拍限幅"),
    ("执行层", "每拍纠偏", "POST /correct → Δx/Δy/Δz、is_injected\np50 0.47ms、p99 0.74ms；±18N 力栅栏"),
]):
    l = 0.85 + i * 4.06
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(1.80), Inches(3.78), Inches(3.05))
    box.fill.solid(); box.fill.fore_color.rgb = BG2; box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43); box.shadow.inherit = False; box.adjustments[0] = 0.06
    tb(s, l + 0.26, 1.98, 3.3, 0.3, t1, 11, False, CY)
    tb(s, l + 0.26, 2.31, 3.3, 0.4, t2, 17, True, TXT)
    tb(s, l + 0.26, 2.87, 3.28, 1.85, t3, 10.3, False, MUT, spacing=1.42)
tb(s, 0.85, 5.16, 11.6, 1.25,
   "常驻进程：zmax-space-8888.service；页面与接口同进程提供。\n"
   "数据接口：/scene、/scene/summary、/debug/state；页面：/space/manifold 六段结构。", 12.5, False, RGBColor(0xB8, 0xC8, 0xDE), spacing=1.4)

# ───────────── S4 状态与几何主体 ─────────────
s = sld()
head(s, "03  11 维物理相空间", "状态向量、来源标记与安全管道数据", 4)
if (SHOT / "manifold_overview_20261217.png").exists():
    pic(s, SHOT / "manifold_overview_20261217.png", 0.45, 1.55, w=4.75)
    tb(s, 0.48, 6.55, 4.8, 0.35, "运行页面 /space/manifold 截图（2026-12-17）", 9, False, MUT)
bullets(s, 5.55, 1.70, 7.1, 4.2, [
    ("状态向量：", "分量顺序为 x、y、z、t、Fx、Fy、Fz、σr、σa、confidence、cost；σr=0.3mm、σa=6mm 为配置常量。"),
    ("来源标记：", "measured:plan、derived:geometry、configured:constraints、absent、derived:cost；confidence 无真值返回 null。"),
    ("几何主体：", "页面左侧 3D 画布绘制 66 点安全管道、432 个障碍盒、20mm 包络环与当前选点；右侧显示 11 维椭球、11×11 度规矩阵与状态表。"),
    ("度规参数：", "原始权重 1/σr²、1/σr²、1/σa²；归一化条件数 cond=400；增益 XY=1、Z=0.0025。"),
], size=11.8, gap=11)
tb(s, 5.55, 5.95, 7.1, 0.85, "数据接口：/plan、/scene、/debug/state；solve_corridor() 算法未修改。", 10.5, False, CY)

# ───────────── S5 椭球推导 ─────────────
s = sld()
head(s, "04  度规单位球与椭球推导", "正定二次型与各向异性容差椭球", 5)
bullets(s, 0.85, 1.70, 5.55, 4.65, [
    ("定义：", "度规 g 定义长度平方 ||Δ||²_g = ΔᵀgΔ；对角阵 g=diag(1/σr²,1/σr²,1/σa²,1,…,1)。"),
    ("单位球：", "取 ||Δ||²_g ≤ 1，展开为 (Δx/σr)²+(Δy/σr)²+(Δz/σa)²+Δt²+…≤1。"),
    ("代入：", "σr=0.3mm、σa=6mm 时 (Δx/0.3)²+(Δy/0.3)²+(Δz/6)²≤1；半轴为 0.3/0.3/6mm，Z 半轴为 X/Y 的 20 倍。"),
    ("轴对齐：", "g 为对角阵，椭球无旋转；势能 V=0.5ΔᵀgΔ 的等值面为同心椭球族。"),
    ("模型边界：", "本模型为 R¹¹ 平坦空间上的常值对角度规，曲率 0、可缩；卡拉比-丘流形为复 3 维紧致 Kähler 流形，本页面不包含弯曲复结构或孔洞模型。"),
], size=11.4, gap=10)
if (SHOT / "manifold_ellipsoid_20261217.png").exists():
    pic(s, SHOT / "manifold_ellipsoid_20261217.png", 6.55, 1.72, w=6.25)
    tb(s, 6.58, 5.45, 6.2, 0.35, "运行页面：椭球推导与二维半轴、三维椭球、势能等势面", 9.5, False, MUT)
tb(s, 6.58, 5.92, 6.2, 0.9, "Φ_attract = 0.5·||xyz−attractor||²/L²（L=50mm）\nΦ_repel = Σ0.5·(18·max(0,1−d/gate))²（gate=5mm）", 10.3, False, CY, spacing=1.3)

# ───────────── S6 高维切面 ─────────────
s = sld()
head(s, "05  高维切面与平行坐标", "二维切面与 11 轴状态投影", 6)
if (SHOT / "manifold_slice_20261217.png").exists():
    pic(s, SHOT / "manifold_slice_20261217.png", 0.55, 1.68, w=7.85)
    tb(s, 0.58, 5.60, 7.8, 0.35, "运行页面：二维切面（左）与 11 轴平行坐标（右）", 9.5, False, MUT)
bullets(s, 8.65, 1.70, 4.15, 4.6, [
    ("二维切面：", "任选两个维度，禁止同维；显示窗口内 250 个契约轨迹投影、单位度规椭圆与势场热力；两轴按 ±3.5σ 显示。"),
    ("平行坐标：", "11 根轴对应 11 维状态；2468 点按 step=35 取样 71 条；每条灰线对应一个采样时刻的完整状态向量；青线为当前选点。"),
    ("标注说明：", "灰线交叉不对应相关系数，系统未计算相关系数；轴顺序改变交叉数量，不改变数据。"),
    ("缺值显示：", "confidence 无真值返回 null，平行坐标在该轴断线。"),
], size=11.3, gap=10)

# ───────────── S7 状态量依赖关系 ─────────────
s = sld()
head(s, "06  11 维状态量依赖关系", "状态量输入、计算式与计算规则", 7)
if (SHOT / "manifold_causal_20261217.png").exists():
    pic(s, SHOT / "manifold_causal_20261217.png", 0.45, 1.65, w=6.65)
    tb(s, 0.48, 5.15, 6.6, 0.35, "运行页面：11 维状态量依赖关系表", 9.5, False, MUT)
bullets(s, 7.35, 1.68, 5.4, 4.8, [
    ("时间与步骤：", "t 由选点索引插值；step 由甘特表确定并选择 attractor；x/y/z 来自 plan 轨迹插值，provenance=measured:plan。"),
    ("距离与力：", "d_min 为到 432 个模块盒面的 Minkowski 最小距离；d_min≥5mm 时 F=0；5mm 接触包络内 |F|=min(18,18(1−d_min/5)) N。"),
    ("势能：", "Φ_attract=0.5·||xyz−attractor||²/L²；Φ_repel=Σ0.5·(18·max(0,1−d/gate))²。"),
    ("代价 cost：", "cost=0.5·V_r3+0.3·V_f+0.15·V_s3；与 debug 面板 Φ 为不同量，不混合计算。"),
    ("修正 δ：", "δ=−g⁻¹∇Φ（仅位置三维子块），|δ|≤2mm/拍；δ 不在 11 维状态向量内，也不作为平行坐标轴。"),
], size=11.3, gap=10)

# ───────────── S8 测试数据 ─────────────
s = sld()
head(s, "07  接口测试数据", "2026-12-17 本机测试记录（Intel x86_64、Ubuntu 22.04）", 8)
table(s, 0.85, 1.68, 11.6,
      ["项目", "实测值", "测试条件"],
      [3.3, 4.5, 3.8],
      [["项目", "实测值", "测试条件"],
       ["安全管道", "66 点 / 271.41mm / 最小净空 79.98mm", "cor_57465a20，20mm 包络，valid"],
       ["场景契约", "409,047 字节 / gzip 54,827 字节 / 13.4%", "432 障碍 / 74 任务 / 2468 点 / built 26.1ms"],
       ["修正接口", "p50 0.47ms / p90 0.60ms / p99 0.74ms", "单连接 500 次，keep-alive + 关闭 Nagle"],
       ["修正收敛", "5.70 → 3.71 → 1.75 → 0.52mm（4 拍）", "natural_gradient 修正律"],
       ["11D 示例点", "i=1184：Φ=138.264（71.909+66.355）", "δ 未截断 1669.62mm → 截断 2.00mm"],
       ["节拍 / 产出", "11.28s/件（319 UPH）/ 排程 435.2 UPH", "串行段表与并行排程分别记录"]],
      fs=10, row_h=0.46)
tb(s, 0.85, 5.25, 11.6, 0.55, "页面与接口使用同一批数据；solve_corridor() 在本版本未修改。", 11, False, CY)
tb(s, 0.85, 5.80, 11.6, 0.85, "串行段表统计：11.28 秒/件（319 UPH）；契约并行排程统计：435.2 UPH，仅用于排程评估。", 11, False, WARN)

# ───────────── S9 约束参数 ─────────────
s = sld()
head(s, "08  约束参数与安全机制", "运行参数、限幅与告警字段", 9)
card(s, 0.85, 1.78, 2.85, 2.15, "修正接口 p50", "0.47", "毫秒（keep-alive + 关闭 Nagle）", "连续 500 次：p90 0.60ms / p99 0.74ms")
card(s, 3.95, 1.78, 2.85, 2.15, "单拍位移上限", "2", "毫米/拍（rate_cap）", "单拍修正量经限幅后下发")
card(s, 7.05, 1.78, 2.85, 2.15, "力栅栏", "±18", "牛", "任一轴超过门限时不注入修正")
card(s, 10.15, 1.78, 2.55, 2.15, "最小净空", "79.98", "毫米（cor_57465a20）", "66 点 / 271.41mm / valid")
bullets(s, 0.9, 4.22, 11.9, 2.35, [
    ("管道参数：", "安全包络 20mm；采样步长 4mm；输出 66 个采样点；最小净空 79.98mm。"),
    ("层间边界：", "layer=safety_corridor_only；精准放置层 SE(3)+yaw，公差 xy±0.8mm、z±0.4mm、yaw±0.5°；硬否决 <0.5mm 或 >5N。"),
    ("告警字段：", "near_obstacle、force_over_gate、out_of_tolerance、corridor_not_found、config_not_found、param_invalid、stale_contract。"),
    ("缓存策略：", "管道缓存 1800s、最多 64 条；场景契约按源文件指纹重建。"),
], size=12.4, gap=10)

# ───────────── S10 六窗 HMI ─────────────
s = sld()
head(s, "09  统一场景契约与六窗 HMI", "同源 5Hz 数据与六个视图", 10)
if (SHOT / "hmi_manifold_6win_20261214.png").exists():
    pic(s, SHOT / "hmi_manifold_6win_20261214.png", 0.55, 1.78, w=8.6)
    tb(s, 0.58, 5.72, 8.5, 0.3, "六窗 HMI：R³ 势场图、S³ 姿态球、F³ 力觉示波、T¹ 甘特、C¹ 代价仪表、V 总能量", 9.5, False, MUT)
bullets(s, 9.48, 1.80, 3.4, 4.5, [
    ("场景契约：", "meta、static_terrain、dynamic_schedule、trajectory_stream 四段；432 障碍、74 任务、2468 点、5Hz、总时长 496.35s。"),
    ("排程统计：", "并行任务统计 UPH 435.2；串行段表 11.28s/件（319 UPH）。"),
    ("单窗参数：", "only=3d|att|force|time|cost|v；页面采用固定视窗，播放过程不改变视角。"),
], size=11.6, gap=11)
tb(s, 9.48, 5.55, 3.4, 1.0, "契约体积：409,047 字节\ngzip：54,827 字节", 10.2, False, CY)

# ───────────── S11 工程交付 ─────────────
s = sld()
head(s, "10  工程交付与运维", "配置化换型、数据溯源、接口时延与部署方式", 11)
for i, (t1, t2) in enumerate([
    ("换型配置化", "公差、权重与限速通过 /constraints 下发；产品换型不修改算法代码；度规与增益由配置计算。"),
    ("数据可溯源", "管道逐点记录最近障碍距离与弧长；11D 状态逐分量 provenance；无真值返回 null 并在平行坐标断线。"),
    ("接口时延", "keep-alive 长连接并关闭 Nagle；修正接口 p50 0.47ms、p99 0.74ms；响应返回三项修正量与诊断字段。"),
    ("部署方式", "zmax-space-8888.service 常驻；端口 8888；页面与接口同进程；契约按源文件指纹自动重建。"),
]):
    l = 0.85 + (i % 2) * 6.05
    t = 1.80 + (i // 2) * 2.05
    box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(t), Inches(5.6), Inches(1.75))
    box.fill.solid(); box.fill.fore_color.rgb = BG2; box.line.color.rgb = RGBColor(0x1D, 0x2C, 0x43); box.shadow.inherit = False; box.adjustments[0] = 0.07
    tb(s, l + 0.3, t + 0.2, 5.0, 0.35, t1, 16, True, CY)
    tb(s, l + 0.3, t + 0.68, 5.0, 0.9, t2, 10.6, False, MUT, spacing=1.35)
tb(s, 0.85, 5.92, 11.6, 0.7, "交付组成：软件说明书、源程序鉴别材料、登记信息表、产品汇报 PPT、3 个核心源码文件与 7 张运行截图。", 11.5, False, RGBColor(0xB8, 0xC8, 0xDE))

# ───────────── S12 交付内容 ─────────────
s = sld()
head(s, "11  交付内容与运行信息", "软件版本、代码规模、文档页数与运行入口", 12)
bullets(s, 0.85, 1.78, 11.8, 4.1, [
    ("软件名称：", "智蜂创元11D流形引擎控制与规划微服务软件 V1.0（产品版本 v5.50.788）"),
    ("核心源码：", "3 个模块，共 2809 行；源程序鉴别材料 58 页（清单 1 页 + 正文 57 页，每页 50 行，提交 2827 行）"),
    ("软件说明书：", "25 页；含 7 张运行截图（/space/manifold 5 张、六窗 HMI 1 张、摆盘场景 1 张）"),
    ("产品汇报 PPT：", "12 页；包含项目背景、系统架构、几何模型、接口数据、测试记录与交付内容"),
    ("运行入口：", "http://<主机>:8888/space/manifold；接口前缀 /api/v1/manifold；常驻服务 zmax-space-8888.service"),
    ("作者与电话：", "作者（发明人）：倪莹祥、储林波；联系电话：15840273872"),
    ("著作权人：", "苏州智蜂创元科技有限公司；开发完成日期 2026-12-17"),
], size=12.2, gap=10)
band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(7.44), Inches(13.333), Inches(0.06))
band.fill.solid(); band.fill.fore_color.rgb = CY; band.line.fill.background(); band.shadow.inherit = False

prs.save(OUT)
print("PPT:", OUT, "%.0f KB" % (OUT.stat().st_size / 1024), "| slides:", len(prs.slides._sldIdLst))

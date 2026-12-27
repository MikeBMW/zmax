#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""INTACT-Frenet 技术说明 deck —— 管道 Bishop 标架 + Frenet 增量预测 (真数据实测).

全部数字来自本仓库实测:
  reports/intact_frenet_5fold_summary.json   5 折基线对照
  src/lerobot/manifold/corridor_frenet.py    投影/反投影/度规/限幅
"""
import json
import os

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

ROOT = '/home/ubuntu/zmax'
OUT = os.path.join(ROOT, 'reports', 'INTACT-Frenet_管道标架技术说明_20261228.pptx')
SUM = os.path.join(ROOT, 'reports', 'intact_frenet_5fold_summary.json')

# palette (与 7 盘摆盘技术说明同款)
BG = RGBColor(0x0b, 0x11, 0x18)
PANEL = RGBColor(0x12, 0x1a, 0x24)
PANEL2 = RGBColor(0x16, 0x21, 0x2d)
WHITE = RGBColor(0xe8, 0xf1, 0xf8)
MUTED = RGBColor(0x93, 0xa6, 0xb8)
DIM = RGBColor(0x6b, 0x7f, 0x93)
CYAN = RGBColor(0x22, 0xd3, 0xee)
GREEN = RGBColor(0x34, 0xd3, 0x99)
PURPLE = RGBColor(0xa7, 0x8b, 0xfa)
PINK = RGBColor(0xf4, 0x72, 0xb6)
AMBER = RGBColor(0xfb, 0xbf, 0x24)
RED = RGBColor(0xf8, 0x71, 0x71)
LINE = RGBColor(0x2a, 0x3a, 0x4d)
FONT = 'Microsoft YaHei'

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
FOOT = 'Z-MAX · INTACT-Frenet · 管道标架技术说明'


def set_bg(slide, color=BG):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = color


def tb(slide, text, left, top, width, height, size=15, color=WHITE, bold=False,
       align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.06):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    for i, line in enumerate(text.split('\n')):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        r = p.add_run()
        r.text = line
        r.font.name = FONT
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color
    return box


def rect(slide, left, top, width, height, fill=PANEL, line=LINE, rounded=True):
    shp = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
        Inches(left), Inches(top), Inches(width), Inches(height))
    if rounded:
        try:
            shp.adjustments[0] = 0.08
        except Exception:
            pass
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(1)
    shp.shadow.inherit = False
    return shp


def pill(slide, text, left, top, width, color=CYAN, size=11):
    shp = rect(slide, left, top, width, 0.34, fill=PANEL2, line=color)
    tf = shp.text_frame
    tf.word_wrap = False
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = color
    return shp


def header(slide, kicker, title, sub='', idx=None):
    set_bg(slide)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.52), Inches(0.42),
                                 Inches(0.07), Inches(0.62))
    bar.fill.solid(); bar.fill.fore_color.rgb = CYAN; bar.line.fill.background()
    bar.shadow.inherit = False
    tb(slide, kicker.upper(), 0.72, 0.34, 8.0, 0.28, size=11, color=CYAN, bold=True)
    tb(slide, title, 0.72, 0.60, 11.8, 0.55, size=26, color=WHITE, bold=True)
    if sub:
        tb(slide, sub, 0.73, 1.16, 11.9, 0.3, size=12.5, color=MUTED)
    ln = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.52), Inches(1.53),
                                Inches(12.3), Inches(0.011))
    ln.fill.solid(); ln.fill.fore_color.rgb = LINE; ln.line.fill.background()
    ln.shadow.inherit = False
    if idx is not None:
        tb(slide, '%02d' % idx, 12.05, 6.98, 0.65, 0.25, size=10, color=DIM,
           align=PP_ALIGN.RIGHT)
    tb(slide, FOOT, 0.55, 7.0, 6.0, 0.22, size=9, color=DIM)


def bullets(slide, items, left, top, width, height, size=13.5, color=WHITE,
            bullet_color=CYAN, spacing=1.14, gap=6):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    for i, item in enumerate(items):
        if isinstance(item, tuple):
            main = item[0]
            sub = item[1] if len(item) > 1 else ''
            bcol = item[2] if len(item) > 2 else bullet_color
        else:
            main, sub, bcol = item, '', bullet_color
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = spacing
        p.space_after = Pt(gap)
        r0 = p.add_run(); r0.text = '▸ '
        r0.font.name = FONT; r0.font.size = Pt(size); r0.font.bold = True
        r0.font.color.rgb = bcol
        r1 = p.add_run(); r1.text = main
        r1.font.name = FONT; r1.font.size = Pt(size); r1.font.color.rgb = color
        if sub:
            r2 = p.add_run(); r2.text = '  ' + sub
            r2.font.name = FONT; r2.font.size = Pt(size - 3.2); r2.font.color.rgb = MUTED
    return box


def add_table(slide, rows, left, top, width, height, col_widths=None,
              font_size=10.5, header_size=10.5, row_h=0.34,
              header_fill=RGBColor(0x15, 0x2a, 0x3a),
              alt_fill=RGBColor(0x10, 0x18, 0x22), header_color=CYAN):
    nr, nc = len(rows), len(rows[0])
    shape = slide.shapes.add_table(nr, nc, Inches(left), Inches(top),
                                   Inches(width), Inches(height))
    tbl = shape.table
    if col_widths:
        tot = sum(col_widths)
        for i, w in enumerate(col_widths):
            tbl.columns[i].width = Emu(int(Inches(width) * w / tot))
    for r in range(nr):
        tbl.rows[r].height = Inches(row_h if r else max(row_h, 0.38))
        for c in range(nc):
            cell = tbl.cell(r, c)
            cell.margin_left = Inches(0.07)
            cell.margin_right = Inches(0.06)
            cell.margin_top = Inches(0.03)
            cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_fill if r == 0 else (alt_fill if r % 2 else PANEL)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            run = p.add_run()
            run.text = str(rows[r][c])
            run.font.name = FONT
            run.font.size = Pt(header_size if r == 0 else font_size)
            run.font.bold = (r == 0)
            run.font.color.rgb = header_color if r == 0 else WHITE
    return tbl


def arrow(slide, x1, y1, x2, y2, color=CYAN, width=1.8):
    conn = slide.shapes.add_connector(1, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    conn.line.color.rgb = color
    conn.line.width = Pt(width)
    try:
        conn.line.end_arrowhead = 2
    except Exception:
        pass
    return conn


def flowbox(slide, x, y, w, h, title, sub, accent=CYAN, tsize=12.5, ssize=9.5):
    rect(slide, x, y, w, h, fill=PANEL, line=LINE)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                                 Inches(0.06), Inches(h))
    bar.fill.solid(); bar.fill.fore_color.rgb = accent; bar.line.fill.background()
    bar.shadow.inherit = False
    tb(slide, title, x + 0.16, y + 0.10, w - 0.25, 0.3, size=tsize, color=accent, bold=True)
    if sub:
        tb(slide, sub, x + 0.16, y + 0.44, w - 0.25, h - 0.5, size=ssize, color=MUTED,
           spacing=1.1)


def code_block(slide, lines, left, top, width, height, size=11.5, color=WHITE):
    rect(slide, left, top, width, height, fill=RGBColor(0x0d, 0x15, 0x1e), line=LINE)
    box = slide.shapes.add_textbox(Inches(left + 0.16), Inches(top + 0.12),
                                   Inches(width - 0.3), Inches(height - 0.2))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = 0; tf.margin_right = 0; tf.margin_top = 0; tf.margin_bottom = 0
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = 1.12
        r = p.add_run(); r.text = ln
        r.font.name = 'Consolas'; r.font.size = Pt(size); r.font.color.rgb = color
    return box


# ─────────────────────────────── 01 封面 ───────────────────────────────
s = prs.slides.add_slide(BLANK)
set_bg(s)
for i, c in enumerate([CYAN, GREEN, PINK]):
    b = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(i * 0.12),
                           Inches(0.12), Inches(0.11))
    b.fill.solid(); b.fill.fore_color.rgb = c; b.line.fill.background()
    b.shadow.inherit = False
pill(s, '技术说明 · 内部评审版', 0.75, 0.85, 2.1, CYAN, size=11)
tb(s, 'INTACT-Frenet · 管道标架', 0.75, 1.5, 11.8, 0.9, size=42, color=WHITE, bold=True)
tb(s, '把安全管道当"道路"：法兰在 Bishop 标架里预测 (Δs, Δd_N, Δd_B, Δω)',
   0.78, 2.5, 11.8, 0.5, size=19, color=CYAN)
tb(s, '六轴机械臂不能照搬汽车二维 Frenet：需三维 Bishop 平行输运标架、区分法兰工具轴与轨迹切向、'
      '并把预测经 SE(3) / 度规椭球 / 2mm 单拍限幅 / ±18N 力栅栏投影回可执行 waypoint。',
   0.78, 3.2, 11.5, 0.95, size=13.5, color=MUTED, spacing=1.2)
chips = [('σr 0.3 mm 径向紧', CYAN), ('σa 6.0 mm 轴向松', GREEN),
         ('2 mm / 拍 限幅', AMBER), ('±18 N 力栅栏', PINK),
         ('683 样本 · 5 折', PURPLE)]
x = 0.78
for t, c in chips:
    w = 0.34 + 0.135 * len(t)
    pill(s, t, x, 4.5, w, c, size=10.5)
    x += w + 0.12
tb(s, '代码 src/lerobot/manifold/corridor_frenet.py · 数据 tools/intact_frenet_data.py · '
      '训练 tools/train_intact_frenet.py', 0.78, 5.55, 11.8, 0.32, size=12, color=MUTED)
tb(s, '2026-12-28  ·  所有数字来自本仓库实测（真机 3 条轨迹 683 拍 / 5 折分块交叉验证）',
   0.78, 6.05, 11.8, 0.32, size=11, color=DIM)
ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.78), Inches(6.85), Inches(11.7),
                        Inches(0.011))
ln.fill.solid(); ln.fill.fore_color.rgb = LINE; ln.line.fill.background()
tb(s, FOOT, 0.78, 6.98, 6.0, 0.25, size=9, color=DIM)

# ─────────────────────────── 02 问题：为什么不是 xyz ───────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '01 / WHY', '为什么预测 Frenet 增量，而不是绝对 x,y,z',
       '安全管道中心线 γ(s) 就是"道路"；径向容差 0.3 mm 与轴向 6 mm 差 400 倍，绝对系里没有这个结构')
add_table(s, [
    ['', '自动驾驶', '六轴机械臂末端（本方案）'],
    ['参考线', '车道中心线 γ(s)', '安全管道中心线 / 标称轨迹 γ(s)'],
    ['纵向', '沿路弧长 s', '沿管道弧长 s（Δs 松，σa = 6 mm）'],
    ['横向', '横向偏移 d（一维）', '法向 / 副法向 d_N, d_B（Δ 紧，σr = 0.3 mm）'],
    ['朝向', '航向角偏差 Δθ', '姿态偏差 ω = so3_log(R_refᵀ·R·R_tool⁻¹)（3 维）'],
    ['预测输出', '转向角', 'Δa = (Δs, Δd_N, Δd_B, Δω_N, Δω_B, Δω_T) → SE(3)'],
], 0.55, 1.85, 7.55, 3.05, col_widths=[1.15, 2.2, 3.9], font_size=10.2, row_h=0.44)
bullets(s, [
    ('输出维度从 6 维 xyz+姿态 压到\n管道坐标增量，方向假设由管道给出。', '', CYAN),
    ('度规分解天然表达"横向必须紧、\n轴向可以松"：w = 1/σ²。', '', GREEN),
    ('任何预测立刻落进既有闸门：\n2 mm 限幅 · ±18 N · waypoint 契约。', '', AMBER),
], 8.32, 1.9, 4.45, 2.4, size=12.5, gap=12)
rect(s, 8.32, 4.35, 4.45, 1.95, fill=PANEL2, line=PINK)
tb(s, '度规权重量级（实测）', 8.52, 4.47, 4.1, 0.3, size=12.5, color=PINK, bold=True)
code_block(s, [
    'w = diag(1/σa², 1/σr², 1/σr², 1,1,1)',
    '  = (0.0278, 11.11, 11.11, 1, 1, 1)',
    'cost(轴向 6 mm)   = 1.000',
    'cost(径向 0.3 mm) = 1.000',
    'cost(径向 1 mm)   = 11.11   ← 400× 敏感',
], 8.42, 4.82, 4.25, 1.38, size=10.5)
tb(s, '同一 1 mm 偏差：轴向几乎无代价，径向已超 11 倍容差 —— 世界系 xyz 无法表达这一差异。',
   0.55, 5.35, 7.55, 0.8, size=11.5, color=MUTED, spacing=1.2)

# ───────────────────────────── 03 标架与接口 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '02 / FRAME', 'Bishop 平行输运标架：投影 / 反投影 / 度规 / 限幅',
       'src/lerobot/manifold/corridor_frenet.py — 纯 numpy，可直接系统 python3 导入')
add_table(s, [
    ['接口', '作用', '实测判据'],
    ['CorridorFrame(points, step=4.0, R_tool)', '弧长等距重采样 + 平行输运标架 [T, N, B]', '正交误差 4.6e-16；相邻法向步进 mean 0.95°'],
    ['frame_at(s) → (p, R)', '任意弧长处的中心点与标架（线性插值+正交化）', '2218 点 / L=8.87 m，全段可用'],
    ['project(pos, R, s_hint=, window=30)', '位姿 → (s, d_T, d_N, d_B, ω)', '往返 pos 0.0000 mm / rot 1e-6°（434 帧全过）'],
    ['to_pose(s, d_T, d_N, d_B, ω)', '管道坐标 → 位姿（SE(3) 指数映射 + 标定变换）', '见上（同一往返判据）'],
    ['metric_cost / clip_step / delta_to_world', '度规代价 / 2 mm 单拍限幅 / 管道增量→世界', 'clip(5,0,0)=(2,0,0)，|clip|=2.0'],
], 0.55, 1.8, 12.25, 2.75, col_widths=[3.0, 4.4, 4.1], font_size=10.2, row_h=0.42)
rect(s, 0.55, 4.78, 5.95, 1.95, fill=PANEL, line=LINE)
tb(s, '为什么不用纯 Frenet 标架', 0.75, 4.9, 5.6, 0.32, size=13, color=AMBER, bold=True)
bullets(s, [
    ('κ = 0 的直线段主法向 N 不唯一，数值上会突跳；', '', AMBER),
    ('三维曲线挠率变化时 Frenet 标架会绕切线翻转；', '', AMBER),
    ('解：平行输运（Bishop）只去掉沿切线的扭转，保留"切向 + 两个侧向"的直觉。', '', GREEN),
    ('当前 R_tool = I（未标定）⇒ ω 最大到 180°，这一步必须做手眼/工具标定。', '', RED),
], 0.75, 5.26, 5.6, 1.4, size=11.2, gap=4, spacing=1.1)
rect(s, 6.85, 4.78, 5.95, 1.95, fill=PANEL2, line=PINK)
tb(s, '必踩坑：参考线自身折返时全局最近点跳支', 7.05, 4.9, 5.6, 0.32, size=13,
   color=PINK, bold=True)
bullets(s, [
    ('真机轨迹"下插→抬起"同段回折，全局 argmin 两拍之间在两条分支间翻烧饼；', '', PINK),
    ('实测 s 只有 83% 单调，Δs 飙到 ±7531 mm；', '', PINK),
    ('解：传 s_hint（上一拍弧长）只在 ±30 mm 窗口内取最近点 —— 与 manifold 服务'
     '/correct 的单调 cursor 同口径。', '', GREEN),
], 7.05, 5.26, 5.6, 1.4, size=11.2, gap=4, spacing=1.1)

# ───────────────────────────── 04 数据管线 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '03 / DATA', '真机 30 Hz 轨迹 → Frenet 增量样本（683 条）',
       '三段真机真值共 923 帧：real_traj_demo 434（帧间隔 0.068 s）· real_traj_teach 238（0.10 s）· phase251 geo_raw 251')
xs = 0.55
flowbox(s, xs, 1.82, 2.28, 1.28, '① 切段', '单帧位移 >60 mm 判为遥测跳点\n（实测 15 处，最大 155.2 mm）\n→ 13 段，丢弃 <25 帧短段', CYAN)
flowbox(s, xs + 2.44, 1.82, 2.28, 1.28, '② 建中心线', '每段轨迹滑动平均 k=11\n当"标称轨迹"γ(s)\nBishop 弧长 4 mm 重采样', GREEN)
flowbox(s, xs + 4.88, 1.82, 2.28, 1.28, '③ 单调投影', '逐帧 project(s_hint)\n→ (s, d_N, d_B, ω)\nΔ 由相邻拍差分', AMBER)
flowbox(s, xs + 7.32, 1.82, 2.28, 1.28, '④ 剔噪', '|Δs|>30 mm 或\n|Δω|>1.2 rad 剔除\n→ 剔 161 拍', PINK)
flowbox(s, xs + 9.76, 1.82, 2.3, 1.28, '⑤ 样本', 'state(6) + prev(6)\n+ tgt(6) = 683 条\n结构化区 80 条', PURPLE)
for i in range(4):
    arrow(s, xs + 2.28 + i * 2.44 + 0.03, 2.46, xs + 2.44 + i * 2.44 - 0.03, 2.46, color=LINE)
add_table(s, [
    ['字段', '维度', '内容', '口径要点'],
    ['state', '6', 's/L, d_N, d_B, ω_N, ω_B, ω_T', '当 11D 条件投影（缺视觉/力维，不补零）'],
    ['prev', '6', '上一拍 Frenet 增量 Δ', '被剔帧后置零，不跨断点传播（84.6% 非零）'],
    ['tgt', '6', '本拍增量 Δs, Δd_N, Δd_B, Δω(3)', '目标绝不进 obs —— 否则退化成恒等映射'],
    ['structured_mask', '1', 's > 0.85·L 判为结构化区（近槽位段）', '该区抑制端到端动作监督，只留潜空间预测'],
], 0.55, 3.32, 12.25, 2.15, col_widths=[1.55, 0.75, 4.1, 5.1], font_size=10.2, row_h=0.44)
tb(s, '目标分布（实测）：|Δs| 均值 15.59 mm · |Δd_N| 3.19 mm · |Δd_B| 3.40 mm  ⇒ 轴向行程远大于横向纠偏，'
      '这正是"预测下一拍走多远"与"该往哪偏"分开建模的依据。',
   0.55, 5.72, 12.25, 0.6, size=11.5, color=MUTED, spacing=1.2)
code_block(s, [
    '# 观测标准化只用训练折统计量（val 不参与），度规权重同步换算到标准化空间',
    'mu_o, sd_o = obs[tr].mean(0), obs[tr].std(0)+1e-6        # 防泄漏',
    'WN = W * sd_g**2            # 度规权重 1/σ² → 标准化空间（否则量纲错）',
    'limit_term = max(0, |Δ_pos·sd_g[:3]| - 2mm)**2           # 限幅项必须换回 mm',
], 0.55, 6.2, 12.25, 1.0, size=10.5)

# ───────────────────────────── 05 模型结构 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '04 / MODEL', 'INTACT-Frenet：JEPA 潜空间预测 + Frenet 动作头',
       'tools/train_intact_frenet.py — encoder → projector → predictor → frenet_head，EMA 目标编码器')
flowbox(s, 0.55, 1.85, 2.05, 1.15, 'encoder', 'obs(14) → H(128)\n2×Linear+GELU', CYAN)
flowbox(s, 2.78, 1.85, 2.05, 1.15, 'projector', 'H → Z(64)\n潜变量 (stop-grad 目标)', GREEN)
flowbox(s, 5.01, 1.85, 2.3, 1.15, 'predictor', 'Z_t ⊕ act_embed(prev) ⊕ cond\n→ Ẑ_{t+1}', AMBER)
flowbox(s, 7.49, 1.85, 2.4, 1.15, 'frenet_head', 'Z_t ⊕ Ẑ_{t+1} ⊕ cond\n→ Δ(6): Δs,dN,dB,Δω3', PINK)
flowbox(s, 10.07, 1.85, 2.0, 1.15, 'structured_mask', '结构化区 ×(1−mask)\n抑制端到端动作', PURPLE)
for x1, x2 in [(2.6, 2.78), (4.83, 5.01), (7.31, 7.49), (9.89, 10.07)]:
    arrow(s, x1, 2.42, x2, 2.42, color=LINE)
rect(s, 0.55, 3.22, 5.95, 1.72, fill=PANEL, line=LINE)
tb(s, 'JEPA 侧（潜空间）', 0.75, 3.34, 5.6, 0.3, size=13, color=CYAN, bold=True)
bullets(s, [
    ('目标 = 下一拍潜变量 Z_{t+1}，detach（stop-grad）；EMA 目标编码器 0.995/0.005；', '', CYAN),
    ('扰动不来自未来动作：predictor 吃的是 Z_t + 上一拍 Δ + cond；', '', CYAN),
    ('loss_jepa = MSE(Ẑ_{t+1}, sg(Z_{t+1}))。', '', CYAN),
], 0.75, 3.68, 5.6, 1.15, size=11.2, gap=4, spacing=1.1)
rect(s, 6.85, 3.22, 5.95, 1.72, fill=PANEL2, line=PINK)
tb(s, 'SADL 正则（防坍缩）', 7.05, 3.34, 5.6, 0.3, size=13, color=PINK, bold=True)
bullets(s, [
    ('Demand D(Z)：各维标准差 → 1 + 协方差去相关（防表征塌成一个点）；', '', PINK),
    ('Supply S(H, sg(Z))：H 的范数落在 q=√(k0·‖Z‖) 包络里，k0=8，超界惩罚；', '', PINK),
    ('两项合计权重 0.1，并额外给 latent_std 下限 1.0 的软约束。', '', PINK),
], 7.05, 3.68, 5.6, 1.15, size=11.2, gap=4, spacing=1.1)
add_table(s, [
    ['超参', '取值', '依据'],
    ['hidden / latent', '128 / 64', '状态 6 维增量回归，容量已足（训练 533~558 / 验证 150）'],
    ['batch / epochs', '32 / 250', '5 折同预算，单折 39 s（RTX 4060）'],
    ['优化器', 'AdamW lr 3e-3, wd 1e-4, clip 5.0', '与仓库既有 LoRA 训练口径一致'],
    ['控制流 shape', 'state_t, state_next, prev_act, cond, mask', 'Five-arg forward，便于替换为真图/11D 条件'],
], 0.55, 5.06, 12.25, 1.6, col_widths=[1.6, 3.3, 7.35], font_size=9.8, row_h=0.36)

# ───────────────────────────── 06 损失函数 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '05 / LOSS', '损失：度规加权 + 单拍限幅惩罚 + 结构化区抑制',
       '四项目标同一 batch 内加权求和，权重来自既有服务口径（σ / rate_cap / 力栅栏常量同源）')
code_block(s, [
    'L = 1.0·L_jepa  +  1.0·L_frenet  +  0.5·L_safe  +  0.05·L_latent  +  0.1·SADL',
    '',
    'L_frenet = mean( w ⊙ (Δ̂ − Δ)² ),        w = [1/σa², 1/σr², 1/σr², 1, 1, 1]',
    '          = mean( [0.0278, 11.11, 11.11, 1, 1, 1] ⊙ (Δ̂ − Δ)² )',
    '',
    'L_safe   = mean( relu( ‖Δ̂_pos‖ − 2 mm )² )        # 每拍最多 2 mm，与服务 rate_cap 同源',
    'L_jepa   = MSE( Ẑ_{t+1}, sg(Z_{t+1}) )            # 潜空间下一拍预测',
    'L_latent = max(0, 1 − std(Z_t))                   # 潜变量方差下限（防坍缩）',
    'SADL     = D(Z_t) + S(H_t, sg(Z_t))               # Demand + Supply',
], 0.55, 1.82, 12.25, 2.95, size=11.5)
rect(s, 0.55, 4.95, 5.95, 1.75, fill=PANEL, line=LINE)
tb(s, '为什么度规权重必须是倒数平方', 0.75, 5.07, 5.6, 0.3, size=13, color=GREEN, bold=True)
bullets(s, [
    ('σ 是容差不是步长：把 |Δ| 夹到 σ 会让 5 mm 偏差要 17 拍才收；', '', GREEN),
    ('所以步长只由 rate_cap = 2 mm 约束，σ 只进损失权重与判定；', '', GREEN),
    ('横向权重 400× 于轴向 —— 让模型优先学"纠偏方向"而不是"走多远"。', '', GREEN),
], 0.75, 5.42, 5.6, 1.2, size=11.2, gap=4, spacing=1.1)
rect(s, 6.85, 4.95, 5.95, 1.75, fill=PANEL2, line=AMBER)
tb(s, '结构化区抑制（分区策略）', 7.05, 5.07, 5.6, 0.3, size=13, color=AMBER, bold=True)
bullets(s, [
    ('非结构化（周转/来料）区：Frenet 轴跟着安全管道走，端到端动作头激活；', '', AMBER),
    ('结构化（Tray 槽位直线）区：mask=1 ⇒ 动作分支 ×(1−mask)，只保留潜空间预测，'
     '执行回归标定轨迹；', '', AMBER),
    ('服务端 /correct 的 structured 抑制与此同一 mask 口径。', '', AMBER),
], 7.05, 5.42, 5.6, 1.2, size=11.2, gap=4, spacing=1.1)

# ───────────────────────────── 07 评估口径 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '06 / PROTOCOL', '评估口径：5 折时间块交叉验证 + 三平淡基线',
       '同一 split、同一单位（mm / deg）、同一标准化统计量；基线打不过就不算有提升')
bullets(s, [
    ('时间块切分 block=25，轮换验块 (VA_PHASE 0..4)：禁止随机打散，否则相邻拍泄漏；', '', CYAN),
    ('三基线 —— zero（预测不动）/ mean（训练集均值）/ last_prev（直接抄上一拍 Δ）；', '', GREEN),
    ('指标 —— axial mm = |Δs − Δ̂s| · radial mm = mean(|Δd_N|,|Δd_B|) · rot deg；', '', AMBER),
    ('方向一致率 = 径向纠偏 cos(Δ̂_rad, Δ_rad) > 0 的样本占比（只看方向不看幅度）；', '', PINK),
    ('指标一律反标准化回真实单位后再报（mm / rad→deg），不看标准化空间数值。', '', PURPLE),
], 0.55, 1.85, 12.25, 2.4, size=13.5, gap=10)
rect(s, 0.55, 4.0, 5.95, 2.65, fill=PANEL, line=LINE)
tb(s, 'fold 口径（VA_PHASE）', 0.75, 4.12, 5.6, 0.3, size=13, color=CYAN, bold=True)
code_block(s, [
    'blk = arange(T) // 25',
    'va_mask = ((blk + VA_PHASE) % 5 == 0)   # 5 折轮换',
    'tr, va = ~va_mask, va_mask',
    '',
    'for f in 0..4:  VA_PHASE=$f EPOCHS=250 bash tools/run_frenet.sh',
], 0.72, 4.5, 5.6, 1.95, size=10.5)
rect(s, 6.85, 4.0, 5.95, 2.65, fill=PANEL2, line=PINK)
tb(s, '复用环境（别新建 venv 装 torch）', 7.05, 4.12, 5.6, 0.3, size=13, color=PINK, bold=True)
code_block(s, [
    'export PYTHONPATH=/home/ubuntu/_cleanup_20261221_pyenvs/',
    '  lerobot-venv/lib/python3.12/site-packages   # torch 2.7.1+cu128',
    'export DEVICE=cuda',
    '/usr/bin/python3.12 tools/train_intact_frenet.py',
    '',
    '# 实测: uv 装 torch==2.6.0 要拉 4 GB nvidia-* 且超时（白下 2 GB）',
], 7.02, 4.5, 5.6, 1.95, size=9.8)

# ───────────────────────────── 08 结果 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '07 / RESULT', '5 折实测：轴向优于 zero/mean，未超过 last_prev',
       '683 样本 / 3 条真机轨迹 / block=25 / 250 epoch / 每格 = 5 折均值')
d = json.load(open(SUM))
R = d['results']
rows = [['方法', '轴向 mm（|Δs|）', '径向 mm（|Δd|）', '姿态 deg（|Δω|）', '说明']]
note = {'intact_frenet': '本方案：JEPA + Frenet 头',
        'zero': '预测不动（平凡基线）',
        'mean': '训练集均值',
        'last_prev': '直接抄上一拍 Δ'}
for k, label in [('intact_frenet', 'INTACT-Frenet'), ('zero', 'zero 基线'),
                 ('mean', 'mean 基线'), ('last_prev', 'last_prev 基线')]:
    v = R[k]
    rows.append([label, '%.2f' % v['axial_mm'], '%.2f' % v['radial_mm'],
                 '%.2f' % v['rot_deg'], note[k]])
add_table(s, rows, 0.55, 1.82, 12.25, 2.25,
          col_widths=[2.4, 2.15, 2.15, 2.15, 3.4], font_size=11, row_h=0.42)
a = R['intact_frenet']['axial_mm']; z = R['zero']['axial_mm']; m = R['mean']['axial_mm']
lp = R['last_prev']['axial_mm']
rect(s, 0.55, 4.2, 3.9, 1.6, fill=PANEL, line=GREEN)
tb(s, '轴向：已达成的部分', 0.75, 4.32, 3.5, 0.3, size=12.5, color=GREEN, bold=True)
tb(s, '%.2f mm，比 zero 降 %.0f%%，\n比 mean 降 %.0f%% ⇒ 网络确实学到了\n"这一段路该怎么推进"。' %
   (a, (1 - a / z) * 100, (1 - a / m) * 100),
   0.75, 4.62, 3.55, 1.1, size=12, color=WHITE, spacing=1.25)
rect(s, 4.62, 4.2, 3.9, 1.6, fill=PANEL2, line=AMBER)
tb(s, '未达成的部分（如实写）', 4.82, 4.32, 3.5, 0.3, size=12.5, color=AMBER, bold=True)
tb(s, '未超过 last_prev（%.2f mm，差 %.0f%%）；\n径向 %.2f vs 基线最好 %.2f；\n姿态 %.2f° vs 最好 %.2f°。' %
   (lp, (a - lp) / lp * 100, R['intact_frenet']['radial_mm'],
    min(R[k]['radial_mm'] for k in R if k != 'intact_frenet'),
    R['intact_frenet']['rot_deg'],
    min(R[k]['rot_deg'] for k in R if k != 'intact_frenet')),
   4.82, 4.62, 3.55, 1.1, size=11.2, color=WHITE, spacing=1.25)
rect(s, 8.69, 4.2, 4.1, 1.6, fill=PANEL, line=PINK)
tb(s, '原因与结论', 8.89, 4.32, 3.7, 0.3, size=12.5, color=PINK, bold=True)
tb(s, '真机轨迹是平滑等弧长回放：下一拍\n位移 ≈ 上一拍位移（last_prev），\n'
      '单拍增量本身可预测性极低。⇒ 进影子，\n不进默认档。', 8.89, 4.62, 3.75, 1.25,
   size=11.2, color=WHITE, spacing=1.2)
tb(s, '径向纠偏方向一致率（cos>0）5 折均值 0.713（0.660~0.797）· 潜变量 std 0.62~0.84（SADL 未坍缩）· '
      '单折 39 s @ RTX 4060。判定红线：模型须"有提升"才进默认档，仅不回退只能留影子 —— 本节按此如实报。',
   0.55, 5.95, 12.25, 0.5, size=10.8, color=DIM)

# ───────────────────────────── 09 缺口与下一步 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '08 / GAP', '缺口与下一步：要提升必须换数据与观测，不是调超参',
       '下面四条按"投入/预期收益"排序，均可在本机复现')
add_table(s, [
    ['#', '缺口', '现状实测', '下一步做法'],
    ['①', '观测太薄', 'cond 只有 6 维状态（s/L,dN,dB,ω3）；无图像、无力、无相位',
     '接 INTACT ViT z(192) + 11D 条件（σr/σa/力/成本/时间），cond 通道已预留'],
    ['②', '单拍增量近似上一拍', 'last_prev 6.96 mm 是最好的基线，模型 7.28 mm',
     '改多拍 Δ（H=4~8 步）或 rollout 评估，让模型预测"未来轨迹形状"而非单步'],
    ['③', '真值太平滑', '3 条轨迹都是等弧长匀速回放，没有接触段抖动/停走事件',
     '采含接触、停走、夹爪开合的非平滑真值（白天 --collect），或用影子模式补采'],
    ['④', '结构化区抑制未接真机', 'structured_mask 只在训练里生效（80/683 条）',
     '把 mask 口径接到执行链 /correct 与安全墙：结构化区冻结端到端动作'],
], 0.55, 1.8, 12.25, 3.0, col_widths=[0.5, 1.9, 4.9, 4.95], font_size=10.0, row_h=0.62)
rect(s, 0.55, 5.42, 12.25, 1.32, fill=PANEL2, line=LINE)
tb(s, '与既有安全体系的关系（不改既有闸门）', 0.75, 5.54, 11.6, 0.3, size=12.5,
   color=CYAN, bold=True)
tb(s, 'Frenet 预测的 Δ 只是"意图增量"：仍要过 2 mm/拍限幅 → 安全走廊投影 → 度规椭球检查 → '
      '±18 N 力栅栏 → waypoint 契约。女工接近时安全通道截断、立"安全墙 · 禁止通行"，'
      'Frenet 参考线随管道一起截断，模型在截断点之后无输出。',
   0.75, 5.88, 11.85, 0.78, size=11.0, color=MUTED, spacing=1.2)

# ───────────────────────────── 10 复现 ─────────────────────────────
s = prs.slides.add_slide(BLANK)
header(s, '09 / REPRO', '复现：文件 · 命令 · 产物',
       '全部真值来自 zmax_data/rokae_sdk 与 zmax_data/traj_phase；无网络依赖')
add_table(s, [
    ['文件', '作用'],
    ['src/lerobot/manifold/corridor_frenet.py', 'Bishop 标架 / 投影·反投影 / 度规 / 限幅（纯 numpy）'],
    ['tools/intact_frenet_data.py', '真机轨迹 → Frenet 增量样本（切段·平滑中心线·单调投影·剔噪）'],
    ['tools/train_intact_frenet.py', 'INTACT-Frenet 训练（JEPA+SADL+度规损失+结构化抑制+EMA）'],
    ['tools/probe_intact_frenet.py', '5 折平凡基线对照（zero / mean / last_prev）'],
    ['tools/run_frenet.sh', '训练入口（复用 lerobot-venv 的 torch，不新建环境）'],
    ['reports/intact_frenet_5fold_summary.json', '本 deck 全部数字的原始出处'],
], 0.55, 1.8, 12.25, 2.55, col_widths=[4.6, 7.65], font_size=10.0, row_h=0.38)
code_block(s, [
    '# 单折',
    'VA_PHASE=0 EPOCHS=250 bash /home/ubuntu/zmax/tools/run_frenet.sh',
    '# 5 折 + 汇总',
    'for f in 0 1 2 3 4; do VA_PHASE=$f EPOCHS=250 bash tools/run_frenet.sh; done',
    'python3 tools/probe_intact_frenet.py     # 三基线',
    '# 标架自检（往返误差 / 正交 / 度规 / 限幅）',
    '/usr/bin/python3.12 -c "import sys;sys.path.insert(0,\'src\');from lerobot.manifold.corridor_frenet import CorridorFrame"',
], 0.55, 5.0, 12.25, 1.78, size=10.2)

prs.save(OUT)
print('saved', OUT, 'slides', len(prs.slides.__iter__.__self__._sldIdLst))

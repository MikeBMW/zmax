# -*- coding: utf-8 -*-
"""生成《Z-MAX 状态空间工位系统工程设计方案 V1.0》PPT。"""
import json, os
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, "docs", "6-开阳-工程落地", "state_space_system_design_20261217")
E = json.load(open(os.path.join(OUTDIR, "evidence.json"), encoding="utf-8"))
OUT = os.path.join(OUTDIR, "Z-MAX_状态空间工位系统设计方案_V1.0_20261217.pptx")
FONT = "Noto Sans CJK SC"
NAVY = "0B2545"; BLUE = "1F4E79"; TEAL = "0F766E"; ORANGE = "B45309"; GRAY = "475569"; LIGHT = "F1F5F9"; LINE = "CBD5E1"

prs = Presentation()
prs.slide_width = Inches(13.333); prs.slide_height = Inches(7.5)
SW, SH = 13.333, 7.5
BLANK = prs.slide_layouts[6]

def rgb(h): return RGBColor.from_string(h)

def _set_cjk(run, size, bold, color):
    run.font.name = FONT; run.font.size = Pt(size); run.font.bold = bold
    run.font.color.rgb = rgb(color)
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {}); rPr.append(ea)
    ea.set("typeface", FONT)
    latin = rPr.find(qn("a:latin"))
    if latin is None:
        latin = rPr.makeelement(qn("a:latin"), {}); rPr.append(latin)
    latin.set("typeface", FONT)

def textbox(slide, x, y, w, h, paras, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, margin=0.04):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True; tf.vertical_anchor = anchor
    tf.margin_left = Inches(margin); tf.margin_right = Inches(margin)
    tf.margin_top = Inches(0.02); tf.margin_bottom = Inches(0.02)
    first = True
    for p in paras:
        if isinstance(p, str): p = {"text": p}
        para = tf.paragraphs[0] if first else tf.add_paragraph(); first = False
        para.alignment = p.get("align", align)
        para.space_before = Pt(p.get("before", 0)); para.space_after = Pt(p.get("after", 2))
        para.line_spacing = p.get("spacing", 1.15)
        if "runs" in p:
            for rr in p["runs"]:
                r = para.add_run(); r.text = rr["text"]
                _set_cjk(r, rr.get("size", 12), rr.get("bold", False), rr.get("color", NAVY))
        else:
            r = para.add_run(); r.text = p.get("text", "")
            _set_cjk(r, p.get("size", 12), p.get("bold", False), p.get("color", NAVY))
    return tb

def rect(slide, x, y, w, h, fill=None, line=None, radius=True, line_w=0.8):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                 Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        try: shp.adjustments[0] = 0.08
        except Exception: pass
    if fill: shp.fill.solid(); shp.fill.fore_color.rgb = rgb(fill)
    else: shp.fill.background()
    if line: shp.line.color.rgb = rgb(line); shp.line.width = Pt(line_w)
    else: shp.line.fill.background()
    shp.shadow.inherit = False
    return shp

def line(slide, x1, y1, x2, y2, color=BLUE, width=1.2):
    ln = slide.shapes.add_connector(1, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    ln.line.color.rgb = rgb(color); ln.line.width = Pt(width)

def header(slide, num, kicker, title, subtitle=None):
    # top bar
    rect(slide, 0, 0, SW, 0.14, fill=BLUE, radius=False)
    textbox(slide, 0.55, 0.32, 3.0, 0.3, [{"text": kicker, "size": 11, "bold": True, "color": TEAL}])
    textbox(slide, 0.55, 0.62, 12.2, 0.55, [{"text": title, "size": 25, "bold": True, "color": NAVY}])
    if subtitle:
        textbox(slide, 0.57, 1.18, 12.2, 0.32, [{"text": subtitle, "size": 11.5, "color": GRAY}])
    # footer
    textbox(slide, 0.55, 7.16, 8.0, 0.22, [{"text": "Z-MAX · 状态空间工位系统工程设计方案 V1.0 · 2026-12-17", "size": 9, "color": "94A3B8"}])
    textbox(slide, 12.1, 7.16, 0.7, 0.22, [{"text": str(num), "size": 9, "color": "94A3B8", "align": PP_ALIGN.RIGHT}])

def table(slide, x, y, w, h, headers, rows, col_w=None, font=10, header_fill=BLUE, row_h=None, align_center_cols=()):
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(x), Inches(y), Inches(w), Inches(h))
    tbl = shape.table
    if col_w:
        total = sum(col_w)
        for i, cw in enumerate(col_w):
            tbl.columns[i].width = Emu(int(Inches(w) * cw / total))
    for i, hd in enumerate(headers):
        cell = tbl.cell(0, i); cell.fill.solid(); cell.fill.fore_color.rgb = rgb(header_fill)
        cell.margin_left = Inches(0.06); cell.margin_right = Inches(0.06); cell.margin_top = Inches(0.03); cell.margin_bottom = Inches(0.03)
        tf = cell.text_frame; tf.word_wrap = True; p = tf.paragraphs[0]; p.alignment = PP_ALIGN.LEFT
        r = p.add_run(); r.text = hd; _set_cjk(r, font, True, "FFFFFF")
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = tbl.cell(ri + 1, ci)
            cell.fill.solid(); cell.fill.fore_color.rgb = rgb("FFFFFF" if ri % 2 == 0 else "F8FAFC")
            cell.margin_left = Inches(0.06); cell.margin_right = Inches(0.06); cell.margin_top = Inches(0.03); cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame; tf.word_wrap = True; p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if ci in align_center_cols else PP_ALIGN.LEFT
            r = p.add_run(); r.text = str(val); _set_cjk(r, font, False, NAVY)
    if row_h:
        for r_ in tbl.rows:
            r_.height = Inches(row_h)
    return tbl

# ============ Slide 1 Cover ============
s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, SW, SH, fill=NAVY, radius=False)
rect(s, 0.0, 0.0, 0.18, SH, fill="0EA5E9", radius=False)
textbox(s, 0.9, 1.05, 11.5, 0.4, [{"text": "Z-MAX  /  内部技术方案  /  V1.0", "size": 12, "bold": True, "color": "7DD3FC"}])
textbox(s, 0.9, 1.7, 11.8, 1.1, [{"text": "状态空间工位", "size": 46, "bold": True, "color": "FFFFFF"}])
textbox(s, 0.9, 2.75, 11.8, 1.1, [{"text": "系统设计方案", "size": 46, "bold": True, "color": "FFFFFF"}])
rect(s, 0.92, 4.05, 2.2, 0.06, fill="38BDF8", radius=False)
textbox(s, 0.9, 4.35, 11.6, 0.9, [
    {"text": "感知 · 规划 · 调度 · 执行一体化  |  传感器与执行器布置  |  Thor 控制器  |  UPH 开发基线", "size": 16, "color": "CBD5E1"},
    {"text": "VEH.5.522 总调度  ·  VEH.5.271 动作执行器  ·  Three.js 场景实时驱动", "size": 13, "color": "7DD3FC", "before": 8},
])
textbox(s, 0.9, 6.35, 11.8, 0.35, [{"text": "2026-12-17  ·  基于本机 8888 服务 + Three.js 场景实测  ·  配套 Word / Excel 甘特图", "size": 11, "color": "94A3B8"}])

# ============ Slide 2 结论 ============
s = prs.slides.add_slide(BLANK)
header(s, 2, "EXECUTIVE SUMMARY", "结论先行：节点补齐、自动闭环已跑通、UPH 基线 300",
       "原节点集只覆盖子过程 → 本轮点亮总调度 522 与执行器 271；仿真自动闭环实测 55.007s / 4 件")
cards = [
    ("9 / 97", "已启用 hook 节点", "新增 522 总调度 + 271 执行器", "0F766E"),
    ("55.007s", "自动调度实测（4 件）", "vision 6.708 + red 22.347 + green 25.953", BLUE),
    ("262", "单循环实测 UPH（件/时）", "12 件批 285 · 24 件批 291 · 稳态 298", ORANGE),
    ("300", "当前开发基线 UPH", "12.0s/件；差距在视觉 6.7s/循环", "7C3AED"),
]
for i, (big, lab, sub, col) in enumerate(cards):
    x = 0.55 + i * 3.11
    rect(s, x, 1.72, 2.92, 1.52, fill="FFFFFF", line=LINE)
    rect(s, x, 1.72, 0.08, 1.52, fill=col, radius=False)
    textbox(s, x + 0.22, 1.84, 2.55, 0.55, [{"text": big, "size": 28, "bold": True, "color": col}])
    textbox(s, x + 0.22, 2.40, 2.55, 0.3, [{"text": lab, "size": 11.5, "bold": True, "color": NAVY}])
    textbox(s, x + 0.22, 2.72, 2.55, 0.42, [{"text": sub, "size": 9.5, "color": GRAY}])
# answer band
rect(s, 0.55, 3.55, 12.25, 1.18, fill="F0F9FF", line="BAE6FD")
textbox(s, 0.78, 3.68, 11.9, 0.95, [
    {"runs": [{"text": "“当前这些节点，完备么？”  ", "size": 14, "bold": True, "color": BLUE},
              {"text": "对仿真自动闭环：完备并已实测；对真实产线：不完备。", "size": 14, "bold": True, "color": ORANGE}], "after": 4},
    {"text": "仍缺 Thor 适配层、真实相机/标定在线管理、安全联锁与授权闭环、异常/NG 分流与批量配方；详见第 3 页与方案第 2.3/9 章。", "size": 11.5, "color": GRAY},
])
# 3 bullets
pts = [
    ("自动调度已落地", "状态空间页提供“▶ 自动调度”按钮：POST /space/skill/orchestrate {task:auto}，无需人工点 ①视觉引导 / ②上料 / ⑦上料翻面。"),
    ("实时驱动已实测", "VEH.5.271 经 /space/tray/scene/cmd.json 直驱关节/TCP；joint 300ms 指令往返 480.6ms，页面 80ms 轮询、250ms 状态回传；real_send=False。"),
    ("交付与边界", "Word 方案 16 页、PPT 9 页、Excel（UPH 模型 + 甘特图）；Three.js 仅运动学仿真，真机经 Thor 控制器 + 8793 授权。"),
]
for i, (t, d) in enumerate(pts):
    y = 5.02 + i * 0.69
    rect(s, 0.55, y, 0.5, 0.5, fill=BLUE)
    textbox(s, 0.55, y + 0.1, 0.5, 0.3, [{"text": str(i + 1), "size": 14, "bold": True, "color": "FFFFFF", "align": PP_ALIGN.CENTER}])
    textbox(s, 1.2, y, 11.6, 0.62, [
        {"runs": [{"text": t + "：", "size": 12, "bold": True, "color": NAVY}, {"text": d, "size": 11.5, "color": GRAY}]}
    ])

# ============ Slide 3 节点完备性 ============
s = prs.slides.add_slide(BLANK)
header(s, 3, "NODE READINESS", "节点完备性评估：补齐 522 / 271，但离产线交付还有 4 类缺口",
       "状态空间 97 节点 / 251 连线 / 当前启用 9 个 hook；本轮新增总调度与动作执行器")
rows = [
    ["视觉引导", "252 /space/model/yolo + 场景 runVision", "完成（仿真）", "真实相机采集/标定；YOLO 3.0s 未加速"],
    ["规划引导 / IK", "261 /space/plan · 267 /space/plan/ik", "完成（仿真）", "真机插补/动力学；在线标定更新"],
    ["翻转 SK13", "268 /space/skill/flip (real_send=False)", "完成契约", "驱动器电流/抱闸反馈；故障诊断"],
    ["精准放置", "270 /space/skill/precision", "完成（仿真）", "真空压力闭环 / 力控；NG 判定闭环"],
    ["总调度", "522 /space/skill/orchestrate（本轮）", "已实现并启用", "多批次/配方/优先级、失败重试、OEE"],
    ["动作执行器", "271 /space/skill/exec（本轮）", "已实现并启用", "Thor 适配器、安全联锁、硬限与授权"],
    ["场景 / 流形数据", "501 /space/tray/scene · 435 /space/manifold", "已启用", "真实传感器同步与帧龄；权限治理"],
    ["安全 / NG / 标定", "—", "未完备", "急停/门/气压硬链、NG 废料盘分流、审计"],
]
table(s, 0.55, 1.72, 12.25, 4.55, ["能力", "现有节点 / 服务", "状态", "缺口（真实产线）"], rows,
      col_w=[1.55, 4.1, 1.55, 5.05], font=9.8, row_h=0.5)
rect(s, 0.55, 6.42, 12.25, 0.5, fill="FFF7ED", line="FDBA74")
textbox(s, 0.72, 6.5, 11.9, 0.36, [{"text": "判定：仿真闭环可交付；真实产线需按 P1–P4 补齐 Thor 适配、标定/联锁/NG 与连续 30min UPH 验收。", "size": 11.5, "bold": True, "color": ORANGE}])

# ============ Slide 4 架构 ============
s = prs.slides.add_slide(BLANK)
header(s, 4, "SYSTEM ARCHITECTURE", "总体架构：感知—规划/状态空间—调度—执行—控制五层解耦",
       "上层给意图与条件，执行由 271/Thor 收口；数据经记忆总线共享，安全链独立")
s.shapes.add_picture(os.path.join(OUTDIR, "figures", "fig_system_arch.png"), Inches(0.35), Inches(1.58), width=Inches(9.55))
# right key points
rect(s, 10.15, 1.62, 2.7, 5.45, fill="F8FAFC", line=LINE)
textbox(s, 10.32, 1.75, 2.38, 0.35, [{"text": "设计要点", "size": 14, "bold": True, "color": BLUE}])
points = [
    ("550C 工控机", "8888 服务 + 97 节点记忆总线 + 调度/执行器/HMI；局域网 8888 无鉴权，仅本机/局域网用。"),
    ("浏览器场景", "Three.js 仅运动学仿真/可视化；80ms 轮询指令，250ms 回传姿态；不直接驱动真机。"),
    ("Thor 控制器", "硬实时伺服插补、EtherCAT、翻转/真空 IO、急停/门/气压安全逻辑；协议与 IO 点数待手册确认。"),
    ("安全边界", "真机必须经 8793 授权，再进 Thor；当前 271 real_send=False，禁止把回放当控制。"),
]
y = 2.18
for t, d in points:
    textbox(s, 10.32, y, 2.38, 0.26, [{"text": t, "size": 11, "bold": True, "color": NAVY}])
    textbox(s, 10.32, y + 0.26, 2.38, 0.85, [{"text": d, "size": 9.3, "color": GRAY, "spacing": 1.1}])
    y += 1.16

# ============ Slide 5 传感器/执行器布置 ============
s = prs.slides.add_slide(BLANK)
header(s, 5, "SENSOR & ACTUATOR LAYOUT", "传感器与执行器布置：环视前/后 + 前视 + 双臂 + 翻转机构",
       "位置取自 scene.json / camring / topcam / flip_motors 真源，单位 mm，台面 z=0")
s.shapes.add_picture(os.path.join(OUTDIR, "figures", "fig_sensor_layout.png"), Inches(0.3), Inches(1.58), width=Inches(9.65))
rect(s, 10.15, 1.62, 2.7, 5.4, fill="F8FAFC", line=LINE)
textbox(s, 10.32, 1.74, 2.38, 0.3, [{"text": "关键布置", "size": 14, "bold": True, "color": BLUE}])
specs = [
    ("相机环", "φ200 环 z=433..447（OD200/ID168/厚14），装立柱 φ140×328；环视前 (+86,0,453)、环视后 (−86,0,453)，俯 35°，FOV 87°×58°。"),
    ("前视相机", "立柱 +X 边缘 x=+57.5，z≈346；朝 +X 俯 35°；HMI ② 前视 / 上料翻转观察。"),
    ("翻转 ×2", "flipN (0,860,200)、flipS (0,−360,200)；yaw 0 同向，叉指 +X 指黄桌；叉 100×34×22，gap 24，夹持 x=120，0→180°/500ms。"),
    ("双臂", "R(0,0,0)、L(0,500,0)；6 轴；末端真空吸盘，吸嘴偏移 81.6mm；左右臂分工互不交叉。"),
    ("工作区", "1910×1600；灰桌 x∈[-960,-360]，黄桌 x∈[350,950]；方盘 315×230×40 / 12 槽；tray 30 槽。"),
]
y = 2.08
for t, d in specs:
    textbox(s, 10.32, y, 2.38, 0.24, [{"text": t, "size": 10.5, "bold": True, "color": TEAL}])
    textbox(s, 10.32, y + 0.23, 2.38, 0.78, [{"text": d, "size": 8.6, "color": GRAY, "spacing": 1.08}])
    y += 0.97

# ============ Slide 6 调度与执行链路 ============
s = prs.slides.add_slide(BLANK)
header(s, 6, "ORCHESTRATION & REALTIME DRIVE", "自动调度与实时驱动：522 → 271 → 场景指令通道 → 左右臂 / 翻转",
       "无需人工点击按钮；直接关节/TCP 写入，不走预录关键帧；状态回传闭环")
s.shapes.add_picture(os.path.join(OUTDIR, "figures", "fig_orchestration_flow.png"), Inches(0.35), Inches(1.72), width=Inches(8.55))
stats = [
    ("55.007s", "auto/limit=1 总耗时", "4 件（R/L 各 2 件）"),
    ("480.6ms", "joint 300ms 指令往返", "含 80ms 轮询 + ACK"),
    ("80 / 250ms", "指令轮询 / 状态回传", "cmd.json / arm_state"),
]
for i, (big, lab, sub) in enumerate(stats):
    x = 9.12
    y = 1.72 + i * 1.28
    rect(s, x, y, 3.7, 1.12, fill="FFFFFF", line=LINE)
    textbox(s, x + 0.18, y + 0.1, 3.35, 0.42, [{"text": big, "size": 21, "bold": True, "color": TEAL if i else BLUE}])
    textbox(s, x + 0.18, y + 0.53, 3.35, 0.22, [{"text": lab, "size": 9.5, "bold": True, "color": NAVY}])
    textbox(s, x + 0.18, y + 0.76, 3.35, 0.22, [{"text": sub, "size": 8.8, "color": GRAY}])
# protocol band
rect(s, 0.55, 5.28, 12.25, 1.65, fill="F8FAFC", line=LINE)
textbox(s, 0.72, 5.38, 2.2, 0.28, [{"text": "接口契约（实测）", "size": 11.5, "bold": True, "color": BLUE}])
code_txt = [
    "POST /space/skill/orchestrate   {\"task\":\"auto\",\"limit\":1,\"wait\":true}   → 522 编排",
    "POST /space/skill/exec          {\"op\":\"joint\",\"side\":\"R\",\"q_deg\":[-15,25,-115,-125,75,-5],\"dur_ms\":300}",
    "GET  /space/tray/scene/cmd.json?since=N  → 80ms 轮询消费；POST cmd_ack / arm_state 250ms 回传",
    "动作指令：{\"op\":\"action\",\"action\":\"load_green\",\"limit\":1}；real_send=False（仅场景，不下发真机）",
]
textbox(s, 0.72, 5.72, 11.9, 1.1, [{"text": l, "size": 9.8, "color": NAVY, "spacing": 1.25} for l in code_txt])

# ============ Slide 7 UPH ============
s = prs.slides.add_slide(BLANK)
header(s, 7, "UPH & CYCLE TIME", "UPH 基线：实测单循环 262 → 12 件批 285 → 设计目标 300 件/小时",
       "口径：自动调度墙钟实测（保守）；阶段两臂并发，每侧 1 件；12 件以上每批摊销 1 次视觉")
# gantt native shapes
gx0, gx1 = 2.78, 12.58; gy = 1.82; total = 55.007
def sx(t): return gx0 + (gx1 - gx0) * t / total
stages = [
    ("视觉引导", 0.0, 6.708, "38BDF8", "6.708s · YOLO 3016ms · 规划 3.9ms · IK 2036ms"),
    ("红环上料（并发）", 6.708, 22.3465, "2563EB", "22.347s · 每臂 1 件；取件→放置→退避"),
    ("绿环上料翻面（并发）", 29.0545, 25.9528, "7C3AED", "25.953s · 含翻转 0→180° 500ms×2 + 复位"),
]
for i, (name, start, dur, col, lab) in enumerate(stages):
    y = gy + i * 0.68
    textbox(s, 0.55, y + 0.02, 2.15, 0.32, [{"text": name, "size": 10.5, "bold": True, "color": NAVY}])
    bw = max(sx(start + dur) - sx(start), 0.25)
    rect(s, sx(start), y, bw, 0.38, fill=col, radius=False)
    if start == 0.0:
        textbox(s, sx(start + dur) + 0.12, y + 0.03, 4.9, 0.3, [{"text": lab, "size": 8.8, "bold": True, "color": BLUE}])
    else:
        textbox(s, sx(start) + 0.08, y + 0.04, max(bw - 0.14, 0.5), 0.28, [{"text": lab, "size": 8.8, "bold": True, "color": "FFFFFF"}])
# axis
ay = gy + 3 * 0.68 + 0.05
line(s, gx0, ay, gx1, ay, color="94A3B8", width=0.8)
for t in range(0, 56, 5):
    x = sx(t)
    line(s, x, ay, x, ay + 0.06, color="94A3B8", width=0.7)
    textbox(s, x - 0.22, ay + 0.05, 0.44, 0.2, [{"text": f"{t}s", "size": 8, "color": "64748B", "align": PP_ALIGN.CENTER}])
# model table
rows = [
    ["单循环（每臂 1 红 + 1 绿）", "4", "55.007", "13.752", "261.8"],
    ["12 件混批（视觉 1 次）", "12", "151.606", "12.634", "284.9"],
    ["24 件混批（视觉摊销）", "24", "296.504", "12.354", "291.4"],
    ["设计开发基线（目标）", "—", "—", "12.00", "300.0"],
]
table(s, 0.55, ay + 0.38, 7.25, 1.9, ["口径", "件数", "总时长 s", "单件 s", "UPH 件/时"], rows,
      col_w=[3.2, 0.7, 1.05, 0.95, 1.1], font=9.8, row_h=0.36, align_center_cols=(1, 2, 3, 4))
# levers right
rect(s, 8.05, ay + 0.36, 4.75, 1.95, fill="F0FDF4", line="86EFAC")
textbox(s, 8.2, ay + 0.44, 4.45, 0.28, [{"text": "为什么是 300，怎么补差距", "size": 11.5, "bold": True, "color": "166534"}])
textbox(s, 8.2, ay + 0.72, 4.45, 1.5, [
    {"text": "• 差距：视觉每循环重复 6.708s（YOLO 3016ms 为瓶颈）", "size": 9.6, "color": NAVY},
    {"text": "• 视觉批处理/流水线：12 件 1 次或与上料并行", "size": 9.6, "color": NAVY},
    {"text": "• 翻转 500ms 已达标；复位 500ms 摊销到批末", "size": 9.6, "color": NAVY},
    {"text": "• 测量为浏览器墙钟；真机/60fps 需按 Thor 复测", "size": 9.2, "color": GRAY},
])
textbox(s, 0.55, 6.62, 12.25, 0.3, [{"text": "口径说明：实测或动作规划时长取 scripts/evidence.json；Excel 中提供 UPH 模型与两张甘特图（阶段墙钟 + 动作分段规划）。", "size": 8.8, "color": "64748B"}])

# ============ Slide 8 Thor ============
s = prs.slides.add_slide(BLANK)
header(s, 8, "CONTROL LAYER", "Thor 控制器设计：550C 负责感知/规划/调度，Thor 收口硬实时与安全",
       "接口、I/O 点数、伺服周期与 SDK 版本以控制器手册/现场铭牌为准（本文标注待确认）")
# left and right boxes
rect(s, 0.55, 1.72, 5.95, 2.75, fill="F0F9FF", line="BAE6FD")
textbox(s, 0.75, 1.82, 5.6, 0.32, [{"text": "550C 工控机（非实时层）", "size": 14, "bold": True, "color": BLUE}])
textbox(s, 0.75, 2.22, 5.6, 2.1, [
    {"text": "• 8888 space_server / 状态空间 97 节点 / 记忆总线 / 规划与技能", "size": 10.5},
    {"text": "• VEH.5.522 总调度：任务序列、超时、阶段记录、配方/批次", "size": 10.5},
    {"text": "• VEH.5.271 执行器：joint/tcp/action + 场景/Thor 后端切换", "size": 10.5, "before": 4},
    {"text": "• 相机采集、标定、YOLO、路径/IK；HMI/日志/追溯", "size": 10.5, "before": 4},
    {"text": "• 只下发目标/条件；不绕过 Thor 的安全逻辑", "size": 10.5, "before": 4},
])
rect(s, 6.85, 1.72, 5.95, 2.75, fill="FFF7ED", line="FDBA74")
textbox(s, 7.05, 1.82, 5.6, 0.32, [{"text": "Thor 控制器（硬实时/安全层）", "size": 14, "bold": True, "color": ORANGE}])
textbox(s, 7.05, 2.22, 5.6, 2.1, [
    {"text": "• 2×6 关节 + 2 翻转轴伺服插补 / EtherCAT 主站", "size": 10.5},
    {"text": "• 翻转驱动/抱闸/原位反馈；真空阀/压力（可选 AI）", "size": 10.5, "before": 4},
    {"text": "• 安全 DI：急停双通道、安全门、气压 OK；DO：使能/阀/灯", "size": 10.5, "before": 4},
    {"text": "• 实时校验包络/速度/加速度；异常拒绝并上报", "size": 10.5, "before": 4},
    {"text": "• 关节/末端/IO 状态回传目标 50–100Hz（待实测）", "size": 10.5, "before": 4},
])
# interface flow bottom
rect(s, 0.55, 4.7, 12.25, 1.0, fill="F8FAFC", line=LINE)
textbox(s, 0.75, 4.8, 2.2, 0.28, [{"text": "命令 / 反馈契约（设计）", "size": 11.5, "bold": True, "color": BLUE}])
textbox(s, 0.75, 5.12, 11.8, 0.5, [
    {"text": "move_j（关节轨迹+时间戳）  ·  move_l（TCP/速度/工具系）  ·  flip_theta（0..180°, 500ms）  ·  io_set（真空/使能/复位）  ·  stop", "size": 10.2, "color": NAVY},
    {"text": "反馈：joint_state / tcp_state / io_state / alarm / heartbeat / ack(seq,ok,err)   ·   看门狗 100–300ms → 停止   ·   真机经 8793 授权并审计", "size": 9.4, "color": GRAY, "before": 3},
])
rect(s, 0.55, 5.92, 12.25, 0.95, fill="FEF2F2", line="FCA5A5")
textbox(s, 0.75, 6.02, 11.9, 0.75, [
    {"runs": [{"text": "待确认项（P1 前必须闭环）：", "size": 11, "bold": True, "color": "B91C1C"},
              {"text": " Thor 伺服/插补周期、EtherCAT 从站型号、IO 点数、SDK/协议、安全等级与双通道急停接线。当前未接真机，未实测。", "size": 10.2, "color": "7F1D1D"}]}
])

# ============ Slide 9 Roadmap ============
s = prs.slides.add_slide(BLANK)
header(s, 9, "ROADMAP & DELIVERABLES", "开发路线：P0 → P1 Thor 适配 → P2 视觉提速 → P3 批次/NG → P4 验收",
       "目标：连续 30 分钟 ≥300 件/时、成功率 ≥99%、安全与追溯全实测")
phases = [
    ("P0", "已完成", "522/271 接入、场景指令通道、自动闭环 limit=1、文档/PPT/Excel", "0F766E"),
    ("P1", "1–2 周", "Thor 适配器：命令/反馈协议、急停/门/气压联锁、8793 授权接入", "2563EB"),
    ("P2", "2–3 周", "视觉提速：YOLO 3016ms → 目标 ≤500ms（TensorRT/裁剪/GPU）；标定/帧龄", "7C3AED"),
    ("P3", "2–3 周", "批次/配方、失败重试、NG 废料盘分流、OEE/追溯日志", "B45309"),
    ("P4", "验收", "真机连续运行与安全验收；仿真保持只读镜像/回放", "475569"),
]
for i, (tag, when, desc, col) in enumerate(phases):
    y = 1.78 + i * 0.82
    rect(s, 0.55, y, 0.62, 0.64, fill=col)
    textbox(s, 0.55, y + 0.15, 0.62, 0.3, [{"text": tag, "size": 13, "bold": True, "color": "FFFFFF", "align": PP_ALIGN.CENTER}])
    textbox(s, 1.3, y, 1.0, 0.28, [{"text": when, "size": 10.5, "bold": True, "color": col}])
    textbox(s, 2.35, y, 6.6, 0.6, [{"text": desc, "size": 10.8, "color": NAVY}])
# deliverables card
rect(s, 9.2, 1.78, 3.6, 4.55, fill="F8FAFC", line=LINE)
textbox(s, 9.38, 1.9, 3.25, 0.3, [{"text": "本次交付物", "size": 14, "bold": True, "color": BLUE}])
files = [
    ("Word 方案（16 页）", "Z-MAX_状态空间工位系统工程设计方案_V1.0_20261217.docx"),
    ("PPT 汇报（9 页）", "同名 .pptx（本文件）"),
    ("UPH Excel + 甘特图", "UPH_节拍与甘特图_V1.0_20261217.xlsx"),
    ("证据与图件", "evidence.json / figures/*.png / _pdf 预览"),
    ("代码", "space_scene_cmd / space_exec_service / space_orchestrator_service + 路由/场景页补丁"),
]
y = 2.32
for t, d in files:
    textbox(s, 9.38, y, 3.25, 0.22, [{"text": t, "size": 9.8, "bold": True, "color": NAVY}])
    textbox(s, 9.38, y + 0.21, 3.25, 0.5, [{"text": d, "size": 8.0, "color": GRAY, "spacing": 1.05}])
    y += 0.75
rect(s, 0.55, 6.0, 8.4, 0.78, fill="FFF7ED", line="FDBA74")
textbox(s, 0.72, 6.1, 8.05, 0.6, [{"runs": [{"text": "当前结论：", "size": 11, "bold": True, "color": ORANGE},
    {"text": " 仿真自动闭环与 UPH 基线已建立；真实产线交付前不得宣称已控制真机或已达 300 UPH。", "size": 10.8, "color": "7C2D12"}]}])

prs.save(OUT)
print("saved", OUT, "slides", len(prs.slides))

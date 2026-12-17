# -*- coding: utf-8 -*-
"""生成 UPH 节拍与甘特图 Excel。"""
import json, math, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, Reference

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, "docs", "6-开阳-工程落地", "state_space_system_design_20261217")
E = json.load(open(os.path.join(OUTDIR, "evidence.json"), encoding="utf-8"))
OUT = os.path.join(OUTDIR, "UPH_节拍与甘特图_V1.0_20261217.xlsx")
FONT = "Noto Sans CJK SC"
NAVY = "0B2545"; BLUE = "1F4E79"; TEAL = "0F766E"; ORANGE = "B45309"; PURPLE = "6D28D9"
LIGHT_BLUE = "DCE9F7"; LIGHT_GREEN = "E7F6EC"; LIGHT_ORANGE = "FDEBD3"; LIGHT_GRAY = "F3F6F9"; WHITE = "FFFFFF"; GRAY = "64748B"
thin = Side(style="thin", color="CBD5E1")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

def fill(c): return PatternFill("solid", fgColor=c)
def font(size=10, bold=False, color=NAVY, italic=False): return Font(name=FONT, size=size, bold=bold, color=color, italic=italic)
def align(h="left", v="center", wrap=True): return Alignment(horizontal=h, vertical=v, wrap_text=wrap)

def set_widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

def disp_len(s):
    s = str(s)
    return sum(2 if ord(ch) > 127 else 1 for ch in s)

def est_lines(text, width_chars):
    lines = 0
    for part in str(text).split("\n"):
        lines += max(1, math.ceil(disp_len(part) / max(width_chars * 1.02, 4)))
    return lines

def title_block(ws, ncols, title, subtitle=None, row=1):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
    c = ws.cell(row, 1, title); c.font = font(17, True, NAVY); c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 30
    if subtitle:
        ws.merge_cells(start_row=row + 1, start_column=1, end_row=row + 1, end_column=ncols)
        c = ws.cell(row + 1, 1, subtitle); c.font = font(9.5, False, GRAY); c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws.row_dimensions[row + 1].height = 20

def section(ws, row, ncols, text, color=LIGHT_BLUE):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
    c = ws.cell(row, 1, text); c.font = font(11.5, True, BLUE); c.fill = fill(color); c.alignment = align("left")
    c.border = BORDER
    ws.row_dimensions[row].height = 23
    return row + 1

def table(ws, start_row, headers, rows, widths, header_fill=BLUE, header_color=WHITE, body_size=9.2,
          header_size=9.4, first_col_bold=False, aligns=None, base_row_h=20, band=True, number_formats=None):
    # headers at start_row; returns next free row
    ws.row_dimensions[start_row].height = max(22, 16 * max(est_lines(h, widths[i]) for i, h in enumerate(headers)) + 4)
    for i, h in enumerate(headers, 1):
        c = ws.cell(start_row, i, h); c.fill = fill(header_fill); c.font = font(header_size, True, header_color)
        c.alignment = align("center"); c.border = BORDER
    r = start_row + 1
    for ri, row in enumerate(rows):
        maxlines = 1
        for ci, val in enumerate(row, 1):
            c = ws.cell(r, ci, val)
            c.font = font(body_size, first_col_bold and ci == 1)
            al = (aligns[ci - 1] if aligns and len(aligns) >= ci else None) or ("left" if ci == 1 or isinstance(val, str) and disp_len(val) > 18 else "center")
            c.alignment = align(al)
            c.border = BORDER
            if band and ri % 2 == 1:
                c.fill = fill("F8FAFC")
            if number_formats and ci - 1 < len(number_formats) and number_formats[ci - 1]:
                c.number_format = number_formats[ci - 1]
            maxlines = max(maxlines, est_lines(val, widths[ci - 1]))
        ws.row_dimensions[r].height = max(base_row_h, maxlines * 13.5 + 5)
        r += 1
    return r

wb = Workbook()

# ===================== Sheet 00 UPH总览 =====================
ws = wb.active; ws.title = "00_UPH总览"; ws.sheet_view.showGridLines = False
set_widths(ws, [30, 18, 18, 52, 32])
title_block(ws, 5, "Z-MAX 状态空间工位 · UPH 节拍与甘特图 V1.0",
            "数据口径：2026-12-17 自动调度 auto/limit=1 墙钟实测（4 件 = 2 红 + 2 绿；每臂各 2 件）+ 动作规划日志；单位：s / mm / 件·小时")
r = 4
r = section(ws, r, 5, "一、核心结论（当前实测 vs 开发基线）")
m = E["measured"]; u = E["uph_model"]
rows = [
    ["自动调度总时长", f"{m['total_s']:.3f}", "s", "auto/limit=1；产出 4 件（2 红 + 2 绿，每臂 2 件）", "evidence.orchestrator"],
    ["视觉引导阶段", f"{m['vision_s']:.3f}", "s", "YOLO 19 个 3D box；模型 3016ms / 规划 3.9ms / IK 2036ms", "orchestrator stage vision"],
    ["红环上料阶段", f"{m['red_s']:.3f}", "s", "R 臂 1/1、L 臂 1/1 并发；无翻转", "orchestrator stage red"],
    ["绿环上料翻面阶段", f"{m['green_s']:.3f}", "s", "R 臂 1/1、L 臂 1/1 并发；含 0→180° 翻转 500ms", "orchestrator stage green"],
    ["单循环 UPH", f"{u['single_cycle']['uph']:.1f}", "件/时", "3600 / (55.007 / 4)；13.752 s/件（含每循环重复视觉）", "计算"],
    ["12 件混批 UPH", f"{u['batch_12']['uph']:.1f}", "件/时", "每臂 3 红 + 3 绿；1 次视觉；单件 12.634 s", "计算（摊销视觉）"],
    ["24 件混批 UPH", f"{u['batch_24']['uph']:.1f}", "件/时", "每臂 6 红 + 6 绿；1 次视觉；单件 12.354 s", "计算（摊销视觉）"],
    ["稳态渐近 UPH", f"{u['steady_asymptotic']['uph']:.1f}", "件/时", "(红阶段 + 绿阶段) / 4 件 → 12.075 s/件；不含换盘", "计算"],
    ["当前开发基线 UPH", "300", "件/时", "按 12.0 s/件；设计目标，未宣称实测达成；当前稳态 298.1（差 0.075 s/件）", "开发基线（目标）"],
]
r = table(ws, r, ["指标", "数值", "单位", "口径 / 说明", "来源"], rows, [30, 18, 18, 52, 32], base_row_h=24)
for rr in range(r - len(rows), r):
    ws.cell(rr, 2).font = font(11, True, TEAL if rr < r - 1 else ORANGE)
    ws.cell(rr, 2).alignment = align("center")
# bar chart of stages
chart = BarChart(); chart.type = "bar"; chart.style = 10; chart.title = "阶段墙钟（s）"
chart.y_axis.title = "秒"; chart.x_axis.title = None
data = Reference(ws, min_col=2, min_row=r - len(rows), max_row=r - len(rows) + 3)
# chart uses stage rows first 4? rows order: total, vision, red, green -> choose rows 6..8 (vision/red/green)
# write helper chart data small in hidden area instead
cr = r + 1
ws.merge_cells(start_row=cr, start_column=1, end_row=cr, end_column=5)
c = ws.cell(cr, 1, "二、关键节拍明细（用于开发判断瓶颈）"); c.font = font(11.5, True, BLUE); c.fill = fill(LIGHT_BLUE); c.border = BORDER; ws.row_dimensions[cr].height = 23
r = cr + 1
detail = [
    ["YOLO 模型推理", "3016", "ms", "2 帧合计；服务 4132ms / 页面 4262ms", "__VISION_LAST stats"],
    ["任务规划", "3.9", "ms", "task_plan", "__PLAN_LAST plan_ms"],
    ["IK 解算", "2036", "ms", "task_ik；288 帧轨迹；可与规划并行", "__PLAN_LAST ik_ms"],
    ["YOLO 检出", "19", "个 3D box", "R 7 / L 11；conf 均值 0.861；8 个 2D/3D 框", "__VISION_LAST"],
    ["joint 指令往返（300ms 动作）", "480.6", "ms", "含 80ms 轮询 + ACK；直驱 R 臂有效", "executor 实测"],
    ["场景页指令轮询 / 状态回传", "80 / 250", "ms", "cmd.json?since=N / arm_state", "场景页实现"],
    ["红环动作计划合计（R / L）", f"{m['red_side_sum_ms']['R']} / {m['red_side_sum_ms']['L']}", "ms", "规划时长（不含页面墙钟等待）；最小余量 ≥99.2mm", "PHYS.log 采样"],
    ["绿环动作计划合计（R / L）", f"{m['green_side_sum_ms']['R']} / {m['green_side_sum_ms']['L']}", "ms", "含翻转 500ms；最小余量 ≥227.2mm；复位 500ms 另计", "PHYS.log 采样"],
    ["单帧最大关节变化", "0.05", "rad", "约 2.9°；关节硬限/角速度 ≤1.5rad/s 约束下通过", "PHYS.log"],
]
r = table(ws, r, ["项目", "数值", "单位", "说明", "来源"], detail, [30, 18, 18, 52, 32], base_row_h=22)
# chart: simple bar of stages using values in extra columns
chart_start = 2
cr = r + 1
ws.merge_cells(start_row=cr, start_column=1, end_row=cr, end_column=5)
c = ws.cell(cr, 1, "三、阶段墙钟对比（s）"); c.font = font(11.5, True, BLUE); c.fill = fill(LIGHT_BLUE); c.border = BORDER; ws.row_dimensions[cr].height = 23
chart_data_row = cr + 1
ws.cell(chart_data_row, 1, "阶段"); ws.cell(chart_data_row, 2, "秒")
for i, (nm, val) in enumerate([("视觉引导", m["vision_s"]), ("红环上料", m["red_s"]), ("绿环上料翻面", m["green_s"])], 1):
    ws.cell(chart_data_row + i, 1, nm); ws.cell(chart_data_row + i, 2, round(val, 3))
    ws.cell(chart_data_row + i, 1).font = font(9); ws.cell(chart_data_row + i, 2).font = font(9)
chart = BarChart(); chart.type = "col"; chart.style = 10; chart.title = "阶段墙钟（s）"
chart.y_axis.title = "秒"; chart.height = 7.2; chart.width = 13
data = Reference(ws, min_col=2, min_row=chart_data_row, max_row=chart_data_row + 3)
cats = Reference(ws, min_col=1, min_row=chart_data_row + 1, max_row=chart_data_row + 3)
chart.add_data(data, titles_from_data=True); chart.set_categories(cats)
ws.add_chart(chart, "A" + str(chart_data_row + 6))
r = chart_data_row + 27
r = section(ws, r, 5, "四、交付物清单")
deliv = [
    ["Word 方案（16 页）", "Z-MAX_状态空间工位系统工程设计方案_V1.0_20261217.docx", "架构/感知/执行/接口/Thor/UPH/验证", "docs/6-开阳-工程落地/state_space_system_design_20261217/"],
    ["PPT 汇报（9 页）", "Z-MAX_状态空间工位系统设计方案_V1.0_20261217.pptx", "结论先行 + 架构/布置/接口/路线", "同上"],
    ["Excel（本文件）", "UPH_节拍与甘特图_V1.0_20261217.xlsx", "UPH 总览/实测/模型/两张甘特图/动作拆解/接口/口径", "同上"],
    ["证据文件", "evidence.json", "全部测量、几何、hook 数据与生成时间", "同上"],
]
for ci, h in [(1, "交付物"), (2, "文件名"), (4, "内容"), (5, "位置")]:
    c = ws.cell(r, ci, h); c.fill = fill(BLUE); c.font = font(9.4, True, WHITE); c.alignment = align("center"); c.border = BORDER
ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=3)
ws.cell(r, 2).border = BORDER; ws.row_dimensions[r].height = 22
for i, row in enumerate(deliv):
    rr = r + 1 + i
    ws.cell(rr, 1, row[0]).font = font(9.2, True); ws.cell(rr, 1).alignment = align("left")
    ws.merge_cells(start_row=rr, start_column=2, end_row=rr, end_column=3)
    ws.cell(rr, 2, row[1]).font = font(9.0); ws.cell(rr, 2).alignment = align("left")
    ws.cell(rr, 4, row[2]).font = font(9.0); ws.cell(rr, 4).alignment = align("left")
    ws.cell(rr, 5, row[3]).font = font(9.0); ws.cell(rr, 5).alignment = align("left")
    for ci in range(1, 6): ws.cell(rr, ci).border = BORDER
    ws.row_dimensions[rr].height = max(26, est_lines(row[1], 36) * 13 + 6)
# hide columns? no; fix blank header issue maybe merge C? Use empty string okay

# ===================== Sheet 01 节拍实测 =====================
ws = wb.create_sheet("01_节拍实测"); ws.sheet_view.showGridLines = False
set_widths(ws, [22, 22, 16, 16, 16, 22, 14, 14, 16, 30])
title_block(ws, 10, "节拍实测记录 · 2026-12-17 auto/limit=1",
            "运行：POST /space/skill/orchestrate {task:auto, limit:1, wait:true}；source: zmax_data/state_space_orchestrator_last.json；阶段两臂并发")
r = 4
r = section(ws, r, 10, "一、自动调度阶段实测")
rows = [
    ["视觉引导", "task=vision / yolo_vision", "22:52:56", "22:53:03", 6.708, "done", 0, "—", "—", "8 个 2D/3D 框 / 19 个 3D box；R 7 / L 11"],
    ["红环上料", "load_red（R/L 并发）", "22:53:03", "22:53:25", 22.347, "R 1/1 · L 1/1", 2, 11.173, 321.9, "每侧 1 件；无翻转"],
    ["绿环上料翻面", "load_green（R/L 并发）", "22:53:25", "22:53:51", 25.953, "R 1/1 · L 1/1", 2, 12.976, 277.4, "含 0→180° 翻转 500ms/侧"],
    ["合计（单循环）", "auto / limit=1", "22:52:56", "22:53:51", 55.007, "全部成功", 4, 13.752, 261.8, "UPH = 4 × 3600 / 55.007 = 261.8"],
]
r = table(ws, r, ["阶段", "命令/触发", "开始", "结束", "墙钟 (s)", "完成情况", "产出件数", "阶段单件 (s)", "阶段 UPH", "说明"],
          rows, [22, 22, 12, 12, 14, 18, 12, 14, 14, 38], base_row_h=28, number_formats=[None, None, None, None, "0.000", None, "0", "0.000", "0.0", None])
for rr in range(r - 4, r):
    ws.cell(rr, 5).font = font(10, True, TEAL); ws.cell(rr, 9).font = font(10, True, ORANGE if rr == r - 1 else TEAL)
    for cc in (1, 6, 7):
        ws.cell(rr, cc).font = font(9.4, True)
# actions table
r += 1
r = section(ws, r, 10, "二、左右臂动作计划时长明细（来自场景 __PHYS.log 采样；不含页面轮询/墙钟等待）")
rows = []
for a in E["action_breakdown"]:
    rows.append([a["stage"], a["side"], a["tag"], a["dur_ms"], a["len_mm"], a["minClr_mm"] if a["minClr_mm"] is not None else "—",
                 a["frameMaxStep"] if a["frameMaxStep"] is not None else "—", a["planMs"] if a["planMs"] is not None else "—",
                 "翻转动作" if "flip" in a["tag"].lower() else "运动段"])
r = table(ws, r, ["阶段", "侧", "动作 tag", "计划时长 (ms)", "路径 (mm)", "最小余量 (mm)", "帧间最大 step (rad)", "planMs (ms)", "备注"],
          rows, [10, 8, 18, 14, 12, 14, 16, 12, 78], base_row_h=18,
          number_formats=[None, None, None, "0", "0", "0.0", "0.00", "0", None])
# summary rows
r += 1
r = section(ws, r, 10, "三、动作分段合计（规划口径）")
rows = [
    ["红环", "R", "pickRed + placeRed + parkRed", m["red_side_sum_ms"]["R"], "—", "—", "—", "—", "用于动作拆解；不直接作为 UPH 分母"],
    ["红环", "L", "pickRed + placeRed + parkRed", m["red_side_sum_ms"]["L"], "—", "—", "—", "—", "L 臂略长 491ms"],
    ["绿环", "R", "pick + toClamp + retract + flip + pickFlipped + place + park", m["green_side_sum_ms"]["R"], "—", "—", "—", "—", "含翻转 500ms；不含复位 500ms"],
    ["绿环", "L", "pick + toClamp + retract + flip + pickFlipped + place + park", m["green_side_sum_ms"]["L"], "—", "—", "—", "—", "含翻转 500ms；不含复位 500ms"],
]
r = table(ws, r, ["阶段", "侧", "动作组成", "计划合计 (ms)", "", "", "", "", "说明"], rows,
          [10, 8, 38, 14, 12, 14, 16, 12, 70], base_row_h=22, number_formats=[None, None, None, "0", None, None, None, None, None])
r += 1
r = section(ws, r, 10, "四、视觉引导明细（浏览器 window.__VISION_LAST / __PLAN_LAST 实测）")
rows = [
    ["YOLO 模型推理", 3016, "ms", "2 帧合计（stats.ms）"], ["YOLO 服务端", 4132, "ms", "model + render 传输/服务"],
    ["YOLO 页面客户端", 4262, "ms", "含服务与页面处理"], ["任务规划", 3.9, "ms", "plan_ms"],
    ["IK 解算", 2036, "ms", "ik_ms / 288 帧轨迹"], ["检出 3D box", 19, "个", "R 7 + L 11；conf 均值 0.861"],
]
r = table(ws, r, ["项目", "数值", "单位", "来源/说明"], rows, [22, 14, 10, 80], base_row_h=20)

# ===================== Sheet 02 UPH模型 =====================
ws = wb.create_sheet("02_UPH模型"); ws.sheet_view.showGridLines = False
set_widths(ws, [32, 14, 14, 14, 10, 12, 14, 12, 14, 46])
title_block(ws, 10, "UPH 节拍模型（可调参数）",
            "假设：红/绿各半、两臂并发；每个阶段每臂完成 1 件；批内只做 1 次视觉。修改 B4:B7 参数可复算；黄色单元格为可调输入")
r = 4
r = section(ws, r, 10, "一、模型输入（实测值，黄色可改）")
inputs = [
    ["视觉引导/循环 (s)", 6.708, "实测 stage vision（含 2 帧 YOLO + 规划 + IK + 扫描）"],
    ["红环阶段 每臂每件 (s)", 22.3465, "实测红阶段：R 1/1、L 1/1 并发 22.347s"],
    ["绿环阶段 每臂每件 (s)", 25.9528, "实测绿阶段：R 1/1、L 1/1 并发 25.953s（含翻转）"],
    ["设计目标 UPH (件/时)", 300, "开发基线目标，非实测已达"],
]
start_input = r
for i, (k, v, note) in enumerate(inputs):
    ws.cell(r, 1, k).font = font(10, True)
    c = ws.cell(r, 2, v); c.font = font(11, True, NAVY); c.fill = fill("FFF2CC"); c.border = BORDER; c.alignment = align("center")
    if i == 3: c.number_format = "0"
    else: c.number_format = "0.000"
    ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=10)
    ws.cell(r, 3, note).font = font(9, False, GRAY)
    ws.cell(r, 1).border = BORDER; ws.row_dimensions[r].height = 22
    r += 1
# names: B4 vision, B5 red, B6 green, B7 target
r += 1
r = section(ws, r, 10, "二、批量场景计算（公式自动计算；N 为总件数，红/绿各半）")
rows = []
for label, n in [("单循环（每臂 1 红 + 1 绿）", 4), ("12 件混批（每臂 3 红 + 3 绿）", 12), ("24 件混批（每臂 6 红 + 6 绿）", 24), ("60 件混批（每臂 15 红 + 15 绿）", 60)]:
    red_per_arm = f"=B{start_input+1}/4"  # placeholder replaced below with n/4 formulas
    rows.append([label, n, f"=B{len(rows)+6}/4", f"=B{len(rows)+6}/4", 1, f"=$B${start_input}", f"=C{len(rows)+6}*$B${start_input+1}+D{len(rows)+6}*$B${start_input+2}+E{len(rows)+6}*$B${start_input}", f"=G{len(rows)+6}/B{len(rows)+6}", f"=3600/H{len(rows)+6}"])
# Build rows properly with row numbers known after header (r is header row, data starts r+1)
hdr_row = r
r = table(ws, hdr_row, ["场景", "总件数 N", "每臂红件 N/4", "每臂绿件 N/4", "视觉次数", "视觉 (s)", "总时长 (s)", "单件 (s)", "UPH (件/时)", "说明"],
          [["", 0, "", "", "", "", "", "", "", ""]], [34, 14, 14, 14, 12, 14, 16, 14, 16, 44]) - 1
# write scenario rows explicitly replacing placeholder row at hdr_row+1
# remove placeholder header row data by overwriting
first = hdr_row + 1
scen = [("单循环（每臂 1 红 + 1 绿）", 4, "auto/limit=1 实测口径"),
        ("12 件混批（每臂 3 红 + 3 绿）", 12, "每批只做 1 次视觉"),
        ("24 件混批（每臂 6 红 + 6 绿）", 24, "每批只做 1 次视觉"),
        ("60 件混批（每臂 15 红 + 15 绿）", 60, "每批只做 1 次视觉")]
for i, (label, n, note) in enumerate(scen):
    rr = first + i
    ws.cell(rr, 1, label).font = font(9.6, True); ws.cell(rr, 2, n)
    ws.cell(rr, 3, f"=B{rr}/4"); ws.cell(rr, 4, f"=B{rr}/4"); ws.cell(rr, 5, 1)
    ws.cell(rr, 6, f"=$B${start_input}")
    ws.cell(rr, 7, f"=C{rr}*$B${start_input+1}+D{rr}*$B${start_input+2}+E{rr}*$B${start_input}")
    ws.cell(rr, 8, f"=G{rr}/B{rr}"); ws.cell(rr, 9, f"=3600/H{rr}")
    ws.cell(rr, 10, note)
    for cc in range(1, 11):
        c = ws.cell(rr, cc); c.border = BORDER; c.alignment = align("left" if cc in (1, 10) else "center")
        c.font = font(9.6, cc == 1)
        if cc in (7, 8): c.number_format = "0.000"
        if cc in (2, 3, 4, 5): c.number_format = "0.0" if cc in (3, 4) else "0"
        if cc in (9,): c.number_format = "0.0"
        if i % 2 == 1: c.fill = fill("F8FAFC")
    ws.row_dimensions[rr].height = 22
# steady row
rr = first + len(scen)
vals = ["稳态渐近（视觉摊销，不含换盘/复位）", "—", "—", "—", "—", "—", "—", f"=($B${start_input+1}+$B${start_input+2})/4", f"=3600/H{rr}", "(红+绿阶段)/4 件"]
for cc, v in enumerate(vals, 1):
    c = ws.cell(rr, cc, v); c.border = BORDER; c.alignment = align("left" if cc in (1, 10) else "center"); c.font = font(9.6, cc == 1)
    if cc in (8, 9): c.number_format = "0.000" if cc == 8 else "0.0"
    c.fill = fill(LIGHT_GREEN)
ws.row_dimensions[rr].height = 22
# target row
tr = rr + 1
vals = ["设计开发基线（目标）", "—", "—", "—", "—", "—", "—", f"=3600/$B${start_input+3}", f"=$B${start_input+3}", "目标状态；当前稳态 298.1，差 0.075s/件"]
for cc, v in enumerate(vals, 1):
    c = ws.cell(tr, cc, v); c.border = BORDER; c.alignment = align("left" if cc in (1, 10) else "center"); c.font = font(9.8, True, ORANGE if cc in (8, 9) else NAVY)
    if cc == 8: c.number_format = "0.000"
    if cc == 9: c.number_format = "0.0"
    c.fill = fill("FFF7ED")
ws.row_dimensions[tr].height = 22
# explanation & sensitivity
r = tr + 2
r = section(ws, r, 10, "三、敏感性：视觉/循环从 6.708s 降到不同值时的 UPH（按 12 件混批公式）")
sh = r
rows = []
for v in [0, 1.5, 3.0, 4.5, 6.708]:
    rows.append([f"视觉/循环 = {v}s", v, f"=3*$B${start_input+1}+3*$B${start_input+2}+B{sh+len(rows)+1}", f"=C{sh+len(rows)+1}/12", f"=3600/D{sh+len(rows)+1}", "12 件混批"])
r = table(ws, sh, ["情景", "视觉 s/循环", "12 件总时长 s", "单件 s", "UPH", "备注"], rows, [24, 14, 16, 12, 12, 52], base_row_h=20,
          number_formats=[None, "0.000", "0.000", "0.000", "0.0", None])
r += 1
r = section(ws, r, 10, "四、模型说明")
notes = [
    "公式：单件节拍 = [ (N/4)×红阶段 + (N/4)×绿阶段 + 1×视觉 ] / N；UPH = 3600 / 单件节拍。两臂并发且每侧独立完成，N/4 为每臂承担的红件/绿件数（红绿各半）。",
    "稳态渐近：单件 = (红阶段 + 绿阶段)/4 = (22.3465 + 25.9528)/4 = 12.0748s → 298.1 件/时；不含换盘、复位摊销、故障/NG。",
    "当前开发基线 UPH=300（12.0s/件）；当前稳态 298.1，需再降 0.075s/件（约 0.6%）或进一步优化红/绿路径；单循环 261.8 的主要差距是每循环重复视觉 6.708s。",
    "所有参数单位：阶段秒数为浏览器自动调度墙钟实测（无头 rAF 节流下偏保守）；动作计划时长见 01/05，不用于 UPH 分母。",
]
for n in notes:
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=10)
    c = ws.cell(r, 1, "• " + n); c.font = font(9.2, False, GRAY); c.alignment = align("left")
    ws.row_dimensions[r].height = max(20, est_lines(n, 150) * 13 + 5)
    r += 1

# ===================== Sheet 03 甘特图_阶段 =====================
ws = wb.create_sheet("03_甘特图_阶段"); ws.sheet_view.showGridLines = False
n_sec = 55
widths = [22, 12, 12, 12, 12] + [2.6] * (n_sec + 1)
set_widths(ws, widths)
title_block(ws, 5 + n_sec + 1, "阶段甘特图 · 自动调度单循环墙钟实测（秒）",
            "单循环 55.007s / 4 件（视觉 6.708s → 红环 22.347s → 绿环上料翻面 25.953s）；横轴 0..55s；每格 1s；两臂并发")
# axis row
hr = 4
ws.cell(hr, 1, "阶段").fill = fill(BLUE); ws.cell(hr, 1).font = font(9.5, True, WHITE); ws.cell(hr, 1).alignment = align("left")
for i, h in enumerate(["起始 s", "结束 s", "时长 s", "并发/产出"], 2):
    c = ws.cell(hr, i, h); c.fill = fill(BLUE); c.font = font(9.2, True, WHITE); c.alignment = align("center")
for s in range(0, n_sec + 1):
    c = ws.cell(hr, 5 + s, s); c.fill = fill(BLUE if s % 5 == 0 else "2F6098"); c.font = font(8.5, s % 5 == 0, WHITE); c.alignment = align("center"); c.border = BORDER
ws.row_dimensions[hr].height = 22
stages = [("视觉引导", 0.0, 6.708, "38BDF8", "YOLO/规划/IK；R7+L11 3D box"),
          ("红环上料", 6.708, 29.0545, "2563EB", "R/L 并发；每侧 1 件；无翻转"),
          ("绿环上料翻面", 29.0545, 55.007, "7C3AED", "R/L 并发；每侧 1 件；含翻转 500ms")]
for i, (name, st, en, col, note) in enumerate(stages):
    rr = hr + 1 + i
    ws.cell(rr, 1, name).font = font(10, True, WHITE if name != "绿环上料翻面" else WHITE)
    ws.cell(rr, 2, round(st, 3)); ws.cell(rr, 3, round(en, 3)); ws.cell(rr, 4, round(en - st, 3))
    ws.merge_cells(start_row=rr, start_column=5, end_row=rr, end_column=8)  # no, merge would overwrite; don't
    # undo merge? instead keep col 5..8 axis cells; put note in axis? let's use header row note cells? skip note in axis
    # remove merge we just made
    ws.unmerge_cells(start_row=rr, start_column=5, end_row=rr, end_column=8)
    for s in range(0, n_sec + 1):
        c = ws.cell(rr, 5 + s)
        c.border = Border(left=Side(style="hair", color="E2E8F0"), right=Side(style="hair", color="E2E8F0"), top=Side(style="hair", color="E2E8F0"), bottom=Side(style="hair", color="E2E8F0"))
        if s < en and s + 1 > st and st < s + 1:
            c.fill = fill(col)
    for cc in (1, 2, 3, 4):
        c = ws.cell(rr, cc); c.border = BORDER; c.alignment = align("left" if cc == 1 else "center"); c.font = font(9.8, cc == 1)
        if cc in (2, 3, 4): c.number_format = "0.000"
    ws.cell(rr, 1).fill = fill(col)
    ws.row_dimensions[rr].height = 26
# note row beneath
note_r = hr + 5
ws.merge_cells(start_row=note_r, start_column=1, end_row=note_r, end_column=4 + n_sec + 1)
c = ws.cell(note_r, 1, "读图：横轴 0..55s；视觉引导 0–6.71s（浅蓝）→ 红环上料 6.71–29.05s（蓝，R/L 并发各 1 件）→ 绿环上料翻面 29.05–55.01s（紫，R/L 并发各 1 件，含翻转 500ms×2 与复位）。"
                     " 说明：每格 1s，最后一个非整秒按覆盖着色；阶段内墙钟含页面 80ms 轮询/规划/动作与等待，不等同于动作计划时长（见 04 甘特图）。")
c.font = font(9.2, False, GRAY); c.alignment = align("left"); ws.row_dimensions[note_r].height = 42
# summary table below (A-D + merged E:J for output/per-piece)
sr = note_r + 2
sum_rows = [
    ["视觉引导", 0.0, 6.708, 6.708, "—"],
    ["红环上料", 6.708, 29.0545, 22.347, "2件 / 11.173s"],
    ["绿环上料翻面", 29.0545, 55.007, 25.953, "2件 / 12.976s"],
    ["单循环合计", 0.0, 55.007, 55.007, "4件 / 13.752s"],
]
for ci, h in enumerate(["阶段", "起始 s", "结束 s", "墙钟 s", "产出 / 阶段单件"], 1):
    c = ws.cell(sr, ci, h); c.fill = fill(BLUE); c.font = font(9.0, True, WHITE); c.alignment = align("center"); c.border = BORDER
ws.merge_cells(start_row=sr, start_column=5, end_row=sr, end_column=10)
ws.cell(sr, 5).border = BORDER; ws.row_dimensions[sr].height = 22
for i, row in enumerate(sum_rows):
    rr = sr + 1 + i
    for ci in range(1, 5):
        c = ws.cell(rr, ci, row[ci - 1]); c.font = font(9.2, ci == 1); c.border = BORDER
        c.alignment = align("left" if ci == 1 else "center")
        if ci >= 2: c.number_format = "0.000"
        if i % 2 == 1: c.fill = fill("F8FAFC")
    ws.merge_cells(start_row=rr, start_column=5, end_row=rr, end_column=10)
    c = ws.cell(rr, 5, row[4]); c.font = font(9.0, False); c.border = BORDER; c.alignment = align("center")
    if i % 2 == 1: c.fill = fill("F8FAFC")
    ws.row_dimensions[rr].height = 22
r = sr + len(sum_rows) + 2
ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4 + n_sec + 1)
c = ws.cell(r, 1, "单循环 UPH = 4 件 × 3600 / 55.007s = 261.8 件/时；12 件批（视觉摊销 1 次）→ 284.9；稳态渐近 → 298.1；开发基线目标 300。")
c.font = font(10, True, TEAL); c.fill = fill(LIGHT_GREEN); c.border = BORDER; c.alignment = align("left"); ws.row_dimensions[r].height = 32
ws.freeze_panes = "E5"
ws.page_setup.orientation = "landscape"; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
ws.sheet_properties.pageSetUpPr.fitToPage = True

# ===================== Sheet 04 甘特图_动作 =====================
ws = wb.create_sheet("04_甘特图_动作"); ws.sheet_view.showGridLines = False
step = 0.25; n_slots = int(7.0 / step) + 1  # 0..7.0s -> 29 cols
set_widths(ws, [22, 10, 14, 52] + [2.4] * n_slots)
title_block(ws, 4 + n_slots, "动作分段甘特图 · 左右臂动作计划时长（PHYS.log 采样，秒）",
            "口径：动作规划时长之和（不含页面轮询/墙钟等待）；每格 0.25s；翻转 500ms 已含；绿环复位 500ms 批次末另计")
lookup = {}
for a in E["action_breakdown"]:
    lookup[(a["stage"], a["side"], a["tag"].split(" ", 1)[1] if " " in a["tag"] else a["tag"])] = a["dur_ms"] / 1000.0
seq = {
    ("红环", "R"): [("pickRed", "pickRed", "2563EB"), ("placeRed", "placeRed", "0F766E"), ("parkRed", "parkRed", "94A3B8")],
    ("红环", "L"): [("pickRed", "pickRed", "2563EB"), ("placeRed", "placeRed", "0F766E"), ("parkRed", "parkRed", "94A3B8")],
    ("绿环", "R"): [("pick", "pick", "2563EB"), ("toClamp", "toClamp", "0EA5E9"), ("retract", "retract", "64748B"),
                    ("flip", "flip 0→180°", "7C3AED"), ("pickFlipped", "pickFlipped", "0F766E"), ("place", "place", "16A34A"), ("park", "park", "94A3B8")],
    ("绿环", "L"): [("pick", "pick", "2563EB"), ("toClamp", "toClamp", "0EA5E9"), ("retract", "retract", "64748B"),
                    ("flip", "flip 0→180°", "7C3AED"), ("pickFlipped", "pickFlipped", "0F766E"), ("place", "place", "16A34A"), ("park", "park", "94A3B8")],
}
hr = 4
for i, h in enumerate(["阶段", "侧", "计划总时长 s", "动作分段（名称: 时长）"], 1):
    c = ws.cell(hr, i, h); c.fill = fill(BLUE); c.font = font(9.0, True, WHITE); c.alignment = align("center"); c.border = BORDER
for s in range(n_slots):
    t = s * step
    lab = "" if s % 2 == 1 else f"{t:g}"
    c = ws.cell(hr, 5 + s, lab)
    c.fill = fill(BLUE if s % 4 == 0 else "2F6098"); c.font = font(6.9, s % 4 == 0, WHITE); c.alignment = align("center"); c.border = BORDER
ws.row_dimensions[hr].height = 22
rr = hr + 1
for (stage, side), acts in seq.items():
    key_stage = "red" if stage == "红环" else "green"
    total = 0.0; segs = []
    for tag, label, col in acts:
        dur = lookup.get((key_stage, side, tag), lookup.get((key_stage, side, tag.upper())) or 0)
        if dur == 0 and tag == "flip":
            dur = 0.5
        segs.append((label, dur, col)); total += dur
    ws.cell(rr, 1, stage).font = font(9.8, True); ws.cell(rr, 2, side).font = font(9.8, True)
    ws.cell(rr, 3, round(total, 3)).number_format = "0.000"
    ws.cell(rr, 3).font = font(9.6, True, TEAL); ws.cell(rr, 3).alignment = align("center")
    segtxt = " → ".join(f"{lb} {d:.3f}" for lb, d, _ in segs)
    ws.cell(rr, 4, segtxt).font = font(8.6, False, GRAY)
    ws.cell(rr, 4).alignment = align("left")
    for cc in (1, 2, 3, 4):
        ws.cell(rr, cc).border = BORDER
        if cc in (1, 2): ws.cell(rr, cc).alignment = align("left" if cc == 1 else "center")
    t0 = 0.0
    for lb, dur, col in segs:
        t1 = t0 + dur
        # fill overlapping slots
        for s in range(n_slots):
            sl0, sl1 = s * step, (s + 1) * step
            if t1 > sl0 + 1e-9 and t0 < sl1 - 1e-9:
                c = ws.cell(rr, 5 + s); c.fill = fill(col); c.border = Border(left=Side(style="hair", color="FFFFFF"), right=Side(style="hair", color="FFFFFF"), top=Side(style="hair", color="E2E8F0"), bottom=Side(style="hair", color="E2E8F0"))
        # label in first full slot if width >= 2 slots? write text on bar start cell if duration >= 0.75
        if dur >= 0.75:
            s0 = int(t0 / step + 1e-9)
            s1 = max(s0 + 1, int(t1 / step + 1e-9) - 1)
            if s1 > s0:
                # merge would break per-cell coloring? merge across already colored cells is ok for label
                ws.merge_cells(start_row=rr, start_column=5 + s0, end_row=rr, end_column=5 + s1)
                c = ws.cell(rr, 5 + s0, f"{lb} {dur:.2f}s")
                c.font = font(7.8, True, WHITE); c.alignment = align("center")
        t0 = t1
    ws.row_dimensions[rr].height = max(30, est_lines(segtxt, 52) * 12.5 + 6)
    rr += 1
# reset row
ws.cell(rr, 1, "绿环复位（批末）").font = font(9.8, True); ws.cell(rr, 2, "R/L").font = font(9.8, True)
ws.cell(rr, 3, 0.5).number_format = "0.000"; ws.cell(rr, 3).alignment = align("center")
ws.cell(rr, 4, "flip 180°→90°/默认，每批末 1 次（不摊入单件时序，批量摊销）").font = font(8.6, False, GRAY)
for cc in range(1, 5): ws.cell(rr, cc).border = BORDER
for s in range(0, 2):
    ws.cell(rr, 5 + s).fill = fill("C4B5FD")
ws.merge_cells(start_row=rr, start_column=5, end_row=rr, end_column=6)
ws.cell(rr, 5, "reset 0.5s").font = font(7.2, True, "FFFFFF")
ws.cell(rr, 5).alignment = align("center")
ws.row_dimensions[rr].height = 26
rr += 2
# legend & notes
ws.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=4 + n_slots)
c = ws.cell(rr, 1, "颜色图例：pick 蓝 / toClamp 天蓝 / retract 灰 / flip 紫 / pickFlipped 青绿 / place 绿 / park 灰蓝。 读图：每行是一条臂在一个阶段内的动作顺序与计划时长；"
                     "红环计划合计 R 5.776s、L 6.267s；绿环计划合计 R 6.247s、L 6.694s（均含 flip 0.500s）。")
c.font = font(9.0, False, GRAY); c.alignment = align("left"); ws.row_dimensions[rr].height = 34
rr += 2
ws.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=4 + n_slots)
c = ws.cell(rr, 1, "口径说明：红环计划合计 R 5.776s / L 6.267s；绿环计划合计 R 6.247s / L 6.694s（均含 flip 0.500s）。阶段墙钟（红 22.347s / 绿 25.953s，R/L 并发每侧 1 件）大于动作计划时长，因无头浏览器 rAF 每帧最多推进 33ms；本动作甘特图仅用于动作拆解，不用于 UPH 分母。")
c.font = font(9.0, False, GRAY); c.alignment = align("left"); c.fill = fill(LIGHT_GRAY); c.border = BORDER; ws.row_dimensions[rr].height = 36
ws.freeze_panes = "E5"
ws.page_setup.orientation = "landscape"; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
ws.sheet_properties.pageSetUpPr.fitToPage = True

# ===================== Sheet 05 动作拆解 =====================
ws = wb.create_sheet("05_动作拆解"); ws.sheet_view.showGridLines = False
set_widths(ws, [10, 8, 18, 14, 12, 14, 16, 12, 42])
title_block(ws, 9, "动作拆解与安全/节拍参数",
            "PHYS.log 采样：tag / side / stage / dur / len / minClr / frameMaxStep / jMax / planMs；规划时长与路径来自场景物理规划器")
r = 4
rows = [[a["stage"], a["side"], a["tag"], a["dur_ms"], a["len_mm"], a["minClr_mm"] if a["minClr_mm"] is not None else "—",
         a["frameMaxStep"] if a["frameMaxStep"] is not None else "—", a["planMs"] if a["planMs"] is not None else "—", ""] for a in E["action_breakdown"]]
r = table(ws, r, ["阶段", "侧", "动作", "计划时长 (ms)", "路径 (mm)", "最小余量 (mm)", "帧间 step (rad)", "planMs", "备注"], rows,
          [10, 8, 18, 14, 12, 14, 16, 12, 42], base_row_h=18,
          number_formats=[None, None, None, "0", "0", "0.0", "0.00", "0", None])
# charts
chart = BarChart(); chart.type = "col"; chart.style = 10; chart.title = "动作计划时长（ms）"
chart.y_axis.title = "ms"; chart.height = 9; chart.width = 24
row0 = 5
data = Reference(ws, min_col=4, min_row=row0, max_row=row0 + len(E["action_breakdown"]))
cats = Reference(ws, min_col=3, min_row=row0 + 1, max_row=row0 + len(E["action_breakdown"]))
chart.add_data(data, titles_from_data=True); chart.set_categories(cats)
ws.add_chart(chart, "A" + str(r + 2))
r2 = r + 22
r2 = section(ws, r2, 9, "安全与物理约束（场景参数/测试实测）")
rows = [
    ["关节位移硬限", "J1 3.25 rad / J2,J3 2.6 / J4,J5 2.0 / J6 1.5", "约 186° / 149° / 115° / 86°；全量测试 J1 余量通过"],
    ["关节角速度限制", "≤ 1.5 rad/s", "加权 IK + 逐段时长；帧间最大 0.05 rad（2.9°）；上限 0.035~0.05"],
    ["安全通道最小余量", "≥ 99.2 mm（红环）；≥ 227.2 mm（绿环）", "每件动作开始时规划一次完整通道（req=1,n=1）；飞行件 0"],
    ["桌面/碰撞约束", "台面 z=0；最小余量 3.0 mm；禁止穿桌/瞬移", "场景规划器逐段检查；真机需用 Thor 安全逻辑与包络复核"],
    ["运动速度", "1–1000 mm/s（场景口径）", "真机需按控制器/工件约束复核；翻转速度 0→180°/500ms"],
    ["安全边界", "real_send=False；真机须经 8793 授权 → Thor", "当前场景只做运动学；不可宣称真机控制/力矩/动力学"],
]
table(ws, r2, ["约束项", "限值/要求", "验证/说明"], rows, [18, 52, 70], base_row_h=24)

# ===================== Sheet 06 节点与接口 =====================
ws = wb.create_sheet("06_节点与接口"); ws.sheet_view.showGridLines = False
set_widths(ws, [16, 36, 42, 12, 48])
title_block(ws, 5, "状态空间已启用节点与核心接口",
            "状态空间 97 节点 / 251 连线 / 9 启用 hook；本轮新增并启用 VEH.5.522 总调度、VEH.5.271 动作执行器")
r = 4
r = section(ws, r, 5, "一、已启用 hook 节点（9 个）")
rows = []
roles = {
    "VEH.5.252": "YOLO 目标检测，输出 3D bbox/位姿", "VEH.5.501": "场景/AR/仿真数据源", "VEH.5.435": "流形引擎（度量/势场/约束）",
    "VEH.5.270": "精准放置（SE(3)+yaw）", "VEH.5.267": "运动规划/IK", "VEH.5.271": "动作执行器（本轮新增，hook Three.js 场景）",
    "VEH.5.261": "测地线规划引导", "VEH.5.268": "自动翻转 SK13（/space/skill/flip）", "VEH.5.522": "总调度 Orchestrator（本轮新增）",
}
for n in E["state_space"]["enabled_nodes"]:
    rows.append([n["id"], n["name"], n["service"], n["method"], roles.get(n["id"], "")])
r = table(ws, r, ["节点", "名称", "hook 服务", "方法", "作用/备注"], rows, [16, 36, 42, 12, 48], base_row_h=22)
r += 1
r = section(ws, r, 5, "二、核心服务接口")
apis = [
    ["GET", "/space/state-space/nodes.json", "画布节点/连线/hook 状态", "—", "前端画布/验收"],
    ["POST", "/space/state-space/hook", "{node_id, service, method, note}", "—", "启用 522/271 hook"],
    ["POST", "/space/skill/orchestrate", "{task:auto|vision|red|green, limit, wait, timeout}", "running/run/stages", "总调度（VEH.5.522）"],
    ["GET", "/space/skill/orchestrate", "—", "状态/阶段结果", "hook 安全状态/页面轮询"],
    ["GET", "/space/skill/orchestrate/last.json", "—", "最近一次调度完整记录", "追溯/报告"],
    ["POST", "/space/skill/exec", "{op:joint|tcp|action, side, q_deg/xyz, dur_ms, action, limit, wait}", "queued/result", "动作执行器（VEH.5.271）"],
    ["GET", "/space/skill/exec", "—", "连接/姿态/队列/历史", "hook 安全状态/监控"],
    ["GET", "/space/tray/scene/cmd.json?since=N", "—", "下一 pending 指令或 null", "场景页 80ms 轮询"],
    ["POST", "/space/tray/scene/cmd_ack", "{id,status,ok,result,err}", "—", "场景页回传 running/done/error"],
    ["POST", "/space/tray/scene/arm_state", "{ts,action,busy,R:{q,tcp},L:{q,tcp}}", "—", "场景页 250ms 状态上报"],
    ["GET", "/space/tray/scene/arm_state.json", "—", "状态 + 指令队列快照", "监控/调试"],
    ["GET", "/space/tray/scene/corridor.json?flow=feed&ring=red|green", "—", "安全通道/引力坑/路径", "安全通道显示/规划"],
    ["POST", "/space/plan/task_plan / task_ik", "本轮计划与 IK 输入", "轨迹/IK/节拍", "视觉引导/上料链路"],
    ["POST", "/space/skill/flip", "SK13 翻转契约（real_send=False）", "翻转结果", "VEH.5.268"],
]
r = table(ws, r, ["方法", "路径", "请求要点", "响应要点", "用途/消费者"], apis, [10, 46, 48, 34, 36], base_row_h=22)
r += 1
r = section(ws, r, 5, "三、完备性矩阵（对仿真闭环 vs 真实产线）")
comp = [
    ["视觉引导/检测", "252 + 场景 runVision", "完成（仿真）", "缺真实相机采集驱动/在线标定；YOLO 3016ms 未加速"],
    ["规划引导", "261 + /space/plan", "完成（仿真）", "需按真实标定/来料偏差重标；缺多配方"],
    ["运动规划/IK", "267 + /space/plan/ik", "完成（仿真）", "缺 Thor 插补/动力学/实时避碰"],
    ["翻转 SK13", "268 /space/skill/flip", "完成契约（仿真）", "缺驱动器电流/抱闸反馈、故障诊断"],
    ["精准放置", "270 /space/skill/precision", "完成（仿真）", "缺真空压力闭环/力控/NG 判定闭环"],
    ["总调度", "522 /space/skill/orchestrate", "本轮实现并启用", "缺多批次/配方/优先级/失败重试/OEE"],
    ["动作执行器", "271 /space/skill/exec", "本轮实现并启用", "缺 Thor 适配层/安全联锁/硬限/授权校验"],
    ["安全/权限/审计/NG", "—", "未完备", "急停/门/气压硬链、8793 授权、审计、NG 废料盘分流"],
]
r = table(ws, r, ["能力", "现有节点/服务", "状态", "缺口"], comp, [18, 42, 30, 72], base_row_h=22)

# ===================== Sheet 07 口径与来源 =====================
ws = wb.create_sheet("07_口径与来源"); ws.sheet_view.showGridLines = False
set_widths(ws, [26, 46, 86])
title_block(ws, 3, "口径、数据来源与复现方法",
            "本工作簿所有数字可追溯到本机 8888 服务/浏览器场景页实测与 evidence.json；真机/Thor 相关参数未实测，不得宣称")
r = 4
r = section(ws, r, 3, "一、测量口径")
meta = [
    ["生成时间", E["generated_at"], "本机 CST"],
    ["自动调度运行", f"{E['orchestrator'].get('started_at')} → {E['orchestrator'].get('finished_at')}", f"run_id={E['orchestrator'].get('run_id')}；task=auto, limit=1；耗时 {E['orchestrator'].get('ms')} ms"],
    ["阶段口径", "阶段墙钟 = orchestrator stage 的 ms/1000", "vision 6.708s / red 22.347s / green 25.953s；每阶段两臂并发、每侧各 1 件"],
    ["UPH 公式（批）", "单件 = ((N/4)×红阶段 + (N/4)×绿阶段 + 视觉) / N", "UPH = 3600 / 单件；红绿各半；两臂并行；批内 1 次视觉"],
    ["稳态渐近", "单件 = (红阶段 + 绿阶段)/4", "公式 (22.3465+25.9528)/4 = 12.0748s → 298.1 件/时；不含换盘/复位/NG"],
    ["设计基线", "300 件/时 = 12.0s/件", "目标值，不是当前实测达成值；当前稳态 298.1，距目标 0.075s/件"],
    ["动作计划时长", "PHYS.log 的 dur（ms）", "不含页面轮询/墙钟等待；因无头浏览器 rAF 每帧最多推进 33ms 导致墙钟大于计划时长；不用于 UPH 分母"],
    ["视觉耗时", "浏览器 __VISION_LAST / __PLAN_LAST", "模型 3016ms（2帧）；服务 4132ms；页面 4262ms；plan 3.9ms；ik 2036ms；box 19（R7/L11）"],
    ["实时驱动", "executor 实测 joint 指令", "R 臂 q_deg [-15,25,-115,-125,75,-5]，dur 300ms；往返 480.6ms；TCP 276.19,79.87,109.85 → 349.53,113.71,121.53"],
]
r = table(ws, r, ["项目", "值/口径", "说明"], meta, [26, 46, 86], base_row_h=24)
r += 1
r = section(ws, r, 3, "二、数据/文件来源")
src = [
    ["evidence.json", "docs/6-开阳-工程落地/state_space_system_design_20261217/evidence.json", "本工作簿/Word/PPT 生成的测量与几何真源快照"],
    ["orchestrator last", "zmax_data/state_space_orchestrator_last.json", "auto/limit=1 阶段结果、命令 ID、耗时"],
    ["state_space_hooks", "zmax_data/state_space_hooks.json", "9 个已启用 hook 持久化"],
    ["scene.json", "/space/tray/scene/scene.json", "工作区、相机环、翻转电机、桌子/盘/模块几何"],
    ["camring / topcam", "tools/space_camring_page.py / space_topcam_page.py", "φ200 安装环、前视相机安装/视角规格"],
    ["场景页调试句柄", "window.__VISION_LAST / __PLAN_LAST / __PHYS.log", "YOLO、规划/IK、动作计划时长采样来源"],
    ["生成脚本", "tools/build_state_space_design_*.py", "build_state_space_design_docs.py 系列；图 fig_*.png"],
]
r = table(ws, r, ["来源", "位置", "说明"], src, [26, 46, 86], base_row_h=24)
r += 1
r = section(ws, r, 3, "三、限制与未验证项（必须保留）")
lim = [
    ["真机 Thor", "未接入/未实测", "伺服周期、协议、IO 点数、SDK 版本待 Thor 手册/现场确认；本方案给出的接口/IO 为设计需求"],
    ["真实相机/标定", "未接入/未实测", "环视前/后、前视、顶视/腕部型号与接口待现场确认；标定真源 calib.json → zmax_params.py"],
    ["安全联锁", "未实测", "急停/安全门/气压硬链、8793 授权、真机限位/抱闸需 P1 联调；当前 real_send=False"],
    ["仿真口径", "运动学仿真", "Three.js 仅 FK/IK/插值/安全通道与工序演示，非伺服/动力学；无头会话 rAF 节流导致墙钟偏保守"],
    ["NG/废料盘", "未实现", "前黄桌不满方盘作废料盘；调度层 NG 分支/追溯为 P3 开发项"],
]
r = table(ws, r, ["限制项", "状态", "说明"], lim, [26, 46, 86], base_row_h=24)
r += 1
r = section(ws, r, 3, "四、复现命令（GET 可直接执行；POST 属动作，请在场景页打开且 limit=1）")
cmds = [
    "curl -s http://127.0.0.1:8888/space/state-space/nodes.json | python3 -m json.tool | head -30",
    "curl -s http://127.0.0.1:8888/space/skill/orchestrate",
    "curl -s http://127.0.0.1:8888/space/skill/exec",
    "curl -s http://127.0.0.1:8888/space/skill/orchestrate/last.json",
    "curl -s -X POST http://127.0.0.1:8888/space/skill/orchestrate -H 'Content-Type: application/json' -d '{\"task\":\"auto\",\"limit\":1,\"wait\":true,\"timeout\":180}'",
    "curl -s -X POST http://127.0.0.1:8888/space/skill/exec -H 'Content-Type: application/json' -d '{\"op\":\"joint\",\"side\":\"R\",\"q_deg\":[0,0,0,0,0,0],\"dur_ms\":300,\"wait\":true}'",
]
for c in cmds:
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    cell = ws.cell(r, 1, c); cell.font = Font(name="DejaVu Sans Mono", size=8.6, color="1F2937"); cell.alignment = align("left"); cell.fill = fill("F8FAFC"); cell.border = BORDER
    ws.row_dimensions[r].height = 22
    r += 1

# common print/page setup for all sheets
for s in wb.worksheets:
    s.page_setup.orientation = "landscape" if s.title.startswith(("03_", "04_")) else "portrait"
    s.page_setup.fitToWidth = 1; s.page_setup.fitToHeight = 0
    if s.title.startswith("00_"):
        s.page_setup.fitToHeight = 1
    s.sheet_properties.pageSetUpPr.fitToPage = True
    s.print_options.horizontalCentered = False
    s.page_margins.left = s.page_margins.right = 0.3
    s.page_margins.top = s.page_margins.bottom = 0.4
    s.oddFooter.center.text = "Z-MAX · UPH 节拍与甘特图 V1.0 · 2026-12-17 · &A · 第 &P / &N 页"
    s.oddFooter.center.size = 8
    s.oddFooter.center.color = "64748B"

wb.save(OUT)
print("saved", OUT)

# -*- coding: utf-8 -*-
"""生成《Z-MAX 状态空间工位系统工程设计方案 V1.0》Word 文档。"""
import json
import os
from docx import Document
from docx.shared import Mm, Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, "docs", "6-开阳-工程落地", "state_space_system_design_20261217")
E = json.load(open(os.path.join(OUTDIR, "evidence.json"), encoding="utf-8"))
OUT = os.path.join(OUTDIR, "Z-MAX_状态空间工位系统工程设计方案_V1.0_20261217.docx")
FONT = "Noto Sans CJK SC"
BLUE = "1F4E79"
DARK = "0B2545"

doc = Document()
sec = doc.sections[0]
sec.page_width = Mm(210); sec.page_height = Mm(297)
sec.left_margin = Mm(20); sec.right_margin = Mm(20)
sec.top_margin = Mm(18); sec.bottom_margin = Mm(18)

# base style
st = doc.styles["Normal"]
st.font.name = FONT; st.font.size = Pt(10)
st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
st.paragraph_format.line_spacing = 1.35
st.paragraph_format.space_after = Pt(4)

def set_run_font(run, size=10, bold=False, color=None, name=FONT):
    run.font.name = name; run.font.size = Pt(size); run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    r = run._element
    rPr = r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts"); rPr.append(rFonts)
    rFonts.set(qn("w:eastAsia"), name)
    rFonts.set(qn("w:ascii"), name); rFonts.set(qn("w:hAnsi"), name)

def para(text="", size=10, bold=False, color=None, align=None, space_after=4, indent=None):
    p = doc.add_paragraph()
    if align is not None: p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    if indent is not None: p.paragraph_format.first_line_indent = Pt(indent)
    if text:
        r = p.add_run(text); set_run_font(r, size, bold, color)
    return p

def h(text, level=1):
    sizes = {0: 22, 1: 15, 2: 12, 3: 10.8}
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if level <= 1 else 8)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text); set_run_font(r, sizes.get(level, 11), True, BLUE if level > 0 else DARK)
    # outline level for navigation
    pPr = p._p.get_or_add_pPr()
    ol = OxmlElement("w:outlineLvl"); ol.set(qn("w:val"), str(max(0, level - 1))); pPr.append(ol)
    return p

def bullet(text, size=10):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(text); set_run_font(r, size)
    return p

def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), fill)
    tcPr.append(shd)

def cell_text(cell, text, size=9, bold=False, color=None, align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ""
    p = cell.paragraphs[0]; p.alignment = align
    p.paragraph_format.space_after = Pt(1); p.paragraph_format.line_spacing = 1.15
    r = p.add_run(str(text)); set_run_font(r, size, bold, color)

def table(headers, rows, widths=None, font_size=8.8, header_fill=BLUE):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, hd in enumerate(headers):
        c = t.rows[0].cells[i]; shade(c, header_fill); cell_text(c, hd, font_size, True, "FFFFFF")
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cell_text(cells[i], val, font_size)
            if i == 0:
                pass
    if widths:
        for r_ in t.rows:
            for i, w in enumerate(widths):
                r_.cells[i].width = Mm(w)
    # header repeat / don't split rows
    trPr = t.rows[0]._tr.get_or_add_trPr()
    th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); trPr.append(th)
    for row in t.rows:
        trPr = row._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit"); cs.set(qn("w:val"), "true"); trPr.append(cs)
    # keep table rows with next (reduce orphan)
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = True
    p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(2)
    return t

def fig(path, width_mm, caption):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(path, width=Mm(width_mm))
    cp = doc.add_paragraph(); cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cp.add_run(caption); set_run_font(r, 8.5, False, "64748B")

def code(text):
    for line in text.split("\n"):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.12
        p.paragraph_format.left_indent = Pt(8)
        r = p.add_run(line); set_run_font(r, 8.2, False, "1F2937", "DejaVu Sans Mono")
    doc.add_paragraph().paragraph_format.space_after = Pt(2)

def footer_pagenum():
    footer = sec.footer
    p = footer.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Z-MAX · 状态空间工位系统工程设计方案 V1.0   |   第 "); set_run_font(r, 8, False, "64748B")
    fld = OxmlElement("w:fldSimple"); fld.set(qn("w:instr"), "PAGE")
    rr = OxmlElement("w:r"); tt = OxmlElement("w:t"); tt.text = "1"; rr.append(tt); fld.append(rr)
    p._p.append(fld)
    r2 = p.add_run(" 页"); set_run_font(r2, 8, False, "64748B")
footer_pagenum()

# ================= 封面 =================
for _ in range(4):
    doc.add_paragraph()
para("Z-MAX 状态空间工位", 26, True, DARK, WD_ALIGN_PARAGRAPH.CENTER, 20)
para("系统设计方案", 30, True, DARK, WD_ALIGN_PARAGRAPH.CENTER, 12)
para("感知 · 规划 · 调度 · 执行一体化 / 传感器与执行器布置 / 软件接口 / UPH 开发基线", 12, False, "475569", WD_ALIGN_PARAGRAPH.CENTER, 30)
para("版本：V1.0        日期：2026-12-17        性质：内部技术方案", 10.5, False, "334155", WD_ALIGN_PARAGRAPH.CENTER, 6)
para("适用范围：Z-MAX 摆盘/上料工位（550C 工控机 + 浏览器 Three.js 场景 + Thor 控制器）", 10, False, "334155", WD_ALIGN_PARAGRAPH.CENTER, 30)
table(["项目", "内容"], [
    ["设计对象", "状态空间整体工程（/space/state-space）与摆盘/上料工位"],
    ["核心交付", "系统架构、VEH.5.522 总调度、VEH.5.271 动作执行器、传感器/执行器布置、软件接口、UPH 基线"],
    ["验证方式", "8888 服务接口实测 + Three.js 场景自动调度实测；真机 Thor/相机接口为待验证项"],
    ["配套交付", "同名 PPT 汇报稿、UPH 节拍与甘特图 Excel、evidence.json、图件"],
], widths=[38, 126], font_size=9.2)
doc.add_page_break()

# ================= 修订记录 / 摘要 =================
h("修订记录", 1)
table(["版本", "日期", "修订内容", "编制/验证"], [
    ["V1.0", "2026-12-17", "初版：评估节点完备性；新增并启用 VEH.5.522 总调度与 VEH.5.271 动作执行器（hook Three.js 场景）；完成传感器/执行器布置、软件接口、Thor 控制器设计与 UPH 基线；实测自动循环 55.007s/4 件。", "本机系统实测（8888 服务 + Three.js 场景页）"],
], widths=[18, 24, 102, 26], font_size=8.8)

h("摘要与设计结论", 1)
para("本方案针对 Z-MAX 状态空间工位当前“节点是否完备、如何自动调度、状态空间指令如何实时驱动场景左右臂”三个问题，给出系统设计与可复核实测结果。", 10.2)
bullets = [
 "节点完备性：状态空间画布现有 97 个节点、251 条连线；本轮前仅启用 7 个 hook，覆盖视觉/规划/翻转/放置/场景/流形，但缺少“总调度”和“动作执行器”。本轮新增并启用 VEH.5.522（/space/skill/orchestrate）与 VEH.5.271（/space/skill/exec），当前启用 9 个节点。对仿真闭环已可自动完成“视觉引导 → 红环上料 → 绿环上料翻面”，不再依赖人工点击 ①②⑦ 按钮（POST /space/skill/orchestrate；状态空间页提供“▶ 自动调度”按钮）。",
 "自动调度实测：2026-12-17 22:52:56–22:53:51 执行 auto/limit=1，各阶段均成功：视觉引导 6.708s（YOLO 检出 19 个 3D box，R 7/L 11；模型耗时 3016ms，规划 3.9ms，IK 2036ms）、红环上料 22.347s（R 1/1、L 1/1）、绿环上料翻面 25.953s（R 1/1、L 1/1，含 0→180° 翻转 500ms）。总 55.007s / 4 件。",
 "实时驱动实测：VEH.5.271 经 /space/tray/scene/cmd.json 指令通道直驱场景关节；R 臂目标 q_deg [-15,25,-115,-125,75,-5]、dur_ms=300 的一次 joint 指令往返 480.6ms，TCP 由 [276.19,79.87,109.85] 变到 [349.53,113.71,121.53]，随后可回原姿态。页面指令轮询 80ms、状态上报 250ms，不经预录关键帧；real_send=False（不下发真机）。",
 "UPH 基线：以本轮自动调度实测墙钟为基线，单循环 4 件 / 55.007s = 13.752s/件 → 261.8 件/时；按 12 件混批摊销一次视觉 → 284.9 件/时；24 件批 → 291.4 件/时；稳态渐近 298.1 件/时。建议当前开发基线 UPH = 300 件/小时（12.0s/件），与实测差距来自视觉每循环重复执行（6.7s/循环）与翻面/放置路径；改进路径见第 8 章。",
 "完备性结论：对“仿真自动闭环”已完备并实测；对“真实产线”尚不完备，主要缺口为 Thor 控制器适配、真实相机/标定在线管理、安全联锁与授权闭环、异常/NG 分流与批次配方管理，详见 2.3 节与第 10 章。",
]
for b in bullets: bullet(b, 9.8)

# ================= 1 目标与范围 =================
h("1 设计目标与范围", 1)
h("1.1 设计目标", 2)
for b in [
 "实现状态空间驱动的自动调度：由总调度节点按工序自动编排视觉引导、红环上料、绿环上料翻面，不依赖人工逐按钮点击。",
 "建立状态空间到 Three.js 场景的执行通道：状态空间发出的关节角、TCP、工序动作指令能实时驱动左右臂与翻转机构，并回传姿态/状态。",
 "形成可实施的传感器与执行器布置：覆盖环视前/后相机、前视相机、顶视/腕部相机、双臂、真空吸盘、两台翻转机构及其安装几何、通讯与安全边界。",
 "完成基于 Thor 控制器的控制层设计：明确工控机与 Thor 的职责分工、命令/反馈接口、安全联锁与待确认项。",
 "给出由实际统计节拍推导的 UPH 开发基线，并形成 Word、PPT、Excel（含甘特图）交付物。",
]: bullet(b)

h("1.2 范围与边界", 2)
para("本方案覆盖工位级系统架构、软件接口、硬件布置和控制分工。Three.js 页面用于运动学级仿真验证（URDF FK/IK、关节插值、安全通道与工序动作），不是伺服/动力学真机控制器；真实运动必须经 8793 授权入口由 Thor 控制器执行。文中所有“实测”数字均来自 2026-12-17 本机 8888 服务与浏览器场景页真实运行；未实测项明确标注“待真机/待确认”，不代填参数。", 10)

# ================= 2 现状评估 =================
h("2 现状评估与节点完备性", 1)
h("2.1 状态空间画布与已启用 hook", 2)
ss = E["state_space"]
para(f"状态空间画布共 {ss['n_nodes']} 个节点、{ss['n_links']} 条连线；默认挂起，本轮实测启用 {ss['enabled']} 个节点（其余 {ss['suspended']} 个挂起）。已启用节点如下：", 10)
rows = []
for n in ss["enabled_nodes"]:
    role = {
        "VEH.5.252": "YOLO 目标检测，输出 3D bbox/位姿",
        "VEH.5.501": "场景/AR/仿真数据源",
        "VEH.5.435": "流形引擎（度量/势场/约束）",
        "VEH.5.270": "精准放置（SE(3)+yaw）",
        "VEH.5.267": "运动规划/IK",
        "VEH.5.271": "动作执行器（本轮新增，hook Three.js 场景）",
        "VEH.5.261": "测地线规划引导",
        "VEH.5.268": "自动翻转 SK13（/space/skill/flip）",
        "VEH.5.522": "总调度 Orchestrator（本轮新增）",
    }.get(n["id"], "")
    rows.append([n["id"], n["name"], n["service"], n["method"], role])
table(["节点", "名称", "hook 服务", "方法", "作用/备注"], rows, widths=[19, 42, 45, 13, 51], font_size=8.2)

h("2.2 新增节点设计与接口", 2)
para("（1）VEH.5.522 总调度（/space/skill/orchestrate）", 10.2, True)
for b in [
 "GET /space/skill/orchestrate：返回状态（hook 安全，无副作用），供状态空间 hook/run_hooked 调用。",
 "POST /space/skill/orchestrate：body {task: auto|cycle|vision|red|green, limit:1, wait:false, timeout:180}；auto/cycle 顺序执行 vision → load_red → load_green；同一时刻只允许一个调度运行；limit=1 用于冒烟（每侧 1 件），limit=0 表示全量。",
 "执行结果：逐阶段记录 cmd_id、耗时、done/total、状态；写入 zmax_data/state_space_orchestrator_last.json，并提供 GET /space/skill/orchestrate/last.json。",
 "调用链：522 → 271 动作执行器 → /space/tray/scene 指令通道 → 场景页执行（视觉/上料/翻面）；状态空间页提供“▶ 自动调度”按钮（调用同一接口，默认 limit=1）。",
]: bullet(b)
para("（2）VEH.5.271 动作执行器（/space/skill/exec）", 10.2, True)
for b in [
 "GET /space/skill/exec：返回场景连接状态、页面最近上报姿态、指令队列/历史；hook 安全。",
 "POST /space/skill/exec：支持三类指令：op=joint（side R/L，q[6] 弧度或 q_deg[6]，dur_ms 默认 120）；op=tcp（side、xyz 世界坐标 mm、dur_ms 默认 200，经 IK 后插值驱动）；op=action（vision / load_red / load_green / stop / reset，可带 limit、wait、timeout）。",
 "joint/tcp 为实时直驱：写入场景 ARMS[side].q，rAF 插值，不经过预录关键帧；同侧 pending 的旧 joint 指令会被替换，避免队列积压。",
 "real_send=False：只驱动浏览器 Three.js 场景，不下发真机；真机路径由 8793 授权入口 → Thor 控制器执行。",
]: bullet(b)

h("2.3 节点完备性评估", 2)
para("结论：当前节点对“仿真自动闭环”已完备，对“真实产线交付”不完备。逐项评估如下：", 9.8)
comp = [
 ["视觉引导/检测", "252（/space/model/yolo）+ 场景 runVision", "已完成（仿真）", "缺真实相机采集驱动、在线标定/曝光控制；YOLO 3016ms 需加速/批处理"],
 ["规划引导", "261（/space/plan）+ task_plan", "已完成（仿真）", "需按真实标定与来料偏差重新标定；缺多品种配方"],
 ["运动规划/IK", "267（/space/plan/ik）+ 安全通道", "已完成（仿真）", "真机需 Thor 插补/速度规划、动力学与实时避碰核验"],
 ["自动翻转 SK13", "268（/space/skill/flip）", "已完成契约（仿真）", "缺真实驱动器电流/力矩/抱闸反馈与故障诊断"],
 ["精准放置", "270（/space/skill/precision）", "已完成（仿真）", "缺真空压力闭环、力控/柔性贴合、NG 判定闭环"],
 ["总调度", "522（/space/skill/orchestrate）", "本轮已实现并启用", "缺多批次/配方、优先级、失败重试策略、OEE/统计上报"],
 ["动作执行器", "271（/space/skill/exec）", "本轮已实现并启用", "缺 Thor 控制器适配层、安全联锁、硬限与授权校验"],
 ["场景数据源", "501（/space/tray/scene）", "已启用", "需接入真实传感器同步与帧龄管理"],
 ["流形/约束引擎", "435（/space/manifold）", "已启用", "需生产级稳定性与权限治理"],
 ["安全/权限/审计", "—", "未完备", "急停/门/气压联锁、8793 授权、操作审计、报警管理需作为独立子系统"],
 ["NG 分流/废料盘", "—", "未实现", "前黄桌不满方盘作废料盘，需调度层加 NG 分支与追溯"],
]
table(["能力", "现有节点/服务", "状态", "缺口"], comp, widths=[24, 42, 30, 74], font_size=8.2)

# ================= 3 总体架构 =================
h("3 总体架构设计", 1)
h("3.1 架构原则", 2)
for b in [
 "分层解耦：感知、规划/状态空间、调度、执行、控制五层职责分离；上层只给意图与条件，执行由执行器/控制层收口，可行域逐层收窄。",
 "数据共享：进程内记忆总线按节点 ID 保存最新输入/输出与时间戳；跨进程/硬件接口显式标注 transport，不把回放/仿真说成真机。",
 "安全独立：急停、门禁、气压等安全链硬连 Thor/安全继电器，不依赖 550C 应用层；浏览器与状态空间不直接驱动真机。",
 "仿真先行、同契约：Three.js 场景按同一套关节/TCP/工序契约验证，真机接入替换执行后端而不改上层调度接口。",
]: bullet(b)
fig(os.path.join(OUTDIR, "figures", "fig_system_arch.png"), 162, "图 1  系统总体架构（感知—规划—调度—执行—控制）")
para("架构说明：550C 工控机运行 8888 space_server，承载视觉/规划/状态空间/调度/执行器/HMI；浏览器打开 /space/tray/scene 作为可视化与仿真端点；真实设备由 Thor 控制器承担伺服与安全 I/O。当前 VEH.5.271 的执行后端是 Three.js 场景通道，Thor 适配器为下一阶段设计项。", 9.5)

h("3.2 部署拓扑与节点分工", 2)
topo = [
 ["550C 工控机（主节点）", "8888 space_server、状态空间 97 节点/记忆总线、规划/技能/总调度/执行器、HMI/日志", "局域网 127.0.0.1/10.163.146.76:8888", "无鉴权，仅局域网/本机使用，禁止映射公网"],
 ["浏览器 / HMI 显示端", "Three.js 场景页（/space/tray/scene）、/space/tray/hmi 控制面板、录制/导出", "HTTP/JSON 80ms 轮询 cmd.json，250ms 上报 arm_state", "当前仅影响浏览器内场景；不直接控制真机"],
 ["Thor 控制器（设备控制层）", "6 轴×2 伺服插补、翻转电机驱动/IO、真空/夹爪 I/O、同步与安全处理", "设计：以太网 TCP/JSON 或 SDK + EtherCAT 现场总线；具体协议/周期待控制器手册确认", "安全链：急停/门/气压硬连安全继电器/Thor"],
 ["相机（感知输入）", "环视前/后、前视、顶视×3、腕部×2", "设计：USB/GigE 到 550C 或边缘节点；当前仿真用场景离屏渲染", "相机型号/接口/标定参数待现场确认"],
 ["Orin / 边缘 AI（可选）", "可选的推理卸载/采集/遥测桥", "局域网/ROS 域 0（现有系统能力）", "只读遥测；不装包/不改写控制"],
 ["8793 授权网关", "真机动作授权、闸门、状态回读", "局域网 HTTP", "真机执行必须经此授权；本方案 real_send=False"],
]
table(["节点", "职责", "接口/部署", "边界与说明"], topo, widths=[27, 57, 48, 38], font_size=8.0)

h("3.3 数据流与实时性预算", 2)
para("一次自动工序的数据流：相机帧/场景渲染 → YOLO 3D 位姿（VEH.5.252）→ 任务规划/IK（VEH.5.261/267）→ 总调度 522 编排 → 执行器 271 发指令 → 场景指令通道 → 左右臂/翻转动作 → arm_state 回传 → 记忆总线/HMI。实测耗时见下表；规划/视觉是关键路径。", 9.6)
rt = [
 ["YOLO 3D 位姿推理", "252 / scene yolo_vision", "模型 3016ms（2 帧）；服务 4132ms；页面 4262ms；8 个 2D/3D 框共 19 个 3D box", "每循环 1 次；需加速/批处理"],
 ["任务规划", "task_plan", "3.9ms", "非瓶颈"],
 ["IK 解算", "task_ik", "2036ms", "可与规划流水线并行"],
 ["视觉引导总阶段", "522 vision", "6708ms（含 2300ms 扫描动画、YOLO、规划、IK 重叠）", "实测自动调度阶段值"],
 ["红环上料阶段", "522 red / 271 load_red", "22347ms（每侧 1 件并发，R1/L1）", "含轨迹规划+动作+退避"],
 ["绿环上料翻面阶段", "522 green / 271 load_green", "25953ms（每侧 1 件并发，含翻转 500ms）", "含翻转 0→180° 与复位"],
 ["动作执行器直驱往返", "271 joint / cmd_ack", "dur_ms=300 → 实测 480.6ms（含 80ms 轮询与 ACK）", "页面状态上报 250ms"],
]
table(["环节", "服务/节点", "实测值", "口径/备注"], rt, widths=[30, 42, 62, 36], font_size=8.2)

# ================= 4 传感器 =================
h("4 传感器布置设计", 1)
h("4.1 坐标系与工作区", 2)
wg = E["scene_geometry"]["work_area"] or {}
para(f"坐标口径：工位世界坐标单位 mm，台面 z=0；工作区 x∈{wg.get('x')}、y∈{wg.get('y')}，尺寸 {wg.get('size')} mm。右臂基座 R(0,0,0)，左臂基座 L(0,500,0)。后灰桌 x∈[-960,-360]（来料方盘），前黄桌 x∈[350,950]（tray 落料）；黑车 x∈[-300,300]、y∈[-150,650]；四周填充板顶面 z=0 与桌面齐平。", 9.6)
fig(os.path.join(OUTDIR, "figures", "fig_sensor_layout.png"), 165, "图 2  传感器与执行器布置（俯视，尺寸取自 scene.json / camring / topcam / flip_motors 真源）")

h("4.2 相机布置与参数", 2)
cr = E["scene_geometry"]["cam_ring"]
para("环视相机支撑：顶视相机立柱 φ140×328 上方安装 φ200 环（OD200/ID168/带宽16/厚14，z=433..447），环 +X 前、−X 后各装 1 只 90×25×25 相机，俯角 35°，FOV 87°×58°，底座 34×44×10；两侧 22×4×L118 钢条从立柱抱箍 φ146（z=306..326，y=±74）斜上到环底（y=±88），抱箍每侧 2×M5、环顶每侧 2×M5。", 9.5)
cam_rows = [
 ["环视前 camFront", "φ200 环 +X 侧，中心 (+86, 0, 453) mm", "朝 +X，俯 35°；90×25×25；FOV 87°×58°", "前黄桌 tray 区域、翻转机构前方、落槽前复检", "仿真：场景页面；实机接口待确认"],
 ["环视后 camBack", "φ200 环 −X 侧，中心 (−86, 0, 453) mm", "朝 −X，俯 35°；90×25×25；FOV 87°×58°", "后灰桌来料方盘、红/绿拉环识别与定位", "仿真：场景页面；实机接口待确认"],
 ["前视相机", "顶视立柱 (0,250) +X 边缘，中心 x=+57.5 mm；z 约 346mm（按 328+6+12.5 估算）", "朝 +X，俯 35°；FOV 87°×58°（HMI 演示视角取 48°）", "前视工位全局、上料/翻转过程观察、HMI ② 前视", "场景前视取景已用；实体安装/标定待确认"],
 ["顶视全局相机 ×3", "TOPCAM / TOPCAM2 / CART3.cam（场景真源；安装于立柱/车边缘）", "全局俯视；具体偏置以 scene.json 为准", "全局定位/全局状态监视", "仿真场景已有；实机型号/同步待确认"],
 ["腕部相机 ×2", "左右腕部（场景 ?cam=wristL / wristR）", "近距取景；具体型号/分辨率待确认", "抓取/放置/翻转后的近距对位与复检", "仿真视图已有；实机待接入"],
]
table(["相机", "安装位置", "朝向与参数", "用途", "当前状态"], cam_rows, widths=[24, 47, 40, 38, 34], font_size=7.9)
para("布置要点：（1）环视前/后相机装在顶视柱的 φ200 安装环上，z=453mm，高于桌面并安装于柱顶外侧，前后对称；其视场覆盖前 tray 与后灰桌来料区，避免机械臂遮挡的关键是拍照时机安排在抓取前/放置前的静止位。（2）前视相机装在立柱 +X 边缘，镜头面越出柱边，减少柱体遮挡；用于上料与翻转过程的侧前方观察。（3）顶部/全局相机与腕部相机作为补充，分别承担全局登记和末端对位复核；具体安装偏置与型号在实机集成时按标定文件固化。", 9.4)

h("4.3 标定、同步与数据质量", 2)
for b in [
 "坐标系标定：固定相机（环视前/后、前视、顶视）标外参与工作平面 z=0；腕部相机做手眼标定；标定结果进入统一参数真源（calib.json → zmax_params.py），场景/规划只读同一份参数。",
 "拍照时机：按调度节点在抓取前/翻转前/放置前触发，带时间戳与帧龄上报；超过新鲜度阈值（建议 300ms，按现场实测调整）不得用于闭环。",
 "质量判据：YOLO 需输出类别/3D box/置信度/槽位；标定复投影误差、槽位匹配率、漏检率作为验收指标；当前实测 19 个 3D box、conf 均值 0.861、R 7 / L 11，属仿真结果。",
]: bullet(b, 9.6)

# ================= 5 执行器 =================
h("5 执行器布置与 Thor 控制器设计", 1)
h("5.1 双臂与末端执行器", 2)
arm_rows = [
 ["机械臂 ×2", "六轴，基座 R(0,0,0)、L(0,500,0)；URDF FK/IK 口径", "左右各 6 关节；轨迹限制见场景物理参数", "VEH.5.267 / 271 → Thor 伺服"],
 ["末端真空吸盘", "Festo OVEH 107.3×50×49.6 (415g) + VAS-15 ⌀15 L20 8.5N；吸嘴端面距 TCP 81.6mm", "抓取光模块；真空阀/压力检测接入 Thor IO", "场景以 TCP 偏移 81.6mm 模拟；真机需阀与压力反馈"],
 ["腕部/连杆", "URDF 连杆半径 58→14mm 视觉口径；最小余量检查 3.0mm", "用于碰撞/桌面间隙检查", "关节累计转角硬限：J1 3.25rad、J2/J3 2.6rad、J4/J5 2.0rad、J6 1.5rad；关节角速度 ≤1.5rad/s"],
 ["速度与安全", "运动速度范围 1–1000mm/s（安全通道口径）；仿真单帧关节变化 ≤0.035rad", "禁止瞬移/穿桌；轨迹段间连续插值", "真机上下电/复位须按珞石/Thor 安全流程"],
]
table(["执行器", "规格/位置", "作用", "约束/接口"], arm_rows, widths=[27, 58, 42, 43], font_size=8.0)

h("5.2 翻转机构布置（×2）", 2)
fm = E["scene_geometry"]["flip_motors"]
fu = E["scene_geometry"]["flip_units"]
flip_rows = []
for u in fu:
    flip_rows.append([u.get("id"), str(u.get("fork_axis")), str(u.get("yaw_deg")) + "°", u.get("fork_dir"),
                      "叉轴 X 与两叉中心线重合，模块长轴沿 X；夹持中心 x=" + str((u.get("clearance") or {}).get("clamp_x")) + "mm（叉尖 x=140，距黄桌边 x=350 约 210mm）",
                      "θ: 0..180°，默认 90°，500ms/180°"])
table(["单元", "叉轴位置 (mm)", "yaw", "叉指方向", "夹持/几何", "翻转动作"], flip_rows, widths=[15, 31, 12, 20, 70, 22], font_size=7.9)
para(f"翻转机构规格（scene.json 真源）：长指 {fm.get('tineL')}×{fm.get('tineW')}×{fm.get('tineT')} mm，梁厚 {fm.get('beamT')} mm，轮毂 φ{fm.get('hubD')}×{fm.get('hubL')}，夹持开口 gap_open={fm.get('gap_open')} / gap_clamped={fm.get('gap_clamped')} mm，轴高 z={fm.get('axis_z')} mm；卧式平躺安装，底板 160×120×12 以 4×M8 固定在中间填充板；光模块 149.7×22.58×10 mm 横向夹在两指间（间隙 24mm，单边约 0.71mm）；两台同向 yaw=0，均朝 +X 指向黄桌。", 9.4)

h("5.3 物料、盘与 NG 废料盘", 2)
for b in [
 f"方盘 315×230×40 mm，每盘 12 槽；tray 每侧 3×10 槽（共 30 槽）；光模块 149.7×22.58×10 mm，拉环厚 3.0mm（红环与上表面平齐、绿环下表面），当前全场景 834 件（红 417/绿 417）。",
 "来料：后灰桌 4 个方盘（绿 y=-297.5/+797.5；红 y=50/450）；前黄桌 4 个 tray（编号 3/4/5/6）；左右臂各负责同侧半区，互不交叉。",
 "NG 分流：前黄桌不满的方盘按工艺定义为废料盘；V1.0 尚未在调度层实现 NG 分支与废料盘落位，作为 P2 开发项（需在放置前/后视觉判定并路由到废料盘，禁止混入良品 tray）。",
]: bullet(b, 9.6)

h("5.4 Thor 控制器设计", 2)
para("现场使用 Thor 控制器作为设备实时控制层。其详细伺服周期、EtherCAT 从站型号、IO 点数与 SDK 版本以控制器手册/现场铭牌为准（本文不代填）；以下给出工程设计分工与接口要求。", 9.5)
split = [
 ["运动控制", "下发关节/TCP 目标、发送作业序列、管理授权/闸门", "实时插补、伺服闭环、EtherCAT 主站、过流/过载/限位保护"],
 ["安全", "监控报警、显示急停状态、禁止绕过", "硬实时安全 I/O：急停、门、气压、抱闸、使能；安全逻辑独立于 550C"],
 ["感知", "相机采集/标定/YOLO/位姿/路径/IK 规划", "向 550C 提供关节/末端/IO/报警反馈"],
 ["翻转与真空", "下发翻转 θ/真空开关/复位指令（经执行器/Thor）", "500ms 级 0→180° 翻转驱动、抱闸/电流监控、真空阀驱动；压力/电流反馈"],
 ["状态与追溯", "保存调度记录、阶段耗时、OEE/报警日志", "50–100Hz 关节/末端与 IO 状态上报（设计目标，具体周期以 Thor 能力为准）"],
]
table(["职责域", "550C 工控机", "Thor 控制器"], split, widths=[25, 68, 77], font_size=8.2)
para("软件接口与安全联锁设计要求：", 9.8, True)
for b in [
 "命令类型（建议统一为带 seq 的 JSON/二进制帧）：move_j（关节轨迹点+时间戳）、move_l（TCP 位姿/速度/工具/坐标系）、flip_theta（0..180°/时长）、io_set（真空/翻转使能/复位）、stop（急停/暂停/恢复）；反馈：joint_state、tcp_state、io_state、alarm、heartbeat、命令 ack（seq/ok/err）。",
 "实时性：控制周期/插补周期由 Thor 确定；状态反馈目标 50–100Hz（设计目标，需按 Thor 实测确认）；550C 下发 watchdog 超时（建议 100–300ms）触发停止；指令 seq 幂等与重发保护。",
 "安全联锁：Thor 本地校验目标是否在关节/工作空间包络内、速度/加速度上限、急停/门/气压状态；不满足直接拒绝且上报错误码；550C 仅做上层规划授权，不绕过 Thor 安全逻辑。",
 "I/O 设计需求（点数与型号待 Thor/安全评估确认）：安全输入 DI：急停双通道、安全门、气压 OK、翻转原位/抱闸反馈；数字输出 DO：伺服使能、真空阀、翻转使能/抱闸、三色灯；模拟输入 AI（可选）：真空压力、翻转电流；EtherCAT 轴：2×6 关节 + 2 翻转轴。",
 "真机接入路径：状态空间/调度只到 VEH.5.271；新增 Thor 适配器作为执行器后端，替换当前场景指令通道；真实动作前必须经 8793 授权并记录审计；仿真页在此之前只读镜像（或仿真模式），严禁把浏览器动画当真实执行。",
]: bullet(b, 9.5)

# ================= 6 软件接口 =================
h("6 软件接口设计", 1)
h("6.1 核心服务接口", 2)
api_rows = [
 ["GET", "/space/state-space/nodes.json", "画布节点/连线/hook 状态", "前端画布、验收脚本"],
 ["POST", "/space/state-space/hook", "{node_id, service, method, note}", "启用 522/271 hook（写入 state_space_hooks.json）"],
 ["POST", "/space/skill/orchestrate", "{task:auto|vision|red|green, limit, wait, timeout}", "状态空间总调度（VEH.5.522）"],
 ["GET", "/space/skill/orchestrate", "running、run 阶段结果、scene_connected", "hook 安全状态；页面轮询"],
 ["GET", "/space/skill/orchestrate/last.json", "最近一次调度完整记录", "追溯/报告"],
 ["POST", "/space/skill/exec", "{op:joint|tcp|action, side, q/q_deg/xyz, dur_ms, action, limit, wait}", "动作执行器（VEH.5.271）"],
 ["GET", "/space/skill/exec", "页面连接/姿态/队列/历史", "hook 安全状态与监控"],
 ["GET", "/space/tray/scene/cmd.json?since=N", "下一条 pending 指令 cmd 或 null", "场景页 80ms 轮询"],
 ["POST", "/space/tray/scene/cmd_ack", "{id,status,ok,result,err}", "场景页回报 running/done/error"],
 ["POST", "/space/tray/scene/arm_state", "{ts,action,busy,R:{q,tcp},L:{q,tcp}}", "场景页 250ms 状态上报"],
 ["GET", "/space/tray/scene/arm_state.json", "页面状态 + 指令队列快照", "监控/调试"],
 ["GET", "/space/tray/scene/corridor.json?flow=feed&ring=red|green", "安全通道/引力坑/路径（流形引擎）", "安全通道显示/规划"],
 ["POST", "/space/plan/task_plan / task_ik", "本轮计划与 IK", "场景视觉引导/上料链路"],
 ["POST", "/space/skill/flip", "SK13 翻转契约（real_send=False）", "VEH.5.268"],
]
table(["方法", "路径", "请求/响应要点", "用途/消费者"], api_rows, widths=[13, 57, 55, 45], font_size=7.8)

h("6.2 场景指令协议（实时驱动）", 2)
para("场景页以 80ms 周期轮询 /space/tray/scene/cmd.json?since=N，收到 id>N 的 pending 指令后先回 cmd_ack(running)，执行完成回 cmd_ack(done/error, result)，并以 250ms 周期 POST arm_state。支持指令：", 9.4)
code('''// 1) 关节角实时直驱（绝对角；q_deg 为度，q 为弧度；同侧 pending 旧 joint 会被替换）
POST /space/skill/exec
{"op":"joint","side":"R","q_deg":[-15,25,-115,-125,75,-5],"dur_ms":300,"wait":true}
// 2) TCP 世界坐标（mm）→ IK → 插值直驱
{"op":"tcp","side":"L","xyz":[300,600,180],"dur_ms":200}
// 3) 工序动作（复用页面真实视觉/上料/翻面链路；limit=1 为每侧 1 件）
{"op":"action","action":"load_green","limit":1,"wait":true,"timeout":180}
// 4) 总调度自动循环
POST /space/skill/orchestrate
{"task":"auto","limit":1,"wait":true,"timeout":180}
// 场景页轮询响应
GET /space/tray/scene/cmd.json?since=12
{"ok":true,"since":12,"cmd":{"id":13,"kind":"action","action":"load_red","limit":1,"status":"pending"}}
// 场景页回报
POST /space/tray/scene/cmd_ack
{"id":13,"status":"done","ok":true,"result":{"action":"load_red","done":{"R":1,"L":1},"total":{"R":1,"L":1}}}''')
para("状态语义：指令状态 pending → running → done/error/cancelled；orchestrator 在发送后等待终态，超时则报错并保持阶段结果；页面忙（工艺动作或直驱进行中）时，新的 joint/tcp/action 动作会被拒绝并返回错误，避免与正在执行的上料/翻面互相抢占。页面 arm_state 包含 R/L 的 q、q_deg、tcp、busy、active、lastCmd，供执行器/监控判定。", 9.3)
fig(os.path.join(OUTDIR, "figures", "fig_orchestration_flow.png"), 162, "图 3  总调度（522）→ 执行器（271）→ Three.js 场景实时驱动链路")

h("6.3 Hook 与记忆总线", 2)
for b in [
 "VEH.5.522 与 VEH.5.271 均以 service hook 方式写入 zmax_data/state_space_hooks.json（方法 GET，hook 调用无副作用）；调用 /space/state-space/run_hooked 时按画布 links 拓扑执行已启用节点，感知/规划/翻转/放置节点形成主链，522/271 作为调度与执行观察/状态节点参与。",
 "执行动作通过显式 POST（页面按钮或外部调度器）触发，而非 run_hooked 的 GET hook，避免一次状态求值意外驱动设备；后续真机接入同样遵守“状态查询与服务动作分离”。",
 "记忆总线（space_memory_bus）存每个 hook 节点最近一次输入/输出、时间戳、transport（inproc/loopback/http）；新增服务已加入同进程适配器（space_memory_bus._inproc_call 与 space_server 路由），避免自环 HTTP 开销。",
 "无鉴权边界：8888 服务仅面向本机/局域网；生产部署须加访问控制，且真机控制只经 8793 授权通道；本文所有场景执行均 real_send=False。",
]: bullet(b, 9.4)

# ================= 7 UPH =================
h("7 UPH 节拍分析与开发基线", 1)
h("7.1 实测方法与结果", 2)
m = E["measured"]; u = E["uph_model"]
para(f"测量时间：2026-12-17 22:52:56–22:53:51（orchestrator run#1）；触发方式：POST /space/skill/orchestrate，task=auto，limit=1，wait=true；场景页在线并 80ms 轮询。每个阶段两臂并发、每侧各完成 1 件。实测：视觉引导 {m['vision_s']:.3f}s；红环上料 {m['red_s']:.3f}s；绿环上料翻面 {m['green_s']:.3f}s；总计 {m['total_s']:.3f}s，共产出 4 件（2 红 + 2 绿，每臂各 2 件）。", 9.6)
para("按上述单循环口径：单件有效节拍 = 55.007 / 4 = 13.752s，UPH = 3600 / 13.752 = 261.8 件/小时。", 9.8, True)
para("节拍模型（用实测阶段值摊销视觉；假设每件红/绿各半、两臂并行）：", 9.6)
uph_rows = []
labels = [("single_cycle", "单循环（每臂 1 红 + 1 绿，视觉 1 次）"), ("batch_12", "12 件混批（每臂 3 红 + 3 绿，视觉 1 次）"),
          ("batch_24", "24 件混批（每臂 6 红 + 6 绿，视觉 1 次）"), ("batch_60", "60 件混批（视觉 1 次）"),
          ("steady_asymptotic", "稳态渐近（视觉摊销，不含换盘中转）")]
for k, name in labels:
    x = u[k]
    uph_rows.append([name, "—" if k == "steady_asymptotic" else x.get("n"), f"{x['t_s']:.3f}" if "t_s" in x else "—",
                     f"{x['per_piece_s']:.3f}", f"{x['uph']:.1f}"])
uph_rows.append(["设计开发基线（目标）", "—", "—", f"{u['design_target_piece_s']:.2f}", f"{u['design_target_uph']:.0f}"])
table(["口径", "件数", "总时长 (s)", "单件节拍 (s)", "UPH (件/时)"], uph_rows, widths=[62, 18, 28, 30, 30], font_size=8.6)

para("动作拆解（PHYS.log 的规划动作时长，单位 ms；左右臂分段实测采样于同一次 limit=1 循环；该列是动作计划时长，不含页面轮询与等待）：", 9.5)
bd = E["action_breakdown"]
rows = []
for side in ("R", "L"):
    red = [a for a in bd if a["stage"] == "red" and a["side"] == side]
    green = [a for a in bd if a["stage"] == "green" and a["side"] == side]
    rows.append([f"{side} 臂 · 红环上料", " + ".join(f"{a['tag'].replace(side+' ','')} {a['dur_ms']}ms" for a in red),
                 sum(a["dur_ms"] for a in red), "无翻转；取件→放置→退避"])
    rows.append([f"{side} 臂 · 绿环上料翻面", " + ".join(f"{a['tag'].replace(side+' ','')} {a['dur_ms']}ms" for a in green),
                 sum(a["dur_ms"] for a in green), "含 θ 0→180° 500ms（复位 500ms 另计，批量摊销）"])
table(["侧/阶段", "动作分段（规划时长）", "分段合计 (ms)", "备注"], rows, widths=[32, 83, 25, 32], font_size=7.7)
para(f"说明：分段合计红环 R {m['red_side_sum_ms']['R']}ms / L {m['red_side_sum_ms']['L']}ms，绿环 R {m['green_side_sum_ms']['R']}ms / L {m['green_side_sum_ms']['L']}ms；动作最小余量实测 ≥99.2mm（红环 L 取件/放置）与 ≥227.2mm（绿环），帧间最大关节变化 0.05rad（约 2.9°）。上述动作计划时长小于编排墙钟，是因为测试浏览器页面的 rAF 在无头会话被节流，而 `_armAnim` 每帧最多推进 33ms（防瞬移），导致墙钟约放大；本方案采用墙钟 55.007s 作为保守基线用于开发排期，真机/60fps 显示环境需按 Thor 实际执行复测替换。", 8.8, False, "475569")

h("7.2 当前 UPH 设计与开发路线", 2)
para("开发基线建议：当前版本对外/对内开发目标按 300 件/小时（12.0s/件）管理；实测能力为单循环 261.8、12 件批 284.9、稳态渐近 298.1 件/时。差距主要来自视觉每循环重复执行（6.7s/循环，其中 YOLO 模型 3.0s）及绿环翻转/复位与路径。", 9.6)
levers = [
 ["视觉批处理/流水线", "每循环 6.708s → 每 12 件 1 次或与上料并行；YOLO 3016ms → 优化模型/GPU/TensorRT 或减少无效区域", "12 件批 UPH 284.9；目标 ≥300", "先测推理 P95 与漏检率，不牺牲准确率"],
 ["绿环翻转与复位", "翻转 500ms 已满足；复位 500ms 摊销到批末；评估翻转与取件并行/双工位", "绿环阶段比红环长 3.61s（25.95 vs 22.35 墙钟）", "真机需验证翻转力矩与模块不甩飞"],
 ["换盘/批次切换", "视觉只在换盘后集中扫描；盘位/配方状态机避免每件重复规划", "减少每件固定开销", "需要批次配方与空盘检测"],
 ["节拍验收", "连续 30 分钟 ≥300 件/时且成功率 ≥99%、单件 P95 明确；仿真仅作预验证", "目标（未达成）", "真机 8793 授权后连续运行取证"],
]
table(["改进杠杆", "当前实测/瓶颈", "对 UPH 的作用", "验证与风险"], levers, widths=[27, 62, 39, 44], font_size=8.0)
para(f"设计基线结论：UPH = 300 件/小时（12.0s/件）；当前实测单循环 261.8 件/小时，差距约 1.75s/件，需通过视觉批处理/流水线与翻转复位摊销等改进并真机实测验证。Excel 中的 UPH 模型可按实际节拍参数调整复算，甘特图按实测阶段与动作分段展示。", 9.8, True)

# ================= 8 验证 =================
h("8 系统验证与证据", 1)
tests = [
 ["Hook 启用", "GET /space/state-space/nodes.json", "9/97 enabled（含 522、271）；251 条连线", "通过"],
 ["总调度服务", "GET /space/skill/orchestrate", "ok=true, node_id=VEH.5.522, scene_connected=true", "通过"],
 ["动作执行器直驱", "POST /space/skill/exec op=joint R q_deg=[-15,25,-115,-125,75,-5] dur_ms=300 wait=true", "往返 480.6ms；TCP [276.19,79.87,109.85] → [349.53,113.71,121.53]；可回原姿态", "通过"],
 ["自动调度闭环", "POST /space/skill/orchestrate task=auto limit=1 wait=true", "55.007s；vision 6.708s/red 22.347s/green 25.953s；R1/L1 各阶段均完成", "通过"],
 ["场景指令轮询", "GET /space/tray/scene/cmd.json?since=N", "页面 80ms 消费指令；cmd_ack running/done；arm_state 250ms 更新", "通过"],
 ["YOLO/规划/IK", "场景视觉引导阶段", "19 个 3D box（R7/L11），conf 均值 0.861；模型 3016ms，规划 3.9ms，IK 2036ms", "通过（仿真）"],
 ["实机 Thor/相机/安全", "—", "尚未接入，未实测急停/门/气压/伺服/翻转电流/真空压力", "未验证，不得宣称"],
]
table(["验证项", "调用/方法", "实测结果", "结论"], tests, widths=[25, 49, 75, 21], font_size=8.1)
para("复核命令（在当前机器执行；GET 可直接跑；POST 会执行动作，需在场景页打开或按要求 limit=1）：", 9.4, True)
code('''curl -s http://127.0.0.1:8888/space/state-space/nodes.json | python3 -m json.tool | head -30
curl -s http://127.0.0.1:8888/space/skill/orchestrate
curl -s http://127.0.0.1:8888/space/skill/exec
curl -s http://127.0.0.1:8888/space/skill/orchestrate/last.json
# 实时关节直驱（需场景页已打开；q_deg 为示例，现场先确认安全位）
curl -s -X POST http://127.0.0.1:8888/space/skill/exec -H "Content-Type: application/json" \\
  -d '{"op":"joint","side":"R","q_deg":[0,0,0,0,0,0],"dur_ms":300,"wait":true}'
# 自动调度（limit=1；limit=0 为全量，耗时较长）
curl -s -X POST http://127.0.0.1:8888/space/skill/orchestrate -H "Content-Type: application/json" \\
  -d '{"task":"auto","limit":1,"wait":true,"timeout":180}' ''')
para("说明：脚本 tools/build_state_space_design_docs.py 内的 urllib 调用与上述命令等价；实际执行过的测试记录保存在 evidence.json 与 zmax_data/state_space_orchestrator_last.json。", 8.8, False, "64748B")

# ================= 9 开发计划与风险 =================
h("9 开发计划、风险与建议", 1)
plan = [
 ["P0（已完成）", "VEH.5.522/271 接入、场景实时指令通道、自动调度 limit=1 验证、设计文档/PPT/Excel", "hook 9/97、自动循环 55.007s/4 件、Word/PPT/Excel 可打开", "本轮"],
 ["P1（1–2 周）", "Thor 控制器适配器：命令/反馈协议、急停/门/气压联锁、8793 授权接入", "真机单轴/单件空跑；命令审计；不越限", "需 Thor 手册与现场网络/IO 确认"],
 ["P2（2–3 周）", "视觉提速与批处理：YOLO 3.0s 降至目标 ≤0.5s（TensorRT/模型裁剪/GPU），标定与帧龄管理", "推理 P95、漏检率、槽位正确率纳入验收；12 件批 UPH ≥300", "不能牺牲准确率"],
 ["P3（2–3 周）", "批次/配方/异常恢复/NG 分流：多盘多批次状态机、超时重试、废料盘路由、OEE 日志", "连续 30 分钟 ≥300 件/时、成功率 ≥99%、报警可追溯", "现场节拍为准"],
 ["P4（验收）", "真机连续运行与安全验收；仿真页保持只读镜像/回放", "节拍/精度/安全/成功率全部实测签字", "真机优先，仿真不替代验收"],
]
table(["阶段", "工作内容", "交付与验收", "前提/备注"], plan, widths=[23, 68, 56, 23], font_size=8.1)
risks = [
 ["Thor 接口参数未确认（周期/协议/IO/SDK）", "高", "先取得控制器手册与 I/O 清单；P1 前做接口联调；文档内保留待确认项，不代填参数"],
 ["仿真 rAF 节流造成墙钟偏大/偏小", "中", "本方案用墙钟保守基线；真机/60fps 下用 Thor 反馈重测；UPD 模型在 Excel 中可按实测调整"],
 ["视觉与 IK 耗时成为节拍瓶颈", "高", "YOLO 3.0s/IK 2.0s 纳入 P2；批处理 + 并行/加速；验收看 P95 与准确率"],
 ["安全联锁绕过/未授权动作", "高", "急停/门/气压硬链；8793 授权；执行器/Thor 双重限幅；仿真 real_send=False"],
 ["NG 混入良品或翻转故障", "高", "P3 加 NG 分支与废料盘；翻转电流/原位/抱闸反馈；视觉复检"],
]
table(["风险", "等级", "缓解措施"], risks, widths=[63, 17, 90], font_size=8.1)

# ================= 10 结论 =================
h("10 结论", 1)
para("（1）节点完备性：原节点集只覆盖子过程，缺少总调度与执行器；本轮已新增并启用 VEH.5.522（/space/skill/orchestrate）与 VEH.5.271（/space/skill/exec），状态空间页新增“▶ 自动调度”，已实测自动完成视觉引导→红环上料→绿环上料翻面，不需人工逐按钮点击。", 9.8)
para("（2）实时驱动：VEH.5.271 通过场景指令通道直接写左右臂关节/TCP 并回传姿态，已实测 joint 直驱与回读；但当前仅驱动 Three.js，不下发真机，真机必须经 Thor 控制器/8793 授权。", 9.8)
para("（3）UPH：按本轮实测自动循环 55.007s/4 件（261.8 件/时）、12 件批 284.9 件/时、稳态 298.1 件/时，建议当前开发基线为 300 件/小时（12.0s/件）；差距来自视觉与翻转/路径，需按第 9 章计划真机验证。", 9.8)
para("（4）交付物：本 Word、同名 PPT、UPH Excel（含甘特图）、evidence.json、图件与代码脚本均位于 docs/6-开阳-工程落地/state_space_system_design_20261217/ 与 tools/；真机 Thor、真实相机/标定与安全联锁为下一阶段验收项。", 9.8)

doc.save(OUT)
print("saved", OUT)

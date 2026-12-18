# -*- coding: utf-8 -*-
"""生成《Z-MAX 状态空间工位系统工程设计方案 V1.1》Word 文档（2026-12-18）。"""
import json, os
from docx import Document
from docx.shared import Mm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, "docs", "6-开阳-工程落地", "state_space_system_design_20261217")
FIGV = os.path.join(OUTDIR, "figures", "v11")
E = json.load(open(os.path.join(OUTDIR, "evidence_v11.json"), encoding="utf-8"))
OUT = os.path.join(OUTDIR, "Z-MAX_状态空间工位系统工程设计方案_V1.1_20261218.docx")
FONT = "Noto Sans CJK SC"; BLUE = "1F4E79"; DARK = "0B2545"

doc = Document()
sec = doc.sections[0]
sec.page_width = Mm(210); sec.page_height = Mm(297)
sec.left_margin = Mm(18); sec.right_margin = Mm(18); sec.top_margin = Mm(16); sec.bottom_margin = Mm(16)
st = doc.styles["Normal"]; st.font.name = FONT; st.font.size = Pt(9.6)
st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
st.paragraph_format.line_spacing = 1.32; st.paragraph_format.space_after = Pt(3)

def set_run_font(run, size=9.6, bold=False, color=None, name=FONT):
    run.font.name = name; run.font.size = Pt(size); run.bold = bold
    if color: run.font.color.rgb = RGBColor.from_string(color)
    rPr = run._element.get_or_add_rPr(); rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts"); rPr.append(rFonts)
    rFonts.set(qn("w:eastAsia"), name); rFonts.set(qn("w:ascii"), name); rFonts.set(qn("w:hAnsi"), name)

def para(text="", size=9.6, bold=False, color=None, align=None, space_after=3):
    p = doc.add_paragraph()
    if align is not None: p.alignment = align
    p.paragraph_format.space_after = Pt(space_after)
    if text:
        r = p.add_run(text); set_run_font(r, size, bold, color)
    return p

def h(text, level=1):
    sizes = {0: 22, 1: 14.5, 2: 11.5, 3: 10.2}
    p = doc.add_paragraph(); p.paragraph_format.space_before = Pt(10 if level <= 1 else 7)
    p.paragraph_format.space_after = Pt(3); p.paragraph_format.keep_with_next = True
    r = p.add_run(text); set_run_font(r, sizes.get(level, 10.5), True, BLUE if level > 0 else DARK)
    return p

def bullet(text, size=9.3):
    p = doc.add_paragraph(style="List Bullet"); p.paragraph_format.space_after = Pt(1.5)
    r = p.add_run(text); set_run_font(r, size)
    return p

def shade(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr(); shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), fill); tcPr.append(shd)

def cell_text(cell, text, size=8.4, bold=False, color=None, align=WD_ALIGN_PARAGRAPH.LEFT):
    cell.text = ""; p = cell.paragraphs[0]; p.alignment = align
    p.paragraph_format.space_after = Pt(0.5); p.paragraph_format.line_spacing = 1.1
    r = p.add_run(str(text)); set_run_font(r, size, bold, color)

def table(headers, rows, widths=None, font_size=8.2, header_fill=BLUE):
    t = doc.add_table(rows=1, cols=len(headers)); t.style = "Table Grid"; t.alignment = WD_TABLE_ALIGNMENT.CENTER; t.autofit = False
    for i, hd in enumerate(headers):
        c = t.rows[0].cells[i]; shade(c, header_fill); cell_text(c, hd, font_size, True, "FFFFFF")
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row): cell_text(cells[i], val, font_size)
    if widths:
        for r_ in t.rows:
            for i, w in enumerate(widths): r_.cells[i].width = Mm(w)
    trPr = t.rows[0]._tr.get_or_add_trPr(); th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); trPr.append(th)
    for row in t.rows:
        trPr = row._tr.get_or_add_trPr(); cs = OxmlElement("w:cantSplit"); cs.set(qn("w:val"), "true"); trPr.append(cs)
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(1.5)
    return t

def fig(path, width_mm, caption):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after = Pt(1.5)
    p.add_run().add_picture(path, width=Mm(width_mm))
    cp = doc.add_paragraph(); cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cp.add_run(caption); set_run_font(r, 8.0, False, "64748B")

def code(text):
    for line in text.split("\n"):
        p = doc.add_paragraph(); p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.1
        p.paragraph_format.left_indent = Pt(7)
        r = p.add_run(line); set_run_font(r, 7.6, False, "1F2937", "DejaVu Sans Mono")
    sp = doc.add_paragraph(); sp.paragraph_format.space_after = Pt(2)

def footer_pagenum():
    p = sec.footer.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("Z-MAX · 状态空间工位系统工程设计方案 V1.1   |   第 "); set_run_font(r, 7.6, False, "64748B")
    fld = OxmlElement("w:fldSimple"); fld.set(qn("w:instr"), "PAGE")
    rr = OxmlElement("w:r"); tt = OxmlElement("w:t"); tt.text = "1"; rr.append(tt); fld.append(rr); p._p.append(fld)
    r2 = p.add_run(" 页"); set_run_font(r2, 7.6, False, "64748B")
footer_pagenum()

# ============ 封面 ============
for _ in range(3): doc.add_paragraph()
para("Z-MAX 状态空间工位", 25, True, DARK, WD_ALIGN_PARAGRAPH.CENTER, 16)
para("系统设计方案 · V1.1", 28, True, DARK, WD_ALIGN_PARAGRAPH.CENTER, 10)
para("视觉系统与传感器布置 · 单/4 吸盘末端 · VEH.5.422 导航调度 · 单色 30 槽 Tray 全流程 · UPH 对比", 10.5, False, "475569", WD_ALIGN_PARAGRAPH.CENTER, 22)
para("版本：V1.1        日期：2026-12-18        性质：内部技术方案", 10, False, "334155", WD_ALIGN_PARAGRAPH.CENTER, 4)
para("适用范围：Z-MAX 摆盘/上料工位（550C 工控机 + 8888 服务 + Three.js 场景 + Thor 控制器）", 9.5, False, "334155", WD_ALIGN_PARAGRAPH.CENTER, 18)
table(["项目", "内容"], [
 ["设计对象", "状态空间整体工程（/space/state-space）与摆盘/上料工位；后灰桌红色/绿色拉环光模块 → 前黄桌 30 槽 Tray"],
 ["本轮增补", "/space/ee 与 /space/ee4 三视图及单/4 吸盘对比；VEH.5.422 物理世界导航；/space/topcam、/space/camring 三视图与俯角调节；左右腕部相机与 /space/tray/hmi 多视角；单色 30 槽 Tray 红/绿全流程；UPH/左右手对比"],
 ["核心结论", "左手 ee4 4 件/拍、右手单吸盘 1 件/拍已接入场景并实测；VEH.5.422 车体移动/换车/上下车已实测；方盘换盘飞入飞出已实测；当前仿真自动闭环（7 件短批）19.47s（可见）/59.37s（保守节流口径）；30 槽单色批保守模型红环 279.6 UPH、绿环 240.0 UPH，右手单吸盘与绿色单件翻转为瓶颈"],
 ["验证方式", "本机 8888 服务/页面真源/Three.js 场景实测；真机 Thor、真实相机/标定、安全联锁未接入，逐项标注待验证"],
 ["配套交付", "同名 PPT V1.1、UPH Excel（如更新）、evidence_v11.json、figures/v11 截图与图件、代码脚本"],
], widths=[26, 144], font_size=8.8)
doc.add_page_break()

# ============ 修订记录 / 摘要 ============
h("修订记录", 1)
table(["版本", "日期", "修订内容", "验证方式"], [
 ["V1.0", "2026-12-17", "初版：节点完备性；新增 VEH.5.522 总调度与 VEH.5.271 动作执行器；传感器/执行器布置、Thor 设计、UPH 基线 55.007s/4 件（261.8 UPH）。", "8888 服务 + Three.js 场景实测"],
 ["V1.1", "2026-12-18", "整体方案更新：① 增补 /space/ee、/space/ee4 三视图与单/4 吸盘对比；② VEH.5.422 纳入方案并承担物理世界导航（红/蓝车移动、上车/换车/下车）与换盘路径调度；③ 增补 /space/topcam、/space/camring 三视图及俯角调节方式；④ 增补左右腕部相机与 HMI 多视角；⑤ 增加单色 30 槽 Tray 红/绿全流程与禁止混放配方约束；⑥ 更新系统架构、接口约束与 UPH/左右手对比。", "本机接口/页面自检 + 场景实测（快/保守口径均列）；真机待验证"],
], widths=[15, 22, 107, 26], font_size=8.4)

h("摘要与设计结论", 1)
for b in [
 "视觉系统硬件关系：黑色小车顶面中心 (0,250) 上有顶视立柱 φ140×328 + 法兰 φ189×12；顶视相机 90(Y)×25(Z)×25(X)，单前视中心 x=+57.5（双视 ±57.5、背净距 90），相机中心 z=334、透镜 z≈337，俯角 35°，FOV 87°×58°。立柱上方 φ200 环（OD200/ID168/带宽16/厚14，z=433..447）两侧钢条 22×4×117.8 从 φ146 抱箍（z=306..326，y=±74）斜撑到环底（y=±88）；环 +X 前/−X 后各 1 只 90×25×25 相机，中心 (±86, 0, 453)（世界 y=250），透镜 z≈456，俯角 35°，与顶视相机同规格。前（+X）看前黄桌 Tray/翻转区，后（−X）看后灰桌方盘/换盘区，前后对称。",
 "俯角调节方式：/space/camring 页面提供实时滑杆 tilt 0–60°（默认 35°）与 ringOD 160–260；相机绕环顶底座/相机组原点（z=453）在 X–Z 平面俯仰：前相机 Ry(tilt)，后相机 Rz(180°)·Ry(tilt)（镜像）；光轴前向 (±cosθ,0,−sinθ)，调角后按台面覆盖与标定复检。环径改变联动 camX=OD/2−14、ID=OD−32、钢条上端 y=OD/2−12。/space/topcam 默认 35°（URL ?tilt= 可覆盖、?mode=dual 切换前后双视），无实时 slider，机械俯角由支架/装配保证。",
 "左右手臂相机（腕部 eye-in-hand）：仿真口径装于腕部/法兰附近，随臂运动、无固定高度；位置 = p6 − 28mm·工具轴 ±52mm·侧向（右 +52 / 左 −52），光轴指向 TCP 前方 +170mm，FOV 87°H×58°V（相机与 /space/topcam 同型 90×25×25）。用于取件/放置/翻转对位与复检；HMI 总览以 ④ 左腕、⑤ 右腕 两窗实时显示。真实相机型号、安装支架、分辨率与手眼标定待现场确认。",
 "HMI 多视角：/space/tray/hmi 总览为 1 大 + 6 小共 7 窗：① 场景 3D（/space/tray/scene?hmi=1），② 前视（演示取景 48°/dist943，非实体 35° 光学视场），③ 俯视（88° 虚拟俯视），④ 左腕，⑤ 右腕，⑥ 环前（实体 35° 位姿），⑦ 环后（实体 35° 位姿）；点击任一窗可放大切换。",
 "末端执行器：/space/ee 单吸盘采用 Festo OVEH-10-H（107.3×50×49.6，415g）+ VAS-15 ⌀15×L20（8.5N/杯，⌀63 PCD50 法兰），吸嘴端面距法兰 81.6mm，含光模块总高 91.6mm；/space/ee4 为 4×VAS-15 沿 Y 并列，一吸盘吸 1 个光模块、共 4 件，间距标称 26–40mm（默认35），场景 clamp 24–40mm；加 150(Y)×30(X)×14 长槽歧管条 + 4×(20×24×18) 滑块（M4 锁紧），总高 105.6mm，名义吸力 4×8.5=34N，本体约 0.63kg、含 4 模块约 0.71kg；4 杯共用 1 台 OVEH-10 真空腔（同吸同放，单杯独立需加阀+压力开关）。",
 "VEH.5.422 物理世界导航：挂接 /space/tray/scene/nav（别名 /space/nav），当前 10/97 节点启用；动作 status / move / swap / load_blue（上车）/ unload_red（下车）；车位 station(1300,250)、fwd(1300,−900)、aft(1300,1650)，速度 420mm/s。实测红车 fwd→aft 绕行 4070mm/10.09s、swap 8.65s、load_blue 2.16s、unload_red 2.32s、直行 1150mm/2.97s；目标车位被占拒绝。方盘换盘路径由 VEH.5.422 统一调度：空盘飞三层架中层垛顶（+40mm/层，≤7 层）、顶层取同色 12 件满盘飞回灰桌；已按左/右红绿盘实测。",
 "全流程场景：单只 Tray 30 槽（3×10）必须单色（30 红或 30 绿，禁止混放）；配方锁先行，红环批左手 ee4 4 件/拍 + 右手单吸盘 1 件/拍并发上料；方盘空 → VEH.5.422 换盘补料；装满 30 件 → VEH.5.422 上车 load_blue → 换车 swap → 下车 unload_red；换新空 Tray 后切 GREEN 配方，绿环经翻转电机 0→180°/500ms，方盘空再换盘，直到 30 绿装满。当前场景绿色左 ee4 仍按单件内侧杯翻转上料（4 件批量翻转未实现）。",
 "UPH 对比（如实）：V1.0 基线 55.007s/4 件=261.8；V1.1 自动调度 7 件短批 19.47s（页面可见，原始 1294 UPH，仅冒烟）与 59.37s（保守节流，424 UPH）；② 全量点击 24 件/285s=303.2 UPH（保守）。按保守 25.15s/拍 25.15s/件模型：单吸盘 143 件/时/臂、4 吸盘 573 件/时/臂（单拍 4×）；双 Tray 60 件单色批模型红环 279.6 UPH、绿环 240.0 UPH，左手在红环批中利用率仅 26.7%，瓶颈为右手单吸盘；右臂也换 ee4 的红环外推 985.7 UPH（设计外推，非当前实现）。基线 300 UPH 仍未对新场景宣称达成。",
]: bullet(b, 9.0)

# ============ 1 目标与范围 ============
doc.add_page_break(); h("1 设计目标与范围", 1)
h("1.1 设计目标", 2)
for b in [
 "建立完整视觉方案：从硬件尺寸、传感器位置、俯角/高低、前后关系描绘顶视相机、φ200 环前后相机、左右腕部相机及 HMI 多视角；说明俯角调节方式与视野覆盖变化。",
 "说明模型功能：视觉引导（YOLO 3D box/位姿）、规划（任务/IK/流形安全通道）、定位（坐标/槽位/标定/真值）、导航（VEH.5.422 统一入口）和接口约束。",
 "说明末端执行器：/space/ee 单吸盘与 /space/ee4 4 吸盘三视图、尺寸、吸力、间距/总高/重量及单/4 对比；在场景中实现左手 ee4 4 件、右手单吸盘的并行上料。",
 "完成单色 30 槽 Tray 场景闭环：红环先上 → 方盘空由 VEH.5.422 换盘 → Tray 满 30 → VEH.5.422 上车/换车/下车 → 切绿环（禁止混放）→ 绿环翻转上料 → 方盘空换盘 → 装满 30 绿。",
 "形成软件架构、接口约束、UPH 对比统计与左右手对比，给出可复核实测与明确缺口/风险，更新 Word 与 PPT。",
]: bullet(b)
h("1.2 范围与边界", 2)
para("本方案覆盖工位级视觉、规划、定位、导航、末端、调度与接口。所有“实测”均来自 2026-12-18 本机 8888 服务、页面真源与 Three.js 场景运行；浏览器场景为运动学/动画级仿真，不是伺服/动力学真机控制器。真实 Thor 控制器、真实相机（顶视/环视/腕部）、手眼/外参标定、急停/门/气压安全联锁、8793 授权与真实 AGV/小车导航尚未接入，文中逐项标为“待验证/设计”，不代填参数、不宣称已达成 300 UPH 或已控制真机。", 9.2)

# ============ 2 现状评估 ============
doc.add_page_break(); h("2 现状评估与节点完备性", 1)
h("2.1 已启用节点与 VEH.5.422", 2)
ss = E["state_space"]
para(f"状态空间画布共 {ss['n_nodes']} 个节点、{ss['n_links']} 条连线；当前启用 {ss['enabled']} 个 hook（V1.0 为 9 个，本版新增 VEH.5.422 物理世界导航）。已启用节点如下：", 9.3)
rows=[]
for n in ss["enabled_nodes"]:
    role={"VEH.5.252":"YOLO 目标检测/位姿","VEH.5.501":"场景/AR/仿真数据源","VEH.5.435":"流形引擎/安全通道","VEH.5.270":"精准放置","VEH.5.422":"物理世界导航（本轮新增：车/换车/上下车/换盘路径调度）",
          "VEH.5.267":"运动规划/IK","VEH.5.271":"动作执行器（hook Three.js）","VEH.5.261":"测地线规划引导","VEH.5.268":"自动翻转 SK13","VEH.5.522":"总调度 Orchestrator"}.get(n["id"],"")
    rows.append([n["id"], n["name"], n["service"], n.get("method") or "", role])
table(["节点","名称","hook 服务","方法","作用/备注"], rows, widths=[16,48,44,11,51], font_size=7.5)
h("2.2 V1.1 相对 V1.0 的能力变化", 2)
table(["能力","V1.0","V1.1 本版变化","验证状态"], [
 ["末端","双臂均单吸盘","左手 ee4 4 吸盘（间距 24–40 clamp，4 件/拍）+ 右手单吸盘；已实测红环上料 R12/L12（L 3 批×4）","已实测（仿真场景）"],
 ["换盘","未实现（仅说明需换盘）","场景 ③ 换盘：后灰桌空方盘 → 三层架中层；顶层同色满盘 → 灰桌原位；红/绿按侧自动匹配；已实测换盘后再上料","已实测（场景按钮；422 调度入口统一见 8 章）"],
 ["导航","仅 VEH.5.522/271，无车体导航","VEH.5.422 物理世界导航：move/swap/load_blue/unload_red；三车位/绕行/冲突拒绝；换盘路径纳入 422 统一调度","已实测（场景）；真实 AGV 待验证"],
 ["视觉方案","环视前/后、前视、顶视×3、腕部×2 概述","增补 /space/ee、/space/ee4、/space/topcam、/space/camring 三视图及尺寸/透镜高度/俯角调节；左右腕部相机与 HMI 7 窗多视角","页面真源+截图/计算"],
 ["场景流程","红环→绿环各 1 件/侧混批（4 件循环）","单色 30 槽 Tray 配方锁：红 30 → 换盘/换 Tray → 绿 30；禁止混放；左 4/右 1 并发","流程/模型设计；场景红/绿已分段实测，配方锁待接入"],
 ["UPH","55.007s/4 件=261.8；基线 300","新增单/4 对比、左右手对比、30 槽批模型；保守模型红 279.6/绿 240.0；右手单吸盘瓶颈；右臂 ee4 外推 985.7","实测+模型（非真机验收）"],
], widths=[18,38,83,31], font_size=7.8)
h("2.3 节点完备性评估", 2)
table(["能力","现有节点/服务","状态","缺口"],[
 ["视觉引导/检测","252 /space/model/yolo + 场景 runVision","完成（仿真）","真实相机采集/曝光/标定/帧龄；YOLO 3016ms 需加速"],
 ["规划/IK","261/267 /space/plan /plan/ik + 435 流形","完成（仿真）","真机插补/动力学；在线标定更新"],
 ["翻转/放置","268 /space/skill/flip；270 /space/skill/precision","完成契约（仿真）","真实电机电流/抱闸/真空压力反馈；NG 分流"],
 ["总调度","522 /space/skill/orchestrate","已实现并启用","配方锁/多批次/失败重试/OEE 需接入"],
 ["动作执行器","271 /space/skill/exec","已实现并启用","Thor 适配器、安全联锁、硬限与 8793 授权"],
 ["物理导航","422 /space/nav（本轮新增）","已实现并启用（场景）","真实 AGV/小车地图、避障/安全；swap_pan 统一动作待接入"],
 ["视觉/末端三视图","/space/ee、/space/ee4、/space/topcam、/space/camring、/space/arm","页面已建/增补截图入方案","真实相机装机、腕部相机型号与手眼标定"],
 ["安全/NG/配方管理","—","未完备","急停/门/气压硬链；NG 废料盘；Tray 单色配方锁与追溯"],
], widths=[24,48,28,70], font_size=7.8)

# ============ 3 总体架构 ============
doc.add_page_break(); h("3 总体架构设计", 1)
h("3.1 架构原则", 2)
for b in [
 "分层解耦：感知、规划/状态空间、调度（522 工序 + 422 导航）、执行（271/场景）、控制（Thor）五层职责分离；上层给意图与条件，执行由下层收口。",
 "数据共享：进程内记忆总线按节点保存输入/输出/时间戳；跨进程接口显式标注 transport；仿真与真机严格区分。",
 "安全独立：急停/门/气压等安全链硬连 Thor/安全继电器；浏览器/状态空间不直接驱动真机；真机动作必须经 8793 授权。",
 "仿真先行、同契约：Three.js 场景按同一套关节/TCP/动作/导航契约验证；真实执行后端替换场景通道而不改上层接口。",
 "单色配方约束：Tray 30 槽配方锁在调度层强制执行；换色必须经过满盘下车/新空盘上车，禁止红绿混放。",
]: bullet(b, 9.1)
fig(os.path.join(FIGV,"fig_system_arch_v11.png"), 168, "图 1  系统总体架构 V1.1（感知—规划/状态空间—调度—执行—控制；含 VEH.5.422 与 HMI 多视角）")
h("3.2 部署拓扑与节点分工", 2)
table(["节点","职责","接口/部署","边界与说明"],[
 ["550C 工控机（主节点）","8888 space_server；状态空间 97 节点/记忆总线；522 总调度、422 导航、271 执行器、视觉/规划/技能；HMI/日志","局域网 127.0.0.1 / 10.163.146.76:8888","无鉴权，仅本机/局域网使用；禁止映射公网"],
 ["浏览器/HMI 显示端","Three.js 场景 /space/tray/scene；/space/tray/hmi 多视角；/space/ee、/space/ee4、/space/topcam、/space/camring、/space/arm 页面","HTTP/JSON 80ms 轮询 cmd.json，250ms 上报 arm_state；HMI 通过 viewFrame 取窗","仅影响浏览器内场景；不直接控制真机"],
 ["Thor 控制器（设备控制层）","6 轴×2 伺服插补、翻转电机/真空 I/O、同步与安全逻辑","设计：以太网 TCP/JSON 或 SDK + EtherCAT；协议/周期待手册确认","安全链：急停/门/气压硬连安全继电器/Thor"],
 ["相机（感知输入）","顶视单/双视、φ200 环前/后、左右腕部 eye-in-hand；场景渲染作仿真源","设计：USB/GigE 到 550C/边缘节点；当前仿真用场景离屏渲染","型号/接口/分辨率/标定待现场确认；腕部相机待装机"],
 ["红/蓝车与三层架（场景）","VEH.5.422 调度：车位移动、swap 换车、load_blue 上车、unload_red 下车；后灰桌方盘换盘","/space/tray/scene/nav 指令 → 场景 80ms 执行","当前为场景飞运/车体动画；真实小车导航/安全待设计"],
 ["8793 授权网关","真机动作授权、闸门、状态回读","局域网 HTTP","真机执行必须经授权；本方案 real_send=False"],
], widths=[26,58,47,39], font_size=7.7)
h("3.3 数据流与实时性预算", 2)
table(["环节","服务/节点","实测值（2026-12-18）","口径/备注"],[
 ["视觉引导 YOLO","252 / scene yolo","快速短批 4.17s（run#2）；V1.0 6.708s；模型 3016ms","含场景渲染/扫描动画/2 帧；19 box 历史证据；需批处理/加速"],
 ["任务规划","task_plan","3.9ms（V1.0）","非瓶颈"],
 ["IK 解算","task_ik","2036ms（V1.0）","可与规划流水线并行"],
 ["红环上料（R1/L4）","522 red / 271 load_red","快速 6.729s；保守节流 25.15s；全量 24 件 285s","L 4 件/批×3 批；R 单件 12 次；minClr 116.9mm"],
 ["绿环翻面（R1/L1）","522 green / 271 load_green","快速 8.571s；保守节流 29.40s","含 0→180° 翻转 500ms/件；左 ee4 当前单件内侧杯"],
 ["车体导航","422 / nav move","直行 1150mm/2.97s；绕行 4070mm/10.09s","速度 420mm/s；车位占用冲突拒绝"],
 ["换车/上下车","422 swap/load_blue/unload_red","swap 8.65s；load_blue 2.16s；unload_red 2.32s","场景车体/料盘飞运动画；真实小车待验证"],
 ["换盘","③ 换盘（422 统一调度设计）","空盘→中层 1.1s + 顶层满盘→灰桌 1.3s 设计动画；实测功能通过","中层 +40mm/层≤7 层；只飞入飞出，不用机械臂"],
], widths=[25,38,69,38], font_size=7.7)

# ============ 4 视觉方案 ============
doc.add_page_break(); h("4 视觉系统总体方案", 1)
para("本章按“硬件尺寸 → 传感器位置 → 角度/高低 → 前后关系 → 多视角”的顺序描述视觉方案；所有尺寸/坐标取自 /space/tray/scene/scene.json、/space/topcam、/space/camring、/space/ee4 与场景页真源，单位 mm，世界坐标以台面 z=0、+X 为前（黄桌）、−X 为后（灰桌）、+Y 为左侧。", 9.2)
h("4.1 坐标系、工作区与高低/前后关系", 2)
for b in [
 "工作区 1910×1600：x∈[−960, 950]、y∈[−550, 1050]；后灰桌 x∈[−960,−360]（−X，方盘 4 盘），前黄桌 x∈[350,950]（+X，Tray 2 盘×30 槽）。",
 "双臂基座：右臂 R(0,0,0)、左臂 L(0,500,0)；顶视/环视立柱位于黑色小车顶面中心 (0,250)，正好在两臂之间 y=250（距两臂各 250mm）；摄像机全部高于台面。",
 "高低关系（相对台面 z=0）：翻转轴 z=200；顶视相机机身中心 z≈337、透镜 z≈337.1；立柱顶 z=328；φ200 环 z=433..447；环视相机中心 z=453、透镜 z≈456.1；黑色小车高 750（地面 z=−750）。腕部相机随臂运动，无固定高度。",
 "前后关系：顶视单前视中心 x=+57.5 朝 +X（双视时前视 +57.5 / 后视 −57.5 镜像，背净距 90）；环前相机 (+86,0,453) 朝 +X，环后 (−86,0,453) 朝 −X（世界 y=250），前后对称、俯角同为 35°。",
]: bullet(b, 9.1)
fig(os.path.join(FIGV,"fig_vision_layout_v11.png"), 168, "图 2  视觉系统总体布置（俯视 + 侧视 X–Z；传感器位置/高度/俯角/前后关系）")
para("子系统归并：把 /space/topcam（顶视相机单元）与 /space/camring（φ200 环前/环后相机单元）连同立柱 φ140×328、底座法兰 φ189×12、抱箍 φ146、钢条 22×4×L117.8 视为同一机械/感知总成，命名为固定视觉相机子系统 CAM-SUBSYS；图像+时间戳/帧龄统一送 550C（VEH.5.252 YOLO）用于引导/定位/复检。带腕部相机的手臂（/space/arm）为随臂 eye-in-hand 通道，相机与 topcam 同型 90×25×25、FOV87°×58°，不属固定子系统但共享型号与标定链路。", 9.0)

h("4.2 顶视相机（/space/topcam，单前视 / 前后双视）", 2)
para("页面与真源：/space/topcam（?mode=dual 或 /space/topcamdual 为前后双视）；立柱/法兰/相机机身口径与 scene.json 的顶视相机一致。三视图如下：", 9.1)
fig(os.path.join(FIGV,"shot_topcam_dual.png"), 168, "图 3  /space/topcam 前后双视三视图 + 轴测（90×25×25 相机、立柱 φ140×328、法兰 φ189×12、俯 35°、FOV 87°×58°）")
table(["参数","单前视（默认）","前后双视（mode=dual）","说明"],[
 ["立柱/法兰","φ140×328；底座法兰 φ189×12，位于黑车顶面 (0,250)","同左","立柱高 = 1 轴高 328；顶视相机由 8797 tcp-ar 真源迁移"],
 ["相机机身","90(Y)×25(Z)×25(X)，中心 x=+57.5，底层间隙 6","前 +57.5 / 后 −57.5，镜像；背净距 90","机身贴立柱 +X 边缘；镜头面 x≈74.9 越出柱边"],
 ["安装高度","相机组原点 z=334，透镜 z≈337.1","同左","底座/中座 18×36；相机中心/透镜均高于台面"],
 ["俯角/视场","35°（可 URL ?tilt= 覆盖），FOV 87°×58°","两相机同步俯 35°（对称）","HMI ② 前视窗为演示取景 48°/dist943，非此光学视场"],
 ["台面几何覆盖（z=0）","近边 x≈239，远边 x≈3282（半幅 y≈±2676）","前 +X 同单前视；后 −X 为 x≈−3282..−239","宽视场，实际有效区受分辨率/遮挡限制；按目标 ROI 做像素标定"],
], widths=[24,55,50,41], font_size=7.8)
para("俯角调节：/space/topcam 默认 35°（机械/支架固定）；页面无实时滑杆，但支持 URL 参数 ?tilt=xx 预览与 ?mode=dual 切换。装配时以支架定位面/锁紧螺钉保证 35°，并记录实际俯角与安装偏差；调角后必须复做台面标定与覆盖检查。", 9.0)

h("4.3 φ200 环前后相机（/space/camring）", 2)
para("环安装于顶视立柱上方，前后各 1 只相机，用于覆盖前黄桌与后灰桌；三视图如下：", 9.1)
fig(os.path.join(FIGV,"shot_camring.png"), 168, "图 4  /space/camring 环前后相机三视图 + 轴测（φ200 环、钢条/抱箍、前后相机 90×25×25、俯 35°）")
table(["部件/参数","尺寸与位置","说明"],[
 ["φ200 安装环","OD200 / ID168（带宽16）/ 厚14；z=433..447（中心 z=440）","环中心在立柱轴线上；环顶 z=447"],
 ["抱箍与钢条","抱箍 φ146（r=73），z=306..326；钢条 22×4×L117.8，两侧 y=±74(z316)→±88(z433)","抱箍每侧 2×M5 夹紧；环顶每侧 2×M5 压紧"],
 ["相机","2 只 90(Y)×25(Z)×25(X)，底座 34×44×10，中心 (±86,0,453)（世界 y=250），透镜 z≈456.1","前相机 +X 朝前，后相机 Rz(180°) 朝 −X；俯角 35°"],
 ["覆盖（35°，台面 z=0）","前：x≈326..4443；后：x≈−4443..−326（半幅 y≈±3621）","远场极宽；用于引导/识别时取 ROI 做标定，不把整幅当高精度"],
 ["视角分工","环前：前黄桌 Tray/翻转区/落槽复检；环后：后灰桌方盘/红绿拉环/换盘区","前后对称；与顶视相机视场互补（顶视更居中，环视更高更广）"],
], widths=[32,72,66], font_size=7.8)
h("4.4 俯角调节方式（camring 实时可调，topcam 支架/参数固定）", 2)
for b in [
 "/space/camring 提供实时滑杆：俯角 tilt 0–60°（默认 35°）、环径 ringOD 160–260（默认 200）；改变后主视/侧视/俯视/轴测同步重绘，并显示覆盖变化。",
 "俯仰几何：前相机在 /space/camring 页面绕环顶底座/相机组原点（z=453）做 Ry(tilt)；后相机先做 Rz(180°) 再 Ry(tilt)，关于 x=0 镜像，保证前后都俯向台面且顶部朝上。光轴前向 = (±cosθ, 0, −sinθ)，相机坐标/外形随 θ 更新。",
 "环径联动：ringID = ringOD−32；camX = ringOD/2−14；钢条上端 y = ringOD/2−12；环径变化会影响相机横向位置与钢条长度/倾角，页面自动联动并重绘。",
 "调角影响（数值见下表）：俯角增大 → 近边更靠近立柱、远边更近、视场覆盖变窄；俯角过小（<29°）时 58° 垂直视场上半部分不打到台面，远场无限/不可用；生产建议 30–40° 并在换型/维修后复检。",
 "锁紧与标定：调整滑杆只是页面/设计预览；实体需松开环顶 M5 螺钉调整相机底座俯仰锁紧，并记录俯角/锁紧扭矩；调角后重做相机外参与台面平面标定，更新 calib.json（真源）→ zmax_params.py。",
]: bullet(b, 8.9)
tilt_rows=[]
for item in E["cameras"].get("coverage_tilt_sweep_camring_front",[]):
    if item.get("near_x") is not None:
        tilt_rows.append([f"{item['tilt']}°", f"{item['near_x']:.0f} mm", f"{item['far_x']:.0f} mm" if item['far_x']<10000 else ">10000（远场）", "近边/远边随俯角变化；30° 以下远边极远" if item['tilt']<30 else "可用区随角度变化"])
table(["俯角 (camring 前相机)","近边 x（台面 z=0）","远边 x（台面 z=0）","说明"], tilt_rows, widths=[32,36,36,66], font_size=8.0)
para("注：覆盖数值按相机透镜中心、FOV 87°×58° 与台面 z=0 几何求交计算；实体镜头畸变、遮挡、工作距离与分辨率另在标定中评估。", 8.2, False, "64748B")

h("4.5 左右手臂相机（腕部 eye-in-hand）与 /space/tray/hmi 多视角", 2)
for b in [
 "手臂相机（腕部/eye-in-hand）：左右臂各装 1 只，随腕部运动。仿真口径：由 flange（p6）到 TCP 的工具轴定义，相机位置 = p6 −28mm·工具轴 ±52mm·侧向（右臂 +52 / 左臂 −52，镜像），光轴指向 TCP 沿工具轴前方 +170mm，FOV 87°H×58°V（与 /space/topcam 同型 90×25×25）；高度随臂姿态变化，不能按固定高度标定，需实机手眼标定。",
 "安装位置与遮挡：相机在法兰后方 28mm、侧面 52mm，视线沿吸嘴前方，避开吸盘/模块遮挡；取/放/翻转工位需在动作前静止位拍照，带时间戳/帧龄上报。",
 "/space/arm 页面展示单臂（URDF 点云 + 当前姿态 + TCP）三视图/轴测，并已画出腕部相机（eye-in-hand 仿真）：可在顶部切换 右腕(+52mm)/左腕(−52mm)/关相机，相机画在法兰后 28mm·工具轴 + 侧偏 52mm 处，带光轴、FOV87°×58° 视锥与“腕部相机”标注；相机机身按 /space/topcam 同型 90×25×25；同一关系在 HMI ④/⑤ 实时显示（真机相机装机后接入同一多视角架构）。",
]: bullet(b, 9.0)
fig(os.path.join(FIGV,"shot_arm.png"), 110, "图 5  /space/arm 单臂含腕部相机三视图 + 轴测（URDF 外形/当前姿态；右腕/左腕 ±52mm 可切换，带 FOV87°×58° 视锥，相机与 /space/topcam 同型 90×25×25）")
fig(os.path.join(FIGV,"shot_hmi_fig.png"), 168, "图 6  /space/tray/hmi 多视角（1 大 + 6 小：①场景3D、②前视、③俯视、④左腕、⑤右腕、⑥环前、⑦环后）")
para("HMI 多视角窗口定义（/space/tray/hmi，?figure=1 可免登录出图；?pane=ctl|flw|cfg|ov 切页）：", 9.1, True)
table(["窗口","名称","数据源/机位","实体口径 vs 演示口径","用途"],[
 ["① 大窗","场景 3D","/space/tray/scene?hmi=1（iframe）","浏览器 Three.js 运动学/动画","全局工位、双臂/翻转/车/盘状态"],
 ["② 小窗","前视","topcam 演示视角：取景 (650,250,0)、dist943、俯 48°","演示取景抬高；实体顶视相机 35°/FOV87×58","前黄桌/翻转区观察"],
 ["③ 小窗","俯视","场景虚拟俯视：88° 俯视、dist2000","虚拟相机（非实体）；自带引力坑显示","全局俯视/槽位监视"],
 ["④ 小窗","左腕","wristPose('L')：p6−28mm轴−52mm侧向，看 TCP+170mm；FOV58°","仿真 eye-in-hand；真实腕部相机待接入","左手取/放/翻转对位"],
 ["⑤ 小窗","右腕","wristPose('R')：p6−28mm轴+52mm侧向，看 TCP+170mm；FOV58°","仿真 eye-in-hand；真实腕部相机待接入","右手取/放/翻转对位"],
 ["⑥ 小窗","环前","φ200 环 +X 相机位姿（实体 35°、FOV58° 渲染）","实体相机口径","前黄桌 Tray/落槽/翻转"],
 ["⑦ 小窗","环后","φ200 环 −X 相机位姿（实体 35°）","实体相机口径","后灰桌方盘/拉环/换盘"],
], widths=[17,18,55,43,37], font_size=7.6)
para("窗口交互：HMI 父页通过 scene 的 __S.viewFrame(key,w,h) 取各视角 JPEG 帧（独立小渲染器，不抢主相机）；点击任意窗口标题/画面可切换放大窗，小窗不重载 iframe；各窗支持独立显示，不相互遮挡。", 8.8)

h("4.6 传感器汇总与标定/同步", 2)
table(["相机","安装位置（mm）","高度/俯角","前后/左右关系","FOV/覆盖","当前状态"],[
 ["顶视单前视","立柱顶 +X 边缘：中心 (57.5,250,334)，透镜 x≈74.9","透镜 z≈337.1，俯 35°","前（+X）看黄桌 Tray","FOV87×58；x≈239..3282","页面/场景真源；实体安装待确认"],
 ["顶视双视","前 +57.5 / 后 −57.5（y=250），背净距 90","同左，前后对称","前 +X / 后 −X","前 x≈239..3282；后 −3282..−239","页面可切换；实体待确认"],
 ["环前 camFront","φ200 环 +X：中心 (86,250,453)，透镜 z≈456","环 z 433..447，俯 35°","前（+X）看黄桌/翻转","FOV87×58；x≈326..4443","页面 + 场景已建；实体待确认"],
 ["环后 camBack","φ200 环 −X：中心 (−86,250,453)","同左","后（−X）看灰桌/换盘","x≈−4443..−326","页面 + 场景已建；实体待确认"],
 ["左/右腕部","腕部/法兰附近：p6−28mm轴 ±52mm侧向","随臂高度；光轴指向 TCP+170mm","随臂，镜像左右","FOV87°H×58°V（垂直58°）","与 /space/topcam 同型 90×25×25；仿真视图已用于 HMI；真机待接入/手眼标定"],
], widths=[22,63,32,33,36,28], font_size=7.5)
for b in [
 "标定链：固定相机（顶视/环前/环后）标定外参与工作平面 z=0；腕部相机做手眼标定；参数统一写入 calib.json → zmax_params.py，视觉/规划/场景只读同一真源。当前仿真用场景相机矩阵/真值；真实标定未验证。",
 "拍照时机与新鲜度：在抓取/翻转/放置前静止位触发；上报时间戳与帧龄，超过阈值（建议 300ms，按现场实测调整）不得闭环；YOLO 输出类别/3D box/置信度/槽位，当前实测 19 个 3D box、R7/L11、conf 均值 0.861（仿真）。",
 "同步/遮挡：前后相机安装于环内对称位置，前后视场分离；机械臂动作避开相机视线区；HMI ②/⑥/⑦ 同时观察前后，避免“只看前不看后”的单侧盲区。",
]: bullet(b, 8.9)

# ============ 5 感知与模型功能 ============
doc.add_page_break(); h("5 感知与模型功能", 1)
h("5.1 视觉引导（VEH.5.252 / /space/model/yolo）", 2)
for b in [
 "输入：顶视/环前/环后/腕部相机帧（仿真阶段为场景离屏渲染帧）；输出：2D/3D box、类别（红/绿拉环光模块）、置信度、位姿与槽位匹配；场景 3D box 数量 19（R7/L11），计划冻结为 18 件（每侧上料槽位）。",
 "流程：场景扫描/拍照 → YOLO 推理（模型 3016ms 历史实测，服务 4132ms、页面 4262ms）→ 3D 投影/槽位映射 → task_plan（3.9ms）→ task_ik（2036ms）→ 计划冻结（frozen，禁止运行中漂移）。",
 "判据：检出率/漏检率、类别与拉环颜色、3D box 重投影误差、槽位正确率、置信度；当前数值为仿真环境，真实相机/曝光/工件反光下需重新评测。",
 "不足：YOLO 3.0s 为节拍瓶颈之一；当前每循环/每批执行一次，需批处理/流水线/加速；真实相机接入与在线标定待做。",
]: bullet(b, 9.0)

h("5.2 规划（VEH.5.261 / 267 / 435）", 2)
for b in [
 "任务规划：/space/plan（task_plan）把视觉槽位/放置槽位转为左右臂任务序列；路径经流形引擎 VEH.5.435/安全通道生成，当前策略为“每件只规划一次完整通道”，避免逐段重复变化。",
 "IK/轨迹：/space/plan/ik 解 6 轴关节轨迹；关节约束：单帧 ≤0.035rad、角速度 ≤1.5rad/s、累计转角硬限 J1 3.25/J2-J3 2.6/J4-J5 2.0/J6 1.5 rad；安全通道最小余量红环 R≥99.2mm、绿环≥227.2mm（V1.0 实测），ee4 全量红环最小余量 116.9mm。",
 "规划距离（V1.0 通道直源）：红环 R 通道 (−660,−86.19,31)→(485.3,−119.11,5) 1281.1mm；绿环 R 1391.6mm；包络 20mm、最小间隙 20mm、斥力盒 3。",
 "执行约束：禁止瞬移/穿桌；轨迹段间连续插值；真实 Thor 需按手册实现插补/速度规划与动力学，仿真仅作运动学预验证。",
]: bullet(b, 9.0)

h("5.3 定位（坐标系/槽位/标定/真值）", 2)
table(["定位对象","来源/口径","数值/说明","验证/约束"],[
 ["世界/台面坐标","scene.json 真源：台面 z=0；x+ 前黄桌，−x 后灰桌；y+ 左臂侧","工作区 1910×1600；灰桌 x[−960,−360]；黄桌 x[350,950]","场景一致；实体需用标定台/基准件复测"],
 ["双臂/TCP","URDF FK/IK + 指令通道；真机真值口径为 tcp_out/latest.json（50Hz）","R 基座 (0,0,0)，L (0,500,0)；场景 arm_state 250ms 回传","真机速度/姿态/限位经 Thor/珞石控制器；无真值不出位姿"],
 ["方盘/光模块","视觉 3D box + 盘槽位映射；红盘 12 槽、绿盘 12 槽","方盘 315×230×40；模块 149.7×22.58×10；实测方盘相邻节距 24.58mm","方盘节距 24.58→ee4 clamp 24–40；槽位编号按盘类型/侧别"],
 ["Tray 槽位","Tray spec 545×380×10，3×10=30 槽；槽距实测 37.58mm","双 Tray R/L 各 30 槽；单色配方锁","槽位占用/颜色标签/满 30 才流转；禁止混放"],
 ["翻转工位","flipN (0,860,200)、flipS (0,−360,200)；叉轴 X，z=200","长叉 100×34×22，gap24，夹持 x=120；0→180°/500ms","翻后视觉复检（待加）；模块不甩飞验证需真机"],
 ["车/料盘","VEH.5.422 场景状态：blue/red cart pos/slot/tray_children；desk_trays","station(1300,250)/fwd(1300,−900)/aft(1300,1650)；蓝车2盘侧，红车6+6层","场景动画；真实 AGV 需地图/定位/避障"],
], widths=[24,52,66,26], font_size=7.5)

h("5.4 导航（VEH.5.422 / /space/tray/scene/nav）", 2)
para("VEH.5.422 是场景物理世界导航的唯一入口（hook 服务 /space/tray/scene/nav，别名 /space/nav）；执行链：服务 → space_scene_cmd 指令通道 → 场景页 80ms 轮询 → Three.js 车体/料盘执行 → cmd_ack 回传 + 状态落盘。", 9.1)
fig(os.path.join(FIGV,"fig_nav_pan_v11.png"), 168, "图 7  VEH.5.422 导航：三车位/绕行与方盘换盘路径规则")
table(["动作","请求（POST /space/nav 或 /space/tray/scene/nav）","行为/实测","约束/备注"],[
 ["status","{action:'status'}；GET /space/nav","返回节点/页面连接/车位/红蓝车/tray_children/stat","页面未连接返回 page_connected=false"],
 ["move","{action:'move',cart:'red'|'blue',target:'station'|'fwd'|'aft'|'park'}","红车 fwd→aft 绕行 4070mm/10.09s；蓝车 st→fwd 直行 1150mm/2.97s；红车 aft→st 1400mm/3.68s","速度 420mm/s；目标车位被占用返回错误；需 cart/target 必填"],
 ["swap","{action:'swap'}","站台车与停放车对开，实测 8.65s（站台红/蓝切换，盘和件随车走）","不交叉；占用/状态校验"],
 ["load_blue","{action:'load_blue'}（上车）","满 tray 飞上蓝色箱式小车顶（叠放，每侧 2 层），实测 2.16s","Tray 满/空状态校验；件挂盘随车走"],
 ["unload_red","{action:'unload_red'}（下车）","红车空 tray 回桌面，实测 2.32s，每侧 6→5 层","需要红车在站台/有 tray"],
 ["swap_pan（换盘）","后灰桌空方盘→三层架中层；顶层同色满盘→灰桌原盘位","③ 换盘已实测：红/绿空盘入中层 (−295, +40/层≤7)，满盘回灰桌；空盘 1.1s / 满盘 1.3s 设计动画","红盘→YR/YL，绿盘→R/L；纯飞入飞出，不用机械臂；纳入 422 统一调度"],
], widths=[20,54,62,32], font_size=7.4)
para("当前实现说明：车体 move/swap/load_blue/unload_red 已通过 VEH.5.422 服务实测；换盘飞运已在场景 ③ 按钮实测，但 /space/nav 的 swap_pan 统一动作与配方锁目前仍是本方案要求的调度接口（代码接入列为 P3 项，见第 11 章）。真实小车/AGV 的激光/地图/避障/安全认证不在当前仿真范围。", 8.8, True, "475569")

h("5.5 接口概览（详细约束见第 8 章）", 2)
table(["接口","用途","消费者"],[
 ["POST /space/skill/orchestrate","VEH.5.522 总调度：task=auto|cycle|vision|red|green，limit/wait/timeout","HMI 自动调度按钮/外部调度"],
 ["POST /space/skill/exec","VEH.5.271 动作执行器：joint/tcp/action","状态空间/测试脚本"],
 ["POST/GET /space/nav","VEH.5.422 导航：status/move/swap/load_blue/unload_red（+swap_pan 设计）","HMI/自动调度"],
 ["GET /space/tray/scene/cmd.json?since=N&client=...","场景页 80ms 消费指令；POST cmd_ack / arm_state 250ms 回传","场景页"],
 ["GET /space/ee.json /space/ee4.json","末端尺寸/参数真源","/space/ee、/space/ee4、方案文档"],
 ["GET /space/arm/urdf.json /pose.json","单臂外形/当前姿态（代理 8797）","/space/arm"],
 ["GET /space/state-space/nodes.json、POST /space/state-space/hook","节点/连线/hook 启停","画布/验收"],
 ["GET /space/tray/scene/scene.json","场景几何/相机/盘/模块真源","场景页/文档/图件"],
], widths=[62,67,41], font_size=7.6)

# ============ 6 执行器与末端 ============
doc.add_page_break(); h("6 执行器与末端执行器", 1)
h("6.1 双臂与翻转机构", 2)
table(["执行器","规格/位置","本轮状态","约束"],[
 ["机械臂 R/L","六轴；R(0,0,0)、L(0,500,0)；URDF FK/IK","R 末端单吸盘；L 末端 ee4 4 吸盘","关节限幅/角速度≤1.5rad/s；禁瞬移/穿桌；真机经 Thor/8793"],
 ["翻转机构 ×2","flipN (0,860,200)、flipS (0,−360,200)；叉轴 X、yaw0 同向；叉指 100×34×22 指向 +X 黄桌；gap24；夹持 x=120","绿环翻转 0→180°/500ms（单件）","叉尖 x=140 距黄桌边 210mm；真实力矩/抱闸/原位待验证"],
 ["真空末端","OVEH-10-H + VAS-15（右单杯；左 4 杯）","右单吸盘 81.6mm；左 ee4 105.6mm","共用 1 台 OVEH-10 真空，无单杯独立阀/压力传感；真机需阀与压力反馈"],
], widths=[24,64,45,37], font_size=7.8)

h("6.2 /space/ee 单吸盘末端（右手）", 2)
fig(os.path.join(FIGV,"shot_ee.png"), 163, "图 8  /space/ee 单吸盘三视图 + 轴测（Festo OVEH-10-H 107.3×50×49.6 + VAS-15 ⌀15×20，ISO 9409-1-50-4-M6 法兰）")
table(["参数","数值","说明"],[
 ["真空发生器","Festo OVEH-10-H-Q6-G18-UA-C-PNLK-R12-HRC，订货号 8205189；107.3×50×49.6 mm，415 g","真空度 92%，抽气量 18 L/min（@大气）；气源 Q6、真空口 G1/8、电气 M8×1 8 pin；过滤 40µm"],
 ["吸盘","VAS-15-1/8-PUR-B，订货号 1396087；⌀15×L20，11 g，吸持力 8.5 N @ −0.7 bar","有效直径 12.4，高度补偿 1.2mm；单杯"],
 ["法兰/接口","ISO 9409-1-50-4-M6：⌀63×12，PCD50，4×M6","珞石 xMate CR 系列末端同规格，免转接板"],
 ["安装高度/总高","法兰 12 + OVEH 49.6 + 吸盘 20 = 81.6mm（吸嘴端面距法兰）；含模块 10mm 总高 91.6mm","z=0 为法兰安装面（tool0），工具向下"],
 ["用途/场景","右手单吸盘逐件上料；单拍 1 件；绿环翻转上料（右手/左手当前单件路径）","实测红环全量 R 12 件（与左 ee4 并行，总 285s）"],
], widths=[25,80,65], font_size=7.8)

h("6.3 /space/ee4 4 吸盘并列模组（左手）", 2)
fig(os.path.join(FIGV,"shot_ee4.png"), 166, "图 9  /space/ee4 4 吸盘三视图 + 最小/最大间距对比（4×VAS-15 沿 Y 并列，一吸盘一光模块，4 件/拍）")
table(["参数","数值/说明"],[
 ["组成","OVEH-10-H（415g，18L/min）+ 150(Y)×30(X)×14 长槽歧管条（6061 铝，约 150g 估算）+ 4×(20×24×18) 吸盘滑块（M4 锁紧、O 形圈）+ 4×VAS-15 ⌀15×20（8.5N/杯）"],
 ["吸盘/模块布置","4 个 VAS-15 沿 Y 并列，4 个光模块 149.7×22.58×10 长轴沿 X 平行；杯位/模块中心 ±0.5p、±1.5p；一吸盘吸 1 个模块，共 4 件"],
 ["间距","标称 26–40mm（默认 35）；最小 26：模块净距 3.42mm、滑块间隙 6mm、外沿跨度 100.58mm；最大 40：模块净距 17.42mm、外沿跨度 142.58mm、歧管端余量 3.71mm"],
 ["场景适配","方盘实测相邻距 24.58mm → 场景 clamp 调为 24.0–40.0mm（模块净距≈2.0mm，⌀15 吸盘不干涉）；Tray 槽距 37.58mm；吸附前/放置前自动调距 24.58→37.58mm"],
 ["总高/重量/吸力","法兰 12 + OVEH 49.6 + 歧管 14 + 吸盘 20 + 模块 10 = 105.6mm；本体约 0.63kg（含 4 模块约 0.71kg）；名义吸力 4×8.5=34N（共用一个真空腔，实际随密封/平面度）"],
 ["真空控制限制","4 杯共用 1 台 OVEH-10，同吸同放；无单杯独立阀/压力开关，无法单杯补吸/缺件判定；若需单杯独立，每杯加真空阀+压力传感器"],
 ["实测","左手 ee4 3 批×4=12 件与右手单吸盘 12 件并行 285s（②上料全量）；取件 pitch 24.58→放件 37.58；全程最小安全余量 116.9mm；无碰撞/无报错"],
], widths=[28,142], font_size=7.8)

h("6.4 单吸盘 vs 4 吸盘对比", 2)
table(["对比项","单吸盘 /space/ee（右手）","4 吸盘 /space/ee4（左手）","差异/结论"],[
 ["吸盘数量","1×VAS-15 ⌀15×20","4×VAS-15 ⌀15×20","4× 并行"],
 ["每拍取件","1 个光模块","4 个光模块（一吸盘一模块）","单拍产能 4.0×"],
 ["名义吸力","8.5 N","34 N（4×8.5，共用 OVEH-10）","4×（实际受密封影响）"],
 ["总高（含模块）","91.6 mm","105.6 mm","+14mm（歧管/滑块）"],
 ["重量","约 426g（不含模块）；含模块≈446g","本体约 0.63kg；含 4 模块约 0.71kg","+约 0.2–0.28kg，需核对臂负载/惯量"],
 ["间距","固定单点","26–40mm 可调（场景 clamp 24–40）","兼容方盘 24.58 / Tray 37.58"],
 ["30 槽 Tray 取件次数","30 拍","8 批（7×4+2）","4× 减少动作次数"],
 ["12 件方盘取件","12 拍","3 批（12/4）","左 ee4 每盘 3 批"],
 ["真空独立控制","单杯（天然）","4 杯共用 1 腔（需同吸同放）","缺件/单杯失败检测需加阀/压力传感"],
 ["适用场景","右手单件精取、绿色单件翻面上料、狭窄/单点","左手批量红环直入、批量取放；绿色 4 件翻面需额外翻转工位","互补；当前右手为节拍瓶颈"],
 ["风险","单拍节拍受限；右手 30 拍拖慢整线","共用真空泄漏/单件缺失、间距机构锁紧/重复精度、重量/惯量；绿色翻转仍单件","建议右臂评估 ee4 或平衡负载；绿环 4 件翻转需新增工位"],
], widths=[24,47,58,41], font_size=7.5)

h("6.5 物料、盘、Tray 单色配方与 NG", 2)
for b in [
 "光模块 149.7×22.58×10mm，拉环厚 3.0mm（红环与上表面平齐、绿环下表面，需要翻转 180°）；方盘 315×230×40mm、每盘 12 槽；Tray 545×380×10mm、3×10=30 槽（两只：R_tray1/L_tray1）。",
 "单色配方约束（用户硬要求）：每只 Tray 的 30 个光模块必须同为绿色拉环或同为红色拉环，禁止混放；工位双 Tray 同批生产时统一配方颜色；换色前必须完成满盘下车/新车空盘上车并由调度层配方锁确认。当前场景支持 30 槽与红/绿分别上料，但配方锁/禁止混放需在 VEH.5.522/场景执行层强制（第 11 章 P3）。",
 "NG/废料盘：前黄桌不满方盘按工艺定义为废料盘；V1.1 仍未在调度层实现 NG 分支/落位，列为 P3；任何 NG 不得进入良品 Tray。",
]: bullet(b, 8.9)

# ============ 7 全流程 ============
doc.add_page_break(); h("7 单色 30 槽 Tray 全流程与调度", 1)
para("用户场景（原文要点）：左手 4 吸盘、右手单吸盘，同时上料；先上红色拉环光模块；方盘空了之后 VEH.5.422 负责换盘，补充后继续上满 Tray；Tray 满了后 VEH.5.422 负责上车、换车、Tray 盘下车；然后继续装绿色拉环到 Tray；方盘空了 VEH.5.422 换方盘，继续摆满 Tray；Tray 是 30 个绿色或 30 个红色，不能混放。", 9.1)
fig(os.path.join(FIGV,"fig_scenario_flow_v11.png"), 168, "图 10  单色 30 槽 Tray 全流程状态机（红环→换盘/换 Tray→绿环；禁止混放）")
h("7.1 配方与状态机", 2)
table(["状态/转移","进入条件","动作（负责节点）","退出口径"],[
 ["RECIPE_LOCK(color)","批次开始/换 Tray 后确认","VEH.5.522 写配方颜色 red/green；scene/orchestrator 校验 Tray 内已有颜色","仅同色允许上料；不同颜色请求拒绝/报错"],
 ["LOAD_CONCURRENT","配方锁就绪、Tray 有空槽、方盘有料","R 单吸盘 1 件/拍（右手）；L ee4 4 件/拍（左手）；红环直入，绿环先翻转 0→180°/500ms","单侧完成件数更新；任一方盘 0 件触发换盘；Tray 30 满触发满盘"],
 ["PAN_EMPTY→SWAP_PAN","后灰桌任一对应颜色方盘 0 件","VEH.5.422 调度：空盘→三层架中层（+40mm/层，≤7 层）；顶层取同色 12 件满盘→灰桌原盘位；红→YR/YL，绿→R/L","方盘 count=12 恢复；换盘完成后继续 LOAD"],
 ["TRAY_FULL→CART_FLOW","单只 Tray 计数=30 且颜色一致","VEH.5.422：load_blue（满盘上蓝车）→ swap（换车）→ unload_red（红车空盘下车）","Tray 切换为 0 件空盘；站台车/盘状态确认"],
 ["RECIPE_SWITCH","满盘下车与空盘上车完成","VEH.5.522 切 green；禁止旧颜色残留混盘","Tray 空且配方=green 才允许绿环上料"],
 ["GREEN_LOAD_FLIP","配方 green、空 Tray、绿方盘有料","R 单吸盘（绿环单件翻转上料）；L ee4 当前单件内侧杯翻转（4 件批量翻转待实现）","同 LOAD_CONCURRENT；方盘空→SWAP_PAN；30 满→CART_FLOW"],
], widths=[30,38,61,41], font_size=7.4)
h("7.2 红环阶段（左手 ee4 4 件 + 右手单吸盘并发）", 2)
for b in [
 "与 V1.0 的区别：左手改为 ee4 4 吸盘模组（一吸盘一模块，4 件/拍），右手保持单吸盘；红色拉环无需翻转，直接后灰桌红方盘 → 前 Tray 空槽。",
 "实测：② 上料全量（R12 + L12，两 Tray 各 12 件）285s；左手 3 批×4，取件 pitch 24.58mm→放件 37.58mm；最小安全余量 116.9mm；R/L 均无报错。自动调度 run#2（limit=1，R1/L4 红 + R1/L1 绿）19.47s 可见口径（红 6.73s，绿 8.57s）；保守节流口径 59.37s（红 25.15s、绿 29.40s）。",
 "30 槽满盘需要：左 8 批（7×4+2）；右 30 拍；每 12 件消耗 1 只方盘 → 每侧 30 件需 2.5 盘（2 次中途换盘+1 只余量盘）。",
]: bullet(b, 8.9)
h("7.3 方盘空 → VEH.5.422 换盘（补充后继续上满）", 2)
for b in [
 "触发：后灰桌对应颜色盘位计数为 0（空盘阈值 0；满盘阈值 12）。红盘 2 位 GR_tab0/1（y=50/450，x=−660），绿盘 2 位 G_tab0/1（y=−297.5/797.5）。",
 "换盘规则（已实测）：空盘飞入对应三层架子车中层垛顶（中层顶 z≈−295，每层 +40mm，最多 7 层）；同车顶层取同色满盘（12 件）飞入灰桌原盘位；红盘走 YR/YL，绿盘走 R/L；全程飞入飞出，不用机械臂、不做碰撞规划（用户的要求）。实测自测：GR_tab1/G_tab0 置空 → 空盘落中层 [−850,±…,−295]，R_rack0l7/YL_rack0l7 飞回灰桌；随后 ②/⑦ 上料正常。",
 "统一调度：本版方案要求 VEH.5.422 负责换盘路径导航与调度（swap_pan 动作/换盘台账）；当前 8888 场景 ③ 按钮已实现换盘飞运，422 统一动作接入与配方锁列为 P3 代码项。",
]: bullet(b, 8.8)
h("7.4 Tray 满 → VEH.5.422 上车 / 换车 / 下车", 2)
for b in [
 "典型序列（均已用 VEH.5.422 场景接口实测）：load_blue 2.16s（满 Tray 飞上蓝色箱式小车顶，叠放，每侧 2 层）→ swap 8.65s（站台车与停放车对开，红/蓝车整台切换）→ unload_red 2.32s（红车空 Tray 回桌面，每侧 6→5 层）。",
 "车位与安全约束：station(1300,250)、fwd(1300,−900)、aft(1300,1650)；速度 420mm/s；目标车位被占用直接拒绝（selftest 已验证 2 次冲突拒绝）；绕行 4070mm/10.09s；直行 1150mm/2.97s；红车 aft→st 1400mm/3.68s。",
 "配方切换：满盘下车 + 空盘上车确认后，VEH.5.522 把配方从 red 切到 green；Tray 颜色标签校验空/同色后才允许绿色上料，杜绝混放。",
]: bullet(b, 8.8)
h("7.5 绿色阶段（翻转 0→180° + 换盘 + 再满盘）", 2)
for b in [
 "绿环下表面拉环需翻转 180° 到上表面：翻转电机 0→180°/500ms（已成契约/场景实测）；翻转后视觉复检（待真机/待接入）。",
 "当前仿真：绿色阶段 R 与 L 均按下限 1 件/侧验证（R1/L1 29.40s 保守）；左手 ee4 绿色采用内侧杯 (+0.5p) 对位单件上料，未实现 4 件批量翻转；若要在绿色也享受 4× 产能，需要 4 工位翻转机构或“逐件翻转+缓冲”方案（P3 评估）。",
 "流程：绿方盘空 → VEH.5.422 换盘（绿色 R/L 三层架）；补料继续翻转到 30 件；满盘 → 同 7.4 上车/换车/下车；如此循环。",
]: bullet(b, 8.8)

# ============ 8 软件架构与接口约束 ============
doc.add_page_break(); h("8 软件架构与接口约束", 1)
h("8.1 服务与部署", 2)
table(["服务/端口","职责","关键接口","约束"],[
 ["8888 space_server","HTTP 静态页 + API + 指令通道 + 场景/HMI/视觉/规划/技能代理","/space/*","无鉴权；仅本机/局域网；不映射公网"],
 ["VEH.5.522 Orchestrator","工序编排：vision→red→green；task/limit/timeout；阶段台账","/space/skill/orchestrate，/last.json","同刻只允许 1 个调度；limit=0 全量；超时/失败保留阶段结果"],
 ["VEH.5.271 Exec","执行器：joint/tcp/action；指令排队/状态","/space/skill/exec","real_send=False；页面忙拒绝并发动作；joint 同侧替换旧指令"],
 ["VEH.5.422 Nav","物理世界导航：move/swap/load_blue/unload_red（+swap_pan 设计）","/space/nav、/space/tray/scene/nav","需 VEH.5.422 enabled + hook 指向；页面断开返回错误；车位占用拒绝"],
 ["场景通道","cmd.json 80ms 轮询 + cmd_ack + arm_state 250ms","/space/tray/scene/{cmd.json,cmd_ack,arm_state,scene.json}","只认 client 归属且 visible=true 心跳；seq 单调；动作串行"],
 ["HMI/页面","/space/tray/hmi 多视角、/space/ee、/space/ee4、/space/topcam、/space/camring、/space/arm","HTTP/JSON/iframe","HMI 总览真件/预留标签；当前仿真视图"],
 ["视觉/规划/技能","252 /space/model/yolo；261 /space/plan；267 /space/plan/ik；435 /space/manifold；268 /space/skill/flip；270 /space/skill/precision","GET/POST","仿真数据源；真机需标定/真实相机"],
], widths=[25,47,50,48], font_size=7.4)
h("8.2 接口清单与契约", 2)
table(["方法","路径","请求/响应要点","消费者/约束"],[
 ["POST","/space/skill/orchestrate","{task:auto|cycle|vision|red|green, limit:1|0, wait:true, timeout:180}；返回 stages[{name,ok,ms,result}]、run_id、ok/err","总调度；同刻单实例；写 last.json"],
 ["GET","/space/skill/orchestrate","running/stages/ok；/space/skill/orchestrate/last.json 最近完整记录","HMI 自动调度按钮/验收"],
 ["POST","/space/skill/exec","joint:{op,side,q_deg|q,dur_ms}；tcp:{op,side,xyz[mm],dur_ms}；action:{op,action,limit,wait,timeout}","执行器；real_send=False；页面忙返回错误"],
 ["GET/POST","/space/nav、/space/tray/scene/nav(.json)","GET 状态；POST {action:status|move|swap|load_blue|unload_red, cart, target, speed, wait, timeout}；响应含 state/route/stat/elapsed_ms","VEH.5.422；move 必填 cart+target；目标占用拒绝；超时 60/100/70s（move/swap/load/unload）"],
 ["GET","/space/tray/scene/cmd.json?since=N&client=CLIENT","{ok,seq,cmd:{id,kind,action,status,...}}；kind=action|joint|tcp|nav","场景页 80ms；无 client/隐藏心跳不更新 page"],
 ["POST","/space/tray/scene/cmd_ack / arm_state","cmd_ack {id,status,ok,result,err}；arm_state {client,visible,ts,action,busy,R:{q,tcp},L:{q,tcp}}","场景页回报；250ms 状态；seq 重置处理"],
 ["GET","/space/ee.json、/space/ee4.json","末端尺寸/重量/吸力/pitch 等 SPEC；ee4 当前 pitch 26–40 nominal","/space/ee、/space/ee4、文档/自检"],
 ["GET","/space/arm/urdf.json、/space/arm/pose.json","8797 URDF 点云（缓存60s）；pose：joints/tcp/quat/t/age_s/stale/src","/space/arm；当前 pose 可能 stale，需判鲜"],
 ["GET","/space/tray/scene/scene.json","几何/table/cart/tray/pan/module/cam_ring/flip_motors/racks 真源","场景/规划/文档；单位 mm"],
 ["GET/POST","/space/state-space/nodes.json、/space/state-space/hook","节点/连线/hook 状态；hook {node_id,service,method,body,note}","画布/验收；当前 10/97 enabled"],
 ["GET","/space/tray/scene/corridor.json?flow=feed&ring=red|green","安全通道/引力坑/路径（流形引擎）","通道显示/规划；每件一次完整通道"],
 ["POST","/space/plan/task_plan、/space/plan/task_ik；/space/skill/flip","计划/IK；SK13 翻转契约 real_send=False","视觉引导/上料/翻面链路"],
], widths=[12,44,86,28], font_size=7.0)
h("8.3 协议示例", 2)
code("""// VEH.5.422 导航（换车/上车/下车）
POST /space/nav  {"action":"move","cart":"red","target":"aft"}
GET  /space/nav  -> {"ok":true,"node_id":"VEH.5.422","state":{"slots":{"station":[1300,250],"fwd":[1300,-900],"aft":[1300,1650]},...}}
POST /space/nav  {"action":"swap"}
POST /space/nav  {"action":"load_blue"}     // 满 tray 上车
POST /space/nav  {"action":"unload_red"}    // 红车空 tray 下车
// 总调度
POST /space/skill/orchestrate {"task":"auto","limit":1,"wait":true,"timeout":180}
// 场景页轮询/回报
GET  /space/tray/scene/cmd.json?since=12&client=<id> -> {"ok":true,"seq":13,"cmd":{...}}
POST /space/tray/scene/cmd_ack {"id":13,"status":"done","ok":true,"result":{...}}
// 关节/TCP 直驱（real_send=False）
POST /space/skill/exec {"op":"joint","side":"R","q_deg":[-15,25,-115,-125,75,-5],"dur_ms":300}
// 页面参数示例（三视图/俯角）
/space/ee4?pitch=26  /space/ee4?pitch=40  /space/camring?tilt=35&ringOD=200  /space/topcam?mode=dual""")
h("8.4 接口约束清单", 2)
for b in [
 "单位/坐标系：长度 mm、角度 °（接口 q 为 rad 或 q_deg）；世界台面 z=0、+X 前（黄桌）、−X 后（灰桌）、+Y 左；导航车位坐标同 scene.json。",
 "实时性：场景 80ms 轮询 cmd.json；arm_state 250ms；总调度阶段超时 180s；nav move/swap/load_blue/unload_red 超时 60/100/70/70s；watchdog 100–300ms（真机设计）。",
 "指令归属/可见性：页面心跳必须带 client 且 visible=true；无 client 或后台标签心跳被忽略，避免抢指令/假绿；seq 单调，页面发现 seq 回退重置 last id。",
 "动作互斥/幂等：同刻仅一个调度；页面 busy 时新 action 拒绝；joint 同侧 pending 旧指令被替换；cmd_ack 终态 done/error/cancelled；失败保留阶段记录。",
 "安全/限幅：关节单帧 ≤0.035rad、角速度 ≤1.5rad/s、累计转角硬限；运动速度 1–1000mm/s；车体导航 420mm/s；禁止瞬移/穿桌；目标车位占用拒绝；换盘不考虑碰撞（飞入飞出）为用户明确要求。",
 "末端/真空：右手单杯 1 件/拍；左手 ee4 4 杯共用 1 台 OVEH-10，同吸同放、无单杯压力反馈；pitch 场景 clamp 24–40mm；真实负载/真空保持/掉件检测待验证。",
 "Tray/方盘状态约束：Tray 30 槽单色配方锁（红/绿不混放）；满盘阈值 30，空盘阈值 0；方盘 12 槽；换盘空盘进中层 +40mm/层≤7 层；满盘从顶层取；红/绿按侧 YR/YL vs R/L 匹配。",
 "安全边界：8888 无鉴权，仅本机/局域网；禁止映射公网；真机动作必须经 8793 授权并审计；本方案所有场景执行 real_send=False，不把浏览器动画当真实执行。",
]: bullet(b, 8.7)

# ============ 9 UPH ============
doc.add_page_break(); h("9 UPH 对比统计与左右手对比", 1)
para("口径声明：以下为开发估算/场景实测，不是真机连续 30 分钟验收。浏览器 rAF/页面可见性会显著影响墙钟，因此同时列出“可见快速冒烟”“保守节流”“全量点击”三种口径，并明确模型假设，不夸大。", 9.0)
h("9.1 实测记录", 2)
m=E["measured_v11"]
table(["口径","配置","总时长 (s)","件数","单件 (s)","UPH (件/时)","说明"],[
 ["V1.0 基线", "双臂单吸盘 auto limit=1", f"{m['baseline_v10']['total_s']:.3f}", m['baseline_v10']['pieces'], f"{m['baseline_v10']['total_s']/m['baseline_v10']['pieces']:.3f}", f"{m['baseline_v10']['uph']:.1f}", "vision6.708+red22.347+green25.953；历史基线"],
 ["V1.1 可见快速", "R 单吸盘 + L ee4；auto limit=1（run#2）", f"{m['quick_visible_run2']['total_s']:.2f}", m['quick_visible_run2']['pieces'], f"{m['quick_visible_run2']['total_s']/m['quick_visible_run2']['pieces']:.2f}", f"{m['quick_visible_run2']['uph_raw']:.0f}", "vision4.17/red6.73/green8.57；7 件短批、非稳态、不用于目标承诺"],
 ["V1.1 保守节流", "R 单吸盘 + L ee4；auto limit=1", f"{m['throttled_auto_ee4']['total_s']:.2f}", m['throttled_auto_ee4']['pieces'], f"{m['throttled_auto_ee4']['total_s']/m['throttled_auto_ee4']['pieces']:.2f}", f"{m['throttled_auto_ee4']['uph_raw']:.1f}", "vision4.82/red25.15/green29.40；保守开发口径"],
 ["V1.1 全量点击", "② 上料全量 R12+L12", f"{m['red_full_click_ee4']['elapsed_s']:.0f}", m['red_full_click_ee4']['pieces'], f"{m['red_full_click_ee4']['elapsed_s']/m['red_full_click_ee4']['pieces']:.2f}", f"{m['red_full_click_ee4']['uph']:.1f}", "左 ee4 3 批×4，右单件 12；minClr116.9mm；保守节流口径"],
], widths=[18,43,18,12,16,20,50], font_size=7.6)
h("9.2 单吸盘 vs 4 吸盘（产能对比）", 2)
table(["对比项","右手单吸盘","左手 ee4 4 吸盘","比值/说明"],[
 ["每拍件数","1","4","4.0×"],
 ["保守节拍（同拍时间 25.15s）","每拍 25.15s/件 → 143.1 件/时/臂","每拍 6.29s/件 等效 → 572.6 件/时/臂","单拍 4.0×；单件等效约 4×"],
 ["快速口径（6.73s/批）","535.0 件/时/臂","2140.0 件/时/臂","同上 4×（短批冒烟）"],
 ["30 槽 Tray 取件","30 拍（约 754.5s 保守）","8 批（7×4+2，约 201.2s 保守）","4× 次数；左完成快 3.75×"],
 ["12 槽方盘","12 拍","3 批","左换盘频次更高，需 VEH.5.422 调度"],
 ["绿色翻面","单件翻转（R 当前单件）","当前亦单件内侧杯翻转，4 件批未实现","绿色暂无 4× 收益；需 4 工位翻转/缓冲"],
 ["真空/重量","单杯，无共用问题，约 426g","4 杯共用 1 腔，约 0.63kg/0.71kg（含 4 模块）","4 吸盘增重/泄漏/缺件检测风险"],
], widths=[27,58,60,45], font_size=7.6)
h("9.3 左右手对比（当前场景）", 2)
table(["指标","右手（单吸盘）","左手（ee4）","结论"],[
 ["红环每拍完成","1 件（6.729s 快速 / 25.15s 保守）","4 件（6.729s 快速 / 25.15s 保守）","左手 4×；右手拖慢整线"],
 ["红环单臂产能","143.1 件/时（保守）/535.0（快速）","572.6 件/时（保守）/2140.0（快速）","左手单臂 4×"],
 ["绿环每拍完成","1 件（8.571s 快速 / 29.40s 保守）","1 件（当前单件翻转路径）","绿色左右同为 1 件；翻转节拍 29.4s/件"],
 ["双 Tray 60 件批（红）","30 拍 ≈ 759.3s（含 2 次换盘 4.8s）","8 批 ≈ 206.0s（含换盘）；会在右手完成前空闲","批拍由右手 759.3s 决定；左利用率 26.7%"],
 ["双 Tray 60 件批（绿）","30×29.40=882s；含换盘/换 Tray 后 899.9s","当前同 882s（单件）","绿批 UPH 240.0；需并行翻转工位"],
], widths=[30,60,60,40], font_size=7.6)
h("9.4 单色 30 槽 Tray 批模型（双 Tray 共 60 件）", 2)
para("模型假设：两只 Tray（R/L）各 30 槽、同批同色；右臂单吸盘负责 R Tray（1 件/拍、30 拍），左臂 ee4 负责 L Tray（4 件/批、30 件=8 批）；每侧每 12 件消耗 1 只方盘，需 2 次中途换盘（每次 2.4s 估算）；Tray 满后 422 上车/换车/下车循环 13.137s（load_blue 2.163 + swap 8.65 + unload_red 2.324 实测）；采用保守节拍 25.15s/拍（红）、29.40s/件（绿）。", 8.8)
u=E["uph_model_v11"]
table(["口径","时长 (s)","UPH (件/时)","说明"],[
 ["单 Tray 30 红：左手 ee4 单独", f"{u['single_tray_30_red']['left_only_s']:.1f}", f"{u['single_tray_30_red']['left_only_uph']:.1f}", "8 批×25.15 + 2 次换盘×2.4"],
 ["单 Tray 30 红：右手单吸盘单独", f"{u['single_tray_30_red']['right_only_s']:.1f}", f"{u['single_tray_30_red']['right_only_uph']:.1f}", "30 拍×25.15 + 4.8；左手约 3.75× 快"],
 ["双 Tray 60 红：L4+R1 并发（当前）", f"{u['two_trays_60_red']['wall_s']:.1f}", f"{u['two_trays_60_red']['uph']:.1f}", "右手 30 拍为主；左利用率 26.7%"],
 ["双 Tray 60 绿：L ee4 单件翻转+R 单件（当前）", f"{u['two_trays_60_green']['wall_s']:.1f}", f"{u['two_trays_60_green']['uph']:.1f}", "30×29.40；翻转 0→180/500ms"],
 ["V1.0 基线（对照）", "—", "261.8", "双臂单吸盘 4 件混批 55.007s；目标 300 未达成"],
 ["双臂 ee4 红环（设计外推，非当前）", f"{u['option_both_ee4_red']['wall_s']:.1f}", f"{u['option_both_ee4_red']['uph']:.1f}", "右手也换 ee4：8 批×25.15；仅模型外推"],
], widths=[58,27,30,65], font_size=7.6)
fig(os.path.join(FIGV,"fig_uph_compare_v11.png"), 168, "图 11  UPH 对比：单/4 吸盘、左右手实测量级与双 Tray 单色批保守模型（开发估算，非真机验收）")
h("9.5 结论与提升路径", 2)
for b in [
 "单/4 吸盘：每拍 4×（1→4 件），30 槽 Tray 取件 30 拍→8 批；左手在红环批中 4× 快，但双 Tray 线体仍被右手单吸盘 30 拍限制（保守模型红环 279.6 UPH，左利用率 26.7%）。",
 "绿色：当前左右均单件翻转（29.40s/件），双 Tray 模型 240.0 UPH；需 4 工位翻转或翻转+缓冲并行，否则绿色是更低瓶颈。",
 "若要达到/超过 300 UPH：优先给右手也配 ee4（外推红环 985.7 UPH，但需评估负载/共用真空/节拍）；或调整分工/增加翻转工位；视觉批处理/流水线降低每批 4.17s；换盘/换 Tray 与上料并行；上述均需真机连续 30min 验收，当前不宣称达标。",
 "V1.0 基线 261.8 与本版可见短批 1294 raw 不可直接比（limit=1、7 件、rAF 敏感）；本方案采用保守 25.15s/29.40s 做规划基线，避免夸大。",
]: bullet(b, 8.8)

# ============ 10 验证 ============
doc.add_page_break(); h("10 验证与证据", 1)
table(["验证项","调用/方法","实测结果","结论"],[
 ["状态空间 hook","GET /space/state-space/nodes.json","97 节点/251 连线；10 个启用（含 422、522、271）","通过"],
 ["VEH.5.422 导航","POST /space/nav（selftest 序列）","move 直行 1150mm/2.97s；绕行 4070mm/10.09s；swap 8.65s；load_blue 2.16s；unload_red 2.32s；冲突 2 次拒绝","通过（场景）"],
 ["方盘换盘","③ 换盘自测（空盘模拟）","4 盘位全满无动作提示；GR_tab1/G_tab0 置空→空盘入中层 (−850,±…,−295)，R_rack0l7/YL_rack0l7 回灰桌；换盘后 ②/⑦ 上料正常","通过（场景飞运；422 swap_pan 统一入口待接入）"],
 ["左手 ee4/右手单件","② 上料全量 + ① 自动调度","R12/L12 285s；Pitch 24.58→37.58；minClr116.9mm；自动 run#2 R1/L4+R1/L1=7 件 19.47s（可见）/59.37s（保守）","通过（仿真场景）"],
 ["三视图/视觉页面","/space/ee、/space/ee4、/space/topcam?mode=dual、/space/camring、/space/arm、/space/tray/hmi?figure=1","截图已入方案；页面无 JS 报错；camring 滑杆/环径联动；HMI 7 窗加载","通过（页面/截图层）"],
 ["HMI 多视角","/space/tray/hmi?figure=1","①场景+②前视+③俯视+④左腕+⑤右腕+⑥环前+⑦环后 可见","通过（仿真）"],
 ["真机 Thor/相机/安全","—","未接入，未实测急停/门/气压/伺服/翻转电流/真空压力/手眼标定","未验证，不得宣称"],
], widths=[24,49,68,26], font_size=7.6)
para("证据路径（本机 /home/ubuntu/zmax）：", 8.8, True)
for pth in [
 "docs/6-开阳-工程落地/state_space_system_design_20261217/evidence_v11.json（本版数值与模型假设）",
 "zmax_data/space_tray_ee4_selftest_20261218.json（左 ee4 自测：24 件/285s、pitch、minClr）",
 "zmax_data/space_nav_selftest_20261218.json（VEH.5.422 move/swap/load/unload 实测）",
 "zmax_data/space_tray_swap_selftest_20261218.json（③ 换盘测试）",
 "zmax_data/state_space_orchestrator_last.json（自动调度 run#2：19.469s / 7 件）",
 "figures/v11/*.png（ee/ee4/topcam_dual/camring/arm/hmi 截图 + 5 张方案图）",
]: bullet(pth, 8.2)
para("复核示例：curl -s http://127.0.0.1:8888/space/nav；curl -s http://127.0.0.1:8888/space/state-space/nodes.json；curl -s http://127.0.0.1:8888/space/ee4.json；打开 /space/tray/scene 后 POST /space/skill/orchestrate {task:auto,limit:1,wait:true,timeout:180}。", 8.0, False, "475569")

# ============ 11 计划风险 ============
h("11 开发计划、风险与缺口", 1)
table(["阶段","工作内容","交付/验收","前提/备注"],[
 ["P0（已完成/本版）","视觉三视图与硬件尺寸入方案；ee/ee4 接入；422 车体导航/上下车；方式换盘；自动调度与 HMI 多视角；本 Word/PPT","页面/图件/接口实测；10/97 hook；本方案文档","仿真场景；真机未接"],
 ["P1（下一阶段）","Thor 控制器适配：关节/翻转/真空/IO 命令反馈、安全联锁、8793 授权；真实相机接入（顶视/环前后/腕部）+标定/帧龄","真机单轴/单件空跑；相机图像/标定误差/帧龄验收；审计","需 Thor 手册、相机型号/安装、现场网络/IO 确认"],
 ["P2（2–3周）","VEH.5.422 统一调度扩展：swap_pan 动作接入 /space/nav；真实 AGV/小车地图/避障/安全；配方锁/单色 30 约束进 522/场景执行层","swap_pan 经 422 成功；混放请求被拒；真实小车低速验证","场景飞运已具备；真实小车安全评估"],
 ["P3（2–3周）","绿色 4 件翻面方案（4 工位或翻转+缓冲）；右手 ee4 评估；视觉批处理/加速；NG 废料盘分流/OEE","绿色 UPH 提升；连续 30min ≥300、成功率≥99%、报警可追溯","当前保守模型红 279.6/绿 240.0；不要牺牲精度/安全"],
 ["P4（验收）","真机连续运行与安全验收；仿真页只读镜像/回放","节拍/精度/安全/成功率签字","以现场真机为准，仿真不替代验收"],
], widths=[22,73,46,26], font_size=7.6)
table(["风险/缺口","等级","缓解/下一步"],[
 ["真机 Thor/相机/手眼/安全未接入，当前仅仿真","高","P1 先打通单轴/单相机；明确 real_send=False 边界；文档不宣称真机"],
 ["右手单吸盘 30 拍瓶颈，左手红环利用率仅 26.7%","高","右臂评估 ee4；或调整双手分工/增加并行工位；按模型验证节拍"],
 ["绿色翻面单件 29.4s/件，无 4 件批","高","P3 设计 4 工位翻转/翻转缓冲；翻转 500ms 已达标但上下料节拍待优化"],
 ["Tray 单色配方锁/禁止混放尚未在场景强制","高","P2 在 522/场景加 color tag/配方状态机；混放请求拒绝并记录"],
 ["方盘换盘统一入口（422 swap_pan）与真实小车安全","中","P2 接入 /space/nav；换盘纯飞运按用户要求不做碰撞，但真车需安全评估"],
 ["4 吸盘共用真空腔：缺件/漏气无单杯检测；重量 0.63/0.71kg","中","真机加单杯阀+压力开关；核对臂负载/惯量；定期检漏"],
 ["浏览器 rAF/可见性造成 UPH 墙钟差异大（19.47s vs 59.37s）","中","文档同时列快/保守口径；真机按 Thor 反馈重测；不以短批 raw UPH 承诺"],
 ["视觉/IK 耗时、NG 分流、OEE/追溯未闭环","中","P3 批处理/GPU 加速、NG 分支、统计上报；30min 连续验收"],
], widths=[74,15,79], font_size=7.6)

# ============ 12 结论 ============
h("12 结论", 1)
for b in [
 "视觉方案已按硬件尺寸/位置/角度/高度/前后关系描述完整：顶视（单前/双视 ±57.5，透镜 z≈337，俯 35°）、φ200 环前后（±86，z≈456，俯 35°，可 0–60° 调节）、左右腕部 eye-in-hand（与 topcam 同型 90×25×25、FOV87°×58°，随臂）与 HMI 7 窗多视角；/space/topcam + /space/camring 同立柱总成归为 CAM-SUBSYS 一个固定视觉子系统；/space/arm 三视图已画腕部相机并已入 PPT；三维页面与截图已入方案。",
 "末端：单吸盘 /space/ee（OVEH+VAS-15，81.6mm 嘴距、91.6mm 含模块总高）与 4 吸盘 /space/ee4（4×8.5=34N、26–40mm 可调、105.6mm 总高、共用真空）三视图及对比已明确；场景左手 ee4 4 件/拍 + 右手单吸盘 1 件/拍并行已实测。",
 "VEH.5.422 已作为物理世界导航统一入口启用（10/97 hook），红/蓝车 move/swap/load_blue/unload_red 与方盘换盘规则均有实测/规则；单色 30 槽 Tray 全流程状态机已定义。",
 "UPH 如实：单拍 4×；双 Tray 60 件保守模型红 279.6、绿 240.0，右手单吸盘与绿色单件翻转为瓶颈；基线 300 未宣称达成；右臂 ee4 仅设计外推，需真机/安全/质量验收。",
 "当前仍为仿真场景（real_send=False）；Thor/真实相机/手眼标定/安全联锁/8793 授权/真实小车/配方锁/绿色 4 件翻面/NG 分流为下一阶段 P1–P3，需按第 11 章闭环，不以仿真替代真机验收。",
]: bullet(b, 9.0)
doc.save(OUT)
print("saved", OUT)

"""摆盘节拍 / UPH / 甘特 / 传感器-执行器 BOM 的 Excel 生成器。

唯一实跑口径：/space/tray/scene_marvin_900 教师模式 2026-12-24 07:22:02–07:35:02
完整 7 盘（红4→绿2→黄1，210 件，780 s）：
  红 120件/255s = 2.13 s/件 · 1694 件/h
  绿  60件/300s = 5.00 s/件 ·  720 件/h
  黄  30件/225s = 7.50 s/件 ·  480 件/h
  整线 210件/780s = 3.71 s/件 · 969 件/h
不再使用任何理论推算值或 __PHYS.log 峰值。
"""
import io
import os
import time
from datetime import datetime, timedelta

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

SRC = "数据源：/space/tray/scene_marvin_900 教师模式 2026-12-24 07:22:02–07:35:02 完整 7 盘 / 210 件实跑；整线 3.71 s/件 · 969 件/h"
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GANTT_PNG = os.path.join(BASE_DIR, "docs", "assets", "fig_gantt_900.png")

MEASURED = [
    ("配置1 标准摆盘（红）", "红·不翻面", "07:22:02–07:26:17", "4 盘", 120, 255, 2.13, 1694, "含 4 次满盘换盘"),
    ("配置2 增加翻面（绿）", "绿·翻面", "07:26:17–07:31:17", "2 盘", 60, 300, 5.00, 720, "翻转 180° + 二次对位 + 2 次换盘"),
    ("配置3 带散热面（黄）", "黄·散热片", "07:31:17–07:35:02", "1 盘", 30, 225, 7.50, 480, "薄片夹慢速侧夹 + 表面视觉 + 力控贴合 + 换盘"),
    ("整线合计", "红4+绿2+黄1", "07:22:02–07:35:02", "7 盘", 210, 780, 3.71, 969, "scene_marvin_900 教师完整 7 盘实跑"),
]

# 真实教师实跑时间线：由 /tmp/zmax_scene_beats.jsonl (sid a7fpz) 的 occ/换盘/工具切换时间戳拆出
# (阶段, 盘/块, 类型, 开始偏移s, 时长s, 说明)
_T0 = datetime(2026, 12, 24, 7, 22, 2)


def _clk(sec):
    return (_T0 + timedelta(seconds=int(sec))).strftime("%H:%M:%S")


TIMELINE = [
    ("红·配置1", "红1盘", "摆盘", 0, 57, "R单1件+L4件=5件/拍，红色不翻面"),
    ("红·配置1", "换盘1", "换盘", 57, 6, "满盘→红车右侧；空 tray→黄桌"),
    ("红·配置1", "红2盘", "摆盘", 63, 54, "R1+L4=5件/拍"),
    ("红·配置1", "换盘2", "换盘", 117, 6, "满盘换盘 + 空 tray 补位"),
    ("红·配置1", "红3盘", "摆盘", 123, 48, "R1+L4=5件/拍"),
    ("红·配置1", "换盘3", "换盘", 171, 6, "满盘换盘 + 空 tray 补位"),
    ("红·配置1", "红4盘", "摆盘", 177, 75, "R1+L4=5件/拍，含空方盘换满盘"),
    ("红·配置1", "换盘4", "换盘", 252, 3, "第4满盘→红车右侧，进入绿色阶段"),
    ("绿·配置2", "绿1盘", "摆盘", 255, 105, "右单吸 flipS + 左4吸盘 flipN 前后双叉；翻180°后入tray"),
    ("绿·配置2", "换盘1", "换盘", 360, 6, "满盘换盘 + 空 tray 补位"),
    ("绿·配置2", "绿2盘", "摆盘", 366, 183, "4件分2批翻面 + 空方盘换满盘"),
    ("绿·配置2", "换盘2", "换盘", 549, 6, "第2满盘→红车右侧，进入黄色阶段"),
    ("黄·配置3", "黄盘准备", "换夹", 555, 13, "黄盘上桌准备；R/L 双臂自动换 T 位薄片夹"),
    ("黄·配置3", "黄1盘", "摆盘", 568, 212, "薄片夹侧夹，接近慢速×3，R1+L1=2件/拍，15拍/盘"),
]

# 甘特图拆解步骤（与 scene 页面 STEP_LABEL/RED_ROWS/GREEN_ROWS 同源）
STEPS = [
    ("红·配置1（不翻面）", "红", 1, "接近", "approachRed / approach", "吸盘垂直下降至源方盘上方", "R单/L4；黄阶段同6步但薄片夹接近慢速×3"),
    ("红·配置1（不翻面）", "红", 2, "吸取", "pickRed / pick / pick4", "真空吸附模块（右1件/左4件）", "红色直入不翻面；左4吸盘间距24.58→37.58mm"),
    ("红·配置1（不翻面）", "红", 3, "抬起", "liftRed / lift / lift4", "垂直抬升 50mm", "每次取放抬升固定50mm"),
    ("红·配置1（不翻面）", "红", 4, "移载", "overRed / over / over4", "弧线绕行至 tray 上方", "绕机器人本体/翻转电机/治具；半径430→500→580兜底"),
    ("红·配置1（不翻面）", "红", 5, "放置", "placeRed / place / place4", "垂直下放至 tray 槽位", "R1+L4=5件/拍，不与同槽冲突"),
    ("红·配置1（不翻面）", "红", 6, "退出", "retreatRed / retreat / retreat4", "垂直退出 50mm / 回安全位", "满盘触发换盘"),
    ("绿·配置2（翻面）", "绿", 1, "吸取", "pick / pick4", "从后灰桌绿盘吸起", "L 4吸盘一次4件 / R 单吸盘1件"),
    ("绿·配置2（翻面）", "绿", 2, "送夹", "toClamp", "送入翻转电机叉口（θ=0）", "右 flipS 单前叉 / 左 flipN 前后双叉"),
    ("绿·配置2（翻面）", "绿", 3, "退避", "retract", "退出夹持位", "为翻转电机旋转让位"),
    ("绿·配置2（翻面）", "绿", 4, "翻面", "flip", "绕 X 轴翻转 180°", "EPAS 一体化伺服；演示正翻167ms/回零140ms；左4件分2批"),
    ("绿·配置2（翻面）", "绿", 5, "再吸", "pickFlipped", "吸盘吸回已翻件", "翻面后二次对位"),
    ("绿·配置2（翻面）", "绿", 6, "放置", "place / place4", "放入 tray 槽位/4连槽", "绿色翻面件全部 rotation.x=180°"),
    ("绿·配置2（翻面）", "绿", 7, "停放", "park", "空夹/回停放位", "等待下一拍/换盘"),
    ("黄·配置3（散热片）", "黄", 1, "接近", "approachRed", "薄片夹慢速下降至散热片两侧", "接近时间×3（实测 approach≈3371ms）"),
    ("黄·配置3（散热片）", "黄", 2, "吸取", "pickRed", "薄片夹侧夹散热片", "T位薄片夹；CUP=67，不放真空"),
    ("黄·配置3（散热片）", "黄", 3, "抬起", "liftRed", "垂直抬升 50mm", "散热片高8mm，总高18mm"),
    ("黄·配置3（散热片）", "黄", 4, "移载", "overRed", "绕行至 tray 上方（转场Z_RED=380）", "左薄片夹低位避让 flipN 低座"),
    ("黄·配置3（散热片）", "黄", 5, "放置", "placeRed", "垂直下放至 tray 槽位", "R1+L1=2件/拍，15拍/盘"),
    ("黄·配置3（散热片）", "黄", 6, "退出", "retreatRed", "垂直退出 / 回停放位", "黄盘为第7盘，满盘后停止不再换盘"),
]

# BOM：所有传感器、执行器、控制器/算力（类别, 名称, 型号/规格, 数量, 单位, 安装位置, 功能/工作范围, 状态/来源, 参考成本）
BOM = [
    ("传感器", "头部前视相机", "Gemini 335，90×25×30；Depth 90×65° / RGB 86×55°", 1, "台", "机器人头部局部(+90,0,1500)，+X，下俯35°", "前方中远场0.31–3.0m：前桌远端/对向车/人员通道", "仿真真源已定义；真机铭牌/外参待核", "待核价"),
    ("传感器", "头部后视相机", "Gemini 335，90×25×30；Depth 90×65° / RGB 86×55°", 1, "台", "机器人头部局部(−90,0,1500)，−X，下俯35°", "后向中远场0.31–3.0m：后灰桌/备料架/后通道", "仿真真源已定义；真机铭牌/外参待核", "待核价"),
    ("传感器", "头部左侧视相机", "Gemini 305，42×42×23；Depth 88×65° / RGB 94×68°", 1, "台", "机器人头部局部(0,+144,1500)，+Y，下俯35°", "左侧近场0.29–1.5m：侧向人员/防夹/治具高位", "仿真真源已定义；真机铭牌/外参待核", "待核价"),
    ("传感器", "头部右侧视相机", "Gemini 305，42×42×23；Depth 88×65° / RGB 94×68°", 1, "台", "机器人头部局部(0,−144,1500)，−Y，下俯35°", "右侧近场0.29–1.5m：侧向人员/防夹/治具高位", "仿真真源已定义；真机铭牌/外参待核", "待核价"),
    ("传感器", "胸前相机", "Gemini 435，FOV 87×58°；浅色嵌入平面", 1, "台", "局部(+75,0,1100)，+X，下俯40°", "胸前近场0.13–1.2m：台面补盲/前方近场（HMI②）", "仅900变体显示；嵌入不突出", "待核价"),
    ("传感器", "环前相机", "RealSense D435，90×25×25；FOV 87×58°", 1, "台", "世界约(86,250,453)，台面以上453mm，+X，下俯35°", "台面/tray俯视辅助0.22–1.5m（HMI⑥）", "真机为RealSense D435（固件5.15.1.55）", "待核价"),
    ("传感器", "环后相机", "RealSense D435，90×25×25；FOV 87×58°", 1, "台", "世界约(−86,250,453)，台面以上453mm，−X，下俯35°", "后方桌面/走道俯视辅助（HMI⑦，正立输出）", "真机为RealSense D435；倒置安装已软件校正", "待核价"),
    ("传感器", "腕部相机（eye-in-hand）", "仿真 eye-in-hand；真机型号待定", 2, "台", "左右臂末端随动", "近距末端定位/检测；真机接入补手眼外参", "仿真/预留（真实手眼待标定）", "待核价"),
    ("传感器", "真空压力传感器", "真空压力开关/压力检测（具体型号待定）", 1, "套", "吸盘真空管路（R/L）", "吸附确认真空建立，防漏吸/掉件", "待接（当前仿真未建模真空）", "待核价"),
    ("传感器", "薄片夹力控传感器", "力觉/电流估计（具体型号待定）", 1, "套", "薄片夹T（左右T位）", "黄色散热片侧夹力控/贴合确认", "待接（当前场景按逻辑判据）", "待核价"),
    ("传感器", "安全急停/安全光幕", "急停按钮+安全光幕（按现场安全规范）", 1, "套", "工位周边/操作侧", "急停/人员进入保护；设计目标 PLd/Cat.3", "待接（仿真仅逻辑碰撞/行程限位）", "待核价"),
    ("执行器", "六轴机械臂", "M6S CCS-809 6轴×2（URDF真源）", 2, "台", "机器人立柱两侧肩座 z=1290；工作空间覆盖前后桌", "全部取放/翻转搬运；900仿真关节限速3.1rad/s、平移1.7m/s", "真机型号/铭牌待现场核对", "58,000 元/台（BOM_COST参考）"),
    ("执行器", "右臂末端单吸盘 S", "单吸盘（VAS类），单件抓取", 1, "套", "右臂腕部法兰；治具S位(y=−433.5)", "红/绿每拍1件；红色不翻面直入 tray", "仿真真源；真机规格待核", "待核价"),
    ("执行器", "左臂末端四吸盘 Q", "4×VAS-15，杯距24.58→37.58mm（间距35mm）", 1, "套", "左臂腕部法兰；治具Q位(y=797.5/−297.5)", "红/绿每拍4件；与右臂合计5件/拍，不与同槽冲突", "仿真真源；真机规格待核", "待核价"),
    ("执行器", "薄片夹 T", "侧夹散热片；长指100×34×22×2；CUP=67；不启用真空", 2, "套", "三工位治具T位：R y=−161.5 / L y=661.5", "黄色散热片（IHS）侧夹慢速×3+表面视觉+力控贴合；每拍R1+L1=2件", "每臂1套（左右T位）；仿真真源", "待核价"),
    ("执行器", "三工位换夹治具", "180×460×12（底板180×460×10+面板160×440×2）；S/Q/T间距136", 2, "套", "R中心(415,−297.5) / L中心(415,797.5)", "机器人自动换单吸/四吸/薄片夹；带锁止气缸", "双端一致；仿真真源", "待核价"),
    ("执行器", "翻转电机 flipS", "EPAS一体化伺服 150×82×82；0–180°；轴高z=200；单前叉", 1, "台", "flipS (91,−489,200)", "绿色拉环翻面180°（右臂单件）；演示正翻167ms/回零140ms", "型号/额定扭矩/编码器/供电/协议现场铭牌待确认", "待核价"),
    ("执行器", "翻转电机 flipN", "EPAS一体化伺服 150×82×82；0–180°；前后双叉；本体下沉−90mm", 1, "台", "flipN (91,980,200)", "绿色拉环翻面180°（左臂4件分2批）；后叉供左臂4连翻", "型号/额定扭矩/编码器/供电/协议现场铭牌待确认", "待核价"),
    ("执行器", "一分四真空发生器", "一分四真空发生器+压力开关/单向阀", 1, "套", "吸盘真空回路（右臂末端/吸盘）", "4路真空分配、快速破真空", "参考 zmax_project_bom B04；真机配置待核", "待核价"),
    ("执行器", "锁止气缸（换夹治具）", "治具端面锁止气缸（随治具）", 2, "套", "R/L三工位治具端面（y=210端）", "换夹治具锁止/释放", "随治具；仿真只建锁止体", "待核价"),
    ("控制器/算力", "Thor 控制器（域控制器）", "NVIDIA Jetson AGX Thor T5000（算力单元）", 1, "台", "工位电控柜/机载主控", "主计算：视觉感知/规划/调度/模型推理（L2–L5）", "产品BOM口径；参考 BOM_COST「Thor T5000 算力单元 2.50万」；采购核价", "25,000 元/台（参考）"),
    ("控制器/算力", "实时控制单元", "NVIDIA Jetson AGX Orin 32GB", 1, "台", "机器人本体/真机控制侧", "真机位姿桥/实时驱动/相机采集（现场真机链路）", "现场在用；与Thor分层/阶段配置需确认", "待核价"),
    ("控制器/算力", "边缘工控机", "Intel 550C（当前服务主机）", 1, "台", "工位旁/产线局域网", "8888 场景/HMI/训练/服务；4060旁路测试", "当前真实部署；产品BOM可选Thor T5000", "待核价"),
    ("控制器/算力", "机械臂控制器", "珞石 xCore 机器人控制器（双臂）", 1, "套", "机器人电控柜/产线网192.168.23.160", "双臂运动控制/xCoreSDK接口", "真机已接入；具体型号/轴数按现场铭牌", "待核价"),
]

HDR = PatternFill("solid", fgColor="1F4E78")
WHITE = Font(color="FFFFFF", bold=True, size=11)
B = Font(bold=True)
KEY = PatternFill("solid", fgColor="FFF2CC")
_side = Side(style="thin", color="BFC9D4")
TH = Border(left=_side, right=_side, top=_side, bottom=_side)
CEN = Alignment(horizontal="center", vertical="center")
WRAP = Alignment(wrap_text=True, vertical="center", horizontal="left")


def _title(ws, title, sub="", ncol=10):
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=15, color="1F4E78")
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    ws["A2"] = sub or SRC
    ws["A2"].font = Font(size=9, color="666666")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncol)


def _sheet(wb, name, title, headers, data, sub="", widths=None):
    ws = wb.create_sheet(name)
    _title(ws, title, sub, max(9, len(headers)))
    for j, h in enumerate(headers, 1):
        c = ws.cell(row=4, column=j, value=h)
        c.fill = HDR
        c.font = WHITE
        c.alignment = CEN
        c.border = TH
        if widths and j <= len(widths):
            ws.column_dimensions[get_column_letter(j)].width = widths[j - 1]
    for i, row in enumerate(data, 5):
        is_total = i == len(data) + 4
        for j, val in enumerate(row, 1):
            c = ws.cell(row=i, column=j, value=val)
            c.border = TH
            if j in (1, len(row)):
                c.alignment = WRAP
            else:
                c.alignment = CEN
            if is_total:
                c.font = B
            if isinstance(val, (int, float)) and "UPH" in str(headers[j - 1]):
                c.fill = KEY
                c.font = Font(bold=True, color="C00000")
    ws.freeze_panes = "A5"
    return ws


def _build_workbook():
    wb = Workbook()
    ws = wb.active
    ws.title = "UPH总览"
    _title(ws, "摆盘节拍 / UPH — 三种配置实测（scene_marvin_900 教师实跑）")
    headers = ["配置", "颜色/工艺", "实跑区间", "盘数", "件数", "阶段时长 (s)", "单件节拍 (s)", "实测 UPH (件/h)", "说明"]
    widths = [24, 14, 22, 9, 8, 13, 13, 16, 40]
    for j, h in enumerate(headers, 1):
        c = ws.cell(row=4, column=j, value=h)
        c.fill = HDR
        c.font = WHITE
        c.alignment = CEN
        c.border = TH
        ws.column_dimensions[get_column_letter(j)].width = widths[j - 1]
    for i, row in enumerate(MEASURED, 5):
        is_total = i == len(MEASURED) + 4
        for j, val in enumerate(row, 1):
            c = ws.cell(row=i, column=j, value=val)
            c.border = TH
            c.alignment = WRAP if j in (1, 9) else CEN
            if is_total:
                c.font = B
            if j == 8:
                c.fill = KEY
                c.font = Font(bold=True, color="C00000")
    ws.freeze_panes = "A5"

    ws2 = _sheet(
        wb, "三配置UPH", "三种工艺配置 · 实测 UPH 对照（非理论值）",
        headers, MEASURED,
        "公式：UPH = 件数 ÷ 阶段时长(s) × 3600；整线校验 210÷780×3600 = 969 件/h",
        widths,
    )
    chart = BarChart()
    chart.type = "col"
    chart.title = "三配置实测 UPH (件/h)"
    chart.add_data(Reference(ws2, min_col=8, min_row=4, max_row=7), titles_from_data=True)
    chart.set_categories(Reference(ws2, min_col=1, min_row=5, max_row=7))
    chart.height = 8
    chart.width = 16
    ws2.add_chart(chart, "K4")

    acts = [
        ("红·标准摆盘", "07:22:02–07:26:17", "4 盘", 120, 255, 2.13, 1694, "抓取→移动→放置；4 次满盘换盘", "不翻面"),
        ("绿·翻面摆盘", "07:26:17–07:31:17", "2 盘", 60, 300, 5.00, 720, "翻转 180° + 二次对位 + 换盘", "翻面后放 tray"),
        ("黄·散热面摆盘", "07:31:17–07:35:02", "1 盘", 30, 225, 7.50, 480, "薄片夹慢速侧夹 + 表面视觉 + 力控贴合 + 换盘", "散热片侧夹"),
        ("整批合计", "07:22:02–07:35:02", "7 盘", 210, 780, 3.71, 969, "红4+绿2+黄1", "教师完整 7 盘"),
    ]
    _sheet(wb, "动作拆解", "三色实测节拍拆解（含换盘/翻转/散热片动作）",
           ["阶段", "实跑区间", "盘数", "件数", "时长 (s)", "单件节拍 (s)", "实测 UPH (件/h)", "主要动作", "备注"],
           acts, "", [16, 22, 9, 8, 11, 13, 16, 46, 24])

    _sheet(wb, "辅助动作", "阶段内辅助动作（按 900 实跑阶段记录）",
           ["阶段", "辅助动作", "说明", "", "", "", "", "", ""],
           [["红", "换盘 4 次", "4 盘满盘换盘，计入 255 s", "", "", "", "", "", ""],
            ["绿", "翻面 180° + 二次对位 + 换盘 2 次", "翻面与换盘计入 300 s", "", "", "", "", "", ""],
            ["黄", "薄片夹慢速侧夹 + 表面视觉 + 力控贴合 + 换盘 1 次", "全部计入 225 s", "", "", "", "", "", ""]],
           "", [12, 46, 46, 8, 8, 8, 8, 8, 8])

    # 甘特图：实跑 14 段 + 嵌入甘特图
    gdata = [[ph, blk, kind, _clk(off), _clk(off + dur), dur, off, off + dur, note] for ph, blk, kind, off, dur, note in TIMELINE]
    gws = _sheet(wb, "甘特图", "整批 7 盘实跑甘特图（07:22:02–07:35:02，总 780 s；14 段 = 7 盘摆盘 + 6 次换盘 + 1 次换夹）",
                 ["阶段", "盘/块", "类型", "开始", "结束", "时长 (s)", "开始偏移 (s)", "结束偏移 (s)", "说明"],
                 gdata, "来源：/tmp/zmax_scene_beats.jsonl（sid a7fpz）occ/换盘/工具切换时间戳；与 HMI/系统设计 UPH 同源",
                 [15, 11, 8, 10, 10, 10, 13, 13, 46])
    total_row = len(gdata) + 5
    gws.cell(row=total_row, column=1, value="合计").font = B
    gws.cell(row=total_row, column=2, value="7盘").font = B
    gws.cell(row=total_row, column=3, value="").border = TH
    gws.cell(row=total_row, column=6, value=780).font = B
    if os.path.exists(GANTT_PNG):
        try:
            img = XLImage(GANTT_PNG)
            img.width = 1080
            img.height = int(1080 * 0.42)
            gws.add_image(img, "A%d" % (total_row + 3))
        except Exception:
            pass

    # 甘特拆解步骤
    step_rows = [[a, b, c, d, e, f, g] for a, b, c, d, e, f, g in STEPS]
    _sheet(wb, "甘特拆解步骤", "scene_marvin_900 甘特图拆解步骤（红6步 / 绿7步 / 黄6步；与场景 STEP_LABEL 同源）",
           ["配置/工艺", "颜色", "步骤号", "甘特步骤名", "场景步骤tag", "动作说明", "关键参数/备注"],
           step_rows, "红/黄：接近→吸取→抬起→移载→放置→退出；绿：吸取→送夹→退避→翻面→再吸→放置→停放",
           [22, 6, 8, 12, 28, 38, 52])

    # BOM 清单
    bom_rows = []
    for i, r in enumerate(BOM, 1):
        bom_rows.append([i] + list(r))
    bws = _sheet(wb, "BOM清单", "传感器 / 执行器 / 控制器 BOM 清单（Z100FD 摆盘工位，含相机、翻转电机、Thor控制器）",
                 ["序号", "类别", "物料名称", "型号/规格", "数量", "单位", "安装位置", "功能/工作范围", "状态/来源", "参考成本"],
                 bom_rows, "传感器 11 项（7 相机 + 腕部2 + 3 待接传感）；执行器 9 项；控制器/算力 4 项（含 Thor T5000）。参考成本仅 Thor/机械臂有 BOM_COST 依据，其余采购未核价",
                 [6, 12, 20, 46, 6, 7, 34, 44, 40, 22])
    cat_row = len(bom_rows) + 6
    for label, cat in [("传感器小计", "传感器"), ("执行器小计", "执行器"), ("控制器/算力小计", "控制器/算力")]:
        n = sum(1 for r in BOM if r[0] == cat)
        bws.cell(row=cat_row, column=2, value=label).font = B
        bws.cell(row=cat_row, column=2).border = TH
        bws.cell(row=cat_row, column=4, value="%d 项" % n).border = TH
        bws.cell(row=cat_row, column=4).font = B
        cat_row += 1

    _sheet(wb, "参数与达标", "实测参数与达标核对",
           ["指标", "数值", "口径/说明", "", "", "", "", "", ""],
           [["数据源", "scene_marvin_900 教师实跑", "2026-12-24 07:22:02–07:35:02", "", "", "", "", "", ""],
            ["批次", "7 盘 / 210 件", "红4→绿2→黄1", "", "", "", "", "", ""],
            ["整线时长", "780 s（13 min）", "210 件", "", "", "", "", "", ""],
            ["整线单件节拍", "3.71 s/件", "780 ÷ 210", "", "", "", "", "", ""],
            ["整线 UPH", "969 件/h", "210 ÷ 780 × 3600；目标 900 已达成", "", "", "", "", "", ""],
            ["红配置 UPH", "1694 件/h", "120 ÷ 255 × 3600", "", "", "", "", "", ""],
            ["绿配置 UPH", "720 件/h", "60 ÷ 300 × 3600", "", "", "", "", "", ""],
            ["黄配置 UPH", "480 件/h", "30 ÷ 225 × 3600", "", "", "", "", "", ""]],
           "", [20, 26, 34, 8, 8, 8, 8, 8, 8])

    _sheet(wb, "口径与来源", "口径与来源",
           ["项目", "定义/说明", "", "", "", "", "", "", ""],
           [["UPH 定义", "件数 ÷ 时长(小时)；本表全部采用 900 教师实跑 7 盘/210 件数据", "", "", "", "", "", "", ""],
            ["数据源", "/space/tray/scene_marvin_900 页面实测（07:22:02–07:35:02）", "", "", "", "", "", "", ""],
            ["甘特来源", "/tmp/zmax_scene_beats.jsonl sid a7fpz：occ=30/换盘/工具切换时间戳", "", "", "", "", "", "", ""],
            ["红/绿并行", "每拍右 1 件 + 左 4 件 = 5 件并行，无额外乘 2", "", "", "", "", "", "", ""],
            ["HUD 实时值", "运行中实测节拍/UPH 按有效用时动态累计（如 07:29:27 1.94 s/件 · 1859 件/h）；本表按完整批次 969 口径", "", "", "", "", "", "", ""],
            ["基准线", "1741 件/h 为外部产线参考/目标线，不是本场景配置实测值", "", "", "", "", "", "", ""],
            ["BOM 口径", "传感器/执行器/控制器清单与 docs/tray_system_design.md §3.4 同源；Thor T5000 参考 BOM_COST 2.50万", "", "", "", "", "", "", ""]],
           "", [18, 86, 8, 8, 8, 8, 8, 8, 8])

    for w in wb.worksheets:
        w.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        w.page_setup.orientation = "landscape"
        w.page_setup.fitToWidth = 1
        w.page_setup.fitToHeight = 0
    return wb


def build_bytes():
    buf = io.BytesIO()
    _build_workbook().save(buf)
    stats = dict(uph_total=969, uph_red=1694, uph_green=720, uph_yellow=480,
                 t_total=780, pieces=210, batches=7,
                 source="scene_marvin_900 teacher 07:22:02-07:35:02",
                 sheets=9, bom_items=len(BOM))
    name = "Z100FD_摆盘系统_甘特_UPH_BOM_%s.xlsx" % time.strftime("%Y%m%d_%H%M")
    return buf.getvalue(), name, stats


if __name__ == "__main__":
    data, name, stats = build_bytes()
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", name)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as f:
        f.write(data)
    print({"file": out, "bytes": len(data), **stats})

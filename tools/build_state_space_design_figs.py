# -*- coding: utf-8 -*-
"""生成状态空间工位系统工程设计图 (架构 / 传感器与执行器布置 / 调度执行链路)"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle, Circle, FancyArrowPatch, Polygon
from matplotlib.font_manager import FontProperties

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "docs", "6-开阳-工程落地", "state_space_system_design_20261217", "figures")
os.makedirs(OUT, exist_ok=True)
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FP = FontProperties(fname=FONT)
FPB = FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
import matplotlib.font_manager as _fm
_fm.fontManager.addfont(FONT)
_CN = FontProperties(fname=FONT).get_name()
matplotlib.rcParams["font.family"] = _CN

def txt(ax, x, y, s, size=10, color="#0f172a", weight="normal", ha="center", va="center"):
    ax.text(x, y, s, fontproperties=(FPB if weight == "bold" else FP),
            fontsize=size, color=color, ha=ha, va=va, linespacing=1.45)

def box(ax, x, y, w, h, title, sub="", fc="#eef6ff", ec="#2b6cb0", tc="#12304a", size=10):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.25,rounding_size=0.9",
                                fc=fc, ec=ec, lw=1.3))
    if title and sub:
        txt(ax, x + w / 2, y + h * 0.68, title, size=size, color=tc, weight="bold")
        txt(ax, x + w / 2, y + h * 0.30, sub, size=size - 1.8, color="#475569")
    elif sub:
        txt(ax, x + w / 2, y + h / 2, sub, size=size - 1.0, color="#12304a")
    else:
        txt(ax, x + w / 2, y + h / 2, title, size=size, color=tc, weight="bold")

def arrow(ax, x1, y1, x2, y2, color="#475569", lw=1.4, style="-|>"):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=11,
                                 color=color, lw=lw))

# ---------------- 1. 系统架构 ----------------
fig, ax = plt.subplots(figsize=(13.333, 7.5), dpi=200)
ax.set_xlim(0, 100); ax.set_ylim(0, 56); ax.axis("off")
fig.patch.set_facecolor("#ffffff")
txt(ax, 50, 53.4, "Z-MAX 状态空间工位 · 系统总体架构（感知—规划—调度—执行—控制）", 16.5, "#0b2545", "bold")

# layers: (y, h, name, desc, fc, ec, has_service_row)
layers = [
    (41.5, 9.2, "感知层", "", "#e8f5ff", "#2b6cb0", True),
    (30.5, 9.2, "规划与状态空间层", "", "#eefbf3", "#237a57", True),
    (19.5, 9.2, "调度层 VEH.5.522", "总调度 Orchestrator：任务编排 / 状态机 / 批次 / 超时重试 / 阶段记录", "#fff7e6", "#a15c00", False),
    (8.5, 9.2, "执行层 VEH.5.271", "动作执行器：指令队列 / 实时关节与 TCP 直驱 / 场景动作 / 状态回传", "#f3edff", "#5b3ea8", False),
    (0.0, 6.6, "控制与硬件层", "Thor 控制器 · EtherCAT/伺服 · 双臂 6 轴×2 · 翻转电机×2 (轴 X, z=200) · VAS-15 真空吸盘 (81.6mm) · 急停/门/气压 I/O", "#f1f5f9", "#334155", False),
]
for y, h, name, desc, fc, ec, has_row in layers:
    ax.add_patch(FancyBboxPatch((2.0, y), 96.0, h, boxstyle="round,pad=0.3,rounding_size=1.0",
                                fc=fc, ec=ec, lw=1.5, alpha=0.96))
    ax.add_patch(FancyBboxPatch((2.8, y + 0.9), 18.0, h - 1.8, boxstyle="round,pad=0.2,rounding_size=0.7",
                                fc="#ffffff", ec=ec, lw=1.1))
    if has_row:
        txt(ax, 11.8, y + h / 2 + 1.2, name, 11.5, ec, "bold")
        sub = "相机采集 + 标定 + YOLO/位姿" if "感知" in name else "记忆总线 · 语义/几何/技能规划"
        txt(ax, 11.8, y + h / 2 - 1.4, sub, 7.4, "#475569")
    else:
        txt(ax, 11.8, y + h / 2, name, 11.2, ec, "bold")
        if desc:
            if y > 1:
                txt(ax, 61.0, y + h / 2, desc, 10.2, "#1f2937")
            else:
                txt(ax, 61.0, y + h / 2, desc, 8.5, "#1f2937")

# perception service boxes
serv = [
    (22.5, 18.0, "环视前相机 camera\nφ200 环 +X · 俯 35°\n90×25×25"),
    (42.0, 18.0, "环视后相机 camera\nφ200 环 −X · 俯 35°\n90×25×25"),
    (61.5, 18.0, "前视相机\n立柱 +X 边缘 · 俯 35°\nFOV 87°×58°"),
    (81.0, 15.5, "顶视 ×3 / 腕部 ×2\n全局 + 近距对位"),
]
for x, w, s in serv:
    ax.add_patch(FancyBboxPatch((x, 42.4), w, 7.4, boxstyle="round,pad=0.18,rounding_size=0.6",
                                fc="#ffffff", ec="#2b6cb0", lw=1.0))
    txt(ax, x + w / 2, 46.1, s, 8.0, "#12304a")
# planning service boxes
serv2 = [
    (22.5, 18.0, "VEH.5.252 目标检测\n/space/model/yolo"),
    (42.0, 18.0, "VEH.5.261 规划引导\n/space/plan"),
    (61.5, 18.0, "VEH.5.267 运动规划\n/space/plan/ik"),
    (81.0, 15.5, "VEH.5.268/270\n翻转 / 精准放置"),
]
for x, w, s in serv2:
    ax.add_patch(FancyBboxPatch((x, 31.4), w, 7.4, boxstyle="round,pad=0.18,rounding_size=0.6",
                                fc="#ffffff", ec="#237a57", lw=1.0))
    txt(ax, x + w / 2, 35.1, s, 8.2, "#12304a")
# arrows between layers
for x in (35.0, 60.0):
    arrow(ax, x, 30.3, x, 29.0, "#a15c00")
    arrow(ax, x, 18.3, x, 17.9, "#5b3ea8")
# side feedback backbone
arrow(ax, 97.2, 8.8, 97.2, 18.0, "#237a57", 1.6)
arrow(ax, 97.2, 29.0, 97.2, 50.0, "#237a57", 1.6)
arrow(ax, 97.2, 50.0, 94.0, 50.0, "#237a57", 1.6)
txt(ax, 83.0, 51.4, "关节/TCP 50Hz 反馈 · ACK", 7.2, "#237a57")
# hardware details in bottom layer right
txt(ax, 50, -2.2, "数据流：相机 → 感知/状态空间 → 调度(522) → 执行器(271) → 场景/Thor → 关节与 TCP 反馈 → 记忆总线 / HMI",
    8.8, "#475569")
fig.savefig(os.path.join(OUT, "fig_system_arch.png"), bbox_inches="tight", facecolor="white")
plt.close(fig)

# ---------------- 2. 传感器与执行器布置 (俯视 + 右侧编号图例) ----------------
fig = plt.figure(figsize=(11.0, 6.0), dpi=200); fig.patch.set_facecolor("#ffffff")
ax = fig.add_axes([0.02, 0.06, 0.50, 0.84])
ax2 = fig.add_axes([0.535, 0.06, 0.455, 0.84])
fig.text(0.5, 0.955, "工位传感器与执行器布置（俯视，单位 mm；z=0 为台面）", ha="center", va="center", fontsize=15, fontweight="bold", color="#0b2545")
fig.text(0.5, 0.915, "位置来自 scene.json / camring / topcam / flip_motors 真源；图中编号 ↔ 右侧规格表", ha="center", va="center", fontsize=8.4, color="#475569")
# left map
ax.set_xlim(-1150, 1080); ax.set_ylim(-800, 1300); ax.set_aspect("equal"); ax.axis("off")
ax.add_patch(Rectangle((-960, -550), 1910, 1600, fc="#f8fafc", ec="#64748b", lw=1.5, ls="--"))
ax.text(80, -670, "工作区 1910×1600（x −960..950，y −550..1050）", fontsize=7.8, color="#475569", ha="center")
ax.add_patch(Rectangle((-960, -550), 600, 1600, fc="#e2e8f0", ec="#64748b", lw=1.0))
ax.text(-660, -500, "后灰桌\n来料方盘 4 盘", fontsize=9.0, color="#334155", ha="center", va="center", weight="bold")
ax.add_patch(Rectangle((350, -550), 600, 1600, fc="#fef3c7", ec="#b7791f", lw=1.1))
ax.text(650, -500, "前黄桌\ntray 4 盘", fontsize=9.0, color="#7c4a03", ha="center", va="center", weight="bold")
# gap plates
ax.add_patch(Rectangle((-359.5, -550), 709, 400, fc="#f1f5f9", ec="#94a3b8", lw=0.7))
ax.add_patch(Rectangle((-359.5, 650), 709, 400, fc="#f1f5f9", ec="#94a3b8", lw=0.7))
# cart
ax.add_patch(Rectangle((-300, -150), 600, 800, fc="#0f172a", ec="#0f172a", alpha=.88))
ax.text(-270, 610, "黑色小车 600×800", fontsize=8.0, color="#ffffff", ha="left", va="center", weight="bold")
# pans
for y in (-297.5, 797.5):
    ax.add_patch(Rectangle((-850, y - 60), 150, 120, fc="#bbf7d0", ec="#15803d", lw=.8))
    ax.text(-915, y, "绿环", fontsize=8.0, color="#166534", ha="center", va="center")
for y in (50, 450):
    ax.add_patch(Rectangle((-850, y - 60), 150, 120, fc="#fecaca", ec="#b91c1c", lw=.8))
    ax.text(-915, y, "红环", fontsize=8.0, color="#991b1b", ha="center", va="center")
# trays
for y in (-350, 350):
    ax.add_patch(Rectangle((680, y - 80), 180, 160, fc="#fde68a", ec="#92400e", lw=.8))
    ax.text(770, y, "tray", fontsize=8.0, color="#78350f", ha="center", va="center")
# arms
for nm, (x, y) in [("6", (0, 0)), ("7", (0, 500))]:
    ax.add_patch(Circle((x, y), 38, fc="#1d4ed8", ec="#ffffff", lw=1.2))
    ax.text(x, y, nm, fontsize=10.5, color="#ffffff", ha="center", va="center", weight="bold")
    ax.add_patch(Circle((x, y), 180, fc="none", ec="#93c5fd", lw=0.7, ls=":"))
# column + ring cameras
ax.add_patch(Circle((0, 250), 70, fc="#cbd5e1", ec="#475569", lw=1.1))
ax.add_patch(Circle((86, 250), 30, fc="#0ea5e9", ec="#ffffff", lw=1.2))
ax.text(86, 250, "2", fontsize=11, color="#ffffff", ha="center", va="center", weight="bold")
ax.add_patch(Circle((-86, 250), 30, fc="#0284c7", ec="#ffffff", lw=1.2))
ax.text(-86, 250, "1", fontsize=11, color="#ffffff", ha="center", va="center", weight="bold")
# marker 3 for front camera/column
ax.add_patch(Circle((0, 250), 5, fc="#0369a1", ec="#ffffff", lw=0.8))
ax.annotate("3", xy=(0, 255), xytext=(-190, 360), fontsize=11, color="#e0f2fe", weight="bold",
            arrowprops=dict(arrowstyle="-|>", color="#e0f2fe", lw=1.2))
# flips
for nm, y in [("4", 860), ("5", -360)]:
    ax.add_patch(Rectangle((-80, y - 28), 200, 56, fc="#ede9fe", ec="#6d28d9", lw=1.3))
    ax.add_patch(Polygon([[120, y - 26], [140, y - 10], [140, y + 10], [120, y + 26]], closed=True,
                         fc="#a78bfa", ec="#6d28d9", lw=0.8))
    ax.text(-45, y + 70, nm, fontsize=10.5, color="#5b21b6", ha="center", va="center", weight="bold")
    ax.add_patch(FancyArrowPatch((60, y), (185, y), arrowstyle="-|>", mutation_scale=9, color="#6d28d9", lw=1.1))
    ax.text(195, y, "+X→黄桌", fontsize=7.2, color="#6d28d9", ha="left", va="center")
# small map hints
ax.text(-20, 980, "＋Y 侧", fontsize=7.0, color="#64748b", ha="center")
ax.text(-20, -470, "−Y 侧", fontsize=7.0, color="#64748b", ha="center")
# right panel legend
ax2.set_xlim(0, 100); ax2.set_ylim(0, 100); ax2.axis("off")
ax2.add_patch(FancyBboxPatch((0, 0), 100, 100, boxstyle="round,pad=0.4,rounding_size=1.5", fc="#f8fafc", ec="#cbd5e1", lw=1.0))
rows = [
 ("1", "#0284c7", "环视后相机 camBack", "安装 (−86, 0, 453) mm；朝 −X，俯 35°；90×25×25，FOV 87°×58°；看后灰桌来料/拉环识别。"),
 ("2", "#0ea5e9", "环视前相机 camFront", "安装 (+86, 0, 453) mm；朝 +X，俯 35°；同规格；看前黄桌 tray/翻转/落槽前复检。"),
 ("3", "#0369a1", "前视相机 + 顶视立柱", "立柱 (0,250)，φ140×328；相机中心 x=+57.5（+X 边缘），z≈346；朝 +X 俯 35°；HMI ② 前视。"),
 ("4/5", "#6d28d9", "翻转机构 flipN / flipS", "轴向 (0,860,200) / (0,−360,200)；yaw 0 同向；叉指 +X 指黄桌；叉指 100×34×22，gap 24；夹持中心 x=120；θ 0→180°/500ms。"),
 ("6/7", "#1d4ed8", "机械臂 R / L", "基座 (0,0,0) / (0,500,0)；6 轴；末端真空吸盘 OVEH+VAS-15，吸嘴偏移 81.6mm。"),
 ("", "#64748b", "补充", "φ200 安装环 z=433..447（OD200/ID168/厚14）；顶视全局相机×3、腕部相机×2 见 4.2 节。"),
]
y = 93
for num, col, title, desc in rows:
    if num:
        ax2.add_patch(Circle((5.5, y), 3.4, fc=col, ec="none"))
        ax2.text(5.5, y, num if len(num) == 1 else num, fontsize=7.6 if len(num) > 1 else 9.0, color="#ffffff", ha="center", va="center", weight="bold")
    else:
        ax2.text(5.5, y, "＋", fontsize=10, color=col, ha="center", va="center", weight="bold")
    ax2.text(12, y + 3.2, title, fontsize=9.6, color="#0b2545", ha="left", va="center", weight="bold")
    # wrap desc manually into up to 2 lines
    words = desc
    if len(words) > 58:
        cut = words.rfind("；", 0, 58)
        if cut < 25: cut = 58
        l1, l2 = words[:cut+1], words[cut+1:]
        ax2.text(12, y - 2.2, l1, fontsize=7.9, color="#334155", ha="left", va="center")
        ax2.text(12, y - 7.2, l2, fontsize=7.9, color="#334155", ha="left", va="center")
    else:
        ax2.text(12, y - 2.5, desc, fontsize=7.9, color="#334155", ha="left", va="center")
    y -= 16.2
fig.savefig(os.path.join(OUT, "fig_sensor_layout.png"), bbox_inches="tight", facecolor="white")
plt.close(fig)

# ---------------- 3. 调度—执行链路 ----------------
fig, ax = plt.subplots(figsize=(11.5, 6.2), dpi=200)
ax.set_xlim(0, 100); ax.set_ylim(0, 54); ax.axis("off")
fig.patch.set_facecolor("#ffffff")
txt(ax, 50, 51.5, "总调度 VEH.5.522 → 动作执行器 VEH.5.271 → Three.js 场景实时驱动链路", 15.5, "#0b2545", "bold")
nodes = [
    (1.5, 27.0, 17.0, 13.0, "状态空间\nVEH.5.522 总调度", "任务序列：vision → red → green\n状态机 / 超时 / 阶段记录", "#fff7e6", "#a15c00"),
    (22.0, 27.0, 17.0, 13.0, "动作执行器\nVEH.5.271", "POST /space/skill/exec\njoint / tcp / action", "#f3edff", "#5b3ea8"),
    (42.5, 27.0, 17.0, 13.0, "场景指令通道\n/space/tray/scene", "cmd.json?since=N\ncmd_ack / arm_state", "#e0f2fe", "#0369a1"),
    (63.0, 27.0, 18.0, 13.0, "Three.js 场景页", "80ms 轮询 · rAF 直接写关节\n左右臂 + 翻转 + 工序动作", "#eefbf3", "#237a57"),
    (85.5, 27.0, 13.0, 13.0, "产品动作\n左右臂 + 翻转", "取件 / 移动 / 放置\n翻转 0→180°", "#f1f5f9", "#334155"),
]
for x, y, w, h, t, s, fc, ec in nodes:
    box(ax, x, y, w, h, t, s, fc, ec, "#12304a", 9.6)
for x1, x2 in [(18.6, 21.8), (39.1, 42.3), (59.6, 62.8), (81.1, 85.3)]:
    arrow(ax, x1, 33.5, x2, 33.5, "#475569", 1.8)
# bottom hooked services
svc = [
    (1.5, 5.0, 17.0, "VEH.5.252 目标检测\nYOLO 3D box"),
    (22.0, 5.0, 17.0, "VEH.5.261 规划引导\n测地线/路径"),
    (42.5, 5.0, 17.0, "VEH.5.267 运动规划\nIK / 安全通道"),
    (63.0, 5.0, 18.0, "VEH.5.268 自动翻转\nSK13 0→180° / 500ms"),
    (85.5, 5.0, 13.0, "VEH.5.270 放置\n精准落槽"),
]
for x, y, w, s in svc:
    box(ax, x, y, w, 9.0, "", s, "#ffffff", "#237a57", "#12304a", 8.8)
for x in (10.0, 30.5, 51.0, 72.0, 92.0):
    arrow(ax, x, 14.2, x, 26.8, "#237a57", 1.1)
txt(ax, 10.0, 18.0, "检测结果", 7.8, "#237a57")
txt(ax, 30.5, 18.0, "路径/几何", 7.8, "#237a57")
txt(ax, 51.0, 18.0, "IK/节拍", 7.8, "#237a57")
txt(ax, 72.0, 18.0, "翻转契约", 7.8, "#237a57")
txt(ax, 92.0, 18.0, "落槽判据", 7.8, "#237a57")
# feedback note
arrow(ax, 92.0, 26.8, 92.0, 21.5, "#a15c00", 1.3)
txt(ax, 92.0, 23.2, "ACK/状态", 7.4, "#a15c00")
txt(ax, 50, 1.3,
    "实测：自动循环 55.007s / 4 件（vision 6.708s + red 22.347s + green 25.953s）；joint 指令 300ms 动作实测往返 480.6ms；页面状态上报 250ms，指令轮询 80ms",
    9.0, "#475569")
fig.savefig(os.path.join(OUT, "fig_orchestration_flow.png"), bbox_inches="tight", facecolor="white")
plt.close(fig)
print("figures written to", OUT)

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate engineering layout figures for tray_system_design deliverables (mm, source constants)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Circle, FancyArrowPatch, Polygon, Wedge
from matplotlib.lines import Line2D
from pathlib import Path

BASE = Path("/home/ubuntu/zmax/docs")
ASSETS = BASE / "assets"; ASSETS.mkdir(exist_ok=True)
FONT = "Noto Sans CJK SC"
plt.rcParams["font.sans-serif"] = [FONT, "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
NAVY = "#0B2540"; TEAL = "#0E7C86"; BLUE = "#1F5F99"; AMBER = "#D9851F"; INK = "#1B2E42"
MUTED = "#5C7084"; LINE = "#9DB4C8"; RED = "#C0392B"

def dim(ax, x1, y1, x2, y2, text, color=INK, fs=9, off=0, rot=0):
    ax.annotate("", xy=(x1, y1), xytext=(x2, y2), arrowprops=dict(arrowstyle="<->", color=color, lw=1.2))
    ax.text((x1+x2)/2, (y1+y2)/2, text, color=color, fontsize=fs, ha="center", va="center", rotation=rot,
            bbox=dict(fc="white", ec="none", alpha=.85, pad=1.2))

def arrow(ax, x, y, dx, dy, color=RED, lw=2.0, label=None, lx=0, ly=0, fs=8.5):
    ax.annotate("", xy=(x+dx, y+dy), xytext=(x, y), arrowprops=dict(arrowstyle="-|>", color=color, lw=lw, mutation_scale=13))
    if label:
        ax.text(x+lx, y+ly, label, color=color, fontsize=fs, ha="center", va="center",
                bbox=dict(fc="white", ec=color, lw=.6, alpha=.92, pad=1.2))

# ---------------------------------------------------------------- camera layout
def camera_layout(path):
    fig, (ax, az) = plt.subplots(1, 2, figsize=(15.2, 7.2), gridspec_kw={"width_ratios":[1.08,1]}, dpi=185)
    fig.patch.set_facecolor("white")
    for a in [ax, az]:
        a.set_aspect("equal"); a.set_facecolor("#FBFDFE")
        for s in ["top","right"]: a.spines[s].set_visible(False)

    # ---- plan (world X-Y, table top z=0)
    ax.set_xlim(-760, 940); ax.set_ylim(-640, 1140)
    ax.add_patch(Rectangle((-670,-550),1500,1600, fc="#F2F7FB", ec="#8EA5BA", lw=1.4, ls="--", zorder=0))
    ax.add_patch(Rectangle((230,-550),600,1600, fc="#FFF4E3", ec="#C8A06A", lw=1.3, zorder=1))
    ax.add_patch(Rectangle((-670,-550),600,1600, fc="#EDF1F5", ec="#8EA5BA", lw=1.3, zorder=1))
    ax.text(530, -610, "前黄桌 600×1600", ha="center", fontsize=10, color=INK)
    ax.text(-370, -610, "后灰桌 600×1600", ha="center", fontsize=10, color=INK)
    ax.text(-640, 1070, "工作桌区 1500×1600\n(x −670..830, y −550..1050)", ha="left", va="top", fontsize=8.8, color=TEAL)
    # trays/pans
    ax.add_patch(Rectangle((530-272.5,250-190),545,380, fc="none", ec="#1D242C", lw=1.2, ls=":", zorder=2))
    ax.text(530, 250, "Tray\n545×380", ha="center", va="center", fontsize=8.2, color="#1D242C")
    ax.add_patch(Rectangle((645-115, -297.5-157),230,315, fc="none", ec="#7A8FA3", lw=.9, zorder=2))
    ax.add_patch(Rectangle((645-115, 797.5-157),230,315, fc="none", ec="#7A8FA3", lw=.9, zorder=2))
    ax.text(760, -297, "方盘", fontsize=7.5, color=MUTED, rotation=90, va="center")
    ax.text(760, 798, "方盘", fontsize=7.5, color=MUTED, rotation=90, va="center")
    # robot footprint/body
    ax.add_patch(Rectangle((80-300,250-400),600,800, fc="none", ec="#6B7C8D", lw=1.0, ls="--", zorder=2))
    ax.add_patch(Rectangle((80-75,250-100),150,200, fc="#E3EAF1", ec=NAVY, lw=1.5, zorder=3))
    ax.text(80, 250, "Marvin Pro\n立柱 150×200", ha="center", va="center", fontsize=8.2, color=NAVY, zorder=4)
    # camera positions (world x,y) — 标签外置避免中心重叠
    cams = [
        ("前视 335", 170, 250, 95, 0, BLUE, "俯35°", 470, 370),
        ("后视 335", -10, 250, -95, 0, BLUE, "俯35°", -470, 160),
        ("左侧 305", 80, 394, 0, 85, TEAL, "俯35°", 330, 710),
        ("右侧 305", 80, 106, 0, -85, TEAL, "俯35°", 330, -95),
        ("胸前 435", 155, 250, 78, 0, AMBER, "俯40°", 500, 130),
        ("环前 D435", 86, 250, 120, 0, "#6B4FA3", "俯35°", 350, 555),
        ("环后 D435", -86, 250, -120, 0, "#6B4FA3", "俯35°", -420, 555),
    ]
    for name, x, y, dx, dy, col, ang, tx, ty in cams:
        ax.plot([x],[y], marker="o", ms=6, color=col, zorder=5)
        arrow(ax, x, y, dx, dy, color=col, lw=1.8)
        ax.annotate(f"{name}\n{ang}", xy=(x,y), xytext=(tx,ty), color=col, fontsize=8.2,
                    ha="center", va="center", bbox=dict(fc="white", ec=col, lw=.6, alpha=.95, pad=1.5),
                    arrowprops=dict(arrowstyle="-", color=col, lw=.8, alpha=.7), zorder=7)
    ax.annotate("腕部相机 ×2\n(eye-in-hand，随臂)", xy=(450,-380), xytext=(500,-500), fontsize=8.2, color=MUTED,
                ha="left", arrowprops=dict(arrowstyle="->", color=MUTED, lw=.8))
    ax.annotate("顶视环 φ200 @(0,250)\n环前(+86,250) / 环后(−86,250)", xy=(0,250), xytext=(-700,870), fontsize=8.0, color="#6B4FA3",
                arrowprops=dict(arrowstyle="->", color="#6B4FA3", lw=.8))
    ax.set_title("平面布置（X–Y，台面 z=0 俯视）", fontsize=12.5, color=NAVY, pad=8)
    ax.set_xlabel("X / mm（前方 +X）", fontsize=9.5); ax.set_ylabel("Y / mm（左侧 +Y）", fontsize=9.5)
    ax.tick_params(labelsize=8); ax.grid(alpha=.18, ls=":")

    # ---- side elevation (world X-Z)
    az.set_xlim(-760, 900); az.set_ylim(-830, 930)
    az.axhline(0, color="#8B6B45", lw=2.2); az.text(860, 12, "台面 z=0", ha="right", fontsize=8.5, color="#8B6B45")
    az.axhline(-750, color="#6B7C8D", lw=1.2, ls="--"); az.text(860, -738, "地面 z=−750", ha="right", fontsize=8.5, color=MUTED)
    az.add_patch(Rectangle((-670,-750),600,750, fc="none", ec="#B2C2D0", lw=.8, ls=":"))
    az.add_patch(Rectangle((230,-750),600,750, fc="none", ec="#B2C2D0", lw=.8, ls=":"))
    # robot silhouette in world coords (ground -750)
    az.add_patch(Rectangle((-220,-750+150),600,70, fc="#DCE5EE", ec="#6B7C8D", lw=1.0))  # base plate
    az.add_patch(Rectangle((80-75,-750+300),150,990, fc="#EDF1F5", ec=NAVY, lw=1.3))
    az.add_patch(Rectangle((80-45,-750+1290),90,80, fc="#DCE5EE", ec=NAVY, lw=.9))
    az.add_patch(Rectangle((80-90,-750+1370),180,200, fc="#E8EEF4", ec=NAVY, lw=1.4))
    az.text(80, -750+760, "Marvin Pro\n总高 1570", ha="center", va="center", fontsize=8.2, color=NAVY,
            bbox=dict(fc="white", ec="none", alpha=.8, pad=1.2))
    # head/chest cams world positions
    side_cams = [
        ("前视335", 170, 750, 1, 0, BLUE, -35, 95, 15),
        ("后视335", -10, 750, -1, 0, BLUE, 35, -105, 15),
        ("胸前435", 155, 350, 1, 0, AMBER, -40, 125, -28),
        ("环前", 86, 453, 1, 0, "#6B4FA3", -35, 175, -20),
        ("环后", -86, 453, -1, 0, "#6B4FA3", 35, -170, -18),
        ("左侧305 / 右侧305", 80, 750, 0, 0, TEAL, 35, -270, 95),
    ]
    for name, x, z, sx, sy, col, ang, lx, lz in side_cams:
        az.plot([x],[z], marker="o", ms=7, color=col, zorder=5)
        if sx != 0:
            d = (sx*150, -150*abs(__import__('math').tan(__import__('math').radians(abs(ang)))))
            az.annotate("", xy=(x+d[0], z-abs(d[1])), xytext=(x,z), arrowprops=dict(arrowstyle="-|>", color=col, lw=1.7, mutation_scale=12))
        az.text(x+lx, z+lz, f"{name}  {('俯'+str(abs(ang))+'°') if sx!=0 else '俯35°'}", color=col, fontsize=8.2, ha="left" if lx>=0 else "right",
                va="center", bbox=dict(fc="white", ec=col, lw=.5, alpha=.9, pad=1.0))
    # FOV wedge for front/chest
    az.add_patch(Wedge((170,750), 420, -35-29, -35+29, fc=BLUE, alpha=.08, ec=BLUE, lw=.7, ls="--"))
    az.add_patch(Wedge((155,350), 330, -40-29, -40+29, fc=AMBER, alpha=.08, ec=AMBER, lw=.7, ls="--"))
    az.text(520, 94, "FOV 锥示意：前视/胸前 竖向视场 55°/58°，均向下", fontsize=8, color=MUTED)
    az.set_title("侧向高度与俯角（X–Z，台面 z=0，地面 z=−750）", fontsize=12.5, color=NAVY, pad=8)
    az.set_xlabel("X / mm", fontsize=9.5); az.set_ylabel("Z / mm（地面 −750，台面 0）", fontsize=9.5)
    az.tick_params(labelsize=8); az.grid(alpha=.18, ls=":")
    fig.suptitle("所有相机位置与角度（真源：scene_marvin_900 / space_marvinpro 几何常量）", fontsize=14, color=NAVY, fontweight="bold", y=0.985)
    fig.text(0.5, 0.012, "头部前/后视 Gemini 335：x=±90,z=1500；左/右侧视 Gemini 305：y≈±144,z=1500，均下俯 35°；胸前 Gemini 435：x=75,y=0,z=1100，下俯 40°；环前/环后：x=±86,y=0,z=453（台面以上），下俯 35°。",
             ha="center", fontsize=8.2, color=MUTED)
    fig.tight_layout(rect=[0,0.035,1,0.96])
    fig.savefig(path, facecolor="white"); plt.close(fig)

# ---------------------------------------------------------------- station + sensors/actuators layout
def station_layout(path):
    fig, ax = plt.subplots(figsize=(15.2, 8.8), dpi=185); fig.patch.set_facecolor("white")
    ax.set_aspect("equal"); ax.set_facecolor("#FBFDFE")
    ax.set_xlim(-1420, 940); ax.set_ylim(-900, 1390)
    for s in ["top","right"]: ax.spines[s].set_visible(False)
    # table work area
    ax.add_patch(Rectangle((-670,-550),1500,1600, fc="#F2F7FB", ec=TEAL, lw=1.6, ls="--", zorder=0))
    ax.add_patch(Rectangle((230,-550),600,1600, fc="#FFF3DF", ec="#C8A06A", lw=1.3, zorder=1))
    ax.add_patch(Rectangle((-670,-550),600,1600, fc="#EDF1F5", ec="#8EA5BA", lw=1.3, zorder=1))
    ax.text(530, -612, "前黄桌 600×1600", ha="center", fontsize=9.5)
    ax.text(-370, -612, "后灰桌 600×1600", ha="center", fontsize=9.5)
    # racks
    for yy in [-500,0,500,1000]:
        ax.add_patch(Rectangle((-1320, yy-225), 600, 450, fc="#F4F7FA", ec="#6B4FA3", lw=1.2, zorder=1))
        ax.text(-1020, yy, f"三层料架车\n600×450×750", ha="center", va="center", fontsize=7.6, color="#4B347A", zorder=2)
    ax.text(-1020, 1310, "后侧 4 台三层架子车 (x=−1020, y=−500/0/500/1000, 间距50)", ha="center", fontsize=8.6, color="#4B347A")
    # tray/pans
    ax.add_patch(Rectangle((530-272.5,250-190),545,380, fc="#1D242C", ec="#0B0F14", lw=1.2, alpha=.85, zorder=2))
    ax.text(530, 250, "Tray 545×380\n30槽", ha="center", va="center", fontsize=7.4, color="white", zorder=3)
    for yy, nm in [(-297.5,"方盘 R"),(797.5,"方盘 L")]:
        ax.add_patch(Rectangle((645-115, yy-157),230,315, fc="#DDE7F0", ec="#5C7084", lw=1.0, zorder=2))
        ax.text(645, yy, nm, ha="center", va="center", fontsize=7.2, rotation=90, color=INK, zorder=3)
    # robot
    ax.add_patch(Rectangle((80-300,250-400),600,800, fc="none", ec="#6B7C8D", lw=1.0, ls="--", zorder=2))
    ax.add_patch(Rectangle((80-75,250-100),150,200, fc="#E3EAF1", ec=NAVY, lw=1.5, zorder=3))
    ax.text(80, 250, "Marvin Pro\n双臂 M6S", ha="center", va="center", fontsize=8.2, color=NAVY, zorder=4)
    # flip motors
    for yy, nm, col in [(-489,"flipS 单前叉",AMBER),(980,"flipN 前后双叉",AMBER)]:
        ax.add_patch(Rectangle((91-80, yy-60), 160, 120, fc="#FFF0D8", ec=col, lw=1.4, zorder=3))
        ax.plot([91],[yy], marker="o", ms=6, color=col, zorder=4)
        arrow(ax, 91, yy, 120, 0, color=col, lw=1.6)
        ax.text(91, yy+150 if yy>0 else yy-150, f"{nm}\n轴(91,{yy},200)", ha="center", va="bottom" if yy>0 else "top", fontsize=7.8, color=col)
        # forks
        ax.add_patch(Rectangle((211-50, yy-17),100,34, fc="none", ec=col, lw=1.0, zorder=4))
        if yy>0:
            ax.add_patch(Rectangle((-29-50, yy-17),100,34, fc="none", ec=col, lw=1.0, ls="--", zorder=4))
            # 前后叉细标见翻转电机图，总图只保留轮廓
    # tool changers
    for yy, nm in [(-297.5,"三工位治具 R\nS/Q/T"),(797.5,"三工位治具 L\nS/Q/T")]:
        ax.add_patch(Rectangle((325, yy-230),180,460, fc="#E8F6F5", ec=TEAL, lw=1.2, ls="--", zorder=2))
        ax.text(415, yy+155, nm, ha="center", va="center", fontsize=7.4, color="#0B6B73", zorder=3)
    # camera markers
    for name,x,y,col in [("前/后视 335",170,250,BLUE),("胸前 435",155,250,AMBER),("左/右侧 305",80,394,TEAL),("环前/环后",0,250,"#6B4FA3")]:
        ax.plot([x],[y], marker="^", ms=6, color=col, zorder=6)
    # dimensions
    dim(ax, -1320, -835, 830, -835, "整体占地 X 2150 mm（含 4 台架子车）", color=RED, fs=8.5)
    dim(ax, -1385, -725, -1385, 1225, "整体占地 Y 1950 mm", color=RED, fs=8.5, rot=90)
    dim(ax, -670, -745, 830, -745, "工作桌区 X 1500", color=TEAL, fs=8.2)
    dim(ax, -742, -550, -742, 1050, "工作桌区 Y 1600", color=TEAL, fs=8.2, rot=90)
    ax.text(-1420, -1050, "", fontsize=1)
    ax.set_title("摆盘工位整体传感器 / 执行器布置方案（平面图，单位 mm；世界坐标 x=0,y=250 为原小车中心，机器人 x=80,y=250）",
                 fontsize=12.4, color=NAVY, pad=10)
    ax.set_xlabel("X / mm（前方 +X）", fontsize=9.5); ax.set_ylabel("Y / mm（左侧 +Y）", fontsize=9.5)
    ax.tick_params(labelsize=8); ax.grid(alpha=.15, ls=":")
    # legend below
    handles = [
        Line2D([0],[0], marker="o", color="w", markerfacecolor=AMBER, markersize=8, label="翻转电机 flipS / flipN（EPAS 150×82×82，轴高 z=200）"),
        Line2D([0],[0], marker="s", color="w", markerfacecolor="#E8F6F5", markeredgecolor=TEAL, markersize=9, label="三工位换夹治具 ×2（S 单吸/Q 四吸/T 薄片夹）"),
        Line2D([0],[0], marker="^", color="w", markerfacecolor=BLUE, markersize=8, label="相机：头 335×2 / 侧 305×2 / 胸前435 / 环前环后"),
        Line2D([0],[0], marker="s", color="w", markerfacecolor="#1D242C", markersize=9, label="Tray / 方盘 / 三层料架车（被动载具）"),
        Line2D([0],[0], marker="o", color="w", markerfacecolor=NAVY, markersize=8, label="Marvin Pro 机器人立柱 / 底盘（600×800×70，立柱 150×200×990）"),
    ]
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, -0.22), ncol=2, fontsize=8.0, frameon=True, facecolor="white", edgecolor="#D8E3ED")
    fig.tight_layout()
    fig.savefig(path, facecolor="white", bbox_inches="tight", pad_inches=0.1); plt.close(fig)

# ---------------------------------------------------------------- flip motor scheme
def flip_motor_layout(path):
    fig, axs = plt.subplots(2, 2, figsize=(15.2, 8.6), dpi=185)
    fig.patch.set_facecolor("white")
    ax1, ax2, ax3, ax4 = axs[0,0], axs[0,1], axs[1,0], axs[1,1]
    for a in [ax1,ax2,ax3,ax4]:
        a.set_facecolor("#FBFDFE")
        for sp in ["top","right"]: a.spines[sp].set_visible(False)

    def plan(a, y, title, rear=False, label=""):
        a.set_aspect("equal"); a.set_xlim(-120, 275); a.set_ylim(y-110, y+110)
        a.add_patch(Rectangle((-69,y-60),160,120, fc="#FFF0D8", ec=AMBER, lw=1.4, zorder=1))
        a.add_patch(Rectangle((211-50,y-17),100,34, fc="#FFF8EC", ec=AMBER, lw=1.5, zorder=2))
        a.add_patch(Rectangle((211-74.85,y-11.29),149.7,22.58, fc="#EAF2FB", ec=BLUE, lw=.9, alpha=.75, zorder=3))
        if rear:
            a.add_patch(Rectangle((-29-50,y-17),100,34, fc="#F4F7FA", ec=AMBER, lw=1.3, ls="--", zorder=2))
            a.add_patch(Rectangle((-29-74.85,y-11.29),149.7,22.58, fc="#EAF2FB", ec=BLUE, lw=.7, ls=":", alpha=.5, zorder=3))
            a.text(-29, y+58, "后叉: 中心 x=−29 / 叉尖 x=−49", ha="center", fontsize=7.8, color=AMBER)
        a.plot([91],[y], marker="o", ms=7, color=AMBER, zorder=5)
        a.annotate("", xy=(91+118, y), xytext=(91, y), arrowprops=dict(arrowstyle="-|>", color=AMBER, lw=1.6, mutation_scale=12), zorder=4)
        a.text(91, y+92, "+X 叉指方向", ha="center", fontsize=8.0, color=AMBER)
        a.text(211, y-62, "前叉: 夹持中心 x=211 / 叉尖 x=231", ha="center", fontsize=7.8, color=AMBER)
        a.text(91, y-94, label, ha="center", va="top", fontsize=8.3, color=NAVY,
               bbox=dict(fc="white", ec="none", alpha=.9, pad=1.2))
        a.set_title(title, fontsize=11.5, color=NAVY)
        a.set_xlabel("X / mm", fontsize=8.8); a.set_ylabel("Y / mm", fontsize=8.8); a.tick_params(labelsize=7.5)
        a.grid(alpha=.15, ls=":")

    plan(ax1, -489, "flipS（右 / −Y）· 单前叉", rear=False,
         label="fork_axis = [91, −489, 200]  ·  yaw 0°  ·  单前叉 (+X)")
    plan(ax2, 980, "flipN（左 / +Y）· 前后双叉", rear=True,
         label="fork_axis = [91, 980, 200]  ·  yaw 0°  ·  前后双叉；电机本体下沉 −90mm")

    def elev(a, title, sunk=False):
        a.set_aspect("equal"); a.set_xlim(-120, 330); a.set_ylim(-30, 310)
        a.axhline(0, color="#8B6B45", lw=2.0); a.text(325, 6, "台面 z=0", ha="right", fontsize=7.8, color="#8B6B45")
        a.add_patch(Rectangle((-69,0),160,12, fc="#E4EDF5", ec="#8EA5BA", lw=1.0))
        if sunk:
            a.add_patch(Rectangle((16,110-41),150,82, fc="#F2E4C8", ec=AMBER, lw=1.1, ls="--", alpha=.7))
            a.text(91, 118, "EPAS 本体\n中心 z≈110\n(下沉 −90)", ha="center", va="center", fontsize=7.6, color=AMBER)
            a.text(91, 38, "下沉仅让出后叉通道；\n叉轴仍为 z=200", ha="center", fontsize=8.0, color=NAVY)
        else:
            a.add_patch(Rectangle((16,200-41),150,82, fc="#F2D7A8", ec=AMBER, lw=1.2))
            a.text(91, 200, "EPAS 本体\n150×82×82", ha="center", va="center", fontsize=7.8, color=NAVY)
        a.plot([91],[200], marker="o", ms=6, color=AMBER)
        a.add_patch(Rectangle((161,200-17),100,34, fc="#FFF8EC", ec=AMBER, lw=1.3))
        a.add_patch(Rectangle((211-74.85,200-11.29),149.7,22.58, fc="#EAF2FB", ec=BLUE, lw=1.0, alpha=.85))
        a.annotate("", xy=(250,236), xytext=(220,214), arrowprops=dict(arrowstyle="-|>", color=AMBER, lw=1.4))
        a.text(262, 246, "绕 X 翻转 0–180°", fontsize=7.8, color=AMBER)
        a.text(211, 168, "夹持中心 x=211", ha="center", fontsize=7.6, color=AMBER)
        dim(a, -99, 0, -99, 200, "叉轴高 z=200", fs=8.0)
        dim(a, -40, 22, 231, 22, "叉尖 x=231", fs=7.6)
        a.set_title(title, fontsize=11.2, color=NAVY)
        a.set_xlabel("X / mm（台面 z=0）", fontsize=8.8); a.set_ylabel("Z / mm", fontsize=8.8); a.tick_params(labelsize=7.5)
        a.grid(alpha=.15, ls=":")

    elev(ax3, "flipS 侧向高度：电机中心 z=200，不下沉", sunk=False)
    elev(ax4, "flipN 侧向高度：轴 z=200，电机本体下沉 −90mm", sunk=True)
    fig.suptitle("翻转电机位置方案：flipS (91,−489) 单前叉 / flipN (91,980) 前后双叉 · EPAS 一体化伺服 150×82×82mm",
                 fontsize=13.5, color=NAVY, fontweight="bold", y=0.995)
    fig.tight_layout(rect=[0,0,1,0.96])
    fig.savefig(path, facecolor="white", bbox_inches="tight", pad_inches=0.1); plt.close(fig)

if __name__ == "__main__":
    camera_layout(ASSETS / "fig_camera_layout.png")
    station_layout(ASSETS / "fig_station_layout.png")
    flip_motor_layout(ASSETS / "fig_flip_motor_layout.png")
    print("figs done")

# -*- coding: utf-8 -*-
"""Generate print-size figures for the Z107FD BOX technical protocol (no internal codes)."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.patches import FancyBboxPatch

FONT_PATH = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FONT_BOLD = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
for _p in (FONT_PATH, FONT_BOLD):
    if os.path.exists(_p):
        fm.fontManager.addfont(_p)
plt.rcParams["font.family"] = "Noto Sans CJK SC"
plt.rcParams["axes.unicode_minus"] = False

OUT = "/home/ubuntu/zmax/zmax_data/deliverables/z107fd_box"
os.makedirs(OUT, exist_ok=True)

NAVY = "#1F4E79"
BLUE = "#2E75B6"
LIGHT = "#DEEAF6"
GREY = "#F2F2F2"
RED = "#C00000"
GREEN = "#548235"
YELLOW = "#BF9000"


def rounded(ax, x, y, w, h, fc, ec, lw=1.0, r=0.05):
    p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0.008,rounding_size={r}",
                       linewidth=lw, edgecolor=ec, facecolor=fc, zorder=2)
    ax.add_patch(p)
    return p


def fig_architecture():
    W, H = 7.15, 4.20
    fig, ax = plt.subplots(figsize=(W, H), dpi=240)
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")

    # Layer 1 process
    rounded(ax, 0.12, 3.16, 6.91, 0.90, LIGHT, BLUE, 1.4)
    ax.text(0.30, 3.79, "工艺层", fontsize=10.2, fontweight="bold", color=NAVY, va="center")
    ax.text(1.03, 3.79, "7 盘自动循环（红 4 → 绿 2 → 黄 1）", fontsize=10.0, fontweight="bold", color="#111111", va="center")
    ax.text(1.03, 3.37, "210 件 / 51 拍 / 780 s / 3.71 s/件 / 整线 969 件/h　｜　前 6 盘满盘自动换盘；第 7 盘黄满停",
            fontsize=7.2, color="#222222", va="center")

    # Layer 2 functions
    rounded(ax, 0.12, 1.22, 6.91, 1.72, "#F7FAFD", BLUE, 1.4)
    ax.text(0.30, 2.73, "功能层", fontsize=10.2, fontweight="bold", color=NAVY, va="center")
    ax.text(1.03, 2.73, "10 个对外统一 Label（对外唯一功能命名口径；内部由 28 项原子能力组合实现）",
            fontsize=7.5, fontweight="bold", color="#111111", va="center")

    # 5 label groups: x, w, group, body
    groups = [
        (0.25, 1.08, "视觉感知", "sOBJ-02-04\n光模块位姿估计\n(图像)"),
        (1.39, 2.12, "精细微操", "MANI-05-02 光模块柔性抓取\nMANI-03 位置微调\nMANI-04 姿态微调\nMANI-08 双臂协同\nMANI-10 自动翻转放料"),
        (3.57, 1.56, "盘搬运与多机协同", "MANI-09 多机动作协同\nMANI-11 盘搬运与调度（桌面）"),
        (5.19, 0.92, "安全", "SAF-01-A01\n碰撞检测与避障"),
        (6.17, 0.79, "业务接口", "COM-07\n上位业务系统接口"),
    ]
    for x, w, group, body in groups:
        rounded(ax, x, 1.33, w, 1.18, "#EAF2FB", "#9DC3E6", 0.8, r=0.035)
        ax.text(x + w / 2, 2.33, group, ha="center", va="center", fontsize=7.3, fontweight="bold", color=NAVY)
        ax.text(x + w / 2, 1.83, body, ha="center", va="center", fontsize=6.35, color="#222222", linespacing=1.28)

    # Layer 3 services
    rounded(ax, 0.12, 0.12, 6.91, 0.88, GREY, "#7F7F7F", 1.2)
    ax.text(0.30, 0.72, "服务层", fontsize=10.2, fontweight="bold", color=NAVY, va="center")
    ax.text(1.03, 0.72, "16 项支撑服务：算法 6 · 策略 2 · 学习 1 · 数据 4 · 接口 3",
            fontsize=8.7, fontweight="bold", color="#111111", va="center")
    ax.text(1.03, 0.33, "视觉位姿/对象识别 · 任务规划/逆解 · 运动执行 · 精准微调 · 安全通道/势场 · 示教/在线学习 · 数据/UPH · HMI/导航",
            fontsize=5.95, color="#333333", va="center")

    cx = 3.57
    ax.annotate("", xy=(cx, 2.97), xytext=(cx, 3.16), arrowprops=dict(arrowstyle="-|>", lw=1.35, color=BLUE))
    ax.annotate("", xy=(cx, 1.00), xytext=(cx, 1.22), arrowprops=dict(arrowstyle="-|>", lw=1.35, color=BLUE))

    plt.subplots_adjust(left=0.008, right=0.992, top=0.992, bottom=0.008)
    p = os.path.join(OUT, "fig_architecture.png")
    fig.savefig(p, dpi=240, facecolor="white")
    plt.close(fig)
    return p


def fig_takt():
    W, H = 7.25, 3.75
    fig, ax = plt.subplots(figsize=(W, H), dpi=240)
    rows = [2.20, 1.22, 0.24]
    h = 0.40

    def seg(y, x0, w, color, label="", fs=6.4, tc="white"):
        ax.barh(y=y, width=w, left=x0, height=h, color=color, edgecolor="white", linewidth=0.8, zorder=3)
        if label:
            ax.text(x0 + w / 2, y, label, ha="center", va="center", fontsize=fs, color=tc, zorder=5, fontweight="bold")

    ax.text(-16, rows[0], "红 4 盘 / 120 件\n255 s · 1694 件/h", ha="right", va="center", fontsize=6.9, color=RED, fontweight="bold", linespacing=1.35)
    ax.text(-16, rows[1], "绿 2 盘 / 60 件\n300 s · 720 件/h", ha="right", va="center", fontsize=6.9, color=GREEN, fontweight="bold", linespacing=1.35)
    ax.text(-16, rows[2], "黄 1 盘 / 30 件\n225 s · 480 件/h", ha="right", va="center", fontsize=6.9, color=YELLOW, fontweight="bold", linespacing=1.35)

    # Red 0-255 (swap bars grey, unlabelled)
    for x0, w, lab in [(0, 57, "57s"), (63, 54, "54s"), (123, 48, "48s"), (177, 75, "75s")]:
        seg(rows[0], x0, w, "#D9534F", lab, fs=6.1)
    for x0, w in [(57, 6), (117, 6), (171, 6), (252, 3)]:
        seg(rows[0], x0, w, "#BDBDBD", "")

    # Green 255-555
    seg(rows[1], 255, 105, "#70AD47", "绿1 105s", fs=6.7)
    seg(rows[1], 366, 183, "#70AD47", "绿2 183s", fs=6.7)
    for x0, w in [(360, 6), (549, 6)]:
        seg(rows[1], x0, w, "#BDBDBD", "")

    # Yellow 555-780
    seg(rows[2], 555, 13, "#8FAADC", "")
    seg(rows[2], 568, 212, "#F4B183", "黄1 212s（满盘停）", fs=6.9, tc="#111111")

    for x in (255, 555):
        ax.axvline(x, color="#777777", lw=0.75, ls=(0, (3, 2.5)), zorder=1)
    ax.text(255, 2.60, "红阶段结束 255 s", ha="center", va="bottom", fontsize=6.6, color="#555555")
    ax.text(555, 2.60, "绿阶段结束 555 s", ha="center", va="bottom", fontsize=6.6, color="#555555")
    ax.text(780, -0.26, "780 s", ha="right", va="top", fontsize=6.8, color="#333333", fontweight="bold")

    ax.set_xlim(0, 800)
    ax.set_ylim(-0.42, 3.18)
    ax.set_yticks([])
    ax.set_xticks(range(0, 801, 100))
    ax.tick_params(axis="x", labelsize=6.8, pad=2)
    ax.set_xlabel("批次时间（s）", fontsize=7.2, labelpad=3)
    ax.grid(axis="x", color="#D9D9D9", lw=0.5, zorder=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#999999")
    ax.set_title("7 盘自动循环节拍分解（210 件 / 780 s / 整线 969 件/h）", fontsize=9.6, color=NAVY, fontweight="bold", pad=21)
    ax.text(0, 3.02, "红色不翻面 5 件/拍；绿色翻面 180° 5 件/拍；黄色薄片夹 2 件/拍；灰条为换盘 3–6 s 或换薄片夹 13 s。",
            fontsize=6.2, color="#333333", va="bottom")
    plt.subplots_adjust(left=0.155, right=0.988, top=0.83, bottom=0.145)
    p = os.path.join(OUT, "fig_takt.png")
    fig.savefig(p, dpi=240, facecolor="white")
    plt.close(fig)
    return p


if __name__ == "__main__":
    print(fig_architecture())
    print(fig_takt())

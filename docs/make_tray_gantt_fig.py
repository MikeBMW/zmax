#!/usr/bin/env python3
"""生成 scene_marvin_900 教师实跑 7 盘甘特图（真实时间线，14 段）。"""
import os
import sys
from datetime import datetime, timedelta

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from space_tray_scene_uph import TIMELINE  # noqa: E402

plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

T0 = datetime(2026, 12, 24, 7, 22, 2)
COL = {
    "红·配置1": "#DC2626",
    "绿·配置2": "#16A34A",
    "黄·配置3": "#D99A1F",
    "换盘": "#64748B",
    "换夹": "#7C3AED",
}


def main():
    fig, ax = plt.subplots(figsize=(13.0, 5.8), dpi=200)
    n = len(TIMELINE)
    for i, (phase, blk, kind, off, dur, note) in enumerate(TIMELINE):
        y = n - 1 - i
        if kind == "摆盘":
            color = COL[phase]
            hatch = None
        elif kind == "换盘":
            color = COL["换盘"]
            hatch = None
        else:
            color = COL["换夹"]
            hatch = "//"
        ax.barh(y, dur, left=off, height=0.62, color=color, edgecolor="white",
                linewidth=0.8, hatch=hatch, alpha=0.94)
        label = "%s %ds" % (blk, dur)
        if dur >= 36:
            ax.text(off + dur / 2, y, label, ha="center", va="center",
                    color="white", fontsize=8.0, fontweight="bold")
        else:
            ax.text(off + dur / 2, y + 0.45, "%s %ds" % (blk, dur), ha="center",
                    va="bottom", color="#334155", fontsize=6.8)

    # 阶段括号/合计
    spans = [("红·配置1 · 4盘 120件 · 255s · 1694件/h", 0, 255, COL["红·配置1"]),
             ("绿·配置2 · 2盘 60件 · 300s · 720件/h", 255, 555, COL["绿·配置2"]),
             ("黄·配置3 · 1盘 30件 · 225s · 480件/h", 555, 780, COL["黄·配置3"])]
    ax.set_ylim(-0.7, n + 0.65)
    for text, a, b, c in spans:
        ax.plot([a, b], [n + 0.12, n + 0.12], color=c, lw=3.2, solid_capstyle="butt")
        ax.plot([a, a], [n + 0.02, n + 0.22], color=c, lw=1.2)
        ax.plot([b, b], [n + 0.02, n + 0.22], color=c, lw=1.2)
        ax.text((a + b) / 2, n + 0.33, text, ha="center", va="bottom",
                fontsize=8.2, color=c, fontweight="bold")

    ax.set_yticks([])
    ax.set_xlim(0, 780)
    ticks = list(range(0, 781, 60))
    ax.set_xticks(ticks)
    ax.set_xticklabels(["%s\n+%ds" % ((T0 + timedelta(seconds=t)).strftime("%H:%M:%S"), t) for t in ticks], fontsize=7.2)
    ax.grid(axis="x", color="#E2E8F0", lw=0.7, ls="--", alpha=0.9)
    ax.set_axisbelow(True)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#94A3B8")
    ax.set_xlabel("实跑时间（2026-12-24 07:22:02 起，总 780 s = 13 min）", fontsize=9)
    ax.set_title("scene_marvin_900 教师实跑甘特图：7 盘 / 210 件（红4→绿2→黄1）", fontsize=13, fontweight="bold", pad=18)

    handles = [Patch(facecolor=COL["红·配置1"], label="红·配置1 标准摆盘（不翻面）"),
               Patch(facecolor=COL["绿·配置2"], label="绿·配置2 增加翻面"),
               Patch(facecolor=COL["黄·配置3"], label="黄·配置3 带散热面（薄片夹）"),
               Patch(facecolor=COL["换盘"], label="换盘（满盘叠放/空tray补位）"),
               Patch(facecolor=COL["换夹"], hatch="//", label="换夹（黄盘准备/薄片夹）")]
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.34),
              ncol=3, frameon=False, fontsize=8.2)
    fig.text(0.01, 0.012,
             "数据源：/tmp/zmax_scene_beats.jsonl（sid a7fpz）occ=30/换盘/工具切换时间戳；与 /space/tray/scene_marvin_900 教师实跑及 HMI、系统设计文档同源。",
             fontsize=7.2, color="#64748B")
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    out = os.path.join(BASE, "assets", "fig_gantt_900.png")
    fig.savefig(out, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("GANTT", out)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""生成 视觉相机子系统总成图: topcam + camring 同一立柱子系统 (+ 腕部同型相机说明)"""
import os, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Circle, FancyArrowPatch, FancyBboxPatch, Polygon
from matplotlib import font_manager

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR=os.path.join(ROOT,"docs","6-开阳-工程落地","state_space_system_design_20261217","figures","v11")
FP=font_manager.FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
FPB=font_manager.FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")

fig=plt.figure(figsize=(14.2,7.5),dpi=200,facecolor="white")
fig.text(0.5,0.965,"视觉相机子系统 CAM-SUBSYS：顶视 camera (/space/topcam) + φ200 环视 (/space/camring) 装在同一立柱总成",
         ha="center",fontproperties=FPB,fontsize=15,color="#0B2545")
fig.text(0.5,0.925,"固定感知子系统：立柱 φ140×328 + 底座法兰 φ189×12 + 顶视相机（单前/双视） + φ200 安装环/抱箍/钢条 + 环前/环后相机；腕部相机与 topcam 同型但随臂运动",
         ha="center",fontproperties=FP,fontsize=9.2,color="#475569")

# ---------- Axes 1: side elevation of subsystem ----------
ax=fig.add_axes([0.035,0.08,0.30,0.78]); ax.set_xlim(-260,260); ax.set_ylim(-80,660); ax.set_aspect("equal"); ax.axis("off")
ax.text(-250,638,"A. 侧视总成 (X–Z，mm，台面 z=0)",fontproperties=FPB,fontsize=10.5,color="#1F4E79")
# table line
ax.plot([-250,250],[0,0],color="#94A3B8",lw=1.2)
ax.text(248,-22,"台面 z=0",ha="right",va="top",fontproperties=FP,fontsize=7.5,color="#64748B")
# base flange
ax.add_patch(Rectangle((-94.5,0),189,12,fc="#cbd5e1",ec="#475569",lw=1.0))
ax.text(104,4,"法兰 φ189×12",fontproperties=FP,fontsize=7.6,color="#334155")
# column
ax.add_patch(Rectangle((-70,12),140,316,fc="#e2e8f0",ec="#475569",lw=1.1))
ax.text(0,155,"立柱 φ140×328",rotation=90,ha="center",va="center",fontproperties=FP,fontsize=8.0,color="#334155")
# topcam camera (side view: 25 X × 25 Z) with center x=57.5; motor mounted +X edge
ax.add_patch(Rectangle((57.5-12.5,334-12.5),25,25,fc="#0ea5e9",ec="#075985",lw=1.3))
ax.text(-110,365,"TOP-CAM 顶视\n90×25×25 · z=334\nx=+57.5（双视 ±57.5）",ha="right",va="center",fontproperties=FP,fontsize=6.8,color="#0369a1")
# topcam FOV rays (35 deg down from horizontal)
for dx in [-150,150]:
    ax.plot([70,250],[334,334-dx*0.699],color="#0ea5e9",lw=0.9,ls=(0,(3,2)),alpha=.65)
# dual rear camera hint
ax.add_patch(Rectangle((-57.5-12.5,334-12.5),25,25,fc="none",ec="#0ea5e9",lw=1.0,ls="--"))
# ring arcs: ring in side view at x around ±100, thickness 14 z433..447
ax.add_patch(Rectangle((-100,433),14,14,fc="#7c3aed",ec="#4c1d95",lw=1.1))
ax.add_patch(Rectangle((86,433),14,14,fc="#7c3aed",ec="#4c1d95",lw=1.1))
ax.plot([-86,86],[447,447],color="#7c3aed",lw=1.2)
ax.plot([-86,86],[433,433],color="#7c3aed",lw=1.2)
ax.text(0,585,"φ200 安装环 OD200/ID168/厚14 · z=433..447",ha="center",va="bottom",fontproperties=FPB,fontsize=7.6,color="#5B21B6")
# ring cameras at ±86, z453 (body 25 X ×25 Z; 90 along Y)
ax.add_patch(Rectangle((86-12.5,453-12.5),25,25,fc="#0284c7",ec="#075985",lw=1.2))
ax.add_patch(Rectangle((-86-12.5,453-12.5),25,25,fc="#0369a1",ec="#075985",lw=1.2))
ax.text(118,500,"CAM-F 环前\nx=+86 · z=453 → +X",ha="left",va="bottom",fontproperties=FP,fontsize=6.8,color="#0284c7")
ax.text(-118,500,"CAM-B 环后\nx=−86 · z=453 → −X",ha="right",va="bottom",fontproperties=FP,fontsize=6.8,color="#0369a1")
# FOV arrows front/back
ax.plot([99,235],[457,457-136*0.699],color="#0284c7",lw=1.0,ls=(0,(4,3)),alpha=.75)
ax.plot([-99,-235],[457,457-136*0.699],color="#0369a1",lw=1.0,ls=(0,(4,3)),alpha=.75)
# straps: from clamp y? In side x-z, straps connect column sides x≈±74 at z316 to ring x≈±88 at z433; draw lines
ax.plot([-74,-88],[316,433],color="#64748b",lw=2.5)
ax.plot([74,88],[316,433],color="#64748b",lw=2.5)
ax.add_patch(Rectangle((-83,306),166,20,fc="#f1f5f9",ec="#64748b",lw=1.0,ls="--"))
ax.text(-95,300,"抱箍 φ146 (z306..326)\n+ 钢条 22×4×L117.8 → 环底",ha="right",va="top",fontproperties=FP,fontsize=6.8,color="#475569")
# height ruler
ax.plot([200,200],[0,500],color="#b45309",lw=1.0)
for z,lab in [(0,"0"),(200,"200"),(337,"337 顶视透镜"),(456,"456 环视透镜")]:
    ax.plot([192,208],[z,z],color="#b45309",lw=1.0)
    ax.text(214,z,lab,va="center",fontproperties=FP,fontsize=6.6,color="#b45309")
# Z axis arrow
ax.annotate("",xy=(-230,560),xytext=(-230,480),arrowprops=dict(arrowstyle="->",color="#0f172a",lw=1.2))
ax.text(-230,570,"Z",ha="center",fontproperties=FPB,fontsize=8,color="#0f172a")

# ---------- Axes 2: top view of subsystem ----------
ax2=fig.add_axes([0.335,0.08,0.21,0.78]); ax2.set_xlim(-260,260); ax2.set_ylim(-240,420); ax2.set_aspect("equal"); ax2.axis("off")
ax2.text(-250,405,"B. 俯视总成 (X–Y)",fontproperties=FPB,fontsize=10.5,color="#1F4E79")
ax2.add_patch(Rectangle((-70,-70),140,140,fc="#e2e8f0",ec="#475569",lw=1.1))
ax2.add_patch(Rectangle((-57.5-22.5,-12.5),45,25,fc="#0ea5e9",ec="#075985",lw=1.1))  # 90(Y) width 45? scale 0.5? Hmm use true 90 dims -> 90 tall; ring radius100
# redo true top view: camera 90 wide in Y; draw at x=57.5 center, y=0 if column center at 0; ring radius100
ax2.clear(); ax2.set_xlim(-260,260); ax2.set_ylim(-240,420); ax2.set_aspect("equal"); ax2.axis("off")
ax2.text(-250,405,"B. 俯视总成 (X–Y)",fontproperties=FPB,fontsize=10.5,color="#1F4E79")
ax2.add_patch(Circle((0,0),100,fill=False,ec="#7c3aed",lw=2.0))
ax2.add_patch(Circle((0,0),84,fill=False,ec="#7c3aed",lw=1.0,ls="--"))
ax2.add_patch(Circle((0,0),70,fc="#e2e8f0",ec="#475569",lw=1.1))
ax2.add_patch(Rectangle((57.5-12.5,-45),25,90,fc="#0ea5e9",ec="#075985",lw=1.2))
ax2.text(0,-118,"TOP-CAM 90×25×25（单/双视 ±57.5）",ha="center",va="top",fontproperties=FP,fontsize=7.0,color="#0369a1")
ax2.add_patch(Rectangle((-57.5-12.5,-45),25,90,fc="none",ec="#0ea5e9",lw=0.9,ls="--"))
# ring front/back cameras top view: at x=±86, y=0, size 25(X) × 90(Y); draw
ax2.add_patch(Rectangle((86-12.5,-45),25,90,fc="#0284c7",ec="#075985",lw=1.2))
ax2.add_patch(Rectangle((-86-12.5,-45),25,90,fc="#0369a1",ec="#075985",lw=1.2))
ax2.text(150,85,"CAM-F",fontproperties=FP,fontsize=7.2,color="#0284c7")
ax2.text(-150,85,"CAM-B",fontproperties=FP,fontsize=7.2,color="#0369a1")
ax2.text(0,118,"φ200 环（OD200 / ID168）",ha="center",fontproperties=FP,fontsize=7.6,color="#5B21B6")
# FOV arrows in top view
ax2.annotate("",xy=(220,0),xytext=(104,0),arrowprops=dict(arrowstyle="->",color="#0284c7",lw=1.2))
ax2.annotate("",xy=(-220,0),xytext=(-104,0),arrowprops=dict(arrowstyle="->",color="#0369a1",lw=1.2))
ax2.text(0,-170,"彩色：顶视相机与环前/环后相机均为 90×25×25",ha="center",fontproperties=FP,fontsize=6.9,color="#475569")
ax2.text(0,-192,"（与 /space/topcam 同型，FOV 87°×58°）",ha="center",fontproperties=FP,fontsize=6.9,color="#475569")
# axes
ax2.annotate("",xy=(-230,240),xytext=(-230,200),arrowprops=dict(arrowstyle="->",color="#0f172a",lw=1.1))
ax2.text(-230,250,"Y",ha="center",fontproperties=FPB,fontsize=8,color="#0f172a")
ax2.annotate("",xy=(-200,200),xytext=(-240,200),arrowprops=dict(arrowstyle="->",color="#0f172a",lw=1.1))
ax2.text(-190,188,"X",ha="center",fontproperties=FPB,fontsize=8,color="#0f172a")

# ---------- Axes 3: subsystem block diagram ----------
ax3=fig.add_axes([0.56,0.07,0.42,0.80]); ax3.set_xlim(0,100); ax3.set_ylim(0,100); ax3.axis("off")
ax3.text(0,97,"C. 子系统组成与接口（组装为 1 个子系统：CAM-SUBSYS）",fontproperties=FPB,fontsize=10.5,color="#1F4E79")
# subsystem dashed box
ax3.add_patch(FancyBboxPatch((1,18),58,72,boxstyle="round,pad=0.4,rounding_size=2",fc="#F8FAFC",ec="#1F4E79",lw=1.6,ls="--"))
ax3.text(30,86.5,"CAM-SUBSYS 固定视觉相机子系统",ha="center",fontproperties=FPB,fontsize=10.0,color="#1F4E79")
def card(x,y,w,h,title,body,fc,ec):
    ax3.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.3,rounding_size=1.5",fc=fc,ec=ec,lw=1.0))
    ax3.text(x+1.4,y+h-2.4,title,fontproperties=FPB,fontsize=8.4,color=ec,va="top")
    ax3.text(x+1.4,y+h-6.5,body,fontproperties=FP,fontsize=7.4,color="#1F2937",va="top",linespacing=1.45)
card(3.5,64,52,17,"① TOP-CAM 顶视相机单元 (/space/topcam)",
     "1×（单前视）或 2×（前后双视 ±57.5，背净距 90）\n90×25×25 · 俯 35° · FOV 87°×58° · 透镜 z≈337\n台面覆盖 x≈239..3282（后视镜像 −3282..−239）", "#E0F2FE","#0369A1")
card(3.5,45,52,16,"② CAM-RING 环视相机单元 (/space/camring)",
     "φ200 环 OD200/ID168/厚14 @ z433..447；抱箍 φ146 + 钢条\n环前 CAM-F(+86) / 环后 CAM-B(−86)，90×25×25，z453\n俯 35°（可调 0–60°），FOV 87°×58°，透镜 z≈456", "#EDE9FE","#6D28D9")
card(3.5,27,52,15,"③ 安装/支架/标定 (同属一个机械总成)",
     "立柱 φ140×328 + 法兰 φ189×12 @ (0,250)\n抱箍 φ146 (z306..326) + 钢条 22×4×L117.8\ncalib.json → zmax_params.py；俯角锁紧/复标定", "#F1F5F9","#475569")
# outputs
ax3.annotate("",xy=(79,64),xytext=(60,64),arrowprops=dict(arrowstyle="->",color="#1F4E79",lw=1.6))
card(79,52,20,26,"下游接口\n550C / 8888",
     "图像帧 + 时间戳/帧龄\n→ VEH.5.252 YOLO\n→ 视觉引导/定位/复检\n→ 状态空间/HMI 多视角", "#ECFDF5","#047857")
ax3.annotate("",xy=(79,32),xytext=(60,32),arrowprops=dict(arrowstyle="->",color="#64748B",lw=1.4))
card(79,20,20,18,"控制/标定",
     "触发/俯角锁紧\n标定外参/工作平面\ncalib.json 真源", "#FFF7ED","#B45309")
# eye-in-hand separate box bottom
ax3.add_patch(FancyBboxPatch((2,1.5),97,13,boxstyle="round,pad=0.3,rounding_size=1.5",fc="#FFFBEB",ec="#D97706",lw=1.1,ls="--"))
ax3.text(4.2,12.8,"④ 腕部相机 ×2（eye-in-hand，随臂）与 TOP-CAM 同型 90×25×25、FOV87°×58°，独立于固定 CAM-SUBSYS",
         fontproperties=FP,fontsize=7.0,color="#92400E",va="top")
ax3.text(4.2,9.4,"经 /space/arm 三视图与 HMI ④⑤ 显示；位置 p6−28mm·轴 ±52mm·侧向，看 TCP+170mm",
         fontproperties=FP,fontsize=7.0,color="#92400E",va="top")
ax3.text(4.2,5.9,"用于取/放/翻转对位与复检（仿真，真机待标定）",fontproperties=FP,fontsize=7.0,color="#92400E",va="top")

fig.savefig(os.path.join(OUTDIR,"fig_camera_subsystem_v11.png"),dpi=200,bbox_inches="tight",facecolor="white")
print("saved",os.path.join(OUTDIR,"fig_camera_subsystem_v11.png"))

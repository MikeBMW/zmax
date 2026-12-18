# -*- coding: utf-8 -*-
"""V1.1 方案图：视觉布置/系统架构/全流程/UPH 对比/导航与换盘"""
import os, json, math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle, Circle, FancyArrowPatch, Polygon, Wedge, Arc
from matplotlib.font_manager import FontProperties, fontManager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(ROOT, "docs", "6-开阳-工程落地", "state_space_system_design_20261217")
FIG = os.path.join(OUTDIR, "figures", "v11")
os.makedirs(FIG, exist_ok=True)
E = json.load(open(os.path.join(OUTDIR, "evidence_v11.json"), encoding="utf-8"))
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
FP = FontProperties(fname=FONT)
FPB = FontProperties(fname="/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
fontManager.addfont(FONT)
matplotlib.rcParams["font.family"] = FontProperties(fname=FONT).get_name()

def txt(ax,x,y,s,size=9,color="#0f172a",weight="normal",ha="center",va="center",rot=0):
    ax.text(x,y,s,fontproperties=(FPB if weight=="bold" else FP),fontsize=size,color=color,ha=ha,va=va,rotation=rot,linespacing=1.35)

def box(ax,x,y,w,h,title="",sub="",fc="#eef6ff",ec="#2b6cb0",tc="#12304a",size=9.5,sub_size=None):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.25,rounding_size=0.8",fc=fc,ec=ec,lw=1.25))
    if title and sub:
        txt(ax,x+w/2,y+h*0.69,title,size=size,color=tc,weight="bold")
        txt(ax,x+w/2,y+h*0.30,sub,size=sub_size or (size-1.6),color="#475569")
    elif title:
        txt(ax,x+w/2,y+h/2,title,size=size,color=tc,weight="bold")
    elif sub:
        txt(ax,x+w/2,y+h/2,sub,size=size-0.8,color=tc)

def arrow(ax,x1,y1,x2,y2,color="#475569",lw=1.4,style="-|>",ms=11,ls="-"):
    ax.add_patch(FancyArrowPatch((x1,y1),(x2,y2),arrowstyle=style,mutation_scale=ms,color=color,lw=lw,linestyle=ls))

# ---------------- 1. 视觉系统布置（俯视 + 侧视） ----------------
fig = plt.figure(figsize=(13.6, 7.35), dpi=200)
fig.patch.set_facecolor("white")
fig.text(0.5,0.968,"视觉系统总体布置：传感器位置 / 前后关系 / 高低关系 / 俯角（世界坐标，mm；台面 z=0）",ha="center",fontproperties=FPB,fontsize=15.3,color="#0b2545")
fig.text(0.5,0.930,"立柱位于黑车顶面中心 (0,250)；+X 前=黄桌 tray，−X 后=灰桌方盘与三层架；双臂 R(0,0) / L(0,500)",ha="center",fontproperties=FP,fontsize=8.6,color="#475569")

ax = fig.add_axes([0.02,0.06,0.52,0.82])
ax.set_xlim(-1150,1120); ax.set_ylim(-920,1530); ax.set_aspect("equal"); ax.axis("off")
txt(ax,-1120,1460,"俯视（X–Y）",8.4,"#0b2545",ha="left",weight="bold")
ax.add_patch(Rectangle((-960,-550),1910,1600,fc="#f8fafc",ec="#64748b",lw=1.4,ls="--"))
txt(ax,-80,1110,"工作区 1910×1600",7.4,"#64748b")
ax.add_patch(Rectangle((-960,-550),600,1600,fc="#e2e8f0",ec="#64748b",lw=1.0))
txt(ax,-660,-500,"后灰桌（−X）\n来料方盘 4 盘 / 换盘区",8.2,"#334155",weight="bold")
ax.add_patch(Rectangle((350,-550),600,1600,fc="#fef3c7",ec="#b7791f",lw=1.1))
txt(ax,650,-500,"前黄桌（+X）\ntray 2 盘 ×30 槽",8.2,"#7c4a03",weight="bold")
ax.add_patch(Rectangle((-359.5,-550),709,400,fc="#f1f5f9",ec="#94a3b8",lw=.7))
ax.add_patch(Rectangle((-359.5,650),709,400,fc="#f1f5f9",ec="#94a3b8",lw=.7))
# racks
for y,nm in [(-830,"三层架 −Y 侧\n红 YR / 绿 R"),(1340,"三层架 +Y 侧\n红 YL / 绿 L")]:
    ax.add_patch(Rectangle((-1020,y-38),330,76,fc="#e9d5ff",ec="#7e22ce",lw=.9))
    txt(ax,-855,y,nm,6.8,"#581c87")
ax.add_patch(Rectangle((-300,-150),600,800,fc="#0f172a",ec="#0f172a",alpha=.88))
txt(ax,-225,620,"黑色小车 600×800",7.4,"#ffffff",ha="left",weight="bold")
for y,nm,col,ec in [(-297.5,"绿0","#bbf7d0","#15803d"),(797.5,"绿1","#bbf7d0","#15803d"),(50,"红0","#fecaca","#b91c1c"),(450,"红1","#fecaca","#b91c1c")]:
    ax.add_patch(Rectangle((-850,y-55),150,110,fc=col,ec=ec,lw=.8))
    txt(ax,-775,y,nm,7.4,ec,weight="bold")
for y,nm in [(50,"R tray 30"),(450,"L tray 30")]:
    ax.add_patch(Rectangle((520,y-80),260,160,fc="#fde68a",ec="#92400e",lw=.9))
    txt(ax,650,y,nm,7.6,"#78350f",weight="bold")
# arms
for nm,(x,y) in [("R",(0,0)),("L",(0,500))]:
    ax.add_patch(Circle((x,y),42,fc="#1d4ed8",ec="white",lw=1.2))
    txt(ax,x,y,nm,9.5,"white",weight="bold")
    ax.add_patch(Rectangle((110,y-11),26,22,fc="#f59e0b",ec="#92400e",lw=.8))
# flips
for nm,y in [("flipN z=200",860),("flipS z=200",-360)]:
    ax.add_patch(Rectangle((-80,y-26),200,52,fc="#ede9fe",ec="#6d28d9",lw=1.1))
    txt(ax,-40,y+62,nm,7.2,"#5b21b6")
    ax.add_patch(FancyArrowPatch((60,y),(185,y),arrowstyle="-|>",mutation_scale=9,color="#6d28d9",lw=1.0))
# column & ring cams (keep top view clean: only ring F/B markers + column)
ax.add_patch(Circle((0,250),70,fc="#cbd5e1",ec="#475569",lw=1.0))
ax.add_patch(Circle((0,250),14,fc="#0ea5e9",ec="white",lw=.8))
txt(ax,0,188,"立柱 φ140",6.2,"#334155")
for cx,letter,col in [(86,"F","#0284c7"),(-86,"B","#0369a1")]:
    ax.add_patch(Circle((cx,250),16,fc=col,ec="white",lw=.9))
    txt(ax,cx,250,letter,6.8,"white",weight="bold")
# FOV arrows
for x0,x1,yy,label,col,ty,ha in [(86,620,220,"F 环前 +X → 前 tray（35°）","#0284c7",285,"left"),(-86,-620,280,"B 环后 −X → 灰桌 / 换盘（35°）","#0369a1",205,"right")]:
    arrow(ax,x0,yy,x1,yy,col,1.4)
    xx=360 if ha=="left" else -360
    ax.text(xx,ty,label,fontproperties=FP,fontsize=6.5,color=col,ha=ha,va="center",
            bbox=dict(fc="white",ec="none",alpha=.85,pad=0.8))
fig.text(0.02,0.018,"图例：圆圈=立柱/环前F/环后B 俯视标记；顶视相机 T（+57.5）/ T'（双视 −57.5）见侧视图；橙色=腕部相机（随臂运动）",ha="left",fontproperties=FP,fontsize=6.6,color="#475569")

# elevation
ax2 = fig.add_axes([0.565,0.06,0.415,0.82])
ax2.set_xlim(-980,980); ax2.set_ylim(-800,650); ax2.set_aspect("equal"); ax2.axis("off")
txt(ax2,-960,620,"侧视（X–Z）",8.4,"#0b2545",ha="left",weight="bold")
ax2.axhline(0,color="#64748b",lw=1.0); ax2.axhline(-750,color="#334155",lw=1.4)
txt(ax2,-940,-775,"地面 z=−750",6.8,"#334155",ha="left")
ax2.add_patch(Rectangle((-960,-15),600,15,fc="#e2e8f0",ec="#64748b",lw=.8))
ax2.add_patch(Rectangle((350,-15),600,15,fc="#fef3c7",ec="#b7791f",lw=.9))
txt(ax2,-660,48,"后灰桌",7.0,"#334155"); txt(ax2,650,48,"前黄桌",7.0,"#7c4a03")
ax2.add_patch(Rectangle((-300,-750),600,730,fc="#0f172a",alpha=.88,ec="#0f172a"))
txt(ax2,0,-390,"黑色小车 600×800×750",7.2,"#ffffff")
ax2.add_patch(Rectangle((-70,0),140,328,fc="#cbd5e1",ec="#475569",lw=1.0))
ax2.add_patch(Rectangle((-94.5,0),189,12,fc="#94a3b8",ec="#475569",lw=.8))
txt(ax2,0,155,"立柱 φ140×328",6.6,"#334155",rot=90)
ax2.add_patch(Rectangle((-100,433),200,14,fc="#94a3b8",ec="#475569",lw=.8))
txt(ax2,-112,440,"φ200 环 z=433..447",6.2,"#334155",ha="right")
def cam_box(cx,cz,tilt,mirror=False,col="#475569"):
    pts=[(-12.5,0),(12.5,0),(12.5,25),(-12.5,25)]
    t=math.radians(tilt); c,s=math.cos(t),math.sin(t); q=[]
    for x,z in pts:
        if mirror: x=-x
        q.append((cx+x*c+z*s,cz-x*s+z*c))
    ax2.add_patch(Polygon(q,closed=True,fc=col,ec="#111827",lw=.8))
cam_box(57.5,334,35,False,"#0ea5e9")
arrow(ax2,78,338,420,330,"#0ea5e9",1.1)
txt(ax2,195,408,"顶视前视 透镜 z≈337 · 俯35° · FOV87×58",6.2,"#0369a1",ha="left")
cam_box(86,453,35,False,"#0284c7"); cam_box(-86,453,35,True,"#0369a1")
arrow(ax2,104,458,640,480,"#0284c7",1.2); arrow(ax2,-104,458,-640,480,"#0369a1",1.2)
txt(ax2,180,570,"环前 F (+86) 透镜 z≈456 · 俯35° → +X",6.2,"#0284c7",ha="left")
txt(ax2,-180,570,"环后 B (−86) 透镜 z≈456 · 俯35° → −X",6.2,"#0369a1",ha="right")
ax2.add_patch(Rectangle((-160,-15),160,15,fc="#ede9fe",ec="#6d28d9",lw=.8))
ax2.add_patch(Circle((0,200),32,fc="#a78bfa",ec="#6d28d9",lw=.9))
txt(ax2,48,200,"翻转轴 z=200 · 叉指 +X",6.2,"#5b21b6",ha="left")
# height ruler
ax2.plot([800,800],[0,480],color="#b45309",lw=1.0)
for z,lab in [(0,"z=0 台面"),(200,"z=200 翻转轴"),(337,"z=337 顶视透镜"),(456,"z=456 环视透镜")]:
    ax2.plot([790,810],[z,z],color="#b45309",lw=1.0)
    txt(ax2,825,z,lab,6.2,"#b45309",ha="left")
fig.text(0.565,0.018,"腕部相机：装于左右腕部（eye-in-hand），随臂运动、无固定高度；FOV 58°，用于取/放/翻转对位与复检",ha="left",fontproperties=FP,fontsize=6.6,color="#92400e")
fig.savefig(os.path.join(FIG,"fig_vision_layout_v11.png"),bbox_inches="tight",facecolor="white")
plt.close(fig)

# ---------------- 2. 系统总体架构 V1.1 ----------------
fig, ax = plt.subplots(figsize=(13.333,7.5),dpi=200); fig.patch.set_facecolor("white")
ax.set_xlim(0,103); ax.set_ylim(-1,58); ax.axis("off")
txt(ax,50,56.0,"Z-MAX 状态空间工位 · 系统总体架构 V1.1（感知—规划/状态空间—调度—执行—控制）",15.2,"#0b2545",weight="bold")
txt(ax,50,53.0,"数据流：相机/场景 → 252 视觉引导 → 261/267 规划/IK → 522 总调度 → 271 执行 + 422 导航调度 → 场景/硬件 → 状态回传",7.9,"#475569")
layers=[(41.2,9.4,"感知层","#e8f5ff","#2b6cb0"),(30.7,9.4,"规划与状态空间层","#eefbf3","#237a57"),
        (20.2,9.4,"调度层","#fff7e6","#a15c00"),(9.7,9.4,"执行层","#f3edff","#5b3ea8"),
        (-0.4,9.6,"控制与硬件层","#f1f5f9","#334155")]
for y,h,name,fc,ec in layers:
    ax.add_patch(FancyBboxPatch((1.5,y),97,h,boxstyle="round,pad=0.25,rounding_size=1.0",fc=fc,ec=ec,lw=1.4))
    ax.add_patch(FancyBboxPatch((2.0,y+0.65),14.5,h-1.3,boxstyle="round,pad=0.2,rounding_size=0.7",fc="white",ec=ec,lw=1.0))
    txt(ax,9.25,y+h/2,name,8.6 if len(name)<8 else 8.0,ec,weight="bold")
per=[(18.5,42.1,17.5,"顶视相机 /space/topcam\n单前视 +57.5 / 双视 ±57.5\n俯 35° · FOV 87×58"),
     (37.5,42.1,17.5,"φ200 环前后相机\n/space/camring\n±86 · 俯 35° · 高位 z453"),
     (56.5,42.1,17.5,"左右腕部相机\n/space/arm · HMI ④/⑤\n随臂 eye-in-hand · FOV 58°"),
     (75.5,42.1,17.5,"场景数据源 VEH.5.501\n/space/tray/scene\n渲染帧 / 真值几何")]
for x,y,w,s in per: box(ax,x,y,w,7.2,"",s,"#ffffff","#2b6cb0","#12304a",7.7,7.2)
pl=[(18.5,31.6,17.5,"VEH.5.252 视觉引导\n/space/model/yolo\n3D box/位姿/类别/槽位"),
    (37.5,31.6,17.5,"VEH.5.261/267 规划\n/space/plan · /plan/ik\n路径/IK/关节限幅"),
    (56.5,31.6,17.5,"VEH.5.435 流形/安全通道\n/space/manifold\n每件一次完整通道"),
    (75.5,31.6,17.5,"VEH.5.268/270 翻转/放置\n/space/skill/flip\n/space/skill/precision")]
for x,y,w,s in pl: box(ax,x,y,w,7.2,"",s,"#ffffff","#237a57","#12304a",7.6,7.1)
box(ax,17.5,21.1,37.0,7.2,"VEH.5.522 总调度 Orchestrator","/space/skill/orchestrate · 工序状态机 / 配方锁(单色30槽) / 批次 / 超时重试 / 台账","#fffdf5","#a15c00","#7c2d12",8.8,7.2)
box(ax,57.5,21.1,37.0,7.2,"VEH.5.422 物理世界导航调度","/space/nav · 红/蓝车 move/swap · load_blue 上车 / unload_red 下车 · 方盘换盘路径调度","#fffdf5","#a15c00","#7c2d12",8.8,7.2)
box(ax,17.5,10.6,37.0,7.2,"VEH.5.271 动作执行器","/space/skill/exec · joint/tcp/action · 80ms 指令通道 · ACK + 状态回传","#faf5ff","#5b3ea8","#3b1f7a",8.8,7.2)
box(ax,57.5,10.6,37.0,7.2,"场景执行器 + HMI 多视角","Three.js 场景: 双臂/翻转/吸盘/车/盘; /space/tray/hmi ①–⑦ 实时多窗","#faf5ff","#5b3ea8","#3b1f7a",8.8,7.2)
box(ax,17.5,0.5,77.0,8.2,"控制与硬件层 · Thor 控制器（真机待接入）","2×6 关节 + 2 翻转轴 · EtherCAT/伺服 · 真空 I/O · 急停/门/气压安全链 · 红/蓝车与三层架（场景）· 换盘/上料只经 8793 授权","#f8fafc","#334155","#1e293b",8.3,7.1)
for x in (36.0,76.5):
    arrow(ax,x,30.5,x,28.5,"#a15c00",1.4); arrow(ax,x,20.9,x,17.8,"#5b3ea8",1.4)
arrow(ax,36.0,10.4,36.0,8.9,"#334155",1.4); arrow(ax,76.0,10.4,76.0,8.9,"#334155",1.4)
# feedback bus
arrow(ax,97.3,12.0,97.3,45.8,"#237a57",1.7)
arrow(ax,97.3,45.8,93.2,45.8,"#237a57",1.4)
ax.text(99.0,28.0,"状态 / ACK 回传 → 记忆总线",fontproperties=FP,fontsize=6.8,color="#237a57",rotation=90,ha="center",va="center")
fig.savefig(os.path.join(FIG,"fig_system_arch_v11.png"),bbox_inches="tight",facecolor="white")
plt.close(fig)

# ---------------- 3. 全流程状态机 ----------------
fig, ax = plt.subplots(figsize=(13.33,6.9),dpi=200); fig.patch.set_facecolor("white")
ax.set_xlim(0,100); ax.set_ylim(0,56); ax.axis("off")
txt(ax,50,53.5,"单色 30 槽 Tray 全流程：红环 → 换盘/换 Tray → 绿环（禁止混放）",15.5,"#0b2545",weight="bold")
txt(ax,50,50.4,"VEH.5.522 编排工序与配方锁；VEH.5.422 统一负责车体移动、上车/换车/下车与方盘换盘路径",8.6,"#475569")
def st(x,y,w,h,t,s,fc,ec,tc="#12304a"):
    box(ax,x,y,w,h,t,s,fc,ec,tc,8.6,7.2)
# red row y=33
st(2,34.5,17,10.5,"① 配方锁 RED","tray 30 槽只允许红环\n(color=red, 目标30)","#fff1f2","#be123c")
st(21,34.5,18,10.5,"② 并发上料","R 单吸盘 1 件/拍\nL ee4 4 件/拍","#fff1f2","#be123c")
st(41,34.5,18,10.5,"③ 方盘空?","VEH.5.422 swap_pan\n空盘→中层 / 顶层满盘→灰桌","#fff7ed","#c2410c")
st(61,34.5,18,10.5,"④ 红色到 30 件?","未满 → 继续 ②\n满 30 → 进入换 Tray","#fff1f2","#be123c")
st(81,34.5,17,10.5,"⑤ 换 Tray","422: load_blue 上车\n→ swap 换车 → unload_red 下车","#fff7ed","#c2410c")
for x1,x2 in [(19.2,20.8),(39.2,40.8),(59.2,60.8),(79.2,80.8)]:
    arrow(ax,x1,39.7,x2,39.7,"#be123c",1.8)
arrow(ax,50,34.3,50,32.4,"#c2410c",1.3,ls="--")
# green row y=18
st(2,18.5,17,10.5,"⑥ 配方锁 GREEN","仅在换 tray 确认后切换\n禁止红绿混放","#f0fdf4","#15803d")
st(21,18.5,18,10.5,"⑦ 并发上料 + 翻转","绿环经翻转电机\n0→180° / 500ms","#f0fdf4","#15803d")
st(41,18.5,18,10.5,"⑧ 方盘空?","VEH.5.422 swap_pan\n绿色架中层/顶层匹配","#fff7ed","#c2410c")
st(61,18.5,18,10.5,"⑨ 绿色到 30 件?","未满 → 继续 ⑦\n满 30 → 进入换 Tray","#f0fdf4","#15803d")
st(81,18.5,17,10.5,"⑩ 满盘流转","422: 上车/换车/下车\n下一批颜色再次配方","#fff7ed","#c2410c")
for x1,x2 in [(19.2,20.8),(39.2,40.8),(59.2,60.8),(79.2,80.8)]:
    arrow(ax,x1,23.7,x2,23.7,"#15803d",1.8)
arrow(ax,50,18.3,50,16.4,"#15803d",1.3,ls="--")
# bottom guards / notes
rect_y=2.0
ax.add_patch(FancyBboxPatch((2,rect_y),96,10.8,boxstyle="round,pad=0.25,rounding_size=0.8",fc="#f8fafc",ec="#cbd5e1",lw=1.0))
txt(ax,4,11.2,"关键约束 / 验收判据",9.2,"#0b2545",ha="left",weight="bold")
notes=[
"• 配方锁：同一 tray 仅允许一种拉环色；30 个槽全满才可流转；换色必须经过满盘下车 + 新空盘上车，禁止红/绿混放。",
"• 换盘：后灰桌 4 个方盘位任一为 0 件触发；空盘飞入对应三层架子车中层（+40mm/层，最多 7 层）；顶层取同色 12 件满盘飞回原盘位；红盘走 YR/YL，绿盘走 R/L。",
"• 上车/换车/下车：VEH.5.422 的 load_blue / swap / unload_red；实测 load_blue 2.16s、swap 8.65s、unload_red 2.32s（场景飞运/车体导航）；目标车位占用则拒绝。",
"• 双手并发：R 单吸盘 1 件/拍、L ee4 4 件/拍；当前绿色左 ee4 仍按单件内侧杯翻转上料（4 件批量翻转列为下一步）。",
"• 真机边界：当前均为 8888 + Three.js 仿真；真实 Thor、相机、真空/翻转安全联锁与 8793 授权未接入，不得把场景动画当真实执行。",
]
for i,n in enumerate(notes):
    txt(ax,4,9.4-i*1.45,n,7.1,"#334155",ha="left")
fig.savefig(os.path.join(FIG,"fig_scenario_flow_v11.png"),bbox_inches="tight",facecolor="white")
plt.close(fig)

# ---------------- 4. UPH 对比 ----------------
fig, axes = plt.subplots(1,3,figsize=(13.33,5.6),dpi=200,gridspec_kw={"width_ratios":[1,1,1.18]})
fig.patch.set_facecolor("white")
fig.suptitle("UPH 对比统计：单吸盘 vs 4吸盘 / 左右手 / 单色 30 槽批（开发估算，非真机验收）",fontproperties=FPB,fontsize=14.6,color="#0b2545",y=0.985)
ax=axes[0]; ax.set_title("红环阶段：单吸盘 vs 4吸盘",fontproperties=FPB,fontsize=10.8,color="#0b2545")
bars=ax.bar(["单吸盘 R\n1 件/拍","4吸盘 L\n4 件/拍"],[1,4],color=["#64748b","#0f766e"],width=.55)
for b,v in zip(bars,[1,4]): ax.text(b.get_x()+b.get_width()/2,v+.12,f"{v} 件/拍",ha="center",fontproperties=FPB,fontsize=9.5)
ax.set_ylim(0,6.0); ax.set_ylabel("每拍取件数",fontproperties=FP,fontsize=9)
ax.tick_params(labelsize=8.3); ax.grid(axis="y",alpha=.25)
ax.text(.5,.90,"保守实测：每拍 25.15s\nR 143 件/时 · L 573 件/时\n单拍产能 4.0×",transform=ax.transAxes,ha="center",va="top",fontproperties=FP,fontsize=8.2,color="#334155",bbox=dict(fc="#f8fafc",ec="#cbd5e1",lw=.8,boxstyle="round,pad=0.35"))

ax=axes[1]; ax.set_title("左右手实测（ee4 自动调度 run#2）",fontproperties=FPB,fontsize=10.8,color="#0b2545")
x=[0,1]; w=.34
ax.bar([i-w/2 for i in x],[1,1],w,label="右手单吸盘",color="#64748b")
ax.bar([i+w/2 for i in x],[4,1],w,label="左手 ee4",color="#0f766e")
ax.set_xticks(x); ax.set_xticklabels(["红环阶段 6.73s","绿环翻面阶段 8.57s"],fontproperties=FP,fontsize=8.4)
for xi,(r,l) in enumerate([(1,4),(1,1)]):
    ax.text(xi-w/2,r+.10,str(r),ha="center",fontproperties=FPB,fontsize=8.8)
    ax.text(xi+w/2,l+.10,str(l),ha="center",fontproperties=FPB,fontsize=8.8)
ax.set_ylabel("完成件数",fontproperties=FP,fontsize=9); ax.set_ylim(0,6.0)
ax.legend(prop=FP,fontsize=7.8,loc="upper right"); ax.grid(axis="y",alpha=.25); ax.tick_params(labelsize=8.3)
ax.text(.5,.90,"红环：R 1 / L 4（4×）\n绿环：R 1 / L 1（当前单件翻转）",transform=ax.transAxes,ha="center",va="top",fontproperties=FP,fontsize=8.0,color="#334155",bbox=dict(fc="#f8fafc",ec="#cbd5e1",lw=.8,boxstyle="round,pad=0.35"))

ax=axes[2]; ax.set_title("双盘 60 件单色批 UPH（保守模型）",fontproperties=FPB,fontsize=10.8,color="#0b2545")
names=["V1.0 基线\n双臂单吸盘","L4+R1\n红环批","L4+R1\n绿环批","双臂 ee4\n红环外推"]; uph=[261.8,279.6,240.0,985.7]; cols=["#94a3b8","#0f766e","#7c3aed","#0891b2"]
bars=ax.bar(names,uph,color=cols,width=.62)
for b,v in zip(bars,uph): ax.text(b.get_x()+b.get_width()/2,v+22,f"{v:.1f}",ha="center",fontproperties=FPB,fontsize=8.8)
ax.axhline(300,color="#dc2626",ls="--",lw=1.1)
ax.set_xlim(-0.55,3.68); ax.text(3.62,335,"目标\n300",fontproperties=FPB,fontsize=7.8,color="#dc2626",ha="right",va="bottom")
ax.set_ylim(0,1350); ax.set_ylabel("UPH（件/时）",fontproperties=FP,fontsize=9); ax.tick_params(labelsize=7.7); ax.grid(axis="y",alpha=.25)
ax.text(.5,.90,"瓶颈：右手单吸盘 30 拍\n左手 4× 快 → 早空闲(利用率 26.7%)\n绿环单件翻转更慢",transform=ax.transAxes,ha="center",va="top",fontproperties=FP,fontsize=7.8,color="#334155",bbox=dict(fc="#f8fafc",ec="#cbd5e1",lw=.8,boxstyle="round,pad=0.35"))
fig.tight_layout(rect=[0,0,1,0.93])
fig.savefig(os.path.join(FIG,"fig_uph_compare_v11.png"),bbox_inches="tight",facecolor="white")
plt.close(fig)

# ---------------- 5. VEH.5.422 导航 + 换盘 ----------------
fig = plt.figure(figsize=(13.33,6.1),dpi=200); fig.patch.set_facecolor("white")
fig.text(.5,.972,"VEH.5.422 物理世界导航：红/蓝车移动、上车/换车/下车与方盘换盘路径",ha="center",fontproperties=FPB,fontsize=14.6,color="#0b2545")
fig.text(.5,.937,"左：车体与三个车位（420mm/s；冲突拒绝/绕行）；右：后灰桌方盘 → 三层架中层 / 顶层满盘 → 灰桌（纯飞入飞出）",ha="center",fontproperties=FP,fontsize=8.4,color="#475569")
ax=fig.add_axes([0.025,0.07,0.47,0.80]); ax.set_xlim(-150,2650); ax.set_ylim(-1400,2150); ax.set_aspect("equal"); ax.axis("off")
for nm,(x,y),fc in [("station 站台",(1300,250),"#dcfce7"),("fwd 前位",(1300,-900),"#e0f2fe"),("aft 后位",(1300,1650),"#fee2e2")]:
    ax.add_patch(Rectangle((x-330,y-400),660,800,fc=fc,ec="#64748b",lw=1.0,ls="--"))
    txt(ax,x-300,y+470,f"{nm}  ({x},{y})",7.4,"#334155",ha="left",weight="bold")
ax.add_patch(Rectangle((1100,-120),600,740,fc="#2563eb",ec="#1e3a8a",lw=1.2,alpha=.88))
txt(ax,1400,250,"蓝色车\n(上车 load_blue)",8.2,"white",weight="bold")
ax.add_patch(Rectangle((1000,-1280),600,740,fc="#dc2626",ec="#7f1d1d",lw=1.2,alpha=.88))
txt(ax,1300,-910,"红色车\n(下车 unload_red)",8.2,"white",weight="bold")
# detour
route=[(1600,-900),(2110,-900),(2110,1650),(1600,1650)]
ax.plot([p[0] for p in route],[p[1] for p in route],"#c2410c",lw=2.0,ls="--")
for i in range(3): arrow(ax,*route[i],*route[i+1],"#c2410c",1.4)
txt(ax,2160,300,"绕行 4070mm / 10.1s\n（目标车位被占）",7.0,"#c2410c",ha="left")
ax.plot([1300,1300],[-500,250],"#0f766e",lw=2.0,ls=":")
txt(ax,1330,10,"直行 1150mm / 3.0s",6.8,"#0f766e",ha="left")
txt(ax,-140,2050,"车体 600×800；move / swap / load_blue / unload_red",8.0,"#0b2545",ha="left",weight="bold")
txt(ax,-140,-1370,"实测：load_blue 2.16s · swap 8.65s · unload_red 2.32s · move 直行 3.0s / 绕行 10.1s",7.2,"#334155",ha="left")

ax2=fig.add_axes([0.51,0.07,0.46,0.80]); ax2.set_xlim(-1150,1250); ax2.set_ylim(-1150,1750); ax2.set_aspect("equal"); ax2.axis("off")
txt(ax2,-1120,1650,"方盘换盘规则（红/绿自动匹配）",8.0,"#0b2545",ha="left",weight="bold")
# gray table
ax2.add_patch(Rectangle((-900,-550),560,1500,fc="#e2e8f0",ec="#64748b",lw=1.0))
txt(ax2,-620,-720,"后灰桌 4 方盘位",7.8,"#334155")
for y,nm,col,ec in [(50,"红 GR_tab0","#fecaca","#b91c1c"),(450,"红 GR_tab1","#fecaca","#b91c1c"),(-297.5,"绿 G_tab0","#bbf7d0","#15803d"),(797.5,"绿 G_tab1","#bbf7d0","#15803d")]:
    ax2.add_patch(Rectangle((-790,y-55),150,110,fc=col,ec=ec,lw=.8))
    txt(ax2,-715,y,nm,6.5,ec,weight="bold")
# rack schematic left (two rack towers)
for y,nm in [(-250,"三层架（−Y 侧）\n红 YR / 绿 R"),(900,"三层架（+Y 侧）\n红 YL / 绿 L")]:
    ax2.add_patch(Rectangle((-1110,y-160),230,320,fc="#f3e8ff",ec="#7e22ce",lw=1.0))
    for z,lab in [(y-130,"下层 120"),(y-10,"中层 435"),(y+110,"上层 750")]:
        ax2.plot([-1100,-880],[z,z],color="#94a3b8",lw=1.0)
    ax2.add_patch(Rectangle((-1040,y-45),90,70,fc="#f59e0b",ec="#92400e",lw=.8))
    txt(ax2,-995,y-10,"空盘垛\n+40/层",5.6,"#7c2d12")
    txt(ax2,-880,y+155,nm,6.6,"#581c87",ha="left")
# arrows: gray empty -> rack middle; rack top -> gray
arrow(ax2,-790,450,-900,450,"#b91c1c",1.4)
txt(ax2,-845,510,"空盘",6.4,"#b91c1c")
arrow(ax2,-900,100,-790,100,"#15803d",1.4)
txt(ax2,-845,160,"满盘",6.4,"#15803d")
txt(ax2,-400,1500,"• 触发：后灰桌任一方盘 0 件（空盘）",6.0,"#334155",ha="left")
txt(ax2,-400,1380,"• 空盘：飞入对应三层架中层垛顶（+40mm/层，≤7 层）",6.0,"#334155",ha="left")
txt(ax2,-400,1260,"• 满盘：架子车顶层取同色 12 件满盘 → 灰桌原盘位",6.0,"#334155",ha="left")
txt(ax2,-400,1140,"• 红盘 → YR/YL；绿盘 → R/L；只飞入飞出，不用机械臂",6.0,"#334155",ha="left")
fig.savefig(os.path.join(FIG,"fig_nav_pan_v11.png"),bbox_inches="tight",facecolor="white")
plt.close(fig)
print("figures v11 written:", FIG)

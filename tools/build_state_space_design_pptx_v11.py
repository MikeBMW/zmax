# -*- coding: utf-8 -*-
"""生成 V1.1 PPT（2026-12-18）。"""
import json, os
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from PIL import Image

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR=os.path.join(ROOT,"docs","6-开阳-工程落地","state_space_system_design_20261217")
FIGD=os.path.join(OUTDIR,"figures"); FIGV=os.path.join(FIGD,"v11")
E=json.load(open(os.path.join(OUTDIR,"evidence_v11.json"),encoding="utf-8"))
OUT=os.path.join(OUTDIR,"Z-MAX_状态空间工位系统工程设计方案_V1.1_20261218.pptx")
FONT="Noto Sans CJK SC"
C_BLUE=RGBColor(0x1F,0x4E,0x79); C_DARK=RGBColor(0x0B,0x25,0x45); C_SLATE=RGBColor(0x47,0x55,0x69)
C_LIGHT=RGBColor(0xE8,0xF0,0xF8); C_ORANGE=RGBColor(0xEA,0x58,0x0C); C_WHITE=RGBColor(255,255,255); C_GRAY=RGBColor(0x64,0x74,0x8B)
C_TEAL=RGBColor(0x0F,0x76,0x6E); C_RED=RGBColor(0xB9,0x1C,0x1C); C_GREEN=RGBColor(0x16,0x65,0x34)

prs=Presentation(); prs.slide_width=Inches(13.333); prs.slide_height=Inches(7.5)
blank=prs.slide_layouts[6]

def slide():
    s=prs.slides.add_slide(blank)
    bg=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,0,0,prs.slide_width,prs.slide_height)
    bg.fill.solid(); bg.fill.fore_color.rgb=C_WHITE; bg.line.fill.background()
    return s

def tx(s,x,y,w,h,text,size=14,bold=False,color=C_DARK,align=PP_ALIGN.LEFT,anchor=MSO_ANCHOR.TOP,italic=False,spacing=1.05):
    tb=s.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
    tf=tb.text_frame; tf.word_wrap=True; tf.vertical_anchor=anchor
    tf.margin_left=Inches(0.03); tf.margin_right=Inches(0.03); tf.margin_top=Inches(0.01); tf.margin_bottom=Inches(0.01)
    lines=text.split("\n")
    for i,line in enumerate(lines):
        p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
        p.alignment=align; p.line_spacing=spacing
        r=p.add_run(); r.text=line
        r.font.name=FONT; r.font.size=Pt(size); r.font.bold=bold; r.font.italic=italic; r.font.color.rgb=color
    return tb

def header(s,title,sub=None,num=None):
    bar=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(0),Inches(0),Inches(13.333),Inches(0.92))
    bar.fill.solid(); bar.fill.fore_color.rgb=C_BLUE; bar.line.fill.background()
    acc=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(0),Inches(0.92),Inches(13.333),Inches(0.06))
    acc.fill.solid(); acc.fill.fore_color.rgb=C_ORANGE; acc.line.fill.background()
    tx(s,0.45,0.16,12.4,0.6,title,24,True,C_WHITE,anchor=MSO_ANCHOR.MIDDLE)
    if sub: tx(s,0.47,1.08,12.4,0.36,sub,12,False,C_SLATE)
    tx(s,12.45,7.08,0.75,0.3,f"{len(prs.slides):02d}",10,True,C_GRAY,align=PP_ALIGN.RIGHT)
    tx(s,0.45,7.1,7.5,0.3,"Z-MAX · 状态空间工位系统工程设计方案 V1.1 · 2026-12-18",8.5,False,C_GRAY)

def bullets(s,x,y,w,h,items,size=13,color=C_DARK,bullet_color=C_ORANGE,spacing=1.12,gap=5):
    tb=s.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
    tf=tb.text_frame; tf.word_wrap=True
    tf.margin_left=Inches(0.03); tf.margin_right=Inches(0.03); tf.margin_top=Inches(0.02)
    for i,it in enumerate(items):
        if isinstance(it,tuple): txt,sz=it
        else: txt,sz=it,size
        p=tf.paragraphs[0] if i==0 else tf.add_paragraph()
        p.space_after=Pt(gap); p.line_spacing=spacing
        r=p.add_run(); r.text="■ "; r.font.name=FONT; r.font.size=Pt(sz-3); r.font.color.rgb=bullet_color; r.font.bold=True
        r2=p.add_run(); r2.text=txt; r2.font.name=FONT; r2.font.size=Pt(sz); r2.font.color.rgb=color
    return tb

def box(s,x,y,w,h,fill=C_LIGHT,line=None,radius=False):
    shp=s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(h))
    shp.fill.solid(); shp.fill.fore_color.rgb=fill
    if line: shp.line.color.rgb=line; shp.line.width=Pt(1.1)
    else: shp.line.fill.background()
    return shp

def pic(s,path,x,y,max_w,max_h,caption=None):
    im=Image.open(path); iw,ih=im.size; r=min(max_w/iw,max_h/ih)
    w,h=iw*r,ih*r
    left=x+(max_w-w)/2; top=y+(max_h-h)/2
    s.shapes.add_picture(path,Inches(left),Inches(top),Inches(w),Inches(h))
    if caption: tx(s,x,y+max_h+0.03,max_w,0.28,caption,9.5,False,C_GRAY,align=PP_ALIGN.CENTER)

def table(s,x,y,w,h,headers,rows,col_widths=None,fs=10.5,header_fs=10.5,row_h=None,header_fill=C_BLUE,zebra=True):
    shape=s.shapes.add_table(len(rows)+1,len(headers),Inches(x),Inches(y),Inches(w),Inches(h))
    tbl=shape.table
    if col_widths:
        tot=sum(col_widths)
        for i,cw in enumerate(col_widths): tbl.columns[i].width=Inches(w*cw/tot)
    for j,hd in enumerate(headers):
        c=tbl.cell(0,j); c.text=""; c.fill.solid(); c.fill.fore_color.rgb=header_fill
        c.margin_left=Inches(0.05); c.margin_right=Inches(0.04); c.margin_top=Inches(0.025); c.margin_bottom=Inches(0.025)
        p=c.text_frame.paragraphs[0]; p.alignment=PP_ALIGN.LEFT
        r=p.add_run(); r.text=str(hd); r.font.name=FONT; r.font.size=Pt(header_fs); r.font.bold=True; r.font.color.rgb=C_WHITE
    for i,row in enumerate(rows):
        for j,val in enumerate(row):
            c=tbl.cell(i+1,j); c.text=""
            c.fill.solid(); c.fill.fore_color.rgb=(C_WHITE if (i%2==0 or not zebra) else RGBColor(0xF1,0xF5,0xF9))
            c.margin_left=Inches(0.05); c.margin_right=Inches(0.04); c.margin_top=Inches(0.02); c.margin_bottom=Inches(0.02)
            p=c.text_frame.paragraphs[0]; p.line_spacing=1.0
            r=p.add_run(); r.text=str(val); r.font.name=FONT; r.font.size=Pt(fs); r.font.color.rgb=C_DARK
    if row_h:
        for i in range(len(rows)+1): tbl.rows[i].height=Inches(row_h if i else min(max(0.38,h/(len(rows)+1)),0.5))
    return tbl

def kv(s,x,y,w,h,title,val,color=C_BLUE,val_size=20,title_size=9):
    box(s,x,y,w,h,RGBColor(0xF8,0xFA,0xFC),line=RGBColor(0xCB,0xD5,0xE1),radius=True)
    tx(s,x+0.12,y+0.06,w-0.24,0.28,title,title_size,False,C_GRAY)
    tx(s,x+0.12,y+0.32,w-0.24,h-0.36,val,val_size,True,color)

# 1 cover
s=prs.slides.add_slide(blank)
bg=s.shapes.add_shape(MSO_SHAPE.RECTANGLE,0,0,prs.slide_width,prs.slide_height)
bg.fill.solid(); bg.fill.fore_color.rgb=C_DARK; bg.line.fill.background()
box(s,0,0,0.22,7.5,C_ORANGE)
tx(s,0.85,1.15,11.5,0.8,"Z-MAX 状态空间工位",24,True,RGBColor(0x94,0xA3,0xB8))
tx(s,0.85,1.95,11.5,1.3,"系统设计方案 · V1.1",44,True,C_WHITE)
tx(s,0.85,3.35,11.6,0.9,"CAM-SUBSYS 视觉相机子系统（topcam + camring） · 带腕部相机手臂三视图  ·  单/4 吸盘末端  ·  VEH.5.422 导航 · 单色 30 槽 Tray · UPH 对比",15.5,False,RGBColor(0xCB,0xD5,0xE1))
tx(s,0.85,4.6,11.5,0.4,"版本 V1.1   |   2026-12-18   |   内部技术方案",13,False,RGBColor(0x94,0xA3,0xB8))
for i,(k,v) in enumerate([("4 吸盘 / 4 件拍","左手批量"),("10/97 Hook","VEH.5.422 已启用"),("30 槽单色","禁止混放"),("UPH 对比","保守 279.6 / 240.0")]):
    kv(s,0.85+i*3.02,5.35,2.82,1.05,k,v,C_ORANGE if i==3 else RGBColor(0x38,0xBD,0xF8),16,9)

# 2 摘要
s=slide(); header(s,"本轮更新摘要与关键结论","V1.0 → V1.1：视觉方案、末端对比、导航调度、单色 30 槽场景与 UPH 对比",2)
bullets(s,0.55,1.58,6.2,5.2,[
 ("视觉子系统：topcam + φ200 camring 装在同一立柱总成 = CAM-SUBSYS（1 个子系统）；带腕部相机的手臂三视图新增入 /space/arm（相机与 topcam 同型 90×25×25、FOV87°×58°；右/左腕 ±52mm 可切换）；camring 已入 /space/ 清单。",12.5),
 ("顶视单/双视（±57.5，透镜 z337，俯35°）；φ200 环前/后（±86，z456，俯35°可调 0–60°）；HMI 1大+6小 7 窗；腕部相机用于取/放/翻转对位。",12.5),
 ("末端：/space/ee 单吸盘（OVEH-10-H+⌀15，嘴距81.6，含模块91.6）；/space/ee4 4×VAS-15 一吸盘一模块（34N，pitch 26–40，总高105.6），场景 clamp 24–40。",13),
 ("导航：VEH.5.422 统一入口 move/swap/load_blue/unload_red；station/fwd/aft 三车位、420mm/s；方盘换盘规则已实测（空盘中层、顶层同色满盘回灰桌）。",13),
 ("场景：单只 Tray 30 槽必须 30 红或 30 绿、不能混放；左4右1并发→方盘空换盘→满30→上车/换车/下车→切绿翻转。",13),
 ("UPH：单/4=4×；双 Tray 60 件保守模型红 279.6、绿 240.0；右手单吸盘与绿色单件翻转为瓶颈；基线300未宣称。",13),
],size=13)
# right stat cards
kv(s,7.05,1.62,2.75,1.15,"状态空间","97 节点 / 251 线",C_BLUE,20,9)
kv(s,10.0,1.62,2.75,1.15,"已启用 hook","10 / 97",C_TEAL,20,9)
kv(s,7.05,2.95,2.75,1.15,"左手 ee4 实测","3批×4=12 件",C_GREEN,18,9)
kv(s,10.0,2.95,2.75,1.15,"全量并行","24 件 / 285s",C_BLUE,18,9)
kv(s,7.05,4.28,2.75,1.15,"自动短批","7 件 / 19.47s",C_ORANGE,18,9)
kv(s,10.0,4.28,2.75,1.15,"保守模型","红 279.6 / 绿 240.0",C_RED,15,9)
box(s,7.05,5.62,5.7,1.15,RGBColor(0xFF,0xF7,0xED),line=RGBColor(0xFD,0xBA,0x74),radius=True)
tx(s,7.18,5.7,5.45,1.0,"边界：当前为 Three.js 运动学/动画仿真（real_send=False）；Thor 真机、真实相机/手眼标定、安全联锁、真实小车、配方锁代码接入、绿色4件翻转、NG 分流均未接入/待验证。",10.5,False,RGBColor(0x9A,0x34,0x12))

# 3 architecture
s=slide(); header(s,"总体架构：感知—规划/状态空间—调度—执行—控制","分层解耦 · 记忆总线 · 安全独立 · 仿真先行同契约 · 单色配方约束",3)
pic(s,os.path.join(FIGV,"fig_system_arch_v11.png"),0.35,1.5,12.65,5.15)

# 4 vision layout
s=slide(); header(s,"视觉系统总体布置：硬件尺寸 / 位置 / 高度 / 前后关系","台面 z=0；+X 前（黄桌Tray）/−X 后（灰桌方盘）；+Y 左；单位 mm",4)
pic(s,os.path.join(FIGV,"fig_vision_layout_v11.png"),0.25,1.48,12.85,5.2)

# 4.5 camera subsystem
s=slide(); header(s,"视觉相机子系统 CAM-SUBSYS：topcam + camring 组装为 1 个子系统","同一立柱总成（立柱 φ140×328 + 法兰 φ189×12）：顶视相机 z≈337 + φ200 环/抱箍/钢条 + 环前/环后 z≈456；腕部相机与 topcam 同型但随臂运动",0)
pic(s,os.path.join(FIGV,"fig_camera_subsystem_v11.png"),0.25,1.42,12.85,5.25)
tx(s,0.45,6.78,12.4,0.35,"一个机械/感知子系统：① TOP-CAM 顶视单元 ② CAM-RING 环视单元 ③ 立柱/法兰/抱箍钢条/标定；输出图像+时间戳/帧龄 → 550C → VEH.5.252 YOLO → 引导/定位/复检",10.2,True,C_BLUE)

# 5 topcam
s=slide(); header(s,"CAM-SUBSYS ① 顶视相机 /space/topcam 三视图（单前/双视）","90×25×25 相机（腕部相机同型）；立柱 φ140×328 + 法兰 φ189×12；俯 35°；FOV 87°×58°",0)
pic(s,os.path.join(FIGV,"shot_topcam_dual.png"),0.3,1.45,8.35,5.05)
box(s,8.85,1.55,4.1,4.95,C_LIGHT,radius=True)
tx(s,9.0,1.68,3.8,0.4,"关键尺寸与关系",15,True,C_BLUE)
bullets(s,9.0,2.12,3.82,4.2,[
 ("立柱中心 (0,250)，φ140×328；底座法兰 φ189×12",12),
 ("相机体 90(Y)×25(Z)×25(X)；单前视中心 x=+57.5；双视 ±57.5，背净距 90",12),
 ("相机中心 z=334，透镜 z≈337.1；俯角 35°",12),
 ("台面 z=0 覆盖：近边 x≈239，远边 x≈3282（半幅 y≈±2680）",12),
 ("URL：?mode=dual 切前后双视，?tilt= 预览俯角；实体 35°由支架/锁紧保证，调后复标定",11.5),
 ("HMI ② 前视为演示取景 48°/dist943，非实体光学视场",11.5),
],size=12,gap=4)

# 6 camring
s=slide(); header(s,"CAM-SUBSYS ② 环前后相机 /space/camring 三视图（已入清单）","OD200/ID168/带宽16/厚14，z=433..447；前+X 后−X；中心 (±86,0,453)，透镜 z≈456；同一立柱总成",0)
pic(s,os.path.join(FIGV,"shot_camring.png"),0.25,1.45,8.55,5.1)
box(s,9.0,1.58,3.95,4.95,C_LIGHT,radius=True)
tx(s,9.15,1.7,3.65,0.4,"环/支架/相机",15,True,C_BLUE)
bullets(s,9.15,2.12,3.68,4.2,[
 ("环：OD200 / ID168 / 带宽16 / 厚14；中心 z=440，环顶 z=447",12),
 ("抱箍 φ146 (r73)，z 306..326；钢条 22×4×L117.8，y=±74→±88",12),
 ("前/后相机：90×25×25，底座 34×44×10；透镜 z≈456.1",12),
 ("俯角 35°；前 Ry(tilt)，后 Rz(180)·Ry(tilt) 镜像",12),
 ("覆盖 z=0（35°）：前 x≈326..4443；后 x≈−4443..−326",12),
 ("分工：环前=黄桌Tray/翻转；环后=灰桌方盘/换盘",11.5),
],size=12,gap=4)

# 7 tilt
s=slide(); header(s,"俯角调节方式与台面覆盖关系","camring 实时滑杆 tilt 0–60°（默认35°）+ ringOD 160–260；topcam 35° 支架/参数固定",7)
box(s,0.5,1.55,6.05,2.15,C_LIGHT,radius=True)
tx(s,0.68,1.68,5.7,0.4,"① /space/camring：实时可调",15,True,C_BLUE)
bullets(s,0.68,2.1,5.65,1.55,[
 ("滑杆 tilt 0–60°（默认35°）、ringOD 160–260（默认200）；主/侧/俯/轴测同步重绘",11.5),
 ("前相机绕环顶底座（z=453）Ry(tilt)；后相机 Rz(180)·Ry(tilt) 镜像；光轴 (±cosθ,0,−sinθ)",11.5),
 ("联动：ringID=OD−32；camX=OD/2−14；钢条上端 y=OD/2−12",11.5),
],gap=3)
box(s,6.8,1.55,6.05,2.15,C_LIGHT,radius=True)
tx(s,6.98,1.68,5.7,0.4,"② /space/topcam：默认 35°",15,True,C_BLUE)
bullets(s,6.98,2.1,5.65,1.55,[
 ("页面无实时滑杆；URL ?tilt= 预览，?mode=dual 切双视",11.5),
 ("机械俯角由支架定位面/M4 锁紧保证；调整后复做台面标定",11.5),
 ("<29° 时 58° 垂直视场上部不打台面、远边趋于无限；建议 30–40°",11.5),
],gap=3)
rows=[]
for it in E["cameras"].get("coverage_tilt_sweep_camring_front",[]):
    if it.get("near_x") is not None:
        rows.append([f"{it['tilt']}°",f"{it['near_x']:.0f}",f"{it['far_x']:.0f}" if it['far_x']<10000 else ">10000（远场）"])
table(s,0.65,3.95,7.0,2.55,["俯角","近边 x (mm)","远边 x (mm) @台面 z=0"],rows,col_widths=[1,1.6,2.2],fs=10.5,header_fs=10.5)
box(s,7.95,3.98,4.8,2.5,RGBColor(0xFF,0xF7,0xED),line=RGBColor(0xFD,0xBA,0x74),radius=True)
tx(s,8.12,4.1,4.5,0.4,"工程结论",14,True,RGBColor(0x9A,0x34,0x12))
bullets(s,8.12,4.52,4.5,1.9,[
 ("俯角↑ → 近边靠近立柱、远边变近、覆盖变窄",11.5),
 ("生产建议 30–40°，换型/维修后复检并重标定",11.5),
 ("调角 = 松环顶 M5 → 调相机底座俯仰 → 锁紧扭矩记录 → calib.json 更新",11.5),
 ("覆盖按 FOV87×58 几何求交；畸变/遮挡/分辨率另标定",10.5),
],gap=3)

# 8 arm camera & HMI
s=slide(); header(s,"左右手臂相机（eye-in-hand）与 /space/tray/hmi 多视角","1 大 + 6 小：①场景3D ②前视 ③俯视 ④左腕 ⑤右腕 ⑥环前 ⑦环后",8)
pic(s,os.path.join(FIGV,"shot_hmi_fig.png"),0.3,1.45,8.65,4.95)
box(s,9.12,1.55,3.85,4.95,C_LIGHT,radius=True)
tx(s,9.27,1.67,3.55,0.38,"腕部相机口径（仿真）",14,True,C_BLUE)
bullets(s,9.27,2.08,3.55,3.0,[
 ("左右各1只，随腕部运动，无固定高度；与 topcam 同型 90×25×25",11.5),
 ("位置 = p6 − 28mm·工具轴 ± 52mm·侧向（右+52 / 左−52）",11.5),
 ("光轴指向 TCP 前方 +170mm；FOV 58°",11.5),
 ("④左腕/⑤右腕 实时显示；真机型号/支架/手眼标定待确认",11.5),
 ("/space/arm 单臂三视图+URDF/8797 TCP；手臂相机在 HMI 中呈现",11.5),
],gap=3)
box(s,9.27,5.25,3.5,1.05,RGBColor(0xFF,0xF7,0xED),line=RGBColor(0xFD,0xBA,0x74),radius=True)
tx(s,9.38,5.32,3.3,0.9,"注意：HMI ②为演示取景48°/943；③为虚拟88°俯视，非实体相机；⑥/⑦为实体环相机 35° 位姿。",9.8,False,RGBColor(0x9A,0x34,0x12))

# 9 arm with camera
s=slide(); header(s,"带腕部相机的手臂：/space/arm 三视图 / 轴测","四视图均画橙色腕部相机 + 光轴 + FOV 视锥；相机与 /space/topcam 同型 90×25×25、FOV87°×58°；右腕(+52)/左腕(−52)/关切换",0)
pic(s,os.path.join(FIGV,"shot_arm.png"),0.18,1.38,7.65,5.15,"/space/arm 实时页面：主视/俯视/左视/轴测 + 腕部相机（橙色）")
pic(s,os.path.join(FIGV,"shot_arm_zoom_front.png"),8.0,1.42,2.55,2.55,"局部放大：腕部相机（橙色）+ FOV87°×58° 视锥")
box(s,10.72,1.45,2.38,2.5,C_LIGHT,radius=True)
tx(s,10.85,1.55,2.12,0.35,"相机装在哪",12.5,True,C_BLUE)
bullets(s,10.85,1.92,2.15,1.95,[
 ("p6 −28mm·工具轴 ±52mm·侧向",10.2),
 ("光轴看 TCP+170mm",10.2),
 ("机身与 topcam 同型 90×25×25",10.2),
 ("俯角/视场 FOV87°×58°（仿真）",10.2),
],size=10.2,gap=2)
box(s,8.0,4.16,5.1,2.35,C_LIGHT,radius=True)
tx(s,8.15,4.27,4.8,0.35,"页面与 PPT 要点",12.5,True,C_BLUE)
bullets(s,8.15,4.66,4.85,1.8,[
 ("四个视图都能看到相机本体、镜头、光轴与视锥，标签“腕部相机”",10.0),
 ("顶部：右腕 (+52mm) / 左腕 (−52mm) / 关相机；按钮切换即重绘",10.0),
 ("当前 8797 关节遥测缺失 → 页面按 URDF 零位显示并标 stale；真机相机与手眼标定待接入",10.0),
 ("/space/tray/hmi ④⑤ 同时显示左右腕相机实时视角",10.0),
],gap=2)

# 10 ee vs ee4
s=slide(); header(s,"末端执行器三视图：/space/ee 单吸盘 vs /space/ee4 4 吸盘","同一 OVEH-10-H 真空发生器；右手单吸盘 / 左手 4 吸盘一吸盘一模块",10)
pic(s,os.path.join(FIGV,"shot_ee.png"),0.25,1.42,6.45,3.9,"/space/ee：OVEH-10-H + VAS-15 ⌀15×20；嘴距 81.6，含模块总高 91.6")
pic(s,os.path.join(FIGV,"shot_ee4.png"),6.8,1.42,6.3,3.9,"/space/ee4：4×VAS-15 沿 Y 并列；pitch 26–40（场景 clamp 24–40），总高 105.6")
bullets(s,0.45,5.75,12.45,1.2,[
 ("单吸盘：1×8.5N，1 件/拍，约 426g（含模块≈446g）；⌀63 PCD50 法兰；用于右手逐件与绿色单件翻转",11.5),
 ("4 吸盘：4×8.5=34N，4 件/拍，本体≈0.63kg / 含4模块≈0.71kg；150×30×14 长槽歧管 + 4 滑块；4杯共用1真空腔（同吸同放，无单杯压力反馈）",11.5),
],size=11.5,gap=3)

# 11 comparison table
s=slide(); header(s,"单吸盘 vs 4 吸盘对比（结构与产能）","每拍 4×；30 槽 Tray 取件 30 拍→8 批；代价=总高+气路/重量/共用真空风险",11)
table(s,0.55,1.55,12.25,5.05,["对比项","单吸盘 /space/ee（右）","4 吸盘 /space/ee4（左）","结论/风险"],[
 ["吸盘/每拍件数","1×VAS-15；1 件/拍","4×VAS-15；4 件/拍（一吸盘一模块）","4.0× 并行"],
 ["名义吸力","8.5 N","34 N（4×8.5，共用 OVEH-10）","4×；实际受密封/平面度影响"],
 ["嘴距/总高","嘴距 81.6；含模块总高 91.6 mm","总高 105.6 mm（+歧管14）","+14mm，需核对臂下探/干涉"],
 ["重量","约 426g；含模块≈446g","本体≈0.63kg；含4模块≈0.71kg","+0.2–0.28kg，核对负载/惯量"],
 ["间距","固定单点","26–40mm 可调；场景 clamp 24–40","兼容方盘 24.58 / Tray 37.58"],
 ["30 槽 Tray","30 拍（保守≈754.5s）","8 批 7×4+2（保守≈201.2s）","动作次数 4× 减少；左快 3.75×"],
 ["方盘 12 件","12 拍","3 批","左换盘更频繁，需 422 调度"],
 ["绿色翻面","右手单件翻转（29.40s/件）","当前仍单件内侧杯翻转；4件批未实现","绿色暂无 4×；需4工位翻转/缓冲"],
 ["真空/控制","单杯，无共用问题","4杯共用1腔，同吸同放；无单杯缺件检测","建议右臂评估 ee4；真机加阀+压力开关"],
],col_widths=[1.55,2.9,3.35,3.2],fs=10.2,header_fs=10.8)

# 12 scenario flow
s=slide(); header(s,"全流程场景：单色 30 槽 Tray（红→换盘/换 Tray→绿）","左手 4 吸盘、右手单吸盘并发；方盘空→VEH.5.422换盘；Tray满→上车/换车/下车；禁止混放",12)
pic(s,os.path.join(FIGV,"fig_scenario_flow_v11.png"),0.3,1.42,12.7,5.35)

# 13 nav
s=slide(); header(s,"VEH.5.422 物理世界导航与换盘调度","挂接 /space/tray/scene/nav（别名 /space/nav）；10/97 hook；move/swap/load_blue/unload_red",13)
pic(s,os.path.join(FIGV,"fig_nav_pan_v11.png"),0.25,1.42,8.0,5.2)
box(s,8.4,1.55,4.55,2.35,C_LIGHT,radius=True)
tx(s,8.55,1.66,4.3,0.38,"实测（场景，2026-12-18）",14,True,C_BLUE)
bullets(s,8.55,2.06,4.28,1.75,[
 ("三车位：station(1300,250)、fwd(1300,−900)、aft(1300,1650)；v=420mm/s",10.5),
 ("直行 1150mm/2.97s；绕行 4070mm/10.09s；aft→st 1400mm/3.68s",10.5),
 ("swap 8.65s；load_blue 2.16s；unload_red 2.32s；占用冲突拒绝",10.5),
],gap=2)
box(s,8.4,4.05,4.55,2.45,C_LIGHT,radius=True)
tx(s,8.55,4.16,4.3,0.38,"换盘规则（已实测飞运）",14,True,C_BLUE)
bullets(s,8.55,4.56,4.28,1.85,[
 ("空盘→三层架中层垛顶（+40mm/层，≤7层）；顶层取同色12件满盘→灰桌原盘位",10.5),
 ("红盘→YR/YL，绿盘→R/L；灰桌4盘位 GR_tab0/1、G_tab0/1",10.5),
 ("空盘1.1s / 满盘1.3s 设计动画；纯飞入飞出，不用机械臂、不做碰撞规划",10.5),
 ("统一调度：422 swap_pan 动作接入 /space/nav 为下一代码项（P2）",10.2),
],gap=2)

# 14 recipe / tray detail
s=slide(); header(s,"单色 30 槽 Tray 配方与换盘/上下车规则","Tray 3×10=30 槽；单只必须同色（30红 或 30绿），禁止混放",14)
table(s,0.55,1.55,7.15,4.9,["步骤","条件","动作/责任","口径"],[
 ["1 配方锁","批次开始/换盘后","522 写 red/green；校验 Tray 已有颜色","异色请求拒绝"],
 ["2 并发上料","配方就绪、盘有料、Tray 有空槽","R 单吸盘 1件/拍；L ee4 4件/拍（红直入）","右30拍 / 左8批"],
 ["3 换方盘","方盘计数=0","422：空盘→中层；顶层同色满盘→灰桌原盘位","每12件一换，2.4s估算"],
 ["4 满 Tray","单只=30且同色","422：load_blue→swap→unload_red（13.14s实测循环）","满盘下车、空盘上车"],
 ["5 切配方","满盘下车+空盘上车后","522 切 green；Tray 空才放行","禁止红绿混放"],
 ["6 绿环上料","配方 green","翻转0→180°/500ms；R单件 / L当前单件内侧杯","4件批翻转待实现"],
],col_widths=[0.85,1.55,2.7,1.35],fs=9.6,header_fs=10)
box(s,8.0,1.55,4.85,2.35,RGBColor(0xFF,0xF7,0xED),line=RGBColor(0xFD,0xBA,0x74),radius=True)
tx(s,8.15,1.67,4.55,0.38,"配方锁当前实现缺口",13.5,True,RGBColor(0x9A,0x34,0x12))
bullets(s,8.15,2.07,4.55,1.75,[
 ("场景已有 30 槽与红/绿分别上料；但“拒绝混放”的强制配方锁尚未接入 522/场景执行层。",10.3),
 ("NG 废料盘分支同样未接入；任何 NG 不得进良品 Tray。",10.3),
 ("列为 P2 代码接入与验收项，不在本版宣称已实现。",10.3),
],gap=2)
box(s,8.0,4.05,4.85,2.4,C_LIGHT,radius=True)
tx(s,8.15,4.16,4.55,0.38,"30 槽批次消耗",13.5,True,C_BLUE)
bullets(s,8.15,4.56,4.55,1.8,[
 ("每侧 30 件=2.5 只方盘：2 次中途换盘+1只余量盘",10.3),
 ("双 Tray 60 件=红/绿各30，对应 5 只方盘消耗",10.3),
 ("左手 8 批×4=32 容量，需按 30 上限截断末批（7×4+2）",10.3),
],gap=2)

# 15 model functions
s=slide(); header(s,"模型功能：视觉引导 / 规划 / 定位 / 导航 / 接口","上层给意图与条件，下层执行收口；仿真与真机分离，接口显式约束",15)
table(s,0.5,1.55,12.35,5.0,["功能","节点/接口","输入→输出","实测/约束"],[
 ["视觉引导","VEH.5.252 / /space/model/yolo","相机帧 → 2D/3D box、类别/置信度、槽位映射","19 box(R7/L11)、conf 0.861(仿真)；模型3016ms；每循环一次；待真实相机"],
 ["任务规划","VEH.5.261/267/435；/space/plan、/plan/ik","视觉槽位/放置→任务序列→流形安全通道→6轴关节轨迹","plan 3.9ms、IK 2036ms；每件只规划一次完整通道；关节限幅/角速度≤1.5rad/s"],
 ["定位","scene.json + URDF/TCP + 槽位映射","世界坐标 z=0；方盘12槽节距24.58；Tray30槽节距37.58","R(0,0,0)/L(0,500,0)；无真值不出位姿；真机tcp 50Hz；标定链 calib.json→zmax_params.py"],
 ["导航","VEH.5.422 / /space/nav","action(move/swap/load_blue/unload_red)+cart/target → 车位/车体/tray_children","三车位420mm/s；占用拒绝；实测直行2.97s/绕行10.09s/swap8.65s；真实AGV待验证"],
 ["接口/安全","8888 + 指令通道 + 8793授权","cmd.json 80ms 轮询、arm_state 250ms；seq/client/visible；超时/互斥","无鉴权仅LAN；real_send=False；真机需8793授权/急停/门/气压硬链"],
 ["翻转/放置","VEH.5.268 / 270；/space/skill/flip","0→180°/500ms；放置槽位","单件翻面29.40s保守；4件批翻转待实现；真机电流/抱闸/真空反馈待加"],
],col_widths=[1.0,2.15,3.55,5.3],fs=9.7,header_fs=10.2)

# 16 software & interface
s=slide(); header(s,"软件架构与接口约束","8888 单进程 HTTP + 轮询指令通道；状态空间 97 节点/记忆总线；仿真 real_send=False",16)
table(s,0.45,1.5,7.15,4.95,["服务/模块","职责与关键接口","约束"],[
 ["8888 space_server","静态页/API/指令通道/场景HMI视觉规划技能代理","无鉴权；仅LAN；禁公网映射"],
 ["VEH.5.522 Orchestrator","/space/skill/orchestrate：vision→red→green；limit/timeout","单实例；失败保留阶段；配方锁待接"],
 ["VEH.5.271 Exec","/space/skill/exec：joint/tcp/action","页面忙拒绝；joint同侧替换；real_send=False"],
 ["VEH.5.422 Nav","/space/nav、/space/tray/scene/nav：move/swap/load_blue/unload_red","页面80ms执行；占用拒绝；swap_pan待接"],
 ["场景/HMI","/space/tray/scene + /space/tray/hmi；cmd.json/cmd_ack/arm_state","client唯一+visible=true；seq单调；250ms状态"],
 ["视觉/规划/技能","/space/model/yolo；/space/plan；/plan/ik；/space/skill/flip","仿真源；标定/真相机待接"],
],col_widths=[1.55,3.6,2.0],fs=9.2,header_fs=9.8)
box(s,7.85,1.5,5.0,4.95,RGBColor(0x0F,0x17,0x2A),radius=True)
tx(s,8.02,1.62,4.65,0.35,"协议示例（节选）",12,True,RGBColor(0x7D,0xD3,0xFC,))
code_lines="""POST /space/nav {"action":"move","cart":"red","target":"aft"}
POST /space/nav {"action":"swap"}
POST /space/nav {"action":"load_blue"}
POST /space/nav {"action":"unload_red"}
POST /space/skill/orchestrate
  {"task":"auto","limit":1,"wait":true,"timeout":180}
GET /space/tray/scene/cmd.json?since=N&client=ID
POST /space/tray/scene/cmd_ack {"id":N,"status":"done","ok":true}
POST /space/skill/exec
  {"op":"joint","side":"R","q_deg":[...],"dur_ms":300}

/space/ee4?pitch=26|40
/space/camring?tilt=35&ringOD=200
/space/topcam?mode=dual"""
for i,line in enumerate(code_lines.split("\n")):
    tx(s,8.02,2.02+i*0.265,4.68,0.28,line,8.6,False,RGBColor(0xE2,0xE8,0xF0))
box(s,7.85,6.08,5.0,0.38,RGBColor(0x33,0x41,0x55),radius=True)
tx(s,7.98,6.12,4.75,0.3,"约束：mm/°；+X前；超时60–180s；每件只规划一次；禁瞬移/穿桌",8.7,False,RGBColor(0xE2,0xE8,0xF0),align=PP_ALIGN.CENTER)

# 17 UPH
s=slide(); header(s,"UPH 对比统计（实测口径 + 保守模型，非真机验收）","浏览器 rAF 影响墙钟：同时列 可见快速 / 保守节流 / 全量点击；模型假设见文档 9.4",17)
pic(s,os.path.join(FIGV,"fig_uph_compare_v11.png"),0.35,1.45,12.6,4.7)
box(s,0.5,6.22,12.3,0.82,RGBColor(0xFF,0xF7,0xED),line=RGBColor(0xFD,0xBA,0x74),radius=True)
tx(s,0.65,6.28,12.0,0.7,"关键：单/4=4×；左 ee4 30槽 8批，右单吸盘 30拍；双 Tray 60 件保守模型红 279.6 UPH、绿 240.0 UPH；左红环利用率 26.7%，瓶颈=右手单吸盘；右臂 ee4 红环外推 985.7 UPH 仅为设计外推，基线300未宣称达成。",10.2,False,RGBColor(0x9A,0x34,0x12))

# 18 L/R comparison
s=slide(); header(s,"左右手对比：左手 4× 产能被右手单吸盘限制","实物/场景实测 + 保守节拍模型；绿色当前左右均单件翻面",18)
table(s,0.55,1.55,12.2,4.15,["指标","右手（单吸盘）","左手（ee4 4吸盘）","结论"],[
 ["红环每拍","1 件（保守 25.15s/拍）","4 件（同拍 25.15s）","左手 4×"],
 ["红环单臂产能","143.1 件/时（保守）；535 快速","572.6 件/时（保守）；2140 快速","左手 4×"],
 ["30 槽 Tray","30 拍 ≈754.5s 保守","8 批 ≈201.2s 保守","左完成快 3.75×"],
 ["绿环每拍","1 件（29.40s 保守）","1 件（当前单件内侧杯翻转）","绿色左右同为1件；需4工位翻转"],
 ["双 Tray 60 红","30拍为主 ≈759.3s 含换盘","8批 ≈206s 后空闲","批拍由右手决定；左利用率 26.7%"],
 ["双 Tray 60 绿","30×29.4≈882s；含换盘/换车≈899.9s","当前同882s（单件）","绿批 240.0 UPH"],
 ["真空/重量","单杯天然；≈426g","4杯共用1腔；≈0.63/0.71kg","缺件/泄漏检测与负载评估"],
],col_widths=[1.25,3.55,3.55,3.85],fs=10.0,header_fs=10.5)
box(s,0.55,5.9,12.2,1.05,C_LIGHT,radius=True)
tx(s,0.72,6.0,11.9,0.88,"提升路径：① 右手也配 ee4（红环外推 985.7 UPH，需评估负载/真空/惯量）；② 绿色 4 工位翻转或翻转+缓冲（否则 240.0 < 300）；③ 视觉批处理/流水线降每批4.17s；④ 换盘/换 Tray 与上料并行；⑤ 真机连续30min验收（成功率≥99%）。",10.5,False,C_DARK)

# 19 validation
s=slide(); header(s,"验证与证据（2026-12-18 本机）","页面/接口/场景实测；真机 Thor/相机/安全/授权未接入",19)
box(s,0.5,1.55,6.15,4.85,C_LIGHT,radius=True)
tx(s,0.66,1.67,5.85,0.4,"已实测通过（仿真场景）",14,True,C_TEAL)
bullets(s,0.66,2.1,5.82,4.1,[
 ("状态空间：97 节点/251 连线/10 启用 hook（含 422/522/271）",11.2),
 ("VEH.5.422：直行 1150mm/2.97s；绕行 4070mm/10.09s；swap 8.65s；load 2.16s；unload 2.32s；冲突拒绝",11.2),
 ("换盘：空盘→中层(−295)、顶层同色满盘回灰桌；换盘后②/⑦上料正常",11.2),
 ("左手 ee4：3批×4=12件 + 右手12件，全量24件/285s；pitch 24.58→37.58；minClr 116.9mm",11.2),
 ("自动调度短批：7件/19.47s（可见）与 59.37s（保守）；ok=true",11.2),
 ("HMI：/space/tray/hmi?figure=1 七窗加载；ee/ee4/topcamdual/camring/arm 三视图截图已入方案",11.2),
 ("证据：evidence_v11.json、space_nav_selftest、ee4_selftest、swap_selftest、orchestrator_last.json、figures/v11",10.5),
],gap=3)
box(s,6.95,1.55,5.95,4.85,RGBColor(0xFF,0xF7,0xED),line=RGBColor(0xFD,0xBA,0x74),radius=True)
tx(s,7.12,1.67,5.65,0.4,"未验证 / 明确不宣称",14,True,RGBColor(0x9A,0x34,0x12))
bullets(s,7.12,2.1,5.62,4.1,[
 ("Thor 真机、伺服/翻转电流/抱闸/真空压力反馈、8793 授权/安全联锁",11.2),
 ("真实相机（顶视/环前后/腕部）、镜头/安装/外参/手眼、帧龄与低置信处置",11.2),
 ("真实 AGV/小车地图、激光/避障、安全认证",11.2),
 ("422 swap_pan 统一动作 + Tray 单色配方锁强制 + NG 废料盘分流（P2）",11.2),
 ("绿色 4 件批量翻转（当前单件 29.4s/件）",11.2),
 ("连续 30min ≥300 UPH、成功率 ≥99%、报警可追溯的产线验收",11.2),
 ("所有场景 real_send=False；不得把浏览器动画当真实执行",10.5),
],gap=3)

# 20 conclusion / plan
s=slide(); header(s,"结论与下一步计划","P0 本版已完成文档/页面/场景；P1–P3 为真机与产线达标闭环",20)
box(s,0.5,1.55,5.95,2.3,C_LIGHT,radius=True)
tx(s,0.66,1.67,5.65,0.38,"结论",14,True,C_BLUE)
bullets(s,0.66,2.07,5.62,1.7,[
 ("视觉方案/三视图/高度/前后/俯角调节/腕部相机/HMI 已齐全并入 Word+PPT",11.2),
 ("ee vs ee4 已量化：单拍4×、30槽30拍→8批；代价=+14mm/+0.2–0.28kg/共用真空",11.2),
 ("相机子系统 CAM-SUBSYS（topcam+camring 同立柱）与带腕部相机手臂三视图已重写进 PPT；camring 已入 /space/ 清单",11.2),
 ("VEH.5.422 车体导航与换盘飞运已实测；单色30槽流程/接口约束已定义",11.2),
],gap=2)
box(s,6.75,1.55,6.15,2.3,C_LIGHT,radius=True)
tx(s,6.91,1.67,5.85,0.38,"关键数字",14,True,C_BLUE)
bullets(s,6.91,2.07,5.82,1.7,[
 ("红环批保守 279.6 UPH（右单 30拍瓶颈；左利用率26.7%）",11.2),
 ("绿环批保守 240.0 UPH（单件翻转 29.4s/件）",11.2),
 ("右手也 ee4 红环外推 985.7 UPH（仅模型，非当前实现）",11.2),
],gap=2)
table(s,0.5,4.0,12.4,2.45,["阶段","工作","验收口径","前提"],[
 ["P1 真机底座","Thor 适配/真实相机与标定/安全联锁/8793授权","单轴/单件空跑，图像/标定误差/帧龄/审计","Thor手册、相机型号/安装、现场IO"],
 ["P2 调度闭环","422 swap_pan 接入；配方锁/禁止混放强制；真实小车地图/避障","swap_pan 经422成功；混放请求拒绝；低速真车验证","场景飞运已具备；安全评估"],
 ["P3 产线达标","绿色4件翻转工位；右臂ee4评估；视觉批处理；NG/OEE；连续30min","≥300 UPH、成功率≥99%、报警追溯；真机签收","不以仿真替代验收"],
],col_widths=[1.25,4.3,3.6,3.2],fs=9.6,header_fs=10.0)

prs.save(OUT)
print("saved",OUT,"slides",len(prs.slides))

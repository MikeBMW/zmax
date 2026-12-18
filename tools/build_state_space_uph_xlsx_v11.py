# -*- coding: utf-8 -*-
import json, os
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR=os.path.join(ROOT,"docs","6-开阳-工程落地","state_space_system_design_20261217")
E=json.load(open(os.path.join(OUTDIR,"evidence_v11.json"),encoding="utf-8"))
OUT=os.path.join(OUTDIR,"UPH_节拍与甘特图_V1.1_20261218.xlsx")
wb=Workbook(); FONT="Noto Sans CJK SC"
fill_h=PatternFill("solid",fgColor="1F4E79"); fill_r=PatternFill("solid",fgColor="DCFCE7"); fill_b=PatternFill("solid",fgColor="DBEAFE")
fill_o=PatternFill("solid",fgColor="FFEDD5"); fill_p=PatternFill("solid",fgColor="EDE9FE"); fill_g=PatternFill("solid",fgColor="F1F5F9")
thin=Side(style="thin",color="CBD5E1"); border=Border(left=thin,right=thin,top=thin,bottom=thin)

def style_header(ws,row,ncol,fill=fill_h,color="FFFFFF",size=10):
    for c in range(1,ncol+1):
        cell=ws.cell(row=row,column=c); cell.fill=fill; cell.font=Font(name=FONT,size=size,bold=True,color=color)
        cell.alignment=Alignment(horizontal="center",vertical="center",wrap_text=True); cell.border=border

def widths(ws,arr):
    for i,w in enumerate(arr,1): ws.column_dimensions[get_column_letter(i)].width=w

def write(title,headers,rows,ws,fs=10,widths_=None):
    ws.title=title; ws.append(headers); style_header(ws,1,len(headers))
    for row in rows:
        ws.append(row)
        for c in range(1,len(headers)+1):
            cell=ws.cell(row=ws.max_row,column=c); cell.font=Font(name=FONT,size=fs)
            cell.alignment=Alignment(vertical="center",wrap_text=True); cell.border=border
            if ws.max_row%2==0: cell.fill=fill_g
    ws.freeze_panes="A2"
    if widths_: widths(ws,widths_)

# Sheet 1 summary
m=E["measured_v11"]; u=E["uph_model_v11"]
rows=[
 ["V1.0 基线","双臂单吸盘 auto limit=1",m['baseline_v10']['total_s'],m['baseline_v10']['pieces'],round(m['baseline_v10']['total_s']/m['baseline_v10']['pieces'],3),round(m['baseline_v10']['uph'],1),"vision6.708+red22.347+green25.953；历史基线"],
 ["V1.1 可见快速","R 单吸盘 + L ee4；auto limit=1 run#2",m['quick_visible_run2']['total_s'],m['quick_visible_run2']['pieces'],round(m['quick_visible_run2']['total_s']/m['quick_visible_run2']['pieces'],2),round(m['quick_visible_run2']['uph_raw'],0),"vision4.17/red6.73/green8.57；7件短批冒烟，不作承诺"],
 ["V1.1 保守节流","R 单吸盘 + L ee4；auto limit=1",m['throttled_auto_ee4']['total_s'],m['throttled_auto_ee4']['pieces'],round(m['throttled_auto_ee4']['total_s']/m['throttled_auto_ee4']['pieces'],2),round(m['throttled_auto_ee4']['uph_raw'],1),"vision4.82/red25.15/green29.40；保守规划口径"],
 ["V1.1 全量点击","② 上料全量 R12+L12",m['red_full_click_ee4']['elapsed_s'],m['red_full_click_ee4']['pieces'],round(m['red_full_click_ee4']['elapsed_s']/m['red_full_click_ee4']['pieces'],2),round(m['red_full_click_ee4']['uph'],1),"左 ee4 3批×4；右单件12；minClr116.9mm"],
 ["单 Tray 30 红 左 ee4 单独","8批×25.15+2换盘×2.4",u['single_tray_30_red']['left_only_s'],30,round(u['single_tray_30_red']['left_only_s']/30,2),round(u['single_tray_30_red']['left_only_uph'],1),"保守模型"],
 ["单 Tray 30 红 右单单独","30拍×25.15+4.8",u['single_tray_30_red']['right_only_s'],30,round(u['single_tray_30_red']['right_only_s']/30,2),round(u['single_tray_30_red']['right_only_uph'],1),"保守模型"],
 ["双 Tray 60 红 并发","L4+R1；右手30拍为主",u['two_trays_60_red']['wall_s'],60,round(u['two_trays_60_red']['wall_s']/60,2),round(u['two_trays_60_red']['uph'],1),"左利用率26.7%；保守模型"],
 ["双 Tray 60 绿 当前","L/R均为单件翻转 29.4s/件",u['two_trays_60_green']['wall_s'],60,round(u['two_trays_60_green']['wall_s']/60,2),round(u['two_trays_60_green']['uph'],1),"保守模型；4件翻转待实现"],
 ["双臂 ee4 红环（外推）","设计外推，非当前实现",u['option_both_ee4_red']['wall_s'],60,round(u['option_both_ee4_red']['wall_s']/60,2),round(u['option_both_ee4_red']['uph'],1),"仅模型外推；需负载/真空/真机验证"],
]
ws=wb.active; write("实测与UPH汇总",["口径","配置/说明","总时长(s)","件数","单件(s)","UPH(件/时)","备注"],rows,ws,fs=9.5,widths_=[26,34,12,8,10,12,46])

# Sheet 2 single vs 4
rows=[
 ["吸盘数量","1×VAS-15 ⌀15×20","4×VAS-15 ⌀15×20","4×"],["每拍件数","1","4（一吸盘一模块）","4.0×"],
 ["名义吸力","8.5 N","34 N（共用1台OVEH-10）","4×（实际受密封影响）"],
 ["嘴距/总高","嘴距81.6；含模块总高91.6mm","总高105.6mm（+歧管14）","+14mm"],
 ["重量","约426g；含模块≈446g","本体≈0.63kg；含4模块≈0.71kg","+0.2–0.28kg"],
 ["间距","固定单点","26–40mm可调；场景clamp24–40","兼容方盘24.58/Tray37.58"],
 ["30槽Tray取件","30拍（保守≈754.5s）","8批 7×4+2（保守≈201.2s）","4×次数；左快3.75×"],
 ["12件方盘","12拍","3批","左换盘更频繁"],
 ["保守产能(25.15s/拍)","143.1件/时/臂","572.6件/时/臂","4×"],
 ["快速产能(6.73s/批)","535.0件/时/臂","2140.0件/时/臂","4×（短批冒烟）"],
 ["绿色翻面","单件翻转","当前单件内侧杯；4件批未实现","绿色无4×；需4工位翻转"],
 ["真空/控制","单杯","4杯共用1腔，同吸同放，无单杯压力反馈","缺件/泄漏风险"],
]
ws2=wb.create_sheet(); write("单吸盘vs4吸盘",["对比项","单吸盘 /space/ee（右）","4吸盘 /space/ee4（左）","结论/说明"],rows,ws2,fs=10,widths_=[24,44,48,34])

# Sheet 3 L/R
rows=[
 ["红环每拍","1件","4件","左手4×"],
 ["红环单臂产能(保守)","143.1件/时","572.6件/时","左手4×"],
 ["红环单臂产能(快速)","535.0件/时","2140.0件/时","左手4×"],
 ["绿环每拍(当前)","1件（29.40s/件）","1件（单件内侧杯翻转）","绿色左右同为1件"],
 ["30槽Tray","30拍≈754.5s","8批≈201.2s","左完成快3.75×"],
 ["双Tray60红(保守)","30拍为主≈759.3s含换盘","8批≈206.0s后空闲","左利用率26.7%"],
 ["双Tray60绿(保守)","30×29.4≈882s；含换盘/换车≈899.9s","当前同882s（单件）","绿批240.0 UPH"],
 ["真空/重量","单杯；≈426g","4杯共用1腔；≈0.63/0.71kg","缺件/泄漏/负载评估"],
 ["适用","右手单件精取/狭点","左手批量红环直入","互补；右手为瓶颈"],
]
ws3=wb.create_sheet(); write("左右手对比",["指标","右手(单吸盘)","左手(ee4)","结论"],rows,ws3,fs=10,widths_=[30,38,40,30])

# Sheet 4 assumptions
rows=[
 ["V1.0 基线","实测","55.007s/4件=261.8 UPH；双臂单吸盘；历史数据","仅对照"],
 ["保守节拍 红","实测(保守)","25.15s/拍；R1/L4；节流模式","规划基线"],
 ["保守节拍 绿","实测(保守)","29.40s/件；含翻转500ms","规划基线"],
 ["快速节拍","实测(可见)","红6.729s/拍、绿8.571s/拍；rAF可见；7件短批","仅冒烟，不作承诺"],
 ["Tray 槽数","规格","30槽（3×10）；同批单色，禁止混放","场景当前有30槽；配方锁代码待接"],
 ["Tray 容量","规格","双 Tray R/L 各30槽；同批同色 => 批60件","避免混色"],
 ["方盘","规格","12槽；每12件消耗1只；每侧30件需2.5盘=2次换盘+余量","换盘2.4s/次估算（由空1.1+满1.3近似）"],
 ["换盘实测","场景","空盘1.1s/满盘1.3s设计动画；中层+40mm/层≤7层","只飞入飞出"],
 ["上下车循环","实测","load_blue2.163+swap8.65+unload_red2.324=13.137s","每满 Tray 一次"],
 ["左手批量","实测/模型","ee4 红环 8批×25.15=201.2s；假设同拍时间25.15s","左利用率=201.2/759.3=26.5/26.7%"],
 ["右手单件","模型","30拍×25.15=754.5s+2换盘×2.4=759.3s","瓶颈"],
 ["红环批模型","模型","max(L206.0,R759.3)+13.137=772.4s；60件=>279.6 UPH","非真机验收"],
 ["绿环批模型","模型","882s+2×2.4+13.137=899.94s；60件=>240.0 UPH","非真机验收"],
 ["双臂 ee4 红环外推","外推","8批×25.15+4.8+13.137=219.14s=>985.7 UPH","仅设计外推，非当前实现"],
 ["安全/真机","边界","real_send=False；Thor/真实相机/安全联锁/真实小车未接入","不得宣称真机验收"],
]
ws4=wb.create_sheet(); write("模型假设",["项目","来源","数值/说明","备注"],rows,ws4,fs=9.5,widths_=[24,14,68,34])

# Gantt sheets
def gantt(wsname,total,tasks,title,bins=10):
    ws=wb.create_sheet(wsname); ws.title=wsname
    headers=["任务","类型","开始(s)","时长(s)","结束(s)"]+[f"{t}" for t in range(0,int(total)+bins,bins)]
    write(wsname,headers,rows_tasks:=[[t[0],t[1],round(t[2],2),round(t[3],2),round(t[2]+t[3],2)]+[""]*len(range(0,int(total)+bins,bins)) for t in tasks],ws,fs=9,widths_=[30,12,9,9,9]+[2.4]*len(range(0,int(total)+bins,bins)))
    # colors by type
    colmap={"左4吸盘":fill_r,"右单吸盘":fill_b,"换盘":fill_o,"上下车":fill_p}
    for r_idx,t in enumerate(tasks,2):
        start=t[2]; dur=t[3]; fill=colmap.get(t[1],fill_g)
        c0=6+int(start//bins); c1=6+int((start+dur)/bins)
        for c in range(c0,min(c1,len(headers)-1)+1):
            if 6<=c<len(headers): ws.cell(row=r_idx,column=c).fill=fill
        ws.cell(row=r_idx,column=1).alignment=Alignment(vertical="center")
    ws.freeze_panes="F2"
    # legend/notes
    lr=len(tasks)+4
    ws.cell(row=lr,column=1,value=title).font=Font(name=FONT,size=11,bold=True,color="1F4E79")
    notes=["横轴：时间(s)，每格10s；颜色：绿=左4吸盘，蓝=右单吸盘，橙=换盘，紫=上下车","保守模型，非真机验收；假设见“模型假设”表。"]
    for i,n in enumerate(notes): ws.cell(row=lr+1+i,column=1,value=n).font=Font(name=FONT,size=9)

# Red gantt: left batches 8x25.15 with pan swap 2.4 at ~189? more realistic left pan swap after 12 pieces (3 batches) at 3*25.15=75.45 for 2.4s, and after 24 pieces at 6*25.15=150.9 for 2.4s. Right 30 sequential picks 25.15; pan swaps at 12,24 picks: 12*25.15+2.4 etc.
tasks=[]
# left batches
lt=0.0
for b in range(8):
    dur=25.15 if b!=7 else 25.15 # 8 batches full (30 capacity truncate last 2); model uses 8 full
    tasks.append((f"L ee4 批{b+1}","左4吸盘",lt,dur)); lt+=dur
    if b in (2,5): tasks.append((f"L 换盘{1 if b==2 else 2}","换盘",lt,2.4)); lt+=2.4
# right picks
rt=0.0
for k in range(30):
    tasks.append((f"R 单吸盘 第{k+1}件","右单吸盘",rt,25.15)); rt+=25.15
    if k in (11,23): tasks.append((f"R 换盘{1 if k==11 else 2}","换盘",rt,2.4)); rt+=2.4
tasks.append(("满Tray 上车/换车/下车","上下车",max(lt,rt),13.137))
gantt("甘特图_红环批",790,tasks,"双 Tray 60 件红环保守模型甘特（总772.4s → 279.6 UPH）")
# Green gantt: R & L 30 pieces parallel each 29.4; pan swaps at piece12/24 each side; stream same. Represent each side sequential tasks but rows many; use left rows 30 and right 30 => 60 rows; okay. Could simplify aggregated? Gantt with 60 rows okay. plus swaps and cart.
tasks=[]
for side,typ in [("L ee4","左4吸盘"),("R 单吸盘","右单吸盘")]:
    tt=0.0
    for k in range(30):
        tasks.append((f"{side} 第{k+1}件翻转","左4吸盘" if side=="L ee4" else "右单吸盘",tt,29.4)); tt+=29.4
        if k in (11,23):
            tasks.append((f"{side} 换盘{1 if k==11 else 2}","换盘",tt,2.4)); tt+=2.4
tasks.append(("满Tray 上车/换车/下车","上下车",max(t[2]+t[3] for t in tasks),13.137))
gantt("甘特图_绿环批",920,tasks,"双 Tray 60 件绿环保守模型甘特（总899.9s → 240.0 UPH）")
wb.save(OUT); print("saved",OUT)

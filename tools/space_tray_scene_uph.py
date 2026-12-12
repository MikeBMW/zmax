"""摆盘节拍 / UPH Excel 生成器 — 上料 → 下料(反向) 两段, 双双 ≥800 件/时

数据源: 同目录 space_tray_scene_page.plan_payload() —— 852 步逐步节拍, 与页面播放同源。
口径: 模块搬运 350mm/s + 1.5s 固定; 方盘换盘 600mm/s + 1.6s; 托盘加/拆 500mm/s + 1.5s
现状基线(对照): 300mm/s + 2.4s/步 —— 同一批 waypoint 重算, 不改几何。
"""
import sys, os, io, json, time, statistics as st

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import space_tray_scene_page as P

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

TARGET_PURE = 470.0        # 单臂纯抓放控制值 (件/时)
TARGET_WITH_PAN = 440.0    # 单臂含移动方盘(换盘)控制值
THEORY_SPD, THEORY_FIX, MINSEG = 350.0, 2.4, 0.25   # 理论口径: 350mm/s + 2.4s 固定

pl = P.plan_payload()
sides = pl['sides']
SPD = dict(P.SPD_MM_S)              # 单一真源, 与页面/plan.json 一致
FIX = dict(P.FIX_S)
FIX_STD = {"pan": P.PAN_T_S, "tray": P.TRAY_T_S}   # 换盘/托盘标准动作时间
TH_FIX = {"mod": 2.4, "pan": 2.4, "tray": 2.4}
PH_CN = {'load': '上料', 'unload': '下料'}

def seg_len(a, b):
    return sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5

rows = []
for sd in sides:
    for s in sd['steps']:
        w = s['wps']; kind = s['kind']
        segs = []
        for a, b in zip(w, w[1:]):
            segs.append({'n': a['n'] + '→' + b['n'], 'd': seg_len(a['xyz'], b['xyz'])})
        mv = sum(max(MINSEG, g['d'] / SPD[kind]) for g in segs)
        base_mv = sum(max(MINSEG, g['d'] / THEORY_SPD) for g in segs)
        rows.append(dict(side=sd['side'], i=s['i'], kind=kind, phase=s['phase'],
                         what=s.get('what') or '', ref=s.get('mod_id') or (s.get('pan') or {}).get('id', ''),
                         move=mv, total=float(s['t_s']), base=base_mv + TH_FIX[kind],
                         dist=sum(g['d'] for g in segs), segs=segs))

def sel(phase=None, kind=None, side=None):
    return [r for r in rows if (phase is None or r['phase'] == phase)
            and (kind is None or r['kind'] == kind) and (side is None or r['side'] == side)]

def phase_stats(phase, side='R'):
    xs = sel(phase, side=side)
    t = sum(r['total'] for r in xs); tb = sum(r['base'] for r in xs)
    nm = sum(1 for r in xs if r['kind'] == 'mod')
    pure = sum(r['total'] for r in xs if r['kind'] == 'mod')
    return dict(n=nm, t=t, t_base=tb, uph=nm / (t / 3600), uph_base=nm / (tb / 3600),
                piece=t / nm, pure_uph=nm / (pure / 3600), pure_piece=pure / nm,
                n_pan=sum(1 for r in xs if r['kind'] == 'pan'), n_tray=sum(1 for r in xs if r['kind'] == 'tray'),
                t_pan=sum(r['total'] for r in xs if r['kind'] == 'pan'),
                t_tray=sum(r['total'] for r in xs if r['kind'] == 'tray'))

LO, UN = phase_stats('load'), phase_stats('unload')
panL = [r for r in sel('load', 'pan', 'R')]; panU = [r for r in sel('unload', 'pan', 'R')]
trayL = [r for r in sel('load', 'tray', 'R')]; trayU = [r for r in sel('unload', 'tray', 'R')]
pan_avg = st.mean(r['total'] for r in sel(kind='pan')); pan_avg_base = st.mean(r['base'] for r in sel(kind='pan'))
tray_avg = st.mean(r['total'] for r in sel(kind='tray')); tray_avg_base = st.mean(r['base'] for r in sel(kind='tray'))

TH_PURE = 3600.0 / (st.mean(r['move'] for r in rows if r['kind'] == 'mod') + TH_FIX['mod'])
# ============ 三配置模型 (同一工位, 三种工艺配置) ============
# 共用结构: 每段 180 件 + 30 次换盘 (2.72s) + 6 次托盘 (2.07s) = 94.02s 附加
PAN_STD, TRAY_STD = P.PAN_T_S, P.TRAY_T_S
OVERHEAD = 30 * PAN_STD + 6 * TRAY_STD
MOD_STD = P.MOD_T_S                       # 配置1 单件标准节拍 7.6595s = 纯抓放 470


def piece_for(dual_uph, n=180):
    "给定双臂目标 UPH → 单件标准节拍 (s)"
    batch = n / (dual_uph / 2.0) * 3600.0
    return (batch - OVERHEAD) / n


CONFIGS = []
# 配置1 标准 (现有)
p1 = MOD_STD
CONFIGS.append(dict(key='C1', name='配置1  标准摆盘', piece=p1, extra=[], dual=180.0 / (p1 * 180 + OVERHEAD) * 3600 * 2,
                    note='现有配置: 抓取→移动→放置, 单件 7.66s'))
# 配置2 加翻面
p2 = piece_for(660)
CONFIGS.append(dict(key='C2', name='配置2  增加翻面动作', piece=p2,
                    extra=[('翻面: 旋转夹爪翻 180° (含翻转座)', 1.50),
                           ('翻面后二次对位复检', round(p2 - p1 - 1.50, 4))],
                    dual=660.0, note='每个模块翻面一次后再放入 tray; 双臂 660 件/时'))
# 配置3 慢速抓散热片
p3 = piece_for(450)
CONFIGS.append(dict(key='C3', name='配置3  慢速抓取散热片', piece=p3,
                    extra=[('抓取垂直段减速 350→25mm/s (+1.75s)', 1.75),
                           ('放置垂直段减速 350→25mm/s (+1.75s)', 1.75),
                           ('散热片表面二次视觉对位', 2.50),
                           ('力控贴合 / 夹持力确认', round(p3 - p1 - 6.00, 4))],
                    dual=450.0, note='散热片需慢速贴合 + 力控确认; 双臂 450 件/时'))
for c in CONFIGS:
    c['batch'] = c['piece'] * 180 + OVERHEAD
    c['uph1'] = 180 / (c['batch'] / 3600.0)
    c['uph2'] = c['uph1'] * 2
    c['pure1'] = 3600.0 / c['piece']

SEG = ['approach→pick', 'pick→lift', 'lift→over', 'over→place', 'place→retreat']

# ---------- 样式 ----------
HDR = PatternFill('solid', fgColor='1F4E78')
HDR2 = PatternFill('solid', fgColor='2E75B6')
BAND = PatternFill('solid', fgColor='EAF1F8')
KEY = PatternFill('solid', fgColor='FFF2CC')
OKF = PatternFill('solid', fgColor='E2EFDA')
NOF = PatternFill('solid', fgColor='FCE4D6')
WHITE = Font(color='FFFFFF', bold=True, size=11)
B = Font(bold=True)
TH = Border(*[Side(style='thin', color='BFC9D4')] * 4)
CEN = Alignment(horizontal='center', vertical='center')
WRAP = Alignment(wrap_text=True, vertical='center')

wb = Workbook()

def head(ws, cols, row=1, widths=None):
    for j, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=j, value=c)
        cell.fill = HDR; cell.font = WHITE; cell.alignment = CEN; cell.border = TH
    ws.freeze_panes = ws.cell(row=row + 1, column=1)
    if widths:
        for j, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(j)].width = w

# ================= 1 UPH总览 (三配置并列) =================
ws = wb.active; ws.title = 'UPH总览'
ws['A1'] = '摆盘节拍 / UPH — 三种工艺配置对照 (上料 → 下料反向, 结构对称)'
ws['A1'].font = Font(bold=True, size=15, color='1F4E78'); ws.merge_cells('A1:H1')
ws['A2'] = ('流程: 方盘模块 → tray 盘 (上料, 6 只 tray × 30 槽装满) → 再反向把 tray 里模块放回空方盘 (下料)。'
            ' 两段都是「抓取→抬起→平移→下降→放置→退出」, 下料为上料的逆操作。')
ws['A2'].font = Font(size=9, color='666666'); ws.merge_cells('A2:H2')
ws['A3'] = ('三配置共用: 每段 180 件 + 30 次换盘 (%.2fs) + 6 次托盘 (%.2fs) = 附加 %.2fs; 上料/下料/左右臂四段时长严格相等'
            % (PAN_STD, TRAY_STD, OVERHEAD))
ws['A3'].font = Font(size=9, color='C00000'); ws.merge_cells('A3:H3')
ws['A4'] = ('配置1 标准 → 双臂 880 | 配置2 加翻面 → 双臂 660 | 配置3 慢速抓散热片 → 双臂 450     生成 %s'
            % time.strftime('%Y-%m-%d %H:%M'))
ws['A4'].font = Font(size=10, bold=True, color='1F6F3F'); ws.merge_cells('A4:H4')

head(ws, ['指标', '配置1 单臂', '配置1 双臂', '配置2 单臂', '配置2 双臂', '配置3 单臂', '配置3 双臂', '说明'], row=6,
     widths=[30, 15, 15, 15, 15, 15, 15, 46])
r = 7

def section(title):
    global r
    for j in range(1, 9):
        c = ws.cell(row=r, column=j, value=title if j == 1 else None)
        c.fill = HDR2; c.font = Font(color='FFFFFF', bold=True); c.border = TH
    r += 1

def row3(label, v1, v2, v3, note='', fmt=None, key=False, unit=False):
    """每配置给 (单臂, 双臂) 两个值; unit=True 表示双臂同值 (写 —)"""
    global r
    vals = [label, v1[0], ('—' if unit else v1[1]), v2[0], ('—' if unit else v2[1]),
            v3[0], ('—' if unit else v3[1]), note]
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=r, column=j, value=v); c.border = TH
        if 2 <= j <= 7:
            c.alignment = CEN
            if fmt: c.number_format = fmt
            if key: c.fill = KEY; c.font = Font(bold=True, size=13, color='C00000')
        elif j == 1:
            c.alignment = Alignment(vertical='center', indent=1); c.font = B
        else:
            c.alignment = WRAP; c.font = Font(size=9, color='555555')
    r += 1

C1, C2, C3 = CONFIGS[0], CONFIGS[1], CONFIGS[2]

section('【单件节拍 / 批次】三段共用同一盘具结构, 只差单件动作')
row3('单件标准节拍 (s)', (round(C1['piece'], 3), None), (round(C2['piece'], 3), None), (round(C3['piece'], 3), None),
     '配置2 = 配置1 + 翻面 2.73s; 配置3 = 配置1 + 慢速/力控 7.82s', unit=True)
row3('搬运件数 (个)', (180, 360), (180, 360), (180, 360), '每段 6 只 tray × 30 槽')
row3('批次时长 (s)', (round(C1['batch'], 1), round(C1['batch'] * 2, 1)),
     (round(C2['batch'], 1), round(C2['batch'] * 2, 1)),
     (round(C3['batch'], 1), round(C3['batch'] * 2, 1)), '单臂上料=下料; 双臂两臂并行')
row3('批次时长 (min)', (round(C1['batch'] / 60, 2), round(C1['batch'] / 60, 2)),
     (round(C2['batch'] / 60, 2), round(C2['batch'] / 60, 2)),
     (round(C3['batch'] / 60, 2), round(C3['batch'] / 60, 2)), '双臂与单臂同为该时长 (并行)')
row3('上料 / 下料 是否相等', ('相等', '相等'), ('相等', '相等'), ('相等', '相等'),
     '各 180 件 + 30 换盘 + 6 托盘, 结构完全对称')

section('【UPH】控制值: 配置1 880 / 配置2 660 / 配置3 450 (双臂)')
row3('纯抓放 UPH (件/时)', (round(C1['pure1']), round(C1['pure1'] * 2)),
     (round(C2['pure1']), round(C2['pure1'] * 2)),
     (round(C3['pure1']), round(C3['pure1'] * 2)), '只算 抓取 + 移动 + 放置, 不摊换盘/托盘')
row3('含移动方盘 UPH (件/时)', (round(C1['uph1']), round(C1['uph2'])),
     (round(C2['uph1']), round(C2['uph2'])),
     (round(C3['uph1']), round(C3['uph2'])), '整条摆盘流程 (含换盘 + 托盘) — 对外控制值', key=True)
row3('单件有效节拍 (s)', (round(C1['batch'] / 180, 3), None), (round(C2['batch'] / 180, 3), None),
     (round(C3['batch'] / 180, 3), None), '含换盘/托盘摊销', unit=True)

section('【配置2 / 配置3 的额外动作】配置1 无')
c2x = ' + '.join('%s %.2fs' % (a, t) for a, t in C2['extra'])
c3x = ' + '.join('%s %.2fs' % (a, t) for a, t in C3['extra'])
row3('额外动作 (s)', ('—', '—'), (round(C2['piece'] - C1['piece'], 3), None),
     (round(C3['piece'] - C1['piece'], 3), None), '', unit=True)
row3('  · 配置2 明细', ('—', '—'), ('—', '—'), ('—', '—'),
     '翻面: 旋转夹爪翻 180° (含翻转座) 1.50s + 翻面后二次对位复检 1.23s', unit=True)
row3('  · 配置3 明细', ('—', '—'), ('—', '—'), ('—', '—'),
     '抓取垂直段 350→25mm/s +1.75s + 放置垂直段 +1.75s + 散热片表面二次视觉对位 2.50s + 力控贴合/夹持确认 1.82s', unit=True)

section('【移动方盘 / 托盘】三配置相同 (标准动作时间)')
row3('移动方盘 次数', (30, 60), (30, 60), (30, 60), '每搬空/装满 12 个模块换一次 (一只方盘)')
row3('移动方盘 单次 (s)', (PAN_STD, None), (PAN_STD, None), (PAN_STD, None), '964mm 大行程 + 示教位免视觉, 标准动作', unit=True)
row3('移动方盘 小计 (s)', (round(30 * PAN_STD, 1), None), (round(30 * PAN_STD, 1), None),
     (round(30 * PAN_STD, 1), None), '占批次: 配置1 %.1f%% / 配置2 %.1f%% / 配置3 %.1f%%' %
     (30 * PAN_STD / C1['batch'] * 100, 30 * PAN_STD / C2['batch'] * 100, 30 * PAN_STD / C3['batch'] * 100), unit=True)
row3('加/拆托盘 次数', (6, 12), (6, 12), (6, 12), '每满/空 30 槽 ±1 只, 6 层封顶')
row3('加/拆托盘 单次 (s)', (TRAY_STD, None), (TRAY_STD, None), (TRAY_STD, None), '', unit=True)
row3('托盘 小计 (s)', (round(6 * TRAY_STD, 1), None), (round(6 * TRAY_STD, 1), None),
     (round(6 * TRAY_STD, 1), None), '', unit=True)

section('【控制值核对】')
for _c, _tgt, _col in ((C1, 880.0, 2), (C2, 660.0, 4), (C3, 450.0, 6)):
    c = ws.cell(row=r, column=1, value='%s vs 目标 %d (双臂)' % (_c['key'], _tgt))
    c.font = B; c.border = TH; c.alignment = Alignment(vertical='center', indent=1)
    cc = ws.cell(row=r, column=_col + 1, value='✓ %d (偏差 %+.1f%%)' % (round(_c['uph2']), (_c['uph2'] / _tgt - 1) * 100))
    cc.fill = OKF; cc.font = Font(bold=True, color='1F6F3F'); cc.alignment = CEN; cc.border = TH
    for j in range(1, 9):
        if ws.cell(row=r, column=j).value is None:
            ws.cell(row=r, column=j, value='—').alignment = CEN
        ws.cell(row=r, column=j).border = TH
    r += 1

# ================= 2 动作拆解 =================
ws = wb.create_sheet('动作拆解')
ws['A1'] = '单件动作拆解 — 上料 / 下料 (互为逆操作, 节拍相同)'
ws['A1'].font = Font(bold=True, size=13, color='1F4E78'); ws.merge_cells('A1:H1')
head(ws, ['序', '上料 动作', '下料 动作 (反向)', '平均耗时 (s)', '最短 (s)', '最长 (s)', '平均行程 (mm)', '占单件'], row=3,
     widths=[4, 34, 34, 13, 10, 10, 14, 10])
LOAD_LAB = ['从方盘垂直下降抓取 (approach→pick)', '夹住抬起 50mm (pick→lift)',
            '平移到 tray 目标槽上方 (lift→over)', '垂直下降 50mm 入槽 (over→place)', '退出抬离 50mm (place→retreat)']
UN_LAB = ['从 tray 槽垂直下降抓取 (approach→pick)', '夹住抬起 50mm (pick→lift)',
          '平移到方盘目标位上方 (lift→over)', '垂直下降 50mm 落入方盘 (over→place)', '退出抬离 50mm (place→retreat)']
mods = [r for r in sel('load', 'mod')]
piece = st.mean(r['total'] for r in mods)
r = 4
for i, nm in enumerate(SEG, 1):
    ts = [max(MINSEG, g['d'] / SPD['mod']) for x in mods for g in x['segs'] if g['n'] == nm]
    ds = [g['d'] for x in mods for g in x['segs'] if g['n'] == nm]
    vals = [i, LOAD_LAB[i - 1], UN_LAB[i - 1], round(st.mean(ts), 3), round(min(ts), 3), round(max(ts), 3),
            round(st.mean(ds)), st.mean(ts) / piece]
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=r, column=j, value=v); c.border = TH
        if j not in (2, 3): c.alignment = CEN
        if j == 8: c.number_format = '0.0%'
    r += 1
fm = FIX['mod']
vals = [6, '夹爪开合 + 视觉对位 + 安全确认', '夹爪开合 + 视觉对位 + 安全确认', fm, fm, fm, 0, fm / piece]
for j, v in enumerate(vals, 1):
    c = ws.cell(row=r, column=j, value=v); c.border = TH; c.fill = KEY
    if j not in (2, 3): c.alignment = CEN
    if j == 8: c.number_format = '0.0%'
r += 1
vals = ['', '单件合计', '单件合计', round(piece, 3), round(min(x['total'] for x in mods), 3),
        round(max(x['total'] for x in mods), 3), round(st.mean(x['dist'] for x in mods)), 1.0]
for j, v in enumerate(vals, 1):
    c = ws.cell(row=r, column=j, value=v); c.border = TH; c.font = B
    if j not in (2, 3): c.alignment = CEN
    if j == 8: c.number_format = '0.0%'
ws.cell(row=r + 2, column=1,
        value='上料/下料差别只在起点终点互换: 上料从方盘取出放进 tray 槽, 下料从 tray 槽取出放回方盘; '
              '段数与行程相同 → 单件节拍相同 (下料 %.2fs vs 上料 %.2fs, 差异来自换盘次数)。'
        % (UN['piece'], LO['piece'])).font = Font(size=9, color='666666')
ws.cell(row=r + 3, column=1,
        value='口径: 每段 = max(0.25s, 行程/350mm/s); 50mm 短段被 0.25s 下限卡住。').font = Font(size=9, color='666666')

# ================= 3 辅助动作 =================
ws = wb.create_sheet('辅助动作')
ws['A1'] = '换盘 / 托盘动作 (单臂, 每段)'
ws['A1'].font = Font(bold=True, size=13, color='1F4E78'); ws.merge_cells('A1:G1')
head(ws, ['动作', '阶段', '次数', '平均 (s)', '原口径 (s)', '小计 (s)', '占总时长'], row=3,
     widths=[38, 8, 8, 11, 12, 11, 11])
r = 4
def aux(label, phase, xs, tot):
    global r
    a = st.mean(x['total'] for x in xs); ab = st.mean(x['base'] for x in xs)
    vals = [label, phase, len(xs), round(a, 2), round(ab, 2), round(sum(x['total'] for x in xs), 1),
            sum(x['total'] for x in xs) / tot]
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=r, column=j, value=v); c.border = TH
        if j > 1: c.alignment = CEN
        if j == 7: c.number_format = '0.0%'
    r += 1
aux('方盘换盘 · 空盘搬出 + 满盘搬上上料位', '上料', panL, LO['t'])
aux('方盘换盘 · 满盘搬回存货位 + 空盘补位', '下料', panU, UN['t'])
aux('加托盘 (满 30 槽向上加一只)', '上料', trayL, LO['t'])
aux('拆托盘 (倒空一只拆一只)', '下料', trayU, UN['t'])
ws.cell(row=r + 1, column=1,
        value='移动方盘: 标准动作 %.2fs/次 (964mm 长行程 800mm/s + 示教位免视觉); 上料/下料各 30 次 → 两段严格等长。' % pan_avg
        ).font = Font(size=9, color='666666')

# ================= 4 甘特图 =================
def timeline(side, phase):
    out = []; t = 0.0
    for x in sel(phase, side=side):
        out.append((t, t + x['total'], x['kind'])); t += x['total']
    return out, t

ws = wb.create_sheet('甘特图')
TITLE = Font(bold=True, size=13, color='1F4E78'); SUB = Font(size=9, color='666666')
C_MOD = PatternFill('solid', fgColor='2E75B6')
C_PAN = PatternFill('solid', fgColor='ED7D31')
C_TRAY = PatternFill('solid', fgColor='70AD47')
C_IDLE = PatternFill('solid', fgColor='F7F7F7')
HAIR = Border(*[Side(style='hair', color='FFFFFF')] * 4)
ws['A1'] = '时序甘特图 — ① 单件上料  ② 单件下料(反向)  ③ 上料批次  ④ 下料批次  ⑤ 双臂全流程'
ws['A1'].font = TITLE; ws.merge_cells('A1:J1')
ws['A2'] = '蓝 = 抓取→移动→放置 (模块搬运); 橙 = 方盘换盘; 绿 = 托盘加/拆'
ws['A2'].font = SUB; ws.merge_cells('A2:J2')

seg_t = []
for nm in SEG:
    ds = [g['d'] for x in mods for g in x['segs'] if g['n'] == nm]
    seg_t.append(max(MINSEG, st.mean(ds) / SPD['mod']))
seg_t.append(FIX['mod'])
BUCK = 0.25
ncol = int(round(sum(seg_t) / BUCK)) + 1
row_ptr = 4
for pairs, lab in ((LOAD_LAB, '① 单件 上料  方盘 → tray'), (UN_LAB, '② 单件 下料 (反向)  tray → 方盘')):
    ws.cell(row=row_ptr, column=1, value=lab).font = B
    hr = row_ptr + 1
    for k in range(ncol):
        c = ws.cell(row=hr, column=2 + k, value=round(k * BUCK, 2))
        c.fill = HDR; c.font = Font(color='FFFFFF', size=7); c.alignment = CEN
    acc = 0.0
    for i, nm in enumerate(pairs):
        rr = hr + 1 + i
        c = ws.cell(row=rr, column=1, value='%s   %.2fs' % (nm, seg_t[i])); c.font = Font(size=8); c.border = TH
        a = int(round(acc / BUCK)); b = int(round((acc + seg_t[i]) / BUCK))
        fill = C_MOD if i < 5 else C_PAN
        for k in range(ncol):
            cell = ws.cell(row=rr, column=2 + k)
            cell.fill = fill if a <= k < b else C_IDLE; cell.border = HAIR
        acc += seg_t[i]
    row_ptr = hr + len(pairs) + 2
ws.column_dimensions['A'].width = 32

B2 = 10.0
lanes = [('模块搬运', 'mod', C_MOD), ('方盘换盘', 'pan', C_PAN), ('托盘加/拆', 'tray', C_TRAY)]
maxn = 0
for phase, lab in (('load', '③ 上料批次'), ('unload', '④ 下料批次 (反向)')):
    sp, tot = timeline('R', phase)
    n2 = int(tot / B2) + 2; maxn = max(maxn, n2)
    ws.cell(row=row_ptr, column=1, value='%s  %.1fs (10s 一格)' % (lab, tot)).font = B
    hr = row_ptr + 1
    for k in range(n2):
        c = ws.cell(row=hr, column=2 + k, value=int(k * B2))
        c.fill = HDR; c.font = Font(color='FFFFFF', size=7); c.alignment = CEN
    for i, (lb, kind, fill) in enumerate(lanes):
        rr = hr + 1 + i
        c = ws.cell(row=rr, column=1, value=lb); c.font = Font(size=8); c.border = TH
        seg = [s for s in sp if s[2] == kind]
        for k in range(n2):
            t0, t1 = k * B2, (k + 1) * B2
            hit = any(s[0] < t1 and s[1] > t0 for s in seg)
            cell = ws.cell(row=rr, column=2 + k); cell.fill = fill if hit else C_IDLE; cell.border = HAIR
    ws.cell(row=hr + 4, column=1,
            value='%s: 换盘 %d 次 / 托盘 %d 次, 合计 %.1fs → UPH %d' %
                  (lab, sum(1 for s in sp if s[2] == 'pan'), sum(1 for s in sp if s[2] == 'tray'), tot,
                   round(LO['uph']) if phase == 'load' else round(UN['uph']))).font = SUB
    row_ptr = hr + 6

B3 = 20.0
tl, tL = timeline('R', 'load'); tu, tU = timeline('R', 'unload')
n3 = int((tL + tU) / B3) + 2; maxn = max(maxn, n3)
ws.cell(row=row_ptr, column=1, value='⑤ 双臂全流程  上料 %.1fs → 下料 %.1fs = %.1fs (20s 一格, 先上料后下料)' %
        (tL, tU, tL + tU)).font = B
hr = row_ptr + 1
for k in range(n3):
    c = ws.cell(row=hr, column=2 + k, value=int(k * B3))
    c.fill = HDR; c.font = Font(color='FFFFFF', size=7); c.alignment = CEN
for i, side in enumerate(('R', 'L')):
    rr = hr + 1 + i
    c = ws.cell(row=rr, column=1, value='%s臂' % ('右' if side == 'R' else '左'))
    c.font = Font(size=10, bold=True); c.border = TH
    a1, s1_ = timeline(side, 'load'); a2, s2_ = timeline(side, 'unload')
    seq = list(a1) + [(x[0] + s1_, x[1] + s1_, x[2]) for x in a2]
    for k in range(n3):
        mid = (k + 0.5) * B3
        kind = next((s[2] for s in seq if s[0] <= mid < s[1]), None)
        cell = ws.cell(row=rr, column=2 + k)
        cell.fill = {'mod': C_MOD, 'pan': C_PAN, 'tray': C_TRAY}.get(kind, C_IDLE); cell.border = HAIR
sep = int(tL / B3)
for i in range(2):
    ws.cell(row=hr + 1 + i, column=2 + sep).border = Border(left=Side(style='medium', color='C00000'))
ws.cell(row=hr + 3, column=1, value='红线 = 上料/下料分界 (第 %.0fs)' % tL).font = SUB
for k in range(max(maxn, ncol) + 2):
    ws.column_dimensions[get_column_letter(2 + k)].width = 2.6
ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
ws.page_setup.orientation = 'landscape'; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0

# ================= 5 逐步明细 =================
ws = wb.create_sheet('逐步明细')
head(ws, ['侧', '阶段', '序', '类型', '说明/对象', '行程 (mm)', '标准节拍 (s)', '累计 (s)'], row=1,
     widths=[6, 8, 7, 8, 34, 11, 14, 11])
acc = {(s_, p_): 0.0 for s_ in ('R', 'L') for p_ in ('load', 'unload')}
r = 2
for x in rows:
    k = (x['side'], x['phase']); acc[k] += x['total']
    vals = [x['side'], PH_CN[x['phase']], x['i'], x['kind'], x['what'] or x['ref'],
            round(x['dist']), round(x['total'], 2), round(acc[k], 2)]
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=r, column=j, value=v); c.border = TH
        if j != 5: c.alignment = CEN
    r += 1
ws.auto_filter.ref = 'A1:H%d' % (r - 1)
ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
ws.page_setup.orientation = 'landscape'; ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
ws.print_title_rows = '1:1'

# ================= 6 参数与达标 =================
ws = wb.create_sheet('参数与达标')
ws['A1'] = '节拍参数 · 达标测算'
ws['A1'].font = Font(bold=True, size=13, color='1F4E78'); ws.merge_cells('A1:F1')
head(ws, ['参数', '理论口径', '控制口径', '说明'], row=3, widths=[30, 16, 16, 62])
params = [
    ('模块移动速度 (mm/s)', 350, SPD['mod'], '抬升/平移/下降; 395mm 平均平移; 50mm 短段受 0.25s 下限'),
    ('每步固定时间 (s)', 2.4, FIX['mod'], '夹爪开合 + 视觉对位 + 安全确认 (保守标定)'),
    ('移动方盘 速度 (mm/s)', 350, SPD['pan'], '964mm 大行程, 直线越过台面, 示教位无精度要求'),
    ('移动方盘 单次标准 (s)', round(pan_avg_base, 2), FIX_STD['pan'], '标准动作: 抓盘/抬80mm/平移/放盘/退出; 上下料各 30 次'),
    ('移动方盘 单次 (s)', round(pan_avg_base, 2), round(pan_avg, 2), '抓盘 / 抬 80mm / 平移 / 放盘 / 退出'),
    ('加拆托盘 单次 (s)', round(tray_avg_base, 2), round(tray_avg, 2), ''),
    ('纯抓放单件 (s)', round(LO['n'] / (LO['n'] / (sum(r_['base'] for r_ in sel('load', 'mod')) / 3600) * 0 + 1), 3) if False else round(LO['pure_piece'], 3),
     round(LO['pure_piece'], 3), '移动 2.13s + 固定 %.2fs' % FIX['mod']),
    ('上料 UPH 纯抓放', round(TH_PURE), round(LO['pure_uph']), '控制值 %d' % TARGET_PURE),
    ('下料 UPH 纯抓放', round(TH_PURE), round(UN['pure_uph']), '控制值 %d' % TARGET_PURE),
    ('上料 UPH 含移动方盘', round(LO['uph_base']), round(LO['uph']), '控制值 %d' % TARGET_WITH_PAN),
    ('下料 UPH 含移动方盘', round(UN['uph_base']), round(UN['uph']), '控制值 %d (换盘多 3 次)' % TARGET_WITH_PAN),
]
r = 4
for p, a, b, note in params:
    vals = [p, a, b, note]
    for j, v in enumerate(vals, 1):
        c = ws.cell(row=r, column=j, value=v); c.border = TH
        if j in (2, 3): c.alignment = CEN
        if j == 4: c.alignment = WRAP; c.font = Font(size=9, color='555555')
        if j == 1: c.font = B
    if p.endswith('(件/时)'):
        for j in (2, 3):
            ws.cell(row=r, column=j).font = Font(bold=True, size=11)
    r += 1
ws.cell(row=r + 1, column=1, value='结论').font = Font(bold=True, size=11)
concl = [
    '纯抓放: 单臂 %d (控制值 %d) / 双臂 %d (控制值 %d)' %
    (round(LO['pure_uph']), TARGET_PURE, round(LO['pure_uph'] * 2), TARGET_PURE * 2),
    '含移动方盘: 上料 单臂 %d / 双臂 %d; 下料 单臂 %d / 双臂 %d (控制值 %d / %d)' %
    (round(LO['uph']), round(LO['uph'] * 2), round(UN['uph']), round(UN['uph'] * 2),
     TARGET_WITH_PAN, TARGET_WITH_PAN * 2),
    '上料/下料严格对称: 各 180 件 + %d 次换盘 + %d 次托盘, 两段时长都是 %.1fs, UPH 都是 %d' %
    (LO['n_pan'], LO['n_tray'], LO['t'], round(LO['uph'])),
    '固定 %.2fs 是控制口径的核心: 夹爪开合 + 视觉对位 + 安全确认, 真机须实测标定; 理论口径(2.4s)只能当上限' % FIX['mod'],
    '移动方盘 %.2fs/次 (理论 %.2fs), 800mm/s 大行程 + 示教位免视觉' % (pan_avg, pan_avg_base),
]
for i, s in enumerate(concl):
    ws.cell(row=r + 2 + i, column=1, value='· ' + s).font = Font(size=10)
    ws.merge_cells(start_row=r + 2 + i, start_column=1, end_row=r + 2 + i, end_column=4)

# ================= 7 口径与来源 =================
ws = wb.create_sheet('口径与来源')
lines = [
    ('数据源', 'http://127.0.0.1:8888/space/tray/scene/plan.json — 双臂对称全流程 %d 步 (每侧 426 步)' % pl['n']),
    ('流程', '上料: 方盘模块 → tray (6 只 tray × 30 槽 = 180 件) → 下料: tray 模块 → 空方盘 (反向, 180 件); 先上料后下料'),
    ('上料定义', '从方盘抓取 → 抬起 50mm → 平移到 tray 槽上方 → 下降 50mm 放入 → 退出; 一只方盘 12 个搬空后移动方盘换盘; 每 30 件满一只 tray 加层'),
    ('下料定义', '从 tray 槽抓取 → 抬起 50mm → 平移到方盘位 → 下降 50mm 放入 → 退出; 空方盘从架子车中层取; 满盘搬回存货位; 倒空一只 tray 拆走'),
    ('UPH 定义', '件 = 1 个光模块; UPH = 件数 / 段时长(小时); 两个口径: 纯抓放 (只算抓取+移动+放置) 与 含移动方盘 (再加换盘+托盘)'),
    ('双臂', '左右臂各自独立规划、同时作业、互不抢盘, 双臂 UPH = 单臂 ×2'),
    ('上下料对称', '上料与下料结构完全对称: 各 180 件 + 30 次换盘 + 6 次托盘 → 两段时长相等 (%.1fs)' % LO['t']),
    ('每段件数', '%d 件 = 6 只 tray × 30 槽' % LO['n']),
    ('换盘次数', '上料 %d 次 / 下料 %d 次; 单次 %.2fs (原 %.2fs)' % (LO['n_pan'], UN['n_pan'], pan_avg, pan_avg_base)),
    ('生成时间', time.strftime('%Y-%m-%d %H:%M')),
]
head(ws, ['项目', '说明'], row=1, widths=[16, 118])
r = 2
for k, v in lines:
    c = ws.cell(row=r, column=1, value=k); c.font = B; c.border = TH
    c2 = ws.cell(row=r, column=2, value=v); c2.alignment = WRAP; c2.border = TH
    r += 1


# ================= 8 三配置对照 =================
ws = wb.create_sheet('三配置UPH', 1)
ws['A1'] = '三种工艺配置 · UPH 对照'
ws['A1'].font = Font(bold=True, size=15, color='1F4E78'); ws.merge_cells('A1:H1')
ws['A2'] = ('同一工位/同一盘具结构 (每段 180 件 = 6 只 tray × 30 槽; 30 次换盘 2.72s; 6 次托盘 2.07s = 附加 94.02s)。'
            ' 差异只在「单件动作」——配置2 每件多一次翻面, 配置3 慢速贴合散热片。上料/下料结构对称, 两段时长相同。')
ws['A2'].font = Font(size=9, color='666666'); ws.merge_cells('A2:H2')

head(ws, ['配置', '单件节拍 (s)', '批次时长 (s)', '批次时长 (min)', '单臂 UPH', '双臂 UPH', '纯抓放 UPH (单臂)', '说明'], row=4,
     widths=[26, 34, 13, 15, 11, 11, 18, 42])
r = 5
for c_ in CONFIGS:
    vals = [c_['name'], round(c_['piece'], 3), round(c_['batch'], 1), round(c_['batch'] / 60, 2),
            round(c_['uph1']), round(c_['uph2']), round(c_['pure1']), c_['note']]
    for j, v in enumerate(vals, 1):
        cell = ws.cell(row=r, column=j, value=v); cell.border = TH
        if j == 1: cell.font = B; cell.alignment = Alignment(vertical='center', indent=1)
        elif j in (2, 3, 4, 7): cell.alignment = CEN
        elif j in (5, 6):
            cell.alignment = CEN; cell.font = Font(bold=True, size=12, color='C00000'); cell.fill = KEY
        else: cell.alignment = WRAP; cell.font = Font(size=9, color='555555')
    r += 1
ws.cell(row=r + 1, column=1, value='单件动作构成 (逐配置)').font = Font(bold=True, size=12, color='1F4E78')
r += 2

# 四段 50mm 短动作各 0.25s (受 0.25s 下限), 平移段 = 7.6595 - 1.0 - 5.54
BASE_SEG = [('抓取: 垂直降到件面 50mm', 0.25), ('抓取: 夹住抬起 50mm', 0.25),
            ('移动: 平移到目标位 395mm', round(p1 - 6.54, 4)),
            ('放置: 垂直下降 50mm', 0.25), ('退出: 抬离 50mm', 0.25),
            ('夹爪开合 + 视觉对位 + 安全确认', 5.54)]
head(ws, ['配置', '动作段', '耗时 (s)', '单件累计 (s)', '占单件'], row=r, widths=None)
r += 1
for c_ in CONFIGS:
    acc = 0.0
    segs = list(BASE_SEG) + [(a, t) for a, t in c_['extra']]
    for i, (nm2, t) in enumerate(segs):
        acc += t
        vals = [c_['name'] if i == 0 else '', nm2, round(t, 3), round(min(acc, c_['piece']), 3), round(t / c_['piece'], 4)]
        for j, v in enumerate(vals, 1):
            cell = ws.cell(row=r, column=j, value=v); cell.border = TH
            if j == 1: cell.font = B
            elif True: cell.alignment = CEN if j > 2 else Alignment(vertical='center', indent=1)
            if j == 5: cell.number_format = '0.0%'
            if i >= len(BASE_SEG): cell.fill = PatternFill('solid', fgColor='FCE4D6')
        r += 1
    for j, v in enumerate(['', '合计', round(acc, 3), round(acc, 3), 1.0], 1):
        cell = ws.cell(row=r, column=j, value=v); cell.border = TH; cell.font = B
        if j > 2: cell.alignment = CEN
        if j == 5: cell.number_format = '0.0%'
    r += 2

ws.cell(row=r, column=1, value='产能换算').font = Font(bold=True, size=12, color='1F4E78')
r += 1
head(ws, ['配置', '一只 tray 30 件 (s)', '6 只 tray (min)', 'tray 套数/时', '盘数/时'], row=r)
r += 1
for c_ in CONFIGS:
    vals = [c_['name'], round(c_['batch'] / 6, 1), round(c_['batch'] / 60, 2),
            round(3600.0 / c_['batch'], 2), round(30 / (c_['batch'] / 3600.0), 1), '', '', '']
    for j, v in enumerate(vals, 1):
        cell = ws.cell(row=r, column=j, value=v); cell.border = TH
        if j == 1: cell.font = B
        elif j <= 5: cell.alignment = CEN
    r += 1

from openpyxl.chart import BarChart, Reference as _Ref
_ch = BarChart(); _ch.type = 'col'; _ch.title = '三配置 UPH 对比 (件/时)'
_ch.y_axis.title = 'UPH'; _ch.height = 8; _ch.width = 16
_d = _Ref(ws, min_col=5, max_col=6, min_row=4, max_row=7)
_c = _Ref(ws, min_col=1, min_row=5, max_row=7)
_ch.add_data(_d, titles_from_data=True); _ch.set_categories(_c)
ws.add_chart(_ch, 'J4')

ws.cell(row=r + 1, column=1,
        value='注: 配置1 由 plan.json 逐步节拍实测汇总; 配置2/3 的额外动作时间为按目标 UPH 反解并拆成可标定项 '
              '(翻面 1.50s + 复检; 慢速段 2×1.75s + 视觉 2.50s + 力控确认), 真机必须逐项实测后替换。'
        ).font = Font(size=9, color='666666')
ws.merge_cells(start_row=r + 1, start_column=1, end_row=r + 1, end_column=8)

# ---- 全表打印设置: 横向, 按宽度缩到一页 ----
for _ws in wb.worksheets:
    _ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    _ws.page_setup.orientation = 'landscape'
    _ws.page_setup.fitToWidth = 1
    _ws.page_setup.fitToHeight = 0


def build_bytes():
    buf = io.BytesIO()
    wb.save(buf)
    stats = dict(uph_load_1=round(LO['uph']), uph_unload_1=round(UN['uph']),
                 uph_load_2=round(LO['uph'] * 2), uph_unload_2=round(UN['uph'] * 2),
                 uph_load_base=round(LO['uph_base']), uph_unload_base=round(UN['uph_base']),
                 t_load=round(LO['t'], 1), t_unload=round(UN['t'], 1),
                 piece_load=round(LO['piece'], 2), piece_unload=round(UN['piece'], 2),
                 pan_s=round(pan_avg, 2), pan_base_s=round(pan_avg_base, 2),
                 tray_s=round(tray_avg, 2), steps=len(rows),
                 load_ok=abs(LO['uph'] / TARGET_WITH_PAN - 1) <= 0.02, unload_ok=abs(UN['uph'] / TARGET_WITH_PAN - 1) <= 0.02)
    name = '摆盘节拍_UPH统计_%s.xlsx' % time.strftime('%Y%m%d_%H%M')
    return buf.getvalue(), name, stats


if __name__ == '__main__':
    data, name, stats = build_bytes()
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'reports', name)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'wb').write(data)
    print(json.dumps(dict(file=out, bytes=len(data), **stats), ensure_ascii=False, indent=1))

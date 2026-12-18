# 节拍台账 Excel 的具体做法（openpyxl）

配套 SKILL.md §4/§5/§6。目标：一个 7 表工作簿，任何汇总数都能回到逐步明细复算一遍。

## 1. 先把逐步时长算成 rows

```python
SPEED, FIXED, MINSEG = 300.0, 2.4, 0.25

def segt(a, b):
    d = sum((a[i] - b[i]) ** 2 for i in range(3)) ** 0.5
    return max(MINSEG, d / SPEED), d

rows = []
for sd in plan['sides']:                      # sides: [{'side':'R','steps':[...]}, ...]
    for s in sd['steps']:
        w = s['wps']; mv = 0.0; dist = 0.0; segs = []
        for a, b in zip(w, w[1:]):
            t, d = segt(a['xyz'], b['xyz']); mv += t; dist += d
            segs.append({'n': a['n'] + '→' + b['n'], 't': t, 'd': d})
        rows.append(dict(side=sd['side'], i=s['i'], kind=s['kind'], phase=s['phase'],
                         move=mv, fixed=FIXED, total=mv + FIXED, dist=dist, segs=segs))
```

`kind` 取 `mod`(工件) / `pan`(换盘) / `tray`(加拆托盘)；`phase` 取 `load` / `unload`。聚合时**永远按 side 分组再取均值**，跨 side 的 sum 只能用于"双臂合计"那一列。

## 2. 甘特网格（核心循环）

```python
BUCK = 0.25                     # 单件区块格宽, 秒
ncol = int(round(total_s / BUCK))
for k in range(ncol):           # 行头: 时间刻度
    c = ws.cell(row=r0, column=2 + k, value=round(k * BUCK, 2))
    c.fill = HDR; c.font = Font(color='FFFFFF', size=7); c.alignment = CEN

for i, (label, t0, dur) in enumerate(tasks):
    rr = r0 + 1 + i
    ws.cell(row=rr, column=1, value='%s  %.2fs' % (label, dur))     # 行标签带时长
    a = int(t0 / BUCK); b = max(int(round((t0 + dur) / BUCK)), a + 1)
    for k in range(ncol):
        cell = ws.cell(row=rr, column=2 + k)
        cell.fill = FILL if a <= k < b else IDLE
        cell.border = HAIR                                     # 白 hair 网格更像甘特
```

- `b` 要 `max(..., a+1)`，否则 <1 格的短任务涂不上色，看着像没排。
- 泳道区块（按类别分行）判命中用区间重叠：`any(s0 < t1 and s1 > t0 for s0, s1 in seg)`。
- 逐件区块行数 = 该 tray 的件数 + 期间换盘步，顺序按真实时间插入（换盘行用浅橙底突出）。
- 列宽 2.6~3.2，`freeze_panes` 设在时间轴右侧第一格（如 `'B6'`）。

配色（一面色贯穿全簿）：工件 `2E75B6`、换盘 `ED7D31`、托盘 `70AD47`、空闲 `F7F7F7`。

## 3. 单件区块的原生时序条（可选，仅 6 行时用）

堆叠条形图 + 隐形起点是唯一可用的图表甘特：

```python
ch = BarChart(); ch.type = 'bar'; ch.grouping = 'stacked'; ch.overlap = 100
ch.add_data(start_ref); ch.add_data(dur_ref)      # 两个辅助列: 起点 s / 时长 s
ch.set_categories(cat_ref)
ch.series[0].graphicalProperties.noFill = True     # 起点隐形
ch.series[0].graphicalProperties.line.noFill = True
ch.series[1].graphicalProperties.solidFill = '2E75B6'
```

只在任务数 <10 时用；上到几十行就换网格，否则条与条重叠、图例误导。

## 4. 打印与冻结

```python
from openpyxl.worksheet.properties import PageSetupProperties
ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
ws.page_setup.orientation = 'landscape'
ws.page_setup.fitToWidth = 1; ws.page_setup.fitToHeight = 0
ws.print_title_rows = '1:1'          # 明细表每页重复表头
```

不加这几行，850 行明细 + 200 列甘特会打成 40 页。

## 5. 验收（三步，都要真跑）

```bash
python3 -c "import openpyxl" || python3 -m pip install openpyxl
python3 make_xlsx.py                      # 打印 sheets / 关键 UPH / 明细行数
python3 - <<'PY'                          # 回读: 表名、行数、着色格数
import openpyxl
wb = openpyxl.load_workbook(path)
ws = wb['甘特图']; print(ws.max_row, ws.max_column)
PY
soffice --headless --convert-to pdf --outdir /tmp/v "<xlsx>"
pdftoppm -f <页> -l <页> -r 100 -png /tmp/v/*.pdf /tmp/v/g
```

回读断言建议：`逐步明细` 行数 = 步数 + 1；甘特区块标题齐四个（①单件 ②全流程 ③逐件 ④双臂）；着色格计数非零（蓝/橙/绿各 >0）。截图确认"阶梯形状"（每件比上一件右移一格）出来，才说明时间轴真按累计时间排。

## 5b. openpyxl 多表版式验收（转 PDF 才能发现）

- 每张表先设打印：`fitToPage=True`；总览 `fitToWidth=1, fitToHeight=1`（确保单页），明细/甘特 `fitToHeight=0`。
- `soffice --headless --convert-to pdf` 后用 `pdfinfo | grep Pages` 对每张表的预期页数；不对就是某表溢出或合并区撑高。
- 生成后两层验收：① `zipfile`/`openpyxl` 回读表名、关键数值、关键单元格；② `pdftoppm -png` 逐页视觉检查 `Err:501`、`#NAME?`、截断、表头换行、合并格压字。
- 长说明列别只靠列宽：合并说明区设 `wrap_text=True` + 足够行高；汇总表缺列（如产出/阶段单件）要在生成器里补显式列，不靠读者猜。

## 6. 交付路由（挂在已有 web 服务上）

```python
if p.startswith('/space/reports/'):
    import os, urllib.parse
    name = urllib.parse.unquote(p[len('/space/reports/'):])
    base = os.path.join(root, 'reports')
    full = os.path.realpath(os.path.join(base, name))
    if not full.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(full):
        return 404
    mime = {'.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            '.csv': 'text/csv; charset=utf-8', '.pdf': 'application/pdf'}.get(ext)
    if not mime: return 403
    # Content-Disposition: attachment; filename=...
```

发链接前必须 `curl -o /tmp/x.xlsx <url>` 再 `openpyxl.load_workbook` 读一遍 —— 路由 200 不等于文件可打开。

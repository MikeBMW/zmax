# 深色技术说明册 kit（13.333×7.5 in，Microsoft YaHei）

无客户端模板、要出一本讲方案/算法/实测的内部技术说明册时，直接用这一套。
成品参考：`~/zmax/reports/INTACT-Frenet_管道标架技术说明_*.pptx`，生成器 `~/zmax/tools/build_frenet_deck.py`。

## 1. palette（直接拷）

```python
BG=RGBColor(0x0b,0x11,0x18);     PANEL=RGBColor(0x12,0x1a,0x24);  PANEL2=RGBColor(0x16,0x21,0x2d)
WHITE=RGBColor(0xe8,0xf1,0xf8);  MUTED=RGBColor(0x93,0xa6,0xb8);  DIM=RGBColor(0x6b,0x7f,0x93)
CYAN=RGBColor(0x22,0xd3,0xee);   GREEN=RGBColor(0x34,0xd3,0x99);  PURPLE=RGBColor(0xa7,0x8b,0xfa)
PINK=RGBColor(0xf4,0x72,0xb6);   AMBER=RGBColor(0xfb,0xbf,0x24);  RED=RGBColor(0xf8,0x71,0x71)
LINE=RGBColor(0x2a,0x3a,0x4d);   FONT='Microsoft YaHei'
HEAD_FILL=RGBColor(0x15,0x2a,0x3a); ALT_FILL=RGBColor(0x10,0x18,0x22); CODE_BG=RGBColor(0x0d,0x15,0x1e)
```

语义：CYAN=结构/接口，GREEN=已达成/正确做法，AMBER=注意，PINK/RED=坑/未达成，PURPLE=数据/对照，DIM=页脚。
同一个概念不换色 —— 用户靠色读“这是结论还是缺陷”。

## 2. helper 集（照抄，别重写）

```python
prs = Presentation(); prs.slide_width=Inches(13.333); prs.slide_height=Inches(7.5); BLANK=prs.slide_layouts[6]

def set_bg(slide, color=BG):  f=slide.background.fill; f.solid(); f.fore_color.rgb=color

def tb(slide, text, left, top, width, height, size=15, color=WHITE, bold=False,
       align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.06): ...   # 逐行成段，四边 margin 0

def rect(slide, left, top, width, height, fill=PANEL, line=LINE, rounded=True):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE, ...)
    shp.adjustments[0]=0.08; shp.fill.solid(); shp.fill.fore_color.rgb=fill
    shp.line.color.rgb=line; shp.line.width=Pt(1); shp.shadow.inherit=False

def pill(slide, text, left, top, width, color=CYAN, size=11): ...   # 0.34in 高小胶囊（封面 chips / 状态条）

def header(slide, kicker, title, sub='', idx=None):
    # 左侧 0.07×0.62 in CYAN 竖条 @ (0.52,0.42)；kicker 11pt CYAN 粗；title 26pt 粗 @0.60；
    # sub 12.5pt MUTED @1.16；1.53 处 12.3in 细线；右下页码 10pt DIM；左下页脚 9pt DIM
def bullets(slide, items, left, top, width, height, size=13.5, ...): ...   # '▸ ' 前缀，子串 MUTED size-3.2
def add_table(slide, rows, left, top, width, height, col_widths=None,
              font_size=10.5, header_size=10.5, row_h=0.34): ...        # 表头 HEAD_FILL+CYAN，隔行 ALT_FILL
def arrow(slide, x1,y1,x2,y2, color=CYAN, width=1.8): ...              # add_connector(1,...)+end_arrowhead
def flowbox(slide, x, y, w, h, title, sub, accent=CYAN, tsize=12.5, ssize=9.5): ...  # 左侧 0.06in 色条 + 标题 + 副行
def code_block(slide, lines, left, top, width, height, size=11.5): ...  # CODE_BG 底 + Consolas，行距 1.12
```

要点：所有 helper 都**显式传 left/top**（不设默认居中），否则两栏会叠在一起。

## 3. 十页骨架（方案/算法技术说明册，实测一轮就过）

| 页 | 内容 | 版式 |
|---|---|---|
| 01 | 封面 | 大标题(42pt) + 一句话副标(CYAN 19pt) + 边界声明 + 5 个 chips(容差/限幅/样本量) + 入口文件行 + 日期口径行 |
| 02 | 为什么这么做（问题页） | 左：对照表（本领域 vs 类比）；右：3 条 bullets + 一张数值卡（带 code_block 算例） |
| 03 | 核心模块/接口 | 表（接口｜作用｜**实测判据**）+ 两张坑卡（为什么不用 X / 必踩坑） |
| 04 | 数据管线 | 5 个 flowbox + 箭头（①②③④⑤）+ 字段表（字段｜维度｜内容｜口径要点）+ 底部 code_block（防泄漏代码） |
| 05 | 模型结构 | 5 个 flowbox 链 + 两张卡（JEPA 侧 / 正则侧）+ 超参表 |
| 06 | 损失/公式 | code_block 9 行 + 两张卡（为什么这么设 / 分区抑制） |
| 07 | 评估口径 | 5 条 bullets（切分/基线/指标/一致率/反标准化）+ 两张 code 卡（协议 / 环境） |
| 08 | 实测结果 | 4 行基线对照表 + 三张卡（已达成的 / 未达成的如实写 / 原因与结论）+ 一行脚注（口径与红线） |
| 09 | 缺口与下一步 | 4 行表（#｜缺口｜现状实测｜下一步）+ 底部卡（与既有体系的关系） |
| 10 | 复现 | 文件表 + 命令 code_block |

## 4. 数字自验配方（写进 deck 前必跑）

```python
# 判据页/接口表里每个数字都来自一次真跑，不是记忆
F = np.stack([cf.T, cf.N, cf.B], -1)
print('orth %.2e' % np.abs(F.transpose(0,2,1) @ F - np.eye(3)).max())       # 4.58e-16
s_hint = 0.0; pe=[]; rerr=[]
for i in range(len(P)):
    r = cf.project(P[i], R[i], s_hint=(s_hint if i else None)); s_hint = r['s']   # 返回 dict!
    p2, R2 = cf.to_pose(r['s'], r['d_T'], r['d_N'], r['d_B'], r['omega'])
    pe.append(np.linalg.norm(p2 - P[i])); rerr.append(np.degrees(np.linalg.norm(so3_log(R2.T @ R[i]))))
print('roundtrip pos %.4f mm rot %.6f deg' % (max(pe), max(rerr)))          # 0.0000 / 1e-6
print('clip', cf.clip_step(5., 0., 0.))                                     # (2.0, 0.0, 0.0) 三元组
t = np.array([f['t'] for f in frames]); print('dt median', np.median(np.diff(t)))  # 帧率按此现算
```

- 帧率/时长**不要**抄 json 的 `src` 字符串（自述 30 Hz 实测 14.7 Hz）。
- 5 折均值从 `reports/*_5fold_summary.json` 读；逐折细节（`dir_consistency`、`latent_std`、`train/val`）从各折 json 现算。
- 接口签名先 `read_file` 再写表；返回 dict 的投影函数写成元组解包会 `ValueError` 当场炸，但写错进 pptx 没人报错。

## 5. 渲染复检（改完只重出改动页）

```bash
soffice --headless --convert-to pdf d.pptx        # 240s 超时给够
pdftoppm -png -r 70 -f 9 -l 10 d.pdf p            # 只出改动页
```

撞车（overlap）的典型形态与改法：
- 表格长文本折行 → 整表变高撞底卡：`font_size` 10.2→9.8/10.0、`row_h` 0.44→0.36/0.38，卡 y 再下移 0.1~0.2in。
- code_block 与表格相撞：表压到 0.38 并下移 code 块（>= 表底 + 0.3in），或删一行注释。
- 底部卡片文字溢出框：`size` 11.5→11.0、`spacing` 1.25→1.2，或缩文案（缩字优于加高，加高会撞页脚）。
- 页脚在 y=7.0，正文块底必须 ≤6.9；最后一页往往要留出复检余量。

## 6. 交付与入库

- 成品写 `~/zmax/reports/<主题>_<日期>.pptx`（`reports/` 常被 gitignore ⇒ 不入库）。
- 生成器 `cp reports/ppt_assets/build_*.py tools/build_<主题>_deck.py` 再 `git add` 提交（只提脚本，不提 pptx）。
- 回复里给 `MEDIA:<绝对路径>` + 页序一句话 + 已核的数字；不要贴全文文案。

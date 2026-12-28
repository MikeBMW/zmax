# 线上页面 → 技术 PPT + Word 同源交付

适用：用户给一组线上页面（`/space/label`、`/space/structure/tray`、`/space/state-space`、模型页、场景页），要求按这些页面写专业 PPT + Word，并强调「具身模型与自动化算法解耦」。目标是页面截图、页面数据、落盘实测三处同源，PPT 可编辑、Word 可复核。

## 1. 先取数据真源，不凭记忆写

```python
import urllib.request, re, json
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost 绕过代理
h = op.open('http://127.0.0.1:8888/space/structure/tray', timeout=15).read().decode('utf-8','ignore')
i = h.find('let DATA=') + len('let DATA=')
d, _ = json.JSONDecoder().raw_decode(h[i:])   # 抽出 labels / functions / services / flows
```

- `label` 页面：`items` 里 `id/name/desc`，对外名称与定义逐字用；内部 `FN-* / SVC-*` 只在工程追踪表出现，不写进对外协议。
- `structure/tray`：`summary` 给条数（如 process/function/service），`services` 逐条给 `svc_id/name/svc_type_label/endpoint`；`functions` 逐条读 `status`，不要用 `startswith('已实现')` 粗暴分类。状态分三层写：**可验（含仿真/接口边界）/ 部分实现 / 未完整或未实现**，分类加和必须等于总数；并在图注/正文写「可验 ≠ 真机已接」。
- 场景/模型/UPH：从 `/space/model/yolo`、`/space/model/intact` 页面文本 + `reports/*.json` + `zmax_data/state_space_fusion.jsonl` 取；页面上「权重未加载/0 调用」可能是服务冷启动，不改变落盘学习结果。
- 目标值与实测值分列：例如 969 UPH 拆解是目标预算，实测完整轮次另表列；绝不把目标写成当前实测。

## 2. 截图：真实页面 + 裁干净

- 用浏览器打开目标页，等加载完再 `browser_vision`（会存全页截图到 `~/.hermes/cache/screenshots/browser_screenshot_*.png`，按 mtime 取最新，复制到 `reports/<项目>_assets/`）。
- 长页先定位区块再裁：`browser_console` 执行 `element.getBoundingClientRect().top + scrollY` 取 `y`，PIL `crop((0,y0,w,y1))` 得到 1265×~1000 的可读区块；5000px 整页不要直接放 A4/PPT。
- 页面截图是证据，先 `vision_analyze` 看一眼：标题、表、卡片完整、无半截字；再决定进 PPT/Word 的尺寸。
- 截完场景页后导航到 `about:blank` 断开页面连接，避免占着 teacher 页影响正在运行的 7 盘生产。

## 3. 双载体同源

### PPT（深色工程风）
- 沿用已有同仓最近一本册子的 palette/helper（`reports/ppt_assets/build_ppt.py` 或 `tools/deck_lib.py`）；不必重配一套。
- 版式：每页「kicker + 一句结论标题 + 副题」；左图右卡，或 3 列卡片；关键数字用 KPI 卡；页脚统一「项目名 · 技术文档 · 日期」+ 页码。
- 标题控制单行：26pt 中文在 11.9in 宽约 24~26 字，超了会折行压 subtitle → 缩短标题，别只靠缩字号。
- `card()` 这类 helper 的 title/body 偏移固定（title +0.10/0.30，body +0.45），高度 <0.75in 时 body 会被压到框外；底部贴页脚时把卡片改成一整行 `rect + tb`，或给底部至少留 0.06~0.08in。
- `add_table` 的 `row_h` 是最小值，长文案折行变高会撞下方卡片；压低 font/row_h 并下移下方块，重新渲染看。

### Word（白底正式文档）
- 章节顺序：封面 → 文档控制 → 目录（各起一页，避免溢出留 3 行孤页）→ 1 概述 → 2 Label → 3 三层结构 → 4 状态空间工作流 → 5 20 个服务 → 6 模型 → 7 Bishop → 8 安全通道训练 → 9 解耦 → 10 分区策略 → 11 UPH → 12 验证/缺口 → 13 结论 → 附录。
- 字体：正文/标题 `Microsoft YaHei`，`w:eastAsia` 显式设；正文 10.5pt / 1.32 行距；表格 7~9pt，表头深蓝白字，隔行浅蓝；表头 `tblHeader` 重复，长表续页。
- **`para` 默认对齐用 LEFT**：含 `/space/model/api/intact/chain/...` 这类长路径的段落若 `JUSTIFY`，LibreOffice 会把中文字间拉成大字距；纯中文段才考虑两端对齐。
- 封面：标题 + 信息表 + 一张图 + 声明；封面图按可用高度选宽（A4 约 10~11cm，大图会挤到第 2 页形成空白页）；生成后逐页 `pdftotext -f N -l N` 数行，空页/2~3 行页即修。
- 插图：宽图用 15~16cm；网页高截图先裁到关键区（如模型页裁学习状态+推理、Bishop 动画单裁）；每图配「图 X-Y 来源+日期」图注。
- 架构/UPH 图用 PIL + `/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc` 生成浅色 PNG（Word 白底用浅色，PPT 深底用深色或同图放深色卡片）；PPT/Word 引用同一份 PNG。

## 4. 解耦章必须写到的内容

- 能力契约：对外 10 条 Label，功能（28）与服务（20）是工程映射；模型/规则实现都不改 Label 定义。
- 动作契约：任何模型输出（dq6/action_chunk/Δ）变成统一 `pose + dq + waypoint`，`action = 真值 pose 重锚 + u·dt`；无真值不出位姿。
- 安全门控：模型只给建议；安全通道/纠偏/急停独立于模型；模型失败→回退规则；默认生产档 `mode=rule`，策略模型加载且通过门控才可用。
- 生命周期隔离：训练离线/异步，7 盘生产优先；模型/场景学习状态落盘，训练不阻塞 8888。
- 分区策略：非结构化区（无序来料/周转/随机位姿）用端到端模型；结构化区（Tray 槽位/固定直线）用视觉引导固定轨迹 + IK + 精准落槽；共享同一安全门控与 waypoint 契约。
- 安全通道训练章先把「几何安全通道（非神经网络，只算前方单向，遇人截断/急停）」与「可训练预测头 INTACT-Frenet」分开；再写数据构造（帧→切段→Bishop 中心线→单调投影→剔噪→样本）、损失（度规权重/2mm 安全项/结构化 mask）、5 折和三基线；结果未超过 last_prev 就明确写影子模式、不进默认档。
- 边界照实写：4 相机 BEV/真机碰撞未接、MES 仅接口定义、真机 ≤1mm 未实测；不把仿真边界写成真机已交付。

## 5. 出稿验证

```bash
# 分别转 PDF，绝不共用输出目录（同名不同后缀会互相覆盖）
libreoffice --headless --convert-to pdf --outdir /tmp/ppt out.pptx
libreoffice --headless --convert-to pdf --outdir /tmp/doc out.docx
pdfinfo /tmp/ppt/out.pdf | grep Pages; pdfinfo /tmp/doc/out.pdf | grep Pages

# PPT 全册 3 列 contact sheet，再抽问题页 100dpi
pdftoppm -png -r 45 /tmp/ppt/out.pdf /tmp/ppt/p
python3 - <<'PY'
from PIL import Image; import glob
fs=sorted(glob.glob('/tmp/ppt/p-*.png')); ims=[Image.open(f).convert('RGB') for f in fs]
w,h=ims[0].size; cols=3; rows=(len(ims)+cols-1)//cols
sheet=Image.new('RGB',(cols*w,rows*h),(20,20,20))
for i,im in enumerate(ims): sheet.paste(im,((i%cols)*w,(i//cols)*h))
sheet.save('/tmp/ppt/contact.png')
PY

# Word 逐页首行/行数，抓空白页与孤页
for i in $(seq 1 34); do echo "== $i"; pdftotext -f $i -l $i /tmp/doc/out.pdf - | sed '/^$/d' | head -2; done
```

验收闸：PPT 页数 = 总页数、无标题压副题/卡片压页脚/表格撞下块；Word 无空白页、无溢出封面、无大间距拉字、无表格续行当页首；关键数字（10/28/20、24 个框、dq6、Bishop 误差、5 折指标、969 拆解与实测）在 PPT/Word 各自能搜到且同源。

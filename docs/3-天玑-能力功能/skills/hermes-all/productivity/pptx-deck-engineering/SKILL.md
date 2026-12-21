---
name: pptx-deck-engineering
description: "Use when 复刻既有 pptx 页批量出同风格多页，或改手绘形状图表页（增删/重排行·改数值）。"
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [pptx, python-pptx, deck, template, editable, deliverable]
    category: productivity
    related_skills: [powerpoint, deliverable-doc-authoring, competitor-positioning-sri]
---

# 可编辑 PPT 版式工程（克隆既有页 / 改手绘形状图表页）

> 通用的 python-pptx 建/读/改/渲染用法在 bundled `powerpoint` 技能；这里只记两类硬活：
> ① 以既有单页为模板批量克隆出 N 页同风格的公司/产品页；② 整页是手绘形状的「图表页」要增/删/重排一行。

## When to Use
- 用户说「这家公司/这几个公司整理成一页」要按某个现有 pptx 页的风格做。
- 要在这份 pptx 的某页增/删/重排一个条目（估值榜、对比页、图表页）。
- 要把一份竞品分析/汇报里的多家公司展开成逐家一页的可编辑 deck。

## 铁律
- **原件只读**：编辑结果另存新版本名（`xxx_v3-2.pptx`），不覆盖用户给的原件。目录里有 `~$xxx.pptx` 锁文件 = 文件正被打开，更不能写同名。
- **内容只用给定真源**（用户自己的分析文件 / 官网 / 公开报道），不编数字；来源注写「来源：xxx（时间）」。
- 改完必须 **渲染 + vision 看图**（不是只读回文本）：至少抽 3 页全图看，其余拼缩略图扫一遍。
- 改文本保留原 run 的 rPr（中文 run 丢了 `a:ea` 字体就豆腐块）。

## A. 读既有 deck
- `slide.shapes` 只给顶层；内容常包在 `GroupShape` 里（`shape_type==6`）→ 必须递归 walk 才能拿到公司名/表格。
- 定位目标页：遍历全部 shape 文本 + `has_table` 找关键词。
- 单页模板先 dump 一张「形状索引表」（index / name / 坐标 / 文本 / 字号 / 颜色），按索引填，不按名字（克隆后名字/顺序稳定，索引最省事）。

## B. 以既有页为模板克隆出 N 页（python-pptx）
用 `scripts/pptx_clone_slide.py` 的 `clone_slide(prs, src)`：
- `add_slide(src.slide_layout)` → 删掉版式带的占位符 → 对每个 shape `deepcopy(sh._element)` 追加到 `dest.shapes._spTree`。
- **图片/媒体 rels 必须 remap**：遍历 `src.part.rels` 中 reltype 以 `image`/`media` 结尾的，`dest.part.relate_to(rel._target, rel.reltype)` 建新 rId，把 deepcopy 元素里的 `r:embed`/`r:link`/`r:id` 换掉。不写这句背景图就丢。
- 克隆页形状顺序/坐标/样式与模板一致 → 用 `fill_text(shape, text)` 按索引逐格改。

## C. 改文本（保格式·多段）
- 单段：取该段第一个 run，改 `run.text`，删同段其余 run（保留首 run 的字体/字号/颜色）。
- 多段（bullets）：按行改对应段落；段数不够时 `deepcopy` 最后一段的 `a:p` 追加进 `p:txBody`，段数多余就删尾段。
- lxml 找文本框：`a:txBody` 的前缀是 `p:`——用 `.//{*}txBody`（或 localname）才能找到；`find('{...drawingml}txBody')` 返回 None。

## D. 手绘形状「图表页」增/删/排行
- 先 dump 每行 5 个形状（名称 / 轨道 / 条 / 值标签 / 副标题）和每个条的 `fill.fore_color.rgb`。
- **颜色是语义分段的**（如 头部亮蓝 / 中段深蓝 / 末行橙）——重排后必须按新顺序重设 bar 的 `srgbClr@val`，否则颜色跟错公司。
- 加一行：`step` 压到「末行副标题底 < 下方结论条 y − 0.1」；条宽按新最大值重标（`scale = 满宽 / new_max`，轨道与 bar 一起改）；值标签 x = 轨道左 + 条宽 + gap；条标签别越到右框。
- 名称文本框 left ≠ 轨道 left（如 0.62 vs 2.28）——改坐标时别把名称挪到条起点。
- 页面上若留有用户手写的批注文本框（只写一个公司名提示下一个加谁），加完就删掉。
- 底部一行注脚加字前先估宽（7.2pt 中文≈0.1 in/字，12 in 框≈110 字），超了改短文案，别让它换行顶到页脚。

## E. 逐家一页的公司 deck（本用户常要）
- 来源：用户给的竞品分析 deck（含 GroupShape 文本/表格）+ 公开信息；每家公司一页，模板/顺序照用户指定（如 `玖物.pptx` 单页，形状索引表见 `references/jiuwu-page-shape-map.md`）。
- 数据写进 sidecar JSON（公司→字段），脚本读 JSON 生成；首页填第 1 家、其余 clone；页脚页码逐页改。
- 文案控制在模板实测容量内：数值卡值 ≤10 字、描述 ≤16 字、右卡行值 ≤22 字、底部卡正文 ≤40 字、标题单行（23pt/12.1in ≈ 34 个汉字）。
- 交付报：绝对路径 + 几页 + 覆盖了哪些公司 + 抽检结论；不覆盖原件、不编数字。

## F. 自检（必做）
- `soffice --headless --convert-to pdf --outdir D deck.pptx` → `pdftoppm -png -r 90 D/x.pdf D/p`。
- 单页 vision 看：标题换行压副标题 / 底注换行 / 末行与结论条相碰 / 右框截断。
- 多页用 PIL 拼 4 列、每页 600×338 缩略 sheet 给 vision 一次扫完，再对可疑页放大。
- 形状越界程序化校验：`left>=0, top>=0, left+width<=W, top+height<=H`（满幅背景/竖色条加白名单）。

## 参考
- `references/jiuwu-page-shape-map.md`：玖物.pptx 单页 55 个形状索引表 + 字号/色值 + 容量上限。
- `scripts/pptx_clone_slide.py`：clone_slide / fill_text 可直接 import。

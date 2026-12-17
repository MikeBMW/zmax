---
name: software-copyright-package
description: "Use when 要出软著申请材料 (说明书·源程序鉴别·登记信息表·汇报PPT). 四件套一次生成并逐页取证。"
version: 1.0.0
author: Hermes Agent
license: private
metadata:
  hermes:
    tags: [softcopyright, docx, pptx, compliance, deliverable, chinese]
    related_skills: [deliverable-doc-authoring, docx, powerpoint, patent-disclosure-authoring]
---

# 软件著作权申请包（四件套）

## When to Use

- 用户要“出软著材料 / 做软件著作权申请 / 生成软著说明书或源程序鉴别材料”。
- 要拿一套现有系统去登记，说明书 + 源代码 + 申请表字段 + 对外汇报四件一起交。
- 只要其中一件（如“补一份源程序 50 行/页”）也可单跑对应步骤。
- 不适用：专利申请（用 patent-disclosure-authoring）、纯产品手册（用 deliverable-doc-authoring）。

交付物固定四份，全部用 python-docx / python-pptx 真生成，再用 LibreOffice 转 PDF 逐页目检：

| 文件 | 内容 | 硬性格式 |
|---|---|---|
| 01 软件说明书 | 概述/环境/架构/模块/接口/部署/操作/异常/实测/附录 | 章节齐、界面截图真、页眉页脚域 |
| 02 源程序鉴别材料 | 真实源码按模块顺序拼 | **每页 50 行**；不足 60 页交全本，超 60 页交前 30 + 后 30 页 |
| 03 登记信息表 | 在线申请表字段准备 | 全称含公司名，主要功能/技术特点写成可粘贴成稿 |
| 04 产品汇报 PPT | 痛点→定位→建模→算法→工程数字→实测→落地→价值 | 深色一屏，数字全部实测 |

## 流程

1. **先锁标识**：软件全称（公司名 + 品类 + 版本）、简称、**登记版本 V1.0 与产品版本分开记**（如 V1.0 对应产品 vX.Y.Z）、著作权人、开发完成日期、密级、文档编号。全称与营业执照一致，后续每份文档页眉都用它。
2. **取真源，不编数**：`wc -l` 统计核心模块行数；接口清单从路由代码里抄；性能数字用本机实测（延迟分位、收敛序列、压缩前后体积）。文档里每个数字都要能指回一次真实调用。
3. **源程序材料**：模块顺序 = 主体服务 → 算法核心 → 推理头 → 框架路由段 → 求解器段 → 页面数据服务；每个模块前插 5 行注释（模块号/总数/路径/说明/源文件行数）。每页 50 逻辑行，`	`→4 空格，行号 4 位右对齐。

   排版四个定数（改任一个都会崩页数）：
   ```python
   sec.top_margin=Mm(15); sec.bottom_margin=Mm(12); sec.left_margin=Mm(18); sec.right_margin=Mm(13)
   pf.line_spacing = Pt(14.5)     # 精确行距: 50 行 × 14.5pt = 256mm, 稳落 270mm 版心
   run.font.size = Pt(7.5); run.font.name = "Consolas"
   # 第 1 行与每个 50 行页首：pf.page_break_before = True（不要额外插分页段落）
   ```
   - 🔴 **不要在满页后插入 `add_break(WD_BREAK.PAGE)` 段落**：前一页已满时那个分页段落会先被挤到下一页再触发分页，产生空页/溢出页，页数不再等于 `1 + ceil(提交行数/50)`。正文每页首行用 `pf.page_break_before = (n == 1) or ((n - 1) % 50 == 0)`；章节标题同理用 Heading 1 的 `paragraph_format.page_break_before = True`，删掉显式 `page_break(doc)`。
   - 🔴 **行距只能写精确值 `Pt(n)`，不能写倍数**（`line_spacing=1.4`）：倍数按字体自然高度算，50 行溢出半页 ⇒
     每 50 行多出一页，5000 行会变成 148~153 页而不是 101 页。
   - 🔴 **超长行按「显示宽度」截断，并把行号前缀算进去**：中文按 2 列，`"%4d  "` 占 6 列，总预算 100 列
     （7.5pt Consolas + 179mm 版心约 108 列，留余量）。实现 `_clip(txt, 98) + "…"`，其中
     `_dwidth(t)=sum(2 if ord(c)>0x2E7F else 1 for c in t)`。按 `len()` 截断时中文注释行照旧换行，页数同样暴涨。
   - 要「N 千行」版本：按依赖顺序整文件拼，最后一个文件在 N 行处截断并写一行
     `# …… 已达材料 <N> 行上限，后续程序从略 ……`；不要跨文件重复同一段代码凑行数。
     分隔注释行也计入 N ⇒ 清单页用 `序 / 源文件 / 全文件行数 / 本材料收录 / 说明` 五列，合计注明
     「含模块分隔注释 M 行」——分项相加 ≠ 合计会被一眼看穿。
   - 页数当场算：`正文页 = ceil(行数/50)`，总页 = 1（清单页）+ 正文。逐页核行号：第 k 个代码页必须从
     `(k-2)*50+1` 起到 `(k-1)*50` 止；任何一页不是 50 行就是有行被换行了。
4. **说明书**：11 章 + 3 附录（详见 references/registration-materials.md 的骨架）。每个功能模块按「功能描述 / 输入 / 处理逻辑 / 实测结果 / 输出 / 异常处理」六段写，段落里带真实数字。界面章节必须配真截图，图注在图下方。
   - 用户说“按最新状态重新做”：把旧 generator 克隆成新的日期脚本、输出到新的 `deliverables/<名称>_<版本>_<日期>/`，不覆盖旧包；重新从 live 页面截图、从接口/截图取数改写说明书与 PPT，旧文本里的数字不能直接沿用。
   - 最新页面截图可这样取：`chromium --headless=new --no-sandbox --disable-gpu --hide-scrollbars --window-size=1400,10000 --virtual-time-budget=8000 --screenshot=full.png <URL>`，用 `browser_console` 读目标卡片 `getBoundingClientRect()` 的 `top/left/width/height` 作为 PIL 裁剪框，按卡片切图再嵌入 Word。
5. **登记信息表**：按登记系统字段逐条填（字段表见 references/registration-materials.md），主要功能与技术特点写成可直接粘贴的段落；附件清单里把营业执照、委托书标 `[待办]` 并标红。
6. **PPT**：10 页骨架见 references/registration-materials.md；卡片式关键数字（延迟/限幅/力栅栏/契约体积），配势场图与多窗界面截图。
7. **逐页取证**：`soffice --headless --convert-to pdf` → `pdfinfo` 数页（源程序页数必须等于 `ceil(行数/50)`）→ `pdftoppm` 抽封面/正文/图片页/末页，用 vision 目检排版；`docx_validate.py` 三份 docx 全 `ok:true`。
8. **交付**：`zmax_data/deliverables/<名称>_<版本>_<日期>/` 放 docx + pdf + README.txt + SHA256SUMS.txt；**docx/pptx/pdf 不进 git**（仓库已 ignore），只提交生成脚本，脚本路径写进 README 以便复现。
   - 用户明确要“真实代码”或用于审核留证时，再附 `05_真实源代码/`（实际提交的核心源文件副本 + 路径/行数/字节/SHA-256 的 `SOURCE_MANIFEST.json`）与 `06_最新运行截图/`（截图副本 + 尺寸/哈希清单）；正文材料里仍以源程序鉴别材料为准。
   - 交付后跑一遍：三份 docx 用 `docx_validate.py` 均 `ok:true`；四个 PDF `pdfinfo` 页数；`pdffonts` 中文均 `emb=yes`；PPT 逐页渲染检查文字溢出。

## 铁律与坑

- **表格列宽总和必须 ≤ 156 mm**（A4 210 − 左 28 − 右 26）。超了 LibreOffice 会把每列挤成两三行；按比例缩放并 `table.autofit=False`。
  🔴 **三处都要写，少一处宽度就不生效**：`tb.autofit=False` + **`tb.columns[i].width`（写 tblGrid）** + 每个 `cell.width`。
  只设 `cell.width` 时 LibreOffice 按等宽排，`tools/space_manifold_service.py` 会被折成三行、整页行高翻倍。
  首列（序号）给 ≥10 mm，再窄数字会压到左框线上，看着像缺字。
- **短小节后面不要强分页**：错误码表这类只占三分之一页的小节后若 `page_break`，下一页开头就是半页空白，像排版事故。
- **表格行要 `w:cantSplit`**：给每个 `row._tr.get_or_add_trPr()` 追加 `<w:cantSplit/>`；否则一行单元格文字会在分页处裂开，最多只剩一个“存”字孤零零落在下一页。同时把明显超长的单元格文案缩短，不能只靠调字号。
- **页数验收用两套数**：Word/PDF 总页 = 源程序清单页 1 + 正文 `ceil(提交行数/50)`；`scripts/verify_deliverables.sh` 或 pdftotext 逐页计数时必须同时核“正文页 50 行、末页余数”，不要只核总页数。
- **图注位置按图片实际高度现算**：`高 = 宽 × 图高/图宽`，注文 y 必须 > `图顶 + 高`；写死 `y=4.62` 会压在图底边上（7.9 in 宽的 1266×500 图高 3.12 in，图底在 4.80）。
- **代码/JSON 块要逐段 `keep_together + keep_with_next`**，否则一段请求示例被分页切成两半，一半在上页末尾、一半在下页开头。
- **目录/页码是域不是文本**：`TOC` 与 `PAGE/NUMPAGES` 要手写 `w:fldChar`（begin/instrText/separate/end），打开后需 `Ctrl+A → F9` 才出页码 —— 交付说明里必须写这句，否则用户以为坏了。
- **长截图（整页浏览器）不能整张塞进文档**：1265×2705 的整页截图按 16.4 cm 宽放进去有 35 cm 高。裁顶部约 40%（卡片区）再嵌，或改用单卡片区域截图。
- **白底截图不要放进深色 PPT**：3D 场景白底在深色版式里是一块刺眼的白。优先换深色主题的界面截图（多窗 HMI、势场图），白底图留给 Word（白纸反而合适）。
- **PPT 数字卡片的 value / unit / note 用固定偏移**，卡片高 < 1.7 in 必然三行叠在一起；先定 h 再排 y，别用 `t + h - 0.62` 这类相对量算 note。
- **两条口径不许混**：串行段表节拍（如 11.28 s/件 = 319 UPH）与并行排程产出（435.2 UPH）写在同一张表里时必须各带“口径”列，并在正文点明对外只承诺串行值。
- **没有真值的维度写 null + 缺席**，绝不用默认值/示例值把 11 维（或任何 N 维）状态填满 —— 说明书里也要如实写“该维返回空值并标记缺席”。用户会拿这一条检验材料是否可信。
- **源程序量 vs 提交行数分开披露**：信息表“源程序量”填核心模块总行数，说明书附录写“提交 X 行 / Y 页”，两个数不同是正常的，混成一个会被质疑注水。
- **不要只交文本稿**：用户要的是能直接上传的 docx/pptx。给他“可复制的排版级内容”等于没做；必须落到文件 + 页数 + 校验结论。

## 支持文件

- `references/registration-materials.md` — 说明书 11 章骨架、申请表字段逐条口径、PPT 10 页结构、常见退回原因。
- `templates/docx_cn_skeleton.py` — 中文 docx 骨架：CJK 字体、PAGE/NUMPAGES/TOC 域、列宽归一表格、带底纹代码块、图注，可整段复制改。
- `templates/docx_code_material.py` — 源程序鉴别材料导出器（每页 50 行 / 精确行距 / 按显示宽度截断 / 清单页五列），改 `TARGET` 与 `MODULES` 即用。
- `scripts/verify_deliverables.sh` — 批量转 PDF、打印页数、跑 docx 校验，一条命令验收。

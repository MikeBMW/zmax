---
name: non-native-doc-formats
description: Use when 打开本机无原生应用的文件(.vsdx/.mpp/.pages)。
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [vsdx, visio, libreoffice, convert, documents]
    category: productivity
    related_skills: [microsoft-office, pdf, linux-host-maintenance]
---

# 本机没有原生应用的文件: 打开 / 查看 / 转格式

## When to Use

- 「下载一个 <软件>, 打开这个文件」而该软件是 Windows/macOS 独占: Visio、Project、Keynote、Publisher。
- 客户/同事发来 `.vsdx` `.vsd` `.mpp` `.pages` `.pub`, 而本机是 Linux。
- 要把这类文件变成能发出去的东西 (`PDF` / 每页 `PNG`)。

## 第一原则: 不假装能装

Visio 只有 Windows/macOS 版, Linux 没有任何版本, 也没有可离线用的网页版。**直接说清楚, 不要"下个包试试"**, 更不要说自己装了。给等价方案 + 一句保真度差异, 这才是他要的。

## 打开 (本机等价应用)

| 格式 | 本机打开方式 |
|---|---|
| `.vsdx` / `.vsd` | LibreOffice Draw 自带 vsdx 导入过滤器: `soffice --draw "/abs/f.vsdx"` |
| `.mpp` | 无可靠导入; 另找导出件(CSV/Excel), 不要硬画甘特 |
| `.pages` / `.pub` | 无导入; 先让对方导出 PDF/docx |

GUI 后台起, 别阻塞会话:

```bash
(DISPLAY=:0 nohup soffice --draw "/home/ubuntu/Downloads/f.vsdx" >/tmp/open.log 2>&1 &)
sleep 9; wmctrl -lG | grep -i libreoffice   # 确认窗口存在(读 id)
wmctrl -i -r 0x<id> -b add,maximized_vert,maximized_horz   # 多页/大图页要最大化
```

🔴 **保真度先讲**: LibreOffice 导入 vsdx 只保**几何 + 文字**, Visio 的主题填充/渐变/组合层级会丢 ⇒ 白底黑框。不先说这句, 他会以为文件坏了或你打开的是别的东西。

## 查看/验收 (必须先自己看懂内容)

headless 转 PDF → 逐页 PNG → 逐页读:

```bash
mkdir -p /tmp/v && cd /tmp/v && cp "/abs/f.vsdx" . && soffice --headless --convert-to pdf --outdir . "f.vsdx"
pdfinfo f.pdf | grep -i pages          # 页数, 别默认只有 1 页
pdftoppm -r 130 -png f.pdf p           # p-1.png p-2.png …
```

逐页 `vision_analyze` 把标题/文字/布局抄成清单, 交付时**按页说明这页是什么界面/图**, 而不是只说"打开了"。他随后一定会问里面是什么。

## 交付

- 把 PDF + 每页 PNG 复制到**文件原目录**(如 `~/Downloads`)再给绝对路径 —— 他在飞书里直接拖进去就能发。
- 结尾给两条升级路径: ① draw.io 桌面版 (diagrams.net) 对 vsdx 还原度更好, 还能再导出回 vsdx; ② 真 Visio 只能上 Windows (双系统/Windows 机器)。

## Pitfalls

- 🔴 别用 `soffice --convert-to` 转完只看第一页: 多页文件 (线框图/流程图常见 5 页以上) 只截首页会漏掉大半内容; 页数取 `pdfinfo`, 每页都过一遍。
- 路径一律绝对路径, 中文文件名直接传 (别自己转义成 `\u` 或截断), 否则 soffice 报 "source file could not be loaded"。
- `wmctrl` 用 `-i` 传 `0x…` id, 不用标题匹配 —— 多开同标题窗口会命中错的那个。
- `soffice` 与 `pdftoppm` 一般已装 (`libreoffice-draw` / poppler); 缺 `scrot` 只影响桌面截图, 不影响 PDF→PNG。
- 打开窗口是他点名的动作, 可以置前; 但**别的窗口不要动** (他可能正摆好了布局), 只碰他点名的那一个。

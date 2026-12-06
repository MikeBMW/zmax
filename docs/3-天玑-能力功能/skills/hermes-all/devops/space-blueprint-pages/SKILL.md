---
name: space-blueprint-pages
description: Use when 在 8888 space 加/改设备三视图页面。
---

# 8888 space 图纸页工程

一个 stdlib HTTP 服务承载所有 `/space/*` 三视图页，每页一个页面模块，几何数值集中在 `SPEC`。

## 结构

- 入口: `tools/space_tray_server.py` (路由 + `/space/<name>.json`)
- 页面: `tools/space_<name>_page.py`，导出 `SPEC`(dict) 与 `<NAME>_HTML`(r"""…""")
- 重启: `bash /tmp/start_space_tray.sh` (pidfile `/tmp/space_tray.pid`)，裸进程、无 systemd
- 端口: 8888 = 本服务；原来的 tinyproxy 已挪 18888，别直接占 8888
- 现有页: tray / pan / gripper / eeprom / table / operator / rack

## 加一页的四步

1. 复制最近的 `tools/space_<name>_page.py` 作模板(同样的 CSS 变量、setup/arrow/dimH/dimV/publish/bind/composite)。
2. `SPEC` 写全尺寸与真源出处(注释里写清来自哪个接口/常量)。
3. 在 `space_tray_server.py` 的 `if p == "/healthz":` 之前插三块: 页面路由、`/space/<name>.json`(带 `qs` 覆盖 float 参数)、异常兜底。
4. 重启 → `curl` 每页 200 → `browser_navigate` + `browser_vision` 逐张核对，不对就改再重启。

## 几何只取真源，不自造

- 左盘 30 模块: 8797 `/tray` 页 JS 常量 `MOD30={L:0.1497,W:0.02258,H:0.010,nRowY:3,nColX:10,gap:0.015}`
- 4#方盘: 同页 `CARRY.JOBS.box.pan={L:0.315,W:0.230,H:0.040,wall:0.005}`(内腔 305×220, 内底 4)
- 台面/桌子/底盘: `GET http://127.0.0.1:8797/api/place_cells` 的 `cells[]`，按 `kind` 取 `pos_mm/size_mm`(如 `cell.structure.table [600,1600,30] @z-15`，地面 `-750` ⇒ 台高 750)
- 槽位真值: 同接口 `slot` 类; 盘体 `tray` 类
- 客户未给的结构件(桌腿、横撑、挡边、脚轮)可以设计，但页面注记里必须写“这几项是补的”，别混进真源

## 右键复制图片(必做)

canvas 不能右键复制，必须叠一层真 `<img>`:

- HTML 每面板: `<canvas id="cX"></canvas><img id="iX" class="shot">`
- 画完 `publish(id)`: `im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'`
- `bind(id,fn)` 用 ResizeObserver + rAF + `setTimeout(120/500)` 兜首帧空白
- 顶栏「📋 复制整图」: `composite()` 合四联 → `navigator.clipboard.write`，失败回退 `window.open` 弹图

## 排版坑(改版常踩)

- 面板矮: 先算 `s=min((w-padL-padR)/Wx,(h-padT-padB)/Hy)`；把伸出体外的部分(模块外露)也加进高度预算，否则出框
- 标注压图: 尺寸文字统一 `strokeText` 白描边 3.5px 再 `fillText`；`padB` ≥44，底部注记放 `h-8`，尺寸线在 `+24`~`+44`
- 轴线颜色: 在黑色盘体上用白色，在白底/盘外用深色(`#0f172a`)——一套颜色共用会有一条看不见
- 俯视坐标: 原点在盘左下角外，X 右/Y 上，`O(0,0)` 右对齐放原点左侧，不压 X 箭头
- 2×2 网格优于 3 行;宽扁件(1600×750 桌)在 2×2 里够大，全宽单行反被高度压小
- 轴测 `P=(x-y)cos30,(x+y)sin30-z`；伸出体外的件先计入包围盒再定比例

## 人体简笔画(space/operator)

- 硬指标: 头高=1/8 身; 腿根(不是髋顶)≈0.475H; 膝 0.285H; 肩 0.83H; 肩宽≈0.23H
- 把髋顶当腿根会出现 55% 长腿、一眼假 — 老倪为此返工过
- 四肢用锥形多边形(大腿粗膝收踝细)，两腿间留 ≥50mm 缝，否则正面糊成一坨
- 三视图取 主视/侧视/背视; 人的俯视只有头顶圆，主动说明理由

## URL 参数

所有 SPEC 数值都能被 query 覆盖(float 解析失败用默认)，现场改尺寸不用改代码; JSON 在 `/space/<name>.json`。

# 三视图工装页: 从真实场景约束到可验收页面

适用: 用户要求设计夹爪/治具/工装并“给出三视图”，或新增 `/space/*` 机械三视图页。

## 1. 先把设计输入从真实场景 JSON 算出来
- 不要凭印象写尺寸；从对应 variant 的 JSON 取真源（例如 `/space/tray/scene_marvin/scene.json`，注意不是 `/space/tray/scene/scene.json`）：`pan.spec` 的 `L/W/H/wall/floor/nCol/modL/modW/modH`、`pan.mods[].xyz`、`pan.stack_pos`、`tray.spec`。
- 间隙用槽距减模块宽算：例 `24.58 - 22.58 = 2.00 mm`；模块顶相对盘口高度 = `H/2 - modH/2 - 4` 推算，得到低于盘口 4mm、刀尖需低于模块底面 2mm、本体底面离盘口 32mm。
- 薄片夹爪的闭合几何先算清楚再画: 片总厚 `t = 钢 0.8 + PU 0.2 = 1.0`；插 2.0 缝心 → 两侧各留 0.50；对称每片向内 0.50 夹住模块宽 22.58；闭合外跨 24.58 = 槽距，外侧面离邻件仍 1.0。所有页面尺寸、JSON `SPEC`、文案必须同源。

## 2. 页面实现: 复用 2×2 Canvas 四联模板
- 以 `tools/space_gripper_page.py` 为模板新建 `tools/space_*_page.py`: 顶部 `SPEC` 数字, `_HTML` 只放骨架, `THIN_HTML = _HTML.replace('__SPEC__', json.dumps(SPEC))`；四块 canvas `主视图(FRONT)/轴测(ISO)/左视图(SIDE)/俯视图(TOP)`。
- 通用函数直接复用: `setup(id)` (dpr 缩放)、`arrow/dimH/dimV/rrect`、`publish(id)` (`toDataURL` 贴到 `<img class=shot>`)、`ResizeObserver + requestAnimationFrame + setTimeout(120/500)` 重绘、`composite()` 四联 + ClipboardItem 复制整图。
- 页面布局: header 单行 (`flex-wrap:wrap` 但文案压短，避免按钮换行撑高)；`.wrap` 用 `height:calc(100vh - 52px)`，不要 `min-height` 大于视口；`grid-template-rows:1fr 1fr` 比 1.45fr/.85fr 更适合四联工程图。
- 视图内容: 主视图给长×总高+关键高度；左视图沿开合方向显示目标模块虚线与相邻模块虚线、间隙与闭合行程；俯视图叠加 3 个模块虚线(槽距/缝)、刀片实际厚度与本体虚线轮廓；轴测给整体形态。头部/角注放关键材料/重量/建议精度。

## 3. 画图防错 (视觉验收必看)
- **绘制顺序**: 虚线借鉴/盘口标注先画会被后画的实体盖住 → 要么先画实体再标文字，要么放画布外侧；所有标注最终以 `browser_vision` 截图检查。
- **不要重复标同一尺寸**（如顶部和左侧都标槽距）; 右侧多个文字+尺寸会堆叠 — 删冗余说明而不是缩字号硬塞。
- 尺寸线与面板 `h2` 标题至少留 25px；顶部尺寸多时删掉可由底部 caption 表达的非关键尺寸（如本体宽），或增大 `padT`。
- 底部说明分三行留足 `padB≈78`: 视图名称/虚线含义、状态说明、材料与盘约束；否则文字压住 ghost 模块。
- 增加「张开/夹紧」按钮切换 `CLOSED` 并重绘全部 canvas，验证两种状态的间隙/贴合；按钮文案保持短 (`状态：张开 0.5mm 缝` / `状态：夹紧 22.58`)，细节放画布/caption。**重绘前先恢复 canvas 可见**: `publish(id)` 会把 canvas `visibility:hidden`、把 `<img class=shot>` 覆盖显示；toggle 的 `drawAll()` 必须先对每个 `shot` 设 `display:none`、canvas 设 `visibility:visible` 再画，否则切换后看到的是旧截图而非新状态。
- 画图单位: 1mm 比例下 0.5mm 间隙可能只有 2–3px，仍要按真实比例画并用标注说明；不要为好看夸大厚度导致几何失真。
- **`mkFit` 纵轴必须翻转**: 用 `Y:y=>oy-y*s`（原点左上，数学 y 向上）；否则整张主/左视图倒置、矩形从 top 向下溢出、底板压到标题。矩形统一传 `(x, Y(zTop), w, h)`，俯视统一逻辑坐标 `u=长度方向, v=横向宽度`，`Y(v)` 翻转后 +X 向上；不要在某一视图混用屏幕坐标和逻辑坐标。
- **多工位大底板避免标题/尺寸互压**: pitch 尺寸只放俯视图顶部；主视图只留每个工具的顶高标签 + 总高 + 底板长。俯视顶部有 pitch 尺寸时 `pad.t>=64`，主视图 `pad.t>=44` 且删掉重复的 pitch 尺寸；`browser_vision` 复核标题行与尺寸线至少 25px 间距。
- **轴测画家排序**: 如果投影 `P(x,y,z)` 可见面是 +X/-Y/+Z，近深度是 `cx - cy + cz`，必须按 nearness 升序画（远的先画）；用 `-(cx+cy+cz)` 排序会把底板画在工具上面，工具全部消失。轴测 tool 用浅钢色、定位柱压暗，避免深色工具混进深底板。

## 4. 把两套既有工装集成成一套三视图
- 先读两边的真源: 场景页的 `scene.json`/payload 坐标与工位、两套工具页的 `SPEC`（如 `/space/ee`、`/space/ee4` 的 OVEH+VAS-15 高度），只在真源数值上扩展，不重新拍脑袋。
- 沿**空闲长边**扩底板，短边保持原值；工位中心按 `max(原间距, 工具最大占地+间隙)` 排布并注明工位 pitch。新增工位后重新算场景占地: 旋转 90° 的 fixture 中心不变，占地半宽/半长换轴，核对桌面边界、tray 与相邻方盘不碰；端部锁止气缸/角螺栓与最外工位可能冲突，必要时移到 +Y 端或侧边并画出来。
- 工具停放姿态按“工具口朝下落在面板 z=顶面”推: 单/4吸盘总高 = 唇口到法兰顶；薄片夹爪若刀尖会插到底板，就在 T 工位做两根纵向防护支承轨把本体抬高（支承轨高度 = 露出刀长 − 面板高度 + 1mm 安全间隙，轨道放刀片外侧），薄片悬空不插槽。
- 集成页四视图把每个工位的工具画出来（S/Q 可虚线示廓，T 实体画刀片/本体/法兰/支承轨），并写清“基于 scene_marvin 原位、是否改动场景运动逻辑”；只做三视图页时明确说明未改场景仿真，别让用户以为已接入执行。
- 交付前核对列表: 新页面路由 + 顶部 `ITEMS` 条目 + `/space/list.json` 首项 + `/space/toolchanger.json` + `space_resource_scan.py` 0 告警。
- 集成页只做图纸时明确说明未改场景仿真；若用户随后要求“把这个替换场景里的换治具”，按下面 4.1 真正落进场景页，不要只停在图纸。

### 4.1 集成方案落地到场景页（替换换治具）
- 用户说“把这个三视图替换场景里的换治具”时，不能只改页面；`space_tray_scene_page.py` 同步四层：payload `tool_changer`（size/bays/note）、`buildOne(..., three=true)` 几何、`makeToolMesh('thin')`、`TOOLCHANGER` state/bays；并把 `space_index_page.ITEMS` 里 scene_marvin 文案改一致。
- `buildOne` 的 `three` 开关只在 Marvin 分支打开，非 Marvin 保持原 298×180 两工位，避免 normal/single 场景布局被连带改坏。
- 真正复用场景尺寸当唯一真源：工具停放高度从 `makeToolMesh` 返回的 `mouth` 推 (`park z = mouth + TC_ZPARK`；薄片夹爪需要再 `+1mm` 不入槽的 `parkLift`，防刀尖顶底板)。`/space/ee4` 等三视图页名义总高可能比场景 mesh 的 mouth 多 10mm；集成页/场景 JSON 必须按 scene `makeToolMesh` 重建 (实测 S mouth81.6 → 顶93.6；Q mouth95.6 → 顶107.6；T mouth72 + 1 → 顶85)，不要照抄名义总高。
- `makeToolMesh('thin')` 不要复用公共 Ø63 法兰圆柱：它在 `type==='thin'` 分支前已创建并加入 group → 薄片夹爪顶部会出现多余圆盘。把 `mf.add(fl)` 加 `if(type!=='thin')` 守卫，薄片法兰用自己 56×40×6 方块。
- T 工位不建定位垫/四根导入柱，只建两根 150×3×49 支承轨 (y=工位±15.5) 托住薄片夹爪本体；T bay 没有 pad/posts 的三视图也要同步。`state().bays` 加 `T`；换吸盘流程仍只循环 S/Q，T 只停放，不动既有换吸盘 IK 与轨迹。
- 验收: `scene.json.tool_changer` 的 center/bays 与页面一致；console 读 `__TOOLCHANGER.sides.R.bays` 的 x/y/tool/mouth/z；`__TOOLCHANGER.changeSide('R')` 单→4 成功；vision 看三工位和薄片夹爪不悬空/不压邻盘。

### 4.2 从既有多段页面派生“单个变体单独页”
- 既有页用 CSS 隐藏多个变体 (如 `/space/modred` 红段+黄段) 时，新单独页不要复制整份 HTML/JS：在源模块里用 `YELLOW_HTML = MOD_HTML.replace(...)` 注入 body 模式 class (`yellowonly`)、JS 开关 (`ONLY_YELLOW`) 与拷贝行 `rows`，并只显示目标段/隐藏其他段与 `.sec`。
- 模式 class 的 CSS 要覆盖原隐藏规则: `body.yellowonly .wrap.ywrap{display:grid; height:calc(100vh - 110px)}`、`body.yellowonly .sec.ysec{display:block}`、其余 `.wrap/.sec` 隐藏；同时改 `<title>`/`h1`/顶部 tag 文案并让复制按钮只拷目标 canvases，否则点“复制整图”拷到别的变体。
- 页面路由/JSON/ITEMS 照常登记；实测只出现目标变体四块 canvas、title/h1 正确、JSON variant 正确。

## 5. 注册与验收 (缺一不可)
1. `python3 -m py_compile tools/space_*_page.py tools/space_server.py`。
2. 从 Python 抽 `<script>` 写 `/tmp/x.mjs` 跑 `node --check`，必须 exit 0（HTML 里 JS 错误最常在这里发现）。
3. `space_server.py` 加 `/space/<key>`、`.html`、别名、`/space/<key>.json`、`/space/api/<key>` 路由；`space_index_page.py` 在 `ITEMS` 最顶插入 `(<key>, '★ ...', ...)`（置顶+★，`/space/`、`/space/list.json`、`/agent/catalog.json` 同源）。
4. `systemctl restart --no-block zmax-space-8888; sleep 1.4; systemctl is-active zmax-space-8888`；curl 页面/json/`/space/`/`/space/list.json` 均 200。
5. 浏览器截图检查四联无重叠/裁切；点状态切换按钮看闭合几何与文案；测「复制整图」不抛错。
6. 跑 `python3 tools/space_resource_scan.py`，`issues` 必须为空。

## 已交付样例 (可作为数值参考)
- `/space/gripper_thin` (`tools/space_thin_gripper_page.py`): 方盘 2mm 缝专用薄片夹爪 — 刀片 136×48×1.0 (0.8 65Mn + 0.2 PU)，本体 132×34×18，法兰 56×40×6，总高 72，约 0.42kg；页面可切换张开/夹紧。
- `/space/toolchanger` (`tools/space_toolchanger_page.py`): 把薄片夹爪集成进 scene_marvin 单/4吸盘切换治具 — 底板 180×460×10、面板 160×440×2、S/Q/T 三工位 pitch 136、停放总高 S 93.6 / Q 107.6 / T 85；T 用两根 150×3×49 支承轨托本体，刀尖离底板 1mm；适配原位中心 (415,-297.5) 旋转90°，世界 y=-433.5/-297.5/-161.5。
- `/space/modyellow` (`tools/space_mod_page.YELLOW_HTML`): 从 modred 页派生的黄色拉环+顶面散热片单独三视图；总高 18 (拉环顶平齐，散热片 64×18×8)。

# space/tray/scene 三层架子车、方盘堆与绿/红拉环模块

## 标准三层架子车（与 /space/rack 共用 SPEC）
- 几何真源: `tools/space_rack_page.py::SPEC`，场景 payload 直接引用它；层板 `levels=[120,435,750]`（**中层 435，不是 650**，否则中层贴顶层），顶板/底板与层板厚 20，架 600×450×750。
- 场景世界高度 `levels_z = [-630, -315, 0]`（架子 pos z=-750）；中层支撑面 `planeSupport`/换盘兜底也用 435 和 `z=-315`（中层放盘后盘心 z=-295）。
- 位置口径: 桌子 600(X)×1600(Y)，x∈[350,950] (黄桌中心 650)、y∈[-550,1050]；灰桌中心 x=-660（黑车后 60 缝），x∈[-960,-360]。架子长边 600 沿 X，台面高 750 与桌顶(750)齐平。
  - 灰桌后绿色光模块两台（键 `R`/`L`，机械臂换盘用）: `pos_mm=[-660, -825/-750]` 与 `[-660, +1325/-750]`。x=-660 时架长正好覆盖灰桌 -960..-360（“与灰桌对齐”）；y 保持在桌端外侧 50mm 缝。
  - 红色光模块两台（键 `YR`/`YL`）已从黄桌两端移到灰桌后面与绿车对齐：同 x=-660，沿 Y 在绿车外侧各留 50 缝 → `pos_mm=[-660, -1325/-750]` 与 `[-660, +1825/-750]`（绿车 W=450 + 50 = 500 间距）；黄桌两端不再有架子车（`racks_front` 变量名是历史遗留，不代表仍在前面）。
  - 四台共用 `spec=rs`，`racks` 对象里各带 `side/pos_mm/levels_z/pans/n_pans/module_ring`；`pay["rack"]` 仍指 `racks["R"]`，换盘/规划只用 `D.racks[side]`（R/L）。

## 方盘堆与模块（每台 16 盘、每盘 12 个）
- 每台顶层放 2 组 × 8 层 = 16 盘：`gx = rp_x ± (sp["W"]/2 + st_gap/2)`（方盘 W=230·st_gap=150 → ±190；灰桌后 x=-850/-470，黄桌 x=460/840）；层高 `z = H_p/2 + lv*H_p`（20..300）。
- 黄色桌面 4 只方盘（`pan.pos_mm` 4 个位置 x=535/765 × y=-297.5/797.5）是**废料/接收盘，不是满盘**：4 盘分别只放 3/4/5/6 个模块（合计 18 件，从 12 槽随机选位、红绿随机混排且每盘双色都出现）；固定 seed 保证重载布局稳定；`stack_pos` 的 `ring="mixed"`。灰桌桌面共 4 只方盘：2 只**绿色拉环**在 x=灰桌中心 -660、y=-297.5/797.5 两排（各 12 个=24 绿），另加 2 只**红色拉环**在 x=-660、y=50/450（与黄桌料盘同位，夹在两只绿盘之间，各 12 个=24 红）。
- 最终口径：绿色 = 灰桌后 2 台绿架车 384 + 灰桌桌面 2 绿盘 24 + 黄桌混排 9 = **417 绿**；红色 = 灰桌后 2 台红架车 384 + 灰桌桌面 2 红盘 24 + 黄桌混排 9 = **417 红**；全场景 4 台架 + 8 只桌面盘 = **72 盘 / 834 模块**。
- 明细写进 `scene_payload()`: `pan.stack_pos` 每盘一项（id 如 `YR_rack0l0`、`on="rack_y"`、`ring="red"`；黄桌桌面盘 `on="table"`、`ring="mixed"`（逐件 5红7绿）；灰桌桌面盘 `on="table_gray"`，绿盘 `ring="green"`、红盘 `ring="red"` 且 id 用 `GR_tab*`），`pan.mods` 每模块带 `ring:"green"|"red"`；同时更新 `pan.stack_note`。JS 自动从 `pan.stack_pos` 建方盘、从 `pan.mods` 挂模块，架子由 `Object.values(D.racks)` 自动建，不需要改架子循环。灰桌中心 x 由尺寸推导 `cart.pos[0]-cart.size[0]/2-60-table.size[0]/2`（=-660），不要写死在其他文件里。
- **红/绿变体几何**: `makeModule(md, xyz, ringVariant)`：绿拉环中心 z `(rh-H)/2`（底边 z=-H/2 齐平），红拉环中心 z `(H-rh)/2`（顶面 z=H/2 齐平）；孔薄片中心绿 `-H/2+rh+0.05-0.3`、红 `H/2+0.05-0.3`；红材质 `#e5484d` / 孔 `#4a0d0d`（绿 `#2ee05f` / `#0d2f16`）。模块仍是 4 mesh 组，`modMeshes()` 识别不受影响。

## 坑
- **灰桌桌面方盘只能进 `stack_pos`、标 `on="table_gray"`，不要进 `pan.pos_mm` 也不要标 `on="table"`**: `_side_plan` 用 `pan.pos_mm` 当机械臂上料/换盘盘位，`handoverMoves()`/`_plan_static()`/视觉对位用 `on==='table'` 筛黄桌桌面盘；若把灰桌 2 盘混进来，会被当成 R/L 臂可抓盘并污染换盘/上料计划。`modCounts()` 里 `racks` 也要显式 `on==='rack'||on==='rack_y'`，灰桌盘单独 `gtab=on==='table_gray'` 计入 `out.panG`，否则会掉进 `other` 或误算成架子车件。
- **同 y 不同 x 的架子车会污染换盘**: 换盘选盘只按 y 过滤会把同端的另一台架子车盘混进来（历史上黄桌红车与灰桌绿车 y 都是 -825/+1325 时踩过）。`handoverMoves()` 的 `mine`/`col` 和 `space_tray_scene_handover._plan_static()` 的 `my_rack` 必须同时过滤 |x - 架子中心 x| ≤ 320；静态目的 x 用 `rack_x ± 120`（不是旧硬编码 400±120）。红车现虽已移到 y=-1325/+1825，过滤规则仍要保留；红盘 `on="rack_y"` 不会被 `on=="rack"` 选中，但 JS 侧仍要 x/y 过滤。
- **换架子车位置 ≠ 切换上料源**: 架子 `pos_mm` 只决定画出来的架子/盘位和换盘中层取放位置；当前上料/换盘计划仍以 `pan.pos_mm`（黄桌 4 盘）和 `racks["R"/"L"]` 为准。真要把上料源切到灰桌，必须同时改 `pan.pos_mm`、`_side_plan`/`handoverMoves` 选盘和 IK 缓存重算，不能只挪架子。
- **healMods 边界要覆盖所有架子车**: 灰桌后架子的绿模块 x=-850/-470。`bad` 判断若还写 `v.x<-400` 会把合法模块挪走/删掉；范围要放宽到 `x<-1200`（并保持 y -1700..2300、z -60..900）。改架子位置后先检查 `healMods` 硬编码。
- **plan 预览不得摘模块 / 架顶不得当上料源**: 页面初始化 `loadPlan()` 会自动拉 `/space/tray/scene/plan.json` 铺计划缓存；曾经这里的 `scene.attach` + `placeMods` 把计划引用的件从方盘摘成 scene 子物体，而旧 `_side_plan` 又把架顶满盘追加进 `pans` 补足 30 件，导致两侧架顶各 6 个模块离开方盘——之后一换盘/复位它们不跟盘走，看着像“从架子车飞出来”。规则：① `loadPlan()` 预览只 `buildItems`，绝不 `scene.attach`/`placeMods`（真正播放时再由 `applyPlan` 接管）；② `_side_plan` 的源盘只用 `pan.pos_mm`（桌面/灰桌），不追加 `rack.pans`，架子车只服务 ③ 换盘；③ `buildItems` 源件候选与 id 退路都过 `onDesk` 工位区过滤（x −970..960、y −560..1060），架车件永不被计划选中。验收：新开页面 `scene.traverse` 里 4-mesh 模块组 `parent===scene` 数必须为 **0**（⑦放完 tray 后允许恰有放入 tray 的 2 件为 scene 子物体）。
- **取证句柄**: 场景调试对象是 `window.__S`（`__S.data`、`__S.renderer`、`__S.scene`、`__S.cam`、`__S.setView`），不是 `__TSC`（只有 THREE/scene/cam/renderer/gapPlates/camRing/flipMotors）。截图用 `__S.setView([x,y,z],yaw,pitch,dist)` → `__S.renderer.render(__S.scene,__S.cam)` → `renderer.domElement.toDataURL('image/png')` POST `/space/tray/scene/shot`，再 vision_analyze 复核。
- `space_resource_scan.py` 的 `get()` 把响应体截断到 200000 字节；scene.json 增到 241KB 后 JSON 检查会报 `Expecting value ... char 199524`（误报，不代表服务端坏了）。已把截断上限改 2_000_000；若再见该位置报错先 `curl scene.json` 完整校验。

## 自测
- `curl -s .../scene.json | python3 -c ...` 核对 `len(racks)==4`、每台 `n_pans==16`、`len(stack_pos)==72`、`len(pan.mods)==834`、`Counter(m["ring"])=={'green':417,'red':417}`、黄桌 4 盘件数排序为 3/4/5/6（合计 18，红绿双色都出现）、桌面 `on` 计数为 table=4 / table_gray=4、`pan.stack_note` 同步。
- 浏览器 console: `__S.scene.traverse` 统计红环材质 mesh 数=417（每红环模块 1 片）；抽查红环 mesh 父 group：ring z=3.5、孔/顶面最高 5.05（模块本体顶 5.0，红环顶面 5.0 平齐）。
- 截图看 4 台架子车都在灰桌后：绿车在内侧 y=-825/+1325、红车在外侧 y=-1325/+1825，同 x=-660 对齐；黄桌两端无车。黄桌桌面 4 盘红 5/绿 7 随机混排；灰桌桌面 4 盘（2 绿 + 2 红）；`python3 tools/space_resource_scan.py` 返回 `ok True issues []`。
- 改完重启 `systemctl restart zmax-space-8888`；`space_index_page.py` 的 tray/scene 描述同步更新架子车数量/位置/模块数。

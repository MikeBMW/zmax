# 对象感知与执行服务 · 详细坑与实现要点

> **当前场景口径（scene_marvin_900_state）**：前黄桌只剩单 tray `R_tray1`，后灰桌只剩 `GR_tab0/GR_tab1` 两源盘，黄桌方盘已删除。本文件下面描述的 `pans[]/trays[]` 黄桌 2×6 方盘 / 大黄 tray 识别是旧场景实现；当前 `FN-SYS0-PERC-PAN-01/TRAY-01/SRC-01/TRAYSLOT-01` 统一走 `POST /space/tray/scene/yolo_vision` 的 `ringF/ringB` 单类 `module` YOLO3D 归槽。`object_vision` 仅保留桌子/翻转电机/治具（TABLE/FLIP/TOOLCH）；以下 pans/trays 细节只用于维护旧接口或回归，不要拿它的 pans/trays 数量验收当前场景。

## 对象感知 `scene_object_perception.py`
- 入口：`POST /space/tray/scene/object_vision`，路由在 `tools/space_server.py::do_POST`；body 大小上限 8MB。
- 输出类别：
  - 桌子：`id: yellow_table|gray_table`、`bbox`、`center`、`area_px`、`conf`。
  - 翻转电机：`id: flipN|flipS`、`bbox`、`center`、`fork_axis_px`、`fork_tip_px`、`fork_bbox`、`conf`。
  - 更换治具：`id: toolchanger_L|toolchanger_R`、`side`、`bbox`、`center`、`bays{S,Q,T}`、`conf`、`bays_method:'vertical_thirds_estimate'`。
  - 方盘：`pans[]`，`id: L_tab1|R_tab1`、`side`、`bbox`、`center`、`area_px`、`conf`、`method:'yellow_table_dark_12slot_grid'`。
  - Tray盘：`trays[]`，`id: tray_1…`、`bbox`、`center`、`area_px`、`conf`、`method:'yellow_table_large_dark_grid'`。
- 读取图像：`decode_image` 用 `cv2.IMREAD_UNCHANGED`；4 通道 alpha 合成到白底（`bgr*a + 255*(1-a)`），2 通道/gray 转 BGR。不要用 `IMREAD_COLOR` 丢掉 alpha。
- 背景：场景渲染器 `_WR.setClearColor(0x05080c,1)` 默认深色；`renderViewFrame` 对 `key==='topall'` 临时 `setClearColor(0xf4f1e8,1)`，`toDataURL` 之后恢复。否则暗色机体/治具和暗背景连通，轮廓只剩一整块。
- 尺度：固定阈值全部按工作高度 `_REF_H=1062` 标定。`detect_objects` 若 `H0!=1062`，先 `cv2.resize` 到比例宽度、高度 1062 检测，再用 `sx=W0/Wn, sy=H0/1062` 把 bbox/center/polygon/bays 坐标乘回、`area_px` 除以 `sx*sy`。800×450 原图直接检测会漏掉治具和翻转电机。
- 黄桌分割：`hsv` beige H(10..35) S(25..110) V(120..245)，close 9×9 + open 5×5；先找最大轮廓做长轴朝向门槛（高≥宽×0.8 或面积≥6% 图面）；再合并同列附近米色轮廓（x 中心在主 bbox±25% 内、纵向间距≤0.5×主高、面积≥max(500, 0.0006*W*H)），`convexHull` 作为黄桌；返回 `method:'hsv_beige_contours_union'`。只取最大轮廓会让下半治具落在桌面掩膜外。
- 灰桌：冷灰 H(90..120) S(8..95) V(55..245)，close 11×11 + open 7×7；若黄桌已检出，把黄桌 x0 右侧清零，限制灰桌在左侧。
- 暗物体：`_find_dark_boxes` HSV V≤85 后先用 `cv2.connectedComponents` 找出贴在图像四边的暗色连通域并从 dark 掩膜删除（去背景），再 close/open 5×5。
- 翻转电机：暗块尺寸约 45..165×35..135 宽高、面积门槛 `max(500, 0.0004*W*H)`、长宽比 0.65..2.3；排除贴图像边的 bbox、排除黄桌掩膜内、排除黄桌中心右侧；取面积前 2 个按 y 排序映射 `flipN`(上)/`flipS`(下)。
- 金属叉：在机体右侧 ROI `x+w-5 .. x+w+max(40,w*2.4)`，低饱和高亮 `S<70, V>80..245`，close 5×5，选面积大且横向延伸的轮廓，返回轮廓质心和最右点。
- 方盘：在黄桌凸包腐蚀 25px 内的暗色 box 中筛 `82<=w<=125, 105<=h<=165, 0.58<=w/h<=0.95, 5000<=area<=15000`（这是 12 槽方盘的 2×6 视觉排布）；按中心 y 在黄桌中线之上映射 `L_tab1`、之下映射 `R_tab1`。
- Tray盘：同一黄桌内部暗色 box 中筛 `w>=170, 100<=h<=260, 1.0<=w/h<=2.2, area>=18000`（MOD30 3×10 大网格）；按 y 排序输出 `tray_1…`。
- 治具：用黄桌凸包腐蚀 25px 取内部暗块，先**剔除方盘/Tray 网格 box**（否则旁边方盘会和治具暗块并进同一簇，bbox 宽近 2 倍）并过滤 `area<400`，再 `_cluster_boxes(gap=30)`；治具簇过滤 `50<=w<=270, 100<=h<=330, 3000<=area_sum<=34000`；上下映射 `toolchanger_L/R`。实测 800×450 浅底 topall：治具 `toolchanger_L [414,84,32,83]`、`toolchanger_R [414,277,32,89]`，方盘 `L_tab1 [452,97,41,56]`、`R_tab1 [452,297,41,56]`，Tray `tray_1 [401,191,99,68]`，`counts` 为 2 桌/2 翻转电机/2 治具/2 方盘/1 Tray。高俯视/旧机位帧的像素尺度不同，不要拿 800×450 的 bbox 当通用门槛。
- 局限：校准视角是 topall 高俯视；被机械臂遮挡、画面裁切（top/topcam）可能少检/空列表；页面刚加载机械臂动画帧也会少检，等稳定再验收。`bays` 只是 bbox 竖向三等分，不是工位独立检测。

## 页面接线
- `space_tray_scene_page.py`：`_VCAM` 加 `topall:null`；`camPresetPose` 加 topall 分支；工具栏加 `bObjVis`（🔍 对象识别）；handler 取 `window.__S.viewFrame('topall',800,450)`，POST `/space/tray/scene/object_vision`，把结果存 `window.__OBJ_VISION` 并更新 `statEl`。
- `renderViewFrame` 最大尺寸被夹到 `W≤800,H≤450`；想高清只能改上限，注意别影响其他视角。
- 测试：直接 POST 已保存的稳定 topall 800×450 帧，检查 `counts` 与 `pans/trays`；浏览器等场景加载稳定后点 `🔍 对象识别` 看 `window.__OBJ_VISION.counts` 与 statEl 文案。页面未稳定时先等场景就绪再取。

## 执行服务实现
- `space_exec_service.py` action 分支归一化：`load_red / load_green / vision / load_model / load_intact / flip / handover / toolchange / stop / reset`；`flip` 必须是独立分支，且从 `load_green` 别名元组删除。
- `space_orchestrator_service.py::_sequence` 映射：`flip, flip_motor, set_flip, flip_theta, 翻转电机` → `[("flip","flip")]`；`handover, swap_pan, change_pan, 换盘` → handover；`toolchange, change_tool, tool_change, 换夹, 换吸盘` → toolchange；green 别名不要再包含 flip。
- `orchestrate_api` 提取 `extra={theta,deg,side,sides,target_type,target}`；`_run_task` 增加 `params` 并写入 exec body（仅 load_* 才写 limit）；stage 结果白名单追加 `theta, units, skipped, detail, state`。
- 页面 `_execSceneCmd` action 分支：
  - `flip`：`setFlipTheta(d)`，d 夹在 0..180，返回 `units` 列表。
  - `handover`：`await runHandover()`；`runHandover` 所有路径都要 `return {ok, skipped, ...}`，无空盘 `skipped:true`。
  - `toolchange`：`sides` 数组、`target_type` 映射 `S→single,Q→ee4,T→thin`；`toolChange` 目标同当前直接返回。
  - `load_red/load_green`：调用 `runRedLoad/runFlipLoad`，返回 done/total/limit/stat/err。
- 边界：页面命令通道是仿真场景；真机执行不在这个通道内。`real_motion:true` 保持 403 规则。

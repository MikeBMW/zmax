# /space/tray/scene 单文件场景页: 调用链 · 行数构成 · 断点

文件: `tools/space_tray_scene_page.py`（单文件 = Python 后端 + 内嵌整页 HTML/JS 字符串）。行数以当前文件实测为准（`wc -l` + 按区块脚本计数），下面给锚点函数/特征串，不依赖绝对行号。

## 行数构成（为什么 8000+ 行）
- 结构三段: Python 后端（`SCENE_HTML` 定义之前，约 1100 行）→ `SCENE_HTML = r"""…"""`（约 6900 行：顶部 HTML+CSS 约 180 行 + 前端 JS 约 6700 行，含 200+ 个 `function`、几十处 `fetch(`）→ 出口函数 `page_bytes/scene_bytes/plan_bytes/ik_bytes/three_js_bytes` + `__main__` 自检（约 60 行）。
- 长出来的四类机制: ①双语言塞一个文件（前端当字符串内嵌、无构建）②没有 3D 资产，桌/盘/30 槽/模块/小车/架子车/臂段全按 SPEC 毫米值用 Box/Cylinder 代码拼 ③一页兼任人机界面+调试台（点动、IK、播放、流形安全通道、YOLO 视觉、红色上下料、INTACT+SmolVLA 两套在环循环、录制回放、外部指令轮询）④长期迭代叠层（注释里大量“旧版…改为…”，旧路径与旧规划保留）。
- 自检/文档可能过期: `__main__` 的 `assert pl["n"] == 24` 与实际不符（现配置实跑 n=114，每侧 57 = 48 mod(24 上料 + 24 倒盘) + 8 pan + 1 tray；`reach_max_mm=1208.2`、`summary_t_s=391.5`、`tray.mods_total=24`）；docstring 写“每侧 180 件”也与现配置不符。解释/排障前先实跑 `plan_payload()` 取真值，并明说自检过期。

## 数据从哪来（Python 侧）
- `scene_payload()`：拼整页 `scene.json`，真源 = 8797 `/api/place_cells`（`place_cells()`，30s 缓存，失败直接报错不造数）+ 8797 `/api/urdf`（`space_arm_page.get_urdf()`）+ `zmax_data/ss_live/ar_mj_q.json`（`arm_joints()`）+ `zmax_data/space_tray_scene_home.json`（`load_home_pose()/save_home_pose()`）+ 各页 SPEC（`space_{table,tray,pan,cart,rack}_page.SPEC`）；每个对象带 `src` 自证。
- `plan_payload()` → `_side_plan(d, side)` 左右各一份: steps 每步带 kind/phase/wps（件 6 航点、盘 8 点过顶）/t_s；返回 `n/sides/n_mod/n_mod_load/n_mod_back/n_pan/n_tray/reach_max_mm/summary_t_s`（两侧取 max，非相加）/`note`。
- `ik_bytes()`: 优先读预解缓存 `zmax_data/space_tray_scene_ik.json`，不在 HTTP 里现解。
- `corridor_*`: 安全通道求解走 `/space/manifold` 流形服务。
- `space_server.py` 路由: `/space/tray/scene`→`page_bytes` · `/scene.json`→`scene_bytes` · `/plan.json`→`plan_payload` · `/ik.json`→`ik_bytes` · `/three.module.js`→`three_js_bytes` · POST `/home`→`save_home_pose`。

## 页面怎么画（`SCENE_HTML` 内 JS）
- `import * as THREE from .../three.module.js`（自托管 r160，`WebGLRenderer`），失败/取数失败红字停页。
- 启动 `fetch('/space/tray/scene/scene.json')` → `D` → 建地面/桌/料盘槽/方盘+模块/架子车/箱体/两臂（`buildArm(k, a.q_rad, a.base_mm)`，两臂座右(0,0,0)/左(0,500,0)）→ `armPoints/updateArm`（6 轴 Rodrigues 正运动学 7 点）→ `draw()`。
- 播放: `loadPlan()` 取 plan+ik → `applyPlan()` 建 `SIDES` → `playPlan()` 起 rAF `tick` 推进关键帧；另有看门狗定时器防隐藏标签页卡死。
- 轮询/回推: `_pollCmd` 每 80ms 拉 `cmd.json`；`_pushState` 每 250ms POST `/arm_state`；另读 `anim_state.json` / `step_state.json`。

## 动作怎么下发（全部收口到 `arm.q → updateArm → draw`）
1. 手动 J1–J6: `jog()` → `__S.setArmQ()` → `updateArm` → `draw`（纯浏览器内，不发请求）。
2. 播放计划: tick 推进 IK 关键帧；安全段每拍 `execCorrectTick` → POST `/exec_correct`；每步 `execPrefetchSide` → POST `/exec_corridor`。
3. 模型在环: `runIntactLoad` / `runModelLoad` 渲染帧 → POST `/intact_action`（服务端 `space_intact_bridge.py`）或 `/smolvla_action`（`space_smolvla_bridge.py`）→ `_intactStep` / smolvla 驱动算 q → `_driveQ(side, qGoal, ms)` 插值 → `setArmQ` → `updateArm` → `draw`。
4. 外部/远程指令: 服务端 cmd 队列 → `_pollCmd` → `_execSceneCmd` 分发（nav: move/swap/load_blue/unload_red；action: stop/reset/vision/load_model/load_intact/load_red/load_green）→ `cmd_ack` running/done。
- 以上只驱动页面里的仿真臂（`real_send=false`）；真机下发走 8793 授权入口，不在此文件。

## 断点为什么不停（排障顺序）
1. **先看断点打在哪一行**: workspaceStorage 的 `state.vscdb`（`ItemTable` 键 `debug.breakpoint`，JSON 数组 `uri.fsPath` + `lineNumber`）直读用户实际断点。
2. **内嵌字符串断不进**: `SCENE_HTML` 字符串区间内的行号不是 Python 语句，debugpy 静默忽略；Python 只能断在字符串之前（约 1100 行内）或出口函数（约 7979 之后）；JS 用浏览器 F12。
3. **触发路径不对**: 打开页面只请求 `scene.json` → 只跑 `scene_payload`；`plan_payload` 只有请求 `/space/tray/scene/plan.json`（或点“完整动作”类按钮）才执行 ⇒ 要一开页就停，断点挪到 `scene_payload` 首行。
4. **常驻 8888 不带 debugpy**: 在 `.vscode/launch.json` 加一条调试配置，program=`space_server.py`、换一个空闲端口（如 18890，`PYTHONPATH=<repo>/src:<repo>/tools`），不动 8888；起后先 curl 该端口 `/healthz` 与页面确认 200，再下断点。
5. **命中的证据**: debugpy 命中断点会挂起进程全部线程 ⇒ 同端口连 `/healthz` 也超时（`code:000`）；用 curl 触发对应 URL，请求会一直挂着直到按 F5 继续 —— 这是“已停在断点”，不是服务挂了。

# 场景页安全通道预测与流形引擎分层

## 一句话口径
场景页动作前画的「安全通道」是：
1. `task_plan/action_seq` 给出下一拍动作；
2. `task_ik/arm_batch|arm_traj` 给出这一拍真实关节 `qs` / TCP 轨迹；
3. 页面把这一拍真实 `qs` 的 FK TCP 点（单向）发给 `space_manifold_service.post_plan`，由 `_fixed_corridor()` 算通道几何和间隙。

`_fixed_corridor` 是纯几何计算（点到 432 个模块盒 Minkowski 距离），不是学习型/神经流形预测。未来动作/轨迹不来自这个服务。

## 服务分层（同一 8888 /space/manifold）
- 实际未来轨迹：`/space/plan/task_plan`（`space_tray_action_plan.py::action_sequence`）、`/space/plan/task_ik`（`space_tray_scene_traj.py::arm_batch/arm_traj`），与 manifold 模块无调用关系。
- 几何安全通道：`/space/manifold/api/v1/manifold/plan`，body 带 `waypoints` → `space_manifold_service.post_plan` 走 `_fixed_corridor(P_in, env_mm)`；中心线不松弛、`moved_mm=0`、`metrics.fixed_centerline=true`，返回 `trajectory[{x,y,z,s,radius}]`、`metrics.pass/min_clearance_mm`。
- 旧六航点通道：同接口不带 `waypoints` 时走 `_corridor → solve_corridor`，是固定 start+up/pick/lift/over/place/retreat 的几何斥力松弛，不是当前 `qs` 预测。
- 流形度规单拍纠偏：`post_correct`（`:377`）用 `W=diag(1/σr²,1/σr²,1/σa²)`、`natural_gradient` 与 `rate_cap=2mm` 计算下一拍修正量，能量 `V=0.5eᵀWe+0.5(|F|/Fgate)²`；这是通道参考点纠偏，不是未来轨迹预测。
- 11D 势场/自然梯度（调试/可视化）：`debug_state`（`:1962`）通过 `_metric_field` 调 `src/lerobot/manifold/core/metric_field.py::MetricField`，势函数 `phi_at` + 中心差分 `∇Φ` + `g⁻¹∇Φ`；使用 `space_manifold_hmi_page.series_payload()` 的 74 步契约轨迹，不是场景页 `arm_batch` 的 `qs`。
- 训练层 `lerobot.manifold.manifold_engine.ManifoldEngine` 不在 `space_manifold_service.py` 中（该服务只依赖 NumPy，不导入 torch）。

## 页面渲染与裁剪（最终规则）
- 预生成时机：`space_tray_scene_page.py::_flipArmTo` 在拿到本次实际 `qs`（含桥接前缀）之后、首次 `updateArm`/动画之前调用 `_pregenFutureCorridorQs(ctx.side, qs, ctx, arm, tag)`；不在 `_execActionSeq` 外层按整轮 moves 预生成。这样 action_seq 正常路径、左臂本地回退、右臂路径全部覆盖。
- 一次性单向：每次只发送当前一拍 move 的实际 `qs` 轨迹；回程在下一拍再生成，不会把往返叠在同一张通道图。
- 双臂独立：`FUTURE_CORR_GRP.{R,L}` 两个 Group；状态在 `window.__FUTURE_CORR_STATES.{R,L}`；R 紫色 `0x7c3aed`，L 紫红 `0xd946ef`；`_drawFutureCorridor(d)` 只清自己 side；`_corrPieceStart`/手动 feed 的 `CORR` 与 future 分组隔离。
- 只留前方：`_flipArmTo` 每次 `updateArm` 后（fast/tail/最终帧也包含）调用 `window.__FUTURE_CORR_TRIM(side, tcp)`；按当前 TCP 投影弧长推进，`progress = max(progress, sProj)` 单调；对 TubeGeometry.index 用 `drawRange` 裁掉已走过段，Line 用 `arc>=progress` 起点，隐藏已越过的箭头和终点球；`hidden=true` 时全部 `drawRange` 归零。
- 初始 trim 传 `path[0]`（通道起点），不要传可能陈旧的 `arm.tcp`，否则左手通道可能刚画出来就被裁没。
- 方向引导：`_drawFutureCorridor` 沿前方路径放白色 `ConeGeometry` 箭头（约每 140mm 一枚、最多 8；`setFromUnitVectors` 把 +Y 对齐切线），朝 goal；不画起点球；进度越过即隐藏。
- 动作序列开始重置该侧实际轨迹 `TRACE_GRP`；`resetScene()` 清空 trace 和两侧 future corridor。

## 安全联锁：动态障碍物急停（页面级）
- 接口：`window.__SAFETY_ADD_OBSTACLE({id,xyz:[x,y,z],size:[L,W,H]})` 或 `{min,max}`；画红色半透明障碍盒，登记到 `window.__SAFETY_OBSTACLES`。
- 判定：对剩余前方通道线段按 2mm 步长采样（不要只查 `pts` 稀疏点），命中或当前有动作/通道时置 `__SAFETY_GATE.blocked=true`，关闭 `REDLOAD/FLIPLOAD/PLAY` 并 `ESTOP=true`；原因带 sides `R/L`。`checkCollisions` 的自动解除条件必须包含 `!__SAFETY_GATE.blocked`，否则 250ms 自检会立刻把急停清掉。
- 相关 API：`__SAFETY_CLOSE_CORRIDOR(reason)` 手动关通道并急停；`__SAFETY_REMOVE_OBSTACLE(id)`；`__SAFETY_CLEAR_OBSTACLES(true)` 清障碍与闸门；`__SAFETY_STATUS()` 返回 `{gate,obstacles,estop,active,corridors}`。`resetScene()` 调用清除；`_flipArmTo` 在预生成通道后检查已登记障碍，命中直接取消。
- 该联锁是全局双臂/页面动作层；**只停左臂**的场景（见下节）不要走全局 `ESTOP`。

## 操作女工接近左桌联锁（只停左臂）
- 模型真源：`/space/operator.json` / `tools/space_operator_page.py::SPEC`（H=1600, headH=200, chin=1400, shY=1330, shW=370, waistY=1000, waistW=230, hipY=860, hipW=340, crotch=760, kneeY=455, ankleY=75, footL=95, elbowY=1040, wristY=800, chestD=210, waistD=170, hipD=240）。场景页用 Three.js 拼橙色反光背心+深蓝裤的简笔 3D 女工，头顶 CanvasTexture 名牌。
- 位置：前黄桌 +Y 侧（左臂 L 一侧），`x=530`，`y` 从 `startY=1500` 走到 `nearY=1180`，脚底 `floorZ=-750`；面朝 -Y（旋转 Z 轴平滑转向），地面红色警戒区覆盖 `x[290,770] y[1055,1335]`。
- 时间：`cycleMs=10000` = 接近 `2800` + 靠桌 `1400` + 后退 `2800` + 等待 `3000` ms；接近到 `y<=1230` 触发，每次周期只触发一次。
- 触发动作：`__OPERATOR_ALARM_L=true`、`__ARM_SAFETY.L=true`、调用 `__FUTURE_CORR_CLEAR_SIDE('L')`（保留 R 通道），记录事件；报警灯/名牌/顶部状态条变红；**不动右臂、不使用全局 `ESTOP`、不停止 `REDLOAD/FLIPLOAD` 全局标志**。
- 运动守卫：`_flipArmTo` 开头与预生成后、`_armAnim` 每帧回调、tail 补齐循环、`_driveQ` 起始与每帧都检查 `side==='L' && window.__ARM_SAFETY.L`，命中抛 `{cancel:true,safety:true,side:'L'}`；当前左臂立刻冻结，后续左臂动作拒绝。
- 控制台：`__OPERATOR_STATUS()` 返回 `{enabled,page,latch,alarm_l,arm_safety_L,near_count,alarm_count,phase,left_corridor,right_corridor,events}`；`__OPERATOR_RESET()` 清联锁并重启 10s 周期；`__OPERATOR_SET(false|true)` 开关；`__OPERATOR_DEBUG.trigger()` 强触一次用于取证。`resetScene()` 已调用 `__OPERATOR_RESET()`。
- 验证：按 `/tmp/fresh_proxy.py` 打开新页并等待初始化完成（轮询 `__TSC.renderer` / `__OPERATOR_STATUS`，勿过早判 undefined）；`__FUTURE_CORR_SHOW` 合成 L/R 通道后触发 → L=null、R 仍在；`__SCENE_CMD.drive('L', q, 60)` reject、`drive('R', q, 60)` resolve；`__OPERATOR_RESET()` 后 `latch=false/alarm_l=false/arm_safety_L=false`。

## 断点位置（行号以当前文件为准，函数名更稳）
服务端：`/home/ubuntu/zmax/tools/space_manifold_service.py`
- `:296 post_plan`；`:299 wp_in = ...`（条件 `bool(body.get("waypoints"))` 只命场景预测）；`:319/:334 if P_in is not None`；`:335 _fixed_corridor(...)`。
- `:182 _fixed_corridor`：`:203 _obstacles`、`:210-214` 盒面距离/`dmin`、`:226-238` arc/metrics、`:239` return。
- `:359` 响应（`corridor_id/status/trajectory/metrics/solve_ms`）。
- 旧通道：`:337 _corridor`，`:163 _corridor`，`:69 solve_corridor`，障碍 `:51 _obstacles`。
- 纠偏/流形：`:377 post_correct`（`:444 e`、`:446 W`、`:454 natural gradient`、`:468 rate cap`、`:472 V`）；`:1962 debug_state`（`:1941 _metric_field`、`:1979 phi_at`、`:1987 grad`）。
- 路由：`tools/space_server.py:751 _MF.dispatch("POST", sub, body)` 或 `space_manifold_service.py:558 dispatch`、`:565 post_plan(body)`。

前端：`/home/ubuntu/zmax/tools/space_tray_scene_page.py`
- `_flipArmTo` 内 `await _pregenFutureCorridorQs(...)`（当前在 `:7396` 附近）。
- `_pregenFutureCorridorQs`（`:7700` 附近）、`_pregenFutureCorridorSubmit`（`:7631` 附近）、fetch `/space/manifold/api/v1/manifold/plan`（`:7645` 附近）。
- `_drawFutureCorridor`（`:9923` 附近）、`__FUTURE_CORR_TRIM`（`:9998` 附近）、`_futureCorrProject`（`:9981` 附近）。
- 浏览器 JS 断点在 Chrome DevTools，不是 VSCode Python 断点。

## 验证与坑
- 页面模板改完：`py_compile` → 从 `page_bytes()` 抽 `<script>` 存 `.mjs` 跑 `node --check`（必过；`.js` 可能漏模块语法）。
- 页面合成测试（temp 只读 proxy 的浏览器控制台）：`window.__FUTURE_CORR_SHOW({ok:true, side:'R', future:true, path:[[0,0,200],...], goal:[...], metrics:{env_mm:20}, near_obstacles:[]})`；读 `__FUTURE_CORR_STATES.R/L` 的 `tube.geometry.drawRange`、`thin.geometry.drawRange`、`goalMk.visible`、`arrows[].s/mesh.visible`。
- 300mm 合成路径验收：2 箭头在 127.7/255.3mm 朝前；trim 150mm 后第 1 箭头隐藏、第 2 仍显示、tube 288/576；trim 回 50mm 进度不回退；trim 300mm 后 tube/line/goal/箭头全隐藏或归零；R/L 同时显示时互不影响。
- 服务直调：`space_manifold_service.post_plan({waypoints:pts, env_mm:20})` 或 `dispatch('POST','/plan',...)`；核对 `trajectory` 与输入中心线逐点一致（maxdiff 0）、`metrics.fixed_centerline=true`、`moved_mm=0`。首次调用会建 `_obstacles` 缓存约 3s，热态 600 点约 14ms；现场 8888 进程热后正常。
- 页面请求有 8s AbortController；断点停超过 8s 会 abort，画面看似“没生成”，调试服务逻辑用 `manifold_plan_debug.py` / `manifold_correct_debug.py` 或临时调大超时。
- `SCENE_HTML` 与 `space_manifold_service` 都是 8888 进程 import 期缓存；改完必须重启 8888（VSCode 调试会话 / systemd）并强刷页面。旧进程收到 `waypoints` 会回 400 `Config not found: None`，不要误判新代码失败。`/tmp/fresh_proxy.py` 若缓存首次页面也要重启反代再读。

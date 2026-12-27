# 场景页操作女工与安全通道联锁

适用：`/space/tray/scene_marvin_900_state` 页面内的操作女工、安全报警、安全通道截断与单臂等待/恢复。

## 1. 事件驱动，不是周期定时器
- 只在 `runTraySwap()`（教师 tray 满换盘）或状态空间 `tray_swap` 动作里调用 `__OPERATOR_ON_TRAY_SWAP()`；平时女工在远处 `y=1500` 待命。
- 禁止每 10 秒 `setInterval` 循环接近：持续报警会让左臂无法完成动作，右臂也会被关联流程拖停。
- 一次换 tray 盘 = 一次事件：接近 2.2s → 靠桌停留（证据驱动）→ 远离 2.2s → 完全远离后自动释放。`y≤1230` 触发报警，`phase='idle'` 表示远离完成；重复触发直接 coalesce，不排队。
- 🔴 **靠桌停留不能固定时间到就走**：用户需要先看到「左侧半段截断安全通道已画出」且「左臂已停在通道尽头」，再让女工离开。`phase==='near'` 的退出条件：至少停留 4s，并且已观察到 `__FUTURE_CORR_TRUNC.L.truncated=true` 且 `__OPERATOR_LEFT_SAFE_STOP.waiting=true`，两项满足后再保持 `observeHoldMs=3000` 才转 `retreat`；无左臂动作时 `nearMaxMs=20000` 兜底离开，避免永久卡死。
- 证据写入：`_waitOperatorCorridorClear()` 在 `side==='L'` 且 `_opBlockingNow()` 时置 `window.__OPERATOR_LEFT_SAFE_STOP={waiting:true, at, tcp, corridor_truncated, cut_mm, full_mm, corridor_id}`，释放时置 `waiting=false` 并记 `last_stop`；`_opTick` 在 `approach/near` 阶段记录 `OPW.corrSeenAt/stopSeenAt`，并向 `OPW.events` 写 `truncated_corridor_observed`、`left_arm_stopped_at_truncated_corridor`、`operator_retreat_after_safe_stop_seen`。`__OPERATOR_STATUS()` 暴露 `corr_seen/stop_seen/left_safe_stop`；验收必须确认 stop 事件时间早于 retreat，且 retreat 前保持 ≥3s 观察窗。
- `runTraySwap()` **不要 await 女工远离**：换盘结束后教师/状态空间流程继续；左臂在截断通道尽头等待，右臂正常执行。`__OPERATOR_WAIT_CLEAR()` 只保留给手动测试/调试，不再作为换盘流程的阻塞条件。

## 2. 女工建模与位置
- 几何取 `/space/operator` 的 SPEC（身高 1600、头高 200、肩宽 370、腰宽 230、臀宽 340、腿根 760、臂 1330→1040→800），不要自造比例；橙色反光背心 + 深蓝裤 + 黑鞋，头顶 Canvas Sprite 名牌。
- 放在左臂（L）侧前黄桌 +Y 端桌旁：`x=530`、`startY=1500`、`nearY=1180`、`triggerY=1230`、脚底 `z=-750`。
- 🔴 初始/待命朝向必须是 `OPW.idleYaw=+Math.PI/2`：脸部几何（眼/鼻）建在局部 `-Y`，绕 Z 转 +90° 后世界方向 `+X`，与机器人前脸（圆眼/胸前面板 +X）同向；默认相机 yaw=-52° 位于 +X/-Y 侧，因此这是面向屏幕外/相机侧的初始姿态。`rotation.z=Math.PI` 会让脸朝 +Y（背对相机）—用户不接受。接近/靠桌期 `yaw=0` 面向桌子 `-Y`；后退结束回到 `idleYaw`；`__OPERATOR_RESET()`、`__OPERATOR_SET(true)`、初始化都必须写回 `idleYaw`。
- 女工脚底/身体要在页面 `_CORNERS` 遍历范围内，或标记 `userData.noFit` 后自行控制可见性；名牌 Sprite 不影响 fit。

## 3. 报警状态与联锁范围
- 触发报警时只影响左臂：置 `OPW.latch=true`、`window.__OPERATOR_ALARM_L=true`、`window.__ARM_SAFETY.L=true`；**不要清掉已画的安全通道/完整路径快照，不要用全局 `ESTOP`、`PLAY.on=false`、`REDLOAD.on=false` 停女工报警**。
- `__ARM_SAFETY.L` 仅用于拒绝手动关节 `_driveQ` 的左臂指令；自动轨迹 `_flipArmTo` **不得**因 `__ARM_SAFETY.L` 抛 `{cancel:true}`，它走下一节的通道截断/等待/恢复逻辑，否则整条动作被取消、机器人无法继续。
- 女工完全远离后的 `_opReleaseLatch()`：清 `latch`、`__OPERATOR_ALARM_L`、`__ARM_SAFETY.L`、恢复名牌/横幅，resolve `OPW.waiters`。没有自动释放路径就是“机器人不能工作”的根因。
- `resetScene()` / `__OPERATOR_RESET()` 必须把女工放回远处、清联锁和等待者。

## 4. 左臂安全通道截断 → 尽头等待 → 恢复完整
- `window.__OPERATOR_GET_BLOCKER()` 在 `OPW.phase!=='idle'` 且启用时返回 `{active:true, phase, x, y, z0, z1, radius:420, max_seg_mm:160, latch}`；空闲/禁用返回 null。
- `_pregenFutureCorridorSubmit()` 拿到 manifold 服务返回的完整 `trajectory` 后：
  - 仅当 `side==='L'` 且 `_opBlockingNow()` 为真时调用 `_futureTruncateForOperator('L', path, d, raw)`；`side==='R'` 永不截断。
  - 截断点 = `min(160mm, 路径首次进入距女工水平 420mm 包络前的点)`；取路径弧长上该点生成短 `path`，写入 `__FUTURE_CORR_TRUNC.L`；完整路径/完整图形快照存入 `__FUTURE_CORR_FULL.L`。
  - 画出的 `d.path` 是短通道，`d.truncated=true`；`d.metrics` 追加 `operator_truncated/operator_cut_mm/operator_full_len_mm/operator_cut_frac/operator_cut_arm_frac/operator_cut_q_index`；`window.__FUTURE_CORR_LAST` 带 `truncated/operator_cut_mm/operator_full_len_mm`。
  - 若女工未阻塞或完整路径本来不超过 160mm：清 `__FUTURE_CORR_TRUNC.L`，但仍把完整路径快照存 `__FUTURE_CORR_FULL.L`，供动作途中暂停后恢复重画。
- 截断进度映射：`_futureTruncateForOperator` 将截断端点投影到原始 TCP 折线 `raw` 的弧长，得到 `cutQIndex = segmentIndex + fraction`；`_flipArmTo` 用 `qs` 的 `segCum` 把 `cutQIndex` 换成动画参数 `tk`。**不要用原始点索引比例或 `cutS/total` 直接当动画进度**：点索引会在长段上过冲，弧长比例在非匀速关节插值下也不准。
- 通道显示：`_drawFutureCorridor` 记录 `st.truncated`；`__FUTURE_CORR_TRIM` 对截断通道把裁剪上限设为 `0.88*total` 且 `hidden=false`，这样左臂走到短通道尽头停住时，通道末端和终点标记仍保留可见；完整恢复后清 `truncated`，按正常 `progress>=total` 隐藏。
- `window.__FUTURE_CORR_RESTORE_FULL(side, tcp)`：用 `__FUTURE_CORR_FULL[side]` 重画完整通道、按当前 TCP 重新裁剪、清 `__FUTURE_CORR_TRUNC[side]`，并把 `__FUTURE_CORR_LAST` 标 `restored_full:true`。

## 4b. 安全墙 (禁止通行, 用户口径: 「在安全通道上画一堵安全墙, 禁止通行」)
- 截断通道绘制 (`_drawFutureCorridor` 里 `d.truncated`) 时，在截断点 `goalPos` 处用 `_opSafetyWallMesh(side, pEnd, dir, total)` 立墙并 `grp.add`：法线沿通道末段切线（朝向原路径），尺寸 `clamp(total*0.35+120, 150, 320)mm`，红面 opacity 0.34 + 红描边 + 3 条黄色斜条纹 + Canvas Sprite 字牌「⛔ 安全墙 · 禁止通行」（在墙上 +0.62×size 高度）。
- 墙挂在该侧 `FUTURE_CORR_GRP[side]` 内，所以 `_futureCorrClearSide(side)` 自动随通道清理；`st.wall` 存引用，`__FUTURE_CORR_TRIM` 里 `if(st.wall) st.wall.visible=!st.hidden` 保证被裁剪隐藏时墙也隐藏。
- **动作途中女工突然接近**（未截断规划，`_waitOperatorCorridorClear` 里 `_blocked0 && side==='L'` 分支）：若 `tp` 有值且 `!(st && st.wall)` 也补插同款墙，位置取左臂当前 `arm.tcp`，方向取通道状态 `st.pts` 上离 tcp 最近点的邻段切线（无则不 `(0,-1,0)`）；此时 `st` 可能已为 null（通道被清），必须同时判 `tp` 和容错 `st`（早期只判 `st && !st.wall` 时 mid-motion 永远不触发）。
- 取证字段 `window.__SAFETY_WALL = {side, at, point, dir, size_mm, mid_motion, cut_mm, full_mm, text}`；mid-motion 时 `cutoff_by_arm:true`。
- 验收 (18777 proxy + 浏览器)：`__OPERATOR_ON_TRAY_SWAP()` + `__FUTURE_CORR_PREVIEW_TEST('L', wp)` → `__SAFETY_WALL.mid_motion=false`、`state.truncated=true`、`st.wall` 有值、截图见红墙横在紫通道上；`__TRAY_TEST_FLIP('L',…)` 中途触发 `__OPERATOR_ON_TRAY_SWAP()` → `mid_motion:true`、`safeStop.waiting:true`；`__OPERATOR_WAIT_CLEAR` 后 `st.wall` 随通道清空、`phase=idle`。

## 5. `_flipArmTo` 等待与续行
- 预生成后读 `__FUTURE_CORR_TRUNC[side]` 的 `cutQIndex/cutArmFrac/cutFrac` 得到 `_opTruncArmFrac`（0..1）。
- 动画按段执行：从当前进度 `_prog0` 到 `_lim`（截断进度或 1）；到达 `_lim<1` 后调用 `_waitOperatorCorridorClear()`：每 100ms 查 `_opBlockingNow()` 且检查 `FLIPLOAD/REDLOAD` 取消令牌（最大 600 次兜底），随后 `__FUTURE_CORR_RESTORE_FULL(side, arm.tcp)`。然后循环继续把 `_prog0` 到 1 走完，最后才执行原有 tail 补齐和最终 `arm.q=qs[N-1]`。
- 动作途中女工突然接近（规划时未截断）：回调内 `ctx.side==='L' && _lim>=0.999 && _opBlockingNow()` 且当前无 truncated 状态时抛 `{opPauseNow:true}`，外层 catch 停在上一帧进度、调用 `_waitOperatorCorridorClear()` 等待恢复后从该断点续行；绝不能抛 `{cancel:true}` 结束动作。
- `__FAST_MOTION` 仅在左臂没有截断时允许整段跳转；截断动作必须走动画以真正停在短通道尽头。
- 右臂完全不读 `OPW/blocker` 截断逻辑，也不等待女工。

## 6. 障碍物急停联锁（独立路径）
- 用户突然加障碍 → `_safetyPathBlocked()` 按 2mm 步长扫描剩余预测通道（不是稀疏点）→ 命中即 `__FUTURE_CORR_CLEAR`、`__SAFETY_GATE.blocked=true`、清 PLAY/LOAD、`ESTOP=true`、HUD 显示；`checkCollisions` 的 250ms 自检不得自动解除。清除障碍/复位才恢复。空闲加障碍不能误停。
- 这条路径是全局安全闸；操作女工走截断/等待，两套状态分开，避免互相永久锁死。

## 7. 安全通道服务边界与挂载
- 预测通道服务 `SVC-ALG-CORRIDOR-01` 只挂 `VEH.5.435` 流形引擎；`/space/manifold/api/v1/manifold/plan` 的 `waypoints` 分支走 `_fixed_corridor`（固定中心线、不松弛、`moved_mm=0`），缺 cfg 自动补 `cfg_default`。
- 通道只做几何/纠偏，不做落槽；只画前方单向、逐拍裁剪、双臂独立分组。

## 8. 验证流程
1. `python3 -m py_compile tools/space_tray_scene_page.py`
2. 从 `page_bytes()` 提取每个 `<script>` 分别 `node --check`，rc 0。
3. 用 `/tmp/fresh_proxy.py`(18777) 看最新页面：该脚本在进程启动时 `import space_tray_scene_page`，**每次改源模板后 kill 旧 PID 再重启**，仅刷新页面拿不到新模块；验证结束 kill proxy 并确认无 18777。
4. 页面先轮询到 `window.__TSC.renderer` 和目标 API 就绪。
5. 截断规划验证：女工 active 时用 `__FUTURE_CORR_PREVIEW_TEST('L', waypoints)`，确认返回 `state.truncated=true` 且 `state.total=160`（完整>160）；同路径 `'R'` 必须 `truncated=false`、总长完整。女工 idle 时 L 也恢复完整。
6. 真实运动验证：先设 `window.__SERVER_TRAJ=false`（合成的无缓存目标否则单段 `arm_traj` 会等 6.5s 超时才回退本地，时序会被拉长），触发 `__OPERATOR_ON_TRAY_SWAP()` 后调 `__TRAY_TEST_FLIP('L',[x,y,z],{tag})` 并每 ~500ms 采样 `__OPERATOR_STATUS()/arm.tcp/__FUTURE_CORR_TRUNC.L/__FUTURE_CORR_STATES.L`：
   - 女工接近/靠桌阶段：L 通道状态 `truncated=true`、点数少、总长约 160mm；左臂走到截断尽头后 TCP 保持不变；
   - 女工 retreat 期间：TCP 仍停在尽头；
   - 女工 `phase='idle'` 后：`__FUTURE_CORR_TRUNC.L` 清空，完整通道恢复（点数/总长回到完整值、`truncated=false`），左臂继续到原目标，`ok=true`；
   - 同窗口 `__TRAY_TEST_FLIP('R', ...)`：通道不截断、右臂连续移动不等待。
7. 空闲 4s：`alarm_count` 不增长、`phase='idle'`、`y=1500`。
8. 朝向验收：初始/待命 `__OPERATOR_STATUS()` 为 `yaw_deg=90`、`idle_yaw_deg=90`、`face_dir=[1,0]`；触发接近到 `phase='near'` 后 `yaw_deg≈0`、`face_dir≈[0,-1]`；`__OPERATOR_RESET()` 后回到 `yaw=90/face_dir=[1,0]`。必要时截图/投影确认脸部特征朝屏幕外侧，不要只看 rotation 数值。
8b. 证据驱动停留验收：采 `__OPERATOR_STATUS()` 应看到 `phase='near'` 持续到 `corr_seen/stop_seen` 均为 true，并在 `stop_seen` 后至少 3s 才进入 `retreat`；同时 `events` 顺序为 `truncated_corridor_observed` → `left_arm_stopped_at_truncated_corridor` → `operator_retreat_after_safe_stop_seen` → `operator_far_release_left_arm`。
9. 结束 kill 18777 proxy；不重启 8888，除非用户点名。

## 9. 常用 API
- `window.__OPERATOR_ON_TRAY_SWAP(reason)`：开始一次换 tray 盘接近（幂等 coalesce）
- `window.__OPERATOR_WAIT_CLEAR(ms)`：等待本次事件完全结束（测试用）
- `window.__OPERATOR_STATUS()`：`phase/y/latch/alarm_l/arm_safety_L/operator_block_L/swap_count/alarm_count/near_ms/events/idle_yaw_deg/yaw_deg/face_dir`
- `window.__OPERATOR_GET_BLOCKER()`：女工 active 时返回截断所需几何/时长参数，空闲返回 null
- `window.__OPERATOR_SET(false|true)`、`window.__OPERATOR_RESET()`、`window.__OPERATOR_DEBUG`
- `window.__FUTURE_CORR_TRUNC`、`window.__FUTURE_CORR_FULL`、`window.__FUTURE_CORR_RESTORE_FULL(side,tcp)`
- `window.__FUTURE_CORR_PREVIEW_TEST(side, waypoints, tag)`、`window.__TRAY_TEST_FLIP(side, target, opts)`（调试/验收用）
- `window.__FUTURE_CORR_CLEAR_SIDE('L'|'R')`、`window.__FUTURE_CORR_SHOW`、`window.__FUTURE_CORR_TRIM`、`window.__FUTURE_CORR_LAST`

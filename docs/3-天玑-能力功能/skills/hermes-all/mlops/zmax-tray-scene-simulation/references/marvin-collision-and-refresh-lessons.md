# Marvin 7轴臂避障/碰撞/刷新 教训 (2026-12-28)

## 刷新页面=回到初始状态
- 手动刷新(非点「融合7盘」自动开跑)时, 页面 boot 350ms 后查 `/space/state-space/runtime`, `job.running` 就 POST `/space/state-space/runtime/stop {abort_scene:true}` 并停本地教师流程。原来服务端 job 继续跑, 新页面直接被下发中段指令。

## 碰撞三根因
1. `MV_OBS` 只取翻转电机**低座+轴毂**盒(与 6 轴规划器 RIGID `翻转电机·低座/轴毂`同口径): 不能取 `u.group` 的长叉/夹爪网格 AABB —— 夹持位(模块中心)必被包住, 避障永远判穿入乱推。
2. 避障数值稳健: `mvSolveLin`/`mvNullVec`/所有候选必须校验 `isFinite`; `mvClearQ` 对 NaN q/样本返 `-1e6`(不能返 1e9, 会被当无穷大间隙接受 ⇒ `rig.q=NaN` ⇒ 整条7轴臂矩阵 NaN 不渲染=「7轴机器人不见了」); FOLLOW 解算前后非有限 q 回退上一帧。
3. 单臂不能自己回待机位: `finishSide` 的 `_busy` 必须含 `PLAY.on` 与 `__TEACHER_STATUS.on`; 否则右臂单吸盘先做完走 `_smoothArmsHome` 关节直线插值, 低位(z≈167.6) J1 画 200° 大圈从翻转电机前扫过(实测 Marvin clr=-1.1mm, IK 落后133mm)。`_smoothArmsHome` 改为: 竖直抬到安全高(≥420, 失败 +80/160/240) → 高处平移到待机位上方 → 垂直落下, 逐点 `_flipEvalIk` 且 `_flipClear≥PHYS.CLEAR_MIN`, 失败才退旧插值。

## 双臂互撞
- `mvClearQ` 把另一条7轴臂当障碍: `mvOtherArmSegs` 用对方 `mvCompute` 各关节原点连线 + `_MV_ARM_R=[55,55,50,45,38,32,25,18]` 做点到线段距离。
- 硬保护: 解算后若新间隙比上一帧更近且 <8mm, 保持上一帧姿态等对方让开, 超 1.2s 放行防死锁。
- 心跳 `mv.right/left.aa` = 双臂间距(mm)。

## 停顿根因(绿色翻面)
- `_flipArmTo` 原来每次动作前同步 await `/space/manifold plan`(实测 1000 点≈1.78s; 4吸盘绿翻面 20+动作 ⇒ 十几秒停顿; 黄色薄夹也每次 1.8~6s)。
- 改为仅 `ctx.side==='L' && _opBlockingNow()` 时同步, 其余后台算; 采样 `_sampleFuturePath(raw,8.0,500)`; `_pregenFutureCorridorSubmit` 用 `window.__FC_SEQ[side]` 序号丢弃迟到结果。

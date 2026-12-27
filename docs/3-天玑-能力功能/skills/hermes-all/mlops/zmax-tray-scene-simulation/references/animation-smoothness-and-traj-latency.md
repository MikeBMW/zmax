# 场景页机械臂动作「卡顿 / 瞬间移动」诊断与修复

适用于 /space/tray/scene_marvin_900_state 与 /space/state-space 的教师/融合摆盘动画。

## 先分清三类根因（顺序很重要）

1. **服务端规划阻塞导致页面回退本地同步规划**
   - 症状：偶发长时间停顿后动一下；/space/plan/health 反复出现 `ms≈4000 ok=false why timeout`，页面静默回退到 JS 本地规划（主线程被同步计算阻塞）。
   - 根：`space_tray_scene_traj._kin()` 每次 `arm_traj` 都调 `space_tray_scene_page.scene_payload()`；它内部 `place_cells()` 30s 缓存过期时去 8797 拉 `/api/place_cells`，实测 3.79s，直接吃光页面 4s 预算。
   - 修：`_kin()` 只缓存 `get_urdf()` 的 URDF（一次建 Kin），双臂 home/base 用本地 `arm_joints()`，不再走 `scene_payload()`；实测同一批真实请求从 4.1s 超时变为 0.26~1.1s 成功。
   - 页面 `timeout_s` 可留 6s、AbortController 6.5s，但不能代替上面的服务端修复。

2. **逐段时长单位错 → 微段被强制 50ms**
   - 页面 `_flipArmTo` 里 `Math.max(0.05, Math.max(dq/_FLIP_JSPEED_MAX, segLen/speed)*1000)` 实际是「每段最少 50ms」：服务端 167 个 10mm 微段 → 8.3s，268 段 → 13.4s 撞 12s 上限。
   - 修：`Math.max(2.0, Math.max(dq/_FLIP_JSPEED_MAX, segLen/speed)*1000)`；时长按关节限速 3.1rad/s + 线速度 1.7m/s 逐段计，总时长约 1.3~1.5s。
   - 不要只按总长度/总转角估一个总时长，圆弧段关节角速度不同会突然甩臂。

3. **显示帧率远低于轨迹采样率 → 看起来就是瞬间移动**（最容易被漏掉）
   - 用 30fps 录屏逐帧做灰度 diff 即可测真实渲染 fps：若出现 `0.0,0.0,1.9,0.0,2.1,...`（约 0.13s 才变一帧 ≈7fps），问题在渲染不在规划。
   - 根：主 renderer `setPixelRatio(2)`，1854×1011 窗口实际渲染 3708×2022，软件 WebGL 单帧 ~140ms；场景 810 个光模块每个 5~13 个 Mesh ≈4000+ draw call。
   - 修法（**固定分辨率/刷新率，不动态切换**）：
     - `renderer.setPixelRatio(2)` 固定一次设定；`_RPR={idle:2,move:2,cur:2}`、`_setMotionPR` no-op。
     - 🔴 **清晰度优先**: 不要把固定 pixelRatio 降到 1 当性能优化——用户看到的是整页变糊并直接问「页面怎么不清晰了」。保持 2 倍渲染清晰度，性能通过减 draw call/播放限速/固定刷新率解决。
     - 🔴 不要动作中把 pixelRatio 降到 0.75 再恢复 2：每次 canvas 尺寸重置整屏重绘，用户会看到闪烁/时清时糊（硬约束：「中间不要再改变刷新率了」）。
     - 通过**减 draw call**换性能：`makeModule` 把单个光模块合成 1 个 Mesh + 顶点色，按绿/红/黄三变体缓存共享 `BufferGeometry`+材质，`moduleRingOf` 优先读 `userData.ring`，可见性重置兼容 `userData.isModule`。
     - `_RL.fps=60`，插值仍按缓动后的 `e` 查逐段时间表，不用线性 `k`。
   - 解释「以前为什么成功」：本地算法跑得慢（每微段 50ms，绕行 8~13s），7fps 下每帧位移小、勉强连续；修掉时长 bug 后速度正常，7fps 暴露成大跳。

4. **YOLO 离屏拍帧不能改主画布尺寸 → 每拍闪一下**
   - 症状：摆盘运行中整个 3D 画面周期性缩成 800×450 再恢复/闪烁，但录屏动作轨迹本身连续。
   - 根：`visionYoloScan()` 为了拍 `ringF/ringB` 临时 `renderer.setSize(800,450)` 再 `resize()`；主画布被改尺寸，用户看到闪烁。
   - 修：用独立离屏 `THREE.WebGLRenderer` 存到 `window.__YR`（`setPixelRatio(1)`、clearColor 取主 renderer），只对它 `setSize(800,450)`、`render`、`toDataURL`；隐藏 `VIS_MARKS/CORR/WP_GRP/YOLO_LAYER/CART3` 照旧，**绝不碰主 `renderer.domElement` 的 size/pixelRatio**。
   - 同理 SmolVLA 状态帧 `_smolvlaRenderFrame()` 480×480 也改用独立离屏 `window.__MR`（`setPixelRatio(1)`），不再 `renderer.setSize(480,480)`/`resize()` 主画布。

## 整轮预规划回放（arm_batch，终态口径）

- 用户要求「先规划好轨迹和当前轮次的一段动作位姿点给页面回放」：不要再每个航点各发一次 `arm_traj`；页面在每轮开始调用 `_preplanRound(arm, ctx, gen, steps, carriedMeshes)` → `POST /space/plan/task_ik {mode:'arm_batch', side, q0, steps:[{tag,target,Z,dir,carry}], mouth,thin,ee4,keep_clear,maxdq,step_timeout_s:6.0,total_timeout_s:24.0,colliders,colliders_carry}`，服务端 `space_tray_scene_traj.arm_batch()` 依次用上一段末 `qs[-1]` 作下一段 `q0` 规划，返回 `plans[{ok,tag,target,Z,qs,n,len,maxDq,minClr,maxErr,dir,dur_ms}]`。
- `space_plan_service.task_ik(payload)` 必须在 `mode=='arm_traj'` 之前先判 `mode=='arm_batch'`（路由仍只走 8888 `/space/plan/task_ik`，无新端口）。`carry=false` 步骤用 `colliders`，`carry=true` 用 `colliders_carry`（页面 `_srvCollidersExcluding(carriedMeshes)` 把本轮要抓的件从碰撞体排除）。
- 页面 `_ROUND_CACHE[side]` 存计划，`_flipArmTo` 开头 `_roundTake(side,tp,Z,tag)` 命中就直接回放 qs，不再 fetch、不再等超时；miss 才退回单段 `arm_traj`。预规划覆盖：`_redSideRun`（单件整轮）、`_redSideRun4L`（pick4/lift4/over4/place4/retreat4，最后一批再含 `park4` 共6航点）、`_flipSideRun`（R/L 单吸盘绿翻面整轮，含 park）、`_greenFlip4L`（按上叉/翻面/吸回/放 tray 分阶段 3~4 步）。`_preplanRound` 开头 `_roundClear(side)`，某阶段调用会覆盖同侧旧缓存；步骤 `tag`+`target`(0.8mm)+`Z` 必须和实际 `_flipArmTo` 完全一致才能命中。
- 规划耗时优化：`Kin` 的串行链快速 FK（URDF 全链 parent=上一 child 时启用，跳过单位 R0 乘法；非串行退回原 `fk()`）与 `_mm/_mv` 展开；随机 50 组 q 与旧 `fk` 对比 `maxdiff 0`。实测 `L pick4` 热态 0.85s→0.285s，5 航点 L 批次热态 0.82s（首调含 URDF 约 2.4s）。服务端单段 `timeout_s=6`，batch 每步 6s/总 24s，页面 preplan Abort 9s；失败保持静默回退，不抛异常卡死流程。
- 左侧绿翻面 `_greenFlip4L` 的阶段预规划用 `tpOf(center,k)` 计算与 `toClamp/fromClamp` 完全相同的 `tp=[center[0],center[1]-k*PCL,center[2]+CUP]`，`Z=430`；R 单吸盘 `_flipSideRun` 的 park 航点也并入 batch。规划完页面只按 `qs` 回放；每拍开始仍必须先做一次 YOLO 环前/环后检测 + `alt_piece` 规划，这是必要感知停顿。

## 页面硬约束：不许瞬间移动（缺一不可）

1. **单帧关节增量硬限幅**：`_ARM_MAX_DQ_FRAME=0.06`（rad/帧，约 3.4°）。`_flipArmTo` 回调算出目标 q 后若 `max_j|q[j]-arm.q[j]| > 0.06`，按比例缩成 0.06 并记录 `__ARM_GUARD.clamped++`；正常播放限速 0.9m/s / 1.8rad/s 下不会触发，只在规划/掉帧/缓存异常时兜底。
2. **末帧补齐**：`_armAnim` 结束后若因限幅未到 `qs[N-1]`，用 `while` + rAF 每帧按 0.06rad 向终点补齐（≤240 帧），**不得直接 `arm.q=qs[N-1]`**；补齐后 `_ARM_GUARD` 记录。
3. **起点桥接**：回放前若 `_armQMaxDiff(arm.q, qs[0])>0.02`，先在关节空间生成 `_n=min(80,max(3,ceil(mism/0.025)))` 个线性过渡样本插到 `qs` 前，再走原轨迹；`plan.len += mism*300`。这样缓存/重规划起点偏差不会表现为「刚启动瞬间移动」。
4. **回待机不能直接赋值**：`resetScene()`/停止按钮原来 `arm.q=a.q0.slice()` 会在 flow 启动 reset 时瞬间跳回 home。改 `_smoothArmsHome(fromMap)`：每帧每关节最多 0.06rad 向 `q0` 走，`_SMOOTH_ARMS_TOK` 令牌可被新 `_flipArmTo` 取消；`action==='reset'` 必须 `await resetScene()`。不要在 `resetScene` 里先赋值 home 再补动画。
5. 调试查看 `window.__ARM_GUARD={clamped,bridged,home,lastClamp}`；运行中若 `clamped` 持续增长，说明还有绕过 `_flipArmTo` 的 `arm.q=` 路径在跳位，继续排查。`window.__FAST_MOTION` 是测试直通路径（直接到终位），正常验收不要启用。

## 页面改动的生效口径
- 页面 HTML/JS 在 8888 进程 import `space_tray_scene_page.py` 时烘进 `SCENE_HTML`：改完页面或轨迹模块后必须重开 VSCode 调试会话/重启进程，再对场景页 `Ctrl+Shift+R`；只改磁盘文件页面不会变。验证前先对比源文件 mtime 与 8888 进程启动时间（`ps -eo pid,lstart,args`），旧进程仍会出现旧的单段请求/超时回退。
- 改完 `gui-venv311/bin/python -m py_compile tools/space_tray_scene_page.py tools/space_tray_scene_traj.py tools/space_plan_service.py`，抽 `<script>` 跑 `node --check`；离线直接调 `T.arm_batch({...})` 验证多段连续 `ok=true` 与耗时。

## 平滑插值细节

- `_flipArmTo` 的回调必须用 `_armAnim` 传进来的**缓动进度 e** 查 `segCum`/`qs`，不要用线性 `k`；否则每段起停速度突变（瞬间起停顿挫）。`_armAnim` 内 `dt` 仍封顶 33ms（低帧率时宁可慢放也不能跳变）。
- 关节插值不要按整数角度或 ±π 断点直接插：先确保 server `_smooth_plan` 的 maxDq≤0.4 已把角差压小，页面再按稠密 qs 顺序插值。

## 取证方法（页面无法注入 JS 时）

- 实时状态：`GET /space/dataspace/topics.json`，`scene.arm_state` 里有 `R.q/L.q/ts/target`，`ds.scene.step_target/arm_target` 里有当前 tag；每 0.05s 轮询可看 q 连续性与死停。注意页面 main thread 忙时心跳会稀疏，**不要只凭 q 采样间隔判断瞬移**，要配合录屏。
- 真实请求：`sudo -n tcpdump -i lo -s0 -w /tmp/ik.pcap 'tcp port 8888'`，自写 pcap HTTP body 解析器导出 `POST /space/plan/task_ik` JSONL，再离线调 `space_tray_scene_traj.arm_traj(payload)` 复现 `ok/why/ms/n/dt`，把「算法」与「阻塞/超时」分开。
- 录屏：`ffmpeg -f x11grab -video_size 1040x600 -framerate 30 -i :0.0+600,120 -t 15 /tmp/a.mp4`，抽帧后逐帧 PIL `ImageChops.difference` 算 diff 时间线；diff 长时间为 0 后单帧大跳 = 渲染帧率问题，不是轨迹不连续。
- 日志：`GET /space/plan/health`（calls/last_kind/last{ms,ok,tag,n,dir}）、`GET /space/state-space/runtime`、`/space/state-space/fusion_log?limit=...`。

## 验收口径

- `py_compile tools/space_tray_scene_page.py tools/space_tray_scene_traj.py` 通过；页面内嵌 JS 抽 `<script>` 后 `node --check` 通过。
- 新代码必须重开调试进程 + 页面 Ctrl+Shift+R 才生效：页面 HTML 在 8888 进程 import 时生成。不要只看「文件已改」就报完成。
- 平顺验收用录屏 diff：动作期间相邻帧有持续中等 diff、无长串 0.0 后单帧大尖峰。

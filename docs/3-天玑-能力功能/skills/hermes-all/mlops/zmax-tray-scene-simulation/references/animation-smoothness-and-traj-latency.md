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

🔴 **`_execActionSeq` 不得后台整批预规划**：服务端 `space_tray_scene_traj` 是纯 Python 单进程，`arm_batch` 会长时间占 GIL，把另一侧/下一步的单段 `arm_traj` 堵 10~20s。现象是「右臂到后位后先回前位、左臂过很久才跳到后位再回前」——用户会报“手臂到后面后回到前面的初始位置，然后又跳到后面”。现在 `_execActionSeq` 每个 `move` 到点才发单段 `mode:'arm_traj'`（q0 取当前 `arm.q`），双臂自然交替推进；`_require`/`onPlan` 回调里的 `setTimeout(_preplanRound,0)` 要删掉。`arm_batch` 只保留给旧序列兜底路径（`_redSideRun*` 旧本地序列等）或离线批量验证。
- `arm_batch` 协议仍在：`POST /space/plan/task_ik {mode:'arm_batch', side, q0, steps:[{tag,target,Z,dir,carry}], mouth,thin,ee4,keep_clear,maxdq,step_timeout_s:6.0,total_timeout_s:24.0,colliders,colliders_carry}` → `plans[{ok,tag,target,Z,qs,n,len,maxDq,minClr,maxErr,dir,dur_ms}]`；仅当某条旧路径明确 await 一次整轮时用。
- `space_plan_service.task_ik(payload)` 必须在 `mode=='arm_traj'` 之前先判 `mode=='arm_batch'`（路由仍只走 8888 `/space/plan/task_ik`，无新端口）。`carry=false` 步骤用 `colliders`，`carry=true` 用 `colliders_carry`（页面 `_srvCollidersExcluding(carriedMeshes)` 把本轮要抓的件从碰撞体排除）。
- 页面 `_ROUND_CACHE[side]` 存计划，`_flipArmTo` 开头 `_roundTake(side,tp,Z,tag)` 命中就直接回放 qs，不再 fetch、不再等超时；miss 才退回单段 `arm_traj`。预规划覆盖：`_redSideRun`（单件整轮）、`_redSideRun4L`（pick4/lift4/over4/place4/retreat4，最后一批再含 `park4` 共6航点）、`_flipSideRun`（R/L 单吸盘绿翻面整轮，含 park）、`_greenFlip4L`（按上叉/翻面/吸回/放 tray 分阶段 3~4 步）。`_preplanRound` 开头 `_roundClear(side)`，某阶段调用会覆盖同侧旧缓存；步骤 `tag`+`target`(0.8mm)+`Z` 必须和实际 `_flipArmTo` 完全一致才能命中。
- 规划耗时优化：`Kin` 的串行链快速 FK（URDF 全链 parent=上一 child 时启用，跳过单位 R0 乘法；非串行退回原 `fk()`）与 `_mm/_mv` 展开；随机 50 组 q 与旧 `fk` 对比 `maxdiff 0`。实测 `L pick4` 热态 0.85s→0.285s，5 航点 L 批次热态 0.82s（首调含 URDF 约 2.4s）。服务端单段 `timeout_s=6`，batch 每步 6s/总 24s，页面 preplan Abort 9s；失败保持静默回退，不抛异常卡死流程。
- 左侧绿翻面 `_greenFlip4L` 的阶段预规划用 `tpOf(center,k)` 计算与 `toClamp/fromClamp` 完全相同的 `tp=[center[0],center[1]-k*PCL,center[2]+CUP]`，`Z=430`；R 单吸盘 `_flipSideRun` 的 park 航点也并入 batch。规划完页面只按 `qs` 回放；每拍开始仍必须先做一次 YOLO 环前/环后检测 + `alt_piece` 规划，这是必要感知停顿。

## 页面硬约束：不许瞬间移动（缺一不可）

1. **单帧关节增量硬限幅（前后台同口径）**：`_ARM_MAX_DQ_FRAME=0.12` rad/帧（约 6.9°）；`_flipArmTo` 每帧 `_capStep=Math.min(0.16, Math.max(_ARM_MAX_DQ_FRAME, peakSpeed*1.25*_dtF*1.25))`（`_dtF` 限 0.004~0.30s）。**禁止 `document.hidden ? 9.9 : ...` 这种 hidden 取消限幅**：页面 hidden 可能只是被其他窗口遮挡，JS 仍驱动机械臂/心跳，一帧跳 1~2rad 用户会看到瞬移。
2. **末帧补齐**：`_armAnim` 结束后若因限幅未到 `qs[N-1]`，用 `while` + rAF 每帧按同一 `_capStep` 向终点补齐（上限 900 帧），**不得直接 `arm.q=qs[N-1]`** 跳过去；补齐后 `_ARM_GUARD` 记录。
3. **起点桥接**：回放前若 `_armQMaxDiff(arm.q, qs[0])>0.02`，先在关节空间生成 `_n=min(80,max(3,ceil(mism/0.025)))` 个线性过渡样本插到 `qs` 前，再走原轨迹；`plan.len += mism*300`。缓存计划 `qs[0]` 离当前 `arm.q` >0.35rad 直接丢弃重规划（`stale_cache_start`），不要靠桥接把臂拉回旧起点。
4. **回待机不能直接赋值**：`resetScene()`/`finishSide()`/`resetArm()` 原来 `arm.q=a.q0.slice()` 会在 flow 中瞬间跳回 home。改 `_smoothArmsHome(fromMap)`：用 `_easeTrap(k,0.22)` 做 0→0 梯形速度、每帧仍按 `_ARM_MAX_DQ_FRAME` 限幅，`_SMOOTH_ARMS_TOK` 可被新 `_flipArmTo` 取消；`action==='reset'` 必须 `await resetScene()`。`resetItems()` 里仍有直接 `a.q=a.q0`，只能用于整盘 plan 初始化/复位，不要在 `alt_piece` 动作中调用。跨窗镜像 `_applyAnimState` 在 `REDLOAD.on||FLIPLOAD.on||DRIVE_BUSY` 时必须直接 return，否则别的标签页旧动画状态会把执行页手臂拉回初始位。
   🔴 **轮询层同样要拦**: 110ms 的 `anim_state.json` 轮询在 psig 不同时会先调 `_ensureMirrorPlans/applyPlan` 再调 `_applyAnimState`，前者原先没有 busy 守卫（已在 `if(!d.on) return;` 后补 `if(REDLOAD.on||FLIPLOAD.on||DRIVE_BUSY.R||DRIVE_BUSY.L) return;`）。旧文档写的「`applyPlan` 尾部写 `a.q=a.q0`」不准确——`applyPlan` 不写 `arm.q`，硬写 `a.q=a.q0.slice()` 的是 `resetItems()` 尾部；`finishSide(sd)` 尾部 `_smoothArmsHome(null)` 会同时把双臂拉回 q0，现改成只在 `!_busy && 其它侧全部 done` 时才调。`_MIRROR_HOLD` 只在 `runAltPiece` 开始后 6s 有效，护不住整拍。

## 单帧瞬移的仪器化取证（浏览器控制台）
- `window.__S.arms` 是**索引数组**：`arms[0]=R`、`arms[1]=L`，没有 `.R/.L` 字段——`arms['L']` 是 undefined，写 `if(!arm)return` 的 tracer 会静默不生效；装完回读 `Object.getOwnPropertyDescriptor(arm,'q').set` 是否是自己写的那个。
- 双管齐下：① `Object.defineProperty(arm,'q',{configurable:true,get:()=>_q,set:v=>{...}})`，Δ>0.25 时记 `{t,s,d,from,to,tag,stat,stack}`（`__LIVE_ARMS[s].tag` 给当前 move 名，`#stat` 给阶段）；② 10ms `setInterval` 采样 `[0],[1]` 的 q，Δ>0.5 记事件。页面把 `setInterval` 覆盖成 Web Worker ticker，后台节流不影响采样；`arm.q[j]=` 原地写（`_tcGoQ/_tcGoTcp`）绕过 setter，只能靠采样发现。
- 判读：`_flipArmTo` 单帧 ≤0.16rad，`PHYS.log` 的 `frameMaxStep/jMax` 无异常而采样见单步 ~2rad ⇒ 走了 `_flipArmTo` 之外的路径；查 `__ARM_GUARD`（`clamped/bridged/home` 是否增长，`home>0` 即 `_smoothArmsHome` 跑过）、`applyPlan` 尾部 `q=q0`、`resetItems`、镜像轮询、`__FAST_MOTION`（localStorage `zmax_fast_test`）。
- 间歇性问题多跑几轮：单独 `window.__runAltPiece('green')`/`('yellow')` 常不复现；runtime 采样 `GET /space/state-space/runtime` 的 `page.R/L q` 用 `page.ts`（epoch ms）差算 rad/s，>3rad/s 才可信，不要用工具采样间隔当 dt。
5. **隐藏/切后台不能取消动画约束**：状态页已用 Web Worker 覆盖 `setTimeout/setInterval/requestAnimationFrame`，最小化仍由 Worker 16ms 推进；`_armAnim`/`_smoothArmsHome`/tail 一律 `await new Promise(r=>requestAnimationFrame(r))`，不要写 `if(document.hidden) setTimeout(33)` 或 `if(hidden) fn(1)` 直接到终点。`draw()` 在 hidden 时按 12fps 继续画（`const _fps=document.hidden?Math.min(12,_RL.fps):_RL.fps`），不要 `if(hidden) return` 冻结；`/space/tray/scene/arm_state` 的 `page.hidden` 只作诊断线索，不能当作“没人看”而走不同运动逻辑。
6. 速度三处同改：播放 `_spd=Math.min(speed,1200.0)`、`_jsp=Math.min(_FLIP_JSPEED_MAX,2.0)`（低于规划 1700/3.1），逐帧限幅 `_ARM_MAX_DQ_FRAME=0.12`，缓动 `_easeTrap` 峰值约1.22；只改规划上限不生效。
7. 调试查看 `window.__ARM_GUARD={clamped,bridged,home,lastClamp}`；运行中 `clamped` 持续增长说明还有绕过 `_flipArmTo` 的 `arm.q=` 路径在跳位；`window.__FAST_MOTION` 是测试直通路径，正常验收不要启用。

## 页面改动的生效口径
- `space_tray_scene_page.py` 的 `SCENE_HTML` 仍在 import 期生成；`space_server.py` 的场景页路由已加 mtime 热加载：`_TS._SRC_MTIME` 与源文件 mtime 不同就 `importlib.reload(_TS)`。**前提是 8888 进程已加载这段热加载代码**；第一次上线或改 `space_server.py` 仍需重启一次 8888（VSCode 调试会话/systemd），之后只改场景页模板只需浏览器强刷。
- 页面响应里的 `build` 时间戳是服务端按源文件 mtime 现算的，**不证明模板已加载**：改源后未重启/未热加载时 `curl` 也会显示新 build 但 JS 仍是旧串。验收必须 `curl` 页面后 grep 新代码独有锚点（如 `_easeTrap`、`Math.min(speed, 1200.0)`、`_capStep=Math.min(0.16`、`const _fps=document.hidden`），且 `ps -eo pid,lstart,args` 确认进程启动时间。
- 改完 `gui-venv311/bin/python -m py_compile tools/space_tray_scene_page.py tools/space_tray_scene_traj.py tools/space_plan_service.py`，抽 `<script>` 跑 `node --check`；离线直接调 `T.arm_batch({...})` 验证多段连续 `ok=true` 与耗时。

## 平滑插值细节

- `_flipArmTo` 的回调必须用 `_armAnim` 传进来的**缓动进度 e** 查 `segCum`/`qs`，不要用线性 `k`；`_armAnim` 用 `_easeTrap(k,0.20)`（起止速度=0），防止每段起停顿挫。`_armAnim` 用真实墙钟推进、不做 33ms dt 封顶（否则低帧率会把回放拉长数倍）；防瞬移由每帧 `_capStep` 硬限幅 + 尾段补齐负责。
- 诊断“跳回初始位”先测活数据：`GET /space/tray/scene/arm_state` 的 `page` 里有 `R.q/L.q/ts/hidden/action`；每 ~70ms 轮询，打印 `dq>0.25` 与 `dtpage`（`page.ts` 差）及 `tcp`，并同时记录 `page.hidden`。`dq/dtpage` 超过 ~3rad/s 或 `dq` 跨过 `arm.q0` 才是真瞬移；不要只凭 `BUILD` 或单帧截图判断。`GET /space/tray/scene/arm_state` 的 `page.hidden=true` 表示执行页被判定隐藏/遮挡，不代表动作可以走“隐藏专用”路径。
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

## 内置瞬移取证与心跳通道（用户页无法注入 JS 时）

用户浏览器（snap Chromium）往往没开 remote-debugging 端口，CDP 注入不可用；本机再开一个 headless 页跑 `__runAltPiece('red')` 可能不复现（教师角色粘在用户页）。正确顺序：

1. **先看心跳判断页面版本与状态**：`GET /space/tray/scene/beats_all` 回最近 40 条 3s 心跳（服务端由 `GET /space/tray/scene/beat?d=<json>` 追加，落盘 `/tmp/zmax_scene_beats.jsonl`）。字段 `sid`（页面随机 id）、`stat`、`play`、`estop`、`occ`、`live`、`nstep`、`err`、`w`/`h`，以及新模板才有的 `qj`。`qj` 缺失 = 用户页还是旧 JS，必须让他 Ctrl+Shift+R（或点页面「载入新版」按钮；刷新会复位场景）。
2. **内置 watchdog**（`armJumpWatch`，`window.__QJUMPS`）：页面加载后 200ms 轮询 `window.__S.arms` 就绪再装（`window.__S` 赋值在脚本很晚，位于心跳注册之后；15s 超时放弃）。对 `arms[0]/arms[1]` 各 `delete a.q` 后 `Object.defineProperty(a,'q',{get:()=>cur, set(v){...}})`，`cur` 存 `Array.from` 拷贝；`get` 返回 `cur` 本体所以 `arm.q[j]=` 原地写仍生效且被 8ms 采样看见。记录条件三选一：① 单帧 `d>0.175rad`（超硬限幅 0.16）；② `d/dt>7rad/s && d>0.08`；③ 教师 `__TEACHER_STATUS.on` 且该侧 `__LIVE_ARMS[side].t` 已 >400ms 未更新时，任何令 `max|q-q0|` 变小的写入（标记 `TOWARD_HOME(no-live)`，因为 `_smoothArmsHome` 每帧 ≤0.12rad 靠单帧阈值抓不到）。每条带 `new Error().stack`（module 脚本函数名会出现在 V8 栈里）、`from/to`、教师 `action`。
3. **上报**：心跳 `d.qj = window.__QJUMPS.slice(-4)`，不需要新端点、不需要重启 8888。`/space/state-space/fusion_log` 的 POST 会拒绝 `source != 'space-state-space-runtime'`，不要拿它当页面上报通道。
4. **本机复现**：另开场景页仍可跑 `window.__runAltPiece('red'|'green')`，但要先确认 `GET /space/tray/scene/arm_state.json` 的 `page.client` 仍是用户页、`page.role=teacher`（新页只是 passive，不要抢教师角色）。复现后看 `window.__PHYS.log` 的 `tag/side/dur/planMs/dir` 与 `window.__SRV_TRAJ_HIST` 确认各段走的是服务端 `arm_traj` 还是本地兜底，再看 `window.__QJUMPS`；`__ARM_GUARD.home>0` 表示 `_smoothArmsHome` 跑过。
5. **`window.__QJUMPS` 在旧页装不上**：控制台另装 tracer 时记得 `arms['L']` 是 undefined（索引数组 `[0]=R,[1]=L`），装完回读 `Object.getOwnPropertyDescriptor(arm,'q').set`。

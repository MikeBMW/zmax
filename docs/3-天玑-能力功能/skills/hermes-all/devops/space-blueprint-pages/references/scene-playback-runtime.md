# 场景页播放/同步运行态不变量

适用于 `tools/space_tray_scene_page.py` 这类带「视觉引导 → 冻结计划 → 播放」和跨窗镜像的 3D 场景页。

## 播放/规划异步：必须清旧计划 + 代次令牌

- 点「▶ 播放全流程」时，先在调用 `runVision()` **之前**清空 `PLAN_RUN/PLAN_RUN_IK`。
  - 原因：`runVision()` 异步扫描/规划；若旧计划还在，后面的 `while(!PLAN_RUN) await …` 会立即放行，`runTask()` 带着旧计划抢跑，新一轮扫描同时还在跑；旧计划会把件摆到已占槽位上 → 重叠 → 碰撞急停。
- 每次开始/停止/复位递增 `PLAY_TOK`，异步等待（等 `PLAN_RUN`、等 HTTP）之后检查 `tok===PLAY_TOK`，否则直接 return。
  - 原因：规划/扫描期间点「■ 停止」或「↺ 复位场景」后，旧的 `await` 恢复仍会调用 `playPlan()` 把播放重新拉起来，表现为「点了停止停不住」。
- 不要用 `PLAY.on` 作为唯一的取消标志：它在扫描/规划阶段还是 false。

## 停/急停：手里的件回原位，不要竖直丢掉

- `bStop.onclick` / `emergencyStop()` 调 `parkCarried()`：把 `CARRY` 里的件退回 `mesh.userData.home`（并删 `_rel`），不要 `dropCarried()` 让它竖直落。
  - 原因：搬运中的件正好在已摆件上方时竖直丢下，会落在已占槽位/已摆件上叠成重合 → 下一次播放一开始就碰撞急停。
- 复位场景本身把全部件挂回各自方盘，可继续使用；急停解除后也要保证 `PLAN_RUN` 和 carry 状态清干净。

## 碰撞判据：只判已落稳的件 + 自愈

- `checkCollisions(forceAll)` 默认跳过 `CARRY.has(g)` 和「最近仍在移动」的件（`MOVE_WATCH` 记住上次位置/时间，位移 >0.15mm 或 250ms 内动过 ⇒ 视为搬运中）。
  - 原因：件在搬运/下降途中扫过相邻已摆件是路径扫掠，不是叠件；只看落稳后的 OBB 重合，否则长条件在托盘边缘反复被误判碰撞。
- `healOverlaps()` 要调用 `checkCollisions(true)`（forceAll），才能看到互相重叠的静止件；把每对里的一个件退回 `userData.home`，直到无重叠；无重叠时顺手清 `ESTOP`/隐藏报警。
- 点击开始/上料前先 `healOverlaps()`，防止上次停机留下的叠件让新一轮一开跑就急停。
- 恢复后必须实测两条路径：① 播放中「■ 停止」→ 再「▶ 播放全流程」能跑完且无报警；②「↺ 复位场景」→ 全流程跑完目标件数（如 48 件）且 `alarm` 为空。

## 看门狗与遮挡：用 lastDraw 判活，别把 lastT 置 0

- `document.hidden` 只能拦后台标签页；窗口被另一个窗口遮挡（如终端盖住浏览器）时 Chromium 也可能暂停 rAF 但 `hidden===false`。看门狗只要看到 `PLAY.on && !document.hidden` 且超过 ~6s 没有新帧，就必须**直接推进动画**，不能只等 `PLAY.loop` 或只重新调度 rAF。
- **死锁坑（必须避）**：不要把「上一次帧时间」同时当计时器和「是否已启动」哨兵。旧写法 `startTick()` 里把 `PLAY.lastT=0`，看门狗只在 `PLAY.lastT && now-PLAY.lastT>6000` 时救场；如果遮挡期间浏览器丢弃了刚调度的 rAF 回调，`lastT` 永远是 0，条件永远为假，而 `PLAY.on` 仍是 true → 页面永久卡在最后一帧，任何点击都不推进。
- 正确判据：给 `draw()` 实际写入 `PLAY.lastDraw`（每画一帧就更新），看门狗读它：`const age=now-(PLAY.lastDraw||0); if(PLAY.on && !document.hidden && age>6000){ PLAY.lastT=now-60; tick(now); }`。`tick(now)` 会先推 dt≈60ms 并继续 `scheduleTick()`；即使这次 rAF 又被丢弃，下个看门狗周期仍会看到 `lastDraw` 陈旧并继续自救，不会有 falsy 死锁。
- rAF 链本身仍用代次：`startTick()` 每次递增 `PLAY.gen`，旧回调发现 gen 不符就 return；`visibilitychange` 回到可见且 `PLAY.on` 时也调用 `startTick()`。这样修复推帧与正常 rAF 链不会形成双循环。
- **现场诊断口径**：先读服务端中继的 `anim_state`（`on=true` 但 `age_s` 持续涨、`step_state.k` 不推进）和用户浏览器 `S.stepInfo()/S.anim/S.frameAge()`；同一个 URL 换新 `?v=` 在新标签/headless 里能正常播放，说明服务端代码正常、是用户旧标签页内存里仍是修前脚本（或仍被遮挡），不是后端参数错。改完页面脚本要重启 `zmax-space-8888`，并明确让用户对旧标签 `Ctrl+Shift+R` 硬刷；旧标签不刷新无法远程解除。
- 验证看门狗修复不要只看新页面能播：在控制台人为制造旧死锁状态（`S.anim.on=true; S.anim.lastT=0;` 不启动 rAF），等 >6s 后应看到 `k` 自动推进或页面恢复；同时回归正常「② 上料」播放能跑完 24 步/48 件。


## 多窗动作同步（HMI 总览）

- HMI 小窗不要用各自独立的 lite iframe（没有自身计划/动作，只能同步红圈）；改成由主场景当前状态离屏渲染 `__S.viewFrame(name,w,h)`（`<img>` 接收），动作完全同源。
- 跨浏览器/跨标签页用服务端 `anim_state` 中继（`psig/on/q/sides/t/src`），镜像只接受 `age_s<=2.5` 的实时源；本窗主动操作后设 `_MIRROR_HOLD`（数秒）拒外部镜像，防止两路计划互相打架把播放带停。
- 镜像接受新 `psig` 时自动切 plan/ik；视觉引导的动态计划靠源广播的 `q` 拉同一份 `task/task_ik`。
- 验证同步：同时开 HMI 与场景页，源头点播放后 30 秒内 HMI 五路画面 hash 都应变化，且控制台无 JS 报错。

## 3D 落位 z 口径：先量世界 bbox，再改，避免“料盘悬空”

- 用户说料盘/方盘悬空时，先用 `scene.traverse` 量每个对象组的 world bbox：`userData.kind==='tray'`/`'pan'` 组的底面 z 必须等于支撑面（桌面/车顶板/架顶）z；再分别查槽格线 `LineSegments` 和盘内模块的 z。不要只凭截图哪个角度看像悬空就改。
- 料盘组坐标是**盘心**不是底面：`space/tray` 规格 T=10、组 z=5 时，槽格线在局部 `T/2+1`（世界 z≈11，贴盘沿）；若写成 `T+1`（世界 z=16）就会悬在盘沿上方 6mm、离桌面 16mm。方盘按同一口径用 `H/2+1`。
- 模块落点 z 用「盘心 z + T/2 - mH/2」（模块顶面与盘沿齐平）；若写成 `+mH/2`，模块中心会高出盘沿 mH（最低点悬空 10mm），表现为件叠在盘口上而非坐进槽里。
- 改完落位 z 后必须同步改所有按 z 判归属的统计：`modCounts()` 的托盘件范围（原 `v.z>t.p.z+2` 会漏掉落到 z=t.p.z 的件）和 `reindexMods()` 的托盘排除范围；否则件会从计数里消失或算成“其他位置”。
- 改服务端槽位高度后真实接口自验：`/space/tray/scene/task.json` 的 48 步和 `/space/tray/scene/plan.json` 的 74 步 `slot.xyz[2]` 都应为 5.0，`task_ik.json` `ok:true` 且 errMax≤~0.5mm。
- 槽位高度公式有三份，必须一致：服务端 `space_tray_scene_task.py::_slot_xyz`、页面 `space_tray_scene_page.py::_side_plan` 的 `slot_xyz`、以及页面运行时的 `traySlotWorld()`；三处都用 `盘心z + T/2 - mH/2`（例 z=5）。漏改任一处都会让 `/plan`、`task.json` 或页面占用检测/落件出现 10mm 悬空或占位掩码判空。改后回读 `plan.json` 与 `task.json` 的 `slot.xyz[2]` 都为 5.0，且页面 `trayOccupancy()` 的 Z 容差能命中件。

## 安全通道叠加渲染（场景页）

- 场景页「🛡 安全通道」按钮渲染的是**当前步**的通道（不是固定第一条）：`_corrTargetForStep(step, side)` 从 `SIDES` 当前 plan/`kf` 取步号；全流程 plan 用 `side+step=st.i-1`（服务端 0-based），任务 plan（有 `mod/slot`）用 `side+from=mod.xyz&to=slot.xyz` 精确对齐；渲染结果在 `scene.getObjectByName('corridor')` 组（紫管=臂通道、橙管=模块轨迹、红框=20mm 膨胀障碍、青/橙球=起点/目标、虚线=收回点），再点一次 `corrClear()` 收起。点击左侧动作行锁定 `_seqSel` 那一步；播放时 `_syncStepAttractor(step)` 在 `CORR_WANT && PLAY.on && !_seqSel` 时自动跟着步号切换，`CORR_TOK` 作废旧 fetch，`_CORR_AUTO_T` 防抖。别把按钮改回固定 `?i=0`——用户明确要求每步之前各有一条自己的安全通道。
- 场景页是**按需重绘**：任何 fetch/异步回调里往场景增删/改对象后必须显式调 `draw(true)`；只调 `drawCorridor(d)` 只是改了 scene 对象，画布不会刷新（要求 `draw()` 才会 `renderer.render(scene,cam)`）。`corridor()`/`corridorStep()` 原有实现就漏了这一步，接入按钮时必须补。
- 安全通道求解已统一到 `space_manifold_service.solve_corridor()`：场景页 `space_tray_scene_page._corridor_solve()` 只是薄封装（直接 import 调，不走自 HTTP，防 8888 单服务死锁），manifold `/plan` 的 `_corridor()` 也调它。不要硬把场景页改去调 `/plan` HTTP：`/plan` 只吃起终点六航点，丢掉 pan/tray/自定义点行口径；改 `solve_corridor` 一处后回归场景页 R/L 两侧 0..73 共 148 步（`ok`）与 `/plan` 的 trajectory/metrics（场景页 metrics 小数位与 manifold 旧口径不同，wrapper 里保留各自舍入）。
- `/corridor.json?side=&i=` 的 `corridor_payload` 必须算 `cargo` 并返回 `transfer{mod_id,slot}`：缺 `cargo` 会 500（`drawCorridor` 也要读），缺 `transfer` 标题出现 undefined；`/corridor.json?side=&step=` 是 **0-based**，而动作行 `li.dataset.step` 是 1-based `st.i`，`showStepPath` 请求时要 `step-1`，否则点第 1 行显示第 2 步。
- 可见性：`depthTest:false` + `renderOrder` 保证通道不被模块遮挡；紫管半径要明确比橙管粗一圈（例如 `max(5,min(34,_camD*0.006))` vs 橙管 `max(2.2,min(16,_camD*0.0028))`），否则缩小视角后紫管被橙管完全盖住，看起来像只有橙线。
- 验证渲染：先 `curl` 回读 `corridor.json` 的 `ok/cargo/metrics` 与 `transfer`；浏览器里 `document.getElementById('bCorr').click()` 后查 `scene.getObjectByName('corridor').children.length`（应有 18 个）与按钮文案 `🛡 安全通道 ✓`，再点一次归 0。headless 截图若呈空白，先同步拷 `renderer.domElement` 到 2D canvas/`<img>` 再截，或调 `__S.probe()` 看 `renderer.info.render.calls`（应 ~2400、tris ~37000）；不要只凭截图空白判定没渲染——页面按需重绘且 WebGL 缓冲在截图前可能已清空。

## 流形 /correct 接入执行链（每拍纠偏）

- 场景页播放要真调 `/correct` 才叫「接进执行链」：开播前预取并缓存**全步** corridor（`/space/tray/scene/exec_corridor`，返回 `engine/trajectory/metrics`；每条约 40ms，避免第一步迟到的首拍跨过折返），播放时 R/L 每 ~50ms POST `/space/tray/scene/exec_correct`，把 `delta_x/y/z` 叠加到当前执行关节；`/space/tray/scene/exec_state.json` 回读 `corridor_calls/correct_calls/last_correct`，状态条显示 `🛡correct N 拍`（页面探针 `__S.exec()`/`window.__EXEC_LAST`）。
- 客户端必须带 `cursor_s_mm` 进度 hint：从上位关键帧/`st.wps` 按航点段落投影到 corridor `trajectory` 的最近点 s（先求每航点对应 idx，再在相邻航点 idx 之间按 `f` 找最近点）；别按总长度线性缩放，路径有斥力绕行时会差几十 mm。否则高速/稀疏调用跨过「下插→抬起」折返时，`/correct` 默认局部游标会卡在旧分支，`error_norm` 变大触发 hold。
- 迟到的响应必须用**当前** `arm.tcp` / `arm.q` + delta 求解，不能拿请求时的旧位姿当 IK 目标：`/correct` 往返几十 ms，臂已沿关键帧前进 30~60mm（实测 `FK(arm.q)` 与 `reqTcp` 差 35~57mm）；用旧目标会每次解出 0.05~0.2rad 大偏差，高速时位姿跑飞并被 >60mm 安全闸拦成 hold。
- 增量 IK 不要用页面的 CCD `ikSolve`：它早停阈值 2.5mm 会把 1~2mm 的 correct delta 整个吞掉（`qBias` 恒 0，等于没接）；且位置-only CCD 会给出 0.14rad 的空转腕角。用局部阻尼最小二乘 `ikSolveLocal`（数值雅可比 3×6、λ=100、每步 clamp 0.03rad、tol 0.02mm）；正常 `qBias` 只有 ~0.002rad。IK 目标要先减 L 臂 `arm.base`（否则 L 偏 500mm 解飞）。
- 安全闸：`error_norm_mm > 60mm` 时记 `out_of_sync_hold` 不施 delta；响应回来若 `sd.exec!==ex`（换步/换 plan）或 `!PLAY.on`（已 stop/复位）直接丢弃，别用当前 home 位姿套旧 delta。
- 验收：正常速度 1× 跑完 24 步/侧 = 48 件 `done=true`，exec_state `corridor_calls=48`、`correct_calls≈97`，页面 stat 有 `🛡correct N 拍`；`__S.exec()` 的 `last_fk≈0`、`last_ikres≈0`、`qBias≤~0.005`。`/correct` 只做安全层，落槽精度仍走 `space_place_precision.py`；场景页 `force` 仍为 `sim_zero`，真机接真实 TCP 位姿 + 六维力。

## 场景页控件与播放速度（用户偏好）

- 场景页工具条只保留真正有动作的按钮；用户要求删掉过：`复位`、`顶视相机 开`、`播放全流程`、`停止`、`复位场景`、`全流程`。动作入口保留 ①视觉引导 / ②上料 / ③~⑥ 等流程按钮与视图/导出/安全通道按钮；不要把“调试用但用户不用”的按钮留在主界面。
- **默认正常速度 1×，不做倍速**：删除 `速度 ×6` 按钮，`PLAY` 的 `speed` 固定 1；`dur = max(240ms, 直线距离/300mm/s, 最大关节角差/200°/s)`，不再除倍速；状态条不显示 `×N`。用户觉得“是不是加速了”通常就是因为默认 `speed=6`，不要再用默认倍速演示。
- 删按钮时必须同步处理 JS 绑定：`document.getElementById('bX').onclick=...` 在元素被删后会抛 `Cannot set properties of null`，整个 module 脚本中断，页面所有交互/数据都不出来。统一写成 `{ const b=document.getElementById('bX'); if(b) b.onclick=...; }`（或先判空），并检查原先按钮 id 的所有引用（`S.play()` 等）；重启后浏览器确认按钮消失且 console `js_errors=[]`，再点 ① 验流程仍可用。

## 视觉引导位姿口径（场景页，已接真实 YOLO）

- ① 视觉引导的位姿现在来自真实 YOLO 推理，不再直接读场景真值：页面用克隆相机离屏渲染近/远 2 帧 960×720（近侧目标 `[650,-95,10]`、远侧 `[650,675,10]`，俯仰 ~66°、距离 1020mm、FOV 50°），POST `/space/tray/scene/yolo_vision`；服务端 `/usr/bin/python3`（8888 进程，无 torch）用子进程 `gui-venv311/bin/python tools/tray_yolo_3d_batch.py` 加载 `models/yolo_tray_mod3d_pose.pt`，YOLO11n-Pose 输出每个模块的 4 个顶面角点 + 类别（`0=module_pan`, `1=module_tray`），再用标定 K/外参做 PnP 并向已知水平面（pan 顶 z=36、tray 顶 z=10）求交得到 3D center/yaw/conf。
- 页面把每个检测 center 在 14mm XY 内匹配到最近已知槽位（桌面方盘 12 槽/盘、料盘 30 槽/盘）来编槽号、生成 `src` 与占用掩码；检测坐标本身写进 `src` 传给 `/task.json`（`mod_measured=true`），plan/IK 用检测位姿冻结。场景 truth 只用于相机几何与槽位编号对齐，不参与检测位姿。
- 实测（整桌 48 件）：2 帧共 49 个 box，48 个唯一归槽（R 24/L 24），1 个误检未归槽；模型 2.3s、服务端 3.2s、页面 3.4s；② 上料按冻结计划正常走到 R/L 第 10/24 步。
- 页面离屏渲染必须先把 `renderer.setPixelRatio(1)` 再 `setSize(960,720,false)`，否则 DPR=2 时画布实际 1920×1440 而给服务的 K 按 960×720 算 → 反投影坐标整体错位、`nPan/nTray=0` 全归到 `nUnmapped`；渲染完要恢复旧 pixelRatio、`resize()`、`draw(true)`，并临时隐藏 `VIS_MARKS`/`corridor`/光束。
- 推理失败或检测全未归槽时不要静默回退 truth：页面显示「① 视觉引导失败: YOLO…」；`resetItems()` 清 `VISION_RESULT`，下一次 ① 重新推理。调试口：`window.__VISION_LAST`（检测归槽结果）与 `window.__VISION_LAST_RAW`（原始 boxes_3d/耗时）。

- 训练侧口径（光模块 3D bbox）：模型是 YOLO11n-Pose，2 类 + 固定顺序 4 个顶面角点；Z 不靠单目 PnP 深度（小平面目标深度误差可达 ~30mm），必须用角点射线 × 已知类别水平面（pan 顶 z=36 / tray 顶 z=10）求交，center_z = z_top - h/2，实测 ~2mm。合成标签取渲染场景的真实世界矩阵时，模块若挂在盘/架 Group 下有局部坐标，先 `S.scene.attach(m)` reparent 到 scene 再读 world 坐标，否则标签全错。自定义类别/关键点数的 ultralytics yaml 放仓库内、训练脚本显式传入，不要改 venv `site-packages`（重装即丢）。

## task_plan 服务 (/space/plan) 与轨迹形成口径

- `/space/plan` 是独立任务规划服务入口（与其它 `/space/*` 同进程 8888，页面模块 `tools/space_plan_service.py`），页面自带在线试算 + 可复制 curl；API 同时支持 GET 查询串与 POST JSON：`GET /space/plan/health`、`GET|POST /space/plan/task_plan?occ=..&n=..&src=..[&limit=N]`、`GET|POST /space/plan/task_ik?occ=..&n=..&src=..`（兼容别名 `/task_plan.json`、`/plan`、`/api/task_plan` 等）。核心复用 `space_tray_scene_task.task_plan2()/task_ik()`，不要复制第二份算法；返回追加 `service:"task_plan"`、`service_path`、`plan_ms`/`ik_ms`，便于页面和验收确认真的走了服务。
- 全流程页面 `/space/tray/scene` 的 ① 视觉引导与 ② 上料（含 HMI 镜像）统一请求 `/space/plan/task_plan` + `/space/plan/task_ik`，旧的 `/space/tray/scene/task.json`、`task_ik.json` 保留给兼容/旧调用；改路由时两者都要能取到同一份结果。页面把最后一次规划信息暴露在 `window.__PLAN_LAST={service,service_path,plan_ms,ik_ms,q,...}`，验收要读到 `service:"task_plan"` 与 `service_path:"/space/plan/task_plan"`，不能只看页面文字。
- 规划不是学习策略：YOLO 只给源件位姿；`task_plan2(occ,n,src)` 解析每侧 tray 30 槽占用掩码，空槽按蛇形顺序生成目标序列（靠观察者一排先填、逐排交替方向），每个目标槽从剩余 `src` 源件里挑 XY 最近的一件；每件固定 6 航点 `approach(源 z+50, grip0)→pick(源,0)→lift(源 z+50,1)→over(目标 z+50,1)→place(目标,1)→retreat(目标 z+50,0)`，所有航点 Z 再加 `TOOL_LEN=86.6mm`（法兰→工件中心），`safe_ok` 检查抬升/水平移动都在 50mm 安全层。
- `task_ik.json` 调 `space_tray_scene_ik.build()` 把每个航点解 6 轴关节关键帧并按 `md5(occ|n|src)` 落盘缓存（只留最近 8 份）；实测 48 件 288 关键帧、errMax≈0.4mm，首次未缓存解算 ~5.9s、命中缓存 ~0.2ms。页面播放对关节角线性插值，每段耗时固定正常速度 `max(240ms, 直线距离/300mm/s, 最大关节角差/200°/s)`（不再有倍速）；当前只驱动仿真页面，未接真机 8793 授权执行链。
- 验收顺序：页面 `/space/plan` 在线试算（task_plan 返回 R/L 步数与 `safe_all`；task_ik 返回 `ok` 与 errMax）→ 场景页硬刷后 ① 视觉引导（`__VISION_LAST` 检出/归槽数、`__PLAN_LAST.service`）→ ② 上料观察 `stepInfo` 推进；服务改动需重启 `zmax-space-8888`，旧标签页必须 `Ctrl+Shift+R` 才能加载新脚本。

## 场景页状态条可读性（用户会嫌长句挡画面）

- `#stat` 是绝对定位在画布上的状态条；没有宽度约束时 `inline/div` 里的长句会单行横跨整个舞台，盖住场景。CSS 必须带 `max-width:min(560px,calc(100vw - 400px)); white-space:normal; overflow-wrap:anywhere; line-height:1.45`（已有 `position/left/top/z-index/font` 保留）。
- 文案要主动短写：完成态优先保留「步骤名 + 关键结果 + 下一步」，例如 `✓ 视觉引导(YOLO) · 计划冻结 R24/L24 (48件) → 点 ② 上料`（约 42 字/单行 25px 高）；不要写成「视觉引导完成 (YOLO) · 计划已冻结: R 24 步 / L 24 步 · 共 48 件 · 源=YOLO检测的桌面方盘 目标=T1/T2 空槽 → 点 ② 上料 按此执行」这种长句。
- 同类长句一起缩短：扫描中 `扫描 x=..mm · 方盘 a/b · 料盘 c/d`；YOLO 推理中 `YOLO: N 框 · 归槽 R../L.. → 规划中…`；完成 `✓ YOLO 引导 R../L.. (N件) · Ns → 点 ② 上料`；空盘 `YOLO: 方盘已空 · 0 件可取 → 先 ③ 换盘`；上料 `▶ 上料(①计划) R../L..`。
- 验收改页面文案/布局：重启 `zmax-space-8888` → 浏览器硬刷 → 跑 ① 后读 `#stat` 的 `innerText.length`、`getBoundingClientRect()` 和 `getComputedStyle(#stat)`（`whiteSpace:normal`、`maxWidth:560px`、`overflowWrap:anywhere`），确认单行/自动换行且高度不压住下方清单。
- 改完页面脚本必须让用户 `Ctrl+Shift+R`：旧标签页里仍是旧 JS，刷新前看到的仍是旧文案/旧布局。

## 真值几何口径（保留，供不用 YOLO 的链路/诊断对照）

- 服务端 `space_tray_scene_task.py::task_plan2()`：方盘件名义坐标 `lx=-12*pt/2+modW/2+k*pt`（`pt=modW+2`）、`z=pan.z+H/2-modH/2-4`；目标槽 `_slot_xyz`：`spanX=nX*mX+(nX-1)*gap`，`lx=-spanX/2+mX/2+rc[0]*(mX+gap)`，y 同理，`z=tray.z+T/2-mH/2`；有 `src` 实测坐标时优先用它并写 `mod_measured=true/mod_delta`，否则用名义网格。例：D2 `[765,-297.5,20]` k=11 → `[765,-163.31,31]`；T1 `[650,50,5]` rc=[2,0] → `[814.7,-119.11,5]`。
- 旧口径的 `panSources()`/`trayOccupancy()` 仍保留作无 YOLO 时的对照/兜底函数，但页面 ① 正常路径走 YOLO；回答「视觉引导怎么算位姿」要先说清是“页面渲染图像→真实 YOLO→PnP 反投影→已知平面约束”，不是直接读 truth。

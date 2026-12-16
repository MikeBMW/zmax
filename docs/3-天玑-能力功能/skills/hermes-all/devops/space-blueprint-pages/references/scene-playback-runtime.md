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

## 看门狗与遮挡：重启 rAF 链要用代次

- `document.hidden` 只能拦后台标签页；窗口被另一个窗口遮挡时 Chromium 也可能暂停 rAF 但 `hidden===false`。看门狗在前台超过 ~6s 无新帧时应直接重启动画循环，而不是只在 `!PLAY.loop` 时补一次。
- 重启用 `PLAY.gen` + `scheduleTick()`：每次 `startTick()` 递增 gen，旧 rAF 回调发现 gen 不符就退出，避免出现双循环。`visibilitychange` 回到可见且 `PLAY.on` 时同样 `startTick()`。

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

## 视觉引导位姿口径（场景页）

- 当前 `/space/tray/scene` 的 ① 视觉引导不是从顶视相机像素做 CV：`runVision()` 只是播放扫描光束动画，实际位姿来自场景真值对象——`PANBY_ID`/`TRAYS` 的世界坐标过滤桌面区域，方盘给中心 `(x,y)`+`Rz`，料盘给中心 xyz；`panSources()` 遍历可见模块 mesh 世界坐标，按最近方盘槽归成 `id@盘:k@x,y,z`；`trayOccupancy()` 用 30 槽位中心 ±9mm XY/±7mm Z 生成占位掩码；查询串 `occ+n+src` 交服务端 `/task.json`。
- 服务端 `space_tray_scene_task.py::task_plan2()`：方盘件名义坐标 `lx=-12*pt/2+modW/2+k*pt`（`pt=modW+2`）、`z=pan.z+H/2-modH/2-4`；目标槽 `_slot_xyz`：`spanX=nX*mX+(nX-1)*gap`，`lx=-spanX/2+mX/2+rc[0]*(mX+gap)`，y 同理，`z=tray.z+T/2-mH/2`；有 `src` 实测坐标时优先用它并写 `mod_measured=true/mod_delta`，否则用名义网格。例：D2 `[765,-297.5,20]` k=11 → `[765,-163.31,31]`；T1 `[650,50,5]` rc=[2,0] → `[814.7,-119.11,5]`；6 航点 z 加 `TOOL_LEN=86.6` 供 IK，`/task_ik.json` 解关节关键帧。
- 回答“视觉引导怎么算位姿”必须先说清：这是仿真内真值几何口径（不是相机图像检测）；若要真实 CV，需要另接顶视相机帧 + 检测/像素到世界变换，当前页面没有。

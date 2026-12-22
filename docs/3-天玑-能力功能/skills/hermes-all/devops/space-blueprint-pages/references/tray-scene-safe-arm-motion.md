# tray/scene 机械臂无碰撞、无瞬移轨迹规划

适用于 `tools/space_tray_scene_page.py` 里 ② 上料/⑦ 上料翻面/换盘等场景内 URDF 回放动作（不是真机伺服）。

## 被问“机器人动作怎么驱动”时的口径
- 场景内驱动链：`runRedLoad/runFlipLoad` → 每件调 `_flipArmTo` → `_flipPlanPath/_flipPlanViaRoute/_flipPlanViaKeys`（VHV/绕基座 → 10mm 加密 → 加权 IK → 余量/累计转角检查）→ `_flipSmoothPlan`（相邻关节 ≤0.035rad）→ `_armAnim`（rAF 逐帧写 6 个关节角，按逐段角速度 ≤1.5rad/s 分配时间）→ Three.js 正向运动学刷新外形；翻转电机另走 `_flipTheta` 500ms。没有伺服/力矩/动力学，只是运动学规划回放；真机是另一条链（授权 → 珞石 xCoreSDK → EtherCAT），别混为一谈。
- **回答“最后动作是什么”**：② 上料最后一段是 `parkRed`（空手抬回 `Z_RED=300`）；⑦ 上料翻面每侧最后是 `park`（空手抬到 `Z_FLIP=430`），全部完成后 `runFlipLoad` 再把翻转电机从 180° 回 default 90°（500ms）。不要答成取件/放置。
- **回答“怎么实时驱动”**：当前 Three.js 只回放预计算关节关键帧（`_armAnim`）；`anim_state` 只是窗口间镜像同一套回放，不是真机实时。要真实时必须改成状态直驱：① 从 Orin/控制器 20–50Hz 取 `joint_states` 的 `q1..q6`（`zmax_data/rokae_sdk/tcp_out/latest.json` 带 `joint` 6 轴角且 `ts`/`src` 新鲜时可直接换算；只有 TCP、`joint` 全 0 或陈旧时才需每帧以上一帧 q 为种子 IK，奇异/遮挡处会漂移抖动）；② WebSocket/SSE 或 20Hz 轮询 `arm_state` 推 `{ts,R:[6],L:[6]}`；③ 页面提供绝对关节写入入口直接改 6 轴+`updateArm`，绕过 `_armAnim` 时间轴，画面标帧龄、>300ms 判陈旧保持姿态不跳；④ 两条路线分清：只读监视（真机/仿真 joint_states → 8888 → 场景跟随）vs 真机闭环（浏览器只发目标到 8793 授权 → 珞石 xCoreSDK/EtherCAT，再回读真值），绝不让浏览器关键帧直驱真机。
- **回答“这个页面的机器人到底怎么控制”**：先给定性——只驱动浏览器内 Three.js 仿真臂（改 `ARMS[side].q[6]` → URDF FK → 重绘），不下发真机；依据是代码钉死 `real_send=False`（`tools/space_exec_service.py` 头注“只作用于浏览器 Three.js 场景, 不下发真机”；`GET /space/skill/exec` 与 `/space/skill/orchestrate` 实时返回 `"real_send": false`、`scene_connected/page_age_s`）。再给链路：① 视觉引导 = 离屏渲两帧 → `POST /space/tray/scene/yolo_vision`（`gui-venv311` 子进程跑 YOLO 权重 + 4 点 PnP 冻结计划）；②/③/⑦ = 页面内 IK → VHV → 余量/碰撞 → `_armAnim` 关键帧写 q；🤖 SmolVLA / 🧠 INTACT 看场景驱动 = 页面渲 224×224 → 8888 模型端点 → action 换 TCP/关节增量 → IK → 右臂 q；自动调度 `#bState` = `POST /space/skill/orchestrate`（VEH.5.522）→ `space_scene_cmd` 指令通道（页面轮询 `/space/tray/scene/cmd.json?since=N` 并 `cmd_ack`，`_execSceneCmd` 的 `joint/tcp` 走 `_driveQ`/`ikSolve`，`REDLOAD/FLIPLOAD/PLAY` 在跑时拒绝）。8797 在本页只有只读引用（`/api/urdf`、`/api/place_cells`、`ar_mj_q.json`），8793 零引用。安全通道/引力坑只算显示；上报/录制/导出只落文件。
- **回答“关节 J1–J6 怎么实现”**：面板 `#jog`（HTML 段 + 脚本块）选 R/L、步长 1/5/10/30°（内部 rad）、12 个 `data-i/data-s` 按钮；`pointerdown` 立即 `jog()`，280ms 后每 90ms 连发，`pointerup/leave/cancel` 清，`click` 用 700ms 窗口防重复计步。`jog()` = `stopPlay()` → `__S.setArmQ(arm,i,s*step)` → `fmt()`。`setArmQ` 只有 `a.q[i]+=d; updateArm(a); draw()`：**无插值、无限位、无碰撞检查**。`updateArm` 用 `armPoints`（rpy + Rodrigues 6 轴链）出 7 点 → 圆柱 `scale` + `quaternion.setFromUnitVectors` 摆位 + 球/法兰/TCP 更新。初始 `q0` 取 `scene.json` 的 `arms[K].q_rad`（优先 `zmax_data/space_tray_scene_home.json`，否则 `HOME_Q_DEG=[-31.0,-21.3,-108.6,-130.1,79.1,-6.4]`）；↺ 回待机 = `resetArm` 回 `q0`；💾 保存默认 = rad→deg `POST /space/tray/scene/home` → `save_home_pose()` 校验 6 数且 `|角|≤720°` 后原子写，成功同时改页面 `q0`。点动只停 `PLAY`，不停 `REDLOAD/FLIPLOAD`（下一帧会被 `_armAnim` 写回）。HMI 点动直接调 iframe 的 `setArmQ`（3°/下），`|q|>2.75 rad` 只告警不截断。
  被追问“点 −/+ 后哪里的代码响应 / jog 是啥”时给调用链（全在页面内联模块脚本，无 `fetch` ⇒ 服务端日志无痕迹）：`pointerdown` 监听 → `go()=jog(i,s)` → `stopPlay()` → `__S.setArmQ(arm,i,s*step)` → `a.q[i]+=d` → `updateArm` → `armPoints`（URDF FK）→ `draw()` → `fmt()` 写 `#jv0..5/#jtcp`；`jog` = 机床“点动”（按一下转一格、按住连转，`i`=关节 0–5、`s`=±1、`step`=弧度）。
- 这类“怎么控制/怎么实现”答复纪律：先一句人话结论，再列链路，每条断语带文件行号或实时 curl 字段（`real_send`、`page_age_s`、`home_saved`）；不要凭文件名/端口/按钮 title 推断，读源码 + 打一次在线 endpoint 后才下结论。

## 不动诊断（先查数据源，不要先判页面挂）

- 先读 `/space/tray/scene/scene.json` 的 `arms`：若 `src=home_pose_fallback` 且 `err` 提示读不到 `zmax_data/ss_live/ar_mj_q.json`，页面是在显示 `home_saved`/HOME 待机位，臂当然不动——550C 等没有 AR 关节流的机器就是这样。顶部 `臂关节数据 0s 前` 可能只是 fallback 口径，不代表真机实时。
- `ar_mj_q.json` 是 8797 AR 页经 8802 `/armq` 推送的“页面计算关节”，不是机器人真值；AR 页一关它就停在最后时间。真机当前关节看 `zmax_data/rokae_sdk/tcp_out/latest.json`（`rokae_xcoresdk/endInRef`，有 `joint` 与 `ts`）。要让 550C 跟真机，必须把该关节流持续转成 550C 的 `ar_mj_q.json`（或已有桥），缺失时就是静态待机，不是页面卡死。
- 同时证服务没挂：`/space/tray/scene/scene.json` 的 `generated` 是当前时间、`/space/tray/scene/arm_state` 的 `page_age_s` 很小、`cmd.json` 的 `pending/running/last` 空闲、`anim_state.json` 的 `age_s/on` 反映最后动画。这些正常 + 无输入命令 = 不动是“没有数据/没有调度”，不是服务冻结。
- 浏览器/无头首帧截图可能空白：`window.__TSC` 暴露了 `renderer/scene/cam`，等一帧或调用 `__TSC.renderer.render(__TSC.scene,__TSC.cam)` 后重截，并用 `renderer.info.render.calls`、`scene.children.length` 验证真的在渲染；不要把首屏空白当成页面挂了。
- 场景页按钮（自动调度、SmolVLA/INTACT 看场景驱动）驱动的是浏览器 Three.js 仿真臂（`real_send=false`），不等于真机伺服实时反馈；真机实时跟随是另一条只读/授权链。

## 必须遵守的规划结构
- **每个水平移动都走 VHV**：当前位 → 原地垂直抬到安全高度 `Z` → 水平（必要时绕基座圆弧）→ 目标 xy 正上方 → 垂直下降。`horiz<2mm` 才走纯垂直升降。
- 安全高度：翻转电机/高位夹持链路 `PHYS.Z_FLIP=430`（新结构夹持中心固定在旋转轴 z=200，叉/模块翻转包络最大 z≈246）；红环直入 `PHYS.Z_RED=380`（不是 300：翻转电机刚体顶面 z≈248 + 连杆半径 58 + keep 3 ≈309，300 高位经过时真实规划会被刚体碰撞拒绝）。高度必须高于途中所有夹具/翻转包络并含连杆半径余量。
- **禁止沿 TCP 直线直接跨过机械臂底座**：直线段到 base xy 的最近距离 `< PHYS.AVOID_R(300mm)` 时，必须绕半径 `ARC_R(350mm)` 的圆弧；否则手臂经过底座正上方奇异区，CCD 会翻肘/折到桌面下。
  - 方向要停留本臂半区：R 臂 home/回源用 `cw`，源→tray 用 `ccw`；L 臂反过来（home/回源 `ccw`，源→tray `cw`），两臂在 y 向拉开。
  - ⑦ 翻面：R 全用 `cw`、L 全用 `ccw`，直连源→夹具→tray 且不跨底座。
- **必须做机械臂—桌面刚体碰撞检查，不只查 TCP，也不只查 z=0 平面**：`armPoints(q, base)` 返回带 `.z` 的点；连杆球半径 `[58,58,58,58,30,30]` 对应 `pts[1..6]`，`ARM_RAD[i]` 对应 `pts[i]→pts[i+1]`（i=2..6 为臂杆，i=7 工具段）。
  - `clearance = min(pts[i].z - ball_r, lerp(pts[i],pts[i+1],t).z - ARM_RAD[i])`，对 t∈{0,.5,1} 取样。半平面 `z=0` 只作兜底；桌面物体（桌板/桌腿/桌面平板/料盘/方盘/翻转电机/桌面光模块）另建刚体 collider（`RIGID`，AABB/OBB，带 `userData.collision=true/rigid=true`）。
  - **方盘必须拆成盘底 + 四壁 5 个 OBB，不要当实心块**：盘内空腔要允许吸嘴伸进去取件；翻转电机 collider 必须排除 `forkRot` 叉指，否则正常夹持位会被误判撞叉。
  - **光模块动态 OBB 缓存必须排除 `CARRY.has(g)`**，并在 `_rigidCollidersSnapshot()` 再次排除：搬运件若在缓存里留下松手前的旧位置，运行期每拍 `checkCollisions` 会误报刚体碰撞并置 `ESTOP`、把当前上料以 `{cancel:true}` 取消（几分钟后缓存刷新又自动解除）。刷新在 `_flipArmTo()` 开头与 `checkCollisions` 约 600ms 节流调用。
  - `_ptColClear()` 求点到 AABB/OBB 的有符号余量（外正内负），`_segColClear()` 沿线采样，`_flipClear()` 合算 7 段连杆 + 吸嘴端面点 + 吸盘本体胶囊 vs 刚体；`checkCollisions()` 实时对当前 R/L 关节角跑同一函数，`hits` 时报警/急停（诊断用 `window.__RIGID.{count,list,checkArm,hits}`）。
  - **collider 必须缓存，不能每次 `_flipClear` 扫 800+ 模块**：`refreshRigidColliders()` 一次性构建 `RIGID.static`（桌/腿/平板/料盘/方盘底壁/翻转电机）和当前桌面模块 OBB 缓存 `RIGID.mods`（按 `_onTableXY` 过滤，`CARRY.has(g)` 跳过）；`_rigidCollidersSnapshot()` 只在缓存上排除搬运件。若每调一次 `_flipClear` 都遍历 `MODALL` 做 `wpos/updateMatrixWorld`，规划会从约 0.1s 退化到 10s+；`_flipClear` 逐段还必须先用 collider 外接盒粗筛再采样，否则 7 段×100+ collider 会把规划拖死。`window.__NO_RIGID=true` 只用于隔离调试，交付必须关。
  - 规划点必须 `err<=1.2mm`、`clearance>=PHYS.CLEAR_MIN`、相邻采样关节跳变 `<=PHYS.MAX_DQ(0.4rad)`；任一不满足就换 IK 分支/换路线，**不要为了让某槽通过而降低 CLEAR_MIN**。负余量的候选轨迹是“规划器提前算到会穿桌/穿物”，必须拒绝，绝不能放行执行。
  - 目标点 `z=5/32/64mm` 时，手腕/臂杆仍可能低到 0~2mm 余量；这类姿态要么换分支，要么不要选该槽/该路线。红环直入要排除 tray 世界 `x>700` 的远列槽位（`traySlotWorld` 后过滤），否则低位远伸必然贴桌。
  - 判定“碰撞了么”先看区分：`PHYS.log` 只记录**已执行**段，里面 `minClr` 为正/不小于阈值说明没穿桌；页面上报“轨迹不可行 ... clr -4.1”是**执行前的规划拒绝**，没有发生真实碰撞。答复先一句“没撞，是安全规划拒绝下一步”，再给槽位坐标与余量数值。
- **采样密度**：全局 `PHYS.DS=10mm`；但低位目标/近奇异处的局部 IK 每 10mm 可能需要 0.5rad 以上（不是真跳变，是采样太粗），垂直升降用 `_flipVerticalPath(...,{dz:1~2})` 或更密采样，再由平滑层统一重采样。
- **关节连续性必须单独做（且平滑不等于限速/限总转角）**：`PHYS.MAX_DQ=0.4rad` 只是规划可行性上限，不是视觉平滑度；0.32rad≈18°/样本在一帧里看起来就是“某个轴突然自己猛转”。选中路径后一律过 `_flipSmoothPlan(arm, plan, {keepClear})`：相邻样本关节变化 `<=0.035rad`（约2°），每个插值点重查桌面余量，插值后碰撞就弃这条轨迹。
  - **`_flipSmoothPlan` 只加密样本间距，管不住两件事**：(a) 总时长按 `len/speed` 平均分配时，绕基座圆弧段关节角速度可能是直段的数倍，单帧仍跳 5°~8°；(b) 标准 CCD 在 6 轴 3 自由度冗余下会让腕部在路径中途绕大圈再转回（`jTot` 可达 170° 而净转角≈2°），平滑后画面仍是“突然甩腕”。要真正约束大角度旋转，三层一起做：
    1. **加权最小范数 IK** `_flipIkWeighted(q0,target,50,0.25)`：数值 Jacobian + `A=J W^-1 J^T + 60I`，`_FLIP_JW=[1.0,1.0,1.0,3.0,5.0,3.0]`，单次迭代步长上限 0.06rad；腕部权重越大越不愿动，由 J1/J2/J3 承担搬运；仅在 err>1.2mm 时才回退 `ikSolve` CCD。实测同样任务 J4/J5/J6 累计转角从 130°~170° 降到 J4≈50°、J5≤35°、J6≈4°，碰撞余量还从 3mm 级升到 90mm+。
    2. **单次搬运关节累计转角硬限** `_FLIP_TRAVEL_MAX=[3.25,2.6,2.6,2.0,2.0,1.5]` rad（J1 约186°、J2/J3 约149°、J4/J5 约115°、J6 约86°；J1 前后搬运允许较大）；`_flipTravelOk(qs)` 不通过就拒绝该规划（前向/反向/route/key 四条路径都要查），不能只靠最后兜底。⚠️ J1 不能用 3.0rad（171.9°）：左臂取后灰桌远端绿件（如 `y≈907`）时完整路径 J1 累计约 172.8°，会被误拒并让全量翻面停在第 11 件；3.25rad 留余量且单帧仍 ≤0.035rad、角速度仍 ≤1.5rad/s，不要因为一件失败就把累计限整个删掉。
    3. **逐段时间参数化**：每段取样点用 `wMs=max(dq/_FLIP_JSPEED_MAX, segLen/speed)*1000`，`_FLIP_JSPEED_MAX=1.5` rad/s（约86°/s），`dur=sum(wMs)`；动画里把线性时间 `k` 用累积权重 `segCum` 二分映射回样本位置（不是 `sp=k*(N-1)` 均匀扫过所有样本），再在段内线性插值。否则细小样本被均匀压缩到同一时长，峰值速度 = 最大单步/样本均分时间，实测 `frameMaxStep` 仍会到 0.136rad；逐段限速后为 0.05rad（≈2.9°/帧）。`dur` 上限 12000ms，若被截断要同步放大 `peakSpeed` 记录；正常动画不要用 `__FAST_MOTION`。
- **换分支只能在空中平滑换**：前向/反向失败时不要替换起点关节硬接（会在源点甩轴）。回退顺序：先 `_flipPlanViaRoute`（沿原 VHV 抬升→绕基座圆弧路点，用 `_flipPoseCands` 选离当前关节最近的安全解，每两点用 `_flipJointBridge` 关节线性桥接并查余量，到目标正上方后垂直下降）；再 `_flipPlanViaKeys`（升到高位→空中桥接→垂直下降），前提是桥接段桌面余量够、TCP 高度 `>=340mm` 且离 base xy `>=120mm`。桥接到低位槽若余量变负/过低，只能换目标姿态分支或换槽，不是降低阈值。

## IK 分支与关节连续性（核心坑）
- `ikSolve` 默认把所有关节 clamp 到 ±3.0rad（约 ±171.9°）。目标在后方灰桌 `x=-660`、`y≈0` 时，基座 yaw 接近 ±π（如 -3.09rad），±3.0 clamp 会导致末端差 4mm、碰撞分支误判。场景规划要把 `ikSolve` clamp 放宽到 ±3.25，并用 `yaw = atan2(dy,dx)`（clamp 到 ±3.25）作为 base seed。
- 局部 CCD 从上一帧 pose 出发可能收敛到肘/腕穿过桌面的分支。每步候选解析：
  1. 先试 `qprev`（局部连续），满足 err/clearance 且 clearance≥60 才直接返回；
  2. 否则试 `qprev`+yaw、`arm.q0`+yaw、`arm.q0`，以及单关节 ±0.5、肩(2)+肘(3) 组合 ±0.5/1.0/1.5 的种子；按 `min(clr,200)-250*(dq/maxdq)` 选，既避碰撞又不超过单步跳变；
  3. 不要求只追求最大 clearance；clearance 低时用评分挑近而安全的分支。
- 前向规划失败时，可从**目标终点多分支**反向规划（目标→原路退回当前 TCP），要求退回到当前关节的最大差 `dqEnd <= 0.8*maxdq` 才能把路径反转接回当前姿态；超过就拒，不要硬接（否则起点会瞬移/重新构型）。反向候选也要过 `_flipSmoothPlan`，平滑后碰撞的候选直接淘汰。
- **前向/反向规划都要做完整多槽校验**：`limit:1` 只覆盖第一槽，失败常在后面的槽（关节极限/肘腕低位/远列）；必须用 `__FAST_MOTION=true` 跑完整 12 件（红环 `runRedLoad()` 和绿环 `runFlipLoad()` 都要双臂 12/12），并验 `__REDLOAD/__FLIPLOAD.done === total`、`window.__LAST_LOAD_ERR == null`、`#stat` 以 `✓` 开头。只测 `limit:1` 或只看 done 数字不够：上料翻面曾卡在 L 第 11 件（远端绿件 J1 累计 172.8° 超 171.9° 上限）。

## 动画与取消 token
- 机械臂动画用 `_armAnim(gen,dur,fn)`：每帧推进最多 33ms（`dt` clamp 到 33ms），页面掉帧时宁可慢放也不能一帧跳过一大段；`q` 在连续采样间线性插值，不直接跳 IK 分支。
- `_flipAnim` 供 `_flipTheta` 用真实 wall time，翻转 0→180° 要 `dur=500ms`，`_flipTheta` 的 θ 用原始 `t`（不走 ease）才是匀速 500ms。
- **取消 token 要覆盖所有动作状态**：`FLIPLOAD` 与 `REDLOAD` 是两个独立 token 但共用 `_flipAnim`/`_armAnim`；取消检查必须写 `((gen===FLIPLOAD.tok&&FLIPLOAD.on)||(gen===REDLOAD.tok&&REDLOAD.on))`。只在 `_flipAnim` 里查 `FLIPLOAD` 会让 `REDLOAD` 第一次 await 就以 `{cancel:true}` 立刻退出。停止按钮的条件也要含 `REDLOAD.on`。
- 抓件后先 `scene.attach(g)`（保持世界坐标）再 `ctx.carry=g; CARRY.add(g)`；放件后 `CARRY.delete(g)` 并还原 quaternion（红环直入保持 `qStart`）；翻转件 attach 到 `unit.fork` 局部 `(unit.clampX,0,0)`、quaternion identity，取出再 `scene.attach`。

## 全量动作失败/停止的竞态与“卡住”口径
- 用户说“又卡住了”先做状态取证：读 `#stat`、`__REDLOAD/__FLIPLOAD` 的 `{on,done,total}`、`window.__LAST_LOAD_ERR`、`__LIVE_ARMS[side]`；不要先归因于旧缓存/让他刷新。典型现场：`on=false`、`done=10/12`、`#stat` 仍是进度行而不是失败行，就是一侧规划异常后另一侧的进度把错误文案覆盖了。
- **禁止只用 `await Promise.all(ps)`**：Promise.all 在首个失败时立即 reject，另一侧还在当前 `_flipArmTo` 中，完成后写进度到 `#stat`，把 catch 里的“失败: …”覆盖；随后另一侧下一次检查 `on` 才取消。改成包一层 catch 的 `Promise.allSettled`：首个 rejection 设 `firstErr=e; FLIPLOAD.on=false`（红环用 `REDLOAD.on=false`），另一侧下一帧/循环头立刻 `throw {cancel:true}`；全部 settle 后 `if(firstErr) throw firstErr`。
- 件循环写完模块状态后、写进度 `#stat` 前必须再查 `if(gen!==tok || !on) throw {cancel:true};`，防止 abort 后旧一侧覆盖终态。
- `_flipArmTo` 规划失败 `throw` 前先 `_live.on=false`，否则 `__LIVE_ARMS[side]` 永远 on，安全通道打开逻辑会以为动作还在。
- 两个上料按钮都要“再点停止”自洽：`bTask` 点击时若 `REDLOAD.on` 则 `REDLOAD.tok++; REDLOAD.on=false; stat='上料已停止'; return;`，否则调 `runRedLoad()`；`bFlipLoad` 同理。`runRedLoad` 里“再点按钮可停止”的提示只有按钮真做 toggle 才成立。
- catch 里写 `window.__LAST_LOAD_ERR=message`（红环另写 `REDLOAD.err`）；`#stat` 显示 `上料失败/上料翻面失败: <消息>`。`_flipArmTo` 的 `jtravel` 错误附具体关节 `J{j+1} {deg}°>{maxDeg}°`（`_flipTravelOk` 已返回 `j/deg/maxDeg`，前向/反向/route/key 四条路径都要填），别只回 `jtravel`。
- 规划本身实测 `planMs≈3~11ms`（`PHYS.log` 带 `planMs`）；页面/动作停住先查逻辑失败与竞态，不要误判成 IK 慢。

## 控制目标点（TCP）≠ 显示/吸取点（必须分清）
- `_flipArmTo(arm, target, ...)` 的 `target` 是 **TCP（`tool1`/吸盘法兰参考点）**，IK 与规划必须用它，不能改成吸嘴端面。
- 吸取点（吸嘴端面）高度 = `TCP.z - abs(arm.mouth)`：右手单吸盘 `mouth≈81.6mm`，左手 ee4 `mouth≈95.6mm`。模块中心到 TCP 的换算 `CUP = mouth + H/2`（H=10）：右手 86.6、左手 ee4 100.6。
- ② 上料取/放目标必须写 `p[2]+CUP` / `s[2]+CUP`（或 `cz+CUP`、`dz+CUP`）；若把模块中心 z 直接当 TCP 目标（如旧 `p[2]+1`），吸嘴会再往下陷 86.6/100.6mm 直接穿桌。
- 界面/数据空间的“目标点”默认应显示吸取点（`tp - [0,0,mouth]`），同时保留 `tcp_xyz` 控制点字段；控制用 TCP、显示用吸取点，不能混为一个字段。

## 显示/上报口径与 IK 残差（目标点=吸取点，TCP 另存）
- `__WP_NOTE_TARGET(side, suction, tag, tcp)`：`suction = tp - [0,0,abs(arm.mouth)]` 写进航点 `xyz`（圆圈/白球/面板显示这个）；TCP 写 `tcp_xyz` 供控制与对比。`__WP_NOTE_TARGET_POSE` 按 `tcp_xyz || xyz` 匹配姿态；`__WP_GET_CURRENT` 同时返回 `xyz`（吸取点）与 `tcp_xyz`。
- `arm_state.page.R/L` 上报 `mouth`；`/space/dataspace` 对比表拆两行且左右同行对齐：`吸取点 xyz (mm) · 吸嘴端面`（左目标吸取点/右当前 `tcp.z-mouth`）与 `TCP 控制点 xyz (mm)`（左目标 TCP/右当前 TCP）。
- 暂停时左右差 ~0.05–0.2mm 属正常 IK 末端残差（同段规划日志 `maxErr` 同量级；任务公差 xy±0.8/z±0.4mm），不是坐标系或吸取点算错，先算合位移再答。

## 世界坐标轴显示（保持比例，宁小勿大）
- 场景世界系 mm；原点 `(0,0,0)` 在右臂底座（R base [0,0,0]，L [0,500,0]），桌子长 1600mm。
- 新增 `worldAxes` group（`userData.noFit=true` 不参与自动取景）；材质/标签/原点球 `depthTest:false`、高 `renderOrder` 防桌面遮挡。标签用 CanvasTexture sprite（白描边 + 彩字）。
- 老倪对比例很敏感：300/360/300mm 和 150/180/150mm 都被嫌大，最终取 **X=50 / Y=60 / Z=50mm**、杆半径 0.8、箭头 2.6×6.5、标签 scale≈0.020、原点 halo 2.7/dot 1.5。以后加辅助显示先按场景尺度缩到约 3% 桌长，别默认画几百 mm。

## ② 上料（红环直入，不翻转）
- 按钮 `#bTask` 已绑定 `runRedLoad()`，不再依赖 ① 计划。
- 源：灰桌红盘 `GR_tab0`(x=-660,y=50) 的 R 臂 / `GR_tab1`(x=-660,y=450) 的 L 臂；目标 `R_tray1`/`L_tray1` 空槽。
- 槽位排序：R 按 y 升序（只用 tray 低 y 半边），L 按 y 降序（只用高 y 半边），同时过滤 `p[0]>700`；避免两臂在 y=250 附近相交，也避免低位远伸贴桌。
- 源→tray 用 `dirTray`（R ccw / L cw），回源/去 tray 用 `dirSource`（R cw / L ccw）。
- 取件 keep 模块平放姿态；放件设置 `g.position` 和 `g.quaternion.copy(qStart)`，不要翻转。

## ⑦ 上料翻面接入安全规划
- 取件、送夹具、回抬、取翻转件、送 tray、停靠全部走 `_flipArmTo(..., {Z:PHYS.Z_FLIP, dir:side==='R'?'cw':'ccw'})`，不再用旧的逐段目标点/关节插值。
- 两台翻转电机同向：`yaw_deg=0`，叉指都沿 +X 指向黄色桌子；旋转轴 X 与两叉中心线重合；夹持中心世界坐标 `_flipClampWorld(u,θ)` = `axis + Rz(yaw)·(clampX,0,0)`，**与 θ 无关**（两台均为 `(120,y_axis,200)`；`clampX=x0+tL*0.80=120`，靠叉尖，不要回调到 92）。
- 送夹具前在 `_flipArmTo` 的 `quat:{from:qStart,to:yawQ}` 中把模块朝向 slerp 到叉 yaw；到 clamp 后 `fork.attach(g)`、局部 `(unit.clampX,0,0)`、identity。
- 夹具回 0°/翻转/回 default 全用 500ms；翻转阶段靠 500ms `_flipTheta` 完成，不靠帧数。

## 验证脚本口径
- `window.__PHYS.log` 记录每段 `{tag,side,samples,len,minClr,frameMinClr,maxDq,frameMaxStep,maxErr,dur,dir,jTot,jMax,jSpeed,net}`；`dir` 可能是 `vertical/ccw/cw/route/key`。`jTot`/`jMax`/`net` 是六关节的累计转角/最大单步/净转（度），`jSpeed` 是逐段峰值关节角速度（rad/s）。验完检查：`minClr` 满足安全阈且所有已执行段为正；平滑后 `maxDq<=0.035rad`；`maxErr<=1.2`；`jTot` 不超过 `_FLIP_TRAVEL_MAX` 换算的度数；`jSpeed<=1.5`；`frameMaxStep<=0.05rad`（正常动画，不是 FAST）。`__FAST_MOTION=true` 时 `dur=1`，`jSpeed` 不具参考意义，只看 `jTot/minClr/done`。
- 排障补充：规划器拒绝原因会写在 `__REDLOAD.err` / `__FLIPLOAD.err` / 页 `#stat`；反向/回退诊断看 `window.__PHYS.revDbg` 与 `window.__PHYS.routeFails`（含 `why: bridge-low/bridge-clr/desc/lift`）。
- 快速模式 `window.__FAST_MOTION=true`：`_flipArmTo` 跳过动画直接落位且 `_flipAnim` dur=1；用于快速跑完整槽位校验，但**交付前必须关掉再跑一次正常 `limit:1` 真动画**，并检查浏览器 console 无错、tray 占用/模块状态正确。
- 翻转 500ms 验证：在 rAF 里记录 `unit.theta`，取从 `θ≈0` 升到 `θ≈180` 的时间差；无头浏览器帧率低时采样粒度会让读数略小/波动，允许 ±1 帧误差，不能把初始 90→0 复位算进去。

## 安全通道 / 引力坑可视化（流形引擎 solve_corridor）
- **后端是同一个流形引擎**：`/space/tray/scene/corridor.json` 的 `corridor_payload` / `corridor_points_payload` / `corridor_step_payload` 都调用 `space_manifold_service.solve_corridor`（与 `/space/manifold` 的 `/api/v1/manifold/plan` 同函数、同进程内核），返回必须带 `engine:"space_manifold_service.solve_corridor"` 和 `engine_service:"/space/manifold"`。用户质疑“流形服务不是启动了吗”时先 curl `/space/manifold/api/v1/manifold/status` (200) 与 corridor JSON 的 `ok/path/metrics/cargo`，不要因为页面没有再走一次 HTTP 就判定没接引擎。
- **安全通道默认必须按当前上料工序显示「后灰桌 → 前 tray」前后运动**：`#bCorr` 打开时，若有动作行选中用其 `from/to`，若正在播放用当前 kf 步；否则一律 `showFeedCorr(side, LAST_LOAD_KIND, tok)` 调 `/space/tray/scene/corridor.json?side=R&flow=feed&ring=red|green`，不要再默认落到全流程 plan 的第一个 mod 步——旧 `_side_plan` 的 mod 源来自前黄桌 `pan.pos_mm`，显示成前桌内部移动，和当前「后灰桌取件→前 tray 放置」工序不一致。
- `corridor_feed_payload(side, ring, env_mm, step_mm, src=None, dst=None, skip_id=None)` 全部从 `scene_payload()` 真源取几何：不传 `src/dst` 时按默认源 = 后灰桌 `x≈-660` 红环方盘（R y=50 / L y=450）或绿环方盘（R y=-297.5 / L y=797.5）按 k 排序第一件、目标 = 前 tray 空槽（与 `_redSrcSlots/_flipSrcSlots` 同排序：R 低 y、L 高 y，过滤 `x>700`）；传 `src/dst` 时用当前件的真实取放坐标（前端 `corrPlanPieceOnce` 每件传入），`skip_id` 从模块障碍集剔除被搬件。红环 6 个 wps 直入不翻转；绿环 8 个 wps 经翻转电机 `axis + (clamp_x·cos yaw, clamp_x·sin yaw, 0)`（`clamp_x=120`, z=200, θ0→180°）。`/space/tray/scene/corridor.json?flow=feed&from=x,y,z&to=x,y,z&skip=<id>` 映射到 `corridor_feed_payload(src, dst, skip_id)`。返回 `mode=feed_red|feed_green`、`goal`、`source`、`target`、`flip` 与 `cargo`（货物轨取 `pick→lift→over_flip→flip→over_tray→place`）。
- `LAST_LOAD_KIND` 跟最近一次动作：`runRedLoad()` 开头置 `'red'`，`runFlipLoad()` 开头置 `'green'`；安全通道与引力坑都随它取 red/green 前后运动通道。前端 `drawCorridor` 的 goal 必须优先 `d.goal`（兼容任意数量 wps），退路线用 `d.wps.find(w=>w.n==='retreat')`，不能固定 `wps[4]`/`wps[5]`（绿环 8 个 wps 会错位）。
- 默认前后运动通道返回后才能同时看到：紫色安全通道 Tube、橙色货物轨迹 `cargoLine`、红色膨胀障碍框、橙色目标球、红色引力坑；`corridor.json?flow=feed&side=R&ring=red` 红环、`ring=green` 绿环。旧的 `?side=R&i=0`/`?step=k` 只用于动作行点选全流程步，不应作为安全通道默认入口。
- **`#corrinfo` 信息条已移除，`corrInfo()` 是 no-op**：所有安全通道/引力坑/失败提示必须写 `statEl.textContent`（底部 `#stat`），否则用户看不到任何反馈。`drawCorridor()` 末尾统一 `_corrStat(d)` 输出：引擎名+服务、第 N 步、what、路径 mm、包络、最小间隙+pass、斥力盒/近邻、货物轨长度/间隙。
- **◎ 引力坑 是独立按钮**（`#bPit`）：打开时若 `CORR.children.length && CORR_LAST.ok` 直接 `_applyPitFrom(CORR_LAST)`，否则 fetch `/space/tray/scene/corridor.json?side=R&flow=feed&ring=` + `LAST_LOAD_KIND`，用 `_corrGoal(d)` 取目标（优先 `d.goal`，其次 `wps[4].xyz`、`cargo.place`、最后路径点），调 `_setAttractor(x,y,z)` 显示红色同心环；再点关闭并 `_setAttractor(null,null,null)`。`_attraMark()` 额外挂一个 CanvasTexture/Sprite 标牌“◎ 引力坑”（`depthTest:false`, `renderOrder:1000`），否则大场景里红色小环几乎认不出。
- **手动查看通道/引力坑时，禁止全流程步号同步覆盖目标**：`draw()` 每次都调 `_syncStepAttractor(step)`，页面初始化/首个 `draw(true)` 会把引力坑从当前 corridor 目标改成全流程第 1 步目标（如 tray 中心 `[650,50,155]`）；`/space/tray/scene/step_state.json` 轮询也会覆盖。`_syncStepAttractor()` 开头和 step_state 回调都必须守卫：`if(!PLAY.on && (CORR.children.length || PIT_ON)) return;`。验收安全通道打开后吸引子应等于所选前后运动通道的 `target/goal`（如红环 R `[485.3,-119.1,5]`），不是 tray 中心。
- **安全通道：每一件搬运只规划一次完整通道，禁止周期重算/按帧跟随**（用户明确纠正：一次动作不是规划很多次，通道不能在一段动作内一直变）：
  - 规划时机：`_redSideRun`/`_flipSideRun` 每件循环头设置 `ctx.piece={side,ring,src,dst,movingId}` 并调用 `_corrPieceStart(ctx.piece)`；仅当通道已打开且 `piece.side===CORR_SIDE` 时，`corrPlanPieceOnce(piece)` 调一次 `/space/tray/scene/corridor.json?side=&flow=feed&ring=&from=<源件>&to=<目标槽>&skip=<movingId>`；后端 `corridor_feed_payload(..., src, dst, skip_id)` 用传入真实起终点、剔除被搬件、绿环自动加翻转电机 waypoint 求一次完整通道（`solve_corridor`）。
  - 本件取件/翻转/放置/退避全过程中不再重算、不随臂位更新；下一件开始才按新源槽/目标槽重规划一次（一件=一次完整通道）。`#bCorr` 打开时若动作中，只按当前 `LIVE_ARMS[side].piece` 规划一次；空闲时 `showFeedCorr` 显示当前上料类型的静态完整通道。`runRedLoad`/`runFlipLoad` 开头重置 `CORR_SIDE=null`，由首件锁定显示侧（默认右臂，左臂不覆盖右臂通道）。
  - 禁止用 `setInterval(...,280)`/`corrLiveTick` 以 live `tcp` 反复调 `corridor.json`：那会把一次搬运拆成每秒 2~4 次求解，Tube/路径持续变（实测 3.4s 内 `req=8/ok=7`，红环路径 1281→1138→1075→990→866→754→650mm），语义不对且徒增服务负载。也不要在 `_flipArmTo` 的每个子阶段（pick/toClamp/place）各规划一次，那属于同一件的分段。
  - `window.__LIVE_ARMS` 可继续发布 `{on,side,tag,target,tcp,cupOff,movingId,piece}` 供打开通道/调试用，但只作一次性规划输入，绝不作定时重算源；`corrLiveStart/corrLiveStop` 仅保留空壳/清理，不再创建 interval。
  - **打开动作中的竞态坑**：`corrPlanPieceOnce()` 在 `#bCorr` 首次打开、`CORR.children.length===0` 时就被调用，入口/返回后的判断不能要求通道已存在，否则直接 return、页面永远不显示（`req=0`）。只在 fetch 返回后按 `rid===CORR_LIVE.req && tok===CORR_TOK` 丢弃过期结果；`_corrPieceStart()` 才要求通道已打开。
  - **验收**：不 await 启动 `runRedLoad({limit:1})`；开通道/动作中开通道，连续 4~5s 每 0.6s 读 `__CORRLIVE.{req,ok,n}`、Tube `geometry.boundingBox` 和 `#stat`：应保持 `req=1,n=1`，bbox 恒定（红环源→tray 约 `x -694..684`），`#stat` 含 `完整通道 · 红色拉环: 后灰桌 → 前 tray · 本件规划一次`；`limit:2` 则只增到 `req=2`。若 `req` 持续增长说明又退回周期重算；若 `req=0` 先查打开动作中的入口守卫。
- `/space/tray/scene` 场景页与 `/space/tray/hmi/manifold` R³ 俯视势场图的分工：场景页做 3D 叠加（紫色安全管道+橙色货物+红色引力坑标牌）；HMI 的 R³ 面板做 2D 势场（红圈=引力坑(目标)、蓝块=排斥山、834 模块障碍、σ 0.3mm）。用户问“引力坑”时两者都要能指出入口。
- 验收基线（点击 安全通道 后读 `#stat` 与 scene 对象）：默认红环 R 前后运动：`source (-660,-86.19,31) → target (485.3,-119.11,5)`，路径约 1281.1mm、包络 20mm、最小间隙 20mm ✓满足、货物轨约 1236.8mm 间隙 2mm；绿环 R：`source (-660,-433.69,31) → flipS (120,-360,200) → target (485.3,-119.11,5)`，路径约 1391.6mm、✓满足；紫色 Tube 的 boundingBox x 应跨后灰桌到前 tray（约 -694..518mm），不是只在前桌附近。`lastLoadKind` 切换后 `#stat` 的 what 应同步“红色拉环…直入不翻转”/“绿色拉环…翻转电机 flipS θ0→180°”。`bPit` 切换 on/off 时 `scene.getObjectByName('attractor').visible` 同步 false/true。

# 服务端轨迹规划 arm_traj：逐函数一一映射与回归

链路：页面 `_flipArmTo` → `POST /space/plan/task_ik`（`mode="arm_traj"`，带 `side/q0/q0_home?/target/Z/dir/tag/mouth/ee4/thin/keep_clear/maxdq/timeout_s/colliders`）→ `space_plan_service.task_ik` → `space_tray_scene_traj.arm_traj/plan_arm`；页面默认请求服务端并回放 `qs`，失败/超时自动回退页面本地原算法。

## 唯一真值：页面原算法
用户要求“参考之前的成功算法 / 一一映射迁移成真正服务”时，页面 `tools/space_tray_scene_page.py` 的 `_flipArmTo` 及其调用链是唯一真值；不要自行换采样间距、删回退链、删左臂 R580、改常量。先逐项映射再谈优化，优化需另立需求并出同口径对比证据。

### 函数映射
- `urdfFK/armPoints/tcpOf` → `Kin.fk/points/tcp`
- `_flipClear` → `_flip_clear`
- `_flipIkWeighted` → `_flip_ik_weighted`；`ikSolve` → `_ik_solve`；`_flipEvalIk` → `_eval_ik`；`_flipSolveAt` → `_solve_at`
- `_flipRoutePoints/_flipDensePositions` → `_route_points/_dense_positions`
- `_flipPlanPath/_flipSmoothPlan/_flipTravelOk` → `_plan_path/_smooth_plan/_travel_ok`
- `_flipPlanFromQ/_flipTargetCandidates/_flipPoseCands/_flipVerticalPath/_flipJointBridge` → 同名下划线函数
- `_flipPlanViaRoute/_flipPlanViaKeys` → `_plan_via_route/_plan_via_keys`
- `_flipArmTo` 规划链 → `plan_arm`

### 必须一致的常量/口径
`PHYS={Z_FLIP:430, ARC_R:350, AVOID_R:300, DS:10, CLEAR_MIN:3.0, MAX_DQ:0.4}`；`ARM_RAD=[58,58,52,46,40,34,26,14]`；`PHYS_BR=[58,58,58,58,30,30]`；`JW=[1,1,1,3,5,3]`；`TRAVEL_MAX=[4.4,2.6,2.6,2.0,2.0,1.5]`；`JSPEED_MAX=3.1`；`ROBOT_AVOID=(-85,245,45,455)`；`mouth` 缺省 `ee4=95.6 / 其他=81.6`；场景数据用 `scene_payload(single_tray=True, marvin_robot=True)`（marvin_900_state 实际加载的单 tray 场景）。

### 规划链顺序（逐条照 `_flipArmTo`）
1. 左臂 `name==='L' && horiz>=2`：先对 `dirs` 每个方向试 `R580`（`makePts(dir,580)`），`_flipPlanPath→_flipSmoothPlan→_flipTravelOk` 全过才采用 `dir+'+R580'`；失败继续。
2. 主方向循环：前向 `_flipPlanPath`；成功立即 `break`（**不要跳过去跑反向块**）。仅前向失败时做反向：`_flipDensePositions(t0,pts,PHYS.DS)` → `revPos=dense[:-1].reverse()+[t0]`；`_flipTargetCandidates` 取前 24；每个候选 `_flipPlanFromQ`；`dqEnd<=maxdq*0.8`；`qf=rp.qs.reverse(); qf[0]=q0`；逐点重算 `maxDq/minClr`；smooth+travel 后取 `maxDq` 最小/余量最大。
3. 仍无 plan 且 `horiz>=2`：扩半径 `430→500→580` × `dirs`，同样 forward+smooth+travel。
4. 仍无 plan：`_flipPlanViaRoute`（`horiz>=2` 时按 dirs），再 smooth+travel。
5. 仍无 plan：`_flipPlanViaKeys` 依次 `Z+0/80/160`（不限 horiz，垂直 place 也能走）。
6. 仍无 plan：`keep0>1.8` 时 `_flipPlanViaKeys` 用 `keepClear=1.8` 依次 `Z+0/80/160/240`。
7. 再失败才抛/返回带 `side/tag/target/Z/why` 的错误。

注意页面原文的顺序里，左臂 R580 会在无碰撞时选中（`L pick4` 约 `n=296 len=2771.8mm`，`dir=ccw+R580`）；这是成功算法的一部分。若用户抱怨路径长/看起来远，先区分“迁移等价性”和“新的路径优化需求”。判断瞬移先看 `qs`：`qs[0]==q0`、`maxDq≈0.03rad`（0.035 插值后），页面 `_armAnim` 每帧 dt≤33ms，不会单帧瞬移。

## 移植细节坑
- **FK**: `R = parent_R * R0 * axis_angle(axis,q)`，子节点存 `(R, tw)`；不要 `parent_R * (已含 parent_R 的 R)` 二次叠加。先与页面 `tcpOf`/`_fkmap_rot` 同 `q` 对齐 TCP（20 组随机 q 最大差 0mm）再调参数。
- **加权 IK**: `_flipEvalIk` 用 weighted `50` 次 `tol=0.25`；仅 `err>1.2` 时进 `ikSolve(q,loc,180,0.08)` CCD。`_flipIkWeighted` 循环结束还要比较最终 `q` 的误差与 `bestE`，更小返回 `q` 否则 `best`。
- **CCD 轴**: `Rr` 用关节 `rpy` 的 `R0`（不是单位阵），`ax = normalize(Rp * (R0 * axis))`；旋转角 clamp ±0.35，q clamp ±3.25。
- **clear**: `mouth=abs(arm.mouth || (ee4?95.6:81.6))`；台面 z=0 + `PHYS_BR` 兜底；连杆胶囊 `i=1..7`、分段采样 `ns=max(2,min(6,ceil(segLen/55)))`；tip 端面 vs 刚体按 `-0.5mm` 穿透阈值，`thin` 不做中心 tip 点碰撞，bodyR `thin=6/ee4=20/其他=18`，bodyA `thin:tcp.z-32` 否则 `tip.z+20`；OBB 先按 `th` 转局部坐标；预筛 pad=90。`hits` 是诊断不全等但 `min` 必须逐位对齐。
- **route**: 安全直线判据 `dmin>=AVOID_R && !_segRectHit`；圆弧步长 `ceil(abs(d)/(π/18))`；默认 `dir||'ccw'`；`r0<R-1` 才加径向过渡点；`Z` 取传入 Z 不是 target z。
- **planPath**: `DS=10`（不是 18/60）；每个 10mm 点 `_solve_at`；`err/ clr/ dq` 任一超限即拒绝；累计 `len` 用每段 `d/N`；结束再做 `tcpOf` 终点误差。
- **smooth**: 先查 `qs[0]` 余量；每个 `b` 端点先查一次 clear；段内 `STEP=0.035` 线性插值逐样本 clear；`minClr/maxDq` 统计照页面（`k>1` 才累加 `d/n`）。
- **solveAt**: 首试 `qprev`；`err<1.2`（严格小于）、`clr>=keep`、`dq<=maxdq`、`clr>=pref(默认60，垂直段传0)` 直接返回；否则 seeds=`qprev+yaw`, `q0+yaw`, `q0`, `qprev+yaw` 单关节 ±0.5 (j1..5)；评分 `min(clr,200)-250*(dq/max(maxdq,1e-6))` 取最大。
- **targetCandidates**: seeds 顺序 `arm.q`, `arm.q0`, `arm.q+yaw`, `arm.q0+yaw`, `arm.q0+yaw` 单关节 ±0.5/±1.0 (j1..5), `arm.q0+yaw` 肘(2)+腕(3) 组合 ±1.5/±1.0/±0.5；排序 `min(clr,220)-200*(dq/3.0)` 降序；记录 `nSeeds/minErr/maxClr/nErr/nClr/nOk`。
- **planViaKeys**: `liftV` 用 `opts.maxdq` 缺省 0.25、dz=2；descV 用 `max(0.25, maxdq)`；高位桥接 `dHigh/0.035`，桥接 `clr<keep` → bridge-clr，`p.z<Z-80` → bridge-low，`bMinZ<340 || bMinBase<120` → bridge-geom；组装 `liftV + bridge + descV.qs[:-1].reverse()`。

## 页面 JS ↔ Python 逐函数对比（强回归）
1. 用 Python 调 `space_tray_scene_page.scene_payload(single_tray=True, marvin_robot=True)` 导出 `{urdf,arms}` JSON（`q/base`）。
2. 从 `space_tray_scene_page.py` 抽真实 JS 行段到 `page_funcs.js`：`m3mul/mv/rpy2R/axisRot/urdfFK`、`ARM_CH/ARM_RAD/armPoints`、`JV/r3/ikSolve`、`tcpOf`、`PHYS/_PHYS_BR`、`_ptColClear/_segColClear/_rigidCollidersSnapshot`（可覆盖）、`_flipClear` 到 `_flipPlanViaKeys` 整段。行号会随编辑变化，先 grep 函数定义再取对应块，不要把 Python 注释行抽进去。
3. Node harness：`global.window=global`；`global._rigidCollidersSnapshot=()=>COLLIDERS`；stub `THREE.Vector3/Matrix3`（需 `applyMatrix3/clone/sub/length/normalize/dot/crossVectors/subVectors`）；`IS_M900=true`；`eval(funcs)`。**注意**：`const PHYS` 在直接 eval 的词法环境里，harness 外层代码不能直接引用 `PHYS`（会 ReferenceError），外层用字面量 3.0/0.4，或把 wrapper 也拼进 eval 字符串。
4. 把页面 `_flipArmTo` 规划块包成 `planWrap(arm,tp,opts,dirs,makePts,q0,base,t0,horiz,Z)` 时，从 `let plan=null...` 到 fallback 结束原样复制；**必须保留 `if(sm.ok && trv.ok){ plan=sm; usedDir=dir; break; }` 的 `break`**，否则会继续执行反向块并覆盖结果，出现 Python 选了 `+rev`/耗时数十秒而页面 0.18s 选前向的假差异。
5. 对比函数：`tcp/clear/evalIk/route/planPath/smooth/travel/targetCandidates/viaKeys/viaRoute/planWrap(plan_arm)`；同一 colliders 输入。实测应逐点一致（例如无碰撞 R `n=184 len=1791.6059 maxDq=0.033538`；L pick4 `n=296 len=2771.8206 ccw+R580`；R 反向目标 `n=103 len=1020.6589`）。出现数值差先查输入口径（mouth/thin/ee4/scene payload/colliders），不要先改算法。

## 整轮预规划 arm_batch 与快速 FK
- 页面不再逐航点请求：新增 `mode="arm_batch"`，payload `{side,q0,steps:[{target,Z,dir,tag,carry}],mouth,thin,ee4,keep_clear,maxdq,step_timeout_s,total_timeout_s,colliders,colliders_carry}`；`arm_batch()` 逐步 `arm_traj`，每步 `p["q0"]=上一段 qs[-1]`，`carry=true` 换用 `colliders_carry`，返回 `{ok,side,plans:[{ok,tag,target,Z,qs,n,len,maxDq,minClr,maxErr,dir,dur_ms}],n_steps,done_steps,err,ms}`。`space_plan_service.task_ik` 必须先判 `mode=='arm_batch'` 再判 `arm_traj`（健康检查 `last_kind=arm_batch`）。
- 页面预规划缓存在 `_ROUND_CACHE[side]`，`_flipArmTo` 先 `_roundTake(side,tp,Z,tag)`；步骤 `tag/target/Z` 必须与实际调用一致。`_preplanRound` 同步传 `colliders` 与 `colliders_carry`（后者把本轮要抓的件排除）；单段请求仍作 miss 兜底。
- 快速 FK：`Kin` 检测 URDF 为串行链（所有 joint parent=上一 child）时启用 `_fk_serial_tip/points`，跳过单位 `R0` 矩阵乘法，非串行自动退回原 `fk()`；必须随机多组 q 与旧 `fk` 对比 `maxdiff 0`。实测 `L pick4` 热态 0.85→0.285s，L 4件 5 航点 batch 热态 0.82s；`_kin()` 仍只缓存在 URDF/双臂 home/base，不能回退去调 `scene_payload()`。
- 超时口径更新：批量规划页面 `step_timeout_s:6.0,total_timeout_s:24.0`、Abort 9s；单段兜底仍 `timeout_s:6.0`/Abort 6.5s。`arm_batch` 任何一步失败即返回已完成 `plans`+`err`，页面缺的部分继续走单段/本地回退，不得卡死整个流程。

## 超时、默认路径与现场诊断
- 页面默认 `window.__SERVER_TRAJ!==false`；单段兜底 `timeout_s:6.0` + `AbortController` 6.5s（整轮预规划 batch 见上节）；服务端失败/超时/`qs<2` 时 `_srvPlan=null` 回退页面本地规划，不能 throw 卡死。`window.__SERVER_TRAJ=false` 可强制本地。
- 服务端 `arm_traj` 使用 thread-local `_DL.deadline`，在所有长循环检查 `_expired()`；**任何调试/正常状态都严格按 payload `timeout_s` 停止**，不要用 `sys.gettrace()` 放宽到 1800s。实测 `timeout_s=4` 时 wall≈4.0s 返回 `ok=false/why=timeout`；否则一次复杂回退会在调试进程里跑几十秒占满 CPU，页面虽已 abort 回退本地，服务端线程继续跑造成卡顿/stale。
- Python 精确移植的 `viaRoute` 在复杂回退下可能 15–20s；正常前向路径约 0.1–0.5s（首次 `scene_payload` 冷缓存约 1.6s）。服务端超时自动回退本地，不靠调大超时掩盖。
- 页面卡住先看 `/space/state-space/runtime` 与 `/space/plan/health`（`last_kind=arm_traj`、`last.ok/ms/side/tag/dir`），再看 `/space/skill/exec` 页面状态；若 `job.running=false`、`teacher_job.running=false`、`page.action/busy/stat` 全空且 plan health 无新 `last`，是流程未启动而不是规划卡住——用 `POST /space/state-space/runtime/flow` 直接验证，不要重启服务或改规划器。`sudo -n env PATH="$PATH" py-spy dump --pid <8888pid> --locals` 看线程栈与局部 `target/side/tag`。
- debugpy 逐行跟踪会让离线 0.03s 放大到数秒；正常跑不要留无条件断点。改 Python/HTML 后旧 8888 进程不会自动加载，必须重开 VSCode 调试会话并让页面 `Ctrl+Shift+R`；不要自行重启 8888。

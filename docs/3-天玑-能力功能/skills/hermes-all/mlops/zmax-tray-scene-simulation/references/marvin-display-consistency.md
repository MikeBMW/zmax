# 7轴 Marvin 显示臂 & 4吸盘搬运物理一致性

适用：`/space/tray/scene_marvin_900*` 页面出现“光模块脱离吸盘在空中飞 / 模块自己移动”、臂姿态别扭穿身体。

## 规则 1：被搬运模块必须粘显示工具的实际 TCP
- 画面上的 7 轴 Marvin 臂是 `__MARVIN_FOLLOW` 对旧臂（规划真值）TCP 的 7DOF IK 跟随；工具组由 `mvPlaceTool` 摆到显示解 TCP。
- `mvPlaceTool` 同时把该世界位置写入 `arm.dispTcp`；`_carryApply` 取 `ctx.arm.dispTcp` 摆模块（无 Marvin 的页面回退 `arm.tcp`）。
- 反例（会“飞”）：模块按 `arm.tcp` 摆，显示臂 IK 限速/可达裁剪/迭代不足时吸盘在别处，模块自己留在空中。

## 规则 2：7 轴跟随参数
- 迭代 8（perr>2mm/rerr>0.02→12；>5mm/0.04→24），连续性闸 ≤0.25rad，跟随限速 4m/s，节流 8/40ms。
- **`mvPlaceTool(rig)` 必须在 IK 解算 + `mvApply(rig)` 之后调用**（早退分支也要调）。原置函数开头：用上一帧 `rig.q`，`arm.dispTcp` 永远落后一帧；页面帧率低时一帧走 80~100mm，放盘终点真臂已到 105.6 而 disp 还在 198（实测 z 差 93mm）→ 释放瞬间模块从悬空位置垂直掉进 tray。判据：`fly` 的 `gap` 事件 `e ≈ dispTcp - cup`，`e.z - p.z` 就是滞后量。
- 「目标静止省迭代」早退（`dLast<0.03 && now-lastT<40`）仅当上一解已收敛（`rig.lastPe<0.3 && rig.lastRe<0.015`）才允许，否则锁住未收敛滞后；每次解完记 `rig.lastPe/lastRe`。
- 单帧关节上限 `_ARM_MAX_DQ_FRAME=0.09`、播放 `_capStep`/尾段 `_tcap` 上限 0.10rad（0.16rad≈600mm 半径下 100mm/帧，低帧率时就是模块成帧跳飞）。
- `mvClampTarget` 可达包络 300~824mm（前 tray 最远角：ee4 约 803mm、thin 约 819.9mm，795 会裁剪致脱吸盘）。
- `MV_ROT_W=25`（工具固定竖直渲染，姿态权重只影响可达性；60→25 提高远角跟随余量）。
- 目标静止（`dd<0.05`）且 perr>0.25mm 时再做 40 次 IK 收净残余误差：取/放/夹取暂停点显示工具必须与真值 TCP 对齐，否则 `release_batch_slots`/`to_unit_clamp` 瞬间把模块拽回真值位置（看起来像从吸盘弹出）。

## 规则 3：零空间避障要避机器人自身 & 翻转电机，且不能把 TCP 带偏
- `mvAvoidQ` 的每个候选解都必须校验 `mvErrFor(rig,cand,tgt)`：`perr>1.2~1.5mm` 或 `rerr>0.04~0.06` 直接丢弃/`break`，避免避障把夹爪 TCP 带偏后取放瞬间模块跳回真值。
- 阈值：`<20mm` 触发，目标推到 `≥18mm`。实现顺序（碰撞优先）：① 1 维零空间线搜索 3 轮 — `mvJ6`(6x7 J) → `mvNullVec`（`e7 - J^T (J J^T)^-1 J e7`，7 dof-6 约束只有 1 维冗余）→ 沿 ±n 步进 `[0.12,0.25,0.4,0.6,0.85]rad`，每步 `mvSolveIK(...,18)` 投影回目标、perr≤1.2 才算、取间隙最大；② 换支候选（节流 120ms 一次）j0/j2/j4/j5/j6/j3 ±0.5~0.9rad 后 IK 22 次，perr≤1.5/rerr≤0.06 取间隙最大；③ 中心差分梯度兜底 8 次。min(AABB距离) 不光滑，小步长纯梯度（旧：4 次×0.07rad）在深穿透时推不出去 — 这是右臂仍碰翻转电机、钻进身体的成因。
- `MV_OBS` 的翻转电机只放**电机实体盒**（与 6 轴 `RIGID` 的 `翻转电机·低座/轴毂` 同口径）：低座 `[ax-181,ax+16]×[ay-60,ay+60]×[0,151]`、轴毂 `[ax-13,ax+13]×[ay-42,ay+42]×[az-42,az+42]`（`u.axis` 世界坐标）。**绝不能把 `u.group` 所有网格（长叉/夹爪治具）的 AABB 都塞进 `MV_OBS`**：长叉 AABB 把夹持位（模块中心）整个包住，臂在取/放夹持点永远被判“穿入”（clr 负），避障在不可达目标上乱推、还把真正的电机碰撞盖住。
- 机器人自身刚体盒（带 `body:true`，与 `RIGID` 同尺寸，局部坐标）：base(-100..100,-150..150,100..300)、column(±75,±100,300..1290)、neck(±45,±45,1290..1370)、head(±90,±150,1370..1570)，世界 = `marvinRobot.position + local`。
- `mvClearQ` 对 `body` 盒跳过 `part index < 2`（基座/肩关节本来就装在立柱上，否则常驻负间隙，避障判据等于失效）；翻转电机盒对所有部件都判。
- 诊断：`mv.<right|left>` 含 `worst`（来自 `__MVWORST`：`{part: 1-based, box:'body:column|flipS:轴毂|arm:left', d}`）、`aa`（与另一条臂的近似间隙 mm）、`pe/gap/fb/clr`。正常 `clr` 应为正且 ≥18~20mm；`pe` 长期几十上百 mm 说明 7 轴 IK 跟不上旧臂目标，显示臂在抄近路（视觉穿模）。

## 规则 4：换工具后 `arm.pitch` 必须同步（左臂 4 吸盘脱吸盘）
- `makeToolMesh`/`_tcAdoptTool` 的 `tool.setPitch(p)` 只改 `tool.pitch` 与杯网格，**不写 `arm.pitch`**（永远停在 35）。
- 修：`_tcAdoptTool` 包一层 `arm.setPitch = p => { const v = tool.setPitch(p); arm.pitch = v; return v; }`；`_carryApply` 杯距取 `ee._tool.pitch`（其次 `ee.pitch`）。
- 症状：杯距已变 24.58（取件）/40（翻面）/37.58（放盘）而模块仍按 35mm 摆，外杯偏 15.6mm → 左臂模块脱离吸盘悬空（右臂单吸盘 k=0 不受影响）。

## 规则 5：页面「● 录制」不得饿死动作主线程
- 症状：一点录制，融合流程/动作就停。根因：旧 `_recStart` 自起 rAF 循环每帧额外 `draw(true)` + 把 2x 超采样 WebGL 画布 `drawImage` 读回 2D + 逐帧 `getBoundingClientRect` 强排 HUD + VP9 6Mbps 编码 → 主线程几百 ms/帧，心跳与动作 rAF 被饿死 → runtime 判失联/超时停流。
- 正确做法：录制不拥有渲染循环。`draw()` 末尾调 `window.__REC_TAP(now)` 按 ≤16fps 节流（`now-lastCap<62ms` 跳过）把刚 render 的画布合成到离屏 canvas 并 `track.requestFrame()`；`captureStream(0)` 手动帧（无 requestFrame 才退回 `captureStream(15)`）；HUD 文本矩形在 `_recHudPrep` 预存 `r`，画面期间不查 DOM，每 900ms 刷新；VP8 3.2Mbps、宽 ≤1600；静止时 120ms 兜底 timer 仅在 `now-lastCap>110ms` 时渲染一帧合成（≤9fps）。
- 心跳 body 带 `perf:{fps,rec,recMs,recN}`/`stat`/`err`，读 `GET /space/tray/scene/arm_state` 即可定位录制掉帧与停流时的状态文字。

## 规则 6：手动刷新必须回到初始状态（服务端 runtime job 不会随刷新消失）
- 刷新只重建前端；若服务端 `/space/state-space/runtime` 的 fusion job 还在跑，新页面一上线就会继续收到中段指令（第7盘中段拍），看起来永远回不到初始场景。
- 修：页面启动时消费「按钮触发的自动开跑」标志（`localStorage` 的 `zmax_7tray_state_run` / `zmax_7tray_local_fixed`）；**无标志 = 手动刷新** → 延时 ~350ms 查 `GET /space/state-space/runtime`，`job.running===true` 时 `POST /space/state-space/runtime/stop {abort_scene:true}` 并停本地教师流程，`statEl` 提示「页面已刷新 → 已停止上一轮流程」。只有点页面「融合 7 盘 / 7盘摆盘」按钮才设标志 + `location.reload()` + 自动开跑。
- 排查“刷新不复位/乱继续”先看 runtime 的 `job.running/started_at/steps/trays_done`，不要只看页面。
- 初始臂姿态真源：`scene.json` 的 `arms.q_deg` 来自 `zmax_data/space_tray_scene_home.json`（页面保存的待机位；缺省 `HOME_Q_DEG`），`ar_mj_q.json` 的实时角只放在 `q_real_deg` 用于展示 — 想改刷新后的初始姿势改 home 文件，不是改 ar_mj_q。

## 规则 7：安全通道预生成不能同步阻塞每个动作（翻面中间长时间停顿）
- 症状：绿色拉环翻面中途停住很久（黄色薄片夹也每次停 1.8~6s）。根因：`_flipArmTo` 每次动作前 `await _pregenFutureCorridorQs(...)` → `POST /space/manifold/api/v1/manifold/plan` 纯 Python 逐点算 1200 点，实测 1000 点 ≈ 1.8s；左 ee4 绿翻面一轮 20+ 个动作串行等出十几~二十几秒静默。
- 修：只有 `ctx.side==='L' && _opBlockingNow()`（操作女工正挡左臂，必须拿截断通道）才同步 await；其余一律后台 fire-and-forget `.catch(()=>{})`，不阻塞动作。
- 同时降精度：`_sampleFuturePath(raw, 8.0, 500)`（原 4mm/1200 点）；`_pregenFutureCorridorSubmit` 开头取每侧递增序号 `window.__FC_SEQ`，fetch 回来后若不等于当前序号就丢弃（防迟到的旧通道覆盖新通道/乱画）。
- 测量这类停顿：20Hz 轮询 `GET /space/tray/scene/arm_state` 的 `L/R.tcp`（分开累计，勿把两臂合在一个 key 里，否则一臂静止另一臂动会漏检）与 `action` 状态文字，按状态分段计时；同步规划等待表现为 tcp 不动且状态不变。

## 规则 8：避障求解的 NaN 会整只 7 轴机器人消失
- 症状：刷新后 7 轴 Marvin 机器人/双臂整个不渲染（无 JS 报错，`page.err` 空）。根因：奇异姿态下零空间向量/线性求解出 NaN；`mvClearQ` 对所有 NaN 样本比较落空而返回 `1e9`，梯度兜底把 NaN 姿态当成“间隙无穷大”接受 → `rig.q` 全 NaN → `mvApply` 矩阵 NaN → Three.js 不画。
- 守则：`mvSolveLin` 非有限值归 0；`mvNullVec` 检查 y/n/norm 有限否则 `return null`；`mvClearQ` 遇非有限 q 返回 `-1e6`；`mvAvoidQ` 每个候选 `if(!isFinite(cc)||cc>1e8) continue/break`；`__MARVIN_FOLLOW` 在 IK 前后各做一次 7 元有限性检查，失败回退 `rig.q`。

## 规则 9：教师/7盘流程中单臂做完不许自回待机位（右臂低位大回旋穿翻转电机/身体）
- 症状：绿色翻面时右臂突然低空绕大圈撞翻转电机、钻进身体。根因：右臂单吸盘活先干完，`finishSide` 的 `_busy` 只算 `REDLOAD/FLIPLOAD/DRIVE_BUSY`，没算 `PLAY.on` / `window.__TEACHER_STATUS.on`，于是触发 `_smoothArmsHome(null)` 走关节直线插值：J1 在低位（tcp z≈167.6mm）画 150~200° 大圈扫过翻转电机前；7 轴 IK 追不上（`pe` 达 55~133mm）进一步抄近路穿过叉爪/身体。
- 修：`finishSide` 的 `_busy` 必须含 `(PLAY&&PLAY.on)`、`!!(window.__TEACHER_STATUS&&window.__TEACHER_STATUS.on)`；教师流程未结束单臂原地待命，不回待机位。
- `_smoothArmsHome` 本身改为碰撞安全归位：先竖直抬到 `max(ct.z, ht.z, 420)`（失败 +80/160/240 重试）→ 高处平移到待机位 XY → 垂直落下；路径 18mm 密化，逐点 `_flipEvalIk` + `_flipClear` 要求 `err<2.5 && clr>=PHYS.CLEAR_MIN`，任一点失败才退回旧关节插值；播放限速 2.4rad/s 且单帧 ≤`_ARM_MAX_DQ_FRAME`。

## 规则 10：双臂互撞保护（不能碰撞）
- 两条 7 轴臂各自避障原本只看电机+身体，不看对方。`mvClearQ` 增加“另一条臂”障碍：取对方 `mvCompute` 各关节原点世界点，连成 7 段折线胶囊（半径 `_MV_ARM_R=[55,55,50,45,38,32,25,18]` mm），本臂每个 STL 采样点算到对方折线段的距离减半径；`mvAvoidQ` 的线搜索/换支即会推开（`<20mm` 触发）。
- 兜底：FOLLOW 解算后若新解最小间隙比上一帧更小且 `<8mm`，保持上一帧 `rig.q` 等对方让开；最多卡 1.2s 就放行防双侧互等死锁。
- 验证：读心跳 `mv.right/left.aa`（双臂近似间距 mm）与 `worst.box` 的 `arm:left|arm:right`，整轮应无负值且不低于 ~8mm。

## 只读取证（无须改服务端即可读页面内部量）
- 页面 `_pushState` 的 body 原样存进 `/space/scene_cmd` 的 page 状态，`GET /space/tray/scene/arm_state` 返回整份 body：往里加只读诊断字段（如 `fly`/`mv`/`perf`/`stat`）即可从终端读，**不需要重启 8888**。
- `fly` 看门狗：只遍历 `CARRY` + `window.__CE`（`_carryApply` 记 `{m,e}` 的期望锚点），`jump`=被搬运件单帧位移 > `max(26, 1900*dt)`mm；`gap`=实际位置偏离期望锚点 >4mm（release 瞬间的落差会以 `carry:false` 出现）。只看被搬运件才不占主线程。
- `mv.<right|left>`：`pe`(位置误差 mm)/`re`(姿态误差)/`fb`(分支编号)/`gap`(`disp_tcp` 与真值 tcp 距离)/`clr`。正常跟随 `pe<0.5`、`gap<0.5`；若 `gap` 大说明显示层没跟上。
- 释放时 `gap` 大（如 z 差 29mm）先查服务端进程是否加载了新代码：`systemctl show zmax-space-8888 -p ActiveEnterTimestamp`。页面模板请求时热加载，**服务端 `.py`（task_plan/action_seq/alt_plan/space_scene_runtime 等）改完必须重启 8888 才生效**；没重启时页面按新公式算的放盘高度会被旧服务端下发的旧航点覆盖 / 或旧服务端忽略 `waypoints` 字段，表现为模块落盘瞬间下跳。
- push 后核对：`git log origin/main..HEAD --oneline | wc -l` 应为 0；`timeout … git push | tail` 的 rc 是 tail 的，管道会掩盖超时，需单独取 rc 或看远端 ref。
- 用户页跑着时勿开新标签（抢 teacher）。用 `DISPLAY=:0` `scrot -o x.png` 或 `ffmpeg -f x11grab -video_size 2048x1152 -framerate 8 -t 100 -i :0 out.mp4` 旁路看；ffmpeg 未写完 moov 时 `-ss` 抽帧报 moov atom not found（等进程结束）。
- waypoint HUD 目标坐标可与肩关节算距离，验证是否超 Marvin 包络。

## 规则 11：安全通道与 arm.tcp "对不上" 的判据（不是通道算错）
- 安全通道 waypoint/紫管/橙管画在**吸嘴端/工件中心**（pick=模块中心 z，place=槽中心 z）；`arm.tcp` / `/space/tray/scene/arm_state` 的 TCP 来自 `updateArm()` 的 `urdfFK tool1` = **法兰面**。R 单吸盘 `mouth=81.6mm`、L ee4 `95.6mm`。实测静止对位：R TCP [529.93,231.21,141.58] vs wp `retreatRed` [530,231.21,60]，XY 差 0.1mm，Z 差 81.58mm≈mouth。姿态倾斜时偏移沿 `tool_axis×mouth` 投影，XY 也会偏几十 mm。
- 7 轴显示臂还叠加 IK 跟随余差 `mv.right.pe/gap`（`disp_tcp` 与规划真值 tcp 的距离）；正常 `pe/gap<0.5mm`，见到 73mm/784mm 说明显示层没贴住真值，视觉上更对不上。
- 通道是当前件的静态规划管，不是实时 TCP 轨迹；若 XY 也差几百 mm，先查是否停在默认 `flow=feed&ring=red` 通道（源盘首件→首槽）而 `_corrPieceStart` 因 `CORR.children.length==0` 或 `CORR_LAST.future` 跳过刷新。
- **统一口径（要彻底对上就做这条）**：显示/对比/预测的唯一 TCP = 吸嘴端 `tip = arm.tcp + tool_axis * abs(mouth)`（R 81.6 / L 95.6；`tool_axis` 取 `tcpPose6d()`/`arm_state.page.R/L.tool_axis` 第 3 列）。`arm.tcp` 仍是法兰，只作 IK/控制真值；`updateArm()` 另存 `arm.tipTcp`，`jtcp` 显示、Bishop HUD 输入/箭头起点、TCP 双小窗锚点、安全通道对比全部改用 `tip`。同时把 `mv.pe/gap` 压到 <0.5mm、通道按当前件 `from/to` 强制刷新；不要一边显示 tip 一边预测仍喂法兰。

## 规则 12：不能重启 8888 时热更页面/小接口（不打断在跑 7 盘）
- 在 `space_tray_scene_page.py` 顶层临时加 `import importlib, space_model_page, intact_frenet_predict; importlib.reload(...)` → scp → `GET /space/tray/scene_marvin_900_state` 触发场景页模板 mtime 重载（顺带重载兄弟模块）→ 删掉临时块再 scp+GET。页面/小接口立即生效，不重启 8888、不影响正在执行的 flow；服务端其它 `.py` 仍需重启才生效。

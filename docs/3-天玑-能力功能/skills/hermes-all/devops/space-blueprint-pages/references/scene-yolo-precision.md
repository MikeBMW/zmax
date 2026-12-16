# 场景页：真实 YOLO 视觉引导 → task_plan → 精准落槽

## 视觉引导（不用仿真真值当结果）
- 场景页 `visionYoloScan()` 用同一 Three.js 场景离屏渲近/远 2 帧 960×720 RGB → `POST /space/tray/scene/yolo_vision`。
- 服务端 `space_server` 起 gui-venv311 子进程跑 `tools/tray_yolo_3d_batch.py`，权重 `models/yolo_tray_mod3d_pose.pt`（YOLO11n-Pose，2 类 `module_pan=0`/`module_tray=1`，每件 4 个顶面角点）+ PnP + 已知水平面 Z 约束，输出每件 3D center。
- 检测 center 按 **14mm** 匹配已知槽位，生成 `occ/n/src`；真值只用于相机标定与槽位编号对齐，不能直接把 truth 位姿当检测结果。
- 生产 `/space/model/yolo` 仍是 `yolo_peg_live.pt`，不要为了摆盘替换它；`yolo_vision` 走独立权重。
- venv 内 `ultralytics/cfg/models/11/yolo11-pose.yaml` 改成 2 类 4 关键点，重装 ultralytics 会丢，需重新应用。
- 离屏渲染后必须恢复现场：`VIS_MARKS.visible=false; CORR.visible=false; renderer.setSize(FW,FH,false)` 并还原 clone 相机，否则页面画面/标注会错乱。
- 实测基线：560 张合成图 val P0.989/R0.998/F1 0.993、3D 中心 2.29mm；场景页 49 框 / 48 归槽（R24+L24）/1 误检；模型 2.3s、服务 3.2s、页面 3.4s。

## /space/plan task_plan 服务
- 独立服务页 `/space/plan`：`/space/plan/health`、`GET/POST /space/plan/task_plan`、`GET/POST /space/plan/task_ik`；算法复用 `space_tray_scene_task.task_plan2/task_ik` 单一实现，不复制第二份。
- **清单按入口拆行**：一个服务有多个对外入口时 `/space/` 的 `ITEMS` 不能只列父服务（只列 `plan` 会让用户找不到 `task_ik`）；`plan/ik` 单独一行并配独立 HTML 服务页 `/space/plan/ik`。`/space/plan/ik` 路由给 HTML 页，GET JSON 别名只留 `/space/plan/ik.json` 与 `/space/plan/task_ik`（POST `/space/plan/ik` 可保留 JSON），`space_server.py` 的 GET alias 元组必须同步删掉 HTML 路径；加完回读 `/space/list.json` 的 `n` 与 key，确保巡检页数=清单项数。
- **流形服务页/status 同步**：新增精准层后要回头更新 `/space/manifold` 的 PAGE 与 `get_status()`：明确 `layer="safety_corridor_only"` 与精准层入口链接，`/status` 回 `layer`+`precision_layer`，`/correct` 文档表注明 σr/σa 只用于安全通道、不是落槽精度；否则用户会问“流形服务都更新了么”。状态接口是 `/space/manifold/api/v1/manifold/status`（没有 `/health`）；验收 curl 页面 200、status 新字段、constraints→plan `pass=true`/净空不变，`solve_corridor()` 零改动。
- 场景页 ① 全链路改调 `/space/plan/task_plan` 与 `/space/plan/task_ik`，旧 `/space/tray/scene/task*.json` 保留兼容；`window.__PLAN_LAST` 记 `service/service_path/plan_ms/ik_ms`。
- 规划仍是几何规则：YOLO 3D center 匹配槽位 → 30 槽占用掩码 → 蛇形空槽排序 + XY 最近源件 → 每件 6 航点（`approach`/`pick`/`lift`/`over`/`place`/`retreat`，z 统一 +`TOOL_LEN=86.6`，安全高度 50mm）→ IK 按 `occ|n|src` 哈希缓存 → 页面按 q 线性插值播放（每段 `max(240ms, 距离/300mm/s, 角度/200°/s)`，固定正常速度 1×，左右臂并行）。
- 落点高度用盘心 z + T/2 - mH/2，槽位公式与 `_slot_xyz()` 一致；改高度口径时同步服务端与页面 `traySlotWorld`，否则悬空/穿盘。

## 安全层 vs 精准放置层（摆盘落槽必分层）
- 11D 轴向/径向约束 + `solve_corridor()` 软斥力只负责 safety 段：`approach/over/retreat` 避障与净空；不要把它用在最终落槽——斥力会推离槽心、`W=diag(1/σxy²,1/σxy²,1/σz²)` 无 yaw 项、4mm/20mm/2mm 量级对毫米级放入太粗。
- 精准层 `tools/space_place_precision.py`：SE(3)+yaw 误差控制；公差门 xy±0.8mm、z±0.4mm、yaw±0.5°；权重 σxy=0.4mm、σz=0.3mm、σyaw=0.5°；每拍限幅 xy 0.3mm、z 0.3mm、yaw 0.5°；`soft_repulsion=false`；硬 veto（净空 <0.5mm 或接触力 >5N）停手。
- 误差定义 `target-current`，修正步长 `delta = +gain*e (+ bounded force admittance)`；不要照抄 11D `/correct` 的 `-αe` 符号，改完用 2mm 偏置收敛测试核对。实测 7 拍收敛到 dx≈-0.2mm/dy≈0.003mm/dz≈0.0003mm/yaw≈-0.05°；硬 veto 与 10N 超力均拦停。
- `task_plan2` 每步增加 `precision` 块（`target_xyz/target_yaw_deg/band_mm/sigmas/gate/rate_cap/soft_repulsion/hard_veto_mm/fine_wps/note`）与 `wp_layers`（`place` 属于 precision，其余属 safety/perception），round 加 `precision_policy`；`fine_wps` 是目标上方 5mm 带按 0.5mm 细分的下探点，原 6 个 `wps` 保持不变以兼容 IK/播放动画。
- `/space/plan/precision`：GET 返回配置/说明，POST `{current,target,force,clearance_mm}` 单拍修正，`simulate=1` 返回收敛仿真；`/space/plan` 页面有「精准放置层」说明与仿真按钮；场景页 ① 结果清单显示精准层策略行。
- 分层口径：precision 语义上是 **skill（原子能力）**，不是 plan；当前挂 `/space/plan/precision` 是因为 `task_plan2()` 直接复用 `space_place_precision.py` 并顺手挂在 plan 服务，属于历史耦合。新增同类能力应按 `/space/skill/<name>` 暴露并归 skill 清单；迁移时保留旧 `/space/plan/precision` 别名，task_plan 只调用 skill，不复制算法。
- 当前边界：页面播放仍按 6 航点 + IK 的精确槽位目标；`fine_wps` 与 `/space/plan/precision` 闭环接口已就绪，真机接上力觉/视觉后用于落槽微调，未接真机前如实说明，不要声称真机闭环已完成。

## 执行链接入 manifold `/correct`（每拍安全通道修正）
- 场景页播放时每侧每 50ms 调 `POST /space/tray/scene/exec_correct`（服务端直接调 `space_manifold_service.post_correct`，与 `solve_corridor()` 同源、算法不改），返回 `delta_x/y/z` 后用局部 IK 叠加到执行关节 `qBias`；`/space/tray/scene/exec_state.json` 记录 `corridor_calls/correct_calls/sides`，`window.__EXEC_LAST` 留最近一拍。
- **先预取 48 条 corridor**（每侧 24 步，`_COR` 上限 64，够用）；播放中每拍带 `cursor_s_mm` 进度提示。稀疏调用跨「pick→lift 同一 XY 折返」时，流形默认局部极小游标会卡在旧分支；服务端 `post_correct` 加可选 `cursor_s_mm` 在 `ds` 附近 ±10 采样窗内选最近点，不传时原局部极小算法保持不变。页面用 corridor 返回的 `trajectory` + 每条臂序 `wps` 做顺序最近点得到 `wpIdx`，按当前关键帧 `(a.wp,b.wp,f)` 插值投影取 s 提示。
- **IK 增量坑 1**：`ikSolve()` 默认 2.5mm 早停容差会把 1~2mm 的 `correct` delta 直接吞掉（`qBias` 恒 0）；执行链必须用专用局部阻尼最小二乘/最小范数 `ikSolveLocal()`（tol≈0.02mm，步长封顶 0.03rad）而不是 CCD。L 臂基座 `base=[0,500,0]`，IK target 要减 base；R 基座 0。
- **IK 增量坑 2**：响应可能比请求晚几十 ms，期间臂已沿关键帧前进 35~57mm；必须用响应到达时的**当前** `arm.tcp + delta` 解 IK，不能用请求时的 `reqTcp`（否则每次解出 0.05~0.2rad 大偏差，高速时跑飞被 >60mm 安全闸拦成 hold）。已停止/复位后迟到的响应要 `if(!PLAY.on) return` 丢弃。
- 安全闸：`error_norm_mm > 60` 不施加修正、`qBias=0` 并标 `out_of_sync_hold`；`corrOff` 累计限幅 ±30mm；力输入目前 `sim_zero`（页面仿真无真机六维力），真机接真实力/授权闸后再声称真机闭环。
- 验收：×1 或默认跑完 24 步/侧应 `done=true`、上料 48 件；`corridor_calls=48`、`correct_calls>0`；`last_fk≈0`（FK(q) 与当前 TCP 一致）、`max qBias` 不应是 0.1rad 量级。
- UI 回归陷阱：删除场景页按钮/边栏/长提示后，必须把页面脚本里对应 `getElementById(...).onclick=`、`listEl.innerHTML` 等改成 null 守卫或移除；否则脚本顶层抛 TypeError，场景不渲染。场景页固定 `PLAY.speed=1`，不保留倍速按钮与初始长提示。

## 场景页保留控件（极简）
- 只留：①~⑥ 动作按钮、轴测/主视/左视/俯视、导出 PNG/复制图片/上报画面/导出 Excel、🛡 安全通道。
- 删掉：复位、顶视相机开关、播放全流程、停止、复位场景、全流程、速度倍速、右侧「场景对象」边栏、加载后「规划就绪…」长提示。播放仍由 ① 视觉引导 / ② 上料及其它动作按钮驱动；不要为了删按钮破坏 `runVision/runTask` 链路。

## 播放看门狗（防「卡住」死锁）
- 判据必须用 `draw()` 写入的 `PLAY.lastDraw`（`ageStamp`），阈值 6s，超时强制推 60ms 帧并重挂 rAF；不要判 `PLAY.lastT`：`startTick()` 会把它置 0，若此时浏览器丢弃 rAF，`lastT` 恒 0 → `if(PLAY.lastT && ...)` 永假，`PLAY.on` 仍 true 但画面永不刷新。
- 改播放/看门狗后在浏览器实测 `lastT=0` 或遮挡后能自恢复，并跑完至少一次 ② 上料全流程。

# 🧩 摆盘场景 scene_marvin_900_state 功能清单（Scene Feature Pack）

范围：`http://127.0.0.1:8888/space/tray/scene_marvin_900_state`（当前场景：单 tray + 后灰桌中间两方盘）  
分类：`scope = scene`，`scene_id = scene_marvin_900_state`

## 0. 分类规则（平台能力 vs 场景功能）

### 0.1 三级结构（2026-12-24 定）
- **第一层 工艺**：任务链 / 流程，例 `FLOW-S900-01 7 盘自动循环`；由多个功能编排而成。
- **第二层 功能**：可独立验证的能力单元，例 `FN-SYS0-PERC-SRC-01 方盘光模块源件检测`；功能带 `scope=platform|scene` 标签。
- **第三层 服务**：功能依赖或暴露的服务，分 `算法服务 / 策略服务 / 学习服务 / 数据服务 / 接口服务`，编号 `SVC-<类型>-<对象>-<序号>`：`SVC-ALG-*` 算法、`SVC-POLICY-*` 策略、`SVC-LEARN-*` 学习、`SVC-DATA-*` 数据、`SVC-API-*` 接口；例 `SVC-ALG-YOLO-01`、`SVC-ALG-OBJECT-01`、`SVC-POLICY-INTACT-01`、`SVC-LEARN-STUDENT-01`、`SVC-DATA-SCENE-01`、`SVC-API-THREE-01`、`SVC-API-HMI-01`。执行动作属于第二层执行类功能 `FN-SYS0-EXEC-*`，不在第三层单列执行服务。
- 关系：`工艺 → 功能 → 服务` 是主分类；`平台能力 / 场景功能` 是功能层的 scope 标签；`System 2/1/0` 是功能的运行层级。

- **平台能力**：与具体场景无关，可被多个工位复用；继续保留在 `state_space_feature_list.md` 的 `F-A–F-H`，不因摆盘场景改写。
- **场景功能**：面向具体物体和具体场景的原子能力；编号规则 `FN-<System>-<能力类>-<对象>-<序号>`，例 `FN-SYS0-PERC-SRC-01`。平台能力编号是 `FN-SYS0-01`（无能力类/对象段），不会冲突。
- **英文缩写**：能力类 `PERC`（感知）/ `PLAN`（规划）/ `EXEC`（执行）/ `SAFE`（安全）/ `INTERACT`（交互）；对象 `PAN`（方盘）/ `MOD`（光模块）/ `TRAY`（Tray 盘）/ `TRAYSLOT`（Tray 槽位占用）/ `TASK`（任务）/ `MOTION`（运动）/ `SRC`（源件组合）/ `GRASP`（柔性抓取）/ `FINEPOS`（位置微调）/ `FINEORI`（姿态微调）/ `DUALARM`（双臂协同）/ `MULTI`（多机协同）/ `MES`（上位业务接口）。容器与槽位分别编号：`FN-SYS0-PERC-PAN-01 方盘识别`（容器）、`FN-SYS0-PERC-TRAY-01 Tray盘识别`（容器）、`FN-SYS0-PERC-TRAYSLOT-01 Tray 槽位占用检测`（槽位）；当前组合功能为 `FN-SYS0-PERC-SRC-01 方盘光模块源件检测`（PAN+MOD+归槽）。
- 必须写清物体、输入、输出、接口、依赖的平台能力和判据。
- **场景流程**：多个原子功能按顺序编排（7 盘自动循环、换盘、换夹等），不冒充原子功能，在本文件 §3 单独列出。
- 场景功能通过 `depends_on` 复用平台能力，不复制、不覆盖平台编号。
- **两条分类轴正交**：`scope`（platform / scene）是复用边界，`system`（System 2 / System 1 / System 0）是认知与执行层级；同一 System 层内可以同时有平台能力和场景功能。
  - System 2 = L4/L5 认知决策、监督、世界模型、记忆与学习；
  - System 1 = L3 调度、任务/序列规划、VLA 动作策略；
  - System 0 = L2 检测、安全、运动学、原子技能、执行控制。

## 1. 场景物体清单（具体物理对象）

| 物体 | 具体规格 / 位置 | 在感知中的角色 |
|---|---|---|
| 光模块 | 带拉环光模块，`149.7 × 22.58 × 10 mm`；红/绿/黄拉环，黄件带散热片 | 被检测、被搬运的唯一工件 |
| 方盘 | 4#方盘（周转盘），`315 × 230 × 40 mm`，`1 × 12 = 12` 槽，8 层堆叠；**当前场景源盘 = 后灰桌中间两盘** `GR_tab0=[-370,50,20]`、`GR_tab1=[-370,450,20]`（黄桌方盘已删除；按阶段换入红/绿/黄满盘） | 源件容器；只有后灰桌中间两盘内的光模块算“源件” |
| 托盘 | 左盘 MOD30，`545 × 380 × 10 mm`，`3 × 10 = 30` 槽，**单 tray** `R_tray1`，位置 `[530,250,5]` | 目标容器；槽位占用状态 |
| 架子车 / 料架 | 放置备用方盘/满盘 | 备件存储；不进入本轮源件/托盘占用感知 |
| 桌面 / 灰桌 / 黄桌 | 承载方盘、托盘的工位台面；前黄桌 x=530 放单 tray，后灰桌 x=-370 放两只源方盘（无黄桌方盘） | 限定有效感知区域 |
| 感知相机 | `ringF` 环前（+X）看前 tray、`ringB` 环后（−X）看后灰桌中间两盘，均 800×450；YOLO 只用这两路；红车上的光模块过滤不参与检测 | YOLO 感知输入图像来源；`topall` 仅用于旧对象识别接口 |
| 翻转电机 | flipN（左, x=91, y=980）、flipS（右, x=91, y=-489）；叉轴 z=200，0..180° | 翻面工位识别 / 位姿校验 |
| 末端执行器更换治具 | 左右三工位集成切换治具，中心 (415,∓297.5)/(415,797.5)，bays S/Q/T | 换夹 / 换吸盘工位识别 |

## 2. 场景功能（第二层）

> 判据格式沿用平台清单：`ID | Feature | 输入 | 输出 | 判据 | 实测/状态`。未实测的数字不填假值。

| ID | Feature | System | 输入 | 输出 | 判据 | 实测/状态 |
|---|---|---|---|---|---|---|
| FN-SYS0-PERC-PAN-01 | 源方盘识别（灰桌两盘） | System 0（L2 感知） | `ringB` 环后 800×450 帧；后灰桌固定盘位 `GR_tab0` [−370,50,20]、`GR_tab1` [−370,450,20]，各 `1×12` 槽；`yolo_tray_mod3d_pose.pt`（单类 `module`） | `pans[]`：源盘 `id`（`GR_tab0` / `GR_tab1`）、`side`（R / L）、槽位 k、3D xyz、conf；`stats{nPan,nBox,nUnmapped,conf,ms}` | 固定源盘位 + YOLO 单类 module 3D 框中心归槽 `xy≤14mm、z≤8mm`；黄桌方盘已删除不参与；旧黄桌 2×6 方盘 CV 已退役 | 已实现（`visionFromYolo` / 状态空间 `_vision_map` 单类归槽；后灰桌两盘） |
| FN-SYS0-PERC-TRAY-01 | Tray盘识别 | System 0（L2 感知） | `ringF` 环前 800×450 帧；单 tray `R_tray1` 固定位置 `[530,250,5]`，MOD30 `3×10` 槽；`yolo_tray_mod3d_pose.pt`（单类 `module`） | `trays[]` / 槽位：`R_tray1`、槽位 r/c、3D xyz、conf；`stats{nTray,nBox,nUnmapped,conf,ms}` | 固定单 tray 槽位几何 + YOLO 单类 module 3D 框中心归槽 `xy≤14mm、z≤7mm`；只认 `R_tray1`，不再输出旧 `L_tray1` / 黄桌双盘 | 已实现（`visionFromYolo` / `_vision_map` 单类归槽；单 tray） |
| FN-SYS0-PERC-SRC-01 | 光模块位姿估计（图像，灰桌源件） | System 0（L2 感知） | `ringB` 环后 800×450 帧；后灰桌 `GR_tab0/GR_tab1` `1×12` 槽位几何；`yolo_tray_mod3d_pose.pt`（YOLO11n-Pose 单类 `module`） | `src.R/src.L`：源盘 id、槽位 k、xyz、yaw、conf、det_id；`stats{nPan,nBox,nUnmapped,conf,ms}` | 单类 `module` 不限 class_id；3D 框中心归槽 `xy≤14mm、z≤8mm`；同槽去重；红车过滤；只读 | 已实现（真实 YOLO3D + ringB 源盘归槽；7 盘每拍 `alt_piece` 重扫并消费 `src`） |
| FN-SYS0-PERC-TRAYSLOT-01 | 托盘光模块槽位占用检测 | System 0（L2 感知） | `ringF` 环前 800×450 帧；单 tray `R_tray1` `3×10` 槽位几何；`yolo_tray_mod3d_pose.pt`（单类 `module`） | `occ.R`：`tid/mask/busy/free`（单 tray `R_tray1`）；tray 检测框 `dets[]`；`stats{nTray,nBox,nUnmapped,conf,ms}` | 单类 `module` 3D 框中心归槽 `xy≤14mm、z≤7mm`；一槽一件；位图 bit=`1<<(r*10+c)`；只认 `R_tray1` | 已实现（`visionFromYolo` 单类版；7 盘每拍 `alt_piece` 重扫并消费 `occ`） |
| FN-SYS0-PERC-TABLE-01 | 工作区域桌子识别 | System 0（L2 感知） | `topall` 顶视全场景帧；HSV 米色/冷灰分割 | `tables[]`：`id`（`yellow_table` / `gray_table`）、`bbox`、`center`、`area_px`、`conf` | 黄桌米色大轮廓 + 灰桌冷灰大平面；长轴竖向/面积门槛；遮挡帧不认 | 已实现（经典 CV，`POST /space/tray/scene/object_vision`；topall 帧 2 桌；中间夹板遮挡时不单独输出） |
| FN-SYS0-PERC-FLIP-01 | 翻转电机识别 | System 0（L2 感知） | `topall` 顶视全场景帧；暗色机体 + 金属叉爪 ROI | `flip_motors[]`：`id`（`flipN` / `flipS`）、`bbox`、`center`、`fork_axis_px`、`fork_tip_px`、`conf` | 中间夹桌左侧暗色机体（尺寸/长宽比/面积过滤；黄桌中心右侧排除）+ 金属叉爪特征；边缘裁切不认 | 已实现（经典 CV，`POST /space/tray/scene/object_vision`；topall 帧 2 台） |
| FN-SYS0-PERC-TOOLCH-01 | 末端执行器更换治具识别 | System 0（L2 感知） | `topall` 顶视全场景帧；米色桌面内暗色结构聚类 | `toolchangers[]`：`id`（`toolchanger_L` / `toolchanger_R`）、`bbox`、`center`、`bays{S,Q,T}`、`conf` | 米色桌面凸包内暗色块邻近聚类；面积/宽高过滤区分托盘网格；上下映射左右 | 已实现（经典 CV，`POST /space/tray/scene/object_vision`；topall 帧 2 套；bays 为竖向三等分估算） |
| FN-SYS1-PLAN-TASK-01 | 摆盘本轮任务规划 | System 1（L3 规划/调度） | FN-SYS0-PERC-SRC-01 `src`、FN-SYS0-PERC-TRAYSLOT-01 `occ`、`/space/plan/task_plan` + `/space/plan/task_ik` | `ROUNDQ/ROUNDTASK/ROUNDIKS`；冻结 `PLAN_RUN/PLAN_RUN_IK` | `nR=min(occ.R.free, src.R)`，`nL=min(occ.L.free, src.L)`；只规划当前 round，单 tray ≤30 件；失败不沿用旧计划 | 已实现（`roundQuery/planRound`）；单轮≤30 件 |
| FN-SYS1-PLAN-FIELD-01 | 势场引导（引力坑 / 吸引子-斥力场） | System 1（L3 规划/调度） | 当前目标/落点、障碍模块、`/space/manifold` | `attractors`/`repulsors`/`potential` 摘要；场景红色引力坑标记 | 页面 `◎ 引力坑` 优先跟随当前活动臂实时目标，其次安全通道 goal，静止时按当前单 tray 场景回退 feed 管道（R/L 分侧）；无目标不显示；只显示/引导，不直接下发运动 | 已实现（页面 `引力坑` + `/space/manifold`；只读引导；当前场景目标一致） |
| FN-SYS0-EXEC-MOTION-01 | 摆盘运动执行控制 | System 0（L2 执行） | `PLAN_RUN/PLAN_RUN_IK`、`intent`、策略服务动作块（SmolVLA/INTACT）、手动关节 intent；安全闸/授权 lease | 双臂 q/tcp/grip、tray 占用、`accepted/rejected`；仿真真实状态回读 | 唯一执行边界；默认 simulation-only，`real_motion=false`；顺序/颜色锁/槽位/安全闸拒绝非法意图 | 已实现仿真边界（`/space/plan/ik/scene900/*`、`runAltPiece`、手动关节/策略按钮）；真机未接 |
| FN-SYS0-EXEC-PLACE-01 | 上料 / 上料翻面执行 | System 0（L2 执行） | `FN-SYS1-PLAN-ORCH-01` 调度；`load_red` / `load_green`、`limit?` | 完成件数 `done/total`、执行状态；场景页 cmd 回执 | `POST /space/skill/exec {op:'action', action:'load_red' / 'load_green'}` → 场景页 `runRedLoad/runFlipLoad`；仿真、非真机 | 已实现（场景页 cmd 通道；后端执行接口已接） |
| FN-SYS0-EXEC-FLIP-01 | 自动翻转放料执行（翻转电机） | System 0（L2 执行） | `theta` 0..180°；`flipN/flipS` | `units[{id,theta}]`、执行状态 | `POST /space/skill/exec {op:'action', action:'flip', theta}` → 场景页 `setFlipTheta`；实测 0°↔90° 回读；与 `FN-SYS0-EXEC-PLACE-01`（`load_green` 翻面放料）组成自动翻转放料链 | 已实现（仿真；场景页 cmd 通道） |
| FN-SYS0-EXEC-CHANGE-01 | 换盘执行 | System 0（L2 执行） | 后灰桌空方盘 / 架子车同色满盘、场景状态 | `moved_empty/moved_full` 或 `skipped`、执行状态 | `POST /space/skill/exec {op:'action', action:'handover'}` → 场景页 `runHandover`；无空盘跳过 | 已实现（仿真；场景页 cmd 通道） |
| FN-SYS0-EXEC-TOOLCH-01 | 换夹 / 更换吸盘执行 | System 0（L2 执行） | `sides?`、`target_type?`（S/Q/T）、当前工具状态 | 更换后 `R/L` 当前工具与工位占用状态 | `POST /space/skill/exec {op:'action', action:'toolchange'}` → 场景页 `toolChange`；同工具跳过 | 已实现（仿真；场景页 cmd 通道） |
| FN-SYS0-EXEC-GRASP-01 | 光模块柔性抓取 | System 0（L2 执行） | 光模块位姿/槽位、当前夹爪类型（S/Q/T） | 抓取动作结果、吸盘/薄片夹状态、放行标志 | 场景页支持单吸盘、4吸盘、薄片夹；按模块类型选择抓取方式；仿真、非真机 | 部分实现（场景仿真；IHS 定制夹爪/真空真机未接） |
| FN-SYS0-EXEC-FINEPOS-01 | 位置微调 | System 0（L2 执行） | 当前/目标 XYZ、安全间隙、`/space/skill/precision` | `Δxyz`、细下探点 `fine_wps`、precision 策略 | 粗定位后 XYZ 精调；走 `space_place_precision` 精度收敛；失败不执行 | 接口/仿真已实现（`/space/skill/precision`）；场景页引用 `precision_policy`；真机与 ≤1mm 待实测 |
| FN-SYS0-EXEC-FINEORI-01 | 姿态微调 | System 0（L2 执行） | 当前/目标 Roll/Pitch/Yaw、`/space/skill/precision` | `Δrpy`、姿态收敛结果、precision 策略 | 对 Roll/Pitch/Yaw 精修正；防角度偏差碰撞；失败不执行 | 接口/仿真已实现（`/space/skill/precision`）；真机与 ≤1mm 待实测 |
| FN-SYS0-EXEC-DUALARM-01 | 双臂协同 | System 0（L2 执行） | 左右臂任务、同一工作空间规划、夹爪状态 | 双臂协同动作序列、`R/L` 完成状态 | 单台机器人左右臂围绕同组任务实时配合；场景页 R/L 交替上料/翻面 | 部分实现（场景双臂仿真 `runAltPiece`/教师循环）；真机双臂未接 |
| FN-SYS0-EXEC-TRAYSWAP-01 | 满 Tray 盘自动换盘执行 | System 0（L2 执行） | tray 占用满（30/30）、红车空 tray 备料垛 | 满 tray 移到红车顶部右侧空位；空 tray 落到黄桌中心；tray 垛层更新 | 场景页 `runTraySwap`；托盘满自动触发（循环内），满盘移出、空盘补入；仿真、非真机 | 已实现（场景页内部执行；随流程触发） |
| FN-SYS0-EXEC-CART-01 | 物流小车换盘执行（上车 / 换车 / 下车） | System 0（L2 执行） | `/space/nav`：`load_blue / swap / unload_red`；tray/车状态 | 上车=满 tray 飞上蓝车叠放；换车=站台车换位；下车=红车顶层空 tray 飞回桌面 | 页面 `4 上车` / `5 换车` / `6 下车` → `navServiceCall` → `/space/nav` 导航服务（VEH.5.422）；仅搬盘/车、不用机械臂；仿真、非真机 | 已实现（场景页按钮 + `/space/nav`；独立物流演示，未接入自动循环） |
| FN-SYS0-SAFE-CORRIDOR-01 | 碰撞检测与避障 / 安全通道纠偏 | System 0（L2 安全 / 执行） | 当前路径航点、障碍盒、20mm 安全包络、`/space/manifold` | `corridor_id`、纠偏 `Δq`、`metrics`、`engine` | `solve_corridor` 成功才执行；`exec_correct` 只纠偏；失败不执行 | 已实现场景仿真（20mm 安全通道/否决+纠偏）；头部 4 相机 BEV/真机碰撞未接；待补实测数值 |
| FN-SYS1-PLAN-MULTI-01 | 多机动作协同 | System 1（L3 规划/调度） | 多设备任务、时间窗、资源互斥锁、辅助机械臂状态 | 联合调度计划、任务派单、协同结果 | 主双臂机器人 + 辅助机械臂/物流设备联合调度；当前仅红蓝车导航/单机编排 | 未完整实现（现有 `/space/nav` 物流车与单机编排；辅助机械臂联合调度未接） |
| FN-SYS1-PLAN-ORCH-01 | 自动调度 / 流程编排（技能编排） | System 1（L3 调度） | `task` 参数、场景状态、reset/vision/models 步骤；执行类功能 `FN-SYS0-EXEC-PLACE/FLIP/CHANGE/TOOLCH-01` | 自动调度结果 / 运行状态；上料/翻转/换盘/换夹执行结果 | `POST /space/skill/orchestrate`；编排执行类功能；运行中再点停止 | 已实现（页面 `自动调度` / `/space/skill/orchestrate`；执行经 `/space/skill/exec` 下发场景 cmd；仿真、非真机；原 `SVC-ALG-ORCH-01` 已合并到本功能） |
| FN-SYS2-INTERACT-VIEW-01 | 场景视图与手动调试交互 | System 2（L4/L5 认知 / 交互） | 视角切换（轴测/主视/左视/俯视）、左右栏显隐、臂选择、关节 J1–J6 步进/±、回待机、保存默认、`🎯 轨迹航点` 面板（`bWps` / `wpBack` / `wpPrev` / `wpNext` / `wpPause` / `wpCopy`） | 视角/面板状态、当前臂 q/tcp、保存默认姿态、复制航点文本 | 页面按钮真实驱动 Three.js 视图与场景状态；保存默认写服务端；不假称真机动作 | 已实现（场景页视图/手动调试控件） |
| FN-SYS2-INTERACT-REC-01 | 场景录制 / 回放 / 画面导出交互 | System 2（L4/L5 认知 / 交互） | `● 录制` / `▶ 播放` / `■ 停止` / `⬇ 导出视频`；`导出 PNG` / `复制图片`；`📤 上报画面`；`⬇ 导出 Excel` | 浏览器内 MP4 录制/回放/导出；PNG/剪贴板；服务端截图（`zmax_data/screenshots/`）；节拍/UPH Excel | 浏览器 `MediaRecorder` 录制场景；截图 POST `/space/tray/scene/shot`；Excel 走 UPH 数据服务；只读/导出，不改执行 | 已实现（场景页录制/导出/上报；Excel 由 `SVC-DATA-UPH-01` 生成） |
| FN-SYS2-INTERACT-LEARN-01 | 教师循环 / 在线学习控制 | System 2（L4/L5 认知 / 交互） | `教师` / `🤖 SmolVLA 学习` / `🧠 INTACT 学习` 按钮；当前循环轮次/轨迹；`/space/tray/scene/teacher_record`、`/space/tray/scene/student_learn`、`/space/tray/scene/intact_action`、`/space/tray/scene/smolvla_action` | 教师 7 盘状态 / 轨迹记录；学习模式状态与 loss 曲线 | 教师按钮触发 7 盘自动循环并记录轨迹；SmolVLA 学习 / INTACT 学习按钮进入对应学习/驱动；旧「学生」按钮已删除；仿真、非真机 | 已实现（场景页按钮 + 后端接口 + loss 曲线） |
| FN-SYS2-INTERACT-MES-01 | 上位业务系统接口 | System 2（L4/L5 认知 / 交互） | MES/WMS/MCS 任务、物料/条码数据；扫码硬件接口（`sRMP-02` 预留） | 标准任务接口、条码读取结果、MES 上报状态 | 向 MES/WMS/MCS/客户调度系统提供标准任务接口；扫码支持并上报 MES | 未实现（仅接口定义；场景无 MES/WMS/MCS endpoint，扫码硬件预留） |
| FN-SYS2-INTERACT-HMI-01 | 摆盘工位 HMI 人机交互 | System 2（L4/L5 认知 / 交互） | 操作员登录（演示门禁）；内嵌 `scene_marvin_900` iframe；`/space/tray/scene/plan.json`、`home`、`step_state.json`、`export.xlsx` | HMI 交互页面 `/space/tray/hmi`；七画面总览、机械臂 12 轴点动、播放/倍速、工序跟随、配置选择、报警/事件日志 | 页面可达 200；iframe 场景连通；点动/播放/配置等真实写场景状态；吸盘/夹爪/变距标预留不假装动作；门禁不鉴权 | 已实现（`/space/tray/hmi`；真件=机械臂点动+播放/倍速+工序跟随+事件；预留=吸盘/夹爪/变距；内嵌场景同源） |

### 2.1 依赖关系

| 场景功能 | 节点 | 入口 | 复用的平台能力 |
|---|---|---|---|
| FN-SYS0-PERC-SRC-01 | VEH.5.252 | `POST /space/tray/scene/yolo_vision`（`ringB` 帧）；快照 `/space/model/yolo/scene900/state` | F-C01 YOLO 真实检测（单类 `module`） |
| FN-SYS0-PERC-TRAYSLOT-01 | VEH.5.252 | `POST /space/tray/scene/yolo_vision`（`ringF` 帧）；同上 | F-C01 YOLO 真实检测（单类 `module`） |
| FN-SYS0-PERC-PAN-01 | VEH.5.252 | `POST /space/tray/scene/yolo_vision`（`ringB` 帧）；固定盘位 `GR_tab0/GR_tab1` | YOLO3D 单类 `module` 归槽 |
| FN-SYS0-PERC-TRAY-01 | VEH.5.252 | `POST /space/tray/scene/yolo_vision`（`ringF` 帧）；单 tray `R_tray1` | YOLO3D 单类 `module` 归槽 |
| FN-SYS1-PLAN-TASK-01 | VEH.5.261 | `/space/plan/scene900/*`；`/space/plan/task_plan`、`/space/plan/task_ik` | F-D01 任务规划能力 |
| FN-SYS1-PLAN-FIELD-01 | VEH.5.261 | `/space/manifold`（势场/引力坑） | 流形势场 / 安全通道 |
| FN-SYS0-EXEC-CART-01 | VEH.5.422 | `/space/nav`（`load_blue / swap / unload_red`）；页面 4/5/6 按钮 | 物理世界导航服务 / 场景仿真 |
| FN-SYS0-EXEC-TRAYSWAP-01 | —（场景页） | 场景页 `runTraySwap`（满 tray 自动换） | 场景仿真 |
| FN-SYS0-EXEC-GRASP-01 | —（场景页） | 场景页抓取动作（单吸盘/4吸盘/薄片夹） | 场景仿真 |
| FN-SYS0-EXEC-FINEPOS-01 | VEH.5.267 | `/space/skill/precision`（`space_place_precision.py`） | precision 精度技能 |
| FN-SYS0-EXEC-FINEORI-01 | VEH.5.267 | `/space/skill/precision`（SE(3)+yaw） | precision 精度技能 |
| FN-SYS0-EXEC-DUALARM-01 | —（场景页） | 场景双臂 R/L 协同 | 场景仿真 |
| FN-SYS1-PLAN-MULTI-01 | VEH.5.422（物流车部分） | `/space/nav`（红蓝车）；辅助机械臂/多机联合调度未接 | 多机调度设计定义 |
| FN-SYS2-INTERACT-MES-01 | — | 无（预留 MES/WMS/MCS/扫码） | 仅接口定义 |
| FN-SYS0-EXEC-MOTION-01 | VEH.5.267 | `/space/plan/ik/scene900/*` | F-B09 否决 / F-B11 安全限幅 |
| FN-SYS2-INTERACT-HMI-01 | —（8888 页面） | `/space/tray/hmi`（内嵌 `/space/tray/scene_marvin_900_state?hmi=1`） | 页面交互 / 场景状态读取 |
| FN-SYS2-INTERACT-VIEW-01 | —（8888 页面） | `/space/tray/scene_marvin_900_state`（Three.js 视图） | Three.js 场景接口 / 场景状态 |
| FN-SYS2-INTERACT-REC-01 | —（8888 页面） | 场景页录制/截图 + `/space/tray/scene/shot` + `/space/tray/scene/export.xlsx` | 浏览器录制 / 截图 / UPH 导出 |
| FN-SYS2-INTERACT-LEARN-01 | —（8888 页面） | `/space/tray/scene/teacher_record`、`/space/tray/scene/student_learn` | 示教 / 在线学习服务 |

## 3. 场景工艺 / 流程（第一层）

| ID | 流程 | 组成 | 说明 |
|---|---|---|---|
| FLOW-S900-01 | 7 盘自动循环 | ①视觉引导 → ②上料 / ⑦上料翻面（红4→绿2→黄1；绿翻面、黄换薄片夹）→ 满盘自动换 tray → 方盘空自动换盘 → 黄阶段黄盘准备 → 第 7 盘黄满停；目标单 tray `R_tray1`（30 槽），源盘后灰桌 `GR_tab0/GR_tab1`（各 12 槽）；每拍 `alt_piece` 先跑真实 YOLO，取放只认 `src/occ`（`FN-SYS0-PERC-PAN-01/TRAY-01/SRC-01/TRAYSLOT-01`）→ `FN-SYS1-PLAN-TASK-01` → `FN-SYS0-EXEC-*` → `FN-SYS0-SAFE-CORRIDOR-01` | 红4→绿2→黄1，共 210 件/51 拍；第 7 盘黄满停；当前默认规则 7 盘每拍重扫 `ringF/ringB` YOLO，轨迹仍走规则固定轨迹；页面 `3 换盘` 是独立方盘换盘按钮，`4 上车 / 5 换车 / 6 下车` 由 `FN-SYS0-EXEC-CART-01` 承载，是独立物流演示按钮，未接入自动循环 |

## 4. 服务层（第三层）

| ID | 服务 | 类型 | 入口 / 数据源 | 被哪些功能使用 |
|---|---|---|---|---|
| SVC-ALG-YOLO-01 | YOLO 光模块检测与归槽算法服务（ringF/ringB 单类 module） | 算法服务 | `POST /space/tray/scene/yolo_vision` | FN-SYS0-PERC-PAN-01, FN-SYS0-PERC-TRAY-01, FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAYSLOT-01 |
| SVC-ALG-OBJECT-01 | 场景对象视觉感知算法服务（桌子/翻转电机/治具） | 算法服务 | `POST /space/tray/scene/object_vision`（`scene_object_perception.py`，经典 CV；topall 800×450 帧） | FN-SYS0-PERC-TABLE-01, FN-SYS0-PERC-FLIP-01, FN-SYS0-PERC-TOOLCH-01 |
| SVC-ALG-ACTION-01 | 摆盘动作序列规划服务（VEH.5.267 主功能） | 算法服务 | `POST /space/plan/task_plan`（`mode=action_seq`；`space_tray_action_plan.py`） | FN-SYS1-PLAN-TASK-01 |
| SVC-ALG-PLAN-01 | 摆盘轨迹规划服务（挂载到 VEH.5.261） | 算法服务 | `POST /space/plan/task_ik`（`mode=arm_batch` / `arm_traj`；`space_tray_scene_traj.py`）+ `/space/plan` | FN-SYS1-PLAN-TASK-01 |
| SVC-ALG-FLIP-01 | 自动翻转 SK13 算法服务（VEH.5.268） | 算法服务 | `/space/skill/flip`（`space_flip_service.py`，仿真契约 `real_send=False`） | FN-SYS0-EXEC-FLIP-01 |
| SVC-ALG-ORCH-01 | 总调度 Orchestrator 工序编排服务（VEH.5.522） | 算法服务 | `/space/skill/orchestrate` · `/last.json`（`space_orchestrator_service.py`） | FN-SYS1-PLAN-ORCH-01, FLOW-S900-01 |
| SVC-ALG-FUSION-01 | 融合 7 盘自动循环调度服务 | 算法服务 | `/space/state-space/runtime/{flow,stop,trigger}` · `/space/state-space/fusion_log`（`space_scene_runtime.py`；默认规则 YOLO+规划/轨迹） | FLOW-S900-01, FN-SYS2-INTERACT-LEARN-01 |
| SVC-ALG-EXEC-01 | 摆盘运动执行控制算法服务 | 算法服务 | `/space/skill/exec` + `/space/plan/ik/scene900/*` | FN-SYS0-EXEC-MOTION-01 |
| SVC-ALG-CORRIDOR-01 | 安全通道 / 流形势场算法服务 | 算法服务 | `POST /space/tray/scene/exec_corridor` + `POST /space/tray/scene/exec_correct`；`/space/manifold`（`space_manifold_service.solve_corridor` / 引力坑场） | FN-SYS0-SAFE-CORRIDOR-01, FN-SYS1-PLAN-FIELD-01 |
| SVC-ALG-PRECISION-01 | 精准放置 / 位置姿态微调算法服务 | 算法服务 | `/space/skill/precision`（旧 `/space/plan/precision` 兼容；`space_place_precision.py`） | FN-SYS0-EXEC-FINEPOS-01, FN-SYS0-EXEC-FINEORI-01 |
| SVC-POLICY-INTACT-01 | INTACT + DiT 策略服务 | 策略服务 | `POST /space/tray/scene/intact_action` · `/space/model/api/intact/chain/{encode,latent,intent,lora,manifold,flow,flow_goal,action,action_live}` | FN-SYS0-EXEC-MOTION-01（场景独立驱动 🧠 INTACT） |
| SVC-POLICY-SMOLVLA-01 | SmolVLA 策略服务 | 策略服务 | `POST /space/tray/scene/smolvla_action` | FN-SYS0-EXEC-MOTION-01（场景独立驱动 🤖 SmolVLA） |
| SVC-LEARN-STUDENT-01 | 学生在线学习服务 | 学习服务 | `POST /space/tray/scene/student_learn` | FN-SYS2-INTERACT-LEARN-01, FLOW-S900-01（示教轨迹） |
| SVC-DATA-SCENE-01 | 摆盘场景几何数据服务 | 数据服务 | `/space/tray/scene_marvin/scene.json`（`scene_marvin_900_state`，`single_tray=True, marvin_robot=True`；旧 `/space/tray/scene/scene.json` 兼容） | FN-SYS0-PERC-PAN-01, FN-SYS0-PERC-TRAY-01, FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAYSLOT-01, FN-SYS1-PLAN-TASK-01, FN-SYS2-INTERACT-VIEW-01 |
| SVC-DATA-RECORD-01 | 示教轨迹 / 录制数据服务 | 数据服务 | `POST /space/tray/scene/teacher_record` | FN-SYS2-INTERACT-LEARN-01, FN-SYS2-INTERACT-REC-01, FLOW-S900-01 |
| SVC-DATA-DATASPACE-01 | 统一数据空间 / 单表总线数据服务 | 数据服务 | `/space/dataspace` · `/space/dataspace.json` · `/space/dataspace/topics.json` · `/space/dataspace/state`（`space_dataspace_service.py`） | VEH.5.257 / FLOW-S900-01 |
| SVC-DATA-UPH-01 | UPH / 节拍计算与导出数据服务 | 数据服务 | `/space/tray/scene/beat` · `/space/tray/scene/beats_all` · `/space/tray/scene/export.xlsx`（`_BEATS` + `space_tray_scene_uph.py` + 页面 `TAKT`） | FLOW-S900-01, FN-SYS2-INTERACT-REC-01 |
| SVC-API-THREE-01 | Three.js 摆盘场景页面与执行接口服务 | 接口服务 | `/space/tray/scene` · `/space/plan/ik/scene900/*` | FN-SYS0-EXEC-MOTION-01, FN-SYS2-INTERACT-VIEW-01 |
| SVC-API-NAV-01 | 物理世界导航服务（红蓝车换车 / 上下盘） | 接口服务 | `/space/nav` · `/space/tray/scene/nav`（`space_nav_service.py`，VEH.5.422） | FN-SYS0-EXEC-CART-01, FN-SYS1-PLAN-MULTI-01 |
| SVC-API-HMI-01 | 摆盘工位 HMI 人机交互接口服务 | 接口服务 | `/space/tray/hmi`（`space_tray_hmi_page.py`；帮助页 `/space/tray/hmi/help.pdf`、`/space/tray/hmi/fig/*`） | FN-SYS2-INTERACT-HMI-01 |

## 5. 边界声明

- 本文件只定义**场景功能**，不重写平台能力清单。
- FN-SYS0-PERC-SRC-01/FN-SYS0-PERC-TRAYSLOT-01 是“方盘光模块源件”和“托盘光模块占槽”两个独立原子功能；它们共享一次 YOLO 检测结果，但输出契约分开。
- 不识别拉环颜色（颜色由任务盘序/当前 tray 状态给定）；不做缺陷检测；不把架子车备件算作源件。
- 真机运动未授权前，FN-SYS0-EXEC-MOTION-01 只允许仿真/只读状态，`real_motion:true` 必须拒绝。

# 🧩 摆盘场景 scene_marvin_900 功能清单（Scene Feature Pack）

范围：`http://127.0.0.1:8888/space/tray/scene_marvin_900`  
分类：`scope = scene`，`scene_id = scene_marvin_900`

## 0. 分类规则（平台能力 vs 场景功能）

### 0.1 三级结构（2026-12-24 定）
- **第一层 工艺**：任务链 / 流程，例 `FLOW-S900-01 7 盘自动循环`；由多个功能编排而成。
- **第二层 功能**：可独立验证的能力单元，例 `FN-SYS0-PERC-SRC-01 方盘光模块源件检测`；功能带 `scope=platform|scene` 标签。
- **第三层 服务**：功能依赖或暴露的服务，分 `算法服务 / 数据服务 / 接口服务`，编号 `SVC-<类型>-<对象>-<序号>`：`SVC-ALG-*` 算法、`SVC-DATA-*` 数据、`SVC-API-*` 接口；例 `SVC-ALG-YOLO-01`、`SVC-DATA-SCENE-01`、`SVC-API-YOLO-01`。
- 关系：`工艺 → 功能 → 服务` 是主分类；`平台能力 / 场景功能` 是功能层的 scope 标签；`System 2/1/0` 是功能的运行层级。

- **平台能力**：与具体场景无关，可被多个工位复用；继续保留在 `state_space_feature_list.md` 的 `F-A–F-H`，不因摆盘场景改写。
- **场景功能**：面向具体物体和具体场景的原子能力；编号规则 `FN-<System>-<能力类>-<对象>-<序号>`，例 `FN-SYS0-PERC-SRC-01`。平台能力编号是 `FN-SYS0-01`（无能力类/对象段），不会冲突。
- **英文缩写**：能力类 `PERC`（感知）/ `PLAN`（规划）/ `EXEC`（执行）/ `SAFE`（安全）；对象 `PAN`（方盘）/ `MOD`（光模块）/ `TRAY`（托盘）/ `TASK`（任务）/ `MOTION`（运动）/ `SRC`（源件组合）。保留拆分用：`FN-SYS0-PERC-PAN-01 方盘识别`、`FN-SYS0-PERC-MOD-01 光模块识别`、`FN-SYS0-PERC-TRAY-01 托盘槽位识别`；当前实现组合功能为 `FN-SYS0-PERC-SRC-01 方盘光模块源件检测`（PAN+MOD+归槽）。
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
| 方盘 | 4#方盘（周转盘），`315 × 230 × 40 mm`，`1 × 12 = 12` 槽，8 层堆叠；桌面盘 `R_tab1=[645,-297.5,20]`，`L_tab1=[645,797.5,20]`，黄阶段 `G_tab0/G_tab1` | 源件容器；只有桌面方盘内的光模块算“源件” |
| 托盘 | 左盘 MOD30，`545 × 380 × 10 mm`，`3 × 10 = 30` 槽，单 tray，位置 `[530,250,5]` | 目标容器；槽位占用状态 |
| 架子车 / 料架 | 放置备用方盘/满盘 | 备件存储；不进入本轮源件/托盘占用感知 |
| 桌面 / 灰桌 / 黄桌 | 承载方盘、托盘的工位台面 | 限定有效感知区域 |
| 顶视相机 | R/L 两个顶视视角，960×720 | 感知输入图像来源 |

## 2. 场景功能（第二层）

> 判据格式沿用平台清单：`ID | Feature | 输入 | 输出 | 判据 | 实测/状态`。未实测的数字不填假值。

| ID | Feature | System | 输入 | 输出 | 判据 | 实测/状态 |
|---|---|---|---|---|---|---|
| FN-SYS0-PERC-SRC-01 | 方盘光模块源件检测 | System 0（L2 感知） | R/L 顶视帧；4#方盘 `1×12` 槽位几何；`yolo_tray_mod3d_pose.pt` | `src.R/src.L`：方盘 id、槽位 k、xyz、yaw、conf、det_id；`stats{nPan,nBox,nUnmapped,conf,ms}` | 只认桌面方盘的 `class_id=0` 光模块；最近槽位 xy≤14mm、z≤8mm；同槽去重；只读 | 已实现（`visionYoloScan/visionFromYolo`）；待补实测数值 |
| FN-SYS0-PERC-TRAY-01 | 托盘光模块槽位占用检测 | System 0（L2 感知） | R/L 顶视帧；MOD30 `3×10` 槽位几何；`yolo_tray_mod3d_pose.pt` | `occ.R/occ.L`：`tid/mask/busy/free`；tray 检测框 `dets[]`；`stats{nTray,nBox,nUnmapped,conf,ms}` | 非 `class_id=0` 的托盘内光模块；最近槽位 xy≤14mm、z≤7mm；一槽一件；位图 bit=`1<<(r*10+c)` | 已实现（`visionFromYolo`）；待补实测数值 |
| FN-SYS1-PLAN-TASK-01 | 摆盘本轮任务规划 | System 1（L3 规划/调度） | FN-SYS0-PERC-SRC-01 `src`、FN-SYS0-PERC-TRAY-01 `occ`、`/space/plan/task_plan` + `/space/plan/task_ik` | `ROUNDQ/ROUNDTASK/ROUNDIKS`；冻结 `PLAN_RUN/PLAN_RUN_IK` | `nR=min(occ.R.free, src.R)`，`nL=min(occ.L.free, src.L)`；只规划当前 round，单 tray ≤30 件；失败不沿用旧计划 | 已实现（`roundQuery/planRound`）；单轮≤30 件 |
| FN-SYS0-EXEC-MOTION-01 | 摆盘运动执行控制 | System 0（L2 执行） | `PLAN_RUN/PLAN_RUN_IK` 或 `intent`；安全闸/授权 lease | 双臂 q/tcp/grip、tray 占用、`accepted/rejected`；仿真真实状态回读 | 唯一执行边界；默认 simulation-only，`real_motion=false`；顺序/颜色锁/槽位/安全闸拒绝非法意图 | 已实现仿真边界（`/space/plan/ik/scene900/*`、`runAltPiece`）；真机未接 |

### 2.1 依赖关系

| 场景功能 | 节点 | 入口 | 复用的平台能力 |
|---|---|---|---|
| FN-SYS0-PERC-SRC-01 | VEH.5.252 | `POST /space/tray/scene/yolo_vision`；快照 `/space/model/yolo/scene900/state` | F-C01 YOLO 真实检测 |
| FN-SYS0-PERC-TRAY-01 | VEH.5.252 | 同上 | F-C01 YOLO 真实检测 |
| FN-SYS1-PLAN-TASK-01 | VEH.5.261 | `/space/plan/scene900/*`；`/space/plan/task_plan`、`/space/plan/task_ik` | F-D01 任务规划能力 |
| FN-SYS0-EXEC-MOTION-01 | VEH.5.267 | `/space/plan/ik/scene900/*` | F-B09 否决 / F-B11 安全限幅 |

## 3. 场景工艺 / 流程（第一层）

| ID | 流程 | 组成 | 说明 |
|---|---|---|---|
| FLOW-S900-01 | 7 盘自动循环 | FN-SYS0-PERC-SRC-01/FN-SYS0-PERC-TRAY-01 → FN-SYS1-PLAN-TASK-01 → FN-SYS0-EXEC-MOTION-01 → 换 tray/换方盘/黄盘准备 | 红4→绿2→黄1，共 210 件/51 拍；第 7 盘黄满停 |
| FLOW-S900-02 | UPH / 节拍观测 | 整批累计 + HMI/场景曲线 | 优化配置 红1208 / 绿886 / 黄604，整线 969 件/h；底线 红900/绿660/黄450 |

## 4. 服务层（第三层）

| ID | 服务 | 类型 | 入口 / 数据源 | 被哪些功能使用 |
|---|---|---|---|---|
| SVC-ALG-YOLO-01 | YOLO 光模块检测与归槽算法服务 | 算法服务 | `POST /space/tray/scene/yolo_vision` | FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAY-01 |
| SVC-ALG-PLAN-01 | 摆盘任务规划 / IK 算法服务 | 算法服务 | `/space/plan/task_plan` + `/space/plan/task_ik` | FN-SYS1-PLAN-TASK-01 |
| SVC-ALG-EXEC-01 | 摆盘运动执行控制算法服务 | 算法服务 | `/space/plan/ik/scene900/*` | FN-SYS0-EXEC-MOTION-01 |
| SVC-DATA-FEAT-01 | 工程库功能清单数据服务 | 数据服务 | `data/database/zmax/zmax_engineering.db :: functions` | 平台 FN-* 87 条 |
| SVC-DATA-SCENE-01 | 摆盘场景几何数据服务 | 数据服务 | `/space/tray/scene_marvin_900/scene.json` | FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAY-01, FN-SYS1-PLAN-TASK-01 |
| SVC-DATA-DOC-01 | 场景功能清单数据服务 | 数据服务 | 本文件 `scene_marvin_900_feature_list.md` | FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAY-01, FN-SYS0-EXEC-MOTION-01, FN-SYS1-PLAN-TASK-01, FLOW-S900-* |
| SVC-API-FEAT-01 | 功能清单接口服务 | 接口服务 | `GET /space/features` · `/space/features.json` | 页面 / 外部只读 |
| SVC-API-YOLO-01 | 场景视觉检测接口服务 | 接口服务 | `POST /space/tray/scene/yolo_vision` | FN-SYS0-PERC-SRC-01, FN-SYS0-PERC-TRAY-01 |
| SVC-API-PLAN-01 | 规划接口服务 | 接口服务 | `/space/plan/scene900/*` | FN-SYS1-PLAN-TASK-01 |
| SVC-API-EXEC-01 | 执行控制接口服务 | 接口服务 | `/space/plan/ik/scene900/*` | FN-SYS0-EXEC-MOTION-01 |

## 5. 边界声明

- 本文件只定义**场景功能**，不重写平台能力清单。
- FN-SYS0-PERC-SRC-01/FN-SYS0-PERC-TRAY-01 是“方盘光模块源件”和“托盘光模块占槽”两个独立原子功能；它们共享一次 YOLO 检测结果，但输出契约分开。
- 不识别拉环颜色（颜色由任务盘序/当前 tray 状态给定）；不做缺陷检测；不把架子车备件算作源件。
- 真机运动未授权前，FN-SYS0-EXEC-MOTION-01 只允许仿真/只读状态，`real_motion:true` 必须拒绝。

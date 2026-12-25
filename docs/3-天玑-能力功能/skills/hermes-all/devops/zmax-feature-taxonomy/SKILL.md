---
name: zmax-feature-taxonomy
description: Use when 按三层工艺/功能/服务分类、分平台/场景或改 /space 功能清单服务.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [zmax, feature-list, system-design, taxonomy]
    related_skills: [zmax-scene-marvin-900-system, zmax-service-architecture]
---

# Z-MAX 功能清单分类与 /space 功能清单服务

## When to Use
- 要按「第一层 工艺 → 第二层 功能 → 第三层 服务」组织功能清单，或把功能挂到 System 2 / System 1 / System 0。
- 要给具体摆盘/工位场景定义原子功能，区分平台能力与场景功能，或给功能挂算法/数据/接口服务。
- 要改 8888 的 `/space/features` 页面/JSON、加分类折叠/搜索/导出，或做 `/space/structure` 三层结构总览页。

## 分类铁律

1. **主层级是三层，不是双轴**：第一层**工艺**（任务链/流程，`FLOW-*`）→ 第二层**功能**（可独立验证的原子能力，`FN-*`）→ 第三层**服务**（`SVC-*`：算法服务/数据服务/接口服务）。`scope=platform|scene` 只是功能层的标签；`System 2|1|0|平台支撑` 只是功能的运行层级。页面默认按三层展示，System/scope 只作为功能层的备用视图。
2. **编号必须一套口径**：所有原子功能统一 `FN-`；场景功能用 `FN-<System>-<能力类>-<对象>-<序号>`，能力类英文缩写 `PERC`(感知)/`PLAN`(规划)/`EXEC`(执行)/`SAFE`(安全)/`INTERACT`(交互)，对象 `PAN/MOD/TRAY/TRAYSLOT/TABLE/FLIP/TOOLCH/SRC/TASK/MOTION/ORCH/CORRIDOR/HMI`。平台 `FN-SYS2-01/FN-SYS1-31/FN-SYS0-35/FN-PLAT-74`（无能力类/对象段，不冲突）；流程 `FLOW-S900-01`（`FLOW-S900-02` 已删除，UPH/节拍观测不是工艺）；服务统一 `SVC-<ALG|POLICY|LEARN|DATA|API>-<对象>-<序号>`（没有 EXEC 服务类型）。当前场景服务 14 条：算法 5 条 `SVC-ALG-YOLO-01` / `SVC-ALG-OBJECT-01` / `SVC-ALG-PLAN-01` / `SVC-ALG-EXEC-01` / `SVC-ALG-CORRIDOR-01`，策略 2 条 `SVC-POLICY-INTACT-01` / `SVC-POLICY-SMOLVLA-01`，学习 1 条 `SVC-LEARN-STUDENT-01`，数据 4 条 `SVC-DATA-SCENE-01`（scene.json 几何）/ `SVC-DATA-RECORD-01`（teacher_record）/ `SVC-DATA-DATASPACE-01`（`/space/dataspace` + `/space/dataspace.json` + `/topics.json` + `/state`，`space_dataspace_service.py` 单表总线）/ `SVC-DATA-UPH-01`（`/space/tray/scene/beat` + `/beats_all` + `/export.xlsx`，`_BEATS` + `space_tray_scene_uph.py` + 页面 `TAKT`），接口 2 条 `SVC-API-THREE-01`（只接 three.js，不直连真机）、`SVC-API-HMI-01`（`/space/tray/hmi`）。`SVC-ALG-ORCH-01` 已合并到 `FN-SYS1-PLAN-ORCH-01`，`SVC-EXEC-*` 已删除（执行动作属第二层 `FN-SYS0-EXEC-*` 功能）；不要恢复旧 `SVC-DATA-FEAT-01`/`SVC-DATA-DOC-01`/`SVC-API-FEAT-01`/`SVC-API-YOLO-01`/`SVC-API-PLAN-01`。禁止场景用 `F-Ixx`、裸 `FN-Ixx`、旧 `FN-SYS0-S900-*` 或裸 `SVC-ALG-01` 这类无对象编号；改前缀/改编号/增删服务要同步场景 md、`space_feature_service.py` 的 `SERVICES` 与解析前缀（`startswith("| FN-SYS")`）、服务 `used_by`、`space_structure_page.py` 类目识别（`fcat`）、`space_index_page.py` 计数文案，并回读 `/space/features.json` 验证所有引用一致。
3. **先判 scope**：换场景/换物体还能复用 ⇒ 平台；绑定具体场景的物体、槽位、盘序、几何 ⇒ 场景。
4. **再判 system**：System 2 = L4/L5 认知、监督、世界模型、记忆、学习；System 1 = L3 调度、任务/序列规划、VLA；System 0 = L2 检测、安全、运动学、原子技能、执行控制。
5. **原子功能 vs 工艺/流程**：多盘自动循环、换盘、UPH 观测是 `FLOW-*` 工艺，不混进原子功能表。用户面向的工艺名称写业务动作，不写内部角色词：`FLOW-S900-01` 叫「7 盘自动循环」而不是「教师 7 盘自动循环」；场景页按钮里的“教师/学生”模式名另算，不要顺手改。当前 `FLOW-S900-01` 实际教师循环：①视觉引导 → ②上料/⑦上料翻面（红4→绿2→黄1；绿翻面、黄换薄片夹）→ 满盘自动换 tray → 方盘空自动换盘 → 黄阶段黄盘准备 → 第 7 盘黄满停；页面 `3 换盘` 是独立方盘换盘按钮（教师内部也调用换盘），`4 上车 / 5 换车 / 6 下车` 是独立物流演示按钮、未接入教师自动循环，不要把这四个按钮误写成 7 盘自动循环的顺序步骤。
6. **平台基线不改写**：旧 `state_space_feature_list.md` 的 `F-A–F-H` 保留为平台能力；场景功能新增独立场景章节/文件，用 `FN-<System>-<能力类>-<对象>-<序号>` 编号，并写 `depends_on` 复用平台能力（如 `FN-SYS0-PERC-SRC-01/FN-SYS0-PERC-TRAYSLOT-01` 复用 `F-C01 YOLO`，`FN-SYS0-PERC-PAN-01/FN-SYS0-PERC-TRAY-01/FN-SYS0-PERC-TABLE-01/FN-SYS0-PERC-FLIP-01/FN-SYS0-PERC-TOOLCH-01` 走 `SVC-ALG-OBJECT-01` 经典 CV）。
7. **具体物体定义**：不要用泛泛“视觉感知”。至少写清：光模块（带拉环，`149.7×22.58×10mm`）、方盘/4#周转盘（`315×230×40mm`，`1×12` 槽，源件容器）、目标托盘/左盘 MOD30（`545×380×10mm`，`3×10=30` 槽，目标容器）。方盘里的光模块=源件；托盘里的光模块=占位件；架子车/备用盘不算源件。
8. **摆盘场景功能清单（当前 16 条，scene_marvin_900）**：感知 7 条 `FN-SYS0-PERC-PAN-01` 方盘识别、`FN-SYS0-PERC-TRAY-01` Tray盘识别、`FN-SYS0-PERC-SRC-01` 方盘光模块源件检测（组合源件）、`FN-SYS0-PERC-TRAYSLOT-01` Tray 槽位占用检测、`FN-SYS0-PERC-TABLE-01` 工作区域桌子识别、`FN-SYS0-PERC-FLIP-01` 翻转电机识别、`FN-SYS0-PERC-TOOLCH-01` 末端执行器更换治具识别；规划 2 条 `FN-SYS1-PLAN-TASK-01`、`FN-SYS1-PLAN-ORCH-01`；执行 5 条 `FN-SYS0-EXEC-MOTION-01`、`FN-SYS0-EXEC-PLACE-01` 上料/上料翻面、`FN-SYS0-EXEC-FLIP-01` 翻转、`FN-SYS0-EXEC-CHANGE-01` 换盘、`FN-SYS0-EXEC-TOOLCH-01` 换夹；安全 1 条 `FN-SYS0-SAFE-CORRIDOR-01`；交互 1 条 `FN-SYS2-INTERACT-HMI-01`（`/space/tray/hmi`）。策略/学习只在第三层服务，不再列第二层功能。不要把「感知类」当功能名，它是功能类目（System 0）。
   - **识别类必须区分真视觉与几何/状态真源**：`SRC/TRAYSLOT` 走真实 YOLO 检测；`TABLE/FLIP/TOOLCH/PAN/TRAY` 走 `POST /space/tray/scene/object_vision` 真实像素算法（topall 帧，HSV/轮廓/暗块聚类/金属叉 ROI）；新增“识别”功能必须有真实输出/来源，不得把 `scene.json` 读取或本地常量说成视觉识别；几何真源只用于 `SVC-DATA-SCENE-01`。
   - **页面本地仿真动作也要如实分层**：`EXEC-PLACE/CHANGE/FLIP/TOOLCH` 对应场景页按钮，统一经后端 `/space/skill/exec` 提交 scene cmd 再由场景页执行；仍是仿真、非真机，`status` 写清“已实现（场景页 cmd 通道；仿真、非真机）”；`used_by` 不硬挂 `SVC-API-THREE-01`。审计时把“真实后端调用 / 本地 JS 仿真 / 几何真源读取”三种证据分开。
9. **服务层字段齐全**：每条服务至少写 `svc_id/name/svc_type(algorithm|policy|learn|data|api)/svc_type_label/endpoint/source/used_by/status/note`；`svc_id` 走 `SVC-<类型>-<对象>-<序号>`，服务映射必须指向真实端点或数据源（例：YOLO 检测 → `SVC-ALG-YOLO-01`，对象视觉 → `SVC-ALG-OBJECT-01`，`POST /space/tray/scene/yolo_vision|object_vision`；规划 → `SVC-ALG-PLAN-01`，`/space/plan/task_plan` + `/space/plan/task_ik`；执行边界 → `SVC-ALG-EXEC-01` / `SVC-API-THREE-01`，`/space/plan/ik/scene900/*`），不能只写类型名；执行动作本身不列服务。
10. **全集真源是工程库 `functions` 表**，不是旧文档：查 `data/database/zmax/zmax_engineering.db`；`docs/.../功能清单_Z-MAX_20261012.md` 的 74 条是历史快照。场景 `FN-*` 未进 `functions` 前，由 `/space/features` 合并展示。

## 在 8888 `/space` 加功能清单/结构页服务

- 路径分工：`/space/features` 是功能清单明细（平台 87 + 场景 16 = 103 功能，搜索/筛选/折叠/导出），`/space/structure` 是三层结构总览（第一层 工艺 → 第二层 功能 → 第三层 服务 一页看全）。用户说“把三层放在一起查看/结构”时用 `/space/structure`，不要把全部平台功能塞进结构总览；结构页只聚焦场景流程 1 + 场景功能 16 + 服务 14，顶部链接回 `/space/features` 明细。
- 不新开端口：`GET /space/features` 页面 + `GET /space/features.json` JSON；实现模块 `tools/space_feature_service.py`，在 `tools/space_server.py` 的 `do_GET` 分发，入口挂到 `space_index_page.py` 的 `ITEMS` 与 `space_state_space_service.services_payload()` 的 `features` 字段。
- 结构页单独模块 `tools/space_structure_page.py`：`structure_payload()` 复用 `space_feature_service.payload()`，只取 `scene_flows` + `scope=scene` 的 `functions` + `services`；`structure_html()` 内嵌 `__DATA__`，用 `<section class="layer">` 三段竖排 + 顶部 strip 显示 `工艺 → 功能 → 服务`，功能卡按 ID 中的 `-PERC-/-PLAN-/-EXEC-/-INTERACT-/-SAFE-` 分感知/规划/执行/交互/安全类，服务卡按 `algorithm/policy/learn/data/api` 分组，每张功能卡列出它调用的 `svc_id`。路由注册 `/space/structure` 并给 `.html/three-layer/layers/architecture` 别名；`space_server.py` 分支放在 `/space/features` 之前。
- 数据只读：SQLite `file:<db>?mode=ro` + `uri=True`；场景功能从 `docs/3-天玑-能力功能/scene_marvin_900_feature_list.md` 每次请求解析——`| FN-SYS` 行进 `functions`（须校验列数≥7，跳过只引用编号的对照表），`| FLOW-S900` 行进 `scene_flows`；服务放在模块常量 `SERVICES`（`hierarchy_layer="第三层 服务"`），不要在页面里手写死行。
- **三层嵌套折叠**：页面 `GROUP='layer'` 默认渲染 3 个顶层 section：`L1 工艺`、`L2 功能`（内部再按 System 2/1/0/平台支撑分 4 个 `.subcat`）、`L3 服务`（内部按算法/策略/学习/数据/接口分 5 个 `.subcat`，没有执行服务分组）。每个 `.cat`/`.subcat` 用 `data-cat` 键（`L1/L2/L3`、`L2:sys2…`、`L3:algorithm|policy|learn|data|api`），点 header 切换 `.collapsed` 并维护 `COLLAPSED` set；`全部折叠/展开` 遍历/填充 `ALL_KEYS`。备用视图 `sys`/`scope` 仍保留。旧选择器 `#f_all/#f_plat/#f_scene` 已废弃，浏览器验收改用 `.cat` / `.subcat`。
- JSON 字段：`hierarchy`、`layers{process,function,service}`、`functions`、`scene_flows`、`services`、`systems`；`summary{total,platform,scene,process,service,total_all,by_layer,by_system,filter}`。服务行带 `svc_id/name/svc_type/svc_type_label/endpoint/source/used_by/status/note`。支持 `?scope=scene|platform&system=sys0&q=...`。
- 页面支持搜索、三层视图、System/scope 视图、折叠展开、复制 JSON、导出 JSON；内嵌数据用 `__DATA__` 占位 + `.replace()`，JSON 中 `</` 转成 `<\/`。
- 文档同步：`scene_marvin_900_feature_list.md` 写明三层定义和 SVC 服务表；`space_index_page.py` 入口描述写 `工艺 N + 功能 N + 服务 N = 总条数`。
- 验收：`py_compile` 模块和路由；`zmax-space-8888` 重启后用 `is-active` 轮询；`/space/features` 200（内嵌全量 JSON 约 300–400KB）、`/space/features.json` 200 且 summary 当前为 `process=1, total=103, platform=87, scene=16, service=14, total_all=118`（`by_layer` 为 `{第一层 工艺:1, 第二层 功能:103, 第三层 服务:14}`）；浏览器 console 验 `.cat` 3 个、`.subcat` 按当前分组渲染、点击 L3 header 后 `.cat.collapsed` 存在、`全部折叠` 后 collapsed 数等于当前可折叠分组数（用 DOM count 校验，不写死数字）、`全部展开` 后为 0。结构页验 `/space/structure` 200（约 24KB）、`/space/structure.html` 200、页面含 `FLOW-S900-01 7 盘自动循环`、`FN-SYS0-PERC-PAN-01`、`FN-SYS0-PERC-TRAY-01`、`FN-SYS0-PERC-TRAYSLOT-01`、`FN-SYS0-PERC-TABLE-01`、`FN-SYS0-EXEC-PLACE-01`、`FN-SYS2-INTERACT-HMI-01`、`SVC-ALG-CORRIDOR-01`、`SVC-DATA-DATASPACE-01`、`SVC-DATA-UPH-01`、`SVC-API-HMI-01`，且无“教师”“FLOW-S900-02”“SVC-ALG-ORCH-01”“SVC-EXEC-”服务行；结构页条数为 工艺 1 / 功能 16 / 服务 14；用 browser_vision 看三层卡片无重叠。

## 服务层审计：以场景页真实调用为准（当前已补齐）

- **先信页面真实调用，不信结构页旧主链**：用 `grep -oE "fetch\(['\"][^'\"]+|['\"]/space/[^'\"]+" tools/space_tray_scene_page.py | sort -u` 列出页面实际请求的 `/space/*`，再 `grep -n` 对齐按钮/函数。当前场景页真实算法服务已全部纳入结构页：
  - 安全通道/避障纠偏：`space_manifold_service.solve_corridor` → `/space/tray/scene/exec_corridor`、`exec_correct`（`🛡 安全通道`）→ `SVC-ALG-CORRIDOR-01`
  - 对象视觉：`/space/tray/scene/object_vision`（`🔍 对象识别`）→ `SVC-ALG-OBJECT-01`
  - INTACT + DiT：`/space/tray/scene/intact_action`（`🧠 INTACT 看场景驱动`）→ `SVC-POLICY-INTACT-01`
  - SmolVLA：`/space/tray/scene/smolvla_action`（`🤖 SmolVLA 看场景驱动`）→ `SVC-POLICY-SMOLVLA-01`
  - 自动调度：`/space/skill/orchestrate`（`自动调度`）→ 第二层功能 `FN-SYS1-PLAN-ORCH-01`（原 `SVC-ALG-ORCH-01` 已合并，不再列服务）
  - 学习/录制：`/space/tray/scene/student_learn` → `SVC-LEARN-STUDENT-01`，`/space/tray/scene/teacher_record` → `SVC-DATA-RECORD-01`
  - 执行动作：`/space/skill/exec` 是 `FN-SYS0-EXEC-PLACE/FLIP/CHANGE/TOOLCH-01` 的实现通道，不列成服务。
- 再补服务/功能时，按编号规则给 `SVC-<类型>-<对象>-<序号>` 和 `FN-<System>-<能力类>-<对象>-<序号>`，并同步 `used_by`、功能条目、结构页类目（`space_structure_page.py::fcat` 增加 `SAFE/POLICY/LEARN`）与文档；不要把“感知类”这种类目名当功能。
- 数据服务别漏“用户点名入口”：`/space/dataspace` 先用 `grep -RIn dataspace tools/space_server.py` + `curl /space/dataspace/topics.json` 证实，再登记 `SVC-DATA-DATASPACE-01`（只读单表总线，11 个 scene topic）；UPH/节拍先查 `/space/tray/scene/beat`、`beats_all`、`export.xlsx` 与 `space_tray_scene_uph.py`/页面 `TAKT` 真源，再登记 `SVC-DATA-UPH-01`；只写页面上真实存在的东西，不能凭印象加服务。
- 完备性审计输出三态：`已实现真实后端调用` / `本地 JS 仿真（无后端服务）` / `几何/状态真源读取（非视觉模型）`；手动点动/轨迹航点/引力坑显示/截图录制/视角切换属调试/UI，不列生产三层功能；审计是静态按钮+接口对照时要明说，未做全按钮逐一点击验收不得声称已运行验收。
- `SVC-ALG-EXEC-01` 与 `SVC-API-THREE-01` 都指向 `/space/plan/ik/scene900/*`：前者是执行算法/仿真边界，后者只是 three.js 页面接口；YOLO 只保留 `SVC-ALG-YOLO-01`，不要再恢复 `SVC-API-YOLO-01` 这个重复接口条目。

## 功能清单全集在哪里看
- 桌面控制台左侧 `📋 功能清单`（或 `Z-MAX 平台/System 2/System 1/System 0` 卡）。
- 只读工程库服务 `http://127.0.0.1:8798/functions`、`/summary`、`/systems`。
- SQLite：`data/database/zmax/zmax_engineering.db` 的 `functions` 表。
- 8888：`/space/features`（页面）与 `/space/features.json`（合并平台 + 场景清单）。

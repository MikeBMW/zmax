---
name: zmax-space-feature-registry
description: Use when 改 /space 功能清单·只读页·场景功能审计或接感知执行.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [zmax, space, feature-list, service-registry, perception, orchestration]
    related_skills: [zmax-scene-marvin-900-system, zmax-tray-scene-simulation, zmax-service-architecture]
---

# Z-MAX /space 三层功能清单与场景感知/执行服务

## When to Use
- 要增删/重命名 `http://127.0.0.1:8888/space/structure` 或 `/space/features` 里的功能、服务、类别。
- 要把页面动作（上料/翻转/换盘/换夹）封装成后端服务，或接进 `FN-SYS1-PLAN-ORCH-01` 调度。
- 要给场景页加真实视觉对象识别（桌子/翻转电机/治具），或核对“真服务/真视觉”口径。
- 要在 8888 `/space` 下新增/修改只读清单页（如 `/space/label`），或按场景页实际控件审计功能清单完备性。
- 用户问「`/space/structure/tray` 的服务都完备吧 / 映射到状态空间和摆盘场景」时，做服务清单 ↔ 状态空间挂载/hook ↔ 场景页 `/space` 入口的双向审计并补齐。

## 三层模型与真源
- 第一层工艺：`FLOW-S900-*`；第二层功能：平台 DB 87 条 + 场景功能 md；第三层服务：`SERVICES` 常量。
- 场景功能 md：`docs/3-天玑-能力功能/scene_marvin_900_feature_list.md` §2；`tools/space_feature_service.py::_load_scene_md()` 只认以 `| FN-SYS` 开头且 ≥7 列的表格行：`ID | 名称 | System | 输入 | 输出 | 判据 | 状态`。
- 服务真源：`tools/space_feature_service.py::SERVICES`，必须有 `svc_id/name/svc_type/svc_type_label/endpoint/source/used_by/status/note`。
- `/space/structure`：`tools/space_structure_page.py::structure_payload()` 只放 scene funcs + 全部 services；`fcat()` 按 `fn_id` 子串分组。
- `/space/features` 页面自己渲染全量 platform+scene+services；其 `SVC_CATS/ALL_KEYS/svcRows()` 没覆盖的类型会不显示。
- `/space/structure/tray` 与 `/space/structure` 共用 `structure_html(structure_payload())`，tray 只换标题/面包屑；`/space/structure/tray.json` 与 `/space/state-space/mount_catalog.json` 同源：后者 `_mount_catalog()` 调 `structure_payload()`，缓存 `_CATALOG_TTL=5s`；当前 1 flow + 28 scene functions + 20 services = 49 key 应逐条一致（10 labels / 16 function_labels）。每次增删服务都要重算 key 数，不要沿用旧 45/46；`zmax_data/state_space_node_mounts.json` 只引用 key，改描述/名称不改 ID 时不需要重新挂载，但**新增服务必须同时进 `SERVICES` 并挂到至少一个节点**。
- 场景页 `/space/tray/scene_marvin_900_state` 的几何独立于结构清单：读 `/space/tray/scene_marvin/scene.json`（`scene_payload(single_tray=True, marvin_robot=True)`），不要拿结构页条目去推断场景物体。
- “状态空间跟场景同步”只指三件事：挂载目录来自 structure_payload、runtime/`_vision_map` 与场景页共用同一份 scene_payload、场景页每拍 `yolo_vision` 经 `VEH.5.501→VEH.5.252` 写总线；画布节点图本身是静态 93 节点/255 连线，不会随场景自动重画。

## 编号与分层规则
- 功能：`FN-<System>-<能力类>-<对象>-<序号>`；能力类缩写 `PERC/PLAN/EXEC/SAFE/INTERACT`；对象段用具体物体 `PAN/TRAY/TRAYSLOT/SRC/TABLE/FLIP/TOOLCH/TASK/MOTION/ORCH/CORRIDOR/HMI/GRASP/FINEPOS/FINEORI/DUALARM/MULTI/MES`。
- 服务：`SVC-<类型>-<对象>-<序号>`；类型：`ALG/POLICY/LEARN/DATA/API`（没有 `EXEC` 服务类型）。
- 策略/学习归第三层：`SVC-POLICY-*` / `SVC-LEARN-*`，第二层不出现 policy/learn 功能。
- **执行动作是第二层执行类功能，不是第三层服务**：上料/上料翻面、翻转、换盘、换夹分别是 `FN-SYS0-EXEC-PLACE-01`、`FN-SYS0-EXEC-FLIP-01`、`FN-SYS0-EXEC-CHANGE-01`、`FN-SYS0-EXEC-TOOLCH-01`；满载物流/满 tray 换盘也归第二层 `FN-SYS0-EXEC-CART-01` / `FN-SYS0-EXEC-TRAYSWAP-01`。真实后端入口 `/space/skill/exec` 只是这些功能的实现通道，不要在 `SERVICES` 里列 `SVC-EXEC-*`。`FN-SYS1-PLAN-ORCH-01` 编排这些执行功能。
- **第三层不得出现 `exec` / “执行服务”类**：所有执行类进第二层；`/space/features` 的 `SVC_CATS`/`ALL_KEYS`、`/space/structure` 的 `types`/step3/ lhead 标题都不能有 `exec`。若用户质疑“怎么又多出来执行服务”，直接删 `SVC-EXEC-*`、恢复第二层 `FN-SYS0-EXEC-*` 并在同一轮同步页面分组与计数。
- **复用或重命名已有 ID 先全仓替换再插入**：先把旧 ID 在 md §2/§2.1/flow 行、服务 `used_by`（md 与 `SERVICES` 两处）全部 grep 替换（如旧 `TRAY-01` → `TRAYSLOT-01`），再插入新 `TRAY-01` 行；顺序反了会把刚加的新行也替掉。
- 容器识别与槽位占用分开编号：容器 `FN-SYS0-PERC-PAN-01`（源方盘识别，当前灰桌两盘 `GR_tab0/GR_tab1`）、`FN-SYS0-PERC-TRAY-01`（Tray盘识别，当前单 tray `R_tray1`）；槽位占用 `FN-SYS0-PERC-TRAYSLOT-01`；`SRC-01` 是组合源件检测；不要把 `TRAY` 同时用于容器和槽位，否则增量编号冲突。当前这四项都由 `ringF/ringB` 单类 `module` YOLO3D 按已知槽位归槽实现，不是旧黄桌 2×6 经典 CV。
- 自动调度/技能编排与 `FN-SYS1-PLAN-ORCH-01` 是同一功能：功能层只保留一个条目；当前 live 为覆盖状态空间 `VEH.5.522 → /space/skill/orchestrate` hook 而列了在役服务 `SVC-ALG-ORCH-01`（名称「总调度 Orchestrator 工序编排服务」）。若用户要求去重，再把服务并回第二层功能说明，同步删 mounts/SERVICES/计数；不要同时保留两个同名“功能+服务”却不说明同源。
- 交互类：`FN-SYS2-INTERACT-HMI-01`（HMI `/space/tray/hmi`）+ 第三层 `SVC-API-HMI-01`；第二层类目新增时同步 `fcat()`、CSS 徽章（如 `.b-interact`）和 `order` 数组。
- 真实服务口径：页面按钮本地 JS 仿真不算第三层服务；执行动作归第二层功能，经 `/space/skill/exec` 或 `/space/skill/orchestrate` 下发并回读结果。当前 state 页场景几何真源写 `/space/tray/scene_marvin/scene.json`（`scene_marvin_900_state`，`single_tray=True, marvin_robot=True`），旧 `/space/tray/scene/scene.json` 仅兼容；不要写不存在的 `/space/tray/scene_marvin_900/scene.json` 目录。
- **md 表格单元格不能出现裸 `|`**：功能行的输入/输出/判据列写 `action:'load_red' / 'load_green'`，不要写 `action:'load_red|load_green'`；`_load_scene_md()` 按 `|` 切列，会错位导致字段截断/状态显示成半句。
- 🔴 **md §4 服务表只是文档，不是服务真源**：`_load_scene_md()` 只解析 `| FN-SYS` 与 `| FLOW-S900` 行，不解析 `| SVC-` 行；改服务名/`used_by`/endpoint/status 必须改 `tools/space_feature_service.py::SERVICES`（md §4 同步改只防文档不一致）。live 8888 的 `SERVICES` 是启动时模块常量，改文件后仍显示旧服务行/旧 `scene_id` 是进程未重载，不是 md 解析错。

## 改清单的固定顺序
1. 改 md §2（新增/改名/删行）+ `SERVICES` 常量；合并重复项时先决定保留第二层还是第三层，只留一处。
2. 同步 `space_structure_page.py` 的 `fcat()`/徽章/`order`/第三层类型顺序；如新增服务类型，同步 `/space/features` 的 `SVC_CATS` 与 `svcRows()` badge。
3. 重算并在 `space_index_page.py` 更新列表文案：`total_all = platform + scene + flows + services`；不要沿用旧数字。新增页面时 `space_index_page.py::ITEMS` 也加一行（否则首页 `/space` 看不到入口），但不改变三层计数。
4. `cd /home/ubuntu/zmax/tools && ../gui-venv311/bin/python -m py_compile ...` 全改过的 py。
5. 生效口径：**用户未点名时不要自行重启 8888**。改 md 的函数行会被 `_load_scene_md()` 每次请求重新读取，结构/挂载目录的函数描述会立即更新（catalog TTL 5s）；但 `SERVICES` 常量、`space_structure_page.py` 的 `scene_id`/文案等模块级常量仍是旧进程内存，必须等用户 F5 调试或点名重启后才变。先离线用 `gui-venv311/bin/python` 新导入核对，再 curl live 并明确告知哪些项待重载。
6. `curl /space/features.json` 读回 `summary` 与 services 列表；浏览器打开 `/space/structure` 核对分组条数、新卡片和旧条目消失。
7. 同时 curl `/space/structure/tray.json` 与 `/space/state-space/mount_catalog.json`，按 key 比对 49 条是否完全一致（1 flow + 28 功能 + 20 服务；structure 的 flow 取 `flow_id` 拼 `flow:...`）、labels 是否 10 条；若函数描述已变而服务行/scene_id 未变，说明是 8888 旧进程，不要报成“全部已生效”。

## 场景变更 → 功能清单同步（先认场景真源）
1. 先读当前场景真源：`gui-venv311/bin/python` 调 `space_tray_scene_page.scene_payload(single_tray=True, marvin_robot=True)`，或 curl `/space/tray/scene_marvin/scene.json`；核对 `tray.single/pos_mm`、`pan.stack_pos` 中 `on==='table_gray'` 的源盘位（`GR_tab0/GR_tab1`）、黄桌是否还有 `on==='table'` 盘、YOLO 相机是否为 `ringF/ringB`。当前 state 场景 = 单 tray `R_tray1` + 后灰桌两源盘、黄桌无方盘。
2. 用 grep 扫旧口径：`黄桌.*方盘|R_tab1|L_tab1|G_tab0|class_id=0|topall.*方盘|pans\[\].*trays\[\]`（同时覆盖 `docs/3-天玑-能力功能/scene_marvin_900_feature_list.md` 与 `tools/space_feature_service.py`）。逐处改 md §1 对象表、§2 功能行（输入/输出/判据/状态）、§2.1 依赖表、§4 服务表 + `SERVICES` 常量的 `used_by/name/status/source/endpoint`；只改语义时保持 FN/SVC ID 不变，状态空间挂载（按 key）无需重建。
3. 同步 `scene_id`：`space_feature_service._load_scene_md()` 的 `scene_id`、`space_structure_page.structure_payload()` 的 `scene_id`、页面标题/`fcat` 标签一起改成当前真源 `scene_marvin_900_state`；只改 md 文件不会改 `scene_id`。
4. 服务口径同步：`SVC-ALG-YOLO-01` 的 `used_by` 含 PAN/TRAY/SRC/TRAYSLOT；`SVC-ALG-OBJECT-01` 只保留 TABLE/FLIP/TOOLCH 并删掉“方盘/Tray盘”描述；`SVC-DATA-SCENE-01` endpoint 写 `/space/tray/scene_marvin/scene.json`。
5. 验证：离线 `structure_payload()` + `_mount_catalog(force=True)` 检查 49 条 key 完全一致、labels 10、function_labels 16；再等 >5s 后 curl live 两端点对比。若 live 服务行/scene_id 仍是旧值，明确报告“md 函数行已生效，模块常量待重载 8888”，不要把旧值说成新口径。

## 三页一致性复核（/space/state-space ↔ /space/structure/tray ↔ /space/tray/scene_marvin_900_state）
用户要求“再次检查功能/工作流/场景数据一致”时，先只读核对再改源文件：
1. 读两个清单 JSON：`/space/structure/tray.json` 与 `/space/state-space/mount_catalog.json`；key 统一用 `flow:<flow_id>`、`function:<fn_id>`、`service:<svc_id>`（structure 的 `flows` 没有 `key`，必须取 `flow_id`）。当前应 49=1+28+20 完全一致；`/space/label.json.count=10`，`function_labels=16`；`scene_id=scene_marvin_900_state`。
2. 读场景真源 `/space/tray/scene_marvin/scene.json`：`tray.single===true`、`tray.pos_mm=[[530,250,5]]`（R_tray1）；`pan.stack_pos` 中 `on==='table_gray'` 2 个（GR_tab0/GR_tab1）、`on==='table'` 为空；清单/场景页不得再写旧黄桌双盘或 L_tab1。场景页模板初始 `<title>/<h1>` 不能硬编码「双 tray 盘场景」（同一模板服务单/双 tray 与 `*_state` 路由），用中性「工位场景（双箱体对向）」，由加载后 JS 按 URL 设最终标题；`bObjVis` tooltip 也不能保留旧 `方盘 L_tab1/R_tab1`。
3. 枚举实际按钮/title 并对照：页面控件口径是 `教师` / `🤖 SmolVLA 学习` / `🧠 INTACT 学习` / `7盘摆盘` / `融合 7 盘`；旧 `看场景驱动`、`示教`、`学生按钮`、`SVC-LEARN-STUDENT-01=页面学生按钮` 是过期口径。同步改三处：md §2（`_load_scene_md()` 每请求重读，函数行立即可见）、`tools/space_feature_service.py::SERVICES`（启动时模块常量）、场景模板常量（`SCENE_HTML` import 期缓存）；节点描述如 `src/lerobot/middleware/nodes/n_intact.py` 同样需 8888 重载。
4. 状态空间侧同步：新增/改服务语义时改 `state_space_hooks.json`（如 `VEH.5.437.frenet_endpoint`）、`n_intact.py` 的 `PARAMS['desc']`、必要时 `space_server.py` 的 `/space/model/api/intact/chain/*` 允许列表；几何端点还要进 `space_manifold_service.dispatch`。
5. 生效判据：离线 `py_compile` + `space_structure_page.structure_payload()` 检查无旧词；live `curl` 仍见旧词说明是 8888 旧进程，不是文件没改。**正常 7 盘 runtime 运行中（`GET /space/state-space/runtime/status` 的 `job.running=true`）禁止重启 8888**；先保证 7 盘完成/停止，再明确报告“源文件已一致、待 8888 重载生效”，不要把旧 live 说成已生效。
6. 场景页删按钮（对象识别/上车/换车/下车/上料翻面等）：删 `<button ... id="...">` 只是第一步；页面 JS 里所有 `document.getElementById('id').onclick=...` 必须同步删除或改成 `{ const _b=...; if(_b) ... }`，否则加载即抛 TypeError，后续场景初始化和心跳全停。删完 `py_compile`，离线取 `space_tray_scene_page.SCENE_HTML` 确认 id/文案不存在，把全部 `<script>` 写到临时文件跑 `node --check`；底层 nav/教师/API 保留，不要顺手删功能清单的 FN/SVC。7 盘运行时 live 仍显示旧按钮是旧进程，明确报告待 8888 重载。

## 训练/采集与 7 盘生产隔离
- 7 盘 runtime `running=true` 时不要并行启动 autolearn 控制器、headless 场景页、代理或 PPT watcher：它们会抢 8888 场景页执行器，导致 `vision failed: scene busy: 动作进行中`、runtime job 退出。
- 页面不动先读 `GET /space/state-space/runtime/status` 的 `job.error`；确认是并行抢占后，停掉控制器/headless Chromium/代理/watcher 并 `pgrep` 确认无残留，再 `POST /space/state-space/runtime/flow`（`{fusion:true,fusion_mode:"rule",max_trays:7,...}`）重启，确认 `running=true` 且 `phase/steps` 继续推进；训练等 7 盘空闲再跑。

## 服务完备性审计与状态空间主功能/挂载映射
- **双向审计，不能只看 `SERVICES` 条数**：A) `SERVICES` 的每个 `service:<id>` 至少在 `state_space_node_mounts.json` 挂一个节点，mounts 里不能有未进 `SERVICES` 的 key；B) `state_space_hooks.json` 每个 enabled service hook 的路径要在某条服务 `endpoint` 里出现；C) `space_tray_scene_page.py` 实际 fetch 的 `/space/...` 路径要在服务表里有对应；D) 每条服务 `used_by` 必须含场景功能 `FN-...` 或 `FLOW-S900-01`，否则结构页卡片没有「被使用」映射。直接跑 `scripts/audit_service_mounts.py`（不通过退出码非 0）并 live 回读 `/space/structure/tray.json.summary`、`/space/state-space/nodes.json`。常见漏项：自动翻转 `/space/skill/flip`（268）、总调度 `/space/skill/orchestrate`（522）、融合 7 盘 `/space/state-space/runtime/*`+`/fusion_log`（522）、统一执行器 `/space/skill/exec`（271）、INTACT chain `/space/model/api/intact/chain/*`（347/427/348/436/437/438）、`/space/model/yolo`（252）、场景页 `/space/tray/scene`（501）。
- **“主功能”与“挂载”不是同一层**：节点主功能 = flow JSON 节点 `name/desc/params` + `state_space_hooks.json` 的 hook（`service/method/body`）；挂载 = `state_space_node_mounts.json` 列表里的 `service:<svc_id>`（默认表在 `space_state_space_mount_tray.py`）。改主功能要同时改 flow 节点与 hook，并把旧功能专属 params 清掉；挂载要同步真实 JSON 与默认表，主服务插到列表首位。POST service hook 必须在 hook 写 `method:"POST"` 与 `body`（`MB.call_hook` 只把上游放 `_bus_upstream`，不会展开成 payload 字段）。
- **当前映射口径**：`VEH.5.267` 主功能 = 动作序列规划（hook `POST /space/plan/task_plan` body `mode=action_seq`，服务 `SVC-ALG-ACTION-01`）；`VEH.5.261` 挂载轨迹规划服务 `SVC-ALG-PLAN-01`（`/space/plan/task_ik` `mode=arm_batch|arm_traj`）。只改 flow/hook/mounts 是展示与节点主功能映射，不会自动把 `space_state_space_service.RUN_NODES['ik']`/`_run_load` 旧 `task_ik` 宏改成 action_seq；要改运行链另做并回归。
- **几何库与策略微调解耦（Bishop/Frenet）**：`src/lerobot/manifold/corridor_frenet.py` 是共享几何库，不放进 `VEH.5.437` 训练节点；L4 几何端点挂 `VEH.5.435` 流形/安全通道服务：`POST /space/manifold/api/v1/manifold/frenet/project`（body `corridor_id|waypoints` + `pos/rpy` 或 `R` → `s,d_T,d_N,d_B,omega,p_ref,R_ref`）与 `.../frenet/to_pose`（反向）。`VEH.5.437` 的 `SVC-POLICY-INTACT-01` 保留 `/space/model/api/intact/chain/lora`，另加 `/space/model/api/intact/chain/frenet`（`action=status|train`；`train` 用 `subprocess.Popen(tools/run_frenet.sh, start_new_session=True)` 后台跑并写 pid/log，立即返回；禁止在 8888 handler 里同步跑 86s 训练）。`space_server.py` chain 代理白名单、`state_space_hooks.json` 的 `frenet_endpoint`、`n_intact.py` 的 `PARAMS['desc']` 三处同步；不新开端口。Bishop 平行输运按 `T[i-1]→T[i]` 最小旋转上一法向后正交化，不要只做投影；验证正交误差≈0、法向扭转小、`project→to_pose` 往返一致。
- 🔴 **安全通道服务只挂 `VEH.5.435`（流形引擎）**: `SVC-ALG-CORRIDOR-01`（安全通道 / 流形势场算法服务，endpoint `/space/manifold`）按用户口径只在 `zmax_data/state_space_node_mounts.json` 的 `VEH.5.435` 挂一次；不要把同一 `service:SVC-ALG-CORRIDOR-01` 复制挂到 5.261/5.424/5.422/5.440/5.264 等其他节点。`function:FN-SYS0-SAFE-CORRIDOR-01` 与 service 是两层，用户只说“只要挂载 VEH.5.435 服务”时只删多余 service 挂载、不要擅自删各节点 function（除非用户明确）。改 mounts 文件后 `/space/state-space/nodes.json` 的 `nodes[].mounts` 直接反映、无需重启 8888；验收逐节点回读并确认全量 mounts 中该 service 只出现一次。完整映射、字段与验证命令见 `references/state-space-service-mapping.md`。

## 场景功能完备性审计（页面控件 → 第二层功能/第三层服务）
1. 先枚举页面真实控件：`grep -o '<button[^>]*>[^<]*</button>' tools/space_tray_scene_page.py | sed 's/<[^>]*>//g'`，再补 grep 内部按钮/JS handler（`上车|换车|下车|录制|导出视频|上报画面|教师|SmolVLA 学习|INTACT 学习|引力坑|保存默认` 等）。旧「学生」「示教」「看场景驱动」口径已下线：场景页现为 `教师` / `🤖 SmolVLA 学习` / `🧠 INTACT 学习`，`#bStudent` DOM 已删除；md/SERVICES/tooltip 里残留这些词就是不一致，按新口径清理。
2. 逐个映射，不只验证已有 md 行；常见漏项：满 tray 自动换盘 `EXEC-TRAYSWAP-01`、物流 4/5/6 `EXEC-CART-01`、引力坑 `PLAN-FIELD-01`、视图/手动调试 `INTERACT-VIEW-01`、录制/截图/导出/上报 `INTERACT-REC-01`、教师/在线学习控制 `INTERACT-LEARN-01`；策略按钮（SmolVLA/INTACT）归 `SVC-POLICY-*` 并 `used_by` 到 `EXEC-MOTION-01`，不新造第二层 policy 功能。
3. 漏项补到第二层 md §2 + 依赖表，更新受影响服务的 `used_by`（md 与 `SERVICES` 同步），再按固定顺序做计数与回读。回答“完备么”时先给出“之前不完备/现已按页面控件补齐”，列新增条目与结果计数。

## 新增 /space 只读清单页（Label 清单类）
1. 建 `tools/space_<name>_page.py`：`DATA` 列表（每条 `id/name/desc`）+ `payload()`（含 `ok/count/groups/items/links/generated_at`）+ `page_html()` + `page_json()`；数据原文入表，不改用户给的大小写/描述（例 `sOBJ-02-04` 不是 `SOBJ`）。
2. 在 `space_server.py` 的 features 路由后加 HTML 与 `.json` 两条 `if p in (...)` 路由；别名给出 `/<name>.html`、复数形式；一律并入 8888 `/space`，禁止新端口。
3. 在 `space_index_page.py::ITEMS` 增加入口（key/名称/条数或关键尺寸/说明/时间）。
4. 页面按现有 space 页面极简深色风格：`#0d1117` 背景、搜索框、按前缀筛选 chips（全部 + 各组计数）、每条 `📋 复制`、`复制全部`、`JSON` 链接、移动端自适应；只读清单不放假按钮/假动作。
5. 编译（`space_<name>_page.py space_server.py space_index_page.py`）→ `systemctl restart --no-block zmax-space-8888` → `curl /space/<name>` 200、`/space/<name>.json` 核对 `count/items/groups`；浏览器 `browser_console` 检查 `document.querySelectorAll('.item').length` 与 `.chip` 数量。

## 场景对象视觉感知（类级要点）
- `POST /space/tray/scene/object_vision`，实现 `tools/scene_object_perception.py`；输入 `{img|image|frame:dataURL/base64}`；输出 `tables[] / flip_motors[] / toolchangers[] / pans[] / trays[] / counts / stats / image_size`。
- 页面 `space_tray_scene_page.py` 的 `_VCAM` 加 `topall`；`camPresetPose('topall')` 用 `position(250,250,3000), up(0,1,0), lookAt(250,250,0), fov=45`；按钮 `bObjVis` 调 `viewFrame('topall',800,450)` 再 POST。
- 完整坑与参数见 `references/object-vision-and-exec-ops.md`：**黑底渲染要把 topall 临时清屏成浅色、输入先归一化到高 1062、桌面要多块米色合并、暗背景去边框连通、治具聚类 gap=30**。
- **当前场景对象口径（不是旧黄桌）**：`scene_marvin_900_state` 前黄桌只放单 tray `R_tray1`，后灰桌只留 `GR_tab0/GR_tab1` 两源盘，黄桌方盘已删；旧 `object_vision` 的 `pans[]/trays[]`（黄桌 2×6 方盘 / 大黄 tray）不再作为当前功能真源。`FN-SYS0-PERC-PAN-01/TRAY-01/SRC-01/TRAYSLOT-01` 已改为 `POST /space/tray/scene/yolo_vision` 单类 `module` YOLO3D 归槽：PAN/TRAY 用 `ringB`/`ringF` 固定槽位几何，SRC/TRAYSLOT 用检测框中心 ±14mm（z 容差 pan ±8 / tray ±7）；`object_vision` 只保留 TABLE/FLIP/TOOLCH。验收当前场景看 `yolo_last` 与 `mount_catalog` 功能描述，不要用 object_vision 的旧 pans/trays 数量当场景真值。

## Label 清单与第二层功能卡片 label 绑定
- Label 真源：`tools/space_label_page.py::LABELS`（10 条，分组 `sOBJ/MANI/COM/SAF`）；页面 `/space/label`、JSON `/space/label.json`。
- `/space/structure` 第二层卡片的添加入口：`funcCard()` 用 `<div class="cardtop"><div class="cid">…</div>labelSelect(f)</div>`，`.lblsel` 固定在 78px 宽、靠卡片右上角与编号同行，不单独占一行；按钮文案用 `＋ label`。
- 绑定关系落盘 `zmax_data/space_function_labels.json`（`{assignments:{fn_id:[label_id...]}}`）；`structure_payload()` 注入 `labels` 与 `function_labels`；`POST /space/structure/labels {fn_id,label_id,op:'add'|'remove'}` 返回 `assignments` 后前端立刻 `render()`，`GET /space/structure/labels` 回读；`render()` 末尾必须调用 `bindLabelEvents()`，已绑定选项在下拉里 disabled。
- **添加后必须立即显示 label 本身**：`labelChips(f)` 紧跟 `.cardtop`，整块 `.lblchips` 用青色底/边框 + 左侧 4px 竖线（`#0c2a30` / `#56d4dd`），主文字 `ID · 名称` 用 15px 加粗（ID 白色 `#ffffff`），定义 `.lbldesc` 用 13px；每条右侧是「移除」按钮。不要只显示小号 ID 或只落盘不回显。
- 用户明确要求：`label` 字体要大、明显突出；下拉框放卡片右上角，不要占用整行空间；卡片里不要显示“已添加 label”这类标题文字，只显示 label 内容。
- **Label 必须自动保存，刷新不丢**：每次 add/remove 立即 POST，前端乐观更新并 `render()`；顶栏放 `#autosave` 状态（`✓ 自动保存` / `自动保存中…` / `✓ 已自动保存` / `自动保存失败`），成功后同步 `localStorage` 键 `zmax_structure_labels_v1`；仅在服务端 `assignments` 为空时从本机恢复草稿。`_lblBusy` 串行化写入，失败要回滚上一份 `DATA.function_labels`。
- **绑定自动保存的验收方式**：先备份/快照当前 `assignments`，在页面给一个未绑定功能加临时 label → 查 `GET /space/structure/labels` 确认落盘 → 刷新页面确认 label 仍显示 → 移除临时 label → 对比恢复后的 `assignments` 与快照一致；不要为了测试整表覆盖用户已设置的绑定。
- **Label 与第二层功能必须语义对应**：label 是能力级标签，若没有对应功能，补/改第二层功能条目（名称带 label 语义 + 状态写真实实现边界），不要把 label 硬塞到不相关功能。完整对应表与判定口径见 `references/label-mapping-and-autosave.md`；三条硬规则：每个 label 至少绑定一个功能、同 label 可绑多个功能、未实现/部分实现必须在状态里明说。
- **功能 → 服务映射要按页面真实调用链审计**：场景页按钮可能经 JS 调另一个真实接口而不是本地动作；例如 CART 的 `4 上车 / 5 换车 / 6 下车` 走 `navServiceCall → /space/nav`，应列 `SVC-API-NAV-01` 并 `used_by` 到 CART/MULTI；`FINEPOS/FINEORI` 实际走 `/space/skill/precision`，应列 `SVC-ALG-PRECISION-01` 并 `used_by` 到这两条。新增真实服务后同步 `SERVICES`、md §4、受影响功能依赖表、`space_index_page.py` 计数并 probe 端点。

## 执行服务接线（类级要点）
- 统一入口 `POST /space/skill/exec {op:'action', action:'load_red|load_green|flip|handover|toolchange', theta?, sides?, target_type?, limit?, wait:true}`；`space_exec_service.py` 提交 scene cmd，由场景页 `_execSceneCmd` 消费。
- 调度 `POST /space/skill/orchestrate` 支持 `flip/handover/toolchange`，参数 `theta/sides/target_type` 经 `orchestrate_api → _run_task(params) → exec body` 透传；stage 结果白名单要包含 `theta/units/skipped/detail/state`。
- **flip 别名冲突**：`space_exec_service.py` 和 `space_orchestrator_service.py` 的 `load_green` 别名里不能留 `"flip"`，否则 flip 会被路由成上料翻面。
- 页面动作返回合同：`flip` 返回 `{theta, units}`；`handover` 必须 return `{ok, skipped, moved_empty, moved_full, note}`（空盘不存在时 skipped:true，不能 undefined）；`toolchange` 目标与当前工具相同直接返回当前类型。
- 执行服务默认都是场景仿真：响应 `real_send:false`；真机 `real_motion:true` 仍须 403。测试前页面须开在 `/space/tray/scene_marvin_900` 并轮询 cmd。

## 验收
- 当前场景验收：`/space/tray/scene_marvin/scene.json` 的 `stack_pos` 中 `on==='table'` 为空、灰桌仅 `GR_tab0/GR_tab1`、tray 仅 `R_tray1`；`/space/tray/scene/yolo_vision` 两路 `ringF/ringB` 的单类 `module` 归槽 `nUnmapped=0`。`object_vision` 旧 pans/trays 黄桌数字已不代表当前场景；仅兼容旧接口时验 `tables=2, flip_motors=2, toolchangers=2`，`bays` 仍是竖向三等分估算。
- 执行回读：`flip theta=90` 返回 `units[{id:'flipN',theta:90},...]`；`orchestrate {task:'flip',theta:0}` 回 0；`handover` 无空盘 skipped；`toolchange` 同工具 no-op；全部 `real_send:false`。执行动作按第二层 `FN-SYS0-EXEC-*` 验，不在服务表找 `SVC-EXEC-*`。

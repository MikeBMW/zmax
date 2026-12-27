# 服务清单 ↔ 状态空间主功能/挂载 ↔ 摆盘场景映射

## 三处真源
- 服务条目：`tools/space_feature_service.py :: SERVICES`（不是 md §4；md §4 只同步文档）。
- 状态空间挂载：`zmax_data/state_space_node_mounts.json` + 默认表 `tools/space_state_space_mount_tray.py :: MOUNT_TRAY`；目录 key 来自 `structure_payload()`（`space:<svc_id>` / `function:<fn_id>` / `flow:<flow_id>`）。
- 状态空间节点主功能：
  - 节点名称/描述/params：`data/database/zmax/sources/canvas/state_space_obs.json`（`flows/state_space_obs.json` 是它的软链）。
  - 节点主功能 hook：`zmax_data/state_space_hooks.json` 的 `nodes[<nid>]`（`state/kind/service/method/body/name/note/endpoint`）；由 `space_state_space_service.call_node_hook()` / `MB.call_hook()` 执行。
- 场景使用关系：`SERVICES[*].used_by` 必须包含场景功能 ID（`FN-SYS...`）或 `FLOW-S900-01`，结构页功能卡片的「调用服务」就从这里反查。

## 当前服务 → 节点/场景映射（20 条服务口径）
- `SVC-ALG-ACTION-01` 动作序列规划 → **VEH.5.267 主功能**（hook `POST /space/plan/task_plan` body `{mode:action_seq,...}`），`FN-SYS1-PLAN-TASK-01`/`FLOW-S900-01` 使用。
- `SVC-ALG-PLAN-01` 轨迹规划 → 挂载 **VEH.5.261**（`POST /space/plan/task_ik` `mode=arm_batch|arm_traj` + `/space/plan`）。
- `SVC-ALG-EXEC-01` 执行控制 → VEH.5.271（`/space/skill/exec` + 旧 `/space/plan/ik/scene900/*`）。
- `SVC-ALG-FLIP-01` 自动翻转 SK13 → VEH.5.268（`/space/skill/flip`）。
- `SVC-ALG-ORCH-01` 总调度 → VEH.5.522（`/space/skill/orchestrate`）。
- `SVC-ALG-FUSION-01` 融合 7 盘自动循环 → VEH.5.522（`/space/state-space/runtime/{flow,stop,trigger}` + `/fusion_log`，源 `space_scene_runtime.py`）。
- `SVC-POLICY-INTACT-01` → VEH.5.347/427/348/436/437/438 + 432（场景 `intact_action` + `/space/model/api/intact/chain/{encode,latent,intent,lora,manifold,flow,flow_goal,action,action_live}`）。
- `SVC-POLICY-SMOLVLA-01` → VEH.5.347/348（场景 `smolvla_action` + `/space/model/api/smolvla/*`）。
- `SVC-ALG-YOLO-01` → VEH.5.252（`/space/tray/scene/yolo_vision` + `/space/model/yolo`）。
- `SVC-API-THREE-01` → VEH.5.501/185/509/271/267（`/space/tray/scene` 页面 + `/space/plan/ik/scene900/*`）。
- 其余：`SVC-ALG-OBJECT-01`→252，`SVC-ALG-CORRIDOR-01`→261/264/422/424/435/440，`SVC-ALG-PRECISION-01`→270/271/267，`SVC-LEARN-STUDENT-01`→502/516/507/522，`SVC-DATA-SCENE-01`→252/261/267/185/501/509，`SVC-DATA-RECORD-01`→180/184/502/507/516/522，`SVC-DATA-DATASPACE-01`→257/501/507/522，`SVC-DATA-UPH-01`→180/184/504/507/522，`SVC-API-NAV-01`→422/522，`SVC-API-HMI-01`→185/509。

## 挂载/主功能改动顺序
1. 先改 `SERVICES`：新增服务必须有 `svc_id/name/svc_type/svc_type_label/endpoint/source/used_by/status/note`，`used_by` 至少带一个场景功能或 `FLOW-S900-01`；endpoint 写真实 `/space/...` 路由（POST/GET 或路径）。
2. 改节点主功能：在 flow JSON 找 `id==VEH...` 节点整块更新 `name/desc/params`（清掉原功能专属参数，别留矛盾的后端/源码字段），并改 `state_space_hooks.json` 对应 entry；要 POST 的服务 hook 必须写 `method:"POST"` 和 `body`（`call_hook` 会把上游内容放在 `_bus_upstream`，不会自动展开成 payload 字段）。
3. 改挂载：从旧节点 mounts 列表移除 key，往目标节点列表插入（主功能/主服务排首位）；同时更新 `zmax_data/state_space_node_mounts.json` 与 `space_state_space_mount_tray.py` 默认表。
4. 同步 `docs/3-天玑-能力功能/scene_marvin_900_feature_list.md` §4 文档行，但不要把 md 当服务真源。
5. 校验：`gui-venv311/bin/python`/`python3` 新进程 import `space_structure_page.structure_payload()` 看服务数/名称；直接调 `space_state_space_service.nodes.json` 等价 payload 看节点 `name/hook/mounts`；live 读 `/space/structure/tray.json` 与 `/space/state-space/nodes.json` 回读。

## 双向服务审计清单
- A. `SERVICES` → mounts：每个 `service:<id>` 至少挂一个节点；mounts 里不能有未进 `SERVICES` 的 service key。
- B. `state_space_hooks.json` enabled service hooks → `SERVICES.endpoint`：每个 hook 路径要能在某条服务 endpoint 找到（允许 `{a,b,c}` 简写匹配）；找不到就是结构页服务缺项。
- C. `space_tray_scene_page.py` 里实际 `fetch('/space/...')` 路径 → 服务 endpoint：页面用到的真实接口不能只在页面代码里、不在服务表。
- D. `SERVICES.used_by` → 场景功能/FLOW：每条服务至少有一个 `FN-...` 或 `FLOW-S900-01`，否则结构页卡片不显示被谁使用。
- E. 结果回读：`/space/structure/tray.json.summary.service` 与 `len(services)` 一致、`/space/state-space/nodes.json` 对应节点 mounts 含预期 key。

## 常见漏项（历史已补，审计时重新核对）
- 自动翻转 `/space/skill/flip`（268）、总调度 `/space/skill/orchestrate`（522）、融合 7 盘 runtime `/space/state-space/runtime/*` + `/fusion_log`（522）、统一执行器 `/space/skill/exec`（271）、INTACT chain `/space/model/api/intact/chain/*`（347/427/348/436/437/438）、`/space/model/yolo`（252）、场景页 `/space/tray/scene`（501）。
- `/space/structure/tray` 不是另一份 payload：`structure_html(subpath='tray')` 只替换标题/返回按钮，服务列表始终来自同一个 `structure_payload()`；改 `structure_payload()` 或 `SERVICES` 两页同时生效。
- 节点主功能只改 flow JSON/hook 不会自动把 `space_state_space_service.RUN_NODES['ik']`/`_run_load` 宏里的旧 `task_ik` 调用改成 action_seq；若还要改 `/space/state-space/run_hooked` 的真实执行链，单独做并回归，别把展示映射当执行链迁移。

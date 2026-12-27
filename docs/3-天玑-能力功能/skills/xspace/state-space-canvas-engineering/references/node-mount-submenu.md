# /space/state-space 节点挂载子菜单 (结构 → 节点映射)

目标：在右侧节点列表每个条目上提供子菜单，把 `/space/structure` 的工艺/功能/服务映射到该画布节点，刷新不丢，不改变 hook/画布 JSON。

## 后端

- 写 `tools/space_state_space_service.py`：
  - `MOUNT_PATH = zmax_data/state_space_node_mounts.json`；结构 `{"version":1,"nodes":{"VEH.5.501":["function:FN-…","service:SVC-…"]}}`；节点 key 前缀 `flow:` / `function:` / `service:`。
  - `_mount_catalog(force=False)` 调 `space_structure_page.structure_payload()`，取 `flows/functions/services/function_labels/labels`；5s 缓存；分组顺序：工艺 1、功能按 `-PERC-/-PLAN-/-EXEC-/-INTERACT-/-SAFE-`、服务按 svc_type_label（算法/策略/学习/数据/接口）。
  - `mounts_payload()` / `mount_node(node_id, key, op)`；op 支持 `toggle|add|remove`。节点不存在抛 KeyError（404），key 不存在抛 ValueError（400）。
  - `nodes_payload()` 给每个节点附 `mounts`（含 key/kind/id/name/labels/status）和 `mount_count`；`status_payload()` 的 endpoints 记录新接口。
  - `_ensure_mounts()`：只清理孤儿节点时标记 changed 并保存；给空节点补 `[]` 不触发写盘，`_save_mounts()` 过滤空列表（否则每次 nodes.json 都重写）。
  - GET：`/mount_catalog.json`、`/mounts.json`；POST：`/mount`、`/unmount`。

## 前端 (PAGE 里的 JS/CSS)

- 原生 `<select id="nodeSel" size="10">` 无法给条目加子菜单：换成 `#nodeList`，每行 `.nrow` = `.nmain`（选中节点）+ `.nsub`（显示 `挂载 N ▾`）；点 `.nsub` 在该行下展开 `.nsubwrap`。
- 全局 `CAT`/`CAT_BY`、`MENU_OPEN`、`MENU_FILTER`；`loadCatalog()` 与 `loadServices()` 并行，随后 `load()`。
- 子菜单：顶部 `.msearch` 筛选（ID/名称/label/状态/desc），按 `CAT.groups` 渲染 `.mgroup` + `.mitem`，勾选状态用 `☑/☐`；点条目调 `toggleMount(nid,key)`，POST `/space/state-space/mount`。
- 切换后必须整表 `renderList()`：挂载/取消会改变「已挂载置顶」顺序和行内摘要；只原地改 badge 会让节点留在原位、摘要过期。`MENU_OPEN`/`MENU_FILTER` 是全局状态，重绘后子菜单仍在；随后 `renderScene()` +（`SEL===nid` 时）`renderPanel()`，并用 `.nsubwrap.scrollIntoView({block:'nearest'})` 保持子菜单可见。
- 行内摘要 CSS：`.nmain` 是 `<button>`，继承 `white-space:nowrap` 会把摘要横向裁掉；显式 `.nmain{white-space:normal}`、`.nmountline{white-space:normal;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}`。完整 `ID 名称` 放 `title`，当前节点面板仍是全量 chips，不把截断摘要当唯一入口。
- 当前节点面板显示 `结构挂载 (N)` chips，`×` 移除（事件委托 `#nodeInfo`）；顶部 `#cMount` 汇总 `挂载 N · M节点`；画布节点 meta 追加 `· 挂载N`。
- 测试只清理自己加的测试项（`remove`）；绝不能把整个映射文件恢复为空或清掉用户已挂映射。

## 重启与验收

- `PAGE` 是 Python 常量，改页面后必须重启 `zmax-space-8888` 才生效：
  `cd tools && ../gui-venv311/bin/python -m py_compile space_state_space_service.py`，抽 `<script>` 跑 `node --check`，再 `sudo -n systemctl restart --no-block zmax-space-8888`。
- HTTP 验收：`GET /space/state-space` 200、`/mount_catalog.json` 45 条（1 工艺 + 28 功能 + 16 服务）、`POST /mount` add→GET `/mounts.json` 有值→reload 页面仍显示→`remove` 归零。
- 无效输入验证：不存在的 node 返回 404，不存在的 key 返回 400。

## 节点排序与已挂载可见性 (用户要求)
- 排序：已挂载节点（`mounts.length>0`）整体置顶，组内按节点编号末尾数字升序；未挂载组同样升序。`nodeCmp` 先比 `mounted?0:1`，再比 `nodeOrder(id)`（trailing digits），再 `localeCompare(id)`；搜索过滤后仍保持该顺序。
- 可见性：不能只在右侧显示 `挂载 N`——用户会找不到「谁挂在了什么功能」。每个 `.nrow` 的 `.nmain` 除 `ID · 名称` 外，第二行 `.nmountline` 必须显示已挂载功能名（`↳ 挂载: 名称 · 名称…`，最多两行），`title` 放完整 `ID 名称` 列表；画布 meta `· 挂载N` 仅作辅助。
- 搜索：`#q` 的匹配串包含 `nodeMountText(n)`（挂载项 ID/名称/label），输入已挂载功能名或 ID 能直接定位节点；placeholder 写「搜索节点 / 挂载功能 ID / 名称」。
- 验收：首屏已挂载节点的 `.nrow` 都排在最前且带 `.nmountline`；`#q` 输入某挂载功能名只剩对应节点；截图确认 `.nmain` 两行换行正常、无横向溢出，`.nsub` 不压字。
- 排序/摘要只作用于右侧列表，不改画布节点坐标/拓扑，也不改 mount 持久化数据。

## 摆盘子路径 `/space/structure/tray`
- `space_structure_page.structure_html(subpath='tray')`：替换标题为「摆盘结构 · 三层结构」、副标题点明 `scene_marvin_900`/7 盘自动循环，并把顶部「摆盘结构」按钮换成「← 结构总览」。
- `structure_payload()` 的 `links` 增加 `tray` / `tray_json` / `structure_json`。
- `space_server.py` GET 用精确路径匹配（避免前缀吞掉 `/space/structure/labels`）：页面 `/space/structure/tray`（别名 `/space/structure/pantray`、`/space/structure/scene_marvin_900`）；JSON `/space/structure/tray.json`（也兼容 `/space/structure.json`）。
- 摆盘结构页显示 `scene_marvin_900` 三层：工艺 1 / 功能 28 / 服务 16；`/space/structure` 顶部有入口按钮。

## 按描述挂载整张结构图
- 用 `tools/space_state_space_mount_tray.py` 维护映射：先加载 catalog 与现有 mounts，核对 missing keys / nodes / uncovered；只用 `op=add` 幂等补齐，保留用户已有挂载；`--dry-run` 输出将新增的边而不写服务。
- 覆盖检查必须 45/45（1 工艺 + 28 功能 + 16 服务），每个 key 可映射多个语义匹配节点；不要为了凑满把无关节点硬挂。
- 已知示例：`VEH.5.252` 用户已挂 7 个感知功能保留，可再挂 `SVC-ALG-YOLO-01`/`SVC-ALG-OBJECT-01` 两个服务；`FLOW-S900-01` → `VEH.5.522`/`VEH.5.507`；`SVC-API-NAV-01` → `VEH.5.422`；`SVC-DATA-UPH-01` → `VEH.5.504`。

## 合并节点功能到目标节点
- 先备份 `data/database/zmax/sources/canvas/state_space_obs.json` 与 `zmax_data/state_space_hooks.json` / `state_space_node_mounts.json`；改画布走 `PYTHONPATH=src ./gui-venv311/bin/python` 的 `flows.load_canvas(validate=False)` / `flows.save_canvas(...)`（自动同步工程库）。
- 拓扑重定向：遍历所有 links，把被合并端点 `f`/`t` 替换成目标节点；`f==t` 自环删除；同一 `(f,t)` 只保留一条——画布按节点对去重，重复跳过并把被丢连线的语义追加到保留连线的 `label`；目标节点端口用原源/目标端口（须在目标节点端口表内），新增下游连线逐条核对。不要为保留语义制造重复节点对。
- 功能元数据合并：把被删节点的 `role/api/src_engine/source/gate/note` 收进目标节点 `params.merged_from`，并在 `params.role/api` 追加合并说明；不要改目标节点 id/name（多处同步风险）。
- 同时写 `n['desc']` 和 `params['desc']`：节点 API 优先返回 `params.desc`，只改顶层 `desc` 会看到旧文案。
- 清理 `state_space_hooks.json` 与 `state_space_node_mounts.json` 中已删节点的孤儿条目（两者顶层都是 `nodes` 字典）；目标节点 hook/挂载保留，不要无脑清空文件。
- 验收：`/nodes.json` 不再含被删节点、无悬空连线；`active_flow.missing==0` 且 real_links 不变；BFS 仍能从源到全部 enabled 节点；报告节点数要区分 JSON 总条目（含 `type=row_bg` 装饰）与实际功能节点。

## 节点「主功能」与「挂载」分开改 (用户指定某节点主功能 / 某服务挂到另一节点)

- 术语口径: `主功能` = 节点自身 `name/desc/params` + `state_space_hooks.json` 的 hook（节点被点击/执行时调用的主服务）; `挂载` = `state_space_node_mounts.json` 里该节点的 `mounts` 列表（子菜单）。用户说「A 服务作为 VEH.x 的主功能」要同时改两边：节点名/描述/角色/源码指向 + hook 的 `service/method/body/note/name`；用户说「B 服务挂载到 VEH.y」只改 mounts，不要顺手改 y 的主 hook。
- 先把服务目录拆清: `tools/space_feature_service.py::SERVICES` 里一个 `svc_id` 代表一个可挂项；两个服务（如动作序列规划 vs 轨迹规划）必须拆成两个 `SVC-*` 条目，各写自己的 `endpoint/source/used_by/note`，并同步 `docs/3-天玑-能力功能/scene_marvin_900_feature_list.md` 服务表。不要只挂同一 `SVC-ALG-PLAN-01` 造成名称/接口含糊。
- 写节点映射的四个落点缺一不可:
  1. `data/database/zmax/sources/canvas/state_space_obs.json`（`flows/state_space_obs.json` 是它的软链，改目标实体文件；用 `json.load` → 只改目标节点 → `json.dumps(..., ensure_ascii=False, indent=1)` 保持原格式，避免整文件 diff）。
  2. `zmax_data/state_space_hooks.json`（顶层 `nodes[VEH.id]`；原文件 indent=1、无尾换行，先 roundtrip 对比格式再写，防止 2k 行无意义 diff；同时更新顶层 `updated_at`）。
  3. `zmax_data/state_space_node_mounts.json`（`nodes[VEH.id]` 数组；主功能服务放第一项，迁移服务从旧节点 `remove` 后加入新节点；更新 `updated_at`）。
  4. `tools/space_state_space_mount_tray.py::MOUNT_TRAY` 默认映射同步改，否则下次重置映射又回到旧挂法。
- 主功能 hook 用动作序列这类需要 payload 的服务时: `kind:'service'`, `service:'/space/plan/task_plan'`, `method:'POST'`, `body:{'mode':'action_seq','seq':'red_single','side':'R'}`（GET hook 无 payload 会返回 unknown seq；POST body 固定 mode/seq 至少返回 `ok:true` 空序列）；节点 `params` 更新 `main_function/service/endpoint/seqs/source/source_symbol/source_line`，删掉旧运动规划的 `backends/sdk_bridge/controller/parity/bridge_vff*` 等矛盾字段。
- 直接验证（不用等 8888）: 新进程 `PYTHONPATH=tools python3 -c` 调 `space_state_space_service.nodes_payload()` / `mounts_payload()` / `space_structure_page.structure_payload()`，确认节点 name、hook、mounts 第一项和 catalog 名称；`status_payload()` 的 `nodes_mounted/total` 应变化。
- 🔴 `space_feature_service.SERVICES` / `space_structure_page` 也是模块常量，运行中的 8888/VSCode debug 进程不重载；改完必须重启调试会话才看得到新服务条目，不要用运行中旧进程的 `/mount_catalog` 判改坏。状态空间旧 `_run_load` 宏里的 `task_plan/task_ik` 调用仍是历史执行链，未点要求不要顺带重写；只改结构/挂载/主功能别名。

## 场景挂载依赖审计 (scene_marvin_900)
- 「45/45 catalog key 都有挂载」只是必要条件，不够：还要按 `docs/3-天玑-能力功能/scene_marvin_900_feature_list.md` §2.1 节点映射与 §4 服务 `used_by` 做函数→服务依赖闭包，把支撑服务补挂到对应功能节点。
- 典型漏项：文档指定 `VEH.5.267` 承载 `EXEC-MOTION/FINEPOS/FINEORI` 并需要 `SVC-ALG-EXEC/PRECISION/API-THREE`；`SVC-DATA-SCENE-01` 应覆盖感知/规划/视图节点（如 252/261/267/509 等）；`SVC-DATA-UPH-01` 应覆盖 REC/FLOW 节点；`SVC-DATA-RECORD-01` 应覆盖 LEARN/FLOW 节点；`SVC-ALG-CORRIDOR-01` 应覆盖 SAFE/FIELD 节点；`SVC-API-NAV-01` 覆盖 MULTI 节点。挂载前同样备份 mounts，用 `POST /space/state-space/mount` `op=add` 幂等补，保留用户已有项。
- 审计输出要分别给：catalog 覆盖（45/45）、挂载节点数与关系数、新增了哪些节点的哪些 key、页面/接口健康（`scene_marvin_900` 200 + 浏览器 console 无错；scene/plan/ik/task/corridor/task_plan/manifold/skill/nav/hmi/beat/export.xlsx 实测 200；`scene_marvin` 的 robot.json 走 `/space/tray/scene_marvin/robot.json` 回退，不是缺路由）。
- 挂载完整 ≠ 功能真机完整：catalog item 的 `status` 会标 `部分实现/未完整实现/未实现/真机未接`（条码拉环、真机微调、真机双臂、辅助臂联合调度、MES/WMS/MCS、头部 4 相机 BEV 等）；汇报必须把这类实现缺口单列，不能把挂载补全说成功能已完整实现。

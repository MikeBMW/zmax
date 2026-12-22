# 统一 hook 执行器（Simulink 状态空间 ↔ PyTorch 框架同构）

## 目标

让「画布连线 / 页面高亮 / 程序实际执行」三者同源：不要再用审计推导去猜哪条边亮，而是执行器跑完后记录真实 `inputs_from`，页面直接读这份记录。

## 执行顺序（唯一真入口：`run_hooked`）

1. 从 `state_space_obs.json` 读全图 links，从 `state_space_hooks.json` 读 hook 注册表；启用的定义是 `state in ("enabled","hooked")`。
2. `_topo_order(enabled_nodes, links)` 排序（Kahn）。links 非 DAG 时，环/缺失节点按原顺序追加到尾部。
3. 对每个节点：`ups = MB.upstream_values(links, nid)`，只从真实画布 links 取上游。
4. 若 hook 声明了 `consumes: [node_id, ...]`，只把声明集合里的上游传入并记账；未声明时保持节点级整份透传兼容历史 hook。
5. `MB.call_hook(entry, nid, inputs=ups)` → 结果 `MB.put(value, inputs_from=...)` 写回内存总线。
6. 同一执行器用 `_exec_edges_from_bus(links, enabled)` 从 MB entries 的 `inputs_from` 反推真实边；仅保留画布 links 上真实存在的 `(f,t)`，落盘 `zmax_data/state_space/executor_last.json`。
7. `_active_flow_payload()` 优先读 `executor_last.json`；若记录里的启用集合与当前启用集合不一致则不采用，回退审计推导。

## 关键文件与接口

- 代码：`tools/space_state_space_service.py`（`EXEC_PATH`、`_executor_record`、`_exec_edges_from_bus`、`run_hooked`）、`tools/space_memory_bus.py`（`upstream_values`、`call_hook`、`put`、`inputs_from`）。
- 注册表：`zmax_data/state_space_hooks.json`（每节点 `state/kind/service/target/endpoint/method/consumes`）。
- 执行记录：`zmax_data/state_space/executor_last.json`（`ok/mode/enabled_nodes/order/edges/nodes/errors/ms`）。
- 接口：`POST /space/state-space/run_hooked {}`、`GET /space/state-space/nodes.json`、`GET /space/state-space/status`、`GET /space/state-space/bus.json`。

## 补全启用节点的完整数据流连线 (画布)

- 画布真源：`data/database/zmax/sources/canvas/state_space_obs.json`（`flows/state_space_obs.json` 是软链）；活跃边声明表：`tools/space_state_space_service.py` 的 `ACTIVE_FLOW_EDGES`。
- 用户要求「启用节点从数据源到动作执行器完整数据流」时，两个地方必须同时补：
  1. `ACTIVE_FLOW_EDGES` 加声明边；
  2. flow JSON 的 `links` 加对应 `{id,f,t,f_port,t_port,label}`。
  只改其中一个，页面仍显示 `missing_links>0` 或边不亮。
- 🔴 **没有 `id` 的 link 不会高亮**：active_flow 按 `(f,t)` 匹配，但高亮 id 列表只取 truthy id；补齐边时把启用节点之间 `id:null` 的旧 link 也赋唯一 id（如 `267→271`、`268→267`、`270→267`、`348→267`）。
- 完整链路至少要含终点与分支：`267→271`（运动规划→执行器）、`268→267`、`270→267`、`348→267`；SU(2)/流形分支 `501→257→261/435`；调度/导航分支若节点启用则补 `501→422→522→271`。
- 验收用接口同源数据（不必先重启）：`PYTHONPATH=tools python3 -c "import space_state_space_service as S; p=S.status_payload(); ..."`，断言 `active_flow.missing_links==0`、`active_flow.edges` 含到 `271`，且从 `501` 可达全部 enabled、全部 enabled 可达 `271`。
- 改完备份 flow JSON + service，同步 4060 与 550C（8817），重启两侧后 curl 页面/接口复核。
- ⚠️ 改 links/声明边不会让旧 `executor_last.json` 自动变成新执行记录；`active_flow` 仍可能标「代码声明数据流（回退）」。只有真跑 `run_hooked` 或对应执行入口并写入新 `inputs_from` 后，才能对外说「真实执行流已更新」。

## 验收判据

- `run_hooked` 返回 `ok=true`、`errors=[]`、`enabled_nodes` 数量与注册表启用数一致、`order` 非空。
- `nodes.json.active_flow.source` 明确写执行器记录；`active_flow.edges` 是本次执行真实边；`active_flow.global_check.missing_links == 0`，并给 `n_enabled` / `n_active_edges` / `n_active_canvas_links` 对照。
- 页面 DOM 计数与接口同源：`g.node.hooked`、`g.node.active-link`、`g.node.dim-link` 跟 `active_flow` 和节点总数对得上。
- 修改 hooks 时不要只改文档或画布；`consumes` 未声明会被执行器当成节点级全量输入，伪造出假边。

## 与 PyTorch hook 的对应关系

| PyTorch | 状态空间工程 |
|---|---|
| `nn.Module.forward` | 节点的 `call_hook` / 宏适配器 |
| `register_forward_hook` / pre-hook | `state_space_hooks.json` 注册表 + `call_node_hook` |
| 激活/缓存张量 | `space_memory_bus` 的 `entries[node_id].value` |
| 模块输入接线 | 画布 `links` + `upstream_values(links, nid)` |
| 端口级字段路由 | 过渡期用 hook 的 `consumes=[node_id...]` 声明消费清单；尚未做 `f_port/t_port` 字段切分，报告中要如实说明 |
| forward trace | `executor_last.json` + `active_flow` + 画布高亮 |

## 已知边界

- `MB.upstream_values` 取的是上游节点整份最新值，不是字段级；`consumes` 只是声明式消费契约。
- links 可能有环和重复边；环上节点的输入是“执行到当时 MB 已存在的值”，不能宣称严格因果拓扑。
- 组宏（vision/load/flip/nav）一次执行多个节点，仍要把每个节点 `node_id` 与真实 `inputs_from` 写回 MB/执行记录；否则 active_flow 会缺边。
- 外部进程/调试脚本看不到 8888 进程内的导航适配器时，走 `_svc_req_http()` 回环 HTTP，不要把 inproc 对象不存在当成服务挂了。

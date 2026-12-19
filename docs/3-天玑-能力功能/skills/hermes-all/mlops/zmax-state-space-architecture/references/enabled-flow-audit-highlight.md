# 启用节点真实数据流审计与画布高亮

适用：用户要求状态空间画布只高亮当前启用节点和实际数据连线，且可视化必须与程序代码一致。

## 核心原则

- `_topo_order(ids, links)` 只算遍历顺序，不代表运行期按 `links` 传数据。
- Web 状态空间服务 `space_state_space_service.py` 里，通用的 `/space/state-space/run_hooked` 才用 `MB.upstream_values(links, nid)` 按入边取上游值；F5 的阶段 3 调用的是硬编码 `_run_vision/_run_load/_run_flip/_run_nav`，数据走 `MB.put(..., inputs_from=[...])`，不动态解析 links。
- 「真实连线」要按代码实际数据契约列出，不能把启用节点之间的所有旧画布连线都高亮；旧线保留作背景并压暗。
- `exec.order` 是视觉顺序，不是依赖顺序；行背景 `row_bg` 节点无连线也不在 `exec.order` 里，属正常。
- 画布 `data/database/zmax/sources/canvas/state_space_obs.json` 可能有环和重复边；补真实边前先查 `(f, t)` 是否已存在，避免重复。

## 审计步骤

1. 读 flow 文件与 hook 注册表 `zmax_data/state_space_hooks.json`；从注册表 `state == enabled` 取启用节点集合。
2. 实际边来源：从 `_run_vision/_run_load/_run_flip` 的 `MB.put inputs_from`、以及 INTACT/orchestrator 的 `_bus_upstream` 负载里抽真实上游→下游。不要凭节点位置或旧线猜。
3. 在 flow JSON 按 `(f, t)` 匹配；缺失真实边补新 link（唯一 id、中文 label），保持所有 f/t 指向存在节点、无自环。
4. 服务里维护 `ACTIVE_FLOW_EDGES` 常量，提供 `_active_flow_payload(flow_nodes, links, reg)`，在 `/space/state-space/nodes.json` 返回 `active_flow`（edges/link_ids/missing）与 `global_check`（启用数、启用节点间连线数、真实边数）。
5. 前端给启用节点 `.hooked` 强化底色+粗边框，非启用节点 `.dim-node` 压暗；真实边 `.active-link` 加粗高亮，其余 `.dim-link` 压暗；先画暗线再画亮线保证高亮在上层；顶部加「真实连线 N」计数。

## 当前参考口径（代码改动后需重核）

- F5 已启用节点：16 个；实际数据流边：14 条；画布总节点/连线：97 / 261（补齐 8 条真实边后，`missing=0`）。
- 视觉链：501→252→261→{435,270,268(经267→268)}；翻转 268→270；模型链：501→347→427→{436,437}，437→438；347→436。
- 启用节点间共有 31 条画布连线，其中只有上述 14 条是当前代码真实消费的数据边，其余不冒充高亮。

## 验证

- `gui-venv311/bin/python -m py_compile tools/space_state_space_service.py`；调用 helper 验证 `missing=0`、`active_links=14`。
- `sudo systemctl restart zmax-space-8888 && sleep 25 && systemctl is-active zmax-space-8888`。
- 无头 Chromium 打开 `/space/state-space` 等渲染完成后查 DOM：`g.node.hooked`、`.link.active-link`、`.link.dim-link` 数量；期望高亮节点=启用数、亮线=真实边数、暗线=总数-真实边数；用完 `pkill -f '[r]emote-debugging-port=9447'`。
- 用户浏览器要刷新 `/space/state-space` 才会加载新内联 JS；改完服务先重启，未刷新页面不代表没生效。

## F5 模型动作摆盘接线（与真实流相关）

- `tools/debug_full_flow.py` 默认 `--driver model` → 调 `/space/skill/orchestrate {task:auto_model}`：vision(YOLO) → 最新全部模型 → `load_model`。
- `tools/space_exec_service.py` 接受 `load_model` 动作（含别名归一化）。
- `tools/space_tray_scene_page.py` 的 `runModelLoad`：逐步用最新 SmolVLA action head，显式 `goal_xyz` 驱 TCP；渲染 224 图 + 多起点 IK；工件随 TCP 吸附，落槽释放；`_sceneBusy` 纳入模型摆盘忙碌态。
- `tools/space_orchestrator_service.py` 的 models 阶段用最新 GoalDiT 24d；`debug_full_flow.py` 的 INTACT 用 `_chain_flow_goal` 不用旧 `_chain_flow`，SmolVLA 图像口径 224，启动日志打印 `scene_head/missing/l4_cond`。
- 改页面 JS 后用户必须先刷新 `/space/tray/scene` 再按 F5；旧页面缓存不识别 `load_model`。

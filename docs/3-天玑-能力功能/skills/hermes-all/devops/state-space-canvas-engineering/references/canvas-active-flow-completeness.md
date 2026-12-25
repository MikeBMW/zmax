# 状态空间 active_flow 完整数据流 (数据源 → 动作执行器)

## 判定
- 页面顶部 chip「真实连线 N · 缺 M」来自 `/space/state-space.json` 的 `active_flow.global_check`：`n_active_canvas_links` + `missing_links`。
- `active_flow` 正常优先读 `executor_last.json` 的真实 `inputs_from`；若启用集合和记录不一致或缺记录，回退到 `tools/space_state_space_service.py` 的 `ACTIVE_FLOW_EDGES`（`source` 会写「代码声明数据流…回退」）。回退时不能对外说这是实时实测流。
- 回退边只有同时满足两条才高亮：① 画布 `links` 中存在相同 `(f,t)`；② 该 link 有非空 `id`。画布里有 `(f,t)` 但 `id=None` 的边 `present=True` 却永远不会出现在 `active_links`，看起来像断线。

## 补齐步骤
1. 备份 `data/database/zmax/sources/canvas/state_space_obs.json`（`flows/state_space_obs.json` 是它的软链）。
2. 对 `ACTIVE_FLOW_EDGES` 的每条 declared edge，在 JSON `links` 里补齐缺失 `(f,t)`；新增 link 必须有唯一 `id`、`f`、`t`、`f_port`（out1）、`t_port`（in1）、`label`。同时给启用主链上 `id` 为空的现有 link 补 id。
3. 同步扩 `ACTIVE_FLOW_EDGES` 到完整路径：数据源 `VEH.5.501` → YOLO/VLM → INTACT/流形 → 运动规划 `VEH.5.267` → 动作执行器 `VEH.5.271`；并覆盖分支 SU(2) `VEH.5.257`、放置 `VEH.5.270`、翻转 `VEH.5.268`、导航 `VEH.5.422`、总调度 `VEH.5.522`。
4. 校验（不依赖页面渲染）：读 `/space/state-space.json`，要求 `missing_links==0`；对 `active_flow.links` 建图，BFS 从 `VEH.5.501` 可达所有 enabled 节点，反向 BFS 从 `VEH.5.271` 可被所有 enabled 节点到达。
5. 同步 4060 与 550C：`tools/space_state_space_service.py` + `data/database/zmax/sources/canvas/state_space_obs.json` 均 rsync；分别重启 8888 / 550C 8817；两侧各验一次 `global_check`。

## 页面渲染约定 (透传不断链)
- 未启用节点 = 灰色 `.dim-node` + 徽标「透传」、meta「挂起·透传」；不要用 opacity .22 淡到看不见。灰色虚线 `.dim-link` 是透传连线（要可见、不能断）；启用节点/真实链路青色高亮。
- 顶部 chip「真实连线 N」必须没有「缺 M」；补完 links 后 `missing_links==0`，再用 BFS 验证 `501 → 所有 enabled` 且 `所有 enabled → 271`。
- 自然源/汇节点（数据源/记忆/3D 视图/视频等）缺输入或输出是正常的，不要为了凑度数硬接装饰边。

## 坑
- 只加画布 links 不改 `ACTIVE_FLOW_EDGES`，新增边不会被当作 active；只改 `ACTIVE_FLOW_EDGES` 不加画布 links，只会增加 `missing`。
- 给既有 link 补 id 要避开已有 id；改完立即核 `missing_links` 与可达性，别只看页面截图。
- 改核心画布 JSON 前先备份；页面 `/space/` 的服务名与模型页标题只写短名（见 space-blueprint-pages 技能），不要把括号层级/算法描述写回标题/ITEMS。

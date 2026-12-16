# 状态空间整体工程服务 `/space/state-space`

## 定位

把整个状态空间画布工程（`flows/state_space_obs.json` → 软链 `data/database/zmax/sources/canvas/state_space_obs.json`，97 节点 / 251 连线）作为 8888 `/space` 下的一个整体服务，模块 `tools/space_state_space_service.py`。

硬约束：不改核心画布 JSON 和连线；hook 层独立维护，默认全部挂起、不接主体逻辑。

## 数据与持久化

- 注册表：`zmax_data/state_space_hooks.json`，首次加载为当前画布全部节点自动建条目，`state=suspended`、`service=null`、`connected_to_main=false`。
- `/nodes.json` 每个节点输出都带 `hook` 字段：`state=suspended|hooked`、`mode`、`enabled`、`service`、`method`、`body`、`note`、`hooked_at`。
- 画布节点 `type=row_bg` 是行背景：注册表保留但页面不渲染成可点节点；普通节点渲染到 SVG。
- 挂钩只接受 `/space` 前缀路径；传完整 URL 时解析后取 path，外域/非 `/space` 返回 400。
- 页面拖拽只把 `pos` 写进 hook 注册表，不改真源 x/y；`/layout/reset` 清掉覆盖。

## 路由

挂到 `tools/space_server.py` 的 `do_GET` / `do_POST`（前缀 `/space/state-space`），并登记 `tools/space_index_page.py::ITEMS` 的 `state-space`（`/space/state-space.json` 返回 nodes payload）。

- GET `/space/state-space`：自绘 SVG 画布页（缩放/平移/拖拽/搜索定位 + 右栏 hook）。
- GET `/status`、`/nodes.json`、`/hooks.json`、`/services.json`（候选服务列 `/space/` ITEMS）。
- POST `/hook`：`{node_id, service, method?, body?, note?}`；`/unhook`：`{node_id}`；`/suspend_all`；`/layout`：`{node_id,x,y}`；`/layout/reset`。

## 验收

1. `GET /status`：`n_nodes=97`、`n_links=251`、`hooks.suspended=97`、`hooks.hooked=0`。
2. `GET /nodes.json`：97 个节点全部含 `hook`，状态全 `suspended`。
3. 临时 hook 一个普通节点到 `/space/plan/health` → status 变 1 hooked → `/unhook` 或 `/suspend_all` 回到 97 suspended。
4. 浏览器打开页面：console 无报错；搜索/选择节点能定位并显示右栏；页面加载 `selOpts=87`（排除 10 个 row_bg）。
5. `tools/space_resource_scan.py` 0 issue（页数随 ITEMS 增加）。

## 分层口径

- 11D 流形 = `safety corridor` 安全通道层（`solve_corridor` / `correct`）。
- `space_place_precision` = `skill` 能力层（输入目标/当前位姿+力，输出每拍修正/公差判决），不是 plan。
- `task_plan` 只做编排并复用同一个 skill 模块；路径命名优先 `/space/skill/precision`，旧 `/space/plan/precision` 留 alias 兼容。

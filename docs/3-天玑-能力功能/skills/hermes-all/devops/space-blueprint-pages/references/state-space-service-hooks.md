# 状态空间整体工程服务与节点 hook (/space/state-space)

## 何时用
- 要在 8888 `/space` 下把整个状态空间工程暴露成服务/页面，或按节点 hook 后台 `/space` 服务。
- 用户说「启用/挂起某节点」「hook 住某个 `/space/...` 服务」「服务替代节点原代码」。

## 真源与文件
- 画布真源：`flows/state_space_obs.json`（软链到 `data/database/zmax/sources/canvas/state_space_obs.json`），当前 97 节点 / 251 连线（含 10 个 `row_bg` 行背景）。
- **不要往画布 JSON/连线里直接加 hook 字段或改节点实现**；用独立 hook 注册表，核心画布保持原样，避免破坏 GUI 画布加载。
- 服务模块：`tools/space_state_space_service.py`；页面/API 路由挂 `tools/space_server.py`；清单登记 `tools/space_index_page.py::ITEMS`。
- hook 注册表：`zmax_data/state_space_hooks.json`。每个节点 id 一条：`state`、`service`、`method`、`body`、`note`、`hooked_at`、可选 `pos`。首次读自动为全部节点补默认 `suspended`。

## 状态语义（用户口径）
- `suspended` 挂起 = 不接入主体逻辑，默认态。
- `enabled` 启用 = 该节点已 hook 到后台服务，**用服务功能替代画布节点原有代码**。
- 服务输出给节点的 `hook` 字段：`state/mode=enabled|suspended`、`enabled`、`connected_to_main`（启用为 true）、`replaces_node_code`（启用为 true）、`implementation=service|node_code`、`label=启用|挂起`、`service`、`method`、`body`、`note`、`hooked_at`。
- 只允许 `/space` 路径；`http://127.0.0.1:8888/space/x` 自动归一化为 `/space/x`；`method` 只接受 GET/POST。
- 旧注册表若出现 `state=hooked`，读取时迁移为 `enabled`；页面判定兼容 `enabled || hooked`。

## 数据流执行器 (① 视觉引导 → ② 上料主链)
- `POST /space/state-space/run` body `{stage: "vision"|"load"|"all"}`：按已启用 hook 节点真调服务，返回逐节点 `node_id/endpoint/ms/summary` 与 `outputs`；`GET /space/state-space/run/last.json` 读最近一次结果；页面顶部按钮 `▶ 跑 ①→② 数据流` 调它，结果写 `#runOut`。
- 帧入口：`POST /space/state-space/vision_frames` body `{frames:[{side,img}]}` 保存场景页渲染的真实顶视帧到 `zmax_data/state_space/scene_vision_frames.json`；`GET /space/state-space/frames.json` 看是否有帧。服务端没有 3D 渲染器，不能自造合成帧。
- 执行顺序与真实端点：
  - `VEH.5.501` 数据源 → `GET /space/tray/scene/scene.json`
  - `VEH.5.252` YOLO → `POST /space/tray/scene/yolo_vision`（真实 3D YOLO：`models/yolo_tray_mod3d_pose.pt`）
  - `VEH.5.261` 规划 → `POST /space/plan/task_plan`
  - `VEH.5.267` 运动规划 → `POST /space/plan/task_ik`
  - `VEH.5.435` 流形引擎 → `POST /space/manifold/api/v1/manifold/{constraints,plan,correct}`
  - `VEH.5.270` 放置 → `POST /space/skill/precision`（`simulate=1`，目标取第一步 `slot.xyz`）
- 执行前必须校验 6 个节点 `state=enabled` 且 `service` 精确匹配上面的 hook 路径；不匹配直接报错，不静默改走别的节点/服务。
- 数据流：YOLO boxes_3d → 复刻场景页 `visionFromYolo()` 的 `src/occ/n`（14mm 槽位对齐、tray 位掩码；公式与页面同源）→ `task_plan` 的输入 → 规划首步 `pick/place` 给流形安全通道 → 首步槽位给精准放置技能。
- `/space/model/yolo` 是 2D peg 检测服务（对场景顶视帧实测 0 检出），不是场景 ① 的 3D tray 检测模型；执行器在节点 252 调真实 3D 端点并在 `adapter_note` 写明，回复里也要如实说明，不能把 `/space/model/yolo` 说成 3D 服务。若用户要求严格按 hook 路径唯一执行，先改 hook/路由再跑。

## 接口
- 页面：`GET /space/state-space`（缩放/拖动/搜索节点，右侧看详情与 hook，显示挂起/启用徽标）。
- `GET /space/state-space/status`（97 节点 / 251 连线 / hooks 计数）
- `GET /space/state-space/nodes.json`（每个节点带 `hook`；也作为 `/space/state-space.json`）
- `GET /space/state-space/hooks.json`、`GET /space/state-space/services.json`
- `POST /space/state-space/hook` body `{node_id, service, method?, note?}`
- `POST /space/state-space/unhook` `{node_id}`、`POST /space/state-space/suspend_all`
- `POST /space/state-space/layout` `{node_id,x,y}`、`POST /space/state-space/layout/reset`

## 操作步骤
1. 先读 `/space/state-space/nodes.json` 确认节点的真实 `id` 与 `name`；不要凭记忆猜 id。
2. 先请求目标服务页确认 200（如 `/space/model/yolo`、`/space/plan`、`/space/tray/scene`）。
3. `POST /space/state-space/hook`，node_id 用字面 id，service 用 `/space/...` 或完整 8888 URL。
4. 回读 `/space/state-space/hooks.json` 与 `/status`：确认该节点 `state=enabled`、`implementation=service`、`connected_to_main=true`，其余节点仍 `suspended`；浏览器刷新页面确认节点徽标显示「启用」。
5. 测试或临时验证后要 `unhook`/`suspend_all` 恢复默认；交付时只保留用户明确要求启用的节点。
6. 用户给的 id 与中文名不一致时：严格按给出的 id 操作，并在回复里明确指出该 id 的真实节点名，以及名字对应的相邻 id，让用户决定是否改正；不要偷偷换 id，也不要多启用一个节点。

## Pitfalls
- **hook 绑定本身 ≠ 数据流执行**：只有调用 `POST /space/state-space/run`（或点页面按钮）才逐节点真调服务；仅 hook 不会自动触发。执行器跑的是数据流/模型调用，不下发真机运动；回复不能把「数据流跑通」说成机器人已动作。
- **递归调用只允许在 ThreadingHTTPServer 上**：执行器在 8888 服务线程里再 `urllib` 请求 127.0.0.1:8888；`space_server` 是 `ThreadingHTTPServer` 才不会死锁。不要把这个模式复制到单线程 HTTPServer。
- 执行器必须 fail loudly：任一节点未启用、hook 不匹配、服务返回非 200 或 `ok!=true`，都在返回 (`ok=false`, `err`) 里明确报出，并保留部分 `nodes` 记录，不能把失败吞成成功。
- 页面删按钮/删右侧卡片后，必须同步把 `getElementById(...).onclick=`、`listEl.innerHTML` 等改成存在性判断或移除逻辑；否则顶层 TypeError 会让整页不初始化。改完用浏览器 console 确认无报错。
- 新 `/space` 页/接口必须同时登记 `ITEMS` 并补 `/space/{key}.json`，否则资源巡检和清单缺项；跑 `tools/space_resource_scan.py` 看 pages/endpoints 0 告警。
- 节点状态持久化在注册表而非画布 JSON；`suspend_all` 会清空 service 与 hooked_at，`unhook` 回到默认挂起。

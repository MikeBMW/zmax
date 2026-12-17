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

## 提速：YOLO 3D 冷启动 → 常驻 worker
- 症状：`POST /space/state-space/run` 全链 ~4.7s，其中节点 252 的 `POST /space/tray/scene/yolo_vision` 占 ~4.2s；原因是每次请求都 spawn `tools/tray_yolo_3d_batch.py` 新进程、重载 torch+权重。`501` 的 `scene.json` 0.3~1.5s（8797 `place_cells/urdf` 读取），其余节点合计 <0.15s。
- 先量再改：读 `GET /space/state-space/run/last.json` 的 `nodes[].ms`，并对照 `uptime`/`nproc`/`nvidia-smi`；32 核 load 4.3、GPU 6% 不是算力瓶颈，不要因此停别的服务或改算法。
- 常驻 worker：`tools/yolo_tray_3d_worker.py`（unit：`tools/systemd/zmax-yolo3d-worker.service`，装到 `/etc/systemd/system/`），`127.0.0.1:8899`，`gui-venv311/bin/python`，`--device cuda:0`，模型启动加载一次并预热；`POST /infer {"frames":[...]}` 返回与 `tray_yolo_3d_batch.py` 相同的 `weights/ms/frames` 字段（另加 `worker_ms/device/calls`）；`GET /health` 看 `device/calls/last_ms`。
  - 🔴 **交付默认不要开机自启**：这是为提速起的 GPU 常驻进程，用户已明确说过系统慢/别占资源 ⇒ 验证提速后执行 `sudo systemctl disable --now zmax-yolo3d-worker.service`，保留 unit 文件和手动启动命令 `sudo systemctl start ...`；回读 `is-enabled=disabled / is-active=inactive` 且 8899 连接拒绝。不要写“装好并 enable”就算完成。
  - 需要提速时再手动启动；停止后 `/space/tray/scene/yolo_vision` 自动回退旧子进程路径，功能不丢，只是回到 ~4s/次。
- `/space/tray/scene/yolo_vision` 先 POST worker；连接失败/非 200 时自动回退旧子进程路径；成功回包带 `engine=resident-worker`。改权重/模型后要重启 worker 才会加载新权重。
- 实测：YOLO 3D 4256ms→~85ms，整条 `stage=all` 4.7s→~0.12s（页面实测 118ms）；检测框数（49/48）、规划 48 件、IK 288 帧 errMax 0.4mm、安全通道 pass、精准放置 7 拍收敛均不变。改完回读 `run/last.json` 与 `yolo_vision` 的 `engine` 字段确认走的是 worker。
- 画布节点改名：先备份 `flows/_archive/`，只改画布 JSON 的同名字符串（改完 `json.load`/读取校验），hook 注册表的 `name` 由 `_ensure_registry` 从画布同步（GET `nodes.json`/`status` 触发）；不要只改 `zmax_data/state_space_hooks.json`。工作区若被 `.gitignore` 忽略，不要强行 `git add`，交付时说明已落盘校验。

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
- **提速不能偷偷留下常驻资源占用**：任何新加的 GPU/内存常驻 worker，默认不能 `enable` 开机自启；用户说“系统已经很慢，不要占用系统资源”时立即 `systemctl disable --now` 并回读端口关闭，保留 fallback 与手动启动命令；汇报里写明当前是 disabled/inactive，不写“已优化上线”掩盖仍在后台吃资源。
- **hook 绑定本身 ≠ 数据流执行**：只有调用 `POST /space/state-space/run`（或点页面按钮）才逐节点真调服务；仅 hook 不会自动触发。执行器跑的是数据流/模型调用，不下发真机运动；回复不能把「数据流跑通」说成机器人已动作。
- **递归调用只允许在 ThreadingHTTPServer 上**：执行器在 8888 服务线程里再 `urllib` 请求 127.0.0.1:8888；`space_server` 是 `ThreadingHTTPServer` 才不会死锁。不要把这个模式复制到单线程 HTTPServer。
- 执行器必须 fail loudly：任一节点未启用、hook 不匹配、服务返回非 200 或 `ok!=true`，都在返回 (`ok=false`, `err`) 里明确报出，并保留部分 `nodes` 记录，不能把失败吞成成功。
- 页面删按钮/删右侧卡片后，必须同步把 `getElementById(...).onclick=`、`listEl.innerHTML` 等改成存在性判断或移除逻辑；否则顶层 TypeError 会让整页不初始化。改完用浏览器 console 确认无报错。
- 新 `/space` 页/接口必须同时登记 `ITEMS` 并补 `/space/{key}.json`，否则资源巡检和清单缺项；跑 `tools/space_resource_scan.py` 看 pages/endpoints 0 告警。
- 节点状态持久化在注册表而非画布 JSON；`suspend_all` 会清空 service 与 hooked_at，`unhook` 回到默认挂起。

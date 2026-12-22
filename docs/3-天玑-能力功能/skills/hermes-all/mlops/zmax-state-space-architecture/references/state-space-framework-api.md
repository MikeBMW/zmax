# 状态空间产品级框架与服务契约 (lerobot.state_space v1)

适用：用户要求「把状态空间框架封装成良好工程框架 / 定义产品级 API 与服务接口」。

## 结构

包 `src/lerobot/state_space/`（版本 `1.0.0`，API `v1`）：

| 模块 | 职责 |
|---|---|
| `graph.py` FlowGraph | 只读真源 `data/database/zmax/sources/canvas/state_space_obs.json`；validate()、topology()（Kahn + 环报告不抛错，画布允许反馈环）、upstream/downstream、summary/to_dict |
| `bus.py` MemoryBus | 包装 `space_unified_bus`/`space_memory_bus`：publish/get/require/topics/snapshot/clear、put_node/get_node/snapshot/clear_nodes |
| `hooks.py` HookRegistry | list/get/install/remove/suspend_all；写操作全部委托 legacy `hook_node/unhook_node` 保持落盘格式与校验一致 |
| `runtime.py` StateSpaceRuntime | 唯一 Python 门面：health/status/flow/nodes/node/call_node/run_hooked/run_pipeline/run_last/services/frames + bus shortcuts；异常统一转 StateSpaceError |
| `service.py` | `handle_get(sub, qs)` / `handle_post(sub, body)` + `_openapi()`；统一信封与错误码 |
| `models.py` | API_VERSION/FRAMEWORK_VERSION/SERVICE_BASE + success/failure 信封 |
| `errors.py` | ValidationError(400)、NotFoundError(404)、MethodNotAllowed(405)、HookExecutionError(502)、UpstreamError(502)、RobotCommandError(502)、RobotNotConnectedError(503)、RobotTimeoutError(504)、InternalError(500) |
| `scene_robot.py` | `SceneRobot` 统一机器人对象：`leftArm`/`rightArm`（别名 `L`/`R`），`set_q`/`set_q_deg`/`jog`/`move_tcp`/`home`/`wait_idle`/`status`/`state` 及 `q`/`q_deg`/`tcp`；HTTP 调 `/space/skill/exec`，`real_send=false` |
| `__main__.py` | CLI：python -m lerobot.state_space {health,status,nodes,node,hooks,flow,bus,call,openapi} |

核心原则：**门面包旧实现，不重写执行逻辑**。status/nodes/hook_node/call_node_hook/run_hooked 全部委托 `space_state_space_service`，因此行为零漂移；旧路由 `/space/state-space/*` 完全不动，新 API 独立前缀 `/api/v1/state-space`。

## 响应信封与路由

成功：`{ok:true, api_version:"v1", service:"lerobot.state_space", data:{...}, meta:{ts,framework_version,elapsed_ms}}`
失败：`{ok:false, api_version:"v1", error:{code,message,detail}, meta:{ts,framework_version}}`，HTTP 状态码同步。

主要路由（完整表由 `GET /api/v1/state-space/openapi.json` 自描述）：
- GET `/` `/health` `/status` `/flow` `/nodes` `/nodes/{id}` `/hooks` `/hooks/{id}` `/services` `/run/last` `/frames`
- GET `/bus`（prefix/with_value/max_chars/max_age_s） `/bus/topics` `/bus/topics/{topic}`
- POST `/hooks` `/hooks/{id}` `/hooks/{id}/unhook` `/hooks/suspend_all`
- POST `/bus/publish` `/bus/clear`（必须给 topic 或 node_id，禁整表清空） `/bus/call` `/nodes/{id}/call`
- POST `/run_hooked` `/run`
- Robot（SceneRobot）：GET `/robot` `/robot/arms/{arm}`；POST `/robot/arms/{arm}/q` `/jog` `/tcp`、`/robot/home`（arm = L/R/leftArm/rightArm）

## 挂载（space_server.py）

- GET：在 legacy `/space/state-space` 分支之前加 `if p.startswith("/api/v1/state-space")` → `import lerobot.state_space.service` → `handle_get(p[len(prefix):], qs)` → json 回包。
- POST：在 legacy POST 分支前加 `if u.startswith("/api/v1/state-space")`；先校验 Content-Length（≤1MB）再读 body；body 解析失败传 `None` 让 service 回 400 信封。
- 必须在挂载后重启 8888 并回归：新 API 全 200、POST `/bus/call VEH.5.257` 成功、旧路由 `/healthz /space/tray/scene /space/dataspace /space/state-space/*` 全 200、`systemctl --failed` 空。

## 踩坑

1. `space_unified_bus.get_state(topic, raw=False, max_age_s=..., max_chars=...)` **没有 with_value 参数**。要无值视图用 `get_state(topic, raw=True)` 再 `_UB._state_view(rec, with_value=..., max_chars=...)`。
2. `_T`/`_TOPIC` 在进程内存里：独立测试进程/新脚本调 MemoryBus 得到空表（n=0）是正常，不是 bug；跨进程读写走 HTTP。8888 重启后场景页 250ms 内补报、hook 需重新调用。
3. OpenAPI 的 `paths` 用 Python dict 字面量写时，同名路径写两次会**后者覆盖前者**（`/hooks` GET 被 POST 覆盖）。一个路径的多个方法要合并在同一 dict（`{"get":..., "post":...}`），并写测试断言两个方法都在。
4. `space_state_space_service._ensure_registry` 可能把注册表写回 `zmax_data/state_space_hooks.json`。契约测试跑前/跑后各 `sha256sum` 一次，必须一致；写 hook 的测试只测不存在的节点（404 不落盘）。
5. `gui-venv311` 没有 pytest。测试用 stdlib unittest：`PYTHONPATH=src:tools:tests gui-venv311/bin/python -m unittest test_state_space_framework -v`。测试覆盖：图 97 节点/253 连线校验、临时图环与悬空边、总线读写清、Runtime 只读、信封/404/400/OpenAPI 双向路由。
6. HTTP 测 POST 注意 URL 别写错段（publish 在 `/bus/publish`，不是 `/bus/topics`）；legacy HTML 路由返回 HTML，不能一律 `json.loads` 判断成败，用状态码+长度。
7. 校验实时页渲染：`browser_navigate` 后立刻 `browser_snapshot` 可能只看到卡片标题（fetch 尚未返回），此时用 `browser_console` 表达式取 `document.getElementById(...).innerText` 的长度/内容再判断，别误判页面挂了。
8. SceneRobot wait 语义：`/space/skill/exec` 超时响应的顶层 `ok` 是 false 但没有 `err`，真正原因在 `result.timeout=true`；`_command` 必须先判 `result.timeout` 抛 `RobotTimeoutError`，再判顶层 `ok`，最后判 `result.ok`。`home_pose()` 判断成功只认 `ok is False`（GET `/space/tray/scene/home` 的 `saved=false` 表示无保存，应回退 `HOME_Q_DEG`）。
9. SceneRobot 的可测试性：HTTP 走实例方法 `_http(method, path, body=None, timeout=None)`，单测用子类覆写 `_http` 即可断言左右臂通道、jog 基于实时 q_deg、home 读取保存位姿及超时分支，不移动真实页面；真实联调前先确认 `/space/tray/scene/arm_state.json` 的 `page_connected=true` 且 `page_age_s` 很小（场景页必须开着才消费队列）。
10. 测试增补：SceneRobot 的 fake-transport 用例覆盖左右臂独立、jog 的 J1..J6 校验、TCP/home/超时、service 的 `/robot*` 路由校验（`/robot/arms/NOPE` 400、`/jog` 缺参 400）；OpenAPI 断言含 `/robot/arms/{arm}/jog` 等路径。全套 12 项应在 ~0.2s 内通过且 `zmax_data/state_space_hooks.json` sha256 不变。

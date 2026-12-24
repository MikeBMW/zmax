# 状态空间工程框架（lerobot.state_space）— 产品级 API 与服务接口

版本：`1.0.0`（API `v1`）
包位置：`src/lerobot/state_space/`
服务入口：`http://127.0.0.1:8888/api/v1/state-space/...`（由 `tools/space_server.py` 挂载）
兼容性：老的 `/space/state-space/*` 路由与 `space_state_space_service` 函数**原样保留**，本框架只是在其上增加稳定封装，不改任何既有行为。

---

## 1. 定位

| 层 | 内容 | 说明 |
|---|---|---|
| 图模型 | `graph.py` (`FlowGraph`) | 读取 `data/database/zmax/sources/canvas/state_space_obs.json`（唯一真源），提供节点/连线查询、校验、拓扑排序（含环检测） |
| 总线 | `bus.py` (`MemoryBus`) | 统一单表 `space_unified_bus` 的产品封装：发布/读取/快照/清理 topic 与节点条目 |
| Hook 注册表 | `hooks.py` (`HookRegistry`) | service / function / db 三种 hook 的查询、安装、卸载、全挂起；落盘格式沿用 `zmax_data/state_space_hooks.json` |
| 运行时 | `runtime.py` (`StateSpaceRuntime`) | 唯一对外的 Python 门面：health/status/flow/nodes/hooks/bus/call_node/run_hooked/run_pipeline |
| 服务接口 | `service.py` (`handle_get` / `handle_post`) | 版本化 HTTP API + OpenAPI 自描述 + 统一响应信封 + 统一错误码 |
| 错误模型 | `errors.py` | `ValidationError(400)` / `NotFoundError(404)` / `HookExecutionError(502)` / `UpstreamError(502)` / `InternalError(500)` |

实际执行仍走已验证的旧实现（`space_state_space_service.run_hooked` / `call_node_hook`），框架层不做第二套逻辑，因此**现有功能零回退**。

---

## 2. Python 产品 API

```python
from lerobot.state_space import get_runtime, StateSpaceRuntime

rt = get_runtime()                     # 进程内单例；也可 StateSpaceRuntime() 自建

rt.health()                            # 存活 + flow 指纹 + 节点/连线数
rt.status()                            # 健康状态：flow / hooks 计数 / 内存总线统计 / 框架版本
rt.flow()                              # 完整图（nodes/links）+ topology + validation
rt.nodes()                             # 全部节点（含 hook 视图）与 active_flow 边
rt.node("VEH.5.257")                   # 单节点；不存在抛 NotFoundError

rt.hooks.list()                        # 计数 + 每节点 hook 视图
rt.hooks.get("VEH.5.257")
rt.hooks.install("VEH.5.257", service="/space/dataspace/state", note="统一数据空间")
rt.hooks.install("VEH.5.xxx", kind="function", target="module:func", note="...")
rt.hooks.remove("VEH.5.257")
rt.hooks.suspend_all()

rt.bus.snapshot(prefix="ds.scene.", with_value=False)
rt.bus.topics(prefix="ds.")
rt.bus.get("ds.scene.arm")
rt.bus.require("ds.scene.arm")
rt.bus.publish("api.demo", {"k": 1}, source="api", status="ok")
rt.bus.clear("api.demo")
rt.bus.put_node("api.node", {"v": 1})  # 兼容记忆总线节点条目格式
rt.bus.stats()

rt.call_node("VEH.5.257", inputs=None) # 求值单个已启用 hook，结果写入总线
rt.run_hooked({"only": ["VEH.5.257"]}) # 按拓扑跑全部已启用 hook
rt.run_pipeline({"stage": "vision"})   # 旧 pipeline 阶段
rt.run_last(); rt.services(); rt.frames()

# 统一摆盘机器人对象（左右臂）
robot = rt.robot                        # 或 SceneRobot() / SceneRobot("http://host:8888")
robot.leftArm.set_q_deg([-31, -21.3, -108.6, -130.1, 79.1, -6.4], dur_ms=120)
robot.rightArm.jog(1, +5, dur_ms=120)   # J1 +5°（基于实时位姿）
robot.rightArm.move_tcp([820, -260, 150], dur_ms=200)
robot.leftArm.q / q_deg / tcp           # 读当前位姿
robot.leftArm.state() / robot.status()  # connected / busy / driving / action
robot.home()                            # 两臂回保存的默认位姿（无保存则 HOME_Q_DEG）
```

### 2.1 SceneRobot（统一 robot 对象）

| 对象 | 方法/属性 | 说明 |
|---|---|---|
| `robot` | `leftArm` / `rightArm`（别名 `L` / `R`） | 左右两臂独立对象 |
| | `status()` / `state()` | 页面连接态、`busy/driving/action`、两臂 `q/q_deg/tcp` |
| | `home(dur_ms=600)` | 两臂依次回默认位姿 |
| | `home_pose()` | 读取已保存默认位姿 |
| `robot.leftArm` | `set_q(q_rad)` / `set_q_deg(q_deg)` | 下发 6 关节角，`wait=True` 默认等场景页回执 |
| | `jog(joint, delta_deg)` | J1..J6 单关节增量（读实时 q_deg 再加） |
| | `move_tcp(xyz, dur_ms=200)` | 末端移动到世界坐标 mm（IK 在场景页算） |
| | `home()` / `wait_idle(timeout)` | 单臂回默认 / 等待空闲 |
| | `q` / `q_deg` / `tcp` / `state()` | 当前位姿与状态 |

底层链路：`POST /space/skill/exec {op:joint|tcp}` → `space_scene_cmd` 队列 → 场景页 80ms 轮询 `_execSceneCmd` → `_driveQ` → `cmd_ack`；`real_send=false`，只驱动 Three.js 仿真臂。超时抛 `RobotTimeoutError(504)`，拒执/失败抛 `RobotCommandError(502)`。

约定：
- Python 层异常携带 `code / http_status / detail`；服务层统一转成信封。
- 所有 hook 调用失败（返回 `ok=false` 或执行异常）抛 `HookExecutionError`，`detail.hook` 带原始总线条目。
- `rt.bus` 是进程内总线：在 8888 进程内与场景页/数据空间共用一张表；独立脚本进程中调用时操作的是**该进程自己的空表**，跨进程读写请走 HTTP。

---

## 3. HTTP 服务接口（v1）

基址：`/api/v1/state-space`
自描述：`GET /api/v1/state-space/openapi.json`

### 3.1 统一信封

成功：

```json
{"ok": true, "api_version": "v1", "service": "lerobot.state_space",
 "data": { }, "meta": {"ts": "2026-12-22T...+0800", "framework_version": "1.0.0", "elapsed_ms": 1.2}}
```

失败（HTTP 状态码同步为对应值）：

```json
{"ok": false, "api_version": "v1", "service": "lerobot.state_space",
 "error": {"code": "NOT_FOUND", "message": "node not found: VEH.9", "detail": {"node_id": "VEH.9"}},
 "meta": {"ts": "...", "framework_version": "1.0.0"}}
```

错误码：`VALIDATION_ERROR`(400) · `NOT_FOUND`(404) · `METHOD_NOT_ALLOWED`(405) · `HOOK_EXECUTION_ERROR`(502) · `UPSTREAM_ERROR`(502) · `INTERNAL_ERROR`(500)

### 3.2 路由表

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | API 索引（版本 + 端点列表） |
| GET | `/health` | 存活、flow 文件指纹、n_nodes/n_links |
| GET | `/status` | flow/hooks/总线统计/框架版本 |
| GET | `/openapi.json` | OpenAPI 3.0.3 描述 |
| GET | `/flow?include_nodes=&include_links=` | 图 + topology + validation |
| GET | `/nodes` | 全部节点 + hook 视图 + active_flow |
| GET | `/nodes/{node_id}` | 单节点 |
| GET | `/hooks` | hook 注册表（counts + 每节点视图） |
| GET | `/hooks/{node_id}` | 单节点 hook |
| POST | `/hooks` | 装 hook，body 必填 `node_id`；其余 `kind/service/method/body/note/target/endpoint/db/sql` |
| POST | `/hooks/{node_id}` | 同上，node_id 在路径 |
| POST | `/hooks/{node_id}/unhook` | 卸载 hook（回到 suspended） |
| POST | `/hooks/suspend_all` | 全部挂起 |
| GET | `/services` | 可 hook 的 `/space` 服务目录 |
| GET | `/bus?prefix=&with_value=&max_chars=&max_age_s=` | 统一总线快照（state topics + cmd 摘要） |
| GET | `/bus/topics?prefix=` | topic 名列表 |
| GET | `/bus/topics/{topic}` | 单个 topic（404 若不存在） |
| POST | `/bus/publish` | `{"topic","value","source?","status?"}` |
| POST | `/bus/clear` | `{"topic"}` 或 `{"node_id"}`；**禁止整表清空** |
| POST | `/bus/call` | `{"node_id","inputs?"}` 求值单个节点 hook |
| POST | `/nodes/{node_id}/call` | 同上，node_id 在路径 |
| POST | `/run_hooked` | 按拓扑跑全部已启用 hook（body 即 payload，可带 `{"only":[...]}`） |
| POST | `/run` | 旧 pipeline 阶段执行 |
| GET | `/run/last` | 最近一次 pipeline 运行记录 |
| GET | `/frames` | 场景视觉帧状态 |
| GET | `/robot` | SceneRobot 状态（连接态 + 左右臂位姿 + busy/driving） |
| GET | `/robot/arms/{arm}` | 单臂状态（arm=L/R/leftArm/rightArm） |
| POST | `/robot/arms/{arm}/q` | `{"q_deg":[6]}` 或 `{"q":[6弧度],"dur_ms":120}` |
| POST | `/robot/arms/{arm}/jog` | `{"joint":1..6,"delta_deg":5,"dur_ms":120}` |
| POST | `/robot/arms/{arm}/tcp` | `{"xyz":[x,y,z],"dur_ms":200}` |
| POST | `/robot/home` | 两臂回默认（`{"side":"L"}` 可只回单臂） |

### 3.3 调用示例

```bash
BASE=http://127.0.0.1:8888/api/v1/state-space

curl -s $BASE/health
curl -s $BASE/status
curl -s $BASE/nodes/VEH.5.257
curl -s "$BASE/bus?prefix=ds.scene.&with_value=0"
curl -s -X POST $BASE/bus/call -H 'Content-Type: application/json' \
     -d '{"node_id":"VEH.5.257"}'
curl -s -X POST $BASE/hooks -H 'Content-Type: application/json' \
     -d '{"node_id":"VEH.5.257","service":"/space/dataspace/state","method":"GET","note":"统一数据空间"}'
```

---

## 4. 工程约束

1. **单一真源**：图只读 `state_space_obs.json`，hook 注册表只写 `state_space_hooks.json`，总线只有 `space_unified_bus._T`；框架不维护副本。
2. **向后兼容**：旧接口路径、返回结构、错误处理不动；新 API 独立前缀 `/api/v1/state-space`。
3. **可演进**：破坏性变更只能升 `API_VERSION` 并新增前缀；`FRAMEWORK_VERSION` 用语义化版本。
4. **可测试**：`tests/test_state_space_framework.py` 覆盖图校验/拓扑、总线读写、Runtime 只读面、Service 信封/错误码/OpenAPI/参数校验。
   ```bash
   cd /home/ubuntu/zmax && PYTHONPATH=src:tools:tests gui-venv311/bin/python -m unittest test_state_space_framework -v
   ```
5. **CLI**：`PYTHONPATH=src:tools gui-venv311/bin/python -m lerobot.state_space status --pretty`

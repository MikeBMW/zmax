# SceneRobot 统一机器人对象 + lerobot.state_space 产品封装

## 结论先说

- LeRobot 原生的 `src/lerobot/robots/robot.py::Robot` 抽象与 `robots/zmax/zmax_robot.py` 只是仓库里的 mock 骨架，**不驱动摆盘场景页**；状态空间工程也不是它的子类。
- 摆盘场景的「一个 robot 对象」是 `src/lerobot/state_space/scene_robot.py::SceneRobot`（`lerobot.state_space` v1 框架的产品 API 之一）。
- 底层链路：`POST /space/skill/exec {op: joint|tcp, side: L|R, ...}` → `space_scene_cmd` / 统一单表总线队列 → 场景页 80ms 轮询 `/space/tray/scene/cmd.json` → `_execSceneCmd` → `_driveQ` → `cmd_ack`；`real_send=false`，只驱动 Three.js 仿真臂。

## Python API

```python
from lerobot.state_space import SceneRobot, get_runtime
robot = SceneRobot()                  # 默认 http://127.0.0.1:8888；或 get_runtime().robot
robot.leftArm.set_q_deg([...6], dur_ms=120, wait=True)   # 别名 robot.L / robot.R
robot.rightArm.set_q(q_rad=[...6], dur_ms=120)
robot.rightArm.jog(joint=1, delta_deg=+5)                # J1..J6 = 1..6，基于实时 q_deg
robot.rightArm.move_tcp([x, y, z], dur_ms=200)          # 世界坐标 mm，IK 在场景页算
robot.leftArm.home(dur_ms=600); robot.home()            # 两臂依次回保存的默认位姿
robot.status(); robot.leftArm.q_deg / .q / .tcp / .state()
```

- 左右臂是独立 `Arm` 对象，命令只带各自 `side`，互不串。
- `Arm.home()` 先 `GET /space/tray/scene/home` 取已保存默认位姿（`{ok, saved, R, L}`），缺省/无保存才退回 `HOME_Q_DEG = [-31,-21.3,-108.6,-130.1,79.1,-6.4]`；不要把 `ok` 缺失判成失败（`raw.get("ok") is False` 才是失败）。
- 默认 `wait=True`：`/space/skill/exec` 带 `wait:true, timeout`，同步取回 cmd_ack 结果；返回规范字段 `command_id/kind/side/waited/q_rad/q_deg/tcp/raw`。
- 异常：`ValidationError(400)`（side/joint/q/xyz 非法）· `RobotTimeoutError(504)`（场景页没在轮询/超时）· `RobotCommandError(502)`（拒执或执行 err）。

### 🔴 超时判据顺序（踩过）
`exec_api(wait=True)` 在等不到 ack 时返回 `ok:false, cmd:{...}, result:{ok:false, timeout:true, err:"timeout ..."}`（顶层没有 `err`）。客户端必须先查 `result.timeout` 再判 `ok:false`，否则会把「超时」误报成普通 `RobotCommandError`，丢失 504 语义。

## HTTP 产品接口（`/api/v1/state-space`）

```
GET  /robot                       两臂状态 + connected/busy/driving/action
GET  /robot/arms/{arm}            单臂状态（arm = L/R/leftArm/rightArm）
POST /robot/arms/{arm}/q          {"q_deg":[6]} 或 {"q":[6 rad], "dur_ms":120, "wait":true}
POST /robot/arms/{arm}/jog        {"joint":1..6, "delta_deg":5, "dur_ms":120}
POST /robot/arms/{arm}/tcp        {"xyz":[x,y,z], "dur_ms":200}
POST /robot/home                  {"side":"L"} 可只回单臂；空 body 两臂依次回
```

包在 `src/lerobot/state_space/`：`graph.py`（FlowGraph：读唯一真源 flow JSON、校验/Kahn 拓扑，环不抛错而是报告+补尾）· `bus.py`（MemoryBus 统一单表 facade）· `hooks.py`（HookRegistry）· `runtime.py`（StateSpaceRuntime：health/status/flow/nodes/hooks/bus/call_node/run_hooked/run_pipeline/robot）· `service.py`（`/api/v1/state-space/*` 路由 + OpenAPI + 统一信封/错误码）· `errors.py`。旧 `/space/state-space/*` 保持原样，新 API 只在其上封装、执行仍走旧实现。

## 验收（真实执行口径）

- 场景页必须开着（`GET /space/tray/scene/arm_state.json` 的 `page_connected=true` 且 `page_age_s` 很小）；否则 `wait=True` 会等超时。
- 无位移验证：读 `robot.leftArm.q_deg` / `rightArm.q`，原值下发 `set_q_deg` / `set_q(wait=True)`，回包 `ok=true` 且 `side` 对应、`q_deg` 与当前一致，`command_id` 能在统一总线 cmd 历史里查到 —— 证明左右通道与 ack 全通，且不改变可见姿态。
- 单元/契约测试：`PYTHONPATH=src:tools:tests gui-venv311/bin/python -m unittest test_state_space_framework -v`（当前 12 项，含 FakeSceneRobot 的左右独立/jog 校验/TCP/home/超时与 `/robot/*` 路由校验；测试不得改 `zmax_data/state_space_hooks.json`，可用 sha256 前后对比）。
- 改了 `space_server.py` / `lerobot.state_space` 后重启 `zmax-space-8888`，回归 `/healthz`、`/space/tray/scene`、`/space/dataspace`、`/space/state-space/status` 与 `/api/v1/state-space/robot` 全 200。

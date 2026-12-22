# 统一数据空间 / 单表总线 (8888 进程内)

适用：要把「记忆总线 + 指令队列 + 场景/感知/规划数据」收进**一张表**、给所有 topic 做一个只读实时页，
以及把某个状态空间节点 (如 VEH.5.257) hook 到这个数据空间服务。

## 1. 单表 bus 的骨架 (难点在语义，不在代码量)

- 唯一一张表 `_T: id -> record`，`_TOPIC: topic -> 最新 state 行 id` 只是**索引指针**，不是第二份数据。
  另加 `_CMD_ORDER` 只存 cmd 行 id 顺序 (用于轮询/80 条历史裁剪)。
- 两类行：
  - **state 行**：每个 topic 只保留最新一条 (写新行时 `pop(旧 id)`)，行字段 `id/topic/kind/ts/ts_iso/status/source/value/meta`。
  - **cmd 行**：状态机 `pending -> running -> done|error|cancelled`，带 `result/err/replace` 语义，最多留 `MAX_CMD_HISTORY=80` 条。
- 全表共用**一把 RLock + 一个单调 seq** (记录 id)。cmd 的 `since` 续读直接用这个 id；因为穿插写 state 行会让 cmd id 不连续，但单调性足够，页面只记 `LAST.id` 不会漏/重。
- **观测与下发分离**：看「当前时刻当前动作」只读最新 state topic / 文件快照；队列只服务可靠下发与回执。
  页面上的「当前动作」由 state topic 派生，不要从 cmd 历史里猜。
- **旧模块做薄壳**：`space_memory_bus` 与 `space_scene_cmd` 保留原公开函数名/返回形状，内部全部转调 `space_unified_bus`；
  调用方 (space_server、state-space service、页面契约) 一行不改。
  - `MB.snapshot` 必须按 `source="memory_bus"` 过滤，否则会把 ds.* 场景 topic 混进画布记忆总线。
  - 兼容层读原始行用 `get_state(topic, raw=True)`；查旧值用 raw 记录的 `value`，别直接取带 `age_s` 的 view。
- 状态页/接口核对：`/space/dataspace/stats.json` 看 `records == state_rows + cmd_rows`，跑一条指令后确认同一张表里 state/cmt 两类行都在。

## 2. 数据空间服务 + 采集器 (只读真源)

- 采集器 daemon 线程懒启动 (首个请求时 `ensure_started()` 先同步采一轮再起线程)：
  scene 1s，规划/感知 3s，clock 2s。请求只读快照，handler ~ms 级。
- 真源映射 (不重算几何/位姿)：
  - `ds.scene.action` ← `zmax_data/ss_live/action.json` (带文件 mtime 龄)
  - `ds.scene.arm` ← 同进程 `space_scene_cmd.snapshot()` 的 `page` (q/tcp/busy/action, 带 page_age_s/page_connected)
  - `ds.scene.cmd` ← 同上的队列摘要 (pending/running/last/history)
  - `ds.scene.step` ← `/space/tray/scene/step_state.json`（只有旧 PLAY 流程写它；`② 上料`/红环搬运走 `_flipArmTo` 不写 step_state，值常为 null）
  - `ds.scene.step_target` ← `ds.scene.arm` 的 `page.wp`（场景页 `window.__WP_GET_CURRENT()` 每 250ms 随 arm_state 上报的“当前步/实时执行目标”：`mode/live/side/step/step_i/mod_id/slot_id/wp_name/active_index/xyz/rpy_deg/quat_wxyz/tool_axis/yaw_deg/grip/paused/source/updated_ms`）。当前步目标必须取它，不要从 `/space/plan/task_plan` 的第一点或 `ds.scene.step` 推。
  - `ds.scene.robot_pose` ← `zmax_data/rokae_sdk/tcp_out/latest.json`（真机实时位姿真源，只读）：`x/y/z` m→mm，`rx/ry/rz` rad→deg，四元数统一 `quat_wxyz=[qw,qx,qy,qz]`，带 `frame/src/ts_iso/joint/file_age_s`，文件龄 >5s 标 `stale`。
  - `ds.scene.plan` / `ds.scene.trajectory` ← `/space/plan/task_plan` (摘要 + 逐步 wps)
  - `ds.scene.perception` ← YOLO 真推理结果：`yolo_model_service._scene_vision` 每次调用后把最近一次框写到 `zmax_data/ss_live/yolo_last_boxes.json`；topic 只带每个框的 `side / cls / bbox_2d [x1,y1,x2,y2] / center_mm [x,y,z]`，不带 loaded/device/calls/counts/ts/ckpt 等元数据
  - 🔴 `ds.scene.perception` 为空/陈旧先分两层：topic 本身存在但 `value.n=0`、`age_s` 大 = 最近一次真 YOLO 没产出；`yolo_last_boxes.json` 是唯一真源，它只在 `/space/tray/scene/yolo_vision` 成功后被写。先查 `/space/model/yolo.json` 是否 `ok=false`（常见 `ZMAX_MODEL_REMOTE` 指向已漂移的 WiFi IP / TimeoutError），再查 `yolo_last_boxes.json` 的 mtime 与 `n`。修好模型链后，用 `zmax_data/state_space/scene_vision_frames.json` 里的最近两帧向 `/space/tray/scene/yolo_vision` POST `{"frames":[...]}`，等采集器 3s tick，回读 topic `status=ok, fresh=true, n>0`；不要手改 `yolo_last_boxes.json` 或只翻页面。
  - `ds.scene.current_action` ← 派生：引擎 action + 场景页 action/busy + 最新 cmd + 当前步 (算 Δ 到目标)
  - `ds.clock` ← 采集器心跳
- **失败如实写 `status=error`**，不要保留旧值冒充实时；空值要写 `note` 说清原因
  (例：`calls=0` 说明 YOLO 引擎还没被调用，不是采集失败；`action.json` 龄很大按 stale 标)。
- 每条 topic 统一 `ts/ts_iso/age_s/fresh/source/status/value_bytes`，页面显示时刻+龄+状态词。

## 3. hook 启用节点 (状态空间节点 → 数据空间服务)

- 用官方接口而不是手改 JSON：
  `POST /space/state-space/hook {"node_id":"VEH.5.257","service":"/space/dataspace/state","method":"GET","note":"..."}`
  → 自动写 `zmax_data/state_space_hooks.json` 并置 `state=enabled`、`hooked_at`。
- 验证三步：
  1. `GET /space/state-space/hooks` → `counts.hooked` 增加 (如 16→17)，节点 `enabled=true`；
  2. `POST /space/state-space/bus/call {"node_id":"VEH.5.257"}` → `ok=true`，看 `bus.ms`/`value_bytes`；
  3. `GET /space/dataspace/topics.json` → 同名 topic 出现，`source=memory_bus`，value 是 hook 返回的统一状态摘要。
- 🔴 **restart 8888 会清空进程内记忆总线** (单表在内存里)：重启后节点 topic 消失，
  需再调一次 `bus/call` (或 run_hooked) 回填；汇报时写明是内存态、重启需重填。
- 状态空间主循环 (`zmax-ss-canvas-loop` 等) 是**别的进程**，与本 8888 单表只通过 HTTP/文件交互；
  要跨进程统一需换 DDS/共享内存级，不要假装同表。

## 4. 页面与接口要点 (踩过的坑)

- 页面 `GET /space/dataspace` 每 500ms 拉 `/space/dataspace/topics.json`；不要外部 CDN，内联 CSS/JS。
- **选中文字会被 500ms 刷新清掉**：`load()` 每次 `innerHTML=` 重写 `#planTraj`，浏览器选区随节点销毁消失，看起来「选不中」——不是 CSS `user-select`。修法：`selectionchange` 维护 `HOLD = !!String(getSelection()).trim()`，`load()` 开头 `if(PAUSED || HOLD) return;`；选区清除后自动恢复刷新。验证：JS 选中 `#planTraj` 文本，等 >1.5s 后 `getSelection().length` 仍不变。不要改成取消实时刷新。
- **极简口径：用户说「只显示 X，别的删掉」就只留 X**。删字段必须同时删 HTML 和 JS 赋值/渲染块，再 `grep -c` 确认 0、重启 8888、浏览器 console 无 error。当前页面卡片（后追加目标位姿/实时位姿两张，共五张；指令队列/记忆总线表仍不显示）：
  1. 「⚡ 当前动作」：仅保留用户确认过的字段；busy/driving/当前指令/当前步/引擎 action/动作龄/Δ/TCP 等曾按需求逐个删过，不要再默认加回。
  2. 「🎯 当前步 · 目标位姿」：取 `ds.scene.step_target`；显示当前步 (`实时执行目标` 或 `规划步骤 · 第 N 步`)、目标点名称/序号、`xyz(mm)`、`rpy(deg)`、`quat wxyz`、`tool_axis`、`grip`/`⏸ 已暂停`、来源；它跟随场景页当前 active 目标，不是固定 task_plan 第一步。
  3. 「📍 实时位姿 · 真机」：取 `ds.scene.robot_pose`；显示 `xyz(mm)`、`rpy(deg)`、`quat wxyz`、`frame`、来源、`帧龄`；下方另列“场景仿真 TCP：R … · L …”。不要把仿真 TCP 当“实时位姿”主值。
  4. 「🎯 感知结果 · 物体 bounding box」：整行 full-width，左右两栏（R 臂 / L 臂，各带数量），每侧限高滚动，每行只显示 `类别 + bbox_2d + center_mm`，不显示模型元数据/note。
  5. 「🧭 规划结果 · 左右手未来轨迹」：原「规划摘要」与「轨迹·当前步」合并成这一张整行卡，左右两栏各 24 步；每步 `i. kind/phase mod_id` + 路点链 `approach [x,y,z] → pick […] → …`，每侧限高 ~300px 滚动。round/n_mod/steps/t_s/safe_all/plan_ms/task 等摘要字段全删。
- 🔴 **目标位姿新字段依赖场景页新 JS**：`ds.scene.step_target` 取自 `arm_state.page.wp`；用户已打开的旧场景页 HTML 不会上报 `wp`，topic 会是 `status=error, err=场景页未上报当前步目标位姿`。同步代码/重启服务不会刷新已打开标签页；让用户**空闲时** F5 `/space/tray/scene` 一次（刷新会重置场景动作，跑动作期间不要提示刷新）。`ds.scene.robot_pose` 读本地文件，不依赖场景页。
- 自测这两张卡：不要为了看 UI 去刷新/覆盖用户正在跑的场景页；页面可 `fetch topics.json` 后给 `topics['ds.scene.step_target']` 塞 mock value 调 `render(j)` 验 DOM；采集函数用 monkeypatch `UB.get_state`/`_publish` 调 `_collect_step_target()` 验字段。真机位姿用 `/topics.json` 查 `ds.scene.robot_pose.status` 与 `value.file_age_s`。
- 「📨 指令队列」卡片和「🧠 记忆总线 · 全部 Topic」表格已从页面删除；后端接口仍在（`/space/dataspace/topics.json`、`/space/state-space/bus`）。记忆总线（source=memory_bus 的 VEH.* 行）是 8888 进程内表，重启即空，只有 hook 真被调用时才有行——用户问「怎么是空」时先说明这条机制，页面不要再默认放这个空表。
- 🔴 **payload 截断会静默打断页面**：`_json_safe(value, max_chars)` 超出时返回 `{"_truncated":true,...}`，
  页面取 `value.sides` 拿到 None → 轨迹卡片空白。给 wps 补齐 6D 字段后 `ds.scene.trajectory` 约 60KB，8000/40000 都会截断；
  `topics_payload(with_value=True, max_chars=200000)`、dispatch `/topics.json` 同用 200000（默认 120000）；
  上线前查 `'_truncated' in value` 且 `value.sides` 存在，页面里对 `value.sides` 缺失给占位而不是报错。
- 嵌套 dict 字段 (如 `round.steps_per_side={'R':24,'L':24}`) 前端不要 `String(obj)` (显示 `[object Object]`)，
  用 `JSON.stringify`。
- 轨迹数据来自 `ds.scene.trajectory` 的 `value.sides[]`（每项 `{arm, steps:[{i,kind,phase,mod_id,wps:[{n,xyz,grip,rpy_deg,quat_wxyz,tool_axis,yaw_deg}]}]}`）：先按 `arm` 分栏，wps 显示 `n + xyz + rpy`，缺失时整行占位不抛异常。
- 6D 位姿字段口径与 3D 场景航点叠加见 `references/tray-scene-waypoint-overlay.md`。
- 场景页 `action` 常常是空串 (空闲)；场景页连接态用 `page_connected + page_age_s` 判断，断连时不要拿旧动作冒充当前动作。


## 5. 改动与验证流程 (保证现有功能稳定)

1. 备份：`zmax_data/backup_dataspace_<date>/` 拷 `space_memory_bus.py`、`space_scene_cmd.py`、`space_server.py`、`state_space_hooks.json`。
2. 先在副本端口 (如 18890) 用 `ZMAX_SPACE_BASE=http://127.0.0.1:18890` 起同一 `space_server.py --port 18890` 自测；
   采集器若硬编码 8888 会读到另一实例，端口 override 必须支持。
3. 单元级先验单表：`MB.put/get/snapshot`、`CMD.set_page_state/submit(replace)/poll/ack/wait_cmd/snapshot`，
   再断言 `UB._T` 里同时有 state 行与 cmd 行、`state_rows+cmd_rows==records`。
4. 重启 8888 前先查 `arm_state.json`：`pending=0 running=0 busy=false` (无在跑动作) 再 `systemctl restart zmax-space-8888`；
   重启后逐个 curl 老路由 (`/healthz`、`/space/tray/scene`、`/space/state-space/status`、task_plan、yolo.json、skill/exec) + `systemctl --failed`。
5. 端到端队列验证 (不动真机)：浏览器打开 `/space/tray/scene` 让页面心跳上线 →
   `POST /space/skill/exec {"op":"joint","side":"R","q_deg":<home角>,"deg":true,"dur_ms":300,"wait":true}`
   (与 home 同姿不产生运动) → 应 `ok=true, result.status=done`；随后 `topics.json` 里 `ds.scene.cmd.last=done`、
   `ds.scene.arm.derived.R_q_deg` 等于提交值、`scene.arm_state` 与 cmd 行同表可查。
6. 浏览器打开新页面核 JS：snapshot 文本齐全且 `browser_console` 无 js_errors。

## 6. 已知环境观测

- `zmax-ss-canvas-loop` 在本机可能长期 `activating (auto-restart)`：ExecStart 指向 `/home/intel/gsxpu-venv/bin/python` (550C 路径)，
  非本次改动引起；不要把它当回归失败写进汇报，除非用户要求处理。

## 7. 摆盘场景 J1–J6 角度数据链 (被问「这个数据在哪里」按这个答)

- **角度源头在浏览器**: `tools/space_tray_scene_page.py` 的 `SCENE_HTML` 字符串内嵌 JS 里 `ARMS[side].q`（弧度，顺序 J1→J6）。
  `const ARMS = {}` 在 ~1987 行；`buildArm` 1898（`arm={name,q:q.slice(),q0,...}`）；`updateArm` 1879 用 `arm.q` 算 FK 与 `arm.tcp`；
  `setArmQ` 6905 是 J1–J6 点动写入口；`armQ` 6909 是读入口；复位/播放/视觉驱动分别在 3603/3751/4781/4800 等行直接写 `arm.q`。
  Python 调试器断不到这些行（它们在字符串里），只能在浏览器 F12 用 `window.__S.armQ('R' | 'L')` 读。
- **上报**: 场景页每 250ms `POST /space/tray/scene/arm_state`（相对路径 ⇒ 发回所在端口 origin），
  body 带 `R/L` 的 q/tcp 与 `wp`（`window.__WP_GET_CURRENT()` 生成的当前步/实时执行目标 6D 位姿 + paused）；
  `space_server.py:904` → `space_scene_cmd.set_page_state()` → 单表 `space_unified_bus._T` 的 `scene.arm_state` state 行（纯内存，不落盘）；
  `ds.scene.step_target` 从该 page.wp 采集（`ds.scene.step` 仍是旧 `step_state`，两者别混）。
- **数据空间**: 采集器每 1s 用 `space_scene_cmd.snapshot()["page"]` 发布 `ds.scene.arm`（`derived.R_q_deg/L_q_deg`）到同一张表；页面读 `GET /space/dataspace/topics.json`。
- **直接查**: `curl /space/tray/scene/arm_state.json` 看 `page.R.q_deg / page.R.q / page.L.*`；或 `/space/dataspace/topics.json` 里 `topics["ds.scene.arm"].value.derived`，原始行是 `topics["scene.arm_state"].value`。
- **口径**: 这是 Three.js 仿真角度，不是真机真值；8888 重启后内存表清空，场景页会在 250ms 内自动重报补回。
- **多端口坑**: 18890 调试副本的页面只上报 18890；副本服务死了以后旧标签页仍能本地点动（jog 是纯浏览器 FK、不发请求）但 8888 永远收不到。
  采集器可顺带读 18890 的 `arm_state.json`，按 `page.ts` 取更新者并标 `source_port`；页面必须有「场景页已连接/未连接」徽标，
  断连时 `action_text=null` 只保留 `last_action_text`，旧动作不能当当前动作显示。

## 8. 场景页统一机器人对象 (robot.leftArm / robot.rightArm)

- 产品级对象在 `src/lerobot/state_space/scene_robot.py`：`SceneRobot()`（或 `get_runtime().robot`）持有 `leftArm`/`rightArm`（别名 `L`/`R`），方法 `set_q / set_q_deg / jog(joint 1..6, delta_deg) / move_tcp(xyz) / home() / wait_idle / status`，属性 `q / q_deg / tcp`。
- 底层仍是 `POST /space/skill/exec {op:joint|tcp, side, … , wait:true}` → `space_scene_cmd` 队列 → 浏览器场景页 80ms 轮询 `_execSceneCmd` → `_driveQ` → `cmd_ack`；`real_send=false`，只动仿真臂。
- 等待回执依赖场景页在线：先 `GET /space/tray/scene/arm_state.json` 看 `page_connected=true` 且 `page_age_s` 小；否则命令超时（顶层 `ok=false` 且 `result.timeout=true`，没有 `err`）。
- `home()` 先 `GET /space/tray/scene/home` 读已保存默认位姿（`saved=false` 则用 `HOME_Q_DEG`），`POST /space/tray/scene/home` 才是保存。
- HTTP 路由在 `/api/v1/state-space/robot*`（GET 状态/单臂，POST `/robot/arms/{arm}/q|jog|tcp`、`/robot/home`），细节与单测见 `zmax-state-space-architecture` 的 `references/state-space-framework-api.md`。

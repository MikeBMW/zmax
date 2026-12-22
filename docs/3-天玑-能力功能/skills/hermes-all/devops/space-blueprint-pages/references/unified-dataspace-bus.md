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
  - `ds.scene.step` ← `/space/tray/scene/step_state.json`
  - `ds.scene.plan` / `ds.scene.trajectory` ← `/space/plan/task_plan` (摘要 + 逐步 wps)
  - `ds.scene.perception` ← `/space/model/yolo.json` (last_dets/last_counts/last_ts)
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
- 提供过滤框、展开行看完整 JSON、单行复制、复制全部 JSON、暂停刷新、原始 JSON/场景页/画布直链。
- 🔴 **payload 截断会静默打断页面**：`_json_safe(value, max_chars)` 超出时返回 `{"_truncated":true,...}`，
  页面取 `value.sides` 拿到 None → 轨迹卡片空白。改大 `max_chars` (如 40000) 或为派生字段出精简版；
  上线前查 `'_truncated' in value`，并在页面里对 `value.sides` 缺失给占位而不是报错。
- 嵌套 dict 字段 (如 `round.steps_per_side={'R':24,'L':24}`) 前端不要 `String(obj)` (显示 `[object Object]`)，
  用 `JSON.stringify`。
- 页面上的「当前动作」空值时按层次降级：场景页 action → 引擎 action (带龄) → 提示「空闲·场景页已连接」。
- 场景页 `action` 常常是空串 (空闲)，不要用空串覆盖引擎目标；卡片要同时展示引擎 action/目标/右臂 TCP/Δ。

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
  `space_server.py:904` → `space_scene_cmd.set_page_state()` → 单表 `space_unified_bus._T` 的 `scene.arm_state` state 行（纯内存，不落盘）。
- **数据空间**: 采集器每 1s 用 `space_scene_cmd.snapshot()["page"]` 发布 `ds.scene.arm`（`derived.R_q_deg/L_q_deg`）到同一张表；页面读 `GET /space/dataspace/topics.json`。
- **直接查**: `curl /space/tray/scene/arm_state.json` 看 `page.R.q_deg / page.R.q / page.L.*`；或 `/space/dataspace/topics.json` 里 `topics["ds.scene.arm"].value.derived`，原始行是 `topics["scene.arm_state"].value`。
- **口径**: 这是 Three.js 仿真角度，不是真机真值；8888 重启后内存表清空，场景页会在 250ms 内自动重报补回。
- **多端口坑**: 18890 调试副本的页面只上报 18890；副本服务死了以后旧标签页仍能本地点动（jog 是纯浏览器 FK、不发请求）但 8888 永远收不到。
  采集器可顺带读 18890 的 `arm_state.json`，按 `page.ts` 取更新者并标 `source_port`；页面必须有「场景页已连接/未连接」徽标，
  断连时 `action_text=null` 只保留 `last_action_text`，旧动作不能当当前动作显示。

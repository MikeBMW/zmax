# 统一数据空间: 单表总线 + 指令队列 + 实时页/节点 hook

用户要「记忆总线和指令队列统一成一张表 / 所有 topic 一页看 / 节点 hook 读统一数据空间」时直接按这个做。

## 单表设计

- `_T = {id: record}` 是唯一存储, `_TOPIC = {topic: last_state_id}` 只是索引(不是第二份数据)。
- state 行: 同 topic 覆盖保最新(旧行从 `_T` 删); 每条带 `id/topic/kind/ts/ts_iso/source/status/value/meta`。
- cmd 行: 保留状态机 `pending→running→done/error/cancelled` + `result/err` + 时间戳,
  最近 80 条历史; `replace=(kind, side)` 提交时把同键旧 pending 标 cancelled。
- 全表共用一把 `threading.RLock()` 和一个单调递增 `seq`(=记录 id); cmd id 与 state id 同一序列(页面 `since=last.id` 仍单调可用)。
- 旧模块(记忆总线 `space_memory_bus` / 指令队列 `space_scene_cmd`)并入时 **保留原函数名做成薄壳**转调新模块,
  调用方一行不改。不要在两处各存一份再同步。

## 同进程采集线程 (只读真源)

- 挂在已有端口服务内的 daemon 线程: 每 1s 读 场景页状态/指令队列/动作文件/当前步, 每 3s 读 规划与感知(YOLO 状态)。
- 只读文件或本端口已有 GET(loopback), **不在采集器里重算位姿/几何**。
- topic 命名按域分: `ds.scene.action / arm / cmd / step / plan / trajectory / perception / current_action` + `ds.clock`。
- 画布节点 hook 用 compact `GET /space/dataspace/state`; 页面用 `GET /space/dataspace/topics.json`(整表快照)。
- 🔴 **感知框要单独落文件**: `/space/model/yolo.json` 的 `last_dets` 只是数量(int), `last_counts` 也没有框坐标。
  在 `yolo_model_service._scene_vision` 推理成功后把 compact boxes 原子写 `zmax_data/ss_live/yolo_last_boxes.json`
  (`side/cls/conf/bbox_2d/center_mm/yaw_deg/top_z_mm`)；采集器只读该文件取 `side/cls/bbox_2d/center_mm`,
  文件不存在就发 `{"ok":true,"n":0,"boxes":[],"note":"暂无感知结果 (YOLO 尚未被调用)"}`, 不编框。
  注意对缓存帧跑推理会得到新的 ts 但帧是旧的——测试完别把旧帧框当实时展示。

## 数据一致性硬规则

1. 🔴 **record 的 ts = 数据本身时刻**, 不是发布时刻。采集器每秒重发同一份页面上报时若把 ts 写成 now,
   页面显示 `age=0.2s` 而数据实际已 2 分钟 — 假新鲜。用源数据的 `page.ts`(ms/1000) 或文件 mtime 作 ts。
2. 断连/过期时 `status="stale"` 且显式给 `page_connected=false / page_age_s`; 「当前动作」在断连时必须为 null
   (旧值放 `last_action_text`), 页面显示「未连接 — 请打开 <URL>」, 不能把旧 action 文本当实时动作。
3. 读失败如实写 `status="error"` + err, 不冒充旧值; 源头没数据时写 note 说明(如 YOLO calls=0 所以 last_dets 空)。
4. 🔴 **快照截断会让页面静默缺数据**: `max_chars` 必须大于最大 topic(逐步轨迹数组可达 ~28KB), 否则 value 变成
   `{"_truncated":true,...}`, 页面那段 render 读不到 `sides` 就显示「—」而无报错。验收要断言 JSON 里没有 `_truncated`
   且页面区块真有内容(不只是 HTTP 200)。
5. 重启该端口服务会清空内存表: 队列/页面状态/记忆总线节点 topic 全没(磁盘 hook 配置仍在); 重启后需重新 `bus/call`
   预热节点 topic; 重启前先看 `arm_state.json` 的 `pending/running` 和 `page_connected`, 有在跑就别断。

## 节点 hook (如 VEH.5.257)

- `POST /space/state-space/hook {"node_id":"VEH.5.257","service":"/space/dataspace/state","method":"GET","note":...}`
  启用并持久化到 `zmax_data/state_space_hooks.json`。
- 测通: `POST /space/state-space/bus/call {"node_id":...}` → 回值里看 `bus.ok/ms/value_bytes`; 返回的整个 JSON 由 `MB.put`
  写进同一张表(topic=节点号, source=memory_bus), 接口 `GET /space/dataspace/topics.json` 可见。
  ⚠️ 内存总线只在 hook 被调用后才有行、重启 8888 就清空；用户看到「记忆总线是空」会嫌没用,
  页面上的 topic 表已按他要求删掉(数据仍在 topics.json / `/space/state-space/bus`), 不要为此再加一张空表回去。
- 验证 `GET /space/state-space/hooks` 的 `counts.hooked` 增加了 1。

## 页面 (极简实时)

- 页头: 实时徽标 · 场景页连接状态/来源端口 · seq · topics · updated · 暂停/复制全部 JSON/原始 JSON 链接。
  (过滤框与 topic 表后续已按用户「没用就删掉」移除, 页面只留三个数据区块。)
- 首屏「⚡ 当前动作」大卡: 最终字段只有 `动作文本 · 右臂 TCP · 左臂 TCP · 右臂 J1–J6 · 左臂 J1–J6`。
  `busy / driving / 当前指令 / 当前步 / 动作龄 / 引擎 action(src/target/abc/u) / Δ 右臂→目标 / Δ 左臂→目标`
  全部被他逐条点名删掉。`current_action` 派生值里 `tcp_R`/`tcp_L` 成对给; 只给单臂会被追问另一只臂。
  引擎 `ss_live/action.json` 常是几十天前的真机轨迹目标, 与仿真臂 TCP 不同体系, 不要摆到卡片上。
- 感知结果卡(占满整行·左右分栏): 每侧列出 `cls · bbox_2d [x1,y1,x2,y2] · center [x,y,z]`,
  按 `side` 分 `R 臂 / L 臂` 两列、各自滚动; loaded/device/calls/last_counts/last_ts/ckpt 等一律不显示。
- 规划结果卡(占满整行·左右分栏): 原「规划 (task_plan)」摘要卡与「轨迹·当前步」卡合并为一张
  `🧭 规划结果 · 左右手未来轨迹` — 左右两臂并排, 每侧每步 `序号·kind/phase·mod_id` + 该步 wps
  (`approach → pick → lift → over → place → retreat` 的 xyz mm); `round/n_mod/行程/t_s/safe_all/plan_ms/task` 全部删掉。
- 指令队列卡、记忆总线 topic 表、过滤框已删。
- 500ms 轮询 `topics.json?t=...`; 打开即显示, 不需要点击。
- **J1–J6 数值链**: 浏览器场景页 `ARMS[side].q`(弧度, `window.__S.armQ('R'|'L')`) → 250ms POST
  `/space/tray/scene/arm_state` (`R.q_deg`/`L.q_deg`) → 单表 topic `scene.arm_state` → 采集器派生 `ds.scene.arm.derived.R_q_deg`。
  是浏览器仿真角, 不是真机真值; 重启 8888 后内存清空, 场景页 250ms 重报补回。
  用户问「数据在哪里/这个字段啥意思」: 给文件:行号 + 可直接跑的 curl(`arm_state.json` / `topics.json`) + 一句人话解释。
  `window` 是浏览器全局对象不是 DOM(`window.document` 才是 DOM); `armQ` 的 Q = 关节角向量 q(6 个弧度)。
  场景页 Python 文件里 `SCENE_HTML` 字符串(1109 行起)由 `page_bytes()` 原样经 HTTP 吐给浏览器执行,
  Python 断点落在该字符串区间永不命中, 只能在浏览器 F12 Sources 里给 JS 打断点。

## 测试方法 (不动线上页面/不发真机指令)

- 单进程单测统一总线与兼容壳(MB.put/get/snapshot、CMD.submit/poll/ack/wait_cmd/replace、快照 n_topics)。
- 先在调试端口副本(如 18890) 起 `space_server.py --port 18890` 并设 `ZMAX_SPACE_BASE=http://127.0.0.1:18890`,
  curl `/space/dataspace`、`/topics.json`、`/state`、`/tray/scene` 均 200 后, 再 `systemctl restart zmax-space-8888`。
- 真实验收: 用浏览器打开主端口场景页, JS 点动 `window.__S.setArmQ('R',0,0.10)`, 1s 内 `topics.json` 的
  `ds.scene.arm.value.derived.R_q_deg` / `ds.scene.current_action.value.tcp_R` 必须变化;
  提交一条 `POST /space/skill/exec {"op":"joint",... ,"wait":true}` 应 ack done, 且 cmd 行与 state 行在同一张表里。

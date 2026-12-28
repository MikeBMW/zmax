# 场景页「卡住」/ 流程停 / 心跳与角色路由取证

适用：`/space/tray/scene_marvin_900_state`（及同模板场景页）。用户说「卡住了」、页面静止或动着动着不动、runtime 流程停在 `phase=error`。

## 0. 先分清「流程停了」还是「页面卡了」

- 读 `GET /space/state-space/runtime` 的 `job.running / phase / error / log`。`phase=error · scene_state failed: timeout 20.0s waiting for scene page` 的真实含义是 `wait_cmd` 超时：命令已 submit 但没有在 timeout 内被页面 ack，**不等于页面线程死了**。
- 用 `GET /space/tray/scene/beats_all`（全量历史落 `/tmp/zmax_scene_beats.jsonl`）重建时间线：`sid / _ts / mv.n / live{R,L} / stat / dbg`。
  - 3s 心跳连续 = 主线程活着（心跳是 `new Image()` GET，走另一条道，不代表 fetch 正常）。
  - 心跳出现 >4s 缺口 = 主线程被同步 JS 阻塞。
  - `mv.n`（`__MARVIN_FOLLOW` 更新计数）冻结 = 没有任何动画更新。
  - 每拍从十几秒涨到 56～122s 时，看 `live` 停在哪个 stage（`over4/place4/park4…`），那就是在等该段的规划/回包。
  - 现有 `beats_all` `/tmp` 日志每 3s 一行，按 sid 分组的起止时间能直接看出哪一次刷新（新 sid）之后开始变慢。

## 1. 心跳 / 角色口径（`page_connected` 不是二值）

- `GET /space/tray/scene/arm_state.json` → `pages[teacher|student].{page_age_s, page_connected, client, page_seq}`：
  - `page_connected` 要求 `page_t` 在 **3.0s** 内（`space_unified_bus.scene_snapshot` 里写死）；`STICKY_S=30s` 是角色粘性窗口。
  - 页面每 250ms 调一次 `_pushState` POST `/space/tray/scene/arm_state`。同一 client 的推送一定被接受并使 `page_seq+1` ⇒ **`page_seq` 长期不增、`page_age_s` 停在数十秒 = 页面侧 `_postBusy` 卡住（一次 POST 悬挂后所有后续都 `if(_postBusy) return`）**；先 curl 同端点（`ack_cmd` / `arm_state.json` 都是毫秒级）证伪「服务器慢」。
- `poll_cmd` 只把命令发给 client == `pages[role].client` 且 lane 匹配的页面，否则返回 None。所以「命令 pending 不 ack」时先查 `pages[role].client` 是不是当前用户页的 client。
- 角色分配：teacher 槽被可见且新鲜的页面占住时，新页面（不带 `?role=`）会被派成 `student`（被动只读，页面顶部红条「本页是副场景页」）；状态页 `IS_STATE_PAGE` 默认 `role=teacher`，不要在模板里改掉这个默认。
- rt_version 低的老 build 页不能从新页抢走角色，但**会一直发 3s 心跳并持续吃 GPU**；`beats_all` 里 build 戳不同的老 sid 还在更新 = 用户浏览器里还开着旧标签，让用户关掉它再诊断。

## 2. 不要用 Hermes 浏览器去开真实场景页

- `browser_*` 工具是独立实例（常停在 `about:blank`）；把它导航到真实 URL 会注册成第二个 page client：teacher 槽 stale 时它会抢走角色，runtime 的命令就发给一个用户看不见的页。取证只用 `curl` + 用户页上报的 beats / arm_state。
- 页面内 `window.__QJUMPS/__PUSHST/__SRV_TRAJ_LAST` 拿不到就加进心跳 `dbg` 上报，不要试图 CDP 注入用户页（用户 snap Chromium 没开 debug 端口）。

## 3. 治本改造（模板层，热加载即生效）

- `_post(url, body, ms)` 用 `AbortController` 加超时（默认 8s；`_pushState` 用 2.5s）：任一 POST 悬挂不再永久占住 `_postBusy`；`_pushState` 失败记录 `__PUSHST={ok,ms,err,at}` 并 `return`，`finally` 必须清 `_postBusy`。
- `_pollCmd`：cmd.json fetch 加 2.5s 超时；`LAST` 加 `busyAt`，`busy` 超过 6s 强制复位并 `window.__POLLSTUCK++`（一条未 ack 的指令会堵死后面所有指令）。
- 心跳 `dbg` 字段（3s 上报，无需新端点）：`tickHz`(Web Worker tick 频率) / `beatGap`(心跳漂移) / `pushMs` / `pushAge` / `pushIgn` / `pushErr` / `postBusy` / `pollBusy` / `pollStuck` / `role` / `passive` / `hmi` / `vis` / `cli` / `ap`、`st`(最近一次 alt 规划 / arm_traj 的 ms,ok,err)。改模板后只需用户 Ctrl+Shift+R（或点「载入新版」），不必重启 8888。
- 状态页的 `setTimeout/setInterval/requestAnimationFrame` 被 Web Worker ticker 覆盖（16ms 一 tick）：心跳每 3s 准时只证明 scheduler 活着，不证明 fetch 正常；反过来 `requestAnimationFrame` 也被覆盖，别用 `document.hidden` 判断是否在跑。

## 4. 服务器侧实时探针（不用碰用户页）

- 反复轮询 `GET /space/plan/health`：`calls` 增长、`last_kind`、`last.ms`。`task_plan` 正常 4～10ms；若出现 1～2s 是并发预览/引擎在算；`arm_batch`/`arm_traj` 的 `ms` 能区分「服务端规划慢」还是「浏览器往返慢」。
- `ss -tn state established '( sport = :8888 )'` 看连接/队列：Recv-Q 0 且自测 curl 毫秒级 ⇒ 排除服务端卡死；`/proc/<pid>/status` Threads 数不涨 ⇒ 无线程泄漏。
- `ss_engine_loop`(10Hz L4) 与 space_server 共用同一块 GPU（`nvidia-smi` 常 100%）：GPU 竞争会拖慢页面 WebGL 渲染，别把渲染卡误判成 IK/规划慢。

## 5. 恢复与自动接管（流程停在 error 时）

- 页面还是旧 JS 或状态已坏时，重起流程前必须先让用户刷新一次页面（刷新复位场景，不需手动重开）；同一次坏状态不要反复重试同一流程。
- 可挂后台轮询脚本（`background=true, notify=true`）：记录当前 sid 集合 → 发现新 sid 且 `dbg.pushAge<8` 且 `dbg.role=='teacher'` → `POST /space/state-space/runtime/flow {fusion:true,fusion_mode:"rule",model_per_tray:0,max_steps:420}` → 每 8s 打印 steps/trays/mv/pushMs/pushAge/tickHz，`job.running` 变 False 就打印最后日志退出。

# 状态空间 进程内记忆总线 (space_memory_bus)

## 定位
`/space/state-space` 作为整体软件框架的共享层：节点 hook 求值 → 结果按 node_id 存 8888 space_server 进程内 dict → 下游节点按画布 links 从总线取上游值。8888 是 `ThreadingHTTPServer` 单进程多线程，模块 import 后全局共享，RLock 保护 + 深拷贝视图。

## 实现位置
tools/space_memory_bus.py（总线 + 三类 hook 调用 + 同进程适配器）与 tools/space_state_space_service.py（API + 主链写总线 + run_hooked）。

## 三个 hook 点
- kind=service：`service` = /space/... 语义路径，可选 `endpoint` 指向具体接口。`_inproc_call()` 有适配器的（manifold.dispatch / plan task_plan·task_ik·precision_api / skill precision_api / tray scene_payload）直接 import 调 Python 函数，transport 记 `inproc`；没适配的（yolo_vision 走 8899 worker 或子进程）走 loopback HTTP，transport 记 `http-loopback`。绝不把跨进程 hook 标 inproc。
- kind=function：`target='module:func'`，无参函数 `fn()`，有位置参数 `fn(inputs)`。
- kind=db：`target`/`db` 为 sqlite 路径（缺省 data/database/zmax/zmax_engineering.db），`sql` 只允许 SELECT/WITH/PRAGMA/EXPLAIN 单句，`mode=ro` URI 只读打开。

## API
- GET  /space/state-space/bus.json           总线快照（preview + ts/age_s/kind/transport/ok/err/inputs_from/calls/seq）
- POST /space/state-space/bus/call {node_id}  单节点按 hook 算一次 → 写总线（inputs 缺省按 links 从总线取上游）
- POST /space/state-space/bus/values {node_id,max_chars} 取某节点总线值
- POST /space/state-space/bus/clear {node_id?}
- POST /space/state-space/run_hooked           按 links 拓扑跑全部已启用 hook（主链 6 节点走多步 pipeline）
- POST /space/state-space/hook {node_id, kind, service|target, endpoint?, sql?, note} → 校验后持久化 zmax_data/state_space_hooks.json

## 已验证事实（真数据）
`run_hooked` 全链 3.7s ok：VEH.5.501 scene inproc 216ms → VEH.5.252 yolo http-loopback 3458ms → VEH.5.261 plan inproc 4.6ms → VEH.5.267 ik inproc 1.1ms → VEH.5.435 manifold inproc 2.9ms(corridor cor_ba6816d0 valid) → VEH.5.270 precision 0.3ms。总线 6 条，每条 transport/ok/ms/age_s/inputs_from 齐全；_run_load 用 vis=None 从总线读 YOLO 结果（证明下游真消费总线）。

## 坑
- 重启 8888 会清空总线（内存态）；看板要显示 age_s，消费方可按 max_age_s 过期判据取用。
- 场景 scene 值 ~146KB、plan ~88KB，能存但 snapshot 只给 preview；取全值用 /bus/values 带 max_chars。
- 通用 service hook 单调用只把上游塞到 body `_bus_upstream`；各服务契约不同（task_plan 要 occ/n/src），主链 6 节点的输入映射在 _run_load 里硬编码，别指望通用自动映射。
- space_server `do_GET` 只把 path 传给 dispatch_get（query 被剥）；带参用 POST。
- 改前先 python3 编译 + 提取 <script> 跑 node --check，再 systemctl restart zmax-space-8888；页面模板字符串是 import 时加载的，改按钮 HTML 后必须重启并 `curl | grep '<新按钮id>'` 验证，否则旧 HTML 仍被服务。

## 总调度 (VEH.5.522) 与动作执行器 (VEH.5.271) — 场景页在线是前提

- 角色分工：522 = `/space/skill/orchestrate` 编排 
  （`{task:'auto'|'vision'|'red'|'green'|'all', limit, wait, timeout}`，落盘 `zmax_data/state_space_orchestrator_last.json` 的 `stages[]` 带真实 wall-clock ms）；271 = `/space/skill/exec` 把指令经场景页轮询通道 `/space/tray/scene/cmd.json?since=N`（页面回 `POST cmd_ack`、心跳 `arm_state`）交给浏览器 Three.js 场景。
- 🔴 **GET hook 必须无副作用**：522/271 的 GET 只回状态/最近结果；动作只走显式 POST。GET 若触发动作，画布刷新/看板探测就会误动臂。
- 🔴 **被驱动的场景页必须保持打开**：executor 状态看 `scene_connected`/`page_age_s`；从场景页进入状态空间必须 `window.open('/space/state-space','_blank')` 新标签（或 target=_blank），同标签导航会杀掉场景页轮询，522 找不到可驱动目标。
- 🔴 **场景未连接要快速失败**：POST `/space/skill/orchestrate` 开跑前查 `executor.status_payload().scene_connected`，为 False 直接返回 `ok:false` + “先打开 /space/tray/scene 并保持在线”，不要启动线程空等到超时。
- 状态空间页的自动调度按钮 = `POST /space/skill/orchestrate {task:'auto',limit:1}`（默认每侧 1 红 + 1 绿）；场景页的“状态空间”按钮 = 新标签链接，两处都只是入口，不是打开页面就自动执行。
- 真实口径：`limit:1` 自动链路（视觉引导 6.708s → 红环上料 22.347s → 绿环上料翻面 25.953s）合计 55.007s / 4 件（单循环 261.8 件/时）；`real_send=False`，只驱场景，不代表真机控制。
- 🐛 **`do_GET` 里局部 `import os` 会让前面新路由报 UnboundLocalError**：函数后部有局部 import 时，前面 handler 用 `os` 会被当局部变量；把 import 提到模块级或写成 `import os as _os`。新增路由后逐个 curl 实测 200，不能只看 py_compile。

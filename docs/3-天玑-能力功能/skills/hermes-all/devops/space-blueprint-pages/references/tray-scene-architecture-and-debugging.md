# /space/tray/scene 场景页：架构、数据流、调试与 VEH.5.271 消歧

行号是当前 `tools/space_tray_scene_page.py` 的锚点（随改版漂移，以符号名/grep 为准）。

## 文件分段（单文件 ~8040 行）
- 1–1108 行：Python 后端。真源 `scene_payload()`(161)、`_side_plan()`(520–711)、`plan_payload()`(715)、`corridor_*`(735+)。
  - 真源：8797 `/api/place_cells`（`place_cells()`, 30s 缓存，取不到直接报错不造数）、8797 `/api/urdf`、`zmax_data/ss_live/ar_mj_q.json`、`zmax_data/space_tray_scene_home.json`、各页 SPEC（space_tray_page/space_pan_page/space_cart_page/space_table_page/space_rack_page）。
- 1109–7976 行：`SCENE_HTML = r"""…"""` 一整个字符串（CSS ~102 行 + markup ~73 行 + JS ~6686 行，235 个函数、41 处 fetch）。**这段是字符串不是 Python 代码**。
- 7977–8040 行：出口 `page_bytes/scene_bytes/plan_bytes/ik_bytes/three_js_bytes` + `__main__` 自检（`assert pl["n"] == 24` 已过期，实跑 n=114，别信）。
- `ik_bytes()` 优先读预解缓存 `zmax_data/space_tray_scene_ik.json`，不在 HTTP 里现解。
- 路由在 `space_server.py`：`/space/tray/scene`→page_bytes；`/scene.json`；`/plan.json`；`/ik.json`；`/three.module.js`（本机 `tools/three.module.js` r160）；`/exec_corridor` `/exec_correct`；`/intact_action`→space_intact_bridge；`/smolvla_action`→space_smolvla_bridge；`/cmd.json` `/cmd_ack` `/arm_state`→space_scene_cmd。

## 页面三段调用关系（用户点名这个框架）
1) 数据从哪来：`scene_payload()` 拼 `scene.json`（每对象带 src 自证）；`plan_payload()` 左右各一份 steps+wps+t_s；IK 走预解缓存。
2) 页面怎么画：1288 引 three(r160) → 1302 fetch scene.json → 1309 WebGLRenderer → 1321–1328 相机/灯光 → 1332 材质 → 1351–2087 建景（全部 Box/Cylinder 按 SPEC 毫米手画，无模型文件）；`armPoints()` 1873 / `updateArm()` 1879（6 轴 FK→8 链点）/ `draw()` 6483（按 `_RL` fps 节流）；播放 `applyPlan`→kf 推进。
3) 动作怎么下发（入口最后都收口到 `arm.q → updateArm → draw`）：
   - J1–J6 点动：1262 按钮 `data-i/data-s` → 6975 绑定（pointerdown 立即一步，280ms 后每 90ms 连发）→ `jog()` 6972（stopPlay+setArmQ）→ `__S.setArmQ` 6905（`a.q[i]+=d`→updateArm→draw）→ `fmt()` 6964 写 `#jv*`/`#jtcp`。无 fetch、不走 IK、不下发真机；`_pushState` 250ms 心跳 POST `/arm_state`。
   - 播放计划：tick 改 arm.q；每步 `execPrefetchSide` 2125→POST `/exec_corridor`；每拍 `execCorrectTick` 2161→POST `/exec_correct`。
   - 模型在环：`runIntactLoad` 7641 / `runModelLoad` 7477 → POST `/intact_action`、`/smolvla_action` → `_intactStep` 7355 / smolvla 7452 → `_driveQ(side,qGoal,ms)` 7083 插值。
   - 外部指令：`_pollCmd` 7931/7935 每 80ms GET `cmd.json?since&client` → `_execSceneCmd` 7795 分发 → cmd_ack running/done/error 7942/7948；`_pushState` 7954–7968 每 250ms。
   - 边界：全部 `real_send=False` 浏览器仿真；真机走 8793 授权。

## 状态空间 → 仿真臂 的指令通道（全在 8888 进程内）
- `tools/space_scene_cmd.py`：队列在 **8888 进程内存**（`_CMDS/_ORDER`），`submit(kind, replace=(kind,side))` 取消同侧旧 pending 防积压；`poll(since, client)` 只发给粘性 active client（`STICKY_S=3s`）防多标签抢指令；状态 pending→running→done/error。
- `tools/space_exec_service.py`（自称 VEH.5.271 动作执行器，**8888 进程模块**，不监听端口、不在状态空间进程里）：路由 `POST /space/skill/exec`，`op=joint(q/q_deg,dur_ms)`、`tcp(xyz mm 世界,dur_ms)`、`action(vision|load_red|load_green|load_model|load_intact|stop|reset,limit)`；调 CMD.submit 入队；`wait:1` 用 CMD.wait_cmd 等回执；`real_send=False`。
- `tools/space_orchestrator_service.py`（VEH.5.522 总调度，同 8888 进程）：序列（视觉→上料→翻面/模型摆盘）→ 本地 POST `/space/skill/exec` `{op:action, action, wait:true}`；端点 `/space/skill/orchestrate`；最近记录 `zmax_data/state_space_orchestrator_last.json`。
- 指令 kind：joint / tcp（IK 最多重试 3 次，残差 >6mm 拒）/ action / nav；页面 `PLAY.on/REDLOAD.on/FLIPLOAD.on/NAV_BUSY` 时抛 `scene busy` 回 error（不抢占）。
- 回执闭环：cmd_ack(result) 给调用方；250ms `arm_state` 报 `{R:{q,tcp},L:{q,tcp},busy,action}` → `GET /space/tray/scene/arm_state.json` 当状态真值。
- 重启 8888 服务 = 队列与执行器 STATE 清空、在等指令丢失；状态空间进程不受影响。

## VEH.5.271 同名消歧（画布节点 ≠ 8888 服务）
- 画布节点 VEH.5.271「⚙️ 动作执行器 (L2 收口 · 授权/闸/到位)」：契约 `src/lerobot/middleware/nodes/n_l2.py`（in1←5.267、in2←5.264、in3←5.424；out1→5.277 机器人执行器、out2→5.262；话题 `ss.node.VEH.5.271.<port>`；`ctx[port]={value,age_s,fresh}`；`PURE=False` ⇒ compute 只直通）。实现 `n_exec` → `src/lerobot/engineering/nodes/exec_dispatch_impl.py`：只读 `zmax_data/ss_live/exec_state.json` + `exec_events.jsonl` 尾 3 行，绝不下发。
- 总线交互（统一执行器 `tools/space_state_space_service.py` `run_hooked()` 1246）：enabled/hooked 节点按 links 拓扑 → `MB.upstream_values(links,nid)` → `MB.call_hook(entry,nid,inputs=ups)` → `MB.put(value, inputs_from)` → `executor_last.json` 供页面高亮。
- `zmax_data/state_space_hooks.json` 里 VEH.5.271 存的是 `state=enabled, service=/space/skill/exec, method=GET`（状态探针，`consumes=[]`）；真正驱动仿真臂的动作来自 VEH.5.522 总调度或外部 POST `/space/skill/exec`，不经过节点的 out1/out2。
- 下游 VEH.5.277 机器人执行器（`n_executor.py`，impl `ss_act`→`robot_actuator_impl.py`）：in1 来自 5.180/5.271/5.507，out1→5.278；画布每拍只读回执，显式 `ctx["dispatch_segs"]` 才 `exec.contract.dispatch` → FIFO → l2_daemon → 真机。
- 回答数据流前先声明 scope 与进程归属：别把 8888 的 `space_exec_service` 说成跑在状态空间进程里，也别把画布节点 VEH.5.271 说成每拍会驱动仿真臂。

## 断点调试（VSCode Python debugger）
- 断点只在 1109 行前 / 7977 行后的 Python 生效；落在 SCENE_HTML 字符串里的行永远不会命中。先用脚本找 `SCENE_HTML` 起止行确认断点在字符串外。
- 浏览器打开页面只走 `scene_payload()`(161)；`plan_payload()`(715) 必须 GET `/plan.json`（或点会请求它的按钮）才执行 → 用 `curl http://127.0.0.1:18890/space/tray/scene/plan.json` 触发。
- 判定是否停在断点：debugpy 命中断点会挂起进程**所有线程**，连 `/healthz` 也超时（curl `code:000`）就是已停住的证据；VSCode 左侧高亮该行并显示局部变量。
- 调试副本另起 18890 端口（`space_server.py --port 18890`，同 gui-venv311 解释器）不动常驻 8888；VSCode 配置在 `.vscode/launch.json`。

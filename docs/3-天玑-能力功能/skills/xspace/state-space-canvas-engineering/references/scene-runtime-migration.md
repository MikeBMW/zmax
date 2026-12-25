# 场景执行迁移 (scene_marvin_900 → 状态空间后端运行时)

## 架构分工
- 状态空间后端 `tools/space_scene_runtime.py` 持流程状态机/盘序决策/证据；scene_marvin_900 页面只做 Three.js 渲染 + 单步动作执行器，经既有 `space_scene_cmd` 指令通道通讯。
- 不新开端口：全部在 8888 `/space/state-space/runtime` 下。
- API：
  - `GET /space/state-space/runtime` → 状态/最近动作/场景页连接 `page.client`/`rt_version`/`page_age_s`。
  - `POST /space/state-space/runtime/action {action,...}` → 单步动作。
  - `POST /space/state-space/runtime/flow {dry_run?, max_trays?, max_steps?, skip_vision?}` → 后端 7 盘自动流程（红4→绿2→黄1，后台线程，轮询 `/runtime` 看 job/log）。
  - `POST /space/state-space/runtime/stop {}` → 停 flow 并给场景发 stop。
  - `POST /space/state-space/run {stage: scene_state|tray_swap|handover|toolchange|prepare_yellow|alt_piece|dual_arm|flow_all|teacher_loop|student_learn|teacher|student|action|reset}` 同一入口。

## 动作集
- 场景页 `_execSceneCmd` 新增 `scene_state`（tray_busy/tray_full/tray_ring/empty_pans/tools/state）、`alt_piece {kind}`、`tray_swap`、`prepare_yellow`、`teacher_start/stop`、`student_start/stop`。
- `space_exec_service` 白名单必须同步加这些 action；否则返回 `unknown action: ...`。
- ⚠️ `space_scene_cmd.submit(kind, ...)` 第一个形参名就是 `kind`，动作参数不能再用 `kind=`，改 `piece_kind=`；场景页用 `c.piece_kind||c.kind||c.ring`。

## 多场景页/旧页粘性坑
- 场景页 heartbeat 带 `rt_version:2`；`space_unified_bus.set_page_state` 只允许更高 rt_version 接管，低版本页永远不能抢回。
- 同版本粘性窗口 `STICKY_S=30.0`（原 3s 会在仿真同步计算 >3s 时被旧页偷走指令，wait 报 `stale: scene page client changed/reloaded`）。
- 场景页崩溃/切走时心跳 age >10s，runtime 直接报“场景页未连接”，避免等到硬超时。

## 验证步骤
1. `cd tools && ../gui-venv311/bin/python -m py_compile space_scene_runtime.py space_state_space_service.py space_exec_service.py space_tray_scene_page.py space_unified_bus.py`
2. 提取 `<script>` `node --check`；重启 `zmax-space-8888`。
3. 浏览器打开 `/space/tray/scene_marvin_900?rt=N` 等 5s，`GET /runtime` 确认 `scene_connected:true`、`page.rt_version:2`、`page_age_s<1`。
4. `POST /run {"stage":"scene_state"}` 读 tray 0/30、tools。
5. `POST /runtime/flow {"dry_run":true}` 验盘序；`POST /runtime/flow {"max_steps":1,"max_trays":1}` 实跑一拍（约 25s：vision+alt_piece，tray_busy 5/30，job phase done ok true，error=max_steps reached）；结束后 `POST /run {"stage":"reset"}` 复位。
6. 证据文件：`zmax_data/state_space/scene_runtime.json`。

## 页面按钮 ≠ 状态空间入口（先分清谁真在训练）
- 场景页「教师 / 学生」按钮是页面本地入口：学生按钮直接 POST `/space/tray/scene/student_learn` 拉子进程 `student_learn_scene.py` 训练；教师按钮在**本页**起 `teacherLoop` 并向 `/space/tray/scene/teacher_record` 写 `zmax_data/scene_student/teacher.jsonl`。这两个动作不会改变 `/space/state-space/runtime` 的 `job`——runtime 仍 `running:false/job_id:0/phase:idle`，不能据此判断“没训练”。
- 状态空间启动训练必须走自己的入口：`POST /space/state-space/run {"stage":"student_learn"}` 或 `/runtime/action {"action":"student_start"}`；`teacher_loop` 走 `/runtime/flow` 后端 7 盘流程，而不是页面教师按钮。
- 多标签页只跟踪**一个活动页心跳**（`rt_version` 最高/粘性客户端）；另一个标签的教师状态不会上报，所以“一页教师 + 一页学生”时后端只能看到学生页。教师页后台标签的动画/采样可能停掉，`teacher.jsonl` mtime 不更新即没有新教师样本进来；要教师持续供数就用同一活动页或让教师采集走服务端。
- 判“真的在训练”的证据链：`GET /space/tray/scene/student_status`（state/stage/msg/pid/job_id/progress）→ `ps -eo pid,cmd | grep student_learn_scene.py` → `zmax_data/scene_student/status.json` 与 `train.log` → `stat zmax_data/scene_student/teacher.jsonl`（教师样本 mtime/counts）。回答用户时把“状态空间 job idle”与“场景页学生进程在跑”分开说清。

## 当前边界
- 已后端化：7 盘自动循环编排、盘序/颜色锁/换盘触发、换盘/换夹/上料动作下发、视觉引导触发、状态/日志/证据。
- 场景页仍保留教师/学生旧按钮（页面本地启停）；状态空间可经 `teacher/student/student_learn` 动作启停/触发学生训练；单步仿真动画与 `runAltPiece/runTraySwap/prepareYellowPans` 实现仍在场景页执行器内部。

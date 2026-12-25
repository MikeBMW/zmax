# 场景执行迁移 (scene_marvin_900 → 状态空间后端运行时)

## 架构分工
- 状态空间后端 `tools/space_scene_runtime.py` 持流程状态机/盘序决策/证据；scene_marvin_900 页面只做 Three.js 渲染 + 单步动作执行器，经既有 `space_scene_cmd` 指令通道通讯。
- 不新开端口：全部在 8888 `/space/state-space/runtime` 下。
- API：
  - `GET /space/state-space/runtime` → 状态/最近动作/场景页连接 `page.client`/`rt_version`/`page_age_s`。
  - `POST /space/state-space/runtime/action {action,...}` → 单步动作。
  - `POST /space/state-space/runtime/flow {dry_run?, max_trays?, max_steps?, skip_vision?}` → 后端 7 盘自动流程（红4→绿2→黄1，后台线程，轮询 `/runtime` 看 job/log）。
  - `POST /space/state-space/runtime/trigger {mode: teacher|student, op: toggle|start|stop}` → 状态空间训练接管（场景页「教师/学生」按钮的 target）；teacher=启动后端 7 盘流程+`record_start/record_stop`，student=状态空间做学生训练循环（自动预热→`space_scene_student.start_learn`→轮询→可选闭环→下一轮）。
  - `POST /space/state-space/runtime/student/start|stop` → 学生训练循环直接入口。
  - `POST /space/state-space/runtime/stop {}` → 停 flow 并给场景发 stop。
  - `POST /space/state-space/run {stage: scene_state|tray_swap|handover|toolchange|prepare_yellow|alt_piece|dual_arm|flow_all|teacher_loop|student_learn|teacher|student|action|reset}` 同一入口（teacher/student 阶段走 trigger，不再点页面按钮）。

## 动作集
- 场景页 `_execSceneCmd` 新增 `scene_state`（tray_busy/tray_full/tray_ring/empty_pans/tools/state）、`alt_piece {kind}`、`tray_swap`、`prepare_yellow`、`record_start`/`record_stop`（教师轨迹记录开关+写盘）、`student_cycle`（学生闭环演示）、`teacher_start/stop`、`student_start/stop`。
- `space_exec_service` 白名单必须同步加这些 action；否则返回 `unknown action: ...`。
- ⚠️ `space_scene_cmd.submit(kind, ...)` 第一个形参名就是 `kind`，动作参数不能再用 `kind=`，改 `piece_kind=`；场景页用 `c.piece_kind||c.kind||c.ring`。

## 多场景页/旧页粘性坑
- 场景页 heartbeat 带 `rt_version:3`；`space_unified_bus.set_page_state` 只允许更高 rt_version 接管，低版本页永远不能抢回。
- 同版本粘性窗口 `STICKY_S=30.0`（原 3s 会在仿真同步计算 >3s 时被旧页偷走指令，wait 报 `stale: scene page client changed/reloaded`）。
- 多标签执行权：页面 `visibilitychange`/`pagehide` 会发 `visible:false` 心跳，服务端把当前执行页标为 hidden（不再算 connected），当前可见的另一个 scene 页可立即接手；被动页收到 `ignored` 响应后顶部红条“副场景页只读”并禁用教师/学生按钮；trigger 带 `client`，与当前 active client 不一致直接拒绝。切换标签页期间若正好有 running 动作，active client 变更仍会把该 cmd 标 `stale: scene page client changed/reloaded` ⇒ **流程运行中不要切场景页标签**。
- 场景页崩溃/切走时心跳 age >10s，runtime 直接报“场景页未连接”，避免等到硬超时。
- **双页双通道 (教师/学生同时看)**: `space_unified_bus` 维护 `_PAGES={teacher,student}`，每条 cmd 带 `lane`；页面 heartbeat 带 `role`（URL `?role=teacher|student`，没带则自动补位：同一 client 已占角色固定，第一页教师、第二页学生）。`poll_cmd(role)` 只给对应 lane；单页无 student 页时 student lane 回落到教师页。`space_scene_runtime._lanes_separate()` 为真时教师 flow 与学生训练不再互斥、可并行；`run_action(..., lane=)` 决定通道（`student_cycle` 自动 student lane）。**必须两个并排可见的窗口**：后台标签 rAF/定时器暂停、心跳 visible=false 会被判未连接；同角色第二个可见页才是红条副读页。
- 单角色粘性/执行权：同角色 `_PAGES[role]` 只允许一个 active client，旧版本 (低 rt_version) 永远不能抢新页；同角色第二个可见标签被 `ignored: another active scene page is alive (sticky client)` 拒绝并显示红条副页 + 禁用按钮；同角色切换标签仍会把该 lane running cmd 标 `stale: scene page client changed/reloaded`。
- 僵尸子进程坑：`SIGTERM` 后 `student_learn_scene.py` 可能变 Z 态，`os.kill(pid,0)` 仍成功会误判 running（`start_learn` 返回 already 不启动）；`_pid_alive` 必须读 `/proc/<pid>/stat` 判 Z/X 并尝试 `waitpid(WNOHANG)`。

## 验证步骤
1. `cd tools && ../gui-venv311/bin/python -m py_compile space_scene_runtime.py space_state_space_service.py space_exec_service.py space_tray_scene_page.py space_unified_bus.py`
2. 提取 `<script>` `node --check`；重启 `zmax-space-8888`。
3. 浏览器打开 `/space/tray/scene_marvin_900?rt=N` 等 5s，`GET /runtime` 确认 `scene_connected:true`、`page.rt_version:2`、`page_age_s<1`。
4. `POST /run {"stage":"scene_state"}` 读 tray 0/30、tools。
5. `POST /runtime/flow {"dry_run":true}` 验盘序；`POST /runtime/flow {"max_steps":1,"max_trays":1}` 实跑一拍（约 25s：vision+alt_piece，tray_busy 5/30，job phase done ok true，error=max_steps reached）；结束后 `POST /run {"stage":"reset"}` 复位。
6. 证据文件：`zmax_data/state_space/scene_runtime.json`。

## 训练接管（场景页按钮 → 状态空间后台）
- 场景页 `#bTeacher` / `#bStudent` 的 onclick 现在只做 `POST /space/state-space/runtime/trigger {mode, op:'toggle', source:'scene_page'}`；页面每 1s 轮询 `/runtime` 同步按钮文案（教师/停止教师、学生/停止学生）与 loss 面板。多标签/后台页也能触发，不再依赖页面本地 `teacherLoop`/`studentLearn` 存活（本地旧函数保留兼容，但 bootTeacher 不再自动续跑本地循环）。
- 状态空间教师通道：`_JOB.task=teacher`，`_flow_worker` 开头发 `record_start`，结束/异常/停止在 `finally` 发 `record_stop` 写盘（`record` 字段存结果）；trigger 二次点击=stop_flow（置 stop_requested + 发场景 stop，等当前场景动作结束→record_stop；实测停在 87s 长上料动作要等它结束）。
- 状态空间学生通道：独立 `_STUDENT_JOB`；`_student_worker` 首次启动先 POST 8888 进程内 `/space/model/api/{smolvla,intact}/warmup`（SmolVLA 必须成功，INTACT 失败只记日志继续）→ `space_scene_student.start_learn` → 每 1s 轮询 status → 一轮完成后按 `cycle` 走 `student_cycle` → 自动下一轮（`max_rounds` 可限轮；`stop_student` 置 stop_requested + SIGTERM 子进程）。
- **教师/学生必须互斥**（与旧页面本地逻辑一致）：学生训练运行中 `start_flow` 拒绝（"先点停止学生再开教师流程"）；点学生触发时若教师流程在跑，`start_student` 自动 `stop_flow(abort_scene=True)`，学生 worker 先 `waiting_teacher` 等教师流程停+`record_stop` 写盘完成（默认最多 300s）再预热/读样本；学生每轮 `student_cycle` 若发现教师仍运行则跳过，避免抢同一场景页执行器。
- `/runtime` 返回 `job/teacher_job + student_job + teacher_running/student_running + learn` 摘要；`running` = 任一通道在跑。

## 并发与状态坑（必记）
- `space_scene_student._write_status` 临时文件名必须唯一（`pid.threadid.time_ns`）：并发 `learn_status()` 同时写同一 `.tmp.<pid>` 会 `FileNotFoundError`，把学生 job 直接打 error。
- `learn_status()` 只读检测进程死亡，**绝不回写 status.json**：否则并发的 status 轮询会把旧 job 的 error 覆盖到新启动的 running 状态。
- 学生 worker 轮询看到 `state=error` 时要核对 `ls.job_id == 当前 start_learn 返回的 job_id`；不等就是上一轮旧 status，继续等子进程写出自己的状态。
- 8888 是单进程含 YOLO/SmolVLA/INTACT 模型：重启后模型 `loaded:false`，直接启动 `student_learn_scene.py` 会报 `模型未加载 — 先 POST /warmup`；必须在启动学生学习前预热。
- 性能坑：`space_scene_student.learn_status()` 默认 `_counts()` 逐行解析 35MB `teacher.jsonl` 实测 ~6s/次；runtime 1s 轮询会把 8888 拖到 `/runtime` 响应 6s、训练 `/stage/encode` 饿死。状态轮询/worker 必须用 `learn_status(fast=True)`（不扫 counts）；`_counts_cached()` 按 (mtime,size) 缓存 30s 给 `/student_status` 默认接口；页面 poll 走 `/space/tray/scene/student_status?fast=1`。修后 `/runtime` ~0.01s。
- INTACT 进程内预热已可正常加载：`tools/intact_inproc_libs/stable_pretraining/backbone/utils.py` 需含 `vit_hf`；`stable_pretraining/__init__.py` 的 `OmegaConf.register_new_resolver("eval", eval)` 必须 `try/except ValueError: pass`（8888 单进程共用 resolver，重复注册会抛错）；`intact_model_service` 加载期 `torch.set_default_dtype(float32)` 并在 `finally` 还原。验证 `/space/model/api/intact/warmup` ok True (~4s) 且 `/stage/encode` 可返回；学生 warmup 仍保留失败不致命分支。

## 自备数据 + INTACT/SmolVLA 自主训练（实测口径）
- 数据必须由状态空间自己跑教师轨迹采集（`teacher.jsonl` + `images/` + `emb_cache_*`），不要要求人工点页面；训练入口 `POST /space/state-space/runtime/student/start`（body 可带 `left_epochs/right_epochs/max_samples/max_rounds/cycle/skip_warmup`）。纯后端训练加 `{"cycle":false}`：`start_student` 只在 `cycle:true` 时强制检查 student 场景页连接。
- 嵌入缓存优先：`student_learn_scene.load_teacher_rows` 选帧时若已带 SmolVLA cache 的教师帧 >=60% `max_rows` 就直接用这些帧，不再为了凑数重编码。SmolVLA 单图编码实测 ~3.7s（6 张 batch ~13s），先把 INTACT cache 用 `/stage/encode` 12 张一批补齐（1140 张 ~13s），否则 `missing` 会显示左右各缺上千条。缓存命中后训练可不加载模型服务：可先 `/reset` 释放 8888 的 GPU 显存，再带 `skip_warmup:true` 启动训练；`train_left`/`train_right` 结束会通过 `/reset`+`/warmup` 重新加载新权重（日志 `RELOAD_OK`）。
- 实测量级：左 SmolVLA 1139 行×12 epoch / 右 INTACT 1133 行×8 epoch 共 63.2s（右 LoRA 8 层 70,528 参数）；验证按 episode 留出仅 22 行，数字只作相对提升证据（左 tcp_err 57.94→40.52mm，右 MAE 8.41→3.53°，grip 0.50→0.82 / 0.59→0.91），不能当作闭环精度承诺。

## 模型在环 7 盘（SmolVLA+INTACT 混合）
- 场景页新增 `model_piece {kind:red|green}` 动作（白名单同时加 `space_exec_service`/`space_scene_runtime`，`DEFAULT_TIMEOUT` 600s；`space_scene_runtime/spec` 的 `_normalize` 允许 `model_piece`）。页面 `runModelAltPiece(kind)`：red = 左 `runModelLoad({side:'L',limit:1})` + 右 `_studentPickPlaceRed('R',1)`；green = 左/右 `_studentFlipSide(...,1)`；yellow 暂不支持（薄片夹爪走教师）。
- `_flow_worker` 支持 `model_pairs:true` + `model_tray_limit:N`（只在前 N 个 red/green tray 开头调一次 `model_piece`，再教师 `alt_piece` 补齐）；不要默认 model 摆全部 210 件：左 SmolVLA 单件实测 91 步约 256s（~3.7s/步），右 INTACT 单件 36 步约 63s。
- **模型摆完必须把双臂回初始姿态**：`runModelAltPiece` 结束时 `['R','L'].forEach(k=>window.__S.resetArm(k))`。否则教师第一次 `alt_piece` 从 tray 上方低位姿态规划会报 `R 臂轨迹不可行 ... clr -19.9 dq 0.01 lift`，流程在首拍停住；已验证 resetArm 后继续 `alt_piece` 正常。
- **长流程心跳瞬断**：场景页单线程执行长动作/切后台/重渲染可能让 heartbeat age>10s，runtime 抛 `scene_state failed: 场景页未连接(teacher页)`（页面其实随后恢复在线）。不要把该错误当终态：runtime `_flow_action(job_id, action, ...)` 只对提交前连接错误（无 `cmd_id`）每 0.5s 重试至 45 次；有 `cmd_id` 的错误不重试（避免重复摆件）。完整 7 盘直接跑一键 flow，不再手工逐动作轮询接续。
- **黄色第 7 盘**：`prepareYellowPans` 一次只把 R 车黄摞顶层 2 只黄盘换到灰桌（每盘 12 件 ⇒ 一次只够 24 件）；黄色 tray 到 24/30 后 `alt_piece('yellow')` 会报“黄色拉环无可取件 (4吸盘需连续4件)”。runtime `_flow_worker` 的 `yellow_refills` 在 24/30 自动再调一次 `prepare_yellow` 换入新黄盘，再 3 拍补到 30/30；第 7 盘满后不 `tray_swap`，就地停止（满盘留桌面）。
- **页面 7盘摆盘按钮**：`#bState` 从「自动调度」改名为「7盘摆盘」，点击复位场景 → POST `/runtime/flow {max_trays:7, model_pairs:true, model_tray_limit:1, model_timeout:900, record:false, lane:"teacher", max_steps:400}` → 1s 轮询 `/runtime` 更新按钮；完成判定 `teacher_job.ok && trays_done==7`；二次点击 `/runtime/stop`；仅教师页可启动。端到端实测 `ok:true, trays_done:7, steps=159, model_pieces=1`（tray1 red placed2），耗时约 10m51s（含左 SmolVLA 单拍约 4.3min）。
- 取证：`/runtime` 的 `teacher_job.model_pieces` 保留左右模型 placed/步数/端点误差；最终 `scene_state` 应有 `tray_busy:30, tray_full:true`；用 CDP 截当前可见场景图 + 写 `reports/` evidence JSON。

## 当前边界
- 已后端化：7 盘自动循环编排、盘序/颜色锁/换盘触发、换盘/换夹/上料动作下发、视觉引导触发、教师轨迹记录自动开/关+写盘、学生训练循环自动触发/预热/轮询/停止/自动下一轮、状态/日志/证据。
- 场景页保留单步执行器与旧本地函数；页面刷新后以状态空间 runtime 为准（`bootTeacher` 不再自动本地续跑）。

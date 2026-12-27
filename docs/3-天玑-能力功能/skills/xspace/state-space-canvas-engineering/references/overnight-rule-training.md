# 夜间自主进化：规则 7 盘录数据 → SmolVLA/INTACT 训练

目标：用户离线后，用基于规则/固定轨迹的正常 7 盘运行持续产 224 顶视视频帧 + 左右臂 q/tcp/grip，并逐轮训练、验证、保存 SmolVLA（左）与 INTACT（右）权重。

## 数据源选型（关键）
- **用基线页 `scene_marvin_900?role=student`**：
  - 基线页的本地 `teacherLoop`（`mode:fixed_trajectory`）会通过 `window.__TEACHER_REC` 采样；`recTick` 只判断 `STATE.on || REC_FORCE` 与 `REDLOAD.on || FLIPLOAD.on`，**不按 role 门控**，所以 `role=student` 页面同样能写 `zmax_data/scene_student/teacher.jsonl`（实测 100s 内 +260 行，约 2000 行/轮）。
  - `role=student` 占 student lane，**不抢用户开着的 teacher 页**；若开第二个 `role=teacher` 基线页，会与用户页抢同一 lane 导致副场景页/指令 stale。
- **状态空间 `scene_marvin_900_state` 的 `fusion_mode=rule` 后端流程不自动录教师轨迹**（`teacher.jsonl` 不增长）；要数据必须用基线页固定轨迹或显式 `record_start`。`rule` 模式只证明执行正常，不能当训练数据来源。
- 训练读全局 `teacher.jsonl`，与页面 role 无关；`POST /runtime/student/start` 用 `cycle:false` 时不做 student 页可见性强制检查，可离线训练。

## 启动顺序（避免再次打断用户流程）
1. 先 `GET /space/state-space/runtime`，等 `job.running=false && teacher_running=false && student_running=false`；**用户页面任务在跑时不要重启 8888**（重启会让后端报 `timeout 420s waiting for scene page` 或任务丢失，页面停在旧完成文字，仍像「卡住」）。
2. 只改文件不重启；把「等空闲 → 重启 8888 → 起夜间循环」放进 boot 脚本顺序执行（或等当前 job 自然结束）。
3. CDP：**复用已存在的 9222 标签页**，用 `Page.navigate` 导到基线 URL；不要在 9222 已占用时再启动一个同端口/同 user-data-dir 的 Chrome。`_cdp_tab` 必须 catch `urlopen` 超时；`cdp_eval` 做 3 次重试、单次超时 45s（训练/编码负载下 30s 容易假死退出）。
4. 基线页就绪判据：`window.__STATE_GET().on=true`、`window.__TEACHER_REC.state().on=true`、`stat` 显示 7 盘摆盘推进；再确认 `teacher.jsonl` 行数持续增长。
5. 起训练：`POST /space/state-space/runtime/student/start` body `{cycle:false,max_rounds:1,max_samples:96,left_epochs:12,right_epochs:8,sample_mode:"recent",sample_episodes:3}`；轮询 `/runtime` 的 `student_job`，不要只信启动返回。
6. 验证训练完成：`status.json` 的 `state=done`、`left.saved=true/right.saved=true`、`left.note/right.note` 含 `RELOAD_OK`；记录 before→after（如左首点 TCP 误差 mm、右 MAE deg）到 `reports/evolution_overnight/rounds.jsonl`。

## systemd 常驻循环
- 入口 `tools/evolution_overnight.py`；`tools/evolution_night_boot.py` 负责等后端空闲→重启 8888（加载页面补丁）→ `os.execv` 夜间循环。
- 单元 `zmax-evol-night.service`：`Environment=EVO_HOURS=8 EVO_MAX_ROUNDS=40 EVO_MAX_SAMPLES=96 EVO_LEFT_EPOCHS=12 EVO_RIGHT_EPOCHS=8`，`Restart=on-failure`。
- 启动前确认当前 teacher/student job 已空闲，否则 boot 会等；流程运行中绝不手动重启 8888。
- 日志重复：systemd `StandardOutput=append:run.log` 与脚本自身 `log()` 写同一文件会出现每行两份；可只保留一种写入。

## 实测口径（单轮参考）
- 左 SmolVLA 96 样本/12 epoch：编码阶段约 370s（~4s/图），训练+reload 共 ~8min；右 INTACT 8 epoch 仅 ~20s。
- 单轮训练日志示例：左 `50.72→49.17mm`、`grip 0.685→0.726`；右 `6.24→5.594°`；权重 checkpoint 在 `zmax_data/stable-wm-cache/checkpoints/{smolvla_scene_head_vit_left,intact_scene_vit_r}/`。
- 摆盘每轮约 14min；训练与摆盘并行；一轮结束后等两者都停再进下一轮。
- 多轮会进入平台期：左臂最后一两轮 `saved=false` 是验证没提升、不覆盖最佳权重，不是失败；右臂可能继续小步下降。汇报必须给 before→after + saved 状态（如右 3.423→3.388° saved=true）。

## 收尾与「怎么又卡住了」判读
- 循环自然结束：`run.log` 末行 `=== 自主进化循环结束 (rounds=40) ===`，systemd 显示 inactive 是正常退出（`Restart=on-failure` 不会重启成功退出的进程），不是崩溃。40 轮/8h 实际约 6.7h（单轮 714–730s）。
- 场景页停在 `✓ 教师交替 · 红色拉环完成` 且不动：先查 `/runtime` 的 `job.running/job_id/phase`、`pages` 心跳和 `zmax_data/state_space_fusion.jsonl` 最后时间。若 `job_id=0`/idle 且没有新的融合记录，就是旧的失败 job 残留文字，不是新卡死；最常见原因是用户把场景页切到后台/最小化，后端等到 `timeout 420.0s waiting for scene page`。
- 恢复：让用户 Ctrl+R 整页刷新（复位场景并加载最新页面 JS/rt_version）后重新点「融合 7 盘」；状态空间页已支持最小化/切后台继续跑（见 scene-runtime-migration「后台/最小化持续运行」），基线固定轨迹页仍需保持可见窗口。不要为此重启 8888（重启会打断别的任务/再次造成假卡死）。
- 用户白天/夜间的页面任务与夜间训练是两回事：夜间用 `role=student` 基线页后用户 teacher 页保持原样；用户问「卡住」时同时给夜间训练结果（已完成轮数、新增教师帧、左右指标 before→after、是否 saved）和页面当前真实状态。

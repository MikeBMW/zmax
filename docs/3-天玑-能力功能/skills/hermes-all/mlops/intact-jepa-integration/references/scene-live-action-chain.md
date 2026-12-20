# 场景双臂实时 action 链 (INTACT 右 / SmolVLA 左)

## 现役接线

- 右手：页面 `load_intact` 右臂 → `space_intact_bridge.py::intact_scene_action` → `/space/model/api/intact/chain/action_live` → `intact_model_service._live_scene_npz` 组装真图(224)+goal 图+skill_ctx+prev_action+q0 → INTACT 原生 action 头（`INTACT_POLICY=intact_scene_vit_r`）。
- 左手：`space_smolvla_bridge.py::smolvla_scene_action` → `smolvla_scene_head_vit_left`（吃真图 ViT embeds，`SMOLVLA_EMB_TTL_S=0`）→ 输出归一化 TCP 增量，页面转成步进。
- `SceneGoalDiTHead` / `/chain/flow_goal` / `intact_scene_dit_dagger` 是旧的 24d skill-only 分支，用户已明确否决作为驱臂输出；不要接回默认路径。
- 训练脚本：`tools/train_scene_intact_vit_r.py`（`INTACT_VIT_EPOCHS`）、`tools/train_smolvla_vit_left.py`（`SMOLVLA_LEFT_EPOCHS` / `SMOLVLA_NO_GOAL` / `SMOLVLA_OUT_DIR`）。只认真图 ViT；消融至少报 real_visual / zero_visual / shuffled_visual。

## 动作 vs 证据 / 断点

- `out` 不是预计算/存盘再显示：页面每个闭环步渲染当前图 + 当前 `q0` POST 给 bridge，bridge 现场选参考周期、调 `/chain/action_live`、做限幅后 `return`；`json.dump(out, f, ensure_ascii=False, indent=1)` 只在返回前写 `reports/intact_scene_last.json` 证据，HTML 直接用 HTTP 响应驱动，不读取证据文件。
- 真正逐段驱动位置在返回给页面之前：右手 `intact_scene_action` 的 `return out`（当前约 537 行），左手 `smolvla_scene_action` 的 `return res`（当前约 403 行）。断在这里按 F5，嵌入式 8888 才把 action 返回页面，页面 JS `_intactStep/_driveQ` 才走一步。**只断右手 INTACT 行不会拦左臂**：左臂 `runModelLoad` → `_smolvlaTcpTo` 走 `/space/tray/scene/smolvla_action`，`smolvla_scene_action` 返回前才会停。
- 页面 JS 不在 VSCode Python 调试器里；要断 JS 用 Chrome DevTools。`--loop` 是无限循环，单轮 `auto_intact` 约 90s，本来不会自己停；跑一轮用 `--loops 1`。
- 🔴 **左臂“自己跑很久”先查页面命令队列，不要归因模型**：`runModelLoad` 的 `_smolvlaTcpTo` 当前把右臂避障路径点硬编码为 `[-350,0,zHigh] → [0,-350,zHigh] → [350,0,zHigh]`，左臂也复用同一路径，会被带着绕到 `[350,0,300]` 之类远点；同时页面 `_pollCmd()` 是串行的（`LAST.busy=true` 时完全不取新命令），旧 `load_intact/load_model` 还在走时，后续 `stop/reset/vision` 全部 `pending`，orchestrator 会看起来卡在 `vision`。诊断读 `arm_state.json?h=20` 找长期 `running` 的旧 command id 与页面 `stat`；要立刻停只能 `Shift+F5` 杀后端让下一次 fetch 失败，或在页面内调 `__MODEL_LOAD_STOP()`；队列里的 `stop` 抢占不了当前 JS 循环。

## 参考周期与动作闭环限幅

- 参考选择用循环相位（approach→pick→lift→over→place→retreat），不要纯最近邻；单步闭环必须 `hold_ref=True`，参考目标锁死同一周期。
- `_GOAL_CACHE` 走完 6 个关键帧（`cycle_done`）仍未落槽就返回错误停止，防漂移；不要继续跑 120 段。
- 单步硬限幅 `INTACT_LIVE_MAX_DQ` 默认 `0.45` rad；参考信任带 `INTACT_LIVE_REF_TRUST` 默认 `0.005` rad；页面 `maxChunks` 默认 12。返回字段保留 `dq6_raw/dq6_model/dq6_clamped/dq6_ref_clamped/cycle_phase/cycle_done/safety_dq_max/safety_ref_trust` 供断点核对。
- 页面单步 catch 不要 `throw e`，记录 `stepErr` 后 break，失败原因带回 `window.__INTACT_LOAD_LAST`。
- 成功判据不是“跑满步数”，而是 `auto_intact` 返回 `ok=True placed>=1` 且右手落槽/左手 pick/place 误差都达标。

## 后台全流程单进程服务

- `debug_full_flow.py` 的 F5 配置本身已是单进程：内嵌 8888 + inproc model host；detached 后台运行时用同一份 `.vscode/launch.json` env/args（`--limit 1 --reset --loop`）经 `setsid + nohup` 启动，写 `reports/fullflow_bg.pid` 和 `reports/fullflow_bg.log`。
- 同一时刻 8888 只能有一个持有者：systemd `zmax-space-8888`、VSCode F5、后台全流程互斥。F5 报 `Errno 98 Address already in use` 时先停后台 pid、确认 `ss -ltnp | grep ':8888'` 为空，再 `Shift+F5` 停失败会话重新 F5。
- 验证单进程：`ss -ltnp | grep ':8888'` 的 PID 与 pidfile 一致；`ss -lxnp | grep -E 'yolo_model.sock|smolvla_model.sock|intact_model.sock'` 三 socket 同 PID；`/healthz` 200；页面 `page_connected=true`；`/space/skill/orchestrate` 返回 `running=true`。
- 后台日志中的 `BrokenPipeError`/客户端断开是页面请求中断噪声，不等于服务挂了。

## 训练结果口径 (当前权重)

- INTACT 右手：真图 ViT 验证误差约 9.10°，图像置零约 10.57°（图像有贡献）。
- SmolVLA 左手：14.3mm → 9.16mm（有目标版）；no-goal 消融约 34.1mm 且 real≈zero≈shuffled，视觉依赖弱，只作消融证据，不得部署/宣称视觉驱动。
- 这些是训练/闭环代理指标，不等于真机验收；未达门槛的权重不入默认档。
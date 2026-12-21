# 场景页 (space_tray_scene_page.py / space_server.py) 断点调试

## 结构决定的调试边界
- `tools/space_tray_scene_page.py`: Python 函数在文件前部 (~1–1000 行, 如 `scene_payload` 161 / `plan_payload` 715 / `corridor_payload` 740 / `corridor_points_payload` 782 / `corridor_step_payload` 848) 和末尾 (`page_bytes` 7979 / `plan_bytes` 7983 / `ik_bytes` 7991), **中间 ~1000–7975 行是 `SCENE_HTML = r"""…"""` 一整段字符串** (内嵌 HTML+JS)。
- 🔴 字符串里的行号 (如 `jog` 6972、`_driveQ` 7083、`_execSceneCmd` 7806) 在 VSCode Python 调试器里**永远不会停** —— 它们不是可执行 Python 语句。看断点是否落在真实 Python 行, 看行号背景是否是字符串高亮。
- 前端 JS 要在 Chromium `F12 → Sources` 给内联脚本下断点 (或 VSCode 内置 JavaScript Debugger attach)。

## 起一份可断的实例 (不碰常驻 8888)
1. `.vscode/launch.json` 加配置: `type: python, request: launch, program: ${workspaceFolder}/tools/space_server.py, args: ["--port","18890"], python: <main venv>/bin/python, pythonArgs: ["-X","frozen_modules=off"], cwd: <repo>, env: {PYTHONPATH: "<repo>/src:<repo>/tools", PYTHONUNBUFFERED:"1", PYDEVD_DISABLE_FILE_VALIDATION:"1"}, justMyCode: true`。
2. 先 `ss -ltnp | grep ':<port>'` 选空端口 (8817 常被 se3_follow 占); 起后 `curl /healthz` 应回 `{"ok": true}`。
3. 常驻 8888 服务没开 debugpy, 不能 attach, 别停它; 18890 实例改代码每次 F5 生效, 8888 要重启服务才生效 (重启须用户点名)。

## 断点设了却"没停"的两个常见原因
- **路由≠页面**: 打开 `/space/tray/scene` 只请求 `scene.json` → `scene_payload()`(161)。`plan_payload()`(715) 只有 `GET /space/tray/scene/plan.json` 或页面点「完整动作/恢复计划/playPlan」类按钮才跑。断点打在 717 却只刷新页面 → 永远不停。要么挪到 161, 要么自己 `curl http://127.0.0.1:<port>/space/tray/scene/plan.json` 触发。
- **F5 会话没起/配置读错**: `ps -eo pid,lstart,args | grep debugpy` 没有 launcher/adapter 进程就是没起 (见 `vscode-host-workspace-config`)。

## 自证断点真命中
debugpy 命中断点会挂起该进程**所有线程** ⇒ 用 `curl -s -m 6 -o /dev/null -w '%{http_code} %{time_total}\n' <触发 URL>` 打一下: 超时/`code:000` 且随后同端口 `/healthz` 也超时就说明已停住等你看变量 (不是文件慢)。此后用户按 F5 才恢复响应。
- 停掉自己用 background 起的测试实例: `ss -ltnp | grep :<port>` 取真正 python 的 pid 去 `kill` (父 bash wrapper 的 pid 不算)。

## 动作输出/动作头 的断点坐标 (行号会漂, 以函数名为准)
- Python 规划输出: `plan_payload` 715 (24 步动作清单 steps/wps) · `corridor_payload` 740 · `corridor_points_payload` 782 · `corridor_step_payload` 848 · `scene_payload` 161。
- 动作头 HTTP 入口在 `tools/space_server.py`: `/space/tray/scene/intact_action` (~815) → `tools/space_intact_bridge.py:335 intact_scene_action()`; `/space/tray/scene/smolvla_action` (~831) → `tools/space_smolvla_bridge.py:229 smolvla_scene_action()`; `_exec_corridor_api` 472 / `_exec_correct_api` 515 (安全通道 / 每拍修正)。
- JS 侧动作落到臂 (Chromium DevTools): `_driveQ(side,qGoal,ms)` 7083 (最终落点) → `setArmQ` 6905 → `updateArm` 1879 → `draw` 6483; 模型环 `_intactStep` 7355 → `q_target` ~7329 → `_driveQ` 7316; `smolvla_action` fetch 7411 → `_driveQ` 7455; 外部指令 `_pollCmd` 7935 (80ms) → `_execSceneCmd` 7806; 执行链 POST `exec_corridor` 2137 / `exec_correct` 2175。

# 无人值守夜间 INTACT 自主学习控制器

适用：用户离开后，要求自动刷新场景页、自动点「INTACT 学习」、教师完整跑 7 盘采集安全通道预测轨迹/场景图/action，定时训练并用模型操作，安全不通过自动下一轮。

## 每轮状态机
1. `fresh_load`: 新开/导航场景页 URL（带 `?v=<timestamp>` 防缓存），轮询 `window.__S`、`window.__TEACHER_REC`、`window.__START_TEACHER_LOCAL`、`bIntact` 都就绪；页面初始化需数秒，不能用加载瞬间判断失败。
2. `click INTACT learn`: 页面按钮 hook 优先 `window.__INTACT_LEARN_TOGGLE`，点击 `#bIntact`；或直接调用 `window.__START_TEACHER_LOCAL()` 启动本地教师 7 盘。
3. `teacher`: 轮询 `window.__TEACHER_STATUS` 的 `on/phase/tray/traysDone/action`；在 `on=true` 期间按条件保存 live 截图。`on=false && phase=done` 或超时视为教师结束；超时前必须确认不是页面未初始化（`hasS=false`）。
4. `train`: `POST /space/tray/scene/student_learn`（或 `/space/state-space/runtime/student/start`），body 含右臂优先、`max_samples`、`sample_mode:'recent'`、`sample_episodes:8`、`skip_left:true`、`train_corridor:true`。旧 8888 进程可能忽略新字段，保持字段可选/向后兼容；训练进程日志在 `zmax_data/scene_student/train.log`。
5. `reload`: 训练脚本保存后按服务 reload 口径重载模型；轮询 `/status` 的 loaded 与权重 mtime，不要只看 HTTP 200。
6. `hourly eval`: 每隔 `--eval-interval`（如 3600s）用当前模型预测 action，渲染到图像；保存到 `zmax_data/autolearn/hourly_eval/eval_*.png` 与 `state.json`。
7. `operate + safety`: 模型在环操作（`window.__runIntactLoad({side:'R',limit:1})` 等）后检查安全通道/联锁；不通过则刷新进入下一轮；通过则写 `rounds.jsonl` 继续训练。
8. 记录 `zmax_data/autolearn/{loop.log,state.json,rounds.jsonl}`；只有 round 落盘才算完成。

## CDP 取证钩子（页面是 module/IIFE，必须走 window）
- 只读：`window.__TSC.scene / THREE / renderer / cam`、`window.__S.armQ('R') / armTcp('R') / viewFrame('top',480,480)`、`window.__DBG.tcpOf / ARMS`、`window.__ZMAX_CAM_PRESET__`。
- 教师：`window.__TEACHER_STATUS`、`window.__TEACHER_REC`、`window.__START_TEACHER_LOCAL()`、`window.__TEACHER_STOP()`。
- 场景/安全：`window.__FUTURE_CORR_STATES.{L,R}`、`window.__TRACE_STATE.{L,R}`、`window.__YOLO_RENDER_LAST`、`window.__OPERATOR_STATUS()`、`window.__SAFETY_STATUS()`。
- `window.__ZMAX_CAM_PRESET__(name, camera)` 写相机位姿；用 `window.__TSC.THREE.WebGLRenderer` 建 800×450 离屏 renderer，临时隐藏 `yoloLayer/corridor/waypoints/actual_trace`，渲染 `ringF/ringB` 帧；不要把检测框烧进训练输入。
- 裸写 `scene` / `tcpOf` / `ARMS` / `resetScene` 会抛 `ReferenceError`；被外层 `try/catch` 静默吞掉会造成“日志说启动但画面没变化”。

## 源代理
- 只读代理（如 `/tmp/fresh_proxy.py` 或 `fresh_proxy2.py`）在进程启动时 `import space_tray_scene_page` 并缓存 `page_bytes()`；改页面源码后重启代理。
- 处理上游 `urllib.error.HTTPError` 要透传状态码/响应体；统一改成 502 会让 `/space/tray/scene/scene.json` 失败，页面 `window.__S` 不初始化。
- 验收：`curl --noproxy '*' -o /dev/null -w '%{http_code}' http://127.0.0.1:<proxy>/space/tray/scene/scene.json` 必须 200；页面加载后查 `readyState === 'complete' && window.__S`。

## 进程与资源
- 控制器/代理/watcher 用 terminal background + `persist_on_release=true`，日志写固定文件；不要把多个 headless Chromium（9223/9224/9225）同时留着跑，单实例即可。
- 端口占用用 `ss -ltnp` 查 pid；禁止 `pkill -f 'chrome...user-data-dir=...'`（匹配当前命令会自杀）。
- 页面刚导航时可能因上游繁忙/404 停在 interactive 且 `__S` 不存在；先修代理/资源再重启控制器，不要继续轮询把 `teacher on=false` 当业务状态。

## PPT live 资产
- 控制器触发的截图存 `reports/ppt_assets/live/`：`live_overview.png`、`live_yolo.png`、`live_corridor_plan.png`、`live_trace.png`、`live_corridor.png`、`live_operator.png`；有训练评估图存 `zmax_data/autolearn/hourly_eval/`。
- 独立 watcher（如 `tools/ppt_autorebuild.py`）检测 mtime 变化后调用 `build_ppt.py`；live 资产缺失时才回退占位/基础素材，不要把旧图当本轮证据。

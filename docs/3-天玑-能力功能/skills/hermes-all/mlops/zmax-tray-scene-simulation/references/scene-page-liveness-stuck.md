# 场景页“卡住”/心跳离线/双标签抢角色/7轴换装慢 — 只读诊断手册

## 只读取证源 (不要刷新或导航用户正在用的标签页)
- `GET /space/state-space/runtime` → `job{running,phase,steps,trays_done,error,log}`，流程真相以这里为准，不以页面 UI 为准。
- `GET /space/tray/scene/beats_all` → 每个页面 `{sid, build, stat, live, mv{n,fb,snap,ms,pe,re}, qj, dbg}`；历史在 `/tmp/zmax_scene_beats.jsonl`（每 3s 一笔，可逐拍重建 timeline 并量 gap）。
- `GET /space/tray/scene/arm_state.json?h=40` → `pages.teacher/.student{client,page_age_s,page_connected,page}`, `page_seq`, `history[]`（含 `action`/`status`/`created_iso`，能看到谁发了 stop）。
- `GET /space/plan/health` → `calls/last_kind/last.ms`（最近一次规划的耗时；连续轮询可看调用频率）。
- `/var/log/zmax-space-8888.log` 里只有 `/status`（`log_message` 被静默），不要指望从日志看页面请求。
- 浏览器工具是独立实例（about:blank），不是用户的标签页；读不到用户页的 JS 变量。

## 判定规则
- `page_connected` 要求该角色最近一次成功的 `set_page_state` 在 **3.0s** 内；正常页每 250ms POST 一次 `arm_state`，耗时 <60ms。`STICKY_S=30s` 是角色粘性窗口。
- `page_seq` 长时间不涨但 beats 每 3s 准时到 ⇒ 主线程没死、是 **fetch 被堵**（beats 用 `new Image()` GET，不走 fetch）。看 `dbg.pushMs/pushAge/tickHz/ft`：`tickHz≈60` 而 `pushMs≈超时值` = fetch 排队/服务端堵，不是 JS 卡。
- beats 出现 >4s 的 gap ⇒ 主线程同步阻塞（本地规划/大计算）。
- 页面加载后 `buildMarvinRobot()` 是 async：先把 20 个 STL（合计 ~650KB）load 完并解 IK，**最后才隐藏旧 6 轴臂**；本机新页实测 2.7s 完成（`__MARVIN.L/R.parts.length=10`，robot 组约 94 个子对象）。>10s 仍旧臂：看 `window.__MARVIN` 是否存在、console 有无 `buildMarvinRobot failed`、`/space/tray/scene_marvin/robot.json` 是否 200。

## 双标签抢角色（“看起来不动/半天不换”）
- 服务端只有 `PAGES[role].client` 的页能收命令；旧标签仍占 teacher（`rt_version` 相同、sticky 未过期）时，新刷新的页返回 `ignored: "another active scene page is alive (sticky client)"` → 页面 `__SCENE_PASSIVE=true` 显示红色“副场景页(只读)”横幅 → 不执行命令，用户看到的就是“卡住/旧机器人”。
- 识别旧标签：beats 里 `build` 时间早（stale build 戳）或 sid 存在很久仍每 3s 发心跳的页（旧 build 的 dbg 为 null）。
- 处置：关掉旧标签（或等 STICKY_S=30s 旧 client 过期），新页下一拍 POST 自动接手 teacher；脚本可轮询 `pages.teacher.client` 变化验证。
- 自己需要验证页面几何/加载时，用 `?role=student` 打开（副页，只读但能读 `window.__MARVIN` / `__TSC`），看完 `browser_navigate('about:blank')` 关掉；**绝不能用 teacher 角色在别的实例打开**（会把用户页顶成副页）。

## runtime 报错语义
- `/space/state-space/runtime` 的 `teacher_job/teacher_running` 不等于教师循环：`fusion_state` 等 runtime flow 也会从这里上报，判断谁在跑要看 `job.task`；「教师」按钮自动变运行态多半是融合流程的显示别名，不是按钮被自动点击。页面显示层必须按 `job.task` 前缀区分：`fusion*` 作业的按钮写「停止融合」、状态写「状态空间融合上料」，不要写「停止教师/教师上料」；点 INTACT 前若 runtime 在跑，先 `POST /space/state-space/runtime/stop {"abort_scene":true}` 并等页面 `busy=false` 再启动，否则 `_sceneBusy()` 抛 scene busy 且状态被流程文案覆盖，看起来“点了没反应”。
- `✗ flow error: 红色 上料失败: {"cancel":true}` = 场景页收到 stop 指令（用户点 ■ 停止、或运行中再点一次“7盘摆盘/融合7盘”就是停止）→ REDLOAD tok 变 → `runAltPiece` 抛 cancel；紧跟其后的 `stop` cmd 是 runtime 收尾。不是随机崩。
- `scene_state failed: timeout 20.0s waiting for scene page` = `wait_cmd` 超时：命令已提交但页面 >20s 未 ack（fetch 被堵，或页面角色被副页顶掉）。
- 模板改动 (`space_tray_scene_page.py`) 热载、刷新即生效；runtime 改动 (`space_scene_runtime.py` 等) 必须重启 8888 才生效（重启须用户点名）。

## 心跳诊断字段（page 模板 dbg，随 beats 上报）
`tickHz, beatGap, pushMs, pushAge, pushIgn, pushErr, postBusy, pollBusy, role, passive, hmi, vis, cli, ap{ok,ms}, st{ok,ms}, fin, ft[{u,ms,s|err,at}]`（`ft` 只列最近 ≥300ms 或出错的 fetch，URL 取尾 34 字符）。

## 已踩过的坑（别再犯）
- **别给 `_pollCmd` 的 `LAST.busy` 加“超过 N 秒强制复位”**：长指令（alt_piece 等）本来执行 10~40s，强行复位会让轮询重入、并发吃下一条命令。fetch 本身加 AbortController 超时 + finally 复位就够。
- 所有页面 fetch 必须带 AbortController 超时：`_post` 默认 8s、`arm_state` 2.5s、`cmd.json` 轮询 2.5s；否则一次悬挂永久卡死 `_postBusy`/`LAST.busy`，页面看似离线。
- 流程运行中不要刷新/导航用户页：reload 会换 client → 在跑命令报 `stale: scene page client changed/reloaded`、流程 error。要刷新等当前轮结束。
- 页面会自己上报 `stat` 文案（如“已停止 (VEH.5.271 指令)”）；核对流程状态以 runtime job 为准。

## 自动恢复脚本思路（无用户在场时用）
1) 轮询 beats_all 记录旧 sid 集合 → 等出现新 sid 且 `dbg.pushAge<8 && dbg.role==='teacher'`；
2) `POST /space/state-space/runtime/flow {"fusion":true,"fusion_mode":"rule","model_per_tray":0,"max_steps":420}`（先查 runtime 未 running）；
3) 每 8s 打一行 `running/phase/steps/trays_done/mv/pushMs/pushAge/tickHz/error`，`steps` 变化时补打 job.log 末两行；停住时打 log 末 4 行。

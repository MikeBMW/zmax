# 工位场景页的在线动作按钮（自动调度 / 换盘 / 命令归属）

适用：像 `/space/tray/scene` 这种浏览器内 Three.js 工位场景，页面按钮要调后端服务或搬盘，且有多个标签页同时开着。

## 1. 「自动调度」按钮：调整任务服务，不开新页

用户说「把状态空间按钮改成自动调度，用于调用整个任务自动调度的服务，而不是打开状态空间」时：

- **不要 `window.open('/space/state-space')`**。按钮直接 `POST /space/skill/orchestrate`：
  ```js
  fetch('/space/skill/orchestrate',{method:'POST',headers:{'content-type':'application/json'},
    body:JSON.stringify({task:'auto',limit:1})})
  ```
  由状态空间 VEH.5.522 总调度经 VEH.5.271 动作执行器下发 `cmd` 给**当前场景页**执行 视觉引导→上料→上料翻面。场景页必须保持在线，否则没有执行端。
- 点击后轮询 `GET /space/skill/orchestrate`（`running:false` 才结束），按钮显示 `调度中 n/3`，底部状态显示当前阶段；结束显示 `run_id / ms / 各 stage ok+ms+done`，恢复按钮。
- 阶段对象在运行中 `ok` 是 `null`（不是 `false`）：进度文案要写 `ok===true?' ✓':ok===false?' ✗':' …'`，否则运行中的阶段会被误显示成失败。
- 监听器在页面初始化后段才绑定：`browser_navigate` 刚返回的快照已经有按钮，但立刻点可能还没绑 `onclick`，点了没反应。测试前先 `browser_console` 确认 `typeof btn.onclick==='function'` 或等一拍再点。

## 2. 多标签页：只有可见页能拥有场景指令

场景命令走轮询，服务端用「最近心跳的 `client`」作为唯一指令归属。问题：旧的/后台的工位页标签会继续心跳（而且可能停在 `busy=true` 的旧状态），把新指令抢走，导致新页面收到 `scene busy: 动作进行中` 或干脆收不到命令。

- 页面心跳 body 必须加 `visible: document.visibilityState !== 'hidden'`。
- 服务端 `set_page_state()` 在 `client` 校验之后丢弃 `payload.get('visible') is not True` 的心跳（旧版页面没有该字段也丢弃）：不更新 `_STATE['client']/page/page_t`，也不覆盖 `page_connected` 判定。
- 还要处理服务重启后 `since` 大于新 `seq`：`cmd.json` 响应带 `seq`，页面发现 `j.seq < LAST.id` 时把 `LAST.id` 归零重新接收；否则重启后页面永远收不到新指令。
- 验证：新页面 `visible:'visible'` 时 `GET /space/tray/scene/cmd.json` 的 `page_connected` 为真；点击按钮后 `GET /space/tray/scene`/orchestrate 的 stage 能推进，不被旧标签的 `action`/`busy` 污染。

## 3. 换盘（后灰桌 ←→ 三层架子车）：只飞入飞出

用户口径：后灰桌某只红/绿拉环方盘空了 → 从两边对应颜色的三层架子车顶层取一只同色满盘飞到灰桌原盘位；空盘飞到该架子车中层；只飞入飞出，不用机械臂，不考虑碰撞。

### 3.1 盘/件模型与判定

- 灰桌盘位真源是 `D.pan.stack_pos` 里 `on==='table_gray'` 的 4 个固定槽位：红 `GR_tab0/1`（y=50/450）、绿 `G_tab0/1`（y=-297.5/797.5）。槽位不变，**不要把 `id` 当位置或颜色真源**：换过一次后槽位上的盘 id 可能是从架子车飞来的 `YL_rack0l7`。
- 找槽位上「当前是什么盘」按 `PANBY_ID` 里盘组的当前世界坐标就近匹配（容差约 50mm）。颜色由槽位 `stack_pos.ring`（或 `GR_` 前缀）决定。
- 空盘判据：盘周围 `|dx|<=165, |dy|<=165, |z-(pan.z+11)|<=6` 内**可见**模块组数为 0；满盘为 12。已经上料的件被 `scene.attach` 到别处，不再计入；模拟空盘测试可把该足迹内模块组 `visible=false`。
- 模块是 pan 的子物体（`mountTo`）；移动 pan group 即可连件带走；`flyMoves` 对已经是盘内子物体的件会跳过二次搬；`dz:11`、`hw:[128,140]`、`tol:6` 是盘内件的匹配参数（盘叠层 z 每 40mm 一层，别把上下层一起匹配走）。

### 3.2 左右侧与架子车对应

- 红色车：`D.racks_front['YR']`（近端 y=-1325，对应灰桌右侧 y<250 的红盘）、`D.racks_front['YL']`（远端 y=+1825，对应灰桌左侧 y>=250 的红盘）。
- 绿色车：`D.racks['R']`（y=-825）、`D.racks['L']`（y=+1325），同侧对应。
- 每台架子车顶层：`z>=-5` 范围内的盘，同 y 行 `|y-ry|<=140`，x 在 `|x-rx|<=320`；只取盘上可见件数 >=12 的满盘；按 z 降序选最高一摞的顶盘。
- 中层空盘垛：`levels_z[1]`（=-315）作层板面，盘中心 `MIDZ = levels_z[1]+40/2 = -295`，再按同列已有 `z<0` 盘数 `nMid` 叠 `+40*nMid`，上限 7 层；空盘放到被取满盘**同一 x 列**的中层。
- 动作用两次 `flyMoves`：先所有空盘→中层（约 1.1s），再所有满盘→灰桌槽位（约 1.3s）；`reindexMods()`，`PANS_MOVED=true; PLAN_RUN=null`，`refreshCnt()`。

### 3.3 换盘后上料找不到新满盘（必踩）

- `② 上料` 的 `_redSrcSlots()` / `⑦ 上料翻面` 的 `_flipSrcSlots()` 不能再按 `D.pan.mods` 里静态 `m.pan_xyz` 或 `m.k` 过滤：换来的满盘 id 变了（如 `YL_rack0l7`），其模块元数据还写着架子车原坐标，会得到 0 个源件或把旧顺序当槽序。
- 正确：只按 `m.ring` 取同色模块记录，查 `MODBY_ID[m.id]` 后**按实际世界位置**判断：`|x+660|<=25`、`|y-cfg.y0|<=175`、`12<=z<=75`、可见；再按实际 `xyz[1]` 排序。这样刚换来的满盘能被后续 ②/⑦ 当班识别。
- 换盘测试：先 `window.__GRAYHM()` / `graySwapPlan()` 检查 `empty/full`（空盘目标中层坐标、满盘目标槽位）；点击 ③ 后读 `window.__P()`（pans 位置）和 `window.__GRAYHM()` 再确认不再有空盘；随后 `__runRedLoad({limit:1})`（应 R1/L4 或按当前配置）与 `__runFlipLoad({limit:1})`（应 R1/L1）验证新盘能被上料。

### 3.4 刷新与状态

- 场景页 JS 是服务端 Python 字符串生成的，改前后要 `py_compile` → `systemctl restart zmax-space-8888` → `?swap=N` 强刷；直接 F5 可以加载新 JS，但**会复位浏览器内场景**（满盘恢复），刚演示出来的空盘状态会丢。交付时要说明：先 ② 上料取空再点 ③ 换盘，或用户当前页不刷新就还是旧按钮逻辑。

## 4. 单进程统一模型：一个 YOLO + SmolVLA 看场景图

### 4.1 合并重复 YOLO（同一个模型的唯一实例）

用户说“YOLO2D/YOLO3D 都进同一个进程，就是一个 YOLO”时，不只是把模型进程并进来，而是把**同一服务里并存的两套权重合成一个单例**：

- 原状：`/space/model/yolo` 加载 `yolo_peg_live.pt`（旧 2D peg，对场景顶视帧 0 检出）；`/space/tray/scene/yolo_vision` 通过 `8899` worker 或 `subprocess` 调 `tray_yolo_3d_batch.py` 加载 `yolo_tray_mod3d_pose.pt`（YOLO11n-Pose，2 类 + 4 顶面角点 → PnP/平面约束 → 3D）。
- 统一形态：`yolo_model_service.py` 只保留 `models/yolo_tray_mod3d_pose.pt`，由 `inproc_model_host` 在 8888 进程启动线程加载一次，暴露模块级惰性单例 `scene_vision()`；`/space/model/yolo` 与 `/space/tray/scene/yolo_vision` 两个路由都直调同进程单例，删掉 `8899/infer` 探测和 `tray_yolo_3d_batch.py --req` 子进程分支。
- 旧 `models/yolo_peg_live.pt` 在 8888 场景链退役；仓库里仍未迁的独立 AR/真机脚本如还引用它，不要为了一次统一去改坏它们，汇报里说明“8888 链路只剩一个 YOLO，老脚本不在该链”。
- 验收：`ss -xlpn` 的 yolo/smolvla/intact socket 都是同一 MainPID；`/space/tray/scene/yolo_vision` 回 `engine=inproc-yolo3d` 且 3D box 计数/conf 与旧基线同组；整次请求应从“每请求起进程重载”的数秒量级降到几百毫秒；`/space/model/api/yolo/status` 报 loaded。

### 4.2 SmolVLA 看场景图驱动 Three.js

- 页面侧：`#bSmolvla` 按钮（自动调度旁）点击后进入**连续循环直到再点一次停止**：每步 `_smolvlaRenderFrame(side)` 离屏渲染 480×480 场景帧（隐藏 `VIS_MARKS`/`CORR`，避免标注线进入 ViT）→ POST `/space/tray/scene/smolvla_action` → IK → `_driveQ`；循环入口暴露 `window.__SMOLVLA_LOOP_DRIVE(side, opts)` / `__SMOLVLA_STOP()` / `__SMOLVLA_IS_RUNNING()` / `__SMOLVLA_LOOP_STATE`，按钮运行中不设 `disabled`，文案切 `⏹ 停止 SmolVLA`。脚本仍可用 `window.__SMOLVLA_DRIVE('R',{steps:3})` 或 `/space/tray/scene/smolvla_drive` 走 `cmd` 通道跑固定步数（页面 `_execSceneCmd` 认 `kind==='smolvla'`）。
- 服务端：`space_smolvla_bridge.py` 解码图像 → 构造 `scene_proxy_39d` 代理状态 → 进程内调 `smolvla_model_service._stage_encode`（VLM/ViT）→ `_stage_policy`（动作头），响应带 `used_queue:false`、`encode_ms`、`head_ms`、`embeds_shape`、`action`、`delta_mm`、`target_xyz`（兼容 `target_tcp`）、`ik_err_mm`、落盘图路径。当前线上权重是 `smolvla_scene_head_dagger/action_model.pt`（场景 head，图像口径 224），不是 metaworld 基座；VLM embeds 按 `(side)` 缓存 8s（`_EMB_CACHE`，步间隔 1.3s→0.65s），所以别再把“每次新图都重编码 VLM”当现状。
- 显式目标控制：页面/桥的新 `goal_xyz` 路径可绕过参考轨迹最近关键帧，直接让动作头朝指定 TCP 目标走；远到越出训练域（如灰桌 x=-660）时带方向兜底 guard（>30mm 且方向余弦<0.5 或步长<10mm 才退回目标方向增量），汇报里把 `fallbacks` 次数写出来。
- 页面拿到 `[dx,dy,dz,grip]` 后按 180mm/单位换算，单步封顶 ±45mm，叠加到当前 TCP → IK 求关节 → `_driveQ` 写 Three.js 机械臂。
- 🔴 **不要走 `/space/model/api/smolvla/infer` 的动作队列**：该端点可能返回上一帧缓存或空队列，且不会用当前场景图重跑 VLM 编码；用户问“SmolVLA 的 ViT 看到场景图像了么”时，只有同一次请求里 frame → `_stage_encode` → `_stage_policy` 的 `embeds_shape/encode_ms` 才算证据。
- 口径诚实：SmolVLA 权重来自 metaworld_sawyer，39 维状态是场景代理投影；链路真实执行、真驱动 Three.js、TCP 前后变化可由 `arm_state.json` 取证，但不能宣称上料任务精度或真机能力，下一步要用场景数据微调。
- 测试和清理：无头验证用 `chromium --headless=new --no-sandbox --remote-debugging-port=<port> --enable-unsafe-swiftshader --use-angle=swiftshader --ignore-gpu-blocklist --window-size=1400,900` 建精确 `/space/tray/scene` 标签，`window.__SMOLVLA_DRIVE('R',{steps:3})` 后读 `arm_state.json` 的 TCP；**验完关掉测试标签并等 3s 粘性窗口过期**，回读 active client 回到用户可见页（否则测试页会抢走场景命令与心跳）。不要替用户刷新可见页（F5 复位盘面状态）；页面旧 JS 没新按钮时说明按 F5 即可，不要重启服务假装生效。

### 4.3 自动调度并入全部模型（scene 版）

用户要求「SmolVLA、INTACT、DiT 并入自动调度按钮，启用所有模型，同时仍完成单吸盘/4吸盘摆盘+翻转」时，在 orchestrator 的 `auto` 序列里、`vision` 之后插入 `models` 阶段，原有 `red`/`green` 顺序与限件数不动：

- `vision` 先跑统一 YOLO3D 并把本帧缓存到 `scene_vision_frames.json`；`models` 阶段读取这份刚更新的帧，经本机 8888 loopback `_post_json` 调：INTACT `/space/model/api/intact/warmup` → `/chain/encode|latent|intent|lora|manifold` → DiT `/chain/flow` → SmolVLA `space_smolvla_bridge`（fresh encode）。各模型请求耗时/输出/形状写入 `reports/models_stage_last.json`（含帧 `updated_at`、`cond_dim=806`、`out_of_domain`、SmolVLA `action/target_xyz/encode_ms`）。
- 任一模型调用失败即把 `models` 阶段 `ok=false`、带 `err` 停下 auto；不要把失败藏在成功阶段里。实测预热后 7 个模型节点约 1.6s（整轮约 21.6s，不含模型旧版约 19.9s），不改变 red R1/L4 与 green R1/L1（翻转 0→180°）结果。
- 口径要点：`models` 阶段调最新 `/space/model/api/intact/chain/flow_goal`（24d skill-only GoalDiT，`intact_scene_dit_dagger/weights.pt`）而不是旧 `/chain/flow`（806d）；SmolVLA 输入用当前缓存帧（场景 head 224）；INTACT 链仍可能读取既有 `reports/intact_last_input.npz`，`skill_ctx/prev_action` 来自样本元数据、`q0` 取页面当前关节——汇报时逐条说清。`auto` 的规则摆盘仍由 YOLO→规划→IK 执行；要模型动作真正摆盘走 `auto_model` / `model_load`（见 §4.5）。

### 4.4 模型动作直接驱动 Three.js：连续循环、停止与 INTACT/DiT

- **按钮统一形态（SmolVLA / INTACT 共用同一套框架）**：点一次开始连续循环，运行中再点同一按钮停止；按钮不 `disabled`，文案切 `⏹ 停止 …`，`finally` 恢复原文本；每步状态栏报 `第 n 步 · action/Δq · TCP Δ`。loop 用 `{on, tok, steps, last}`，停止函数 `on=false; tok++`，同时递增 `DRIVE_TOK.R/L` 并把 `DRIVE_BUSY.R/L=false`（取消在途 `_driveQ` 动画）；`_step` 在 render 后、HTTP 返回后、`_driveQ` 前都检查停止令牌，停止异常用 `e.code='SMOLVLA_STOP'|'INTACT_STOP'` 识别，`finally` 清 busy。`SMOLVLA_BUSY` / `INTACT_BUSY` 都要加进 `_sceneBusy()`，防止两个模型按钮同时驱臂。
- **INTACT-DiT 接口**：`tools/space_intact_bridge.py::intact_scene_action()` 解码页面 dataURL 到 `reports/live_scene_frames/intact_<side>.jpg`，用 `q0` + 样本 `skill_ctx/prev_action` 组 `scene_input:{hist:[img]*3, goal:img,...}`，先 `/space/model/api/intact/warmup`。模型前向阶段（`debug_full_flow` 阶段 2 / orchestrator `_run_models_stage`）必须调 `/space/model/api/intact/chain/flow_goal`（24d skill-only GoalDiT，`cond_dim=24`，weights `intact_scene_dit_dagger/weights.pt`），不要调旧 `/chain/flow`（806d）；页面独立 INTACT 按钮走 `/space/tray/scene/intact_action` 的 bridge 路径，验收一律回读响应里的 `cond_dim`/`dit_weights`，别凭记忆写口径。响应带 `dq6`（=`action_chunk[0][:6]`）、`action`、`action_chunk_shape`、`q_target_pred`、`cond_dim/cond_source`，并落盘 `reports/intact_scene_last.json/.jpg`。路由 `POST /space/tray/scene/intact_action`，前端 `_intactStep` 用 `dq6`。
- 🔴 **DiT 动作下发的安全口径**：`q_target_pred` 是 8 步累积终点，实测会出 `J6=4.38 rad` 这种越界值；**只下发 `action_chunk[0][:6]` 单步增量**，页面对每关节夹 `±0.15 rad/步` 再把结果夹到 `[-π,π]` 才给 `_driveQ`（350ms），原始 `q_target_pred/action` 仅留证据。350ms 步长下速度约 0.43 rad/s，低于场景 `_FLIP_JSPEED_MAX=1.5 rad/s`。不要把 `/chain/action` 的 8 维向量当 6 关节直接灌进 `_driveQ`。
- **「一顿一顿」的量化口径**：动作按钮是同步停走循环——每步先 await 480 渲染 + HTTP 推理（SmolVLA `infer_ms` 实测 540~990ms；INTACT `flow_ms` 约 450ms、端到端约 0.7s），推理窗口内臂完全静止，之后才 `_driveQ` 280~350ms；实测 5s 只走 4 步（约 1.25s/步），运动仅占约 1/4 周期，且 `_driveQ` ease-in-out 每步首尾速度归零。再叠加 SmolVLA 权重是 metaworld、动作相邻步会反向抖动 ⇒ 视觉上必然一顿一顿。回答前先按 `步数/墙钟时间 + infer_ms` 给数；要顺起来需把算和动重叠（动作块排队插值、后台预取下一步）或延长驱动覆盖推理，只调 `dur_ms` 不能消除等推理的停顿。
- **验证（无头 CDP，不动用户可见页）**：另开 `--remote-debugging-port=9446` + 独立 user-data-dir 的空头 Chromium，打开精确 `/space/tray/scene`，等 `typeof window.__INTACT_LOOP_DRIVE==='function' && window.__SCENE_CLIENT` 后 `document.getElementById('bIntact').click()`；4s 后读 `__INTACT_LOOP_STATE.steps / __INTACT_IS_RUNNING() / button.textContent / #stat`，再点一次读 `__INTACT_LAST`（`ok/steps/tcp_before/tcp_after/q/cond_dim/out_of_domain/image_source`）。实测：3 步/4.2s、每步 Δq 被夹到 0.15、TCP `[276.19,79.87,109.85]→[432.24,-84.46,205.51]`，再点停止正常恢复按钮。验完 `pkill -f 'remote-debugging-port=944[56]'` 并回读 `arm_state.json` active client 仍是用户可见页；服务端 Python 字符串页面改动需 `py_compile`+restart，用户页按 F5 后才加载新 JS。

### 4.5 模型动作摆盘：F5 / `auto_model` / `load_model`

这是 `auto` 之外的模型驱动档：`vision(YOLO)` → `models(全部最新模型真前向)` → `load_model`。

1. **编排**：`space_orchestrator_service._sequence()` 接受 `auto_model`/`model_load`，返回 `[('vision','vision'),('models','models'),('model_load','load_model')]`；`_run_task()` 给 `load_model` 透传 `limit` 并保留 `placed/results/model/mode/steps` 等结果字段；`space_exec_service` 的白名单要加 `load_model`（及 `model_load/model/模型摆盘` 别名）。`debug_full_flow.py` 的 `stage_drive(driver='model')` 发 `task=auto_model`，`--driver rule` 才发旧 `auto`。
2. **页面 `runModelLoad(opts)`**：取 `_redSrcSlots(side)` 的源件与空槽，逐段调用 `_smolvlaTcpTo(side, goal, ctx, opts)`：每步用 `window.__S.viewFrame('top',224,224)` 真渲染 → POST `/space/tray/scene/smolvla_action` 带 `goal_xyz`（显式目标，`latch_goal`/默认 `_pick_goal` 不要混用）→ 响应 `target_xyz` → IK → `_driveQ`；到件后 `scene.attach(g)` + `CARRY.add(g)`，`ctx.carry=g`，每步 `_carryApply(ctx,{x:arm.tcp[0],...},0,null,1)` 跟 TCP；到槽后 `ctx.carry=null`、把 `g.position` 写槽中心、恢复起始四元数、`refreshCnt()`，最后高位退一步。段序：源上方 z=300 → 取件 p.z+1 → 抬到 z=300 → 绕基座（R 侧 `[-350,0,300]→[0,-350,300]→[350,0,300]`）→ 槽上方 → 槽 z（直上直下，不穿桌）。
3. **IK 多起点**：`ikSolve(arm.q)` 单种子在回程/换侧会卡局部极小（实测 `[-595,-62,300]` 残差 44.4mm 报不可达）；固定用多起点：当前 q → home q0 → q0 的 `±0.45/±0.9` 扰动，各自跑 CCD 120×5 次取最小残差，≤3mm 可提前停，>9mm 才失败；选中解若最大单关节变化 >0.6rad，按 ≤0.6rad 分段插值多次 `_driveQ`（禁止瞬移）。
4. **停止与状态**：`_modelLoadStopNow()` 置 `MODEL_LOAD.on=false; tok++` 并取消 `DRIVE_TOK/DRIVE_BUSY`；`MODEL_LOAD.on` 必须进 `_sceneBusy()`；`action==='stop'/'reset'` 里一并调用 `__SMOLVLA_STOP/__INTACT_STOP/__MODEL_LOAD_STOP`。**程序化停止只调 STOP 函数，绝不能紧接着 `.click()` 同一按钮——它是 toggle，会重启循环。**
5. **实测口径（本机）**：`auto_model` 一件约 52~60s（全流程 `debug_full_flow --limit 1 --reset` 约 78.6s），页面约 90~98 步、pick 误差 2~4mm、place 3~8mm；取件前 `reset` 可清盘和臂位。旧浏览器标签页不加载新 JS：若可见页仍是旧 `load_model` 缺失版本，F5 阶段 4 会失败，交付说明必须让用户刷新一次 `/space/tray/scene` 再按 F5；自验用无头页时先回读 `arm_state.json.client == window.__SCENE_CLIENT`，别被旧可见页的 sticky active client 挡住，验完 kill 无头并确认 active 回到用户页。

## 5. 场景页 UI 交互：节拍甘特 / 教师交替 / 小车布局 / 换吸盘治具

页面仍是 `tools/space_tray_scene_page.py`（Python 字符串，不是热读 HTML）。改完固定跑：`python3 -m py_compile` → 用正则抽全部 `<script>` 到 `/tmp/scene_js.js` 并 `node --check` 得 `JS_OK` → `sudo -n systemctl restart --no-block zmax-space-8888` + `sleep 3; systemctl is-active` → 浏览器回读 `window.__XXX` 状态 + 截图。页面内函数多不在 `window` 上；验证入口/状态必须显式挂 `window.__XXX`。

### 5.1 生产节拍 HUD 与步骤甘特
- `#taktHud` 固定右上 `right:12px;top:12px;z-index:60`；`body.hasTakt` 下推 `#lossPanel/#card`，不得盖住右下 `#wpp`（`420×430`、`height:430px`，继续时高度不变）。
- 甘特时间轴固定 60s、只从左向右：刻度 `0.0s/30.0s/60.0s`，不随动作时长缩放或反向；每个步骤一行并编号（红环 `1接近 2吸取 3抬起 4移载 5放置 6退出`；绿环翻面 `1吸取 2送夹 3退避 4翻面 5再吸 6放置 7停放`）；R 蓝 / L 橙；批量 4 件按 4 个模块拆账记入 `TAKT.modules`。
- 暂停按钮只冻结 HUD 刷新（`TAKT.paused` 时跳过 UI render，数据继续累积），「继续」恢复；页面文案必须说明「固定 60s 窗」。

### 5.2 教师/学生交替
- 刷新后**不自动启动教师**：仅内部 `location.reload()` 前写 `RESUME_KEY` 续跑；手动刷新清 `zmax_scene_teacher_v1`、按钮显示「教师」。点启动后按钮切「停止教师」，再点停止并清状态。
- 教师交替顺序为红环单件 → 绿环取件+翻面到 tray → 红环…；`STATE.alt` 持久化交替状态。每步预规划完整列表并按序执行，禁止清空/跳步。
- 双臂必须一起工作，禁止把 `doL` 写死 `false`。左臂单件路径曾因 ee4 单杯 IK 不可行失败，改用 ee4 4吸盘批量或按 `arm.ee4` 分支到 `_redSideRun`；左臂换单吸盘后要确认 `runRedLoad/runAltPiece` 都按 `arm.ee4` 分支，`_redSideRun4L` 在 `!arm.ee4` 会直接 throw。
- 验证：`__runAltPiece('red')` 后回读 `window.__REDLOAD/__ALT_RED_RESULT/__ALT_TEST_ERR`，要求 R/L 都 `1/1`。

### 5.3 小车布局修改
- 改小车位置必须同时改几何、`CART2/CART3.pos`、`PARK`、`STATION_CART`、`resetScene()`；否则刷新回原位或导航槽位不认。
- 红车站台、蓝车沿 +X 让位：`PARK.st=红车站台`，`PARK.fwd=蓝车 +X 位`，`PARK.aft=远侧空位`，`STATION_CART='red'`；蓝车中心 = 红车 x + `D.cart.spec.L`(≈600) + 150 安全缝。
- 所有滑动时长/空位排序距离用 `Math.hypot(dx,dy)`，不能只用 `Math.abs(dy)`（X 向布置时 dy=0 会 0ms 瞬移）。

### 5.4 换吸盘治具（双臂自换末端执行器）
- 两侧 ±Y 小桌各一套治具，底板 `180×340×10` 放 x≈250、y≈-330/+820；两工位沿 Y 间隔 170：`S` 单吸盘 y=cy-85、`Q` 4吸盘 y=cy+85；每工位 4 根锥顶定位柱、停放垫、状态 LED/占用标识。
- 用 `makeToolMesh(type)` 生成带元数据的工具 `{group,mouth,ee4,cups,ks,pitch,setPitch}`；不要直接复用 `buildArm` 的原生 `arm.mod`（缺元数据）。初始化时移除原生网格，`_tcAdoptTool` 接管。
- 停放基准 `TC_ZPARK=12`：工具组 `z = tool.mouth + 12`；机器人 TCP 下压到同高。换工具序列：去当前工具空位 → 下降到停放高度 → 释放（`arm.mod=null; arm._tool=null`，网格留在工位）→ 抬到 z=220 → 移到备用工位 → 下降 → 接管备用工具（更新 `mod/mouth/ee4/_ee4/setPitch/pitch`）→ 抬升 → 回 home 关节位。
- IK 动画用多 seed `ikSolve` + 关节线性插值 + `updateArm(arm); draw(true)`；不能用只靠 y 的旧规划。
- 刷新初始：**双臂都是单吸盘**，两套治具 Q 位各停 1 个备用 4 吸盘、S 位空，按钮 `R单/L单`；点一次「更换吸盘」→ 双臂 4 吸盘 `R4/L4`，再点回双单吸盘。换工具会改变 `arm.ee4` 能力，所有上料/教师路径必须按 `arm.ee4` 分支（右臂可变成 ee4、左臂可变成单吸盘）。
- 验证句柄：`window.__TOOLCHANGER.state()` 回 `{R,L,bays:{R:{S,Q},L:{S,Q}},busy}`；`window.__TOOLCHANGER.change()` 返回 Promise/last；换完回读状态 + `browser_vision` 确认工具/LED。看治具细节可临时 hide `#taktHud/#wpp/#lossPanel` 并用 `__CAM_LOOK` 近景/俯视，验完刷新恢复，不把隐藏 UI 留进页面。

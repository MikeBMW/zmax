# /space/tray/scene 的机器人是谁在驱动（答用户问「怎么驱动的 / 谁驱动的」）

结论先说：**页面上的机器人是浏览器里 Three.js 渲染的仿真双臂，不是真机**。驱动它的是该页面标签自己的 JS 循环
（客户端发起、自己循环），8888 服务端只是被调的推理端点，不会自己推进；全页所有驱动方式都只改前端关节 `arm.q`
（`_driveQ(side,q,ms)` 缓动写模型），**不发任何真机指令**。用户追问时照这个口径答，并把「虚拟场景演示，不代表真机精度」写明。

## 快速取证（3 个只读点）
1. `curl -s http://127.0.0.1:8888/space/tray/scene/arm_state` → 看 `page`：
   - `page.client` / `page.visible` / `page_seq`（>0 且在涨）= 有浏览器标签在连；`page.client` 就是那个标签的 id。
   - `busy` / `driving.R|L` / `action` 文案 = 页面自己上报的当前驱动，如 `SmolVLA 连续驱动中 · R臂 第 N 步`。
   - `page.ts` 是页面心跳，步数（N）在涨才说明真在跑。
2. `curl -s http://127.0.0.1:8888/space/tray/scene -o /tmp/scene.html` → 页面 JS 就是驱动代码：
   - `smolvlaDriveLoop(side)` → `_smolvlaStep()`（约 1~1.5 s/步）；`viewFrame('top',224,224)` 离屏渲染 224 帧 → POST `/space/tray/scene/smolvla_action`。
   - `POST /space/tray/scene/intact_action` = INTACT 连续驱动（DiT 输出 dq6 chunk）。
   - 两种都收敛到 IK（`ikSolve`，残差 >8mm 报错）→ `_driveQ`。
3. 最近一次推理快照：`reports/smolvla_scene_last.json`（`side` / `goal_xyz` latched / `tcp_before` / `target_xyz` /
   `delta_mm` / `action` / `infer_ms` 分解）。

## 驱动方式清单（同一页并存，按按钮/入口区分）
- **SmolVLA 连续驱动**：点页面 `bSmolvla` 按钮 → `window.__SMOLVLA_LOOP_DRIVE('R'|'L',{})` 起循环 → 每步 `viewFrame('top',224,224)` →
  `POST /space/tray/scene/smolvla_action {side,image,tcp,arm_q,instruction,latch_goal}` → `tools/space_server.py` →
  `tools/space_smolvla_bridge.py` → **同进程常驻**（`inproc_model_host`）SmolVLA（VLM 冻结 + 场景 head，4060 CUDA，
  实测 infer ~0.7 s，其中 VLM encode ~0.64 s）→ action[4] → `delta_mm = action×180` 限幅 **±45 mm/步** → IK → `_driveQ`。
  `latch_goal` 会锁最近参考样本作目标（39 维状态 z-score 归一时用到）。
  停：再点一次该按钮（变「⏹ 停止 SmolVLA」），或在控制台 `window.__SMOLVLA_STOP()`；关掉标签也一起停。
- **INTACT 连续驱动**：另一按钮/端点 `/space/tray/scene/intact_action`，输出关节 chunk，同样限幅后 `_driveQ`。
- **F5 全流程 `MODEL_LOAD`**：同样走 `/smolvla_action`，但给明确目标（goal）走 plan/IK，不是连续手遥。
- **手动/规则/计划轨迹**：走 `/space/plan/task_ik` + `_driveQ`。

## 排查小抄
- 哪个浏览器窗口 = 这个页面：`DISPLAY=:0 wmctrl -l` 看标题（`space/tray/scene · 工位场景 - Chromium`）；
  `ss -tnp | grep chrom` 看它连的本地端口（8888）；渲染进程吃 CPU 时是 `chrome --type=renderer` + `--type=gpu-process`。
  这是用户自己的标签，**别杀浏览器**，报「该标签在吃 N% CPU/GPU」。
- 8888 服务是谁：`ss -ltnp | grep :8888` 拿 pid，`cat /proc/<pid>/cgroup` 找 unit / 确认是不是同一进程在跑模型。
- 用户问「是不是真机在动」时，明确答：不是，`/space/tray/scene` 不会调 `/move_*`/真机动作接口；真机动作授权只走 8793。

## 整页按钮 → 端点 → 实际动了什么（被问「这页控制机器人到底怎么控制的 / 哪个按钮真动什么」）

按这个顺序答：先一句人话（驱动的是浏览器 Three.js 里的仿真双臂 — 改 6 个关节角 q 经 URDF 正运动学重画），再给链条，最后给「不下发真机」的证据。

| 按钮 | 走哪 | 做什么 |
|---|---|---|
| 🎮 关节 J1–J6 点动 | 纯前端 `__S.setArmQ` | 直接加关节角 + FK + draw，无服务端调用 |
| ① 视觉引导 | `POST /space/tray/scene/yolo_vision` | 页面离屏渲两帧 → 服务端子进程跑 YOLO 权重 → 4 点 PnP + 已知平面约束 → 14mm 内归槽冻结计划 |
| ② 上料 / ③ 换盘 / ⑦ 翻面 | 页面内规划 | IK → VHV 路径 → 余量/碰撞检查 → 关节平滑 → `_armAnim` rAF 逐帧写 q |
| 🤖 SmolVLA / 🧠 INTACT 看场景驱动 | `POST .../smolvla_action` · `.../intact_action` | 页面渲 224×224 顶视帧 → 模型出 action/关节增量 → 限幅 → IK/`_driveQ` → 场景右臂 |
| 自动调度 `bState` | `POST /space/skill/exec` (VEH.5.271) → `POST /space/skill/orchestrate` (VEH.5.522) | 视觉→全模型→摆盘；给页面下指令走 `GET /space/tray/scene/cmd.json?since=N` + `POST /space/tray/scene/cmd_ack`，页面轮询收到自己执行 |
| `/space/skill/exec` 的 `joint`/`tcp` 指令 | 页面 cmd 通道 | `joint` 先查场景忙再 `_driveQ`；`tcp` 先 `ikSolve`（残差 >6mm 拒） |
| 🛡 安全通道 / ◎ 引力坑 | 8888 manifold/流形服务 | 只算只显示（叠加渲染），动作不动 |
| 上报画面 / 录制 / 导出 | `/space/tray/scene/shot` 等 | 截图/视频/表格落盘 |

「不下发真机」的三条当场可核证据：
1. `tools/space_exec_service.py` 顶部注释写死「只作用于浏览器 Three.js 场景, 不下发真机 (real_send=False)。真机执行必须走 8793 授权入口 → 珞石控制器 xCoreSDK/EtherCAT」。
2. 现跑接口直接证：`curl -s http://127.0.0.1:8888/space/skill/exec` 与 `/space/skill/orchestrate` 都回 `"real_send": false`（exec 还带 `page.scene_connected: true, page_age_s` 说明页面在轮询）。
3. 页面 HTML 里 8797 只作只读数据源出现（`/api/urdf`、`/api/place_cells`、`ar_mj_q.json`）；8793 一次都不出现。真机链另走 8793 授权 → xCoreSDK/EtherCAT，回读 `zmax_data/rokae_sdk/tcp_out/latest.json` 真值。

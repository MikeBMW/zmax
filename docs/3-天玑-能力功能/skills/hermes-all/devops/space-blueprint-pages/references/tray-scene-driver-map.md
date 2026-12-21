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

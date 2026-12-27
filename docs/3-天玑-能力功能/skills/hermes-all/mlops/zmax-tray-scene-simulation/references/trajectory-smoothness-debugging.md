# 画布机械臂卡顿 / 瞬间移动 / 动作忽快忽慢 —— 取证与根治

适用：`/space/tray/scene_marvin_900_state` 这类页面，服务端 `arm_traj` 失败后回退页面本地规划时，机械臂长时间停顿、动画一顿一顿或看起来瞬移。

## 先查服务端规划是否被非轨迹开销吃光预算

1. 看 `/space/plan/health`：同一 tag 的 `ms` 是否贴着页面 `timeout_s`（症状是 `ok=false` 且 `ms≈4000/6000`，`R overRed` / `L over4` 交替失败）。
2. 看 `/space/tray/scene_tray_traj.py::_kin()` / `arm_traj()` 的热路径：**不要每次 `arm_traj` 都调 `scene_payload()`**。
   - `scene_payload()` 内部会走 `place_cells()`；它缓存 30s 过期后会去 8797 拉 `/api/place_cells`，实测约 3.8s，正好把 4s 规划预算吃光。
   - 轨迹规划只需要 URDF 和双臂 home/base：URDF 在 `_kin()` 里取一次并长期缓存；home/base 直接读本地 `arm_joints()`（本地文件，毫秒级），不要拉整份场景。
   - 修完用**真实请求**端到端回放 `T.arm_traj(payload)`（不是只调 `plan_arm`，`plan_arm` 计时会漏掉 `_kin()` 的取数开销）。
3. 失败路径的危害：页面 `fetch` 超时后回退本地 JS 规划，本地规划同步阻塞主线程数秒，页面心跳从 250ms 拉到 1s 以上，两臂同时冻结；这是“卡顿”的主要来源，不要先怀疑渲染。

## 抓真实请求做离线回放（无 CDP 时的通用办法）

```bash
# 终端 A：抓 loopback 上 8888 的完整 HTTP 流量（-B 加大缓冲，避免密集请求被丢包）
timeout 22 sudo -n tcpdump -i lo -s0 -B 16384 -w /tmp/ik.pcap 'tcp port 8888'
```

- 解析 pcap 里的 `POST /space/plan/task_ik` 请求体，按 `tag` 找 `R overRed` / `L over4`；保留 `q0 / target / Z / dir / mouth / colliders` 全套字段。
- 回放必须用**抓到的 q0**，不要拿规划完成后的 `scene.arm_state.q` 当起点（否则 `plan_arm` 会秒过，掩盖真实路径搜索耗时）。
- 抓包漏请求时优先加大 `-B`，不要只凭 raw 字节搜索 `tag` 判断有没有发过；请求体可能跨 TCP 段。

## 动作“慢动作 / 忽快忽慢”通常是页面分段时长公式

`_flipArmTo` 里按微段限速分配时间时：

```js
// 错：0.05 是秒；max(0.05, ...) 先取秒下限再 ×1000 => 每个 10mm 微段至少 50ms
const wMs = Math.max(0.05, Math.max(dq / _FLIP_JSPEED_MAX, segLen / speed) * 1000);
// 对：先算秒再 ×1000，只留很小下限防零
const wMs = Math.max(2.0, Math.max(dq / _FLIP_JSPEED_MAX, segLen / speed) * 1000);
```

- 服务端平滑后的 `qs` 是每个关节步长 ≤ MAX_DQ 的密集点（约 167 点/1.6m）；每点 50ms 会把一次大回环拖到 8.3s，甚至超 12s 被上限截断，表现为忽慢忽快/结尾突然加速。
- 限速要逐段按 `max(dq/JSPEED, segLen/speed)` 算，不能拿总转角/总时长估平均速度；圆弧段关节角速度远大于直线段。
- 页面的 `_RL.fps` 决定 `draw()` 节流帧率；30fps 对快速大回环会显得跳，改 60fps 让 q 每帧小步更新。动画积分仍保留 `dt` 上限，宁可慢放也不要在掉帧时瞬移。

## 量化验证 smoother（不靠目检）

- 高频轮询 `/space/dataspace/topics.json`（约 0.1s），读 `scene.arm_state` 的 `R.q/L.q` 和 `ts`；只在 `ts` 变化时记录 `q`。
- 以页面 `ts` 算 `dt` 与 `dq/dt`：正常应低于 `_FLIP_JSPEED_MAX`（3.1 rad/s）；若 `dq/dt` 接近上限但 `dt` 只有一帧，说明是真实快速运动而非瞬移；`dt` 出现 0.5~1.2s 的大间隔说明主线程被同步规划阻塞。
- `dp.scene.step_target` 的 tag 可能早于实际动作更新，不能用它判断当前视觉动作；以 `arm_state.q` 和 `scene.step_target` 的目标 xyz 对齐判断。
- 页面 HTML 是 8888 进程启动时烘出的：改完 Python 页面模板后，**必须重开调试进程 + 浏览器 Ctrl+Shift+R** 才会加载新 JS；不能只改文件就说生效。

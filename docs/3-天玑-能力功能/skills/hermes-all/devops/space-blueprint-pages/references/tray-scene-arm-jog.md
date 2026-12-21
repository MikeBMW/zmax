# tray/scene 关节 J1–J6 点动 (左/右臂 ±)

## 页面入口
- `/space/tray/scene` 工具栏按钮「🎮 关节 J1–J6」→ 左下 #jog 面板 (默认 hidden, 不进 embed/HMI)。
- 选臂: 右臂 R (base y=0) / 左臂 L (base y=500); 步长 1°/5°/10°/30° (-btn 类 .on); 每行 J1..J6: − / 角度 / +; 「↺ 回待机」; 底部实时 TCP。
- 底层函数 (早已有, 只是之前没 UI): `window.__S.setArmQ(side,i,d)` (rad, 累加到 ARMS[side].q[i] → updateArm → draw → 返回 TCP), `resetArm(side)`, `armQ(side)`, `armTcp(side)`。
- 按钮行为: pointerdown 立即走一步并 280ms 后每 90ms 连发; 单击 click 兜底 (pointerdown 后 700ms 内不重复计); 先 `PLAY.on` 则调 `__S.play(false)` 停播再动 (否则 tick 会盖掉 q)。
- 测试句柄 `window.__JOG={arm,stepDeg,jog(i,s),refresh,open(bool)}`。
- 💾 保存默认姿态: 面板按钮 #jSave → POST `/space/tray/scene/home` {R:[6 deg],L:[6 deg]} → `save_home_pose()` 写 `zmax_data/space_tray_scene_home.json` (原子写, 校验 6 个数 ±720°); 成功后前端同步把 ARMS[k].q0 改成当前 q; 页面加载时 `arm_joints()` 优先读该文件 (home_saved=true, pose=home_saved), 没文件才用 HOME_Q_DEG。`resetArm` (↺回待机) 也回这个已保存姿态。测试/调试点动前先 cp 备份 `zmax_data/space_tray_scene_home.json`，测完按备份原样还原（包含 `saved_at`），不要盲目恢复成 HOME_Q_DEG——用户可能已经用 💾 保存过自己的默认姿态。

## 默认姿态与 HMI 同步
- 唯一真源 = `zmax_data/space_tray_scene_home.json`（R/L 各 6 个度数 + saved_at）。scene 的 `arm_joints()` 优先读它；轻量查询 `GET /space/tray/scene/home` → `{ok,saved,saved_at,R,L}`（不要拉整份 scene.json 做轮询）。
- HMI (`space_tray_hmi_page.py`) 内嵌 `/space/tray/scene?hmi=1`；boot 后每 2s 轮询 `/space/tray/scene/home`：`saved_at` 变化且内嵌 scene 未在播放时，调 `__S.applyHomePose(R_deg, L_deg)` 原地把双臂 q/q0 改成保存值并 draw（不再整 iframe reload；仅当方法缺失才回退 reload），随后 `refreshArms()` + `updateWristFeeds(true)`，HMI 控制面板读数与 ②顶视/③俯视/④⑤腕部 图立刻刷新。判断是否需要应用要比内嵌页的 **q0** (`__S.data.arms.arms.R.q_deg`) 与保存值，不要比当前 `armQ()`——HMI 自己点动后 arm.q 本来就 ≠ 默认姿态。
- HMI 点动/复位后调用 `updateWristFeeds(true)`；同时 scene 的 `viewSig()` 必须把左右臂关节角拼进签名，否则 HMI 四路顶视/腕相机图在姿态变化后不刷新（sig 没变被跳过）。
- **镜像坑**: scene 跨窗口 `anim_state.json` / BroadcastChannel 镜像只看 `on=true` 的源头——新加载的窗口（如 HMI iframe）若镜像了别的窗口 `on=false` 停在某一步（k/f）的静止快照，会把刚保存的默认姿态覆盖成那一步的关键帧角。`setInterval` 镜像循环和 `_applyAnimState` 都要 `if(!m.on) return;`。

## 点击后的响应链 (被问「jog 点了哪里的代码响应 / jog() 是啥」)
- `pointerdown` 监听 (IIFE 里 `querySelectorAll('[data-i]')` 绑的, HTML 按钮只有 data-i / data-s 没有 onclick) → `go()` = `jog(i,s)` → `stopPlay()` → `window.__S.setArmQ(arm, i, s*step)` → `updateArm(a)` → `armPoints(q,base)` (URDF FK) → 摆圆柱段/球/法兰/TCP → `draw()` → `fmt()` 用 `__S.armQ/armTcp` 写 `#jv0..5` 与 `#jtcp`。
- 整条路**没有任何 fetch** ⇒ 服务端日志/接口都看不到，别去服务端找。
- `jog` = 点动（机床术语：按一下转一格、按住连转）。参数：`arm` R/L、`i` 0..5、`s` ±1、`step` 面板步长(rad)。
- 只停 `PLAY`（`__S.play(false)`）；②上料/⑦翻面在跑时下一帧 `_armAnim` 会把 q 盖回去。
- `setArmQ` 只做 `a.q[i] += d`，**没有关节软限位 / 碰撞 / 奇异检查**（只有「保存默认」做 ±720° 校验）；HMI 点动按钮直接调 iframe 的 `__S.setArmQ`（3°/下），只在 `|q|>2.75 rad` 时 alarm 不截断。

## 口径/坑
- 这是场景内 URDF 正解动画, **不是真机电机驱动**; 无伺服/力矩/速度模型。
- 点动后点播放 (①~⑥) 会从 q0 开始重播, 点动姿态被覆盖; 回待机 = q0 (HOME_Q_DEG / ar_mj_q.json)。
- J1..J6 顺序 = URDF joints 里 type=revolute/continuous 的 order (qi 计数)。
- 面板默认隐藏 + body.embed 隐藏列表要加 #jog; 自测用 browser_console 调 __JOG.jog() 核对 armQ 度数变化与 TCP。

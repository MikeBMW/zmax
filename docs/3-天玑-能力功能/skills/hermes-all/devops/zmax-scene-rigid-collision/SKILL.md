---
name: zmax-scene-rigid-collision
description: Use when 工位3D场景页穿桌/碰撞/吸取点显示/坐标轴. 刚体属性·胶囊碰撞·避障高度。
version: 1.0.0
author: 静静 (Hermes)
license: MIT
metadata:
  hermes:
    tags: [zmax, scene, collision, robot-arm, tcp]
    related_skills: [zmax-scene-engineering, zmax-tray-slot-presence, pose-action-execution-contract]
---

# 工位 3D 场景页: 吸嘴 TCP 与刚体碰撞

适用: `/space/tray/scene` 及同类 `space_tray_scene_page.py` 机械臂场景页的取放、避障、碰撞检查。

## When to Use
- 用户说「末端陷进桌子/穿模」「桌子上的物体能不能碰撞」「有没有做碰撞检查」。
- 机械臂取放目标位姿与实际吸嘴末端对不上，或自动上料规划失败 (`bridge-geom` / `route no-route` / `clr < 0`)。
- 给场景页的桌子/料盘/方盘/光模块/翻转电机增加 `collision/rigid` 属性。

## 核心规则

- **吸嘴式末端 TCP 目标 = 模块中心 z + 吸嘴长度 mouth + 半高 H/2**。右单吸盘 81.6mm、左 ee4 四吸盘 95.6mm (H=10 时分别 +86.6/+100.6mm)。直接拿模块中心 z 当 TCP 目标，工具会整整低 `mouth+H/2`，视觉上陷进桌子；取件、放件、翻转取放三处都要带偏移。
- **桌面上每个物体都注册成刚体**：桌面板/中间平板用 AABB，料盘用可见组 bbox，方盘用底+四壁 5 个 OBB (按组 `rotation.z` 旋转定位)，桌面光模块用绕过筛的 OBB，翻转电机用 AABB 但**跳过 `forkRot` 子树**。每个 collider 带 `{kind, label, tag, collision:true, rigid:true, cx,cy,cz,hx,hy,hz,th}`，THREE 组挂 `userData.collision/rigid`。
- **规划与运行两层都要查**：`_flipClear(arm,q)` 查 7 段连杆胶囊 + 吸嘴端面点 + 吸盘本体，返回 `{min,hits}`；规划要求 `min≥3mm` 且关节跳变 `≤0.4rad`。运行/暂停时 `checkCollisions` 对双臂当前姿态复查，穿透 (`<-0.5mm`) 立即报警/急停并报告「哪条连杆/吸盘 撞 哪个物体 深多少 mm」。
- **碰撞表必须缓存，不能每次遍历全部模块**：`refreshRigidColliders()` 预计算桌面模块 OBB 到 `RIGID.mods`、静态到 `RIGID.static`；`_rigidCollidersSnapshot()` 只 slice 缓存 + 追加不在 `CARRY` 的模块。每次 `_flipArmTo` 开头刷新；运行态按 ~600ms 节流刷新；每段连杆先按段 bbox±半径粗筛再采样。否则 800+ 模块 × 每候选姿态全表检查会把页面卡几十秒。
- **不要把搬运中的模块写进静态 OBB 缓存** (`if(CARRY.has(g)) return`)。否则松手后缓存还保留它在夹爪旁的旧位置，运行态刚体检查会误报急停并取消上料 (`{"cancel":true}`)，等下次刷新才消失。
- **接触抓取面不算穿透**：吸盘本体只在 `clearance < -0.5mm` 时计入 min/hits；取放贴合面 clearance=0 是正常的，不能让正常姿态被规划拒绝。
- **安全高位 Z 要覆盖障碍物最高点 + 最大连杆半径 58mm + 3mm 余量**。翻转电机顶高约 248mm；`Z_RED=300` 会让高位绕行余量 -7mm 导致规划报 `bridge-geom`，需抬到 380。规划失败抛 plain object 时 catch 用 `JSON.stringify(e)` 保留 `why/tag/clr`，否则只剩 `[object Object]`。
- **上线后告诉用户刷新页面**：场景页 JS 更新后旧标签页仍跑旧代码和旧暂停姿态；刷新一次才加载新碰撞逻辑并复位场景。

## 显示口径: 吸取点 vs TCP (必守)

- **控制/IK 目标用 TCP；界面显示的「目标点/圆圈/白球/当前目标面板」必须是吸取点** = `TCP - (0,0,mouth)`（竖直吸盘模型；右单吸盘 mouth 81.6mm，左 ee4 mouth 95.6mm）。场景页之前直接把 `tp` 写进 `__WP_NOTE_TARGET`，圆圈浮在模块上方 81.6mm，用户会指出「不是吸取点啊」；应传 `suction` 作为显示 xyz，并单独存 `tcp_xyz`。
- `__WP_NOTE_TARGET(side, suction_xyz, tag, tcp_xyz)`：`xyz` 存吸取点、`tcp_xyz` 存 TCP；`__WP_NOTE_TARGET_POSE` 的回配要用 `tcp_xyz`（否则姿态附不上）；`__WP_GET_CURRENT` 同时导出 `xyz`/`tcp_xyz`；`wpNowText` 标注「执行目标(吸取点)」并另列 TCP。
- `/space/dataspace` 对比表不能把吸取点和 TCP 混在同一行：左列目标与右列当前都要各拆「吸取点 xyz (mm) · 吸嘴端面」和「TCP 控制点 xyz (mm)」两行；当前吸取点由 `page[k].tcp - mouth`（`arm_state.page` 必须上报 `mouth`）派生。同一行左右列必须同一点定义，才能对齐比较。
- **目标 vs 当前差 0.05~0.2mm 不是 bug**：目标列是规划值，当前列是当前 q 经 URDF FK 算出的值，`_flipArmTo` 的 IK 在亚毫米级停（看 `__PHYS.log` 的 `maxErr`，常见 0.1~0.2mm）。任务公差 xy ±0.8mm、z ±0.4mm，别去硬贴成 0，直接说明是 IK 末端残差。

## 世界坐标系标注 (WORLD_AXES)

- 原点取 R 臂底座 `(0,0,0)`（箱体顶面）；`WORLD_AXES` Group 加 `noFit:true`，`depthTest:false`/`depthWrite:false`、`renderOrder=1100+`，不被场景遮挡也不参与相机取景。
- 三轴：X 红 `0xe11d1d`、Y 绿 `0x16a34a`、Z 蓝 `0x2563eb`；轴端加 cone 箭头和 canvas sprite 字母 `X/Y/Z`，原点黑点+白圈和 `O (0,0,0)` 标签。
- 🔴 **尺度必须按场景比例，不要按机械臂量级**：本工位场景 1600mm 长桌 + 吸嘴/底座 120mm 级，300/360/300mm 与 150/180/150mm 都被用户判「太大」；最终用 **50/60/50mm**（杆径 0.8、cone 2.6×6.5、标签 scale 0.02、原点球 2.7/1.5）。用户说「还是大，缩小 3 倍」时整套几何/箭头/原点/标签一起线性缩，不要只缩轴长。

## 7 轴 Marvin 显示臂的碰撞检查 (2026-12-28)

- `scene_marvin*` 页可见臂是 M6S 7 轴 rig (`window.__MARVIN.L/R`)，由 `__MARVIN_FOLLOW` 数值 IK 跟随旧臂 TCP；旧 6 关节臂/`__RIGID` 检查仍在但网格已隐藏 —— **旧臂碰撞闸通过 ≠ 7 轴显示臂不撞**。
- 7 轴臂的碰撞用 `mvClearQ(rig,q)`：部件 STL 采样点(≤48 点/件，跳过 `!mesh.visible`，隐藏的 Arm_L9_Link 别算) 对翻转电机各网格真实 `Box3`(跳过 `clampedModule*`) 求有符号间隙(盒内为负)。`mvAvoidQ` 在 <20mm 时先试 j1/j3/j5 ±0.35rad 重解分支(≤0.35rad 连续性闸)再走 TCP 位置雅可比零空间梯度。`MVST.clr`/心跳 `mv.clr` 上报最差间隙，`__MVWORST` 给出部件号+网格名。
- 刚性腕（Link8 / Link_Right_wrist）无法靠零空间推开：测到 R 臂在 flipS 夹持位 TCP(211,-489,286.6) 最小 13.3mm；TCP z≤270 会穿叉指 3~4mm。改显示几何或任务位姿才能彻底消除。

## 页面按钮与自动循环 (教师 / 学生)

- **先核对 URL 再改页面**：`/space/tray/scene` 的按钮在 `tools/space_tray_scene_page.py` 的 `#btns`；`/space/state-space` 是 `space_state_space_service.py` 的另一页。用户只说「页面加按钮」时先确认目标 URL，别把控件加到另一页再被追问「没看到」。
- `bTeacher`/`bStudent` 放在 `#btns` 可见区，文案精确为「教师」「学生」；改完 curl 两机 HTML 确认含 `id="bTeacher"`/`id="bStudent"` 并截图确认可见；旧标签页不会自动换 HTML，让用户强刷。
- **循环状态机必须跨 `location.reload()` 持久化**：刷新会销毁 JS，不能在同一次执行里 `reload()` 后继续 await。用 `localStorage` 存 `{on,round,step}`，`step` 0视觉引导→1②上料→2刷新→3视觉引导→4⑦上料翻面→5刷新；每步推进写盘，刷新前写下一步；页面加载后轮询 `ARMS.R/ARMS.L && window.__S` 就绪再恢复循环。
- **各动作等完成方式**：`runRedLoad()`/`runFlipLoad()` 是 async 直接 await；`runVision()` 不返回 promise 且内部 `planRound()` 异步冻结，先清 `PLAN_RUN=null; PLAN_RUN_IK=null`，再轮询 `PLAN_RUN && PLAN_RUN_IK`（上限 60s，并看 `statEl` 失败文案早退）。
- **停止必须同时清状态与取消动作**：学生按钮 `localStorage.removeItem`、置 `STATE.on=false`，并对 `REDLOAD`/`FLIPLOAD` 做 `tok++` + `on=false`；循环每一步 await 后都要检查 `STATE && STATE.on` 再写盘/刷新，否则停止后仍会 reload。
- 自检：抽出的 module script 过 `node --check`；浏览器点教师看到视觉引导→上料并持久 `step`；手工写 `localStorage` `{on:true,round:1,step:2}` 刷新应自动经过刷新并恢复 step 3，点学生必须 `localStorage` 为 null、动作 cancel；测完导航 `about:blank`，避免页面残留上报。

## 自检清单
1. 从 `page_bytes()` 抽 `<script>` 写 `/tmp/scene_check.mjs` → `node --check` 必须 `JS_OK`。
2. 浏览器注入旧姿态 `__TSC.setArmHome([旧6关节deg])` → `__RIGID.checkArm('R')` 必须抓到 `hits` 与穿入深度。
3. 真跑 `__runRedLoad({limit:1})`，等 `__REDLOAD.on===false`；断言 `done==total`、`err==null`、`__RIGID.hits().n==0`、`__PHYS.log` 每条 `minClr>3`。
4. 后台页 rAF 可能被节流，动画慢不等于规划卡死；日志在动画完成后才 push，轮询 `__REDLOAD` 而不是 30s 超时判失败。
5. 测完把测试页导航到 `about:blank`，避免继续上报 `arm_state` 覆盖用户页面。
6. 同步到 550C 后重启对应服务并回读页面含新符号 (`RIGIDCOL/__RIGID`)，本机和 550C 都回 `200` 才算完成。

实现细节与具体函数/数据源见 `references/space-tray-scene-implementation.md`。

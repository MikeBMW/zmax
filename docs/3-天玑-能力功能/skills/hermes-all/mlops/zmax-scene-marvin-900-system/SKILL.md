---
name: zmax-scene-marvin-900-system
description: Use when 查改 scene_marvin_900 系统设计.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [zmax, tray, scene, system-design]
    related_skills: [zmax-tray-scene-simulation]
---

# scene_marvin_900 摆盘工位 · 系统设计封装

## When to Use
- 要查/改/复现 `/space/tray/scene_marvin_900` 的系统设计
- 核对工艺盘序、UPH 配置、HMI、文档/Excel、视觉安全或 4 吸盘碰撞
- 要把该场景交给另一个 agent/550C 继续维护

## 三服务化边界（已合并进 8888 /space，无新端口）
- 用户定版：不再启 8831/8832/8833；全部挂在既有 `http://127.0.0.1:8888/space` 下，进程内模块 `tools/scene900_merged_service.py`。
- 感知（VEH.5.252，`/space/model/yolo` 边界）：`/space/model/yolo/scene900/state`（别名 `/space/state-space/scene900/perception/state`）。
- 规划（VEH.5.261，`/space/plan` 边界）：`/space/plan/scene900/state|/next`（POST `/plan/next|/advance|/step|/reset`）；只消费感知、只向 control 发意图。
- 运动控制（VEH.5.267，`/space/plan/ik` 边界）：`/space/plan/ik/scene900/state`（POST `/command|/reset`）；唯一执行边界，默认 simulation-only，`real_motion:true` 返回 403。
- 调度（VEH.5.522，`/space/skill/orchestrate` 边界）：`/space/skill/orchestrate/scene900`（POST `/step|/run|/reset`）；`/run` 默认跑 51 拍 = 210 件/7 盘。
- 统一别名：`/space/state-space/scene900` 及 `/space/state-space/scene900/<边界的子路径>`；`/space/state-space/services.json` 的 `scene900` 字段列出四条边界路径。
- 独立版 `tools/{perception,plan,control}_service.py` 与 `scene900_contract.py` 已归档到 `zmax_data/archive/standalone_scene900_20261224/`，systemd units 已停/禁用并移走；`8831/8832/8833` 无监听。
- 验收：`POST /space/skill/orchestrate/scene900/reset` → `POST .../run {limit:51}` 返回 `steps=51 / pieces_done=210 / trays_done=7 / accepted=51`；感知读回 `tray_occupied=30, ring=yellow, total_placed=210`；非法真机命令 403；重置为空闲态。

## 唯一真源与文件
- 3D 场景/教师/节拍 HUD: `tools/space_tray_scene_page.py`（HTML+内嵌 classic script，variant `marvin900`）
- HMI: `tools/space_tray_hmi_page.py`（默认 iframe `/space/tray/scene_marvin_900?hmi=1`）
- 服务: `zmax-space-8888`（`tools/space_server.py` 路由 `/space/tray/scene_marvin_900(.html)` 与 `/space/tray/scene_marvin/scene.json`）
- 文档真源: `docs/tray_system_design.md`；生成 `.docx`/`.pptx`: `docs/build_tray_design_docs.py`（`./gui-venv311/bin/python`）
- 9 表导出: `tools/space_tray_scene_uph.py` → `/space/tray/scene/export.xlsx`
- 页面列表入口: `tools/space_index_page.py`；硬件/相机几何: `space_marvinpro_3d_geom.py`、`zmax_data/urdf/pro_m6s_809/`
- 详细操作/坑库: 技能 `zmax-tray-scene-simulation` 及 `references/{gantt-bom-hmi-900,actual-uph-rewrite,marvin-camera-views,saf-bev-surround-safety}.md`

## 场景与工艺
- 单 tray 盘；Marvin Pro 双臂（左 ee4 4 吸盘、右单吸盘）；黄阶段双臂自动换 T 位薄片夹。
- 教师 7 盘/210 件：**红4 → 绿2 → 黄1**（每盘 30 件，红/黄直入不翻面，绿翻 180°）。
- 红源盘 `GR_tab0/GR_tab1`（灰桌 x=-370,y=50/450）；绿/黄源盘 `G_tab0/G_tab1`（y=-297.5/797.5）；第 7 盘黄满即停不再换盘。
- 单 tray 槽位每拍左右互斥分配；`_allocAltRedSlots` 给 4 吸盘侧连续 4 槽、单吸盘侧端头 1 槽；`trayActiveRing()` 按 tray 现有颜色锁色，未满只补同色，混色拒绝，防红盘最后 5 个变绿。
- 满盘自动换盘：满盘飞红车右侧 `(1180,550,5)`、空 tray 补桌面 `(530,250,5)`，重定向 `TRAYBY_ID/TRAYS/ORIG_TRAY/TRAY_IDX`；单侧空方盘立即 `runHandover()`。
- 黄色准备：`prepareYellowPans()` 把 R 车黄摞顶层 2 盘换到灰桌并更新 `home`（`window.__HEAL_HOLD` 包住 flyMoves），`_ensureToolsFor('yellow')` 双臂换薄片夹；黄 approach `slow:3`，CUP=67。
- 绿色翻面：右单件走 `_flipSideRun`（flipS）；左 4 吸盘走 `_greenFlip4L`（flipN 前后双叉，4 件分 2 批），竖向安全位 430，不传 `quat`（混合翻面件会被统一 slerp 转回）。

## UPH 优化配置（当前口径）
- 目标：红 **1208**、绿 **886**、黄 **604** 件/h；整线 **969** 件/h（红4→绿2→黄1，210 件 / 780 s = 3.71 s/件）。
- 单件节拍/阶段时长：红 2.98 s/件 · 357.6 s；绿 4.06 s/件 · 243.8 s；黄 5.96 s/件 · 178.8 s。
- 底线：红 ≥900、绿 ≥660、黄 ≥450 件/h；三色同时贴底线只有 722 件/h，不能到 969；按等余量约 1.34× 得到 1208/886/604。
- 旧 1694/720/480 是早先实跑分段平均（07:22:02–07:35:02，120/255s、60/300s、30/225s），仅作历史依据，不再作当前配置显示；旧 880/660/450 理论值、`__PHYS.log` 峰值（3636 等）都不得对外。
- 场景 HUD/曲线：`REF=969` 目标虚线；`TAKT.activeMs` 在 `TAKT.count>0 && __TEACHER_STATUS.on` 时也累计，含换盘/交接/换夹空档，整批 210 件/780 s 收敛 969；UPH 只在摆好一件时采样，10 分钟滚动窗。HMI 配置卡/右侧三色/帮助/说明同步 1208/886/604 与底线。
- 历史教训：判断节拍不要用无头浏览器墙钟（rAF 被节流、`_armAnim` dt≤33ms 会拉长数倍），用 `__PHYS.log` 的 `planDur`；教师整批对外口径按 780 s/210 件。

## 4 吸盘避障与关键约束
- **4 吸盘跨区必须抬到 Z_RED=380**：`_redSideRun4L` 的 `pick4`/`over4` 用 `HOP4_Z=Math.max(zL,PHYS.Z_RED||380)`；低位目标高+50（约 155mm）绕基座会穿 flipN `[91,980,200]`/flipS `[91,-489,200]`（叉轴 z=200）。取/放局部 50mm 抬升不变。验收看 `__PHYS.log` `L pick4/L over4`：`dir` 含 `R580`，`minClr` 正（实测 22.5/39.2mm）。
- 左薄片夹 `HOP_L_THIN` 转场同样抬 Z_RED=380；`_flipArmTo` 未传 dir 时按短弧自动选方向，左臂规划优先试 R580 防卡顿。
- 机器人本体 3 个刚体盒 + `_ROBOT_AVOID` 避开；`_FLIP_TRAVEL_MAX[0]` J1 限 4.4 rad（252°），否则红2→绿2 第4拍 `jtravel` 停住。
- 绿色拉环通孔**上下两面都画**（`makeModule` holeMat/zRingTop），否则翻 180° 后孔被遮挡像摆反。
- 碰撞/间隙验收：`__RIGID.checkArm('L'/'R')` 余量 >0、`__RIGID.hits().n===0`；连续跑 3 批绿色比单批更能暴露 flipN 路径问题。

## 相机与 SAF-01-A01
- 整机高 1570mm、台面 z=0、肩 z=1290、相机光心 z=1500；头 180×300×200。
- 头部前/后 Gemini 335（x±90,z1500,下俯35°，0.39–3.0m）；左/右 Gemini 305（y±150,内嵌,下俯35°）；胸前 Gemini 435（x=75,y=0,z=1100，嵌入，下俯40°）；顶视/环前环后 D435 俯35°。
- SAF-01-A01 环视安全：复用头部 4 相机 BEV 360°（5cm 栅格）、三级响应 减速/绕行/停止、统一安全闸；10–15Hz、端到端≤100ms、急停≤50ms；急停/安全光幕保持独立安全链；9 项验收指标见 `docs/tray_system_design.md §2.10` 与 `zmax-tray-scene-simulation` 技能的 SAF 参考文档。

## 改动后验收（固定顺序）
1. `cd /home/ubuntu/zmax && ./gui-venv311/bin/python -m py_compile tools/space_tray_scene_page.py tools/space_tray_hmi_page.py`
2. 抽内联 `<script>` 做 `node --check`（scene 页面取第 2 个大 script，HMI 取第 1 个；别把含 `</script>` 字符串的旧脚本当失败）。
3. `sudo -n systemctl restart --no-block zmax-space-8888`，轮询 `systemctl is-active`；`curl` 页面 grep `1208|886|604|目标 969`，确认无旧 `1694`/`880` 对外文案。
4. 浏览器等 `window.__S&&__S.scene`/`__TSC.marvinRobot` 就绪再取证；用 `__runAltPiece('red'|'green'|'yellow')`、`__PHYS.log`、`__GANTT`/`TAKT`、`browser_vision` 检查。
5. 改 HMI/文档/Excel 时同一口径一起改并 grep 旧值；交付前提示用户 Ctrl+Shift+R。

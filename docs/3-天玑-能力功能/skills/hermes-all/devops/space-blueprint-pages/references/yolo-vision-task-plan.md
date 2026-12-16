# 场景页 ①视觉引导 真 YOLO + 轨迹规划链

## 调用链 (8888 space)
- 前端 `space_tray_scene_page.py` `runVision()` → `visionYoloScan()`：从当前 3D 场景离屏渲染近/远 2 帧 960×720（克隆 `cam`，arms 可见，隐藏 `VIS_MARKS`/`CORR`/`BEAM`），POST `/space/tray/scene/yolo_vision`。
- 服务端 `space_server.py` 路由：把请求写到 `/dev/shm`，用 `gui-venv311/bin/python tools/tray_yolo_3d_batch.py --req ... --out ...` 子进程跑推理（8888 主进程是 `/usr/bin/python3`，不 import torch）。
- 权重 `models/yolo_tray_mod3d_pose.pt`（YOLO11n-Pose，类 0 `module_pan` / 类 1 `module_tray`，4 顶面角点；PNP + 已知水平面约束 Z）。
- 页面 `visionFromYolo()`：检测出的 3D 中心 14mm 内匹配已知方盘/料盘槽位 → 生成 `src`（`id@pan:k@x,y,z`，坐标用 YOLO 实测值）与 `occ` 占位掩码 → `roundQuery()` 走 `VISION_RESULT`；`VISION_RESULT=null` 才回退场景 truth。truth 只用于相机几何/槽位编号对齐。
- 轨迹规划：`/space/tray/scene/task.json` → `space_tray_scene_task.py:241 task_plan2(occ,n,src)`；`/space/tray/scene/task_ik.json` → `:366 task_ik()` → `space_tray_scene_ik.build()` 解关节关键帧并按 `occ|n|src` md5 缓存最近 8 份。
- `task_plan2`：空槽蛇形排序（先 x 大排，`r0` 正扫 `r1` 反扫 ...）；每个目标槽挑 XY 最近剩余源件；每件 6 航点 `approach/pick/lift/over/place/retreat`，`UP_MM=50`，所有航点 Z `+TOOL_LEN=86.6`（法兰→工件中心）。左右臂并行。
- 页面播放：`applyPlan()` 用 `task_ik` 的 `kf` 关节角线性插值；段时长 `max(240ms, dist/300mm/s, joint_deg/200°/s)/speed`。当前只仿真播放，未接真机 8793 授权下发。

## 实测基线 (2026-12-16)
- 2 帧渲染 + 推理：模型 ~2.3s、服务 ~3.2s、页面 ~3.4s；检出 49 box，48 归槽（R24+L24），1 个误检未归槽；计划 R24/L24 共 48 件；②上料正常跑到步 10/24。
- 生产 `/space/model/yolo` 仍是 `yolo_peg_live.pt`，未替换；tray3D 权重独立。

## 坑
- **离屏渲相机 K 必须与实际 canvas 像素尺寸一致**：页面 WebGLRenderer 可能 `devicePixelRatio=2`；`renderer.setSize(960,720,false)` 前若设 `setPixelRatio(1)`，捕获后必须恢复 `_oldPR` 再 `resize()`；否则图像 1920×1440 但 K 用 960×720，PnP 中心会整体放大 2 倍、全部无法归槽。
- 场景渲染前隐藏 `VIS_MARKS`/`CORR`/光束，否则干扰 YOLO；渲染后 `resize(); draw(true)` 恢复。
- 页面 `PLAY` 看门狗旧实现 `if(PLAY.lastT && now-lastT>6000) startTick()` 会死锁：`startTick()` 置 `lastT=0` 后若 rAF 被浏览器丢弃，条件永远假且 `PLAY.on=true` 卡死。改用 `draw()` 写的 `PLAY.lastDraw` 判卡，>6s 直接 `PLAY.lastT=t-60; tick(t)` 并重挂 rAF。

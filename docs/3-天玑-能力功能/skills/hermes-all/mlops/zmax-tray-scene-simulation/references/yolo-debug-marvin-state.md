# scene_marvin_900_state YOLO 调试/场景要点

## 7盘完整运行 + YOLO 调试
- 规则模式不再 skip_vision: `space_tray_scene_page.py` 7盘/单拍 body 不带 `skip_vision`; 流程开局和换盘后都发 vision。
- 规则模式 vision 动作 (`no_plan:true`) 跑 `visionYoloScan()` (两路 ringF/ringB) 并返回 ok, 不等待 plan/IK; 固定位姿走固定轨迹。**`runAltPiece()` 每拍开头还会重新 `await visionYoloScan()`**，再用这次 `VISION_RESULT` 决定源件/空槽，所以规则 7 盘每拍日志都有 YOLO 命中与耗时。
- `space_scene_runtime.py` 中 vision 超时默认 `1800s` (原 120s)。旧 120s 在调试器单步暂停时会造成 `vision after handover failed: timeout 120.0s waiting for scene page`, job phase=error 后机械臂停住; 页面 `yolo_last.ms` 会显示几十万~几百万 ms (含暂停时间)。
- 页面 `startFusionRun` 显式传 `vision_timeout:1800`。
- 规则 7 盘真 YOLO 驱动验收看 action 返回的 `vision` 字段（`nBox/srcR/srcL/busyR/busyL/model_ms/server_ms`）、runtime 日志 `YOLO ...框 源R/L ... 盘...` 与 fusion record 的 `yolo` 字段；不能只看 `vision ok` 或 `yolo_last` 更新时间。

## 场景几何 (共享 scene_marvin)
- 修改 `space_tray_scene_page.py` `scene_payload()` 的 `marvin_robot` 分支 `_DEL_XY` 同时删除 `(415,-297.5)`、`(415,797.5)` (R_tab0/L_tab0) 与 `(645,-297.5)`、`(645,797.5)` (R_tab1/L_tab1)。
- 黄桌现在只有 tray (R_tray1) + 左右三工位切换治具; 无方盘。源方盘只有后灰桌 `GR_tab0(y=50)` / `GR_tab1(y=450)`。
- 验证: `/space/tray/scene_marvin/scene.json` 中 `pan.stack_pos` 66 条, 无 `on:"table"`; `pan.mods` 792。`scene_marvin_900` 与 `_state` 共用该 scene.json。
- state 页使用 `scene_payload(single_tray=True, marvin_robot=True)`；Python 侧任何复刻页面坐标的逻辑都必须显式传这两个参数，不要用默认 `scene_payload()`（标准双 tray，灰桌 x=-660）。

## YOLO 检测/显示过滤 (红车不检测/不显示)
- 模型: `models/yolo_tray_mod3d_pose.pt`, 单类 `module`, 只输入 `ringF`+`ringB`, 800x450, `YOLO_DEVICE=cpu`。
- `visionYoloScan()` 离屏渲染两帧时临时 `CART3.group.visible=false` 并恢复, 红车不进输入图。
- `tray_yolo_3d_batch.py` `_in_target_zone`: 只保留 `ringF` 黄桌 `x∈[230,830]`、`ringB` 灰桌 `x∈[-670,-70]`、`y∈[-550,1050]`; 红车 x≈1180 丢弃。
- 前端 `yoloRenderResult()` 同样按区域丢弃旧 `yolo_last` 红车框; 单类框按光模块真实尺寸 `149.7×22.58×10mm` 画, 区域按 `side/top_z` 区分 (ringB 方盘区 cyan / ringF tray区 amber); HUD 文案“模块框/方盘区(后)/tray区(前)”。

## 2D→3D 反投影口径
- `run_frames()` 拿到 `Results` 后取 `res.boxes.xyxy/conf/cls` 与 `res.keypoints.xy`（均已在原始 800×450 像素坐标），对每个检测调用 `lift_3d_box(kxy[i], cls, K, Rwc, twc, plane_override=ztop)`；单类固定平面：`ringB`→36、`ringF`→10，`_in_target_zone` 再按目标桌 3D 范围过滤红车/非目标。
- `lift_3d_box` 把 4 个顶面关键点逐个交给 `unproject_to_plane(u,v,z0,K,Rwc,twc)`：`ray=inv(K)@[u,v,1]`（像素归一化方向）；`d=Rwc@(S_FLIP@ray)`（`S_FLIP=diag(1,-1,-1)` 做 Three 相机→OpenCV 轴约定转换，`Rwc/twc` 为相机到世界旋转/光心）；求 `twc+t*d` 与水平面 `z=z0` 的交点：`t=(z0-twc[2])/d[2]`，返回 `twc+t*d`（mm）。
- 4 个角点取均值得顶面中心 `center`，`center.z=ztop-HZ`（模块高 10mm，HZ=5）；用 `k0-k3` 得长轴 `yaw=atan2(vlong.y,vlong.x)`；要求相机标定与 `z0` 正确、`d[2]` 不为 0 且 `t>0`（函数本身无这层保护，固定俯视几何保证有效）。

## /space/model/yolo 页面（实际 YOLO3D 应用接口，只读）
- `/space/model/yolo` 不是 YOLO 推理服务本身，也不是执行入口；它是 `tools/space_yolo_page.py` 的 HTML 页面，只读 `GET /space/model/api/yolo/status`（`yolo-scene3d`、loaded/ckpt/dims/calls/last_*）和 `GET /space/tray/scene/yolo_last`（最近一次真实 `boxes`）。实际场景入口仍是 `POST /space/tray/scene/yolo_vision`；旧 2D peg 的预热/自检/取一帧真数据/检测一次/重置按钮与本页无关，已移除。
- 每次检测 JSON：页面每 1s 轮询 `yolo_last`，只在 `ts` 变化时把完整响应加入历史（去掉服务端临时加的 `age_s`），存 `localStorage`（最多 20 次）+ 每条可复制；`boxes` 字段含 `class_id/class_name/conf/center_mm/yaw_deg/top_z_mm/bbox_2d/keypoints_2d`。历史只在页面/浏览器侧保留，不是服务端永久归档。
- 3D 显示：复用 `/space/tray/scene/three.module.js` 本地 ES module（不新增端口/CDN），世界 mm、`camera.up.set(0,0,1)`（Z 上）；每框 `BoxGeometry(149.7,22.58,10)`，位置 `center_mm`，`rotation.z = yaw_deg*Math.PI/180`（与 `lift_3d_box` 的 Rz 数学方向一致，不要照抄场景页的负号）；ringF 前 tray 橙 `0xf59e0b` 平面 z=10，ringB 后灰桌方盘青 `0x22d3ee` 平面 z=36。拖拽旋转/滚轮缩放/全部/ringF/ringB/重置视角，调试读 `window.__YOLO3D_STATE={n,ringF,ringB,target,radius,theta,phi}`。
- 改 `space_yolo_page.py` 后必须重启 8888 进程才生效：`space_server.py` 在进程启动时 `import space_yolo_page` 并缓存 `PAGE`；调试形态用 VSCode Ctrl+Shift+F5 重启调试，systemd 形态用 `systemctl restart --no-block zmax-space-8888`。重启后用运行中页面唯一标记（例如 `3D 检测结果（boxes_3d 实时绘制）`）`curl` 回读，再让浏览器强刷；不要在用户正在跑任务时贸然重启。

## YOLO 结果消费链路与规则模式边界
- 服务端写完返回：响应回场景页 `visionYoloScan()` → `visionFromYolo(j)` 按 3D 位置归固定槽位（方盘 12 槽/tray 30 槽，欧氏平方 `<=196` 半径14mm、z 容差 ±8/±7），生成 `VISION_RESULT={src,occ,dets,stats}` 并暴露 `window.__VISION_LAST`/`__VISION_LAST_RAW`。
- 非规则 `①视觉引导`: `roundQuery()` 取 `VISION_RESULT.src/occ` → `planRound()` POST `/space/plan/task_plan`（经 `task_ik`）→ 冻结 `PLAN_RUN`/`PLAN_RUN_IK`，再点 `②上料` 执行。状态空间节点链另走 `space_state_space_service._run_vision()` → `_vision_map()` → `MB.put(yolo)`，`_run_load()` 用 `vis.occ_str/n_str/src_str` 发 `task_plan`。
- 服务端落盘：`zmax_data/ss_live/yolo_last_boxes.json`（`GET /space/tray/scene/yolo_last`）与 `zmax_data/state_space/scene_vision_frames.json`；`/space/model/yolo`、数据空间是只读观察者，不在执行链路里。
- 规则模式 `runAltPiece()` 每拍开头 `await visionYoloScan()`，然后 `_redSrcSlots()`/`_flipSrcSlots()` 的源件只用 `_visionPanSrc()` 从 `VISION_RESULT.dets` 的 pan 槽位生成（det slot → 已知槽位名义坐标 → 邻近实体 mesh），tray 空槽只看 `VISION_RESULT.occ[side].mask`；YOLO 异常/无框返回 false，不得静默回退 `trayOccupancy()`/`D.pan.mods` truth。单类模型不判颜色，红/绿/黄仍由 flow `kind` 与盘色状态决定。`window.__LAST_ALT_VISION` 与 action `vision` 字段/ runtime 日志/fusion `yolo` 记录每拍证据。
- 🔴 **两处 box→槽位映射必须同口径**: 场景页 `visionFromYolo()` 与状态空间服务 `_vision_map()` 都要按 3D 位置最近候选归槽，不能用 `class_id` 分 pan/tray（旧 `_vision_map` 的 `if class_id==0` 是二类模型遗留，单类下会把 tray 全算 pan/丢弃）；源盘先 `table_gray` 再 `table`；`_vision_map()` 用 `SP.scene_payload(single_tray=True, marvin_robot=True)`。验收用最新真实 YOLO 原始输出离线跑 `_vision_map`：应 `nUnmapped=0` 且 `nPan/nTray` 与框数相符；若全 unmapped 或全进 pan 就是映射/几何没对齐。
- 状态空间画布节点：`/space/tray/scene/yolo_vision` 成功返回后同步 `MB.put VEH.5.501`（帧摘要）→ `MB.put VEH.5.252`（`_vision_map` 结果，`inputs_from=['VEH.5.501']`），这样 runtime 直接调 YOLO 时画布/记忆总线也显示真实检测，而不是只有 `_run_vision` 路径有值。
- 进度判读：`GET /space/state-space/runtime` 读 `job.{task,phase,steps,trays_done,kind,fusion_mode,log}`；`fusion_state` 规则模式 `phase=pick` 表示已过 vision 在 `alt_piece`；每拍日志应有 `② alt_piece(...) ... YOLO N框 源R/L ... 盘...`；若 `phase=error` 且 `error` 是 `vision ... timeout`，任务停在视觉阶段、没有进入上料。

## VSCode 调试
- `.vscode/launch.json` 第一项 `🧪 YOLO 场景检测 · 8888 服务调试` 已设 `"justMyCode": false` 才能 F11 进 Ultralytics/PyTorch 库帧; 调试会停很多 nn.Module.__call__ → `_wrapped_call_impl`/`_call_impl`, 可在 `ultralytics/engine/predictor.py:349` / `:198` 或 `PoseModel.forward` 下断点。
- 改 Python/HTML 后必须重启调试进程并让浏览器强刷该 tab (`Ctrl+Shift+R`); 页面 HTML 是进程启动时加载的 `SCENE_HTML`。当前活动 Chromium 标签可能是 HMI, 刷新前确认 URL 是 scene_marvin_900_state。
- 🔴 全流程 7 盘 launch 不要用 `serverReadyAction: openExternally` 自动开页：浏览器已有场景页时会多开同 URL 标签，两个同角色页抢 teacher lane，旧页 stale 冻结而 runtime job 仍在推进，表现为“VSCode 运行了机器人没动”。只保留一个 `scene_marvin_900_state` 前台标签，F5 后在该标签 Ctrl+Shift+R；`document.hidden` 只停主画布绘制，Web Worker 仍跑动作。
- systemd 服务 `zmax-space-8888` 在调试时被 preLaunchTask 停, 调试结束自动恢复。

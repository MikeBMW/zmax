# 工位场景页 ① 视觉引导 / YOLO3D 服务链路

适用: `/space/tray/scene` 的「① 视觉引导」、`/space/model/yolo` 页面、`/space/model/api/yolo/*` 与 `/space/tray/scene/yolo_vision`。

## 一句话链路

页面 Three.js 场景离屏渲染 2 帧顶视图 → `POST /space/tray/scene/yolo_vision` → 同一套 YOLO3D 服务（`/infer` 或同进程 `scene_vision`）→ `YOLO11n-Pose` 4 角点 + 已知水平面反投影 → `boxes_3d` → 页面归槽生成 `VISION_RESULT` → `/space/plan/task_plan` + `task_ik` 冻结计划给②上料。

## 关键代码位置

- `tools/space_tray_scene_page.py`
  - `visionYoloScan()` (~4062): 隐藏叠加层，用临时相机渲染 R/L 两帧 960×720 JPEG；R 目标 `[650,-95,10]` az=0.5，L 目标 `[650,675,10]` az=2.4；elev=1.15, dist=1020, fov=50；带 `cam.K/mat/pos/fov/w/h` POST。
  - `visionFromYolo()` (~4005): class0→方盘槽（XY≤14mm、Z≤8mm），class1→料盘槽（XY≤14mm、Z≤7mm）；生成 `src`（`id@盘:k@检测xyz`）、`occ`、`dets`、`stats`。场景真值只做槽位映射和相机几何；位置/占用来自检测框。
  - `roundQuery()` (~3172): 用 `VISION_RESULT.occ/src` 组 `?occ=R:...,L:...&n=...&src=...`；`planRound()` 调 `task_plan` + `task_ik`；`PLAN_RUN/PLAN_RUN_IK` 冻结，②上料不重扫。
  - `runVision()` (~4102): 2.3s 蓝光束 (x=330→1030) 只是 UI 动画，不参与检测；只读不动臂。
- `tools/space_server.py`
  - 797–878: `/space/tray/scene/yolo_vision` 包装入口（校验 1–4 帧；4060 配 `ZMAX_MODEL_REMOTE` 时走 `_model_api('/infer','POST',...,svc='yolo')`；无 remote 时调同进程 `yolo_model_service.scene_vision`）；落盘 `zmax_data/ss_live/yolo_last_boxes.json`、`zmax_data/state_space/scene_vision_frames.json`。
  - 1884–1889: `/space/model/yolo` 页面由 `space_yolo_page.py` 提供；`/space/model/yolo.json` 走 `_model_api('/status','GET',svc='yolo')`。
  - 601–644 / 1750–1865: `/space/model/api/yolo/*` 解析 `/yolo/` 前缀，GET `/status|/health|/graph`，POST `/infer|/reset|/warmup|...`。
- `tools/yolo_model_service.py`
  - 权重 `models/yolo_tray_mod3d_pose.pt`；`IMGSZ=768`、`CONF=0.25`、`IOU=0.45`。
  - `_warmup()` (~171) 单例加载 `YOLO(ckpt)`；`_scene_vision()` (~267) 调 `tray_yolo_3d_batch.run_frames()`；`_infer()` (~353) 接受 inline `frames` 或 bag 并调同一 `_scene_vision`；HTTP `/infer` 485–492。
- `tools/tray_yolo_3d_batch.py`
  - `run_frames()` 28–69: 解 dataURL → `cam_from_meta` → `model.predict` → 取 boxes + 4 keypoints → `lift_3d_box`；输出 class_id/name、conf、center_mm、yaw_deg、top_z_mm、bbox_2d、keypoints_2d。
- `tools/tray_yolo_3d_eval.py`
  - `unproject_to_plane` (~31) 像素射线与已知顶面 z 平面求交；`lift_3d_box` (~38) 4 角点均值中心、`k0-k3` 长边算 yaw、center z=top_z-H/2、8 角点；class0 顶面 z=36、class1 z=10；这是“4 角点反投影+平面约束”，不是迭代 solvePnP。

## `/space/model/yolo` 与 scene 专用接口的关系

- 同一份权重、同一个 yolo 服务实例（`service=yolo-scene3d`）；`shared_by: ['/space/model/yolo','/space/tray/scene/yolo_vision']`。
- `/space/model/yolo` 是模型状态/推理查看页，`/space/model/api/yolo/*` 是它的 HTTP API。
- `/space/tray/scene/yolo_vision` 是场景专用薄包装：多做了帧数校验、转发 `/yolo/infer`、缓存原帧、落最近检测框；不是第二个模型。
- 当前本机 4060 的 `/space/model/api/yolo/status` 返回的 ckpt 是 550C 的 `/home/intel/zmax_models/...`、`device=xpu`，说明本地 `space_server` 经 `ZMAX_MODEL_REMOTE=http://192.168.23.70:8890` 代理到 550C。

## HTTP 不是文件路径

- 页面 `fetch('/space/model/api/yolo/status')` 是一次本机 HTTP(TCP) 请求；8888 的 `space_server._model_api()` 再按环境决定：
  - 有 `ZMAX_MODEL_REMOTE`：`http.client` 发到 `http://192.168.23.70:8890/yolo/<sub>`（LAN TCP 网络调用）。
  - 无 remote：通过 Unix socket `zmax_data/run/yolo_model.sock` 发 HTTP 报文（本机 IPC，不走网卡）。
- 要收口时可以让场景接口只做纯转发，或页面直接调用 `/space/model/api/yolo/infer`（已支持 frames）；模型服务始终只有一套。

---
name: sim-truth-yolo-3d-bbox
description: Use when 用仿真真值训YOLO输出3D bbox。
version: 1.0.0
author: Hermes Agent
license: proprietary
metadata:
  hermes:
    tags: [sim2real, yolo, yolo-pose, 3d-bbox, synthetic-data]
    related_skills: [yolo-3d-perception-chain, ar-scene-auto-evolution]
---

# 仿真真值 → YOLO 3D bounding box

## When to Use
- 场景/仿真里有精确 3D 位姿真值，要让 YOLO 检测每个光模块并输出 3D bounding box
- 需要从零生成合成检测/关键点数据集（无人工标注）
- 固定/标定相机下，目标水平摆放在已知平面（方盘/料盘/托盘/桌面）

## 核心架构（不要直接训 3D 回归头）
1. 场景真值 → 合成 RGB + 标签：每模块输出 **类别 + 4 个顶面角点**（YOLO-Pose keypoints）。
2. 训练 YOLO11n-Pose，2 类区分支撑面（如 `module_pan` / `module_tray`）；类别决定已知顶面高度 `top_z`。
3. 推理几何层：4 个 keypoint 像素沿相机光线打到世界水平面 `z=top_z` → 4 个世界角点 → 中心 XY=均值，中心 Z=`top_z - H/2`，yaw=长边方向，3D box 8 角点由 `center ± (L,W,H)/2` 旋转 yaw 得到。
4. **Z 来自类别/已知平面先验，不是图像深度**。对非水平、未知层高、任意相机必须加深度相机或专用 3D/深度头；单目纯 6DoF PnP 对小平面目标 z 误差可放大到 ~30mm。

## 必守的坑（会直接把标签/指标做废）
- **模块先 reparent 到 scene 再按世界坐标摆放**：场景模块常挂在盘/架 Group 局部坐标下，只改 `m.position` 会叠父级偏移，标签整批错位。做法：`S.scene.attach(m)` 后设世界槽位与 yaw，`updateMatrixWorld(true)`。
- **先验 GT 角点自检相机链**：用真值 keypoint 跑一遍反投影/PnP，误差应≈0（机器精度），再判断模型误差；否则先修坐标变换。
- **相机系转换**：Three.js 相机 x右/y上/−z前，OpenCV x右/y下/+z前 → `S=diag(1,-1,-1)`；`cam.matrixWorld.elements` 列主序 `reshape(4,4,order='F')`；`K` 由垂直 FOV 得 `f=(H/2)/tan(fov/2)`。
- **截图前过滤部分出框模块并隐藏后重渲染**：画面里有件但无标签 = 脏训练。4 个顶面角点、8 个 bbox 角点都需在画面内(留 2~3px)。
- **翻转增强会打乱关键点顺序**：合成数据训练设 `fliplr=0, flipud=0, degrees=0`；标签 keypoint 顺序固定（如 `(+hx,-hy,+hz),(+hx,+hy,+hz),(-hx,+hy,+hz),(-hx,-hy,+hz)`）。
- **平面选择不能靠边长三角硬猜**：边长三角误差猜错平面约 25%，中心误差从 ~2mm 退到 ~9mm；用显式类别（盘/料盘）决定 `top_z`。
- **ultralytics runs_dir 会改落盘路径**：相对 `project` 常落到 `runs_dir/pose/<project>/<name>/weights/`；训练后查日志/`save_dir` 明确拷贝 `best.pt`。
- **生产权重隔离**：不要覆盖在役 `models/yolo_peg_live.pt`；新模型独立权重；权重/合成数据集按仓库规则不进 git（`models/` 通常被忽略），只提交工具脚本与报告。
- **验收不只跑 mAP**：必须跑 3D 几何评测（Hungarian 匹配 GT，报 center XY/Z、yaw、P/R/F1、类别正确率），并用原场景不重新摆件复核 1~2 帧。

## 推荐流程
1. 读场景真值/槽位：光模块 `L/W/H`、方盘与料盘槽位世界中心及 `top_z`；两类支撑面分别标类。
2. `tools/tray_yolo_3d_synth.py` 生成随机摆放 + 随机机位合成图（train 480 / val 80 起步，960×720，随机 HV/曝光，机位俯仰约 45~86°），把相机 `K/matrixWorld` 和每模块真值写进 meta JSON。
3. 先画框/4 角点 overlay 目检 3~5 张：框贴模块、角点贴顶面四角、无漏标/错位后再批量生成。
4. 复制 ultralytics `yolo11-pose.yaml` 为自定义 4 关键点 yaml（改 `nc` 与 `kpt_shape: [4,3]`）；用 `YOLO(custom_yaml).load('models/yolo11n.pt')` 迁 backbone/neck。
5. 训练起点：`imgsz=768, batch=8, epochs=45~60, workers=4, device=0, amp=True, mosaic=0, mixup=0, fliplr=0, flipud=0`（合成简单场景 480 图在 4060 约 6~7 分钟）。
6. 评测：`tools/tray_yolo_3d_eval.py --split val --weights <新权重> --vis ...`；推理：`tools/tray_yolo_3d_infer.py --image ... --cam-json meta.json --out ... --vis ...`。

## 详细 recipe 与已验证基线
见 `references/tray-scene-yolo-pose-recipe.md`（数据格式、CDP headless 渲染坑、训练/评测命令、验收数字与局限）。

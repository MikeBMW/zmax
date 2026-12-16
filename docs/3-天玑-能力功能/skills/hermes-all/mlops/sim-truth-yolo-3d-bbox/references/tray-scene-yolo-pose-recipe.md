# 场景真值 → YOLO-Pose 4 角点 → 3D bbox 详细 recipe

适用：固定/标定相机、水平摆放的光模块（方盘/料盘/托盘），场景里有精确 3D 真值。

## 1. 数据生成（Three.js scene 页 → 合成图 + 真值）

工具入口（仓库内）：`tools/tray_yolo_3d_synth.py`。

页面侧 JS 要点：
- 找模块：`scene.traverse(o => { if (o.isGroup && o.children.filter(c=>c.isMesh).length===4) mods.push(o); })`。
- **先 `S.scene.attach(m)` 再摆放**（模块原本在盘/架 Group 下，有父级局部偏移）。
- 隐藏干扰：`S.arms` 的 `segs[].mesh / balls / tcpMesh / tool / mod`，以及 `visMarks`、`corridor` 组；只保留盘、料盘、桌面。
- 槽位真值：方盘按 `mW+2mm` 节距沿盘长排布，`z=盘心z + H/2 - mH/2 - 4`；料盘按 `nX/nY/mX/mY/gap` 槽位公式，`z=盘心z + T/2 - mH/2`；模块 yaw 按场景约定（常见 0）。
- 每张随机摆 12~34 个模块进合法槽位（不重叠），随机机位（方位 0~360°、俯仰 45~86°、距离约 900~1220mm 使目标区占画面），随机曝光；`cam.up` 用水平向量 `(-sin(az),cos(az),0)` 避免近俯视退化。
- 离屏渲染：`renderer.setPixelRatio(1); renderer.setSize(W,H,false); renderer.render(scene,cam); canvas.toDataURL('image/jpeg',0.92)`，同一个 JS task 取图。
- 相机 meta 保存：`K=[f,0,W/2,0,f,H/2,0,0,1]`，`f=(H/2)/tan(fov*pi/360)`，`mat=cam.matrixWorld.elements`（列主序）。

### CDP headless Chromium（snap 版）
- snap Chromium 的 `--user-data-dir` 必须放 snap 可访问路径：`/home/<user>/snap/chromium/common/cdp-profile`（放 `~/.hermes/...` 会 `SingletonLock Permission denied`）。
- 启动：
  ```bash
  chromium --headless=new --no-sandbox --disable-dev-shm-usage \
    --remote-debugging-port=9333 --user-data-dir=~/snap/chromium/common/cdp-profile \
    --window-size=1280,800 --use-gl=angle --use-angle=swiftshader about:blank
  ```
- Python 用 `gui-venv311` 的 `websocket-client` + `urllib` 拿 `/json` 的 page `webSocketDebuggerUrl`；`Runtime.evaluate` 里用 IIFE 并把参数 `json.dumps` 内嵌。

## 2. 标签格式与坐标自检

YOLO-Pose 每行：
```
cls cx cy w h x1 y1 v1 x2 y2 v2 x3 y3 v3 x4 y4 v4
```
全部按图宽高归一化到 0..1；`v=1` 可见。bbox 用投影 8 角点的 min/max；4 keypoints = 模块顶面局部角点 `(±hx,±hy,+hz)` 的矩阵变换投影；固定顺序如 `(+hx,-hy),(+hx,+hy),(-hx,+hy),(-hx,-hy)`。

自检（必须先做）：
1. 用 GT keypoints + `cv2.solvePnPGeneric(..., SOLVEPNP_IPPE)` 或平面反投影，与 GT `center_world` 比：应为 ~1e-12 mm；不是则坐标矩阵/翻转写错了。
2. overlay 目检：框贴合每个模块、4 个黄点在顶面四角；先确认 3~5 张再批量。
3. 隐藏框不全的模块后重渲染，保证画面中的模块都有标签。

相机转换：
```python
K = np.array(meta['cam']['K']).reshape(3,3)
M = np.array(meta['cam']['mat']).reshape(4,4, order='F')  # Three column-major
Rwc, twc = M[:3,:3], M[:3,3]
S = np.diag([1., -1., -1.])  # Three camera -> OpenCV camera
# pixel -> plane z0
d = Rwc @ (S @ (np.linalg.inv(K) @ [u,v,1]))
t = (z0 - twc[2]) / d[2]
P = twc + t*d
```

## 3. 训练

- 数据集目录：`images/{train,val}`、`labels/{train,val}`、`meta/{train,val}/*.json`、`data.yaml`。
- 自定义 YAML：复制 ultralytics `cfg/models/11/yolo11-pose.yaml`，改 `nc: 2`、`kpt_shape: [4,3]`（例如存为 `yolo11-pose4.yaml`）。
- 初始化：`m = YOLO('.../yolo11-pose4.yaml'); m.load('models/yolo11n.pt')`，日志 `Transferred 541/541 items`。
- 预训练权重可从 GitHub release 下载（`yolo11n.pt` / `yolo11n-obb.pt`）；网络受限时再走镜像代理。
- 超参：`imgsz=768, batch=8, device=0, workers=4, epochs=45~60, amp=True, cos_lr=True, fliplr=0, flipud=0, degrees=0, mosaic=0, mixup=0`，轻微 hsv/scale/translate jitter；`seed` 固定。
- 训练后从日志找 `save_dir`（ultralytics 可能把相对 project 落到 `runs_dir/pose/...`），拷贝 `weights/best.pt` 到目标路径并备份到数据目录。

## 4. 评测/推理骨架

- 类别用于平面：`TOP_Z = {0: pan_top_z, 1: tray_top_z}`；`center = [top_xy_mean, top_z - H/2]`；`yaw = atan2(pts[0]-pts[3])`（长边方向）；输出 8 角点与 `size_mm=[L,W,H]`。
- 匹配：检测框 3D 中心与 GT 中心做 Hungarian（`scipy.optimize.linear_sum_assignment`），门限取 ~60mm（小于一个模块长度，避免跨件乱配）。
- 报：P/R/F1、center mean/median/P90/P99/max、XY、Z、yaw、2D keypoint px 误差、class_acc。
- 目检图要画**全部 det** 的 3D 线框+中心红点；只在匹配循环里画会只出 1 个框，误导验收。
- 真页面复核：不重新摆件，用自定义机位截原场景 1~2 帧，GT 从场景 matrixWorld 取，再跑同一推理模块比 3D 中心；比只测合成 val 更有说服力。

## 5. 已验证基线（合成 val，960×720，480/80 图）
- 模型：YOLO11n-Pose 2类(方盘/料盘) + 4 顶面角点，2.65M 参数，768 输入，45 epoch，4060 Laptop 约 389s。
- val：P 0.989 / R 0.998 / F1 0.993；3D 中心 mean 2.29mm / median 2.03mm / P90 4.12mm / max 12.05mm；yaw mean 1.23°；类别正确率 1.0。
- 原场景复核：每侧 24 个桌上方盘模块 24/24 检出，中心误差均值 2.7~4.6mm（一侧多 1 个 FP）。
- 对照：单类 + 边长三角猜平面：中心均值 ~9mm、约 25% 猜错平面 z 偏差 26mm；说明必须用类别/已知平面。

## 6. 文件与交付
- 工具脚本：`tools/tray_yolo_3d_synth.py`（数据）、`tray_yolo_3d_train.py`（训练）、`tray_yolo_3d_eval.py`（评测）、`tray_yolo_3d_infer.py`（单图 3D 推理）。
- 权重：`models/yolo_tray_mod3d_pose.pt`（`.gitignore` 的 `models/` 下）+ `zmax_data/tray_yolo_3d/weights/...` 备份；数据集/可视化在 `zmax_data/tray_yolo_3d/`；报告 `REPORT.md`。
- 生产 `/space/model/yolo` 的在役权重 `models/yolo_peg_live.pt` 不要被覆盖；新模型是独立权重/独立推理。

# 三维场景连续动作平滑回放与画面闪烁排查

适用：Z-MAX `/space/tray/scene` 这类 Three.js 场景页出现「卡顿 / 瞬间移动 / 往复 / 画面时清时糊 / 屏幕闪烁」；服务端按航点做 IK/避障规划，页面只负责回放。

## 1. 先量三样，不要猜

1. **页面真实帧率**：`ffmpeg -f x11grab -framerate 30 -video_size 1040:600 -i :0.0+600,120 -t 15 /tmp/arm.mp4` → 抽帧 → 相邻帧 diff。
   - diff 呈 `0,0,1.97,0,2.12,0,1.98…` ≈ 每 0.13s 出一帧 ⇒ **约 7fps**，不是「动作卡顿」而是渲染只有 7 帧/秒。
   - 无 GPU/无 `/dev/dri` 时 Chromium 走软件 WebGL；`lspci | grep -Ei 'vga|3d'`、`ls /dev/dri` 先确认底座。
   - 录制前 `wmctrl -l` 找场景窗口并 `wmctrl -i -a <win>` 置前，否则录到别的窗口。
2. **服务端规划耗时**：`GET /space/plan/health` 看 `last` 的 `ok/why/ms`；`ms > timeout_s` 且 `why=timeout` ⇒ 页面会超时回退本地规划。
3. **页面里所有会改画布大小的调用**：`grep -n "setPixelRatio\|setSize" tools/space_tray_scene_page.py`。运行中切分辨率、切 pixelRatio、为拍照临时 resize 主画布都会造成「时清时糊 / 整屏闪」。

## 2. 平滑的架构：服务端整轮预规划，页面纯回放

不要每个航点发一次 HTTP 再等结果；一次超时就会在动画中途回退到页面本地同步规划，主线程阻塞且轨迹换线 ⇒ 跳变/往复。

- 在已有 `/space/plan/task_ik` 上增加 `mode="arm_batch"`（不新开端口）：
  - payload：`side/q0/steps[]`；每步 `{tag,target,Z,dir,carry}`；顶层 `colliders` 与 `colliders_carry`；`timeout_s` 为每步上限。
  - 服务端按上一步 `qs[-1]` 连续规划；`carry=true` 的步用 `colliders_carry`（剔除本轮被吸走的工件碰撞体，与页面 `CARRY` 快照一致）；返回 `plans[]`，每项含 `ok/tag/qs/n/len/maxDq/minClr/maxErr/dir`。
  - 某步失败即停止并返回已成功前缀，页面只缓存成功项，缺的步再走单航点回退。
- 页面预规划点：
  - 单件红色循环 `_redSideRun`：6 航点（approachRed/pickRed/liftRed/overRed/placeRed/retreatRed）一轮；
  - 4 件批次 `_redSideRun4L`：每个批次开始前规划 pick4/lift4/over4/place4/retreat4；
  - 绿色翻转 `_greenFlip4L`：按「取件 → 上叉/翻面 → 下叉取回 → 二次上叉/翻面 → 下叉取回 → 放 tray」分阶段预规划，翻面动画期间不夹带规划请求。
- 页面缓存与命中：
  - `_ROUND_CACHE = {R:[], L:[]}`；`_preplanRound()` 每次只清本侧缓存，不跨侧清；
  - 缓存项键 = `side + tag + target(≤0.8mm) + Z`；`_flipArmTo()` 入口先 `_roundTake()` 命中就直接回放 `qs`，未命中才发单航点请求；
  - `_preplanRound()` 生成 `colliders_carry` 时临时把本轮将被吸的模块组加入 `CARRY` 再取 `_srvCollidersSnapshot()`，取完立即恢复，避免污染页面状态。
- 规划等待放在**动作开始前**；页面等待期间显示「规划中」，不要让动画线程等待网络。

## 3. 页面回放参数

- 段时长按逐段限速（单位 ms）：
  ```js
  Math.max(2.0, Math.max(dq/_FLIP_JSPEED_MAX, segLen/speed) * 1000)
  ```
  不要写成 `Math.max(0.05, …) * 1000`：那是每 10mm 微段强制 50ms，167 点微段被拖成 8s、长路径被 12s 截断。
- 播放端独立限速：线速度 ≤0.9 m/s、关节 ≤1.8 rad/s（规划器仍可按 1.7 m/s 算节拍），30fps 下每帧位移 ≤30mm。
- 插值用缓动进度 `e` 查 `segCum`，起停有加减速；线性 `k` 只用于进度显示。
- **禁止运行中改刷新率/分辨率**：`renderer.setPixelRatio(1)` 固定；工作/静止切换不得改 PR，也不得在动作中 `setSize` 主画布。

## 4. 渲染性能根因与修法

- 810 个模块 × 每模块 5~13 个 mesh ≈ 4000+ draw call，软件 WebGL 下每帧 ~140ms（≈7fps）。
- 每模块合并成 **1 个 mesh + 顶点色**，几何按颜色/形状变体缓存共享（`_MODGEO` / `_MOD_VCO*`）；`moduleRingOf` 优先读 `userData.ring`，回退才按材质颜色；可见性重置按 `userData.isModule` 或原 4 子 mesh 判据。
- `visionYoloScan()` 拍 YOLO 帧**不能把主画布临时 resize 到 800×450**：用独立离屏 `THREE.WebGLRenderer({preserveDrawingBuffer:true})` 设置同尺寸渲染，`toDataURL` 从离屏 canvas 取；主画布不 resize、不重绘，屏幕就不闪。

## 5. 服务端规划器提速

- `_kin()` 不得调 `scene_payload()`/`place_cells()`：其中 8797 `/api/place_cells` 一次 3~4s 会吃光规划超时；只读 URDF 与双臂 `home/base` 并缓存 `Kin`。
- 纯 Python FK 是热点：`_mm`/`_mv` 展开成标量乘法加法（保持乘法/加法顺序以保持与 JS 同值），`_arot` 轴在 `Kin` 初始化时归一化缓存。实测热态 L 4 件 5 航点批次 1.18s（冷启动含 URDF 获取 2.8s）。
- 验收：`gui-venv311/bin/python -m py_compile tools/space_tray_scene_traj.py tools/space_tray_scene_page.py tools/space_plan_service.py`；提取页面内嵌 JS 做 `node --check`；直接调 `arm_batch` 记录 `wall/ok/plans[].len/maxDq/minClr/maxErr`；页面改动需重开调试会话 + `Ctrl+Shift+R` 后在真实窗口复录帧差。

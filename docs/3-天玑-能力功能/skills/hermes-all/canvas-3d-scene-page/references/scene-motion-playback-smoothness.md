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

## 6. 「跳回初始位置 / 没有惯性」的根因与硬规则

用户说「手臂移动到后面又突然跳回初始位置」「不能瞬间移动，要有惯性」时，先把所有会写 `arm.q` 的路径列出来，不要只调速度。

- 🔴 **禁止任何路径直接 `arm.q = arm.q0`**：常见会在 `finishSide()`（镜像/回放结束）、`resetArm()`、旧窗口 `_applyAnimState()` 结束时直接硬设初始关节。只要另一个标签页/旧动画镜像在驱动，主页面收完 anim 状态就会把臂瞬移回家。
  定式：① 页面执行 `REDLOAD/FLIPLOAD/DRIVE_BUSY` 时，`_applyAnimState()` 直接 return，不接受外部镜像姿态；② `finishSide/resetArm/resetScene` 全改走 `_smoothArmsHome()`（时间驱动、两端 0 速度、逐帧硬限幅，不写 `arm.q=q0`）；③ 清点 `grep -n 'arm.q =\|arm.q0' page.py`，每个写入点要么是 `_armAnim` 的插值帧，要么是显式平滑循环。
- 🔴 **播放曲线必须两端速度为 0**：`_easeIO(k)*0.5 + k*0.5` 在 k=0 导数 0.5、k=1 导数 0.5 —— 起步瞬间已有半速、终点直接停，看起来就是抽一下/撞停，没有惯性。用梯形速度曲线（加速段 → 匀速段 → 减速段），峰值 1/(1-a)，a≈0.18~0.22：
  ```js
  function _easeTrap(k,a){a=a||0.2; if(k<=0)return 0; if(k>=1)return 1;
    const v=1/(1-a);
    if(k<a) return 0.5*v*k*k/a;
    if(k<1-a) return 0.5*v*a + v*(k-a);
    const r=1-k; return 1-0.5*v*r*r/a;}
  ```
  线性 `k` 只用于进度显示/查询，不用于关节插值。
- 🔴 **后台/最小化分支不能 `fn(1,1)` 直接跳终点**：`document.hidden` 时 rAF 会停，但把每一段直接设到末点仍是瞬移；`document.hidden` 可能因窗口被遮挡/切标签而误触发，用户切回时正好看到从头/跳到末尾。定式：隐藏时改用 `setTimeout(33)`（按墙钟推进 `k`），可见后继续走同一插值；播放循环尾部不要假定 `qs[N-1]` 已在限幅内就直接赋值，尾部插值循环应跑到 `max|q−qs[N-1]| ≤ 1e-3`。
- 🔴 **缓存计划首点必须等于当前臂位，否则丢弃重算**：`_ROUND_CACHE` 命中后若 `qs[0]` 与当前 `arm.q` 最大差 >0.35rad，说明计划是从旧起点/旧拍生成；走 bridge 会先把臂拉回旧起点，视觉上就是“跳回初始”。命中校验 `max|qs[0]-arm.q| ≤ 0.35rad`，超过就丢弃并走单段 `arm_traj` 从当前位重规划；bridge 的最大时长也要随差值放大（不要固定 1.2s 小窗）。
- 🔴 **后台整批预规划不得抢在首段单段规划之前**：服务端是单进程 Python（GIL），页面若在动作开始 30ms 就发整批 `arm_batch`，会先占住规划线程，使首段 `arm_traj` 和另一只臂的首段规划排队 10~20s；现象是「右臂先动完、左臂 15s 后才开始」或「命令后十几秒不动」。定式：① 动作序列开始先截 `q0Start=arm.q.slice()`；② 等首段单段 plan 返回（`_flipArmTo` 拿到 plan/bridge 后回调 `onPlan`）再异步启动整批 `arm_batch`；③ 整批的 `q0` 用 `q0Start` 覆盖，不能在 30ms 后重新读 `arm.q`；④ 双手首段动画都加入同一个同步闸，在两侧都到达第一个 `_armAnim` 时同一微任务放行，兜底超时不要设太短（≥4s），否则一侧被服务端排队就会单独先动。

## 7. 软件 WebGL 渲染性能：先量 GPU 进程与 DPR

- 🔴 **没有硬件 GPU（`/dev/dri` 不存在/软件光栅）时，`antialias:true` + `setPixelRatio(2)` 会把约 1M 像素的主画布变成 4M 像素 + MSAA 填充，主线程掉到 ~1fps**：表现不是“帧率低一点”，而是页面心跳/命令轮询都变慢，后端出现 `scene_state failed: timeout ... waiting for scene page`，然后 7 盘流程进入 `phase=error`。
  定式：`antialias:false`；`setPixelRatio(Math.min(2, window.devicePixelRatio || 1))`（DPR=1 就是原生 1×，**运行中不切 pixelRatio/尺寸**）；确认方式：`top`/`ps -eo pid,pcpu,cmd | grep chromium` 看 GPU 进程是否单核 100% + `browser_console` 读 `devicePixelRatio`。
- 🔴 **多标签/双页场景页会叠加渲染**：第二个标签不算 active client 时仍可能跑主画布的 rAF；加 `__SCENE_PASSIVE` 或 `!visible` 时不渲染主画布，只保留心跳/命令轮询，否则软件 GPU 被两份 4M 像素画布占满。
- 验收时不要只让用户看“页面能开”：同时读页面心跳 `page_age_s`/`connected` 与一次真实动作的 `started_at→done` 时长；渲染修复用头帧 `page_age` 持续 <2s 和每拍耗时判断，不要用计划/理论 UPH 替代实测。

## 8. 页面模板验收：build 时间戳会骗人

页面 HTML 是 Python 模块里的静态字符串（`SCENE_HTML`/`PAGE`，import 时生成）时，改源码后 `curl` 到的可能是旧模板：服务端按源文件 mtime 现算的 `build` 字段会变新，但 HTML/JS 仍是 import 时的旧串。
- 改完 `py_compile` 只证明源码语法；必须**重启承载该页面的进程**（8888）再用 `curl <page> | grep -c '<新函数名/新常量>' ≥1` 验收；不要只看 `build`。
- 常用新标记：新缓动函数名（如 `_easeTrap`）、新速度字面量（`Math.min(speed, 1200.0)`）、新缓存校验变量名；重启前先 `curl` 保存旧页对比，避免误用旧页特征当已上线。
- 正在跑生产任务时不能为了加载新页面而重启 8888：先如实报“源文件已改、静态模板下次重启才加载”，等任务结束/停止后重启再刷新；当前页面仍是旧代码时不要让用户以为已生效。

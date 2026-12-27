# Marvin 相机朝向与 HMI 相机视角（scene_marvin / scene_marvin_900）

## 规格与页面落点
- 头部前/后视 Gemini 335、左/右侧视 Gemini 305 的俯角在 `/space/marvinpro` 与 tray 场景页统一为 **向下 35°**。改完 grep `pitch.*30|下俯 30°|30°↓` 确认没有残留；机身上只画相机外形/平面，不画角度弧线（除非页面本来有 pitch 标注）。
- 胸前 Gemini 435：位于立柱正面中心（机器人局部 `x=75,y=0,z=1100`），**浅色扁平嵌入**、`x` 最大不超过 75（不突出），用低对比浅灰面板（如 0xd3dce6）和 3 个很小的淡色镜头点；不要画角度/弧线，只显示平面。实际相机方向朝 +X、向下 **40°**。
- 所有头部相机视角都从相机组的世界矩阵取 `position/dir/up`，再 `c.lookAt(p+dir*1000)`：
  - 前 335：`rotation.y=+MV_P`（MV_P=35°），up 的 Z 分量为正。
  - 后 335：**不要用 `rotation.y=Math.PI-MV_P`**；该旋转会把 local +Z 转成 `(sin p,0,-cos p)`，up.z 为负，HMI 画面上下倒置。用正规基 `X=(-c,0,-s), Z=(-s,0,c), Y=Z×X` 构造四元数。
  - 侧 305：用基 `X=(0,sg*c,-s), Z=(0,sg*sn,c)`（`sg=+1` 左侧，`-1` 右侧），`Y=Z×X`；pivot `y=±117.5` 让镜头前缘基本贴平头侧；相机 fov 取竖向 68°，前/后 55°，胸前 58°。

## 视角渲染钩子
- `buildMarvinRobot()` 里把相机组注册到 `window.__TSC.marvinCams={F,B,L,R,CHEST}`（F/B/L/R 是组，CHEST 是胸前 anchor 组）。
- `viewFrame` 白名单 `_VCAM` 必须同时加入 `headF/headB/headL/headR/chest/ringF/ringB/flipL/flipR`；`camPresetPose` 分支统一读 `marvinCams` 世界矩阵，`chest` 用 `CHEST`、fov 58、相机位置沿 dir 偏 0.8mm 防 z-fight。
- HMI 小窗最终映射：① 场景 3D 为 iframe 大窗；② 胸前 `chest`、③ 俯视 `top`、④ **环左** `headL`、⑤ **环右** `headR`、⑥ 环前 `ringF`、⑦ 环后 `ringB`、⑧ 左视角 `flipL`、⑨ 右视角 `flipR`。用户口径的相机标题就是「④ 环左」「⑤ 环右」，不要改回「左侧/右侧」；通道仍用 `headL/headR`。
  - **⑦ 必须用环后 `ringB`，不要恢复 `rearcam`**：灰桌两侧方盘已删，当前只剩中间 `GR_tab0/GR_tab1`（y=50/450），正好在 `ringB` 视野内；`rearcam` 会多看已不存在的两侧盘位。改相机键后 state 页与 HMI 必须一起 Ctrl+F5。环前 `ringF` 仍保持 **45°**/FOV58/朝 +X/upright（改 `TS.tilt` 时同步 `cam_ring` 规格与 HMI 标题文案）。
  - **⑧⑨ 是看翻转电机的虚拟外侧视角，不是臂载相机**：`headL/headR` 装在臂/头侧、朝 ±Y 俯 35°，会被白色机械臂挡住且只看局部，看不到翻转电机本体/长叉/底板。`flipL` 针对 `flipN`（+Y 侧双面长叉），`flipR` 针对 `flipS`（−Y 侧单前叉）；从 `D.flip_motors.units` 取对应 `fork_axis`，用外侧斜俯视：
    `tx=ax[0]-60; tz=Math.max(120, ax[2]-80); pos=[tx+160, ax[1]+sgn*430, tz+290]; lookAt(tx, ax[1], tz); up=(0,1,0); fov=58; near=5; far=30000`（左视角 `sgn=+1`，右视角 `sgn=-1`）。这个距离/角度能让电机机身、长叉夹爪、底板占据小窗中心且基本不被臂遮挡；调整位姿时同步 HMI 卡片 `.cid`/标题。
  - 如果 HMI 画面倒置，先检查相机组的 up 向量（`matrixWorld` 第二列/第三列），不要先用 CSS `transform: rotate(180deg)` 掩盖；CSS 旋转会破坏截屏/取证和后续相机复用。
- HMI 的 `updateWristFeeds()` 已经按 `img[data-cam]` 调场景 `__S.viewFrame(key,w,h)` 并写 dataURL；只改 `data-cam` 与场景白名单即可，不需要额外接口。

## HMI 多行小窗布局（超过 6 路必须改 JS）
- HMI 原布局假设“1 个大窗 + N 个小窗排成一行”：CSS `#views{grid-template-columns:repeat(N,1fr)}`、`.vw.big{grid-column:1/N+1;grid-row:1}`，JS `focusView()` 只算列不换行。新增 ⑧⑨ 后 8 个小窗照旧会让大窗只占 4 列、4 个小窗挤进第 1 行、其余落错行。
- 当前多行布局：CSS `#views{grid-template-columns:repeat(4,1fr);grid-template-rows:1fr 148px 148px}`，`.vw.big{grid-column:1/5;grid-row:1}`、`.vw.small{grid-row:auto}`；JS `focusView()` 用 `COLS=Math.min(4, NC)`、`gridTemplateColumns='repeat('+COLS+',1fr)'`，大窗 `gridArea='1 / 1 / 2 / '+(COLS+1)`，第 k 个小窗 `row=2+floor(k/COLS), col=(k%COLS)+1`，页面加载末尾调一次 `focusView(VS[0])`。验收 `getBoundingClientRect()`：大窗宽度=整个 views 宽，8 个小窗 4 列×2 行、无第 3 行空行/溢出。

## 离屏/小窗渲染隐藏叠加层
- `renderViewFrame()` 与 `visionYoloScan()` 在渲染前必须把 `YOLO_LAYER.visible=false`（`YOLO_LAYER` 是独立 Group，不要和 `VIS_MARKS` 混用），渲染后再恢复原可见性；`visionYoloScan()` 还要隐藏 `VIS_MARKS/CORR/WP_GRP`。Why: 检测框是 3D 场景里的 child，离屏帧/小窗若不隐藏会把青色/琥珀色线框烧进 HMI 画面，更严重的是把检测框像素喂回 YOLO 训练/推理输入，污染输入分布。

## 按实际 HMI 相机重训 YOLO（同源同参）
- 相机必须直接取部署页真实 `camPresetPose(key)` 的 5 路 `top/chest/ringF/headL/headR`，输出 **800×450 (16:9)**，2 类 `module_pan/module_tray` + `kpt_shape [4,3]`；不要拿旧的 R/L 斜俯视 960×720 合成数据或随机机位权重直接跑 HMI 画面。`ringB` 朝后看不到 tray/方盘槽位（可见槽位 0），本轮不纳入；训练前先逐路统计可见槽位数，0 槽的相机不要硬塞。
- **不要只拿环视四路训练来替代现有五路**: 当前 `headL/headR` 实际是头侧视（HMI 叫环左/环右）且训练标签只有 pan、没有 tray；真正环视只有 `ringF/ringB`，其中 `ringB` 训练样本为 0、`headR` Recall 约 0.5 / 3D 误差约 10.7mm（top 1.84 / chest 2.59 / ringF 2.72mm）。若用户坚持“只用环视前后左右”，必须按四路重生成 800×450 数据集、保证四路都能看到 pan 和 tray 槽位（或改相机），再同口径重训和按视角报 P/R/F1；当前最稳口径仍是 `top` 为主 + `chest/ringF` 补足。
- **源盘标签/映射口径**: 灰桌上料只剩 `table_gray` 的 `GR_tab0/GR_tab1`；YOLO 产物映射与规划服务都必须优先 `on==='table_gray'`，没有时退回 `table`，否则灰桌检测框全进未归槽、规划只用黄桌装饰盘。
- 生成器真源 `tools/tray_yolo_3d_synth_actual.py`：通过 CDP 打开场景页直接调页面相机/场景数据，而不是自己复刻相机公式；生成时隐藏机械臂与 `YOLO_LAYER`（与训练显示口径一致），记录每帧 `cam`、槽位/件世界坐标到 meta。
- 🔴 **槽位去重**：场景里 `R_tray1` 与 `L_tray1` 是同一物理 tray 的别名，世界坐标都 `[530,250,5]`；直接遍历模块会生成重复 bbox/槽位标注（曾让首次训练全部无效）。按世界坐标+bbox 去重后唯一合法槽位为 **72** 个；训练集/验证集用去重后的 400/80 帧。
- 🔴 **模块筛选按语义标记**：用 `g.userData.isModule`（不是 `children.length===4`）；黄模块带散热片/拉环双面孔后子节点数会变，按 child 数会漏/错标。
- 🔴 `window.__DBG` 在页面里可能被后续 IIFE 第二次赋值覆盖；要暴露新字段时合并进已有对象，不要直接再写 `window.__DBG={...}`，否则旧字段（`ARM_*`/槽位可见性/`ikSolve`）丢失。
- 服务端帧数闸要与实际路数同步：`/space/tray/scene/yolo_vision` 及 `tools/yolo_tray_3d_worker.py` 的 `if not frames or len(frames) > 4` 改为 `> 8`（页面发 5 帧）；页面 `visionYoloScan()` 改用 5 路，`visionFromYolo` 用返回的 `side` 与相机几何映射槽位。
- 训练要后台跑并落日志（`nohup ... > /tmp/train_actual.log 2>&1; echo TRAIN_EXIT=$?`）；前台 420s 超时不代表失败。ultralytics 的 run 目录可能落在 `external/lerobot-smolvla-lew/runs/pose/...`（取决于启动 cwd），不要只盯 `zmax_data/.../runs`，用 `find . -name last.pt -mmin -60` 定位。发现数据脏（重复槽位）必须终止当前进程、删除自有旧 run 目录后重训，不要 resume 脏数据。
- 上线前后必做：旧权重与新权重在同一 val 上对比 P/R/F1 + 3D 中心/yaw（用 `linear_sum_assignment` 匹配后自算中心误差），并按视角分别报 Recall；聚合 F1 会掩盖 `headR` 低召回（实测 top/chest/ringF 1.0、headR ~0.5）。旧权重先备份到 `zmax_data/tray_yolo_3d/weights/`，再覆盖 `models/yolo_tray_mod3d_pose.pt`；现场用页面发 5 帧确认识别数量与耗时。
- 本轮实测基线（供判“够不够”）：旧模型 P0.8701/R0.3589/F1 0.5082/3D 中心 11.16mm；新模型 P0.9185/R0.9554/F1 0.9365/中心 2.70mm/yaw 0.80°；40 轮约 841s（4060 Laptop，imgsz 768/batch8 CPU 推理约 0.3s）。

## 胸前面板不要出现在其它相机小窗（环前底部灰矩形）
- 环前 `ringF` 相机位于机身内部朝 +X，机身壳是单面材质（从内部看正面被背面剔除），因此会透过外壳看到刚加的胸前 Gemini 435 面板，HMI 环前窗口最下方出现一块浅灰色矩形（用户会问「是什么/删掉」）。
- 修法：胸前面板与 3 个镜头 mesh 用 `layers.set(1)`；`viewFrame` 创建的 `_VCAM` 相机保持默认 layer0（天然不渲染 layer1）。主 3D 相机要 `cam.layers.enable(1)`，**必须在页面模块尾部 `window.__S = {...}` 定义处执行**：`buildMarvinRobot()` 是 async 且在 `window.__S` 赋值前运行，在它里面写 `window.__S.cam.layers.enable(1)` 会因 `__S` 尚未定义而静默失效（mask 仍=1）。
- 排查时别被 AABB 首命中误导：相机起点在 `marvin_robot` 大盒内部，射线 slab 的 t0=0 会先命中机器人本体；按颜色/位置查具体 mesh 更快（胸前面板 color `0xd3dce6`、世界位置约 `[154.6,250,350]`、parent `marvin_robot`）。
- 不要删面板几何（主 3D 里还要看到胸前相机）；验收：`__S.cam.layers.mask===3`，`__S.viewFrame('ringF',800,450)` 底部无灰块，`viewFrame('chest')` 正常出图，主视图仍显示面板。

## 验收
1. `python3 -m py_compile tools/space_tray_scene_page.py tools/space_tray_hmi_page.py`，抽 scene module 与 HMI script `node --check`，重启 `zmax-space-8888`。
2. 浏览器打开 `scene_marvin_900`，读 `marvinCams` 世界矩阵：`dir=(m[0],m[1],m[2])` 归一化，`downDeg=asin(-dir.z)*180/pi`。四路 head 应为 35°，CHEST 应为 40°；环前/环后应为 45°；`viewFrame('flipL'/'flipR',640,360)` 要能看到翻转电机机身/长叉/底板。
3. 调 `viewFrame` 逐路检查 `naturalWidth=240, naturalHeight=135`（HMI 小窗实际尺寸）且无 YOLO 框混入。
4. 打开 HMI 登录后查 `#views img.camImg`：`chest/top/headL/headR/ringF/ringB/flipL/flipR` 八路都有 `data:image`，卡片完整不截断；④/⑤ 标题为「环左/环右」，⑦ 标题为「环后」且 `viewFrame('ringB',640,360)` 能看到灰桌中间两盘；⑧⑨ 标题含「左视角/右视角」与翻转电机说明。
5. 550C 同步 `tools/space_tray_scene_page.py`、`tools/space_tray_hmi_page.py`、`tools/space_marvinpro_page.py`，`py_compile` + 重启 `zmax-space-8817 --no-block` + md5 对齐；提示用户 Ctrl+Shift+R。

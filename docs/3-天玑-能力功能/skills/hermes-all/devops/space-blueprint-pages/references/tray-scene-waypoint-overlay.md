# 场景轨迹 6D 位姿 + 3D 航点叠加

适用：给 `/space/tray/scene` 或 `/space/plan/task_plan` 补齐/展示每步 6 个目标航点的位置与姿态，
以及把航点在 Three.js 场景里画出来（`tools/space_tray_scene_page.py` 的 `SCENE_HTML`）。

## 1. 航点 6D 字段与坐标口径

- `wps[]` 原始只有 `n/xyz/grip`；补齐后在 `space_tray_scene_task.py` 的 `_attach_wp_pose(wps, yaw_deg=0.0)` 里给每点加：
  - `rpy_deg=[180,0,yaw]`：URDF 约定 `R=Rz(yaw)·Ry(pitch)·Rx(roll)`；`[180,0,0]` = 吸嘴轴竖直向下
  - `quat_wxyz=[0, cos(yaw/2), sin(yaw/2), 0]`（与 rpy 等价）
  - `tool_axis=[0,0,-1]`（目标吸嘴轴方向），`yaw_deg`
- 约定写进 `/space/plan/task_plan` 顶层 `pose_convention`；不要让调用方猜参考系。
- `xyz` 是 **tool1/TCP 目标点**（已加 `TOOL_LEN=86.6mm`），单位 mm；`wps` 已经是世界坐标（左臂 y 已含 base 500 偏移），3D 渲染直接 `new THREE.Vector3(...w.xyz)`，不要再加 `arms[side].base_mm`。⚠️ 这是 task_plan 规划航点的口径；live 执行目标另有「显示吸取点 vs 控制 TCP」区分，见下面 live 段。
- `mod.xyz`（光模块中心抓取点）与 `slot.xyz`（料盘槽位中心）是另一层基准；不要拿它们直接当 waypoint。
- `approach` 与 `lift` 坐标相同、`over` 与 `retreat` 坐标相同（抬 50mm 安全高度）；3D 渲染必须处理同点，否则后画的点盖掉前一个，用户以为少画了。
- IK 实际解出来的姿态在 `space_tray_scene_ik.py`：`tcp_pose6d(urdf,q,base)` 返回虚拟工具系 `rpy_deg/quat_wxyz/tool_axis/tcp_xyz_mm/tilt_deg`（z=tool0→tool1 轴，x 取 `cross(z, base_y)`；竖直向下时与目标 `[180,0,0]` 一致）。`build()` 的每个 kf 同步写入这些字段。
- **旧 task_ik 缓存会缺姿态字段**：缓存是按文件直接回 bytes，读盘路径必须经 `_ik_pose_bytes()` 解析 JSON、用缓存里的 `q`+URDF FK 补 `rpy_deg/quat_wxyz/tool_axis/tcp_xyz_mm`（不要重解 IK，不要删缓存）；否则 `/space/plan/task_ik` 老结果仍无角度。
- `task_plan` 的 `wps` 是**目标姿态**（固定竖直向下+yaw0）；个别极限点 IK 会倾斜，汇报/UI 要同时给 `tilt_deg` 说明实际偏差，不能把目标 rpy 当实际姿态。

## 2. 3D 航点叠加 UI (`/space/tray/scene`)

数据来自 `/space/plan/task_plan` 的 `sides[].steps[]`（只取 `kind==='mod'` 且有 `wps` 的步；左右各 24 步，共 48 步）。

### 场景层
- 独立 `WP_GRP = new THREE.Group()`，`name='waypoints'`、`userData={noFit:true}`、默认隐藏，避免改坏相机 fitView。
- 球标颜色按阶段区分：approach 天蓝 `#38bdf8`、pick 绿 `#10b981`、lift 黄绿 `#84cc16`、over 橙 `#f59e0b`、place 粉 `#fb7185`、retreat 灰 `#94a3b8`；`depthTest:false` + `renderOrder>=1000` 保证不被桌/臂挡住。
- 同坐标航点合并为一个标记：主色=第一点，外环色=第二点；面板仍逐条列出 6 个航点（序号只在面板行里，3D 不再画数字徽章）。
- **3D 航点只留彩色小球点 + 当前目标白色/青色圆环，不要画数字圆徽章/引线/长文字标签**：50~80mm 间隔在轴测投影只有十几像素，大圆徽章会挤成一团且用户明确嫌大；`#wpLab` 标签开关、`wpBadgeSprite` 绘制调用与引线一并删掉，不要用 `if(false)` 隐藏后又被后人恢复；同点用双色外环区分即可。
- 用圆柱 + 小圆锥箭头画相邻航点连线（半径 ≈3.2mm，锥 10×22mm），按目标点颜色着色；零长度段跳过；同点组不重复画线。
- 面板可选「显示全部步 (淡)」：其余步只画 `THREE.Line` + `Points`（R 蓝/L 粉，opacity≈0.22/0.55），默认关，避免 288 个点糊成一片。

### 世界坐标系标记（原点 + X/Y/Z 轴）
- 用户要“把世界坐标系原点和 xyz 轴画出来”时，在 scene 初始化（网格之后）建独立 `WORLD_AXES` Group：`name='worldAxes'`、`userData={noFit:true}`。原点用真实世界原点 `(0,0,0)`（`arms.R.base_mm`，箱体顶部右臂底座），不要误画到桌子中心。
- 轴口径：X 红 `0xe11d1d` 长 300mm、Y 绿 `0x16a34a` 长 360mm、Z 蓝 `0x2563eb` 长 300mm；每轴用 `CylinderGeometry(3.8,…,12)` 杆 + `ConeGeometry(12,28,14)` 箭头，末端用 CanvasTexture Sprite 画字母标签（`sizeAttenuation:false`、scale≈0.05）。原点黑点 r7.5 + 白色 halo r13 + `O (0,0,0)` Sprite。
- 所有 axis mesh/sprite 设 `depthTest:false`、`renderOrder>=1100`、`noFit:true`：不置顶会被桌/箱体/机械臂挡住；不标 noFit 会污染相机 fitView 的 scene 包围盒。组挂 `window.__TSC.worldAxes` 供自测，常显即可（不需要按钮）。
- 验收用 `browser_vision` 看红X/绿Y/蓝Z 与 `O (0,0,0)` 在原点处清楚可见；改完按 `page_bytes()` 抽 JS 做 `node --check`，再 restart 8888 + rsync 550C restart 8817。

### 面板 (`#wpp`)
- 固定右下角白底卡片（宽≈420px、`max-height:calc(100% - 96px)`、`overflow:auto`、紧凑 padding 7px 9px），与左侧 `#seq`/`#jog` 不冲突；工具栏加 `🎯 轨迹航点` 按钮 `#bWps` 控制显隐并在激活时反色。
- 顶部步骤下拉 + 上一步/下一步；选项用 `side · 步号 · what`；默认选 R 第 1 步；标题只显示模块、抓取点、落放槽；`tool_axis` 不放进标题（避免多一行把 footer 顶出 577px 视口）。
- 6 行航点每行只放：颜色点 + 序号/名称 + `[xyz] mm` + `rpy [...]° · q [...]` + `grip` 徽章（grip=1 绿色）；`tool_axis` 不逐行重复（否则面板溢出，6 行显示不全）。
- 标题下新增 `#wpNow` 当前目标行：`▶ 当前目标 <序号> <名称> · [x,y,z] mm`；只放一行，不要把 `rpy` 也塞进来，否则换行后 footer 被裁。
- 当前目标在 3D 中加白色+青色双圆环（`TorusGeometry`，`depthTest:false`，renderOrder≥1005）；当前行加 `.active` 样式与 `▶` 前缀，点击行仍用 `.on` 白色高亮球区分「选中」与「当前执行目标」。
- 点击行→3D 标记加白色高亮球；「复制当前步」输出 6 行完整 `xyz/rpy/quat_wxyz/tool_axis/yaw_deg/grip`；底部依次放 `显示全部步 (淡)`、hint `圆环=当前目标`、`⏸ 到点暂停`、`复制当前步`，`flex-wrap:nowrap`，否则 footer 换行。原 `标签` 开关随数字徽章一起删掉。
- 与左侧动作序列联动：在 `showStepPath(side, step, ...)` 入口调用 `window.wpSelectStep(side, step)`，点清单行同步切面板/高亮；`step` 是 1-based `st.i`，匹配失败静默返回。

### 当前目标自动推进（到点自然跳下一点）
- 状态加 `state.active`（当前目标索引 0..5）、`state.mode='plan'|'live'` 与 `wpSetActive(i)`；换步/换侧/点步骤下拉时重置为 0 并 `wpTick()`。`wpTick()` 每 80ms 跑一次，**只在 `state.mode==='plan'` 时执行**：
  1. **页面播放/仿真**：`PLAY.on` 时取该侧 `SIDES` 的 `sd.kf`。注意 `kf[k]` 是当前段起点，**当前目标应为下一关键帧** `kf[min(k+1, len-1)]`（`sd.f>0` 时）；`f==1` 后 `sd.k++`，目标自然前移。用 `kf.wp` + `kf.xyz` 双匹配避免旧 plan 误命中；当目标 kf 的 `step` 变化且当前步最后一点已到，自动切到同侧下一步并高亮其第一个目标点。
  2. **真机/镜像/模型驱动（沿规划点走时）**：读 `ARMS[side].tcp`（缺则 `tcpOf(arm.q, arm.base)`），与 `wps[state.active].xyz` 距离 ≤18mm 即到达；未到最后一点则 `active++`，最后一点且 `PLAY.on` 时尝试切同侧下一步。
- **先确认屏幕上这条流程是不是真在执行 task_plan**：`/space/tray/scene` 同页有多套动作，`② 上料` 是 `runRedLoad`（后灰桌红环 `GR_tab0/GR_tab1`，源盘 x≈-660，目标按 `pickRed→placeRed→parkRed`，左手 ee4 是 `pick4→lift4→over4→place4→retreat4`），`7 上料翻面` 走 `_flipArmTo` 的 `pick/toClamp/retract/pickFlipped/place/park`，SmolVLA 模型摆盘走 `_smolvlaTcpTo`（含 zHigh=300 高位/绕基座中间点）；而 `/space/plan/task_plan` 的 6 个 6D 航点是前台盘规划（x≈765）。**用 task_plan 坐标判 `② 上料` 到达 = 永远到不了 = 高亮一动不动**。
- 诊断“点根本没动”先读服务端页面状态，不要猜用户点了哪个按钮：`curl /space/tray/scene/arm_state` 的 `page.action` / `page.R.tcp` / `page.L.tcp` / `page.active` / `page_age_s` 会留下最近一次动作文案（如“✓ 上料完成 · R 12/12 … 后灰桌红环 → 前 tray”）与末端坐标，可直接对照用户给的 URL/时刻定位实际流程。
- **执行实际动作时切 live 模式（真实目标点叠加）**：
  - 在真实执行入口挂 `window.__WP_NOTE_TARGET(side, xyz, tag, tcpXyz)`：`_flipArmTo` 在创建 `_live` 后立刻调用，界面传 **吸取点** `suction=[tp0,tp1,tp2-abs(arm.mouth)]`，第 4 参传 **TCP** `tp`（右单吸盘 mouth≈81.6、左 ee4≈95.6）；`_smolvlaTcpTo` 在函数开头传 `goal` 与 `tag='model'`（无第 4 参时 `tcp_xyz` 回退为 xyz）。`w.xyz` 用于 3D 球/圆环与面板显示（吸取点），`w.tcp_xyz` 保留控制点；`__WP_NOTE_TARGET_POSE(side, tcp, tag, rpy, quat, axis)` 匹配 live 项时要比 `tcp_xyz`（不是 `xyz`），否则姿态回填匹配不上。每次进入 `_flipArmTo`/`_smolvlaTcpTo` 意味着上一目标已走完，钩子一收到新目标就让 active 跳到最新点——不要再用 18mm 距离去套任意模型/上料路径。
  - 每侧独立记录 `state.live.bySide[R/L]`（上限 ~14 点）；`tag` 匹配 `/\bpick(?:Red|4)?$/i` 时清空该侧列表开始新一件/新一批；`tag==='model'` 且上一条不是 model 时清空。`state.mode` 首次置 `live` 时把显示侧定成当前规划步的 side，另一侧只存不抢显示；当前侧为空时才回退到另一侧。
  - live 模式下 `wpCurView()` 用 live 列表作为 `wps`，3D 球/连线/圆环/面板/复制全部走同一套渲染；标题显示 `实时执行 · R` / `执行轨迹 · R 臂 · 当前 <tag>`，`#wpNow` 改成 `▶ 执行目标(吸取点) <序号> <tag> · [吸取点 xyz] mm · TCP [tcp_xyz] mm`（面板只放一行，长则截断），active 永远是该侧列表最后一点。`wpTick()` 在 `mode==='live'` 直接 return。
  - 面板头部加 `↩ 规划`（`#wpBack`，仅 live 显示）返回 task_plan 视图；点步骤下拉/上一步/下一步/`wpSelectStep` 也把 `mode` 置回 `plan`。live 列表保留最近一次动作轨迹，回到规划后不丢。
  - **不要为了凑 6 个点名硬造 live 的 approach/lift**:`② 上料` 右臂真实只下发 `pickRed`/`placeRed`/`parkRed`（每件两次，最后 park），live 面板就只列这 2~3 个真实点；要 6D 规划 6 点就点 `↩ 规划` 或走 task plan 播放。
  - 自测（只动页面仿真，不下发真机）：`window.__runRedLoad({limit:1})`，轮询 `window.__WP_DEBUG.state.live`，实测右臂应为 `1 R pickRed [-660,-86.19,32] → 2 R placeRed [485.3,-119.11,5] → 3 R parkRed [485.3,-119.11,300]`，`active` 0→1→2；首次 `pickRed` 规划可能 10s+ 才动，别把慢规划当卡死。不跑动作时可用 `__WP_NOTE_TARGET('R',[...],'R pickRed')` 验 live UI 与 `↩ 规划`，测完刷新页面。
  - **live 目标 6D 姿态与给数据空间的实时上报**：`__WP_NOTE_TARGET` 在 `_flipArmTo` 规划前就触发，只有 xyz；`plan.qs` 算出后对 `qs[N-1]` 做 `urdfFK(...)['tool1'].R` 反解 `pitch=asin(-R[2][0])`、`yaw=atan2(R[1][0],R[0][0])`、`roll=atan2(R[2][1],R[2][2])`，用 `THREE.Matrix4/Quaternion` 取 `quat_wxyz`、矩阵第三列作 `tool_axis`，调 `window.__WP_NOTE_TARGET_POSE(side, xyz, tag, rpy, quat, axis)` 回填该侧 live 列表最后一个同 tag/同 xyz 项；`_smolvlaTcpTo` 目标没有姿态，写 null 即可。
  - 暴露 `window.__WP_GET_CURRENT()`：返回当前视图 active 点的 `{ok, mode:'live'|'plan', live, side, step, step_i, kind, mod_id, slot_id, active_index, wp_name, xyz, tcp_xyz, rpy_deg, quat_wxyz, tool_axis, yaw_deg, grip, source, tag, paused, updated_ms}`；live 时 `xyz` 是吸取点、`tcp_xyz` 是 TCP（plan 时 `tcp_xyz` 回退同 xyz）。场景页 `_pushState` 的 body 增加 `wp:(window.__WP_GET_CURRENT?window.__WP_GET_CURRENT():null)` 每 250ms 上报到 `scene.arm_state`，dataspace 采集器据此发布 `ds.scene.step_target`；`page.R/L` 还要带 `mouth:abs(a.mouth||0)`，dataspace 才能把当前 TCP 反算成当前吸取点并同行对齐对比（`吸取点 xyz` 与 `TCP 控制点 xyz` 两行，不能只留一列 TCP 与一列吸取点混比）。不要在 `_pushState` 里直接取 task_plan 第一点（② 上料时坐标完全不同）；首次 `_pushState` 可能早于航点 IIFE 定义函数，wp=null 无害。
### 到点暂停（到达/接触下一节点后停下等继续）
- 面板 footer 加按钮 `#wpPause`，初始 `⏸ 到点暂停`；`state.pauseOn` 默认 false，`state.paused` 默认 false。
- 在动作真正到达端点的地方挂等待钩子：`_flipArmTo` 末尾（`_live.on=false` 之后、`return` 之前）`await window.__WP_ON_ARRIVE(ctx.side, opts.tag||'')`；`_smolvlaTcpTo` 循环结束且 `dE<=tol` 时 `await window.__WP_ON_ARRIVE(side,'model')`。覆盖 `② 上料`、`7 上料翻面`、SmolVLA 摆盘；INTACT 走 `_driveQ` 直驱，未挂该钩子。
- `wpOnArrive`：仅 `pauseOn=true` 时置 `paused=true`，按钮改 `▶ 继续`、`#wpNow` 末尾追加 ` · ⏸ 已暂停 等待继续`，每 80ms 轮询直到用户点继续（`state.paused=false`）或检测到 REDLOAD/FLIPLOAD/MODEL_LOAD/INTACT_LOAD/PLAY 全都不忙（用户按停止/取消后自动放行）；带 30min 超时兜底。暂停时 `state.pauseOn` 保持 true，点继续后走到下一节点会再停。
- 按钮语义：未暂停时点击切换 `pauseOn`（开时 `.on` 青色高亮）；暂停时点击只恢复 `paused=false`，不要顺手关掉 `pauseOn`。双臂并行时两侧门各自 await；一次继续两边一起放行。
- 自测（不跑长规划）：`window.__REDLOAD.on=true; window.__WP_DEBUG.state.pauseOn=true; const pr=window.__WP_ON_ARRIVE('R','R pickRed'); await 250ms` 应看到 `state.paused=true`、按钮 `▶ 继续`、`#wpNow` 带暂停文案；`document.getElementById('wpPause').click(); await pr;` 后 `paused=false`、`pauseOn` 仍 true、按钮回 `⏸ 到点暂停`（`.on` 保持）；最后把 `window.__REDLOAD.on=false` 复位。真实动作也可用 `__runRedLoad({limit:1})` 验，但首目标规划可能 10s+，别把规划耗时当卡死。
- 同坐标组（`approach`/`lift` 或 `over`/`retreat`）共享一个 3D 点，圆环标在该组上，具体是 1 还是 3 由面板 `.active` 行与 `#wpNow` 文字区分。
- 调试自测（只动浏览器仿真，不下发真机）：`window.__WP_DEBUG={state,tick:wpTick,arm:side=>ARMS[side]}`；把 `__WP_DEBUG.arm('R').tcp = wps[i].xyz` 后调 `__WP_DEBUG.tick()`，断言 `state.active` 依次 0→1→…→5 且 `#wpNow` 文案同步变化；测完刷新页面复位。

## 3. 必须避开的坑

- **暂停时目标吸取点与当前吸取点差 0.08~0.1mm 属正常 IK 残差，不是坐标/吸取点公式错**：左列是规划下发的目标值，右列是当前关节角 `q` 经 URDF FK 得到的 TCP 再减 `mouth`；`_flipArmTo` 的规划日志 `maxErr` 也是约 0.1~0.2mm（IK 迭代到亚毫米就停）。任务公差 xy ±0.8mm、z ±0.4mm，0.1mm 仅约 1/8~1/10，不要为此改 `mouth` 或坐标定义。
- **3D 当前目标圆环/白球中心 = live `w.xyz`**：`wpRender` 用 `w.xyz` 画球和 `TorusGeometry` 圆环；控制/IK 仍用 TCP，但给界面的 `__WP_NOTE_TARGET(side, suction, tag, tcp)` 应把第 2 参设成吸取点（`tp - [0,0,abs(arm.mouth)]`）、`tcp_xyz` 存 TCP；`__WP_NOTE_TARGET_POSE` 匹配时比 `tcp_xyz`。这样圆环自动落在吸嘴端面/吸取点，不会浮在 TCP 上方 81.6/95.6mm。
- **离屏渲染前必须隐藏航点**：`visionYoloScan()` 和 `_smolvlaRenderFrame()` 都会把 `VIS_MARKS/CORR` 藏起来再 `renderer.render(scene,c2)` 渲训练/推理帧；不把 `WP_GRP.visible` 一起藏，徽章/连线会印进模型输入帧。两处都要 `wasW=WP_GRP.visible` 保存、`WP_GRP.visible=false`、完成后恢复。
- **禁止自动改视角**：新 UI 不改 `setView`/相机；用户仍手动点视图按钮。
- **不要只测首屏截图**：面板数据异步 `fetch('/space/plan/task_plan')`，`browser_navigate` 后立刻截图可能看不到；等 1~2s 或先轮询 DOM（`#wpp.on`、`#wpList .witem` 数量=6），再 `browser_vision`。
- **面板高度按 577px 视口验收**：加 `#wpNow`/标题换行/footer 换行会把最底部控件裁掉；精简标题、`#wpNow` 单行、footer `nowrap`+短 hint，并用截图确认 6 行 + 全部 footer 按钮同时可见。
- 改完 `SCENE_HTML` 先做 JS 语法检查再重启：从 `page_bytes()` 用正则取最后一个 `<script type="module">…</script>` 写到 `/tmp/scene_mod.mjs`，`node --check` 通过后再 `systemctl restart zmax-space-8888`；验证 `browser_console` 无 js_errors，`/space/tray/scene` 200 且含新元素 id。
- 同步 550C 只拷 `tools/space_tray_scene_page.py`（以及 plan/dataspace 改动对应文件）后重启 `zmax-space-8817`，curl 确认新 HTML 标记存在；不要全仓 rsync。

## 4. 验证清单

1. `curl /space/plan/task_plan`：`sides[].steps[0].wps[0]` 有 `rpy_deg/quat_wxyz/tool_axis/yaw_deg`，顶层有 `pose_convention`。
2. `curl /space/dataspace/topics.json`：`ds.scene.trajectory.value.sides` 完整（无 `_truncated`），wps 带 6D 字段。
3. 浏览器 `/space/tray/scene`：`#wpp.on`、`#wpList .witem`=6、`#wpSel options`=48；切换下拉后面板标题变化；`window.__WP_GRP.visible===true`；console 无错。
4. `browser_vision` 看 3D 只有彩色小球点与当前目标圆环（不再有数字圆徽章/引线）、面板 6 行与 footer（含 `⏸ 到点暂停`）全部可见无截断；`#wpLab` 不应存在。
5. 到点自动推进（规划模式）：用 `window.__WP_DEBUG` 依次设置该侧 `arm.tcp` 为 6 个 `wps[i].xyz` 并调 `tick()`，确认 `state.active` 0→1→…→5、`#wpNow` 同步跳下一目标、当前行 `.active` 与 3D 圆环跟随；页面播放路径还要确认 kf 目标取的是 `kf[k+1]` 而非 `kf[k]`。
6. 到点自动推进（实际动作 live 模式）：`curl /space/tray/scene/arm_state` 确认用户最后点的动作；用 `__runRedLoad({limit:1})` 或用户实际按钮跑一次，确认 `mode==='live'`、`state.live.bySide.R` 依次从 `R pickRed` 增到 `R placeRed`、`active` 跟着变、`#wpNow` 变 `▶ 执行目标 ...`；点 `↩ 规划` 恢复 6 行 `#wpp` 面板。不要把“规划点没到”误报为动画没执行。
7. 到点暂停：按上面自测或跑 `__runRedLoad({limit:1})`，确认到达下一目标后 `state.paused===true`、按钮变 `▶ 继续`、`#wpNow` 有暂停文案；点继续后 `paused=false`、`pauseOn` 仍 true 且下一目标到达再次暂停；本机与 550C 都必须同步 `space_tray_scene_page.py` 并重启 `zmax-space-8888`/`zmax-space-8817`。
8. 数据空间目标/实时位姿：刷新场景页后 `curl /space/tray/scene/arm_state.json` 应含 `page.wp.ok=true` 与 `wp_name/xyz(吸取点)/tcp_xyz(TCP)/rpy_deg/quat_wxyz/tool_axis/paused`、`page.R/L.mouth`；`curl /space/dataspace/topics.json` 的 `ds.scene.step_target` 应 `status=ok,fresh=true` 且目标点随 active 跳变；`/space/dataspace` 对比表应有 `吸取点 xyz`（左吸取点 vs 右当前吸取点）与 `TCP 控制点 xyz`（左 TCP vs 右场景 TCP）两行，左右同点同坐标系列；`ds.scene.robot_pose` 有 `xyz_mm/rpy_deg/quat_wxyz/file_age_s`。用户旧场景页没刷新前 `ds.scene.step_target` 会是 `status=error`（场景页未上报），先说明并让用户空闲时 F5 场景页（刷新会重置场景动作）。

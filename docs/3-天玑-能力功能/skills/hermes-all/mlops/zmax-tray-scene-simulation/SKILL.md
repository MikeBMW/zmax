---
name: zmax-tray-scene-simulation
description: Use when 改 /space/tray/scene 仿真页节拍/教师/换吸盘/小车/单双 tray 盘场景.
---

# Z-MAX 工位托盘场景页仿真 (/space/tray/scene)

## 触发条件
- 改 `tools/space_tray_scene_page.py` 的页面布局/按钮/场景物体/甘特/节拍 HUD
- 教师/学生循环、换吸盘末端、小车位置、翻转电机、轨迹/碰撞
- 场景页改动后要自检/取证

## 核心事实
- 页面真源 `tools/space_tray_scene_page.py` (HTML+CSS+内嵌 classic script)，服务 `zmax-space-8888`。
- 双臂基座 R y=0 / L y=500 (mm)；场景单位 mm，不是米。
- 页面按需重绘 `draw(true)`；纯程序移动/关节插值每帧都要显式调 `updateArm(arm); draw(true)`。
- 已有工具函数: `ikSolve(q0,relTarget,iters,tol)`, `tcpOf(q,base)`, `updateArm(arm)`, `labelSprite`, `slideGroup`。

## 生产节拍 HUD 与步骤甘特
- `#taktHud` 右上 360px, `right:12px;top:12px;z-index:60`；`body.hasTakt` 时把 `#lossPanel`/`#card` 下推，避免互相遮挡。
- 甘特固定 60s 左→右: `winMs=60000`、`actStart` 基准、刻度 `0/30/60s`、进行中条只向右增长；按步骤分行编号 (红环 1接近..6退出；绿环翻面 1吸取..7停放)，R 蓝 / L 橙；HiDPI `setTransform(2,0,0,2,0,0)`。
- 暂停=**等当前光模块完成放置再冻结**: 动作中且有 openMod 点「暂停」只置 `TAKT.pausePending=true` (按钮「等本件…」)，继续 tick；等 `snapTray()` 件数增加 (当前件完成放置) 才 `freezePause(now)`。空闲/无 openMod 或刚 1.5s 内已放置 (`lastPlacedAt`) 则立即冻结；pending 期间再点取消。
- `freezePause(now)`: `TAKT.paused=true; pausePending=false; frozenAt=now; render(now)`，按钮改「继续」，`#taktStage` 显示「已暂停 · 完整节拍 Xs」，甘特 meta 追加「已暂停」；`tick` 开头 `if(TAKT.paused) return` 真正冻结刷新 (不再更新统计)。reset 同时清 `pausePending/frozenAt/lastPlacedAt`。
- **节拍/UPH 只在「摆好一个光模块」时刷新**: 内部 `activeMs/count` 可继续累积，但 HUD 的「实测节拍 / UPH / 完成件数 / 有效用时」必须显示 `TAKT.shown*` 快照；仅在 `placedEvent`（`snapTray()` 件数增加）时调 `refreshShownTakt()` 重算快照并渲染，`taktReset` 同步清快照。`render()` 不得每帧用 live `activeMs/count` 算平均，否则数字会实时抖动（用户看到 4.63 s/件 · 777 件/h 这类跳动）。
- 验收暂停: 运行中点击后应 `pending=true` 且 count 不变；件数增加后 `paused=true`、模块节拍显示完整一件；3s 后 `#taktGantt.toDataURL()` 必须与暂停瞬间完全相同。
- 埋点: `__WP_NOTE_TARGET` 内调 `__TAKT_STEP(side,tag)`；翻面在 `_flipArmTo` 后手动埋 `'flip'`；`finalizeModule` 记录 `TAKT.modules`，`pick4` 拆 4 件。

## 默认隐藏叠层 / 左右手轨迹同时显示
- **引力坑默认隐藏必须在 setter 收口**: `_setAttractor(x,y,z)` 开头 `if(!PIT_ON){ 隐藏; return; }`。只把 `PIT_ON` 初值设 false 不够——`_syncStepAttractor` 与 400ms `step_state` 轮询会无条件调它；`PIT_ON/PIT_LAST` 要声明在引用它的函数之前，否则 `let` TDZ 报错。点「引力坑」按钮才显示/再点收起。
- **左右手轨迹都要显示**: `state.live.bySide.{R,L}` 两手独立存取；`__WP_PRELOAD_LIVE(side,...)` 只能覆盖本 side，禁止 `{R:[],L:[]}` 重置另一手；`__WP_NOTE_TARGET` 两手都追加，不要因另一手已有路径就 early-return，只有当前手 buffer 为空才切换 `state.live.side`。
- `wpRender` 当前手按步骤着色，另一手追加 overlay: R `0x0ea5e9`、L `0xf97316`，相邻点 `wpTube` + 每点小球。实测教师红环时左右两条轨迹/航点同时可见。

## 换吸盘治具与机器人自换末端
- 治具放两侧 ±Y 填充平板: 底板 `180×340×10` 于 x=250, y=-330/+820；每套 `S 单吸盘` / `Q 4吸盘` 两位 (y 间距 170)、四根锥顶导入柱、停放垫 z=12、状态灯绿/灰。避开翻转电机 (底座 x≤0、叉尖 x≈140)。
- **工具网格必须带元数据**: `makeToolMesh(type)` 返回 `{group,mouth,ee4,cups,ks,setPitch}`；初始化时移出 buildArm 原 `arm.mod`，用 `_tcAdoptTool` 统一设置 `arm.mod/mouth(-mouth)/ee4/_ee4/pitch/setPitch` 后 `updateArm`。只换 mesh 不改这些字段，任务链会用错吸盘高度/杯数；停放 z=`tool.mouth+TC_ZPARK` (12)。
- 换吸盘序列: 当前工位上方 z≈220 → 降到停放高度 → 释放 (`arm.mod=null`，工具留在工位) → 抬升 → 另一工位上方 → 降到备用高度 → `_tcAdoptTool` 接管 → 抬升 → 关节线性回 home。IK 用多初值 `ikSolve` + `tcpOf` 校误差 <10mm；`Promise.all` 双臂并行。
- 初始刷新状态是**双臂单吸盘**，两侧治具 Q 位各停 1 个 4 吸盘备用；双 tray 页按钮 `#bToolCh` 显示当前 `R单/L单`、`R4/L4` 等，点一次双臂同时换 4 吸盘，再点换回。
- **单 tray 页要把换吸盘拆成左右两个独立按钮**: `PAGE_VARIANT==='single'` 时隐藏 `#bToolCh`，在它前面插入 `#bToolChL`「左换吸盘」和 `#bToolChR`「右换吸盘」；每个按钮只调 `toolChange(['L'])` / `toolChange(['R'])`，另一侧不动。核心换盘函数写成 `toolChange(sides)` 接受 side 数组（`toolChangeAll`=双、`toolChangeOne`=单），`__TOOLCHANGER.changeSide('L'|'R')` 暴露给测试；`_tcButtons()` 收集全部按钮在 busy 时一起禁用；`_tcSyncBtn()` 同步两侧 title 显示各自当前吸盘规格；localStorage 始终写当前 `{R,L}` 两侧真实类型（单侧换完也保留另一侧）。验收: 单页点左按钮后 `state()` 为 `R:single, L:ee4` 且右按钮 tooltip 仍显示单吸盘，再点右变 `ee4/ee4`；双 tray 页保持原单按钮。
- 工具状态存 `zmax_tool_state_v1`，只在旧 `RESUME_KEY` 续跑路径恢复；教师循环已不再自动刷新，手动刷新回双单吸盘。
- 🔴 **所有按吸盘数分叉的调用点都要查 `arm.ee4`**: 教师红环按 `r4 ? _redSideRun4L('R',gen,4,infoR) : _redSideRun('R',gen,1)`，左侧同理；`runRedLoad` 也要分支。否则双单吸盘时左臂误调 4 吸盘函数抛错，或 4 吸盘仍按 1 件取。
- 左臂低 y 红环单件 `CUPK=+0.5` 可能 IK 不可达，可换 `CUPK=-0.5`；右臂拿到 ee4 后同一 `_redSideRun4L` 也能用 (需上述元数据)。

## 教师/学生循环
- 教师按钮是「教师/停止教师」切换；手动刷新不自启。**教师不再 `location.reload()` 自动刷新**；每次 `runAltPiece` 后只要任一侧源方盘空就立即换盘 (详见下一条)，无件可取时再收尾检查并原地进入下一轮。
- **方盘空自动从两侧换盘**: `step===1` 的 `while(... seq<64)` 必须跑到无件为止（4 吸盘约 6 轮/侧，单吸盘每臂 24 件；上限 12 会让盘未空就退出 → 换不了盘）。`recStopFlush()` 后调 `graySwapPlan()`；`empty.length>0` 就 `await runHandover()`（灰桌空盘→对应架子车中层、架顶同色满盘→灰桌原盘位，双侧同时飞），`sleep(600)` 后 `STATE.step=0; round+1; ep+1; saveState()` 直接继续下一轮视觉引导。无空盘/无满盘可换则 `STATE.on=false; clearState(); teacherUI(false); break`，禁止空转。
- 测自动换盘: `window.__FAST_MOTION=true` 跳过动画且临时拦截 `fetch` 中 URL 含 `teacher_record` 的请求返回 ok（防止测试样本写进 `teacher.jsonl` 污染训练数据）；点教师到 `STATE.round=2`、两侧红盘又各 12 件且 `location.href` 未变 = 自动换盘成功且未刷新。
- 教师只做红色拉环、不翻面；每次按当前工具: 4 吸盘取 4 件、单吸盘取 1 件 (左右臂各自判断)。`__runAltPiece('red')` 可用于直测；`__REDLOAD.total/done` 应 R4/L4 或 R1/L1。
- 学生按臂分模型 (左臂 SmolVLA, 右臂 INTACT)，训练快照/权重提升严格提升才写回；输入不能含未来帧，验证按 episode 留出。

## 小车布局 / 换车
- 改小车位置必须同步: 初始 `CART2/CART3` 构建坐标、`PARK={st,fwd,aft}`、`resetScene`、`STATION_CART` 及状态文案；否则导航/换车/复位回到旧位。
- 红车移到原蓝车站台、蓝车沿 +X 让位: 间距取 `s.L+150` (750mm)；换车/滑车时长用欧氏距离 `Math.hypot(dx,dy)`，不能只用 `Math.abs(dy)` (同 y 会 0ms 瞬移)。

## 单节拍提速 (9s+ → ~7s)
- 单件节拍由 `_flipArmTo` 的 6 段运动时长决定: 每段 `max(dq/_FLIP_JSPEED_MAX, segLen/speed)`，受 `_FLIP_JSPEED_MAX` (rad/s) 和默认 `speed` (mm/s) 两个上限约束；只改一个若另一项在瓶颈段更大则不生效。
- 目标 ~7s/件: `_FLIP_JSPEED_MAX 1.5→2.0` 且默认 `speed 1000→1350` (约 0.75×)，规划六段合计约 5.9s→4.40s (approach 2655→1991ms、pick/lift 283→212ms、over ~1830ms、place ~300ms)。几何/碰撞校验阈值 (`PHYS.MAX_DQ`、`CLEAR_MIN` 等) 不动。
- 🔴 测量陷阱: 无头浏览器 rAF 被节流，而 `_armAnim` 每帧 `dt` 上限 33ms，墙钟时间会被拉长数倍甚至 10 倍 (规划 4.4s 实测可 60s)；不要用无头墙钟判断节拍。用 `window.__PHYS.log` 的 `dur` 求和 (每侧 6 个 tag: approachRed/pickRed/liftRed/overRed/placeRed/retreatRed) 作为节拍口径，并与用户页面「实测节拍」对照。

## 单/双 tray 盘场景副本 (同一页模板 + scene_payload 参数)
- **参数化真源, 不要复制第二份 HTML**: `scene_payload(single_tray=False)`、`scene_bytes(single_tray=False)`；双 tray 是 `/space/tray/scene`，单 tray 副本是 `/space/tray/scene_single`。
- 单 tray 只改黄桌 tray: 位置取桌心 `[650,250,5]` (由 pair y + Ly/2 + gap/2 推)，`tray.stacks` 仅 1 栈及 `R_tray1`；**方盘布局必须仍用原 `_tray_pair` 算** (`_pan_positions(_tray_pair,...)` 及灰桌红盘 sorted(_tray_pair))，否则单 tray 会把黄桌/灰桌 4 只方盘一起挪位/重叠。
- JS 共用同一页: 从 `location.pathname` 判 `PAGE_VARIANT` 得 `SCENE_DATA_BASE` 再 fetch `${base}/scene.json`；加载后按 `D.tray.single` 改 `document.title` 和 `#top h1`。单 tray 时注册 tray 后 `if(D.tray.single && it.id==='R_tray1') TRAYBY_ID['L_tray1']=g`，让左右臂共享同一只居中 tray；`ORIG_TRAY` 的 L 也要回退到 `TRAYS[0]` (它在 TRAYBY_ID 注册前求值)。
- 🔴 **共享 tray 防同槽碰撞: 通用路径硬分区, 教师红环每拍动态互斥分配**: 仅让 R 从低 y、L 从高 y 排序挑槽不够——`_red4Batches()` 这类选批函数会按目标几何重新选最优连续 4 槽，两侧各自选出同一批而碰撞。通用出槽路径 (`_flipSrcSlots`、`retargetLoadSlots`、`liveLoadPlan`、非教师 `_redSrcSlots`) 必须用统一 `singleTraySlotOk(side, rc)` 过滤 (单 tray: R 仅 `rc[1] < nY/2`, L 仅 `rc[1] >= nY - nY/2`, 双 tray 恒 true)。但**教师红环 `runAltPiece` 在单 tray 不能用固定半区**: 半区仅 5 列，4 吸盘侧占满 12 件后即使另一侧还有空位也只剩 3 个零散槽，换盘后无法继续上料。改为每拍调用 `_allocAltRedSlots(infoR,infoL,r4,l4)` 从全 tray 空槽池 (`_singleTrayFreeSlots`, x≤860) 给两侧分配本拍互不重叠的槽: 4 吸盘侧先挑连续 4 槽窗口 (`_pickRowWindow`, R 取低 y / L 取高 y)，单吸盘侧再从剩余槽取端头 (R 最低 y / L 最高 y)；把分配结果写回 `info.slots` 并传给 `_redSideRun(...,info)` / `_redSideRun4L(...,info)` (`_redSideRun` 必须支持可选 `infoArg`，否则内部重新取槽会与另一侧冲突)，再按更新后的 `info.slots` 重算 `doR/doL`。验收不能只看 `done.R/L`：设备放置后 tray `mask` popcount 应等于总件数，扫描 tray 上模块世界坐标按 (x,y) 去重 0 重复；左4右单实测换盘后继续上料达 21 件且 21/21 unique。
- **单 tray 盘 4 吸盘也要能自动换方盘**: 单 tray 若沿用 `p[0]>700` 的槽位上限，第三排 x≈800 被排除，只剩 2 排×4 连槽=8 件/侧，清不空 12 件/侧的源方盘，`graySwapPlan()` 看不到空盘→教师提前停。单 tray 所有出槽路径放宽到 `p[0] > (single ? 860 : 700)`，并记得在各函数内先定义 `const single=!!(D.tray && D.tray.single)` (否则 ReferenceError)；双 tray 仍用 700。验收：4 吸盘教师一侧每拍 4 件、12 件/侧正好清空红方盘并触发 ③换盘；若两侧都 4 吸盘，第 1 轮后 tray 留 6 个无 4 连槽的零散槽，第 2 轮正常停止。
- **单侧空盘要立即换走，不等另一侧也空**: 教师 `step===1` 的 `while` 内每次 `runAltPiece` 成功后立刻查 `graySwapPlan()`；`empty.length>0` 就 `await runHandover()`，累计 `swappedAny`、sleep 后继续同一轮上料；`step===1` 末尾的 `swapped` 初值取 `swappedAny` 再加末尾检查，否则中途换过盘也会被当作无换盘而停。Why: `graySwapPlan()` 只识别已空方盘；只在 while 退出后检查时，4 吸盘侧 3 批清空源盘后另一侧单吸盘仍有件，while 不退出→空盘不换、4吸盘侧干等. 验收: 左4右单时 `__GRAYHM().note` 应出现「红左盘: GR_tab1 空盘→YL中层; 满盘→灰桌」，`STATE.step=1` 继续、tray 件数继续增加且 0 同槽。
- 8888 路由: 页面路径同时含 `/space/tray/scene` 与 `/space/tray/scene_single`；JSON 必须独立路由 `/space/tray/scene_single/scene.json` 调 `scene_bytes(single_tray=True)`。⚠️ 当前副本只切了场景 geometry/scene.json，页面其余硬编码 `/space/tray/scene/*` API (plan/vision/corridor/teacher) 仍按双 tray 后端跑；要完整跑单 tray 教师/学生需一并做 API base 分支或后端按 variant 解析。
- **space list 单一真源** `tools/space_index_page.ITEMS`: 给 `tray/scene` 名称改「双 tray 盘场景」并新增 `tray/scene_single` 行；`/space/` 与 `/space/list.json` 自动生效。验收: 两个 scene.json 的 `tray.single/pos_mm/stacks` 分别 2 只与 1 只、方盘 pos 完全一致；`/space/list.json` 含两条；页面标题/ h1 与场景 tray 数一致。
- **重页面浏览器取证要等异步初始化**: `/space/tray/scene*` 初始化需数秒；`browser_navigate` 返回时 snapshot 可能只有 33 个主按钮、`__TSC.renderer`/canvas 还没就绪，过早 query/截图会误判“空白/没画”。先轮询 `document.querySelector('canvas') && window.__TSC.renderer` 再查对象/截图。数桌面 tray 时不能只数 `o.userData.kind==='tray'`——蓝/红车 clone 也带此标记；过滤 `o.parent.type==='Scene'` (或 `userData.home` 配合父节点) 才是桌面那 1/2 只。

## 场景页自检顺序
1. `python3 -m py_compile tools/space_tray_scene_page.py`；抽 `<script>` 写 `/tmp/scene_js.js` 跑 `node --check` 必 `JS_OK`。
2. `sudo -n systemctl restart --no-block zmax-space-8888; sleep 3; systemctl is-active zmax-space-8888` (避免 restart 阻塞超时)。
3. 刷新页面后用曝光句柄验证: `window.__TOOLCHANGER.state()` 查工具/工位占用；`__TOOLCHANGER.change()` 或单 tray 的 `__TOOLCHANGER.changeSide('L'|'R')` 6–7s 后再查 `state()/bays` 与 `#stat` 文案；`__runAltPiece('red')` 等结果并查 `__REDLOAD.total/done/err`；节拍暂停查 `window.__TAKT_STATE.{paused,pausePending,count}` + canvas `toDataURL` 冻结比对。
4. 视觉改动先 `browser_vision` 看全景/俯视；必要时临时隐藏 `#taktHud/#wpp/#lossPanel` 看局部；`__CAM_LOOK` 按 mm 填目标/距离。

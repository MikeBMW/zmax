# 上料翻面按钮 (后灰桌绿色方盘 → 翻转电机 → 前 tray)

`tools/space_tray_scene_page.py` 的 `#bFlipLoad` / `runFlipLoad()`（浏览器测试钩子 `__S.flipLoad({limit:1})`、`__S.flipState()`）。

## 工艺与分区（左右互不干扰）
- 右臂只用 -Y 半区：源 `G_tab0`(x=-660,y=-297.5) 绿色方盘 → `flipS`(0,-360,200, yaw 0) → `R_tray1`(650,50)。
- 左臂只用 +Y 半区：源 `G_tab1`(x=-660,y=797.5) → `flipN`(0,860,200, yaw 0) → `L_tray1`(650,450)。
- 两台翻转电机**必须同一方向**：都 `yaw_deg=0`，叉指都沿 +X 指向黄色桌子；不要镜像成 yaw 180/互为反向。
- 只取 `ring==='green'` 且 `pan_xyz` 匹配灰桌绿盘、当前 mesh 仍在盘上的件；槽位用 `trayOccupancy()` 的 mask 排除已占槽；并按 y 排序（R 升序用低 y 半边、L 降序用高 y 半边）且过滤世界 `x>700` 的远列槽，避免贴桌和两臂交叉。

## 翻转物理动作（几何口径，易错）
- 两台翻转电机**同一方向**：`yaw_deg=0`，局部 +X = 世界 +X = 指向黄色桌子；叉指沿 +X 伸出（tine 长 100，根 x=40，中心 x=90，尖 x=140），**不指向地面/不朝机器人/不互为反向**。
- **旋转轴 = 局部 X 轴 = 两个叉子之间的中心线**：两指中心在 `y=±(gap/2+tW/2)=±29`、`z=0`，关于 X 轴对称，所以中心线就是 X 轴；光模块长轴沿 X、宽 Y 卡在 gap 24 中、中心在轴上 `(clampX,0,0)`（`clampX=x0+tL*0.80=120`；夹持靠叉尖，模块后端 x=45，离 φ84 轴毂与尾部横梁更远；如仍偏内不要回调到 92，安装面 x=40..140）。
- 尾部横梁做成 ±Y 两块、中央留 24mm 槽让模块穿过；模块中心 y=0,z=0，翻转只滚转、不甩动中心。
- 夹持中心世界坐标：`world = axis + Rz(yaw)·(clampX,0,0)` → 两台均为 `(120, y_axis, 200)`，**与 θ 无关**（旧公式 `axis + Rz·Rx(θ)·(0,0,clampZ)` 已废弃）。θ 0..180° 绕两叉中心线/模块长轴自转翻正反面，不再扫半圆、不再有 z=64→336 的偏心轨迹；`_flipClampWorld` 不依赖 θ。
- θ=180：模块原位上下翻转 180°，绿色拉环由底面（局部 z=-3.5）翻到顶面（世界 dz +3.5，与顶面平齐）；吸盘从上方再取，保持翻转姿态放入 tray 槽（`traySlotWorld` z=5），长轴沿 X。
- 每件完成后空叉回 θ=0，全部完成后 await 回 default θ=90；翻转与回位全用 **500ms** (`_flipTheta(unit,a,b,500,gen)`)；`_flipTheta` 的 θ 用原始 `t`（不走 ease），不能沿用旧的 1250ms。

## 吸盘取放动作（末端是吸盘，不是夹爪）
- 机械臂末端为竖直吸盘：`arm.mouth = -MOUTH`，吸嘴端面在 TCP 下方 **81.6mm**（`arm.mod` 世界对齐）。模块水平厚 `H=10`，吸住时上表面贴吸嘴端面 ⇒ 模块中心比 TCP 低 `CUP = MOUTH + H/2 = 86.6mm`。
- 所有取放目标点按 `tcpAt(p) = [p[0], p[1], p[2] + CUP]` 换算成 TCP 目标，p 是模块中心（源盘件 `item.xyz`、翻转夹具 `_flipClampWorld`、tray 槽 `slot.xyz`）。不要沿用旧 `[p[0],p[1],p[2]+1]` 或把模块中心直接当 TCP，否则吸盘会插进模块/桌面。
- `_flipArmTo` 画携带件时用 `const dzCarry=ctx.cupOff||0; ctx.carry.position.set(tcp.x,tcp.y,tcp.z-dzCarry)`；⑦ 在 `_flipSideRun` 的 ctx 设 `ctx.cupOff=CUP`。默认 0 保留给未接入吸盘偏移的旧动作，改共享函数不要硬改默认值。
- 动作顺序：① θ 回 0°；② 吸盘降到源件上方（目标 `tcpAt(p)`）吸住；③ 带件平移到夹具上方，`quat` slerp 到 `yawQ` 保持模块与叉平行，下降到 `tcpAt(c0)`，在 θ=0° 松开并 `fork.attach(g)` 到局部 `(clampX,0,0)`；④ 空吸盘先抬到 Z，翻转 0→180° 用 500ms；⑤ 吸盘下降到 `tcpAt(c1)` 再吸住（模块中心原位 z=200，翻后顶面仍 z=205）；⑥ 移到 tray 槽上方 `tcpAt(s)` 下放。
- 验收口径：pick/toClamp/place 时吸嘴端面 z 应等于模块顶面 z（模块中心 +5mm）；`arm.mod` 在 TCP，吸盘不穿模块；夹具上模块中心 `(clampX,y_axis,200)`，翻转只滚转。

## 必须的坑
- **改朝向要三处同步**：`D.flip_motors.units` 的 `yaw_deg`/底板中心/螺栓坐标、`buildFlipMotor` 的 `forkRot` 几何、`_flipClampWorld` + `_flipSideRun` 的 attach 局部坐标。只改视觉不改 `_flipClampWorld`/attach，会让机械臂送到旧夹持点或旧 z=64→336；只改一台 yaw 会让左右反向。
- **朝向验收口径**：读 `__TSC.flipMotors`，两台 `worldAxisDir` 都应为 `[1,0,0]`，叉尖世界坐标约为 `(140, y_axis, 200)`，夹持中心为 `(120, y_axis, 200)`；`yawDeg=0`；两指中心关于 X 轴对称。
- **`ikSolve` 吃 base 局部坐标**：左臂 base y=500，必须先减 base 再解（`tcpOf` 再加回），否则 L 臂差 500mm。
- **真件进叉要隐藏示意假件**：`buildFlipMotor` 的 `clamp` 是常驻示意件，不加处理会与真件重叠产生“幽灵模块”。真件挂到 `unit.fork` 局部 `(unit.clampX,0,0)`、quaternion identity，存 `unit._held`；取出时 `scene.attach(g)`。
- **必须 `CARRY.add(g)`**：从吸住到放入 tray 一直持有；否则 250ms 重力循环会把夹爪里/空中的件 `releasedSet` 掉下去，碰撞检查也会误报。放稳后 `CARRY.delete`。
- **逐台翻转**：不要用全局 `setFlipTheta`（会同时写两台），直接改 `unit.theta` 与 `unit.fork.rotation.x`。
- **复位/停止**：`resetScene` 与 `bStop` 调 `_flipAbort()`（token++ 取消动画、`scene.attach` 脱叉、恢复 `clamp.visible=true`、θ 回 default、同步 UI 标签）。
- **轨迹必须走安全规划器**：取件→抬到 `PHYS.Z_FLIP=430`→绕底座圆弧→夹具/托盘上方→垂直下降；每步检查连杆桌面余量≥`PHYS.CLEAR_MIN`、err≤1.2mm，选中路径经 `_flipSmoothPlan` 重采样到相邻关节≤0.035rad（不再用旧的关节线性插值/跨底座直线）。低 tray 槽的下降段若因姿态分支贴桌，只能换分支/换槽，不能降阈值硬放行。详见 `references/tray-scene-safe-arm-motion.md`。
- **共用动画 token**：`_flipAnim` 同时服务 `FLIPLOAD`/`REDLOAD`，取消检查必须接受任一 token 有效，否则 ② 上料第一步就被取消。
- **测试**：`__S.flipLoad({limit:1})` 只做每侧1件；`limit:1` 不代表全部槽位可行，先在控制台 `window.__FAST_MOTION=true` 跑完整 12 件校验 `__PHYS.log`（minClr/maxDq/maxErr），再关闭跑正常 `limit:1` 真动画；验证 tray 占用 +1、灰桌绿盘 -1、tray 模块绿环 `getWorldPosition().z - module.z = +3.5`、`unit._held=null`、夹爪示意件隐藏。

## 耗时口径：红环直入 vs 绿环翻转（别凭直觉说红环慢）
- 比较必须同口径：同一页面、同一 `limit`/全量、普通动画与 `window.__FAST_MOTION=true` 分开报；同时取墙钟与 `__PHYS.log` 每段 `{tag,len,dur,minClr,maxDq,maxErr}`。`dur ≈ len` 是 1m/s 的路径时长，墙钟另含逐帧动画开销。
- 实测基线（当前吸盘版）：普通动画 `limit:1` 红 16.6s vs 绿 21.4s；FAST 全量 R/L 12/12 红 2.94s vs 绿 19.0s（绿 minClr 11.5mm、maxErr 1.2mm、无中途停）。全量验收先跑 FAST 再跑普通 `limit:1`。
- 机理：⑦ 绿环每件是 6 段（pick→toClamp→retract→pickFlipped→place→park），且每件结束停在 θ=180°，下一件开始先 500ms 回 0° 再 500ms 翻 0→180°，每件约 1s 翻转电机时间；② 红环只有 pick→place→park 两段长路径，不翻。规划腿数/翻转时间决定绿色必然更慢。
- 若用户看到「红的更久」，先核是否绿色全量中途被拒提前停过（旧夹爪版曾 R 10/12、L 9/12），那是截断时间不是单件耗时；不要拿半截总时长做对比。状态空间 `stage=load|flip` 的总耗时被 252 YOLO 抖动（约 2.8~3.4s）主导，比较工序耗时应看 `load_ms`/`flip_ms` 和 `nodes[].ms`，不是 total。

# space_tray_scene_page.py 碰撞实现索引

文件: `tools/space_tray_scene_page.py` (页面 `/space/tray/scene`)。

## 关键符号

- `ARMS[k].mouth` / `ARMS[k].ee4` / `ARMS[k].pitch`: 吸嘴长度与四吸盘参数; `CUP = mouth + H/2`。
- `_redSideRun` (右单吸盘) / `_redSideRun4L` (左 ee4 四吸盘) / `_flipSideRun` (绿环翻面): 所有取放目标均用 `tcpAt(p)` 或 `[x,y,z+CUP]`。
- `PHYS`: `Z_FLIP=430`, `Z_RED=380`, `CLEAR_MIN=3.0`, `MAX_DQ=0.4`, `log`。
- `_flipClear(arm,q)`: 返回 `{min,hits}`; 检查连杆胶囊、吸嘴端面、吸盘本体。
- `RIGID` / `RIGIDCOL`: 刚体缓存与运行态命中。
- `refreshRigidColliders()`: 重建静态 AABB/OBB、桌面模块 OBB；排除 `CARRY`。
- `checkCollisions(forceAll)`: 光模块互叠 + 双臂刚体检查；触发 ESTOP/报警。
- `window.__RIGID = {count, list, refresh, hits, col, checkArm, checkQ, debugHits}`。
- `WORLD_AXES`: 世界坐标系标注组（原点 R 臂底座 (0,0,0)，轴长 50/60/50mm，X 红/Y 绿/Z 蓝）；`noFit:true` + `depthTest:false`。
- `__WP_NOTE_TARGET(side, suction_xyz, tag, tcp_xyz)` / `__WP_NOTE_TARGET_POSE` / `__WP_GET_CURRENT`: live 航点显示口径；`xyz`=吸嘴端面/吸取点，`tcp_xyz`=TCP 控制点；dataspace 分两行对齐。

## 刚体构造要点

- 黄桌/灰桌: `D.table` 与 `D.cart` 的台面中心/尺寸；灰桌中心按车与桌间距推算，与黄桌同 y/z。
- 中间平板: `D.gap_plates.plates` 的 `center/size`。
- 料盘: 遍历 `TRAYS` 可见组的 mesh，用 `Box3` 拿世界 AABB；跳过非 mesh。
- 方盘: `PANS` 中 `_onTableXY` 过滤；局部 `(lx,ly)` 用组 `rotation.z` 旋转成世界坐标；底 + 四壁共 5 个 OBB。
- 光模块: `MODALL` 按 `_onTableXY` 过滤，长/宽/高取 `D.module`，`th=atan2(matrixWorld.elements[1], elements[0])`；隐藏与 `CARRY` 跳过。
- 翻转电机: `FLIP_UNITS` 中可见组，遍历 mesh 时跳过 `forkRot` 子树后取 bbox；否则叉指/横梁会包住夹持位，挡住吸盘放置。
- `_onTableXY` 覆盖黄桌和灰桌两个矩形 footprint 加边距；不要只按黄桌过滤 (灰桌红/绿盘会漏)。

## 规划检查实现要点

- 连杆胶囊: `armPoints(q, base)` 得到点列；段 `i=1..7` 的半径 `ARM_RAD[i]`；每段先算段 bbox±r，粗筛 collider 后才采样 `_segColClear`。
- 吸嘴端面点: `tip = tcp - (0,0,mouth)`; `tip.z < -0.5` 直接记台面平面穿透；点 vs 刚体穿透 `<_0.5` 记 hit。
- 吸盘本体: 从 `tip+20` 到 `tcp`，半径 `ee4?20:18`；只在 `cc<-0.5` 时更新 `m` 和 hit。
- `hits` 保留前 24~32 条，用于运行态报警/调试，不用来影响规划. `m` 才是规划判据。
- `_flipArmTo` 开头 `refreshRigidColliders()`；`checkCollisions` 里 `RIGID.builtAt` 超过 600ms 刷新。
- 规划失败对象的 `tag/why/clr/at` 必须在 catch 里序列化保留，方便定位是目标点、路线还是高位几何。

## 验证代码片段

```js
// 旧姿态碰撞
__TSC.setArmHome([-16.94,54.26,-72.73,-119.95,68.99,-7.06]);
__RIGID.checkArm('R');   // 期望 hits 非空, depth 约 76.6mm

// 实跑一批
window.__runRedLoad({limit:1});
// 轮询: __REDLOAD.on / done / total / err, __PHYS.log, __RIGID.hits()
```

JS 语法自检: 从 `space_tray_scene_page.page_bytes()` 抽 `<script>` 写 `/tmp/scene_check.mjs`，`node --check` 输出 `JS_OK`。

## 部署同步

- 本机: `systemctl restart zmax-space-8888`，循环 curl `/healthz` 等待 200。
- 550C: `rsync -a --update ... tools/space_tray_scene_page.py intel@192.168.23.70:/home/intel/zmax_550c/tools/`，`sudo -n systemctl restart zmax-space-8817`，回读远端 8888 页面包含 `RIGIDCOL/__RIGID` 且 status 200。

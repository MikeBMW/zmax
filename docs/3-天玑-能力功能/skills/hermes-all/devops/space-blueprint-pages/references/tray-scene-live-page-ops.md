# /space/tray/scene 在线页面改动与双机部署

## 双机是两套独立服务
- `127.0.0.1:8888` = 4060 本机；`192.168.23.70:8888` = 550C (nginx → 8817)。两边页面进程、场景数据、教师/学生权重各自独立。
- 改 `tools/space_tray_scene_page.py` 后，两边都要同步并重启对应 `zmax-space-*` 服务；只改 550C 不会改变 127 页面。
- 页面 HTML 由常驻服务进程在启动时缓存；改完源文件必须重启该服务才生效（重启前确认授权/点名；用 `systemctl restart --no-block` 后轮询）。

## 页面改动的验证闭环
1. `python3 -m py_compile tools/space_tray_scene_page.py`。
2. 抽出 `<script>` 块做 `node --check`，必须通过。
3. 重启服务后 `curl http://.../space/tray/scene` 查一个**本次新增的独特字符串**；不要用页面本来就有的词（例如“右臂 R”原本就在点动面板里）判断是否生效。
4. 浏览器里验证真实运行结果，不只看 HTML：`window.__S.scene.traverse(o=>o.isSprite)` 查 sprite 数量/世界坐标/NDC；面板查 `window.__WP_DEBUG.state`；截图/vision 确认可见。

## 轨迹航点面板
- 用户要求整个步骤先一次算好、完整列出来显示、按顺序依次执行，**不允许跳步、不允许每步清空或覆盖列表**。
- 面板高度固定，切换 step/继续时不要随内容长度变化：`#wpp{height:430px; max-height:calc(100% - 96px); overflow:auto; box-sizing:border-box}`。
- 实时列表默认由 `__WP_NOTE_TARGET` 逐次 push，并在 tag 匹配 `pickRed` 时 `arr.length=0`、超过 14 条裁头；做预计算全量列表时这些逻辑必须禁用/改写。
- 预载接口（在 WP IIFE 内暴露）：
  - `window.__WP_PRELOAD_LIVE(side, wps, openPanel)`：一次写入整批 wps（每项含 `tag/n/xyz/tcp_xyz/rpy_deg/grip`），置 `state.live.preloaded[side]=true`，可自动打开面板。
  - `window.__WP_CLEAR_PRELOAD(side)`：执行结束/取消时清除。
  - `__WP_NOTE_TARGET` 在 preloaded 状态下按 `tag + tcp_xyz` 从当前 active 往后找匹配项，只改 active，不 push、不清空、不裁剪；active 随每个航点调用顺序推进。
- R 红环直入 `_redSideRun` 每件预生成 6 个航点并依次 `_flipArmTo`：
  `approach[p.x,p.y,Z] → pickRed[p.x,p.y,p.z+CUP] → lift[p.x,p.y,Z] → over[s.x,s.y,Z] → placeRed[s.x,s.y,s.z+CUP] → retreat[s.x,s.y,Z]`
  其中 `CUP = MOUTH + H/2`；预载列表标签用 `R approachRed / R pickRed / ...`，显示名可用短名。
- 验证：浏览器 console 启 `__runRedLoad({limit:1})`，查 `__WP_DEBUG.state.live.bySide.R` 长度为 6、`active` 依次从 0 走到 5、完成后 `preloaded` 清零且 `REDLOAD.done` 正确。

## 轨迹语义（答用户 / 看规划时）
- 视觉引导给的是**waypoint 级全局折线**，不是关节平滑轨迹；执行层再用多初值 IK / 学生模型逐步闭环逼近，所以画面上的细小曲折来自执行层，不是 waypoint 本身。
- 单个 `mod/load` 步骤的 6 个 TCP 航点：`approach/pick/lift/over/place/retreat`；pick z = 模块中心 z + CUP；place z = 目标槽 z + CUP；approach/lift = pick + 50mm，over/retreat = place + 50mm；rpy 固定 `[180,0,0]`。
- 模块 ID 如 `r_R_tab1_11`：首字母是侧别（R 侧），`R_tab1` 是右侧方盘，`_11` 是槽位号；颜色看 `ring` 字段，不要从首字母判断颜色。

## 场景里加臂标签
- 字号与坐标轴标签一致：canvas 128 高、字体 86px、sprite 高 `0.020`；多字文本把 canvas 加宽（如 360×128），宽度按 `w/128*0.020` 同步放大。
- Sprite 设 `depthTest:false, depthWrite:false, sizeAttenuation:false`，`renderOrder` 与轴标签同级；`sp.userData={noFit:true}`。
- 放在 `ARMS.R.base` / `ARMS.L.base` 外侧（y 方向 ±150mm）且 z 抬 ~120mm，避免被车体挡住。

## 模型服务卡住的表现
- 页面 arm_state 心跳仍在更新，但 `action/busy` 长时间停在同一句（例如 smolvla_action failed）且机械臂不动：先查模型服务进程 CPU 和 unix socket `/status` 的 `loading/loaded`。
- 模型服务可能卡在旧请求里（CPU 高、不再响应）；重启模型服务进程即可让页面 fetch 返回并继续闭环。不要误判为页面或 HTTP 服务故障。

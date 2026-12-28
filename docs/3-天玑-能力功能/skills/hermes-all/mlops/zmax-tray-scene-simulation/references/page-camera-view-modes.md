# 场景页自带视角模式（右TCP第一人称视角做法）

- **模板热加载**: `space_server.py` 的页面 GET 路由会对比 `space_tray_scene_page.py` 的 mtime 并 `importlib.reload` ⇒ 页面 HTML/JS 改动**不用重启 8888**，用户 Ctrl+Shift+R 即可；但**不要在验证时开第二个浏览器标签**（服务端只留一个活跃 client，第二页会被判 passive 不渲染/可能抢角色），改用 `curl` 抓页面确认新按钮 + 把页面最大 `<script>` 块写到 `.mjs` 跑 `node --check` 验语法。
- **“代码不许自己改视角”硬约束**: 新视角只能由用户点按钮触发；`setView` 仍是空实现；切轴测/俯视的 `setViewRaw` 里若当前是 TCP 视角要先退出并清按钮态；TCP 模式内禁用 `pointermove` 改 `V` 与 `wheel` 改 `dist`。
- **相机放右臂 TCP**: `eye = (ARMS.R.dispTcp||ARMS.R.tcp)`（显示层真 TCP，mm）；`eye` 直接赋 `cam.position`，**不要**用 `arm.pts` 的腕→TCP 轴线（工具轴近竖直朝下，不是前进方向）。
- **安全通道中心线来源**: 优先 `window.__FUTURE_CORR_STATES.R.pts`（执行期预生成的未来通道，含裁剪进度），否则 `CORR_LAST.ok && CORR_LAST.side==='R' ? CORR_LAST.path`；两者都是 `[x,y,z]` mm 折线。
- **看哪儿**: 把 `eye` 投影到折线得最近弧长 `s0` 与总长 `total`，注视点 = 折线上弧长 `min(total, s0+160)` 的点（沿通道中间轨迹线前视 160mm）；若注视点距 eye<20mm 或到末端，沿末段切线向前 200mm。无通道时回退看 `TARGET` 并在状态栏写明 fallback。fov=62、up=世界 Z（look 近竖直才用 Y）。
- **每帧跟随的挂点**: 放在 `draw()` 里 `renderer.render()` 之前 `if(TCP_VIEW_ON) _tcpViewUpdate(); else if(WRIST_CAM_SIDE) updateWristCam();` —— `place()` 只在拖拽/取景/重置时调，不够跟随 IK。
- **交互细节**: 进入模式时自动 `CORR_VISIBLE=true; _applyCorrVisibility()`；退出时恢复保存的 `TARGET/V.yaw/V.pitch/V.dist/cam.fov`；状态栏显示 eye、`src`、`nearest_s/total`。留 `window.__TCP_VIEW={on,set,dbg}`，dbg 返回 `{src,eye,tgt,nearest_s,look_s,total}` 方便离线对账。
- **离线验证几何**: `curl corridor.json?side=R&flow=feed&ring=red` 取真实 path + `arm_state` 的 `page.R.tcp`，用 python 复算投影/前视点，确认 `nearest_s/total` 与页面状态栏一致；注意静止时 feed 通道可能是别的件路径，当前 TCP 离最近点 300+mm 属正常（执行期 future 通道才从 TCP 起步）。

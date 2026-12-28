# 右TCP画中画小窗视角 (scene_marvin_900_state)

## 需求口径 (用户指定, 最终版=双小窗)
- 视角开在右下角独立画中画小窗, **不覆盖/不改动主界面**、主相机、主视角、通道开关、主流程。
- **两个窗**: ① 后→前: 相机在右臂 TCP 的**世界后方**斜上45°; ② 前→后: 相机在 TCP 的**世界前方**斜上45°; 都俯视 TCP 点 (`lookAt=TCP`)。前/后方向用**大地/世界固定轴** (`后灰桌→前桌`: `D.table.pos_mm[0] - TABLE_GRAY.pos[0]` 定轴, 缺省 +X), 两窗均 `eye = tcp ± fwd*(D/√2)`, `eye.z += D/√2` (D≈450mm, 无外侧横移), `cam.up=(0,0,1)`。**禁止**用安全通道切线/前进方向定相机方位——通道转弯或 TCP 过折点会让镜头 yaw 突变; 用户明确要求“参考大地, 不要突然变化角度”。相机只跟随 TCP 平移, 方位/俯角相对世界恒定。
- 第三人称跟随窗里 **必须显示 7 轴右臂** (用户会问“7轴机器人哪里去了”)。只有第一人称镜头真的贴在 TCP 上、被自身手臂挡住时才是例外。
- 主视口若关了安全通道: 仅 PIP 渲染时临时打开 `CORR` / `FUTURE_CORR_GRP.R/L`, 渲染后还原, 保证窗内看得到中心轨迹线。
- 跟随位姿用 `arm.dispTcp` 优先, 没有再用 `arm.tcp`。

## 实现 (tools/space_tray_scene_page.py)
- 按钮 `#bTcpView` (`🎥 右TCP视角`) → `_tcpViewSet(on)` 一次开关两个窗; 每窗标题栏有单独 ✕ 关闭。
- CSS 用通用类 `.tcpPip`: `position:fixed; right:12px; width:330px; z-index:80; border:1px solid #0ea5e9`, 两窗在右下纵向堆叠; 每窗独立 `div + canvas + THREE.WebGLRenderer + PerspectiveCamera` (键 `back` / `front`), 相机 `layers.set(0)` (主视口的胸前相机面板在 layer1, 不能混入)。
- 渲染挂点: `draw(force)` 在主 `renderer.render(scene, cam)` 之后调 `if(TCP_VIEW_ON) try{_tcpPipRender(false)}catch(e){}`; **不要**改主 `cam`/`V`/`TARGET`, 也**不要**在 pointermove/wheel/setViewRaw 里加退出逻辑 — 小窗与主视角完全独立。
- 帧更新 `_tcpViewUpdate(cam, key)` 单独算每个窗的 eye/lookAt; 世界固定轴在 `_tcpWorldFwd()` (场景数据定了就不再变); `cam.up=(0,0,1)`; `fov=62`, `near=5`, `far=30000`, `aspect=W/H`。调试口 `window.__TCP_VIEW` (`on/set/dbg()/pip()`), `TCP_VIEW_DBG` 记 `tcp/world_fixed/fwd` 及每窗 `eye` 等, 便于从页面状态对账。
- 收起只 `display:none`, 不重建 renderer/canvas; 小窗内不修改任何主场景物体可见性的持久状态。
- 若确实需要临时改 `visible` (只在第一人称挡视线时): 改动前记录 `[obj, oldVisible]`, **在 `finally` 里无条件还原** —— 不能把还原放在 `render()` 之后而不兜底, 否则渲染一抛异常右臂就永久消失。

## 页面模板热加载与验收 (不重启 8888)
- `space_server.py` GET 场景页时比较 `space_tray_scene_page.py` mtime, 变了就 `importlib.reload(_TS)`: 改页面模板后刷新浏览器 (Ctrl+Shift+R) 即生效, **不重启 8888**。
- 验证: `python3 -m py_compile tools/space_tray_scene_page.py`; 抽出页面 `<script>` 存 `.mjs` 跑 `node --check`; `curl -s -o /dev/null -w '%{http_code} %{size_download}' http://127.0.0.1:8888/space/tray/scene_marvin_900_state`。
- 🔴 不要为看页面另开第二个浏览器标签: 服务端会让第二个页面变 `__SCENE_PASSIVE` (不渲染/按钮禁用), 并可能抢 teacher 角色; 静态检查+热加载确认即可, 让用户 Ctrl+Shift+R 复验。
- 用户报“7轴机器人不见了”先看他自己屏幕: 用 `scrot` 截屏 + 放大画面核对主视口/小窗各有没有臂, 再对照是否自己刚改了 `visible` 隐藏。

## 陷阱
- 空闲时 `CORR_LAST` / `__FUTURE_CORR_STATES` 可能是旧件遗留规划, TCP 离中心线远; 镜头方向与俯视点一律固定 (世界轴决定前/后, `lookAt=TCP`), 通道数据只用于场景里画中心线, 不参与 PIP 相机取景。
- PIP 相机如沿用主相机 `layers.enable(1)` 会把胸前相机面板也画进小窗, 视觉像悬浮灰块; 必须 `layers.set(0)`。
- 窗口尺寸/位置由 CSS 控制, 改大小同时改 `TCP_PIP_W/H` 和 `canvas` 宽高, 否则相机 aspect 拉伸。
- 双窗 = 两个额外 WebGLRenderer; 每帧只做两个 330×198 渲染, 不要为每个窗重建 renderer/canvas (会泄漏上下文变慢)。

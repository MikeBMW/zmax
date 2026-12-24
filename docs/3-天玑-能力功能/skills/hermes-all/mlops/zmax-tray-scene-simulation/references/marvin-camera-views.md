# Marvin 相机朝向与 HMI 六视角（scene_marvin / scene_marvin_900）

## 规格与页面落点
- 头部前/后视 Gemini 335、左/右侧视 Gemini 305 的俯角在 `/space/marvinpro` 与 tray 场景页统一为 **向下 35°**。改完 grep `pitch.*30|下俯 30°|30°↓` 确认没有残留；机身上只画相机外形/平面，不画角度弧线（除非页面本来有 pitch 标注）。
- 胸前 Gemini 435：位于立柱正面中心（机器人局部 `x=75,y=0,z=1100`），**浅色扁平嵌入**、`x` 最大不超过 75（不突出），用低对比浅灰面板（如 0xd3dce6）和 3 个很小的淡色镜头点；不要画角度/弧线，只显示平面。实际相机方向朝 +X、向下 **40°**。
- 所有头部相机视角都从相机组的世界矩阵取 `position/dir/up`，再 `c.lookAt(p+dir*1000)`：
  - 前 335：`rotation.y=+MV_P`（MV_P=35°），up 的 Z 分量为正。
  - 后 335：**不要用 `rotation.y=Math.PI-MV_P`**；该旋转会把 local +Z 转成 `(sin p,0,-cos p)`，up.z 为负，HMI 画面上下倒置。用正规基 `X=(-c,0,-s), Z=(-s,0,c), Y=Z×X` 构造四元数。
  - 侧 305：用基 `X=(0,sg*c,-s), Z=(0,sg*sn,c)`（`sg=+1` 左侧，`-1` 右侧），`Y=Z×X`；pivot `y=±117.5` 让镜头前缘基本贴平头侧；相机 fov 取竖向 68°，前/后 55°，胸前 58°。

## 视角渲染钩子
- `buildMarvinRobot()` 里把相机组注册到 `window.__TSC.marvinCams={F,B,L,R,CHEST}`（F/B/L/R 是组，CHEST 是胸前 anchor 组）。
- `viewFrame` 白名单 `_VCAM` 必须同时加入 `headF/headB/headL/headR/chest`；`camPresetPose` 分支统一读 `marvinCams` 世界矩阵，`chest` 用 `CHEST`、fov 58、相机位置沿 dir 偏 0.8mm 防 z-fight。
- HMI 小窗最终映射：② 胸前 `data-cam="chest"`、③ 俯视 `top`、④ 左侧 `headL`、⑤ 右侧 `headR`、⑥ 环前 `ringF`、⑦ 环后 `ringB`。
  - **⑦ 必须保持环后 `ringB`**，不要换回头部后视 `headB`；环后朝 −X、俯 35°，upright。
  - 如果 HMI 画面倒置，先检查相机组的 up 向量（`matrixWorld` 第二列/第三列），不要先用 CSS `transform: rotate(180deg)` 掩盖；CSS 旋转会破坏截屏/取证和后续相机复用。
- HMI 的 `updateWristFeeds()` 已经按 `img[data-cam]` 调场景 `__S.viewFrame(key,w,h)` 并写 dataURL；只改 `data-cam` 与场景白名单即可，不需要额外接口。

## 胸前面板不要出现在其它相机小窗（环前底部灰矩形）
- 环前 `ringF` 相机位于机身内部朝 +X，机身壳是单面材质（从内部看正面被背面剔除），因此会透过外壳看到刚加的胸前 Gemini 435 面板，HMI 环前窗口最下方出现一块浅灰色矩形（用户会问「是什么/删掉」）。
- 修法：胸前面板与 3 个镜头 mesh 用 `layers.set(1)`；`viewFrame` 创建的 `_VCAM` 相机保持默认 layer0（天然不渲染 layer1）。主 3D 相机要 `cam.layers.enable(1)`，**必须在页面模块尾部 `window.__S = {...}` 定义处执行**：`buildMarvinRobot()` 是 async 且在 `window.__S` 赋值前运行，在它里面写 `window.__S.cam.layers.enable(1)` 会因 `__S` 尚未定义而静默失效（mask 仍=1）。
- 排查时别被 AABB 首命中误导：相机起点在 `marvin_robot` 大盒内部，射线 slab 的 t0=0 会先命中机器人本体；按颜色/位置查具体 mesh 更快（胸前面板 color `0xd3dce6`、世界位置约 `[154.6,250,350]`、parent `marvin_robot`）。
- 不要删面板几何（主 3D 里还要看到胸前相机）；验收：`__S.cam.layers.mask===3`，`__S.viewFrame('ringF',800,450)` 底部无灰块，`viewFrame('chest')` 正常出图，主视图仍显示面板。

## 验收
1. `python3 -m py_compile tools/space_tray_scene_page.py tools/space_tray_hmi_page.py`，抽 scene module 与 HMI script `node --check`，重启 `zmax-space-8888`。
2. 浏览器打开 `scene_marvin_900`，读 `marvinCams` 世界矩阵：`dir=(m[0],m[1],m[2])` 归一化，`downDeg=asin(-dir.z)*180/pi`。四路 head 应为 35°，CHEST 应为 40°；胸前 anchor 世界位置为 `[155,250,350]`。
3. 调 `window.__S.viewFrame('headF'|'headB'|'headL'|'headR'|'chest',240,135)` 均返回 dataURL。
4. 打开 HMI 登录后查 `#views img.camImg`：`chest/ringF/top/headL/headR/ringB` 的 `naturalWidth=240, naturalHeight=135` 且 `src.startsWith('data:image')`；⑦ 文本为「⑦ 环后」。
5. 550C 同步 `tools/space_tray_scene_page.py`、`tools/space_tray_hmi_page.py`、`tools/space_marvinpro_page.py`，`py_compile` + 重启 `zmax-space-8817 --no-block` + md5 对齐；提示用户 Ctrl+Shift+R。

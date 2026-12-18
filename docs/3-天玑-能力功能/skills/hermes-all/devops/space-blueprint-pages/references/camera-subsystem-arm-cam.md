# 相机子系统 CAM-SUBSYS 与手臂相机页

## 固定视觉子系统（PPT/方案里的单一子系统口径）

`/space/topcam` + `/space/camring` 装在同一立柱总成，归并成 **1 个固定视觉相机子系统 CAM-SUBSYS**：

- 立柱 φ140×328 + 底座法兰 φ189×12；顶视相机 TOP-CAM 支架在柱边，z 约 334（透镜 z≈337）。
- 顶视相机 1×（单前视 x=+57.5）或 2×（前后双视 ±57.5，背净距 90）；机身 90(Y)×25(Z)×25(X)，俯 35°，FOV 87°H×58°V。
- φ200 环：OD200 / ID168 / 厚14，z=433..447；抱箍 φ146（z306..326）+ 钢条 22×4×L117.8 从立柱两侧斜上到环底。
- 环前 CAM-F (+86,0,453) 朝 +X，环后 CAM-B (−86,0,453) 朝 −X；相机同为 90×25×25，透镜 z≈456，俯 35°。
- 环前/后相机俯角可由 `/space/camring` 滑杆 tilt 0–60° 调（默认 35°），`ringOD` 160–260 联动内径/相机/钢条。
- 输出口径：图像帧 + 时间戳/帧龄 → 550C/VEH.5.252 YOLO → 视觉引导/定位/复检；属固定子系统，不随臂运动。

## 腕部相机（eye-in-hand）

- 左右腕部相机与 `/space/topcam` **同型号 90×25×25**，但独立于固定 CAM-SUBSYS，随臂运动。
- 位置 = `p6 −28mm·工具轴 ±52mm·侧向`（右 +52 / 左 −52），光轴看向 `TCP +170mm`；
  `/space/arm` 顶部可切 `右腕 / 左腕 / 关相机`。
- 2D 三视图画四角视锥时用 **水平 87° × 垂直 58°**（单独 `rad_r = D·tan(43.5°)`、`rad_u = D·tan(29°)`）；
  HMI 里 Three.js `PerspectiveCamera.fov` 是**垂直视场**，所以 `fov=58` 与 FOV87°H×58°V 是同一口径，不要把它改成 87。
- 相机在 1.4m 臂长上只占 ~25px：给 PPT 加 `shot_arm_zoom_front/top/iso.png` 局部放大，比把整页截图放大更清楚。

## 页面与清单的生效检查

- `/space/arm` 等页面是服务模块里的 HTML 字符串，被 `space_server` 启动时 import ⇒ 改文件后必须重启承载页面（8888）才生效；
  用户重复说“没有相机/没有啊”时先 `curl <page> | grep -c '<新标记>'`，0 就重启并回读 live HTML，再截图。
- 改相机模型后页面里的 `vCam` 文案/标题/FOV 也要同步；`/space/arm` 断 8797 关节时按 URDF 零位显示并标注 stale。
- `/space/camring` 条目在 `tools/space_index_page.py::ITEMS` 登记（title 含 `camring`），清单是服务启动时加载的 ⇒
  改完清单也要重启 8888 才在 `/space/` 出现；先 `curl http://127.0.0.1:8888/space/ | grep -c camring` 再决定是否重复添加。

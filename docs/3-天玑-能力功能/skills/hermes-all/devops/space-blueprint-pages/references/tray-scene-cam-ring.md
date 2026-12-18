# space/tray/scene 黑色机器人顶视相机上方 φ200 相机安装环 (cam_ring)

## 需求 (老倪 2026-12-17)
参考 /space/topcam (D435 90×25×25 俯 35° 前后双视) 做场景里的相机安装环: 直径 20cm, 装在黑色机器人顶视相机上方, 环前后各 1 相机分别向前(+X)/向后(−X)看; 两侧细长钢条固定在 topcam 圆柱两侧。

## 几何 (tools/space_tray_scene_page.py buildCart OV.ringCam; 黑色车 CART 用 ringCam:true, 不再用 rearCam)
- 立柱 φ140×328 + 法兰 φ189×12 @ 车局部 (0, CL=0, 0); 相机顶 ~z359。
- 环: OD 200 / ID 168 (带宽 16) / 厚 14, z 433..447 (中心 440), ExtrudeGeometry(shape+holes) 直接沿 Z 拉伸 (场景 z-up, 不要转).
- 抱箍: 圆柱 r73 h20 套在立柱外侧 z 306..326 (深灰)。
- 两侧钢条: box 22(X)×4(Y)×L118, 从 (0,±74,316) 到 (0,±88,433), rotation.x = −atan2(dy,dz); 每侧抱箍 2×M5 头 (钢条外侧面, 轴向 Y), 环顶每侧 2×M5 (y=±90, 轴向 Z)。
- 相机: 环上 x=±86 各 1, 底座 box 34×44×10 (顶面 447+10), cg origin (±86,CL,457); 前相机 cPitch.rotation.y=+35° 朝 +X; 后相机先包一层 wr.rotation.z=π 再挂 cPitch.rotation.y=+35° 朝 −X (前后严格镜像、顶部仍朝上; 不要用 rotation.y=π−35° 会把局部 z 翻向下插入环/柱)。body 25(X)×90(Y)×25(Z), 面板 1.6 厚 + 3 镜头 (中蓝 #1d4ed8, 两侧黑) + 红外红球 (同 buildCart 内顶视相机写法)。
- 调试: window.__TSC.camRing (names stripN/stripP/camFront/camBack, userData.spec {ringOD:200,ringID:168,thk:14,zTop:447,tilt:35,cams:2}); camRing.userData.camFront/camBack 直接是 cg3 组。
- scene.json 新增 cam_ring (ring/strips/clamp/cameras/src) 作真源文档。

## HMI 环视视角 (⑦ 环前 / ⑧ 环后)
- HMI (`space_tray_hmi_page.py`) 总览在 ⑥ 后视 后加两个小窗 `data-v=ringF` / `ringB`, img `data-cam=ringF/ringB`, `#views` 网格列数要把 `repeat(5,1fr)` → `repeat(7,1fr)` 且 `.vw.big{grid-column:1/8}` (点窗放大由 JS 动态算列数, CSS 初始跨列也要同步改)。
- 相机机位不要另写死坐标: scene `renderViewFrame` 的 `_VCAM` 加 `ringF/ringB`, `camPresetPose` 取 `window.__TSC.camRing.userData.camFront/camBack` 世界矩阵; 从 cg3 向下找到唯一子组链的 cPitch (`let cp=o; while(cp.children.length===1 && cp.children[0].isGroup) cp=cp.children[0]`), 镜头方向=局部 +X、up=局部 +Z 经世界四元数变换, 位置=cp 世界位置沿 dir 前进 13.5mm (机身深 25/2+面板 1), fov 58, near 5, lookAt(pos+dir*1000)。
- 这样环视角与场景真实 mesh 永远同姿同向; 默认姿态/HMI 同步沿用 viewSig 含双臂关节角的刷新机制即可联动。

## 坑
- buildCart 内 T (相机 spec) 是 if(withCam) 块内局部 ⇒ 环代码自己定义 TS={bodyW:90,bodyH:25,bodyD:25,tilt:35}; 要用 CL 也用自己 RCL。
- 去掉黑色车 rearCam:true 后, 页面 ?cam=rearcam / HMI ⑥ 后视窗是 camPresetPose 预设机位, 不依赖那个 mesh, 不受影响。
- 渲染取证同 tray 场景其它改动: headless 不自动跑循环, 先 renderer.render(scene,cam) 再 toDataURL → POST /space/tray/scene/shot; 同一秒两次上报会重名覆盖, 中间 await 1.2s。

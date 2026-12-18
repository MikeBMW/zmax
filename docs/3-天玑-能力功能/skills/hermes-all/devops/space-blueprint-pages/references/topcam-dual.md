# space/topcam 前后双视相机 (?mode=dual)

## 几何口径 (tools/space_topcam_page.py)
- 沿用立柱 φ140×h328 @ (0,+250)、法兰 φ189×12、D435 机身 90(Y)×25(Z)×25(X)、俯角 35°、FOV 87°×58°。
- 相机装在立柱边缘 (原先在中心会遮挡下视视野): camX = dualC = R − bodyD/2 = 70 − 12.5 = 57.5 (外侧面与立柱 φ140 边缘平齐), 背净距 dualGap = 2*57.5 − 25 = 90。
  - 单前视: 整机 +camX 偏移 (CWS)；双视: 前视 CWF (DX=dualC)、后视 CWR 关于 x=0 镜像；中座 mountAt(cx) 18×36 (mountW×mountL) 每机一个, 坐在立柱顶 z H−10..H+gap。
  - 遮挡自检: 镜头面 x=74.91 (> 柱边 70), 视锥四角光线到柱顶平面 z=328 时 x≥79.3 > 70 → 不被柱顶挡住 (改前镜头 x≈17.4, 到 z=328 时 x≈21 → 被柱挡住)。
- 视锥: 通用 hitRay(L,sx,sy,{f,r,u})；前 FR_S={FWD,RGT,UPV}，后 FR_D={f:[-CT,0,-ST], r:[0,-1,0], u:[-ST,0,CT]} (绕 Z 转 180° 的正当旋转)。
- 实测覆盖: 前视 x 239..3282，后视 −3282..−239 (镜像对称)，y −61..561。
- URL 参数未给 camX/dualC 时自动跟随 colD/bodyD；json 白名单已含 camX/mountW/mountL。
- /space/tray/scene 的三台顶视相机 (黑车 buildCart p1 / 蓝车 CART2 / 红车 CART3) 同口径: buildCart 里 cg.position.set(camX=57.5, CL, colH+gap) + 中座 box(18,36,16) 在 z=colH−10..colH+gap; 转 180° 的车镜头自然朝世界 −X。校验: 三组 cam 的 world→local bbox x≈47.3..82.1, z≈326.8..361.6。改完用 renderer.render(scene,cam) 后立刻 toDataURL → POST /space/tray/scene/shot 落盘给 vision 看 (直接调 __S.setView('iso') 会把 cam 置 NaN!)。
- 模式切换: `MODE` 来自 `?mode=dual` 或 `?dual=1`；头部按钮 #bSingle/#bDual → setMode() → applyMode() 重画四联；window.__MODE() / __TC.setMode() 可断言。

## 坑
- `poly(g,pts,fill,stroke,lw,dash)` 的 dash 必须是数组 `[4,3]`，传字符串会在 setLineDash 抛 TypeError，且被 ResizeObserver 吐掉，表现为某个视图只画一半 (整个函数在建机身之前就断了)。
- `note()` 是 11px monospace ~6.6px/字符；画布宽 380~415px → 文字 ≤50 字符，否则右侧被裁。
- 俯视/轴测的 fit 不要包含覆盖远边 (~3200mm)，否则相机/立柱缩成一点；只投近边点 + 箭头外扩，沿用原单视习惯。
- 左视 (Y–Z) 前后机投影完全重合：后视用虚线叠画示意；前视镜头面仍按单视坐标 CW 画 (不受 DX 影响)。
- /space/topcam.json 参数白名单在 tools/space_server.py 的 topcam.json 路由里，新增参数要同步加进去。
- 改完重启 zmax-space-8888；用 browser_console getImageData 数镜头蓝像素 (#1d4ed8) 可客观判定某视图是否真的把相机画出来了。

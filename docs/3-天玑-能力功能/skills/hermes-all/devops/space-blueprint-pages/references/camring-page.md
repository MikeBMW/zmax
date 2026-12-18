# space/camring = 环形前后相机 (φ200 安装环) 三视图页

## 来源与口径
- 与 /space/tray/scene cam_ring 同口径 (黑色机器人顶视相机立柱上方):
  立柱 φ140×328 + 法兰 φ189×12 (z0..12) · 抱箍 r73 z306..326 · 环 OD200/ID168/厚14 z433..447 (中心440)
  · 钢条 22×4×L118 两侧 y±74→±88,z316→433 · 相机 90×25×25 @x±86 z453 俯35° (前+X/后−X, 同 /space/topcam SPEC)。
- 页面坐标: 原点=立柱底面中心 (车顶板 z=0); 相机局部 (x 前后,y 左右,z 上, 原点=底面) → 先绕 Y 俯 tilt → 后相机再绕 Z 转 180° (不要用 ry=π−tilt: 那会把局部 z 翻成向下, 后相机机身插进环里! 正确= Rz(π)∘Ry(+tilt), 与三.js 同理) → 平移到 (dir*camX,0,CAMZ=RT+baseT=457)。底座厚 baseT=10 (6 时前下底边 z=445.8 会插进环顶 447 约1.2mm, 10 后 min z=449.8 > 447)。

## 实现 (tools/space_camring_page.py: SPEC + CR_HTML; 路由 /space/camring(.html|_ring|ringcam) + .json; index key camring)
- 4 视图: 主视从 +X (Y–Z, 前相机镜头正对观察者, 只在法向朝向观察者时画镜头) / 侧视从 +Y (X–Z, 两相机朝外俯 35° + 光轴箭头) / 俯视从 +Z (真实环带 evenodd: 外圆+内孔, 钢条/底座/相机投影) / 轴测 ISO30 (立柱只画 z≥150 并画折断线, 否则 328 高柱把图缩很小)。
- 两滑块: 俯角 0..60° (setTilt), 环径 160..260 (setOD → syncDerived: ID=OD−32, camX=OD/2−14, stripY1=OD/2−12)。URL 参数同名可覆盖。
- 辅助: 光轴箭头 = 嘴面中心沿法向 34mm; 螺栓标记: 抱箍 2×M5/侧 (z collar±5) + 环顶 2×M5/侧 (x±6, y=RI+6)。
- window.__CR={S,DRAW,setTilt,setOD,redrawAll,allCorners,vb} 供自测。

## 坑
- 右侧列两个矮面板 (俯视/轴测 248px 高): pad 留白太大会把 φ200 环缩成 60px; 俯视用 pad {l:44,r:70,t:62,b:52} + 文字压到 1 行 + grid rows 1.12fr/.88fr; 轴测用 isoCorners()(只取 z≥150) + 折断线。
- 主视里信息块在画布固定 y=40/56, fit 的 pad.t 要 ≥84 否则图形顶到字; 侧视 pad.t=112。
- 侧视里两个相机中心距 (2×86) 容易压到顶部信息行, 直接删掉该 dimH (信息行已写 @x±86)。
- 改完 node --check + restart zmax-space-8888 + browser_console 扫 canvas 像素 + browser_vision 看字有无重叠。

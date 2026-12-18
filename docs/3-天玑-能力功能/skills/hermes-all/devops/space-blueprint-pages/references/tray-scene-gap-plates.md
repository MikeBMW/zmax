# space/tray/scene 黑色小车两侧填充平板 (gap_plates)

## 几何真源 (tools/space_tray_scene_page.py: scene_payload 末尾) — 2026-12-17 扩为小车四周 4 块
- 黄桌: D.table.pos_mm=[650,250] · 600(X)×1600(Y)×30 → x∈[350,950], y∈[-550,1050]
- 黑车: pos=[0,250] · L600(X)×800(Y) → x∈[-300,300], y∈[-150,650]
- 灰桌: 车后留 60 缝 → 中心 x = 0−300−60−300 = −660 → x∈[-960,-360]
- 4 块板 (均厚 12, 顶面 z=0 与桌面/车顶齐平, 四周 0.5mm 装配缝; 每块 3 压板 + 3 L托架 → M6 6 + M8 6; 合计 M6 24+M8 24):
  | axis | 填的区 | 板 x | 板 y | 尺寸 |
  | x | 车→黄桌缝 50 | 300.5..349.5 | −149.5..649.5 | 49×799 |
  | x | 车→灰桌缝 60 | −359.5..−300.5 | −149.5..649.5 | 59×799 |
  | y | +Y 缺口 710×400 (两桌之间) | −359.5..349.5 | 650.5..1049.5 | 709×399 |
  | y | −Y 缺口 710×400 (两桌之间) | −359.5..349.5 | −549.5..−150.5 | 709×399 |
- 连成整块 1910×1600 (x −960..950, y −550..1050) 工作台面 (gray+cart+4板+yellow 无空缺)。
- 口径: 老倪说「前后桌子」= 黄桌/灰桌; 「中间夹着的桌子」= 黑色小车 ±Y 两侧这两块 709×399 填充平板。要“放在桌子中间/两边”的工装 (如翻转电机) 默认落在这两块板上 (顶面 z=0, 可 4×M8 固定), 不是黄/灰桌。
- 连接 (全部拧在小车上, 不拧桌子):
  - 跨缝压板 60×36×5: x 向板压板长边跨 X (size [60,36,5]) 居中 seam x=±300, 站 y=50/250/450; y 向板压板长边跨 Y (size [36,60,5]) 居中 seam y=−150/650, 站 x=−180/0/180; 每块 2×M6 (seam±15)
  - 车侧 L 托架 (axis x|y): 竖肢 6×(z −70..−12) 2×M8 水平拧入车侧 (z=−40, ±9); 横肢 6 (z −18..−12) 从车侧伸到板外缘 (hw=gap_w−4)
  - brackets 里 axis=x 用 seam/at(站Y); axis=y 用 seam/at(站X); JS 已按 axis 分支画竖肢/横肢/M8 轴向
- scene.json `gap_plates` (plates/straps/brackets/bolts/work_area/total); JS 建 mesh 组名 gap_plates (window.__TSC.gapPlates, 92 children); `?plates=0` 可隐藏。

## 坑
- 本页在 headless 浏览器里不跑渲染循环: 截图全白但 __TSC.scene 已加载 146 children。
  取证: `__TSC.renderer.render(__TSC.scene,__TSC.cam)` 后 `renderer.domElement.toDataURL('image/png')` POST 到 `/space/tray/scene/shot` → 存 `zmax_data/screenshots/tray_scene_*.png`, 再用 vision 看。
  改相机: `__TSC.cam.position.set(-60,1500,620); __TSC.cam.lookAt(0,250,-10)`。从 +Y 看: +X 在左 (黄桌侧), −X 在右 (灰桌侧)。
- 加完几何后 scene.json 需重启 zmax-space-8888 才生效。

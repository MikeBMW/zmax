# space/flipmotor = 长叉夹爪 (翻转电机驱动的双长指夹爪)

## 口径纠正史
- 首版画成了翻转电机本体 (EPAS 伺服) — 用户纠正: 「错了, 我要的不是电机, 是那个电机控制的那个长叉子的夹抓」。
- 改版画**长叉夹爪本体**: 翻转轴毂/夹持板(接电机输出) + 横梁 + 双长指(每指=内银条 + 同步带(齿形) + 外银条, 外条 4×M4)。
- 照片 `/home/ubuntu/Documents/翻转电机.jpg` 无尺寸标注; 长叉夹爪在右侧 (两根平行长指+带齿条, 上端黑滑座), 按 M4 螺钉头/带齿距比例原估指长 420 / 指宽 34 / 开档 90。
- 用户最终口径: **指长 100mm (10cm)**, 不是 420; 页面 SPEC/tineL、index 描述、场景构建器三处必须同改, 否则页与场景对不上。页面与 JSON 仍要标注「示意, 原图无标注」并允许 URL 覆盖。

## 实现要点 (tools/space_flipmotor_page.py)
- 原点=翻转轴心, 轴沿 X, θ=0 叉子朝 −Z; 全部几何先 rotX(θ) 再投影。
- 视图: 主视从 −X (Y–Z, 叉形轮廓, 旋转平面内直接 2D 画; 带齿/螺钉都画) / 侧视从 −Y (X–Z) / 俯视从 +Z (X–Y) / 轴测 ISO30。
- 两滑块: 开档 gap (40..150) 与 θ (0..180) → setGap/setTheta → redrawAll; ?gap=&theta= 可覆盖。
- 旋转后尺寸标注不可再用未旋转坐标的 dimH/dimV (会指错位置) ⇒ 主视改成画布固定位置的 2 行信息块; 俯视开档 dim 仅 θ≈0/180 时画 (否则投影 ≠ 真值)。
- 清单 ITEMS key=flipmotor 改名; /space/flipmotor/photo 仍服务原 jpg; /space/flipmotor.json 参数白名单已換成新 keys。

## 场景内安装 (tray/scene `D.flip_motors`)
- 需求演变: 最初竖装在前后黄/灰桌 (520 高立柱, 长指 420); 用户四次纠正 —— 指长改 100mm、不要立起来要平躺、不要放前后桌子要放中间夹着的桌子、叉子要朝向机器人。最终口径 = **指长 100mm + 卧式平躺低座 + 装在黑色小车 ±Y 两侧中间填充平板 (不是黄/灰桌) + 默认 θ=90° 长叉水平且指向机器人**。
- 几何真源: `space_tray_scene_page.py::scene_payload()` 加 `flip_motors` (spec + 两台 units: fork_axis / plate.size / plate.center_local / bolts_local / gap / theta_default); JS 构建器放在 `matMetal` 等材质和 `makeModule` 之后 (这些 const 必须先初始化, 放前面会 TDZ 报错)。
- 单台结构 (局部原点=叉轴中心, 轴沿 X, θ=0 叉朝 −Z): 底板贴桌面 → **低底块 140×86×(axisZ−T−41)** 直接托住电机 (没有高立柱) → 翻转电机 150×82×82 卧放 + 端盖/法兰 → 轴毂 φ84×26 + 夹持板 40×68×8 → 绕 X 旋转组 (`forkRot`) = 横梁 + 双长指 **100×34×22** (X 向三层: 内银条7+同步带8+外银条7; Y 向宽34; 4×M4 位置 `-94-k*(tL-36)/3` 随 tL 缩放) + 夹在指间的光模块。
- 光模块夹持方向随指长变: 指长 100 < 模块长 149.7 ⇒ 不能再把模块竖着塞 (会顶进横梁), 改为**横夹**: 模块长轴沿 X 穿过指间、宽 22.58 沿 Y 进入 gap 24 (内侧面 ±12 留 0.7mm)、厚 10 沿 Z, 放在 `z = -76 - tL*0.60` (指段内); 无需 rotation。模块中心随叉翻转时按 `fork.rotation.x` 绕叉轴走。
- 高度/避让: 叉轴高 **axis_z=200** (不是 520); θ=0 指尖 z = 200−176 = 24mm 离桌面, 模块最低 ~64mm, 所以 0..180° 全转不穿桌面; 默认 **θ=90°** 时叉子水平指向 +Y (z 约 142..258) 即「平躺」; 最高处 θ=180 约 376。
- 底座板 4×M8: 平垫 r9.5×2.2 + 六角头 r7.2×8.5, 局部 z = −axisZ+T (板顶) 往上叠; 板顶=桌面 z0。`theta_default` 进 payload (两台都 90°), 构建后调用 `setFlipTheta(u.theta_default)` 让首屏平躺而不是竖着。
- 布置要按 scene.json 实际占位算, 不能凭图估: 最终放在**中间夹着的桌子** = 黑色小车 +Y/−Y 两侧 709×399 填充平板 (x−359.5..349.5; +Y y650.5..1049.5, −Y y−549.5..−150.5; 顶面 z=0, 厚12), 不是前后黄/灰桌。两台绕 Z 对称: **flipN (+Y) fork@(0,860,200) yaw=180 → 长叉朝 −Y; flipS (−Y) fork@(0,−360,200) yaw=0 → 长叉朝 +Y**, 都指向黑色小车 (y=250)。底板 160×120×12 + 4×M8 落在板内 (flipN x0..160 y800..920; flipS x−160..0 y−420..−300); 默认 θ=90° 叉尖 y=684 / −184, 距小车边 (y=650/−150) 34mm、距板边 33.5mm。改朝向只换 yaw (0↔180), 底板/螺栓/包围盒必须按新 yaw 同步算, 否则底板越界或螺栓孔跑出板外。
- 交互: 工具栏 `🔄 翻转电机` 按钮 (文案带当前度数) + `#flip` 面板 (滑条 0..180、0/90/180° 按钮、▶ 演示固定 0→180 缓动 requestAnimationFrame), 调 `setFlipTheta(d)` 设 `fork.rotation.x`、更新滑条/读数/按钮并 `draw()`; 暴露 `__S.setFlipTheta/flipTheta/flipMotors` 与 `__TSC.flipMotors`; `body.embed` 隐藏列表加 `#flip`。
- 自测: `new THREE.Box3().setFromObject(unit.group)` 核对两台 AABB 全在各自填充平板内 (flipN x−75..181 y684..920; flipS x−181..75 y−420..−184; z max 258 平躺), 遍历 `name==='boltM8'` 世界坐标对上 payload `bolts_world_xy`; 默认 `__S.flipTheta()==90`; `setFlipTheta(0)` 指尖世界 z=24 不穿桌, `setFlipTheta(180)` 模块翻到轴上方; 页面无 console 报错、flipmotor 页显示长指 100×34×22。渲染取证走 canvas.toDataURL → POST `/space/tray/scene/shot` (主画布用 browser_vision 截图可能全白, 要用 canvas.toDataURL 落盘再看), 同一秒两次上报会重名覆盖, 中间 await >1.1s。

## 坑
- 删了 header 里的 span (#vH/#vHL) 但 JS 还 document.getElementById('vH').textContent → TypeError 使整个 script 中止, 四图全空白且 console 报空 exception。 JS 里全部用「取不到就跳过」写法。
- 页面 header 加了滑块容易换行, 导致 .wrap 高度计算溢出; 缩窄 range 宽 (86px) + 精简单 tag 文本 + font 12px 保持单行。
- 改完 systemctl restart zmax-space-8888; 验证用 browser_console + browser_vision 截图看四个视图。

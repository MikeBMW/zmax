# 三视图页接入真实 URDF 网格手臂

适用：`/space/*` 三视图/轴测页里要求「手臂换成 <型号> 的 URDF」。不要继续用线段示意杆，拉真实 xacro + GLB 做 FK + 2D 轮廓投影。

## 1. 找真源（先查本地，再查 GitHub）

- 天机 Marvin 描述包：`https://github.com/fiveages-sim/robot-descriptions-tianji`，子包 `m6s_lite_ccs_description/`、`m6_ccs_description/`、`marvin_pro_description/`。先列树再只下需要的文件：
  ```python
  url='https://api.github.com/repos/fiveages-sim/robot-descriptions-tianji/git/trees/main?recursive=1'
  # 过滤 xacro/ + meshes/*.glb，再 raw.githubusercontent.com 下载
  ```
- 缓存目录放在数据盘（如 `zmax_data/urdf/<model>/`），不要把 10MB+ GLB 塞进 git 代码库；生成后的 2D 轮廓数据约 100–200KB 可入库。
- **全尺寸 Marvin Pro 官方模型包**（含 CCS-696 / CCS-809 等版本）在 docs.gentorobotics.ai 的 `resources/downloads`（Google Drive，如 `Marvin-Pro-M6_URDF_wGripper`）。`curl -sL "https://drive.google.com/uc?export=download&id=<ID>" -o pkg.zip` 可直接下；解包含 `urdf/Pro-m6-809.urdf` + `meshes/*.STL`（Link1..8、Arm_*9-11、base_link、head/camera）。只要手臂时拷 Link*、TCP*、Arm_* 的 STL + URDF 到 `zmax_data/urdf/pro_m6s_809/`（约 24MB），base_link.STL 21MB 不用拷。URDF 注释会写清版本差异（CCS-809 相对 696 只把大臂 Link3 加长、Joint3 偏移改 0.400m）。
- 读 `xacro/arm.xacro` + `xacro/robot.xacro` + 同级 `arm_mount.xacro`：所有 joint `origin xyz/rpy`、`axis`、`limit`、左右安装 `left_xyz/right_xyz` 与 `rpy`、visual `origin`/`scale` 都在这里。

## 2. 解析 GLB（无 trimesh 时手工读）

- GLB = 12 字节头 + JSON chunk + BIN chunk；按 accessor/bufferView 取 POSITION float32，按 primitive 的 `material` 取材质名（常见 `white`/`silver`/`black`）。
- **必须应用 node 的 `rotation` 四元数**（模型导出 Y-up/Z-up 校正）；否则轮廓整体转 90°。
- 再把顶点套 URDF visual transform：`visual origin rpy` × `visual scale` × `M_link`。
  - 注意 xacro 里右臂 `direction=-1` 常只体现在 visual：`link5` scale `(1,direction,1)`、`link7` scale `(1,1,direction)`、`link6` visual origin `rpy=(direction*PI/2,0,0)`；关节运动学不要跟着乱改。
- 官方 Pro 包是二进制 STL（无材质名）：80 字节头 + uint32 三角数 + 50 字节/三角解析，取三角顶点 `np.unique(axis=0)` 再做投影；材质按 link 指定（Link1/4/6/8 silver、Link2/3/5/7 white、腕/Arm9 夹爪 black），不要用 URDF 里 SolidWorks 导出的蓝/绿默认色。
- 🔴 官方 URDF 自带夹爪指 bug：`Arm_R11_Joint` 的 origin y=1.793m 且 mesh 自身也在 y≈1.9m，原样渲染会出现几米外飞指；只取到 `Link8` + `*_wrist` + `Arm_*9_Link`（夹爪主体，轮廓已像夹爪），或左右都按正确镜像重建，别原样带上 R11。
- 官方 URDF 还含 base_link/head/camera；只换手臂时提取 Link1..7 链即可，不要把整个 base_link 网格塞进三视图页。

## 3. FK 与姿态

- URDF rpy 用固定轴 `R = Rz(yaw) @ Ry(pitch) @ Rx(roll)`；关节旋转 `R_axis(axis, q)` 右乘在 joint origin 之后。
- 左右臂基座安装通常 `left rpy=(-PI/2,0,0), right rpy=(+PI/2,0,0)`，y 分别为 `+d/-d`（如 Lite 615 为 ±0.2146m）；肩距按 URDF 改机器人上装（如 ±214.6，而不是沿用旧示意值 ±250）。
- 官方 Pro URDF 的 base_link 轴与页面口径不同：URDF X=左右(+X=左)、Y 向前为负(-Y)、Z 上；臂装位 `Joint1_R/L xyz=(∓0.2005, 0, 1.121)`。转换到页面机器人坐标 `(x_our,y_our,z_our)=(-y_urdf, x_urdf, z_urdf)`（X 前 / Y 左+ / Z 上）后再投影/落位。CCS-809 参数：肩距 401、肩高 1121、臂展 809（大臂 400 + 前臂 314 + 腕 95），肩基座 ±200.5,z1121。
- CCS-809 姿态可用 FK+`least_squares` 解（目标 TCP 左右镜像，工具轴 local Z 朝世界 -Z、local X 朝 +X）：left 目标 `(420,280,600)` 得 `Q_LEFT_DEG=[44.9,-51.6,1.0,-71.2,-118.5,35.7,41.9]`，right 镜像符号 `[-44.9,-51.6,-1.0,-71.2,118.5,35.7,-41.9]`；elbow≈(222,±449,900)，tcp=(420,±280,600)。解完把 Q 常量写回生成脚本，别每次运行重新随机求解（否则每次渲染姿态/视图范围漂移）。
- **右臂不等于左臂 q 取负**：两臂 xacro 共用同向 joint origins、仅基座 rpy 相反，直接 `q_right=-q_left` 会让右臂翻到头顶/背后。分别做 IK/FK，目标在 arm_base 坐标系镜像（如左 elbow/tcp 的 y 取负），并断言每个 q 在 `joint limit` 内。验证：两臂 world tcp/elbow 大致镜像，z 合理。
- 用 `scipy.optimize.least_squares` 匹配 elbow joint3 位置 + tcp 位置（权重 0.8/1/0.03 正则），seed 多个；选双臂对称、前伸下探的姿态写进生成脚本 meta。
- 渲染前打印世界坐标 `tcp/elbow` 自检（mm）：两臂 x/y 应对称，z 应在肩高下方。

## 4. 投影成页面 2D 轮廓

- 四视图坐标口径（与页面映射一致）：
  - front：`u=-Y, v=Z`（左臂 +Y 显示在屏幕左）； torso 对称件可直接画，但关节标记/标签用投影后的数据坐标，不要手写 `U(±sh.y)`。
  - top：`u=X, v=Y`（高 Y 在屏幕上方，左臂在上）。
  - side：`u=X, v=Z`。
  - iso：`u=(x-y)*cos30, v=(x+y)*sin30 - z`。
- 每个 link 每个材质 primitive 投影后取 2D `ConvexHull`；按投影面积从大到小排序绘制（大面积 body 先画，silver/black 细节压在上面）。
- 页面通用绘制函数：`drawArmView(g, view, toScreen)` 遍历 `ARM_VIEWS.arms[view][side].links[].prims[]` 画闭合多边形；fill/stroke 按材质：white `#eef2f6/#7f95ad`、silver `#c8d3df/#8798ab`、black `#2b3441/#0f151b`。
- 侧视图两臂投影重合：只画 `left`，footer 注明「双臂重合」，避免双重轮廓发脏。
- 注入 HTML：页面里留 `const ARM_VIEWS=null;`，Python 模块末尾 `MARVIN_HTML = MARVIN_HTML.replace("const ARM_VIEWS=null;", "const ARM_VIEWS=" + _AG.ARM_VIEWS_JSON + ";")`，导入自动生成模块 `space_<page>_arm_geom.py`。

## 5. 画布与布局坑

- 圆弧半径必须用像素差（`U(20)-U(0)` 或 `20*s` 局部变量），不要用 `U(yy)+...` 坐标当半径；否则镜头变覆盖全屏的大黑圆。
- 轴测 fit 的 bounds 要并入所有手臂多边形点；顶部/底部预留 30px（别用 96px 上下 pad，面板矮时机器人会缩成点）。
- 标注引线目标要 clamp 在面板内（`Math.min(w-14, ...)`），文字用 `fillText(text, x, y, w-pad)` 自动压宽；长 footer 必须给 maxWidth，否则被 panel 裁掉。
- 多视图 CSS row 比例别把 iso 压到 0.78fr；`1fr/1fr` 或 iso 需要的高度优先，否则面板矮到文字溢出。
- **宽肩梁一律不要；肩关节埋入还是外露按当前需求切换**：肩关节是否露出是外形要求，不是几何真源。要求「连接处不外凸」时用 340 宽立柱 + 手臂整条世界几何相对官方安装点内移 55mm、下移 45mm（等效肩位 y=±145.5,z=1076），先画臂再画机身把连接藏在柱后；要求「身体窄、把肩关节露出来」时先只收窄基座/立柱（基座 300=y±150、立柱 200=y±100），肩连接座/毂贴在立柱两侧（外伸连接座+法兰/关节环/轴心/8 螺栓/青销），2D 四视图与 three.js 同画；若同时改肩高（如「升到身体与脖子交界」=立柱顶 z1290），必须改生成脚本肩部位移并重生成 ARM_VIEWS 与 3D 关节链（见 §8），不能只移 2D 关节毂。**肩连接点中线 x 必须=底盘中心 x=0**（不能立柱中心 -65、肩在 0，会显得手臂整体靠前）。旧宽肩梁 (`rrect y±330`、侧视 `x[-160,60]`、轴测 `S.beam`) 四个视图与场景都删干净。
- 换更长/更外展的臂后按 `ARM_VIEWS` 实际投影边界扩视图范围：CCS-809 轮廓 front `u±486`、top `x -76..502 / y±486`、side `x -76..502`；把 front `Y0/Y1` 扩到 ±535、side `X1` 550~560、top `X1~660 / Y±535`，否则肘部/夹爪被视口裁切。改完 vision 逐视图确认。
- 更新 SPEC（shoulder_y/span/z、arm_reach_mm、arm_urdf、姿态）、`<title>`/H1/tag、各视图 footer 文字（旧型号/旧臂展/旧肩距 grep 清零）、ITEMS 文案与 `/space/<page>.json`；不要只改图不改登记。

## 6. 验证（必跑）

1. `python3 -m py_compile tools/space_<page>_page.py tools/space_<page>_arm_geom.py tools/gen_<arm>_views.py`
2. 抽 `<script>` 到 `/tmp/x.js` → `node --check` 必须 `JS_OK`（HTML 内的巨型 JSON 也要一起过）。
3. `systemctl restart --no-block zmax-space-8888` → `is-active`。
4. `browser_navigate` 页面 + `browser_vision` 逐视图目检：主视两臂是否装肩、俯视左右标签是否对调、侧视是否单臂、轴测标注是否截断。
5. 检查 `/space/list.json` 首条 key 与页面 data 接口 200，且 JSON 里 `arm_reach_mm/shoulder_span/arm_urdf` 已是新参数。
6. 全页 `grep` 旧型号/旧臂展/旧肩距（如 `615|429|M6S Lite`）应 0 命中；caption 与绘图一起改。

## 7. 头部相机/传感器：选型、俯仰与可读性

- 相机选型按用户给的型号写真尺寸：Orbbec Gemini 335 = 90×25×30mm、基线 50mm、FOV 90°×65°，双目 ±25 + 中央 RGB；Gemini 305 = 42×42×23mm、基线 18mm、FOV 88°×65°，双目 ±9。型号/尺寸/FOV/安装位/俯仰角统一进页面 `S` 与 Python `SPEC.cameras`（`cameras.front/rear/side` 含 model/size_mm/face/z/pitch_down_deg/mount_mm）。
- 坐标口径：+X 前脸、+Y 左、-Y 右、-X 后；主视横向 `u=-Y`（画侧视相机等非对称件时必须传 -y，不要拿物理 y 直接调 `U()`；对称件两侧都画）。当前口径（总高 1570 / 相机高 1500 / 肩高=立柱顶=脖颈交界 z1290）：底盘、基座、立柱、颈、头全部与底盘中心同轴 **x=0**（前后对称）；方型头 `x[-90,90], y±150, z1370..1570`；颈只画露出段 `z1290..1370`（80mm）；立柱 `x[-75,75], y±100, z300..1290`；基座 `x[-100,100], y±150, z220..300`；前/后视 Gemini 335 枢轴 `x=+90/-90,z=1500`；前脸两枚圆形眼 `y=±84,z=1470,r22`——两眼连心线必须落在头部上下对称线（head z1370..1570 → 1470），且比相机中心低、间距比旧版 ±108 收窄；侧视 305 仍 `x=0,y±150` flush 内嵌。
- **头部前后对称防驼背 / 与底盘同轴**：头/颈/立柱/基座共用底盘中心 **x=0**（不是 -65；中心偏后会让前脸探出像驼背，也会让 x=0 的肩连接点相对身体靠前）。前/后视 335 以 x=0 镜像安装（±90），深色前/后端面等宽。头部方型圆角 4，不要大圆角。两眼必须左右对称且连心线在头上下中心线（z=头底+头高/2），不要凭感觉放在靠近顶部。
- **2D 画序坑（脖子看起来太长）**：neck 盒若按全长 `z[1070,1370]` 并在立柱之后绘制，会在立柱正面盖出一条深色长条，即使真实露出只有 80mm 也显长脖子；只把露出段做为 neck（起点=立柱顶 1290）或先画 neck 再画立柱。3D 场景同样把 neck box 改成 `z1290..1370`。
- **侧视 305 不突出（flush 内嵌）**：把头宽定成 y±150，camera face center 取 `y=±(150-recess)`（recess≈11，使下俯 30° 后 42×42 面板四角仍在 ±150 内），机身沿光轴往头部内侧延伸 `D=23`、高度轴随俯仰倾斜；2D 主视画在头部轮廓内的倾斜四边形，俯视画在头内的窄矩形（含双镜头点），不再画外凸 FOV 楔形；特写与 3D 用贴在头侧面的薄深色面板 + 双镜头环即可。
- **方头黑面板留边框**：前脸深色面板别铺满到离头边仅 6mm（会读成整块黑屏）；面板 `y±139,z1384..1536`（相对头 `±150/z1370..1550` 留 10–15mm 浅色壳边），圆眼外径 `r*1.22` 不得越过面板边。特写面板给底部标签留空（区域向下延到 1292/1248，标签放在脖 stub 之下），否则文字压在黑色 neck 上。
- 可俯仰要「看得出来」：侧视/主视剖面同时画 ① 0° 水平位虚线 ghost ② 下俯 30° 实线相机本体（局部光轴 n=(cosθ,-sinθ)，长度=安装距+机身厚）③ 以枢轴为圆心的旋转弧+箭头 ④ 向下 FOV 楔形（垂直 FOV ±32.5°）；标题/脚注写 `俯仰可调 0→30°↓`。
- 小面板里真尺寸相机只有几像素：主视图只留「前视 335/侧视 305/头宽」短标签，另加整行「头部相机特写（放大）」面板 `#pCam`（横跨三列的三格：主视特写 / 侧视特写 / 俯视特写，每格自己 clip+scale），在特写里看清双镜头、虚影、FOV 和关节；CSS `.wrap` 改三行（如 `1.05fr .58fr .78fr`，`#pFr`/`#pTop{grid-row:span 2}`，`#pCam{grid-column:1/4}`）。
- 标签防重叠：俯视主图别在头周围排多条相机标签（只留一条总说明或靠特写行）；轴测把前/后/侧合并成一条 `lead` 并缩短到面板内；所有长 footer 给 maxWidth。
- 外观可读性：相机壳体用深色 `--body`，镜头加 cyan 环；主图镜头半径 clamp ≥1px；特写图可 3–5× 放大，但主视图必须保持真几何尺寸。
- 布局：header 变长会 wrap 成两行，而 `.wrap{height:calc(100vh - 52px)}` 按单行 header 算，会把底部挤出视口；加传感器后缩短 tag/H1 保持 header 单行。
- 3D 相机同步：three.js 里用子 Group 放在枢轴点，局部 +X 当光轴；前视 `rotation.y=+pitch`，后视 `rotation.y=π-pitch`，侧视先 `rotateZ(±π/2)` 再 `rotateY(pitch)`（顺序错会变成滚转/倒挂），并给镜头加 cylX/cylY 环。侧视若内嵌不突出，就不要再挂外凸 `build305` group：在头侧面 `y=±150` 贴 0.8mm 薄深色板（x=0 为中心取 x[-21,21], z1479..1521）+ 双 cyl 镜头（dx±9）即可；前脸圆形眼用 `lensX` 从 x=头前面+1.6..3.2 叠 r22/16/9.5/4.6 同心环，y=±84,z=1470（连心线=头部上下对称线）。

## 8. 把同一机器人放进 three.js 工位场景

- 三视图页的 2D 轮廓不能直接当 3D 模型；按模型格式选 loader：Lite CCS-615 用 `GLTFLoader` 载入真实 `link*.glb`（r160 loader 从 unpkg 取后改 `from 'three'` 为本地绝对路径，另拷 `BufferGeometryUtils.js`）；CCS-809 官方包只有 STL，用 r160 `examples/jsm/loaders/STLLoader.js` 同样改写 import 后落 `tools/STLLoader.js`，`space_server.py` 加 `/space/tray/scene/STLLoader.js` 路由。
- 不要用 `ConvexHull` 生成 3D 凸包代理：多个材质 primitive 的凸包会重叠、法线混乱，看起来像皱纸/线框。
- 关节姿态直接从 Python FK 导出每 link 4×4 矩阵（列主序）：`S(1000) @ Mlink`（GLB/STL 原始单位 m → 场景 mm；STL 无 xacro visual scale/rotation，直接取 URDF visual origin，Pro 包这些 link 的 visual origin 均为 0）。CCS-809 取 `Link1..8 + *_wrist + Arm_*9_Link` 共 10 个部件/侧（跳过 URDF 里 R11 飞指 bug 的 10/11 指），按 link 指定材质 shell/silver/joint/black；矩阵导出时与三视图共用同一个 `MOUNT_SHIFT_*`（当前左右内移 55mm、肩部上移 169mm → 肩高 1290，`MOUNT_SHIFT_DOWN_MM=-169`；不要再写死旧 45mm 下移或 z1076）。STL 文件名路由白名单 `[A-Za-z0-9_]+\.STL` 从 `zmax_data/urdf/pro_m6s_809/meshes/` 读取，注意本地文件不存在返回 404。
- 3D 落位须与 2D 三视图同源：`gen_m6s_809_arm_views.py` 的 `fk_arm` + `MOUNT_SHIFT_*` 同时供 `gen_m6s_3d_geom.py` 使用；改臂型/姿态/偏移只改这一处再重跑两个生成脚本，别手写第二套矩阵。**改肩高**：改 `G.MOUNT_SHIFT_DOWN_MM`（负值=上移；URDF 肩高 1121 → 目标 1290 时取 -169）并把生成脚本 `meta.shoulder_z_mm` 改成 1290，重跑 `gen_m6s_809_arm_views.py` + `gen_m6s_3d_geom.py`；3D 页面 `mvClampTarget` 的 `shZ` 同步 1290，同时改 3D 肩毂/连接座 z、颈/头/立柱坐标。完整落位/路由见 `zmax-tray-scene-simulation` 的 scene_marvin 节。
- **M6S 末端接触点对齐（否则光模块悬空飞起）**：旧场景的逻辑/光模块挂在旧臂 TCP 上，旧臂 TCP 是**法兰中心**，吸盘唇口在它下方 `oldArm.mouth`（R 单吸盘 -81.6mm、L 4 吸盘 -95.6mm）；M6S 的 `Link8` TCP 帧也不是接触点，`Arm_*9_Link.STL` 最低点在 TCP 帧下 **83.4mm**（由生成后的 matrices 变换 STL 顶点实测，不要用页面常量猜）。因此 M6S TCP 帧目标 = 旧 TCP + `oldArm.mouth` + 83.4（R ≈ +1.8mm、L ≈ -12.2mm）。不要加通用 `+tcp_up_mm`（如 +125）：会让 M6S 吸盘最低点比旧臂吸盘口高约 123mm，画面就是光模块被无形吸盘吸着悬空飞。`mvTargetLocal()` 应读 `oldArm.mouth` 求偏移，并区分左右臂。
- **末端对齐验证（数值取证）**：在 `window.__MARVIN_FOLLOW` 外套一层日志，每帧算 M6S 最低点世界坐标 `tip_local_mm + ROB.position - (0,0,83.4)` 与旧臂唇口 `oldArm.tcp + (0,0,oldArm.mouth)` 的三轴差 `d`；正常速度跑 `__runAltPiece('red')`，运动/持件全过程应接近 `d=0`（实测 0.0–1.4mm）。`__FAST_MOTION=true` 时是时间缩放导致的瞬态 IK 滞后（可到几十 mm），不能拿快进模式判定接触是否对齐；必须用正常速度或静态落点复核。

## 9. 改外形/高度后的联动与验证

- 改 `/space/marvinpro` 的高度/头宽/机身/相机/肩关节时同步四处：页面 `S` + Python `SPEC`（含 cameras/shoulder/fixed_posts）、`space_index_page.py` ITEMS 文案、`space_tray_scene_page.py` 的 `buildMarvinRobot()`（同一组坐标、窄身体和外露肩关节毂、相机 Group 旋转）、以及 `/space/tray/scene_marvin` 实测。改完在 `space_index_page.py` 里 grep 旧尺寸/旧措辞（`280|1425|1500|肩关节内嵌|窄头` 等）：ITEMS 正文常自己带一套旧参数，只替换一两个短语会漏掉「头部 280」「枢轴 z=1425」这类残留，必须整段重写为当前口径。
- 改 `/space/cart` 总高：同时改 `SPEC.H/HB`、JS `S` 的 query 默认值、标题/H2/header/footer/composite/ITEMS；侧视图视口必须把顶视相机立柱算进上边距（`Z1=S.camH+45`，用 `Y(0)` 定位顶板），否则 `相机柱 h328` 会被顶边裁掉。
- 服务模块在 `space_server.py` 里 `import` 即被缓存：改 `*_page.py` 后必须 `systemctl restart --no-block zmax-space-8888` 并确认 `is-active` + curl 200 才算生效；只改文件不重启页面不会变。
- 自检：`py_compile` 全部改动文件；抽 `<script[^>]*>`（scene 页只有一条 `<script>`，`page_bytes()` 返回 bytes 需 decode）；`node --check` 必须 `JS_OK`；`browser_navigate` + `browser_vision` 逐视图和特写看重叠/裁切；`scene_marvin` 检查 `window.__ERR===null`、`window.__MARVIN.{L,R}.parts.length===10`；**改肩高/臂位后必测 `__runAltPiece('red')` 与 `__runAltPiece('green')`**：返回 true 且两侧 `__T.trayOccupancy()` busy 0→2（验证抬高后 IK 仍可达），否则 IK 或夹紧基准没同步。**还要视觉/数值核对 M6S 末端接触点在搬运中始终贴着光模块**（见 §8 末端对齐验证），逻辑落盘成功不代表画面吸盘接触——旧臂/新臂 TCP 定义不同会让你看到模块悬空飞。
# 三视图页接入真实 URDF 网格手臂

适用：`/space/*` 三视图/轴测页里要求「手臂换成 <型号> 的 URDF」。不要继续用线段示意杆，拉真实 xacro + GLB 做 FK + 2D 轮廓投影。

## 1. 找真源（先查本地，再查 GitHub）

- 天机 Marvin 描述包：`https://github.com/fiveages-sim/robot-descriptions-tianji`，子包 `m6s_lite_ccs_description/`、`m6_ccs_description/`、`marvin_pro_description/`。先列树再只下需要的文件：
  ```python
  url='https://api.github.com/repos/fiveages-sim/robot-descriptions-tianji/git/trees/main?recursive=1'
  # 过滤 xacro/ + meshes/*.glb，再 raw.githubusercontent.com 下载
  ```
- 缓存目录放在数据盘（如 `zmax_data/urdf/<model>/`），不要把 10MB+ GLB 塞进 git 代码库；生成后的 2D 轮廓数据约 200KB 可入库。
- 读 `xacro/arm.xacro` + `xacro/robot.xacro` + 同级 `arm_mount.xacro`：所有 joint `origin xyz/rpy`、`axis`、`limit`、左右安装 `left_xyz/right_xyz` 与 `rpy`、visual `origin`/`scale` 都在这里。

## 2. 解析 GLB（无 trimesh 时手工读）

- GLB = 12 字节头 + JSON chunk + BIN chunk；按 accessor/bufferView 取 POSITION float32，按 primitive 的 `material` 取材质名（常见 `white`/`silver`/`black`）。
- **必须应用 node 的 `rotation` 四元数**（模型导出 Y-up/Z-up 校正）；否则轮廓整体转 90°。
- 再把顶点套 URDF visual transform：`visual origin rpy` × `visual scale` × `M_link`。
  - 注意 xacro 里右臂 `direction=-1` 常只体现在 visual：`link5` scale `(1,direction,1)`、`link7` scale `(1,1,direction)`、`link6` visual origin `rpy=(direction*PI/2,0,0)`；关节运动学不要跟着乱改。

## 3. FK 与姿态

- URDF rpy 用固定轴 `R = Rz(yaw) @ Ry(pitch) @ Rx(roll)`；关节旋转 `R_axis(axis, q)` 右乘在 joint origin 之后。
- 左右臂基座安装通常 `left rpy=(-PI/2,0,0), right rpy=(+PI/2,0,0)`，y 分别为 `+d/-d`（如 ±0.2146m）；肩距按 URDF 改机器人上装（如 ±214.6，而不是沿用旧示意值 ±250）。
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
- 更新 SPEC（肩距/臂展/URDF 来源/姿态）、H1/title、tag、ITEMS 文案与数据接口；不要只改图不改登记。

## 6. 验证（必跑）

1. `python3 -m py_compile tools/space_<page>_page.py tools/space_<page>_arm_geom.py tools/gen_<arm>_views.py`
2. 抽 `<script>` 到 `/tmp/x.js` → `node --check` 必须 `JS_OK`（HTML 内的巨型 JSON 也要一起过）。
3. `systemctl restart --no-block zmax-space-8888` → `is-active`。
4. `browser_navigate` 页面 + `browser_vision` 逐视图目检：主视两臂是否装肩、俯视左右标签是否对调、侧视是否单臂、轴测标注是否截断。
5. 检查 `/space/list.json` 首条 key 与页面 data 接口 200。

## 7. 三视图页加装头部相机/传感器（侧视/后视等）

- 相机几何统一进页面 `S`（外壳 x/y/z 范围、lens 中心/半径）并同步 SPEC 的 `cameras` 字段（face/count/范围/镜头半径）；四视图、H1/title、header tag、footer、ITEMS/data 接口一起改。
- 坐标口径：+X 前脸、+Y 左、-Y 右、-X 后。典型位置：头部左右侧视相机朝 ±Y（贴 head y=±200 向外伸到 ~236），后视相机朝 -X（贴 x=-120 向 -X 伸到 ~-176）；高 z≈1320 与顶视觉同层。
- 各视图画法：
  - 主视横向 `u=-Y`：侧视相机必须用 `h=-Y` 当屏幕横坐标，不能直接拿物理 y 调 `U()`；后视相机在头后可被遮挡，不要硬画成正面镜头，交给俯视/左视/轴测。
  - 俯视 `V(y)` 高 Y 在上：侧视相机在头两侧画外壳+向外镜筒；后视相机在头后缘画外壳+镜筒，标签放头左侧空白并避开 `底盘宽/轮距` 尺寸线。
  - 左视沿 -Y 看：近侧侧视相机正对镜头画圆（外圈 cyan），后视相机在头后画凸出镜筒；不要和「相机 1320」竖尺寸线抢位。
  - 轴测：后视相机 box 画在 head 之前才能从头后露出；侧视相机画在 head 之后（近侧 +Y 可见），另侧看不到不补。
- 外观可读性：相机外壳用深色 `--body`/`#070c11`（浅 shell 贴在白头上、小面板里几乎看不见）；镜头加 cyan 环/线；镜筒尺寸别太写实（建议外壳 ~80×56mm、镜头半径 ≥15mm，小面板里半径 clamp 到 2–3px）。
- 标注：轴测 `lead` 目标点 clamp 在面板内；俯视 FOV 标签放远角别压 `底盘宽` 竖线；标签名写「侧视相机 ×2」「后视相机」。
- 布局：header 变长会 wrap 成两行，而 `.wrap{height:calc(100vh - 52px)}` 按单行 header 算，会把底部挤出视口；加传感器后缩短 tag/H1 保持 header 单行。
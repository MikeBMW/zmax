---
name: space-blueprint-pages
description: Use when 在 8888 space 加/改设备三视图页面。
---

# 8888 space 图纸页工程

一个 stdlib HTTP 服务承载所有 `/space/*` 三视图页，每页一个页面模块，几何数值集中在 `SPEC`。

## 结构

- 入口: `tools/space_server.py` (路由 + `/space/<name>.json`) —— 原名 `space_tray_server.py`, 2026-12-08 老倪要求改名；旧名保留一个**兼容壳**
  (3 行, 转调 `space_server.main()`, 打 deprecated), 只为让尚未同步的 550C systemd 单元不断; 新版/新文档一律用新名。
- 页面: `tools/space_<name>_page.py`，导出 `SPEC`(dict) 与 `<NAME>_HTML`(r"""…""")
- 部署两端同代码，端口结构不同（别按一种机器踩另一种的坑）：
  - Windows: 裸进程 `python tools/space_server.py --port 8888` 直占 8888（重启脚本 `/tmp/start_space_tray.sh`）。
  - **550C: 8888 已被 nginx 控制台站占用**(`/etc/nginx/conf.d/zmax-console.conf`, root=`/home/intel/zmax_web/console`, 兜底 index.html), 本服务起在 **8817** + nginx `location ^~ /space/ { proxy_pass http://127.0.0.1:8817; proxy_set_header Host $http_host; }`，跑 systemd 单元 `zmax-space-8817`(WorkingDirectory=/home/intel/zmax_550c/tools, enabled)。工作文件在 `deploy/nginx/zmax-console-8888.conf` + `deploy/zmax-space-8817.service`。
- 🔴 判据是"不是首页兜底": 8888/space/ 与 `/` 字节数相同就说明 nginx 掉进 try_files /index.html —— space 服务没起、端口不对或缺 `/space/` 反代，逐个查 `ss -ltnp | grep 8817` → `nginx -t` → `curl 127.0.0.1:8817/space/`。
- 比 HTML 大小时只用**字节数**(`curl -w %{size_download}` / `wc -c`)；拿 python `len(open(...).read())` 比会差几百字节(中文 3 字节/字)，容易误判成"nginx 没吃改动"。
- 550C 落地全流程(单元/反代文件/injector/验收命令)见 `references/deploy-550c-8888.md`。

## 重启、改名与「改完没生效」排查

- **杀进程按端口找属主，不用 `pkill -f`**：
  `P=$(ss -ltnp | grep ':8888' | grep -oE 'pid=[0-9]+' | cut -d= -f2); [ -n "$P" ] && kill $P`。
  `pkill -f "tools/space_server.py --port 8888"` 会**把自己的 shell 一起打死** —— 你那条命令行里就含这串
  （实测 exit -15，同一条命令里后面的 curl/启动全没跑，看着像“服务起不来”）。
- **起新进程前先看端口属主是不是你**：用户/上一个会话可能已经自己起了一份，你的新实例只会
  `OSError: [Errno 98] Address already in use` 死在 `/tmp/*.log` 里，而 8888 仍由旧进程服务旧代码 ⇒
  “改完不生效”不是代码问题。查属主启动时刻：`ps -o lstart= -p <pid>`，比源码 mtime 早就说明是旧进程。
- **判据取“服务返回的内容”，不取文件 mtime/本地渲染**：`curl -s …/space/ | grep -oE 'tools/space_[a-z_]*\.py'`
  或直接比对页脚文本；改源码→没重启→页面还是旧文案，是最常见的假阴性。
- 改名要一次做全：`git mv` 新文件 + 旧名留转调兼容壳（未同步的 systemd/脚本不断） + 页面页脚/deploy 单元/nginx 注释/技能引用一起改；
  验收 `grep -rn <旧名> --include='*.py' --include='*.service' --include='*.conf'` 只剩“曾用名”说明那一处。
- `$host` 不含端口, 反代要用 `$http_host`, 否则页面里"复制全部链接"会掉端口。
- 现有页: tray / pan / gripper / eeprom / table / operator / rack / switch / bi / chamber / bipcb / arm / cart / coc
- 🔴 被问「我之前建的三视图哪去了」时先分三件，别先改代码：① `ls tools/space_*_page.py`（页面源一直在仓库里，15 个 = 14 页 + index）；
  ② `ss -ltnp \| grep ':8888\|:8817'`（本机可能压根没起服务——Windows/550C 才跑）；③ 确认用户点的是哪台（550C 的 8888 是 nginx + `/space/` 反代，本机 8888 空着）。
  实测三次都是“服务没起/看错机器”，页面一份没丢。

## 加一页的四步

1. 复制最近的 `tools/space_<name>_page.py` 作模板(同样的 CSS 变量、setup/arrow/dimH/dimV/publish/bind/composite)。
2. `SPEC` 写全尺寸与真源出处(注释里写清来自哪个接口/常量)。
3. 在 `space_server.py` 的 `if p == "/healthz":` 之前插三块: 页面路由、`/space/<name>.json`(带 `qs` 覆盖 float 参数)、异常兜底。
   - **路由是首个匹配生效**: 新加的路径一旦出现在更早的元组里就永远进不来。典型: tray 分支里含 `"/space"`, 于是新增的清单页 `/space` 一直被 tray 抢走 —— 加路由前先 `search_files '"/space"'` 扫一遍旧元组, 把冲突项从旧元组删掉再重启验证。
4. 重启 → `curl` 每页 200 → `browser_navigate` + `browser_vision` 逐张核对，不对就改再重启。

## 几何只取真源，不自造

- 左盘 30 模块: 8797 `/tray` 页 JS 常量 `MOD30={L:0.1497,W:0.02258,H:0.010,nRowY:3,nColX:10,gap:0.015}`
- 4#方盘: 同页 `CARRY.JOBS.box.pan={L:0.315,W:0.230,H:0.040,wall:0.005}`(内腔 305×220, 内底 4)
- 台面/桌子/底盘: `GET http://127.0.0.1:8797/api/place_cells` 的 `cells[]`，按 `kind` 取 `pos_mm/size_mm`(如 `cell.structure.table [600,1600,30] @z-15`，地面 `-750` ⇒ 台高 750)
- 槽位真值: 同接口 `slot` 类; 盘体 `tray` 类
- 客户未给的结构件(桌腿、横撑、挡边、脚轮)可以设计，但页面注记里必须写“这几项是补的”，别混进真源

## 右键复制图片(必做)

canvas 不能右键复制，必须叠一层真 `<img>`:

- HTML 每面板: `<canvas id="cX"></canvas><img id="iX" class="shot">`
- 画完 `publish(id)`: `im.src=cv.toDataURL('image/png'); im.style.display='block'; cv.style.visibility='hidden'`
- `setup(id)` **不能**用 canvas 自己的 `getBoundingClientRect()`：`publish()` 把它设成 `visibility:hidden` 后 rect 归零/停在旧值，之后的重绘按错尺寸画，面板里只剩一张指甲盖大的图。必须取宿主尺寸：`const host=cv.parentElement; w=host.clientWidth-2`，并同步 `cv.style.width/height`
- `bind(id,fn)` 把 ResizeObserver 观察**宿主面板**(`.p`)，不是 canvas；再配 rAF + `setTimeout(150/600)` 兜首帧空白
- 顶栏「📋 复制整图」: `composite()` 合四联 → `navigator.clipboard.write`，失败回退 `window.open` 弹图

## 排版坑(改版常踩)

- 面板矮: 先算 `s=min((w-padL-padR)/Wx,(h-padT-padB)/Hy)`；把伸出体外的部分(模块外露)也加进高度预算，否则出框
- 标注压图: 尺寸文字统一 `strokeText` 白描边 3.5px 再 `fillText`；`padB` ≥44，底部注记放 `h-8`，尺寸线在 `+24`~`+44`；底部要同时放**两层尺寸 + 注记**时 `padB` 给 76~100(第二条尺寸 +48~52、注记 `h-8`)，否则「外形宽」会压住注记/被面板裁掉
- 轴线颜色: 在黑色盘体上用白色，在白底/盘外用深色(`#0f172a`)——一套颜色共用会有一条看不见
- 俯视坐标: 原点在盘左下角外，X 右/Y 上，`O(0,0)` 右对齐放原点左侧，不压 X 箭头
- 宽扁件(1600×750 桌)用 2×2 够大，全宽单行反被高度压小；竖高件(1600 高机架/箱体)给一整列跨两行
- 4 面板别靠「2 列 + 跨行 span」：第 4 块会自动掉到第 3 行塌成一条，页面看着像坏了。显式写 `grid-template-columns:1fr .96fr .96fr`，跨行块写死 `grid-column:3;grid-row:span 2`
- 先分清「画错」还是「发布的是旧图」: `browser_console` 里用 `getImageData` 扫暗像素求包围盒，再对比 `canvas.width/height` 与 `img.naturalWidth`；canvas 对而 img 旧 ⇒ publish/重绘没跟上，手动 `drawX(); publish(id)` 即可验证。别拿着旧截图改代码
- canvas `arc()` 半径传负数抛 `IndexSizeError` 并**中断整个 draw**，页面表现成「只画了前几个元素就没了」。所有半径套 `Math.max(2,Math.abs(...))`；见半张图先看 `browser_console` 的 js_errors(消息可能为空)，再 `try{drawX()}catch(e){e.message}` 拿真因
- 竖排尺寸标注放形体**外侧**(如 `x-30`)；画在内腔左缘会压在保温层/箱体上
- 尺寸基准别混: 视图里 Z 有负值时(地面 z=−750、箱底 −680)不能沿用「yb=padT+…+bh 当底边」那套 —— 它把 z=0 摆在底部, 整个箱体画到画布外, 面板里只剩一条底边。写 `y0=padT+(h-padT-padB-bh)/2` 当 **z=0 线**, `Y(v)=y0−v*s`, 地面 `yb=Y(ground)`；只有 z 全为正的视图才用 yb=底边
- 长条内部标签(如「BI 机架 700×1600」)用 `translate+rotate(-90°)` 竖排在虚线框中心；放框下沿会撞到下面的尺寸线
- 轴测 `P=(x-y)cos30,(x+y)sin30-z`；伸出体外的件先计入包围盒再定比例

## 长高件(交换机 / 老化机架 / 老化箱)

- 交换机: 72×OSFP 排 18 列 × 4 行，`pitch=(W-6)/cols`、单口 23×13.6；PSU/风扇在后部，前面板金色模块+拉环表达「插满」，`?fill=0` 出空笼口对照。被问「能不能插满」时给口径: 72 口全插 800G = 57.6Tbps；标称的「144×800G」是每口 2×400G breakout，不是 144 个 800G 口；再提醒模块功耗(15–20W/颗 ⇒ 满配 1.1–1.4kW)
- 老化机架: 容量 = 层 × 排 × 每板模块(21×2×4=168)；层距 66、首层 160、板 300×200×1.6、立柱 40×40、底部风机墙 + 脚轮，每层左右各 1 块板、中间两根立柱分隔
- 老化箱: 内腔 = 机架三向加余量(宽每侧 150 风道、深 300 前门后走线、高 300 顶部回风)，保温 100，外形 = 内腔 + 2×保温(高只加一层，底为结构底)；**门净宽必须 > 机架宽**，图上才能「整架推入」
- 轴测里门窗要画在**朝向观察者**的那一面：投影 `P=(x-y)cos30,(x+y)sin30-z` 下是 `y=D` 面，画在 `y=0` 会被背面挡住看不见
- PCB 载板(单独一页时): 板 300×200×1.6 + 每板 4 Cage(模块 107.5×22.58×13, 前缘外露 40)；主视 = 2 列 × 21 层、每层 4 个模块端面，板号 B1~B21/B22~B42 各画在**本列外侧**(画在内侧会挤进列间缝)；俯视只画单层两列并注明「21 层重合」；左视 21 层剖面(板厚/模块高按 ≥3px 视觉加粗，否则缩到看不清)
- 同一族页(机架/箱/载板)的方位必须一致：俯视统一 **前(门)侧在下**，用 `Yd=v=>y+(Dtot-v)*s` 把 v=0 映射到底部；换页时方向反过来，老倪会立刻看出来
- 用户口述数量与算式不符(如「42 块 × 4」说成 128)时，按算式(168)画并当场一行指出差异，别默默按口述画

## 载具/料笼类(coc, 层叠裸板)

- 口径: 外形 = 内腔 + 2×壁; 内腔高 = 层数 × 层距(「每层 1cm」= 层距 10); 位节距 = (内腔长 − 2×边距)/位数 —— 位节距比板宽多出来的空隙要标在图注里(`位节距 66 (板60+空6)`)，否则看图的人算不平
- 裸板只贴 COC + DSP: COC(4×4) 贴**前缘中线**(光耦合面朝外，决定上下料方向)、DSP(12×12) 在后部；主视画板端面 + 前缘金点，左视画板剖面 1.0 + 托条 2 + COC 凸起，俯视画整块板 + 放大图
- 金属框要「看得出笼里有板」: 板面/角柱用金属灰(`#c3ccd6` 面、`#5b6673` 边)，内腔填深色(`#20262e`)，板墨绿 `#1f4d3d` + COC 金 `#c8a44a` + DSP 近黑 `#1b1f26`；全浅色会糊成一块钣金
- 结构件齐套: 侧板 + 角柱 + 每层托条 + 顶部提手 + 底部定位销 + 侧面铭牌(如 COC-40)，四视图各画一部分，别只画个盒子
- 俯视 5:1 宽扁件(280×54)是**宽度先满**: 面板再高也放不大。单板放大图放板组**正下方居中**(`by2=y+bd+92`)，别塞右侧 —— padR 已被尺寸标注吃掉，塞右侧必被面板裁掉
- 横带要分段占位: 板组 → `长` 尺寸(+28) → `位节距`(+56) → 单板放大(+92) → 注记 `h-8`；三样挤在 +28~+56 这一段就会字压字
- 底部注记按面板宽截断: 窄面板(≤420px)控制在 ~40 字以内，超了右侧直接看不见(`俯视 · 4 位/层 · COC 前缘朝外 · 单板 60×40` 这种长度合适)

## 人体简笔画(space/operator)

- 硬指标: 头高=1/8 身; 腿根(不是髋顶)≈0.475H; 膝 0.285H; 肩 0.83H; 肩宽≈0.23H
- 把髋顶当腿根会出现 55% 长腿、一眼假 — 老倪为此返工过
- 四肢用锥形多边形(大腿粗膝收踝细)，两腿间留 ≥50mm 缝，否则正面糊成一坨
- 三视图取 主视/侧视/背视; 人的俯视只有头顶圆，主动说明理由

## 机器人单臂页(活姿态, space/arm)

- 外形与姿势都从 8797 取，不自造: `GET /api/urdf`(7 条 link 点云 + 9 关节链) + `GET /api/tcp`(joints[6] rad、x/y/z、quat)；正运动学用与 `tools/web/tcp-ar.html` 同源的 `urdfFK`(parent · trans·rpy · axisRot)，不要另写一套
- **`/api/tcp` 的 x/y/z 单位是米**(实测 0.663906)，不是 mm。再除 1000 会把 TCP 画到原点附近、红点离臂老远，看着像姿势解错了。验证口径: 用 q 做 FK 算 tool1 与遥测比，3mm 内即一致
- URDF 点云只到 link6 法兰，`tool0→tool1`(约 260mm) 没有几何 ⇒ 法兰到 TCP 画红虚线并标「法兰」，否则末端悬空、像画漏了
- 浏览器跨域走 8888 服务端代理: `/space/arm/urdf.json`(60s 缓存) + `/space/arm/pose.json`(实时)；页面 4s 轮询 + 「🔄 重新取姿态」，真机动图跟着动
- 三视图定义: 主视 X–Z(沿 −Y 看)、俯视 X–Y(Z 向下)、左视 Y–Z(沿 +X 看)；每条 link 的点云投影后取 2D 凸包(单调链)填充，轴测用同一套凸包，别用大圆点堆(糊成一团)
- 俯视把底盘 600×800 虚线框纳入取景范围，轴测也画底盘，否则整条臂看着悬空

细节(接口字段、FK/凸包代码、校验数字)见 `references/live-robot-view.md`。

## 移动底盘/箱体(cart, 带轮)

- 真源: `tools/web/tcp-ar.html` 的 `var CHS={L:0.600,W:0.800,H:0.750,HB:0.680,cy:0.25,wr:0.075}` ⇒ 600(X) × 800(Y) × 本体 680、总高 750、轮 φ150×4；顶板 = 两臂安装面 = base z=0，地面 z=−750
- 顶板附件也当真源取: 两臂座 φ120 落在 y=0 与 y=+500(两臂原心)，顶视相机柱 φ140 × h328 立在 y=+250(两臂中线上)
- CHS 自身不自洽: H=750 而 HB+wr=680+75=755。按 **H=750 落地**画(箱底 −680、轮心 −675、轮顶 −600 与箱底重叠 80 当轮罩)，并在页面注记里写清这 5mm 口径差 + 「要按 755 就把 HB 改 675」；别偷偷改其中任何一个数
- 轮子画在箱体**之后**，并补一条 `arc(cx,cy,r*1.12,π,0)` 轮罩弧；先画轮会被箱体整片盖住，看着像没有轮子
- 前脸 HMI/急停/格栅必须夹在箱体内: 右缘 `X(L/2)-hw-10`、竖向 `Y(-HB*0.52)-hh/2`，否则从顶边/右边戳出去
- 俯视 600×800 是竖长的: 让俯视**跨两行**占满一列(主视跨两行 | 俯视跨两行 | 左视+轴测叠放)；挤在半高面板里会被高度压成一枚图章
- 同一场景里另有机器人/桌子时，方向口径对齐: 前脸(+X)在俯视里放上边，`Y=v=>y+(Y1-v)*s` 让 y 向上

## 清单页(索引 `/space`, 汇总所有三视图)

- 单一真源: `tools/space_index_page.py` 的 `ITEMS = [(key, 名称, 关键尺寸, 几何结构, 建立时间), …]`；页面表格与 `/space/list.json` 同源生成，**新增页必须同时往 ITEMS 加一行**（五元组, 末项写建立时间），否则清单里查不到
- 路由: `("/", "/index.html", "/space", "/space/", "/space/index.html", "/space/list")` → `html(base)`（`base` 由服务端按请求 `Host` 头传入，页面内链接一律用相对路径 `/space/xx`，反代/换端口都不漂）；`("/space/list.json", "/space/api/list")` → `{"ok":true,"n":…,"items":[{key,name,size,structure,created,src,page,json}]}`（`src` 是 `structure` 的旧别名，改名时保留一版防旧调用炸）
- 表列固定: # / 名称(链接) / 关键尺寸(mm) / **几何结构** / **建立时间** / 三视图↗ + JSON 两个小按钮。
- 列名不写「几何真源」：要写「几何结构」，值陈述**形状/构成 + 数据来源**（如「盒体 545×380×10 · 3排×10槽 · 槽36×42 · 节距49/124 (取8797场景MOD30)」）；
  「建立时间」取文件创建时间 (`stat -c %w`)，加行时一并补; 每行时间不靠 git 首次提交日（批量入库会把日期摄成同一天）。
- 🔴 **页面/描述里不写人名**：注释也改成「原始需求 (日期)」「规格来源」「坐标约定」这种陈述；验收时 `curl …/space/ | grep -c <人名>` 要为 0。；尺寸列用 `ui-monospace` 对齐，按钮纯文本不加图标堆砌
- 「📋 复制全部链接」: 先 `navigator.clipboard.writeText(LINKS)`；被拒(`NotAllowedError`, 无手势/嵌入浏览器/headless 常见)时**不要 `window.prompt` 弹模态**，改成页面底部深色浮层里的只读 `<textarea>`(预设 `LINKS` + `focus()+select()`，提示 Ctrl+C / 右键复制，带「关闭」)—— 老倪要能一次拿走全部链接且不被弹窗打断
- 验证按钮别只看标题文字: 文案会 2~3s 后还原，晚一步读就是原样。直接驱动 DOM 断言 —— `showBox(); getComputedStyle(box).display==='block' && textarea.value.split('\n').length===ITEMS.length`（页面里别写死条数：曾长期写"13 条"而清单已 14 项），顺带 `navigator.clipboard.writeText('probe')` 探一次是否 NotAllowedError

## 交付前自查(每页都要过)

1. `browser_vision` 逐张看四个面板，只问三件事：有没有被面板裁掉、有没有字压字、图上数字与 `SPEC` 是否一致。数字对不上(改完 SPEC 忘改标签)是最常见的“看着对但错”
2. `curl /space/<p>` 与 `/space/<p>.json` 都 200；新页还要 `curl /space/list.json` 看 `n` 加一了
3. 窄/矮面板的注记先按面板宽减字数，不要靠眼估计

## 交付回复格式(老倪固定要的)

每个页面交付时按这个顺序，不写过程流水帐：

1. 一行状态 + pid，然后是代码块三行路径：`页面 http://127.0.0.1:8888/space/<p>` / `参数 …/<p>.json` / `代码 tools/space_<p>_page.py + 路由`
2. 尺寸表(项 → 取值 → 真源/备注)，用户给的规格原样保留，自己补的单独标出
3. “四个视图”逐条一句话说这张图画了什么、标了什么尺寸
4. 末尾给 2~3 行 `?key=val` 参数示例，让他现场改尺寸不用找你
5. 有口径矛盾(数量不符、尺寸不自洽)当场一行说清楚怎么取舍，不要在正文里藏

## URL 参数

所有 SPEC 数值都能被 query 覆盖(float 解析失败用默认)，现场改尺寸不用改代码; JSON 在 `/space/<name>.json`。

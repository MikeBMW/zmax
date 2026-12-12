---
name: space-blueprint-pages
description: Use when 在 8888 space 加/改三视图页、拼工位场景页，或给这些页加导出/节拍统计/甘特交付件。
---

# 8888 space 图纸页工程

## When to Use

- 新建/修改 `/space/*` 三视图页、体素页、特征图页、权重页。
- 拼工位全景场景页(`/space/tray/scene` 这类)，或在里面加动作规划、播放、搬运仿真。
- 给 space 页加「导出 Excel / PDF / CSV」按钮、节拍与 UPH 统计、甘特图。
- 页面看着不对(黑屏 / 缺件 / 清单少一行)时定位是代码、派缓存还是服务没起。

一个 stdlib HTTP 服务承载所有 `/space/*` 三视图页，每页一个页面模块，几何数值集中在 `SPEC`。

## 结构

- 入口: `tools/space_server.py` (路由 + `/space/<name>.json`) —— 原名 `space_tray_server.py`, 2026-12-08 老倪要求改名；旧名保留一个**兼容壳**
  (3 行, 转调 `space_server.main()`, 打 deprecated), 只为让尚未同步的 550C systemd 单元不断; 新版/新文档一律用新名。
- 页面: `tools/space_<name>_page.py`，导出 `SPEC`(dict) 与 `<NAME>_HTML`(r"""…""")
- 部署两端同代码，端口结构不同（别按一种机器踩另一种的坑）：
  - Windows: 裸进程 `python tools/space_server.py --port 8888` 直占 8888（重启脚本 `/tmp/start_space_tray.sh`）。
  - **550C: 8888 已被 nginx 控制台站占用**(`/etc/nginx/conf.d/zmax-console.conf`, root=`/home/intel/zmax_web/console`, 兜底 index.html), 本服务起在 **8817** + nginx `location ^~ /space/ { proxy_pass http://127.0.0.1:8817; proxy_set_header Host $http_host; }`，跑 systemd 单元 `zmax-space-8817`(WorkingDirectory=/home/intel/zmax_550c/tools, enabled)。工作文件在 `deploy/nginx/zmax-console-8888.conf` + `deploy/zmax-space-8817.service`。
  - **本机 (ubuntu / 4060): 8888 直接由 `zmax-space-8888.service` 承载**(`python3 tools/space_server.py`, 无 nginx)。
    改完 `sudo systemctl restart zmax-space-8888.service` → `sleep 2` → `systemctl is-active` + curl 现内容;
    同一台机器上别按 550C 的 8817/nginx 口径去找服务。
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
- 现有页: tray / pan / gripper / eeprom / table / operator / rack / switch / bi / chamber / bipcb / arm / cart / coc / topcam(顶视相机 Ø140 h328) / ee(吸盘末端执行器 Festo OVEH+VAS-15) / mod(光模块 绿拉环 MOD30) / tensor(三维体素)

### 扁长条件(≥5:1, 如 149.7×22.58×10 光模块) 的版面

- **主视横跨整宽, 其余三格排第二行**: `grid-template-columns:1fr 1fr 1fr` + `grid-template-rows:1.25fr 1fr`, 主视格写 `grid-column:1/span 3`。塞进高瘦格(415×500)时 13.2 的高只剩 26px, 等于没画。
- **分段尺寸只在一张图上标**: 150:13 的件在俯视里再标一遍 77.8/29.9/41.9 必然字压字 —— 主视标分段 + 总长, 俯视只标总长/宽/孔, 段名写进色带内(短词, 不带数字)。
- 🔴 **俯视「下方」的尺寸取 `A(0,-W/2)[1]+Δ`, 不是 `A(0,+W/2)`**: `mkFit` 里 `v=oy-q[1]*s`, 局部 +Y 在屏幕上是**向上** ⇒ 拿 +W/2 当底边会把总长尺寸画进零件里(看着像字压在色带上)。孔这类靠上的尺寸同理取 `A(0,+W/2)[1]-Δ`。

### 竖高件(立柱/相机/丝杆这类细长物体) 的版面与画法

- 版面按**形状分列**, 不按习惯排: 两张大画(主视/左视, 都是细长)各跨两行占第 1/2 列, 俯视 + 轴测(都是紧凑方形)叠在第 3 列。挤成 2×2 会让 328 高的立柱掉进半高格只剩几十像素。
- 细长件**别把视锥/覆盖区放进 fit 包围盒**: 87°×58° 俯角 35° 打到台面, 近边 x≈182 mm、宽度 623 mm、远边 x≈3224 mm —— 一进 fit, 立柱就被压成图章。做法: fit 只用物体点云, 近边覆盖线画成一条**越出面板**的虚线 + `覆盖 → x≈3224` 箭头 + 数字写进注记。
- 世界→屏幕统一 `y = oy - v*s`(v 向上) 时, 轴测的 v 必须是 `z - (x+y)sin30`; 照抄 `(x+y)sin30 - z` 会把整机画成**倒立**(相机掉到地面、法兰跑到顶部), 且没有任何报错。
- 轴测圆柱用「上下两圈投影点的凸包」填充 + 顶部椭圆, 不要用两块平面近似 —— 两块面会画成帐篷形(中间起脊), 一眼不像圆柱。圆台(吸盘/锥体/法兰收口)同法, 只是上下两圈半径不同(`cylIso(F,cx,cy,r0,r1,z0,z1)`); 轴测里把 ⌀63 圆盘画成方形盒面, 一眼就是假件。
- `g.arc(cx,cy,r,a1,0)` 当 a1 为负(=轴朝下)时会**顺时针绕近一整圈**画成一个环; 要画小角度弧写 `arc(r, Math.min(a,b), Math.max(a,b))`。
- 窄面板(≤420 px)注记每行 ≤34 字, 标注引线一律引到面板**外侧空白**(镜头面说明引到右侧两行: `左IR · RGB · 右IR` / `红点 = 红外投射器`), 否则必压标题或被右缘裁掉。
- 🔴 被问「我之前建的三视图哪去了」时先分三件，别先改代码：① `ls tools/space_*_page.py`（页面源一直在仓库里; 页数以 `ITEMS` 条数为准, 不要写死——同一个 page 模块可能供多条别名路由）；
  ② `ss -ltnp \| grep ':8888\|:8817'`（本机可能压根没起服务——Windows/550C 才跑）；③ 确认用户点的是哪台（550C 的 8888 是 nginx + `/space/` 反代；本机(ubuntu/4060) 的 8888 由 `zmax-space-8888.service` 直接跑 `python3 tools/space_server.py`，没有 nginx 那层）。
  实测三次都是“服务没起/看错机器”，页面一份没丢。
- 🔴 **同名 tray 页跨端口，按「画面里有什么」认人再答**：8888 `/space/tray` = 单只左盘三视图；8888 `/space/tray/scene` = 全景仿真(桌 1600 + 双单臂 + 852 步)；8797 `/tray` = AR3D 摆盘场景(宽桌 + 左右双臂 + 执行轨迹/单步/UPH 按钮，顶部横幅带跟随状态与真值帧龄)。老倪说「两个机器人的宽桌子 tray 场景」指的就是 8797 `/tray`——按名字命中的第一个页就报，会被一句「不是那个」打回。答之前先按他描述的物件(有没有机器人/桌子/几块盘)对一遍页面内容。
  该页顶部横幅带「跟随真机 / TCP / 真值帧龄」: 报页面状态时连帧龄一起报(帧龄上万秒 = pose-relay 断供, 画面只是缓存末帧), 别把缓存画面当实时。

## 加一页的四步

1. 复制最近的 `tools/space_<name>_page.py` 作模板(同样的 CSS 变量、setup/arrow/dimH/dimV/publish/bind/composite)。
2. `SPEC` 写全尺寸与真源出处(注释里写清来自哪个接口/常量)。
3. 在 `space_server.py` 的 `if p == "/healthz":` 之前插三块: 页面路由、`/space/<name>.json`(带 `qs` 覆盖 float 参数)、异常兜底。
   - **路由是首个匹配生效**: 新加的路径一旦出现在更早的元组里就永远进不来。典型: tray 分支里含 `"/space"`, 于是新增的清单页 `/space` 一直被 tray 抢走 —— 加路由前先 `search_files '"/space"'` 扫一遍旧元组, 把冲突项从旧元组删掉再重启验证。
4. 重启 → `curl` 每页 200 → `browser_navigate` + `browser_vision` 逐张核对，不对就改再重启。

## 几何只取真源，不自造

- 左盘 30 模块: 8797 `/tray` 页 JS 常量 `MOD30={L:0.1497,W:0.02258,H:0.010,nRowY:3,nColX:10,gap:0.015}`；外形分段取同处 `fMetal:.52 / fPlast:.72` ⇒ 金属 77.8 / 塑料尾 29.9 / 绿拉环 41.9，`ring_h 13.2`(顶面高出本体 3.2)，拉环孔取 `drawModOne` 的 ix/iy 口径 = 长 32.9 × 宽 10.8 (沿长边居中、两端各留 4.5)。单独出页 = `/space/mod`。
- 4#方盘: 同页 `CARRY.JOBS.box.pan={L:0.315,W:0.230,H:0.040,wall:0.005}`(内腔 305×220, 内底 4)
- 台面/桌子/底盘: `GET http://127.0.0.1:8797/api/place_cells` 的 `cells[]`，按 `kind` 取 `pos_mm/size_mm`(如 `cell.structure.table [600,1600,30] @z-15`，地面 `-750` ⇒ 台高 750)
- 槽位真值: 同接口 `slot` 类; 盘体 `tray` 类
- 客户未给的结构件(桌腿、横撑、挡边、脚轮)可以设计，但页面注记里必须写“这几项是补的”，别混进真源
- **外购件(末端执行器/相机/气缸)必须有厂商真源, 且把「标准硬约束」与「典型值」分开写**: 协作臂末端接口 `ISO 9409-1-50-4-M6`(PCD50 · 4×M6)是硬约束, 法兰外形 ⌀63×12 只是典型值 —— 注记里逐条标明, 别让读者以为 ⌀63 也是标准值。样本给 `B1/B2/H1` 这类字段就照抄字段名算, 便于回溯; 只写“约 100mm”等于自造。样本表抽取错位时用**互印证**: 若 B2 恰好等于已知的标准 PCD(50), 说明这一列读对了。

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
- 🔴 **CSS 变量取色器只接受「变量名」, 不能二次解析**: 写 `const C=n=>cs.getPropertyValue(n).trim()` 之后, 把 `C('--body')` 的**结果**再传进 `poly(..., C(col))`, 第二次 `getPropertyValue('#2a333f')` 返回空串 ⇒ `fillStyle` 保持上一笔, 整张图变成白底黑轮廓/黑块(看着像“没上色”“主题坏了”), 而 `node --check` 一切正常。约定: 调用处传名字(`rect(...,'--body')`), 函数体内只解析一次; 裸字面色(`'#0f151b'`)直接传给 `poly` 的 fill 位, 别裹 `C()`。排查法: `browser_console` 在几个 z 高度上 `getImageData` 采色, 颜色不在 CSS 变量表里就是这条。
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
- 🔴 **`/api/tcp` 的 `joints` 可能为 `null`**(桥断时只剩 x/y/z/quat + `stale:true`)：页面 JS 用 `joints[qi] ?? 0` 会画出全零姿态。要真实关节角取 `zmax_data/ss_live/ar_mj_q.json`(R/L, 度→rad)，并在页顶标数据龄。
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

- 🔴 **页面在役但清单缺行 = 用户会说「我之前做的哪去了」**: 对账不要只看 `ls tools/space_*_page.py`, 因为同前缀的别名页共用一条路由(如 `tensor_page.py` 同时供 `/space/tensor/` 和 `/space/tensor/RGB`)。真源是 `space_server.py` 里的路由元组: 抽所有 `"/space/..."` 字面量 → 归一化(去尾斜杠/小写) → 与 `ITEMS` 的 key 取差集, 差集就是漏登记的页; 逐个 `curl -o /dev/null -w '%{http_code}'` 确认 200 再补行。补行时「几何结构」列要写数据真源(JSON 文件名/ckpt/前向方式), 页面内合成的要在列里写明「页面内合成, 只示结构」, 别把合成当实测。
- 单一真源: `tools/space_index_page.py` 的 `ITEMS = [(key, 名称, 关键尺寸, 几何结构, 建立时间), …]`；页面表格与 `/space/list.json` 同源生成，**新增页必须同时往 ITEMS 加一行**（五元组, 末项写建立时间），否则清单里查不到。key 可以带斜杠(`"tensor/YOLO"` ⇒ 清单链接 `/space/tensor/YOLO`)，新页挂在同一前缀下时用它，别为了一行清单另开命名空间
- 路由: `("/", "/index.html", "/space", "/space/", "/space/index.html", "/space/list")` → `html(base)`（`base` 由服务端按请求 `Host` 头传入，页面内链接一律用相对路径 `/space/xx`，反代/换端口都不漂）；`("/space/list.json", "/space/api/list")` → `{"ok":true,"n":…,"items":[{key,name,size,structure,created,src,page,json}]}`（`src` 是 `structure` 的旧别名，改名时保留一版防旧调用炸）
- 表列固定: # / 名称(链接) / 关键尺寸(mm) / **几何结构** / **建立时间** / 三视图↗ + JSON 两个小按钮。
- 列名不写「几何真源」：要写「几何结构」，值陈述**形状/构成 + 数据来源**（如「盒体 545×380×10 · 3排×10槽 · 槽36×42 · 节距49/124 (取8797场景MOD30)」）；
  「建立时间」取文件创建时间 (`stat -c %w`)，加行时一并补; 每行时间不靠 git 首次提交日（批量入库会把日期摄成同一天）。
- 🔴 **页面/描述里不写人名**：注释也改成「原始需求 (日期)」「规格来源」「坐标约定」这种陈述；验收时 `curl …/space/ | grep -c <人名>` 要为 0。；尺寸列用 `ui-monospace` 对齐，按钮纯文本不加图标堆砌
- 「📋 复制全部链接」: 先 `navigator.clipboard.writeText(LINKS)`；被拒(`NotAllowedError`, 无手势/嵌入浏览器/headless 常见)时**不要 `window.prompt` 弹模态**，改成页面底部深色浮层里的只读 `<textarea>`(预设 `LINKS` + `focus()+select()`，提示 Ctrl+C / 右键复制，带「关闭」)—— 老倪要能一次拿走全部链接且不被弹窗打断
- 验证按钮别只看标题文字: 文案会 2~3s 后还原，晚一步读就是原样。直接驱动 DOM 断言 —— `showBox(); getComputedStyle(box).display==='block' && textarea.value.split('\n').length===ITEMS.length`（页面里别写死条数：曾长期写"13 条"而清单已 14 项），顺带 `navigator.clipboard.writeText('probe')` 探一次是否 NotAllowedError

## three.js 页 (三维/体素视图, 如 /space/tensor)

二维 canvas 那套(SPEC / publish / composite)不适用 3D。three.js 页只做四件事: 单份库、实例化网格、双视口、可程序化自查。

- **库只放一份**: `tools/three.module.js` (r160), 路由单独发 `text/javascript` —— 不要每页 vendor 一份, 也不要取 CDN(工位机常断网)。
- 🔴 **页面 URL 带不带尾斜杠决定相对 import 能不能活**: `import './three.module.js'` 在 `/space/tensor`(无斜杠)下解析成 `/space/three.module.js` → 404, 而 `curl` 直打带斜杠的路径是 200 ⇒ 表现成"服务端明明有、浏览器就是黑屏"。做法: 页面 head 里写 **`<base href="/space/tensor/">`** 固定资源基址, 任意路径出页面都能找到 `three.module.js`; 无斜杠的页面路径 301 到 `/space/<p>/` 也可以, 但**用户点名的别名路径(如 `/space/tensor/RGB`)必须原地 200** —— 301 会改地址栏, 他会当场说"在这个路径", 然后用 `<base>` 而非绝对路径解决资源解析。判无斜杠要用单列分支 `u.path == "/space/tensor"`(因为 `p` 已 rstrip 过)。别在页面里写死绝对路径(Windows/550C 部署基址不同)。
- **每个数值一个方块**用 `InstancedMesh` + `BoxGeometry`: 单帧 RGB 224×224×3 = 150,528 块、**INTACT 输入 3 帧 RGB = 224×224×9 = 451,584 块**, 都还是一 次 draw call; 位置一次性 `setMatrixAt`, 颜色 `setColorAt`(逐通道基色 × 数值, 零值给暗色保留体素感), 切数据只更 `instanceColor.needsUpdate`。实例按 `LAY=T*C` 编排: 层号 `i = idx % LAY`(帧号 `⌊i/C⌋`、通道 `i%C`), `(idx-i)/LAY` 再拆 x/y。
- 🔴 **层按 1mm 紧贴堆叠, 默认不许拉开**: `layerZ=1`、方块边长略小于节距(共面会闪), 结构就是 224×224×LAY 的实板(单帧 RGB 是 3 层, INTACT 输入是 9 层)。
- 🔴 **层数只认代码里的 `[T,C,H,W]`, 不认口述**: `contracts.py` 写 `pixels: [T,C,H,W]` + `HISTORY_SIZE=3`, v6 `train_config.yaml` 也是 `history_size: 3` ⇒ 9 个 224×224 平面。被说成 224×224×6(只有 2 帧才成立)时当场给依据纠正并按 9 层画, 层序 帧0RGB 在下 → 帧2RGB 在上, 悬停要标 `帧N`; 顺手把标题/形状栏改成 `[3,3,224,224]`。但 🔴 **缝必须 ≥1 设备像素**: 224 列挤在半屏(约 640 CSS px)时 4% 缝只有 0.03px, 落在亚像素上 ⇒ 有的列取到缝有的没取到, 肉眼就是"中间的线不均匀"的摩尔纹; 实测正解 = 固定 `setPixelRatio(2)`(每列 ~5.7px) + 缝 18%(边长 0.82)。默认 `layerZ=60` 把三层分成三块板, 老倪会判"你怎么做三个平面了"要返工。要看厚度用「厚向视觉 ×N」滑杆(默认 1, 1..40)并在 meta 标注, 不许把夸张当默认。
- **页面上孤立的小方块就是数据本身, 不是 UI 装饰**: 合成观测只有白块/绿目标非零, 中间那块亮方块 = 数值 1 的区域。他说"中间的小方块删掉"时不要删几何 —— 换成满量程数据(整板每个体素都有值)并说明那是数据。
- **控件只留他点名的那几个**: 厚向 / 阈值 / 自动旋转 / 重置视角 / 导出 PNG。"帧 1/3"、"数据源: 渐变"这类解释性切换他会直接问"啥意思?删掉" ⇒ 数据固定一张, 不放多档下拉, 顶部 meta 也不写数据源名和帧号。
- 🔴 **`renderer.domElement` 必须自己插进 DOM**: HTML 里摆着 `<canvas>` 不代表 three 往它上面画 —— three 会另建一块 canvas, 不 append 就是"布局正常、视图全黑、console 零报错"。挂到容器上(`position:absolute; inset:0`), CSS 给尺寸 + dpr, `setSize(w,h,false)`。
- 🔴 **`OrthographicCamera(left,right,top,bottom,near,far)` 少传一个参数会静默黑屏**: 漏 `bottom` 时 6 个值整体前移 ⇒ `near=8000 / far=2000`, 近裁面反而在远裁面外, 什么都不画且**没有任何 JS 报错**。正交相机统一 `near=0.1, far=5000`(不用负 near)。判据: `browser_console` 读 `cam.near/cam.far` + `renderer.info.render.calls`。
- **四格布局 = 工程三视图 + 轴视图**(他说"变成三视图, 和轴视图"时就是这个形态): 2×2, 左上主视图(正视 +Z)、右上左视图(侧视 −X)、左下俯视图(俯视 +Y + `up=(0,0,-1)`)、右下轴视图(等轴测, **唯一**可拖动旋转的格)。四台正交相机 + 一个 InstancedMesh + 四次 `render`; 判格 `cellOf = (x<w/2?0:1) + (y<h/2?0:2)`, 滚轮按格改各自的 zoom。
- 🔴 **每格独立 fit 策略, 别一套 aspect 打天下**: 半屏格在宽屏上 aspect≈2.6, 按宽度适配时 224×224 的方形主视图会被上下裁掉只剩中间几十行 —— 而细条视图按高度适配只剩 2px。定式: 方形视图(主/轴)按**高度**适配 `hh=half, hw=half*aspect`; 224×3 细条视图(左/俯)按**宽度**适配 `hw=half, hh=half/aspect`。
- **白底是当前交付口径**: 他一句"白色背景"就要整页转浅色 —— `--bg:#fff; --dim:#57606a; --line:#d8dee4`、`setClearColor(0xffffff)`、18% 缝透出白底成网格、零值暗色系数抬到 0.10(0.045 在白底上像黑点)。改主题要连按钮/标签底(`rgba(255,255,255,.88)`)/accent 一起改, 别只换背景。
- 🔴 **模块 import 说明符必须带 `./`**: 写 `import ... from 'three.module.js'` 是 bare specifier, 浏览器直接拒绝解析 —— 页面全空、console 只有一条**消息为空**的 exception、`performance.getEntriesByType('resource')` 里连 three.module.js 都没发出请求。判据就是这个资源列表为空; 修法 `'./three.module.js'`(配合 `<base href="/space/<p>/">`)或绝对 `/space/<p>/three.module.js`, 不要写裸文件名。
- 🔴 **多视口(2 格或 2×2 四格)用一块 canvas + `setScissorTest(true)`** 两段 `setViewport/setScissor`, 单位是 **CSS 像素**(three 内部乘 pixelRatio)。用 `dom.width/2`(设备像素)在 dpr=1 时看着正常, 一旦 `setPixelRatio(2)` 左视图就吃满整块画布、右视图整片消失且**零报错** —— "右视图黑屏"先查这个。一律 `dom.clientWidth/clientHeight` 算; `camera.lookAt` 后不用手动 `updateMatrixWorld`, `render()` 会做。
- **软件渲染要降采样并写在页面上**: 从 `WEBGL_debug_renderer_info` 取 `UNMASKED_RENDERER_WEBGL`, 命中 `SwiftShader`/`llvmpipe` 时每 N 个体素取 1 个并放大方块, 顶部标 `采样 1/N(…×…×3, N 块)`; 真 GPU 走全采样。不许静默降级 —— 否则他看到的"每个数字一个方块"是假精度。
- 取值交互: `raycaster` 打 InstancedMesh 得 `instanceId`, 按 `LAY` 反算(3 层时 `c=id%3`、`x=⌊(id/3)%W⌋`、`y=⌊id/(3W)⌋`, 遍历顺序 y→x→c), 悬停显示 `x/y/RGB=…`(多层再加帧号) —— 这是"能读每个 tensor 数字"的党现方式, 不做就只是画了个色块。
- **同一前缀可挂多页**: `/space/tensor`、`/space/tensor/RGB`、`/space/tensor/action` 共用一份 `<base href="/space/tensor/">` 和同一条 `three.module.js` 路由; 每个别名各写一条**独立单列分支**(`u.path.rstrip("/").lower() in (...)`), 不能靠前缀通吃; 别名原地 200, 不许 301 —— 他会停在那个路径上继续提需求。
- 🔴 **新页挂到用户点名那页的同一前缀下, 不要自创命名空间**: 他说"照这个(/space/tensor/RGB)做"就是这个前缀, 你另起 `/space/yolo/...` 会被一句"你建哪里去了"打回。建页同时用带斜杠的 key 往 `ITEMS` 登记(`"tensor/YOLO"` ⇒ 链接 `/space/tensor/YOLO`), 清单里立刻查得到。
- **小张量(action chunk)别堆板, 让 z = 数值**: action [5,10] 只有 50 个值, 仍是一值一 1mm 方块, 但位置取 `z = v * 缩放`(厚向滑杆默认 8, meta 写"数值即 z, 单位 mm"); 正红负蓝零灰用 `setHSL(v>0?0:0.60, 0.78, 0.34+0.30*|v|/max)`, 低饱和的灰调会被认成"颜色没区分"。主视只看 步×维 网格, 起伏只有左视/俯视/轴视才看得出。
- **张量太小必配可复制数值表**: 50 个数在三维里读不出具体值 —— 底部固定一块 `<table>`(步 × 维, 负蓝正红, `ui-monospace` 右对齐)占 ~150px, 既当场核对又能整块复制; 这是"可复制可导出"偏好在三维页上的落地, 只画图不给数会被追问。
- **形状口径别混**: INTACT 的 action 历史是 [1,3,10](去 batch = 3×10 全零), 模型输出 chunk 是 [1,5,10](5×10) —— 页面标题/meta 两者都写, 并注明数据来自哪次真实前向(权重名 + 输入是否合成)。要真数值就用 `debug_single_step` 同口径跑一次前向把 chunk 导成 JSON 嵌进页面, 别拿随机数充数。
- **白底页发黑先查 clearColor, 再查 rAF 有没有在跑**: canvas 全黑而 `#views` 是白 ⇒ `browser_console` 读
  `renderer.getClearColor()`; 读到 [0,0,0] 就在 `loop()` 之前再 `setClearColor(0xffffff,1)` 一次并重载复核
  (`window.__T.renderer` 要暴露出来才查得到)。
- 🔴 **clearColor 明明是白、画布还是黑/只画了一格 ⇒ 标签页在后台, rAF 被节流**: 截图与自动化验证时
  页面不是前台标签, 浏览器会停掉 `requestAnimationFrame`, 画布停在"上次画到一半"的那一帧(常见只剩最后一格)。
  判据: `renderer.info.render.calls` 隔 600ms 读两次, 数字不变就是没在跑(不是黑屏 bug)。
  验内容用 console 手动补一帧 `setScissorTest(false); clear(); setScissorTest(true);` + 四格逐个 `render`, 再截图。
  兜底写进 `loop()`: 每帧先关 scissor **整画布 clear 一次**再开 scissor 画四格 —— 半帧中断也不会留下黑洞。
- 自查: `window.__T = {renderer, camA, camB, mesh, state}` 暴露出来, `browser_console` 断言 `calls≥1`、`triangles>0`、相机 near/far 与位置在视野内。截图"有东西"不够 —— 黑屏时这串数字直接指出是相机还是没画。

- 🔴 **仿照 `/space/tensor` 建新页时, 数据必须换成真实落盘 JSON**: 现有 tensor 页的数据是页面里 `gen()` 现算的
  (程序生成的假数据), 照抄结构会做出"看着对、数全是造的"页。定式 = 写一个 snapshot 脚本
  (如 `tools/yolo_input_snapshot.py`) 用模型**自己的前处理**(LetterBox+RGB+/255)产出 JSON + 原样 PNG 落
  `zmax_data/ss_live/`, 页面 `fetch('./<name>.json')` 渲染, 顶部 meta 写生成时间 + 源文件 + 缩放/补边,
  底部栏给张量形状/通道统计/检出数/耗时。缺 JSON 时页面要显式报错并打印生成命令, 不许回落到假数据。
- 🔴 **R/G/B 三层紧贴时主视图只看到最上层**: 按 `LAY=C` 沿 z 紧贴堆叠, 正视看到的是 z 最大的那层(蓝)
  ⇒ 整屏发紫发蓝, 看着像渲染坏了。默认给「像素真彩」(每个体素直接取该像素的 (r,g,b), 三层同位重合),
  另给「真彩合成/分通道」开关; 只有分通道时才让每层显本色(基色 × 数值), 合成模式厚向滑杆要禁用。
- **新路由先在空闲端口验证, 不动在役服务**: `python3 tools/space_server.py --port 8897 --host 127.0.0.1` 起第二个实例
  → 逐条 `curl -o /dev/null -w '%{http_code} %{size_download}'`(页面/json/png/three.module.js) →
  `browser_navigate` + `browser_vision` 截图确认 → 按端口找 pid kill。在役 8888 全程不动(用户可能正在看/正在调),
  交付里只写"重启 `zmax-space-8888` 即生效, 点名我就重启"。

坐标映射、双视口骨架、层距/颜色口径见 `references/threejs-voxel-view.md`(第 9 节 = 特征图高度场变体)。

## 场景页加装顶视相机 (/space/tray/scene)

把 /space/topcam 那台顶视相机装进场景(两臂之间的箱体顶面)时, 四个必踩点:

- **组内坐标 = 世界坐标 − 载体组的落位**: 场景 JSON 里 `arms.base_mm` 与 `cart.spec.armY` 都是**世界** y(0/500), 而 cart 组已挂在 `pos[1]=250` ⇒ 相机中线 `CL = camY - pos[1] = 0`。直接把 `camY=250` 写进子节点会把柱子鏬到 y=500(左臂底座上), 看着像“没加”或“多了一根臂”。同一个块里的两臂安装法兰 `armY` 也是这个 bug, 一并 `ay-pos[1]` 才是 ∓250。
- 🔴 **z-up 场景里每个 CylinderGeometry 都要 `rotation.x=Math.PI/2`, 且必须一次普查全场景**: three 的圆柱默认轴沿 Y, 本场景是 z-up(相机 `up=(0,0,1)`), 不转就不是竖直的: 立柱变成横躺的胶囊(“不知道哪来的黑香肠”), φ120 安装法兰变成立在顶板上的车轮。两种形态的 `getWorldPosition` 全部正常, 只查坐标查不出来。
  **改一处必漏另一处**: 只给立柱转了 90°、忘掉同一块里的法兰, 交付后会被直接指着问「法兰盘怎么垂直竖立起来了」。落笔前先 `grep -n "CylinderGeometry" tools/space_<页>.py` 逐个过, 确认每个要么 `rotation.x=π/2`(轴朝 Z 竖着), 要么是**故意**横放的(轮子/镜头 `rotation.z=π/2` 轴朝 X)。"位置对了形状不对"是最容易发出去的自欺 —— 挪坐标和转朝向必须同一次改完, 只改位置不算修。
  判据: 把其它物件 `visible=false` 孤立显示该组截图看形状, 不只查坐标。
- **多台同规格载具改色用调色板参数, 不复制几何**: `buildCart(pos, yaw, withCam, pal)` 里 `const P=pal||M;`, 再把箱体/顶板/边框/安装法兰四处换成 `P.body/P.plate/P.edge`; 调用处传一套三色即成“蓝车”, 尺寸/落位/相机开关全共用一份代码。三层分色才不糊: 箱体 `#2563eb` + 顶板 `#1e40af`(深一档拉层次) + 边框与法兰 `#93c5fd`(勾边)。改完卡片那行要标「(蓝色)」—— 颜色也是交付口径, 只改渲染不留字他会以为改漏了。
- **相机机身 90×25×25 在 Ø140 柱顶上只占 1/4 宽**, 深色(M.body 0x1b2732)会和柱体糊成一片 ⇒ 机身换亮一档(0x46586e), 前面板深色 + 三颗镜头(蓝 RGB) + 红点投射器才看得出是相机。
- 默认显示 + 开关三件套: `?cam=0` 关、`#btns` 里一个「📷 顶视相机 开/关」按钮(切 `TOPCAM.visible` 后 `draw(true)`)、「场景对象」卡片加一行、「合计」计数加一项 —— 老倪会把卡片当口径表查。规划(IK/plan)**不把该立柱当障碍物**, 交付时一句说清。

🔴 **headless 截图里 WebGL 画面是白屏不代表页面坏**: `renderer.info.render.calls` 上千、canvas 尺寸正常、`toDataURL()` 出来 300KB+，但 browser_vision 只拍到空白（合成器拿不到这块纹理；把 canvas `drawImage` 到 2D 覆盖层再截图**同样空白**，别再在这条上耗）。定式 = **把 canvas 自己送出来看**: ① 起一个抓图水槽（`socketserver` + `do_POST` 落盘 + `Access-Control-Allow-Origin: *`，起在 8899）；② 页面里 `await fetch('http://127.0.0.1:8899/up',{method:'POST',body:cv.toDataURL('image/png').split(',')[1]})`；③ 本地 `base64` 还原成 png 后 `vision_analyze` 读图。判据顺序: `calls>0` → `toDataURL` 有内容 → 才怀疑截图链路；页面本身通常一直是好的，别为“白屏”去改代码。
水槽直接跑现成脚本 `python3 scripts/canvas_sink.py 8899 /tmp/cap.png`（自动把 base64 解成真 PNG，直接给 `vision_analyze` 读）；用完按端口找属主 kill，别用 `pkill -f`（会连自己的 shell 一起打死）。

🔴 **取景/包围盒前必须 `scene.updateMatrixWorld(true)`**: 场景里物件先建好再算 `boxAll`/`_CORNERS`, 但各 Group 的 `position` 未刷过世界矩阵(只有渲染时才刷) ⇒ `setFromObject` 拿到的还是**原点**, 桌子、箱体全挤在原点那一坨, 取景框不到新增物件(看上去像“没加”)。加一台对向箱体后这个 bug 才暴露: 初始视角看不到第二台。

🔴 **首帧取景可能在画布还没排版时算完(宿主宽高为 0)** ⇒ 相机距离被算成上万、整幅只剩中间一小块(看上去像"没加载"或"模型没进来"), 甚至首帧空白; 点一下轴测/动词类按钮就正常。定式: 排版稳定后再触发一次尺寸/取景 —— `setTimeout(()=>window.dispatchEvent(new Event('resize')), 350)`(页面自己的 `resize()` 里已有 `setSize + place + draw`)。自查: `browser_console` 读 `window.__S.cam.position.length()` 与 `SIZE.length()*1.22` 比, 差两倍以上就是取景按错尺寸算过; 截图的判据是「物件占幅是否接近 84%」, 不是只要"看得见"就算过。

**多台同规格物件 → 抽 `buildCart(pos, yawDeg, withCam)` 函数**, 返回 `{group,cam}`, 本侧 `(pos,0)` / 对向 `(pos,180)`。绕 Z 转 180° 同时把前脸 HMI、镜头方向翻到对侧 —— 不要重写一份镜像坐标。对向落位算 x = 桌心 + 桌 X 半宽 + 50 缝 + 箱体长/2(`Math.min(size[0],size[1])` 才是桌的 X 向尺寸, 长边在 Y)。

## 末端执行器: 只画执行器本身 (不挂工件占位)

🔴 **默认不挂工件占位**: 换成外购真件(OVEH 107.3×50)以后, 再在吸盘下面挂一个 56.5 长的黄框模块 + 黄球, 比例一看就假 —— 会被直接要求「把吸盘下面的黄色光模块占位删掉, 显示比例不对」。末端只表示执行器本身; 要提示工件位姿就**单独出一页**(`/space/mod` 那种), 别塞进臂末端。删占位时模块体、棱线、占位球一起删(球贴在模块上, 留着就是一颗浮空黄点), 卡片那行同步改成「已去掉末端光模块占位」。

只有他明确要「末端挂个模块当位姿提示」时才做下面这套:

- **尺寸取 8797 `tcp-ar.html` 的 `MODSPEC` (56.5×13.4×8.5)** —— 那是末端模块头, 不是料盘里的 149.7×22.58×10。
- **位姿听用户的**: 要求「与料盘里绿色模块平行」+「吸嘴⊥模块」⇒ 模块长边沿**世界 X**、平放(厚沿 Z), 吸盘轴线**世界 −Z**。做法: 整个组件只跟 TCP **位置**, 不跟腕部旋转(`mf.quaternion` 不改)。副作用: 腕部姿态一变, 吸盘与腕口会错开一截 —— 交付时必须说明这是「预期抓取位姿提示」, 不是按法兰姿态挂的工具。
- **先把原来的夹爪方块删掉**: 46×46×70 的 tool 盒沿工具轴伸 30mm, 会把整台竖直吸盘罩在里面看不见(改完后 updateArm 里对 `arm.tool` 的两行也要删, 否则报错)。
- **红色 TCP 小球 (r15) 会盖住法兰** ⇒ `tcpMesh.visible=false`, 用法兰当 TCP 标志。
- 吸盘尺寸(示意件, 非设计值): 法兰 ⌀32×12 · 杆 ⌀6×18 · 喇叭碗 ⌀24×7 (`CylinderGeometry(7,12,7)`) · 口唇 `TorusGeometry(11,1.2)`; 组件总高 = 12+18+7 = 37mm 到盘口, 模块体心再下 4.25。
- 🔴 **换成外购真件 (OVEH + VAS-15) 要重算高度账并回查工件 z**: 法兰 ⌀63×12 → OVEH 107.3×50×49.6 → VAS-15(螺纹 8 + 杯 12, ⌀15) ⇒ **盘口离 TCP = 12+49.6+20 = 81.6mm**(示意件只有 37), 模块整体下沉 ~44mm。常量写死 `FL/OVL/OVW/OVH/CUPT/CUPL/CUPD` 与 `MOUTH=FL+OVH+CUPL`, 模块挂 `-MOUTH-MODT/2`、占位球挂 `-MOUTH-0.5`。换完必须量一次模块世界 z 与台面比(实测右臂 58→68、左臂 23→33, 台面 10 ⇒ 不穿模); 只换几何不查高度 = 工件扎进料盘。真件比 56.5 宽的模块大一圈(107.3 vs 56.5) ⇒ 占位模块挂在旁边比例必然失真, 这就是它后来被要求删掉的原因; 高度账仍要算, 但用途改成**判末端会不会撞台面/料盘**(盘口 81.6 时实测右臂模块 z 58→68、左臂 23→33, 台面 10)。
- **占位球别放盘口**: ⌀14 的球在盘口会被碗口吃掉, 且比模块宽(13.4)还大。正解: 小球 ⌀9 放在**模块上表面靠端部** (x = L/2−9), 在吸盘罩住的那圈之外, 侧看/斜看都看得见。
- **线框用 `EdgesGeometry` + `LineBasicMaterial`**: WebGL 下 `linewidth` 无效, 永远 1px; 想更醒目只能提高颜色对比 + 加一层面填充 (`opacity .2` 左右 + `depthWrite:false`)。
- **跟随走 `updateArm`**: 单步/播放/复位全部经过它; 新增的 `arm.mod` 必须在 `ARM_PTS.push(arm); updateArm(arm)` 之前建好, 否则首帧报错。

## 外购末端执行器三视图页 (/space/ee 这类)

把「实际在售的末端执行器」画成三视图页, 比自造结构件多三条:

- **先选型再画**: 一页 = 一个真实组合(真空发生器 + 吸盘 + 机器人接口), 型号/订货号/重量/真空度/抽吸量/接口规格全部进页头, 每个数字都能回溯到厂商样本(`references/festo-vacuum-eoat.md` 有取值与出处)。别拿“示意吸盘”顶替 —— 他要拿这页跟真机装配口径对。
- **高度账写进主视**: `盘口离 TCP = 法兰厚 + 本体高 + 吸盘长`(OVEH 例 12+49.6+20=81.6, 含工件 91.6), 三段 + 总高都要标 —— 这是“为什么选这个低矮件”的唯一证据。
- **法兰画两件事**: 俯视按 PCD 画 4×M6 虚线圆(孔位是接口约束), 外形/厚度按典型值并在注记标“典型值”; 轴测用车削轮廓(凸包), 不画方块。
- 左视/主视各补一处真实特征(显示屏窗、Q6 气源接头、M8 直角出线), 否则整页就是两个灰盒子, 看不出是那个产品。

## 组合场景页 (工位全景, 如 /space/tray/scene)

拼场景(桌 + 料盘 + 移动箱体 + 双单臂)页时,**每个物件引用已有页面的真源**(`space_table_page.SPEC` /
`space_cart_page.SPEC` / `space_tray_page.SPEC` + 8797 `/api/place_cells` 落位), 服务端拼一份 `scene.json`。
必守三条红线:

- 两臂外形只到 URDF 点云 ⇒ 沿 FK 关节链画圆柱 + 关节球(半径是视觉口径, 清单写明), 不要散点/包围盒。
- 载具数量/朝向/间距当**数据**做(`pos_mm` 位置列表 + `?rot=` + 间距常量), 口述摆位歧义给参数不反问。
  加第二类载具(方盘/料笼)时: 贴齐用**边贴边算式**(中心 = 已排好那组的外缘 ± 自身半个尺寸), 旋转只写组级 `rotation.z`,
  间距必须按**旋转后的投影尺寸**算(转 90° 后该向厚度从 L 变 W), 先验 `只数 × 旋转后厚度 ≤ 桌子该向净宽`;
  交付报出占用区间(如 `X 420..880 / 桌 350..950`)而不是只说"放下了"。
- 场景里不属于该对象的附件(顶视相机立柱/相机盒)默认不画, 否则会被判成「臂上多一根圆柱」; 参数(`?cam=1`)保恢复。

完整配方(FK 关节链画法、逐 mesh 包围盒自适应取景、料盘两种口径、JS 块改完的 node 语法检查、自查句柄)见
`references/scene-composition-page.md`。

### 场景页上的「动作规划 + 播放」/「载具堆叠」

- 走**服务端出 plan.json + 页面 CCD IK 播放**两条, 不在渲染循环里现编位姿: 每步 6 个 waypoint
  (approach/pick/lift/over/place/retreat) + 抬降量当参数 + 顶层 `reach_max_mm` + `summary_t_s`, 几何全从 `scene_payload()` 复用。
- 🔴 **证据要进状态行**: 每个 waypoint 的 `IK 残差 max`(实测 144 点 ≤2.5mm) + 播完 `N/N 落槽误差`(≤0.05mm)。
  只截图说"看着对"会被追问「实际怎么执行的」。
- 🔴 **定位按钮/状态行/清单卡片被 canvas 盖住**(截图无按钮但 `browser_snapshot` 有) ⇒ `#btns/#stat/#card/#hint` 加 `z-index:6`, 且从页头 46px 下面起排。
- 🔴 **`window.__S` 别存数组引用**: `MODMESH = []` 会把句柄断在旧空数组; 用 `MODMESH.length = 0` 或 getter。
- 🔴 **贴叠堆叠 ⇒ 只有最上层可达**: 规划取料层改 `lvl = max`, 并一行说代价 + 替代(留取料净空 / 升降料仓 / 扩成逐层 N×12 步);
  每层料带 `lvl/k/idx` 且页面先建全部 mesh, 动画按 idx 映射; 深色贴叠件要补件口浅色轮廓线才数得清层数;
  卡片的件数/料数取 `stack_pos.length` / `mods.length`, 不能再用 `pos_mm.length`。
- 🔴 **可达性结论看 IK 残差, 不看直线距离**: 距离只初筛(>~1100mm 危险), 结论是逐点残差 <5mm; 够不着就**挪物件落位**
  (落位是设计变量), 不许放宽 IK、不许让臂"看着差不多就到了"——交付写清挪了多少 + 挪前后两个数。
- 🔴 **一条规划里混搬工件 + 整只载具**时统一成 `ITEMS=[{kind, mesh, from, to}]`: 按 step 下标映射数组必错位, 自查要用**位置断言**
  (槽位坐标是否全被占 + `scene.traverse` 按 position 匹配目标 xyz)而不是 `modList()[i] ↔ steps[i]`; 播放前 `resetItems()` 复位,
  整件搬运的抬升量按件高 + 余量(盘高 40 ⇒ 抬 80), 换盘步按"空盘产生时刻"插入。
- 播完 `arm.q = arm.q0` 复位; 页面注记写「规划 + 仿真播放, 未下发真机」。
- **验证播放别等满时长**: 把倍速暴露成 `window.__S.anim.speed`, 断言前设 25 倍(108s → ~5s) 再读
  `keyframes()/modList()` 逐件比 slot 坐标; 1 倍速跑完再截图是纯浪费。
- 🔴 **上百步的连续循环(上料→换盘→加托盘)三件必做**:
  ① **载具用稳定 id, 不许拿位置当身份** —— 上料位会被反复复用(空盘搬走、新盘搬进同一坐标), 按坐标找 mesh 第二次换盘就把已上架的旧盘又搬回桌面;
     服务端给每个 `pan: {id:'tab0'/'rack0l7', from, to}`、`tray: {id:'tray2', ...}`, 页面建 `PANBY_ID/TRAYBY_ID`。
  ② **模块必须挂成所属盘的子节点, 不许每帧算 `pan.pos + off`** —— `panGroup.attach(mod)` 建立父子(局部坐标 = `off`), 被夹起时 `scene.attach(mod)` 拿回世界坐标。
     每帧算坐标看着等价, 实际会因分支/映射出错而**静默失效**: 模块停在原坐标不动, 盘被搬走后就是一屏「飘着的绿色模块」, 而按位置数一遍还能数对(数量对、位置错)。
     父级跟随是结构不变量, 盘一动模块必然跟着; 归属用盘 id → Group 直接引用, 不用 step 下标反查(排序后必错位); `from` 用**画出来的初始位置**(不是 plan 的取料点)。
  ③ **IK/时长要能扛 1200+ waypoint** —— 45 迭代热启动先跑一轮, 残差>3mm 的点再补 2 轮×70, 实测 211 步/1251 点约 20s、残差≤2.6mm; 段时长
     `dur=max(240/倍速, d/(300*倍速)*1000)`, 固定 200ms 地板会把高倍速锁死在 4 分钟; 加「速度 ×1/2/4/6/8/16/32/64」循环按钮。
- 🔴 **同一件被搬两次时, "还没轮到它这一步"的状态 = 上一步的终点, 不是它自己的 `from`** —— 盘序列是 架上→上料位→存货位, 第二次搬运的
  `from` 就是上料位; 若拿 `from` 画未到达的项, 所有盘会被提前拽到上料位堆成一摞, 盘里的模块留在架子原位 ⇒ 又是「飘着的模块」。
  定式: 预计算 `prevTo`(同一 mesh 上一条目的 `to`; 首条用 `userData.home`), `j>si` 时用它; **复位一律回创建时存的 `userData.home`**, 不能用 `from`。
  判据: 摆放阶段 `scene.traverse` 数一份 20 只盘的位置, 上料位只应有 2 只; 出现 5~9 只重叠在同一坐标就是这条没写。
- 🔴 **父级化之后位置断言必须取世界坐标** —— `mesh.position` 是局部值, 父子关系下直接比会得出"所有模块都跑偏"的假结论; 逐帧采样器用 `getWorldPosition()`。
- 🔴 **改完服务端页面内联 JS 必须带 `?v=N` 重开** —— `browser_navigate` 打同一 URL 会吃缓存里的旧代码, 于是你在旧代码上查"为什么没生效"。
  判据: `window.__S.<fn>.toString()` 里有没有你刚加的那一行; 顺便把 `items`/`setMods` 也挂成 getter 供注入调试。
  用户报"还是有 XX"时同样先分清**是不是旧构建**: 让他在同一浏览器 `Ctrl+Shift+R` 硬刷 (或换无痕), 你在自己这边先按上面判据确认新代码在跑, 再决定改代码 —— 否则会在已修好的代码上反复"修"。
- 🔴 **托盘向上叠的前提是模块齐平嵌入槽内**: 托盘厚 10 = 模块高 10 ⇒ `slot.z = tray.z + (T-mH)/2`, 模块顶面与盘面齐, 下一只盘才能贴上去;
  若沿用"放在盘面上"(凸出 10mm), 叠第二只就穿模。加盘步 = 先摆在目标位 +150mm 再降下, 第 2..N 只初始 `visible=false` 到那一步才显形。
- 收尾断言写进交付: 落槽 N/N、可见托盘数 = 层数、空盘存放列各几只、架顶剩几只(全部 `scene.traverse` 数位置, 不看截图)。
- 🔴 **加第二类载具/架子车先算容量再画**: 引用已有页 SPEC(`space_rack_page.SPEC`: 600×450×750, 层板**顶面** 120/435/750 相对地面,
  立柱 30、脚轮 φ75), 落位口径写「台面与桌面同高」⇒ 组 `position.z = -H`、层板画在 SPEC 高度上; 与桌边贴 50mm。
  摆件前先按**旋转后投影**算容量: 盘 315×230 在 600×450 架面上只能 2 只(2×230=460≤600) ⇒ 单层 6 只; 层间净高 315 ÷ 盘高 40 = 7 只/层。
  需求数量放不进时**一行给算式 + 折中**(如「架顶 2 组 × 8 只叠放」), 别硬塞或默默减数。
- 🔴 **回退几何要同批改派生文案与两个清单列**: 卡片里「取料层/节拍/可达/件数」这类派生句子、`ITEMS` 的**关键尺寸**列
  和**几何结构**列(两列都写了尺寸, 只改一列会留半截旧描述) 一起改; 节拍/可达/落位误差是重跑后的实测值, 不能沿用上一版数字。

细解(waypoint 字段、CCD 阻尼/轴序 `parent.R·rpy·axis`、帧间插值、夹持跟随、堆叠派生字段、把 space/rack 当第二类载具的容量算式、几何回退收尾清单、落位可达性与整件换盘编排)见
`references/scene-composition-page.md` §9/§10/§11/§12/§13。
逐帧验证脚本(世界坐标游离件采样器、mesh 身份/重覆引用检查、跳到第 k 步、倍速按钮、收尾断言清单)见 `references/scene-animation-verify.md`。


## 中间层特征图页(主干/neck, hook 取真实激活)

做"某个网络的中间层长什么样"时, 数据侧=`tools/<模型>_<部位>_snapshot.py` 挂 forward hook 跑**一次真实前向**, 每个模块取 `(B,C,H,W)` → 通道均值场(再存一份通道峰值场) → 自适应平均池化到 ≤64×64 → 落 `zmax_data/ss_live/<名>.json`; JSON 里每层带 `idx/cls/shape/native/channels/params/stat(min,max,mean,std,active_ratio)`, 页面底部直接读, 不写死。

- 🔴 **首次 `predict` 会先 warmup 跑一遍 dummy 前向 ⇒ hook 每层触发两次、层数翻倍**: 用 `dict[idx]=rec` 覆盖存(后一遍是真图), 别用 `list.append`。判据: 输出条数应等于模块数。
- 🔴 **forward hook 只许返回 `None`**: 写成 `lambda m,i,o: seen.setdefault('x', tuple(o.shape))` 会把返回值当模块输出**替换掉** ⇒ 下游报 `conv2d() received an invalid combination of arguments - got (tuple, ...)`; 用 `def h(...)` 且体内不 return。
- 渲染: `z = 激活值 × 高度滑杆`, 四格 = 主视(高度剖面) / 左视(高度剖面) / 俯视(热力图) / 轴视(3D 地形); 相机一律 `up=(0,0,1)`、`lookAt(0,0,HMAX*0.35)`, 与体素页(图像平面朝 +Z)不是同一套。
- 换层要**重建 InstancedMesh**(网格从 64×64 变 40×40/20×20), 只能改颜色不能改网格; 层按钮一行铺开写 `0 Conv 320×320 …`, 另给"通道均值/峰值"开关、高度、阈值。
- 通道均值场可读性: 浅层俯视还能看出机械臂/料盘轮廓, 深层是渐变 — 这是真的, 不要去"调均衡化"美化。`active_ratio` 随深度下降(主干 100% → SPPF 26.8%), 深层 mean≈0 是 BN 后正常形态, 别当故障报。

## 权重结构页 (1 数字 = 1 方块, 整网摊开)

> 完整代码配方 (网格排布/索引反算/三种模式/相机轴向) 见 `references/threejs-voxel-view.md` §10。

把一层/整网卷积权重按 `x=输入通道 I · y=输出通道 O · z=核位置 kh*kw` 摊成方块时, 与体素页/特征图页的坑不同:

- 🔴 **整个主干一次画 40 万+ 实例会把 Chromium 标签页画崩**, 页面变 `about:blank`, console 一条消息都没有 (看着像"服务挂了")。也别用"一个大 JSON + 客户端抽样"硬扛 —— 他会直接说「你要简化, 不要占用系统资源」。定式 (实测 renderer 1.28GB → 259MB): **索引 + 按层懒加载** —— `<名>_index.json` 只放 27 层摘要 (7KB, 进页面只读这个), 每层一个 `<名>_L<n>.json` (≤260KB) 点哪层 fetch 哪层; 实例封顶 ~1.2 万; `setPixelRatio(1)`; 无常驻 rAF (只在拖动/换层时 `render()` 一次); 自动旋转默认关。抽样仍在页面底部如实写 `(每 N 抽 1)`。
- 🔴 **27 层排成一条长龙是 8:1, 主视只剩薄薄一条, 看不出层间大小差**。按 `COLS=7` 换行成网格 (`PITCH_X = maxI+24`, `PITCH_Y = maxO+26`), 执行顺序编号仍左上→右下, 主视立刻能看出"通道数怎么长起来"。
- 🔴 **权重页的竖直轴是 O (输出通道), 不是核方向**: 主视从 `-Z` 看、`up=(0,1,0)`; 照抄特征图页的 `up=(0,0,1)` 会把 9 格核方向当高度轴, 整排压成贴着底边的一条线。俯视从 `+Y` 看、`up=(0,0,-1)`。
- 🔴 **单层模式必须把网格排布偏移归零**: 全览时方块画在 `oy = row*PITCH_Y` 上, 单层相机却对着 `(I/2, O/2)` ⇒ 四格全空、底部数字却正常。写 `const oy = oneMode ? 0 : d.oy;`。
- **颜色要按层归一化**: JSON 里的值是全局 `|w|max` 归一, 小权重层 (典型 |w|≈0.05) 全画成灰蓝 ⇒ 用 `v * (J.w_abs_max / d.w_abs_max)` 归一, 再套 `pow(|v|,0.7)` 提亮; 正红负蓝, 亮度 = 大小。
- **三种模式并存最省事**: 阶梯 (每层一个实心块 = 该层体积, 看宏观形状) / 全部按数字 (抽样, 看分布) / 单层放大 (全画, 1 方块 = 1 数字); 层按钮一行 27 个铺开, 点方块也进单层。体积大时默认阶梯, 别默认全数字。
- 自查: 层按钮条横向滚动时 `browser_click` 有时不触发 handler, 用 `browser_console` 直接 `document.getElementById('layers').children[i].click()` 驱动再截图 —— 底部 `pick` 文本没变就是没点中。

## 交付前自查(每页都要过)

1. `browser_vision` 逐张看四个面板，只问三件事：有没有被面板裁掉、有没有字压字、图上数字与 `SPEC` 是否一致。数字对不上(改完 SPEC 忘改标签)是最常见的“看着对但错”
2. `curl /space/<p>` 与 `/space/<p>.json` 都 200；新页还要 `curl /space/list.json` 看 `n` 加一了
   🔴 **部署到 550C 时页面和数据是两条路**: 发布脚本只 rsync 代码 (31 个文件), `zmax_data/ss_live/*.json` 要单独 `rsync` 到 `/home/intel/zmax_550c/zmax_data/ss_live/`。判据是对端逐条 `curl` 页面 **和它 fetch 的每个 json** —— 页面 200、json 500/404 就是数据没过去 (本机全绿也照样漏)。
3. 窄/矮面板的注记先按面板宽减字数，不要靠眼估计

## 交付回复格式(老倪固定要的)

每个页面交付时按这个顺序，不写过程流水帐：

1. 一行状态 + pid，然后是代码块三行路径：`页面 http://127.0.0.1:8888/space/<p>` / `参数 …/<p>.json` / `代码 tools/space_<p>_page.py + 路由`
   🔴 **URL 必须写成完整 `http://…`**: 只写 `/space/xxx` 他会粘成 `file:///space/xxx` 打开, 那边什么都没有, 回你一句「没有」。对端机器同理写 `http://<ip>:8888/space/…`。
2. 尺寸表(项 → 取值 → 真源/备注)，用户给的规格原样保留，自己补的单独标出
3. “四个视图”逐条一句话说这张图画了什么、标了什么尺寸
4. 末尾给 2~3 行 `?key=val` 参数示例，让他现场改尺寸不用找你
5. 有口径矛盾(数量不符、尺寸不自洽)当场一行说清楚怎么取舍，不要在正文里藏

### 交付件下载路由 (Excel/PDF/CSV 这类要"拿走"的东西)

🔴 **只给本机路径等于没交付** —— 他在浏览器里看页面，要的是能一键下载的链接。在 `space_server.py` 加一条 `/space/reports/<文件名>` 分支:

- 取 `urllib.parse.unquote(p[len('/space/reports/'):])` → `os.path.realpath(join(reports, name))` → **必须** `startswith(realpath(reports) + os.sep)` 且 `isfile`，否则 404 (防 `../` 越权)；
- **后缀白名单** `.xlsx/.csv/.md/.pdf/.png/.json`，其余 403 (别把整棵工作目录变成静态站)；
- 响应带 `Content-Disposition: attachment; filename=...` + 正确 `Content-Type` (xlsx 用 `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`)；中文名在 URL 里用 percent-encoding 写全, 别让用户自己转。
- 🔴 **验收要看文件能不能打开, 不是路由 200**: `curl -o /tmp/x.xlsx …` 回来 `openpyxl.load_workbook` 读一遍(表名 + 行数) 再发链接; 200 只证明路由通。

## 组合场景页上的搬运仿真 (多件物体 / 双臂 / 反向作业)

规划在服务端出 JSON、页面只播; 但**物体位置的正确性有几条必踩的坑**, 缺一条就出现"满屏飘着的工件":

1. **工件建成就挂进载具 (父级)**, 且**载具带旋转时必须抵消旋转 + 换算局部坐标**。`makeModule` 出来的是 `scene` 子节点, 载具一搬工件留在原地 ⇒ 建时就 `panGroup.attach(g)`; "还在盘里"的步骤直接跳过, 盘动工件必跟, 被夹起/放入料盘时才 `scene.attach()`。
   🔴 盘是"横放"(组 `rotation.z=90°`)时, 直接写 `position = m.xyz - pan.position` 并放任子节点继承旋转是错的: 工件长边被父级转到另一轴、按 22.58 间距排一排就互相叠、两头顶出盘沿 —— 表现就是「方盘里的模块都突出来了」。定式: `mesh.rotation.z = -parent.rotation.z` 抵消旋转, 位置用 `R(-rz)·(world - pan.position)` 换算进父级局部系 (见 `references/scene-animation-verify.md` 的 `mountTo`); 放回目标盘用同一个函数, 不要各写一套。
   🔴 局部坐标只对"盘在原点无旋转"成立; 有了父级之后**一切位置断言都要取 `getWorldPosition()`**, 拿 `mesh.position` 比会得出"全部跑偏"的假结论。
2. **每件 from/to/offset 全用规划真值算, 不读 mesh 当前坐标**。规划同时带 `pan_xyz`(取料时盘位置) 与 `mod.xyz`(工件世界坐标), 偏移 = 两者之差; 反向阶段给 `dst_pan_id`, 工件落回目标盘 (父级), 盘随后搬走才不甩件。
3. **一件搬两次以上 (盘: 架上→上料位→存货位)**: 未轮到的步骤停在"上一步终点" `prevTo` (同 mesh 前一项的 `to`, 首项用 `userData.home`), 不能用自己的 `from`——否则第二次搬运的 `from`(上料位) 把盘提前拽过去, 一堆盘叠同处。
4. **载具不跟夹爪插值**: 加盘步一开始就落槽位 (`idx>=1 ? to : from`), 拆盘步过了 place 才抬走; 跟夹爪插值会出现"盘在空中、模块已在槽里", 肉眼看就是漂浮。
5. **IK 放服务端预算 + 缓存**: 双臂 850 步 ≈ 5000 waypoint, 浏览器 CCD 要几十秒到几分钟。服务端 Python CCD 一次 ~14s, 落 `zmax_data/space_tray_scene_ik.json`, 页面 fetch 直接播。注意 **URDF 是米、场景是毫米**, 忘换算会得到 0 或 1000 倍残差。
6. **镜像对称**: 两端对称用 `y' = 2*桌心y - y` 一次算全 (架子车/tray 塔/上料位), 但每侧 IK 各解 (基座不同, 左臂 base y=+500)。
7. 🔴 **验收口径**: 逐 step 驱动 `setMods`, 每个工件**按它自己所属那只载具**的包围盒判 (|dx|≤载具半宽, |dy|≤载具半长, |dz|≤载具高/2, 或祖先是该载具)。
   **不能只判"落在任意一只盘的范围里"**: 36 只盘铺满桌面+架子车, 宽松判定对摆错、被顶出盘沿的工件近乎恒真 ⇒ 你的脚本报"游离 0", 人一眼看到满屏绿。判据宽一寸, 结论就假一尺。
   数工件用 `scene.traverse` 找绿色 mesh 再上溯到模块组; 只遍历 `pan.children` 会漏 (模块组是子节点、绿色 mesh 是孙节点), 全部读到 0 偏移还会以为位置全对。
   数值断言之外**必须目检**: 侧视确认盘壁实心无绿、近景确认只有最上层开口盘里看得见工件。不要用实时播放证明位置对: 长跑既慢又会被渲染拖崩。
8. **载具本身要开口**: 料盘/方盘画成实心盒时, 齐平嵌进去的工件被盒体整个包住 ⇒ 「料盘里的绿色拉环看不见」。定式: 开口盘 = 2mm 底板 + 4mm 四壁 (`box(L,W,2)` 贴底 + 四面 `box(L,4,T)`), 工件顶面与盘沿齐平, 从上往下直接看见, 下一只盘叠上来也只压在盘沿。
9. **要靠肉眼分辨的同类物体之间必须留可见间隙**: 两摞盘按结构最小缝 20mm 摆, 远看就是"一摞"(老倪会问「怎么就一组呢」)。同类分组间距给到 50~60mm, 并在交付里报组中心坐标 (如两组 x=255/545)。
10. **建组时就打 `userData.kind='pan'/'tray'` 标签, 别用子节点数量/尺寸启发式在验证脚本里反推**: 载具几何一改(实心盒 2 个 mesh → 开口盘 5 个 mesh)启发式立刻把料盘认成方盘, 验证结果整片变红, 看着像场景坏了其实是判据坏了。
11. **draw call 预算**: 工件 4 个 mesh/件 (金属/塑料/拉环/孔), 432 件 = 1728 次 draw; 实时播放跑几分钟后标签页会自行重载 (`about:blank`/`__S` 消失)。要长跑就把每盘工件合批成一个 `BufferGeometry`(或用 `InstancedMesh`), 验证一律走逐 step 驱动而不是实时播放。
12. 🔴 **锁机位才能目检**: 直接写 `cam.position.set(...)` 会被 `place()` 每次重绘覆盖, 截出来还是默认机位 (你会以为"相机改不动")。暴露一行 `window.__S.setView(target,yaw,pitch,dist)` (内部改 `TARGET`/`V` 再 `place(); draw()`), 近景看某只盘/托盘、侧视看盘壁; 无头浏览器里这是唯一可靠的取景手段。
13. 🔴 **改完页面先预热派生缓存再交付**: 服务端 IK/快照这类缓存按模块 mtime 失效, 一次重算 14~20s; 用户这时打开只看到"IK 未就绪"。`curl -o /dev/null -w '%{time_total}' …/ik.json` 把缓存刷到最新 (第二次应 <0.01s) 再发 URL。

14. 🔴 **挂载只能做一次, 每帧重算 = 模块脱盘悬空**: `attachPan/dropToPan` 里每次都 `mountTo()` 按「世界目标 − 盘当前位置」重写局部坐标 ⇒ 世界坐标恒等于目标点, 盘一飞走模块就钉在原地不动, 表现成「模块飘在料盘/托盘以上」。函数开头 `if(obj.parent===pan) return;`(已挂好就别再算), 模块才会随盘回库。判据: 播放若干步后 `mesh.parent.userData.kind` 是盘, 且盘 `position` 变了模块世界坐标跟着变; 读世界坐标用 `scene.updateMatrixWorld(true)` 后取 `mesh.matrixWorld.elements[12..14]`(页面没暴露 THREE 全局, `window.__THREE__` 只是版本号, 拿不到 Box3)。
15. 🔴 **规划里的承载位必须是场景资产的真实位置, 不许另算一套**: 上料循环要「空盘回库」时按公式合成停放位(如架子车中层 7 层 × 40mm pitch)与场景里方盘的真实堆叠(架顶 8 层, z=20..300)完全不重合 ⇒ 方盘被搬到 z=−610/+300, 盘里模块跟着飞, 一眼就是「模块飘在托盘上方 / 满屏绿」。定式: 每只盘 `from/to` 都用它自己的 `userData.home`(场景 JSON 的真实 xyz)回自己格子; 交付前断言 `{规划用到的盘位} ⊆ {场景 JSON 盘位}` 且两侧 z 集合相同, 差集非空就是合成位在捣乱。

## 触发式动作序列 (「▶ 动作序列」按钮 + 左侧动作清单)

老倪要的是「你一边做, 我一边看」: 顶视相机扫描编号 → 双臂分区摆盘, 动作逐条打在场景左侧。定式与坑:

1. **规划在服务端, 页面只播**: `space_tray_scene_task.py` 出 `task_plan()`(步骤) + `task_ik()`(关节), 页面 `fetch` 后走 `applyPlan()` —— 和全流程共用一套 `SIDES/kf/advance/placeMods`, 不要再写第二套动画器。
2. 🔴 **tool_len 决定工件挂在谁身上**: 规划点若给的是「抓取点」, 而 IK 用的是「法兰」, 就得在服务端把 wps 整体抬高 `EOAT 长 + 半工件厚`(=81.6+5=86.6), 并把 `tool_len` 随 JSON 下发; 页面搬运时工件画在 `tcp - tool_len`。少了这一步, 吸嘴扎进工件 10mm、工件浮在吸盘口上方, 近景一眼就假。
3. **不交叉靠分区, 不靠规划器避让**: 每侧只碰自己那两只方盘和那只 tray (右臂基座 y=0 → y<250 的目标; 左臂 y=500 → y>250), 判据写进规划里 (`safe_ok`), 别指望 IK 自己躲。
4. 🔴 **左侧面板必须按按钮块实际高度往下排, 且坐标要换算到 offsetParent**: `#stat`/`#seq` 是 `position:absolute`, 按钮一换行(十几个按钮必换行)就被盖住, 表现为「点了按钮没反应」——点击落在 #stat 上。定式: `layoutLeft()` 读 `#btns.getBoundingClientRect().bottom` 再设 top, resize/建面板/延时各调一次。
   🔴 **`getBoundingClientRect()` 是页面坐标, `style.top` 是相对 offsetParent(`#stage`, 页头 46px 之下)⇒ 直接赋值会整体下沉 46px**, 看着像「留了一条空档、没对齐」而不报错。必须 `const y0=stage.getBoundingClientRect().top; const rel=el=>el.getBoundingClientRect().bottom-y0;` 再 `sb.style.top=rel(btns)+8+'px'`。
   🔴 **首帧量到的尺寸可能是排版前的旧值**(字体/换行让工具条变矮) ⇒ 只在 0/400ms 各调一次仍会停在错的位置。定式: `new ResizeObserver(()=>layoutLeft())` 观察 `#btns/#seqbtns/#stat`, 再补 `0/150/500/1200ms` 几次; 验证用 `browser_console` 读三块的 `getBoundingClientRect()` 断言 `btns.bottom+8==seqbtns.top`、`seqbtns.bottom+8==stat.top`(差值恒 8px 才算过), 不要拿截图眼估。
   **序列按钮是「左侧竖排三步」, 不放顶部工具条**: 老倪的口径固定 —— 屏幕左侧竖排、带圆形序号徽标、从上到下 **1 上料 → 2 换盘 → 3 补盘**(文字只有这两个字, 不写「动作序列 方盘→tray」「空盘上架·满盘上桌」这种长描述, 那些进 `title`), 三个按钮下依次是状态行 → 动作清单。视觉、导出、播放控制留在顶部工具条。改文案时连 `title` 一起改, 按钮 id(`bTask/bHo/bFill`)不要跟着改名, 免得 `onclick` 绑定和自查脚本全废。
5. 🔴 **加载与任务竞态**: `loadPlan()` 的 IK 循环慢(数秒), 它收尾时会把 `PLAN/SIDES/stat` 写回全流程, 把正在跑的动作序列顶掉。定式: 全局 `LOADGEN`, `applyPlan()` 里 `++LOADGEN`, `loadPlan` 每完成一段就 `if(gen!==LOADGEN) return;`。
6. **清单不要重复编号**: `<ol>` 自带 1./2. 再叠自己的 `NN` 就是 `10.03 L D3`。用 `list-style:none` + 自己的两位序号(动作1 = 扫描, 之后 02..17)。
7. **全部跑完别把高亮清空**: `seqSync()` 在双方 `done` 时 `cur={}` ⇒ 所有行都掉 class, 清单看起来「一条都没做过」。先判 `SIDES.every(s=>s.done)` 统一标 `done` 再返回。
8. **编号牌用屏幕定尺, 而且要做小**: `SpriteMaterial({sizeAttenuation:false})` + `scale 0.030×0.015`(实测屏上约 45×22 CSS px, 画布内 canvas 160×80 足够锐利)。世界尺寸的牌在远景缩放时小到看不见, 放大又糊住盘面; 第一版给 0.055×0.0275 会被直接打回「显示方框和字体太大了, 缩小」—— 默认就按 0.03 做。判据: 从整幅截图里裁出牌子那块再放大 4× 看 `vision_analyze`, 文字锐利、宽度 ≲ 半个盘宽就算过。改完不必跑完整条序列: `document.getElementById('bTask').click()` 后等 ~3s(先 fetch 再扫描) 牌子就出来了, 直接 `toDataURL` 抓图。
9. 🔴 **件数必须等于「桌面方盘里的模块总数」, 不能写死一个小数**: 每盘 12 件, 每侧 2 盘 = 24 件/侧 (双侧 48)。写 8 件时只从第一只盘取一排, 跑完第二只盘原封不动、双臂回 home ⇒ 人看到的是「机器人停了, D2 还没摆完」——不是卡死, 是规划本来就没排。定式: 按 `pan 名单 × md['n']` 算件数, 并在交付里报「共 N 件 / 每侧 N/2」。
   被问「怎么停了」先读证据再改代码: `#stat` 文本 + 每侧 `sd.done` + 清单 `done` 行数 —— 全是完成态就是跑完了(改规划), 有 `cur` 无推进才查竞态/报错, 别直接重启服务或重写动画。
10. **验收口径**: 播完逐件比 `mesh.position` 与规划 `o.to` 的欧氏距离 (本页 48 件实测 maxErr 1.0mm), 再近景目检「吸嘴贴在模块上表面、执行器不扎进盘/桌」以及源盘真空、目标盘真满。

## 深盘类载具里的工件: 必须在盘口, 不能在盘底

方盘/料盒这种 40mm 深的东西, 工件若放在盘底 (z 比盘沿低 20~30mm), 斜视 35° 时会因为视差把工件**投影到盘沿以外**——客户看到的就是「工件伸出盘外了」, 而 3D 坐标其实全在盘内 (反正也测不出来, 他会一口报缺陷)。实测: 盘底时绿拉环屏幕坐标越过盘沿多边形 ~6px; 抬到盘口后 ~1mm 的视差都不到。

判据/定式:
1. 工件 z 用 `盘心 + H/2 − 工件高/2 − 4` (顶面比盘口低 4mm), 不要用 `盘底 + 高/2`。
2. 12 件一排时缝与离壁余量**互斥**, 先定口径再画: 缝 0 ⇒ 整排 271 / 离壁 17mm 但绿带并成一条; 缝 2.0 ⇒ 整排 295 / 离壁 5mm 而拉环数得出来。按「拉环要能数出来」取 2.0, 并把离壁余量报进交付; 别为了余量把缝退回 0 —— 那条路必然回到「一条超长绿模块」。
3. 验收用**屏幕空间**判: 把盘内沿 (z=盘口) 四角与工件极值角都投影到像素坐标, 再看工件是否落在盘沿多边形内; 只看 3D 坐标会被视差骗。
4. 别拿「视差/透视」当结论交付: 客户不接受解释, 只接受图上看着在盘里。
5. 🔴 **数算全对但客户还说「有一个突出的」时, 停止凭坐标解释, 改成「在场景里画出判据」**: 孤立一只盘(其它全 `visible=false`, 定式 `const keep=new Set([pan]); pan.traverse(o=>keep.add(o)); S.scene.children.forEach(c=>{if(!keep.has(c)&&!c.isLight) c.visible=false});` 外加把模块组一起加进 `keep`; 用完按记录还原) → 在**盘内沿边界、盘口高度**叠 4 条 10mm 宽的亮色条带(洋红最显眼, 3mm 在整幅图里只有 1~2px 看不见) → `canvas_sink` 抓图 → PIL 裁该盘区域放大 → `vision_analyze` 问「是否全部在色带框内」。这一步把「我认为在里面」变成一张他自己能看的证据图, 也顺手证伪自己的读数。交付这条时把图片绝对路径给他。
6. 🔴 **先排两个非几何原因, 再动几何**: ① **他能报出「具体第几槽」= 搬运件**, 不是几何缺陷 —— 规划按槽序取件, 运行时恰有一件被吸起停在正取的那一槽上方 50mm, 而静态缺陷不会只挑一个槽。判据: 读 `#stat` 的步号(如 `R 步6/24 上料`)与他说槽号对得上就是它; 静态缺陷的特征是「整排 / 固定一只」且刷新后仍在原处。② 页面是旧的 —— 给页面加**构建戳**(`v<N> · <本次改动名>` 写在左上角状态区), 让他刷新后读一下戳, 戳不对就是浏览器缓存(`Ctrl+Shift+R`), 别在已修好的代码上改第四轮。
   确认是搬运件后的交付口径: 一句话说清「吸住→垂直抬 50mm 是你定的安全高度, 运行中左右臂各挂一件」+ 规划里的自检(抬升段正好 +50、水平位移只在槽面 +50 层), 不要去改几何。
7. 🔴 **同一缺陷返工到第三轮仍无法复现时用 `clarify` 让他指认**(哪一侧/哪一只盘/靠哪条边), 一次问答就定位方向; 连续盲改三轮会被当成没听懂问题, 比给一张证据图 + 一个提问更慢。

## 播放动作序列时「盘里的件消失了/只剩一件伸出来」= 行方向弄错轴

静态场景由 python 排件、播放态由前端 `panSlotWorld()` 重算世界坐标，两边很容易**排在不同轴上**：方盘 rot_z=90° 时，件必须沿**盘的局部 X（长边 315）**排，再按 rz 转到世界 —— `lx=-n*pt/2+mW/2+k*pt; x=g.x+lx*c; y=g.y+lx*s`。若错写成沿局部 Y 排（`-ly*s, +ly*c`），12 件会被塞成一条横穿短边（220）的直线：超出盘壁、又贴着盘沿，屏幕上就是「件全没了，只剩一个突出」。

验收（不能只看截图）：播放中点一下，取盘内件世界坐标——正确时是一列（x 恒定、y 等距，间距=节距），且与静态行完全重合；错误时 x 也等距、y 恒定。

## 编号/标签画在工件表面

- `PlaneGeometry` 法线本来就是 +Z（朝上），**不要再 `rotation.x=-π/2`**，否则平面立起来、藏在件中间看不见。
- 载体组有 rot_z（如方盘 90°）时，外面套一个 `wrap.rotation.z=-rz`，字才在世界系正读。
- 面上贴字（几十 mm 的件、默认视角十几像素）**要浅底 + 细边 + 深色数字**；纯描边字会糊成一团认不出。字号按客户要求压小也别小于件宽的 1/5。

## 「空盘上架 / 满盘上桌」这类整盘搬运

- 整盘是 `kind:'pan'` 步，`pan:{id, from, to}` + 6 个 waypoint（approach/pick/lift/over/place/retreat）；盘心 = 法兰 − toolLen，所以 plan 的 `tool_len` 用 **81.6 + 盘高/2**（如 40 高的方盘 = 101.6），不是模块的 86.6。
- 盘里的件不会自动跟走：`placeMods()` 开头就 `if(o.kind!=='mod') return`，对整盘步**根本不进循环**。跟随逻辑必须放在 `setMods()`/`finishSide()` 里，否则搬完只剩空盘，件原地留着（实测：盘到位了但桌面 0 个模块）。
- 抓件归属用固定偏移对位：件心 = 盘心 + 盘高/2 - 件高/2 - 4（本地 Z≈11），判据用 `|dz-11|<=8`；用容差 45mm 会把上下相邻那只盘的件一起拽走（架顶 8 层盘 40 一层，非常容易误抓）。
- 架子车中层位（levels_z[1]）比桌面低 315mm，先算跟臂展的余量再报可做。

## tray 盘「擺滿」口径

一个 tray 30 槽 (3排×10), 两只方盘只给 24 件 —— 剩下的 6 槽必须另有来源。`plan_payload()` 的 load 步第 25..30 个已经就是「架顶补盘 → 桌上方盘 → tray」的模型 (`pan_xyz`=桌盘位, `pan_xyz_src`=架顶盘位, `k` 从 0 重数)，不用自造几何：取 `mods[24:30]` 就是补满那一步。

注意 `pan_xyz`+`k` 是页面找件 mesh 的 key：如果 25..30 直接用桌盘位 + k=0..5，就会跟 1..6 指到同一只件（已经搬进 tray 了），所以必须带上 `pan_xyz_src`（架顶盘），页面优先按 `mod_id` 找件。

## 「视觉引导」要单独成一步, 不要藏在动作序列里

客户口径: 上料 = 视觉引导 (定位/编号) + 上料 (搬件)。拆开后:

- 视觉引导是**只读**步: 不动臂, 只扫 (一条竖直青色扫描面带过桌面) + 逐盘亮起编号 + 左侧列出识别到的位姿 (方盘中心 + Rz + 件数 / 料盘中心 + 槽数 / 模块总数)。
- 列表数据源用**场景里的对象** (`PANBY_ID` / `TRAYS` + group.position/rotation.z), 不要去读 `TASK.pans` —— 页面里那个全局的键名不一定是 `pans`, 拿错了会“识别到 0 只”。
- 叠放的料盘 (`TRAYS`) 同一 x,y 有多层 (5 层 × 2 位 = 10 个条目), 必须按 (x,y) 去重再报数, 否则“料盘 10 只”。
- 上料的动作清单不要再把扫描当“动作1”混进来: 表头写清「位姿来自 ① 视觉引导」, 行号按本侧顺序 01..N 重数。

## 只读步 (视觉引导/扫描) 绝不调 resetItems()

坑: 页面加载时 `applyPlan()` 就把全流程 plan 装进 SIDES (每侧 400+ 件, 含 unload 段)。此时 `resetItems()` → `placeMods(sd,0,0)` 会把 **unload 项摆到 tray 槽位**, 桌面凭空多出上百个模块把原盘盖住 — 客户一眼看到就是“你怎么加了那么多光模块”。

只读步只允许动: 标签/编号 sprite、扫描光带、左侧清单、状态行。要“回到上料前”只能由真正的动作步 (摆盘/换盘) 自己做 reset。验收判据: 点只读步前后, 桌面区域的件数必须相等 (扫 `isGroup && 4个mesh子节点` 分组计数)。

## 整盘搬运: 件必须跟着盘走 (两套判据)

`panKids()` 按盘心附近的件去认领, 但方盘和料盘尺寸差很多, 不能共用一套窗口:

- 方盘 315×230: `hx=170, hy=175, |dz-11|<=8` (件心固定高 11mm, 不能抖上下层)
- 料盘 545×380 装 30 件: `hx=290, hy=200, dz in [-2,12]`; 而且 `setMods` 里要一并触发 (`kind==='pan'||kind==='tray'`)

漏掉料盘那一组 → 盘搬到车上、30 件留在桌上。验收: 搬完后数车上区域内的件数 = 槽数×盘数。

## 臂展不够时: 抓盘边, 不要抓盘心

车顶盘心在 x=1300, 臂展 ~1100 → 直接抓盘心 IK 残差 **127mm** (废)。把吸盘作用点放到盘心 −200mm (`GRIP_OFF=200`, 盘子往目标那边悬出去), 腕部只到 1100 → 残差 **0.7mm**。
盘是刚体, 偏距抓取物理上成立 (吸盘直径 ⌀15–50 远小于盘), 但别偏到重心得靠气密捧住。

## 「件已上到够不到的车/架」这类清空步

件搬到蓝色小车顶之后 (x=1300) 机械臂搆不到, 不要再排「逐件吸回」的 IK 计划 —— 客户只要求「被清空」。
做法: 纯前端 `clear` 动作 —— 按小车 tray footprint 筛 mesh, 按 1.2s 总时长分批 `visible=false`, 状态行报 `n/N 件已取走`。
判据: 前后总件数守恒 (`visible+hidden` 不变), 车上可见件归 0。

## 反复换盘: 垛层必须按实时位置算 (三个坑)

1. **不能每次 reset 到 home**: `resetItems()` 里把 `PANS/TRAYS` 全量拉回 `userData.home` 会让上一轮换盘搬过的盘全部回原位, 垛层白算。
   正确: 只摆「本步规划里的盘」(`inPlan`), 它们的起点用 `o.from` (就是规划时的真实位置)。
2. **中层垛高 = 已堆几层 × 40**: 目标 `z = -295 + n*40` (n = 该列中层层内盘数); 上限 7 层 (再高碰上层板)。
3. **架顶取「当前最上面那只」**: 按列筛 `z>=0` 后取 max z, 不要用静态 payload 的 lvl7 —— 换过一轮后 lvl7 已经在桌面上了。

只能搬「空盘上架」: 盘内件数 >0 就拒绝并提示先摆盘, 否则会把满盘塞进中层。

页面把搬盘动作直接报给服务端 (`mv=id@from>to;…`), 服务端只做 wps+IK —— 物流由页面按实时状态定。

## /space/list 清单页排版坑 (两条)

1. **`td.dm{white-space:nowrap}` + 长尺寸字符串会把整张表撑出屏**（其他列被挤到 1 字宽、行高炸开到几百 px，看着像“前两条坏了”）。长说明一律截断 + `title` 悬浮看全文，并用 `table-layout:fixed` + `<colgroup>` 固定列宽。
2. 要固定在清单最前的条目：`ITEMS` 顺序即显示顺序（无需额外排序），再加 `tr.pin` 高亮就会置顶；改完 `systemctl restart zmax-space-8888`，用 `?` 列表页 headless 截图 + `list.json` 两处一起对顺序。

## HMI 界面图进 PPT / 交付件 (三条实操)

1. **出图用 `?figure=1`（免登录）**: `?figure=1&pane=ov|flw|ctl|cfg` 直接出对应页，`&demo=<步>` 先跳步再截图，这样生产指标显示真实读数（实测 298 件 / 880 UPH / 4.09 s）而不是待机横线。
2. **snap 版 chromium 的 `--screenshot` 必须写 `$HOME` 下的绝对路径**，写 `/tmp/x.png` 会报 `written to file` 但文件不存在（snap 沙箱），且 WebGL 要加 `--enable-unsafe-swiftshader` 才渲染。
3. **多窗口 HMI 别整页截**: 16:9 里 1fr+148px 的行布局会让两个小窗只剩一条。要么把窗口拉高到 2048×1700 再裁，要么（推荐）**一窗一图分别出**（canvas 直出 `toDataURL` + cap_srv，或 `?cam=topcam|top` 单画面截），PPT 里平铺三张，观感与可读性都比整页截图好。

## HMI 多画面 (场景 / 顶视相机 / 俯视) 的四个坑

1. **iframe 里的 canvas 会变成扁带**: 场景页 `#stage{height:calc(100vh-46px)}` 优先于 embed 的 `inset:0`, 内嵌后 canvas 只剩 76px (aspect 5) → 画面缩成一小团。修: `body.embed #stage{inset:0;height:auto!important;width:auto!important}`, 并在 iframe load 后再补两次 `contentWindow.dispatchEvent(new Event('resize'))`。
2. **重场景别在 HTML 里直接写 src**: 3 个场景 iframe 会把宿主页 load 事件拖住 (工具导航直接超时)。改成 `data-src` + `window.addEventListener('load', ...)` 后再错峰挂载 (120/900/1700ms)。
3. **侧窗用 `?lite=1`**: 场景页 `lite=1` 跳过 plan.json/ik.json (1.3MB), 只进静态几何; 主窗仍拉全量。
4. **点哪个放大只能改 grid-area, 不要搬 DOM**: 移动 iframe 节点会重载页面。`click → .big 加 grid-area:1/1/2/3, 其余按顺序落 2/1/3/2 与 2/2/3/3`; 小窗上盖一层 `.catcher` 拦点击 (iframe 吃不到外层事件), 大窗去掉该层保留拖拽。

## HMI 实时生产指标 (UPH/节拍) 的两个坑

1. **id 不能与总览重名**: `#kUph` / `#kCt` 在总览卡片里已存在, 作业流程页再写同名 `id` 时 `querySelector` 只命中第一个, 数字写进了看不见的卡 (表现: 大字显示「—」但副行已更新)。卡名加后缀 (`kUphL`/`kCtL`)。
2. **节拍口径用 plan 的 `t_s`, 不要用播放时间×倍速**: 动画时长按 300mm/s 算且不含定位/吸放固定时, 拿它反推会虚高 (实测 2.6s/件 → 1378 UPH)。正确: 把已完成步的 `steps[i].t_s` 累加 = 机器时间, 件数 = 已完成 `kind==='mod'` 步数 × 2 (双臂并行只取一侧), `ct=t_s/p`, `UPH=3600/ct` → 实测 4.05~4.13s/件 ≈ 872~888 UPH, 与配置1 的 880 对得上。

## 重跑「摆盘」必须由视觉状态驱动 (两个坑)

客户反复点同一个按钮往下接 (摆盘→换盘→再摆盘), 静态 plan 会错在两处:

1. **件身份错了**: plan 里写死 `r_R_tab0_0..11`, 但换盘后桌上方盘里是架顶盘搬来的件 (`r_R_rack0l7_k`)。再摆盘会去“搬”已经坐在 tray 里的旧件 —— 动画看正常, 实际没动真实源件。
   做法: 页面把关态扫描结果报给服务端 —— `src=<id>@<盘>:<k>;…` (只报真在桌面方盘里的可见件), 服务端按这个池排步。
2. **槽位重复**: 按静态序列摆会往已有件的槽里再压一件。做法: 页面算 30 位占位掩码 `occ=R:<hex>,L:<hex>` 传过去, 服务端过滤 `slot.rc ∈ busy` 并报空槽数。

槽序用蛇形 (r0 正扫 → r1 反扫 → r2 正扫), 每槽挑“离它最近的源件”。

🔴 **视觉检查要画出来, 不能只写成状态文本**: 给 tray 每个槽铺一张 `PlaneGeometry(140,33)` 平贴槽面 (z=槽面+4), 已占绿 `0x22c55e` / 空槽青 `0x22d3ee`, 抓图前停 ~1.4s 再清掉。客户说「你要用视觉看一下当前的槽位」时要的是能看到的判据图, 不是一句话。

🔴 **没东西可摆时必须说「下一步做哪步」, 不许静默不动**: 空点击一次, 客户会判定「看不到光模块 / 按钮坏了」。按状态分支给原因: 盘不在桌面位 → 先做下车; 方盘 0 件 → 先做换盘; 两只 tray 都满 → 先做上车。

## 「隐藏件」= 已离场, 任何搬用路径必须复活

清空/下车这类步用 `visible=false` 表示件被取走 (件数守恒靠 `visible+hidden`)。之后凡是把这些件重新搬上来的路径, 都必须在画它的时候 `mesh.visible=true` —— 放在 `placeMods()` 的每帧循环里和 `finishSide()` 落位处各一句。
漏了这一句的现象非常难判: 状态行报「已摆 N 件」、坐标全对、件数也对, 但盘子里一个件都看不见 —— 客户只会说「接着摆放, 怎么看不到 tray 盘的光模块」。
同时: 占位/在位扫描只认可见件, 所以隐藏过的槽不算已占 (语义正确, 别为了「看起来有件」把它们算成占位)。

## 件的 position 是局部坐标 (盘组子节点)

播完一条序列前, 件 mesh 挂在盘组下 (父组带平移+90° 旋转) ⇒ `m.position` **不是世界坐标**, 用它判占位/在位会把 24 件数成 12 件。
一律用 `m.getWorldPosition(v)`; 页面只在播放开始时 `scene.attach()` 把件挂回 scene。

## 自定义 mod 步必须带 pan_xyz

页面的 `buildItems()` 第一句就是 `const off=[st.mod.xyz[0]-st.pan_xyz[0], ...]` —— 自己拼的倒盘/摆盘 mod 步如果只给 `slot/mod/dst_pan_id/k` 而不给 `pan_xyz`, 直接报
`Cannot read properties of undefined (reading '0')`, 且是在点按钮时才炸。

口径: `pan_xyz` = **目标盘中心** (于是 `off` 就是件在目标盘里的局部偏移), `dst_pan_id`+`k` 给页面每帧用 `panSlotWorld()` 现算落点, `slot.id` = 源料盘 id (让件从料盘里出来)。

## 倒盘 (料盘→方盘) 的容量账

一?? 一只 tray 30 槽, 方盘 12 槽 —— 30 件回不到 2 只方盘 (24)。做法: 12 → 盘 A, 12 → 盘 B, 剩 6 → **架顶那只被「补盘」摸空 6 槽的盘** (它正好空 6 格, 也伸得到)。
排计划时直接用 `task_plan()` 的 24 步 + `fill_plan()` 的 6 步反着走, 件 id / tray 槽位都是现成的, 不要重算几何。

## 页面「导出 Excel」按钮 (带甘特/统计表)

需求: 工位场景页要能一键导出统计 Excel。

做法(已验证):
1. 统计模块独立成 `tools/space_xxx_uph.py`, 只依赖 `plan_payload()` + openpyxl, 暴露 `build_bytes() -> (bytes, 文件名, stats)`。数据必须从 plan 现算, 不许手抄数字。
2. `space_server.py` 加路由 `/<page>/export.xlsx`, 用模块级 `class _UphCache:` 存 data/name/t; 120s 内命中缓存, 冷启 2~3s。响应头 `Content-Disposition: attachment; filename=...; filename*=UTF-8''<quote(name)>` 否则中文名会乱码。
3. 页面按钮: `addEventListener('click')` 必须写在**顶层**——塞进别的 `catch{}` 里会静默失效(点了没反应, 也不报错)。点击后先改文案+`disabled`, 再 `a.href=...; a.click()`。
4. 服务用 `/usr/bin/python3` 时, openpyxl 要用 `sudo apt-get install -y python3-openpyxl` 装(该解释器**没有 pip**); 用 `python3 -m pip install` 装到的是 hermes 自带 python, 服务里 import 照样失败。验收要用 `systemctl cat` 看 ExecStart 的解释器, 再 `/usr/bin/python3 -c 'import openpyxl'` 复核。
5. 甘特图用「着色网格」比原生图表可靠: 行=任务, 列=时间格(0.25s/1s/10s), 命中格填色。openpyxl 的 stacked bar 偏移法在 100+ 行时无法阅读, 且 LibreOffice 转 PDF 会错位。

验收: `curl -o f.xlsx` 后 openpyxl 回读 (sheet 名单+关键单元格), 浏览器里 `element.click()` 检查按钮文案是否变 `生成中…`。

## 节拍/UPH 测算 (目标值 / 控制值两套口径)

1. **先把预算拆开算**, 不要直接抬速度: `批次时长 = N×单件 + 换盘次数×换盘 + 托盘次数×托盘`。180 件批次里每步固定 2.4s 就吃掉一半时长, 单件 4.71s 时即使换盘为 0 也到不了 800/h —— 先算这条, 再谈提速。
2. 杠杆排序: **每步固定时间(夹爪开合+对位)** > 换盘 > 平移速度。换盘行程 ~960mm 且是示教位、无精度要求 ⇒ 速度与固定时间可以单独设, 是唯一能单项砍 30% 的动作。
3. 参数按动作类型分开, 且**单一真源放页面模块顶部** (`SPD_MM_S` / `FIX_S` 两个 dict; `t_of(wps, kind)` 必须传 kind, 否则换盘套用模块参数)。plan.json、页面播放、Excel 导出全部 import 这一份, 不许各写一套数字。
4. 🔴 **老板开口就是「控制在 XXX」时是给定结果倒推参数, 不是解释为什么达不到**: 由 `单件节拍 = 3600 / 目标纯抓放UPH` 反解 `固定时间 = 单件 − 移动段`; 再由 `目标含换盘UPH × 批次时长 = N×单件 + 换盘次数×X + 托盘次数×Y` 反解换盘单次时间。倒推出的参数要能讲成一句人话(如「每步 5.54s = 夹爪开合 + 视觉对位 + 安全确认」)并写明「真机实测标定后才成立」。
5. **同表给出理论口径做对照**, 并标死「只能当上限, 不作对外口径」。只报控制值会被当理论值追打, 只报理论值又与他给的数不符 ⇒ 两列并排、各标用途。
6. 🔴 **上料/下料必须结构对称, 两段时长精确相等** —— 单件节拍相同远远不够: 每段的换盘/托盘次数也必须一样(如各 30 次换盘 + 6 次托盘), 否则下料天然低几件, 会被直接判「不对称 / 没压到位」。建规划时就让每只方盘都走「满盘进 → 装 12 件 → 空盘出」, 不许前几只盘免换盘; 托盘上料先放第 1 只(共 6 加)与下料拆 6 只对齐。判据: `{round(sum(t_s), 2) for 侧 in sides for 段 in (上料, 下料)}` 只能有**一个**元素。
7. 🔴 **控制口径用「标准动作时间」, 不让几何距离参与计时**: 单件 7.6595s(移动 2.12 + 夹爪/视觉/安全确认 5.54) / 换盘 2.72s / 托盘 2.07s 三个常数 → 左右臂 × 上下料四段严格相等。按距离算时长时每步 `round(…,2)` 的舍入会让两段差 0.01s, 在 `round(,1)` 的表格里显示成 1472.3 与 1472.4 —— 用户一眼就是「不一样」。几何只用于位姿与行程列。
8. 🔴 **对称规划的两个静默丢步坑**: ① `if n_back >= LIMIT: break` 写在「满盘→存货位」**之前** ⇒ 最后一只盘的出库步被吃掉(29 次换盘 vs 30 次), 收工判断要放在该步之后; ② 起始盘写成 `if pi >= 2:` 免换盘 ⇒ 少 4 个换盘步; ③ 按「盘已经在位就不发这一步」去重(`abs(from-to) < 0.5` 跳过)⇒ 又少一步。改完先数 `n_pan / n_tray`, 数不对时 UPH 一定错, 但看着很合理。
9. 提速前后用**同一批 waypoint 重算**基线, 不另造几何, 提升幅度才可信。
10. Excel 里单次时间/百分比**不能×2**(双臂), 只有件数/时长/UPH/次数能×2; 计数按单臂取 `side='R'`, 否则会出现 52 次换盘这种翻倍错。

工作簿的页面结构、openpyxl 坑、转 PDF 逐页目检的验收循环见 `references/uph-excel-export.md`。

## 摆盘 UPH 三配置 (客户定死的对外控制值)

| 配置 | 单件 | 纯抓放单臂 | 单臂 | 双臂 |
|---|---|---|---|---|
| 配置1 标准 | 7.6595s | 470 | 440 | 880 |
| 配置2 加翻面 | 10.387s (+2.727) | 347 | 330 | 660 |
| 配置3 慢速抓散热片 | 15.478s (+7.818) | 233 | 225 | 450 |

共用: 每段 180 件 + 30 次换盘 (2.72s) + 6 次托盘 (2.07s) = 附加 94.02s; 上料/下料/左右臂四段严格相等。

- 🔴 **客户给目标 UPH 是反解, 不是拍脑袋**: `单件 = (180/(目标UPH/2)*3600 − 附加)/180`。反解出的差额**拆成可标定项**(翻面 1.5s + 复检 1.23s; 慢速垂直段 2×1.75s + 视觉 2.5s + 力控贴合 1.82s), **最后一项取残差**, 保证加总精确等于单件; 表里逐项写秒数并注明「真机实测标定后才成立」。
- 🔴 **三配置必须在「UPH总览」第一页就并列可见**(指标行 × 配置1/2/3 × 单臂/双臂 六列), 另开一张「三配置UPH」放动作构成/产能换算/柱图。只放到第二个 sheet 会被退回来问「配置2 配置3呢？」。
- 六列表填法: 逐件量(单件节拍/单件有效节拍)只在单臂列填数、双臂列填 `—`; 批量量(件数/时长/UPH)双臂填 ×2; **「批次时长(min)」双臂与单臂相同**(并行), 不要 ×2。
- 额外动作这类长文本放最后一列「说明」并 wrap, 别塞进窄数值列 —— 会被截成半句。
- 每段 50mm 短动作只有 0.25s, 拆解表的平移段须写 `单件 − 1.0 − 固定`, 否则加总超出单件(踩过)。
- 逐步明细别拆「移动/固定」两列: 标准节拍模型下固定时间随行程变化, 看着像数字掉了; 就给「行程 + 标准节拍 + 累计」。
- 上料/下料要求「时长严格一样」时, 结构先对称(各 30 换盘 + 6 托盘), 再让三段都用标准动作时间(单件/换盘/托盘), 四段时长才真相等。

## 导出接口必须禁缓存

`/<page>/export.xlsx` 响应不写 `Cache-Control: no-store, no-cache, must-revalidate` + 按钮 href 不带 `?ts=Date.now()`, 浏览器直接回上一次的包 —— 新 sheet 明明已生成, 用户打开旧文件就会说「excel 里没有」。改完导出内容后一律顺手重启服务 + 带时间戳 curl 验证文件内有新 sheet, 并在回复里提醒他看文件名时间戳。

🔴 **他手里的文件常是几轮前的, 且他分不出来**: 同一交付件被反复下载/转发到飞书, 文件名时间戳他不看。除了禁缓存, 还要在**表头写死一行「本文件含 配置1/2/3 · 生成 <时间>」**(绿色小字), 让他打开就知道版本; 回复里同时给最新文件的绝对路径 + 时间 + 关键单元格取值(如「含移动方盘那行就是 440/880/330/660/225/450」), 别只说"已经加了"。

## 把 Visio/线框图做成可点 HMI (嵌 3D 场景)

被问「之前做的 HMI 哪去了」时先报四处位置, 不要重建: 页面模块 `tools/space_tray_hmi_page.py`、在线 `/space/tray/hmi`、桌面图标 `~/Desktop/Z-MAX-HMI.desktop`、全屏启动脚本 `~/bin/zmax_hmi_fullscreen.sh` (chromium `--app` 无浏览器边框 + 独立 profile)。它和 `/space/tray/scene` 是两个页: HMI 是外壳(导航/作业流程/配置/KPI), 场景页是被 iframe 进去的那块。

- 页面 `tools/space_tray_hmi_page.py` + 路由 `/space/tray/hmi`, 场景用 `?hmi=1` 内嵌 (`body.embed` 隐掉工具栏/清单/状态条, 背景改深色与面板同色)。
- **切页不能 `display:none`**: 被隐掉的 iframe 会被浏览器节流 rAF, 动画就停; 用 `.pane{position:absolute;inset:0}` 叠放, 总览永远保持显示, 其他页用不透明背景盖在上面。
- 每个控制块标「已接/预留」徽标: 本工位只有机械臂可真驱 (改 iframe 内 FK 关节角 q), 吸盘/夹爪/变距无执行机构就只记事件, 不能假装动作。
- 场景页对外提供 `__S.setArmQ/resetArm/armQ/armTcp/stepInfo/play/frameAge/animStep`; HMI 用 `setInterval(300ms)` 轮询 `stepInfo()` 得出工序高亮/KPI, 不重算节拍。
- 嵌入页冷启动要 5–20s (plan+ik.json 745KB), iframe 里 ik 拉取失败要重试 3 次 + HMI 侧 9s 未就绪自动重载一次。

### 「配置选择」页加机种/工艺主数据表

- 🔴 **整表要能一次看全, 不要塞进固定高度的小滚动框**: 先写 `max-height:330px;overflow:auto` 时 11 行只露 5 行, 客户第一眼就是「怎么就这几行?」。定式: 表格 `max-height:none;overflow:visible`, 让外层 `.pane{overflow:auto}` 整页滚, 表头 `position:sticky;top:0` 仍可留。
- 一个机种带多个型号变体(`GEN2 AWS` / `GEN2 OSFP112 DR8`)时, 变体写**机种名下的小字第二行**(蓝灰 11px), 不要丢掉、也不要挤进同一行把列撑宽。
- 状态类取值用色标加重音: 散热片=橙 / 平顶=青、翻转180=黄 / 不翻转=绿、目标状态=浅蓝; 表尾补一行口径说明(哪类翻转、哪类不翻转、目标统一什么) —— 客户会把这张表当工艺口径查。
- 验收: `document.querySelectorAll('table.mt tbody tr').length === 11` 且 `#p-cfg.scrollHeight > clientHeight`(整页可滚), 再滚到底截图确认最后一行不截断、不压字。

### 「作业流程」页的固定口径: 上料/下料各五步 + 生产指标

这张页的内容是客户定死的, 改动时照抄文字, 不要自拟工序名:

- 上料: ① 取方盘 → ② 吸取并上料 → ③ 满 Tray 盘 → ④ 换盘 → ⑤ 完成
- 下料: ① 取 Tray 盘 → ② 吸取并下料 → ③ 满方盘 → ④ 换盘 → ⑤ 完成
- 下半部分「生产指标」三块: 产量 3600 个 / UPH (Unit per hour) 900 个/小时 / 生产节拍 4 秒/个

- 两行各五张卡 + `▶` 分隔 (`.flow{display:flex}` 内插 `.arrow{flex:0 0 12px}`), 行首用「上料/下料」色标徽标区分两条流。
- 当前工序高亮由 `procOf(info)` 映射到 0..4: `pan` 且 what 不含「回」= 取盘 / `mod` = 吸取 / `tray` = 满盘 / `pan` 含「回」= 换盘 / `done` = 完成; 再按 `info.phase==='unload'` 决定高亮上料行还是下料行 (`lu0..lu4` / `ld0..ld4`), 按钮文案 `#kProc` 也从同一条映射取。
- 生产指标卡是大字**口径表**, 不跟实时数联动; 实时步号/件数单独放底部一行 `.liveline` (步 N/总 · 动作 · 上料/下料 · 已完成 N 件 + 进度条)。两者混在一张卡里会被要求拆开。

### 改 pane 结构后必查「JS 还在写哪个 id」

删掉一个卡片/表格后, 初始化函数里残留的 `$('#id').textContent=…` 会抛 `Cannot set properties of null`, 而且**boot 顺序里它后面的 render 与按钮绑定全部不执行** —— 现象是页面大半正常 (静态 HTML 全在)、某几个按钮点了毫无反应、`js_errors` 只有一条**消息为空**的 exception。

- 落笔前 `grep -n "'#[a-zA-Z]*'" <页面>.py` 把每个 `$('#…')` 的 id 与 HTML 对一遍: 删掉的 id 要么一起删赋值, 要么改成 `const e=$('#x'); if(e) e.textContent=…`。
- 判据不看截图: `browser_console` 里逐个 `try{renderXxx()}catch(e){e.message}` 跑初始化函数, 谁的 message 里带 `null` 就是它 (静态区块渲染正常 ≠ 页面健康, 初始化没跑完按钮就绑不上)。

### 同局域网怎么访问 (被问「别人怎么打开」)

- `127.0.0.1` 只对本机有效; 给别人一律换成本机局域网 IP (`hostname -I` 第一个): `http://<ip>:8888/space/tray/hmi`。
- 逐条核三件事: `ss -ltnp | grep 8888` 必须是 `0.0.0.0:8888` (不是 127.0.0.1)、`sudo ufw status` 为 inactive、自己 `curl` 该 IP 的路径回 200。
- WiFi 是 DHCP ⇒ IP 会变; 对方打不开时先让他 `ping` 再 telnet 端口, 不要先怀疑页面。
- 这些页没有登录鉴权, 同网段谁都能点; 交付时一句说清「HMI 上的按钮只作用于 3D 演示场景, 不下发真机」。

### 站内帮助文档 + 实拍配图 + 导出 PDF

- 帮助不是页面列表复述: 顶栏 `? 帮助` 开文档抽屉(左目录锚点 + 右正文), 每节按「这个界面干什么 → 元素含义表 → 怎么操作 → 真件/预留口径」写; `Esc`/右上关闭, `?help=1` 直开, 滚动时目录跟随高亮。
- 配图必须是**页面真渲染**, 不手画、不存旧截图: 给页面加 `?figure=1`(免登录 + 隐藏 header/footer/nav/aside 只留内容区)、`?print=1`(只渲染文档)、`?pane=`/`?demo=`(定位界面 / seek 到某步) 三个模式, 用 headless chromium 截图与打印; 工序关系、产能对比这类派生图用内联 SVG(矢量、可打印)。
- 🔴 **隐藏顶栏底栏后截图只剩一条窄条**: `#app` 的 `grid-template-rows:54px 1fr 64px` 仍占三行, 隐掉首末块后 main 落进 54px 那行被裁 ⇒ 同时写 `body.figure #app{grid-template-rows:1fr}`。
- 🔴 **打印整页发黑 / 末页黑底**: 深色主题写在 `html` 上, 而 `body.print html` 永远匹配不到(html 不是 body 的后代) ⇒ 打印时往 html 加类 `html.printing{background:#fff}` 并补 `@media print{html,body{background:#fff}}`。
- 🔴 **PDF 只出一页**: 抽屉容器带 `overflow:hidden` 时不可分页, 内容全挤进首页并被裁 ⇒ 打印样式把 `#help/.doc/.body/.ct` 统一 `overflow:visible;height:auto;display:block`, 再给 `table/figure/svg/.callout` 加 `break-inside:avoid`。
- 🔴 **白纸上浅色 SVG 文字看不见**: 给图表底层铺一块深色 `rect`(与截图同为深底), 不要靠改文字色去兼顾两套主题。
- 🔴 **PDF 里配图是碎图标**: 页面引用的图必须先有路由 —— `/space/<p>/fig/<name>.png` 与 `help.pdf` 各一条分支, 按源码 mtime 判缓存(冷 ~15s、热 0), 响应 `Content-Disposition: attachment`。
- 生成走 `chromium --headless=new --print-to-pdf --no-pdf-header-footer` 打开 `?print=1`; 配图用 `--screenshot` + `--run-all-compositor-stages-before-draw`, 截完用 PIL 裁掉与角落同色的下/右空白, 面板类配图留白太多会显得没内容。
- 🔴 **交付前先预热生成物**: 页面/场景源码一改, 配图与 PDF 全部按 mtime 失效, 用户第一次打开帮助会同时拉起 4 个 headless chromium(实测瞬时 2400% CPU, 风扇当场起来) ⇒ 交付前自己 `curl -o /dev/null …/fig/<name>.png` 与 `…/help.pdf` 各打一次, 把 mtime 刷到最新再发链接; 顺手 `ls -l --time-style=+%H:%M` 确认四张图都是本次生成(有一张停在旧时间就是那次没跑成)。

完整配方(chrome flags、打印 CSS 全段、参数解析、PIL 去白边、路由代码、逐页验收)见 `references/hmi-help-and-pdf.md`。

## 模块位置必须状态驱动 (禁止挂父级)

- 模块挂到盘/料盘 group 下再每帧 `mountTo` 重算局部坐标, 会出现「盘一动模块就悬空/钉在世界坐标」; 换成每帧按当前步 + 盘/料盘**实时位姿**直接算世界坐标 (`placeMods`), 状态只有 源盘内 / 目标内 / 行程中(沿 wps 插值跟 TCP) 三种。
- 方盘槽位偏移取真源: 沿方盘长边 12 个、间距 = **模块宽 + `GAP_PAN`**、局部 z = `-H/2+floor+modH/2`; 料盘槽位 z 用 `盘z+1` (坐在 2mm 底板上, 顶面与盘沿齐平)。
- 🔴 **`GAP_PAN` 是取舍旋钮, 不是越大越好**: 315 长盘 / 305 内净 / 12×22.58=271 ⇒ 缝 0 时整排 271、离壁 17mm, 但 12 条绿拉环并成**一条 271 长的整绿带**, 客户会报「有一个绿色模块突出很长」; 缝 2.0 时节距 24.58、整排 295、离壁只剩 5mm, 12 个拉环才数得出来。二者不可兼得 —— 默认取 2.0 并把离壁余量一起报出来, 别退回 0。
- 🔴 **`GAP_PAN` 一处定义、四处同源**: 场景 JSON 的桌面盘 `mods`、架子车盘 `_mods_of`、规划器的 `mod_xyz`(取料点)、客户端 `panSlotWorld`(每帧状态驱动) 用的是同一个节距 —— 只改 Python 不改 JS(或反之), 规划去抓的位置和画出来的位置差半格, 播放时吸盘落偏、放回后模块与槽错位。改完 `curl …/scene` 与 `curl …/task_ik.json` 各一次(缓存按 mtime 失效)再目检。
- 🔴 **被问「方盘里怎么都有一个绿色模块突出很长、伸到盘外」先量再改**: ① 12 个模块若按「间距 = 模块宽」紧挨着排, 12 条绿拉环会并成一条 271mm 的整绿带, 远看就是一个超长模块 ⇒ 节距加 `GAP_PAN` 留缝(见上)后就是 12 块分开的; ② 方盘 40 深、模块坐盘底(比盘沿低 31mm), 斜视投影会把盘底的东西推到盘沿外约 40mm —— **看着在外, 实测在内**。取证一次说清: `scene.traverse` 收 `userData.kind==='pan'` 的组 + 4 个 mesh 子的组(这是模块的签名, 盘自己是 5 mesh + 2 LineSegments), 逐件比 `|dx|/|dy|` 与盘内壁半宽(315×230×40 的盘旋转 90° 后内腔 305(Y)×220(X), 12 件占 289×150 ⇒ 离壁 ~8mm), 报「N 盘 M 件, 最大偏移 x mm」。别答「没问题」三个字, 也别只改渲染 —— 先给数, 再给为什么看着像伸出, 最后给出改法与代价(加缝后整排变长、离壁更近)。
- 大段替换页面代码时先 `grep -c "function tick"`: 播放循环 `tick()` 容易被连同旧函数一起删掉, 现象是「按了播放但步数一直是 1」。
- 🔴 **python 切片删块后要回读「被删区间里声明的常量」**: 按锚点 `s[i:j]` 换掉一段 JS 时, 紧跟锚点后面的尺寸常量(`FL/FLD/OVL/OVW/OVH/CUPT/CUPL/CUPD`)会跟着一起没, 而 `node --check` 只查语法、查不出未声明标识符 ⇒ 页面照样 200、`js_errors` 一条都没有、canvas 全白/状态行停在「—」。判据是页面句柄: `browser_console` 里 `typeof window.__S` 为 `undefined` 就是运行期 ReferenceError。定式: 删块后 `grep -n "const "` 对一遍被删区间, 并在 console 读一次句柄再截图。

## 3D 场景页必须限帧 (CPU / 风扇)

- rAF 60fps 满速重绘 1700+ mesh, 一个开着的场景页就吃掉一个核的 20~30%; 用户开着 HMI 再加上其它页, 少数核心满频 ⇒ 包温顶到 95°C+、风扇不停。渲染函数统一走节流:
  ```js
  const _RL={t:0, fps:30};
  function draw(force){
    const now=performance.now();
    if(!force && document.hidden) return;          // 切走/最小化不画
    if(!force && now-_RL.t < 1000/_RL.fps-1) return;
    _RL.t=now; renderer.render(scene,cam); PLAY.lastDraw=now;
  }
  window.__FPS=v=>{ if(v) _RL.fps=Math.max(1,Math.min(60,v)); return _RL.fps; };   // 自查/临时提帧
  ```
  状态推进仍在 rAF 里按 dt 走(动画时长不受影响), 只把**绘制**限到 30fps; `draw(true)` 留给切视图/导出 PNG 这类必须立刻出图的地方。`PLAY.lastDraw` 继续喂给 `frameAge()`, 所以帧龄读数还是真的(30fps ⇒ ~0.03s)。
- 改完这类"顺手重写一大段"的补丁, 先看服务吐的字节里有没有新代码: `curl -s '…/scene?v=N' | grep -c '_RL'` 为 0 就是没重启服务, 别在旧代码上查为什么没生效。

## 「给我一个能双击打开的 HTML」= 单文件离线导出

- 🔴 **先说明局限再交付**: 摆盘/换盘这类**服务端现算**的功能离线只对第一遍有效(用内嵌快照), 按实时垛层的第二遍会不准; 纯前端动作(播动画/编号/清空)照常能点 —— 一句话讲清, 别等他点第二次才发现。
- 三步: `three.module.js` 转 data URL 内联 → 各 JSON 塞成 `EMB` 常量 → 在**所有页面脚本之前**拦 `window.fetch`, 按文件名返回 `new Response(JSON.stringify(EMB[k]))`, 页面业务代码一行不改。
- 内嵌 JSON 必须 `json.dumps(...).replace("</", "<\\/")`, 否则内容里的 `</script>` 会截断文档。
- 验收走 `file://`: `browser_navigate` + `browser_console` 读件数(`visible+hidden` 守恒)/按钮数/`js_errors`=0, 再点一个纯前端按钮看步号推进。

完整配方(库内联/fetch 拦截层/坑)见 `references/standalone-html-export.md`。

## URL 参数

所有 SPEC 数值都能被 query 覆盖(float 解析失败用默认)，现场改尺寸不用改代码; JSON 在 `/space/<name>.json`。

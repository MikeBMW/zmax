---
name: space-blueprint-pages
description: Use when 在 8888 space 加/改三视图页、场景页或 /space/plan 规划服务。
---

# 8888 space 图纸页工程

## When to Use

- 新建/改 `/space/*` 三视图/体素/特征图/权重页、场景页、`/space/plan`。
- 页面异常(黑屏/缺件/清单少行):查代码/缓存/服务。
- 深度: state-space → `references/state-space-service-hooks.md`; 数据空间 → `references/unified-dataspace-bus.md`; 6D 位姿/航点 → `references/tray-scene-waypoint-overlay.md`; URDF 网格 → `references/urdf-mesh-arm-three-view.md`; 其他 refs: mod-page/tray-scene-racks-modules/flip-load-green/tray-scene-safe-arm-motion/model-module-compare-page.md; restart8888/索引json别名。
- 从真实场景尺寸设计夹爪/工装并出三视图页 → `references/three-view-page-from-requirements.md`。
- 从复合三视图页拆出单独变体页(只画某一种模块/颜色) → `references/derived-variant-page.md`。

一个 stdlib HTTP 服务承载 `/space/*` 页,每页一模块,几何在 `SPEC`。

**场景页 UI 极简**：只留动作/视图/导出/上报/Excel/安全通道/录制回放；无倍速/全流程/复位/侧栏；删按钮同步删 onclick。**标题只写短服务名**；title/h1/ITEMS/模型总览同改并同步550C。

## 资源登记与巡检（每个 /space 页/服务都要做）

- 新/改 `/space/*` 页登记 `ITEMS` + `/space/{key}.json`，`space_resource_scan.py` 0 告警。**新条目置顶 ITEMS[0]+★**（插同类旁=没进清单）；用户说“链接给我 / 放到 list 里”时，改既有条目也要把它移到 `ITEMS[0]` 并加 ★，只原位改文案用户会认为没进清单；`/space/`、`/space/list.json`、`/agent/catalog.json` 同源，catalog 直取 ITEMS 不用 manifest 快照。
- 场景页 `#stat` 文案 ≤~45 汉字（72 等宽），CSS `max-width:min(560px,calc(100vw - 400px)); white-space:normal; overflow-wrap:anywhere; line-height:1.45` 自动换行，别写成横跨整屏的长句。真实 YOLO 视觉引导、`/space/plan` task_plan 服务、安全层/精准落槽分层与看门狗口径见 `references/scene-yolo-precision.md`。

## 场景页播放不变量 (必读)

改 `space_tray_scene_page.py` 的播放/停止/碰撞/同步前，先读 `references/scene-playback-runtime.md`。四条硬规则：

- 「▶ 播放全流程」在调用 `runVision()` 前清空旧 `PLAN_RUN/PLAN_RUN_IK` 并递增 `PLAY_TOK`，异步等待后核对代次；否则旧计划会抢跑新扫描，把件叠到已占槽位触发碰撞急停。
- 「■ 停止」/急停把 `CARRY` 中的件退回 `mesh.userData.home`，禁止竖直丢掉（会砸在已摆件上叠件）。
- 碰撞判据只判已落稳的件（跳过 `CARRY` 与最近 250ms 仍在移动的件）；修复重叠用 `checkCollisions(true)` 自愈并把件退回 home。
- 播放看门狗判「无进展」用 draw 实际写入的 `PLAY.lastDraw`，绝不能用 `PLAY.lastT` 当计时器兼哨兵（重置为 0 会永久锁死）；超 6s 直接强制推一帧（dt≈60ms）并重挂 rAF，rAF 链仍用 `PLAY.gen` 防双循环。详见 `references/scene-playback-runtime.md`。
- 料盘/方盘/模块的落位 z 按「盘心 z + T/2 - mH/2」算，槽格线贴盘沿；服务端 `_slot_xyz`、页面 `_side_plan`、页面运行时 `traySlotWorld()` 三处必须同步，改 z 后同步改 `modCounts()`/`reindexMods()` 的判件高度范围（详见 `references/scene-playback-runtime.md`）。
- 「🛡 安全通道」按钮/逐步骤叠加渲染、统一求解器、按需 `draw(true)`、slot_xyz 三处公式、视觉引导位姿口径与验证手法见 `references/scene-playback-runtime.md` 的「安全通道叠加渲染」「视觉引导位姿口径」节。
- ① 视觉引导已接真实 YOLO：页面离屏渲近/远 2 帧 → `POST /space/tray/scene/yolo_vision` → `gui-venv311` 子进程跑 `models/yolo_tray_mod3d_pose.pt` → 4 角点 PnP+已知平面约束 Z → 14mm 内归槽生成 src/occ → 冻结计划；不再直接读场景 truth（truth 只用于相机几何/槽位编号对齐）。离屏渲染前必须 `renderer.setPixelRatio(1)`，否则 DPR=2 时画布 1920×1440 与 K 的 960×720 错位，检测 box 全归不成槽。详见 `references/scene-playback-runtime.md` 的「视觉引导位姿口径（场景页，已接真实 YOLO）」节。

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
  同理 `pgrep -f "<脚本名> <参数>" | xargs -r kill` 也命中你自己这条命令行(实测把自己 SIGTERM 掉、退出码 -15/143); 杀后台任务一律用已知 pid。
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

## 摆盘场景页: 三个卡死/看不见的真因 (2026-12-12 实测)

- **件「放进去就看不见」** = 三处槽位 z 公式各写各的且都把件埋进 10mm 厚盘板: `plan_payload().slot_xyz` 旧 `+(T-mH)/2`=0(全埋)、`traySlotWorld` 旧 `+1.0`、`_slot_xyz` 旧 `+1.0`。正确口径统一为 `盘心 + 盘厚/2 + 半模块高` (=15mm), 件坐在盘面上; 改完必须重算全部 IK(放件高度 +10mm)。
- **方盘里的件看不见** = 件比盘口低 4mm + 盘壁不透明 ⇒ 任何斜视角都是空盘。盘壁改半透明 `opacity 0.34, depthWrite:false, DoubleSide`, 盘底保持实心。
- **点一下转半天/页面「卡住」** = 缓存 mtime < 源码 mtime 就在 HTTP 请求里现解 IK (实测单请求 6m08s, 5112 点)。规则: 有缓存就发, 过期只打日志, 刷新走 `tools/space_tray_scene_rebuild_ik.py`(全量 100s)。IK 快路也不能加「行程小」条件: 方盘↔料盘 150~215° 换向是真行程, 加了就每点穷搜(288 点 60s→3.5s)。
- **摆盘每次点击带 `?occ&n&src&t=Date.now()`**: 服务端必须按 occ/n/src 落盘缓存(同状态再点 0.8ms), 否则每点现解 288 点。

### 架子车/换盘布局
- 架子车不能外移 (试 225mm: 架顶满盘 z=300、取盘点离基座 1246mm ≈ 臂展极限 → IK 残差 93mm 够不到; 外移 160mm 才 2.6mm 但包络 88 处违反)。
- 正解是中屠抬高: `space_rack_page.SPEC.levels` `[120,435,750]` → `[120,650,750]` (板面 -315 → -100), 两摧间距 `st_gap` 60 → 150 (夹爪要下到两摧中间取盘, 60mm 时腕部包络 -1.3mm)。实测换盘: 台面 +125 / 方盘 +32~54 / 0 违例 / 残差 0.4mm。
- 页面 `handoverMoves()` 里中层 z 和两摧 x **不能写死** (曾 `MIDZ=-295`、`c===0?255:545`): 间距一改就报“架顶第1摧已空”, 满盘不送回桌面, 桌面方盘计数变 0。要从 `D.rack.levels_z[1]+PAN_H/2` 和实时盘位 `colX` 聚类取。

### 盘/料盘"自己飞"(换盘·上车·下车不用臂)
- 件不是盘/料盘的子物体 (建场时 mountTo 失败就退化成 scene 子节点) ⇒ 盘飞走时件会留在原地: 必须按"同一位移"一起插值搬。
- 件归属不能用固定窗口 (±130/±180) — 两盘相邻/上下叠 40mm 时会拱邻居的件。用**归一化距离最近判给唯一容器**, 并且 z 判据要写死"容器顶面 + 层高"的绝对位置: 盘 dz=11、tol=6 (上下层差 40 闻得开); 料盘 dz=15、tol=10。
- 换盘后"件↔盘"索引还指旧位置: 跑 reindexMods() 按件真实位置重建 MODBY/MODBY_ID, 并且**把料盘里的件排除**(料盘边沿与桌面方盘沿贴死, 不排会把 tray 的件当成盘里的)。
- 服务端 task.json 按静态场景排槽位, 换过盘就对不上 → 会把件往已占槽位放 (两件重合 = 碰撞报警)。正确做法: 换盘后置 PANS_MOVED, 上料改走页面实时计划 (liveLoadPlan: 源=现在真在桌面方盘里的件, 目标=料盘真空槽), IK 用页面自带 ikSolve 就地解 (6 个点/侧秒级)。
- 实时计划的 step 里必须带 pan_xyz + k (buildItems 按这个查件) 和顶层 n (playPlan/tick 靠它计数, 缺了就是"(undefined 步)"不动)。

### 下车/换车 口径 (每边 6→5, 不是整埛飞)
- 桌面 tray 每侧**只 1 只**: payload 里的 `trays[].stacks.levels` 写成 6 会让场景在桌面上建出 6 层叠盘 → 下车一边 6 个全飞。桌面 1 层, 6 层备料埛只建在红车上。
- ⑥ 下车 = 每边从红车备料埛取**最上层 1 只** (`stacks[side].pop()` → 6→5), 飞到桌面空位后 `rehomeTray()` 改判成桌面托盘 (脱车体 / 登 TRAYBY_ID+TRAYS)。不能整埛搬。
- 红车绕 Z 转 180° ⇒ 局部 y 符号翻转: **R 侧 = 局部 +300**, 写死 -300 会把 R/L 全搞反 (下车把 R 的盘飞到 L 位)。
- ④ 上车后必须 `adoptKids()` 把件 attach 到盘上 (盘再挂到车): 件是 scene 子物体时, 车开走了件还留在站台, 下一只盘飞过去会把它们一路拖到桌面 (实测空盘回桌面带了 21 件)。
- `flyMoves` 里要跳过"已经是该盘子物体"的件, 否则 attach 之后会再被插值一次 (双重位移)。

### ① 视觉引导 = 计划唯一来源, ② 上料 = 只执行
- ② 不允许自己重算/改槽位/换源: ① 把本轮计划 (服务端按实时 occ+n+src 排定, 含 IK) 冻结成 `PLAN_RUN/PLAN_RUN_IK`, 面板逐件列出起点→终点; ② 只 `applyPlan(PLAN_RUN, PLAN_RUN_IK)`。
- 状态一变 (换盘/上车/下车/复位) 就 `PLAN_RUN=null`, 让用户重新 ① 出计划; ② 无计划时提示"先点①", 不自己偷偷重建。
- **取件限定在桌面方盘**: 架子车顶层板面与桌面同高 (z=0) ⇒ 只按 z≈20 过滤会把架子车上的盘当桌面盘, 臂会跑到架子车上去抓。必须同时卡 x/y 范围 (|x-650|<330, |y-250|<790); 架子车在 y≈-825。
- 桌面方盘空了就 0 步并明说"不会去架子车取", 不能回退到其他盘源。

### “页面又卡住了”先查三件事 (别先怪浏览器缓存)
- ① 看 `⚠ 碰撞 N 对`: 碰撞急停把**所有按钮**都挡了 (ESTOP gate), 用户感受就是卡死。急停横幅里必须有「↺ 解除急停 (复位场景)」按钮, 不能让用户自己找第 20 个按钮。
- ② 看 `上报画面` 的 JSON (`zmax_data/screenshots/tray_scene_*.json`): 里面有 build / cnt / stat / play —— build 对得上就不是缓存问题。报错/在飞请求/报警原文都要顺手塞进 payload 与 3s 心跳 (`/space/tray/scene/beat`)。
- ③ 件数对不上先别猜: 看板分桶必须自洽 (方盘 + 料盘 + 架子车 + 隐藏 + 其他 = 总件), 且**读之前等 1.6s**让 refresh 跑一拍, 否则拿到的是一拍前的旧值。

### 件↔步骤绑定必须唯一 (步骤重指同一只件 = 同槽叠两件 = 碰撞)
- 步骤解析件: `st.mod_id` / `盘位+k` 在**换盘、重排、reindex 之后会错位**。先用计划里的**实测坐标**找最近件 (≤40mm 候选, 按距离排序), 再用 id/k 兑底。
- 并强制**一只件只能被一个步骤占用** (`USED` set): 否则相邻件会被两只步同时选中 → 少搬一件 (料盘 29/30) 或一槽叠两件 (碰撞报警)。

### 全局重力约束 (老倪硬要求: 脱开吸盘后只能下降, 不能横向)
- 症状: "本应放 r1 的件放下后自己飞到 r3"。根因不在运动, 在**每帧重写坐标**: 已放完的件被 `traySlotWorld(o.rc)` 重新算位置, 而 `o.rc` 在换盘/重排/索引偏移后会与机械臂实际放的位置不一致 ⇒ 件被瞬间横向拽到另一行。
- 口径: 件放完**即锁定** (记录释放瞬间 x/y), 之后只允许 z 下降; 未轮到的件一个坐标不写。
- 实现 `gravityGuard()` (50ms): 对带 `_rel` 的件 x/y 锁死、`z=Math.min(z, rel.z)` (不许上升)、每帧向支撑面下落 (`supportZAt` = 料盘面 z+10 / 方盘底 z+H/2-mh/2-4), 到面即停; 被吸盘重新接管时 `delete mesh.userData._rel`。
- 验证口径: 上料后料盘里的件 z **全部等于 15** (盘面 5 + 10), 行分布应 10/10/4 (蛇形), 不是 8/8/8; 任何 z>15 の悬浮件都是 bug。

### 碰撞报警 / 重力约束 / 现场取证 —— 细则看 `references/collision-and-live-observability.md`
永远生效的三条 (不遵守就是"又卡住了"):
1. **在途件豁免碰撞** (夹爪不在碰撞模型里), 但每帧只在帧起点清一次 `CARRY` 集合。
2. **沉到支撑面以下的件抬回盘面** —— 这是穿模修复, 不是"上升"; 不做就每 250ms 重报、ESTOP 永久自锁。
3. **急停横幅自带「↺ 解除急停」按钮**; 卡住先读碰撞报警, 别先怪浏览器缓存。

用户说卡住/碰撞时, 先读页面心跳现场 (页面每 3s `Image()` 回传 `/space/tray/scene/beat?d=...`):
`curl -s 'http://127.0.0.1:8888/space/tray/scene/beat' | head -c 400` —— 里面有 build / 停在第几步 / 报警原文坐标。

### 上料计划口径已定案 (别再回退到页面实时计划)
**计划唯一来源 = ① 视觉引导时冻结的服务端 `task.json` (实时 occ+n+src)**, ② 上料只执行 `PLAN_RUN`。
页面侧的 `liveLoadPlan` / `retargetLoadSlots` 方案**已废弃, 不要再启用** (换盘后槽位口径仍对不上, 会往已占槽位放)。
步骤↔件的绑定必须**唯一**: 先按计划里的实测坐标找最近的件 (阈值放宽到 40mm), 已被前面步骤占用过的件不能再选 —— 否则两只步指到同一只件, 一个槽叠两件=碰撞、另一个槽空="少一件"。

### 盘内件"跟着盘走"(摩擦) 的正确写法
- 老倪硬要求: 在 tray/空盘里的件跟盘一起走 (有摩擦), 但件在盘内不得横向移动, 只能降到盘面。
- **错法 (我踩过)**: 放完就把件 `container.attach(mesh)` reparent 进盘 —— 件的世界/局部坐标口径立刻乱掉, 后续 placeMods 写世界坐标时全部错位, 表现为「上料只进了 1 件, 其余 40 多件飘在空中又被重力掉回方盘」。
- **对法 (相对锚, 不 reparent)**: 释放时记 `{g:容器, ox/oy:件世界−容器世界(x,y), oz:竖直偏移, floor:盘面}`; 守卫每帧 `target = 容器世界 + (ox,oy,oz)`, `oz` 只减不增、低于 floor 直接抬到 floor (修穿模)。容器飞/车开, 件自然跟。
- **上车的顺序必须是先粘后飞**: `adoptKids()`(件挂盘) 必须在 `flyMoves()` **之前**调, 否则盘飞走了件留在桌面 —— 这正是用户报的「tray 上车了但盘里的件没动」。
- 验收口径: 直接数「距 tray 中心 ±(282,198,45) 内的件」= 24 只/盘; 不是看看板文字。

### 全局自由落体 (件不能悬空) —— 三道口子都要堵
只给“放完的件”加重力不够 —— 实际看到悬空的是这三类:
1. **夹爪里那只**: 急停/■停止/播完时件被留在半空。必须在 `emergencyStop()` / `bStop.onclick` / `allDone` 三处调 `dropCarried()` (给锚后放掉)。
2. **无支撑面可找**: `supportOf` 只查盘/料盘 ⇒ 落在台面/架子车层板上的件被判"无支撑"永远悬着。必须补 `planeSupport()`: 台面世界 z=0 + 架子车三层 `levels=[120,650,750]` (世界 z = pos.z+L-750)。
3. **从来没记过锚的件** (旧逻辑放下的、或者盘被搬走时的孤儿): 加 250ms 全局扇扫 —— 不在 CARRY、无 `_rel`、`pz - 支撑面 > 1.5mm` ⇒ `releasedSet()` 交给重力, 竖直落到支撑面。
- 验收口径: 遍历 432 件，算“到最近支撑面的间隙”，`gap>3mm` 计数必须是 **0**（卡顿前的瞬时帧除外）。

### 位姿引导必须带高度 (z), 且放置点要悬空
- 槽位 3D 坐标必须用**盘的世界位姿**算: `g.getWorldPosition()` + 局部槽偏移, z = `盘世界z + T/2 + mH/2`。用 `g.position` 会错 —— 盘被挂到车上后 position 是局部坐标。
- 每个 step 的 wps 必须是: `approach = 件 z+50` / `pick = 件 z` / `lift = +50` / `over = 槽位 z+50` / `place = 槽位 z+10 (悬空放开)` / `retreat = 槽位 z+60`。`over` 不能用取件高度 `wz+50`, 否则转移高度与目标无关。
- 面板要逐件列 `起点(x,y,z) → 终点(x,y,z)`。
- 陷阱: `supportOf()` 兑底到平面支撑 (`planeSupport`) 时返回的对象**没有 `g` 字段** ⇒ `sup.g.getWorldPosition()` 直接抛 `Cannot read properties of undefined`, 整个播放循环死在中间 = 用户报的「卡住」。兑底面必须走单独分支 (`{x,y,z}` 世界锁定)。

### 旧演示规划必须封死 ("> 播放全流程")
- 症状: 用户点全流程后「光模块多出来一个」+ 碰撞急停。真因不是重复建模 (`makeModule` 只有一处), 而是旧 432 步演示规划把件塞进**已满的方盘** ⇒ 那个盘 13 件 (看着像多一个) ⇒ 重叠急停。
- 口径: 任何入口都必须走「按实时占用规划」那条链; 旧演示规划 (槽位/净空已过期) 不得可达。
- 链式按钮的坑: `await runVision(); await runTask();` 会竞态 —— `runVision` 内部有 setTimeout/await, 返回时 `PLAN_RUN` 可能还没落定 ⇒ ② 被空计划守卫拦住, 面板却显示“已冻结”。正确做法: 醒式等 `for(...40) await sleep(300)` 直到 `PLAN_RUN` 非空再调第二步。
- 验收: 点完全流程后 `总件` 必须严格 = 432, 而且逐盘件数不得超 12。

### “一直吸不走” = ① 急停闸仍 true, ② 被静默拦住
- 现场取证: `/space/tray/scene/beat` 的 `estop` 字段。用户看到“点了没反应/吸不走”时, 先看这里 —— 十有八九 `estop:true` 且 `stat` 已被 ① 的文案覆盖 ⇒ ② 的拒绝提示根本看不到。
- 急停不能变死锁: `checkCollisions` 每次跑完, 如果 `hits.length===0 && ESTOP` ⇒ 自动解除 + 隐藏红条。重叠已被重力/穿模修复解决时, 再让用户去点「复位场景」就是白耗时间。
- 另一个真坑: “悬空件入锚”的全局扇扫会抢正在搬的件 (吸盘刚抬起 2mm 就被锚回盘面 = 看着像吸不住)。必须加**悬空且静止 ≥1.2s** 才入锚 (`HOVT` 计时), 并在 `CARRY.add()` 时清掉该计时。

## 排版坑(改版常踩)

### 臂包络检查口径 (台面/方盘 ≥ 20mm)
- `clearance()` 只算中心线到台面的高度, **不减连杆半径**; 要算真净空必须按段半径 `[58,50,42,34,26,16]` 减。只算中心线会得到“+12.9mm 好像没事”, 减半径后实际 -21mm(穿台面)。
- 方盘按 OBB (315×230×40, 旋转 90° 后世界半尺 115×157.5) 算 2D 距离 + z 区间; **正在服务那只盘 + 末端一段要排除** (夹爪必须伸进盘口取件)。
- 取盘姿态整体 +20mm (`PICK_LIFT`) 能把台面净空 12.9 → 121.3。
- 下探到架子车中层 (z=-295/-315, 比台面低 315) **在本布局下无解**: 前臂必须越过桌面边缘往下, 台面 -19.2mm、方盘 -24.4mm 无论怎么走都消不掉; 把落点往外推只会撞上 IK 极限。只能改布局(架子车外移 / 中层抬到台面下 80 内 / 空盘改上小车), 别指望再调路径。
- 🔴 **“空盘放回刚腾出的架顶槽位”这个改法不能用**: 架顶那只槽位正被要拿的满盘占着, 落下来就是两盘同坐标、各 12 件重合 ⇒ 碰撞急停。可用的是“空盘先上中层让位”这个**顺序**。
- 🔴 **搬盘顺序不能反**: `空盘让位 → 满盘落位` 反了会让满盘落在还在原位的空盘同一坐标, 件-件重合触发急停——这类“碰撞了”先查搬盘步序, 再查路径。
- 🔴 **外侧绕入的落点不能推太远**: 推到架子车外侧 265mm 时 IK **残差 97mm** (臂够不到, 画了条到不了的线, 页面照样播); 收到台面投影外 60mm, 残差回 0.5mm。验收一律看 `残差 max`, 不看“画面上没报错”。

### 碰撞约束: 2D OBB 分离轴 + 急停 (不能用轴对齐近似)
- 件 149.7×22.58×10 会随盘旋转; 用固定 `|dx|<149.7 && |dy|<22.58` 的轴对齐判据在架顶 32 盘区大量误报 (17 对)。必须取 `matrixWorld` 算 Z 旋转角做 SAT (4 条轴), 允许 0.6mm 贴边公差。
- 检测到重合且 `PLAY.on` ⇒ `emergencyStop()`: `PLAY.on=false` + 冻结当前姿态 (不回 q0) + 红条 + `ESTOP=true` 拦住后续按钮, 解除只走 ↺ 复位场景。
- **搬盘路径必须“抬到过顶 → 高处平移 → 垂直落下” (8 点)**: 旧版 6 点把水平段放在“目的高度+50”上, 桌面↔架顶高度差大时那段斜线会穿过旁边盘, 盘内 12 件与别人的件真重合。`ztr = max(src,dst)+170`, 改后必须重算 ik/handover/task 三份缓存。

### 料盘 r/c 编号必须从“最靠观察者那排”开始
- `_snake()` 里 `for r in sorted(rows)` 会把 r 小的先填; 旧 `r1` 对应 x 最小(离臂最近、画面上最远)那排, 而老倪看画面最靠近他的是 x 最大那排 ⇒ 计划写 r1c7, 他看见“r3 在涨”。
- 修法: 蛇形改成 `sorted(rows, reverse=True)`(r 大=x 大 先填), 标签用 `nX - rc[0]`; 两处 plan(`task_plan`/`task_plan2`)都要改, 否则 `ts` 不在作用域 (NameError) 或标签不一致。
- 改完必须 **删 `space_tray_scene_task_ik*.json`** 重算: 缓存 key 只有 (occ,n,src), 不含代码版本, 旧 IK 会把臂送到镜像槽位。
- 🔴 **不要在三维场景里贴 `r1/r2/r3` 行号 Sprite (曾按这条加过, 后来被要求删掉)**: 行列编号只出现在清单/计划文本里 (`r1c1` 这种), 场景上贴标签既挡盘面又会被判"乱"。现行口径是**不显示**; 真要恢复必须 payload/构建/复位/文档四处同改, 别只加构建那一段。
  删除时只删构建块里那个 `for` 循环 (`mkLabel` 帮助函数留着, 别处可能用), 验收用
  `scene.traverse` 数 `userData.role==='rowLabel'` 必须为 0 且场景对象总数不变 —— 光看截图分不清「删了」和「被盘面挡住」。

### 件“消失”的真因: 未轮到的件不要每帧按源盘 id 重算坐标
`placeMods` 旧写法: 对 `o.i > si` (未轮到) 的件用 `panSlotWorld(o.srcPanId,o.k)` 重算并写回。盘被 ③换盘 搬走后, 那个 id 对应的盘已不在原位 ⇒ 12 个件被整组画到别处, 桌面方盘看着“件没了”。**未轮到的件一律不动**(只 `visible=true` 后 return)。
另加看门狗 `healMods()` (700ms): 件跑到 x∉[-400,1800]/y∉[-1700,2300]/z∉[-60,900] 之外就按 `userData.home` 归位并 `draw(true)`; 实测把件扔到 (9999,9999,9999) 1 秒内回到原位。

### 老倪的硬约束: 不许自动改视角 / 不许自动刷新页面
- `setView()` 保留为空实现, 真实现改名 `setViewRaw()`, 只有视图按钮/初始化调用; 流程里残留的 `setView('iso'/'top')` 自然变成 no-op。
- 禁用 `location.reload()`: “复位场景”必须原地复位 —— 件重新 `mountTo()` 回各自方盘(按 `pan_xyz` 找盘)、方盘回 `stack_pos`、料盘回 `[650,50,5]/[650,450,5]`、车回停车位、臂回 q0、`ROUNDTASK=null`、`draw(true)`。
- 复位不碰相机: yaw/pitch/dist 全程不变(实测 -52°/26°/6880 三个时刻一致)。
- 旧对象引用要存到**块外**的 `let` (`ORIG_TRAY`), 在 tray 构建块内 `const` 声明会块级作用域丢失 (`ORIG_TRAY is not defined`)。

### 新按钮先查 id 是否被占用
页面已有一排视图按钮 `bReset`(视图复位)/`bFull` 等; 新功能复用同名 id 时, 后执行的 `getElementById(...).onclick=` 会**静默覆盖**前者(我的“复位场景”曾变成“切回轴测”)。新 id 一律加功能后缀 (`bResetScene`)。

### 页面是「按需重绘」：程序化移动必须自己 draw(true)
`draw(force)` 才 `renderer.render()`；没有持续 rAF 循环。用 setTimeout/await 直接改 `group.position`(换车、滑车、复位)**画面不会动**——数据和截图 md5 完全不变，看起来像“功能没生效”。每帧 `draw(true)` 后再 `requestAnimationFrame`。

### buildCart 的相机立柱局部 CL 必须是 0
旧式 `CL=(s.camY||250)-(pos[1]||0)` 里 `s.camY=1400`，会把立柱推到车外 1150mm 悬在地板上(看起来像“红车没相机 + 地上多根柱子”)。立柱应装车顶正中(`local y=0`)，两侧 tray 在 `y=∓300`。

### 一台车变多台(备车)的做法
同一 `buildCart(pos,180,true,palette,{W:1000,noPad:true})` 再调一次换 palette；tray 用 `TRAYS[0].group.clone(true)` 挂到每台车 `group` 上(local `y=∓300`)，并把 `cart.trays={R,L}` 记进对象。换车时 `TRAYBY_ID['R_tray1']=新车.trays.R` 重定向，⑥下车 就会把新车上的空盘搬回桌面；旧车的盘用 `group.attach()` 挂上随车开走。

### 薄件堆叠(6 层 tray 这类): 层间必须有可见分界, 且整垛挂在载具下

- 10mm 厚的盘贴死叠 6 层 = 一块 60mm 实心块, 画面上数不出一层 ⇒ **每层盘底加一圈更宽更浅的「裙边」**(比盘大 5mm、厚 1.6mm, 浅灰 `0xb9c4cf`), 叠后侧缘出现 6 条分层线才数得清。
- 堆叠件必须 `cart.group.add()` 挂成载具**子物体**: 换车/整台开走时整垛跟着走(实测换车后仍 6 层不丢层); `cart.stack=[…]` 存各层, `cart.trays.R` 指向**最上层**(后续取备盘拿的是顶层那只)。
- 报层数用坐标, 不用截图: `cart.stack.map(c=>c.getWorldPosition(...).z)` = `5/15/25/35/45/55`。
- 一句说清没做的部分: 「⑥ 下车」目前是把桌面那只空盘放回原位, 不会从堆叠里取一层 —— 要「下单时从垛顶取新盘」得另接。

摆盘场景页（8888 `/space/tray/scene`）的操作口径、件位 z 公式、“看不见”三步定位、逐件计划格式 → `references/tray-scene-ops.md`。

料盘槽位 z 的三种错口径 / 现行「坐在盘面上」口径 / 探查步骤见 `references/tray-slot-z-convention.md`。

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

更省事的一条: 点页面自己的 **「导出 PNG」** 按钮, 文件落 `~/Downloads/<页名>.png`（同名再导会变 `<页名> (1).png`, 按 mtime 取最新那个）, 直接 `vision_analyze` 该文件 —— 它就是 canvas 自己的像素, 不受截图合成器影响。给臂摆姿势验证穿桌时同理: `seekStep(k)` **只挪模块不动臂**, 臂姿只由播放循环(`play(true,32)` + rAF 里读到目标步再 `play(false)`)更新, 摆完再导图。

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
- 🔴 **页面模块脚本里的函数在 console 里拿不到**(`roundQuery is not defined` / `stepInfo` 只能经 `window.__S` 访问): ES module 作用域不挂到 window。验收要么读 DOM(`#stat` / `#seqList` 的 innerText, 状态行本身就是最全的判据), 要么先把要用的函数挂进 `window.__S` —— 别在 console 里直接调内部函数失败就误判成「功能没实现」。
- 🔴 **`browser_click` 的 ref 在页面重载后失效**(报 `Unknown ref: eN`, 且此时 `document.title` 为空说明会话已回到空白页): 重载/跳转后必须重新 snapshot 取 ref, 或改为按 id / 读 `#stat` 驱动验证。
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
- 🔴 **「件坐在盘面上(看得见)」与「托盘向上叠」是互斥的两个口径, 交付前先定死一个**: 叠放要求模块顶面与盘面齐平 (`slot.z = tray.z + (T-mH)/2`, 凸出就穿模第二只), 视觉验收要求件明显高于盘面 (`tray.z + T/2 + mH/2`, 与盘壁半透明配套)。本工位现行口径是**后者**(单盘摆在桌面、客户要看得到件); 一旦要演「6 只 tray 叠满」, 必须三处同式改回齐平口径并重算 IK, 不能两套并存 —— 并存的表现就是「摆盘时件看不见 / 叠盘时穿模」。
  加盘步 = 先摆在目标位 +150mm 再降下, 第 2..N 只初始 `visible=false` 到那一步才显形。
- 收尾断言写进交付: 落槽 N/N、可见托盘数 = 层数、空盘存放列各几只、架顶剩几只(全部 `scene.traverse` 数位置, 不看截图)。
- 🔴 **加第二类载具/架子车先算容量再画**: 引用已有页 SPEC(`space_rack_page.SPEC`: 600×450×750, 层板**顶面** 120/435/750 相对地面,
  立柱 30、脚轮 φ75), 落位口径写「台面与桌面同高」⇒ 组 `position.z = -H`、层板画在 SPEC 高度上; 与桌边贴 50mm。
  摆件前先按**旋转后投影**算容量: 盘 315×230 在 600×450 架面上只能 2 只(2×230=460≤600) ⇒ 单层 6 只; 层间净高 315 ÷ 盘高 40 = 7 只/层。
  需求数量放不进时**一行给算式 + 折中**(如「架顶 2 组 × 8 只叠放」), 别硬塞或默默减数。
- 🔴 **回退几何要同批改派生文案与两个清单列**: 卡片里「取料层/节拍/可达/件数」这类派生句子、`ITEMS` 的**关键尺寸**列
  和**几何结构**列(两列都写了尺寸, 只改一列会留半截旧描述) 一起改; 节拍/可达/落位误差是重跑后的实测值, 不能沿用上一版数字。

### 🔴 臂「穿进桌子底下」: 先查 waypoint 符号, 再查 IK 有没有姿态/净空约束

两个独立真因, 都要查, 缺一个就只修一半:

- ① **规划点 z 本身在台面以下**: 拆盘写成 `off=+150 if add else -150` ⇒ `hi = 层位−150 = −193mm`，「提到层位上方」变成「压到台面以下」, 整条臂只能钻桌去够它。判据: `plan['sides'][*]['steps'][*]['wps'][*]['xyz'][2] < 0` 非空即中。加/拆盘都应是 `hi = tv[2] + 150`。
- ② **只约束位置的单初值 CCD 会解出「腕翻转、工具轴朝上」**: 实测某一 place 点 `tilt 136.8°`、关节链最低点在台面下 **178mm**, 而位置残差只有 0.3mm —— 它自己认为完美收敛。
- 修法: 目标 = 法兰在 `xyz + 工具长·ẑ`、工具轴朝下(零空间对齐) → 6D DLS 收残差 → 位置 CCD 多初值兜底; **候选按 `clear` 否决**(关节链在台面足迹内低于台面即拒), 每个 kf 落 `tilt_deg` + `clear` 两个数。快路必留(warm start 通过就 1ms 收), 否则 5000 waypoint 的 `ik.json` 要算到分钟级。
- 交付判据表(必报, 不然"看着对"不算): 每侧 `残差 max / tilt 中位·p90·max / 台面足迹内最低点 / 低于台面的采样点数`。实测修前 48/144 点穿桌、最低 −178mm; 修后 288 点 0 穿桌、最低 +91.5mm(= 吸嘴正停在槽面)。全量重算一条命令: `python3 tools/space_tray_scene_rebuild_ik.py`。
- **260mm 长工具在行程边缘做不到"竖直"**: 目标 x≈815、臂展约 800 时, 法兰要再抬 260 就出界, 只能歪着够(tilt 20~35°)。如实说物理限制, 把「盘往里挪 100mm / 臂座前移到桌沿」作为布局选项给他, 不许放宽判据或让臂"差一点也就算到了"。
- 重算缓存后按 **curl 字节数** 判服务是否已用新解(应等于新文件、且带 `tilt_deg`/`clear`); 页面刷新即生效; 但 `plan` 文案与导出 Excel 走进程内模块, 要重启服务才对齐 —— 别只改 JSON 就宣布全好了。

细解(waypoint 字段、CCD 阻尼/轴序 `parent.R·rpy·axis`、帧间插值、夹持跟随、堆叠派生字段、把 space/rack 当第二类载具的容量算式、几何回退收尾清单、落位可达性与整件换盘编排)见
`references/scene-composition-page.md` §9/§10/§11/§12/§13。
逐帧验证脚本(世界坐标游离件采样器、mesh 身份/重覆引用检查、跳到第 k 步、倍速按钮、收尾断言清单)见 `references/scene-animation-verify.md`;
同一文件的 §7/§8 = **浏览器驱动纪律** (一条 eval 只做一件事, 超时会把页面打回 `about:blank`) 与 **容器件数/悬空/末态守恒三条现场断言** (含“±165 不能用来数方盘”)。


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

## 操作端画面取证的三个常备装置 (他说「看不见」而我这边正常)

同一份代码我这边导出图有件、他屏幕上没有 —— 这种分歧不要靠对话猜, 页面里常备三件东西, 一轮定位:

1. **构建戳由服务端按源码 mtime 注入**, 手写常量(改一次忘改一次)会漂到比实际部署更晚/更早, 反而误导。`space_server.py` 出页时 `html.replace("__BUILD__", mtime + " (部署)")`, 页面底栏显示 —— 他刷新后读一眼就知道是不是缓存的旧页面。
2. **常驻件数看板**: 面板里一行「桌面方盘 R24/L24 (共48) · 桌面料盘 R/L · 已清空/隐藏 N · 场景总件 M」, 700ms 重算一次(按区域数 mesh, 用世界坐标)。它把「数据没了 / 画不出来 / 件已经搬走了」三种情况一次分开。
3. **「📤 上报画面」按钮**: 把 `renderer.domElement.toDataURL()` + 看板文字 + 视角 + 播放步号 + 窗口尺寸 POST 到服务端, 落 `zmax_data/screenshots/<page>_<ts>.png/.json`, 我直接读**他看到的那一帧**。

判读顺序: 看板数字对而画面空 ⇒ 渲染(遮挡/透明度/视角), 读他上报的图; 看板数字也是 0 ⇒ 件真的被搬走/隐藏了(这时先问操作顺序, 多半是上一步的必然结果); 读不到看板 ⇒ 旧页面。

配方(服务端 `do_POST` 代码、页面按钮、`os`/`time` 被 do_GET 局部变量遮蔽的坑、绿色像素占比对比法)见 `references/operator-frame-forensics.md`。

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
6. 🔴 **贴出来的坐标/件数/顺序样例必须是探针原样输出, 不许自己写「看起来合理」的值**: 解释槽序、逐件计划这类内容时, 手写示例行(如「[r1c1] (485,-119)」)在客户眼里就是实测数据, 一旦与真实输出差半格, 后面所有数字的可信度一起崩。要么直接粘 `browser_console` / 接口返回的那几行, 要么明确标「示意, 非实测」。宁可只给列的格式(起点 → 终点 → 实测标记)也不编数。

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

## 盘里「看不见件」先查遮挡, 不要改数据

模块顶面比盘口低 4mm(见上节口径), 而盘壁是 40mm 高的不透明实体 ⇒ 35° 轴测/斜视下近侧盘壁把整排件挡死, 画面上就是「从空盘里吸取」; 数据、IK、规划全对, 客户只会说「你要显示出来啊」。

- 判据(先证不是数据/hidden 问题): `scene.traverse` 数 z∈[24,45] 且落在盘区的 mesh —— 4 只桌面盘满盘时 ~200 个 mesh 且 `visible` 全 true ⇒ 是遮挡。别据此去改 IK 或复活逻辑。
- 🔴 **一条命令定死「件在哪一层」**: 播放中按盘窗口取件组的世界坐标做 **z 直方图**。单峰 15 = 现行「坐在盘面上」口径正常; 单峰 6/5 = 页面还是旧的埋进板里的口径(或旧缓存), 先让客户硬刷 + 读构建戳, 别改代码; 双峰 = 一半旧一半新, 通常是 `resetItems` 与 `placeMods` 走了两套 z 公式。探针脚本 `scripts/module_probe.js`(贴进 `browser_console`)同时给件数 / `visible` 数 / z 直方图。
- 定式: 盘壁单独一个材质 `{transparent:true, opacity:0.34, depthWrite:false, side:DoubleSide}`, 盘底保持不透明(件要有落脚面), 盘口轮廓线照旧。**全套盘(桌面+架子车+车上的)统一改** —— 只改桌面那几只, 换盘搬上来的盘又变成「件不见了」。
- 改完导出 PNG 目检(见「导出 PNG」那条): 盘里一排件连绿拉环都要看得见才算过; 读 `visible` 字段不算验收。
- 别用「把件抬到盘口以上」解决 —— 那是改几何口径(件浮在盘沿), 客户下一句就是「怎么件在外面」。

## 件数账: 摆盘只吃桌面方盘, 别把「方盘空了」当 bug

本场景 432 件的分布固定: 桌面 4 只盘 = 48 件(每侧 24) + 架子车 32 只盘 = 384 件(每侧 192)。② 上料(旧名 摆盘) 的取件池只有**桌面那 4 只**, 一轮 24/侧 摆完必然 `方盘可取 R0/L0`。

- 客户问「怎么方盘没有光模块了/刚才还有好多」时先给这张账再给结论: 件没丢, 在架子上; 摆盘不跨区抓件(跨区抓 = 臂伸到 y=−825 的架上, 就是穿桌那类错误的来源), 补满盘走 ③ 换盘(整盘搬, 件是盘的子对象会跟着走)。
- 卡片文案与真源不符当场改并说一句: 写「架顶 2 组 × 8 只空方盘 = 16 只 / 方盘 36(桌面 4 + 架顶 16)」而真源是 32 只**满**盘时, 客户会把卡片当口径表查, 迟早被问住; 「空盘」这种词尤其要改(架上是满盘存货, 空盘是换盘后叠到中层的那些)。

### 🔴 页面状态是**累积**的: 先算件数账, 再怀疑渲染

页面不刷新时, 反复点 ② 上料 → ④ 上车 → ⑤ 换车 → ⑥ 下车 会把 48 件一趟趟搬进料盘、再搬到 (或随车开走的) 车上。之后他随时可能截一帧问「方盘的光模块消失了 / 只剩一个」—— 那不是渲染 bug, 是这一页已经被点过十几轮。

- 定责顺序: ① 让他按 **📤 上报画面** 拿他那帧的 `cnt`(件数看板文字在 `.json` sidecar 里); ② 用 **账**判: `432 = 架子车 32×12 + 桌面料盘 + 车上(被搬走的)`, 几项加起来对得上就是「搬走了」, 不是丢了; ③ 只有总数对不上 / 隐藏数>0 / 件在原点附近 才是真 bug。
- 交付这类页时**必须自带「↺ 复位场景」: 原地复位** —— 件重新 `mountTo()` 回各自方盘(按 `pan_xyz` 找盘)、方盘回 `stack_pos`、料盘回桌面、车回停车位、臂回 q0、清 `ROUNDTASK`、`draw(true)`; **不许 `location.reload()`**(老倪明确禁止页面自行刷新/重载, 而且刷新会把他正在看的视角一起重置)。没有复位按钮时, 唯一可靠的判断是让他 `Ctrl+Shift+R`。
- 别把「他报的缺陷」当成必须改代码: 先复现一次**同起点**的完整轮次(刷新 → ① 视觉引导 → ② 摆盘)并给逐 1.4s 采样曲线, 曲线是 24→23→20→…→11 且隐藏恒 0, 就把这条曲线和件数账一起发给他, 而不是继续改代码。

## 播放动作序列时「盘里的件消失了/只剩一件伸出来」= 行方向弄错轴

静态场景由 python 排件、播放态由前端 `panSlotWorld()` 重算世界坐标，两边很容易**排在不同轴上**：方盘 rot_z=90° 时，件必须沿**盘的局部 X（长边 315）**排，再按 rz 转到世界 —— `lx=-n*pt/2+mW/2+k*pt; x=g.x+lx*c; y=g.y+lx*s`。若错写成沿局部 Y 排（`-ly*s, +ly*c`），12 件会被塞成一条横穿短边（220）的直线：超出盘壁、又贴着盘沿，屏幕上就是「件全没了，只剩一个突出」。

验收（不能只看截图）：播放中点一下，取盘内件世界坐标——正确时是一列（x 恒定、y 等距，间距=节距），且与静态行完全重合；错误时 x 也等距、y 恒定。

同一症状的第二个来源是 `panKids()` 用局部坐标算偏移（见「整盘搬运: 件必须跟着盘走」那条世界坐标规则）——先按「盘旋 90° 的件排布轴」查，再按「原点附近是否有件」区分：件被搬到原点就是局部/世界坐标混用，件仍在本盘阵列里只是排错轴就是行方向问题。

## 编号/标签画在工件表面

- `PlaneGeometry` 法线本来就是 +Z（朝上），**不要再 `rotation.x=-π/2`**，否则平面立起来、藏在件中间看不见。
- 载体组有 rot_z（如方盘 90°）时，外面套一个 `wrap.rotation.z=-rz`，字才在世界系正读。
- 面上贴字（几十 mm 的件、默认视角十几像素）**要浅底 + 细边 + 深色数字**；纯描边字会糊成一团认不出。字号按客户要求压小也别小于件宽的 1/5。

## 「空盘上架 / 满盘上桌」这类整盘搬运

- 整盘是 `kind:'pan'` 步，`pan:{id, from, to}` + 6 个 waypoint（approach/pick/lift/over/place/retreat）；盘心 = 法兰 − toolLen，所以 plan 的 `tool_len` 用 **81.6 + 盘高/2**（如 40 高的方盘 = 101.6），不是模块的 86.6。
- 盘里的件不会自动跟走：`placeMods()` 开头就 `if(o.kind!=='mod') return`，对整盘步**根本不进循环**。跟随逻辑必须放在 `setMods()`/`finishSide()` 里，否则搬完只剩空盘，件原地留着（实测：盘到位了但桌面 0 个模块）。
- 抓件归属用固定偏移对位：件心 = 盘心 + 盘高/2 - 件高/2 - 4（本地 Z≈11），判据用 `|dz-11|<=8`；用容差 45mm 会把上下相邻那只盘的件一起拽走（架顶 8 层盘 40 一层，非常容易误抓）。
- 架子车中层位（levels_z[1]）比桌面低 315mm，先算跟臂展的余量再报可做。

## tray 盘「擺滿」口径 = 按视觉状态补指定件数, 不是照抄全流程点位

一个 tray 30 槽 (3排×10), 两只方盘只给 24 件 —— 剩下的 6 槽必须另有来源。

🔴 **页面上的 ④ 补盘已删除, 5 清空 也换成了 5 换车, ② 摆盘 已改名 ② 上料**: 现在是 6 个连做按钮 `1 视觉引导 → 2 上料 → 3 换盘 → 4 上车 → 5 换车 → 6 下车`。换车 = 站台车带盘带件整台开走, 停着的另一台(两侧空 tray)顶上, 之后 6 下车 把新车空盘搬回桌面(见「一台车变多台(备车)的做法」)。② 摆盘一次摆到 `min(空槽, 方盘件数)`; 补满 30 槽的做法是「换盘把满盘搬上桌 → 再摆盘」。`fill_plan2`/`fill.json` 仅留服务端兜底, 页面不再调用 —— 改文案时不要再写「先补盘」, 按钮序号(①②③④⑤⑥)是文案的一部分, 删一个必须把后面全部重编号(状态行里残留「先做 ⑤ 上车」而界面是 ④ 会被当场指出来)。

- 🔴 **补盘必须走 `fill_plan2(occ, n, src, limit)`**(= `task_plan2(..., limit=6, plabel="补盘")`): 源件取视觉实测在盘里的件, 目标取**当前空槽**的蛇形头部, 每侧上限 `limit`(默认 6)。
  旧实现是取 `plan_payload()` 的 `mods[FILL_FROM:FILL_FROM+FILL_N]`(load 步第 25..30) —— 那是**静态**切片: 盘里有几件、槽空不空都跟它无关, 换过盘/摆过几件之后就会去搬已经坐在 tray 里的件。该写法只保留给无 query 的老链接兜底。
- 件数语义: `limit` 是**每侧**上限(6 ⇒ 双侧 12 件)。客户说「补 6 个」先问清是每侧还是总数 —— 总数 6 就传 3/3, 别默认按侧理解。
- 时序语义要主动说清: 空盘先补 6 件 与 先摆 24 再补 6 件 不是一回事(前者占的是第 1~6 槽)。「补满到 30」的前提是先摆 24。
- 槽位账要能当场背出来(客户会追问): 蛇形 = r1 `c1→c10` / r2 `c10→c1` / r3 `c1→c10` ⇒ 24 件占 `r1c1..r1c10 + r2c10..r2c1 + r3c1..r3c4`, 余下 `r3c5..r3c10` 这 6 个正好是补盘目标; 摆 24 + 补 6 = 两侧各 30/30。
- 续跑语义: 再点 ② 摆盘只填空槽、只取**当前方盘里**的件, `#stat` 会把状态打全(`T1 已占 24/30 (空 6) · 方盘可取 R0/L0 → 摆 0/0 件`); 方盘空了就明确回「先做 ③ 换盘(架顶满盘上桌)」, 不要说成「不能继续摆」—— 客户问的就是继续能力, 卡点是源件。
- 路由: `fill.json?occ&n&src&limit=6` / `fill_ik.json?…` 命中 query 就现排并按 `md5(fill|occ|n|src|limit)` 落缓存, 无 query 才走老的 `fill_bytes()`; 写盘 tmp + `os.replace`。
- 🔴 **给函数加 kwarg 前先 grep 同名局部变量**: `task_plan2` 内部有 `label = "T%d" % …`(tray 标签), 新加的 `label="摆盘"` 参数被循环里的局部赋值静默覆盖 ⇒ 计划标题变成「T2: …」, 而语法/运行都不报错。参数名用 `plabel` 这类不冲突的, 或用 `_PLABEL` 模块常量; 改完立刻打印 `plan['task']` 与 `plan['round']['label']` 各看一次。

旧的静态切片还要留一个字段口径: `pan_xyz`+`k` 是页面找件 mesh 的 key, `pan_xyz_src` 是源盘真实位置; 若 25..30 直接用桌盘位 + k=0..5, 会跟 1..6 指到同一只件, 页面必须优先按 `mod_id` 找件。

## 「视觉引导」要单独成一步, 不要藏在动作序列里

客户口径: 上料 = 视觉引导 (定位/编号) + 上料 (搬件)。拆开后:

- 视觉引导是**只读**步: 不动臂, 只扫 (一条竖直青色扫描面带过桌面) + 逐盘亮起编号 + 左侧列出识别到的位姿 (方盘中心 + Rz + 件数 / 料盘中心 + 槽数 / 模块总数)。
- 列表数据源用**场景里的对象** (`PANBY_ID` / `TRAYS` + group.position/rotation.z), 不要去读 `TASK.pans` —— 页面里那个全局的键名不一定是 `pans`, 拿错了会“识别到 0 只”。
- 叠放的料盘 (`TRAYS`) 同一 x,y 有多层 (5 层 × 2 位 = 10 个条目), 必须按 (x,y) 去重再报数, 否则“料盘 10 只”。
- 上料的动作清单不要再把扫描当“动作1”混进来: 表头写清「位姿来自 ① 视觉引导」, 行号按本侧顺序 01..N 重数。

🔴 **每次视觉引导必须一口气出三件东西: 定位 → 规划路径 → 本轮步数**（客户口径, 不是可选装饰）:

1. **定位到件**: 每个模块报「id + 方盘 + 槽号 + 实测世界坐标」, `src=<id>@<盘>:<k>@x,y,z`; 老格式 `id@盘:k` 仍要能解析(服务端退回“盘位+槽号”推算)。服务端按实测坐标排抓取点, 并回带 `mod_delta`(实测 − 推算), 件被碰歪能看出来。
2. **规划**: 每侧给 `travel_mm`(相邻 waypoint 直线距离累加) + `t_s`(`travel/300 + 0.24×waypoints`, 与页面播放同口径) + 顶层 `round={n_mod, steps_per_side, travel_mm, t_s, n_measured, n_assumed}`。
3. **本轮步数写进左侧清单**: 识别清单下追加「—— 本轮计划 ——」三行(步数 / 路径+时长 / 定位来源 实测 N·推算 M), 状态行同步成一句「视觉引导完成: 本轮 R n 步 / L n 步 · 路径 X m · 预计 Y s → 点 ② 摆盘 直接执行」。
4. **② 上料 只执行 ① 视觉引导 的计划, 不重扫、不切视角**: 状态没变就直取 `ROUNDTASK/ROUNDIKS` 立刻播放(状态行「按 ① 视觉引导 的计划执行 · 上料」); 用户抢在规划完成前点 ② 时, ② 自己 `await planRound()` 再播 —— 不这么写点击会被吞掉, 表现为「点了上料没反应」。视觉引导阶段也不许 `setView('top')`(他要保持当前视角看完整条流程)。

口径必须写清: `t_s` 是**播放时长**(300mm/s 演示速度), 不是真机节拍, 别混进 UPH 表。服务端参数化的 plan/ik 接口一律按 `md5(occ|n|src)` 落盘缓存, 否则每次点击都现解(见 `references/ik-continuity-and-cache.md` §4b)。

### 🔴 请求里绝不现解 IK: 有缓存就发, 过期只记日志

- 若按「缓存 mtime ≥ 源码 mtime」判有效, 则**每改一次页面/解算器, 下一次请求就触发一次全量重解**: 实测 5112 点 6min08s / 服务进程 95% CPU, 用户看到的就是「页面卡住 / 点了没反应」, 而代码本身没错。改盘壁颜色这种纯渲染改动也会触发。
- 定式: `if os.path.exists(CACHE): return open(CACHE,'rb').read()` —— 过期只 `print("[ik] 缓存比源码旧, 仍按缓存发; 需要刷新请跑 rebuild 脚本")`; 刷新显式跑 `python3 tools/space_tray_scene_rebuild_ik.py`(全量约 98s)。三处入口都要改: `page.ik_bytes` / `task._task_ik_cached` / 状态缓存(`task_ik`、`fill_ik2`)。
- 实测修后: page 6ms / ik.json 12ms / task_ik 7ms / scene.json 5ms, 服务 3.7% CPU 空闲; 视觉引导 777ms 出本轮计划, 摆盘 602ms 开走。
- 顺序也有讲究: 要重启就先让缓存比模块新(重算或 touch), 再 restart; 反过来会在重启后的头几秒把 ik/task_ik/plan 三个请求同时打进现解, CPU 直接打满。

### 🔴 快路接受条件不能带「行程小」

- `solid()` 里加 `travel ≤ 45°` 会把方盘↔料盘之间正常的 150~215° 换向也挡掉 ⇒ 几乎每个点都掉进多初值穷搜: 实测 288 点 **60s → 3.5s**、全流程 5112 点 **16min → 90s**。
- 正解: 快路只判「到位 + 不穿桌(`clear ≥ 0`)」; 行程只在候选池里当代价项, 或作为**否决换支**的闸门(>90° 才拒), 不要拿它卡快路放行。


## 只读步 (视觉引导/扫描) 绝不调 resetItems()

坑: 页面加载时 `applyPlan()` 就把全流程 plan 装进 SIDES (每侧 400+ 件, 含 unload 段)。此时 `resetItems()` → `placeMods(sd,0,0)` 会把 **unload 项摆到 tray 槽位**, 桌面凭空多出上百个模块把原盘盖住 — 客户一眼看到就是“你怎么加了那么多光模块”。

只读步只允许动: 标签/编号 sprite、扫描光带、左侧清单、状态行。要“回到上料前”只能由真正的动作步 (摆盘/换盘) 自己做 reset。验收判据: 点只读步前后, 桌面区域的件数必须相等 (扫 `isGroup && 4个mesh子节点` 分组计数)。

## 整盘搬运: 件必须跟着盘走 (两套判据)

`panKids()` 按盘心附近的件去认领, 但方盘和料盘尺寸差很多, 不能共用一套窗口:

- 方盘 315×230: `hx=170, hy=175, |dz-11|<=8` (件心固定高 11mm, 不能抖上下层)
- 料盘 545×380 装 30 件: `hx=290, hy=200, dz in [0,22]` (件坐在盘面上, 盘心→件心 10mm); 而且 `setMods` 里要一并触发 (`kind==='pan'||kind==='tray'`)
- 🔴 **认领和写回都必须是世界坐标**: 件多半是盘的**子物体**(`mountTo`/`attach` 过), `m.position` 是局部值; 拿它去减盘的世界坐标算 `off`, 再把「盘世界坐标 + off」写回 `position` ⇒ 件被搬到「局部值当世界值」的位置(桌面盘的件瞬间飞到原点附近的桌子底下)。现象 = 12 件只剩正在被吸的那 1 个(看板件数却还是满的, 因为按位置计数是对的)。定式: `const pw=pan.getWorldPosition(...)`; 认领时用 `m.getWorldPosition()` 比窗口、`off=mw-pw`; 写回分两种 —— `k.m.parent===o.mesh` 直接 `return`(盘动它就动, 再写一次反而错位), 否则 `setWorldPos(k.m, [pw+off])`(内部按父级变换换算)。
- 🔴 **`_kids` 是认领缓存, 复位时要连它一起清**: `resetPanClaims()` 只删 `_pclaim` 会让上一轮的名单在盘换了位置后继续用 ⇒ 件跟错盘。写成 `delete o.userData._pclaim; delete o._kids;`。

漏掉料盘那一组 → 盘搬到车上、30 件留在桌上。验收: 搬完后数车上区域内的件数 = 槽数×盘数。

🔴 **「播放时件不许消失」写成不变量, 不是靠某处逻辑自觉**: 每个 plan 起手 (`resetItems()` 开头) 直接 `scene.traverse(o=>{ if(o.isGroup && o.children.filter(c=>c.isMesh).length===4) o.visible=true; })` —— 432 件一律先置可见, 之后的搬运是「移动」不是「隐藏」。客户反复报「盘里的件突然没了」时, 判据是**逐 1.4s 采样「某侧方盘内件数 + 全场景隐藏件数」两条曲线**: 件数 24→23→20→18→16→14→12→11 且隐藏恒 0 = 正常搬运; 件数一步掉到 1 或隐藏数突然等于件数 = 真的被隐藏/坐标搬飞, 才去查代码。
播放中逐秒采样「某侧方盘里的件数」必须是 **24→20→18→16→14 这种逐件递减**, 并同时断言「原点 400mm 半径内件数 = 0」—— 后一条不为 0 就是上面那条世界坐标 bug, 不是规划排错。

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
3. 🔴 **侧窗不要再靠 `?lite=1` 独立 iframe 做实时画面**: `lite=1` 跳过 plan.json/ik.json，只进静态几何 ⇒ 没有 `SIDES/kf`，永远无法镜像动作（红圈能同步但机械臂/模块不动，用户会说「HMI 还是没有同步动作」）。现行做法是 ②③④⑤⑥ 全部由 ① 窗的当前三维状态离屏渲染（见第 7 条）。
4. **点哪个放大只能改 grid-area, 不要搬 DOM**: 移动 iframe 节点会重载页面。`click → .big 加 grid-area:1/1/2/3, 其余按顺序落 2/1/3/2 与 2/2/3/3`; 小窗上盖一层 `.catcher` 拦点击 (iframe 吃不到外层事件), 大窗去掉该层保留拖拽。
5. **引力坑(当前步落点)要同步进 ③ 俯视/② 顶视: 父页推送, 不让 lite iframe 自己拉 plan** (`lite=1` 跳过 plan/ik)。场景页加 `window.__S.setAttractor(x,y,z)` (创建一次 group `name='attractor'`, 4 个同心 Circle/Ring `depthTest:false, renderOrder:999`, XY 平面**不要 rotation.x=-π/2** —— 本场景 z-up, 环应水平朝向俯视相机); HMI `poll()` 从 `PLAN.sides[0].steps[step-1].wps[4]` (kind=mod) 取 attractor xyz 推送给 `#views iframe`（现在 HMI 只剩 ① 这一个场景 iframe，②③④⑤⑥ 全由 ① 离屏渲染，见第 7 条）; 场景页对相同 xyz 幂等 return, 避免 300ms 轮询反复 draw。验收: `scene.getObjectByName('attractor').position` 跟 `seekStep(4)` 变到该步 place 点; 判红环是否真渲染要用 canvas `drawImage` + 计数红像素 (只查 pos 不够 —— 朝向错了只出 1 个像素)。
6. **用户另开一个 `/space/tray/scene` 标签页在跑、HMI 里不动 ⇒ 每个页面/iframe 各跑一份 JS 状态, 不跨窗共享**: 用 `BroadcastChannel('zmax_tray_scene_step')` 跨窗同步吸引子 —— 全量场景页 (`lite!=1`) 在自己步号变化 (`draw()` 顶部检测 `sd.kf[sd.k].step`, 首次 baseline 不广播) 时 `postMessage({step, xyz})`, 所有场景页 `onmessage` 直接 `_setAttractor`; 收到消息不回播 (否则 HMI ① iframe 停在 step1 会把外部广播打回去); HMI 父页不再 300ms `pushAttractor` (会持续覆盖成 ① 窗的旧步), 只在 iframe 新就绪时推一次 (`WeakSet` 标记)。实测: 外部 `bc.postMessage({step:6,xyz:[485.3,-6.37,15]})` 后 HMI 三个 iframe marker 全变到该点。不同浏览器/不同 origin (127.0.0.1 vs 同机 IP) 不互通, 只能在同浏览器同源两个标签页之间同步; 再加服务端 `/space/tray/scene/step_state` 中继(场景页步变 POST, 各窗 400ms GET)兜底跨浏览器。
7. **HMI 加左右手腕相机 (④左腕/⑤右腕) + ⑥后视 + 所有副窗真的跟着动作动**: 不要给 ②③④⑤⑥ 各建一个 iframe（多份 plan+ik+432 件、不同步、CPU 翻倍），也从 `?lite=1` iframe 换成统一离屏渲染。
   - 场景页提供统一出口 `__S.viewFrame(name,w,h)` → `renderViewFrame(name,W,H)`：一个独立小 `WebGLRenderer({preserveDrawingBuffer:true})` + `_VCAM={L,R,topcam,top,rearcam}`，每次按当前场景状态渲染并 `toDataURL('image/jpeg',0.72)`，不动主相机。`name` 口径与 `?cam=` 完全一致：`wristL|wristR` 走 `wristPose(side,camObj)`（`ARMS[side].pts` 的 tool0→tool1 工具轴：相机 = p6 −axis·28 + 侧偏 52 (R/L 反号), lookAt tcp + axis·170, fov 58, 轴接近竖直时 up=(0,1,0) 否则 (0,0,1)）；`topcam` = target(650,250,0) yaw π pitch 48° dist 943 fov58；`top` = target(650,250,0) yaw −π/2 pitch 88° dist 2000 fov38；`rearcam` = target(灰桌中心 x,250,0) yaw 0 pitch 48° dist 943 fov58。
   - HMI 只挂一个场景 iframe (①)；②③④⑤⑥ 都是 `.vb` 里的 `<img class="camImg" data-cam="topcam|top|rearcam">` / `<img class="wristImg" data-side="L|R">`；`updateWristFeeds()` 每 ~140ms 调 ① 窗 `__S.viewFrame(key,360,203)` 写 `img.src`。grid：`#views{grid-template-columns:repeat(5,1fr);grid-template-rows:1fr 148px}`、`.vw.big{grid-column:1/6}`，`focusView` 用 `NC=VS.length-1` 动态算 gridArea（窗口数增删不用改列号）。小窗隐藏 `.cid` 防标题截断；引力坑读数放 ③ 窗底部 `.attrTag` 浮标。
   - 🔴 **HMI「还是没同步动作」的真因 = 副窗用的是 lite iframe 没有 SIDES/kf**：只同步红圈不会让机械臂/模块动。只要 ②③④⑤⑥ 是从 ① 的当前场景离屏渲染，① 怎么动它们就怎么动（同源零延迟）。
   - 🔴 **跨浏览器/跨标签页动作镜像不能只靠 BroadcastChannel，且不能拿 psig 直接拒绝**: 场景页的 `_animSnapshot()` 发 `{type:'anim', on, psig:kf长度串, q:ROUNDQ, sides:{R:{k,f,step,done},L:{...}}}`；本窗 55ms 检查状态变化才广播/上报，初始 baseline 不报防互相覆盖；`_applyAnimState` 只在 `!PLAY.on` 时应用、按 `JSON.stringify(m.sides)` 与当前 sides 去重防回声。**psig 会因计划不同而不匹配**：全流程 `ik.json` 每侧 2676 帧、`task_ik.json` 144 帧、视觉引导动态计划随占用变化（如 138/144）—— 跟随方不能见 psig 不匹配就 return；维护 `_MPLANS` 缓存 (`psig → {PL, IKS}`)，按需拉 `/plan.json`+`/ik.json`、`/task.json`+`/task_ik.json`，psig 不在缓存且源头带了 `q` 时再拉 `task.json+q` 与 `task_ik.json+q`（`ROUNDQ` 是**字符串**不是对象，写 `typeof ROUNDQ==='string'?ROUNDQ:''`），核对 kf 长度串一致后 `applyPlan(ent.PL, ent.IKS)` 再镜像 k/f。
   - 服务端中继：`/space/tray/scene/anim_state` GET/POST 存 `{psig,on,q,sides,t,src}`（GET 加 `ok/age_s`）；源头 ≤10Hz POST（`on=false` 端点必发）。🔴 **跟随窗只吃 `age_s <= 2.5` 的实时状态**，不能用 300s 这类长窗口：陈旧的中途状态会把新开/空闲页劫持到半截 k/f，用户随后点「▶ 播放全流程」时场面已不是初始态，会中途停/报重叠（表现为「怎么停下来了，碰撞了么」）。本窗调用 `runVision/runTask/resetScene` 时设 `_MIRROR_HOLD=performance.now()`，6s 内不吃外部镜像，防两路计划打架。实测：跟随窗初始 2676 帧会自动切到源头的 144 帧并逐帧跟随（k 差 ≤1 帧），四个动态副窗 0.7s 内 hash 全变；跨窗口只靠服务器中继也成立。
   - 🔴 **回答「怎么停下来了，碰撞了么」先取证再下结论**：`anim_state.json` 的 `on:false` 只说明停在某个 k/f（常见是半步），不等于碰撞；碰撞急停会写 `#alarm` 红条并带「解除急停」按钮（重叠被重力修掉后会自动清掉，`#stat` 可能被后续文案覆盖）。定式：① 读 `anim_state.json` 的 psig/k/f 与 `step_state.json` 的最后步；② 在干净页面按该状态重放（镜像会自动到位）读 `#alarm`/`#stat`/`cnt` 是否有碰撞对；③ 再点 `↺ 复位场景` + 全流程倍速跑到结束，核对「完成 N 件」且全程无碰撞——这几步都通过就不是碰撞，别凭停在中间步就报碰撞。
   - 🔴 **停半步且无报警的第二个真因 = 场景页自带「播放看门狗」把后台标签页误判成卡死**: 旧逻辑 `PLAY.lastT` 超过 6s 就 `PLAY.on=false` + `#stat` 写「播放卡住已自动停止」；切成后台标签页时 rAF 暂停就会触发，用户来回切 scene/HMI 看同步时必现，现象和碰撞急停极像。修法：看门狗里 `if(document.hidden) return;`；前台真的 6s 无帧时只 `PLAY.lastT=0; requestAnimationFrame(tick)` 重启动画循环，不把 `PLAY.on` 置 false；`tick` 维护 `PLAY.loop`（首行 `if(!PLAY.on){PLAY.loop=false; return;}`、运行中置 true），stop/allDone 清 `PLAY.loop`；`visibilitychange` 回前台时 `PLAY.lastT=0` 且只有 `!PLAY.loop` 才补一次 rAF。注意：后台标签页 rAF 仍会暂停（这是浏览器行为，返回后从原步续播），要让 HMI 总览持续看到动作应直接在 HMI 里点「▶ 开始」让 ① 窗当源头，别把唯一源头藏在后台标签页。
   - 🔴 **HMI 副窗离屏渲染必须减负，否则会拖慢同进程的 ① 窗**: ① 窗暴露 `__S.viewSig()`（`sides` 的 `k:f:done` + 吸引子 xy）供父页判断画面是否变化；HMI `updateWristFeeds()` 满足三条件才重画：`!document.hidden`、`viewSig + 当前放大窗名` 与上次不同、距上次 ≥180ms。小窗渲染 240×135、放大窗 640×360；⑥ 后视是静态灰桌无需逐帧重算（小窗直接用缓存 src，只在放大时重渲）。每 180ms 无条件渲染 5 路 1700-draw-call 场景（尤其与 30fps 主画布同进程）会把主线程压到 >6s 无帧，正好触发上面的看门狗/卡顿。
   - 固定机位画面里 ⑥ 后视只看灰桌，桌子本身不动所以那一格静态是正常的；别拿它没变化当同步失败。

8. **机器人后方加同尺寸灰桌 + 后视摄像头**: 把原来的桌子构建块抽成 `buildTableAt(pos, matSet)`（同一份 size/spec/腿/横撑，只换材质色），前桌 `TABLE=buildTableAt(pos,{top:M.top,leg:M.leg,brace:M.brace})`；灰桌放 `backX = cart.pos[0] − cartX半宽 − 60 − 桌Dd/2`（`Dd=min(size[0],size[1])` 才是桌的 X 向；本场景 600×1600 ⇒ x=−660），材质灰 `top 0x9aa3ad / leg 0x5f6b78 / brace 0x74808d`，并把它写进 `__S.TABLE_GRAY` 与对象卡片/合计「桌子 2」。
   - 后视摄像头做成 `topcam` 立柱组里的子 Group `name='rearcam'`（`cg2.position.set(-T.bodyD*1.2, CL, T.colH+T.gap)`，`cg2.rotation.y=Math.PI − T.tilt*Math.PI/180` 让镜头朝局部 −X 并下俯 35°），这样 `?cam=0` 的 `q.visible=false` 一并关掉前/后两台相机；`buildCart(...,{rearCam:true})` 控制。场景页 `?cam=rearcam` 与 `__S.viewFrame('rearcam')` 用同一套 target/yaw/pitch/dist，避免两处取景漂。
   - 新增灰桌会扩大 `boxAll()` 包围盒 ⇒ 默认 iso 取景会整体缩一点、后方桌子才进画面；这是预期，不是取景坏了。验证：`__S.TABLE_GRAY.pos` 与 `scene.getObjectByName('rearcam')` 存在；`renderer.render(); toDataURL()` POST `/shot` 后用 `vision_analyze` 目检灰桌在后视画面里（headless 页面截图对 WebGL 不可靠）。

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

🔴 **没东西可摆时只给「下一步做哪步」的明确提示, 不要自动替他做 ③ 换盘**: 自动链(探测方盘 0 件就 `document.getElementById('bHo').click()` 等跑完再递归重走)看着聪明, 实际会把桌面方盘连同件一起搬上架子车 —— 客户的眼睛只看到「点了摆盘, 方盘的件全飞了」, 直接判「你没修好」。只提示也有代价(他可能以为按钮坏了), 抵消办法是两件: 状态行写死原因(`桌面方盘里 0 件 (上一轮已摆完) → 先点 ③ 换盘 把架顶满盘换上来`), 以及在工具栏给 **「↺ 复位场景」**(原地复位, 见「累计状态」那条; 不许 `location.reload()`)** 让他一键回到初始态自己看完整一轮。搬运类动作永远由他点, 不由你链式替他点。

## 「隐藏件」= 已离场, 任何搬用路径必须复活

清空/下车这类步用 `visible=false` 表示件被取走 (件数守恒靠 `visible+hidden`)。之后凡是把这些件重新搬上来的路径, 都必须在画它的时候 `mesh.visible=true` —— 放在 `placeMods()` 的每帧循环里和 `finishSide()` 落位处各一句。
漏了这一句的现象非常难判: 状态行报「已摆 N 件」、坐标全对、件数也对, 但盘子里一个件都看不见 —— 客户只会说「接着摆放, 怎么看不到 tray 盘的光模块」。
同时: 占位/在位扫描只认可见件, 所以隐藏过的槽不算已占 (语义正确, 别为了「看起来有件」把它们算成占位)。

## 件的 position 是局部坐标 (盘组子节点)

播完一条序列前, 件 mesh 挂在盘组下 (父组带平移+90° 旋转) ⇒ `m.position` **不是世界坐标**, 用它判占位/在位会把 24 件数成 12 件。
一律用 `m.getWorldPosition(v)`; 页面只在播放开始时 `scene.attach()` 把件挂回 scene。
- 🔴 **按区域筛件(清空/只清某只载具)必须用世界坐标 + 该载具自己的足迹窗口**: 拿 `m.position` 与一个绝对 x/y 窗口比, 父级是方盘/料盘的件(局部坐标)会被随机判进或判出 —— 实测「清空车上 tray」把**桌面方盘**里的件一起清掉了, 而点之前界面看着完全正常。定式: `const p=m.getWorldPosition(m.position.clone())`, 窗口用载具落位 ± 其旋转后投影半尺寸 + z 区间(车上 tray 例: `x≈1300±300 · y∈{-50,550}±220 · z 6..42`), 清完在状态行报一句「车上 N 件已清空 · 桌面方盘 R?/L? 未动」并在件数看板复核。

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
- 方盘槽位偏移取真源: 沿方盘长边 12 个、间距 = **模块宽 + `GAP_PAN`**、局部 z = `-H/2+floor+modH/2`。
- 🔴 **料盘槽位 z 用「盘面之上」: `tray.z + T/2 + mH/2`** (=5+5+5=15mm), **不是** 旧的 `盘z+1` / `+(T-mH)/2` —— 那两种把 10mm 高的件埋进 10mm 厚盘板里, 画面上就是「摆进去的件一件都看不见」。三处必须同式: `plan_payload().slot_xyz`、页面 `traySlotWorld`、`task._slot_xyz`; 改完放件高度会变, IK 全部重算 (`space_tray_scene_rebuild_ik.py`)。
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
 - 🔴 **`?cam=topcam|top` 固定机位会被首帧 `setViewRaw('iso')` 覆盖**: HMI 的小窗 iframe 用 `?cam=` 指顶视/俯视, 但 ResizeObserver 首次 clientWidth>400 时无条件 `setViewRaw('iso')` ⇒ 实测 `__S.camPreset==='topcam'` 而 `__S.V` 是 iso(-52°/26°/4703), 两个小窗全变轴测。修法 `if(!_fitOnce && !_userTouched && host.clientWidth>400 && !QS.get('cam'))`; 验收读 `__S.V`(yaw≈π, pitch 48°, dist 943), 且改完必须用带 `?v=N` 的新 URL 重开(同 URL 会吃缓存旧 JS)。
 - 🔴 **体素页真 GPU 走全采样会把页面卡死**: 224×224×9=451,584 实例 ×4 视口 ×dpr2 下 `?ds=1` 实测 60s 打不开(正常/真 GPU 路径就是 DS=1) ⇒ 默认 `T*C*W*H>150000` 用 DS=2(112,896 块), meta 写明「采样 1/2」; rAF 限帧 15~20fps + `document.hidden` 跳过; patch/tokens/layer/projector 同族一并限帧。
 - 🔴 **`space_*_page.py` 被清掉后的恢复**: 未进 git 的页面模块丢了, `/home/ubuntu/.hermes/state.db` 的 `messages.tool_calls` 保存历次 `write_file/patch/execute_code/terminal heredoc` 原文, 按 id 时序回放可原样复原(execute_code 要 stub `hermes_tools.patch/read_file/terminal`, terminal 取 `python3 - <<'EOF'` 的 heredoc 体; 路径 `/home/ubuntu/zmax/tools` 映射到临时 build 目录); 恢复后 `curl /space/list.json` 逐页 200 查漏并立刻 `git add` 防再丢。

## 「给我一个能双击打开的 HTML」= 单文件离线导出

- 🔴 **先说明局限再交付**: 摆盘/换盘这类**服务端现算**的功能离线只对第一遍有效(用内嵌快照), 按实时垛层的第二遍会不准; 纯前端动作(播动画/编号/清空)照常能点 —— 一句话讲清, 别等他点第二次才发现。
- 三步: `three.module.js` 转 data URL 内联 → 各 JSON 塞成 `EMB` 常量 → 在**所有页面脚本之前**拦 `window.fetch`, 按文件名返回 `new Response(JSON.stringify(EMB[k]))`, 页面业务代码一行不改。
- 内嵌 JSON 必须 `json.dumps(...).replace("</", "<\\/")`, 否则内容里的 `</script>` 会截断文档。
- 验收走 `file://`: `browser_navigate` + `browser_console` 读件数(`visible+hidden` 守恒)/按钮数/`js_errors`=0, 再点一个纯前端按钮看步号推进。

完整配方(库内联/fetch 拦截层/坑)见 `references/standalone-html-export.md`。

## URL 参数

所有 SPEC 数值都能被 query 覆盖(float 解析失败用默认)，现场改尺寸不用改代码; JSON 在 `/space/<name>.json`。

## 安全通道 (共享势场 + 多吸引子) 在三维场景页上的接法

用户间“每个工件都长一个流形吗” → 不是。**一个场 + N 个吸引子 + N 个斥力盒**, 维度不变。
`corridor_payload(side,i,env)` 的做法 (可直接搬): 航点重采样 → 全工件点-盒距离场 →
距离<env 沿最近点法向斥力推 + 邻点平滑, **每轮位移≤rate_cap**, 端点锁死 → 回读最小间隙/拍数。

验证与展示的硬要求 (踩过):
1. **只叠加不改相机**: 所有叠加物放一个 `userData.noFit=true` 的 Group; 不得在按钮回调里调 cam/fit
   (用户红线: 点任何按钮都不许改视角)。
2. **三维管道在全局视角下看不见** (半径 3mm 在 0.6px/mm 下就几像素) ⇒ 半径按相机距离自适应
   (`R=clamp(3, d*0.0045, 26)mm`, 屏上稳定 ~6px) + 一条 1px `Line` 保轮廓 + `depthTest:false`。
   🔴 **不要再加 SVG 双小图**: 用户明确要求把那个悬浮小窗口删掉 (他要在原场景里看), 这条早期做法已废。
3. 包络靠斥力推到 `d≈env` 时会饱和成“刚好 20.00” —— 想留余量就用 `env_eff = env + 0.5`。
4. **headless 浏览器里 Three.js 画布常是黑的/白的** (rAF 没人跑 / preserveDrawingBuffer 已清);
   自测必须 `window.__TSC={renderer,scene,cam}` 句柄 + 手动 `renderer.render()` 再 `toDataURL()`,
   然后 POST 到页内已有的 `/space/tray/scene/shot` 落盘看像素。**不能拿 browser 截图当 WebGL 证据**。
5. 小图悬浮位置要先量左侧按钮栏宽度 (180px), `left:196px; bottom:104px` 才不压按钮。
6. **按步序出通道 (`?step=k`) 比只轮模块更有用**: 障碍集合必须随搬运对象切换 ——
   mod=其余模块; pan=其余方盘+料盘 (盘里模块是货, 不算障碍); tray=其余料盘+方盘。
   排除“正在搬的那一个”要 **id + 位置(from/to 1mm)** 双判, 合成 id 常常对不上。
7. 空场步 (附近没有障碍) 不能判 FAIL: `pass = len(C)==0 or dmin>=env`, `min_clearance` 给 None,
   前端显示 '—'。否则用户一点就以为出事。
8. numpy 广播陷阱: 2D 数组 `HH` 要写成 `HH[None,:,:]`; 写 `HH[None,None,:]` 会变 4D,
   后果是 `np.unravel_index` 报 "too many values to unpack"。
9. **用户说“看不到轨迹”先查三件事**: ①只画了臂/TCP 通道没画货物自己的段 ②用 1px `THREE.Line`
   (缩小视角=看不见, 必须用 TubeGeometry) ③页面 JS 根本没执行。判别: `window.__TSC` 为 undefined
   就是脚本没跑 (HTML 按钮依旧显示, 表现为“点了没反应”)。
10. 改完必须 `curl 页面 | 抽出 <script type=module> | node --check` —— 重复 `let` 声明这类语法错
   会让整个模块不执行, 但浏览器控制台只报空消息, 极难定位。
11. 动画用 `setInterval + Date.now()`, 不要用 rAF 时间戳: 时间戳不对时 `lerpVectors` 拿到
   undefined, 报 `Cannot read properties of undefined (reading 'x')`, 且控制台消息为空。
12. **改按钮 ID 必须同步删旧绑定**: 遗留的 `getElementById('旧id').onclick=…` 是 `null.onclick`,
   抛 TypeError 后 **module 脚本从该行中断** —— 前面的场景对象已建好(内存里 1000+ mesh 都在),
   但后面的 `resize()/相机摆位/首帧绘制` 永不执行 → **画布白屏, 但所有按钮和文字照常显示**。
   用户描述就是“场景物体都没有了”。修法: 绑定统一走 `on(id,fn)` 帮助函数, 不存在只 warn。
13. 白屏三步自检: `window.__TSC` 是否存在 → `renderer.domElement.width` 是否等于容器宽
   (600x300 = 默认值, 说明 resize 没跑) → 中心像素是否非白 (`gl.readPixels`)。
14. 首次 fit 会按默认 600x300 算距离, 真布局后场景缩成一小团; 在 ResizeObserver 首次拿到
   `clientWidth>400` 时补一次取景, 但用户一旦 `pointerdown/wheel` 就永久停手 (视角归用户)。
15. **“看不到轨迹”多半是尺子问题, 不是没画**: 固定 mm 半径的管道在默认视距下可能
   <1px。半径要按相机距离算 `R=clamp(3, d*0.0045, 26)mm` (屏幕上稳定 ~6px),
   并配一条 1px `Line` 做任何缩放下都存在的轮廓; 通道/轨迹/端点全部 `depthTest:false`
   + `renderOrder 995..998`, 否则被料盘/工件挡住看不见。
16. 不要给这类三维页加悬浮小窗口 (俯视/侧视小图): 用户明确要求删掉 —— 他要在原场景里看,
   多一个窗口就是脏东西。要看得清就调**默认视距**, 不要另开窗。
17. **多面板 HMI (把 11D 拆成 5 子空间 + 总能量 V)**: 一页网格 + `?only=<key>` 单窗,
   同一个 HTML 两种模式, 不为“独立窗口”另写页。五条实测坑:
   - `grid-template-areas` 必须配 `#id{grid-area:name}`, 只写 areas 会退回自动排列 (看起来少一行);
   - 状态条要当 grid 项, 必须放在 wrapper **内部**, 放 body 下 grid-area 无效 (被挤到页底);
   - 单窗模式 `grid-area:one` 要 `!important`, 否则被 `#force{grid-area:force}` 的 id 优先级压掉,
     canvas 停在 300×150 默认尺寸;
   - 仪表盘指针容易误读 (u=1 时 cos(2π) 又回到左边), 用法: 底弧三色 + **值弧填到当前** + 大字数值 + 正常/警告/危险;
   - `requestAnimationFrame` 时间戳可能早于 `performance.now()`, 首帧 dt 为负 → t 显示 -0.2s, 必须 `Math.max(0,dt)`。
   数据口径: 服务端系统 python3 预采样成序列 (t/xyz/d_min/F 三轴/5 个能量项), 客户端只播放;
   力用势场斥力 18*(1-d/gate) 且 gate 取 5mm 而不是设计包络 20mm (盘内件距 2mm, 20mm 会全程饱和);
   被搬的东西 (mod 步那一件 / 盘步整盘) 必须从障碍里排除, 连 `inside` 掩码也一起清, 否则 d_min 掉到 0。
   面板上必须写清数据来源 (几何计算 / 计划真值 / 非力传感器), 3D iframe 有自己时钟要标注。

17b. **R³ 那一层用“俯视势场图”代替 3D iframe** (用户认可的表达): 引力坑=目标同心圆+径向渐变+呼吸
    缩放; σ 容差环用虚线单独画且**按固定像素**（0.3mm 在图上不足 1px, 不能“让它自己看得见”）；
    排斥山=模块盒 alpha 按“离当前 TCP 距离”反比（0.08~0.38, 全实心会把画面压成一块砖）；
    轨迹逐段按 |F|/18N 青→红 + 线宽 1.4~4.0, 已走过几十拍淡色尾迹。
    **轨迹必须是计划采样点, 不许为了好看拟合 S 型测地线** (那是伪造数据)。
    三个必坑: ①**视窗必须固定**, 不许按当前步 start/goal 重算 —— 那样每换一步整张图就跳一次视角;
    也不能直接用 world 全身 bbox 铺满 (2580×765mm 塞进 536px 会把轨迹挤成一条缝)。
    定式 = 服务端只算**一次** `view`: {桌, 方盘, tray 轮廓} ∪ +150mm 余量, 再夹到 world, 写进 payload 恒定复用;
    要总览另给 `?view=all` 开关, 不要用鼠标/自动缩放代替。**允许变的只有本步轨迹和当前点**。
    ②canvas 默认透明, 必须自己 fillRect 深色底, 否则深色页上模块块发白、图例看不见;
    ③必带 100mm 比例尺 + 图例 (横=Y 桌长 竖=X 桌深 白点=TCP z 线色=|F|), 图例右侧四项别超宽度 ——
    左侧那行长文字与新加的图例项会直接叠在一起。
17c. **势场图上必须看得见 tray 槽位**: 只有蓝块(已占件)看不出“哪里还能放”。服务端按 tray spec
    (`nX/nY` + `Lx/Ly` + 模块 `mX/mY`) 生成槽位矩形 —— 槽心 `pos + (i−(nX−1)/2)·Lx/nX` 与 `pos + (j−(nY−1)/2)·Ly/nY`,
    槽尺寸 = 模块外形; 细线描边(alpha ~0.4), 空槽也画, 盘号取 stack id 标在盘左上角。
    实测 tray spec = `nX:3 nY:10 Lx:545 Ly:380 mX:149.7 mY:22.58` ⇒ 60 槽/2 盘。
    槽位是**固定几何**, 不要按“当前有没有件”去增删。
17d. **方盘/载具轮廓要按盘内件的包络定轴, 不能直接拿 spec L 当 X**: 盘是转 90° 摆的
    (`orient:'V'`, 12 件沿 Y 排 ≈270mm) 而 spec 写 `L:315 W:230` (本地尺寸) ⇒ 直接 `w=L, d=W` 画出
    315(X)×230(Y), 沿 Y 比模块阵还短, 蓝块整个骰出框外 (用户原话「方框明显比 12 个光模块小」)。
    定式: 分组算该盘件的 bbox, 长边放 span 大的那根轴, 尺寸取 `max(spec, 包络+10)`; 验收时逐框数
    「框内模块数」 = 该盘件数 (多层叠放按 XY 去重), 图上看着包住不算。
17e. **固定视窗的取景集合必须排除「场外盘」**: 加完架上那 8 只盘后, 它们 y 在桌面之外, 一进 view 计算
    就把视窗又撑回全场 (2600×765) —— 前面所有固定化白做, 画面回到“轨迹被挤成一条缝”。
    取景只收 桌 + 桌面盘 + tray + slot, 判据 `|r.y − table.y| ≤ table.d/2`; 架上的另走 `?view=all`。
17f. **payload 里恒 0 的通道要能当场解释成因, 不能藏**: 本页 S³/T/C 全 0 是因为 plan 的 `rot_deg` 74 步全 0
    (无翻转 ⇒ 四元数恒单位, 没有姿态偏差可算), `f` 是几何斥力不是力传感器, V 只有 56/2468 点非零
    因为多数时间离件 100mm+。被问“都有什么数据/给我看原始数据”时的交付 = 字段表 + 计数 + 几条真实
    样例 + **每个 0 的原因**; 只给样例不解释零通道, 对方会当成数据丢了。

18. **用户要的是“点清单哪一行就出哪一行的轨迹”**, 不是再给他加按钮。  清单行挂 `data-side/data-step/data-from/data-to`, 事件委托绑一次 (`seqList` 会被反复重建);
  点行 → 服务端 `corridor.json?side&from=x,y,z&to=x,y,z`: 先按 pick 点 5mm 内匹配计划里的 mod 步
  (包络解算口径与计划一致), 匹不上再用 6 航点 (抬 up_mm) 兑底。再点同一行收起。
  🔴 **复用计划步必须 pick 和 place 都对上** (pick ≤5mm 且 place ≤8mm): 只校验 pick 会把轨迹画到**另一个槽位**
  ——计划的 6 航点里 place 是它自己的终点, 你只借了起点, 线画到的是计划目标 (实测差 113mm, 用户看不出错, 但轨迹是假的)。
  对不上就走「按行坐标现算」兑底, 响应里回 `matched.by` 让人能当场分清借的是计划还是现算。
  每个采样点都要带数值 (`path/path_d/path_s/path_k` 一一对应: xyz + 到最近盒面距离 + 累积弧长 + 拍号),
  否则被问「每个点都有具体数值么」时拿不出东西。
19. **不要一次加一排功能按钮** (安全通道/下一步/走这一步/清通道 这种): 同一功能最多一个入口。
   被否两次就**停下来给 A/B/C 选项**(去掉 / 换成高亮+细箭头 / 只播流程里体现), 不要连续自我迭代 ——
   这套四按钮 + 小图的方案最后是被整排删掉的, 三轮返工全白花。

20. **双臂初始姿态退到桌后 (让出上料区) 时, 不要手调关节角, 用 URDF FK 反查**: 按页面 `urdfFK` 同式
   (`rpy2R · axisRot · parent.R·xyz`) 写离线搜索 (`scripts/urdf_home_pose.py`), 随机采样 6 关节 + **约束拒绝**。
   口径是**正常人站姿: 手在身前**, 不是「越靠后越好」。约束一次给全:
   「TCP x ∈ [+250,+430] (手在身前、到桌沿内侧)」+「**肘 z − TCP z ≥ 120mm (小臂朝前下)**」+
   「全链 x ≥ −120 (不许绕到基座后方)」+「最高点 ≤ 850mm (不举高)」+「最低点 ≥ 150mm (不钻车体)」。
   打分 `|q1|·0.8 + |q5|·0.6 + |q6|·0.4 + bend·0.25 + |tcp_x−340|·0.4 + |tcp_z−470|·0.4 + |tcp_y|·0.5`(主弯只留肘那一个)。
   实测可用解 `[-31.0,-21.3,-108.6,-130.1,79.1,-6.4]°`: 上臂近竖直、肘≈109°、小臂朝前下, TCP≈(+406,−42,440), 最高 788mm。
   - 🔴 **三轮被否的口径记死**: 「直立举高 TCP z=1495」→「别伸那么高, 限制高度」; 「压到 645 但肘折 166° 成一团」→
     「别折叠那么多弯, 舒展一些」; 「平着向后伸 TCP x=−526」→「正常人哪有双臂向后伸出那么远」。
     待机位自然度 = **手在身前 + 上臂近竖直 + 只有一个主弯**, 后撤距离不是目标函数; 把「越靠后越好」写进打分就会得出向后甩的姿势。
   - 🔴 **选型用「候选图并排」, 不要一版一重启**: 页面挂 `window.__TSC.setArmHome(qdeg)`(改 `a.q/a.q0` 后 `updateArm(a)+draw()`),
     console 里逐候选 `setArmHome → renderer.render → toDataURL → POST /shot`, 再 PIL 横向拼成一张, 一次 `vision_analyze` 对比两三版。
     抓图接口按**秒**命名, 同一秒内连拍会互相覆盖 → 候选之间 `await sleep(1200)`。
   - 🔴 **`minZ` 卡太松会把候选全滤掉**: 连杆 1 天生在 z≈328 (基座高), 用 `minZ ≥ 350` 采 60 万次一个不剩,
     `best=None` 后直接 `TypeError`。排除 link1 或放宽到 ≥300。
   - 🔴 **真值不能丢**: payload 里 `q_deg` 给待机位, 另存 `q_real_deg` (ar_mj_q.json 原值) + `pose:'home_retreat'`,
     场景对象表同时列「待机位 q」与「真值 q」—— 只改**本页显示**的初始姿态, 不碰遥测文件。
   - 页面用 `a.q0` 做初始位/复位/播放前后回位 ⇒ 只改 payload 的 `q`/`q_deg` 就够, 动画代码一行不用动;
     播放时臂仍按计划 IK 走。
   - 验收: `curl …/scene.json` 两臂 q = 待机位且 `q_real_deg` 保留; 再 `renderer.render()+toDataURL` 抓图确认
     臂在桌后、不穿桌/不穿车 (headless 直接截图看着像没变, 别信)。

## t-SNE 潜变量页 (192 维 → 2D/3D)

真数据抽特征 → t-SNE → 页面只当“类间是否分开/类内是否致密”看, **绝对坐标无意义**。

- `rank` = 中心化后协方差特征值归一化的**谱熵指数** `exp(-Σp·log p)`; 192 维却 rank≈3 说明
  潜变量只用几个自由度(可用来解释“单帧 z 给不了方向”)。
- 产物 `zmax_data/reports/intact_tsne/`, 页面只读 `latest.json`; `png_url?v=ts` 防缓存;
  进度用 `RUNNING` 锁文件(pid) + `/proc/<pid>` 判活, **不要 `pgrep -f`**(会匹配自己的命令行)。

坑 (全踩过):
1. **systemd 子进程无 DISPLAY** ⇒ mujoco 离屏渲染必须 `MUJOCO_GL=egl`(+`PYOPENGL_PLATFORM=egl`, 删 `DISPLAY`),
   否则 `FatalError: an OpenGL platform library has not been loaded`。手动能跑 ≠ 服务能拉起来。
2. **3D 面板 pane 默认不透明灰板**会把点全遮住 ⇒ `pane.set_facecolor((0,0,0,0))`。
3. 中文方块 ⇒ `rcParams["font.sans-serif"]=["Noto Sans CJK SC",…]` + `axes.unicode_minus=False`。
4. sklearn ≥1.5 的 `TSNE` 没有 `n_iter`(只认 `max_iter`), 写 try/except 兼容。
5. 轮询不要每拍重写状态行, 会把“重算中/已重算”冲掉; 用 `_regen` 标志守护。

# /space/mod 光模块 MOD30 三视图 (tools/space_mod_page.py)

## 几何口径
- 尺寸: L 149.7 × W 22.58 × H 10.0 mm; 沿长边 52% 金属壳 77.8 / 20% 塑料尾 29.9 / 28% 拉环 41.9; 拉环孔 32.9 × 10.84。
- 拉环高 **3.0 mm**，底边始终与模块底边平行。三种变体:
  - **绿拉环 (green)**: z 0..3，底边与模块底边**齐平/平行**，顶面低于本体 7.0 mm; 颜色 #2ee05f / 顶面 #4dea7d / 孔 #0d2f16。
  - **红拉环 (red)**: z 7..10 (H−RH..H)，**顶面与本体上表面平齐**，底边 z=7 与模块底边平行; 颜色 #e5484d / 顶面 #f0666b / 孔 #4a0d0d / 边 #8f1d22。
- **黄拉环 (yellow) + 顶面散热片**: ring z 7..10 与红同口径, 颜色 #f2c31a / 顶面 #ffd84d / 孔 #4a3a0a / 边 #9a7408; 金属壳上表面加散热片 `HS={x0:-68,x1:-4,L:64,W:18,base:2,finH:6,n:7,finT:1.4,gap:(18-7*1.4)/6,z0:10,z1:18}` (基板 2 + 7 翅片×1.4×6, 槽 1.3667, 沿 X 长条; 6061-T6 黑阳极氧化); 总高 18, 覆盖 x[-68,-4]×y[-9,9]×z[10,18], 只放金属壳顶面不压塑料尾/拉环, 环孔不变。
- `tcp-ar.html MOD30.ring_h = 13.2` 是**顶面标高口径** (H 10 + 高出 3.2)，不是拉环块体高度；页面直接把 13.2 当块高画会变成比本体还高的竖块。引用 AR 常量时必须换算成实际高度。

## 同源联动 (改光模块几何必须一处不落)
- `tools/space_mod_page.py`: 文件头注释 + `SPEC.ring_h_mm` + JS `S.ringH` + `PARTS` 绿拉环 boxC z0..RH; `RH` 直接当拉环高 (量纲 z0=0..RH)。
- 主视图: 绿拉环 poly z 0..RH，标签放到本体顶面高度 (`A(...,S.H)`) 避免压在矮块上; 高度尺寸 `dimV(0,RH)`=3.0，另标 `dimV(RH,S.H)`=7.0 低; 删除旧的「高出本体 3.2」。
- 左视图: 远端拉环投影画在底部 z 0..RH (虚线)，不再画到本体顶面之上。
- 轴测: 孔 (`hp`) 放在 `RH+0.05`，随 RH 走; 注记同步。
- `/space/tray/scene` 的 `scene_payload()["module"]`: `ring_h=3.0` + `holeL=32.9` + `holeW=10.84` + `hole_thk=0.6` + `ring_align="bottom"` + `src` 注记; `makeModule`/`clampedModule` 的环形 box 用 `bx(xC,xD,rh,mat,z=(rh-H)/2)`，该偏移使**底边恒与模块底边齐平** (z=-H/2); rh=3 时 box 占 z -5..-2。
- 拉环孔薄片: 位置按 `-H/2+rh+0.05-0.3`、厚 0.6 贴拉环顶面; 该薄片尺寸在场景里也必须与 `/space/mod` 同口径 32.9×10.84 (`holeL=32.9`, `holeW=10.84`），不能再用旧的「段长×0.9 / 宽×0.46」；改 rh 后必须同步重算，旧公式基于高块会把孔浮到拉环上方。
- 多变体页面 (`tools/space_mod_page.py`): 用 `VAR={green,red,yellow}` 各自带 `{ring,ringTop,hole,edge,z0,z1,holeFill,heatsink?}` → `partsOf(v)` 生成 PARTS/ALL (`yellow.heatsink=true` 时追加散热片基板+7翅片 box; 每件仍保留 4 段/4 mesh 口径); `IDS={green:{fr:'cFr',tp:'cTp',sd:'cSd',is:'cIs'}, red:{fr:'rFr',tp:'rTp',sd:'rSd',is:'rIs'}, yellow:{fr:'yFr',tp:'yTp',sd:'ySd',is:'yIs'}}`; `drawFront/Top/Side/Iso(v,ids)` 全部按 `v.z0/v.z1`、颜色与 `v.heatsink` 取参数，`drawAll()` 同时画三套；HTML 在绿区块下加红色四格、再在 modred 页显示黄色四格 (标题写「黄色拉环 + 散热片 · 总高 18」); 默认 `/space/mod` 保留绿+红两套并隐藏黄 (`.sec.ysec{display:none} .wrap.ywrap{display:none}`)。
- **CSS 坑**: 新主视图面板必须加入跨三列规则 `#pFr,#rpFr,#ypFr{grid-column:1 / span 3}`，否则该模块主视图只占 1/3 宽、段标签与注记重叠/截断。`body.redonly .wrap.ywrap{display:grid}` **不能写成 `display:block`**：`display:block` 覆盖 `.wrap{display:grid}` 后四个 canvas 会各占整行 1241×618、整页滚到三千像素，截图只剩细长条；`.ysec` 才用 `display:block`。modred 同时展示红/黄两套时把 `body.redonly .wrap` 高度设 `calc(50vh - 46px); min-height:420px`，每次用 `getBoundingClientRect` 核对 wrap 高度与 canvas 尺寸 (红/黄 canvas 不应是 1241×618)，并把 side/iso 注记缩短到一行内。改完默认 `/space/mod` 还要确认 `.ysec/.ywrap` 仍隐藏 (snapshot 里不应出现黄色标题)。
- 「📋 复制整图」: 默认 `/space/mod` 拼绿+红两套四联 (绿: cFr/cSd/cTp/cIs; 红: rFr/rSd/rTp/rIs); modred 拼红+黄两套 (`rFr/rSd/rTp/rIs` + `yFr/ySd/yTp/yIs`); `SPEC.variants` 记录 green/red/yellow ring_h、对齐方式与 heatsink; 默认页面标题/`h1` 写「绿/红拉环」，modred 写「红/黄拉环+散热片」。
- `tools/space_index_page.py` ITEMS 的 mod 描述同步写「绿拉环 41.9 (高 3.0, 底边与模块底边平行) / 红拉环 41.9 (高 3.0, 顶面与上表面平齐)」; modred 描述写「红拉环 / 黄拉环+顶面散热片 64×18×8」。
- 红色/黄色变体共用独立入口 `/space/modred`（别名 `/space/modred.html`、`/space/mod/red`、`?ring=red`）与 `/space/modred.json`：页面 JS `ONLY_RED = /modred/.test(location.pathname) || Q.get('ring')==='red' || Q.get('only')==='red'` 命中时加 `body.redonly` 隐藏绿 `.gwrap` (不隐藏 `.rsec/.rwrap`)，改标题/h1 为「红拉环 / 黄拉环+散热片」，modred 显示红+黄两套；「📋 复制整图」按两行拼红+黄四联 (`rFr/rSd/rTp/rIs` + `yFr/ySd/yTp/yIs`)；`/space/mod` 仍保留绿+红两套并隐藏黄。新增变体必须在 `tools/space_index_page.py::ITEMS` 更新登记（key=`modred` 名称写「光模块 (红拉环 / 黄拉环+顶面散热片) 三视图」），并给 `space_server.py` 补页面/JSON 路由；`SPEC.variants` 同步加 yellow 与 `heatsink_mm`。
- 场景已支持绿/红两种拉环变体：`scene_payload()["module"]` 仍只有几何尺寸口径 (`ring_h=3.0`、孔 32.9×10.84)，每个模块条目带 `ring: "green"|"red"`；渲染统一走 `makeModule(md, xyz, ringVariant)`——绿环中心 z `(rh-H)/2`(底边齐平)、红环中心 z `(H-rh)/2`(顶面与本体上表面平齐)，孔中心绿 `-H/2+rh+0.05-0.3` / 红 `H/2+0.05-0.3`，红环材质 #e5484d / 孔 #4a0d0d。绿/红模块都保持 4 个 mesh 子节点，`modMeshes()`/reindex/搬运逻辑不用改。
- 场景模块数改变后仍验证：用 `__S.scene.traverse` 统计材质 `color.getHex()===0xe5484d` 的网格数应等于红环模块数（每模块 1 片），并抽查红环 mesh 的父 group：ring 中心 z=3.5、厚 3.0 → 占 z 2.0..5.0，模块顶面 5.0；绿环另算。页面句柄是 `__S` (`window.__S.scene/renderer/cam/data`)，不是 `__TSC`。

- 黄拉环散热片四视图画法: 主视金属壳顶面加 64×8 轮廓+分片线并标总高 18/+8；俯视在金属壳 x[-68,-4]×y[-9,9] 上画基板+7 翅片条 (交替色) 并标「散热片 64×18」，与环孔 dimension 同一 y 线但 x 段分开；左视在 z10..18 画基板+7 翅片剖面并标高 8；轴测由 `partsOf` 自动带出散热片。yellow 的 side/iso note 要短 (如「本体 22.58×10 · 黄拉环高 3.0 · 顶面散热片 18×8 (7 翅片)」)，否则半宽面板文字会被裁。

## 场景页光模块的坑
- `modMeshes()` 用「group 恰好 4 个 mesh 子节点」识别光模块（3 段 + 孔）；**不要给 `clampedModule`（翻转夹爪里的模块）加第 4 个孔 mesh**，否则它会被当成盘里/料盘里的模块参与 reindex/搬运并产生幻影件。
- 用户反馈场景里几何“还没改/仍然很厚”时，先看浏览器实际 mesh 参数，再查 `scene.json` 拉取缓存：页面 `fetch('/space/tray/scene/scene.json?v='+Date.now(), {cache:'no-store'})`，避免旧 `scene.json` 被浏览器缓存造成前后端不一致。
- 渲染取证仍走 `__TSC.renderer.render(__TSC.scene,__TSC.cam)` + `renderer.domElement.toDataURL('image/png')` POST `/space/tray/scene/shot`，再用 vision 复核拉环厚度；`browser_vision` 直接截主画布容易全白。

## 自测
- 打开 `/space/mod` 看 header 高 3.0、绿拉环在底部 3mm；下半部红拉环四视图中红条在顶部、顶面与金属/塑料上表面齐平 (主视标注 3.0 在上、7.0 下)，且不出现黄色标题/区。
- 打开 `/space/modred` 检查上下两区: 上红、下黄拉环+散热片；黄区四视图里黄环在顶部、金属壳顶面 7 翅片清晰，侧/俯/轴测备注不裁切；用 `getBoundingClientRect()` 确认两个 wrap 高度约 420、canvas 不是 1241×618 的整行块，控制台无报错。
- 截图整页确认红主视图跨整行、无标签重叠；需要时用 canvas.toDataURL 单独导出 `rFr`/`rSd` 核对红条位置。
- `curl /space/tray/scene/scene.json` 核对 `module.ring_h==3.0`; 场景里 `clampedModule` 包围盒在翻转 θ=90° 时厚 22.58(宽)、3mm 拉环段贴模块底面。
- `python3 tools/space_resource_scan.py` → `ok True issues []`; 改完 `systemctl restart zmax-space-8888`。

# /space/mod 光模块 MOD30 三视图 (tools/space_mod_page.py)

## 几何口径
- 尺寸: L 149.7 × W 22.58 × H 10.0 mm; 沿长边 52% 金属壳 77.8 / 20% 塑料尾 29.9 / 28% 拉环 41.9; 拉环孔 32.9 × 10.84。
- 拉环高 **3.0 mm**，底边始终与模块底边平行。两种变体:
  - **绿拉环 (green)**: z 0..3，底边与模块底边**齐平/平行**，顶面低于本体 7.0 mm; 颜色 #2ee05f / 顶面 #4dea7d / 孔 #0d2f16。
  - **红拉环 (red)**: z 7..10 (H−RH..H)，**顶面与本体上表面平齐**，底边 z=7 与模块底边平行; 颜色 #e5484d / 顶面 #f0666b / 孔 #4a0d0d / 边 #8f1d22。
- `tcp-ar.html MOD30.ring_h = 13.2` 是**顶面标高口径** (H 10 + 高出 3.2)，不是拉环块体高度；页面直接把 13.2 当块高画会变成比本体还高的竖块。引用 AR 常量时必须换算成实际高度。

## 同源联动 (改光模块几何必须一处不落)
- `tools/space_mod_page.py`: 文件头注释 + `SPEC.ring_h_mm` + JS `S.ringH` + `PARTS` 绿拉环 boxC z0..RH; `RH` 直接当拉环高 (量纲 z0=0..RH)。
- 主视图: 绿拉环 poly z 0..RH，标签放到本体顶面高度 (`A(...,S.H)`) 避免压在矮块上; 高度尺寸 `dimV(0,RH)`=3.0，另标 `dimV(RH,S.H)`=7.0 低; 删除旧的「高出本体 3.2」。
- 左视图: 远端拉环投影画在底部 z 0..RH (虚线)，不再画到本体顶面之上。
- 轴测: 孔 (`hp`) 放在 `RH+0.05`，随 RH 走; 注记同步。
- `/space/tray/scene` 的 `scene_payload()["module"]`: `ring_h=3.0` + `holeL=32.9` + `holeW=10.84` + `hole_thk=0.6` + `ring_align="bottom"` + `src` 注记; `makeModule`/`clampedModule` 的环形 box 用 `bx(xC,xD,rh,mat,z=(rh-H)/2)`，该偏移使**底边恒与模块底边齐平** (z=-H/2); rh=3 时 box 占 z -5..-2。
- 拉环孔薄片: 位置按 `-H/2+rh+0.05-0.3`、厚 0.6 贴拉环顶面; 该薄片尺寸在场景里也必须与 `/space/mod` 同口径 32.9×10.84 (`holeL=32.9`, `holeW=10.84`），不能再用旧的「段长×0.9 / 宽×0.46」；改 rh 后必须同步重算，旧公式基于高块会把孔浮到拉环上方。
- 多变体页面 (`tools/space_mod_page.py`): 用 `VAR={green,red}` 各自带 `{ring,ringTop,hole,edge,z0,z1,holeFill}` → `partsOf(v)` 生成 PARTS/ALL; `IDS={green:{fr:'cFr',tp:'cTp',sd:'cSd',is:'cIs'}, red:{fr:'rFr',tp:'rTp',sd:'rSd',is:'rIs'}}`; `drawFront/Top/Side/Iso(v,ids)` 全部按 `v.z0/v.z1` 与颜色取参数，`drawAll()` 同时画两套；HTML 在绿区块下加红色四格 (标题写「红色拉环光模块 · 拉环高 3.0mm · 顶面与本体上表面平齐 (z 7.0–10.0)」)。
- **CSS 坑**: 原样式只给 `#pFr{grid-column:1 / span 3}`，新红主视图面板 `#rpFr` 也必须加入同一规则 (`#pFr,#rpFr{grid-column:1 / span 3}`)，否则红主视图只占 1/3 宽，段标签「塑料尾 / 红拉环」和注记会互相重叠/截断。两套视图同页时 `.wrap` 高度改 `calc(50vh - 26px); min-height:380px`，俯/左视注记缩短到一行内避免裁切。
- 「📋 复制整图」按两行拼两套四联 (绿: cFr/cSd/cTp/cIs; 红: rFr/rSd/rTp/rIs); `SPEC.variants` 记录绿/红 ring_h 与对齐方式; 页面标题/`h1` 与 ITEMS 描述写「绿/红拉环」。
- `tools/space_index_page.py` ITEMS 的 mod 描述同步写「绿拉环 41.9 (高 3.0, 底边与模块底边平行) / 红拉环 41.9 (高 3.0, 顶面与上表面平齐)」。
- 红色变体同时提供**独立入口** `/space/modred`（别名 `/space/modred.html`、`/space/mod/red`、`?ring=red`）与 `/space/modred.json`：页面 JS `ONLY_RED = /modred/.test(location.pathname) || Q.get('ring')==='red' || Q.get('only')==='red'`，命中时隐藏绿 `.wrap`/`.sec`、改标题与 h1 为「space/modred · 光模块 (红拉环)」、`body.redonly .wrap{height:calc(100vh - 74px)}`，「📋 复制整图」只拼红色四联；`/space/mod` 仍保留绿+红两套。新增变体必须在 `tools/space_index_page.py::ITEMS` 单独登记一行（如 key=`modred` 名称「光模块 (红拉环) 三视图」，否则用户会说“怎么不在 list 里”），并给 `space_server.py` 补页面/JSON 路由。
- 场景已支持绿/红两种拉环变体：`scene_payload()["module"]` 仍只有几何尺寸口径 (`ring_h=3.0`、孔 32.9×10.84)，每个模块条目带 `ring: "green"|"red"`；渲染统一走 `makeModule(md, xyz, ringVariant)`——绿环中心 z `(rh-H)/2`(底边齐平)、红环中心 z `(H-rh)/2`(顶面与本体上表面平齐)，孔中心绿 `-H/2+rh+0.05-0.3` / 红 `H/2+0.05-0.3`，红环材质 #e5484d / 孔 #4a0d0d。绿/红模块都保持 4 个 mesh 子节点，`modMeshes()`/reindex/搬运逻辑不用改。
- 场景模块数改变后仍验证：用 `__S.scene.traverse` 统计材质 `color.getHex()===0xe5484d` 的网格数应等于红环模块数（每模块 1 片），并抽查红环 mesh 的父 group：ring 中心 z=3.5、厚 3.0 → 占 z 2.0..5.0，模块顶面 5.0；绿环另算。页面句柄是 `__S` (`window.__S.scene/renderer/cam/data`)，不是 `__TSC`。

## 场景页光模块的坑
- `modMeshes()` 用「group 恰好 4 个 mesh 子节点」识别光模块（3 段 + 孔）；**不要给 `clampedModule`（翻转夹爪里的模块）加第 4 个孔 mesh**，否则它会被当成盘里/料盘里的模块参与 reindex/搬运并产生幻影件。
- 用户反馈场景里几何“还没改/仍然很厚”时，先看浏览器实际 mesh 参数，再查 `scene.json` 拉取缓存：页面 `fetch('/space/tray/scene/scene.json?v='+Date.now(), {cache:'no-store'})`，避免旧 `scene.json` 被浏览器缓存造成前后端不一致。
- 渲染取证仍走 `__TSC.renderer.render(__TSC.scene,__TSC.cam)` + `renderer.domElement.toDataURL('image/png')` POST `/space/tray/scene/shot`，再用 vision 复核拉环厚度；`browser_vision` 直接截主画布容易全白。

## 自测
- 打开 `/space/mod` 看 header 高 3.0、绿拉环在底部 3mm；下半部红拉环四视图中红条在顶部、顶面与金属/塑料上表面齐平 (主视标注 3.0 在上、7.0 下)，控制台无报错。
- 截图整页确认红主视图跨整行、无标签重叠；需要时用 canvas.toDataURL 单独导出 `rFr`/`rSd` 核对红条位置。
- `curl /space/tray/scene/scene.json` 核对 `module.ring_h==3.0`; 场景里 `clampedModule` 包围盒在翻转 θ=90° 时厚 22.58(宽)、3mm 拉环段贴模块底面。
- `python3 tools/space_resource_scan.py` → `ok True issues []`; 改完 `systemctl restart zmax-space-8888`。

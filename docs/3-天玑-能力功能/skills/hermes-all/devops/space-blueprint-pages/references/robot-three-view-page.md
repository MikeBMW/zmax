# 参考外部产品新造机器人三视图页 (复用既有底盘)

适用: 用户给外部产品链接 + 要求复用 `/space/<existing>` 的部分几何 (如 `/space/cart` 底盘不要箱体), 在 8888 space 新增一个三视图页。

## 流程
1. `web_extract` 参考产品页, 记下外形/关键宣传参数 (双臂/自由度/视觉/高度); 不要伪造参考产品真实尺寸, 页面 SPEC/页脚明确写「参考外形, 结构口径为本项目设计」。
2. 复用几何: 读现有模块 `SPEC` (例 `space_cart_page.SPEC`: 600×800, 轮 φ150×4, 轴距 500, 轮距 560), 删掉不用的部件 (箱体) 并重定安装面高度; 注明来源。
3. 新页 `tools/space_<key>_page.py`: 导出 `SPEC` + `<KEY>_HTML` (单 HTML + 内嵌 classic script), 包含 主视/俯视/左视/轴测 四联 2D canvas, 页头关键尺寸, `📋 复制整图` (composite + clipboard + openBig)。
4. `space_server.py` 加页面路由 `/space/<key>` (及 .html) 和 json 路由 `/space/<key>.json`; `space_index_page.ITEMS[0]` 置顶带 ★ 的条目 (key, 名称, 关键尺寸, 结构/来源, 时间)。
5. 验收: `py_compile`; 抽 `<script>` 写 `/tmp/<key>_js.js` 跑 `node --check` 必 `JS_OK`; `systemctl restart --no-block zmax-space-8888`; `browser_vision` 逐联看四视图; `/space/list.json` 首项为 key。

## 坐标与投影
- 单位 mm; 机器人正面 +X, 双臂左右沿 Y, Z 向上。
- 双部件可见性: 双臂/双肩左右分离放 主视 Y–Z (沿 +X 看) 才能同时看到两臂; 左视 X–Z (沿 −Y 看) 显示前伸臂与 FOV 侧剖; 俯视 X–Y 标轮距/肩距/FOV; 轴测用 P=(x−y)cos30,(x+y)sin30−z。
- 每视图独立 `U()/V()` 映射; 复用 `limb()` (粗线+描边+圆头), `joint()` (关节圆), `wheel()`, `rrect()`, `dimH/dimV()`, `tagText()` (白描边 halo)。
- 头部顶视觉: 在 +X 面画深色 visor + 中央 D435i 深度条/三镜头 + 左右 RGB 圆; 侧视/俯视用虚线半透明 FOV 扇形向前展开, 标注明确。

## 坑与检查
- 🔴 画圆半径必须用像素比例: `const px=U(1)-U(0); r=20*px`。把绝对坐标 `U(0)` 当半径会画成覆盖整幅的巨大黑圆; 在无 `s` 参数的 helper 里引用外层 `s` 会 ReferenceError 导致整联空白。
- 小高面板 (如右列侧视) 易把机器人画成小点: 调小 pad (`padT≈28,padB≈48,padL≈52,padR≈58`), 显示范围只按机体+臂展 (不要把整段 FOV 尖端算进 scale), 需要时改 grid 行比 (`1.22fr/0.78fr`) 增加侧视高度。
- footer 长文案用 `g.fillText(text, 12, h-10, w-24)` 自动缩放或写短, 防右侧截断; 轴测图别让底部 callout 与 footer 重叠, 可只留顶部 (顶视觉/双臂) callout。
- 主视文字过多会压尺寸线: L/R 臂文字可只放俯视, 主视保留顶部视觉与底盘标签。
- 每次改完重启 8888 后先等 1s 再 `browser_vision`; 看到大黑圆/空白/文字叠压 = 未完成。

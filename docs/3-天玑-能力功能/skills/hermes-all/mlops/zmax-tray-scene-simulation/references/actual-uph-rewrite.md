# 摆盘场景 UPH 实跑口径重写流程

用户说「UPH 不对，要采用 scene_marvin_900 真实数据，没有 880」时，按此流程一次改完所有交付面。

## 1. 取真实数据（不要用理论常量）
- 数据源：`/tmp/zmax_scene_beats.jsonl`（`sid/stat/trep/_ts`，筛 `教师模式启动|教师完成|教师循环结束` 找完整一轮），或录制末帧/900 页面右侧「生产节拍」面板的 HUD，两者对一下。
- 典型完整 7 盘：红4→绿2→黄1，共 210 件，约 780 s。
- 换算：`UPH = 件数 / 阶段秒数 × 3600`，单件 = 阶段秒数 / 件数；只报整线口径时不要写「双臂」。
- 示例历史实跑（2026-12-24 07:22:02–07:35:02）：红 120/255=2.13s/件→1694；绿 60/300=5.00→720；黄 30/225=7.50→480；整线 210/780=3.71→969 件/h。
- 当前**优化配置**（用户给出底线红900/绿660/黄450，要求整线仍 969）：按等余量约 1.34× 底线反算红 1208（2.98s/件，357.6s）、绿 886（4.06s/件，243.8s）、黄 604（5.96s/件，178.8s）。三色同时贴底线只有 722 件/h，不能到 969。HMI/scene 注/配置卡统一显示 1208/886/604，历史 1694/720/480 仅作为实跑依据备注。
- 实时 UPH 曲线目标线改为 `REF=969`；教师整批口径下 `TAKT.activeMs` 在 `TAKT.count>0 && __TEACHER_STATUS.on` 时累计 (含换盘/交接/换夹空档)，避免只算 busy 导致曲线偏高。

## 2. 需要同步改的面（缺一就会对不上）
1. `tools/space_tray_hmi_page.py`：`const CFGS`（uph/ct/li）、`renderCfg` 模板、配置表、`#uph3` 三行、操作指引/帮助表、callout、表头「实测 UPH」。
2. `tools/space_tray_scene_page.py`：静态 `#taktNote` + JS `note`（HUD 底部注释）；不要只改一个。
3. `tools/space_tray_scene_uph.py`：Excel 导出——若旧生成器基于理论/已变更 plan，直接重写成只读取实跑的独立 Workbook（8 表），不要尝试局部修补旧 600 行模块。
4. `docs/tray_system_design.md` §4 / §3.6 / 验收表 / 截图图注：全部换成实跑数值与「整线」口径。
5. `docs/build_tray_design_docs.py`：柱状图 `vals`、坐标轴标题、封面副标题、TOC、图表 caption、HMI 页、节拍页、拆解页、结束页。
6. `docs/assets/fig_hmi_display.png`：HMI 每次改数后必须重新登录/加载/截图覆盖，否则文档仍显示旧 880。
7. `docs/make_tray_design_figs.py` 如有 UPH 标注也一起改。

## 3. 构建与验收
- `cd /home/ubuntu/zmax && ./gui-venv311/bin/python docs/build_tray_design_docs.py`（内部先重跑 `make_tray_design_figs.py`）。
- `py_compile` 全部改动文件 → `sudo systemctl restart zmax-space-8888 --no-block` → 轮询 `curl -s -o /tmp/hmi.html -w '%{http_code}' http://127.0.0.1:8888/space/tray/hmi` 到 200，并 `grep 1208/886/604` + 断言无 `880|1694|720|480|440|7.66` 旧值（注意 450 是当前底线，按上下文/NOT 匹配过滤）。
- 浏览器登录 HMI（`browser_click` 登录门 → sleep 6~10s），用 `browser_console` 读 `document.body.innerText` 验证右栏/指引含 1208/886/604 且无 1694/720/480；视觉看一遍并截图保存。
- 下载导出 `curl 'http://127.0.0.1:8888/space/tray/scene/export.xlsx' -o /tmp/export.xlsx`，用 `openpyxl.load_workbook` 逐 cell 查旧值=0、有 1208/886/604/969。**不要用 raw XML grep 判 880/660**：zip 里的 style id/数字会把 `880` 这种子串误报成内容命中，只有 cell value 才是口径。
- 产物核对：python-docx 读 docx 段落+表格；python-pptx 读每页 shape+table；断言 `880=0, 1694=0, 7.66=0, 1208>0, 969>0`，并把 450/440 的命中打上下文确认是尺寸（如 450mm）而不是旧 UPH。
- 渲染视觉复查：`soffice --headless --convert-to pdf --outdir /tmp/render/{word,ppt}` 分开目录，`pdftoppm` 出节拍页/拆解页/HMI页，`vision_analyze` 看表格不溢出、数值正确。
- 550C 若可达，按双端同步流程 scp tools+docs+assets 并重启 8817/对应服务，md5 对拍；不可达则在回复里明确未同步。

## 4. 常见坑
- 只改 HMI 不改 scene `note`/Excel/Word/PPT/截图：用户会继续抓「对不上」。
- 只改 `CFGS` 不改 `renderCfg` 模板/静态表头：页面仍是旧文案。
- 浏览器缓存：提醒 Ctrl+Shift+R；iframe 可能需强刷。
- 旧静态页 `page_html()` 的 CSS/注释里可能出现 `4500` 这类子串，grep 用 `\b450\b` / 去上下文核对，不要一看到 450 就误改尺寸。
- 生成器里有旧理论表/柱图与旧模块依赖（如 `space_tray_scene_uph.py` 引用了已变更的 plan 函数）：先跑生成器/py_compile，失败就把该生成器重写为干净版本，别在旧死代码上继续叠 patch。

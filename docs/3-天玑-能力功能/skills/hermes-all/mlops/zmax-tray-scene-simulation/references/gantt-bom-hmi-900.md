# 甘特/UPH/BOM Excel 与 HMI 作业流程（900 变体）

- Excel 唯一生成器：`tools/space_tray_scene_uph.py` → `build_bytes()`，9 表：UPH总览 / 三配置UPH / 动作拆解 / 辅助动作 / 甘特图（内嵌 `docs/assets/fig_gantt_900.png`）/ 甘特拆解步骤（红6/绿7/黄6）/ BOM清单（传感器11+执行器9+控制器4）/ 参数与达标 / 口径与来源。HMI 导出 `/space/tray/scene/export.xlsx` 与 `docs/Z100FD_摆盘系统_甘特_UPH_BOM.xlsx` 同源。
- 甘特真实时间线 `TIMELINE` 取 07:22:02–07:35:02 7盘/210件/780s：红255s、绿300s、黄225s；14段=7摆盘+6换盘+1黄盘换夹。
- 图：`docs/make_tray_gantt_fig.py`（matplotlib，Noto Sans CJK，2584×1161）。docs builder 顶部用 subprocess 生成并 `from space_tray_scene_uph import BOM`，Word/PPT 26页新增甘特页+3张BOM页。Word 4列表宽 [22,52,46,52]、5列表 [22,46,40,24,40]（单位mm，总宽172）。
- HMI 作业流程：`GANTT_TRACKS` 三行（红6/绿7/黄6）替代旧五步；`updateGanttHighlight(info)` 读 scene 的 `__TEACHER_STATUS`/`__TAKT_STATE`，用 `_TAG2STEP` 归一标签并高亮 `.gtrack.on/.gstep.on`，`#gStepNow/#gCfgNow/#gActNow` 显示当前步/配置/动作。首次进入页面前 pane 隐藏，用 DOM 查 `.gtrack`（不是 body.innerText）验证。
- HMI 总览「红色拉环·不翻面」按用户要求显示 900（`#uphRed` 静态+JS 强制 900），配置卡仍为实跑 1694；总览指引同步写红900/绿720/黄480。截图 `docs/assets/fig_hmi_display.png` 必须同步重抓为 900，否则 Word/PPT 图文不一致。
- 验证：`py_compile` → `sudo systemctl restart zmax-space-8888 --no-block` → curl 200；浏览器登录后 DOM 检查 `#uphRed`、`#flow .gtrack=3`、`.gstep=19`；启动教师看 `.gstep.on` 与 `#gStepNow`；console 无 JS 错误。

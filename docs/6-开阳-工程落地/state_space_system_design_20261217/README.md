# Z-MAX 状态空间工位系统工程设计方案 V1.1（2026-12-18）

V1.1 在 V1.0（2026-12-17，16 页 Word / 9 页 PPT / 8 表 Excel）基础上增补：单/4 吸盘末端三视图与对比、整体视觉方案与俯角调节、左右腕部相机与 HMI 多视角、VEH.5.422 物理世界导航与换盘调度、单色 30 槽 Tray 全流程、UPH/左右手对比、软件架构与接口约束。

## V1.1 交付物
- `Z-MAX_状态空间工位系统工程设计方案_V1.1_20261218.docx` — 系统设计方案（28 页，A4）
- `Z-MAX_状态空间工位系统工程设计方案_V1.1_20261218.pptx` — 汇报稿（21 页，16:9；已重写：新增 CAM-SUBSYS 相机子系统页 + 带腕部相机手臂三视图页）
- `UPH_节拍与甘特图_V1.1_20261218.xlsx` — 6 个工作表：实测与 UPH 汇总、单吸盘 vs 4 吸盘、左右手对比、模型假设、甘特图_红环批、甘特图_绿环批
- `preview/Word_V1.1.pdf`、`preview/PPT_V1.1.pdf`、`preview/Excel_V1.1.pdf` — 版面预览
- `figures/v11/` — 页面截图（ee/ee4/topcam_dual/camring/arm[cam]/hmi）+ 6 张方案图（vision_layout/system_arch/scenario_flow/uph_compare/nav_pan/fig_camera_subsystem）+ 3 张 arm 局部放大（shot_arm_zoom_front/top/iso）
- `evidence_v11.json` — V1.1 实测数值、相机覆盖、hook 清单、UPH 模型与假设
- `sha256sums_v11.txt` — V1.1 交付物校验
- V1.0 原交付物与 `evidence.json` 保留作历史对照

## V1.1 核心结论（如实口径）
- 状态空间：**97 节点 / 251 连线 / 10 个已启用 hook**（V1.0 为 9 个；新增 **VEH.5.422 物理世界导航** `/space/tray/scene/nav`，别名 `/space/nav`）。
- 末端：
  - `/space/ee` 单吸盘：Festo OVEH-10-H（107.3×50×49.6，415g）+ VAS-15 ⌀15×L20（8.5N），ISO 9409-1-50-4-M6 ⌀63 PCD50；嘴端距法兰 81.6mm，含模块总高 91.6mm。
  - `/space/ee4` 4 吸盘：4×VAS-15 沿 Y 并列，一吸盘一模块（4 件/拍）；名义吸力 4×8.5=34N；间距标称 26–40mm（默认 35，场景 clamp 24–40mm 以适配方盘 24.58mm 与 Tray 37.58mm）；150×30×14 长槽歧管 + 4×(20×24×18) 滑块；总高 105.6mm；本体≈0.63kg、含 4 模块≈0.71kg；4 杯共用 1 台 OVEH-10（同吸同放，无单杯独立阀/压力反馈）。
- 视觉子系统 **CAM-SUBSYS**：把 `/space/topcam`（顶视相机单元）与 `/space/camring`（φ200 环前/环后相机单元）连同立柱 φ140×328、法兰 φ189×12、抱箍 φ146、钢条 22×4×L117.8 作为同一机械/感知总成（1 个子系统）；`/space/camring` 已入 `/space/` 清单。
- 视觉：`/space/arm` 单臂三视图/轴测已画腕部相机（相机与 topcam 同型 90×25×25、FOV87°H×58°V，右腕+52/左腕−52/关切换，p6−28mm·轴 ±52mm侧向，标注“腕部相机”）；顶视单/双视（±57.5，相机中心 z=334、透镜 z≈337，俯 35°，FOV87×58）；φ200 环前/后（±86，z 433..447，透镜 z≈456，俯 35°，`/space/camring` 可 0–60° 实时调，`ringOD` 160–260 联动）；左右腕部 eye-in-hand（FOV58°；HMI ④⑤）；`/space/tray/hmi` 1 大 + 6 小共 7 窗（①场景 ②前视 ③俯视 ④左腕 ⑤右腕 ⑥环前 ⑦环后）。
- VEH.5.422 已实测（场景）：三车位 station(1300,250)/fwd(1300,-900)/aft(1300,1650)，420mm/s；直行 1150mm/2.97s；绕行 4070mm/10.09s；swap 8.65s；load_blue 2.16s；unload_red 2.32s；占用冲突拒绝。
- 方盘换盘已实测（场景 ③ 按钮飞运）：空盘→三层架中层垛顶（+40mm/层，≤7 层），顶层同色 12 件满盘→灰桌原盘位；红盘→YR/YL，绿盘→R/L；只飞入飞出、不用机械臂；空盘 1.1s / 满盘 1.3s 设计动画。**方案要求 VEH.5.422 统一负责换盘路径导航调度；`/space/nav` 的 `swap_pan` 统一动作接入与配方锁代码为 P2 项（当前 ③ 按钮已工作，未宣称 422 统一入口已上线）。**
- 场景实测：左手 ee4 3 批×4=12 件 + 右手单吸盘 12 件并发全量 24 件 / 285s；pitch 24.58→37.58；最小余量 116.9mm。自动调度短批（limit=1，R1/L4 + R1/L1，7 件）可见口径 19.47s、保守节流口径 59.37s（ok=true）。
- UPH（开发模型，非真机验收）：
  - 单/4 吸盘：每拍 4×；保守 25.15s/拍 => 单吸盘 143.1 件/时/臂、4 吸盘 572.6 件/时/臂；30 槽 Tray 30 拍→8 批。
  - 双 Tray 60 件保守模型：红环 **279.6 UPH**（右手 30 拍为主，左利用率 26.7%）；绿环 **240.0 UPH**（左右均单件翻转 29.40s/件）。
  - 右手也换 ee4 的红环外推 985.7 UPH 仅为设计外推，非当前实现；基线 300 未针对新场景宣称达成。
- 单色配方：Tray 3×10=30 槽，必须 30 红或 30 绿、禁止混放；满盘下车/换车/空盘上车后由 VEH.5.522 切 GREEN；当前 30 槽与红/绿分别上料已在场景，强制“拒绝混放”配方锁与 NG 废料盘分流为 P2/P3 代码项。

## 验证命令（本机）
```bash
curl -s http://127.0.0.1:8888/space/state-space/nodes.json | python3 -m json.tool | head -30
curl -s http://127.0.0.1:8888/space/nav
curl -s http://127.0.0.1:8888/space/ee4.json
curl -s http://127.0.0.1:8888/space/skill/orchestrate/last.json
# 页面（需保持场景页在线并位于前台）
# /space/tray/scene  /space/tray/hmi?figure=1
# /space/ee  /space/ee4  /space/topcam  /space/camring  /space/arm
# 自动调度示例（场景页已打开；limit=1 每侧1件）
curl -s -X POST http://127.0.0.1:8888/space/skill/orchestrate -H 'Content-Type: application/json' \
  -d '{"task":"auto","limit":1,"wait":true,"timeout":180}'
```

## 生成脚本
- `tools/build_state_space_design_v11_figs.py` — V1.1 方案图（matplotlib Agg）
- `tools/build_state_space_design_docx_v11.py` — Word V1.1
- `tools/build_state_space_design_pptx_v11.py` — PPT V1.1（21 页，重写含 CAM-SUBSYS/arm camera）
- `tools/build_camera_subsystem_fig.py` — 相机子系统 CAM-SUBSYS 总成图
- `tools/build_state_space_uph_xlsx_v11.py` — Excel V1.1
- V1.0 脚本仍保留：`build_state_space_design_figs.py` / `docx.py` / `pptx.py` / `uph_xlsx.py`
依赖：`gui-venv311/bin/python`（python-docx / python-pptx / openpyxl / matplotlib / pillow）；预览用 `soffice --headless --convert-to pdf`。

## 口径与限制（必读）
- 所有“实测”为 2026-12-18 本机 8888 接口/页面真源/Three.js 场景运行；浏览器 rAF/可见性影响墙钟，故同时列可见快速/保守节流/全量点击口径，不把短批 raw UPH 当承诺。
- 当前为运动学/动画级仿真，`real_send=False`；真实 Thor 控制器、真实相机（顶视/环前/环后/腕部）、外参/手眼标定、帧龄闭环、急停/门/气压安全联锁、8793 授权、真实 AGV/小车地图/避障/安全均未接入/未验证。
- 8888 服务无鉴权，仅本机/局域网使用；禁止映射公网。真机动作必须经 8793 授权并走 Thor 控制器。
- 本版未改动真机控制链路；为让 `/space/arm` 新页面与 `/space/` 清单生效，重启过 `zmax-space-8888` 页面服务（不动真机/8797）。

## 代码文件（现状）
- `tools/space_nav_service.py` — VEH.5.422：现状 actions status/move/swap/load_blue/unload_red（`swap_pan` 为方案要求/P2 接入项）
- `tools/space_orchestrator_service.py` — VEH.5.522：vision→red→green；配方锁为方案/P2 接入项
- `tools/space_tray_scene_page.py` — 末端 R 单吸盘/L ee4、并发上料、换盘 `runHandover()`、导航执行器
- `tools/space_ee_page.py` / `space_ee4_page.py` / `space_topcam_page.py` / `space_camring_page.py` / `space_arm_page.py` / `space_tray_hmi_page.py`
- `tools/space_scene_cmd.py` / `space_exec_service.py` / `space_server.py` / `space_memory_bus.py` / `space_state_space_service.py`

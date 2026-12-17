# Z-MAX 状态空间工位系统工程设计方案 V1.0（2026-12-17）

## 交付物
- `Z-MAX_状态空间工位系统工程设计方案_V1.0_20261217.docx` — 系统设计方案（16 页，A4）
- `Z-MAX_状态空间工位系统设计方案_V1.0_20261217.pptx` — 汇报稿（9 页，16:9）
- `UPH_节拍与甘特图_V1.0_20261217.xlsx` — UPH 模型 + 阶段甘特图 + 动作甘特图（8 个工作表）
- `preview/` — 上述三份文件的 PDF 预览
- `figures/` — 架构图、传感器/执行器布置图、调度执行链路图（PNG，200 dpi）
- `evidence.json` — 实测数据、场景几何、已启用 hook、UPH 模型快照
- `README.md` / `sha256sums.txt` — 说明与完整校验

## 本次核心结论
- 状态空间 97 节点 / 251 连线；已启用 9 个 hook。本轮新增并启用：
  - **VEH.5.522 总调度** `/space/skill/orchestrate`
  - **VEH.5.271 动作执行器** `/space/skill/exec`
  - 其余已启用：252 YOLO、501 场景、435 流形、270 放置、267 IK、261 规划引导、268 翻转 SK13
- 自动调度实测（2026-12-17 22:52:56–22:53:51，`task=auto, limit=1`）：
  - 视觉引导 6.708s；红环上料 22.347s；绿环上料翻面 25.953s；合计 **55.007s / 4 件**
  - 单循环 UPH **261.8**；12 件批 284.9；24 件批 291.4；稳态渐近 298.1
  - 当前开发基线 UPH **300 件/小时（12.0s/件，目标未宣称实测达成）**
- 实时驱动实测：`joint` 300ms 指令往返 480.6ms；页面 80ms 轮询指令、250ms 上报状态；`real_send=False`（仅驱动 Three.js 场景，不下发真机）
- 状态空间页已提供“▶ 自动调度”按钮；`GET /space/skill/orchestrate/last.json` 已修复并可用。

## 验证命令（当前机器，GET 可直接跑）
```bash
curl -s http://127.0.0.1:8888/space/state-space/nodes.json | python3 -m json.tool | head -30
curl -s http://127.0.0.1:8888/space/skill/orchestrate
curl -s http://127.0.0.1:8888/space/skill/exec
curl -s http://127.0.0.1:8888/space/skill/orchestrate/last.json
# 自动调度（场景页需已打开；limit=1 为每侧 1 件，约 55s）
curl -s -X POST http://127.0.0.1:8888/space/skill/orchestrate -H 'Content-Type: application/json' \
  -d '{"task":"auto","limit":1,"wait":true,"timeout":180}'
# 关节直驱（示例，现场先确认安全位；real_send=False）
curl -s -X POST http://127.0.0.1:8888/space/skill/exec -H 'Content-Type: application/json' \
  -d '{"op":"joint","side":"R","q_deg":[-15,25,-115,-125,75,-5],"dur_ms":300,"wait":true}'
```

## 生成脚本
- `tools/build_state_space_design_figs.py` — 生成 figures/*.png
- `tools/build_state_space_design_docx.py` — Word
- `tools/build_state_space_design_pptx.py` — PPT
- `tools/build_state_space_uph_xlsx.py` — Excel
依赖：`gui-venv311/bin/python`（python-docx / python-pptx / openpyxl / matplotlib）

## 口径与限制（必读）
- 实测为浏览器 Three.js 场景页的**自动调度墙钟**（无头会话 rAF 节流，数字偏保守）；动作计划时长见 Excel `01_节拍实测`/`04_甘特图_动作`，不用于 UPH 分母。
- 真实 Thor 控制器、真实相机/标定、急停/门/气压联锁、NG 废料盘分流为**未验证/未接入项**；Three.js 是运动学仿真，不能宣称伺服/动力学或真机控制。
- 8888 服务无鉴权，仅本机/局域网使用；禁止映射公网。真机动作必须经 8793 授权并走 Thor 控制器。
- 本轮重载了 `zmax-space-8888` 服务使 522/271 路由、修复与状态空间页按钮生效；未改动真机控制链路。

## 代码文件
- `tools/space_scene_cmd.py` — 场景指令通道（cmd.json?since=N / cmd_ack / arm_state）
- `tools/space_exec_service.py` — VEH.5.271 动作执行器
- `tools/space_orchestrator_service.py` — VEH.5.522 总调度
- `tools/space_server.py` / `space_memory_bus.py` / `space_state_space_service.py` / `space_tray_scene_page.py` — 路由、页面按钮与场景轮询接入

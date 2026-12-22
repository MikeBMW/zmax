# /space/tray/scene 工位场景页 · 数据流与结构 (2026-12)

## 文件结构 tools/space_tray_scene_page.py (8040 行, 单文件)
- 1–1108 行: Python 后端 (scene_payload 161 / _side_plan 520 / plan_payload 715 / corridor_* 735–1000 / save_home_pose 51)
- 1109–7976 行: `SCENE_HTML = r"""…"""` 整页字符串 (CSS 102 行 + 标记 73 + JS 6686 行, 235 个 JS 函数, 41 处 fetch)
  - 7083 `_driveQ(side,qGoal,ms)` 插值 → 6905 `setArmQ` → 1879 `updateArm` → 1873 `armPoints`/urdfFK → 6483 `draw` (WebGLRenderer)
  - 6972 `jog()` 手动点动(纯本地, 无 fetch); 7954 `_pushState` 250ms → POST /arm_state; 7931 `_pollCmd` 80ms
  - 7795 `_execSceneCmd` kind: joint / tcp(ikSolve) / action(vision,load_red,load_green,load_model,load_intact,stop,reset) / nav
  - 模型环: runModelLoad 7477→/smolvla_action 7411; runIntactLoad 7641→/intact_action 7606
- 7977–8040 出口: page_bytes / scene_bytes / plan_bytes / ik_bytes(读缓存 space_tray_scene_ik.json) / three_js_bytes; __main__ 自检 assert n==24 已过期(实际 114)
- 关键: >1109 行是 JS 字符串, VSCode Python 断点打不中, 要浏览器 F12; plan_payload (715/717) 只在 GET /space/tray/scene/plan.json 时触发, 打开页面只触发 scene_payload(161)
- 本地 three.module.js = r160 (1.27MB), WebGLRenderer

## 仿真臂驱动链 (real_send=False, 不碰真机)
状态空间 action → VEH.5.271 动作执行器服务 POST /space/skill/exec (tools/space_exec_service.py, op=joint|tcp|action)
→ tools/space_scene_cmd.py 进程内存队列 submit/replace (pending→running→done/error, 80 条历史, client 粘性 3s)
→ 场景页 80ms GET /space/tray/scene/cmd.json?since=N&client=… → _execSceneCmd → _driveQ → Three.js 臂
→ POST cmd_ack + 250ms arm_state → space_scene_cmd.ack/set_page_state → GET arm_state.json 给调用方
总调度 VEH.5.522 (tools/space_orchestrator_service.py) 也 POST /space/skill/exec 编排 视觉→上料→翻面。

## 同名消歧: VEH.5.271 有两面
1) 画布节点契约 src/lerobot/middleware/nodes/n_l2.py: in1←5.267 in2←5.264 in3←5.424; out1→5.277(机器人执行器) out2→5.262; 话题 ss.node.VEH.5.271.<port>; PURE=False 只直通; 实现 exec_dispatch_impl.py 只读 ss_live/exec_state.json + exec_events.jsonl (不下发)
2) 8888 进程内模块 space_exec_service.py (/space/skill/exec) — 与状态空间主循环进程不同 (zmax-ss-canvas-loop = ss_canvas_loop.py --hz 10 / start.py); zmax-space-8888 = space_server.py pid
关系: zmax_data/state_space_hooks.json 把画布节点 VEH.5.271 hook 到 GET /space/skill/exec (状态探针)
统一执行器 run_hooked (tools/space_state_space_service.py:1246): 启用节点按 links 拓扑序, MB.upstream_values → MB.call_hook → MB.put + executor_last.json

## 进程内总线 vs 指令队列
- space_memory_bus.py: latest-value dict (node_id→value+ts/seq/age), put/get/upstream_values/call_hook
- space_scene_cmd.py: 命令队列, submit/poll(since,client)/ack/wait_cmd
- 统一可行方案: 一张 id→消息记录 dict (_T) + _latest topic→id 索引, kind=state|cmd 区分; state 覆盖留 1 条, cmd 保留状态机/历史 80 条/裁剪; 两个模块留兼容壳转调

# 场景 GoalDiT 服务与摆盘接入要点

## 服务口径

- 场景策略是 `intact_scene_dit_dagger` 的 SceneGoalDiT（24 维 skill-only 条件），HTTP 真前向在 `/space/model/api/intact/chain/flow_goal`，由 `tools/space_intact_bridge.py` 与 `tools/intact_model_service.py` 提供。
- 条件 = 当前帧 INTACT ViT `z_t`（192d） + `skill_ctx`（24d：live q0/π + 锁存的参考样本 goal_q/grip/progress/wp）；输出 `action_chunk` / `dq_chunk` 与 `cycle_len`。
- `/space/state-space` 统一执行器里 `VEH.5.348` 应指向 `chain/flow_goal`，不要再指向旧的 806d `/chain/flow`；模型阶段验收看 `cond_dim=24`、`dit_weights` 与 `cond_source`。

## 摆盘任务域（最容易接错的一步）

- 场景训练/评估的任务域是 **YOLO → task_plan 的「桌面方盘源件 → tray 空槽」**：`PLAN_RUN.sides[].steps[].mod` / `slot.xyz` / `mod_id`；页面查找源件用 `MODBY_ID[mod_id]` 或按 `mod.xyz` 最近且在桌面的模块。
- 不要用 `_redSrcSlots()` 作为 INTACT 摆盘源：它取的是后灰桌红环源盘（x≈-660），与 INTACT 场景数据集域（桌面方盘 x≈535..765）不同；拿错源件会出现模型一直在与源件无关的区域运动。
- 页面 `action=load_intact` / `runIntactLoad` 没有 `PLAN_RUN` 时先走一次视觉引导冻结计划；计划缺失/源件找不到要明确报错，不要静默改成别的源。
- 三处都要有 `load_intact`：`space_tray_scene_page.py` 的 `_execSceneCmd`、`space_exec_service.py` action 白名单、`space_orchestrator_service.py` 的 `auto_intact`/`intact_load` 映射；漏一处页面会报 `unknown action: load_intact`。

## 参考周期选择（模型驱动的根因风险）

- `_live_skill_ctx()` 在首次 `align/reset_goal` 时，只按「离当前 q0 最近的 approach 样本」选参考周期。从 home 姿态启动时容易选中 **tray 上方横向扫描的 approach 周期**，而不是计划源件的取放周期。
- 现象：对齐后 `ref_q0` 映到 tray 区域，`ref_k` 按步递增，TCP 在 tray 上方来回，mid-chunk 虽可能经过源件并触发吸附，但不会按 `approach → pick → lift → over → place → retreat` 下探落槽。
- 先核参考周期再归因模型：读 `samples_meta.json` 中 `ref_k` 对应行的 `wp/tcp/goal_tcp`，确认它覆盖计划的 `p`（源件）和 `s`（目标槽）；只看到 `ref_wp=approach` 不算对。参考周期由 home 最近 q0 选出时应改为按计划源件+槽位选，或显式传 `ref_k`/target hint。

## 几何 latch 与真实性

- 训练数据里 pick 时 TCP 约在源件中心 z−11mm，place 时约在槽心 z+10mm（TCP 是吸嘴/末端点，不是法兰）。页面 `_intactStep` 执行模型 `dq_chunk` 的每个子步后调 `moveFn` 做几何判断。
- 吸附/落槽阈值要贴合真实位姿：水平 ≤ ~28mm 且 z 落在 pick/place 窗口内；不要用「xy≤57mm、z 在源件上方 105mm 内」这类宽 latch，否则模型还在 approach 高位就会吸件/落件，物品会凭空跳。
- 收紧后发现 `已抓取但未到槽`，先读 `window.__INTACT_LOAD_LAST.rows` 的 `ref_k/ref_wp/tcp_after` 和 attach 时 TCP；判断是参考周期错还是动作没下探，不要直接断言“模型没学会”。
- 汇报时如实写清：臂轨迹由 GoalDiT 生成；物件吸附/落槽是页面几何 latch；若 latch 阈值很宽要标注，不能把它说成毫米级抓取精度。
- 页面/服务侧自验：`window.__INTACT_LOAD_LAST` 应给 `ok/placed/results[{src,dst,attach,place,chunks,ref_k,cond_dim,cond_source,goal_q}]`；`results[].src/dst` 要来自 `PLAN_RUN` 而不是写死的红环源坐标。

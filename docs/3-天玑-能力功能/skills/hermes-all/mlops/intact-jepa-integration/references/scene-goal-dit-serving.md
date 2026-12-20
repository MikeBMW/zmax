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
- 先核参考周期再归因模型：读 `samples_meta.json` 中 `ref_k` 对应行的 `wp/tcp/goal_tcp`，确认它覆盖计划的 `p`（源件）和 `s`（目标槽）；只看到 `ref_wp=approach` 不算对。

### 定式：几何候选 + 真模型在环预检（不要只手选一个最近周期）

1. **按计划几何出候选**：`bridge._ref_candidates(side, pick_xyz, place_xyz, n)` 遍历完整训练周期（`approach→pick→lift→over→place→retreat`），按周期 pick/place TCP 到计划 `p/s` 的距离排序；HTTP 路由 `POST /space/tray/scene/intact_candidates {side,pick_xyz,place_xyz,n}` 返回 `candidates[{k,score,...}]`。
2. **候选数要够到偏移补偿周期**：模型有约 37mm 级残差，正确参考周期在几何排序里不一定是第 1 名（实测目标 pair 的 `k=147` 排第 3，`n=2` 会漏掉它，`n=3` 才包含）。
3. **页面模型在环预检**：`_intactPreflightPlan(side, steps, nCand)` 对冻结计划的每个 plan step 取 top-N 候选，调用 `intact_action`（`align:true, reset_goal:true, latch_goal:true, pick_xyz, place_xyz, start_k:k`）拿 `ref_q0`，再以 `ref_q0` 调一次拿 `dq_chunk`。不真正动臂；模型输出按行累加 `q` 后用页面纯 FK `tcpOf(q, arm.base)` 得预测轨迹：`pick=rows[0]`，`place=rows[5]`（8 行周期）或 `rows[3]`（6 行周期）。评分 `d(pick_pred,p)+d(place_pred,s)`（3D 距离），取最小 `{idx,start_k}`。
4. **实际执行按选中的 pair**：`runIntactLoad` 把计划步顺序改为 best.idx 优先，并把 `hint.start_k` 透传到 `_intactStep` 两处 `intact_action` POST（align 与 flow 都必须带 `start_k`；只带一次会回落几何 best）。真实 chunk 仍由 GoalDiT 调用生成，预检只选择计划步/参考周期，不替代模型动作。
5. **证据与陷阱**：预检记录 `window.__INTACT_PREFLIGHT={best,tested[...]}`，计划步骤可用 `window.__INTACT_PLAN_ITEMS(side)` 查看；跳过/重排计划步后进度数用 `report.length` 写 `MODEL_LOAD.placed/INTACT_LOAD.placed`，不要用计划下标 `i+1`（否则 `limit=1` 选中 plan_step 6 会误报 `placed:6`）。
6. **实测验收**：`auto_intact` `limit=1` 全链 `ok=true`（vision 3.5s + models 1.4s + intact_load 11.6s，总 16.5s），选到 plan step 2 / `k=147`，attach dist_xy 8.3mm（dz 7.2）、place dist_xy 7.7mm（dz 1.7）、`chunks=1`、`cond_dim=24`。

## 参考周期自检（旧链路判据）

- 若仍只按 q0 选周期：页面 `_INTACT_LOAD_LAST.rows` 的 `ref_k/ref_wp/tcp_after` 会显示 TCP 在 tray 上方；attach 可能发生在下一周期（如 `k=147` 未吸到、`k=153` 才吸附），后续周期目标槽与计划 `s` 不匹配。
- 模型残差不能靠放宽 latch 掩盖：先用 `__INTACT_PREFLIGHT.tested` 的 `d_pick/d_place` 选出误差最小的 plan/ref pair，再按严格 28mm latch 执行。

## 几何 latch 与真实性

- 训练数据里 pick 时 TCP 约在源件中心 z−11mm，place 时约在槽心 z+10mm（TCP 是吸嘴/末端点，不是法兰）。页面 `_intactStep` 执行模型 `dq_chunk` 的每个子步后调 `moveFn` 做几何判断。
- 吸附/落槽阈值要贴合真实位姿并保持收紧：attach `dxy<=28 && dz>=-35 && dz<=30`；place `dxy<=28 && tc[2]<=s[2]+35 && tc[2]>=s[2]-15`（`s` 是槽心落件 z）；不要用「xy≤57mm、z 在源件上方 105mm 内」这类宽 latch，否则模型还在 approach 高位就会吸件/落件，物品会凭空跳。
- 收紧后发现 `已抓取但未到槽`，先读 `window.__INTACT_LOAD_LAST.rows` 的 `ref_k/ref_wp/tcp_after`、attach 时 TCP 和 `__INTACT_PREFLIGHT.tested` 的预测误差；判断是参考周期错还是模型残差（或 latch 窗口未真正经过落槽位姿），不要直接断言“模型没学会”。
- 成功判据（RESULTS）看 `attach.dist_xy/dz`、`place.dist_xy/dz`、`chunks` 与 `ref_k`；目标应是模型预测 pick/place 都进窗口（实测 8.3/7.7mm，dz 7.2/1.7），而不是高位 latch 后物件瞬移落槽。
- 汇报时如实写清：臂轨迹由 GoalDiT 生成；物件吸附/落槽是页面几何 latch；若 latch 阈值很宽要标注，不能把它说成毫米级抓取精度。
- 页面/服务侧自验：`window.__INTACT_LOAD_LAST` 应给 `ok/placed/results[{src,dst,attach,place,chunks,ref_k,cond_dim,cond_source,goal_q}]`；`results[].src/dst` 要来自 `PLAN_RUN` 而不是写死的红环源坐标。

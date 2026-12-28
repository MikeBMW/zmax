# 节拍 / 等待诊断 / 两臂不再互等 (alt_piece 队列)

## 先把「中间总在等很久」量出来，别先怀疑 8888 堵线程/网络

1. 读 `zmax_data/state_space_fusion.jsonl` 该 session 的记录。每条 `iso` 是**结束**时刻，`start = iso - elapsed_ms/1000`。
2. 相邻记录 `next.start - prev.end` = 空等 gap（换 tray/换盘/handover 通常 3~9s 一次，总量常只占 5~10%）。
3. 其余时间都在 `alt_piece` 轨内；按 kind 统计每拍耗时：
   - 红 ~10s/拍（ee4 4 件 + 单吸盘 1 件并行，6 拍/盘）
   - 绿 ~25~39s/拍（翻面路径 + 每拍 1~4 件，9~10 拍/盘；单件 1 件也要 25s，是翻面路径慢）
   - 黄 ~22s/拍、15 拍/盘（薄片夹逐件 + 慢放）
4. 对照 `job['log']` 的 `alt_piece(… 服务端规划 N件)` 行核对件数与 elapsed。
5. 页面是在等限速轨迹回放：每航点 `await _flipArmTo` / `_armAnim`（平移≤1200mm/s、关节≤2.0rad/s，梯形加减速），两臂等两边都完成才算一拍。plan_ms 亚毫秒、YOLO ~0.3~0.8s/拍、cmd 轮询 ~0.3s、拍间 pause 0.35s 都是小头。

## 黄色慢放 3→2（两处必须同改）

- 页面 `_redSideRun`: `const APPROACH_SLOW = YELLOW_SLOW ? 2 : 1;`
- 服务端 `space_tray_action_plan._red_single`: `slow = 2 if kind == "yellow" else 1`（emit 到 move 的 `slow` 字段）
- 主路径走服务端 `action_seq`（`seq=red_single`），只改页面不生效。
- 验证：直接调 `space_tray_action_plan.action_sequence({"seq":"red_single","side":"R","kind":"yellow","piece_ring":"red","cup":60.0,"thin":True,"dir_src":"cw","dir_tray":"ccw","items":[...],"slots":[...]})`，查 actions 中 move 的 `slow==2`，3 件应得 ~30 actions。

## 两臂不再互等（各排各的队）

- 页面 `runAltPiece`: 不再 `_armSyncStart`，改为 `window.__ARM_SYNC=null`。否则 `_armAnim` 每航点 `arrive(side)` 会等另一臂（4s 超时兜底），且步末要等慢臂。
- 页面 `_altCaps(kind, r4, l4)` 决定一次动作每侧最多做多少件，经 `_altSrvPlan(..., sideCaps)` 放进 body `side_caps:{R,L}`：
  - 黄色薄片夹（两侧 single）: 3 件/侧
  - 红色: 单吸盘侧 2 件、ee4 侧 8 件（=2 批）
  - 绿色: 单吸盘侧 2 件、ee4 侧 8 件（=2 批）
  - 配平原则: ee4 一批 4 件远快于单吸盘/薄片夹逐件；按每拍实测时间配平两侧，避免把件数平均分导致慢臂变瓶颈（比旧同步还差）。
- 服务端 `space_tray_scene_task.alt_plan`: 读 `side_caps` → `_cap(sd)`，`_alt_alloc_single_tray(free_slots, srcR, srcL, r4, l4, capR, capL)`:
  - `want(nsrc, is4, cap)`: 单吸盘 need=1、ee4 need=4（cap 向下取整到 4 的倍数），受 nsrc 限制。
  - 分配 R 先、L 后；给 L 预留最少 1 槽/1 批（`minL`）防止 R 吃光 pool；ee4 用 `_alt_pick_row_window(pool, side, 4)` 反复取同排连续 4 空槽；单吸盘 R 取 y 最小、L 取 y 最大。
  - 单侧件数: `_c>0` 时 single 侧 `n=min(len(src),len(slots),_c)`；ee4 侧 `nb=max(1,_c//4)` 批 `_alt_red4_batches(src,slots)[:nb]`。
- 页面把 `sR.n`/`sL.n` 当 limit：`_redSideRun(side, gen, lim, info, s)`、`_flipSideRun(side, gen, lim, info, s)`（内部按 `_srvPieces` 逐件循环）、`_redSideRun4L(side, gen, lim, info, s)`（按 `mb=floor(lim/4)` 批循环）。
- 绿色 L ee4 多批: `_greenFlip4L` 只处理 `bl[0]`，在 `runAltPiece` 里用循环包：
  ```js
  const raw=(sL.batches||[]).filter(b=>((b.items||[]).length===4)&&((b.slots||[]).length===4));
  const nb=Math.max(1, Math.min(raw.length, Math.floor((sL.n||4)/4)));
  for(let bi=0; bi<nb; bi++){ const _r=await _greenFlip4L('L', gen, infoL, {batches:raw.slice(bi, bi+1)}); if(!_r) break; }
  ```
  **必须传原始 `sL.batches`（含 `pitch_src/pitch_dst`）**，不要传 `_srvBatches` 映射后的 `{pitchSrc,pitchDst}` 对象——二次映射丢 `pitch_src` → `ee4 间距超出范围 NaN→NaN`。
- `_flipSideRun` 的 `_useSlots` 取 `slots[i] || info.slots[i]`（`slots` 来自 `_srvPieces`，即服务端 alt 分配的槽），不要只用 `info.slots[i]`，否则多件时槽位与分配不一致。
- 验证（服务端无需浏览器）: 合成 payload（12 件源盘单排 pitch≈28mm、tray 3 排×10 槽 y 向 pitch≈28mm，`_alt_red4_batches` 校验源/槽 pitch 24~40mm；源盘若多排同 y 重叠会凑不出 4 件连续批）POST `/space/plan/task_plan` 或直接 `space_tray_scene_task.alt_plan(payload)`，查两侧 `n/batches/pieces` 与所有 `slots` 的 `(rc0,rc1)` 不重复，以及 free 少时留槽。
- 页面 JS 自检: 抽最大 `<script>` 块存 `.js` 跑 `node --check`。

## 服务端 py 改动必须重启 8888

- `space_plan_service` / `space_tray_scene_task` / `space_tray_action_plan` 被 8888 进程 `sys.modules` 缓存（函数内 `import` 不等于 reload）；只有页面模板 `space_tray_scene_page.py` 热加载。改完服务端 py 需 `systemctl restart zmax-space-8888`（重启须用户点名，禁止自重启）。
- 生效自查: 对运行中的 8888 POST `/space/plan/task_plan` `{"mode":"alt_piece","kind":"yellow","single_tray":true,"side_caps":{"R":3,"L":3},"sides":{...3件...},"free_slots":[...6槽...]}` — 旧进程返回 R/L 各 1 件，新进程返回 R/L 各 3 件。未生效前别让用户刷新页面重跑验证。
- 验收抓取成功率（黄色 APPROACH_SLOW=2 后）: 重跑 7 盘后查 runtime/fusion log 的每拍 `alt_piece ok` 与 `服务端规划 N件`、`mixed_eject` / `tray_ring_counts`、`失败: ...` 行；看黄色每盘 30 件是否 5 拍内满盘且无叠放/混色。

# 融合流程“中间总是等很久”的口径与原因

## 先定性: 不是卡死，是动作回放慢
用户问“为什么中间总等很久”时先量数据，别猜：

从 `zmax_data/state_space_fusion.jsonl` 按 `session` 过滤记录（`GET /space/state-space/runtime` 的 `job.payload.session` / `job.fusion_session`）：
- 每条 record 的 `iso` 是**该拍结束时刻**，`elapsed_ms` 是整拍耗时（含 cmd 轮询 + YOLO 双相机离屏渲染推理 + 服务端 plan + 两臂轨迹回放；rule 模式 plan 约 0.1ms、YOLO 约 0.3~0.8s，其余基本都是轨迹回放）。
- 拍开始 = `iso - elapsed_ms`；同一拍两臂并发，等两边都完成才算一拍。
- 空等 gap = 下一拍开始 − 上一拍结束；归到 tray_swap / handover / prepare_yellow / 换阶段。

实测 7 盘 210 件 80 拍样例：总耗时 22 分 06 秒，其中 1224.6s (~92%) 在拍内回放，空等总共 ~102s（每次 3~9s）。按颜色：
- 红盘: ~10s/拍（4 吸盘一拍 4 件，6 拍/盘，~1300 件/h）
- 绿盘: ~31s/拍（30 件/盘 9~10 拍，~360 件/h）
- 黄盘: ~22s/拍（30 件/盘 15 拍，~350 件/h）
所以“中间等很久”＝第 5 盘绿色开始单拍从 10s 变 25~40s；单件绿 1 件也要 ~25s。

## 为什么绿/黄慢（代码依据）
- 页面 await 每个航点：`_flipArmTo` 每一段都按回放限速走完再下一步（平移 ≤1200mm/s、关节 ≤2.0rad/s，见 `_spd/_jsp`；每件 6 航点 approach/pick/lift/over/place/retreat）。
- 绿件要绕翻转电机翻 180°（灰桌→翻转电机→tray，路径更远且抬到 `Z_FLIP=430`，多若干航点）；且源盘常只剩 1~5 件，一拍只能规划 1~4 件（见日志 `服务端规划 1件` 却 25s）。
- 黄件故意慢+大回环：`APPROACH_SLOW = YELLOW_SLOW ? 3 : 1`（薄片夹接近取件位整段×3 慢放）；薄片夹要抬到 `Z_RED=380` 绕翻转电机；一拍只放 2 件。
- 小头：每拍 YOLO 双相机离屏渲染+推理 0.3~0.8s、cmd 轮询 ~0.3s、`step_pause_s=0.35s`。

## 提速杠杆（先验证抓取成功率再改）
- 黄 `APPROACH_SLOW` 3→2；
- 绿 4 吸盘等凑满 4 件再走 / 提前补盘节奏；
- 两臂不互等（各自做完接自己的下一件，不再每拍等两边 allSettled）。

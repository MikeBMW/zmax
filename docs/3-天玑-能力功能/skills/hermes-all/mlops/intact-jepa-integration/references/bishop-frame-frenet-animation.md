# INTACT-Frenet Bishop 标架输出动画（/space/model/intact）

## 口径
- 当前模型：`reports/intact_frenet.pt`（`INTACTFrenet`，`FRAME_MODE="bishop"`，`src/lerobot/manifold/corridor_frenet.py`）。
- 输出：每拍 `Δ=(Δs, ΔdN, ΔdB, ΔωN, ΔωB, ΔωT)`；用 `CorridorFrame.to_pose(s_pred, 0.0, dN_pred, dB_pred, omega_pred)` 反投影到世界坐标。
- 页面文案必须写清「真机验证折最佳连续窗口（理想最佳值口径）」，不能说成当前场景实时推理；当前场景 `intact_scene_vit_r` 的 `dq6/action_chunk` 是另一个区，不要混。

## 生成脚本（tools/frenet_anim_export.py）
1. 用 `gui-venv311/bin/python`（torch 2.7）运行；不要用无 torch 的系统 python。
2. 数据集从 `intact_frenet_data.build_dataset(TRAJS)` 取 `obs/state/prev/tgt`；`TRAJS` 包含 `real_traj_demo.json`、`real_traj_teach.json`、`phase251_20261124/geo_raw.json`。
3. 复现训练脚本 `train_intact_frenet.py` 的 fold0 标准化：`blk=np.arange(T)//25`, `tr=np.where(blk%5 != 0)`, `mu/sd` 只用 `tr`；模型 `INTACTFrenet` load_state_dict，输出反标准化 `pred=out['delta']*sd_g+mu_g`。
4. 🔴 重建样本映射时必须**先 vstack 全部文件的帧再按相邻距离 >60mm 切段**（与 `build_dataset` 完全一致）；逐文件各自切段会得到 684 而不是 687 个样本，窗口与模型口径错位。重建后校验 `len(rows)==len(tgt)` 且重建 `tgt` 与 `D['tgt']` `max diff <=1e-6` 才继续。
5. 只在单条轨迹文件内的连续原始帧 run 里选窗口（避免跨文件拼接的段）；窗口评分用度规加权误差 `w=[1/6, 1/0.3, 1/0.3, 1, 1, 1]`。`FRENET_ANIM_WIN` 可调；实测 `WIN=24` 最佳窗口 `axial 4.49mm / radial 0.448mm / rot 7.46°`，更长窗口（56）误差升到 radial≈5.9mm，默认用短窗口。
6. 每帧输出：当前状态 `s/dN/dB/omega`、参考点 `ref`、Bishop 基底 `T/N/B`、`pred_delta`、`gt_delta`、`p_model`（下一拍预测）、`p_ideal`（真值下一拍/理想最佳），以及 `corridor` 中心线与 `model_path/ideal_path`。`to_pose` 的 `d_T` 传 0（数据集 state 只保留 `s,dN,dB,omega`）。
7. 输出 `reports/frenet_anim.json`；页面通过已有静态路由 `GET /space/reports/frenet_anim.json` 读取（`/space/reports/` 白名单已放行 JSON，不需要新端口/新 API）。

## 页面（tools/space_model_page.py）
- 区块标题「当前模型 · Bishop 标架输出动画（理想最佳值）」；canvas `#frenetCv`，图例：蓝=管道中心线 γ(s)、橙=当前模型输出 Δ、青=理想最佳(真值) Δ、T红/N绿/B蓝 triad；打开自动循环，带播放/暂停按钮；底部动态显示帧号、`s/dN/dB`、模型 Δ、理想 Δ、单帧误差。
- `space_server.py` 的 `/space/model/intact` 是 handler 内 `import space_model_page as _MP`；若 8888 进程此前已请求过该页，模块缓存仍是旧页面，改完必须重启调试会话/systemd 再强刷；页面 HTML 与 `/space/reports/frenet_anim.json` 可分别用 `curl` 回读确认。
- 验收：`py_compile` + 抽页面 `<script>` `node --check`；live 页面 `fetch('/space/reports/frenet_anim.json')` 200；浏览器 console 用 `getImageData` 计橙/青/蓝像素 >0、`#frenetLegend` 帧号/数值随动画变化、`js_errors` 空。

## 550C 自主闭环：自采集 → 5 折训练 → zero/last_prev 对照（不上线除非过闸）

全流程在 550C 本机完成（脚本 `tools/frenet_self_loop.py`，本机仓库与 `/home/intel/zmax_550c/tools/` 各一份）：

1. **采集源（只读、无需别的机器）**：550C 本机 `http://127.0.0.1:8811/pose` 是 ros2 `/robot/tcp_pose` 真值（~20Hz，字段 `x/y/z` 米、`qx/qy/qz/qw`、`age_s`、`stale`、`age_src`）。空闲时也新鲜（age≈0.005s、位置不动），所以必须按**运动**过滤，别按新鲜度判活。
   - 55C 还有 enp2s0 `192.168.23.70/24`，与 Orin `192.168.23.66` 同网段可达；但采集闭环不依赖它。
2. **运动段口径**：按「时间断 >1s 或跳变 >60mm」先粗分；每段要求 ≥25 帧、路径 ≥80mm；去掉首尾累计位移 <3mm 的静止帧；内部连续静止（位移 <0.05mm/拍）超过 ~30 帧剔除。存 `zmax_data/frenet_self/self_<ts>.json`：`{frames:[{p:[x,y,z] mm, q:[w,x,y,z]}]}`。
   - 🔴 8811 给的是 `qx,qy,qz,qw`，而 `intact_frenet_data._quat_to_R(q)` 要 **`[w,x,y,z]`**；存盘前必须重排并归一化（`p` 由米 ×1000 转 mm）。用合成运动轨迹跑 `build_dataset([file])` 能看到 `n_segs=1, n_samples=N-1` 即格式通过。
3. **停闸（数据不够直接停）**：`build_dataset([new_file])` 的 `n_samples < min_new_samples`（默认 150）或 `n_segs < 1` → 删掉该碎片文件、写 `loop_log.jsonl` 的 `stopped_insufficient_data` 并 `exit 0`；**不训练**。
4. **训练**：在 `intact_frenet_data.TRAJS` 里通过环境变量 `FRENET_EXTRA_TRAJS`（冒号分隔，**import 前设置**）追加全部 `frenet_self/self_*.json`；`train_intact_frenet.py` 用 `ZMAX_ROOT=… DEVICE=xpu EPOCHS=400 VA_PHASE=0..4` 跑 5 折（blocked CV，block=25），从 stdout `[eval]` 行解析每折 `intact_frenet/zero/mean/last_prev`。
5. **不上线纪律（必须做备份还原）**：`train_intact_frenet.py` 每折都会覆盖 `reports/intact_frenet.pt`（该文件是 `/space/model/intact` 与影子 worker export 的源）。闭环脚本在训练前把它备份到 `zmax_data/frenet_self/_live_backup.pt`，训练后把最后一折模型另存 `reports/intact_frenet_lastfold.pt` 并**无条件还原 live 权重**；只有过闸才复制 `lastfold → reports/intact_frenet_candidate.pt`，绝不自动替换在役权重。
6. **门槛（5 折均值）**：`axial < zero.axial` 且 `axial < last_prev.axial` 且 `rot <= last_prev.rot * 1.05`；否则 status `rejected_no_gain`。结果写 `reports/intact_frenet_self_eval.json`（每折指标 + `gate` + `promoted:false`）与 `zmax_data/frenet_self/loop_log.jsonl`。
7. **调度**：550C `crontab` 加 `7 * * * * /usr/bin/flock -n /tmp/frenet_self_loop.lock /home/intel/train_venv/bin/python /home/intel/zmax_550c/tools/frenet_self_loop.py --collect-sec 900 --min-new-samples 150 >> …/frenet_self/cron.log 2>&1`；`flock` 防重入。
8. **验证闭环**：arm 静止时跑 `--collect-sec 5` 应看到 `polls_ok≈100, valid_segments=0 → stopped_insufficient_data rc=0`、不产生训练输出；用合成运动轨迹校验采集文件格式与 `build_dataset`；用假 fold 指标校验 `summarize()`/门槛布尔。
9. **结论口径（别把算力当瓶颈）**：550C XPU 上原生动作头单次 ~89s、Bishop 400 epoch×5 折 ~18min；实测原生 `val_mae 9.10°` vs zero 9.90°（只赢 0.8°），Bishop 5 折 `7.51/3.09/7.16°` vs zero `15.75/3.26/6.19`、`last_prev 6.96/2.79/6.60`（轴向好于 zero 但未超 last_prev，旋转甚至差于 zero）。瓶颈是数据量（仅 3 条轨迹 687 样本），要先加真机运动数据再说提升。

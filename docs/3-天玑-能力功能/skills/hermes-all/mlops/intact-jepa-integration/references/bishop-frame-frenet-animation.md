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

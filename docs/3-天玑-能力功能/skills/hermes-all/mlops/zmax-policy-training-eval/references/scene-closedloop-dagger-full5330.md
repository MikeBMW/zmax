# 场景闭环/DAgger 全量 5330 训练 (INTACT · SmolVLA)

## 产物/路径
- INTACT skill-only 24d DiT: `zmax_data/stable-wm-cache/checkpoints/intact_scene_dit_dagger/weights.pt` (r3)
- SmolVLA scene action head: `.../smolvla_scene_head_dagger/action_model.pt` (r2) + `state_stats.json`
- 脚本: `tools/scene_closedloop_common.py`, `tools/train_scene_intact_dagger.py`, `tools/train_smolvla_full_dagger.py`
- 报告: `reports/scene_closedloop_dagger_{intact,smolvla}.json`, `reports/smolvla_live_improvement_20261218.json` (reports 目录被 gitignore)
- 场景 FK: `zmax_data/scene_train/urdf.json` (8797 `/api/urdf` 快照), 残差 ~0.3mm, L 臂 base y≈500mm

## 口径
- 数据 5330 = 左右各 2665 样本; 参考轨迹 ik.json 每条侧 432 个 step 周期 (3/6/8 关键帧)。
- INTACT 目标 H=8 cumsum dq6 + gripper; 每周期 approach 只推理一次 chunk, 页面按 `cycle_len` 行执行, 游标跳到下一 approach (不能写死 +6)。
- SmolVLA 目标改为 **next-keyframe** `clip((kf[k+1].xyz - tcp)/180, ±0.25)` + grip=kf[k+1].grip; 状态39走 `l4_cond` (该 config action_num_layers=1 无 self-attn)。
- 闭环仿真指标必须写明是 TCP/场景参考轨迹代理仿真, 不是真机; 无 IK 动力学。

## 实测 (2026-12-18)
- INTACT 864 周期连续闭环: old 173.5mm/0%@40 → full5330 86.7/1.7 → DAgger r1 69.9 → r2 47.2/14.1 → r3 **37.6mm/29.3%**; 仍有离群 max ~862mm。
- SmolVLA 144 周期抽样: full5330 38.5mm(wp)/57.6% cycle@30 → 选 r2 **47.8mm/80.6%/val92.9%**; r3 曾 26.6mm/81.9%/val95.2% 但脚本按 p95 选模误丢了, 只有 r2 落盘。
- SmolVLA 视觉消融: actual≈shuffled≈mean, **zero_visual 完全崩** (视觉 token 只当分布归一化, 内容不敏感但零向量 OOD); visual-token dropout 微调后实际反而降到 76.4%, 未部署。
- 线上加速: `SMOLVLA_EMB_TTL_S=8` 按 side 缓存 VLM embeds, 步间隔 ~1.3s→0.65s; 对齐阶段必须给页面状态提示 (否则 5s 静默)。
- 闭路兜底: dist>30mm 且 action 方向余弦<0.5 或步长<10mm 时退回 goal 方向增量; 离线 cycle_max_mean 86.9→37.0mm, p95 297.9→151.0, 仅触发 1.6% 步, 成功率 81.9→82.6%。

## 坑
- 训练集 `actions` 形状 [8,8]; y 拼接是 axis=2 不是 axis=1。
- 后台训练时 8G GPU 可能只剩 <1G; 先查 `nvidia-smi --query-compute-apps`; 训练小 DiT/head 可与 8888 共存, 大编码不行。
- 服务重启/部署后必须验证: `status.scene_head.path` / `/chain/flow_goal` 的 `dit_weights` 指向新目录, 并跑页面 API align+act 检查 `cycle_len`/`delta`。
- 页面无头 CDP 测试别用 `head |` 截断输出, 会 EPIPE 中断脚本导致 SmolVLA loop 没停; 先调 `window.__SMOLVLA_STOP()` 再 kill chromium。

# 场景 LoRA2 + DiT 条件注入训练与接入 (2026-12-18)

## 目标
在 `/space/tray/scene` 场景数据与左右臂轨迹上训练**真正的 LoRA2 适配器**与**条件注入 DiT 动作头**，目标 action 准确并可用于驱动机器人；不伪造权重/指标。

## 数据 (同源评测, 场景 FK 口径)
- 真源：`/space/tray/scene/ik.json`（左右各 2676 关键帧，57 step）+ `plan.json`；导出在 `zmax_data/scene_train/`
- 观察：无头 Chromium 打开场景页，逐帧 `window.__S.viewFrame('top',224,224)` 渲染 2676 张顶视 JPEG（`tools/scene_capture_dataset.py`）
- 样本：stride=1，H=8 控制步；3 帧历史 + 1 帧 goal + 24D `skill_ctx`（q0/π 6，goal_q/π 6，grip_cur，grip_next，side，progress，wp onehot 8）+ prev_action(8) → 8D×8 动作块（dq6 rad + 夹爪 0/1 + pad）
- 5330 样本（左右各 2665）；按控制时间块 40 步留出每 5 块 → **4214 train / 1116 val**（无相邻帧泄漏）
- 声明：标签来自场景 IK 关键帧/FK，**不是真机遥测**

## LoRA2（INTACT 适配器）
- 基座 `intact_l4_current`（evolve_cyc1/weights.pt）；目标 `intent_actor` + `action_encoder` 共 8 个 Linear
- r=8, α=16，可训 70,528 参数（0.335%）；第一次 backward 梯度闸：B=8 全部非零
- 产物：
  - adapter `zmax_data/stable-wm-cache/checkpoints/intact_scene_lora2_adapter/lora2.pt`（单独目录，避免 load_pretrained 多 .pt ambiguous）
  - merged `.../checkpoints/intact_scene_lora2/weights.pt` + `config.json`（323 keys 与基座同构；`INTACT_POLICY=intact_scene_lora2` 实测 loaded=True）
  - adapter vs merged max|Δ| = **2.38e-07**
- 指标：val 单步关节 MAE **11.60°**（zero 基线 11.61°，线性岭回归下界 ~11.31°），夹爪 acc **98.9%**
- 如实结论：单步增量歧义大，LoRA2 单步关节精度未显著优于 zero 基线；真动作精度由 DiT 动作块承担

## DiT 条件注入（主 action head）
- `tools/scene_dit_head.py`：SceneDiTHead（cond_dim=806, hidden=256, depth=4, heads=4, dropout=0.1，adaLN-Zero 条件注入）；rectified-flow v=a1−a0，16 步 Euler；部署 K=8 噪声平均
- 条件 806D：`[z_t 192, z_prev1 192, z_prev2 192, delta 192, manifold6 6, skill_ctx 24, prev_action 8]`
- 目标：相对 q0 累积轨迹 `y_rel=cumsum(dq)`（6）+ 夹爪（1）+ pad，再差分得动作块
- 权重 `zmax_data/stable-wm-cache/checkpoints/intact_scene_dit/weights.pt`（best epoch 120，val flow MSE 0.2560）
- 离线 val（K=1）：chunk MAE **5.21°**，8 步终点误差 **6.15°**，轨迹 MAE 6.46°，夹爪 99.4°
- 服务端到端 val（30 样本，K=8，CUDA）：chunk MAE **4.50°**，终点误差 **5.73°**，轨迹 MAE 5.84°，夹爪 97.1%，平均 **~188 ms**
- 基线：zero chunk 11.56°/终点 27.56°；mean 11.57°/27.59°；last 18.45°/66.81°
- 条件消融（K=1）：true 5.21° / zero-condition 21.35° / shuffled-condition 17.60°，max|Δaction| 4.12 rad → 条件注入真实生效

## 服务接入
- `POST /space/model/api/intact/chain/lora`：`lora2_adapter_found=true`，返回 adapter/merged 路径与 meta
- `POST /space/model/api/intact/chain/flow`
  - 场景驱动：`{"scene_input":{"hist":[3 张绝对路径],"goal":path,"skill_ctx":[24],"prev_action":[8],"q0":[6]},"n_samples":8,"steps":16,"seed":0}`
  - 返回 `action_chunk [8,8]`、`action`、`q_target_pred`、`flow_matching_dit=true`、`cond_source`、`dit_service_eval_k8`、条件消融
  - 无 `scene_input` 时用 INTACT chain 缓存，标 `out_of_domain=true`，不得据此宣称场景精度
- 状态空间 hook：`VEH.5.437` → `/chain/lora`；`VEH.5.348` → `/chain/flow`；`zmax_data/state_space_hooks.json`
- 实测 `POST /space/state-space/run_hooked`：18 节点全 ok，~5.2s（`reports/run_hooked_lora2_dit.json`）
- 证据：`reports/scene_lora2_dit_final.json`、`reports/service_flow_scene_eval.json`、`reports/flow_scene_sample_230.json`、`reports/chain_lora_latest.json`；数据说明 `zmax_data/scene_train/README.md`

## 边界
- 未动真机；场景页仅 URDF FK/关键帧回放，不等于真实伺服驱动
- 服务无鉴权，不要把 8888 映射公网

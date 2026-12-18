# SmolVLA 场景 action head fine-tune: state 要进 l4_cond

## 触发
把 scene_train 等正确轨迹拿来微调 SmolVLA（`smolvla_lew_v10_1h/004000`），输出仍≈zero baseline / 不随 state 变。

## 根因（实测）
- 该 config `action_num_layers=1`，DiT 的 `BasicTransformerBlock` 只在 `layer_idx % 2 == 0` 做 cross-attn、奇数层才做 self-attn；1 层 ⇒ **只有 cross-attn，没有 self-attn**。
- `_build_inputs()` 虽然把 `state_encoder(state)` 插进 `hidden_states`，但 action tokens 的 cross-attn keys 是 `conditioning_tokens`，读不到 state token ⇒ state_encoder 权重再多训练也无效。
- 表现：`train loss` 能降，但 val 指标贴着 zero-action baseline（axis MAE ~34mm / TCP 64mm）；即使把 visual tokens 全置零也一样。

## 修法
- 用 head 现成的 L4 条件通道：`apply_l4_cond()` 会把 `l4_cond` 经 `ensure_l4_cond(dim)` 投影后拼到 cross-attn keys 末尾。
- 训练前执行 `head.ensure_l4_cond(39, out_dim=960, device=DEV)`（必须在建 optimizer 前，否则投影参数不更新）；forward 传 `state=None, l4_cond=st_norm`，eval 同样传 `l4_cond=st_norm`。
- 服务叠加：`smolvla_model_service._stage_policy` 把 bag 里的 `l4_cond` 转 tensor 传给 `predict_action`；`_warmup` 在 load_state_dict 前按 scene_head meta 再 `ensure_l4_cond(...)`。
- 1135 个视觉 token 可 `adaptive_avg_pool1d(...,16)` 池化（训练/推理同口径，service 读 `scene_head.token_pool`）；state 通过 l4_cond 进入，val K4 TCP 误差 15.9mm vs 原 head 69.3mm / zero 64.6mm。
- 仍然诚实的边界：grip 头 acc 仍 ~0.40；在 800 条子集上训练；不要宣称任务级/夹爪能力。

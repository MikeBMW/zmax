# 造一个「接口对、权重假」的 ckpt (没时间训练时先让链路通)

用途: 节点/接口按 N 维动作写的, 但手上只有 M 维的旧 ckpt, 用户要「先跑通, 训练以后再说」。
目标不是能力, 是**形状/字段全对**, 让 `_load_policy` 不再熔断。汇报时必须写清「action 张量随机初始化, 能力≈随机」。

## 三步 (以 SmolVLA 4 维 → 7 维为例)

1. **整目录复制, 不要原地改**
   `outputs/train/<exp>/checkpoints/004000/pretrained_model` → `outputs/train/<exp>_fake7d/pretrained_model`。
   改坏了随时能重拷。

2. **改字段: 决定维度的不止 `action_dim`**
   实测 `configuration_smolvla_lew.py` 里是 `self.action_dim = self.action_feature.shape[0]`, 而它从
   `output_features` 来 —— 只改 `action_dim` 无效, 模型照样按 4 维构建, 加载时报
   `size mismatch ... (4) vs (7)`。两处都要改:
   ```python
   d["action_dim"] = 7
   d["output_features"]["action"]["shape"] = [7]
   ```
   改完先 `print` 出来核对, 别假定写进去了。

3. **按「目标形状」重写张量, 只动 action 相关键**
   让模型自己告诉我们目标形状: `PreTrainedConfig.from_pretrained(D)` → `Policy(cfg)` → `model.state_dict()`,
   然后逐个比对 ckpt 的 sd:
   ```python
   for k, t in tgt.items():
       if k in sd and sd[k].shape == t.shape: continue
       if "action" not in k:  continue          # 骨干权重一律不动
       sd[k] = torch.randn_like(t) * 0.02
   save_file({k: v for k, v in sd.items() if k in tgt}, D + "/model.safetensors")
   ```
   **不要「模型缺的键全补随机值」**: 实测模型 1102 个键 / ckpt 905 个, 差的 197 个是 VLM 主干
   (命名不同, 运行时从 HF 加载) —— 补进去等于把预训练视觉语言权重换成噪声。
   实际要改的通常只有: `action_encoder/action_decoder` 的权重+bias, 以及 LEW 的
   `le_world_model.action_encoder.patch_embed.{weight,bias}` / `embed.0.weight`(6 个张量)。

4. **归一化统计量也要跟着扩**: `policy_preprocessor_step_3_normalizer_processor.safetensors` /
   `policy_postprocessor_step_2_unnormalizer_processor.safetensors` 里统计量是 `(4,)` 或 `(4,…)`,
   扩到 7(末尾补 0/1 都行, 只是占位), 否则推理时 unnormalize 会按旧宽度广播。

## 验收 (不看日志, 看输出形状)

```bash
SS_L3_CK=<fake_dir> <venv>/python tools/trace_model_lines.py smolvla
# 期望: 加载 OK · 参数量 N · 设备 cuda · act_shape [7] · 算法代码执行行数 > 0
```
然后把这个路径写进 launch 的 `SS_L3_CK`, 并**删掉**为兼容旧口径加的 `SS_L3_ALLOW_DIM` ——
留着它会让下次换成真 7 维权重时仍然走放宽分支。

## 边界 (汇报必带)

- 主干(VLM/DiT/世界模型)是**真实预训练权重**, 只有 action 那 6 个张量是随机 → 链路真, 策略假。
- 真训出同维度权重后, 只需把这个目录替换掉, 不动代码/env 结构。
- 涉及安全动作的任务, 假 ckpt 出来的指令**不能**下发给真机。

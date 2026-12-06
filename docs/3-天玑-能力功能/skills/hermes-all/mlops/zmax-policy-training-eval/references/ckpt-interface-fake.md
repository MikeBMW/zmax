# 为接口对齐造一个假 ckpt (不训练也能跑通加载/推理)

场景: 节点按 7 维动作校验 ckpt, 手上只有 4 维旧权重; 用户要「先保证代码能加载/能跑, 可以用假的」。
目标只是**接口对得上** (形状/配置/统计量), 能力=随机, 交付时必须说清。

## 做法 (复制 + 只改动作维)

1. `cp -r` 整个 `pretrained_model/` 目录到新路径 (不要符号到底座目录)。
2. `config.json` 两处都要改, 漏一处模型就用旧维构建:
   - `action_dim: 4 → 7`
   - 🔴 `output_features.action.shape: [4] → [7]` —— 策略类真正建网络用的是这个 shape,
     只改 `action_dim` 会报 `size mismatch ... current model is [4]`。
3. `model.safetensors` 只重写**动作相关**张量到目标形状 (随机初始化), 其余原样保留:
   - `action_encoder.layer1.weight [768,4] → [768,7]`
   - `action_decoder.layer2.weight [4,256] → [7,256]` 与 `.bias [4] → [7]`
   - 世界模型侧: `le_world_model.action_encoder.patch_embed.weight [4,4,1] → [7,7,1]`、`.bias [4]→[7]`、
     `embed.0.weight [768,4] → [768,7]`
   - 形状以 `Model(config).state_dict()` 为准, 但**只对”名字含 action 的键”重写**。
4. 预/后处理统计量: `policy_preprocessor_step_*_normalizer_processor.safetensors` /
   `policy_postprocessor_step_*_unnormalizer_processor.safetensors` 里末维为 4 的张量 → 补零到 7。

## 🔴 最大坑: 别用“整张 state_dict 重建”的办法对齐形状

拿 `model.state_dict()` 做基准逐个键重建, 会把底座 VLM (SmolVLM 等) 的 197 个权重也当成
“ckpt 里没有 ⇒ 新增” 而随机化 —— 一眼看不出来, 但基座能力被抺掉了。正确做法:
先 `load_file`, 只对形状不符且**属于动作头/动作编码器**的键重写, 其余保留原值, 保存时也不删键。

## 验收

```
SS_L3_CK=<fake_dir> gui-venv311/bin/python tools/trace_model_lines.py smolvla
→ 「加载 OK · 10.9s · 参数量 625M · 设备 cuda」+ act_shape [7] + 算法行数 7xxx
```

去掉 `SS_L3_ALLOW_DIM=4` 那种绕过开关, 把 launch/env 的 ckpt 路径指向新目录即可。
交付话术: 「接口对得上、动作张量是随机初始化的, 能力等于随机; 主干是真权重; 真训出 7 维后换掉这个目录即可。」

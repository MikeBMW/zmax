# 编码器 / 投影头内部解剖 (逐层追问时的一手口径)

承接 SKILL.md 第 8b 节 (单步调试)。这里解决另一类问题: 用户贴一句源码问「这句之后变成什么样了 / 这个张量叫什么」,
要的是**真权重重跑出来的形状与数值**, 不是复述代码。ckpt 取 `zmax_data/stable-wm-cache/checkpoints/recovery_delta_full_pusht_s3072`
(ViT-Tiny/14 · hidden 192 · 12 层 · 3 头 · patch 14 · 5.5M)。

## A. ViT 在哪、这版是 pre-LN

- 实现不在本仓库: `transformers/models/vit/modeling_vit.py` (`ViTModel` 336 · `forward` 369 · `ViTPatchEmbeddings.forward` 62 ·
  `ViTEmbeddings.forward` 129 · `ViTLayer` 258 · `ViTAttention` ~192). 装配入口 `stable_pretraining/backbone/utils.py:60 vit_hf()`,
  `jepa.py` 里只有 `self.encoder = encoder` —— 所以仓库里 grep "ViT" 是 0 次, 别据此判断"不是 ViT"。
- **这版是 pre-LN**: `ViTLayer.forward` = `x → layernorm_before → attention → +x → layernorm_after → mlp → +x`,
  层末尾**不归一**。所以层输出 `y` 的 |act| 会大于输入 `x`(实测 x 1.27 → y 2.18), 整模型只在 `ViTModel.forward`
  末尾 layernorm 一次(之后 `std≈1.0`, 这也是 `last_hidden_state` 那一页数值全落在 ±4 的原因)。
  讲一层时别照抄教科书 post-LN 说法。
- 12 层不是均匀做功: 逐层相对改写 ‖Δh‖/‖h‖ 实测 `0.34 0.28 0.27 0.37 0.56 0.96 0.69 0.31 0.30 0.29 0.67 0.18` ——
  第 5 层(0.96)与第 10 层(0.67)是两次大改写, 要看"某层在干什么"从这两层下手。

## B. 取注意力权重: `output_attentions=True` 没用, 要钩 attention 模块

`ViTLayer.forward` 里是 `hidden_states, _ = self.attention(...)` —— 权重被丢掉, 对 layer 传 `output_attentions=True`
只会拿到单返回值(解包报错或拿不到权重)。正解:

```python
enc.config._attn_implementation = "eager"        # sdpa 下 attn_weights 恒 None
cap = {}
enc.layers[L].attention.register_forward_hook(lambda m,i,o: cap.__setitem__("w", o[1].detach()))
# 自证: 用 q/k 手算一遍, 与模块给的逐元素比
qh = q.view(-1, 3, 64).transpose(0,1); kh = k.view(-1, 3, 64).transpose(0,1)
myw = torch.softmax((qh @ kh.transpose(1,2)) / 64**0.5, -1)
assert (myw - cap["w"][0]).abs().max() == 0      # 实测 0.00e+00
```

## C. 一层的张量清单(讲"一层 transformer"时的固定口径)

`x[257,192] → ln1[257,192] → q/k/v 各[257,192] → attn_w[3,257,257] → out_proj[257,192] → 残差① → ln2 → mlp[257,768] → mlp_out[257,192] → y[257,192]`

- 层参数量 444,096(pusht 第 5 层), 全 12 层同构。
- 注意力数值量级: 均匀 = 1/257 ≈ **0.00389**; 对角线均值 0.0156(**4.00×** 均匀, 只是略偏心, 不是强自注意);
  CLS→patch 均值 0.00385(**几乎等于均匀**, 该层 CLS 对画面没有明显偏好); 熵 5.15/5.55(很平); 最大权重 0.25。
- 3 个头差别很大(head2 有强对角线, head0/1 更散), 画到一起时必须共用一把色标才能横向比。

## D. 投影头 `projector` = 192→2048(BN)→192, 不是恒等

```python
proj = hydra.utils.instantiate(cfg.projector)    # module.MLP(192, 2048, 192, norm_fn=BatchNorm1d)
# = Linear(192→2048) → BatchNorm1d(2048) → GELU → Linear(2048→192), 792,768 参数
```

- 形状不变(192→192)但语义重写: `cos(pixels_emb, emb) = 0.1154`, **85/192 维符号翻转**。宽度一样 → 不能当恒等删,
  下游 predictor/pred_proj 都长在这块空间里。
- 逐段实测: fc1 |act| 0.934 / std 1.167 → BN |act| 0.725 / std 0.754 / 范围 −2.84..1.61 → GELU |act| 0.172 / std 0.248
  (**74.4% 仍为负但≈0**, `approximate='none'` 的 GELU 不截成 0, 2048 维里没有一个精确 0)。
- 🔴 **BatchNorm1d 按 dim0(样本维)统计 ⇒ 单帧推理忘了 `.eval()` 会整层塌 0**: batch=1 时逐维方差=0,
  归一化后 `|值|max = 0.00e+00`, 再进 fc2 得到的是常数的线性变换 —— 看着"有输出", 图像信息已全丢。
  推理必须 `model.eval()` 走 `running_mean/var`(该 ckpt 28,475 批累积, running_var 均值 0.90)。

## E. 动作支路: 10 维 = 一块动作, 不是一步动作

- `prev_act_emb = action_encoder(act_hist[:, -1:])[:, -1]`: `Embedder` = `Conv1d(10→10,k=1) → Linear 10→768 → SiLU → Linear 768→192`,
  **逐时间步独立**编码(156,206 参数), `[:, -1]` 只是把时间维去掉。与"整段历史编码后取最后一步"逐位一致(2.4e-07, float32 舍入),
  同输入两次 0.00e+00 —— 它是逐点函数, 不带时间/状态。
- 那 10 维 = **frameskip 5 × 动作维 2**(`config/eval/pusht.yaml: action_block: 5`), 所以它编的是"最近 5 帧干了什么"。
- **为什么这里没有 ViT 潜空间**: 这条支路输入里只有动作数。ViT 潜变量走动作头的另外两路, 在 first layer 才汇合:
  `actor.net[0].weight = (1024, 960)` ⇒ `[z 192 | intent 192 | 0 192 | z*intent 192 | prev_act_emb 192]`(five_slot)。
  三个 192 是**宽度对齐**(emb_dim 就是照 ViT hidden 设的), 不是同一空间、不能互换。

## G. 「哪里把 ViT 的 embedding 继续处理了」的一句话答法

被问到"后面在哪继续用它"时，答案是**一条 192 维的线路**，不是一组文件:

1. 出生只一处：`jepa.py::encode()` 里 `self.projector(encoded.last_hidden_state[:, 0])` → `info["emb"]`。
   `[:, 0]` = CLS（全局摘要），**`[:, 1:]` 那 256 个 patch 特征不往下传** —— 讲"patch 也参与了什么"时必须先说清默认链路里没有它。
2. 之后只有三处消费者：
   - `predict()` → `ARPredictor` + `pred_proj` → 预测下一个 192 维；
   - `intent_actor.action_mean(emb, intent, prev_act_emb)` → 动作；
   - `_encode_goal()` 走同一个 `encode()` 得 `goal_emb`，在 `criterion` 里与预测的 192 维比距离。
3. 答法顺序：先一句人话（“图像只被压成一个 192 维的‘这画面是什么’，往后全是在这 192 维上做算术”），
   再给 `文件:行号` + 三处消费者，最后指明“要验证就盯 `info["emb"]` 一个变量”。别把那 12 层 transformer 再复述一遍。

## F. 三条会先撞上的坑

1. **config.json 的 `_target_` 可能已过期**: pusht 这份是 `module.InverseTransitionActor`, 而当前仓库只有
   `IntentActionActor` ⇒ `hydra: Error locating target 'module.InverseTransitionActor'`。用法: 按 **ckpt 张量形状**判布局
   (`net.0.weight` 960 = 5×192 ⇒ `five_slot`; 576 = 3×192 ⇒ `three_slot`), 用现有类重建后 `missing 0` 即算对上。
2. **脚本放仓库外跑会 `No module named 'module'`**: `module.MLP / jepa.JEPA` 这些 `_target_` 靠 cwd,
   一律 `cd <repo> && PYTHONPATH=. .venv/bin/python <脚本绝对路径>`。
3. **`tests/artifacts/datasets/lerobot/**/*.safetensors` 是 Git-LFS 指针**(131 字节, 头是 `version https://git-lfs...`):
   直接 `load_file` 报 `SafeTensorError: Error while deserializing header: header too large`。用之前先 `ls -l` 看大小;
   本机没有实体数据时, 讲数值要**明说是示例块**, 只把形状/参数量/一致性当真跑结论。

## H. 动作解码: `inverse_mean` / `z_next_star` (潜变量怎么变回动作)

A~E 讲的是"进模型"的两条腿(图像、动作), 这一段讲"出模型"那一步。

- 调用点 `paper_runtime/jepa.py:860` `mean = inverse_mean(z, z_next_star, prev_act_emb)`(`beta_mode="off"` 分支),
  在 `for t in range(horizon)` 内; 三路输入各 `[B,192]`, 出 `[B,10]`。
- `z_next_star = current + (goal - current) / float(remaining)` — `inverse_condition_target`(jepa.py:11),
  `source="waypoint"` 的默认口径。**它是潜空间直线上的等分点, 不是 predictor 的预测**; `source="goal"` 时直接返回 goal
  (消融口径)。`INVERSE_QUERY_GAMMA/SCALE` 只调 query 模式的 progress/fraction, 不改这条直线。
- 派发(jepa.py:759 闭包)三条, 讲之前先看走哪条: `relation is not None` → `inverse_action_parameters(...)["map_mean"]`;
  `hasattr(inverse_actor, "action_mean")` → `inverse_actor.action_mean`; 否则 `inverse_action_distribution(...)[0]`。
- actor 内部(`paper_runtime/module.py:270 IntentActionActor`): `actor_features` =
  `cat([z, z_next, relation, product, prev_act_emb], -1)`, `relation=z_next-z`(use_delta) / `product=z*z_next`(use_product),
  不适用时补零 → **960**; `net(feat)` → 20 维 → `chunk(2,-1)` = mean/log_std(各 10), `log_std.clamp(min_log_std, max_log_std)`
  (实测 −5..2)。`action_mean()` 只回 **mean**, 采样在训练/warmstart 的 distribution 路径。
- 循环语义 = **滚动开环**: 出 mean → `rollout_one_step(emb, mean, act_hist)` 让 predictor 想象下一步 z;
  `bypass_predictor` 为真时跳过世界模型(`emb = cat([emb, z_next_star[:,None]])`), 直接信任插值点 → 收尾
  `torch.stack(actions, dim=1)` = `[B,horizon,10]`(cube 25)。
- `beta_mode` 的 `progress`/`else` 分支是消融: `beta_fused_mean` 在 z 与 z_next_star 之间采 `beta_k` 个
  `Beta(alpha,alpha)` 插值点、分别过 actor 再融合; 默认 off, 讲主线不要提, 被问到才展开。
- 一句话口径: 世界模型问"这么走会到哪", 这里问"想到那儿该怎么走"—— 192(现在)+192(下一步想去哪)+192(刚做了什么动作)
  → 960 → 20 → 取前 10 维; 循环 horizon 次拼成一个动作块。

## I. 世界模型这一步: `rollout_one_step` 与条件块 (ConditionalBlock / adaLN)

用户贴 `rollout_one_step` 或 `ConditionalBlock` 问「现在干啥呢」时的一手口径。ckpt 同上 (pusht s3072),
探针 `scripts/probe_predictor_blocks.py`(可重跑, 自带三个反事实)。

### I.1 `rollout_one_step` 六行

```python
hs = min(history_size, emb.size(1), act_hist.size(1))      # 3
emb_ctx = emb[:, -hs:]                                      # [1,3,192]
act_ctx = act_hist[:, -hs:].clone()                         # ★ 必须 clone: 切片是视图
act_ctx[:, -1] = action                                     # ★ 替换最后一格, 不是追加
pred_emb = self.predict(emb_ctx, self.action_encoder(act_ctx))[:, -1:]   # [1,1,192]
emb = cat([emb, pred_emb], 1); act_hist = cat([act_hist, action[:, None]], 1)
```

- 语义: predictor 的动作条件窗口恒 3(`[a_{t-2}, a_{t-1}, a_new]`); `emb`/`act_hist` 每拍 +1 再被 `[-hs:]` 切回。
- `.clone()` 省掉就是静默 bug: 写入会穿透到 `act_hist`, 上一帧真实动作被覆盖, 形状/数值都对但语义已错。
- `predict()` = `predict_delta()`(`ARPredictor` + `pred_proj`) 然后 `emb + preds if predict_residual else preds`;
  该 ckpt `predict_residual=False`, 所以预测值直接就是下一帧潜变量。
- 函数体首行 `pass  # [ZMAX-BRK 已关闭 …]` 是断点锚点/空语句, **不禁用**; 唯一副作用 `__doc__` 变 None。

### I.2 条件块的结构账 (真实 ckpt)

`pred = ARPredictor(num_frames=3, 192→192, depth=6, heads=16, dim_head=64, mlp_dim=2048, dropout=0.1)`;
整只 predictor **10,791,360** 参数, `pos_embedding (1,3,192)`, `input_proj/cond_proj/output_proj = Identity`,
末尾 `norm = LayerNorm`。单块 **1,798,400**:

| 件 | 组成 | 参数 |
|---|---|---|
| `attn` | `to_qkv Linear(3072,192)` bias=False = 589,824 + `to_out Linear(1024,192)+bias` = 196,800 + 内部 `LayerNorm(192)` 384 | 787,008 |
| `mlp` | `LayerNorm(192)` 384 + `Linear(192→2048)` 395,264 + `Linear(2048→192)` 393,408 | 789,056 |
| `adaLN_modulation` | `SiLU` + `Linear(192→1152)+bias(1152)` | 222,336 |
| `norm1`/`norm2` | `elementwise_affine=False, eps=1e-6` | 0 |

动作入口占单块 12.4% —— 和"一个完整注意力头"同价。`192→1152` 一次算完再 `.chunk(6,-1)`,
顺序固定 `[shift_msa, scale_msa, gate_msa, shift_mlp, scale_mlp, gate_mlp]`, 写反不报错只错位。

### I.3 实测: 6 块各自拧多少 (x `[1,3,192]` |x|=24.75 · c `[1,3,192]` |c|=5.42)

| 层 | \|shift\| | \|scale\| | \|gate_attn\| | \|gate_mlp\| | 调制强度 ‖Δ‖/‖ln‖ | attn 贡献 | mlp 贡献 | \|x\| |
|---|---|---|---|---|---|---|---|---|
| 0 | 0.1992 | 0.3905 | 0.0586 | 0.0667 | 70.69% | 8.48% | 15.31% | 31.0 |
| 1 | 0.2298 | 0.3539 | 0.0485 | 0.0755 | 75.01% | 3.32% | 3.62% | 31.3 |
| 2 | 0.2347 | 0.3881 | 0.0456 | 0.0998 | 105.52% | 3.64% | 5.10% | 31.0 |
| 3 | 0.2482 | 0.3945 | 0.0415 | 0.1028 | 123.12% | 2.63% | 8.66% | 30.4 |
| 4 | 0.2438 | 0.3751 | 0.0447 | 0.1229 | 102.21% | 3.19% | 15.82% | 29.4 |
| 5 | 0.2580 | 0.3397 | 0.0401 | 0.1409 | 87.63% | 4.23% | 9.80% | 28.9 |

逐块 adaLN 输出层范数 `|W|` 27.1~28.3 / `|b|` 2.8~3.3, 六块各不相同(零初始化被训练拧开, 不是共享参数)。

### I.4 三个反事实 (每一条都能算成确定的数)

1. 手工复算(逐块复刻 `Transformer.forward`) vs `pred(emb, act_emb)`: `max|差| = 0.00e+00`。
2. 同一个 x, 条件换成全 0: 输出相对差 **13.59%** ⇒ 动作是有效输入, 不是摆设。
3. 把 6 块 `adaLN_modulation[-1]` 权重/偏置清零: 对裸 x 差 1.43, 但对 `tr.norm(恒等)` `max|差| = 0.00e+00`
   ⇒ 块严格退化成恒等, adaLN-zero 成立; 那 1.43 来自末尾 `tr.norm`。

### I.5 判读: 调制强度大 ≠ 影响大

`modulate` 之后的向量与 LN 输出差 70~123%(比原向量还长), 但整块对 x 的改动只有 3~16%。原因不是 gate 小,
而是**二次归一化**: 外层 `norm1/norm2` 无仿射 → `modulate` → 子模块内部还有一层带 γ/β 的 LayerNorm
(`Attention.forward` 首行、`FeedForward.net[0]`), 量级被削平, 只剩方向变化。所以"动作在改这一层怎么想"这句
要落在方向上, 别形容成"动作放大了某些维度"。

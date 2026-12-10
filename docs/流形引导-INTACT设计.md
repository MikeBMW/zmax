# 流形引导 INTACT-JEPA：设计（2026-12-09）

> 一句话：提案里的"眼镜 + 缰绳"在这套工程里**两半都已经存在**（`build_metric11` + `step11`）。
> 这次不是再造算法，是把它们**接到** INTACT 的 encode 出口和 action 出口，并补上"关得掉、量得到"的验收。

## 0. 三个判断（先说结论）

| 提案说法 | 工程现状 | 本次做法 |
|---|---|---|
| 前端加 `11→256→768` MLP 当 Manifold Token | 本 ckpt 的 ViT hidden = **192**（`config.json: hidden_size 192`），768 对不上 | 10 个 O(1) 物理标量 → `Linear(10→192)`，**全零初始化**，加性注入 z |
| 后端写 `project_to_manifold()` | `core/manifold11d.step11()` **已经是**它：G11 度规 → ∇V_cost → 黎曼自然梯度（速率上限 2mm）→ 隐约束 QP → abort 回撤 3mm → gate | 写**适配器** `ManifoldGuard`，不重写引擎 |
| "1000Hz 力控可能" | 引擎这一拍实测 **465 µs**（Python/numpy，单核），2kHz 理论、1kHz 实测余量够 | 直接报数，不吹 |

## 1. 数据流（函数级，全部真实存在）

```
                   ┌──────────── 前端（眼镜）────────────┐
像素 → ViT(12层) → CLS 192 → projector → z [B,T,192]
                                              +
                                    token [B,T,192] (zero-init)
                                              ↑
        [C̃, V_cost, util_max, |F|/Fm, σn/toln, σt/tolt, conf, margin, abort, corr_rel]
                                              ↑
                                   features_from_engine(step11 返回, bus)

                   ┌──────────── 后端（缰绳）────────────┐
policy → raw action [T,7] (米/弧度, 已反归一化)
   → ManifoldGuard.project_step
        · 单位护栏: |Δxyz| > 50mm → ValueError（不猜单位）
        · 组装 ctx{in1 位姿/进度, in2 力/公差/置信/成本, in3 4D 意图, in4 成本卡}
        · step11:  G11 → corr=-α·G4⁻¹∇V → constrained_step(QP) → abort? 回撤 → gate
        · 输出位移硬顶 ≤5mm（双保险，引擎不负责这个）
   → safe action [T,7] + 逐拍报告{correction_mm, step_mm, gate, abort, capped, engine_us}
   → 下发仍走 L2 执行器 / 授权链（本层不下发运动）
```

## 2. 前端：`manifold_token.py`

- **10 维**（顺序固定，见 `TOKEN_FIELDS`）：成本比、成本势、util_max、力占比、两向公差占用、置信度、裕度、abort、修正在速率上限中的占比。
- **全零初始化**：`zero_init_bitexact = 0.0` —— 注入后与基线**逐位相同**，加条件不影响既有权重（零回归）。
- 拧开后随物理量单调（`monotone_with_util = True`）。
- 注入点：`encode()` 的 `info["emb"]` 之后，`emb = emb + token`。**不改 token 数**（257 不变），不动 pos_embed，不需重训位置编码。

## 3. 后端：`manifold_guard.py`

三层闸，从软到硬：

1. **QP 投影**（引擎）：`min ½(δ−δ_intent)ᵀG4(δ−δ_intent)+½(Jδ+h)ᵀG6(Jδ+h) s.t. 隐藏量安全盒`。
2. **止损**（引擎）：预测报废率 > 2% 或成本 > 1.15×预算 ⇒ 动作换成安全回撤 `[0,0,−3mm,0]`。
3. **位移硬顶**（护栏）：`|Δxyz| ≤ 5mm`，超了按比例缩并标 `capped=True`。

只改位置 3 维；**姿态与夹爪原样透传**（与"夹爪归状态机"的既有纪律一致）。

## 4. 与提案的四点差异（都是实测逼出来的）

1. **宽度 192 不是 768**：ckpt `hidden_size=192`。
2. **不加新 token**：加 token 要动 `pos_embed`（257→258），代价与风险都不划算；加性偏置等效且可关。
3. **速率上限只约束 `cost_correction`（2mm），不约束总修正**：贴边工况实测总修正 **7.28mm**（意图 4.47mm → 回撤 3mm）。所以不能宣称"修正≤2mm"，才有了第 3 层硬顶。
4. **宽松工况也会改动作**：意图 2mm 横向 + 4mm 轴向 → 输出 0.043mm + 3.996mm。**横向被各向异性度规压掉**（力敏感度 2.0 vs 0.2 N/m）。这不是 bug，是设计；但必须在报告里写出来，否则现场会以为"模型不听话"。

## 5. 验收（`tools/manifold_guided_intact_selftest.py`，14 条全过）

| 判据 | 实测 |
|---|---|
| 宽松工况横向被压 | 2.0mm → 0.043mm |
| 轴向意图保留 | dz 4.00mm |
| 贴边不越界 | util_max 1.000（= 边界，未超） |
| 贴边引擎如实报越界 | `gate.force_ok=False` |
| 输出位移受硬顶 | 3.00mm ≤ 5mm |
| 低置信门控 | conf 0.30 → `conf_ok=False` |
| 超预算止损 | C̃ 5.44 → abort，回撤 −3mm |
| 单位护栏 | 60mm/拍 → ValueError |
| 幂等 | 二次投影再改 0.0000mm |
| 确定性 | 两次逐位相同（0.0e+00） |
| 夹爪透传 | grip 0.8 不变 |
| 单拍耗时 | 465µs；7 拍块 3.46ms |
| token 零回归 | max\|Δ\| = 0.0 |
| token 特征量级 | max\|f\| = 1.20 |

## 6. 接线位置（下一步落地，尚未改）

- 前端：`jepa.py:encode()` 出口（新/旧两套运行时同一个位置）。
- 后端：`u_ff` 槽位注入点之前；`get_action` 返回动作块之后。
- 物理量真源：`core/mani11_bus.latest()`（`/tmp/zmax_mani11.json`），节点侧已经是 `mod._mani11`。
- 开关：`ZMAX_MANI_GUARD=1`（默认关 ⇒ 零回归），`ZMAX_MANI_TOKEN_SCALE`。

## 7. 诚实边界

- **token 还没训练**：当前增益恒 0（零初始化），等于"眼镜还没戴上"，只证明了"戴上不会坏事"。
  要真的起作用，必须用**非平滑真值**（接触段抖动/停走/夹爪事件）训，平滑回放数据下线性外推就能赢（见 `se3-manifold-engine-wiring` §17）。
- **真机未接**：上面的物理量是合成工况；现场要接 8797 `/api/tcp` + 8790 力/触觉通道。
- **仲裁未接**：`step11` 的 `arbitration`（硬怼 vs 温柔重试）已算出，但没进动作选择，属于下一步。

---
name: se3-space-next-step-evolution
description: "Use when 要用真机轨迹点位学「下一步位姿」/证明空间理解, 或在 Intel XPU 上跑这种小数据进化。"
version: 1.0.0
author: Hermes Agent
license: private
metadata:
  hermes:
    tags: [se3, manifold, trajectory, next-step-prediction, xpu, evolve]
    related_skills: [se3-pose-prediction-head, manifold-engine-math-verify, intel-xpu-training, same-source-eval-discipline]
---

# 从空间点位学下一步位姿 (SE(3) 下一步预测 + 自主进化)

## When to Use
- 「我已经有轨迹精确坐标, 要能预测下一个点的位姿动作」
- 要在真机录制 (`zmax_data/pose_records/rec_*/poses.jsonl`) 上跑「空间理解」并出可验证指标
- 在 Intel Arc 上跑这类小数据 (千级样本/几十维) 的配置进化

落地代码: `tools/se3_space/` (se3_core / space_data / space_evolve / make_report / plot_pil)·
交付件: `reports/se3_space/REPORT.md` + 三张 PNG (轨迹分段 / 闭环 rollout / 一步误差柱状)。

## 方法骨架 (四件事缺一不可)
1. **特征只用相对量**: `ξ历史 6K` + `相对位置 3K`(当前 body 系下的精确点位) + 速度/直线度。
   相对量 ⇒ 对全局刚体变换**严格不变**, 等变性是架构给的, 不是学的; 也是唯一能「说清学到了什么」的口径。
2. **软门控**: 真机录制静止帧常占 50~60%, 不加门控网络退化成「输出平均速度」且停顿段乱动。
   硬门控 (`logit>0` 才输出) 在闭环 rollout 会把自己判成静止 ⇒ 全程 0 ⇒ 曲线与 hold 完全重合, 看着像「模型=不动」。用 `ξ = (net_head + geom_base) * σ(logit)`。
3. **基线必须成族**: hold / 常速 / 常加速 / 几何直线外推 / kNN 空间记忆。
   kNN 是「按空间里相似的点抄下一步」的最朴素形式, 常常比网络还稳 (实测旋转 4.95° vs 网络 5.23°)。
4. **时间切块切分 + 闭环 rollout**: 滑窗样本高度相关, 随机切必泄漏; 闭环 rollout 要用**自己预测的历史**往前滚。

## 判定口径 (决定该不该继续调参)
- 训练段 vs 测试段一步误差差 **7 倍** (实测 3.6mm vs 25.7mm) ⇒ 瓶颈是**数据覆盖**, 不是容量。
  立刻量一次「测试点到训练轨迹的最近距离」(实测中位 113mm / 90 分位 430mm) 作为证据, 别再刷超参。
- 指标必须分**运动步**与全体; 静止步占 50%+ 会把整体误差拉得很好看。
- 报平移 mm 与旋转 deg **分开**, 别合成一个标量; 方向余弦 (`cos`) 比 MSE 更能说明「是不是在瞎猜」。
- 20 步 rollout 误差可能小于 10 步 (轨迹回折经过真值附近) —— 不要当进步, 要说明。

## 数学内核的自证 (别抄错公式)
`tools/se3_space/se3_core.py` 自带 8 项断言 (本机 python3 + numpy 即可跑, 无 torch 依赖), 实测:
`exp_log_roundtrip 6.7e-16` · `pose_inv_err 0` · `q_neg_invariance 7e-15` · `global_invariance 5.6e-16` ·
`pure_trans_x=0.5` · `pure_rot_z=30°`。改内核先跑它。

## 🔴 五个踩过的坑
1. **Rodrigues 的系数混了两种约定**: 用**单位轴** `K=skew(phi/θ)` 时 `R = I + sinθ·K + (1−cosθ)·K²`;
   用 `skew(phi)` 时才是 `(sinθ/θ)` 与 `(1−cosθ)/θ²`。混用 ⇒ 纯绕 z 30° 算成 61.8°(实测踩过)。
2. **se3_log 的 φ = θ·v/‖v‖**, 不是 `v·θ/θ`(≈v)。写成 v 后 exp/log 往返误差直接 2.3。
3. **`np.where(small, 1.0, th)` 会把 (n,1) 广播成 (n,n)**: `w` 必须切片成 `q[..., 0:1]`, 否则形状炸到 (n,n)。
4. **`poses.jsonl` 里混着 `{"gap_s","at"}` 元数据行**, 且 `joint` 长度不齐 (有的 12 有的 7)。
   跳过非位姿行 + 记录 gap 位置, 跨 gap 的滑窗必须剔除 (那是两段轨迹硬拼)。
5. **manifest/同步**: 新脚本若 import 了新模块, 同步集里要有它 (见 multi-node-sync-hub)。

## Intel Arc (550C) 上的坑
- `venv550c` (torch 2.14.1+xpu) 在这台 Arc B390 上 **level_zero 后端坏了**: 连 `torch.randn(8,8,device='xpu')` 都报
  `UR_RESULT_ERROR_UNSUPPORTED_FEATURE`。**换 `gsxpu-venv` (torch 2.10.0+xpu) 立刻正常**。先跑最小 alloc+linear 探针再训练。
- XPU 不支持 `torch.randperm(device='xpu')`, 也不支持 **device tensor 做高级索引** (`Xt[idx]` 也炸)。
  数据留 host, 每个 batch `.to(dev)`, perm 用 `np.random.permutation`。
- 环境里**没有 matplotlib** (gsxpu-venv/venv550c 都没有); 不要往在役 venv 装包, 用 Pillow(已有 12.2) 手绘,
  见 `plot_pil.py` (坐标映射 + 刻度数字 + 标签错开)。

## 训练配方 (实测有用)
- 损失: `HuberLoss(delta=30)` 近 L2; 纯 L1 会把运动幅值压到 1/2 (实测 |p| 17.8 vs 真值 33.0mm)。
- 运动步过采样权重 8×; 门控 BCE 权重 0.5。
- 小数据 (千级) 上 `K=4` 胜过 `K=8/16/32` —— 长历史只会加大过拟合; 每轮训练 3~12s (XPU)。
- 残差模式 (几何外推打底 + 网络学残差) 在本数据上**没有赢**, 但它把 |p| 拉到与真值同量级 (33.0 vs 33.0),
  幅值对了、方向仍差 ⇒ 说明瓶颈在方向判定, 不在幅度。

## 汇报纪律
先给「训练段 vs 测试段」两个数字 + 空间覆盖距离, 再说边界 (无视觉/5Hz/静止帧占比/未接真机下发)。
不能把「比不动基线好 22%」说成「理解了空间」—— 训练段 3.6mm 才是模型真的会的位置, 测试段没覆盖就是没覆盖。

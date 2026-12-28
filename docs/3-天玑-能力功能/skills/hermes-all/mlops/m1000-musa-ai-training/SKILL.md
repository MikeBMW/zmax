---
name: m1000-musa-ai-training
description: "在摩尔线程 M1000/aibox 上装工程并跑 MUSA 训练。"
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [musa, mthreads, m1000, aibox, arm, intact, training]
    related_skills: [se3-manifold-engine-wiring, cross-host-update-sync, zmax-agent-sync, intel-xpu-training]
---

# 摩尔线程 M1000 (aibox) 装机 + INTACT 训练

## When to Use
- 要把 Z-MAX 工程/数据装到 aibox (ARM aarch64 + M1000 GPU) 并在那训练
- 在 MUSA 上跑 torch 模型时报 backend/extension/import 错
- 要对比 M1000 与 550C/4060 的算力或训练吞吐

## 硬件与环境事实 (实测)
- aibox: 12 核 ARM Cortex-A78 @2.65GHz, 32GB RAM, 468GB 盘, 摩尔线程 M1000 31.9GB, MUSA 5.1.0 (驱动 5.1.1-M1000), 无 NVIDIA。
- **可用的 torch_musa 在现有 conda env**: `/usr/local/miniforge3/envs/vllm/bin/python` (torch 2.9 + torch_musa 2.9; 系统 python3 无 torch)。
- 跑之前必须 `. /etc/profile.d/musa-sdk.sh` (设 LD_LIBRARY_PATH 到 `/usr/local/musa/lib`); cwd 不能是带同名 `torch` 目录/文件的路径 (在 `/tmp` 或 repo 根测通)。
- 验证: `cd /tmp && . /etc/profile.d/musa-sdk.sh && /usr/local/miniforge3/envs/vllm/bin/python -c "import torch, torch_musa; print(torch.musa.is_available(), torch.musa.device_count())"` → `True 1`。设备字符串用 `DEVICE=musa`；用 `torch.musa.*`，不要写 `torch.backends.musa`。
- 实测矩阵乘 (训练并行时): fp16/bf16 ≈ 10 TFLOPS, fp32 ≈ 2.4 TFLOPS；当前 INTACT-Frenet 训练 GPU 利用率仅 ~26%，小数据任务不是算力瓶颈。
- aibox 账号/口令由用户提供，SSH 用 `sshpass -e` 的 `SSHPASS` (不要写进仓库/技能)；sudo 需口令。

## 装工程: 只传必需子集，别搬整个 zmax_data
- 代码: 在本机 repo `git archive --format=tar.gz HEAD -o zmax_code.tgz` (约 110MB)。
- 数据从 550C 取紧凑版打包 (aibox 上 DATA_ROOT=ZMAX_ROOT/zmax_data):
  - `zmax_data/scene_train` **用 550C 的 46MB 版**(samples_meta+z_bank_224+压缩图)；本机原始图 877MB，训练只读 z_bank，不必传。
  - `zmax_data/stable-wm-cache/checkpoints/intact_l4_current` (~81MB)
  - `zmax_data/rokae_sdk/real_traj_demo.json` + `real_traj_teach.json`
  - `zmax_data/traj_phase/phase251_20261124/geo_raw.json`
  - `tools/intact_inproc_libs` (~45MB: hydra/lightning/loguru/omegaconf 等)
  - `external/INTACT-JEPA` (~2.9MB，从 550C 的 `/home/intel/zmax_models/external/INTACT-JEPA` 取)
  - `reports/intact_frenet_5fold_summary_550c.json` 作基线对照
- 解包映射: 550C 包里的 `zmax_550c/<path>` → `<ZMAX_ROOT>/<path>`；`zmax_models/external/INTACT-JEPA` → `<ZMAX_ROOT>/external/INTACT-JEPA`。
- 🔴 `tools/train_scene_intact_vit_r.py` 的 `ROOT` 曾硬编码 `/home/ubuntu/zmax`；改为 `ROOT = os.environ.get("ZMAX_ROOT") or ...`。

## 训练
- **Bishop INTACT-Frenet 5 折** (推荐先跑, 自包含):
  ```
  . /etc/profile.d/musa-sdk.sh; cd /home/aibox/zmax
  ZMAX_ROOT=/home/aibox/zmax DEVICE=musa EPOCHS=400 VA_PHASE=$f \
    /usr/local/miniforge3/envs/vllm/bin/python -u tools/train_intact_frenet.py
  ```
  实测 M1000 约 **2.6 分钟/折** (f0 141s/f1 148s/f2 149s)，5 折约 13 分钟；结果写 `reports/intact_frenet_<ts>_f<k>.json` 和 `intact_frenet.pt`，日志里每折有 `intact_frenet/zero/mean/last_prev` 的 `axial_mm/radial_mm/rot_deg`。
- **原生动作头 `train_scene_intact_vit_r.py`**: 走 `intact_inproc` 运行时；env 缺 `gymnasium` 等小依赖时向 vllm env 补装 (`/usr/local/miniforge3/envs/vllm/bin/pip install gymnasium`)；worker 缺依赖会打印 `[intact-worker] 依赖缺失: ModuleNotFoundError ...` 然后 `model=None` → `AttributeError: 'NoneType' object has no attribute 'to'`，看到 `NoneType.to` 先查这行。冒烟用 `INTACT_VIT_EPOCHS=1`，勿用管道吞输出 (tail 截断会掩盖 traceback)。
- 长跑用 `nohup run_frenet_5fold.sh > reports/frenet_5fold_aibox.log 2>&1 &`，用日志 `=== fold k` / `[save] ... elapsed=` 算 ETA。

## 转移/验证注意
- 大包别从本机直接推：本机→aibox Wi-Fi 传 200MB 可用 `sshpass -e scp`，但 877MB 本机图集不必要；550C 紧凑 tar 先拉到本机 scratch 再推 aibox。
- 判完成看三样: `reports/intact_frenet_*_f*.json` 逐折存在、`frenet_5fold_aibox.log` 出现 `ALL_DONE`、`ps` 无残留训练进程。
- 对比口径: 小模型/687 样本时 GPU 算力不是瓶颈；4060 的 FP32/FP16 算力比 M1000 高 3–6 倍，但 M1000 显存 31.9GB 是 4060 (8GB) 的 4 倍。

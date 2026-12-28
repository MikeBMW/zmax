---
name: musa-gpu-training
description: "Use when 在 MUSA/M1000 (aibox) 装工程或跑训练或问算力."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [musa, mthreads, m1000, aibox, aarch64, torch_musa, training, intact]
    related_skills: [intel-xpu-training, cross-host-update-sync, remote-link-operations]
---

# 摩尔线程 MUSA (M1000/aibox) 工程安装与训练

## When to Use

- 要在 aibox（10.163.149.90，ARM aarch64 + MTT M1000 31.9GB）上装 Z-MAX 工程或跑 INTACT/任意 torch 训练
- 系统 `python3` 没 torch，要确认该用哪个解释器
- 问 M1000 算力 / 与 RTX 4060 对比

## 1. 环境：不要新建 venv，用预装的 vllm conda 环境

```bash
P=/usr/local/miniforge3/envs/vllm/bin/python   # 只有这里有 torch + torch_musa
. /etc/profile.d/musa-sdk.sh                   # 必须先 source：设 LD_LIBRARY_PATH=/usr/local/musa/lib
cd /tmp   # 或仓库根；不要在有同名 torch 模块/目录的 cwd 下 import
$P -c "import torch, torch_musa; print(torch.__version__, torch.musa.is_available())"
```

- 预装版本：torch 2.9 + torch_musa 2.9（MUSA SDK /usr/local/musa，驱动 5.1.1-M1000）。
- **不 source musa-sdk.sh 的症状**：`MUSA error: mublas` 或 `Please try running Python from a different directory!`（torch_musa 的 C 扩展加载失败，真实原因是 LD_LIBRARY_PATH 缺 `/usr/local/musa/lib`，不是目录问题）。
- 缺小依赖（如训练脚本报 `No module named 'gymnasium'`）直接装进 vllm 环境：`$P -m pip install gymnasium`；不要动 torch/torch_musa。
- 训练传 `DEVICE=musa`；torch 2.9 会自动加载 torch_musa 后端。

## 2. 装工程：代码归档 + 最小数据包，别整棵 165GB zmax_data

- 代码：`git archive --format=tar.gz HEAD -o zmax_code.tgz`（~108MB）。
- 数据：从 550C 取紧凑版（`scene_train` 46MB、`stable-wm-cache/checkpoints/intact_l4_current` 81MB、`rokae_sdk/real_traj_{demo,teach}.json`、`traj_phase/phase251_*/geo_raw.json`、reports 基线）打成 ~100MB tar；本地 zmax_data/scene_train 是 877MB 原始图集，训练用 z_bank_224.pt 不需要原图。
- 原生动作头 `train_scene_intact_vit_r.py` 还要 `external/INTACT-JEPA`(~3MB) + `tools/intact_inproc_libs`(~45MB) + gymnasium；Bishop 版 `train_intact_frenet.py` 自包含。
- 脚本里硬编码的 `ROOT="/home/ubuntu/zmax"` 一律改成 `os.environ.get("ZMAX_ROOT") or ...`，aibox 上 `export ZMAX_ROOT=/home/aibox/zmax`；`intact_inproc.py` 自己用 `dirname(dirname(__file__))` 不用改。
- 目录：`/home/aibox/zmax`（含 `zmax_data/`、`external/`、`tools/`）；解包前 `mkdir -p` 好，tar 里带 `zmax_550c/`、`zmax_models/` 前缀的路径要映射到 `~/zmax/` 下。
- 登录：`SSHPASS=aibox sshpass -e ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no aibox@10.163.149.90`；sudo 口令同 aibox。

## 3. 跑 Bishop INTACT 5 折（实测 ~2.6 min/折）

```bash
cat > ~/zmax/run_aibox_frenet_5fold.sh <<'EOF'
#!/bin/bash
. /etc/profile.d/musa-sdk.sh
cd /home/aibox/zmax
export ZMAX_ROOT=/home/aibox/zmax DEVICE=musa EPOCHS=400
for f in 0 1 2 3 4; do echo "=== fold $f $(date +%T)"; VA_PHASE=$f /usr/local/miniforge3/envs/vllm/bin/python -u tools/train_intact_frenet.py; done
echo "ALL_DONE $(date +%T)"
EOF
nohup ~/zmax/run_aibox_frenet_5fold.sh > ~/zmax/reports/frenet_5fold_aibox.log 2>&1 &
```

- 远程跑长任务用 nohup + 日志文件；进度看 `grep -E "^===|^\[save\]|^\[eval\]" log`。
- 687 样本 / 400 epoch：M1000 141~149s/折，5 折 ~13 min；比 550C XPU（~4 min/折）快。
- 判读照旧：轴向 < zero 且 < last_prev、旋转不劣化 >5% 才算候选；不要只报“比 zero 好”。

## 4. 算力口径：报实测，不编 spec

现场 torch 矩阵乘 benchmark（注意训练在跑会略压低数字并注明）：

| dtype | M1000 实测（训练同时） | RTX 4060 参考 |
|---|---|---|
| FP32 | ~2.4 TFLOPS | 15.1 TFLOPS |
| FP16/BF16 矩阵 | ~10 TFLOPS | 30–60 TFLOPS (tensor dense) |
| 显存 | 31.9GB 统一内存 | 8GB GDDR6 / 272 GB/s |
| CPU | 12 核 Cortex-A78 @2.65GHz，32GB RAM | x86 |

- 实测命令：`a=torch.randn(4096,4096,device='musa',dtype=dt); a@b` 迭代 5 次算 `2*N**3/t`。
- 结论模板：4060 纯算力强 3–6 倍；M1000 显存 4 倍、端侧低功耗、MUSA/aarch64 生态弱；当前小数据训练 M1000 只 26% 利用率、瓶颈在数据不是算力，换 4060 提升有限。
- 训练时资源快照：`mthreads-gmi`（利用率/显存/温度）、`uptime`、`free -h`、`df -h /`。
- 用户（老倪）会追问“算力多少”：先给人话结论，再给实测表；没有官方 spec 就直说实测。

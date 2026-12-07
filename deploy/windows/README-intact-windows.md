# 在 Windows 上验证 INTACT-JEPA（一条命令）

Windows 这台是 RTX 4060 8G。官方口径是 Ubuntu 22.04 + py3.10 + torch2.6 + cu124；Windows 能装、能验，差别只有三点（下面写清）。

## 跑什么

```powershell
# 1) 拿脚本（550C 的 8888 常驻站，不依赖 GitHub 通不通）
curl.exe -O http://10.163.149.123:8888/agent/win/intact_verify_windows.ps1

# 2) 跑（普通权限；ExecutionPolicy 只在这次生效）
powershell -ExecutionPolicy Bypass -File .\intact_verify_windows.ps1 -Repo D:\INTACT-JEPA -Cache D:\zmax_data\stable-wm-cache
```

可选：
- `-Quick` 只验 venv+torch+import（约 3 分钟，先判“能不能跑”）
- `-Cpu` 无 N 卡/只想验 import（不装 cu124）
- `-Cache <路径>` 指向已有缓存根（含 `datasets/` 与 `checkpoints/`）；不传则用 `<仓库>\..\zmax_data\stable-wm-cache`，再没有就留空

脚本干的事就是官方 install.sh 的 Windows 等价物 + 官方 preflight：
1. 打机器基线（OS/核数/内存/`nvidia-smi` 驱动版本/显存）
2. 没有代码就 `git clone --depth 1` 到 `-Repo`，打印 HEAD
3. `uv venv --python 3.10`（没 uv 就退到系统 py3.10，仍不是 3.10 直接报错）
4. 装 `torch==2.6.0 torchvision==0.21.0`（`--index-url .../cu124`，全部 `--only-binary=:all:`，不搞源码编译）+ `requirements-dev.txt`
5. `pip check` → `import torch/stable_worldmodel/mujoco/h5py/lancedb` → `pytest tests` → `python scripts/preflight_check.py train-single --task pusht --train-seed 3072`
6. 全量日志落 `intact_verify_report.txt`（脚本同目录）

## 预期结果（照着判，不用猜）

| 项 | 合格长相 | 不合格长相 |
|---|---|---|
| torch | `2.6.0+cu124`，`cuda_available True`，`device NVIDIA GeForce RTX 4060` | 版本变 `+cpu`（索引没走对）/ `cuda_available False`（驱动旧） |
| 依赖 | `stable-worldmodel 0.1.0 · stable-pretraining 0.1.7 · hydra 1.3.2 · mujoco 3.8.1 · numpy 2.2.6 · h5py 3.16.0` | 任一 ModuleNotFoundError |
| preflight | `python/dependencies/CUDA/Math-SDPA/训练配置/变体矩阵` 全 PASS，27 tests PASS | 包版本或 CUDA 行红 |
| preflight 的 FAIL | 只允许两条：`code integrity`（我们的树改过 jepa.py/module.py/train.py/intact.yaml，属预期；新 clone 会 PASS）与 `dataset/pusht: missing ...pusht_expert_train.lance`（Windows 没搬数据，属预期） | 出现别的 FAIL 才是环境问题 |
| 显存 | `GPU memory: recommended >= 80.0 GiB` 一定 WARN——4060 只有 8G。这是**训练门槛**，不是安装问题 | —— |

所以在 Windows 上「装对了」的终态签名是：
`FINAL: FAIL (10 pass, 2~3 warn, 1~2 fail)`，且那 1~2 条 FAIL 就是 `code integrity` / `dataset/pusht`。**任何别处红都不算装对。**

Ubuntu 侧（550C / 本机）同命令实测基线（2026-12-08）：
`10 pass, 3 warn, 2 fail` —— PASS: py3.10.20 / deps / CUDA 12.4 / Math-SDPA / 训练配置 14 值 / 变体矩阵 / cache root / GPU count / unit tests 27 passed；
FAIL: code integrity（本地改动）+ dataset/pusht（未放 pusht_expert_train.lance）。

## 三个 Windows 差异（脚本已处理）

1. **EGL 不存在**：官方 `.env` 是 `MUJOCO_GL=egl`，Windows 没有。脚本设 `MUJOCO_GL=glfw` 并清掉 `PYOPENGL_PLATFORM`。渲染类评测（mujoco）要真跑时也用 `glfw`。
2. **wheel 必须全预编译**：`hdf5plugin 6.0.0 / lancedb 0.30.2 / mujoco 3.8.1 / opencv 4.13 / pymunk` 都有 win_amd64 wheel；脚本一律 `--only-binary=:all:`，缺 wheel 会立刻失败而不是去编 C++（那台机器没 MSVC 就会白等）。
3. **torch 索引可能慢/被墙**：`download.pytorch.org` 不通时换镜像再跑同样版本，例如
   `pip install torch==2.6.0 torchvision==0.21.0 -f https://mirrors.aliyun.com/pytorch-wheels/cu124`（或清华源对应目录），**必须仍是 2.6.0+cu124**，不然 preflight 的 dependencies/CUDA 两行会红。

## 要真跑评测才需要的数据

preflight 只验环境，不需要数据。要跑 `eval_official.sh direct cube <权重目录> <seed> <n>` 才需要：
- `$STABLEWM_HOME/datasets/ogbench/cube_single_expert.h5`（或 pusht/reacher/tworoom 对应文件）
- `$STABLEWM_HOME/checkpoints/<权重目录>`，目录里**只能有一个 .pt**（多个 .pt 会让加载器抛 Ambiguous checkpoint → 静默 trained=False → 零动作）

Windows 上想跑，先把 550C 的 `zmax_data/stable-wm-cache` 里这两样搬过去，再用 `-Cache` 指过去。

## 已知不用管的

- `preflight` 的 `git branch: expected junhan, found main` WARN：上游期望 `junhan` 分支，`main` 是发布分支。
- `git worktree: tracked files have local modifications` WARN：我们的 fork 有本地改动（skill_dim 通道 + 0x0 死锁修复）。

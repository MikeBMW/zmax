# 安装与验证 (官方 install.sh / preflight 口径)

验证「这套 INTACT 环境装对了没有」不靠读日志，靠官方 `scripts/preflight_check.py`。

## 官方安装 = 4 行，且只装 Python 环境

```bash
git clone https://github.com/zju3dv/INTACT-JEPA.git && cd INTACT-JEPA
bash scripts/install.sh cu124          # 换 cpu 只为 import/配置检查
source .venv/bin/activate
cp .env.example .env && vi .env         # 改 STABLEWM_HOME / LOCAL_DATASET_DIR
```

`install.sh` 全文 51 行，实际做的就 5 件事：
1. `uv venv --python 3.10`（无 uv 才退到系统 `python3.10 -m venv`，仍不是 3.10 直接 exit 2）
2. `torch==2.6.0` + `torchvision==0.21.0`，`--index-url .../whl/cu124`（cpu 分支换 `.../whl/cpu`）
3. `pip install -r requirements-dev.txt`（= `requirements.txt` + `pytest==9.1.1`）
4. `pip check`
5. `pytest -q tests`（装完即自测，这一步就该是绿的）

**它不下载数据集和权重**（官方原话：never downloaded implicitly）：数据靠 `.env` 指向的
`$STABLEWM_HOME/{datasets,checkpoints}`，本机 `~/stable-wm-cache` 是软链 → `zmax/zmax_data/stable-wm-cache`。
期望体积：`.venv` ≈ 7.4G、仓库 11G、依赖 192 个包。

## 验证 = preflight_check.py，不是 verify_install.py

```bash
STABLEWM_HOME=... LOCAL_DATASET_DIR=... .venv/bin/python scripts/preflight_check.py \
  train-single --task pusht --train-seed 3072
```

- 位置参数是 `{train-single,train-multitask,eval-official,eval-clear}`，另有 `--task/--train-seed/--json-output/--skip-tests/--strict-resources`。
- 🔴 仓库里**没有** `scripts/verify_install.py`，也没有 `scripts/fleet_env.sh`（scripts/ 只有 install.sh、preflight_check.py、
  eval_official.sh、eval_direct.sh、eval_clear_v051.sh、train_single.sh、train_multitask.sh、audit_previous_action_loader.py）。
  有人贴来带这两个名字的“官方步骤”= 别的版本/别的项目，先 `ls scripts/` 再回答，别顺着确认。

### 合格签名（Ubuntu + cu124 实测）

```
FINAL: FAIL (10 pass, 3 warn, 2 fail)
PASS  training seed / python 3.10.20 / dependencies(torch=2.6.0+cu124, stable-worldmodel=0.1.0,
      stable-pretraining=0.1.7, lightning=2.6.4, hydra-core=1.3.2, omegaconf=2.3.0, numpy=2.2.6, h5py=3.16.0)
      / CUDA(runtime 12.4, 1 GPU) / Math-SDPA guards / training config 14 values / variant matrix
      / cache root / GPU count / unit tests 27 passed
FAIL  code integrity：本地改过 jepa.py/module.py/train.py/intact.yaml —— 干净的 clone 会 PASS
FAIL  dataset/pusht：missing …/pusht_expert_train.lance —— 没放数据属预期
WARN  git branch（期望 junhan，实为 main）· worktree 有本地改动 · GPU memory 建议 >=80GiB
```

判据：**FINAL 是 FAIL 不等于环境坏**。允许的 FAIL 只有 `code integrity`（本地改动/我们的 fork）与
`dataset/*`（未放数据）两类；`python` / `dependencies` / `CUDA` 三行任何一条红才是真没装对。
装/验分离：仅验环境不需要任何数据，preflight 自己会报缺。

## Windows 上验（RTX 4060 那台）

一键脚本在仓库 `deploy/windows/intact_verify_windows.ps1`（+ `README-intact-windows.md` 记判据表）：

```powershell
curl.exe -O https://raw.githubusercontent.com/MikeBMW/zmax/main/deploy/windows/intact_verify_windows.ps1
powershell -ExecutionPolicy Bypass -File .\intact_verify_windows.ps1 -Repo D:\INTACT-JEPA -Cache D:\zmax_data\stable-wm-cache
```

`-Quick` 只验 venv+torch+import（3 分钟）；`-Cpu` 无卡时装 CPU 版。三处必须偏离官方：

| 差异 | 做法 | 原因 |
|---|---|---|
| 无 EGL | `MUJOCO_GL=glfw`，并删掉 `PYOPENGL_PLATFORM` | `.env.example` 里那两行是 Linux 口径，Windows 没有 EGL |
| wheel 全预编译 | 每个 pip 都 `--only-binary=:all:` | 那台机器没 MSVC，缺 wheel 时让它立刻失败，别去编 C++ 干等 |
| torch 索引可能不通 | 换国内镜像但**版本必须仍是 `2.6.0+cu124`** | 变成 `+cpu` 时 preflight 的 dependencies/CUDA 两行会红，看着像环境坏 |

## Windows 跑评测要搬的东西

preflight 不需要数据；要 `eval_official.sh direct cube <权重目录> <seed> <n>` 才需要：

- `$STABLEWM_HOME/datasets/ogbench/cube_single_expert.h5`（或 pusht/reacher/tworoom 对应文件）
- `$STABLEWM_HOME/checkpoints/<tag>/`，目录里**恰好一个 .pt**（见 SKILL.md 第 0 节）
- 脚本类 `scripts/*.sh` 在 Windows 上要么走 Git Bash/WSL，要么手抄等价 python 命令

## 被问「当时你是怎么装的」：用产物反推，不靠回忆

安装过去几个月后只能从文件反推，四份证据就够:

| 证据 | 命令 | 能证明什么 |
|---|---|---|
| venv 怎么建的 | `cat .venv/pyvenv.cfg` | `uv = 0.11.32` + `home=…/uv/python/cpython-3.10-…` ⇒ 是 `uv venv --python 3.10`，不是系统 venv |
| 包怎么进来的 | `cat .venv/lib/python3.10/site-packages/*.dist-info/INSTALLER \| sort \| uniq -c` | 全部 `uv` 或全部 `pip`，与上一行对得上 |
| 依赖版本 | `uv pip list --python .venv/bin/python` | 192 个包的实版本；⚠️ 这个 venv **没装 pip**，`python -m pip list` 返回空，别据此说“没装包” |
| 时序 | `stat -c '%y %n' .env .venv/bin/python`、`.pytest_cache/` 的 mtime | `.pytest_cache` 存在 ⇒ install.sh 最后那步 pytest 真跑过 |
| 从哪拉的 | `git reflog --date=iso \| tail -3` | clone 时刻与 URL（能看出是不是 ghproxy 镜像）；本地提交也在这里 |

结论要写成「哪一步、什么时候、哪份文件为证」，不要写“应该是按官方装的”。

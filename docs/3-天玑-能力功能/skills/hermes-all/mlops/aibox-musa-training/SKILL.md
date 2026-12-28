---
name: aibox-musa-training
description: "Use when 在aibox(M1000/MUSA/aarch64)装Z-MAX并跑INTACT训练."
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [aibox, musa, m1000, torch-musa, aarch64, intact, training, zmax]
    related_skills: [intel-xpu-training, cross-host-update-sync, zmax-release-versioning]
---

# aibox (摩尔线程 M1000 / aarch64 / MUSA) 装工程 + INTACT 训练

## When to Use
- 把 Z-MAX 工程/数据装到 aibox (ARM aarch64 + M1000) 并在上面训练 INTACT / 其它小模型
- 排查 aibox 上 `import torch_musa` 失败、训练不知道用什么设备/解释器、装包/数据缺件

## 环境画像 (登录后先确认)
- `ssh aibox@<ip>`，账号 `aibox`；口令用 `sshpass -e` + `SSHPASS` 注入，不落盘。
- CPU: 12 核 ARM Cortex-A78 @2.65GHz；RAM 32GB；根盘 468GB (约 409GB 可用)。
- GPU: 摩尔线程 M1000，显存 31.9GB，驱动/MUSA 在 `/usr/local/musa*`、`/opt/moore-threads`、`/opt/m1000-mtc-toolkit`；用 `mthreads-gmi` 看显存/利用率/温度。
- 实测矩阵乘 (训练同时测): FP16/BF16 ≈10 TFLOPS，FP32 ≈2.4 TFLOPS；对比桌面 RTX 4060 (FP32 15 TFLOPS) 算力弱 3-6 倍但显存 4 倍。

## Python/MUSA 运行环境 (关键)
- 可用解释器: `/usr/local/miniforge3/envs/vllm/bin/python` (torch 2.9.0 + torch_musa 2.9.0 已装，与 torch 2.9 匹配)。不要用系统 python3(无 torch)。
- 每条命令先 `. /etc/profile.d/musa-sdk.sh`：它把 `/usr/local/musa/lib` 加进 `LD_LIBRARY_PATH`。**不 source 会 import 失败** (`Backend extension ... import failed` / `No module named 'torch_musa._MUSAC'`)，不是缺包，先查 `env | grep LD_LIBRARY_PATH` 与 `ls /usr/local/musa*/lib`。
- 验证 3 行: `. /etc/profile.d/musa-sdk.sh; cd /tmp; /usr/local/miniforge3/envs/vllm/bin/python -c "import torch, torch_musa; print(torch.__version__, torch.musa.is_available(), torch.musa.device_count())"` → 必须 `2.9.0 True 1`。
- 训练统一走环境变量: `DEVICE=musa`（脚本里 torch 自动/显式走 MUSA backend）；不要用 `cuda`/`xpu`。
- 缺小依赖直接 `/usr/local/miniforge3/envs/vllm/bin/pip install -q gymnasium` 之类补进该 env；**不要动 torch/torch_musa**。
  - pip 装包加 `-i https://pypi.tuna.tsinghua.edu.cn/simple`（aibox 上 pypi.org 慢到几分钟装不完）；env 的 site-packages 对 aibox 不可写，pip 会装到 `~/.local/lib/python3.10/site-packages`，仍在 sys.path 上并覆盖 env 包。
  - 跑 INTACT 场景动作推理 (`intact_scene_vit_r`) 的版本红线：`transformers==5.16.1`（5.3.0 的 ViT 键名与权重不匹配）、`numpy==1.26.4`（numpy 2.x 让 torch_musa numpy bridge 报 `Numpy is not available`）、装 matplotlib；详见 `zmax-tray-scene-simulation` 的 `references/aibox-scene-service.md`。

## 装 5.50.x 工程 + 数据 (aibox 布局)
- 目标目录 `/home/aibox/zmax` (解压代码包，不建新 venv)。
- 代码从本机 repo `git archive` 打包 (当前主干，含 5.50.789)，解压后 `ROOT` 不再是 `/home/ubuntu/zmax`: 所有训练/数据脚本统一读 `ZMAX_ROOT=...`（`train_scene_intact_vit_r.py` 等硬编码路径已改成 `os.environ.get("ZMAX_ROOT") or "/home/ubuntu/zmax"`）。
- 不要搬 165GB 全量 `zmax_data`；从 550C 的紧凑子集打包 (约 100MB tar) 即可训练:
  - `zmax_data/scene_train` (550C 上约 46MB 紧凑版: samples_meta + z_bank + images)
  - `zmax_data/stable-wm-cache/checkpoints/intact_l4_current` (约 81MB)
  - `zmax_data/rokae_sdk/real_traj_{demo,teach}.json` + `zmax_data/traj_phase/phase251_*/geo_raw.json`
  - `reports/intact_frenet_5fold_summary_550c.json` (基线对照)
  - 原生 `train_scene_intact_vit_r.py` 还需要: `tools/intact_inproc_libs` (从 550C tools 拷) + `external/INTACT-JEPA` + 上述 `intact_l4_current`。
- 本机→aibox 直接 `sshpass -e scp` 三个 tar (代码/数据/原生依赖) 到 `/tmp/` 后解包；550C 与本机 Wi-Fi 同网段时先拉到本机 scratch 再推 aibox。

## INTACT 训练
### Bishop 标架版 (已验证，主用)
`tools/train_intact_frenet.py` 是 Bishop/Frenet 标架 6Δ (Δs,ΔdN,ΔdB,ΔωN,ΔωB,ΔωT)，纯 torch，最强先跑它:
```
. /etc/profile.d/musa-sdk.sh
cd /home/aibox/zmax
export ZMAX_ROOT=/home/aibox/zmax DEVICE=musa EPOCHS=400
for f in 0 1 2 3 4; do VA_PHASE=$f /usr/local/miniforge3/envs/vllm/bin/python -u tools/train_intact_frenet.py; done
```
- 实测 687 样本/3 条轨迹: 141–149 s/折 (400 epoch)，5 折约 13 分钟；首轮启动会编译/初始化，先跑 `EPOCHS=5` 冒烟确认 `DEVICE=musa`。
- 输出 `reports/intact_frenet_*_f*.json` + 日志；逐折指标行 `[eval] [{"name":"intact_frenet",...}, {"name":"zero"...}, {"name":"last_prev"...}]`，要对比 zero/last_prev 两基线，不能只看 loss。
- 跑训练时后台启动 nohup 脚本 + 重定向日志；轮询日志 `[ep`、`[save]` 时间戳算 ETA。

### 原生动作头 `train_scene_intact_vit_r.py` (依赖较重)
- 该脚本 import 的 INTACT runtime worker 需要 `gymnasium` (vllm env 原本没有 → `ModuleNotFoundError: No module named 'gymnasium'`，装后重试)；缺其他包按报错逐个补进 vllm env。
- 需要 `ZMAX_ROOT` 指向 aibox 工程、数据 `zmax_data/scene_train`、权重 `zmax_data/stable-wm-cache/checkpoints/intact_l4_current`、`tools/intact_inproc_libs` 与 `external/INTACT-JEPA`。开跑前先 `INTACT_VIT_EPOCHS=1` 验证全链路，再放全量；缺任一目录会得到 `AttributeError: 'NoneType' object has no attribute 'to'`（INTACT worker 构造返回 None），要看上一行真实 `依赖缺失:` 输出。

## 资源与监控
- 训练时看 `mthreads-gmi` (GPU% / 显存 / 温度)、`free -h`、`ps -eo pid,pcpu,pmem,rss,etime,args | grep train_`；这个规模 INTACT 只用约 2 核 CPU、8GB 内存、8GB 显存，余量很大。
- 跑完/跑中查报告: `ls -lt ~/zmax/reports/intact_frenet_*`、`grep -E '^===|^\[save\]|ALL_DONE' ~/zmax/reports/frenet_5fold_aibox.log`。

## 坑
- `sshpass` 传密码要 `export SSHPASS=...` 后用 `sshpass -e ssh`，不要把口令写进命令行/文件。
- aibox 是 ARM aarch64: x86_64 wheel 不能装；pip 默认从 pypi 拿 aarch64 包通常可用，能直接装 CPU/纯 Python 依赖，但 torch 必须用预装 torch_musa 版本。
- 不要把 aibox 当 550C 用 `DEVICE=xpu` 或 8811 真机/产线服务；aibox 没有珞石 SDK/产线服务，只做离线训练与数据准备。aibox 本机可另起仿真场景服务（8888，需先停用占用该端口的 MT `mcu_tool_server.service`；解释器/环境/必需数据见技能 `zmax-tray-scene-simulation` 的 aibox 场景服务参考文档）。
- 数据/代码从 550C 拿时用 550C 上验证过的紧凑数据集 (46MB) 而不是本机 877MB 原始图库，传输快且与既有训练口径一致。

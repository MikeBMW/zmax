---
name: intel-xpu-training
description: Use when 在 Intel XPU/MUSA 等非NVIDIA加速机训练 Z-MAX.
---

# Intel Arc XPU 训练 (torch xpu + ultralytics)

适用: Nodka PTL 类工控机 (Core Ultra X7 358H, Arc B390 iGPU, Python 3.12, 无 CUDA、无 oneAPI compiler)。
torch CUDA 版在这里只能跑 CPU; 要真用上 Arc 必须换 **`+xpu` wheel**。
推理走 OpenVINO 是另一条路, 见 `intel-edge-npu-deployment`。

## When to Use (何时用)
- 要在这台 Intel 工位机上装/修 `+xpu` torch、torchvision, 或训练报 IGC / matplotlib / cv2 类错误。
- 要判断训练是真在 Arc 上算, 还是空转。
- 要跑/维护「训练→评估→择优」自进化守护 (`zmax_evolve_intel.py`): 连续多代不涨点、
  台账里多代 mAP 逐位相同、某代起整体掉一截、lvl_zero 掉卡。
- 要把采纳后的权重换到在役 OpenVINO IR 上。

## 链路 (顺序不能乱)
1. **torch 2.7.1+xpu wheel** — 外网单线程下不动 (CDN 边缘缓存不一致: 前 30MB 6.6MB/s, 150-180MB 574B/s)。
   用 **16 段并发 curl + 合并 + 大小校验**, 几十秒拿完 677MB。从有网的机器下好再 rsync 比在边缘机 pip 快得多。
2. **torchvision 0.22.0+xpu** (只 2MB) — **必须装**, 理由见下「NMS」。装前先卸掉 CUDA 版 torchvision。
3. **intel-sycl-rt + intel-pti** — 缺 `libpti_view.so.0.10` 时软链同族 ABI (`intel-pti` 只带 `.so.1`)。
4. **matplotlib 桩** — py3.12 没有可用 cp312 版, 现成的都是 3.11 编的 C 扩展 (报 `_c_internal_utils` / `kiwisolver._cext`)。
   不要一个个下 cp312 依赖, 写个桩顶住 import 即可 (ultralytics 只在画图/字体用)。
5. **数据集用 `rsync -aL`** — 见下「数据集全是坏链」。
6. 训练: `device="xpu"`, `plots=False`。

## 判据: 真在 XPU 上算
训练日志里 **`GPU_mem` 有数** (如 0.297G) 且 loss 三项稳定下降 ⇒ 真在 Arc 上算。
`torch.xpu.is_available()` + `xpu count: 1` 只是前提, 不代表训练用上了。

🔴 **接手任何 XPU 训练前, 先跑一行最小算子探针 —— 它能一次排掉"以为是模型代码的错"**:
```bash
torch.xpu.is_available()                                  # True 也可能是假的
python -c "import torch; print(torch.__version__); torch.ones(4, device='xpu'); print('ok')"
```
`is_available()==True` 但 `torch.ones(4, device='xpu')` 报
`RuntimeError: level_zero backend failed with error: 44 (UR_RESULT_ERROR_UNSUPPORTED_FEATURE)` ⇒
**是这个 venv 的 `+xpu` wheel 跟驱动不匹配, 不是你的归一化/算子写错**。实测同机两个 venv:
`torch 2.14.1+xpu` 通不了 ones (也不能跑训练), `torch 2.10.0+xpu` 正常 ⇒ **先挑一个能过 ones() 的 venv 用**,
别急着升级/重装 torch (在这类工控机上"升到新版"反而是把能跑的版弄坏)。
同一层认知: **XPU 不做 fp64** —— 归一化 stats 若留在 float64 (`std + eps`), 也会报同一个 44。
在数据集侧/处理器侧统一 cast 到输入 dtype (`std.to(tensor.dtype)`), 不要它当"硬件坏了"。

实测 (yolov8n, 18,900 张, 320px, batch 8):
- 速度 **~4.2 it/s**, 约 9.4 分钟/epoch
- 2 epoch 全流程 1642 秒 (27.4 分钟, 含每 epoch 末验证)
- **mAP50 60.75% / mAP50-95 49.87% / P 99.47% / R 56.24%** (2 epoch ⇒ R 偏低是欠训练, 不是烂模型)
- 同一数据 4060 约 14 it/s ⇒ **Arc 比 4060 慢约 3 倍**, 但完全不占 4060
- 同机 640px / batch 8: **2.4~2.5 it/s, 约 20 分钟/epoch**, 评估 2100 张约 4 分钟
  ⇒ 进化环一代 (3~4 epoch) ≈ 1~1.3 小时, 4 代以上别用 `epochs=1` 省时间 (更贵还更差)

## 坑 (每个都实测踩过)

### 数据集全是坏链 (最容易白跑几小时)
`ls images/train | wc -l` 显示 18,900, 但训练报 `No labels found in ...cache` 或读图 `Errno 2`,
且每张图都被"跳过"而预处理看起来在跑。
真因: 源目录本身是符号链接, **rsync 不加 `-L` 会把链接本身传过去**, 指向的还是源机器路径。
```bash
find images/train -maxdepth 1 -type f | wc -l   # 0 ⇒ 全是链接
find images/train -maxdepth 1 -type l | wc -l   # = 总数 ⇒ 确认
du -shL 源目录                                  # 看真实体积 (171M 的"数据集"实际 1.9G)
```
修: `rsync -aLz 源/ 目标/`。传完必须复查 `真文件 == 总数` 且 `坏链 == 0`。

### NMS 崩在 Intel IGC 编译器
`IGC: Internal Compiler Error: Termination request sent to the program` +
`RuntimeError: The program was built for 1 devices`。这不是代码错, 是 **Arc 图形编译器在 NMS kernel 上崩**。
修: 装 **torchvision +xpu**。ultralytics `utils/nms.py` 逻辑是「torchvision 可用就走它」,
而 torchvision 的 NMS **没有 XPU kernel** ⇒ 自动落 CPU, 绕过 IGC。
CUDA 版 torchvision 在这里没用 (`operator torchvision::nms does not exist`)。

### 守护进程自己要 import 桩
把训练包进 systemd 长驻进程时, **主进程**必须也 `import mpl_stub`。
ExecStartPre 里的预检查是独立子进程, 不会生效 —— 表现是服务 active 但每代都 `No module named 'matplotlib'`。

### 桩不能做得太万能
`__getattr__` 返回同一个 `_Anything` 会让 `inspect`/`hasattr` 失效而崩。
只补 ultralytics 真用的那几个: `font_manager.findSystemFonts / findfont / FontProperties`、`use`、`Figure`、`close`。
漏 `findSystemFonts` 会卡在 `check_font`。

### cv2 软链要链 `.so` 文件本身
把 `dist-packages/cv2` **目录**软链成 `cv2` 会得到 `cv2.__file__ = None`、只有 7 个属性的空壳。
链 `cv2.cpython-312-x86_64-linux-gnu.so`。headless 缺 `imshow/waitKey` 补桩。

### 别用 `pgrep -f ultralytics` 判进程
会匹配到自己的 grep 命令行, 看到 `RSS 2.4MB / CPU 0%` 的假进程。按脚本名 `pgrep -f run_x.py` 或查端口。

## 自主进化守护 (`zmax_evolve_intel.py`, `:8810`)
每代从 `best.pt` 出发训练 → 固定验证集评估 → **有提升才采纳**。
- 采纳判据: `cand_map50 > best_map50 + margin(0.005)`; **mAP 未测到一律不采纳** (绝不当 0 或放水)
- 台账 `ledger.json`: 每代记权重/指标/耗时/数据集指纹/采纳理由
- **重启必须从台账恢复 `best_map50`**, 否则第一代被当「首个基线」无条件采纳, 哪怕更差
- 恢复代号用 `max(generation)` 而非 `len(entries)` (基线 gen0 占一条), 否则重启跳代
- ultralytics 每 epoch 末都会验证一次挑 best.pt ⇒ 每代耗时 ≈ epoch数 ×(训练+验证), 3 epoch 约 40 分钟
- **每代必须变异**: 训练是确定性的, 超参不变时连续多代的 mAP50 会到 15 位小数全同 —— 那不是「收敛」, 是没在搜索。按代数采样 mutation 并记进台账
- **短程微调三件套**: 显式 `optimizer="AdamW"`(留 auto 会静默忽略 lr0) + `lr0≈0.002` + `warmup_epochs=0.5`(默认 3.0 在 3~4 epoch 里等于整程 warmup); 绝不用 `epochs=1`
- `imgsz` 必须等于在役 IR 输入尺寸 (通常 640)
- XPU 偶发 `level_zero ... DEVICE_LOST`(xe GT0 job timeout): 同代重试 3 次、间隔 90s, 不要计作进化失败
- 看进度读 `runs/genNNN/results.csv`, 别 grep `evolve.log` (进度行带 \r, 一次十几万字符)

## INTACT 原生动作头训练 (train_scene_intact_vit_r.py, 550C XPU)

550C 要重训 INTACT 原生动作头 (LoRA2 on intent_actor/action_encoder, 右手) 的完备条件 (2026-12-28 实测, 88.6s 跑完 120 epoch):

1. **代码树**: `/home/intel/zmax_550c` (脚本里 ROOT 写死 `/home/ubuntu/zmax` → 软链到此树), 需 `tools/intact_inproc.py` `/home/intel/zmax_550c/external/INTACT-JEPA` · `zmax_data/scene_train/{samples_meta.json,images,z_bank_224.pt}` · `zmax_data/stable-wm-cache/checkpoints/intact_l4_current/{config.json,weights.pt}`。
2. **两个必补软链/资产**: `external/INTACT-JEPA` 550C 上在 `zmax_models/external/INTACT-JEPA` (2.9M 纯代码), 做 `ln -sfn /home/intel/zmax_models/external/INTACT-JEPA /home/intel/zmax_550c/external/INTACT-JEPA`; `z_bank_224.pt` 与 `intact_l4_current` 不在 550C, 从 4060 rsync/scp 过去 (2MB + 12KB)。
3. **gsxpu-venv 缺三个依赖** (按报错逐个补, 不要盲装整份 255 包 venv): `pip install imageio matplotlib attrs`。报错链是 `intact_inproc` 的 `trained:False reason=…`; 要 `HYDRA_FULL_ERROR=1` 才能看到真正缺的包 (`ModuleNotFoundError: No module named 'attrs'` 被包成 InstantiationException)。
4. **运行** (XPU, 后台): `DEVICE=xpu STABLEWM_HOME=…/zmax_data/stable-wm-cache INTACT_POLICY=intact_l4_current INTACT_RUNTIME=root INTACT_DEVICE=xpu setsid nohup /home/intel/gsxpu-venv/bin/python -u tools/train_scene_intact_vit_r.py > logs/xxx.log 2>&1 < /dev/null`。
5. **判据**: 日志 `[base] loaded=True keys=323` + `可训参数 141,056 / 总参数 21,117,848`; 训完 `[merge] layers=8 max|d|<1e-6`。实测 best ep30 `val_mse 0.0592 / mae 9.10deg / grip 0.991`, baseline `zero 9.90 / last 18.20`, 图像消融 `zero_z_t 10.58/zero_img 10.57` (说明图像真被用到)。
6. **与在役权重同源**: 同 seed/数据下 XPU 重训结果与 zmax_models 在役 `intact_scene_vit_r` 指标 1e-5 级一致 (可复现) — 想上新权重就把 `zmax_550c/zmax_data/stable-wm-cache/checkpoints/intact_scene_vit_r{,_adapter}` 覆盖到 `zmax_models/zmax_data/stable-wm-cache/checkpoints/` 再 `systemctl restart zmax-intel-intact-model` (在役服务读 zmax_models 树 + 8893/unix sock)。

## INTACT-Frenet (Bishop 6Δ) 训练 on 550C XPU

老口径 Bishop/Frenet 影子模型 (`tools/train_intact_frenet.py` + `tools/intact_frenet_data.py`) 可直接搬 550C 训 (2026-12-28 实测):

1. 代码: 两个 py (ROOT 已改自 `__file__`/`ZMAX_ROOT`), `src/lerobot/manifold/corridor_frenet.py` 在仓库里已有; 数据要手动传 3 个真轨迹 json 到 550C 对应路径: `zmax_data/rokae_sdk/real_traj_demo.json`、`real_traj_teach.json`、`zmax_data/traj_phase/phase251_20261124/geo_raw.json` (923 帧 → 687 样本 13 段)。
2. 跑法: `cd /home/intel/zmax_550c && DEVICE=xpu ZMAX_ROOT=/home/intel/zmax_550c EPOCHS=400 VA_PHASE=<0..4> /home/intel/train_venv/bin/python -u tools/train_intact_frenet.py`。
3. 量速: 550C XPU 单折 196~209s (同机本地 CUDA 87s), 5 折约 17 分钟; 会覆盖 `reports/intact_frenet.pt`, 要留折权重先 `cp`. 
4. 实测 5 折均值 (550C): intact 7.51/3.09 mm/7.16° vs zero 15.75/3.26/6.19 · mean 8.12/3.28/6.29 · last_prev 6.96/2.79/6.60 → 轴向赢 zero/mean 但输 last_prev; radial/rot 无提升。结论同本地 (与本地 5 折 7.28/3.09/7.34 一致) → 瓶颈是 3 条 30Hz 平滑轨迹 687 样本太少, 不是算力。

5. **550C 自己采集的自动闭环** (`tools/frenet_self_loop.py`, 已装 crontab `7 * * * *` + `flock -n /tmp/frenet_self_loop.lock`):
   - **采集源在 550C 本机**: `127.0.0.1:8811/pose` (ros2 `/robot/tcp_pose` 真值, 约 20Hz, `age_s<2` 才算鲜活; 550C 的 enp2s0 192.168.23.70 就在 Orin 同一局域网)。转成 `frames: p=[x*1000 mm], q=[qw,qx,qy,qz]` (注意 8811 给的是 qx/qy/qz/qw 分字段, 必须重排; 现有 loader `_quat_to_R` 吃 w,x,y,z)。**不转 rpy**, 否则拼错约定。
   - **只取真运动段**: 按 >1s 断 / >60mm 跳分割, 首尾累计位移<3mm 裁掉, 段要求 ≥25 帧且路径 ≥80mm, 内部静止 >30 帧 (~1.5s) 删掉; 没运动段或新增样本 <`--min-new-samples` (默认 150) 就 `stopped_insufficient_data` 直接退出, **不训练不上线**。
   - **训练**: `FRENET_EXTRA_TRAJS` 冒号分隔自采集 json 追加到 `intact_frenet_data.TRAJS` (已支持 env); `VA_PHASE=0..4` 跑 5 折, 每折 stdout `[eval]` 行 JSON 取 intact_frenet/zero/mean/last_prev。
   - **门槛 & 不上线**: 5 折均值要 `轴向 < zero` 且 `轴向 < last_prev` 且 `旋转 ≤ last_prev×1.05` 才算 `candidate_ready`, 只写 `reports/intact_frenet_candidate.pt`; **训练前备份 `reports/intact_frenet.pt`、训练后无条件还原** (每折都会覆盖它, 不还原就是把没验证的权重顶在影子接口上), 最后一折另存 `intact_frenet_lastfold.pt` 供候选; 结果写 `reports/intact_frenet_self_eval.json` 与 `zmax_data/frenet_self/loop_log.jsonl`。
   - 验证格式: 合成 80 帧运动 json → `build_dataset([f])` 应得 `n_segs=1,n_samples=79`; 静止臂干跑 3~15s 应 `polls_bad=0, valid_segments=0, stopped_insufficient_data rc=0`。

## 非 NVIDIA 加速机同构: aibox M1000 (MUSA/aarch64) 跑 INTACT / Bishop-Frenet

- 机器: aibox (`10.163.149.90`), ARM Cortex-A78 12核/32GB/468GB, 摩尔线程 M1000 31.9GB (驱动 5.1.1), `/opt/m1000-mtc-toolkit`。实测 matmul **FP16/BF16≈10 TFLOPS、FP32≈2.4 TFLOPS** (约 4060 的 1/3~1/6, 但小数据 INTACT 瓶颈是样本不是算力)。
- 环境: **不要新建 venv** (aarch64 无离线 MUSA wheel 源)。`source /etc/profile.d/musa-sdk.sh` 后走 `/usr/local/miniforge3/envs/vllm/bin/python` (自带 torch + torch_musa; 校验 `torch.musa.is_available()==True` 且 `torch.ones(4,device='musa')` 可跑)。
- 装工程: 本机打 code + 数据 + libs 三包传过去解到 `~/zmax` (~414M): 代码树、`zmax_data/scene_train` (samples_meta.json/images/z_bank_224.pt 46M)、`zmax_data/rokae_sdk` 3 条真轨迹 json、`zmax_data/traj_phase`、`zmax_data/stable-wm-cache/checkpoints/intact_l4_current`、`external/INTACT-JEPA`、`tools/intact_inproc_libs` (hydra/lightning/loguru/omegaconf/packaging)。**不要传整个 6.7G rokae_sdk 或 .git**。
- 跨用户根目录: 把 `tools/train_scene_intact_vit_r.py` 的 `ROOT` 改成 `os.environ.get("ZMAX_ROOT") or "/home/ubuntu/zmax"`; aibox 上带 `ZMAX_ROOT=$HOME/zmax`。
- Bishop-Frenet 5 折: `source /etc/profile.d/musa-sdk.sh && cd ~/zmax && ZMAX_ROOT=$HOME/zmax DEVICE=musa EPOCHS=400 VA_PHASE=$f /usr/local/miniforge3/envs/vllm/bin/python -u tools/train_intact_frenet.py` (f=0..4)。实测 **141~149s/折** (550C XPU ~196-209s/折), 5 折约 13min; 日志 `~/zmax/reports/frenet_5fold_aibox.log`。
- 原生动作头 `train_scene_intact_vit_r.py` 在 aibox 报缺包 (如 `gymnasium`) 时用 `/usr/local/miniforge3/envs/vllm/bin/pip install -q gymnasium` 补单包, 不要整体重建 venv; `DEVICE=musa` 同法。
- 远端跑训练/量资源: `sshpass -e ssh` (SSHPASS 用用户给的 aibox 账号口令, 口令不入仓库/文档), 资源看 `uptime`、`free -g`、`df -h /`、MUSA 利用率/显存 (训练进程约 2 核 190% CPU、RSS ~7G、GPU 26%)。

## 相关
- `deploy/INTEL_XPU_SETUP.md` — 打通全过程记录
- `tools/dl_xpu_torch.sh` — 16 段并发下载
- `tools/mpl_stub.py` — matplotlib 桩
- `deploy/systemd/zmax-evolve-intel.service`
- `references/evolution-loop-design.md` — 变异表/采样器/算力阶梯/台账字段/演进环诊断表

---
name: vla-policy-local-inference
description: Use when 要判定/交付本地 GPU 上跑某个 VLA·策略模型(加载权重→真数据冒烟→给用户可断点调试入口)。
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [vla, policy, inference, gpu, vram, debug-entry]
    related_skills: [vscode-host-workspace-config, zmax-policy-training-eval]
---

# 本地跑 VLA/策略模型: 判定 → 冒烟 → 交付调试入口

## When to Use
- 用户问「你的 X 模型能在本机跑么」「之前不是跑过么」
- 要把训练产物(ckpt)在本机加载起来，并**交给他自己按 F5 跑**
- 要回答「显存够不够 / 多快 / 能不能实时」

## 铁律

1. **「包里没装上」≠「本机跑不了」。** `python -c "import X"` 报 ModuleNotFoundError 只说明不在 site-packages；
   这类工程常把上游库 vendored 在仓里(`src/<lib>/`)，靠 `PYTHONPATH=<repo>/src` 就能用。
   下结论前先跑一次带 PYTHONPATH 的 import，再报「缺环境」。
2. **「能跑」= 真加载 + 真数据前向一次**，不是 import 成功。交付里必须有一个非零/非退化输出。
3. **耗时必须分「刷新帧」和「队列帧」。** 带动作队列的策略(如 SmolVLA `n_action_steps`)
   `select_action` 大多时候只是从队列取(几 ms)，只有队列空那次才真跑视觉主干(数百 ms~1s)。
   只报中位数 = 把用户骗进实时预算的坑。首帧/刷新帧、队列帧、显存峰值三件一起报。
4. **显存口径看峰值不看分配值**：`torch.cuda.max_memory_allocated()` 才是压在 8G 卡上的真实数字；
   同卡还跑着别的推理时先 `nvidia-smi --query-compute-apps=pid,used_memory` 算剩余，别直接开跑。
5. **默认输入必须是同域真数据**，不用随机张量、不用别的域的图。否则用户第一次 F5 看到"动作全 0/检出 0"
   会判成模型坏了 —— 这是交付事故，不是小瑕疵。

## 步骤

### ① 定位代码与权重(不要凭记忆答题)
```bash
grep -rn "<模型名>" --include=*.py tools/ src/ | head     # 仓里到底怎么引用它的
ls src/<lib>/policies/                                     # vendored 库
find . -maxdepth 4 -type d -iname "*<模型名>*" | head     # 权重/数据集目录
ls -d outputs/train/*/checkpoints/*/pretrained_model 2>/dev/null | tail -5
```
判定三件: 代码在不在仓 / 权重在不在盘 / 训练同域数据在不在盘。

### ② 冒烟(一行命令，落真数字)
```bash
PYTHONPATH=$PWD/src HF_HOME=$PWD/zmax_data/hf ./<venv>/bin/python - <<'PY'
import torch,time
from <pkg>.<Model> import <Model>
p='<ckpt>/pretrained_model'
t0=time.time(); m=<Model>.from_pretrained(p); m.eval().to('cuda')
print('load %.1fs params=%.1fM vram=%.0fMB'%(time.time()-t0,sum(x.numel() for x in m.parameters())/1e6,torch.cuda.memory_allocated()/1e6))
# 真数据: 图像帧 + 状态向量 → 前向 → 打印动作
PY
```
输入形状从 `config.json` 读(`input_features` / `output_features`)，别猜；维度不符就先在 
`build_obs` 处打出来再改，不要盲目 pad。

### ③ 交给用户自己跑: 入口脚本 + launch 配置
- 写 `tools/<model>_debug_run.py`: argparse + 按职责切 5 段函数
  `build_policy / load_case / build_obs / run_infer / report`，每段一个可断点职责；
  参数给全(`--ckpt/--dataset/--episode/--frame/--device/--steps`) —— 换数据不用回来改 JSON。
- 调试配置**写进 `.code-workspace` 的 `launch` 段**(多根工作区口径, 详见 `vscode-host-workspace-config`)，
  带 `justMyCode:false` · `pythonArgs:["-X","frozen_modules=off"]` · `env.PYTHONPATH` · `env.HF_HOME`。
- 交付时给：配置名 + 每个断点的 `绝对路径:行号` + 默认可跑的真实数字。只回"已配好"不算交付。

### ④ 回答"能不能跑"的正确姿态
先给结论(能/不能)，再给三层证据: 代码位置 · 实测数字(参数量/显存/耗时) · 在役痕迹(状态 json / 日志)。
如果之前确实跑过，**把证据摆出来而不是重新论证**; 自己上一轮说错(如"没装")，直接认并纠正。

## 坑
- `transformers` 的 `torch_dtype` 已弃用、`pad_token_id` 越界之类的告警不影响加载，不要在汇报里当风险。
- **服务化加载在无外网环境会卡几分钟**: 先确认 `HF_HOME` 缓存里已有模型快照（如 `models--*/snapshots/*`）；否则 `huggingface_hub` 对每个配置/模板文件发 HEAD，日志刷 `Network is unreachable ... Retrying in 8s`（重试 5 次），端口 `/health` 可能 200 但 `/status` 长时间 `loading:true`、`load_s:null`。给加载模型的 systemd unit 加 drop-in：`Environment=HF_HUB_OFFLINE=1` + `Environment=TRANSFORMERS_OFFLINE=1`，`daemon-reload && restart`。判据只看 `/status` 的 `loaded`/`load_s`（本地缓存实测从卡几分钟降到 ~10s），不要把端口 200 当加载完成。
- 同一台机器上"之前跑过"的痕迹可能在 `zmax_data/reports/*.log`：`grep num_total_params` `grep mem_gb` 就能拿到
  当时的参数量/步速/显存，是回答"跑过么"最快的一手证据。
- 本仓 SmolVLA(L3, ±LeWM) 的具体路径/实测数字/服务化页面入口: `references/smolvla-lew-zmax.md`。

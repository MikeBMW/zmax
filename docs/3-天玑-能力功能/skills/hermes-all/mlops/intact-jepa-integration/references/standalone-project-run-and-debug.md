# 独立工程: 无数据集自证 + VSCode 单步

适用: 用户问「INTACT 原始工程现在能运行么」/「在 VSCode 里打开它 / 加个调试配置」。

## 1. 三条链别混

| 链 | 解释器 | 需要数据集 | 用途 |
|---|---|---|---|
| 官方 eval(`scripts/eval_official.sh`) | `<工程>/.venv`(py3.10, torch2.6) | 是, `datasets/ogbench/<task>_single_expert.h5` | 复现论文指标 |
| 单步前向(`debug_single_step.py`) | 同上 | **否**(合成观测) | 判“工程能不能跑”、下断点 |
| 仓库内 inproc(`lerobot.policies.intact.service`) | `gui-venv311`(py3.11) + `PYTHONPATH=tools/intact_inproc_libs:src` | 否 | 引擎/控制台/画布节点 |

`gui-venv311` 是**软链**(→ `external/lerobot-smolvla-lew/gui-venv311`, py3.11.15 / torch 2.7.1+cu128, **无 pip**);
而 `readlink -f /proc/<引擎pid>/exe` 实测到的是 `venvs/lerobot-venv` 的 py3.12 ⇒ 判「这个进程到底用哪个解释器」
只认 `/proc/<pid>/exe`, 不按目录名/启动命令猜。

官方数据集本机曾为腾磁盘主动释放(101.9GB), 目录在但空 ⇒ eval 报 FileNotFoundError 属缺数据, 不是安装坏。
`datasets/zmax_datasets.json` 里记过它的 size_gb/keys, 可直接引用证明“曾经有”。

## 2. 无数据集自证(秒级)

```bash
cd /home/ubuntu/zmax/external/INTACT-JEPA
STABLEWM_HOME=/home/ubuntu/stable-wm-cache MUJOCO_GL=egl PYOPENGL_PLATFORM=egl \
  .venv/bin/python debug_single_step.py --task pusht --horizon 5 --steps 3
```
判据: 每步 `chunk(5,10)` 且 nonzero=50(pusht); `--task cube` 为 `chunk(5,25)` nonzero=125;
末尾出现 `[debug] 完成 — 每步都是真实前向`。

## 3. VSCode 调试配置(放工程自己的 .vscode/launch.json)

```json
{"name":"INTACT · 单步前向 (pusht · 不用数据集)","type":"debugpy","request":"launch",
 "program":"<工程>/debug_single_step.py","args":["--task","pusht","--horizon","5","--steps","3"],
 "cwd":"<工程>","python":"<工程>/.venv/bin/python",
 "env":{"STABLEWM_HOME":"/home/ubuntu/stable-wm-cache","MUJOCO_GL":"egl","PYOPENGL_PLATFORM":"egl","PYTHONUNBUFFERED":"1"},
 "console":"integratedTerminal","justMyCode":false,"stopOnEntry":false}
```
- 先装 debugpy: `uv pip install --python <工程>/.venv/bin/python debugpy`(该 venv 无 pip)。
- 断点行(实测): jepa.py 643/55/71, module.py 326/738。
- `debug_single_step.py` 自己会 chdir + 插 sys.path 到 paper_runtime, 所以断在 paper_runtime 能命中;
  但别在 sys.modules 里预先 import 根目录那份 `jepa`, 否则 hydra 解析到旧类。
- `paper_runtime/jepa.py` 有 5 处 `pass  # [ZMAX-BRK 已关闭 …]` 落在函数体首行, 是
  `tools/intact_add_breaks.py` 的插入/还原**锚点, 不要删**。F11 进函数先停在 pass 上, 再按一次 F10 才到真代码;
  用户会把它描述成「只跳到函数名字 / 没进去」。
- 那个工具被问到时怎么答: 它不是常驻程序, 只有人手动跑 `python3 tools/intact_add_breaks.py add|revert|status`
  才改文件; `add` 在每个目标函数首行插 `import debugpy as _zdbg; _zdbg.breakpoint()  # ZMAX-BRK`(先备份 `.bak_zbrk`,
  已有 MARK 就跳过), `revert` 按 MARK 删行还原。作用是**不靠 VSCode UI 断点**也能在脚本/后台进程里停。
  锚点存在的理由: MARK 让工具能去重、能只删自己插的行。
- 装饰器壳别当跑偏: `@torch.inference_mode()` 在类定义时就把 `get_action` 换成包装器, 调用时先执行
  `torch/utils/_contextlib.py::context_decorator` 里的 `with ctx_factory(): return func(*args, **kwargs)`
  (ctx_factory = clone 出的上下文, 进函数体前切 inference 模式、退出恢复) ⇒ F11 第一站是这里, 不是业务代码。
  同理 `@contextmanager` 装饰的生成器会先进 `_wrap_generator`。
- F11 落进 `.venv/.../site-packages` 是正确行为(`load_pretrained` 就定义在那里, `justMyCode:false` 才允许进);
  想只在工程代码里走就设 `justMyCode:true` —— 工程目录与 paper_runtime 仍算用户代码, 照样能停。

## 4. 自验 DAP(断点真能停)

`scripts/dap_breakpoint_check.py` —— 起 `python -m debugpy --listen <port> --wait-for-client <脚本>`, 最小 DAP 客户端
`initialize → attach{arguments:{}} → setBreakpoints → configurationDone` 等 `stopped`, 再 `stackTrace/scopes/variables` 打 Locals。
硬点: attach 的 `arguments` 不能省(省了回 `missing 1 required positional argument`); 事件与响应要分开收。
实用断点: `jepa.py:667`(`batch_size = info["pixels"].size(0)`), Locals 里应有 device=cuda/horizon=5/info/self。

## 5. `load_pretrained` 这一行在干什么, 以及 `instantiate` 为什么慢

`swm.wm.utils.load_pretrained(name)`(源码 `.venv/.../stable_worldmodel/wm/utils.py:47`)就四步:
1. `cache_dir = $STABLEWM_HOME/checkpoints` 拼上 name → `_resolve()`: `.pt` 文件 → 用它, 同目录取 config;
   目录且含 `*.pt` → `_resolve_folder()`(**多个 .pt 抛 Ambiguous**); 其余含 `/` 当 HF repo 拉
2. `_load_config()` 读同目录 `config.json` —— 顶层本身就是模型配置, 不是训练配置
3. `hydra.utils.instantiate(config)` 按 `_target_` 字符串反射建类
4. `torch.load(pt, map_location='cpu')` → `load_state_dict`(默认 strict) → 返回(**仍在 CPU**, eval/to(device) 是调用方的事)

本机 ckpt 的实测构成(`recovery_delta_full_pusht_s3072`): `jepa.JEPA` + encoder `vit_hf`(ViT-tiny, 5.50M)
+ `ARPredictor`(num_frames=3, depth6/heads16, 10.79M) + `Embedder`(input_dim=10, 0.16M) + `InverseTransitionActor`(3.11M),
合计 21.14M 参数。计时(同进程, 子模块先逐个实例化再整体):
| 项 | 冷 | 热 |
|---|---|---|
| encoder(`vit_hf`) | **4.26s** | — |
| 其余子模块 | ≤0.05s | — |
| 整体 instantiate | 4.4s | **0.13s** |
| torch.load / load_state_dict | 0.05s / 0.01s | — |

机制: 那 4 秒是**第一次拉起 transformers 的 ViT 栈**(配置类 + 动态模块 import), 不是参数初始化(模型只有 21M)。
所以「这步为什么这么久」答: 一次性 import 成本, 每次 F5 重启都要重付; 热态重建只要 0.13s。
调试器里体感更久是另一层: pydevd 的 step-over 对 Python 行逐行回调, 会把这段放大数倍 —— 判性能只用非调试态实测。
补充: 有人会追问「predictor 10.79M 比 encoder 5.5M 大, 为什么它不慢」—— 参数多少 ≠ 构建时间。
predictor 是纯 torch nn.Linear/Embedding, 构造+初始化 <0.1s; encoder 慢在它第一个把
`stable_pretraining.backbone.utils`(顶层 import transformers/timm/JAX 探测, 单这一行 2.6s)+ `transformers`
的 lazy 子模块(1.3s)拉起来。

## 6. `get_action` 逐段解剖 (回答「现在到 xxx 了, 在干啥」)

用户单步时会一行一行问。按「一句人话 → 形状 → 谁消费 → 下一个断点/按键」答, 不要复述代码。
pusht 口径的形状: B=1, T=3(历史帧), action_dim=10(5 步块×2), horizon=5。

| 位置 | 在干什么 | 可看的量 |
|---|---|---|
| jepa.py:655-683 前置 | 取 device/dtype; info 里的 tensor 搬设备; 定 batch_size/seq_len; 动作维三级来源 `prefix_actions → info["action"] → get_action_dim()`(后者取 inverse_actor.action_dim, 日志「动作维对齐 4→10」就这) | `device=cuda:0`, `horizon`, `info["pixels"].shape=[1,3,3,224,224]` |
| 零回退闸 684-692 | `actor_warmstart=False` 或 `inverse_actor is None` → 直接 `return zeros(B,horizon,D)`。**诚实退化, 不是 bug**; direct 模式必须先 `set_actor_warmstart(True)` | 是否提前 return |
| `_coerce_action_history` 397-429 | None→造零历史(reset 语义); (B,D)→(B,1,D); NaN→0; D 能整除 action_dim 就 repeat 铺开, 否则报错不静默截断 | `act_hist.shape` 期望[1,3,10] |
| `encode` 46-64 | pixels flatten 成 (B*T) → ViT → CLS token(192) → projector → 还原 [B,T,192] 存 `emb`; action 过 `action_encoder` 得 `act_emb` | `init["emb"].shape`, `act_emb` |
| goal 699-706 | 复制 tensor 子集; `goal["pixels"]=goal["goal"]`(encode 只认 pixels); `goal_*` 去前缀; pop action(目标帧没有上一动作); encode → `goal_emb=emb[:,-1]` | `goal_emb.shape=[1,192]`, `(goal_emb-emb[:,-1]).norm()` 就是意图距离 |
| 循环 809-874 | 共 horizon 次(不是"又进"): `z=emb[:,-1]`; progress/fraction 是 query 模式插值比例; `z_next_star=inverse_condition_target(z,goal_emb,horizon-t,...)`; `prev_act_emb=action_encoder(act_hist[:,-1:])[:, -1]`(上一步动作嵌入, actor 特征最后一槽[z,z_next,relation,z*z_next,prev_act_emb]); `inverse_mean(...)` → 一个动作 | `t`, `emb.shape[1]`(每轮+1) |
| `rollout_one_step` 323-339 | 世界模型推一步: 用 `act_ctx[:, -1]=action` **覆盖**最后一槽 → ACT 编码 → `self.predict(...)` → pred_emb 接到 emb 末尾、动作滚入 act_hist。`bypass_predictor=1` 时跳过, 直接用 z_next_star 顶替 | `mean` 是否 finite, `pred_emb` 是否 finite(**z_pred 全 NaN 的入口**) |
| 收尾 | `torch.stack(actions, dim=1)` → [B,horizon,D] | chunk 形状 |

外层 `debug_single_step.py` 的 `for s in range(steps)` 是三个时刻, 每轮: 造 (s,s+1,s+2) 三帧合成观测 → 一次完整前向 →
`action = concat([action[:,1:], chunk[:1]], axis=1)` 滚一格。所以 3×5=15 次 actor 调用, 第 2 轮输入帧已变, chunk 数值会变。

容易被当成故障的正常现象, 一句话给结论:
- 「F11 只跳到函数名字」= 模块级执行时 `def` 只创建函数对象, 不跑函数体; 要进函数得在调用行 F11 或体内打断点。
- 「`_python_exit` / `_global_shutdown` 是啥」= 标准库 `concurrent/futures/thread.py:23` 的 atexit 钩子,
  `threading._register_atexit(_python_exit)`: 给每个 ThreadPoolExecutor 的 worker 塞 None 唤醒再 join。
  脚本已跑完、进程在收尾; 按 F5 结束, 别 F10 逐行走。
- 「`load_pretrained` 为什么进 stable_worldmodel」= 函数就定义在 site-packages(`wm/utils.py:47`), `justMyCode:false` 允许进。

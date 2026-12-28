---
name: intact-jepa-integration
description: Use when 跑 INTACT-JEPA 官方权重/评测, 或接画布 INTACT 节点/数据源时报错.
---

# INTACT-JEPA 官方评测与画布节点集成

本机路径: `/home/ubuntu/zmax/external/INTACT-JEPA` (独立 `.venv` py3.10 + torch2.6+cu124, **与 gui-venv311 隔离**;
11G; remote 是 ghproxy 镜像的 `zju3dv/INTACT-JEPA`, 上游 release 提交 `235b6a3` 2026-08-06,
上面叠了 2 条我们自己的提交: `799a9bc` v6 记忆条件(skill_dim) + `20a7791` skill 通道 0x0 死锁修复 — 这 2 条**未推上游**)。
路径以桥为准: `src/lerobot/policies/intact/runtime/model_adapter.py` 的 `DEFAULT_REPO`(= `$INTACT_REPO`,
默认 `<repo>/external/INTACT-JEPA`), **不要拿 `~/zmax/.venv` 判断能不能跑** —— 那是空壳目录(连 pip 都没有),
查它会得出"INTACT venv 坏了、模型跑不了"的错误结论。自证一条:
```bash
cd /home/ubuntu/zmax/external/INTACT-JEPA && .venv/bin/python -c "import stable_worldmodel, torch; print(torch.__version__, torch.cuda.is_available())"
```
官方能力: 零搜索 direct 控制器 (免 CEM, 每步 ~0.13ms, 5 次前向), 4 域 pusht/reacher/cube/tworoom。

**判"这个工程现在能不能跑"的两级自证 (无数据集也能跑)**:
- 模型链路: `STABLEWM_HOME=/home/ubuntu/stable-wm-cache .venv/bin/python debug_single_step.py --task pusht --steps 3`
  —— 合成观测 + 真实前向, 出 chunk (5,10) 且全非零即通; cube 权重应为 chunk (5,25)。全程不碰数据集。
- 官方 eval 要 `$STABLEWM_HOME/datasets/ogbench/<task>_single_expert.h5`(cube 101.9GB)。本机为腾磁盘
  **主动释放过**它(`datasets/ogbench/` 目录在但为空) ⇒ `FileNotFoundError: cube_single_expert.h5` 是**缺数据**,
  不是工程坏了。别把这两件事混成"INTACT 跑不起来"; 补回数据才能跑标准评测。

安装与"装对了没有"的判据 (官方 install.sh 实际装什么 / preflight_check.py 的合格签名 / Windows 三处口径差异)
见 `references/install-and-verify.md`。两条底线:
- 验证器是 `scripts/preflight_check.py`；别人贴来的安装步骤先 `ls scripts/` 核名字存在（`verify_install.py`、
  `fleet_env.sh` 在本仓库并不存在），别顺着"这是官方的吧"确认。
- preflight 的 `FINAL: FAIL` 里允许两条：`code integrity`(我们的 fork 改过 jepa/module/train/intact.yaml) 与
  `dataset/*`(未放数据)；`python`/`dependencies`/`CUDA` 三行红才是真没装对。

## 0. ⚠️ INTACT_POLICY 指针目录必须"恰好一个 .pt" (2026-09-23 实证, 症状=trained=False 零动作)

新训产物目录常有多个权重 (weights_epoch_1.pt + weights_merged.pt)，直接拿它当 `INTACT_POLICY` →
官方加载器 `swm.wm.utils.load_pretrained(dir)` 抛
`ValueError: Ambiguous checkpoint: multiple .pt files in <dir>. Specify the file directly.`
→ worker 标 `trained=False` + `action_dim=4`(默认) → **get_action 返回零动作** (诚实标注, 不假动作)。

`load_pretrained` 的解析顺序先记住, 排错时能省一轮: `.pt` 文件(取同目录 `config.json`) → 目录(**必须恰好一个** `.pt`)
→ HuggingFace repo id; 所有本地路径相对 `$STABLEWM_HOME/checkpoints` 解析 ⇒ 相对名、多个 `.pt`、config 不在同目录
都会在解析阶段就错, 还没到 instantiate。`instantiate(config)` 之后才是 `torch.load(map_location='cpu')` + 严格 `load_state_dict`
(形状差一维就 missing/unexpected keys)。

判"假 A/B"的最快特征: 引擎日志只有 `trained=False`, 各臂 done/steps/最小距**逐位相同**, action_dim=4 而非 8
(2026-09-23 L4 LoRA A/B 就踩了, 一度误判"新权重没提升", 实为"新权重根本没加载")。

**正确做法 (与在役 `intact_l4_current` 同构的稳定指针目录)**:
```bash
SWM=/home/ubuntu/stable-wm-cache/checkpoints
PTR=$SWM/intact_l4_<tag>
mkdir -p $PTR && cp $SWM/<训练产物目录>/config.json $PTR/config.json
ln -sfn $SWM/<训练产物目录>/weights_epoch_1.pt $PTR/weights.pt   # 目录里只留这一个 .pt 软链
ls -l $PTR    # 期望: config.json + weights.pt -> …weights_epoch_N.pt
```
自证 (秒级, 不跑整链): 用 `tools/intact_worker.py`（见下方命令）写 `{"cmd":"hello"}` 到 stdin,
期望 `{"trained": true, "dims": {"action_dim": 8, …}}`; 回 false 时**只信 reason** 字段
(Ambiguous / 权重不可达 / runtime 选错 paper↔root)。A/B 两方都必须先过这一关, 否则对比无效。

## 1. 跑官方 eval (推荐路径, 别自己拼 policy)
```bash
cd /home/ubuntu/zmax/external/INTACT-JEPA
export PYTHONPATH=<要注入的patch目录> \
       PATH="/home/ubuntu/zmax/external/INTACT-JEPA/.venv/bin:/home/ubuntu/.hermes/bin:$PATH" \
       STABLEWM_HOME=/home/ubuntu/stable-wm-cache \
       LOCAL_DATASET_DIR=/home/ubuntu/stable-wm-cache \
       MUJOCO_GL=egl PYOPENGL_PLATFORM=egl INTACT_SKIP_PREFLIGHT=1
bash scripts/eval_official.sh direct <task> <权重目录绝对路径> <seed> <num_eval>
```
- **必须绝对路径且传目录**(相对路径会被拼到 `$STABLEWM_HOME/checkpoints/` 下 → cannot resolve)
- **PATH 必须 `.venv/bin` 优先**, 否则预检选到 hermes venv → `No module named torch/h5py/pytest`
- 自拼 `WorldModelPolicy` 会炸 `'JEPA' object has no attribute 'configure'` → solver 必须是官方 `DirectSolver`
- 实测: pusht 70% (14/20, 官方报 80.22%) · **cube 100% (5/5)** · reacher 需 reacher.h5 (完整 98.9GB)

## 2. checkpoint 缺 config.json → 从形状反推
官方 tar 只含 `.pt`。`load_pretrained` 会 `instantiate(config)` ⇒ **config.json 顶层必须是模型配置**(`_target_=jepa.JEPA`), 不是整个训练配置。
用 hydra compose 从 `config/train/intact_goal.yaml` 生成, 然后按 state_dict 形状改:
| 字段 | 取值 | 依据 |
|---|---|---|
| action_encoder.input_dim | 10 (pusht/reacher) / **25 (cube)** | `patch_embed.weight` 形状 |
| intent_actor.action_dim | 同上 | `intent_actor.net.11.weight` 输出 = 2×dim |
| feature_layout | **three_slot** (576=3×192, 旧 grammar) / **five_slot** (960=5×192, pusht 这份 ckpt) | `intent_actor.net.0` / `inverse_actor.net.0` 输入维 |
| action_emb_dim | 0 | 同上 |
动作总是 "5 步块 × DOF" 拼成 10 或 25 —— 不是 env 的动作维度。

## 3. 官方数据格式与读法 (踩过 6 个真 bug)
```python
import h5py, hdf5plugin      # ← 不 import 会 OSError: can't open directory /usr/local/lib/plugin
f = h5py.File(p, "r")
keys = list(f.keys())        # 用 list();  `k in f.keys()` / `k in grp` 判断会失效或返回数组
# ① 扁平存储(官方大文件, cube 201万帧): 用 ep_offset/ep_len 切片
if {"ep_offset","ep_len"} <= set(keys):
    off, ln = int(f["ep_offset"][e]), int(f["ep_len"][e])
    arr = np.asarray(f["pixels"][off:off+ln])       # [T,H,W,C]
# ② per-episode Group: g = f["observations"];  arr = np.asarray(g[str(ep)])
# ③ 单块 Dataset: arr = np.asarray(grp[ep])
# 取图像键: 必须**先 pixel** 再 obs — `"observation"` 是 28 维状态, 选错会当图像喂 ViT 炸
```
常见坑: `Dataset has no attribute 'keys'`(要先 `hasattr(grp,"keys")`) / `AxisError axis 1`(señal 形状) /
`expected 4, got 1`(维度没对上 → 键选错)。

## 4. 录视频 / 直跑 env (不依赖数据集)
用官方 `swm.World`, 别裸 `gym.make` (裸 env 的 obs 是 state 向量, 无像素):
```python
import stable_worldmodel as swm   # 必须在 gym.make 前 import 才会注册 swm/* env
world = swm.World("swm/OGBCube-v0", num_envs=1, image_shape=(224,224))
_, obs = world.envs.reset(seed=42)      # ★ reset 返回 (None, info) — 观测在 info 里
# to_t: 只转数值字段(dtype.kind in "fiub"), 字符串字段(id)会报错
# pixels 需 NHWC→NCHW permute; attention 前把 action 历史里的 NaN 清零
# action = model.get_action(info_dict, horizon=8) → chunk (8, action_dim), 取 chunk[:,0,:2] 喂 env
```
- OGBCube 用 **osmesa** (`MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa`), EGL 会 GLContext NoneType
- 合成视频: 存 PNG 序列后 `ffmpeg -framerate 8 -i f%04d.png -c:v libx264 -pix_fmt yuv420p`(imageio 缺编码器)
- patch 录帧时**输出必须走 stderr** — 写 stdout 会被 glfw 的 `eval()` 解析 → SyntaxError

## 5. 画布节点 (L4)
- 实现: `src/lerobot/manifold/intact_node/` (node/model_adapter/data_source/robot_io/action_adapter/contracts/selftest), 注册在 `tools/gui/node_logic.py` 的 `_reg("intact", ...)`; 旁边有 SW 链节点 `sw_ds→sw_intact→sw_world→sw_video`
- 跨 venv: worker 子进程桥 (GUI py3.11 ↔ INTACT py3.10); 白名单透传字段时**别把 z_pred 丢掉**(曾导出了没人收到)
- 数据源: `set_data_source("official", task="cube")` → `$LOCAL_DATASET_DIR/datasets/<file>.h5`; 或 `l4_episode`
- 诚实机制: `trained=False` + reason 时**拒绝返回零动作**(stub 被 selftest 拒)
- **节点代码在哪**: 画布 `intact`/`ss_yolo`/`ss_vlm` 这些节点的实现函数体**不在** `middleware/nodes/impl/`,
  而在 `src/lerobot/policies/{intact,yolo_3d,smolvla_lew}/` 与 `tools/intact_sw_optical_bridge.py`。
  要给模型代码下断点/单步, 必须按路径单独插桩(见技能 debugger-line-stepping-ui-sync 的 `scripts/ss_inject_paths.py`),
  只按 NODE_LOGIC 注册表插桩等于一行都不覆盖(实测 policies/ 0 行, 用户会直接问"一个模型都没看到")
- 自检: `PYTHONPATH=src python -m lerobot.manifold.intact_node.selftest`
- 实测: chunk (8,10) · `candidate_sequences=0`(零搜索) · intent_norm≈0.48 · latency ~0.8s 首步

### 「我的状态空间工程是怎么加载的 intact?」—— 照这条链答, 每段给 路径:行号

```
画布 VEH.5.432「🎯 INTACT (L4)」   → node_intact()      src/lerobot/engineering/nodes/library.py:930
画布 VEH.5.436「意图解码器(L4→L3)」→ node_intact_dec()  同文件:952
  └─ _intact_service()  同文件:873        # importlib 取单例, 只有第一次真建
       └─ IntactIntentService.run_once(stage, decode, skill_ctx, write_evidence)
            └─ IntactRuntime.start()      src/lerobot/policies/intact/runtime/model_adapter.py:74
                 └─ tools/intact_inproc.get_runtime(root, ckpt, task, device)
                      └─ Runtime.load()   (tools/intact_worker.py 的类, importlib 执行, 见 §8)
                           └─ external/INTACT-JEPA (paper_runtime + 权重)
L4 直驱(真执行): tools/gui/simulink_module.py:17004
  IntactRuntime(task="pusht", device="cpu") + IntactNode(horizon=8) + set_goal(...)
  + install_direct_act(sim, nd, a_mean, a_std, infer_every=1) + sim.attach_intact(nd, None)
```

七条必须答全 (漏一条他会继续追问):
1. **节点实现在 `engineering/nodes/library.py`**, 不在 `tools/gui/node_logic.py` 里 —— 后者只有注册表;
   答"在 node_logic 里注册的"就完事 = 没给出能打断点的位置。
2. **单例**: `_INTACT_SVC` 跨多次双击复用同一 runtime ⇒ 首拍 ~10s、热态 32ms/次, 这个差异要用它解释。
3. **桥现在只有 inproc 一条**(子进程 worker 已删, §8) —— 别再把 hello/act/reset/bye 协议讲成现役。
4. **依赖怎么进来**: `tools/intact_inproc_libs`(≈264M, PYTHONPATH 注入, 不动 gui-venv311) + lancedb 打桩 +
   先清 `jepa`/`module` 影子模块(按 config.json 的 `intent_actor`/`inverse_actor` 判该用 root 还是 paper_runtime)。
5. **权重**: `INTACT_POLICY`(本地 ckpt) 优先, 否则 HF `INTACT-JEPA/INTACT` rev `paper-e5-goal-v1`;
   本机已缓存 `zmax_data/hf_cache/hub/models--INTACT-JEPA--INTACT`。
6. **输出只有两条**: `u_ff`(4D, act×K_ACT) 与 L3 条件(需 `models/intact_l3_map.json`, 未标定就拒绝并计数, 不写死映射)。
7. **为什么不在本仓重写**: 依赖 ABI 不兼容(官方 3.10 vs 引擎 3.11) + 论文权重必须过 `paper_runtime` 校验 + 双实现必漂移 ⇒
   `external/INTACT-JEPA` 一字不改, 只经桥调。

自查一条(把结论落到代码上): `grep -n "run_once\|_intact_service(" src/lerobot/engineering/nodes/library.py`
(实测命中 873/934/936) 与 `grep -n "IntactRuntime(\|attach_intact" tools/gui/simulink_module.py`(实测 17004/17021)。

## 6. 与 L2/L3 对齐 (接哪、别接哪)
- L4 chunk (8~10 步) ↔ L3/引擎单步动作: 语义同族(连续动作), 但 **chunk 幅度 0.118 > 引擎单步限幅 0.02** ⇒ 需**重采样/缩放**(action_block=5 → chunk 展开到 ~40 控制帧)
- 坐标系: env 动作系 ⇄ 端口任务坐标系 用 `src/lerobot/manifold/flight.py` (`Flight.to_port/to_world`, 往返误差 0)
- L2 是**技能 Token 序列**(离散), 与 L4 连续动作不同维 ⇒ L2 定"做什么"、L4 定"怎么做", 靠编排器桥接, 不是替代
- 纤维丛层(`fiber_bundle.py`, SS_L4_FIBER=1): 只往 DiT 加 214 维条件 token; **direct 模式动作来自 intent_actor, DiT 不是动作来源 ⇒ 实测 A/B 无提升(48 rollout 全 75%)**, 默认关

## 7. 潜表示接口 (z_t/z_pred): 当"编码模型"用、以及 z_pred 为什么会是 NaN
仓库内有**两条**访问路径, 别混:
- 独立工程: `/home/ubuntu/zmax/external/INTACT-JEPA` 自己的 `.venv` (上面 1~4 节的官方 eval 路径)
- **仓库内运行时** (引擎/控制台用): `zmax_data/stable-wm-cache/checkpoints/intact_l4_current/{config.json, weights.pt→…weights_epoch_N.pt}`
  入口 `from lerobot.policies.intact.service import get_service` (内部 `IntactNode`) —— 在 `gui-venv311` 里可直接跑,
  **不需要** INTACT-JEPA 那个 `.venv` 当解释器(权重加载/推理都能在 py3.11 进程内完成, 见第 8 节)。
  但「不用那个 venv 的 python」≠「什么都不用装」: gui-venv311 里缺 hydra/omegaconf/stable_pretraining/
  stable_worldmodel, 直接 import 会 ModuleNotFoundError —— 依赖处理见第 8 节, 别据第 7 节这句话跳过那一步。

一次真推理后 `svc.node.runtime.last_latent` 给出 5 个潜表示 (各 `(1,192)`, config: `jepa.JEPA` · ViT-tiny(224², patch14)
· `ARPredictor(num_frames=3, 192→192)` · `intent_mode=goal_displacement`):
| 键 | 含义 | 实测 |
|---|---|---|
| `z_t` | encoder(帧) 当前潜表示 | 有限 |
| `z_goal` | 目标帧潜表示 | 有限 |
| `delta` | `z_goal − z_t` (意图位移) | 有限 |
| `z_pred` / `z_pred_last` | **predictor 预测的下一步潜表示** | 🔴 **实测全 NaN** |

🔴 **z_pred 全 NaN 的根因在上游动作块, 不在编码器**: 同轮日志有 `⚠️ INTACT chunk 空或含 NaN/Inf`;
连跑第二次直接抛 `Action history contains non-finite values; initialize missing history as raw zero
before action normalization` ⇒ **predictor 没有有效动作可前推** (且 NaN 会污染动作历史, 后续步全坏)。
**纪律: 绝不用有限的 `z_t` 冒充 `z_pred`** (那是把"拟合"说成"预测"); 要拿到有限 z_pred, 走原生口径
(真实 `env.render()` 帧 + `num_frames=3` 历史 + 有效 action 经 `env.step`), 或先查动作头为何出 NaN。

### predictor 在哪、谁调它、direct 路径用不用
- 网络类: `external/INTACT-JEPA/module.py::ARPredictor`(Autoregressive action-conditioned latent predictor, LeWM);
  冻结运行时用同码副本 `external/INTACT-JEPA/paper_runtime/module.py`(由 `RUNTIME_SHA256SUMS` 校验)。
- 挂载/调用: `jepa.py` 里 `self.predictor = predictor`, 前向处 `prediction = self.predictor(embedding, action_embedding)`;
  `history_size` 取自 `model.predictor.pos_embedding.size(1)`(不是配置里写的数)。
- 谁装它: `tools/intact_worker.py` `import stable_worldmodel as swm` 从 hf `INTACT-JEPA/INTACT`(rev `paper-e5-goal-v1`)整套加载,
  权重落 `STABLEWM_HOME`(本机 `zmax_data/stable-wm-cache`); 我们的桥是 `src/lerobot/policies/intact/runtime/model_adapter.py` 起子进程。
- 🔴 **`policy=direct`(零搜索)路径不调用 predictor**: 只有传 `prefix_actions` 时才用它推潜表示。
  所以在役 direct 策略里“predictor 已加载”≠“predictor 在算”; 讲 `z_pred` 时必须说清是哪条分支, 别把占位当产出。
- 别和自研的「流形专家预测器」搞混: 那是 `src/lerobot/manifold/predictor_layer.py`(`LatentPredictor`/`WorldModelPredictor`/`ManifoldReadout`, 权重 `models/l4_mani_predictor_*.pt`), 与 ARPredictor 不是同一套。

🔴 **该 ckpt `skill_dim>0` ⇒ 不传 `skill_ctx` 会被模型侧硬闸拒绝** (不是降级):
`ValueError: checkpoint was trained with a skill channel (skill_dim>0) but info['skill_ctx'] was not provided`
→ `runtime/node.py` 拒绝返回零动作。构造口径: `build_skill_ctx(process, x_hand, stage, grip)`,
其中 `process = MemoryLayerBridge.from_real_data(root=…, seed=104, use_engine_geom=True).process` (实测输出 24 维)。

把潜表示接成**引擎编码模型** (流形引擎的潜坐标来源) 时: 用已过闸的标定 `models/intact_fiber_map.json`
(`ready=true`, n=582) 而不是自己切维度 —— `z7_morph` z_pred(192)→z7_geo(7) r²_loso=0.607 ·
`geom_contact` z7(7)→接触丛(6) r²_loso=0.586 · `l3_contact` z_pred(192)→接触丛(6) r²_loso=0.471 ·
闸值 `r2_gate=0.3 / null_gate=0.1`。引擎侧接口 `ManifoldEngine(latent_provider=<callable→z>)`
(/`set_latent_provider`): provider=None 时逐位回到内建 PCA(零回归), 维度不符必须报错不静默截断,
`project()/step()` 返回值带 `z_source` 供核对。单步耗时实测 0.5~0.8s (policy=direct 零搜索), GPU 需 ≥~1GB 空闲。

## 8. 进程内运行 (不启 worker, 单线程工程里逐行看模型代码)

用户会直接要求「INTACT 也放进状态空间工程里, 为什么要单独 worker? 要整合」。可行且已验证:
`gui-venv311`(py3.11, torch 2.7) 进程内加载官方 `paper_runtime` 模型, `act()` 同进程执行,
进程表里**没有** `intact_worker.py` 子进程。实测: 加载 8s · `trained=True dims={action_dim:25,history_size:3,img_size:224}` ·
`node_intact` 14.3s 出 chunk (8,25)。另一次独立实测(gui-venv311 + 进程内 service): `ensure_ready` 8.1s ·
一次 `run_once` 1.21s · `u_ff` 4 维 · 意图通道报 `intent_norm≈0 退化 → w=0`, 只下发 u_ff 先验(与第 7 节 z_pred 同一类)。

三道坎, 缺一条就报 InstantiationException / ModuleNotFoundError(症状很像"模型坏了", 其实是解析到了错的模块):

1. **依赖搬进独立目录, 不改引擎 venv**。`pip install --no-deps --target tools/intact_inproc_libs hydra-core
   omegaconf stable_pretraining stable_worldmodel`, 再按 import 报错逐个从 INTACT venv 的 site-packages
   `cp -r` 补齐传递依赖(实测还缺 antlr4/loguru/rich/tqdm/lancedb-pydantic 链/overrides/deprecation/
   torchmetrics/lightning_utilities/timm/requests_cache/url_normalize/cattrs)。写成循环脚本最省事:
   反复 import → 抓 `ModuleNotFoundError` 的模块名 → 先从 INTACT venv 拷同名包, 没有才 pip `--no-deps` → 重试,
   十几次内收敛。
2. **lancedb 打桩**。它只被 `stable_worldmodel.data.formats.lance` 用, 推理路径用不到, 但它会拖进
   pydantic/requests_cache 一整条重链。用 `sys.meta_path` 插一个 finder, 对 `lancedb` 及其子模块返回
   `is_package=True` 的桩模块。**不要用 `ModuleType.__getattr__` 返回任意对象那种土办法** —— 它会让
   `inspect` 拿到函数当 `__file__` 用, 报 `AttributeError: 'function' object has no attribute 'endswith'`。
3. **jepa / module 影子模块必须先清再显式导入 —— 但"该用哪份"按权重家族定, 不是"新版覆盖旧版"**:
   | 运行时 | 位置 | 认的权重 | 类差异 |
   |---|---|---|---|
   | paper | `paper_runtime/` | 论文 `recovery_delta_full_<task>_s<seed>` | `JEPA.__init__` 只有 `inverse_actor`; **没有 `intent_actor`/`IntentActionActor`** |
   | root | `external/INTACT-JEPA/jepa.py`+`module.py` | 我们微调的 v6 权重 | 有 `intent_actor/intent_mode` + `module.IntentActionActor`(four_slot, skill_emb); **没有 `inverse_actor`** |
   判决口径以 **config.json 的键**为准(不看 hf_rev / 目录名): 有 `intent_actor` ⇒ root; 有 `inverse_actor` ⇒ paper。
   选错会得到**方向相反的两句**报错: root 权重 + paper 运行时 → `InstantiationException: module.IntentActionActor`
   (类根本不存在); paper 权重 + root 运行时 → `JEPA.__init__() got an unexpected keyword argument 'inverse_actor'`
   (full_key 可能是 `inverse_actor`, 别被 key 名带偏 —— 真正错的是 JEPA 类)。
   默认值: `tools/intact_inproc.get_runtime` 用 `runtime_kind=$INTACT_RUNTIME or "root"`(引擎/控制台走 root);
   `tools/intact_worker.Runtime` 只在没显式给时按 `hf_rev` 前缀 `paper-` 选 paper。
   在役 `intact_l4_current` 的 config 是 `intent_actor=IntentActionActor / action_dim=8 / skill_dim=24 / 无 inverse_actor`
   ⇒ **只能用 root 跑**; 拿它去 paper 运行时会立刻炸。反过来, `debug_single_step.py` 硬 bootstrap 到 paper, 所以它
   演示的 `inverse_actor / action_dim=10 / 无 skill` **不等于线上**, 跟用户讲"状态空间用的就是这个"前先核 config。
   下面这段顺序是 **paper 权重** 的正确顺序(root 权重则是把 `PAPER` 换成仓库根、别清 `module`):
   ```python
   sys.path.insert(0, PAPER)                      # 只留 paper_runtime
   while INTACT_REPO in sys.path: sys.path.remove(INTACT_REPO)   # 仓库根必须在 import worker 之后再清一次
   spec = importlib.util.spec_from_file_location("iw", "tools/intact_worker.py"); w = ...; spec.loader.exec_module(w)
   while INTACT_REPO in sys.path: sys.path.remove(INTACT_REPO)
   sys.modules.pop("module", None); import module      # paper_runtime/module.py
   sys.modules.pop("jepa", None);   import jepa        # paper_runtime/jepa.py
   ```
   自证: `inspect.signature(jepa.JEPA.__init__)` 里有 `inverse_actor`, 且 `jepa.__file__` 指向 paper_runtime。

接入点: `src/lerobot/policies/intact/runtime/model_adapter.py` 的 `start()` / `get_action()` 各加一条
`ZMAX_INTACT_INPROC=1` 分支(`start` 里 `get_runtime(...)`, `get_action` 里同进程 `rt.act(fin,fout,horizon)`),
`info()` 回 `inproc: true / worker_alive: false` 作为证据。

⚠️ 本机 2026-12-18 实证补坑:
- `tools/intact_inproc_libs` 可能被清成只剩 `__pycache__`(顶层 .py 被删) ⇒ `ImportError: cannot import name 'OmegaConf' from 'omegaconf' (unknown location)`; 从 `external/INTACT-JEPA/.venv/lib/python3.10/site-packages/<pkg>` 用 `cp -rn` 补回同名包(纯 python 依赖, 不改 venv)。
- lancedb 桩必须用 `ModuleSpec(..., is_package=True)` 的 finder 返回桩; **不要** `sys.modules.setdefault('lancedb', ModuleType('lancedb'))`(裸模块不是包 → `ModuleNotFoundError: No module named 'lancedb.permutation'; 'lancedb' is not a package`)。
- `checkpoints/intact_l4_current/weights.pt` 可能是指向已删 v6r11 目录的断软链 ⇒ load 报权重不可达; 先 `readlink -f` 核真目标, 改指有效同构权重(本机 `evolve_cyc1/weights.pt`, config 与 intact_l4_current 相同) 再 warmup。
- Hook 节点到 `/space/model/api/intact/chain/*` 时 `hook_node(..., method='POST', endpoint='/space/model/api/intact/chain/xxx')` 两个路径都要给: 只给 service 时 `_default_endpoint()` 返回 `"GET ..."` 会把 method 覆写成 GET; `space_memory_bus.call_hook` 对 `_bus_upstream` 必须**逐个上游值**限长(如 8000), 否则 247KB 的 scene 源会把整包打成 `_truncated`, 下游读不到 192 维潜向量。

**现役状态 (以代码为准): worker 路已移除, `start()` 只剩 inproc 一条** —— 但 `available()` 仍以
`external/INTACT-JEPA/.venv/bin/python` **存在**为闸门, 删了 `.venv` 会报“先跑 install.sh”, 而实际推理不走它。
解释器归属排障: `readlink -f /proc/<引擎pid>/exe` 看真用哪个 python; 进程表里**没有** `intact_worker.py` 才是 inproc。

### 8888 单进程托管口径与 INTACT 断点 (space 服务)

- `tools/inproc_model_host.py` 在 `zmax-space-8888` 一个 PID 内起三个 unix HTTP 服务线程:
  `zmax_data/run/{yolo_model,smolvla_model,intact_model}.sock` (fd4/5/6)。状态空间 hook 仍通过本机 unix HTTP 调用,
  **同 PID 但不是直接 Python 函数调用**。判据: `ss -lxnp | grep -E 'yolo_model.sock|smolvla_model.sock|intact_model.sock'`,
  三条应为同一个 python PID、不同 fd。DiT 是 INTACT 服务线程内懒加载模块, 不是第四个线程/进程。
  `debug_full_flow.py` 现在是单进程统一入口：进程内 `ThreadingHTTPServer` 起 8888（`_start_embedded_server`）+ `_inproc_module` 复用本托管单例；`.vscode/launch.json` 的 preLaunchTask 停 `zmax-space-8888`、postDebugTask 结束后恢复。F5 时 8888 与三个模型 sock 同 PID，`space_server.py`/`space_intact_bridge.py` 断点可直接命中；验证用 `ss -ltnp | grep ':8888'` 与 `ss -lxnp | grep -E 'yolo_model.sock|smolvla_model.sock|intact_model.sock'`。
- 🔴 **同一时刻只能有一个 8888 持有者**: systemd `zmax-space-8888`、VSCode F5 `debug_full_flow`、以及 detached 后台全流程三者互斥。后台全流程还在跑时 F5 会报 `OSError: [Errno 98] Address already in use`; 先 `kill $(cat reports/fullflow_bg.pid)` 并确认 `ss -ltnp | grep ':8888'` 为空，再在 VSCode `Shift+F5` 停掉失败会话按 F5。后台全流程用同一份 `.vscode/launch.json` env/args（`--limit 1 --reset --loop`）加 `setsid + nohup` 起，pid/日志落 `reports/fullflow_bg.{pid,log}`; 它不是 systemd，无自动重启。
- 🔴 **实时动作断点不在证据落盘行**: `space_intact_bridge.py` 的 `json.dump(out, f, ensure_ascii=False, indent=1)` 只是写 `reports/intact_scene_last.json` 证据，不驱动动作; 单步要停在 `intact_scene_action` 返回前（`return out`）或 SmolVLA `smolvla_scene_action` 返回前（`return res`），按 F5 后嵌入式 8888 才把 action 返回页面、页面 JS `_intactStep/_driveQ` 才走一步。`--loop` 是无限轮转（单轮 `auto_intact` 约 90s），所以进程本来不会自己停；只跑一轮用 `--loops 1`。
- 场景 YOLO3D (`models/yolo_tray_mod3d_pose.pt`) **不在**这三个 inproc 线程里:
  线上 `/space/tray/scene/yolo_vision` 仍由 `space_server.py` 起 `tools/tray_yolo_3d_batch.py` 子进程 (或 8899 常驻 worker);
  只有 F5 的 `tools/debug_full_flow.py` 阶段 2.4 用 `tray_yolo_3d_batch.run_frames()` 在同进程主线程直调。
- `tools/intact_worker.py` 是历史名字: 最早是独立 worker 进程; 现在被 `intact_inproc.get_runtime()` 按路径加载成进程内模块。
  `tools/intact_worker.py:273` (`actions = self.model.get_action(info, horizon=...)`) 是官方 INTACT `get_action` 的真前向入口;
  但 `_chain_run()` 把结果缓存到 `_CHAIN`, 后续 `_chain_latent/_intent/_lora/_manifold` 走缓存,
  只有首次 `_chain_encode` 会命中 273 (要重新命中需换 `bag`/`input_npz` 或清缓存)。
- `_LanceStubFinder` (`tools/intact_inproc.py:34–54`) 是故意插在 `sys.meta_path` 最前的 `lancedb` 桩,
  只在 INTACT 导入依赖链触发; 不要删, 调试时从 import 语句按 F10 跳过, 别 F11 跟进。

**为什么依赖放 `tools/intact_inproc_libs` 而不是装进 venv** (被问到时的四条口径):
① 不在役 GUI venv(`gui-venv311`) 不可动 —— 往它里装 hydra/lancedb 链极易连锁换 torch/pydantic,
   䆁连既有的 manifold/PyQt/mujoco/YOLO; ② 官方 3.10 与引擎 3.11 **ABI 不兼容**, `site-packages` 不能共享,
   能共享的只有纯 python 的 `paper_runtime/`; ③ 版本本来就在打架(inproc 里 hydra 1.3.8/omegaconf 2.4.0/
   lancedb 0.42.1, 官方 venv 是 1.3.2/2.3.0/0.30.2), 34d9 混装必有一方坏; ④ 245M 一个目录 ⇒ 出问题
   `rm -rf` 即回到干净态, 还能整目录搬到离线机。代价是传递依赖要手工补、两处升级要同步 —— 比弄坏在役 venv 值。
否决“独立 venv 子进程 worker”的硬理由: 断点会停在子进程, 用户要求的是在主进程里逐行单步看模型代码。

**引擎侧最快的判活**: `sudo grep -a "模型就绪" /var/log/zmax-ss-engine.log | tail -3` —— 该 unit 的
`StandardOutput=append:/var/log/zmax-ss-engine.log` 就是它的日志; 一条都没有 = 这个引擎进程**还没加载过模型**
(INTACT 挂在 pipeline 分支里懒加载, 每 `--pipe-every` 拍才走一次, 状态源空就不触发), 不是"模型挂了"。

🔴 **引擎的 L4 帧源就是那两个渲染服务, 别当空转停掉**: 引擎 `--l4-frame-url http://127.0.0.1:8801/frame.png` +
`--pipe-img ...:8802/frame.png` ⇒ `zmax-fw-render`(8801)与 `zmax-ar-render`(8802)是 L4/INTACT 的输入。
它们无客户端时也照 `--hz` 空转(实测 30%+81% CPU), 在 32 核机上总负载看不出异常、只有 `ps -o pcpu` 能看到,
所以很容易被当成"系统慢先停这个"。停后只能看到端口消失, 实际是引擎断帧。
判法: `ps -o args= -p $(pgrep -f ss_engine_loop) | tr ' ' '\n' | grep -E '8801|8802'`;
真在吃就改降 `--hz` 或先停引擎。恢复后自证: `curl -s 127.0.0.1:8801/status.json`(看 `n` 与 `age_s<1`)
+ `curl -o /dev/null -w '%{http_code} %{size_download}' 127.0.0.1:8802/frame.png`(200 + 几万字节)。

**判"模型到底跑没跑"的秒级办法**: 引擎里同一节点 2 秒返回、日志一行 INTACT 都没有 ⇒ 大概率是
`ensure_ready()` 的 early-return, 不是模型慢。把同一个实现函数(`node_intact_dec({...})` 或 `node_intact`)
在进程外单独调一次: 真跑会是 14~16 秒并打出 `u_ff` / `l4_cond` / chunk 形状; 2 秒就是没调用模型。
两条耗时差 5 倍以上, 比读日志快。

权重口径的坑: `task=optical_insert` 期望
`$STABLEWM_HOME/checkpoints/recovery_delta_full_optical_insert_s3072/weights_epoch_5.pt`,
HF 资产包 `INTACT-JEPA/INTACT` 里**没有**这个路径 ⇒ 解包后仍 trained=False。此时别拿 cube 权重冒充
optical_insert(动作维 25 vs 4, 语义不同), 要么找到正式权重, 要么在汇报里写清"cross-task 权重、口径不符"。

## 8b. VSCode 单步调试 (独立工程, 断点要进 paper_runtime)

工程作为多根工作区的一根打开时, 调试配置放**它自己的** `.vscode/launch.json`(工作区文件没有 `launch` 段, 不会重复)。

🔴 **`debug_single_step.py:72 pr = _bootstrap()` 到底干了啥** (被问"这句啥意思"照这个答): 返回的是**路径字符串**
(`<repo>/paper_runtime`), 不是模型; 它只做三件事: ① `os.chdir(pr)`(hydra 与权重的相对路径跟着变)
② `sys.path` 只留 paper_runtime、仓库根垫底 ③ 手工 `importlib` 把 `paper_runtime/{module,jepa}.py`
**先写 `sys.modules` 再 exec_module**(所以 jepa 里 `import module` 拿到同一份)。
🔴 陷阱: 里面有 `if ... name in sys.modules: continue` ⇒ 在 `module`/`jepa` 已被导入**之后**再调用会**静默跳过**
(不报错也不替换), 后面继续用错的那份 → 症状是 `InstantiationException: module.InverseTransitionActor`
这类"权重和类对不上"。所以它必须写在 `main()` 第一行、任何 swm/hydra import 之前。

🔴 **`STABLEWM_HOME` 必须显式给**: `debug_single_step.py` 自己不设它, 只在 83 行打印; 当前 `.vscode/launch.json`
里**没有**这个 env(只存在于 `launch.backup-20261030.json`; 现配置是"单步 86 节点"、用绝对 `INTACT_POLICY`) ⇒
直接 F5 / 命令行跑会落到默认 `~/.stable_worldmodel/checkpoints`(该目录会被 mkdir 建出来, 看着像"权重丢了")
并报 `ValueError: Cannot resolve 'recovery_delta_full_pusht_s3072': not a .pt file, a folder, or a HF repo id`。
设 `STABLEWM_HOME=/home/ubuntu/zmax/zmax_data/stable-wm-cache` 后解析到
`…/recovery_delta_full_pusht_s3072/weights_epoch_5.pt`, config `_target_=jepa.JEPA` · `predictor.depth=6`。

**`policy = a.policy or f"recovery_delta_full_{a.task}_s{a.seed}"` 只是"用哪份权重"的目录名**, 不是网络对象
(上游 `stable_worldmodel/policy.py` 把"世界模型 + 动作头"整体叫 policy: `BasePolicy/WorldModelPolicy/…`);
默认 pusht + seed 3072。`load_pretrained` 三步 = `_resolve`(找 .pt + 同目录 config.json) → `instantiate(config)`
按图纸建**参数随机**的同构模型 → 严格 `load_state_dict` 灌数字(该 ckpt 共 317 张量: encoder 198 ·
predictor 81 · inverse_actor 14 · projector 9 · pred_proj 9 · action_encoder 6); `map_location='cpu'`
⇒ 返回的模型躺在 CPU 且是 train 模式, 必须自己 `.to(dev).eval()`。

- `.venv` 是 uv 建的、**既没有 pip 也没有 debugpy** ⇒ F5 起不来或断点不停。装一次:
  `uv pip install --python /home/ubuntu/zmax/external/INTACT-JEPA/.venv/bin/python debugpy`
  (直接 `python -m pip` 会报 `No module named pip`; 用系统 pip 也装不进这个 venv)。
- 配置要点: `type=debugpy` · `python=<工程>/.venv/bin/python`(绝对路径, 多根下别用 `${workspaceFolder}`) ·
  `cwd=<工程根>` · `justMyCode=false`(要单步进 paper_runtime 与 site-packages) ·
  env `STABLEWM_HOME=/home/ubuntu/stable-wm-cache MUJOCO_GL=egl PYOPENGL_PLATFORM=egl`。
- 已实测能停的断点 —— 行号取**可执行语句**, 不要给 `def` 首行(多行签名 + 函数体首行是 BRK `pass` 时, 会先停在 pass,
  看起来像"没进去"): `paper_runtime/jepa.py:667`(`batch_size = info["pixels"].size(0)`, 看 device/horizon/action_dim) ·
  `jepa.py:55`(encode 里 `self.encoder(...)`: 帧→潜) · `jepa.py:71`(predict_delta: 世界模型一步预测) ·
  `jepa.py:706`(`goal_emb = goal["emb"][:, -1]`, 顺手看 `(goal_emb - emb[:,-1]).norm()` = 意图距离) ·
  `jepa.py:810`(`z = emb[:, -1]`, 自回归每轮停一次, 看 t 与 emb 长度增长) ·
  `module.py:322`(`feat = self.actor_features(...)`, 看 z/z_next/prev_act_emb 各 [B,192]) ·
  `module.py:743`(ARPredictor.forward 的 `T = x.size(1)`; 到 746 `self.transformer(x, c)` 之后查 NaN)。
  给用户断点清单时按运行顺序列**绝对路径:行号 + 函数名 + 那一行在干什么 + 该看哪个变量**, 只给文件名等于没交付。
  ckpt 实际实例化的是 `jepa.JEPA + module.ARPredictor + module.InverseTransitionActor`(从 config.json 的 `_target_` 核)。
- `paper_runtime/jepa.py` 的 5 处 `pass  # [ZMAX-BRK 已关闭 …]` 都在函数体首行, 是
  `tools/intact_add_breaks.py` 的插入/还原**锚点, 不要删**; F11 进函数先停在那个 pass 上, 再按一次 F10 才到真代码
  —— 用户会把这种现象描述成「只跳到函数名字 / 没进去」。
  🔴 **`pass` 是空语句, 它不禁用任何东西**: 函数体照样整段执行, 唯一副作用是把原本的 docstring 变成普通字符串
  (`fn.__doc__` 变 None)。被问「这里是不是被关掉了 / 现在干啥呢」时先明确回答"代码照跑", 再讲函数本身;
  把它答成"这段停用了"是错的。
- 他接着会问的三个「为什么」: ①「为什么跳到 stable_worldmodel」—— 因为 `load_pretrained` 就定义在 site-packages 里,
  `justMyCode=false` 允许进, 想只走工程就改 true(工程与 paper_runtime 仍算用户代码);
  ②「instantiate 为什么这么慢」—— 冷启动 ~4.3s 是 import 税: `import stable_pretraining.backbone.utils` 2.58s
  + `from transformers import ViTConfig,ViTModel` 1.27s + transformers 本体 0.33s; 真正建 ViT 只要 0.05s。
  热态整体 0.13s · torch.load 0.05s · load_state_dict 0.01s。**参数多≠构建慢**: 10.79M 的 predictor 构造同样 0.05s
  (纯 torch Linear/Embedding, 21M 个 float 初始化 <0.1s), 与模型大小无关;
  ③「`with ctx_factory():` 怎么跑到 torch 里了」—— 那是 `@torch.inference_mode()` 的装饰器壳
  (`torch/utils/_contextlib.py::context_decorator`, 第 115 行 `with ctx_factory(): return func(...)`),
  进函数体前先切 inference 模式, 再按一次 F10 才到 jepa.py 的 648 `pass`。
  实测表与四步流程见 `references/standalone-project-run-and-debug.md` 第 5 节。
- 🔴 **`encode()` 里不做任何归一化**: `pixels.float()` 直接进 ViT, 归一化在上游 worker/数据源那侧完成。
  所以 `debug_single_step.py` 的 0/1 合成图能跑通链路, 但它的张量数值**不是**真实推理的输入口径(真实帧是归一化后的值);
  别拿这份数据判断"数值合理不合理"。`/space/tensor` 那个三维视图画的就是这份数据, 但层数按真实输入是 **224×224×9(3 帧 × RGB)** 而不是 224×224×3; 页面顶部必须标数据源与采样率。

🔴 **输入契约与 info 赋值 (被逐行追问时照这个答)**:
- 形状: `pixels [B,T,C,H,W]` = **[1,3,3,224,224]**, `goal [1,1,3,224,224]`, `action [1,3,10]`。按通道层数算就是 224×224×9; 说成 224×224×6 只有 2 帧才成立。依据: `src/lerobot/policies/intact/runtime/contracts.py:38` `pixels: np.ndarray  # [T, C, H, W]`、`contracts.py:21` `HISTORY_SIZE = 3`、v6 `train_config.yaml` 的 `history_size: 3` / `img_size: 224`。
- 赋值在 `debug_single_step.py:109-119`: `frames = np.stack([synthetic_obs(k) for k in (s,s+1,s+2)])[None]` → [1,3,3,224,224]; `"goal": synthetic_obs(99)[None][None]` → [1,1,3,224,224]; `"action": action` 来自 108 行 `np.zeros((1,hist,adim))`(hist=3 是 104 行硬编码, 与 T 对齐, reset 语义); 118 行统一 `torch.from_numpy(...).to(device)`。
- **224 不在 info 那几行**: 在 `def synthetic_obs(step, size=224)` 的默认参数(49 行)与 `np.zeros((3,size,size))`(52 行)。被问"哪里看出 224"答这两处, 别在 info 里找字面量。
- `goal` 两次 `[None]` = batch + 时间维, **必须 5 维**: `encode()` 里 `rearrange(pixels, "b t ... -> (b t) ...")` 要求; 4 维会被当成 batch 或模式对不上。官方 eval 靠 transform 补齐, 手工调用必须自己补。
- `synthetic_obs` 细节: `u=min(1,step/12)`; 白块 24×24 三通道全 1、绿点 18×18 仅 G 通道; **step≥11 后 u 恒为 1, 三帧完全相同**, 再往后没有运动信号。数值是 0/1 浮点, 不做 ImageNet 归一化。
- 🔴 **输入 action 与输出 chunk 是两个东西, 被问"action 是 3×10 对不"时两个都要说**: 输入历史是 `[1,3,10]`(T=3 全零, reset 语义), `get_action(horizon=5)` 输出 chunk 是 `[1,5,10]`(5 步 × 10 维; cube 是 25 维)。只答"对, 3×10"会让他以为模型只出 3 步。
- 要把 chunk 画出来/交交付时, 用 `debug_single_step` 同口径跑一次真前向把矩阵导出(相对路径加载 + `set_actor_warmstart(True)`), 页面/报告直接嵌这组真值; 拿随机数或形状占位符充数是造假。
- ④「怎么跑到 torch 里 / 只看到函数名」—— `nn.Module` 调用固定三层: `__call__` → `_call_impl`
  (torch/nn/modules/module.py, 无 hook 时直接 `return forward_call(...)`) → transformers 装饰器 wrapper
  (`utils/generic.py:964 merge_with_config_defaults` 把 use_cache/vision_feature_layer/vision_feature_select_strategy
  从 self.config 填成默认值, 显式传的优先; 另有 `can_return_tuple`) → 真 forward。
  `ViTModel` 类在 `transformers/models/vit/modeling_vit.py:336`, **forward 在 :369**; 要看 encoder 实现就在 369 打断点,
  别 F11 穿胶水。模块顶层按 F10 只会在 `def` 之间跳 —— def 行只创建函数对象、不执行函数体, 不是调试器丢步。
  完整 wrapper 流水线(`_wrapped_call_impl → _call_impl → merge_with_config_defaults → output_capturing → forward`)、
  `merge_with_config_defaults` 的优先级/`is_causal`/`return_dict` 语义、`__getattr__` 链式四次查找与 buffer 分工见
  `references/standalone-project-run-and-debug.md` §7。
- 交接前自验: `scripts/dap_breakpoint_check.py` 起 debugpy→设断点→读 Locals, 打出 `SELFTEST_OK` 才算交付
  (只跑通 debug_single_step.py 不等于断点能命中)。
- **他单步时会逐行问「现在到 xxx 了, 在干啥 / 为什么又进循环 / 怎么跑到这里」** —— 每行按四段答:
  ① 一句人话职责; ② 关键张量形状/数值(如 `emb[1,T,192]`, 每轮 +1); ③ 为什么需要它(谁消费这个输出);
  ④ 下一步按什么键、或该在哪行打断点。**别复述代码**, 也别说"循环又开始了"——先点明是第几次迭代(t/horizon、s/steps)
  和哪些量轮次间在变。逐段解剖见 `references/standalone-project-run-and-debug.md` 第 6 节。
- 无数据集自证与官方 eval 的差别、命令清单见 `references/standalone-project-run-and-debug.md`。

## 8c. 编码器/投影头内部解剖 (用户贴一句源码问「变成什么样了」)

交付口径 = **真权重跑一遍的形状 + 数值**, 不是复述代码。四条先记住(细节与实测数见 `references/vit-and-projector-anatomy.md`):

- ViT 实现在 `transformers/models/vit/modeling_vit.py`(仓库 grep "ViT" 为 0 次), 装配在 `stable_pretraining/backbone/utils.py::vit_hf()`;
  **这版是 pre-LN**(`layernorm_before/after` 在注意力与 MLP 之前, 层末尾不归一 ⇒ 层输出 |act| 大于输入), 整模型末尾只 LN 一次。
- **ViT 的输出是 257 个 192 维向量**: `last_hidden_state [B*T, 257, 192]` = 1 个 CLS(整图摘要)
  + 256 个 patch token(16×16 网格, 每块 14×14 像素); 末尾已过 LayerNorm(mean≈0 · std≈1 · 正负各半)。
  **链路只取 `[:,0]`(CLS), 256 个 patch 当场丢弃** —— 被问「ViT 的输出是什么」先给这个数,
  别答成"一个 192 维向量"(那是取了CLS 之后的样子)。
- 注意力权重被 `ViTLayer.forward` 丢掉了(`hidden_states, _ = self.attention(...)`) ⇒ 对 layer 传 `output_attentions` 拿不到;
  要 `enc.config._attn_implementation="eager"` + hook `layer.attention` 取 `o[1]`, 并用 q/k 手算 softmax 逐元素自证(实测 0.00e+00)。
- `projector` 不是恒等: `Linear 192→2048 → BatchNorm1d → GELU → Linear 2048→192`(792,768 参数), `cos(进,出)=0.115`、85/192 维翻符号。
  这就是 `paper_runtime/module.py:219` 的 `MLP`, 被用作 `projector`(encode 出口)与 `pred_proj`(predict 出口)两处,
  **必须同构同宽**, 因为最后要拿两者的 192 维比距离。三个易骗人的细节: `norm_fn(hidden_dim)` 归一化的是 **2048** 维不是输入维;
  `output_dim or input_dim` 不传就自动退回原宽(所以看着"绕一圈"其实不是恒等); BN 的 batch 是 **B*T 行**
  (单帧单步就是 1 行 ⇒ 忘 `.eval()` 必塌 0)。
  🔴 **BatchNorm1d 按 dim0 统计 ⇒ 单帧推理忘 `.eval()` 会整层塌 0**(`|值|max=0.00e+00`, 看着有输出其实信息已丢)。
- 动作支路 `prev_act_emb` 里**没有** ViT 潜空间: 输入是 10 维动作块(frameskip 5 × 动作维 2), 编码成 192 后与
  `z / intent / z*intent` 在 actor 第一层拼接(`net[0].weight` 960 = 5×192 ⇒ five_slot); 三个 192 只是宽度对齐, 语义不同。

另两条操作纪律: config 的 `_target_` 可能已过期(如 `module.InverseTransitionActor` 已不存在 → `IntentActionActor`),
按 **ckpt 张量形状**判布局再用现有类重建; 脚本放仓库外跑必须 `PYTHONPATH=.`(否则 `No module named 'module'`)。

## 8d. 动作是怎么出来的 (get_action 后半段 / inverse_mean)

前两段是"图像→192"(§8c)与"动作→192"(§8c 动作支路), 这一段是"192→10 维动作"。被贴一句源码问「现在干啥呢」时按这四点答:

- **站位**: `init = self.encode(init)` 在 `paper_runtime/jepa.py:693`(get_action 内), 调用栈 `main → get_action → encode(46)`;
  能停在这一行 = 零回退闸(684-692, `actor_warmstart=False`/`inverse_actor is None` 就 return zeros)**已过**。
  步过之后 `init["emb"]` 从无到 `[1,3,192]`; 紧接着同一个 encode 还会对 `goal` 再跑一次(`goal_emb=emb[:,-1]`)。
- **`mean = inverse_mean(z, z_next_star, prev_act_emb)`** 在 `jepa.py:860`(`beta_mode="off"`), 位于 `for t in range(horizon)` 内;
  三路输入各 `[B,192]`、输出 `[B,10]` 的 **mean(不是采样)** ⇒ 同输入两次逐位相同。这个函数是 jepa.py:759 的闭包,
  按能力三路派发(relation→`inverse_action_parameters(map_mean)` / 有 `action_mean`→`inverse_actor.action_mean` / 否则 distribution),
  别只讲一条。
- **`z_next_star` 不是模型预测**: `current + (goal - current)/remaining`(`inverse_condition_target`, jepa.py:11, `source="waypoint"`);
  `source="goal"` 直接拿终点当条件(消融)。所以每拍只走"剩余步数的一等分", 越接近目标步长越小。actor 里
  `actor_features` 拼 `[z, z_next, z_next-z, z*z_next, prev_act_emb]`=960 → `net`(960→1024→1024→20) → `chunk(2,-1)`
  得 mean/log_std 各 10, `log_std.clamp(-5,2)`。
- **循环是滚动开环**: `actions.append(mean)` 后 `rollout_one_step`(让 predictor 想象下一步) 或 `bypass_predictor=1`
  时直接把 `z_next_star` 接到 emb 尾; 收尾 `stack(dim=1)` → `[B,horizon,10]`。`beta_mode` 的 progress/else 分支是消融
  (Beta 插值采多点求平均), 默认 off, 讲主线别提。

一句话答法: 世界模型问"这么走会到哪", 这里问"想到那儿该怎么走" —— 192(现在)+192(想去哪)+192(刚做了什么) → 960 → 20 → 取前 10 维。
形状表与派发细节见 `references/vit-and-projector-anatomy.md` §H。

### 8d-2 根运行时 `get_action` 入口与动作历史契约 (`intent_actor` 版)

`external/INTACT-JEPA/jepa.py` 的 root 运行时常被贴 `@torch.inference_mode()` + `def get_action(...)` 问逐行。先核 config 家族: 有 `intent_actor` ⇒ root, 有 `inverse_actor` ⇒ `paper_runtime`; 两边的 `get_action` 不是同一形态, 别拿 paper 行号讲 root。

- **栈为什么先到 `get_action` 而不是 ViT**: 调试器的栈是自下而上 `debug_full_flow → stage_models → intact_model_service._chain_encode → _chain_run → Runtime.act → get_action`; `_chain_encode` 名字像只编码, 实际先 `_chain_run(req) → rt.act(...)` 跑整段并缓存 `_CHAIN`, 再取 `z_t`。`get_action` 的首条可执行语句是 `if horizon < 1:`(约 207 行), ViT 要到 `self.encode(initial)`(约 237 行)与 `_encode_goal`(约 241 行)才进栈; 停在此处说明还没进编码器, 想停在 ViT 要把断点下在 237/241。
- **`actor_warmstart/ intent_actor` 早退是空计划, 不是策略输出**: `if not self.actor_warmstart or self.intent_actor is None: return torch.zeros(batch_size, horizon, action_dim, device=device, dtype=dtype)`。无 warmstart 或无动作头时返回形状 `[B,H,D]` 的零计划(同模型 device/dtype, inference tensor); 用于 baseline/未启用 actor 的诚实降级, 不能当“模型预测了全零动作”。
- **`initial` 只过滤张量**: `{k:v for k,v in info.items() if torch.is_tensor(v)}` 生成新 dict, 丢掉 list/str/None 配置项; 不复制数据、不再搬 device(前面已统一搬过)。下一步 `initial = self.encode(initial)`。
- **动作历史必须先 `_coerce_action_history`**:
  `initial["action"] = self._coerce_action_history(initial.get("action"), batch_size=batch_size, seq_len=info["pixels"].size(1), action_dim=action_dim, device=device, dtype=dtype)`。
  · 用 `initial.get("action")`: 缺失给 None, 随后 coerce 抛 `ValueError`(不会自动补零); 注释的 reset 语义是调用方先用 raw zero 初始化历史动作。
  · `info["pixels"].size(1)` 是历史帧数 T, 缺 `pixels` 或维度不足在取 size 时直接 `KeyError/IndexError`; 当前实现接收 `seq_len` 做接口预留, 不再用它校验 T。
  · coerce 真实行为: `to(device,dtype)` → `torch.isfinite` 必须全真 → 2D `[B,D]` 补成 `[B,1,D]` → 只接受 3D `[B,T,D]` → 最后一维等于 `action_dim` 直接返回, 是整数倍则 `repeat` 扩展, 否则 `ValueError`。NaN/Inf 抛错而不是静默清零。
  · `batch_size` 和 `seq_len` 当前都只收不使用; `repeat` 是沿最后一维整块复制(不是补零/截断), 空最后一维会除零。
- **`get_action_dim` 的优先级链**: `intent_actor.action_dim` → `action_encoder.patch_embed.in_channels` → `fallback` → `RuntimeError("Could not infer action dimension")`。`fallback` 调用方先取 `prefix_actions.size(-1)`, 否则 `info.get("action")` 是 Tensor 时取 `.size(-1)`, 再交给 `get_action_dim(fallback)`. 这是 root warmstart 口径; paper 的对应头是 `inverse_actor`, 没 `intent_actor` 别套这段。
- 逐行答法固定五段: 语法(短路/推导式/关键字参数/类型标注) · 代码动作(取哪个字段、变什么形状) · 功能(这行解决什么) · 算法(空计划/过滤/规范化/优先级) · 历史与边界(为什么 fallback、什么情况抛错、当前 `seq_len` 未用)。
- **`prefix_actions` 是可选强制前缀**: `if prefix_actions is not None and prefix_actions.numel() > 0` 时先 `_coerce_action_history` 成 `[B,T_prefix,A]`, 再对每步调 `rollout_one_step(embeddings, prefix_actions[:, step], actions_so_far, history_size)` 推进世界模型隐状态和动作历史, 之后才进入 horizon 规划循环; 默认 None 的 DirectSolver 在线路径整块跳过。前缀动作只做条件化推演, 不执行真机。
- **`skill_ctx` 只取当前帧且有硬闸**: `skill = initial.get("skill_ctx")`; `[B,T,K]` 用 `skill[:, -1]` 变 `[B,K]`; 2D 且 `size(0) != batch_size` 置 None; 若 `getattr(self.intent_actor, "skill_enc", None)` 非 None 且 `skill is None` 必须抛 ValueError(拒绝静默退化到无技能), 没有 skill_enc 的老权重才允许 None; 最终作为第 4 参数传给 `intent_actor.action_mean(current, intent, previous_embedding, skill)`。
- **被说“没懂/怎么一直循环”时的答法**: 先给一句人话 + 入口对照(前台 wrapper 只整理参数/校验, `func(self,*args,**kwargs)` 才进真正 forward), 再指栈顶是当前帧、栈底才是调用者; 同一源码行反复出现只因调用者帧未变或链式属性多次查找(如 `embeddings.patch_embeddings.projection.weight` 四次 `__getattr__`), 不是循环调用; 最后给一张 3~5 行调用链 + 一个可看/可断点的变量, 不要复述整段源码。
- **调试栈方向**: 栈顶是当前暂停帧、栈底是调用者, 按**下→上**读执行顺序; 完整异构链路(含 `DirectSolver.solve` 与 `LiveDirectPolicy.solve`)及 `encode` 早于 action 的判据见 §8j。`decorate_context` 是 `@torch.inference_mode()` 的装饰器壳; `_chain_encode` 名字像只编码, 实际 `_chain_run → Runtime.act → get_action` 跑整段并缓存。
- **`_spy` 为什么直接跳到 `JEPA.encode`**: `act()` 先 `_orig_encode = self.model.encode`, 再把实例属性 `self.model.encode = _spy`; 所以 `get_action` 的 `self.encode(initial)` 命中实例上的 `_spy`, `_spy` 第一行 `out = _orig_encode(inf)` 直接调回原绑定方法 `JEPA.encode`, 中间没有额外 pipeline。`_spy` 是只读观察者: 调原 encode → 取 `out["emb"]` → `_rec.append(e.detach())` → **原样返回 `out`**, 不改模型行为; 同一个 wrapper 被 obs/goal 两次 encode 各触发一次, `predict` 也同理截获 `z_pred`, 退出时删掉实例属性恢复。直接在外面重调 `encode` 会重复 ViT 前向且可能与 `get_action` 内部输入/时机不同源, 所以用 spy 而不是另算。
- **`inf` 是什么**: 只是 `_spy(inf)` 的形参名(缩写 info, 不是无穷大), 实参是 `initial` 字典。Python 传参是按对象引用(call-by-sharing), `inf` 和外面的 `initial` 指向同一个 dict, 不复制图像; dict 里是 Tensor 句柄, 像素本体在 GPU 显存 (`to(device)` 时搬到 GPU, 之后传递零拷贝); `detach()` 也共享 storage, 只有 `to()`/归一化/网络激活才分配新显存。答“指针还是变量”时说: Python 局部变量绑定到对象引用, 底层是 PyObject 指针, 不是 C 风格的裸数据拷贝。
- **原项目怎么调用 / 改结构了吗**: 原项目 pipeline 是 `eval.py load_pretrained → hydra 实例化 solver → WorldModelPolicy → world.evaluate → DirectSolver.solve(info_dict) → model.get_action(info_dict, horizon=...) → JEPA.encode/predict`, 没有单独叫 Pipeline 的类; `JEPA` 只是 `nn.Module`, 外层调度在 eval/world/policy/solver。我们也是加载整个 `external/INTACT-JEPA`(sys.path + hydra/config + 权重), `Runtime.act` 对应 `DirectSolver.solve` 这一层, `debug_full_flow/service/worker` 是外层调度, `_spy` 是额外诊断。**整体目录与核心算法结构未重构, 但项目不是纯上游**: 有本地 skill 通道提交、配置/调试脚本, 以及 `paper_runtime/jepa.py`、`train.py` 等未提交改动; 被问时诚实拆开“核心结构没重写”与“项目内有二次扩展 + 外围 adapter/spy”。

## 8e. 世界模型这一步与它的条件块 (`rollout_one_step` / `ConditionalBlock`)

§8d 讲"出动作", 这里讲"拿动作往前推一格"。被贴一句源码问「现在干啥呢」时按这几点答, 实测表在
`references/vit-and-projector-anatomy.md` §I, 可重跑的探针是 `scripts/probe_predictor_blocks.py`:

- **`rollout_one_step` 是"替换"不是"追加"**: `act_ctx = act_hist[:,-hs:].clone(); act_ctx[:,-1] = action`
  —— 新动作占住上下文最后一格, 送进 predictor 的窗口恒为 3; `emb`/`act_hist` 本身每拍 +1, 下次再 `[-hs:]` 切回 3。
  `.clone()` 不能省: 切片是视图, 直接赋值会**写穿** `act_hist`、覆盖上一帧真实动作(静默错, 不报错)。
  `predict(...)[:, -1:]` 只留最后位置(predictor 对 3 个时刻各出一个预测)。
- **`predict()` 末尾有开关**: `emb + preds if self.predict_residual else preds`; pusht 这份 ckpt
  `predict_residual=False` ⇒ 预测值直接当下一帧、不加残差。别按"世界模型=学 Δ"讲。
- 🔴 **`ARPredictor` 的块在 `pred.transformer.layers`, 不是 `pred.layers`**(后者直接 `AttributeError`),
  外面还包着 `input_proj/cond_proj/output_proj`(192==192 ⇒ 全 Identity)和末尾 `tr.norm`(**真 LayerNorm**)。
  所以"adaLN 清零 ⇒ 恒等"只有和 `tr.norm(恒等)` 比才得 0; 和裸 x 比会差 1.4 左右, 那是末尾 LN 干的。
- **条件块是 adaLN-zero, 动作是 6 根旋钮**: 外层 `norm1/norm2` 是 `elementwise_affine=False`(0 参数),
  缩放平移全由 `adaLN_modulation(c)`(192→1152, 切 6 份)现场给, `gate` 乘在残差外; 训练起点全 0 ⇒ 整块恒等
  (实测训练后该层 |W|≈27, 六块数值各不同 ⇒ 独立块不是共享)。
- **动作的量级会被子模块内部的 LN 二次归一化**: `Attention.forward` 第一行 `x = self.norm(x)`、`FeedForward.net[0]`
  也是 LayerNorm(带 γ/β) ⇒ 外层 modulate 拧出的 shift/scale 进 qkv 前被削平, 留下的是**方向变化**。
  这解释了一组看似矛盾的数: 调制强度 70~123%, 但最终对 x 的贡献只有 3~16%。讲"动作影响大不大"别只看 modulate 之后的差。
- **`Attention` 默认 `causal=True`**(`F.scaled_dot_product_attention(..., is_causal=True)`): 3 帧里第 t 帧只能看 ≤t
  —— 这才是"autoregressive"的落脚点, 不是外部掩码。
- 讲"这块到底在干什么"必须给**反事实**, 不能只给统计: 把 c 换成 0 看输出差(实测 13.59%)、把 adaLN 输出层清零看是否
  退化恒等(实测 0.00e+00), 比"gate 均值 0.05 所以作用小"有说服力; 每个结论都要有 `max|差|=0` 级自证。

## 8f. 潜空间长什么样 (被问「潜空间/embedding 空间是什么样子」时)

口径 = 真视频 → ViT → projector → `z`, 然后量它的几何, 不要拿"192 维, 每维代表一个抽象特征"糊过去。

**潜向量不是裸 ViT 输出**: ViT-tiny(patch14, 224²) 输出 `[257,192]` tokens（1 CLS + 256 patch，末尾 LN），链路只取 CLS `[:,0]` 再过 projector MLP `192→2048→192` 得 `z/emb`(192d)；`/space/model/intact` 的 t-SNE 画的是 projector 后的 192d `z/emb`，不是 257 token。页面/答复标注必须与 ckpt `config.json` 对齐（cube ckpt：patch14、hidden 192、projector 192→2048→192；旧图写 patch16/768→192 是错的，出现就改）。

可重跑探针见 `scripts/probe_latent_shape.py`。实测(pusht 真视频
`zmax_data/l4_ab/intact_results/videos/pusht_seed0/env_0.mp4`, 50 帧@15fps, 取 16 个 3 帧窗, `z = emb[:,-1]`):

- **外壳 192 维, 芯子 2~3 维**: 主成分 PC1 **62.2%** / PC1+2 **87.1%** / PC1..3 **95.3%** / 前 10 99.9%;
  逐维 `mean +0.0045`、`std 0.59`(0.11~1.45)、192/192 维全非零、值域 ±3.4、`|z|≈13.1`。
  即 185 个维度合计只贡献 0.1% 方差 —— 不是"192 个特征", 是"2 个自由度 + 一堆几乎不动的零头"。
- 压缩比 `3×224×224 = 150,528 → 192` = **784×**。
- **轨迹是一条 C 形弧, 不是直线**: PC1/PC2 平面上从左下爬到顶再落到右下; 首尾弦长 20.18, 中间点偏离弦 **42%**。
- **距离 ≈ 任务进度差, 不是画面差**: `corr(帧间隔, 潜空间距离) = +0.881`; 相邻窗 3.68±1.39
  (随运动速度变: 起步 5.4 / 停顿 1.3 / 收尾 4.4)。拿它当"两帧像不像"用会错。
- **余弦随间隔单调衰减**: 1 帧 +0.955 · 2 帧 +0.861 · 4 帧 +0.624 · 8 帧 +0.228 · 15 帧 −0.050
  ⇒ `history_size=3` 这个选择有依据(2 帧仍 0.86 强相关, 8 帧后基本无关, 再看就是噪声)。
- **waypoint 直线插值只在短 horizon 成立**: 3 帧窗中间点偏离弦 21.0% · 4 帧 23.8% · 6 帧 33.8% · 9 帧 46.0%
  ⇒ horizon 一拉长, `z+(goal−z)/k` 就走出了这条 C 形流形(解码出来不是人话)。
- **样本数要说清**: 16 帧时参与比 2.2 只是**下界**(上限 = 样本数); 要判"芯子几维"得几百帧。
  但 PC1 62% / 前 3 占 95% 这个结论不会翻, 别因为"样本少"就把结论也撤了。

**「这本质是流形几何么」的回答口径**: 不能直接称严格流形——它是学习出的 192d 欧氏嵌入空间，无显式度规/坐标图/曲率/拓扑；t-SNE 只是 2D/3D 可视化嵌入，坐标没有绝对意义，不是流形坐标图。经验上数据有低维流形结构（PC 统计/距离-进度相关见上；`/space/model/intact` 缓存的 t-SNE 面板 `rank_eff` 约 2.96/3.34），可说「192 维壳子里的 2~3 维低维弯曲子集/学习潜流形」，但不能等同于 `/space/manifold` 那种人工定义的「11D 状态向量+对角度规椭球」，也不是有曲率/拓扑孔洞的卡拉比-丘；要严格称流形需先定义拉回度规/黎曼度量等。

说人话模板: "外壳 192 维, 芯子 2~3 维 —— 像一条在 192 维空间里弯成 C 形的绳子, 任务进度就是走到绳子上哪一点;
距离=进度差, 不是画面差。"

## 8g. 「怎么就预测了？意图在哪里？」—— 意图与预测是两件事

- **先分开再答**: 意图 = 目标−现在(往哪走), 在出动作**之前**; 预测 = 动作→下一状态(会到哪), 在出动作**之后**。
  拿 `predictor` 去解释"为什么朝目标走"是答错了题 —— predictor 只是循环推进器, 不产生方向。
- **root 版 (`jepa.py:79`)**: `goal_intent(current, goal, steps_remaining)` = `goal - current`;
  `intent_mode == "waypoint"` 时再 `/ float(steps_remaining)`(`VALID_INTENT_MODES = {"waypoint","goal_displacement"}`)。
  动作头 `action_parameters(z, intent, previous_action, skill)` = `intent_actor(z, intent, action_encoder(previous_action), skill)` → mean/log_std。
- **paper 版 (`paper_runtime`)**: 没有 `goal_intent`/`intent_actor`, 等价物是 `inverse_condition_target`(jepa.py:11)
  `current + (goal - current)/remaining`(就是 waypoint 口径的意图坐标), 喂 `inverse_actor.action_mean(z, z_next_star, prev_act_emb)`。
  被贴 `z_next_star` 或 `inverse_mean` 问"意图在哪"时, 说"它就是这一拍的意图, 只是用坐标而不是位移表达"。
- **学的边界**(答"意图是学出来的吗"): 学的是 ViT/projector/action_encoder/actor/predictor;
  **不学**的是 `goal - z`、除以剩余步数、插值 —— 意图是算术, 策略才是网络。目标图是唯一的外部意图源。
- **口径自检(可现场算)**: 真实视频首尾 `|goal-z| = 20.18`, `horizon=5` ⇒ 每拍意图≈4.0, 与相邻帧潜空间距离
  3.68±1.39 同量级(数见 §8f) ⇒ "除以剩余步数"不是拍脑袋。
- 一句话: **意图 = 目标减现在(/剩余步数), 预测 = 动作加现在**。

## 8h. 11D 条件 → 192D 潜空间 (FiLM 条件场)

- **不要逐元素乘**：192 维 `z/emb` 与 11 维 `s11` 维度/量纲都不是一套，`z(192) × s(11)` 无定义；也不能把 11D 直接当「几何乘法」塞进潜空间。科学做法 = 度规归一化 → MLP → FiLM 调制：`u = [ (x−xref)/σr, (y−yref)/σr, (z−zref)/σa, t/T, Fx/18, Fy/18, Fz/18, σr/0.3, σa/6, confidence, cost ]` 截断 ±10，`z' = z ⊙ (1+γ(u)) + β(u)`。
- 实现：`src/lerobot/policies/intact/condition_11d.py`（`Condition11D`, MLP 11→64→64→2×192，**最后一层零初始化** ⇒ 初始 `z'==z` 逐位恒等；严格校验维度；confidence NaN/null→0 不传播 NaN；支持 `(B,D)` 与 `(B,T,D)`，`ref` 传 attractor 使 xyz 成度规误差）。
- 结构自测：`gui-venv311/bin/python tools/intact_11d_condition_selftest.py`（报告 `zmax_data/reports/intact_11d_condition_selftest.json`）。必过：零初始化 `max|Δz|=0.0`；0.3mm→1.0、6mm→1.0；NaN confidence 全有限；坏维度/批次抛 ValueError；`state_dict` 往返 0.0；玩具随机目标 loss 下降且有 encoder 梯度（参数 29,888）。
- 🔴 **结构自测不是能力提升**：目前没有物理配对的（11D 状态，INTACT 192D latent，动作）数据集；报告必须写“仅结构/零回退/可训练自测，未证明任务收益”。要做真实验：采配对数据 → 冻结主干只训条件 adapter（零初始化）→ 注入到 **动作产生链**（`inverse_actor` / `intent_actor` 或 predictor 条件输入），不要只注入不产动作的 DiT 纤维分支（已有 48 rollout 全 75% 无提升的负结果）→ 同 seed A/B + 条件置零/打乱/子集消融，有提升才进默认档。
- 条件输入要保证因果可用（不要用未来轨迹/同拍真值造成泄漏）；`σr/σa` 只是配置常量，`confidence` 缺真值用 0；归一化后的条件才喂 MLP。当前 `/space/model/intact` 服务若 `loaded=false`，上述模块只是离线模块，别声称已在役推理里生效。

## 8i. 场景双臂摆盘实时 action 链 (INTACT 右 / SmolVLA 左)

🔴 **现役驱臂口径 (SceneGoalDiTHead 已被用户否决, 不得再作为驱臂输出)**: 右手 = INTACT 原生 action 头 + 真图 ViT (`INTACT_POLICY=intact_scene_vit_r`, `/space/model/api/intact/chain/action_live`); 左手 = SmolVLA 真图 ViT 动作头 (`smolvla_scene_head_vit_left`); 页面 `load_intact` 左臂走 SmolVLA、右臂走 INTACT。旧 `/chain/flow_goal` 24d skill-only 分支仅留作历史排障，下文相关段落不要接回默认。训练必须把真图喂进 ViT，并报 real/zero/shuffled 视觉消融；no-goal 消融如果三路误差接近，只能诚实说明视觉依赖弱，不能宣称“视觉驱动”。完整接线/断点/限幅/后台全流程见 `references/scene-live-action-chain.md`。

- 场景策略真前向走 `/space/model/api/intact/chain/action_live`（`intact_model_service._chain_action_live`，`INTACT_POLICY=intact_scene_vit_r`），条件 = 真图 ViT `z_t(192d)` + 参考 goal 图 `z_goal(192d)` + `prev_action(8)` + live `skill_ctx(24d: live q0/π + 锁存参考样本 goal_q/grip/progress/wp)` + `q0`；`VEH.5.348` 应指向它。`SceneGoalDiTHead`/`/chain/flow_goal`/`intact_scene_dit_dagger` 已被用户否决，不要接回默认；`/chain/action` 只是旧对照路径。断点：右臂 `space_intact_bridge.py::intact_scene_action` 的 `return out`（`json.dump` 仅证据落盘），左臂 `space_smolvla_bridge.py::smolvla_scene_action` 的 `return res`，只断右臂不会拦左臂；页面 JS `_driveQ` 不在 VSCode Python 调试器里。左臂旧 `runModelLoad` 右臂 waypoint / `_pollCmd` 串行阻塞与限幅细节见 `references/scene-live-action-chain.md`。
- **任务域是 YOLO→task_plan 的桌面方盘源件→tray 槽**，页面用 `PLAN_RUN` 的 `mod_id/mod.xyz/slot.xyz` 找源件与目标；不要用 `_redSrcSlots()` 的后灰桌红环源盘（x≈-660）充当 INTACT 源件，否则模型会在错误区域运动。
- 🔴 **参考周期按计划几何选，再用真模型在环预检挑 pair（不要只按 home 最近 q0）**：`_live_skill_ctx()` 原来只按离当前 q0 最近的 approach 样本选周期；从 home 启动会选中 tray 上方扫描周期（ref_k 递增但 TCP 只在 tray 上方来回），模型 mid-chunk 经过源件触发吸附却不下探落槽。定式：`/space/tray/scene/intact_candidates`（bridge `_ref_candidates`）按计划源件/槽位给 top-N 周期；页面遍历冻结计划各步 × 候选周期，用真 `chain/flow_goal` 预测 `dq_chunk`，在页面纯 FK（`tcpOf`）上算 predicted pick/place 与计划 p/s 的距离，选最小的一对 `(plan_step, start_k)`；`start_k` 必须随 `pick_xyz/place_xyz` 一起透传到 `intact_action` 的 align 与 flow。实测仅按参考几何选会吃 INTACT ~37mm 残差（pick/place 偏），模型在环预检选 pair 后 attach 8.3mm / place 7.7mm、1 chunk 完成。
- 几何 latch 要贴训练位姿并保持 28mm 级收紧：pick `dxy<=28 && dz∈[-35,30]`；place `dxy<=28 && tc[2]∈[s[2]-15, s[2]+35]`；不要用高位宽阈值（xy 57mm / z 上方 95mm）吸件/落件，否则物件凭空跳。收紧后报“已抓取但未到槽”先看 `__INTACT_LOAD_LAST.rows`（`ref_k/ref_wp/tcp_after`）、attach TCP 与 `__INTACT_PREFLIGHT.tested` 预测误差，判别是参考周期错还是模型残差；不要先归因“模型没学会”。
- `load_intact` 要在页面 `_execSceneCmd`、`space_exec_service` 白名单、`space_orchestrator_service` 的 `auto_intact` 三处齐备；漏一处报 `unknown action: load_intact`。
- 🔴 **GoalDiT 推理 dtype 必须显式 float32**：`SceneDiTHead.sample()` 里 `x = torch.randn(..., dtype=torch.float32)`、时间步 `t` 显式 float32，且模型加载后 `.float()`；SmolVLA/transformers 可能改全局默认 dtype 为 bfloat16，否则会间歇报 `dit_flow_veh_5_348 RuntimeError: mat1 and mat2 must have the same dtype, but got BFloat16 and Float`。自测：`torch.set_default_dtype(torch.bfloat16)` 后调用 `sample()` 仍应返回 float32。
- 详细口径与自验字段：`references/scene-goal-dit-serving.md`。

## 8j. 实时同构框架: LiveObservationAdapter → DirectSolver → JEPA

- **`solve` 不是所有世界模型的通用方法**: 它是原项目 solver/规划器层的统一接口(`CEMSolver.solve / DirectSolver.solve / PriorOnlySolver.solve`), 统一的是“观测+目标 → 动作计划”; `JEPA` 本体只有 `encode/predict/get_action/rollout_one_step`。VLA (如 SmolVLA) 走 encoder→action head/`predict_action`, 没有 `solve`。被问“为什么 solver 不统一 encoder”时答: encoder 输出中间 latent, 不吃 goal/horizon/skill_ctx, 不产动作; 统一接口必须落在 action 输出端。
- 目标: 不再让上层直接 `model.get_action` 绕过原项目求解器; 同时保留 "保留原框架" 与实时输入。
  - 新增 `tools/intact_live_framework.py`:
    - `LiveObservationAdapter.from_npz(path)` / `from_arrays()`: 替代原项目 dataset/World/WorldModelPolicy 输入层, 只做张量化+device 搬运+`_prep_images` 归一化, 输出原 `info_dict` (`pixels/goal/action/skill_ctx`)。
    - `LiveDirectPolicy`: 薄封装原 `external/INTACT-JEPA/direct_solver.py::DirectSolver`; 按 horizon 构造并 `CEMSolver.configure(action_space=gym.Box(...), n_envs=1, config=SimpleNamespace(horizon=H, action_block=1))`; `solve(info, horizon)` 调原 `solver.solve(info)` 并带回 timing/diagnostics。
    - `LatentSpy`: 只读包装 `model.encode/predict`, 截获 `z_t/z_goal/delta/z_pred`, `__exit__` 删除实例属性恢复类方法; 不重算前向。
  - `tools/intact_worker.py::Runtime.act` 已改为: `adapter.from_npz -> LiveDirectPolicy.solve -> DirectSolver -> JEPA.get_action`, 再用 `LatentSpy.extract` 导出潜变量; 原 npz/HTTP 接口不变。
  - `Runtime.info()/intact_model_service._status()/_chain_encode()/debug_full_flow.stage_models()` 都带 `framework` 字段: `mode=direct_solver`, `solver_class=direct_solver.DirectSolver`, `solver_file`, `live_pipeline`, `action_source`。
- 关键判据/坑:
  - `DirectSolver.solve` 开头要求 `model.has_intent_actor()` 为真 (root `intent_actor` 权重满足); `paper_runtime` (只有 `inverse_actor`) 会走 `LiveDirectPolicy` 的显式 `jepa_get_action_fallback`, `describe().fallback_reason` 写明原因, 不伪装成 DirectSolver。
  - `Runtime.load()` 会 `os.chdir(repo)`; 导入 `intact_live_framework` 前必须把 `tools/` 加进 `sys.path` (否则 cwd 改变后 `ModuleNotFoundError`)。
  - 未改 `external/INTACT-JEPA` 的模型/求解器代码; 只在 Z-MAX 侧新增适配器。验证: `Runtime.act` 对同一 npz 走 DirectSolver 与直接 `model.get_action` 输出 `array_equal=True, max_abs_diff=0.0` (CPU, horizon=2 实测), 并导出 `z_t/z_goal/delta/z_pred/z_pred_last` 各 `[1,192]` / actions `[1,2,8]`。
  - 服务改动要重启 8888 进程才生效 (不能靠热改文件); VSCode F5 进程每次新起, 直接加载新模块。
  - **调用栈方向**: VSCode 栈顶是当前暂停帧、栈底是调用者, 真实执行顺序是**下→上**: `stage_models → _chain_encode → _chain_run → Runtime.act → LiveDirectPolicy.solve → DirectSolver.solve → JEPA.get_action → _spy → JEPA.encode`。停在 `encode` 时还没生成 action; `get_action:237` 先 `self.encode(initial)`、:241 `_encode_goal`, 之后才进入动作循环; 不要因为栈里 `solve/get_action` 在 `encode` 上面就说“先 action 后 encoder”。
  - **F11 进入 `self.encoder(pixels)` 会停 `nn.Module.__getattr__`**: `__init__` 里 `self.encoder = ViTModel(...)` 被 `nn.Module.__setattr__` 登记到 `self.__dict__['_modules']['encoder']`, 不在普通 `__dict__`; Python 属性查找失败后走 `__getattr__('encoder')` 查 `_parameters → _buffers → _modules` 再返回模块。这不是报错; 在 `__getattr__` 用 F10 步过或 `justMyCode: true`。同理 `_parameters/_buffers/_modules` 分开管理分别服务 optimizer/state_dict/设备搬运/子模块遍历; `_parameters` 检查用 `_parameters in self.__dict__` 防递归。`self.model.encode = _spy` 因 `_spy` 是普通函数而写入 `__dict__`, 直接遮住类方法, 删除后恢复。**同一源码行连续多次停 `__getattr__` 不是循环**: 如 `expected_dtype = self.embeddings.patch_embeddings.projection.weight.dtype` 沿链分别查 `embeddings → patch_embeddings → projection → weight` (前 3 个在 `_modules`, `weight` 在 `_parameters`), 调用者帧都是 `ViTModel.forward:369` 所以看起来停在同一行; 每次看 `name` 是否在变化即可判别, 真正递归会 name 相同并最终 `RecursionError`。同类自动 wrapper 栈还有 `_wrapped_call_impl → _call_impl`、`merge_with_config_defaults`、`output_capturing`; 它们是一次 `self.encoder(...)` 的调用机制, 不是多次前向。
  - 前向顺序是图像 encoder 先出 latent 再出动作; 只有训练时 action loss 才通过反向传播把梯度传回 encoder (当前 inference_mode/requires_grad=False 无梯度)。`self.encoder`(图像 ViT) 与 `self.action_encoder`(动作历史) 是两个模块; `encode` 是 JEPA 方法(组织 ViT+projector+action_encoder), `encoder` 是内部组件, 不是重复命名。
  - **`DirectSolver.solve` 的零搜索证据与返回契约**: `stats` 初始 `solve_time / get_cost_calls=0.0 / candidate_sequences=0.0`, 再只把 `model.last_direct_diagnostics` 里的 `(int,float)` 转 float 合并; 每次 append `self.timing_history`(无界增长), `timing_summary()` 求均值; 返回 `actions` 先 `.detach().cpu()` 成 `[B,horizon,action_dim]`, 返回字典含 `actions`、`mean=[actions]`、`var=[zeros_like]`、`costs=[]`、`timing=stats`。
  - **`_chain_run(req)` 的缓存不比较 horizon**: 只要 `_CHAIN["out"]` 已存在且 `force=False`、无 `bag/input_npz`, 就直接返回旧缓存 (即使 `req["horizon"]` 变了)。切 horizon 必须传 `force=True` 或新输入路径, 否则会静默返回旧步数结果; 真实输入缺失/模型未就绪抛 RuntimeError (不造合成数据), 成功后同时缓存 `out/ms/res/input_npz`, 并把派生 `manifold6/z7/z_pred7` 清 None。
  - **root `IntentActionActor` 动作头口径**: `goal_intent = goal - current`, `intent_mode=="waypoint"` 时 `/ float(steps_remaining)` 且要求正数; `action_mean(...)` 返回 `forward(...)[0]` = 确定性 `mean`; `forward` 先用 `actor_features` 拼特征 (默认 `four_slot`: `[z,intent,z*intent,prev_act_emb]`; `five_slot` 加零槽; `three_slot` 去乘积项; 有 `skill_enc` 追加技能嵌入), 再 `net` 出 `2*action_dim` 并在最后一维 `chunk(2)` 为 mean/log_std, `log_std.clamp(min_log_std,max_log_std)` 默认 `[-5,2]`. `last_direct_diagnostics` 的 `terminal_latent_error` 是 rollout 后 latent 与 goal 的 L2 均值, 只作诊断, 不是真机毫米误差/任务成功率。

- **`_chain_run` 默认输入/缓存口径**: 默认读 `reports/intact_last_input.npz` (2026-12-18 留档; pixels/goal 真图, action 与 skill_ctx 全 0), 无新 `input_npz/bag` 时复用 `_CHAIN`; `_chain_encode` 只返回 `z_t(192)` 摘要, **不含 action** (看 `_CHAIN["out"]["actions"]` / `reports/intact_chain_last_out.npz`, 默认 horizon=8 形状 `(1,8,8)`). 不能把旧留档输出说成“当前实时场景图像”的动作; `input_fresh` 按 `_CHAIN.ts` 10s 判。
- **root 8D 动作语义**: `intact_l4_current` 的 action_dim=8 = `frameskip(2) × 4D`, 每步 `d0:4` 与 `d4:8` 各为 `[dx,dy,dz,gripper]`, npz 是 z-score 空间 (可超 ±1); 执行前用同源 stats `a_raw=z*std+mean` 再 clip ±1 (v6 参考 `reports/optical_insert_v6_action_stats.json`); scene GoalDiT/SmolVLA 的 8D 是 `dq6+grip+pad`, 两者勿混。
- **`_bus_upstream` 是状态空间记忆总线上游包**: `space_memory_bus.call_hook` 把上游 inputs 注入 HTTP body; debug 手工构造 `{"VEH.5.347":{"z": enc["z"]}}` 传给 `_chain_latent/_chain_intent`, `_upstream_find` 递归找匹配维度向量并优先采用 (`upstream_used=True`, `upstream_node=VEH.5.347`), 但 `_chain_run` 仍可能复用旧 `_CHAIN`。**缓存字段口径**: `_chain_encode/_chain_latent` 返回的 `ms` 是 `_CHAIN` 上次 `_chain_run` 的耗时, 命中缓存不会更新, 所以很大 `ms` 不代表本次接口调用慢; `_chain_latent` 用上游 `z` 覆盖后 `delta_norm` 仍来自缓存 `c["out"]["delta"]` (未用新 z 重算), `aligned` 只检查长度是否 192 不代表语义校验; `input_fresh` 按 `time.time()-_CHAIN["ts"]<10s` 判缓存新旧。
- **`_chain_lora` 是状态/条件透传 + 资产审计, 不是 LoRA 前向**: `u_lora` = 上游 192d 向量 (通常 `VEH.5.436` intent) 或回退 `delta/8`; 检查 `LORA2_ADAPTER`/`LORA2_DIR/weights.pt`/`meta.json` 并返回 `lora2_adapter_found/lora2_weights/lora2_meta`, 但 `applied=False`、`applied_to_runtime` 仍是 `intact_l4_current`。别把 `u_lora` 说成 LoRA ΔW 或模型输出，也别因文件存在就说 LoRA2 已生效。
- **`_chain_manifold` 查到上游 ≠ 消费上游**: 代码 `up_node, up_vec = _upstream_find(req, z192.size)` 之后 `z192` 仍取自 `c["out"]["z_pred"]`（缺则 `z_t`），`up_vec` 未参与任何算子，返回只带 `upstream_node`；审计“上游是否真喂进模型”必须看变量是否进入计算，不能只看 `_upstream_find` 命中。流形节点计算是 `models/intact_fiber_map.json` 的 `z7_morph` 线性 `w@z192+b → z7(7)` + 首拍 `actions[0,:4]` → `WorldModelPredictor` → `z_pred7`/`manifold6`；`trained=True` 只表示权重已加载，`ms` 仍是 `_CHAIN` 缓存耗时。

## 8k. INTACT-Frenet Bishop 标架动画

- `/space/model/intact` 的 Bishop 标架动画读 `reports/frenet_anim.json`（由 `tools/frenet_anim_export.py` 用当前 `reports/intact_frenet.pt` 生成）；静态路由 `/space/reports/frenet_anim.json` 已存在，不新开端口。
- 🔴 重建训练样本映射必须先 vstack 全部文件帧再按 >60mm 切段，并用训练折统计量反标准化；逐文件切段会少 3 个样本（684 vs 687）导致窗口与模型口径错位。
- 页面只展示「真机验证折最佳连续窗口（理想最佳值口径）」的模型 Δ 与真值 Δ 轨迹；不要把 `intact_scene_vit_r` 的实时 `dq6/action_chunk` 和 Frenet 动画混为同一输出。
- 生成命令、窗口选择、页面验收与 `node --check`/像素计数判据见 `references/bishop-frame-frenet-animation.md`（该文件末节另记 550C 自主闭环：从本机 `127.0.0.1:8811/pose` 只读采真机运动段 → 样本不足直接停 → 5 折 XPU 训练 → zero/last_prev 门槛 → 只写 candidate 且训练后还原 live `reports/intact_frenet.pt`）。

## 9. 纪律

- 每次改动都要**同口径 A/B**(同 seed、每臂独立进程) + 零回退验证(`tools/verify_fiber_zero_regression.py`)
- L3 档逐位 hash 不可当判据(CPU bf16 FP 非确定, 已复现 3 次) → 判据用"新代码未进 + 结构不变 + L2 逐位相同"
- 单次评估不作结论: metaworld 布局跨进程漂移 ⇒ 多 seed 多重复

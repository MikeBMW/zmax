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
| feature_layout | **three_slot** (576=3×192, 旧 grammar) | `intent_actor.net.0` 输入维 |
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
`node_intact` 14.3s 出 chunk (8,25)。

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
3. **jepa / module 影子模块必须先清再显式导入**。这是最费时的一条: 仓库根
   `external/INTACT-JEPA/jepa.py` 是旧版(没有 `inverse_actor` 参数), `paper_runtime/jepa.py` 才被 ckpt 的
   `_target_: jepa.JEPA` 期望。`sys.path` 里只要出现仓库根(worker 模块 import 时会自己塞进去), 或
   `sys.modules` 里已经有先导入的 `jepa`/`module`, hydra 就解析到旧类, 报
   `InstantiationException: JEPA.__init__() got an unexpected keyword argument 'inverse_actor'`
   (full_key 可能是 `inverse_actor`, 别被 key 名带偏 —— 真正错的是 JEPA 类)。正确顺序:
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

**现役状态 (以代码为准): worker 路已移除, `start()` 只剩 inproc 一条** —— 但 `available()` 仍以
`external/INTACT-JEPA/.venv/bin/python` **存在**为闸门, 删了 `.venv` 会报“先跑 install.sh”, 而实际推理不走它。
解释器归属排障: `readlink -f /proc/<引擎pid>/exe` 看真用哪个 python; 进程表里**没有** `intact_worker.py` 才是 inproc。

**为什么依赖放 `tools/intact_inproc_libs` 而不是装进 venv** (被问到时的四条口径):
① 不在役 GUI venv(`gui-venv311`) 不可动 —— 往它里装 hydra/lancedb 链极易连锁换 torch/pydantic,
   䆁连既有的 manifold/PyQt/mujoco/YOLO; ② 官方 3.10 与引擎 3.11 **ABI 不兼容**, `site-packages` 不能共享,
   能共享的只有纯 python 的 `paper_runtime/`; ③ 版本本来就在打架(inproc 里 hydra 1.3.8/omegaconf 2.4.0/
   lancedb 0.42.1, 官方 venv 是 1.3.2/2.3.0/0.30.2), 34d9 混装必有一方坏; ④ 245M 一个目录 ⇒ 出问题
   `rm -rf` 即回到干净态, 还能整目录搬到离线机。代价是传递依赖要手工补、两处升级要同步 —— 比弄坏在役 venv 值。
否决“独立 venv 子进程 worker”的硬理由: 断点会停在子进程, 用户要求的是在主进程里逐行单步看模型代码。

**判"模型到底跑没跑"的秒级办法**: 引擎里同一节点 2 秒返回、日志一行 INTACT 都没有 ⇒ 大概率是
`ensure_ready()` 的 early-return, 不是模型慢。把同一个实现函数(`node_intact_dec({...})` 或 `node_intact`)
在进程外单独调一次: 真跑会是 14~16 秒并打出 `u_ff` / `l4_cond` / chunk 形状; 2 秒就是没调用模型。
两条耗时差 5 倍以上, 比读日志快。

权重口径的坑: `task=optical_insert` 期望
`$STABLEWM_HOME/checkpoints/recovery_delta_full_optical_insert_s3072/weights_epoch_5.pt`,
HF 资产包 `INTACT-JEPA/INTACT` 里**没有**这个路径 ⇒ 解包后仍 trained=False。此时别拿 cube 权重冒充
optical_insert(动作维 25 vs 4, 语义不同), 要么找到正式权重, 要么在汇报里写清"cross-task 权重、口径不符"。

## 9. 纪律

- 每次改动都要**同口径 A/B**(同 seed、每臂独立进程) + 零回退验证(`tools/verify_fiber_zero_regression.py`)
- L3 档逐位 hash 不可当判据(CPU bf16 FP 非确定, 已复现 3 次) → 判据用"新代码未进 + 结构不变 + L2 逐位相同"
- 单次评估不作结论: metaworld 布局跨进程漂移 ⇒ 多 seed 多重复

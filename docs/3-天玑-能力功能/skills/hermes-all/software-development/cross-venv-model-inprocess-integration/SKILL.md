---
name: cross-venv-model-inprocess-integration
description: "Use when 外部venv模型要拉进主进程同线程跑 (单线程全跑/单步模型代码), 依赖收敛与影子模块坑。"
version: 1.0.0
author: Hermes Agent
license: MIT
tags: [venv-isolation, inprocess, hydra, dependency-convergence, model-integration, zmax]
metadata:
  hermes:
    tags: [venv-isolation, inprocess, hydra, dependency-convergence, model-integration]
    related_skills: [cross-venv-model-canvas-node, integration-level-audit, layered-capability-stack]
---

# 把外部 venv 的模型拉进主进程 (同进程同线程跑 forward)

## When to Use (何时用)

- 用户要求“单线程把全部节点跑一遍”“模型推理/forward 要在同一个进程里真执行”, 而模型目前在
  **独立常驻 worker**(行式 JSON + npz 的跨 venv 子进程桥)里 —— 子进程里的模型代码永远不在主进程栈上,
  断点进不去、单线程跑批也统计不到。
- 用户明确反对“单独 worker”: “为什么要单独 worker? 要整合, 别单独跑”。
- 反向: 只要你只需要**功能隔离、不在乎同进程**, 仍用子进程桥(见 `cross-venv-model-canvas-node` 的桥协议),
  那是更便宜、更稳的形态。**不要**为了“看起来整合”去动主 venv。

## 核心结论

可做。拦路的是**依赖收敛**和**模块名抢注**, 不是架构不可能。三条铁律:

1. 依赖落 **工程内 vendored 目录**, 不动主 venv (`pip install --target`), 不用 `--upgrade`。
2. 可选的重型传递依赖**打桩**, 不顺藤摸瓜装下去。
3. 模型构建前必须**清掉同名影子模块**并让外部仓库的运行时目录排在 `sys.path` 最前。

## 步骤

### 1. 先建 vendored 依赖目录

```bash
python -m pip install --no-deps --target tools/<m>_inproc_libs \
  hydra-core omegaconf stable_pretraining stable_worldmodel
```

`--no-deps` 是故意的: 让缺什么就暴露什么, 再逐个补, 避免 pip 顺手把 torch/numpy 换版本。

然后用一个**收敛循环**(写进 `tools/<m>_inproc_deps.py`, 可反复跑):

- 在一个子进程里 `sys.path.insert(0, <vendored>)` 后 import 目标模块;
- 抓输出里的 `ModuleNotFoundError: No module named 'x'`;
- 从**外部 venv 的 site-packages** 拷同名目录/文件到 vendored 目录(优先), 拷不到才 `pip install --no-deps`;
- 循环到 import 成功(实测 3~5 轮: `requests_cache → url_normalize → cattrs` 这类)。

> 外部 venv 里的版本必须**整体覆盖** PyPI 版。版本不一致的症状是
> `InstantiationException: Error locating target '<pkg>.backbone.utils.vit_hf'` ——
> 看着像路径/配置问题, 实际是 vendored 包里没有那个符号。

### 2. 可选依赖打桩 (meta_path finder, 不是 sys.modules['x']=None)

数据格式类依赖常牵出一条长链(如 `lancedb → pydantic → overrides → …`), 而推理路径用不到。
做法: 装一个 finder, 对指定前缀返回“空包”模块; 模块级 `__getattr__` 对 dunder 抛 `AttributeError`,
普通属性返回可调用的占位。

**必须避开的坑**: 占位不能对任何属性都返回函数 —— `inspect` 读 `__file__` 时会炸
`AttributeError: 'function' object has no attribute 'endswith'`。dunder 一律抛 `AttributeError`。

### 3. 影子模块纠正 (最隐蔽的一条)

hydra/omegaconf 的 `_target_: jepa.JEPA` 是**按模块名从 `sys.modules` 解析**的。主进程里只要有别的
`jepa` / `module` 先被 import 过, 实例化就用错类, 报:

- `TypeError: JEPA.__init__() got an unexpected keyword argument 'inverse_actor'`
- 或 `ModuleNotFoundError: No module named 'module.X'; 'module' is not a package`

看着像版本不对, 实际是模块被抢。正确顺序(缺一步就复现):

1. `sys.path` 最前只放**外部仓库的运行时子目录**(如 `paper_runtime/`),
   **不要**放外部仓库根(根上常有同名的旧版 `jepa.py`);
2. `sys.modules.pop("jepa", None)`、`sys.modules.pop("module", None)`;
3. 显式 `import module; import jepa` 让正确的那个先进缓存;
4. 再构造/加载模型。

自证两行(打印出来当证据, 不要凭“加载成功”):

```python
print(sys.modules["jepa"].__file__)
assert "inverse_actor" in inspect.signature(sys.modules["jepa"].JEPA.__init__).parameters
```

注意: 外部 worker 脚本被 `importlib` 载入时往往自己会 `chdir` / `sys.path.insert` 到仓库根 ——
**exec_module 之后要再纠一次路径**, 否则前面第 1 步被它撤销。

### 4. 接进主进程的形态 (env 门控, 保留桥做默认)

- adapter 里加显式分支: `ZMAX_<M>_INPROC=1` → 进程内单例 Runtime; 否则走原子进程桥。
- Runtime 进程内**只 load 一次**(~8s), 之后每拍 `act(in_npz, out_npz, horizon)` 在本进程跑。
- `info()` 必须回 `inproc=True` / `worker_alive=False`; 否则“已整合”无法核实。
- 大数组仍走 npz 文件(与桥同格式), 这样两条路径可逐位对比。

## 验收 (五条全过才算整合)

同一 pid · `worker_alive=False` · `trained=True` 且 dims 合理 · 真 chunk(shape 非零、非恒定) ·
`pgrep -f <worker>.py` 为 0。

少一条就是没成。别拿“加载成功”当证据 —— 没跑 forward 的加载只证明 import 通了。

## 会让“整合成功”变成假话的两个缺口

- **权重组件缺文件**(如资产包里没有 `recovery_delta_full_<task>_s3072/weights_epoch_5.pt`)→ 节点静默
  `trained=False` 或退回别的任务权重。报告里必须写成**权重缺口**; 用别的任务权重跑通要标明口径不同,
  不能当成同任务结果。
- **本地 ckpt 目录格式**: 官方加载器接受“文件夹(`config.json` + 恰好一个 `.pt`)”, 否则会把名字当 HF
  repo id 去下载/报 `config.json not found`。

## 坑

| 坑 | 症状 | 修法 |
|---|---|---|
| 顺藤装可选依赖 | 装完一个又缺下一个(lancedb→pydantic→…), 几十分钟 | 只对推理真实用到的打桩, 其余 meta_path 占位 |
| 打桩占位返回函数 | `inspect` 报 `'function' object has no attribute 'endswith'` | dunder 抛 `AttributeError`, 其余再返回占位 |
| PyPI 版与外部 venv 版混用 | `Error locating target '<pkg>.xxx'` | 用外部 venv 的包整体覆盖 vendored 目录 |
| 仓库根进了 sys.path | 命中旧版 `jepa.py` → `inverse_actor` 不存在 | 只放运行时子目录; exec_module 后再纠一次 |
| 以为“模块名相同就是同一个” | hydra 报关键字不认识 | 先 pop 再显式 import, 打印 `__file__` 自证 |
| 整合完还留着 worker | 双份推理/双份显存 | 验收加 `pgrep -f <worker>.py` == 0 |

> 完整可抄骨架(依赖收敛循环 + 桩 finder + 单例 Runtime + 门控分支): `references/inproc-bootstrap.md`

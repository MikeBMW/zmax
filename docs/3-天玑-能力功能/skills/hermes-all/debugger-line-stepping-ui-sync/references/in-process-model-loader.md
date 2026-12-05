# 让外部 venv 的模型在**本进程**里跑 (为了单步能覆盖模型代码)

## 何时用
用户要求「这个模型要放进工程里, 不要单独 worker, 单线程一起跑」, 或要求「单步要能进 policies/ 的算法代码」。
子进程桥里的模型代码, 调试器永远停不到 → 只能把模型拉进本进程。

## 铁律: 不改引擎 venv 本体

依赖装进一个**目录**, 运行时加 `sys.path`:
```bash
<engine-python> -m pip install --no-deps --target tools/<model>_inproc_libs \
    hydra-core omegaconf stable_pretraining stable_worldmodel
```
然后写一个 `tools/<model>_inproc.py` 提供 `get_runtime()` 单例, 用 env 门控 (`ZMAX_<MODEL>_INPROC=1`),
不设就走原来的 worker 路径 —— 两种形态都要能跑。

## 依赖收敛: 写循环, 不要手工一个个装
反复 import 目标模块 → 抓 `ModuleNotFoundError: No module named 'X'` → 从外部 venv 的
`site-packages/X` 整目录拷到目标目录 → 再试, 直到 import 通过 (实测 40 轮内收敛)。
外部 venv 里也没有的包才 `pip install --no-deps --target`。

**版本必须对齐外部仓库那份, 别用 PyPI 最新。** 实测 PyPI 的 `stable_pretraining` 没有
`backbone.utils.vit_hf` → hydra 报 `InstantiationException: Error locating target`。

## 可选重依赖: meta_path 桩
只被数据格式模块用到的包 (如 `lancedb`) 直接打桩, 不要为它拖 pydantic/requests_cache 一整条链。
桩必须是**包**: `ModuleSpec(..., is_package=True)` + `create_module` 里 `m.__path__ = []`,
`__getattr__` 只对非 dunder 返回万能对象 (dunder 抛 `AttributeError`, 否则 `inspect` 会炸
`'function' object has no attribute 'endswith'`)。

## 影子模块: hydra `_target_` 命中错的那个类 (最隐蔽)
症状: `InstantiationException: Error in call to target 'jepa.JEPA': TypeError("JEPA.__init__() got an
unexpected keyword argument 'inverse_actor'")` —— 但 `import jepa` 出来的类签名里明明有这参数。
机制: hydra 走 `import_module("jepa")` → 命中 `sys.modules` 里**先前导入的那份**(仓库根的老版);
`module.InverseTransitionActor` 同理(引擎里可能已有叫 `module` 的非包模块)。
修法 (顺序别变):
1. `sys.path` 里**移除仓库根**, 运行时目录 (如 `paper_runtime/`) 放最前;
2. `sys.modules.pop("jepa")` / `pop("module")`;
3. **显式** `import jepa` / `import module` 让新路径的版本先进 `sys.modules`, 再调 `load_pretrained`。
   外部 worker 脚本 exec 时可能又把仓库根塞回 `sys.path` → **exec 之后再纠一次**。

## 复用自己的 worker 类, 不重写推理
```python
spec = importlib.util.spec_from_file_location("<m>_worker_inproc", WORKER)
w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
rt = w.Runtime(repo=..., ckpt=..., task=..., hf_repo=..., hf_rev=..., runtime_kind=...)
rt.load();  rt.act(in_npz, out_npz, horizon)   # 和 worker 里完全同一条代码
```

## 权重路径要求 (与桥相同)
`load_pretrained` 要**文件夹**格式: `checkpoints/<名>/` 下 `config.json` + 恰好一个 `weights.pt`。
给一个裸 `.pt` 会报 `FileNotFoundError: config.json not found in <dir>`;
资产包里缺该任务目录时会在解包后报 `找不到 .../weights_epoch_*.pt` —— 那是**口径问题不是代码问题**,
要么换实测能加载的权重并明确标注跨任务, 要么先训练。

## 验收三条 (缺一不可)
1. `load()` → `trained=True` + `dims` 非空;
2. `act()` → `actions` 形状对、非全零;
3. `os.getpid()` 与调用方相同 **且** 进程表里没有 `<model>_worker.py`; 适配器 `info()` 里加 `inproc / worker_alive` 字段。

再补一条硬证据: 用 `sys.settrace` 数算法目录 (`policies/`, `paper_runtime/`) 的执行行数 (见 SKILL.md 对应条目)。

## 用户说「不早就让你删掉 worker 子进程了么」= 不要门控, 只留进程内
验证通过后别再留"env 开关 + 回退 worker"两条路 (用户会认为你根本没删):
1. `start()` 只剩进程内分支: `from tools.<model>_inproc import get_runtime` → `rt.load()` → 填 `trained/dims/reason`;
   失败就 `return False` 并写 `reason`, **不 fallback 子进程**。
2. 删掉 `import subprocess` 与所有 `Popen`; `self.proc` 字段留着(兼容旧读取)但恒为 None;
   `close()` 里对 proc 的判断留空壳即可。
3. `get_action()` 开头 `if self._rt is None: self.start()`, 然后只走 `self._rt.act(in, out, horizon)`;
   旧的 `_rpc` 行协议函数可以留着不用, 但不能再被调用。
4. 验收要扫 `/proc` 的 argv 精确匹配, **不要用 `pgrep -af <model>_worker.py`**: 命令行里包含该文件名的
   shell/python 进程会被自己匹配到, 报出"还有 3 个 worker"的假阳性。
   ```python
   [pid for pid in os.listdir('/proc') if pid.isdigit()
    and any(a.endswith(b'<model>_worker.py') for a in open('/proc/%s/cmdline'%pid,'rb').read().split(b'\0'))]
   ```
   判据: 该列表为空 且 `os.getpid()` 与调用方一致 且 `trained=True` + `chunk_shape` 有真值。
5. worker 脚本文件**要留着** —— 它只是 `Runtime` 类的来源(被 importlib 读进来当模块), 不是子进程。
   汇报时讲清这一点, 否则用户看到文件还在会以为没删。

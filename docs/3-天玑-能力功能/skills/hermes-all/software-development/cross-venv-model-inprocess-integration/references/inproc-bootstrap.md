# 进程内 bootstrap 骨架 (可抄)

目标: 主进程里加载外部 venv 的模型并跑 forward, 不改主 venv, 不启子进程。
三块: 依赖收敛循环、可选依赖打桩、影子模块纠正后取单例。

## 1. 依赖收敛循环 (`tools/<m>_inproc_deps.py`)

```python
import os, shutil, subprocess, sys, textwrap

TARGET = f"{REPO}/tools/<m>_inproc_libs"
SRC    = f"{REPO}/external/<REPO_EXT>/.venv/lib/python3.10/site-packages"
PY     = f"{REPO}/<main_venv>/bin/python"

PROBE = textwrap.dedent(f'''
    import sys
    sys.path.insert(0, "{TARGET}")
    import <target_module>          # 例: stable_pretraining.backbone.utils
    print("OK", <target_module>.__file__)
''')

for i in range(40):
    r = subprocess.run([PY, "-c", PROBE], capture_output=True, text=True)
    if r.returncode == 0:
        print("收敛成功:", r.stdout.strip().splitlines()[-1]); break
    out = r.stdout + r.stderr
    miss = next((ln.split("'")[1] for ln in out.splitlines()
                 if "ModuleNotFoundError: No module named" in ln), None)
    if not miss:
        print("不是缺模块问题:\n", out[-800:]); raise SystemExit(2)
    top = miss.split(".")[0]
    src = os.path.join(SRC, top)
    if os.path.exists(src):                     # 优先拿外部 venv 里同版本
        dst = os.path.join(TARGET, top)
        if os.path.isdir(src): shutil.copytree(src, dst, dirs_exist_ok=True)
        else: shutil.copy2(src, dst)
        print(f"[{i}] 拷 {top}")
    else:
        subprocess.run([PY, "-m", "pip", "install", "--no-deps",
                        "--target", TARGET, top], check=True)
        print(f"[{i}] pip 装 {top}")
```

要点: 每次都在**子进程**里探(避免污染当前进程的 `sys.modules`); 拷的是纯 python 包,
不覆盖 torch/numpy/pandas。

## 2. 可选依赖打桩

```python
class _Any:
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return _Any()
    def __getattr__(self, n): return _Any()
    def __getitem__(self, k): return _Any()

class _StubMod(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):          # 关键: dunder 必须抛, 否则 inspect 炸
            raise AttributeError(name)
        return _Any()

class _StubFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    PREFIXES = ("lancedb",)                # 只打桩推理用不到的重依赖
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == p or fullname.startswith(p + ".") for p in self.PREFIXES):
            return importlib.machinery.ModuleSpec(fullname, self, is_package=True)
        return None
    def create_module(self, spec):
        m = _StubMod(spec.name); m.__path__ = []; return m
    def exec_module(self, module): pass

sys.meta_path.insert(0, _StubFinder())
```

## 3. 单例 Runtime + 影子模块纠正

```python
def get_runtime(ckpt=None, task=None, device="cuda"):
    global _rt
    if _rt is not None:
        return _rt

    sys.path.insert(0, LIBS)                 # vendored 依赖
    sys.path.insert(0, PAPER)                # 只加运行时子目录, 不加仓库根
    while REPO_EXT in sys.path:              # 保险: 谁的旧路径都可能在这
        sys.path.remove(REPO_EXT)

    spec = importlib.util.spec_from_file_location("<m>_worker_inproc", WORKER)
    w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)

    # worker 自己可能 chdir / 加仓库根 → 再纠一次
    while REPO_EXT in sys.path:
        sys.path.remove(REPO_EXT)
    sys.path.insert(0, PAPER)

    # 影子模块: 必须 pop 再显式 import, 否则 hydra 命中错的那个
    sys.modules.pop("module", None); import module   # noqa: F401
    sys.modules.pop("jepa", None);   import jepa     # noqa: F401

    rt = w.Runtime(repo=REPO_EXT, ckpt=ckpt or os.environ.get("<M>_POLICY"),
                   task=task or os.environ.get("<M>_TASK"),
                   hf_repo=..., hf_rev=..., device=device,
                   runtime_kind=os.environ.get("<M>_RUNTIME", "root"))
    rt.load()
    _rt = rt
    return rt
```

自证 (贴进报告):

```python
print(sys.modules["jepa"].__file__)
assert "inverse_actor" in inspect.signature(sys.modules["jepa"].JEPA.__init__).parameters
print("trained=", rt.trained, "dims=", rt.dims, "pid=", os.getpid())
```

## 4. adapter 门控分支 (桥保持默认)

```python
if os.environ.get("ZMAX_<M>_INPROC") in ("1", "true", "yes"):
    sys.path.insert(0, project_root)
    from tools.<m>_inproc import get_runtime
    rt = get_runtime(ckpt=self.ckpt, task=self.task, device=self.device or "cuda")
    self._rt = rt
    self.trained = bool(rt.trained)
    self.dims = dict(rt.dims or {})
    self.reason = getattr(rt, "reason", None)
    return True
# get_action 里:
if getattr(self, "_rt", None) is not None:
    diag = self._rt.act(fin, fout, int(horizon)) or {}   # 同进程, 同线程
    actions = np.load(fout)["actions"]
    return actions, {**diag, "trained": 1.0, "inproc": 1.0}
```

验收: 同 pid / `worker_alive=False` / 真 chunk / `pgrep -f <worker>.py` == 0。

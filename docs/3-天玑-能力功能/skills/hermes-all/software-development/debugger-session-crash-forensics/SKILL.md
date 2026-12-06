---
name: debugger-session-crash-forensics
description: Use when 调试会话无声退出/卡死，需定责到 pydevd、torch 还是节点本身。
---

# 调试会话崩溃取证与守卫

## When to Use

- 在 VSCode / debugpy 下单步时，会话“整个退出了”，控制台**没有 Python traceback**。
- 单步卡在某个节点不再前进，但同一命令不带调试器能跑完。
- 需要给“每个节点/函数”加断点，又不想把命令行跑法弄卡。

## 1. 先取证，不要猜

```python
# debuggee 入口装（追加模式，不覆盖历史）
import faulthandler, sys
faulthandler.enable(open('/tmp/fatal.log', 'a'))
```

```bash
N=$(grep -an "Fatal Python error" /tmp/fatal.log | tail -1 | cut -d: -f1)
awk -v s=$N 'NR>=s && NR<=s+150' /tmp/fatal.log | grep -a 'File "/abs/path/to/your/project'
```

pydevd 自己的帧全是噪音；**最深的项目帧**才定责。典型判据：栈底是 `pydevd_*` 且用户帧里出现 `torch._C` / 模型 `forward` ⇒ 调试器 + 原生扩展冲突；若用户帧里是业务代码且无 torch ⇒ 是逻辑 hang。

## 2. 调试器 + torch/native 扩展 = abort，用“入口白名单”而不是靠 tracer 开关

- 症状固定：`Fatal Python error: Aborted`，无 traceback，进程直接死。
- 别指望 `sys.settrace(None)` / `PYDEVD_USE_CYTHON=NO` / 单线程环境变量能救；它们降低概率但不消除。
- 可靠做法：在**每一条进入重模型库的路径**上加 env 守卫 early-return，调试会话下跳过该推理，真推理走命令行：
  ```python
  _dbg = ("pydevd" in sys.modules) or os.environ.get("DBG_SESSION") == "1"
  if _dbg and os.environ.get("MODEL_UNDER_DBG", "skip") == "skip":
      return <空结果对象>   # 必须字段齐全，否则下游 AttributeError 掩盖真因
  ```
- **判定别单靠 `sys.gettrace()`**：VSCode 下它可能是 `None`，守卫会静默失效。用 env（launch 配置里写死）+ `"pydevd" in sys.modules` 双条件。
- 一个模型服务通常有**多个入口**（load/ensure_ready、run_once、step、各节点 impl、worker 适配层），截一个不等于截全部；每发现一个新节点崩，就去 grep 它的 impl 调的是哪个入口。
- 验收：`--only <该节点>` + 调试 env 跑一次，必须看到 skip 日志且耗时为 0.0xs；不能只看“没崩”。

## 3. 加守卫时两种典型错误

1. **插错函数**：用“`def` 后第一个 `"""`”算插入位置，多行 docstring/嵌套引号会让你落到别的函数体里——编译照过、路径照崩。改用具名锚点：目标函数体内一行唯一语句（如 `if x is not None:`）的上方；插完用 py_compile + 一次定向运行双证。
2. **断点不带守卫**：直接插 `debugpy.breakpoint()`，在命令行跑（没调试器）时它会去连调试端口而阻塞。统一插带守卫的一行：
   ```python
   import sys as _zs; ("pydevd" in _zs.modules) and __import__("debugpy").breakpoint()
   ```

## 4. 批量给“真实现”加断点（不停在统一分发层）

用户要看的是每个单元自己的算法代码，不是调度器里的 `ctx = {...}`。做法：

1. 从注册表取出每个实现的函数对象，用 `__code__` 的 `co_filename`/`co_firstlineno` 定位（别按名字猜，名字会重名撞出成百上千个）。
2. 用 AST 找到函数体第一条语句的 `lineno`，在其前插上面那行守卫断点，并打上可检索标记（如 `# INJECT`）。
3. 必须可 revert：读标记删行 + 回写，跑 `compileall` 目标目录确认 0 错误。
4. 另一个可选层是调度入口处的 env 开关（每个节点停一次）；两层只能留一层，否则要点两次才过一个节点。

## 5. VSCode 侧固定配置

- `"subProcess": false`：默认会 attach 子进程，把主会话带崩。
- `"justMyCode": true`：不逐行跟第三方库。
- 断点还存在 workspace sqlite（`~/.config/Code/User/workspaceStorage/*/state.vscdb` 的 `debug.breakpoint`）；删代码里的 `breakpoint()` 不清表 = 旧断点照停。

## 6. 卡住 ≠ 崩：先查是不是在等

轮询外部信号（队列、状态文件、模型调用计数）的节点会干等几百秒。给这类等待一律加 env 上限（如 `WAIT_CAP_S`），无头/调试跑时设小值；不要用“超时杀进程”当成修好。

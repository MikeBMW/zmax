# 让 callstack 看见整条流水线（嵌套钩子链）

适用：用户要求「每轮都完整走过 N 个节点，callstack 里看到全局调用关系 / 至少 N 层」。
平铺循环永远只有 1 层，必须把「调用」写成「嵌套」。

## 结构

```python
def node_01_data(run, i=1):
    run(i)                       # 本节点干活
    return node_02_mode(run, 2)  # 不返回，直接进下一层 ⇒ 栈 = N 层
```

- 只有最后一层 `return i`。栈深 = N 个钩子 + 入口 + 单节点执行函数（实测 86 节点 → 88~92 层）。
- 入口形如 `ENTRY(run, 1)`；`run(i)` 由调用方注入（执行节点真实逻辑、画布高亮、护栏全在它里面）。

## 生成：必须是真实文件

`exec("def node_01_...")` 能跑，但 VSCode 栈里显示 `<string>`，**点不进源码、无法下断点**。
用生成脚本从画布顺序写出真实文件（例：`tools/gen_ss86_hooks.py` → `tools/ss86_hooks.py`），并在入口里优先 import 它，
失败才回退到 exec。

**名字清洗（必踩坑）**：节点名里有 emoji、`·`、全角括号、`⑥`、`-`。
- `ch.isalnum()` 对 `⑥`、全角字母返回 True，但它们不是合法标识符字符；`-` 直接破坏 `def`。
- 正确过滤：`ch if ((ch.isascii() and ch.isalnum()) or ch == "_" or 0x4e00 <= ch <= 0x9fff) else "_"`，
  再 `strip("_")`、截断到 ~16 字，最后拼 `node_%02d_%s`。
- 生成后必须 `python -m py_compile <hooks>.py`；不编译就会在跑到最后一层时抛 `SyntaxError`（前面看着都正常）。

## 自证栈深

不要“我觉得有 86 层”，在最后一层逐帧数：
```python
names, f = [], sys._getframe(0)
while f:
    names.append(f.f_code.co_name); f = f.f_back
print(len(names), sum(n.startswith("node_") for n in names))
```
输出应形如 `88 86`，并把首尾帧名打给用户看（`node_01_…` 在最底，`node_86_…` 在栈顶）。

## 断点与命名

- 把断点写在钩子文件的每个 `def node_XX_…` 行，面板按编号+节点名列出，用户自己勾选要停哪个。
- 默认**全部 `enabled:false`**（用户口径：「我点击运行后可以自己选择打开」），另加 1 条开启的「下发前」断点，共 N+1 条；
  写完把条数报出来（`86 节点断点 + 1 = 87`）并提醒 `Developer: Reload Window` 才进面板。
- 用户说「停在第一节点和第 86 节点」时再只开这两条；不要再问一遍，按最新口径改。
- 节点顺序变了要**重新生成**钩子文件，否则名字/编号与实际执行不对应（用户会拿它当“节点名单”核）。

## 断点位置决定栈深（容易被忽略）

停在哪个函数，就只能看见它的**祖先**。下发控制指令那行必须在最深层（`i == len(seq)` 的 `step()` 内），
停住时才是 `node_01…node_86 + main`；写到外层 ramp 循环里，栈只有 `main → dispatch` 两层，用户会回
「callstack 看不到前面的节点」。
- 实测踩过两轮：先为「点继续马上看到手臂动」把下发提到外层，结果栈塌成 2 层；最后改回「下发写在最深层」并
  在回复里说清“动作在本轮 N 节点跑完之后”。**两条冲突时以栈深为先。**

## 把一拍流水线绑到一次外部动作

要“每推进 1cm 跑一整轮 N 节点”这类闭环：外层按动作量 `for cm in range(N): chain(1)`，
**动作下发写在链的最深层**（`i == len(seq)` 分支里），这样断点停在它前面时栈是全链的：
```python
def step_ramp(i):
    step(i)                                     # 跑本节点真逻辑
    if i == len(seq) and fn is not None:        # 最后一层才动
        cm["n"] += 1
        e = advance(fn, cm["n"])                # ← 断点：下发控制指令前，栈深 N+6
        print("📈 第 %d/%d 厘米 · 栈深 %d" % (cm["n"], total, stat["depth"]))
```
- 被执行器限幅的动作（每拍最多 ~6mm）要**循环补拍到达目标**，否则用户会看到“说好 10mm 只走了 6mm”；
  补拍循环封在一个函数里，对外仍是一次调用 ⇒ 断点每周期只命中一次。

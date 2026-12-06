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
- 默认只启用第一个和最后一个（用户口径常是“停在第一节点和第 86 节点”），其余批量写入但 `enabled:false`。
- 节点顺序变了要**重新生成**钩子文件，否则名字/编号与实际执行不对应（用户会拿它当“节点名单”核）。

## 把一拍流水线绑到一次外部动作

要“每推进 1cm 跑一整轮 N 节点”这类闭环：外层按动作量循环，内层调 `chain(1)`；动作量在每次内层结束后累加，
并打印 `第 k/N 厘米 · 成功 X · 栈深 M`。注意被执行器限幅的动作（如每拍最多 ~6mm）要**循环补拍到达目标**，
否则用户会看到“说好 10mm 只走了 6mm”。

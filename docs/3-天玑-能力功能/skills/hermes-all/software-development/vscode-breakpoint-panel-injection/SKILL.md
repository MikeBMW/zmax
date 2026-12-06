---
name: vscode-breakpoint-panel-injection
description: Use when 断点要出现在 VSCode 面板/按名字选中，或 callstack 看不到完整调用链。
trigger: breakpoints 不显示 / 函数断点 / 断点名看不清 / callstack 只有一层 / launch.json 被改掉
---

# 把断点写进 VSCode 面板 + 让 callstack 显示全链

## When to Use

- 断点已经写进库了，但 BREAKPOINTS 面板空白
- 面板里只显示 `file.py:行号`，分不出是哪个节点/函数
- 停住时 callstack 只有一层，要看完整 N 层调用链
- `.vscode/launch.json` 里的调试配置莫名消失、env 丢了

一键写库（不用手改 sqlite）：`scripts/write_breakpoints.py`。

## 第 0 步（最容易漏）：确认 Python 扩展真的激活了

「断点不显示 / F5 按下去毫无反应 / 只打了个转」先别动断点库——先查扩展是否激活：

```
L=$(ls -td ~/.config/Code/logs/*/window* | head -1)
grep -a "ms-python.python" "$L/exthost/exthost.log" | tail -3
```

看到 `Not activating extension 'ms-python.python': Timed out while searching for
'workspaceContains' pattern` 就是根因：工作区太大（venv、数据集、权重、`.git`），
VSCode 启动扫描超时后**直接放弃激活 Python 扩展**。此时没有调试器可用，
写多少断点都不会命中，面板也只会显示旧内容。

修法：在工程 `.vscode/settings.json` 加排除项，重启 VSCode，再确认日志变成
`ExtensionService#_doActivateExtension ms-python.python … activationEvent: 'onLanguage…'`。

```json
{"search.exclude": {"**/.git": true, "**/gui-venv*": true, "**/venv*": true,
  "**/zmax_data": true, "**/outputs": true, "**/datasets": true, "**/external": true,
  "**/__pycache__": true, "**/*.pt": true, "**/*.safetensors": true, "**/*.mp4": true},
 "files.watcherExclude": {"**/zmax_data/**": true, "**/outputs/**": true,
  "**/datasets/**": true, "**/gui-venv*/**": true, "**/.git/objects/**": true,
  "**/external/**": true}}
```

判据：日志里出现 `_doActivateExtension ms-python.python`。只有这一步通了，后面的写库流程才有意义。

两条独立判据都要看，别只看日志：① exthost 日志有 `_doActivateExtension ms-python.python`；
② 窗口底栏**不再**显示 `Python extension loading…`。底栏还在 loading 时发 F5 零效果 ——
进程表里不会出现 debugpy，断点一个都不命中，而你会误判为“断点写错了”。
改完 `search.exclude` 必须**整窗重启**才重新触发一次工作区扫描；只 reload 配置不重扫。

## 铁律：VSCode 运行中写断点库 = 必定被覆盖

断点表在 VSCode 进程内存里，退出/重载时用它覆盖磁盘。因此**唯一可靠流程**：

```
1) pkill -TERM -f "/usr/share/code/code"; 等进程归零（必要时 -KILL）
2) 写 state.vscdb（断点表）
3) 重新启动 VSCode 打开目标目录
4) 回读库里条数，确认没被启动过程覆盖
```

运行中改库、然后让用户 Reload Window 十有八九看不到——不要再重复这条路。

## 写哪个目录

`~/.config/Code/User/workspaceStorage/<hash>/state.vscdb`，**每个文件夹一个 hash**。
认目录：`<hash>/workspace.json` 的 `folder` 等于目标路径才是当前窗口。
认错典型症状：库里明明写了 N 条，面板空的（写进的是另一个窗口/空窗口）。
批量写所有 hash 目录是安全的兜底做法。

## 两种断点的键与格式

`ItemTable(key, value)`，value 是 JSON 字符串：

- 文件断点 `debug.breakpoint`（新版扁平格式，1 基行号）：
  ```json
  [{"id":"<uuid>","enabled":true,
    "uri":{"$mid":1,"fsPath":"/abs/f.py","external":"file:///abs/f.py",
           "path":"/abs/f.py","scheme":"file"},
    "lineNumber":73}]
  ```
  写成 `{"location":{"uri":…,"range":{…}}}` 的旧格式在这个版本**不显示**。
- 函数断点 `debug.functionbreakpoint`（面板直接显示函数名，最省事的分辨办法）：
  ```json
  [{"id":"<uuid>","name":"node_01_数据源","enabled":false,
    "condition":"","hitCondition":"","logMessage":""}]
  ```
  函数断点只能命中真实模块级函数；`exec` 生成的匿名体命不中。

## 让 86 个节点各有可辨识的断点名

把钩子写成**真实函数文件**（如 `tools/ss86_hooks.py`：`def node_01_…(run, i=1)` 逐层调用下一个），
再对每个函数写一条函数断点 → 面板列出 86 条节点名，用户自己勾。
副作用是白送的：callstack 每层都有源码行，点栈帧能跳到实现代码，不再是 `<string>`。

要求「只有一个断点」时就只留 1 条 enabled，其余全部 `enabled:false`；同时把代码里任何
`breakpoint()`/`debugpy.breakpoint()` 的守卫默认关掉（如 `ZMAX_BP_NODES=none`），否则会有隐式停点，用户会说「怎么又停在这」。

## callstack 要有 N 层：指令必须在最深层发出

嵌套调用链只能保证「停在第 k 层时看到 1..k」。要让用户在一次停顿时看到**全部** N 层，
那条会触发断点的语句（下发动作/发 HTTP）必须放在第 N 个节点的函数体内或返回前，
而不是在循环里先发。改完实测栈深（打印 `len(inspect.stack())` 或 py-spy），别口头保证。

## 调试器里模型节点「真实跑」的最小做法

pydevd + torch 会 `Fatal Python error: Aborted`。要让模型帧出现在栈里又不崩：
用**噪声权重影子模型**——同接口、真 torch 前向、随机权重落盘（`noise_ckpt.pt`）。
函数命名成能看懂的入口（如 `intact_model_inference`），函数断点打它，面板就显示这个名字。

## 保护 launch.json

工具化改写会把 `.vscode/launch.json` 整份重写（配置、env 全丢）。恢复后：
`cp launch.json launch.json.bak_$(date +%H%M) && chmod 444 launch.json`，再被写会报错而不是静默丢。
要改时临时 `chmod 644`，改完改回 444。

## 先确认起的是哪个配置

「卡住 / 断点不命中」先看真实入口：`sudo py-spy dump --pid <debuggee>`，栈第一行就是配置指向的程序
（曾出现用户以为在跑单步，其实是 `start.py → 某个循环脚本`）。别在错配置上改代码。

**找对 pid**：VSCode 的调试进程是两层——`debugpy` 启动器是父进程，真正的 debuggee 是它的子进程。
对父进程 dump 只能看到 adapter。取子进程：

```
LAUNCHER=$(ps -eo pid,args | grep -E "debugpy.*ss_backend_run|debugpy" | grep -v grep | awk '{print $1}' | head -1)
pgrep -P $LAUNCHER        # 这个 pid 才是 debuggee
sudo py-spy dump --pid $(pgrep -P $LAUNCHER | head -1)
```

## 让调试会话真正跑起来（用户已授权时）

用户说「你自己运行 vscode，我看着」时，按键是唯一入口（没有 CLI 能启动调试会话），但要按对：

```bash
export DISPLAY=:0
W=$(xdotool search --name "Visual Studio Code" | head -1)
xdotool windowactivate --sync $W      # 先激活窗口
xdotool key F5                        # 全局按键 (XTEST)
```

- 🔴 `xdotool key --window $W F5` 用的是 XSendEvent，**Electron 直接忽略** ⇒ 按了没反应、进程列表里永远没有 debugpy。必须先 windowactivate 再发**全局**键。
- 发键要用户**显式授权**（「发一次 F5」），只发键不碰鼠标、不改窗口几何；未授权时让用户自己按。
- 判定是否真起来了：`ps -eo pid,args | grep -E "debugpy|ss_backend_run"` 出现**两个**进程（launcher + debuggee），再 `pgrep -P <launcher>` 拿 debuggee 的 pid。
- 刚启动的窗口可能用**新的 workspaceStorage hash**：先写的断点不在这个窗口里。写完先回读最近修改的那个 `state.vscdb`，面板条数对不上就补写。

**重启 VSCode / 杀后台进程时别把自己杀了**：命令串里含 pattern 时 `kill $(pgrep -f pattern)` 会匹配到正在执行
这条命令的 shell 自身 ⇒ 工具调用直接 exit -9/-15 、无输出，看起来像“命令无故中断”（Debugger 也一并被杀）。
用 pidfile：脚本里 `setsid <cmd> & echo $! > /tmp/x.pid`，停止时 `kill -9 "$(cat /tmp/x.pid)"`；
或把启停写成脚本文件再 `bash 脚本`（脚本自己的命令行不含 pattern）。`pgrep -f "[r]2r_…"` 的方括号技巧
只在**命令行不含原字符串**时成立，别把它当万用。

**别的代码级停点会抢走本次停顿**：调试器挂上后，某些模块自带「每技能停一次」的自动 `breakpoint()`（守卫默认开）。
表现为停在完全无关的文件（实测停在原子技能的 `corridor_dbg`），用户以为断点没设上。
排查：看到 PAUSED 但不在目标文件 ⇒ 在停住位置往上读几帧，找到那个停点的守卫 env，然后在 launch env 里关掉它
（例 `ZMAX_CORRIDOR_BREAK_FIRST=0`、`ZMAX_BP_NODES=none`），只保留目标那一条。

## 面板永远不显示算法帧时：把栈打到终端

新版 VSCode 的 CALL STACK 没有 “Show All Frames” 菜单，库帧按 `justMyCode` 过滤；用户说
「callstack 全是 node，算法/policies 一个都没有」时，不要在 UI 上解释，直接给证据：
在断点函数里加一段 dump（env 开关控制），命中即把 `inspect.stack()` 逐行写 stderr：

```python
def _zmax_bp(tag):
    import os, sys, inspect
    if os.environ.get("ZMAX_CALLSTACK_DUMP", "0") == "1":
        fr = inspect.stack()[1:]
        sys.stderr.write("\n==== CALL STACK @ %s (%d 帧) ====\n" % (tag, len(fr)))
        for i, f in enumerate(fr):
            sys.stderr.write("%02d  %-38s %s:%d\n" % (i, f.function, f.filename.split("/")[-1], f.lineno))
    if "pydevd" in sys.modules and os.environ.get("ZMAX_BP_INTACT", "1") == "1":
        breakpoint()
```

要点：dump 部分不依赖 pydevd，命令行也能跑（用来先自证帧存在）；`breakpoint()` 部分才要求调试器。
把 `ZMAX_CALLSTACK_DUMP=1` 写进 launch 配置的 env，用户 F5 后终端直接出现完整帧列。

**算法帧在哪个分支**要说清楚：一条链里 L4 模型节点与执行器/流形引擎不在同一路径，
模型停在 node_32 时栈里不可能有流形帧；流形/执行器帧出现在最深层（推进动作那一刻）。
想停在某算法内部，就在它的真实函数首行放断点（例：`cpm11.py::predict_hamiltonian_flow`
第一行），并在 launch env 里关掉其它停点，否则用户会先撞到别的断点，以为「没设上」。

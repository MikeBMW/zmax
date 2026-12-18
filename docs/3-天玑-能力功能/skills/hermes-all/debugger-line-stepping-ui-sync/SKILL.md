---
name: debugger-line-stepping-ui-sync
description: "Use when 用户要 VSCode 逐行单步(一秒一行)并同时看运行时界面跟着走。"
---

# 用 IDE 调试器逐行单步, 运行时界面同步跟随

## 何时用
- "vscode 单步, 一秒一行, 我要同时看着代码运行和对应的模块运行"。
- 不是断点驱动 (F5 到断点就停), 也不是节点级 for 循环打日志 —— 要的是**每行停 1 秒**且**界面同步跳到对应对象**。

## 做法 (五步)
1. **先把要跑的东西写成一个驱动脚本**, 不是 GUI。脚本按业务顺序读清单 (如画布的 `exec.order`/`exec.names`),
   逐个调**真实的派发入口** (`runtime.execute_node_logic(mod, node)` 这类), 不另写仿制实现;
   `mod` 用只带 `_log()` / `_trace_nodes` 的桩对象就够。
2. **界面联动放在驱动里, 不放界面里**: 执行某对象前一行, 往界面已有的命令通道写一条 `ping <对象名>`
   (Z-MAX 控制台是 `/tmp/zmax_nav_cmd` 的 `ss_ping`, 动词与匹配规则见技能 zmax-console 里的
   「窗口几何 + 命令通道」参考文件)。
   界面侧只需"跳视口 + 高亮", **不要用会弹窗的动词** (双击类会打断调试对话)。
3. **断点打在驱动循环头** (如 `for i, (nid, nm) in enumerate(...)`), 启动调试后 `xdotool key F10; sleep 1`
   循环推进 (F10 = step over = 一行一秒)。一个对象约 10 行 ⇒ ~10 s/对象, 先把这个 ETA 报给用户。
4. **停止条件 = 日志判据 + 外部停止通道 + 上限, 三者缺一不可**: 驱动每行落日志到 `/tmp/xxx.log`,
   收尾标记自动退; 但**用户必须能在任何时刻停掉它** —— 自驱循环一律走
   `/home/ubuntu/zmax/tools/ss_step_f10.sh <log> <收尾串> <vscode窗id> <最大步数>`,
   停 = `touch /tmp/ss_step.stop` (一拍内退出), 同时留步数上限防死循环。
   为什么: 工具调用期间 CLI 没有提示符、不读键盘, 用户唯一能碰到的入口就是文件/信号。
5. **验收双日志对得上**: 终端 `[nn/N] ID ✅ 名称 key=... 耗时` 与界面 `🧿 ping: ... → 命中` 时间戳相邻。

> 通用版步进器随技能发: `scripts/ss_step_f10.sh`(焦点守卫 + 停止文件 + 每拍计数的最终版)。
> 拷到项目 `tools/` 下直接用, 或 `bash <技能目录>/scripts/ss_step_f10.sh <log> <收尾串> <窗口id> <最大拍数>`。

## 路线二: 在真实 GUI 进程里逐行 (断点路线) — 先讲清互斥

单线程 Qt 应用(如 Z-MAX 控制台)里，**断点一停整窗冻结**: 不重绘、不吃鼠标、画布文字定格在暂停前那一帧。
所以「代码逐行」与「运行中界面可调节 / 画布高亮跟着节点走」物理互斥，先把这个二选一摆给用户，不要两头承诺:
- 要 VSCode 黄行逐行 ⇒ 接受画布定格(代码停、画面停)。这是单线程 + 断点的机制，不是配置问题。
- 要界面可操作、画布与节点同步 ⇒ 不挂调试器，用工程自带逐行 trace / 节点级单步(1 节点/秒)，
  日志给每个节点的「实现函数 → 文件:行 + 返回值」。

### 为什么栈上总是同一个文件
断点只有程序自己埋的那一处(调度入口里的 `debugpy.breakpoint()`)，所有节点都经过它 ⇒ 逐行永远停在调度器。
VSCode 断点**不能从进程外注入**: 想进实现体只有两条路 —— 在 IDE 里给该文件手工下断点(Ctrl+P 打 `file:line` 再 F9)，
或在被调方停住时按 F11 钻进去。要 N 个文件的实现体全逐行，就得手工下 N 组断点，别假装能脚本化。

### 发键不能盲发 (py-spy 读栈再决定)
`sudo -n py-spy dump --pid <pid>` 读**当前暂停帧**，再决定动作:
- 栈里已在业务函数内 ⇒ `F10` (逐行)
- 恰好停在被调用的那一行(`_out = info["fn"](ctx)` 之类) ⇒ `F11` (钻进实现体)
- 停在调度/簿记循环(遍历节点、复位状态) ⇒ `F5` (跳到下一个断点)
每发一个键后**回读栈确认帧变了**，没变就重发一次 —— 采样到行号后再等近 1 秒才发键，调试器状态已过，F11 会被当成 step over。

两条必须做对的地方(做错的表现都是“死循环停在调度器”):
- **按线程分块读 dump**。`py-spy dump` 是多线程全量输出，直接取“第一个非 debugpy 帧”会读到 worker/定时器线程，
  于是“该进实现”的位置被误判成“已返回”。正确: 按 `Thread 0x.. ` 切块，优先取**含 `do_wait_suspend`** 的那块
  (pydevd 只挂起一条线程)，再取其中第一个非 debugpy/threading 帧。
- **调用行行号要现算**。源码增删两行，写死的 205 就指到 `else:` 上，F11 落在空行、永远不进实现。
  启动时从源文件 grep `info["fn"](ctx)` 取当前行号，并把它当作“进实现/已返回”的分界。

### 发键必须有焦点 —— 没有"免焦点"的路子, 这一条要先摊给用户
`xdotool key --window <id> F5` 这种"定向但不激活"的合成按键, VSCode(Electron) 侧**直接丢弃**:
实测窗口还在、进程数不变、调试会话根本没起来 —— 看起来像"调试没启动", 实际是键没被接收。
机制: Electron 只处理真实焦点窗口的输入事件; X11 的 XSendEvent 事件被忽略。
⇒ **结论: VSCode 单步必然 `windowactivate` 抢焦点**。当用户同时要求"不要抢我的光标/焦点"+"终端随时能输入"+
"窗口随时能拖"时, 这三条与 VSCode 单步互斥, 不是能靠技巧绕开的配置问题。

正确做法是先报这条互斥, 给两条明确的路, 让他选, 而不是默默抢焦点把活干了:
1. 他不在屏幕前时跑 VSCode 单步(抢焦点 + 控制台冻结), 跑完把日志给他;
2. 现在就要看、且他一直要操作屏幕 ⇒ 走路线三(工程自带 trace, 不挂调试器, 不抢焦点, UI 不冻)。

### 键盘自动化会改坏源码 (最容易吃亏的一条)
`xdotool type` / 一串按键打进编辑器会**静默插入字符**(实测往源码里插了字母，下一次 import 直接 `IndentationError`，
调试实例起不来、窗口根本不出现，看起来像"调试没启动")。任何"打开文件 + 按键"的自动化之后必须:
1. `python -m py_compile <改过的文件>`；2. `python -c "import <模块>"`；3. `git status --short` / `git diff --stat`
   确认只动了预期文件。自动化里对每个目标先做**标题断言**(`xdotool getwindowname` 含目标文件名)再按键，断言失败就跳过。
4. **批量按键前先 `ctrl+n` 开一个未命名草稿页并让它持有焦点**。命令面板没弹出来的那几次，打字会整段落进
   当前编辑器 —— 有草稿页兜着只是弄脏一张草稿；否则就是往源码里写进几十行函数名(实测把调度器文件写坏、
   import 报语法错、调试实例静默起不来)。发现写坏了立刻 `git checkout -- <文件>` 再 `py_compile` 复验。

### 断点后恢复运行
pydevd 醒来后要 `Ctrl+F10` 才真正继续(debugpy 1.8+ 没有"忽略断点继续")；连点两次会进 stepping 模式，停在非断点行。

### F11 在“字典动态调用”上一定失败 (已定论, 不是概率问题)
调度行形如 `_out = info["fn"](ctx)`(从 dict 取可调用对象再调用)时, pydevd 把 step into 当 step over:
**精确停在该行**再按 F11, 落点就是下一行。与被调方是否装饰器/partial 无关 —— 实测注册表 159 个实现
全是普通 `function`, 照样进不去; 换行号(218/219)重试也不进。所以别再拿 F11 承诺“进实现体”。
- 要“N 个实现文件每行都停” ⇒ 路线四(源码插桩) 或 路线三(工程自带 trace)。
- 只想看“这次停在哪个实现” ⇒ 每个节点跑完读它自己的 `实现: fn → 文件:行` 日志就够。

## 路线三: 工程自带逐行 trace (画布与代码同秒前进, 优先试这条)

单线程 Qt 里也能既看实现体每一行、又让画布/日志跟着刷新 —— 前提是 trace 真开着, 且每行之间泵一次事件。

1. **开关要落在被派发方读到的那一层**。调度入口读的是 `getattr(module, "_trace_nodes")` 和 `module._log`；
   GUI 只设自己的 `self._trace_nodes` ⇒ 永远 False，画布只剩「实现: fn → 文件:行」一行，
   现象酷似"断点没进实现"，其实是**开关位置错**。正确: 执行前同时 `模块._trace_nodes = True`、
   `模块._log = self._log`，`finally` 恢复原值。
2. **自动/定时单步路径也要开**。只有"手动单步"入口设过开关时，走 `ss_step 1000` 这类自动播放的跑法仍然没有逐行；
   把同一段开关加到自动单步真正调 `execute_node_logic` 的那一处。
3. **每行之间 `QApplication.processEvents()`**。trace 回调占着主线程，不泵事件画布/日志不重绘，看起来"代码走了画面没动"。
   做法: 回调里按 env 控制每行 sleep 间隔，再 `processEvents()`；无 Qt 环境静默跳过（`try/except` 包住）。
4. 产物是一条可 grep 的流: `▶ L{n}: <那行代码> → 变量=值`，约 1 行/秒，与画布金色高亮同一节点。
5. **VSCode 里也要看到代码 ⇒ 用「跟随快照文件」，不要为看代码去抢焦点**。用户会直接追问「vscode 代码呢？」——
   不挂调试器时 VSCode 本来就什么都没有，答一句「这条路线不走调试器」不够，要给他能看到的东西:
   - trace 每执行一行，把「实现文件 + 当前行 ±8 行 + 当时的变量」写到快照文件(`ZMAX_CODE_VIEW=/tmp/zmax_code_view.txt`)，
     用 `▶` 标当前行；写 `.tmp` 再 `os.replace`，否则 VSCode 会读到半截文件。
   - 只开一次 `code --reuse-window --goto /tmp/zmax_code_view.txt:1`；之后 VSCode 按磁盘变化自动重载，全程不切焦点、不用断点。
   - 判据: `xdotool getwindowname <vscode_wid>` 变成 `<文件路径> - Visual Studio Code`，且快照 mtime 与当前同一秒。
   - 别拿窗口截图取证: VSCode 被遮挡时 `import -window` / `xwd -id` 常直接失败或拿到黑图，标题+mtime 才是证据。
   `code --reuse-window --goto <文件>:1` 第一次可能静默不生效(标题仍是 `Visual Studio Code`)、也没有输出:
   再发一次并断言标题含该文件路径, 没变就再发, 不要据此判定"VSCode 打不开文件"。
   - 明确告诉用户「这是只读快照，每秒被覆盖，别在里面打字」；要改代码按快照抬头里的真实 `文件:行` 去改。

判据(三条全中才算成): `grep -c "▶ L" <日志>` 由 0 变正 · 相邻两行时间戳 ≈ 设定秒数 ·
截图里高亮节点名 == 日志最近一条「⏭ 单步 [n/N] <节点>」。

## 路线四: 源码插桩 (要 VSCode 黄行真的停在每个实现体里, 就用这条)

调试器不肯 step into 动态调用(见上), 那就让实现体自己发一个断点。**只临时改代码, 跑完逐字节还原**。

1. **坐标从注册表取, 不靠名字猜**: `NODE_LOGIC[k]["fn"].__code__` → `co_filename` / `co_firstlineno` / `co_name`。
   按名字搜 `def <name>(` 会撞车 —— `run` / `node_*` 在多个文件重名, 第一版撞出 175 个函数并写坏了一个文件。
2. **用 ast 定位插入点**: 找到 `(name, lineno)` 对应的 FunctionDef, 取 `body[0]`(是 docstring 就取 `body[1]`),
   按它的 `col_offset` 缩进插入 `import debugpy as _zbrk; _zbrk.breakpoint()  # ZMAX-INJECT`。
   纯文本按行插时别用“`def x(` 且该行以 `:` 结尾”做判据 —— 多行签名和带行尾注释的签名都会漏:
   `def forward(self, batch: dict):  # type: ignore[override]`、`def get_action(\n  self, info, ...\n):`
   实测一版脚本对 11 个目标只插进 6 个, `forward` / 多行 `get_action` 全被跳过, 用户以为断点没生效。
   正确: 命中 `def <name>(` 后一直往后找到签名收尾的 `:` 那一行再插, 或直接用 ast 的 `body[0].lineno`。
   插完按 `grep -c '<marker>' <file>` 逐个对表核对数量, 再 `py_compile`。
3. **逐文件 `py_compile`, 任一失败立刻全量回滚**; 收工只需删带 marker 的行(action=`revert`)。
4. **在跑起来的前 1~2 个节点上先自证“真的进了实现体”**, 不要开跑就等 80 分钟:
   `grep '实现内逐行' <trace.log> | grep -oE 'src/lerobot/[a-z_/0-9]+\.py' | sort -u | wc -l` ——
   必须是 >1 且行号在实现文件里(如 `nodes/impl/ss_yolo.py:77`)。若一直只有调度器文件或 0 行,
   说明断点没落到实现体(常见: 插桩用名字撞错函数、或进程没重启还在跑旧代码), 立刻停、别耗一晚上。
5. **“未推进”不是失败**: 发键确认机制每秒轮询, 偶发键没推动是正常的(实测约 1/10 拍), 会自动重发;
   汇报时按“实现体行数 / F5 次数 / 跳过次数”给, 不要把中间的重试当异常讲给用户。
6. **验收三条**: marker 残留 0 · `runtime.py`/GUI 主文件 `py_compile` 过 · 被插桩文件的 `git diff` 为空
   (证明插桩+撤销是逐字节可逆的, 不是“看起来删干净了”)。
   **撤销后必须逐文件核 `git diff --stat`, 并对整棵 `src/` 做一次全量 `py_compile`, 只查 marker 不够**:
   实测 revert 会把某一行留成 `no        _payload = {}`(marker 已消失、diff 只剩 1 行), 单看 marker 计数会判干净。
   判据写成可执行的: `grep -rl 'ZMAX-INJECT' src tools --include=*.py | wc -l` == 0(脚本自身除外) 且
   每个被插桩文件 `git diff <file> | wc -l` == 0 且全树编译 0 失败; 用户会直接点名“某某文件被你改了”, 先自查再答。
5. **先报 ETA 再跑**: 进实现体逐行会明显变慢(实测 86 节点 / 2833 行实现体 / 38 个文件 / 80 分钟)。
   用户能接受再开, 而且必须保留 `touch /tmp/ss_step.stop` 的即时刹车。
6. 跑完清场: `revert` → 复验 → 把“进了哪些实现文件、多少行”的排行榜报给用户, 不要罗列过程。
7. **跑完要证明“控制台已解冻”再交还键盘**: 步进器退出 ≠ 调试器不在断点。
   `py-spy dump --pid <pid>` 看主线程 —— 落在 `do_wait_suspend` 就是还停着(窗口仍是死的), 落在 GUI 循环
   (`gravity_table.refresh` / `dds_space.refresh` / `main` 之类) 才算真的回到运行态; 汇报里把这一条当成"键盘交还"的证据。

### 一次性改坏文件后 `git checkout` 的连带损失
用 `git checkout -- <文件>` 修掉按键自动化写坏的源码时, **该文件里其它正在生效的补丁会一起消失** ——
被回滚的往往正是“逐行 sleep / 事件泵 / 快照文件”这些刚加的 hook。现象是下一轮跑起来“不按秒走、画布不刷新”,
看起来像功能回归, 实际是补丁被还原掉了。
规则: 任何 `git checkout --` 之后, 先用 `grep -c '<补丁标记>' <文件>`(如 `ZMAX_TRACE_SLEEP`、`ZMAX_CODE_VIEW`)
确认为 0 再重新打补丁, 不要假定它还在; 打完 `py_compile` + 真实跑 20 秒量行速(≈1 行/秒)再汇报。

### 插桩要按目录数点 —— 注册表反查覆盖不到模型代码
`NODE_LOGIC[k]["fn"].__code__.co_filename` 反查只落在 `middleware/nodes/impl/*.py`; 真跑模型的函数体
(yolo_3d / intact / smolvla_lew / `tools/*_bridge.py`) 一行都插不到。日志里的 `实现: key → fn() 文件:行`
也不能当覆盖证据 —— 它会写 policies 的路径, 但注册表解析到的是别的对象。

插完立刻按目录数, 0 就是没覆盖:
```bash
for d in middleware/nodes/impl policies engineering tools; do
  echo "$d: $(grep -rl 'ZMAX-INJECT' src/lerobot/$d --include=*.py 2>/dev/null | wc -l)"; done
```
模型层没覆盖就再跑一遍按路径插桩的脚本(显式 文件→函数名 表), 两个 marker 并存(`ZMAX-INJECT` / `ZMAX-INJECT2`),
收工时两个都 revert。自证: 跑起来的头 1~2 个节点里 `grep '实现内逐行' <trace> | grep -c 'policies/'` 必须 >0,
否则停下来查, 别等 80 分钟跑完才发现用户要看的模型一行没进。

> 现成脚本: `scripts/ss_inject_breakpoints.py add|revert`(AST 精确定位 + 逐文件编译校验 + marker 回滚)。
> 模型层: `scripts/ss_inject_paths.py add|revert|status`(按 TARGETS 文件→函数表插 `# ZMAX-INJECT2`, 函数内自带头 `import debugpy`)。

## 坑 (每个都实际卡过)
- **绝不发"裸" `xdotool key F10` 长循环**: 无窗口参数时按键进"当前焦点窗口"。用户点回终端想停, 每秒一个 F10
  转义序列 (`ESC[21~`) 塞进他的输入行, 字被冲掉; 焦点在编辑器里时他的按键又变成编辑动作。用户看到的是"终端不能输入"。
  正确: 用 `/home/ubuntu/zmax/tools/ss_step_f10.sh <log> <收尾串> <vscode窗id> <最大步数>` —— 只在焦点==调试窗时发 F10,
  否则本轮跳过(不注入按键); 停 = `touch /tmp/ss_step.stop`, 一拍内退出; 日志出现收尾串也自动退。
  **改完先自证两条再交给用户**: ① `WIN=0 MAX=3` 跑出 `MAX ticks 3 reached (F10 sent 0, skipped 3)`;
  ② 后台跑起来后 `touch` 停止文件, 输出 `STOP file @ tick N` 且进程已退。没有这两行就当没修。
- **循环计数必须每拍自增**: 只在"真的发了键"时才 `i++` 会让跳过分支变成死循环 (写脚本时踩过: MAX=3 跑成 180s 超时)。
- **监督/轮询的前台调用 ≤30 秒**: 长 `sleep` 期间 CLI 没有提示符、不读键盘, 用户除 Ctrl+C 外没有入口; 分段看日志即可。
- **F5 在"没暂停"时发 = 重启调试会话, 单实例闸直接把旧进程 SIGTERM 掉**。表现: 长单步跑到一半进程凭空消失,
  界面也没了, 日志尾是 `📴 收到信号 15 → 正常关闭界面后退出`; 看进程表已经换了个新 pid。机制: VSCode 里 F5 是
  `paused ? continue : start-or-restart` —— 步进器为了跳过簿记循环盲发 F5, 一旦那一拍进程其实在自由运行,
  就起了第二个实例, 单实例锁杀掉旧的。实测两次长跑都这样死在第 42 和 65 个节点。
  规则: 发 F5 前先证明**真在暂停**（`py-spy dump` 主线程栈里有 `do_wait_suspend` / pydevd 帧）;
  没有暂停帧就只等待不发键; 一个会话只按**一次** F5 启动, 之后全用 F10/F11。中断后汇报要给
  “跑到第 n/N 个节点 / 多少行” + 信号来源, 不要只说"断了"。
- **F5 用的是"上次用过的配置", 不是命令面板里高亮的那个**。选错会起第二个 GUI/服务 (多一个大窗口)。
  正确: `Ctrl+Shift+P` → "Debug: Select and Start Debugging" → 输配置名过滤 → 回车; 事后用状态栏配置名 +
  调试终端里的实际命令行双重核对。
- **开跑前 "Remove All Breakpoints"**。遗留断点可能藏在某个实现文件深处, 跑到第 N 个对象静默冻住,
  看起来像脚本超时机制失效。判据: 同一脚本 headless 20 秒跑完, 调试会话却停在同一行一分钟不动 ⇒ 先怀疑断点。
- **遗留的「函数断点」不在代码里, 在 VSCode 的 workspaceStorage**: 用户报"又停在 `node_dsvl` 这个 def 上"
  但他从没在这行点过红点, 就是函数断点(按函数名触发, 停在该函数第一行)还留着。查/清不用碰他的鼠标:
  ```bash
  W=~/.config/Code/User/workspaceStorage/*/state.vscdb
  python3 -c "import sqlite3,sys;c=sqlite3.connect(sys.argv[1]);
  [print(k,v[:300]) for k,v in c.execute(\"select key,value from ItemTable where key like '%breakpoint%'\")]" <db>
  ```
  `debug.functionbreakpoint` 是函数断点数组, `debug.breakpoint` 是文件断点数组(常见残留 `engine/runtime.py`)。
  先 `cp state.vscdb state.vscdb.bak_<hhmmss>` 再 `update ItemTable set value=b'[]' where key='debug.functionbreakpoint'`
  (文件断点则过滤掉不需要的 uri 后回写), 然后让用户在命令面板执行 **Reload Window** 让 VSCode 重读;
  在跑的会话要先 `Shift+F5` 再 `F5`。别去代码里找原因 —— 代码里那行确实没有 `breakpoint()`。
  **只清表 + Reload Window 往往不够**: VSCode 退出/重载时会把**内存里的断点表原样写回** state.vscdb,
  现场表现是"我明明清了, 他还是停在 `node_dsvl`"。可靠顺序(不碰鼠标、不按键):
  ① 按 `ps -eo pid,cmd | awk '$2=="/usr/share/code/code"'` 取全部 pid → `kill -TERM`; ② 等进程数归 0
  (不归 0 再 `kill -KILL`); ③ 进程全退后再清 `debug.functionbreakpoint` / `debug.breakpoint`;
  ④ 重新起 VSCode; ⑤ **启动后立刻再读一次表**, 必须是 `[]` 才算成功 —— 这一步不能省, 否则下一轮又回来。
  先跟用户说一句"VSCode 会关一下再开", 他看到的"窗口怎么死了"就是这个动作, 别让他以为是你弄崩了。
- **每个对象的超时用主线程 + 守卫式 SIGALRM**, 不要子线程看门狗: 对象实现常带 GUI/原生库状态,
  挪到子线程会卡在锁上; SIGALRM 又可能"区外投递"炸到顶层。写法: 全局 `G={'on':False}`, handler 里
  `if G['on']: raise Timeout`, 调用前置 True + `signal.alarm(n)`, `finally` 置 False + `alarm(0)`。
- **跑之前 `socket.setdefaulttimeout(3)`**: 远端不可达的对象否则 SYN 阻塞整轮。
- **长子进程用 `capture_output=True` 会整段无输出**, 看起来像卡死; 要进度就 `-u` 直通日志。
- **不要抢用户鼠标、不要改用户窗口**: 联动一律走命令通道/键盘; 桌面定位窗口先取"可见"窗 id
  (`wmctrl -l | grep <标题>`), `xdotool search | head -1` 可能命中隐藏旧窗, 后续 resize/截图全是假象。
  **`xdotool windowactivate`(把窗拉起来) 和 `code --reuse-window --goto <文件>`(把窗里内容换掉) 都算"改窗口"**:
  只要用户说过"窗口我调好了"或"你别自己调窗口", 这两个动作一个都不要做 —— 他要的是他自己排的几何和标签不变,
  哪怕只是 raise 一次也会被当场点出来。要看代码就给路径/行号或快照文件, 不替他打开。
- **“影子进程”不成立**: 想“调试一个进程跑代码、另一个进程显示画布”时, 工程自带的常驻引擎有单实例闸
  (`/tmp/zmax_start.lock` 被入口持有即让位退 3; `touch /tmp/zmax_engine_yield` 后所有从属引擎退 4)。
  后果是第二个 `ss_canvas_loop.py` **静默退出、终端一行输出都没有**, 看起来像“跑起来了但不生效”;
  而且两个进程同时真跑节点会双份调模型/硬件(相机独占、内存吃满)。正确: 要么在同一进程里用路线三,
  要么接受画布定格用路线二/四; 真要第二进程, 必须先确认 `ZMAX_ENGINE_OWNER=1` 且画布侧已让位,
  并且把“两个进程各跑一遍”的口径讲清楚 —— 否则它会和 GUI 抢同一份状态文件。
- **“抢焦点失败”必须带异常类型, 不能只打一句 SKIP**。步进器的抢焦点分支若引用了不存在的变量
  (如把 `DISPLAY=:0` 拼成 `DISPLAY_ENV`), 异常被 `except Exception` 吞掉, 每一拍都走成 `SKIP(抢焦点失败)`
  —— 日志看起来像 X11 抢不到焦点, 实际是一行 NameError, 白查半小时。规则: 发键/取栈/抢焦点任一步失败时,
  日志打 `SKIP(原因: 异常类型: message)`, 且**跑起来 20 秒内必须能证明在前进**(行数增量 > 0);
  20 秒零前进就先 `py_compile` + 手工跑一次最小分支, 不要调参重试。
- **画布自动单步没有“停止”命令, `ss_step 0` 反而会重启它**。`autostep_go(ms)` 先 `_as_timer.stop()` 再把
  `_ss_step_idx` 归 0, 而 `if ms:` 为假时**沿用旧的 `ZMAX_AUTOSTEP_MS`** ⇒ `echo "ss_step 0" > /tmp/zmax_nav_cmd`
  等于“从第 1 个节点重新走一轮”。tick 里也没有 `ss_step.stop` 之类的外部刹车。
  用户说“我都停止了, 画布别动了”时: 只能①等它走到 86/86 自然停(1s/节点 ≈ 86s, 直接报剩余秒数), 或②由用户
  `Shift+F5`/重启控制台; 自己 pkill 会连前端一起杀掉。**以后除非他明确要自动播放, 不要再发 `ss_step`** ——
  发了就没有干净的停法, 这条要先讲清楚再发。
- **步进间隔 ≠ 行速**: 把 interval 从 1000ms 调到 200ms 只会让“等待”变短, 每拍真正的成本是
  `py-spy dump`(~0.3s) + 发键确认(~0.15s) → 实测仍在 0.5~1.2 行/秒。向用户汇报一律给**实测行/秒 + 剩余 ETA**,
  不要按 interval 承诺“5 行/秒”; 要更快只能降取栈频率(会进错实现), 这个取舍要讲出来让他定。
- **用户说“禁止抢我的鼠标/焦点”之后, 不要再每拍重试抢窗**。抢焦点会把焦点从他正在打字的窗口抽走;
  一旦被明确禁止, 正解只剩路线三(工程自带 trace)/路线四(插桩)—> 或直接 headless 跑批出证据,
  并在汇报里写“没碰焦点/鼠标”。不要靠 `windowactivate` 硬跑, 也不要解释成“技术限制”继续干。

## 用户说「不用你单步了, 我自己调试」时交付什么

别再按键、别再起步进器。交付三件套, 让他自己 F5 就停在模型代码里:
1. **代码级断点**, 不是 UI 断点: 在模型的真实前向链路上插 `import debugpy as _zdbg; _zdbg.breakpoint()  # <marker>`,
   只挑前向那几个函数 (示例: `jepa.encode/predict/get_action/rollout_one_step/rollout`、
   `modeling_intact.forward/select_action/predict_action_chunk/predict_intent`、`service.ensure_ready/run_once`)。
   代码级断点跨会话保留、不依赖鼠标点黄条; 没有调试器 attach 时 `breakpoint()` 是 no-op, 所以留着也能 headless 跑验收。
2. **单节点入口脚本**: 一个几十行脚本, 直接调那个节点的实现函数 (如 `node_intact_dec({...})`) 并打印
   `trained / chunk_shape / u_ff / l4_cond_dim / weight / reason`, 让他不用跑完 86 个节点才走到模型。
3. **一条专用 launch 配置** (`justMyCode: false` + 进程内/权重 env), 名字直说用途 (如 `🎯 INTACT 单节点 (停在 forward)`)。
   **同时把 env 里的 `ZMAX_DEBUG_BREAK` 删掉**(或只留一个能匹配目标节点名的子串): 它为 `1` 时调度入口
   `execute_node_logic()` 会对**每个节点**执行 `debugpy.breakpoint()`, 用户按 F5 每次都回到调度器同一行
   (`runtime.py` 那行), 自己的模型断点被淹没 —— 反馈原话就是「怎么点 F5 总回到这一行」。
   代码级断点不需要这个 env; 用户报"总是停同一行"先查 launch 的 env, 不要去翻代码。

验收和交接:
- headless 跑一次入口脚本: 出结果 (实测 8.3s / `chunk_shape=[8,25]` / `u_ff=[...]` / `l4_cond_dim=192`) 就说明链路通;
- 明确给还原命令 (`python3 tools/intact_add_breaks.py revert`, 按 marker 删行), 并说明之前的通用插桩已全撤、
  目标文件 `git diff` 为空;
- 语义没到位的地方如实说: 例 `weight=0.0`(`intent_norm≈0` → 不注入) 是模型给的意图增量≈0, 代码路径通但不等于功能生效;
  用户允许造假输入时再加 `*_NOISE_*` 开关, 汇报里标注“噪声输入, 只验代码路径”。
- 节点实现里服务是**进程内单例**: 首次调用 8s 加载、第二次 0.1s。看到 0.1s 不要判成“没跑模型”, 看返回的
  `trained / chunk_shape` 有没有真值。

### 断点“没停”先证明“这行到底执行没执行”, 再回头调调试器
把断点临时换成一行落盘 (`open("/tmp/zbrk.log","a").write(f"{__file__}:{lineno}\n")`), headless 跑一遍,
命中记录就是**行级可达性证据**:
```
intact_worker.py:219          ← Runtime.act
jepa.py:648                   ← get_action
jepa.py:47  ×2                ← encode
jepa.py:324 ×8                ← rollout_one_step(vec8 循环)
jepa.py:77  ×8                ← predict
```
拿到这种记录就能直接对用户说“断点位置没问题, 是可会话/绑定问题”, 不用再猜; 也顺手验证了循环次数
(`×8` = horizon)。测完把那行换回 `breakpoint()` 守卫, 别把落盘留在热路径里。

### 旧口径权重卡住链路时: 造「接口对、权重假」的 ckpt, 不要拿低维硬顶
用户说“造个假的 ckpt, 只要接口对得上就行”时按 `references/fake-ckpt-interface.md` 做。两条最容易吃亏的:
- 决定维度的字段不止 `action_dim`: `configuration_*.py` 里常是 `action_dim = action_feature.shape[0]`,
  真正要改的是 `output_features.action.shape`; 只改 `action_dim` 会在加载时报 size mismatch。
- **不要“模型缺的键全补随机值”**: 缺的那批通常是 VLM 主干(命名不同、运行时从 HF 加载), 补进去等于把预训练权重换成噪声;
  只重写名字含 `action` 且形状不符的少量张量。汇报必须写明“主干真、action 头随机、能力≈随机, 不给真机下指令”。

## 前后端必须分开: 调后端节点别重启控制台前端

用户会说「状态空间的代码是运行后端的逻辑节点, 你怎么每次还重启控制台前端, 要分开」。正确交付是一个**纯后端入口**:
`tools/ss_backend_run.py` —— 读画布 `exec.order`(86 个), 逐个调 `runtime.execute_node_logic(stub_mod, node, label=...)`,
`stub_mod` 只带 `_log` / `_trace_nodes` / `_ss_out`, **不建 Qt、不开窗口、不动用户的控制台**。
支持 `--only 名称子串`(只跑某类节点, 如 INTACT) 和 `--loop N`。

配套: `launch.json` 只留**一条**配置(`🔬 状态空间 · 后端节点 (无前端)`, `program` 指这个脚本), 其余全删;
用户嫌配置多时要备份后重写成单配置(`.vscode/launch.json.bak_multi`), 别一条条手删。
现成脚本随技能发: `scripts/ss_backend_run.py`(画布 exec.order + 桩 module + `--only/--loop`)。
env 里带齐 `ZMAX_SINGLE_THREAD=1` / `ZMAX_INTACT_INPROC=1` / `INTACT_*` / `SS_L3_CK` / `SS_L3_ALLOW_DIM`,
他按一次 F5 就停在节点实现和模型 forward, 整个控制台前端不受影响。

**但当用户要的是“我单步跑时画布上 86 个节点跟着走”时, 这条配置必须反过来 `program` 指 `tools/gui/studio.py`**:
`ss_backend_run.py` 是纯后端, **不会高亮画布**; 只有 studio.py 进程里才有画布。这种场景的做法是
**把唯一那条配置改名 + 换 program**(例如 `后端工程 · 调度状态机`), 而不是再新增一条 —— 用户早就定了“只保留一条”。
画布高亮跟的是 `exec.order` 里的 id, 所以改了节点 id/编号 (见技能 state-space-canvas-engineering 的分层改名)
就要重启控制台才看得到新号, 别以为是改名没生效。

**起 studio.py 不等于画布会自己走**: 画布默认静止, 只有 `ss_step <ms>` 命令 (或启动时的 `ZMAX_AUTOSTEP_MS`) 才推进。
用户按 F5 起来看到画布不动, 先答这条机制 —— `printf 'ss_step 1000\n' > /tmp/zmax_nav_cmd` 它就依次高亮;
不要让他怀疑配置或改名坏了。反过来说, 发 `ss_step` 之前必须先讲清"发了就没有干净的停法"(见坑: `ss_step 0` 反而重启一轮)。

**headless 后端要画布跟随, 不能靠“后端画”, 要靠命令通道**: 在 studio.py 里加 `ss_hl <编号>`(高亮+滚动)与
`ss_fit`(回全图), 后端每节点写一行 `ss_hl <自己的 id>` 再 sleep `ZMAX_BE_PACE_MS`(默认 1000, 且要放在
“跳过运动节点”判断之前, 否则被跳节点一闪而过)。画布上显示的编号来自**工程库** `zmax_engineering.db` 的
`canvas_nodes.params.code`, 不是 JSON 的 `id`; 两者错位就是“21 直接跳到 443”。改名/改号与同步动作者的完整做法:
`references/backend-canvas-follow-and-sync-actors.md`。

### 用户要「停入口, 我自己单步 / F5 连续」时: 加第二条配置 + `stopOnEntry`
他可能先要"只留一条", 后来又明确要"你在程序入口停下来, 我既能单步也能 F5 连续" —— 这时**允许两条并存**:
画布那条 (`program` = `tools/gui/studio.py`) 不动, 另加一条纯后端 (`program` = `tools/ss_backend_run.py`), 只改两处:
```json
{"name": "🐾 单步 86 节点 (后端调度状态机)", "program": "/…/tools/ss_backend_run.py",
 "stopOnEntry": true, "justMyCode": true, "console": "integratedTerminal",
 "env": {"ZMAX_SINGLE_THREAD": "1", "SS_L3_CK": "…", "INTACT_*": "…"}}
```
`stopOnEntry` 由 VSCode 自己在第一行停住, **不需要 `ZMAX_DEBUG_BREAK`、不需要任何按键注入**, 之后 F10 逐行 /
F5 连跑全由他控制。两种"停"别混: `stopOnEntry` 只在入口停一次; `ZMAX_DEBUG_BREAK=1`(或节点名子串) 是每进一个节点
在 `execute_node_logic()` 停一次 —— 后者会和模型断点抢, 用户抱怨"总回同一行"时先查它。
运动节点仍被 `is_motion_node()` 默认跳过; 调试时**不要**设 `ZMAX_ALLOW_MOTION=1`。

**`justMyCode` 默认取 `true`；要单步进模型库代码才临时改 `false`。** 逐行单步时 `false` 会把调用栈带进 `site-packages`:
首次 `import setuptools` 就落进 `_distutils_hack/__init__.py` 的 `DistutilsMetaFinder.find_spec`,
用户看到的是一堆陌生代码, 会问「我在哪里？」。
但 `true` 的副作用是 **F11 会静默跳过 `site-packages` 里的模型代码**: 停在 `res = model.predict(...)` 按 F11 直接跳到下一行,
用户会说「没有进入 YOLO 推理啊」—— 推理其实已经执行完并返回 `res`, 只是 `ultralytics` 被当库跳过。
判别与处理: 先看 `.vscode/launch.json` 的 `justMyCode`; 要进 `ultralytics`/`stable_worldmodel` 等库就把**当前配置**临时改 `false`,
并让用户先 `Shift+F5` Stop 旧会话再 `F5` (旧会话不会热加载新配置); 也可以直接在库文件的 `predict`/`forward` 入口下断点。
不要在 torch/C 扩展内部一路 F11 (pydevd+torch 易 abort); 在模型 `predict/forward` 边界用 F10, 看返回对象的 `boxes/keypoints` 或张量形状。

- **断点只命中挂调试器的那个进程**: 同一份代码可能由常驻服务线程、子进程 worker 或 F5 脚本执行; 下断点前先确认目标模型在哪个 PID 跑
  (例: 8888 单进程内 yolo/smolvla/intact 是线程, scene YOLO3D 仍是子进程; F5 `debug_full_flow.py` 是独立进程 in-process 直调),
  否则断点永不命中, 很容易误判“模型没跑”。

### 代码级 `breakpoint()` 残留 ⇒ 全轮跑到那个节点就停 (用户: 「32 节点怎么停止了」)
临时插在模型前向里的 `breakpoint()` 守卫在**挂调试器时照样命中**, 而 32 号恰是模型节点 ⇒ 用户看着“跑到 32 就不动了”。
要一路跑完 86 节点就先关掉它们, 别让他一个个按 F5:
```bash
for f in external/INTACT-JEPA/paper_runtime/jepa.py src/lerobot/middleware/nodes/impl/intact.py; do
  # 把 "import sys as _zs; (_zs.gettrace() …) and breakpoint()" 整行换成 pass  # [ZMAX-BRK 已关闭]
done
```
关完逐个 `py_compile`, 并把重开入口告诉用户 (`tools/intact_add_breaks.py`)。汇报口径: “是我之前按你要求加的
INTACT 断点, 一共 6 处, 已关闭; 要再看随时重开” —— 不要说成“节点卡死”。

### 断点清了还死在同一模型节点 ⇒ 关掉 `subProcess` 自动 attach (调试会话直接退出)
现象: 断点表清空、代码里 6 处 `breakpoint()` 也关了, F5 跑到模型节点(如 32 号 INTACT)会话**直接结束**,
不是停在黄行、不是报错框 —— 用户原话“又停止了, 而且 debug 退出了”。
- 证据在调试器扩展日志(`~/.config/Code/logs/<ts>/window*/exthost/ms-python.debugpy/Python Debugger.log`):
  出现 `createDebugAdapterDescriptor: request='attach' name='Subprocess 700355'` 后紧跟会话终止 ⇒ VSCode
  **自动 attach 了模型/torch 拉起的子进程**, 主会话被带崩。
- 修: 每条 launch 配置都加 `"subProcess": false` (与 `justMyCode: true` 并存, 后者不能替代)。
- **判别器先跑**: 把 launch 里同一份 env 原样喂给 headless 入口(`env | python tools/ss_backend_run.py`),
  能 86/86 `exit 0` 且耗时正常 ⇒ 节点代码没问题, 全部嫌疑在调试器侧(断点 / subProcess / justMyCode),
  不要再去节点实现里找 bug。四步顺序: headless 通过 → 清断点表 → 关代码 `breakpoint()` → `subProcess: false`。
- 清完断点表复查时, `select ... where key like 'debug.%breakpoint%'` 仍会列出十几条
  `debug.exceptionbreakpoint`(内容 `enabled:false`) —— 那是禁用态噪声不生效, 判据只看
  `debug.breakpoint` / `debug.functionbreakpoint` 为 `[]`, 别把它当成没清干净又折腾一轮。

### 模型节点在调试器里把整个进程 abort ⇒ 用 env 显式跳过, 别靠 `sys.gettrace()` 探测
现象: 断点关了、`subProcess: false` 也加了, F5 跑到模型节点(INTACT 32 号)整个 Python 进程 abort,
VSCode 显示"debug 退出了"; 堵住 32 号之后, 36 号(走 `service.run_once` 的另一条路径)又崩一次,
用户原话「还是 32 卡死 / 这次卡死在 36」—— 病根不是节点逻辑, 是 pydevd 与 torch C 扩展同进程。

取证: 入口先 `faulthandler.enable(open("/tmp/ss_fatal.log", "a"), all_threads=True)`,
崩溃后头一行是 `Fatal Python error: Aborted`, 栈全在 `debugpy/_vendored/pydevd`, 最深业务帧是模型的
`act` / `get_action`。看到这个组合就别再试 `justMyCode` / `skipFiles` / `OMP_NUM_THREADS=1` / 摘 tracing ——
全都救不了。

修法 (显式开关, 不靠运行时探测):
- **`sys.gettrace()` 在 debugpy 下可能是 None**, 探测不到就永远不跳过 —— 必须由 launch 配置显式下 env:
  每条配置都加 `ZMAX_DEBUG_SESSION=1` + `ZMAX_INTACT_UNDER_DBG=skip`;
  守卫条件写成 `(gettrace() is not None) or ("pydevd" in sys.modules) or ZMAX_DEBUG_SESSION`。
- **模型的每条入口都要堵, 一处不够**: 节点实现 (`nodes/impl/intact.py`) 与
  `policies/<model>/service.py::run_once` 是两条独立路径; 只堵节点实现, 下一个模型节点照样崩。
- 跳过时返回**结构化占位** (`trained=None`, `policy='skipped_under_debugger'`, 空 `chunk_shape`)
  并 `log("🐞 调试器下跳过 …")`; 下游会记一条"推理失败/未训练"但不崩, 86 节点链路能走完。
- 真推理留给不挂调试器的命令行 (或 `ZMAX_INTACT_UNDER_DBG=run` 复现崩溃路径);
  汇报必须分清"调试会话里跳过"和"模型没接/没训练", 不要把跳过当功能缺失。
- 同一个进程里的 `signal.alarm` 看门狗也要在调试器下整体旁路 (debugpy 自己也用信号, 抢信号会把会话带崩):
  `if sys.gettrace() is not None or "pydevd" in sys.modules: return fn()`。

验收: `ZMAX_DEBUG_SESSION=1 python tools/ss_backend_run.py --only "INTACT"` 应全部 `0.0xs` 跑完,
整轮 `exit 0` + `第 1 轮完成: N 节点执行成功`; 之后用户按 F5 应能越过 32/36 继续到 86。

### 执行器/机械臂动作必须挂在“执行器节点”上, 不能逐节点推
用户会一眼看出不一致: 「画布节点一个一个运行, 都还没运行到输出, 左臂怎么就动了」。原因只有一个 —— 驱动写在
**每个节点之后**。正确口径 (实测用户认可):
- 动作只在 `⚙️ 动作执行器` / `🤖 机器人执行器` 这两个节点上推进, 前面 70 个节点一律不动;
- 每个执行器节点走 `ZMAX_LARM_STEPS_NODE`(默认 8) 步、每步间隔 `ZMAX_LARM_TICK_S`(默认 0.25s), 一走访完两处 ≈ 一个往复;
- 仿真臂走 `POST 127.0.0.1:8797/api/larm/cmd {"tipz": mm}`, 真机节点仍被 `is_motion_node()` 跳过 —— 两条别混;
- **不要**另起一个自由跑的往复进程 (30 周期 loop): 画布/代码停住时它还在动, 用户立刻判定“不一致”。
验证: `grep '🦾 执行器节点' ` 只应出现在 71/77 两个节点前后, 且 seq 单调递增; 前面节点一条都不许有。
11D 流形驱动与门控的接线: `references/actor-and-manifold-sync.md`。

### 三态判别: 停在入口 / 已退出 / 卡在某节点
用户问「现在到哪了」「怎么不动了」时先判态, 不要猜:
```bash
ps -eo pid,cmd | grep ss_backend_run | grep -v grep     # 有进程 = 会话还活着
tail -2 /tmp/ss_hl.log                                  # 最后一条 (序号 编号) = 停在第几个节点
sudo <venv>/bin/py-spy dump --pid <debuggee> | sed -n '4,14p'
```
- 栈里是 `_do_wait_suspend` + `<module> (ss_backend_run.py)` ⇒ **停在入口等 F5**(`stopOnEntry`), 不是卡死。
- **进程表里没有 `ss_backend_run` ⇒ 这轮已经退出**, 不是暂停; 说“停住了”会误导, 要说清“会话已结束、要不要重跑”。
- 停在某节点很久: 用 `ss_hl.log` 的序号回查节点名, 再 `--only "<该节点名>"` 单独复跑, 区分“节点自己挂”与“环境慢”。
- `exit=124` 是外层 `timeout` 杀掉的, 不是节点故障 —— 用户会把“停在 432”当成卡住, 汇报必须说明是被截断。
- 日志刷出成百上千行同一句(如 `[action] i=59/215 …` 重复) = 该节点内部在等一个永不满足的到位条件,
  不是死循环代码; 定位到节点后给它加超时上限, 不要长期靠外部 `timeout` 兜底(外层 timeout 会把整轮截断,
  用户看到的是“停在 432”)。无头入口的做法是**每个节点包一层 `signal.alarm`**:
  `ZMAX_NODE_TIMEOUT_S`(默认 20) 到点抛自定义异常, 捕到就 `print("[%d/%d] ⏱ 超时跳过 ...")` 然后 continue;
  主线程 + `finally: alarm(0)` 恢复旧 handler, 不引线程(550B 单线程)。验收: 设 `ZMAX_NODE_TIMEOUT_S=2` 跑一轮,
  应是 `exit 0` + `第 1 轮完成: N 节点执行成功`, 而不是外层 timeout 的 `exit=124`。

### 后端入口必须默认屏蔽运动节点 (否则"只读审计"会把机械臂跑起来)
86 个节点里含执行器/夹爪/安全阈/动作调制, 逐个真跑会**派单下发动作**。无头入口(审计/调试)一律先过一道名单:
```python
MOTION_WORDS = ("执行器","夹爪","actuator","gripper","robot_act","安全阈","safety",
                "动作调制","move","轨迹下发","派单")
def is_motion_node(name): return any(w in str(name or "").lower() for w in MOTION_WORDS)
def _allow_motion(): return os.environ.get("ZMAX_ALLOW_MOTION") == "1"
```
循环里 `if is_motion_node(name) and not _allow_motion(): print(...跳过...); continue`。
只有明确要动机械臂时才 `ZMAX_ALLOW_MOTION=1`。

### 重启控制台/换调试配置之前, 先查有没有在跑的派单循环
`ss_canvas_loop.py` 这类画布循环会**无人值守地按轨迹派单**(日志形如 `📤 派单 n=1 start=59 speed=40.0 · 第 N 轮` +
`🎯 action[traj215] x=... y=... z=...`), 它才是"机器人自己动了"的真凶, 与调试会话无关。
开工前必查: `pgrep -af "ss_canvas_loop|派单|dispatch"`; 要动控制台/调试会话前再查一次, 有就先停(`pkill -f "ss_canvas_loo[p]"`)并核实位姿与关节速度
(`curl -s http://127.0.0.1:39071/status` → `endInRef` / `jointVel` 全 0 = 静止)。
汇报要给事实链: 哪个进程、哪条日志、第几轮、停掉后进程数 0 + 位姿未变; 不要只说"我没动".

## 两个必被追问的问题: 「怎么这么慢」「前端呢, 你怎么关掉了」

**慢: 先量机器, 别先改代码。** 执行串行步进/单节点入口前, 先看谁在吃 CPU 和 GPU:
```bash
ps -eo pid,pcpu,rss,comm --sort=-pcpu | head -6
for p in <top pids>; do tr '\0' ' ' < /proc/$p/cmdline | cut -c1-110; done
nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader
```
GPU 利用率个位数而若干常驻服务各占 100%~350% ⇒ 慢在 **CPU 被常驻服务吃掉**, 与步进器/模型代码无关。
实测一台工位机上 `tcp_ar_server` 345% + `ss_engine_loop --hz 10` 128% + `arm_yolo_stream` 125% +
`ar_scene_render_server` 104% ≈ 7 个核, 用户每一次点击都卡。汇报格式: 逐条列 "进程名 + CPU%" + 一句
"瓶颈在 CPU, GPU 只用了 x%", 再问要不要停**非关键**的后台渲染/推流 —— 他可能正在看的页面(AR/底图/引擎循环)
不要擅停; 破坏性操作先留旧环境。

**前端没了: 十有八九是调试会话重启风暴把它 SIGTERM 掉的, 不是我关的。**
排查顺序: `pgrep -af studio.py` → `wmctrl -l | grep -i xspace` → `tail /tmp/studio_launch.log`
(出现 `📴 收到信号 15 → 正常关闭界面后退出` 就是被 F5 重启风暴杀掉的)。
重启要用**脱离 VSCode 的独立进程**, 否则下一次 F5 又会连带杀掉它:
```bash
cd <repo>/tools/gui && ZMAX_PRODUCT=<档位> ZMAX_BOOT_PAGE=simulink PYTHONPATH=<repo>/src DISPLAY=:0 \
  <repo>/gui-venv311/bin/python studio.py > /tmp/studio_launch.log 2>&1   # background + persist_on_release
```
验收三条: 进程在(`pgrep -af studio.py` 有新 pid) · 窗口出现(`wmctrl -l | grep -i xspace` 有标题) ·
日志出现 `🗄 工程库已同步: state_space_obs · 节点 N · 连线 M`。启动后不要再 activate 它。

**launch.json 被用户改成前端配置时会误导诊断。** 用户报"F5 总停在别的地方"或"模型断点不进"时, 先看那条配置的
`program`: 指 `tools/gui/studio.py` 就是**起前端**, 模型断点要等画布真的跑到那个节点才命中(或在画布里点该节点 ▶运行);
指 `tools/ss_backend_run.py` 才是纯后端。别在代码里找原因 —— 配置本身决定了他会停在哪。

## 口径
- **汇报一轮单步跑, 必须分三段讲清, 不要笼统说"跑完了"**: ①哪部分是真执行(真实派发入口 → 真实实现函数);
  ②"停在实现体"是怎么来的(源码插桩的 `debugpy.breakpoint()` vs 调试器 F11 —— 后者对动态调用无效);
  ③有没有物理副作用(动作执行器通常在"只读旁路/未授权"闸门内, 代码真跑 ≠ 机器人真动, 要拿位姿真值证明没动)。
  用户会直接问"这是真正执行吗", 含糊一次就失去信任。
- 路线一/二的逐行单步只覆盖驱动脚本自身的行; 被调用的对象内部代码是**整体执行**的 (step over).
  路线三/四例外: 它们真覆盖实现体每一行（代价是行数×每行秒数，先把实测行数与 ETA 摆出来再决定）。
- VSCode 的**函数断点**(`Ctrl+Shift+P` → `Debug: Add Function Breakpoint` → 输函数名)确实能停在实现体里,
  且跨调试会话保留 —— 是可以用的第三条路；但用键盘批量加 60+ 个时命令面板有竞态(部分输入落进编辑器),
  要批量就走路線四的源码插桩, 手工只加少数几个时才用函数断点。
- 汇报时给用户看的是: 当前第几个对象、每秒一行、ETA、以及双日志证据; 不要罗列过程。
- **用户说「所有模型都要跑」时, 先给 headless 跑批证据, 再谈单步**。单步只能证明"代码被执行", 不能证明每个模型真出结果。
  写一个不碰屏幕的脚本按顺序调每个模型的**真实入口**(YOLO → ultralytics 预测真帧; SmolVLA →
  `engineering/nodes/smolvla_lew_l3.infer`; INTACT → `node_intact` / 进程内 Runtime), 每个模型落
  `ok / ms / 输出形状 / err` 到 `reports/models_full_run/<ts>/report.json`。失败要直说(如 "7 维 ckpt 从未训练出来,
  不能拿低维权重顶"), 不要用包装层跑通冒充模型跑通。
- **他问「这几个模型是真实调用么？要真正推理、训练」时, 一个模型一句证据, 分四档说清**:
  ①权重真+前向真 (给权重路径/输出形状/耗时/算法执行行数); ②接口真、权重假 (随机头 → 能力≈随机);
  ③包装层跑通、模型一行没进 (报告里 0 行); ④这条执行链上根本没调它。一趟里三个模型往往落在不同档,
  一句"都跑了"糊过去下一句必被追问。另外「加载了真实训练权重」≠「现场训练」, 两个词不要混用; 缺维度/缺任务口径时直说靠训练或造假 ckpt 解决。
- **`policies/` 行数为 0 不许当"步进器没进框架"结案**。先按目录数命中, 再查三处"模型根本没被调用"的拦截点:
  ①权重口径不符 → 在 `_load_policy` 处熔断(如 ckpt `action_dim=4` 而节点要 7);
  ②节点提前返回(如 `INTACT 意图退化 (intent_norm≈0) → w=0, 不注入`, trained=True 但 forward 不再往下走);
  ③这些模块的 `run/plan` 在这条 `exec.order` 链上**根本没被调用**(不是断点没设);
  ④**桩 module 让节点实现提前返回**: 无头入口给的是只带 `_log/_trace_nodes/_ss_out` 的空壳, 节点实现发现缺真实观测
  (`_ss_out` / 引擎句柄 / 画布数据源) 就 early-return 只回包装层结果 —— 实测同一份 86 节点审计: 节点实现 1375 行 / 19269 次调用,
  而 YOLO/SmolVLA/INTACT 全是 0 行。这时先补**真实状态源**(DataWorld 帧 / `state_space_sim.last_io`)再谈"模型没接",
  不要拿桩跑出来的 0 行当结论, 也不要把"代码在跑"当成"模型在跑"。
  实测: 2542 拍里 `policies/` 只有 73 行(yolo_3d), intact/smolvla/left_right 全 0 —— 三条全是上面这种拦截, 与调试器无关。
- **用 `sys.settrace` 数「算法代码执行行数」给出硬证据** (不靠 VSCode, 也不靠"加载成功"):
  在 call 事件里只对 `policies/`、`paper_runtime/`、`flow_matching`、`smolvla/` 这些目录返回行回调,
  按 `(文件, 行号)` 去重计数。实测 INTACT 8193 行(`jepa.py` 193 / `module.py` 260 / `service.py` 203, 11.6s 出 `u_ff`),
  SmolVLA 7815 行(`modeling_smolvla_lew.py` 242 / `action_head.py` 213 / `world_model_le.py` 160, 出 `act`)。
  两个已踩过的指针坑: ① `SS_L3_CK` 要给到 `checkpoints/<step>/pretrained_model`(step 目录本身没 config.json →
  `ParsingError: Expected a dict with a 'type' key`); ② 旧口径 4 维 ckpt 需 `SS_L3_ALLOW_DIM=4` 才肯加载,
  否则在加载处直接熔断(`action_dim=4 应为 7`) —— 汇报里写明“旧口径权重, 只为验证代码路径”。
  输入可以先造假(39 维噪声)先把链路跑通 —— 但汇报必须标清楚"观测是噪声, 只验代码路径"。
  模型卡在跨 venv 子进程里(调试器停不到)时的进程内加载配方: `references/in-process-model-loader.md`
  (vendored 依赖目录 / meta_path 桩 / `sys.modules` 影子 `jepa`·`module` / 不改引擎 venv)。

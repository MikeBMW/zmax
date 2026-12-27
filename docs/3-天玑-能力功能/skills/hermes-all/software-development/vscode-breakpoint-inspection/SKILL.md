---
name: vscode-breakpoint-inspection
description: Use when 要在 VSCode 停断点并看变量值。
version: 1.0.0
author: hermes-agent
license: proprietary
metadata:
  hermes:
    tags: [debugging, vscode, debugpy, breakpoint, numpy]
    related_skills: [zmax-console, su2-unified-state-space]
---

# 在 VSCode 里把断点真停住, 并让值可读

pdb / debugpy 的基础用法见已装的 `python-debugpy`; 本文只补两件它不管的事: **替用户在 GUI 里起会话并自证停住**, **把没有语义的数组改成带物理量的名字**。

## 何时用
- 「用 vscode 定义一个断点, 停在 X 的输出/return, 我看看实际的输出」
- 「在 vscode 里看不到这个变量的物理含义」—— 大数组/结构体在 Locals 里只有下标
- 需要在用户屏幕上留一个**已经停住**的会话, 而不是给他一串操作步骤

## 铁律
1. **交付物是"已停住的会话"**, 但**绝不抢他的光标/终端**(老倪逐字: 「以后不许抢夺我的光标控制权」):
   - 不许在他正编辑/调试时用 `windowactivate`/`xdotool key` 抢焦点 —— 他的光标会跳走、缓冲区被搅乱;
   - 不许在**他的终端里前台跑工程入口**: 常驻入口多有单实例 flock, 你跑一次就把他下一次 F5 挡成 `exit 2`, 他的终端还被你的输出淹没;
   - 起会话用独立窗口(见第一节), 或者**让他按 F5、我只做只读取证**(py-spy / 日志 / HTTP / 文件回读)。
   他要的"停住"是**他屏幕上那个会话停在锚点**, 不是你在自己 shell 里 pdb 停一下表演给他看 —— 后者他会直接问「vscode 显示啊?」。
2. **断点必须门控, 且用 `debugpy.breakpoint()` 而不是内置 `breakpoint()`**: 共享库里裸 `breakpoint()` 会把常驻服务挂死。
   ```python
   def _debug_stop() -> None:
       if os.environ.get("ZMAX_DEBUG_<TAG>") != "1":
           return
       try:
           import debugpy                       # 调试会话里 debugpy 一定可 import(扩展自带)
           debugpy.breakpoint()                # ← 停成编辑器里的 Paused(有调用栈/变量)
           return
       except Exception:
           pass
       breakpoint()                            # 兜底: 无 debugpy 时落终端 Pdb
   ```
   内置 `breakpoint()` 在 VSCode 调试会话里会落到**终端 Pdb**(编辑器不显示 Paused、Locals 空白),
   用户会以为"断点没停"; `debugpy.breakpoint()` 等价于"在这里下一行断点", 才是他要的形态。
   门控变量只出现在调试 launch 配置的 `env` 里; 常驻服务环境没这个变量 ⇒ 生产路径逐位不变。
   ⚠️ 停止后调试器报的行号通常比 `debugpy.breakpoint()` 那行**大 1**(它在下一行挂起), 报位置按实测栈说。
   🔴 **`debugpy.breakpoint()` 在没有客户端连接时是 no-op**: 它只打一条提示就继续, 于是"自停锚"在非调试进程里静默不停,
   用户看到的是「怎么还不停住」。两条路径都要真停必须显式判连接再回退:
   ```python
   _stopped = False
   try:
       import debugpy
       if getattr(debugpy, "is_client_connected", lambda: False)():
           debugpy.breakpoint(); _stopped = True
   except Exception:
       pass
   if not _stopped:
       import pdb; pdb.set_trace()        # 裸跑 / 无调试器时停在终端
   ```
3. **先让变量有名有单位, 再让他看** —— 见第三节。
4. **自证停住**: py-spy 抓到 `_do_wait_suspend (pydevd)` + 你的函数帧, 才算停住。进程状态 `S` 分不出"停住"和"在跑"。
5. 不许把 `patch` 当探针: 写进去的 `"X"`、删掉的一行就是真代码。改完用 `py_compile` + AST 裸 name 扫描 + 真跑验。

## 一、配置与启动
- 单文件夹窗口读 `.vscode/launch.json`; 用户若开的是 `.code-workspace`, **同一份配置还要写进该文件顶层 `"launch": {"configurations": [...]}`**, 否则选择器里根本没有它。两份都要 JSON 校验。
- 🔴 **改 launch 里的 env 要定位到“那一条配置块”, 不能用全局字符串替换**: 多条配置都有 `"ZMAX_SINGLE_THREAD": "1"`
  这类的共用键, 按“第一次出现”插新键会插进**另一条配置**(实测把 `ZMAX_LLM_OFF` 误加到了前端 GUI 那条),
  看着改成功、跑的却是另一条。定式: 用**只在该块出现的锚**(如 `"ZMAX_ORCH": "1",`、`"program": "…/start.py"`),
  改完把每条配置的 `name + 关键 env` 逐个打印出来核(JSON `json.load` 后遍历), 而不是 `grep -c` 数量。
- 必填: `"type": "python"`, `"request": "launch"`, `"program": <绝对路径>`, `"console": "integratedTerminal"`, `env` 带门控变量; 配置名按角色取 (`后端工程 · 调度状态机` / `单步 86 节点`), 别叫「断点」。
- 🔴 **`justMyCode` 默认 `true`**: 设 `false` 时首次 `import setuptools/stable_pretraining` 就会把单步送进第三方包 ——
  实测停在 `site-packages/_distutils_hack/__init__.py::DistutilsMetaFinder.find_spec`(第 107 行 `spec_for_{fullname}`),
  用户只会问「我在哪里？」。`true` 时 `src/**` 与工作区内 `external/**` 的断点照样命中, 只是不再钻进 site-packages。
  只有他明确要看库内部(如 YOLO 的 `ultralytics.engine.model.Model.predict` / torch 内部算子)才改回 `false`, 并在回复里说明会停进 `_distutils_hack` 这类导入钩子。
  用户要进第三方库时: 只改**那一条**配置的 `justMyCode`(改完 `json.load` 回读配置名+值), 再重启当前调试点 —— 用户已明确让"改好并重新运行"时, `windowactivate --sync <VSCode窗口id>` 后发 `ctrl+shift+F5`(Debug: Restart, 不用重选配置); 等几秒用 `ss -ltnp | grep ':8888'` 确认监听 PID 已换新 + HTTP 200。旧会话里的 launch 配置/模块/页面 HTML 都不会热更新。`justMyCode:false` 下 F11 可进 `ultralytics/engine/model.py::predict`, 但仍不要逐行走 torch C 扩展; 也可改用函数断点 `ultralytics.engine.model.Model.predict`。
- 起会话(**别用裸 F5**: 它复用上次用过的配置, 可能是个又重又无关的 GUI 配置):
  ```bash
  DISPLAY=:0 wmctrl -a "Visual Studio Code"; sleep 1
  DISPLAY=:0 xdotool key --clearmodifiers ctrl+shift+p; sleep 1.5
  DISPLAY=:0 xdotool type --delay 25 "Debug: Select and Start Debugging"; sleep 1.5
  DISPLAY=:0 xdotool key Return; sleep 2
  DISPLAY=:0 xdotool type --delay 25 "<配置名里的唯一词>"; sleep 1.5
  DISPLAY=:0 xdotool key Return
  ```
- 重来: `shift+F5` 停掉旧会话再按上面重起 —— 暂停中的旧会话指着旧代码, 改了文件不重起等于没改。

### 要"F5 必中指定配置": 先改**他正在用的那个窗口**的配置, 别新开窗口
老窗口的"上次用过哪条配置"是**内存里的状态, 不在任何文件里**: 你在 `.vscode/launch.json` 里把它排到第一,
或在 `.code-workspace` 的 `launch` 里再写一份, F5 仍可能起动的是**同文件夹里上次选中的那条**(实测起成了无关的 `debug_55d_output.py`)。
他若已经在看着一个窗口, **绝不新开**: 当场会被否「你不用自己再打开 vscode, 就在我已经打开的这个 vscode 设置断点」。
定式 = 把该窗口对应的 `launch.json` **备份后整体覆盖成只有一条配置**(代码块见下), F5 就无歧义必中;
会话起来后是否恢复原文件随意(已在跑的会话用内存里的配置, 不受影响)。
🔴 **两个来源都收敛到同一条**: 单文件夹窗口读 `.vscode/launch.json`, 而他开的是 `.code-workspace` 时其顶层
`"launch": {"configurations": [...]}` 也会出现在选择器里 —— 一边留 3 条一边留 1 条, 他看到的就是"那么多配置",
会要求「别搞那么多配置, 就一个」。改完两处 JSON 都要 `json.load` 校验并回读配置名给他看。

### 要"前端 GUI / 后端工程分开调试"时: 就两条, 不许多
用户口径会变: 先是「别搞那么多配置, 就一个」, 后来又会说「工程逻辑代码和控制台 GUI 的代码可以分开…
VSCode 的 debug 也要分成前端 GUI 和后端工程 两个」。**按最新口径写, 不是按条数写**:
默认一条; 他明确要分开 ⇒ 正好两条, 不多不少(别自己再加 attach/compound, 那又变成"那么多配置")。
- 🔴 **配置名按角色取, 不许叫"断点"**: 老倪原话「这是前端GUI, 不是断点」。
前端 = `🖥 前端 GUI · 控制台可视化 (studio.py)`, 后端 = `🧠 后端工程 · 调度状态机 (start.py)`;
只有真·临时定点观察的配置才配 `🧪 断点 · …`。改名要同步**三处**, 否则名又变回去:
`.vscode/launch.json` + `.code-workspace` 的 `launch` 段 + GUI 模板 `simulink_module.py::_vscode_launch_cfg`。
- 前端 GUI 一条: `program` = 控制台入口(`tools/gui/studio.py` 这类), env **只给界面需要的**
  (`ZMAX_ROOT`/`PYTHONUNBUFFERED`), **绝不带 `ZMAX_DEBUG_*`** —— 否则调界面时会卡在感知/算法节点上。
- 后端工程一条: `program` = 常驻循环入口(`tools/ss_canvas_loop.py`, 与部署到端侧同一份),
  env 带门控 `ZMAX_DEBUG_<TAG>` + `ZMAX_DISPATCH_INPROC=0` + 本节提到的调度开关。
- 两条本质是**两个进程**, 断点因此天然不串; 在回复里把"哪个 program / 带哪些 env / 彼此独立"一次写清。
- 交付前先验"能起", 不要只说写好了:
  ```bash
  pgrep -af 'tools/gui/studio.py'        # 生产 GUI 已在跑 ⇒ 别再 F5 一个, 先问一句或只验编译
  ZMAX_FSM=1 ZMAX_DISPATCH_INPROC=0 timeout 12 <venv>/python tools/ss_canvas_loop.py
  sudo <venv>/bin/py-spy dump -p <pid> | grep -E 'ss_canvas_loop|main'   # 看见 main(<入口>.py:NN) = 真起来了
  ```
  GUI 那条无法安全双开时, 至少 `py_compile` + `import PyQt5` + 确认无同名进程在跑, 并如实说"未实开, 因生产实例在跑"。
🔴 **别在他正开着那个文件时硬覆盖**: 覆盖瞬间编辑器重载、光标被抢, 轻则把他弹走, 重则他判定"你把 launch.json 写乱了"。
覆盖前 `cp -a <file> <file>.bak_<tag>`, 覆盖后回读新内容报一遍。
🔴 **launch.json 会被工程自己的 GUI/工具重写**: 交付前若配置"莫名少了一条", 先比对备份而不是怀疑自己没写:
```bash
md5sum .vscode/launch.json .vscode/launch*.json*    # 与某个 backup 完全一致 ⇒ 被整体回灌了
./<venv>/bin/python -c "import json;print([c['name'] for c in json.load(open('.vscode/launch.json'))['configurations']])"
```
典型来源是 GUI 右键"打开 VSCode"按**内置模板**重写(本项目 `tools/gui/simulink_module.py::_vscode_launch_cfg`);
只手改 launch.json 会被下一次点击抹掉 ⇒ 要让配置长期存在, 必须同时改模板生成器, 并在回复里点明这条红线。
🔴 **反复被回灌时把文件设成只读**: 写好后 `chmod 444 .vscode/launch.json`(留备份), 下次要改先 `chmod 644` —— 覆写会**显式失败**而不是悄悄把 3 条配置换成 2 条;
用户下一次会问「单步配置哪去了」, 你要能立刻答“被回灌了 + 已恢复 + 已加锁”。恢复后必须回读配置名列表报给他。
```bash
D=/home/<user>/.hermes/cache/scratch/mfdbg        # 只要一个文件夹 + 一条配置, 不放代码
mkdir -p $D/.vscode && cat > $D/.vscode/launch.json <<'JSON'
{"version":"0.2.0","configurations":[{"name":"🧪 断点 · <名字>","type":"python","request":"launch",
 "program":"/abs/path/tools/debug_node_x.py","python":"/abs/venv/bin/python",
 "cwd":"/abs/repo","console":"integratedTerminal","justMyCode":false,
 "env":{"ZMAX_DEBUG_<TAG>":"1","PYTHONUNBUFFERED":"1","PYDEVD_DISABLE_FILE_VALIDATION":"1"}}]}
JSON
code -n $D                                     # 新窗口, F5 无选择器 ⇒ 必中这条
xdotool windowactivate $(wmctrl -l | awk '/mfdbg/{print $1}') && sleep 2 && xdotool key --clearmodifiers F5
```
- 上述临时窗口**只在他还没有窗口 / 明确允许新开时**用(好处: 不动仓库配置 · 无选择器 · 关窗即净);
  他已有窗口 ⇒ 按上面定式改他那一个, 不要多留窗口(他会要求「关掉没用的」, 而断点会话所在窗口不能关)。
- 窗口标题带文件夹名(`Welcome - mfdbg - Visual Studio Code`), 用 `wmctrl -l | grep <名>` 取窗口 id 再 `xdotool windowactivate <id>`,
  别用 `xdotool search --class code | head -1`(会拿到别的窗口, 报 `XGetWindowProperty[_NET_WM_DESKTOP] failed`)。
- 停下来之后把入口文件摆到眼前: `code -r --goto /abs/path/nodes/library.py:<行>`(调试器已跳到该文件时这步只为对齐光标)。

### 调试一个**画布/常驻节点**: 默认跑真实常驻循环 (他否过小 runner)
🔴 **默认 = 跑真实循环, 不要自造小 runner**: 老倪原话「不要这个单独 debug的py文件，要正常状态空间运行，我要看到全貌，不要断章取义」。
他要在**全体工程的正常运行逻辑**里看断点: `program` 指常驻入口(本项目 `tools/ss_canvas_loop.py`, 与部署到 550C 的是同一份),
栈就是 `main(ss_canvas_loop) → project.step → node.compute → <节点实现> → <算法函数>`, 才有说服力。
小 runner 只在**他明确说"就看这一个节点"**时用; 用完 `rm` 掉, 别留在 `tools/` 里(他会看到并要求删)。
- 跑真循环要**关掉副作用**: 加 `"ZMAX_DISPATCH_INPROC": "0"` 进 launch env, 否则停在断点上时下游可能真派发技能/发指令;
  回复里主动交代这一条("技能派发已关, 停着看时不会真下发")。
- 真循环一拍照完可能几十秒(全量 pass), 命中前 py-spy 会抓到 `node.step`/网络 `connect` —— 那不是没停, **轮询等**它到锚点。
- 小 runner 只在**他明确说"就看这一个节点"**时才有位置: 写 `tools/debug_node_<名>.py`(import 节点模块 → 造最小 ctx `{"log": print}` → 调一次), launch 的 `program` 指它; 用完 `rm` 掉。**默认绝不走这条** —— 他要的是"全貌", 小 runner 会被当场判"断章取义"。
- 🔴 **program 不许指 GUI**(`studio.py` / 带 GUI 的 `state_space_sim*.py` 入口): 他明确「不用跟 GUI 一起调试，就是状态空间工程，跟部署到 550C 的工程一样」。GUI 的 ▶运行 是 demo 播放(`execute_node_logic(demo=True)` 不执行节点真函数), 断点永不命中; 只有引擎/画布循环入口才真调节点。
- 🔴 **「同一个工程」要按算法文件核, 不按路径核**: 本机与 550C 的节点壳位置常不一致(实测本机 `middleware/nodes/impl/ss_sensor.py` 调 `perception.fuse_sensors`, 550C 仍是 `engineering/nodes/library.py`), 只比节点文件路径会得出"代码不一样"的错结论。核法: 各机 `grep -rl 'def node_<fn>' src` 找真实壳, 再对**算法文件**(`policies/left_right/state_space/*.py`)逐个 md5 对照; 算法文件一致即同源, 壳位置不同只是布局差异, 要在回复里点明。
- 🔴 **断点锚点放"算法实现"的第一行, 不放画布/派发层的节点函数**。派发层节点(如 `engineering/nodes/library.py::node_xx`)
  只做 ensure/日志/转手, 停在那里等于让他看壳 —— 他会当场质疑「节点是这个文件么? 应该是**算法**里」。
  定式: 算法侧 `state_space/<算法>.py` 的入口函数第一行放门控 `_debug_stop()`, 派发层删掉门控、只留一行注释指向它
  (`# 断点不在这里, 在 <算法>.py 的 <函数>()`)。锚点放入口第一行(还没做任何事), 他看到的变量就是原始入参。
- 🔴 **门控要内联在目标行, 不要抽成 `_debug_stop()` helper**: 抽成 helper 后暂停帧落在 helper 里
  (`_debug_stop (x.py:422)` ← 真正的算法函数), 栈顶不是他要看的函数; 他会把目标函数整段贴过来要求
  「在这里设置断点, 别瞎跳」, 所以**他贴哪几行就停哪几行**, 内联成
  `if os.environ.get("ZMAX_DEBUG_<TAG>") == "1": import debugpy; debugpy.breakpoint()` 直插函数体第一条语句,
  栈顶才是 `fuse_sensors (perception.py:47)` 这种"函数名 + 本行"。同时 `import os` 要真在该文件里(算法文件常只 import numpy)。
- **多级门控**: `ZMAX_DEBUG_<TAG>=1` 只停入口, `=2` 再停"真正下发(训练/执行)"那层; 用一个 env 值分档,
  比多开几条 launch 配置好维护, 也让他能自己要求"再往下钻一层"。改完把派发层与算法层一起 py_compile。
- 🔴 **只拷/只改节点文件会挂在兄弟模块上**: 包的 `__init__.py` 常 `from . import library`, 而 `library.py` import 同目录几十个 `*_impl` ⇒ 缺一个就报
  `ImportError: cannot import name 'X' from partially initialized module 'pkg.nodes' (most likely due to a circular import)` —— 看着像循环 import, 实为**缺文件**。
  先把整目录 `.py` 补齐(`rsync -a --include='*.py' --exclude='*' <源>/nodes/ <目标>/nodes/`), 再谈代码问题。
- **无 GUI 也能证明门控断点真停**: `printf 'c\n' | ZMAX_DEBUG_<TAG>=1 <venv>/python tools/debug_node_x.py`, 输出里出现 `> /path/file.py(NN)func()` 即已停在锚点(Pdb 报的行号常比 `breakpoint()` 那行大 1, 报行号按实际输出说)。

## 一·五、"每个周期都要进入"的断点锚(热循环 / 调度器)

他要「在这里加一个断点, 每个周期都能进」时, **不要让他自己去点 F9** —— 在代码里放锚 + 开关:

- **锚行 = 函数体第一条可执行语句, 不是收口 `return`**。带否决/异常早退的函数里, 收口 return 不是每拍都到。
  实测 `ActionModulator.decide`: 正常周期执行 89 行并命中收口行 1 次; 残差否决周期只执行 8 行就在 `return _zero` 早退,
  收口行命中 **0** 次。顺带加一个真有用的计数(`self.n_cycle += 1`)并写进快照 —— 断住时能在监视窗口看"第几周期",
  而不是加一行纯装饰的 `pass`(那种改动经不起"这行有什么意义"的追问)。
- **开关用 env + 文件双触发**: env 便于 launch 里固定, 文件(`/tmp/zmax_stop_at_<tag>`)便于当场开/关不重启。
  跑长流程前**先删触发器文件**, 否则每拍都停, 现场看起来就是"卡死"。
- **用 `sys.settrace` 自证锚行真的会执行**(比读代码可靠, 也顺手能证明"收口 return 会不会被跳到"):
  ```python
  hits = {}
  def tr(f, ev, a):
      if ev == 'line' and f.f_code.co_filename == TARGET:
          hits[f.f_lineno] = hits.get(f.f_lineno, 0) + 1
      return tr
  sys.settrace(tr); obj.method(...); sys.settrace(None); print(hits)
  ```
  注意 trace 开始前函数入口行已执行 ⇒ 入口行计数为 0 是正常的, 结论按"入口之后的行"判。
- 🔴 **进程不会热加载改过的代码**。「加了断点怎么还不停」先分四种病因, 不要让他反复按 F5 试:
  ① 他的调试会话在你改文件**之前**就起了(必须重起会话); ② 没有触发器/门控变量; ③ 上一轮"证明了会停"是在**你的终端**用 pdb, 他的 VSCode 根本看不到;
  ④ **他打开的那份文件不是被加载的那份**(同函数在仓库里有多份副本);
  ⑤ **真正在 tick 的不是他那个调试进程**(见下一条, 最常见也最像"灵异");
  ⑥ **目标函数一次都没被调用** —— 上游节点在调用它之前就"缺输入直通"返回了。实测 `sssched` 日志刷了 1520 条
     `缺前馈 (in6/in9 都没有数值) ⇒ 直通, 调制器未生效`, 而 `ssff` 明明打出 `u_ff=[-0.364,-0.022,-0.079,0]`;
     根因是端口载荷**本身就是业务字典**(`{"kind":"u_ff","u_ff":[...]}`), 而读端口的地方写的是
     `v = pv.get("value") if isinstance(pv, dict) else pv` —— 没有 `value` 键就得到 `None`, 后面的字段扫描整段跳过。
     修法 `pv.get("value", pv)`。诊断动作固定两步: ①`grep -c '<直通/未生效/未调用 的字样>' <引擎日志>`;
     ②真调一次该节点 `run(ctx)` 看返回是 `kind=<正常>` 还是 `*_skipped` —— 少走这两步会一直怀疑 VSCode。
  ⑦ **单线程档把"后台线程"改成当场内联 ⇒ 主线程卡在网络调用, 目标函数永远轮不到**。
     单线程调试档里异步辅助函数通常走 `spawn_or_inline()` 的 inline 分支(`thread_policy.py`),
     于是 VLM/LLM/HTTP 节点的"后台不阻塞"变成**同步阻塞**: 一次请求按 `SS_VLM_TIMEOUT` 默认 60s 等,
     整拍卡在 `urlopen → connect`, 下游 `decide()` 一拍都执行不到 ⇒ 那条链上任何断点都不进,
     而且 env、行号、进程归属全是对的 —— 只有栈能看出来。
     判据(唯一可信): `sudo py-spy dump --pid <debuggee>` 主线程栈里出现
     `create_connection/urlopen → <api>.py → spawn_or_inline → node_xxx → project.step → main`,
     说明 tick 没走完, 不是断点问题。
     修法: 给该节点加短路闸 `if os.environ.get("ZMAX_LLM_OFF") == "1": return True`(打一行"已短路"),
     并在**调试配置**里同时设 `ZMAX_LLM_OFF=1` + 把远端超时压到 8s 级; 生产/多线程档不设这两个 env。
  ⑧ **还有第二个进程在写同一批状态文件** ⇒ 你看到的是别人的输出。`zmax_data/ss_live/*.json` 与
     `skill_calls.log` 里常带 `pid` 字段: 它不等于调试进程 pid 就说明另有一个常驻引擎
     (如 `zmax-ss-engine-loop.service`) 在写。先 `systemctl stop` 那个 unit 再取样, 否则
     `n_cycle`/`state` 永远停在别人的值上, 你会误判"断点没进"。
  ⑧b **目标函数跑在 systemd 常驻 HTTP 服务里 ⇒ 断点永远不进**: 走 HTTP 的调用脚本 (curl、`manifold_scene_demo.py` 等)
     只把请求发给服务进程 (如 `zmax-space-8888`), 调试会话里的模块没被调用——用户会反复问「断点怎么不进」。
     修法 = 写离线入口脚本 (如 `tools/manifold_plan_debug.py` / `tools/manifold_correct_debug.py`): 先 `os.chdir(仓库根)`
     (对齐 systemd WorkingDirectory) + `sys.path.insert(0, tools目录)` 再 `import <service_module>` 直接调目标函数
     (post_constraints→post_plan→post_correct), `.vscode/launch.json` 加 type=python 配置指向它 (justMyCode=true)。
     这不违背「常驻画布节点要看全貌不要小 runner」: 用户明确要自己单步某个算法/接口函数时离线直调就是对的;
     回复里说清「离线进程里的配置/管道编号(_CFG/_COR)与 8888 服务不是一套」。
     `.vscode/` 若在 .gitignore 但 launch.json 已跟踪，提交配置要 `git add -f .vscode/launch.json`; 开文件用 `code -r -g <abs>:<line>`，用 `wmctrl -l` 确认窗口标题。
  ⑨ **import 走的是软链/别名 ⇒ 断点文件和执行文件不是同一个路径**。节点壳 `from .plan_impl import run`,
     而 `plan_impl.py` 是指向 `policies/left_right/state_space/motion_plan.py` 的软链 ⇒ `run.__code__.co_filename`
     是 `.../nodes/impl/plan_impl.py`, 在 `state_space/motion_plan.py` 里下的红点匹配不上, 一行都不停。
     判据: `py-spy dump` 栈里出现 `plan_impl.py:502`, 而你以为在调 `motion_plan.py`; 或自查
     `inspect.getsourcefile(...)` / `run.__code__.co_filename`。修法 = 节点壳**直连真文件 import**
     (`from lerobot.policies.left_right.state_space.motion_plan import run`), 软链只留给外部兼容;
     改完 `co_filename` 必须显示真路径才算绑得上。
  ⑩ **节点根本不在"调试核心链"里 ⇒ 每拍都被跳过**。常驻循环只跑 `ZMAX_CORE_IDS` 白名单,
     而 `ZMAX_FULL_EVERY` 又被设成 999999(全量 pass 永不发生) ⇒ 白名单外的节点全场 0 次调用。
     判据两条, 都很便宜: ①引擎启动那行 `其余拍只跑核心链 a,b,c,...` 逐字对一眼有没有你的节点 id;
     ②按节点前缀数日志 `tail -c 400000 <log> | grep -ac '^\[<node_id>\]'` 得 0, 而同拍别的节点几百次。
     修法 = 把节点 id 加进入口脚本里的 `ZMAX_CORE_IDS`(改 start.py 这类入口, 不是改引擎默认值),
     **改完必须重起会话** —— env 在进程启动时就固定了。
  ⑪ **多个上游写同一个输入端口 ⇒ 后写覆盖, 目标/载荷恒为 None, 函数在早退分支 return**。
     实测 `n_moveit.in1` 上挂了 5 条线(4 个技能 + 安全限幅), 有效值只剩最后一个(None) ⇒ 每拍日志
     `无目标(只报可用性)` 并 `return`, 函数**末尾**那几行(出段表后的 status/print/return)永远执行不到。
     这不是断点问题: 先让该端口拿到值(按代码设计把技能分线到 in4..in11, 代码注释里通常已写明分线理由),
     再谈断点。诊断动作: `grep -a '<早退日志字样>' <log> | tail -3` —— 每拍都是早退字样即命中此因。
  ⑫ **debugpy 定不到就改用“哨兵写日志”定位, 不要再猜断点**: 把门控那行临时改成
     `open('/tmp/zbrk.log','a').write('%s:%d\n' % (__file__, <行号或函数名>))`, 用**真实入口**跑一轮,
     日志里出现的行就是实际执行路径。实测一次就定死 INTACT 链: `intact_worker.py:219(Runtime.act)` →
     `jepa.py:648(get_action)` → `47(encode)×2` → `324(rollout_one_step)×8` → `77(predict)×8`,
     证明断点位置全对、问题在调试会话侧。判据: 哨兵日志有、DAP/py-spy 看不到停 ⇒ 查会话(旧字节码/旧进程/端口),
     反之哨兵也没有 ⇒ 函数根本未被调用。验完立刻换回门控 `debugpy.breakpoint()`, **哨兵不能留在源码里**。
  如实说清是哪一条, 并给出下一步(重起 / 删触发器 / 由他按 F5)。
- 🔴 **断点"永远不进"先查: 是不是另一个进程在替你跑同一个循环?** 常驻工程常被 GUI 看门狗/服务管理器托管 ——
  他的 F5 会话只是个空壳, 10Hz 循环跑在**别的 pid** 里(实测 `ss_canvas_loop.py` PPID=1, kill 掉 12s 内自动重生一个新的)。
  断点绑的是调试会话里的模块, 计算在另一个进程 ⇒ 一行都不会停。取证与修法:
  ```bash
  pgrep -af '<引擎入口>'            # 有 PPID=1 的独立实例 = 就是它在 tick
  kill -TERM <pid>; sleep 12; pgrep -af '<引擎入口>'   # 又活了 ⇒ 有看门狗在托管
  ```
  根治 = **两个入口共用同一把 flock**, 但**只有入口(start.py)持锁, 从属引擎只探测不持锁** ——
  反过来让引擎持锁会死在另一个坑里: 看门狗拉起的引擎抢先把 pid 写进锁, 用户按 F5 的入口被自己的引擎挡成
  `⛔ 已有工程入口在运行` (实测 14:47 起每一轮都这样), 他只会看到「怎么自己断了」。
  ```python
  # 引擎 main(): 只探测"入口是否已接管", 拿到锁立刻 LOCK_UN 放掉; 探测失败 ⇒ 本引擎让位
  def _entry_running():
      try:
          fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
          fcntl.flock(fh.fileno(), fcntl.LOCK_UN)      # 探测完立刻放, 绝不常驻持有
          return False
      except OSError:
          return True
  ```
  - ⚠️ fcntl 模块别挂在文件对象上 (`_io.TextIOWrapper` 不许自定义属性 ⇒ 每拍抛异常被外层 except 吞掉,
    表现就是"让位闸装了却从不让位"); 用独立变量存。
  - ⚠️ **只写在主循环里会迟一整拍**: 画布载入/慢节点一拍可 8~30s, 那期间两个引擎同时在写状态。
    用 daemon 线程 0.5s 一拍查, 命中即 `os._exit(0)`; 主循环里那处保留也无害。
  - ⚠️ **判"锁在谁手里"不要用 `fuser`**: 它列的是"打开该文件的进程", 探测式引擎每拍都会打开它 ⇒
    你会对着一个不持锁的 pid 说"锁被它占了"。判据只有一条: 自己 `flock(LOCK_EX|LOCK_NB)` 试一次。
  顺序必须是**他先 F5 拿到锁 → 你再 kill 老引擎**; 反过来 kill 完看门狗立刻重生一个, 而锁还空着 ⇒ 又变成它在跑。
  ⚠️ `if __name__ == "__main__": main()` 会丢弃返回值 ⇒ 闸拒绝时退出码仍是 0、看不出被挡; 写成 `sys.exit(main())`
  (或 `_rc = main(); if _rc: sys.exit(_rc)`)让退出码可见, 否则你自己验闸时会误判"没生效"。
- 🔴 **先查"同一个函数有几份副本", 再谈断点没进**: 老工程里 `policies/.../cognition.py` 常有 3 份
  (`src/` 最新 / `zmax_data/staging_<repo>/src/` 与 `external/<fork>/src/` 是旧快照), 画布节点 json 又常常
  **没有 `file` 字段**(实体只有 `{id, name, type}`), 加载器按节点 id 解析实现 ⇒ 编辑器里断点绑的副本可能根本不在执行链上。
  ```bash
  find . -name '<module>.py' -not -path './.git/*' -exec md5sum {} \; | sort      # 几份/各是什么时间
  grep -n "<id>" <工程 json>                                                       # 节点有没有 file 字段
  ```
  判据: 只有 `src/` 下那份是活的; `zmax_data/staging_*`、`external/*` 一律视为历史快照, 别在那里下断点。
- **别靠猜节点绑到哪个文件, 跑现成的断点审计**: `tools/node_breakpoint_audit.py` / `tools/canvas_node_audit.py`
  会产出 `zmax_data/deliverables/*/reports_archive/node_breakpoints.json`, 每行带 `open_file`(编辑器打开的那份)、
  `real_file`/`real_line`(真正执行的)、`open_bindable`、`verdict` —— 直接告诉他"断点该下在哪个文件第几行"。
  `tools/dap_probe_breakpoint.py` 只在 `debugpy --listen 127.0.0.1:5678` 的会话上可用(**端口写死**);
  他是从 VSCode F5 起的会话, DAP 端口是私有的 ⇒ 那条路只能由他按 F5 验, 你改用审计 json + `sys.settrace` 取证。

### 断点不进(续): 单文件页面/HTTP 服务里，先确认"这条路由被谁触发"

- **先用 VSCode 自己存的断点定位他打在哪一行**，别凭上一轮记忆猜：
  ```python
  import sqlite3, json, glob
  for db in glob.glob('/home/<u>/.config/Code/User/workspaceStorage/*/state.vscdb'):
      v = sqlite3.connect(db).execute("select value from ItemTable where key='debug.breakpoint'").fetchone()
      if v:  [print(b['enabled'], b['uri']['fsPath'], b['lineNumber']) for b in json.loads(v[0])]
  ```
  `lineNumber` 是 1-based。常见情形：红点打在**只有特定请求才执行**的处理器里（如页面模块里 `plan_payload()` 只在 `GET .../plan.json` 或点"完整动作"按钮时才被调，而 `GET /page` 首次只调 `scene_payload()`）⇒ 打开页面永远不停，不是环境坏了。
- **修法二选一，先验再回话**：① 把断点挪到首次加载必调的 payload 函数首行；② 直接 `curl` 那个路由触发：`curl -m 6 -o /dev/null -w '%{http_code}\n' <url>`，挂住到超时(rc=28) 基本就是停在断点。
- **暂停的证据（不用 py-spy）**：debugpy 命中断点会挂起该进程**所有**线程 ⇒ `ThreadingHTTPServer` 调试实例连 `/healthz` 都超时（同端口 `code:000`）；请求一出就超时 + health 也不回 = 已停；health 正常回 = 没停（那条请求只是慢/卡在别处）。继续(F5)后你那条挂住的 curl 才会返回 —— 别因为超时就重发或再触发一次。

## 一·六、验收口径: 只认"链路末端在动", 不认"配置生效"

改完配置/代码说"可以了"之前, 必须拿到**目标链路执行过的计数证据**, 否则下一次就是他一句
「你不是说可以了么?」。配置生效(`env` 进了进程、`enforce()` 打出 `torch=1`)只证明前半段。
- 硬指标: 计数快照两次采样递增(`n_cycle` / 调用计数 / 该函数写入的 json mtime 前移)。
  报"还在 0"比报"已生效"强, 他至少知道下一步该查哪。
- env 到没到进程要直接读 `/proc/<pid>/environ`(不是读 launch 文件推断):
  `tr '\0' '\n' < /proc/<pid>/environ | grep -E 'ZMAX_SINGLE_THREAD|ZMAX_LLM_OFF'`。
- 插入锚点/改代码后**行号整体偏移**: 报行号前重新 `grep -n '<目标语句>' <file>`, 不许复用上一轮行号
  (实测同一句 `return u, f"阶段 {st}{tag}"` 在插入 14 行锚点后从 573 变成 587, 他按 573 点红点自然不进)。

## 一·七、"逐行单步" vs "一直跑到结束": 两种诉求, 两套驱动

他说"不是 F5 到断点"时, 要的是**每一行源码停一次**, 不是继续到断点 —— 别再用断点 + F5 糊弄:
- 配置里加 `"stopOnEntry": true` ⇒ 会话一起来就停在第一行, 不用先下任何断点。
- 之后用 `F10`(Step Over) 推: `for i in $(seq 1 N); do xdotool key --clearmodifiers F10; sleep 1.0; done`。
- **步数别靠猜**: 让被调试脚本每步往 `/tmp/<tag>_step.log` 追加一行、结束写 `DONE`, 驱动写成
  `while ! grep -q DONE /tmp/<tag>_step.log; do xdotool key --clearmodifiers F10; sleep 1.0; done` —— 程序自然结束即停按, 不会多按/少按。
- ⚠️ **实际节拍不等于 sleep 值**: xdotool + 调试器开销实测 ~0.1~0.8s/次。先跑 30 秒数一次真实吞吐(节点/秒), 再用实测值反推另一侧(画布/日志)的间隔; 拿标称 1.0s 假设两条线同步, 实测会差出十几个节点。
- 🔴 **开跑前先 `ctrl+shift+p → Remove All Breakpoints`**: 残留红点会让长跑在第 N 步静默停住, 日志停止增长、看着像卡死(实测停在技能实现的 `def clamp` 上, 前 69 个节点正常, 第 70 个再无输出)。诊断只需看一眼编辑器停在哪个文件。
- 要"一次跑完全部节点"而不是逐行: 同样先清断点, 再用 `F5` 跑到底; 两种模式别混在同一个会话里, 中途切换先 `shift+F5` 重起。
- 🔴 **「走遍每个节点」= 真执行节点实现, 不是只解析注册表的驱动**: 只打印 `registry.match_node(name)` 的 stepper 会被当场否("step86 debug循环")。
  他要的是与画布双击**同一条派发链** `runtime.execute_node_logic(module, node)` 真调算法, 且日志行带真实结果(检测数/mAP/位姿/产物路径);
  占位或推导出来的数字等于没跑。
  ```python
  class _StubModule:                    # execute_node_logic 的最小契约
      _trace_nodes = False
      def _log(self, m): print("    ·", m, flush=True)
  order, names = canvas["exec"]["order"], canvas["exec"]["names"]   # 顺序与命名都取自画布
  node = dict(by_name[nm]); node["name"] = nm
  runtime.execute_node_logic(_StubModule(), node, label=nid)
  ```
- 🔴 **每节点超时保护: 主线程 + 守卫式 SIGALRM, 别用线程看门狗**: 节点里常有 Qt/锁/ctypes, 丢进 worker 线程 `join(timeout)` 会真卡住
  (主线程等锁); 而裸 `signal.alarm` + handler 里直接 `raise` 会在**保护区外**(日志、except 分支)抛到顶, 把整轮打死。
  定式: `_GUARD["on"]` 只在调用前后置 True, handler 内 `if not _GUARD["on"]: return`, `finally` 里复位并 `alarm(0)`;
  `except _Timeout` 记 timeout 后继续下一个节点, 不中断整轮。
- 批量跑节点前先 `socket.setdefaulttimeout(3)`(与画布单步同口径), 否则一个远端不可达节点会把整轮无限挂住。
- **训练段启动前做两项预检**, 否则白等: ①GPU 空闲 ≥ 该层门槛(实测 8GB 卡 L4/L3 要 6000MB, 控制台+引擎常占 4.5~4.8GB ⇒ 要先关 GUI);
  ②数据集文件真存在(`<cache>/datasets/<name>.h5`; 缺了训练脚本报 `FileNotFoundError: Cannot resolve '<name>'`)。预检不过就直接报, 别让它掉进几百秒的等 GPU 循环。

## 一·八、重模型节点(torch/INTACT/JEPA)在调试器下会把进程打死

现象: 长跑固定停在**同一个重模型节点**(实测第 32 号 INTACT), 用户说「又卡住 / debug 又退出了」, 且 `ps` 里进程**已经不存在** ——
那不是暂停, 是进程被 abort 掉了。判据只有一条: 开跑前 `faulthandler.enable(open('/tmp/ss_fatal.log','a'), all_threads=True)`
并在 `__main__` 外层包一层 `try/except BaseException` 写同一文件; 复现一次看头部:

```
Fatal Python error: Aborted        ← 不是 Python 异常, except 抓不到
栈: debugpy/pydevd 内部 … → intact_worker.py:2xx act → model_adapter.get_action
    → node.step → service.run_once → intact.py node_intact
```

根因: pydevd 的 tracing 钻进 torch/`_pydevd_bundle` 的 C 扩展时 abort。**是否 abort 取决于会话是否正在 step/trace 进 torch**：
实测 `justMyCode:true`、只按 F5 继续不逐步进入 torch 时，同一调试进程内 INTACT+LoRA2+DiT+SmolVLA+YOLO
全真前向可以跑完并 exit 0；但逐步进入 torch 仍可能 abort ⇒ **先做第 3 条对照组实测**，再决定是否 skip。
若实测 abort，进程内没有可靠开关能救 —— `sys.settrace(None)` 临时摘 tracing、`PYDEVD_USE_FRAME_EVAL=NO`、
`PYDEVD_USE_CYTHON=NO`、`OMP/MKL_NUM_THREADS=1` 全部试过，仍在同一个节点 abort。可行的只有两条：

0. **调试会话下跳过重模型节点，真推理走不带调试器的命令行**（推荐，链路仍能走完、栈仍完整）：
   守卫用 **env 判据**，不要用 `sys.gettrace()`（VSCode 下可能为 None，守卫静默不生效）：
   ```python
   _dbg = (sys.gettrace() is not None) or ("pydevd" in sys.modules) or \
          str(os.environ.get("ZMAX_DEBUG_SESSION", "0")) in ("1", "true", "yes")
   if _dbg and str(os.environ.get("ZMAX_INTACT_UNDER_DBG", "skip")) == "skip":
       return <空结果, 标 skipped_under_debugger>      # 要让用户知道是跳过不是算出来
   ```
   launch env 里一次性给全：`ZMAX_DEBUG_SESSION=1` + `ZMAX_INTACT_UNDER_DBG=skip` +
   `ZMAX_SMOLVLA_UNDER_DBG=skip` + `ZMAX_VLM_UNDER_DBG=skip`（每个模型一个开关，因为它们是不同入口）。
   🔴 **守卫要下在每一个模型入口**：`service.ensure_ready`（加载权重）与 `service.run_once`（推理）是两条独立路径，
   只拦一条仍会 abort；节点实现（`intact.py` / `intact_dec` / `ss_lora_l3.py` / `ss_vlm.py`）直接调模型的也要各自加。
   🔴 **插守卫别用文档字符串下标定位**：按 `"""` 搜索插代码会插进相邻函数的 docstring 里，`py_compile` 通过但守卫永不执行
   （症状：以为修好了，仍在同一节点 abort）。用函数体第一条真实语句做锚，写完 `grep -n` 回读确认它在目标函数体内。
1. **把模型放子进程**（要“单步 + 真推理”同时成立时唯一的办法）：会话不再被 torch 打死，代价是调用栈在模型边界断开。

1b. **同接口噪声权重把它接回进程内**（既要“栈里能看到 forward”，又不要重打真权重时用）：照着模型真实调用面写一个极小 `nn.Module`
   （实测 INTACT：`obs(64) → 128 → 64 → chunk·act(200) → reshape(8,25)`），随机权重落盘，用 env 切换（`ZMAX_INTACT_NOISE=1`），
   在 `service.run_once` 的跳过判断**之后**走噪声分支，返回 `trained=True` 但 `source='noise_*'`。实测 0.03–0.17s，
   栈里能看到 `run_once → predict_action_chunk → Forward → nn.Linear`。噪声权重只证明接口与调用链，**不能在回复里把它当推理结果**；
   换真 ckpt 时接口不变。

⚠️ **全部 skip 会让 callstack 只剩空壳节点** —— 用户会追问「policies 呢？intact 呢？yolo 呢？」。
能用真权重的就真跑（SmolVLA ~13s、VLM 编码器都可在调试器下跑），只有会 abort 的那个才换成噪声/子进程；
同时 `justMyCode:false`（否则库帧被过滤）与 `subProcess:false`。

⚠️ **一轮跑完 exit 134 + `Aborted (core dumped)`** 是解释器析构 torch，不是任务失败：入口 `try/except` 包 `main()`，
末尾 `sys.stdout.flush(); os._exit(rc)` 硬退，绕开析构。

2. `"subProcess": false` —— 否则 VSCode 会自动 attach 到模型拉起的子进程（日志里 `attach … Subprocess 70xxxx`），
   几秒后主会话一起结束，看着就像“跑到某节点 debug 退出”。

3. ⚠️ **先做对照组再动代码**: 同一份 env 用命令行跑全链路 `exit 0`, 而调试器下固定死在同一节点 ⇒ 结论是“调试器 × torch”,
   不是节点算法坏了。另外两个假死因要先排除：节点在等外部状态（如 `sw_intact` 轮询 `model_calls`，上限写死 300s ⇒
   真像卡死，给它一个 `ZMAX_SW_WAIT_S=8` 这类 env 限时）；调试下 `signal.alarm` 看门狗与 debugpy 信号冲突 ⇒ 超时保护里先
   `if sys.gettrace() is not None or "pydevd" in sys.modules: return fn()` 跳过看门狗。

⚠️ **同一份 env 用命令行跑是对照组**: `python tools/<runner>.py` 86 节点全跑完 exit 0,
而调试器下固定死在第 32 号 ⇒ 结论是"调试器 × torch", 不是节点算法坏了。先做这个对照再动代码。

⚠️ **别给调试会话配 SIGALRM 看门狗**: `signal.alarm` 与 debugpy 自己的信号处理冲突, 会把会话带崩。
定式: 超时保护里先判 `if sys.gettrace() is not None or "pydevd" in sys.modules: return fn()` —— 调试下跳过看门狗,
命令行下照常生效。

## 一·九、让 callstack 看得见“整条流水线”（嵌套钩子链）

用户说「callstack 看不到 86 个节点的调用关系」时，平铺 `for i, node in enumerate(seq)` 的栈永远只有 1 层 —— 要改成
**嵌套钩子链**：每层先跑本节点，再调下一层，本层不返回。做法、命名坑、断点编号、验证脚本都在
`references/callstack-visible-hook-chain.md`。
关键三条先记住：
- 钩子必须是**真实文件里的真函数**（由脚本从画布顺序生成），`exec` 生成的函数在栈里显示 `<string>`，点不进源码。
- 钩子名只能用 ASCII 字母数字/下划线/CJK 表意字；`str.isalnum()` 会放过 `⑥`、全角括号，`-` 也非法 ⇒ 生成即 `SyntaxError`。
- 断点下在钩子文件的各个 `def` 行，面板就按 `node_01_…`…`node_86_…` 列出，用户可自己勾选。

### 断点要停在“所有调用都还在栈上”的那一刻（下发前一行）
用户要「在即将发出控制指令之前断住，从 callstack 看到所有调用」时，**下发动作必须写在本层最深处**
（如钩子链里 `i == len(seq)` 的那层 `_step` 内），停在那里栈才是 `node_01…node_86 + main`（实测 91–92 层）；
放在外层 `for` 循环里发，栈只有 `main → dispatch` 两层，用户会立刻回「看不到前面的节点」。
- 两条要求会打架：「点继续马上看到手臂动」要求下发放外层早执行；「看到完整 86 层」要求放最深层。
  **以栈深为先**，并在回复里明说“动作发生在这一轮 86 节点跑完之后”。
- 自证栈深不靠猜：在那一行 `len(inspect.stack())` 或沿 `sys._getframe()` 向上打 `co_name`，报给用户“栈帧 92 层、顶→底 node_86…node_01”。
- 面板里固定是「N 条节点断点（全 false，让他自己勾）+ 1 条开启的下发前断点」；写完把条数报出来并提醒 `Reload Window`。
- 🔴 **“每周期只停一次”要靠代码结构保证，不能靠断点**：下发内部带重试（如流形单拍位移受限，要补拍到目标位移）时，
  断点打在内层重试行会一个周期停 3~4 次。定式 = 把重试封进一个函数（`_larm_advance(fn, cm)`），断点打**它的调用行**，
  用户按一次继续 = 抬一格 + 跑一整轮，不会再撞进重试里。

### 往断点面板批量写条目（用户要“看得见、自己能开关”）
断点真源是 `workspaceStorage/<ws>/state.vscdb` 的 `debug.breakpoint`，值是 JSON 数组。**元素形状有两代，写错代就永远不显示**：
```json
// 旧代（有的版本/旧文档这样写）—— 在新版 VSCode 里写进去面板照样空白
{"id":"<uuid>","enabled":true,
 "location":{"uri":{"$mid":1,"path":"/abs/f.py","scheme":"file"},
             "range":{"start":{"line":N,"character":0},"end":{"line":N,"character":0}}}}

// 现役（当前版本实际写的，照抄它自己存的条目）—— 顶层 uri + lineNumber，1-based
{"id":"<uuid>","enabled":true,
 "uri":{"$mid":1,"fsPath":"/abs/f.py","external":"file:///abs/f.py",
        "path":"/abs/f.py","scheme":"file"},
 "lineNumber":N}
```
- **不要靠猜格式**：先只读查一条 VSCode 自己存的断点（`select value from ItemTable where key='debug.breakpoint'`），
  照它的键名写；用户已在编辑器里点过一个红点时这条最省事。
- 🔴 **VSCode 运行期写库一定被覆盖**：断点表在内存里，退出/重载时用内存回写磁盘。必须 **先关窗口再写，写完再启动**：
  ```bash
  pkill -TERM -f "/usr/share/code/code"; sleep 3   # 还活着就 -KILL
  python tools/<writer>.py                          # 关着写
  nohup /usr/share/code/code --new-window <项目> >/tmp/vscode_start.log 2>&1 &
  ```
  写完立刻用同一条 SQL 回读条数（启动后再回读一次），报给用户“N 条 / 启用 M 条”才算交付。
- 🔴 **`workspaceStorage/<hash>` 与工程目录的对应关系看 `workspace.json` 的 `folder`**，不是看最新修改时间：
  没有 `workspace.json` 的多半是空窗口/临时窗口 —— 往那里写 86 条，用户面板里一条都看不到（本次就是这么白跑的）。
  不确定就往**所有** `*/state.vscdb` 都写（保留各自原有条目，按 uri 去重），再让用户重载。
- 写前 `cp state.vscdb state.vscdb.bak_<时间>`；`sqlite3` CLI 可能没装，用 Python `sqlite3` 模块。
- 批量写 86 条、只 `enabled:true` 用户要停的那几条（常见是第 1 与最后一条），其余留着停用——他会自己勾，
  不要每次重新问。
- **面板实在写不进去时的兜底是代码级断点**：节点函数首行调 `_bp(N)`，实现为
  `if "pydevd" not in sys.modules: return` + `ZMAX_BP_NODES`（如 `1,86`，`all` 全停）命中才 `breakpoint()`；
  命令行跑完全空转。面板是 UI 状态（可被覆盖/版本相关），代码锚是确定的，两者一起给最稳。
- 代码里注入的 `debugpy.breakpoint()` **不会出现在面板**，且多点注入会放大 abort 风险 ⇒ 面板方案优先。
- 不要停在 `execute_node_logic` 的 `ctx = {"module": module, ...}` 包装层（用户明确不要），要停节点实现或钩子行。

### 面板条目要能分辨是哪个节点 ⇒ 用**函数断点**，不要 N 条同文件行断点
把 86 个节点都写成同一个钩子文件的行断点时，面板里只有「ss86_hooks.py」+ 行号，用户会说
「断点也分不出来是哪个节点；重命名」——**行断点在 UI 里没有名字，函数断点有**（显示的正是函数名）。
- 写 `debug.functionbreakpoint`，名字必须是**真实存在的模块级函数名**（钩子文件里 `def node_01_数据源…`），debugpy 按名字解析：
  ```json
  [{"id":"<uuid>","name":"node_01_数据源__AR场景___仿真__","enabled":false,
    "condition":"","hitCondition":"","logMessage":""}]
  ```
- 用户说「单步就一个断点，停在模型推理函数内部」时：**函数断点全 `enabled:false`**，只留一条 `debug.breakpoint`
  指向推理函数体内的语句（如 `predict_action_chunk` 里 `return m(torch.tensor(...))`）。停在那里栈是
  `predict_action_chunk → run_once → node_intact → node_XX → … → main`，既唯一又在算法里。
- 🔴 代码级 `_bp()` 的默认名单必须是 `none`（不要 `1,86`），否则「只有 1 个断点」会被隐式节点锚破坏；
  launch env 里显式写 `ZMAX_BP_NODES=none`。
- 🔴 **想让断点名字可读, 就改函数名而不是找个近似名**: 函数断点按名字精确匹配, 名字对不上就静默不停;
  把目标函数改成表意名（如 `intact_model_inference`）并在文件末尾留 `predict_action_chunk = intact_model_inference`
  保住原调用点, 面板里显示的就是「intact_model_inference」, 栈顶也是这个名字。改完先命令行真跑一次确认链路没断。
- 三条一起给最稳：面板函数断点（他要看得见/能勾）+ 面板单条算法断点（他要停）+ 代码 `_bp()` 兜底（面板被覆盖时仍能停）。
- 写完仍然**必须关着 VSCode 写、启动后回读**；回读口径报「函数断点 N 条 / 启用 M 条 + 文件断点 K 条」。

### “单步驱动外部设备走一格”的循环（抬升/分步执行）
- 一轮 = 一整个 86 节点链 + 一次动作，`--ramp-cm N` 跑 N 轮；动作下发放**最深层**（见上）。
- 单拍位移受限时要补拍：把重试封进 `_larm_advance(fn, cm)`，断点打其调用行，用户按一次继续 = 走一格 + 跑一轮。
- 调试会话一轮太慢时先量，不要归因于脚本：实测大头是 SmolVLA 13s、2D→3D 6.3s、触觉 4.6s、YOLO 4.2s、流形 3.7s；
  再有一个 215 点回放的节点能吃 17s（用 `ZMAX_FAST=1` 跳过 + 单节点超时 5s，一轮 51s→19s）。
- 模型都要在栈里时：能真跑的真跑（`ZMAX_SMOLVLA_UNDER_DBG=run` / `ZMAX_VLM_UNDER_DBG=run`），会 abort 的用同接口噪声权重
  （`ZMAX_INTACT_NOISE=1`，0.03–0.17s，栈里仍能看到 `forward`）。skip 全部模型会让 callstack 只剩空壳节点，用户会当场追问。
- **往复，不是单向**：抬升函数的方向参数要支持 ±（`rise=True` 上升到目标、`rise=-1` 下降到目标），
  才能做 0→10cm→0 的往复；固定 `min(mm, cur+step)` 只会一直往上、到顶后不动。
- **“推理 N 轮 + 训练 1 轮”闭环**：每轮先走 1cm 再跑整条 86 节点链，N 轮后调一次训练脚本（`SS_TRAIN_TIMEOUT_S` 给大值），
  产物按周期落 `cycle_XXX.json`；测试时把超时压到几秒验闭环，别真等两小时。
- 🔴 **他会问「单步和后端逻辑一样对不」**：同一套节点注册表 + 同一张画布顺序 + 同样嵌套栈 ⇒ 逻辑同；
  差异只在四项：权重（占位/噪声 vs 正式 ckpt）、输入（快照 vs 实时）、运动（仿真 vs 真机）、`ZMAX_FAST` 跳回放。
  直接给差异表并补一句“单步验证的是接线与调用链，不代表生产数值”，不要笼统答“一样”。

### 用户手搬真机臂 → 另一侧臂跟随（示教/镜像，只读上行）
用户会提「我操作右臂，你观察，用真实数据学习训练，实时驱动左臂」。可交付的最小闭环（实测通过）：
- **位姿只读源**：本机 `GET http://127.0.0.1:39071/status` 的 `status.endInRef[:3]`（x,y,z，伴随 `jointVel`）。
  `tcp_out/latest.json` 可能不存在/停止更新，不要把它当唯一源；抓不到就报“无位姿源”，不要伪造。
- **三段式脚本一个文件**：`record`（30Hz 采样→jsonl）→ `train`（最小二乘拟合 `rz, vz, 1 → rz`，权重+lo/span/rmse 落 json）
  → `live`（10Hz 预测并 `POST /api/larm/cmd {"z": mm}`）。
- **自动切换**（他会要求“你自己判断”）：单进程 10Hz 轮询。判据只有一条分界：**读不到位姿** ⇒ 自主分支（复用 11D-CPM 往复）；**读到位姿就一直镜像**，右臂静止时左臂停在对应位置，不要自己往复。
  `|Δz| > 4mm` 只是“这一段在动”的标志（用于攒样本）；`静止 > 3s` = 一段示教结束 → 追加存盘 + 重训。
  🔴 **把“静止”当“无信号”是最容易交付错的写法**：他搬到位一停手，臂就自己摆起来，他会直接说「左臂没跟随」。
  首段还没模型时必须给**绝对映射回退**（如右臂 z 0.05–0.45 m → 左臂 0–100 mm），比增量回退更稳（增量会因起步前 Δz 缺失而不动）；
  只用拟合模型的条件要加闸（实测 `span > 0.02 m` 才用，行程太小时模型会把噪声放大成漂移）。
- **冲突要提前说**：另一个“自主进化”进程也在驱同一只臂时会打架，二选一或给其中一个加 `ZMAX_LARM_AUTO=0` 让路。
- **下发前先退播放态**：先 `POST {"play": false}` 再发 `z`，否则页面自己放轨迹盖住你的指令。
- 🔴 **`z` 会被播放态覆盖，`tipz` 不会**：回执里出现 `st: "play:N"` 时，`POST {"z": 70}` 只被记下（`z=70`），`tipz` 仍卡在旧值不动；
  改用 `POST {"tipz": 70}` 会**直接写位置并保持**（实测 20→90→45 全部到位）。做跟随/镜像一律发 `tipz`，`z` 只当“期望值”看。
- `live` 前先 `cmd_larm(0)` 并打印 seq；验收看 `GET /api/larm/cmd` 的 `seq` 递增 + `tipz` 变化，而不是看进程还在不在。
- 🔴 **先确认你发的端口就是他正看的那个页面**：同一套渲染服务常有多个实例各持自己的 `larm` 状态（实测页面在 `8788/go/ar3d/`，
  而驱动代码写的是 `8797`，于是 8797 的 seq 一直涨、他屏上的左臂纹丝不动，他会说「你要同步啊」）。
  页面里的 `fetch('/api/larm/cmd')` 是**相对它自己的 origin**，带路径前缀时真地址是 `/go/ar3d/api/larm/cmd`。
  定式：从他给的 URL 反推 origin + 前缀，先 `curl` 拿一次 `seq`，跑 5 秒再拿一次，**两端 seq 递增且 tipz 有变化**才算真同步；
  驱动脚本的 URL 用 env 覆盖（`R2L_LARM_URL`），别把端口写死。
- 同一页面若回执 `st: "play:N"`，说明它在放轨迹动盖你的指令：先 `POST {"play": false}` 再发 `z`（更好是直接发 `tipz`，见上条）。
- 🔴 **录完先验“这段到底有没有动”，再谈训练**: 落盘后立刻报 `span = ptp(位置)`；`span ≈ 0` 就别train、别报指标 ——
  实测 1698 帧 / 120s、行程 `0.000 m`，线性模型 val RMSE 也是 `0.00000`，看着像完美拟合，实际是**他搬的时机在采集窗口之外**。
  同一招还能判“位姿上报冻结”: 连续 3 次采样 6 位小数完全相同(=冻结/静止)，有微抖才是在上报。
  指标口径固定三行: 样本数+行程 · train/val RMSE · **与“增量=0”平凡基线的对比**（不对比就没法说学到了东西）。
- 🔴 **「停了还在动」按五个可能的源逐个排除，不要反复猜**（每次只用一条命令，结论写证据）：
  1) 驱动总线（如 `/tmp/zmax_mani11.json`）mtime 是否停更 + `ps` 里有没有驱动进程 —— 两者都没有 ⇒ 不是你的会话在发；
  2) 回执 `st: "play:N"` ⇒ 页面播放态，发 `{"play": false}`；
  3) 页面上那个「状态空间」开关（说明原文就是“拨到开 = 三维双臂按 `ar_cmd.json` 走帧”）⇒ 它一开就自己播，只需拨回关；
  4) **渲染服务自身的抖振**：`ar_scene_render_server.py` 的 `data.qpos[..] = base[0] + 0.003*sin(ph)`（左臂 ±3mm、50Hz 物理循环）⇒ 启动参数 `--no-jitter`；
  5) 播放源文件还在 ⇒ 把 `ar_cmd*.json` 改成**静止帧**（`a == b`、`n=1`）或先挪成 `.off`（可逆，保留 `.bak`），文件没了就无处可播。
  判“真静止”的唯一口径：**间隔 2 秒两次采样位置完全相同**；页面上看“慢下来”不算。
- 🔴 **给 systemd 服务加 `--no-jitter` 这类参数时，drop-in 会被后排序的另一个 drop-in 取消**：`ExecStart=` 重置 + 新 `ExecStart=` 是按文件名排序依次应用的，
  实测自己的 `no-jitter.conf` 被后面的文件盖掉，`systemctl show -p ExecStart` 里根本没有 `--no-jitter`，`is-active` 却正常。
  定式：drop-in 命名 `zzz-<topic>.conf` 保证最后生效，改完 `daemon-reload` + `restart`，再验**运行中的进程命令行**
  （`ps -eo args | grep -m1 <脚本> | grep -c <参数>`），不要拿 `is-active` 当时证据。

## 二、自证停住(唯一可信证据)
```bash
pgrep -f '<script 名>'                 # debugpy 起的是孙进程: adapter → launcher → <hash> script.py, 取最后一个
sudo py-spy dump --pid <pid>           # 期望: _do_wait_suspend (pydevd) → do_wait_suspend → <你的函数>
sudo py-spy dump --pid <pid> --locals  # locals 内容; numpy 显示成 <ndarray at 0x…>
```
- py-spy 跨 uid / ptrace 范围需要 sudo。
- **反查“这个节点到底跑没跑”**: 连续 dump 采样 8~10 次(间隔 0.3~0.5s), 只留主线程栈里的
  `run (<impl>.py:NN)` 汇总计数 —— 出现即真在执行, 带行号还能直接看出停在哪段。py-spy 只读,
  不会干扰他正跑着的会话, 也不会掰他的断点。
- 每次报"停在哪个文件第几行": 改代码后行号会变, 上一轮的行号不能复用。
- 无 GUI 兜底(先跑它确认门控真的生效): `ZMAX_DEBUG_<TAG>=1 python -m pdb driver.py` → `c` → `p x.shape`。

## 二·补、用户说「我进入断点了，你检查一下」: 只读截屏读调试器，别动他的会话
- 不抢光标、不按 F5/不点面板：用 `DISPLAY=:0 scrot -o /tmp/vscode_debug.png` 截图；双屏先按原图宽高裁左右半屏，再裁编辑器与左侧 Variables 区域，交 `vision_analyze` 读**黄色高亮行号、调用栈、Locals**。整图下采样会糊掉小字，必须裁区域放大后再读。
- 不要只看 `ps` 进程状态判停没停：debugpy 命中断点时线程挂在 pydevd，进程仍可能是 `S`；用截图里的 Paused/黄色行或 HTTP 请求挂起/超时判停。`py-spy dump` 仍是 `_do_wait_suspend (pydevd)` 的硬证据。
- 断点命中位置可能只是上游入口：例如停在 `_scene_vision` 入口（`with _LOCK` / `if not _ST...`）时，`run_frames` 尚未被调用；先报当前栈（`_scene_vision → scene_vision → do_POST`）和关键 Locals，再预告按 F5 才进下一层。若用户点的是「7盘摆盘」/规则融合 7 盘，当前版本会正常在开局与每次 handover 后调 YOLO（检测-only `no_plan:true`，不等 plan/IK），所以 7 盘点下去就能命中断点；只有旧的 `skip_vision:true` 会话/旧节点进程才不调用 `scene_vision/run_frames`（先看 flow payload 或重起会话）。左侧「① 视觉引导」只读、不动臂；F5 只是让调试器继续，不是启动机械臂，要动臂继续点 ②上料/7盘/教师。
- Locals 大数组默认只露首元素（如 `frames=[{side:'ringF',...}]`）；不要凭折叠摘要断言长度，展开或让用户展开 `frames` 核对 `ringF/ringB` 两帧。

## 三、让向量"有物理含义"(最常被提的要求)
他看到的不该是"55 个数", 而是 `tcp_p` / `peg_xyz` / `hole_xyz` … 各自带单位。

```python
named = {seg.name: vec[seg.start - base:seg.stop - base] for seg in SEGMENTS}
x = np.concatenate([named[s.name] for s in SEGMENTS])   # 顺序只由段表决定
self.named, self.named_units = named, {s.name: s.unit for s in SEGMENTS}
```
- 段表(`SLICE` / `layout_table()`)是唯一口径, 调用点禁止自己数下标。
- 再给 `describe(x) -> [{name, unit, idx, value, meaning}]`: 调试控制台一句 `us.describe(x)` 出带单位的表, 比让他在 Locals 里逐项点开快得多。
- **零回归是硬门槛**: `np.array_equal(新x, 旧concat)` 多组随机输入全 True 才敢说"只是可读了"。少一个/错一位下标形状不变, 下游全部数字静默错。
- **dtype 保持原样**: float64 转 float32 会引入 ~1e-8 差, "与旧口径逐位相同"就不成立。
- 段名手打必错(`grip_scalar` 不是 `gripper_scalar`): 名字从段表取。

## 四、收尾怎么说
- 三句话给全: 停在哪个文件哪行 · Locals 展开哪个键看到什么 · 调试控制台敲哪几条命令。
- 他还要往下走就预告: F5 会依次再停在哪几处, 每处哪几段非零、为什么是 0(如"无示教几何 ⇒ peg/hole=0, 几何误差 e=0")。
- 提交前 `git grep -n 'breakpoint()'` 确认剩下的都是门控版本。

## 常见坑
- 🔴 **F5 完全没反应、断点面板空白，先查 Python 扩展有没有激活**：工作区很大（venv、数据集、权重、outputs 都在仓里）时，
  扩展的 `workspaceContains` 扫描会超时，`window1/exthost/exthost.log` 里写
  `Not activating extension 'ms-python.python': Timed out while searching for 'workspaceContains' pattern` ⇒
  **调试器整个不存在**：F5 无会话、面板里一条都不显示，看着像「断点没写进去」，实际跟断点无关。
  判据两条：状态栏仍是 `Python extension loading…`；`ps` 里没有任何 `debugpy` 进程（按过 F5 也没有）。
  修：`.vscode/settings.json` 的 `search.exclude` + `files.watcherExclude` 排除 `**/gui-venv*`、`**/venv*`、`**/zmax_data`、
  `**/outputs`、`**/datasets`、`**/external`、`**/*.pt`、`**/*.mp4` 等重目录，重启窗口后日志应出现
  `_doActivateExtension ms-python.python`；再看状态栏不再显示 loading，才算能按 F5。
- 🔴 **面板只给几帧时，让断点自己把整条栈打到终端**：在断点所在的算法函数里内联一行
  `if os.environ.get("ZMAX_CALLSTACK_DUMP") == "1": print("\n".join("%02d %-38s %s:%d" % (i, f.function, f.filename.split('/')[-1], f.lineno) for i, f in enumerate(inspect.stack()[1:])), file=sys.stderr)`，
  用户要「在 callstack 里看到算法帧」时终端立刻给出 46~94 帧全链（86 节点钩子 + 模型 forward + run_once），
  不依赖面板的库帧过滤/折叠；面板折叠与否都能自证，也顺手证明「流形引擎帧在最深处」这类分支问题
  （INTACT 断点在 node_32、流形引擎在 node_86 的下发路径上，两者不是一条分支）。
- 🔴 **重启自己的跟随/驱动 helper 不要用 `pkill -f <脚本名>`**: 模式串一旦出现在**你这条命令的命令行里**（`bash -c "… pkill -f r2r_sim_follow … r2r_sim_follow.py"`），
  `pgrep -f` 会把你自己的 shell 也匹配进去 ⇒ 实测连续两次 `exit -9 / -15`，命令还没跑完就把调用方杀了（用 `[r]2r` 方括号技巧也救不了，因为同一行后半段仍含完整文件名）。
  定式 = 写一个 3 行的 launcher 脚本（`setsid <venv>/python <tool> >log 2>&1 & echo $! > /tmp/<x>.pid`），停止用 `kill -9 $(cat /tmp/<x>.pid)`；
  命令行里只出现脚本路径，不出现被管理的进程名。
- 🔴 **停止调试后机件/仿真还在动**：先看驱动总线文件（如 `/tmp/zmax_mani11.json`）mtime 是否停更 + `ps` 有无驱动进程；
  两者都没有 ⇒ 不是你的会话在发命令，是渲染端的**播放态/自抖**（`GET /api/larm/cmd` 回执 `st: "play:N"`），
  用 `POST {"play": false}` 停；间隔 2 秒两次采样位置相同才算真静止，只看到它“慢下来”不能下结论。
- **断点停在派发层**(`library.py` / `nodes.py` 这类壳) ⇒ 他一句话就否: 「怎么还在这个文件, 应该是算法里」。
  挪进算法层入口(见第一节), 派发层只留注释; 改完**重起会话**, 暂停中的旧会话还指着旧代码。
- 🔴 **反复停在无关文件 = 编辑器里残留的旧断点, 不是你设的**: 实测每次 F5 先撞 `execution.py:168`、`atomic_skills.py:1609`,
  无论怎么继续都到不了目标行 —— 那几处源码里并没有门控 breakpoint, 是**存在窗口状态里的红点**。
  诊断 = py-spy 栈顶一直是别的函数; 清法 = `ctrl+shift+p` → 输 `Remove All Breakpoints` → Return,
  然后重新 F5/继续, 栈顶应立刻变成目标函数。清完要告诉他"你自己再点回来即可"(那是他的断点, 别默默删掉不吭声)。
  **要程序化清干净(他不在跟前的场景)**: 断点存在 `~/.config/Code/User/workspaceStorage/*/state.vscdb` 的
  `ItemTable` 里(`debug.breakpoint` / `debug.functionbreakpoint`), 每个打开过的工程目录各一份 —— 只清当前工程那份不够。
  ```python
  for p in glob.glob('/home/<u>/.config/Code/User/workspaceStorage/*/state.vscdb'):
      c = sqlite3.connect(p); shutil.copy2(p, p+'.bak')
      c.execute("delete from ItemTable where key in ('debug.breakpoint','debug.functionbreakpoint')"); c.commit()
  ```
  删完**必须重启 VSCode**(数据库只在加载工作区时读一次), 重启前先 `pkill -f '/usr/share/code/code'`;
  重启后用同一条 SQL 回读确认 0 条(`debug.exceptionbreakpoint` 里 `enabled:false` 的条目留着无害)。
  同理, 源码里自己插过的 `breakpoint()` 也要一起关掉 —— 实测 `jepa.py` 5 处 + 节点壳 1 处留着,
  即使编辑器红点清空, 长跑仍固定停在那个节点。
  🔴 **还有第三种: “调试器在场就停”的门控断点**, 它不看显式 env, 只判 `sys.gettrace()` / `"pydevd" in sys.modules`
  (技能实现里的 `__ZMAX_BREAK_FIRST` 这类一次性锚)。表现是「我一按 F5 就停在某个技能文件里, 而面板里那条断点根本不在这」——
  连清完红点也照停。先扫再跑, 不要用 F5 试: `grep -rn "gettrace\|in sys.modules.*pydevd\|breakpoint()" <算法/技能目录>`,
  找到后用它的关闭 env 关掉(本项目 `ZMAX_CORRIDOR_BREAK_FIRST=0` 写进调试 launch 的 env), 并回读 `/proc/<pid>/environ`
  确认真的传进调试进程。例: `tools/intact_worker.py::act` 的 `ZMAX-BRK` 是
  `(sys.gettrace() or "pydevd" in sys.modules) and breakpoint()`，已加开关 `ZMAX_BRK_ACT=0` 可关；
  全流程调试入口的 launch env 要写 0 才能 F5 一路跑完，别删源码里的锚点。

### 一个调试入口跑完「所有节点 → 所有模型 → 驱动页面」

交互式页面/服务已常驻时，用户要“自己按 F5 跑一遍完整流程”：当前工程配置为单进程——`preLaunchTask` 先停 `zmax-space-8888`，`debug_full_flow.py` 进程内起 8888 并托管 inproc 模型，页面仍指向同一个 `http://127.0.0.1:8888/space/tray/scene`；`postDebugTask` 结束后恢复 systemd。不要再另开/另造 mock；若手动运行调试入口，先确认 8888 已释放（`ss -ltnp | grep ':8888'`）。

1. 入口脚本放 `tools/debug_full_flow_<名>.py`，`program` 指绝对路径、`python` 显式给工程 venv；
   launch 用 `justMyCode:true` + `subProcess:false` + `stopOnEntry:false`，env 带全部模型路径/开关 + `ZMAX_BRK_ACT=0`。
2. **进程内直接 import 服务模块**跑全节点/全模型（先用上面第 3 条对照组确认模型在本机调试器下不 abort）；由本进程内嵌 8888 提供页面与 `/space/skill/orchestrate`，驱动页面走同一 8888 HTTP（`wait:true`）；
   演示动作前先 `POST /space/skill/exec {"op":"action","action":"reset","wait":true}` 清场，否则满盘时流程合法地不动、用户以为坏了。
3. 状态空间要如实分开“画布全节点遍历”和“已启用 hook 真执行”：逐节点按 links 拓扑打印；只把 enabled 且真被调用的节点计入覆盖率，
   suspended/无 hook 的节点打印 skipped，不伪造执行结果。
4. 交付前真验一次配置：不能只 `py_compile`；可起 `python -m debugpy.adapter --port 56xx`，用最小 DAP 客户端发
   `initialize → launch → configurationDone`（`justMyCode:true`）跑到 exited，确认模型真前向 + 驱动动作都成功，再看
   页面 arm_state 的关节 q/动作结果确实变化。
5. 驱动结果落 `reports/*.json` (节点 trace/enabled 覆盖/模型 action/前后臂关节/耗时)，回复里报实测秒数与节点覆盖率。
6. 🔴 **调试入口末尾不要 `raise SystemExit(main())`**：main 返回非 0 时 VSCode 把未捕获的 `SystemExit` 当异常停住，用户只看到 `Exception has occurred: SystemExit / 1` 和入口最后一行，看不到真正的失败阶段；改成先 `print` 清楚失败的子阶段及服务返回的 `err`，然后 `sys.stdout.flush(); sys.stderr.flush(); os._exit(int(rc))`（与 exit 134 同类写法，绕开异常停住并保留退出码）。跑完/失败后还挂着暂停的旧调试进程会占着 GPU/RSS（实测 2.2GB GPU+3.1GB RSS），会让后续 YOLO 3D 批处理 `rc=1`；重跑前用 `nvidia-smi --query-compute-apps` 找它并停掉旧会话。
7. 🔴 **驱动页面阶段失败先看 `arm_state.json` 心跳，不要先怀疑模型/代码**：F5 前必须确认浏览器打开并保持精确地址 `http://127.0.0.1:8888/space/tray/scene`；`curl -s http://127.0.0.1:8888/space/tray/scene/arm_state.json` 里 `page_connected: true` 且 `page_age_s` 很小（<10s）才跑。可见 Chromium 停在 `/space/` 索引页、或场景页被导航走/关闭时，页面不再发心跳，`page_age_s` 持续增大，`drive` 会等满 `timeout`（实测约 220s）后报 `场景页未连接: 请先在浏览器打开并保持 http://127.0.0.1:8888/space/tray/scene 页面在线, 再重跑`，总耗时被拖到 227s 左右而 `models.ok=true`、状态空间 97/97/16/16 都正常。修法只是把 Chromium 开回该精确 URL 并保持前台，不需要重启 `zmax-space-8888`；`--headless about:blank` 或遗留无头页不算在线页。

### 同进程多线程调试口径（yolo/smolvla/intact 服务线程）

用户会问「同一进程里 VSCode debug 能都走一遍么？我看你说的是不同线程」「Thread-103/96/97 是什么」——先讲机制再指 PID，别混两个进程：

- **一堆 `Thread-N` 是 HTTP 请求线程，不是模型线程**：`ThreadingHTTPServer` 为每条浏览器 HTTP 长连接起一个 `Thread-N`（编号是历史创建序号，不是并发数）。Chrome 的 state/HMI 页面有多条轮询长连接，所以同时看到 Thread-15/96/97/100/103/108 很正常；其中一条当前正在处理 `/space/tray/scene/yolo_vision`，其余在为 `runtime/live_frames/arm_state` 等轮询或等下一单。被 `justMyCode` 折叠的栈底是 `process_request_thread → BaseHTTPRequestHandler.handle_one_request → do_POST`；只有栈里有 `_scene_vision → scene_vision → run_frames` 的那条在跑 YOLO，其余停在 `recv`/`handle_one_request`。命中断点时 pydevd 暂停整个进程，所有线程都标 PAUSED，不代表都在跑 YOLO。不要强杀这些线程：它们绑定页面连接，杀了会断轮询，客户端立刻重连生成新 `Thread-N+1`；关掉多余标签页，或让调试继续，空闲连接按 `H.timeout=30s` 自动退出。
- **看 `(H,W,3) uint8` 图像变量 `im`**：VSCode Variables 面板不会把 ndarray 渲染成图。停住后在 Debug Console 跑 `import cv2; cv2.imwrite('/home/ubuntu/zmax/zmax_data/ss_live/debug_'+fr['side']+'.jpg', im); print(fr['side'], im.shape)`，再在 VSCode 打开该 jpg。`im` 是 OpenCV BGR，`cv2.imwrite` 直接写颜色正确；用 PIL/matplotlib 必须先 `cv2.cvtColor(im, cv2.COLOR_BGR2RGB)`。按 `fr['side']` 分文件名，否则循环第二帧会覆盖第一帧。`frames` 顺序是 `ringF → ringB`；断点打在内层 `model.predict` 行会每帧停一次（F5 从 ringF 到 ringB），只打 `def run_frames` 则每次请求只停一次；用 `fr['side']` 确认当前帧。

- **能走**：pydevd 给目标进程内所有线程挂 trace；断点按 `文件名:行号` 由先执行到的线程命中，命中线程进 debugpy 等待，DAP `stopped` 带 `threadId`，默认所有线程暂停，栈面板可切线程；Continue 后恢复。GIL 保证同一时刻只有一个 Python 线程执行字节码。⚠️ 所以 Python 调试器断点命中时**整个进程所有线程都暂停**：浏览器页面自身的 Three.js 还会继续转，但所有 `/space/*` 请求（心跳、YOLO、动作、runtime）都挂起，业务上等同前端阻塞；只有 Chrome DevTools 的前端 JS 断点才只停浏览器 JS、后端 8888 继续跑。trace 只停 Python 字节码行，进 torch/C 扩展后不能逐行——别 Step Into `forward` 内部，在函数入口/出口设断点。
- **先证 PID 归属，不按 `ps` 名字猜**：
  `ss -lxnp | grep -E 'yolo_model.sock|smolvla_model.sock|intact_model.sock'`，三行都是 `pid=<MainPID>`（`systemctl show -p MainPID --value zmax-space-8888` 动态取，重启会变）⇒ 三个模型服务线程在 `zmax-space-8888` 同一进程；socket 是进程内 unix HTTP loopback，不是直接 Python 函数调用，同进程也共享故障域。
- **F5 的 `debug_full_flow.py` 是单进程统一入口**：`pgrep -af 'debug_full_flow.py'` 仍会看到 launcher 和 debuggee，但 debuggee 在本进程内用 `ThreadingHTTPServer` 起 8888（`_start_embedded_server`），并用 `_inproc_module` 复用 `inproc_model_host` 的 YOLO/SmolVLA/INTACT 单例；它在主线程直接调 INTACT/DiT、SmolVLA、场景 YOLO3D 和状态空间方法。`.vscode/launch.json` 的 `preLaunchTask` 先停 `zmax-space-8888`，`postDebugTask` 结束后恢复。验证：`ss -ltnp | grep ':8888'` 与 `ss -lxnp | grep -E 'yolo_model.sock|smolvla_model.sock|intact_model.sock'` 都指向同一个 debuggee PID，且 `systemctl is-active zmax-space-8888` 为 inactive；这时 `space_server.py`/`space_intact_bridge.py` 的服务端断点能在 F5 直接命中。若断点不进，先确认 8888 是否仍由 systemd 进程持有（preLaunchTask 未生效或旧调试会话没退）。场景 YOLO3D 走 `models/yolo_tray_mod3d_pose.pt`（YOLO11n-Pose：2 类 + 4 顶面角点 + PnP/平面约束），在调试进程内调 `tray_yolo_3d_batch.run_frames(frames, weights=..., model=YOLO(...))`（输入 `zmax_data/state_space/scene_vision_frames.json` 的 R/L 帧），断点设在 `tools/tray_yolo_3d_batch.py::run_frames` 可停；不要再跑 `/space/model/yolo` 的 2D peg 检测器（`models/yolo_peg_live.pt`，对场景顶视帧 0 检出，是旁路）。线上 `/space/tray/scene/yolo_vision` 仍用 `tray_yolo_3d_batch.py` CLI，CLI 与调试入口共用 `run_frames`。状态空间节点 `VEH.5.252` 的 `hook_service` 仍写着历史名 `/space/model/yolo`，实际 endpoint 是 `POST /space/tray/scene/yolo_vision`，别按 hook_service 名去认权重。
- 🔴 **F5 loop 模式是常驻服务，不是跑完一轮就退出**：`--loop` 下单轮 orchestrate/模型失败（如 `dit_flow_veh_5_348`）只记日志、sleep 2s 继续；页面暂时离线也只等待重连；只有 Ctrl-C/Shift+F5 才停止。阶段 4 的失败分支绝不能用 `if not loop or not out.get('ok'): break` 把主线程和它内嵌的 8888 一起带走。
- 🔴 **场景动作的 align 分支不是 action，`/chain/flow_goal` 也不是现役驱臂入口**：`POST /space/tray/scene/intact_action` 带 `align:true` 只返回 `ref_q0`/`cycle_len` 后提前 return，没有 `action`；去掉 `align` 才进 `/space/model/api/intact/chain/action_live`（`intact_model_service._chain_action_live`，`INTACT_POLICY=intact_scene_vit_r`，真图 ViT `z_t/z_goal(192d)+prev_action+skill_ctx` + `q0`）。`SceneGoalDiTHead`/`/chain/flow_goal`/`intact_scene_dit_dagger` 已被用户否决，不要用作驱臂/断点。`_chain_action()`（`/chain/action`）只被启动阶段的对照调用。真动作断点放 `space_intact_bridge.py::intact_scene_action` 的 `return out`（`json.dump(out,...)` 只是写 `reports/intact_scene_last.json` 证据，不是动作执行）或 `_chain_action_live` 的推理返回；验证看 `dq6`、`dq6_model`、`dq6_clamped`、`dq6_ref_clamped`、`cycle_done`、`flow_ms>0`。当前 live 是单步：每次只执行 `dq6` 首行 6 关节增量，安全限幅 `INTACT_LIVE_MAX_DQ=0.45`、参考信任带 `INTACT_LIVE_REF_TRUST=0.005` rad（参考下一关键帧 ±0.005）；`q_target_pred` 是全 horizon 预测不是直接控制量。
- 🔴 **左臂/右臂不是同一条 bridge，只断右臂不会拦左臂**：右臂 INTACT 在 `space_intact_bridge.py::intact_scene_action`（`return out`）；左臂 `load_intact` 的 L 分支走页面 `runModelLoad→_smolvlaTcpTo→/space/tray/scene/smolvla_action`，Python 出口是 `space_smolvla_bridge.py::smolvla_scene_action`（`return res`）。断在 INTACT 的 `return out` 时左臂仍会走；行号会漂，报前重新 `grep -n`。
- 🔴 **`_driveQ` 的实时逐帧运动是浏览器 JS，不是 Python 实时循环**：`return out`/`return res` 断点只停每段 action 返回页面之前；按 F5 后嵌入式 8888 返回，页面才在 `_driveQ`（`space_tray_scene_page.py` 内嵌 JS，约 7083 行）用 `requestAnimationFrame` 更新 `arm.q`。不要把它说成真机实时伺服；逐帧断点用 Chrome DevTools 的页面 JS 源码，或在页面 `_driveQ` 加默认关闭的 `drive_tick` 回调让 Python 每帧命中。
- 🔴 **左臂“自己跑很久/停不下”先查页面命令队列**：`runModelLoad` 给左臂复用了右臂硬编码避障 waypoint（`[-350,0,zHigh]→[0,-350,zHigh]→[350,0,zHigh]`），会绕到 `[350,0,300]` 之类远点；且页面 `_pollCmd()` 串行（`LAST.busy=true` 时不取新命令），旧 `load_intact/load_model` 未退时后续 `stop/reset/vision` 全 pending。用 `arm_state.json?h=20` 找长期 `running` 的 command id；立即停只能 `Shift+F5` 杀后端让下一次 fetch 失败，或页面内 `__MODEL_LOAD_STOP()`；队列里的 stop 抢占不了当前 JS 循环。
- **要单独调试当前 8888 服务线程（用户只想调 YOLO/SmolVLA/INTACT，不跑全节点全模型）**：加一条 `type:python` launch 配置，`program` 指 `tools/space_server.py`、`args:["--port","8888","--host","0.0.0.0"]`，`preLaunchTask` = `zmax-stop-8888 (F5 单进程前释放 8888)`、`postDebugTask` = `zmax-start-8888 (F5 结束后恢复常驻服务)`，`justMyCode:true`、`subProcess:false`；`env` 逐项复制 systemd unit 的真实值（`PYTHONPATH`、`PYTHONUNBUFFERED`、`PYDEVD_DISABLE_FILE_VALIDATION`、`ZMAX_INPROC_MODELS=1`、`HF_HOME=/home/ubuntu/zmax/zmax_data/hf`、`HF_HUB_OFFLINE=1`、`TRANSFORMERS_OFFLINE=1`、`STABLEWM_HOME`、`INTACT_POLICY=intact_scene_vit_r`、`INTACT_TASK=optical_insert`、`INTACT_RUNTIME=root`、`INTACT_DEVICE=cuda`、`SMOLVLA_DEVICE=cuda`、`YOLO_DEVICE=cpu`、`ZMAX_BRK_ACT=0`）。F5 先停 systemd，再在调试进程里原样起 8888（同进程 YOLO/SmolVLA/INTACT），刷新页面点「视觉引导」/「融合7盘」即可停在 `yolo_model_service.py::scene_vision`（约 502 行）或 `tray_yolo_3d_batch.py::run_frames`（第 28 行，`model.predict` 约 47 行；不要 F11 进 ultralytics/torch）；Shift+F5 后 post task 恢复 systemd。**只调当前 YOLO 不要默认推 `debug_full_flow`**：那条还会顺带跑 97 节点 + SmolVLA/INTACT，重且干扰现场，留给用户明确要“全节点+全模型”时。
  🔴 **用户开的是 `.code-workspace` 时，顶层 `launch` 段会盖住 `.vscode/launch.json` 的配置**：只改 `.vscode/launch.json` 却在 workspace 窗口里报配置名，用户下拉里根本看不到。先读 `.code-workspace` 的 `launch.configurations`；要么把目标配置同步进 workspace 的 `launch` 段（并同步 `tasks`，否则 pre/post task 找不到），要么按用户“给我打开 VSCode”用 `code --new-window /home/ubuntu/zmax` 打开单文件夹窗口（单文件夹读 `.vscode/launch.json` + `.vscode/tasks.json`），再告诉他窗口标题和配置名。打开前用 `wmctrl -l` 看是否已有旧窗口；新窗口起来后从 `~/.config/Code/logs/*/window*/exthost/exthost.log` 确认 `_doActivateExtension ms-python.python` 已出现（老实例可能带损坏的 `--disable-extension` 参数，别假定 Python 扩展在某些窗口可用）。
  🔴 **直接关闭 VSCode 窗口不会执行 postDebugTask**：关窗会杀掉 debuggee（连同嵌入的 8888），但 `zmax-start-8888` 不跑 ⇒ `systemctl is-active zmax-space-8888` 留在 inactive、端口 8888 无监听，还可能残留无 debuggee 的孤儿 debugpy adapter。用户要求“重新打开 VSCode”时先查 `systemctl is-active`，inactive 就 `sudo -n systemctl start zmax-space-8888` 恢复服务，`kill` 孤儿 adapter；重开用 `DISPLAY=:0 /usr/bin/code --new-window /home/ubuntu/zmax`（后台）再 `code -r --goto /home/ubuntu/zmax/tools/tray_yolo_3d_batch.py:28`，最后 `wmctrl -ia <窗口id>`。
  **判断“debug 会话在运行”还是“停在断点”**：`ss -ltnp | grep ':8888'` 的 PID 是 debugpy launcher 的孙进程、systemd 为 inactive，且 `curl /space/state-space/runtime` 返回 200 ⇒ 会话在跑但未暂停；若停在断点，所有线程暂停，该 curl 会挂起/超时。用户刷新页面触发 YOLO 后可查 `/space/model/api/yolo/status` 的 `calls/last_ms` 与 runtime `job.phase/error`：YOLO 已调用但 `job.phase=error` 且错误是 `计划不可用 (服务端 plan/IK 缺失)` 时，说明 YOLO 调试链本身工作、问题在页面 plan/IK 取数，不要误答成 YOLO 没跑。
- **回答"当前跑的是哪个进程"时两个都报**：常驻 `zmax-space-8888` 的 MainPID（服务线程）和正在运行的 `debug_full_flow.py` debuggee PID（调试主线程）；不要只看命令行里的 `python` 就当成同一个进程。
- **场景 YOLO 的真实推理代码链（被问"推理代码在哪"照这个报）**：页面 `tools/space_tray_scene_page.py` 离屏渲 R/L 两帧 → `POST /space/tray/scene/yolo_vision` → `tools/space_server.py` 的 yolo_vision 分支 → 当前 `ZMAX_INPROC_MODELS=1` 下直接同进程调 `yolo_model_service.scene_vision(frames)`（响应 `engine=inproc-yolo3d`；旧 8899 worker / 子进程 / `/space/model/yolo` 2D peg 检测器只是旁路）→ **`tools/tray_yolo_3d_batch.py:28 run_frames()` 内第 47 行 `model.predict(...)` 才是 YOLO11n-Pose 网络前向**（随后取 boxes/keypoints）→ `lift_3d_box()`，几何在 `tools/tray_yolo_3d_eval.py` 的 `cam_from_meta()` / `unproject_to_plane()` / `lift_3d_box()`（4 顶面角点 → PnP/平面约束 → 3D center/yaw/8 角点）。断点建议放 `tray_yolo_3d_batch.py` 的 `run_frames()` 入口或第 47 行；`justMyCode:true` 下 F11 会跳过 `model.predict`（ultralytics 属第三方库），按 F10 越过 47 行后看 `res` 即可确认推理结果；只有用户明确要进 ultralytics 时把该配置改 `justMyCode:false` 并重启会话（见第一节），F11 才会进 `ultralytics/engine/model.py::predict`（仍别逐行走 torch C 扩展）。
- **`justMyCode: true` 下在 `model.predict` 按 F11 不进 `ultralytics` 不代表没有推理**：`ultralytics` 在 `gui-venv311/lib/python3.11/site-packages`，是第三方库，`justMyCode:true` 会把 Step Into 当 Step Over 跳过（落回 47 行）；按 F10 越过 47 行后 `res` 已被填好，看 `len(res.boxes)` / `res.boxes.conf` / `res.keypoints.xy.shape` 即可确认推理结果。只有真要进库内部才临时把该配置改 `justMyCode:false`，或把断点放到 site-packages 的具体文件入口，并仍避免逐行走 torch C 扩展。
- **断点停在 `_LanceStubFinder.find_spec`（`tools/intact_inproc.py:34-45`）不是模型推理**：这是 `intact_inproc` 插进 `sys.meta_path` 的 lancedb 依赖桩；INTACT 或依赖链执行 `import lancedb` 时 import 机制回调它，返回空模块避免真导入重依赖。它不是 YOLO、不是业务代码；要么删掉这里的断点按 F5 继续，要么不要从 `import` 语句 F11 进 importlib。切勿删除该桩，否则 gui-venv311 加载 INTACT 可能因真 lancedb 依赖缺失/ABI 冲突失败。
- **「编辑器怎么又跳回 X.py 了」不一定是跑位**, 两种都正常: ①他在**调用栈面板点了上一层帧**(点回最上面那条即回到算法);
  ②入口函数 `return` 完成后调试器**必然**回到调用点。唯一判据是 `py-spy dump` 的**栈顶帧**: 栈顶仍是算法帧
  (`_do_wait_suspend → do_wait_suspend → <算法函数>`) 就说明没跑位, 直接把栈贴给他, 别顺着"是不是跳回去了"去改代码。
- **一次开太多 VSCode 窗口** ⇒ 他会要求「关掉没用的」。用 `wmctrl -ic <id>` 关多余的, 但**绝不关断点会话所在的那个窗口**(关窗=杀会话),
  并在回复里点明"哪个窗口是断点所在、为什么必须留"。
- **`xdotool key --window <id> F5` 在 Electron 窗口上不生效**: X SendEvent 被忽略/报 `BadWindow`, 键盘当没按过。
  用 `xdotool windowactivate --sync <id>` 然后 **`xdotool key --clearmodifiers F5`(不带 `--window`)**。
  窗口被关掉/重建后旧 id 全失效(报 `There are no windows in the stack` / `Invalid window`) ⇒ 每次操作前重读 `wmctrl -l` 取 id。
- **F5 之后马上 py-spy 会抓到 import 阶段**(`torchgen/model.py`、`email/feedparser.py` 之类) —— 那不是"没停", 是还没跑到锚点。
  轮询找 debuggee 再 dump: `for i in $(seq 1 24); do D=$(pgrep -P $(pgrep -f 'launcher .*<prog>' | head -1) | head -1); [ -n "$D" ] && break; sleep 3; done`。
  `Failed to get process executable name / No such file or directory` = 这个 pid 已失效(会话已结束或拿到旧 pid), **重找 pid**, 别当成"py-spy 坏了"。
- **重起会话前先杀干净**: `pkill -f 'launcher.*<prog>'`; 暂停中的旧会话不杀, 新一次 F5 会和它抢窗口/端口, 观察到的饼也是旧的。
- **裸 F5 选错配置** ⇒ 起的是别的程序, 用户以为断点没生效。`ps -eo cmd | grep debugpy/launcher` 看它到底跑了哪个 `.py`, 别靠猜。
  🔴 **他说「卡住了」时, 第一动作是确认跑的是哪条配置, 不是改代码**: `sudo py-spy dump --pid <debuggee>` 的栈里出现
  `main (start.py:NN) → main (ss_canvas_loop.py:NN)` 就说明启动的是「后端工程 · 调度状态机」而不是单步入口 ——
  它带着 `ZMAX_AUTO_TRAJ=1` 在**向真机派发轨迹**（日志 `📤 派单 … 游标 n/m`），既不会停在你的断点, 还会让机械臂动。
  立即 `kill -TERM`（不退就 `-KILL`）并确认 `pgrep -af` 为空, 然后告诉他「你启动的是第三条配置」, 让他改选单步那条。
  交付危险配置前先把 `ZMAX_AUTO_TRAJ` 关掉或删掉该配置, 别留一个一键动真机的 F5。
- **改了 `.code-workspace` 的 `launch` 就以为 F5 会用** ⇒ 老窗口仍会起动它记住的那条(folder 级 `launch.json` 的选中项)。要确定性就用上面那条"单配置临时窗口"。
- **用内置 `breakpoint()`** ⇒ 停在终端 Pdb, 编辑器没变成 Paused, 用户说"没停"。换 `debugpy.breakpoint()`。
- **只有 `.vscode/launch.json` 而用户开的是 workspace 文件** ⇒ 选择器里找不到配置, F5 静默用了别的。
- **同一条配置在下拉里出现两遍(两个前端/两个后端)** = `.vscode/launch.json` 与 `.code-workspace` 顶层
  `"launch"` 段各写了一份同名配置, VSCode 把两处合并且不合并重名项。修法 = 删掉其中一份(工作区文件里的
  `launch` 段最该删), 而不是改名; 顺带核多根工作区的**每个 folder** 是否也各带 `.vscode/launch.json`
  (`external/*` 子仓库最常藏一份)。合并不完还有 VSCode 自带动态项(添加配置…/附加到进程)删不掉, 要说明。
  改完必须 `Developer: Reload Window` —— 工作区文件的 `launch` 段只在加载工作区时读一次。
- 🔴 **在探针脚本里 import 引擎模块, 自己的 print 会消失**: 这类引擎导入时就把 stdout 重定向进日志
  (`loop_quiet` → `/tmp/<x>.log`), 于是终端什么都没有、看着像挂死。定式 = import 之后立刻
  `sys.stdout = sys.__stdout__`, 或用 stderr/写文件取证; 别把"没输出"当成节点没跑。
- 🔴 **断点打在 Python 文件里内嵌的 HTML/JS 字符串行永远不命中**: 页面常写成 `PAGE_HTML = r"""... function _driveQ(){...} ..."""`；VSCode Python 调试器只映射 Python 字节码行，字符串内容没有字节码，红点通常是未绑定/空心，不会暂停。这段 JS 实际在浏览器加载 `/space/tray/scene` 后执行 ⇒ 用浏览器 DevTools：F12 → Sources → 页面内联脚本 → pretty print → 搜函数名（如 `_driveQ`）设断点，必要时右键加条件（如 `side === 'R'`），或用 `window.__SCENE_CMD.drive(...)` 触发；也可以在源码里临时插 `debugger;`，但改的是 Python 字符串 ⇒ 必须重启承载服务并让页面强刷。

- 🔴 **服务端 HTTP handler 的断点不进 ⇒ 先看 8888 端口属主 pid 是不是调试进程**: 当前 F5 的 `debug_full_flow.py` 会进程内嵌 8888（`_start_embedded_server`），`preLaunchTask` 停 systemd，所以 `space_server.py`/`space_intact_bridge.py` 断点应在同一 debuggee 命中；先核对 `ss -ltnp | grep ':8888'` 的 pid 是否等于 `debugpy ... debug_full_flow.py` 的 debuggee pid。若 8888 仍由 systemd `zmax-space-8888` 的 MainPID 持有（旧版入口/`--no-serve`/preLaunch 未生效），断点绑在 F5 会话上永远不会停：先 `sudo systemctl stop zmax-space-8888` 释放端口，再用 F5 单进程入口，或用相同 env（`ZMAX_INPROC_MODELS=1`/`HF_HOME`/`STABLEWM_HOME`/`PYTHONPATH`）在 VSCode 启动 `tools/space_server.py --port 8888 --host 0.0.0.0`；用 `ps`/`systemctl show -p MainPID` 确认后再谈断点。

- **断点在不执行的分支上**(某个输入下根本走不到) ⇒ 现象是"跑完没停"; 先确认该行在本轮输入下会执行, 或挪到公共出口。
- **靠编辑器行断点** ⇒ 格式化/加注释就漂; 用门控 `breakpoint()`, 行号变了也还在。
- **只说"已停住"没有帧栈证据** ⇒ 用户按 F5 发现程序早结束了。

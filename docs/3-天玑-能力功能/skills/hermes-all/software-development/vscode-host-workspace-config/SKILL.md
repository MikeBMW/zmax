---
name: vscode-host-workspace-config
description: "Use when 配置/修 VSCode 宿主工作区、标题、Source Control 面板。"
version: 1.0.0
author: Hermes Agent
license: MIT
trigger: "Use when 用户说'工作空间怎么分的''代码看不到了''路径你得显示啊''source control 帮我设置好''VSCode 怎么打开/重启'。"
metadata:
  hermes:
    tags: [vscode, workspace, scm, git, host]
    related_skills: [zmax-console, zmax-vscode-extension, gnome-desktop-launchers]
---

# VSCode 宿主配置 (多根工作区 · 标题 · Source Control · 进程)

## When to Use
- 用户问「工作空间怎么分的」「原来的代码怎么看不到了」「路径你得显示啊」「source control 帮我设置好」
  「这个 vscode 怎么打开」「怎么重启 VSCode」。
- 要改 `ZMAX.code-workspace` / `.vscode/settings.json`, 或重启/杀 VSCode 实例, 或查 VSCode 崩溃。
- 只管**宿主**(工作区/标题/面板/进程); 自研扩展的开发与打包见 `zmax-vscode-extension`。

## 用户口径 (先立住这几条, 否则改完还得返工)
1. 界面极简: 字少 / 不挤 / **不许截断**; **路径必须看得见**(会直接说「路径你得显示啊」)。
2. **禁止为"防崩溃"擅自砍工作区根** —— 实测精简根照崩(SIGTRAP/SIGILL 与挂载范围无关),
   却立刻换来「原来的代码怎么都看不到了」。要减负就减 `files.watcherExclude` / `search.exclude`, 不减根。
3. `window.title` 里**不许写自造文字**(用户会当场问「这几个字哪来的」); 要路径就用 `${activeEditorLong}` 模板。
4. 改完必**回读 + 核窗口标题**(`wmctrl -l | grep -i "visual studio"`), 不能只说"改好了"。

## 步骤
1. 读现状: `ZMAX.code-workspace` 的 `folders`/`settings` + `.vscode/settings.json` 的 git/watcher 段 +
   `DISPLAY=:0 wmctrl -l | grep -i "visual studio"`(当前标题长什么样)。
2. 改根: 名称**带路径**; 前几个用 `~` 简写(≤约 24 字符防侧栏截断), 仓库根那个写**完整绝对路径**。
   本机口径四根: `框架 (~/zmax/src/lerobot)` / `控制台 (~/zmax/tools/gui)` / `文档 (~/zmax/docs)` / `工程 (/home/ubuntu/zmax)`。
   子目录根 + 整仓根同挂会重复显示(多根不去重) —— 用户要就给, 先说明一句。
3. 改设置: 直接抄 `references/settings-blocks.md`(工作区 + 标题 + git 面板 + 排除项, 已实测)。
4. 验证: `node -e "JSON.parse(require('fs').readFileSync('<文件>','utf8'))"` 校验;
   工作区文件的改动 VSCode 会**自动重载**, `sleep 8` 后核标题/根是否生效。
   要验标题模板可用 `code -r <某文件绝对路径>` 让活动编辑器落到该文件, 再 `wmctrl -l` 看标题含不含路径。
5. 需要重载才生效的项(如 `autoRepositoryDetection`)告诉用户自己按 `Ctrl+Shift+P` → **Reload Window**;
   **绝不在他正在调试时替他重载/杀实例** —— 会连带杀掉他的调试会话。

## 坑 (每条带机制)
1. **`.vscode/` 通常被仓库 `.gitignore` 忽略** ⇒ `git add .vscode/settings.json` 报
   `The following paths are ignored by one of your .gitignore files: .vscode`。这是仓库既有约定,
   **不要 `-f` 硬塞**; 如实说明"设置只在本地生效、不进库"(用户要入库再单独确认)。
2. **Source Control 面板"像没配置"就查两个开关**: `git.autoRepositoryDetection: "openEditors"`(没打开文件时
   认不到仓库) + `git.autorefresh: false`(改了文件面板也不刷新)。复原为 `true`。
   判"面板坏了"前先核底层三件: `git config user.name/user.email`、`credential.helper`、`git status -sb` 有无 upstream。
3. **杀实例禁止 `pkill -f "<cmdline 子串>"`** —— pkill 匹配**整条命令行**, 会连你自己这条 bash 一起匹配上
   ⇒ 自杀(exit -15)且同一行后半段命令静默不执行。用 `PIDS=$(pgrep -x code | tr '\n' ' '); kill $PIDS`,
   或 `systemctl --user stop zmax-vscode-<ts>.scope`。
   🔴 **`pgrep -f` 同样中招**(不只是 pkill): `pgrep -f "pylance.*server.bundle"` 会把执行这条命令的 shell 自己
   也匹配进去, 随后 `kill` 掉它 ⇒ 整条命令 exit -15、后面的测量/输出全没了, 人还以为命令写错了。
   通用解法: **括号技巧** `pgrep -f "[p]ylance.*server[.]bundle"`(正则里的字符类不会匹配到自己的字面量),
   或 `for x in $(pgrep -f ...); do [ "$x" != "$$" ] && kill $x; done`。
4. **起独立实例**用 `systemd-run --user --scope --no-block --collect --unit=zmax-vscode-$(date +%s) /usr/bin/code <工作区>`。
   裸 `Popen` 会让它落在控制台服务的 **cgroup** 里, 控制台一停/一崩 systemd 按 cgroup 连它一起收走
   (用户看到的现象是"VSCode 卡住")。
5. **核凭证禁止 cat/grep `~/.git-credentials`** —— 随手写的正则会把 token 连用户名一起打出来
   (首尾字符也算泄露)。`git config --get credential.helper` + `git remote -v` 足够。
6. **VSCode 崩溃 ≠ 用户的工程/扩展坏了**: 先取证再下结论。入库证据 = `dmesg` 的 `trap invalid opcode`、
   VSCode 自记 `CodeWindow: renderer process gone (reason: crashed, code: 132)`、`/var/crash` 的 core;
   exthost 里那几行 `Unable to refresh tree view ...: Canceled` / `Extension host exiting with code 0`
   是渲染进程死后的**连坐记录**, 不是扩展报错。排除项还要量: 可用内存 / oom-killer / CPU 指令集。
   取证模板见 `zmax-console 技能的 references/console-child-processes-and-crash-forensics.md`。
7. `~/.vscode/argv.json` 的 `disable-hardware-acceleration: true` = 全软件渲染(历史为治 SIGTRAP 设的)。
   软件光栅/JIT 恰是 SIGILL 型崩溃的高发区 ⇒ 现象照旧时值得**反向对照一次**, 改前 `cp argv.json argv.json.bak_<原因>`,
   并如实告诉用户这是"对照实验, 结果待观察", 不要写成已修复。
8. 版本:**不自主升级** VSCode/工程版本; 宿主随官方源走 (`apt-get install -y --only-upgrade code`),
   定制全部走自研 vsix, 不碰 VSCode 源码。
9. **「打开 VSCode 到 X 的代码」= 定位文件, 不是重建工作区**: 已有实例就用
   `code -g <绝对路径>:1` 复用窗口开 tab (连开多个 = 一组 tab, 最后一个为激活), 然后靠窗口标题自证
   (`wmctrl -l | grep -i "visual studio"` 显示 `文件名 — Visual Studio Code`)。
   🔴 **裸 `code -n --goto <单文件>:<行>` 会开成“无文件夹工作区”** —— 编辑器能看代码, 但 Explorer 显示
   `You have not yet opened a folder`, 用户会当场问怎么回事。没有实例时的正确起法也**必须带文件夹/工作区**
   (`systemd-run --user --scope --no-block … /usr/bin/code /home/ubuntu/zmax` 或 `code -n /home/ubuntu/zmax`),
   再用 `code -r -g <绝对路径>:<行>` 定位文件。已经误开成单文件窗口的补救: `code -r /home/ubuntu/zmax`
   挂上文件夹(标题变 `file — zmax — Visual Studio Code`) → `code -r -g /abs/path:line`。
   在 Hermes terminal 里起 GUI 进程用 `background=true`(命令行带 `&` 会被工具拒掉)。
   附带口径: 开文件夹≠起调试/读 env; 页面/flask 的运行时是独立常驻服务
   (核 `systemctl cat <unit>` 的 ExecStart/WorkingDirectory 报给用户), 别让用户以为编辑器一开环境就带了。
   🔴 **别顺口说"解释器还没选"** —— `.vscode/settings.json` 里有 `python.defaultInterpreterPath` 时, 挂上文件夹后
   Python 扩展会**自动选中**它(实测挂上文件夹即 resolve, 终端也发了激活); 说之前按「解释器选没选」那节核一遍(否则下一句就被"那你选择一个解释器"打回)。
   **不要** `code <某子目录>` 另起实例 —— 那会把用户的多根工作区换掉, 他会说"原来代码怎么都看不到了"。
   只有**没有任何实例**时才 `systemd-run … /usr/bin/code <ZMAX.code-workspace>`, 起完再 `code -g` 开文件。
   一次定位多处用重复 `-g`(`code -r -g /abs/a.py:311 -g /abs/a.py:346 -g /abs/b.py:196`), 窗口标题只显示当前那个
   ⇒ 回复里必须**逐条列 绝对路径:行号 + 该行是什么函数/职责**, 让他能直接复制跳转; 只回"已打开"等于没交付。
   用 `:行:列`(如 `-g file.py:285:1`)可落到列; **标题只证明"打开了哪个文件", 不证明"停在哪一行"** ——
   要自证就 `scrot -o /tmp/vs.png` 截下来看状态栏 `Ln 285, Col 1`, 再回话。
   提问是"某段数据从哪来/在哪转换"时, 行号选在**转换发生的那一行**(如编码/投影/融合调用处), 不要笼统给文件头。
10. 🔴 **按 F5 没反应 / 断点永远不停, 先查 Python 扩展到底有没有激活** —— 大仓(含 `venv*` / 数据集 / 权重 / `outputs`)
   里 `ms-python.python` 会在启动时 `Timed out while searching for 'workspaceContains' pattern` 后**放弃激活**;
   现象是 F5 不发调试请求、`pgrep -af "debugpy/(launcher|adapter)"` 一个进程都没有, 人会一路怀疑断点/代码。
   取证: 看 VSCode 的 exthost 日志里这条 `Timed out while searching for 'workspaceContains'`, 与正常情况下
   `ExtensionService#_doActivateExtension ms-python.python … activationEvent: 'onLanguage…'` 对比。
   修法: `.vscode/settings.json` 加 `search.exclude` + `files.watcherExclude`(排除 `**/venv*` `**/outputs` `**/datasets`
   `**/*.pt` `**/*.mp4` `**/zmax_data` 等) → 重启 VSCode, 再确认那条 `_doActivateExtension` 出现。
   减的是**扫描量**, 不是工作区根 —— 砍根会立刻换来「原来的代码怎么都看不到了」(本节第 2 条)。
   判型前先跑一次 `ps -eo pid,lstart,args | grep -E "debugpy/(launcher|adapter)"`: 没有进程就与断点无关。
11. 🔴 **给某个子工程「打开成项目」= 往工作区文件里加一根, 别用 `code -a`**: `code -a <dir>` 会写成
   **无 name 的相对 path**(`external/<x>`), 侧栏不出现独立根, 还和你手加的根**重复**。正确做法: `json.load` →
   append `{"name": ..., "path": <绝对>}` → dump → 回读 folders。VSCode 会自动重载, 不必叫他 Reload。
   根名 **≤24 字符**: 实测 38 字符被侧栏截成 `INTACT-J…`(他会当场问"路径呢"), 26 字符完整。
   新根自己的 `.vscode/settings.json` 常带着**搬家前的旧解释器绝对路径**(实测指向 `~/INTACT-JEPA/.venv`)
   ⇒ 一并改成现路径, 否则 F5 找不到解释器; 同时补 `search.exclude` / `files.watcherExclude` /
   `python.analysis.exclude` 排除它的大 venv/数据集(不能靠 `files.exclude`, 那只管侧栏显示)。
   子工程自己的调试配置就放**它**的 `.vscode/launch.json` —— 工作区文件没有 `launch` 段时不会出现重复项。

### 解释器选没选 & 设置作用域报错 (被问「选解释器」「这个提示啥意思」)

**核实当前解释器 (四件, 别凭印象答)**:
- 截图看状态栏右下: `DISPLAY=:0 scrot -o /tmp/vs.png` → 右下显示 `gui-venv311 (3.11.15)`(旁 `Python` 只是语言模式); 点它会弹选择器, 当前项带 ✓。
- 工作区存储: `~/.config/Code/User/workspaceStorage/<hash>/state.vscdb`(sqlite 表 `ItemTable`) —— 先读同目录 `workspace.json` 认哪个 hash 是本仓库, 再看 `ms-python.python` 键里的 `lastKnownActiveInterpreter:/home/ubuntu/zmax`.path 与 `ms-python.vscode-python-envs` 键里的 `WORKSPACE_SELECTED`。
- 扩展日志: `~/.config/Code/logs/<ts>/window1/exthost/ms-python.vscode-python-envs/Python Environments.log` 的 `Resolved Python Environment <path>`、`Terminal activation sent: <path> (succeeded)`; `exthost/exthost.log` 的 `_doActivateExtension ms-python.python`。
- 告诉用户去哪看: ① 窗口最底部状态栏最右边 `gui-venv311 (3.11.15)`; ② Ctrl+Shift+P → `Python: Select Interpreter`; ③ `.vscode/settings.json` 的 `python.defaultInterpreterPath` 行。
- Pylance 提示 `python language server is set to "None"` 是降载关掉补全, 与 F5/断点无关 —— 用户看到会以为环境没配好, 主动说一句。
- 删掉/移走 venv 后, 解释器列表里那条不会立刻消失: 扩展把发现到的环境缓存在两处 —— 同一 state.vscdb 的 `ms-python.vscode-python-envs`(`UV_ENVIRONMENTS` 等) 以及 `~/.config/Code/User/globalStorage/ms-python.vscode-python-envs/pythonLocator/*.json`(每个 env 一个文件, 含 executable/prefix/version)。**点一下环境 / 面板刷新 / 普通 Reload Window 都只重读缓存、不重扫** pythonLocator ⇒ 旧条目照样在, 用户会追问「怎么还是 N 个」; 正确修法是让用户 Ctrl+Shift+P → **`Python: Clear Cache and Reload Window`**(清缓存并重扫)。不要手改 DB, 但可以只读核对面板到底列了什么: `sqlite3 state.vscdb` 读该键; 遍历 pythonLocator/*.json 打印 `environment.executable` 并对每条 `os.path.exists` —— `STALE` 数是已删僵尸, 剩下的稳定条数才是用户看到的 N。
- 🔴 **面板的 N 包含底座解释器和 venv 两层**: 每个 venv 的 `pyvenv.cfg` 里 `home =` 指向它的 base(uv `~/.local/share/uv/python/…`、`/usr/bin/python3`、`~/.hermes/tools/python-*`), 扩展会把 base 和 venv 都各列一行 ⇒ 清完 venv 后「还是 9 个」往往不是没删干净, 而是 4~5 个底座 + venv。回答数量时按「底座几个 + venv 几个、每个 venv 归哪个 base」分层报, 并说明 base 删了对应 venv 会坏。
- **面板里的"名字"怎么来的 / 为什么看不到名字**: 扩展没有改名设置; 普通 venv 显示 `<目录名> (<版本>)`(如 `gui-venv311 (3.11.15)`), 系统/uv 管理的解释器显示 `Python <版本>` / `Python <版本> (uv)`。由 uv 创建的 venv 在 `pyvenv.cfg` 里带 `uv = 0.11.32` 一行 → PET 归为 Uv kind → 标签变成 `Python 3.11.15 (uv)`, 和底座重名 ⇒ 用户会说"看不到名字"。修法: 备份后从该 venv 的 `pyvenv.cfg` 删掉 `uv = ` 那一行 → 变回普通 Venv kind, 显示目录名; 实测 `uv pip list --python …` 与 import 正常且不会重新加回。**不要为改名造软链**——PET 会把软链和真身各列一条; Hermes 的 `environments/<hash>/venv`、`pm-runtime/generations/<hash>` 路径被 facts.json 记录, 不能改名, 只能不让它们被扫到。
- **先自证面板会列出什么**: PET 工具 `~/.vscode/extensions/ms-python.python-*/python-env-tools/bin/pet find -l <工作区>` 列出每个环境及 kind(`Venv`/`Uv`/`GlobalPaths`/`LinuxGlobal`); 用 `env -i HOME=… PATH=/usr/local/bin:/usr/bin:/bin pet find -l <工作区>` 模拟"干净 PATH 起 VSCode"会看到哪些。
- 🔴 **VSCode 继承启动它的 shell 的 PATH**: 在 Hermes 会话里 `code …` 起窗口会把 `~/.hermes/tools/python-*` 和 `~/.hermes/installs/.../venv/bin` 带进 PATH → 面板凭空多出两行 `Python 3.14.7`(重复标签, 也不是工作区的环境)。要干净只能让用户**彻底退出后从桌面/普通终端重开**(进程级 env, Reload Window 改不了)。另一类重复行来自 `~/.local/bin/python3.10`、`3.11` 这些 uv 建的软链(GlobalPaths 与 uv 底座各占一行) → 移走即可, uv 仍从 `~/.local/share/uv/python` 认解释器。

**`Unable to write <key> to Workspace Settings. This setting can be written only into User settings.`**:
- 含义: 该键是 user/application scope, 只能放 `~/.config/Code/User/settings.json`; 写在 `.vscode/settings.json` 里本就不生效, VSCode 某次写回时弹这句。常见三键: `extensions.autoUpdate` · `update.mode` · `telemetry.telemetryLevel`。
- 修法: 备份两个文件 → 从 `.vscode/settings.json` 删掉这几个键(保留 `python.*`/git/watcher 等工作区键) → 加进用户设置 → `json.load` 两边校验。旧提示关掉即可(用户设置即时生效); 回复里说清"这几行在工作区里本来也不生效"。

### 「VSCode 打不开 / 看不到」= 先量窗口在不在、在哪块屏, 再谈重装

用户说"vscode窗口怎么没有打开"时, **窗口往往已经起来了**, 只是开在另一块显示器或被语言服务器拖到无响应。三步取证:
```bash
DISPLAY=:0 wmctrl -lG | grep -i "visual studio"      # 桌面号 + x/y/w/h + 标题
DISPLAY=:0 xdotool getwindowgeometry <win_id>          # 权威坐标
DISPLAY=:0 scrot -o /tmp/vs.png                        # 再截半屏自证
```
- 🔴 **wmctrl 与 xdotool 的坐标可能差 2 倍**(高 DPI/缩放): 实测同一窗口 wmctrl 报 `x=4228`、xdotool 报 `2114`。
  照着 wmctrl 的数字用 `wmctrl -e 0,<x>,...` 挪窗, 会把它推到屏外 ⇒ `xdotool` 为准。
- **桌面可能是拼接宽屏**(两块屏拼成一个 3968×1152 的桌面): 窗口开在 `0,0` 就是"最左边那块", 用户只看右边那块
  ⇒ 他看到的现象就是"没打开"。挪窗并激活: `xdotool windowmove <id> <x> <y>; xdotool windowsize <id> 1920 1136;
  xdotool windowactivate --sync <id>`; 若被 WM 的 maximize 状态钉住, 先 `wmctrl -i -r <id> -b remove,maximized_vert,maximized_horz`。
- 交付前**截图 + 看图**确认窗口真在可见区域(截图里能看到侧边栏/编辑器/终端), 再用窗口标题和几何给自己作证; 只说"已打开"不算。

### 「系统这么慢 / 界面卡住了」先量再动手

顺序: `uptime` → `free -g` → `ps -eo pid,pcpu,rss,args --sort=-pcpu | head -6` → `nvidia-smi --query-compute-apps=pid,used_memory`,
最后才看 `crontab -l`。常见元凶按收益排:
1. **crontab 里每分钟一次的 `rsync`/ssh**(`*/1 * * * * rsync ... user@host:...`): 每次一个 ssh 握手 + 全量比对, 改成 `*/15` 立竿见影(先 `crontab -l > /tmp/ct.bak_*` 留回滚)。
2. **大仓的语言服务器**: 多根工作区 + 1.4G `outputs` + 数据集时 Pylance 会吃满一个核和 2G 内存, 界面就像卡死。
   降载写进 `.vscode/settings.json`: `"python.languageServer": "None"` · `"python.analysis.diagnosticMode": "openFilesOnly"` ·
   `"python.analysis.indexing": false`。**F5 调试/断点照常可用**(走 debugpy, 不依赖 Pylance), 只是没有补全;
   要补全改回 `"Pylance"` 再 Reload Window。
3. **自己起的第二个 LSP**(如 Hermes 的 pyright-langserver, 1GB+): 停它, 不影响用户的 VSCode。
- 🔴 关掉 Pylance 后界面会弹 `Pylance has crashed N times in the last 3 minutes ... [Reload]` —— 那是**你 kill 的结果**,
  不是扩展坏了, 别照着它去"修扩展"; 汇报里主动解释一句。
- 🔴 **`python.languageServer` 写进 settings.json 不会立即生效**: 扩展只在**窗口重载时**重读该项,
  所以 kill 后 Pylance 会原地重起、继续索引 ⇒ 不要连杀(实测连杀到 5 次时它就自行停了并在状态栏留
  `has crashed N times`) —— 正确节奏是 **杀一次 → 让用户 Reload Window → 再量** CPU/RAM,
  并明确告诉他"F5/断点照样能用, 只是没补全"。
- 产线常驻的渲染/引擎循环(实测 150%/86%/73% CPU 各占一个核)不要为了"让界面快"去停, 先降自己的负载并向用户报出它们的名字。

## 用户接着会问的两件事 (先备好)
- **怎么打开这个工作区**: 桌面 `Z-MAX工程.desktop`(`Exec=/usr/bin/code <工作区文件>`) / `code <工作区文件>` /
  `文件 → 打开最近`。标题里的 `(Workspace)` 是 VSCode 对工作区文件的标注, 不是错误;
  想彻底去掉就让用户「打开文件夹」(排除项来自仓库内 `.vscode/settings.json`, 照样生效)。做桌面入口见 `gnome-desktop-launchers`。
- **怎么在里面调试工程**: F5 下拉已有现成配置 —— `🚀 全新调试进程 (studio.py)`(要先停常驻控制台, 否则两个实例
  抢相机/引擎/共享内存) 与 `🔌 Attach 现有控制台 (5678)`(只对带 `ZMAX_DEBUG=1` 起来的实例有效,
  桌面/服务起的默认不 listen)。断点绑定/空心的**根因清单**(惰性 import · 路径层数 · 模块加载方式 · 实例属性顶替 ·
  独立进程 · frozen modules · 断点行不是可执行语句) 与「不靠 VSCode 的 pdb 自救法」见 `zmax-console 技能的 references/vscode-debug-breakpoints.md`。

## 让用户自己「停在断点看变量」: attach 靶子 (不改产品代码)

用户说「debug、停在断点上、我看看变量」时, **不要**把 `breakpoint()` 插进业务源码交给他 —— 它会跟着提交跑进产线,
而且停住的是服务进程本身(整条链一起冻)。正确做法是起一个 **靶子脚本** (放 scratch, 不进仓库):

```python
import debugpy
debugpy.listen(("0.0.0.0", 5678))   # 0.0.0.0: 他可能从 LAN 网段连; 绑 127.0.0.1 就只有本机能连
debugpy.wait_for_client()           # 阻塞到有人 attach
sys.path[:0] = ["<repo>/src", "<repo>/tools"]
import <module> as M
debugpy.breakpoint()                # 连上即停, 立刻有 Locals 可看
M.<真函数>(...)                      # 只调真函数真源, 不写仿制实现
```

- `launch.json` 追加一条 attach: `type: python` · `request: attach` · `connect:{host,port}` · `justMyCode:false` ·
  `pathMappings:[{localRoot:<repo>, remoteRoot:<repo>}]`。**先备份再 json load→append→dump** —— 用户往往已有
  「断点 · 整个 GUI」之类的配置, 整份 `write_file` 会把它冲掉, 他下次 F5 就找不到自己那条了。
- **交接前必须自验 attach 真能停**, 否则他连上是一片空白。最小 DAP 客户端足够:
  `initialize` → `attach` → `setBreakpoints` → `configurationDone` → 等 `stopped` → `scopes`/`variables` 打 Locals。
  两个硬点: debugpy 的 attach **`arguments` 不能省**(省了回 `AttachRequest.__init__() missing 1 required
  positional argument`); 收包要按 `request_seq` 对响应, 否则事件与响应串台、`scopes` 会 KeyError。
- 自验会占掉**唯一**客户端, 断开后靶子就失活 ⇒ **交付给他之前重启一次靶子**并确认端口在 LISTEN。
- 靶子阻塞在 `wait_for_client`, 必须后台起; 回复里逐条给 `绝对路径:行号`(可直接粘贴) + 停住后 Locals 里会出现
  哪些变量(取帧的 arr/path/meta、检测的 det2d/det3d), 只说「你设个断点」等于没交付。

### 多根工作区 (`.code-workspace`): launch 配置写在工作区文件里, 不是根 `.vscode/launch.json`

🔴 **打开 `.code-workspace` 时, 调试项来自工作区文件自己的 `"launch"` 段
(`{"launch": {"version": "0.2.0", "configurations": [...]}}`) **加上**各根的 `.vscode/`，
两边的同名配置会同时出现（重复项就是这么来的）。只改根 `.vscode/launch.json` 时: 文件看着完全正确、
`json.load` 也对, 但 F5 下拉里那条可能不是你以为的那份 ⇒ 表现为"按了 F5 什么都没发生"，而人还在怀疑断点/代码。
🔴 **下拉菜单 = 并集：工作区文件的 `launch` 段 + 每个文件夹各自的 `.vscode/launch.json`**
（多根时就是 `文件夹 : 配置名`；仓库根本身也是其中一根时，它的 `.vscode/launch.json` 照样会被读进来）。
所以**同一组配置只能在 ONE 处声明**：声明两处 = 下拉里每条都出现两遍（用户会直接说"为什么能看到两个前端、两个后端，删掉重复的"）。

判/修顺序（别先怀疑 VSCode 或缓存）：
1. `grep -rn '"launch"' *.code-workspace` —— 工作区文件里有没有 `launch` 段；
2. 把工作区**每个 folder**（含 `.`）下的 `.vscode/launch.json` 都列出来 —— 子仓/外部依赖里也会有（
   `external/*/.code-workspace`、`external/*/.vscode/launch.json` 实测都会串进同一个下拉）；
3. 保留一处（推荐工作区 `launch` 段，改它不用碰各根目录），其余整段删掉；备份成 `/tmp/vscode_cfg_bak_<ts>/`；
4. 告诉用户必须 **Developer: Reload Window** —— 静默关侧栏/切文件都不会重读。

- 工作区 `launch` 段里的 `program` / `python` / `cwd` 一律写**绝对路径** (多根下 `${workspaceFolder}` 有歧义)。
- 改完回读校验三件: 工作区 JSON 能解析 · 每条配置的 `program`/`python` 存在 · `cwd` 是目录; 再把
  "下拉里选哪条 + 要按 Reload Window" 告诉用户。
- 用户说"还是有断点/附着、还是重复"时，先问他刚才有没有**再次** Reload：工作区文件是加载时读的，
  你在他 reload 之后才改的文件不会自动生效（这一条能让"改了没效果"的假象闭环）。

### 加一条「专项调试入口」(YOLO/推理/一次性脚本) 的正规落点

用户说"我要自己跑 X，在 launch.json 里给我建个 X 的调试配置"时按这四步走：

1. **写进工作区文件的 `launch` 段，不改根 `.vscode/launch.json`**：那个文件常是 `444` 只读
   **且被 GUI 模板整份重写**(本项目 `tools/gui/simulink_module.py` 的 `_vscode_launch_cfg()`，
   右键「打开 VSCode」即触发)。`chmod +w` 去改它 = 下次一右键就白改；工作区段没人动、且只在一处声明，
   下拉不会重复。工作区文件缺 `launch` 段就新建 `{"launch": {"version": "0.2.0", "configurations": [...]}}`。
2. **配置只放参数，逻辑落在带 `argparse` 的入口脚本**(如 `tools/yolo_debug_run.py`)：按「加载权重 / 开源 /
   推理 / 汇报 / 取帧迭代」切成 5 个 `def`，每个一段可断点的职责。全塞进 `main` 的话用户只能断在循环里，
   看不到权重、类别表、源形状。给 `--source / --weights / --conf / --device / --max-frames`，他要换图换权重
   就不必回来找你改 JSON。
3. **`justMyCode: false`** 才能 F11 进 ultralytics/torch 内部；交付里逐条给断点锚点
   (`绝对路径:行号` + 该行是什么)，如 `yolo_debug_run.py:82  r = model.predict(...)`。
4. 🔴 **每条配置的默认参数必须先用命令行等价命令跑一遍，且默认数据源要"跑得出结果"**：
   拿 AR 渲染图当默认源实测 0 检出(不在该权重的域里)，用户第一次 F5 就看到"检出 0 个"，会判成模型/配置坏了。
   同理**别拿多格拼接的诊断图当默认源**(几张图并排的对照 montage，比例和语义都不是相机口径；实测三格横拼
   736×288 = 2.56:1，被当成"单图"塞进默认参数，看图第一眼就会质疑比例)。
   默认源选能出目标的真数据(如训练帧目录)，交付时写清"N 帧 · 检出 M 个 · 置信 x.xx · 推理 x.xms"。
   三验齐了再交: JSON 可解析 · 每条 `program`/`python`/`cwd` 真存在 · 默认可跑(不是只在配置里写着)。
   写完后仍要 **Developer: Reload Window** 才会出现在下拉里。

🔴 **"F5 之后断点不进"先证"到底有没有进程起来"**, 这一步能一次排掉一大片方向:
```bash
ps -eo pid,lstart,args | grep -E "debugpy/(launcher|adapter)|--connect 127.0.0.1" | grep -v grep
wmctrl -lp | grep -i "<界面标题>"     # 窗口属主 pid + 标题本身就是状态读数
```
没有 launcher 进程 = 脚本压根没启动 (配置没被读到); 有进程但标题写着「未运行 — 点 ▶运行」= 程序起来了、
业务没跑; 两者都与断点无关。`lstart` 早于你改的文件 mtime = 他跑的是旧代码。

👉 **三个被当成「坏了」的正常现象**(会被追问「为什么跳到 xxx」「这步为什么这么久」「with ctx_factory 是干啥的」):
- F11 落进 `site-packages` 是对的 —— callee 就定义在那; `justMyCode:false` 才允许进, 想只看工程代码就设 `true`
  (工程目录里的模块仍算用户代码, 照样能停)。
- **单步耗时不能当性能结论**: pydevd 的 step-over 对 Python 行逐行回调, 一段非调试态 4 秒的库代码在 F10 下
  会变成几十秒。他问「这步为什么慢」时先给非调试态实测(可用计时脚本分段), 再说是一次性 import 还是真卡, 别顺着"卡死"查。
- **F11 先进 `torch/utils/_contextlib.py` 的 `context_decorator` 是装饰器壳, 不是跑偏**: `@torch.inference_mode()` /
  `@torch.no_grad()` 在定义时就把函数换成包装器, 调用时先 `with ctx_factory(): return func(*args, **kwargs)`
  (ctx_factory = clone 出的上下文实例, 进函数体前切 inference/grad 模式, 退出恢复); `@contextmanager` 装饰的生成器则先进
  `_wrap_generator`。再按一次 F10 穿过 `return func(...)` 就回原函数体(若函数体首行有插桩 `pass`, 会先停在那里)。

- **F11 看到 `merge_with_config_defaults` / `can_return_tuple` 是 transformers 给 forward 套的包装层**, 不是你的模型:
  它把 use_cache/vision_feature_layer/vision_feature_select_strategy 从 `self.config` 填成默认值(显式传的优先),
  再转给真 forward; 纯 ViTModel.forward 在 `transformers/models/vit/modeling_vit.py:369`, 直接在那打断点。
- **模块顶层按 F10 只会在 `def` 之间跳**: def 行只创建函数对象、不执行函数体, 所以一路单步会"只看到函数名"——
  要进函数得走到调用它的那一行按 F11, 或在函数体内打断点。
- **`self.encoder` 这类属性访问会进 `nn.Module.__getattr__`**(torch/nn/modules/module.py): 子模块/参数存在
  `_modules` / `_parameters` / `_buffers` 字典里, 实例属性查不到就按名字翻字典, 翻不到才抛 `AttributeError`
  (权重/config 缺模块时那条报错也在这里)。它只是查字典, F10 跳过。
- **程序跑完会落进 `concurrent/futures/thread.py::_python_exit`**: 由 `threading._register_atexit` 注册, 退出时给
  ThreadPoolExecutor 的 worker 发 wakeup 再 `join`。看到它就是脚本已结束(transformers/stable_* 在加载时建过线程池),
  按 F5 收尾或 Shift+F5 停止, 别逐行 F10 —— 那一步会阻塞等线程。

### 单线程调试档 (550B) 的 launch 配置

那条配置的 `env` 必须给全, 少一项就不是"单线程 550B 调试":
`OMP/MKL/OPENBLAS/NUMEXPR/VECLIB/TORCH_NUM_THREADS=1` · `MALLOC_ARENA_MAX=2` ·
`ZMAX_SINGLE_THREAD=1` · `ZMAX_DEBUG_MODE=1` · `ZMAX_PRODUCT=550B` · `PYTHONUNBUFFERED=1`
· `PYDEVD_DISABLE_FILE_VALIDATION=1`，并且那条配置要带 `"pythonArgs": ["-X", "frozen_modules=off"]`：
Python 3.11 的 frozen bytecode 会让 debugpy 漏断点(它自己会在 stderr 警告)，`args` 是传给被调程序的、必须用 `pythonArgs`。
少了这一项的表现不是报错，而是**断点永远不停**。

🔴 **`"env": {}` 是最常见的陷阱**: 用户自己贴/手写的配置块往往空着。程序仍能 F5 起来、界面也正常,
但档位门只看 `ZMAX_PRODUCT` —— 缺了就不在标定/调试档, 深调试被下游拒掉。**报错不在启动时, 在下游**, 难查。
改之前先跑一遍逐字段比对(把用户贴的 JSON 当期望值, 与文件里那条逐键 diff 并说明在第几条), 别只回一句"是的"。

**"单线程"要三层都做, 缺一层就还有线程在别处算**:
1. 解释器早期灌 BLAS env(必须在第一行 `import numpy/torch` 之前; 事后 `torch.set_num_threads()` 改不了
   已建好的 OpenBLAS 池)。放程序入口模块顶部, 留 `ZMAX_MULTI_THREAD=1` 逃生口, 不做静默切换。
2. 运行期再压 torch/cv2(`set_num_threads(1)` / `set_num_interop_threads(1)` / `cv2.setNumThreads(1)`) ——
   env 只影响首次初始化。
3. 节点内自己起的后台线程(`Thread(target=_job)` 那种异步推理)在单线程下要切同步分支 —— 否则人停在主线程,
   算在别的线程跑, 断点停不住、线程数也说不清。输出里标 `mode="sync"` 让下游看得出是真算还是回放。

**判"单线程"看计算线程, 不看进程线程总数**: GUI 的 Qt 线程与第三方监视线程(transformers 的 `tqdm_monitor`)
一直在, `ls /proc/<pid>/task | wc -l` 永远不会等于 1。自证一行:
`import torch, threading; torch.get_num_threads(), threading.current_thread().name` → `(1, 'MainThread')`。
常驻服务(画布/引擎循环)不受这些 env 影响, 它们不是调试档 —— 别为了让调试单线程去改服务 unit。

🔴 **env 没进进程时先查「文件被谁重写」, 再谈 Reload Window —— 顺序反了会连着几轮白改**:
`.vscode/launch.json` 这类产物可能由程序自己的模板**整份重写** (本项目 `simulink_module._vscode_launch_cfg()`,
右键「打开 VSCode / 进入源码」就触发)。手工 patch 的 env 会在那一刻被冲回 `{}`, 而 patch/diff 当时是成功的、
文件里看不出任何异常, 用户按你说的 Reload / 重启也永远好不了。排查顺序:
1. `tr '\0' '\n' < /proc/<pid>/environ | grep -E 'ZMAX_PRODUCT|ZMAX_SINGLE_THREAD|OMP_NUM_THREADS'`
   —— 全空 = 配置根本没进进程 (这一步能直接排掉"代码/断点"方向);
2. `grep -rn "launch.json" --include=*.py .` 找重写者; 有模板就**只改模板**, 再用模板重新生成并**回读盘上文件确认字段在**;
3. 最后才提 Reload Window —— 它只对"文件本身已经对了、VSCode 缓存旧配置"这一种情形有效。

改了源码/配置要判"新东西到底进没进那个进程"不用猜: `ps -o lstart= -p <调试进程 pid>` 与 `stat -c %y` 比一下 ——
进程启动时间早于文件 mtime 就是还在用旧的。用 `pgrep -af "debugpy/launcher.*<入口>.py"` 找那个 pid,
不要 `pkill -f`。

🔴 **断点打在文件里的「内嵌 HTML/JS 字符串」行上 = 永远不会停**: 单文件页面常把整段 HTML+JS 塞进 `X = r"""…"""`,
字符串区间内的行号不是可执行的 Python 语句(debugpy 静默忽略) ⇒ 先确认断点行不在字符串里; JS 侧改用 Chromium F12 → Sources 给内联脚本打断点。
另一个自证信号: 命中断点后 debugpy 会挂起该进程**所有线程**, 同端口连 `/healthz` 也超时(`code:000`) —— 这是“已停在断点等你看变量”的证据, 不是服务挂了;
而且只有 curl 真正触发那条函数的 URL 才会停 (页面路由未必触发它, 如只请求 scene.json 不跑 plan.json 路由)。`/space/tray/scene` 这类单文件页面模块的行数构成与三段调用链/断点排障见 `space-blueprint-pages` 的 `references/tray-scene-page-call-chain.md`。

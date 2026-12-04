# 画布节点编号与单线程按序执行 (VEH.5.xx · exec.order)

用途: 给状态空间画布上的功能节点做「工程编号」, 并让执行器按编号 01→N 单线程依次跑。
编号是给人看的顺序凭据 (老倪要「后两位 01～86, 这样我就能知道顺序」), 执行器靠它定拍内次序。

## 🔴 演示红线 (用户就坐在屏幕前看着)

- 不抢鼠标: 控制台走 `/tmp/zmax_nav_cmd` 命令通道, VSCode 只注入键盘 (`xdotool key F10`), 不用 `mousemove`。
- 窗口由用户自己排好 (左 VSCode / 右画布 / 下终端): 重启后用 `wmctrl -ir <win> -e 0,x,y,w,h` 按原几何还原, 其他窗口不碰。
- 「每行停 1 秒」= F10 逐行, 不是 F5 到断点; 画布同步设 12~15 秒/节点才跟得上 (见 §6)。
- 进度报数字 (第几个 / 已用时长 / 剩余 ETA), 不要说「稍等」。

## 0. 口径 (先定死, 别边做边改)

- 号段格式: `VEH.5.<两位全局序号>` (01…86)。**不要**按层重置 (5xx/4xx 那种) 再来一轮 — 用户最终要的是全局连号。
- 排序: 先按所在行带 (row_bg) 的 y 从上到下, 再按节点 y, 再按 x (即 L5→L1, 行内从左到右)。
  按物理位置排出来的技能节点可能是 SK01→SK07→SK02…, 这是对的 (位置序), 不要擅自改成技能号序。
- 只改 `nodes[].id` 与 `links[].f/t`; **`name` 一个字都不改** (见坑 1)。
- 行带 `row_bg` 的 id 不动 (它们不是逻辑节点, 执行器本来就跳过)。
- 原 id 存 `params.orig_id`, 另出 `data/database/zmax/node_id_map.json` 正反查表。

## 1. 规程 (脚本化, 先 --dry 再落盘)

1. `tools/renumber_seq.py <repo> --dry` 打印完整映射表, 逐层核对顺序; 确认后再去掉 `--dry`。
2. 脚本要做的事 (顺序不能乱):
   - 备份画布 `state_space_obs.json.bak_seq_<ts>`
   - 改 id / links, 写 `params.orig_id`
   - 写画布 `exec` 段:
     ```json
     "exec": {"mode": "sequential", "seq": 1,
              "rule": "VEH.5.01→86 = 从上到下/从左到右 (L5→L1)",
              "order": ["VEH.5.01", "…"],
              "names": ["📦 数据源 (…)", "…"]}
     ```
     `names` 必须有 —— 它是 id 被重生成时的兜底 (见坑 2)。
   - 同步三处落点: 画布唯一依据 + `zmax_space.proj` 的 canvas 段 + `SS_主工程_任务配置.zmaxproj` 的 canvas 段
     (只改画布文件 → 用户点「打开总工程」就回退)
3. 重建工程库 `tools/engineering_db.py build` + `check`(判据须全绿), `flows.load_canvas()` 回读校验无问题。
4. 双侧一致: 550A/550B (本机) 与 550C (intel) 画布 md5 必须逐字节相同; 不同就先 diff 出差异节点再补。

## 2. 让执行器按编号跑 (接线)

`tools/gui/simulink_module.py` 两处改 (仓库里 `tools/simulink_module.py` 是副本, 同步改):

1. `load_flow(flow)` 里记顺序: `self._exec_order = flow["exec"]["order"]`, `self._exec_names = flow["exec"]["names"]`。
   **新画布没带 exec 段时不要覆盖已有的 order** (工程存档/模板常常不带), 否则已读到的顺序被清空。
2. `_topo_sort()` 开头插分支: 有 `_exec_order` 且 `ZMAX_EXEC_SEQ != "0"` ⇒ 返回按编号过滤后的顺序
   (画布后加的节点追加到尾部), 否则走原拓扑排序。环境变量 `ZMAX_EXEC_SEQ=0` 是唯一回退开关。
3. 单步链 `_state_space_step()` 首次建序时优先用 exec.order (全量), 没有才退回「能力档位过滤」老逻辑。

验证方法: 不要 headless import GUI 模块 (无显示环境里 import 会直接段错误, 与改动无关)。
用 AST 把 `_topo_sort` 单独抠出来编译, 喂一个只有 `nodes/links/_exec_order` 的假对象:

```python
tree = ast.parse(open('tools/gui/simulink_module.py').read())
fn = [f for c in tree.body if isinstance(c, ast.ClassDef) and c.name == 'SimulinkModule'
      for f in c.body if isinstance(f, ast.FunctionDef) and f.name == '_topo_sort'][0]
g = {'_os_mod': os}; exec(compile(ast.Module([fn], []), '<t>', 'exec'), g)
```

断言: 执行器返回序列 == `exec.order` 逐位一致; 设 `ZMAX_EXEC_SEQ=0` 后序列应变成拓扑序 (两者必须不同)。
再统计「源编号在目标之后」的边数 = 反馈边条数, 交付时如实说明这些边读上一拍的值
(环是图结构本身, 不是漏跑)。

## 3. 自动单步 (让画布自己从 01 走到 N, 用户看着)

env `ZMAX_AUTOSTEP_MS=1000` 启动控制台 ⇒ `SimulinkModule.__init__` 里等画布载入 (功能节点 ≥10) 后起 QTimer,
每 N 毫秒调一次 `step_sim()`; 走完 `_ss_step_idx >= len(order)` 或连续 3 拍无进展就停。

必跳的两类节点 (不跳就卡死整轮):

| 类别 | 判据 | 处理 | 原因 |
|---|---|---|---|
| 切档开关 | `params.cap_switch` | **保留在序列里**, 只高亮+打日志, 不调执行 | 单步执行它=真切档, 弹确认框并改档位。把它剔出序列会让画布 85 步 vs 代码 86 节点**永远错位**; 保留在序列里只跳过执行, 才能与 VSCode 逐行调试 1:1 对齐 |
| 观察器/质量门 | `params.viz_kind` / `params.verif_layer` | 保留在序列里但只高亮+打日志, 不调 `execute_node_logic` | 会自动开 4 个窗口/跑用例, 控制台 not responding |
| 远端模型服务 | name 含 INTACT / DeepSeek / Qwen / SmolVLA / VLM / 视觉语言 | 只高亮+打日志, 跳过执行 | 服务不可达时 connect 卡在 SYN-SENT, 整轮单步死住 |

判断是不是这一类: `ss -tnp | grep "pid=$(pgrep -f 'stud[i]o.py' | head -1)"`。
出现 `SYN-SENT  …:8800` 就是节点在等远端服务, 不是引擎慢; 同时 `nvidia-smi` GPU 0%、
进程 `State: S` ⇒ 网络阻塞。`socket.setdefaulttimeout(3)` 对它无效 (卡的是连接重试), 唯一稳的办法是把这类节点从执行序列里剔掉。

取证: GUI 终端 `_log()` 的内容**不进** `/tmp/studio_launch.log`, 想留证据就自己往固定文件追加
(如 `/tmp/zmax_autostep.log`: 每拍写 `[i/N] step_idx=i`, 启动行记 间隔/目标/顺序条数, 结束行记 `n/N`)。
每拍都写、不要只在结束时写 —— 卡死时能看出停在第几步。

## 4. 坑 (每条都踩过)

1. **改节点 name = 断执行链**。执行器靠 `name → registry.match_node()` 找实现, canvas id 只是键。
   想让人看见编号, 别去改 name、也别在卡片上画徽标 (用户明确说「不要显示」)。
2. **GUI 内存里的 node id 会被重生成** (`n<时间戳><序号>`, 如 `n1796393961288aak`)。
   一旦内存 id ≠ 磁盘编号, 按 id 取顺序会得到空集, 静默退化成一个 50 条的子集, 现象是「单步走到 50 就结束」。
   正确做法: id 命中率不足一半时改按 `exec.names` 对齐节点, 并保留这条兜底。
3. **编号在界面上要显示, 但落点由用户定**。他要的是「每个节点右下角显示 ID」+ 终端「节点名称和顺序」:
   - 徽标画在 `paint()` 里 `_mw_badge()` **之后** (单独 `_paint_code_badge`), 画在 `_paint_core` 里会被中间件徽标/emoji 盖住或截断成 `VEH.`;
   - 编号按 `name` 从画布 `exec.order` + `exec.names` 反查 (带 mtime 缓存), **不要**用内存里的 `nXXXX` id 显示;
   - 终端行写成 `⏭ 单步 [n/N] VEH.5.xx 节点名`, 编号前缀同样来自 name→code 映射。
   位置不要自选: 左上角那版被要求当场删掉, 白改一轮。
4. **重启控制台必须 `kill -9 <pid>`**, 不能正常关窗 (`closeEvent` 会把内存里的旧画布写回工程存档)。
5. **`pkill -9 -f "studio.py"` 会杀掉自己的 shell** —— agent 的命令行里就含这个字符串, 匹配到自己。
   用 `pgrep -f "stud[i]o.py"` (方括号让模式不匹配自身) 或直接 `kill -9 <pid>`。
6. 从外部点按钮 (xdotool) 不可靠: 窗口会被终端/浏览器盖住, 点空还会误触别的按钮。
   优先用 env + 内部 timer 驱动; 要点击就先 `wmctrl -a <窗口名>` 置前, 并且点完立刻截图核对计数是否 +1。
7. 外挂顺序表的数值口径: 先按「档位过滤」跑过一轮 50 个, 再改 86 个, 先把旧顺序产物清掉
   (`_step_order`/`_ss_step_order` 置 None), 否则新顺序不生效。
8. **「走完」判据别只看 `_ss_step_order`** —— 它可能是 `None` (引擎轨迹没建成/画布被重载),
   于是每拍都判「已结束」把 timer 停掉, 现象是「1/85 就结束」。用
   `total = len(_ss_step_order or []) or 目标数` 再比 `_ss_step_idx`; 无进展计数单独兜 (连续 3 拍才停)。
9. 顺序表里带 `names` 之后, 校核也要按名字: 画布文件的 id 与内存 id 不同是常态, 只比 id 会误判「顺序丢了」。
10. **每发一次自动单步命令都会新建 QTimer**。不先停旧的 ⇒ 两个 timer 各推一步 = 2 倍速, 现象是「画布跑得比 VSCode 快一倍」且 log 相邻两行只差半个间隔。`autostep_go()` 里先 `stop()` 旧 `_as_timer` 再起新的; 现场诊断就看 log 相邻两步时间差是否等于设定间隔。
11. 换节奏 (如 1000→15000ms/节点) 用 `ss_step <ms>` 重启即可, **不必重启 GUI**; 但要让新间隔生效, 老的 timer 必须被停掉 (见坑 10)。

## 6. 与 VSCode 逐行调试同步演示 (用户「我看着」)

两条线各按自己的速率走, 但**节点边界要对齐**:

- 画布: `echo 'ss_step <ms>' > /tmp/zmax_nav_cmd` (命令通道, 全程不碰鼠标)
- VSCode: 跑 86 节点驱动脚本 `tools/ss_step86_debug.py`, launch 配置加 `"stopOnEntry": true`,
  用 **F10 (Step Over) 每行 1 秒** 推进 —— F5 只在断点停, 用户明确要「每行都停」

速率实测 (照这个算给用户, 别只说「稍等」): F10 循环 `sleep 1.0` ⇒ 877 行 / 14.6 分钟 ≈ 1 行/秒;
一个节点约 12~15 行 ⇒ **画布要设 12000~15000 ms/节点**才能同步换节点; 画布 1000ms 会远远跑在前面。

驱动脚本形态: 顺序取 `exec.order` + `exec.names`, 每轮 `registry.match_node(name)` 打印
`[i/86] VEH.5.xx ✅ 名称 → impl_key src`, 同时 append 到 `/tmp/zmax_vs_step.log`, 末尾写 `DONE`;
外部用 `while ! grep -q DONE /tmp/zmax_vs_step.log; do xdotool key F10; sleep 1; done` 控节奏并在完成时自动停。

VSCode 侧只注入键盘、不动鼠标 (用户红线):

- 选配置必须走 `Ctrl+Shift+P` → `Debug: Select and Start Debugging` → 输配置名 → Enter。
  **不要直接按 F5** —— F5 用「上次选中的配置」, 曾把「全新调试进程 (studio.py)」当驱动脚本启动, 又开出一个控制台窗口。
- 起错立刻 `Shift+F5` 停; 用状态栏配置名核对 (如 `🔢 86节点单步驱动`)。
- 结束判据看脚本自己写的 `DONE` 行, 不要靠「按键次数」猜 (会丢键, 停在 81/86)。

## 6b. 「真跑」86 节点 (只打印 match_node 的驱动会被否掉)

用户要的是「所有代码逻辑都要运行, 真正走遍每个节点」—— 只做 `registry.match_node(name)` + 打印的驱动
会被当场判成「不是 step86 debug循环」。真跑形态 (`tools/ss_run86_real.py`) 三条硬约束:

1. **逐节点走真派发链**: `runtime.execute_node_logic(mod_stub, node, label=nid)` (与画布双击/单步同一条),
   `mod_stub` 只需 `_trace_nodes = False` 和 `_log(msg)` (转 print + 追加日志)。
   实测 86 个节点真执行约 20 秒, 日志里能看到真数字 (检测框数/3D 点/群反演残差), 不是占位输出。
2. 🔴 **超时只能用「主线程 + 守卫式 SIGALRM」**:
   ```python
   _GUARD = {"on": False}
   def _alarm(s, f):
       if _GUARD["on"]: raise _Timeout()          # 保护区外惰性忽略, 不炸外层
   # 调用处: _GUARD["on"]=True; signal.alarm(4); try: fn() finally: _GUARD["on"]=False; signal.alarm(0)
   ```
   - 线程看门狗 (`Thread` + `join(4)`) **会把节点搬到非主线程** → Qt/单例锁/引擎状态阻塞, 第 ~70 个节点起无输出,
     看着像卡死; 节点实现默认按主线程写。
   - 裸 `signal.alarm` + 无守卫 handler 会在保护区**外**抛 `_Timeout` 直接终止整轮 (traceback 落在 `_alarm` 行)。
3. **开头 `socket.setdefaulttimeout(3)`**, 与画布单步同口径; 否则远端模型服务不可达时挂死不返回。

训练段 (晚上模式) 不是本脚本干的事: 接 `tools/joint_train_all.py --only L4,L3,L2`,
它自己的数据/显存前置门见 `zmax-policy-training-eval`。

## 7. 无鼠标驱动控制台 (hide 侧栏 / 按需单步)

在 `studio.py` 的 `_poll_nav_cmd` elif 链里加两条命令, 之后一律用 `printf '…\n' > /tmp/zmax_nav_cmd` 驱动:

- `side_hide` / `side_show` → `SimulinkModule.side_toggle(True/False)`: 收起/展开右侧「主参数 M」栏 (画布占满)
- `ss_step <ms>` → `autostep_go(ms)`: 按需重启自动单步, 不用重开 GUI

加命令要重启控制台才生效, 但用户排好的窗口不能动:
先用 `xdotool getwindowgeometry --shell <win>` 记下 X/Y/W/H, 重启后 `wmctrl -ir <win> -e 0,<x>,<y>,<w>,<h>` 按原值还原;
VSCode / 浏览器窗口一律不碰。重启前 `kill -9 <pid>` (正常关窗会把旧画布写回存档)。

## 8. 交付话术
报「跑了多少 / 跳过什么 / 为什么跳过」, 不要把「跳过」说成「跑完」:
已执行 N 个 + 跳过 1 个切档开关 + M 个观察器只高亮 → 成功/失败计数, 末尾节点名与编号。

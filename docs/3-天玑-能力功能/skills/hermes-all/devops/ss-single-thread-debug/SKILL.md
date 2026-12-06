---
name: ss-single-thread-debug
description: "Use when 单线程或断点调试状态空间(断点不进/decide不执行/停了还动)。先排除同步阻塞与已下发段。"
version: 1.0.0
author: Hermes Agent
license: private
metadata:
  hermes:
    tags: [zmax, state-space, debug, single-thread, vscode, trajectory]
    related_skills: [l2-node-signal-linkage, node-inspect-debugger, node-single-step-debug]
---

# 状态空间单线程 / 断点调试

## When to Use
- 断点打了却从不命中、`n_cycle` 一直是 0；
- 单线程/GUI 单线程档下引擎“一拍都跑不完”、界面卡；
- 按了停止或停在断点但机器人还在动；
- 轨迹 flow 一直打印“对齐到真机最近点”而一步不走；
- 出现 `SystemExit: 2` / “已有工程入口在运行”。

入口是 `src/lerobot/engineering/start.py`（持 `/tmp/zmax_start.lock`），它在同进程里 `import ss_canvas_loop as engine; engine.main()`。
周期循环在 `tools/ss_canvas_loop.py` 的 `while True:`（每拍 `prj.step(only=_run)`）。
`DispatchFSM.step()` **不在主循环里**，只在 `cognition.ActionModulator.advance()`（`cognition.py:403`）被推进一步 ——
所以 `scheduler_fsm.n_cycle` 只在调制器被调用时才涨，且只在状态迁移时落盘（`n_trans` 不变就别拿 n_cycle 判活，
要看 `zmax_data/ss_live/exec_state.json` 的 mtime）。

### 🔴 状态机住在调制器里，但真机链路原来根本没人推进它
`grep -rn '\.advance(' --include=*.py src tools` 的调用者只有 `verification/verification_layer.py`（单测）
和 `engine/sim.py`（仿真）；真机链 `safety_limit_impl.py` 只调 `mod.decide()`。
后果：`DispatchFSM.step()` 一次不跑 ⇒ `ss_fsm.json` 冻在某个 state（`n_cycle` 不动、`age` 一直涨），
**打在 `step()` 里的任何断点（含 `return self.state`）永不命中**，而 `decide()` 的断点照常进 —— 这组合极易误判成“断点坏了”。
判据：臂在走 / `decide()` 每次进，但 `ss_fsm.json` 的 state 与 `n_cycle` 半小时不变。
修法（已落地，离线实测 `n_cycle` 0→1→2）：
- `cognition.decide()` 开头每拍 `self.advance(contact_p, dist_h, d_xy, gripper=u_ff[3], depth,
  grasp_force, peg_z, peg_z_grasp, hole_z, placed, lifted, at_grasp_pose, dist_aoi)`，全部从 `meta` 取、整段 try/except。
- `safety_limit_impl.py` 调 `decide` 时把 `_SS_STATE` 里的几何/力证据打包成 `meta=` 传进去（否则 advance 拿到的全是 None，
  每次都走“证据不足”分支）。
断点选行（`scheduler_fsm.py`，**别打在 252 上**）：
- **181 `self.n_cycle += 1` = 唯一每拍必过**的行（真正的周期锚，调试首选）。
- 247 `return self.state` = 只在「证据不足 `target is None`」分支走；调试档把感知节点跳了，
  几何证据全 None ⇒ **每拍都从这里提前返回**。
- 252 `return self.state` = 只在「确认迁移」后 —— **证据为空时永远到不了**。
  用户坚持打 252 且“从不命中”时，先解释这三条出口（人话：他截的是到不了的那一站），再让他改打 181/247。
- 209 `return self.state` = 只在「夹持丢失回退」分支。

### 状态机为什么停在“接近”（证据链缺口）
`step()` 判迁移要 `dist_h / d_xy / depth / grasp_force / peg_z / hole_z`；调试档跳过 YOLO/2D→3D/AOI ⇒
这些键在 `_SS_STATE` 里根本不存在 ⇒ 永远“证据不足”。要它真走完 接近→对位→下降，
得从 `zmax_data/rokae_sdk/tcp_out/latest.json` 的真值算 `dist_h`（配孔位标定）喂进 `meta`，
而不是解开感知节点（那会把断点重新卡死）。

## 铁律: 单线程档会把异步节点变成同步阻塞

`ZMAX_SINGLE_THREAD=1` ⇒ `thread_policy.spawn_or_inline()` 当场执行，不起线程。
任何一次 HTTP/RPC/模型加载都会**卡住整拍** ⇒ 下游 `decide()` 轮不到 ⇒ 断点永不命中、`n_cycle=0`。
判定手段（不要猜）：

```bash
# 1) 找真调试进程: 别只靠 debugpy 的父子关系(launcher 的 child 会变、会查不到), 用 env 反查最稳
for p in $(ls /proc | grep -E '^[0-9]+$'); do E=/proc/$p/environ; [ -r "$E" ] || continue; \
  tr '\0' '\n' < $E 2>/dev/null | grep -qx 'ZMAX_ORCH=1' && \
  tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | grep -q 'engineering/start\.py' && echo $p; done | head -1
# 读别人的 /proc/*/environ 会 Permission denied ⇒ 必须先 [ -r ] 过滤, 否则整段循环报错中断
sudo py-spy dump --pid $CH | head -20      # 看卡在哪个 impl
```

已知会阻塞的节点（逐个实测）：`ss_llm_in` / `n_dsvl` / `ssvlm`（scene_vlm.urlopen，默认 60s）、
`ssaoi`（10082/10083 两个 HTTP）、`ssintact` 系（model_adapter._rpc）、`swds`（内部 `while+sleep(0.8)`）、
`ssdec`（Flow-Matching 动作头 `from_pretrained` 加载 SmolVLA 权重，C 层、最慢且调试器挂不住）。

固定解法（已落在 `tools/run_backend_start.sh`，调试档照抄）：

```bash
export ZMAX_SINGLE_THREAD=1
export ZMAX_AOI_OFF=1                 # ss_aoi._ensure_worker 直接不巡检
export ZMAX_SKIP_IDS="ssyolo,ssllm,ssreason,n_vlm_llm,n_dsvl,ss_l5,ss_seg,ssaoi,ssvlm,\
ssllm_in,ssintact,ssintact_dec,swintact,ss_lora_l4,ssmani_exp,ss_mem_l3,ssbg_vlm,ss_man,\
ss_mani_eng,ssmani_c,ssmani_p,n_calib_mani,n_geoplan,swds,swvideo,n_realscene,ssrender,\
ssdec,ss2d3d,ss_lora_l3"
export ZMAX_CORE_IDS="ssobs,sssensor,ssff,ssest,sspred,ssinnov,sssched,sslimit,ssact,sstactile,n_moveit,n_exec"
export ZMAX_FULL_EVERY=999999          # 不跑整张画布(否则第 0 拍就是全量, 照样卡)
```

🔴 **`ZMAX_CORE_IDS` 不是"通用核心链", 是"这一轮我要看的那条链"** —— 里面没有的节点在
`FULL_EVERY=999999` 下**一拍都不跑**，打在它里面的红点永远不命中（判据见下面第 6 类）。
调 `motion_plan` / `plan_guide` 就得把 `n_moveit` 放进来（`n_exec` 之前，与画布顺序 段表→执行器 一致）；
调感知/记忆节点同理。改完必须核引擎启动行 `🐢 慢车道: … 其余拍只跑核心链 <列表>` 里真的有它。
权威真源是 `start.py::_debug_defaults()`（单线程档自动 setdefault 这套值），
这份 export 块只是给人看的口径——**别两处各维护一份再互相漂移**，改默认值只改代码。

### 两点容易踩空
- **`n_tick % FULL_EVERY == 0` 在第 0 拍恒成立** ⇒ 只设 CORE_IDS 不够，FULL_EVERY 必须一起放大，否则第一拍仍全量。
- **联网必须在 socket 层一次兜住**：节点各走各的路（`_vlm_ask_async` 只覆盖 VLM，L5 走 `l5_intent._call`，
  AOI 走自己的 HTTP，INTACT 走 `_rpc`），逐节点打补丁是打地鼠——补完一处，下一拍又从另一个节点卡满超时。
  正解（已落在 `start.py::_offline_guard()`，`main()` 第一步调用）：单线程档或 `ZMAX_LLM_OFF=1` 时把
  `socket.create_connection` / `socket.socket.connect` 换成**外网立即 OSError、环回放行**
  （`127.` `::1` `localhost` `0.0.0.0` —— 8793/8797 必须通），节点按“没值”降级，节拍照走。
  验收三条：外网 `0.0000s` 抛错、`urllib.request.urlopen` 抛 `URLError`、环回 `0.0001s` 通。要真联网显式 `ZMAX_LLM_ONLINE=1`。
  ⚠️ 白名单里**绝不能有空字符串**：`host.startswith("")` 恒真 ⇒ 所有主机都算本地，护栏静默失效（自测才发现）。
- **`spawn_or_inline` 再补一道标签闸**：单线程档对名称含 `l5_intent / vlm / llm / deepseek / openai / http / api`
  的后台任务直接跳过（返回 `None`，调用方按没值降级）并记账到 `thread_policy._STATE["skip_net"]`；
  非联网任务（如 `calc_ff`）照常当场执行。验收：跳过任务未执行、普通任务 `hit==[1]`。

## 排查第 0 步：先证“进程里跑的是新代码”
一个调试会话能连着跑几十分钟；用户在 VSCode 里按 F5 常常只是**继续**，不是重启 ⇒ 补丁全在磁盘上、
进程里仍是旧码，此时按原现象复诊全是白费（本类问题最常见的时间黑洞）。

```bash
ps -o etime= -p $CH                     # 进程年龄（$CH 见上面找真调试进程）
ls -l --time-style=+%H:%M <刚改的文件>   # 补丁时间
```
进程年龄 **小于** 补丁时间 ⇒ 旧码在跑。处置：`sudo kill -TERM $CH` 再 `-KILL` 关掉该会话，让用户重新 F5，
**不要在旧进程上继续找原因**；关之前确认执行器已无（见“杀容器”一节），并给一次位姿两拍静止证据。
每次改完代码，先核这一项，再谈 py-spy 栈。

## 断点不进的七类原因（按命中率）
0. **`ctl_auth.check()` 返回的是 tuple `(ok, msg)`，不是 dict** —— 答“谁在控制”时直接 `.get()` 会
   `AttributeError: 'tuple' object has no attribute 'get'`（`inspect.signature` 先看一眼，别凭记忆写报数脚本）。
   正确用法：`ok, msg = ctl_auth.check()` ⇒ `armed=True · 调试·无限 · epoch=264`。
1. 进程被卡在某个同步 IO 节点（上面）⇒ 用 py-spy 看栈，不要挪断点。
2. 会话其实**已经停在别处**（如 `start.py` 的 `hook()`，或已停在目标行本身）。
   `_do_wait_suspend → do_wait_suspend → <file>:<line>` 就是“**已命中并挂在该行**”的铁证 ——
   先出这个栈再谈别的。pydevd 报的行常是断点行的**上一行**（语句跨行/编译位置），停在 `N` 而红点在 `N+1`
   同样是命中，不要判成“没进”。此时用户说“没进”通常是编辑器打开的是另一份同名文件（仓库里有 3 份 `cognition.py`），
   让他点左侧「调用栈」第一条跳转；同时删掉多余红点、关掉 “Uncaught exceptions” 暂停，再 F5。
3. 卡在**模型权重加载的 C 层**：`_load_policy → from_pretrained → transformers init_weights`（torch C 扩展）。
   pydevd 只能在字节码层挂起，进程陷在 C 调用里时**既挂不住也命不中**，表现就是“臂在动、断点不进”。
   默认把 `ssdec`（Flow-Matching 动作头 / `n_dit`）连同 `ss2d3d`、`ss_lora_l3`、`ssmani_exp` 一起放进 `ZMAX_SKIP_IDS`。
   🔴 **要在这个节点自己的代码里断点, 必须反过来**: 从 `ZMAX_SKIP_IDS` 删掉 `ssdec`, 同时加进 `ZMAX_CORE_IDS`
   (SKIP 优先于 CORE, 只加 core 不删 skip 等于没改; 改完用引擎启动行核对那串列表)。
   代价: 首拍加载 SmolVLA ~10s 挂不住, 之后每拍同步跑一次 500M 前向, 单拍 40ms → 0.3~1s。
   同源判据: 这个节点的 `_load_policy` 一旦失败(含下面的 hub 卡住), 熔断 60s 内每拍重试 —— 循环反复重启就是这么来的。
4. 行号漂移：在 `decide()` 入口插代码会让后面的行整段下移（`return u, f"阶段 {st}{tag}"` 曾是 573，插锚后是 587）。
   断点前先 `grep -n 'return u, f"阶段'` 拿真行号。
5. **这段代码根本不在你的 debuggee 里 / 不在当前链路上**（两种原因常同时成立，任一个都让红点永不命中）：
   ```bash
   # 🔴 别用 grep -c '<模块>' /proc/<pid>/maps 判断 Python 模块有没有 import:
   #    纯 .py 由 open/compile 读入, 从不进 maps(只有 mmap 的 .so/权重/数据文件才在)
   #    ⇒ 计数 0 是恒真的, 拿它下结论必然误判成"没加载"。真判据只有三条:
   #    ① 引擎启动行「🐢 慢车道: … 其余拍只跑核心链 <列表>」里有没有该节点 id
   #    ② ZMAX_CORE_IDS 与 ZMAX_SKIP_IDS 的关系: SKIP 优先(ss_canvas_loop 先剔 skip 再跑 core),
   #       同一个 id 同时在两边 = 不跑; 加进 core 必须同时从 skip 删掉
   #    ③ py-spy 栈里出现该文件的函数名 = 它跑了, 只是卡在别处(不是没进链路)
   awk 'NR<=<行号> && /^def /{n=NR; l=$0} END{print n": "l}' <文件>   # 该行所属函数, 再核它在不在当前链路
   ```
   已知案例：`exec/daemon.py:868` 跑在 l2_daemon（systemd 独立进程，`maps` 命中 0），且该行属于 `run_rot_chunks()`（只服务 J6 分段自转）⇒ 215 点轨迹这条链路根本不执行它。
   第二个高频案例（L2 规划/执行节点不命中）：`ZMAX_AUTO_TRAJ=1` 的 start.py 走 `RealTrajFlow`（`start.py:272`）
   → `POST /api/arm/step_traj` → 容器 `arm_step_traj.py`，**全程不 import `motion_plan`**；
   `n_moveit` / `n_exec` / `ssact` 只由 `tools/ss_canvas_loop.py` 调（`:103` 的 `ZMAX_CORE_IDS` 白名单）。
   判据：`/proc/<pid>/environ` 里 `ZMAX_AUTO_TRAJ=1` 且 `zmax_data/ss_live/action.json` 的 `src=traj215`
   ⇒ 规划节点这条链没跑，断点永远不会命中（不是位置设错）。
   处置：要在 `motion_plan.run` / `exec_dispatch.run` 断住，F5 选「🧩 后端工程 · 状态空间画布 loop」
   （跑 `tools/ss_canvas_loop.py`，且必须先停 start.py 让出 `/tmp/zmax_start.lock`）；那条是 shadow，
   `real_send=False` 不动真机 —— 要它驱动真机是另一件事（执行口 src 从 `traj215` 切 `plan`），别混为一谈。
   处置：先报“这两个原因”，再给**这条链路上**的正确落点（见 `references/breakpoint-sites-cheatsheet.md`），不要改配置
   硬试；要断服务进程的语句，也只能给它加旗标自停锚或把该服务单独跑在 debugpy 下（重启服务需用户点头）。
6. **节点 import 的是软链 ⇒ 红点绑在真文件上也不命中**。迁移后老路径留相对软链（`nodes/impl/plan_impl.py ->
   state_space/motion_plan.py`）而节点仍写 `from .plan_impl import run`：此时**代码对象的 `co_filename` 是软链路径**
   （`.../nodes/impl/plan_impl.py`），你在 `state_space/motion_plan.py` 里下的断点路径不匹配 ⇒ 永远"没进入"，
   而文件内容、行号、语法全对（最容易连改几轮都白改）。
   ```bash
   # 判据一: py-spy 栈里出现的是软链路径, 不是你以为的文件
   sudo py-spy dump --pid <pid> | grep -E 'plan_impl\.py|motion_plan\.py'
   # 判据二: 直接问代码对象
   python -c "import <mod>.run as f; print(f.__code__.co_filename, f.__code__.co_firstlineno)"
   ```
   修法：薄壳节点改成**直连真文件**（`from lerobot.policies.left_right.state_space.motion_plan import run`），
   软链只留给老 import 做兼容。验收：`co_filename` 是 `state_space/…` 且引擎启动出现
   `[modload] … ← …/state_space/….py (断点可绑)`（项目里 `gs_*`/`atomic_skills` 那套 loader 就是按这个口径打印的）。
7. **断点所在行是"成功路径"的尾巴, 而这拍走了提前 return**。`run()` 形如
   `if not goal: print("无目标…"); return out` … `out["status"]=…; return out` —— 目标为空时
   函数在中间就返回，末尾那几行**永远不执行**（不是断点坏）。判据：日志里每拍都是同一句
   `无目标(只报可用性)`，且 py-spy 采样里从未出现比该行更大的行号。
   处置：先断**入口行**（`def run` 那一行，每拍必过）+ 那个 `if not X:` 分支行看输入为什么空；
   要看末尾就先把前置条件（目标/证据）补齐，别在原地反复下红点。
   连带自查（5 分钟能省半天）：
   ```bash
   grep -c '^def run' <文件>            # >1 = 手工粘贴出两份定义, Python 只认最后一份, 前一份红点永不命中
   python -c "import ast;ast.parse(open('<文件>').read())"   # 坏文件往往 ast 就报 SyntaxError
   ```

## 模型节点卡在 HuggingFace hub 校验（一拍几十秒 + 循环反复重启）

本地有缓存也会先联网查 etag，不通就 backoff 无限重试 ⇒ 整拍卡住 ⇒ 日志反复出现 `===== 循环启动 (pid=…)`
（在重启，不是正常运行）⇒ 下游动作头永不执行，而节点看起来「已经在核心链里跑了」。
判据（py-spy）：`_http_backoff_base` ← `get_processor_dict` ← `processing_auto.py` ← `smolvlm_with_expert.py:99`。
修法三件套：`HF_HUB_OFFLINE=1` + `TRANSFORMERS_OFFLINE=1` + **`huggingface_hub.constants.HF_HUB_OFFLINE=True`**
（末行必须有：运行期改 `os.environ` 不更新已 import 的常量表）。
连带两坑（ckpt 属主 root:600 被报成 FileNotFound；`config.json` 缺 `type` 报 ParsingError）与
共享日志怎么判「谁在 tick」，全在 `references/model-load-blockers.md`。

### 验证链会先撞你的断点（伪装成“主链卡死/死锁”）
`node_ss_feature`（`n_feature.py:91` → `shared_runtime.node_ss_feature`）原来**每拍**都
`new VerificationLayer()` + `v.engine()`，而 engine 内部跑完整 `StateSpaceSim` → `advance() → DispatchFSM.step()`。
后果：打在 `step()` / `advance()` 里的断点被这条**验证链**先停住，py-spy 栈长这样：
```
_do_wait_suspend → step (scheduler_fsm.py:251) → advance (cognition.py:403)
→ run (lerobot/engine/sim.py:569) → engine (verification_layer.py:168)
→ node_ss_feature (shared_runtime.py:4054) → compute (n_feature.py:91)
```
用户看到的是“卡住/主链没进”，实际是仿真链抢先命中。已加门闸：单线程档只首次汇总后复用 `_SS_STATE["verif"]`，
不再每拍跑仿真（`ZMAX_VERIFY_ONLINE=1` 可强制预热）。判据：栈里出现 `verification_layer.py` + `engine/sim.py`
就说明是它，不是主链。

## 「实际发出去的指令在哪一句」——四条链的文件:行
别答“在调制器里”，按语义给准确落点，并说明能不能打红点：

| 语义 | 位置 | 能否 VSCode 红点 |
|---|---|---|
| 轨迹点位真发控制器（现在跑的就是这条） | `tools/rokae/arm_step_traj.py:197` `x.MoveAbsJCommand(x.JointPosition([...]), speed, -1)` → `:64 r.moveAppend(...)` | ❌ 容器内；用旗标断点（见上节） |
| 派单（谁把点丢给 8797） | `real_traj_flow.py:250` `_post("/api/arm/step_traj", body)` | ✅ 锚点 `touch /tmp/zmax_stop_at_dispatch` |
| 每拍状态空间最终动作 | `cognition.py:587` `return u, f"阶段 {st}{tag}"` | ✅ |
| 每拍真发臂（绝对位姿/J6） | `exec/daemon.py:868` `ros2 service call /move_pose interfaces/srv/TargetPose ...` | ✅（另一进程，需单独 attach） |

关键认知：`robot_actuator_impl.py:9` 明写「只读真值/不造数/**不下发动作**」⇒ 状态空间的 `u` 只算不执行，
只写进 AR 链 `exec` 分区（`:104-108 ar_bridge.update`）。所以“u 算出来了”≠“臂收到了”。
夹爪：`tcp_ar_server.py:118 _grip_send()` → ssh 到 Orin 后 `ros2 service call <夹爪服务> …`，读 `/gripper_pos` 回证。
**服务名会变**（见过 `/gripper_driver`、`/gripper_srv`），代码里走 `ZMAX_GRIP_SRV` 覆盖口；重启驱动后先
`ros2 service list | grep ^/gripper` 探真名，别写死。

**夹爪真值读不到时按这五条判（别先怀疑 action/代码）**：
```
① ros2 topic info /gripper_pos 的 Publisher count: 0  ⇒ 驱动进程不在(订阅数可能是卡死的 echo 占着)
② echo 报 sequence size exceeds remaining buffer ⇒ 十有八九是【只 source 了 /opt/ros/humble，没 source 厂家工作区】
   自定义类型未注册。修法: source /opt/ros/humble/setup.bash; source <厂家>/install/setup.bash; export ROS_DOMAIN_ID=0
   ⚠️ 每条 ssh 都是独立 shell ⇒ 发指令和读真值两条命令都要各自 source；只给一条写的症状是
   “服务通了但 pos 永远 null”（pos_before/pos_after 全空）
③ service call 回 "rcl node's context is invalid" ⇒ 几乎总是服务名不对(服务不存在)或服务端没响应,
   客户端 30s timeout 被掐后的遗言 ⇒ 真因不是 rcl/环境坏
④ /dev/shm 里成百个 fastrtps_*(100+, 按天累积) = SHM 泄漏: 可清旧文件 + 杀卡住的 ros2 topic echo,
   但清完仍 0 publisher ⇒ 驱动本身掉了, 不要把“清了 SHM”当修复结论
⑤ 断代最快: zmax_data/rokae_sdk/grip_events.jsonl 最后一条 ok:true 的时刻 = 坏掉的起点
   (实测 12:40 成功 → 17:19 起连续 ok:false、pos_before/pos_after 全 null)
```
判读单位：`/gripper_pos` 可能是**千分比**（全开 1000.0）而 target 是 mm（全开 70）⇒ 回证判据
`abs(pos-70)<=3` 永远 False，"动了也报没动"。先归一化（`raw>200 ⇒ mm = raw/1000*行程`）再判。
修好后的验收（真动、两档都要）：`close ok=True 70→0mm` · `open ok=True 0→70mm`，且服务响应里
`curr_pos` 与 echo 读数同向变化；只有 `ok=True` + 两个方向的 pos 都被读到，才算夹爪通了。
汇报口径："轨迹照走，到夹爪那一点会失败但不卡流程" + 最后一次成功时刻 + 现在回证全空；
要恢复得重启 Orin 上那个驱动节点（整机 SO 进程），**屬生产栈 ⇒ 要用户点头**, 不擅自动。

## 输出语义: `u`/`a` 是**速度**, 位姿另有真源 (别把数组当 x y z 报)
用户看到断点里的 `array([-0.11578, 0.011491, -0.029385, 0])` 会问“这是实际位置吧”。不是：
- `u`/`a` = 4 维**指令**：`a[0:3]` 末端速度 **m/s**、`a[3]` 夹爪（0=本拍不动）；乘 `dt` 才是位移。
- 位姿真值 `zmax_data/rokae_sdk/tcp_out/latest.json`：`x/y/z`(m) · `rx/ry/rz`(rad) · `qx/qy/qz/qw` · `frame` · `src`。
  与机器人读数同格式的位姿 = **x/y/z mm + a/b/c deg**。
- 四元数 → `a/b/c` 的唯一口径 `tools/pt_pose.py:abc_deg()`（读不到返回 None，**绝不编数**）。
- 自证量纲：同刻读两次 `latest.json`，`Δp/dt` 得到的 m/s 才是与 `a` 可比的速度；`a` 与实测速度比方向/幅值 = 闭环判据。
- 状态空间最后的位姿输出 = `ssact` 的 `out1.pose`（`_SS_STATE["pose_out"]`）：直驱档 = 当前位置 + `u*dt`，回退档 = 215 点目标
  `frames[cursor].p/.q`；`u_cmd` 是 4 维、`u_cmd_dim=6` 时 `u_cmd` 为空、关节在 `traj_cmd_deg`（两种语义别混着显示）。
- 🔴 **L3 动作头(`ssdec`)的 `nominal` 是绝对位姿 mm, 不是速度**: 4 维 `[x,y,z,grip]`,
  训练集范围 x 211~818 / y -511~410 / z 114~998 / grip 0|70。把它塞进速度口径的 `_SS_STATE["u"]`
  就会得到「修正Δ = 绝对mm − m/s」这种无意义量(日志里 Δ 动辄 500+, 换算出来毫无物理意义)。
  正解: 单独挂 `_SS_STATE["l3_pose"]` + 时间戳, 由 `action_bus.from_action()` 写成 action.json 的 `l3` 块 ——
  x/y/z 用模型值; a/b/c 与四元数 **hold 真值并显式标注**(模型只出 4 维, 姿态不是它的输出);
  `grip_mm` 量化成 0/70 二值、另留 `grip_mm_raw` 存原始连续值做证据;
  加 `l3_fmt_ok` 判据(mm 量级 + grip∈[0,70] + age<2s), 执行仍走 `src`, 只是格式先对齐。
  这样用户能在 action.json 里看到与真机同构的模型输出, 又不动臂。

### L3 动作头链路：每一段的 file:line 与形态（用户会逐段追问「输出在哪」）
| 段 | 位置 | 形态 |
|---|---|---|
| ① flow-matching 采样末步 | `action_head.py:438` `actions = actions + dt * pred_velocity` | (1,10,4) 归一化 [-1,1]，10 点 chunk |
| ② head 出口 | `action_head.py:459` `return actions`（行号随 unnorm 代码下移，改前先 grep） | `unnorm_out=false` ⇒ 仍归一化；`true` ⇒ **已是 mm + grip 0/70 的 chunk** |
| ③ 队列出点 | `modeling_smolvla_lew.py:543-546`（`len(_queues[ACTION])==0` → `predict_action_chunk`）→ `popleft()` | 每 5 拍才算一次，一次出 1 点 (1,4) |
| ④ 反归一化（全链唯一一处） | `smolvla_lew_l3.py:372` `act = post(pred)`，被 `_head_unnorm` 分支包住 | 二选一：head 已做则跳过，否则这里出 (1,4) mm + grip 0~70；`post is None` 时整段跳过、动作全错 |
| ⑤ **L3 最终输出** | `flow_matching_impl.py:147` `nominal = [round(float(x),6) for x in act[:4]]` | `[x,y,z,grip]` 绝对 mm |
| ⑥ 落盘 | `zmax_data/ss_live/l3_latest.json` 的 `out1.nominal_L3`（+`nominal_src`/`degraded`/`base_L2`/`delta`） | 每拍覆盖 |

- 断 ① 每 5 拍才停一次（队列缓存 4 拍直接 popleft）；要**每拍**看就断 ⑤ —— 147 行只要 `act is not None` 就必过。
- 用户问「这是不是 L3 最后的输出」按这张表答，别笼统说「在 action head 里」：①②是 chunk 不是最终值，④才是唯一把归一化换回毫米的地方（`post is None` 时整段跳过、动作全错）。
- 想看输出**不必下断点**，直接看落盘（可粘贴）：
  `watch -n1 'python3 -c "import json;d=json.load(open(\"/home/ubuntu/zmax/zmax_data/ss_live/l3_latest.json\"));print(d[\"out1\"][\"nominal_L3\"], d[\"out1\"][\"nominal_src\"])"'`
- `l3_latest.json` 的 mtime 停在旧拍、而 `action.json` 照涨 ⇒ 是调试会话停在断点上没走完那一拍，**不是接口坏**；`action.json` 的 `l3` 块为空同理（`_SS_STATE` 只在同进程内共享，且要 ssdec 那一拍真算完）。
- 用户报「flow_matching_impl.py:14 在哪」这类错行号时，直接把**该行内容**贴回去（:14 是文件头说明注释，不是代码），别只说「你写错了」。

### head 出口为什么是 [-1,1] 而不是 mm（会被反复问）
- `action_head.py` 里对 `stats/min/max/unnorm` 的引用数 = **0**：它只从 `config.action_dim` 知道维度，不知道量纲；它学的是已经归一化过的训练标签空间。
- stats 属于数据集/ckpt 层：归一化方式在 `configuration_smolvla_lew.py:44-50`（ACTION=**MIN_MAX**，不是 mean/std），具体 min/max 在数据集 `meta/stats.json`，由 `make_pre_post_processors` 造出的 post 持有。
- MIN_MAX 是**双向 [-1,1]**：反解 `(t+1)/2*(max-min)+min`，正解 `2*(t-min)/(max-min)-1`。按 mean/std 反推会全错。
- 默认不塞进 head 的理由：这份 head 与 `vla_jepa`/`groot` 共用同构逻辑，硬编码一套统计量等于把三条 policy 绑死。
- 🔴 **但用户要求「就在 head 里输出、不要 node 补」时，按开关方案落（已实测 PASS，训练零影响）**：
  config 加 `unnorm_out/action_min/action_max/grip_binary_thresh` → head 在 `return actions` 前做 MIN_MAX 逆变换 + `clamp` 到工作空间 + 夹爪二值化 → 下游 infer **必须跳过 `post()`**，否则双重反归一化。
  完整四处改动、注入工具 `tools/inject_unnorm_stats.py`、验证口径与雷区见 `references/l3-head-unnorm-out.md`。
- 断在 head 出口想看毫米（未启用 unnorm_out 时），用 Watch 表达式（不改代码）：
  `((actions+1)/2*(torch.tensor([<max4>],device=actions.device)-torch.tensor([<min4>],device=actions.device))+torch.tensor([<min4>],device=actions.device)).round()`
- 实测范围（`zmax_live_215ep1_128`）：min `[211.19,-511.46,114.90,0]` · max `[817.84,410.84,998.60,70]`。

### L3 的绝对 mm 目标不能直接当执行 action
- 执行侧契约 `action_bus.from_ss(u, dt, pose_now)`：`位置 = 真值 + u[:3]*dt`、`u` 是 **m/s**、`u[3]>=0.5 判合`、`姿态 a/b/c 沿用真值`（所以 L3 不出姿态正好对得上）。
- 把绝对目标直接当指令：实测 190.5mm / 0.1s = **1905 mm/s**，超「1~1000 mm/s」限幅 ⇒ 被 `sslimit` 拒。这不是代码 bug，是形态不对；报「接口通了但不能执行」时要带这个换算。
- 三条接法：① 转速度 `u=(l3_xyz-真值)/dt/1000` + `u[3]=grip_mm/70`，走已有直驱闸（`ZMAX_DD_MODE=armed` + 连续 30 拍达标 + 逐轴 corr<0.5 veto）；② 把 10 点 chunk 展开成 `abs_mm` 段表走 `l2_daemon`（与 215 回放同一条执行路）；③ 影子（只写 `action.json` 的 `l3` 块，完全不动臂）。
- 共同前置：模型误差要降到 10mm 量级，否则差分速度永远超限被拒，接上也是空转 —— 先说这条，别让用户以为改几行就能驱动。
⚠️ 路径陷阱：仓库里有个**诱饵目录 `src/zmax_data/`**。任何新模块“向上找仓库根”来落盘时，
只判 `zmax_data/` 会命中它 ⇒ 写进 `src/zmax_data/ss_live/` 却没人读（且被 try/except 吞掉、静默失败）。
判据必须**同时**要求 `zmax_data/` 和 `src/lerobot/` 都在，或直接用 `ZMAX_ROOT` 环境变量。

### 工程最终输出 = `action` 总线（用户会盯着这个变量）

输出只有一处：`zmax_data/ss_live/action.json`（每拍原子写 + `os.replace`），并同时进节点 `out1.action`。

```
字段  src(traj215|ss) · x/y/z(mm) · a/b/c(deg) · qx/qy/qz/qw · j1..j6(deg) · grip_mm
      grip_act(open|close|hold) · grip_state(开|合) · grip_src · grip_meas_mm · grip_meas_age_s · i · why · ts
生成  ssact = robot_actuator_impl.py（action_bus.decide → publish）；数值源头仍是 cognition.decide() 的 u
分支  src=traj215 ⇒ 后端照旧回放 215 点；src=ss 且执行开关未开 ⇒ 显式回退并在 why/last_msg 写原因
```

- **断点选行**: 想看「这一拍输出什么」就打 `execution.py` 的 `self._print_action(action, chk)`(打印在它下一行才出)
  或 `return action`; 节点层 `robot_actuator_impl` 里生成 `_act` 处/`out1` return 仍可看落盘那份。
  ⚠️ 旧说法「execute() 里只有 4/6 维数值、位姿不在那儿」已作废: `execute()` 现在返回 `Action(dict)`,
  `pose{x,y,z,a,b,c,qx..qw}` / `joints_deg` / `grip_*` / `src` 全在里面, 而且**换口径已前移到执行器**
  (`_effective`, `ZMAX_EXEC_EFFECTIVE=0` 可关) ⇒ 断点里这份就是真正下发的那份, 不会再与真机差几十毫米。
- **红点停的是「该行之前」**: 停在 `self._print_action(...)` 那一行时打印还没出(用户会说「加了 print 也没看到」);
  停在 modulator 层(`skills/atomic_skills.py::clamp`、`cognition.skill_step`)时执行器这一拍根本没跑,
  execute 里那几个红点一个都不命中。两者都不是 bug —— 先用 `sudo $(which py-spy) dump --pid <pid>` 看栈
  停在哪一层, 再让他把红点挪到 `return action`(或直接连续跑)。
- **变量就叫 `action`**：一处叫 `a`、字段叫 `action`、文件叫 `action.json` ⇒ 每次都要重新解释。改名当拍只改名不改行为，
  并重跑四个分支（正常/NaN/跳变/回退关）对账数值。
- 夹爪在 `ss` 档不由 `u` 决定时写 `grip_act="hold"` + 实测值；`grip_meas_mm=null` + 大的 `grip_meas_age_s`
  就是“夹爪没回证”的直接信号（先查驱动，别怀疑 action 代码）。
- 🔴 **单拍步长只能有一个数**：规划切段上限、`align.max_step_mm`、执行器守卫必须同源（实测踩过
  规划按 50mm 切段、`align`/执行器按 25mm 拦 ⇒ 每条 plan action 都 `step_ok=false` 被拒收，
  现象是"规划明明出了目标、机器人没按它走"，而两边各自都"没问题"）。改一处必须三处一起改。
- 🔴 **`align` 必须和 `delta_mm` 用同一张真值重算**：`from_plan` 用的是上游那张 0.1~0.2s 前的快照，
  而 `_enrich` 落盘时又重读一次真值 —— 同一份 action 里会同时出现 `step_mm=33.2` 与 `delta_mm` 模长 5.7mm，
  用户拿它对机器人屏幕就会问"怎么差 30 多毫米"。修法：`_enrich` 里拿到新真值后，用它把
  `pose_truth / delta_mm / step_mm / step_ok / truth_age_s` 一并重算，保证恒等式
  `step_mm == |action − pose_truth| == |delta_mm|`。

### 从“只算不发”到“速度直驱”的落地口径 (三档开关 + 回退 215 点)
用户要求“先确保 215 点稳定，u 发错就还是走 215 点”时，按这个顺序落，别直接改执行路径：

1. **`ZMAX_DD_MODE = off | shadow | armed`**（默认 off ⇒ 与改造前逐位一致）。
   `shadow` 只把 `u` 与**实测运动**（`latest.json` 相邻两帧差分）比对并写 `zmax_data/ss_live/dd_guard.json`，
   **不改 u、不接管**；`armed` 需连续 `N=30` 拍达标才 `allow=True`，任一异常立刻清零。
   判据（缺一即 deny）：finite · 幅值 ≤0.35 m/s · 与实测速度夹角 ≤25° · 指令/实测速度比 ∈[0.2,5]；
   臂静止（<5mm/s）不判方向。阈值走 env（`ZMAX_DD_VMAX/ANGLE/RMIN/RMAX/OK_TICKS`）。
2. **护栏做成纯增量模块**（`direct_drive_guard.py`）并在 `decide()` 出口调用，整段 try/except ——
   护栏自己不许把主链搞挂；`off` 档连文件都不写。
3. **回退仲裁在 `RobotExecutor.execute(u, allow_traj_fallback=…)`**：“算错” = NaN/Inf · 通道超限 · 变化率超。
   算错且开关开 ⇒ 直接输出 **215 点当前点关节真值**（6 维 deg：`traj_step_state.json` 的 `cursor` +
   `real_traj_joints.json` 的 `frames[i].j`），标 `fallback="traj215:第 N/215 点"`；取不到就退成“归零 + 轨迹照常”。
   ⚠️ 6 维输出**绝不写 `u_prev`**（那是速度账，写关节角会让下游把 deg 当 m/s），改写 `traj_cmd_deg` 并把 `u_prev` 置零；
   `u_cmd` 必须带 `u_cmd_dim`，否则页面/台账把关节角当指令显示。
4. **真发通道现状**：`daemon /move_pose` 是**位姿不是速度**，`/target_relative_joint` 动作后会掉电 ⇒
   `armed` 档目前只能翻标志，**要真直驱得先另加速度接口** —— 别把“allow=True”报成“已下发”。
5. 验收（全离线、零运动）：正常 4 维原样 · NaN ⇒ 6 维 215 点 · 跳变（`over_rate`）⇒ 也回 215 点 · 开关关 ⇒ 4 维零。
   四个分支都要打印对照，只跑通一路就宣布完成 = 假交付。

## 86 节点单步：callstack 必须看得到 86 层

（可照抄的实现：`references/ss86-callstack-and-breakpoints.md` —— 钩子链生成器、断点库写入、进化循环骨架。）

平铺 `for i, node in enumerate(seq)` 在 VSCode 里只有一层栈 —— 用户会直接质问「callstack 怎么看不到节点调用关系」。
改成**嵌套钩子链**：第 i 个节点的钩子调用完第 i+1 个之后才返回。

- `exec` 逆向生成 86 个具名函数 `node_01_<节点名>` … `node_86_<节点名>`，函数体是 `_step(i)` + `return node_{i+1}_…(i+1)`；最后一层直接 return
- 验收：末节点处数帧（`sys._getframe` 往上走），实测 **91 层**（86 钩子 + main/入口）；日志打 `🧱 调用栈深度: N 层`
- 每轮 `chain(1)` 的 86 层全部返回，才进入下一轮；`--loop N` 就是这个语义
- 生成器与验收代码：`references/ss86-callstack-and-breakpoints.md`

🔴 **函数名必须是合法标识符**：节点名里有 `⑥`、`（`、`·`、`Z-MAX`。`str.isalnum()` 对 `⑥` 返回 True 但它不能做标识符，`-` 也不行 ⇒ `SyntaxError: invalid character '⑥'` / `expected '('`。过滤只留 ASCII 字母数字 + `_` + CJK 汉字（`\u4e00`–`\u9fff`），其余换 `_`，再用索引前缀保证唯一。

## 调试器 + torch = abort（按真实调用路径补闸）

`Fatal Python error: Aborted`、栈全在 pydevd，用户侧表现是「卡在 32/36 节点」「debug 退出了」。**不是节点逻辑坏**，是 pydevd 跟 torch C 扩展一起挂。
判定点要沿**实际调用路径**逐个补，漏一个就还炸：

- `policies/intact/service.py::ensure_ready`（先加载权重，最先炸）
- `policies/intact/service.py::run_once`（闸必须插在**函数体第一行**；插到别的函数里等于没插——这是“修了还崩”的典型原因）
- `nodes/impl/intact.py::node_intact`

用 env 判定（`ZMAX_DEBUG_SESSION=1` + `ZMAX_INTACT_UNDER_DBG=skip`），**不要**只靠 `sys.gettrace()`——VSCode 下它常为 None，判断不中就等于没防护。叠加 `PYDEVD_USE_FRAME_EVAL=NO`、`PYDEVD_USE_CYTHON=NO`、`OMP/MKL_NUM_THREADS=1`、`KMP_DUPLICATE_LIB_OK=TRUE`、`subProcess:false`、`justMyCode:true`。
另一个非崩溃的“卡死”：`sw_intact` 轮询 `model_calls` 干等 300s ⇒ `ZMAX_SW_WAIT_S` 限上限（8s）。

## 断点进面板，不注入代码

用户要「在 BREAKPOINTS 面板看到、自己勾选」。两条路只有一条能用：

- ❌ 往上百个函数里插 `debugpy.breakpoint()`：面板看不到、无法逐条启停，还叠加 abort
- ✅ 直接写 `workspaceStorage/<hash>/state.vscdb` 的 `debug.breakpoint`（JSON 数组；`line` 0-based；`uri{$mid,path,scheme:"file"}`）

- 节点实现的 `file/line` 取 `lerobot.engineering.registry.NODE_LOGIC`（`{match, fn, doc, module, file, line}`）；**`middleware/nodes/impl/shared_runtime.py` 里的同名 dict 是空的**，导错模块就是 0 命中
- 86 条全写、**只启用最后一条**，其余留给用户勾 —— 这是他要的默认态
- 写前备份库，写后 `Developer: Reload Window` 才会重读
- 外部位置节点（记忆流形/相空间/十维梯度流）实现在 `tools/`，映射不上是正常的，要如实说明

## 模型节点“真跑”的判据（他会逐个追问）

- **默认口径写进入口**：`os.environ.setdefault` 钉住 `INTACT_TASK`、`INTACT_POLICY`（cube 权重）、`SS_L3_CK`；否则命令行跑会回落默认 `pusht` 权重名 → `Cannot resolve 'recovery_delta_full_pusht_s3072'`，节点看着“跑过了”其实没加载
- 只打一行说明就 `return True` 的节点是空壳：必须改成真调模型（`smolvla_lew_l3.build_obs39()` + `infer()`）并打印 `trained / action_dim / 动作向量 / 耗时` 才算数
- **首调只起后台加载**：VLM 编码器第一次返回「后台加载 ~15s」，第二轮才出 `z∈R960`（~862 token）；验证要同一进程调两次（中间隔 20s+），别在第一轮判失败
- 日志取宽高用 PIL 的 `.size` —— 传进来的 `img` 可能是路径字符串，`img.shape` 会 `'str' object has no attribute 'shape'`

## 证据必须出现在**他的屏幕**上
文件日志、`ss_live/*.json`、py-spy 栈都**不算证据**——他只看 VSCode。原话：“你的证据没有用，我看着 vscode，没有变化”。
所以要么让进程**打印到他终端**（派单处已加 `print("📤 派单 n=… start=…")`），要么让**调试器真的停住**
（`debugpy.breakpoint()` / `pdb.set_trace()` 锚点）。文件类证据只能内部自用。
另：旗标文件断点不在他的调试进程里 ⇒ **VSCode 不会显示暂停**，必须提前说“停的是机器人不是代码”，
否则他会当成程序卡死；反过来，新建旗标会立刻停臂，**动手前要先告知**。

🔴 **`import ss_canvas_loop` 会把 stdout 重定向到 `/tmp/ss_canvas_loop.log`**（loop_quiet 降噪）。
所以写一次性诊断脚本、`print` 打一半发现"CMD 无输出/像没执行"时，先 `grep -a <你的标记> /tmp/ss_canvas_loop.log`；
或者 import 之后立刻 `sys.stdout = sys.__stdout__` 再打印。判据：脚本 `exit 0` 但终端一个字都没有。

## 断点 ≠ 急停：已下发的段照跑
下发是**派单制**：`real_traj_flow` 每 3s `POST /api/arm/step_traj {n,start,speed}`，
8797 起一个 docker 容器跑 `/repo/arm_step_traj.py`，**独立进程逐点 MoveAbsJ 跑完整段**。

- 调试进程冻结 ⇒ 只是不再派新单；**在跑的那段继续走**，最多再走 `n` 个点。
- `arm_step_traj.py` 逐点**不复查授权**（文件头注释：由调用方先校验）⇒ **撤销授权也停不了在跑段**。
- 要立刻停：`sudo docker kill <CID>`（`docker ps` 里 image=`ros:humble-ros-base` 且不是 moveit/tap/arm-agent/tcp_sampler 的那个容器；普通 `kill` 无效）。
  停臂证据 = `latest.json` 两拍（相隔 ~1.5s）`x/y/z` 差 ≤0.1mm，顺手把 `traj_step_state` 的僵尸 pid 清账。
  要“断点即停”用 `ZMAX_TRAJ_CHUNK=1`（每段 1 点，最多多走 1 点）。
  ⚠️ `CHUNK` 的**优先级**：`start.py::_debug_defaults()` 是 `setdefault` ⇒ `launch.json` / `ZMAX.code-workspace` 里
  显式写的 `ZMAX_TRAJ_CHUNK=10` 会赢，你以为改了 1 实际仍是 10。改完必须回读 `/proc/<pid>/environ`，
  并在 8797 `/api/arm/step_traj/status` 里看 `n`：`n=1` 才算生效（`n=10` = 源配置没改到）。
  GUI 模板 `simulink_module._vscode_launch_cfg` 里已改成 `CHUNK=1 / SPEED=40`，但它只在下一次重写时生效。
- 停完用位姿真值验证静止：`zmax_data/rokae_sdk/tcp_out/latest.json` 的 `x/y/z` 两拍一致；8797 的 `running` 会滞后（陈旧标志）。

### 杀容器：别用 `pgrep -f` 配 kill，会杀掉自己的 shell
`pgrep -f 'docker run --rm --network host'` 会匹配到**当前 bash -c 的命令行本身** ⇒ `kill` 自己，命令无输出、看着像“没执行”。
用脚本遍历 `/proc/<pid>/cmdline`：跳过自身与祖先 pid、跳过 `/usr/bin/bash` 开头和含 `hermes-snap` 的，只认 `arm_step_traj.py`
（或 cmdline 同时含 `docker run` 与 `ZMAX_ROBOT_IP`）。

### 执行器跑在 docker 容器里 ⇒ VSCode 红点绑不上，用「旗标文件断点」
`tools/rokae/arm_step_traj.py` 由 `rokae_sdk_run.sh` 起的容器执行（`-v $SDK_DIR:/sdk`（rw）· `-v tools/rokae:/repo:ro`），
不接调试器 ⇒ 在它里面打 VSCode 红点、插 `debugpy.breakpoint()` 都没用。要停臂只能做成“旗标文件断点”：

- **位置**：旗标必须放**容器内可写、主机可见**的路径 —— 只有 `/sdk`（= 主机 `zmax_data/rokae_sdk/`）满足；`/repo` 是只读。
- **落点**：停在 `r.moveReset({})` / `MoveAbsJCommand` **之前**（这点指令还没发出 ⇒ 臂是真静止，不是“跑完这段才停”）；
  循环复检 2s、上限 3600s。
- **验收三条**：`traj_step_out.log` 出现 `{"stop_at_cmd": true, "i":…, "target_deg":…, "cur_deg":…, "max_jump_deg":…}`；
  位姿两拍完全一致；8797 `running=True` 但 `done` 不涨（段在等这一点）。
- **释放**：`rm zmax_data/rokae_sdk/stop_at_cmd`；要再停就重新 `touch`。每段都是**新容器**，所以改这个脚本后
  **下一段就生效**，不用重启任何服务/会话。
- **原则**：能停臂的“断点”必须落在**执行进程**内；下发方（调试进程）的断点只停派单。用户要“停在发指令那一刻”时，
  给的就是这个，不要拿 VSCode 红点忽悠。

### 僵尸 pid ⇒ 8797 永远判 busy（连 reset 都拒绝）
`docker run` 被杀后变 `Zs <defunct>`（父进程就是 8797，从不回收），而 busy 判据是 `os.kill(pid, 0)` ——
**僵尸对 signal 0 仍然“活着”**，于是每一段都回 `{"ok": false, "stage": "busy", "err": "上一轮真机逐点还在跑…"}`。
- 根治：判活时额外读 `/proc/<pid>/stat`，`rsplit(")",1)[1].split()[0] == "Z"` 按死处理（改完要重启 8797 才生效）。
- 不等重启的应急：把 `zmax_data/rokae_sdk/traj_step_state.json` 的 `running` 置 false、`pid` 置 0，再 `POST {"reset": true}` 归零游标（该文件每请求重读）。

## 游标死循环（实测 bug）
`real_traj_flow` 原逻辑对服务端游标只做 `max()`：一旦 flow 游标超前（如 99 vs 8797 的 69），
每轮发 `start=99` ⇒ 8797 判 `jump` ⇒ flow 发 `align` ⇒ 服务端仍 69 ⇒ **每 3s 空转，臂一步不动**。
修法：服务端游标回退时 flow 跟着退并清 `_post_cursor`；`align` 返回里用 `cursor` 同步。
现象特征：`traj_flow.json` 的 `last_msg` 停在“对齐到真机最近点: 游标已对齐到第 N 点”，而 8797 `done=0`。

## 单实例锁与 VSCode
- **“它到底停没停在断点”不用猜**: `ps -o pcpu,etime,stat -p <pid>` + `grep ^State /proc/<pid>/status` ——
  在跑是 `RNl+` + CPU 几十~几百 %；已挂起是 `S`/`SNl+` 且 CPU 快速跌下来。坐实一步：
  `sudo py-spy dump --pid <pid>`，栈里出现 `_do_wait_suspend (pydevd.py)` + 你自己的文件:行
  （例 `execute (execution.py:335) ← run (robot_actuator_impl.py:101) ← ss_canvas_loop.py:291`）就是“已命中”。
  此时臂不动、`action.json` 不涨都是对的，不要当故障报。
- **常驻 canvas 服务会让位，也会被一起停掉**: `zmax-ss-canvas-loop.service`(`Restart=always`) 看到入口起来会打
  `↩ 工程入口 start.py 已接管 (pid=…) ⇒ 本从属引擎让位退出, 不并行 tick` —— 看到这行就别去 kill 它，也不存在“两个引擎抢派单”。
  但它被 stop 之后**不会自己起**(`Restart=always` 只管崩溃)：调试会话结束后 `is-active` 仍可能是 `inactive` ⇒
  画布/AR 页没数据。恢复 = `sudo systemctl start zmax-ss-canvas-loop`（日志出现 `[plan 节点] 无目标 … 真机零指令` 才算安全）。
  该服务也会把持 `/tmp/zmax_start.lock`，但文件内容是**空**(0 字节)：这种“非工程进程持锁”由
  `start.py::_acquire_single_instance()` 接管（会打印 `🧹 锁被非工程进程占用 … 接管`），不要当陈旧锁手删。
- 锁只应由 `start.py` 持；GUI 看门狗拉起的从属引擎只探测并 0.5s 让位。
- 已有入口持锁时再 F5 会 `SystemExit: 2`（`start.py` 主动退出），不是代码错。
- **但锁经常不是 start.py 持的**：GUI/看门狗/上一次重启会留下**父进程=init 的孤儿 `ss_canvas_loop.py`**，
  它顺手占着 `/tmp/zmax_start.lock` ⇒ 用户 F5 立刻 `SystemExit 2`，看着像“启动失败”。判据：
  ```bash
  sudo fuser -v /tmp/zmax_start.lock        # 拿 pid
  tr '\0' ' ' < /proc/<pid>/cmdline          # 不含 engineering/start.py ⇒ 不是入口, 是占锁的旁路进程
  awk '{print $4}' /proc/<pid>/stat          # 父=1 ⇒ 孤儿(没人回收/没人让它让位)
  ```
  处置：`bash tools/kill_stale_canvas.sh`（只杀父=1 的 canvas，再删无主的锁文件），然后复验锁空闲。
  代码侧已加兜底：`start.py::_acquire_single_instance()` 拿到锁失败时读持有者 cmdline，
  **不含 `engineering/start.py` 就按陈旧锁处理（unlink 后重抢一次）**，只有真入口在跑才拒绝。
  若孤儿反复重生，先查是谁在拉它（GUI/看门狗/会话重启），别每秒被杀一次互相追打。
- `launch.json` 会被 GUI 模板重写 —— **每次 `studio.py` 启动都会重写一次**，不只是点「打开 VSCode」时：
  实测 16:19 重启 GUI 就把手加的 `ZMAX_AOI_OFF` / `ZMAX_SKIP_IDS` / `ZMAX_TRAJ_CHUNK=1` 全冲掉，
  16:21 的 F5 进程只剩 `ZMAX_SINGLE_THREAD=1` + `CHUNK=10` ⇒ 卡在 `ss_aoi._aoi_once` 打本机 10082/10083
  （环回放行，socket 护栏管不到）⇒ decide 不 tick、断点不进。
  ⇒ **别把手调 env 当正解**：调试档默认值写在 `start.py::_debug_defaults()`（`setdefault`，配置显式给了以配置为准；
  `main()` 第一步调用，早于 `import ss_canvas_loop`），并同步 GUI 模板 `simulink_module._vscode_launch_cfg`。
  验收：只给 `ZMAX_SINGLE_THREAD=1` 启动，控制台第一屏必须出现 `🧪 调试档自带默认 env: …` 和 `🔌 调试档离线护栏已开`。
  改配置文件后仍要 `Developer: Reload Window`，并用 `/proc/<pid>/environ` 核对，别信文件内容。
- 本机 HTTP（`127.0.0.1:10082/10083` 的 AOI）不受离线护栏约束 ⇒ 关它只能靠 `ZMAX_AOI_OFF=1`
  或 `ss_aoi._ensure_worker()` 里「单线程档自动关」（已加：单线程且无 `ZMAX_AOI_ONLINE=1` 就直接不巡检）。
- 无调试器想跑起来：`tools/run_backend_start.sh`（debugpy 监听 5678，可 attach）。
- **8797 自身重启**（改过 `tcp_ar_server.py` 后必须，否则判活/夹爪等补丁不生效）：`bash tools/restart_8797.sh`
  —— 按端口找 pid → TERM 再 KILL → `setsid nohup` 重拉 → 验 `HTTP 200` + `/api/arm/step_traj/status`。
  重启前先看 `zmax_data/rokae_sdk/traj_step_state.json` 的 `running/pid`：有在途段就别重启（会丢内存态、游标错乱）。

## 起跑前/回位后体检（他每次问“可以运行么 / 检查一下”都跑这一套）

八个读数一起给，缺一项就会被追问；每行都要带**帧龄或时间**：

```
A 位姿     latest.json 帧龄 · x/y/z · 关节 · 最近 215 点第 N 点 · 与第 0 点的位置差/关节 max 差
          （与第 0 点关节差 ≤~2° 才不会被跳变闸拒；否则要 reset 或先回位）
B 授权     tools/ctl_auth.py::info() 的 armed/mode/epoch（debug 档 until=0 是合法，不要求 until>now）
C 轨迹     traj_step_state 的 cursor/start/n/running/pid —— running=True 但 pid 是 Z ⇒ 僵尸，按死清账并 cursor=0
D 进程     pgrep -af engineering/start.py（会话真停了吗）· debugpy 数
E 锁       /tmp/zmax_start.lock 有无、几字节、里面 pid 是死是活（空文件 + canvas 服务持锁 = 正常，start.py 会接管）
F 服务     systemctl is-active zmax-ss-canvas-loop · curl 8797 /ar 的 http_code
G 容器     docker ps 里只能有常驻四个；出现 humble 执行容器 = 还有段在跑
H CHUNK    .vscode/launch.json 的 ZMAX_TRAJ_CHUNK（要 “1”），与代码兼容（start.py: `or 1`）
```

收尾动作（按需、不破坏）：僵尸 pid 清账 + `cursor=0`; 删死 pid 的锁; 若 canvas 服务 inactive 则 start。
报完给一句结论：「可以 F5」或「先做哪一项」，不要列选项。

## 沟通口径：先答“谁在控制”，再给选项
> GUI 自己卡（点节点一顿一顿 / 翻页卡）与断点无关：那是 UI 线程里的同步子进程（`pgrep`/`du` 在点击路径上同步等），
> 判据与修法在 **skill `zmax-console`** 的「GUI 慢/卡顿」参考篇里；别拿 load/CPU 数字回他。
用户问“我停了怎么还动 / 到底是不是我在控制”时，按**三段边界 + 当下铁证**答，不铺架构史：
1. 授权（用户）：`ctl_auth.check()` 在**每段下发前**复查，撤销只能停下一段，停不了在跑段。
2. 下发方（调试进程）：断点冻结的只是它。
3. 执行方（8797 起的独立容器）：已派出去的单在走完之前不受任何一方影响。
紧跟一组实测：容器是否还在、位姿两拍是否一致、8797 `cursor/done`、`_do_wait_suspend` 所在的文件:行。
最后只给 A/B 两个可执行选项（缩 chunk / 加 stop 接口 + 逐点复查授权），让用户一句话选，别继续解释。

## 改 env 的纪律：一轮改齐，别一轮一个 F5
任何 `launch.json` / `ZMAX.code-workspace` 的 env 改动**都要 Reload + F5 才进进程**；
改完用 `/proc/<pid>/environ` 核对而不是信配置文件。用户每按一次 F5 都是成本，
“改一处、让他再按一次”连做两轮就会直接炸（“都这么多遍了”）。所以每轮收工前问一句：
**这一改能不能让同类阻塞不再可能？** 能才叫改完，否则下一拍又从另一个节点卡住。
优先顺序：代码级兜底（socket 离线护栏 / 标签闸）> 跳过表 `ZMAX_SKIP_IDS` > 单节点补丁。
催“快点/又不动/能不能修好”时，回复只要三块：一行现状数字（进程年龄 / 卡在哪一行 / 臂两拍位姿）、
一个要用户按的键、改完哪一处；不铺排查过程、不列备选方案。

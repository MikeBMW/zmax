# 在 aibox (M1000, 10.163.149.90) 上跑 /space/tray/scene_marvin_900_state

## 口径
- aibox 独立运行同一份 Z-MAX 工程, 不借用 4060 的 8888。用户说“你 aibox 启动的服务”= 服务必须在 aibox 本机。
- 用户入口默认就是 **8888**。aibox 出厂 8888 被 MT 的 `mcu_tool_server.service` (root, HTTP/0.9) 占用；用户要求 Z-MAX 在 8888 时，用 sudo `systemctl disable --now mcu_tool_server.service` 释放端口，再让 scene 服务监听 8888（AR/URDF 仍 8797）。不要把 8899 当长期交付端口——用户会问「怎么是 8899 通道？应该是 8888」。仅当用户明确同意换端口才退回 8899；停用的 vendor 服务在回复里说明可恢复。
- 解释器必须是 `/usr/local/miniforge3/envs/vllm/bin/python` (系统 python3 无 numpy/PIL/torch); 启动前 `. /etc/profile.d/musa-sdk.sh`, 否则 import torchvision 报 `Failed to load the backend extension: torch_musa`。
- 工程在 `~/zmax`; 从 4060 同步代码 + 最小数据即可跑仿真场景 (无真机、无 8888 其他服务)。

## 必备文件 (缺一个就对应症状)
相对 `~/zmax`:
- `tools/tcp_ar_server.py` → 8797
- `tools/space_server.py`, `tools/space_tray_scene_page.py` → 8899 页面
- `data/skills/l2_atomic/` (含 `place_cells.json`, 1.7M) — 缺它 8797 `/api/place_cells` 500
- `data/database/zmax/sources/config/` (含 `moveit_xms5/urdf/xms5_r800_w4g3b4c.urdf`, 18M) — 缺它 `/api/urdf` 500
- `data/scene/cam_calib.json`
- `zmax_data/urdf/pro_m6s_809/meshes_lod/*.STL` (20 个, 800K) — 缺它 `/space/tray/scene_marvin/mesh/*.STL` 404, **页面主视口没有 7 轴手臂**
- `zmax_data/space_tray_scene_home.json` (166B, 左右臂 home 关节角) — 缺它页面退到兜底 `HOME_Q_DEG`，左臂 IK 自碰撞规划失败（`L 臂轨迹不可行 … clr -30.8`），表现是「左手不动、没有安全通道」；补齐后要刷新页面才重新读取
- 若场景行为与 4060 不一致，逐文件 md5 对照 `tools/{space_tray_scene_page,space_tray_action_plan,space_scene_runtime,space_tray_scene_task,space_manifold_service,space_server}.py`，有差异就同步（`space_manifold_service.py` 可能落后，缺固定中心线等新逻辑）
- `models/yolo_tray_mod3d_pose.pt` (5.4M) + vllm env 里 `ultralytics` — 缺它 `/space/tray/scene/yolo_vision` 500, 「融合 7 盘」启动即 `vision failed` 没动作
  - 安装: `pip install --no-deps ultralytics` (wheel 已有缓存, 秒装); 全量 `pip install ultralytics` 在 aibox 网络下会拉很久/卡住; 依赖 cv2/PIL/yaml/scipy/pandas/psutil/requests 已在 vllm env。

## 迁移完备性 (整系统, 不只是能打开场景页)
正式发放版本的发布归档只含增量代码 + 少量数据, **不是独立可部署的全量快照**。只拿归档再按报错补洞会漏掉整个状态空间工程数据库与画布源, 现象是页面 200 但功能静默缺失(`/space/state-space`, `/space/structure/tray`)。整机迁移必须一次带上并回读:
- `data/database/zmax/zmax_engineering.db`(整库, ~10M, 31 表) + `config_meta.json` + `function_notes.json` + `zmax_space.proj` + `sources/{canvas,config}` + `feature.dbc`
- `data/scene/ data/calib/ data/memory/ data/governance/ data/skills/`
- `zmax_data/state_space/ zmax_data/ss_live/*.json zmax_data/space*.json`

验收(不能只看页面 200):
1. `md5sum` 两侧 `zmax_engineering.db` 与 `sources/canvas/state_space_obs.json` 一致;
2. `sqlite3` 查表数与关键表行数;
3. 两侧 `GET /space/state-space/nodes.json`、`hooks.json` 节点数一致;
4. 两侧 `/space/state-space/mount_catalog.json` 的 flow/function/service 计数一致;
5. `/space/structure/tray.json` 除 `generated_at` 外无结构差异。

## 启动 (systemd 常驻, 端口 8888)
先释放 8888：
```sh
echo <aibox口令> | sudo -S -p "" whoami                 # 必须返回 root
echo <aibox口令> | sudo -S -p "" systemctl disable --now mcu_tool_server.service
```
⚠ 远程 ssh 单引号命令里 `$SSHPASS` 是**远端 shell 的变量**，本地未传就是空，`echo "$SSHPASS" | sudo -S` 会报密码错误；要么写口令字面量管道，要么远端先 export。

```ini
# /etc/systemd/system/zmax-ar-8797.service  (User=aibox, WorkingDirectory=/home/aibox/zmax)
Environment=ZMAX_REPO=/home/aibox/zmax PYTHONUNBUFFERED=1 PYTHONPATH=/home/aibox/zmax/src:/home/aibox/zmax/tools
ExecStart=/bin/bash -c ". /etc/profile.d/musa-sdk.sh; exec /usr/local/miniforge3/envs/vllm/bin/python -u tools/tcp_ar_server.py"
```
```ini
# /etc/systemd/system/zmax-space-8888.service  (After=zmax-ar-8797.service)
Environment=ZMAX_ROOT=/home/aibox/zmax ZMAX_AR_BASE=http://127.0.0.1:8797 ZMAX_INPROC_MODELS=1 ZMAX_INPROC_WARM_ONLY=yolo,intact YOLO_DEVICE=cpu PYTHONUNBUFFERED=1 PYTHONPATH=/home/aibox/zmax/src:/home/aibox/zmax/tools
ExecStart=/bin/bash -c ". /etc/profile.d/musa-sdk.sh; exec /usr/local/miniforge3/envs/vllm/bin/python -u tools/space_server.py --port 8888 --host 0.0.0.0"
```
- 写入 unit 后 `daemon-reload` + `systemctl enable --now zmax-ar-8797 zmax-space-8888`；删除旧的 @reboot crontab 行避免抢端口；`systemctl is-active` 与 `ss -ltnp | grep -E ':8797 |:8888 '` 回读。
- 访问: `http://10.163.149.90:8888/space/tray/scene_marvin_900_state`
- 只读影子辅助服务（可选、不抢 8888）：`zmax-frenet-shadow.service` 采真实 arm_state 轨迹 + 实时 live；`zmax-frenet-shadow-learn.service` 空闲时 5 折对照只写候选；部署口径/坑见 `references/frenet-shadow-prediction.md`。
- 若仅临时验证、暂不动 systemd: 同样用 `setsid env ... python ... < /dev/null &`，但交接前必须落到 systemd（`sudo` 实际可用，别因为误判就退回 crontab）。

## 通宵自主训练 (VEH.5.437 chain/frenet)
- 入口：`POST /space/model/api/intact/chain/frenet {"action":"train","epochs":80,"device":"musa"}` 后端起 `tools/frenet_overnight_once.py`（数据 = 3 条真机轨迹 + `reports/frenet_shadow_traj_*.jsonl`，自备）；进度看 `zmax_data/frenet_self/loop_log.jsonl` / `overnight_status.json` / `overnight_history.jsonl`。`_chain_frenet` 的 `status` 只回模型/报告；`model_found:true` 后还要看下一轮 5 折结果。
- 常驻循环落 **systemd unit**（`zmax-frenet-overnight.service`：`User=aibox`、`WorkingDirectory=/home/aibox/zmax`、`Restart=always`、`WantedBy=multi-user.target`，ExecStart 指 daemon 脚本）。**不要用 ssh `setsid nohup ... &` 起训练/守护**：ssh 通道可能被后台 fd 顶到 timeout，且脱离不了会话；写成 unit 后 `systemctl enable --now` + `is-active` + 日志回读。
- 🔴 **pidfile 指向 defunct zombie 时仍“活着”**：`/proc/<pid>` 存在 ⇒ `os.path.exists` / 旧接口返回 `already_running`，训练永远起不来且无报错。daemon 与 `_chain_frenet` 统一判活：读 `/proc/<pid>/stat` 第 3 字段 `state != 'Z'` 且 `/proc/<pid>/cmdline` 非空；换新 daemon 前要 kill 旧进程并确认新 pid。
- 影子 learner/worker 是新权重之外的只读辅助：promote 新 `reports/intact_frenet_np.npz` 后 worker 按 mtime 热重载；5 折门槛/残差口径见 `references/frenet-shadow-prediction.md`。`intact_scene_vit_r` 新权重通过 `_chain_lora` 主指针生效（`applied:true`、`meta.r=16`），旧 lora2 仅回退；改完同步 `state_space_hooks.json` 与 state-space obs 节点描述。
- 飞书定期汇报：`tools/feishu_overnight_report.py --loop 1 --interval 1800`（`--loop` 是整型参数，**只写 `--loop` 会 argparse 退出且后台看起来已启动**）；用 Hermes `background=true, persist_on_release=true` 启动后 `pgrep -af` 确认，日志 `reports/feishu_overnight_report.log` 查 `OK/FAIL`；凭据在 `~/.hermes/.env` 的 `FEISHU_*`，本机无直连外网时需正确 `FEISHU_DOMAIN`/代理。

## 验收 (逐条 curl, 不要只看页面 200)
- `GET /space/tray/scene_marvin_900_state` → 200 (~852KB)
- `GET /space/tray/scene_marvin/scene.json` → 200 且 `ok:true` (500 = 8797 没起或 `ZMAX_AR_BASE` 错)
- `GET /space/tray/scene_marvin/robot.json` → 200; 遍历其中 `meshes.left/right` 每个 `/space/tray/scene_marvin/mesh/<name>` 都 200 (20 个)
- `GET /space/tray/scene/corridor.json?side=R&flow=feed&ring=red` → 200
- `POST /space/tray/scene/yolo_vision` 用两张合成 JPEG frames → 200 且 `engine: inproc-yolo3d` (CPU ~1.5s/2 帧)

## 排障: 点「融合 7 盘」没动作
- 按钮流程: 点一下写 localStorage `zmax_7tray_state_run=1` → `location.reload()` → 自动 POST `/space/state-space/runtime/flow` (默认 `fusion_mode=rule`, 不需 SmolVLA/INTACT)。
- 立刻查 `GET /space/state-space/runtime`: 看 `job.phase/error/log`。若 `phase:error`, `error: RuntimeError: vision failed: YOLO 视觉失败: HTTP 500` → 查 `/space/tray/scene/yolo_vision`; 页面会返回 500 说明服务端无 inproc/unix/remote YOLO, 按上面装 ultralytics+权重并带 `ZMAX_INPROC_MODELS=1` 重启 8899。
- `yolo_vision` 返回 500 但 `job` 没跑: 用 `/tmp/space8899.log` 看 `[inproc-models] warmup done yolo ok=True`; 没 `inproc models started` 说明缺 env, 没 `loaded ...yolo_tray_mod3d_pose.pt` 说明缺权重。
- 别在同一个远程 ssh 命令行里用 `pkill -f "[s]pace_server.py --port 8899"`: 这条命令自身的 bash args 里也含 `space_server.py --port 8899`, 会把自己 ssh 会话杀掉 (返回空输出, 端口直接没了)。用 `ss -ltnp | grep :8899` 取 pid 再 kill, 或 `fuser -k 8899/tcp`。
- 「左手不动 / 没有安全通道」且 runtime job.error=`L 臂轨迹不可行 [...] clr -30.8` → 先查 `zmax_data/space_tray_scene_home.json` 是否存在；缺失时用兜底 home 的 L 臂规划失败，流程第一步即中止，不会进入显示通道的阶段。补齐后刷新页面（home 只在加载时读取）再点「融合 7 盘」。
- 左臂不是完全不参与：`🧠 INTACT 学习` 按钮固定调 `__INTACT_LOOP_DRIVE('R', {})`, 模型输出是右臂 6 维 action, 左臂不动属设计; 融合 7 盘中左臂工具是 ee4(4吸盘), 源盘左连续可抓件 <4 时这一拍只排右单吸盘, 也不属故障。要左臂也学需左臂策略权重或双臂循环。
- 8888 上服务正常但页面行为与 4060 不同，除数据缺件外还要比 `tools/*.py` md5（planner/manifold/page），旧版 planner 会给出不同的 clr/可行性判据。

## INTACT 学习 / 预测 action 服务 (aibox)
点击「🧠 INTACT 学习」的调用链：页面渲染 224×224 顶视真帧 → `POST /space/tray/scene/intact_action` → `space_intact_bridge.intact_scene_action` → 进程内 `_model_api` `/space/model/api/intact/warmup` + `/chain/action_live`。

### 必备数据与权重
- 权重目录 `zmax_data/stable-wm-cache/checkpoints/intact_scene_vit_r/`（config.json + meta.json + weights.pt ≈ 81MB；从 4060 同步）。aibox 自训练产出的 `reports/intact_frenet.pt` 是 Frenet 小头，不是场景动作头，不能顶替。
- `zmax_data/scene_train/`：`samples_meta.json`（样本库）、`ik.json`、`images/t%05d.jpg`（参考 goal 帧，数量以 samples_meta 引用的最大帧为准；紧凑 46MB 集够用）。缺 goal 帧时 bridge 会返回「缺少参考 goal 场景图」。
- `tools/intact_inproc_libs/` + `external/INTACT-JEPA/`（依赖库与 jepa/module/direct_solver 真源码）。

### 服务环境 (systemd 加进 zmax-space-8888.service)
```
Environment=INTACT_POLICY=intact_scene_vit_r INTACT_TASK=optical_insert INTACT_RUNTIME=root INTACT_DEVICE=musa ...
```
- `ZMAX_INPROC_MODELS=1 ZMAX_INPROC_WARM_ONLY=yolo,intact`：INTACT 模块启动即加载权重（~5s），但**加载不等于首次前向预热** —— `/space/tray/scene/intact_action` 首次调用仍需 ~25s（MUSA 首次前向/图编译），之后约 **0.3s/步**。`status.loaded=true,trained=true` 时首次 action 仍可能 25s；且 bridge 调用不一定累加 `status.calls`，不要用 `calls=0` 判失败，真判据是 `POST /space/tray/scene/intact_action` 返回 `ok:true` + `dq6[6]`。
- 页面 `_post` 默认超时只有 **8s**；所有 `/space/tray/scene/intact_action` 调用必须显式传 `180000` ms，`intact_frenet` 传 `6000` ms；首次调用期间页面状态栏显示「INTACT 对齐/首次推理预热中（首次约25s，之后约0.3s/步）…」，避免用户以为卡住。
- 改 unit 后 `daemon-reload` + `restart zmax-space-8888`；**用户页面正在跑 INTACT/融合循环时不要重启 8888**：在途请求会 `BrokenPipeError`，页面 fetch 挂住/超时看起来就是「卡住了/不预测了」。必须重启时先告知，重启后先调一次 `POST /space/tray/scene/intact_action` 把首次 25s 吃掉再让用户 Ctrl+Shift+R 重试。
- 验收：`GET /space/model/api/intact/status` 要 `loaded:true, trained:true, device:musa`；`POST /space/model/api/intact/warmup` 返回 `trained:true`；用 `scene_train/samples_meta.json` 的 sample 图 + `q0` 调 `POST /space/tray/scene/intact_action` 应返回 `ok:true` 及 `dq6[6]`、`q_target_pred`；连测第二次应降到 ~0.3s。
- **两个 INTACT 头不要混**：`/space/tray/scene/intact_action` 用 `intact_scene_vit_r`（图像条件原生 action head），输出 `[dq6 关节增量, gripper, pad]` 是 J1~J6，驱动 Three.js 右臂；它**不是** Bishop 标架 6Δ。Bishop 6Δ 是 `intact_frenet`（`reports/intact_frenet_np.npz`，输入 state=[s/L,dN,dB,ωN,ωB,ωT]+prev，输出 Δs/ΔdN/ΔdB/ΔωN/ΔωB/ΔωT），当前只做影子预测、5 折门槛未过，不驱动机械臂。
- 页面预测渲染：`_intactStep` 拿到 action 后调 `_intactVizStep(side, info)`，左上角 HUD(`intactHud`) 分两块：①「关节动作头 dq6 (INTACT 场景图原生头·写 Three.js 驱动用)」6 关节 Δq 条 + 预测 TCP；②「Bishop 标架 Δ · intact_frenet (影子·只读·未过门槛)」Δs(切向)/ΔdN(法向N)/ΔdB(副法向B) mm + ΔωN/ΔωB/ΔωT rad + state s/L,dN,dB + OOD + 预测 TCP。3D 叠层 `window.__INTACT_VIZ_STATE`：橙箭头/橙球 = 关节头预测 TCP（驱动用），绿箭头/绿球 = `当前TCP + (Δs·T+ΔdN·N+ΔdB·B)` 的 Bishop 影子预测点。`draw()` 每帧调用 `_intactVizFrame()`；停止隐藏箭头、HUD 保留最后一条。
- 新增 `/space/tray/scene/intact_frenet`（`tools/intact_frenet_predict.py`，纯 numpy 零 GPU）：页面每步发当前 `tcp/rpy_deg/ring`，服务用 `corridor.json?side&flow=feed&ring` 建 `CorridorFrame` 投影 state、取 T/N/B，返回 6Δ、`pred_tcp`、OOB；缺 `reports/intact_frenet_np.npz` 会报错，需从 4060 同步。臂离 red 通道很远时显示 OOD 且 Δ 很大，属正常（影子观测）；在通道内取放时才合理。
- 改页面模板 `space_tray_scene_page.py` 只需 `scp` 到 aibox（HTTP 请求即重读模板）并让用户 Ctrl+Shift+R；改服务端 `.py` 或环境变量需重启 8888（按上面第 3 条避让页面在跑）。
- **INTACT 连续循环必须把 `cycle_done` 当周期边界，不是停机**：bridge `hold_ref=True` 走完 6 个关键帧会返回 `ok:false` + "INTACT 参考周期已执行完 (6 关键帧)…"；页面 `intactDriveLoop` 若把它 throw 出去，循环就停在失败提示上（用户会说卡住）。正确做法：捕获该文案 → `needReset=true` → 下一拍 `firstStep` + 传 `hint={next_cycle:true}`，让 `_live_skill_ctx` 选下一个 approach 周期，`rows` 不清零继续累计；`next_cycle` 只随 align 请求传（随后带 reset_goal 的主请求按对齐后的 q0 选回同一周期，两个请求都传会连跳两个周期）。实测可连续跑到 13+ 段仍 `run=true`。
- **`fusion_state` 也会让「教师」按钮变运行态**：`/space/state-space/runtime` 把任何 job（包括 `task:"fusion_state"`）塞进 `teacher_job` 并报 `teacher_running:true`；页面轮询后把「教师」按钮改成运行态，且规则上料的 stat 文案写“教师上料…”。这不是教师按钮被自动点击，根因是「融合 7 盘」写 localStorage `zmax_7tray_state_run=1` 后刷新自动提交 flow。UI 按 `job.task` 是否以 `fusion` 开头区分：按钮显示“停止融合”、状态写“状态空间融合上料”。
- 点「🧠 INTACT 学习」前若 runtime 有融合/教师流程在跑，页面必须先 `POST /space/state-space/runtime/stop {abort_scene:true}` 并轮询到 `runtime.running=false` 且 `arm_state.page.busy=false` 再启动 INTACT；否则 `_sceneBusy()` 抛 `scene busy`，错误文案立刻被融合流程的 stat 覆盖，表面就是“点了没反应”。

### 排障: 点「INTACT 学习」没反应 / 改了模板用户没看到
- 先读 `/space/tray/scene/arm_state` 的 `page` 字段：看 `client` 是否还是鼠标点击前的旧客户端、`stat/action` 是否停在旧文案、`err` 是否为空、`role` 是否 active teacher。若点击后 `stat` 不变且 `journalctl -u zmax-space-8888` 没有任何 `POST /chain/action_live` 或 `/space/tray/scene/intact_action`，那是浏览器还在跑旧的/冻结页面脚本，不是服务端拒绝。
- 用第二个只读探针页验证新模板：`browser_navigate` 打开同一 URL（已有 active teacher 页时新页会 `window.__SCENE_PASSIVE=true`，`arm_state.page.passive` 显示 `another active scene page is alive (sticky client)`，不会抢执行页），先 `browser_console` 看无 JS 错误，再在这个探针页点 `bIntact`：应看到 `__INTACT_LOOP_STATE.on=true`、`__INTACT_ALIGN_DEBUG.ok=true`、服务端出现 `POST /chain/action_live 200`；测完立即 `__INTACT_STOP()` 并导航到 `about:blank`。被动页只做 UI 验证。
- 用户侧必须按 Ctrl+Shift+R 强制刷新（普通刷新可能命中缓存/旧脚本）；只保留一个场景页标签，顶部出现红色「副场景页只读」说明多开了页面。服务端已实测能点通时，不要把「点击没反应」归到模型或数据库。

### 依赖版本红线 (aibox vllm env, 2026-12 实测)
- **transformers 必须 5.16.1**（与 4060 gui-venv311 一致）：vllm env 自带 5.3.0 时 ViT 键名是 `encoder.layer.*.attention.attention.query`，而 `intact_scene_vit_r/weights.pt` 是 `encoder.layers.*.attention.q_proj` 布局 → `load_state_dict` 缺/多键失败，`trained:false`。
- **numpy 必须 1.26.4**：vllm env 的 numpy 2.2.6 让 torch_musa 2.9 的 numpy bridge 报 `Failed to initialize NumPy: _ARRAY_API not found`，推理时报 `RuntimeError: Numpy is not available`。装 1.26.4 到 user site 后 `torch.from_numpy` / `x.numpy()` 正常；cv2 5.1 + ultralytics 仍可 import，且必须复测 `/space/tray/scene/yolo_vision` 仍 200。
- **matplotlib 必装**（含 pyparsing 等依赖）：`stable_pretraining.backbone` import 会触发 matplotlib；`--no-deps` 装会缺 pyparsing。
- pip 装包用清华源 `-i https://pypi.tuna.tsinghua.edu.cn/simple`：aibox 上 pypi.org 慢到 5 分钟装不完。env 的 site-packages 对 aibox 用户不可写，pip 会自动装到 `~/.local/lib/python3.10/site-packages`（在 sys.path 上，能覆盖 env 包）；验证用该解释器直接 `import` 看版本与 `__file__`。
- 装完依赖要重启 `zmax-space-8888`（numpy/transformers 已在进程内 import，热改文件不生效）。

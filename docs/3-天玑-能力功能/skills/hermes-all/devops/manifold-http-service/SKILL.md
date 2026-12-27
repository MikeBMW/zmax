---
name: manifold-http-service
description: Use when 改/解释 8888 /space/manifold 流形微服务或页面.
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [zmax, manifold, http-service, explainer-page]
    related_skills: [state-space-canvas-engineering, live-state-web-page]
---

# Z-MAX 11D 流形引擎 HTTP 服务与 /space/manifold 页面

## When to Use

用户问 /space/manifold 现在是什么算法、要给页面加方案/推导说明、问某一时刻的输入输出、或要改这张图的坐标轴/起点/目标标注时，先读本技能。

## 文件与进程

- 实现：`tools/space_manifold_service.py` —— `dispatch(method, path, body)` 路由 + `PAGE` 内嵌 HTML（`r"""..."""`）+ `page_html()`。由 `tools/space_server.py` 在 8888 上挂 `/space/manifold` 和 `/space/manifold/api/v1/manifold/*`，systemd unit 是 `zmax-space-8888`。
- 改 PAGE / 算法后必须重启：`sudo systemctl restart zmax-space-8888`，再 `curl -s http://127.0.0.1:8888/space/manifold | grep -c '<新文案>'` 回读确认（页面是模块内字符串，不重启不进新进程）。
- 验证页面 JS：从 PAGE 切出 `<script>` 写成临时 .js 跑 `node --check`，省得重启后才发现语法错；再浏览器打开，`browser_console` 看 JS 报错。要看 canvas 细节时先用 JS 把其它 `.card` 设 `display:none` 只留目标卡再截图。
- JS 字符串里不要出现 `</script>`（会被 HTML 解析器提前截断脚本）。PAGE 是 raw 字符串不经 `%` 格式化，改文案直接写就行。

## 与摆盘场景页的关系 & 闭环用法

- `/space/tray/scene` 页面安全通道与 `/space/manifold` **共用同一份求解核心** `space_manifold_service.solve_corridor()`：场景页 `space_tray_scene_page._corridor_solve()` 只是薄封装（直接 import 调 manifold 服务模块，不走自 HTTP 防 8888 单服务死锁），manifold `/plan` 的 `_corridor()` 也调它；场景页 `/space/tray/scene/corridor.json` 的 mod/pan/tray/点行起终点四类口径都走这条统一实现。改安全通道算法只改 `solve_corridor()` 一处，改完同时回归场景页 148 步（`?side=R|L&step=0..73`）与 manifold `/plan` 的 trajectory/metrics。`solve_corridor` 的 metrics `length_mm` 保留场景页口径的 1 位小数，manifold `_corridor()` wrapper 再按旧 API 覆写为 2 位，别为“统一”把两处舍入一起改。`/corridor.json?side=&i=` 曾因未定义 `cargo` 崩溃，已在 `corridor_payload` 补算 cargo。
- 标准闭环脚本：`tools/manifold_scene_demo.py`（`--step N` 默认 2 / `--law natural_gradient|proportional` / `--base`）: GET /scene 取 tasks[step] 的 start/attractor → POST /constraints → POST /plan(start→attractor) → 沿 plan 的 trajectory 逐点喂 current_pose(+模拟偏差) 和 force_torque 调 /correct，执行侧 `x+=delta_x,y+=delta_y,z+=delta_z`。实测 step 2：plan 长 525.3mm/130 点/净空 32.92mm；130 拍 error 首 3.24mm→末 1.01mm。
- 接真机只换两处输入：`current_pose` ← 真机 TCP 真值，`force_torque` ← 六维力传感器；`/correct` 不推进轨迹，沿轨迹前进是上位轨迹发生器的活。`/plan` 只吃 config_id + start_pose/goal_pose 的 xyz（可不发四元数），可选 env_mm/up_mm。
- 场景页执行链已真接 `/correct`：`/space/tray/scene/exec_corridor` 预取每步安全通道，播放时每 ~50ms 调 `/space/tray/scene/exec_correct`，delta 经页面局部 IK 叠加到执行关节；`/space/tray/scene/exec_state.json` 看 `corridor_calls/correct_calls/last_correct`。执行链要点（带 `cursor_s_mm` 进度 hint、迟到响应用当前 arm.tcp+delta、不能用 CCD 2.5mm 早停 IK、>60mm hold）见 `space-blueprint-pages/references/scene-playback-runtime.md`。
- **11D `/correct` 只用于安全通道（approach/over/retreat），不用于摆盘最终精准落槽**：轴向/径向软斥力会推离槽心、度规不含 yaw 项、2mm/拍量级太粗。落槽改走 `tools/space_place_precision.py`（SE(3)+yaw：公差 xy±0.8mm/z±0.4mm/yaw±0.5°，σ xy 0.4mm/z 0.3mm/yaw 0.5°，限幅 0.3mm/0.3mm/0.5°每拍，禁软斥力，硬 veto 净空<0.5mm 或 |F|>5N）；`task_plan` 每步挂 `precision` 块 + `fine_wps`，接口真源已归 `/space/skill/precision`（页面 `/space/skill`、`GET/POST /space/skill/precision`、`/space/skill.json`、`/space/skill/health`），旧 `/space/plan/precision` 保留为兼容别名；`space_skill_service.precision_api` 转调 `space_plan_service.precision_api` 仅改 service_path/skill 口径（不复制算法），`task_plan` 每步 `steps[].precision` 现在带 `skill:"precision", service_path:"/space/skill/precision"`；不要把新 skill 继续挂在 plan 下。改精度控制器时误差用 `target-current`、步长 `+gain*e`，别照抄 `/correct` 的 `d_law=-αe` 符号。安全通道 `solve_corridor()` 口径不变。
- **分层/职责调整后要同步更新旧服务的页面与 `/status`**：把职责拆分写进 `PAGE` 说明区与 `get_status()`（如 `layer: "safety_corridor_only"`、`precision_layer:{endpoint:"/space/skill/precision", model:"SE3_xyzyaw", gate:{...}, soft_repulsion:false, ik_page:"/space/plan/ik"}`），并在 `/correct` 文档表加“σr/σa 是安全管道跟踪口径，不是落槽精度”的提示与精准层入口。只加新精准层、不改流形页时，用户会问“流形服务都更新了么”。注意 manifold 状态接口是 `/space/manifold/api/v1/manifold/status`（没有 `/space/manifold/health`）；验收：curl 页面 200 且含精准层链接、curl `/status` 回读新字段、再 POST constraints→plan 验 `pass=true` 且净空不变。
- VSCode 单步调试（用户要自己 debug 时）：在 `.vscode/launch.json` 顶部加 type=python、console=integratedTerminal、cwd=${workspaceFolder} 的配置，`code -r -g <file>:<line>` 打开文件，让用户按 F5/F10/F11 单步，不要代跑前台。现有三条：①「🧩 流形引擎 × 摆盘场景闭环 (manifold_scene_demo)」→ `tools/manifold_scene_demo.py --step 2`（走 HTTP）; ②「🧭 流形引擎 /plan 规划调试 (manifold_plan_debug)」→ `tools/manifold_plan_debug.py`（离线单进程：chdir 仓库根 + sys.path 加 tools 后 `import space_manifold_service`，直接调 `post_constraints`→`post_plan`，断点打在 `post_plan`(189)/`_corridor`(68)）; ③「🎯 流形引擎 /correct 纠偏调试 (manifold_correct_debug)」→ `tools/manifold_correct_debug.py`（同样离线，一回跑完 constraints→plan→correct，输入用页面手算示例 765,-163,31→815,-119,15 / current 770,-160,68，返回 delta -1.7647,-0.9412,0.0005 与页面一致；断点打在 `post_correct`(242)）。
- **断点不命中的标准原因**: 用任何走 HTTP 的脚本（manifold_scene_demo.py 等）调试时，`post_plan`/`post_correct` 是在 systemd 的 `zmax-space-8888` 进程里执行的，不在调试进程内；必须用直接 import 服务的离线入口脚本。
- 用户逐行单步问「这行是什么/现在的输入/D 是什么」时：按「行号 + 当前真实数值/形状 + 下一步按 F10/F11 去哪」回答（例：post_correct 手算示例 e=(-5,-2.68,0.525)、W=[11.111,11.111,0.028]、gain=[1,1,0.0025]、delta=(-1.7647,-0.9412,0.0005)、V=178.78534；_corridor 里 D 形状 (130,11) 最小 32.92）。解释变量前先想它是不是被上游筛过的局部数组（如 D 的第二维是筛选后盒数），不要把总量（432/431）当形状报。
- 完整算法单步断点链: post_constraints(164)→post_plan(189)→调_corridor(206→68)→_obstacles(50)→_dense(135)→post_correct(242)→游标扫描(267–281)→target(289)→e(292)→W(294)→law(301/304/307)→力柔顺(311)→限幅(315)→V(320)→warning/injected(325/335)→return(344); debug_state(990)/_metric_field(969)/真源 src/lerobot/manifold/core/metric_field.py:130。
- `.vscode/` 在 .gitignore 里但 launch.json 已被跟踪：提交配置要 `git add -f .vscode/launch.json`，否则提示 ignored。

## space_server 转发必须带 query

`space_server.do_GET/do_POST` 用 `urlparse(self.path).path` 取 p（不含 query）。把子路径转发给 manifold `dispatch` 时必须把 query 拼回：
`sub = p.split("/manifold", 1)[1] + (("?" + u.query) if u.query else "")`（POST 同理加 `_uq`）。否则 `?i=26` 被丢，`/debug/state?i=` 永远返回默认点（1184），页面看着正常其实答非所问。判据：`curl -s '.../debug/state?i=26' | jq .point_index` 回 26。

## API 契约

- `GET /scene` —— 0 号统一场景契约。
  - `meta.view`：x/y 范围；`static_terrain.obstacles`：432 个盒（center + half_size，Minkowski 半尺寸）；`static_terrain.geometry`：tray/slot rect + parent。
  - `dynamic_schedule.tasks`：74 步，每项 `step_id/kind/phase/t_start/t_end/rot_deg/start/attractor`；`attractor` 就是该步「引力坑/目标点」（来自 plan.json 的落点目标，逐槽不同）。
  - `trajectory_stream.points`：2468 点 @5Hz：`t/pos/step_id/force_normal/force_xyz/dmin/color_hint`。时间↔点序号：`i ≈ round(t*5)`，该 i 与 `/debug/state?i=` 的 i 是同一套点序号。
  - 图上白点=当前点 pos，红圈=当前步 attractor；页脚应显示 i / t / F / d_min。
  - `dmin` 两个口径：契约点的 dmin 是「排除正在搬的那件模块」后的最近障碍距离；`/debug/state` 的 `_box_dist` 含所有盒（会算到被搬模块盒面，含 z 高度）。两者可差很多（如 156 vs 17mm），但都 > 斥力 gate 5mm 时斥力同为 0、F=0，结论一致；不要当同一口径混用。
  - 契约能量口径 `V = 0.5·V_R3 + 0.3·V_F + 0.15·V_S3`；`force_normal = 18·max(0, 1 − d/5mm)` 上限 18N（几何势场算的，不是力传感器）。
- `POST /constraints`：`{task_id, sigma_radial, sigma_axial, cost_weight, max_velocity}` → `config_id`。σ 只在这里传；`/correct` 不带 σ，凭 corridor_id 找到绑定 cfg。
- `POST /plan`：`{config_id, start_pose{xyz,qw..}, goal_pose}` → `{corridor_id, status, metrics{length_mm,n_points,min_clearance_mm,pass}, trajectory[{x,y,z,s}], how.waypoints}`。六航点：start+up → start → start+up → goal+up → goal → goal+up；4mm 采样、20mm 包络；corridor TTL 1800s。
  - 障碍口径：`_obstacles(exclude_xyz=s)` 把 **432 个模块盒里离起点最近的那一件排除**（起点正在搬的货），实际返回 431 个盒；`_corridor` 随后还会按 `P0` 包围盒 ±200mm 再筛一遍，`_corridor` 里的 `dist(P)` 只对筛选后保留的附近盒计算（step 2 只保留 11 个 → `D` 形状 `(130,11)` 不是 `(130,431)`，单步看 `D` 别以为丢了数据）。页面/说明要写清“432 个中排除起点那件、再按路径 ±200mm 筛出附近盒”，别写“用 432 个盒做斥力”（`how.solver` 里“432 模块盒”文案是旧的）。
  - 距离是 Minkowski 盒面距离 `‖max(|P−C|−H, 0)‖`；`metrics.iters/moved_mm` 是斥力松弛轮数和最大推动量（`iters=1, moved_mm=0` = 原路径已全程 ≥env_mm，没推点）；`min_at/nearest` 是最近点坐标和模块 id。步骤 2 start→attractor 实测：长 525.27mm（50+50+325.27+50+50）、130 点、min_clearance 32.92mm、pass=true；六航点顶点在 trajectory 的 s 为 0/50/100/425.27/475.27/525.27。
  - 解释“核心算法是谁”：`post_plan` 只是 HTTP 外壳（校验+调用+打包，不用 σ）；规划核心是 `_corridor`(68)，流形核心是 `post_correct`(242)（度规 W + 自然梯度 + 力柔顺 + 限幅 + V/warning）；`post_correct` 只用 11 维里位置 3 维 + 力 3 维，t/confidence/cost 只在 `debug_state`(990)/`_metric_field`(969) 的 11 维体检里出现。
- `POST /correct`：
  - 入参：`corridor_id` + `current_pose` + `force_torque`（6 数，算法只用 F[:3]：‖F‖ 过力闸，Fx/Fy 做柔顺，Z 不推；F[3:6] 目前不参与）+ 可选 `law`（natural_gradient 默认 | proportional；别名 natural/metric、prop/iso）/ `lookahead_mm`（0–30，默认 0）/ `reset_cursor`（bool）/ `cursor_s_mm`（执行链进度 hint，弧长 mm；给了就在 hint ±10 采样点窗口内选离当前位姿最近点，跳过默认局部极小扫描，防跳拍跨折返卡游标）。
  - 出参核心：`delta_x/y/z`、`warning`（ok | out_of_tolerance | force_over_gate | near_obstacle | converged，可组合）、`is_injected`（‖F‖≤18 且 ‖δ‖>0.01）；诊断：`index, s_mm, target, error_mm, error_norm_mm, V, V_pos, force_n, law, gains_1_over_sigma2, gain_norm, V_euclid, clearance_mm`。
- `GET /debug/state?i=`：单点 11D 状态：`state_11d`（labels: x,y,z,t,fx,fy,fz,sigma_radial,sigma_axial,confidence,cost；每维带 provenance；confidence=null 表示无真值不编数）、`metric`（dim 11，raw_weights=[1/σr²,1/σr²,1/σa²,1×8]，g_diag=g·M，cond，positive_definite）、`potential`（Φ=attract+repel，nearest box/d/F，grad_xyz，natural_grad，descent_dir，step_raw/clipped）、`tolerance_band`（V_tube 截断值 / 未截断值 / in_tolerance / err_mm）、`attractor`。

## 「安全通道服务现在能用么」现场三连验

- 状态入口只有 `GET /space/manifold/api/v1/manifold/status`；`GET /space/manifold/health` 是 404，不能据此判服务故障。
- 现场冒烟按 `POST /constraints → POST /plan → POST /correct` 跑一轮（`/constraints` 用默认 `sigma_radial=0.3, sigma_axial=6.0`，`/plan` 给 `config_id + start_pose/goal_pose`，例如源盘 `[-660,-86.19,31]` → tray `[485.3,-119.11,5]`）：
  - `/plan` 看 `status`（`valid|tight`）、`corridor_id`、`metrics.pass/min_clearance_mm/length_mm`、`solve_ms`；首次调用会带模块导入约 1.5s，后续再测不要拿首次墙钟当常态。
  - `/correct` 返回字段是 `delta_x/delta_y/delta_z` + `warning`（不是 `delta`/`warn`）；向量版 `[dx,dy,dz]` 在 `status.last_correct.delta`。`is_injected` 为 true 表示 ‖δ‖>0.01 且力未过闸，跨过 `rate_cap=2mm/拍` 会被截到 2mm。
  - `/status.counters` 的 `cfg/cor/plan_calls/correct_calls` 增长才是真走通 HTTP 的证据；只 curl 页面 200 不算。
- 同时验场景端 `GET /space/tray/scene/corridor.json?flow=feed&ring=red&side=R` 返回 `ok:true` 且有 `path`；回答时写明该层是 `safety_corridor_only`（避障/纠偏，不下发真机运动），落槽精度走 `/space/skill/precision`。

## 11D 修正公式（与 /correct 逐值对照过）

- 度规 `W = diag(1/σr², 1/σr², 1/σa²)`；归一增益 `gain = W/max(W) = (1, 1, (σr/σa)²)`；σr=0.3, σa=6 → `(1, 1, 0.0025)`（XY 满步，Z 只走 0.25%）。
- `e = target − current`；`natural_gradient`: `d_law = e ⊙ gain`；`proportional`: `d_law = α·e`（默认 α=0.5）。
- 力柔顺：`d_F = (−0.05·Fx, −0.05·Fy, 0)`；`δ = d_law + d_F`，‖δ‖ ≤ rate_cap（2mm/拍）才不截断。
- `V_pos = ½ Σ W_i e_i²`；`V = V_pos + ½(‖F‖/18)²`；`force_n = ‖F[:3]‖`；`is_injected = ‖F‖≤18 且 ‖δ‖>0.01`。
- `warning`：|e_i| > σ_i ⇒ out_of_tolerance；‖F‖ 超 18 ⇒ force_over_gate；clearance 小 ⇒ near_obstacle；‖e‖≤0.5 且小步 ⇒ converged。
- 势场（debug/state 按点）：吸引 `½·‖p−attractor‖²/L²`（L=50mm），斥力 `Σ½(18·max(0,1−d/5mm))²`；最近盒 >5mm 斥力=0。σ 只用于容差判据，步长只受 rate_cap 约束。
- 游标：`/correct` 的参考点不是全局最近点，是从当前游标只向前扫、遇第一个局部最近点就停（最多前探 60 采样点 ≈240mm，不后退）。**不要用大窗口全局 argmin / 或允许回看 cur-1**：六航点路径“下插→抬起”同一 XY 折返，两支点位置重合，全局 argmin 会跳到终点(实测 idx→129)或退回起点(实测 idx→0)；改前先跑 `tools/manifold_scene_demo.py` 看喂精确轨迹全程 error_norm<2.5mm 且最终停到 s=length。执行链传 `cursor_s_mm` 时优先走 hint ±10 采样点窗口选最近点（实测能跨折返跟住稀疏调用），默认局部极小逻辑保留给不带 hint 的调用。

## 场景契约轨迹 vs /plan 管道：同一点的「两种口径」不能混

- 0 号场景契约的 `trajectory_stream` 是 plan.json 烘好的 74 步轨迹（5Hz）；`/plan` 现算的是六航点管道（从 start 先上升）。同一位姿喂两边，参考目标和修正律都不同：
  - `/debug/state?i=` 的 `potential.gradient_xyz` 是 Φ 的梯度；`natural_grad_xyz` 是 `∇Φ` 方向，`descent_xyz` 才是下降方向 `−g⁻¹∇Φ`（g 含 σa，ginv_z 大 ⇒ 吸引项在下方时步长几乎纯 −Z）；
  - `/correct` 的 `d_law = e ⊙ gain`（gain_z=0.0025），target 是管道游标参考点。当前点在 start 正下方而管道先上升时，e 只剩 +Z、XY=0 ⇒ δ 是极小的 +Z（实测该 pose 喂六航点 corridor 得 (0, 0, +0.1546)mm，而 debug 同点是 −0.6122mm/拍，均未触 rate_cap）。
- 回答「这一刻输出是什么」必须先问/说清口径：图上白点=契约轨迹（debug/state）；/correct 是另一条管道。不要把「径向大→主要走 XY、Z 几乎不动」套到任意点——它只成立于 XY 误差占主导时（轮到 z 误差占主导就只剩 gain_z 的极小步）。
- 自证口径：`/correct` 的 `delta` 必须能被 `error_mm × gain_norm`（+力柔顺项）手算复现；`/debug/state` 的 `step_clipped_mm = min(step_raw_mm, 2mm)`。

- 页面标题/正文**不要出现“说人话版”这类元词**：老倪明确要求去掉，直接写内容（“说明:”而非“人话:”）。
- 自测脚本思路（改算法/文档后必跑）: constraints(含 400 校验)→plan(metrics/trajectory 长度/duration=length/vmax)→correct 两种律按公式逐位复算 delta/V/is_injected→force 20N 验 force_over_gate→reset_cursor 验 converged→lookahead→status/corridors→scene 数组长度 74/2468/432→debug/state i 越界夹到 2467; 全部通过才算真可用。缓存 TTL 必须在 /correct(/expired 404)与 /status、/corridors 里都懒清理，否则“缓存 30 分钟”只是空话。
## 几何主体可视化卡（3D 安全管道 + 11D 结构）

- `/space/manifold` 顶部卡片「流形几何主体 · 安全管道 + 11D 结构」用真数据画三块：左侧 `#mf3d` 等轴测画布（`POST /plan` 的 `trajectory` 安全管道 + `/scene` 附近障碍盒 + 按真实 `env_mm=20` 比例画的管体和包络环 + 可拖滑块选点）；右侧 `#mEll` 各向异性容差椭球、`#mMetric` 11×11 对角度规矩阵、`#m11` 当前 11 维状态表（来自 `/debug/state?i=`，含值/权重/provenance）。
- 口径：椭球 `σr=0.3mm / σa=6mm`，Z 与 XY 真实半轴比是 1:20。示意小图 `#mEll` 可视觉压缩 Z 但必须标“视觉压缩示意”；推导卡 `#ellCard` 的 XZ 截面必须按真实 1:20 画成针状并配 XY 放大圆，不能用夸张比例冒充真实形状。数值用 `Number(x).toFixed(2)`，别把 `0.30000000000000004` 原样标到轴上。
- **两套轨迹口径不要混**：滑块的选点是 `/plan` 的 corridor 采样点（`trajectory[].s`），而 `/debug/state?i=` 只接受契约 `trajectory_stream` 的点序号（`i≈t*5`）。选点时按 xyz 找最近契约点，并在 UI 明写“最近契约点 i=…”，同时说明 `in_tolerance / error` 是相对契约点所属任务的 attractor，不是相对这段 `/plan` 管道的误差；不要把它当成管道纠偏误差展示。
- 实现方式：在 PAGE 末尾追加独立 `<script>` IIFE 调 `/scene`、`/constraints`、`/plan`、`/debug/state`，不要改原有自动跑一遍的交互卡 JS；JS 里不要出现 `</script>`。改完 `py_compile` + `sudo systemctl restart zmax-space-8888` + `curl` 200 + 浏览器 console 无报错；用 JS 把 `#mfCard` 之外的 `.card` 设 `display:none` 再截图检查排版（全页截图字太小看不清）。验证滑块：设 `#mfRange.value` 并 `dispatchEvent(new Event('input'))`，确认 `#mfPt` / `#mfInfo` 的选点坐标和 `i=` 都变化。
- `solve_corridor()` 与 `/correct` 算法零改动；可视化只是读 `/plan`、`/scene`、`debug/state` 的现有返回。
- **几何主体卡的起终点/视角口径**：演示用 `/plan` 不再写死小距坐标（旧 765,-163→814.7,-119 只有 66mm，等轴测下 n 型被压成竖条），改为从 `/scene` 的 `dynamic_schedule.tasks` 里挑 `kind=='mod'` 中起终点 XY 跨度最大的一条（当前 step 35 mod/load，535,-310.8,81 → 814.7,219.1,5，跨度 599.2mm）作 `/plan` 起终点；同时把 `YAW` 设为 `atan2(-(dy), dx)` 让起终点方向在画布上横向展开（否则方位角与移动方向近乎共线，n 型看起来又窄又高）。`YAW` 因此是 `let` 不能再写 `const`；左下 X/Y/Z 轴箭头也要用 `rawProj` 的方向差重算，不能写死屏幕箭头。验收：`mfInfo` 有“起点→终点 XY 跨度”与 step 号、画布上通道横贯整个宽度、console 无 `__ERRLOG`、拖滑块 `#mfPt/#mfInfo/#slInfo` 仍联动。
- **起终点容器也要画**（否则终点看着像被扔到盘外）：从 `/scene` 的 `static_terrain.geometry` 里用 rect 包含性找 start 的 `kind=='pan'`（料盘，高 40，z 0..40，绿框）与 goal 的 `kind=='tray'`（方盘 tray_1 545×380×10，z 0..10，黄框）+ 包含 goal 的 `kind=='slot'`（落槽位，粉虚线矩形画在 tray 顶面 z=10）。几何 rect 格式是 `[cx, cy, w, h]`（不是 x0y0x1y1）；这些矩形四角要加进 `fitPts` 否则会被裁到画布外；`mfInfo` 同时写出“终点落在 tray_1 方盘 / 落槽 slot_R_tray1_30”。

## 高维切面视角卡（参考卡拉比-丘看 11D 整体）

- `/space/manifold` 在 `#mfCard` 后新增 `#sliceCard`（「高维切面视角 · 11D 整体」），同样只读真数据：左侧 `#cySlice` 画二维切面，右侧 `#pc11` 画 11 轴平行坐标；两张图都随 `#mfRange` 选点滑块同步刷新。
- 左侧切面：`#slA/#slB` 两个 `<select>` 从 11 维任选两维，其余 9 维固定在当前点状态；数据取 `/debug/state?i=` + `/scene` 契约轨迹。画 `V=0.5·(w_iΔ_i²+w_jΔ_j²)` 热力、单位度规椭圆 `g(Δ)=1`（白虚线）、窗口内契约轨迹点、当前选点；信息条写真实 `g`、σ 与窗口内轨迹点数。
- 右侧平行坐标：11 根轴依次 `x,y,z,t,Fx,Fy,Fz,σr,σa,conf,cost`；青线=当前选点 11D 向量，灰线=契约轨迹采样。灰线逐轴取值：x/y/z/t 取轨迹字段，Fx/Fy/Fz 取 `force_xyz`（几何虚拟力），σr/σa 取配置常量，`confidence` 为 `null` 时轴上断开并标 `null`，`cost` 只有当前点（灰线不连到 conf/cost）。归一化：`drawParallel` 对轴 0..8 取契约轨迹 min~max 加 ±5% 边距（力也是轨迹 min~max，不是 ±20N）；σr/σa 因常数退化回退 [0,1]/[0,10]；图例说明要与此一致。
- **高维诚实口径**：卡拉比-丘是 6 维复流形，本服务是 11 维状态向量 + 对角度规，几何等价于 `Σ g_iΔ_i² ≤ 1` 的 11 维椭球；只有 x/y/z 有物理容差权重 (`σr,σr,σa`) → 物理子空间是沿 Z 拉长 20:1 的针状椭球（不是球，也不是 CY 弯曲曲面）；其余 8 维中性 1.0，无容差判据，`confidence` 恒 `null`。回答「参考 CY 看整体」必须说明两者不是同一类几何；呈现方式只能是二维切面 + 平行坐标，不得画/编造不存在的 11D 弯曲几何或 confidence 数值。页面 `#sliceCard` 内的「11 维整体长什么样」说明块保留这层口径。
- **切面缩放坑**：两轴各自按 ±3.5σ 铺满画布，所以屏幕长宽比不代表物理比例（x-z 真实 σ 比 1:20）；图上必须写这句提示，椭圆物理尺寸看标注数值。默认 `A=2(z),B=0(x)`，信息条显示排序后的 `切面 (x, z)`。
- **同维退化切面坑**：两个 `<select>` 若选同一维（如 x×x），同一个 `Δx` 被映射到屏幕 x、y 两轴，等值线会画出同心圆环/椭圆伪影，且切面退化成 `Δx=Δx` 直线、没有面积意义。必须禁止：`selA/selB` 的 `change` 中若值相同就把另一个切到 `(+val+1)%11`；`renderSlice` 开头检测 `ia===ib` 时清画布提示并 `return`，不能画出看似正常的环。验收：控制台设 `slB=slA` 触发 `change`，确认自动换成不同维、`#slInfo` 不再显示 `(x, x)`。
- **平行坐标灰线口径**：灰线不是维度间相关性/因果连线；每条 = 契约轨迹在 1 个采样时刻的完整 11 维状态向量。采样 `step = max(1, floor(2468/70)) = 35` → 71 条；灰线只连轴 0..8（confidence null 断开、轨迹无 cost）。相邻两轴间斜率只表示该时刻两维的相对变化方向；不计算相关系数。画布标题和图例写清「每条灰线=一个时刻，不是相关连线」，用户问“竖轴间连线什么意思/怎么算的”按此答。
- **因果关系表（`#causalBox`）要列真实依赖链，不是画线关系**：t → step → attractor（mod 步取 wps[4]，其余取末点）与障碍排除（mod 排除被搬件、pan 排除整盘）→ x/y/z（plan 分段线性插值）；(x,y,z)+step → `d_min`（盒面距离）→ `Fx/Fy/Fz = unit(xyz−最近盒中心)·min(18, 18·(1−d_min/5mm))`（仅 d_min<5mm）与 `Φ_attract=0.5‖xyz−attractor‖²/50²`、`Φ_repel=Σ0.5(18·max(0,1−d/5mm))²`；`cost=0.5·V_r3+0.3·V_f+0.15·V_s3`（V_r3=(max(0,1−d_min/20))²、V_f=|F|/18、V_s3=min(1,(rot%360)/180)·0.35）。`σr/σa` 是配置常量 → 度规 W → gain/容差 `|e|≤σ`，不产生 x/y/z；`δ=−g⁻¹∇Φ` 经 `rate_cap=2mm/拍` 截断，是输出动作、不在 11 维状态里；`confidence` 无输入恒 null。特别写明：`force_xyz` 是契约几何派生量不是力传感器；`cost`(series `v.total`) 与 debug 的势场 `Φ` 是两个不同量，不能混算。
- **平行坐标标签坑**：11 根轴放长英文名会互相重叠；用短标签 `['x','y','z','t','Fx','Fy','Fz','σr','σa','conf','cost']`，数值标在点旁。axes 窗口窄时先隐藏其他卡截图检查。
- 实现：在 PAGE 既有几何卡 IIFE 内、`render11` 之前新增 `renderSlice(d)` 与 `drawParallel(d)`；`render11` 末尾并行调用它们；`#slA/#slB` 的选项在 `initMf` 用 `d.state_11d.labels` 填好后绑定 `change`；改完 `py_compile` + `systemctl restart zmax-space-8888` + curl 200。验收：console 设 `mfRange.value=40` 并 `dispatchEvent(new Event('input'))`，确认 `#mfPt/#mfInfo/#slInfo` 都变化；再设 `slA=7,slB=8` 触发 `change`，`#slInfo` 应显示 `(sigma_radial, sigma_axial)` 且无 `__ERRLOG`；跑 `tools/space_resource_scan.py` 0 告警后 commit+push。

## 度规椭球推导卡与整体方案文档结构

- **页面按整体方案排**：`#navCard`（阅读顺序）→ `#layers`（层级定位）→ `#mfCard`（安全管道 + 11D 状态）→ `#ellCard`（为什么单位球是椭球）→ `#sliceCard`（二维切面 + 平行坐标 + `#causalBox`）→ `#what`（服务手册）。新增可视化卡要插进这条链并同步改 `#navCard` 锚点（`#layers/#mfCard/#ellCard/#sliceCard/#causalBox/#what`），不要只把卡堆在文末。设计主线写成一句：11 维状态 → 对角度规 g → 单位球（椭球）→ 等势面/切面 → 平行坐标 → 因果 → 接口。
- **`#ellCard` 推导六步**：① 11 维状态 `s=[x,y,z,t,fx,fy,fz,σr,σa,confidence,cost]`，`Δ=s-s_ref`；② 对角度规 `g=diag(1/σr²,1/σr²,1/σa²,1…1)`，`||Δ||²_g=ΔᵀgΔ=Σg_iΔ_i²`；③ 单位球取 `||Δ||²_g≤1` 展开；④ 代入 `σr=0.3, σa=6` 得 `(Δx/0.3)²+(Δy/0.3)²+(Δz/6)²≤1`，半轴 `a_i=1/√g_i=σ_i`，沿 Z 拉长 20:1；⑤ 正定二次型必是椭球，g 有非对角项主轴会旋转、本页对角无旋转；等势面 `V=0.5·ΔᵀgΔ=const` 是同心同比例椭球，切面截出同心椭圆；⑥ 边界：椭球只是度规二次型的几何意义，只有 x/y/z 有物理容差，其余 8 维中性权重 1.0、量纲不同，不能当真实 11 维物理空间，也不是 CY 曲面。
- **三张推导图（`drawEllWhy(d)`，在 `render11` 末尾调用）**：`#ellWhy2d` 左边 XY 圆（0.3×0.3）、右边 XZ **真实 1:20** 针状椭圆 + XY 放大圆；`#ellWhy3d` 3D 真实 20:1 针状椭球 + 横向截面环 + XY 放大圆；`#ellWhyLevel` 等势面同心椭圆热力，图上说明“单位椭圆 V=0.5（虚线）· 半轴比 σr:σa=1:20”，并明确切面里的同心圈就是等势面截线。σ 从 `d.metric.raw_weights[0]/[2]` 反算 `sqrt(1/w)`，不要写死。
- **为什么不是卡拉比-丘曲面/孔洞（必须讲清）**：本页 11D 是平坦 `R¹¹` + 常值对角度规，曲率 0、拓扑是可缩球，等值面必为椭球，没有孔洞；场景障碍盒只是势场排斥区，不是 11D 椭球的拓扑孔洞。CY 是复 3 维（实 6 维）紧致 Ricci 平坦 Kähler 流形，由非线性复代数/几何条件定义，Riemann 曲率与 Hodge/Betti 拓扑循环非平凡（才有“孔洞/把手”）。两者唯一共同点是高维对象用二维切面/投影观察；页面必须说明只借用观察方法，不冒充 CY；真要弯曲/孔洞需要状态依赖的非线性 g(s) 或全局非线性约束曲面。
- **多子图画布坑**：canvas 的 `textAlign`/`font` 是全局状态，一个子图用 `textAlign='center'` 写标题后，切到下一个子图写左对齐页脚前必须显式重置 `g.textAlign='left'`（否则文字以 x=10 为中心画，左半截被裁掉）；每个子图都显式设置对齐与字号，别依赖上一个子图的残留。
- 验收：`py_compile` + restart 8888 + curl 200 + 浏览器 `__ERRLOG` 为空；隐藏其它卡只留 `#ellCard` 截图确认三图文字不重叠/不裁切；拖滑块验证 `#mfPt/#mfInfo/#slInfo` 与推导图同步更新；`tools/space_resource_scan.py` 0 告警后 commit+push。

## 页面文案要求

- `/space/manifold` 开头必须有六张说明卡（改头不动下面的交互卡 id/JS）: 一 这是什么/为什么要有它（问题→三件事→流形/度规/自然梯度用大白话+11维枚举+两套轨迹口径提示）; 二 功能清单表（能力/接口/干什么）; 三 3步 curl 用法; 四 每拍公式+通俗说明+**手算示例**; 五 参数默认/范围 + /correct 返回字段速查; 六 边界与限制（不下发真机/内存重启失效/力矩未用/Z不柔顺/障碍仅432盒/confidence null）。
- 手算示例必须用**页面打开自动跑的那次默认调用**（同 start 765,-163,31→goal 815,-119,15、current 770,-160,68、F 0.1,-0.2,1.8）实测数字，别沿用依赖游标历史的旧数字（旧推导里 index=118 需先推进 476mm 才能复现）; 改前先重跑一遍确认逐位一致（delta -1.7647,-0.9412,0.0005 / V 178.78534）。
- 说明 cost_weight 当前只存不参与计算、max_velocity 只算 duration_s。验证: 改完 restart 8888、node --check 页面 JS、浏览器看 o3 与手算一致 + screenshot 排版。

## 讲解页/交付要求（老倪）

- 必须能让用户「一步一步自己跟着推导」：挑具体一步（如 scene `tasks[2]` 摆盘），给真实 API 返回的数字，按 ①e ②度规/增益 ③修正律 ④力柔顺 ⑤限幅 ⑥能量 ⑦warning ⑧delta 顺序手算，并说明与返回逐位一致；附可直接照抄的 curl 导出命令（scene / constraints / plan / correct / debug state）。
- 图必须自解释：标出 X/Y 轴与单位、刻度数字在轴外（带淡网格）、本步起点（▲ + 坐标）、目标/引力坑（◎ + 坐标 + 虚线连起点）、页脚 i/t/pos/F/d_min；不要只在页脚写「横=Y 竖=X」让用户自己找起点目标。
- 交付前自证：`node --check` 语法 + 浏览器看图与 console 无错 + curl 回读新文案；然后 commit+push。

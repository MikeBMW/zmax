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
- `POST /correct`：
  - 入参：`corridor_id` + `current_pose` + `force_torque`（6 数，算法只用 F[:3]：‖F‖ 过力闸，Fx/Fy 做柔顺，Z 不推；F[3:6] 目前不参与）+ 可选 `law`（natural_gradient 默认 | proportional；别名 natural/metric、prop/iso）/ `lookahead_mm`（0–30，默认 0）/ `reset_cursor`（bool）。
  - 出参核心：`delta_x/y/z`、`warning`（ok | out_of_tolerance | force_over_gate | near_obstacle | converged，可组合）、`is_injected`（‖F‖≤18 且 ‖δ‖>0.01）；诊断：`index, s_mm, target, error_mm, error_norm_mm, V, V_pos, force_n, law, gains_1_over_sigma2, gain_norm, V_euclid, clearance_mm`。
- `GET /debug/state?i=`：单点 11D 状态：`state_11d`（labels: x,y,z,t,fx,fy,fz,sigma_radial,sigma_axial,confidence,cost；每维带 provenance；confidence=null 表示无真值不编数）、`metric`（dim 11，raw_weights=[1/σr²,1/σr²,1/σa²,1×8]，g_diag=g·M，cond，positive_definite）、`potential`（Φ=attract+repel，nearest box/d/F，grad_xyz，natural_grad，descent_dir，step_raw/clipped）、`tolerance_band`（V_tube 截断值 / 未截断值 / in_tolerance / err_mm）、`attractor`。

## 11D 修正公式（与 /correct 逐值对照过）

- 度规 `W = diag(1/σr², 1/σr², 1/σa²)`；归一增益 `gain = W/max(W) = (1, 1, (σr/σa)²)`；σr=0.3, σa=6 → `(1, 1, 0.0025)`（XY 满步，Z 只走 0.25%）。
- `e = target − current`；`natural_gradient`: `d_law = e ⊙ gain`；`proportional`: `d_law = α·e`（默认 α=0.5）。
- 力柔顺：`d_F = (−0.05·Fx, −0.05·Fy, 0)`；`δ = d_law + d_F`，‖δ‖ ≤ rate_cap（2mm/拍）才不截断。
- `V_pos = ½ Σ W_i e_i²`；`V = V_pos + ½(‖F‖/18)²`；`force_n = ‖F[:3]‖`；`is_injected = ‖F‖≤18 且 ‖δ‖>0.01`。
- `warning`：|e_i| > σ_i ⇒ out_of_tolerance；‖F‖ 超 18 ⇒ force_over_gate；clearance 小 ⇒ near_obstacle；‖e‖≤0.5 且小步 ⇒ converged。
- 势场（debug/state 按点）：吸引 `½·‖p−attractor‖²/L²`（L=50mm），斥力 `Σ½(18·max(0,1−d/5mm))²`；最近盒 >5mm 斥力=0。σ 只用于容差判据，步长只受 rate_cap 约束。
- 游标：`/correct` 的参考点不是全局最近点，是沿弧长单调推进的游标（窗口 cur−1..cur+5，单拍前探 ≤20mm）。要推到远处必须沿轨迹每 1mm 插值喂位姿；直接跳喂未来点会让游标卡住/因同 XY 折返段（下插→抬起）重复点打平而退回。真实连续运动每拍位移 << 4mm，不会触发。

## 场景契约轨迹 vs /plan 管道：同一点的「两种口径」不能混

- 0 号场景契约的 `trajectory_stream` 是 plan.json 烘好的 74 步轨迹（5Hz）；`/plan` 现算的是六航点管道（从 start 先上升）。同一位姿喂两边，参考目标和修正律都不同：
  - `/debug/state?i=` 的 `potential.gradient_xyz` 是 Φ 的梯度；`natural_grad_xyz` 是 `∇Φ` 方向，`descent_xyz` 才是下降方向 `−g⁻¹∇Φ`（g 含 σa，ginv_z 大 ⇒ 吸引项在下方时步长几乎纯 −Z）；
  - `/correct` 的 `d_law = e ⊙ gain`（gain_z=0.0025），target 是管道游标参考点。当前点在 start 正下方而管道先上升时，e 只剩 +Z、XY=0 ⇒ δ 是极小的 +Z（实测该 pose 喂六航点 corridor 得 (0, 0, +0.1546)mm，而 debug 同点是 −0.6122mm/拍，均未触 rate_cap）。
- 回答「这一刻输出是什么」必须先问/说清口径：图上白点=契约轨迹（debug/state）；/correct 是另一条管道。不要把「径向大→主要走 XY、Z 几乎不动」套到任意点——它只成立于 XY 误差占主导时（轮到 z 误差占主导就只剩 gain_z 的极小步）。
- 自证口径：`/correct` 的 `delta` 必须能被 `error_mm × gain_norm`（+力柔顺项）手算复现；`/debug/state` 的 `step_clipped_mm = min(step_raw_mm, 2mm)`。

## 讲解页/交付要求（老倪）

- 必须能让用户「一步一步自己跟着推导」：挑具体一步（如 scene `tasks[2]` 摆盘），给真实 API 返回的数字，按 ①e ②度规/增益 ③修正律 ④力柔顺 ⑤限幅 ⑥能量 ⑦warning ⑧delta 顺序手算，并说明与返回逐位一致；附可直接照抄的 curl 导出命令（scene / constraints / plan / correct / debug state）。
- 图必须自解释：标出 X/Y 轴与单位、刻度数字在轴外（带淡网格）、本步起点（▲ + 坐标）、目标/引力坑（◎ + 坐标 + 虚线连起点）、页脚 i/t/pos/F/d_min；不要只在页脚写「横=Y 竖=X」让用户自己找起点目标。
- 交付前自证：`node --check` 语法 + 浏览器看图与 console 无错 + curl 回读新文案；然后 commit+push。

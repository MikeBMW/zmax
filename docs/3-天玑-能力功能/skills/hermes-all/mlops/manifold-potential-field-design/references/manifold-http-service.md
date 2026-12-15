# 11D 流形引擎 HTTP 微服务 (8888 /space/manifold) —— 口径 · 手算 · 导出

真源: `tools/space_manifold_service.py` (PAGE 常量 + dispatch + 内存 `_CFG`/`_COR`)。
挂载: `tools/space_server.py --port 8888` (unit `zmax-space-8888`) —— 页面与 API 同一个进程,
页面是 `import space_manifold_service` 取 `PAGE`, **改源文件不会改已服务中的页面, 必须 restart 该 unit**。

## 四个端点
```
GET  /space/manifold/api/v1/manifold/scene        统一场景契约 (~409KB): meta / static_terrain{geometry,obstacles} / dynamic_schedule{tasks} / trajectory_stream{points}
POST .../constraints  {task_id, sigma_radial, sigma_axial, cost_weight, max_velocity}  -> config_id
POST .../plan         {config_id, start_pose, goal_pose} -> corridor_id, metrics, trajectory[], how
POST .../correct      {corridor_id, current_pose, force_torque[6], law?, lookahead_mm?} -> delta_x/y/z …
GET  .../status · .../scene/summary · .../debug/state?i=<点序号>
```

## /correct 每拍计算链 (默认 σr=0.3mm, σa=6mm, rate_cap=2mm/拍, F_gate=18N, α=0.5, admittance=0.05)
1. **参考点**: 弧长游标单调前进 (只在前向窗口 [cur−1, cur+5] 找最近点; 4mm/点 ⇒ 一拍最多前探 20mm); `target = 游标点 + lookahead_mm` (默认 0, 夹 0~30)
2. `e = target − current` [mm]
3. `W = (1/σr², 1/σr², 1/σa²) = (11.111, 11.111, 0.0278)`; 归一增益 `W/max(W) = (1, 1, 0.0025)` (σr/σa 的平方)
4. 修正律 (`law`):
   - `natural_gradient` (默认): `δ_law = e ⊙ (W/max W)` —— −g⁻¹∇V 按最大权重归一化, 各向异性靠这个归一系数
   - `proportional`: `δ_law = 0.5·e` (各向同性, Z 也照修; 插装类用这条)
5. 力柔顺: `δ += (−0.05·Fx, −0.05·Fy, 0)` (每 1N 退让 0.05mm, Z 不推)
6. 限幅: `‖δ‖ > 2mm/拍 ⇒ δ ← 2·δ/‖δ‖`
7. 能量: `V = ½Σ W_i·e_i² + ½(‖F‖/18)²`
8. 判定: `is_injected = (‖F‖ ≤ 18N) 且 (‖δ‖ > 0.01mm)`; warning 可组合: `near_obstacle`(净空<20mm) / `force_over_gate`(‖F‖>18N) / `out_of_tolerance`(|e_xy|>σr 或 |e_z|>σa) / `converged`(‖e‖<0.5mm)
9. 返回字段: delta_x/y/z · is_injected · warning · index · s_mm · target · error_mm · error_norm_mm · V · V_pos · force_n · law · gains_1_over_sigma2 · gain_norm · clearance_mm

**σ 是容差盒不是步长** —— 步长只受 rate_cap 管; 拿 σ 当步长会让 5mm 偏差要十几二十拍才收。

## 输入/输出精确口径 (用户会逐项对照)
- 先 `/constraints` 配 σr/σa/cost_weight/max_velocity → `config_id`；管道记住它的 cfg，`/correct` 每拍**不传 σ**。
- `/plan` 入参 = config_id + start_pose + goal_pose（起点/终点）→ corridor_id（=管道 ID）+ trajectory + how。
- `/correct` 必需：corridor_id + current_pose（只用 x/y/z）+ force_torque[6]；可选：law（natural_gradient 默认 / proportional，另认 natural/metric、prop/iso 别名）· lookahead_mm（0~30 默认 0）· reset_cursor。
- 六维力只用前 3 维：力闸 `‖F[:3]‖ ≤ 18N`；柔顺只用 Fx,Fy（Z 不推）；**Fz 与力矩 F[3:6] 目前不参与计算** —— 被问要如实说，别把六维说成全用上了。
- 输出核心：delta_x/y/z + warning + is_injected；其余是留证中间量（target/error_mm/error_norm_mm/V/V_pos/force_n/law/gains_1_over_sigma2/gain_norm/V_euclid/clearance_mm/index/s_mm）。

## 两套轨迹口径别混 (用户会拿页面上某个时刻来对)
- 0 号场景契约 `trajectory_stream` 是 plan.json 烘好的 74 步轨迹 @5Hz（点 i，t=i/5）：图上白点/时间游标走这套，每点引擎量走 `/debug/state?i=`。
- `/plan` 现算的 6 航点管道（corridor_id）是另一条路，`/correct` 每拍走这套。两套用同一势场/度规/限幅公式，但路径不同 —— **回答「某时刻输入输出」先讲清是哪一套**，不要把 /correct 的 delta 硬贴到契约点 i 上。
- 契约点 `force_xyz` 是几何势场斥力不是力传感器；`dmin` 口径：契约 `points[].dmin` **排除正在搬的那件模块**（下降取件时页脚 d_min 是 156mm 级），debug `_box_dist` 是**全部盒面**（含模块 z=26~36 高度，给 17mm 级）；两者都 >gate 5mm 时斥力=0、F=0，别当成矛盾。

## 时间游标 t ↔ 点序号 i
- 5Hz：`i = round(t*5.0)`（t=5.20 → i=26，t=5.204）。画布页脚要带 `i=`，debug 卡写一句 t↔i 换算，用户才不用自己数点；`/debug/state?i=26` 的 11D 向量/Φ/∇Φ/step_clipped/tolerance_band 就是图上该点的引擎输出。

## 前端转发丢 query 的坑 (space_server → manifold dispatch)
- 症状：`/space/manifold/api/v1/manifold/debug/state?i=26` 返回的 point_index 永远是默认 1184（i 填啥都一样），页面/手工都以为「点了没反应」。
- 原因：`space_server` 用 `urlparse(self.path).path` 取 p，转发时 `sub = p.split("/manifold",1)[1]` 只留路径，**query 丢了**；而 handler 是从 path 串里 `?` 后解析参数。
- 修法：GET/POST 两处拼回 query（do_GET 有 `u=urlparse(self.path)` 就 `sub += "?"+u.query`；do_POST 用单独的 `_uq = urlparse(self.path).query` 拼上）。
- 验收：同端点 `?i=26` / `?i=0` / `?i=2467` 必须回不同 point_index；改完必须 restart `zmax-space-8888`（页面与 API 同进程），再 curl 页面 grep 新文案。

## 游标与喂法 (做示例/测试最容易对不上数的点)
- 规划管道含「下插→抬起」同 XY 往返 (hairpin): 同一 z 坐标会出现两次。游标只在 cur−1..cur+5 窗口里找最近点, **喂大步/跳点会锁到上行分支的同坐标点, 游标一路往回跳到 0** (表现为 index 卡在小数字、delta 一直朝起点)。
- 正解: 沿弧长按 ~1mm 细步喂 (对 trajectory 的 (s,x,y,z) 插值, s 递增), 游标才会单调走到目标段; 525mm 管道约 476 拍。也可以先 `reset_cursor:true` 从 0 起走。
- 返回的 `trajectory[]` 是展示抽样 (~4.17mm/点), **内部 dense 采样更细**, 所以返回 `target` 可能是 s 上的插值点 (与 trajectory[i] 差 ~1mm 级) —— 对答案用返回的 target, 别拿 trajectory[i] 当 target。

## 摆盘场景契约字段
- `dynamic_schedule.tasks[i]`: `{step_id, kind(tray/pan/mod), phase(load/unload), t_start, t_end, rot_deg, start{x,y,z}, attractor{x,y,z}}`; attractor = 引力坑; rot_deg→四元数取虚部当朝向
- `static_terrain.obstacles`: 模块盒 (center, half_size Minkowski 半尺寸) → 排斥山 (典型 432 个); 净空 = 到盒面最短距离, 封顶 `env_mm=20`
- `trajectory_stream.points`: `pos / step_id / force_normal / force_xyz / dmin / color_hint`; `force_normal = 18·(1 − d/5mm)` 上限 18N —— **几何势场斥力, 不是力传感器**
- 能量口径: `V = 0.5·V_R3 + 0.3·V_F + 0.15·V_S3 (+V_T+V_C)`
- meta 典型: 74 步 / 2468 点 @5Hz / 496s / UPH 435.2; `how.waypoints` = start+up(50) → start(pick) → start+up(lift) → goal+up(over) → goal(place) → goal+up(retreat), 4mm 采样, corridor 缓存 1800s

## /debug/state 的 11D 解读
- `state_11d.labels`: x,y,z,t,fx,fy,fz,sigma_radial,sigma_axial,confidence,cost
- `provenance`: 每维标 `measured:plan / derived:geometry / configured:constraints / absent / derived:cost` —— null 就是缺真值, 不补数
- `metric`: dim=11 diag; `raw_weights=[11.1111,11.1111,0.0278,1×8]`; `g = M·G` (det G=1); `cond=400` (= σa/σr 的平方 400); 只有 xyz 三维有物理容差
- `potential`: `phi = phi_attract + phi_repel`; `nearest_box{id,d_mm,force_n}`; `gradient_xyz`(∇Φ); `natural_grad_full11`(−g⁻¹∇Φ, 轴向因 σa 松而数值极大); `step_raw_mm → step_clipped_mm(2.0)`; `descent_dir`
- `tolerance_band`: `V_tube` / `in_tolerance` / `err_mm`

## 给用户做「一步一步推导」示例的配方 (他的验收口径: 真实数字、能自己跟着算)
1. 从 `scene.dynamic_schedule.tasks[k]` 取真一步 (有 start/attractor, 不要编坐标)
2. `/constraints` → `/plan` 记下 `config_id / corridor_id / metrics{length_mm,n_points,min_clearance_mm,pass} / waypoints`
3. 细步喂 `/correct` 把游标推到目标段, 记 `index / s_mm / target`
4. 选一拍带误差的: `current = target − e` (e 取 |e_xy|>σr 的数), F 给 6 维小力; 同拍跑 `natural_gradient` 与 `proportional` 两条律做对照
5. 手算链逐项列出: e → W/gain → δ_law → δ_F → δ → ‖δ‖/限幅 → V_pos/V → warning/injected, 并与返回 JSON 逐位对上
6. 导出命令写全 (`BASE=...; curl -s $BASE/scene -o scene.json` …), `CFG`/`CID` 用 `python3 -c 'json.load(open(...))[...]'` 从 JSON 取 —— **不要写死 `cfg_002`/`cor_xxx` 这类每次自增的号**
7. 页面呈现: ①「方案描述·计算过程」卡 (每拍 9 步公式 + 常量) ②「一步一步推导示例」卡 (真实数字手算 + 返回 JSON + 11D debug 解读 + 返回字段速查表)
8. 改页面 = 改 `tools/space_manifold_service.py` 的 `PAGE = r"""…"""` → 离线 `python3 -c "import space_manifold_service as M; h=M.page_html().decode(); print('<新标记>' in h)"` → `sudo systemctl restart zmax-space-8888` → `curl -s …/space/manifold | grep -c '<新标记>'` ≥1 且 `/status` 200
9. 判「服务跑的是不是新版」（用户问「现在有更新么」）：`git log --oneline -- tools/space_manifold_service.py` 看最新改动 + 同输入实调 `/correct` 两条律（natural_gradient 与 proportional 输出应不同；相同即跑着旧版或只改了源码没重启）→ 给结论时把「有更新 / 默认律是什么 / 实调两条律数值」一起报。

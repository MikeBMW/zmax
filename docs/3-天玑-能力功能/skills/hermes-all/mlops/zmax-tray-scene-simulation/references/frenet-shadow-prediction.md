# 影子模式 · Bishop 6Δ 预测对账 (7盘实盘, 0 GPU)

## 形态
- 独立小 worker 只读 `/space/tray/scene/arm_state.json` 的 `page` 字段：
  `page.R/L={tcp, rpy_deg, quat_wxyz, mouth, tool_axis}`, `page.ts`(ms, ~4Hz 变), `page.busy`, `page.action`, `page.wp`。不写控制状态。
  实测 41MB RSS / ~1.4% CPU / 0 GPU。`rpy_to_R(*np.radians(rpy_deg))` 与 `quat_wxyz` 同向 (差 7e-5)。
- 权重零 torch 化：一次性把 `intact_frenet.pt` 的 state_dict 逐层存 npz (+mu/sd + `dt_train`)，numpy 复刻前向(GELU 用 `math.erf` 精确式)，
  **必须逐样本与 torch 比对** (实测 max diff 1.4e-5) 再上线。
- 后台常驻：`terminal(background=true, persist_on_release=true, command="bash -c 'while true; do python3 tools/xxx.py; sleep 2; done'")`。
  杀 worker 不要 `pkill -f <脚本名>`：会匹配到命令行里含同名子串的当前 shell/父循环，整条链死；
  用 `ps -eo pid,cmd | awk '$2 ~ /python3$/ && $3=="tools/xxx.py"{print $1}'` 取 pid 只 kill python，父循环拉起新版本。

## 口径 (对接训练)
- 训练 1 拍 = 真机帧间隔 `dt_train`(从训练轨迹中位帧间隔算出)；场景页心跳 ~0.26s ≈ 3×训练拍。
  输入 `prev_train = Δ*(dt_train/dt_prev)`；模型输出 Δ 乘 `dt/dt_train` 再与实测下一拍比。
- 必须同时算 zero / last_prev 基线，同口径：axial=mean|Δs|, radial=mean(|ΔdN|,|ΔdB|), rot=deg mean|Δω|。
  模型输给 zero 就如实报，不挑窗口。
- 参考线口径決定一切：训练中心线 = **平滑后的真实轨迹**；在线 `corridor.json` 是避障规划路径，与轨迹径向差几十~百 mm → 状态 OOD、样本被拒。
  两类结果分开报：「在线安全通道口径」vs「同口径(实采轨迹平滑中心线)」。
- 离线同口径重放：`CorridorFrame(_smooth(P,k), step=4) → project(s_hint 单调 cursor, window=30) → Δ → |Δs|<=30 & max|Δω|<=1.2 过滤 → prev 规则同 build_dataset`。
  4Hz 实盘额外注意：1) 切段用速度阈值 `jump > 1500*dt + 10` (固定 60mm 会把每步切碎)；
  2) 只留单程段 (全局最近投影 s 单调、|dN|/|dB| 小)；翻面/来回多程段投影崩(s 折返→0, dN 上百) 要剔除。

## 在线 worker 的必踩坑
1. `prev` 链死锁：第一拍无 prev，若把「算 Δ」绑在 prev 存在上 → prev 永远 None、`n_samples=0`。
   正确：只要 last_abs 存在且 `0.03<=dt<=0.7` 就算 act_delta，prev 缺失用零向量。
2. 静止拍必须 `last_ts=ts` 并清 prev/pending；否则 gap 累积触发重建→每拍重置、永远无样本。
3. `CorridorFrame.to_pose(s, d_T, d_N, d_B, omega)` 第 2 位是 d_T；漏写 0.0 会把 omega 数组当 d_B → `float(array)` TypeError。
4. 走廊刷新条件只放「无通道 / ring 变 / TTL(60s)」，不要放 `gap>1.5s` (短暂静止就误重置)。
5. 在线滤波：只有 `0.005L<=s<=0.995L && |dN|,|dB|<=40` 且 |Δs|<=30、max|Δω|<=1.2 的拍才计数；
   通道建不出来(源盘不在)时先等看到落位点，用无 flow 的点行通道兜底建一次。

## 安全通道接口 (`/space/tray/scene/corridor.json`)
- `?side=R&flow=feed&ring=red` → `{ok, path[], path_s[], path_d[], wps[], source, target, metrics{length_mm,min_clearance_mm}}`，~90ms。
- `flow=feed` 依赖灰桌上有该色源盘；没有就 `ok:false, err:"后灰桌没有 绿 拉环源盘"`；带 `&from=x,y,z&to=x,y,z` 也仍校验源盘。
- 去掉 `flow` 用 `?side=&from=x,y,z&to=x,y,z` 是**纯点行通道**，不依赖源盘 (绿翻面 / 源盘被搬走时兜底)。
- 当前臂取/放点：`wp.side==arm && wp.name(wp.wp_name) 含 pick/place` → `wp.xyz - (0,0,5)` (吸点→模块中心)。
  `wp.tag` 与 `wp.name/wp.side/wp.xyz` 可能来自不同臂，不能混用。

## 页面生效条件
- `space_model_page.py` 的 PAGE 在 8888 启动时缓存 → 改 `/space/model/intact` 模板必须**重启 8888**(须者倪点名)；
  场景页 `space_tray_scene_page.py` 按 mtime 热加载，但用户刷新才可见 (7 盘跑着时不要让人刷新)。
- 数据落 `reports/frenet_shadow_live.json` / `frenet_shadow_traj_*.jsonl` / `frenet_shadow_eval.json`，经 `/space/reports/...` 可取。

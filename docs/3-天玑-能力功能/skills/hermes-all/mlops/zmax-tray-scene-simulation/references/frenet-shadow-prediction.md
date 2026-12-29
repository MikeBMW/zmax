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

## TCP 口径统一到吸嘴端（否则通道与 TCP 永远差 81.6/95.6mm）
- `arm_state.page.R/L` 的 `tcp` 是 `urdfFK tool1` 法兰；`corridor.json` 的安全通道路径/waypoint 画在吸嘴端/工件中心。两者差：`tip = flange + R[:,2]*abs(mouth)`（R=81.6、L=95.6mm；`R[:,2]` 即 `tool_axis`，静止时 R 法兰 z=141.58 → tip z≈60 与 `retreatRed` 对齐）。姿态倾斜时偏移沿 `tool_axis` 投影，XY 也会偏几十 mm，不能用“只差 Z”近似。
- 统一点：① 预测接口/页面 Bishop HUD 传 `tcp=tip`、箭头起点画在 tip；② 影子 worker 用 `arm_state` 的 `tcp+tool_axis*mouth` 算 state/投影，但原始 `frenet_shadow_traj_*.jsonl` 仍记录**法兰** `p`+`rpy`，以便随时重算；③ 数据加载 `P = P + R[:,:,2]*mouth`（按每行 side 取 mouth；base 轨迹默认 R 81.6），训练/5折/实时同口径。页面 `arm.tcp` 仍留作 IK/控制，不要改控制语义。
- 顺带：显示臂 IK 余差 `mv.right.pe/gap` 必须 <0.5mm；`_corrPieceStart` 按当前件 `from/to` 刷新，不能停在默认通道。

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
- `flow=feed` 依赖灰桌上有该色源盘；没有且未给显式起点就 `ok:false, err:"后灰桌没有 绿 拉环源盘"`。**给了显式 `&from=x,y,z&to=x,y,z` 时跳过源盘校验**：绿翻面阶段灰桌没有绿源盘也能用显式件起点出翻面路径（实测 R/L 均返回路径）；无显式点仍走纯点行通道 `?side=&from&to` 兜底。
- 去掉 `flow` 用 `?side=&from=x,y,z&to=x,y,z` 是**纯点行通道**，不依赖源盘 (绿翻面 / 源盘被搬走时兜底)。
- 当前臂取/放点：`wp.side==arm && wp.name(wp.wp_name) 含 pick/place` → `wp.xyz - (0,0,5)` (吸点→模块中心)。
  `wp.tag` 与 `wp.name/wp.side/wp.xyz` 可能来自不同臂，不能混用。

## 无重启热更在役 INTACT 服务（不打断 8888 在跑流程）
- 在 `space_tray_scene_page.py` 末尾放仅本地 flag 触发的热更块：读 `zmax_data/run/hot_reload_intact_lora.flag` → 用 `ast` 从 `tools/intact_model_service.py` 取 `_chain_lora`/`_chain_frenet` 的 `FunctionDef`，`exec` 进运行中模块的 `__dict__` 并按名覆盖原函数（**不要整模块 reload/exec**，会重置 `_ST` 已加载模型状态）；`do_POST` 在请求时按模块全局名查找，所以新函数立即生效。成功写 `.done`、失败写 `.err`，改完回读接口字段（`applied:true` / `meta.r=16` / `node:VEH.5.437`）才算生效。
- ⚠️ 场景页按 `_SRC_MTIME` 热加载：**服务刚重启后的第一次页面请求只记录基准 mtime（prev=None）不 reload**；scp/改文件后若第一次请求没触发（flag 仍在），`touch` 页面文件再请求一次即生效（`page=200` 后查 `.done`）。
- `_chain_lora` 适配新权重：优先取 `zmax_data/stable-wm-cache/checkpoints/intact_scene_vit_r/meta.json`（最新/主指针），缺才回退旧 lora2；`applied` 判定要同时看 `INTACT_POLICY` 指向权重目录存在，`applied_to_runtime` 写清 policy 路径。同步更新 `zmax_data/state_space_hooks.json` 的 VEH.5.437 `note` 与 `flows/state_space_obs.json` / `data/.../sources/canvas/state_space_obs.json` 的节点描述，避免页面仍显示旧 r=8 口径。
- 改完逐节点回读：`/space/model/api/intact/chain/{lora,frenet}`、`/space/state-space`（200）、`/space/manifold/api/v1/manifold/status`（200；`/health` 可能是 404 旧路径，不代表 5.435 坏）。

## 页面生效条件
- `space_model_page.py` 的 PAGE 在 8888 进程里缓存；正常改它要重启 8888，但**7盘跑着时不要重启**（会断在途流程）。可借 8888 已有的场景页 mtime 热加载做无重启换模块：临时在 `space_tray_scene_page.py` 顶层加 `importlib.reload(space_model_page)` + `importlib.reload(intact_frenet_predict)`（异常吞掉）→ scp → `curl` 一次场景页触发 reload → `curl /space/model/intact | grep <本次新增唯一标记>` 确认已换 → 删掉临时块再 scp → 再 `curl` 一次场景页触发回正常版本。用户只需 Ctrl+Shift+R；模块级缓存（如 `_LAST_PRED`）reload 会重置，无状态接口安全。
- 场景页 `space_tray_scene_page.py` 按 mtime 热加载，但用户刷新才可见 (7 盘跑着时不要让人刷新)。
- 数据落 `reports/frenet_shadow_live.json` / `frenet_shadow_traj_*.jsonl` / `frenet_shadow_eval.json`，经 `/space/reports/...` 可取。

## 按需只读预测接口（页面 Bishop 面板用）
- `tools/intact_frenet_predict.py` + `POST /space/tray/scene/intact_frenet`（纯 numpy，零 GPU，不驱动）：页面每步发 `{side,tcp[3],rpy_deg[3],ring}`，服务端取 `corridor.json?side&flow=feed&ring` 建 `CorridorFrame`，`project()` 得 state=`[s/L,dN,dB,ωN,ωB,ωT]`，prev 缺省用上一拍预测（或请求里传 6 维 prev），返回 `pred=(Δs,ΔdN,ΔdB,ΔωN,ΔωB,ΔωT)`（每拍增量 mm/rad）、`dt_train`(0.08s)、`vel=[v_T,v_N,v_B mm/s, ω_N,ω_B,ω_T rad/s]`（=pred/dt_train）、`T/N/B` 轴、`pred_tcp = tcp + R_Bishop@[Δs,ΔdN,ΔdB]`、`state`、`oob`、`ms`。
- 需同步 `reports/intact_frenet_np.npz`（由 `intact_frenet.pt` 导出，含 mu/sd 与 dt_train）；缺失时接口报错。
- 臂当前不在 red 通道内时 `|dN|/|dB|>40` 会标 `oob:true` 且预测 Δ 很大，这是 OOD 影子观测不是崩溃；正常取放通道内才合理。
- **命名红线**：`/space/tray/scene/intact_action` 是 `intact_scene_vit_r` 图像条件关节动作头（dq6，J1~J6，驱动 Three.js）；`intact_frenet` 才是 Bishop 6Δ，且门槛未过只可显示、绝不允许驱动机械臂。页面上两块必须分开标注，不能把 dq6 叫「INTACT 预测 Bishop」。

## 速度口径（用户要的是 Bishop 标架速度，不是每拍 Δ）
- 模型训练目标是固定拍 Δ（训练帧中位间隔 `dt_train=0.08s`，未逐帧除 dt）；界面不要把 `Δs/ΔdN/ΔdB`（mm）直接叫速度或只显示 mm/rad。主显示 `v_T(切向)/v_N(法向)/v_B(副法向) mm/s` 与 `ω_N/ω_B/ω_T rad/s`（=Δ/0.08s），每拍 Δ 放次行并标 `(0.08s)`。
- 固定 dt 下 Δ 与速度只差常数倍（目标标准化后等价）；若真实逐帧 dt 变化或要真正的速度模型，需用每帧 `t` 做 `Δ/dt_i` 目标重建数据、重训并重新过门槛，不能口头把 Δ 改名。

## 场景页：INTACT J1~J6 与 Bishop 渲染分开
- 用户要“停 action J1~J6、正常 7 盘摆盘、只把 Bishop 渲染到画面”时：把 `bIntact` 只做 Bishop 渲染开关（默认 on），绝不调用 `__INTACT_LOOP_DRIVE` / `/space/tray/scene/intact_action`；旧的客户端 INTACT 循环可发 `POST /space/state-space/runtime/stop {"abort_scene":true}`（提交 cmd `action=stop`，页面 `action==='stop'` 会调 `window.__INTACT_STOP`）停掉。
- Bishop 渲染独立于 INTACT：绿色箭头/球/环 + 左下 HUD；只对过去 1.5s 内移动 >1.2mm 的 R/L 臂请求 `/space/tray/scene/intact_frenet`（静止显示“静止”，不画箭头）；ring 由 stat 文本中 绿/翻面 决定，green 500 时回退 red；箭头显示长度上限 160mm 只限可视化，HUD 仍报真实 Δ/速度。
- 3D 箭头真正画出来必须让顶层 `draw()` 调 `window.__BISHOP_VIZ_FRAME`（函数定义在 IIFE 内，顶层 `typeof _bishopVizFrame` 是 undefined）；`window.__BISHOP_VIZ_POLL` 可手动触发验证；被动页 `__SCENE_PASSIVE` 的 draw 会提前 return，验证 HUD 可用副页、验证 3D 必须手动调 frame 或看活动页。
- INTACT 闭环若 6 拍就停并报 `INTACT 参考周期已执行完 (6 关键帧) 仍未落槽`：bridge `hold_ref=True` 在 cycle_done 抛错。修复是 `intact_scene_action` 接收 `next_cycle`，在 align 重置时选下一个 approach 周期；页面 `intactDriveLoop` 捕获该错误、置 needReset，下轮 `_intactStep(..., firstStep=true, hint={next_cycle:true})` 自动续跑（实测跨过 6 拍连续到 13 步）。

## /space/model/intact 页：历史动画 vs 实时实际预测
- `Bishop 动画加载失败: SyntaxError: Unexpected token 'o', "not found" is not valid JSON` 根因：aibox 缺 `reports/frenet_anim.json`，`/space/reports/...` 404 返回纯文本 `not found`，页面直接 `r.json()`。同步 `reports/frenet_anim.json` / `frenet_shadow_live.json` / `frenet_shadow_eval.json`；所有 reports fetch 先 `await r.text()` 再 try `JSON.parse`，404 只显示“数据不可用 (HTTP 404)”不抛语法错。
- 页面加实时区块：每 1s GET `/space/tray/scene/arm_state`（`page.R/L{tcp,rpy_deg}`、`page.client/ts/busy/action`）→ POST `/space/tray/scene/intact_frenet` 得当前实际 Δ/vel；显示 client、状态时间、帧龄、OOD、预测 TCP 与 T/N/B 轴。它与“历史最佳窗口动画”分开标；静止/通道外时 OOD 和大 Δ 是实际值，7 盘运动时刷新。
- 改 `space_model_page.py` 的 PAGE 正常需重启 8888；7盘在跑时按上面「页面生效条件」的热加载法换模块，不重启不中断流程。页面新增实时真值/误差要同时热加载 `intact_frenet_predict.py`。

## 实时真值 + 误差对账（Bishop 实时预测区）
- 页面每个新 `page.ts` 采样（~350ms；同一 ts 不重复算）带上一拍 `prev_tcp/prev_rpy_deg/prev_pred/prev_sample_t` 与当前 `tcp/rpy_deg/sample_t` 调 `POST /space/tray/scene/intact_frenet`；服务端用同一个 `CorridorFrame` 投影：prev `project(s_hint=None)`、current `project(s_hint=prev_s, window=800)`，`act = abs_cur - abs_prev`，`act_vel = act/dt`。返回 `truth`：`act_delta/act_beat/act_vel/pred_prev/pred_vel/err/err_zero/world_err_mm/world_err_zero_mm/prev_tcp/now_tcp`。
- 🔴 **误差按每拍 0.08s 归一，不按长窗口外推预测**：`act_beat = act * (dt_train/dt)`，`res = prev_pred - act_beat`；`axial=|e_s|`、`radial=mean(|e_dN|,|e_dB|)`、`rot=deg(mean|eω|)`；世界位移误差 = `||R0_Bishop@prev_pred[:3] - (now_tcp-prev_tcp)*(dt_train/dt)||`；zero 基线用预测=0 同口径。不要把 `prev_pred` 乘 `dt/dt_train` 再与整段 `act` 比：页面被浏览器节流到 1~2s 时预测和误差会被外推十几倍，模型看起来被冤枉地更差；归一化真值才与训练目标同口径。
- 🔴 **位移 <1mm 判静止，不算误差**，只显示「静止/微动 (dt.. 位移 ..mm <1mm)」；否则静止/通道外 OOD 的大预测会产生巨大假误差混进实时读数。
- 🔴 **页面只画滚动误差曲线，不显示逐拍真值数字**：把真值 Δ/真值速度/每拍归一真值/模型误差/zero 基线逐拍列成多行文本 + 青色真值箭头，用户会说「都看花眼了，跳来跳去，把真值删掉」。实时预测区删掉 `★ 真值...` 文本与青色真值箭头；每次运动拍对账只把 `world_err_mm` 写进内存序列，画最近 **60s 滚动**曲线：横轴 `-60s…现在`、纵轴每拍位置误差 mm（单一单位，避免 mm/deg 混轴）、R 橙 / L 绿两条线 + 最新值；静止/位移<1mm 的拍不入图，无样本显示「等待有效运动样本」。`truth` 仍由接口返回供诊断/报告，不在页面渲染；shadow 区块保留聚合指标即可。实测真轨迹 pair `dt=0.245s`：`truth.ok=true`，model err 109.2/98.1/20.4° vs zero 76.7/40.4/6.2°（只用于内部对账与评估报告）。

## v2 残差/速度口径与 5 折门槛
- 残差模型 `delta = prev + head_res`，旋转可锚定：`delta[:3]=prev[:3]+res[:3]`，`delta[3:]=rot_keep*prev[3:]+rot_res*res[3:]`（默认 `rot_keep` 常配 0）。**predictor 与 worker 必须对 residual/direct 都执行同一旋转组合**；把旋转组合写在 `if residual` 分支里会导致训练评估 7mm、在线误差百 mm（direct 模型完全没套锚定/口径不一致）。
- 训练输出 npz 同时存 `residual` 和 `dt_train`；`intact_frenet_predict.py` 与 `frenet_shadow_worker.py` 都按 npz 的 `residual` 标志复原前向，导出后先逐样本与 torch 对账 max diff（<1e-4）再上线。
- 评估固定报 `intact_frenet/zero/mean/last_prev` 四行同 split 的 axial/radial/rot 与 v_T/v_N；**法向零基线很强**（normal Δ 接近零噪声），不要用严格 `radial < zero` 一刀切拒绝：通过门槛应 `axial<zero && axial<last_prev && radial<=zero*1.10 && radial<last_prev && rot<=last_prev*1.05`，报告仍如实写 radial 是否优于 zero；未过门槛 `drives_robot:false`，不替换在役权重。
- 过门槛才 `train full` 并原子替换 `reports/intact_frenet.pt` 与 `intact_frenet_np.npz`（先备份）；影子 worker 已按 npz mtime 热重载，promote 后无需重启 8888。
- 🔴 **换模型/锁模型前先停掉自动训练**：夜训结束看到 `overnight_status.json` 为 `promoted` 只是那一轮结果；`zmax-frenet-overnight.service`（daemon 或 cron）仍会按 `Restart=always`/定时触发下一轮并覆盖在役权重。用户说「替换模型/锁定模型」时顺序：`systemctl stop + disable` 自动训练 → 杀掉在途 `frenet_overnight_once.py` / `train_intact_frenet_v2.py`（按 pid 或 `[f]renet...` 方括号匹配，勿 `pkill -f` 撞自己）→ 复核 `intact_frenet.pt` / `intact_frenet_np.npz` 的 mtime+大小不再变化 → `systemctl restart zmax-frenet-shadow.service` 让影子 worker 重载新 npz → 保持 8888 不动。
- 🔴 **证明 8888 预测器真的换上了新 npz，要用确定性请求**：`intact_frenet_predict` 在请求未带 `prev` 时默认用 `_LAST_PRED` 作上一拍，同一 payload 连打两次 `pred` 会不同（不是模型没换）。验证方式：payload 显式带 `"prev":[0,0,0,0,0,0]` 调 `/space/tray/scene/intact_frenet`，再在同一台机上用同一 payload 起一个 fresh `intact_frenet_predict.predict()` 子进程；两者 `pred` 逐位一致 ⇒ 8888 已通过 `_model()` 的 npz mtime 热加载新权重。若不等，先查 npz mtime 是否晚于请求时间，再决定是否重启承载服务。
- 通宵汇报脚本 `tools/feishu_overnight_report.py` 的 `--loop` 是整数参数（常驻要写 `--loop 1 --interval 1800`），只写 `--loop` 会 argparse 立即退出；后台启动后要 `pgrep -af` + 看日志确认进程真在，不能只看“started”。

## 训练损失口径（`tools/train_intact_frenet.py`）
- 数据/标准化：5 折按 block=25 帧轮换；只用 train 折统计 `mu_g/sd_g`（state/obs 同理）；`tgt_n=(tgt-mu_g)/sd_g`，`prev` 同尺度标准化；样本 obs=`state(s/L,dN,dB,ω)+prev Δ`（14D），target 不进输入。
- 度规权重 `W=diag(1/σa²,1/σr²,1/σr²,1,1,1)`，`σa=6mm, σr=0.3mm`；`WN=W*sd_g²` 换到标准化空间；`L_f=mean(WN*(delta_pred-tgt_n)²)`（径向惩罚约 11× 重于轴向）。
- 结构化区：`delta *= (1-structured_mask)`，且 `L_f`、`L_safe` 乘 `active=mean(1-structured_mask)`，近槽位段只靠潜空间监督。
- `L_safe=mean((ReLU(||delta[:,:3]*sd_g[:3]|| - RATE_CAP_MM(2.0))/mean(sd))²)*active`。
- `L_jepa=MSE(Z_pred, stopgrad(Z_next))`；`L_latent=0.05*max(0,1-mean std(Z_t))`；SADL `0.1*(supply+demand)`：demand=`mean(std(Z)-1)²+0.1*mean(offdiag_cov²)`，supply 目标 `q=sqrt(8*||Z.detach()||)`，`mean(ReLU(||H||-q)²+0.1*ReLU(0.2q-||H||)²)`。
- `total=1.0 L_jepa+1.0 L_f+0.5 L_safe+0.05 L_latent+0.1*(supply+demand)`；AdamW lr=3e-3 wd=1e-4 bs=32 clip=5 EMA 0.995/0.005，默认 400 epoch。评估反标准化回 mm/rad 后报 axial/radial/rot，与 zero/mean/last_prev 同 split 比。
- 页面实时误差与训练评估同轴：`truth.err` 返回 axial/radial/rot，另有每拍世界位置误差 `world_err_mm`；曲线默认只画 `world_err_mm`（单一 mm 纵轴），要分轴看时读接口/报告；静止跳过、OOD 标 OOD、门槛未过只读不下发。

## 影子模式自主学 (aibox, 只读采集 → 候选门槛)
- 采集服务 `zmax-frenet-shadow.service`：`frenet_shadow_worker.py` 的 `ROOT` 必须 `os.environ.get("ZMAX_ROOT") or dirname(dirname(__file__))`（硬编码 `/home/ubuntu/zmax` 在 aibox 上跑不起来）；aibox 用 `/usr/local/miniforge3/envs/vllm/bin/python`，env `ZMAX_ROOT=/home/aibox/zmax ZMAX_BASE=http://127.0.0.1:8888 FRENET_SHADOW_POLL=0.3`。实测 61MB RSS / 0 GPU / 单核 20~35%；`POLL=0.12` 会到 ~93% 单核，页面心跳 ~4Hz，0.3s 足够。只写 `reports/frenet_shadow_traj_YYYYMMDD.jsonl`（t/side/p/rpy/ring/tag）与 live/jsonl。
- 学习服务 `zmax-frenet-shadow-learn.service`：`tools/frenet_shadow_learn.py --watch --interval 300 --min-new-samples 150 --epochs 400 --device musa --max-shadow-samples 600`；ExecStart 必须 `bash -lc '. /etc/profile.d/musa-sdk.sh && exec /usr/local/miniforge3/envs/vllm/bin/python -u ...'`。只读、只写候选；**只在场景页空闲 (`arm_state.page.busy=false`) 时训练**，7盘运行中只打 `skip_scene_busy`，不抢资源；`--device cpu` 必须 env `TORCH_DEVICE_BACKEND_AUTOLOAD=0`，否则 import torch 报 `Failed to load the backend extension: torch_musa`（aibox CPU 太慢：5 折 2 epoch 已 22s，不可用于 400 epoch）。
- 数据口径：影子 traj 来自页面心跳 ~4Hz，**不能直接喂训练**（每拍 Δ 会被放大约 3 倍）。逐段 `CorridorFrame(_smooth(P,kk), step=4)`，`kk=min(9, 奇数<=n)`；`dt_med=median(段内 dt)`、`kdt=0.08/dt_med`，Δ 全乘 kdt；按 `|Δs|<=30 & max|Δω|<=1.2` 过滤；再与 base `build_dataset(TRAJS)` 的 arrays 拼接（`struct` 是 1D 用 concatenate，其余 vstack），保存 npz；`train_intact_frenet.py` 支持 `FRENET_DATA_NPZ` 直接读取（缺省才 `build_dataset(TRAJS)`）。
- 4Hz 切段不要用固定 60mm 跳变阈值（正常臂移动每拍就 >60mm，会切出上万个 1 帧段）；用 `gap>0.9s` 或 `>400mm` 或 ring 变化。短段过滤 `len(seg)>=5 & path>=25mm`（`>=8` 会丢掉约 80% waypoint 段）；`prev` 仅在相邻帧都通过过滤时保留，否则置 0。
- 保护在役权重：每轮 5 折前备份 `reports/intact_frenet.pt` → `zmax_data/frenet_self/_live_backup.pt`，全部完成后还原；**SSH timeout 不能短于训练**，中途被杀会停在 fold 中且 live 权重已被覆盖，必须手工从 `_live_backup.pt` 还原并删 bak。smoke 测试 `--once --allow-busy --min-new-samples 20 --epochs 2` 后清掉 `shadow_learn_state.json` / `intact_frenet_self_eval.json` / `shadow_dataset_*.npz`，避免污染首轮正式学习。
- 门槛沿用 5 折均值：`axial < zero` 且 `axial < last_prev` 且 `rot <= last_prev*1.05`；通过只写 `reports/intact_frenet_candidate.pt` 与 `reports/intact_frenet_self_eval.json`（`promoted:false`），绝不自动替换在役/影子权重、不下发动作。增量阈值用 state 里的 `last_trained_shadow_samples`，避免每加几十个样本就重训；单次最多用 600 个影子样本（均匀抽样保留时间顺序）控制训练时长。
- 写 aibox systemd unit 不要远端 `cat <<EOF | echo pass | sudo tee`（管道把口令写进 unit 且会被当成空/mask）；本地写文件 → scp `/tmp` → `sudo cp` → `daemon-reload`；被 mask 先 `systemctl unmask`。进程日志在 `~/zmax/zmax_data/frenet_self/loop_log.jsonl`。
- 7盘运行中不要重启 8888（会断在途流程）；影子 worker/learner 是无状态辅助服务，增删它们不需要重启 8888。

---
name: robot-3dgs-scene-asset
description: "Use when 机器人扫场把环境重建成 3DGS 数字资产(仿真用)。"
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [3dgs, nerf, gaussian-splatting, sim-asset, robot-camera, handeye, zmax, capture]
    related_skills: [real-handeye-calibration, real-arm-handeye-calibration, sim-real-scene-overlay, cross-venv-model-canvas-node, zmax-scene-engineering, local-vlm-scene-understanding, zmax-state-space-architecture]
---

# 机器人扫场 → 3DGS 数字资产 (仿真测试底图)

## When to Use
- 老倪说「(L5 自主运行/自主学习阶段) 建立当前环境的 3DGS 数字资产, 用于算法仿真测试」「你来同时生场景」「扫描/重建场景」「建数字资产」。
- 要给检测/策略做**仿真回归底图**, 或要仿真-真机同口径对照而缺场景几何。
- 已有采集数据, 要重建/重训/导出资产, 或采集画质/覆盖不够要重扫。

## 核心取舍: 位姿已知 ⇒ 不走 COLMAP/SfM
臂上相机随臂动 = 白送的多视角 + **每个视角都有真值位姿**(50Hz TCP 真值 + 手眼残差 0.06mm)。
所以: **相机外参 = 算出来的, 不是 SfM 解出来的**。省掉整条最脆的链(SfM 失败/漂移/尺度不明), 快且可复现。
只有“相机不在臂上/无手眼”时才退回 COLMAP(这条腿未验证, 别当推荐)。

## 数据源 (本机实测, 只读, 不动在役链路)
| 用途 | 路径/端点 | 实测 |
|---|---|---|
| 臂上 D405 图 | 工位机侧走 **8793 中继** `http://127.0.0.1:8793/snapshot/arm.jpg`; `http://192.168.23.66:8792/frame.jpg` 只在 Orin 本机可达 | 中继 200 · ~28KB · **640x480**; Orin 那个端点绑 127.0.0.1, 从工位机 curl 是 connection refused ⇒ `gs_capture.py --url` 指中继 |
| TCP 真值位姿 | `~/zmax_data/rokae_sdk/tcp_out/latest.json` | 50Hz; 字段 `x y z rx ry rz qx qy qz qw` + `ts`/`t` + `frame:"base_link"` + `joint[12]` |
| 手眼 | `~/zmax_data/handeye_state.json` | `T_cam2tool`(4x4) + `resid_trans_mm_rms`/`resid_rot_deg_rms` + `views` |
| **内参 K + 畸变** | 仓库 `models/real_cam_calib.json` | `K=[394.0623,393.4724,cx 318.4436,cy 238.6584]` · `dist` 5 参数 · `image_size 640x480` · `K_src`=ROS `camera_info`; ⚠️ 它的 `T_base_cam`/`plane_z` 是 **null**(要自己用 `handeye_state.json` 算) |
| 采集器 | 仓库 `tools/gs_capture.py` (--out/--hz/--secs) | 取图 8.19 次/s · 取图 2.4ms; ⚠️ **这个端点的有效出帧率实测只有 ~0.5fps**(10s/80次取图只出 5 张唯一画面) ⇒ 已加"内容 md5 不变不落盘" + 汇总 `unique_images`/`cam_eff_fps` |
| 落盘 | `~/zmax_data/gs_scan/scan_<时间戳>/` | `frames/*.jpg` + `frames.jsonl` + `session_meta.json` + `capture_summary.json` |

- 另两条慢路: 容器内 raw tap(`ros_arm_tap_raw.py` → /dev/shm, 相机原生 ~1.92Hz, 带 meta) 与 DDS 落盘(`cam_rs.png`)。要实时性就走上面那条高速 JPEG。
- **内参 K 不在采集数据里**: 重建前必须拿到与取流分辨率一致的 D405 内参(Orin 节点 meta / RealSense 出厂标定 / 现场标定)。分辨率与 K 不匹配 = 重建整体错位, 先核这一步。
- 手眼**不要**去 `calib_report_*.json` 拿: 那份的 `解算器.已标定=false`、`手眼=null`(是空报告)。真值在 `handeye_state.json`。
- **位姿真值要自己录一份时用 `scripts/arm_rec.py`**(30Hz 轮询 SDK 桥 `:39061/status` 落 JSONL, 只读;
  用法 `python3 arm_rec.py <秒> <Hz> <tag>`)。放在能直连控制器的那台上 —— 采集机没有产线网口时就在 Orin 跑
  (Orin 双通 23.x + WiFi, 是唯一能从外网进去又碰得到控制器的一跳)。
  * 桥**不会自己重连**: 只在 `STATE["robot"] is None` 时连 ⇒ 控制器重启后它会抱着死会话
    (`/health` 报 `sdk:false` 而 `/status` 依旧给旧值) ⇒ 断电重启后先重启桥再采。
  * 断电会把 JSONL 尾巴写成 `\x00` 填充(半页写) ⇒ 归档前 `data.split(b"\x00")[0]` 截断再算有效帧。
  * 欧拉角极差会算出 **6.28rad**: ±π 回绕 ⇒ 报角度改用四元数夹角或先 unwrap。
  * 记录器随宿主机重启而死 ⇒ 跳断电必须分段录, 报告里按"断档区间"说明断电窗口。
  * 判“已停稳”: `operateMode=manual + powerState=on + jointVel 全 0`; `powerState=off` = 伺服没使能,
    此时臂动不了 —— 别当成"记录器/桥坏了"。

## 流程
1. **先立采集, 再谈重建**。数据错过就没了: 用户说“一会我就动”时, 立刻起采集后台, 再去做环境/训练/接线。
🔴 **相邻帧必须看到同一块场景, 否则 3DGS 三角化不了 —— 这是一条独立的采集硬闸, 与帧数/视差都无关**。
实测一轮 124 帧 PSNR 卡 10.9: 位姿跨度看着很大 (1.46×1.36×1.28m), 但**单帧跳 4.8cm、最大跳 1m、相机单帧转 150°**
⇒ 相邻两帧几乎没有同名点, 优化器只能各自糊一片。定式: 采集端加两道闸 `GS_MAX_STEP_M` / `GS_MAX_STEP_RAD`,
超阈值的帧**计入 `skipped_far` 并丢掉**(不落盘), 并在收尾条件里加一条「位姿跨度已摊满 `MAX_SPAN_M` 就收工」
—— 再扫下去密度只会更稀。判据: 丢掉的比例 + 保留下来的相邻帧基线分布, 不是看总帧数。
   收工用**会话目录里的 `STOP` 文件**(优雅停, 落 `capture_summary.json`); 别 kill。
   **采集进行中就能判"人到底动没动"**(不用等 STOP): 读 `frames.jsonl` 的 `pose_before`, 对 x/y/z 求 `np.ptp` ——
   实测 917 行 / 73 张唯一图但 `ptp=(0,0,0)` = 同一视角连拍, 训练只会出浅浮雕 ⇒ 当场让人挪 (累计跨度 ≥150mm 才有视差)。
   别把"帧数够了"当"数据够了": 唯帧数与视差是两个独立门。
   ⚠️ **同一会话目录里多轮采集必须续帧号**: 每轮从 0 起编号会让第 N 轮的文件名覆盖第 N-1 轮
   (`frame_000001.jpg…`) ⇒ 只剩最后一轮的画面(多轮建图尤其致命)。判据 = 两轮文件名不重叠(或会话里唯一图数 ≈
   各轮之和)。
   无人值守时(臂一动就采图+记位姿、攒够自己送训)的守护进程判据与三个必踩 bug 见 `references/autocap-daemon.md`
   (同一份里还有: 在 GPU 机上直接订阅 ROS2 话题的变体 · 训练编排器的视点门/指纹 · 从外网两跳推飞书的链路与 paramiko/pkill 真坑)。
2. **采集期间给操作员动作口径**(直接发给他, 别省略): ~30~80mm/s; 加**高度 + 俯仰/侧移**变化, 别只平移一条基线; 相机主要对着工作台/工件区; D405 最近 ~7cm 别贴死; 停在一处不用停久(重复视角无用)。
   **报口径时按采样率折算, 别只给速度**: 采集 10Hz ⇒ 40mm/s 时每帧走 4mm(重叠够), 上限 100mm/s(每帧 >10mm 画面脱节)。
   距工件 **25~35cm** 最优(判据: 画面中心深度中位 250~350mm; 实测 437mm 时让他靠近 10cm 才合格)。
   🔴 **不用刻意停顿, 但绝不连续静止 >20s**: 守护是 `静默 20s ⇒ 立即 finalize + 送训`(占 GPU 3~10 分钟),
   停下说话/看手机就把一趟切成两趟, 后面走的进不了同一 session。给操作员的路线固定三段各 ~25s:
   横移 ±12cm → 上下 ±8cm+前后 5cm → **绕弧/腕部转 15~20°**(第三段才补视点, 只平移看到的还是同一面)。
   单趟到 900 帧(≈90s)自动切段; 他喊停后**先别再动**, 等这一趟的 job 结束(否则新 session 抢 GPU, 两边都慢)。
   📎 **边盯边报的现成脚本**: `scripts/live_capture_monitor.py --secs 90 --interval 6 --rot-target 180`
   (打「帧数(+新增)/跨度/静态跳过/**累计转角**/清晰度拉普拉斯方差/画面中心深度」, 并自己喊「太远·太近·走快了·没新帧·只在平移」, 收工给一句转角判定)。
   🔴 **覆盖看转角, 不看位移**: 一趟走完位移 39cm 但累计转角只有几十度 = **全程在同一面平移**, 天花板不会动
   (实测 635 帧/0.39m 那趟覆盖 593° 才算出 13~14dB 的水平; 只平移的趟建议上限就停在那里)。
   给操作员的目标固定为 **累计转角 ≥180°** + sharp 中位 **≥300**, 两项都从守护 `/health` 的 `cur.rot_deg`
   与会话 meta 的 `sharp{p10,median,p90}` 读, 不靠目测。
   实测判据: 中心深度 **1215mm = 对着空处**(该 250~350mm) · 清晰度 **198 = 走太快或低纹理面**(正常 400~500);
   报数字比回一句"继续走"有用得多, 而且它能当场把「相机没对着工件」与「人走太快」分开。
   🔴 **开拍前先判「这一帧值不值得建」—— 画面构成和转角一样是天花板**: 从采集桥取一帧彩色+深度跑
   `scripts/scene_composition_probe.py --frame f.jpg --depth d.png --k <去畸变后K> [--dots]`。
   它给「深度分带占比 / 主体连通域面积与实测尺寸 / 四区清晰度 / 过曝比例」并直接出判定。
   实测两种废场子: ①**大片平面** —— 主体(0.35~0.55m)占 40.7% 听着很好, 但按内参换算实测尺寸
   676×444mm = 一块标定板/治具板, 平面几乎不给几何线索(加 `--dots` 会数出规则交错点阵并明说
   "标定板是平面"); ②**远景占 27%** —— 画面 1/4 是 1m 外的墙/窗, 深度噪声大且对重建是负贡献。
   判据: 主体 34~60% · 远景 <10% · 中心深度 250~350mm · 中心清晰度 >250 · 过曝 <2%。
   不达标就**先换对象或靠近再走** —— 走完 90 秒才发现只有 13dB, 烧的是现场时间。
   ⚠️ 让 VLM 认「画面里是什么」时, 它的结论必须**像素核验**过才采信: 实测 VLM 说"黑底白点标定板",
   再用 SimpleBlob 数出 33 点 / 点距 33px / 行间错开半格才确认; 它说"斜视、能看见墙"也要与
   深度远景占比(27%)对得上。VLM 描述是线索不是证据, 报结论时说清是哪一路核验出来的。
3. **配对必须用单调时钟**: 墙钟会被 NTP 回拨(本机差 8h)。每帧在**取图前后各读一次位姿** + 记 `fetch_ms`/`pose_t_gap_ms`, 后处理按单调时刻最近邻取; **负帧龄一律拒**。
4. **重建**: 逐帧算 `T_base_cam`, 导出后训练 3DGS。公式/schema/导出格式见 `references/capture-and-pose-math.md`;
   **用 gsplat 自写训练器的骨架/API/归一化/导出与本次真坑见 `references/trainer-with-gsplat.md`**
   (gsplat 的 pip 包只有库、没有 trainer; 交付物优先出 `.splat` + 网页查看器链接, 用户能自己拖转看 ——
   挂查看器/接资产只读路由的定式与真坑见 `references/splat-web-viewer.md`)。
   - **必须先量相机位姿跨度再决定要不要训**(`np.ptp(pos)`): 只有几十毫米(操作员原地微调观察点) ⇒ 视差不足,
     只能出一张"浅浮雕", **不是环境资产** —— 当场跟用户说清"这只能做小基线验证", 要资产先要一次大范围扫掠。
   - **先去畸变再训**: 3DGS 是针孔假设, 带畸变直接喂会让边缘几何错位 ⇒
     `Knew,_ = cv2.getOptimalNewCameraMatrix(K,dist,(w,h),0)` → `cv2.undistort(img,K,dist,None,Knew)`, **用返回的新 K**。
     定式是**在采集端一次性 remap 掉**(彩色与深度用同一张映射图, 深度图像已对齐彩色 ⇒ 仍逐像素对齐):
     彩色 `INTER_LINEAR` + 重新 JPEG 编码, 深度 `INTER_NEAREST`(**深度插值会造出假深度**); `cameras.json` 的 K
     换成 `Knew` 并落 `K_src` 注明「去畸变后 K_new (alpha=0)」(实测 394.06 → 387.33)。
     ⚠️ **「再编一次 JPEG」= 第二代压缩**: 上游发布端已经编过一次(如 q82), 采集端 remap 后再编(q92)
     ⇒ 高频细节被压两遍, 是能测到的画质损失。定式 = **把 remap 放在唯一一次编码之前**(在持相机的那个进程里
     先 remap 再编码), 采集端只负责落盘、不再重编; 只能两段编时把质量抬到 ≥q95 + 4:4:4, 并在交付说明里注明。
     只在训练端处理会漏掉深度图那一份 —— 两者口径不一致, 反投影点云与彩色对不上。
   - **坐标系口径只选一套并写进产物**: 自用 `cameras.json` 存 **OpenCV 光学系**(x右 y下 z前) 的 `T_cam2world`(base_link);
     对外兼容再写一份 nerfstudio `transforms.json`(OpenGL: y上 z后 ⇒ `T_cam2world @ diag(1,-1,-1,1)`)。
     两套混用/戆错翻转是 3DGS 的经典错位源，产物里写清 convention 字符串。
5. **训练环境隔离**(`tools/gs_env_setup.sh`): 用 `uv`(在 `~/.hermes/bin`) 建**独立** venv。**绝不往 `lerobot-venv` 装东西** —— 它是训练环境且是 uv 管的(里面**没有 pip**)。
   - 需编译 CUDA 扩展的包(nerfstudio/tiny-cuda-nn、diff-gaussian-rasterization、gsplat 的 JIT 版)在本机走 **gsplat 预编译轮**
     `uv pip install gsplat --index-url https://docs.gsplat.studio/whl/pt27cu128`(配 `torch==2.7.1 torchvision==0.22.1` cu128)。轮子是否命中以脚本末尾自检打印为准。
   - ⚠️ **训练必须走 `tools/run_gs_train.sh`**: 直接 `python tools/gs_train.py` 会报 `AttributeError: 'NoneType' object has no attribute 'CameraModelType'` —— 真因是 gsplat 的 CUDA 扩展 JIT 编不过、报错被吞; 该脚本包上 CUDA shim 环境(`/home/ubuntu/cuda-shim/bin/nvcc`)就好。
   - 🔴 **边缘机(550C/Intel)先选对解释器再谈超参 —— 三个 venv 的失败指纹各不相同**:
  `python3` ⇒ `ModuleNotFoundError: No module named 'torch'`;`train_venv` 里的 `gsplat` 是 CUDA 轮 ⇒ 这台没有 NVIDIA GPU 时报
  `'NoneType' object has no attribute 'CameraModelType'`(看着像扩展没编, 其实是后端根本不存在);
  **正解 `/home/intel/gsxpu-venv`**(torch 2.10.0+xpu + gsplat 1.5.3+pt210xpu, import 时自己打 `gsplat: Using SYCL XPU backend.`)。
  自证一条: `<venv>/bin/python -c "import torch,gsplat;print(torch.__version__, torch.xpu.is_available(), gsplat.__version__)"`;
  最终判据回读产物 `train_report.json` 的 `device`(成功那版是 `xpu`), 不信自己命令行。XPU 实测步速: 24000 步/`--refine-stop 15000`/84k 高斯
  ≈ **0.11 s/步**(15 核被其它任务占满时也能用) ⇒ ETA 现量现报, 别照抄 GPU 机的数。
- 停训练用 `tools/stop_gs_train.sh`(先取 pid 再排除自身); **内联 `pkill -f "gs_train.py …"` 会把自己的 shell 一起杀掉**(已踩两次)。
   - 4060 Laptop **8G 显存**: 同刻只跑一个模型进程; 扫场采集很轻, 但训练与在役推理别叠加。
   - 🔴 **开训前先看谁在抢 CPU/内存带宽, 用 SIGSTOP 而不是 kill**: `uptime` + `ps -eo pcpu,rss,etime,args --sort=-pcpu | head`
     —— 这类机器上常年挂着 evolve/自进化任务(实测 3 个进程 ~300% CPU, 15 核 load 顶到 **19.4**), 训练只拿 101% 却要和它们抢带宽。
     挂起用 `kill -STOP <pid>`、完事 `kill -CONT <pid>`: **不丢状态、不重启、可恢复**; 别 kill(自进化进程重启就丢了自己累积的进度)。
     实测 load 19.4→**12.4**。在役检测(OpenVINO/NPU 上那个)一律不动。
     ⚠️ **但「合成压测流 / 满载基准」不是生产**: 这类机器上常挂着把 NPU+GPU 打满的压测守护, 加速器 duty 95~98% ⇒
     训练全程被抢(实测 7 分钟还没吐第一个中间指标)。停它必须**先停守护 unit、再停进程内的流**, 顺序反了会被
     守护每隔几秒重新 `POST /pipeline/start`(实测第一次 stop 后 4 秒自己回来了):
     `systemctl stop+disable <压测守护>` → `curl :<端口>/pipeline/stop` → **连查 3 次** `on=false / fps=0 / duty=null` 才算真停。
     判"谁在抢"时别读 `ps -o pcpu` 当瞬时值 —— 它是**进程生命周期均值**(实测早已空转的进程照样显示 139%),
     要看加速器自己的口径(`/health` 里的 duty/fps)与 `uptime` 的 load。
     ⚠️ 报告 ETA 前先确认独占度, 并且**收工前把挂起的进程放回**(放回后回读一次 `ps -o stat=` 确认不再是 `T`), 在交付里说明挂起过。
5b. 🔴 **训练出口必须落在采集机自己身上, 不许跨到另一台机器**: 自动采集守护收尾是 `POST <GS_TRAIN_URL>/train`;
   把 URL 指到另一台机(如 4060:8804)时, 只要那台不在产线网段就是**采得成、训不了** —— 日志写
   `提交训练失败: <urlopen error [Errno 110] Connection timed out / 113 No route to host>`,
   一天十几个 session 全白采(采集数据还在会话目录里, 不必重采, 补提交即可)。
   定式: 在采集机本机跑同一套 `gs_train_service`(Intel XPU 版 = `tools/gs_train_service_intel.py`,
   runner 指向 `gsxpu-venv` + `gs_train.py` 并 `exec` 它, systemd 单元 `zmax-gs-train-intel`, 端口 8814),
   `GS_TRAIN_URL=http://127.0.0.1:8814`。验收三步(缺一不算通): `/health` 回 `ok:true` 且报出真设备名 →
   用采集守护**完全相同**的报文(多段 `steps` + `dataset`=tar.gz)真提交一次 → `/job?id=` 走到 `state=done` 且
   `out/` 里 `gs.ply`/`gs.splat`/`train_report.json` 落盘。
   ⚠️ `GS_TRAIN_STEPS` 按**本机实测步速**定, 别照抄 GPU 机的数(同一份数据 Intel XPU 实测 0.43~1.2s/步 ⇒
   30000 步 ≈3.6h, 3000 步 ≈22 分钟); 采集机同时在跑别的 XPU 任务时步速还会再慢一档。
   ⚠️ 训练跑通 ≠ 资产可用: 数据集没有 `depth/` 时 `init_source=random_box`(在相机前 0.28m 摆随机盒),
   实测留出 PSNR 只有 10.6~13 dB —— 要真资产先补深度反投影初始点云, 别靠加步数。
   🔴 **深度初始化买的是「收敛速度」, 不是「精度天花板」—— 同口径跑满才知道**(216 帧/视差 0.31m/同 3000 步/同留出 20):
   随机盒 **14.24dB**(104,774 高斯, **1886s**) vs 深度反投影 **14.00dB**(278,445 高斯, **574s**) ⇒
   精度**没涨**(−0.24dB, 噪声内), 时间**快 3.3×**。机制: 初值落在真实表面上, 省掉从空中分裂/收缩那段。
   第二次独立数据集复现(635 帧 · 视差 0.39m · 10Hz 采样+去畸变): 深度 **13.34dB**(402,383 高斯, 586s)
   vs 随机盒 **13.74dB**(107,034 高斯, 724s) ⇒ 同向 **−0.40dB**。⚠️ **速度收益随数据量缩水**(3.3× → **1.24×**)
   而高斯数翻近 4 倍 ⇒ **别拿 3.3× 当承诺**; 数据一多, 深度初值的边际收益只剩"省一点时间、多烧显存"。
   ⇒ 想要 20dB 别指望换初值, 去加**视点覆盖**(多角度/俯仰/更长基线); 想省训练时间就用深度初值。
   ⚠️ **只跑到一半步数的 eval 不能当对照**(实测@1400 步随机盒 13.35dB、跑到 3000 步变 14.24dB, 与深度版 14.0dB 基本打平)
   ⇒ 对照必须**同数据/同步数/同留出/都跑到头**; 拿历史不同数据集的老基线(如 400 帧场景的 10.6~11.1dB)
   算“提升 3dB”是无效口径 —— 这种话一旦报出去就得当面收回。
   到这一步瓶颈已从「初始化」转到采集端(彩色被发布路径压到 3Hz、位姿与像素错配、视点覆盖), 接着改的是采集不是训练超参。
   采集端两件配套: 轮询提到 **10Hz**(原来 4Hz, 直接决定一趟能采到多少视点) + 单趟上限抬到 **900 帧**。
   接深度是**三处缺一不可**: 采集同存 `depth/<stem>.png` · 提交的 tar 带上 `depth/` · 训练服务 `--init-ply`;
   任何一处漏了都是**静默**退回随机盒(判据只看 job 的 `init_source`)。
   取深度的硬约束(一台 D405 只能一个进程独占、必须 `rs.align(color)`、EIO 的处置)与几何自检口径
   见 `references/live-depth-accumulation-and-delivery.md` §6~§7。

6. **VLM 指导**(L5 视觉那条): ① 逐帧筛(糊/过曝/遮挡/无效视角)并实时提示换角度; ② 认区域/工装/工件打**语义标签**写进资产元数据; ③ 采集后判覆盖缺口 → 给下一轮**主动视角建议**(位姿级)。
7. **增强件**(按需接, 不阻塞主链): 深度监督(D405 深度图当几何约束, 比纯 RGB 稳) · **4DGS**(每帧 TCP 位姿做时间轴, 可做含臂动态的时间维资产) · **diffusion**(新视角/新光照域随机化; 把机械臂 inpainting 抹掉)。
8. **用途**: 从资产渲染任意视角/光照的“真感”图 → 喂检测/策略做离线回归; 与真机画面做同口径对照(见 `sim-real-scene-overlay`)。
9. **接进画布**: 数据层节点「3DGS 环境资产」, 输入=图像流+位姿流+L5 触发, 输出=资产路径+渲染通道; 跨 venv 子进程桥的写法见 `cross-venv-model-canvas-node`.

### 建图/训练代码只能有**一份实现**(节点即入口 · 多机同码)

口径: 「所有训练代码, 无论是实时建图还是离线建图, 代码逻辑都在建图融合节点, 550A 550B 550C 都要有相同的代码。」
⇒ 不是"节点去调一个脚本"就算, 而是**逻辑本身只有一处**(如 `state_space/map_fusion.py`), 三个入口都转发到它:

| 入口 | 谁调 | 干什么 |
|---|---|---|
| `tick(ctx)` | 画布节点(融合定位建图)每拍 | 毫秒级: 确保守护活着 / 读状态 / 写一行日志; 重活异步 |
| `daemon_main()` | systemd 常驻守护 | 攒帧 → 建数据集 → 训练 → 发布 循环 |
| `offline(session, steps)` | CLI `--offline --session … --steps …` | 一次性建图, 与实时**只差参数** |

- 共用三函数 `build_ds()` → `train()` → `publish()`; 实时 600 步 / 离线 12000~24000 步只是传参, **不许各写一套**。
- 历史遗留的"节点包里一份 + tools 里一份"重复实现, 症状是**改一处漏一处**(节点日志说在训、守护其实没触发) ⇒ 发现两份就合并, 别在两边同步修。
- 守护脚本退化成 20 行壳(只找模块 + 把 argv 交给 `daemon_main`), 这样 systemd 的 ExecStart 不用改而逻辑只剩一份。
- 多机同码的**判据是 md5 相等**, 不是"我拷过了": 节点文件 + 模块 + 壳三样逐台 `md5sum` 比; 路径差异一律走 env 或候选探测(`~/zmax_map/tools/…` vs `<repo>/tools/…`), 不许在代码里写死某台机。
- 🔴 **拷节点文件必须连 sibling 模块一起拷**: `nodes/__init__.py` 里 `from . import library`, 而 `library.py` 又 import 同目录 20+ 个 `*_impl` ⇒ 只拷 `library.py` 会报
  `ImportError: cannot import name 'uph_tact_impl' from partially initialized module … (most likely due to a circular import)` —— 这**不是循环 import, 是缺文件**。
  用 `rsync -a --include='*.py' --exclude='*' <源>/nodes/ <目标>/nodes/` 补齐。
- 滚动窗口数据集(实时轮次): 从会话里**硬链接最后 N 帧**(`os.link`, 跨盘回退 `copy2`)+ 重写 `cameras.json` 的 `frames`, 判据 = 数据集帧数 == N 且 `note` 记了 `窗口 x/y`。
- 🔴 **收口之后, 新建图一律走唯一入口, 不许再手工拼老 runner**: 离线轮 = `map_fusion.py --offline --session <会话> --steps N`(内部同一个 `build_ds→train→publish`),
  再直接 `run_gs_train_*.sh --data --out --steps` 就等于绕开收口又长出一套参数/日志/发布口径(下一次"页面没更新”“守望盯错目录”都从这来)。
  **已在跑的长训不要为了"换入口"打断**(烧掉的时间比一致性贵), 把切换点写在交付里: 本轮旧 runner、下一轮起新入口。
- 长训/二次提质的排序: 同一份数据先 **warm start 上一次的 `gs.ply` + 步数翻倍**(实测 12000 步 223k 高斯 → 24000 步 445k 高斯, 步速 ~0.24s/步),
  比重新随机初始化更省; 但**同一条轨迹重复回放不加视点**, 要再提质只能加新视角(上面「同一条轨迹跑两三遍」节)。
- 发布资产时**渲染图必须同批拷** —— `/gs_render.png` 取的是最新资产的 `renders/holdout_00.png`, 少拷它就继续显示上一份的老图(下面「交付面」节有完整判据)。
- **实时链的节奏要能报给现场(「我边走边能更新么」)**: 攒够 **80 新帧**触发一轮(600 帧滚动窗口 / 600 步 / warm start 上一轮)
  ⇒ 走的过程中地图就在长(不用等整条轨迹走完); 发布成 `rt_live` → 4060 每 **5 分钟** rsync(crontab 里那条 `rsync … rt_live`)→ 工位页 **15 秒**刷一帧渲染图。
  开走前先确认三件: 采集守护 `frames_total` 在涨 · 位姿源 `pose_age` 新鲜 · 已授权(8793); 位姿桥一停, 采集守护会把整段帧全判「位姿陈旧」丢掉。
- **同一条轨迹步数翻倍的收益必须实测后再说**: 900 帧同一轨迹 12000 步 → 留出 **16.36dB**; warm start 到 24000 步 → **17.22dB(+0.86)**, 高斯 223k→445k
  ⇒ 同视角重复回放已到顶。要再提升只能换视角(新轨迹/挪工位)或**把多个会话合并成一份数据集再全量训**, 不要用“再加步数”应付。
- 断点落点与该模式的自证见 `vscode-breakpoint-inspection`(门控 `ZMAX_DEBUG_<TAG>` + 最小 runner 只调一次节点函数)。

## Pitfalls
| 坑 | 症状 | 修法 |
|---|---|---|
| 用墙钟配对位姿与图像 | 全部错位/重建忽明忽暗 | 一律单调时钟; 取图前后各取一次位姿; 负帧龄拒用 |
| 去 `calib_report_*.json` 拿手眼 | 拿到 null 以为没标定 | 手眼真值在 `handeye_state.json`(`T_cam2tool`) |
| 分辨率与 K 不一致 | 重建整体错位/虚 | 取流分辨率与内参分辨率对齐(高速通道是 640x480) |
| ✅ **cameras.json 640x480 vs 图片 1280x720 已修复并验证(2026-11-19)** | 修前 6 轮全 failed(10.44dB/连挂); 现场发现 `gs_train.py` 的尺寸核对**写于 11-18 19:13**, 而最后一轮失败 job 是 18:50 —— **修了但从未被跑过** | 用同一份 900 帧数据重提一次就通: job `20261119_075547` · 1000 步 · **PSNR 17.33dB**(训练 100k 高斯 · 3.2MB splat · 1071.5s · Arc B390 XPU · init random_box) · 渲染流 8816 `gaussians=100000 dev=xpu 2.6fps` 非黑。⇒ 先比“修的时间戳 vs 失败 job 的时间戳”, 再决定要不要重构代码 |
| 🔴 **cameras.json 声明的 w/h 与图片真实像素不一致** | 训练**每 10 秒崩**、`realtime.json` 的 `error` 永远是 `RuntimeError: The size of tensor a (640) must match the size of tensor b (1280) at l1 = (out - gt).abs().mean()`、`last_train_ts` 停在几天前、页面一直放旧资产, 而所有 unit 都 `active` | 机制两半: ①采集端 `frames[]` 每条只有 `file/T_cam2world/pose/bright/ts` —— **没有 w/h**, 所以 `frames[0].get("w")` 恒 None 而退回兜底 640×480; ②训练端 `W,H = cj["width"], cj["height"]` 照相机标定档(640×480 时代)建渲染尺寸, 真值图却是 1280×720。处置三处同口径: **训练端以图片实测像素为准**(首帧 `Image.open().size`), 不一致就按 `sx=W_img/W_cal, sy=H_img/H_cal` 重算 K 并**打印结论**; 采集端 `_write_cameras` 优先用会话级 `sess["w"]/["h"]`(建会话时由真 jpg 解出来的)再退首帧记录; 建库端同样加一条“首帧实测尺寸 ≠ 声明就重算 K”的闸。判据: 日志出现 `⚠️ cameras.json 写 640x480 但图片实际 1280x720 ⇒ 按图片走, K 缩放 2.000x1.500` 且 `[n/n] loss` 能走完 |
| 🔴 **位姿通道“topic 有数但桥收不到”** | ROS→HTTP 桥 `/health` 报 `img_age_s 0.01` 而 `pose_age_s 600+`, 同刻 `ros2 topic hz /robot/tcp_pose` 是 48Hz、`publisher count 1`、QoS 也是一致的 BEST_EFFORT | 这不是 QoS、也不是发布端: **是桥里那个订阅自己哑了**(进程还活、图像订阅还在收) ⇒ 重启该 unit 即回 0。**不要据 `is-active` 判健康**, 判据只有 `/health` 的两个 age; 兜底定式: 桥在 ROS 位姿超 5s 未更新时改读本机 TCP 真值文件(`~/zmax_data/rokae_sdk/tcp_out/latest.json`, 5Hz, 与 8793 同源)并给 `src=file:…` 标记 —— 否则采集端会拿几百秒前的位姿把整批帧标错 |
| 递归查数据根内容 | 命令跑到超时(200s 都不够) | `~/zmax_data` 是几十GB + 上万文件(还有 HF blobs): **只查定点路径** —— `search_files(pattern=…, path=<具体子目录>)` 或 `ls` 逐层下探 |
| 把包装进训练 venv | 训练环境被污染 / 没 pip 装不动 | 另建 `uv venv`; 用 `uv pip install --python <venv>/bin/python` |
| 想装需编译 CUDA 扩展的包 | 报找不到 nvcc | 用预编译轮(index 见上); 或先补 nvcc 再谈源码编译 |
| 把纯 255 过曝面/强反光金属当训练主材 | 3DGS 高斯糊成一片、看不出结构 | 过曝区无梯度: 降曝光/缩光圈, 或纯 255 区掩掉不参与损失; 必要时加深度监督 |
| 采集时把机械臂自身也拍进画面 | 臂被烤进场景, 资材里有幽灵臂 | 相机在臂上时它只对静态场景 ✓; 若其它相机/臂体入镜, 按帧位姿 mask 或 diffusion inpainting 抹掉 |
| 没先拿 K 就开训 | 跑完才发现不可用, 白烧 GPU | 采集第一天就把 K 存进 `session_meta`; 训练前先校分辨率与 K |
| 自动采集器**猜内参** / 位姿没下手眼 | 数据集帧数够、位姿跨度够, 看着一切正常, 但留出 PSNR 只有 10 上下, 调步数/调致密化都不涨 | 内参优先读相机 `/intrinsics` 真值(要求返回的 `w/h` == 当前帧尺寸), 无该端点时才读 `models/real_cam_calib.json` 的 `fx_fy_cx_cy` 按帧尺寸等比缩放(禁掉 `1.2*max(W,H)`: 640 宽会给 768, 而真值 394.06, 差 95%); 🔴 **等比缩放只在同 FOV 的分辨率之间成立** —— D405 换到 1280×720 时真值 fx=**655.065**, 而 394.062×2=788 高估 **20%**, 拿它训 720p 会重投影对不上、整图发虚; 判手眼是否生效看 `T_base_cam` 与 `T_base_tcp` 平移之差的**模长**是否逐帧恒等于手眼模长(244.1mm), 随机分布=没生效 ⇒ 用 `tools/gs_fix_dataset.py` 反推重算(原始 TCP 位姿仍在 cameras.json 里, 不必重采)。cameras.json 落 `K_src`/`handeye_applied` 供事后审计。详见 `references/capture-and-pose-math.md`。🔴 **但修完不等于好了 — 这是必要条件不是充分条件**: 同 124 帧修完内参(768→394.06) + 手眼(平移模长恒 244.1mm)重训, PSNR 只从 **10.90 → 10.98 (+0.08dB)**, 高斯数反而 763k→359k ⇒ 矛头要立刻转向采集几何(帧间重叠)、画面亮度、初始点云, 别再在标定上加投入。 |
| 自建数据集时报「手眼方向用错」 | 校验式拿**米**算出来的相机-法兰距离(0.244)去比**毫米**的手眼模长(244.1) ⇒ 恒差 1000 倍, 好数据被自己判死 | 相机-法兰偏移检查一律 `*1000` 后与 `|t_mm|` 比; 打印两边数值单位(`244.1mm vs 244.1mm`), 不只看 PASS/FAIL |
| 把上万帧连拍直接喂进训练 | 训练慢/显存吃紧而视角几乎不增 | **先按 6D 位姿最远点贪心抽帧**(平移 + 0.15×朝向差) 到 ~300 张 —— 同视角连拍对重建零贡献。现成工具 `tools/gs_dataset.py`(去畸变 + 选帧 + 出 `cameras.json`/`transforms.json`/`meta.json`) |
| **深度图无效值 65535 没挡** | 点云 bbox 被撑到 6.8m×5.6m×6.2m(实际工作台 ~2.3m)；离群剔除只剔 1.8% | D405 无效深度编码 **65535**×0.1mm=6553.5mm；有效判据必须**双端**: `(z > 50) & (z < 2000)`(`tools/slam_map_service.py` 已加 `ZMAX_MAP_MAX_DEPTH_MM`, 默认 2000)。实测同一帧: 232308 点/bbox 6.8m → 217375 点/bbox 2.3m |
| **守护活着但 frames 冻住 / `skipped_jump` 涨到几万** | 臂被开走过(轨迹回放/手动)之后一张都不采; 守护 `active`、`last_error` 空、会话目录 mtime 停住 | 跳变基准 = 最后一次**采到帧**的位姿 ⇒ 臂走开 5cm 后永远判"跳太远"、基准再不更新(死锁)。定式 = 连续 15 次跳变就把基准挪到当前位姿继续采; 判活看 `frames_total`/`cur.frames` 涨不涨(臂在动时 ~1.6 帧/s), 别只看 `systemctl is-active`。详见 `references/autocap-daemon.md` bug#4 |
| **采完等“出模型”却什么都没有** | `images/` 在涨、`frames_total` 也涨, 但会话目录没有 `cameras.json`、没有新模型; 帧数差几帧才到 `GS_MIN_FRAMES`(实测 151/160) | 收尾门不够就**不 finalize**(不写 `cameras.json`/不打包/不送训), 而且**位姿只在守护进程内存里** ⇒ 查“图张数 vs 门值”, 让操作员再动 3~5 秒凑新视角, **不要重启守护**(那把已采帧的位姿就没了); 要可救回就把 `frames.jsonl` 改成一帧一追加。详见 `references/autocap-daemon.md` |
| **无人值守自训跑了一整夜, 一版资产都没有** | 守护 active、`state.json` 在刷新、`train_*.log` 一天十几个, 看着"一直在训"; 实际每次都在同一步崩, 成功标志数 = **0** | 三查定案, 别信"进程在跑": ①`grep -l '训练完成\|gs.ply' <资产目录下的 train 日志> \| wc -l` = 0 ⇒ **一版都没成过** ②`grep -c DATASET_FAILED state.json` ⇒ 指纹里堆着失败记录 ③两份日志的报错是否**逐字相同**(同错重复 11 小时 = 没人看)。修完故障必须**清掉 `state.json` 里对应的 `*_FAILED` 指纹**(备份后改), 否则同一指纹永不重试, 你会以为"修好了但没触发"。另: 有多个 `gs_auto_train.py` 实例时按**显式 pid** 清到一个, 否则几份日志互相覆盖、时间线读不出来 |
| 建库步崩 `ModuleNotFoundError: cv2`(XPU venv 里只装了 torch/gsplat) | 想把系统 `cv2*.so` 软链进 venv 救一下 ⇒ `ImportError: numpy.core.multiarray failed to import`(系统 cv2 是 numpy1.x 编的, venv 是 numpy 2.x) | **按 CPU/GPU 分工**: 建库(去畸变+选帧)只需要 cv2/numpy ⇒ 用**系统 `python3`** 跑 `gs_dataset.py`; 训练才用 XPU venv。编排器里给两个解释器各一个变量(`SYS_PY` / `PY`), 不要为了一个 import 去动 venv 的 numpy 版本 |
| gsplat **SYCL 后端**在空 tile 交集时崩 | `IndexError: shape mismatch: indexing tensors could not be broadcast together with shapes [0], [0, 2]`, 崩在第一步 render; CUDA 后端同样情形不报错 ⇒ 容易被误判成"数据/位姿坏了" | `nnz=0` 是现象不是结论: **先按下面的顺序排几何**(①cameras 内参口径 vs 图片真实像素 ②当前相机中心 vs 训练覆盖范围), 两条都核过才归因于后端空交集退化。退化那条的处置 = 该视角**重抽**, 连续 20 次都空才抛"零交集"错(不掩盖真坏数据); 判据 = `--smoke 200` 能跑完并落 `gs.ply/gs.splat`。
🔴 **训练循环有保护 ≠ 全链有保护(实测 2026-10-24)**: `gs_train.py` 的 step 循环里有 `except IndexError: 换视角重抽`, 但 `evaluate()` 里那个 `render(c)` **漏了** ⇒ 训练照跑到 400 步、第一次 eval 必崩。traceback 指向 `evaluate()` 而不是训练循环, 很容易看错位置。症状 = 守护 active、`state.json` 在刷、日志一天十几个, 但 `grep -l '训练完成\|gs.ply' gs_assets/train_*.log | wc -l` 卡在一个数不再涨。修法 = `evaluate()` 的两个循环(留出 `te` + 训练诊断 `tr`)各加 `try/except IndexError: continue`, 并且**遍历全集、凑够样本数就 break**(`for c in te: if len(ps) >= _want: break`), 这样坏视角跳过后还能补上, 不是直接少一个样本; 全跳光才打"留出不可用", 别记成 0dB。 | 以为「Arc 上 torch 可用」就等于「能训 3DGS」，去下 860MB torch 轮再发现训不了 | **两件事要分开判**: ①intel 上 torch-xpu + ultralytics 确实可用(实测 2.7.1+xpu: `xpu.is_available()=True`、`get_device_name(0)=Intel(R) Arc(TM) B390 GPU`、矩阵乘真算过、ultralytics 也认这个 device) ②但 **pypi 的 `gsplat` 包不是 SYCL 路线**: `gsplat/cuda/_backend.py` 的门就是 `cuda_toolkit_available()`(只查 nvcc/CUDA_HOME), 装了 `intel-sycl-rt` 让 `No CUDA toolkit found` 警告消失之后 `_C` 仍是 None、`rasterization` 照报 `'NoneType' ... CameraModelType` ⇒ **别在 pypi 轮上反复试**, 要 SYCL 只能用下面的轮 ③但 **官方有 SYCL 路线, 不是只能 CUDA**: `isl-org/gsplat` 分支 `sycl_code_integration` + `docs/Intel_XPU.md`, 预编译轮在 `https://isl-org.github.io/gsplat/whl/gsplat`(索引实测为 `gsplat-1.5.3+pt210xpu-cp310..cp314-linux/win`)。**轮名里的 `pt210xpu` 必须与 torch 对齐 ⇒ 装 `torch==2.10.0+xpu`**, 装 2.13/2.14 会 ABI 不匹配(白下 800MB+); 两者是绑定关系, 不是"装新不装旧"。编译器: Ubuntu 的 oneAPI apt 源已配好时直接 `sudo apt-get install intel-oneapi-compiler-dpcpp-cpp`, 装完核 `/opt/intel/oneapi/compiler/latest/bin/icpx` 存在(只有 `intel-oneapi-runtime-*` 不算装好)。远端密码 sudo 用 `echo <pw> | sudo -S <cmd>`, 不要加 `-p ''`(会报 sudo 用法错)。⚠️ 栅格化已验证、**完整训练循环也已跑通**(见 `references/autocap-daemon.md`) ⇒ 别报"intel 能端到端训 3DGS 了"就往线上推。
🔴 **步速是变量, 必须现量, 不许照抄历史数**: 同一套代码实测出现过 **2.5s/步**(338 帧, 独占) 与 **0.66s/步**(300 帧/640x480/10 万高斯, 且同时在跑 YOLO XPU 训练) 两个值 —— 受帧数/分辨率/高斯数/并发影响。
定式 = 先跑 `--smoke 200` 量实际步速, 再按 `steps × 步速` 折算 ETA 报给用户(顺带说明是否与在役训练抢 XPU)。**2026-10-23 实测补充(装完 icpx + torch2.10 之后)**: ① 装轮**别用 `--index-url https://isl-org.github.io/gsplat/whl/gsplat`** —— 那个站点是 HTML 列表不是 PEP503 索引, pip 报 `from versions: none`；要么 `--find-links`, 要么直接装发布 URL `https://github.com/isl-org/gsplat/releases/download/v1.5.3-xpu1/gsplat-1.5.3%2Bpt210xpu-cp312-cp312-linux_x86_64.whl` ② 装成后 `import gsplat` 会打印 `gsplat: Using SYCL XPU backend.`、`from gsplat import rasterization` OK ⇒ **能 import 不等于能开训** ③ 首次 `rasterization(...)` 调用实测 **>180s 没返回** —— 那是 SYCL 首次编译,**不是卡死**: 同一条命令再跑 **4s 就出结果**(实测 `渲染输出 (1,480,320,3) dtype torch.float32 device xpu:0`、非零像素 100%) ⇒ 首次一律给 ≥10 分钟预算, 别据此判"intel 训不了"; 但要分清"栅格化跑通"与"训练循环跑通"(前者已验证) ④ 调用签名先对���: `opacities` 要 `(N,)` 不是 `(N,1)`(报 `assert opacities.shape == batch_dims + (N,)`)**建图(非 3DGS)在 intel 上是现成的**: `zmax-map-intel.service`(8801, 已知位姿深度点云 `/map/status|points.bin|topdown.png`) + `zmax-mobile-map.service`(单片 SfM), 纯 CPU、不占 4060；建库/质检也已在 intel CPU 跑通(300 帧/174 视点/5 项 PASS) |
| 在 intel/远端机上 ROS2 订阅 `/robot/tcp_pose` 一条消息都收不到 | 节点起得来、日志只有 `New publisher discovered … offering incompatible QoS. No messages will be received`, 位姿恒 None ⇒ 采集器一张都不存 | 该发布者是 **BEST_EFFORT**(`ros2 topic info -v` 核 Reliability), 默认 RELIABLE 订阅收不到任何消息 ⇒ 订阅端显式 `QoSProfile(depth=2, reliability=ReliabilityPolicy.BEST_EFFORT)`(彩色/深度话题同样); 判据 = 启动日志里没有那条 incompatible 警告 |
| **采集端每取必存**(老版) | 118586 次取图只对应 5830 张唯一画面(重复 95.1%), 且同一画面被存成多份、每份配**不同** TCP 位姿(最大差 193.7mm) = 矛盾监督 ⇒ 训练视角 PSNR 16.5dB、留出 11~13dB(**低于"填常数"平凡基线**) | 采集端按内容 md5 去重(内容没变不落盘, 重复只在 jsonl 记一行); 建库端再兜一层并把位姿取该图**首现时刻** |
| **选帧贪心忘了把选中点自己归零** (`gs_dataset.select`) | 数据集 `unique_images` FAIL(实测 唯一图 **180/400**)，报错话术是"同图配多位姿"，把人往"走得不够好/走太快"上带；数据集里 **400 帧有 221 帧是同一张图**；训出来 PSNR 平在 15dB(正常 33dB+)，怎么改走法都不涨 | 最远点贪心里 `sel.append(nxt)` 后**必须 `dmin[nxt] = 0.0`** —— 否则只要"新点到最后一点"的距离 `d[nxt]` 比 `dmin[nxt]` 大，argmax 每轮都返回同一个索引。判据(10 秒): 跑 `select()` 后断言 `len(set(sel)) == len(sel)`；或读数据集 `cameras.json` 的 `src`，**唯一 src 数必须 == 帧数**。⚠️ 症状与"数据脏"完全同名，先查这一条再叫人重走 |
| 把 "0.0" 当假值做兜底 (`x or 999.0`) | **最理想**的测量值被判成最差: 同一位姿不同时刻画面差 = 0.0(=最一致) 被 `0.0 or 999.0` 替成 999 ⇒ `static_scene` FAIL，干净数据也过不了门(实测同一场数值在 0.4↔999 之间跳) | 兜底一律写成 `v = d.get(k)` + `if v is None: v = 999.0` —— **不要用 `or`**(0.0/0/[]/'' 都是假值)。凡是"0 是最优"的指标(画面差/误差/偏差)都要这么写 |
| 渲染把 **log 域尺度**当线性尺度喂 `gsplat.rasterization` | 整帧单一纯色(唯一色=1)、PNG 1.9KB、`0 split/0 duplicate`、PSNR 平在平凡基线附近; 参数看似没动 | 渲染前 `torch.exp(params["scales"])`(官方 simple_trainer 即如此); 导出 `.ply/.splat` 才存 log/logit 域 |
| 位置学习率**不衰减** + 致密化跑满全程 | 后期 loss 回升(0.16→0.29)、高斯爆到 140 万、留出 PSNR 回落 | 指数衰减到 1e-6; **致密化在 40% 步数停**(官方 30k 训练 / 15k 停) |
| 只看 loss 降就以为建出来了 | loss 一直在降但留出 PSNR 低于平凡基线 | **判据必须与平凡基线比**: 留出 PSNR > 平凡基线+3dB 且渲染唯一色 >100 才算建出东西 ⇒ `tools/gs_quality.py` |
| 用户问「现在有建好的 3DGS 么」/ 要交付 3DGS | 把深度点云 `.ply` + 俯视图当成 3DGS 交出去(两者扩展名同为 `.ply`) | 判“有 3DGS 资产”只认三条: ①模型目录里 `gs.ply`/`gs.splat`(看字段: 高斯属性/每高斯 32B, 不是纯 XYZ+RGB 点云) ②训练日志或 `status.json` 里有步数与留出 PSNR ③采集会话位姿跨度非零。缺任一条就直答「没有」并列出还差哪一步; 点云地图只能叫地图 |
| 带着畸变训练 | 画面边缘几何涨开/错位(更像"优化不动") | 先 `cv2.undistort`，用 `getOptimalNewCameraMatrix(alpha=0)` 返回的**新 K** |
| **拿“换了初始化后 PSNR 涨了 3dB”宣传深度初值** | 实际两边数据/步数/留出都不同: 老基线 10.6~11.1dB 是另一批 400 帧场景, 在同口径(216 帧/同 3000 步/同留出)下深度版 **14.00** 反而低于随机盒 **14.24** | **要下精度结论必须同数据同口径跑到头**; 对照只差一个变量(这里是 `init_source`)。深度初值的真实收益是**训练快 3.3×**(574s vs 1886s), 往“精度”上吹会被当场推翻 |
| 转角够了 PSNR 还是 13~14dB, 加帧数/换初值都不涨 | 画面对着一大片平面(标定板/治具板)或 1/4 是墙窗 ⇒ 3DGS 没几何线索 | 开拍前跑 `scripts/scene_composition_probe.py` 判构成(主体 34~60% · 远景 <10% · 中心 250~350mm · 中心清晰度 >250 · 过曝 <2%); 不达标先**换有立体结构的工件或靠近**, 别靠加帧数 |
| 高速扫场时图像比位姿晚一截 | 运动模糊 + 位姿与像素错配 ⇒ 重影 | 固定延迟(编码+传输)按速度线性放大: ~8mm/s 时 ~20ms≈0.16mm(可忽),
30~80mm/s 时 0.6~1.6mm(占小基线 2~4%) ⇒ 每帧记**位姿龄**并按阈值拒帧, 别拿"取图那一刻"的位姿 |
| **一个采集会话跨多天累加, 里面裹着好几段采集** | 被问"九点那次采到了么"时把整个 **1571 帧 / 26.2 小时**当成一次采集; 实际是 5 段拼起来的(最长空档 12.5h), 真正的"那一次"只有末尾 **1 分钟 110 帧** | 判"哪一次"用 `wall_ts` 分段(相邻帧间隔 >30min 即断), 报数一律给**段起止 + 帧数 + 时长**; 别拿会话总帧数冒充某一次采集 |
| 🔴 **臂没动但画面视角变了 = 有人手动挪/重装了相机, 旧外参对新帧整段作废** | 机器人 `tcp_pose` 全程恒定(相邻帧位移 **0mm**), 但逐帧 mean 亮度从 **96~127 跳到 150~199**; 最远点贪心把坏帧全排到末尾 **18/300 (6%)**, 用旧 `T_cam2tool` 算的世界坐标与画面彻底对不上 ⇒ 留出 PSNR 卡在 **11.7dB**, 调步数/致密化都不涨(与"数据不够""内参猜错"同症状) | 抽帧**前**先跑亮度跳变检测: 按 `wall_ts` 排序逐帧 `im.mean()`, 相邻差 >25 为候选断点、看断点后是否持续 ⇒ **只取同一段内**的帧; 判据 = 选中集内亮度极差 <40。⚠️ 判 "相机被挪" 与 "位姿源冻了" 是两回事: 前者 tcp 恒定**且**画面变, 后者 tcp 恒定**且**画面也不变(见下面那条直读对账) |
| 拿 `frames.jsonl` 的 `seq` 字段当帧序号回查 | 用它算"选中帧落在哪一段"会得到 **0 帧坏帧**(全假阴性), 因为该字段**恒为 0** | 真序号只在文件名里: `int(f.split('_')[-1].split('.')[0])` 解析 `frame_001234.jpg`; `cameras.json` 的 `src` 字段存的就是原始文件名 ⇒ 用它 join 回 `frames.jsonl` |
| 以为旧手眼还能用在新采集上 | `handeye_state.json` 的 mtime 远早于采集时间却没人核; 相机被重装后整批位姿全错 | 采集前核 `handeye_state.json`(手眼) 与 `real_cam_calib.json`(内参) 的 mtime 是否 ≥ 上次装夹确认时间; 相机被移动/重装后**必须重标** `T_cam2tool` 才能用新帧 —— 但坏帧别扔, 重标后它们是新位姿下的第一批数据 |

## 🔴 「同一条轨迹跑了两三遍」≠ 多视角 —— 先算有效视角再谈训练

现场问「跑了两次够不够」时, 不要拿总帧数答。实测一条三行扫描(z 恒定 / 姿态恒定)跑 3 遍:

```
原始 160 帧  →  清晰度(Lap 方差)过滤只剩 21 帧
包围盒 249×240×**0.1**mm   ← z 没变⇒ 零俯仰视差
30mm 体素 17 个 · 最近邻间距 28mm
训练 10 视角 / 留出 11 视角 ⇒ 留出 PSNR 11.5dB (平凡基线级别)
```

- 机制: 5Hz + 200mm/s 运动 ⇒ 每帧走 ~40mm 且带运动模糊, 清晰帧只落在停顿处; 同一条路径重跑视角几乎不增。
- **判据(10 秒算完)**: 清晰度分布的中位/分位数 + 位姿包围盒**每轴跨度**(z 跨度 ~0 就是单层扫) + 30mm 体素计数 + 去重后视点数。
  只报帧数等于骗自己。
- **要能训出东西的采集配方**: ①降速/分段**(每 30~50mm 停下拍一组)**抵消模糊 ②**至少 3 个高度层** + **两个俯仰角**(否则永远是同一面) ③每层覆盖率 ≥80% ④目标 ~300+ 清晰视角。
- ⚠️ **视角很少时 `--holdout` 会把一半数据拿去留出**(21 帧 → 只训 10), 本来就少的视点再腰斩。小数据集要么换 block 留出, 要么先把视角数提上 50 再谈门。

### 采集器必须存**全 6 维位姿**, 只存 xyz 的会话等于白采

- 相机装在臂上 ⇒ `T_base2cam = T_base2tcp @ T_cam2tool` 需要**姿态**; 只存 `[x,y,z]` 的记录器采完才发现整批做不了(实测 962 帧全部作废, 只能重跑一趟)。
  帧记录必含: `tcp_mm(3) + tcp_rpy(3)`(或四元数) + 图像文件名 + 深度是否落盘。
- **深度与彩色成对存**(D405 深度 uint16 · unit=0.1mm · 0=无效), 训练服务看到 `depth/` 才会用 `--init-ply` 反投影做初值; 漏一处就静默退回 `random_box`。
- 数据集落盘口径(cameras.json + images/ + depth/)与训练服务接口见本技能流程 §4 与 `references/trainer-with-gsplat.md`。

### 🏃 在「正在跑轨迹」的时候采数据: 只能当运行留档, 不能进 3DGS

用户一边跑 215 点、一边说"你采数据啊"时, 抓图+位姿落盘是允许的(只读、零下发), 但要先讲清口径:

- **这批帧不能进训练**: 臂在动 ⇒ 每一帧的场景几何都不同(臂占画面 + 工作区被遮挡), 训进去就是鬼影。
  判定证据: 同一段画面里的静态物体在相邻帧被臂遮住/露出。要提质必须**静止采集**(臂停在固定位、工件不动、曝光锁定)。
- **停止判据不能用 `running=false`**(逐点派单的轮间空档就是这个值, 实测只采到 13 帧就误停而游标还在 173→183 前进)
  ⇒ 用 `running=false` **且** `cursor` 连续 25~30s 没动才收工。用户中途停手超 25s 也会触发, 要能重起一轮接着采(别把已采数据覆盖)。
- 每帧至少带 `pose_mm(3) + joint_deg(6) + pose_age_s + 轨迹游标 + 时间戳`, 事后才能把"那一刻臂在做什么"与画面对上。
- 现场问"相机能不能看到某个工装"时, **别拿几何投影硬答**: 没有手眼外参时任何投影都是假设; 更硬的口径是
  **在真实帧上跑现有检测器统计命中点位**(实测: 787 帧里 peg 只在插拔段 13 个点位命中、hole 0 命中),
  并且把"权重类别里根本没有这一类"和"有类但检不到"分开说。

### 🤝 想用现有数据/现有轨迹把手眼补出来 —— 先证「可解」再动手

- **先用一成对距离相关判能不能解**: 建图数据集里那种 `cameras.json`(SfM `T_cam2world` + 当时 TCP `pose`)
  看着正好能解 AX=XB, 但**先算相关系数**: 抽 ~200 帧 `d_robot` vs `d_cam`, **r>0.98 才可解**。
  实测 r=0.611 ⇒ 相机位姿与机器人位姿对不上(两段会话合并 / pose 字段不是同一次采集),
  此时把 5 种欧拉约定挨个试只是白跑 ⇒ 直接结案"这批数据不能标定"。工具: `scripts/axxb_park_martin.py` 的 `pairing_quality()`。
- **单目 SfM 的平移是未定尺度的** ⇒ `t_X` 不能直接解: 旋转用 Park-Martin SVD, 再把尺度 s 与 `t_X`
  联合线性解 `(R_A − I)·t_X − s·(R_X·t_B) = −t_A`(`solve_axxb(pairs, scale="auto")`)。
- **唯一验收: `T_base_world = T_base_tcp · X · T_cam2world` 在全部帧上恒定**(散度 ~mm / ~0.1°)。
  实测解错时散度 **377~1138mm / 85~102°** —— 先看这个数, 再看投影, 别把"215 点里 212 点看不到料盘"当成料盘不在视野。
- 没有外参时**不许用「相机光轴 ≈ 工具轴」近似去出可见性/覆盖结论**: 实测全轨迹 `b≈-84.5°`(工具轴近乎水平),
  按这个假设扫下来 215 点里 212 点"看不到料盘"= 假设本身不成立。
- **零拖点路线**(现场问"用现在的固定轨迹能不能搞"): 把标定板放进轨迹会扫到的位置,
  **照常跑一遍现有轨迹**, 边跑边抓 `(帧, TCP)` 成对 ⇒ `tools/board_handeye_solve.py --session <dir>`。
  三个前提: 板可用视图 ≥ `--min-views`(默认 8) · 轨迹要有**多轴旋转激发**(只有平面平移就解不出旋转) · 帧与位姿同源同时刻。
  板上没现成的用 `scripts/make_chessboard_pdf.py` 生成(A4 · 内角点 5×4 · 方格 20mm, **打印 100% 不缩放**)。
- 边缘上还有两条备选但都有硬约束(先核再承诺): 深度点云重合需 **发布者 + depth camera_info 都活**
  (`ros2 topic info` 的 publisher count 为 0 就是采不到); 用现有检测器做目标当基准不行
  (夹在爪上的目标随动、小目标类别可能 0 命中)。

### 🔴 「页面怎么还是没改进」= 先读实时建图的 `realtime.json`, 别先动训练参数

一轮完整判定只要三个字段, 在 `<gs_map>/realtime.json`(不是 `status.json`):
`last_train_ts`(上一版成功训练的时刻) · `n_rounds`(成功轮数) · `error`(最近一次失败原文)。
实测形态: `last_train_ts` 停在**一天多以前**、`n_rounds` 一直不动、`error` 每 10 秒重复**逐字相同**的一行
⇒ 结论是“**一次都没成过**”, 页面上那份资产/PSNR 全是旧的; 此时调步数、掉分辨率、换资产名都没用, 先修那行 error。
- 训练崩掉是**静默**的: unit `active`、`frames_now` 还在涨、会话目录也在长 —— 只有 `error` 与 `last_train_ts` 会说实话。
- 修完必须**手工实跑一轮同参数**验证(`--steps` 按 live 档), 看日志真的出 `[n/n] loss` 与 PSNR; 不要把“代码改了、编译过了”当生效证据。
- 步数太少时 PSNR 很低(实测 120 步 / 400 帧 1280×720 ⇒ 8.3dB, 同时 3 个训练视角逐位相同) **不能当“改进失败”的结论** —— 与 live 同档同样步数再比。
- 🔴 **但修完尺寸/内参也不等于变好了(2026-11-18 实测)**: 同 400 帧 1280×720、同 400 步(live 档), 修好崩溃后留出 **10.44dB**, 而页面上那份旧资产是 **17.74dB** ⇒ **比旧的还差**。
  说明“把 640x480 的 K 按 2.0x1.5 铺满 1280x720”这个假设不成立(D405 在 720p 的真值 fx=**655.065**, 394.06x2=788 高估 20%)。
  ⇒ 报现场只能说“训练不再崩了、能出产物”, **不要说“3DGS 改进了”**; 下一步只能拿与真实分辨率匹配的内参(相机 `/intrinsics`/`camera_info`)或把相机降回 640x480 再比。
  判据: 新一版留出 PSNR **高于在役资产**才算改进; 低于它就保留旧资产、把这版当对照留档。

### 🔴 「服务 active」不等于「正在采」—— 建图前先读采集桥的帧龄
系统里建图那条链(ROS 桥 / 自动采集 / 训练 / 地图服务)全 `active`, 不代表有数据: 实测 ROS 桥 `/health` 回
`img_age_s=43257 · pose_age_s=43257 · fps=0.0`、采集目录近 2 小时 0 张 jpg —— 两路输入都死了, 只是服务没退。
定式: 开跑前必读三个数(`img_age_s` / `pose_age_s` / `fps`) + `ls <会话>/frames | wc -l` 近一小时增量;
再往上一层查真源: 相机 hub 的 `/snap`(报 `n` 与 `age_s`)、`/dev/video*`、以及相机那个 unit 是否
**只是 `linked` 未 enabled**(`systemctl is-active` = inactive, 看着像装好了其实从没自启)。
图像源死了而位姿活着 ⇒ 采集器能一直跑但一张有用数据都没有, 别拿"守护在跑"向用户报进度。
- 🔴 **反过来(`img_age` 正常、`pose_age` 几万秒)时, 卡的不是机械臂也不是位姿源, 是本机那个 ROS→HTTP 桥**:
  实测 `img_age_s 0.06 / pose_age_s 41521 / fps 18.9`, 而 Orin 的 `/robot/tcp_pose` 照常 50Hz 在发 ⇒
  `systemctl restart zmax-gs-ros-bridge` 后 `pose_age` 立刻回 0.0。代价要先查清再报: 这段位姿空窗里采集守护
  把 **39.6 万帧**判"位姿陈旧"丢掉(`frames_skipped_stale`、`last_error: 位姿陈旧 age=…`、`cur=null`),
  而 unit 一直 `active` ⇒ 判断"这一夜有没有在采"必须看 `frames_skipped_stale` 与 `cur` 是否为空, 不要看 `is-active`。
- 🔴 **unit 反复 `activating (auto-restart)`、日志刷 `已有实例在跑, 本进程退出`、`Main PID … code=exited status=0/SUCCESS`**
  = 有另一个实例(常见是画布节点 `ensure()` 拉起的)握着 flock ⇒ systemd 永远起不快那个单元, 而守护其实在跑,
  两边状态互相骗。定式: 按显式 pid 杀掉游离实例 → `systemctl restart`, 让 systemd 成为唯一主人, 再回读一次
  `is-active` 与 `pgrep -af <脚本>` 的 pid 是否同一个。

### 🔴 相机**不在臂上**(固定机)时, 会话的「跨度」不是相机轨迹 —— 这种会话不能当重建输入

自动采集守护判「该不该收这一趟」看的是**画面特征位移**( `span_m` / `rot_deg` )。相机固定在支架上时,
这个数反映的是**场景里物体的运动**(人走过/工件被装夹/臂入镜), 与会话的 `tcp_pose` 位姿毫无关系:
实测同一段时间 `pose ptp = (0,0,0)`(臂全程静止) 而守护仍报 `span 0.26m / rot 3.2°` 并开出 263 帧的会话。
判据分开两列一起报, 缺任一条就不是几何可用的数据:
- **相机是否真的动了** → 位姿真值 `np.ptp(xyz)` 非零(臂载相机) 或相机自己的外参/里程计在变(固定机要有 SLAM 轨迹);
- **画面是否变了** → `span_m` / 唯一图数。
两列同时非零才是「多视角」; 位姿为零而画面变 = **场景在动**, 这批帧拿去训只会把移动物体焍进静态场景,
而且没有相机轨迹就无从算 `T_base_cam`(固定机位只有**一个**视角, 本质上是单视图重建问题)。
汇报口径: 「采集在跑、帧在图在」不等于数据可用 —— 先报相机到底动没动, 再说能不能建。

### 🔴 建图服务 `state=ready` 不等于地图在更新

地图服务(8801 这类)回 `ready` 只证明它能服务一份**已有的图**: 把 `meta.captured_at` / `source` 一起读出来 ——
实测 `ready` + `254,267` 点看着很好, 而 `captured_at` 停在几天前、`source` 指向的 `depth_raw.npy` 已不存在,
`topdown.png` 的 mtime 只是**服务启动时重生旧图**。
判据: `captured_at` 的日期 + 深度源文件是否存在 + `/robot/depth` 或 `/depth.png` 是否 503(深度相机没插)。
三者任一条不过, 结论是「只能服务旧图, 自主建图暂停」, **不能报「建图 ready」**。

### 🖐 人拖、我记: 一条"停手即收尾"的无人值守链
用户说「我来拖动, 你建图」时, 不要在拖动过程中反复问他走位——挂一条停手检测就够了:
`map_recorder_550c.py`(HTTP 拉帧+深度+6维位姿, 10Hz, 独立会话目录) + `map_auto_pipeline.py`(盯 `poses.jsonl`,
**停手 N 秒(实测 120s)且新增帧 ≥80 ⇒ 自杀采集器 → 抽稀建库 → POST /train → 轮询到 done**)。
- 判据/汇报用 `map_session_report.py <session>`: 帧/深度/位姿**一一对应**、最近 120 帧的唯一图数(证明相机真在动)、
  x/y/z 跨度、30mm 体素数、转角跨度、最新帧尺寸与深度有效率 —— 用户问「你看采集图像和位姿么」时直接贴这几行。
- 报告器读出的"最后 6 个位姿完全相同"= 他已经停手, 这时才该谈收尾, 别在那之前就停采集。
- 抽稀阈值实测有效值: `--min-gap-mm 8 --min-gap-deg 1.0`(手动拖:`略小于此就丢掉`), 一下午的松手视角不会因为抽稀而丢结构。

## 自主动作采集: 帧数由**路程**决定, 不由速度决定 (2026-10-24 实测)

让臂自己走(而不是人拖)来补视角时, 帧数被两件事卡住, 只有一件能拧:

- **采集环的真实吞吐 ≈ 2.5 帧/秒**, 不是配置的 10Hz: 每帧 = 拉彩色 + 拉深度 + 算亮度/清晰度 + 写盘
  ⇒ 45 秒的运动只采到 ~110 帧。
- **帧数 ≈ 路程 ÷ `GS_MOVE_EPS_M`**(位姿位移超过阈值才落一帧): 0.8mm 时 122mm 路程只有 ~49 帧,
  降到 0.4mm 同路程翻倍。
- 🔴 **别用"降速"换帧数**: `/move_line` 直发实测 `speed=200 → 6.6mm/s`、压到 `33 → 5.4mm/s` —— 低速段
  不按比例、有下限 ⇒ 把 speed 压到底一趟也只多几十帧。**要帧数就加路程**: 扩大绕行半径(实测 116→236mm)、
  多走几趟、单步位移做小。实测半径翻倍 + 19 路点 719mm ⇒ **202 帧 / 深度 202 / 0 失败**。
- 这类运动采集的清晰度实测 p10 221 / 中位 273(比人拖的 400~500 低一档), 判决仍看 `sharp` 中位 + `rot_deg`,
  不要只看帧数。

### 纯平移补不了"角度扇形缺口" —— 报覆盖要分清视差与朝向

- 恒定姿态的绕行(见 `real-arm-motion-control` 的恒定 z 弧线)补的是**位置视差**: 相机扫过 859mm 弧,
  但 `rot_deg` 全程 **0.0**。
- block 留出口径下, 模型外推的是**没见过的角度扇形** ⇒ 只加平移不会把这个数抬起来; 要补朝向必须让腕部真转
  (每步 ≤5°, 50113 的阈值是 20.49°)。拿到"平移扫了一大圈、block PSNR 没动"时, 结论是"角度缺口还在",
  不是"这批数据没用"。
- 同一份 635 帧数据两种留出口径差很大: even(每 20 帧抽 1) **13.74 dB** vs block(整段 73.6°) **8.84 dB**
  (同 init 同 3000 步)。**两个数不能混比**, 报数必须带口径; block 的绝对值天生比 even 低,
  所以对外的"提升"只能用**同口径前后比**。训练视角 13.13 vs block 留出 8.84(差 4.3dB)= 数据里真有一段
  73° 的扇形从没采到。

### 自动提交的 job 会静默换初始化 —— 要跟旧基线比必须补一组

采集守护发现 `depth/` 存在就自动加 `--init-ply`(job 里 `init_source=depth`), 而历史基线多半是 `random_box`
⇒ 直接拿它的 PSNR 和旧数比 = 同时动了"数据"和"初始化"两个变量(实测: 绕拍那组自动提交后立刻变成
`init_source=depth`, 与同数据的 random 基线不可比)。定式: **用同一份新数据再跑一遍 random**(同留出/同步数),
让两组只差 init。报数按三组一起给: 旧数据·random(基准) · 新数据·depth · 新数据·random ——
只有"新 random vs 旧 random"才是"这批数据有没有用"。

## 自动闭环(L5 指导选点 → 移动 → 采集 → 建图 → 质检)
老倪 2026-10-01 口径: 「L5 功能运行后, deepseek 给出环境理解, 指导 3DGS 建图, 一边移动机器人, 一边自己学环境, 一边建立场景视图」。
一键: `~/gs-venv/bin/python tools/gs_map_run.py --rounds 7 --targets l5 --order fixed`
(`--dry-run` 不碰臂验链路; `--from-recording <会话>` 用录像重跑建库+质检)。
- 🔴 **目标只是"把建图流程跑通"时, 一律走固定序 (`--order fixed`), 不要走 L5 选点**: L5 那条链要调外网视觉模型,
  单 IP 抽风时 `urllib` 会在 connect 里干等到硬墙钟预算(实测卡过 3 分钟、更早卡过 5m44s) ⇒ 建图循环就停在那里,
  现场看到的正是"臂不动了"(而臂本身、网络、闸门全部正常)。固定序 = 确定、可复现、零外网依赖;
  另 L5 子进程会占着这条链, 要中途停它得单独 kill 而不是只停主进程。
- **选点** `tools/gs_l5_select.py`: L5 只给**画面语义方向**(画面左/右/上/下/靠近/远离 + mm), 软件按手眼把
  `R_base_cam` 乘上相机系单位向量得到 base 系方向, 再在**已示教可达点**(`space_points.json` + `ctl_abs_skills.json`
  白名单)里挑 `align≥0.30` 且最没拍过的点。原因: 运动白名单目前**只有示教点类技能**, 没有任意笛卡尔原语 ⇒
  "L5 想去哪就去哪"要等开了笛卡尔点动; 到时只换候选目录, 上层契约不变。
  L5 超时/解析失败 ⇒ 自动退**覆盖度兜底**(去离已访问视点最远的可达点)并把原因写进 `l5_err`, 不假装是 L5 选的。
  ⚠️ `gen_overlay_from_vlm.call_vlm` 返回键是 **`txt`**(不是 `text`), 且 200 但 content 空是已知瞬态(内部会重试)。
- **移动**: POST `127.0.0.1:8793/ctl/move {skill:"L2.goto_spaceN"}` —— 与页面按钮同一条授权+收口链;
  到位判据 = TCP 真值 <3mm 且连续 1s 稳定; 真动前先读 `/ctl/status` 的 `motion_armed`, **未授权绝不发动作**(如实停)。
- 🔴 **跑一轮前三件必查(缺一件这轮必废)**:
  ① **授权窗要覆盖整轮**。逐条授权窗通常只有 10 分钟, 而整轮 ≈ 20~40 分钟(单轮 = L5 选点 20~60s +
     移动 ~50s + 采集 8s; 末尾还有一次完整训练) ⇒ 跑一半窗到期, 后面每步都被"真动授权未开"拦下
     (现场看到的就是"走到一半不动了")。定式: 服务端在**点"开始建图"时**(若已在有效窗内)把窗延长到
     覆盖整轮并写审计; **未授权则在按钮层当场拒并说明原因** —— 别起一个必死的后台任务:
     建图任务只在 t=0 读一次 `motion_armed`、fail-closed 一次就退出且**不重试** ⇒
     点"开始"比点"授权"早几秒就是"点了没反应"的全部原因(也不会自己重试)。
  ② **执行腿是谁**。`/ctl/status` 的 `move_transport`: 产线 ROS 栈没在跑时页面/建图这条链一步都走不动
     (臂不动、日志只有"未到位"), 要确认腿 = 本机 SDK 直连才能开跑 ——
     见 `layered-safety-gate-operations` §3g(换执行腿) —— 腿的机械细节(解析/限幅/分片/量纲/姿态口径/只读预检)
     记在该技能的 `execution-leg-swap` reference 里(不在本技能下)。
  ③ **移动速度量纲**。L2 的 `speed` 是相对量 ≈0.09~0.1 mm/s 每单位, **默认 8 只有 0.75mm/s**
     ⇒ 空间点之间 244~576mm 一段要走 ~10 分钟, 一轮都跑不完; 建图用 **120**(≈11mm/s, 仍受技能
     `speed_max=200` 收口, `gs_map_run.py --move-speed` 可调)。
     🔴 **但名义值 ≠ 实测值: 在 SDK 腿上发 120 实测只有 ~1.1mm/s**(比名义 11mm/s 再慢约一个量级;
     50mm 拍升实测 34s) ⇒ **ETA 一律按实测速率算**(先拿真值位姿差分量一段再报数), 一次「拍升+横移+下降」
     的回点实测是分钟级, 别拿名义速度除距离给现场承诺时间。
- 🔴 **建图速度是它自己的旋钮, 与页面速度档无关**: `gs_map_run.py` 的 `MOVE_SPEED`
  (env `GS_MOVE_SPEED` / `--move-speed`) 默认 120 ⇒ SDK 腿上实测 ≈**1.1mm/s**, 一轮 2~3m 要 40+ 分钟。
  要快就改这个数(1000 ⇒ **先量执行腿的上限再换算**: 腿 `MAX_SPEED_MM_S` 提到 150 后, `--move-speed 1000` 实测 ≈**15~30mm/s**,
  同平面 7 点一圈(合计横移 ~500mm)连采集一起 ≈**3 分钟** —— 旧记录的 1.1mm/s 是腿上限 60mm/s 时的值,
  两道收口任一变了就得重测, 别照抄历史数向现场承诺 ETA); 页面速度档填多高都不影响建图。
  边走边采约 **1.9 张/秒** ⇒ 5.8mm/s 时每张相隔 ~3mm, 基线照样密(3DGS 要的是重叠, 不是慢)。
- ④ **点位姿态必须同一组**, 否则跨组移动被 50102 拒 ⇒ 自愈 MoveJ 乱摆 ⇒ 现场按急停, 这一轮全废。
  跑前零运动核一遍(逐点算与当前臂姿态的夹角, 出现两簇就先对齐少数那组到**臂此刻握着的那组**, 位置不动+备份+回读; 判据与修法细则见
  `layered-safety-gate-operations` §3i④)。
- ⑤ **别重复启动**: 「开始建图」按钮与你自己的启动是**两个独立入口** —— 现场刚点过按钮, 你又起一个,
  就是两个 `gs_map_run.py` **抢同一个臂**。定式: 启动脚本里先"清残留"(按**显式 pid** kill 多余的
  `gs_map_run.py` + `gs_capture.py`, **执行器留着**), 再核实真实进程数 = 1, 然后才启。
  ⚠️ **`pgrep -cf 'gs_map_run.py'` 会把 Hermes 自己的 bash 包装进程也算进去**(假阳性, 实测多报 1~2 个) ⇒
  数进程用 `ps -eo pid,etime,cmd | grep 'gs_map_run\.py' | grep -v 'bash -c'`, 别拿 pgrep 的计数向现场报数。
- 📏 **“视点够不够”别拿点位数量猜**: 质检门判的是**去重后的视点**, `gs_quality.py` 口径是
  “位置每动 **5mm** + 姿态每变 **0.01** 就算一个新视点” ⇒ **边走边采时每一帧都算视点**,
  与“7 个点 = 7 个视点”无关(代码里那句注释是过时说法)。不动臂就想知道够不够:
  `--from-recording <会话>` 用已有录像重跑建库+质检, 直接看 `distinct_views`, 再决定加轮数还是加覆盖
  —— 视点数随**移动距离**线性涨, 不是靠加点。
- ⚠️ **已经停在目标点上的那一轮是白跑**: 到位偏差 0.0mm + `位姿跨度 x0.0 y0.0 z0.0 mm` ⇒ 没有新视点。
  第一轮常态如此(臂停在上一轮终点) ⇒ 别据此判“在动但没数据”。
- **一段“回点”是多段计划, 不是一条直线**: 执行器会把 `L2.goto_spaceN` 展开成「就地抬升 → 保持高度横移 →
  逐段下降」(实测 4 段; 抬升相对计划起点 ≤100mm), 每段各自过闸、各自真值核对 ⇒
  单轮移动耗时 ≈ 各段之和(含段间裁决等待), 报 ETA 按段算, 别拿直线距离除速度估。
- **质检** `tools/gs_quality.py` 三层门(任一 FAIL 即停, 不把废资产当成果):
  ① 采集会话: 同一画面(md5)被存成多份且位姿不一致 ⇒ FAIL;
  ② 数据集: 唯一图 >90% · 真正不同视点 ≥50 · 位姿跨度 ≥150mm · 同一位姿画面差异 <8/255(≥5 对样本才判) · 无黑帧;
  ③ 模型: 留出 PSNR > 平凡基线+3dB · 训练视角 > +5dB · 渲染唯一色 >100。
  报告同时给 `n_gaussians`/`psnr_train_db`/`psnr_holdout_db`/平凡基线, 便于横向比。
- **增量/续训**: `gs_train.py --init-ply <上一轮>/gs.ply [--no-refine]` 从已有资产接着训(闭环里
  `gs_map_run.py --incremental --inc-steps N` 每轮采完就重建数据集+续训, 出中间资产)。
  `.ply` 读回来要自己做归一化换算: `means=S*(m_world-center)`、`scales=logS+log(米)`(归一化是纯缩放无旋转, 故安全);
  文件里 SH 是**通道优先**(f_rest 按 R/G/B 分段)⇒ 读回要 `reshape(N,3,K).transpose(0,2,1)`。
  踩坑: 载入时的临时变量名别用 `K` —— 会覆盖相机内参, 渲染时报 `'int' object has no attribute 'shape'`。
  同口径实测(同数据集/同留出/总步数相同): 增量 3000+续训3000 留出 12.24dB vs 一次性 6000 留出 10.76dB
  ⇒ 增量不劣化且过拟合更轻; 续训首评(500步)就回到上一轮水平 = 确实接着训而不是重训。
- **L5 选点两个必备护栏**(都实测过):
  ① **max_tokens 要 4000**: DeepSeek 是推理型, 2000 时 reasoning 吃光额度 ⇒ content 空或只吐
     半句思考(实测同一批图 3/3 失败); 4000 时 19s 出真 JSON(6000 也能但要 162s)。
     `gs_l5_select.py` 已 `os.environ.setdefault("ZMAX_L5_VLM_MAXTOK","4000")`。
  ② **硬墙钟预算**: 云端耗时会从 19s 摆到 149s, 且端点卡顿时 urllib 会在 connect 里干等
     (实测卡过 5m44s, 连 `timeout 300` 都没兜住) ⇒ 必须"线程 + join(预算)"包一层;
     默认 `--l5-timeout 180`(给太紧会把"慢但会成功"的调用砍掉), 超时退覆盖度并写 l5_err。
- 🔴 **收工(STOP)之后还有一段全量训练, 别以为 STOP = 交付完成**: `--manual` 收工时 `gs_map_run.py` 会在
  `<会话>_model` 里起一次 **30000 步全量训练**(`train.log`, `--eval-every 3000 --holdout 20 --refine-stop 12000`),
  完了才过 `gs_quality.py` 模型门出 `quality_model.json`。中途断电/死机 ⇒ **模型目录只剩 `train.log` 与 `renders/`、没有任何 ckpt**(3DGS 训练只在内存里, 不落 ckpt) ⇒ 只能重跑。
  重跑命令(与 driver 逐字同参数, 不会重开会话采帧):
  `bash tools/run_gs_train.sh --data <会话>_ds --out <会话>_model --steps 30000 --eval-every 3000 --holdout 20 --refine-stop 12000`
  (约 15~20 分钟; 3DGS 全程 GPU ~98%、显存约 1.4G, 与在役推理同卡时先让训练独占)。
- 🔴 **机器在建图中途冻死后的取证口径**(实测 2026-10-14 06:13 重启): 判据是 **journal 最后一条的时间点**
  (= 真冻死时刻, 之后到重启之间零日志; 本机 NTP 回拨 8h, 所以那一刻的日志时间戳比真实早 8h, 别读成"凌晨就停了")。
  硬冻结的特征: journald 在下次开机报 `system.journal corrupted or uncleanly shut down` · **0 条 oom-kill / 0 条 swap 写错误** ·
  0 条 NVRM/Xid · 没有关机序列。本机 cmdline 已有 `panic=10 softlockup_panic=1 hardlockup_panic=1` + kdump `ready to kdump`,
  但 `/var/crash` 空 ⇒ **纯卡死型(不触发 panic)抓不到转储** —— 别向用户承诺"有 dump 可以查", 只能按"整机冻结"报, 并说明下一次怎么抓(外部心跳/看门狗)。
- 📊 **报告质量要给两组数, 别只报 PSNR**: 留出 PSNR 与**平凡基线**比 + 相机位姿跨度。实测一版:
  214 帧(560 张去重后)/110 个不同相机位置/相机只动了 80×289×148mm ⇒ 留出 PSNR 16.1~16.8dB 平台(训练视角 34~37dB),
  loss 有 0.009→0.19 的尖刺(个别帧对不上)。这种"小基线 + 一堆重复视点"的场子就算跑满 30000 步也是灰糊浮雕,
  交付话术要直说"要能用的资产得把视点拉开(不只是原地转/同一位姿连拍)"。
- 🔴 **别在训练跑着的时候重建 `<会话>_ds` 数据集 —— 进程会当场崩**: 3DGS 训练器在**每次 eval(eval-every)时重新打开
  `images/<file>`**, 而 `gs_map_run.py --from-recording <会话>` 是**固定重建 `<会话>_ds`**(先清后写) ⇒
  中途重建会让正在跑的训练报 `FileNotFoundError: ..._ds/images/img_00017.jpg` 直接死掉(实测 13000/30000 处崩)。
  定式: **要么先等训练结束再重建, 要么给这一版编到新目录**(不要让评估/体检和训练共用同一个 `_ds`)。
  另外 `--from-recording <会话> --no-train` 是**只建库+质检**的体检口径(不动臂、不烧 GPU), 报完数字就退。
- 状态: `~/zmax_data/gs_map/status.json`(页面 /ctl/gs_map 轮询); 文档 `docs/MAPPING-3DGS.md`。

## 手动走位采集(操作员用控制器自己的“运动到点”, 助手只采集)

什么时候用: 长直线转移被控制器以**奇异点**拒发(`50102`/`50120`, 且把同一根直线拆小步也没用) ⇒ 自动走位那条链
一步都走不动, 改成**操作员用控制器自己的“运动到点”逐点走**(它走关节空间, 实测能穿过去), 助手只负责采集 + 真值核对。

- 🔴 **采集必须“全程连续”, 不能“到点停一下再采”**: 采集端按内容 md5 去重(见下), 臂静止时画面不变 ⇒
  一个停驻点只剩 **1 张唯一帧**, 6 个点 = 6 张, 建不出东西。定式: 操作员起步前就把采集挂上(`--secs 0`,
  收工往会话目录放 `STOP`), 走位全程连续出帧(逐帧配真值位姿); 每个点只让他**停 3~5 秒**供位姿核对。
- **点位核对用真值, 不用他说的名字**: 到位后读 `latest.json` 与示教点比 Δmm 并报出; 手动走位跳过了执行器的
  到位判据(<3mm), 这一步是唯一的口径。
- ⚠️ **别站在臂相机正前方**: 人在画面里那几帧是废帧(伪几何), 采集期间要么不入镜, 要么事后按帧位姿/掩膜剔除。
- 走位纪律(现场照念): 速度放慢 · **平移保持高度**(先到横移高度再平移, 别边降边挪) · 尽量不翻腕。
- 手动走位期间助手侧的运动闸门**照旧关着**(不下发), 只留只读采集与真值核对 —— 现场手上有急停, 别抢。

### 一键「人工走点 · 同步建图」模式 (`gs_map_run.py --manual`) —— 现场首选

老倪口径: 「我走点, 不也可以建图么? 我动, 你同时建图」。比逐点手动采集更省事: 臂始终在现场手上,
助手只做两件事 ⇒ **不走授权真动、不碰手动白名单、不下发任何动作**。

```
~/zmax/gui-venv311/bin/python tools/gs_map_run.py --manual --incremental --inc-steps 3000 [--tag <已有会话时间戳>]
```
- `--manual-every N`(env `GS_MANUAL_EVERY_S`, 默认 45) = 每 N 秒一轮增量建图(建库去重→续训→质检)
  ⇒ **走的过程中地图就在长**, 不是走完才建。会话一直转到 `STOP` 为止(内部把 rounds 抬到 ≥200);
  收工 = 往会话目录放 `STOP`(页面「停止建图」)。
- **会话可续采**: `--tag <时间戳>` 复用已有 `map_sess_<tag>` 目录 —— `gs_capture.py` 的 `frames.jsonl` 是
  **append** ⇒ 换模式/重启接着采, 前面采到的帧一张不丢(实测同一会话连续累积并跨模式接续)。
- 🔴 **被污染过的会话必须换新 tag, 别在旧会话里接着走**: 每轮数据集是从**整个会话目录**按上限选帧
  ⇒ 前面那段"边走边甩"的废帧会**一直留在池子里**, 之后哪怕用户改成"走一步停一步"走得很规范,
  那几轮 `unique_images`/`static_scene` 仍照旧 FAIL、门继续拒 —— 现场看到的就是"我这次明明停稳了怎么还不出图"。
  定式: 用户说"我重新走一遍"时, **用新 tag 起一轮新会话**(默认时间戳即可), 旧会话**存档不删**
  (事后可用 `--from-recording` 单独复核); 判据 = 新会话首轮那两个 FAIL 消失。
- 🖐 **拖动/示教模式(`operation=drag · mode=manual`)与人工走点完全兼容**: 只读采帧 + TCP 真值照常
  (实测帧龄 0.03s), 不用为此切回自动模式。同时提醒现场: **这个状态下工位页的点动/回点位/空间点按钮一律被
  控制器拒**(前置要求 idle+automatic) —— 人工走点用不到它们, 别去点, 点了只会看到"机器人不空闲"。
- 页面「▶ 开始建图」可整体切到该模式(不用再点🔓授权真动); 回旧的"程序自己跑点"模式用 env 开关重启推流服务。
- 🔴 **从命令行起人工走点: 只有 `POST 8793 /ctl/gs_map {"action":"start"}` 会真启动, `GET` 同一路径回 `not found`**
  —— 该路由只写了 POST 分支(通用前奏已把 body 读走, 别再 `rfile.read` 一次, 会阻塞挂死), 别据此判"端点不存在/这个版本没功能"。
  成功回 `{"ok":true,"armed":true,"msg":"🖐 已启动**人工走点建图**…","log":"…/gs_map/run.log"}`, 并立刻开会话目录
  `zmax_data/gs_assets/map_sess_<ts>/`(含 `frames/` + `frames.jsonl` + `session_meta.json`)。收工用页面「⏹ 停止建图」或往会话放 `STOP`。
- 🔴 **`status.json` 的 `frames`/`last_psnr`/`last_ply` 可能全为 `None`**(旧字段没人写), 拿它判进度会得出"一帧没采";
  真进度看两处: `run.log` 末尾的「独立视点 N/30 (还差 M)」行 · 会话目录里 `frames/` 的唯一图数 vs `frames.jsonl` 条数
  —— 两者差很多 = 去重生效但机器人在原地没动(实测 527 次取图只落 2 张唯一 = 99.6% 重复, 进度停在 1/30),
  这时要催的是「推动机器人平移几个位置」, 不是去查相机或守护。
- 🔴 **人工模式别让 L5 VLM 挡路**: 选点那条链单次最长 300s(硬墙钟预算), 而"该往哪走"在用户手上 ⇒
  人工模式把建议点降级为**纯几何兜底**(`--targets spaces --order novelty`, 瞬时可出), 只当提示、绝不下发。
  实测: 留着 L5 时"第一条建议"卡 75s+ 才出现, 人站在机器前等这个没意义。
- 🔴 **重启 driver 前必须按显式 pid 一并停掉 `gs_capture.py`(孤儿采帧)**: 旧 driver 被 kill 后, 它的
  `--secs 0` 采集子进程**会继续活着**; 再起一个新的 = **两个 capture 往同一个 `frames.jsonl` 追加**
  ⇒ 帧率翻倍(实测 8Hz→17Hz)、帧号/位姿序列互相错插。定式: `gs_map_run` 与 `gs_capture` 两个 pid 都停,
  核实 `ps` 里一个不剩再起新的。
- 🔴 **旧自动模式"建图在跑但臂不动"的第一嫌疑 = 热读白名单缺条目**: 白名单 = 代码常量 ∪
  `data/skills/l2_atomic/ctl_abs_skills.json`(**热读覆盖层, 改完立即生效、不用重启服务**);
  覆盖度兜底偏爱"离已访问视点最远"的点(实测选 `L2.goto_space8`), 这条不在白名单里时腿直接回
  "技能 'X' 不在手动控制白名单里" ⇒ 每轮第一下被拒、采帧白跑。加一行 `"L2.goto_spaceX": "🚀 空间X"` 即修。
- 📊 **"人没动 ⇒ 不训"是正确行为不是故障**: 门判的是**去重后视点**, 人停着不动时 `真正不同视点=1(<30)`
  ⇒ 本轮不训(建库/质检照跑)。要让地图长起来必须真的**动**(平移 + 高度 + 角度), 不是加点位名字。
- 🔴 **动得太快 = 数据自相矛盾 ⇒ 门会拒**(现场看到的就是"我走了半天怎么还不出图"): 快速走位时位姿真值(50Hz 最新值)
  与画面**配错**, 三层门会同时报 `unique_images` FAIL(实测 唯一图 149/400 · 重复率 62.7%) +
  `static_scene` FAIL(同一位姿不同时刻画面差 999/255, 应 <8) ⇒ 本轮不训(建库/质检照跑)。
  定式: **走到位 → 停 1~2 秒 → 再走下一个位置**; 停顿时位姿与画面都稳, 配对准, 那一轮就过门
  (实测出留出 PSNR 33.89dB 那一版正是"人没在猛走"时建的)。宁可少走几步慢一点, 别边走边甩。
- 📈 **把"独立视点 N/门限"当进度条实时报给现场**: 只回一句"视点不足 ⇒ 不训", 人不知道该往哪使劲;
  定式 = 每轮在 `run.log` 与 `status.json.status_line` 同时写 `独立视点 N/30 (还差 M)` —— 走一个**新位置**才 +1,
  原地转不加分(现场据此自查这十几分钟到底攒了几个视点)。实测视点数涨得很快: 人一真动, 3 → 96。
  ⚠️ **两套门槛别混**: driver 的开训门 = **30**, 而质检报告对 `distinct_views` 的建议值是 **≥100**
  (报告里那句"3DGS 建议 ≥100"); 到 30 它会自己开训, 但要真像样就奔 100 走。
  换算给现场: 实测**停一次 ≈ +1~2 个视点**(走 3 步 9→15), 到 30 大约还要十几步。
  走法口径: **绕着同一件工件转一圈**(前/右/后/左, 每格 15~20cm 停一次), 别大范围直线乱走 ——
  孤立视点彼此视锥不重叠, 门照样拒。
- 📊 **现场问"我走了几步 / 够不够"时, 从 `frames.jsonl` 客观报数, 不凭印象**: 位姿按 5mm 量化成簇出
  **停驻档**(样本 ≥15 才算一档) · 算 x/y/z 跨度 · 四元数两两夹角给姿态覆盖; 再抽每档代表帧算
  **纹理指标**(相邻差分均值) 判"这几档有料没料": 实测对着工件的档 5.0~6.8, 抬到高处对着空处只有 3.6~4.5,
  近黑/纯色 <1 ⇒ 能当场告诉现场"这几档白停了、该降回去"。
  ⚠️ **姿态覆盖用四元数夹角, 不要读欧拉角跨度**: 欧拉角有 ±π 环绕假象(实测 `rx` 跨度会报 359.6°, 真实最大夹角只有 36°)。
- 🛑 **跨度够了就收工, 别让现场无限走**: 门是**视点 ≥30 · 跨度 ≥150mm**, 实测 12~20 个停驻档就远超(跨度 400~980mm)
  ⇒ 到达这个量级后要提质只能靠**新区域 / 新高度 / 新角度**, 同一平面再加档收益递减;
  收工顺序固定: 放 `STOP` → 确认采集进程退出 + `capture_summary.json` 落了 → **等在用训练退出**再重建数据集
  (就是上面那条撞崩坑) → 全量重训 → 质量门。
- 📎 走点记账: `scripts/gs_walk_steps.py`(只读每秒采一次 TCP 真值, 位姿在 3mm 内稳 ≥1s 且距上一笔 ≥20mm
  ⇒ 记一"步": 序号/时刻/坐标/距上步 mm, 落 `/tmp/gs_walk_steps.jsonl`)。现场问"我走了几步/停够没停够"
  时用它出客观清单(不用凭印象), 也是"走一步停一步"纪律的取证。
- 📋 日志/状态: `~/zmax_data/gs_map/run.log`(逐步留痕) + `~/zmax_data/gs_map/status.json`
  (`step=walk` + 建议视点行, 页面轮询这个文件)。**起后台跑时把 stdout 重定向到 run.log**,
  否则页面日志区看不到新行(状态仍会走 status.json)。

### 🙋 用户说「重新采」「你自己能动么」—— 先给三条路, 别直接下发动作

补采数据这类活, 用户问的往往是**能力**; 回答要有明确的能力边界, 不要空承诺也不要含糊。

1. **先读机器人状态定能力**, 不靠印象: `~/zmax_data/rokae_sdk/tcp_out/state.json` 的 `power`/`mode`(实测常见 `power:on + mode:manual`)
   —— `manual` 下发不了运动, 要程序化动臂必须先切 automatic 且过授权闸(授权只从 8793 点)。
2. **采集器是被动的**: `tools/gs_capture.py` 只做「拉 JPEG + 记位姿 + 配成对」, 一行运动指令都没有
   (`tools/gs_autocap_daemon.py` 同理, 铁律是"不下发任何机械臂指令") ⇒ "有采集脚本" ≠ "能自己扫场"。
3. **三条路, 按代价排序报给用户**:
   | 路 | 前提 | 代价 |
   |---|---|---|
   | 人拖/示教模式, 我采 | 无(manual 本来就是拖拽模式, 零授权零下发) | 用户手上花 30~60 秒 |
   | 助手规划轨迹 + 自己下发 | 切 automatic + 8793 授权 + 点位表先给用户过目 + 现场无未决报警 | 新点位属"老倪先做"范畴, 且要过碰撞自检 |
   | 固定机(D435)采 | 免动臂 | 单视角, 覆盖不足 |
   推荐手拖那条: 零风险、最快, 而且**采到的位姿就是从真手臂读的**, 不用重标。
4. **拖之前先给动作口径**(否则采回来还是废数据): 慢(<80mm/s) · 料盘/工件占画面 ≥1/3 · **别贴脸**(D405 最近 ~7cm) ·
   绕同一件工件走一圈(别大范围直线) · 累计转角 ≥180°。
5. **跨机训练的交接序列**(采集在工位机、训练在边缘机时, 实测可用):
   `gs_capture.py --out <会话> --hz 8 --secs 0` → 放 `STOP` 或按显式 pid 停 →
   `tools/gs_dataset.py --session <会话> --out <ds> --max-frames 300`(**用系统 python3**, 它要 cv2) →
   `rsync -a <ds>/ <边缘机>:<gs_rt>/ds_<名>/` → 边缘机 `run_gs_train_intel.sh --data … --out … --steps … --init-points …`。
   ⚠️ 这与上面 §5b「训练出口必须落在采集机自己身上」**不冲突**: 那条管的是**自动采集守护的自动提交**(POST 到别的机),
   手动补采走 rsync 把数据集搬过去再训是正常的。
6. **产出换算口径(报给用户, 别拿原始帧数充数)**: 8Hz 采 + 人慢慢拖一圈, 实测 **596 原始帧 → 唯一视角只有 141**(按位姿去重),
   位姿跨度 x121/y160/z119mm, 手眼残差 0.322mm; 141 张图 ≈ 14MB。**视差基线 160mm 偏小**(要细节理想 ≥300mm),
   这个数要在开训前就告诉用户, 并给一句"不够就下一圈绕大半径横移"的补救路径, 而不是训完再解释为什么还是不够清楚。

## 在线渲染推流: Intel 渲 → 4060 只显示 · 视角跟随手臂相机 (2026-10-25 落地)

### 🔧 550C 3DGS 跑在哪套环境 / 怎么启停（先认环境，别在 4060 上找渲染进程）

- **渲染和训练都在 550C 的 Intel Arc B390 XPU 上**，工位机/4060 只做代理显示；本机 `gui-venv311` 里 `torch 2.7.1+cu128 + gsplat 1.5.3` 是 CUDA 备件，实际没有 `gs_train/gs_render` 进程。
- 550C 的 3DGS venv = `/home/intel/gsxpu-venv`：Python 3.12.3 · `torch 2.10.0+xpu` · `gsplat 1.5.3+pt210xpu`（SYCL 后端，import 时打印 `gsplat: Using SYCL XPU backend.`）· `numpy 2.2.6`；无 IPEX/numba。自证一行：`/home/intel/gsxpu-venv/bin/python -c "import torch,gsplat;print(torch.__version__, torch.xpu.is_available(), gsplat.__version__)"`。
- 550C systemd 单元（`ssh intel@10.163.149.123` 或 `intel-corp`，`sudo -n` 可用）：
  - `zmax-gs-render-stream.service` → 8816，常驻壳 `/home/intel/zmax_map/tools/gs_render_loop.sh`（按 PSNR 挑资产、LIFE 轮换，起 `gs_render_stream_intel.py`）
  - `zmax-gs-train-intel.service` → 8814，入口 `/usr/bin/python3 .../gs_train_service_intel.py --port 8814`，内部用 `gsxpu-venv` 跑 `gs_train.py`
  - `zmax-gs-autocap.service` → 8806 自动采集 · `zmax-gs-autotrain.service` 自动训练编排
- 启停/看状态：
  ```bash
  sudo systemctl start zmax-gs-render-stream.service   # 渲染 8816
  sudo systemctl start zmax-gs-train-intel.service     # 训练 8814
  sudo systemctl start zmax-gs-autocap.service zmax-gs-autotrain.service
  systemctl status zmax-gs-render-stream.service --no-pager
  journalctl -u zmax-gs-render-stream.service -n 50 --no-pager
  curl -s http://10.163.149.123:8816/health             # gaussians/fps/dev=xpu/age_s
  curl -s http://10.163.149.123:8814/health             # gpu/busy/jobs
  curl -s http://10.163.149.123:8806/health             # 采集会话
  ```
- 不走 systemd 手起渲染（**先停 unit，否则 8816 被占**）：
  ```bash
  /home/intel/gsxpu-venv/bin/python /home/intel/zmax_map/tools/gs_render_stream_intel.py \
    --ply /home/intel/zmax_data/gs_rt/out_merged_3k/gs.ply \
    --cameras /home/intel/zmax_data/gs_rt/ds_merged_1124/cameras.json \
    --report /home/intel/zmax_data/gs_rt/out_merged_3k/train_report.json \
    --port 8816 --fps 6 --width 960 --quality 92 --sync off
  # 或走轮换壳（端口/帧率/宽度/LIFE 由 env 传）
  GSRENDER_PORT=8816 GSRENDER_FPS=6 GSRENDER_WIDTH=960 GSRENDER_LIFE=900 \
    bash /home/intel/zmax_map/tools/gs_render_loop.sh
  ```
- 判活认内容不认 `is-active`：`8814 /health` 的 `dev=xpu`/`gpu` + `8816 /health` 的 `gaussians>0, fps>0, age_s` 秒级 + `/frame.jpg` 非 18 字节占位帧；页面那格先看 `8793 /gs/live/health`（代理到 550C:8816），再往下查渲染。

老倪两条原话即架构铁律: 「把建好的图送到这里, 本来就有实景查看器」+「**4060 只是显示, 而 intel 要渲染好, 推流过来**」
以及「现在的手臂相机没有动, 你要将 **3DGS 的视角与手臂相机同步**」。页面文案统一叫**「手臂相机」**(他明确要求把「机器人臂上 D405」改名, 不再露出 D405)。

链路三段(每段可单独判活):
```
Intel XPU  tools/gs_render_stream_intel.py --ply --cameras --report --handeye --sync auto --port 8816
           gsplat + torch.xpu 逐帧栅格化 → /frame.jpg · /stream.mjpg · /health
4060       systemd zmax-intel-gsrender-tunnel  (ssh -L 127.0.0.1:8816:<intel>:8816)
8793       /gs/live.jpg 仅代理取帧(本机零渲染) · /gs/live/health 透传
页面       3DGS 那格 <img> 每 260ms 拉一帧(先 new Image() 预热再换 src, 防闪烁); 标题行报 高斯数/fps/帧龄/视角/位姿龄
```
实测: 280,452 高斯 · 5~6fps · 位姿龄 **0.008s** · 单帧 21KB · 端到端 0.31s。

- 🔴 **station 那格"什么都没有"先查渲染流, 不要怀疑图没建**: 判据一条命令 ——
  `curl -s :8793/gs/live/health` 若回 `{"ok":false,"err":"[Errno 104] Connection reset by peer"}` 而
  `/gs/live.jpg` 是 `503`, 就是**边缘机侧渲染进程没在跑**(隧道在不在用 `ss -ltnp \| grep 8816` 分开看);
  `ok:true` + 小 `age_s` 才说明是页面/浏览器侧的问题。资产本身照旧用 `/gs/list` + `.splat` 字节数单独验,
  两条链别混着猜。
  - 🔴 **别拿日志里最后一个 traceback 当现役代码的错**: 实测渲染流日志末尾就是
  `build_path … KeyError: 't'`, 而现役源文件里 `c["t"]` **出现 0 次**(早已改成 `T_cam2world[:3,3]`), `cameras.json` 也没有 `t` 字段
  ⇒ 那段 traceback 是**旧版本留下的历史行**, 真因只是进程没在跑。它极易把排查带进"去修一个不存在的代码 bug"。
  定式: 见到 traceback 先 `grep -c '<报错那行的表达式>' <现役源文件>`, **0 次就判"历史残留"**、直接查进程/端口/上游;
  只有现役代码里真存在该表达式才当代码 bug。**log 是流水账不是代码快照** —— 同理看 `journalctl -u <unit>` 也要把
  最后一条的**时间戳**与本次进程启动时刻对一下, 早于启动就是上一轮的事。
- 🔴 **只把 `gs_render_stream_intel.py` 放盘上 ≠ 有人拉它**: 这个渲染器要显式 `--ply/--cameras/--report`,
  而实时建图每轮产出新目录 ⇒ 需要一个"挑最新完整轮次 + 定时轮换"的壳才装得成常驻服务; 缺壳时服务不存在,
  症状正是上面那条 503(现场看到的只是"空白一坨", 不会报错)。
  📎 现成壳: `scripts/gs_render_loop.sh`(按**质量**挑 `out_<ts>` + 同名 `ds_<ts>/cameras.json`, `LIFE` 秒轮换,
  死了 5s 重起, 带可用内存闸), 包成 systemd 单元 + `enable --now`, 端口 8816。验收 = 单元 `active` + 日志出现
  `载入 N 个高斯 · dev=xpu` + 从 8793 侧回读 `/gs/live/health` 的 `gaussians/fps/age_s`。

- 🔴 **切资产走三道闸, 不要先动生产端口**: ①候选 ply 先起在**旁路端口**(如 `--port 8821`)
  ②轮它 `/health` 与 `/frame.jpg`: `ok:true` + 帧字节数 >10KB 且非黑 ③才停掉 8816 上的旧进程换上新的。
  直接拿生产端口试新资产 = 试失败就当场把画面弄成空白(用户马上看到 3DGS 那格没了), 而且旧进程一停, 恢复得重新拉一遍。
  旁路验证只需三十秒, 省的是现场空白期。
- 🔴 **旁路一旦报 `IndexError: shape mismatch: shapes [0], [0, 2]`, 先 `grep` 本表与 `references/` 再动手(这个签名本技能已有定式, 不知道也会白烧一个半小时), 并先分清是“后端退化”还是“高斯全在视野外”—— 两者报同一个错**:
  报错点固定在 `gsplat/rendering.py` 的 `opacities.view(B, N)[batch_ids, gaussian_ids]`, 真因是 **nnz=0**(一个高斯都没投影到画面里)。
  拿完整 traceback 才能分(渲染服务的 `except` 只把 `str(e)` 存进 health 的 `err`, 会丢栈): 在 `STATE["err"] = ...` 那行前插
  `traceback.print_exc()` 再跑, 就能看到是哪一行。
  ⚠️ **排除“后端退化”不必靠猜, 三条交叉实验 15 分钟就能定**: A=老ply+老cameras(基线应能渲) · B=新ply+新cameras ·
  C=新ply+老cameras · D=老ply+新cameras。**C 挂 D 通 ⇒ 是 ply/位姿问题, 不是 cameras 解析**; A 通 B/C 挂 ⇒ 别去查归一化/SH/宽度。
  实测真因(**这条比“后端退化”更常见, 先查它**): `cameras.json` 的内参是 **640×480 口径**(fx=387.9 cx=319.4) 而实际图是 **848×480**
  ⇒ 训练时用错内参投影 848 的图, 高斯为了拟合被优化到**错误位置**; 用正确 K 渲染时它们全在视野外 ⇒ nnz=0 ⇒ 这个 IndexError。
  同一根因也解释“训练完还是糊”。修法 = 按 `sx=W_img/W_cal` 重算 K(实测 387.93→**514.00**、319.35→**423.14**, 与能跑那份的 513.21/422.49 交叉验证一致),
  **并重训**(旧 ply 是用错内参训出来的, 换了 K 也渲不出来)。判据: 500 步/50k 快速验证能出 `ok:true` + 非 18 字节帧, 再开长训。
  📎 完整诊断脚本见 `references/ply-indexerror-bisect.md`。
- 🔴 **但别只把它当"后端退化"就收工, 也别先重算归一化/SH/分辨率 —— 按这个顺序量两件事**:
  归一化不一致 / SH 阶数 / 渲染宽度这三条实测**都与它无关**(两个 ply 同构 38 属性 · 24 个 f_rest · `cameras.json` 归一化重算后照样报 · width 848 无效), 沿着它们查会白烧一个半小时。
  真正要先量的: ①**内参口径 vs 图片真实像素**(见上一条) ②**当前相机中心是否落在训练覆盖范围内**(见下一条)。
  ⚠️ **别自己发明归一化参数救场**: 若 `train_report.json` 的 `normalize` 已是恒等(`center=[0,0,0] S=1.0`), 说明 `cameras.json` 的 `T` 本来就在 ply 的空间里 ⇒ 再给实时位姿加一套 `--live-norm-center/--live-norm-s` 就是**双重归一化**, 实测直接把这个视角打到视野外并同样报这个 IndexError。判据: 先读 `normalize`, 是恒等就**一个参数都别加**。
- 🔴 **实时推流"满屏尖刺"= 相机中心在训练覆盖区之外, 不是渲染 bug、也不是模型坏**: 判据 = 用 TCP 真值 + 手眼算 `Tcw = inv(T_base2tcp @ T_cam2tool)` 的 `[:3,3]`, 与 `cameras.json` 全部 `T_cam2world[:3,3]` 的 min/max **逐轴**比。
  实测 `y=-0.792` 而训练范围 `y -0.401~0.551`(超 391mm, x/z 都在内) ⇒ 该视角零高斯, 渲出来就是放射状尖刺, 而同一模型在 holdout 视角上 31dB 很清晰。
  处置: 要真跟随就把臂沿越界那一轴移回覆盖区(实测 ~400mm, 需授权); **臂不能动时用 `--path-mode cam`** —— 按 `cameras.json` 原序回放采集位姿(全是训练过的视角, 必然清晰), 以 `/health` 的 `src=cam` / `arm` 区分当前是哪一种。
  ⚠️ **别用"截取 ply 前 N 个高斯"去二分找阈值**: 实测完整 640,999 个能渲(fps 1.7), 而截到前 5 万/10 万/20 万**全挂** —— 前缀里多是飞点/背景, 截断等于把场景删了 ⇒ 由此得出的"高斯数阈值"是假的。
- 🔴 **`pkill -f <渲染器>` 杀不干净 `setsid`/`nohup` 起的孤儿, 而新进程 bind 失败是静默的**:
  症状 = 你明明用新 ply 起了一遍, `/health` 一直报旧的高斯数。真因 = 孤儿还占着端口, 新进程
  `OSError: [Errno 98] Address already in use` 退掉, 而你访问的是**旧进程**。
  判据只看端口主人: `sudo ss -ltnp | grep :8816` 取 pid → `tr '\0' ' ' < /proc/<pid>/cmdline` 读它的 `--ply`
  —— 与实际在役文件不符就是没换成功。杀也用这个 pid 杀(`kill -9 <pid>`), 不要靠模式匹配。
- 🔴 **挑资产按 PSNR, 不按 mtime**: 实时建图每轮 400~600 步出的图(12~13.6dB)永远比跑满 3000 步的那版(15dB+)糊,
  壳若"取最新一轮"就把最糊的推上墙。定式 = 扫所有完整候选(`out_*/` 与训练队列 `jobs/*/out/`, 都要有
  `gs.ply`+`train_report.json`+同名 `cameras.json`), 按 `psnr_holdout_db` 取最高。
- 🔴 **「新模型训练完了」≠「在役已经换了」—— 先读渲染进程 argv 里的 `--ply`, 确认在役到底是哪一版**: 训练产物落在 `out_<ts>/gs.ply`, 而在役渲染是**启动时用 `--ply` 定死**的常驻进程, 训完不会自己换(只有 `gs_render_loop.sh` 那类轮换壳会按 PSNR 重挑)。
  判据一条命令, 不靠猜: `ps aux | grep -o '\-\-ply [^ ]*' | sort -u` —— 实测新资产 21:48 就出完了(留出 20.88dB), 而渲染进程 argv 仍指几小时前 100k 的旧目录 ⇒ 用户说的「还是很模糊」根本不是新模型的结果, 拿新 PSNR 去解释等于答非所问。
  回答「换新模型了没」必须给三件: **在役 ply 的路径与 mtime · 最新训练 out 的 PSNR/步数/高斯数 · 两者是不是同一份**; 不是同一份就明说「训完了但没切」并给切/不切的判据。
- 🔴 **用户说「3DGS 质量太差 / 刷新了还是不好」先核页面当前加载的是哪一版**, 别马上调训练: 资产列表的 "latest" 是
  按 `gs.splat` **mtime** 排的 ⇒ 一轮 400 步的实时重建(实测 12.82dB/3.1MB)会盖过跑满 24000 步的成品(17.22dB/13.6MB),
  页面进来就吃最糊的那份。三步定位: ①`/gs/list` 的 latest 是哪一版 ②它的步数/高斯数/留出 PSNR ③在役最好的那版是多少。
  定式 = 把低质量的实时轮**移出资产根**(如 `zmax_data/gs_assets_stale/<名>_400step_12.8dB`)让列表按真实质量回退,
  **不要 `touch` 改 mtime 去骗排序**(面板上的"建图时间"会变成谎话), 移完回读 `/gs/list` 确认 latest 变了再让人刷新。
- 🔴 **同一条道理也适用于实时发布本身**: 实时轮次无条件覆写 `rt_live` ⇒ 12dB 的那轮会把 15dB 的抢成 `latest`,
  用户刚看完好图再刷一次就变糊(现场原话“怎么模糊了, 没训练成功么”)。要么发布前过一道
  “优于现役 PSNR 才换”的门(参考 `tools/gs_retrain_swap.py` 的 `--baseline`), 要么把实时轮次发到
  `rt_<psnr>` 这类**不抢 latest** 的名字下、由壳按质量挑。
- 🔴 **但候选必须限同一场景、且时间窗要跨零点**: 老 job 是**别的场景/别的标定**, PSNR 再高(实测 10-30 那个 job 排第一)
  渲出来也是另一个工位 ⇒ 必须过滤。但过滤写成 `date.fromtimestamp(mtime) == date.today()` 会在**过了零点之后
  把昨晚刚训好的资产全部滤掉** ⇒ 候选集空或回落到更老那份, 现场看就是"改了没生效 / 重启了还是旧的"。
  定式 = **最近 48 小时**窗口(`(now - mtime) > 172800` 才跳过), 既跨零点又不捞进别的场景。
  判据: 日志里打"选中 <job> PSNR留出 x.xx dB", 与 `/gs/list` 报的那一版对得上。
- 🔴 **模糊别先怪分辨率**: 实测 640×480 提到 960×720 后清晰度(拉普拉斯方差)只从 **1.5 → 1.9**,
  而换更高质量资产(400步12.45dB → 3000步15.5dB)立刻变成 **4.4** ⇒ **糊的主因是模型/覆盖, 不是渲染尺寸**。
  口径: `cv2.Laplacian(gray, CV_64F).var()` 在 1~2 量级 = 明显糊; 先用它对齐"是不是渲染参数的问题", 再谈提分辨率。
- 🔴 **环绕路径(tour)必然在没拍过的角度糊**: 一圈 300 帧绕过去, 离开采集锥(光轴夹角 >30°)就只能糊 ——
  这是 3DGS 的固有性质。要"清晰"只有两条: 视角贴着采集位姿/锥内, 或者补采新视角;
  向用户解释时把"模型 15dB"与"环绕到未覆盖角度"分开说, 别让他以为是渲染 bug。
- 🔴 **推流不可用时这格要自动降级, 不许留空白**: 进页先 `fetch('gs/live/health')`, 不 `ok` 就自动把
  退回**静态重建图**(`/gs_render.png` 这类, 十几~几十 KB, 15s 带 cache-buster 刷一次)—— **不要**退回 `/gsview` iframe
  (同页还挂着 5~6 路 MJPEG, 再叠一个 WebGL 渲 6 万高斯就把整页拖卡, 现场只会说"太卡啦"), 再在说明行写"推流暂不可用 ⇒ 已切浏览器端"。
  这条是**交付面的兜底**: 用户看不到图时不会去猜是隧道/渲染/资产哪一层, 他只会说"什么都没有"。

- 🔴 **不要拿浏览器端 splat 渲染当交付面**: 那要拉几十 MB 且占宿主页主线程; 服务端渲一帧 JPEG 只有几十 KB。
- 🔴 **同步公式必须与采集同式**: `T_cam2world = inv(T_base2tcp @ T_cam2tool)`, 手眼取 `~/zmax_map/models/handeye_state.json`
  (|t|=244.1mm · 残差 0.06mm)。位姿源 `/robot/tcp_pose`(PoseStamped 50Hz) —— **Intel(192.168.23.70) 可直接订阅**, 不必绕 Orin。
  自检口径: 反推 `X_implied = inv(T_base2tcp) @ inv(T_cam2world)` 应在 202 帧上**逐帧恒定**(实测 t=[214.7,12.5,-115.3]mm、旋转漂移 0.00°)。
  ⚠️ 相机中心是 `-R^T t`, **不是** `T_cam2world[:3,3]`; 用错会算出手眼 812mm(真值 244mm)从而误判"位姿数据不自洽"。
- **两个解释器解耦**: rclpy 只在 `/opt/ros/jazzy`(系统 python3), 渲染在 `gsxpu-venv` ⇒ ROS 侧单独进程写 `/tmp/arm_tcp_pose.json`
  (原子 `os.replace`, 50Hz), 渲染侧每帧读文件。混装会报 `ImportError: numpy.core.multiarray failed to import`。
  ⚠️ 同理**渲染器里别 `import cv2`** —— 该 venv 的 numpy 2.x 与系统 cv2(numpy1.x 编的)不兼容, 逐帧 JPEG 一律用 `PIL.Image.save(BytesIO, quality=…)`。
- 位姿龄 >0.8s 自动退回环绕路径并在 `/health` 标 `src=tour` —— 不拿旧位姿冒充同步。
- 🔴 **「手臂没动, 画面自己在转」= 渲染机上位姿文件不存在/过期, 渲染器退回了 tour(环绕路径), 不是模型或相机出错**:
  去掉所有 "画面在动" 的猜想, 先读 `:8816/health` 的 `src`/`view`/`pose_age_s` —— `src="tour" · view="环绕路径"`
  就是没位姿。位姿文件是**渲染机本地路径**(`/tmp/arm_tcp_pose.json`), 不会自己出现。
  修法 = 在渲染机上跑一个只读转中继: 轮询工位机的真值端点(`http://<工作机>:8797/api/tcp`, 5Hz),
  校验 `ok && !stale && age_s<2 && len(quat)==4` 后原子写 `{"ts": epoch, "t": [x,y,z], "q": [x,y,z,w]}`; 再把渲染器参数加 `--sync on`。
  **验收两条都是硬指标**: `health` 的 `src="arm"` + `pose_age_s` 秒级; 以及**间隔几秒取两帧 `frame.jpg` 的 md5 必须相同**
  (臂不动 ⇒ 画面不动)。只改中继不重启渲染器不生效; 渲染壳是常驻进程, 改参数要重启壳。
  🔴 **中继必须做成 systemd 单元(`Restart=always`), 不能用 `ssh host 'nohup … &'` 起**: 会话一断它就死,
  而残留的僵实例让 `pgrep -c` 仍回 1 —— 判活只能看**它写的那个文件**(`/tmp/arm_tcp_pose.json`)的 mtime 龄,
  文件停几小时 = 中继早死了(症状正是渲染器悄悄退回 tour, 而 `pgrep` 一直"有进程")。
  单元 `ExecStart=<python> <relay>.py` + `Restart=always`, 起完回读 `systemctl is-active` **和** 文件 mtime 新鲜度两条。
- 🔴 **改常驻壳的参数前先看它是不是 root 拥有**: `gs_render_loop.sh` 这类常驻壳可能是 root 跑的 ⇒ 非 root 写会
  `PermissionError`(而非语法错); 用 `sudo -n` 改并先 `cp` 一份 `.bak_<标签>`。⚠️ 已启动的 bash 壳会按**已读过的字节偏移**继续执行,
  直接改文件可能让它从中间错位执行 ⇒ **先停壳与它拉起的流进程, 改完再启**, 不要热改。

- 🔴 **代理基址要与实际监听对账，能直连就别依赖隧道**: 实测 `/gs/live.jpg` 回 503、`/gs/live/health` 回
  `{"ok":false,"err":"Connection refused"}`，而边缘机 `:8816/frame.jpg` 直连 200/11.4KB ⇒ 根因是代理里**写死**
  `http://127.0.0.1:8816`，而本机根本没有 8816 的隧道（只开了 8812）。页面 health 不 `ok` 就自动退回静态
  `gs_render.png`，于是现场看到的是"一张不动的旧图"或空白，且不会报错。
  定式：基址做成环境变量，默认**直连边缘机** `http://<edge>:8816`（该端口绑 `0.0.0.0`，本机可达），
  改完重启服务并回读：`/gs/live.jpg` 字节数 + `/gs/live/health` 的 `ok/fps/age_s`（修前 503/0B·refused，修后 200/11.6KB·ok:true）。
  判据不能只看页面空不空 —— 先分清"隧道没开"与"渲染进程没跑"（`ss -ltnp | grep 8816` 是前者，`ok:false` + 直连 200 是前者）。

### 判"没对上"用三视角, 不要去猜外参
同一帧渲三次, 只看亮度与黑像素占比: A=实时位姿 · B=实时**位置**+最近采集帧的**姿态** · C=最近采集帧完整位姿。
```
A 35.7 · 黑 66.2%    B 92.7 · 黑 13.0%    C 99.4 · 黑 7.8%     (A 的相机中心离最近采集位 65mm, 两光轴差 50°)
```
**A 暗 B 亮 ⇒ 位置与外参都对, 差的是那 50° 姿态方向从没采集过**(模型覆盖问题) —— 别去调标定、也别调曝光。B≈C 且都暗 ⇒ 模型质量/覆盖整体不足。
🔴 **覆盖判据用「光轴与采集锥平均夹角」, 不要用位移**: 实测同一位姿只把臂挪 80mm + 转 64°, 夹角 **50.0° → 15.7°** ⇒
渲染亮度 35.7 → **81.9**、黑像素 66.2% → **25.3%**(同模型同分辨, 只改视角)。经验线: 夹角 >30° 基本半屏空, <20° 才看得成东西;
所以「视角同步但画面黑」先报这个夹角, 它是**数据覆盖**指标, 不是标定指标。
⚠️ 图像复核(VLM)看到半屏黑会断言"外参/轴序错", **那只是猜测且实测被推翻**: 同一模型用采集位姿渲帧 vs 当帧真值 = 14.55/15.55/12.90dB
(均值 14.33, 与报告 holdout 15.26 同量级) ⇒ 链路正确。VLM 结论只当线索, 定因必须给一条能证伪的判据。
工具: `tools/gs_view_triage.py` · `tools/gs_render_pose_check.py`。

### 飞点剪枝(提升观感的第一刀, 不用重训)
腕相机只扫 0.2×0.3m, 模型却铺到 ±3.4m。`tools/gs_prune_floaters.py` 三判据: **稳健质心**(不透明度加权中位数, 不被飞点拉偏)
+ `sigmoid(opacity)<0.02` + `exp(scale)>0.30m` + `r>1.2m` ⇒ 实测剪掉 **34.9%**(280,452→182,605), 推流直接换 pruned ply。
判据看**分布**(「质心 1.0m 内占 76%」)而不是 min/max 包围盒 —— 后者被个别飞点撑爆。

### 欠训练 vs 数据不够

- 🔴 **判「欠拟合还是位姿错」用「渲染 vs 原图」清晰度比, 比只看 PSNR 快且不骗人**: 取同一视角的
  `renders/holdout_XX.png` 与 `holdout_XX_gt.png`, 各算 `cv2.Laplacian(gray, CV_64F).var()`。
  实测好资产 渲染 **44.7** / 原图 **616**、**61.9** / **243**(有结构); 同一天 3000 步那两份 渲染 **1.8** / 原图 **70.2**、**2.0** / **88.5** ——
  均值亮度接近却**零结构**(模型学成了“输出每帧平均色”) ⇒ 比值 <0.05 直接判“没学到几何”, **但别据此一票否决「加步数」**: 先做一次只加步数的对照 —— 同一份 900 帧数据 3000→12000 步实测 渲染/原图比 **0.026 → 0.29**(渲染 1.8→23.0 · 留出 PSNR 15.54→16.36), 结构长出来 = 欠拟合(继续加步数/加视角); 仍停在 1~2 量级才转头查位姿与覆盖。同时把数据集的训练图也量一遍(实测 64~70 = 输入清晰)就能把“采集曝光糊”与“模型/位姿问题”当场分开。
- 判据顺序: 渲染/原图比 → 训练视角 vs 留出 → 位姿时间戳配对(帧与臂位姿是否错帧)。三步走完再动超参。
`train_report.json` 的 `steps` · `refine_stop_iter` · loss 是否收敛三样一起看: 实测 3000 步 + `refine_stop_iter=1500`
(默认按 `min(steps,15000)*0.5` 算) ⇒ loss 0.127 仍在跳、渲染只能看大色块。补法 30k 步 + `--sh-degree 3 --refine-stop 15000`;
但**它只提清晰度, 提不了覆盖** —— 覆盖缺就得真去采。Intel XPU 步速现量: 3000 步≈0.18s/步; 30k 且推流同时在跑时≈0.47s/步(≈3.5h)。
📎 **重训完自动接管** `tools/gs_retrain_swap.py --job <id> --baseline <现役 PSNR> --run`: 等训练进程退出 → 读
`train_report.json` → **优于基线才换 --ply 重启渲染器并归档资产, 不优就明确记「不切换」**(守住"有提升而非仅不回退"的门);
不带 `--run` 是只体检(不等待不改动)。日志落 `~/.hermes/cache/scratch/retrain_swap.log`, 起它时用 `background=true` 长驻。

### 运维坑
| 坑 | 症状 | 修法 |
|---|---|---|
| `pgrep -f gs_render_stream_intel.py` 判活/杀进程 | 计数恒为 1, 或 kill 之后自己的 ssh 会话直接断 | 命令串里也含这个模式 ⇒ **匹配到自己**; 用 pidfile(`echo $$ > /tmp/gsstream.pid` 后 `exec python …`)或按端口 `ss -ltnp` 取 pid |
| **`pgrep -f <脚本名>` 判"有没有在跑"时命中常驻服务进程** | 守护反复打"有其它训练在跑, 等它结束"、待训帧数一直涨, 而队列 `/health` 明明 `busy:false` | 子是串匹配: `gs_train.py` 会命中 `gs_train_service_intel.py` ⇒ 恒 true。改 `pgrep -af 'gs_train\.py' \| grep -v gs_train_service`; 任何 `pgrep -f` 判活都先列出命中的完整命令行(`pgrep -af`)再下结论。**第三种形态 = 自己的 ssh/bash 命令行本身含该模式**: `ssh host "…pgrep -af 'gs_train.py' \| grep -c <out名>…"` 里两个串都在自己命令行上 ⇒ 永远判"还在跑"(实测守望白等 4 小时直到超时, 训练早已完成)。模式串用 `[.]` 断自身匹配(如 `gs_train[.]py`)+ `grep -v pgrep`。⚠️ **但 `[.]` 只在"命令行里就只出现模式串"时有效** —— 同一条 ssh 命令里若还写着**原文件名**(如 `nohup python … rs_sdk_hd.py`), bash 包装进程照样命中 ⇒ `pkill -f` 把自己那条 ssh 一起杀掉(exit 255、会话直接断)。杀这类进程一律**按端口取 pid**: `ss -ltnp \| grep ':<port>' \| grep -o 'pid=[0-9]*' \| cut -d= -f2`, 再 `kill -9` |
| 重启时旧实例还占 :8816 | 新进程 `OSError: [Errno 98] Address already in use`, 而 `/health` 仍回旧数据(甚至旧的 `src/err`) | 先按端口取 pid 杀掉再起; 否则会以为"改了没生效", 实际看的是旧实例 |
| 训练与推流同时在 XPU 上 | 小高斯数(10 万)时只是 fps 掉、步速 0.42→0.47s/步 | 那一档可接受; 但**加分辨率/加帧率就是另一回事**(见下一条) |
| 🔴 **训练占着 XPU 时去切大资产 ⇒ 渲染进程卡在初始化, 不是慢** | `/frame.jpg` 长期回 18 字节 `still initializing`、进程 31 线程全卡在 `poll_schedule_timeout`、`pcpu` 近 0; 日志停在"载入 N 个高斯"之前 | 高斯数上到 20 万量级时, 渲染与训练抢同一块 XPU 会**卡在设备上传那一步**(不是掉帧、不是等相机)。判据: `ps -o etime,pcpu,stat` + `cat /proc/<pid>/stack` 看是不是 poll。
**没有 CPU 兜底**: 给渲染器加设备开关后走 cpu 实测直接报 `RuntimeError: means must be a XPU tensor` —— 这套 gsplat 的核是 SYCL 编的, 换设备不成立 ⇒ **要切资产就得先把 XPU 腾出来**(停训练/等它跑完), 不要指望降级到 CPU。 |
| 🔴 **推流拉高分辨率 + 训练同跑 ⇒ 把工位机压死** | `Mem:` 总 30G **全用满**、load 从 28 冲到 **50**、**sshd 都 banner timeout**(ping 通但 22/8806/8811/8814/8816 全不应答)、页面那格跟着黑 | 实测把推流从 640×480 提到 960×720@8fps + 实时建图在训 ⇒ 整机 thrash。定式: 渲染前先看 `MemAvailable`, 低于阈值(实测取 6G)**先不渲**; 降载顺序 = 降分辨率 → 降 fps → 停推流退回浏览器端查看器。ssh 抛 banner timeout 时要**重试循环**(`for i in …; do ssh … && break; sleep 15; done`), 别当成机器挂了 —— OOM 释放后会自己回来 |
| 跨机 `scp` 大 ply | 读回报 `buffer size must be a multiple of element size` | 文件被**截断**(实测 37,340,160B vs 实际 42.6MB) ⇒ 核对字节数后重传, 不要怀疑 ply 解析器 |
| 改了渲染器代码但页面没变 | — | 渲染器是 **systemd/pidfile 常驻**, 必须重启; 页面/JS 是热读, 只需刷新 |
| **改了壳脚本里的默认分辨率/fps, 重启后 `/health` 还是旧值** | 脚本里写着 `${GSRENDER_WIDTH:-960}`, 实际进程 argv 仍是 `--width 640 --fps 3` | 这些值不是从脚本默认来的: `tr '\0' '\n' < /proc/<pid>/environ \| grep -i gsrender` 一读就见 `GSRENDER_*` 来自 systemd **drop-in**(`/etc/systemd/system/<unit>.d/*.conf`, 覆盖 unit 与脚本默认)。改 drop-in → `daemon-reload` → restart; 判据认 `/health` 的 `w/h/fps` **和** `ps -o args=` 的真实 argv, 不认脚本里的默认值。⚠️ 同时确认**只有一个壳**: 旧壳还占着端口时新壳静默启动失败, 现场就是"改了没生效" |
| `timeout N ssh host '… ; sleep N ; tail …'` | 拿不到任何输出(命令 exit 0 但空), 像"远端没反应" | `timeout` 把**自己的 ssh 会话**在 sleep 结束前砍了 ⇒ 启动与取值拆两次调用: 一次 detached 起(`setsid nohup … &`, 立刻返回), 另一次再读 health/日志 |
| 远端命令里嵌 `python3 -c "…$VAR…"` / 多层引号 | 远端收到的是被本地 shell 展开过的碎片(`No such file or directory`、变量全空), 看着像远端环境坏了 | 引号/`$` 一旦超过一层就别硬拼: `write_file` 写个 `.sh` → `scp` → `ssh host 'bash /tmp/x.sh'`; 临时诊断脚本更轻的走法 = `cat <本地.py> | ssh host '<venv>/bin/python -'`(零落盘、不碰远端文件系统, 也避开了 scp 路径权限)。改远端服务用 `sudo systemctl restart …`(免密 sudo 也要显式写 `sudo`, 否则报 `Interactive authentication required` 而 `is-active` 仍回旧状态) |
| **训练输出目录里只有 `renders/`, 没有 `point_cloud/`+`train_report.json`, 进程表也查不到 `gs_train.py`** | 守望盯一个永不出现的报告白等几小时; 人或 agent 误以为“还在训” | 按「这轮压根没跑起来」处理: 空 out = 解释器/依赖选错 ⇒ 手跑同一命令看首屏报错(见 §5 三条指纹), 别先怪数据、参数或机器负载; 把守望改成**先核进程或产物再等** |

## 交付面的网页查看器 (用户要「自己在窗口里转着看」)

- 产物三件: `gs.ply`(真尺度, 给下游/仿真) · `gs.splat`(32B/高斯, 查看器格式) · `renders/*.png`(留出视角渲染图)。
- 🔴 **先验资产字节, 再怪查看器**: .splat 记录序 = 位置 Float32×3 · 尺度 Float32×3(**已激活, 线性, 别再 `exp`**)
  · 颜色 RGBA uint8 · 四元数 4×uint8。判据: 长度 % 32 == 0; 位置有限; 尺度**全为正的小数**;
  颜色均值与采集画面亮度同量级; alpha 大多不透明; 四元数非全 0。出现负数尺度/颜色全 0 ⇒ 改导出, 不要去调查看器。
  若尺度分布过小(实测 p50 0.2mm / 59 万高斯 / 0.5m 场景)⇒ 查看器里本来就稀疏发暗: 要更"实"就往
  "少而大"调致密化, 别用查看器参数掩盖。
- 🔴 **反方向的一种, 也是"页面没有 3DGS 图"最常见的真因: 尺度根本没学出来(全被钉在同一个值)**。
  实测最新资产 6 万高斯: 尺度 `mean 1.0061 / med 1.0042 / p10 1.0018 / p90 1.0127` **m** —— 分布窄到几乎没有方差
  ⇒ 训练时 scale 没收敛, 每个高斯球一米大 ⇒ 六十万个一米球叠在一起就是**一片糊雾**, 用户看到的正是"没有图"。
  旁证: 留出 PSNR 16~17dB(正常 25~30)。**这一步只看二进制就能定案, 别去查前端**:
  ```python
  a = np.fromfile(p, dtype=np.uint8); n = a.size // 32
  f = a[:n*32].view(np.float32).reshape(n, 8)      # 每 32B: pos3 · scale3(log) · rgba4 · quat4(uint8)
  sc = np.exp(f[:, 3:6]).mean(1)
  print(sc.mean(), np.median(sc), sc.std(), np.percentile(sc, [10, 90]))
  ```
  判据: 中位尺度该是**毫米~厘米级**且有**明显方差**; 中位 ~1.0 且 `p90-p10 < 0.05` ⇒ scale 钉死。
- **急救(让画面先能看, 不等于质量修好)**: 在**浏览器显示副本**里把尺度按场景跳度归一 ——
  位置 `×k`(k = 4.5/半跳, 原逻辑), 尺度(log 域) `+= log k + sshift`, 其中 `sshift = log(半跳/200) - mean(log尺度)`。
  实测 1.0042m → 0.02243m(压缩 45×, 占场景 0.4985%), 22mm 在 1280 宽画面上投影约 5px, 合理。
  🔴 只改显示副本, **不动资产与训练链**; 并在交付里明说"归一后所有高斯一样大, 细节层次仍缺, 根治要重训 scale"
  —— 否则这句话会被当成"3DGS 已经修好了"。
- ⚠️ **这类 JS 变换的验证靠 numpy 重放, 不靠无头浏览器**: 把 JS 里那几步(质心平移 → ×k → 尺度 `+= log k + sshift`)
  用 numpy 原样重算一遍, 校 ①位置范围包在相机距离内 ②最终尺度占场景比例 == 目标比例。
  本会话无头浏览器一直停在 `about:blank`(读到 `body.innerHTML.length == 0` 是**假象, 不是页面真的空**)
  ⇒ 拿它判"页面没渲染"会得出完全相反的结论。可信的只能两样: 服务端字节(页面 md5 == 仓库文件 md5 · 资产 200)
  + 让用户念页面顶部那行状态字。
- **页面与资产必须同源**: 挂在**既有页服务**的路径下(页面 + `/gs/latest.splat` 这类只读路由), 不要另起端口
  —— 公网反代入口(/st/ 这类)会自动继承, 且不踩"https 页取 http 流"的混合内容红线。
  定点资产名必须**白名单正则 + realpath 落在资产根内**(越界与非白名单扩展名都要实测回 404)。
- **查看器 JS 下到同域**并把默认资产地址改成同域相对路径 —— 出厂默认打 CDN, 弱网/手机内置浏览器必被拦(永远转圈)。
  ⚠️ `tools/web/lib` 常被 `.gitignore` 的 `lib` 规则挡掉 ⇒ JS 没入库, 别人克隆后页面直接白屏;
  加 `!tools/web/lib/` + `!tools/web/lib/**` 并用 `git check-ignore -v` 验证后 `git add -f` 补提交。
- 🔴 **相机口径决定"看得到/全黑"**: 查看器默认相机对着**原点**、距离固定; 而我们的 .splat 是**真尺度世界坐标**
  (场景中心离原点几十厘米)⇒ 直接用是**全黑**。定式 = 浏览器侧把点云质心**平移到原点**(尺度不动)
  + 用 hash 传视图矩阵、距离按场景半跨度算(该矩阵约定把平移放在最后一行; 查看器读到 hash 会同时关掉自动轮播)。
- ⚠️ **出厂查看器的滚轮语义是“绕轨道旋转”(缩放在 ctrl+滚轮)** ⇒ 现场必报「滚轮怎么不能放大或缩小」
  + 而且 hash 一旦被丢, 它会重新开自动轮播 = 「场景自己乱动」。定式: 把滚轮改成**缩放**(步长按当前距离 ~6%/格),
  左键仍拖转; 改的是下到同域的那份 `main.js`, 改完 `node --check` 并比对"服务端发的字节 md5 == 仓库文件 md5"
  (页面/JS 热读, 不用重启服务, 只需现场刷新)。
- ⚠️ **无头验证"到底渲染出来没有"不能用 rAF 之外的 readPixels/drawImage/toDataURL** —— WebGL 画布默认
  `preserveDrawingBuffer=false`, 那里读到的是**已清空缓冲 ⇒ 假黑**; PNG 体积也**不是**证据(黑图照样几十 KB)。
  可信取法 = 在 rAF 内(排在查看器本轮绘制之后)把画布 drawImage 进 2D 画布再 getImageData 统计。
- 🔴 **"点了实景查看器就卡死" = 显示降采样上限的事, 不是资产大小、也不是服务卡**: 先量服务端 —— 页面 0.7ms、
  `/gs/latest.splat` 3.5ms、`/snapshot/*.jpg` 0.4ms 全毫秒级返回 ⇒ 卡在**浏览器主线程排序高斯**。
  查看器只对**超过 `KMAX`** 的高斯做显示降采样 ⇒ 资产**刚好落在上限以下**时一次都不降, 十万级全量排序
  ⇒ 手机/弱机假死(实测: 上限 12 万 vs 资产 10.1 万)。定式:
  ① 上限压到 **6 万**(砍掉的是半透明雾状粒子, 视觉几乎无损);
     ⚠️ **但小资产不要降采样**: 6 万是当年为 86.7MB/284 万高斯定的妥协; 现在特写模型只有 8.5 万点/2.7MB,
     再砍到 6 万就是白白丢掉三成的点、画面变发雾。定式 = **全量 splat ≤ 8MB 就直接给全量**, 只对超过的做大资产降采样。
  ② 页面提示里的高斯数**必须实时取** `/gs/list`, 硬写"58.9 万高斯"会让现场以为加载的是大资产(资产早换了);
  ③ 给现场的退路写进页面: 「↗ 新窗口打开」(独立连接池, 不与工位页那几路视频抢同源 6 条连接)、
  「🖼 参考渲染图」(静态图不吃 CPU)。
  ⑤ 🔴 **大资产根本不许发给浏览器 —— 服务端先预算一份轻量显示副本**(实测 284 万高斯/86.7MB → 6 万高斯/1.8MB,
  下载量降 47×, 服务端预算 0.04s): 路由给 `/gs/latest_display.splat` + `/gs/<名>.display60k.splat`,
  页面**默认只拉它**; 全量只在用户显式要时才拉(几十 MB ⇒ 必须独立窗口/独立连接池)。
  判据改口径: **卡不卡由两件事决定 —— ①发给浏览器的字节数 ②显示的高斯数**;
  只降采样显示(②)而不减字节(①)照样卡: 下载与解析都在宿主页同一个主线程上。
  ⑥ 🔴 **宿主页(工位页那类)绝不自动加载 3D**: 同标签页里的 iframe 与宿主页**共用主线程和同源连接池**,
  自动去拉全量 splat 会把整个浏览器拖住(现场原话「卡住鼠标和其它窗口」)。定式 = 进页面先给静态图(秒出),
  3D 一律**用户点了才加载**, 且点了只拉轻量副本。
  ④ 🔴 **挑哪 KMAX 个必须用线性算法, 不许对全量高斯做 JS `sort(比较器)`**: 200 万+ 高斯时比较器被调用
  约 4000 万次 ⇒ 主线程一卡十几秒~几十秒, 现场看到的就是**白屏/假死**(此刻服务端一切正常、页面也不报错,
  所以别去查服务端)。定式 = 两趟线性 + **256 桶 alpha 直方图**: 统计 `u8[i*32+27]` → 从 255 往下累加到
  ≥KMAX 得阈值 → 阈值以上整块 `set()` 收下, 不足再从阈值桶补满(`new ArrayBuffer(KMAX*32)` + 每记录 32B 整块 memcpy)。
  实测 216 万高斯从数十秒降到亚秒级。
- 🔴 **工位页那格「怎么没有建好的高斯图」= 默认态是空的, 不是没建**: 那格默认露出的是**未加载的 iframe**
  (`about:blank` = 一个空黑框), 而渲染图其实已经被轮询取回来、也设进了 `#gs_img`, 但它的容器还挂着
  `display:none`(只有点「🖼 参考渲染图」才显示) ⇒ 用户读成"没建出图", 他不会先去点旁边按钮试。
  定式: **服务端只要给了 `image_url` 就默认把它显示出来**(解除容器隐藏 + 收掉"还没有训练好的场景"占位);
  两个按钮只负责**切换形态**(可拖拽实景 ↔ 静态渲染图), 并且切换要打 `dataset.manual='1'` 这类标记,
  同类页面的通用定式见 `user-facing-dashboard-delivery` 的态⑥。
- 🔴 **「打开是白屏」= 大资产还没拉完/没画完那段时间屏幕上什么都没有**: `.splat` 是几十 MB 级
  (实测 69MB / 216 万高斯), 拉取 + 挑显示副本期间界面空无一物 ⇒ 用户读成"坏了/没建出来"。三条定式:
  ① 页面**先垫一张轻量静态图**(同域的参考渲染图, 几百 KB 秒出)盖在画布上 —— 这一条同时是弱网/无 WebGL 的兜底;
  ② 查看器接管后(数秒)再撤掉垫底图, 并留一个**「🖼 参考图」按钮**随时叫回来;
  ③ 宿主页面(工位页那种)给 iframe 加**超时退回**: N 秒还没画出来就切回静态图并写明"要 3D 点「↗ 新窗口打开」"。
  判据: **任何时刻那一格都有画面**(加载中=静态图, 就绪=3D), 不允许"先空着等它加载"。
- 🔴 **白屏的一行诊断口径(你看到的和用户看到的不是同一台机器, 别猜)**: 让现场念**页面顶部那行状态字** ——
  停在「拉取 …」= 没拉下来(同源连接被工位页那几路视频占着/弱网) · 显示「高斯 <N> · 已居中缩放…」而画面还空
  = 拉到了但没画出来(多半 WebGL 被禁/走软件渲染, 让他看 `chrome://gpu` 的 WebGL2 是否 Hardware accelerated) ·
  屏幕上有红框 = 把那句报错原文给我。一行字就能把三种成因分开, 胜过十轮"还是白屏"。
- ⚠️ **这类重资产页面的无头浏览器验收能力有限, 别把它的表现当现场结论**: 软件 GL 拉 200 万高斯时主线程被占满,
  **连读一个 DOM 文本的 JS eval 都会超时**(实测同一个页面先能 eval、重渲染后必超时) ⇒ 此时能作数的证据只有
  服务端侧(页面字节 == 仓库文件 md5 · 资产 200 · 查看器 console 的"加载到 N 个高斯")加上**让用户念那一行字**。
  汇报要如实写"我看不到你那块屏幕", 不要把"代码里改了、按逻辑应该会显示"讲成已验证。
- ⚠️ **资产列表里的 “latest” 是按 mtime 排的, 不能当“训练好了”**: 刚起训的那一版 `gs.splat` 还没落盘,
  于是 `/gs/list` 的 `latest` 可能就是**上一版**的模型 ⇒ 向用户报资产必须带
  **资产名 + 步数 + 高斯数 + 留出 PSNR**(实测 `map_sess_…_model · 30000 步 · 216 万高斯 · 18.83dB`),
  只说"最新资产"会让现场以为看到的就是刚才那版。
- 📈 **高斯数膨胀要跟 PSNR 一起报(过拟合的第一指标)**: 同一份数据 3000 步出 ~10 万高斯,
  30000 步能涨到 **200~290 万**(实测 216 万 → 284 万)而留出 PSNR 只有 16~19dB ⇒ 报数时两个数一起给。
  要压先动**致密化阈值** —— `gs_train.py` 已把旋钮做成命令行参数(默认 = gsplat 官方默认, 不传即老行为):
  `--prune-opa 0.005→0.01`(更狠剪透明) · `--grow-grad2d 2e-4→4e-4`(长得更少) · `--grow-scale3d/-scale2d`;
  另两个仍是 `--refine-stop`(已 40%)与 `--sh-degree`。
  ✅ **实测收益(同数据集/同门/同 30000 步, 只动这两个旋钮)**: 284 万高斯 → **133 万**(减半), 留出 **18.29 → 20.40dB(+2.1)**,
  训练 37.40 → 36.14(过拟合减轻), 且步进快 ~3× ⇒ **先收致密化, 再谈加数据**; 顺序反了就会把“数据不够”当结论。
  🔴 **"加数据就更好"是错的, 一律用同口径多版对照说话**: 同场景同门实测 268 帧/124 视点/216 万高斯 → 留出 **18.83dB**;
  扫到 400 帧/186 视点/284 万高斯 → 留出 **18.29dB**、训练 37.40dB(上一版 34.58) ⇒ 数据 +50%、视差翻倍
  **反而 −0.54dB**, 训练-留出差拉大 = 过拟合, 瓶颈在致密化不在数据量。按交付门槛"要有提升而非仅不回退",
  这一版**不能进默认档**, 留在资产列表里当对照版。
- 🔴 **拿“模型渲染图”当参考画面 = 把历史帧冒充实时帧**: 3DGS 的留出渲染图是**采集那一刻的场景**(模型就是用那批帧训出来的),
  臂/工件一动它就过期。所以实时页面里那一格的**默认位必须是相机实时帧**(图下标“更新于 HH:MM:SS · 实时画面, 不是模型渲染”),
  模型渲染图只放在「🖼 参考渲染图」按钮后面, 并在图上标**来源资产名 + 渲染时刻 + 帧龄**。
  ⚠️ “最新资产/渲染图”只能有**一个**取数函数, 且按**产物 mtime** 取: 实测同一路径 `/gs_render.png` 被**两个处理器**接住
  (链首一个 + elif 链尾一个), 尾随那个是 `sorted(glob('*/renders/holdout_00.png'))[-1]` = 按**路径字母序**取尾
  ⇒ 名字排序靠后的老资产(`verify_train_*`/`scene_*`)会被当成"最新"。这种"一条路径两个处理器"的坑表现为:
  **改了一个, 生效的是另一个**(先量证据: 现场看到的图 md5 与目标资产文件对不上, 别凭代码猜)。
  定式 = 收敛到单个 `_gs_latest_render()`(与 `/gs/list`、查看器同源), 改完按 md5 核对"服务端返回的图 == 目标资产的 renders/holdout_00.png"。
  ⚠️ 但**渲染图本身永远是历史帧**(模型就是用采集那一刻的帧训的), 所以“历史帧”这个观感不能全赖取数:
  实时页面那一格的默认位必须是相机实时帧, 渲染图只作按钮后的对照 —— 这才是根治。
  ⚠️ 页面要展示的这些元数据(资产名/渲染时刻/帧龄)放进**状态 JSON 的字段**返回 —— 不要只塞自定义响应头:
  自带页服务的发送助手常常只透传白名单头(`Cache-Control`/CORS), 自定义 `X-*` 头会被**静默丢掉**(页面永远拿不到)。
- 🔴 **用户说「打开我刚跑的那张图」时, 先核这轮到底有没有出资产, 再决定打开哪一份**: 三看 ——
  ① `~/zmax_data/gs_map/status.json` 的 `step` 与「独立视点 N/30」行 ② 会话目录下有没有 `map_<tag>_m*` 模型目录
  ③ 全盘最新 `.splat` 的 mtime 是否晚于本次开跑时刻。人没动/视点不足时 **一项都不成立**(实测 1/30、最新资产还是几天前的)
  ⇒ 如实回「这轮没出资产」+ 给两条让视点涨起来的路(助手按视点清单驱动臂 / 现场手拖), **别把上一版资产当他的新图交付**。
  🔴 `run.log` 里那些「第 N 轮资产 … 留出 xx dB」的行**可能是旧会话的 `--from-recording` 重跑**(replay 会照打轮次与 PSNR),
  不能当"这轮真出了模型"的证据 —— 只看产物: 模型目录 + `.splat` 的 mtime 晚于开跑时刻。
- 内部只想自己先看一眼时, 起 `tools/gs_view_serve.py --port 8795`(只读四件套 `/gsview` `/gs/list` `/gs/latest.splat` `/lib/*`)
  就够, 零改动、不动在役页服务; **对外/公网入口仍按下面「挂在既有页服务路径下」的规矩**, 不要拿独立端口当交付面。
- 📎 完整定式(路由四件套 · 查看器壳页骨架与它要的 6 个 DOM id · 相机矩阵 · 无头取证判据 · 页服务重启口径)
  见 `references/splat-web-viewer.md`。

### 🔴 「某个物体的轮廓分辨不出来」先量边界梯度, 别先怪分辨率与步数

同一视角一对留出图(render vs gt), 用饱和度掩膜圈出目标(实测目标占画面 1.9% 的饱和像素 / 约 4.2 万 px),
沿掩膜边界算平均梯度: **GT 5.3~5.7 vs 渲染 0.8~1.4 ⇒ 边界锐度掉 6 倍**, 同时目标区颜色被冲淡
(实测 GT (27,58,41) → 渲染 (35~65,58~70,41~65))。**"没建出来"与"边界被抹平"是两件事**, 报数时要分开说。

- **头号嫌疑 = 致密化后又被剪太狠**: 同一轮 2600 步 117,678 高斯 → `refine-stop` 后剪到 34,515,
  边界就没了支撑。旋钮: `--grow-grad2d 0.0002→0.00012`(边界更易分裂) · `--prune-opa 0.005→0.003` ·
  `--refine-stop` 往后推。判据 = 同口径留出 PSNR **和** 边界梯度一起回升, 不只看高斯数涨。
- **暗色/低对比目标光靠 RGB 修不动**: 深绿工装 RGB≈(30,63,46) 对背景 (77,79,77) ⇒ 边界上的光度信号很弱;
  这种现象换分辨率、加步数都不解决, 要上几何(深度)。
- **孔/槽的内壁只有单一朝向时解不出来**: 只平移(哪怕 240mm)仍是同一面对同一面 —— 必须加**俯仰/滚转**
  (实测三档姿态 18° 跨度才把斜视补上)。姿态采集走 `real-arm-motion-control` 的「关节空间改姿态」那条;
  顺带: 加了俯仰就等于换了留出视角集, 前后 PSNR **不可比**(19.52 vs 20.98 是两把尺子)。
- **深度通道默认是关的**: Orin 相机服务 `RS_DEPTH=0` 时 `/info` 报 `depth:false`、`depth_age_s=-1`、`/depth.png` 回 503;
  打开 = 往 `/etc/systemd/system/zmax-rs-sdk-hd.service.d/depth.conf` 写 `Environment=RS_DEPTH=1` 再 restart(需 root),
  开了之后 `/depth.png` 是 **16 位毫米**。三种用法: ①反投影做高斯初值(已知主要买"收敛快") ·
  ②深度监督 loss ③纯点云基线(用来证明 3DGS 到底补了什么)。

### 🔴 「某一块糊」= 像素密度问题, 不是步数问题 —— 用 ROI 裁剪提局部清晰度

- 实测(同场景/同 1280×720 采集): 400 步 / 80 帧 留出 **18.16dB**; 3000 步 / 177 帧 留出 **17.03dB**(−1.1dB), 高斯只 113k
  ⇒ **步数翻 7.5 倍反而更差**, 瓶颈不在训练量。别用「再加步数」回应「这里还是糊」。
- 机制: 整幅里目标(插口/小工件)只占几十像素, 一个高斯摊不到几个像素 ⇒ 训多久都糊。
- 定式: 建 **ROI 数据集** —— 每帧以目标为中心裁 640×480(腕相机对着作业区时**按主点裁**最稳, 不依赖场景系口径),
  只改 `width/height/K`(`cx-=x0, cy-=y0`), `T_cam2world` 原样保留 ⇒ 几何不变、目标像素密度 ×3~4。
  工具 `tools/gs_port_roi.py`(--mode center|port)。
- 🔴 **两个模型合并前必须核 `normalize.center` 与 `S` 完全一致**: 同一批相机做裁剪会改视场 ⇒ `S` 从 13.53 变 3.78,
  直接拼 PLY 会整片错位。不一致时按 `世界 = center + x/S` 换算再拼:`x_g = S_g·(world − center_g)` ·
  `scale_g = scale_r·S_g/S_r` · quat/SH 不变; `tools/gs_merge_ply.py` 已把这条做成硬拒(容差 1e-4)。
- 判「局部变清楚了」用**同一视角的 Laplacian 方差**, 不看整体 PSNR —— 整体由大背景主导, 局部变好整体可以持平甚至微降。

### 🔴 「某一块糊」的根治是补一条小基线直线 —— 加步数无效, 只裁 ROI 也不够

同工位同相机实测三步对照(臂载 D405, 640×480, 留出 20 视角):
```
400 步  /  80 帧  · 单视角                ⇒ 18.16 dB
3000 步 / 177 帧  · 仍是单视角(步数 ×7.5) ⇒ 17.03 dB   ← 反而更低
6000 步 / 320 帧  · 沿 base y 走 240mm 横线 ⇒ 22.17 dB   ← 84,949 高斯 · gs.ply 20MB · 渲染 640×480
```
机制: 单视角堆步数只是把「同一张图」记得更牢; 3DGS 缺的是**基线/视差**。一条几百毫米的小直线 + 姿态锁定就够,
不需要绕圈(绕圈解决的是朝向缺口, 不是像素密度)。
🔴 **成像轨迹要离目标 ≥15cm, 不要用插入/作业位姿去拍**: 建图不是插拔 —— 把 TCP 摆在口沿前几十毫米的
作业位姿等同把工具伸进干涉区, 现场会直接判「这都碰撞了」。实测安全档位 = TCP 离工装面板 **156~236mm**
(相机在法兰后 244mm ⇒ 视距 42~50cm), 横移 ±50mm / 竖向 ±45mm 就够拿视差。
先出轨迹→MuJoCo 核间隙(判据 ≥20mm, 实测连杆离面板 95mm)→ 才上真机。

固定顺序(任一环省掉都会白走):规划 → **仿真核碰撞** → 真机逐段走(每段读真值) → 边动边采 → 建 ds → 550C 训 →
与在役 PSNR 比过才切流。工具链:
`tools/port_sweep_plan.py`(横线规划 + MuJoCo 碰撞核验, `--half/--step/--center-mm`)
· `tools/rokae/sweep_y.py`(真机逐段执行: 逐段读真值 + 偏差/姿态/力三闸 + 走完回起点)
  - 三闸实测正常头: 目标偏差 0.00~0.01mm · 姿态变 ≤0.003° · ΔF 0.5~5.9N(无接触); 阈值 1.5mm / 1.0° / 25N。
  - 🔴 **多趟必须传 `--center-mm <绝对 y>`**: 默认中心是"当前 y", 上一趟早停/改段后下一趟就以那个点为中心 ⇒
    整条横线漂移(实测第二趟中心从 256 漂到 160)。每趟结束还要核"回到的 y == 出发 y"。
  - 正式跑之前先 `--max-seg 2` 探两段: 目标不可达/姿态被改/力异常 在前两段就会暴露。
· `tools/gs_capture.py`(边动边采, 位姿逐帧配对)
· `tools/map_build_3dgs_ds.py`(采集会话 → cameras.json + images, 手眼校验逐帧恒 244.1mm)。

- 🔴 **固定姿态的横线有硬上限, 超了 IK 跨构型跳变 —— 规划期就要逐点核关节连续性**: 实测同一姿态下 ±200mm 时腕关节到限位,
  第 9 点关节一次翻 **122°~215°**(真机上等于甩腕), ±160mm 仍跳, 只有 **±120mm 全程连续(单步 ≤8.8°)**。
  判据 = 相邻航点**最大单关节变化**(不是末端轨迹连续, 也不是 2π wrap —— wrap 修正救不了跨构型)。
  要更大基线就分两段走, 或允许腕部随动旋转(那时它不再是「直线」, 要重新定义覆盖口径)。
- 🔴 **`map_build_3dgs_ds.py --sharp-pct` 是「丢弃清晰度最低的 N%」, 不是「保留 N%」**: 传 70 会把 1157 帧砍到 **68 帧**,
  而且活下来的是停驻点那几簇 ⇒ 覆盖从设计的 240mm 塌到 **66mm**(训练出来只覆盖中段)。
  定式 `--sharp-pct 30 --min-gap-mm 2.0 --min-gap-deg 0.3 --max-views 320`;
  判据看两行输出: `[抽稀] 原始 N → 保留 M` 与 `[覆盖] 包围盒 […mm]` 的跨度是否等于设计基线 —— 塌了就是抽稀太狠。
- ⏱ **550C 上 320 视角 6000 步约 1 小时**(前 ~3400 步 0.59 s/步, `refine-stop` 之后掉到 ~0.07 s/步)。
  **分辨率直接决定 ETA**: 同一批 320 视角换 960×720(像素 2.25×)实测 **0.77~1.05 s/步** ⇒ 6000 步约 **1.5~2 小时**;
  报 ETA 前先看这一轮是哪个分辨率, 别拿 640×480 的 0.59 s/步去折算。
  中途 eval 会出现**一次假崩**(实测某点 13.22 dB, 正是致密化爆到 14.7 万高斯那一下), 剪枝回 6.6 万后立刻回到 20.9 并继续升
  ⇒ **不要拿单个中途 eval 判死**, 只认跑完的 `train_report.json`。
- 🔧 **切流不用等轮换**: `gs_render_loop.sh` 每 `LIFE` 秒按 `psnr_holdout_db` 重挑最优, 且它按 `out_<X> → ds_<X>`
  推导数据集名 ⇒ **数据集目录必须叫 ds_<X>**, 否则新模型永远不会被选中。想立刻切就 `pkill -f gs_render_stream_intel`,
  loop 5 秒后自己重挑并起新进程; 验收读 `:8816/health` 的 `gaussians/w/h`(实测切前 100000/640×360 → 切后 84949/640×480)。

### 🔴 源图分辨率是清晰度的天花板 —— 先量采集源，再谈训练参数

一轮实测参数（回答"还能不能更清晰"时的基准形状）：采集 `160 张 · 640×480 · 共 5.3MB`，
训练 `400 步 / 20.8 秒 / 10 万高斯封顶(refine_stop_iter=200) / sh_degree=2` ⇒ 留出 **17.74dB**。

- 判读顺序固定：**源图尺寸与张数 → 训练步数与 refine_stop → 高斯数 → sh_degree → 推流渲染宽度**。
  🔴 **源图尺寸一律 `Image.open().size` 实测, 不信任何声明值**: `meta.json` / `cameras.json` 的 `width/height` 是**写进去时**的口径, 实测出现 meta 写 640×480 而 `images/` 里每张都是 848×480 ⇒ 照 meta 判会得出"采集被降采样了"的错误结论、白去查采集链。
  源图只有 640×480 时，后面几项拉满也补不回采样时丢掉的细节。
- 提分辨率属于"改相机配置"，不是改训练参数；相机侧口径（cv2 只能 640×480、SDK 独占设备、
  各分辨率 FOV 不同、USB2 带宽、drop-in 覆盖顺序）见 `zmax-live-video-stream` 的「改 D405 输出分辨率」节。
- **采集端的 K 取相机 `/intrinsics` 真值**，并要求 `w/h` 与当前帧尺寸一致才采信（理由见上面 Pitfalls 的等比缩放条）。
- 判"这一轮到底采到没有"看三件：`frames.jsonl` 总取图 · `frames/` 唯一图数 · dup 比例。
  机器人静止时实测 **527 次取图只落 2 张唯一（99.6% 重复）**，`run.log` 同步报"独立视点 1/30 ⇒ 本轮不训"。
  ⇒ **原地转不算视点，必须有平移**；给现场报进度用"独立视点 N/30"，不要拿总取图数冒充。
- 🔴 **标定分辨率与源图比例不一致时, 建集会静默只取到画面一角 —— 不报错、不崩, 只是越训越糊**:
  `cv2.initUndistortRectifyMap(K, dist, None, K, (cw,ch))` 用的是**标定档的 (cw,ch)**, 拿它去 remap 一张更大的原图,
  输出就只有**左上角 (cw×ch) 那一块**(而不是缩放、也不是居中裁剪)。实测 D405 出 1280×720、标定档 640×480(4:3),
  训练集一直是**左上角 1/4 面积**—— 目标(插口)根本不在里面, 步数与超参怎么调都不涨。
  **判据(10 秒定案)**: 取一张会话帧, 分别做"左上角裁剪 / 居中裁剪 / 整幅缩放"到 (cw,ch), 各与同一视角的
  `renders/holdout_00_gt.png` 求平均绝对差 —— 差值最小的那个就是训练集实际用的那块
  (实测 左上 **4.4** · 居中 60.5 · 整幅缩放 42.7)。
  **修法**: 不要按 `sx=W_img/W_cal, sy=H_img/H_cal` 硬放大(`1280/640=2.0` 与 `720/480=1.5` 不等 ⇒ 各分辨率 FOV 不同,
  见上面内参那条), 而是**居中裁到与标定同比例**再同比缩放: `--crop 960x720`(4:3) ⇒ `s≈1.5`,
  `K[0,0],K[1,1]*=s` 且 `K[0,2]=K[0,2]*s-x0 · K[1,2]=K[1,2]*s-y0`(`x0=(W-cropW)/2`), `dist` 是归一化量不用改。
  建完先读那两行输出再开训: `[裁切] 原图 … → 居中 …` 与 `[数据集] … 960x720`.
  口径: 源图尺寸/比例是清晰度的天花板, **"换了更清晰的模型仍是糊的"先核这一步, 再谈步数与致密化**。
- 深度可以先不开：720p 彩色与深度同开在 USB2 上带宽不够（报 `Frame didn't arrive within 4000`）。
  3DGS 不依赖深度，深度只影响 `init_source`（提速用），缺了会静默退回 `random_box`。

### 🔴 PSNR 涨了画面还是糊 —— 先做「训练原图 / 渲染输出 / 真实相机帧」三联对比

留出 PSNR 22.93 → **24.99 dB**(高斯 100k→200k、步数 400→1200)而画面反而更黑/更糊时, 别再调训练参数。
**PSNR 只度量「忠实还原了喂进去的图」, 与「图本身清不清楚」无关**。三步定案(10 分钟):
1. 取一张**训练原图**(`<ds>/images/` 第一张)直接看 —— 本次就是这么结案的: 原图是**贴着金属块的近距特写、大半失焦**,
   重建只能忠实输出这堆糊图, PSNR 高得理直气壮。
2. 取**渲染输出** `:8816/frame.jpg`, 若是同一形态的糊 ⇒ 模型没错, 输入就是糊的。
3. 取**同一时刻真实相机帧**(`/arm.mjpg` 抓第一帧)对比: 真实帧清晰而训练图糊 ⇒ 相机没问题, 问题在**采集时的距离/对焦/姿态**;
   真实帧也糊 ⇒ 才去查相机/曝光/镜头。
结论只有两种: 重采数据(唯一根治)或接受现状。**不许**用加高斯/加步数/提渲染宽度去回应「还是糊」。
- 🔴 **别把「PSNR 更高」直接切成在役资产**: 本次 200k/24.99dB 那版在手臂当前视角下几乎全黑(该视角没被那批数据覆盖),
  比在役的差 ⇒ 切之前**自己取一帧看**; 更差就回退: report 改名 `train_report.json.holdoff`(让 `pick()` 跳过)
  + `pkill -f gs_render_stream_intel` 让壳重挑, 再回读 `:8816/health` 的 `gaussians` 确认已退回。
- 📏 **一批数据值不值得训, 先量亮度/对比度**(`PIL.ImageStat`, 抽样 12 张即可): 正常批 亮度 **107.9**/对比度 68.2;
  过曝批 亮度 **164.0** ⇒ 后者 248 帧(3 倍于前者的 80 帧)只训出 **11.89dB**。机制: 过曝区无梯度、特征点少 ⇒
  位姿估计也不准。判据: 亮度 >140 或对比度 <40 就先查曝光/光照, 别拿帧数安慰自己。
- 🔧 **`evaluate()` 收尾崩时 report 没落盘, 但资产是好的 —— 手工补 report 就能用**: 日志已打出
  `留出视角 PSNR = x.xx dB` 与 `场景归一化: center=[…] spread=… S=…`, 而 `train_report.json` 缺失会让
  `gs_render_loop.sh` 的 `pick()` 直接跳过该轮(它要求 ply + report 都在)。补法(与训练逐字同式):
  `center = mean(T_cam2world[:3,3])` · `spread = max|t-center|` · `S = 1/spread`, 再写一份字段与其它 report 一致的 JSON
  (data/steps/sh_degree/n_gaussians/psnr_holdout_db/psnr_train_db/recipe/normalize{center,S}/ply/splat)。
  🔴 `normalize` 必须与训练**完全一致** —— 渲染侧是 `means = S*(ply - center)`, 错一点整片高斯就错位;
  本次复算 center [0.385199,0.227579,-0.173596] / S 1.0415 与旧 report 逐位相同才敢用。
- 📎 连「手臂位姿没变但画面变了」「渲染/原图清晰度比」一起看: `references/render-sharpness-diagnosis.md`。

### 🔴 实时轮「怎么还是糊」的头号真因: 增量续训把高斯数焊死在初值

- `--init-ply <上一轮>/gs.ply` 的轮次日志首行是「增量续训: 从 gs.ply 载入 100000 个高斯」 ⇒ 后续 refine 只在这个数附近微调, **高斯数永远不增长**。要长细节必须**不带 `--init-ply` 从头初始化**(`--init-points` 定起点), 代价是丢掉 warm start 的收敛速度。
- 三把手按效果排序: **高斯上限(`--init-points`) > 步数(`--steps`, 且 `refine_stop = min(steps,15000)*0.5` 决定致密化窗口) > 渲染宽度/JPEG 质量**。在 100k 高斯资产上把渲染宽度 960 抬到 1280 只会**更糊** —— 像素多了点更稀。
- 400 步 + refine 停在 200 步的实时轮, 高斯几乎不长 = 「训练一直在跑但画面没进步」。
- **挑资产按 PSNR 跨数据集不可比**: `gs_render_loop.sh` 的 `pick()` 按当天 `psnr_holdout_db` 最高挑, 而 80 帧那轮与 248 帧那轮是两把尺子; 换数据源后要人工确认切的是不是想要的那份。
- **被 kill 的轮次没有 `gs.ply`, 壳会静默跳过**: 最新一轮训练中途被打断(out 里只剩 `train.log`/`renders`)⇒ 在役渲染还挂在几小时前的老资产上, 现场看到的是「资产不新」。判据 = `ls out_*/gs.ply` + `train.log` 有没有写到收尾。
- 🔴 **提高斯数会吃内存, 撞到渲染壳的内存闸**: 30.9G 的机器上 250k 高斯/248 帧训练把 `MemAvailable` 从 12.5G 压到 **5.0G**, 而 `gs_render_loop.sh` 起新渲染进程前有「<6G 不渲」的闸 ⇒ 下一轮 `LIFE`(900s) 轮换时 3DGS 画面会**静默停住**。折中档实测 = `--init-points 150000 --steps 700`(内存稳在 7~8G; 200 步 221s ⇒ 700 步约 13 分钟)。开训前一定先读 `MemAvailable` 再定高斯数。
- 渲染壳是 **root 所有**且按 `LIFE` 轮换: 改 `GSRENDER_WIDTH`/`--quality` 用 `sudo -n` + 先 `.bak_` 备份, **不要热改**(运行中的 bash 按已读字节偏移继续执行, 会错位); 改完等一次轮换或 `pkill -f gs_render_stream_intel` 让它重挑重起, 再回读 `:8816/health` 的 `w/h` 与 argv。
- 回答「能不能更清晰」的顺序: **源图分辨率 → 每轮是不是增量续训(高斯上限) → 步数与 refine_stop → 在役渲染宽度/质量**; 只调最后一项等于在 100k 高斯上做无用功。

## 多次扫描合并成一个数据集 (同一场景 · 同一手眼/TCP 真源)

现场问「前后两张图能合并么? 都是同一个场景」⇒ **能, 而且该合**: 覆盖/视差翻倍, 比再扫一遍便宜。
前提只有一条: 两次的位姿在**同一基坐标系** —— 同一台臂 + 同一套手眼标定 + 同一 TCP 真值源即可,
与时间无关(跨天也行)。相机不在臂上 / 换过手眼 ⇒ 不能直接合, 先把外参统一。

- 做法首选是 **合并数据集再一次全量训**(全局一致); 从旧 `.ply` 续训(`--init-ply`)只是快, 一致性弱一档。
- 合并器 `tools/gs_dataset_merge.py --out <新目录> --in <数据集1> <数据集2> …`:
  `images/` 按**源标签前缀**改名复制(防重名覆盖) · `cameras.json` 的 `frames` 拼接并改写 `file` ·
  内参/分辨率不一致**直接拒**(不许把错内参的监督混进来) · `meta.json` 记来源可追溯。
- 🔴 **自测就用“同一数据集合并两次”**(标签必然冲突, 最严): 断言 `帧数 == images 数` + 每个 `file` 都存在
  + `T_cam2world` 逐位一致 + 内参校验通过。踩过: 两源同名时第二份**覆盖**第一份 ⇒ 502 帧指向 251 张图
  (帧数看着对、图少一半), 只看帧数会放过它。
- 合并后跑常规质检门并与上一版**同口径对照**, 报留出 PSNR 是涨还是没变。
- 🔁 **要走的每一趟都顺手采**: 为复位/回起点而走的长轨迹(比如沿操作员拖过的路径反走 3~4 米)本身就是一次扫掠
  ⇒ 走的同时就开采集(`gs_capture.py --secs 0`, 到终点放 `STOP`), 走完并入上一版数据集 ——
  别"先走回去、再重走一遍采"。
- 🎯 **回放一条已录轨迹 = 现成的扫场轨迹, 比让人现场走更省事**: 轨迹文件里有几百个关节目标点 + 真累计路程与转角
  (实测 215 点 / 7.9m / 952°), 正好过 MIN_SPAN/MIN_TRAIN_VIEWS 门。前提**只有一条**: 开跑前先确认
  采集守护的帧源是活的 —— 实测同一台机上“先跑完一整遍轨迹、然后才发现采集源早就死了(0 帧)” ⇒ 白走一趟。
  顺序固定: 采集源 `/health` 的帧龄与 fps → 轨迹回放 → 盯 `frames_total` 在涨 → 收工等作业落 `train_report.json`。
  实测收益: 一趟回放采到 **1352 帧 → 2 个作业**, 首件 **3000 步 / 109k 高斯 / 留出 15.07dB**(历史 859 帧那份 12.08dB)。
- 📤 **边缘机的训练产物在 job 目录里, 不在资产库**: `gs_train_service` 写到
  `<service>/jobs/<id>/out/{gs.ply,gs.splat,renders,train_report.json}`, 而工位页的 `/gs/list` 只扫资产根
  ⇒ “训完了但页面看不到”不是没训成。发布 = 把 `gs.splat + gs.ply + renders + train_report.json`
  拷贝到 `<资产根>/<资产名>/`, 再 `curl /gs/list` 回读(它按 mtime 排 latest, 并自己读 `train_report.json`
  的 PSNR/高斯数/步数)。交付时报数必须带这四项, 不只报"已发布"。
  🔴 **少拷 `renders/holdout_00.png` 的后果是「工位页那格继续显示上一份的老图」**: `/gs_render.png` 是按
  "最新资产的 `renders/holdout_00.png`" 取的(`_gs_latest_render()`), 新资产没带 renders 就顺延到旧资产,
  资产名与 PSNR 都已是新的、图还是旧的。发布后必须按 md5 核对 `/gs_render.png` == 目标资产那张。
  🔴 **回读要比对目标文件的 mtime + md5 与源一致**: "已发布"是程序自己打的日志, 实测出现过日志写已发布、
  资产根本文件 mtime 仍停上一轮 ⇒ `/gs/list` 继续报旧 PSNR、页面看的是旧图。判据只认文件本身。
  🔴 **步数/高斯数一律读 `train_report.json`, 不读自己传给训练器的参数**: 实测外层日志打"步数 1500"、
  报告里 `steps` 是 600 ⇒ 报数、算 ETA、比质量都必须取产物里的数, 参数可能是没生效的。
  📎 边缘机(550C)上读臂相机、用历史会话零运动建图、手眼路径回退的完整配方:
  `references/550c-arm-camera-and-history-map.md`
  🔴 **直播流 ≠ 地图资产: 两条链各读各的文件, 换一条不等于换另一条**(切完用户仍说「3dgs 图里没有/还是旧的」的首要真因):
  8816 直播读**边缘机**的 `out_*/gs.ply`(`/gs/live/health` 的 `gaussians/w/h` 变了只证明推流换了);
  而工位页的 3D 地图读**本机** `~/zmax_data/gs_assets/<名>/gs.splat`, `/gs/list` 的 `latest` 按 **splat mtime** 排。
  所以切流后必须两个端点都回读:`curl :8793/gs/live/health` + `curl :8793/gs/list`(看 latest 名字/步数/PSNR)。
  切地图 = 把新 `gs.ply` 转成 splat 装成资产目录,**四件齐全**(`gs.splat` + `gs.ply` + `renders/` + `train_report.json` ——
  少 renders 则 `/gs_render.png` 继续顺延显示上一版), 再回读 `/gs/list` 确认 `latest` 已换成新资产名 +
  `curl -o /dev/null -w '%{size_download}' :8793/gs/latest_display.splat` 确认 60k 轻量副本能生成。
  - 转换器 `tools/gs_ply2splat.py`(32B/点): pos f32×3 · scale f32×3(**已 `exp`**, 线性) · color u8×4
    (`0.2820948·f_dc+0.5` 截 0~1, alpha=`sigmoid(opacity)`) · quat u8×4(`q/|q|·128+128`)。
    实测 6000 步 `gs.ply` 20.0MB → splat 2.72MB / 84,949 点。
    ⚠️ 写入缓冲必须按 `(N, 32) uint8` 建: 建成 `(N, 8)` 会 `could not broadcast input array from shape (N,12)`;
    转之前先核 PLY 表头有 `scale_*`/`opacity`/`rot_*`/`f_dc_*`, 缺任一直接拒, 不要静默出黑图。
  - 判「换上去的确实是新模型」看三处: `/gs/list` 的 latest 名 + 它的 `n_gaussians`/`psnr_holdout_db`、
    8816 `/health` 的 `gaussians` 与 `w/h`、以及抓一帧 `frame.jpg` 的像素统计(实测 640×480 · mean 95.3 / std 36.7;
    旧版 640×360 · mean 81.9 / std 30.8) —— 只有全角面包围盒正确且非黑才算真切上。
  - 🔴 **本机资产的 mtime 会被一条 cron rsync 每分钟打回去**: 实测 `*/1 * * * * rsync -a … <边缘机>:…/gs_assets/rt_live/ <本机>:…/gs_assets/rt_live/`,
    `-a` **保留 mtime** ⇒ 在本机 `touch` 改排序 5 秒就真的回去了(现场表现为"改了 latest 又变回来")。
    要改排序/发布日期就去**源头那台**改, 改完等一个周期再回读 `/gs/list` 的 `latest`; 找这类回写用 `crontab -l` 先排一下。
  - 🔴 **特写模型的 PSNR 不能当全景的质量分, 两者不要互相顶替**: 实测一条几十厘米横线上训出来的特写模型在**自己的留出视角**上
    22.17dB(远高于全景资产 18.16dB), 但它只重建了那条横线覆盖的体积 —— 换成"/ 地图 latest"后, 视场外一个高斯都没有,
    用户看到的是"更糊、更差"。定式: **地图资产要全景模型, 特写模型只给特写视角(直播/手臂相机视角)用**;
    要让全景里局部清楚只能做**合并**(按 `p_world = normalize.center + p/S` 换算到同一世界系后拼高斯), 不是互相替换。
    报数时说清是哪个口径(特写留出 / 全景留出), 否则"+4dB"会被当成整张图变好了。
    另: **换了裁剪/视场就等于换了留出视角集** —— 同一场景 640×480 角落版 22.17dB 与 960×720 中心版 20.98dB
    是两个数据集的两个分数, 既不能说后者"退步"、也不能拿前者当基线算"提升";
    只能分别报"这一版覆盖哪块 + 那块清楚到什么程度"。

### 🎯 先按「仰角覆盖率」挑会话, 再开长训 —— 别先跑再评估

用户报“某个姿态就是糊”（典型：随臂抬头的视角）时，先量**每轮采集的光轴俯仰占比**，别先加步数。
从会话 `frames.jsonl` / `cameras.json` 的 6 维位姿算相机光轴俯仰角（度），逐会话统计三件：
`抬头 > +5° 的帧占比`、`最大仰角`、`中位俯仰`。实测同一台机十二轮采集的分布：
**49% / 最高+16°** · **38% / +44°** · 33% / +34° · 6% / +8° · 9% / +8°，而在役相机工作仰角已经 > +13°
⇒ 拿 6% 那轮去训 24k 步也画不出抬头的墙/顶（视角从没被观测过），这正是“训了还是糊”的量化根因。
- **定式**: 开长训前先出这张表；只合并 `占比高 + 仰角上限高` 的会话成一个数据集（合并器见上），再起训。
- 🔴 **“先跑起来再评估”是会白烧的**: 实测先起了一条抬头只占 6% 的 24k 步（跑了 27 分钟）才发现覆盖不对，
  停掉换数据 ⇒ 进度归零、ETA 重算，用户当场问「不是一直在训练么，怎么又到 16:50 了」。
  判据顺序永远是 **量化覆盖 → 选数据 → 起训**；训练没有 ckpt 续训（3DGS 只在内存里），停下就是从头再来。
- 口径上把「实时轮」与「成品」分开：400~600 步的实时轮只为可视化，**不是资产**；数“有没有产出”只数
  有 `train_report.json` 且留出 PSNR 过门的目录，不要拿“训练进程一直在跑”当在产出。

### 📏 糊在哪一层: 一张图取四个来源的 Laplacian 方差

同一口径各算 `cv2.Laplacian(gray, CV_64F).var()`，四个数就能把“糊”定位到层：
实测（同一工位）**真值 79.7 · 成品 24k 步 44.7 · 在役实时流 10.0 · 400 步实时轮 1.8** ——
⇒ 模型本身不糊（成品是 GT 的 56%），**在役流只有成品的 22%**，指明问题在“渲染用的视角超出训练覆盖”＋
“实时轮未收敛”，不在分辨率、不在训练步数。交付时把这四个数连同四联对照图一起给，比说“还是有点糊”有用。

## 训练完成 → 自动发布 + 发飞书 (无人值守交付定式)

老倪口径「训练完时，把训练好的图，发到飞书端」⇒ 交付物是**图 + 数字 + 链接**，不是一句「已完成」。

- **判完成盯产物，不按 ETA 猜**: `<out>/train_report.json` 落盘 **且** 该 out 的 `gs_train` 进程消失。时长随负载浮动(同一份 900 帧实测 3000 步 27 分钟 / 12000 步 74 分钟)，用时间猜必然错。
- 顺序固定五步，缺一步用户就只看到「没消息」:
  1. 拉 `train_report.json` + `gs.splat` + `renders/holdout_00.png` 与 `holdout_00_gt.png`;
  2. 拼**左右对照图**(左=模型渲染、右=相机原图，图上直标 PSNR) —— 用户第一眼看「有没有结构」，只给 dB 他会追问「哪里好一些」;
  3. 发布成资产目录 → `curl /gs/list` 回读取资产名/PSNR/高斯数(自己的「已发布」日志不算证据);
  4. `tools/feishu_send.py --image <对照图> --text "<资产名 · PSNR 留出/训练 · 步数 · 高斯数 · 查看链接>" --chat <oc_…>`;
  5. **回读 message_id**(`tools/feishu_check_messages.py --n 3`)并把 `{psnr, steps, n_gaussians, 图, message_id}` 落 `zmax_data/reports/gs_posttrain_<out>.json`; 交付汇报说「图 + message_id + 发送时刻」。
- 现成实现 `tools/gs_posttrain_feishu.py`(守望→发布→拼图→发送→落档一站)，起它用 `background=true` + `persist_on_release=true`(要跑 1~2 小时，别被会话生命周期带走)。
- 🔴 **“盯哪一轮/发成什么资产名”必须是参数（env），不许写死在脚本里**: 连续跑几轮时每开一轮都改常量代码 = 每轮都可能改漏、而且改的时候上一轮的守望还在跑(它会按新常量去盯一个不存在的 out 目录 ⇒ 白等到超时)。
  定式: `OUT_NAME = os.environ.get("GS_OUT_NAME", <默认>)`、`ASSET_NAME = os.environ.get("GS_ASSET_NAME", …)`，起守望时随本轮 out 目录一起传。
- 文字里**必须带口径**: `PSNR 留出 / 训练视角 / 步数 / 高斯数` + 「左=模型渲染(留出视角) 右=相机原图」; 缺了口径，群里那张图就无法判断真假。
- 🔴 守望脚本挂长驻**前**先用手动模式跑一次(`--max-wait-h 0.05`)验证它真能认出「已完成」—— 完成判据的自匹配坑见上面运维坑表(实测白等 4 小时); 要「优于现役才换资产」另走 `tools/gs_retrain_swap.py --baseline`。

## PSNR 诊断三分法（看数字就知道错在哪层）

| 现象 | 判据 | 结论 |
|---|---|---|
| 训练视角也低（<20 dB），留出同样低，高斯数正常 | 训练 13.3 / 留出 10.9，渲染一片灰糊 | **位姿/标定错** — 图片本身就对不上，不是训练不够。查 `handeye_state.json` mtime 是否早于采集时间 |
| **训练视角 ≈ 留出视角, 两个都很低**(实测 16.41 / 16.44) | 两边几乎相等 ⇒ **没有过拟合**, 模型已经把数据里的信息用尽 | 天花板在**数据侧**不是训练侧: 分辨率/JPEG 压缩(实测 640×480、单帧 14~35KB)、采集时场景里有东西在动(鬼影)、视点覆盖。加步数/调致密化都不会涨 ⇒ 先去看采集口径 |
| 训练视角 25+ dB，留出明显低 | 训练 30 / 留出 12 | 视角覆盖不足或过拟合 → 加采集点 |
| **训练视角反而低于留出**（实测训练 12.29 / 留出 13.74） | 反常识 ⇒ 留出集抽到了偏"容易"的帧: 每 k 帧抽一帧的留出方式会让留出视角和训练视角几乎重合(同一段静止/同角度) | **判据本身有偏, 不是模型好**: 该区间的 ±0.4dB 差异全落在抽样噪声里。定式 = 留出按**累计转角分块**(整段留出, 同一视角不许同时出现在训练与留出); 用每 k 抽一帧的 PSNR 做横向比较时只能认 >1dB 的差。⚠️ **train 略低于 holdout 时禁止据此断言"欠拟合"**: 实测另一次 20.38 / 20.88(差 0.5dB)也被念成"欠拟合的铁证"—— 两个数都在同一量级时, 它只说明整体质量不足, 说不出是哪种不足。判"该不该加步数"看的是**每图遍数(steps ÷ 帧数, <10 遍就是在欠拟合区) + `refine_stop` 是否卡在 steps×0.5 + loss 是否还在跳**, 不是这两个 PSNR 谁大谁小 |
| 高斯数不涨，停在 100000 初值附近 | loss 不降 | 学习率/初始化问题。增补: 先看 `train_report.json` 的 `init_source` —— 若为 `random_box` 且数据集没有 `depth/`, 根因就是**初始化**(在相机前 0.28m 摆随机盒), 实测留出 PSNR 顶在 10.6~13dB; 此时调步数/致密化全部无效, 先补深度反投影 |
| **PSNR 卡在一个数死活上不去, 渲染看起来像“一张模糊的平均色”** | 算一下**平凡基线上限** `20·log10(255 / std_of_holdout_pixels)`: 只输出每帧均值的模型, PSNR 恰好等于这个值(实测 std≈49 ⇒ 上限 **14.3dB**, 而实际卡在 **10.9~14**) | **模型就学到了“输出每帧均值”**, 没学到任何几何 ⇒ 不是超参问题。真正驱动它的只有**相邻帧看得见同一块表面**: 先量帧间基线(位移/转角分布), 帧间跳 4.8cm/1m、转角 150° 的集子注定只能到这个上限。修采集(加帧间重叠闸), 不要加步数 |

整段留出的实现要点(别自己发明抽样规则): 用**累计运动量**参数化轨迹(转角优先, 总转角 <5° 的纯平移场子改用位移),
归一化后切成 N 段(默认 8)、**只留中间那段**(贴首尾的段会引入边界效应), 留出比例 ≈1/N;
退化时(留出 0 帧 / 训练帧不足)自动回退旧的每 k 抽一帧并在报告里注明 mode;
`train_report.json` 里必须落 `holdout{mode,kind,blocks,keep,coverage,span}` + `holdout_indices`, 让"留了哪段"可事后复核。
配方与判据见 `references/quality-gate-and-capture-baseline.md`。

实测(2026-10-24)：2038 帧跑满 3000 步、112,608 高斯、1113s，训练视角 13.30 dB、留出 10.93 dB ⇒ 渲染完全认不出物体（光模块/托盘/PCB 全成一团雾）。真因 = `handeye_state.json` 停在两天前，本轮 467 帧是相机被挪后采的，旧外参反推位姿全错。**这种情况重训多少次都是糊的，必须先修标定。**

## 验证口径(交付资产前)

📎 点云读入(PLY 多属性 ⇒ NaN)· “点数够不够量尺寸”的密度判据 · “推的/量的”分开报 · 老外参失效的零运动验法
见 `references/pointcloud-read-and-measure.md`。
- 资产: ply 高斯数、留出视角 PSNR、资产 bbox 与真实工作区尺度比(与 `env_model.json` 的包络交叉核)。
- 🔴 **判"合格/不合格"一律用项目自己的门 (`tools/gs_quality.py`), 不要拿你自己更严的主观口径下结论**:
  实测一版留出 18.83dB (训练 34.58) 被我先按"糊了"口头判了不合格 —— 而门的三条 (超平凡基线 ≥3dB /
  渲染有结构 / 拟合训练视角 ≥5dB) **全部 PASS**。正确报法 = **先给门的判决与逐条数字**, 再补一句主观差距
  (留出与训练差 ~16dB ⇒ 新视角质量一般) 并点出真瓶颈 (视点基线 / 致密化)。反向也成立: 门 PASS **不等于**可交付
  —— 交付门槛仍是"有提升而非仅不回退"(同口径对照上一版)。
 - 🔴 **两个 PSNR 一起看才能定因, 只看一个就会修错地方**: 训练视角高 (>25dB) 而留出低 ⇒ 过拟合 / 视点覆盖不足
 ⇒ 动致密化旋钮或多扫视差; **训练视角也低 (<20dB) ⇒ 位姿与画面本身没对齐** (手眼失效 / 内参不匹配 /
 相机被挪), 此时调步数、调致密化、加数据**全部无效**。实测一版: 3000 步跑满、11 万高斯、训练 13.3dB /
 留出 10.9dB, 渲染出来是一片灰雾、连工作台和工件都认不出 —— 根因是 `handeye_state.json` 的 mtime
 早于本批采集, 不是训练没跑够。所以拿到 low PSNR 先分档, 再决定是改旋钮还是去重标定。
 - 📎 **把渲染结果给用户看之前自己先看一眼像素**: holdout_XX_gt / holdout_XX 两张对照排在一起看
 (形状、颜色、能不能认出工位上的东西), 不要只拿 PSNR 数字交差 —— 数字 10.9 与"糊成一片"是同一件事的两种说法,
 用户看图第一句就是"这什么东西"。坦诚报"这版渲染是糊的 + 根因 + 怎么修", 比拖一张只标了 dB 的图强。
 - 采集: `capture_summary.json` 的 `pose_*_range_mm` 必须非零(**全零 = 臂没动/位姿源不对**), 且帧数与位姿样本数对得上。
- 🔴 **"位姿跨度全零"要分清"臂真停着"还是"位姿源冻了"**: 真值文件 `tcp_out/latest.json` 的 `ts` 在前进
  但 x/y/z 一字不变时两种可能都成立 ⇒ 判据 = **跟控制器直读对一对**(`bash tools/rokae_sdk_run.sh pose`,
  它给 `sampler.age_s`): 直读值 = 文件值 ⇒ 臂**真的停着**(现场说"我动过了"往往指上一段动作,
  当前会话采到的就是静止的 1~2 个视点, 别去修位姿源); 不一致 ⇒ 位姿源冻结, 先修源再谈建图。
- 与真机同口径: 渲染出来的图喂回检测/策略, 与真机同帧做对照(别只报“看着像”)。

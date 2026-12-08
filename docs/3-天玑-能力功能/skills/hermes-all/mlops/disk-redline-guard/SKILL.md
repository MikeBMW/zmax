---
name: disk-redline-guard
description: 磁盘红线守护, 训练产物只留最后ckpt, HF缓存清incomplete, cron每2h自动执行。
---

# 磁盘红线守护 (老倪硬性指令: 磁盘绝不允许增长)

## 触发
- 磁盘使用率上升 / 训练产物堆积
- 老倪指令"磁盘红线/不允许增长"

## 核心规则
1. **训练产物**: 每目录只留最后 checkpoint (中间 ckpt 全删)
2. **HF 缓存**: 删除 .incomplete (下载残留)
3. **红线 300G** (系统盘/根 = E盘 p5; 2026-09-09 老倪从 80G 上调到 200G, 2026-09-13 再上调到 300G — 目标"不超过 300G", 超了报警)
   ⚠️ 2026-09-14 实测: 上调后仍会被训练数据/旧代数据集顶穿 (307G) —— 光靠"删中间 ckpt"不够,
   要按下面 §清理清单 手动清**被取代的旧代数据集**才算真压回来。

## 新增实测坑 (2026-09-29 根目录大整理)

### 坑 1: 按文件名 grep 引用会漏掉“变量拼接的路径”
脚本里常见 `INIT=$CACHE/$PREV/weights_epoch_1.pt` —— 按 `weights_epoch_1.pt` grep 能查到, 但**根本不知道是哪个目录**;
按目录名 grep 又查不到(`$PREV` 是变量)。后果: 删中间轮时会删掉暖启动链需要的那一轮。
**规矩**: ① 每个 ckpt 目录**至少保 `weights_epoch_1.pt` + 最后一轮**;
② 凡在 `tools/*.sh` 里被赋值的目录名(`PREV=xxx` / `ART=xxx` / `NAME=xxx`)全部当活引用, 整目录不删;
③ 删后核对: 每个被删目录的“最后一轮”+上述命名目录的引用文件仍在。

### 坑 2: 通配符消费的原料 npz 不是“零引用”
`intact_insert_dataset_v5.py --parts 'reports/X_part*.npz'` 这类**按 glob 读**的文件, 按真名 grep 永远 0 引用。
删前必须 `grep -rn '_part[0-9*]|part\*|--parts'` 查 glob。

### 坑 3: 嵌套重复目录
`stable-wm-cache/checkpoints/checkpoints/<同名 4 个目录>` —— 某次复制错位的产物(324M)。
判据: 子目录名集合 ⊆ 外层且无独有内容 ⇒ 整目录删。

### 根目录瘦身(老倪: “有用的整合”)
散落脚本/小目录一律 `mv` 进工程对应位置 + 在旧路径 `ln -sfn` 留软链(兼容优先); 删完跑一遍
`crontab -l | grep -oE '/home/ubuntu/[A-Za-z0-9_.-]+'` 逐项验证路径仍存在。

### 坑 4: 清理时控制台/GUI 会 ABRT
批量删/移多 GB 文件时, 控制台后台的扫描线程(dataset/model 遍历)会撞到正在被删的文件 →
原生库 abort(SIGABRT), 表现为“清理期间 GUI 连崩两次”。**先把 GUI 停掉或先不做扫描页**, 清完再起。

## 2026-10-10 实测: 341G → 296G (释放 45G), 并把"每天长 1G+"的两处做成了自动轮转

阶段化清理 (台账 `reports/disk_cleanup_20261010_ledger.json`), 全程控制台已停、清完复核保护区都在:

| 阶段 | 释放 | 内容 |
|---|---|---|
| 1 | ~13.6G | /var/log 追加型日志 truncate · journal/crash/apt · `~/.cache/{pip,uv,LarkShell}` · `~/.config/LarkShell` 5.1G · `~/.hermes/cache` · Downloads 已装安装包 |
| 2 | ~21.6G | 被取代的 12 个训练 run + 12 个 state_space_* 旧仿真 |
| 3 | 4.0G | `zmax_data/raw_parts` (无任何 py/sh/glob 引用) |
| 4 | ~7G | ss_live 历史状态流 6.7G→1.9G · L5 事件图 98,947→25,982 张 · HF 重复副本 1.9G · 旧采集 jsonl · reports>7天 |

**新增自动轮转 (写进 disk_redline.sh 2b.7, 每 2h cron 生效)** —— 这两处一天长 1G+, 不轮转必再顶穿:
- `zmax_data/ss_live/state_*.jsonl` + `proposal_*/energy_*`: 只留最近 **5 天** (按**文件名里的日期**比,
  不能按 mtime —— 轮转/复制会改 mtime)
- `zmax_data/vl_safety_fast_evt/*.jpg` (L5 视觉安全事件图): 只留最近 **3 天** (`find ! -newermt`)

### ⛔ 坑 5 (本次真事故): `~/.local/share/uv` 里住着**共享 Python 解释器**, 整目录清 = 6 个 venv 当场全废
- 踩法: 把 `~/.local/share/uv/*` 当普通缓存清掉。实际 `uv/python/cpython-3.11.15`、`cpython-3.12.13`、
  `cpython-3.10.20` 都在里面, 而本机 **6 个 venv** (gui-venv311 · venvs/lerobot-venv · gs-venv · dds-venv ·
  external/lerobot-smolvla-lew/gui-venv311 · external/INTACT-JEPA/.venv) 的 `bin/python` 全是软链指过去。
- 现象: 控制台起不来; `joint_train_all.py --env-check` 报「INTACT venv python ❌ / 缺 1 项」;
  `./gui-venv311/bin/python` 直接 ENOENT。**venv 本体 (site-packages) 完好, 只是解释器不见了。**
- 恢复 (1~2 分钟): `UV_PYTHON_INSTALL_DIR=~/.local/share/uv/python ~/.hermes/bin/uv python install 3.11.15 3.12.13 3.10`
  (版本号取自各 venv 的 `pyvenv.cfg` 的 `home=`), 装回即愈, 不用重建 venv。
- **通用规矩**: 清任何 `~/.cache/*` 或 `~/.local/share/*` 子目录**之前**, 先
  `for p in <所有 venv>; do readlink -f $p/bin/python; done` 看解释器在不在里面;
  uv 只清 `~/.local/share/uv/{cache,archives}`。

### 坑 6: 清理脚本会**自我匹配**, 把整个删除列表判成"活引用"
- 踩法: 兜底 grep `grep -rl "$name" tools/` 里, 脚本自己 (数组里写着这些名字) 被命中 ⇒ 全部跳过 = 白跑。
- 与 `pgrep -f "studio.py"` 把本 shell 杀了是同一类自匹配。**grep 必须 `| grep -v <本脚本名>`。**
- 同理: 审计脚本要用 `--dry-run` 先验证"在役链一条都没匹配上", 再真跑。

## ⚠️ 2026-10-15 实测: 336G → 302.8G (释放 33.3G), **手工可动杠杆已用尽**

老倪: 「检查磁盘，保持磁盘红线」· 台账 `zmax_data/backups/DISK_LEDGER.md` · 脚本 `tools/disk_redline_20261015.sh` (带 `--dry-run`)

| 类别 | 内容 | 释放 |
|---|---|---|
| 被取代训练 run | 14 个 LoRA 扫描中间产物 (lora_40_r2..r7 / lora_30* / lora_20_r2..r8 / lora_200_r2{,_merged} / l5261013_201828 / l5261014_210701) | ~26G |
| 日志/缓存 | `__pycache__` 全树 4.2G 中的在用部分 · /var/log syslog 截断 · journal/apt | ~1.3G |
| 第三方缓存 | Feishu `aha/users/<id>/profile_explorer/Service Worker`(1.5G) + `sdk_storage/log`(408M) | 1.9G |
| 历史流 | `ss_live/state_20261010.jsonl` (5天轮转收紧到 4 天) | 0.9G |
| 零引用 ckpt | `checkpoints/joint_{frozen,full_fix,reg,v3_l4l3l2,v4_deploy,valid}` (10-13 C 段同口径) | 0.5G |

### 新规矩: 引用核查的**精确口径** (本轮把 30.2G 细化为 26G, 避免了误删)
`grep -rl --include=*.py --include=*.sh --include=*.yaml --include=*.json <名> <roots>` 之后必须再滤掉
`disk_cleanup|cleanup_audit|__pycache__|\.bak|/\.curator_backups/` —— **否则旧清理脚本自己 + .pyc + .bak
会把早已被取代的 run 判成"有活引用"** (本轮 `lora_30` 全族、`lora_200_r2`、`smolvla_lew_d1` 都是被这层噪声挡住的)。
判为"零引用"后**逐条点名写进删除列表** (不通配), 且保护区名单 (cube/l5_gen_1010_big/optical_insert_v5/
unified_v16/stage_moe/d1/124042) 逐条 case 匹配否决。

### 新规矩: git 包垃圾与"修坏 ref"是两件事, 后者不一定省空间
- `rm -f .git/objects/pack/tmp_pack_*` 永远安全 (本轮 1004 个)。
- `git gc` 卡死时, 先 `git fsck` 分类: 本轮真存在 **5 个 0 字节 loose object + 坏 ref `refs/remotes/origin/mac`**
  → `rm` 掉空对象 + `git update-ref -d` 删坏 ref, `git fsck` 即由报错变**只剩 dangling** (✅仓库修好了)。
- ⚠️ 但 `git repack -Ad`/`gc` **只回收了 0.2G** —— 因为 pack 里那几个 994M/962M/960M/782M blob
  `git rev-list --objects --all | grep -c <sha>` = **1, 可达** (被某个还活着的分支的历史引用着)。
  **要拿回这 ~4G 只能改历史 (filter-repo + force push), 属于破坏性操作, 别顺手做。**
  先备份: `cp -al .git .git.hardsafe` (硬链接, 0 空间) → 修 → 验 (`fsck`/`rev-parse HEAD`/`rev-list --count`)
  → 确认无误再 `rm -rf .git.hardsafe`。

### ⛔ 唯一剩下的杠杆就是那 95G, 而且它**真的被训练配置引用着**
本轮核实: `cube_single_expert.h5` 94.9G 被
`external/INTACT-JEPA/config/train/data/ogb.yaml` + `config/eval/cube.yaml` 引用 ——
**不只是 `tools/intact/*` 脚本** (本 SKILL 旧文写的"只有论文复现脚本引用"不准确)。
按铁律"被训练配置引用的数据集属在用数据, 绝不能自己删" ⇒ **只能列清单请老倪点头**。
其余被点名的文件**本轮全部复核为活引用, 一个没动**: optical_insert_v5_disturb.h5 (studio.py)、v6_disturb
(joint_train_full.py)、l5_gen_1010_big.h5 (10-13 保留区)、l5_gen_v5/v6 + l5_train + v6_* (backbone_cont_runner.sh /
train_cog_event_head.py / stage_moe_backbone.py)、checkpoints 其余 20 个目录、demo_20260928/gs_*/sim2real_dr/vl_safety*。
> 结论口径: 手工清理的红利已吃完 (336→302.8G)。再往下压只有三条路, **全部要先得老倪一句话**:
> ① 删 INTACT 复现数据集 94.9G (可重下) ② 删 `l5_gen_1010_big.h5` 6.7G (10-13 保留区) ③ 改 git 历史拿回 ~4G。
> 302.8G 时**可用空间仍有 74G, 无运行风险** —— 别为了凑指标去动保护区。

## ⚠️ 2026-10-13 实测: 325G → 296G (释放 29G) + 把"流不落盘"定成规矩

老倪: 「torque_SCN-06-TRAY.jsonl 已 306.6 MB 这是啥？删掉，**不要自己保存**。清理磁盘，保证在 300G 以下」
台账 `reports/disk_cleanup_20261013_ledger.json` · 脚本 `tools/disk_cleanup_20261013.sh`

| 阶段 | 释放 | 内容 |
|---|---|---|
| 0 | 0.44G | **扭矩 tap 流删掉并改不落盘** (见规矩 1) |
| 1 | ~4.0G | /var/log 截断 (syslog 693M · dds-agg 251M · dds-ss 171M · dds-pub 134M) · 客户端/构建缓存 · **HF 缓存改软链** (规矩 3) · ss_live 旧状态流 |
| 2 | 23.5G | `.git` 临时包垃圾 7.7G (规矩 2) · 同族零引用 LoRA-40 训练 run 13.8G · 零引用 ckpt 目录 2.0G |

### 规矩 1: 追加型遥测流一律**不落盘** (写了就等于每天 2G)
10 Hz 逐帧 tap (扭矩/状态) = **≈2.36 KB/行 ⇒ ≈2.0 GB/天**, 25 天吃满 51G 余量。做法:
- 写入端 `tools/tdrive_bus.py`: `TAP_DIR = os.environ.get("ZMAX_TORQUE_TAP_DIR") or "/dev/shm/zmax_torque"`
  (内存盘, 重启即清) + `_trim_tap()` 环形上限 `ZMAX_TORQUE_TAP_MAX_MB`(默认 32MB, 超了留尾部)
- **最新值快照** (`torque_live.json`, 单文件覆盖写不增长) 与 pid 锁仍留磁盘 —— 实时监控照旧读得到
- 判据脚本 `tools/verify_driving_torque_topic.py` 必须**读同一环境变量**解析 tap, 否则报「tap 不存在」
- 单元文件 (仓库 `tools/systemd/` + `/etc/systemd/system/`) 两处都要写 `Environment=ZMAX_TORQUE_TAP_DIR=...`
- 删旧 tap 前先 `truncate -s 0` 再 `rm` (写入端持 fd 时 rm 不释放空间)

### 规矩 2: git 临时包垃圾能占几个 G, 而且 gc 会被"坏 ref"卡死
`git count-objects -vH` 看 `size-garbage`: 本仓实测 **3487 个 `.git/objects/pack/tmp_pack_*` = 7.7 Gib**(中断的 fetch/push 残留)。
`git gc --prune=now` 报 `fatal: bad object refs/remotes/origin/<x>` + `failed to run repack` ⇒ **先删坏 ref**
(`git update-ref -d refs/remotes/origin/<x>`), 再 gc; 或直接 `rm -f .git/objects/pack/tmp_pack_*`(它们永远是垃圾)。
清完 `.git` 15G→6.9G。

### 规矩 3: HF 缓存会悄悄开第二份
`~/.cache/huggingface`(默认) 与 `ZMAX_HF_HOME`(`zmax_data/hf_cache`) 各存一份同模型(实测 SmolVLM2 各 1.9G)。
统一为软链 `~/.cache/huggingface -> <repo>/zmax_data/hf_cache` ⇒ 省 2G 且以后不复现。

### 坑 7: 保护区核对别用错路径, 会自己骗自己
本次脚本核对 `zmax_data/models/yolo_peg_live.pt` 报「❌ 丢失」, 实际在役软链在 **`models/yolo_peg_live.pt`**
(→ `external/lerobot-smolvla-lew/models/`)。核对清单必须写**真源路径**; 报丢失先 `ls`/`readlink` 复核再动手。

## 2026-12-08 实测: 261G → 250G (释放 11G, 零风险档)

大盘先看: `/` 396G, 261G used / 116G free (70%) —— 已在红线内, 清理是预约性维护不是救火。
| 阶段 | 释放 | 内容 |
|---|---|---|
| 1 | 4.0G | /var/log 截断 (web-agent-bridge 520M · zmax-fw-render 217M · ss-engine/traj-ar/torque/tinyproxy) · ~/.cache/{jedi,pip,torch_extensions} · __pycache__ 全树(2846 目录 420M) · 飞书 update/sdk_storage.log/.cache/LarkShell · journal/apt/crash |
| 2 | 6.7G | `zmax_data/gs_assets/map_*_r<iter>` 3DGS 迭代快照 200 个 → 只留 r198/r199/r200 |
| 3 | 0.26G | `rokae_sdk/{tcp_out,logs,ft_out,rec}` 里 >7/>14 天的遥测与日志 (保留 latest.json/state.json 与全部 .json) |

**新增可重杠杆**: `gs_assets/map_*_r<iter>` 是 3DGS 优化中间迭代快照(每份 63M), 200 份 = 6.8G,
只留最后 3 轮即可; 代码里无按具体 r 值的引用(`grep gs_assets` 只有 glob)。

**⚠️ 飞书在跑时不动 `aha/users/*/{profile_explorer,PartitionsV2}`** (12G): 客户端持 fd, 且消息缓存删了要重下 ——
只清 `update/`(安装包) 与 `sdk_storage/log/`。建议停客户端再清大块, 但“禁自重启 GUI”⇒ 只停不重启要老倪点头。

**待老倪点头的大头 (本轮未动)**: `ar_evolve` 41G(1082 代 gen_*, 训练正用最新代) · `gs_scan/scan_arc_1124` 18G ·
飞书聊天缓存 12G · `rokae_sdk/tcp_out` 50Hz 位姿流 4.5G(可按 3 天轮转) · `demo_20260928/frames` 3.6G · snap 旧版 5.5G · `.hermes/state.db` 3.1G(可 VACUUM)。

## 清理清单 (超红线时按此顺序, 2026-09-14 实测把 307G→295G)

### 🆕 2026-10-07 实测: 347G → 299G (释放 48G, 一次把这套做成了 cron v5.0)

四个阶段, **先零风险后旧代**, 全程 GUI 与 auto_loop 未挂 (台账 `reports/disk_cleanup_20261007_ledger.json`):

| 阶段 | 释放 | 内容 |
|---|---|---|
| 1 | 12G | 追加型日志**截断**(zmax-dds-agg 3.8G + dds-pub 2.0G + syslog.1 705M)、apport 崩溃转储、~/.cache/uv、零引用 _probe_v5.h5 |
| 2 | 21G | 被取代的旧代训练 run (同族留最新, **当天的全留**) |
| 3 | 6G | 已判 FAIL 的 3DGS 扫描会话 4.6G、零引用旧仿真实例、旧备份 zip、HF 空仓库桩 |
| 4 | 6G | chromium Service Worker/Cache/Code Cache、ss_bypass 旧轮转 2.6G、pip/torch/npm 缓存 |

**三条新规矩 (已写进 disk_redline.sh 的 2b 段)**:
1. **追加型日志只能 `truncate -s 0`, 绝不能 `rm`** —— 服务持着 fd, 删文件后它会继续往悬空 inode 写(空间不释放还查不到)。
2. **同族旧 run 判定要用严格白名单式匹配**: `^…_l[0-9]{7}_[0-9]{6}$` 才对, 拆族用 `awk -F'_l'`
   会把 `smolvla_lew_v10` / `v10_1h` / `d1` / `lora_200`(全是被 tools/ 引用的在役链) 也算成一族 ——
   实测第一版 cron 空跑就要删 `v10_1h`。**删前必须 `--dry-run` 并确认"在役链一条都没匹配上"**。
3. **删训练 run 前再 grep 一次活引用**做兜底; 被 reports/ 引用过不算活引用(run 记录了它的数字,
   权重可由 joint_train_all.py 重训) —— 但要在台账里写明"哪个 report 曾引用它"。

**仍在那里的大头 (需人工定夺)**: `datasets/cube_single_expert.h5` **95G** —— 只有 INTACT 论文复现脚本
(`tools/intact/*`) 引用, 与当前在役光模块链无关; 删=立刻 95G 余量, 代价=重下 (HF quentinll/lewm-cube ~100G)。


| 序 | 目标 | 判据 | 省 |
|---|---|---|---|
| 1 | INTACT 权重目录中间轮 `$CACHE/checkpoints/*/weights_epoch_*.pt` | 每目录留最后轮; **保护** train config `init_weights_path` 指向的轮 (暖启动源) | 百 MB/个 |
| 2 | 被取代的**旧代数据集** | 只留 官方(cube 95G/reacher 93G) + 当前在用 `optical_insert_v5_disturb.h5`; 更早代 v3/v4.h5 可删 (可重采) | GB 级 |
| 3 | 旧代/无效链权重目录 | 无任何引用 + 判闸数字已落 reports/*.json | 百 MB 级 |
| 4 | 冒烟/探针帧包 `reports/*_smoke_part*.npz`、`*_probe_part*.npz` | 冒烟残渣 | 百 MB 级 |
| 5 | HF `*.incomplete` | 下载残留 | 视情况 |
| 6 | **docker 未用镜像** `docker system df` (Images ACTIVE=0, 无容器) | 本机训练走原生 venv 时容器镜像纯占地; `docker rmi <img>` 可重拉 | **GB 级** (本次 pytorch-cuda 9.6G) |
| 7 | 系统缓存: `journalctl --vacuum-size=200M` / `apt-get clean` / `/var/crash/*` / `~/.cache/pip` / `~/.cache/LarkShell` | 可再生的日志/包/崩溃转储/客户端缓存 | ~1.3G |
| 8 | 训练侧**零代码引用**的旁支 ckpt 链 (`grep -rln <名> --include=*.py --include=*.sh --include=*.yaml . ~/.hermes/scripts` 排除 outputs 自身与日志/state.db) | 本次 v10_r2/v10_r2b 零引用可删; 但被 tools/ 活代码引用的 v10/v10_full/_1h/_fast/_v8/_d1 **必须留** | 百 MB~GB |

**2026-09-14 22:15 实测**: 295G→281G (解放 14G), 最大两笔 = docker 镜像 9.6G + 零引用 ckpt 链 2.8G。台账 `reports/disk_cleanup_ledger_20260914_b.json`。

**删前三条铁律 (v4 脚本已内建前两条)**:
1. `grep -rn "<文件名>" --include=*.py --include=*.sh --include=*.yaml ~/.hermes/scripts l4_ab lerobot-smolvla-lew/tools INTACT-JEPA/config` — 有引用先问"引用的还活着吗"
2. 被**启用中的 cron** 引用的文件: 先 `pause` 那条 cron 再删 (本次: v5 判闸哨兵 cron 24dd99948466 引用 v4.h5 → 先 pause)
3. 先 `sha256sum` 留证 + 写台账 JSON (含 sha256/尺寸/重采命令/保护区核对), 台账样例
   `lerobot-smolvla-lew/reports/disk_cleanup_ledger_20260914.json`

**红线** 300G; 删完必须复核保护区 (在用的数据集/暖启动源/在跑目录) 仍在, 且训练进程仍活着。


```bash
# 手动执行
bash ~/.hermes/scripts/disk_redline.sh
# 已注册 cron (每 2h 自动, job: 磁盘红线守护)
```

## 脚本位置
`~/.hermes/scripts/disk_redline.sh` — 清理 + 检查 + 告警一体
⚠️ 红线改值要 **SKILL.md 与 disk_redline.sh 两处同步** (2026-09-09 80→200G: SKILL 核心规则 + 脚本
`used_gb -gt 200` / `红线 200G` echo 字符串三处都改; 只改一处下次告警口径就不一致)

## 注意
- bc 算术在 WSL 可能缺失 → 用 `awk int()` + `[ -gt ]`
- 只删中间 ckpt 不动 last (训练需要)

---
name: zmax-release-versioning
description: Use when 老倪说「小版本迭代到 X.Y.Z / 保存数据」— 版本号多处同步、产物归档、tag 推送一条龙。
version: 1.0.0
author: hermes-agent
license: proprietary
metadata:
  hermes:
    tags: [release, versioning, archive, git, tag, zmax]
    related_skills: [zmax-engineering-repo, git-history-slimming, live-service-change-discipline]
---

# Z-MAX 小版本迭代 = 改号 · 归档 · 推 tag

## When to Use
- 「小版本迭代到 5.50.741」「保存数据」「打个 tag 推上去」「发个 Release」。
- 要确认"这版到底改了哪些文件/产物在哪"。

## 铁律

1. **版本号只用用户给的数字。** 没给数字时只改内容、不改号; 自选版本号是明确被禁止的。
   🔴 **改号前先读仓里的"实际当前版本", 不信记忆/上一份报告里的号**: 并行 session 会把号往前推
   (实测记忆里记 5.50.753 而仓里 HEAD 已是 5.50.756)。`head -30 VERSION.md` + `grep -rn '5\.50\.\d{3}' tools/gui/studio.py | head -3`
   先定基线, 再 `bump_version.py --to <用户给的目标号>`。**用户给的目标号与当前号之间的号不补、不改** ——
   `bump_version.py` 会打印 `旧号 → 新号` 两行, 对不上就是基线读错了。
1b. **被问「代码是 X.Y.Z 么 / 功能都同步了吗」先分清版本标签与 git 位置 + 报清同步边界**:
   - 版本标签看 `VERSION.md`、`studio.py`、`update_checker.CURRENT_VERSION`、对方 `VERSION.txt`；git 看 `git log -1` + `git describe --tags`。HEAD 可能在 tag 之后很多提交（实见过 tag 后 207 个提交）⇒ 不能只答“是 X.Y.Z”掩盖代码比 tag 新，也不能只报 HEAD 让用户以为不是该版本；**两件分别写**。
   - “同步了”要有对账：对目标机 `rsync -rnc` 或逐文件 md5 对比代码目录；`--update` 会因 mtime 跳过内容不同文件，必要时用 `scp`/`--checksum` 强制；每轮把差异清零（过滤掉 `skipping non-regular` 噪声）。
   - 同步范围要明说：核心 `tools/src/deploy` + 关键 flow/hooks/home 同步 ≠ 全量 `zmax_data`/模型权重/训练产物/`external`/`docs`/`tests` 镜像；没做的目录/数据点名，不要答“所有功能都同步”让用户误解。

2. **数据不靠 commit 保存。** `zmax_data/` **和 `data/`** 都在 `.gitignore` 里（画布真源 `data/database/zmax/sources/canvas/state_space_obs.json` 也在其中）⇒ 「保存数据」= **归档目录 + 清单 + sha256**,
   不是 `git add zmax_data`(会 fatal 或静默不入库)。实测 `git add data/.../state_space_obs.json` 直接回
   `The following paths are ignored by one of your .gitignore files` ⇒ 画布/配置改动的留档只能靠
   `cp` 到 `zmax_data/snapshots/` + `archive/zmax_state_*.tar.gz`， commit 里只会有代码。
3. **commit 与 tag 是两条推送。** `git push origin HEAD` **不会**带上 tag ⇒ 必须再 `git push origin vX.Y.Z`,
   并回读**精确 ref**: `git ls-remote --tags origin 'refs/tags/vX.Y.Z*'`。
   别用 `'vX.Y.*'` 加 `| tail` 验收: ls-remote 输出按**字典序**排, `v5.50.746` 排在 `v5.50.78`/`v5.50.79` 之前,
   tail 只看得到别人的 tag ⇒ 会误判"没推上去"、白推一遍。
4. **`config/` 是软链, 不进 git。** `config -> data/database/zmax/sources/config`, 本轮改过的标定/权重 json
   (`config/calib/*.json`) 必须显式 `cp` 进归档 `data/` —— 否则"保存数据"恰好漏掉唯一的参数真源。
5. **证据只写数字。** 归档里的 evidence 放实测值(延迟/幅度/前后对照), 不写过程叙述。
## 步骤

### ① 改号 (一条命令同步全部位置)

```bash
cd ~/zmax && ./gui-venv311/bin/python tools/bump_version.py --to 5.50.741 --summary-file /tmp/v.txt
```

- summary **一行写完**: 做了什么 + 根因。它会被同时写进 studio.py 的 changelog 与 VERSION.md 表首。
- 该工具覆盖的口径(漏一处就会出现"界面还显示旧号"): studio.py 三处显示(QLabel/状态栏/关于框) ·
  `update_checker.CURRENT_VERSION` · `version_sync.zmax_ver` · `src/lerobot/ops/docs_sync.py` 两键 ·
  `tools/ci/integrity_check.EXPECTED_VERSION` · changelog 行 · VERSION.md 新行。
- 看完它打印的"旧号残留": **只允许留在历史行**(VERSION.md 旧行、旧 changelog); 其它任何命中都要改。
  复核: `grep -rn '5.50.740' --include=*.py --include=*.md . | grep -v 'v5.50.740 |'`。

- 🔴 **改号前先给每一处命中定性；全仓 `replace_all` 会改坏基线**。全仓 grep `5.50.7x` 实测命中四类，**只有第一类该改**:
  ① **当前版本号（改）**: `studio.py` 三处显示(QLabel / 状态栏 showMessage / 关于框 HTML) ·
     `update_checker.CURRENT_VERSION` · `version_sync.zmax_ver` · `ci/integrity_check.EXPECTED_VERSION` ·
     `src/lerobot/ops/docs_sync.py` 两键(version / zmax_version) · 归档与 savepoint 脚本里回显的号 ·
     VERSION.md **新增**一行 · `studio.py` changelog **追加**一行。
  ② **基线产品版本（绝不改）**: 评估分析页「有性能提升才准升级」对标用的那个基线版本号。改了等于把标尺一起挪走，
     之后所有「有提升/零回退」的结论都失效。
  ③ **历史 changelog 与 VERSION.md 旧行（不该改）**: 改了历史就失真，下一版读的人无法回溯根因。
  ④ **注释里的占位写法（别误判）**: 形如 `"Z-MAX v5.50.73x"` 讲的是像素宽度一类的占位符，不是版本号。
  ⇒ 一律 `grep -n` 逐条看上下文再改，改完把四类命中各举一例回读。
- **自检正则要锚够宽**: 用 `5\.50\.\d+` 自查会把 `5.50.73x` 和基线 `5.50.735` 一起抓出来报不一致（假红）⇒
  正则钉到 `5\.50\.\d{3}`，并显式排除基线与历史行；否则你会去「修」一个本来就对的地方。
- **`setWindowTitle` 没有硬编码版本**: 它走 `_console_title(<product>)` 动态拼。动手前先看目标处是不是变量拼接，
  别照着旧版本文档里的「两处」去找一个不存在的硬编码。

### ② 归档 (这才是「保存数据」)

直接用 `templates/archive_release.sh`(本技能自带, 复制后只改 `VER`/`BASE`/MANIFEST 主题; 仓库里另有
`tools/archive_release_<ver>.sh` 历史同类脚本可参考), 产物:

```
zmax_data/release_<ver>_<YYYYMMDD>/
  tools/ gui/ src/ docs/      ← 本轮改动过的代码(只拷改过的, 不是整仓)
  data/                       ← 数据快照: 模板/轨迹/状态 json/jsonl
  logs/                       ← 运行日志(证明跑过)
  evidence/measured_<date>.md ← 实测数字汇总
  MANIFEST.md                 ← 主题 + 改动清单 + 目录说明
  sha256sums.txt              ← find . -type f ! -name sha256sums.txt | sort | xargs sha256sum
```

验收(缺这条等于没验): 在归档目录里 `sha256sum -c sha256sums.txt` **全 OK** + 报文件数与体积。

- **只说「保存数据，推送代码」且没给版本号/不涉及关机/发版**：不改号、不打 tag。做一份场景快照 `zmax_data/snapshots/<area>_<YYYYMMDD_HHMM>/{code,data,MANIFEST.md,sha256sums.txt}`：`code/` 只放本轮改过的源码，`data/` 放场景/状态/IK json，`MANIFEST.md` 写主题+commit+实测数字；`find . -type f ! -name sha256sums.txt | sort | xargs sha256sum > sha256sums.txt && sha256sum -c --quiet sha256sums.txt`。代码若已在 HEAD 且已推送，`git push origin HEAD` 后必须回读 `git rev-parse HEAD == git ls-remote origin refs/heads/main | cut -f1`，并逐文件 `git hash-object <f> == git rev-parse origin/main:<path>`；工作区里并行 session 的脏 `M`/`??` 不 add、不 commit，汇报点名。

- **「保存数据，记忆，代码推送」里的记忆**: memory 工具接近上限时在**同一次 batch** 里 replace 压缩旧条目 + add 新条目（单 add 超限会被拒）；随后 `cp ~/.hermes/memories/MEMORY.md` 到 `docs/7-瑶光-记录追溯/memory/hermes-jingjing-memory-<date>.md` 与 `hermes-jingjing-memory-latest.md`，commit+push；快照目录也放 `memory/{MEMORY.md,USER.md}`，用 `cmp -s` 回读字节一致。

- **远端在役代码先 `scp` 到 staging 目录, 归档脚本只从 staging 拷** —— 脚本里不嵌 `ssh`（嵌了就没法重跑、
  也没法在远端掉线时看出缺件）。staging 用 `~/.hermes/cache/scratch/rel<ver>/{orin,intel}/`。
- 🔴 **`scp` 一次传多个文件会部分失败而不报错**: 必须 `ls` 回读 staging 清单, 逐个对名字。
  实测漏了一个 `traj_*.json`（清单里只剩 4 个而非 5 个）, 不核对就会把"轨迹文件"这一项静默丢出归档。
- 🔴 **code 清单必须由上一版 tag 现场算, 并滤掉同步噪声**: `git diff --name-only <上一版 tag>..HEAD` 循环拷,
  不手写 `FILES="..."`。但那个 diff 会被 **Hermes 技能/记忆同步提交**灌满(实测 35 个变更里大绝半是
  `docs/3-天玑-能力功能/skills/hermes-all/**`、`docs/7-琥珀-记忆追溯/memory/**`、`*.code-workspace`),
  归档要的是"这版交付了什么", 不是备份技能库 ⇒ 循环里 `skip` 掉这三类, 剩下才是产品代码(本次 11 个文件)。
  判据: `find code -type f` 清单里既要有本轮新工具, 也要有改过的页面/服务(.html/.py), 一个都不能缺。
  🔴 **噪声过滤用 pathspec, 不要用 `grep -vE '^docs/3-'` 后置过滤**: git 把中文目录名输出成
  `"docs/7-\347..."`(带引号 + 八进制转义), 前缀正则一条都匹配不到 ⇒ 技能库备份整批被当产品代码拷进 `code/`
  (实测 84 个文件里绝大半是同步噪声)。正确写法把范围钉在目录上:
  `git diff --name-only <tag>..HEAD -- tools/ src/ dds/ gui/ .github/ VERSION.md deploy/`,
  再在循环里 `case` 掉 `deploy/update/*` 与 `*.code-workspace`; 跑完报 `code files: N` 并抽查本轮新脚本在不在。
- **归档文件数上千是正常的**: `data/config` 全量拷贝（calib + platform）单项就有 700 余个文件、5 MB。
  看到 700+ 文件不要以为拷错了, 按目录 `find | wc -l` 分组报一次即可。
- 🔴 **日志先截尾再归档**: 常驻服务的 log 是 GB 级增长, 整份拷进去会把归档从几十 MB 撑到 760 MB
  (实测两份 log 352 MB + 384 MB)。做法: `tail -n 4000 <log> > logs/<name>.tail.log` 后再删原件,
  在 MANIFEST 里写明"日志仅保留尾部 N 行"——归档是给人回溯的, 不是备份运行日志。
  同理 `reports/` 全量归档可能到 GB 级/数千文件, 规模要报出来 (`find | wc -l` + `du -sh`), 不静默。

### ③ 提交与推送

```bash
git add VERSION.md tools/gui/studio.py tools/gui/update_checker.py tools/gui/version_sync.py \
        src/lerobot/ops/docs_sync.py tools/ci/integrity_check.py tools/archive_release_<ver>.sh
git commit -m "vX.Y.Z: <一句话主题>"
git tag vX.Y.Z
git push origin HEAD && git push origin vX.Y.Z
git ls-remote --tags origin 'refs/tags/vX.Y.Z*'   # 回读: 新 tag 在不在这边 (别用 'vX.Y.*' + tail)
```

- **推完要等 CI 真出包再回话**: 一个 `Build Desktop` workflow 里带 Windows + macOS **两个 job** ⇒
  轮询只看那个 run 的 `status/conclusion`，不要要求"至少两个 run"（会等不到而白转）；
  两个 job 都 success 后 `GET /releases/tags/vX.Y.Z` 回读**资产名/体积/state=uploaded**，才把下载链接给他。
- **`in_progress` 不等于卡住 —— 看 steps 才能给人进度**: 总状态只有 in_progress/completed，用户问"好了没"时拿不出信息。
  查 `/actions/runs/<id>/jobs`，每个 job 有 `steps[]`: 报「成功 N/总 M + 当前那一步的 name」
  (Windows job 23 步、macOS 20 步)，这才能客观地说"在 PyInstaller 那一步"。
- **两个 job 的耗时预期**: Windows job 要装 mujoco/metaworld + PyInstaller + 冻结核验 + 再打一份 onedir 免解包版，
  macOS job 起步更慢 ⇒ 整个 run **20~40 分钟是正常**，别在 10 分钟时就说"卡住了"或重跑。
- **资产选哪个**: 要在某台机器上**跑**(演示/自测) 拿 `*-win64-nounpack.zip`(onedir，不往 `%TEMP%` 解包，启动快)，
  给别人**发单文件**才用 onefile 的 `.exe`。包先落到目标机本地盘再跑，不要从网络共享/映射盘里直接执行。
- **没有 `gh` 也能查 CI**: token 从 git 凭据库取, 走 REST（不要因为 `gh: command not found` 就说无法查）:
  ```bash
  TOK=$(printf "protocol=https\nhost=github.com\nusername=<user>\n\n" | git credential fill 2>/dev/null | grep '^password=' | cut -d= -f2)
  curl -s -H "Authorization: Bearer $TOK" "https://api.github.com/repos/<owner>/<repo>/actions/runs?per_page=3"
  curl -s -H "Authorization: Bearer $TOK" ".../actions/runs/<run_id>/jobs"          # 逐 job 的 status/conclusion
  curl -s -H "Authorization: Bearer $TOK" ".../releases/tags/<tag>"                 # assets[].name/size/state
  ```
- 🔴 **轮询不要用长 `sleep` 堵在前台**: 前台默认 180s 上限, `sleep 240` 会被直接杀掉报 `exit 124`
  （看着像 CI 挂了或命令出错）。写成轮询脚本用 `background=true, notify=true` 跑（每 30s 查一次、
  `conclusion` 一到就打印两个 job + release 资产），自己继续做别的。
- **界面上的版本号不会自己变**: 控制台进程是用旧源码起的 ⇒ 改完号必须清实例、单实例重起，
  然后截图 OCR 回读新号（源码 grep 只证明文件改了，不能证明他看到的变了）。
- 🔴 **tag 之后又发生新改动**: 另起一个普通 commit 直接 push，**不补 tag、不自己升版本号**（版本号只用用户给的那个）。
  汇报时**必须先分清这批改动进不进包**，两种口径不能混：
  ① **服务端热读 / 数据 / 配置**（页面 html、unit、json、tools 脚本）⇒ 那个 tag 出的包里没有它也不影响使用，一句话点明即可；
  ② **客户端 GUI 代码（studio.py / tools/gui/** / 新工具模块）** ⇒ 包里**真的没有这些功能**，必须明说
  「这个包不含 X」，并给出下一步：「要进包我发 X.Y.Z+1」。不说清楚，用户下一句必然是「那我下的包里到底有没有」。
- 🔴 **分叉合并(backup→reset→cherry-pick)之后不要 cherry-pick 版本号提交**: 版本提交带着旧基线的
  studio.py / VERSION.md 上下文, 挑进来必冲突; 只挑功能提交, 然后在新 HEAD 上**重跑**
  `bump_version.py --to <目标号>`, 再 `git tag -f`。tag 是唯一指向, cherry-pick 换了 sha 就得重打。
- 轮询可以直接跑 `scripts/ci_watch_release.sh <tag> <sha8>`(后台 + `notify=true`), 它按 sha 认 run、
  逐 job 报「状态/结论/成功步数/当前步」, run completed 后自动回读 `releases/tags/<tag>` 的资产名与体积。
- 🔴 **用户说「发布跨平台版本(Windows/macOS)」但没给版本号**: 不许自选号 ⇒ 走 `workflow_dispatch`
  触发 `build-win-exe.yml`, `inputs.tag` 传 `dev-snapshot`: 两个平台照建、照样上传到同一个 Release,
  而 exe 的版本属性会因 `tag` 不是 `x.y.z` 自动回退到 `VERSION.md` 里的真版本号(workflow 自带该兜底)。
  ```bash
  TOK=$(printf "protocol=https\nhost=github.com\nusername=<user>\n\n" | git credential fill 2>/dev/null | grep '^password=' | cut -d= -f2)
  curl -s -X POST -H "Authorization: Bearer $TOK" -H "Accept: application/vnd.github+json" \
    https://api.github.com/repos/<owner>/<repo>/actions/workflows/build-win-exe.yml/dispatches \
    -d '{"ref":"main","inputs":{"tag":"dev-snapshot"}}' -w "\nHTTP %{http_code}\n"   # 204 = 已触发
  ```
  前置: 本轮代码已 push 到 main(dispatch 从 `ref` 取源码, 工作区改了但没推 = 包里没这改动)。
  汇报口径: 三个资产下载链接 + 一句「挂在 `dev-snapshot` 上, 给我版本号我一条命令改成正式 tag 重出包」。
  🔴 **收尾判据看 jobs 不看 run 总状态**: 实测「回填本版摘要」(拿 VERSION.md 改 release 正文)那一步会 failure,
  而 Windows/macOS 两个 job 各自全绿(27/27 · 22/22 步)、三个资产 `state=uploaded` ⇒ 包是好的;
  汇报里点名那一步失败与本轮无关, 不要因此重跑或改包。
- 🔴 **新增 `src/lerobot/**` 子包（算法层/新策略）必须同时加进三处 pyinstaller 命令的 `--add-data`**
  (Windows onefile / Windows onedir 免解包版 / macOS)。打包闸与资产核验是**清点文件**，漏包照样全绿；
  只有冻结核验（真跑 `--engine-selftest`）会真 import，报的是导入链深处的 `ModuleNotFoundError`。
  CI 红了的完整诊断顺序与四类根因见 `references/ci-packaging-gate.md`。

### 🔴 main 分叉 + 工作区脏: 走 merge, 不走 rebase

`git push` 被拒且 `git status -sb` 显示 `[ahead N, behind M]` 时, 先分清 M 是什么:

```bash
git fetch origin
git log --oneline HEAD..origin/main        # 远端多出的提交是谁
git diff --name-only HEAD..origin/main | grep -E '<你要提交的文件>'   # 空 = 远端没碰你的代码
git branch -f local-backup-$(date +%m%d) HEAD   # 保险
```

- 若多出的提交全是 `sync: Hermes … 记忆同步 (daily)` 且**不碰你要提交的文件** ⇒ 直接 `git merge origin/main --no-edit`。
  不要 rebase: 工作区常有几十个不是自己改的 `M`(并行 session/画布回写), rebase 会因脏树拒绝或 autostash 冲突。
- 冲突几乎只会落在 `docs/*/memory/hermes-*-memory-<date>.md`(add/add, 两边各自生成过同一日期快照)。
  这类文档取**本地较新的一份**: 用 `git diff --name-only --diff-filter=U -z | xargs -0 -I{} git checkout --ours -- "{}"` 再 `git diff --name-only --diff-filter=U -z | xargs -0 git add --`，
  最后 `git commit --no-edit -m "merge: origin/main … 冲突文件取本地较新一份 (memory 快照, 不影响代码)"`。
  ⚠️ 不要照抄 `git checkout --ours -- "docs/7-*/memory/"`: 引号内 glob 不展开，git 报 `pathspec ... did not match any file(s)`，冲突完全没解。
- 然后 `git push origin HEAD:main`。**脏工作区下绝不 `reset --hard` / `rebase`** —— 会把并行 session 未提交的改动一起清掉。
- 验收两件, 缺一件不算推上去:
  ① `git ls-remote origin refs/heads/main` == 本地 `git rev-parse HEAD`;
  ② 逐文件字节相等: `git hash-object <f>` == `git rev-parse origin/main:<f>`(输出 SAME/DIFF)。
  只报“push 成功”不够 —— 还要证明远端那份就是你验过的那份代码。
- 汇报口径: 点名 merge 冲突只发生在 memory 快照、取的是本地较新一份; 并声明工作区里**还有一批不是本轮改的 `M`**
  (技能同步/画布回写), 既没提交也没动 —— 不揽功, 也不静默。

### ④ 收工 / 关机前 (没给版本号也照样要"保存数据")

「保存数据, 准备关机」不是一句安慰话 —— 按顺序跑完这五步再回话:

1. **代码**: 只 `git add` 本轮真改过的源码 (新 tools/ 子目录、判据、gui 文件), **不 add** 一次性的
   `*_tmp.py` / probe 脚本; 然后 `git commit` + `git push origin HEAD`, 回读新 commit sha 再报。
   🔴 **先确认这段时间有没有别人在同一个仓提交**: `git log --graph --oneline -12` + `git status -sb`。
   收工时 `HEAD` 顶上常挂着**不是自己写的**提交(并行 session / cron agent 在同一仓干活, 实测几小时里插进来十来条),
   而 `git status` 干净只说明"没有未提交改动", **不代表只有我在动这个仓**。两件事必做:
   🔴 **本机 crontab 里就有作业会动这个仓**: `*/10 * * * * ~/bin/zmax_sync.sh all`(内含 `git reset --hard` +
   一条 `sync:` 提交), 另有 `*/1~*/15 rsync ... user@host:` 从对端拉日志。看到"HEAD 顶上一条不是我提的 sync 提交"
   "成批 M 一会儿又回干净", 先 `crontab -l` + `tail ~/.zmax_sync_cron.log` 定性, 不要往自己或并行 session 上
   归因; **自己的未提交改动不要留在树里跨过 10 分钟** —— 它可能被 reset 掉(已 commit + push 的才安全)。
   这条也是"机器莫名变慢/界面卡"的常见元凶之一(每分钟的 ssh rsync), 降为 `*/15` 即明显缓解。
   ① 本地领先远端(`## main...origin/main [ahead N]`)的提交要 push, 别让工作留在本机等关机;
   ② 报告里点名"这几条不是我提的 + 它们做了什么", 不揽功, 也不要把别人没做完的改动当已完成汇报。
   🔴 **收工先 `git fetch origin` 对齐再报基线**: 本地 HEAD 可能**落后** origin/main（cron 的 `sync:` 提交插进来），
   `git status -sb` 只显示 `## main...origin/main` 时看不出 ahead/behind ⇒ `git pull --ff-only` 后用
   `test "$(git rev-parse HEAD)" = "$(git ls-remote origin refs/heads/main | cut -f1)"` 回读相等才报 HEAD。
   🔴 **只剩行尾(CRLF)差异的 `M` 文件 `git checkout` 也清不掉**: `git diff --ignore-cr-at-eol --stat` 无输出 = 内容没变，
   只有 CRLF↔LF；不 commit、也不当没看见，汇报里点名「仅行尾差异、未提交」。
   🔴 **`systemctl set-property` 的 drop-in 在 `/etc/systemd/system.control/`，不在 `/etc/systemd/system/zmax-*.service`**：
   状态快照要连它一起 `cp`；sysfs 调参（如 `intel_pstate/max_perf_pct`）重启即回默认、不进归档，写进《关机清单》并写明恢复/失效口径。
   🔴 **`git status` 看不见被 .gitignore 的配置**: 本轮改的 `.vscode/launch.json` 这类调试/启动配置压根不入库
   ⇒ 对你改过的每个路径跑 `git check-ignore -v <path>`, 命中的 `cp` 一份进 `zmax_data/ss_live/<name>.bak-<date>`,
   报告里给绝对路径; 否则关完机这份"下次能复现"的配置没有任何副本。
   🔴 **未跟踪的 `??` 文件可能是并行 session 的产出** (如 `tools/shadow_*.py`): 不要当垃圾删, 也不要不声不响地留着——
   先 `./gui-venv311/bin/python -m py_compile <f>` 逐个过一遍 (只对 `.py` 跑; `*.sh` 混进同一批会报 invalid character 误判), 能编译的一并 `git add` 入库,
   commit 里写一句"并行 session 产出, 非本轮开发", 汇报时点名。关机前的唯一目标是**不留未入库的可执行文件**。
   🔴 **被跟踪文件的批量改动先定性再决定入不入库**: 收工时常见几十个**已跟踪**文件同时是 `M`
   (并行脚本/索引器扫过一轮: 实测 80 个 `nodes/n_*.py` 的 `SOURCE_SYMBOL` 被统一改成 `def main` 之类,
   并追加了 `source_line`)。先抽三个看 `git diff`, 判断是“元数据批量刷”还是真改动;
   判断质量不行的定式是 **先留证据再回滚**: `git diff <子目录> > zmax_data/snapshots/<name>_<ts>.patch`
   → `git checkout -- <子目录>` → `git status` 干净后继续发版, 并在汇报里点名“这批不是我改的、已回滚、patch 路径”。
   不要因为“能编译”就顺手 commit —— 发版提交里的假绑定会在下一轮被当成真源。
   commit+push 之后补一条 `sync`, 再关机 (写缓存/挂载未落地的风险与"已保存"的说法直接冲突)。
2. **状态快照** (这才是数据): 进 `data/database/zmax/archive/state_<date>_preoff/` 拷 `sources/config` 全量、
   `zmax_engineering.db`、`zmax_space.proj`、`config_meta.json`, 再拷一份 `/etc/systemd/system/zmax-*.service`
   + `~/.config/systemd/user/zmax-*.service` (下次重建环境靠它); 最后 `tar czf archive/zmax_state_<ts>.tar.gz`,
   报出 tar 体积与文件数。
   - **关机归档不要扫整个 `tools/`**: `tools/intact_inproc_libs/` 可达 274MB、`docs/*/preview/` 35MB 以上、旧 `_synced_bak_*` 目录都不入库; 只 `cp` 本轮明确清单或按 `git status` 分主题提交, 在 MANIFEST 点名未入库大件与原因。
   - **场景/画布数据别手搓打包**: 有现成 `./gui-venv311/bin/python tools/scene_data_snapshot.py` ——
     一步出 `zmax_data/snapshots/scene_<ts>.tar.gz` + 同目录 `MANIFEST_<ts>.json`(逐文件 sha256 前 16 位),
     末尾自带 `--verify` 自校验; 收尾再跑一次 `--verify` 把 sha 报给用户(实测 49 文件 / sha[:16])。
   - **权重与模型产物清单按 `zmax_data/models/` 找, 不是 `outputs/`**: 训练产物落在 `zmax_data/models/<name>_<ts>/`
     (如 `l5_vlm_lora_<ts>/adapter_model.safetensors`), `find outputs` 会得 0 条然后误报"今天没产出权重"。
     清单写 `路径 | 字节 | mtime`, 大件不拷。
   - **归档里要引用的远端产物先探活**: 另一台机器(如 intel)上的质量 json / 地图 png 先 `ping`+`ssh` 一次再 `scp`;
     对端已掉线就把该项标成"在远端磁盘, 未取回", **绝不静默略过** —— 否则清单看起来齐全, 实际少件。
3. **工程库重建并核对**: `./gui-venv311/bin/python tools/engineering_db.py build` 然后 `... check`,
   必须看到"判据全绿"。改了 config/产品真源不重建 = 下次 check 报漂移。
   🔴 **check 红但非本轮引入时如实点名**: 如 `⑦b fn_notes 86/87`（一条新功能缺 note）这类历史缺口，报「除 ⑦b 外全绿 + 缺失功能名」，不要为了关机假报全绿，也不要把判据红甩给本轮代码。
   🔴 **收工前 `git checkout` 还原过被 GUI 回写的真源(如 `flows/state_space_obs.json`)就必须再 `build` 一次**: 库里记的
   还是还原前那份 sha ⇒ 直接 `check` 报 `❌ 判据失败: drift ['canvas']`, 而画布内容本来就是对的。顺序固定: 还原 → build → check。
4. **开机自启清单**: 逐个 `systemctl is-active/is-enabled` (含 `systemctl --user` 的 GUI 服务),
   把 enabled 的服务列给他 —— 并且要真的 **enabled**, 本次手工 `setsid nohup` 起的服务要补 unit
   (否则重启就没了, 而他会以为还在)。
   🔴 **`is-enabled` 不是二值: `static` / `indirect` / `disabled` 都等于“开机不会起”** —— 那份清单里
   `active` 但 `static` 的 (无 `[Install]` 段) 当时在跑只是被人/`systemctl start` 拉起来的, 必须归到
   "开机后手动跑" 那一类; 权威名单用 `systemctl list-unit-files --state=enabled --no-legend '<前缀>*'`。
   **`oneshot` 单元完成后 `is-active` 回 `inactive` 是正常态**, 不是挂了 —— 报之前先看 `Type=`;
   把它当异常会让用户开机后看到 inactive 又白查一轮。
5. **关机影响面必须先讲**: 哪些公网/远程链路跑在这台机器上 (隧道、反代、docker 里的 ROS 节点),
   一关机就死; 哪些在别的机器上, 不受影响。让他出门前就知道了, 不要等他到了现场才发现 502。
   🔴 **"谁靠本机上网"也是影响面**: 本机若在替别的机器做 NAT 出口/默认网关, 一关机那几台当场断外网
   (实测对端整段产线的默认网关就是本机那张 USB 网卡 ⇒ 关机/拔卡同时带走对方跑的飞书 gateway 与真机执行链)。
   这类共享上网规则属于基础设施, 收尾不要顺手删 (重复 unit 与 `ExecStop` 删规则的坑见 `systemd-boot-services`)。
   顺带报**本机哪些服务一关就没人顶**: 消息通道/网关、各 87xx 页面与推流、FIFO 执行器 daemon ——
   这几项列清楚比一句“服务会停”有用得多。
6. **把"开机后必须手动跑一次"的东西单独列出来**, 别混进 enabled 服务清单里：
   本仓 `tools/boot_restore.sh` **没有开机自启**(不在 systemd unit、也不在 crontab) —— 它才是补起
   l5_live_mark / vl_safety_monitor / 深度源 / 实时标注器的入口 ⇒ 台账上写一句「重启后手动
   `bash tools/boot_restore.sh local`」, 否则用户开机看到图不刷新、标注不动。
   验收口径: `systemctl is-enabled` 的那批会自己起, `boot_restore` 那批不会 —— 两类分开写。
7. **已知在崩的东西先定性, 并说清它重启后依旧会崩**（实测两容器 `RuntimeError: network: network connection`
   = 本机没接产线网、连不上机器人控制器）⇒ 否则开机后他一眼看到 `Restarting` 就当成新故障又查一轮。
   同时点名**另一台机器上没在跑的节点**(如 Orin 的取流节点)不会因本机重启而回来。
8. **关机这一步 hand off 给用户, 不要承诺"我来关"**: `shutdown`/`reboot` 在 agent 的 unconditional
   blocklist 上, 任何审批模式(--yolo / approvals.mode=off / cron approve)都绕不过 ⇒ 你的交付边界是
   "数据保存完 + 把命令交给他自己敲", 报告里直接给 `sudo shutdown -h now`。
   收尾顺序固定: commit+push 回读 sha → 被 .gitignore 的配置单独 `cp` 备份 → `sync` 落盘 → 给关机命令。
9. **`reports/` 里的结论文件是唯一副本，单独归档一遍**: `reports/*.json|*.md|*.patch` 全在 .gitignore 里（消融结果、取证、未应用的补丁），
   关完机就没了。先 `du -sh reports`：几十 MB 时整目录 `cp` 到 `zmax_data/deliverables/<批次>/reports_archive/`（实测 1970 个文件 / 22 MB）；
   GB 级（实测 2.2G）不要整拷，按本轮/最近日期只拷关键结论文件，并在 MANIFEST 与汇报里写明未整拷的原因与范围，绝不静默略过。
   无论整拷还是精选，都要在关机清单里点名几条**关键结论文件**（哪个文件支撑哪个结论），否则归档了一堆没人知道哪条重要。
10. **落一份《关机清单_<date>.md》**（放同批次 deliverables 目录）: 版本基线 + git HEAD(已 push) + 交付件路径/大小 + 取证归档路径
   🔴 **`sha256sums.txt` 最后生成**: 写完 `MANIFEST.md`/关机清单并完成所有 `cp` 后再算；若边写文档边生成，必须串行重跑一次 `sha256sum -c --quiet`，否则清单记的是旧正文哈希。
   + 本机监听端口与常驻进程 + GPU/内存/磁盘 + **待办与跨机依赖**（如另一台机上未解决的冲突）。
  这份东西的价值是「开机后不用重新考古」；只口头报一遍，第二天就只剩记忆。
11. **拔了 USB/产线网卡导致的「No route to host」是预期，不是故障**: 关机前用户常先拔卡，远端
   （intel/Orin）当场不可达 —— 报告里写成「网卡已拔，对端从本机不可达，符合预期」，别去查路由或重启服务；
   同时说明**对端自己是独立主机，不因本机关机而停**（哪些服务在它上面跑要点名）。

### ⑤ 「同步 550 ABC」= 两端逐字节对齐，方向靠 sha + diff 判

“同步”不是无脑把仓库推到机器上：**两边的副本可能各自更新**，推错方向就把对方的新功能盖掉。
实测一对反向的：仓库的 `tools/edge/edge_service.py` 比 intel 旧（intel 有 `/models` 的 `sha16/bin_mb/mtime`）⇒ 该**拉回仓库**；
而仓库的 `tools/zmax_profile.py` 比 intel 新（`hardware_ok` + 550C 判据）⇒ 该**推到 intel**。

固定流程（每个共享文件都跑）:
1. 两侧 `sha256sum` 前 16 位对齐 → 相等就结束，不要动。
2. 不等就**抓回远端那一份，双向 diff**（`diff <(git show HEAD:path) /tmp/remote_copy`），
   看清哪边是哪边的超集再决定 `cp` 方向 —— 别凭“仓库一定是最新”直接覆盖。
3. 同步后回读两侧 sha 作证据，再跑档位门：本机 `tools/verify_product_dev_profiles.py`；
   intel 侧 `zmax_profile.product()/hardware()/host_hardware()/hardware_ok()` 应得 `550C / intel / intel / True`。
4. 产品真源三份都要在：`config/platform/zmax_product.json`（软链真源）、`defaults/config/platform/...`、
   `/home/intel/zmax/config/platform/...`；只改一处就会出现“界面报 550C、机器按旧档跑”。

隧道不稳时不要下结论“机器挂了”: `sshpass ... -J <jump> ssh -o ConnectTimeout=25` 报
`Connection timed out during banner exchange` 就加重试（2~3 次、间隔 3 s）—— 实测第二次同一条命令就通了。

### ⑥ 同步飞书 (成果外发) · 发之前先看有没有发过

```bash
cd ~/zmax && ./gui-venv311/bin/python tools/feishu_send.py --text "【标题】日期 …"
./gui-venv311/bin/python tools/feishu_check_messages.py --n 3      # 回读
```
- 通道自带换 token (不走 gateway 缓存), 凭据读 `~/.hermes/.env` 的 `FEISHU_APP_ID/SECRET`; 默认会话 = `DEFAULT_CHAT` (dataworld/静界 报告群)。
  仓里只有**这一个** `oc_` id ⇒ 要发别处必须用户给 `oc_`, 不要猜。
- 🔴 **200 + message_id 不是送达证据**: 必须 `feishu_check_messages.py --n 3` 回读到正文开头 + `deleted: false` + 时间,
  报告里报 message_id 与回读时间两件。
- 🔴 **同一份成果只发一次**: 用户再说一句「同步飞书」时, **先回读** —— 看到同标题已在 X 时间送达, 就回答已在,
  不要盲发第二遍(群里会出现两条一样的, 他天天在看)。只有他明确说"重发"才再发, 并在回复里点名"现在两条了, 要不要撤回早的"。
- 消息结构固定四段: **已保存(commit sha + 产物/证据路径) → 本轮成果(实测数字, 一条一个数) → 就绪判定 → 提醒**, 末尾加一句边界
  (如「全程零真机指令」)。不写排查过程, 不复述对话。
- 🔴 **两台机器两个飞书应用**: 发送器读各自的 `~/.hermes/.env`，550A 与 550C 用的是**不同 app_id**
  ⇒ 同一份成果从两边各发一次，群里会出现两条来自不同应用的同一份文件（发送者名字不一样）。
  固定在一台机器上发（产线报告统一走 550C），并在回复里写清 sender app_id 或名字；
  要换机器发必须先把文件 `scp` 过去再调对端的 `tools/feishu_send_file.py`（它收位置参数，没有 `--file`）。
- 发之前先自查每个数字的出处: 报告里的 commit sha/文件体积/目录是否存在, 用 `git log --oneline -3`、`ls -l` 校一遍再发 ——
  并行 session 会把 HEAD 往前推, 拿记忆里的号写进群就是假汇报。

### ⑦ 换端前的升级交接：给对端留自助升级入口

「保存数据 + 准备关机，另一台要升到 X.Y.Z」的输出不是一句话，而是**发布在对端机器自己 8888 静态服务上的升级页**：
`tools/make_update_bundle.py` → `deploy/update/v<ver>/`（index.html + manifest.json + SHA256SUMS +
skills.zip + data_core.zip + sync_windows.ps1 + README），rsync 进对端 nginx root 的 `update/`，
根级再放一份 `update.json` 别名。完整配方（产物字段、发布命令、四道验收、逐字节比对、ps1 结构）见
`references/upgrade-handoff-page.md`。四条必守：

1. **每个数字现算**：版本/提交/服务数/sha256 全来自命令；统计口径要像人话（py 只数代码目录，数据报 GB）。
2. **静态站 SPA 回退会假成功**：`try_files $uri $uri/ /index.html` 下，缺失的 `/update` 返回 200 + 首页 ⇒
   必须建真实目录，验收看 `/update/manifest.json` 与 zip 的 `content-length`，不看“页面能打开”。
3. **代码靠 tag 送达**：工作区脏（几百个 `M`）时不能 rebase，`git tag -f v<ver> HEAD && git push -f origin refs/tags/v<ver>`，
   对端 `git fetch --tags && git checkout v<ver>`；汇报里写清 main 没推。
4. **“已同步”=逐文件 sha 相等**（`git show v<ver>:<path>` vs `curl` 线上），不是页面可访问；
   生成器跑完就入库打 tag，之后别再重跑（manifest 的 commit 字段会漂）。

### ⑦.1 space 服务端自己发升级页（本机 8888 + 550C nginx 同一套）

`tools/space_server.py` 现在同时是升级站：`/update/`(页+包)、`/agent/catalog.json`(服务+space+包+校验，机器读)、
`/agent/services.json`。550C 侧不在 console 目录放静态副本，而是 nginx 三条 location 全反代 8817
（`/space/`、`/update/`、`/agent/`，必须带 `proxy_set_header Host \$http_host`，否则页里 `__BASE__` 填成 127.0.0.1）。
落地脚本 `deploy/publish_update_550c.sh`（幂等：rsync→md5 回读→改 unit ExecStart→nginx -t→reload→逐个 8817/8888 回读）。
生成器三条硬规矩（都是实际踩过的）：
- **SHA256SUMS 必须在 `manifest.json` 落盘之后再算**。旧顺序先算清单后写 manifest ⇒ 清单里永远是上一版 manifest 的哈希，
  交付时 `sha256sum -c SHA256SUMS` 直接 `manifest.json: FAILED`。
- **别在 git worktree 里重建 zip**：`.hermes/skills`、`.hermes/memories` 被 gitignore，worktree 里没有 ⇒ skills.zip 从 12.7 MB 掉到 10.9 MB，
  而页面上“2983 个文件”照样显示（数字是现算的，少了它不报警）。用 `--zip-from <主树 deploy/update/vX>` 复用主树已生成的包，
  只重出元数据。
- **manifest 的 commit 不能取本地未推送的 sha**：页面对端拿 `commit_short` 去 GitHub 找不到人。在别处出页时用
  `ZMAX_COMMIT_SHA=<线上 sha> ZMAX_COMMIT_SUBJECT="…"` 覆盖。
- 服务目录的 `listening_here` 是现算的（`/proc/net/tcp` 状态 0A），注册表 `host` 字段只是登记值；页面上要写明
  “端口是否在听以 catalog 的 listening_here 为准”，否则 Windows 侧会把 192.168.23.100 的登记当成实况。
- 🔴 `pkill -f "space_server.py --port 8823"` 会连**自己所在的那条命令**一起杀（pattern 命中 shell 自己的命令行，退出码 -15）。
  重启换端口验证时用 `ss -ltnp` 取 pid 再 `kill <pid>`，或在别的命令里按端口精确匹配。
- **550C 有两个地址，发布脚本默认走 WiFi 那个**: `deploy/publish_update_550c.sh` 的 `DST` 缺省是
  `intel@10.163.149.123`（WiFi 段），不是 `192.168.23.70`（产线段）。先跑默认的；产线网卡在位时才
  `ZMAX_550C=intel@192.168.23.70 bash deploy/publish_update_550c.sh`。脚本自己做连通性探测，连不上就打印
  「本机已就绪, 链路通了再跑这条」并 `exit 2` —— 这个退出码是**交付未完成**，不许当成已发布。
- 🔴 **首次对一台机器发布, `deploy/update/` 可能压根不存在**: rsync 报 `mkdir "…/deploy/update/v<ver>" failed: No such file or directory`。修法: `ssh <dst> 'mkdir -p <root>/deploy/update/v<ver>'` → `rsync -a deploy/update/v<ver>/ <dst>:<root>/deploy/update/v<ver>/` → **重跑整条脚本**拿干净的 `RESULT … 已更新` 收尾。脚本前半段打「代码 31 个 md5 一致」只证明代码过去了, 包和 `/update/` 页是另一条 rsync, 别当成发布成功。
- 🔴 **新页/新数据在 550C 上「页面 200、json 500」**: 脚本只同步代码, `zmax_data/ss_live/*.json` 不在清单里。发布后逐条 `curl` 页面**和它 fetch 的每个 json**(含按层拆的那些 `*_L<n>.json`), 缺的单独 `rsync` 到 `<root>/zmax_data/ss_live/`。
- 🔴 **本机 WiFi 段常出不去 GitHub**: `git push` 回 `GnuTLS recv error (-110)` 或 `Couldn't connect to github.com port 443 after 134s`。别反复重推耗时间: 本地 `git tag -f` 保住指向, 报告里点名「tag 只在本地, 网络通了补 `git push -f origin refs/tags/v<ver>`」, 同时给不依赖 GitHub 的对端路径 (`http://<550C>:8888/update/` + `sync_windows.ps1`), 别让用户的关机计划卡在这条链路上。
- **发布前先量本机有没有到对端的路由**: `ip -4 addr` 只看到 `lo`/`docker0`/一条 WiFi 时就是物理不通
  （产线 23 段要 USB 网卡 + 静态 .100），不要去查 nginx/防火墙；报告里写「包已就绪 + 一条命令待链路」
  并给出 Windows 侧不依赖对端的替代路径（`git fetch --tags && git checkout v<ver>`）。
- 🔴 **「通知 550C 推代码」而链路不通时的唯一落点**: 本机只剩 WiFi 段时, 550C 的两个地址都不可达
  (产线 `192.168.23.70` 要 USB 网卡; WiFi `10.163.149.123` 与 `10.163.146.76/23` 不是同一 /23, 无 L2 路由),
  连它的版本中转 `http://10.163.149.123:8081/zmax_sync` 也超时 ⇒ **不要反复试 ssh/curl, 更不许说"已通知"**;
  直接飞书发一条**对端能自助执行**的指令: 标题写版本 + commit sha + tag, 正文给
  `cd <对端仓库> && git fetch --tags --prune && git checkout v<ver>`, 再补「本地若有未推提交: `git push origin HEAD:main`」,
  末尾写明「对端不可达: 哪个地址、什么原因」。发完仍按 §⑥ 用 `feishu_check_messages.py --n 3` 回读,
  回复里说清"通知已发、对端尚未执行"——200 + message_id 只证明送达, 不证明它推了。

## 显示面：用户看到的号可能不在仓库里（「开启后还是旧版」）

`bump_version.py` 只覆盖**仓库内**的位置。用户说「开启 zmax 还是旧号」时，先别重跑 bump、也别解释，
按显示面逐层查（详表与重建配方：`references/version-display-surfaces.md`）：

1. **源**：`update_checker.CURRENT_VERSION` / `VERSION.md` 首条。
2. **派生页面/清单**：`tools/gen_arch_map.py` 这类生成器里写死的 `"version": "5.50.x"`；改它读真源后
   **重新生成**，再核 `arch_map.stats` 与 `engineering_db.py check` 的节点/连线数同源。
3. **发布物**：8888 服务站首页那行版本是 JS 实时 `GET /agent/VERSION` —— 要修的是**agent 包本身**
   （重打 tar+sha256+发布），只改 VERSION 文本或只改 html 都是假修。
4. **冻结 exe**：Windows 在役控制台把号编译进二进制，源码已是新号它也显示旧号；只能在那台机器上
   走「版本同步」/重打包，汇报时如实写，不把「源码新」说成「它新」。
5. **进程/窗口还活着的那份旧代码**：改完号用户说「打开还是旧号」，先看那个界面所属 pid 的启动时间：
   `ps -o lstart= -p <pid>` 早于本次同步/改号时间 ⇒ 它加载的是旧代码，改多少文件都不会变。
   定位窗口归属 `xdotool search --onlyvisible --pid <pid>`，重起后**截图回读**窗口里的版本串（源码 grep 不算证据）。
6. **写死在盘上的「部署戳」文件**：`VERSION.txt` 这类由 `deploy_to_dzmax.sh` 写一次就再不更新的戳，
   会被 dashboard/大屏类服务当成本机版本读（实测大屏 `local_version` 一直报旧号，而代码/接口全是新号）。
   修法是**改读取逻辑**：那个函数优先读 `update_checker.CURRENT_VERSION`、退而读戳；只重写戳不改逻辑，下版照样陈旧。
7. **systemd unit 跑的不是那棵树**：文件已是新号、进程却自报旧号时，先看 unit 的
   `WorkingDirectory` / `ExecStart` / `Environment=PYTHONPATH` 指向哪份代码 —— 旧副本目录(如 `…/zmax_sync/`)
   里也能 active，看着完全正常。修法: 三处路径改到规范树 → `daemon-reload` → `restart` →
   回读该服务自己的 `/health` 里的 version。判据不是 `systemctl is-active`，是它吐出来的版本串。

**怎么知道页面到底读什么**：看它自己发出的请求，比 grep html 可靠 ——
`sudo tail -40 /var/log/nginx/<站点>.log` 里会出现 `GET /agent/VERSION?t=...`、`GET /agent/manifest.json`
这类运行时取数；html 里的号可能只是初始占位（实测 5 处匹配全是占位，真正显示的值来自接口）。

**发布物里的“包大小/构建时间”也常是写死的**，本轮之后一律动态化：大小用 `fetch(tar.gz,{method:'HEAD'})`
的 `content-length`，时间读 `manifest.built`，否则改完包又留一个旧数字在页脚。
重建/发布一步到位：`scripts/rebuild_agent_pack.sh`（版本号自动取 `update_checker`，含删旧包、
首页换号、`/agent/VERSION` + 下载 + sha256 + 包内 config 四道验收）。

## 改完号的判据：只认「五处一致」，不认 integrity_check 全绿
`tools/ci/integrity_check.py` 里那条 **"stack addWidget 顺序不一致"** 是长期假红：
页面改成懒加载后，AST 在 `__init__` 里取不到 `self.stack.addWidget(<PageClass>)`
（实参是 `_ph` 占位 widget），实测 **v5.50.752 / HEAD 都是"实际前11个 []"，命中 0**。
⇒ 发版前不要因为它整份脚本 ❌ 就以为版本号没改对；版本可用性看这六个数全部等于新号：
`studio.py`(QLabel/状态栏/关于框/changelog 共 4 处) · `update_checker.CURRENT_VERSION` · `version_sync.zmax_ver` ·
`docs_sync` 两键 · `integrity_check.EXPECTED_VERSION` · `VERSION.md` 新增行。
要真修就改检查器（按 `self.modules` 字典 + `_lazy()` 闭包里的 `addWidget(_ph)` 重建顺序），别去"修"源码。

**判据红了先证明"是不是本轮引入的"，再决定要不要动手**：把改前的文件从 HEAD 导出来，跑**同一个判据函数**对比：
```bash
git show HEAD:tools/gui/studio.py > /tmp/head_studio.py
./gui-venv311/bin/python -c "import ast,sys;sys.path.insert(0,'tools/ci');import integrity_check as ic;\
print(len(ic.get_addwidget_order(ast.parse(open('/tmp/head_studio.py',encoding='utf-8').read()))))"
```
两边命中数相同 ⇒ 历史遗留，汇报时点名"这条在我改之前就红，与本轮无关"，不要为它去改源码（改源码=把判据的锅甩给产品代码）。
这条通用：任何"改完判据变红"的怀疑都先做新旧文件同判据对照，别凭印象认领。

**改号本身的自检口径**：`bump_version.py` 每个位置都要打出 `旧命中≥1 → 新命中≥1`；任何一处是 `0 → N`
说明基线/正则没对上（它写的那个文件里根本没有旧号），要点名而不是跳过。残留在历史 changelog / VERSION.md 旧行的旧号属正常。

## Pitfalls

| 坑 | 症状 | 修法 |
|---|---|---|
| 只 push HEAD | 本地有 tag, 远端没有 ⇒ CI/发布看着"没触发" | 单独 `git push origin vX.Y.Z` + `ls-remote` 回读 |
| 想用 commit 保存数据 | `zmax_data` 被 .gitignore, add 不进或直接 fatal | 走归档目录 + sha256; 真要入库的是文档/说明, 放 `docs/6-开阳-工程落地/` |
| 归档漏掉参数真源 | 归档里没有 `layer_forces.json`/`force_field.json` 之类 | `config/` 是软链且不在 git, 逐份 `cp config/calib/<本轮改过的>.json` 进 `data/`, MANIFEST 里点名 |
| 归档脚本照抄上一版没改路径/版本 | 产物堆到旧版本目录, MANIFEST 写错号 | 复制后只改 `DST` 前缀 + MANIFEST 主题, 跑完用 `search_files(target='files')` 核对目录名 |
| 归档脚本的扩展名白名单太窄 | 本轮改了 CI/部署配置（`.github/workflows/*.yml`、`*.toml`、页面 `.js/.css`）却全部不在归档里，而 MANIFEST 与 sha256 都全绿 ⇒ 看着齐全、实际少交付物 | 白名单按本轮 `git diff --name-only <基线>..HEAD` 实际出现的类型写；跑完单独数一下某类（如 yml）在 `code/` 里的个数，不只看总文件数 |
| changelog 写成过程叙述 | 下一版读的人不知道改了什么、根因在哪 | 一行: "做了什么 + 为什么(根因)", 不写排查过程 |
| 版本号自选 | 与用户口径冲突 | 只按用户给的数字; 没给就只改内容 |
| 同步多端时默认“仓库最新” | 把远端较新的修复盖掉（反向同理） | 先两侧 sha256，不等就抓回远端 diff 看超集，只拷较新那个方向 |
| 归档清单把自己也算进去 | `sha256sum -c` 必 FAIL(清单写入时自己已被截断) | `find . -type f ! -name MANIFEST.sha256 -exec sha256sum {} \; > MANIFEST.sha256`, 再 `-c --quiet` 复核 |
| 归档清单靠手写 | 改了文件忘了加进 CODE 表，归档里少东西 | 用 `git diff --name-only v<上一版>..HEAD` 生成 CODE 列表，再人工剔除一次性的 `*_tmp.py` |
| 信记忆里的"当前版本" | `bump_version.py` 打印的旧号与预期不符，或跳号改错 | 先 `head VERSION.md` + grep studio.py 定基线；只落用户给的目标号 |
| 前台长 `sleep` 等 CI | `exit 124`，误判 CI 挂 | 轮询写成脚本用 `background=true, notify=true` |
| `scp` 多文件只到一部分 | 归档里少一个关键 json 而 sha256 仍「全 OK」 | staging 后 `ls` 逐名核对，再让脚本拷 |
| 一次 `git add` 写多个路径 | `fatal: pathspec '<x>' did not match any files` ⇒ **整条命令失败, 一个文件都没暂存**, 而你以为已提交 | 一次 add 多个路径前先 `ls`/`git check-ignore --no-index` 确认都在(本轮新建的脚本常在 `/tmp` 没落库, 先 `cp` 进 `tools/`); add 完 `git status --porcelain` 回读确认真进了暂存区再 commit |
| 已跟踪但被 `.gitignore` 覆盖的文件（如 `.github/workflows/*.yml`） | `git add` 打印 `The following paths are ignored` 并返回 **1** —— 文件其实已暂存成功，但用它 `&&` 串 `git commit -F <msg>` 时 commit 根本不执行；若 msg 文件也是同一条 `&&` 链里写的，还会追加一个 `could not read log file` 的二次假错 | 这类路径用 `git add -f`；**提交与写 msg 文件分开执行**，commit 前用 `git status --porcelain` 确认在暂存区、commit 后用 `git log --oneline -1` 回读 |
| tag 后又有改动 | 用户问“我下的包里包含这个吗” | 不补 tag/不自升号，另起 commit；汇报里**先分清类型**：服务端热读/数据类→包里没有也不影响使用；GUI 代码类(studio.py/tools/gui/**)→包里真没这功能，明说“不含 X，要进包发下一版” |
| 收工时 `git add data/.../canvas/*.json` | `The following paths are ignored` ⇒ **整条 add 全失败**，一个文件都没暂存（该文件其实是已跟踪的，只是 `data` 是软链到被 ignore 的目录） | 已跟踪的画布用 `git add -f data/...`，并回读 `git status --porcelain` 确认进暂存区 |
| push 被拒 `fetch first`（并行 session 已推了同一批活） | rebase 逐条撞冲突，而冲突处其实是**同一份活的重复提交**（远端换了 sha） | **先看工作区干不干净**：`git status --porcelain` 为空才允许 `git branch local-backup-<date> HEAD` → `git reset --hard origin/main` → `git cherry-pick <自己那条commit>` → push。**工作区有几十~几百个未提交 `M`/`??`（并行 session 与画布回写）时绝对不能 `reset --hard`——它连未提交改动一起清掉**，改走 tag 送达：`git tag -f v<ver> HEAD && git push -f origin refs/tags/v<ver>`，main 不推，汇报里明说「代码只靠 tag，别 `git pull main`」 |
| 打了 tag 之后历史又被改写（rebase / `pull --rebase` / `reset --hard` / cherry-pick） | 旧 tag 指向已不存在的 sha: 本地 `git rev-parse vX.Y.Z^{commit}` ≠ HEAD, 远端 tag 与 main 不一致; CI 用 tag 建包会建到旧代码 | 改写后必做三件: `git tag -f vX.Y.Z` → 校验 `git rev-parse --short HEAD` == `git rev-parse --short vX.Y.Z^{commit}` → `git push -f origin vX.Y.Z` 再 `ls-remote` 回读; 汇报里明说“tag 被移动过(版本号不变、只换指向)”。合并回来的版本提交若带旧基线上下文会必冲突 ⇒ 只 rebase 自己的功能提交, 版本号在新 HEAD 上重跑 `bump_version.py` |
| `reset --hard` 后自建的脚本消失 | 归档/探针脚本若只存在于被丢弃的那个版本提交里, `bash tools/archive_release_*.sh` 报 No such file | reset 前一定先 `git branch -f local-backup-<date> HEAD`; 缺件用 `git show local-backup-<date>:<path> > <path>` 取回, 不要重写一遍 |
| 重跑归档脚本覆盖手写 evidence | 脚本生成的简版把详细实测版打回去, 且 sha256sums 还是旧的 | 顺序固定: **最后一次**跑归档 → 再补写 evidence → 在归档目录 `find … | sha256sum > sha256sums.txt` 重算 → `-c --quiet` 复核 |
| 归档脚本的 evidence 统计段（内嵌 python）| ① `json.load(open(f).read().split('\n')[-1])` 报 `'str' object has no attribute 'read'`；② 外层 `<<'PY'` 里又写了一行 `PY` ⇒ heredoc 提前截断，报 `unterminated triple-quoted string` / `unexpected EOF`；③ 输出被 `2>/dev/null` 吞掉 ⇒ **evidence 里只印出一对空 ``` 反而看着像“本轮没数据”** | 逐行解析用 `json.loads(line)`；heredoc 分隔符用与内层不同的名字（如 `PYEV`）；**先单跑内嵌段看 stderr 再重跑全脚本**，不要连续盲跑；完成后 `sed -n` 回读 evidence 那几行确认有数字 |
| 用同一份日志做“本轮证据”| 后一轮任务用 `open(log,"w")` 覆盖上一轮 ⇒ 下一轮一旦被拒，上一轮的成功数据就永远没了（实测 3 点成功轮被下一次 10 点拒绝轮冲掉）| 任务日志**一律追加**（每轮先写一行 `=== round <时间> n=… ===`）；evidence 要支持列出**多轮**（逐行扫所有 `"steps"` 行），而不是只取最后一行 |
| `git add -A` 把交付目录里的 `.~lock.<文件名>#` 一起提交 | LibreOffice/WPS 开着交付件就会生成锁文件，`git status` 里反复出现 `D`/`??` 两条锁文件；提交后别人拉下来看到一个瞬时锁 | 提交前 `rm -f <交付目录>/.~lock.*#`，`.gitignore` 加 `.~lock.*#`，锁文件单独一个 commit 清掉；日常提交只 `git add <自己改的文件>`，不用 `-A` |
| CI 打包红（打包闸/资产核验/冻结核验） | 两个 job 可能都红但根因不同；闸还会因 symlink、cp1252 编码、判据查已删路径、新增子包没进 `--add-data` 而**假失败**，看着像打包坏了 | 先按「失败步 → annotations → run 级 zip 日志」定位，再对四类根因：`references/ci-packaging-gate.md` |
| 打包闸 Windows job 报 UnicodeEncodeError / cp1252 | 本地 Linux utf-8 跑全绿，Windows 控制台 cp1252 打印 `·`/全角括号/中文直接 Traceback，被当成闸失败（实测 check_console_popup.py 如此）| 闸脚本打印前 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`；判据看 job 日志的编码错误堆栈，不靠本地重跑 |
| 已推的 tag 构建失败后要重出包 | tag 指向未修复的 commit，`workflow_dispatch` 用同 tag 只会重建同一份坏代码 | 修复 commit 落 main 后 `git tag -f vX.Y.Z` → `git push -f origin vX.Y.Z` 触发重建；汇报里明说 tag 被移动（版本号不变，只换指向） |
| 要让另一台机器升到新版，只在自己机器上 commit+tag | 对端拉 main 拿不到（main 常被并行 session 分叉，push 被拒不值得 rebase），升级链路断 | 在对端自己的 8888 静态服务上发布升级页（§⑦ + `references/upgrade-handoff-page.md`）；代码用 `git tag -f v<ver> HEAD && git push -f origin refs/tags/v<ver>` 送达 |
| 对端 8888 是 SPA 回退（`try_files $uri $uri/ /index.html`） | 访问 `/update` 返回 200 + console 首页，看着“发布成功了”，其实那个页面根本不存在 | 建真实目录 `update/index.html`，再验 `/update/manifest.json` 字段与 zip 的 `content-length` == `manifest.payloads[].bytes` |
| 升级包放进 git | 十几 MB 的 zip 把仓库撑大、clone 变慢（且与大文件不进库红线冲突） | `.gitignore` 排 zip，但**保留** `SHA256SUMS`/`manifest.json`/`index.html`/`sync_windows.ps1`；注意 `SHA256SUMS` 也被 ignore 命中，`git add` 要带 `-f`，否则整条 add 失败 |
| `sha256sum -c SHA256SUMS` 报 manifest.json FAILED | 生成器先算清单后写 manifest，清单里是上一版哈希 | 生成器顺序改成 manifest 落盘→算清单→写 SHA256SUMS，改完重出并 `-c` 复核 |
| worktree 里出的 skills.zip 小了 2 MB | `.hermes/skills`/`.hermes/memories` 不在 worktree（gitignore） | 用 `--zip-from` 复用主树的包，只重出元数据 |
| 页面 commit 在 GitHub 上找不到 | manifest 取的是本地未推送的 sha | 出页时 `ZMAX_COMMIT_SHA=<线上 sha>` 覆盖 |
| raw.githubusercontent 读到旧 manifest | CDN 缓存（几分钟）；`?cb=<ts>` 也不一定绕过 | 用 GitHub API `/contents/<path>?ref=main` 的 `sha` 与本地 `git hash-object` 比对才算证据 |

## 相关
- 仓库口径/入库边界/密钥红线: `zmax-engineering-repo`(user-owned)。
- 长跑服务改完的生效纪律: `live-service-change-discipline`。

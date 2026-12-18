---
name: diverged-repo-push-discipline
description: "Use when git push 被拒/仓库被多台机或多个会话同时推, 或一棵工作树里混着两个任务的改动要分别提交。"
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [git, divergence, multi-writer, commit-scope, push]
    related_skills: [zmax-engineering-repo, github-repo-management, github-pr-workflow]
trigger: "Use when `git push` is rejected non-fast-forward, when the same repo is being pushed from several hosts or agent sessions, or when one working tree holds two unrelated tasks and each must land as its own commit."
---

# 多写者仓库的推送与提交纪律

## When to Use
- `git push` 被拒 (`non-fast-forward`), 或想确认当前能不能安全 rebase。
- 同一个仓被多台机 / 多个 agent 会话并行推 (常驻分歧: 本地未推 N 条 + 远端领先 M 条)。
- 一棵工作树里混着两个任务的改动, 要按任务分别提交 (另一个任务还在飞, 不能一起入库)。
- rebase 冲突后刚 `--abort`, 要确认提交与工作区都没丢。

同一仓库被多台机 / 多个会话并行推时, 常态是"本地未推 N 条 + 远端领先 M 条"。目标不是把它推上去,
而是**只把自己的任务干净落地**, 不把别人的半成品卷进来。

## 步骤

1. **先量分歧, 再动手**:
   ```bash
   git fetch origin
   git rev-list --left-right --count HEAD...origin/main   # 左=你未推, 右=远端领先
   git diff --name-only HEAD...origin/main                # 远端改了什么
   git log --oneline --name-only origin/main..HEAD         # 你自己未推的提交改了哪些文件
   ```
   要对**两个集合**求交集, 不是只看工作树:
   - 远端文件集 ∧ `git status --porcelain`(未提交) —— 有交集先手工处理那个文件。
   - 远端文件集 ∧ **你未推提交的文件集** —— 有交集 = rebase 时你的提交会重放到别人改过的同一文件上, **必冲突**。
   ⚠️ 只查第一个交集会误判"安全": 实测工作树里没有任何别人碰过的文件(patch-id 也对得上),
   但本地未推提交里有与远端同一域的文件, `pull --rebase` 照样在那边冲突 ⇒ 两个集合都空才叫安全。
   🔴 求交集别用 `comm -12 <(git diff --name-only …) <(git show --name-only …)` 直接比: 含中文的路径默认被
   `core.quotePath` 转义成 `\344\270\255`，两侧引号/转义不一致时 `comm` 会报“无交集”——假安全结论。
   用 `git -c core.quotePath=false diff --name-only`（或加 `-z` 用 NUL 分隔）再比。
2. 🔴 **工作树里有另一个任务的未提交改动时, 不做 `pull --rebase`** —— 带 `-c rebase.autoStash=true` 也一样:
   它会把**本地所有未推提交**一条条重放到远端头上, 一旦在无关文件上冲突, 两个任务就被卷成一团,
   而冲突文件根本不是你的。
3. **只提交本任务的文件**: `git add <域目录>/ <该节点文件>` 而不是 `git add -A`; 工作树里别的任务的改动留原处。
   提交信息用 `git commit -F <msgfile>` (中文 + 引号走 shell 内联必踩 `No such file or directory`)。
   🔴 **`git add <file> && git commit` 会把索引里别人**已暂存**的东西一起带走** (add 是追加进索引, 不是重置索引)。
   提交前必须 `git diff --cached --name-only | wc -l` —— 不是 0 就先看清楚是谁的、要不要 `git restore --staged <别人的>`;
   提交后必须 `git show --name-only --format="" HEAD | wc -l` 和 `git show --name-only --format="" HEAD` 核对文件清单,
   **不是自己就报"已推送"** —— 实测一次带上了并行会话 76 个暂存文件, 只能事后逐文件核验 + 告知用户决定是否回滚
   (已进远端 + 工作树是别人的 → 不许 force-push 回滚)。
4. **提交后回读**: `git show --stat HEAD` + `git status --short` —— 确认文件数/清单正好是本任务那几个,
   未提交的那批仍在。
4.5 **常驻服务在写受版本控制的文件时, rebase 会被 "unstaged changes" 挡住**: 画布/运行态 JSON 这类文件每拍被
   服务回写(例 `state_space_obs.json`), `git rebase` 直接报 `cannot rebase: You have unstaged changes`。
   做法 `git stash push -q -m '<原因>' -- <那个文件>` → rebase → `git stash pop -q`;
   **不要** `git checkout -- <文件>`(把服务正在写的状态冲掉), 也不要把这种改动当本任务成果提交进去。
5. **两个交集都空 ⇒ 用 worktree + cherry-pick 只把自己的那条落到远端** (首选动作, 不是只报"未推"):
   ```bash
   git worktree add -q /tmp/push-<task> origin/main -b tmp-<task>
   cd /tmp/push-<task> && git cherry-pick <你的提交>
   python -m py_compile <改过的文件>              # 判据要在新基线上重跑一遍
   git push origin HEAD:main                        # 远端 ae65c995..5c844ad7 HEAD -> main
   ```
   收尾 (别留 worktree, 别留 ahead/behind):
   ```bash
   cd <repo> && git worktree remove /tmp/push-<task> --force && git branch -D tmp-<task>
   git fetch -q origin && git reset --hard -q origin/main
   ```
   🔴 **工作树里还有别的任务/别的会话的未提交改动时, 收尾用 `git reset --soft -q origin/main`, 不用 `--hard`**:
   `--hard` 会把你没提交的所有东西(别的任务的代码、别人的半成品)一并冲掉。`--soft` 只把 HEAD 挪到远端,
   工作树一字不动 —— 已入远端的那几个文件因为内容相同而不再显示为修改, 其余未提交改动原封不动。
   对齐判据(逐文件, 不看 `git status`): `git hash-object <f>` 与 `git rev-parse origin/main:<f>` 相等。
   🔴 **远端在你改之前与本地内容逐字节相同时, 连 cherry-pick 都不用**: 先 `git diff origin/main -- <你的文件>`
   确认差异只有本轮新增, 然后直接把改好的文件 `cp` 进 worktree、在那边 commit + push —— 没有重放的冲突面。
   这比 `cherry-pick <提交>` 更稳, 尤其本地那条提交里还拌着别的文件时。
   🔴 **本地那条提交与远端是同一内容、只是 sha 不同 (另一台机/另一个会话已从 host API 或 rsync 后重推)**: 别 cherry-pick
   (会被当成已应用/空提交或冲突), 用**补丁搬运**:
   ```bash
   git format-patch -1 <你的提交> --stdout > /tmp/t.patch
   git worktree add -q --detach /tmp/push-t origin/main
   cd /tmp/push-t && git apply --3way /tmp/t.patch      # 打不上再逐文件 cp
   git add <只你自己那几个文件> && git -c core.autocrlf=false commit -F /tmp/msg.txt
   git push origin HEAD:main
   ```
   收尾回主树 `git fetch -q origin && git reset -q --mixed origin/main` (mixed/soft, **不是 --hard**),
   再 `git diff --stat HEAD -- <你的文件>` 必须为空 —— 内容已在上游, 工作树里别人的未提交改动一点没动。
   🔴 **worktree 里 cherry-pick 输出 `keep redundant, empty commits` 且 `git log -1` 还停在你基提交 = 什么都没落地**:
   此时紧接着的 `git push` 是 no-op (exit 0), 很容易当成“已推”。判据必须看 `git log -1` 的 sha, 不是 push 退出码。
   绕法: **临时浅克隆远端 + `git am` 打补丁** (完全避开那棵病态工作树/索引):
   ```bash
   git format-patch -1 <你的提交> --stdout > /tmp/t.patch
   git clone -q --depth 1 --branch main <remote-url> /tmp/zc && cd /tmp/zc
   git config user.name <n> && git config user.email <e>   # 浅克隆没有本地 identity, 不配就 am 报 Committer identity unknown
   git am -q /tmp/t.patch && git push -q origin main
   cd <repo> && git fetch -q origin && git reset -q --mixed origin/main && rm -rf /tmp/zc
   ```
   浅克隆 push 是支持的; 回主树后比对 `git diff --stat origin/main -- <你的文件>` 必须为空。
   🔴 **rebase 报 “cannot rebase: You have unstaged changes” 而 `git stash -q -u` 之后仍报同一句 ⇒ 是 CRLF 归一化在
temp 里反复把文件重新改脏** (`core.autocrlf` / 行尾 warning 一大片), stash 永远不会给你一棵干净的树。
   这种仓**不要绕 rebase/stash**, 直接上 worktree; worktree 刚检出时本身也会显示几处 “M” (行尾差异),
   所以只能 `git add` 你自己那几个文件, 绝不当成自己的改动提交进去。
   若确认差异只是换行 (`git diff --stat` 增删行数相等、`git diff` 每处只有 CRLF/LF) 且远端未改这些文件，可临时
   `git update-index --assume-unchanged <噪声文件...>` 让就地 `git rebase origin/main` 通过，push 后立刻 `--no-assume-unchanged` 恢复；
   **判 EOL-only 的硬判据是 `git diff --ignore-all-space --stat` 空 + 逐文件 `--numstat` 插入数==删除数**；确认后直接
   `git checkout -- <那些文件>` 清掉噪声再 rebase，反复 stash 只会被 clean filter 重新改脏。
   `pull --rebase --autostash` 失败可能留下只含 `autostash` 的 `.git/rebase-merge/`，使后续 rebase 报
   “already a rebase-merge directory”：确认其中没有 `head-name`/`onto` 后 `rm -rf .git/rebase-merge .git/rebase-apply` 再重试。
   🔴 推完要**回读远端确认**，不能只看 `git push` 的退出码：弱网下 `fetch` 会超时，本地 ref 停在旧位置，
   `git log origin/main` 看不到刚推的提交，容易误判"没推上去"。直接问托管端：
   ```bash
   curl -s -H "Authorization: Bearer $T" https://api.github.com/repos/<owner>/<repo>/commits/main \
     | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["sha"][:8], d["commit"]["message"][:60])'
   ```
   T 从 `~/.git-credentials` 或 `git config --get remote.origin.url` 取；sha 对上 worktree 里那条提交才算落地。
   🔴 `reset --hard` 前必须 `git diff --name-only HEAD origin/main` **只列出你那条提交的文件** —— 列出别的文件
   就说明本地还有远端没有的内容, 此时不许 reset (会丢失)。
   为什么用 worktree 而不是就地 rebase: ①**不动正在跑的常驻服务**读的那棵工作树 (现场常驻进程/引擎就从这里 import);
   ② cherry-pick 只重放一条, 不会把你其它未推提交一起卷进冲突。
   cherry-pick 冲突 ⇒ 先看冲突标记再决定：
   - `DU <file>`（deleted by us, updated by them）= **远端从来没有这个文件**，它只在你某条未推的 ADD 提交里。
     别手工解：`cherry-pick --abort`，回 worktree 里**先 cherry-pick 那条 ADD 提交，再 cherry-pick 修复提交**
     (两条与远端的文件集都空时依次重放，最后一次 push)。
     判存在性用 `git cat-file -e origin/main:<path>` —— `git log --diff-filter=D origin/main -- <path>` 会把本地提交
     混进来，输出里出现自己的 hash 就是"远端没有它"，不是"远端删了它"。
     - `CONFLICT (modify/delete): deleted in HEAD and modified in <你的提交>` = **远端删了这个文件**（典型：
       `docs/**/skills/hermes-all/**` 这类同步镜像被上游重组）。正确解是**接受删除**：`git rm -qf <那些路径>`
       → `git -c core.editor=true cherry-pick --continue`；别把自己的旧拷贝加回去 —— 镜像是上游生成物，
       加回去等于把已废弃的文件复活，下次同步又炸。
     - 🔴 输出里出现 `hint: run "git cherry-pick --abort"` 就是**冲突且没落地**: 此刻 `git log -1` 仍停在原地基，
       紧接着的 `git push` 要么 non-fast-forward、要么推了个空，而你还以为“已推”。push 前 `git log -1` 对一下
       hash 是不是你那条（不是 `git status` 干净就算数）。
   - 真的是两份内容分歧（两个任务混在一条提交里）⇒ `--abort` + 回 6 如实报，别手工解。
5.1 **只落自己那条、本地还带一条不想上远端的同步提交**: `git rebase --onto origin/main <旧基线> <你的提交>`
   只重放你的提交，把本地同步提交甩在后面；rebase 后 HEAD 是 detached，push `HEAD:main` 后若本地 `main` 还停在旧提交，
   先把被甩掉的提交存成分支 `git branch backup/<name> <sha>`，再 `git checkout main && git reset --hard origin/main`
   （reset 前 `git diff --name-only origin/main <旧HEAD>` 必须只列你的文件）。别把 detached HEAD 当正常分支留在工作区。
6. **落不了就如实报**: 「已本地提交 · 未推 · 分歧 N/M · rebase 在 <别人的文件> 冲突已 abort 复原」
   是合格交付。不要为了推上去 merge 别人的半成品, 也不要用 `--force`。

## rebase 走不通就换 merge (记忆/日志同步类提交分不开时)

- `rebase` 在**每日覆盖写的同步文件**上极易 `CONFLICT (add/add)`（如 `docs/<层>/memory/*.md` 记忆快照、
  自动生成的日志/清单）：这类文件没有真实冲突语义，重放它们不产生价值。
- 处置: `git rebase --abort` → `git merge origin/main` → 冲突文件取本地(较新快照)
  `git checkout --ours <file> && git add <file> && git commit -m 'merge origin/main …'` → `git push`。
- 🔴 不要用 `git rebase --skip` 省事：skip 丢掉的是那条提交里的**全部**文件改动（随记忆一起提交的技能/代码也在内），
  而 merge + `--ours` 只丢掉那一份快照。
- **`CONFLICT (add/add)` 但两侧内容相同 ⇒ 不是冲突**: `git show HEAD:<f> | md5sum` 与
  `git show origin/main:<f> | md5sum` 一致时取任一侧即可（`git checkout --ours -- <f>`），不要逐行看。
  add/add 只表示两边各自新增了同名文件，不代表内容分歧 —— 先比 md5 再决定要不要读 diff。
- **冲突取舍按类别定，不按"本地就是我的"定**: 记忆/日志/自动生成的快照 → 取远端（自动写入方，必然更新）；
  代码 → 看那条修复属于谁。远端那份带着具体修复（子进程静默、超时重试、编码处理这类）就取远端，
  用 `git diff HEAD origin/main -- <f>` 看清改动性质再选，别一律 `--ours`。
- 本地未推提交多、与远端交集小（冲突只占交集的一小部分）时，**就地 `git merge origin/main` 比 worktree+cherry-pick 更省事**：
  merge 保留你全部未推内容，远端改动进来，一次提交收口；cherry-pick 只适合"只落一条提交"。
- 工作树有常驻服务回写的未提交状态文件时: 先 `git stash push -u -m '<原因>'`（`-u` 带上未跟踪文件,
  契约模块/新脚本这类最容易漏），做完再 `git stash pop`。
- 🔴 **`git stash pop` 输出 `The stash entry is kept` 就是没完全成功**, 尤其在你前面 abort 过一次 rebase
  或 pop 途中碰到冲突时: 未跟踪文件回来了、**已跟踪文件的改动可能一条没回来**。
  判据不是"pop 没报错", 而是逐个 grep 关键标记 (`grep -c <新函数名/常量> <文件>`), 缺的用
  `git checkout stash@{0} -- <文件>` 逐个恢复, 全对上才 `git stash drop`。
  实测丢了 4 个文件的修复(场景过滤/端口/训练参数), 靠 `git stash show -p` 看到内容还在才救回。

## 远端 tag 缺后续补丁

- 先打 tag 再补提交（新增契约模块、收尾修复）时，tag 指向的是**补丁之前**的树，CI 从 tag 出包会缺文件。
- 收尾: `git tag -d vX && git tag vX && git push origin :refs/tags/vX && git push origin vX`。
- 只对刚推、尚未被下游拉取的 tag 这么做；**分支永远不 force**，分叉就 merge。

## 合并后验证: 别拿宽松 grep 当版本判据

- 🔴 **版本号核验必须锚定标签行，不能用宽松正则取首匹配**。版本/GUI 主文件里通常堆着整段 changelog 注释，
  旧版本号(`v5.50.7xx`)全在里面；`grep -oE 'v5\.50\.[0-9]+' <f> | head -2` 命中的是历史注释，
  会把刚合好的新版误判成"回退到旧版"。用锚定查询: `grep -n 'Z-MAX v5\.50\.[0-9]*'`、
  `grep -n 'CURRENT_VERSION\|zmax_ver'`，或 `git show <ref>:<f> | grep -n '<常量名>'`。
- **三处版本文件一起对**（GUI 标签/窗口标题、`update_checker`、`version_sync`），只对一处不算。
- **自动合并成功 ≠ 能跑**: 远端新增的顶层 `import <新模块>` git 不会替你检查，
  合完要 `search_files (target='files')` 确认新依赖模块就位 + `python3 -m py_compile` 一遍（`SyntaxWarning` 可以放过，报错不行）。

## 已 abort 的 rebase 怎么复原确认 (缺一步就可能丢工作)

```bash
git rebase --abort          # autostash 会把工作区改动恢复回来
printf 'Applied autostash'  # 出现这句才说明改动回来了
git log --oneline -2        # 自己的 commit 还在最上面
git status --short          # 未提交文件一个不少
```
然后**重跑一次能真跑的判据** (import / 单节点调用 / py_compile), 别只看 `git status` 干净就当没事 ——
rebase 期间文件被 checkout 过, 复原的是索引与工作区内容, 不是"你验过的那个状态"。

**误触 `git rebase --autostash` 之后的救法**: 未提交改动被做成一个 autostash commit (能从 `reflog`/stash 列表看到 sha),
即便后续 `--quit` 留下冲突/未跟踪混乱, 那个 commit 里的树仍然完好:
```bash
git diff --name-only HEAD <autostash-sha>        # 相对现场的差集
python3 - <<'PY'   # 逐文件从快照 commit 还原, 冲突/新增文件跳过
import subprocess
for f in subprocess.run(["git","diff","--name-only","HEAD","<sha>"],capture_output=True,text=True).stdout.split():
    if subprocess.run(["git","checkout","<sha>","--",f]).returncode: print("skip",f)
PY
```
还原后**验证**: 对几份被 `git checkout --` 冲过的文件跑 `git diff <sha> -- <f>` 必须是 0 差异;
保留 stash 作为备份, 别急着 `stash drop`。

## 常见误判

| 现象 | 不是 | 而是 |
|---|---|---|
| `! [rejected] non-fast-forward` | 分支坏了 / 远端有恶意改动 | 远端有别人的新提交, 正常 |
| `pull --rebase` 冲突在你不认识的文件 | 你改错了 | 你的未推提交被重放到了别人的改动上 |
| `git status` 干净 | 可以推了 | 只说明没未提交改动, 分歧还在 |
| `ahead 5, behind 6` 且两边提交**提示文字一样** | 自己丢了两条提交 | 那几条已被别的机器/会话 rebase 过 (内容同、hash 不同) ⇒ **不要重放**。若它们是**同一份内容经 host API 重推**产生的(本地/远端 sha 不同), 直接 `git rebase origin/main` 即可: git 按 patch-id 认已应用, 输出 `skipped previously applied commit` / `dropping … patch contents already upstream`, 只留你真正新增的那条, 比手工 cherry-pick 少一层风险 |
| `git diff --name-only HEAD origin/main` 只剩你改的文件 | 本地落后很多 | 恰是能安全 `reset --hard origin/main` 的证据 |
| 冲突后手工编辑解冲突 | 快 | 两个任务被混进一个提交, 下次 review 无法分离 |
| `git stash pop` 回 `The stash entry is kept` | 改动都回来了 | 可能只回了未跟踪文件; 逐文件 grep 关键标记, 缺的 `git checkout stash@{0} -- <f>` 补, 齐了再 drop |

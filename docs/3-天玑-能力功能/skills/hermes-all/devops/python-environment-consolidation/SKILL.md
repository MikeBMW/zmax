---
name: python-environment-consolidation
description: "Use when 清理/合并本机多个 Python 环境 (venv 合并 · 删冗余 · 认底座 · 报数量)。"
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [python, venv, uv, cleanup, systemd, hermes]
    related_skills: [vscode-host-workspace-config, linux-host-maintenance, zmax-engineering-repo]
---

# 本机 Python 环境清理 / 合并 / 数量口径

## When to Use
- 用户说「python 环境怎么那么多」「没用的都删掉」「合并到 gui-venv311」「能删哪个」「搞成 1 个行不」「现在还有 N 个环境么」。
- 需要判定某 venv/base 能否删、谁在用、合并会不会坏、删完怎么报数。

## 用户口径 (先立住)
1. **一律 `mv` 到隔离目录**(如 `/home/ubuntu/_cleanup_<date>_pyenvs`, 可还原), 不 `rm`。问「能删么」→ 直接给: 能不能删 / 谁在用 (进程 · systemd · 脚本) / 删了什么功能受影响 / 一条命令怎么重建, 然后**直接移走**再报, 不要反问。
2. **汇报用汉字树状、分层**: 先「解释器本体 (底座)」再缩进挂它下面的 venv; Z-MAX 工程 与 Hermes 自己 分两组; 先人话结论再数字 (体积/包数/进程数/端口)。用户嫌"太乱"时就是没分层。
3. 数字必须实测: 「在用」给进程数/lsof/unit/端口; 「没人用」要 systemd + 脚本/代码 grep + `ps` 三件套都空。
4. 清单里**只列磁盘上真实存在的解释器**; 每个 venv 必带它的底座 (uv `~/.local/share/uv/python/cpython-*` / `/usr/bin/python3` / `~/.hermes/tools/python-*`) —— 用户看到的 N 往往包含底座。

## 步骤
1. **盘点**: `find ~/zmax ~/.hermes -name pyvenv.cfg -not -path '*/lib/*'` + `du -sh`; 读每个 pyvenv.cfg 的 `home=` 得底座映射; 进程 `ps -eo args | grep -oE '<path>/bin/python[0-9.]*' | sort | uniq -c`; systemd `grep -rn '<venv>' /etc/systemd/system/`; 代码 `grep -rl '<venv>' tools server services *.py *.sh`。
2. **能并进主 venv 的先并再删**: 改引用 → smoke 通过 → 再 mv 旧 venv。主 venv 需能跑那些脚本: 加 `.pth` (`<main>/lib/python3.X/site-packages/zmax_src.pth` 写 `<repo>/src`) 让 `python -m lerobot...` 可用 (比 editable install 少动仓库/无 egg-info)。
3. **缺包补齐**: `uv pip install --python <main>/bin/python --no-deps <pkg> …` 再补真缺的直接依赖 (gsplat 要 jaxtyping / plyfile / ninja)。**CUDA JIT 扩展必须真跑一次 kernel 编译 + 最小前向才算合并成功** (只 import 通过不算): 用仓库 toolchain shim —— `CUDA_HOME=<repo>/toolchains/cuda-shim`、`PATH=<main>/bin:$CUDA_HOME/bin:$PATH` (ninja 在 venv/bin)、`CC=$CUDA_HOME/bin/gcc CXX=$CUDA_HOME/bin/g++ CUDAHOSTCXX=$CUDA_HOME/bin/g++` (系统无 g++ 时不给就 `c++ not found`)、按卡的 `TORCH_CUDA_ARCH_LIST`。
4. **改引用**: 先备份 (repo 文件 + `/etc/systemd/system/*.service`) 再批量替换, 映射写全 (`…/venvs/lerobot-venv` → `…/gui-venv311`, 同时覆盖 `~/zmax/venvs/…` 与裸 `venvs/…` 形式); 技能库里引用旧路径的 md 也一起改, 否则下次会话又用死路径。
5. **收尾验证**: `sudo systemctl daemon-reload` → 只 restart ExecStart 真变过的 unit (点名; 不重启用户没点名的常驻服务) → `systemctl is-active`、端口 `ss -ltnp`、`/healthz` 或页面 200、`systemctl --failed` = 0。
6. **删底座**: 剩的所有 pyvenv.cfg `home=` 都不指向它才 `uv python uninstall <ver>` (会带走 `~/.local/bin/python3.X` 软链)。
7. Hermes 自己那几层、旧 `hermes-agent/venv` 的安全清除流程见 `references/hermes-python-envs.md`。

## 坑 (每条带机制)
- **批量换路径别拼根** = `root.replace('/venvs', '')` 得到的替换目标会丢掉 venv 名, 写成 `…/zmax/bin/python` —— 语法全对、所有 unit 静默失效, 还把备份写成坏内容。替换目标写死成主 venv 全路径; 写完立刻 `grep -rn '/zmax/bin/python' /etc/systemd/system tools server` 自检。
- **`/etc/systemd/system/multi-user.target.wants/<u>.service` 是软链**: `tee` 会写穿到真 unit; 备份要留真 unit, 且不要拿经软链写过的文件当"改前"备份 (否则回滚也回滚到坏值)。用 `ls -la` 看清哪些是软链, 只处理真 unit。
- **判断"服务坏了是不是我改的"**: 先看 `systemctl status` 的 restart counter (几百次 = 早就循环) 和端口占用 (如 8804 被另一服务占 ⇒ 那个 unit 一直 FAILURE), 别把老问题算到自己头上, 也别帮着修除非用户要。
- **起临时实例验证用 `background=true`** (terminal 命令行带 `&` 会被拒); 停的时候 kill 真 python 子 pid —— 父 bash wrapper 的 pid 杀不掉子进程, 用 `ss -ltnp | grep :<port>` 取 fd 属主 pid, 停完确认端口已释放。
- **pin 了数值栈的 venv 不要默默并**: 如 `.venv-aoi310` 是 numpy 1.26.4 + opencv 4.10 的产线同源栈, 并进新 venv 后版本判据 FAIL —— 先报代价与重建命令 (`uv pip install --python … numpy==… opencv-python==… flask`) 再删。
- **别拿旧清单凑数**: 每动一步重新数磁盘真实存在 + 按底座/venv 分组; 面板看到的 N 还受 VSCode 缓存影响 (见 `vscode-host-workspace-config`)。
- 彻底退出/重开 VSCode 才能换掉进程级 PATH (由谁启动决定面板里会不会多出 Hermes 环境行) —— 那是 `vscode-host-workspace-config` 的范围。

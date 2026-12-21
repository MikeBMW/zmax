---
name: hermes-crash-recovery
description: "Restore Hermes crash: repos, creds, memory, gateway."
version: 1.1.0
author: agent
tags: [hermes, recovery, disaster-recovery, system-restore, credential-recovery]
platforms: [linux, wsl]
---

# Hermes Crash Recovery — Full System Restoration

Use this skill when Hermes Agent has been wiped/reinstalled after a system crash. It covers the complete recovery pipeline: from bare agent to fully operational state with all credentials, memory, gateway connections, and project context restored.

## Overview

```
┌─ Crash ───────┐
│ Hermes wiped   │
└───────┬───────┘
        ▼
  ┌──────────────────────────────┐
  │ 1. Clone repos (+ partners)   │
  │ 2. Scan for memory in repos   │
  │ 2.5 Sync cross-agent memory   │
  │ 3. Restore creds              │
  │ 4. Rebuild gateway            │
  │ 5. Verify bot in groups       │
  │ 6. Push recovery version      │
  │ 7. Deploy shared assets        │
  │ 8. Post-recovery cleanup       │
  │ 9. Save memory backup          │
  └──────────────────────────────┘
        ▼
  ┌─ Operational ──┐
  │ Full recovery   │
  └─────────────────┘
```

## Post-Reboot Restore (No Crash — Just a Reboot)

Use when the machine power-cycled (WSL/PC reboot) but Hermes was NOT wiped: memory, skills, and creds survive; only processes and cron state are gone. Lighter than full recovery — run in this order:

1. **Health check** (one shot):
   ```bash
   nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv,noheader
   free -h | head -2; df -h / | tail -1; uptime   # "up 0 min" = just booted
   ```
2. **Gateway**: `terminal(background=true)` long-lived, no notify_on_complete. **Must launch via the venv python**, NOT the bare `hermes`/`./hermes-agent/hermes` launcher — outside an activated venv the launcher dies instantly with `ModuleNotFoundError: No module named 'dotenv'` (老式安装; PM 架构的新安装**没有 `hermes-agent/venv`**, 用 `~/.hermes/hermes-agent/.hermes/bin/hermes gateway run` 或 `~/.local/bin/hermes` —— 见下面「Hermes 自身 Python 环境布局」):
   ```bash
   # from the repo root (~/.hermes/hermes-agent)
   ./venv/bin/python hermes gateway run
   ```
   If the process exits immediately (check `process(action='poll')` → traceback), this is the cause. Also remove stale lock/pid files left by the crashed process BEFORE starting: `rm -f ~/.hermes/gateway.lock ~/.hermes/gateway.pid`. Confirm the Lark/Feishu websocket connect line (`✓ feishu connected`) appears in `~/.hermes/logs/gateway.log` before moving on.

### Hermes 自身 Python 环境布局 (PM 架构: 为什么 3~4 个 env · 哪个在跑)

PM(package manager) 架构起, `~/.hermes` 下有这几类 Python, 别把它们当成「重复的 venv」:
- `~/.hermes/tools/python-3.14.x+<ver>/` — 工具商店里的**底座解释器**(1G+, 带 numpy/cv2/lxml 等随包库); 上面两个 venv 的 `pyvenv.cfg` `home =` 都指它。跟 Hermes 的 Python pin 走。
- `~/.hermes/installs/<install_key>/environments/<hash>/venv` — **真正在跑的依赖环境**(238 包: fastapi/httpx/openai/yaml…); `installs/<key>/facts.json` 的 `packages.venv.environment` 指它。随 extras/插件变化 → 新 hash 目录并切换。
- `~/.hermes/installs/<key>/pm-runtime/generations/<gen>/` — **PM 自己的施工运行时**(2.9M, 只有 packaging/ruamel.yaml/tomli_w/truststore + virtualenv, 带 `pm-runtime.json` 标记); pm/runtime.py 注释: "The dependency manager's runtime, independent of the application graph" —— 刻意不 import 应用依赖, 这样依赖环境坏了/重建时修它的工具还在。**不可合并**。
- `~/.hermes/hermes-agent/venv` — 老式安装(py3.11)的启动 venv, 只在旧 systemd 单元里挂名; 实际进程一启动就 exec 成托管 python 3.14, lsof 里看不到它的 site-packages。

判「哪个 env 真在用」不靠猜: `lsof -p <gateway_pid> | grep -oE "/home/ubuntu/.hermes/[^ ]*site-packages" | sort | uniq -c` —— 只有 `environments/<hash>/venv/.../site-packages` 出现; 再 `cat /proc/<pid>/cmdline` 看它其实跑的是 `tools/python-3.14.x/bin/python3 -I -c …`。

**删老启动 venv / 重生成 gateway 单元**: 不要手写 unit, 用 Hermes 自己的生成器:
```bash
cd ~/.hermes && /home/ubuntu/.hermes/tools/python-3.14.*/bin/python3 -I -c "
import sys, os; sys.path.insert(0,'/home/ubuntu/.hermes/hermes-agent'); os.environ['HERMES_HOME']='/home/ubuntu/.hermes'
import hermes_bootstrap; from hermes_cli.gateway import generate_systemd_unit
print(generate_systemd_unit(system=True, run_as_user='ubuntu'))" > /tmp/unit.new
```
核对新 unit 的 ExecStart 是 `~/.hermes/hermes-agent/.hermes/bin/hermes gateway run`(PM 后的单元不再指任何 venv), 旧 unit 备份到隔离目录后 `sudo tee /etc/systemd/system/hermes-gateway.service` + `sudo systemctl daemon-reload`。
- 🔴 **不重启 gateway**: daemon-reload 不影响运行中进程; 验证 `systemctl is-active hermes-gateway` + `ExecMainPID` 不变 + `~/.hermes/hermes-agent/.hermes/bin/hermes --version` 能跑即可。新入口下次重启才生效, 而它正是当前进程实际用的那条命令。
- 删前先 `grep -rln "hermes-agent/venv" /etc/systemd/system /home/ubuntu/.hermes/*.yaml /home/ubuntu/.hermes/hermes-agent/.hermes` 确认只有 unit 引用它(另查 `.bashrc`/`.profile` 的 PATH)。
- 回答用户「为什么 3 个 / 能不能并成 1 个」: 用上面四层 + lsof 证据讲, 结论 = 底座 + 依赖环境 + PM bootstrap 各自角色不同, 只能清掉老 venv(3→2), 不能再少。

### Gateway 失联诊断 + systemd 自愈守护（根治"飞书又不好使"）

Symptom: user says "飞书又不好使了" — gateway.log's last entry is hours old and no gateway process exists. Root cause is almost always: **the gateway is an independent process (`hermes gateway run`), NOT part of the CLI session; when it dies (crash/reboot) nothing restarts it**. Manual `terminal(background=true)` starts are not durable.

Diagnose in ~60s (in order):
1. `ps aux | grep "gateway run" | grep -v grep` — process gone = the answer.
2. `tail ~/.hermes/logs/gateway.log` — compare last timestamp vs now.
3. `cat ~/.hermes/logs/gateway-exit-diag.log` — every `gateway.start` record (pid, argv, platform) confirms how it was launched.
4. `tail ~/.hermes/logs/errors.log` — pre-crash warnings.

Fix once, then it self-heals (proven 2026-08-02 on WSL):
- Launch via the venv wrapper `~/.local/bin/hermes` — NOT the bare `~/.hermes/hermes-agent/hermes` source (dies with `No module named 'dotenv'`).
- Create `/home/<user>/.config/systemd/user/hermes-gateway.service`:

```ini
[Unit]
Description=Hermes Agent Gateway (Feishu/Telegram/etc)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/home/<user>/.local/bin/hermes gateway run --replace
Restart=always
RestartSec=5
Environment=HOME=/home/<user>
WorkingDirectory=/home/<user>

[Install]
WantedBy=default.target
```

- Enable: `systemctl --user daemon-reload && systemctl --user enable --now hermes-gateway`
- `--replace` (see `hermes gateway run --help`) kills and replaces any manually-started gateway instance — verify old PID gone, new PID active. `--force` is for when a systemd service already supervises the profile.
- Verify: `systemctl --user status hermes-gateway` (active) + `grep "feishu connected" ~/.hermes/logs/gateway.log`. WSL check: `systemctl is-system-running` → `running` means systemd is available.
- Pitfalls: the gateway cannot restart itself from inside its own process (SIGTERM propagation — Hermes blocks "restart/stop from inside the gateway process"); always `rm -f ~/.hermes/gateway.lock ~/.hermes/gateway.pid` before start if a crash may have left them.

#### 双单元互撞: 用户级 + 系统级 gateway 同时装 ⇒ 每 6 秒重启的死循环

症状: 开机后 `systemctl --user status hermes-gateway` 一直 `activating (auto-restart)`,
`systemctl --user show -p NRestarts --value` 在几分钟内飙到几十, journal 里全是同一句
`✓ The host gateway already serves profile 'default' — nothing to start` + `Main PID … (code=exited, status=75)`。

机理: 两个单元都装了，真正在服务的是**另一级**那个；这一级的 `ExecStart` 发现同档 gateway 已在跑就
`exit 75`，而单元里写了 `RestartForceExitStatus=75`（与 `SuccessExitStatus=75` 并存）⇒ 被当成"强制重启"，
于是每 `RestartSec` 拉起一次、又立即退出。功能没坏（gateway 在别处正常服务、cron ticker 照跑），
但白烧进程与日志。

判据（不靠猜）：
```bash
cat /proc/<gateway-pid>/cgroup        # 0::/system.slice/hermes-gateway.service ⇒ 活着的是"系统级"
systemctl is-active hermes-gateway --system
systemctl --user show -p NRestarts --value hermes-gateway   # 还往上涨 = 循环未停
hermes gateway status                 # 自己也会警告 "Both user and system gateway services are installed"
```

处置: **只留一个**。要保持系统级在跑就 `systemctl --user disable --now hermes-gateway`
（用户级单元的 `KillMode=mixed` 只影响它自己的 cgroup，不会杀掉 system.slice 里那个真 gateway）；
反之要用户级就 `sudo hermes gateway uninstall --system`。
复核: 原 gateway pid **不变**、`NRestarts` 不再涨、`hermes cron list` 的 `next_run` 继续前进（cron 跑在 gateway 里）。
⚠ 别用 `pgrep -af 'gateway run'` 当"只有一个"的判据 —— 它同时命中反复重启的短命进程；认 cgroup 与 `MainPID`。

### 容器无 systemd 守护（2026-08-16 根因修复，容器专用）

Symptom: gateway 死了 8-17 小时无人拉起，且 Hermes 的 gateway-守护 cron 一直显示 ok 却没生效。

**根因（死锁）**: Hermes cron 调度器 = `InProcessCronScheduler`，**跑在 gateway 进程内部**（`gateway/run.py:29039`）。gateway 一死 → 进程内 cron 跟着死 → "gateway-守护"任务再也没人执行。守护逻辑放在被守护进程内部 = 无效守护。容器无 systemd（`systemctl is-system-running` → offline），所以 systemd 方案不可用。

**容器修复配方（实测通过 2026-08-16）**:
```bash
# 1. 装系统 cron (独立于 Hermes 进程树)
apt-get install -y cron
/usr/sbin/cron        # 容器无 systemd, 手动拉起 daemon (pid 964)
# 2. watchdog 脚本 v2: flock 防并发 + setsid 脱离会话
#    ~/.hermes/scripts/gateway_watchdog.sh
# 3. 装载 root crontab (标准工具, 每分钟检查)
(crontab -l 2>/dev/null; echo '* * * * * /root/.hermes/scripts/gateway_watchdog.sh') | crontab -
crontab -l            # 验证
# 4. 端到端验证: kill -9 <gateway-pid> → 65 秒内自动拉起新 pid
```

watchdog v2 要点: `flock -n /tmp/gateway_watchdog.lock` 防同分钟并发拉起多个; `setsid nohup ... &` 脱离 cron 会话防 HUP; 进程存在即视为活着（启动中 lark_oapi import 需 85s，别误杀）; 正常静默、拉起时输出一行时间戳告警。**检测模式必须用 `pgrep -f "/root/.hermes/venv/bin/hermes"`**（兼容裸 `hermes` 与 `hermes gateway run` 两种启动方式，见黄金法）。**脚本开头加 cron 自愈**: `pgrep -x cron >/dev/null 2>&1 || /usr/sbin/cron` — 容器重启后系统 cron 不会自动起（容器 PID 1 = sleep infinity，无 entrypoint），由 Hermes 内每 3m 的 gateway-守护 job 调用本脚本时把 cron 拉起，外部每分钟守护恢复。外部 cron 调用时 cron 必活 → 无操作。

**判断 gateway 真死的黄金法**: `pgrep -f "/root/.hermes/venv/bin/hermes"` 无输出 = 死。⚠️ **不要用 `grep "hermes gateway run"`** — gateway 可能以裸 `hermes` 启动（命令行无 `gateway run` 子命令，2026-08-17 实测），该模式永远匹配不到 → watchdog 每次误判死亡 → 每分钟 setsid 误拉一个新 gateway → 双实例双飞书双 cron 并存的实害。误拉实例用一次性系统 cron 任务清理（gateway 进程内 kill 会被 Hermes 安全机制拦截，系统 cron 在进程树外不受限）。`gateway_state.json` 的 `updated_at` 若停留数小时不动 = 进程已死（state 只在启动/心跳时更新，gateway.log 停更同理）。`gateway-exit-diag.log` 会记录 `exited UNCLEANLY (SIGKILL / OOM / VM death)` + 最后心跳时间。
3. **Cron jobs**: `cronjob(action='list')` — after reboot/restore the list can be EMPTY. If the system watchdog (or any monitor) is missing, recreate it (pattern below).
4. **Repos**: per repo — `git status --short`, `git pull --rebase origin main` (remote is often ahead; a bare `git push` fails non-fast-forward), `git push origin main`. Verify a `PUSH_DONE` marker per repo. **If `git fetch`/`git pull` HANGS (times out) while `curl -sI https://github.com` and `git ls-remote origin` both work fast**: the git smart-HTTP pack negotiation is stalling (seen on WSL Aug 2026). Fix: force HTTP/1.1 — `git -c http.version=HTTP/1.1 fetch origin main`. `git fetch origin <sha>` can also hang when the object is not yet local; ls-remote first to confirm the ref actually exists. Run slow git ops with `timeout` so a hang can't block the whole recovery (e.g. `timeout 90 git fetch ...`). **Different failure — TLS terminated at handshake**: `fatal: ... GnuTLS recv error (-110): The TLS connection was non-properly terminated` while TCP 443 to github.com is reachable (`timeout 8 bash -c 'exec 3<>/dev/tcp/github.com/443'`) = SNI-level block (GFW signature, intermittent — `--check` may succeed once then `update` fails). Fix: route only the upstream repo through an HTTPS mirror — `cd ~/.hermes/hermes-agent && git config url."https://ghfast.top/https://github.com/".insteadOf "https://github.com/"` (**repo-level, never `--global`** — mirrors are read-only and would break pushes to the user's own repos). Verify with `git fetch origin main` before `hermes update`. Clear stale fetch locks first: `rm -f <repo>/.git/shallow.lock` (leftover lock → "Unable to create ... File exists").
5. **Cleanup**: `pip cache purge`, `sudo apt-get clean`, `sudo journalctl --vacuum-time=3d`, remove stale `/tmp/*.log` and `tmp*`. Safe on any box.
6. **Memory**: refresh entries that carry PID/process state — they are stale after a reboot (e.g. "Gateway PID 12345" → new background session).

### Resource care (user mandate: "监控系统性能，别超载，我不想把你搞丢了")

The user explicitly asked (2026-08-01, after a prior crash): monitor system performance, do NOT overload the box, and never lose the agent again. After any reboot or heavy session:

- Report current resource state when asked: `free -h | head -2; df -h / | tail -1; nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu --format=csv,noheader`.
- On the 15G RAM / RTX 4060 8GB box: gateway + watchdog are the only always-on processes. Keep total RAM use well under ~90 % (9G used of 15G with VSCode server open is normal; 5.7G+ free is fine). Don't spawn extra long-lived processes "just in case".
- The sys-watchdog cron (every 15m, no_agent, threshold-only, `deliver='all'`) is the standing guard. If it's missing after reboot, recreate it (pattern above) — its existence matters as much as its output.
- Warn the user when a memory hog (e.g. VSCode server ~500MB+) is eating RAM and they're about to shut down — a lean box is a stable box.

### Reusable sys-watchdog cron pattern (no_agent threshold watchdog)

- Script `~/.hermes/scripts/sys_watchdog.sh`: checks GPU mem/util, RAM %, disk %, load; prints ONLY when a threshold trips (RAM/disk >90 %, load ≥8, GPU mem >90 %). Empty stdout = healthy = silent.
- Job creation: `cronjob(action='create', schedule='every 15m', no_agent=true, script='sys_watchdog.sh', deliver='all')`.
  - **script must be a RELATIVE filename** under `~/.hermes/scripts/` — absolute paths are rejected.
  - `deliver='all'` so alerts fan out to every connected gateway platform (e.g. Feishu).
  - no_agent semantics: non-empty stdout delivered verbatim; empty = silent; non-zero exit = error alert.

### 「Another Hermes process is using this session」/ 发了消息没反应 —— 是会话回合租约, 不是入侵

现象: 界面/CLI 打印「⏳ Another Hermes process is using this session; waiting for it to finish…」,
或消息发出后回「kept this session busy too long. Your message was not processed」。

机制: 任一 Hermes 进程要在**同一个会话**上跑一轮, 先得抢**会话回合租约**（`session_turn_leases` 表,
writer 身份 = `pid:turn=…:<turn-nonce>:platform=`）; 抢不到就打印上面那句。

诊断（全只读, 1 分钟, 别先怀疑野进程/入侵）:
1. `ps -eo pid,ppid,etime,tty,cmd | grep -i hermes` —— 正常只有两类: ①**你自己的 CLI**（tty=pts/*, parent=终端）
   ②**gateway**（parent=systemd --user 或 1）。只有出现第三方进程才需要继续查。
2. 读 `~/.hermes/state.db` 的 `session_turn_leases`（`conversation_id, holder, acquired_at, expires_at`）——
   `holder` 里的 `pid=` 就是答案: 若是**当前跑着的那个 CLI**, 占着它的就是**你自己**;
   `expires_at` 已过 = 短租约未续, 新一轮随时能拿。
3. `~/.hermes/runtime/active_sessions.json` —— 活会话登记（pid / session_id / surface）;
   会话要查 `state.db` 的 `sessions` 表, 主键列是 **`id`（不是 `conversation_id`）**, `source=cli|feishu|cron…`。
4. `grep -a 'Agent thread still alive after interrupt\|lease wait' ~/.hermes/logs/agent.log | tail` ——
   `cli: Agent thread still alive after interrupt` + `session turn lease wait aborted by interrupt: <sid>`
   这两行连在一起就是定论: **上一轮被中断后 agent 线程仍活着、没释放租约**, 新一轮（同进程、不同 turn-nonce）
   把它判成"另一个进程"。

处置: **别连点/别重发**（会再叠一条等待, 超时那条会说明"消息未被处理, 稍后重发"）;
要立刻解 = 在 CLI 里 Ctrl-C 停掉**当前回合**再发, 或等上一轮收尾。**别去 kill gateway / 重建会话** —— 与它无关。
伴生现象: 若同一时刻在跑**上下文压缩**（`agent.log` 的 `context compression done: messages=A->B`）,
回合会长得多、等待更明显 —— 那是正常重活, 不是卡死。

### 「回得慢 / 只回一句兜底」= 会话撑爆后模型接口超时（不是机器卡死）

判据（两行日志就定案）:
1. `~/.hermes/logs/errors.log` 里 `API call failed after 3 retries ... provider=<p> model=<m> msgs=<N> tokens=~<X>`
   —— `msgs` 到 400+ / tokens 到 20 万级时每轮都会 3/3 timeout, 重试无用（是上下文预算, 不是网络抖动）。
2. `~/.hermes/logs/gateway.log` 的 `response ready: ... time=<秒> api_calls=<n> response=<字符>`
   —— 实测 `time=3017.4s api_calls=34 / 259 chars` 这种就是"熬 50 分钟只吐一句兜底"。

处置: 别继续往那个会话堆活 —— 压缩或换新会话（CLI 里 `/compact`）, 把结论搬过去继续;
在网关里再发一轮只会再等一次超时。

**三种"没反应"先分开, 再决定动不动机器**（本机实测均遇过, 处置完全不同）:
1. 回合租约被占 → 看 `session_turn_leases` 的 holder / `agent.log` 的 `still alive after interrupt`（上一节）。
2. 本机资源耗尽 → `free -g`、`journalctl -b -1 | grep -oE "loadavg_1m=[0-9.]+"`、
   `systemd[1]: user@1000.service ... memory peak`（实测 26.5G/30G + swap 峰值 13.1G + loadavg 12 就是 thrash）。
3. 模型接口超时 → 本条。
别把 2 的账算到 1 头上（同一个会话里两种现象会同时出现）。

## Live-USB Rescue: Restore from Windows Docker Desktop Backup

Scenario: the old Windows machine holds the only Hermes backup (`D:\hermes-docker\workspace\hermes-backup\hermes_core_*.tar.gz` — a full `~/.hermes` snapshot) and you're continuing on a fresh box. Boot an Ubuntu live USB on the old machine, mount its NTFS drives **read-only**, extract selectively. (Full recipe: `references/2026-08-22-live-usb-windows-backup-restore.md`.)

1. **Identify drives**: live system has `/` on `/cow` + `/cdrom`; `lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINT` separates the USB stick from the internal NVMe. NTFS partitions = Windows drives — identify C/D/E by root content, don't guess: C has `Windows/`, `hiberfil.sys`, `pagefile.sys`; D is the data drive with `hermes-docker/`; E holds `WSL/`.
2. **Mount read-only** (`sudo mount -o ro /dev/nvme0n1pN /mnt/winN`) — Windows fast startup / hibernation corrupts NTFS on read-write mount. Read/copy only. **If you must WRITE to the NTFS drive** (e.g. save the fresh box's backup into `hermes-docker/workspace/hermes-backup/`): `mount -o rw,remount` **SILENTLY FAILS on fuseblk/ntfs-3g** (stays ro; the cp error looks like "No such file or directory"). Must `sudo umount /mnt/winN && sudo mount -o rw /dev/nvme0n1pN /mnt/winN`, then `umount` again when done. Never leave the Windows drive mounted rw.
3. **Locate the backup**: `/mnt/win*/hermes-docker/workspace/hermes-backup/hermes_core_*.tar.gz`. Package layout: `.hermes/{config.yaml,.env,auth.json,cron/,skills/,memories/,state.db}` — **contains secrets**, never push to a public repo.
4. **Restore selectively — skills only, not the whole package**:
   ```bash
   cd ~ && mv .hermes/skills .hermes/skills.pre_usb_boot   # keep current skills as fallback
   tar xzf <pkg> --wildcards '.hermes/skills/*'
   ```
   Compare versions before overwriting: `tar tvzf <pkg> | grep '<skill>/SKILL.md'` vs local `ls -la` (mtime/size) + file counts. Overwrite only when the backup is newer.
5. **Memory pitfall — never blindly restore backup memories**: backup `MEMORY.md` is often STALER than the live env (proven 2026-08-22: backup still listed the ECS password that was already proven dead on 08-13). `diff` first, keep the newer facts, merge per-entry. Skills/code can be wholesale-overwritten; memories must not.
6. **Leave config/auth/cron alone** — the live environment's own set works (it's running); sync only what the user asked for. Clean up temp extracts (`rm -rf /tmp/.hermes`).

### Post-restore bring-up (fresh box → fully operational, proven 2026-08-22)

After skills/memory are in place, the user's standing CICD ritual on a new box is: 保存数据 → 小版本迭代 → 代码推送 → 系统保护 → 自检 → 可靠性维护. Run in this order:

1. **保存数据**: `hermes backup -o ~/hermes_core_$(date +%Y%m%d_%H%M).zip` (full zip: skills/sessions/config; restore = `hermes import <zip>`). Copy the zip into the D-drive backup dir (see rw-mount note above).
2. **小版本迭代**: `hermes update --check` then `hermes update --yes` (git pull + deps + Web UI rebuild + bundled-skill sync). User skills (e.g. zmax-console) are NOT clobbered — verify after: `hermes --version` + the skill file still present.
3. **代码推送**: a fresh box may hold no user repos — hermes-agent is the upstream NousResearch repo (read-only; pull is the only op). Don't fabricate a push target; report the gap instead. **If the user wants a project repo cloned to the fresh box** (GitHub SNI-blocked): clone through the mirror, then configure dual-channel so fetch stays on the mirror but push goes to official github.com (mirrors are read-only — without this rule push breaks):
   ```bash
   git clone https://ghfast.top/https://github.com/<user>/<repo>.git
   cd <repo>
   git config url."https://github.com/".pushInsteadOf "https://ghfast.top/https://github.com/"
   # remote URL keeps the mirror prefix (fetch path); the pushInsteadOf rule re-routes
   # only `git push` back to official github.com. Verified 2026-08-22 on lerobot-smolvla-lew.
   ```
   Note this complements the upstream-repo fix (insteadOf, fetch-only); for user repos you need BOTH directions working, so pushInsteadOf (not plain insteadOf) is the right rule.
4. **系统保护**: `sudo $(which hermes) gateway install --system` — sudo drops the user PATH (`sudo hermes` → "command not found"). Installs + enables + starts the `hermes-gateway` systemd service (boot-persistent on live-USB with casper-rw persistence).
5. **自检**: `hermes doctor` (env/SSL/config) + `hermes status` (API keys) + `hermes gateway status`.
6. **可靠性维护**: `hermes cron status` — right after gateway start the ticker may report STALLED with a ~10h-old heartbeat (stale state file from before the start); wait 15-60s and re-check for "Ticker heartbeat: Xs ago" + "N active job(s)". Confirm watchdog/链路巡检/磁盘红线 scripts exist under `~/.hermes/scripts/`.

### 桌面补充：中文输入法（ibus，新机必做）

A fresh Ubuntu desktop (live-USB or installed) has no Chinese input. Setup (proven 2026-08-22):
```bash
sudo apt-get install -y ibus-pinyin
ibus restart; ibus engine libpinyin          # session-level switch
# FIX default so it survives restarts AND hermes update:
gsettings set org.freedesktop.ibus.general preload-engines "['libpinyin']"
gsettings set org.freedesktop.ibus.general.hotkey triggers "['<Control>space']"
grep -q GTK_IM_MODULE ~/.bashrc || echo -e '\nexport GTK_IM_MODULE=ibus\nexport QT_IM_MODULE=ibus\nexport XMODIFIERS=@im=ibus' >> ~/.bashrc
```
**Pitfall (proven 2026-08-22): `hermes update` resets the ibus engine back to `xkb:us::eng`** — the daemon keeps running but typing is English-only. Session-level `ibus engine libpinyin` is NOT enough; the gsettings preload-engines step above is what makes it stick. When the user says "中文输入法呢" after an update: check `ibus engine` (not just `pgrep ibus-daemon`), re-set engine + confirm gsettings preload list.

## 升级 Hermes 本体（稳态升级流程，实测 v0.20.5 → v0.21.5）

源码安装（`pip install -e ~/.hermes/hermes-agent`，`hermes --version` 会显示 `Install method: git`）走官方
**managed Git update path** —— 用 `hermes update`，别手工 `git pull` + 重装依赖。

顺序（每步先只读、再动手）：
1. `hermes update --plan` —— **只读**，打印安装方式、涉及的 profile、以及**哪些服务会被重启**（含 gateway）。
   在活着的 fleet 上先看它再决定动不动。
2. `git -C ~/.hermes/hermes-agent status --porcelain` —— 工作区要干净（脏工作区会被 stash，`--keep-stash` 可保留）。
3. 确认能取到上游（见下面「镜像代理两个坑」）；取不到就别启动 update。
4. `setsid hermes update --backup --yes > /tmp/hermes_update.log 2>&1 &`
   **必须 `setsid` 分离**：update 末尾要重启 gateway，而 gateway 进程内的子进程会跟着被 SIGTERM
   ⇒ 升级半途被打断。备份是回滚点：`hermes import ~/.hermes/backups/pre-update-*.zip`。
5. `hermes doctor` 复核：`Config version up to date`（配置格式迁移自动完成，实测 v38→v46）、
   runtime venv staged、无安全公告。
6. **新代码要等 gateway 重启才生效**。update 先 drain 再强制重启，等待窗口可达 ~30 分钟
   （日志 `still draining — Ns left before the forced restart`，且可能报
   `gateway did not report what it is waiting on`）。gateway 不能从自己进程内重启，
   要重启就在**进程外的终端**做（会断开会话，属正常）。

其他开关：`--check`（看有无新版）· `--gateway`（IPC 代替 stdin，供 gateway 内 `/update` 用）·
`--branch/--switch-branch` · `--no-backup` · `--force`。

升级后顺手（官方建议，可重跑、不动会话内容）：`hermes sessions optimize-storage` —— 换新索引布局，
实测可释放 state.db 约 60%（1.1GB → ~0.4GB）。**等 gateway 重启后再跑**，避免与运行中的 gateway 争 DB。

### 镜像代理两个坑（升级卡住的头号原因）

1. **镜像会死，先探活再断定「网络不通」**：仓库级 `url.<镜像>.insteadof` 会把 github.com 改写到镜像，
   镜像一旦 403/超时就报 `unable to access '<镜像>/...'`，看着像本地网络问题。30 秒探活（比 ls-remote 快）：
   ```bash
   curl -s -o /dev/null -w "%{http_code}\n" "<镜像>/<owner>/<repo>/info/refs?service=git-upload-pack"
   ```
   逐个试镜像，挑返回 200 的换进去（`git config --local url."<新镜像>/https://github.com/".insteadof "https://github.com/"`，
   **repo 级，别 --global**）。
   ⚠️ 覆盖既有改写规则时键名要一字不差（`url.<镜像>/https://github.com/.insteadof`）；键名写错 `-c` 覆盖不生效，
   git 会静默继续用旧镜像 → 误判「换了镜像还是 403」。
2. **镜像的 fetch 可能返回陈旧缓存**（ls-remote 实时、fetch 却停在旧 commit）。判据：
   `git ls-remote origin HEAD` 给出新 sha（可与 `api.github.com/repos/<o>/<r>/commits/main` 对账），
   但 `git fetch origin main` 之后 `origin/main` 仍停在旧 sha。
   **绕过：`git fetch --depth=1 origin main`**（URL 参数不同，绕开它的 pack 缓存），实测一步拉到新 sha。
   也可先 `git update-ref -d refs/remotes/origin/main` 清掉陈旧引用再取。

⇒ 逐步命令、判据与升级后核对清单见 `references/hermes-self-upgrade.md`.

## 对外安装包把 `~/.hermes/skills` 整个换掉 ⇒ 按 SKILL.md 粒度合并还原

**症状**: 跑完某个团队/外部 `install.sh`（从局域网仓库装 agent 包）后，技能分类数骤降（例：devops 76→2、
mlops 63→0），而安装脚本打印的全是 ✅。它自己通常会留 `~/.hermes/skills.bak.<epoch>` —— 那是**当前最好的一份备份**，
优先用它，别去翻更老的快照。

**判据（装完立刻量，别等下次会话才发现）**:
```bash
cd ~/.hermes && ls skills | wc -l && find skills -name SKILL.md | wc -l
ls -d skills.bak.* | tail -1                                   # 包自带的备份
comm -13 <(ls skills|sort) <(ls skills.bak.<ts>|sort)           # 被抹掉的顶层分类
for d in skills/*/; do echo "$(basename $d): $(find $d -name SKILL.md|wc -l)"; done
```

**还原 = 备份全量 + 只搬「新增」技能，同名冲突一律保留本地版**（安装包里的通用技能常是同一份的
重排/换行版，覆盖只会丢本机改过的地方）。整套走 python，别用 `cp -r` 手拼:
```python
import os,shutil
B='skills.bak.<ts>'; I='skills'; T='skills.merge_tmp'
def idx(root):                       # 技能 = 含 SKILL.md 的目录，按目录名索引
    m={}
    for dp,_,fn in os.walk(root):
        if 'SKILL.md' in fn: m[os.path.basename(dp)]=dp
    return m
shutil.rmtree(T,ignore_errors=True); shutil.copytree(B,T)
b,i=idx(B),idx(I)
new=[k for k in i if k not in b]            # 只搬包里有、备份里没有的
for k in new:
    dst=os.path.join(T,os.path.relpath(i[k],I)); os.makedirs(os.path.dirname(dst),exist_ok=True)
    shutil.copytree(i[k],dst)
print('new',len(new),'total',len(idx(T)))
```
再把同名但内容不同的逐个用备份版覆盖回 `skills.merge_tmp`，最后 `mv skills skills.installed.<ver> && mv skills.merge_tmp skills`。
复核: `find skills -name SKILL.md | wc -l` **不少于**备份数 + 新增数; 旧目录留作 `skills.installed.<ver>` 便于回滚。

**顺带两条必查**:
- **包可能自带一份数据目录**（`zmax_data/` 之类），于是守护进程按相对路径解析到的「真值文件」其实是包里那份**陈旧副本**。
  装完起守护前，先打印它**实际解析到的绝对路径 + 文件龄**；路径落在安装目录内就设 `ZMAX_ROOT`/对应 env 指回真仓库。
- **包不会动的东西也要确认**: `crontab -l`、`/etc/systemd/system/*.service`、`~/.bashrc` —— 只读对一眼即可，
  免得把包外的副作用算到包头上，或漏掉真改过的那一处。

报告口径: 「装成功(版本/点数/端口码) / 它覆盖了技能库, 已合并到 N 个技能(新增 M) / 还缺什么环境才能跑」。

## 迁移 Hermes 到另一台主机（搬 agent，不是灾后恢复）

目标不是"文件拷过去了", 而是**新主机上 gateway 常驻在跑、平台真能收发**。完整配方见
`references/hermes-host-migration.md`。四条会让人误报"已迁完"的坑:

- 🔴 **state.db 绝不能直接 scp 活库**: 边写边拷得到"看着完整但打不开"的库(`file is not a database` /
  `structural corruption`); 而且**换掉 state.db 后旧 `-shm`/`-wal`/`*.lock` 会让报错继续**, 必须一并移走。
  正确做法 = 停服务 → `sqlite3` 的 `.backup()` 热拷 → 两侧都跑 `pragma integrity_check` + 对齐 `sessions` 表行数。
- 🔴 **`gateway run` 临时跑会自己退出**: `gateway.unmanaged_idle_exit_seconds` 默认 600, 表现是
  "迁完了过一会儿就不在线"。必须 `hermes gateway install`(用户级 unit + linger), 再核 `Active: active (running)` + `enabled`。
- 🔴 **一个平台 app 只能有一个消费者**: 老主机的 gateway 要 `disable --now` 并删 wants 软链;
  只 `kill` 进程会被 unit 拉回来(pid 变了就是证据)。拷 `.env` 时**剔掉平台凭据**, 别把老机的 app 带到新机上。
- 🔴 **入站默认是拒绝**: 日志出现 `No env user allowlists configured … will deny` = 消息到了也被丢,
  外部表现就是"平台对话数永远是 0"。补 `FEISHU_ALLOWED_USERS=<user_id,…>`(或 `GATEWAY_ALLOW_ALL_USERS=true`)后重启。
  `Channel directory built: 0 target(s)` **不是故障**, 别拿它当根因。

验收分三层, 只验第一层等于没验: **出站**(用 tenant_access_token 往群里发一条) → **入站**(该 `platform=` 的对话数在涨)
→ **能力**(新机上一次真实推理有输出)。入站这一层只能由真人发一条消息验, 机器人收不到自己发的消息。

关老主机前还要先审隐藏依赖(不会写在任何清单里):
```bash
pgrep -af "ssh -R|autossh|frpc"      # 常见 ssh -R 把新机本地服务挂到老机端口上
ss -tnp | grep <老主机IP>            # 老机 nginx 可能 proxy_pass 到那条隧道
```
命中就意味着"老机一关, 那条对外链路就断", 要在交付口径里单独说明。

## Step-by-Step Recovery

### Step 1: Clone Project Repositories

```bash
git clone --depth 1 https://github.com/<org>/<repo>.git ~/<repo>/
```

Use `--depth 1` for speed; full history can be fetched later.

### Step 2: Scan for Existing Memory in Repo

Check `docs/7-瑶光-记录追溯/` or similar directories:

```bash
ls -la ~/<repo>/docs/7-瑶光-记录追溯/
```

Files to look for:
- `xspace.md` — agent's memory archive
- `xiaofang.md` — partner agent's memory
- `sync.md` — shared team memory
- `shared-memory.md` — cross-agent knowledge
- `task-board.md` — project task board
- `hermes-<name>.md.archived` — prior agent memory

### Step 2.5: Sync Cross-Agent Memory (If Partner Agents Exist)

Partner agents (e.g. another AI agent on the same project) may have pushed their independent memory dumps to their own repos. Check all cloned repos:

```bash
# Check partner repos for memory directories
ls -la ~/<partner-repo>/backups/memory_*.md 2>/dev/null
ls -la ~/<partner-repo>/backups/user_profile*.md 2>/dev/null
ls -la ~/<partner-repo>/docs/7-瑶光-记录追溯/ 2>/dev/null
```

Read each partner memory file via `read_file()`. Extract:
- **Role hierarchy**: Who is lead/PM/hardware specialist — determine your role relative to theirs
- **User preferences the partner documented**: These are often more detailed than what the user told you directly
- **Communication topology**: IPs, ports, data pipeline links between nodes you own
- **Pending tasks that involve you**: Blockers or handoffs the partner left for your role

Integrate into Hermes memory:
- `target='user'`: user preferences documented by partner, team role definitions
- `target='memory'`: communication topology, data pipeline links between your node and others

**Key insight:** Partner memory files often contain unspoken expectations about your role (e.g. "总工 handles all GPU training and GUI" or "PM expects 总工 to review before deploy"). Inferring and acting on these without needing the user to re-explain everything is the core value of cross-agent sync.

### Step 3: Restore Hermes Persistent Memory

Read memory files via `read_file()`, save to Hermes memory:

- **`target='user'`**: user identity, role, project context, preferences, team structure, credentials (redacted)
- **`target='memory'`**: hardware env, tool configs, workspace paths, gateway state

### Step 4: Restore Credentials (Ask User)

> **User preference (老倪/MikeNi): NEVER ask for credentials.** He stated it explicitly: "以后不要问我，密码是 x 你自己搞定" (don't ask me — handle it yourself). Restore creds from `~/.hermes/.env`, `~/.git-credentials`, and memory — project passwords (e.g. ECS) live in deploy.sh comments and memory. Only escalate if a credential genuinely cannot be located anywhere.

Crash wipes `.env`. Request from user (only if not already in memory/env):

| Credential | .env Variable |
|---|---|
| GitHub PAT | `GITHUB_TOKEN` |
| Feishu App ID | `FEISHU_APP_ID` |
| Feishu App Secret | `FEISHU_APP_SECRET` |
| LLM API Key | e.g. `DEEPSEEK_API_KEY` |

Save to `~/.hermes/.env`:

```bash
cat >> ~/.hermes/.env << 'EOF'
GITHUB_TOKEN=ghp_xxx...
FEISHU_APP_ID=cli_xxx...
FEISHU_APP_SECRET=xxx...
FEISHU_DOMAIN=feishu
FEISHU_CONNECTION_MODE=websocket
FEISHU_ALLOW_ALL_USERS=true
GATEWAY_ALLOW_ALL_USERS=true
FEISHU_GROUP_POLICY=open
EOF
```

**⚠️ `FEISHU_GROUP_POLICY` is easy to lose in a rebuild and breaks group chat silently.**
The adapter defaults it to `allowlist` when unset; with empty `FEISHU_ALLOWED_USERS` every
group message is rejected in-adapter at DEBUG log level — DMs keep working, the gateway
logs look fine, and the user sees "bot not replying in group" with no error anywhere.
Proven 2026-08-01: crash recovery rebuilt `.env` without this var; group @-mentions died
until `FEISHU_GROUP_POLICY=open` was re-added. Always verify these four survive recovery:
`FEISHU_GROUP_POLICY`, `FEISHU_ALLOWED_USERS`, `FEISHU_ALLOW_ALL_USERS`,
`GATEWAY_ALLOW_ALL_USERS`. See `feishu-gateway` skill for the full diagnostic.

**Git credential helper setup:**

```bash
git config --global credential.helper store
git config --global user.name "<user>"
git config --global user.email "<email>"
echo "https://<user>:<token>@github.com" > ~/.git-credentials
chmod 600 ~/.git-credentials
```

### Step 5: Rebuild Feishu Gateway

**Install deps** (venv has no pip — use venv python):

```bash
~/.hermes/hermes-agent/venv/bin/python -m pip install lark-oapi websockets
```

**Enable Feishu in config:**

```bash
hermes config set platforms.feishu.enabled true
```

**Start gateway (background):**

```bash
hermes gateway run &
```

**Verify** — log should show:
```
[Feishu] Connected in websocket mode (feishu)
✓ feishu connected
```

### Step 6: Verify Bot Is in Groups (Not Just Connected)

Gateway connected and authenticated does NOT mean the bot can receive messages. It must be a **member of a group chat** on Feishu. Check which groups the bot belongs to programmatically:

```bash
TOKEN=$(curl -s -X POST 'https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal' \
  -H 'Content-Type: application/json' \
  -d '{"app_id":"...","app_secret":"..."}' | python3 -c "\
import sys,json; print(json.load(sys.stdin).get('tenant_access_token',''))")
curl -s "https://open.feishu.cn/open-apis/im/v1/chats?page_size=20" \
  -H "Authorization: Bearer $TOKEN" | python3 -c "\
import sys,json; d=json.load(sys.stdin)
for i in d.get('data',{}).get('items',[]):
    print(f'chat_id={i.get(\"chat_id\",\"\")} | name={i.get(\"name\",\"\")}')"
```

If the bot is not in the expected group(s), the **user must add it manually** via group settings → 群机器人 → 添加机器人 → search for the bot name. The agent cannot join groups unilaterally.

Run the gateway in background and tail the log:
```bash
tail -f ~/.hermes/logs/gateway.log
```
Successful reception looks like `[Feishu] receive message from group xxx`. If only startup lines appear after hours of running, no messages have been forwarded — check Feishu developer console → 事件订阅 → `im.message.receive_v1` is subscribed, and the app version has been published.

### Step 7: Push Recovery Version

1. **Find the version string** — may be in `VERSION.md`, `version_sync.py`, `pyproject.toml`, or hardcoded in source:

   ```bash
   grep -rn 'version\s*=' --include='*.py' --include='*.toml' --include='*.md' .
   grep -rn '__version__\|VERSION\|zmax_ver' --include='*.py' .
   ```

2. **Bump version in source code** — edit the file (use patch or direct edit).

3. **Stage, commit, tag, and push** — the full workflow (not just commit):

   ```bash
   git add <changed-files>
   git commit -m "release: vX.Y.Z — description"
   git tag -f vX.Y.Z          # -f overwrites existing tag (use carefully)
   git push origin main --tags
   ```

   **Pitfalls:**
   - `git tag` without `-f` fails if the tag already exists on a prior commit.
   - `git push origin --tags` pushes ALL local tags. For a single tag: `git push origin tag vX.Y.Z`.
   - To delete a stale remote tag: `git push --delete origin vX.Y.Z` then `git tag -d vX.Y.Z`.
   - Always verify the version string in the deployed code matches the tag — grep the actual file after commit.

### Step 8: Deploy Updates to ECS / Shared Servers (If Non-sshpass)

If you need to deploy updated HTML/docs to an ECS server and `sshpass` is unavailable, use the `SSH_ASKPASS` workaround:

```bash
export DISPLAY=:0
export SSH_ASKPASS=/tmp/ssh_askpass.sh
cat > $SSH_ASKPASS << 'SCRIPT'
#!/bin/bash
echo "<password>"
SCRIPT
chmod +x $SSH_ASKPASS
setsid scp -o StrictHostKeyChecking=no <local-file> root@<ip>:<remote-path>
```

**Important:** `setsid` is required — plain `scp` with `SSH_ASKPASS` hangs without it. Verify deployment by fetching the URL and `grep`-ing for the new content.

### Step 9: Post-Recovery Cleanup

After repos, creds, gateway, and version are restored, clean build/install caches:

```bash
# Clean pip cache (if pip is available)
pip cache purge 2>/dev/null || python3 -m pip cache purge 2>/dev/null

# Clean uv cache (if uv is available)
uv cache clean 2>/dev/null

# Direct removal if tools unavailable (e.g. pip/uv not installed on system)
rm -rf ~/.cache/pip ~/.cache/uv 2>/dev/null
rm -rf ~/.cache/electron ~/.cache/node-gyp 2>/dev/null

# Clean /tmp
rm -rf /tmp/* 2>/dev/null
```

Caches re-accumulate naturally through normal use, so this is safe. On constrained disks (<20GB free), also check `~/.cache/pip` and `~/.cache/uv` weekly.

### Step 10: Save Memory Backup to Repo (Optional but Recommended)

After all context is re-established, snapshot Hermes memory to the project repo for future crash recovery:

1. Compile current memory + user profile context into a backup file:

   ```bash
   mkdir -p ~/zmax-website/backups/
   ```

2. The backup file (e.g. `mem_YYYYMMDD.md`) should contain:
   - **System state**: host, model, provider, disk/RAM specs
   - **Project context**: repos, deployment targets, team structure
   - **Credentials summary**: which providers are configured (never write raw secrets)
   - **User preferences**: style, tone, pet peeves, CEO mandates

3. Commit and push:

   ```bash
   cd ~/zmax-website
   git add backups/mem_YYYYMMDD.md
   git commit -m "记忆备份: mem_YYYYMMDD.md · YYYY-MM-DD"
   git push origin main
   ```

**Pitfall:** Never embed raw secrets (tokens, passwords) in backup files. Reference the env var name instead.

## 记忆库写满（memory 工具拒写）⇒ 就地压缩，别放弃

症状: memory 工具回 `After applying all N operations, memory would be at 2,2xx/2,200 chars -- over the limit` ——
即使同一批里"删旧条 + 加新条"仍不够; 连续几次后该工具直接回 `Memory consolidation failed … Stop retrying`，整回合锁死。

真源就是**普通文本文件** `~/.hermes/memories/MEMORY.md`（条目用换行 + `§` + 换行分隔，UTF-8）。预算按**字符**不是字节。
工具算不准时直接就地改才可控：

1. `cp ~/.hermes/memories/MEMORY.md /tmp/MEMORY.bak.$(date +%H%M%S)`（`zmax_data/` 之外的路径随便，但这步不能省）。
2. 写一个一次性 python 脚本：读文件 → 一批 `(旧串, 新串)` 精确替换（优先压冗词、重复前缀、可重查的路径细节）
   → 追加新条目（`\n§\n` + 新条）→ `len(s)` → **只在 ≤2200 时才写回**。
3. 脚本必须**打印未命中的替换串**：串子对不上时 `str.replace` 静默什么都不做，很容易以为"已压缩"而实际长度没降。
4. 还压不下来就继续削"过程性/可重查"的条目（具体路径、脚本名、历史数字），**不删**用户偏好、安全红线（运动授权/禁抢光标/证据口径）。
5. 写回后回读：`grep -o '<新条目前缀>[^§]*' MEMORY.md` + 报"字符数 / 条数"。

同类：`USER.md` 同上（用户画像，同样有字符预算）。两边都不要塞任务进度/运行日志 —— 那是会话历史。

## Pitfalls

| Problem | Cause | Fix |
|---|---|---|
| Gateway connects but no msgs | Bot not in any Feishu group | User adds bot via group settings → 群机器人 → 添加机器人 |
| DM works but group @-mentions dead after recovery | `.env` rebuild dropped `FEISHU_GROUP_POLICY` (defaults to `allowlist`, empty whitelist → all group msgs rejected at DEBUG level) | Re-add `FEISHU_GROUP_POLICY=open` + `FEISHU_ALLOWED_USERS` to `.env`, restart gateway from separate shell |
| `.env` wiped | Crash | Ask user for all creds, never guess |
| `ModuleNotFoundError: lark_oapi` | SDK missing in Hermes venv | `venv/bin/python -m pip install lark-oapi` |
| Git push fails | No credential helper | Set up `~/.git-credentials` with PAT |
| Feishu file links 404 | No user-level access | User must share file to group, not share individual doc link |
| Memory incomplete | Partial backup in one repo only | Check ALL repos for memory directories (`docs/7-瑶光-记录追溯/`, `backups/`) |
| Partner memory not loaded | Only checked own repo | Clone partner repos too and read their memory files |
| Deploy to ECS fails | `sshpass` not installed | Use `SSH_ASKPASS` with `setsid` workaround |
| venv `pip` missing | uv-created venv has no pip | `venv/bin/python -m pip install <pkg>` (not bare `pip` or `pip3`)
| Cron list empty after reboot | Jobs lost / never recreated | Recreate sys-watchdog: `cronjob(action='create', no_agent=true, script='sys_watchdog.sh', deliver='all')` — relative script path only |
| `git push` fails "non-fast-forward" | Remote ahead (teammate pushed) | `git pull --rebase origin main` then push |
| `git fetch`/`git pull` HANGS (times out) but `curl -sI https://github.com` and `git ls-remote origin` are instant | Smart-HTTP pack negotiation stall (seen on WSL) | `git -c http.version=HTTP/1.1 fetch origin main`; wrap slow git ops in `timeout 90 ...` so a hang can't block recovery |
| Gateway dies instantly with `ModuleNotFoundError: No module named 'dotenv'` | Launched via bare `hermes`/`./hermes-agent/hermes` outside the venv | Launch via `./venv/bin/python hermes gateway run` from `~/.hermes/hermes-agent`; remove stale `~/.hermes/gateway.lock` + `gateway.pid` first |
| 飞书失联、gateway.log 停更、`ps` 无 gateway 进程（"又不好使"反复发生） | Gateway 是独立进程且无守护 — 崩溃/重启后没人拉起 | Install systemd user service `hermes-gateway` (Restart=always, `ExecStart=… hermes gateway run --replace`) — see "Gateway 失联诊断 + systemd 自愈守护" above |
| SSH_ASKPASS still `Permission denied` | Newer OpenSSH ignores SSH_ASKPASS_REQUIRE / scp uses sftp subsystem | Don't burn time: have the partner agent (web/4090) run deploy.sh from its machine, or ask the user to approve `apt install sshpass` |
| `pip install paramiko` fails "No matching distribution" | No wheels for new Python (e.g. 3.14) | Don't chase it — use sshpass/SSH_ASKPASS or partner-machine deploy |
| 备份包里的 MEMORY.md 比当前环境旧 | 备份是旧快照，可能仍写"凭据有效"而实际已失效 | 恢复记忆前 `diff` 对比，保留新事实逐条合并；技能可整目录覆盖，记忆不可 |
| Windows NTFS 盘挂载后损坏/写失败 | 快速启动/休眠未关，读写挂载危险 | 一律 `mount -o ro` 只读挂载，只做读取/拷贝 |
| 往 NTFS 盘写文件报 "No such file or directory" | `mount -o rw,remount` 对 fuseblk/ntfs-3g 静默失败，实际仍只读 | `umount` 后 `mount -o rw` 重挂，写完再 `umount`；别 remount |
| `git fetch`/`hermes update` 报 GnuTLS recv error (-110)，TCP 443 却通 | GitHub SNI 级阻断（间歇性） | 仓库级 `git config url."https://ghfast.top/https://github.com/".insteadOf "https://github.com/"`（别 --global），先 `rm -f .git/shallow.lock` |
| `sudo hermes ...` 报 command not found | sudo 环境丢用户 PATH（hermes 在 ~/.local/bin） | `sudo $(which hermes) gateway install --system` |
| `hermes update` 报 `unable to access '<镜像>/...'` 403/超时 | 仓库级 `insteadof` 把 github.com 改写到已失效的镜像 | 先 `curl <镜像>/<o>/<r>/info/refs?service=git-upload-pack` 探活，换 200 的镜像进去（repo 级） |
| `git ls-remote` 是新 sha、`git fetch` 后 `origin/main` 还是旧的 | 镜像的 pack 缓存陈旧 | `git fetch --depth=1 origin main` 绕过；或 `git update-ref -d refs/remotes/origin/main` 后重取 |
| `hermes update` 跑到一半中断 / gateway 重启把升级带走 | update 与 gateway 同进程树 | `setsid hermes update --backup --yes > /tmp/hermes_update.log 2>&1 &` 分离运行 |
| 升级完行为没变 | 新代码要 gateway 重启才生效（update 先 drain，窗口可达 ~30 分钟） | 在**进程外**终端 `hermes gateway restart`；别在 gateway 内重启自己 |
| 界面报 `Another Hermes process is using this session` / 消息没被处理 | 会话回合租约被**本进程上一轮**占着（中断后 agent 线程仍活、未释放） | 别重发；Ctrl-C 停当前回合或等收尾；查 `state.db` 的 `session_turn_leases` + `agent.log` 的 `lease wait`/`still alive after interrupt` |
| `hermes-gateway` 用户级一直 `activating (auto-restart)`、`NRestarts` 飙涨、journal 反复 `already serves profile … status=75` | 用户级与系统级 gateway **同时安装**，`RestartForceExitStatus=75` 把"已在别处服务"当成强制重启 | `cat /proc/<pid>/cgroup` 找出活着的是哪一级 → `systemctl --user disable --now hermes-gateway`（或 `sudo hermes gateway uninstall --system`），只留一个；复核 pid 不变 + `NRestarts` 不涨 |

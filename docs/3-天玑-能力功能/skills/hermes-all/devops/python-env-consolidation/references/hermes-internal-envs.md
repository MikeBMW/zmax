# Hermes 内部 Python 环境：角色、判活、能否合并

Hermes 安装下可能同时看到 3 个“环境”，其实角色不同：

| 路径 | 体积量级 | 角色 | 能否去 |
|---|---|---|---|
| `~/.hermes/hermes-agent/venv` | 0.4G | 旧版 `hermes gateway install` 写进 systemd 的启动入口。新版 Hermes 启动后会 re-exec 到托管 `tools/python-<ver>` + `hermes_bootstrap`，**不加载**它的 site-packages（lsof 验证） | 可移除，但必须先改 service unit |
| `~/.hermes/installs/<KEY>/environments/<hash>/venv` | 约 0.5G，200+ 包 | 真正在跑的依赖环境。gateway 与 CLI 会话的 `lsof` 都命中这里的 `site-packages` | 必须留 |
| `~/.hermes/installs/<KEY>/pm-runtime/generations/<gen>` | 只有几 M（packaging / ruamel.yaml / tomli_w / truststore / virtualenv） | Hermes 自带包管理器 `hermes pm` 的最小 bootstrap 运行时，用来建/修依赖环境；平时不加载，VSCode 也不列为环境 | 不要合，体积可忽略 |

补充：`~/.hermes/tools/python-<ver>.../bin/python3` 是托管底座（不是 venv），上面两个 py3.14 环境都靠它。

## 判活命令
- `lsof -p <gateway pid> | grep -oE '/home/ubuntu/\.hermes/[^ ]*site-packages' | sort -u`：真依赖环境只显示 `environments/<hash>/venv/...`。
- `cat ~/.hermes/gateway.pid` 拿 pid；`tr '\0' ' ' < /proc/<pid>/cmdline` 看是否已是 `tools/python-... -I -c ... hermes_bootstrap` 形式（说明旧 venv 只是名义入口）。
- `~/.hermes/hermes-agent/.hermes/bin/hermes --print-runtime-command gateway run` 打印当前正式启动命令（不含 venv）。

## 安全移除旧 `hermes-agent/venv`
1. 用 Hermes 自己的生成器写出当前应然的 unit（不手写）：
   ```
   tools_py=$(ls -d ~/.hermes/tools/python-3.14.7*/bin/python3 | head -1)
   $tools_py -I -c "import sys,os; sys.path.insert(0,'/home/ubuntu/.hermes/hermes-agent'); os.environ['HERMES_HOME']='/home/ubuntu/.hermes'; import hermes_bootstrap; from hermes_cli.gateway import generate_systemd_unit; print(generate_systemd_unit(system=True, run_as_user='ubuntu'))"
   ```
   确认输出 `ExecStart=".../.hermes/bin/hermes" "gateway" "run"`，不含 `hermes-agent/venv`。
2. `cp -a /etc/systemd/system/hermes-gateway.service <隔离目录>/hermes-gateway.service.bak`，再用 `sudo tee` 写新 unit，`sudo systemctl daemon-reload`，`systemctl cat hermes-gateway.service | head` 回读确认。
3. 先不改动运行中的 gateway：`systemctl show hermes-gateway -p ExecMainPID --value` 记下 pid。`hermes --version` 应正常。
4. `mv ~/.hermes/hermes-agent/venv <隔离目录>/hermes-agent-venv`；再跑 `hermes --version`、`hermes gateway status`，确认 `is-active`、pid 没变、`systemctl --failed` = 0。
5. 新 unit 在下次 gateway 重启/开机时生效；生效路径就是当前运行进程实际走的那条命令，风险低。不要为了“验证”去重启 gateway。

## 其它环境检查点
- `grep -rln 'hermes-agent/venv' /etc/systemd/system ~/.hermes ~/.bashrc ~/.profile /usr/local/bin/*.sh`：确认除了 unit 没别的引用。
- `systemctl cat <unit>` 里的 `Drop-In:` 目录可能是空的；`*.wants/*.service` 是软链，改 unit 只碰真实文件。
- 结论：Hermes 可合到 2 个（真依赖环境 + pm bootstrap），面板上只占 1 行；无法合到 1 个。

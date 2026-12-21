# Hermes 自身的 Python 环境 (三层 + 底座)

一个 Hermes 安装 (`~/.hermes/`) 有 3 个 Python 条目, 不是重复副本:

| 层 | 路径 | 体量 | 作用 / 证据 |
|---|---|---|---|
| 底座解释器 | `~/.hermes/tools/python-3.14.7+<build>-linux-x64` | ~1.1G | Hermes 管理的 CPython; 是下面两个 venv 的 `home`; 自身不含 Hermes 依赖 |
| 依赖 venv | `~/.hermes/installs/<INSTALL_KEY>/environments/<hash>/venv` | ~489M, 238 包 | hermes pm 按 pyproject/uv.lock + 启用的 extras/插件解析出的真依赖环境; `facts.json` 的 `packages.venv.environment` 指向它; gateway 与 CLI 实际加载它的 site-packages (`lsof -p <pid>` 可证)。装插件/extra 或 `hermes update` 改依赖 → 新建 generation 目录并切换 |
| PM 施工运行时 | `~/.hermes/installs/<INSTALL_KEY>/pm-runtime/generations/<gen>` | ~3M, 5 包 | packaging / ruamel.yaml / tomli_w / truststore (+virtualenv); `pm/runtime.py` 原话 "The dependency manager's runtime, independent of the application graph"; 只供 `hermes pm` 建/修依赖环境, 刻意不在依赖环境里 (否则依赖环境坏时没法修) |

- **不能合并成 1 个**: 底座是解释器、依赖 venv 是薄壳、pm runtime 是起子。想只剩一个只能改成从源码自建 venv 手工维护 (升级/装插件全手工), 不建议。
- 用户问「我就一个 hermes 搞出那么多干啥」: 用上表一句话答 —— 1 个解释器 + 1 个依赖 venv + 1 个 3M 工具壳, 没有重复; VSCode 面板占 3 行只因它把底座和 venv 都列出。

## 清掉旧版遗留 `~/.hermes/hermes-agent/venv` (py3.11, ~433M)

只被旧 `hermes-gateway.service` 的 ExecStart/ExecStopPost 引用; 进程起来后会 exec 成 tools python, lsof 显示没加载它的 site-packages ⇒ 是当年老安装的启动入口, 可清但**必须同时重写 unit**。

1. 用 Hermes 自己的生成器产出当前版本 unit (不要手写):
   ```bash
   cd ~/.hermes && ~/.hermes/tools/python-3.14.7*/bin/python3 -I -c "
   import sys, os
   sys.path.insert(0, '/home/ubuntu/.hermes/hermes-agent')
   os.environ['HERMES_HOME'] = '/home/ubuntu/.hermes'
   import hermes_bootstrap
   from hermes_cli.gateway import generate_systemd_unit
   print(generate_systemd_unit(system=True, run_as_user='ubuntu'))"
   ```
   产出 `ExecStart="/home/ubuntu/.hermes/hermes-agent/.hermes/bin/hermes" "gateway" "run"` 形式 (不指 venv); 该 launcher 内部 exec `tools/python-3.14.7`。
2. 备份旧 `/etc/systemd/system/hermes-gateway.service` 到隔离目录 → `sudo tee` 写入新 unit → `sudo systemctl daemon-reload`; 确认 `systemctl cat hermes-gateway` 的 ExecStart 不再含 `hermes-agent/venv`、drop-in 目录为空。
3. **不重启 gateway** (重启须用户点名)。运行中进程要等下次重启才走新入口, 而新 ExecStart 就是当前进程实际在跑的 launcher ⇒ 低风险。
4. `mv` 走 venv。验证: `~/.hermes/hermes-agent/.hermes/bin/hermes --version` 正常、`hermes gateway status` 仍 active 且 MainPID 未变、`systemctl --failed` 0; `grep -rn 'hermes-agent/venv' /etc/systemd/system ~/.hermes/*.yaml ~/.hermes/*.json` 为空。

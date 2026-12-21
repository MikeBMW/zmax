---
name: python-env-consolidation
description: "Use when 清理/合并本机 Python 虚拟环境到最少（判活·隔离·改路径·服务验证·Hermes 内部环境）。"
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [python, venv, uv, cleanup, systemd, path-rewrite, hermes-internal]
    related_skills: [linux-host-maintenance, hermes-agent, hermes-crash-recovery, systemd-boot-services]
---

# Python 环境清理 / 合并到最少（先证据，再动手）

用户说「环境怎么那么多 / 没用的删掉 / 只留这俩，其它合并进来」时按此流程。

## When to Use
- 用户抱怨本机 Python 环境太多，要清理/删除/合并到只剩少数几个。
- 要确认某个 venv 是否还在被服务或进程使用，再决定删或移。
- 要把一套脚本/服务的 venv 路径从旧环境改到合并后的主环境。

## 0. 铁律
- 一律 `mv` 到隔离目录 `/home/ubuntu/_cleanup_<YYYYMMDD>_pyenvs/`，不 `rm`，可还原。
- 改任何文件前先备份（原文件或备份目录）；改完回读一行确认。
- 重启服务只点名叫醒的那些（`systemctl restart <name>`）；禁止重启 Hermes gateway / GUI 等非点名服务。
- 结论先人话后数据；面板行数要拆开讲（venv 数 ≠ 面板行数，uv 底座/系统 python/Hermes 内部都占行）。

## 1. 盘点（谁在用 = 证据）
1. 找全部环境：`find /home/ubuntu/<repo> /home/ubuntu/.hermes -name pyvenv.cfg -not -path '*/lib/*'`；`du -sh` 每个。看 `pyvenv.cfg` 的 `home =` 得到 uv 底座版本（uv 底座是 venv 的根，对应 venv 还在就不能删底座）。
2. 判活三问，任一为真 = 留：
   - 有活进程真的加载它的包：`lsof -p <pid> | grep -oE '.*site-packages' | sort -u` —— **只有 lsof 才是铁证**，进程 argv/env 里出现 venv 不等于在加载它包。
   - `grep -rn "venvs/xxx" /etc/systemd/system/*.service` 有 ExecStart 引用。
   - 仓库代码/脚本引用（grep 限定 `tools/ server/ services/ *.py *.sh`，全仓 grep 会超时）。
3. 没进程/没引用/只有 pip（空壳 stub）→ 直接移入隔离目录。
4. `uv python list` 看 uv 底座；确认没有 venv 依赖某版本后 `uv python uninstall 3.12` 会连带删掉该底座与别名。

## 2. 合并到主环境（代替“删掉”）
- `python -m pkg...` 类命令（如 `-m lerobot.scripts.lerobot_train`）要求包可 import：在目标 venv 的 `lib/pythonX.Y/site-packages/` 写一个 `<name>.pth` 文件（一行 src 绝对路径），比 editable 安装稳、不发网络、不产生 egg-info。写完 `python -c "import pkg; print(pkg.__file__)"` 验证。
- 补装依赖：`uv pip install --python <target>/bin/python --no-deps <pkg==ver>`（走 uv cache，快）。注意不要随意装会改 numpy/opencv 版本的包。
- gsplat/3DGS 类要 JIT 编译 CUDA 扩展的环境：
  - 必须 `CUDA_HOME=<repo>/toolchains/cuda-shim`、`CC=$S/bin/gcc CXX=$S/bin/g++ CUDAHOSTCXX=$S/bin/g++`（系统可能没有 g++，必须用 shim 里的）、`PATH=<target>/bin:$S/bin:$PATH`（`ninja` 装在目标 venv 里才找得到）、`TORCH_CUDA_ARCH_LIST` 匹配 GPU。
  - 首次编译约 1 分钟级，产物缓存 `~/.cache/torch_extensions/py<XY>_cu<...>/`；用最小 rasterization 冒烟验证真能出图（不只是 `import` 成功）。
  - 冒烟时 sh 颜色维度：`sh_degree=None` 传 colors `(N,3)`；`sh_degree=0` 要 `(N,1,3)`，否则 assert。
- 合并后先跑旧服务入口冒烟（`--help`、短跑几秒、curl 端口），再移走旧 env。

## 3. 改路径（最容易翻车的一步）
- **用显式 (old, new) 配对替换**，不要用 `root.replace('/venvs', '')` 这类推导新根——会拼出 `/home/ubuntu/zmax/bin/python` 这种坏路径。
- 覆盖变体：绝对路径、`~/zmax/...`、`./venvs/...`、裸 `venvs/...`；长模式先替。
- 先备份再替换，逐文件统计改动数；替换后用一条 grep 反向确认没有残留 `venvs/xxx` 与坏路径（`/zmax/bin/python`）。
- **systemd `*.wants/*.service` 是符号链接**：直接写会穿透改到真实 unit，导致随后给真实 unit 做的“备份”已经是坏的。只改 `/etc/systemd/system/` 下的真实 unit 文件；`daemon-reload` 后再 `grep ExecStart` 确认。
- 仓库文档/技能里的路径也要顺手改（`~/.hermes/skills`），否则下次会话照旧路径跑不通。

## 4. 验证清单
- `systemctl daemon-reload` → 重启点名的服务 → `systemctl is-active`；对应端口 `ss -ltnp`、HTTP 200；`systemctl --failed --no-legend | wc -l` = 0。
- 编辑器：VSCode 的环境列表缓存在 workspaceStorage 的 `state.vscdb`（`ms-python.vscode-python-envs:uv:UV_ENVIRONMENTS`），不 Reload 就是旧的；让用户 Ctrl+Shift+P → Reload Window。
- 发现与本次无关的既有故障（如 unit 因端口被占无限重启，看 `systemctl status` restart counter）如实说明“与本次无关”，别算到自己头上。

## 5. Hermes 内部环境（保留哪些、能合到什么程度）
详见 `references/hermes-internal-envs.md`（3 个环境的角色、lsof 判活、用 `generate_systemd_unit` 重写 gateway unit 后安全移除旧 venv、pm bootstrap 不能合）。

## 6. 不要合并的情况
- 版本钉死做同源数值验证的环境（如 AOI：numpy 1.26.4 / opencv 4.10.0.84，用主环境跑离线校验 17 PASS/2 FAIL）→ 保留并说明“合了会亏这几条版本判据”；要删等用户点名。
- Hermes 自带包管理器的 bootstrap 运行时（体积很小，设计上必须在依赖环境之外）。

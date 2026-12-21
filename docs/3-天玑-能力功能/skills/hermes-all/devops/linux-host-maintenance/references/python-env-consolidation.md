# Python 环境清理 / 合并 (Linux 工位机)

用户说「python 环境太多 / 没用的都删掉 / 除了这两个都合并到 X」。口径与步骤。

## 口径
- 一律 `mv` 到隔离目录(如 `/home/ubuntu/_cleanup_<date>_pyenvs`), 不 `rm` —— 用户要可还原; 报告里给目录路径和释放体积。
- 先判有没有人用再动: 进程 `ps -eo pid,args`, systemd `grep -rl <venv路径> /etc/systemd/system/`, 仓库代码 `grep -rl <venv路径> tools server services *.py *.sh`, 技能库 `~/.hermes/skills`。
- 计数口径: `find ~/zmax ~/.hermes -name pyvenv.cfg -not -path "*/lib/*"` 数 venv; base 解释器(uv `~/.local/share/uv/python/…`、`/usr/bin/python3`、`~/.hermes/tools/python-*`) 另算 —— venv 的 `pyvenv.cfg` `home` 就是它的 base, base 删了 venv 坏。VSCode 面板把 base 和 venv 都列一行, 回答「还有 N 个」必须按这个口径报。
- 用户嫌乱时会说「表达太乱 / 用汉字写出来 / 一目了然」⇒ 用**分组树形 + 汉字**: 「Z-MAX 状态空间」/「Hermes」两组, 每个底座下挂它的 venv, 一行说清职责与体积; 不要中英混排长表格。同一 venv 若在 `~` 下是指向真身的软链, `du -sh` 要量目标, 软件链上会显示 0。
- 「还能删哪个」逐项回: 谁在用 · 删的后果 · 能否一条命令重建。没被服务/进程钉死前不要建议删在用环境。

## 步骤
1. 枚举: 上面的 find + `du -sh` 体积 + 每个 cfg 的 `grep -E "home|version"`。分「在用 / 空壳(pyvenv.cfg 但 site-packages 空) / 有编译链价值但无人用」。
2. 验证目标 env 真能接活(合并前必做, 否则一删就断):
   - `timeout 8 <target>/bin/python tools/<入口>.py --help`; 常驻服务用临时端口起一次再 curl `/status` 然后停掉。
   - `python -m pkg…` 报 No module 是因为包没装: 向 `<target>/lib/pythonX.Y/site-packages/` 写一个 `zmax_src.pth`, 内容一行 `/home/ubuntu/zmax/src`(路径用 `site.getsitepackages()[0]` 定位)。比 editable install 轻、不动仓库。
   - CUDA 扩展(3DGS/gsplat 这类)要**真编一次真调一次**才能说能合并: `uv pip install --python <target>/bin/python --no-deps gsplat==1.5.3 jaxtyping plyfile ninja`, 然后 env 里 `CUDA_HOME=<repo>/toolchains/cuda-shim`, `PATH=<target>/bin:$CUDA_HOME/bin:$PATH`(ninja 在 venv bin), `CC=$CUDA_HOME/bin/gcc CXX=$CUDA_HOME/bin/g++ CUDAHOSTCXX=$CUDA_HOME/bin/g++`, `TORCH_CUDA_ARCH_LIST=8.6`; 跑一次 `gsplat.rasterization` 小张量证明出图。本机系统没有 g++/c++ —— 不设 CC/CXX 会报 `c++ not found`; 首次 JIT 编译 ~1 分钟, 缓存 `~/.cache/torch_extensions`。
3. 改路径引用: systemd 单元 + 仓库代码 + 技能文件里的旧 venv 路径全部改指目标 env。
   - 新路径用 `<venv_parent>/<target_name>` 拼, **不要** `root.replace('/venvs','')` 之类字符串裁剪 —— 会把 `venvs/lerobot-venv` 改写成 `<parent>/bin/python` 这种不存在的路径。
   - 备份/改动时**跳过 systemd 的 `*.wants/*.service` 软链**, 只改 `/etc/systemd/system/` 下的真单元文件; 先改软链会把真文件内容污染, 备份也跟着脏。
   - 60+ 文件别逐个手改: 一次性 python 脚本(读→replace→写回, 备份到 `path_replace_bak_<ts>/`), 改完回读: 旧路径残留 grep = 0 + `git diff --stat` 核对文件数。
4. 切换: `sudo systemctl daemon-reload` → **只 restart 受影响的在跑服务(逐个点名)** → `systemctl is-active …` + `systemctl --failed --no-legend | wc -l` 应 0 → 端口/页面 curl 复核 → `ps -eo pid,args | grep <script>` 确认进程用的是新 python。
5. 隔离: `mv <old-venv> $Q/<name>`, 移走后再冒烟一次(确认没有残留 import 靠旧 site-packages)。
6. 清 uv 底座: `uv python list`; 确认没有任何 venv 再引用该版本后 `uv python uninstall <X.Y>`(同时删 base 和 `~/.local/bin/pythonX.Y` 软链)。残留的 `~/.local/bin/python3.12` 死软链会让 VSCode 面板继续多一行。

## 坑
- 有唯一数值栈的 env 不要合并: `.venv-aoi310` 钉死 numpy 1.26.4 / opencv 4.10.0.84(AOI 离线校验 `verify_aoi_offline` 在目标 env 下 17 PASS / 2 FAIL 就是这两条版本判据)。真删时要给重建命令: 无服务/进程/定时任务引用时可直接 `mv` 隔离, 代价是旁路 AOI 镜像(20082/20083)与同源自检跑不了, 重建一条 `uv pip install --python .venv-aoi310/bin/python numpy==1.26.4 opencv-python==4.10.0.84 flask`(uv 3.10 底座若还在)。
- 重启后若有服务 `activating` 循环: `journalctl -u <unit> -n 12` 看 restart counter 和退出码; 常见根因是端口被另一个服务占(`ss -ltnp | grep :<port>`) —— 若 counter 早已上千, 说明是既有问题, 报告里说明与本改动无关。
- 技能文件里也有旧 venv 路径的命令示例: 一起改, 否则下次会话照旧路径执行直接找不到解释器。
- 服务用 systemd `Environment=PYTHONPATH=...` 或 `.pth` 决定 `import lerobot` 之类; 换 env 后要看 unit 里的 PYTHONPATH/PATH 是否还指向旧路径。
- VSCode 解释器面板的刷新与计数口径见 `vscode-host-workspace-config` 的「解释器选没选 & 设置作用域报错」节(Clear Cache and Reload Window、pyvenv.cfg `uv =` 行决定显示名、VSCode 继承启动 shell 的 PATH)。

## Hermes 自己的 Python (三层, 不手工改路径)
用户问「我就一个 Hermes, 搞出那么多干啥 / 能合并吗」时的解释口径:
- ① `~/.hermes/tools/python-3.14.7+…`(约 1.1G): 托管底座解释器(工具商店, 自带随包库), 不是 venv, 是 ②③ 的 `home=` 目标, 也是 `hermes` CLI 启动器(`~/.hermes/hermes-agent/.hermes/bin/hermes`)实际 exec 的 python。
- ② `~/.hermes/installs/<install_key>/environments/<hash>/venv`(约 490M, 200+ 包): 真正被加载的依赖环境 —— `lsof -p <gateway pid> | grep site-packages` 能直接证明; `facts.json` 的 `packages.venv.environment` 指向它; 插件/extras/update 变依赖时新建 generation 目录并切换。
- ③ `…/pm-runtime/generations/<hash>`(约 3M, 只有 packaging/ruamel.yaml/tomli_w/truststore): Hermes 包管理器(pm)的 bootstrap 运行时(`pm/runtime.py`: the dependency manager's runtime, independent of the application graph), 刻意不 import 应用依赖, 以便 ② 坏/重建时还能干活 ⇒ 不可合并, 删了 pm 装包/修复会断。
- 旧 `~/.hermes/hermes-agent/venv`(旧机器 `/home/xspace/...` 迁来的 3.11 venv, 几百 M): 是早期 `hermes gateway install` 写进 `hermes-gateway.service` 的启动入口; 进程其实启动即 re-exec 到托管 python(lsof 不加载它的 site-packages) —— 真冗余。清除法**不手写 unit**, 用 Hermes 自己的生成器重写再 `daemon-reload`:
  ```bash
  PY=$(ls -d ~/.hermes/tools/python-3.14.7*/bin/python3 | head -1)
  $PY -I -c "import sys,os;sys.path.insert(0,'$HOME/.hermes/hermes-agent');os.environ['HERMES_HOME']='$HOME/.hermes';import hermes_bootstrap;from hermes_cli.gateway import generate_systemd_unit;print(generate_systemd_unit(system=True, run_as_user='ubuntu'))" | sudo tee /etc/systemd/system/hermes-gateway.service >/dev/null
  sudo systemctl daemon-reload
  ```
  新 ExecStart 指 `~/.hermes/hermes-agent/.hermes/bin/hermes gateway run`(不依赖 venv)。**不重启正在用的 gateway**(用户没点名就别重启): `hermes --version`、`systemctl is-active`、`systemctl cat` 自证新旧入口, 旧 venv `mv` 隔离; 下次重启自然走新入口。
- 禁止手改 `facts.json` 或重命名 `environments/<hash>`、`generations/<hash>` 目录(pm 按记录路径校验)。

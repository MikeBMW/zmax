# 合并/清理本机 Python 环境 (多 venv → 单主 venv)

适用: 用户说「python 环境怎么那么多 / 没用的都删掉 / 除了这两个其它的合并到 <主 venv>」, 或 VSCode 解释器列表太长。
本机现状口径: 唯一主环境 = `gui-venv311`(软链 `external/lerobot-smolvla-lew/gui-venv311`, py3.11.15);
`external/INTACT-JEPA/.venv`(py3.10) 与 `.venv-aoi310` 独立保留; 原 `venvs/{gs,lerobot,dds,colmap,yolo}-venv` 已并入主环境。

## 铁律
- **只隔离不 rm**: 一律 `mv` 到 `/home/ubuntu/_cleanup_<date>_pyenvs/`, 回复里给回滚方式与释放体积(实测一次 ~17G)。
- **绝不动**: Hermes 自己的 env(`~/.hermes/hermes-agent/venv`、`~/.hermes/installs/*/environments/*/venv`、`pm-runtime/*/venv`, gateway 在用);
  用户点名保留的两个; 仍在被任何保留 venv 使用的 uv 底座 Python; `toolchains/cuda-shim` 与 `venvs/cuda-nvcc-env`(conda 目录, 没有 python, 是唯一 nvcc 12.4 编译链)。
- **判"能不能删"靠实证, 不靠名字**: `pyvenv.cfg` 清点 → 进程(`ps -eo args`) → systemd `ExecStart` → grep 代码 → **拿真入口试跑**(`--help` / 短时运行), 只 import 不算。
- 顺序固定: 先改引用并重启/验证服务, **最后**才搬目录; 搬完再复核 `systemctl --failed`、被重启单元 `is-active`、监听端口、健康端点。

## 合并进 gui-venv311 的做法
1. **源码注入的包用 `.pth`, 不用 pip install -e**: 往 `site.getsitepackages()[0]` 写 `zmax_src.pth`(一行 `/home/ubuntu/zmax/src`) ⇒
   `python -m lerobot.scripts.lerobot_train` 可用; 不产生仓库里的 egg-info, `git status` 保持干净。
2. **重依赖用 `uv pip install --python <venv>/bin/python --no-deps <pkg>`**: 避免 pip 解析把 torch/nvidia-* 降级; 缺的纯 python 伴包手工补。
   先核主环境已有什么(`pip list | grep -iE ...`): cyclonedds / ultralytics / draccus / gymnasium 本机主环境都已有, 对应 venv 可直接并。
3. **gsplat CUDA 扩展**: 装完必须实际跑一次 `gsplat.rasterization`(小张量, sh_degree=0 时 colors 要 `(N,1,3)`)才算过 —— import 成功不代表算得动。
   JIT 编译环境: `PATH=<venv>/bin:<cuda-shim>/bin:$PATH`(ninja 在 venv/bin) + `CC/CXX/CUDAHOSTCXX=<cuda-shim>/bin/g++`(本机无系统 g++/c++, 缺了报 `c++: not found`) +
   `CUDA_HOME=<cuda-shim>` + `TORCH_CUDA_ARCH_LIST=8.9`; 首次约 70 s, 之后缓存在 `~/.cache/torch_extensions/py311_cu128`。
4. **数值栈钉版本的 env 不硬并**: `.venv-aoi310` 钉 numpy 1.26.4 / opencv 4.10.0.84, 主环境是 numpy 2.x / opencv 5 ⇒ 实跑 `verify_aoi_offline.py` 17 PASS / 2 FAIL(就这两条版本判据)。
   保留它并把这个对照写进回复, 让用户决定; 别悄悄删。
5. 跑得动的 venv 先迁服务再搬目录: 改 unit → `daemon-reload` → `restart` → 核 `is-active` + 端口 + 日志里无 ImportError + `ps` 的 argv 已是新解释器。
6. 全清了某个底座版本的所有 venv 后再 `uv python uninstall 3.12`(同时删 uv 的下载目录与 alias), `uv python list` 复核。

## 批量改路径 (仓库 + /etc/systemd/system + ~/.hermes/skills 一起)
- 🔴 **替换表写死完整 token → 目标路径, 绝不用 `root.replace('/venvs','')` 这类推导** —— 本次由此把 74 个文件写成 `/home/ubuntu/zmax/bin/python`(不存在), 3 个 unit 重启直接起不来。
  正确映射: `/home/ubuntu/zmax/venvs/<name>` → `/home/ubuntu/zmax/gui-venv311` · `~/zmax/venvs/<name>` → `~/zmax/gui-venv311` · 裸 `venvs/<name>` → `gui-venv311`。
- 写前 `shutil.copy2` 备份到清理目录; 写后两条断言: ① grep 不到坏 token(`<root>/bin/python` 这类); ② 每个被换进去的 python 路径 `os.access(..., os.X_OK)`。
- 🔴 **`/etc/systemd/system/multi-user.target.wants/*.service` 是指向真 unit 的软链**: 把它和真 unit 都放进替换列表时, 第一次写入经软链改了真文件,
  轮到真 unit 时"备份"到的已是改坏的内容 ⇒ 没有原始备份可恢复。文件列表一律跳过 `os.path.islink()`; 已经改坏就按正确映射再替换一次坏 token。
- 服务脚本里 `PY = os.path.join(os.path.dirname(os.path.dirname(sys.executable)), ...)` 这类跟随解释器的写法不用改; 只改字面量路径。
- 技能正文里的旧 venv 路径/命令同样要改(`grep -rl` ~/.hermes/skills), 否则下次会话照着死路径干活。
- `systemctl --failed` 为 0 不代表没事: `auto-restart` 循环里的 unit 不算 failed, 用 `systemctl list-units --state=activating` + `systemctl show <u> -p NRestarts --value` 查(
  本机 zmax-gs-train 长期重启循环 = 8804 被 zmax-se3-geom 占着, 与清理无关, 要如实说明不是本次引入)。
- 环境列表在 VSCode 里是缓存(`state.vscdb` 的 `UV_ENVIRONMENTS` / `lastKnownActiveInterpreter`): 让用户 Reload Window, 不要手改 DB(细节见 `vscode-host-workspace-config`)。

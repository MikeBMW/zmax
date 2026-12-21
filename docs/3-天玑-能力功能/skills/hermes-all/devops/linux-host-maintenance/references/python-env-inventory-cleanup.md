# Python 环境盘点与清理 (工位机 · 有证据才删)

触发：用户说「python 的环境怎么那么多 / 没用的都删掉 / 清理一下」——先盘点给大小与在役证明，再移走空壳/零引用的，无在用证据的 venv 绝不动。

## 1. 盘点（大小/日期一起出）

```bash
find /home/ubuntu -maxdepth 4 -name pyvenv.cfg 2>/dev/null | while read f; do d=$(dirname "$f"); \
  printf "%-65s %6s %s\n" "$d" "$(du -sh --apparent-size "$d" 2>/dev/null | cut -f1)" "$(stat -c %y "$d" | cut -d. -f1)"; done
ls -d /home/ubuntu/.local/share/uv/python/*            # uv 基建 Python
```

- 软链要跟：`gui-venv311` 这类是指向 `external/...` 的软链，`du -sh <symlink>` 不带斜杠不会跟；量大小用 `du -sh $(readlink -f $d)`。
- conda 工具链（如 `venvs/cuda-nvcc-env`）没有 `pyvenv.cfg`，看 `conda-meta/` 与 `bin/`；`bin/python` 不存在的不算「解释器」列表项。
- 🔴 **`-maxdepth 4` 会漏掉一半**：实测仓库里 `external/INTACT-JEPA/.venv`、`external/lerobot-smolvla-lew/{gui-venv311,.venv,yolo-venv}`、`zmax_data/aoi_v4/.venv-test` 的 `pyvenv.cfg` 都在第 5 层，`~/.hermes/installs/*/environments/*/venv` 更深 —— 漏报就会和用户数出来的个数对不上。用不限深度 + 剪包目录 + 加超时：`timeout 120 find /home/ubuntu /home/ubuntu/.hermes -name pyvenv.cfg -not -path "*/lib/*" -not -path "*/node_modules/*" 2>/dev/null | sort`（zmax 这类大仓不加 `timeout` 可能卡住）。
- 回复里分清三类数目：venv（`pyvenv.cfg` 个数，含 Hermes 内部 3 个）· uv 基建 Python（3.10/3.11/3.12 各一）· 系统 `/usr/bin/python3`；用户问「现在有 12 个环境对不对」时先按这个口径实跑一遍再答，别只凭旧缓存列表。

## 2. 「还在不在用」四路取证（缺一不可）

1. **进程**：`ps -eo pid,args | grep -oE "/[^ ]*(venv|python)[^ ]*bin/python[0-9.]*" | sort | uniq -c | sort -rn`；疑似的再用 `tr '\0' ' ' < /proc/<pid>/cmdline` / `readlink -f /proc/<pid>/exe`。
2. **systemd 单元**：遍历 `/etc/systemd/system/*.service` 与 `~/.config/systemd/user/*.service` 的 `ExecStart=`，配 `systemctl is-active` / `is-enabled`。
3. **仓库引用**：`grep -rln "<venv 路径>" tools/ server/ *.py 2>/dev/null`（**限定目录/文件类型** —— 在 zmax 这类大仓里 `grep -rln` 全仓会 >180s 超时）。搜名字时注意假阳性：slam 里 `--source colmap` 只是数据源名，不等于用 `colmap-venv`。
4. **crontab / ~/bin / autostart**。

## 3. 判定与取舍

| 对象 | 判定 |
|---|---|
| 空壳 venv（几十~100KB，`bin/` 只有 activate*，`site-packages` 无包；uv 建一半的 `.venv` 常见） | 删（移走） |
| 有包但全仓零调用（实测只装 pycolmap+numpy、无任何脚本 import 的 colmap-venv） | 删（移走） |
| 主 venv（gui-venv311 类：几十个进程 + 多条 systemd 引用） | 留 |
| 按需拉起的大 venv（gs-venv 6~7G：某个服务代码里 spawn 它跑工具） | 留 |
| conda 编译工具链（cuda-nvcc-env，系统没有别的 nvcc） | 留，删了重编 CUDA 要重装 |
| Hermes 自己的环境（`~/.hermes/hermes-agent/venv` 被 gateway 用；`~/.hermes/installs/*/environments/*/venv` 是 Hermes 内部托管） | 不动 |
| 系统 `/usr/bin/python3` | 不动 |

**uv 基建 Python 不能单删**：每个 venv 的 `pyvenv.cfg` 里 `home =` 指向某个 `cpython-3.x.y` 基建。三个版本并存通常各有 venv 供底（如 3.11→主 venv、3.12→lerobot/gs、3.10→aoi 栈），删了对应 venv 就废。删任何 uv Python 前先读全部保留 venv 的 `pyvenv.cfg`。

## 4. 删除姿势：移到 quarantine，不直接 rm

```bash
Q=/home/ubuntu/_cleanup_$(date +%Y%m%d)_pyenvs; mkdir -p "$Q"
mv /home/ubuntu/zmax/.venv "$Q/venv_stub" && mv ... && du -sh "$Q"
```

- `~/zmax_quarantine` 可能是 `root:root` 不可写（`mkdir` 直接 Permission denied）—— 用 `~/_cleanup_<日期>_<主题>/`。
- 移走即从解释器列表消失，又能回滚；回复里报路径+总大小「确认无误后可以 rm」。
- 删完核对 `systemctl --failed --no-legend | wc -l` = 0 且关键 unit 仍 active。

## 5. VSCode 环境列表不刷新

列表来自 Python Environments 扩展缓存（`~/.config/Code/User/workspaceStorage/<hash>/state.vscdb` 的 `ms-python.vscode-python-envs` 里的 `UV_ENVIRONMENTS`），被删的 venv 会残留在里面；它不在 watcher 监听范围。⇒ 让用户 `Ctrl+Shift+P → Reload Window`（或在环境面板右键刷新）。**不要手改 state.vscdb**（窗口正在跑，重载后扩展自己会重扫）。

## 6. 回复口径

给两张表：删了什么（路径 · 大小 · 为什么没用）和保留了什么（路径 · 大小 · 在用的证据：进程数/systemd/脚本引用）。只报「已删」不算交付。

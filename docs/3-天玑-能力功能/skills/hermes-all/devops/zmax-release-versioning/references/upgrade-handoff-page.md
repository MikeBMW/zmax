# 跨端升级交接页（在目标机的 8888 静态服务上留自助升级入口）

场景：本机要关机/换端，另一台机器（Windows 控制台、550C、对方产线机）要升到新版本。
升级所需的一切发布在**那台机器自己**的 8888 静态服务上，让对端在完全没有本机的情况下自助升级。

## 1. 产物结构（由脚本现算生成，不手写）

`tools/make_update_bundle.py` → `deploy/update/v<ver>/`：

| 文件 | 内容 |
|---|---|
| `index.html` | 人看的说明页：版本/提交/清单/下载/步骤/校验/回滚/红线 六段 |
| `manifest.json` | 机读：version, tag, commit(+short/time/subject), branch, dirty_files, counts, services[], payloads[], nodes86, steps_windows[], verify[], rollback[] |
| `SHA256SUMS` | 对两个 zip + manifest |
| `sync_windows.ps1` | 一键：备份 → fetch tag → 逐个校验 → 解压 → canvas_selfheal → 列服务 → 提示启动 |
| `README.md` | 纯文本版（SSH/离线也能看） |
| `skills.zip` | 技能 + 记忆，**软链解引用**（Windows 上带软链的画布会崩） |
| `data_core.zip` | 关键小数据（点位/标定/ss_live/CPM 记忆/服务清单），硬上限 60 MB |

规则：

- 版本号、提交、服务数、每个 sha256 全部**现算**：页面上出现的每个数字都要能回查到一条命令。
- 统计口径要像人话：py 只数代码目录（`tools src server dds docs tests`），**数据报 GB 不报文件数**——
  整树 walk 会得 7.5 万 py / 180 万文件，用户一眼就知道你在乱数。
- 大文件（权重/录像/rosbag）不进包，页面点名“走数据盘”；zip 体积写进页面并给下载 URL。

## 2. 发布到静态 nginx（关键：SPA 回退会制造假成功）

550C 的 8888 是静态站：`listen 8888; root /home/intel/zmax_web/console; try_files $uri $uri/ /index.html`。

- 没有真实文件时，`/update` 会**回落到 console 首页并返回 200** —— 浏览器看着有页面，其实是首页。
  必须建真实目录 `update/index.html`，再在 root 放一份 `update.json` 当 `/update.json` 别名。
- 发布（只覆盖 `update/`，不要 rsync 整个 console）：

```bash
ssh intel@<host> 'mkdir -p /home/intel/zmax_web/console/update'
rsync -az --delete -e 'ssh' deploy/update/v<ver>/ intel@<host>:/home/intel/zmax_web/console/update/
ssh intel@<host> 'cp .../console/update/manifest.json .../console/update.json'
```

- 验收四条，缺一不算发布成功：`/update` → 301 到 `/update/`；`/update/` 200 且字节数 > 5 KB；
  `/update/manifest.json` 的 version/commit 对；`/update/skills.zip` 的 `content-length` == `payloads[].bytes`。

### 2b. 发布前先证物理链路（没链路就不是命令问题）

```bash
ip -4 addr | grep 'inet '                                   # 有没有 192.168.23.x 段
for i in /sys/class/net/*; do n=$(basename $i); [ $n = lo ] || echo "$n carrier=$(cat $i/carrier 2>/dev/null)"; done
```

- 本机常态只有 `wlp0s20f3`（办公 WiFi 10.163.x）+ `docker0` ⇒ 550C 的 `192.168.23.70` 与
  `10.163.149.123` 全不通，`deploy/publish_update_550c.sh` 必然 `FAIL 连不上`。
  脚本**默认目标是 WiFi 地址**；`ZMAX_550C=intel@192.168.23.70` 只在插了 23 段 USB 网卡时才有意义。
- 这时不要反复重试、不要改脚本绕过。交付口径四句：① 包已生成并本地自证
  （`sha256sum -c SHA256SUMS` 全 OK + `manifest.commit == git rev-parse --short HEAD`）；
  ② 「链路一通就跑这一条」的两条命令；③ 代码已走 tag 送达（对端 `git fetch --tags` 不依赖 550C）；
  ④ 明说 `/update/` 现在还是旧内容，并列出本机上网卡实况作为依据。

## 3. 让对端拿到代码：推 tag，不推 main

收工时工作区通常是脏的（几百个 `M`），**不能** rebase/pull，也不要 stash 几百个文件。

```bash
git tag -f v<ver> HEAD && git push -f origin refs/tags/v<ver>
git ls-remote --tags origin 'refs/tags/v<ver>'      # 回读精确 ref
```

对端：`git fetch --tags && git checkout v<ver>`（push tag 会一并把 commit 对象送上去）。
汇报里写清「tag 指向哪条 commit、main 没推（被并行 session 分叉）」，别让用户以为 main 也更新了。

## 4. “逐字节一致” 怎么证

不是“页面能打开”，是逐文件 sha 相等：

```bash
for f in manifest.json index.html SHA256SUMS sync_windows.ps1 README.md; do
  a=$(git show v<ver>:deploy/update/v<ver>/$f | sha256sum | cut -c1-16)
  b=$(curl -s http://<host>:8888/update/$f | sha256sum | cut -c1-16)
  printf '%s tag=%s live=%s\n' "$f" "$a" "$b"
done
```

- 生成器每跑一次都会把 `manifest.commit` 改成当前 HEAD ⇒ 生成 → 入库 → 打 tag 之后**不要再重跑**；
  一致性比 sha，不比 commit 字符串。
- `.gitignore` 别把 `SHA256SUMS` 排掉：tag 里没有它，对端 `sha256sum -c` 无据可依（`git show` 会报
  `exists on disk, but not in 'v<ver>'`）。zip 可以不入库（体积红线），但要在页面上给 URL。

## 5. 对端脚本要点

- `$ErrorActionPreference = "Stop"`，每个 zip 校验 sha 不等即 `throw`：静默升级比失败更危险。
- 顺序固定：robocopy 备份 `D:\zmax_bak_<ts>` → fetch/checkout tag → 校验 → 解压 → `canvas_selfheal` → 列服务端口。
- 脚本**不自动起服务**：列清单 + 提示启动 bat，让人自己确认每页灯全绿。

## 6. 报告口径

5 条 URL + 一行 `version / tag / commit` + 一句“tag 与线上逐文件 sha 一致” + 对端两条命令；
并说明「升级入口在那台机器上，本机关机不影响」。数据侧给快照路径（`zmax_data/snapshots/<date>_prewin/`，含 86 节点
state.json、CPM 记忆、示教、点位、位姿真值 + SHA256SUMS）。

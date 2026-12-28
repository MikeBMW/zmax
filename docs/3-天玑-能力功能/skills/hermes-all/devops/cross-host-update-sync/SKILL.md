---
name: cross-host-update-sync
description: "Use when 一台机器改了功能要同步到另一台(增量清单·不改无关项·技能库合并)。"
version: 1.0.0
author: Hermes Agent
license: MIT
tags: [sync, rsync, ssh, incremental, skills, zmax]
platforms: [linux]
metadata:
  hermes:
    tags: [sync, rsync, ssh, incremental, skills, zmax]
    related_skills: [zmax-peer-jingjing-sync, zmax-agent-sync, cross-host-asset-transfer, zmax-engineering-repo]
---

# 跨机增量同步: 别人在另一台机上改了功能

## When to Use
- 老倪说「刚才在 windows/另一台机更新了很多功能, 通过 X 全面同步」。
- 要判断「哪几台机之间能通」而不是猜某台机器挂了。
- 要拉一个**大型工程树里的几十个文件**, 而不是整树镜像。
- 同步回来的资产包含 `~/.hermes/skills`, 而安装脚本是替换语义。

## 0. 铁律
1. **先只读摸链路, 再决定拉什么。** 产线口不通 ≠ 机器失联 —— 换 corp/办公网地址再试一次, 结论完全不同。
2. **不整树拉。** 几十 G 的工程根里找「最近改的文件」用 mtime, 不用 diff 全量。
3. **同步前先读源侧的改动记录(CHANGELOG)**, 里面「不要互相覆盖」的清单是硬约束: 同名不同物的文件盖了不会报错, 只会让服务行为悄悄变。
4. **判据是内容对齐(md5 + 语法解析), 不是 rsync 的退出码。**
5. **`git status` 看不到的 ≠ 没落地** —— 仓库 `.gitignore` 常挡 `config/`, 用 mtime + 解析判落地。

## 1. 找地址: 从它自己发的 URL 反推

机器自报的下载/服务 URL 里就是它的地址(如 `install.sh` 打印的 `来源 : http://<IP>:8888`, 或服务站首页里的直连链接)。
拿到后一条命令认身份: `ssh <user>@<IP> 'hostname; ls'` —— 立刻返回即通。

广扫网段只在地址完全未知时做: 扫 22 端口, 逐台 `hostname` 认身份(比 ping 可靠 —— ICMP 常被设备禁而 SSH 开着)。

排查顺序(每次先排除一层):

| 探针 | 结论 |
|---|---|
| `ip -br addr` 里有没有 UP 的有线口 | 没有 ⇒ 产线网整体不可达, 换 WiFi/corp 地址 |
| `ssh -o ConnectTimeout=6 <host>` | 通 ⇒ 直接用, 不要绕跳板 |
| 目标服务端口 `/dev/tcp/<h>/<p>` | 只有 22 开 = 只能 ssh, 不能 HTTP 拉包 |

## 2. 找增量: mtime 窗口 + 分类

```bash
find <远端工程根> -newermt "-36 hours" -type f \
  \( -name '*.py' -o -name '*.js' -o -name '*.json' -o -name '*.sh' -o -name '*.md' -o -name '*.html' \) \
  -not -path '*/.hermes/*' -not -path '*/node_modules/*' -not -path '*/data/*' \
  -not -path '*/zmax_data/*' -not -path '*/__pycache__/*' -not -path '*/logs/*' -not -path '*/.git/*' \
  | sed 's|<远端工程根>/||' | sort
```

判读两条, 决定拉多少:
- 命中里**技能/文档占绝大多数** ⇒ 这次是「配置/技能型」更新, 代码几个文件而已(实测 79 命中里非 `.hermes` 只有 19 个)。
- 命中里**源码成片** ⇒ 先看版本号文件与 `git log`, 可能只是别人整树重新落盘, 真改的没几个。

## 3. 拉: rsync --files-from 精确清单

```bash
cat > "$TMPDIR/sync_list.txt" <<'EOF'
config/unified_framework.json
config/space_intents.json
tools/space_intent_daemon.py
tools/web/station.html
src/lerobot/app/workcell/space_intent.py
EOF

rsync -av --dry-run --files-from="$TMPDIR/sync_list.txt" user@host:<远端根>/ <本地根>/   # 先看清单
rsync -av          --files-from="$TMPDIR/sync_list.txt" user@host:<远端根>/ <本地根>/
```

- 清单路径**相对工程根**, 两侧目录结构同构才成立; 结构不同就逐条映射, 别硬套。
- 拉前先判本机有没有: `[ -f f ] && echo EXIST || echo MISSING` —— MISSING 是新功能, EXIST 是要覆盖的旧版, 两类都要记进报告(老倪问「改了什么」时直接答)。
- 远端**不展开花括号**: `rsync ...:'a/{b,c}'` 报 `link_stat ... failed`; 改逐行清单或逐条 scp。
- 本地 git 干净时直接拉 + 一次 commit 最省事; 脏就先 stash。

### 多目录同步: 每个源必须单独指定同名目标目录

`rsync -a tools/ src/ deploy/ file.json host:/dest/` 中多个带尾斜杠的目录会把**目录内容摊进 `/dest` 根目录**，不是各自成子目录：工具脚本会变成 `/dest/space_server.py` 等散文件，mtime 较新的还会覆盖根目录同名文件。实测一次把 2233 个文件铺进 550C 仓库根。

正确写法：

```bash
rsync -a --update --exclude '__pycache__' --exclude '*.pyc' tools/ host:/dest/tools/
rsync -a --update --exclude '__pycache__' --exclude '*.pyc' src/   host:/dest/src/
rsync -a --update --exclude '__pycache__' --exclude '*.pyc' deploy/ host:/dest/deploy/
# 单文件单独传，避免多源尾斜杠语义
scp file.json host:/dest/expected/path/file.json
```

误放后的清理定式：
- **不要直接 `rm -rf`**；把误放条目 `mv` 到目标机隔离目录（如 `/home/<user>/_cleanup_<date>_sync_stray/`）留回滚面。
- 允许保留的顶层名 = 本机仓库根顶层名单 ∪ 目标机专有的运行目录（`zmax_data/ data/ .venv/ VERSION.txt` 等）；候选误放 = 来源 `tools/ src/ deploy/` 的顶层名字减去该集合。用脚本生成名单并统计数量，别手删。
- 清理后确认根目录顶层文件数回落，再按上面的逐目录命令重同步，逐关键文件 `md5sum` 回读；单文件 flow/hooks 等也要按嵌套路径重传。
- `--update` 按 mtime 跳过旧源文件：源工作树比目标旧时不会覆盖，需要强制内容对齐用 `--checksum` 或单独 `scp`。

## 4. 验收 (缺一项不算完成)

```bash
python3 -m py_compile <每个 .py> && echo COMPILE_OK
for f in <每个 .json>; do python3 -c "import json;json.load(open('$f'));print('$f OK')"; done
# 逐文件与远端比内容, 不看 rsync 输出
for f in <关键文件>; do echo "$f $(md5sum "$f" | cut -c1-8)"; done
cd <本地根> && git add -A && git commit -m 'sync: <来源> 增量' && git log -1 --format='%h %s'
```

- 报告要给三类数: 拉了几个文件/多大、哪些是新增 vs 覆盖、提交号。
- `SyntaxWarning: invalid escape sequence` 多是历史注释里的 Windows 路径, 不是这次引入的 —— 别当新问题报。

## 5. 技能库: 安装脚本是替换语义

`install.sh` / 打包脚本会把 `~/.hermes/skills` **整个换掉**(实测 30 分类 → 14, 某分类 76 个技能掉到 2 个)。
「从 `skills.bak.<ts>` 捞回来」不够 —— 直接 `cp -a` 会把包里新带的技能丢掉。定式: 备份全量做底 + 只补本机没有的 + 同名保留本机版。

```bash
cd ~/.hermes; B=$(ls -d skills.bak.* | tail -1)
python3 - "$B" <<'PY'
import os,shutil,sys
B=sys.argv[1]; I,T='skills','skills.merge_tmp'
idx=lambda r:{os.path.basename(d):d for d,_,f in os.walk(r) if 'SKILL.md' in f}
shutil.rmtree(T,ignore_errors=True); shutil.copytree(B,T)      # ① 全量备份做底
b,i=idx(B),idx(I)
for k in [k for k in i if k not in b]:                         # ② 只补缺失
    rel=os.path.relpath(i[k],I); dst=os.path.join(T,rel)
    os.makedirs(os.path.dirname(dst),exist_ok=True); shutil.copytree(i[k],dst)
print('added',[k for k in i if k not in b])                    # ③ 同名保留本机版
PY
mv skills skills.installed.<ver> && mv skills.merge_tmp skills
find skills -name SKILL.md | wc -l                             # 必须 ≥ 覆盖前
```

- **同名冲突一律保留本机版**: 包里那些上游再分发的通用技能(agent 框架 / 编码代理 / 文档工具)常是别人的口径,
  覆盖会静默换掉本机调好的工作流。真正要收的是包**新带**的(本机 `comm` 比出来的新技能名)。
- 判据: 技能数只增不减, 分类数回到原值。
- 装完顺手核对它没动别的: `find ~ -maxdepth 2 -newermt '-90 minutes' \( -name '*.bashrc*' -o -name '*.profile' \)` + `crontab -l` + `ls -lt /etc/systemd/system/*.service`。
- 用 `comm` 比技能名集合(不是比目录数): 两侧都 `find . -name SKILL.md | sed 's|/SKILL.md$||' | sort`, 再
  `comm -13 本地 远端` = 本机缺的。**别用 `maxdepth` 数技能** —— 技能在 `<分类>/<技能>/SKILL.md`, 深度算错会把 300 个报成 12 个。

## 5b. 跨机门户反代: 把 A 机页面/API 挂到 B 机的 8888 门户

同步代码不是唯一交付形式。若 B 机(如 550C)的 `:8888` 才是用户入口，而模型/页面服务跑在 A 机(工位机 4060)，就在 B 机 nginx 做反代：

1. **先认同号不同主**：B 机 `:8888` 可能由 nginx 提供(`/` 静态 SPA；`/space/` → `127.0.0.1:8817`，即 B 机自己的精简 `space_server`)，A 机 `:8888` 才是完整 `tools/space_server.py`。B `/space/` 200 ≠ A 的 `/space/*` 在 B 存在 —— 先 `curl` 实测 B 目标 URL，再看 `sudo -n cat /etc/nginx/conf.d/*.conf` + `ss -ltnp` / `readlink /proc/<pid>/cwd` 确认 B 机实际在跑的代码树。
2. **在 B 机 nginx 加精确/前缀 location** 指向 A 机 guest IP，例：
   ```nginx
   location =  /space/model/<name>        { proxy_pass http://<A-guest-ip>:8888; proxy_set_header Host $http_host; proxy_read_timeout 120s; }
   location =  /space/model/<name>.json   { proxy_pass http://<A-guest-ip>:8888; proxy_set_header Host $http_host; proxy_read_timeout 30s; }
   location ^~ /space/model/api/<name>/  { proxy_pass http://<A-guest-ip>:8888; proxy_set_header Host $http_host; proxy_read_timeout 180s; }
   location =  /space/model/api/l3intent  { proxy_pass http://<A-guest-ip>:8888; proxy_set_header Host $http_host; proxy_read_timeout 30s; }
   ```
   `=`/`^~` 比通用 `location ^~ /space/` 优先，不用改原有 `/space/` 上游。推理/加载接口 timeout ≥120s。
3. **B 机页面清单只认它自己的** `space_index_page.py::ITEMS`：只追加对应条目（不要整文件覆盖——B 的条目是子集），`py_compile` 后 `systemctl restart zmax-space-8817`。
4. 改 nginx 先 `cp` 备份 `.bak_<标签>` → `nginx -t` → `reload`；改 Python 清单先 `py_compile` 再 restart。
5. **验收逐面回读**：B 页面 200 且与 A `cmp` 字节一致；`.json`/状态 API 200 且带真实状态；至少一个 **POST**(如 `/warmup`) 200 验透传；页面 JS 的兄弟 API 也 200；原有页面仍 200；nginx 与 space 服务 active。
6. 🔴 **反代的 upstream 写「A 的有线固定 IP 主 + WLAN 备份」，不要只写 WiFi DHCP 地址**：A 的 WiFi 租约一换，B 侧 nginx 就 **502**（页面与快照全断）而 A 服务本身正常。先判定：在 **B 机**逐候选 `curl -s -m 4 -o /tmp/x -w '%{http_code}' http://<ip>:<port>/station`（B 走有线能通的通常是 A 的 USB 有线地址，WiFi 段未必可达）；把 `upstream zmax_station` 的主 server 改为该有线 IP、备份保留 WLAN IP，顺带把 `proxy_connect_timeout` 保持短（3s）。改前 `cp` 备份 `/etc/nginx/conf.d/zmax-station-8799.conf.bak_<date>` → `nginx -t` → `systemctl reload nginx`；验收主页面 200 + 兄弟接口 `/snapshot/{arm,local2,depth}.jpg` 均 200，不要只看 nginx active。

坑：
- 页面 JS 除主 API 前缀外可能还 fetch 兄弟接口(如 `/space/model/api/l3intent`)，漏代理会「页面开着但局部空白/报错」；先从 HTML 搜全 `/space/...api` 路径。
- 接口里的 `bag: "/dev/shm/xxx.npz"` 由**实际执行模型的那台机**解析，经 B 门户调用时文件要在 A 机 `/dev/shm`；要在门户侧造数据就调 A 机的 `/sample` 类接口。
- 模型留在有 GPU/有权重的机器上；门户只反代就是完整交付，别为了「部署到 B」把模型硬搬到没有适配环境的机器。

## 6. 不要覆盖的清单 (同步前在源侧找改动记录)

源侧通常留了 `<工程>/tmp_sync/<日期>_<来源>/CHANGELOG_<日期>.md`, 其中「未同步 / 平台特定(不要互相覆盖)」一节是硬约束:

| 类别 | 判据 |
|---|---|
| 平台专属配置 | nginx 配置、systemd unit / drop-in、docker 镜像 —— 只有一侧有 |
| **同名不同物** | 同名文件但行数/职责差一倍(如服务汇总 27KB vs 静态服务 3.6KB) ⇒ 永不互盖 |
| 各机自生成 | 含 `_meta.root` / 本机绝对路径的快照(如 `cc_snapshot.json`) |
| 原件 vs 执行副本 | SDK/驱动类目录: 一侧是源, 另一侧是搬运副本, 不回流 |

**先读 CHANGELOG 再定清单。** 不读就盖, 现象是「服务还在跑但行为变了」——最难查的一类。

## 7. 版本号 + 工程库的对齐验收 (在目标机上做)

三件套判定, 任一不过都不许说「已对齐」:

```bash
python3 tools/zmax_sync_client.py --check          # ① 代码版本
python3 tools/engineering_db.py check              # ② 统一工程库
QT_QPA_PLATFORM=offscreen env -u PYTHONPATH <pyqt-venv>/bin/python tools/verify_param_center.py   # ③ 参数中心页面
```

- **① 不会假绿**: 客户端拉 `<hub>/version.json` 失败就 return 2「中转不可达」; 判据是真的远端比对。
  页面侧「🔀 版本同步」只是 `subprocess` 调同一个 CLI (`version_sync.py` 取 payload.from/to), 所以 CLI 通过 ≈ **该页**同源; 但要目检仍须有 GUI 进程。
- **① 只管「代码版本」, 不等于用户看到的号**: 服务站首页那行版本是 JS 实时 `GET /agent/VERSION` (agent 发布物版本);
  架构图版本来自 `tools/gen_arch_map.py` (曾写死); Windows 在役控制台是冻结 exe, 号编译进二进制。
  大屏 8799 的号读 `VERSION.txt` 首行(`dashboard_server._local_version`), 而那是部署戳(`deploy_to_dzmax.sh` 写死旧号)、常年陈旧
  ⇒ 改成热读 `update_checker.CURRENT_VERSION` 并回写戳; 控制台窗口里的号则是**进程启动时**读的, 不同步代码就刷新不掉(见下条)。
  ⇒ 代码同步完他打开页面仍是旧号时, 不要重跑同步也不要解释 —— 按显示面逐个修, 清单与重建配方见
  技能 `zmax-release-versioning` 里的「版本显示面清单」。
- **② check 红项只有 `drift ['canvas']`** = 库 `built_at` 早于画布源 mtime (同步/画布页在 build 之后又写过)。源齐 (`⑧b 19 个来源全在`) 才 `build`;
  build 幂等: `params/param_links/calib_params/canvas_nodes/modules/functions/interfaces` 前后必须一致, `param_events` 不清空。
- **② 期望数以源为准, 不认旧文案**: `canvas_links` 提示词里写 227, 实际源 `state_space_obs.json` 的 `links` 长度 226
  ⇒ 报 226 + 注明「期望 227 已过时」, 别为了凑数造点。build 后 params 变少 = 源不全 ⇒ 立即用备份回滚。
- **③ 需要带 PyQt5 的 venv**, 常见三个都不能用: `gui-venv311` 是软链到 `external/lerobot-smolvla-lew/` (常断)、
  `venv550c` 无 PyQt5、`train_venv` 的 accelerate 循环 import 炸。可用 `gsxpu-venv` (有 PyQt5 + hf)。
  缺 `huggingface_hub` 的报错是「解释器不对」, 不是工程坏了。
- **③ 第④项「真改一次」会写库台账**: `param_events` 每次 +~5 条 (msg 带 `(备份 …bak_<ts>)`), 代码常量写 `nodes/library.py` 后还原。
  跑前备份 db; 跑后必须 `diff -q library.py library.py.bak_<ts>` 证明已还原, 并在报告里显式写明测试留痕条数 —— 台账里混进测试事件老倪会问。
- **路径软链不是 bug**: 550C 上 `/home/ubuntu -> /home/intel`、`/home/ubuntu/zmax -> /home/intel/zmax_550c`,
  脚本里写死 `/home/ubuntu/zmax` 仍指向同一棵树。先 `readlink -f` 确认同源再下「版本混用」结论。
- **要让对端“自己会升级”（换端/关机前交接）**：发布静态升级页到对端 8888 root 的 `update/`（+ 根级
  `update.json` 别名），代码靠 `git push -f origin refs/tags/v<ver>` 送达（工作区脏时不能 rebase）。
  产物字段与四道验收见 `zmax-release-versioning` 的 `references/upgrade-handoff-page.md`；
  对端是 SPA 回退（`try_files $uri $uri/ /index.html`）时，缺文件也会回 200 + 首页 —— 属假成功，必须建真实目录再验 manifest 与 zip 的 `content-length`。

## 8. `--apply` 之后: 服务跑在哪棵树 · 数据面有没有跟上

代码同步完成 ≠ 目标机行为跟上。两个必查：

```bash
# ① 每个在听端口实际用的代码树
for pid in $(ss -ltnp | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u); do
  echo "$(echo $pid) $(readlink /proc/$pid/cwd) $(tr '\0' ' ' </proc/$pid/cmdline | cut -c1-60)"
done | grep -v '<主树>'

# ② unit 里写死的旧路径
systemctl cat <unit> | grep -E 'WorkingDirectory|PYTHONPATH|ExecStart'
```

- 落在 `zmax_sync` / `zmax_map` / `zmax_550a` 这类旧副本目录的服务，**重启前先把 unit 改到主树**
  （备份 unit → 改路径 → `daemon-reload` → restart → 回读 `/health` 的 version）。只 restart 不改 unit，
  只是把旧树重新拉起一遍，用户下次打开还是旧号。
- 🔴 **`data/` 与 `config/`(软链) 按设计不同步** ⇒ 画布节点表、参数库、产品档位都可能一边有、一边没。
  判据：两边各自读 `flows/state_space_obs.json` 的 node id 集合做差（`nodes`/`links` 计数也要报），
  缺的是新功能、多的是本地专有节点 ⇒ **合并**（只加缺的节点+连线，保留本地节点），备份后再写，
  写完跑 `engineering_db.py build` + `check`。整文件覆盖会把对方独有的节点删掉，而画布是用户天天看的东西。
  合并配方（四元组为准 · 扇出合法 · function_notes 按节点名补齐 · GUI 无文件监听要重载）见技能
  `state-space-canvas-engineering` 的 `references/cross-machine-canvas-union.md`，脚本即 `tools/canvas_union.py`。
- 清理旧副本目录前先确认没有 unit/进程引用它（上面的 ① 就是取证）；不确定就只改引用，不删目录。

## 8b. 同步一个页面/功能到另一台机：镜像整条依赖链，不能只传页面文件

只 `scp` 页面 `.py` 到目标机通常不够：目标机的旧 `space_server.py` 可能没有该页面的路由、静态 JS loader、数据 JSON 和 mesh 资产；现象是页面 200 但浏览器停在「加载中…」，或 `/space_marvin` 直接 404，而 `/space/tray/scene` 旧页还能打开。

1. **先拿目标机路由表对比**：`grep -n '<功能路径片段>' <目标>/tools/space_server.py`；缺页面路由/数据路由/静态 JS/资源目录就逐段补（备份 `space_server.py` 后只插入新增块，不要整文件覆盖——目标机常有自己的 nginx/端口/hook 定制）。
2. **把页面运行时要的文件一起带走**：页面 `.py` 依赖的模块（如 `space_marvinpro_3d_geom.py`）、`tools/GLTFLoader.js|BufferGeometryUtils.js|STLLoader.js`、`zmax_data/urdf/.../meshes*` 等；用 md5 对照源/目标，再看大小（小文件 404 不显眼）。
3. **逐资源 curl 验收**，不要只验页面 URL：页面 HTML、`scene.json`、`robot.json`、`mesh/Link1_L.STL`、每个 JS import 路径都要求 200 且非 3 字节。
4. **浏览器端到端验收**：目标机页面打开后轮询 `window.__S.ready`、`window.__MARVIN`、标题/H1；只看 HTTP 200 会把「脚本模块 import 404 导致整页 JS 不执行」误判为成功。
5. 页面入口有 variant 路径区分时（`/space/tray/scene` 是旧双箱体标准页，`/space/tray/scene_marvin` 才是 Marvin 机器人页），给用户的链接必须是 variant 对应的 URL；同步完成后在回复里明确两条路径差异。
6. 重启目标机服务用 `sudo -n systemctl restart <unit> --no-block` + 轮询 active；再回读目标机本地端口与门户端口（如 8817 与 8888）都 200。
7. **页面只是壳：必须同时起它 fetch 数据的伴生服务并带齐最小数据**。`/space/tray/scene_marvin_900_state` 的 `scene.json` 由 `space_server` 向 `ZMAX_AR_BASE`（默认 `http://127.0.0.1:8797` 的 `tcp_ar_server.py`：`/api/place_cells` + `/api/urdf`）取数；伴生服务未起或缺 repo 内数据时页面本身仍 200，但 `scene.json` 500（`Connection refused` 或 `FileNotFoundError`）。最少要同步的 repo 数据：`data/skills/l2_atomic/place_cells.json`、`data/database/zmax/sources/config/moveit_xms5/urdf/`、`data/scene/cam_calib.json`。验收逐条 curl：页面 HTML + `/space/tray/scene_marvin/scene.json` + `robot.json` + `corridor.json`，不能只看页面 200。
   - 目标机 `8888` 被占先查占用者：`sudo -S ss -ltnp`。aibox 上 8888 是 MT 的 `mcu_tool_server.service`（root，HTTP/0.9）；用户入口必须是 8888 时，`sudo systemctl disable --now mcu_tool_server.service` 释放端口，再把 Z-MAX 服务落到 8888（systemd unit），不要默认退回 8899（用户会指出通道不对）；停用 vendor 服务要在回复里告知可恢复。只有用户明确同意才换端口。
   - 目标机用现成 ML venv 的 python（系统 python 缺 numpy/PIL/torch），env 至少 `PYTHONPATH=<repo>/src:<repo>/tools ZMAX_ROOT=<repo> ZMAX_AR_BASE=http://127.0.0.1:<arport>`；aibox 还要 `ZMAX_INPROC_MODELS=1 ZMAX_INPROC_WARM_ONLY=yolo YOLO_DEVICE=cpu` 且先 `. /etc/profile.d/musa-sdk.sh`。优先写 systemd unit 并 `enable --now`，`sudo` 可用时不要停在用户级 crontab。
   - SSH 单引号远程命令里的 `$SSHPASS` 由**远端 shell**展开，本地不导出就是空，`echo "$SSHPASS" | sudo -S` 会送空密码失败；用口令字面量管道给 `sudo -S -p ""`（或远端先 export），先 `whoami` 确认 root 再继续。

## 8c. 全系统迁移: 正式发布归档是版本增量, 不是可独立部署的全量数据快照

正式发放版本的归档脚本(如 `archive_release_*.sh`)通常只打包「本次改动代码 + 少量真源数据」；如果新机器只拿这个归档、再按报错逐个补缺件，页面能开但数据库/画布/场景数据是残的。**迁整机前先按数据清单整包同步, 不要按报错补洞。**

整机迁移至少要同步并回读的数据面(相对仓库根):

```text
data/database/zmax/zmax_engineering.db        # 工程数据库(整库, 不是只建空表)
data/database/zmax/config_meta.json           # 参数/节点元数据
data/database/zmax/function_notes.json
data/database/zmax/zmax_space.proj
data/database/zmax/sources/canvas/            # 画布源全集(上千文件), 只拷 state_space_obs.json 不够
data/database/zmax/sources/config/            # URDF/真源
data/database/zmax/sources/feature.dbc
data/scene/ data/calib/ data/memory/ data/governance/ data/skills/
zmax_data/state_space/ zmax_data/ss_live/*.json zmax_data/space*.json
```

验收必须结构化对比, 不能只看页面 HTTP 200:
- `md5sum` 目标库与 `state_space_obs.json` 两侧一致;
- `sqlite3 <db> "select count(*) from sqlite_master where type='table'"` 与表行数抽验;
- `/space/state-space/nodes.json`、`/space/state-space/hooks.json` 两侧节点数一致;
- `/space/state-space/mount_catalog.json` 的 flow/function/service 计数一致;
- `/space/structure/tray.json` 两侧做结构 diff, 除 `generated_at` 外应无差异;
- 装完新依赖(numpy/transformers 等)必须重启服务进程再验, 进程内模块不会热更新。

判据: 页面 200 不等于迁移完整; 数据库缺了 `nodes/hooks` 仍能渲染, 但 DB-hook/画布节点/结构页等功能静默缺失。

## Pitfalls
| 坑 | 症状 | 修法 |
|---|---|---|
| 产线口不通就判「机器失联」 | 白白等、或去现场找网线 | 换 corp/办公网地址再 ssh 一次(§1) |
| 整树 rsync 一个大工程根 | 几小时 + 磁盘爆 | 先 `find -newermt` 出清单再 `--files-from`(§2) |
| 用 `git status` 判是否落地 | `config/*.json` 永远不显示 | `.gitignore` 常挡 `config/`; 用 mtime + `json.load` |
| 覆盖同名不同物 | 服务照跑但行为变了 | 先读源侧 CHANGELOG 的排除清单(§6) |
| 直接 `cp -a skills.bak.* skills` | 包里新技能全丢 | 合并脚本: 备份做底 + 只补缺失(§5) |
| 用 `find -maxdepth 2 -name SKILL.md` 数技能 | 300 个报成 12 个 | 不设 maxdepth, 按 `/SKILL.md$` 去后缀比集合 |
| rsync 远端路径带 `{a,b}` | `link_stat ... failed`, 部分文件静默没传 | 逐行清单文件, 别用花括号 |
| 只看 rsync 退出码就宣布完成 | 文件在但内容是旧的 | md5 逐文件对 + `py_compile`/`json.load` |
| 多目录写成 `rsync tools/ src/ deploy/ file host:/dest/` | 内容被摊进 `/dest` 根目录(实测 2233 个文件铺进仓库根, 还覆盖 mtime 较新的同名文件) | 每个目录单独 rsync 到同名目标；误放先 mv 到清理目录，按「仓库根白名单 + 目标专有目录」清点后再逐目录重同步 (§3) |
| 版本号字符串一致就答「代码是 X, 全同步」 | HEAD 可能在 tag 之后多个提交, 工作区未提交改动也一起同步了；对端只同步了部分目录不等于全仓/全数据镜像 | 分开报: 显示版本(VERSION.md/studio/版本戳) · `git log -1`/`git describe --tags` 与 tag 距离 · 工作区脏文件数 · 对端逐目录 checksum 无差异；明确未同步的数据/外部目录 |
| 把位姿/链路断了当成本次同步失败 | 报告里混两件事 | 同步判据只看文件内容; 链路另算(见 related skill) |
| CLI 说「已是最新」就宣布完成 | 用户打开服务站/控制台仍显示旧版本, 感觉「你根本没同步」 | 版本有多个显示面(页面接口 `/agent/VERSION`、生成器常量、发布包、冻结 exe); 用 `sudo tail /var/log/nginx/<站点>.log` 看页面真正请求了什么, 再逐面修+逐面回读(清单见技能 `zmax-release-versioning`) |
| 同步完 `update_checker` 已是新号, 用户打开控制台还是旧号 | 那个进程是在同步前起的, 读的是旧代码/旧号 | 看 `ps -o lstart= -p <pid>` 与 `readlink /proc/<pid>/cwd`; 确认旧了就用 `kill -9` 停(跳过 closeEvent 自动存档)再后台重起, 窗口约 8s 后出现, 截图核对标题版本 |
| 只改发布物的 VERSION 文本 | 页面变新号, 但用户按新包装完仍是旧内容 | 重建发布物本身(打包内容从当前代码树/现役技能全量覆盖) + sha256 校验 + 包内文件回读 |
| 同步完只看 `--check` 绿 | 代码新了, 但目标机上某些服务仍自报旧号 | 服务可能跑在**旧副本树**: `readlink /proc/<pid>/cwd` + `systemctl cat <unit>` 的 `WorkingDirectory/PYTHONPATH`, 指向旧目录就改到主树再 `daemon-reload` + restart(§8) |
| 以为 `zmax_sync_client --apply` 能把两台机弄成一样 | 画布/参数/节点定义两边不一致, 新节点在目标机上不存在 | 客户端按设计**永不写 `data/` `config/`(软链)** ⇒ 画布源 `flows/state_space_obs.json` 不动。比 node id 集合, 缺的**合并**进去(不覆盖本地特有节点), 不要整文件盖(§8) |
| 目标机没有 `tools/zmax_sync_client.py` | 同步无从开始 | 它是纯标准库单文件, 直接从源机 `scp` 过去即可, 不要为它装依赖 |
| 拿正式发布归档迁整机, 再按报错逐个补文件 | 页面 200 但状态空间 DB/画布/场景功能空缺 | 发布归档是增量不是全量数据快照; 按 §8c 清单一次同步整库/整目录并做 md5+计数+端到端验收 |
| 合并完画布就宣布完成 | 判据 ⑦b 红(新节点无描述) 且用户窗口里还是旧图 | 补 `function_notes.json` 的 `notes_by_name`(按节点名) 再 build; GUI 无文件监听, 要「加载 JSON」(Ctrl+Shift+L) 或重开控制台才能看到 |

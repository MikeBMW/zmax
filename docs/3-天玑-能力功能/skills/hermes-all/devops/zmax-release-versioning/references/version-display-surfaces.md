# 版本号的「显示面」清单（用户看到的号从哪来）

`bump_version.py` 改的是**仓库里**的号。用户说「开启后还是旧版本」时，问题几乎总在仓库之外。
按下面四类逐一核对，每类都要**渲染/回读**，不接受「源码 grep 是新的」。

## ① 源（改这里，其余都该由它派生）

- `tools/gui/update_checker.py` 的 `CURRENT_VERSION`
- `VERSION.md` 首条
- 派生物一律**读它**，不许再写一份常量

## ② 派生的页面/清单（生成器里写死的号最阴）

- `tools/gen_arch_map.py` 返回体里 `"version"` 曾经写死 → 每次重生成都回到旧号。改成读
  `update_checker.CURRENT_VERSION`（退而读 `VERSION.md` 第一行带 `v5.` 的表格行）再生成。
- 受它影响的产物一起重写/重生成：`server/arch_map.json`、`server/web/arch_map.json`、
  `server/web/arch_map.html`、`server/web/arch_map_standalone.html`、`server/services.json`。
- `config/unified_framework.json`、`config/space_intents.json` 的 `version` 字段属于发布物版本，跟着改。
- 生成后核对**统计也来自真源**（arch_map 的 `stats.canvas_nodes/canvas_links` 应与
  `engineering_db.py check` 的 ⑧/⑧c 同数；对不上说明 arch_map 是旧快照，不是号的问题）。

## ③ 发布物（页面显示的往往是这一层的号）

8888 服务站首页那行「技能包 · 版本 X」不是静态文本：页面 JS 打开时 `GET /agent/VERSION`，
所以**页面刷新多少次都只跟包内 VERSION 有关**。同理包大小/构建时间也常是写死的。

判断页面到底读什么（最快、最有效）：

```bash
sudo tail -40 /var/log/nginx/<站点>.log     # 看打开页面时实际发了哪些 GET
# 典型: GET /  → GET /agent/VERSION?t=<ts>  → GET /agent/manifest.json
```

日志里出现的数据请求，就是页面真正显示的东西；html 里 grep 到的号可能只是初始占位。

修的时候分两步，顺序不能反：

1. **重建发布物本身**（只改 VERSION 文件是假升级，重装后仍是旧内容）——见下节 agent 包。
2. **把页面里的硬编码换成动态**：版本读 `/agent/VERSION`；包大小用
   `fetch(tar.gz, {method:'HEAD'})` 的 `content-length`；构建时间读 `manifest.built`。
   改完在页面里回读一次，确认没有残留旧值（`grep -c` 那几个硬编码串 = 0）。

## agent 技能包重建（Z-MAX 服务站口径）

包目录 `/home/intel/zmax_agent/zmax_agent`，对外目录 `/home/intel/zmax_web/console/agent`
（8888 的 nginx root 是 `/home/intel/zmax_web/console`）。步骤：

```bash
TS=$(date +%Y%m%d_%H%M%S)
cp -a /home/intel/zmax_agent/zmax_agent /home/intel/zmax_agent/zmax_agent.bak_$TS
cd /home/intel/zmax_agent/zmax_agent
printf '%s\n' 5.50.XXX > VERSION
python3 - <<'PY'   # manifest: version / built / has_hermes
import json,time
d=json.load(open('manifest.json',encoding='utf-8'))
d.update(version='5.50.XXX', built=time.strftime('%Y-%m-%d %H:%M:%S'), has_hermes=True)
json.dump(d,open('manifest.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)
PY
# 技能与记忆: 从本机现役全量覆盖(不是从包里的旧快照)
rm -rf .hermes/skills .hermes/memories
cp -a /home/intel/.hermes/skills .hermes/skills
cp -a /home/intel/.hermes/memories .hermes/memories
# 包内源码/配置: 同名文件用当前代码树覆盖
while IFS= read -r f; do [ -f "/home/intel/zmax_550c/$f" ] && cp -f "/home/intel/zmax_550c/$f" "$f"; done \
  < <(find src tools config -type f ! -path '*__pycache__*')
cd /home/intel/zmax_agent
tar -czf zmax-agent-5.50.XXX.tar.gz zmax_agent
sha256sum zmax-agent-5.50.XXX.tar.gz > zmax-agent-5.50.XXX.tar.gz.sha256
cp -f zmax-agent-5.50.XXX.tar.gz zmax-agent-5.50.XXX.tar.gz.sha256 \
      /home/intel/zmax_web/console/agent/
printf '%s\n' 5.50.XXX > /home/intel/zmax_web/console/agent/VERSION
```

验收（四条都要）：

```bash
curl -s http://127.0.0.1:8888/agent/VERSION                      # 新号
curl -sI http://127.0.0.1:8888/agent/zmax-agent-<ver>.tar.gz | grep -i content-length
cd /home/intel/zmax_web/console/agent && sha256sum -c zmax-agent-<ver>.tar.gz.sha256
tar -xzOf zmax-agent-<ver>.tar.gz zmax_agent/config/space_intents.json | head -3   # 包内 version 也是新号
```

坑：包里的 `config/*.json` 是从代码树拷进来的副本 —— **树里的 `version` 改完必须再拷一次才打 tar**，
否则包内 version 停在旧号（包 VERSION 是新的、内容还是旧的，重装后照样错）。验收一律用 `tar -xzOf`
回读包内文件；只看目录名/只看包 VERSION 都不算。

发布收尾还有两件常被漏掉：

- **把旧包从对外目录删掉**（`rm -f <web>/agent/zmax-agent-<旧号>.tar.gz*`）。只换 VERSION 而旧 tar 仍在，
  按旧号下载的老脚本/页面链接依旧能拿到旧内容。
- **页面里的旧号一处不剩**：`sed -i "s/<旧号>/<新号>/g" <web>/index.html` 后要 `grep -o` 计数回读
  （实测 5 处：标题行、两条 curl 命令、两张卡片），并顺手确认页脚「包大小/构建于」也不是旧值。
- **体积是“内容真换了”的旁证**：只补几个文件时包会几百 KB 级变化；从 1 MB 跳到 ~9 MB 说明
  技能（300+ SKILL.md / 27 MB）真的进去了。体积没变就要怀疑 `cp` 没生效。

可重复执行版：`scripts/rebuild_agent_pack.sh`（版本号自动从 `update_checker.CURRENT_VERSION` 取，
路径用 `ROOT/SRC/WEB` 环境变量覆盖，自带备份/发布/四道验收）。

## ④ 冻结 exe（改代码改不到它）

Windows 在役控制台是 PyInstaller 冻结版，版本号编译进二进制：源码改到 787 它照样显示 786。
它自己带 `zmax_sync_client --apply` 的入口（控制台「🔄 版本同步」页 → 同一份 CLI），
所以升级路径是**在那台机器上跑同步/重打包**，不是从这边推文件。汇报时明确写
「该机冻结版仍是旧号，联网后打开版本同步页拉到新号」，不要把「源码已经是新号」说成「它已经是新号」。

## ⑤ 运行中的服务自报的版本（进程启动时加载的那份代码）

代码在盘上已是新号，**进程还是旧号** —— `curl /health` 回的 version 是它启动那一刻加载的常量。
实测：磁盘 787 而 `:8805/health` 报 `5.50.775`，同时首页/接口全是 787 ⇒ 用户说的「还是旧号」可能就来自这类服务卡片。

一次扫全部端口，别逐个手点：

```bash
python3 - <<'PY'
import urllib.request,re
for p in [8794,8798,8799,8802,8804,8805,8807,8810,8811,8812,8816,8819,8821,8888,8901,10082,10083]:
    for path in ("/health","/status","/version","/"):
        try: b=urllib.request.urlopen("http://127.0.0.1:%d%s"%(p,path),timeout=2).read(6000).decode("utf-8","ignore")
        except Exception: continue
        hit=sorted(set(re.findall(r"5\.50\.\d{3}",b)))
        if hit: print(p,path,hit)
        break
PY
```

- 结果 = 「服务自报旧号」清单。这一类**只能重启那个进程才变**，改文件无效；重启要用户点名，汇报写「代码已新、进程仍旧号，重启即可」。
- 🔴 **重启前先查它跑在哪棵树**: 监听端口的 pid 逐个 `readlink /proc/<pid>/cwd`，落在旧副本目录
  （`zmax_sync` / `zmax_map` / `zmax_550a` 之类）就是根因 —— 主树再新也不参与。再看 `systemctl cat <unit>` 的
  `WorkingDirectory` / `PYTHONPATH`，改到主树后 `daemon-reload` 再 restart；只 restart 不改 unit，只是把旧树重新拉起一遍。
- 反过来：所有服务都报新号而用户仍说旧号 ⇒ 去看 ③（发布物）④（冻结 exe）或 ⑤b（桌面窗口），不要在代码里翻。

### ⑤b 桌面控制台窗口（PyQt 那一个）

窗口里的号是**进程启动时载入的源码**。判据只有两条：

```bash
ps -o lstart= -p <pid>                      # 早于本次同步/改号时间 ⇒ 还是旧代码
xdotool search --onlyvisible --pid <pid>    # 哪个可见窗口属于它（同名窗口可能属于别的进程）
```

重起后用**截图回读**左上角/状态栏的版本串 —— 源码 grep 与「文件已改」都不算证据。窗口截图用：

```bash
ffmpeg -loglevel error -f x11grab -window_id 0x$(printf '%x' <wid>) -i :0 -frames:v 1 -y /tmp/gui.png
```

`xwd -id <wid>` 存出来的文件 PIL / ImageMagick 都读不了，别在那上面耗时间。

## ⑥ 数据源 JSON 里也藏着版本号

`sources/config/**/*.json` 里可能有 `"version": "v5.50.xxx"`（实测评估路线图 `iteration_roadmap.json`），
被某个页面读出来显示，同时它又是 engineering_db 的来源之一：

- 改它 = 改了唯一依据 ⇒ 必须 `engineering_db.py build` + `check`，否则下一次 check 报 `drift`。
- 改前 `cp` 备份；改后 `json.load` 回读确认 `meta.version` 已变、且 `"5.50.<旧>" in raw` 为 False。

## ⑦ 盘上的「部署戳」文件（VERSION.txt）被页面当版本读

`VERSION.txt`（`deploy_to_dzmax.sh` 用 `printf` 写一次：`vX.Y.Z  commit=<sha>  deployed=<时间>`）本不是给机器的，
却常被服务当本机版本读：`dashboard_server._local_version()` 就读它首行 ⇒ **大屏 `local_version` 永远报旧号**，
而 `update_checker` / 接口 / 页面全是新号。

固定修法（两步，缺一不可）：

1. 读取函数改成**优先读 `tools/gui/update_checker.py` 的 `CURRENT_VERSION`**（逐行找带 `CURRENT_VERSION` 那行取值），
   `VERSION.txt` 只做兜底；只重写戳不改逻辑，下次发版又陈旧。
2. 把戳本身重写成当前号 + 当前 commit，让兜底也是对的。

验收：`curl <port>/api/services | grep local_version` 应立刻是新号（该函数每请求热读，不用重启）。

## 历史文档里的旧号是正常的，不要「修」

全仓 grep 之后剩下的旧号应只落在：`CHANGELOG_v<旧号>.md`、`docs/**/memory/*.md`、README 与历史报告。
判据一句话：**能被人打开当「当前版本」看的才算显示面**；历史记录改了反而失真。汇报时单独列一句「其余命中均为历史文档」。

## 给用户一个不受缓存影响的核对入口

用户第二次说「还是旧版」时，争论「我改过了」没有意义 —— 在站点 root 放两个静态文件，他点开就能定论：

```bash
V=$(head -1 <agent包>/VERSION)
printf '%s\n' "$V" | sudo tee <web-root>/version.txt >/dev/null
printf '{"version":"%s","checked_at":"%s"}\n' "$V" "$(date '+%F %T')" | sudo tee <web-root>/version.json >/dev/null
curl -s http://127.0.0.1:<port>/version.txt
```

- 再逐页抓 HTML 里的号，证明「活着的页面里没有旧号」：对每个在跑端口 `urlopen('/')` 后 `re.findall(r"5\.50\.\d{3}")`。
- 扫完只剩两种解释：浏览器旧页面（缓存）与冻结 exe —— 直接把这两条摆出来，附带 `Ctrl+Shift+R` 与「那台机上线后点版本同步」。

## 汇报口径

逐个显示面报「显示面 | 实测值 | 证据（页面截图/接口返回/包内回读）」，不要合并成一句「已同步」。
拿不到 GUI/那台机器离线时写「未测」，并给出它联网后的动作。

🔴 **用户说「打开还是旧号」时，第一件事是搞清楚「打开的是什么」**：列可见窗口→pid→启动时间
（`xdotool search --onlyvisible --name '.*' getwindowname` + `xdotool getwindowpid`），别先重跑同步、也别先解释。
进程启动时间早于本次改动 = 它根本没加载新代码；这类只用「停 + 重起 + 截图回读」三件交差，源码 grep 不能当完工证据。

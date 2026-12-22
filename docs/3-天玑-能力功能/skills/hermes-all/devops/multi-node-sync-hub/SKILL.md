---
name: multi-node-sync-hub
description: "Use when 三台以上机器要保持同一套代码/技能, 或装包把 ~/.hermes/skills 擦掉了要合并回来。"
version: 1.0.0
author: Hermes Agent
license: private
metadata:
  hermes:
    tags: [sync, hub, fleet, skills, rsync, manifest]
    related_skills: [zmax-peer-jingjing-sync, cross-host-asset-transfer, linux-host-maintenance]
---

# 多端中枢同步 (hub-and-spoke)

## When to Use

- 用户说「你们要一起同步」「保持同步」，而节点 ≥3(创作源 + 服务站 + 工控机 + 同事的机器)
- 要把某一台刚改的代码/配置铺到其它几台，且以后一直保持一致
- 装完部署包后发现本机技能库数量掉了，要合并回来

三台以上节点(创作源 Windows / 服务站 550C / 工控机 / 同事的 Mac)要保持同一套代码与技能时,
**不要两两互推** —— 定一个中枢, 只有中枢发布, 节点只读 + 上报。两两互推是 N² 条链路,
而且每台都会拿自己的改动去覆盖别人。两节点场景用 `zmax-peer-jingjing-sync` 那套就够。

## 目录形态

```
<hub>:/home/<user>/zmax_sync_hub/
  manifest.txt      同步集(相对仓库根的路径, 一行一个)
  root/             权威副本 —— 只由中枢从主仓库 rsync 进来, 节点绝不写
  state/<node>.md5  各端上报的对账清单(status 的产物)
  skills/           技能副本, 节点只用来「补缺」
  README.md         协议本身(写成对端 agent 能读的说明, 它会自己看)
```

刷新权威副本只在中枢上做:
```bash
cd <主仓库> && rsync -a --files-from=<hub>/manifest.txt ./ <hub>/root/
rsync -a .hermes/skills/ <hub>/skills/
```

## 节点脚本: 四个动作

`status`(逐文件 md5 对比) / `pull`(**默认 dry-run, `-y` 才写盘**) / `report`(上报到 `state/<node>.md5`) / `all`(cron 用)。

铁律:
1. **`pull` 默认只打印差异**, 不加 `-y` 不动文件; 脚本**不删**本地文件(不带 `--delete`)。
2. **cron 只跑 status + report, 绝不自动 pull** —— 否则本地刚改的东西十分钟后被中枢版本静默覆盖。
   漂移追加到 `~/.zmax_sync_drift.log`, 人工看过再 `pull -y`。判据是 `一致=N 不同=0 本机缺=0`。
3. **技能只补缺**: `rsync -a --ignore-existing <hub>/skills/ ~/.hermes/skills/` —— 各端技能库是自己的资产, 永不覆盖。
4. **同步集排除运行态产物**(`cc_snapshot.json` 这类每次自己变的快照): 它会让 status 永远报 DIFF,
   属于"正确差异", 留在清单里等于每轮都在报假漂移。
5. 交付三证: 逐文件 md5 一致 · 本机 git 提交(改动可回滚) · `state/` 里已有本节点文件。

## 分发通道: 借中枢的静态站

中枢一般已经跑着 8888 静态站(nignx root 如 `/home/<user>/zmax_web/console`)。把 `zmax_sync.sh` 和
`README.md` 各 cp 一份进去, 对端一条命令接入:
```bash
curl -s http://<hub>:8888/zmax_sync.sh -o ~/bin/zmax_sync.sh && chmod +x ~/bin/zmax_sync.sh
ZMAX_ROOT=$HOME/<repo> ~/bin/zmax_sync.sh status
```
不用发文件、不用先配 scp、也不要求对方持有中枢的 ssh key —— 但 `status/pull/report` 本身走 rsync over ssh,
所以**真要同步那步仍需要对中枢免密**; 没 key 的节点先让中枢把公钥写进 `authorized_keys`。
验证分发通道: `curl -s -o /dev/null -w '%{http_code} %{size_download}B\n' http://<hub>:8888/zmax_sync.sh` 要 200 且字节数对。

**中枢不可达时给另一台机的单文件交付**: 已推到 origin 的东西直接走
`https://raw.githubusercontent.com/<owner>/<repo>/<branch>/<path>` —— 它不依赖内网链路, Windows 上
`curl.exe -O <raw-url>` 就能拿; 交付前用 `curl -s -o /tmp/x -w '%{http_code} %{size_download}B\n' <raw-url>`
回读并比字节(与本地 `wc -c` 一致才算发布成功)。8888 静态目录(`/agent/<name>/`)
作为内网兜底, 两者都放不误; 只要有两端都能用的证据, 别在这一步纠缠哪条路“更正统”。

## 写同步脚本本身的两个坑

- 🔴 **`while read` 循环里调 `ssh` 会吃掉剩余行**: ssh 不读 stdin 时会把 heredoc/清单里的后续行吞掉 ⇒
  14 个文件只处理了第一个, 输出 `一致=1` 看着像成功。循环内所有 ssh 加 `-n`; 更好是**一次取回全部**:
  `ssh -n <hub> "cd <hub>/root && xargs -a manifest.txt md5sum"` 落到临时文件, 再本地 grep 比对。
- **md5 命令要探测**: macOS 是 `md5 -q`, Linux 是 `md5sum | cut -d' ' -f1`, 别写死 —— 写 `md5of()` 分支,
  否则脚本跑到 macOS 节点上把所有文件判成 unknown/不同。bash 也要兼容 macOS 自带的 3.2(别用关联数组)。

## 装包会整体替换 `~/.hermes/skills` —— 先合并, 别让它擦库

`curl …/install.sh | bash` 这类部署包打印「技能已装入 ~/.hermes/skills」时, 常常是把整个目录换成包自带那套
(实测一个包用 51 个技能盖掉本机 330 个, 30 个分类掉成 14 个, devops 76→2)。**装完第一件事是数数**:
```bash
find ~/.hermes/skills -name SKILL.md | wc -l
ls -d ~/.hermes/skills.bak.* 2>/dev/null        # 安装器一般留了备份
```
合并(按技能目录名取并集, **同名一律保留本机版**):
1. `cp -a skills.bak.<ts> skills.merge_tmp` —— 以备份为底
2. 遍历现 `skills/` 的每个 `SKILL.md`, **目录名不在备份里**的才 `copytree` 进 merge_tmp(= 包带来的新技能)
3. 同名但内容不同的一律**保留备份版** —— 通用技能(hermes-agent / claude-code 这类)的差异多是版本措辞,
   本机那份才是自己沉淀过的
4. `mv skills skills.installed.<ver> && mv skills.merge_tmp skills`, 再数一遍应为 `旧 + 新增`
5. 旧目录留着当回滚面, 别当场删

判据: 前后 `find … -name SKILL.md | wc -l` 的差 = 新增技能数; 同名被覆盖过的用 `diff SKILL.md` 抽查。
顺手看一眼安装器还动了什么: `crontab -l`、`ls -lt /etc/systemd/system/*.service`、家目录 rc 文件。

## 跨网段时的定责

同步链路走哪条网段要写清楚再报。中枢若同时有产线网口和办公网地址, 从办公网到中枢能通、
而产线网段整段不通时: **同步不受影响, 但位姿/真机链路断了** —— 这两件事要分开报,
别让用户以为"同步成功 = 真机链路也在"。判据只认 `</dev/tcp/` 端口通 + 实际 rsync/scp 成功, 不看 ICMP。

### 中枢整机不可达时, 按这个顺序取证再开口

先说结论形状: 「中枢不在网上 · 本机网络正常」, 附下面逐级证据 —— 不要只说"同步失败".

1. **本机网关 + 外网**: `ping -c2 <gw>`、`ping -c2 223.5.5.5`。都通 ⇒ 不是本机断网, 把责任推到对端。
2. **有没有到那个网段的路**: `ip route get <hub>`。有 `via <gw>` = 有路由只是对端不回;
   `No route to host` = 本机根本没有那个网段的接口(典型: 只有 WiFi、产线 USB 网卡没插, `ip -br link` 只剩 wlan/lo/docker0)。
3. **逐端口打一遍**: `</dev/tcp/<hub>/<port>`, 一次覆盖 ssh + 全部服务端口(22/8888/8793/8797/8802/8811/8812/10082…)。
  全超时 = 整机不在网上; 个别通 = 服务层问题, 别混为一谈。
4. **地址漂了就先扫段, 但候选必须认身份**: 先扫本机 /23 的 22+8888; 找不到再扩到办公网常见段。
   扫到的候选逐台 `ssh <user>@<ip> 'hostname; hostname -I'` —— 端口开着不等于就是它,
   `no matching host key type` / `Permission denied` 的都要记成"已排除", 不能当同款。
5. **常驻隧道进程是旁证**: `ss -tnp | grep <tunnel pid>` 处于 `SYN-SENT` = 一直在重连,
   证明是对端不在, 而不是本机 ssh 配置/密钥错。对应的 relay/中继服务日志会报 `Connection refused`。
6. **用 git 主干当时间轴**: 中枢最后一次推送的 commit 时间就是它在线时间的下限, 比猜"什么时候断的"可靠。
7. 对端上线后再跑一次 `status`。挂探测就用「每 30s 试端口, 通了才跑 status」的脚本,
   不要挂"通了就自动 `pull -y`" —— 见下面 direction 那条。

### 中枢双地址 (550C 实例)

550C = Nodka-PTL-Demo, 两个地址指向同一台:
- `192.168.23.70` —— 产线网口, 本机 `enx*` 192.168.23.50 直连, **ssh/8888 都通**
- `10.163.149.123` —— 办公 WiFi 段, 走 10.163.147.254 网关时 **22/8888 全闭, ssh 超时**

判据: 本机外网通 + 到 hub 的网关 ping 通, 但 `/dev/tcp/<hub>/22` 和 ssh 超时 ⇒ 是**网段隔离**, 不是中枢下线。
先 `ip route get <hub>` 看走哪个网口, 再换另一地址试, 不要立刻判"中枢不可达"。

`zmax_sync.sh` 已改成候选链: `ZMAX_HUB_HOST` 指定优先, 否则按
`ZMAX_HUB_CANDS`(默认 `intel@192.168.23.70 intel@10.163.149.123`) 逐个 `ssh -n ... test -f manifest`, 通的那个即中枢。
别把单个 `10.163.149.123` 写死进脚本 —— WiFi 段一断全站同步就报"中枢不可用"。

## 清单漏依赖: 对账全绿也可能少文件

实测: 新版 `tools/gui/studio.py` 加了 `import portal_urls`, 但 manifest 里没有 `tools/gui/portal_urls.py`;
`status` 报 `一致=22 不同=2` 看着只差两个改动文件, 实际推过去后目标机**缺这个模块**, 只能走 except 退回硬编码候选链(功能静默退化)。

发布前多一步: 对每个要推的文件, 抓出它 import 的**本地同包模块**, 确认都在 manifest 里;
加新文件就同步追加进 `manifest.txt`(hub 侧一份即可, 节点每次 fetch)。
判据不止 `一致=N 不同=0`, 还要 `本机缺=0` **且** 目标机 `python -c 'import <模块>'` 不报错。

## 多目录 rsync 到同一台: 每个目录单独一条, 别多源写一个 dest

- 🔴 `rsync -a --update tools/ src/ deploy/ VERSION.md host:/home/x/zmax_550c/` 会把**每个带 `/` 的源目录的“内容”** 合并到目标根目录，而不是 `<root>/tools`、`<root>/src` —— 实测把 2200+ 个文件铺进运行根，污染/覆盖根目录。必须**逐目录指定目标**: `rsync -a --update tools/ host:<root>/tools/`；`src/`、`deploy/` 同理；顶层单文件单独传。
- 用 `--update` 后不要只看 exit 0：源文件比目标旧会被跳过。同步后逐个 `md5sum` 或 `rsync -rnc` 回读；`rsync -rnc` 忘带 `-a`/`-l` 会打印 `skipping non-regular` 噪声，过滤后再判差异；运行中会自动回写的 flow/hooks 文件被跳过时用 `scp` 或 `-c` 强制覆盖。
- 已经误铺进根目录要**先隔离不 rm**：按 `find <root> -maxdepth 1 -printf '%y\t%f\n'` 与主仓顶层/已知对方专有目录求差，把多出来的条目 `mv` 到 `_cleanup_<日期>_<name>/`，再按正确目录重同步；报告根目录顶层文件数前后对比。

## 推给中枢的落地位置是运行根, 不是 hub/root

hub/root 只是权威副本; 550C 真在跑的进程 cwd 是 `/home/intel/zmax_550c`(无 .git)。
一次同步要落三处并对齐 md5: 主仓库 → `hub/root/` → 目标机运行根。
覆盖运行根用 `rsync -a --relative --backup --suffix=.bak-<ts>`, 留回滚面; **不要顺手重启服务**。

## 拉取方向: 中枢可能是旧版

- 产线中枢机常长期停在旧版本, 曾出现 **hub 侧旧文件覆盖节点新版**(只能靠 revert 提交找回, 一个 revert 就 63 个文件)。
  所以 **从 hub 拉之前先对版本**: 三处版本文件 + `git log origin/main -1`, hub 版本低于本机就只 `report` 不 `pull`。
- 中枢够不着时, git 主干是可行的间接通道: 节点把内容推到 origin, 中枢上线后 `git pull` 即可。
  前提是**先与主干 merge 到 ahead=0/behind=0 再推**, 否则中枢拉到的是分叉中间态(缺一边的修复)。
- 推之前确认要推的是什么: `git diff --name-only origin/main HEAD | cut -d/ -f1-2 | sort | uniq -c | sort -rn`
  看清体积与目录, 别把数据快照/权重误推上去(交付件走数据盘/网盘, 不进代码库)。

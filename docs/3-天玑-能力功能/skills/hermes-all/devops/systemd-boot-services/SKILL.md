---
name: systemd-boot-services
description: "Use when 把脚本做成开机自启/常驻服务, 或 unit 起不来要排查。"
version: 1.0.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [systemd, boot, autostart, service, sysctl, verification, linux]
    related_skills: [linux-host-maintenance, linux-network-perf-boot, zmax-console]
---

# 把本机能力落地成"开机就跑 / 常驻"的服务 (落地 + 核验 + 坑)

## When to Use
- 用户说"以后每次开机都要做 X / 做成常驻 / 开机自启 / 加个服务"。
- 要把一次性的脚本(优化、监听、采集、推图、巡检)变成**不需要人记得跑**的东西。
- 服务起不来、日志是空的、`systemctl start` 没反应 —— 排查口径见 §4/§5。

## 1. 先选形态 (别把一次性的事做成常驻, 也别把常驻的事塞进开机脚本)
| 需求 | 形态 | 说明 |
|---|---|---|
| 内核参数/网络旋钮 | `/etc/sysctl.d/99-<名>.conf` | systemd-sysctl 开机自动应用, **不用写 unit**; 文件里写清"为什么留这条" |
| 开机跑一次就完(优化/预热/体检/台账) | unit `Type=oneshot` + `RemainAfterExit=yes` | `WantedBy=multi-user.target`, `After=network-online.target` |
| 长期在跑(监听/推流/守护) | unit `Type=simple` + `Restart=always` + `RestartSec=10` | 例子: AOI 裁减图实时推飞书 |
| 需要桌面/窗口/X 会话 | unit `Type=simple` + `Restart=no` | **GUI 只人工启动** (用户明确口径, 见 §5); 开机拉起用一次性启动脚本 + 存活盯, 不靠 Restart |

## 2. 三件套 (幂等, 可回滚)
```
/etc/sysctl.d/99-<名>.conf          # 只有内核参数才需要
<repo>/tools/<名>.sh                # 真逻辑: 应用 + 断言生效值 + 体检 + 落台账; 支持 --quick 等开关
/etc/systemd/system/<名>.service    # 薄壳: 只 ExecStart 调脚本, 不写业务逻辑
```
- **单一真源**: `ExecStart` 指向**仓库里的脚本**(git 可追溯)。不要再拷一份到 `/usr/local/bin` —— 两份副本必然漂移; 真要部署副本, 就在技能里写明"改完要重跑安装器"。
- 安装器做成脚本(可重复跑): `install -m644` / `install -m755` → `systemctl daemon-reload` → `enable --now` → **语法预检 `bash -n`** → 打印 `is-enabled/is-active`。
- 回滚一条命令写进 SKILL.md 交付说明: `systemctl disable --now X && rm /etc/sysctl.d/99-X.conf && sysctl --system`。

## 2b. 用户说「把 X 服务启动起来」= 要**常驻**, 不是要一个进程

不要在 agent 会话里用 `background=true` 起个进程就交付 —— 它会随会话清理一起消失(工具也拒 `nohup/setsid` 包装)。
用户这句就是「以后开机它也要在」的意思。
🔴 **先查是不是已经有单元/模板再动手**: `systemctl list-unit-files --no-legend | grep -iE '<名字>|<端口>'` +
`ls <repo>/tools/systemd/`。已经有就直接 `enable --now`; 没有才走下面的顺序 —— 先起一个会话内裸进程再改成 unit
会多一轮 kill, 而且那个裸进程占着端口, `enable --now` 直接撞 `Address already in use`。
实测顺序:

1. 模板写进仓库 `tools/systemd/<unit>`(与已安装件同内容; 已有同类 unit 就照拄其 `User/WorkingDirectory/日志路径` 风格);
2. `sudo install -m644 <模板> /etc/systemd/system/ && sudo systemctl daemon-reload`;
3. 停掉手工起的那个: **pid 按端口取** `ss -ltnp | grep ':<port> '` → `sudo kill <pid>`。
   会话里拿到的后台 pid 常是 `/bin/bash -lic …` **包装**, 真正的监听者是它的子进程 —— 杀包装会留下占端口的孤儿, 后面 `enable --now` 直接撞 `Address already in use`;
4. `sudo systemctl enable --now <unit>` → `is-enabled` = `enabled` · `is-active` = `active` · `ss -ltnp` 见新 pid · 日志末行有业务输出(§3 四件套);
5. **自愈当场验**: `sudo kill -9 <新pid>` → `sleep 7` → `is-active` 仍 active 且 **pid 变了**; 不方便重启整机时, `ls /etc/systemd/system/multi-user.target.wants/ | grep <unit>` 就是开机证据;
6. 交付口径(§5): 服务名 + `is-enabled/is-active` + 真 pid + **逐 URL 回读码** + 外网入口 + 回滚一条命令。
   别只说"已启动", 用户问的下一个问题是"重启后还要不要我手动点"。

## 3. 核验 = 四件事都要有 (缺一件就是"看起来起了")
```bash
systemctl is-enabled <name>.service      # 开机会不会自动跑
systemctl is-active  <name>.service      # 现在活着吗
sudo tail -5 /var/log/<name>.log         # 它自己说了什么 (不是"我以为")
journalctl -u <name>.service -n 20 --no-pager   # 起不来时的真原因
ls -lt <repo>/reports/<名>_*.jsonl       # 真产物: 每跑一次追加一行台账
```
**手工复跑必须走同一代码路径**(`systemctl restart <name>` 而不是手动 `bash 脚本`)—— 否则你验证的不是开机那条路。
一键核验: `scripts/verify_service.sh <unit名> [日志路径] [台账glob]`。

## 4. Pitfalls (全是实测踩过的)
| 坑 | 症状 | 修法 |
|---|---|---|
| 脚本没有可执行位 | unit `status=203/EXEC`, 无日志 | `chmod 755 <脚本>` (write_file 落地默认不是 +x) |
| `RemainAfterExit=yes` 时 `start` 不重跑 | 改了脚本, `systemctl start` 却没有任何新日志 | 用 `systemctl restart` |
| Python 输出被缓冲 | 日志文件**空的**, 但进程明明在跑 | unit 里 `Environment=PYTHONUNBUFFERED=1` (print/watch 型脚本必须) |
| 日志不知道去哪 | `journalctl` 里没有业务输出 | 显式 `StandardOutput=append:/var/log/<名>.log` + `StandardError=append:...` |
| 开机竞态 | unit 起来了但网还没好, 首轮全失败 | `After=network-online.target` + `Wants=network-online.target`, 脚本内每步带超时且失败不阻塞开机 |
| 失败拖死开机 | 机器卡在启动 | oneshot 脚本只做"尽力而为"(`|| true` + 单项超时), 用 `SuccessExitStatus=0 1` 兜住非致命退出 |
| GUI 被"自动重启"骚扰 | 关掉窗口 5s 又弹回来 | GUI unit 一律 `Restart=no` (用户 2026-09-17 定档: 控制台只人工启动) |
| 改完 sysctl 不核验 | 以为生效 | 脚本里改完立刻 `sysctl -n` 打印真值, 并写进台账 |
| 目标路径写死机器名/临时目录 | 换机器就崩 | 路径全部绝对且来自仓库根 |
| **常驻守护的真逻辑放 `/tmp`** | 重启/清理后脚本与进程一起没了, 下游数据**静默冻结**很久才被发现 | 常驻逻辑一律进**仓库 + unit**(`ExecStart` 指仓库路径); `/tmp` 只准放一次性临时脚本, 且仓库留档一份 |
| **unit 里写死了命令行开关** | 改了脚本默认值, 重启后行为**没变** | `ExecStart` 的参数**覆盖**脚本默认值 ⇒ 改前先 `grep` 单元里那个开关, 改**单元** + `daemon-reload` + `restart`; 只改代码默认值等于没改。**同类但更隐蔽的一种: 单元带 `Restart=always`** ⇒ 杀掉那个散跑的裸进程**不会换档**, systemd 立刻按 `ExecStart` 把旧档拉回来(观感=「改完开关重启后行为没变」, `ps` 里新进程 ppid=1 像什么都没发生)。换档唯一路径 = 改单元文件 → `daemon-reload` → `restart`；仓库模板 `<repo>/tools/systemd/<unit>` 与已安装的 `/etc/systemd/system/<unit>` 是**两份**, 先 `diff -q` 再一起改, 否则改了模板而真正生效的是旧安装件。**`Environment=` 里的变量值是同一个病**: 只改文件 + `restart` 不生效 —— `Restart=always` 会拿**内存里的旧 Environment** 把进程拉回来, 现象与"改了没生效"一模一样。判据必须读 `/proc/<pid>/environ` 里那一项的值(`tr '\0' '\n' < /proc/<pid>/environ | grep '^KEY='`), **不是看 unit 文件**; 对不上就是漏了 `daemon-reload`。同理, 下游脚本自己的 `export` 优先级可能高于单元 —— 三处(启动脚本 / unit / 代码缺省)同口径才对 |
| **多个 drop-in 都改 `ExecStart`, 自己的不生效** | 自己写的 `30-xxx.conf` 里明明有 `ExecStart=` + 新命令行, `systemctl cat` 里也看得见, `daemon-reload` + `restart` 后**行为完全没变**(`show -p ExecStart` 还是旧 argv) | drop-in 按**文件名字典序**依次应用, 后应用的 `ExecStart=` 会清掉前面的 ⇒ 已有 `zz-*.conf` 会**永远盖住** `30-*.conf`。定式: 先 `ls -l /etc/systemd/system/<unit>.d/`, 把自己的文件命名成**排序最后**(`zzz-…`), 再 `daemon-reload` + `restart`; 判据只认**生效值** `systemctl show -p ExecStart --value <unit>` — **`systemctl cat` 会把所有片段都打出来**, 看着像"我那行也在"，这是这个坑最容易骗人的地方。另: 若项目模板/安装器也生成同名文件, 改完两边一起对。🔴 **同一个 `Environment=KEY` 被两个 drop-in 各写一次时是同一条排序规则**: 字典序后者胜 —— 实测已有的 `zz-direct.conf` 里 `Environment=D405_FPS=30` 盖掉了新加的 `hd.conf` 里的 `15`, 服务照旧跑 30(于是带宽超限、`Frame didn't arrive`), 而两份文件 `systemctl cat` 都能看到, 极像“我的配置没写对” ⇒ 自己的 `Environment=` 要么直接改那份已存在的 `zz-*.conf`, 要么把文件名排到最后(`zzz-*.conf`); 判据只认进程真实生效值 `tr '\0' '\n' </proc/<pid>/environ | grep '^KEY='` 与 `systemctl show -p Environment --value <unit>`, **不是看 unit 片段** |
| **用户能在运行时改的状态被 unit 常量覆盖** | 页面/接口上切过的档(关掉某一路、换源、选设备)只在本次进程内有效, 任何一次重启(含守护自愈)就"自己变回去了", 而代码里看不出错 | unit 里写死的 `--<opt> usb` 这类常量比持久化档优先级高。定式 = unit 传一个**回落哨兵值**(`--<opt> auto`), 由程序读落盘档; 且启动兜底逻辑要**显式排除"关闭"档**(关闭档常常 `dev=-1`, 与"设备不在位"不可区分, 会被兜底成默认值抢回设备/资源)。完工验收 = `restart` 后回读**持久化档与运行时状态仍是用户选的那个**, 只测"当场切换"等于没测 |
| **依赖写成 `Requires=`** | 重启被依赖方会**连带重启**依赖方 | `Requires=` 是双向生命线(停/重启都传播)。若依赖方的"身份"是**启动时才生成**的(内网穿透的公网 URL、会话级地址/端口、一次性 token), 硬依赖会把它换掉 ⇒ 已发出去的链接、已烧进客户端的地址**全部失效**。定式: 用 `Wants=`(软依赖), 只有确实要"被依赖方死了我也停"时才用 `Requires=`。排查症状: 服务全 `active`、本地直连正常、而**经中间那条链路稳定失败** |
| **停掉一个被守护驱动的负载时只调了它自己的 API** | 停完几秒它自己又回来了(`on=true`、fps 恢复), 看上去"停不掉/自己重启" | 那类负载常由**另一个 unit 定期 `POST /start` 拉起**。定式 = `systemctl stop+disable <驱动 unit>` → 再停进程内的任务 → **间隔 ≥3s 连查 3 次**状态都是停的才算停; 只看一次 stop 的返回体就报"已停"必翻车(先 `systemctl list-units | grep -i <关键字>` 把驱动找出来) |
| **腾 GPU / 端口 / 独占设备时只 `kill` 那个 pid** | `nvidia-smi` 当场回落(2%/263MiB), 你报“已停、等用户点名再起”; 十几分钟后 GPU 又 100%、进程名一样而 **pid 全变了** —— 是 unit 的 `Restart=always` 拉的新实例, 先前那句“服务已停”整个失效(用户会以为页面没数据是你停的, 而其实已自愈) | 定式 = `systemctl list-units --state=running 'zmax-*'` 先找出承载该进程的 unit → `systemctl stop <unit>`(**不要 `disable`**, 训练完还要能起回来) → **隔 10s 回读** `nvidia-smi --query-compute-apps=pid` + 逐 pid 读 `tr '\0' ' ' </proc/<pid>/cmdline` 确认还是不是同一批 → 才报“腾出来了”。反方向同样要用 pid 判: 收工时看到进程“又回来了”且 **pid 与 killed 的不同** ⇒ 是自愈, 直接报“systemd 已拉回、无需手动恢复”, 不要让用户去点名起服务 |
| 用 `ps -o pcpu` 判断"谁在抢 CPU" | 早已空转的进程仍显示 130%+, 结论整个反过来 | `ps` 的 `%CPU` 是**进程生命周期均值**, 不是瞬时值 ⇒ 换成 `uptime` 的 load、`top -bn1 | head`、或服务自己 `/health` 的 duty/fps; 报告里别拿均值当"现在在吃" |
| 只测一条链路就下结论 | 本地 ok / 经代理失败 | 本地与服务状态都绿时, **先查中间层自己的状态**(隧道日志里的当前 URL、代理日志里的拒绝原因)——中间层会自己换地址/自己拒绝, 不是被服务的错 |
| **见到 `failed (Result: timeout)` 就赶紧重启** | 其实活已经干完了, 重启白折腾还把在跑的东西拆掉; 或反过来把 failed 当成"服务挂了"报给用户 | 超时判 failed ≠ 没干成: 长链 oneshot(起容器 + `docker exec` 拉常驻进程 + `systemctl restart` 别的单元)最容易在**最后一步**撞 start 超时被 TERM, 而前面几步的产物全在。先取证真实产物 `docker ps` + `docker exec <容器> ps -eo pid,etime,cmd \| grep <目标进程>`, 在跑 ⇒ 只 `sudo systemctl reset-failed <unit>` 清状态即可(**reset-failed 不重启任何东西**)。报"单元全绿/没有故障"之前也要跑这一步, 否则会把清理态当故障、或把 failed 当成已修 |
| **重复造一个基础设施 unit(共享上网/转发/路由)** | 新建 NAT/转发 unit 后 `disable --now` 它, 整段局域网当场断网(正在生效的 `MASQUERADE`/`FORWARD` 规则被它的 `ExecStop` 一并删掉) | 动手写 unit 前先 `systemctl list-unit-files --state=enabled --no-legend '<前缀>*' \| grep -iE 'nat\|forward\|route\|proxy'`: 已有的那个往往才是超集(实例: `zmax-lan-nat.sh` 除 MASQUERADE 还带两条 `FORWARD ACCEPT`, 只抄 `ip_forward + MASQUERADE` 会漏)。真要收掉自己那份: `disable --now` 之后立刻 `systemctl restart <原有 unit>` 让幂等脚本把规则补回, 再回读 `iptables -t nat -S POSTROUTING` 并从对端 `ping` 公网 IP 复测 —— `is-active=active` 不能证明规则还在。**自己写的 oneshot 不要带 `ExecStop` 删共享规则**, 规则归属方是原有的那个 unit |

## 4b. 在别人的设备上装 unit: 本体放项目隐藏目录, `/etc` 只放软链

用户要求「不要在 X 上新建文件, 所有文件都放项目那一个隐藏目录」时, 仍能正经开自启:

```bash
# 脚本 + unit 本体全在那个隐藏目录 (例: /home/<user>/.zmax/{rs,systemd,logs})
sudo systemctl link /home/<user>/.zmax/systemd/<svc>.service    # /etc/systemd/system/ 下只生成一个 symlink
sudo systemctl enable --now <svc>.service
ls -l /etc/systemd/system/<svc>.service                        # 确认是 → .zmax/... 的链接, 不是拷贝
```

- `systemctl link` + `enable` = 开机会起 (`multi-user.target.wants/` 里出现链接), 而实体文件不在系统目录 ——
  满足"单一路径"要求; **报告时把这条说清楚** (systemd 强制要求在 `/etc/systemd/system` 有个入口, 软链不算放文件)。
- 🔴 **`is-enabled` 回 `linked` 不等于开机会起**: `linked` 只表示 unit 文件是软链、**还没装进 `*.wants/`**,
  这种单元 `is-active` 会一直是 `inactive`, 而 `list-unit-files` 里却能看到它 —— 极易被当成"服务存在, 只是暂时停了"。
  实测一个相机发布件就这样 12 小时没人拉, 下游“采集链”一直拿旧帧。定式三连:
  `is-enabled` 要 `enabled`(**不是** `linked/disabled`) + `is-active` 要 `active` + `ls /etc/systemd/system/multi-user.target.wants/ | grep <svc>` 有链接;
  修法 = `systemctl link` 之后再 `systemctl enable --now <svc>`(link 自己不会 enable)。
- **没有上游就不空转用 `Requires=`**: 汇总/转发类服务 `Requires=<数据源服务>` + `After=`, 源死它也停
  (实测 D405 发布件被 kill 时, 转发件跟着停, 不会挂着个 8792 回空)。
- 🔴 **`systemctl disable` 一个 `link` 进来的单元会删掉 `/etc` 里那条软链**(实体在隐藏目录里没丢, 但
  `/etc/systemd/system/<svc>.service` 不见了, 之后 `is-enabled` 直接报 `No such file or directory`, 很像"unit 被删了")。
  两个互斥单元要换档时定式 = `systemctl stop <旧的>`(需要彻底禁就 `disable`, 但先 `cp` 一份内容) →
  `link` 新的 → `daemon-reload` → `enable --now` → `ls -l /etc/systemd/system/<svc>.service` 确认是链接。
- 🔴 **独占设备的服务换档要先"放设备"**: 相像这类独占 USB 设备的发布件, 只 `kill` 进程没用 ——
  `Restart=always` 会把它拉回来抢设备; 新进程当场报 `Input/output error`(errno=5)。定式 = `systemctl stop`
  → 等 **10~12s** 设备释放(必要时 `sudo fuser -v /dev/video*` 看还有谁占着) → 再起新件。
- 🔴 **用密码喂 `sudo` 时, 不要把 heredoc 和 `printf <pw> | sudo -S` 写在同一句**: 两者的 stdin 会打架,
  heredoc 的内容根本进不了 `tee`, 而密码被当成文件内容写进去(实测 unit 文件里只剩 `ts123`)。
  定式 = 以目标用户用 heredoc 写文件 → `sudo` 只用于 `systemctl link`/`daemon-reload`/`restart`;
  写完后 `cat` 回读文件头两行验明没写错东西。
- 🔴 **一条命令里每个 `sudo` 都要带 `-S`，漏一个就静默不写**: 非交互 ssh 下 `sudo tee`/`sudo mkdir`/`sudo cp` 报
  `sudo: a terminal is required to read the password`；若它排在 `;`/`&&` 链中间，**文件根本没写成，而后面那句
  `printf pw | sudo -S systemctl restart` 照样成功** ⇒ 服务拿**旧配置**重启了，现象与“改了没生效”一模一样。
  判据: 重启后**回读落盘文件**(`cat` 那个 drop-in) + 看进程真实生效值(`systemctl show -p Environment` 或
  `/proc/<pid>/environ`)；更快的旁证 = **服务自己的报错文案里还是旧参数**(实测仍报打不开 `/dev/video2`，而目标是 video3)。
  另: drop-in 目录 `…service.d/` 不存在时 `tee` 同样失败 ⇒ 先 `mkdir -p` 再用 `sudo -S` 写。
- **自愈要当场验**, 不要只写 `Restart=always`: `pkill -f '<脚本>'` → `sleep 6` → `systemctl is-active` +
  端口 `curl` 回 200 + 新 pid 存活 = 真自愈。不能重启整机验开机时, 用 `is-enabled` + `wants/` 链接存在作开机证据。
- **目标机刚重启过、原来那套栈没自启时, 先量三样再动手**: `ros2 topic list | wc -l` (=0 就是没发布者)、
  `ss -ltn | grep <端口>`、`systemctl list-units | grep -i <关键字>`。别急着改自己的消费者代码。
- **缺发布者时用直采补件, 别去装 ROS 包**: 相机这类用 `pyrealsense2` 直采 + `sensor_msgs/Image` 发到原话题名
  (20 行脚本, 与原有转发件同住隐藏目录), 再用 `lsusb` 确认硬件在位 (例 `8086:0b5b` = Intel RealSense)。
  注意 `python3 -c 'import rclpy'` 要 source 过 ROS 才通; 找不到 `realsense2_camera` 包是常态, 不影响这条路。

## 4c. 「看着在重启」时先读**退出码**, 它直接告诉你是哪一类病

`systemctl is-active` 只会说 `activating (auto-restart)` —— 但这一个态对应好几种完全不同的病因,
`systemctl status -n 3` 那行 `(code=exited, status=NNN/XXX)` 才是证据:

| 退出码 | 真因 | 修法 |
|---|---|---|
| `209/STDOUT` | systemd **打不开 `StandardOutput=append:<路径>`** (父目录不存在/无权限) | 先 `mkdir -p` 那个日志目录再 `restart`。注意: 这时日志文件里**一个字都没有**, 应用自己的报错根本不会出现 —— 别去代码里找 bug |
| `1/FAILURE` + 日志只有一行 fail-closed 提示 | 脚本自己拒跑: 常见是**secrets 文件在这台机上压根不存在**(新迁过来的机器只同步了 unit, 没同步 `zmax_data/secrets/`), 而 unit 的 `Environment=` 只带了间隔/token 以外的参数 | `mkdir -p <repo>/zmax_data/secrets && umask 077` 写文件 → `chmod 600` → `restart`; token 值从原机 secrets 里取, **不要写进 unit 正文**(会漏进日志与 git) |
| `1/FAILURE` + 日志尾部 `OSError: [Errno 98] Address already in use` | **两个 unit 的 `ExecStart` 一模一样**，先起的那个已占端口 ⇒ 后起的永远绑不上，`NRestarts` 能涨到几千。现象不仅是“服务挂了”：依赖它的页面/按钮**也一起没响应**（请求落在刚起/刚死的进程上） | `systemctl cat A B \| grep ExecStart` 对比 + `ss -ltnp \| grep :<port>` 看是哪个 unit 在听 ⇒ `systemctl disable --now` 掉重复的那个。journal 里只有 `Started …` / `status=1/FAILURE`，**真因只在 unit 自己 `StandardOutput=append:` 那个文件尾部** |
| `217/USER` + 日志 `Failed to determine user credentials: No such process` | unit 里的 `User=`/`Group=` 在本机**不存在**(典型: 从另一台机整包拷过来的 unit 带着 `User=intel`, 而本机只有 `ubuntu`) ⇒ 主进程连启动都没到, 所有 `ExecStart` 检查都"通过"却永远起不来 | 见 §4f: 先 `grep -l 'User=\|/home/<别的用户>' /etc/systemd/system/*.service`, 批量改成本机用户与路径, 再 `daemon-reload` |
| `203/EXEC` | 脚本无可执行位 / 路径不存在 | `chmod 755`, 或看 unit 里路径是否指向旧 checkout |
| `255` | 隧道类 unit: 远端拒绝/端口被占 | 见 §7 |
| `75` + `RestartForceExitStatus=75` + 每 5s 一轮 | **user 与 system 两个作用域装了同名 unit**, user 那个一启动就 exit 75, 而 `RestartForceExitStatus` 把它当"需要重启的退出"⇒ 无限重启, `NRestarts` 涨到几十、每轮烧 1s+ CPU, 而真正的服务在 system 作用域里好好跑着 | `systemctl --user list-units \| grep <名>` + `systemctl list-units \| grep <名>` 两边都查(**只看一边会以为它坏了/好了**); 保留在跑的那个作用域, 卸掉另一个(`systemctl --user disable --now` / 卸载命令), 卸完确认 `--user` 侧 `inactive` 且**原 pid 未变** |

验收固定三样, 缺一不算修好: `is-active` = `active` · `NRestarts` 隔 20s 两次**不涨** · 日志末尾出现业务自带的那行成功提示
(例: `📡 实况推送 → https://<domain>/xxx.php (每 1.0s)`)。只看到 `active` 就报“修好了”会在下一轮重启时打回原形。

### 跨 Python 版本往远端 venv 补包 (实测坑)

远端 venv 与手边解释器版本不一致时, **不能拷 site-packages** —— 带编译产物的包(如 `cyclonedds`)是 `cp3XX` ABI 绑定的,
`3.11` 拷到 `3.12` 只会 `ModuleNotFoundError`, 看起来像“装了但没生效”。也不要指望远端能上 PyPI(内网常被禁)。
定式 = 在手边机器上**下载目标版本 + 目标平台的 wheel**, 再离线装到远端:
```bash
# 远端: python3 -V 拿到 3.12 → 手边下载 cp312 / manylinux2014_x86_64
python3 -m pip download <pkg> -d /tmp/w --no-deps --only-binary :all: \
  --python-version 3.12 --platform manylinux2014_x86_64 --implementation cp --abi cp312
scp /tmp/w/*.whl <远端>:/tmp/
# 远端: 用**目标 venv 自己的 pip** 离线装, 再用“导入 + 建对象”验, 不看 pip 退出码
<venv>/bin/pip install -q --no-index /tmp/<pkg>-*.whl
<venv>/bin/python -c "from cyclonedds.domain import DomainParticipant; print('ok')"
```
装之前先确认那个 venv 的版本 (`<venv>/bin/python -V`) —— 猜错 ABI 只会得到一样的 `ModuleNotFoundError`。

🔴 **不要逐包 `--no-deps` 扒**: 那样拿到的只是你点名的那几个包, 依赖闭包(以及包之间的版本约束)全靠猜,
实测会撞 `Could not find a version that satisfies the requirement huggingface-hub<2.0,>=1.5.0` 这类错 ——
因为手边缓存的 hub 版本是新的, 而旧 `transformers` 不许。定式: **整条闭包一起下**(不加 `--no-deps`, 只加目标版本/平台/abi),
让 pip 按**目标解释器**求解一遍:
```bash
pip download --only-binary :all: --python-version 3.12 --implementation cp --abi cp312 -d /tmp/w transformers
# 目标机: pip install --no-index --find-links /tmp/w transformers
```
验收不能只看安装退出码: `python -c 'import <包>; print(<入口类>)'` + 真实用一次(如从本地目录 `local_files_only` 加载权重)都要过。

## 4d. `active` ≠ 健康: 构造失败会一直重试到天荒地老

常见的一类假活: **进程在、端口在听、`is-active` 回 `active`，但服务内部的“构造”一直失败**。
只要构造包在 `while True + sleep(3)` 里、而错误只是记进一个状态字段，systemd 就永远不会 `failed`，
`NRestarts` 也不涨 —— 从外面只能看到“服务好好的、就是一帧也不出”。

实测签名 (渲染类服务):

```
/status.json  {"ok": false, "n": 0, "gold_px": 0, "err": "构造失败(3s 后重试): FatalError: gladLoadGL error"}
下游真值       tcpL = []  tcpR = []            # 全空
systemctl      active                          # 完全看不出问题
```

🔴 **“无限重试”不等于自愈**: 需求是个**一次性授权**而不是“等一下就会好”的东西时，错过就永远补不上。
典型 = 需要图形会话的服务 (`DISPLAY=:0` + GLFW/OpenGL/相机): unit 在 `multi-user.target` 阶段就起来了，
那时**桌面会话还没把 X 授权给服务进程** ⇒ 拿不到 GL 上下文 ⇒ 一直重试。开机 3.5 小时零产物。

定式排查顺序（别先去改业务）:
1. **看业务自检字段**，不看 `is-active`: `curl -s 127.0.0.1:<port>/status.json` 的 `ok/err/n` + 下游真值文件是否为空;
2. **区分“环境没就绪”与“驱动/硬件坏了”**: 用**同一个 venv + 同一个 DISPLAY** 在交互 shell 里重跑那一小步
   (例: 建一个最小 mujoco `Renderer`、或直接开一次 GL 上下文) 应成功 ⇒ GL/GPU/驱动没问题，
   是**服务进程拿不到上下文**; 顺带 `nvidia-smi` 看显存/占用排除“被别的进程占着”；
3. **重启一次并回读业务字段**: `sudo systemctl restart <unit>` → `ok:true` · 计数 `n` 递增 · 标定/健康字段有值 · 下游真值非空，
   才算真恢复（`is-active=active` 不算）；
4. **装看门狗，别只指望 `Restart=always`** —— 它永远不触发，因为进程永远不退出。

看门狗定式 (`<unit>-watchdog.service` + `.timer`，实测可用):

```ini
# .service — Type=oneshot, ExecStart 指向仓库里的脚本 (三件套同前)
# .timer  — OnBootSec=120 (给桌面会话/依赖留时间), OnUnitActiveSec=60, AccuracySec=5s
```

脚本只读业务自检，不发任何业务指令，判两个条件 (任一满足 `STRIKES=3` 次才动手):

| 条件 | 含义 |
|---|---|
| `ok != true` 且 `err` 非空，连续 N 次 | 构造一直失败 (本例: GL 上下文) |
| 计数 `n` 连续 N 次没前进 | 进程在、渲染/采集线程死了 (第二种假活) |

纪律: ① **只读 `/status.json`**，绝不碰 `/control`/下发接口（看门狗自己不能变成执行者）;
② **要 N 次确认**，不要一次失败就重启（瞬时光帧/慢启动会被误杀）;
③ **重启后回读** `ok/n` 并打出来，回读不过就返回非 0（让 timer 日志里能看到持续失败）;
④ 状态文件放 `/run/<name>_wd.json`（重启机自动清），记 `bad/last_n/same_n/restarts/last_restart`;
⑤ 正常态跑一次应只打印一行 `ok n=... ` 且**不重启** —— 这是验收的第一步。

补充: 依赖图形会话的 unit 最好同时加 `After=graphical-session.target`（能减少抢跑），
但**不能只靠它** —— 用户可能从未登录图形会话，看门狗才是兜底。

🔴 **报给用户的顺序**: 这类故障现场的话是「**某个东西一动不动**」，极易被归因成“动作值不对/算法没算”。
所以先报**生产端健康**（`ok/n/err` + 下游真值是否为空），再谈动作数値 —— 且要明确说“这不是下游参数的问题”。

## 4e. 「机器/页面莫名变慢」先扫崩溃重启的 unit —— 它不会报任何错

现场话是「控制台/页面怎么这么慢」, 不是「服务挂了」, 所以没人去看 unit。而一个卡在 auto-restart 的 unit
既不是 `failed`、也不出现在 `ps` 的应用名里 (每次只活几秒):

```bash
for u in $(systemctl list-units --type=service --all --no-pager | awk '$1 ~ /^<前缀>/{print $1}'); do
  printf '%8s  %s\n' "$(systemctl show "$u" -p NRestarts --value)" "$u"
done | sort -rn | head -5
echo '--- 它到底在跑什么' 
systemctl show -p ExecStart --value <嫌疑 unit>
```

实测: 一个 unit `NRestarts=18108`、每 ~9s 一轮, 每轮 import 重框架/加载模型吃 **~10s CPU + 425MB**, 然后 exit 1
(端口被**手工起的那个进程**占着, 不是另一个 unit) ⇒ 机器 load 17、用户感知「页面很慢」,
而 `is-active` 只是 `activating (auto-restart)`, `ps` 里只看得到那个正常服务的手工进程 (ppid=1, 分辨不出谁起的)。

定式:
1. 止血 = `systemctl stop <unit>`(手工进程继续服务, 用户无感), 然后看 `NRestarts` 冻住 —— 这就是证据;
2. 正名要用户点头: 停手工进程 → `systemctl start <unit>`(会断几秒), 否则重启机器后仍然是两条路径打架;
   ⚠️ 单元带 `Restart=always` 时**不必**再 `start`: 停掉手工进程后它自己会在 ~10~15s 内拉起新实例。
   验收看三样(不是看 `is-active`): `NRestarts` 隔 20s 两次**不涨** · `ss -ltnp | grep :<port>` 的 pid **变了且 ppid=1** ·
   业务接口真出数(帧计数在涨/尺寸变了)。只看到 `active` 就报"已接管"，下轮重启又会打回原形;
3. 报告三件: **NRestarts 数字 · 每轮 CPU/内存 · 端口被谁占着**(`ss -ltnp | grep :<port>` + `/proc/<pid>/cmdline`);
   只说"有个服务在重启" 用户无法判断要不要动手。

## 4f. 从另一台机拷 unit: 必须过一遍用户/路径映射, 否则全组静默死

把源机(Intel/550C 这类)的 `zmax*.service` 整包 `tar` 过来解压到 `/etc/systemd/system` 是**破坏性**的:
它同时覆盖了本机同名 unit, 而源机 unit 里写死了 `User=<源机用户>` 与 `/home/<源机用户>/...`。
结果 = `217/USER`, 一台机上几十个服务全挂在 `activating (auto-restart)`, 而 `ExecStart` 那个二进制"存在"、
`systemd-analyze verify` 也只抱怨无关的键 —— **看不出是这个原因**。

定式:
```bash
# ① 先备份, 再统计面
sudo mkdir -p /root/unit_bak_$(date +%Y%m%d_%H%M)
grep -l '/home/<源机用户>\|User=<源机用户>' /etc/systemd/system/*.service | wc -l
# ② 改写: 路径 + User/Group 一起换 (写成可重跑的脚本, 别手改几十个)
#    /home/src/zmax_proj -> /home/<本机用户>/<本机仓库>
#    /home/src/<专用venv>  -> 本机等价 venv (没有就记下来, 别硬指)
#    User=intel -> User=<本机用户>
# ③ daemon-reload -> 只重启一个验证 -> 再放其余
sudo systemctl daemon-reload && sudo systemctl restart <一个关键unit> && systemctl is-active <它>
```

- 🔴 **改写后回读 `ExecStart` 指向的文件是否真存在**, 不要只看 `is-active`: 路径映射对了但那个脚本在本机没有(源机特有的构建产物),
  服务会以 `status=2/INVALIDARGUMENT` 或 `203/EXEC` 反复重启 —— 这类"缺件"要单独列成清单报给用户, 不要静默跳过。
- 🔴 **运行中的进程不会因为 `daemon-reload` 换掉**: 它们还跑着旧内存镜像。改 unit 只保证"下次重启能起对";
  要不要当场重启由用户点名(尤其运动/真机相关 unit)。
- 🔴 **同名不同物**: 两台机上的 `<x>_server.py` 可能一个是服务汇总(27KB)、一个是静态文件服务(3.6KB)。整包拷贝前先 `ls -l` 比大小/`head` 比首行;
  平台特定项(nginx 配置、docker 镜像、各机独有的数据副本)一律**不进**跨机拷贝清单。
- 把这段做成仓库里的 `tools/<proj>_unit_port.sh check|apply`(带备份 + 映射表 + ExecStart 存在性检查), 下次同步 unit 直接跑它, 不靠记忆。

## 4g. 网关/反代地址 502 = 上游裸进程没起, 不是网关坏了

现场话是「http://127.0.0.1:<网关>/go/<名字>/ 怎么打不开了」。三条命令定责, 不要动网关:

```bash
ss -ltnp | grep ':<网关端口> '                              # ① 网关自己在听? 在 + 下面 502 ⇒ 网关没事
curl -s -i http://127.0.0.1:<网关>/go/<名字>/ | head -3      # ② 502 + {"err":"ConnectionRefusedError: [Errno 111]"}
grep -A8 '"name": "<名字>"' services/registry.json         # ③ registry 给的 port / unit 字段
ss -ltn | grep ':<上游端口> '                                # ④ 上游在听吗
```

- 上游没听 ⇒ 它是**裸进程, 开机没起**(registry 里 `"unit": null` 就是线索)。修法 = 给上游落 unit +
  `enable --now`(§2b 同一套), 再回读**经网关的那个 URL** 200 —— 网关的 `/go/` 是每次请求现查注册表/现连上游(实测不用重启网关, 上游起来后同一秒就通)。
- 🔴 **registry 的 `health` / `unit` 字段经常与真值不符**: 实测 `health` 写 `/health` 而真实路由是 `/healthz`(前者 404, 后者 200), `unit` 写 null 而它本该由某个 unit 托管。
  真值来源是**服务自己启动日志那一行**(它自己打印 `看板 / · 实时 /api/se3 · 健康 /healthz`), 不是 registry 文案。验完把 registry 改对, 否则健康聚合/服务门户长期误报“服务挂了”。
- 🔴 **改 registry.json 只文本改那两行**(patch 工具), 不要 `json.load` → 改 → `json.dump`: 原文件缩进 2 空格, 重写会整篇翻新(实测 298 行 diff), 真改动被淹掉、没法 review; 万一已经 dump 过, `git checkout -- <文件>` 重来一遍。
- 交付时说清“原因不在网关”并给出上游名字+端口, 否则用户会以为要把 8788 重启一遍。

## 5. 交付口径 (用户拿它当结果看)
- 报告只写四样: **磁盘上的文件路径** · **`is-enabled/is-active` 真值** · **日志/台账一行真输出** · **回滚一条命令**。
- 不许写"已配置完成/已优化"而无数字; 未实测的东西标明"未证明"。
- 需要每次开机都跑的东西, 明确回答"重启后会不会自动跑"(=is-enabled), 而不是"我手动跑过了"。

## 6. 非 systemd 的目标机 (Windows 工控机/产线设备)
同口径落到**计划任务**: 开机常驻 = `/sc onstart /ru SYSTEM /rl highest`, 分钟级保活/自愈 = `/sc minute /mo 1`;
脚本用纯 ASCII (PS 5.1 读无 BOM 的 UTF-8 会把中文解析成乱码), 启动一律 `WScript.Shell.Run("cmd /c cd /d <dir> && <python> <脚本> > <日志> 2>&1", 0, $false)` 分离启动。
看门狗/独占设备/无人升级的完整口径见 `references/production-device-service-pattern.md`。

## 常驻脚本在 agent 会话里起的坑 (2026-09-27 实测)

- **别用 `grep` / `pkill -f` 匹配自己的命令行**：`for p in /proc/*; do grep -q "<脚本名>" ...; done` 会匹配到**执行这条命令的 shell 自身**(argv 里就含那个串) ⇒ 把自己 kill 掉(exit -15)。
  `pkill -f 'ssh.*<端口>'` 同样会自杀——命令行里就写着那个端口号, 它会先杀掉自己所在的 shell(SIGTERM)。
  修法①判据写拼接串(`P="vl_safety""_monitor.py"`)；修法②把循环/kill 放进**独立脚本文件**再执行(它的 argv 只有路径)。
  🔴 **"操作成功一半、工具报被自己 SIGTERM"时先怀疑自杀式匹配, 不要以为服务真挂了。**
- 🔴 **重启脚本里禁 `set -u`**: ROS 的 `setup.bash` 会引用未定义变量(`AMENT_TRACE_SETUP_FILES` 等),
  开 `set -u` 时 `source` 直接报 `未绑定的变量` 并退出 —— 此时**旧进程已被 kill、新进程根本没起**,
  而下游只会看到“一直在吐同一张缓存帧/端口还 200”(中继服务手里有上一帧), 极易误判成“重启没生效/改动无效”。
  定式: 重启脚本不写 `set -u`(或 `set +u` 包住 `source`), 并在脚本最后**强制回测**: 进程存在(只一行)
  + 端口 `/health` 的帧计数在涨 + 日志里出现新代码自己的那行输出。只跑 `systemctl restart` 不回读 = 没验。
- 🔴 **反方向也会错: 模式串对不上真 argv ⇒ 假阴性** (判活脚本报「没有 X 进程」, 而 `systemctl is-active` 明明是 `active`)。
  wrapper 类服务(Python CLI、`python -I -c runpy…` 启动器、带 venv 前缀的入口)的真实 argv 与业务名不一致,
  `pgrep -af '<业务名>'` 一个都匹配不到。定式: 先用 `systemctl show -p MainPID` 或 pidfile 拿 pid,
  再 `tr '\0' ' ' < /proc/<pid>/cmdline` 取**一次真 argv** 才写模式; 日常判活优先 `is-active` / 端口 / pidfile,
  不要用 `pgrep -f <业务名>` 当唯一判据。

## 7. `ssh -R` 反向隧道做 unit: 两个必踩的坑

把内网服务/另一台机器暴露出去时, `ssh -R` 隧道写成 unit 有两个坑会让你以为"密钥不行"或"服务起不来":

| 坑 | 症状 | 修法 |
|---|---|---|
| **`ssh -N` 不会 fork** | `Type=simple` 下长驻前台进程被判启动异常, `status=9/KILL` 反复重试(前面几轮可能还夹着别的错) | `Type=forking` + 命令行加 `-f`(`-f -N`), 让 ssh 自己后台化 |
| **systemd 访不到 ssh-agent** | 你在 shell 里 `ssh root@host` 能免密, unit 里却 `Permission denied (publickey)` | 登录 shell 能连很可能**只是 agent 里有一把合适的 key**, 而 `~/.ssh/id_rsa`/`id_ed25519` **根本不在对端 authorized_keys 里**(用 `-i <那把>` + `IdentitiesOnly=yes` 手测就会再现失败)。正解: `ssh-keygen -t ed25519 -f ~/.ssh/id_<用途> -N ''` 生成专用密钥 → 追到对端 `authorized_keys` → unit 里 `-i` 显式指它。不要依赖 agent |

| **对端端口有监听 ≠ 隧道活着** | 对端 `ss -ltn` 能看到 `0.0.0.0:<port>` 在听, 从外面连却只拿到半开连接/超时; unit 一 `restart` 就 `status=255` 秒退 | 那个监听是**上一条隧道死掉后留下的 sshd 转发残骸**, 新连接被 `ExitOnForwardFailure=yes` 直接劝退。判活要打**真协议**(`exec 3<>/dev/tcp/<IP>/<port>; head -c 40 <&3` 看 SSH banner, 或 `curl` 看 HTTP 码), 不能只看 `ss`。修法: 对端 `ss -ltnp \| grep :<port>` 找 pid 清掉 → 再 `restart` 本机 unit; 起完核 `is-enabled`(常见 `active` 但 `disabled`, 重启后不恢复) |

别的必备项(同样实测): `Environment=HOME=/home/<user>`(systemd 下 HOME 与登录 shell 不同),
`ServerAliveInterval=20 ServerAliveCountMax=3`(不掉长连接)、`ExitOnForwardFailure=yes`(端口被占就别假装成功)、
`Restart=always` + `RestartSec=10`。

🔴 **隧道 unit 的 `ExecStart` 写死远端地址 ⇒ 改 ssh 别名救不了它**:
症状: `ssh <别名>` 手测通、unit `is-active` 绿, 但**本地转发端口 closed**; `journalctl` 里是
`Timeout, server <旧IP> not responding` → `status=255` + Restart 循环。
根因: unit 里写的是 `-p <旧端口> user@<旧网关IP>`, 与 `~/.ssh/config` 的别名是**两条独立路径**。
定式:
1. 隧道 unit 一律写**直连目标** + 显式密钥, 不写别名:
   `ExecStart=/usr/bin/ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o StrictHostKeyChecking=no \
      -i /home/<user>/.ssh/id_ed25519 -L <本地端口>:127.0.0.1:<远端端口> user@<直连IP>`(加 `User=` 明确跑的用户)。
2. 换链路时先 `systemctl cat <unit>` 看 ExecStart 到底指向谁 —— 别假设它跟着 ssh config 走。
3. **验收用端口不听服务**: `for p in 19061 8792 8816; do (echo > /dev/tcp/127.0.0.1/$p) 2>/dev/null && echo "$p open" || echo "$p closed"; done`。
   一条链路常摊成 3~4 个隧道 unit(位姿/相机/推流各一个), 逐个验; **`is-active` 全绿而端口全 closed 是常态**。
4. 公网跳板只做**兜底别名**(`Host <名字>-ecs` 指向公网 IP+端口), 主别名叫直连内网 IP ⇒ 中间层挂掉不拖垮内网链路。

🔴 **一条链路摊成多个隧道 unit 时, 端口清单必须互斥**: 两个 unit 都 `-L 127.0.0.1:39071:…` ⇒ 后起的那个
`bind: Address already in use` + `ExitOnForwardFailure=yes` ⇒ `status=255` 每 5s 一轮, `NRestarts` 涨到几百。
动手前先 `ss -ltnp | grep ':<port> '` —— 占用者显示 `users:((\"ssh\",pid=…))` 时, 先 `tr '\0' ' ' </proc/<pid>/cmdline`
看清是**哪个**隧道单元的转发口: 已由另一条独立隧道(连另一台主机/另一批端口)提供的那几个 `-L`, 从本 unit 里**删掉**, 不要杀进程; 反过来, 只提供单一端口的窄 unit 与带全端口的宽 unit 只能留一个(`disable --now` 窄的那个)。

🔴 **`ExecStartPre=wait_ports_free.sh <端口…>` 的参数必须和本 unit 的 `-L` 列表同步**: 把"别人合法占用"的端口写进等待列表 ⇒
脚本永远等不到释放, unit 长期停在 `activating`(**不是 `failed`**, 所以上文那张退出码表一条都对不上),
每轮白等超时才去起 ssh。判据: `systemctl is-active` = `activating` 且 `systemctl status -n3` 的 CGroup 里能看到
`wait_ports_free.sh …` + `sleep 1` ⇒ 去改 `ExecStartPre` 的参数, 不要动密钥/路径。改完 `daemon-reload` + `restart`,
验收是**转发端口真的在听**(`ss -ltn | grep 127.0.0.1:39`), 不是 `is-active` 变绿 —— 它变绿只需要 ssh 绑上第一个端口。

🔴 **手测成功≠unit 会成功**: 三者环境不同(HOME / agent / PATH)。失败先看 `journalctl -u <unit> -n 20` 里
究竟是 `Permission denied`(密钥) 还是 `9/KILL`(进程模型), 两种错治法完全不同 —— 别一上来就改密钥。

远端端口诊断顺序与"安全组 vs 本机防火墙"的判定, 见 `references/reverse-tunnel-diagnosis.md`。
- **agent 会话里 `nohup/setsid ... &` 起的常驻进程会随会话清理一起死**(终端工具也直接拒这类包装)：要用 `background=true` 交给 Hermes，或交给 **cron keepalive 每分钟探测+拉起**才算真脱离会话。
- 🔴 **经 paramiko `exec_command` 起后台进程会把通道挂到超时, 而超时不等于没起**: `setsid nohup bash run.sh > log 2>&1 &`
  照样 `PipeTimeout` —— `exec_command` 等的是**通道关闭**, 只要子进程继承了 stdout/stderr 就会把通道顶住(实测两次各挂 40s+)。
  三重修法: ① 三个 fd 全重定向 `> log 2>&1 < /dev/null` 并 `& disown`; ② **启动与核查拆成两次调用**,
  第二次才 `ps -eo pid,etime,cmd | grep <脚本> | grep -v grep` + 数产物行数; ③ 常驻的根本别用 nohup ——
  落成 unit 后启动就一句 `systemctl restart`(立即返回)。
  判据: 本次超时但下一次 `ps` 里进程在、产物在增长 ⇒ **当成起成功了**, 别再起第二份(两进程抢设备/日志交错, 比没起更难排)。
- **改完代码必须重启进程**：长驻守护跑的是内存里的旧代码 —— 本轮磁盘上改了 `timeout`/常量但没重启，误报又持续 2 小时。核验要对比 `ps` 启动时间 vs 文件 mtime。

## 8. 用户级 unit (`systemctl --user`) — 没开 linger 就等于没做

工位机/产线机上常没有 root 或不愿动 `/etc`: 用户级 unit 落在 `~/.config/systemd/user/`, 用 `systemctl --user` 管。四处与系统级不同, 每处都能把"已自启"变成假话:

- 🔴 **`loginctl enable-linger <user>` 是开机自启的前提**: 用户级 unit 只在该用户有 session 时跑; 不开 linger, **重启后没人登录 = 一个都不起**, 而 `is-enabled` 照样回 `enabled` —— 那个返回值只承诺"登录后会起"。判据: `loginctl show-user <user> -p Linger` 要 `Linger=yes`。验收口径必须包含这一条, 否则报"已自启"是假的。
- 🔴 **`StartLimitIntervalSec` / `StartLimitBurst` 只能写在 `[Unit]` 段**: 写进 `[Service]` 会被**静默忽略**(只有 `systemd-analyze --user verify` 打一行 `Unknown key name ... ignoring`), 于是"重启 5 次就放弃"根本不生效, 坏设备被无限重启拖住。写完必跑 verify, 把 `Unknown key name` 当**错误**处理而不是警告。
- 🔴 **会真动硬件的 unit 一律不 enable, 而且连 `[Install]` 段都不写**: `[Install]` 缺失 ⇒ 单元呈 `static`, 即使有人误执行 `enable` 也**不会**被拉进 `default.target.wants/`。同一台机里"只读的看/采"可以 `enabled`, "真机下发/运动/回放"必须 `static` —— 一上电臂就跑轨迹, 旁边有人在装夹就是事故。要不要它开机跑是用户的一句话, 不是 agent 的默认动作; 报告里必须写清"我故意没 enable"。回放类再加 `Restart=no` + `TimeoutStartSec`(防止卡住的执行器永不退出) + `ExecStart` 先带 `--dry`。
- **接管手工起的过程时, `ExecStart` 照抄 `cmdline`, 不要凭印象重写**: `tr '\0' '\n' < /proc/<pid>/cmdline` 取一次真 argv(连 `--fps/--quality/--usb-name/--local-src auto` 这些一个都别漏), 否则接管后行为与接管前不一致, 而差异只体现在某个源的帧数上。切换顺序固定: `daemon-reload` → `enable`(先不 start) → **停手工进程** → `start` → 回读端口 + `/stats` 各路 `age`。端口被旧进程占着时 `start` 只会得到 `Address already in use`, 看着像 unit 写错了。
- **两路同源但分辨率/内参不同的采集器用模板 unit**(`name@.service` + `ExecStart=... --cam %i`): 一个文件管多实例, `enable name@local name@arm`, 日志按 `%i` 分开。
- 交付时给一张表: 每个 unit 的 `enabled/static` · `active` · 监听端口 · 日志路径 —— 用户问的就是"在跑么、会自动起么"这两个。

## 支持文件
- `templates/unit-oneshot.service` — 开机一次性场景的 unit 骨架(含超时/台账注释)
- `templates/unit-daemon.service` — 常驻监听场景的 unit 骨架(PYTHONUNBUFFERED + Restart=always)
- `scripts/verify_service.sh` — 一键四件套核验
- `references/local-units.md` — 本机(4060 工位机)已落地的 unit 清单与各自口径
- `references/production-device-service-pattern.md` — 在别人的产线设备上放常驻服务: 硬约束/部署清单 + **看门狗指纹、独占设备去重、无人升级验收、版本取证**
- `references/self-exiting-service-chains.md` — 「自己会退」的常驻链(定时 `--seconds` · 跨 `docker exec` · 页面按钮打另一个端口): 必须托管 + 心跳可视 + 删除/清除按钮的真实语义 + 四步自检
- `references/reverse-tunnel-diagnosis.md` — 「外面连不进来」五层定位(监听 vs 本地通 vs ufw vs **云安全组**) + 安全组不可改时的 `ssh -R` + nginx 80/443 反代方案 + nginx 反代四坑 + 动手前盘点已有隧道

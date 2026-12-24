# 「机器太卡了，清理系统」：定量定位、停服顺序、恢复口径

用户一句话「太卡了 / 清理系统」时走这里。结论必须带改前/改后数字，不允许"优化了一下性能"。

## 1. 三方一起量，缺一个就会指错人

```bash
uptime; free -h
df -h | grep -Ev 'tmpfs|efivarfs'
nvidia-smi --query-gpu=utilization.gpu,memory.used,temperature.gpu --format=csv,noheader
nvidia-smi pmon -c 1 -s u | tail -n +3        # 按进程看瞬时 sm%
```

- 本机（32 核 / 30G / 4060 8G）健康线：load < 6、swap 0、GPU 空闲 < 5% 且 < 1G、盘 < 70%。
- "点什么都等"的三件套：**swap 被吃满(7~8G) + GPU sm 60~100% + 桌面合成只剩个位数**。
- GPU 只看 `pmon` 的瞬时 sm%；`ps %CPU` 是生命周期均值，会把"静止但曾经很忙"的进程判成元凶。
- 🔴 **一次 `nvidia-smi` 的 100% 可能只是瞬时 burst**：连续采 5 拍（间隔 1 秒）再判；实测首拍 100%、5 拍里 0~7%，GPU 不是持续主因，真正卡顿来自 swap 换页。别拿单拍 `util=100%` 去停 GPU 服务。
- 先扫循环重启的 unit（`systemctl --failed` 看不全）：`systemctl list-units --state=activating --no-legend` + 每 unit 的 `NRestarts`；`Restart=always` 的失败 SSH/路径错服务会在 `active/auto-restart` 间跳。实测 6 个失败单元（3DGS 训练端口冲突、画布循环指向别机 `/home/intel/...`、4 条到不可达 550C/Orin 的 SSH 隧道）每 1~20 秒重起：`ExecStart` 的 `code=exited status=255/203/1` + `NRestarts` 上万次。**只 stop 这几条失败循环**（不 disable、不碰在役服务），load 1m 21→10、封装温 85→79°C；恢复命令留 `systemctl start <units>`，并注明网络/路径修复条件。
- 桌面自己吃 GPU：一个 10Hz 的 CUDA 常驻吃到 60%+，Xorg 就只剩几 %，体感是拖窗口/滚轮一顿一顿。
- 🔴 **停完一批要立刻重新 `pmon`，利用率可能"反弹"**: 多个中小户并存时 util 是被平摊的;
  最大的那个停掉后, 原本被稀释的第二个大户独占 GPU ⇒ 数字反而更高(实测停自进化训练后 79%→100%,
  因为 10Hz 引擎本来就在 68%)。看到 util 上涨不是停错了, 是下一个元凶露头, 按 pmon 继续往下停。

## 2. 谁在 swap：按 `/proc/<pid>/status` 的 VmSwap 求和，不要相加 RSS

fork 出来的 dataloader worker 共享 COW 页，`ps` 的 RSS 会把同一页重复计入 —— 6 个各 1.3G 的 worker
看着像 8G，实际独占很少，而且**新起的进程 swap 恒 0**（它只是把长期闲置的进程挤了出去）。

```bash
awk '/^Name:/{n=$2} /^VmSwap:/{if($2>0) print $2, n, FILENAME}' /proc/[0-9]*/status | sort -rn | head
awk '/^VmSwap:/{s+=$2} END{print s/1048576" GB"}' /proc/[0-9]*/status
```

判读：swap 大头通常是**几个长寿空闲进程**（语言服务器 / 引擎循环 / 渲染服务 / 遗留调试适配器，各 0.3~1.5G），
不是那个刚起的大进程。这些被换出的页就是"点一下等半秒"的直接来源。

## 2b. load 低、资源都空、人还喊慢：只可能是换页，或单核被独占

先并列看四个读数：`uptime`(load) · `vmstat 1 3` 的 `id`/`wa` · `nvidia-smi` 的 util · `free -h` 的 swap 已用。
**load 低 + idle ≥90% + GPU 空 + swap 已用几 G** = 不是算力不够，是内存页在盘上：界面每刷一次就等一次 IO。
swap "已用"**不会因为内存变宽裕而自动回落**，那几 G 页只要有人碰就得等磁盘 —— 不要用"available 还有 10G"否掉这个判断。

定位到进程要 **RSS 与 VmSwap 一起看，并与历史基线比**：

```bash
for p in $(ps -eo pid --sort=-rss | sed -n '2,9p'); do
  n=$(tr -d '\0' < /proc/$p/cmdline | cut -c1-60)
  r=$(awk '/VmRSS/{print int($2/1024)"MB"}' /proc/$p/status)
  s=$(awk '/VmSwap/{print int($2/1024)"MB"}' /proc/$p/status)
  echo "$p RSS=$r SWAP=$s $n"
done
```

实测 GUI 主进程 RSS 从基线 1.45G 涨到 5.44G(其中 858M 在 swap) = 累积/泄漏，这才是"点什么都慢半拍"的主因；
只报"谁最大"不报"比基线多多少"，用户会以为那是正常占用。

另一支是**单核被独占**：远程桌面/远控的编码进程实测单核 94%(`ToDesk_Session`)，屏幕越动越吃，而整体 idle 仍 90%+
⇒ 人只形容"卡"。这个进程是用户自己在用，**不能杀**；只报告"这是远程画面的固定成本，本地直连就没了"。

交付口径：先给"不是算力问题"的判断 + 四个读数，再按"能立刻拿回多少 GB"排三件(关掉重绘的标签页 /
重启内存涨大的 GUI / 杀掉重复探针进程)，并标清哪些要用户点名才动。

## 3. 腾出内存后要把 swap 真的清回来，否则 thrash 继续

```bash
# 前提：先停负载，且 free 的 available ≥ 当时 swap 已用
sudo swapoff -a && free -h
sudo swapon -a && free -h
```

- 🔴 **先算这笔账再决定**：`MemAvailable` 必须 ≥ `SwapTotal - SwapFree`（留余量）；实测 MemAvailable 13.1G < swap 已用 14.2G ⇒ 直接 `swapoff -a` 会把机器压进 OOM，只能先重启或停掉一批常驻进程后再做；汇报里明确写"没做 swapoff，因为会 OOM"，不要让用户以为 swap 已清。
- 清 swap 前不要杀用户自己开的桌面应用（HMI/3D Chromium renderer 可占单核 87%、ToDesk 单核 ~29%、飞书/Calc/LibreOffice）；只报数字让用户决定关窗口；自己用于截图的 headless Chromium 要关掉再取"改后"数字。

实测 7.8G → 0，代价是一次 7~8GB 读写风暴（几十秒），换来后续不再反复换页。顺序反了会把机器压进 OOM。
swapoff 后 `used` 会明显上升、`free` 变小，这是正常的（页回到内存），别当成"更糟了"。

## 4. 停的顺序：先断消费者，再断它的数据源；恢复时反过来

- 渲染/引擎是一条链：**引擎消费帧** → 帧源（8801/8802）。**先停引擎，再停帧源**；恢复时先起帧源、
  验 `curl -s 127.0.0.1:8801/status.json`（`age_s<1`）与 `8802/frame.png` 200 + 几万字节，再起引擎。
- 反着停，上游会对着死端口空转重试 —— 实测某个后端在帧源死后独立烧到 144% CPU，比停之前更卡。
- 停之前先取"没人在看"的证据：`ss -tnp | grep :<port>` 只有本地 python 互连、没有浏览器客户端，才算空转。
- 🔴 8801(`zmax-fw-render`) / 8802(`zmax-ar-render`) 是 L4/INTACT 的取帧口，不是可随手删的空转服务；
  只可与引擎同停同起，背景见 `intact-jepa-integration` §8。

## 5. 自己产出的负载也要算进去

- 校验用的浏览器标签停在带 `自动旋转` 的 WebGL 页上，会持续吃 ~30% CPU（+GPU），在 `pmon` 里就是一个
  chrome renderer。**取"改后"数字前先 `about:blank`**，否则会把自产负载当成残留问题。
- 无人值守长跑（自进化 `--rounds 0`、训练轮）是最大头：每轮拉起 6~8 个 worker（各 1.3G）+ 吃满 GPU。
  处理＝`systemctl stop <unit>`（**不 disable**，也别 `kill -9` 父进程留孤儿 worker），并在交付里附恢复命令。
- 🔴 `ps %CPU` 可显示 0.0、`pmon` 也可能暂时不列该 PID，但停掉 `zmax-evolve-ar` 这类 `--rounds 0` 服务后，整卡 GPU util 仍可能从 90% 掉到 1%（显存 4.4→3.2GB、温度 68→61°C）。清理前先停它，再重取 GPU 数字，不能因 `ps` 显示 0 就跳过。
- 遗留的 `debugpy` 适配器（几小时前的调试会话）会一直挂着 ~1G swap + 一个 CUDA context，可安全 kill。
- 清理进程时**不要在命令行文本里带上要匹配的关键词**：内联 `python3 - <<'PY' ... cmdline 匹配 '<关键词>' ... PY` 同样会被 `/proc/<父bash>/cmdline` 匹配到，脚本把执行它的 shell 先 SIGTERM（本机实测 exit -15）；要么用 `write_file` 落成脚本再执行并在脚本内跳过 `os.getpid()` + 父链，要么按 pid/port 精确杀，且把清理动作写到独立脚本。见 `live-service-change-discipline` §8。

## 6. 清理次序与"别删数据"

- 先停负载（RAM/GPU 立刻回来），再动磁盘：`sudo journalctl --vacuum-size=200M`（典型几百 MB）·
  `sudo apt-get clean` · `rm -rf ~/.cache/pip`。这些都可再生，先做。
- 只清磁盘缓存（journal/apt/pip/jedi/thumbnails）通常只回收几百 MB，不会改变体感；若 swap 仍被 GUI/远程桌面吃满（如单个 `studio.py` RSS 4.5G + swap 7.8G），如实说明需用户点名停 GUI 并 `swapoff/swapon`，不要用“已清理”暗示已恢复流畅。`--vacuum-size` 未降到目标时按实际值报告（活跃 journal 文件不会被压缩）。
- 盘 50% 上下时**不要**为了"清理"去删训练产物（几百代 `gen_*`）。先报清单与体积（`ls -d gen_* | wc -l` + `du -sh`），
  让用户点头；真要删就保留最近 N 代 + `ledger.json`/best 权重。
- 交付格式：改前/改后三组数字（GPU util+显存+温度 / swap / available / load）、停了什么（可逆 + 恢复命令）、
  还留着什么（GUI、语言服务器、在役端口）、哪些数据**没**动。

## 7. 「风扇声音太大」——先量温度，再量负载

「响」的根因常常不是 CPU 被占满，而是**少数核心跑在满睿频**。先量温度，别一上来就停业务进程。

```bash
for z in /sys/class/thermal/thermal_zone*/temp; do
  echo "$(cat ${z%temp}type) $(( $(cat $z)/1000 ))C"
done | sort -k2 -rn | head -5
uptime
ps -eo pcpu,rss,args --sort=-pcpu | awk '!/awk/ {n++;cpu+=$1;rss+=$2; if(n<=8) printf "%5.1f%% %5dMB %s\n",$1,$2/1024,substr($0,index($0,"-"),40)} END{printf "TOTAL %d procs %.0f%% %.1fGB\n",n,cpu,rss/1048576}'
```

- 盯 `x86_pkg_temp`（封装温度）；95°C+ 就是风扇狂转的直接原因。`sensors` 在这类机器上常没装，别因为 `sensors` 无输出就以为读不到温度。
- `ps %CPU` 是**逐核百分比**：32 线程全满 = 3200%。看到 `143%` 不是"才一个半核"，要与 `nproc` 对比。
- 🔴 **load 只有几百 % 而包温 95°C+ = 多核睿频把热密度顶死**，不是该去 kill 业务进程。一招降 20~25°C 且不停任何服务：

```bash
echo 1 | sudo tee /sys/devices/system/cpu/intel_pstate/no_turbo   # 关睿频
# 恢复：echo 0 | sudo tee /sys/devices/system/cpu/intel_pstate/no_turbo
```

  实测 i9-14900HX：97°C → 70~72°C，服务响应不变（8888 2.7ms / 8797 29ms）。代价是单核峰值 ~-30%（编译/数据处理变慢），
  8~10Hz 控制回路与渲染无感 —— 交付时把这两句命令和取舍一起给。非 intel_pstate 平台改看 `scaling_governor`，
  温和一些的容量控制是 `max_perf_pct`（如 `echo 70`）。
- 🔴 **只是嫌吵、任务还要 ⇒ `kill -STOP`，不要 kill 也不急着 `systemctl stop`**：`kill -STOP <pid> [子 pid…]`，
  `ps -o stat=` 应显示 `T`；交回时 `kill -CONT` 原状态继续。比杀进程安全（进度不丢），比等它跑完快。
- 浏览器/图形页是隐形大户：多开几个 3D/视频页，几十个 renderer 可占 ~70% CPU / 7GB。页面侧限帧（3D 限 30fps +
  `document.hidden` 不渲染）比关窗口长效，做法见 `space-blueprint-pages` 的「3D 场景页必须限帧」。
- 被动生成物（PDF/配图/快照）第一次请求会拉起多个 headless chromium（实测瞬时 2400%），
  交付前先自己 curl 预热，别让用户打开页面时撞上一次风扇狂转。
- 交付口径：改前/改后各一个封装温度 + 一条关键延迟；给「恢复睿频」「继续任务」两条命令；
  剩下的大户按 CPU% 列出来让用户点头再停 —— 在役服务不确认不停。

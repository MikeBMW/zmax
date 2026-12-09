# 现场症状定位两件套：页面打不开 / 风扇大声

两个症状都先用只读命令定责到「服务 / 地址 / 路由 / 散热」，再开口。禁止凭记忆报 IP 或凭感觉说"负载高"。

## A. 页面打不开（工位服务页，如 :8815 / :8793 / :8797 / :8888）

### A1 先证服务与页面本身（本机，3 条）
```bash
ss -ltnp | grep ':PORT\b'                      # 在听？绑 0.0.0.0 还是 127.0.0.1
curl -s -o /dev/null -w 'root %{http_code} %{size_download}\n' http://127.0.0.1:PORT/
curl -s http://127.0.0.1:PORT/ | grep -oiE '<title>[^<]*'
tr '\0' ' ' < /proc/<pid>/cmdline                  # 这个端口跑的到底是哪个脚本
```
- 200 + title 正确 ⇒ **服务没坏**，问题在地址/路由/客户端，直接跳到 A2。
- 首页与子路径返回**相同字节数**通常是 SPA 回退（不是 404，也不是重复部署）：用 `<title>` 判断页面是否真的在，别用字节数下结论。

### A2 再证那个地址是否真在主机上
```bash
ip -4 addr show | grep -oE 'inet [0-9.]+/[0-9]+'   # 主机现在真有这个地址吗
ip -br link; nmcli device status                    # 有没有 ethernet 设备
lsusb | grep -iE 'ethernet|realtek|asix|rtl'        # USB 网卡在不在
tr '\0' ' ' < /proc/net/dev | head -1                # 顺带看网口清单
sudo grep -rhoE '192\.168\.23\.[0-9]+' /etc/netplan/   # 23 段静态号的真源
```
- 23 段靠 **USB 有线网卡 + netplan 静态地址**；网卡不在（`nmcli` 无 ethernet、`lsusb` 无网卡、`dmesg` 无驱动）时 23 段地址**根本不存在**，浏览器只能是连不上 —— 这不是服务故障。
- 主机只剩 WiFi 时（10.163.x/23），对外就给 WiFi 地址：`curl -s -o /dev/null -w '%{http_code}' http://10.163.x.y:PORT/` 先自证 200 再报给用户。

### A3 口径（两行给完）
1. 服务判据：`监听 0.0.0.0:PORT（pid N）· 首页 200 · title=<页面名>`。
2. 地址判据 + 出路：`<某段> 地址现在不存在，机器只有 WiFi 10.163.x.y`；马上可用 URL 给一个，要原段就插回 USB 网卡、插回后由我复验再告知。

## B. 风扇大声 / 机身发烫

### B1 取证据
```bash
grep -H . /sys/class/thermal/thermal_zone*/temp     # 隔 3s 再取一次，看是否持续
ps -eo pcpu,pid,etime,comm --sort=-pcpu | head -8
nvidia-smi --query-gpu=temperature.gpu,fan.speed,utilization.gpu,power.draw --format=csv
grep 'cpu MHz' /proc/cpuinfo | awk '{print int($4)}' | sort -n   # 看是否被 turbo 顶到 5GHz+
uptime                                              # load 只做参考，不是负载百分比
```

### B2 判性质（三条互斥结论，选一条说）
- GPU 低利用率 + 低功耗（如 3% / 14W / 56°C）⇒ **噪音来自 CPU，和显卡无关**。
- CPU 只有 2~3 核忙但频率 5GHz+、包温 ≥85°C ⇒ **turbo 把温度顶起来**，风扇按温控曲线基本满转。
- 中等负载也 90~100°C ⇒ **散热退化**（进风口/风扇积灰、放置遮挡），报"散热受限"，别甩锅"负载太重"。

### B3 归因到常驻服务 + 降噪口径
- Z-MAX 常见烧 CPU 的常驻件：`tcp_ar_server`(8797) · `ar_scene_render_server`(8802, 参数 `--hz/--phys-hz`) · `fw_render_server`(8801) · `evolve_ar_world.py` 循环（每轮训练后冷却，冷却期也会因渲染服务继续发热）。
- 给用户的话：`CPU x 核持续满载 + 频率拉到 5.2GHz，包温 88-90°C；GPU 3%/14W 不参与`。
- 降噪只给两条可执行动作：降 8802 的 `--hz/--phys-hz`；或停进化循环（台账已落盘，不丢数据）。并声明：**服务重启要用户点名，不自行重启**。

### 坑
- `load average 3.0` 在 32 核机上是约 2~3 核，和"温度墙"可以同时成立：温度由频率/功耗决定，不由核数决定。别用 load 高低反驳温度读数。
- 只读结论要落在"谁在烧 + 多热 + 是否持续"三要素上；只报一个进程名等于没查。

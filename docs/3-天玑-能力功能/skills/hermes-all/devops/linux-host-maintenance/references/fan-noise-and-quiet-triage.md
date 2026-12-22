# 风扇响 / 「静音」= 降载 (不是磁盘清理)

触发：用户说「风扇声音为什么这么大」「静音」，或在抱怨吵之后说「清理」── 这一支要停的是吵的负载（可选重服务 / 自进化训练），不是跑 clean 缓存/删盘。

## 口径
- 先量再答：给「谁在吃 + 数字」，别把「重启后全栈自动拉起」说成一切正常。
- 常驻在役服务不动（8793/8797/8888/8815 等）；只停可选的重负载（如 zmax-evolve-ar 自进化训练），并告知恢复命令（一条 `systemctl start`）。
- 只停不启：禁自重启 GUI/服务。

## 步骤
1. 量现状：
   `nvidia-smi --query-gpu=utilization.gpu,temperature.gpu,power.draw,memory.used --format=csv,noheader`；`uptime`；
   `ps -eo pid,ppid,etime,pcpu,cmd --sort=-pcpu | head -12 | cut -c1-180`
2. 归属到 unit：`systemctl list-units --type=service --state=running --no-legend`。别按进程名 grep（`ps | grep` 会自匹配），按 unit 名定位。
3. 停可选重负载：`sudo systemctl stop <unit>` → sleep 8 → 复量 GPU/温度/功耗 → 报「停前→停后」。AR 自进化训练（zmax-evolve-ar）是开机 GPU 满载常客。
   🔴 **先查是谁拉起的并 disable**：`zmax-evolve-ar.service` 是 `Restart=always` + `RestartSec=90`，手工杀 evolve 树 90s 后会被重新拉起（新 PID、新一轮训练）。
   用户说「先别训练」= `systemctl stop` **并** `systemctl disable`（必要时 `mask`），复核 `is-active=inactive`、`is-enabled=disabled`、
   `ps | grep -E 'evolve_ar_world|ar_yolo_train_eval'` 为 0 条；定位 unit 用 `grep -rln evolve_ar_world /etc/systemd/system` + `systemctl cat`。
   若 unit 本就 inactive 但 GPU 仍 80%+：是手工/nohup 起的 `evolve_ar_world.py`（PPID=1），按 pid 停**父循环 + 当前 `ar_yolo_train_eval.py` 训练子进程整棵树**（只停父进程，训练子进程会继续吃 GPU）；杀前把 `/proc/<pid>/cmdline` 存文件作恢复命令（常带非默认 `--n/--clutter/--epochs/--margin`）。实测停后 GPU 86%→1%、功耗 50→17.4W、温度 66→59°C。
   停完仍吵 = 常驻基线（~2 核 CPU 渲染链）：把 ACPI 平台档从 balanced 降到 low-power（本机实测有效，区别于无效的 powerprofilesctl）：
   `cat /sys/firmware/acpi/platform_profile` → `echo low-power | sudo tee /sys/firmware/acpi/platform_profile`。
   实测 TCPU 83→62°C、coretemp 69→63°C、GPU 57→50°C、功耗 18→10.6W，8888/数据空间接口仍 200。
   该档运行时生效、重启可能回到 balanced；恢复 = 写回 balanced。不要为此停 8793/8797/8888/8815 常驻服务。
4. **查崩溃重启循环（最易漏的一环）**：`systemctl --failed` 看不到 `Restart=always` 的服务（它一直 active）。用 `systemctl show <unit> -p NRestarts` 或 `journalctl -u <unit> -n 30 --no-pager | grep -c 'restart counter'`。每 3~5s 重启一轮、每轮吃 ~10s CPU 的 unit 能把 load 顶到 10+、风扇全速。
5. 定该 unit 自己的日志：`systemctl cat <unit>` 看 `StandardOutput=append:/var/log/...`，再 tail 那个文件；journal 里只有退出码没有原因。
6. 复量：load average 是 1min 衰减，刚停完会虚高 —— 看运行队列 `ps -eo state= | sort | uniq -c` 的 R 数 + 等 30s 再读一次 load。

## 没有训练在跑却还吵：CPU 渲染链把封装顶到 90–100°C
- GPU 低（<15%、~55°C）不等于不热——查 CPU 温度 `thermal_zone*`（TCPU / x86_pkg_temp）和**瞬时**占用（两次读 /proc 差值，别看 `ps` 的 lifetime %CPU）。
- 常见热源（常驻）：tcp_ar_server(8797) 80–200%、ar_scene_render(8802) 45–72%、fw_render(8801) 19–28%、ss_engine_loop 15–36%，外加桌面 chromium 开着多个实时页 30–50%。
- 不杀服务先限载：`sudo systemctl set-property <unit> CPUQuota=NN%` 立即生效（撤销 `CPUQuota=`）；限核后温度仍 100°C 波动就压主频：`echo 50 | sudo tee /sys/devices/system/cpu/intel_pstate/max_perf_pct`（重启自动回 100，恢复 echo 100）。实测 50% 让封装 68–70°C 稳定。
- `powerprofilesctl set power-saver` 在这台机实测反而更热（75→102°C），无效就切回 balanced。
- 验收：thermal 稳定 <75°C + 端口 8793/8797/8888/8815 仍 200 + 相关 unit active；要彻底安静只能临时停 AR 渲染链并告知恢复命令。

## 坑：PID 锁文件里是复用来的 PID ⇒ systemd 无限重启
- 现象：日志反复 `{"started": false, "reason": "已有写入器在跑 (pid N)"}` 且 `status=1/FAILURE`，重启计数器几秒涨 1。
- 根因：锁判定只做 `os.kill(pid, 0)` 不核进程身份；重启后旧的锁文件 pid 被另一个开机服务（deploy_agent 这类）复用了。
- 核查：`cat <pid锁文件>` 与 `ps -o pid,etime,cmd -p <pid> | cut -c1-140` 对比，命令不是本脚本即误判。
- 修（通用写法）：在存活性判定里加 `/proc/<pid>/cmdline` 校验，必须含本脚本名，否则视为无主；让服务起来后覆盖写自己的 pid。
  例：`if b"tdrive_bus.py" not in open("/proc/%d/cmdline" % p, "rb").read(): return None`（读不到 /proc 时回退原判断）。
- 验收：`systemctl is-active` = active、`NRestarts` 不再涨、live 快照 mtime 在更新（如 `stat -c '%y %n' .../torque_live.json`）。

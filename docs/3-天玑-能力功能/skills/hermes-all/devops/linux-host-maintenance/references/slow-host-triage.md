# 「系统太慢了 / 清理一下」: 分层定责后再动手

适用: 用户说完这句话就要结果, 而你不确定慢在哪。核心纪律: **先量再清, 先查输入源再停服务**。

## 0. 先量: load 不能单看绝对值
- `load average` 是"可运行 + 不可中断"线程数, 必须除以核数才有意义: 32 核上 load 5 ≈ 空闲。
  单看 load 5 就下"系统很慢"结论, 会把方向带偏到 CPU 上。
- 一次取齐四样: `nproc` · `vmstat 1 3`(看 `id`/`wa`) · `cat /proc/pressure/{cpu,memory,io}`(看 some/full avg10) ·
  `nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader`。
- 判据: CPU some avg10 个位数 + memory full 全 0 + io 全 0 + GPU util 个位数 ⇒ **系统侧没有瓶颈**。
  此时"很慢"通常来自: 单进程/单核空转、编辑器索引、远程桌面编码。直接说这三条, 不要拿"清缓存"当答案。
- 进程排序: `ps -eo pcpu,pmem,rss,comm,args --sort=-pcpu | head -12`; 判活按端口/pid(`ss -ltnp`), 不用 `ps|grep 名字`。

## 1. 单进程空转是主因(本机实测口径)
- 常驻服务无人用时仍按固定 hz 跑: AR 链 `tcp_ar_server.py` 可到 100%+ (内部 `_mod3_worker` 每 0.15s 跑一次 YOLO,
  `auto` 模式在真机帧不可用时回落渲染帧继续推理), `ar_scene_render_server --hz 8` 70~80%, `fw_render_server --hz 2` ~30%。
- `ToDesk_Session` 60~75% 是**远程桌面视频编码**, 不是泄漏; 若用户正通过它看画面, 停它=断他的画面。
- 报告口径: "谁在空转 + 各占几核", 比"系统慢"有用; 顺手给"停这条会掉什么功能"。

## 2. 🔴 停之前先确认它是谁的输入源
- 教训形状: `zmax-fw-render.service`(8801)、`zmax-ar-render.service`(8802) 名字像"渲染展示", 实际是引擎参数:
  `ss_engine_loop.py ... --l4-frame-url http://127.0.0.1:8801/frame.png --l4-frame-url http://127.0.0.1:8802/frame.png`。
  停掉 = L4 回路断输入, 页面上看不出来, 引擎默默拿不到帧。
- 判据两步: `ps -o args= -p $(pgrep -f ss_engine_loop) | tr ' ' '\n' | grep -E 'url|frame|port'`;
  `ss -tnp | grep ':<port>'` 看有没有外部客户端(只有本机自连 = 展示站拉帧, 不代表可停)。
- 停错了立刻恢复并自证, 别只 `systemctl start` 就报完成:
  `curl -s http://127.0.0.1:8801/status.json`(看 `n` / `age_s`)、
  `curl -o /dev/null -w '%{http_code} %{size_download}' http://127.0.0.1:8802/frame.png`。
- `Restart=always` 的 unit 用 `systemctl stop` 才会真停(手动 stop 不触发 restart), 但**下次开机照样起**;
  要长期省 CPU 得改 unit 的 hz / 加启用条件, 不能只 stop。

## 3. 安全清理清单(有实测收益、可回退)
- `sudo journalctl --disk-usage` → `--vacuum-size=100M`(实测 531M → 77M)
- `sudo apt-get clean`(127M → 36K)
- `sudo rm -f /var/crash/*.crash`(实测 53M 的 ToDesk core)
- `rm -rf ~/.cache/jedi ~/.cache/thumbnails`(编辑器索引/缩略图, 会重建)
- 别动: `~/.cache/mesa_shader_cache`(删了首次渲染变慢)、用户正在用的飞书/远程桌面缓存(LarkShell 几百 MB,
  删了要重下)。
- 回话只给"清理前后两行数 + 剩下的可用空间", 不要贴命令流水。

## 4. 界面侧的"慢"单独归因
- VSCode 大仓: Pylance 常驻 1G+ RSS, 加根/打开大 venv 后会重新扫描 ⇒ 排除项要落到
  `search.exclude` / `files.watcherExclude` / `python.analysis.exclude`(细节见 `vscode-host-workspace-config`)。
  注意 `files.exclude` 只管侧栏显示, 不管索引。
- 远程桌面: 高分辨率 + 60Hz 缩放时 `ToDesk_Session` 吃满一核是常态; 告诉用户这是链路/编码延迟, 不是本机算力不够。

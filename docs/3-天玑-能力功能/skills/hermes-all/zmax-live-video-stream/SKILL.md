---
name: zmax-live-video-stream
description: Use when 要看/录真机视频流、改工位总览页(8793/8791)排版或删格子/删按钮、压缩提实时性.
version: 1.0.0
author: hermes-agent
license: proprietary
metadata:
  hermes:
    tags: [camera, streaming, mjpeg, ros2, real-machine, zmax]
    related_skills: [real-arm-motion-control, camera-frame-forensics, orin-lan-direct-access]
---

## ⚠️ 相机设备号**按卡名+能力**解析, 绝不写死 /dev/videoN (2026-09-28 现场事故)

重启后 `video*` 编号会变, 同一台机器的笔记本相机有**两路**: MJPG 彩色 (video0) 与
**GREY(IR) 那一路 (video2)** —— IR 无照明时整幅近黑(实测 mean=6.0/median=0/96% 像素<20),
画面“有帧但全黑”, 端口/帧率/落盘全都正常, 只有像素质心不对。
排查一段一行的判据: `v4l2-ctl -d /dev/videoN --list-formats-ext` → 只有 `GREY` = IR 路, `MJPG` = 彩色。

后果(踩过): 把它当“笔记本相机(全局视角)”喂给 VL 安全闸 ⇒ 快层判『遮挡/糊化』⇒ **所有运动类原子技能被拒发**;
老倪看到的却是“技能又不好使了”, 与相机看似无关。

口径: 一律 `python3 tools/cam_dev_resolve.py` 解析(LOCAL=MJPG 彩色 / LOCAL2=MAXHUB / **USB=外接 USB 摄像头**),
`tools/boot_restore.sh local` 已接线; 手起流时也只允许用它的输出。

## 🎛 笔记本这一路要「内置 ↔ USB」可切换 (2026-10-07 老倪: 「用户能选择内置摄像头, 或者是USB摄像头」)

实现口径(**换设备不换通道名**): 通道还是 `local` (`frame_name="local"`), 换的是它采哪台设备 ⇒
页面/叠加/VL 安全层都不用改就自动跟随。落地在 `cam_live_stream.py`:
- 采集线程 (`local_worker(..., switchable=True)`) 每个读循环先看一个 **gen 计数**; 控制端 `_src_apply()` 抬 gen
  ⇒ 线程 break 出去 **先 release 旧设备再 open 新设备**(两台不会同时占着 ⇒ 不会"设备忙"), 然后按新号重开。
- 设备号**每次实时按卡名重扫**(`_src_find`), 不记死号; 选择**落盘** `~/zmax_data/cam_local_src.json`,
  开机 `--local-src auto`(默认) 读它 ⇒ **重启后仍是用户选的那台**; 选的那台不在位就退回内置并打印原因。
- 路由: `GET /cam/src` 只读状态 · **`POST /cam/src {"kind":"builtin|usb"}` 才换**(沿用"只有 POST 能改状态"),
  当前源同时塞进 `/station/status` 的 `cam_src` 里 ⇒ 页面零额外请求; 页面按钮 `[内置|USB]` 见 `tools/web/station.html#lsrc`。
- `start_station_stream.sh` 会打印可选映射, `--check` 会打印**当前源 + 两个候选**。

坑(都实测过):
1. **UVC 常见"同一台相机多暴露一个无像素格式的节点"** —— 实测 `USB2.0 Camera` 的 video3 列不出任何格式、
   `VIDIOC_G_FMT` 直接 `Invalid argument`; **认卡名不认格式就会挑到它, 打开后一帧都不出**。
   判据必须带"有能力"这一条(`--list-formats` 里出现 MJPG/JPEG/YUYV 才算可采集节点)。
2. **外接 USB 相机可能只有 YUYV、没有 MJPG** (实测那台只有 `YUYV 640x480@30`)。代码里仍设 MJPG 四cc,
   驱动会忽略并回落 —— 不要因为"设了 MJPG 却没生效"当故障; 想看真格式用 `--list-formats-ext`。
3. **别只看"切成功了"**: 三证才算真换源 —— ① `/stats.local.label` 变成新卡名 ② `frames_served` 持续递增
   ③ 换源前后各抓一张 `/snapshot/local.jpg` 比 `mean/清晰度/两图像素差`, **两图必须明显不同**(实测 123.6/721 vs 163.5/42,
   平均像素差 85) —— 只报 label 变化可能只是标签变了、画面还冻着。
4. **耦合要提前说**: `tools/vl_safety_fast.py` / `vl_safety_monitor.py` 读的正是 `http://127.0.0.1:8791/snapshot/local.jpg`
   并把它当「笔记本相机(全局视角)」(`REQUIRED_CAMS={"arm","local"}`) ⇒ **换源 = 同时换掉安全层看到的全局画面**。
   页面上要把这句写出来(已写进页内注释 + `/cam/src` 的 `note`), 别让它变成暗耦合。
5. **浏览器取证时, 元素在视口外 → a11y 点击会静默不生效**(表现为"点了没反应/没报错", 页面自身没毛病)。
   先 `el.scrollIntoView({block:'center'})` 再点, 然后用 `#lsrc button.on` + `#lsrc_msg` + `#m_local` 三个值复核。

## 🔌 笔记本这一路要有**显式「关闭」档**, 否则它会一直独占内置摄像头 (老倪: 「你为什么占用我笔记本内置摄像头? 我用微信都打不开摄像头」)

「选中的那台不在位 ⇒ 退回内置(不黑屏)」在相机单独用的时候是好设计; 但**用户要用同一台相机开会/微信时就是灾难**:
配置落盘 `usb` + USB 相机没插 ⇒ `cam_live_stream.py` 每轮都退回 `/dev/video0`(笔记本内置) 并**独占**,
会议软件只能 open 不能推流 ⇒ 表现为「摄像头打不开」。而且不是一次性的: `crontab` 里 `*/5` 的 `cam_stream_guard.sh`
会**把任何被停掉的实例再拉回来** —— 手动 kill 只换来 5 分钟清静。

定式(**四处收口, 缺一处就漏**):
1. **给出第三档**: `cam_local_src.json` 的 `kind: "off"`(与 `builtin|usb` 并列) —— 用户意图要能表达"本机那一路别开"。
2. **启动器**: `tools/start_station_stream.sh` 读 kind, `off` ⇒ 传 `--no-local --no-local2`(这两个参数本来就存在, 不用改 `cam_live_stream.py`)。
3. **每个拉起推流的地方都要收口, 不只启动器**: 控制台「🛰 工位总览」「🧩 场景叠加」两个按钮在 `simulink_module.py` 里
   **各自拼了一份 cam_live_stream 命令行** ⇒ 只改 shell 启动器 = 用户一点按钮又占回去。收口成一个 helper(读 config 返回参数列表)供两处共用。
4. **守卫必须认识这个状态**: `cam_stream_guard.py` 的 `proc_cmdline()` 找不到 `--local-dev` 时原来返回 None ⇒ 被判成"推流没跑"
   ⇒ 按占摄像头的方式拉回来。要 ①`--no-local` 的进程单独标记 ②`kind=off` 时只要求"进程带 --no-local";
   反之发现有人手动起了占摄像头的实例就重启释放 —— 这条顺带变成"释放被占相机"的自愈。

复核(实测口径, 缺一不算好): `sudo fuser -v /dev/video0` 只剩会议软件 · `8791/stats` 里 local/local2 未启用而 arm/depth/aoi 照常 ·
手跑一次守卫应**只报告不重启**(pid 不变)。
取证别只信 `fuser`: 先 `v4l2-ctl -d /dev/video0 --info` 认卡名(`Integrated RGB Camera` = 笔记本内置),
再看 `/proc/<pid>/fd` 里它开的是哪个 video 节点 —— 带 `--local-dev N` 的进程直接给出答案。
**代价要说清**: `off` 之后工位页「笔记本」那格没画面, 页面点 `[内置]/[USB]` 可随时开回(落盘即生效)。

## 🚫 用户说「这个功能删掉」时: UI + 后端 `--no-local` 双收口 (2026-11-24)

老倪: 「本机相机 内置这个功能，删掉，不要与我本机的摄像头冲突，我要用微信视频」。
只切 `kind:off` 不够 —— 那是「落盘意图」，不是「进程不碰设备」。

**先分清两个页面, 源码不在一处**:
- `8793 /station`(工位总览, 用户天天看的) = **`tools/web/station.html`** —— 外部文件, **mtime 热读**, 改完刷新即生效。
- `8791 /`(旁路调试实时视频流) = **`cam_live_stream.py` 内联 HTML**(约 4590/5300 行) —— 改完**必须 restart unit**。
- 只 grep `.py` 找不到 station 页的 `📷 本机相机 (内置 / USB)` / `id="lsrc"` / `data-kind` —— 别以为页面丢了。

**off 档点了不生效的真因(实测)**: 服务半死 —— local 线程刷 `读帧失败 x44821`、日志停写 5 分钟、
`/proc/<pid>/fd` 仍持 `/dev/video0`(带 `m` = mmap)。此时 `POST /cam/src` 返回 `ok:true gen:1`, 但线程没照办。
⇒ **别拿接口的 ok 当设备已释放**; 判据永远是 `fuser -v /dev/video0` + `/proc/<pid>/fd`。

**彻底不冲突 = unit drop-in 追加 `--no-local`**(进程根本不 open 相机, 与 `cam_local_src.json` 写什么都无关, 双保险):
```bash
# /etc/systemd/system/zmax-cam-live-stream.service.d/zzz-local-src-auto.conf 的 ExecStart 首参加 --no-local
sudo systemctl daemon-reload && sudo systemctl restart zmax-cam-live-stream
```
删 UI: `station.html` 里那格 panel(ttl/m_local/i_local/lsrc 按钮整块) + `_lsrcPaint` 与 `[内置|USB]` 的
`POST /cam/src` 绑定(**保留 `function _lsrcPaint(kind){}` 空壳** —— 状态回读处 `if(j.cam_src)` 还在调它);
`cam_live_stream.py` 里删 `💻 本机相机①` 卡片与 `id="c_local"` 按钮。

**终验(缺一不算好)**: `systemctl is-active` active · `fuser /dev/video0` 只剩会议软件 ·
`ls /proc/<pid>/fd | grep -c video` = **0** · 页面 `#lsrc`/`#i_local` 都 false 且 console 零错误 ·
8791/8793/8798 仍 200。回滚 = 去掉 `--no-local` + 恢复 `station.html.bak_*`。
代价: 工位页少一格、`8791/local.mjpg` 挂住无帧、VL 安全层失去「笔记本全局视角」这一路输入 —— 要一并说明。

## 🧱 工位页改「几行几列 / 哪格放哪」: CSS `order` 重排 + 用 rect 验视觉顺序

老倪常直接点位置: 「第一行手臂+中央, 第二行金手指+侧面, 第三行 3DGS+深度」「这格挪到第三行」。
都改 `tools/web/station.html`(mtime 热读, 刷新即生效, 不用 restart)。

- **列数**: `.grid{grid-template-columns:repeat(3,...)}`(文件头 CSS)。另有 media query 在窄屏覆盖成 `repeat(2)` —— 两处都看一眼。
- **重排只加 inline `style="order:N"`, 不动 DOM**: 给 `.grid` 下每个 panel 写 order。
  🔴 **每个 panel 都必须显式给 order** —— 没写的默认 `order:0`, 会**全部挤到最前面**, 把已经排好的打乱。
- 🔴 **a11y / snapshot 树按 DOM 顺序输出, 不是视觉顺序** —— 用 CSS order 重排后 `browser_snapshot` 看着**一点没变**,
  容易误判成"没生效"。必须以实测坐标为准:
  ```js
  [...document.querySelector('.grid').children].filter(e=>e.classList.contains('panel'))
    .map(p=>{const r=p.getBoundingClientRect();return {t:p.querySelector('.ttl')?.textContent.slice(0,20),o:getComputedStyle(p).order,top:Math.round(r.top),left:Math.round(r.left)}})
    .sort((a,b)=>a.top-b.top||a.left-b.left)
  ```
  同时读 `getComputedStyle(grid).gridTemplateColumns` 确认列数(`"615.5px 615.5px"` = 两列)。
- **有些格子被 CSS 钉死全宽**: `#p_slots` / `#p_spaces` 带 `grid-column:1 / -1`(7 个按钮要横排均匀分布) ——
  无论改几列它们都独占整行, 别以为排版没生效。反之 3DGS 那格的 `grid-column:1/-1` 是 **inline style**,
  要它与别人并排就把 inline 换成 `style="order:N"`。
- **`.grid` 里混着的裸 `<a>`/`<button>` 会吃掉一个格子**: 先把它们挪进某个 panel 的 `.cap` 再排, 否则永远差一格。
- **删 panel 里的按钮时, 连带改指向它们的文案**(如占位行「点「▶ 开始建图」」), 否则提示指向不存在的东西;
  被删按钮的 JS 函数**保留**(或留空壳) —— 状态回读/其他回调可能还在调。
- ⚠️ `patch` 的模糊匹配: `<div class="panel"><div class="cap">…` 会同时命中带 `id=` 的 panel(号位/空间) ⇒
  **拿 id 或 ttl 全串当锚点**, 别用通用前缀。
- 验收: rect 顺序对 · `gridTemplateColumns` 列数对 · 删掉的按钮 `querySelectorAll` 计数 0 · console 零错误 ·
  截图目检有没有变形/大片留白。⚠️ 某格白板/全黑先查源(如 AOI 10082/10083 服务没起), **别当成是自己排版排坏的**。

### 用户当场报「微信/会议软件打不开摄像头」的应答顺序(只读, 30 秒)
```bash
sudo fuser -v /dev/video*        # 谁占着; 占位标志里带 m 的(F...m)是 mmap 正在读流, 比单纯 open 更硬
v4l2-ctl -d /dev/videoN --stream-mmap --stream-count=1 --stream-to=/dev/null; echo exit=$?
                                 # exit=0 可采; exit=124 超时 = 元数据节点/无能采集节点
v4l2-ctl -d /dev/videoN --list-formats-ext   # 见到 MJPG/YUYV 才配叫"可采集"
```
- 🔴 **别顺手把"另一个空闲节点"许给用户**: 同一台笔记本的 video2 常是 **GREY/IR 路**, 能出帧(exit=0)但整幅近黑,
  让他切过去等于把"打不开"换成"一片黑", 会被当成没修好。**先 `--list-formats-ext` 再开口**; 只有 MJPG/YUYV 才能推荐。
- 🔴 **别用 kill 当解法**: 守卫每几分钟把停掉的实例拉回来, 用户用一阵又被抢 ⇒ 正解是 `kind: "off"`(见上), kill 只是临时腾位并要说明会被拉回。
- 汇报口径: 先说**谁占着**(进程名+参数, 一眼看出是推流服务而不是"微信坏了"), 再给两个选择, 代价一并写清。

## 🌈 深度格（D405 深度图）唯一口径：实时源 = Orin 8794 `/depth.png` + 主机原子落盘

- **首选实时源**：Orin `rs_sdk_hd.py` 的 `http://<orin>:8794/depth.png`，16 位 PNG、`848×480`、与臂上彩色同源同比例、原始单位 **0.1mm**；`GET 8794/` 的 `depth_age_s` 是源端新鲜度。
- **主机落盘**：`tools/zmax_depth_pull.py`（`/usr/local/bin/zmax-depth-pull.py`，`zmax-depth-pull.service` 用 `gui-venv311` python）约 0.8s 轮询一次，**成功解码后才原子替换** `zmax_data/ss_live/zmax_scene/depth_raw.npy` 和 `depth_meta.json`，meta 的 `t/src_stamp_age_s` 只反映真实拉取结果。8791 的 depth worker 读它并用 `depth_colorize.py` 上色。
- 🔴 **假新鲜陷阱**：旧拉取脚本 scp 旧 Orin 路径失败时仍把 `meta.t=now/src_stamp_age_s=0` 写下去，导致页面报 `age_s=0.0`，但 `depth_raw.npy` mtime 停在旧日期且是旧 `640×480` 画面——深度图与当前臂相机对不上。判据必须同时看 **raw mtime、raw shape、meta t**；拉取失败绝不能改时间戳。
- 旧容器 `ss-remote-tap` 的 `ros_depth_stream.py` 在 ROS 话题无帧时不会更新 raw；切换源后停掉它，避免第二个 writer 互相覆盖。`scp/rsync` 会保留源 mtime，不能只凭 meta mtime 判活。
- 验收：`/station/status` 的 `depth.online=true / age_s<2 / dead=false`，raw 几秒内 mtime 变化且 `(480,848)`，`/snapshot/depth.jpg` 顶部真值带显示 `848×480` 且与当前臂相机同视角。顶部真值带先看 w/h/valid/最近/中位/中心，再判画面。
- 完整命令、旧故障复现、彩色化量程和参考脚本见 `references/station-depth-source.md`。

## 📡 面板要看“现场摄像头”时, 别接远端 ECS 快照 (2026-09-28 老倪: 「也不是现场摄像头」)

`硬件工具箱 · 摄像头实时画面` 原来只认 ① `https://datadrive.world/api/snapshot/latest`(Orin 侧 ECS 快照,
它**一直是 200**) ② Docker tap 落的 `cam_rs.png/cam_local.png` ⇒ 看着“已连接且在动”, 但**不是本机直连的现场相机**。

现口径: 现场画面 = **8791 的 `/snapshot/<name>.jpg`** (arm/local/local2/depth); 取帧共用口 `tools/cam_live_src.py`,
**帧龄取 `/stats` 里该路相机的 `age_s`**(相机自己的出帧时刻), **不许拿 0 或 HTTP 往返耗时冒充**;
负龄/取不到如实写「帧龄 —」。下拉已加三路现场实时流。

**但「自动」默认必须是【手臂相机】(arm / 随臂 D405 / Orin 硬连接), 不是本机那两个 USB 摄像头。**
2026-09-28 先改成"现场实时流·顶视 MAXHUB 优先", 老倪立刻回:「怎么变成笔记本USB连接MAXHUB的电视机摄像头了? 要手臂相机的」
—— 他的「硬件工具箱」默认就看臂上相机; 笔记本/MAXHUB 电视这两路只能进下拉作备选。
口径: `_CAM_LIVE_DEFAULT = "arm"`; 自动链路 arm → local2 → local → 远端快照 → 落盘文件。

## 🥽 AR 页面(8797 `tools/web/tcp-ar.html`)说"慢" —— 三层分开量, 别一上来查相机

- **打开**: 页面 88KB, DCL/load 实测 ~20ms; 画布「🥽 AR」按钮走 `ss_dreamview.ar_launch`(后台线程,
  先开页面再探服务) ⇒ 若还觉得"点了没反应", 查的是浏览器窗口拉起, 不是服务没起。
- **单帧**: `/snap/<cam>.jpg` 正常 3~9ms(PAGE 是**热读**的, 改 HTML 不用重启服务)。
  **`200` + `0 字节` = 该路没有帧**(8791 那路 `online=false / frames_served=0`), 不是页面/网络问题。
- **节拍**: `FPUMP.period` 就是显示硬顶(原 150ms=6.67fps, 现 60ms=16.67fps)。
  真实 fps 在页面里量: `performance.getEntriesByType('resource')` 数 `/snap/` 条数, 别拿 8791 `/stats` 当用户看到的帧率。
- **默认 `MOD3ON=true` ⇒ 走 `/api/module3d?img=1`**, 而 `_mod3_worker` 的 `period=0.15s`
  ⇒ 该模式下图像与框都被压到 ≤6.7Hz; 检测线程没结果时**必须降级到 `/snap`**(原实现直接 return ⇒ 永远黑)。
- **叠加的位姿也要查帧龄**: `/api/tcp` 的 `age_s` 到小时级 ⇒ 画面再新, 叠加的也是旧位姿(实测 7.3h)。
  页面上把 `tAge` 从 TCP 的 `age_s` 写成"帧龄"会把人带偏 —— 分清"画面帧龄"与"位姿帧龄"再报。
- **同一根因会同时打死两条路**: USB 网卡不在位 ⇒ `192.168.23.66` No route to host ⇒ arm 无帧 **且**
  TCP 真值冻结。别当成"相机故障 + 位姿故障"两件事查 —— 先 `ip -br addr` / `ip route get <orin>`。

## 🔌 本机不在产线网时，站点页**每一路**指向产线 IP 的源都必须走隧道

### 550C 同在 guest 网段时，先改工位页里 550C 的硬编码地址

- 判据与定 IP：`ip -br addr` 看本机是否在 guest 网段（本机实测 `10.163.148.97/23`）且产线 IP `192.168.23.70` 不通（ping 100% loss）。同网段扫 `8888/8806/8814/8816`，命中四口的即 550C（本机实测 guest IP **10.163.149.123**；`http://<ip>:8888/` 标题 = `Z-MAX 服务站 · Intel 550C`）。只改本机取数地址，不动 550C。
- `tools/cam_live_stream.py` 里 550C 有 **4 处**硬编码，漏一处对应面板照旧断：`/gs/live.jpg` 与 `/gs/live/health`（8816，`ZMAX_GS_RENDER` 可覆盖）· `/arch_status` 的 L4 三路（8806 采集 / 8814 训练 / 8816 渲染）· `GOLD_DEFECT_URL`（8821）。收口为 `INTEL_HOST = os.environ.get("ZMAX_INTEL_HOST") or "<550C guest ip>"`，四处 url 一律拼 `INTEL_HOST`；保留 `ZMAX_GOLD_DEFECT_URL` 兜底。
- 改完 **必须 `systemctl restart zmax-cam-live-stream`**（`cam_live_stream.py` 不是热读；只有 `station.html` 是 mtime 热读）。验收三证缺一不算通：`curl /gs/live.jpg` 200 且 `Content-Type:image/jpeg` + 几十 KB 真图 · `/gs/live/health` 有 `gaussians/fps/dev=xpu/age_s` · `/arch_status` 的 `l4` 有 `autocap_session/train_jobs/gpu/gs_gaussians`（不是空 dict）。再确认 `/station` 200、`8791` 仍 200。

- 🔴 用户说「8793/station 改成 550C」/「`http://<550C>:8799/station` 打不开」= 要 **550C 的 nginx 8799 反代工位机 8793**，不只是改页面里的 550C 取数地址。同端口号两家主人不同，别混：工位机本机 `:8799` 是 dashboard_server，550C `:8799` 是 nginx（配置 `/etc/nginx/conf.d/zmax-station-8799.conf` 里的 `upstream zmax_station`）。
  - 症状：TCP 能连但 **0 字节挂到超时**（`proxy_read_timeout 3600s` 把上游故障拖成浏览器转圈），连 550C 本机 `curl 127.0.0.1:8799/station` 也超时 —— 不是 404/502。根因是 upstream 写的是工位机旧 guest DHCP IP（换网/续租后失效），不是页面坏。
  - 判据/修法：`ssh intel@<550C> "sudo -n cat /etc/nginx/conf.d/zmax-station-8799.conf"`，与本机 `ip -br addr` 的 guest IP 比对 → 先 `sudo -n cp` 备份 conf → 主 `server` 改成 `server <本机guest IP>:8793 max_fails=1 fail_timeout=5s;`（旧的产线 backup 可留）→ `sudo -n nginx -t && sudo -n systemctl reload nginx`。
  - 验收：从本机 `curl http://<550C>:8799/station` 200（几百 KB）+ `/station/status` 200 + `/gs/live.jpg` 200。若 550C 的 guest WiFi 瞬断（ping 丢包/ARP incomplete/ssh 超时），先重试确认可达再判服务故障，别把闪断当配置错。

判据（一眼定性）：8791 `/snapshot/<name>.jpg` 回 **503「该路还没有帧（检查相机/源）」**，而源头设备本身正常。
本机只连办公室 WiFi、没插产线网卡时，`192.168.23.66:*` 与 `192.168.23.23:*` 都不可达 —— **不是相机坏，是 URL 指到了够不到的地址**。
先 `ip -br addr` 确认本机没有 192.168.23.x 网卡，再改源；**别在相机那头排查**。

### Orin 也换到 Corp-Guest 网段时：arm 源直接改指 Orin 的 guest IP，别死守 192.168.23.66

- 症状：`station` 其他格能看到 550C/3DGS，只有手臂相机空；`/station/status` 里 `arm.online=false`、`arm.err` 是连 `192.168.23.66` 超时（8791 日志 `读帧失败`）。同机 `cam_live_stream` 和 `ssh` 配置里的 `orin`/`orin-lan` 都还写着旧产线地址，而 Orin 已和本机、550C 同处 guest 网。
- 定位 Orin 当前地址：在本机 guest 同网段扫 `8792/8794/8797`（或 `ssh` 逐台认 hostname），不要假设旧 IP；`curl -m 4 -o /dev/null -w '%{http_code}' http://<orin-guest-ip>:8794/frame.jpg` 为 200 即可直连。Orin 上 `rs_sdk_hd.py`（`RS_PORTS=8792,8794`）两端口是同一路相机，改一个源即可。
- 改两处，**两处都要热加载**：① `~/.ssh/config` 的 `Host orin` / `Host orin-lan` 的 `HostName` 改成实测 guest IP（否则 `zmax-orin-legs` 等 ssh 隧道一直重启失败）；② `zmax-cam-live-stream.service.d/*.conf` 中实际生效的 `--arm-http` 候选源改成 `http://<orin-guest-ip>:8794/frame.jpg,http://<orin-guest-ip>:8792/frame.jpg,http://127.0.0.1:18792/frame.jpg`。drop-in 按字典序合并，`zzz-local-src-auto.conf` 会覆盖 `zz-arm-direct.conf`；逐个查 `grep -l -- '--arm-http' /etc/systemd/system/zmax-cam-live-stream.service.d/*.conf`，改完 **先 `daemon-reload` 再 restart**，否则 restart 仍带旧 ExecStart。
- 验收（经 550C 也要验）：本机与 `http://<550C>:8799/station/status` 的 `arm.online=true`、`fps≈25`、`age_s≈0.02`；`/snapshot/arm.jpg` 200（约 44KB，image/jpeg）且 `/snapshot/overlay_arm.jpg` 200（约 57KB）；Orin 或 550C 网络偶发瞬断时先重试一次，不要马上下结论服务坏了。

⚠️ **修好用户问的那一格不等于修好页面**：同一根因会同时打死所有写着产线 IP 的格
（arm · aoi_gold 判据图 · aoi_gold_raw 整板原图 · aoi_surface · depth）。改完一次要把每格都取一张验过再回话，
否则用户下一句必然是「XX 那张呢？」。

定式 = 两个常驻 ssh 本地转发（目标地址在 **Orin 侧**解析，所以能到产线网）+ 启动器自动选源：
```
zmax-orin-arm-fwd : ssh -NT -p 22022 -L 127.0.0.1:18792:127.0.0.1:8792   tashan@<ECS>
zmax-orin-aoi-fwd : ssh -NT -p 22022 -L 127.0.0.1:10082:192.168.23.23:10082 \
                                 -L 127.0.0.1:10083:192.168.23.23:10083  tashan@<ECS>
```
- 两个 unit 都 `enabled` + `Restart=always` + `ExitOnForwardFailure=yes`；用 key 免密（`-i ~/.ssh/id_ed25519 -o BatchMode=yes`），
  不要用 sshpass —— 密码进 unit 正文会漏进日志。
- **AOI 隧道保持端口号不变**（本地 10082 → 远端 10082），所以代码里只需换 host，不需要端口映射表。
- `cam_live_stream.py` 的 AOI 地址已收口成 `"http://" + _AOI_HOST + ":%d..."`（21 处），
  `_AOI_HOST = os.environ.get("ZMAX_AOI_HOST", "192.168.23.23")` ⇒ **不设 = 原行为一字不变**，产线网插回来自动走直连。
- `tools/start_station_stream.sh` 依次探测并打印选中的源：手臂先探产线直连、再探 18792；AOI 先探
  `192.168.23.23:10082/storage`、再探 `127.0.0.1:10082/storage`，命中隧道就 `export ZMAX_AOI_HOST=127.0.0.1`。
  两个"都不通"的分支要**明说该格会是空**，别静默起一个注定没画面的进程。

- **中央相机那一格（`local2`）源在 550C/Intel**：`http://<intel>:8812/snap.jpg`，本机靠 `zmax-intel-cam-tunnel`
  （`ssh -N -L 127.0.0.1:8812:127.0.0.1:8812 intel`，`intel` 走 ProxyJump → 跳板口 → 产线网）拿到。
  本机没有第二台 USB 相机时**别让这一格空着**：启动器按「550C 隧道 → ECS 中转」顺序探，探到哪个用哪个并把来源打印出来。
  该 unit 曾 `NRestarts=96` 长期崩（跳板口变更后 `Connection to UNKNOWN port 65535 timed out`），
  先修跳板再加它——先查 8812 有没有响应，再看 unit 状态。
- 🔴 **有 `--local2-url` 却被静默关掉 = `--no-local2` 默认值陷阱**：`--no-local2` 默认原为 `not os.environ.get("ZMAX_CAM_LOCAL")`；
  工位机 drop-in 为释放笔记本相机只写 `--no-local`、没设 `ZMAX_CAM_LOCAL=1` ⇒ `local2` 线程根本不启动：
  `/station/status` 里 `local2.online=false`、`label=""`、`frames_served=0`，中央相机格黑屏，但 8812 隧道和
  `zmax-usb-cam-http` 实际都是 200。判据：`/proc/<pid>/cmdline` 确实有 `--local2-url`，而启动日志没有「相机② 网络」行
  ⇒ 是参数闸不是源坏。修法：`--no-local2` 默认改 `False`（只有显式 flag 才关闭），有 `--local2-url` 就启动；
  重启后验 `/station/status` 的 `local2.online=true`、`label` 非空、`frames_served` 递增和 `/snapshot/local2.jpg` 200；
  550C 的 `:8799/station` 只是反代到工位机 `:8793`，同样要验 `local2.online=true`。
- **`8799/station` 是否实时看 `age_s/fps`，不是看 200**：nginx 反代关缓存后主相机 `age_s≈0`、overlay `≈0.1s`，
  页面轮询 local2 400ms / arm 600ms / depth 1500ms / 状态 5s；AOI 源本身低帧率。它是准实时监控页，
  不是 30fps 连续视频——汇报要把“相机源 fps”和“页面刷新周期”分开说。
- **第三条路 = ECS 中转（源侧推帧）**：设备上只读推帧 `POST /api/relay/cam/push?cam=<name>`（body 就是 JPEG 字节），
  本机/网页读 `GET /api/snapshot/<name>`。⚠️ `/api/relay/cam/<name>.jpg` 是 404；`/cam/latest.jpg` 会回**几周前的归档快照**
  （永远 200）—— 拿它当实时画面就是把旧图说成现场。契约细节、push→回读 md5 验证与测试帧清理见
  `references/ecs-cam-relay-and-intel-tunnel.md`。

验收（缺一不算通，全部取真图看尺寸/均值，不要只看 HTTP 200）：
- 手臂：`/snapshot/overlay_arm.jpg` 200 · ~54KB · 640x480（overlay 后 mean≈131，比裸帧 172 低是叠加改动，不是变暗）
- 金手指判据图 `/snapshot/aoi_gold.jpg` · 整板原图 `/snapshot/aoi_gold_raw.jpg` 1400x1171 · 表面 `/snapshot/aoi_surface.jpg`
- `8791/stats` 各格 `frames_served` 递增；arm 的 `age_s ≤0.3`
- **arm 连续两帧 md5 必须不同**（真在动）；**AOI 两格 md5 相同是正常的** ——
  它们的源是「工控机最后一次拍照」，不随轮询变。要它变就触发一次 `POST /capture_detect`（≈1.5s 出判决），
  别把"AOI 图不变"当成冻帧去查网络。

重启一律走官方脚本 `bash tools/start_station_stream.sh`（按端口找 pid 杀，不会杀错），
重启后先看它打印的「手臂源 / AOI 源」两行，再取图验收。
⚠️ 产品档（550A/550B/550C）与这些画面**没有关系**：550B 只负责起 VSCode 标定工程，
"切到 550B 就该看到臂相机"这个假设不成立 —— 那格空，查的是源地址通不通。

# Z-MAX 真机双相机 · 压缩实时流 + 运动摄录取证

## 触发
老倪说"把实时视频流发过来" / "移动机械臂的时候拍摄视频" / 画面卡顿要提实时性；
或要判定机械臂到底走了什么形状（用视频而不是只看 TCP 数值）。

## 现场架构（2026-09-26 实测）
| 路 | 源 | 特性 |
|---|---|---|
| 🦾 手臂(Orin) | `/realsense/color/image_raw` | **只有原始话题，无 `/compressed`**；相机**自身仅 1.92 Hz**（0.52s/帧 · 0.92MB/帧 bgr8 · ~1.77MB/s 上行） |
| 💻 笔记本 | `/dev/video0`（本机驱动） | 640x480，可 15~30fps，帧龄可到 0.03s |

⚠️ **带宽不是瓶颈**（1.77MB/s 仅占千兆链路 1.4%）；**延迟瓶颈 = 相机 1.92Hz + tap 的 1Hz 解码节流**。
压缩对"显示/推送"有意义（手机/WiFi 省 93%）；对 Orin→4060 链路无意义 —— 要压必须在 **Orin 侧**，
而那是产线在役配置（改它等于动在役感知链，**须老倪点头**）。相机帧率是硬上限，代码再快也提不上去。

## 三条通道（按需要选）
1. **慢（现成）**：读 `ss_remote_tap.py` 落的 `~/zmax_ss_remote/cam_rs.png` —— 只有 **~0.5fps**
   （该 tap 是 `raw=True` 订阅 + **1Hz 解码**，源码注释原话「raw 订阅, 1Hz 解码」省 CPU）。
2. **快（推荐）**：容器内跑 `tools/ros_arm_tap_raw.py` 按相机原生帧率订阅 → **原子写**（tmp+rename）
   `/dev/shm/zmax_arm.raw` + `.meta` → 本机 `tools/cam_live_stream.py --arm-raw` 用 cv2 压 JPEG。
   实测 **帧龄 1.80s → 0.26s（6.9x）· 0.50fps → 1.86fps（3.7x）**。
   ```bash
   sudo docker run -d --name zmax-arm-raw --restart unless-stopped --network host \
     -e ROS_DOMAIN_ID=0 -v /dev/shm:/dev/shm -v /home/ubuntu/zmax/tools:/repo:ro \
     ros:humble-ros-base bash -lc 'source /opt/ros/*/setup.bash; exec python3 /repo/ros_arm_tap_raw.py'
   ```
   ⚠️ **rclpy 订阅不能带 `raw=True`** —— 回调拿到的是 CDR 字节，没有 `.encoding/.height`
   （实测崩在 `'bytes' object has no attribute 'encoding'`）。要像素就别用 raw 订阅。
   ⚠️ 容器里**没有 cv2**（只有 numpy）→ 容器只搬字节，编码放本机（本机 `gui-venv311` 有 cv2 5.0）。
3. **推送**：`tools/cam_live_stream.py --port 8791 --quality 70 --fps 20 --arm-raw --local-dev 0`
   → `/`（两路看板，自动 0.7s 刷新 stats + 动作条）· `/arm.mjpg` · `/local.mjpg` ·
     `/snapshot/arm.jpg`（给飞书/取证）· `/stats`（fps · 每帧KB · 压缩比 · 帧龄）·
     `/motion`（当前动作，直读 `~/zmax_data/l2_daemon.log` **尾部 64KB** → 方向/Δ/pos/下发于 N 秒前）
   对外：`http://10.163.146.78:8791/`（WiFi）· `http://192.168.23.50:8791/`（产线口）

   ⚠️ 读 L2 日志**只 seek 到末尾 64KB** 再 `splitlines()` —— 全读会在日志长起来后卡住 HTTP 线程。
   动作条与相机用**同一系统时钟**渲染（日志里的 `[HH:MM:SS]` 转 epoch 与 `time.time()` 相减）→
   这是老倪要的"动作与视频实时同步"的实现口径，**不是事后拼接**。刷新 0.7s；动作 <20s 内亮绿灯。

## ⚠️ 手臂相机 1.83Hz：**不是设备上限** —— 已修到 16.6fps
老倪两次说"卡顿/不实时"后做过完整证伪（方法见 skill `low-latency-camera-streaming` 的
`references/frame-rate-ceiling-diagnosis.md`）。
🔴 **本节早期结论"就是设备上限、代码/链路无解"已被推翻，不要照抄去给用户下结论**：
重启节点实测 1.860 → 1.875Hz，连 `color_fps=30 + depth_fps=30 + publish_rate=30` 三重覆盖都毫无变化。
真正的两层根因与修法见下面「✅ 已经修好的那两层」。逐条证伪的过程证据仍然有效，继续保留在下：

- 节点：`install/camera/lib/camera/realsense_source`（PID 随 `ros2 launch launch/start.launch.py` 起）
  → 真实实现是 **编译好的 Cython `.so`**（`camera/realsense/realsense_node.cpython-310-aarch64-linux-gnu.so`），**无源码可读**。
- 启动参数文件 `/tmp/launch_params_*` 里 `color_fps:15 / depth_fps:15 / publish_rate:5.0 / frame_timeout_ms:5000`。
- **运行时 `ros2 param set` 全无效**（`publish_rate 5→15.0`、`color_fps/depth_fps 15→30`、
  关自动曝光+曝光压小、`max_points 50000→0`）→ 帧率始终 **~1.83Hz** ⇒ **参数只在启动时读**。
- `lsusb -t` = **USB 3.2 / 5000M**（非带宽）；节点 CPU 仅 **38.5%**（非算力）；
  `/dev/video0-5` **全部被同一 PID 独占**（无法另开一路高速流）。
- ⚠️ `ros2 param set` 数值参数**必须传 DOUBLE**（`15.0` 不能写 `15`，否则报
  `Wrong parameter type, expected 'Type.DOUBLE' got 'Type.INTEGER'`）。
- 🔴 **生产参数原值（试完必须逐项设回 + `param get` 回读确认）**：
  `color_fps=15 · depth_fps=15 · publish_rate=5.0 · color_exposure=156.0 · color_auto_exposure=True · max_points=50000`
- **重启该节点只解得开"挂死"，不改变帧率**（实测 1.860→1.875Hz，参数覆盖同样无效）。
  但 launch 由 `project_launch_utils.generate_named_project_launch_description()`
  动态生成，**静态核不出 `respawn`** ⇒ 未确认自动拉起前**不要 kill**（产线会丢感知）。
  要做真修（用直驱节点替掉它）必须先拿到老倪授权 + 备好原命令与参数文件以便回滚。
⇒ 交付时把"链路延迟已优化到底"和"帧率瓶颈在哪一层"分开说，不把"压缩比/延迟优化"说成"解决了卡顿"。

### ✅ 已经修好的那两层（授权后实测）
1. **型号层**：相机是 `Intel RealSense D405`（立体深度，**物理上没有 RGB 传感器**），厂商节点日志里有
   `RealSense color sensor not found, skip color option config` ⇒ 它配的 `color_fps`/曝光/分辨率
   **从未生效过**，跑的是内部回退路径。**这就是"改参数永远没反应"的答案。**
2. **传输层**：D405 硬件在 640×480 支持 **5/15/30/60/90 fps**（`pyrealsense2` 实读模式表，非猜测），
   pyrealsense2 直驱实测 30/60/90 全部达标；**但一发布到本机 DDS 就掉到 4.6fps**
   （921KB/帧 装不进 208KB 的 UDP socket 缓冲 → 分片丢包重传 → **216ms/帧**）。

**修法（已上线，双通道，产线零回退）**：Orin 上跑 `tools/rs_fast_node.py` —— pyrealsense2 直驱 30fps：
- ① 每帧压 JPEG(q72, ~32KB) 落 `/dev/shm` + 起 HTTP `:8792/frame.jpg` ⇒ **绕开 DDS 大消息这条死路**；
  4060 侧 `cam_live_stream.py --arm-http http://192.168.23.66:8792/frame.jpg --arm-fps 30 --fps 30` 取用
  （**`--fps` 默认 15 会封顶，必须一起传 30**，否则只能到 15fps）。
- ② DDS 仍按**原话题名**发 color/depth/camera_info，限流 ~2.2Hz（**≥ 厂商原 1.9Hz ⇒ vision_tag 不回退**）。
- ③ 守护脚本挂了自动拉起；**Orin 重启后厂商 launch 会抢回设备**，此时重跑一次切换脚本即可。

实测：**手臂 1.86 → 16.6 fps（8.9×）** · Orin 端产出 22.9fps · CPU 75~92%（厂商 92% 只出 1.9fps）。
完整配方、取舍与回滚编排见 `low-latency-camera-streaming` 的
`references/high-rate-camera-bypass-node.md`。

## 压缩收益（实测 JPEG q70，640x480）
| 路 | 原始/帧 | q70 | 压缩 | q60 | q80 |
|---|---|---|---|---|---|
| 手臂(Orin) | 921KB | **29.1KB** | **30.9x** | 24.5KB | 37.0KB |
| 笔记本 | 900KB | 38.4KB | 23.4x | — | — |

MJPEG（`multipart/x-mixed-replace`）天然免解码缓冲 → 低延迟；服务端**只推最新帧、旧帧丢弃**（不积压）。

## 运动摄录：eye-in-hand 相机拍不出"臂自己动"
臂一动相机跟着动 → 画面里**臂不动、只有背景平移** → 单看视频看不出走了方形。
老倪会因此判定"动作和视频不匹配" —— **交付时必须先把这层语义讲清楚**（画面里没有臂是正常的，
场景平移量 = TCP 真实位移），并把位移可视化出来，否则他只会看到"不动"。
**做法**：录手臂流 + `cv2.phaseCorrelate`（**必须加 Hanning 窗**，否则边界效应带偏）测帧间位移
→ 积分成轨迹 → 另起面板实时画出来。
- **每步方向必须对得上**：用方向性光流逐段验证（脚本见 `low-latency-camera-streaming` 的
  `scripts/verify_motion_in_video.py`）。实测 8 步 `dy=-3.04 → dx=+5.19 → dy=+2.96 → dx=-5.19`
  完美交替 ⇒ **视频确实精确拍到了命令动作**，这是"不是发错片"的硬证据。
- **自标定**：用"每边命令 10mm"反算 mm/px（实测 8.41px/边 → **1.19mm/px**）→ 轨迹坐标直接读成**真毫米**。
- **去线性漂移**再画（`traj -= linspace(0,1,n)[:,None]*traj[-1]`），否则累积误差把方块画歪。
- 实测 1cm 方块：整圈跨度 12.1x10.4mm · 各边 8.6~12.0mm（均值 10.3）⇒ 与命令吻合。
- 脚本：`tools/record_mjpeg.py`（录 MJPEG→MP4，按实测 fps 写入所以播放速度=真实速度）+ 合成脚本做双面板。
- ⚠️ **长循环录像要绝对位姿驱动**（相对位移逐步累积漂移，十几分钟就走样）—— 见 skill `real-arm-motion-control`
  的 `line_rel` 漂移节；路点生成器 `tools/make_abs_path.py --d <边长mm> --prefix <前缀>`。

### 双相机"同步抓拍"（老倪要照片而不是视频时）
`tools/loop_snap.py`：循环下发动作 + **每步稳定后同一时刻取两路最新帧**
→ `c{圈}_s{步}_{技能}_{arm|lap}.jpg` + `manifest.json`（每张含采集 epoch / 帧龄 / std）
→ 再拼两张交付图：**①每圈一对并排（手臂|笔记本，带时刻/帧龄/std）②全部步的手臂画面网格**。
用法：`python tools/loop_snap.py <逗号分隔技能序列> [speed] [每步等待秒]`（序列可传相对技能或绝对路点技能）。
- ⚠️ 抓拍前必须**等手臂路来新鲜帧**（帧龄 ≤0.25s，最多等 2s）再取两路 —— 否则抓到运动/收尾相位，
  同位姿两图差异非单调，会被误读成"位置漂移"。漂移 vs 帧相位的区分判据见 skill `real-arm-motion-control`。
- **两相机"同步"的物理上限 = 手臂帧龄**：实测两路采集时差中位 **193~219ms**（手臂 0.24s vs 笔记本 0.03s）。
  按这个量级如实报，别说成"同时"。
- ⚠️ 端点名是 `/arm.mjpg` 与 **`/local.mjpg`** —— 按"笔记本=laptop"猜 `/lap.mjpg` 会 404，
  且抓拍线程会**静默只存下一路**。抓完先数 `ls /tmp/pairs/*_arm.jpg | wc -l` 与 `*_lap.jpg`
  **两路张数是否相等**再往下走。

### 合成录像（双面板 + 动作条）= "动作与双相机同步"的直观证据
`tools/record_sync.py <秒数> <out.mp4>`：左=手臂流 · 右=笔记本流 · 底部=动作状态条
（直读 `/motion`，与画面**同一系统时钟**渲染，非事后拼接）→ 转 H.264 后发飞书。
- ⚠️ **cv2 VideoWriter + 采集 daemon 线程 → 退出时 C++ 线程析构崩溃**
  (`terminate called without an active exception`；文件其实已写完，但退出码难看、偶发丢尾)。
  修法：写完 `vw.release()` 后 `sys.stdout.flush(); os._exit(0)` **直接退**，别让 daemon 线程走析构。

## 配套：驱动小范围动作来摄录（方块/往复）
摄录要”有东西动”，常见需求就是让臂走小方块。四方向技能已注册（都是 `ros:"line_rel"`，参数只有 `d_mm`）：
`L2.lift`抬升=+Z · `L2.lower`下降=-Z · `L2.left`向左=+Y · `L2.right`向右=-Y → 抬升→向右→下降→向左 = 闭合方块。
`d_mm` **min=5** → 1cm 方块合法。

- **速度从 `spec.speed` 传**（daemon `sp = spec.get("speed", 60)`，技能级 `speed_max` 再收口）。
  实测标定（TCP 50Hz 快采样，三点）：**speed 11/19/30 → 1.17/1.90/3.00 mm/s ⇒ ≈0.100 mm/s 每单位**
  （要 1/2/3 mm/s 就下 `speed=10/20/30`；daemon 注释里那个 0.093 偏悲观，别拿它换算）。
- 下发：`echo '{"skill":"L2.lift","d_mm":10,"speed":11}' > ~/zmax_data/l2_cmd.fifo`
  → daemon 日志打印 `目标 … pos=(...) · Δ=(…)mm ↑上升(+Z) · 位姿来源 direct` —— **这就是现成的每步取证**。
- 每步给 **17s** 足够（10mm@~1.1mm/s ≈9s + 服务开销）；8 步方块实测 TCP Δ 逐位 **±10.00mm**，闭合误差 0.01mm。
- ⚠️ **别用 `docker run ros2 topic echo` 做每步取证** —— 每次起容器 ~4s，8 步会把整轮拖到 4 分钟以上（录像窗口都不够）。

### ⚠️ `/tower_light/status` 会假报 `state:"estop"`（2026-09-26 现场）
现场 tower light 报 estop，老倪确认是**假急停**（“假急停，现场安全，没事”）。
→ **别拿 tower light 当急停判据**。权威看：`/emergency_stop` `/physical_estop` `/usb_estop`（无消息=无急停）
+ `/robot_status` 的 power_state/operation_state/has_error 三查。报 estop 时把这三个话题的实测输出列给现场判，
别自己决定“到底能不能动”。详细解锁序列见 skill `real-arm-motion-control`（用户自持）。

## 取单帧 / 探端点（别下整条流、别信 200）
- **MJPEG 是无限流, 不是文件**: `curl -s <host>/arm.mjpg -o f.jpg --max-time 25` 会一直下
  —— 实测 25s 吃下 **28MB** 且停在半帧(文件不可用)。要"一帧"就 socket 读到 JPEG 边界:
  连上 → `GET <path> HTTP/1.0` → 累积 recv → 找 `\xff\xd8\xff`(SOI) 再找 `\xff\xd9`(EOI) → 切出来即完整一帧
  (**必须带上限 4MB + 超时**)。要"最新一帧"就断开重连, 别在同一连接上等。
- **HTTP 200 不等于端点存在**: 设备侧小 HTTP 节点常写成 `do_GET` 的 catch-all(未知路径返回同一份状态 JSON)。
  实测某相机节点只有 `/frame.jpg` 是真图(首字节 `ffd8ffe0`), 其余 `/depth* /status /info` **全是同一份 45B JSON**。
  判据: 逐路径比 `%{size_download}` 与首字节(`head -c 4 | xxd -p`) —— 大小+类型完全一样 = 兜底路由, 端点不存在。
  别把"200 + JSON"读成"端点有了只是没数据"。

## 对外交付：手机/APP 在别的网络看现场（公网通道）
内网 IP（`10.163.146.x`）出不了办公网 ⇒ 手机 4G / 外网 / 云主机**全打不开，这不是页面坏**。
对过的网段隔离实测：同办公网的 Mac（`10.163.148.x`）也够不到 `146.x` ⇒ 别在内网侧找原因。
定式 = **源侧推流 + 域名侧端口转发**，各干各的：源侧把流做成"别人拿来就能转发"的东西（只读闸门 + 机器可读清单）；
域名侧做 frp/nginx 转发与打包。**接口要定成 `host:port`，不要定成隧道 URL**（URL 会变，见 ④）。

### ① 暴露前必须加只读闸门（红线，先做这个再谈穿透）
`cam_live_stream.py` 上带着 `/ctl/arm` `/ctl/move`（真机动）与 `/gen`（真触发拍照+大模型调用）。
**把整条端口露到公网 = 把机器人放网上。** 定式：穿透只指向一个**只转发 GET 白名单**的小代理
（`tools/tunnel_proxy.py`，systemd 常驻，监听 8891 → 上游 8791），POST/PUT/DELETE 一律 403，
且 `/ctl/*` `/gen` `/station` `/tap` **即使带正确口令也 403**（点名拒绝列表优先于白名单判定）。
- 口令走 URL `?k=<token>`：首次带口令打开时由代理回 `Set-Cookie`，页面内**同源**子请求（MJPEG/`scene.json`）自动过闸——
  不靠 JS 兜（JS 兜不到 `<img>`/`fetch` 之外的路径）。
- **验收是一张真值表，不是"应该没问题"**（`tools/verify_tunnel_gate.py`）：只读路径 200 · 无口令 403 ·
  **带口令的 `POST /ctl/move` 必须 403** · `/gen` 403 · 随手路径 403。实测 14/14 才准放行。
- ⚠️ **判据自身要先被证伪**：拿 `str(status)` 去比 int 期望值会**整表报 ✗**（真值其实全对）；断言前把状态码转 int，
  并留一条已知必过的控制项。白名单要按"页面真正请求的路径"定（先在页面里 grep `fetch(`/`src=`），否则穿过去是残页。

### ② 先量通道，再承诺视频（这一步不能省）
| 通道 | 实测吞吐 | 能承载 |
|---|---|---|
| 本机闸门（局域网） | 497 KB/s ⇒ 10.3 fps | 原始 MJPEG ✓（代理零损耗：10.3 vs 直连 10.2） |
| 免费 ssh 隧道（localhost.run） | **21~66 KB/s ⇒ 0.8~1.5 fps** | 只能"看得见"，谈不上流畅 ✗ |
- **快照轮询不是视频流**：100KB/帧 × 10fps ≈ 34GB/日，ECS 与 4G 都吃不消——别把"轮询快照"当方案交。
- 建隧道前先探可达性（`/dev/tcp/<host>/<port>` + 服务站点 HTTP）：本机实测 **Cloudflare 边缘不通**
  （cloudflared 走不了），localhost.run（ssh 22）与 bore.pub 通 ⇒ **别按网上教程默认选 cloudflared**。
  `ssh -T -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -R 80:localhost:<闸门口> nokey@localhost.run`
  免安装免账号且**自带 HTTPS**（HTTPS 关键：App 内 https 页面取 http 子流会被混合内容拦死）。

### ③ 窄通道要"降码率"，不是"降低体验承诺"
给公网做一路**三相机拼图流**（一张图 = 三个相机，正好对上老倪说的"现场是三个相机"）：
`/wall.mjpg?w=400&q=60&fps=2&layout=v`（`/wall.jpg` 出单张给轮询/云主机）。
实测 400px/格 q60 2fps ≈ **56KB/s**，刚好落在隧道能力内；每格底部必须印 **路名 · 拍照时刻 · 帧龄**
（画面自己要说清是什么，老倪会把画面当结果看）。单路原始流（≈450KB/s）只留局域网。
- 拼图由**代理本地合成**（PIL 解码三张 `snapshot/overlay_*.jpg` 再拼）⇒ **不动在跑的推流服务**
  （改它要重启、会打断现场观看）；代理是独立进程，重启代价为零。
- 顺手出一个 `/live.json` 清单（每个流的地址/码率/参数/口令 + 当前 fps + "哪些路径永不外放"），
  让转发与打包那侧**照单接线、不用猜**。

### ④ 两个把我坑到过的点
1. **慢依赖必须搬进后台线程**（叠加路掉到 3fps 的真因）：叠加线程每 2s 同步读一次 TCP 真值，
   而快路径（容器写的 `tcp_pose.json`）只认**新鲜度 ≤1.5s**，写它的容器没了 ⇒ 每次回退
   `sshpass ssh ... ros2 topic echo`（单次 0.3~8s、timeout=20）⇒ 渲染被拖成 **2.1~4.3fps**（原始流其实 29.9fps）。
   修法：**后台刷新线程**（2s 一刷）+ 渲染循环只取最新值、**永不阻塞**；标签从"实时真值"改成
   **`真值 · N.Ns前`**（缓存值不许冒充实时）。实测 3.0 → **10.0 fps**、最大帧龄 5.8s → **0.08s**。
   排查顺序：**先证伪源端**（Orin 侧 35/35 成功、失败率 0%、延迟中位 3ms ⇒ 不是抖动），再往本机找同步阻塞。
2. **隧道 URL 是易失的**：systemd 里给隧道 unit 写 `Requires=<闸门>.service` 会让"重启闸门"**连带重启隧道** ⇒
   公网 URL 换掉 ⇒ 已烧进 APK 的地址立刻 503（`/wall.jpg` 复现 3/3 失败就是它的症状）。用 `Wants=`（软依赖），
   且**别把易失地址当成客户端的唯一地址**（见 skill `android-webview-shell-apk`）。

## 坑
1. **`tools/record_mjpeg.py` 只在收完帧才写文件** → `pkill` 会丢掉**整个**视频（第一次就这么丢了两段）。
   已加 SIGTERM/SIGINT 处理：收到信号只结束采集循环、正常落盘。**改完记得也让调用方用 `wait` 等自然结束**。
2. **飞书一条消息发多个 MEDIA 可能只到 1 个** → **视频一次发一条**；仍收不到就改发**帧序列图**（图片必显示）。
3. 送飞书前转 H.264：`ffmpeg -i in.mp4 -c:v libx264 -preset veryfast -crf 25 -pix_fmt yuv420p -movflags +faststart out.mp4`
   （体积降 ~10x：3.2MB→2.0MB；合成双面板 5.3MB→0.9MB）。`mp4v` 四cc 有些客户端不播。
4. 老倪会追问"XX视频呢？" —— 收到这句=**媒体没送达**，不是内容不对；先核实文件有效+与另一路内容不同，再单独重发。
5. **某一路帧龄上万秒 = 先查"谁在产它", 别从相机那头往上查**: 第一步是落盘文件的 mtime + 写入方
   在不在(`ps` / `docker ps -a`) —— 写入方常是个容器或守护进程, **栈一重启就整个没了**, 文件停在几小时前,
   而源设备与 ROS 话题一切正常。实测 depth 那路就是这么挂的。
6. **新起的 DDS 读进程会静默起不来（不报错、没输出、文件都不创建）**: FastDDS 报
   `[RTPS_TRANSPORT_SHM Error] Failed init_port fastrtps_portXXXX: open_and_lock_file failed` 时,
   进程可能死在 `rclpy.init` / `create_subscription` 阶段 —— 症状是**连自己那句"开始订阅"日志都没有**。
   修: 起读进程时加 **`FASTDDS_BUILTIN_TRANSPORTS=UDPv4`**（进程能正常进订阅态）。
   ✗ **机器人在役时严禁 `rm /dev/shm/fastrtps_*`** —— 那是栈自己的通信段。
   排查顺序要固定: ① 在 **Orin 本机** `ros2 topic info <话题>` 看 `Publisher count` —— 有发布者就说明驱动在发,
   **不要重启机器人栈**（会掉相机节点、要手工重拉整条 launch）; ② 再查读侧（SHM/发现/容器）;
   ③ `ros2 topic echo` 报 `choose_qos`/无法推断 QoS 也是**发现**没建起来, 不是话题名写错;
   ④ **一次失败不算路线不通**: "同一读进程上午能读到、栈重启后再也读不到"是常态(老 participant 发现状态脏),
   重启读侧进程值得试, 但必须拿**一个非 null 的真值**做判据 —— `ros2 topic hz` 有速率 ≠ 你能读到消息。
   想换 RMW(cyclonedds) 先确认这台机装了（`dlopen … librmw_cyclonedds_cpp.so: cannot open shared object file` = 没装）。
7. **“取到了帧”要用两路端点互证**: 同一相机常有两条独立读取路（Orin 侧 JPEG 桥 `:8792/frame.jpg`
   与推流服务 `/snapshot/<cam>.jpg`）——**同时刻各取一张, 比字节数 + `cv2.imread` 的尺寸/均值**,
   两者一致且均值正常才算真帧（实测两路同为 `200/34214B`、640×480、均值 131.9 ⇒ 链路与渲染都真）。
   均值 <10 或字节数极小 = 全黑/占位图。

## 🎬 8802 渲染帧也能直接出直播流 (2026-11-09 老倪: 「这个窗口直接做成 8802/video 可以么?」)

- `GET :8802/video?fps=1..15&cam=close|ar3d` → `multipart/x-mixed-replace` MJPEG; `:8802/live` = 全屏 HTML 外壳(带尺寸/观看时长/断流10s自愈)。
  默认 `cam=ar3d`(全景 = AR 场景那个画面), 要料盘特写给 `?cam=close`。
- 帧源就是 `/frame.png` 那一份: 实测流首帧 md5 == `/frame.png?cam=ar3d`(178643B, `f5444ac4b3`)。带 `az/el/dist/tx/ty/tz/fovy`
  则逐帧走 `render_free`(渲染线程的 FREE_Q + 独立 `MjvCamera`), **不动机位相机**。
- 🔴 静止场景必须去重: 站点相机 `n` 一直在涨但像素**逐字节相同**(实测连收 8 帧 md5 全同) ⇒ 同 md5 只按 1fps 发心跳帧,
  否则 12fps × 178KB ≈ 2MB/s 白烧带宽(WiFi/手机受不了)。去重后实测: 静止 3s = 3 帧, 关节微动 3s = 8 帧/6 唯一。
- 并发上限 3 条(第 4 条 503 `too many streams`), 客户端断开自动减计数 —— 不设上限会把渲染线程吃满并拖慢 L2。
- 重启: `sudo -n systemctl restart zmax-ar-render`; 起来后 `mode` 回到 **idle**, 要 `POST /control {"mode":"sim"}` 才恢复物理步进。
- 🔴 `/control` 的 `L/R` 是**角度(deg)**; `/state.json` 的 `truth.qR` 是**弧度** ⇒ 直接回灌会把臂甩到 ~0
  (实测 qR[1] 0.5017 → 0.0087 rad)。要还原位姿必须 `math.degrees()` 再发, 发完 `truth.qR` 回读对账(实测误差 ≤0.1°)。

- 🔴 画面静止 ≠ 流坏了: `mode=sim` 且没有 `/control` 下发时, 只是**没有驱动源**, 像素逐字节相同(实测 5s 只 4 个不同帧,
  且只是字节级微抖动)。判流死活看「5s 内不同帧数」, **不看** `/status.json` 的 `n`(n 在涨但像素可能全同)。
  要它真动: `POST :8805/api/run` 让站跑一轮 —— 实测 22s 收 130 帧/121 个不同帧, 阶段 perceive→act→done, cycle=1,
  证据图 `zmax_data/ss_live/video_cycle_proof.png`。
- 🔴 开窗口别用 Python `webbrowser.open`(snap chromium 下静默失败: 不报错也不开窗, 人看着像"点了没反应")。
  固定写法: `chromium --new-window <url>` + `wmctrl -a video` 抬前台, 并**每次点击落一行日志**
  (`zmax_data/logs/ar3d_video_open.log`: 时间/ok/how/display/url) —— 没日志＝点击没进处理器, 日志 ok=False＝环境没浏览器。
  实测: 窗口数 8→9、日志 `ok=True how=chromium --new-window`。
- 🔴 与 8797/ar3d 同机位: 页面每 500ms `POST //<host>:8802/cam`(变动即推 + 2s 心跳), 8802 `/video` 每帧读
  `zmax_data/ss_live/ar3d_cam.json` 用同参数渲染; 相机不动就复用上一帧(自由机位单帧 ~70ms); 6s 没收到退预设机位。
  实测: `/cam` age 1.0s follow=true, 流首帧 vs 同机位 `/frame.png` 平均像素差 0.004(差>8 占 0.01%)。
  边界: 流里只有 MuJoCo 场景本体, 页面矢量层(围栏/位置细胞/YOLO框)不进流 —— 只能"同机位同姿态", 不是同一张图。
  改了 `tools/gui/simulink_module.py` 必须**重启 GUI** 才生效。

### 🔴 `/video` 是「按 Accept 分流」的双面端点 —— 地址栏打不开是退化, 不是"正常现象"

- 浏览器**地址栏**打开 `http://<host>:8802/video`(Accept 含 `text/html` 且 `Sec-Fetch-Dest: document`)⇒ 服务端把 `p`
  改写成 `/live` 回 **HTML 外壳**; `<img src="/video">`(`Sec-Fetch-Dest: image`)照旧拿 MJPEG。判据三行:
  `curl -H 'Accept: text/html' /video` → `200 text/html` · `curl /video` → `200 multipart/x-mixed-replace` ·
  浏览器开 `/video` 标题 = `Z-MAX 8802 · 渲染帧`。带参老书签 `/video?fps=12` 同样生效。
- **地址栏开 /video 一直转圈 / 一片空白 = 在跑的是没有分流的旧代码**, 实测无头浏览器导航直接 timeout。
  别拿旧结论"导航一直加载中是正常现象, 用 `naturalWidth` 判活"收工 —— 用户看到的就是「video 网页打不开」。
  修代码 + 重启服务(`sudo systemctl restart zmax-ar-render`), 再按上面三行复验。

### 🔴 直播页要能**右键**「在新标签页打开图片」⇒ 页面必须拉单帧 PNG, 不能直接挂 MJPEG

`<img src="/video">` 的右键菜单只会开一条 multipart 流(空白/一直加载), 另存为、复制图片地址同样无效。
定式: 外壳页每 100ms 把 `src` 换成 `/frame.png?cam=ar3d&live=1&_=<ts>`(角标写 `PNG 10fps`), 右键那条地址就是一张真 PNG
(实测相隔 1s 两张 172KB/180KB, 内容在变)。配套后端: `/frame.png?cam=<非close>` 在没有 `views[cam]` 缓存帧时
必须**现场渲染**(`render_free(_cam_sync_read() or {})`, 与 `/video` 同口径), 否则页面一没在推视角就恒 503。
Windows 上由计划任务托管 8802 还有两个硬条件(Interactive 会话 + `MUJOCO_GL=wgl`), 见
`windows-plant-host-operations` 10.13。

### 🔴 拉单帧必须带 `live=1`, 否则直播窗口与 AR 页机位不同步

`/frame.png?cam=ar3d` 走的是 `views["ar3d"]["png"](预设机位缓存), 而 AR 页的机位是 `POST /cam` **推**过来的
(`zmax_data/ss_live/ar3d_cam.json`) ⇒ 页面拉缓存, 画面永远停在上次预设视角, 用户看到的是「/video 与 AR 场景不同步」。
`live=1` 时后端先 `_cam_sync_read()`(只认 ≤6s 的新鲜相机)再 `render_free(cq)` 现场渲染; 没有新鲜相机才退回缓存 ——
**不假装同步**(退缓存时角标应能看出是预设机位)。

判据(可复现, 同一时刻取两帧缩到 240x180 逐像素比): `/video` 帧(MJPEG 本就按推送相机渲染) vs `live=1` 帧 ⇒ diff≈0.0 / 0 像素;
换 `?cam=ar3d` 缓存帧比 ⇒ diff≈13 / 4000+ 像素, 后者就是「不同步」的量化证据。单帧耗时 50~80ms(960x720), 10fps 够用。
外壳页角标要写出来源(`视角:跟随 ar3d 页面 N.Ns前`), 用户才能自己判同步活在不在。

### 🔴 把 8802 帧贴成 AR 画布底图(「🎥 MuJoCo 同视角」, 2026-11-09 老倪选 A 方案)

画布/渲染两套场景**本身不同源**(AR 有龙门架·料盘满载, 8802 无龙门·料盘 3 件), 延迟对不上是错觉 ⇒ 解法是
把 8802 帧当**真值底图**贴在 canvas 下面, 矢量层照画。三条硬规则:

- **对齐不用再标定**: 用页面同一针孔相机(F=416.6 / CX=490 / CY=288.5)把 1600×600 桌面四边形与四个料盘框
  投到帧上, 残差 5~10px ≈1% 画布宽, 无方向性偏移 ⇒ 相机与几何都别动。
- **必须双缓冲**: 每帧直接改可见 `<img>.src`, Chrome 先清空再加载 ⇒ 黑帧一闪一闪, 用户报「画布疯狂跳动」。
  定式: `new Image()` 预载, `onload` 里再把 URL 赋给可见 img。判据: 连拍 6 张, 画布区 mean/亮像素必须稳
  (实测 50.4~50.6 / 30.7% 不动); 改前 1.2s 间隔就有 12~14% 像素在变。
- **渲染帧欠曝要在显示层提亮**: 中位亮度 17/255、72% 像素 <25 ⇒ 料盘/机械臂在矢量下面几乎全黑,
  用户会以为「底图没开/没对齐」。给 `#mjframe` 加 `filter:brightness(2.4) contrast(1.08) saturate(1.05)`
  —— 只改显示, 不动渲染与标定; 暗像素占比 72%→38.5%、亮像素 30.7%→35.8%。
- **拉图节拍别和直播窗抢渲染线程**: 画布 650ms + 直播窗 6fps 就够; 原 400ms + 10fps 会把 50Hz 物理的
  渲染打成 ms 39~148 抖动, 看起来又像「跳」。
- 默认进页面即 `mjToggle()`(A 方案), 按钮仍可关(关掉就没有真值底图)。

## 📵 发图前先查同帧 —— 同一张就别发 (2026-10-26 老倪: 「现在是 wifi 环境, 发图片之前看看是不是相同帧, 相同帧就不要发了」)

WiFi 带宽有限, 而相机链路坏的时候 HTTP 端会**反复吐同一张缓存图**: 实测臂相机连抓 5 次(跨 4.8s)
md5 全同、都是 30524B —— 这就是「画面冻结」, 发出去既费带宽又让人把冻结当成现场。

- 取图统一走 `tools/snap_if_changed.py --cam arm|local|central|all`: 与**上次成功发出**的那一帧比 md5,
  不同 → 打 `SEND <path>`(可发), 相同 → 打 `SAME <n>s md5…`(不发, 只说"还是同一张"), 计数落
  `zmax_data/runtime/last_snap.json`。排障要看死帧原样时加 `--force`。
- 判冻结用**同 md5 + 帧龄在涨**, 别用"有帧返回"当活着的证据; 确认冻结后先查生产者
  (Orin `rs-fast-node` / D405 USB), 不要靠重发图让用户"再看看"。
- 老倪会把画面当结果: **没变化的帧不要发**, 直接说"这路还是同一张(已 Ns)"并给根因。

### 冻结往上追一层: 「unit 文件在 `~/.zmax/systemd/`」≠「已装成开机服务」
实测 Orin 重启后 `8792` 无人监听, 而本机 8791 的 arm 格仍回 200、永远是同一张 —— 因为 `rs-fast-node.service`
只躺在 `~/.zmax/systemd/` 里, 没 `cp` 到 `/etc/systemd/system/` + `enable`。「相机没坏、页面上却有图」是最坏的组合。
- 判据: 取图 md5 跨 4~5s 不变 + 帧龄在涨 → `ssh orin 'ss -ltn | grep 8792'` + `systemctl is-enabled rs-fast-node`。
- 装进去: `sudo cp ~/.zmax/systemd/rs-fast-node.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now rs-fast-node`。
- 本机 arm 源直接指 `http://<orin>:8792/frame.jpg`(drop-in), 不必再经 SSH 蔒道 —— 少一跳, 蔒道断了也不会假装有图。

### D405 掉 USB 的判别: `uvcvideo ... UVC probe control : -32`
`dmesg` 反复刷 `Failed to set UVC probe control : -32 (exp. 48)` 且 6 个 `/dev/video*` 全部打不开 ⇒
**USB 链路掉了**(线/供电/口), 不是软件。单测 `cv2.VideoCapture` 能跑 30.4fps、USB reset 后能活几十秒再全掉,
这就是供电/线材问题的典型特征。结论要如实说: 需**现场重插 / 换 USB3 口 / 带供电 HUB**;
软件侧只能先把取流脚本改直连, **别把"改成直连了"说成"相机好了"**。

## 🔍 改 D405 输出分辨率（提清晰度的第一刀）：cv2 只能 640×480，必须走 SDK

要"更清晰"时先量源图尺寸 —— 相机输出分辨率是清晰度的天花板，训练参数补不回没采到的细节。
D405 彩色 profile 实测（pyrealsense 枚举）：`1280×720@30/15` · `848×480@90` · `640×480@90`。

- 🔴 **cv2/V4L2(UVC) 在 D405 上只能开到 640×480**：设 `CAP_PROP_FRAME_WIDTH=1280` 被**静默忽略**，
  服务照跑、`enc=direct`、日志无报错，取回来仍是 640×480 ⇒ "改了配置没生效"就是这条。判据只有一条：取一帧读尺寸。
- **720p 只能 pyrealsense2 开流，而 SDK 独占设备**：报
  `xioctl(VIDIOC_S_FMT) failed, errno=16 … Device or resource busy` = 有 cv2 消费者占着。
  先按节点找占用者 `for d in /dev/video0 ..; do sudo fuser $d; done`；**`systemctl stop` 返回了进程也可能还在跑**
  ⇒ 按端口/pid `kill -9` 残留再起。
- **占用者要三个一起清, 漏一个就永远是 busy**: `rs-fast-node.service`(system, :8792) ·
  `d405-color-pub.service`(system, 且被前者的 `Requires=` 绑着) · **`zmax-rs-relay.service`(systemd `--user`, :8794)**
  —— 最后这个用 `systemctl` 查不到, 必须 `systemctl --user list-units --type=service` 或按 `/dev/video*` 的
  `sudo fuser` 反查 pid。三者都退干净后 `ss -ltn | grep -E ':(8792|8794)'` 必须是空。
- **正解是「一个 SDK 服务同时监听两个端口」, 不是逐个改**: pyrealsense 只开一次流, 同一 handler 绑 :8792 + :8794
  ⇒ 两条下游(工位页 arm 格 / AR 页底图)零改动就都变高清; 换独立新端口则要改一堆 URL 与页面。
  落地成 systemd 单元(如 `zmax-rs-sdk-hd.service`, `Environment=RS_W/RS_H/RS_FPS/RS_DEPTH/RS_PORTS`)
  并把旧三个 `disable`, 否则开机又抢设备。
- 🔴 **各分辨率是不同 FOV，K 绝不可等比缩放**：实测 fx `1280×720=655.065` · `848×480=436.710` · `640×480=394.062`
  —— 640 的 394×2=788，比真值高 **20%**。换分辨率就用 SDK profile 的 `v.get_intrinsics()`，
  或让相机服务暴露 `/intrinsics`，下游只认它。
- **API 形态**：pyrealsense 2.58 上 `enable_stream(type,w,h,fmt,fps)` 五参与 `enable_stream(profile)` 都报
  `incompatible function arguments` ⇒ 用六参 `(type, index, w, h, format, fps)`（index 取 `profile.stream_index()`）。
- **USB2 带宽 ~40MB/s**：`1280×720 YUYV@30` = 55MB/s 开不动；`@15` = 27MB/s 可跑（实测稳定 12~14fps）。
  720p 彩色 + 848×480 深度**同开**实测报 `Frame didn't arrive within 4000` ⇒ 先只开彩色，要深度再降帧率。
- **systemd drop-in 按文件名字典序合并**：`zz-*.conf` 会盖掉 `hd.conf` 里同名 `Environment`（实测 `D405_FPS=15` 被盖成 30）
  ⇒ 要最后生效就命名 `zzz-*.conf`；改完 `daemon-reload` + `restart`，并回读 `/proc/<pid>/environ` 确认。
- **重启卡在 `deactivating`**（ROS 回退线程不退）⇒ `systemctl stop --no-block` → 按端口取 pid `kill -9` →
  `reset-failed` → `start`，`is-active` 等到 `active` 才算。
- 🔴 **模块级配置变量别与 handler 类同名**：`H = int(os.environ["RS_H"])` 之后再 `class H(BaseHTTPRequestHandler)`
  ⇒ 类定义把配置覆盖成 `<class '__main__.H'>`，报错形如 `找不到 stream.color 1280x<class '__main__.H'>@15`
  （看着像 profile 不存在，其实是被自己的类吃了）。高度变量用 `V_H` 之类。
- **判活只看 `/stats` 的 `n/fps/age_s/err`**，不要用 `/frame.jpg` 是否 200 判。
- 交付验收三证：源侧 `/stats`（尺寸 · fps · `err` 空）· 本机经 8791 `/snapshot/arm.jpg` **回读尺寸** · 采集会话首帧尺寸。
  换分辨率会连带改变所有消费方（页面格子 / AR 底图 / 检测输入）的像素坐标，**要在交付里一并交代**。

## 🔍 工位页「金手指判据图」那一格: 取景靠 /region 锚 + 根数闸, 放大只动纵向 (2026-11-17)

现场诉求串: 「高度放大 5 倍」→「宽度太窄了, 要保持原来图片的宽度」→「要根据你看到的金属手指, 调成矩形; 你现在是歪的」→「没看到金手指」。
这四条全在同一格(`8791 /aoi_gold.mjpg` → 页面 `#i_aoi_gold`), 收口口径如下:

- **取景锚只用源服务的 `/region` bbox/quad**, 不要"找最亮行/找周期性"。验收闸是**物理数量**: 列剖面自相关求 lag,
  `带宽/lag ≈ 目标根数`(现场 19)。实测同一帧: `/region` 条带 lag **71px** ⇒ 1455/71 ≈ 20 ✅;
  "自动找周期带"给出 lag **15px** ⇒ ≈97 周期 ❌ —— 那是噪声/亮边, 裁出来是一块平滑亮块, 一根手指都没有。
  ⇒ **平滑的竖直边缘同样能拿到 r≈0.97, 单靠自相关峰值没有判别力**, 必须叠加数量闸。
- **要更高就加渲染侧纵向 `stretch`**(`_gold_rectify(stretch=)`), **绝不给 `#i_aoi_gold` 加 `aspect-ratio`**:
  格子是 4:3 + `object-fit:contain`, 锁成 `900/1660` 只会把显示宽度压成窄条(现场原话"宽度太窄")。
  `stretch` 是**内容等比倍数**(stretch=1.0 = 严格等比), 所以"大 5 倍"就是 `stretch=5.0`, 不要拿实测像素反推凑数。
- **源帧太暗**(硬件锁 700us 时片排亮度只有 24/255)时, 显示侧做**软件自动色阶**: LAB 的 L 按 p2..p98 拉伸 + gamma 0.9,
  实测 24→**118~124**、列对比 17→**100**、结构 r 不变; 代价是噪声一起放大, 要先跟现场说清。
  这只治"人看的图", **不动硬件参数、不动检测口径**。
- 🔴 **判据图落错位置 / 画面里没有目标时的第一反应**: 出一个**整帧 + 200px 网格 + 上下 1/3 参考线 + 当前自动框**的调试页
  (`/gold_debug`, 与本流同进程出 PNG), 让操作员一句话指位(「y1000 附近」「绿框下面一格」)。
  比在本地反复量像素快一个数量级, 也避免把"错的框"当成交付。

详细口径/实测数字/代码位置: `references/aoi-judge-tile-pipeline.md`。

### 🏷 那一格旁边的「标注」按钮 = `/station/gold`(原始图标注→YOLO 数据集→训练)

契约/算法/验收全在 `references/gold-annot-page.md`。三条硬规则先记住:

- **硬件曝光在采集过程中写不进去**: 10082 那台 OPT 相机 grabbing 时 `SciCam_SetFloatValue("ExposureTime")` 必失败,
  而 `StopGrabbing → 写 → StartGrabbing` 会把相机卡死(只能停服务重开)。⇒ 要更亮只能**显示侧软件色阶**或**改常数+重启**;
  “临时切亮档抓一张”不可行(实测抓到全黑帧)。改档后的**复位目标必须读设备当前值**(`_CAM_LIVE`),
  不能读文件默认常数 —— 那个常数是 20000us/8dB, 拿它复位会冲掉现场的 700us。
- **`cam_live_stream.py` 的改动要 restart unit 才生效**(`station.html` 是 mtime 热读的, Python 不是)。
- **新增路由的响应体必须先 `.encode("utf-8")`**: 该 handler 的 `_send` 收 str 会写出 **0 字节**(HTTP 200 但页面全白)。
  症状与“窗口没有图像”一模一样 —— 先量 `size_download`, 再往前端找原因。

### 🔴 这一格没画面/没变化时, 先查"谁在占 8791": unit 与手起进程抢端口

实测 `zmax-cam-live-stream.service` 累计重启 **18242 次**(core-dump 循环), 而服务本身没坏 ——
8791 被一个**手起的进程**占着, unit 每次 bind 失败即退、`Restart=always` 再拉起, 周而复始。
判据: `systemctl is-active` + `NRestarts` 很大 + `ss -ltnp | grep 8791` 的 pid 与 `systemctl show -p MainPID` **不是同一个**。
处置: 停掉手起那个 pid, 让 unit 接管 —— 之后改的 `cam_live_stream.py` 才真的在跑(否则你会以为改了没生效)。

## 取证纪律（每次交付）
- **交付前必须证明"目标真的在画面里"**，不能只看帧差。实测教训：笔记本相机**完全没对准机械臂**，
  相邻帧差却让每一步都"看着像在动"（噪声）→ 老倪反馈"两个相机也没看到移动，动作和视频不匹配"。
  **正确判据 = 方向性光流对齐命令方向**：抬升/下降应给竖直主向、左/右给水平主向且符号相反，
  幅值需显著高于噪声底（静止画面 ≈0.00px；真有位移 3~5px）。
  实测手臂流 8 步全部方向+符号正确（dy=-3.04/ dx=+5.19/ dy=+2.96/ dx=-5.19 …）✅；
  笔记本流 8 步全 `(0.00,0.00)` ⇒ 没对准。直接跑
  skill `low-latency-camera-streaming` 的 `scripts/verify_motion_in_video.py`。
  **没对准就先说"这路没拍到目标"并把"把相机对准机械臂"作为用户侧动作提出来，不要当结果交付。**
- 交付前 `cv2.imread` 判真图（`std>5`；黑帧 std≈0）+ 抽帧（起/中/末）目检。
- **用户要摆件演示、而某项真值路还没通时: 先把沟通和录到的部分做好, 再明说哪一项记不到、为什么**
  （例如"图像在录、槽位 3D 真值还没通"），**绝不让他按"会被精确记录"的前提去摆样件、白摆一趟**;
  也不要把"进程活着"说成"记下来了"。需要 3D 而深度/真值缺位时走退路并说明退路是什么
  （用已知物理尺寸的基准物从图像定 mm/像素标尺）—— 退路也要讲清是退路。
- 一切实时数值带**拍照时刻 + 帧龄**（老倪硬要求）。
- 帧率/IP/体积都写实测值，不写"应该"。

## 支持文件
- `references/station-depth-source.md` — D405 深度源口径：Orin 8794 `/depth.png`、`zmax_depth_pull.py` 原子落盘、假新鲜 meta 陷阱、验收命令
- `references/ecs-cam-relay-and-intel-tunnel.md` — 本机不在产线网时的三条取流路：Orin 反代(臂) · 550C:8812 隧道(中央相机) ·
  ECS 中转 push/pull 契约(含 `/cam/latest.jpg` 会回几周前归档的坑 · push→回读 md5 验证 · 测试帧必须清掉)
- `references/remote-usb-cam-as-station-tile.md` — 把**另一台机器**的 USB 相机接成工位页一格（源端 `/snap.jpg` +
  `X-Frame-Age-S`/503-stale 契约 · ssh -L 隧道 · `--local2-url/--local2-label/--local2-fps` ·
  “别追 fps，先算页面刷新周期” · 双取帧灰度相关验收 · cv2 对 YUYV-only UVC 设 MJPG 会 0×0）
- `references/arm-stream-restore.md` — arm 路帧龄上万时的恢复口径
- `references/camera-device-renumber-recovery.md` — 相机没帧先查设备重枚举（by-id 建立时间）+ 必须带原始参数重启
- `references/aoi-judge-tile-pipeline.md` — 工位页金手指判据图那一格: 条带选择(`/region` 锚 + 根数闸)、
  纵向放大与软件自动色阶、整帧网格调试页、unit 与手起进程抢 8791 的判别
- `references/public-exposure-gate.md` — 公网暴露闸门的白名单/拒绝表、真值表用例、隧道选型与实测吞吐、`/live.json` 清单形状
- 仓库内实现：`tools/tunnel_proxy.py`（只读闸门 + 拼图流 + 清单）· `tools/verify_tunnel_gate.py`（真值表）·
  `tools/wall_3cam.py`（离线拼图出图）· `tools/probe_ecs_upload.py`（探对方上传口语义）

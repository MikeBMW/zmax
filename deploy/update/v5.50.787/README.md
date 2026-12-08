Z-MAX 升级说明 v5.50.787 (tag v5.50.787)
============================================================
提交      : 4c74fcc6d8c7330bc7b91567a3b67182a75cfd26 (2026-12-08 08:26)
说明      : 8888 服务站: /update/ + /agent/catalog.json 上线本机; 升级页含本轮增量/服务目录/space 14 项; 新增 zmax_read_all.py 与 550C 发布脚本
生成      : 2026-12-08 08:26:08 @ ubuntu
规模      : 4006 py / 6250 文档 / 2630 技能 / 0.0 GB 数据 / 28 服务

本轮增量:
  - space 服务改名: tools/space_server.py (旧名 space_tray_server.py 保留 18 行转发壳, 550C 旧 unit 不断)
  - space 三视图清单: 列名改「几何结构」+ 新增「建立时间」(stat -c %w 取文件创建时间), 14 项全部去掉人名, 描述改为形状/来源陈述
  - 新增 /update/ 与 /agent/catalog.json 路由: 本机 8888 与 550C nginx 同一套升级页与机器可读服务目录
  - Windows 侧自验脚本 deploy/windows/intact_verify_windows.ps1 + README (uv py3.10 + torch 2.6.0+cu124, 官方 preflight)
  - 文档补: INTACT 安装链路三处源码位置核对 (scripts/install.sh 无 fleet_env.sh / verify_install.py)

全量目录(机器读):
  GET /agent/catalog.json   服务 30 个 + space 页 14 个 + 包地址 + 校验值
  GET /space/list.json      space 14 项几何页
  GET /update/manifest.json 本页清单(含 notes/services/space/endpoints)

随包: skills.zip (技能+记忆) / data_core.zip (关键小数据) / SHA256SUMS
  - skills.zip       10.4 MB  2613 个  sha256=a4237192d0c4271e
  - data_core.zip     0.3 MB     4 个  sha256=637fee70fbd38940

Windows 步骤:
  1) 断开 550C 以外的写入; 备份 D:\zmax → D:\zmax_bak_<日期>
  2) cd D:\zmax && git fetch --tags && git checkout v5.50.787 && git pull --ff-only
  3) 解压 update\skills.zip → 覆盖 技能库; update\data_core.zip → 覆盖 data_core 对应路径
  4) python tools/canvas_selfheal.py  (新版必跑: 画布节点/接线自检)
  5) 启动控制台: D:\ZMAX启动控制台.bat, 逐页确认 服务灯/相机/AOI/位姿 全绿

命令:
  cd D:\zmax && git fetch --tags && git checkout v5.50.787 && git pull --ff-only
  Expand-Archive -Force .\update\skills.zip .\docs\skills\_stage
  Expand-Archive -Force .\update\data_core.zip .
  python tools\canvas_selfheal.py

校验: sha256sum -c SHA256SUMS
回滚: git checkout v5.50.786

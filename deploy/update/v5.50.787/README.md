Z-MAX 升级说明 v5.50.787 (tag v5.50.787)
============================================================
提交      : fea97b73c05e8611f6bf78af465e7e7333229439 (2026-12-10 11:19)
说明      : feat(space): YOLO 三页 — 输入张量 /space/tensor/YOLO + 主干中间层 BACKBONE + 主干结构(1数字1方块, 按层懒加载省资源); 新增 YOLO 调试入口与 VSCode launch 配置
生成      : 2026-12-10 11:24:47 @ ubuntu
规模      : 5803 py / 6484 文档 / 2643 技能 / 83.3 GB 数据 / 28 服务

本轮增量:
  - space 服务改名: tools/space_server.py (旧名 space_tray_server.py 保留 18 行转发壳, 550C 旧 unit 不断)
  - space 三视图清单: 列名改「几何结构」+ 新增「建立时间」(stat -c %w 取文件创建时间), 14 项全部去掉人名, 描述改为形状/来源陈述
  - 新增 /update/ 与 /agent/catalog.json 路由: 本机 8888 与 550C nginx 同一套升级页与机器可读服务目录
  - Windows 侧自验脚本 deploy/windows/intact_verify_windows.ps1 + README (uv py3.10 + torch 2.6.0+cu124, 官方 preflight)
  - 文档补: INTACT 安装链路三处源码位置核对 (scripts/install.sh 无 fleet_env.sh / verify_install.py)

全量目录(机器读):
  GET /agent/catalog.json   服务 30 个 + space 页 18 个 + 包地址 + 校验值
  GET /space/list.json      space 14 项几何页
  GET /update/manifest.json 本页清单(含 notes/services/space/endpoints)

随包: skills.zip (技能+记忆) / data_core.zip (关键小数据) / SHA256SUMS
  - skills.zip       12.1 MB  2983 个  sha256=7e02ceeaf1cba5a9
  - data_core.zip     0.3 MB    11 个  sha256=90a32d8cbd4d8116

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

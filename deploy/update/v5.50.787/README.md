Z-MAX 升级说明 v5.50.787 (tag v5.50.787)
============================================================
提交      : 6052127a85f18364c10908ae46f68e44810a9348 (2026-12-07 02:06)
说明      : sync: Hermes 技能+记忆同步 (2026-12-07) — zmax-console 全家 + 关键技能 + 记忆备份
生成      : 2026-12-07 08:39:18 @ ubuntu
规模      : 75194 py / 25262 文档 / 2643 技能 / 1804961 数据 / 28 服务

随包: skills.zip (技能+记忆) / data_core.zip (关键小数据) / SHA256SUMS
  - skills.zip       12.1 MB  2983 个  sha256=8eea3a67cb91702d
  - data_core.zip     0.3 MB    11 个  sha256=6b12d838676c903f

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

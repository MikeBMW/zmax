Z-MAX 升级说明 v5.50.787 (tag v5.50.787)
============================================================
提交      : d3a38136a4818b0d11b283011cf0e434df228661 (2026-12-07 08:40)
说明      : feat(space+deploy): COC 料笼 10x4 三视图 · space 清单页 14 项 · 升级包生成器 make_update_bundle (v5.50.787 / 550C:8888/update)
生成      : 2026-12-07 08:41:33 @ ubuntu
规模      : 5781 py / 6468 文档 / 2643 技能 / 127.9 GB 数据 / 28 服务

随包: skills.zip (技能+记忆) / data_core.zip (关键小数据) / SHA256SUMS
  - skills.zip       12.1 MB  2983 个  sha256=b5ef04bf5528fd53
  - data_core.zip     0.3 MB    11 个  sha256=6c973ca4f817bd61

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

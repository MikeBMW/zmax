Z-MAX 升级说明 v5.50.787 (tag v5.50.787)
============================================================
提交      : cd1394574aa66df61da3aab7fa4536c6accbeab1 (2026-12-07 08:41)
说明      : chore(update): 升级页统计口径 (数据改 GB) 重新生成 v5.50.787
生成      : 2026-12-07 08:42:09 @ ubuntu
规模      : 5781 py / 6468 文档 / 2643 技能 / 127.9 GB 数据 / 28 服务

随包: skills.zip (技能+记忆) / data_core.zip (关键小数据) / SHA256SUMS
  - skills.zip       12.1 MB  2983 个  sha256=f8fab398f9ecd24d
  - data_core.zip     0.3 MB    11 个  sha256=07264f0fa7425efd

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

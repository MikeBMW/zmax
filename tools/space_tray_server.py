#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兼容壳 —— 旧名 space_tray_server.py 已改名为 space_server.py (2026-12-08 老倪)。

存在的唯一理由: 550C 上的 systemd 单元 zmax-space-8817 与旧脚本仍写老路径,
链路未同步前不能让服务起不来。**新代码/新文档一律用 tools/space_server.py**,
待 550C 单元更新后可删除本文件。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from space_server import main  # noqa: E402

if __name__ == "__main__":
    print("[deprecated] tools/space_tray_server.py 已改名 tools/space_server.py", file=sys.stderr)
    main()

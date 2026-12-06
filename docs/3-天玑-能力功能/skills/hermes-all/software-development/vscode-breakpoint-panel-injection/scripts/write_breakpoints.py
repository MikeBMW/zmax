#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把断点写进 VSCode 的 BREAKPOINTS 面板（必须在 VSCode 关闭时运行）。

用法:
  # 1) 关掉 VSCode 先！
  #    pkill -TERM -f "/usr/share/code/code"
  python scripts/write_breakpoints.py \
      --file /abs/path/a.py:73 --file /abs/path/b.py:298 --file /abs/path/c.py:120:disabled

  # 函数断点（面板直接显示函数名）
  python scripts/write_breakpoints.py \
      --func intact_model_inference:enabled --func node_01_数据源:disabled

机制：写入 ~/.config/Code/User/workspaceStorage/*/state.vscdb 的 ItemTable；
      key = debug.breakpoint / debug.functionbreakpoint，值是新版扁平 JSON。
      VSCode 运行中写必被内存覆盖，所以脚本先检查进程，存活就拒绝执行。
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid

BASE = os.path.expanduser("~/.config/Code/User/workspaceStorage")


def vscode_alive():
    r = subprocess.run(["pgrep", "-f", "/usr/share/code/code"],
                       capture_output=True, text=True)
    return bool(r.stdout.strip())


def file_bp(path, line, enabled):
    return {"id": str(uuid.uuid4()), "enabled": bool(enabled),
            "uri": {"$mid": 1, "fsPath": path, "external": "file://" + path,
                    "path": path, "scheme": "file"},
            "lineNumber": int(line)}


def func_bp(name, enabled):
    return {"id": str(uuid.uuid4()), "name": name, "enabled": bool(enabled),
            "condition": "", "hitCondition": "", "logMessage": ""}


def parse(spec):
    parts = spec.rsplit(":", 2)
    if len(parts) == 3:
        target, num, state = parts
        return target, int(num), state.lower() in ("enabled", "on", "1", "true")
    if len(parts) == 2:
        target, state = parts
        if state.lower() in ("enabled", "disabled", "on", "off"):
            return target, None, state.lower() in ("enabled", "on")
        return parts[0], int(parts[1]), True
    return spec, None, True


def main():
    files, funcs = [], []
    argv = sys.argv[1:]
    for i, a in enumerate(argv):
        if a == "--file":
            p, ln, en = parse(argv[i + 1]); files.append(file_bp(p, ln, en))
        elif a == "--func":
            n, _, en = parse(argv[i + 1]); funcs.append(func_bp(n, en if _ else True))

    if vscode_alive():
        print("❌ VSCode 还在跑：先 pkill -TERM -f '/usr/share/code/code' 等进程归零，否则写入会被覆盖。")
        return 2

    n_dir = 0
    for d in os.listdir(BASE):
        db = os.path.join(BASE, d, "state.vscdb")
        if not os.path.exists(db):
            continue
        shutil.copy2(db, db + ".bak_bp_" + time.strftime("%H%M%S"))
        c = sqlite3.connect(db)
        if files:
            c.execute("insert or replace into ItemTable(key,value) values(?,?)",
                      ("debug.breakpoint", json.dumps(files, ensure_ascii=False)))
        if funcs:
            c.execute("insert or replace into ItemTable(key,value) values(?,?)",
                      ("debug.functionbreakpoint", json.dumps(funcs, ensure_ascii=False)))
        c.commit()
        c.close()
        n_dir += 1

    print("写入 %d 个工作区：文件断点 %d 条，函数断点 %d 条（启用 %d）"
          % (n_dir, len(files), len(funcs),
             sum(x["enabled"] for x in files + funcs)))
    print("现在启动 VSCode 并回读校验条数。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

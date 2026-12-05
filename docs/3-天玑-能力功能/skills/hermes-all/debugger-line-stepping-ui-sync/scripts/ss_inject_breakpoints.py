#!/usr/bin/env python3
"""临时插桩: 给注冊表里的每个真实实现函数体第一行插 debugpy.breakpoint()。

为什么要有它: pydevd 把 `_out = info["fn"](ctx)` 这种 dict 动态调用当 step over ——
停在调用行按 F11 也是落到下一行, 进不去实现体。要让 VSCode 黄行真的停在每个实现里,
只能让实现体自己发断点。插桩+撤销逐字节可逆(只删带 marker 的行)。

用法:
  python3 ss_inject_breakpoints.py add    --root /path/repo --python /path/venv/bin/python \
          --module lerobot.engineering.runtime --registry NODE_LOGIC
  python3 ss_inject_breakpoints.py revert --root /path/repo

要点:
  · 坐标从 `fn.__code__` (co_filename/co_firstlineno/co_name) 取, 不靠函数名搜 —— `run`/`node_*`
    在多个文件重名, 按名匹配会撞出上百个函数并可能写坏文件。
  · 每个文件改完立刻 py_compile, 任一失败全量回滚。
  · 验收: marker 残留 0 + 编译过 + 被插桩文件 git diff 为空。
"""
import argparse
import ast
import json
import os
import subprocess
import sys

MARK = "# ZMAX-INJECT"
SPEC = "/tmp/ss_inject_spec.json"


def build_targets(py, root, module, registry):
    code = (
        "import json,sys\n"
        "sys.path.insert(0, %r)\n"
        "import %s as M\n"
        "reg = getattr(M, %r)\n"
        "out = []\n"
        "for k, v in reg.items():\n"
        "    f = v.get('fn') if isinstance(v, dict) else v\n"
        "    c = getattr(f, '__code__', None)\n"
        "    if c is None:\n"
        "        continue\n"
        "    out.append({'key': k, 'name': c.co_name, 'file': c.co_filename, 'line': c.co_firstlineno})\n"
        "print(json.dumps(out))\n"
    ) % (os.path.join(root, "src"), module, registry)
    r = subprocess.run([py, "-c", code], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": os.path.join(root, "src")})
    for ln in (r.stdout or "").splitlines()[::-1]:
        if ln.startswith("["):
            return json.loads(ln)
    raise SystemExit("取不到注冊表: " + (r.stderr or "")[-400:])


def body_point(path, name, def_line):
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == name and node.lineno == def_line:
            b = node.body[0]
            if isinstance(b, ast.Expr) and isinstance(getattr(b, "value", None), ast.Constant) \
                    and isinstance(b.value.value, str) and len(node.body) > 1:
                b = node.body[1]
            return b.lineno, " " * b.col_offset
    return None, None


def revert(root):
    spec = json.load(open(SPEC)) if os.path.exists(SPEC) else []
    files = {t["file"] for t in spec}
    n = 0
    for p in files:
        if not os.path.exists(p):
            continue
        lines = open(p, encoding="utf-8").read().splitlines()
        keep = [ln for ln in lines if MARK not in ln]
        if len(keep) != len(lines):
            open(p, "w", encoding="utf-8").write("\n".join(keep) + "\n")
            n += len(lines) - len(keep)
    print("移除 %d 行插桩 (%d 个文件)" % (n, len(files)))
    print("验收: grep -rl '%s' %s | wc -l 应为 0; git diff <被插桩文件> 应为空" % (MARK, root))
    return 0


def add(py, root, module, registry):
    targets = build_targets(py, root, module, registry)
    json.dump(targets, open(SPEC, "w"), ensure_ascii=False)
    by_file = {}
    for t in targets:
        by_file.setdefault(t["file"], []).append(t)
    files = funcs = 0
    for path, items in by_file.items():
        if not os.path.exists(path):
            continue
        lines = open(path, encoding="utf-8").read().splitlines()
        ins = []
        for it in items:
            lineno, indent = body_point(path, it["name"], it["line"])
            if lineno is None or indent is None:
                print("  ! 定位失败:", it["key"], it["name"], it["file"], it["line"])
                continue
            if MARK in lines[lineno - 1]:
                continue
            ins.append((lineno, indent))
        for lineno, indent in sorted(ins, key=lambda x: -x[0]):
            lines.insert(lineno - 1, indent + "import debugpy as _zbrk; _zbrk.breakpoint()  " + MARK)
        open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        r = subprocess.run([py, "-m", "py_compile", path], capture_output=True, text=True)
        if r.returncode != 0:
            print("编译失败→全量回滚:", path, (r.stderr or "").splitlines()[-1:])
            revert(root)
            return 1
        files += 1
        funcs += len(ins)
    print("插桩完成: %d 个文件, %d 个函数" % (files, funcs))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["add", "revert"])
    ap.add_argument("--root", default=os.getcwd())
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--module", default="lerobot.engineering.runtime")
    ap.add_argument("--registry", default="NODE_LOGIC")
    a = ap.parse_args()
    return add(a.python, a.root, a.module, a.registry) if a.action == "add" else revert(a.root)


if __name__ == "__main__":
    sys.exit(main())

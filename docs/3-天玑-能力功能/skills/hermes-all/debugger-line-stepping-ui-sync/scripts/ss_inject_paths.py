#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给"真跑模型的那些文件"插断点 (marker ZMAX-INJECT2) —— 让 IDE 单步能停进 policies/ 里。

为什么需要它:
  ss_inject_breakpoints.py 按 NODE_LOGIC 注册的 fn 反查文件, 插点全落在 middleware/nodes/impl/*.py;
  真跑模型的函数体在 src/lerobot/policies/** 与 tools/*_bridge.py, 那里面一行都没有 →
  跑完整轮 trace 里 policies/ = 0 行, 用户会直接问"一个模型都没看到"。

用法:
  REPO=/path/to/repo python3 ss_inject_paths.py add|revert|status
  TARGETS 改成你的 文件 → [函数名] 表; 函数不存在就 skip 并打印, 不报错。

约定:
  · 插在函数体第一条语句前, 带两行: `import debugpy  # ZMAX-INJECT2` + `debugpy.breakpoint()  # ZMAX-INJECT2`
    (函数内局部 import, 不动文件头, revert 时按 marker 整行删, 逐字节可逆)
  · 从后往前插, 行号不漂; 每个文件插完先 compile(new) 再 py_compile, 不过就跳过该文件不动盘
"""
import ast
import os
import py_compile
import sys

REPO = os.environ.get("REPO") or os.getcwd()
MARK = "ZMAX-INJECT2"

# 文件 → 要停进去的函数名 (含嵌套函数名, ast.walk 能匹配到)
TARGETS = {
    "src/lerobot/policies/intact/modeling_intact.py":
        ["select_action", "predict_action_chunk", "predict_intent", "forward"],
    "src/lerobot/policies/intact/service.py": ["ensure_ready", "run_once", "step", "act"],
    "src/lerobot/policies/intact/runtime/model_adapter.py": ["start", "get_action"],
    "src/lerobot/policies/yolo_3d/yolo_state_aligner.py":
        ["detect_3d", "detect_3d_meta", "estimate_3d", "align"],
    "src/lerobot/policies/smolvla_lew/vlm_encoder.py": ["_load", "encode", "encode_stage"],
    "src/lerobot/engineering/nodes/smolvla_lew_l3.py": ["_load_policy", "infer"],
    "tools/intact_sw_optical_bridge.py": ["install_model_drive", "_infer", "model_rollout"],
    "src/lerobot/policies/left_right/state_space/plan_guide.py": ["run"],
    "src/lerobot/policies/left_right/state_space/motion_plan.py": ["run"],
}


def _fns(tree, names):
    return [n for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names and n.body]


def add():
    nf = nn = 0
    for rel, names in TARGETS.items():
        path = os.path.join(REPO, rel)
        if not os.path.exists(path):
            print("skip (missing):", rel)
            continue
        src = open(path, encoding="utf-8").read()
        if MARK in src:
            print("already:", rel)
            continue
        fns = _fns(ast.parse(src), set(names))
        if not fns:
            print("skip (no fn):", rel, names)
            continue
        lines = src.splitlines(keepends=True)
        for fn in sorted(fns, key=lambda f: f.body[0].lineno, reverse=True):
            i = fn.body[0].lineno - 1
            ind = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
            lines.insert(i, "%simport debugpy  # %s\n%sdebugpy.breakpoint()  # %s\n" % (ind, MARK, ind, MARK))
        new = "".join(lines)
        try:
            compile(new, path, "exec")
        except SyntaxError as e:                                        # noqa: BLE001
            print("SYNTAX FAIL (untouched):", rel, e)
            continue
        open(path, "w", encoding="utf-8").write(new)
        try:
            py_compile.compile(path, doraise=True)
        except Exception as e:                                          # noqa: BLE001
            print("compile warn:", rel, e)
        nf += 1
        nn += len(fns)
        print("注入 %d 个函数: %s" % (len(fns), rel))
    print("插桩完成: %d 个文件, %d 个函数" % (nf, nn))


def revert():
    nf = nn = 0
    for rel in TARGETS:
        path = os.path.join(REPO, rel)
        if not os.path.exists(path):
            continue
        src = open(path, encoding="utf-8").read()
        if MARK not in src:
            continue
        open(path, "w", encoding="utf-8").write(
            "".join(ln for ln in src.splitlines(keepends=True) if MARK not in ln))
        nf += 1
        nn += src.count(MARK)
        try:
            py_compile.compile(path, doraise=True)
        except Exception as e:                                          # noqa: BLE001
            print("compile warn:", rel, e)
    print("还原: %d 个文件, %d 行标记" % (nf, nn))


def status():
    for rel in TARGETS:
        path = os.path.join(REPO, rel)
        if not os.path.exists(path):
            print("missing  ", rel)
            continue
        n = open(path, encoding="utf-8").read().count("debugpy.breakpoint()  # " + MARK)
        print("%3d 点  %s" % (n, rel))


if __name__ == "__main__":
    {"add": add, "revert": revert, "status": status}[sys.argv[1] if len(sys.argv) > 1 else "status"]()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""串行单步全流程驱动器 (SBS: step-by-step serial full flow)

口径 (老倪 2026-11-28):
  · 全系统**串行**工作 —— 每步只跑画布上的**一个**节点, 严格拓扑序, 单线程, 不并发
  · **1 秒一步** —— 每步把 VSCode 光标推到该节点真实现 (算法层) 的第一行, 终端打 入→出→耗时
  · **白天模式 = 推理**: 全量画布节点串行跑一圈; 落真实观测量到 day log
  · **夜间模式 = 训练**: 拿白天真实落盘的观测量训练 (岭回归), 与**持续性基线**同口径比,
                            过闸(留出集 RMSE ≤ 基线×0.97)才允许上线, 否则如实报"拒绝"
  · 循环: 白天 10 圈 或 10 分钟 → 夜间 10 圈 或 10 分钟 → 白天 ... 直到 --blocks

安全红线 (本脚本硬编码, 不从外部继承):
  ZMAX_SINGLE_THREAD=1        单线程 (功能逻辑一条线程)
  ZMAX_DISPATCH_INPROC=0      不派发技能 ⇒ 不动真机臂
  ZMAX_LLM_OFF=1              不调外部大模型 (VLM/LLM 节点短路, 避免 60~120s 卡拍)
  ZMAX_DEBUG_BREAK 不设        不停断点 (停在断点上会冻住整条链)

产物 (都在 zmax_data/sbs/):
  run_<stamp>.log     终端同款全程日志 (给 VSCode 打开看)
  day_<stamp>.jsonl   每步一条: 节点/算法 file:line/ms/status/真实数值输出
  night_<stamp>_<k>.json  第 k 次夜间训练报告 (基线/模型/闸门/是否上线)
  summary_<stamp>.json    整体汇总 (每模式圈数、步数、慢节点、训练闸门)

用法:
  python tools/sbs_fullflow_runner.py --blocks 2 --minutes 10 --cycles 10 --step-s 1.0
  python tools/sbs_fullflow_runner.py --blocks 1 --minutes 2 --no-vscode   # 冒烟
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
OUT_DIR = os.path.join(ROOT, "zmax_data", "sbs")

# ── 安全红线: 必须在导入推理栈之前钉死 ─────────────────────────────────────
os.environ["ZMAX_SINGLE_THREAD"] = "1"
os.environ["ZMAX_DISPATCH_INPROC"] = "0"
os.environ["ZMAX_LLM_OFF"] = "1"
os.environ.setdefault("ZMAX_FSM", "1")
os.environ.setdefault("ZMAX_ORCH", "1")
os.environ["ZMAX_SS_CHAIN"] = "0"
os.environ.pop("ZMAX_DEBUG_BREAK", None)
# 外网节点的超时压到亚秒级 (本机是单线程串行: 一个 urlopen 卡住就吃掉整圈)
os.environ.setdefault("ZMAX_WEBAGENT_TIMEOUT_S", "0.4")
os.environ.setdefault("ZMAX_HIL_TIMEOUT_S", "0.4")
os.environ.setdefault("ZMAX_VLM_TIMEOUT", "3")
os.environ.setdefault("SS_VLM_TIMEOUT", "3")

# 旁路节点 (外网 I/O): 默认跳过 —— 它们是"上云 poll/手机指示", 不属于 L5→L4→L3→L2 交付链;
# 在单线程串行档里会卡在 connect, 把整圈吃掉。要跑全就 --no-skip。
DEFAULT_SKIP = ("n_web_agent", "n_hil")

for _p in (SRC, ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

CODE_EXE = os.path.join(os.environ.get("LOCALAPPDATA", ""),
                        "Programs", "Microsoft VS Code", "Code.exe")

ALGO_DIRS = ("policies", "manifold", "state_space", "engineering", "verification")

_LAST_PUSH = {"key": ""}
LAST_ALGO = {}          # nid → (file, 上次真执行到的第一行) —— 下一次跑这个节点前先把光标预置过去


# ── 基础工具 ───────────────────────────────────────────────────────────────
class Log:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.fh = open(path, "a", encoding="utf-8", buffering=1)

    def __call__(self, msg=""):
        line = str(msg)
        print(line, flush=True)
        try:
            self.fh.write(line + "\n")
        except Exception:                                              # noqa: BLE001
            pass

    def close(self):
        try:
            self.fh.close()
        except Exception:                                              # noqa: BLE001
            pass


def push_vscode(path, line, log=None, enabled=True):
    """把 VSCode 的光标推到 file:line (同一个窗口, 不新开)。"""
    if not enabled or not path or not os.path.isfile(path):
        return False
    key = "%s:%d" % (path, line)
    if key == _LAST_PUSH["key"]:
        return False
    _LAST_PUSH["key"] = key
    if not os.path.isfile(CODE_EXE):
        return False
    try:
        subprocess.Popen([CODE_EXE, "-g", "%s:%d:%d" % (path, int(line), 1), "--reuse-window"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as e:                                             # noqa: BLE001
        if log:
            log("   (VSCode 跳转失败: %s)" % e)
        return False


_TMPL = re.compile(r"[\\/]middleware[\\/]nodes[\\/]n_[A-Za-z0-9_]+\.py$")


_PLUMB = ("registry.py", "node.py", "project.py", "modload.py", "shared_runtime.py",
          "bus.py", "middleware.py", "dispatch_inproc.py", "load_project")


def pick_algo_frame(frames):
    """从本步真实调用到的帧里挑"算法实现"那一帧。

    排除: 契约壳 n_<id>.py · 模块导入帧 · 总线/装载 (middleware/bus, spec.py, node.py …)。
    顺序: ① policies/manifold/state_space/engineering/calibration/verification 里最深那帧
          ② 退一步: middleware/nodes/impl/ 下非壳、非 shared_runtime 的实现
          ③ 都没有 ⇒ None (如实说"这一步没进算法层")
    """
    root = os.path.join(ROOT, "src").lower().replace("/", "\\")

    def _ok(f):
        p = f[0].lower().replace("/", "\\")
        if not p.startswith(root) or _TMPL.search(f[0]):
            return False
        if f[2] in ("<module>", "_local", "_glob"):
            return False
        return os.path.basename(p) not in _PLUMB

    cand = [f for f in frames if _ok(f)]
    if not cand:
        return None
    for d in ALGO_DIRS:
        hit = [f for f in cand if ("\\%s\\" % d) in f[0].lower().replace("/", "\\")]
        if hit:
            return hit[-1]
    impl = [f for f in cand
            if "\\middleware\\nodes\\impl\\" in f[0].lower().replace("/", "\\")
            and os.path.basename(f[0]).lower() != "shared_runtime.py"]
    if impl:
        return impl[-1]
    return None


def run_node_traced(nd, line_cap=6000):
    """真跑一个节点 (它自己的 step()), 同时用 settrace 记录**真执行过的行** (line 事件)。

    返回 (trace, frames, lines, ms):
      frames = 进入过的函数帧 (file, firstlineno, func)
      lines  = 真被执行过的源码行 [(file, lineno, func)] —— 这不是回放, 是 CPython 行事件,
               只在代码**真跑**时才会产生; 把它打出来就是"代码确实再执行了一遍"的硬证据。
    """
    frames = []
    lines = []
    root_lc = os.path.join(ROOT, "src").lower()

    def _local(frame, event, arg):
        if event == "line" and len(lines) < line_cap:
            fn = frame.f_code.co_filename
            if fn.lower().startswith(root_lc):
                lines.append((fn, frame.f_lineno, frame.f_code.co_name))
        return _local

    def _glob(frame, event, arg):
        if event == "call":
            fn = frame.f_code.co_filename
            if fn.endswith(".py") and "site-packages" not in fn:
                frames.append((fn, frame.f_code.co_firstlineno, frame.f_code.co_name))
            if fn.lower().startswith(root_lc):
                return _local
        return None

    sys.settrace(_glob)
    t0 = time.perf_counter()
    try:
        tr = nd.step()
    except Exception as e:                                             # noqa: BLE001
        tr = {"status": "step 异常 %s: %s" % (type(e).__name__, e)}
    finally:
        sys.settrace(None)
    ms = (time.perf_counter() - t0) * 1000.0
    if isinstance(tr, dict):
        tr["ms"] = round(ms, 2)
    return tr, frames, lines, ms


def flatten_nums(obj, prefix="", out=None, depth=0):
    """把节点输出里的**真实数值**扁平成 {key: float} (只收标量, 不编造)。"""
    if out is None:
        out = {}
    if depth > 3:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            flatten_nums(v, ("%s.%s" % (prefix, k)) if prefix else str(k), out, depth + 1)
    elif isinstance(obj, (list, tuple)) and len(obj) <= 16:
        for i, v in enumerate(obj):
            flatten_nums(v, "%s[%d]" % (prefix, i), out, depth + 1)
    elif isinstance(obj, bool):
        out[prefix] = float(obj)
    elif isinstance(obj, (int, float)):
        try:
            f = float(obj)
        except Exception:                                              # noqa: BLE001
            return out
        if f == f and abs(f) != float("inf"):
            out[prefix] = round(f, 6)
    return out


# ── 白天: 推理 (串行单步) ──────────────────────────────────────────────────
def day_block(prj, log, stamp, k, args, slow, skip, stats, day_fh):
    """白天模式 = 全量节点串行单步推理。返回本块统计。"""
    order = list(prj.order)
    n = len(order)
    t_start = time.time()
    cycles = 0
    steps = 0
    log("")
    log("═" * 78)
    log("☀️  白天模式 · 推理  (第 %d 段)  节点 %d 个 · 1 秒一步 · 单线程串行" % (k, n))
    log("═" * 78)

    while cycles < args.cycles and (time.time() - t_start) < args.minutes * 60:
        cycles += 1
        log("")
        log("── 第 %d 圈 ──  %s" % (cycles, time.strftime("%H:%M:%S")))
        for i, nid in enumerate(order, 1):
            nd = prj.nodes.get(nid)
            if nd is None:
                continue
            name = getattr(nd.spec, "name", nid)
            if nid in skip:
                log("  [%02d/%d] %-11s %s   ⏭ 旁路节点(外网IO) · 本段跳过" % (i, n, nid, str(name)[:22]))
                continue
            if nid in slow:
                log("  [%02d/%d] %-11s %s   ⏭ 慢节点(实测>%.0fs) 本圈跳过" % (i, n, nid, str(name)[:22], args.slow_s))
                continue

            t_step = time.time()
            # ▶ 先报"这一步要执行谁", 再真跑 —— 屏幕上就是先亮灯后执行
            log("  ▶ %s 执行 [%02d/%d] %-11s %s" % (time.strftime("%H:%M:%S"), i, n, nid, str(name)[:22]))
            _c = LAST_ALGO.get(nid)
            if _c:
                push_vscode(_c[0], _c[1], log, args.vscode)      # 执行**前**就把光标放到上次真跑到的那行
            tr, frames, lines, ms = run_node_traced(nd)
            steps += 1
            algo = pick_algo_frame(frames)
            algo_s = ""
            algo_lines = []
            if algo:
                algo_s = "%s:%d %s()" % (os.path.basename(algo[0]), algo[1], algo[2])
                push_vscode(algo[0], algo[1], log, args.vscode)
                # 这个算法**函数体**里真被执行过的行 (同名函数 + 同文件)
                algo_lines = [ln for (fn, ln, fnc) in lines
                              if fn == algo[0] and fnc == algo[2]]
                LAST_ALGO[nid] = (algo[0], algo_lines[0] if algo_lines else algo[1])
            chain = [f for f in frames if f[0].lower().startswith(os.path.join(ROOT, "src").lower())]

            st = str(tr.get("status", "")) if isinstance(tr, dict) else ""
            bad = ("异常" in st) or ("失败" in st) or (not isinstance(tr, dict))
            if ms > args.slow_s * 1000.0:
                slow.add(nid)
                st += "  ⚠慢(%.1fs)→后续圈跳过" % (ms / 1000.0)

            ins = tr.get("in") or {}
            outs = tr.get("out") or {}
            scal = flatten_nums(outs)
            log("  ← %-11s %6.0fms %s  真执行 %d 行" % (nid, ms, "✗" if bad else "✓", len(lines)))
            if algo_s:
                log("        ↳ 算法 %s" % algo_s)
                if algo_lines:
                    step_show = "→".join("L%d" % x for x in algo_lines[:10])
                    log("        ↳ 行轨迹 %s%s (共 %d 行真跑)"
                        % (step_show, "→…" if len(algo_lines) > 10 else "",
                           len(algo_lines)))
                log("        ↳ 调用链 %s" % " → ".join(
                    "%s()" % f[2] for f in chain[-3:] if f[2] not in ("<module>", "_local", "_glob")))
            else:
                log("        ↳ 算法 本步没进算法层 (只走数据面/直通) —— 如实报, 不拿壳文件冒充")
            log("        ↳ 入 %d 口 %s | 出 %d 口 %s | 数值 %d 个" %
                (len(ins), list(ins)[:4], len(outs), list(outs)[:4], len(scal)))
            if scal:
                kv = sorted(scal.items(), key=lambda x: -abs(x[1]))[:6]
                log("        ↳ 关键量 %s" % "  ".join("%s=%.4g" % (kk, vv) for kk, vv in kv))
            if bad:
                log("        ↳ 状态 %s" % st[:110])

            day_fh.write(json.dumps({
                "ts": time.time(), "mode": "day", "block": k, "cycle": cycles,
                "i": i, "node": nid, "name": str(name), "ms": round(ms, 2),
                "status": st[:160], "bad": bool(bad), "n_lines": len(lines),
                "algo": algo_s, "n_in": len(ins), "n_out": len(outs),
                "scalars": {("%s|%s" % (nid, kk)): vv for kk, vv in scal.items()},
            }, ensure_ascii=False) + "\n")
            day_fh.flush()

            dt = args.step_s - (time.time() - t_step)
            if dt > 0:
                time.sleep(dt)
        log("── 第 %d 圈完  %s  已用 %.1fs ──" % (cycles, time.strftime("%H:%M:%S"), time.time() - t_start))

    stat = {"mode": "day", "block": k, "cycles": cycles, "steps": steps,
            "wall_s": round(time.time() - t_start, 1), "slow": sorted(slow)}
    stats.setdefault("day", []).append(stat)
    log("")
    log("☀️  白天模式结束: %d 圈 / %d 步 / %.1fs / 慢节点 %d 个 %s"
        % (cycles, steps, stat["wall_s"], len(slow), sorted(slow)[:5]))
    return stat


# ── 夜间: 训练 (真训练 + 持续性基线 + 留出闸门) ─────────────────────────────
def _ridge(X, y, lam):
    import numpy as np
    n, d = X.shape
    A = X.T @ X + lam * np.eye(d)
    b = X.T @ y
    return np.linalg.solve(A, b)


def night_block(log, stamp, k, args, stats, day_path):
    """夜间模式 = 用白天真实落盘的观测量训练。返回报告。"""
    import numpy as np
    t0 = time.time()
    log("")
    log("═" * 78)
    log("🌙 夜间模式 · 训练  (第 %d 段)" % k)
    log("═" * 78)

    try:
        import src.phase as ph
    except Exception as e:                                             # noqa: BLE001
        ph = None
        log("   (相位机不可用: %s)" % e)
    if ph:
        log("   相位 → night  (%s)" % ph.start_night("sbs 夜间训练")["phase"])

    # ── 读入**所有**白天日志 (本段 + 历史段), 夜间用的是全部真值, 不只看最后一段 ──
    import glob as _glob
    files = sorted(_glob.glob(os.path.join(OUT_DIR, "day_*.jsonl")))
    recs = []
    for fp in files:
        try:
            with open(fp, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            r = json.loads(line)
                        except Exception:                              # noqa: BLE001
                            continue
                        if r.get("mode") == "day":
                            r["_src"] = os.path.basename(fp)
                            recs.append(r)
        except Exception as e:                                         # noqa: BLE001
            log("   (跳过 %s: %s)" % (os.path.basename(fp), e))
    day_recs = recs
    log("   读入白天真值 %d 条 (节点级) · 来自 %d 份日志" % (len(day_recs), len(files)))

    # ── ① 按圈聚合: 每圈一个观测向量 (只用节点真实输出的标量) ──
    PHYS = ("H", "K", "U", "mag", "progress", "risk", "V", "eta", "theta_mm", "p")
    per_cycle = {}
    for r in day_recs:
        c = r.get("cycle")
        if c is None:
            continue
        g = (r.get("_src"), c)                    # 跨文件不合并同号圈 (每段都从第1圈开始)
        d = per_cycle.setdefault(g, {"ts": r.get("ts") or 0.0, "scal": {}, "ms": []})
        d["scal"].update(r.get("scalars") or {})
        d["ms"].append(r.get("ms") or 0.0)
    cycles = sorted(per_cycle, key=lambda g: per_cycle[g]["ts"])
    # 只取**最近连续、键集一致**的那一段圈: 老日志(不同字段命名/不同节点集)混进来会造出 NaN 特征,
    # 拿它训等于拿两套口径对齐 —— 宁可样本少也不混源。
    if cycles:
        inter = set(per_cycle[cycles[-1]]["scal"])
        start = len(cycles) - 1
        for i in range(len(cycles) - 2, -1, -1):
            nxt = inter & set(per_cycle[cycles[i]]["scal"])
            if not nxt:
                break
            inter, start = nxt, i
        if start > 0:
            log("   丢弃 %d 圈更早的日志 (键集与最近这几圈不一致)" % start)
        cycles = cycles[start:]
    keys = sorted({kk for c in cycles for kk in per_cycle[c]["scal"]})
    phys_keys = [kk for kk in keys if kk.split(".")[-1].split("[")[0] in PHYS]
    log("   每圈可复核标量: 全部 %d 个 · 物理量 %d 个 %s"
        % (len(keys), len(phys_keys), phys_keys[:6]))

    report = {"mode": "night", "block": k, "ts": time.time(),
              "n_day_records": len(day_recs), "n_cycles": len(cycles),
              "phys_keys": phys_keys, "gate": "留出集 RMSE ≤ 持续性基线 × %.2f" % (1 - 0.03),
              "passed": False, "why": "", "target": None, "baseline_rmse": None,
              "model_rmse": None, "improve_pct": None, "n_train": 0, "n_test": 0}

    # ── ② 选靶子: 只在**圈间真在变的**物理量里挑 (方差=0 的常量不许当靶子, 基线 RMSE=0 会假性地"赢不了") ──
    cov = {}
    for c in cycles:
        for kk in per_cycle[c]["scal"]:
            cov[kk] = cov.get(kk, 0) + 1
    need = max(2, int(0.8 * len(cycles)))
    covered = [kk for kk, v in cov.items() if v >= need]
    phys_cov = [kk for kk in covered if kk.split(".")[-1].split("[")[0] in PHYS]
    best_key, best_var = None, 0.0
    for kk in phys_cov:
        v = np.array([per_cycle[c]["scal"][kk] for c in cycles if kk in per_cycle[c]["scal"]], float)
        if v.size < 3 or not np.all(np.isfinite(v)):
            continue
        var = float(np.var(v))
        if var > best_var:
            best_key, best_var = kk, var
    if best_key is None or len(cycles) < 6:
        report["why"] = ("白天没落下**有变化**的物理量 (或圈数<6): 覆盖≥80%%的物理键 %d 个 / 圈 %d "
                         "⇒ 夜间无真数据可训, 不造数" % (len(phys_cov), len(cycles)))
        log("   ✗ %s" % report["why"])
        _write_night(report, stamp, k, log, ph)
        stats.setdefault("night", []).append(report)
        return report

    log("   靶子(覆盖≥80%%且圈间真在变的物理量里方差最大): %s  var=%.6g  (不预先指定)"
        % (best_key, best_var))

    # ── ③ 样本池化: 每个"覆盖≥80% 且圈间真在变"的标量都贡献一条时间序列,
    #      样本 = (x_t → x_{t+2}), 各键按自身尺度归一后共享同一个模型。
    #      这样样本数 = 键数 × (圈数-2), 才是"多序列少圈数"下唯一诚实能做的训练;
    #      模型学的是"持续性(x_t)该怎么修正", 基线永远 = 持续性。
    H = 2
    keys = sorted([kk for kk in covered
                   if kk != best_key and cov[kk] >= need
                   and kk.split(".")[-1].split("[")[0] in PHYS],
                  key=lambda kk: -float(np.var([per_cycle[c]["scal"][kk] for c in cycles if kk in per_cycle[c]["scal"]])))
    keys = [kk for kk in keys
            if float(np.var([per_cycle[c]["scal"][kk] for c in cycles if kk in per_cycle[c]["scal"]])) > 0][:40]
    if len(keys) < 2:
        keys = [best_key]
    rows = []
    for c in cycles:
        sc = per_cycle[c]["scal"]
        if all(kk in sc for kk in keys):
            rows.append(c)
    if len(rows) < max(4, H + 2):
        report["why"] = ("时间轴只有 %d 圈 ⇒ 跨 %d 圈样本不足, 不训 (不插补、不混源)" % (len(rows), H))
        log("   ✗ %s" % report["why"])
        _write_night(report, stamp, k, log, ph)
        stats.setdefault("night", []).append(report)
        return report

    X, y, yp, t_idx, k_idx = [], [], [], [], []
    for j, kk in enumerate(keys):
        vals = [float(per_cycle[c]["scal"][kk]) for c in rows]
        scale = float(np.mean([abs(v) for v in vals])) or 1.0
        for t in range(len(rows) - H):
            X.append([vals[t] / scale, float(t) / max(1.0, len(rows)), 1.0])
            y.append(vals[t + H] / scale)
            yp.append(vals[t] / scale)                    # 持续性基线: 复制当前值
            t_idx.append(t)
            k_idx.append(j)
    X = np.array(X, float)
    y = np.array(y, float)
    yp = np.array(yp, float)
    t_idx = np.array(t_idx)
    split_t = max(2, int(len(rows) * 0.7))
    tr_m = t_idx < split_t
    te_m = ~tr_m
    if te_m.sum() < 5:
        report["why"] = "留出样本只有 %d 条 ⇒ 不做闸门判定" % int(te_m.sum())
        log("   ✗ %s" % report["why"])
        _write_night(report, stamp, k, log, ph)
        stats.setdefault("night", []).append(report)
        return report

    mu, sd = X[tr_m].mean(0), X[tr_m].std(0)
    sd[sd == 0] = 1.0
    Xs = (X - mu) / sd
    report.update({"n_train": int(tr_m.sum()), "n_test": int(te_m.sum()), "target": best_key,
                   "pooled_keys": keys, "horizon_cycles": H, "split_cycle": int(split_t)})

    log("   样本池化: 键 %d 个 × 圈 %d (跨 %d 圈预测) ⇒ 样本 %d (训练 %d / 留出 %d)"
        % (len(keys), len(rows), H, len(X), tr_m.sum(), te_m.sum()))

    # ── ④ 训练 N 轮 (岭回归闭式解; 扩窗: 每轮多用一批训练样本; 与持续性基线同口径比) ──
    tr_rows = np.where(tr_m)[0]
    n_tr = len(tr_rows)
    log("   训练轮数 %d · 每轮 %.1fs · 留出固定为第 %d 圈之后的 %d 条 (永不参与训练)"
        % (args.night_rounds, args.step_s, split_t, int(te_m.sum())))
    base = yp[te_m]
    truth = y[te_m]
    rmse_b = float(np.sqrt(np.mean((base - truth) ** 2)))
    rounds = []
    w = None
    for r in range(1, max(1, args.night_rounds) + 1):
        t_r = time.time()
        cut = max(3, 3 + (n_tr - 3) * r // max(1, args.night_rounds))
        idx = tr_rows[:cut]
        try:
            import inspect as _insp
            push_vscode(os.path.abspath(__file__), _insp.getsourcelines(_ridge)[1] + 1, log, args.vscode)
        except Exception:                                              # noqa: BLE001
            pass
        w = _ridge(Xs[idx], (y - yp)[idx], lam=1.0)      # 学的是**残差**(Δ), 不是绝对值 ⇒ 学不到就退回持续性
        pred = yp[te_m] + Xs[te_m] @ w
        rmse = float(np.sqrt(np.mean((pred - truth) ** 2)))
        imp = (rmse_b - rmse) / rmse_b * 100.0 if rmse_b > 0 else 0.0
        rounds.append({"round": r, "n_train": int(cut), "rmse": round(rmse, 6),
                       "baseline_rmse": round(rmse_b, 6), "improve_pct": round(imp, 2),
                       "w_norm": round(float(np.linalg.norm(w)), 6)})
        log("   [训练 %2d/%d] 训练样本 %3d · 模型 RMSE %.6g · 基线 %.6g · 改善 %+.1f%% %s"
            % (r, args.night_rounds, cut, rmse, rmse_b, imp, "✅" if imp >= 3 else ""))
        dt = args.step_s - (time.time() - t_r)
        if dt > 0:
            time.sleep(dt)

    rmse = rounds[-1]["rmse"]
    improve = rounds[-1]["improve_pct"]
    num_ok = (rmse_b > 0) and (rmse <= rmse_b * 0.97) and report["n_test"] >= 5
    samples_ok = len(X) >= 200          # 架构硬闸: 有效样本 ≥200 才准上线
    passed = bool(num_ok and samples_ok)
    report.update({"baseline_rmse": round(rmse_b, 6), "model_rmse": round(rmse, 6),
                   "improve_pct": round(improve, 2), "passed": passed,
                   "num_gate_ok": bool(num_ok), "samples_gate_ok": bool(samples_ok),
                   "n_samples": int(len(X)),
                   "weights_norm": rounds[-1]["w_norm"], "rounds": rounds})
    if passed:
        report["why"] = "过闸: 留出集较持续性基线改善 %.1f%% (≥3%%) 且样本 %d ≥200 ⇒ 允许写候选" % (improve, len(X))
    elif num_ok and not samples_ok:
        report["why"] = ("数值闸过(改善 %+.1f%%) 但样本 %d < 200 ⇒ 按架构 |样本≥200| 硬闸**不上线**"
                         " (白天还要多跑圈才有资格)" % (improve, len(X)))
    else:
        report["why"] = ("闸门拒绝: 改善 %+.1f%% (要求 ≥3%%) / 基线 RMSE %.6g / 模型 RMSE %.6g / 留出 %d 条 / 样本 %d"
                         % (improve, rmse_b, rmse, report["n_test"], len(X)))

    log("   持续性基线 RMSE %.6g · 岭回归 RMSE %.6g · 改善 %+.1f%%" % (rmse_b, rmse, improve))
    log("   %s %s" % ("✅" if passed else "⛔", report["why"]))

    # ── ⑤ 真的落盘: 候选(不过闸只留报告, 不写候选) ──
    if passed:
        # 🔴 候选必须落在**相位机那一份** DN_DIR 下 (src/phase.py 算出来的是 D:\zmax_data\daynight),
        #    否则报告说"允许写候选"、promote() 却在自己的目录里找不到它 (实测踩过: 两个 daynight 根)。
        try:
            import src.phase as _phd
            dn_dir = _phd.DN_DIR
        except Exception:                                              # noqa: BLE001
            dn_dir = os.path.join(ROOT, "zmax_data", "daynight")
        cand = os.path.join(dn_dir, "candidates")
        os.makedirs(cand, exist_ok=True)
        p = os.path.join(cand, "sbs_ridge_%s_%d.json" % (stamp, k))
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ver": "sbs-%s-%d" % (stamp, k), "ts": time.time(), "target": best_key,
                       "pooled_keys": keys, "mu": mu.tolist(), "sd": sd.tolist(),
                       "w": w.tolist(), "horizon_cycles": H,
                       "holdout_rmse": rmse, "baseline_rmse": rmse_b,
                       "writer": "tools/sbs_fullflow_runner.py"}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)
        log("   候选已原子写入 %s" % p)
    _write_night(report, stamp, k, log, ph)
    report["wall_s"] = round(time.time() - t0, 1)
    stats.setdefault("night", []).append(report)
    return report


def _write_night(report, stamp, k, log, ph):
    os.makedirs(OUT_DIR, exist_ok=True)
    p = os.path.join(OUT_DIR, "night_%s_%d.json" % (stamp, k))
    with open(p, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    log("   训练报告 → %s" % p)
    if ph and report.get("passed") is not None:
        try:
            ph.end_night(bool(report.get("passed")), "v0", report.get("why", ""))
        except Exception:                                              # noqa: BLE001
            pass


# ── 主流程 ────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blocks", type=int, default=2, help="昼夜段数 (1 段 = 白天1次+夜间1次)")
    ap.add_argument("--cycles", type=int, default=10, help="每个模式最多跑几圈")
    ap.add_argument("--minutes", type=float, default=10.0, help="每个模式最多跑几分钟")
    ap.add_argument("--step-s", type=float, default=1.0, help="每步停顿秒数 (1 秒一步)")
    ap.add_argument("--slow-s", type=float, default=3.0, help="单节点超过该秒数 ⇒ 记为慢节点, 后续圈跳过")
    ap.add_argument("--night-rounds", type=int, default=10, help="夜间训练轮数 (每轮多看一批圈)")
    ap.add_argument("--no-vscode", action="store_true", help="不推 VSCode 光标")
    ap.add_argument("--no-skip", action="store_true", help="不跳过旁路(外网IO)节点 —— 有卡死风险")
    args = ap.parse_args()
    args.vscode = not args.no_vscode

    stamp = time.strftime("%Y%m%d_%H%M%S")
    os.makedirs(OUT_DIR, exist_ok=True)
    log = Log(os.path.join(OUT_DIR, "run_%s.log" % stamp))
    day_path = os.path.join(OUT_DIR, "day_%s.jsonl" % stamp)

    log("═" * 78)
    log("串行单步全流程 · 白天推理 / 夜间训练 ·  %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    log("安全红线: 单线程=%s · 技能派发=%s · LLM=%s · 断点=%s"
        % (os.environ["ZMAX_SINGLE_THREAD"],
           "关(不动真机)" if os.environ["ZMAX_DISPATCH_INPROC"] == "0" else "开",
           "关(短路)" if os.environ["ZMAX_LLM_OFF"] == "1" else "开", "未设"))
    log("参数: blocks=%d cycles=%d minutes=%.1f step=%.1fs slow=%.0fs vscode=%s"
        % (args.blocks, args.cycles, args.minutes, args.step_s, args.slow_s, args.vscode))
    log("═" * 78)

    t_load = time.time()
    from lerobot.middleware import load_project
    prj = load_project()
    log("画布装载: %d 节点 · 拓扑序 %d · %.2fs · 画布=%s"
        % (len(prj.nodes), len(prj.order), time.time() - t_load,
           os.path.basename(getattr(prj, "meta", {}).get("canvas", "") or "state_space_obs.json")))

    if args.vscode:
        push_vscode(os.path.abspath(__file__), 1, log, True)
        log("VSCode: 已把光标推到本驱动器源码 (每步会跟着算法文件走: %s)" % CODE_EXE)

    stats = {"stamp": stamp, "args": vars(args), "day": [], "night": []}
    slow = set()
    skip = set() if args.no_skip else set(DEFAULT_SKIP)
    if skip:
        log("旁路节点跳过: %s (--no-skip 可放开; 它们在单线程档会卡在 connect)" % sorted(skip))
    if not os.path.isfile(day_path):
        open(day_path, "w", encoding="utf-8").close()
    day_fh = open(day_path, "a", encoding="utf-8", buffering=1)

    t_all = time.time()
    try:
        for k in range(1, args.blocks + 1):
            day_block(prj, log, stamp, k, args, slow, skip, stats, day_fh)
            night_block(log, stamp, k, args, stats, day_path)
    except KeyboardInterrupt:
        log("")
        log("⏹ 收到中断 (Ctrl+C) — 已跑完的部分都落盘了")
    finally:
        day_fh.close()
        stats["wall_s"] = round(time.time() - t_all, 1)
        sp = os.path.join(OUT_DIR, "summary_%s.json" % stamp)
        with open(sp, "w", encoding="utf-8") as f:
            json.dump(stats, f, ensure_ascii=False, indent=1)
        log("")
        log("═" * 78)
        log("汇总 → %s" % sp)
        for d in stats["day"]:
            log("  白%d: %d 圈 / %d 步 / %.1fs / 慢节点 %s"
                % (d["block"], d["cycles"], d["steps"], d["wall_s"], d["slow"] or "无"))
        for n in stats["night"]:
            log("  夜%d: %s · 基线 %s → 模型 %s (%s)"
                % (n["block"], "过闸✅" if n.get("passed") else "拒绝⛔",
                   n.get("baseline_rmse"), n.get("model_rmse"), n.get("why", "")[:60]))
        log("总耗时 %.1fs" % stats["wall_s"])
        try:
            prj.close()
        except Exception:                                              # noqa: BLE001
            pass
        log.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

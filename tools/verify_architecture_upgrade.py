#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_architecture_upgrade.py — 分层架构升级 (L2/L3/L4/11D/规划/总调度) 落地自检。

跑法: ./gui-venv311/bin/python tools/verify_architecture_upgrade.py
产物: reports/architecture_upgrade_verify_<ts>.json (证据)  + 终端 ✅/❌ 逐项
退出码 0 = 全过; 非 0 = 有断言失败。

自检项 (全部真调用, 不造数):
  A 数据结构 + 低频规划器 6 航点 (与 11D HTTP 服务 /plan how.waypoints 同口径)
  B 11D 流形引擎: 自然梯度/比例律/力柔顺/力闸/rate_cap/收敛判定
  C 与在役 8888 HTTP 服务 (/correct 双律) 逐步数值对照 (同 current/target/force)
  D L2 真模型: 现役 yolo_peg_live.pt 对真实相机帧推理 → 3D 位姿 mm
  E L3 真服务: smolvla unix socket /status + /infer → Intent
  F L4 INTACT: 服务可用性 + (尝试) 真推理出一条 u_ff
  G Orchestrator 仲裁矩阵: 正常/中置信降速/低置信暂停/力否决/未知 L4/无意图保持
  H main_loop 集成: hz/max_steps/安全监控
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "src") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "src"))

from lerobot.architecture import (ActionCmd, Intent, LowLevelPlanner, ManifoldEngine11D,  # noqa: E402
                                  ManifoldState, Orchestrator, PerceptionResult, Pose)
from lerobot.architecture.loop import main_loop  # noqa: E402

fails = []
checks = {}


def check(name, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + name + ((" — " + detail) if detail else ""))
    checks[name] = {"ok": bool(cond), "detail": detail}
    if not cond:
        fails.append(name)


def section(t):
    print("\n== " + t + " ==")


# ───────────────────────── A 数据结构 + 规划器 ─────────────────────────
section("A 数据结构 + 低频规划器")
pl = LowLevelPlanner(up_mm=50.0)
start, goal = Pose(10, 20, 100), Pose(60, 20, 80)
wps = pl.plan(start, goal)
check("A1 规划器 6 航点", len(wps) == 6, str([(w.x, w.y, w.z) for w in wps]))
check("A2 航点顺序 = 上升/取/抬/过/放/撤",
      np.allclose([[w.x, w.y, w.z] for w in wps],
                  [[10, 20, 150], [10, 20, 100], [10, 20, 150], [60, 20, 130], [60, 20, 80], [60, 20, 130]]))
check("A3 Pose/Intent/ManifoldState 可序列化",
      isinstance(Pose(1, 2, 3).to_dict(), dict) and isinstance(Intent().to_dict(), dict)
      and isinstance(ManifoldState().to_dict(), dict))

# ───────────────────────── B 11D 流形引擎 ─────────────────────────
section("B 11D 流形引擎 (ManifoldEngine11D)")
eng = ManifoldEngine11D()
cur = ManifoldState(0, 0, 0)
tgt = ManifoldState(100, 0, 0, sigma_t=0.3, sigma_n=6.0)
c = eng.correct(cur, tgt)
check("B1 自然梯度 XY 满步后 rate_cap 截断", abs(c.dx - 2.0) < 1e-9 and abs(c.dy) < 1e-12,
      "dx=%.4f dy=%.4f dz=%.4f" % (c.dx, c.dy, c.dz))
tgtz = ManifoldState(0, 0, 10, sigma_t=0.3, sigma_n=6.0)
cz = eng.correct(cur, tgtz)
check("B2 自然梯度 Z 轴按 (σt/σn)²=0.0025 衰减", abs(cz.dz - 10 * (0.3 / 6.0) ** 2) < 1e-6,
      "dz=%.5f (期望 %.5f)" % (cz.dz, 10 * (0.3 / 6.0) ** 2))
cp = eng.correct(cur, ManifoldState(1, 0, 0), law="proportional")
check("B3 proportional: δ=α·e (α=0.5)", abs(cp.dx - 0.5) < 1e-9, "dx=%.4f" % cp.dx)
cf = eng.correct(cur, cur, force_xyz=(10, 0, 0), law="proportional")
check("B4 力柔顺: XY 退让 −admittance·F", abs(cf.dx + 0.5) < 1e-9 and abs(cf.dz) < 1e-12,
      "dx=%.4f" % cf.dx)
cg = eng.correct(cur, tgt, force_xyz=(0, 0, 30))
check("B5 力闸 18N: |F|=30 → force_over_gate 且不注入",
      "force_over_gate" in cg.warning and cg.is_injected is False, cg.warning)
cc = eng.correct(ManifoldState(0, 0, 0), ManifoldState(0.1, 0, 0))
check("B6 收敛判定 ‖e‖<0.5 → converged", "converged" in cc.warning, cc.warning)
bad = False
try:
    eng.correct(cur, tgt, law="bogus")
except ValueError:
    bad = True
check("B7 非法 law 拒绝", bad)
check("B8 每拍 ‖δ‖ ≤ rate_cap", all(np.linalg.norm(eng.correct(cur, ManifoldState(x, 0, 0)).delta()) <= 2.0 + 1e-9
                                    for x in (0.5, 5, 50, 500)))

# ───────────────────────── C 与 8888 HTTP 服务数值对照 ─────────────────────────
section("C 与在役 8888 /space/manifold/correct 数值对照")
api = "http://127.0.0.1:8888/space/manifold/api/v1/manifold/"


def post(path, body):
    r = urllib.request.Request(api + path, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())


parity = {}
try:
    cfg = post("constraints", {"sigma_radial": 0.3, "sigma_axial": 6.0})
    plan = post("plan", {"config_id": cfg["config_id"],
                         "start_pose": {"x": 0, "y": 0, "z": 150},
                         "goal_pose": {"x": 40, "y": 0, "z": 70}})
    cor = plan["corridor_id"]
    check("C0 HTTP 服务 /constraints /plan 可用", bool(cor), "corridor=%s status=%s" % (cor, plan.get("status")))
    for law in ("natural_gradient", "proportional"):
        r = post("correct", {"corridor_id": cor, "reset_cursor": True,
                             "current_pose": {"x": 0, "y": 0, "z": 150},
                             "force_torque": [0.1, -0.2, 1.8, 0, 0, 0], "law": law})
        srv = np.array([r["delta_x"], r["delta_y"], r["delta_z"]])
        tgt_p = r["target"]
        c2 = eng.correct(ManifoldState(0, 0, 150), ManifoldState(tgt_p[0], tgt_p[1], tgt_p[2],
                                                                 sigma_t=0.3, sigma_n=6.0),
                         force_xyz=(0.1, -0.2, 1.8), law=law)
        mine = np.array(c2.delta())
        diff = float(np.max(np.abs(srv - mine)))
        parity[law] = {"service": srv.tolist(), "engine": mine.tolist(), "max_abs_diff": diff,
                       "target": tgt_p}
        check("C1 %s 与服务一致 (≤2e-3)" % law, diff <= 2e-3,
              "service=%s engine=%s diff=%.5f" % (np.round(srv, 4).tolist(), np.round(mine, 4).tolist(), diff))
except Exception as e:  # noqa: BLE001
    check("C0 HTTP 服务可用", False, "%s: %s" % (type(e).__name__, e))

# ───────────────────────── D L2 真模型 ─────────────────────────
section("D L2 真模型 (YoloPerception + 现役权重)")
l2 = None
frame_rgb = None
frame_meta = {}
l2_stats = {}
try:
    import cv2  # noqa: PLC0415
    from lerobot.architecture.perception import L2Perception
    l2 = L2Perception()
    # 真帧: 优先 8791 相机快照, 次选 8802 AR 渲染帧
    for url in ("http://127.0.0.1:8791/snapshot/local.jpg",
                "http://127.0.0.1:8802/frame.png"):
        try:
            raw = urllib.request.urlopen(url, timeout=4).read()
            a = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if a is not None and a.size:
                rgb = cv2.cvtColor(a, cv2.COLOR_BGR2RGB)
                pers = l2.infer(rgb)
                if frame_rgb is None or len(pers) > len(l2_stats.get("pers", [])):
                    frame_rgb = rgb
                    frame_meta = {"url": url, "shape": list(rgb.shape)}
                    l2_stats = {"url": url, "shape": list(rgb.shape), "pers": pers}
        except Exception as e:  # noqa: BLE001
            l2_stats.setdefault("errs", []).append("%s: %s" % (url, e))
    pers = l2_stats.get("pers", [])
    l2_stats["weights"] = os.path.basename(l2.weights)
    l2_stats["n"] = len(pers)
    l2_stats["top"] = [{"cls": p.cls, "conf": round(p.confidence, 3),
                        "pose_mm": [round(p.pose.x, 2), round(p.pose.y, 2), round(p.pose.z, 2)]}
                       for p in pers[:5]]
    check("D1 现役权重加载", os.path.basename(l2.weights) == "yolo_peg_live.pt", l2.weights)
    check("D2 真帧推理返回 PerceptionResult 列表", isinstance(pers, list), "帧=%s 检测=%d %s %s" % (
        l2_stats.get("url"), len(pers), [p.cls for p in pers[:3]], l2_stats.get("top")))
except Exception as e:  # noqa: BLE001
    check("D1 L2 初始化", False, "%s: %s" % (type(e).__name__, e))

# ───────────────────────── E L3 真服务 ─────────────────────────
section("E L3 真服务 (smolvla unix socket)")
l3 = None
e_stats = {}
try:
    from lerobot.architecture.smolvla import L3SmolVLA
    l3 = L3SmolVLA()
    st = l3.status()
    avail, why = l3.available()
    e_stats["status"] = {k: st.get(k) for k in ("ok", "service", "loaded", "device", "params_m", "reason")}
    check("E1 /status 可达且权重已加载", bool(avail), "loaded=%s device=%s params_m=%s" % (
        st.get("loaded"), st.get("device"), st.get("params_m")))
    if frame_rgb is not None:
        it = l3.infer_intent(frame_rgb, "pick the optical module", pers, current_pose=Pose(0, 0, 150))
        e_stats["intent"] = it.to_dict()
        check("E2 /infer 真调用返回 action", bool(it.extra.get("raw_action")),
              "action=%s conf=%.2f note=%s" % (it.extra.get("raw_action"), it.confidence, it.note))
    else:
        check("E2 /infer 真调用", False, "无真帧可喂")
except Exception as e:  # noqa: BLE001
    check("E1 L3 初始化", False, "%s: %s" % (type(e).__name__, e))

# ───────────────────────── F L4 INTACT ─────────────────────────
section("F L4 INTACT (意图服务)")
f_stats = {}
try:
    from lerobot.architecture.intact import L4Intact
    l4 = L4Intact()
    avail, why = l4.available()
    f_stats["available"] = {"ok": avail, "why": why}
    check("F1 INTACT 意图服务可导入", bool(avail), why or "ok")
    ok_r, why_r = l4.ready()
    f_stats["ready"] = {"ok": ok_r, "why": why_r}
    check("F2 INTACT ensure_ready (真权重/worker)", bool(ok_r), why_r[:160])
    if ok_r and frame_rgb is not None:
        acts = l4.propose_actions({"obs_frame": frame_rgb, "decode": False}, horizon=5)
        f_stats["propose"] = {"ok": acts is not None,
                              "shape": None if acts is None else list(acts.shape),
                              "a0": None if acts is None else [round(float(v), 4) for v in acts[0]],
                              "note": l4.last_note}
        check("F3 propose_actions 真出 u_ff", acts is not None, l4.last_note[:160])
    else:
        check("F3 propose_actions", False, "未就绪或无帧: %s" % (why_r[:120],))
except Exception as e:  # noqa: BLE001
    check("F1 L4 初始化", False, "%s: %s" % (type(e).__name__, e))


# ───────────────────────── G Orchestrator 仲裁矩阵 ─────────────────────────
section("G Orchestrator 仲裁矩阵")
class FakeL3:
    def __init__(self, intent):
        self.intent = intent
        self.calls = 0
    def infer_intent(self, rgb, language, perceptions, current_pose=None):
        self.calls += 1
        return self.intent

class FakeL4:
    def __init__(self, acts):
        self.acts = acts
        self.last_note = "fake L4"
        self.calls = 0
    def propose_actions(self, info, horizon=5):
        self.calls += 1
        return self.acts

CP = Pose(0, 0, 0)

# G1 正常 (conf 0.95, target +X 10mm) → normal + 6 航点
o = Orchestrator(vla=FakeL3(Intent(action_type="pick", target_pose=Pose(10, 0, 0), confidence=0.95)))
cmd = o.step(None, None, "pick", CP, (0, 0, 0))
check("G1 正常: mode=normal · 规划生效 · 命令过流形", o.mode == "normal" and o._plan is not None
      and len(o._plan) == 6 and np.linalg.norm(cmd.delta()) <= 2.0 + 1e-9
      and cmd.source == "manifold", "mode=%s plan=%s cmd=%s" % (o.mode, None if o._plan is None else len(o._plan), cmd.to_dict()))

# G2 中置信 0.5 → 降速 (rate_cap = 2*0.5/0.8 = 1.25)
o = Orchestrator(vla=FakeL3(Intent(action_type="pick", target_pose=Pose(10, 0, 0), confidence=0.5)))
cmd = o.step(None, None, "pick", CP, (0, 0, 0))
check("G2 中置信: mode=degrade · low_conf_slow · ‖δ‖≤1.25", o.mode == "degrade" and "low_conf_slow" in cmd.warning
      and np.linalg.norm(cmd.delta()) <= 1.25 + 1e-6, "warn=%s |d|=%.3f" % (cmd.warning, np.linalg.norm(cmd.delta())))

# G3 低置信 0.2 → 暂停
o = Orchestrator(vla=FakeL3(Intent(action_type="pick", target_pose=Pose(10, 0, 0), confidence=0.2)))
cmd = o.step(None, None, "pick", CP, (0, 0, 0))
check("G3 低置信: mode=degrade · low_conf_pause · δ=0", o.mode == "degrade" and "low_conf_pause" in cmd.warning
      and np.linalg.norm(cmd.delta()) < 1e-9, "warn=%s" % cmd.warning)

# G4 力否决 (25N > 18N)
o = Orchestrator(vla=FakeL3(Intent(action_type="pick", target_pose=Pose(10, 0, 0), confidence=0.95)))
cmd = o.step(None, None, "pick", CP, (0, 0, 25))
check("G4 力否决: mode=force_safe · force_over_gate · 不注入", o.mode == "force_safe"
      and "force_over_gate" in cmd.warning and cmd.is_injected is False, "warn=%s" % cmd.warning)

# G5 未知 (L3 无意图) → 走 L4
fl4 = FakeL4(np.tile(np.array([4.0, 0.0, 0.0]), (5, 1)))
o = Orchestrator(vla=FakeL3(Intent(action_type="unknown", confidence=0.0)), intact=fl4)
cmd = o.step(None, None, "???", CP, (0, 0, 0))
check("G5 未知: mode=unknown · L4 被调用 · 流形限幅", o.mode == "unknown" and fl4.calls == 1
      and "L4 proposal" in cmd.note and np.linalg.norm(cmd.delta()) <= 2.0 + 1e-9,
      "note=%s |d|=%.3f" % (cmd.note, np.linalg.norm(cmd.delta())))

# G6 无 L3/L4 → 安全保持
o = Orchestrator()
cmd = o.step(None, None, "", CP, (0, 0, 0))
check("G6 无意图无 L4: mode=unknown · no_intent_hold · δ=0", o.mode == "unknown"
      and "no_intent_hold" in cmd.warning and np.linalg.norm(cmd.delta()) < 1e-9, cmd.warning)

# G7 力回落解除 force_safe (力 < 0.5*gate)
fl4b = FakeL4(np.tile(np.array([4.0, 0.0, 0.0]), (5, 1)))
o = Orchestrator(vla=FakeL3(Intent(action_type="unknown", confidence=0.0)), intact=fl4b)
o.step(None, None, "", CP, (0, 0, 25))
check("G7a 先进入 force_safe", o.mode == "force_safe")
cmd = o.step(None, None, "", CP, (0, 0, 2))
check("G7b 力回落 → 解除 force_safe 且恢复仲裁", o.mode != "force_safe", "mode=%s" % o.mode)

# G8 规划航点推进 (给到航点1时前进到航点2)
o = Orchestrator(vla=FakeL3(Intent(action_type="pick", target_pose=Pose(10, 0, 0), confidence=0.95)))
o.step(None, None, "pick", Pose(0, 0, 0), (0, 0, 0))          # wp0 = (0,0,50)
i0 = o._wp_i
o.step(None, None, "pick", Pose(0, 0, 50), (0, 0, 0))         # 到达 wp0 → 应前进
check("G8 到达航点后推进 (wp0→wp1)", i0 == 0 and o._wp_i == 1, "wp %d → %d" % (i0, o._wp_i))

# ───────────────────────── H main_loop 集成 ─────────────────────────
section("H main_loop 集成")
o = Orchestrator(vla=FakeL3(Intent(action_type="pick", target_pose=Pose(10, 0, 0), confidence=0.95)))
sent = []
forces = iter([(0, 0, 0), (0, 0, 25), (0, 0, 0), (0, 0, 0), (0, 0, 0)])
res = main_loop(o, get_rgb=lambda: None, get_depth=lambda: None,
                get_pose=lambda: Pose(0, 0, 0), get_force=lambda: next(forces),
                language="pick", send_to_robot=lambda c: sent.append(c),
                hz=0, max_steps=5, sleep_fn=lambda s: None)
maxd = max(np.linalg.norm(c.delta()) for c in sent)
check("H1 5 拍全下发 · 每拍 ‖δ‖≤rate_cap", res["steps"] == 5 and len(sent) == 5
      and maxd <= 2.0 + 1e-9, "steps=%d max|d|=%.3f" % (res["steps"], maxd))
check("H2 第2拍力 25N 被否决 (force_safe)", any("force_over_gate" in str(x.get("warning")) for x in res["log"]))
check("H3 每拍均经流形引擎 (source=manifold)", all(c.source == "manifold" for c in sent))

# ───────────────────────── I 状态空间工程节点 (画布 VEH.5.522) ─────────────────────────
section("I 状态空间工程节点 (VEH.5.522 总调度 Orchestrator)")


def _ncall(ctx):
    from lerobot.middleware.nodes.impl.arch_orch import node_arch_orch
    return node_arch_orch(ctx)


n1 = _ncall({"in1": {"value": {"peg": 1}}, "in2": {"value": "SK01"},
             "in4": {"value": {"force_ok": True, "conf": 0.95, "force_n": 0.5}},
             "in5": {"value": {"u": [100, 0, 0, 1]}}})
check("I1 normal: 候选经 11D 限幅到 rate_cap=2", n1["mode"] == "normal" and n1["delta"] == [2.0, 0.0, 0.0]
      and n1["is_injected"] is True, str(n1)[:180])
n2 = _ncall({"in4": {"value": {"force_ok": False, "conf": 0.9, "force_n": 25.0}},
             "in5": {"value": {"u": [100, 0, 0, 1]}}})
check("I2 force_safe: 力否决 · 增量归零 · 不注入", n2["mode"] == "force_safe" and "force_over_gate" in n2["warning"]
      and n2["delta"] == [0.0, 0.0, 0.0] and n2["is_injected"] is False, str(n2)[:160])
n3 = _ncall({"in4": {"value": {"force_ok": True, "conf": 0.2, "force_n": 0.0}},
             "in5": {"value": {"u": [10, 0, 0, 1]}}})
check("I3 低置信: degrade · low_conf_pause · 增量 0", n3["mode"] == "degrade" and "low_conf_pause" in n3["warning"]
      and n3["delta"] == [0.0, 0.0, 0.0], str(n3)[:160])
n4 = _ncall({"in4": {"value": {"force_ok": True, "conf": 0.5, "force_n": 0.0}},
             "in5": {"value": {"u": [10, 0, 0, 1]}}})
check("I4 中置信: degrade · low_conf_slow · 限幅 1.25", n4["mode"] == "degrade" and "low_conf_slow" in n4["warning"]
      and abs(n4["delta"][0] - 1.25) < 1e-6, str(n4)[:160])
try:
    from lerobot.middleware import load_project
    prj = load_project()
    tr = prj.step(only=["VEH.5.522"])
    st = str(tr[0].get("status"))
    out = tr[0].get("out") or {}
    check("I5 工程加载执行: status=实现执行 · out1 是仲裁结果", st.startswith("实现执行")
          and isinstance(out.get("out1"), dict) and out["out1"].get("source") == "arch_orchestrator",
          "status=%s out.mode=%s" % (st, (out.get("out1") or {}).get("mode")))
except Exception as e:  # noqa: BLE001
    check("I5 工程加载执行", False, "%s: %s" % (type(e).__name__, e))

# ───────────────────────── 汇总 ─────────────────────────
total = len(checks)
bad = len(fails)
print("\n%d/%d 项通过 · %s" % (total - bad, total, "✅ 全绿" if bad == 0 else ("❌ 失败: " + ", ".join(fails))))
report = {
    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
    "repo": ROOT,
    "checks": checks,
    "fails": fails,
    "l2": {k: v for k, v in l2_stats.items() if k != "pers"},
    "l3": e_stats,
    "l4": f_stats,
    "http_parity": parity,
}
os.makedirs(os.path.join(ROOT, "reports"), exist_ok=True)
rp = os.path.join(ROOT, "reports", "architecture_upgrade_verify_%s.json" % time.strftime("%Y%m%d_%H%M%S"))
with open(rp, "w", encoding="utf-8") as f:
    json.dump(report, f, ensure_ascii=False, indent=1, default=str)
print("report → " + rp)
sys.exit(0 if bad == 0 else 1)

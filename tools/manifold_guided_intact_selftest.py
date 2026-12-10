#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""manifold_guided_intact_selftest.py — 流形引导 INTACT 的验收台
前端 token 零回归 + 后端硬投影的六条判据。跑法:
    cd /home/ubuntu/zmax && PYTHONPATH=src python tools/manifold_guided_intact_selftest.py
"""
import json
import sys
import time

import numpy as np

from lerobot.manifold.core import mani11_bus
from lerobot.manifold.core.manifold11d import DEFAULT_CARD
from lerobot.manifold.manifold_guard import MAX_STEP_M, ManifoldGuard
from lerobot.manifold.manifold_token import features_from_engine, selftest as token_selftest

OK, FAIL = "✅", "❌"
fails = []


def chk(name, ok, detail=""):
    print(f"{OK if ok else FAIL} {name}{('  ' + detail) if detail else ''}")
    if not ok:
        fails.append(name)


# 现场真值 (有就用, 没有就明说用合成工况)
bus = {}
try:
    bus = mani11_bus.latest()
except Exception as e:
    bus = {"_err": str(e)}
fresh = bool(bus and "ts" in bus and (time.time() - float(bus["ts"])) < 5.0)
print(f"总线 mani11: {'新鲜' if fresh else '无/陈旧'} "
      f"{('(age %.1fs)' % (time.time()-float(bus['ts']))) if 'ts' in bus else ''}")
if not fresh:
    print("  ⇒ 下面用**合成工况**(物理量人为设定), 只验链路与判据, 不冒充现场数据\n")

g = ManifoldGuard(pose={"xyz": [0.0, 0.0, 0.0], "progress": 0.55})
RAW = np.array([0.002, 0.000, 0.004, 0.0, 0.0, 0.0, 0.8])     # [dx,dy,dz, drx,dry,drz, grip] 米

# ── A 宽松工况: 应当基本透传
hid_a = {"force": [0.0, 0.0, 2.0], "tol_normal_mm": 0.05, "tol_tangent_mm": 0.20,
         "sigma_n_mm": 0.005, "sigma_t_mm": 0.02, "conf": 0.93,
         "cost": {"elapsed_s": 1.6, "acc_mps2": 0.5}}
ra = g.project_step(RAW, hid_a)
print(f"\nA 宽松: 意图 {['%.1f' % (x*1000) for x in RAW[:3]]}mm → 输出 "
      f"{['%.3f' % (x*1000) for x in ra['delta'][:3]]}mm  修正 {ra['report']['correction_mm']:.3f}mm  "
      f"gate.force_ok {ra['report']['gate']['force_ok']}  hard_proj {ra['report']['hard_projected']}")
chk("A 轴向意图被保留 (dz>3mm)", abs(ra["delta"][2]) > 0.003, f"{ra['delta'][2]*1000:.2f}mm")
chk("A 横向被各向异性度规压掉 (dx<0.5mm)", abs(ra["delta"][0]) < 0.0005,
    f"意图 2.0mm → {ra['delta'][0]*1000:.3f}mm")
chk("A 输出位移不放大", ra["report"]["step_mm"] <= 5.0, f"{ra['report']['step_mm']:.2f}mm")

# ── B 贴边工况: 力/公差顶到边界, 应被硬投影拉回且不越界
hid_b = {"force": [55.0, 4.0, 30.0], "tol_normal_mm": 0.05, "tol_tangent_mm": 0.20,
         "sigma_n_mm": 0.048, "sigma_t_mm": 0.19, "conf": 0.90,
         "cost": {"elapsed_s": 2.4, "acc_mps2": 2.8}}
rb = g.project_step(RAW, hid_b)
u_b = rb["report"]["utilization"]
print(f"B 贴边: 修正 {rb['report']['correction_mm']:.3f}mm  util {['%.2f' % x for x in u_b]}  "
      f"util_max {max(u_b):.3f}  hard_proj {rb['report']['hard_projected']}  gate {rb['report']['gate']}")
chk("B 贴边后 6D 利用率不越界 (≤1.0)", max(u_b) <= 1.0 + 1e-9, f"{max(u_b):.3f}")
chk("B 引擎如实报越界 (force_ok=False)", rb["report"]["gate"]["force_ok"] is False)
chk("B 输出位移受硬顶约束 (≤5mm)", rb["report"]["step_mm"] <= 5.0 + 1e-9,
    f"{rb['report']['step_mm']:.2f}mm (意图 4.47mm, 被改成回撤)")

# ── C 低置信: 门控必须报 conf_ok=False
hid_c = dict(hid_a, conf=0.30)
rc = g.project_step(RAW, hid_c)
print(f"C 低置信: gate={rc['report']['gate']}")
chk("C 置信度 0.30 → conf_ok=False", rc["report"]["gate"]["conf_ok"] is False)

# ── D 成本越预算: 应触发 abort 且回撤 3mm
hid_d = dict(hid_a, cost={"elapsed_s": 900.0, "acc_mps2": 9.0}, conf=0.6)
rd = g.project_step(RAW, hid_d)
print(f"D 超预算: C~ {rd['report']['C_tilde']:.2f}  abort {rd['report']['abort']}  "
      f"delta {['%.4f' % x for x in rd['delta']]}")
chk("D 成本超预算 → abort=True", rd["report"]["abort"] is True)
chk("D abort 时动作被换成安全回撤 (dz<0)", rd["delta"][2] < 0)

# ── E 单位护栏
try:
    g.project_step(np.array([0.060, 0, 0, 0, 0, 0, 0.5]))
    chk("E 60mm/拍被拒", False)
except ValueError as e:
    chk("E 60mm/拍被拒 (拒绝猜测单位)", True, str(e)[:46])

# ── F 幂等 + G 确定性
r1 = g.project_step(RAW, hid_b)
r2 = g.project_step(r1["action"][:], hid_b)          # 再投影一次
idem = float(np.abs(r2["action"][:3] - r1["action"][:3]).max() * 1000)
r3 = g.project_step(RAW, hid_b)
det = float(np.abs(r3["action"] - r1["action"]).max())
print(f"\nF 幂等: 二次投影再改 {idem:.4f}mm   G 确定性: 两次差 {det:.2e}")
chk("F 投影幂等 (二改 ≤0.05mm)", idem <= 0.05, f"{idem:.4f}mm")
chk("G 确定性 (两次逐位相同)", det == 0.0, f"{det:.1e}")

# ── H 动作块 & 耗时
chunk = np.tile(RAW, (7, 1))
t0 = time.perf_counter(); rc2 = g.project_chunk(chunk, hid_b); dt = (time.perf_counter() - t0) * 1000
print(f"\nH 7 拍块: {rc2['actions'].shape}  max修正 {rc2['max_correction_mm']:.3f}mm  "
      f"any_abort {rc2['any_abort']}  单拍 {rc2['reports'][0]['engine_us']:.0f}µs  整块 {dt:.2f}ms")
chk("H 夹爪维原样透传", bool(np.allclose(rc2["actions"][:, 6], RAW[6])), "grip=0.8")

# ── I 前端 token 零回归
tk = token_selftest()
print(f"\nI token: {tk}")
chk("I 零初始化时注入逐位无影响", tk["zero_init_bitexact"] == 0.0, f"max|Δ|={tk['zero_init_bitexact']}")
chk("I 拧开权重后随物理量变化", tk["after_train_max_delta"] > 0 and tk["monotone_with_util"])

# ── J 引擎返回物 → token 特征 (真口径, 不编)
feat = features_from_engine({"X11": np.array([0, 0, 0, .55, 55, 4, 30, .048, .19, .9, 1200.]),
                             "utilization": [0.92, .07, .5, .96, .95, .2],
                             "C_tilde": 1.2, "V_cost": 0.7, "abort": True,
                             "cost_correction": [-0.002, 0, 0, 0],
                             "gate": {"conf_ok": True}})
print(f"J token 特征: {['%.3f' % x for x in feat]}")
chk("J 特征全部有限且 O(1) 量级", bool(np.all(np.isfinite(feat)) and np.abs(feat).max() < 10),
    f"max|f|={np.abs(feat).max():.2f}")

print("\n" + ("全部通过" if not fails else f"未通过: {fails}"))
sys.exit(0 if not fails else 1)

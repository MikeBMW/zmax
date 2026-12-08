#!/usr/bin/env python3
"""笛卡尔微步执行器（实跑过）: 沿单轴 N 步 × step_mm，或回落到指定绝对点。

契约:
  - 每步先 dry 预检 delta_mm，与期望差 >0.3mm 就中止；
  - 真发后读真值确认这一步真的走了，未动（-20 机器人运动中 被丢弃）只补发一次；
  - 目标位绝对计算，不链式累加；
  - 汇报总位移 / 单步实走 / 终点残差。

用法:
  cartesian_microsteps.py --axis y --steps 10 --step-mm 1 --speed 2
  cartesian_microsteps.py --to 0.663906,-0.029252,0.293548 --speed 2
  ... --dry      # 零运动预演
默认链路: http://127.0.0.1:39071 (4060 隧道 → Orin 桥)；换环境用 --base。
"""
import argparse
import json
import math
import sys
import time
import urllib.request


def rpy_to_q(r, p, y):
    cr, sr = math.cos(r / 2), math.sin(r / 2)
    cp, sp = math.cos(p / 2), math.sin(p / 2)
    cy, sy = math.cos(y / 2), math.sin(y / 2)
    return [sr * cp * cy - cr * sp * sy, cr * sp * cy + sr * cp * sy,
            cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy]


class Arm:
    def __init__(self, base):
        self.base = base.rstrip("/")

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=8) as r:
            return json.loads(r.read().decode())

    def _post(self, path, obj, timeout=60):
        req = urllib.request.Request(self.base + path, data=json.dumps(obj).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())

    def status(self):
        return self._get("/status")["status"]

    def pose(self):
        e = [float(v) for v in self.status()["endInRef"]]   # [x,y,z,rx,ry,rz]
        return e[:3], rpy_to_q(e[3], e[4], e[5])

    def precheck(self):
        st = self.status()
        vel = max(abs(v) for v in st.get("jointVel", [0]))
        ok = (st.get("powerState") == "PowerState.on"
              and st.get("operateMode") == "OperateMode.automatic" and vel < 1e-3)
        print("precheck: %s %s vel=%.4f %s" % (st.get("powerState"), st.get("operateMode"),
                                                vel, "ok" if ok else "FAIL"))
        return ok

    def move(self, tgt, q, speed, want_dmm, dry):
        d = self._post("/move_pose", {"p": tgt, "q": q, "speed": speed, "dry": True})
        dm = ((d.get("result") or {}).get("plan") or {}).get("delta_mm")
        if dm is None or max(abs(dm[k] - want_dmm[k]) for k in range(3)) > 0.3:
            print("ABORT: dry 与实际意图不符 dry=%s want=%s" % (dm, want_dmm))
            return None
        if dry:
            return dm
        p0, _ = self.pose()
        r = self._post("/move_pose", {"p": tgt, "q": q, "speed": speed, "dry": False})
        ec = (((r.get("result") or {}).get("sent") or {}).get("moveStart_ec") or {}).get("ec")
        for _ in range(30):
            time.sleep(0.15)
            p, _ = self.pose()
            if max(abs(p[k] - p0[k]) for k in range(3)) > 0.0004:
                return [round((p[k] - p0[k]) * 1000, 3) for k in range(3)], ec
        return [0.0, 0.0, 0.0], ec          # 被 -20 丢弃的典型形状


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:39071")
    ap.add_argument("--axis", choices=list("xyz"), default="y")
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--step-mm", type=float, default=1.0)
    ap.add_argument("--speed", type=float, default=2.0, help="mm/s")
    ap.add_argument("--to", default=None, help="绝对目标 x,y,z（回程用）")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()

    arm = Arm(a.base)
    if not arm.precheck():
        return 2
    p0, q = arm.pose()
    print("A =", ["%.6f" % v for v in p0])
    idx = "xyz".index(a.axis)
    if a.to:
        targets = [[float(v) for v in a.to.split(",")]]
    else:
        targets = []
        for i in range(1, a.steps + 1):
            t = list(p0)
            t[idx] = p0[idx] + a.step_mm * i / 1000.0     # 绝对目标, 不链式
            targets.append(t)

    cur = list(p0)
    for i, tgt in enumerate(targets, 1):
        want = [(tgt[k] - cur[k]) * 1000 for k in range(3)]
        res = arm.move(tgt, q, a.speed, want, a.dry)
        if res is None:
            return 3
        if a.dry:
            print("step %2d dry delta_mm=%s" % (i, res))
            continue
        moved, ec = res
        print("step %2d 实走 %s mm (moveStart_ec=%s)" % (i, moved, ec))
        if max(abs(v) for v in moved) < 0.25:
            print("  未动 → 复查后补发一次")
            res = arm.move(tgt, q, a.speed, want, False)
            if res is None or max(abs(v) for v in res[0]) < 0.25:
                print("ABORT: 仍未动，停下查（-20 机器人运动中的指令会被静默丢弃）")
                return 4
        cur, _ = arm.pose()
        time.sleep(0.1)

    p_end, _ = arm.pose()
    print("end =", ["%.6f" % v for v in p_end])
    print("总位移 Δ = [%+.3f, %+.3f, %+.3f] mm" % tuple((p_end[k] - p0[k]) * 1000 for k in range(3)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

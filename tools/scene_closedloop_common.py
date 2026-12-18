#!/usr/bin/env python3
"""共享工具: 场景 FK + 参考轨迹周期切分 + 闭环指标 (INTACT DAgger / SmolVLA DAgger 共用)."""
import json, math, os
import numpy as np

ROOT = "/home/ubuntu/zmax"
DATA = os.path.join(ROOT, "zmax_data", "scene_train")


def rpy2R(r, p, y):
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]], dtype=np.float64)


def axisRot(ax, q):
    n = math.sqrt(sum(a * a for a in ax)) or 1.0
    x, y, z = [a / n for a in ax]
    c, s = math.cos(q), math.sin(q)
    C = 1 - c
    return np.array([[x * x * C + c, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, y * y * C + c, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, z * z * C + c]], dtype=np.float64)


class FK:
    def __init__(self, urdf_path=None):
        p = urdf_path or os.path.join(DATA, "urdf.json")
        if not os.path.isfile(p):
            raise FileNotFoundError("缺 URDF 快照: %s (curl http://127.0.0.1:8797/api/urdf -o %s)" % (p, p))
        self.U = json.load(open(p))
        self._verify()

    def tool1_rel(self, q):
        U = self.U
        I = np.eye(3)
        Mx = {"world": (I, np.zeros(3))}
        qi = 0
        for j in U.get("joints", []):
            parR, part = Mx.get(j.get("parent"), (I, np.zeros(3)))
            R = rpy2R(*j.get("rpy", [0, 0, 0]))
            tl = np.asarray(j.get("xyz", [0, 0, 0]), dtype=np.float64)
            if j.get("type") in ("revolute", "continuous"):
                qv = float(q[qi]) if qi < len(q) else 0.0
                qi += 1
                R = R @ axisRot(j.get("axis", [0, 0, 1]), qv)
            pr = parR @ tl
            Mx[j["child"]] = (parR @ R, pr + part)
        return Mx["tool1"][1]

    def _verify(self):
        ik = json.load(open(os.path.join(DATA, "ik.json")))["sides"]
        self.base = {}
        for sd in ik:
            s = sd["side"]
            pts = np.array([k["xyz"] for k in sd["kf"]], dtype=np.float64)
            rel = np.array([self.tool1_rel(k["q"]) * 1000.0 for k in sd["kf"]], dtype=np.float64)
            b = (pts - rel).mean(0)
            r = np.linalg.norm(pts - rel - b[None], axis=1)
            self.base[s] = b
            print("[fk] side=%s base=%s residual mean=%.2fmm max=%.2fmm" % (
                s, np.round(b, 2).tolist(), float(r.mean()), float(r.max())), flush=True)

    def tcp(self, q, side):
        return self.tool1_rel(q) * 1000.0 + self.base[side]


def load_ref():
    """返回 {"R": [kf...], "L": [...]}, 每个 kf = {q,tcp,wp,grip,step}; 以及 cycles 分组."""
    ik = json.load(open(os.path.join(DATA, "ik.json")))["sides"]
    out, cycles = {}, {"R": [], "L": []}
    for sd in ik:
        side = sd["side"]
        kf = sd["kf"]
        out[side] = kf
        cur_step, cur = None, []
        for i, k in enumerate(kf):
            st = k.get("step")
            if cur_step is None or st != cur_step:
                if cur:
                    cycles[side].append({"start": i - len(cur), "kf": cur, "step": cur_step})
                cur_step, cur = st, []
            cur.append({"idx": i, **k})
        if cur:
            cycles[side].append({"start": len(kf) - len(cur), "kf": cur, "step": cur_step})
    return out, cycles


if __name__ == "__main__":
    fk = FK()
    ref, cyc = load_ref()
    for sd in ("R", "L"):
        print(sd, "kf", len(ref[sd]), "cycles", len(cyc[sd]),
              "len_hist", {l: sum(1 for c in cyc[sd] if len(c["kf"]) == l) for l in sorted(set(len(c["kf"]) for c in cyc[sd]))})

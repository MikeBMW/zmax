# -*- coding: utf-8 -*-
"""INTACT-Frenet 影子模式 worker (只读 · 零 GPU · 纯 numpy ~40MB)

在 7 盘摆盘运行期间:
  1) 只读 /space/tray/scene/arm_state.json → 当前臂 TCP/姿态 (绝不写控制状态)
  2) 用安全通道中心线 (corridor.json) 建 Bishop 标架 CorridorFrame
     → 投影 state=(s/L, dN, dB, ω3)
  3) 纯 numpy 跑 reports/intact_frenet_np.npz (intact_frenet.pt 导出权重)
     → 6 维 Δ=(Δs, ΔdN, ΔdB, Δω_N, Δω_B, Δω_T)
  4) 下一拍拿到真值后报误差 (轴向/径向/旋转, 世界系位移), 并同口径算 zero / last_prev 基线
  5) 每 ~1s 写 reports/frenet_shadow_live.json (给页面面板) 并 append jsonl

口径:
  · 模型训练 1 拍 = 真机帧间隔 dt_train≈0.08s; 场景页心跳 ~4Hz (dt≈0.26s)
  · 输入 prev 按 dt_train/dt 归一; 输出 Δ 再按 dt/dt_train 换算到本拍 dt 再与实测比
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import urllib.request

import numpy as np

ROOT = os.environ.get("ZMAX_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from lerobot.manifold.corridor_frenet import CorridorFrame, rpy_to_R  # noqa: E402

BASE = os.environ.get("ZMAX_BASE", "http://127.0.0.1:8888")
NPZ = os.path.join(ROOT, "reports", "intact_frenet_np.npz")
LIVE = os.path.join(ROOT, "reports", "frenet_shadow_live.json")
JSONL = os.path.join(ROOT, "reports", "frenet_shadow_%s.jsonl" % time.strftime("%Y%m%d"))
TRAJ = os.path.join(ROOT, "reports", "frenet_shadow_traj_%s.jsonl" % time.strftime("%Y%m%d"))
LOG = os.path.join(ROOT, "reports", "frenet_shadow_worker.log")
POLL = float(os.environ.get("FRENET_SHADOW_POLL", "0.12"))
_CORR_TTL = 60.0
_WIN = 40.0


class Frn:
    """纯 numpy 复刻 INTACTFrenet.forward (与 torch 输出差 <2e-5)."""

    def __init__(self, path):
        z = np.load(path)
        self.z = {k: np.asarray(z[k], float) for k in z.files}
        self.dt_train = float(self.z["dt_train"][0])
        self.mu_o, self.sd_o = self.z["mu_o"], self.z["sd_o"]
        self.mu_s, self.sd_s = self.z["mu_s"], self.z["sd_s"]
        self.mu_g, self.sd_g = self.z["mu_g"], self.z["sd_g"]
        self.residual = int(round(float(self.z["residual"][0]))) if "residual" in self.z else 0
        self.rot_keep = float(self.z["rot_keep"][0]) if "rot_keep" in self.z else 1.0
        self.rot_res = float(self.z["rot_res"][0]) if "rot_res" in self.z else 1.0
        self._erf = np.frompyfunc(math.erf, 1, 1)

    def _lin(self, x, name):
        return x @ self.z[name + "__weight"].T + self.z[name + "__bias"]

    def _gelu(self, x):
        return 0.5 * x * (1.0 + self._erf(x / math.sqrt(2.0)).astype(float))

    def forward_raw(self, obs, state, prev):
        ob = (np.asarray(obs, float) - self.mu_o) / self.sd_o
        st = (np.asarray(state, float) - self.mu_s) / self.sd_s
        pv = (np.asarray(prev, float) - self.mu_g) / self.sd_g
        H = self._gelu(self._lin(ob, "encoder__0"))
        H = self._gelu(self._lin(H, "encoder__2"))
        Z = self._gelu(self._lin(H, "projector__0"))
        Z = self._lin(Z, "projector__2")
        c = self._gelu(self._lin(st, "cond_embed__0"))
        c = self._lin(c, "cond_embed__2")
        a = self._gelu(self._lin(pv, "act_embed__0"))
        a = self._lin(a, "act_embed__2")
        x = np.concatenate([Z, a, c])
        P = self._gelu(self._lin(x, "predictor__0"))
        P = self._gelu(self._lin(P, "predictor__2"))
        P = self._lin(P, "predictor__4")
        y = np.concatenate([Z, P, c])
        d = self._gelu(self._lin(y, "frenet_head__0"))
        d = self._gelu(self._lin(d, "frenet_head__2"))
        d = self._lin(d, "frenet_head__4")
        dn = (pv + d) if self.residual else d.copy()
        if self.rot_keep != 1.0 or self.rot_res != 1.0:
            dn = np.concatenate([dn[:3], self.rot_keep * pv[3:] + self.rot_res * d[3:]])
        return dn * self.sd_g + self.mu_g

    def predict(self, state, prev_train):
        pv = np.asarray(prev_train, float)
        obs = np.concatenate([state, pv, [np.linalg.norm(pv[:3]), np.linalg.norm(pv[3:])]])
        return self.forward_raw(obs, state, pv)


def _get(url, timeout=6.0):
    with urllib.request.urlopen(BASE + url, timeout=timeout) as r:
        return json.loads(r.read())


def _log(msg):
    try:
        with open(LOG, "a") as f:
            f.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except Exception:                                              # noqa: BLE001
        pass


def _corr_fetch(side, ring, src=None, dst=None):
    """ring=None → 显式点行通道 (不依赖源盘存在); 否则 feed 通道"""
    if ring is None and src is not None and dst is not None:
        q = "/space/tray/scene/corridor.json?side=%s&from=%.2f,%.2f,%.2f&to=%.2f,%.2f,%.2f" % (
            side, src[0], src[1], src[2], dst[0], dst[1], dst[2])
    else:
        q = "/space/tray/scene/corridor.json?side=%s&flow=feed&ring=%s" % (side, ring)
        if src is not None and dst is not None:
            q += "&from=%.2f,%.2f,%.2f&to=%.2f,%.2f,%.2f" % (src[0], src[1], src[2], dst[0], dst[1], dst[2])
    d = _get(q, 10.0)
    if not d.get("ok"):
        raise RuntimeError(d.get("err", "corridor fail"))
    path = d.get("path") or []
    if len(path) < 3:
        raise RuntimeError("corridor path empty")
    return d, CorridorFrame(path, step=4.0)


def _err(pred, act):
    """同训练评估口径: axial=mean|Δs|; radial=mean(|ΔdN|,|ΔdB|); rot=mean|Δω| deg"""
    e = np.abs(np.asarray(pred, float) - np.asarray(act, float))
    return dict(axial_mm=round(float(e[0]), 3),
                radial_mm=round(float(e[1:3].mean()), 3),
                rot_deg=round(math.degrees(float(e[3:].mean())), 3))


def _agg(lst):
    if not lst:
        return None
    return dict(n=len(lst),
                axial_mm=round(float(np.mean([x["axial_mm"] for x in lst])), 3),
                radial_mm=round(float(np.mean([x["radial_mm"] for x in lst])), 3),
                rot_deg=round(float(np.mean([x["rot_deg"] for x in lst])), 3))


class SideState:
    def __init__(self, side):
        self.side = side
        self.corr = None
        self.corr_meta = {}
        self.corr_t = 0.0
        self.ring = None
        self.piece = 0
        self.s_hint = None
        self.last_ts = None
        self.last_pos = None
        self.last_abs = None
        self.prev_delta = None
        self.prev_dt = None
        self.pending = None
        self.hist = []
        self.piece_active = False
        self.tag_prev = ""
        self.piece_src = None
        self.piece_dst = None
        self.piece_target = None
        self.piece_start = None


def main():
    frn = Frn(NPZ)
    _npz_mt = os.path.getmtime(NPZ)
    S = {"R": SideState("R"), "L": SideState("L")}
    ring_last = "red"
    acc = {"model": [], "zero": [], "last_prev": [], "w": [], "w0": [], "wl": []}
    by_ring = {"red": [], "green": []}
    n_total = 0
    last_w = 0.0
    _log("start npz=%s dt_train=%.4f poll=%.2f" % (NPZ, frn.dt_train, POLL))

    while True:
        try:
            try:
                _mt = os.path.getmtime(NPZ)
                if _mt != _npz_mt:
                    frn = Frn(NPZ); _npz_mt = _mt
                    _log("reload npz dt_train=%.4f residual=%s" % (frn.dt_train, getattr(frn, "residual", 0)))
            except Exception as _e:
                pass
            d = _get("/space/tray/scene/arm_state.json", 3.0)
            pg = d.get("page") or {}
            if not pg:
                time.sleep(0.3)
                continue
            wp = pg.get("wp") or {}
            act_txt = str(pg.get("action") or "")
            tag = str(wp.get("tag") or "")
            wx = wp.get("xyz")
            wn = str(wp.get("name") or wp.get("wp_name") or "").lower()
            wside = str(wp.get("side") or "")
            low = (tag + " " + act_txt).lower()
            if "green" in low or "绿" in low:
                ring_last = "green"
            elif "red" in low or "红" in low:
                ring_last = "red"
            busy = bool(pg.get("busy"))
            ts = float(pg.get("ts") or 0) / 1000.0

            arms = {}
            for side in ("R", "L"):
                arm = pg.get(side) or {}
                if arm.get("tcp") and arm.get("rpy_deg"):
                    R = rpy_to_R(*np.radians(arm["rpy_deg"]))
                    flange = np.array(arm["tcp"], float)
                    ta = arm.get("tool_axis")
                    ta = np.array(ta, float) if (isinstance(ta, (list, tuple)) and len(ta) == 3) else R[:, 2]
                    mouth = abs(float(arm.get("mouth") if arm.get("mouth") is not None else (81.6 if side == "R" else 95.6)))
                    tip = flange + ta * mouth
                    arms[side] = {"flange": flange, "pos": tip, "R": R}

            for side, _ai in arms.items():
                pos = _ai["pos"]; R = _ai["R"]; _flange = _ai["flange"]
                ss = S[side]
                if ss.last_ts is not None and ts == ss.last_ts:
                    continue
                mv = 99.0 if ss.last_pos is None else float(np.linalg.norm(pos - ss.last_pos))
                if mv < 0.2 and ss.last_ts is not None:
                    ss.last_ts = ts          # 静止: 推进时间戳, 断开 Δ 连续 (不算 prev)
                    ss.prev_delta = None
                    ss.prev_dt = None
                    ss.pending = None
                    ss.s_hint = None
                    ss.piece_active = False
                    continue
                gap = (ts - ss.last_ts) if ss.last_ts is not None else 99.0
                ring = ring_last
                tag_l = tag.lower()
                # 原始轨迹记录 (离线同口径评估用, 极小)
                try:
                    with open(TRAJ, "a") as f:
                        f.write(json.dumps({"t": round(ts, 3), "side": side,
                                            "p": [round(float(v), 2) for v in _flange],
                                            "rpy": [round(float(v), 2) for v in
                                                    (pg.get(side) or {}).get("rpy_deg", [0, 0, 0])],
                                            "ring": ring, "tag": tag}) + "\n")
                except Exception:                                  # noqa: BLE001
                    pass
                # 取件点/放件点 (wp.xyz 是吸取点 = 模块顶; 中心 = z-5)
                wsrc = wdst = None
                if wx and len(wx) == 3 and wside == side:
                    c = np.array([float(wx[0]), float(wx[1]), float(wx[2]) - 5.0])
                    if "pick" in wn or "approach" in wn:
                        wsrc = c
                    if "place" in wn or "over" in wn:
                        wdst = c

                # 新件开始: 建/刷新该件的安全通道 (显式 from/to 优先)
                if not ss.piece_active:
                    ss.piece_active = True
                    ss.piece += 1
                    ss.s_hint = None
                    ss.prev_delta = None
                    ss.prev_dt = None
                    ss.pending = None
                    ss.piece_src = None
                    ss.piece_dst = None
                    ss.piece_target = None
                    need_corr = True
                    try:
                        meta, cf = _corr_fetch(side, ring)
                        src0 = meta.get("source")
                        tgt0 = meta.get("target")
                        if wsrc is not None and src0 is not None:
                            if float(np.linalg.norm(wsrc - np.array(src0, float))) > 8.0:
                                meta2, cf2 = _corr_fetch(side, ring, wsrc, tgt0)
                                if meta2.get("ok"):
                                    meta, cf = meta2, cf2
                                    src0 = meta.get("source")
                                    if float(np.linalg.norm(wsrc - np.array(src0, float))) > 25.0:
                                        _log("warn src mismatch side=%s want=%s got=%s" % (
                                            side, np.round(wsrc, 1).tolist(),
                                            np.round(src0, 1).tolist() if src0 else None))
                        ss.corr, ss.corr_t = cf, ts
                        ss.ring = ring
                        ss.piece_src = src0
                        ss.piece_target = tgt0
                        ss.corr_meta = {
                            "side": side, "ring": ring, "source": src0, "target": tgt0,
                            "length_mm": (meta.get("metrics") or {}).get("length_mm"),
                            "min_clearance_mm": (meta.get("metrics") or {}).get("min_clearance_mm"),
                        }
                    except Exception as e:                             # noqa: BLE001
                        _log("corr fail side=%s ring=%s %s" % (side, ring, e))
                        if ss.corr is None:
                            # 源盘不在(如绿翻面阶段): 记起点, 等看到落位点后用显式点行通道
                            ss.corr = None
                            ss.ring = None
                            ss.piece_start = pos.copy()
                            ss.corr_meta = {"side": side, "ring": ring, "fallback": "wait-dst"}
                            ss.last_ts, ss.last_pos = ts, pos
                            continue
                    else:
                        ss.piece_start = pos.copy()
                elif ring != ss.ring and ss.corr is not None:
                    # 通道颜色变了 → 刷新
                    try:
                        meta, cf = _corr_fetch(side, ring)
                        ss.corr, ss.corr_t, ss.ring = cf, ts, ring
                        ss.piece_target = meta.get("target")
                        ss.piece_src = meta.get("source")
                        ss.corr_meta = {
                            "side": side, "ring": ring, "source": ss.piece_src,
                            "target": ss.piece_target,
                            "length_mm": (meta.get("metrics") or {}).get("length_mm"),
                            "min_clearance_mm": (meta.get("metrics") or {}).get("min_clearance_mm"),
                        }
                        ss.s_hint = None; ss.prev_delta = None; ss.pending = None
                    except Exception as e:                             # noqa: BLE001
                        _log("corr fail2 side=%s %s" % (side, e))

                # 看到取件点后: 若与通道默认起点不一致 → 用真实 from 重建该件通道
                if (wsrc is not None and ss.piece_src is not None and ss.piece_target is not None
                        and float(np.linalg.norm(wsrc - np.array(ss.piece_src, float))) > 8.0):
                    try:
                        meta2, cf2 = _corr_fetch(side, ring, wsrc, np.array(ss.piece_target, float))
                        if meta2.get("ok"):
                            ss.corr, ss.corr_t = cf2, ts
                            ss.piece_src = meta2.get("source")
                            ss.corr_meta.update({
                                "source": ss.piece_src,
                                "length_mm": (meta2.get("metrics") or {}).get("length_mm")})
                            ss.s_hint = None; ss.prev_delta = None; ss.pending = None
                            _log("corr src-upd side=%s ring=%s L=%.1f src=%s" % (
                                side, ring, cf2.L, np.round(wsrc, 1).tolist()))
                    except Exception as e:                             # noqa: BLE001
                        _log("corr src-upd fail side=%s %s" % (side, e))

                # 看到落位点后: 若与通道默认目标不一致 → 用真实 from/to 重建该件通道
                if (wdst is not None and ss.piece_dst is None and ss.piece_target is not None
                        and ss.piece_src is not None
                        and float(np.linalg.norm(wdst - np.array(ss.piece_target, float))) > 8.0):
                    ss.piece_dst = wdst
                    try:
                        meta2, cf2 = _corr_fetch(side, ring, np.array(ss.piece_src, float), wdst)
                        if meta2.get("ok"):
                            ss.corr, ss.corr_t = cf2, ts
                            ss.piece_target = meta2.get("target")
                            ss.corr_meta.update({
                                "target": ss.piece_target,
                                "length_mm": (meta2.get("metrics") or {}).get("length_mm")})
                            ss.s_hint = None; ss.prev_delta = None; ss.pending = None
                            _log("corr dst-upd side=%s ring=%s L=%.1f dst=%s" % (
                                side, ring, cf2.L, np.round(wdst, 1).tolist()))
                    except Exception as e:                             # noqa: BLE001
                        _log("corr dst-upd fail side=%s %s" % (side, e))

                if ss.corr is None:
                    if wdst is not None and ss.piece_start is not None:
                        try:
                            meta2, cf2 = _corr_fetch(side, None, ss.piece_start, wdst)
                            if meta2.get("ok"):
                                ss.corr, ss.corr_t, ss.ring = cf2, ts, ring
                                ss.piece_src = meta2.get("source")
                                ss.piece_target = meta2.get("target")
                                ss.corr_meta = {
                                    "side": side, "ring": ring, "source": ss.piece_src,
                                    "target": ss.piece_target,
                                    "length_mm": (meta2.get("metrics") or {}).get("length_mm"),
                                    "min_clearance_mm": (meta2.get("metrics") or {}).get("min_clearance_mm"),
                                    "fallback": "explicit",
                                }
                                ss.s_hint = None; ss.prev_delta = None; ss.pending = None
                                _log("corr explicit side=%s ring=%s L=%.1f" % (side, ring, cf2.L))
                        except Exception as e:                         # noqa: BLE001
                            _log("corr explicit fail side=%s %s" % (side, e))
                    if ss.corr is None:
                        ss.last_ts, ss.last_pos = ts, pos
                        ss.piece_start = ss.piece_start if ss.piece_start is not None else pos.copy()
                        continue

                q = ss.corr.project(pos, R, s_hint=ss.s_hint, window=_WIN)
                if ss.s_hint is not None and abs(q["s"] - ss.s_hint) > 30.0:
                    ss.prev_delta = None
                    ss.pending = None
                    q = ss.corr.project(pos, R, s_hint=None)
                L = max(ss.corr.L, 1e-6)
                om = np.asarray(q["omega"], float)
                absv = np.array([q["s"], q["d_N"], q["d_B"], om[0], om[1], om[2]], float)
                in_range = (0.005 * L <= q["s"] <= 0.995 * L
                            and abs(q["d_N"]) <= 40.0 and abs(q["d_B"]) <= 40.0)
                act_delta = None
                dt = gap

                if (ss.last_abs is not None and 0.03 <= dt <= 0.7):
                    ad = absv - ss.last_abs
                    # 与训练数据同过滤: 每拍轴向 ≤30mm 且旋转 ≤1.2rad
                    if abs(ad[0]) <= 30.0 and float(np.abs(ad[3:6]).max()) <= 1.2:
                        act_delta = ad
                    if (act_delta is not None and in_range and ss.pending is not None):
                        pk = ss.pending
                        cf = pk["cf"]
                        s0, dn0, db0 = pk["abs"][0], pk["abs"][1], pk["abs"][2]
                        om0 = pk["abs"][3:6]
                        pred_dt = pk["pred_train"] * (dt / frn.dt_train)
                        lp_dt = pk["prev_train"] * (dt / frn.dt_train)
                        p_pred, _ = cf.to_pose(s0 + pred_dt[0], 0.0, dn0 + pred_dt[1],
                                               db0 + pred_dt[2], om0 + pred_dt[3:6])
                        p_lp, _ = cf.to_pose(s0 + lp_dt[0], 0.0, dn0 + lp_dt[1],
                                             db0 + lp_dt[2], om0 + lp_dt[3:6])
                        p_zero = np.array(pk["p_now"], float)
                        m_err = _err(pred_dt, act_delta)
                        z_err = _err(np.zeros(6), act_delta)
                        l_err = _err(lp_dt, act_delta)
                        w_m = float(np.linalg.norm(p_pred - pos))
                        w_0 = float(np.linalg.norm(p_zero - pos))
                        w_l = float(np.linalg.norm(p_lp - pos))
                        acc["model"].append(m_err)
                        acc["zero"].append(z_err)
                        acc["last_prev"].append(l_err)
                        acc["w"].append(w_m); acc["w0"].append(w_0); acc["wl"].append(w_l)
                        by_ring[pk["ring"]].append(m_err)
                        n_total += 1
                        rec = dict(t=round(ts, 3), side=side, ring=pk["ring"], piece=pk["piece"],
                                   n=n_total, s=round(float(s0), 3), L=round(float(pk["L"]), 2),
                                   dN=round(float(dn0), 3), dB=round(float(db0), 3),
                                   om=[round(float(v), 5) for v in om0],
                                   pred_delta=[round(float(v), 4) for v in pred_dt],
                                   act_delta=[round(float(v), 4) for v in act_delta],
                                   prev_train=[round(float(v), 4) for v in pk["prev_train"]],
                                   err=m_err, err_zero=z_err, err_last_prev=l_err,
                                   world_err=round(w_m, 3), world_err_zero=round(w_0, 3),
                                   world_err_last_prev=round(w_l, 3),
                                   p_now=[round(float(v), 2) for v in pk["p_now"]],
                                   p_pred=[round(float(v), 2) for v in p_pred],
                                   p_actual=[round(float(v), 2) for v in pos],
                                   rollout=pk["roll"])
                        with open(JSONL, "a") as f:
                            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        ss.hist.append(dict(t=rec["t"], side=side, ring=pk["ring"],
                                            piece=pk["piece"], s=rec["s"], L=rec["L"],
                                            dN=rec["dN"], dB=rec["dB"],
                                            pred=rec["pred_delta"], act=rec["act_delta"],
                                            err=rec["err"], world_err=rec["world_err"],
                                            world_err_zero=rec["world_err_zero"],
                                            world_err_last_prev=rec["world_err_last_prev"],
                                            p_actual=rec["p_actual"], p_pred=rec["p_pred"]))
                        ss.hist = ss.hist[-40:]

                    if act_delta is not None and in_range:
                        prev_train = ((ss.prev_delta * (frn.dt_train / ss.prev_dt))
                                      if (ss.prev_delta is not None and ss.prev_dt) else np.zeros(6))
                        state_n = np.array([absv[0] / L, absv[1], absv[2],
                                            absv[3], absv[4], absv[5]])
                        pred_train = frn.predict(state_n, prev_train)

                        roll = []
                        sR, dNR, dBR = absv[0], absv[1], absv[2]
                        omR = absv[3:6].copy()
                        pvR = prev_train.copy()
                        for _ in range(8):
                            stR = np.array([sR / L, dNR, dBR, omR[0], omR[1], omR[2]])
                            dR = frn.predict(stR, pvR)
                            sR = float(np.clip(sR + dR[0], 0.0, L))
                            dNR += dR[1]; dBR += dR[2]; omR = omR + dR[3:6]
                            pvR = dR
                            pR, _ = ss.corr.to_pose(sR, 0.0, dNR, dBR, omR)
                            roll.append([round(float(v), 2) for v in pR])

                        ss.pending = dict(pred_train=pred_train, prev_train=prev_train, abs=absv,
                                          p_now=pos, ring=ring, piece=ss.piece, cf=ss.corr,
                                          L=L, roll=roll)
                    else:
                        ss.pending = None

                ss.last_ts = ts
                ss.last_pos = pos
                ss.last_abs = absv
                ss.prev_delta = act_delta
                ss.prev_dt = dt if act_delta is not None else None
                ss.s_hint = q["s"]
                ss.tag_prev = tag

            now = time.time()
            if now - last_w > 0.9:
                last_w = now
                live = dict(ts=time.strftime("%Y-%m-%dT%H:%M:%S"), t=now, busy=busy,
                            action=act_txt[:140], tag=tag, ring=ring_last,
                            model="intact_frenet (Bishop 6D)",
                            dt_train=round(frn.dt_train, 4), n_samples=n_total,
                            metrics=dict(
                                model=_agg(acc["model"]), zero=_agg(acc["zero"]),
                                last_prev=_agg(acc["last_prev"]),
                                world_err_mm=(round(float(np.mean(acc["w"])), 3) if acc["w"] else None),
                                world_err_zero_mm=(round(float(np.mean(acc["w0"])), 3) if acc["w0"] else None),
                                world_err_last_prev_mm=(round(float(np.mean(acc["wl"])), 3) if acc["wl"] else None)),
                            by_ring={k: _agg(v) for k, v in by_ring.items()},
                            corr={s2: S[s2].corr_meta for s2 in ("R", "L")},
                            frames=S["R"].hist[-40:] + S["L"].hist[-40:],
                            jsonl=os.path.basename(JSONL))
                tmp = LIVE + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(live, f, ensure_ascii=False)
                os.replace(tmp, LIVE)
        except Exception as e:                                     # noqa: BLE001
            _log("loop err %s: %s" % (type(e).__name__, e))
            time.sleep(0.5)
        time.sleep(POLL)


if __name__ == "__main__":
    main()

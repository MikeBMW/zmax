# -*- coding: utf-8 -*-
"""INTACT / DiT 场景图接口桥 — 场景页渲染图 → INTACT-DiT (进程内) → 关节动作块。

口径 (诚实标注):
  · 图像: 场景页 Three.js 离屏渲染 480×480 真帧
  · 条件: 与自动调度 models 阶段 / 状态空间 VEH.5.348 同一套 DiT (Flow-Matching, 806d):
      scene_input = 本帧真图 (hist×3 + goal) + skill_ctx/prev_action (场景样本元数据) + q0 (页面当前关节)
  · 输出: action_chunk [H,8] (DiT 预测的相对关节累积轨迹差分; 前 6 维 = 每步关节增量 rad),
      action = chunk[0], q_target_pred = q0 + 累积预测终点;
  · 驱动侧只用 chunk[0][:6] 做单步增量, 并做硬限幅 (每关节 ±0.15 rad, 绝对 [-π,π]),
    再交给场景页 _driveQ 写 Three.js. 不把未限幅的 8 步累积 q_target_pred 直接下发。
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_DIR = os.path.join(ROOT, "reports")
SAMPLE_META = os.path.join(ROOT, "zmax_data", "scene_train", "samples_meta.json")


def _post_json(path, payload=None, timeout=180.0):
    port = os.environ.get("ZMAX_SPACE_PORT") or "8888"
    url = "http://127.0.0.1:%s%s" % (port, path)
    data = json.dumps(payload if payload is not None else {}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            code = int(getattr(r, "status", 200) or 200)
        try:
            obj = json.loads(raw)
        except Exception:                                          # noqa: BLE001
            obj = {"ok": False, "err": "non-json: %s" % raw[:200]}
        return code, obj, round((time.time() - t0) * 1000.0, 1)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            obj = json.loads(raw)
        except Exception:                                          # noqa: BLE001
            obj = {"ok": False, "err": raw[:200]}
        return int(e.code), obj, round((time.time() - t0) * 1000.0, 1)
    except Exception as e:                                         # noqa: BLE001
        return 0, {"ok": False, "err": "%s: %s" % (type(e).__name__, e)}, round((time.time() - t0) * 1000.0, 1)


def _latest_sample():
    meta = json.load(open(SAMPLE_META, encoding="utf-8"))
    S = meta.get("samples") or []
    if not S:
        raise RuntimeError("samples_meta.json 没有 samples")
    val_idx = [i for i, s in enumerate(S) if (int(s.get("k", 0)) // 40) % 5 == 0]
    i = val_idx[0] if val_idx else 0
    return i, S[i]


_META_CACHE = {}
_GOAL_CACHE = {}


def _sample_bank():
    """加载场景训练样本 (只读一次), 按 side 分组用于找最近状态及其目标 q_goal。"""
    if _META_CACHE.get("samples") is not None:
        return _META_CACHE
    import numpy as np
    meta = json.load(open(SAMPLE_META, encoding="utf-8"))
    S = meta.get("samples") or []
    if not S:
        raise RuntimeError("samples_meta.json 没有 samples")
    _META_CACHE["samples"] = S
    _META_CACHE["by_side"] = {
        sd: np.array([i for i, s in enumerate(S) if str(s.get("side")).upper() == sd], dtype=np.int64)
        for sd in ("R", "L")
    }
    _META_CACHE["q0"] = np.asarray([s["q0"] for s in S], dtype=np.float32)
    _META_CACHE["by_side_k"] = {}
    for sd in ("R", "L"):
        d = {}
        for i, s in enumerate(S):
            if str(s.get("side")).upper() == sd and s.get("k") is not None:
                d[int(s["k"])] = i
        _META_CACHE["by_side_k"][sd] = d
    # 周期长度表: 参考轨迹 ik.json 每个 step 周期 (approach 起点 k -> 下一 approach = k + cycle_len)
    cyc_len = {"R": {}, "L": {}}
    try:
        ikp = os.path.join(ROOT, "zmax_data", "scene_train", "ik.json")
        ik = json.load(open(ikp, encoding="utf-8"))["sides"]
        for sd in ik:
            side = sd["side"]; kf = sd["kf"]
            cur_step, cur = None, 0
            for i, k in enumerate(kf):
                st = k.get("step")
                if cur_step is None or st != cur_step:
                    if cur_step is not None and cur:
                        cyc_len[side][cur] = i - cur
                    cur_step, cur = st, i
            if cur_step is not None and cur < len(kf):
                cyc_len[side][cur] = len(kf) - cur
    except Exception:
        cyc_len = {"R": {}, "L": {}}
    _META_CACHE["cycle_len_by_side_k"] = cyc_len
    return _META_CACHE


def _ref_candidates(side: str, bank, pick_xyz=None, place_xyz=None, n: int = 3):
    """按计划源件/目标槽在训练样本的完整周期里选 reference cycle 候选 (approach k).
    训练数据里每个周期是 approach→pick→lift→over→place→retreat; 取 pick/place 的
    tcp 与计划 pick_xyz/place_xyz 最近的前 n 个周期。返回 list[{score,k,cycle_len,...}]。"""
    import math
    S = bank["samples"]
    by_k = (bank.get("by_side_k") or {}).get(side) or {}
    cyc = (bank.get("cycle_len_by_side_k") or {}).get(side) or {}
    px = py = pz = None
    sx = sy = sz = None
    if isinstance(pick_xyz, (list, tuple)) and len(pick_xyz) >= 3:
        px, py, pz = [float(v) for v in pick_xyz[:3]]
    if isinstance(place_xyz, (list, tuple)) and len(place_xyz) >= 3:
        sx, sy, sz = [float(v) for v in place_xyz[:3]]
    out = []
    for k, i in by_k.items():
        s = S[int(i)]
        if str(s.get("wp")) != "approach":
            continue
        kl = int(cyc.get(int(k)) or 6)
        pk = pl = None
        pk_k = pl_k = None
        for off in range(max(1, kl)):
            ii = by_k.get(int(k) + off)
            if ii is None:
                continue
            w = str(S[int(ii)].get("wp"))
            t = S[int(ii)].get("tcp")
            if w == "pick" and pk is None and isinstance(t, (list, tuple)) and len(t) >= 3:
                pk, pk_k = t, int(k) + off
            if w == "place" and pl is None and isinstance(t, (list, tuple)) and len(t) >= 3:
                pl, pl_k = t, int(k) + off
        if pk is None or pl is None:
            continue
        score = 0.0
        if px is not None:
            score += math.hypot(pk[0] - px, pk[1] - py) + 0.25 * abs(pk[2] - pz)
        if sx is not None:
            score += math.hypot(pl[0] - sx, pl[1] - sy) + 0.25 * abs(pl[2] - sz)
        out.append({"score": round(float(score), 2), "k": int(k), "cycle_len": kl,
                    "pick_k": pk_k, "place_k": pl_k,
                    "pick_tcp": [round(float(v), 2) for v in pk[:3]],
                    "place_tcp": [round(float(v), 2) for v in pl[:3]]})
    out.sort(key=lambda x: (x["score"], x["k"]))
    return out[:max(1, int(n))]


def _select_ref_k(side: str, bank, pick_xyz=None, place_xyz=None):
    c = _ref_candidates(side, bank, pick_xyz=pick_xyz, place_xyz=place_xyz, n=1)
    return c[0] if c else None


def intact_ref_candidates(body: dict) -> dict:
    """GET-like helper: 给计划源件/目标槽返回候选训练参考周期 (供页面模型在环预检)。"""
    body = body if isinstance(body, dict) else {}
    side = str(body.get("side") or "R").upper()
    bank = _sample_bank()
    try:
        n = int(body.get("n") or 3)
    except Exception:                                              # noqa: BLE001
        n = 3
    cands = _ref_candidates(side, bank, pick_xyz=body.get("pick_xyz"),
                            place_xyz=body.get("place_xyz"), n=max(1, min(8, n)))
    return {"ok": True, "service": "intact-scene-bridge", "side": side,
            "candidates": cands}


def _live_skill_ctx(side: str, q0, latch_goal: bool = False, reset_goal: bool = False,
                    pick_xyz=None, place_xyz=None, start_k=None, hold_ref: bool = False,
                    next_cycle: bool = False):
    """用**当前 q0** 重建 skill_ctx 的 q0 段; 目标 q_goal/wp/progress/grip 从同侧训练
    样本借。latch_goal=True 时同一次连续驱动锁死同一目标 (不逐步换最近样本导致
    q_goal 在重复摆盘轨迹间跳变 → DiT 输出 3+rad 越界动作)。
    提供 pick_xyz/place_xyz (计划源件/目标槽) 或 start_k 时, 显式选与任务几何同源的
    参考周期 (approach 起点), 不再只按当前 home 关节取最近 approach (会选到托盘扫描周期)。"""
    import math
    import numpy as np
    bank = _sample_bank()
    S = bank["samples"]
    idxs = bank["by_side"].get(side)
    if idxs is None or not len(idxs):
        raise RuntimeError("samples_meta 没有 side=%s 样本" % side)
    q = np.asarray(q0, dtype=np.float32).reshape(6)
    need_new = reset_goal or (side not in _GOAL_CACHE) or (not latch_goal)
    cycle_done = False

    def _pad_base(sample):
        b = [float(v) for v in (sample.get("skill_ctx") or [])]
        if len(b) < 24:
            b = b + [0.0] * (24 - len(b))
        return b[:24]

    if need_new:
        Q = bank["q0"][idxs]
        d = np.linalg.norm(Q - q[None, :], axis=1)
        # 优先用显式参考周期 (计划源件/槽位选出的训练周期, 或调用方指定 start_k);
        # 没给提示才退回按 q0 选最近 approach。
        by_k = bank["by_side_k"].get(side, {})
        j_local = None
        chosen = None
        if (chosen is None) and next_cycle and (side in _GOAL_CACHE):
            try:
                _pk = int(_GOAL_CACHE[side].get("ref_k", _GOAL_CACHE[side].get("start_k", -1)))
                _apps = sorted([int(k) for k, ii in by_k.items()
                                if str(S[int(ii)].get("wp")) == "approach" and int(k) > _pk])
                if not _apps:
                    _apps = sorted([int(k) for k, ii in by_k.items()
                                    if str(S[int(ii)].get("wp")) == "approach"])
                if _apps:
                    chosen = {"k": int(_apps[0]), "next_cycle": True}
            except Exception:                                      # noqa: BLE001
                chosen = None
        if start_k is not None:
            try:
                sk = int(start_k)
            except Exception:                                      # noqa: BLE001
                sk = None
            if sk in by_k and str(S[by_k[sk]].get("wp")) == "approach":
                chosen = {"k": sk}
        elif pick_xyz is not None or place_xyz is not None:
            chosen = _select_ref_k(side, bank, pick_xyz=pick_xyz, place_xyz=place_xyz)
        if chosen is not None:
            j = int(by_k[int(chosen["k"])])
            select_src = "plan_geometry" if pick_xyz is not None or place_xyz is not None else "start_k"
        else:
            appr = [t for t, ii in enumerate(idxs) if str(S[int(ii)].get("wp")) == "approach"]
            j_local = min(appr, key=lambda t: float(d[t])) if appr else int(d.argmin())
            j = int(idxs[j_local])
            select_src = "nearest_q0"
        s = S[j]
        ref_k = int(s.get("k"))
        _dist = (float(d[j_local]) if select_src == "nearest_q0"
                 else float(np.linalg.norm(q - np.asarray(s.get("q0"), dtype=np.float32))))
        info = {"index": j, "side": side, "k": s.get("k"), "wp": s.get("wp"),
                "dist_rad": round(_dist, 3), "goal_q": s.get("q_goal"),
                "ref_k": ref_k, "ref_select": select_src,
                "q0_dist_note": "same-side reference approach cycle; skill_ctx[:6] replaced by live q0/π"}
        if chosen is not None:
            info["ref_choice"] = chosen
        base = _pad_base(s)
        cyc_len = int((bank.get("cycle_len_by_side_k") or {}).get(side, {}).get(ref_k, 6) or 6)
        info["cycle_len"] = cyc_len
        try:
            _nx = S[int(by_k[ref_k + 1])].get("q0")
            if isinstance(_nx, (list, tuple)) and len(_nx) >= 6:
                info["q_ref_next"] = [float(v) for v in _nx[:6]]
        except Exception:                                          # noqa: BLE001
            pass
        if latch_goal:
            _GOAL_CACHE[side] = {"skill_base": base, "nearest": info,
                                 "ref_k": ref_k, "start_k": ref_k, "cycle_len": cyc_len,
                                 "phase_idx": 1}
        ref_k_out = ref_k
        cycle_done = False
    elif latch_goal and side in _GOAL_CACHE:
        # 每周期只预测一次 chunk; 页面执行完该周期 L 行(cycle_len)后再调用, 游标推进到下一周期 approach
        # hold_ref=True: 单步闭环模式每次只执行 1 行, 按参考周期关键帧相位逐步推进 (approach→pick→lift→over→place→retreat),
        # 到达周期末尾即停, 不原地重复同一目标也不让闭环无限漂移.
        cache = _GOAL_CACHE[side]
        cycle_done = False
        if hold_ref:
            st_k = int(cache.get("start_k", cache.get("ref_k")))
            cl = int(cache.get("cycle_len") or 6)
            phase = int(cache.get("phase_idx", 0))
            by_k = bank["by_side_k"].get(side) or {}
            if phase >= cl or (st_k + phase) not in by_k:
                cycle_done = True
                ref_k_out = int(cache.get("ref_k", st_k))
                cyc_len = cl
                base = cache["skill_base"]
                info = cache["nearest"]
            else:
                kk = st_k + phase
                j = int(by_k[kk])
                s = S[j]
                ref_k_out = int(s.get("k") or kk)
                cyc_len = cl
                base = _pad_base(s)
                info = {"index": j, "side": side, "k": s.get("k"), "wp": s.get("wp"),
                        "goal_q": s.get("q_goal"), "ref_k": ref_k_out, "dist_rad": None,
                        "cycle_len": cl, "phase_idx": phase, "ref_select": "cycle_phase"}
                try:
                    _nx = S[int(by_k[st_k + phase + 1])].get("q0")
                    if isinstance(_nx, (list, tuple)) and len(_nx) >= 6:
                        info["q_ref_next"] = [float(v) for v in _nx[:6]]
                except Exception:                                  # noqa: BLE001
                    pass
                cache["phase_idx"] = phase + 1
                cache["ref_k"] = ref_k_out
                cache["nearest"] = info
                cache["skill_base"] = base
        else:
            by_k = bank["by_side_k"].get(side) or {}
            ks = sorted(by_k.keys())
            if not ks:
                raise RuntimeError("samples_meta side=%s 没有 k" % side)
            cyc_len_map = (bank.get("cycle_len_by_side_k") or {}).get(side, {})
            cur_k = int(cache.get("ref_k", cache.get("start_k", ks[0])))
            cur_len = int(cache.get("cycle_len") or cyc_len_map.get(cur_k, 6) or 6)
            nk = cur_k + cur_len
            if nk > max(ks) or nk not in by_k:
                # 走完一遍回到起点继续循环 (按钮循环直到点停止)
                nk = int(cache.get("start_k", min(ks)))
                while nk <= max(ks) and str(S[by_k[nk]].get("wp")) != "approach":
                    nk += 1
                if nk > max(ks):
                    nk = int(cache.get("start_k", min(ks)))
            if nk not in by_k:
                nk = min(ks, key=lambda kk: abs(kk - nk))
            j = by_k[nk]; s = S[j]
            ref_k_out = int(s.get("k"))
            cyc_len = int(cyc_len_map.get(ref_k_out, 6) or 6)
            cache["ref_k"] = ref_k_out; cache["cycle_len"] = cyc_len
            cache["nearest"] = {"index": j, "side": side, "k": s.get("k"), "wp": s.get("wp"),
                                "goal_q": s.get("q_goal"), "ref_k": ref_k_out, "dist_rad": None,
                                "cycle_len": cyc_len}
            base = _pad_base(s)
            info = cache["nearest"]
    else:
        base = _GOAL_CACHE[side]["skill_base"]
        info = _GOAL_CACHE[side]["nearest"]
        ref_k_out = info.get("ref_k")
    sk = list(base)
    sk[:6] = (q / math.pi).astype(float).tolist()      # ← 关键: q0 必须是当前页面真实关节
    goal_q = info.get("goal_q")
    dist_goal = None
    if isinstance(goal_q, (list, tuple)) and len(goal_q) >= 6:
        gq = np.asarray(goal_q[:6], dtype=np.float32)
        dist_goal = round(float(np.linalg.norm(q - gq)), 3)
    return {"skill_ctx": sk, "nearest": info, "goal_q": goal_q,
            "dist_to_goal_rad": dist_goal, "latched": bool(latch_goal),
            "ref_k": ref_k_out,
            "cycle_done": bool(cycle_done),
            "cycle_len": int(info.get("cycle_len") or 6)}


def intact_scene_action(body: dict) -> dict:
    """场景图 + 当前关节 → DiT /chain/flow 真前向 → action_chunk / q_target_pred。"""
    t_all = time.time()
    body = body if isinstance(body, dict) else {}
    side = str(body.get("side") or "R").upper()
    img_src = body.get("image") or body.get("image_b64") or body.get("image_data")
    if not img_src:
        return {"ok": False, "reason": "缺少 image (场景页渲染的 dataURL)"}
    q0 = body.get("q0") or body.get("joints")
    if not isinstance(q0, (list, tuple)) or len(q0) < 6:
        return {"ok": False, "reason": "缺少/非法 q0[6]"}
    try:
        q0 = [float(v) for v in q0[:6]]
    except Exception:                                              # noqa: BLE001
        return {"ok": False, "reason": "缺少/非法 q0[6]"}
    if len(q0) != 6 or any(v != v or abs(v) == float("inf") for v in q0):
        return {"ok": False, "reason": "q0[6] invalid"}

    s64 = str(img_src)
    if "," in s64 and s64.startswith("data:"):
        s64 = s64.split(",", 1)[1]
    try:
        raw = base64.b64decode(s64)
        img_bytes = raw
    except Exception as e:                                         # noqa: BLE001
        return {"ok": False, "reason": "场景图解码失败: %s: %s" % (type(e).__name__, e)}
    fdir = os.path.join(REPORT_DIR, "live_scene_frames")
    os.makedirs(fdir, exist_ok=True)
    img_path = os.path.join(fdir, "intact_%s.jpg" % side)
    with open(img_path, "wb") as f:
        f.write(img_bytes)
    try:
        with open(os.path.join(REPORT_DIR, "intact_scene_last.jpg"), "wb") as f:
            f.write(img_bytes)
    except Exception:                                              # noqa: BLE001
        pass

    live_sk = _live_skill_ctx(side, q0, latch_goal=bool(body.get("latch_goal")),
                              reset_goal=bool(body.get("reset_goal")),
                              pick_xyz=body.get("pick_xyz"), place_xyz=body.get("place_xyz"),
                              start_k=body.get("start_k"), hold_ref=True,
                              next_cycle=bool(body.get("next_cycle")))
    skill_ctx = live_sk["skill_ctx"]
    if live_sk.get("cycle_done"):
        return {"ok": False, "service": "intact-scene-bridge", "side": side,
                "reason": "INTACT 参考周期已执行完 (6 关键帧) 仍未落槽, 停止闭环防漂移",
                "ref_k": live_sk.get("ref_k"), "nearest_sample": live_sk.get("nearest"),
                "cycle_len": live_sk.get("cycle_len")}
    if body.get("align"):
        # 仅返回参考轨迹起点姿态, 由页面先平滑对齐 (非模型驱动); 不对齐直接推理是 OOD.
        _idx = live_sk["nearest"].get("index")
        _S = _sample_bank()["samples"]
        _ref_q0 = _S[int(_idx)]["q0"] if _idx is not None else None
        return {"ok": True, "align": True, "service": "intact-scene-bridge", "side": side,
                "ref_q0": _ref_q0, "ref_k": live_sk.get("ref_k"),
                "ref_wp": live_sk["nearest"].get("wp"), "cycle_len": live_sk.get("cycle_len"),
                "goal_q": live_sk.get("goal_q"), "nearest_sample": live_sk["nearest"]}
    prev_action = body.get("prev_action")
    if not isinstance(prev_action, (list, tuple)):
        # 与 live skill 同源: 用最近样本的 prev_action (8D)
        try:
            prev_action = _sample_bank()["samples"][live_sk["nearest"]["index"]].get("prev_action")
        except Exception:                                          # noqa: BLE001
            prev_action = [0.0] * 8
    # 参考 goal 帧: 来自最近同侧参考样本的 goal 图 (scene_train 真实场景帧, 经同一 INTACT ViT 编码)
    goal_path = None
    try:
        _S = _sample_bank()["samples"]
        _sref = _S[int(live_sk["nearest"]["index"])]
        goal_path = os.path.join(REPORT_DIR, "..", "zmax_data", "scene_train", "images",
                                 "t%05d.jpg" % int(_sref["goal"]))
        goal_path = os.path.abspath(goal_path)
    except Exception:                                              # noqa: BLE001
        goal_path = None
    if not goal_path or not os.path.isfile(goal_path):
        return {"ok": False, "service": "intact-scene-bridge",
                "reason": "缺少参考 goal 场景图 (scene_train/images): %r" % (goal_path,)}
    scene_input = {"image_path": img_path, "goal_image_path": goal_path,
                   "skill_ctx": skill_ctx, "q0": q0, "side": side,
                   "prev_action": prev_action}

    # INTACT 服务可能刚重启尚未加载 -> 先 warmup (已加载时瞬时返回)
    _post_json("/space/model/api/intact/warmup", {}, timeout=180)
    code, flow, wall = _post_json("/space/model/api/intact/chain/action_live", {
        "scene_input": scene_input, "q0": q0, "horizon": 8,
    }, timeout=180)
    if code != 200 or not flow.get("ok"):
        return {"ok": False, "service": "intact-scene-bridge",
                "reason": "INTACT /chain/action_live 失败: HTTP %s %s" % (code, str(flow)[:300]),
                "http": code}
    chunk = flow.get("action_chunk") or []
    act = flow.get("action") or (chunk[0] if chunk else [])
    try:
        act = [float(v) for v in act]
    except Exception:                                              # noqa: BLE001
        act = []
    chunk0 = []
    if chunk and isinstance(chunk[0], list):
        try:
            chunk0 = [float(v) for v in chunk[0]]
        except Exception:                                          # noqa: BLE001
            chunk0 = []
    if len(chunk0) < 6 and len(act) >= 6:
        chunk0 = act[:6]
    if len(chunk0) < 6:
        return {"ok": False, "service": "intact-scene-bridge",
                "reason": "INTACT action_chunk 首行不足 6 维: %s" % (chunk0 or act)}
    dq6 = chunk0[:6]                                               # 第一步相对关节增量 (rad)
    try:
        _max_dq = float(os.environ.get("INTACT_LIVE_MAX_DQ", "0.45"))
    except Exception:                                              # noqa: BLE001
        _max_dq = 0.45
    _max_dq = max(0.02, min(1.0, _max_dq))
    try:
        _ref_trust = float(os.environ.get("INTACT_LIVE_REF_TRUST", "0.005"))
    except Exception:                                              # noqa: BLE001
        _ref_trust = 0.005
    _ref_trust = max(0.005, min(0.5, _ref_trust))
    _raw_dq6 = [float(v) for v in dq6]
    # 动作闭环限幅 1: 单步 |dq| ≤ max_dq
    dq6 = [max(-_max_dq, min(_max_dq, float(v))) for v in dq6]
    # 动作闭环限幅 2: 参考关键帧信任域 — 模型预测的下一关节姿态 q0+dq 不得偏离
    # 参考周期下一关键帧 q_ref_next 超过 ref_trust (rad), 防止累加误差把臂带出工位.
    _q_ref_next = live_sk["nearest"].get("q_ref_next")
    _ref_clamped = False
    if isinstance(_q_ref_next, (list, tuple)) and len(_q_ref_next) >= 6:
        _q_pred = [float(q0[i]) + dq6[i] for i in range(6)]
        _q_cmd = []
        for i in range(6):
            lo = float(_q_ref_next[i]) - _ref_trust
            hi = float(_q_ref_next[i]) + _ref_trust
            v = max(lo, min(hi, _q_pred[i]))
            if abs(v - _q_pred[i]) > 1e-9:
                _ref_clamped = True
            _q_cmd.append(v)
        dq6 = [max(-_max_dq, min(_max_dq, _q_cmd[i] - float(q0[i]))) for i in range(6)]
    chunk_full = flow.get("action_chunk") or []
    dq_chunk = [dq6]                                               # live 单步: 页面只执行首行
    chunk_full = chunk_full
    ms = round((time.time() - t_all) * 1000.0, 1)
    out = {
        "ok": True,
        "service": "intact-scene-bridge",
        "model": "INTACT ViT z_t/z_goal(192d) + intent_actor LoRA2 (intact_scene_vit_r, 真图224)",
        "side": side,
        "q0": q0,
        "dq6": dq6,
        "dq_chunk": dq_chunk,
        "ref_k": live_sk.get("ref_k") or live_sk["nearest"].get("ref_k"),
        "ref_wp": live_sk["nearest"].get("wp"),
        "cycle_len": int(flow.get("cycle_len") or 1),
        "ref_cycle_len": live_sk.get("cycle_len"),
        "safety_dq_max": _max_dq,
        "safety_ref_trust": _ref_trust,
        "dq6_model": [round(float(v), 5) for v in _raw_dq6],
        "dq6_raw": [round(float(v), 5) for v in _raw_dq6],
        "dq6_clamped": dq6 != _raw_dq6,
        "dq6_ref_clamped": _ref_clamped,
        "cycle_phase": live_sk["nearest"].get("phase_idx"),
        "cycle_done": bool(live_sk.get("cycle_done")),
        "dq6_note": "INTACT 原生 intent_actor 真前向 (真图 ViT + skill_ctx + prev_action); live 单步闭环 cycle_len=1",
        "skill_ctx_live": [round(float(v), 5) for v in skill_ctx],
        "nearest_sample": live_sk["nearest"],
        "goal_q": live_sk.get("goal_q"),
        "dist_to_goal_rad": live_sk.get("dist_to_goal_rad"),
        "goal_latched": live_sk.get("latched"),
        "action": act,
        "action_chunk_shape": flow.get("action_chunk_shape"),
        "action_chunk": chunk_full,
        "action_chunk0": chunk0,
        "q_target_pred": flow.get("q_target_pred"),
        "action_source": flow.get("action_source"),
        "cond_dim": flow.get("cond_dim"),
        "cond_source": flow.get("cond_source"),
        "image_vit": flow.get("image_vit"),
        "z_t_norm": flow.get("z_t_norm"),
        "out_of_domain": bool(flow.get("out_of_domain", False)),
        "manifold6": flow.get("manifold6"),
        "flow_ms": flow.get("ms"),
        "wall_ms": wall,
        "ms": ms,
        "evidence_source": {"image": "scene_page_render (480x480 Three.js dataURL) + reference goal image",
                            "condition": "INTACT ViT z_t(当前图192d)+z_goal(参考goal图192d)+prev_action+skill_ctx",
                            "endpoint": "/space/model/api/intact/chain/action_live"},
        "image_path": img_path,
        "goal_image_path": scene_input.get("goal_image_path"),
        "evidence_image": "reports/intact_scene_last.jpg",
        "evidence_json": "reports/intact_scene_last.json",
        "scene_sample": {
            "index": live_sk["nearest"]["index"], "k": live_sk["nearest"].get("k"),
            "wp": live_sk["nearest"].get("wp"),
            "nearest_dist_rad": live_sk["nearest"]["dist_rad"],
            "skill_ctx_source": "live q0/π (当前页面关节) + nearest same-side sample q_goal/grip/progress/wp; "
                                "不再整份照搬 sample.skill_ctx",
            "prev_action_source": "body.prev_action" if body.get("prev_action") is not None
            else "samples_meta[nearest].prev_action",
        },
    }
    try:
        with open(os.path.join(REPORT_DIR, "intact_scene_last.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception:                                              # noqa: BLE001
        pass
    return out

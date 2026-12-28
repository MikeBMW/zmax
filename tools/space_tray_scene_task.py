#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/tray/scene 动作序列 (老倪 2026-12-12):
    动作 1  顶视相机扫描桌面 → 给每只方盘/料盘定位 + 编号
    动作 2+ 双臂分区同时作业: 把「方盘」里的绿色光模块逐个摆进「桌上的 tray 盘」
            每件: 吸住 → 抬 50mm 到安全高度 → 移到 tray 上方 → 下降 → 摆盘 → 抬起
    约束:
      · 左右手不交叉: 右臂只碰 y<台心 的方盘 + y 小侧的 tray, 左臂只碰另一侧 (沿用 _side_plan 的分区)
      · 不碰桌子 / 不从桌下绕: 每个 waypoint 都是「上方 50mm → 垂直下降 → 垂直抬起」,
        水平位移只发生在 z = 槽面+50 的安全层, 没有任何 z 低于槽面的过渡点
      · 真值复用: 位姿和条数与 /space/tray/scene/plan.json 完全同源 (同一次 _side_plan),
        这里只截取每侧前 N 个「上料」件并重新编号, 不另造几何
"""
import glob
import json
import math
import os

import space_tray_scene_page as _P
import space_place_precision as _PREC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "zmax_data", "space_tray_scene_task_ik.json")

N_MOD = 24         # 每侧搬几件 = 桌面两只方盘全空 (12+12) → 摆进本侧 tray 前 24 槽; ×6 播放约 40s
TOOL_LEN = 86.6    # 法兰端面 → 工件中心 = EOAT 81.6 (法兰→吸嘴端面) + 5 (半模块厚)
                   #   吸嘴端面正好落在模块上表面 (不压进模块), 抬升/摆盘都按这个基准
UP_MM = 50.0       # 安全抬升高度
GAP_PAN = getattr(_P, "GAP_PAN", 2.0)   # 方盘内件间距 (真源在页面)

# 每航点目标位姿的姿态约定 (与 URDF 的 R=Rz(yaw)Ry(pitch)Rx(roll) 一致):
#   tool frame: z=吸嘴轴 (指向末端, 目标竖直向下 [0,0,-1]); x=基座 +X 随 yaw 旋转
#   竖直向下、yaw=0 → rpy_deg=[180,0,0] (即绕基座 X 轴翻 180°, z 轴朝 -Z)
TARGET_TOOL_AXIS = [0.0, 0.0, -1.0]


def _attach_wp_pose(wps, yaw_deg=0.0):
    """给每个 waypoint 补齐目标位姿角度字段 (target orientation; 位置 xyz 保持原样)."""
    y = float(yaw_deg or 0.0)
    yr = math.radians(y)
    rpy = [180.0, 0.0, round(y, 3)]
    quat = [0.0, round(math.cos(yr / 2.0), 6), round(math.sin(yr / 2.0), 6), 0.0]  # w,x,y,z
    for w in wps:
        w["rpy_deg"] = list(rpy)              # [roll,pitch,yaw] (deg, URDF RPY)
        w["quat_wxyz"] = list(quat)           # 四元数 w,x,y,z
        w["tool_axis"] = list(TARGET_TOOL_AXIS)
        w["yaw_deg"] = round(y, 3)
    return wps


def _source_pans(d):
    """当前源方盘: 有后灰桌中间两盘(table_gray)只用它们; 旧标准场景退回黄桌 table"""
    sp = (d.get("pan", {}).get("stack_pos") or [])
    gray = [s for s in sp if s.get("on") == "table_gray"]
    return gray if gray else [s for s in sp if s.get("on") == "table"]


def _table_pan_ids(d):
    """源方盘的真 id ← 按坐标匹配, 供页面按盘的实时位姿摆模块"""
    m = {}
    for s in _source_pans(d):
        m[tuple(round(float(v), 1) for v in s["xyz"])] = s["id"]
    return m



def _occ_set(hx):
    """30 位掩码 (位序 = r*10+c) → {(r,c)}; 空/非法 → 空集"""
    try:
        v = int(str(hx or "").strip() or "0", 16)
    except Exception:                                                   # noqa: BLE001
        v = 0
    return {(i // 10, i % 10) for i in range(30) if (v >> i) & 1}


def _nn_order(pool):
    """摆盘顺序: 先做 x 最小的件, 之后每步挑「件源离上一个落点最近」的那件 (少来回跑)"""
    rest = list(pool)
    out, cur = [], None
    while rest:
        if cur is None:
            j = min(range(len(rest)), key=lambda i: rest[i]["mod"]["xyz"][0])
        else:
            j = min(range(len(rest)),
                    key=lambda i: (rest[i]["mod"]["xyz"][0] - cur[0]) ** 2 + (rest[i]["mod"]["xyz"][1] - cur[1]) ** 2)
        o = rest.pop(j)
        out.append(o)
        cur = o["slot"]["xyz"]
    return out


def task_plan(n=None, occ=None):
    n = int(n or N_MOD)
    pl = _P.plan_payload()
    if not pl.get("ok"):
        return pl
    d = _P.scene_payload()
    tabby = _table_pan_ids(d)

    # 编号口径: 先按「侧」再按 x 排, D1..D4 (右臂侧两个先编), T1/T2 同理
    pans = []
    for st in _source_pans(d):
        pans.append({"id": st["id"], "xyz": st["xyz"],
                     "side": "R" if st["xyz"][1] < d["table"]["pos_mm"][1] else "L"})
    pans.sort(key=lambda o: (0 if o["side"] == "R" else 1, o["xyz"][0]))
    for i, o in enumerate(pans, 1):
        o["no"] = i
        o["label"] = "D%d" % i
    lbl_by_id = {o["id"]: o["label"] for o in pans}

    occ = occ or {}
    sides = []
    for sp in pl["sides"]:
        side = sp.get("side") or sp.get("arm")
        busy = occ.get(side) or set()
        # 候选件: 本侧 load 件里「目标槽还空着」的; 先按就近顺序, 再取前 n 件
        cand = [s for s in sp["steps"]
                if s.get("kind") == "mod" and s.get("phase") == "load"
                and tuple(s["slot"]["rc"]) not in busy]
        cand = _nn_order(cand) if cand else []
        mods = cand[:n]
        steps = []
        for i, src in enumerate(mods, 1):
            s = dict(src)
            s["i"] = i
            key = tuple(round(float(v), 1) for v in s["pan_xyz"])
            if key in tabby:                       # 换成真盘 id, 页面才能跟踪盘的实时位姿
                s["pan_id"] = tabby[key]
            s["pan_label"] = lbl_by_id.get(s["pan_id"], "D?")
            s["tray_label"] = "T%d" % (1 if side == "R" else 2)
            # 末端执行器全长 81.6 (法兰 → 吸嘴端面): 规划点给的是「抓取点」, IK 需要「法兰位置」⇒ wps 整体 +TOOL_LEN
            s["wps"] = _attach_wp_pose([dict(w, xyz=[w["xyz"][0], w["xyz"][1], round(w["xyz"][2] + TOOL_LEN, 2)]) for w in s["wps"]])
            s["what"] = "%s 槽%d → %s [r%dc%d] 吸住·抬50·移·降·摆" % (
                s["pan_label"], s["k"] + 1, s["tray_label"],
                int(((d.get("tray") or {}).get("spec") or {}).get("nX", 3)) - s["slot"]["rc"][0],
                s["slot"]["rc"][1] + 1)   # r1 = x 最大那排 (最靠观察者)
            # 安全自检: 抬升段必须正好 +50, 水平段不许低于槽面+50
            wz = [w["xyz"][2] for w in s["wps"]]
            s["safe_ok"] = bool(abs((wz[2] - wz[1]) - UP_MM) < 0.6 and abs((wz[3] - wz[4]) - UP_MM) < 0.6
                                and min(wz) >= min(s["mod"]["xyz"][2], s["slot"]["xyz"][2]) - 0.01)
            steps.append(s)
        sides.append({"side": side, "arm": side, "steps": steps, "n": len(steps), "tool_len": TOOL_LEN})

    # 顶视相机要"看到"的料盘清单
    trays = []
    for st in (d.get("tray", {}).get("stacks") or []):
        trays.append({"id": st["ids"][0], "xyz": st["xyz"][0], "side": st["side"],
                      "label": "T%d" % (1 if st["side"] == "R" else 2), "slots": 30})
    trays.sort(key=lambda o: 0 if o["side"] == "R" else 1)

    nmod = sum(s["n"] for s in sides)
    return {"ok": True, "unit": "mm", "up_mm": UP_MM, "tool_len": TOOL_LEN, "n_mod": nmod,
            "pose_convention": {"frame": "base_link", "xyz": "mm (tool1/TCP 目标点)",
                                "rpy_deg": "URDF R=Rz(yaw)Ry(pitch)Rx(roll); 目标吸嘴轴 tool_axis=[0,0,-1] 竖直向下, yaw 默认0",
                                "quat_wxyz": "[w,x,y,z] 与 rpy_deg 等价", "source": "wps[].rpy_deg/quat_wxyz/tool_axis"},
            "n": max(s["n"] for s in sides),
            "sides": sides, "pans": pans, "trays": trays,
            "scan": {"cam": "顶视相机 (space/topcam SPEC: 立柱 φ140×h328 @ x=0,y=+250, 俯 35°)",
                     "found": len(pans), "trays": len(trays)},
            "task": "顶视相机扫描定位编号 → 双臂分区同时把方盘里的绿色光模块摆进桌上的 tray 盘",
            "note": ("右臂只在 y<台心 一侧作业, 左臂在另一侧, 两臂不交叉; 每件 吸住→抬 50mm→水平转移→下降→摆盘;"
                     " 全程水平位移只发生在槽面 +50mm 安全层, 不碰桌、不从桌下绕"),
            "safe_all": all(s["safe_ok"] for sp in sides for s in sp["steps"]),
            "occ": {k: sorted(list(v)) for k, v in (occ or {}).items()},
            "note_occ": "已占槽由页面视觉检查给出 (30 位掩码), 只往空槽摆; 顺序 = 就近 (件源离上一落点最近)",
            "src": "space_tray_scene_page.plan_payload() 的 load 件 (同一次规划, 未另造几何)"}


def _ik_pose_bytes(b):
    """给旧版 task_ik 缓存补齐 6D 姿态字段 (只从已有 q 用 FK 重算姿态, 不重解 IK)。"""
    try:
        out = json.loads(b.decode("utf-8") if isinstance(b, (bytes, bytearray)) else str(b))
        if not isinstance(out, dict) or not out.get("ok"):
            return b
        import space_tray_scene_ik as _IK
        d = _P.scene_payload()
        urdf, arms = d["urdf"], d["arms"]["arms"]
        changed = False
        for side in out.get("sides") or []:
            sd = side.get("side") or side.get("arm")
            base = tuple((arms.get(sd) or {}).get("base_mm") or (0.0, 0.0, 0.0))
            for kf in side.get("kf") or []:
                if kf.get("rpy_deg") is not None and kf.get("quat_wxyz") is not None:
                    continue
                q = kf.get("q") or []
                if len(q) < 6:
                    continue
                pose = _IK.tcp_pose6d(urdf, q, base)
                kf["rpy_deg"] = pose.get("rpy_deg")
                kf["quat_wxyz"] = pose.get("quat_wxyz")
                kf["tool_axis"] = pose.get("tool_axis")
                kf["tcp_xyz_mm"] = pose.get("xyz_mm")
                changed = True
        if not changed:
            return b
        return json.dumps(out, ensure_ascii=False).encode("utf-8")
    except Exception:                                              # noqa: BLE001
        return b


def _task_ik_cached():
    """任务序列的双臂 IK 预解 (缓存; 页面直接播)"""
    try:
        import space_tray_scene_ik as _IK
        srcs = [os.path.abspath(__file__), os.path.abspath(_P.__file__), os.path.abspath(_IK.__file__)]
        if os.path.exists(CACHE):          # 有缓存就发, 不在请求里现解 (否则页面卡几分钟)
            return _ik_pose_bytes(open(CACHE, "rb").read())
        pl = task_plan()
        d = _P.scene_payload()
        r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
        r["ok"] = True
        r["n"] = sum(len(s["kf"]) for s in r["sides"])
        b = json.dumps(r, ensure_ascii=False).encode("utf-8")
        try:
            os.makedirs(os.path.dirname(CACHE), exist_ok=True)
            open(CACHE, "wb").write(b)
        except Exception:                                          # noqa: BLE001
            pass
        return b
    except Exception as e:                                         # noqa: BLE001
        return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")


def _parse_q(occ, n):
    """occ='R:3f,L:0' / n='18,24' → (occ_dict, nR, nL)"""
    o = {}
    for part in str(occ or "").split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            k = k.strip().upper()
            if k in ("R", "L"):
                o[k] = _occ_set(v)
    ns = [x.strip() for x in str(n or "").split(",") if x.strip()]
    try:
        nR = int(ns[0]) if len(ns) > 0 else N_MOD
        nL = int(ns[1]) if len(ns) > 1 else nR
    except Exception:                                                  # noqa: BLE001
        nR = nL = N_MOD
    return o, max(0, nR), max(0, nL)


def _slot_xyz(txyz, rc, ts, mH=10.0):
    """tray 槽位世界坐标 (与页面 traySlotWorld 同式; 桌面盘 rz=0)
    z = 盘心 + 盘厚/2 + 半模块高  ⇒ 件坐在盘面上 (旧写法 +1.0 会把件埋进 10mm 底板里, 画面看不见)"""
    mX, mY, gap, nX, nY = ts["mX"], ts["mY"], ts["gap"], ts["nX"], ts["nY"]
    spanX, spanY = nX * mX + (nX - 1) * gap, nY * mY + (nY - 1) * gap
    lx = -spanX / 2 + mX / 2 + rc[0] * (mX + gap)
    ly = -spanY / 2 + mY / 2 + rc[1] * (mY + gap)
    T = float(ts.get("T", 10) or 10)
    return [round(txyz[0] + lx, 2), round(txyz[1] + ly, 2), round(txyz[2] + T / 2.0 - mH / 2.0, 2)]


def _pan_mod_xyz(pxyz, k, ps):
    """方盘第 k 件世界坐标 (桌面方盘 rz=90°, 沿 y 排; 与页面 panSlotWorld 同式)"""
    mW, mH, H = ps["modW"], ps["modH"], ps["H"]
    n, pt = 12, mW + GAP_PAN
    lx = -n * pt / 2 + mW / 2 + k * pt
    return [round(pxyz[0], 2), round(pxyz[1] + lx, 2), round(pxyz[2] + H / 2 - mH / 2 - 4.0, 2)]


def _snake(free):
    """摆盘顺序: 沿 tray 长轴蛇形 (r0 正扫 → r1 反扫 → r2 正扫), 少空跑"""
    rows = {}
    for r, c in free:
        rows.setdefault(r, []).append(c)
    out = []
    # r 大 (x 大 = 最靠观察者那排) 先填; 蛇形按"第几排"交替, 与 r 的奇偶无关
    for idx, r in enumerate(sorted(rows, reverse=True)):
        cs = sorted(rows[r], reverse=(idx % 2 == 1))
        out += [(r, c) for c in cs]
    return out


def _parse_src(src):
    """'id@盘:k' 或 'id@盘:k@x,y,z'(视觉实测世界坐标) → [{'id','pan_id','k','xyz'}]"""
    out = []
    for part in str(src or "").split(";"):
        part = part.strip()
        if not part or "@" not in part:
            continue
        bits = part.split("@")
        mid = bits[0].strip()
        if len(bits) < 2 or ":" not in bits[1]:
            continue
        pid, k = bits[1].rsplit(":", 1)
        xyz = None
        if len(bits) >= 3:                      # 视觉给的实测位置: 就是「定位当前光模块」
            try:
                v = [float(x) for x in bits[2].split(",")[:3]]
                if len(v) == 3:
                    xyz = v
            except Exception:                                          # noqa: BLE001
                xyz = None
        try:
            out.append({"id": mid, "pan_id": pid.strip(), "k": int(k), "xyz": xyz})
        except Exception:                                              # noqa: BLE001
            continue
    return out


def task_plan2(occ="", n="", src="", limit=0, plabel="摆盘"):
    """摆盘: 只往「视觉检查判定为空」的 tray 槽摆, 槽序蛇形, 每槽挑离它最近的方盘件"""
    o, nR, nL = _parse_q(occ, n)
    seen = _parse_src(src)
    d = _P.scene_payload()
    ts, ps = d["tray"]["spec"], d["pan"]["spec"]
    tbl_y = d["table"]["pos_mm"][1]
    pans = []
    for stt in _source_pans(d):
        pans.append({"id": stt["id"], "xyz": stt["xyz"],
                     "side": "R" if stt["xyz"][1] < tbl_y else "L"})
    pans.sort(key=lambda q: (0 if q["side"] == "R" else 1, q["xyz"][0]))
    for i, q in enumerate(pans, 1):
        q["no"], q["label"] = i, "D%d" % i
    lbl = {q["id"]: q["label"] for q in pans}

    sides = []
    for side, cap in (("R", nR), ("L", nL)):
        st = [q for q in d["tray"]["stacks"] if q["side"] == side][0]
        tid, txyz = st["ids"][0], st["xyz"][0]
        label = "T%d" % (1 if side == "R" else 2)
        busy = o.get(side) or set()
        # 排号从「最靠近观察者/座位那一排」开始 (x 大的先填): rc[0]=nX-1 ⇒ x 最大 ⇒ r1
        free = [(r, c) for r in range(ts["nX"] - 1, -1, -1) for c in range(ts["nY"]) if (r, c) not in busy]
        seq = _snake(free)
        # 本侧两只桌面方盘 × 12 件 = 源件池
        pool = []
        by_id = {q["id"]: q for q in pans}
        if seen:                        # 页面视觉检查报的「此刻真在方盘里的件」
            for e in seen:
                q = by_id.get(e["pan_id"])
                if not q or q["side"] != side:
                    continue
                nominal = _pan_mod_xyz(q["xyz"], e["k"], ps)
                xyz = e.get("xyz") or nominal
                dlt = [round(xyz[i] - nominal[i], 2) for i in range(3)]
                pool.append({"pan": q, "k": e["k"], "xyz": xyz, "id": e["id"],
                             "measured": bool(e.get("xyz")), "delta": dlt})
        if not pool:
            for q in [x for x in pans if x["side"] == side]:
                for k in range(12):
                    pool.append({"pan": q, "k": k, "xyz": _pan_mod_xyz(q["xyz"], k, ps),
                                 "id": "%s_%s_%d" % (side.lower(), q["id"], k)})
        nmod = min(cap, len(seq), len(pool))
        if limit:
            nmod = min(nmod, int(limit))          # 补盘: 只补指定件数 (默认 6)
        steps, cur = [], None
        for i in range(nmod):
            rc = seq[i]
            sxyz = _slot_xyz(txyz, rc, ts, (d.get("module") or {}).get("H", 10.0))
            if cur is None:
                src = min(pool, key=lambda q: (q["xyz"][0] - sxyz[0]) ** 2 + (q["xyz"][1] - sxyz[1]) ** 2)
            else:                       # 每槽挑「离这个槽最近」的件 (臂不来回跑)
                src = min(pool, key=lambda q: (q["xyz"][0] - sxyz[0]) ** 2 + (q["xyz"][1] - sxyz[1]) ** 2)
            pool.remove(src)
            tgt = [sxyz[0], sxyz[1], sxyz[2]]
            up = UP_MM
            wps = [{"n": "approach", "xyz": [src["xyz"][0], src["xyz"][1], src["xyz"][2] + up], "grip": 0},
                   {"n": "pick",     "xyz": list(src["xyz"]),                                    "grip": 0},
                   {"n": "lift",     "xyz": [src["xyz"][0], src["xyz"][1], src["xyz"][2] + up], "grip": 1},
                   {"n": "over",     "xyz": [tgt[0], tgt[1], tgt[2] + up],                     "grip": 1},
                   {"n": "place",    "xyz": list(tgt),                                          "grip": 1},
                   {"n": "retreat",  "xyz": [tgt[0], tgt[1], tgt[2] + up],                     "grip": 0}]
            # 规划点给的是「抓取点」, IK 要「法兰位置」⇒ +TOOL_LEN; 同时补齐每航点目标姿态
            wps = _attach_wp_pose([dict(w, xyz=[w["xyz"][0], w["xyz"][1], round(w["xyz"][2] + TOOL_LEN, 2)]) for w in wps])
            wz = [w["xyz"][2] for w in wps]
            steps.append({
                "i": i + 1, "kind": "mod", "phase": "load", "mod_id": src["id"],
                "pi": 0, "k": src["k"], "pan_xyz": list(src["pan"]["xyz"]),
                "mod_measured": bool(src.get("measured")), "mod_delta": src.get("delta"),
                "pan_xyz_src": list(src["pan"]["xyz"]), "pan_id": src["pan"]["id"],
                "pan_label": lbl.get(src["pan"]["id"], "D?"), "tray_label": label,
                "mod": {"pan": [src["pan"]["xyz"][0], src["pan"]["xyz"][1]], "k": src["k"], "xyz": src["xyz"]},
                "slot": {"tray": 1, "id": tid, "rc": [rc[0], rc[1]], "xyz": sxyz},
                "wps": wps,
                # 精准放置层 (与安全通道解耦): 落槽目标附近的 SE(3)+yaw 误差/公差/限速/硬 veto
                "precision": _PREC.precision_block(sxyz, target_yaw_deg=0.0),
                "wp_layers": {"approach": "safety_corridor", "pick": "perception",
                              "lift": "safety_corridor", "over": "safety_corridor",
                              "place": "precision_place", "retreat": "safety_corridor"},
                "what": "%s 槽%d → %s [r%dc%d] 吸住·抬50·移·降·摆" % (
                    lbl.get(src["pan"]["id"], "D?"), src["k"] + 1, label,
                    ts["nX"] - rc[0], rc[1] + 1),          # r1 = x 最大那排 (最靠观察者)
                "safe_ok": bool(abs((wz[2] - wz[1]) - up) < 0.6 and abs((wz[3] - wz[4]) - up) < 0.6),
                "cur": cur,
            })
            cur = sxyz
        tr, prev = 0.0, None                       # 行程: 相邻 waypoint 直线距离累加
        for st_ in steps:
            for w in st_["wps"]:
                if prev is not None:
                    tr += ((w["xyz"][0] - prev[0]) ** 2 + (w["xyz"][1] - prev[1]) ** 2
                           + (w["xyz"][2] - prev[2]) ** 2) ** 0.5
                prev = w["xyz"]
        nwp = 6 * len(steps)
        t_s = round(tr / 300.0 + 0.24 * nwp, 2)    # 与页面播放同一口径: 300mm/s + 每 waypoint 240ms
        sides.append({"side": side, "arm": side, "steps": steps, "n": len(steps),
                      "travel_mm": round(tr, 1), "t_s": t_s, "n_waypoints": nwp,
                      "n_measured": sum(1 for st_ in steps if st_.get("mod_measured")),
                      "tool_len": TOOL_LEN, "busy": sorted(list(busy)), "free": len(seq), "label": label})

    trays = []
    for q in (d["tray"].get("stacks") or []):
        trays.append({"id": q["ids"][0], "xyz": q["xyz"][0], "side": q["side"],
                      "label": "T%d" % (1 if q["side"] == "R" else 2)})
    trays.sort(key=lambda q: 0 if q["side"] == "R" else 1)
    nmod = sum(sp["n"] for sp in sides)
    _pc = _PREC.config_public()
    rnd = {"label": plabel, "limit": limit,
           "precision_policy": {"layer": _pc["layer"], "model": _pc["model"],
                                 "gate_xy_mm": _pc["gate_xy_mm"], "gate_z_mm": _pc["gate_z_mm"],
                                 "gate_yaw_deg": _pc["gate_yaw_deg"],
                                 "rate_cap_xy_mm": _pc["rate_cap_xy_mm"],
                                 "rate_cap_z_mm": _pc["rate_cap_z_mm"],
                                 "rate_cap_yaw_deg": _pc["rate_cap_yaw_deg"],
                                 "soft_repulsion": False, "hard_veto_mm": _pc["hard_veto_mm"],
                                 "band_mm": _pc["band_mm"]},
           "n_mod": nmod, "steps_per_side": {sp["side"]: sp["n"] for sp in sides},
           "travel_mm": round(sum(sp["travel_mm"] for sp in sides), 1),
           "t_s": max([sp["t_s"] for sp in sides] or [0]),
           "n_measured": sum(sp["n_measured"] for sp in sides),
           "n_assumed": nmod - sum(sp["n_measured"] for sp in sides)}
    return {"ok": True, "unit": "mm", "round": rnd, "up_mm": UP_MM, "tool_len": TOOL_LEN, "n_mod": nmod,
            "pose_convention": {"frame": "base_link", "xyz": "mm (tool1/TCP 目标点)",
                                "rpy_deg": "URDF R=Rz(yaw)Ry(pitch)Rx(roll); 目标吸嘴轴 tool_axis=[0,0,-1] 竖直向下, yaw 默认0",
                                "quat_wxyz": "[w,x,y,z] 与 rpy_deg 等价", "source": "wps[].rpy_deg/quat_wxyz/tool_axis"},
            "n": max([sp["n"] for sp in sides] or [0]),
            "sides": sides, "pans": pans, "trays": trays,
            "task": plabel + ": 视觉检查托盘已占槽 → 只往空槽摆, 每槽挑最近的方盘件",
            "occ": {k: sorted([list(x) for x in v]) for k, v in (o or {}).items()},
            "note": ("已占槽由页面视觉检查给出 (30 位掩码), 不覆盖; 顺序 = 沿 tray 长轴蛇形; "
                     "每件 吸住→抬 50 →移→降→摆, 水平位移只在槽面 +50 安全层"),
            "safe_all": all(st_["safe_ok"] for sp in sides for st_ in sp["steps"]),
            "src": "scene_payload() 的 tray 槽位 + 桌面方盘 12 槽位 (与页面 panSlotWorld/traySlotWorld 同式)"}


def _alt_pick_row_window(pool, side, n):
    """从空槽 pool 里挑同一排连续 n 槽 (与页面 _pickRowWindow 同口径)."""
    rows = {}
    for s in pool:
        rows.setdefault(s["rc"][0], []).append(s)
    best = None
    for r in sorted(rows):
        arr = sorted(rows[r], key=lambda s: s["rc"][1])
        for j in range(0, len(arr) - n + 1):
            w = arr[j:j + n]
            if any(w[k]["rc"][1] != w[0]["rc"][1] + k for k in range(1, n)):
                continue
            score = w[0]["xyz"][1] + w[-1]["xyz"][1]
            if best is None or (score < best[0] if side == "R" else score > best[0]):
                best = (score, w)
    return best[1] if best else None


def _alt_alloc_single_tray(free_slots, srcR, srcL, r4, l4, capR=0, capL=0):
    """单 tray 左右臂空槽分配. capR/capL>0 时每侧一次多分 (单一吸盘按件数, ee4 按 4 件倍数),
    并给对方保留最少槽位, 供两臂各排各的队、不再每拍互等."""
    pool = [dict(s) for s in free_slots]
    R, L = [], []

    def take(w):
        for s in w or []:
            for i, p in enumerate(pool):
                if p["rc"][0] == s["rc"][0] and p["rc"][1] == s["rc"][1]:
                    pool.pop(i)
                    break

    def want(nsrc, is4, cap):
        need = 4 if is4 else 1
        if nsrc < need:
            return 0
        w = cap if cap > 0 else need
        if is4:
            w = max(need, (w // 4) * 4)
        w = min(w, nsrc)
        if is4:
            w = (w // 4) * 4
        return w if w >= need else 0

    wR = want(len(srcR), r4, capR)
    wL = want(len(srcL), l4, capL)
    minL = min(wL, 4 if l4 else 1) if wL > 0 else 0

    def alloc(side, w, is4, reserve):
        got = []
        if w <= 0:
            return got
        if is4:
            for _ in range(w // 4):
                if len(pool) - 4 < reserve:
                    break
                win = _alt_pick_row_window(pool, side, 4)
                if not win:
                    break
                got.extend(win)
                take(win)
        else:
            for _ in range(w):
                if len(pool) - 1 < reserve:
                    break
                if side == "R":
                    pool.sort(key=lambda s: (s["xyz"][1], s["rc"][0], s["rc"][1]))
                else:
                    pool.sort(key=lambda s: (-s["xyz"][1], -s["rc"][0], -s["rc"][1]))
                sl = pool[0]
                got.append(sl)
                take([sl])
        return got

    R = alloc("R", wR, r4, minL)
    L = alloc("L", wL, l4, 0)
    return R, L


def _alt_red4_batches(src, slots):
    """服务端复刻页面 _red4Batches: 源盘连续 4 件 + tray 同排连续 4 空槽."""
    PMIN, PMAX = 24.0, 40.0
    rem = sorted([dict(x) for x in src], key=lambda a: a["xyz"][1])
    used, out = set(), []
    while len(rem) >= 4:
        wi, wp = -1, 0.0
        for i in range(0, len(rem) - 3):
            ys = [rem[i + k]["xyz"][1] for k in range(4)]
            gp = [ys[k + 1] - ys[k] for k in range(3)]
            p = sum(gp) / 3.0
            if p < PMIN - 0.2 or p > PMAX + 0.2:
                continue
            if all(abs(v - p) <= 1.0 for v in gp):
                wi, wp = i, p
                break
        if wi < 0:
            break
        best = None
        rows = {}
        for s in slots:
            key = (s["rc"][0], s["rc"][1])
            if key in used:
                continue
            rows.setdefault(s["rc"][0], []).append(s)
        for r in sorted(rows):
            arr = sorted(rows[r], key=lambda s: s["rc"][1])
            for j in range(0, len(arr) - 3):
                cols = arr[j:j + 4]
                if any(cols[k]["rc"][1] != cols[0]["rc"][1] + k for k in range(1, 4)):
                    continue
                sy = [c["xyz"][1] for c in cols]
                gp = [sy[k + 1] - sy[k] for k in range(3)]
                pp = sum(gp) / 3.0
                if pp < PMIN - 0.2 or pp > PMAX + 0.2:
                    continue
                if not all(abs(v - pp) <= 1.0 for v in gp):
                    continue
                score = sy[0] + sy[3]
                if best is None or score > best[2]:
                    best = (cols, pp, score)
        if not best:
            break
        items = rem[wi:wi + 4]
        out.append({"items": items, "slots": best[0], "pitch_src": round(wp, 3),
                    "pitch_dst": round(best[1], 3)})
        for it in items:
            for k, r in enumerate(rem):
                if r is it:
                    rem.pop(k); break
        for s in best[0]:
            used.add((s["rc"][0], s["rc"][1]))
    return out


def alt_plan(payload):
    """7盘上料每拍的服务端规划 (模式 mode='alt_piece').

    输入来自页面 YOLO 映射后的源件/空槽 (观测), 这里完成:
      · 单 tray 左右臂槽位分配
      · ee4 连续 4 件/4 空槽分批, 航点抬升/绕行高度
      · 单吸盘/薄片夹爪单件取放航点
    输出给页面执行器直接消费, 页面不再自己 _red4Batches / _allocAltRedSlots。
    """
    payload = payload if isinstance(payload, dict) else {}
    kind = str(payload.get("kind") or "red").lower()
    single_tray = bool(payload.get("single_tray"))
    sides_in = payload.get("sides") or {}
    free_slots = payload.get("free_slots") or []
    cup_in = payload.get("cup") or {}
    LIFT = float(payload.get("lift_mm") or 50.0)
    HOP4 = float(payload.get("hop4_z") or 380.0)

    def norm_slots(arr):
        out = []
        for s in (arr or []):
            try:
                out.append({"rc": [int(s["rc"][0]), int(s["rc"][1])],
                            "xyz": [float(s["xyz"][0]), float(s["xyz"][1]), float(s["xyz"][2])],
                            "id": s.get("id") or "R_tray1"})
            except Exception:
                continue
        return out

    def norm_src(arr):
        out = []
        for s in (arr or []):
            try:
                out.append({"mid": s.get("mid"), "pan_id": s.get("pan_id"), "k": s.get("k"),
                            "xyz": [float(s["xyz"][0]), float(s["xyz"][1]), float(s["xyz"][2])]})
            except Exception:
                continue
        out.sort(key=lambda a: a["xyz"][1])
        return out

    side_caps = payload.get("side_caps") or {}

    def _cap(sd):
        try:
            return int(side_caps.get(sd) or 0)
        except Exception:
            return 0

    sides_n = {sd: {"src": norm_src((sides_in.get(sd) or {}).get("src")),
                    "slots": norm_slots((sides_in.get(sd) or {}).get("slots")),
                    "tool": (sides_in.get(sd) or {}).get("tool") or "single"} for sd in ("R", "L")}
    if single_tray:
        sR, sL = _alt_alloc_single_tray(norm_slots(free_slots), sides_n["R"]["src"], sides_n["L"]["src"],
                                        sides_n["R"]["tool"] == "ee4", sides_n["L"]["tool"] == "ee4",
                                        capR=_cap("R"), capL=_cap("L"))
        sides_n["R"]["slots"] = norm_slots(sR)
        sides_n["L"]["slots"] = norm_slots(sL)

    out_sides = []
    for sd in ("R", "L"):
        sin = sides_n[sd]
        tool = sin["tool"]
        src, slots = sin["src"], sin["slots"]
        cup = float(cup_in.get(sd) or (100.6 if tool == "ee4" else 86.6))
        batches, pieces = [], []
        _c = _cap(sd)
        if tool == "ee4":
            _nb = max(1, _c // 4) if _c >= 4 else 1
            bs = _alt_red4_batches(src, slots)[:_nb]      # 默认每拍 1 批 4 件; side_caps 可一次多批
            for b in bs:
                its = sorted(b["items"], key=lambda a: a["xyz"][1])
                sls = sorted(b["slots"], key=lambda a: a["xyz"][1])
                cx = sum(x["xyz"][0] for x in its) / 4.0
                cy = sum(x["xyz"][1] for x in its) / 4.0
                cz = sum(x["xyz"][2] for x in its) / 4.0
                dx = sum(x["xyz"][0] for x in sls) / 4.0
                dy = sum(x["xyz"][1] for x in sls) / 4.0
                dz = sum(x["xyz"][2] for x in sls) / 4.0
                zP, zL, zS = cz + cup, cz + cup + LIFT, dz + cup
                zO = zS + LIFT
                batches.append({
                    "items": its, "slots": sls,
                    "pitch_src": b["pitch_src"], "pitch_dst": b["pitch_dst"],
                    "waypoints": {
                        "pick4": [round(cx, 3), round(cy, 3), round(zP, 3)],
                        "lift4": [round(cx, 3), round(cy, 3), round(zL, 3)],
                        "over4": [round(dx, 3), round(dy, 3), round(zO, 3)],
                        "place4": [round(dx, 3), round(dy, 3), round(zS, 3)],
                        "retreat4": [round(dx, 3), round(dy, 3), round(zO, 3)],
                        "hop_z": round(max(zL, HOP4), 3),
                    },
                    "cup_mm": cup,
                })
        else:
            if _c > 0:
                n = min(len(src), len(slots), _c)
            else:
                n = 1 if (kind in ("red", "yellow", "green")) else min(len(src), len(slots))
            for i in range(min(n, len(src), len(slots))):
                p, s = src[i]["xyz"], slots[i]["xyz"]
                zP, zL, zS = p[2] + cup, p[2] + cup + LIFT, s[2] + cup
                zO = zS + LIFT
                pieces.append({
                    "item": src[i], "slot": slots[i], "cup_mm": cup,
                    "waypoints": {
                        "approach": [p[0], p[1], zL], "pick": [p[0], p[1], zP],
                        "lift": [p[0], p[1], zL], "over": [s[0], s[1], zO],
                        "place": [s[0], s[1], zS], "retreat": [s[0], s[1], zO],
                    },
                })
        n_piece = len(batches) * 4 + len(pieces)
        out_sides.append({"side": sd, "arm": sd, "tool": tool, "cup_mm": cup,
                          "n": n_piece, "batches": batches, "pieces": pieces,
                          "src_n": len(src), "slot_n": len(slots)})
    return {"ok": True, "mode": "alt_piece", "kind": kind, "single_tray": single_tray,
            "service": "task_plan", "service_path": "/space/plan/task_plan",
            "n_mod": sum(s["n"] for s in out_sides), "sides": out_sides,
            "note": "服务端规划: 源件/空槽来自页面 YOLO 观测; 分批/槽位分配/取放航点均由服务端算出, 页面直接执行"}


def plan_bytes(occ="", n="", src=""):
    return json.dumps(task_plan2(occ=occ, n=n, src=src), ensure_ascii=False).encode("utf-8")


def task_ik(occ="", n="", src=""):
    """带占位/件数参数时现解 —— 按 (occ,n,src) 落一份缓存: 同一状态再点「摆盘」直接秒回"""
    if occ or n or src:
        try:
            import hashlib
            import space_tray_scene_ik as _IK
            key = hashlib.md5(("%s|%s|%s" % (occ, n, src)).encode()).hexdigest()[:10]
            cache = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                 "zmax_data", "space_tray_scene_task_ik_%s.json" % key)
            try:
                srcs = [os.path.abspath(__file__), os.path.abspath(_P.__file__), os.path.abspath(_IK.__file__)]
                if os.path.exists(cache):      # 同一状态再点: 直接发 (不现解)
                    return _ik_pose_bytes(open(cache, "rb").read())
            except Exception:                                          # noqa: BLE001
                pass
            pl = task_plan2(occ=occ, n=n, src=src)
            d = _P.scene_payload()
            r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
            r["ok"] = True
            r["n"] = sum(len(s["kf"]) for s in r["sides"])
            b = json.dumps(r, ensure_ascii=False).encode("utf-8")
            try:
                tmp = cache + ".tmp"
                open(tmp, "wb").write(b)
                os.replace(tmp, cache)                                 # 原子落盘
                keep = sorted(glob.glob(os.path.join(os.path.dirname(cache), "space_tray_scene_task_ik_*.json")),
                              key=os.path.getmtime)[:-8]               # 只留最近 8 份占位状态
                for old_f in keep:
                    try:
                        os.remove(old_f)
                    except OSError:
                        pass
            except Exception:                                          # noqa: BLE001
                pass
            return b
        except Exception as e:                                         # noqa: BLE001
            return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")
    return _task_ik_cached()


if __name__ == "__main__":
    t = task_plan()
    print("ok", t["ok"], "n_mod", t["n_mod"], "safe_all", t["safe_all"])
    for sp in t["sides"]:
        print(sp["side"], sp["n"], "步", sp["steps"][0]["what"], "|", sp["steps"][0]["safe_ok"])
    print("pans", [(p["label"], p["id"], p["xyz"]) for p in t["pans"]])
    print("trays", [(q["label"], q["id"], q["xyz"]) for q in t["trays"]])
    import time
    t0 = time.time()
    r = json.loads(task_ik())
    print("ik ok", r.get("ok"), "points", r.get("n"), "%.1fs" % (time.time() - t0),
          [(s["side"], s["errMax"]) for s in r.get("sides", [])])

# ── 补满 tray: 每侧余 6 个空槽 (rc 2,4..2,9) ← 架顶补上来的那只满盘 (换盘之后它在桌面方盘位上)
FILL_FROM = 24      # 前 24 件已摆完 (2 只方盘 × 12)
FILL_N = 6          # 每侧再补 6 件 → tray 30 槽摆满


def fill_plan():
    pl = _P.plan_payload()
    if not pl.get("ok"):
        return pl
    d = _P.scene_payload()
    tcy = d["table"]["pos_mm"][1]
    _nX = int(((d.get("tray") or {}).get("spec") or {}).get("nX", 3) or 3)   # r1 = x 最大那排
    sides, ntot = [], 0
    for sp in pl["sides"]:
        side = sp.get("side") or sp.get("arm")
        mods = [s for s in sp["steps"] if s.get("kind") == "mod" and s.get("phase") == "load"]
        tail = mods[FILL_FROM:FILL_FROM + FILL_N]
        steps = []
        for i, src in enumerate(tail, 1):
            s = dict(src)
            s["i"] = i
            s["wps"] = _attach_wp_pose([dict(w, xyz=[w["xyz"][0], w["xyz"][1], round(w["xyz"][2] + TOOL_LEN, 2)]) for w in s["wps"]])
            s["tray_label"] = "T%d" % (1 if side == "R" else 2)
            s["what"] = "%s 第%d件 → %s [r%dc%d] 吸住·抬50·移·降·摆 (补满)" % (
                "架顶补盘" if s.get("pan_id") else "方盘", FILL_FROM + i, s["tray_label"],
                _nX - s["slot"]["rc"][0], s["slot"]["rc"][1] + 1)
            wz = [w["xyz"][2] for w in s["wps"]]
            s["safe_ok"] = bool(abs((wz[2] - wz[1]) - UP_MM) < 0.6 and abs((wz[3] - wz[4]) - UP_MM) < 0.6)
            steps.append(s)
        ntot += len(steps)
        sides.append({"side": side, "arm": side, "steps": steps, "n": len(steps), "tool_len": TOOL_LEN})
    return {"ok": True, "unit": "mm", "up_mm": UP_MM, "tool_len": TOOL_LEN, "n_mod": ntot,
            "n": max(len(s["steps"]) for s in sides) if sides else 0, "sides": sides,
            "task": "补满", "note": "每侧补 6 件, 填满 tray 剩下的 6 个槽 (第3排 r2c4..r2c9)",
            "safe_all": all(s["safe_ok"] for sp_ in sides for s in sp_["steps"]),
            "src": "plan_payload 每侧 load 件的第 25..30 个 (架顶补盘那只满盘的件)"}


def fill_plan2(occ="", n="", src="", limit=6):
    """补盘: 按「视觉定位到的件 + 当前空槽」补指定件数 (默认每侧 6 件), 不是照抄全流程点位"""
    r = task_plan2(occ, n, src, limit=limit, plabel="补盘")
    return r


def fill_ik2(occ="", n="", src="", limit=6):
    """补盘 IK: 同一状态再点直接读缓存"""
    try:
        import hashlib
        import space_tray_scene_ik as _IK
        key = hashlib.md5(("fill|%s|%s|%s|%s" % (occ, n, src, limit)).encode()).hexdigest()[:10]
        cache = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "zmax_data", "space_tray_scene_fill_ik_%s.json" % key)
        try:
            srcs = [os.path.abspath(__file__), os.path.abspath(_P.__file__), os.path.abspath(_IK.__file__)]
            if os.path.exists(cache):          # 同一状态再点: 直接发
                return open(cache, "rb").read()
        except Exception:                                              # noqa: BLE001
            pass
        pl = fill_plan2(occ, n, src, limit)
        d = _P.scene_payload()
        r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
        r["ok"] = True
        r["n"] = sum(len(s["kf"]) for s in r["sides"])
        b = json.dumps(r, ensure_ascii=False).encode("utf-8")
        try:
            tmp = cache + ".tmp"; open(tmp, "wb").write(b); os.replace(tmp, cache)
        except Exception:                                              # noqa: BLE001
            pass
        return b
    except Exception as e:                                             # noqa: BLE001
        return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")


def fill_ik():
    try:
        import space_tray_scene_ik as _IK
        pl = fill_plan()
        d = _P.scene_payload()
        r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
        r["ok"] = True
        r["n"] = sum(len(s["kf"]) for s in r["sides"])
        return json.dumps(r, ensure_ascii=False).encode("utf-8")
    except Exception as e:                                         # noqa: BLE001
        return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")


def fill_bytes():
    return json.dumps(fill_plan(), ensure_ascii=False).encode("utf-8")

# ── 第 5 步「上车」: 摆满的 tray 盘 → 蓝色箱式小车上, 落在车上那只 tray 上面 ──────────
TRAY_H = 10.0
CART_XY = (1300.0, 250.0)          # 蓝色箱式小车落位
CART_TRAY_DY = (-300.0, 300.0)     # 车上两只 tray 相对车心 (沿车宽 Y, 车绕 Z 转 180°)
CART_TRAY_Z = 5.0                  # 车上 tray 中心 z (盘厚 10, 坐在车顶板 z=0)


GRIP_OFF = 200.0    # 吸盘作用点在盘心 -200mm 处 (沿 +X 朝车): 545 长的 tray 要落到 x=1300 的车盘上,
                    # 臂展只有 ~1100mm —— 抓盘边而不是抓盘心, 盘子往车那边悬出去, 腕部就不用伸到极限


PICK_LIFT = 20.0       # 取盘姿态整体抬高: 抓手离盘面 20mm, 换臂段对台面的净空 (老倪要求 ≥20mm)
TRAY_CLEAR = 260.0     # 搬盘过顶高度: 盘内件 10 + 盘壁 40 + 相邻垛余量; 不够会"斜插"穿过旁边的盘 ⇒ 件重合


def _tray_wps(src, dst):
    """搬 tray: 8 waypoint。先抬到全局过顶高度 ztr 再水平走, 最后垂直落下 ——
    旧版"水平段只在 顶面+50" 在源/目的高度差大(换盘: 桌面↔架顶)时那段斜线会穿过旁边的盘,
    盘里 12 个件正好与别人的件重合 (实测 17 对重合)。"""
    tl = TOOL_LEN - 5.0 + TRAY_H / 2.0                # 法兰 → 盘心 (81.6 + 半盘厚 5 = 86.6)
    fz = src[2] + tl + PICK_LIFT
    tz = dst[2] + tl + PICK_LIFT
    ztr = round(max(fz, tz) + TRAY_CLEAR, 2)          # 过顶高度 (高于两端盘面 + 盘内件)
    sx, sy, dx, dy = src[0] - GRIP_OFF, src[1], dst[0] - GRIP_OFF, dst[1]
    wps = [
        {"n": "approach", "xyz": [sx, sy, round(fz + UP_MM, 2)], "grip": 0},
        {"n": "pick",     "xyz": [sx, sy, round(fz, 2)],          "grip": 1},
        {"n": "lift",     "xyz": [sx, sy, round(fz + UP_MM, 2)],  "grip": 1},
        {"n": "up",       "xyz": [sx, sy, ztr],                    "grip": 1},   # 先立到过顶
        {"n": "over",     "xyz": [dx, dy, ztr],                    "grip": 1},   # 高处平移
        {"n": "down",     "xyz": [dx, dy, round(tz + UP_MM, 2)],  "grip": 1},   # 垂直落下
        {"n": "place",    "xyz": [dx, dy, round(tz, 2)],          "grip": 0},
        {"n": "retreat",  "xyz": [dx, dy, round(tz + UP_MM, 2)],  "grip": 0},
    ]
    wz = [w["xyz"][2] for w in wps]
    ok = (abs((wz[2] - wz[1]) - UP_MM) < 0.6 and abs((wz[7] - wz[6]) - UP_MM) < 0.6
          and min(wz) >= min(fz, tz) - 0.01 and abs(wz[3] - wz[4]) < 0.01)
    _attach_wp_pose(wps, yaw_deg=0.0)
    return wps, bool(ok), round(tl, 2)


def cart_plan():
    """每侧一只满 tray: 桌面 → 蓝箱式小车顶的 tray 上 (叠放). 右臂取 R_tray1, 左臂取 L_tray1."""
    d = _P.scene_payload()
    st = d["tray"]
    stacks = st.get("stacks") or ([st["stack"]] if st.get("stack") else [])
    tcy = d["table"]["pos_mm"][1]
    sides, ntot, tls = [], 0, set()
    for sd in ("R", "L"):
        mine = [s for s in stacks if s.get("side") == sd]
        if not mine:
            continue
        sk = mine[0]
        ids = sk.get("ids") or []
        src = list(sk.get("xyz") or [])[0]                     # 第 0 层 = 桌面那只 (摆满的)
        pid = ids[0] if ids else ("%s_tray1" % sd)
        # 车上的落点: 同侧那一只 (R → 车宽 -300 侧, L → +300 侧), 叠在车上 tray 上面
        idx = 0 if sd == "R" else 1
        dst = [CART_XY[0], CART_XY[1] + CART_TRAY_DY[idx], CART_TRAY_Z + TRAY_H]   # 中心 z = 车上盘顶 10 + 盘半厚 5
        wps, ok, tl = _tray_wps(src, dst)
        tls.add(tl)
        sides.append({"side": sd, "arm": sd, "n": 1, "tool_len": tl, "steps": [{
            "i": 1, "kind": "tray", "phase": "cart",
            "pan": {"id": pid, "from": src, "to": dst},
            "what": "满 tray 盘 (%s, %d 件) → 蓝箱式小车 top tray (叠放) 吸住·抬50·移·降·落" % (pid, 30),
            "wps": wps, "safe_ok": ok}]})
        ntot += 1
    return {"ok": True, "unit": "mm", "up_mm": UP_MM, "tool_len": sorted(tls)[0] if tls else 0,
            "n_mod": ntot, "n": 1, "sides": sides, "task": "上车",
            "note": ("把摆满的 tray 盘 (30 槽) 从桌面搬到蓝色箱式小车顶的 tray 上, 叠放; "
                     "右臂 R_tray1 → 车宽 -300 侧, 左臂 L_tray1 → +300 侧; 抬 50mm → 安全层横移 → 垂直落位"),
            "safe_all": all(s["safe_ok"] for x in sides for s in x["steps"]),
            "src": "space_tray_scene_page.scene_payload().tray.stacks (桌面 tray 真值) + 蓝车落位 (1300,250) / 车顶 tray 中心 z=5"}


def cart_ik():
    try:
        import space_tray_scene_ik as _IK
        pl = cart_plan()
        d = _P.scene_payload()
        r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
        r["ok"] = True
        r["n"] = sum(len(s["kf"]) for s in r["sides"])
        return json.dumps(r, ensure_ascii=False).encode("utf-8")
    except Exception as e:                                         # noqa: BLE001
        return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")


def cart_bytes():
    return json.dumps(cart_plan(), ensure_ascii=False).encode("utf-8")

# ── 第 6 步「下车」: 空 tray 从蓝车搬回桌面 (盘里剩的件不再倒回方盘, 到桌面后直接清掉) ──
def unload_plan():
    d = _P.scene_payload()
    stacks = d["tray"].get("stacks") or ([d["tray"]["stack"]] if d["tray"].get("stack") else [])
    tray_home = {s.get("side"): (s.get("xyz") or [[650, 50, 5]])[0] for s in stacks}
    sides = []
    for side in ("R", "L"):
        tray_id = "R_tray1" if side == "R" else "L_tray1"
        home = tray_home.get(side) or [650.0, 50.0 if side == "R" else 450.0, 5.0]
        cart = [CART_XY[0], CART_XY[1] + (CART_TRAY_DY[0] if side == "R" else CART_TRAY_DY[1]),
                CART_TRAY_Z + TRAY_H]
        wps, ok, tl = _tray_wps(cart, home)
        sides.append({"side": side, "arm": side, "n": 1, "tool_len": tl, "steps": [{
            "i": 1, "kind": "tray", "phase": "back", "clear": True,
            "pan": {"id": tray_id, "from": list(cart), "to": list(home)},
            "what": "tray 盘 (%s) 蓝车 → 桌面 tray 位 吸住·抬50·移·降·落 (到桌后清空)" % tray_id,
            "wps": wps, "safe_ok": ok}]})
    return {"ok": True, "unit": "mm", "up_mm": UP_MM, "tool_len": TOOL_LEN, "n_mod": 0, "n": 1,
            "sides": sides, "task": "下车",
            "note": "把 tray 盘从蓝色箱式小车搬回桌面原位; 盘里的件不倒回方盘, 到桌面后清空",
            "safe_all": all(s["safe_ok"] for x in sides for s in x["steps"]),
            "src": "scene_payload().tray.stacks (桌面 tray 位) + 蓝车顶 tray 位"}


def unload_ik():
    try:
        import space_tray_scene_ik as _IK
        pl = unload_plan()
        d = _P.scene_payload()
        r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
        r["ok"] = True
        r["n"] = sum(len(s["kf"]) for s in r["sides"])
        return json.dumps(r, ensure_ascii=False).encode("utf-8")
    except Exception as e:                                             # noqa: BLE001
        return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")


def unload_bytes():
    return json.dumps(unload_plan(), ensure_ascii=False).encode("utf-8")

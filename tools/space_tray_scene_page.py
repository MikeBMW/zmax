#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""space/tray/scene 页面 — 工位场景 (桌子 + 桌上料盘 + 移动箱体 + 两个单臂)

原始需求 (2026-12-11): 「参考 http://127.0.0.1:8797/tray 这个视图, 做一个新的 8888 space
    路径下的 tray 新场景, 用 space list 里的资源: 机器人 / 移动箱体 / 桌子 / tray 盘 / 方盘;
    先引用 /space/table 的桌子, 桌子旁边增加 /space/cart 的小车, 小车上两个 /space/arm 的单臂」

几何真源 (全部取现成资源, 本页不自造尺寸):
    · 场景坐标   GET http://127.0.0.1:8797/api/place_cells → cells[]
                 cell.structure.chassis / table / floor, tray + slot
    · 桌子       tools/space_table_page.SPEC  (L1600×Dd600×T30 H750, 腿50 内缩60 横撑40)
    · 小车       tools/space_cart_page.SPEC   (L600×W800×H750, 本体680+板20, 轮φ150×4,
                                              两臂座 φ120 @ y=0/500, 顶视相机 φ140 h328)
    · 单臂外形   GET 127.0.0.1:8797/api/urdf   (7 link 点云 + 9 关节链) —— 与 /space/arm 同一份
    · 单臂姿势   zmax_data/ss_live/ar_mj_q.json (8797 场景推的 R/L 关节角, 度; 换算成 rad)
    · 两臂落位   tcp-ar.html LARM.off=[0,0.5,0] + CHS.cy=0.25 ⇒ 右臂 (0,0,0) / 左臂 (0,500,0)

自证: /space/tray/scene/scene.json 里每个对象都带 src 字段, 页面底部清单可对照。
"""

import json
import os
import time
import urllib.request

AR = os.environ.get("ZMAX_AR_BASE", "http://127.0.0.1:8797")
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
THREE_JS = os.path.join(REPO, "tools", "three.module.js")
MJQ = os.path.join(REPO, "zmax_data", "ss_live", "ar_mj_q.json")

_pc_cache = {"t": 0.0, "d": None}


def _get_json(url, timeout=6):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def place_cells():
    """8797 场景坐标 (30s 缓存; 取不到就抛错, 不拿假数据兜底)"""
    now = time.time()
    if _pc_cache["d"] is not None and now - _pc_cache["t"] < 30:
        return _pc_cache["d"]
    d = _get_json(AR + "/api/place_cells")
    _pc_cache.update(t=now, d=d)
    return d


def arm_joints():
    """8797 场景推的关节角 (ar_mj_q.json, 度) → rad + 新鲜度"""
    try:
        with open(MJQ, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception as e:                                     # noqa: BLE001
        return {"ok": False, "err": "读不到 %s: %s" % (MJQ, e)}
    out = {"ok": True, "src": os.path.relpath(MJQ, REPO), "src_tag": d.get("src"),
           "t_epoch": d.get("t"), "seq": d.get("seq"), "staleness_s": None, "arms": {}}
    if d.get("t"):
        try:
            out["staleness_s"] = round(time.time() - float(d["t"]), 1)
        except Exception:                                      # noqa: BLE001
            pass
    for k, base_y in (("R", 0.0), ("L", 500.0)):
        deg = d.get(k)
        if not deg:
            continue
        out["arms"][k] = {"base_mm": [0.0, base_y, 0.0],
                          "q_deg": [round(float(v), 3) for v in deg],
                          "q_rad": [round(float(v) * 3.141592653589793 / 180.0, 6) for v in deg]}
    return out


PAN_STACK_LEVELS = 1     # 桌上料盘单层
RACK_STACKS = 2         # 架子车顶上两组
RACK_STACK_LEVELS = 8   # 每组 8 盘
TRAY_STACK_LEVELS = 6   # tray 向上最多叠 6 只
TRAY_GAP_MM = 20.0          # 两只 tray 并排的缝 (需求未给, 取 20; ?gap= 可改)


def _tray_pair_positions(struct, spec, gap=None):
    """两只 tray 沿桌长 Y 并排, 以桌心为中心对称; 长边(X)方向保持桌心"""
    g = TRAY_GAP_MM if gap is None else float(gap)
    tc = (struct.get("cell.structure.table") or {}).get("pos_mm", [650, 250, -15])
    cx, cy = tc[0], tc[1]
    zc = spec["T"] / 2.0                       # 盘底贴桌面 z=0
    off = spec["Ly"] / 2.0 + g / 2.0           # 380/2 + 10 = 200
    return [[cx, cy - off, zc], [cx, cy + off, zc]]


def _pan_positions(tray_pos, tray_spec, pan_spec):
    """方盘横放 (长边 315 沿桌长 Y): tray 组两端各排两只, 沿桌深 X 并排贴齐
       横放后 X 向厚度 = W(230) ⇒ 两只 2×230=460 < 桌深 600, 放得下"""
    ys = [q[1] for q in tray_pos]
    ly = tray_spec["Ly"]
    ymin, ymax = min(ys) - ly / 2.0, max(ys) + ly / 2.0
    cx = tray_pos[0][0]
    zc = pan_spec["H"] / 2.0
    half_y = pan_spec["L"] / 2.0                       # 横放: Y 向 = L(315)
    half_x = pan_spec["W"] / 2.0                       # 横放: X 向 = W(230)
    out = []
    for yedge in (ymin - half_y, ymax + half_y):
        for dx in (-half_x, +half_x):                  # 两只贴齐 (中心相差一个 W)
            out.append([cx + dx, yedge, zc])
    return out


def scene_payload():
    """页面与 /space/tray/scene/scene.json 的唯一数据源"""
    import space_table_page as _TB
    import space_tray_page as _TR
    import space_pan_page as _PN
    import space_cart_page as _CT
    import space_arm_page as _AR

    pc = place_cells()
    cells = pc.get("cells") or []

    n_measured_trays, struct = 0, {}
    for c in cells:
        k, cid = c.get("kind"), str(c.get("id") or "")
        if k == "tray":
            n_measured_trays += 1
        elif k in ("structure", "fixture.structure"):
            struct[cid] = {"pos_mm": c.get("pos_mm"), "size_mm": c.get("size_mm"), "kind": k}

    tb, ct = dict(_TB.SPEC), dict(_CT.SPEC)
    try:
        urdf = _AR.get_urdf()
    except Exception as e:                                     # noqa: BLE001
        return {"ok": False, "err": "8797 /api/urdf 取不到: %s" % e}

    pay = {
        "ok": True, "unit": "mm", "frame": "base_link",
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "scene_src": {"api": AR + "/api/place_cells", "built_at": pc.get("built_at"),
                      "schema": pc.get("schema"), "n_cells": len(cells),
                      "tool": pc.get("build_tool")},
        "floor": struct.get("cell.structure.floor"),
        "chassis_cell": struct.get("cell.structure.chassis"),
        "table_cell": struct.get("cell.structure.table"),
        "struct_other": {k: v for k, v in struct.items()
                         if k not in ("cell.structure.floor", "cell.structure.chassis",
                                      "cell.structure.table")},
        "table": {"spec": tb, "pos_mm": (struct.get("cell.structure.table") or {}).get("pos_mm"),
                  "size_mm": (struct.get("cell.structure.table") or {}).get("size_mm"),
                  "src": "space_table_page.SPEC + place_cells.cell.structure.table",
                  "designed": ["桌腿 50×50", "横撑 40×40 (客户未给, 按 SPEC 内设计量)"]},
        "cart": {"spec": ct, "pos_mm": (struct.get("cell.structure.chassis") or {}).get("pos_mm"),
                 "size_mm": (struct.get("cell.structure.chassis") or {}).get("size_mm"),
                 "src": "space_cart_page.SPEC (tcp-ar.html CHS) + place_cells.cell.structure.chassis"},
        "arms": arm_joints(),
        "arm_mount_src": "tcp-ar.html LARM.off=[0,0.5,0] · CHS.cy=0.25 ⇒ 右臂(0,0) 左臂(0,+500)",
        "tray": {"spec": dict(_TR.SPEC), "name": "space/tray 左盘 (MOD30) ×2",
                 "pos_mm": _tray_pair_positions(struct, _TR.SPEC),
                 "gap_mm": TRAY_GAP_MM,
                 "rot_deg": 0,
                 "src": "space_tray_page.SPEC (MOD30: 3 排 × 10 槽, 模块 149.7×22.58, 间隙 15) · "
                        "落位 = 桌子中心 cell.structure.table 顶面 z=0, 两只沿桌长 Y 并排",
                 "note": "rot=0 ⇒ 长边 545 沿桌子纵深 X (竖着放); ?rot=90 换成横放; ?gap= 改并排间距"},
        "module": {"L": 149.7, "W": 22.58, "H": 10.0, "n": 12,
                   "fMetal": 0.52, "fPlast": 0.72, "ring_h": 13.2,
                   "metal": "#cdd5dd", "plast": "#2b333d", "ring": "#2ee05f", "hole": "#0d2f16",
                   "src": "8797 MOD30 / tcp-ar drawModOne: 沿长边 52% 金属壳 / 20% 塑料尾 / 28% 绿拉环(高 13.2)",
                   "fill_side": "neg"},
        "pan_stack": {"levels": PAN_STACK_LEVELS, "pitch_mm": _PN.SPEC["H"], "side": "neg",
                      "note": "上料盘(近端两只)向上堆叠 8 盘 × 2 处 = 16 盘; 节距 = 盘高 40mm 贴叠"},
        "pan": {"spec": dict(_PN.SPEC), "name": "space/pan 4#方盘",
                "pos_mm": _pan_positions(_tray_pair_positions(struct, _TR.SPEC), _TR.SPEC, _PN.SPEC),
                "rot_deg": 90, "gap_mm": 0.0,
                "src": "space_pan_page.SPEC (8797 CARRY.JOBS.box.pan: 315×230×40, 壁 5, 内底 4, 12 竖放) · "
                       "落位 = tray 组两端各两只横放 (长边 315 沿桌长 Y), 沿桌深 X 并排贴齐 · "
                       "桌面 4 只自动编号 1/2/3/4, 数字印在中间那个模块的上表面"},
        "trays_measured_removed": n_measured_trays,
        "urdf": urdf,
    }

    # 上料盘(桌面近端两只)单层装料; 另 16 只方盘堆成 2 组 × 8 盘 放在三层架子车顶层
    sp, H_p = _PN.SPEC, _PN.SPEC["H"]
    pitch = float(H_p)
    tcy_p = (pay["table"]["pos_mm"] or [650, 250])[1]
    mW, mH, floor = pay["module"]["W"], pay["module"]["H"], sp["floor"]
    spanX = pay["module"]["n"] * (mW + GAP_PAN)          # 12 个之间留 2.0mm 缝: 绿拉环不再连成一条 271 长绿带
    stack_pos, mods = [], []
    for q in pay["pan"]["pos_mm"]:
        up = q[1] < tcy_p
        stack_pos.append({"xyz": [q[0], q[1], q[2]], "lvl": 0, "up": up, "id": "tab%d" % len(stack_pos),
                          "side": "neg" if up else "pos", "on": "table"})
        if up:                     # 只有桌面近端两只装模块 (12 个/盘)
            mz = q[2] + H_p / 2 - mH / 2 - 4.0     # 模块顶面比盘口低 4mm ⇒ 无视差外溢
            for k in range(pay["module"]["n"]):
                mods.append({"pan": [q[0], q[1]], "lvl": 0, "k": k,
                             "xyz": [round(q[0], 2), round(q[1] + (-spanX / 2 + mW / 2 + k * (mW + GAP_PAN)), 2),
                                     round(mz, 2)]})

    # 三层架子车 (space/rack 600×450×750, 台面与桌面同高 z=0) 放在桌近端外侧
    import space_rack_page as _RK
    rs = dict(_RK.SPEC)
    # ── 两侧对称: 近端给右臂(R), 远端给左臂(L); 关于桌面中心 y=250 镜像 ⇒ y' = 500 - y ──
    MIR = lambda y: round(500.0 - float(y), 2)
    SIDE_NAMES = ("R", "L")
    floor = sp["floor"]
    mW, mH_ = pay["module"]["W"], pay["module"]["H"]
    n_pm = pay["module"]["n"]
    spanX = n_pm * (mW + GAP_PAN)
    stack_pos, mods, racks = [], [], {}

    def _mods_of(q, pid, side, lvl):
        mz = q[2] + H_p / 2 - mH_ / 2 - 4.0
        out = []
        for k in range(n_pm):
            out.append({"id": "%s_%s_%d" % (side.lower(), pid, k), "side": side,
                        "pan": [q[0], q[1]], "pan_xyz": [q[0], q[1], q[2]], "lvl": lvl, "k": k,
                        "xyz": [round(q[0], 2), round(q[1] + (-spanX / 2 + mW / 2 + k * (mW + GAP_PAN)), 2), round(mz, 2)]})
        return out

    # 架子车落位: 桌近端外侧、向机械臂一侧偏 250mm (实测: 桌心正前时远端两摞超臂展)
    rack_pos_r = [pay["table"]["pos_mm"][0] - 250.0,
                  (pay["table"]["pos_mm"][1] - pay["table"]["size_mm"][1] / 2) - rs["W"] / 2 - 50.0]
    st_gap = 60.0                                  # 两组之间留 60mm, 一眼能看出是"两摞"而不是一摞
    for side in SIDE_NAMES:
        rp = list(rack_pos_r) if side == "R" else [rack_pos_r[0], MIR(rack_pos_r[1])]
        gx = [rp[0] - (sp["W"] / 2 + st_gap / 2), rp[0] + (sp["W"] / 2 + st_gap / 2)]
        pans = []
        for gi, x0 in enumerate(gx):
            for lv in range(RACK_STACK_LEVELS):
                xyz = [round(x0, 2), round(rp[1], 2), round(H_p / 2 + lv * H_p, 2)]
                pid = "%s_rack%dl%d" % (side, gi, lv)
                pans.append({"xyz": xyz, "group": gi, "lvl": lv, "on": "rack", "id": pid, "side": side})
                stack_pos.append({"xyz": xyz, "lvl": lv, "id": pid, "side": side, "on": "rack"})
                mods.extend(_mods_of(xyz, pid, side, lv))
        racks[side] = {"side": side, "spec": rs,
                       "pos_mm": [round(rp[0], 2), round(rp[1], 2), -rs["H"]],
                       "levels_z": [round(-rs["H"] + v, 2) for v in rs["levels"]],
                       "pans": pans, "n_pans": len(pans),
                       "src": "space_rack_page.SPEC (600×450×750, 三层 120/435/750) · %s 端, 台面与桌面同高"
                              % ("近端" if side == "R" else "远端(镜像)")}
    # 桌面 4 只: 近端 2 只给 R, 远端 2 只给 L, 全部装 12 个
    tcy = pay["table"]["pos_mm"][1]
    for i, q in enumerate(pay["pan"]["pos_mm"]):
        side = "R" if q[1] < tcy else "L"
        pid = "%s_tab%d" % (side, i % 2)
        stack_pos.append({"xyz": [q[0], q[1], q[2]], "lvl": 0, "id": pid, "side": side, "on": "table"})
        mods.extend(_mods_of(q, pid, side, 0))
    pay["racks"] = racks
    pay["rack"] = racks["R"]
    pay["pan"]["stack_pos"] = stack_pos
    pay["pan"]["mods"] = mods
    pay["pan"]["stack_note"] = ("两台三层架子车各 2 组 × %d 盘 + 桌面 4 盘 = %d 只方盘, 共 %d 个模块"
                                " (左右对称, 每侧 %d)" % (RACK_STACK_LEVELS, len(stack_pos), len(mods), len(mods) // 2))
    # tray 栈: 两侧各一塔, 各向上叠 6 只 (层距 10mm)
    trs = sorted(pay["tray"]["pos_mm"], key=lambda q: q[1])
    stacks = []
    for si, side in enumerate(SIDE_NAMES):
        b = trs[si]
        stacks.append({"side": side, "pos": b, "levels": TRAY_STACK_LEVELS,
                       "pitch_mm": pay["tray"]["spec"]["T"],
                       "xyz": [[b[0], b[1], round(b[2] + k * pay["tray"]["spec"]["T"], 2)]
                               for k in range(TRAY_STACK_LEVELS)],
                       "ids": ["%s_tray%d" % (side, k + 1) for k in range(TRAY_STACK_LEVELS)]})
    pay["tray"]["stacks"] = stacks
    pay["tray"]["stack"] = stacks[0]
    pay["sides"] = list(SIDE_NAMES)
    return pay


# 节拍参数 —— 单一真源 (页面播放 / plan.json / Excel 导出 全部读这里)
#   控制口径: 单臂纯抓放 470 件/时, 含移动方盘(换盘) 440 件/时; 双臂 ×2
#   mod : 移动 350mm/s (395mm 平均平移), 每步固定 5.54s = 夹爪开合 + 视觉对位 + 安全确认
#   pan : 换盘 800mm/s 大行程, 固定 1.44s (方盘为示教位, 免视觉)
#   tray: 加/拆托盘 500mm/s, 固定 1.5s
GAP_PAN = 2.0      # 方盘里模块之间的缝 (mm): 视觉上 12 个绿拉环分开, 不糊成一条
SPD_MM_S = {"mod": 350.0, "pan": 800.0, "tray": 500.0}
FIX_S = {"mod": 5.54, "pan": 1.44, "tray": 1.5}
# 换盘/托盘按「标准动作时间」计 (与几何无关, 保证上料/下料严格等长):
#   换盘 2.72s × 30 次/段, 加拆托盘 2.07s × 6 次/段
MOD_T_S = 7.6595   # 单件标准节拍 = 移动 2.12s + 夹爪/视觉/安全确认 5.54s  (470 件/时)
PAN_T_S = 2.72
TRAY_T_S = 2.07
# 三段标准时间 → 上料/下料/左右臂 四段时长严格相等: 180×7.66 + 30×2.72 + 6×2.07 = 1472.8s


def _side_plan(d, side):
    """单侧规划: A 上料 (方盘→tray, 满 30 槽自动加 tray, 直到 6 只 tray 满)
                   B 倒盘 (从上往下把 tray 里 180 个模块搬回空方盘, 满盘回架子车存货位)"""
    md, tray, pn, rk = d["module"], d["tray"], d["pan"], d["racks"][side]
    mW, mH, n_per = md["W"], md["H"], md["n"]
    ts, T = tray["spec"], tray["spec"]["T"]
    sp_, H_p, floor = pn["spec"], pn["spec"]["H"], pn["spec"]["floor"]
    tcy = d["table"]["pos_mm"][1]
    UP, PAN_UP = 50.0, 80.0
    arm = side

    up_pos = sorted([q for q in pn["pos_mm"] if (q[1] < tcy) == (side == "R")], key=lambda q: q[0])
    rack_pans = sorted(rk["pans"], key=lambda q: (q["group"], -q["lvl"]))
    pans = [{"pos": [q[0], q[1], q[2]], "src": "table", "idx": i, "id": "%s_tab%d" % (side, i)}
            for i, q in enumerate(up_pos)]
    for rp in rack_pans:
        pans.append({"pos": list(rp["xyz"]), "src": "rack", "idx": len(pans), "id": rp["id"], "lvl": rp["lvl"]})

    st = [s for s in tray["stacks"] if s["side"] == side][0]
    trays, tray_ids = st["xyz"], st["ids"]

    spanX = n_per * (mW + GAP_PAN)
    def mod_xyz(pxyz, k):
        return [round(pxyz[0], 2), round(pxyz[1] + (-spanX / 2 + mW / 2 + k * (mW + GAP_PAN)), 2),
                round(pxyz[2] + H_p / 2 - mH / 2 - 4.0, 2)]

    spanX_t = ts["nX"] * ts["mX"] + (ts["nX"] - 1) * ts["gap"]
    spanY_t = ts["nY"] * ts["mY"] + (ts["nY"] - 1) * ts["gap"]
    slot_pairs = [(i, j) for i in range(ts["nX"]) for j in range(ts["nY"])]
    per_tray = len(slot_pairs)

    def slot_xyz(txyz, ij):
        i, j = ij
        return [round(txyz[0] - spanX_t / 2 + ts["mX"] / 2 + i * (ts["mX"] + ts["gap"]), 2),
                round(txyz[1] - spanY_t / 2 + ts["mY"] / 2 + j * (ts["mY"] + ts["gap"]), 2),
                round(txyz[2] + (T - mH) / 2, 2)]

    # 空盘/满盘的停放位 = 每只方盘自己的真实位置 (桌面位 or 架子车上车位的真实 xyz)
    #   不再合成"叠 7 层、pitch 40mm"的假存货位: 那会把方盘顶到 z=300 / 沉到 z=-610, 模块跟着飘
    steps = []
    def wps_mod(frm, to):
        return [{"n": "approach", "xyz": [frm[0], frm[1], frm[2] + UP], "grip": 0},
                {"n": "pick",     "xyz": list(frm),                     "grip": 0},
                {"n": "lift",     "xyz": [frm[0], frm[1], frm[2] + UP], "grip": 1},
                {"n": "over",     "xyz": [to[0], to[1], to[2] + UP],    "grip": 1},
                {"n": "place",    "xyz": list(to),                      "grip": 1},
                {"n": "retreat",  "xyz": [to[0], to[1], to[2] + UP],    "grip": 0}]
    def wps_pan(frm, to):
        return [{"n": "approach", "xyz": [frm[0], frm[1], frm[2] + PAN_UP], "grip": 0},
                {"n": "pick",     "xyz": list(frm),                          "grip": 0},
                {"n": "lift",     "xyz": [frm[0], frm[1], frm[2] + PAN_UP],  "grip": 1},
                {"n": "over",     "xyz": [to[0], to[1], to[2] + PAN_UP],     "grip": 1},
                {"n": "place",    "xyz": list(to),                           "grip": 1},
                {"n": "retreat",  "xyz": [to[0], to[1], to[2] + PAN_UP],     "grip": 0}]
    # 节拍参数 (保守控制口径, 单一真源): SPD_MM_S / FIX_S 见模块顶部
    SPD = SPD_MM_S
    FIX = FIX_S
    def t_of(wps, kind="mod"):
        sp = SPD.get(kind, 350.0); fx = FIX.get(kind, 1.5)
        t = 0.0
        for a, b in zip(wps, wps[1:]):
            dd = sum((a["xyz"][i] - b["xyz"][i]) ** 2 for i in range(3)) ** 0.5
            t += max(0.25, dd / sp)
        return round(t + fx, 2)

    # ───────── A 阶段: 上料 (每只方盘: 架上满盘→上料位, 装 12 件, 空盘→存货位) ─────────
    LIMIT = len(trays) * per_tray
    total = tray_i = slot_i = store_i = 0
    placed = {}                                    # (tray 层号, 槽序) → 模块 id, 供 B 阶段反查

    def wps_tray(k, add=True):
        tv = trays[k]; off = 150.0 if add else -150.0
        hi = [tv[0], tv[1], tv[2] + off]; lo = [tv[0], tv[1], tv[2]]
        if add:                                    # 从上方降到层位
            return [{"n": "approach", "xyz": hi, "grip": 0},
                    {"n": "place", "xyz": lo, "grip": 1},
                    {"n": "retreat", "xyz": [lo[0], lo[1], lo[2] + 50.0], "grip": 0}], hi, lo
        return [{"n": "approach", "xyz": lo, "grip": 0},   # 拆: 抓到上方
                {"n": "place", "xyz": hi, "grip": 1},
                {"n": "retreat", "xyz": [hi[0], hi[1], hi[2] + 50.0], "grip": 0}], lo, hi

    def tray_step(phase, k, add=True):
        w, frm, to = wps_tray(k, add)
        return {"kind": "tray", "phase": phase,
                "what": ("向上加 tray %d" % (k + 1)) if add else ("tray %d 倒空 → 拆走" % (k + 1)),
                "pan": {"id": tray_ids[k], "from": frm, "to": to}, "wps": w}

    steps.append(tray_step("load", 0, True))       # 第 1 只 tray 先放上 → 与下料拆 6 只严格对称
    for pi, pan in enumerate(pans):
        if total >= LIMIT:
            break
        u = up_pos[pi % 2]
        cur = [u[0], u[1], u[2]]
        steps.append({"kind": "pan", "phase": "load", "what": "架上满盘→上料位",
                      "pan": {"id": pan["id"], "from": list(pan["pos"]), "to": cur},
                      "wps": wps_pan(list(pan["pos"]), cur)})
        for k in range(n_per):
            if total >= LIMIT:
                break
            tx = trays[tray_i]
            sp_ij = slot_pairs[slot_i % per_tray]
            mid = "%s_%s_%d" % (side.lower(), pan["id"], k)
            placed[(tray_i + 1, slot_i % per_tray)] = mid
            steps.append({"kind": "mod", "phase": "load", "mod_id": mid, "pi": pi, "k": k,
                          "pan_xyz": list(cur), "pan_xyz_src": list(pan["pos"]), "pan_id": pan["id"],
                          "tray_lvl": tray_i + 1,
                          "mod": {"pan": [cur[0], cur[1]], "k": k, "xyz": mod_xyz(cur, k)},
                          "slot": {"tray": tray_i + 1, "id": tray_ids[tray_i], "rc": sp_ij,
                                   "xyz": slot_xyz(tx, sp_ij)},
                          "wps": wps_mod(mod_xyz(cur, k), slot_xyz(tx, sp_ij))})
            total += 1
            slot_i += 1
            if slot_i % per_tray == 0 and tray_i < len(trays) - 1:
                tray_i += 1
                steps.append(tray_step("load", tray_i, True))     # 满 30 槽 → 加下一只
        steps.append({"kind": "pan", "phase": "load", "what": "空盘→回自己车位",
                      "pan": {"id": pan["id"], "from": list(cur), "to": list(pan["pos"])},
                      "wps": wps_pan(list(cur), list(pan["pos"]))})

    n_load = len(steps)
    # ───────── B 阶段: 倒盘 (最上层 tray 先倒; 每只方盘: 存货位空盘→上料位, 放 12 件, 满盘→存货位) ─────────
    ti, s_i, n_back = len(trays) - 1, 0, 0
    for pi, pan in enumerate(pans):
        if ti < 0:
            break
        slot = [up_pos[pi % 2][0], up_pos[pi % 2][1], up_pos[pi % 2][2]]
        steps.append({"kind": "pan", "phase": "unload", "what": "空盘→上料位",
                      "pan": {"id": pan["id"], "from": list(pan["pos"]), "to": slot},
                      "wps": wps_pan(list(pan["pos"]), slot)})
        for k in range(n_per):
            if ti < 0:
                break
            tv = trays[ti]
            sp_ij = slot_pairs[s_i % per_tray]
            mid = placed.get((ti + 1, s_i % per_tray)) or "%s_%s_%d" % (side.lower(), pan["id"], k)
            steps.append({"kind": "mod", "phase": "unload", "mod_id": mid, "pi": pi, "k": k,
                          "pan_xyz": list(slot), "pan_id": pan["id"], "tray_lvl": ti + 1,
                          "dst_pan_id": pan["id"],
                          "mod": {"pan": [slot[0], slot[1]], "k": k, "xyz": mod_xyz(slot, k)},
                          "slot": {"tray": ti + 1, "id": tray_ids[ti], "rc": sp_ij,
                                   "xyz": slot_xyz(tv, sp_ij)},
                          "wps": wps_mod(slot_xyz(tv, sp_ij), mod_xyz(slot, k))})
            n_back += 1
            s_i += 1
            if s_i >= per_tray:                      # 这层倒空 → 拆 tray
                steps.append(tray_step("unload", ti, False))
                ti -= 1
                s_i = 0
        steps.append({"kind": "pan", "phase": "unload", "what": "满盘→回自己车位",
                      "pan": {"id": pan["id"], "from": list(slot), "to": list(pan["pos"])},
                      "wps": wps_pan(list(slot), list(pan["pos"]))})
        if n_back >= LIMIT:                          # 满盘回库在做完之后再收工 → 与上料 30 次换盘对称
            break

    for n, sx in enumerate(steps, 1):
        sx["i"] = n
        sx.setdefault("with_mods", sx["kind"] == "pan")
        sx["rot_deg"] = 0.0
        if sx["kind"] == "pan":
            sx["t_s"] = PAN_T_S                  # 标准换盘动作, 与几何无关 → 上下料严格等长
        elif sx["kind"] == "tray":
            sx["t_s"] = TRAY_T_S                 # 标准加/拆托盘动作
        else:
            sx["t_s"] = MOD_T_S                  # 标准单件节拍 (几何只用于位姿, 不参与计时)

    reach = 0.0
    for sx in steps:
        for w in sx["wps"]:
            reach = max(reach, (w["xyz"][0] ** 2 + w["xyz"][1] ** 2 + w["xyz"][2] ** 2) ** 0.5)
    return {"ok": True, "arm": arm, "side": side, "n": len(steps), "unit": "mm", "up_mm": UP,
            "speed_mm_s": 350, "speed_pan_mm_s": 800, "pan_std_s": PAN_T_S, "tray_std_s": TRAY_T_S, "reach_max_mm": round(reach, 1),
            "tray": {"pos": trays[0], "levels": len(trays), "per_tray": per_tray, "mods_total": n_load_mods(n_load, steps)},
            "n_load": n_load, "n_unload": len(steps) - n_load, "n_back": n_back,
            "n_mod": sum(1 for x in steps if x["kind"] == "mod"),
            "n_mod_load": sum(1 for x in steps[:n_load] if x["kind"] == "mod"),
            "n_mod_back": sum(1 for x in steps[n_load:] if x["kind"] == "mod"),
            "n_pan": sum(1 for x in steps if x["kind"] == "pan"),
            "n_tray": sum(1 for x in steps if x["kind"] == "tray"),
            "summary_t_s": round(sum(x["t_s"] for x in steps), 1),
            "steps": steps}


def n_load_mods(n_load, steps):
    return sum(1 for x in steps[:n_load] if x["kind"] == "mod")


def plan_payload():
    """双臂对称全流程: 每侧 A 上料 180 个模块进 6 只 tray → B 倒盘 180 个回空方盘 (空盘从同一台架子车取)。"""
    d = scene_payload()
    if not d.get("ok"):
        return {"ok": False, "err": d.get("err")}
    sides = [_side_plan(d, s) for s in d.get("sides", ["R", "L"])]
    n = sum(s["n"] for s in sides)
    return {"ok": True, "n": n, "sides": sides, "unit": "mm", "speed_mm_s": 350, "speed_pan_mm_s": 600, "fix_s": {"mod": 1.5, "pan": 1.6, "tray": 1.5},
            "n_mod": sum(s["n_mod"] for s in sides),
            "n_mod_load": sum(s["n_mod_load"] for s in sides),
            "n_mod_back": sum(s["n_mod_back"] for s in sides),
            "n_pan": sum(s["n_pan"] for s in sides),
            "n_tray": sum(s["n_tray"] for s in sides),
            "reach_max_mm": max(s["reach_max_mm"] for s in sides),
            "summary_t_s": max(s["summary_t_s"] for s in sides),
            "note": ("左右对称: 每侧 上料 180 个 → 6 只 tray 满 → 倒盘 180 个回空方盘 (空盘从同一台架子车中层取, 满盘放回中层);"
                     " 两臂各自独立规划, 同时作业, 全程模块都挂在盘/料盘上 (无漂浮)"),
            "arm": "R+L"}


SCENE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>space/tray/scene · 工位场景 (桌+料盘+双箱体对向 + 双单臂 + 两台顶视相机)</title>
<style>
 :root{--bg:#fff;--ln:#d8dee4;--tx:#12181f;--dim:#5b6673;--cy:#0b7f8b;--warn:#b42318}
 *{box-sizing:border-box}
 body{margin:0;background:var(--bg);color:var(--tx);font:13px/1.55 system-ui,"Noto Sans CJK SC",sans-serif;overflow:hidden}
 #bld{font:11px ui-monospace,monospace;color:#0b7f8b;background:#eefafb;border:1px solid #b9d8de;border-radius:10px;padding:1px 8px}
 #top{display:flex;align-items:center;gap:14px;padding:9px 14px;border-bottom:1px solid var(--ln);background:#fbfcfd;height:46px}
 h1{font-size:15px;margin:0;font-weight:600;white-space:nowrap}
 #meta{font-size:11.5px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 #stale{font-size:11.5px;padding:2px 8px;border-radius:10px;background:#ecfdf3;color:#087443;white-space:nowrap}
 #stale.bad{background:#fef3f2;color:var(--warn)}
 #stage{position:relative;height:calc(100vh - 46px)}
 canvas{display:block;width:100%;height:100%}
 #btns{position:absolute;left:12px;top:46px;z-index:6;display:flex;gap:6px;flex-wrap:wrap;max-width:70%}
 .b{font:12px system-ui;padding:5px 10px;border:1px solid var(--ln);background:rgba(255,255,255,.92);
    border-radius:6px;cursor:pointer;color:var(--tx)}
 .b:hover{background:#eef6f8;border-color:#b9d8de}
 .b.on{background:#0b7f8b;color:#fff;border-color:#0b7f8b}
 #stat{position:absolute;left:12px;top:88px;z-index:6;font:12px ui-monospace,monospace;color:#0f172a;
       background:rgba(255,255,255,.92);border:1px solid var(--ln);border-radius:6px;padding:3px 9px}
 #hint{position:absolute;left:12px;bottom:10px;z-index:6;font-size:11.5px;color:var(--dim);
       background:rgba(255,255,255,.9);padding:3px 8px;border-radius:6px}
 #card{position:absolute;right:12px;top:12px;z-index:6;width:330px;max-height:calc(100% - 26px);overflow:auto;
       background:rgba(255,255,255,.95);border:1px solid var(--ln);border-radius:8px;padding:10px 12px;
       font-size:11.5px;box-shadow:0 2px 10px rgba(16,24,40,.08)}
 #card h3{margin:0 0 6px;font-size:12px;font-weight:600}
 #card table{width:100%;border-collapse:collapse}
 #card td{padding:2px 0;vertical-align:top;border-bottom:1px dotted #eef1f4}
 #card td.k{color:var(--dim);white-space:nowrap;padding-right:6px}
 #card .mono{font-family:ui-monospace,monospace;font-variant-numeric:tabular-nums}
 #err{position:absolute;inset:0;display:none;align-items:center;justify-content:center;padding:40px;
      color:var(--warn);font:13px/1.7 ui-monospace,monospace;white-space:pre-wrap;background:#fff}
 /* 动作序列面板 (左侧): 顶视扫描 + 每件 pickup→place 的逐条动作 */
 /* 动作序列三步 (上料/换盘/补盘): 屏幕左侧竖排, 按作业顺序 */
 #seqbtns{position:absolute;left:12px;top:128px;z-index:7;display:flex;flex-direction:column;gap:6px;width:168px}
 .sb{font:12.5px system-ui;padding:7px 10px;border:1px solid var(--ln);border-radius:7px;cursor:pointer;
     background:rgba(255,255,255,.95);color:var(--tx);text-align:left;display:flex;gap:8px;align-items:center;
     box-shadow:0 1px 4px rgba(16,24,40,.06)}
 .sb:hover{background:#eef6f8;border-color:#b9d8de}
 .sb b{width:18px;height:18px;flex:0 0 18px;border-radius:50%;background:#0b7f8b;color:#fff;
       font:11px/18px ui-monospace,monospace;text-align:center;font-weight:600}
 .sb.ho b{background:#b4530a}
 .sb.fn b{background:#7c5cff}
 .sb.vs b{background:#1f9d55}
 .sb.ct b{background:#1f5f9d}
 .sb.dn b{background:#7a3ea8}
 .sb.cl b{background:#b03a2e}
 #seq{position:absolute;left:12px;top:128px;z-index:6;width:352px;max-height:calc(100% - 176px);overflow:auto;
      background:rgba(255,255,255,.96);border:1px solid var(--ln);border-radius:8px;padding:8px 10px;
      font-size:11.5px;box-shadow:0 2px 10px rgba(16,24,40,.10);display:none}
 #seq h4{margin:0 0 6px;font-size:12px;font-weight:600;color:#0f172a}
 #seq ol{margin:0;padding-left:0;list-style:none}
 #seq li{margin:1px 0;color:#46525f;line-height:1.45}
 #seq li.cur{background:#e6f6f8;color:#0b7f8b;font-weight:600;border-radius:4px;box-shadow:0 0 0 2px #e6f6f8}
 #seq li.done{color:#93a0ad}
 #seq .ph{color:#b4530a;font-weight:600}
 /* ?hmi=1: 只留画布, 供 HMI 内嵌 (工具栏/清单/状态条全部收起) */
 body.embed #top,body.embed #btns,body.embed #stat,body.embed #card,body.embed #hint,
 body.embed #seqbtns,body.embed #seqList,body.embed #seqhdr{display:none!important}
 body.embed #stage{position:fixed;inset:0;height:auto!important;width:auto!important}
 body.embed{background:#070b10}
</style></head><body>
<div id="top">
  <h1>space/tray/scene · 工位场景 (双箱体对向)</h1>
  <span id="bld">v85 · 换盘按实时垛层(架顶矮一层·中层高一层) · 七步</span>
  <span id="stale">—</span>
  <span id="meta">加载中…</span>
</div>
<div id="stage">
  <div id="seqbtns">
    <button class="sb vs" id="bVis" title="视觉引导: 顶视相机扫描桌面, 定位方盘/料盘/光模块位姿并编号 (只读, 不动臂)"><b>1</b>视觉引导</button>
    <button class="sb" id="bTask" title="摆盘: 按视觉引导给出的位姿, 双臂分区把方盘里的绿色光模块摆进 tray 盘 (每侧 24 件)"><b>2</b>摆盘</button>
    <button class="sb ho" id="bHo" title="换盘: 空方盘叠到三层架子车中层垛顶(+40mm/层), 架顶垛顶那只满盘搬回桌面 (可反复换)"><b>3</b>换盘</button>
    <button class="sb fn" id="bFill" title="补盘: 每侧再搬 6 件, 把 tray 剩下的 6 个槽补满"><b>4</b>补盘</button>
    <button class="sb ct" id="bCart" title="上车: 把摆满的 tray 盘搬到蓝色箱式小车上, 落在车上那只 tray 上面 (叠放)"><b>5</b>上车</button>
    <button class="sb cl" id="bClear" title="清空: 把车上 tray 盘里的光模块全部取走 (60 件, 双侧同时清)"><b>6</b>清空</button>
    <button class="sb dn" id="bDown" title="下车: 空 tray 盘从蓝车搬回桌面原位"><b>7</b>下车</button>
  </div>
  <div id="btns">
    <button class="b" data-v="iso">轴测</button>
    <button class="b" data-v="front">主视 +X</button>
    <button class="b" data-v="side">左视 +Y</button>
    <button class="b" data-v="top">俯视 +Z</button>
    <button class="b" id="bReset">复位</button>
    <button class="b" id="bCam" title="顶视相机(具身智能第三视角): 立柱 φ140 h328 (=1轴高) @ 两臂中线 y=+250 + 法兰 φ189×12 + D435 模板相机 90×25×25 俯角 35° 朝 +X">📷 顶视相机 开</button>
    <button class="b" id="bPng">导出 PNG</button>
    <button class="b" id="bCopy">复制图片</button>
    <button class="b" id="bXls" title="导出节拍/UPH Excel (含甘特图)" style="border-color:#2e7d32;color:#2e7d32">⬇ 导出 Excel</button>
    <button class="b" id="bPlay" style="border-color:#0b7f8b;color:#0b7f8b">▶ 播放全流程</button>
    <button class="b" id="bStop">■ 停止</button>
    <button class="b" id="bFull" title="切回全流程规划 (上料 180 + 倒盘 180)">↺ 全流程</button>
    <button class="b" id="bSpd" title="播放倍速">速度 ×6</button>
  </div>
  <div id="stat">—</div>
  <div id="seq"><h4>动作序列 <span id="seqSub" style="color:#5b6673;font-weight:400"></span></h4><ol id="seqList"></ol></div>
  <div id="hint">拖动=旋转 · 滚轮=缩放 · 单击空白处无操作(场景只读)</div>
  <div id="card"><h3>场景对象 (尺寸取真源)</h3><div id="list">—</div></div>
  <div id="err"></div>
</div>
<script type="module">
import * as THREE from '/space/tray/scene/three.module.js';

const host = document.getElementById('stage');
const QS = new URLSearchParams(location.search);
if(QS.get('hmi')==='1' || QS.get('embed')==='1') document.body.classList.add('embed');
const staleEl = document.getElementById('stale'), metaEl = document.getElementById('meta');
const errEl = document.getElementById('err'), listEl = document.getElementById('list');
const FAIL = m => { errEl.style.display='flex'; errEl.textContent = m; };

/* ---------- 数据 ---------- */
let D=null;
try{
  const r = await fetch('/space/tray/scene/scene.json', {cache:'no-store'});
  if(!r.ok) throw new Error('scene.json HTTP '+r.status);
  D = await r.json();
  if(!D.ok) throw new Error(D.err || 'scene.json ok=false');
}catch(e){ FAIL('场景数据取不到:\n'+e.message+'\n\n生成命令: curl -s http://127.0.0.1:8888/space/tray/scene/scene.json'); throw e; }

/* ---------- 渲染器 ---------- */
const renderer = new THREE.WebGLRenderer({antialias:true, alpha:false, preserveDrawingBuffer:true});
renderer.setPixelRatio(2);
const EMBED = document.body.classList.contains('embed');
renderer.setClearColor(EMBED?0x0b0f14:0xffffff, 1);
renderer.domElement.style.position='absolute';
renderer.domElement.style.inset='0';
host.appendChild(renderer.domElement);
const scene = new THREE.Scene();
const cam = new THREE.PerspectiveCamera(38, 1, 20, 30000);
scene.add(new THREE.HemisphereLight(0xffffff, 0xcfd6dd, 1.05));
const dl = new THREE.DirectionalLight(0xffffff, 1.15); dl.position.set(1200, 900, 1800); scene.add(dl);
const dl2 = new THREE.DirectionalLight(0xffffff, .45); dl2.position.set(-1400, -900, 700); scene.add(dl2);

/* ---------- 材质 ---------- */
const M = {
  top:   new THREE.MeshStandardMaterial({color:0xd8ccb4, roughness:.85}),
  leg:   new THREE.MeshStandardMaterial({color:0x8a7a5c, roughness:.8}),
  brace: new THREE.MeshStandardMaterial({color:0x9c8d70, roughness:.85}),
  body:  new THREE.MeshStandardMaterial({color:0x1b2732, roughness:.7}),
  plate: new THREE.MeshStandardMaterial({color:0x31404f, roughness:.6}),
  edge:  new THREE.MeshStandardMaterial({color:0x7f95ad, roughness:.5}),
  tyre:  new THREE.MeshStandardMaterial({color:0x161c24, roughness:.95}),
  hub:   new THREE.MeshStandardMaterial({color:0x9aa5b1, roughness:.4, metalness:.4}),
  tray:  new THREE.MeshStandardMaterial({color:0x2d3742, roughness:.75}),
  trayIn:new THREE.MeshStandardMaterial({color:0x1d242c, roughness:.9}),
  pan:   new THREE.MeshStandardMaterial({color:0x232a33, roughness:.8}),
  rimL:  new THREE.LineBasicMaterial({color:0x7d8998}),
  panIn: new THREE.MeshStandardMaterial({color:0x11161c, roughness:.95}),
  slotL: new THREE.LineBasicMaterial({color:0x9fb2c4}),
  floor: new THREE.MeshStandardMaterial({color:0xf6f8fa, roughness:1}),
  grid:  new THREE.LineBasicMaterial({color:0xe4e9ee}),
  arm:   new THREE.MeshStandardMaterial({color:0x8f9aa6, roughness:.45, metalness:.35}),
  armD:  new THREE.MeshStandardMaterial({color:0x59636e, roughness:.5, metalness:.3}),
  tcp:   new THREE.MeshStandardMaterial({color:0xd92c2c, roughness:.5}),
};
const box=(w,d,h,mat)=>{const m=new THREE.Mesh(new THREE.BoxGeometry(w,d,h),mat);
  m.castShadow=false; return m;};
const add=(m,x,y,z)=>{m.position.set(x,y,z); scene.add(m); return m;};

/* ---------- 地面 + 网格 ---------- */
const FL = (D.floor||{pos_mm:[0,0,-750],size_mm:[1750,1900,0]});
const fz = FL.pos_mm[2], fw = FL.size_mm[0], fd = FL.size_mm[1];
add(box(fw, fd, 6, M.floor), FL.pos_mm[0], FL.pos_mm[1], fz-3).userData={noFit:true};
{ const g=[], step=100, x0=-fw/2+D.floor.pos_mm[0], x1=fw/2+D.floor.pos_mm[0],
        y0=-fd/2+D.floor.pos_mm[1], y1=fd/2+D.floor.pos_mm[1];
  for(let x=x0;x<=x1+1;x+=step){ g.push(x,y0,fz,x,y1,fz); }
  for(let y=y0;y<=y1+1;y+=step){ g.push(x0,y,fz,x1,y,fz); }
  const geo=new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(g,3));
  const gl=new THREE.LineSegments(geo, M.grid); gl.userData={noFit:true}; scene.add(gl);
}

/* ---------- 桌子 (space/table SPEC + place_cells 落位) ---------- */
/**/
let TABLE=null;

{
  const s=D.table.spec, pos=D.table.pos_mm||[650,250,-15], siz=D.table.size_mm||[s.Dd,s.L,s.T];
  const L=Math.max(siz[0],siz[1]), Dd=Math.min(siz[0],siz[1]), T=siz[2]; // 长边在 Y
  const topZ = pos[2]+T/2;                    // 台面顶 z=0
  const H=s.H;                                 // 台高 750
  const g0 = new THREE.Group(); g0.position.set(pos[0],pos[1],0); scene.add(g0);
  const top=box(Dd+0, L, T, M.top); top.position.set(0,0,topZ-T/2); g0.add(top);
  const legS=s.leg, ins=s.inset, legH=H-T;
  [[-1,-1],[1,-1],[-1,1],[1,1]].forEach(([sx,sy])=>{
    const lg=box(legS,legS,legH,M.leg);
    lg.position.set(sx*(Dd/2-ins-legS/2), sy*(L/2-ins-legS/2), topZ-T-legH/2); g0.add(lg);
  });
  [-1,1].forEach(sx=>{ const br=box(s.brace, L-2*ins, s.brace, M.brace);
    br.position.set(sx*(Dd/2-ins-s.brace/2), 0, fz+120); g0.add(br); });
  TABLE={group:g0, topZ};
}

/* ---------- 移动箱体 (space/cart SPEC + place_cells 落位) —— 可多台 ----------
   本侧 = place_cells [0,250]; 桌子对面 = 同规格箱体绕 Z 转 180°, 与本体对向。
   两个坑: ① armY 是世界 y(0/500), 组内要先 −pos[1] (=∓250);
           ② 场景是 z-up, CylinderGeometry 默认轴沿 Y, 必须 rotation.x=π/2 才立得起来。 */
let CART=null, CART2=null;
let TOPCAM=null, TOPCAM2=null;
function buildCart(pos, yawDeg, withCam, pal, opts){
  const s=D.cart.spec;
  const P=pal||M;   // 调色板: 本侧用默认材质, 对面那台用蓝色
  const OV=opts||{};
  const g=new THREE.Group(); g.position.set(pos[0],pos[1],0);
  g.rotation.z=(yawDeg||0)*Math.PI/180;                // 180° ⇒ 前脸/HMI、相机镜头都转向对侧
  scene.add(g);
  const L=OV.L||s.L, W=OV.W||s.W, HB=s.HB, pT=s.plateT;
  const body=box(L,W,HB,P.body); body.position.set(0,0,-pT-HB/2); g.add(body);
  const plate=box(L,W,pT,P.plate); plate.position.set(0,0,-pT/2); g.add(plate);
  const rimY = W/2-4;
  [-1,1].forEach(sy=>{ const r=box(L,8,pT,P.edge); r.position.set(0,sy*rimY,-pT/2); g.add(r); });
  // 四轮 φ150 (wheelBase 500 → x=±250, wheelTrack 560 → y=±280)
  const wg=new THREE.CylinderGeometry(s.wheelD/2,s.wheelD/2,62,24);
  [[-1,-1],[1,-1],[-1,1],[1,1]].forEach(([sx,sy])=>{
    const w=new THREE.Mesh(wg,M.tyre); w.rotation.z=Math.PI/2;
    w.position.set(sx*s.wheelBase/2, sy*s.wheelTrack/2, fz+s.wheelD/2); g.add(w);
    const h=new THREE.Mesh(new THREE.CylinderGeometry(28,28,66,20),M.hub); h.rotation.z=Math.PI/2;
    h.position.copy(w.position); g.add(h);
  });
  // 两臂安装法兰 φ120 @ 臂基座 (armY 是世界 y, 换回组内局部)
  if(!OV.noPad) s.armY.forEach(ay=>{
    const pad=new THREE.Mesh(new THREE.CylinderGeometry(s.armPadD/2,s.armPadD/2,10,28),P.edge);
    pad.rotation.x=Math.PI/2;                          // 🔴 z-up 场景: 圆柱默认轴沿 Y, 不转就是"立起来的轮子"
    pad.position.set(0,(ay-(pos[1]||0)),5); g.add(pad);
  });
  // 顶视相机 (具身智能第三视角) —— 外形取 /space/topcam SPEC (8797 tcp-ar.html TCAM + axis1H):
  //   立柱 φ140 × h328 (=1轴高) 立两臂原心中线 · 法兰 φ189×12 · 相机 90×25×25 俯角 35° 朝局部 +X
  let cam=null;
  if(withCam){
    const T={colD:140,colH:328,flangeD:189,flangeH:12,bodyW:90,bodyH:25,bodyD:25,gap:6,tilt:35};
    const CL=(s.camY||250)-(pos[1]||0);               // 相机中线: 组内局部 0 = 两臂 0/500 正中
    const q=new THREE.Group(); q.name='topcam';
    const fl=new THREE.Mesh(new THREE.CylinderGeometry(T.flangeD/2,T.flangeD/2,T.flangeH,36),
      new THREE.MeshStandardMaterial({color:0x202a35,roughness:.6}));
    fl.rotation.x=Math.PI/2;
    fl.position.set(0,CL,T.flangeH/2); q.add(fl);
    const colM=new THREE.Mesh(new THREE.CylinderGeometry(T.colD/2,T.colD/2,T.colH-T.flangeH,32),
      new THREE.MeshStandardMaterial({color:0x2a333f,roughness:.5,metalness:.25}));
    colM.rotation.x=Math.PI/2;
    colM.position.set(0,CL,(T.colH+T.flangeH)/2); q.add(colM);
    const cg=new THREE.Group();                       // 相机: 局部 +X = 镜头方向, 局部 z=0 = 机身底面
    cg.position.set(0,CL,T.colH+T.gap);
    cg.rotation.y=T.tilt*Math.PI/180;
    const bd=new THREE.Mesh(new THREE.BoxGeometry(T.bodyD,T.bodyW,T.bodyH),
      new THREE.MeshStandardMaterial({color:0x46586e,roughness:.55,metalness:.2}));
    bd.position.set(0,0,T.bodyH/2); cg.add(bd);
    const pf=new THREE.Mesh(new THREE.BoxGeometry(1.6,T.bodyW-6,T.bodyH-6),
      new THREE.MeshStandardMaterial({color:0x111a24,roughness:.9}));
    pf.position.set(T.bodyD/2+0.4,0,T.bodyH/2); cg.add(pf);
    [[-T.bodyW/2+14,0x0b0f14],[0,0x1d4ed8],[T.bodyW/2-14,0x0b0f14]].forEach(([yy,cc])=>{
      const l=new THREE.Mesh(new THREE.CylinderGeometry(6,6,3,14),
        new THREE.MeshStandardMaterial({color:cc,roughness:.4}));
      l.rotation.z=Math.PI/2; l.position.set(T.bodyD/2+1.2,yy,T.bodyH/2); cg.add(l);
    });
    const ir=new THREE.Mesh(new THREE.SphereGeometry(3.2,12,8),
      new THREE.MeshStandardMaterial({color:0xef476f,roughness:.5}));
    ir.position.set(T.bodyD/2+1.2,T.bodyW/2-5,T.bodyH*0.2); cg.add(ir);
    q.add(cg);
    q.visible = QS.get('cam')!=='0';
    g.add(q); cam=q; q.userData.spec=T;
  }
  // 前脸 HMI (+X 面)
  const hmi=box(4,190,110,new THREE.MeshStandardMaterial({color:0x38bdf8,roughness:.4}));
  hmi.position.set(L/2+1,-70,-HB*0.52); g.add(hmi);
  const estop=new THREE.Mesh(new THREE.CylinderGeometry(26,26,10,20),
    new THREE.MeshStandardMaterial({color:0xef4444,roughness:.5}));
  estop.rotation.z=Math.PI/2; estop.position.set(L/2+4,190,-HB*0.52); g.add(estop);
  return {group:g, cam};
}
{
  const s=D.cart.spec;
  const p1=D.cart.pos_mm||[0,250,-375];
  const a=buildCart(p1,0,true);
  CART={group:a.group, topZ:0, pos:[p1[0],p1[1]]}; TOPCAM=a.cam;
  // 桌子对面: 同规格箱体 + 顶视相机, 绕 Z 180° 与本体对向; x = 桌子另一侧边 + 50 缝 + 半个箱体长
  const tb=D.table.pos_mm||[650,250,-15], ts=D.table.size_mm||[600,1600,30];
  const x2=tb[0]+Math.min(ts[0],ts[1])/2+50+s.L/2, y2=tb[1];
  const BLUE={
    body : new THREE.MeshStandardMaterial({color:0x2563eb,roughness:.5,metalness:.25}),  // 箱体 蓝 (#2563eb)
    plate: new THREE.MeshStandardMaterial({color:0x1e40af,roughness:.45,metalness:.3}),   // 顶板 深蓝
    edge : new THREE.MeshStandardMaterial({color:0x93c5fd,roughness:.4,metalness:.2})     // 边框/法兰 浅蓝
  };
  // 对向车不装臂, 法兰位置正好被料盘占用(盘 z0..10 与法兰 z0..10 实打实干涉) ⇒ 不画法兰
  const b=buildCart([x2,y2],180,true,BLUE,{W:1000,noPad:true});   // 800 装不下: 两盘 380×2 + 柱法兰 189 = 949
  CART2={group:b.group, topZ:0, pos:[x2,y2]}; TOPCAM2=b.cam;
}

/* ---------- 料盘 (space/tray 资产: 545×380×10 · 3 排 × 10 槽 = 30 · 桌上两只并排) ---------- */
const TRAYS=[], TRAY_IDX={}, TRAYBY_ID={};
const TROT=(+QS.get('rot')||0)*Math.PI/180;
{
  const t=D.tray, sp=t.spec, Lx=sp.Lx, Ly=sp.Ly, T=sp.T;
  const nx=sp.nX, ny=sp.nY, mx=sp.mX, my=sp.mY, gap=sp.gap;
  const spanX=nx*mx+(nx-1)*gap, spanY=ny*my+(ny-1)*gap;
  const seg=[];
  for(let i=0;i<nx;i++) for(let j=0;j<ny;j++){
    const cx=-spanX/2+mx/2+i*(mx+gap), cy=-spanY/2+my/2+j*(my+gap);
    const a=mx/2, b=my/2, zt=T+1;
    seg.push(cx-a,cy-b,zt, cx+a,cy-b,zt,  cx+a,cy-b,zt, cx+a,cy+b,zt,
             cx+a,cy+b,zt, cx-a,cy+b,zt,  cx-a,cy+b,zt, cx-a,cy-b,zt);
  }
  const stacks=(t.stacks&&t.stacks.length)?t.stacks:(t.stack?[t.stack]:[]);
  const tlist=[];
  stacks.forEach(st=>{ (st.xyz||[]).forEach((p,k)=>tlist.push({pos:p, id:(st.ids||[])[k]||('tray'+(k+1)),
                     lvl:k, n:(st.xyz||[]).length, side:st.side})); });
  if(!tlist.length) (t.pos_mm||[]).forEach((p,k)=>tlist.push({pos:p, id:'trayFar'+(k+1), lvl:0, n:1}));
  tlist.forEach((it,k)=>{
    const pos=it.pos;
    const g=new THREE.Group(); g.position.set(pos[0],pos[1],pos[2]);
    g.userData.home=[pos[0],pos[1],pos[2]]; g.userData.lvl=it.lvl; g.userData.side=it.side; g.userData.kind='tray';
    g.rotation.z=TROT;                       // rot=0 ⇒ 长边 545 沿 X(桌子纵深) 竖着放
    if(it.lvl>0 && !(QS.get('alltray')==='1')) g.visible=false;   // 叠层 2..6 先不显示, 由"加 tray"步放下
    scene.add(g);
    // 开口盘: 底板 2mm + 四壁 4mm, 模块(10mm)装在槽里, 顶面与盘沿齐平 ⇒ 从上往下看得见
    const bt=box(Lx,Ly,2,M.trayIn); bt.position.z=-T/2+1; g.add(bt);
    const wt=4;
    const w1=box(Lx,wt,T,M.tray); w1.position.set(0,(Ly-wt)/2,0); g.add(w1);
    const w2=box(Lx,wt,T,M.tray); w2.position.set(0,-(Ly-wt)/2,0); g.add(w2);
    const w3=box(wt,Ly-2*wt,T,M.tray); w3.position.set((Lx-wt)/2,0,0); g.add(w3);
    const w4=box(wt,Ly-2*wt,T,M.tray); w4.position.set(-(Lx-wt)/2,0,0); g.add(w4);
    const geo=new THREE.BufferGeometry(); geo.setAttribute('position',new THREE.Float32BufferAttribute(seg.slice(),3));
    g.add(new THREE.LineSegments(geo, M.slotL));
    TRAYS.push({group:g, n:nx*ny, rot:+(+QS.get('rot')||0), size:[Lx,Ly,T], pos:pos, idx:k, lvl:k});
    TRAY_IDX[pos.map(v=>Math.round(v*10)/10).join('|')]=g;
    TRAYBY_ID[it.id]=g;
  });
}


/* ---------- 蓝车顶面: 顶视相机左右各一只 tray (同一份 space/tray 资产, clone 不另造) ----------
   左右 = 沿车宽 Y; 盘 380 + 柱法兰 189 + 盘 380 = 949 ⇒ 蓝车箱体 Y 由 800 加宽到 1000 (各留 15.5 缝) */
{
  if(CART2 && TRAYS.length){
    const src=TRAYS[0].group, Ly=TRAYS[0].size[1];
    [-300,300].forEach(yy=>{
      const c=src.clone(true);
      c.position.set(0,yy,TRAYS[0].size[2]/2);
      c.rotation.z=0; c.visible=true;
      c.userData.role='cartTray'; c.userData.cy=yy;
      c.traverse(o=>{ if(o.isMesh) o.userData.role='cartTray'; });
      CART2.group.add(c);
    });
  }
}

/* ---------- 方盘 (space/pan 315×230×40) + 光模块 (8797 MOD30 同款, 绿拉环) ---------- */
const PANS=[], MODS=[], PAN_IDX={}, PANBY_ID={};
{
  const pn=D.pan, md=D.module;
  if(pn && pn.spec){
    const sp=pn.spec, L=sp.L, W=sp.W, H=sp.H, wall=sp.wall, base=sp.floor;
    const tcy=(D.table.pos_mm||[650,250,0])[1];
    const FILL=(QS.get('fill')||(md&&md.fill_side)||'neg');   // neg=近端(画面左) / pos=远端 / both
    const cMat=new THREE.MeshStandardMaterial({color:0x232a33, roughness:.8});
const matMetal=new THREE.MeshStandardMaterial({color:0xcdd5dd, roughness:.35, metalness:.55});
    const matPlast=new THREE.MeshStandardMaterial({color:0x2b333d, roughness:.7});
    const matRing =new THREE.MeshStandardMaterial({color:0x2ee05f, roughness:.55, emissive:0x0d5c25});
    const matHole =new THREE.MeshStandardMaterial({color:0x0d2f16, roughness:.9});
    // 槽位轮廓 (12 竖放: 长轴沿盘 230 边)
    const mw0=md?md.W:22.58, ml0=md?md.L:149.7, n0=md?md.n:12;
    const seg=[];
    for(let k=0;k<n0;k++){
      const cx=-n0*mw0/2+mw0/2+k*mw0, a=mw0/2, b=ml0/2, zt=H/2+1;
      seg.push(cx-a,-b,zt, cx+a,-b,zt,  cx+a,-b,zt, cx+a,b,zt,
               cx+a,b,zt,  cx-a,b,zt,   cx-a,b,zt, cx-a,-b,zt);
    }
    const SPOS=(pn.stack_pos&&pn.stack_pos.length)?pn.stack_pos.map(o=>o.xyz):(pn.pos_mm||[]);
    const SIDS=(pn.stack_pos&&pn.stack_pos.length)?pn.stack_pos.map(o=>o.id):SPOS.map((_,i)=>'tab'+i);
    SPOS.forEach((pos,si)=>{
      const g=new THREE.Group(); g.position.set(pos[0],pos[1],pos[2]);
      g.userData.home=[pos[0],pos[1],pos[2]]; g.userData.kind='pan';
      g.rotation.z=(pn.rot_deg||0)*Math.PI/180;      // 90 ⇒ 长边 315 转到桌长 Y (横放)
      scene.add(g);
      const addM=(w,d,h,mat,x,y,z)=>{const m=box(w,d,h,mat); m.position.set(x,y,z); g.add(m); return m;};
      addM(L,W,base,cMat, 0,0,-H/2+base/2);                    // 盘底
      addM(L,wall,H,cMat, 0,(W-wall)/2,0);                     // ±Y 长边壁
      addM(L,wall,H,cMat, 0,-(W-wall)/2,0);
      addM(wall,W-2*wall,H,cMat, (L-wall)/2,0,0);              // ±X 短边壁
      addM(wall,W-2*wall,H,cMat, -(L-wall)/2,0,0);
      const geo=new THREE.BufferGeometry();
      geo.setAttribute('position',new THREE.Float32BufferAttribute(seg.slice(),3));
      g.add(new THREE.LineSegments(geo, M.slotL));
      // 层缝: 盘口一圈浅色轮廓线, 让 8 层贴叠后仍能数清层数
      const zt0=H/2, a0=L/2, b0=W/2;
      const rim=new THREE.BufferGeometry();
      rim.setAttribute('position',new THREE.Float32BufferAttribute([
        -a0,-b0,zt0,  a0,-b0,zt0,  a0,-b0,zt0,  a0,b0,zt0,
         a0,b0,zt0,  -a0,b0,zt0,  -a0,b0,zt0,  -a0,-b0,zt0],3));
      g.add(new THREE.LineSegments(rim, M.rimL || M.slotL));
      // 光模块: 12 个竖放 (长轴沿盘 230 边; 金属→塑料→绿拉环, 拉环朝 -Y 端 ⇒ 转 90° 后朝世界 +X 操作侧)
      const side = pos[1] < tcy ? 'neg' : 'pos';
      const n_here = 0;
      PANS.push({group:g, n:n0, pos:pos, size:[L,W,H], side:side, mods:n_here});
      PAN_IDX[pos.map(v=>Math.round(v*10)/10).join('|')]=g;
      if(SIDS[si]) PANBY_ID[SIDS[si]]=g;
    });
  }
}

/* ---------- 单臂正运动学 (与 tools/web/tcp-ar.html urdfFK 同源) ---------- */
const URDF=D.urdf;
const m3mul=(a,b)=>{const o=[[0,0,0],[0,0,0],[0,0,0]];for(let i=0;i<3;i++)for(let j=0;j<3;j++){
  let s=0;for(let k=0;k<3;k++)s+=a[i][k]*b[k][j];o[i][j]=s;}return o;};
const mv=(a,v)=>[a[0][0]*v[0]+a[0][1]*v[1]+a[0][2]*v[2],a[1][0]*v[0]+a[1][1]*v[1]+a[1][2]*v[2],
                 a[2][0]*v[0]+a[2][1]*v[1]+a[2][2]*v[2]];
const rpy2R=(r,p,y)=>{const cr=Math.cos(r),sr=Math.sin(r),cp=Math.cos(p),sp=Math.sin(p),
  cy=Math.cos(y),sy=Math.sin(y);
  return [[cy*cp, cy*sp*sr-sy*cr, cy*sp*cr+sy*sr],
          [sy*cp, sy*sp*sr+cy*cr, sy*sp*cr-cy*sr],
          [-sp,   cp*sr,          cp*cr]];};
const axisRot=(ax,q)=>{const n=Math.hypot(ax[0],ax[1],ax[2])||1,x=ax[0]/n,y=ax[1]/n,z=ax[2]/n,
  c=Math.cos(q),s=Math.sin(q),C=1-c;
  return [[x*x*C+c,x*y*C-z*s,x*z*C+y*s],[y*x*C+z*s,y*y*C+c,y*z*C-x*s],[z*x*C-y*s,z*y*C+x*s,z*z*C+c]];};
function urdfFK(joints){
  const I=[[1,0,0],[0,1,0],[0,0,1]], Mx={world:{R:I,t:[0,0,0]}}; let qi=0;
  for(const j of (URDF.joints||[])){
    const par=Mx[j.parent]||{R:I,t:[0,0,0]};
    let R=rpy2R(j.rpy[0],j.rpy[1],j.rpy[2]); const tl=j.xyz.slice();
    if(j.type==='revolute'||j.type==='continuous'){
      const q=(joints&&joints[qi]!=null)?joints[qi]:0; qi++;
      R=m3mul(R,axisRot(j.axis,q));
    }
    const pr=mv(par.R,tl);
    Mx[j.child]={R:m3mul(par.R,R), t:[pr[0]+par.t[0],pr[1]+par.t[1],pr[2]+par.t[2]]};
  }
  return Mx;
}

/* ---------- 三层小架子车 (space/rack 600×450×750), 架顶放 16 只空方盘 ---------- */
(Object.values(D.racks||{}).filter(x=>x&&x.spec).length ? Object.values(D.racks).filter(x=>x&&x.spec) : [D.rack]).forEach(rk=>{
  if(rk && rk.spec){
    const sp=rk.spec, L=sp.L, W=sp.W, H=sp.H, pl=sp.plate, po=sp.post;
    const base=rk.pos_mm;                        // [x, y, -H] 地面
    const g=new THREE.Group(); g.position.set(base[0],base[1],base[2]); scene.add(g);
    const matPlate=new THREE.MeshStandardMaterial({color:0xdde5ee, roughness:.75});
    const matPost=new THREE.MeshStandardMaterial({color:0x7c8896, roughness:.6, metalness:.25});
    const matWheel=new THREE.MeshStandardMaterial({color:0x30373f, roughness:.85});
    const addM=(w,d,h,mat,x,y,z)=>{const m=box(w,d,h,mat); m.position.set(x,y,z); g.add(m); return m;};
    sp.levels.forEach(zt=>addM(L,W,pl,matPlate, 0,0, zt-pl/2));          // 三层层板 (顶面 = SPEC 高度)
    const px=L/2-sp.postInset-po/2, py=W/2-sp.postInset-po/2;
    [[-px,-py],[px,-py],[px,py],[-px,py]].forEach(([x,y])=>{
      addM(po,po,sp.levels[2]-40,matPost, x,y,(40+sp.levels[2])/2);
    });
    const wx=L/2-sp.casterInset, wy=W/2-sp.casterInset;
    [[-wx,-wy],[wx,-wy],[wx,wy],[-wx,wy]].forEach(([x,y])=>{
      const c=new THREE.Mesh(new THREE.CylinderGeometry(sp.casterD/2,sp.casterD/2,26,16), matWheel);
      c.position.set(x,y,sp.casterD/2); c.rotation.z=Math.PI/2; g.add(c);
    });
    PANS.rack={group:g, pos:base, n:rk.n_pans};
  }
});

/* ---------- 两臂: 关节链 (FK) → 圆柱臂段 + 关节球, 可随关节角实时更新 ---------- */
const ARM_PTS = [];
const ARM_CH = ['XMS5-R800-W4G3B4C_base','XMS5-R800-W4G3B4C_link1','XMS5-R800-W4G3B4C_link2',
                'XMS5-R800-W4G3B4C_link3','XMS5-R800-W4G3B4C_link4','XMS5-R800-W4G3B4C_link5',
                'XMS5-R800-W4G3B4C_link6','tool0','tool1'];
const ARM_RAD = [58,58,52,46,40,34,26,14];
const UNIT_Y = new THREE.Vector3(0,1,0), UNIT_Z = new THREE.Vector3(0,0,1);

function armPoints(q, base){
  const Mx=urdfFK(q), out=[];
  ARM_CH.forEach(jn=>{ const m=Mx[jn];
    if(m) out.push(new THREE.Vector3(m.t[0]*1000+base[0], m.t[1]*1000+base[1], m.t[2]*1000+base[2])); });
  return out;
}
function updateArm(arm){
  const pts=armPoints(arm.q, arm.base);
  arm.segs.forEach((sg,i)=>{
    const A=pts[i], B=pts[i+1], d=new THREE.Vector3().subVectors(B,A), len=d.length()||1;
    sg.mesh.scale.set(1, len/(sg.base||len), 1);
    sg.mesh.position.copy(A).addScaledVector(d,.5);
    sg.mesh.quaternion.setFromUnitVectors(UNIT_Y, d.clone().normalize());
  });
  arm.balls.forEach((b,i)=> b.position.copy(pts[i+1]));
  const tcp=pts[pts.length-1];
  arm.tcpMesh.position.copy(tcp);
  const dir=new THREE.Vector3().subVectors(tcp, pts[pts.length-2]).normalize();
  arm.tcp=[tcp.x,tcp.y,tcp.z];
  if(arm.mod){          // 末端吸盘+模块: 只跟 TCP 位置, 姿态固定世界系(吸嘴竖直⊥模块, 模块平放∥绿色模块)
    arm.mod.position.copy(tcp);
  }
  return tcp;
}
function buildArm(name, q, base){
  const arm={name, q:q.slice(), q0:q.slice(), base, segs:[], balls:[], tcpMesh:null, tool:null, tcp:null};
  const pts=armPoints(q, base);
  for(let i=0;i<pts.length-1;i++){
    const len=pts[i].distanceTo(pts[i+1])||1;
    const m=new THREE.Mesh(new THREE.CylinderGeometry(ARM_RAD[i], ARM_RAD[i], len, 14, 1, false), M.arm);
    scene.add(m); arm.segs.push({mesh:m, base:len});
  }
  for(let i=1;i<pts.length-2;i++){
    const m=new THREE.Mesh(i<5?new THREE.SphereGeometry(58,16,12):new THREE.SphereGeometry(30,12,8), M.armD);
    scene.add(m); arm.balls.push(m);
  }
  arm.tcpMesh=new THREE.Mesh(new THREE.SphereGeometry(15,12,8), M.tcp); scene.add(arm.tcpMesh);
  arm.tcpMesh.visible=false;      // 原来那个红球会盖住法兰, 现在法兰就是 TCP 标志
  // ---- 末端执行器: Festo OVEH + VAS-15 (真值同 /space/ee, 即 Festo 297464 样本) ----
  //   口径: 只表示执行器本身 —— 2026-12-12 老倪「删掉吸盘下面的黄色光模块占位, 显示比例不对」
  //   位姿: 世界对齐(吸嘴永远竖直), 不跟腕部姿态; 尺寸(mm): 法兰 ⌀63×12 · OVEH 107.3×50×49.6 · VAS-15 螺纹8 + 杯12
  const FL=12, FLD=63;                         // 法兰 ⌀63×12
  const OVL=107.3, OVW=50, OVH=49.6;           // OVEH
  const CUPT=8, CUPL=20, CUPD=15;              // VAS-15: 螺纹 8 / 总长 20 / 杯 ⌀15
  const MOUTH=FL+OVH+CUPL;                     // 盘口(吸嘴端面)离 TCP = 81.6
  const mf=new THREE.Group(); scene.add(mf);   // 世界对齐(吸嘴永远竖直)
  const matSteel=new THREE.MeshStandardMaterial({color:0x9aa6b2,metalness:.5,roughness:.4});
  const matBody =new THREE.MeshStandardMaterial({color:0x2a333f,roughness:.6,metalness:.15});
  const matRub  =new THREE.MeshStandardMaterial({color:0x1b2229,roughness:.85});
  // ① 机器人端法兰 ⌀63×12 (ISO 9409-1-50-4-M6)
  const fl=new THREE.Mesh(new THREE.CylinderGeometry(FLD/2,FLD/2,FL,32),matSteel);
  fl.rotation.x=Math.PI/2; fl.position.set(0,0,-FL/2); mf.add(fl);
  // ② OVEH 真空发生器本体
  const ov=new THREE.Mesh(new THREE.BoxGeometry(OVL,OVW,OVH),matBody);
  ov.position.set(0,0,-FL-OVH/2); mf.add(ov);
  const disp=new THREE.Mesh(new THREE.BoxGeometry(1.4,26,18),
    new THREE.MeshStandardMaterial({color:0x0f151b,roughness:.9}));
  disp.position.set(OVL/2+0.7,0,-FL-OVH/2+3); mf.add(disp);            // 2 位 LED 显示窗
  const q6=new THREE.Mesh(new THREE.CylinderGeometry(5,5,14,14),matSteel);
  q6.rotation.x=Math.PI/2; q6.position.set(-OVL/2+24,0,-FL-2); mf.add(q6);   // Q6 气源接头
  const m8=new THREE.Mesh(new THREE.BoxGeometry(11,18,16),
    new THREE.MeshStandardMaterial({color:0x111a22,roughness:.9}));
  m8.position.set(-OVL/2-4,0,-FL-OVH+20); mf.add(m8);                   // M8 8 针 R12 出线
  // ③ VAS-15 吸盘: G1/8 螺纹段 + ⌀15 平杯
  const thr=new THREE.Mesh(new THREE.CylinderGeometry(4.8,4.8,CUPT,14),matSteel);
  thr.rotation.x=Math.PI/2; thr.position.set(0,0,-FL-OVH-CUPT/2); mf.add(thr);
  const cup=new THREE.Mesh(new THREE.CylinderGeometry(CUPD/2*0.55,CUPD/2,CUPL-CUPT,24,1,false),matRub);
  cup.rotation.x=Math.PI/2; cup.position.set(0,0,-FL-OVH-CUPT-(CUPL-CUPT)/2); mf.add(cup);
  arm.mod = mf; arm.mouth = -MOUTH;            // 吸嘴端面 z (供需要时引用)
  ARM_PTS.push(arm); updateArm(arm);
  return arm;
}
const ARMS = {};
if(D.arms && D.arms.ok && D.arms.arms){
  for(const k of ['R','L']){
    const a=D.arms.arms[k]; if(!a) continue;
    ARMS[k]=buildArm(k, a.q_rad, a.base_mm);
  }
}


/* ---------- 上料动作 (24 步, 右臂): 规划数据 + IK + 播放 ---------- */
const matMetal=new THREE.MeshStandardMaterial({color:0xcdd5dd, roughness:.35, metalness:.55});
const matPlast=new THREE.MeshStandardMaterial({color:0x2b333d, roughness:.7});
const matRing =new THREE.MeshStandardMaterial({color:0x2ee05f, roughness:.55, emissive:0x0d5c25});
const matHole =new THREE.MeshStandardMaterial({color:0x0d2f16, roughness:.9});
const statEl=document.getElementById('stat');
let PLAN=null, MODMESH=[], KF=null, LOADGEN=0;
const PLAY={on:false, k:0, t:0, speed:6, lastT:0};

function makeModule(md, xyz){
  const g=new THREE.Group(), L=md.L, W=md.W, H=md.H, rh=md.ring_h;
  const xA=-L/2, xB=xA+L*md.fMetal, xC=xA+L*md.fPlast, xD=L/2;
  const bx=(x0,x1,h,mat,z)=>{ const m=new THREE.Mesh(new THREE.BoxGeometry(Math.max(1,x1-x0),W,h),mat);
    m.position.set((x0+x1)/2,0,z||0); g.add(m); };
  bx(xA,xB,H,matMetal); bx(xB,xC,H,matPlast); bx(xC,xD,rh,matRing,(rh-H)/2);
  const hole=new THREE.Mesh(new THREE.BoxGeometry(Math.max(1,(xD-xC)*0.9),W*0.46,1.2),matHole);
  hole.position.set((xC+xD)/2,0,(rh-H)/2+rh/2+0.5); g.add(hole);
  g.position.set(xyz[0],xyz[1],xyz[2]); scene.add(g); return g;
}

// 全部模块 mesh (堆叠盘每层 12 个都建, 便于看清是上料仓)
const MODALL=[], MODBY={}, MODBY_ID={};   // D.pan.mods 全部模块 + 位置索引 + id 索引
/* 盘是"横放"(组转 90°), 模块必须抵消这个旋转, 否则 149.7 的长边被转到 Y 向、整排顶出盘沿 */
function mountTo(obj, pan, wx, wy, wz){
  if(obj.parent!==pan) pan.attach(obj);
  const rz=pan.rotation.z||0, c=Math.cos(rz), s=Math.sin(rz);
  obj.rotation.set(0,0,-rz);
  const dx=wx-pan.position.x, dy=wy-pan.position.y;
  obj.position.set(dx*c+dy*s, -dx*s+dy*c, wz-pan.position.z);   // 世界差 → 盘的局部坐标系
}
if(D.pan && (D.pan.mods||[]).length){
  D.pan.mods.forEach(m=>{
    const g=makeModule(D.module, m.xyz); MODALL.push(g);
    const pz=m.pan_xyz||[m.pan[0],m.pan[1],20];
    MODBY[pz.map(v=>Math.round(v*10)/10).join('|')+'|'+m.k]=g;
    if(m.id) MODBY_ID[m.id]=g;
    const pm=PAN_IDX[pz.map(v=>Math.round(v*10)/10).join('|')];
    if(pm) mountTo(g, pm, m.xyz[0], m.xyz[1], m.xyz[2]);
  });
}
const JV=(URDF.joints||[]).filter(j=>j.type==='revolute'||j.type==='continuous');
const r3=a=>new THREE.Matrix3().set(a[0][0],a[0][1],a[0][2],a[1][0],a[1][1],a[1][2],a[2][0],a[2][1],a[2][2]);
function ikSolve(q0, target, iters){
  const q=q0.slice(), T=new THREE.Vector3(target[0],target[1],target[2]);
  for(let it=0; it<(iters||45); it++){
    const M0=urdfFK(q), t0=M0['tool1'].t;
    if(Math.hypot(t0[0]*1000-T.x, t0[1]*1000-T.y, t0[2]*1000-T.z)<2.5) break;
    for(let j=JV.length-1;j>=0;j--){
      const Mx=urdfFK(q), tp=Mx['tool1'].t;
      const tcp=new THREE.Vector3(tp[0]*1000, tp[1]*1000, tp[2]*1000);
      const jn=JV[j].child, par=JV[j].parent, mj=Mx[jn];
      if(!mj) continue;
      const o=new THREE.Vector3(mj.t[0]*1000, mj.t[1]*1000, mj.t[2]*1000);
      const Rp=r3((Mx[par]||{R:[[1,0,0],[0,1,0],[0,0,1]]}).R);
      const Rr=r3(rpy2R(JV[j].rpy[0],JV[j].rpy[1],JV[j].rpy[2]));
      const ax=new THREE.Vector3(JV[j].axis[0],JV[j].axis[1],JV[j].axis[2]).applyMatrix3(Rr).applyMatrix3(Rp).normalize();
      const v1=tcp.clone().sub(o), v2=T.clone().sub(o);
      if(v1.length()<1||v2.length()<1) continue;
      const ang=Math.atan2(new THREE.Vector3().crossVectors(v1,v2).dot(ax), v1.dot(v2));
      q[j]=Math.max(-3.0, Math.min(3.0, q[j]+Math.max(-0.35, Math.min(0.35, ang))));
    }
  }
  return q;
}
function tcpOf(q, base){
  const Mx=urdfFK(q), t=Mx['tool1'].t;
  return [t[0]*1000+base[0], t[1]*1000+base[1], t[2]*1000+base[2]];
}
function buildKeyframes(){
  const arm=ARMS['R']; if(!arm||!PLAN) return {kf:null};
  let q=arm.q.slice(); const out=[]; let worst=0, worstAt='';
  PLAN.steps.forEach(st=>st.wps.forEach(w=>{
    let best=ikSolve(q, w.xyz, 45), bestE=1e9;
    { const t=tcpOf(best, arm.base);
      bestE=Math.hypot(t[0]-w.xyz[0], t[1]-w.xyz[1], t[2]-w.xyz[2]); }
    if(bestE>3){                                // 难解的点再补两轮
      for(let r=0;r<2;r++){
        const qq=ikSolve(best, w.xyz, 70);
        const t=tcpOf(qq, arm.base);
        const e=Math.hypot(t[0]-w.xyz[0], t[1]-w.xyz[1], t[2]-w.xyz[2]);
        if(e<bestE){ bestE=e; best=qq; }
      }
    }
    q=best.slice();
    if(bestE>worst){ worst=bestE; worstAt='步'+st.i+' '+w.n; }
    out.push({step:st.i, wp:w.n, grip:w.grip, q:q.slice(), xyz:w.xyz, err:+bestE.toFixed(1)});
  }));
  return {kf:out, errMax:+worst.toFixed(1), errAt:worstAt};
}

const SIDES=[];            // 每侧一套: {arm, plan, items, kf, k, t, done}
let IKSIDES=null;          // 服务端预解的 IK (ik.json): 5000+ 点浏览器解太慢
function panKey(a){ return a.map(v=>Math.round(v*10)/10).join('|'); }
function buildItems(sd){
  const ITEMS=sd.items; ITEMS.length=0;
  sd.toolLen=(sd.plan && sd.plan.tool_len)||0;      // 末端执行器长 (法兰→吸嘴); 0 = 老规划(夹爪/TCP=抓取点)
  const steps=sd.plan.steps;
  steps.forEach((st,i)=>{
    if(st.kind==='pan' || st.kind==='tray'){
      const byid=(st.kind==='pan')?PANBY_ID:TRAYBY_ID;
      ITEMS.push({i, kind:st.kind, mesh:byid[st.pan.id]||null, pid:st.pan.id,
                  from:st.pan.from, to:st.pan.to, what:st.what, remove:!!st.remove, phase:st.phase,
                  clear:!!st.clear});
    }
  });
  const tmp=[];
  steps.forEach((st,i)=>{
    if(st.kind!=='mod') return;
    const m=(st.mod_id && MODBY_ID[st.mod_id]) || MODBY[panKey(st.pan_xyz_src||st.pan_xyz)+'|'+st.k] || null;
    const pm=(st.pan_id && PANBY_ID[st.pan_id])?PANBY_ID[st.pan_id]:null;
    const dm=(st.dst_pan_id && PANBY_ID[st.dst_pan_id])?PANBY_ID[st.dst_pan_id]:null;
    const load=(st.phase==='load');
    const off=[st.mod.xyz[0]-st.pan_xyz[0], st.mod.xyz[1]-st.pan_xyz[1], st.mod.xyz[2]-st.pan_xyz[2]];
    const from = load ? st.mod.xyz : st.slot.xyz;
    const to   = load ? st.slot.xyz : st.mod.xyz;
    tmp.push({i, kind:'mod', mesh:m, panMesh:pm, off, dstPan:dm, dstOff:off,
              startWorld: m?from:null, from, to,
              // 状态驱动所需: 源盘/目标盘/目标料盘槽位 —— 每帧按盘与料盘的实时位置重算世界坐标
              phase:st.phase, k:st.k||0, srcPanId:st.pan_id||null, dstPanId:st.dst_pan_id||null,
              trayId:st.slot&&st.slot.id, rc:st.slot&&st.slot.rc, wps:st.wps||[], side:sd.arm});
  });
  tmp.forEach(o=>ITEMS.push(o));
  ITEMS.sort((a,b)=>a.i-b.i);
  const byMesh=new Map();
  ITEMS.forEach(o=>{ if(!o.mesh) return; const a=byMesh.get(o.mesh)||[]; a.push(o); byMesh.set(o.mesh,a); });
  byMesh.forEach(arr=>{ arr.forEach((o,k)=>{
    const hm=(o.mesh.userData&&o.mesh.userData.home)?o.mesh.userData.home:null;
    o.prevTo=(k>0)?arr[k-1].to:(hm||o.from);
  });});
  sd.modMesh=ITEMS.filter(o=>o.kind==='mod'&&o.mesh).map(o=>o.mesh);
}
/* ════════ 动作序列 (老倪 2026-12-12) ════════
   动作1: 顶视相机扫描桌面 → 每只方盘(D#)/料盘(T#) 定位 + 编号
   动作2+: 双臂分区同时作业, 方盘绿色光模块 → tray 盘; 每件 吸住→抬50→移→降→摆
   数据: /space/tray/scene/task.json + task_ik.json (与服务端全流程同源; 每侧 24 件 = 桌面两只方盘全空 12+12) */
let TASK=null, TASKIKS=null, FULLPLAN=null, FULLIKS=null, SEQON=false, TAGS=[];
const seqEl=document.getElementById('seq'), seqList=document.getElementById('seqList'),
      seqSub=document.getElementById('seqSub');
function applyPlan(PL, IKS){
  LOADGEN++;                       // 作废任何正在跑的 loadPlan
  PLAN=PL;
  if(IKS!==undefined) IKSIDES=IKS;
  SIDES.length=0;
  (PL.sides||[]).forEach(sp=>{
    const sd={arm:sp.arm||sp.side, plan:sp, items:[], kf:null, k:0, t:0, done:false};
    buildItems(sd); SIDES.push(sd);
    sd.items.forEach(o=>{ if(o.kind==='mod'&&o.mesh&&o.mesh.parent!==scene){ scene.attach(o.mesh); } });
    if(sd.items.length){ try{ placeMods(sd, 0, 0, null); }catch(e){} }
  });
  (IKS||[]).forEach(k=>{ const sd=SIDES.find(x=>x.arm===k.side); if(sd) sd.kf=k.kf; });
}
/* —— 3D 编号牌 —— */
function mkTag(txt, bg, label){
  const c=document.createElement('canvas'); c.width=160; c.height=80;
  const g=c.getContext('2d');
  g.fillStyle=bg; g.beginPath();
  if(g.roundRect){ g.roundRect(8,8,144,64,16); } else { g.rect(8,8,144,64); }
  g.fill(); g.lineWidth=5; g.strokeStyle='rgba(255,255,255,.92)'; g.stroke();
  g.fillStyle='#fff'; g.font='bold 40px system-ui,sans-serif'; g.textAlign='center'; g.textBaseline='middle';
  g.fillText(txt,80,42);
  const tex=new THREE.CanvasTexture(c);
  // sizeAttenuation:false ⇒ 牌子按屏幕尺寸显示, 远近一样大 (现场小窗口也读得到)
  const sp=new THREE.Sprite(new THREE.SpriteMaterial({map:tex, transparent:true, depthTest:false, sizeAttenuation:false}));
  sp.scale.set(0.030,0.015,1); sp.visible=false; sp.userData.label=label||txt;
  scene.add(sp); TAGS.push(sp); return sp;
}
function mkNumPlane(txt){
  const c=document.createElement('canvas'); c.width=160; c.height=80;
  const g=c.getContext('2d'); g.clearRect(0,0,160,80);
  // 小标签底 + 深色数字: 49MM 宽的模块面在默认视角只有十几像素, 纯描边数字会糊
  g.fillStyle='rgba(250,252,255,.93)';
  const r=12,w=132,h=64,x0=(160-w)/2,y0=(80-h)/2;
  g.beginPath(); g.moveTo(x0+r,y0); g.arcTo(x0+w,y0,x0+w,y0+h,r); g.arcTo(x0+w,y0+h,x0,y0+h,r);
  g.arcTo(x0,y0+h,x0,y0,r); g.arcTo(x0,y0,x0+w,y0,r); g.closePath(); g.fill();
  g.lineWidth=4; g.strokeStyle='rgba(9,40,66,.55)'; g.stroke();
  g.font='bold 58px system-ui,Segoe UI,Arial,sans-serif'; g.textAlign='center'; g.textBaseline='middle';
  g.fillStyle='#06263f'; g.fillText(txt,80,43);
  const tex=new THREE.CanvasTexture(c); tex.anisotropy=8;
  const m=new THREE.Mesh(new THREE.PlaneGeometry(44,22),
    new THREE.MeshBasicMaterial({map:tex,transparent:true,depthWrite:false,side:THREE.DoubleSide}));
  return m;                                  // PlaneGeometry 法线本来就 +Z (朝上), 不要再转 x
}
/* 方盘自动编号: 数字直接贴在「盘中那个模块的上表面」(朝上, 字号小) */
function paintPanNumbers(pans){
  (pans||[]).forEach(p=>{
    const g=PANBY_ID[p.id]||PAN_IDX[(p.xyz||[]).map(v=>Math.round(v*10)/10).join('|')];
    if(!g||g.userData.num) return; g.userData.num=1;
    const sp=D.pan.spec, n=sp.nCol||12, mW=sp.modW||22.58, mH=sp.modH||10, H=sp.H||40, GP=2.0, pt=mW+GP;
    const lx=-n*pt/2+mW/2+Math.floor(n/2)*pt;          // 中间那一槽
    const lz=H/2-mH/2-4.0+mH/2+0.35;                    // 模块上表面 +0.35
    const wrap=new THREE.Group(); wrap.rotation.z=-(g.rotation.z||0); wrap.position.set(lx,0,lz);
    wrap.userData.numWrap=true;
    const txt=String(p.no!=null?p.no:(p.label||'')).replace(/[^0-9]/g,'')||String(p.label||'');
    wrap.add(mkNumPlane(txt)); g.add(wrap);
  });
}
function buildTags(){
  if(TAGS.length || !TASK) return;
  paintPanNumbers(TASK.pans||[]);   // 方盘编号画在模块表面 (不再挂浮动牌子)
  (TASK.trays||[]).forEach(t=>{ const s=mkTag(t.label,'rgba(11,127,139,.95)','料盘 '+t.label);
    s.position.set(t.xyz[0],t.xyz[1],t.xyz[2]+95); s.userData.kind='tray'; });
}
/* —— 左侧动作清单 —— */
function layoutLeft(){          // 左侧竖排: 序列按钮 → 状态条 → 动作清单, 按实际高度往下排
  const b=document.getElementById('btns'); if(!b) return;
  const stage=document.getElementById('stage')||document.body;
  const y0=stage.getBoundingClientRect().top;        // 页面坐标 → #stage 内的 top
  const rel=el=>Math.round(el.getBoundingClientRect().bottom-y0);
  const sb=document.getElementById('seqbtns');
  const top=rel(b)+8;
  if(sb) sb.style.top=top+'px';
  const st=document.getElementById('stat'), sq=document.getElementById('seq');
  const sbt=(sb? rel(sb): rel(b))+8;
  if(st) st.style.top=sbt+'px';
  if(sq){
    const stb=((st && st.style.display!=='none') ? rel(st) : sbt)+8;
    sq.style.top=stb+'px'; sq.style.maxHeight='calc(100% - '+(stb+14)+'px)';
  }
}
window.addEventListener('resize',()=>setTimeout(layoutLeft,60));
setTimeout(layoutLeft,0); setTimeout(layoutLeft,150); setTimeout(layoutLeft,500); setTimeout(layoutLeft,1200);
// 首帧时 #stage 可能还没排版(宽高为 0) ⇒ 取景算错/画布空白; 排版完再触发一次 resize
setTimeout(()=>{ try{ window.dispatchEvent(new Event('resize')); }catch(e){} },350);
// 工具条按钮换行/字体加载会改高度 ⇒ 用 ResizeObserver 跟着重排, 不然左侧会留一条空档
try{ const _ro=new ResizeObserver(()=>layoutLeft());
  ['btns','seqbtns','stat'].forEach(id=>{ const el=document.getElementById(id); if(el) _ro.observe(el); });
}catch(e){}
fetch('/space/tray/scene/task.json',{cache:'no-store'}).then(r=>r.json())
  .then(t=>{ try{ paintPanNumbers(t.pans||[]); draw(true); }catch(e){} }).catch(()=>{});

function seqBuild(T){
  const head='<span class="ph">摆盘</span> 方盘 D1/D2/D3/D4 → 料盘 T1/T2 · 位姿来自 ① 视觉引导 · 两侧并行不交叉';
  const rows=[{h:head}];
  T.sides.forEach(sp=>{ (sp.steps||[]).forEach((st,j)=>{
    rows.push({h:'<span class="ph">'+String(j+1).padStart(2,'0')+'</span> <b>'+sp.side+'</b> '+st.what,
               side:sp.side, step:st.i});
  });});
  seqList.innerHTML=rows.map(o=>'<li'+(o.side?' data-side="'+o.side+'" data-step="'+o.step+'"':' data-head="1"')+'>'+o.h+'</li>').join('');
  seqSub.textContent='· 两侧并行 · 每件抬 '+T.up_mm+'mm · 不交叉 · 共 '+T.n_mod+' 件';
  seqEl.style.display='block'; SEQON=true; layoutLeft();
}
let _seqLast='';
function seqSync(){
  if(SIDES.length && SIDES.every(s=>s.done)){          // 全部收工 → 清单整体转"已完成"
    if(_seqLast!=='ALLDONE'){ _seqLast='ALLDONE';
      [...seqList.children].forEach(li=>{ li.classList.remove('cur'); li.classList.add('done'); }); }
    return;
  }
  const cur={};
  SIDES.forEach(sd=>{ if(sd.kf&&!sd.done){ const st=sd.kf[Math.min(sd.k,sd.kf.length-1)].step;
    if(st!=null && (cur[sd.arm]==null || st>cur[sd.arm])) cur[sd.arm]=st; } });
  const sig=Object.keys(cur).sort().map(k=>k+cur[k]).join(',')+'|'+SIDES.map(s=>s.done?1:0).join('');
  if(sig===_seqLast) return; _seqLast=sig;
  [...seqList.children].forEach(li=>{
    li.classList.remove('cur','done');
    if(li.dataset.head){ li.classList.add('done'); return; }
    const side=li.dataset.side, step=+li.dataset.step, c=cur[side];
    if(c==null) return;
    if(step<c) li.classList.add('done'); else if(step===c) li.classList.add('cur');
  });
  const c=seqList.querySelector('li.cur'); if(c && c.scrollIntoView) c.scrollIntoView({block:'nearest'});
}
async function scanPhase(T){
  seqEl.style.display='block';
  const head=seqList.querySelector('li[data-head]'); if(head) head.classList.add('cur');
  setView('top');
  statEl.textContent='顶视相机 扫描中 … 在桌面找方盘与料盘';
  buildTags();
  for(let i=0;i<TAGS.length;i++){
    TAGS[i].visible=true;
    statEl.textContent='顶视相机: 识别到 '+TAGS[i].userData.label+' @ '+
      TAGS[i].position.toArray().slice(0,2).map(v=>Math.round(v)).join(' / ');
    draw(true);
    await new Promise(r=>setTimeout(r,340));
  }
  if(head){ head.classList.remove('cur'); head.classList.add('done'); }
  statEl.textContent='扫描完成: 方盘 '+T.pans.length+' 只 ('+T.pans.map(p=>p.label).join(',')
    +') · 料盘 '+T.trays.length+' 只 ('+T.trays.map(t=>t.label).join(',')+') · '+T.n_mod+' 件待摆';
  await new Promise(r=>setTimeout(r,520));
}
async function runTask(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动动作序列'; return; }
  try{
    /* ① 视觉检查: 托盘哪些槽有件 → 只往空槽摆 */
    const occ=trayOccupancy(), av=panAvail();
    paintSlotMarks(occ);
    const t1=occ.R||{busy:'?',free:30}, t2=occ.L||{busy:'?',free:30};
    const src=panSources();
    const nR=Math.max(0,Math.min(t1.free, src.R.length)), nL=Math.max(0,Math.min(t2.free, src.L.length));
    statEl.textContent='视觉检查: T1 已占 '+(t1.busy??'?')+'/30 (空 '+t1.free+') · T2 已占 '+(t2.busy??'?')+'/30 (空 '+t2.free+')'
      +' · 方盘可取 R'+src.R.length+'/L'+src.L.length+' → 只往空槽摆 '+nR+'/'+nL+' 件';
    if(nR+nL===0){
      const home={R:[650,50,5],L:[650,450,5]}, off=[];
      for(const sd of ['R','L']){
        const g=TRAYBY_ID[(sd==='R'?'R_tray1':'L_tray1')]; if(!g) continue;
        const h=home[sd];
        if(Math.abs(g.position.x-h[0])>20||Math.abs(g.position.y-h[1])>20||Math.abs(g.position.z-h[2])>20) off.push('T'+(sd==='R'?1:2));
      }
      let why='没有「空槽+有件」的可摆对';
      if(off.length) why='盘 '+off.join('/')+' 不在桌面位 (在别处/车上) → 先做 ⑦ 下车';
      else if(src.R.length+src.L.length===0) why='方盘里没有件了 → 先做 ③ 换盘 (架顶满盘上桌)';
      else if(t1.free+t2.free===0) why='两只 tray 都摆满了 → 先做 ⑤ 上车';
      statEl.textContent+=' | '+why; return;
    }
    await new Promise(r=>setTimeout(r,1400));      // 让「绿=有件 / 青=空槽」标记停 1.4s 可看
    /* ② 按空槽规划 (蛇形槽序 + 件就近) */
    const q='?occ=R:'+t1.mask.toString(16)+',L:'+t2.mask.toString(16)+'&n='+nR+','+nL
      +'&src='+encodeURIComponent(src.R.join(';')+';'+src.L.join(';'))+'&t='+Date.now();
    TASK=null;
    statEl.textContent+=' | 取摆盘规划 …';
    const r=await fetch('/space/tray/scene/task.json'+q,{cache:'no-store'});
    TASK=await r.json(); if(!TASK.ok) throw new Error(TASK.err||'task ok=false');
    const ir=await fetch('/space/tray/scene/task_ik.json'+q,{cache:'no-store'});
    const ij=await ir.json(); if(!ij.ok) throw new Error(ij.err||'ik ok=false');
    TASKIKS=ij.sides;
    const e=ij.sides.map(k=>k.side+' IK '+k.errMax.toFixed(1)+'mm').join(' · ');
    seqBuild(TASK); seqSub.textContent+=' · '+e+' · 只填空槽';
    if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
    clearSlotMarks();
    applyPlan(TASK, TASKIKS);
    resetItems();
    await scanPhase(TASK);
    setView('iso');
    playPlan();
  }catch(e){ statEl.textContent='动作序列失败: '+e.message; }
}
async function restoreFull(){
  if(!FULLPLAN){
    const r=await fetch('/space/tray/scene/plan.json',{cache:'no-store'}); FULLPLAN=await r.json();
    const ir=await fetch('/space/tray/scene/ik.json',{cache:'no-store'}); const ij=await ir.json(); FULLIKS=ij.sides;
  }
  PLAY.on=false; applyPlan(FULLPLAN, FULLIKS); resetItems(); TAGS.forEach(t=>t.visible=false);
  seqEl.style.display='none'; SEQON=false;
  statEl.textContent='已切回全流程规划 ('+FULLPLAN.n+' 步)';
}

async function loadPlan(){
  const gen=++LOADGEN;
  try{
    const r=await fetch('/space/tray/scene/plan.json',{cache:'no-store'});
    if(!r.ok) throw new Error('HTTP '+r.status);
    const PL=await r.json();
    if(!PL.ok) throw new Error(PL.err||'plan ok=false');
    if(gen!==LOADGEN) return;               // 任务序列已接管 ⇒ 这次加载作废
    PLAN=PL; SIDES.length=0;
    (PL.sides||[]).forEach(sp=>{
      const sd={arm:sp.arm, plan:sp, items:[], kf:null, k:0, t:0, done:false};
      buildItems(sd); SIDES.push(sd);
      // 模块一律脱离父级, 由 placeMods 逐帧给世界坐标 (挂父级会随盘漂)
      sd.items.forEach(o=>{ if(o.kind==='mod'&&o.mesh&&o.mesh.parent!==scene){ scene.attach(o.mesh); } });
      if(sd.items.length){ try{ placeMods(sd, 0, 0, null); }catch(e){} }
    });
    for(let a=0; a<3 && !IKSIDES; a++){        // 服务重启/冷解算窗口内会 500, 重试 3 次
      try{
        const ir=await fetch('/space/tray/scene/ik.json',{cache:'no-store'});
        if(ir.ok){ const ij=await ir.json(); if(ij.ok && ij.sides) IKSIDES=ij.sides; }
      }catch(e){}
      if(!IKSIDES) await new Promise(r=>setTimeout(r,900));
    }
    if(gen!==LOADGEN) return;               // 期间点了「动作序列」⇒ 不覆盖状态栏
    let e1='';
    if(IKSIDES){ IKSIDES.forEach(k=>{ const sd=SIDES.find(x=>x.arm===k.side); if(sd){ sd.kf=k.kf; e1+=' '+k.side+' IK '+k.errMax.toFixed(1)+'mm'; } }); }
    FULLPLAN=PL; FULLIKS=IKSIDES;
    statEl.textContent='规划就绪: '+PL.n+' 步 (上料 '+PL.n_mod_load+' + 倒盘 '+PL.n_mod_back
      +') · 双臂对称 ·'+(e1||' IK 未就绪')+' · 点「▶ 播放全流程」';
    if(typeof renderCard==='function') renderCard();
  }catch(e){ statEl.textContent='规划数据取不到: '+e.message; }
}

const WPN=['approach','pick','lift','over','place','retreat'];
/* ─────────── 模块位置 = 状态驱动 ───────────
   不把模块挂到盘/料盘父级上 (挂父级 + 每帧重算会把模块钉在世界坐标, 盘一走就脱开 → 看着像漂浮)。
   改为: 每帧按「当前步 + 盘/料盘的实时位姿」直接算模块世界坐标, 状态只有三种:
     · 还在源盘里      → 方盘槽位
     · 已经放进 target  → 料盘槽位 (上料) / 目标方盘槽位 (下料)
     · 正在这一步的行程中 → 沿 wps 插值 (抓/抬/移到对准段跟 TCP)
   ───────────────────────────────────────────── */
function panSlotWorld(panId, k){
  const g=PANBY_ID[panId]; if(!g) return null;
  const sp=D.pan.spec, n=sp.nCol||12, mW=sp.modW||22.58, mH=sp.modH||10, H=sp.H||40, fl=sp.floor||4;
  const GP=2.0, pt=mW+GP;                     // 与 python 侧 GAP_PAN 一致
  const lx=-n*pt/2 + mW/2 + k*pt;             // 沿盘长边(局部 X) 排; 与 python 侧同式
  const lz=H/2 - mH/2 - 4.0;                  // 模块顶面贴近盘口
  const rz=g.rotation.z||0, c=Math.cos(rz), s=Math.sin(rz);
  return [g.position.x + lx*c, g.position.y + lx*s, g.position.z + lz];
}
function traySlotWorld(trayId, rc){
  const g=TRAYBY_ID[trayId]; if(!g||!rc) return null;
  const sp=D.tray.spec, mX=sp.mX, mY=sp.mY, gap=sp.gap, nX=sp.nX, nY=sp.nY;
  const spanX=nX*mX+(nX-1)*gap, spanY=nY*mY+(nY-1)*gap;
  const lx=-spanX/2+mX/2+rc[0]*(mX+gap), ly=-spanY/2+mY/2+rc[1]*(mY+gap);
  const rz=g.rotation.z||0, c=Math.cos(rz), s=Math.sin(rz);
  return [g.position.x+lx*c-ly*s, g.position.y+lx*s+ly*c, g.position.z + 1.0];  // 坐在 2mm 底板上, 顶面与盘沿齐平
}
/* ── 视觉检查: 数当前 tray 槽位谁有件 / 桌面方盘还剩几件 (只读, 不动件) ── */
const VIS_MARKS=new THREE.Group(); VIS_MARKS.name='visMarks'; scene.add(VIS_MARKS);
function modMeshes(){
  const out=[];
  scene.traverse(m=>{ if(m.isGroup&&m.children.filter(c=>c.isMesh).length===4&&m.visible) out.push(m); });
  return out;
}
function wpos(m){ const v=new m.position.constructor(); m.getWorldPosition(v); return [v.x,v.y,v.z]; }
function trayOccupancy(){
  const res={}, TID={R:'R_tray1', L:'L_tray1'}, pts=modMeshes().map(wpos);
  for(const sd of ['R','L']){
    const tid=TID[sd], sp=D.tray.spec;
    if(!TRAYBY_ID[tid]) continue;
    let mask=0, busy=0;
    for(let r=0;r<sp.nX;r++) for(let c=0;c<sp.nY;c++){
      const p=traySlotWorld(tid,[r,c]); if(!p) continue;
      const hit=pts.some(q=>Math.abs(q[0]-p[0])<9&&Math.abs(q[1]-p[1])<9&&Math.abs(q[2]-p[2])<7);
      if(hit){ mask|=(1<<(r*sp.nY+c)); busy++; }
    }
    res[sd]={tid, mask, busy, free:sp.nX*sp.nY-busy};
  }
  return res;
}
function panAvail(){
  /* 桌面 4 只方盘里还剩几件 (按「离哪只桌面盘最近」归属, 防止矩形窗口互相吃件) */
  const res={R:0,L:0};
  const tabs=(D.pan&&D.pan.stack_pos?D.pan.stack_pos:[]).filter(s=>s.on==='table');
  if(!tabs.length) return res;
  for(const p of modMeshes().map(wpos)){
    if(p[2]<26||p[2]>45) continue;                       // 只在方盘件层
    let best=null, bd=1e9;
    for(const s of tabs){
      const dx=Math.abs(p[0]-s.xyz[0]), dy=Math.abs(p[1]-s.xyz[1]);
      if(dx>170||dy>160) continue;
      const d=dx*dx+dy*dy; if(d<bd){ bd=d; best=s; }
    }
    if(best) res[best.xyz[1]<250?'R':'L']++;
  }
  return res;
}
function panSources(){
  /* 视觉检查第二件: 桌面方盘里此刻真有哪些件 (id@盘:k), 报给服务端当摆盘源 */
  const tabs=(D.pan&&D.pan.stack_pos?D.pan.stack_pos:[]).filter(s=>s.on==='table');
  const sp=D.pan.spec, N=12, pt=sp.modW+2.0;
  const idOf=new Map(); Object.entries(MODBY_ID||{}).forEach(([id,m])=>idOf.set(m,id));
  const out={R:[],L:[]};
  if(!tabs.length) return out;
  for(const m of modMeshes()){
    const id=idOf.get(m); if(!id) continue;
    const p=wpos(m);
    if(p[2]<26||p[2]>45) continue;                       // 只认方盘件那一层
    let best=null,bd=1e9,bk=-1;
    for(const st of tabs){
      for(let k=0;k<N;k++){
        const lx=-N*pt/2+sp.modW/2+k*pt;                 // 桌面盘 rz=90° ⇒ 沿 y 排
        const x=st.xyz[0], y=st.xyz[1]+lx, z=st.xyz[2]+sp.H/2-sp.modH/2-4.0;
        const d=(p[0]-x)*(p[0]-x)+(p[1]-y)*(p[1]-y)+(p[2]-z)*(p[2]-z);
        if(d<bd){ bd=d; best=st; bk=k; }
      }
    }
    if(best&&bd<900) out[best.xyz[1]<250?'R':'L'].push(id+'@'+best.id+':'+bk);   // 30mm 内算这个槽
  }
  return out;
}
function paintSlotMarks(occ){
  while(VIS_MARKS.children.length){ const o=VIS_MARKS.children.pop(); VIS_MARKS.remove(o); o.geometry.dispose(); o.material.dispose(); }
  const sp=D.tray.spec;
  for(const sd of ['R','L']){ const o=occ[sd]; if(!o) continue;
    for(let r=0;r<sp.nX;r++) for(let c=0;c<sp.nY;c++){
      const p=traySlotWorld(o.tid,[r,c]); if(!p) continue;
      const busy=!!((o.mask>>(r*sp.nY+c))&1);
      const g=new THREE.Mesh(new THREE.PlaneGeometry(140,33),
        new THREE.MeshBasicMaterial({color:busy?0x22c55e:0x22d3ee,transparent:true,
          opacity:busy?0.92:0.5,side:THREE.DoubleSide,depthWrite:false}));
      g.rotation.x=-Math.PI/2; g.position.set(p[0],p[1],p[2]+4.2); VIS_MARKS.add(g);
    } }
}
window.__T={trayOccupancy:()=>trayOccupancy(),panAvail:()=>panAvail()};
window.__HM=()=>handoverMoves();
window.__P=()=>({pans:Object.entries(PANBY_ID).map(([id,g])=>[id,Math.round(g.position.x),Math.round(g.position.y),Math.round(g.position.z)]),
                 trays:Object.entries(TRAYBY_ID).map(([id,g])=>[id,Math.round(g.position.x),Math.round(g.position.y),Math.round(g.position.z)])});
function clearSlotMarks(){ while(VIS_MARKS.children.length){ const o=VIS_MARKS.children.pop(); VIS_MARKS.remove(o); o.geometry.dispose(); o.material.dispose(); } }
function wpsAt(o, idx, f, tcp, tl){
  tl=tl||0;
  const w=o.wps; if(!w.length) return null;
  const i1=Math.max(0, Math.min(w.length-1, idx)), i2=Math.min(w.length-1, i1+1);
  const a=w[i1].xyz, b=w[i2].xyz, t=(idx>=w.length-1)?1:f;
  let p=[a[0]+(b[0]-a[0])*t, a[1]+(b[1]-a[1])*t, a[2]+(b[2]-a[2])*t];
  if(tcp && (w[i1].n==='pick'||w[i1].n==='lift'||w[i1].n==='over'||w[i1].n==='compl')) p=[tcp.x,tcp.y,tcp.z];
  if(tl) p=[p[0],p[1],p[2]-tl];          // 工件挂在吸嘴端面 = 法兰 - 工具长
  return p;
}
function placeMods(sd, k, f, tcp){
  const kf=sd.kf; if(!kf) return;
  const cur=kf[k], si=cur.step-1, idx=WPN.indexOf(cur.wp);
  sd.items.forEach(o=>{
    if(o.kind!=='mod' || !o.mesh) return;
    let p=null;
    if(o.i===si){                                  // 正在搬这一个
      p=wpsAt(o, idx, f, tcp, sd.toolLen) || o.from;
    } else if(o.i<si){                             // 已搬完 → 停在目标
      p = (o.phase==='load') ? traySlotWorld(o.trayId, o.rc) : panSlotWorld(o.dstPanId, o.k);
      if(!p) p=o.to;
    } else {                                       // 还没轮到 → 在源里
      p = (o.phase==='load') ? panSlotWorld(o.srcPanId, o.k) : traySlotWorld(o.trayId, o.rc);
      if(!p) p=o.from;
    }
    o.mesh.position.set(p[0], p[1], p[2]);
    o.mesh.visible = true;                         // 被「清空/下车」隐藏过的件, 一上料就要现身 (否则盘子里看不见)
  });
}
/* 盘里属于这只盘的光模块 (第一次调用时抓基线偏移, 之后每帧跟随) */
function panKids(o){
  if(!o._kids){
    const p=o.mesh.position;
    const isTray=(o.kind==='tray');                       // 料盘 545×380 里装 30 件; 方盘 315×230 里装 12 件
    const hx=isTray?290:170, hy=isTray?200:175;
    o._kids=[];
    scene.traverse(m=>{
      if(!(m.isGroup&&m.children.length===4&&m.children.every(x=>x.isMesh))) return;
      if(m.userData._pclaim) return;
      const d=m.position, dz=d.z-p.z;
      const inZ = isTray ? (dz>=-2 && dz<=12) : (Math.abs(dz-11)<=8);   // 方盘: 盘心→件心 11mm (不抓上下层)
      if(Math.abs(d.x-p.x)<=hx && Math.abs(d.y-p.y)<=hy && inZ){
        m.userData._pclaim=1;
        o._kids.push({m:m, off:[d.x-p.x, d.y-p.y, d.z-p.z]});
      }
    });
  }
  const p=o.mesh.position;
  o._kids.forEach(k=>k.m.position.set(p.x+k.off[0], p.y+k.off[1], p.z+k.off[2]));
}
function setMods(sd, k, f, tcp){
  const kf=sd.kf, cur=kf[k], si=cur.step-1, idx=WPN.indexOf(cur.wp);
  placeMods(sd, k, f, tcp);
  sd.items.forEach(o=>{
    if(o.kind==='mod' || !o.mesh) return;          // 只剩盘 / 料盘
    let p=null;
    if(o.i<si) p=o.to;
    else if(o.i>si) p=o.prevTo||o.from;
    else if(o.kind==='tray'){
      // 料盘不跟夹爪走: 加盘步一开始就出现在槽位, 拆盘步过了 place 才抬走
      p = (idx>=1) ? o.to : o.from;
    } else {
      const hand = ((idx===2)||(idx===3)||(idx===1&&f>0.85)||(idx===4&&f<1));
      if(hand) p = tcp ? [tcp.x,tcp.y,(o.kind==='pan'? tcp.z-(sd.toolLen||0) : tcp.z)] : o.from;
      else if(idx>=4) p=o.to;
      else p=o.from;
    }
    o.mesh.position.set(p[0], p[1], p[2]);
    if(o.kind==='tray') o.mesh.visible = o.remove ? !(o.i<si) : (o.i<=si);
    if(o.kind==='pan'||o.kind==='tray') panKids(o);          // 满盘里的件跟着盘整体搬
  });
}
function finishSide(sd){
  sd.items.forEach(o=>{ if(!o.mesh) return;
    if(o.kind==='mod'){
      const p=(o.phase==='load') ? traySlotWorld(o.trayId,o.rc) : panSlotWorld(o.dstPanId,o.k);
      if(p) o.mesh.position.set(p[0],p[1],p[2]);
      return; }
    o.mesh.position.set(...o.to);
    if(o.kind==='tray') o.mesh.visible = !o.remove;
    if(o.kind==='pan'||o.kind==='tray') panKids(o);
    if(o.clear && o._kids) o._kids.forEach(k=>{ k.m.visible=false; });   // 下车: 盘到桌面后直接清空, 不倒回方盘
    if(o.kind==='mod' && o.mesh) o.mesh.visible = true;
  });
  const arm=ARMS[sd.arm]; if(arm){ arm.q=arm.q0.slice(); updateArm(arm); }
}
function ageStamp(){ PLAY.lastDraw=performance.now(); }
function advance(dt){
  let allDone=true, txt=[];
  SIDES.forEach(sd=>{
    if(sd.done) return;
    const kf=sd.kf;
    const a=kf[sd.k], b=kf[Math.min(sd.k+1,kf.length-1)];
    const d=Math.hypot(a.xyz[0]-b.xyz[0],a.xyz[1]-b.xyz[1],a.xyz[2]-b.xyz[2]);
    const dur=Math.max(240/PLAY.speed, (d/(300*PLAY.speed))*1000);
    sd.t+=dt;
    const f=Math.min(1, sd.t/dur);
    const arm=ARMS[sd.arm];
    if(arm){ arm.q=a.q.map((v,i)=>v+(b.q[i]-v)*f); }
    const tcp=arm?updateArm(arm):null;
    setMods(sd, sd.k, f, tcp);
    const st=sd.plan.steps[a.step-1]||{};
    txt.push(sd.arm+' 步'+a.step+'/'+sd.plan.n+' '+((st.kind==='mod')?((st.phase==='unload')?'倒盘':'摆盘'):(st.what||a.wp)));
    if(f>=1){
      sd.k++; sd.t=0;
      if(sd.k>=kf.length-1){ sd.k=kf.length-1; sd.done=true; finishSide(sd); }
    }
    if(!sd.done) allDone=false;
  });
  statEl.textContent='▶ ×'+PLAY.speed+' · '+txt.slice(0,2).join('  |  ');
  if(SEQON) seqSync();
  draw();
  return allDone;
}
function tick(now){
  if(!PLAY.on) return;
  if(!PLAY.lastT) PLAY.lastT=now;
  const dt=Math.min(90, now-PLAY.lastT); PLAY.lastT=now;
  const allDone=advance(dt);
  if(allDone){
    PLAY.on=false;
    statEl.textContent = (PLAN.task==='下车')
      ? '完成: 空 tray 盘已回到桌面原位 (每侧 1 盘)'
      : (PLAN.task==='上车')
      ? '完成: 满 tray 已上蓝色箱式小车 (落在车上 tray 上面, 叠放; 每侧 1 盘 30 件)'
      : (PLAN.task==='补满')
      ? '完成: tray 补满 · 每侧 6 件 → 第3排 6 个空槽 (双侧并行 · 每件抬 '+PLAN.up_mm+'mm)'
      : (PLAN.task==='换盘')
      ? '完成: 换盘 · 空方盘已上架子车中层 · 架顶满盘已上桌面方盘位 (双侧并行 · 每步抬 '+PLAN.up_mm+'mm)'
      : (PLAN.n_mod_load==null)
      ? '完成: 动作序列 '+PLAN.n_mod+' 件 · 方盘→tray 摆盘 (双侧并行 · 每件抬 '+PLAN.up_mm+'mm · 不交叉)'
      : '完成: 双臂各上料 '+PLAN.n_mod_load/2+' 个 → 6 只 tray 满 → 倒盘 '+PLAN.n_mod_back/2
        +' 个回空方盘 (空盘取自架子车, 满盘回存货位) · 全程无漂浮';
    draw(); return;
  }
  requestAnimationFrame(tick);
}
function resetItems(){
  SIDES.forEach(sd=>{
    sd.k=0; sd.t=0; sd.done=false;
    sd.items.forEach(o=>{ if(!o.mesh) return;
      if(o.kind==='mod') return;               // 模块由 placeMods 按状态摆回源盘
      o.mesh.position.set(...o.from);        // 盘的起点 = 这次规划里的真实起点 (不要回 home: 盘被搬过之后 home 就过时了)
      if(o.kind==='tray') o.mesh.visible=false;
    });
    if(sd.items.length && sd.kf){ try{ placeMods(sd, 0, 0, null); }catch(e){} }
  });
  resetPanClaims();
  /* 只把「本步规划里的盘」摆好; 其它盘保持当前所在位置 (否则换盘搬过的盘会被全部拉回 home, 垛层就白算了) */
  const inPlan=new Set();
  SIDES.forEach(sd=>sd.items.forEach(o=>{ if(o.kind==='pan'||o.kind==='tray') inPlan.add(o.mesh); }));
  TRAYS.forEach(t=>{ const g=t.group||t; if(inPlan.has(g)||!g.userData||!g.userData.home) return;
    g.visible=((g.userData.lvl||0)===0); });
  ['R','L'].forEach(k=>{ const a=ARMS[k]; if(a){ a.q=a.q0.slice(); updateArm(a); } });
}
function playPlan(){
  if(!PLAN){ statEl.textContent='还没有规划数据 (plan.json 没取到)'; return; }
  if(PLAY.on){ PLAY.on=false; return; }
  if(!SIDES.length){ statEl.textContent='没有可播的规划'; return; }
  if(SIDES.some(s=>!s.kf)){ statEl.textContent='IK 未就绪 (ik.json): 刷新一下, 服务端正在解'; return; }
  resetItems();
  PLAY.lastT=0; PLAY.on=true;
  statEl.textContent='▶ ×'+PLAY.speed+' 双臂同时播放 ('+PLAN.n+' 步)';
  requestAnimationFrame(tick);
}
if(QS.get('lite')==='1'){ statEl.textContent='只读画面 (lite) · 未加载 plan/ik'; }   // HMI 侧窗: 只要静态几何
else loadPlan();
document.getElementById('bPlay').onclick=()=>playPlan();
document.getElementById('bTask').onclick=()=>runTask();

/* ── 视觉引导 (上料的第一步): 顶视相机扫描 → 方盘/料盘/模块位姿 + 编号, 不动机械臂 ── */
let BEAM=null;
function mkBeam(){
  if(BEAM) return BEAM;
  const m=new THREE.Mesh(new THREE.PlaneGeometry(1,1),
    new THREE.MeshBasicMaterial({color:0x0b7f8b,transparent:true,opacity:0.15,side:THREE.DoubleSide,depthWrite:false}));
  m.rotation.y=Math.PI/2; m.scale.set(1500,320,1); m.position.set(0,250,160);
  m.visible=false; m.userData.noFit=true; scene.add(m); BEAM=m; return m;
}
function panNumWraps(){
  const out=[];
  PANS.forEach(x=>{ const g=x.group||x;
    g.children.forEach(c=>{ if(c.userData&&c.userData.numWrap) out.push({wrap:c, x:g.position.x}); }); });
  return out;
}
function trayTagOf(lb){ return TAGS.find(z=>z.userData.kind==='tray'&&String(z.userData.label||'').indexOf(lb)>=0); }
function runVision(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  // 只读: 不动任何件 (resetItems 会把全流程 432 件的 unload 项摆到 tray 位上 → 桌面被"多出来"的模块盖住)
  setView('iso');
  const nums=panNumWraps(); nums.forEach(o=>o.wrap.scale.setScalar(0.001));
  TAGS.forEach(s=>{ if(s.userData.kind==='tray') s.visible=false; });
  const beam=mkBeam(); beam.visible=true;
  seqEl.style.display='block'; SEQON=true; layoutLeft();
  seqSub.textContent='· 只读感知: 顶视相机扫描, 不动机械臂 · 输出位姿给摆盘用';
  seqList.innerHTML='<li data-vis="1">顶视相机 (0,250,328) 俯 35° FOV 87°×58° · 扫描中 …</li>';
  // 数据源用场景里真实的盘对象 (不依赖 TASK 载荷的键名)
  const pans=[]; Object.keys(PANBY_ID).forEach(k=>{ const g=PANBY_ID[k], p=g.position;
    if(p.y>-600 && p.y<1000 && Math.abs(p.z)<120 && Math.abs(g.rotation.z)<3.2) pans.push({k, g, p}); });
  pans.sort((a,b)=>(a.p.y-b.p.y)||(a.p.x-b.p.x));
  const _seen={};
  const trays=TRAYS.filter(t=>t.pos[2]<50 && t.pos[1]>-250 && t.pos[1]<1000 && Math.abs(t.pos[0]-650)<80)
    .filter(t=>{ const k=Math.round(t.pos[0])+','+Math.round(t.pos[1]); if(_seen[k]) return false; _seen[k]=1; return true; })
    .sort((a,b)=>a.pos[1]-b.pos[1]).map((t,i)=>({label:'T'+(i+1), xyz:t.pos, n:t.n}));
  const VI_SHOWN=new Set(); const t0=performance.now(), DUR=2300, X0=330, X1=1030;
  function frame(){
    const k=Math.min(1,(performance.now()-t0)/DUR), x=X0+(X1-X0)*k;
    beam.position.x=x;
    let seen=0;
    nums.forEach(o=>{ const sc=Math.min(1,Math.max(0.001,(x-o.x)/70)); o.wrap.scale.setScalar(sc); if(sc>0.5) seen++; });
    trays.forEach(t=>{ if(t.xyz[0]>x+2) return;
      VI_SHOWN.add(t.label);
      const sp=trayTagOf(t.label); if(sp && !sp.visible){ sp.visible=true; sp.scale.set(0.030,0.015,1); } });
    statEl.textContent='视觉引导 · 扫描 x='+Math.round(x)+' mm · 已识别 方盘 '+seen+'/'+pans.length
      +' · 料盘 '+VI_SHOWN.size+'/'+trays.length+' · 只读';
    draw(true);
    if(k<1){ requestAnimationFrame(frame); return; }
    beam.visible=false;
    // 结果清单: 方盘位姿 + 料盘位姿 + 模块数
    const rows=[];
    pans.forEach((o,i)=>{ const rz=Math.round(o.g.rotation.z*180/Math.PI);
      rows.push('<li data-vis="1">'+String(i+1).padStart(2,'0')+' 方盘 <b>'+(i+1)+'</b> · 中心 ('
        +Math.round(o.p.x*10)/10+', '+Math.round(o.p.y*10)/10+') · Rz '+rz+'° · 12 件</li>'); });
    trays.forEach((t,i)=>{ rows.push('<li data-vis="1">'+String(pans.length+i+1).padStart(2,'0')
        +' 料盘 <b>'+t.label+'</b> · 中心 ('+Math.round(t.xyz[0]*10)/10+', '+Math.round(t.xyz[1]*10)/10+') · '+t.n+' 槽</li>'); });
    const nMod=pans.reduce((a,o)=>a+(o.g.children.some(c=>c.userData&&c.userData.numWrap)?12:12),0);
    rows.push('<li data-vis="1">'+String(pans.length+trays.length+1).padStart(2,'0')
      +' 光模块 <b>'+nMod+'</b> 个 · 位姿已写入 (方盘内 12/盘, 含拉环朝向)</li>');
    seqList.innerHTML=rows.join('');
    statEl.textContent='视觉引导完成: 方盘 '+pans.length+' 只 + 料盘 '+trays.length+' 只 + 模块 '+nMod
      +' 个位姿 → 位姿已就绪, 可以点 ② 摆盘 (只读感知, 未动机械臂)';
    layoutLeft(); draw(true);
  }
  requestAnimationFrame(frame);
}
document.getElementById('bVis').onclick=()=>runVision();
let HOPLAN=null, HOIKS=null;
function resetPanClaims(){ scene.traverse(o=>{ if(o.userData) delete o.userData._pclaim; }); }
/* 换盘按「实时垛层」算搬盘动作: 空盘叠到架子中层 (+40mm/层), 取架子顶层那只满盘回桌面 */
function handoverMoves(){
  const PAN_H=40, MIDZ=-295, CAP=7, TOLM=30;
  const tabs=(D.pan&&D.pan.stack_pos?D.pan.stack_pos:[]).filter(s=>s.on==='table');
  const pans=[]; Object.entries(PANBY_ID||{}).forEach(([id,g])=>pans.push({id, p:g.position}));
  const f=(v)=>v.toFixed(1);
  const mv=[], free=[], note=[];
  for(const side of ['R','L']){
    const ry = side==='R' ? -825 : 1325;
    const myTabs = tabs.filter(t=>(t.xyz[1]<250)===(side==='R'));
    const mine = pans.filter(q=>Math.abs(q.p.y-ry)<=140);
    for(let c=0;c<2;c++){
      const t=myTabs[c]; if(!t) continue;
      const mx = c===0?280:520;
      const nMid = mine.filter(q=>Math.abs(q.p.x-mx)<=TOLM && q.p.z<0).length;      // 中层垛已有几层
      let best=null,bd=1e9;                                                          // 桌面这只盘
      for(const q of pans){
        const d=(q.p.x-t.xyz[0])**2+(q.p.y-t.xyz[1])**2+(q.p.z-t.xyz[2])**2;
        if(d<bd){bd=d;best=q;}
      }
      if(!best||bd>900){ note.push('T'+(side==='R'?1:2)+' 桌面 D'+(c+1)+' 位没盘'); continue; }
      // 只搬「空盘」上架: 盘里还有件 → 先摆盘 (否则会把满盘塞进中层)
      const nb=modMeshes().filter(m=>{ const p=wpos(m);
        return Math.abs(p[0]-best.p.x)<=170 && Math.abs(p[1]-best.p.y)<=175
            && Math.abs(p[2]-best.p.z)>=8 && Math.abs(p[2]-best.p.z)<=14; }).length;
      if(nb>0){ note.push('D'+(c+1)+' 里还有 '+nb+' 件 → 先做 ② 摆盘再换盘'); continue; }
      const dz=MIDZ+nMid*PAN_H;
      if(nMid>=CAP){ note.push('中层垛已满 '+CAP+' 层'); continue; }
      mv.push(best.id+'@'+f(best.p.x)+','+f(best.p.y)+','+f(best.p.z)+'>'+f(mx)+','+f(ry)+','+f(dz));
      free.push(t.xyz.slice());
    }
    for(let c=0;c<2;c++){
      const col = pans.filter(q=>Math.abs(q.p.x-(c===0?255:545))<=TOLM && Math.abs(q.p.y-ry)<=140 && q.p.z>=0);
      if(!col.length){ note.push('T'+(side==='R'?1:2)+' 架顶第'+(c+1)+'垛已空'); continue; }
      const top = col.reduce((a,b)=>b.p.z>a.p.z?b:a, col[0]);
      const dst = free.shift();
      if(!dst){ continue; }
      mv.push(top.id+'@'+f(top.p.x)+','+f(top.p.y)+','+f(top.p.z)+'>'+f(dst[0])+','+f(dst[1])+','+f(dst[2]));
    }
  }
  return {str:mv.join(';'), n:mv.length, note:note.join(' · ')};
}
async function runHandover(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  try{
    resetPanClaims();
    const HM=handoverMoves();
    if(!HM.n){ statEl.textContent='换盘: 没有可换的盘 '+(HM.note?('('+HM.note+')'):''); return; }
    statEl.textContent='取换盘规划 ('+HM.n+' 个搬盘动作, 按实时垛层) …';
    const q='?mv='+encodeURIComponent(HM.str)+'&t='+Date.now();
    const r=await fetch('/space/tray/scene/handover.json'+q,{cache:'no-store'}); HOPLAN=await r.json();
    if(!HOPLAN.ok) throw new Error(HOPLAN.err||'handover ok=false');
    const ir=await fetch('/space/tray/scene/handover_ik.json'+q,{cache:'no-store'}); const ij=await ir.json();
    if(!ij.ok) throw new Error(ij.err||'handover ik ok=false');
    HOIKS=ij.sides;
    if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
    applyPlan(HOPLAN, HOIKS);
    resetItems();
    seqEl.style.display='none'; SEQON=false;
    setView('iso');
    statEl.textContent='换盘: 空方盘 → 架子中层 (每层 +40mm) · 架顶垛顶满盘 → 桌面 (每侧 '+HOPLAN.n+' 步) · IK '+
      HOIKS.map(k=>k.side+' '+k.errMax.toFixed(1)+'mm').join(' · ')+(HM.note?(' · '+HM.note):'');
    playPlan();
  }catch(e){ statEl.textContent='换盘失败: '+e.message; }
}
document.getElementById('bHo').onclick=()=>runHandover();
let CPLAN=null, CIKS=null;
async function runCart(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  try{
    if(!CPLAN){
      statEl.textContent='取上车规划 …';
      const r=await fetch('/space/tray/scene/cart.json',{cache:'no-store'}); CPLAN=await r.json();
      if(!CPLAN.ok) throw new Error(CPLAN.err||'cart ok=false');
      const ir=await fetch('/space/tray/scene/cart_ik.json',{cache:'no-store'}); const ij=await ir.json();
      if(!ij.ok) throw new Error(ij.err||'cart ik ok=false');
      CIKS=ij.sides;
    }
    if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
    resetPanClaims();
    applyPlan(CPLAN, CIKS);
    resetItems();
    seqEl.style.display='none'; SEQON=false;
    setView('iso');
    statEl.textContent='上车: 满 tray → 蓝色箱式小车顶 tray (叠放) · 每侧 1 盘 30 件 · IK '+
      CIKS.map(k=>k.side+' '+k.errMax.toFixed(1)+'mm').join(' · ');
    playPlan();
  }catch(e){ statEl.textContent='上车失败: '+e.message; }
}
document.getElementById('bCart').onclick=()=>runCart();
let DPLAN=null, DIKS=null;
async function runUnload(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  try{
    if(!DPLAN){
      statEl.textContent='取下车规划 …';
      const r=await fetch('/space/tray/scene/unload.json',{cache:'no-store'}); DPLAN=await r.json();
      if(!DPLAN.ok) throw new Error(DPLAN.err||'unload ok=false');
      const ir=await fetch('/space/tray/scene/unload_ik.json',{cache:'no-store'}); const ij=await ir.json();
      if(!ij.ok) throw new Error(ij.err||'unload ik ok=false');
      DIKS=ij.sides;
    }
    if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
    resetPanClaims();
    applyPlan(DPLAN, DIKS);
    resetItems();
    seqEl.style.display='none'; SEQON=false;
    setView('iso');
    statEl.textContent='下车: 空 tray 盘 蓝车 → 桌面原位 (每侧 1 盘) · IK '+
      DIKS.map(k=>k.side+' '+k.errMax.toFixed(1)+'mm').join(' · ');
    playPlan();
  }catch(e){ statEl.textContent='下车失败: '+e.message; }
}
document.getElementById('bDown').onclick=()=>runUnload();
/* ── 第 6 步 清空: 车上 tray 盘里的件被取走 (件在车上够不到, 直接按"取走"处理) ── */
const CART_TRAYS={x:1300.0, ys:[-50.0, 550.0], hx:300, hy:220};
function cartTrayMods(){
  const out=[];
  scene.traverse(m=>{
    if(!(m.isGroup&&m.children.length===4&&m.children.every(x=>x.isMesh))) return;
    const p=m.position;
    if(Math.abs(p.x-CART_TRAYS.x)>CART_TRAYS.hx) return;
    if(p.z<5||p.z>45) return;
    if(!CART_TRAYS.ys.some(y=>Math.abs(p.y-y)<=CART_TRAYS.hy)) return;
    if(m.visible===false) return;
    out.push(m);
  });
  return out;
}
function runClear(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  const mods=cartTrayMods();
  if(!mods.length){ statEl.textContent='车上 tray 里没有件 (先做 ⑤ 上车)'; return; }
  mods.sort((a,b)=>a.position.y-b.position.y||a.position.x-b.position.x);
  const T0=performance.now(), DUR=Math.max(1200, mods.length*26);
  statEl.textContent='清空 tray: 车上 0/'+mods.length+' …';
  function step(){
    const k=Math.min(mods.length, Math.floor((performance.now()-T0)/DUR*mods.length));
    for(let i=0;i<k;i++) mods[i].visible=false;
    statEl.textContent='清空 tray: 车上 '+k+'/'+mods.length+' 件已取走 …';
    draw(true);
    if(k<mods.length) requestAnimationFrame(step);
    else statEl.textContent='完成: 车上 2 只 tray 盘的 '+mods.length+' 件已清空 (tray 已空, 可做 ⑦ 下车)';
  }
  requestAnimationFrame(step);
}
document.getElementById('bClear').onclick=()=>runClear();
let FILLPLAN=null, FILLIKS=null;
async function runFill(){
  if(PLAY.on){ statEl.textContent='先按 ■ 停止 再启动'; return; }
  try{
    if(!FILLPLAN){
      statEl.textContent='取补满规划 …';
      const r=await fetch('/space/tray/scene/fill.json',{cache:'no-store'}); FILLPLAN=await r.json();
      if(!FILLPLAN.ok) throw new Error(FILLPLAN.err||'fill ok=false');
      const ir=await fetch('/space/tray/scene/fill_ik.json',{cache:'no-store'}); const ij=await ir.json();
      if(!ij.ok) throw new Error(ij.err||'fill ik ok=false');
      FILLIKS=ij.sides;
    }
    if(!FULLPLAN && PLAN && !PLAN.task){ FULLPLAN=PLAN; FULLIKS=IKSIDES; }
    applyPlan(FILLPLAN, FILLIKS);
    seqEl.style.display='none'; SEQON=false;
    setView('iso');
    statEl.textContent='补满 tray: 每侧 6 件 → 第3排 r3c5..r3c10 · IK '+
      FILLIKS.map(k=>k.side+' '+k.errMax.toFixed(1)+'mm').join(' · ');
    playPlan();
  }catch(e){ statEl.textContent='补满失败: '+e.message; }
}
document.getElementById('bFill').onclick=()=>runFill();
document.getElementById('bFull').onclick=()=>restoreFull();
document.getElementById('bSpd').onclick=()=>{
  const seq=[1,2,4,6,8,16,32,64]; const i=seq.indexOf(PLAY.speed);
  PLAY.speed=seq[(i+1)%seq.length]; document.getElementById('bSpd').textContent='速度 ×'+PLAY.speed;
};
document.getElementById('bStop').onclick=()=>{ PLAY.on=false;
  ['R','L'].forEach(k=>{ const a=ARMS[k]; if(a){ a.q=a.q0.slice(); updateArm(a); } }); draw();
  statEl.textContent='已停止 (复位到当前真机姿态)'; };

/* ---------- 取景: 由整体包围盒决定 ---------- */
const boxAll = new THREE.Box3();
scene.updateMatrixWorld(true);          // 必须先刷世界矩阵: 否则各 Group 的落位(桌子/两台箱体)没算进来, 取景只框到原点那一坨
scene.traverse(o=>{ if(o.userData && o.userData.noFit) return;
  if(o.isMesh && o.geometry){ o.updateMatrixWorld(true);
  const b=new THREE.Box3().setFromObject(o); if(!b.isEmpty()) boxAll.union(b); } });
const CEN = boxAll.getCenter(new THREE.Vector3());
const SIZE = boxAll.getSize(new THREE.Vector3());
const TARGET = new THREE.Vector3(Math.round(CEN.x), Math.round(CEN.y), Math.round(CEN.z));
const FIT = Math.max(1200, Math.round(SIZE.length()*1.22));

const V = {yaw:-52*Math.PI/180, pitch:26*Math.PI/180, dist:FIT};
function place(){
  const cp=Math.cos(V.pitch), sp=Math.sin(V.pitch);
  cam.position.set(TARGET.x + V.dist*cp*Math.cos(V.yaw),
                   TARGET.y + V.dist*cp*Math.sin(V.yaw),
                   TARGET.z + V.dist*sp);
  cam.up.set(0,0,1); cam.lookAt(TARGET);
}
function resize(){
  const w=host.clientWidth||800, h=host.clientHeight||600;
  renderer.setSize(w,h,false);
  renderer.domElement.style.width=w+'px'; renderer.domElement.style.height=h+'px';
  cam.aspect=w/h; cam.updateProjectionMatrix(); place(); draw();
}
/* 渲染节流: 最长 30fps + 页面不可见时不画 (省 CPU/风扇) */
const _RL={t:0, fps:30};
function draw(force){
  const now=performance.now();
  if(!force && document.hidden) return;
  if(!force && now-_RL.t < 1000/_RL.fps - 1) return;
  _RL.t=now;
  renderer.render(scene, cam); PLAY.lastDraw=now;
}
window.__FPS=(v)=>{ if(v) _RL.fps=Math.max(1,Math.min(60,v)); return _RL.fps; };
/* 自适应取景: 把包围盒 8 角投影到屏幕, 缩放到 84% 占幅 (任何视角/俯仰都完整入镜) */
const _CORNERS=[];   // 每个 mesh 自己的世界包围盒 8 角 (用整体 union 的角会取到空腔, 把场景挤小)
scene.traverse(o=>{
  if(o.userData && o.userData.noFit) return;
  if(!(o.isMesh && o.geometry)) return;
  o.updateMatrixWorld(true);
  o.geometry.computeBoundingBox();
  const bb=o.geometry.boundingBox;
  for(const x of [bb.min.x,bb.max.x]) for(const y of [bb.min.y,bb.max.y])
    for(const z of [bb.min.z,bb.max.z])
      _CORNERS.push(new THREE.Vector3(x,y,z).applyMatrix4(o.matrixWorld));
});
function fitView(){
  for(let k=0;k<16;k++){
    place(); cam.updateMatrixWorld(true);
    let worst=0;
    _CORNERS.forEach(c=>{ const v=c.clone().project(cam); worst=Math.max(worst,Math.abs(v.x),Math.abs(v.y)); });
    if(worst<0.80 && worst>0.70) break;
    V.dist = Math.max(500, Math.min(12000, V.dist*Math.max(0.82, Math.min(1.22, worst/0.75))));
  }
  place(); draw();
}

/* ---------- 交互 ---------- */
let drag=null;
renderer.domElement.addEventListener('pointerdown', e=>{ drag={x:e.clientX,y:e.clientY}; });
window.addEventListener('pointermove', e=>{
  if(!drag) return;
  V.yaw   += (e.clientX-drag.x)*0.006;
  V.pitch  = Math.max(-1.35, Math.min(1.45, V.pitch + (e.clientY-drag.y)*0.005));
  drag={x:e.clientX,y:e.clientY}; place(); draw();
});
window.addEventListener('pointerup', ()=>drag=null);
renderer.domElement.addEventListener('wheel', e=>{
  e.preventDefault(); V.dist=Math.max(500, Math.min(9000, V.dist*(e.deltaY>0?1.12:0.89)));
  place(); draw();
}, {passive:false});

const VIEWS={iso:[-52,26], front:[0,6], side:[90,6], top:[-90,88]};
function setView(v){ const a=VIEWS[v]||VIEWS.iso; V.yaw=a[0]*Math.PI/180; V.pitch=a[1]*Math.PI/180;
  document.querySelectorAll('#btns .b[data-v]').forEach(b=>b.classList.toggle('on', b.dataset.v===v));
  V.dist=FIT; fitView(); }
document.querySelectorAll('#btns .b[data-v]').forEach(b=>b.onclick=()=>setView(b.dataset.v));
document.getElementById('bReset').onclick=()=>{ setView('iso'); };
{ const b=document.getElementById('bCam');
  if(b){
    const cams=()=>[TOPCAM,TOPCAM2].filter(Boolean);
    const sync=()=>{ const on=cams().some(c=>c.visible);
      b.textContent = '📷 顶视相机 '+(on?'开':'关'); b.style.opacity = on?'1':'.55'; };
    b.onclick=()=>{ const on=!cams().some(c=>c.visible);
      cams().forEach(c=>{ c.visible=on; }); sync(); draw(true); };
    sync();
  }
}
  document.getElementById('bXls').addEventListener('click', ()=>{
    const b=document.getElementById('bXls'); const txt=b.textContent;
    b.textContent='生成中…'; b.disabled=true;
    const a=document.createElement('a');
    a.href='/space/tray/scene/export.xlsx?ts='+Date.now(); a.download='';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(()=>{ b.textContent=txt; b.disabled=false; }, 2500);
  });
document.getElementById('bPng').onclick=()=>{
  const a=document.createElement('a'); a.href=renderer.domElement.toDataURL('image/png');
  a.download='tray_scene.png'; a.click(); };
document.getElementById('bCopy').onclick=async ()=>{
  try{ const blob=await new Promise(r=>renderer.domElement.toBlob(r,'image/png'));
       await navigator.clipboard.write([new ClipboardItem({'image/png':blob})]);
       document.getElementById('bCopy').textContent='已复制';
  }catch(err){
    const b=document.getElementById('bCopy'); b.textContent='浏览器拒绝, 用导出 PNG';
  }
  setTimeout(()=>document.getElementById('bCopy').textContent='复制图片', 1600);
};

/* ---------- 顶部状态 + 对象清单 ---------- */
function renderCard(){
  const pc=D.scene_src, aj=D.arms||{};
  const stale = aj.staleness_s==null ? true : aj.staleness_s>120;
  staleEl.textContent = stale ? ('臂关节数据 '+Math.round(aj.staleness_s||0)+'s 前') : '臂关节实时 ('+Math.round(aj.staleness_s)+'s)';
  staleEl.className = stale ? 'bad' : '';
  metaEl.textContent = '场景坐标 '+(pc.built_at||'—')+' · '+pc.api+' · 生成 '+D.generated;
  const rows=[];
  const t=D.table, c=D.cart;
  rows.push(['桌子','<b>'+t.size_mm[0]+'×'+t.size_mm[1]+'×'+t.size_mm[2]+'</b> 台面, 台高 '+t.spec.H,
             'place_cells cell.structure.table @['+t.pos_mm.join(', ')+']']);
  rows.push(['小车','<b>'+c.size_mm[0]+'×'+c.size_mm[1]+'×'+c.size_mm[2]+'</b>, 本体 '+c.spec.HB+'+板 '+c.spec.plateT+
             ', 轮 φ'+c.spec.wheelD+'×4','space_cart_page.SPEC (CHS) @['+c.pos_mm.join(', ')+']']);
  rows.push(['箱体小车 (桌子对面)','<b>'+c.size_mm[0]+'×1000×'+c.size_mm[2]+'</b> <span style="color:#93c5fd">(蓝色)</span>, 本体 '+c.spec.HB+'+板 '+c.spec.plateT+
             ', 轮 φ'+c.spec.wheelD+'×4 · 绕 Z 转 180°(前脸/HMI 朝本侧) · <b>车宽 Y 800→1000</b> (原 800 装不下两盘: 380×2 + 柱法兰 189 = 949)',
             'space_cart_page.SPEC (CHS) + 车宽加宽 @['+(CART2&&CART2.pos?CART2.pos.join(', '):'—')+']']);
  rows.push(['蓝车载料盘 ×2','<b>545×380×10</b> · 3 排 × 10 槽 = 30 槽/盘 · 顶视相机左右各一只 (y=∓300, 与柱法兰留 15.5) · 与桌上料盘同一份 space/tray 几何 (clone)',
             'space_tray_page.SPEC (MOD30) · 坐在蓝车顶板 z=0']);
  rows.push(['顶视相机 (桌子对面)',
             '<b>立柱 φ140 × h328</b> + 法兰 φ189×12 + 相机 <b>90×25×25</b> 俯角 35° · 镜头朝 <b>−X</b> (与本侧机器人对向)',
             'space/topcam SPEC · 装在对面箱体顶板 z=0 · 同一按钮开关']);
  rows.push(['顶视相机 (具身智能第三视角)',
             '<b>立柱 φ140 × h328</b> (=1轴高) 立两臂原心中线 y=+250 · 法兰 φ189×12 · 相机 <b>90×25×25</b> 俯角 35° 朝 +X · FOV 87°×58°',
             'space/topcam SPEC (=8797 tcp-ar.html TCAM + axis1H) · 装在箱体顶板 z=0 · 「📷 顶视相机」按钮可关']);
  { const t=D.tray, ts=t.spec, tr=TRAYS[0]||{rot:0}, npos=(t.pos_mm||[]).length;
    rows.push(['料盘 (space/tray) ×'+npos,
             '<b>'+ts.Lx+'×'+ts.Ly+'×'+ts.T+'</b> · '+ts.nX+' 排 × '+ts.nY+' 槽 = '+(ts.nX*ts.nY)+
             ' 槽/盘 · 共 '+((t.pos_mm||[]).length*ts.nX*ts.nY)+' 槽'+
             (tr.rot?' · 横放':' · 竖放(长边沿桌深 X)')+' · 缝 '+(t.gap_mm||0)+'mm',
             'space_tray_page.SPEC (MOD30) @桌心并排 '+(t.pos_mm||[]).map(p=>'['+p.join(', ')+']').join(' / ')]); }
  if(D.pan && D.pan.spec){ const ps=D.pan.spec, np=(D.pan.pos_mm||[]).length, md=D.module||{};
    const stk=(D.pan.stack_pos||[]).length, lv=(D.pan_stack&&D.pan_stack.levels)||8;
    rows.push(['方盘 (space/pan) ×'+(stk||np),
             '<b>'+ps.L+'×'+ps.W+'×'+ps.H+'</b> · 横放 · 桌面 4 只 + 架子车顶 2 组 × 8 只 = '+(stk||np)+' 只方盘, 每只 '+(md.n||0)+' 个模块, 共 '+((D.pan.mods||[]).length)+' 个 (全满)',
             'space_pan_page.SPEC (CARRY.JOBS.box.pan) + 光模块 8797 MOD30 (金属/塑料/绿拉环) 每盘 12 个全满 @基位'+
             (D.pan.pos_mm||[]).map(p=>'['+p.join(', ')+']').join(' / ')]); }
  Object.entries(D.arms&&D.arms.arms||{}).forEach(([k,a])=>{
    if(k==='R') rows.push(['末端执行器 Festo OVEH + VAS-15 (双臂)',
      '法兰 <b>⌀63×12</b> (ISO 9409-1-50-4-M6) → <b>OVEH 107.3×50×49.6</b> (415 g · 92% · 18 L/min) → <b>VAS-15 ⌀15 · L20 · 8.5 N</b> (吸嘴端面离 TCP 81.6)',
      '真值同 /space/ee (Festo 297464 样本 + VAS 样本) · 已去掉末端黄色光模块占位(比例失真) · 末端只表示执行器本身']);
    rows.push(['单臂 '+k, '<b>q</b>=['+a.q_deg.map(v=>v.toFixed(1)).join(', ')+']° · 基座 ['+a.base_mm.join(', ')+']',
               'FK 关节链 (urdf), q 来自 '+(D.arms.src||'ar_mj_q.json')+' · 段半径 58→14mm 视觉口径']);
  });
  if(D.rack && D.rack.spec){ const rs=D.rack.spec;
    rows.push(['三层小架子车 (space/rack) ×2',
             '<b>'+rs.L+'×'+rs.W+'×'+rs.H+'</b> · 三层板顶面 '+rs.levels.join(' / ')+' (与桌面同高 z=0) · 立柱 '+rs.post+'² · 脚轮 φ'+rs.casterD+'×4',
             'space_rack_page.SPEC · 落位 ['+D.rack.pos_mm.join(', ')+'] (桌近端外侧, 台面贴 50mm) · 架顶放 2 组 × 8 只空方盘 = '+D.rack.n_pans+' 只']); }
  if(PLAN && PLAN.ok){
    rows.push(['上料动作 (右臂 R)',
      '<b>'+PLAN.n+' 步</b> = '+PLAN.n_mod+' 上料 + '+PLAN.n_pan+' 换盘 + '+PLAN.n_tray+' 加 tray · 每步: 夹起 → 抬 '+PLAN.up_mm+'mm → 平移 → 对准(Δ0°) → 下降 '+PLAN.up_mm+'mm → 放入; 换盘 = 空盘→架子车存货位 + 架上满盘→上料位 (@600mm/s); 满 30 槽自动加 tray (6 层) · 合计 '+PLAN.summary_t_s+'s @模块'+PLAN.speed_mm_s+'/换盘'+(PLAN.speed_pan_mm_s||600)+'mm/s',
      'plan.json (服务端按真源几何编排; IK 残差 ≤2.6mm; 播完 180/180 落槽误差 ≤0.05mm, 6 只 tray 叠满) 点「② 摆盘」']);
  }
  const tot=TRAYS.reduce((a,x)=>a+x.n,0);
  rows.push(['合计','桌子 1 · 小车 '+((CART?1:0)+(CART2?1:0))+' · 单臂 '+Object.keys((D.arms&&D.arms.arms)||{}).length+
             ' · 顶视相机 '+[TOPCAM,TOPCAM2].filter(o=>o&&o.visible).length+' · 料盘 '+(TRAYS.length+2)+' (桌上 '+TRAYS.length+' + 蓝车 2) · 槽 '+tot+' · 方盘 '+PANS.length+' (桌面 '+((D.pan.pos_mm||[]).length)+' + 架顶 '+((D.rack&&D.rack.n_pans)||0)+') · 架子车 2 · 光模块 '+((D.pan&&D.pan.mods||[]).length), '—']);
  listEl.innerHTML = '<table>'+rows.map(r=>'<tr><td class="k">'+r[0]+'</td><td>'+
    r[1]+'<div class="mono" style="color:#8b95a1">'+r[2]+'</div></td></tr>').join('')+'</table>';
}
renderCard();

/* ---------- 自查句柄 ---------- */
window.__S = {renderer, cam, scene, arms:ARM_PTS, data:D, V, TARGET, boxAll, CEN, SIZE, FIT, TOPCAM, TOPCAM2, CART2,
  anim:PLAY, modList:()=>MODMESH, keyframes:()=>KF, planData:()=>PLAN,
  get sides(){return SIDES;}, setMods, get ik(){return IKSIDES;},
  setView:(t,y,p,d)=>{ TARGET.set(t[0],t[1],t[2]); V.yaw=y*Math.PI/180; V.pitch=p*Math.PI/180; V.dist=d; place(); draw(); },
  probe(){ renderer.render(scene,cam);
    return {calls:renderer.info.render.calls, tris:renderer.info.render.triangles,
            near:cam.near, far:cam.far, cam:cam.position.toArray().map(v=>Math.round(v)),
            target:TARGET.toArray(), armPts:ARM_PTS.map(a=>({n:a.n,tcp:a.tcp})),
            trays:TRAYS.length, pans:PANS.length, mods:MODS.length, info:renderer.info.memory}; },
  // ── HMI 接口 (真件): 单轴点动 / 复位 / 关节读数 / 播放控制 ──
  setArmQ(side,i,d){ const a=ARMS[side]; if(!a) return null; a.q[i]=(a.q[i]||0)+d; const t=updateArm(a); draw(); return t?[t.x,t.y,t.z]:null; },
  resetArm(side){ const a=ARMS[side]; if(!a) return null; a.q=a.q0.slice(); const t=updateArm(a); draw(); return t?[t.x,t.y,t.z]:null; },
  armQ(side){ return ARMS[side]? ARMS[side].q.slice():null; },
  armBase(side){ return ARMS[side]? ARMS[side].base.slice():null; },
  armTcp(side){ return ARMS[side]&&ARMS[side].tcp? ARMS[side].tcp.slice():null; },
  stepInfo(){ const sd=SIDES[0]; if(!sd||!sd.kf) return null; const kf=sd.kf, cur=kf[sd.k];
              const st=sd.plan.steps[cur.step-1]||{}; return {k:sd.k, n:kf.length, step:cur.step, nstep:sd.plan.n,
              kind:st.kind, phase:st.phase, what:st.what||cur.wp, done:!!sd.done, on:PLAY.on, speed:PLAY.speed}; },
  frameAge(){ return PLAY&&PLAY.lastDraw? (performance.now()-PLAY.lastDraw)/1000 : null; },
  seekStep(step){ let n=0; SIDES.forEach(sd=>{ const kf=sd.kf; if(!kf) return; let i=0;
                    while(i<kf.length-1 && kf[i].step<step) i++;
                    sd.k=i; sd.t=0; sd.done=false; setMods(sd,i,0,null); n++; });
                  draw(); return n; },
  animStep(dt){ if(!PLAY.on) return {on:false,k:SIDES.length?SIDES[0].k:0};
                  const done=advance(Math.min(200, dt||120)); if(done) PLAY.on=false;
                  return {on:PLAY.on, k:SIDES.length?SIDES[0].k:0}; },
  play(on,speed){ if(speed) PLAY.speed=speed; if(on&&!PLAY.on){ const b=document.getElementById('bPlay'); if(b&&!PLAY.on) b.click(); }
                  else if(!on&&PLAY.on){ const b=document.getElementById('bPlay'); if(b) b.click(); } return {on:PLAY.on,speed:PLAY.speed}; }
};

resize();
setView('iso');
/* ?cam=iso|top|topcam — 固定机位 (HMI 多窗口用):
   top     : 正上方俯视 (88°, 避免 up 与视线平行)
   topcam  : 顶视相机镜头处的视角 (立柱在 x=0/y=250, 镜头高 ~350, 俯 35°, 垂直 FOV 58°) */
(function(){
  const c=QS.get('cam'); if(!c) return;
  if(c==='top'){ /* 正上方俯视: 固定对准桌面工作区, 不做 fitView (全场景包围盒含远端架子车, fit 完会缩成一小团) */
    TARGET.set(650,250,0); V.yaw=-90*Math.PI/180; V.pitch=88*Math.PI/180; V.dist=2000; place(); draw(); }
  else if(c==='topcam'){
    document.body.classList.add('embed');
    cam.fov=58; cam.updateProjectionMatrix();
    /* 机位在立柱一侧 (x≈18, y=250)、抬高取景: 俯 48° 看 tray/方盘工作区
       (实机镜头高 ~350mm、俯 35°, 那样看是贴桌面的极掠视, 演示窗取 700mm 更可读) */
    TARGET.set(650,250,0); V.yaw=Math.PI; V.pitch=48*Math.PI/180; V.dist=943; place(); draw();
  }
  window.__S.camPreset=c;
  /* iframe 尺寸变化后重新取景 (fitView 用的是初始宽高比, 小窗里会缩得很小) */
  const refit=()=>{ place(); draw(); };
  window.addEventListener('resize',()=>setTimeout(refit,60));
  setTimeout(refit,300); setTimeout(refit,900);
})();
/* HMI 内嵌 (?hmi=1) 默认视角拉近一些, 不然工作区在大窗里显小 */
if(QS.get('hmi')==='1' && !QS.get('cam')){
  setTimeout(()=>{ V.dist*=0.72; place(); draw(); }, 500);
}
new ResizeObserver(resize).observe(host);
setTimeout(resize,150); setTimeout(resize,600);
</script>
</body></html>
"""


def page_bytes() -> bytes:
    return SCENE_HTML.encode("utf-8")


def plan_bytes() -> bytes:
    return json.dumps(plan_payload(), ensure_ascii=False).encode("utf-8")


IK_CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "zmax_data", "space_tray_scene_ik.json")


def ik_bytes() -> bytes:
    """双臂 IK 预解 (缓存文件): 页面直接播, 不在浏览器里解 5000+ 点"""
    try:
        import space_tray_scene_ik as _IK
        if (os.path.exists(IK_CACHE) and
                os.path.getmtime(IK_CACHE) >= max(os.path.getmtime(os.path.abspath(__file__)),
                                                  os.path.getmtime(_IK.__file__))):
            return open(IK_CACHE, "rb").read()
        d, pl = scene_payload(), plan_payload()
        r = _IK.build(pl, d["urdf"], d["arms"]["arms"])
        b = json.dumps(r, ensure_ascii=False).encode("utf-8")
        try:
            os.makedirs(os.path.dirname(IK_CACHE), exist_ok=True)
            open(IK_CACHE, "wb").write(b)
        except Exception:                                       # noqa: BLE001
            pass
        return b
    except Exception as e:                                      # noqa: BLE001
        return json.dumps({"ok": False, "err": str(e)}).encode("utf-8")


def scene_bytes() -> bytes:
    return json.dumps(scene_payload(), ensure_ascii=False).encode("utf-8")


def three_js_bytes() -> bytes:
    with open(THREE_JS, "rb") as fh:
        return fh.read()


if __name__ == "__main__":
    d = scene_payload()
    assert d["ok"], d
    print(json.dumps({"ok": d["ok"], "tray": d["tray"]["spec"]["Lx"], "tray_xy": d["tray"]["pos_mm"],
                      "pan_pos": d["pan"]["pos_mm"], "trays_measured_removed": d["trays_measured_removed"],
                      "arms": list((d["arms"].get("arms") or {}).keys()),
                      "urdf_links": len(d["urdf"]["links"]),
                      "html": len(SCENE_HTML)}, ensure_ascii=False))
    pl = plan_payload()
    assert pl["ok"] and pl["n"] == 24, pl
    print(json.dumps({"plan_n": pl["n"], "reach_max": pl["reach_max_mm"],
                      "t_total_s": pl["summary_t_s"], "tray": pl["tray"]["pos"],
                      "first": pl["steps"][0]["wps"][1]["xyz"],
                      "last": pl["steps"][-1]["slot"]["xyz"]}, ensure_ascii=False))
